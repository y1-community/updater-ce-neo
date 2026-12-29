"""GUI <-> CLI/TUI parity tests: shared logic, mouse controls, and resume handoff."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from src.console import catalog, cli, controls, flash_errors, progress, releases, session
from src.console.catalog import Package
from src.console.session import BrowseState


class ManifestUrlParityTests(unittest.TestCase):
    def test_parse_manifest_reads_credits_and_action_urls(self):
        xml = b"""<?xml version="1.0"?>
        <slidia>
          <package name="Lithium" brand="Timmkoo" device="Q3"
                   repo="timmkoo/lithium"
                   www_url="https://lithium.timmkoo.de"
                   chat_url="https://discord.gg/zHrT2zrcek"
                   issues_url="https://github.com/timmkoo/lithium/issues"
                   project_site="https://example.org/lithium"
                   author="Timmkoo Team"
                   author_url="https://github.com/timmkoo" />
        </slidia>
        """
        items = catalog.parse_manifest(xml)
        self.assertEqual(len(items), 1)
        pkg = items[0]
        self.assertEqual(pkg.www_url, "https://lithium.timmkoo.de")
        self.assertEqual(pkg.chat_url, "https://discord.gg/zHrT2zrcek")
        self.assertEqual(pkg.issues_url, "https://github.com/timmkoo/lithium/issues")
        self.assertEqual(pkg.project_site, "https://example.org/lithium")
        self.assertEqual(pkg.author, "Timmkoo Team")
        self.assertEqual(pkg.author_url, "https://github.com/timmkoo")

    def test_resolvers_match_manifest_precedence_and_hide_empty_chat(self):
        pkg = Package(
            name="Rockbox",
            brand="Innioasis",
            model="Y1",
            repo="rockbox-y1/rockbox",
            package_name="rom.zip",
            post_install="https://github.com/rockbox-y1/rockbox",
            post_install_2="https://rockbox-y1.github.io/site/",
        )
        self.assertEqual(
            catalog.firmware_issues_url(pkg),
            "https://github.com/rockbox-y1/rockbox/issues",
        )
        self.assertEqual(catalog.firmware_chat_url(pkg), "")
        self.assertEqual(
            catalog.firmware_website_url(pkg),
            "https://rockbox-y1.github.io/site/",
        )
        self.assertEqual(
            catalog.author_profile_url(pkg),
            "https://github.com/rockbox-y1",
        )
        self.assertEqual(catalog.author_display_name(pkg), "rockbox-y1")
        actions = catalog.firmware_action_links(pkg)
        self.assertEqual([item["id"] for item in actions], ["bug", "website", "author"])

        with_chat = Package(
            name="Rockbox",
            brand="Innioasis",
            model="Y1",
            repo="rockbox-y1/rockbox",
            package_name="rom.zip",
            chat_url="https://discord.gg/zHrT2zrcek",
            www_url="https://www.rockbox.org",
        )
        actions_chat = catalog.firmware_action_links(with_chat)
        self.assertEqual(
            [item["id"] for item in actions_chat],
            ["bug", "chat", "website", "author"],
        )
        self.assertEqual(actions_chat[1]["label"], "Get help")
        self.assertEqual(catalog.firmware_website_url(with_chat), "https://www.rockbox.org")

    def test_all_four_actions_hide_when_resolved_url_is_empty(self):
        empty_pkg = Package(
            name="Local ROM",
            brand="Innioasis",
            model="Y1",
            repo="",
            package_name="local.zip",
        )
        self.assertEqual(catalog.firmware_issues_url(empty_pkg), "")
        self.assertEqual(catalog.firmware_chat_url(empty_pkg), "")
        self.assertEqual(catalog.firmware_website_url(empty_pkg), "")
        self.assertEqual(catalog.author_profile_url(empty_pkg), "")
        self.assertEqual(catalog.firmware_action_links(empty_pkg), [])

        state = BrowseState(brand="Innioasis", model="Y1", hardware_type="A", software="Local ROM", package=empty_pkg)
        rendered = "\n".join(session.screen_lines(state))
        order = controls.control_order(state)
        for label in ("Report an issue", "Get help", "Open project website", "View author on GitHub"):
            self.assertNotIn(label, rendered)
        for ctrl in ("action_bug", "action_chat", "action_website", "action_author"):
            self.assertNotIn(ctrl, order)

        row = releases.ReleaseRow("1.0", "1.0", "1.0", "Local notes.", "local.zip", "", (1, 0), "native", "", "A")
        notes = releases.notes_text(row, "Local ROM", package=empty_pkg)
        for label in ("Report an issue:", "Get help:", "Open project website:", "View author on GitHub:"):
            self.assertNotIn(label, notes)

        with mock.patch.object(catalog, "packages", return_value=[empty_pkg]):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main(["info", "Local ROM", "--model", "Y1", "--json"])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(buf.getvalue())["actions"], [])

        # Partial package: only website URL resolves -> only Website action appears.
        site_only = Package(
            name="Site Only",
            brand="Innioasis",
            model="Y1",
            repo="",
            package_name="site.zip",
            www_url="https://example.org/site",
        )
        self.assertEqual([item["id"] for item in catalog.firmware_action_links(site_only)], ["website"])
        state_site = BrowseState(brand="Innioasis", model="Y1", hardware_type="A", software="Site Only", package=site_only)
        self.assertEqual(
            [c for c in controls.control_order(state_site) if c.startswith("action_")],
            ["action_website"],
        )

    def test_interstitial_routing_and_headless_open(self):
        routed = session.interstitial_redirect("https://github.com/rockbox-y1/rockbox/issues")
        self.assertTrue(routed.startswith("https://innioasis.app/leaving.html?from=updater-ce&to="))
        self.assertEqual(
            session.interstitial_redirect("https://innioasis.app/support_devs.html"),
            "https://innioasis.app/support_devs.html",
        )
        opened, url = session.open_external_url("https://www.rockbox.org", headless=True)
        self.assertFalse(opened)
        self.assertIn("innioasis.app/leaving.html", url)

    def test_notes_text_includes_author_and_action_links(self):
        pkg = Package(
            name="Rockbox",
            brand="Innioasis",
            model="Y1",
            repo="rockbox-y1/rockbox",
            package_name="rom.zip",
            chat_url="https://discord.gg/zHrT2zrcek",
            author="Rockbox Y1 Team",
        )
        row = releases.ReleaseRow(
            label="0.6",
            tag="0.6",
            name="0.6",
            body="Stability fixes.",
            asset_name="rom.zip",
            asset_url="https://example.invalid/rom.zip",
            version=(0, 6),
            resolution="native",
            html_url="https://github.com/rockbox-y1/rockbox/releases/tag/0.6",
            hardware_type="A",
        )
        text = releases.notes_text(row, "Rockbox", package=pkg)
        self.assertIn("By Rockbox Y1 Team", text)
        self.assertIn("Report an issue:", text)
        self.assertIn("Get help:", text)
        self.assertIn("Open project website:", text)
        self.assertIn("View author on GitHub:", text)


class HumanizedErrorsTests(unittest.TestCase):
    def test_flash_error_titles_omit_raw_error_codes(self):
        cases = (
            "ERR_ATTEMPT_TIMEOUT",
            "S_CHIP_TYPE_NOT_MATCH (3184)",
            "SP_EXIT_-1",
            "S_BROM_CMD_STARTCMD_FAIL (2005)",
            "S_COM_PORT_OPEN_FAIL (1013)",
            "S_DA_INIT_SYNC_ERROR (2004)",
            "S_FT_ENABLE_DRAM_FAIL (4032)",
            "S_FT_DOWNLOAD_FAIL (4008)",
            "ERR_SOMETHING_UNKNOWN",
            "CONNECTION_FAILED",
        )
        for raw in cases:
            title, _desc = flash_errors.parse_flash_error(raw, model="Y1")
            self.assertNotIn("ERR_", title, raw)
            self.assertNotIn("S_", title, raw)
            self.assertNotIn("SP_EXIT", title, raw)
            self.assertNotIn("4032", title, raw)
            self.assertNotIn("4008", title, raw)
            self.assertNotIn("2005", title, raw)
            self.assertNotIn("1013", title, raw)
            self.assertNotIn("3184", title, raw)

    def test_format_error_code_humanizes_raw_enums(self):
        self.assertNotIn("ERR_", flash_errors.format_error_code("ERR_ATTEMPT_TIMEOUT"))
        self.assertNotIn("ERR_", flash_errors.format_error_code("ERR_UNKNOWN_XYZ"))
        self.assertEqual(flash_errors.format_error_code(""), "")

    def test_progress_searching_has_no_em_dash(self):
        self.assertNotIn("\u2014", progress.SEARCHING)


class MouseAndKeyboardParityTests(unittest.TestCase):
    def _state(self):
        pkg = Package(
            name="Rockbox",
            brand="Innioasis",
            model="Y1",
            repo="rockbox-y1/rockbox",
            package_name="rom.zip",
            chat_url="https://discord.gg/zHrT2zrcek",
            author="Rockbox Y1 Team",
        )
        row = releases.ReleaseRow(
            label="0.6",
            tag="0.6",
            name="0.6",
            body="Notes",
            asset_name="rom.zip",
            asset_url="https://example.invalid/rom.zip",
            version=(0, 6),
            resolution="native",
            html_url="https://github.com/rockbox-y1/rockbox/releases/tag/0.6",
            hardware_type="A",
        )
        return BrowseState(
            brand="Innioasis",
            model="Y1",
            hardware_type="A",
            software="Rockbox",
            releases=[row],
            package=pkg,
        )

    def test_every_select_software_control_is_clickable_and_focusable(self):
        state = self._state()
        lines = session.screen_lines(state)
        order = controls.control_order(state)
        for required in (
            "back",
            "next",
            "action_bug",
            "action_chat",
            "action_website",
            "action_author",
            "install",
            "file",
            "themes",
            "settings",
            "support",
        ):
            self.assertIn(required, order)

        found = set()
        for y, line in enumerate(lines):
            for control, start, end in controls.spans_on_line(line):
                self.assertEqual(controls.hit(lines, start + 1, y), control)
                self.assertEqual(controls.hit(lines, end - 2, y), control)
                found.add(control)
        # Value half of key:value buttons must also be clickable.
        self.assertEqual(controls.hit(lines, lines[1].index("Innioasis"), 1), "brand")
        self.assertEqual(controls.hit(lines, lines[1].index("Rockbox"), 1), "software")
        keep_y = next(i for i, line in enumerate(lines) if "Keep my data:" in line)
        self.assertEqual(controls.hit(lines, lines[keep_y].index("off"), keep_y), "keep")
        for required in (
            "back",
            "next",
            "brand",
            "model",
            "type",
            "software",
            "refresh",
            "action_bug",
            "action_chat",
            "action_website",
            "action_author",
            "install",
            "file",
            "themes",
            "settings",
            "support",
            "language",
            "notices",
            "updates",
            "credits",
            "menu",
        ):
            self.assertIn(required, found, f"missing clickable control: {required}")

        # Keyboard focus cycles through every control cleanly.
        visited = {state.focus}
        for _ in range(len(order)):
            visited.add(controls.cycle_focus(state, 1))
        self.assertEqual(visited, set(order))

    def test_sgr_mouse_event_handles_click_release_and_wheel(self):
        self.assertEqual(
            controls.parse_mouse_event("\x1b[<0;12;5M"),
            {"kind": "press", "button": 0, "x": 11, "y": 4},
        )
        self.assertEqual(
            controls.parse_mouse_event("\x1b[<0;12;5m"),
            {"kind": "release", "button": 0, "x": 11, "y": 4},
        )
        self.assertEqual(
            controls.parse_mouse_event("\x1b[<64;3;7M")["kind"],
            "wheel_up",
        )
        self.assertEqual(
            controls.parse_mouse_event("\x1b[<65;3;7M")["kind"],
            "wheel_down",
        )
        self.assertEqual(session.parse_mouse_report("\x1b[<0;1;5M"), (0, 4))

    def test_subpages_have_clickable_back_and_rows(self):
        state = self._state()
        state.page = "settings"
        settings = session.settings_lines(state)
        self.assertEqual(controls.hit_page(state, settings, 2, 0), ("control", "back"))
        self.assertEqual(controls.hit_page(state, settings, 4, 3), ("setting", 0))

        state.page = "menu"
        menu = session.menu_lines(state)
        self.assertEqual(controls.hit_page(state, menu, 2, 0), ("control", "back"))
        self.assertEqual(controls.hit_page(state, menu, 2, 1), ("menu", 0))

        state.page = "support"
        support = session.support_lines()
        self.assertEqual(controls.hit_page(state, support, 2, 0), ("control", "back"))
        self.assertIn("Innioasis Updater", "\n".join(support))
        self.assertIn("by Ryan Specter", "\n".join(support))

        state.page = "update"
        update = session.update_lines(
            {
                "current": "2.5.7",
                "latest": "2.6.0",
                "newer": True,
                "asset": "Updater.dmg",
                "download": "https://example.invalid/Updater.dmg",
                "release_url": "https://github.com/y1-community/updater-ce-neo/releases/tag/v2.6.0",
            }
        )
        btn_y = next(i for i, line in enumerate(update) if "Open release page" in line)
        found = {control for control, _s, _e in controls.spans_on_line(update[btn_y])}
        self.assertEqual(found, {"download", "open_release", "refresh"})


class HandoffAndCliTests(unittest.TestCase):
    def test_handoff_round_trip_strips_secrets_and_restores_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "handoff.json"
            with mock.patch.dict(os.environ, {"INNIOASIS_HANDOFF_PATH": str(path)}):
                session.save_session_handoff({
                    "brand": "Innioasis",
                    "model": "Y2",
                    "hardware_type": "",
                    "software": "Rockbox",
                    "package_id": "rockbox-y2",
                    "release_tag": "0.6",
                    "active_view": 4,
                    "keep_data": True,
                    "language": "en",
                    "reason": "gui-crash",
                    "api_token": "MUST-NOT-BE-STORED",
                })
                raw = json.loads(path.read_text(encoding="utf-8"))
                self.assertNotIn("api_token", raw)
                self.assertNotIn("MUST-NOT-BE-STORED", json.dumps(raw))
                self.assertEqual(raw["active_view"], "settings")

                state = BrowseState()
                pkg = Package("Rockbox", "Innioasis", "Y2", "spycemagic/y2-rockbox", "rom_y2.zip", slug="rockbox-y2")
                state.releases = [
                    releases.ReleaseRow("0.5", "0.5", "0.5", "", "rom_y2.zip", "", (0, 5), "native", "", ""),
                    releases.ReleaseRow("0.6", "0.6", "0.6", "", "rom_y2.zip", "", (0, 6), "native", "", ""),
                ]
                self.assertTrue(session.apply_session_handoff(state, items=[pkg]))
                self.assertEqual(state.model, "Y2")
                self.assertEqual(state.software, "Rockbox")
                self.assertEqual(state.index, 1)
                self.assertEqual(state.page, "settings")
                self.assertTrue(state.keep_data)

                session.clear_session_handoff()
                self.assertEqual(session.load_session_handoff(), {})

    def test_cli_info_and_resume_json(self):
        pkg = Package(
            name="Rockbox",
            brand="Innioasis",
            model="Y1",
            repo="rockbox-y1/rockbox",
            package_name="rom.zip",
            chat_url="https://discord.gg/zHrT2zrcek",
            author="Rockbox Y1 Team",
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "handoff.json"
            with mock.patch.dict(os.environ, {"INNIOASIS_HANDOFF_PATH": str(path)}):
                with mock.patch.object(catalog, "packages", return_value=[pkg]):
                    buf = io.StringIO()
                    with redirect_stdout(buf):
                        rc = cli.main(["info", "Rockbox", "--model", "Y1", "--json"])
                    self.assertEqual(rc, 0)
                    payload = json.loads(buf.getvalue())
                    self.assertEqual(payload["author"], "Rockbox Y1 Team")
                    self.assertEqual(
                        [item["id"] for item in payload["actions"]],
                        ["bug", "chat", "website", "author"],
                    )
                    self.assertTrue(payload["actions"][0]["redirect_url"].startswith("https://innioasis.app/leaving.html"))

                session.save_session_handoff({"model": "Y1", "software": "Rockbox", "release_tag": "0.6", "reason": "gui-crash"})
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = cli.main(["resume", "--json"])
                self.assertEqual(rc, 0)
                self.assertEqual(json.loads(buf.getvalue())["release_tag"], "0.6")

    def test_launcher_fallback_guards_and_qt_detection(self):
        import launcher

        self.assertTrue(launcher._gui_cannot_open(ModuleNotFoundError("No module named 'PySide6'", name="PySide6")))
        self.assertTrue(launcher._gui_cannot_open(ModuleNotFoundError("No module named 'PyQt6'", name="PyQt6")))
        self.assertTrue(launcher._gui_cannot_open(OSError("Could not load the Qt platform plugin 'xcb'")))
        self.assertFalse(launcher._gui_cannot_open(ValueError("unrelated bug")))

        with mock.patch.dict(os.environ, {"INNIOASIS_NO_CLI_FALLBACK": "1"}, clear=False):
            self.assertFalse(launcher._can_auto_fallback_to_cli())
        with mock.patch.dict(os.environ, {"INNIOASIS_CLI_FALLBACK_ACTIVE": "1", "INNIOASIS_ALLOW_CLI_FALLBACK": "1"}, clear=False):
            self.assertFalse(launcher._can_auto_fallback_to_cli())
        with mock.patch.dict(os.environ, {"INNIOASIS_GUI_PROBE": "1", "INNIOASIS_ALLOW_CLI_FALLBACK": "1"}, clear=False):
            self.assertFalse(launcher._can_auto_fallback_to_cli())
        with mock.patch.dict(os.environ, {"INNIOASIS_ALLOW_CLI_FALLBACK": "1"}, clear=False):
            os.environ.pop("INNIOASIS_NO_CLI_FALLBACK", None)
            os.environ.pop("INNIOASIS_CLI_FALLBACK_ACTIVE", None)
            os.environ.pop("INNIOASIS_GUI_PROBE", None)
            with mock.patch.object(sys, "argv", ["launcher.py"]):
                self.assertTrue(launcher._can_auto_fallback_to_cli())

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "handoff.json"
            with mock.patch.dict(
                os.environ,
                {"INNIOASIS_HANDOFF_PATH": str(path), "INNIOASIS_ALLOW_CLI_FALLBACK": "1"},
                clear=False,
            ):
                os.environ.pop("INNIOASIS_NO_CLI_FALLBACK", None)
                os.environ.pop("INNIOASIS_CLI_FALLBACK_ACTIVE", None)
                os.environ.pop("INNIOASIS_GUI_PROBE", None)
                with mock.patch.object(launcher, "_start_text_session", return_value=42) as start_tui:
                    with mock.patch.object(sys, "argv", ["launcher.py"]):
                        rc = launcher._fall_back_from_window(ModuleNotFoundError("No module named 'PySide6'", name="PySide6"))
                self.assertEqual(rc, 42)
                start_tui.assert_called_once_with(resume=True)
                self.assertEqual(session.load_session_handoff()["reason"], "qt-startup-failure")

    def test_console_modules_stay_qt_free(self):
        code = (
            "import src.console.catalog, src.console.controls, src.console.releases, "
            "src.console.flash_errors, src.console.progress, src.console.session, "
            "src.console.cli, src.tui_session, sys\n"
            "assert 'PySide6' not in sys.modules\n"
            "assert 'shiboken6' not in sys.modules\n"
            "print('qt-free')\n"
        )
        result = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("qt-free", result.stdout)


if __name__ == "__main__":
    unittest.main()
