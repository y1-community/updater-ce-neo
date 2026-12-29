"""Conversational install-wizard answers: text pills, How? takeover, Keep settings.

The wizard no longer shows round X / tick chips or segmented pairs inside the
progress card. Its answers are suggested-reply text pills; the top-bar
segmented control stays for navigation.
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from src.i18n import tr, translator  # noqa: E402
from src.ui.flash_page import FlashPage, _AnswerPill  # noqa: E402


def _app():
    return QApplication.instance() or QApplication(["--platform", "offscreen"])


def test_power_off_offers_conversational_pills_without_round_chips():
    from src.ui import flash_page as flash_page_module

    app = _app()
    translator().set_language("en")
    # Seen before: subsequent installs keep the compact prompt + How? pill.
    flash_page_module._set_hint_seen("paperclip", True)
    page = FlashPage()
    try:
        page.set_model("Y1")
        page.show_power_off_prompt()
        app.processEvents()

        for attr in ("_wait_continue_btn", "_wait_how_btn", "_wait_cancel_btn"):
            assert isinstance(getattr(page, attr), _AnswerPill), attr
        assert page._wait_continue_btn.text() == tr("flash_i_have_done_this")
        assert page._wait_how_btn.text() == tr("flash_paperclip_help")
        assert page._wait_cancel_btn.text() == tr("btn_cancel")
        assert not page._wait_how_btn.isHidden()
        assert page._wait_how_btn.isEnabled()

        # No round icon chip survives in the waiting card head.
        head_widgets = [
            page._wait_head.box.itemAt(i).widget()
            for i in range(page._wait_head.box.count())
            if page._wait_head.box.itemAt(i).widget() is not None
        ]
        assert not any(type(w).__name__ == "_RoundNextButton" for w in head_widgets)
        assert not page._wait_answers_row.isHidden()
        assert len(page._wait_answers_row.findChildren(_AnswerPill)) == 3
    finally:
        page.close()
        app.processEvents()


def test_how_expands_advice_below_the_kept_heading_without_back():
    from src.ui import flash_page as flash_page_module

    app = _app()
    translator().set_language("en")
    flash_page_module._set_hint_seen("paperclip", True)
    page = FlashPage()
    try:
        page.set_model("Y2")
        page.resize(900, 600)
        page.show()
        page.show_power_off_prompt()
        app.processEvents()

        page._wait_how_btn.click()
        app.processEvents()
        assert page._paperclip_revealed is True
        assert not page._paperclip_hint_host.isHidden()
        assert "Y2" in page._paperclip_sentence
        # No Back pill: the heading stays visible while the advice expands.
        assert page._wait_how_btn.isHidden()
        assert not page._wait_question_label.isHidden()
        assert "Power off and disconnect your Y2" in page._wait_question_label.text()

        page._on_paperclip_got_it()
        app.processEvents()
        assert page._paperclip_revealed is False
        assert page._paperclip_hint_host.isHidden()
        assert page._wait_how_btn.text() == tr("flash_paperclip_help")
        assert not page._wait_question_label.isHidden()
    finally:
        page.close()
        app.processEvents()


def test_keep_settings_is_a_yes_no_step_before_the_continue_callback():
    app = _app()
    translator().set_language("en")
    page = FlashPage()
    try:
        page.set_model("Y1")
        page.set_has_userdata(True)
        page.show_power_off_prompt()
        called = []
        page.on_power_off_continue(lambda: called.append(page.keep_data_checked()))

        page._wait_continue_btn.click()
        app.processEvents()
        assert called == []
        assert page._wait_copy == "keep_settings"
        assert page._keep_data_question_active is True
        assert page._wait_question_label.text() == tr("flash_keep_settings_question")
        assert "Y1" in page._keep_data_hint.text()
        assert page._wait_continue_btn.text() == tr("btn_yes")
        assert page._wait_cancel_btn.text() == tr("btn_no")
        assert page._wait_continue_btn._symbol in ("check", "circle")
        assert page._wait_cancel_btn._symbol == "cancel"
        assert page._wait_how_btn.isHidden()
        assert page._keep_data_cb.isHidden()

        page._wait_cancel_btn.click()
        app.processEvents()
        assert called == [False]
        assert page._keep_data_cb.isChecked() is False
        assert page._keep_data_question_answered is True
    finally:
        page.close()
        app.processEvents()


def test_keep_settings_yes_keeps_data_and_uses_model_specific_explainer():
    app = _app()
    translator().set_language("en")
    page = FlashPage()
    try:
        page.set_model("Y2")
        page.set_has_userdata(True)
        page.show_power_off_prompt()
        called = []
        page.on_power_off_continue(lambda: called.append(page.keep_data_checked()))
        page._wait_continue_btn.click()
        app.processEvents()
        assert "internal storage" in page._keep_data_hint.text()
        page._wait_continue_btn.click()
        app.processEvents()
        assert called == [True]
        assert page._keep_data_cb.isChecked() is True
    finally:
        page.close()
        app.processEvents()


def test_keep_settings_is_skipped_when_unavailable_or_format_all():
    app = _app()
    translator().set_language("en")
    for setup in ("no_userdata", "format_all", "unavailable"):
        page = FlashPage()
        try:
            page.set_model("Y1")
            if setup == "no_userdata":
                page.set_has_userdata(False)
            elif setup == "format_all":
                page.set_has_userdata(True)
                page.set_format_all_required(True)
            else:
                page.set_has_userdata(True)
                page.set_keep_data_available(False)
            page.show_power_off_prompt()
            called = []
            page.on_power_off_continue(lambda: called.append(True))
            page._wait_continue_btn.click()
            app.processEvents()
            assert called == [True], setup
            assert page._wait_copy != "keep_settings", setup
        finally:
            page.close()
            app.processEvents()


def test_connect_offers_it_wont_connect_inline_help():
    app = _app()
    translator().set_language("en")
    page = FlashPage()
    try:
        page.set_model("A5")
        page.resize(900, 600)
        page.show()
        page.show_connect_search()
        app.processEvents()

        assert page._wait_how_btn.text() == tr("flash_action_not_connecting")
        assert page._wait_continue_btn.text() == tr("flash_i_have_done_this")
        assert not page._wait_continue_btn.isEnabled()
        page._wait_how_btn.click()
        app.processEvents()
        assert page._paperclip_revealed is True
        assert not page._paperclip_hint_host.isHidden()
        assert "power button" in page._paperclip_sentence
        assert "USB cable is disconnected" in page._paperclip_sentence
        assert "ready to install software" in page._paperclip_sentence
        assert page._wait_how_btn.isHidden()
        page._on_paperclip_got_it()
        app.processEvents()
        assert page._paperclip_hint_host.isHidden()
    finally:
        page.close()
        app.processEvents()


def test_firmware_questions_use_text_confirm_cancel_pills():
    app = _app()
    translator().set_language("en")
    page = FlashPage()
    try:
        page.show_keep_data_confirmation("Is Rondo installed?", "hint", (), selected="Rondo")
        assert page._wait_continue_btn.text() == tr("btn_yes")
        assert page._wait_cancel_btn.text() == tr("btn_no")
        assert page._wait_continue_btn.toolTip() == tr("btn_yes")
        assert page._wait_cancel_btn.toolTip() == tr("btn_no")

        page.show_keep_data_confirmation(
            "Which software is running?",
            "hint",
            ("Original Software", "Rockbox", "Other software"),
            selected="Rockbox",
        )
        assert page._wait_continue_btn.text() == tr("btn_next")
        assert page._wait_cancel_btn.text() == tr("btn_cancel")
        assert page.keep_data_confirm_choice() == "Rockbox"
    finally:
        page.close()
        app.processEvents()
