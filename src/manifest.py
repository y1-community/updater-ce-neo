"""Live firmware catalogue manifest (``slidia_manifest.xml``).

Updater CE consumes ``https://innioasis.app/slidia_manifest.xml`` at runtime as
its authoritative catalogue; the static table in ``catalog.py`` is only the
offline first-run fallback. This module fetches, parses, and caches that live
manifest (24 h TTL, per-user) and hands the resulting ``FirmwarePackage`` list
to ``catalog.set_live_catalog``.

Manifest format (attributes on ``<package/>`` elements):

    <package name="Original Software" repo="y1-community/y1-stock-rom"
             device="Y1" url="..." type="img" handler="Custom Firmware" />

``brand`` (optional) tags a package with the brand it belongs to and wins
over the device registry. Entries without it take the registry's brand for
their model; an unknown model counts as Innioasis (see
``catalog.package_brand``).

``project_site``, ``www_url``, ``chat_url`` (or its ``help_url`` alias),
``issues_url``, ``author`` and ``author_url`` credit the firmware and power the
header action buttons above the release notes. Every URL attribute accepts the
case-insensitive opt-out value ``none`` (also ``no``, ``off`` or ``false``): an
explicit opt-out hides that button and suppresses automatic fallback, while an
unset or empty attribute keeps legacy derivation.
``software_site_url`` opens ``www_url`` or ``project_site``, falling back to
``post_install`` and then ``repo``. ``firmware_website_url`` skips direct GitHub
repo pages in ``post_install`` / ``post_install_2`` (while keeping
``*.github.io`` sites). ``firmware_issues_url`` prefers ``issues_url`` then
``https://github.com/<repo>/issues``. ``firmware_chat_url`` returns
``chat_url`` only when published. ``author_profile_url`` prefers
``author_url`` then the GitHub owner of ``repo``; ``author_url="none"`` (or
``author="none"``) hides the author action instead of deriving a profile.
Every off-site click goes through ``open_browser``, which uses the site
forwarder.

``portable_zips`` (or the legacy ``portable_zip``) names one or more
Portable Flashing Zip Packager mirrors for the release, comma separated. The
catalogue then downloads the portable package a mirror built for the current
platform instead of the plain firmware zip (see ``portable.py``).

Only ``type="img"`` / ``handler="Custom Firmware"`` packages for Y1/Y2 are
turned into firmware entries; the app-update placeholder package is skipped
(our own update checker handles app updates).
"""

import dataclasses
import logging
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from .network import requests_module

from .catalog import FirmwarePackage
from .portable import parse_mirror_repos
from .config import (
    CATALOG_CACHE_DIR_NAME,
    CATALOG_MANIFEST_URLS,
    resolve_firmware_repo,
)

logger = logging.getLogger(__name__)

MANIFEST_CACHE_TTL_SECONDS = 5 * 60  # 5 min, same cadence as online_data
SKIPPED_UPDATE_REPO = "Please-Click/Updates-Available"
REQUEST_TIMEOUT = 12

_CACHE_DIR_NAME = CATALOG_CACHE_DIR_NAME  # "catalog"


def _cache_root() -> Path:
    import os
    import sys

    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    d = base / "innioasis-updater" / ".cache" / _CACHE_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def _cache_file() -> Path:
    return _cache_root() / "slidia_manifest.xml"


def _slug_for(name: str, device: str) -> str:
    import re

    base = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return f"{base}-{device.lower()}" if base else f"pkg-{device.lower()}"


def _normalize_hw_types(value) -> str:
    """Read A/B hardware revisions from a manifest support field.

    Accepts ``A``, ``Type A``, ``A,B`` and similar spellings. Empty means
    the package is offered for every revision of its model.
    """
    labels = re.findall(r"(?<![A-Za-z])([AB])(?![A-Za-z])", str(value or "").upper())
    return ",".join(dict.fromkeys(labels))


_START_TAG_RE = re.compile(r"<([A-Za-z_][\w:.-]*)([^<>]*?)(/?)>", re.DOTALL)
_ATTRIBUTE_RE = re.compile(r"""([A-Za-z_][\w:.-]*)\s*=\s*("[^"]*"|'[^']*')""", re.DOTALL)


def _dedupe_duplicate_attributes(xml_text: str) -> str:
    """Drop repeated attributes from start tags, keeping the first value.

    ``slidia_manifest.xml`` has shipped with ``derivative`` written twice on a
    package. XML rejects that outright, which used to discard the whole live
    catalogue and its Keep Data family information. The repaired copy is only
    used after the normal parse fails.
    """

    def repair_tag(match) -> str:
        tag, body, close = match.group(1), match.group(2) or "", match.group(3) or ""
        seen: set[str] = set()

        def keep_attribute(attribute) -> str:
            name = attribute.group(1).casefold()
            if name in seen:
                return ""
            seen.add(name)
            return attribute.group(0)

        body = _ATTRIBUTE_RE.sub(keep_attribute, body)
        return f"<{tag}{body}{close}>"

    return _START_TAG_RE.sub(repair_tag, xml_text)


#: Comments, CDATA, declarations and ordinary start/end/self-closing tags.
_MARKUP_RE = re.compile(
    r"<!--.*?-->|<!\[CDATA\[.*?\]\]>|<\?.*?\?>|"
    r"<(?P<closing>/)?(?P<name>[A-Za-z0-9_:.-]+)"
    r"(?P<attrs>(?:'[^']*'|\"[^\"]*\"|[^>])*?)(?P<selfclose>/)?>",
    re.S,
)


def _close_unterminated_elements(xml_text: str) -> str:
    """Self-close the start tags a manifest wrote without their ``/>``.

    The live ``slidia_manifest.xml`` has shipped a ``<package/>`` row written
    with a bare ``>``. XML cannot represent that (the closing root tag then
    does not match) and the whole catalogue used to be discarded, which is
    what left a stale bundled copy deciding which systems a dropdown offered.
    Every row after the broken one is complete on its own, so the repair closes
    the stray start tag where a closing tag proves it was never finished and
    reparses. A document whose own closing tags all match is returned
    untouched, and nothing here invents content for a truncated file.
    """
    stack: list[tuple[str, int]] = []
    #: Index of the ``>`` of each start tag that turned out unterminated.
    fixes: list[int] = []
    for match in _MARKUP_RE.finditer(xml_text):
        name = match.group("name")
        if not name:
            continue  # comment, CDATA or declaration
        if match.group("closing"):
            if not stack:
                continue
            if stack[-1][0] == name:
                stack.pop()
                continue
            for index in range(len(stack) - 1, -1, -1):
                if stack[index][0] != name:
                    continue
                fixes.extend(end for _name, end in stack[index + 1:])
                del stack[index:]
                break
            continue
        if match.group("selfclose"):
            continue
        stack.append((name, match.end() - 1))
    if not fixes:
        return xml_text
    repaired = xml_text
    for position in sorted(set(fixes), reverse=True):
        repaired = f"{repaired[:position]}/{repaired[position:]}"
    return repaired


def parse_manifest_xml(xml_text: str):
    """Parse ``<package/>`` entries into ``FirmwarePackage`` objects.

    Returns a list; invalid/irrelevant entries are skipped (never raises).
    A manifest with repeated attributes is retried with the duplicate values
    removed, so one typo cannot hide the whole catalogue.
    """
    entries = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        parse_error = e
        root = None
        deduped = _dedupe_duplicate_attributes(xml_text)
        for candidate, note in (
            (deduped, "duplicate attributes"),
            (_close_unterminated_elements(deduped), "unterminated elements"),
        ):
            if candidate == xml_text:
                continue
            try:
                root = ET.fromstring(candidate)
            except ET.ParseError:
                continue
            logger.warning(
                "slidia_manifest.xml did not parse (%s); parsed repaired copy (%s)",
                parse_error,
                note,
            )
            break
        if root is None:
            logger.error("slidia_manifest.xml parse failed: %s", parse_error)
            return entries
    for node in root.iter():
        local_name = node.tag.split("}", 1)[-1].split(":", 1)[-1] if node.tag else ""
        if local_name != "package":
            continue
        entries.extend(_packages_from_mapping(node.attrib, description=(node.text or "").strip()))
    return entries


def _http_url(value) -> str:
    """Return *value* when it is an http(s) URL, otherwise an empty string."""
    text = str(value or "").strip()
    lowered = text.lower()
    if lowered.startswith("https://") or lowered.startswith("http://"):
        return text
    return ""


#: Stored marker for an explicitly hidden action link. Kept in the package
#: field (and the cache) so an opt-out never falls back to repo derivation.
URL_OPT_OUT = "none"
_URL_OPT_OUT_VALUES = frozenset({"none", "no", "off", "false"})


def _is_opt_out(value) -> bool:
    """True when *value* explicitly asks for no link, not merely unset."""
    return str(value or "").strip().lower() in _URL_OPT_OUT_VALUES


def _manifest_url(value) -> str:
    """Normalize a manifest URL attribute, preserving explicit opt-outs."""
    if _is_opt_out(value):
        return URL_OPT_OUT
    return _http_url(value)


def _credit_fields(mapping: dict) -> tuple[str, str, str, str, str, str]:
    """Read the six credit/action attributes shared by XML, feed and cache."""
    project_site = _manifest_url(mapping.get("project_site") or "")
    www_url = _manifest_url(mapping.get("www_url") or "")
    chat_url = _manifest_url(mapping.get("chat_url") or mapping.get("help_url") or "")
    issues_url = _manifest_url(mapping.get("issues_url") or "")
    raw_author = str(mapping.get("author") or "").strip()
    author = "" if _is_opt_out(raw_author) else raw_author
    raw_author_url = str(mapping.get("author_url") or "").strip()
    if _is_opt_out(raw_author_url):
        author_url = URL_OPT_OUT
    elif raw_author_url:
        author_url = _http_url(raw_author_url)
    elif _is_opt_out(raw_author):
        author_url = URL_OPT_OUT
    else:
        author_url = ""
    return project_site, www_url, chat_url, issues_url, author, author_url


def _packages_from_mapping(mapping: dict, description: str = "") -> list[FirmwarePackage]:
    """Convert a single manifest ``<package/>`` attribute dict or JSON feed
    package object into one or more ``FirmwarePackage`` entries."""
    out: list[FirmwarePackage] = []
    try:
        name = str(mapping.get("name") or "").strip()
        repo = str(mapping.get("repo") or "").strip()
        raw_device = str(mapping.get("device") or mapping.get("model") or "").strip()
        handler = str(mapping.get("handler") or "").strip()
        ptype = str(mapping.get("type") or "").strip()
        brand = str(mapping.get("brand") or "").strip()
        icon = str(mapping.get("icon") or "").strip()
        image = str(mapping.get("image") or "").strip()
        icon_dark = str(mapping.get("icon_dark") or mapping.get("image_dark") or "").strip()
        min_version = str(mapping.get("min_version") or mapping.get("min_app_version") or "").strip()
        raw_pkg_name = str(mapping.get("package_name") or mapping.get("package") or "").strip()
        # Per-model and per-revision archive names: package_name_y2,
        # package_name_y1_type_b, package_name_timmkoo_a5. The suffix is kept
        # verbatim, so a model or brand a future manifest adds needs no parser
        # change here; catalog.package_name_for() resolves it.
        package_names = {}
        for _key, _value in mapping.items():
            _key_lower = str(_key or "").strip().lower()
            if not _key_lower.startswith("package_name_") or _key_lower == "package_name":
                continue
            _suffix = _key_lower[len("package_name_") :].strip()
            _text = str(_value or "").strip()
            if _suffix and _text:
                package_names[_suffix] = _text
        post_install = str(mapping.get("post_install") or "").strip()
        post_install_2 = str(
            mapping.get("post_install2") or mapping.get("post_install_2") or ""
        ).strip()
        portable_zips = ", ".join(
            parse_mirror_repos(
                str(mapping.get("portable_zips") or mapping.get("portable_zip") or "")
            )
        )
        raw_deriv = mapping.get("derivative")
        if isinstance(raw_deriv, bool):
            derivative = ""
        else:
            derivative = str(raw_deriv or "").strip()
            if derivative.lower() in ("false", "0", "none"):
                derivative = ""
        info_repo = str(mapping.get("info_repo") or "").strip()
        apk_repo = str(mapping.get("apk_repo") or "").strip()
        install_first = str(mapping.get("install_first") or "").strip()
        install_first_version = str(
            mapping.get("install_first_version") or ""
        ).strip()
        install_first_when = str(mapping.get("install_first_when") or "").strip()
        raw_ifo = mapping.get("install_first_once")
        if isinstance(raw_ifo, bool):
            install_first_once = raw_ifo
        else:
            install_first_once = str(raw_ifo or "").strip().lower() in (
                "true",
                "1",
                "yes",
            )
        raw_kdofi = mapping.get("keep_data_on_first_install")
        if isinstance(raw_kdofi, bool):
            keep_data_on_first_install = raw_kdofi
        else:
            keep_data_on_first_install = str(raw_kdofi or "").strip().lower() in (
                "true",
                "1",
                "yes",
            )
        raw_dnkd = mapping.get("do_not_keep_data")
        if raw_dnkd is None:
            raw_dnkd = mapping.get("no_keep_data")
        if isinstance(raw_dnkd, bool):
            do_not_keep_data = raw_dnkd
        else:
            do_not_keep_data = str(raw_dnkd or "").strip().lower() in ("true", "1", "yes")
        
        raw_pio = mapping.get("post_install_once")
        if isinstance(raw_pio, bool):
            post_install_once = raw_pio
        else:
            post_install_once = str(raw_pio or "").strip().lower() in ("true", "1", "yes")

        raw_pmt = mapping.get("PMT_format_needed", mapping.get("pmt_format_needed"))
        if isinstance(raw_pmt, bool):
            pmt_format_needed = raw_pmt
        else:
            pmt_format_needed = str(raw_pmt or "").strip().lower() in ("true", "1", "yes")

        raw_rtpf = mapping.get("rb_themes_path_fix")
        if raw_rtpf is None:
            rb_themes_path_fix = None
        elif isinstance(raw_rtpf, bool):
            rb_themes_path_fix = raw_rtpf
        else:
            val = str(raw_rtpf).strip().lower()
            if val in ("true", "1", "yes"):
                rb_themes_path_fix = True
            elif val in ("false", "0", "no"):
                rb_themes_path_fix = False
            else:
                rb_themes_path_fix = None

        raw_rap = mapping.get("is_rockbox_android_port")
        if raw_rap is None and str(
            mapping.get("is_rockbox_android_false") or ""
        ).strip().lower() in ("true", "1", "yes"):
            # Older/alternative spelling: "this is not an Android ADB port".
            raw_rap = False
        if raw_rap is None:
            is_rockbox_android_port = None
        elif isinstance(raw_rap, bool):
            is_rockbox_android_port = raw_rap
        else:
            val = str(raw_rap).strip().lower()
            if val in ("true", "1", "yes"):
                is_rockbox_android_port = True
            elif val in ("false", "0", "no"):
                is_rockbox_android_port = False
            else:
                is_rockbox_android_port = None

        raw_rp = mapping.get("is_rockbox_port")
        if raw_rp is None:
            is_rockbox_port = None
        elif isinstance(raw_rp, bool):
            is_rockbox_port = raw_rp
        else:
            val = str(raw_rp).strip().lower()
            if val in ("true", "1", "yes"):
                is_rockbox_port = True
            elif val in ("false", "0", "no"):
                is_rockbox_port = False
            else:
                is_rockbox_port = None

        raw_rnt = mapping.get("rockbox_no_themes")
        if isinstance(raw_rnt, bool):
            rockbox_no_themes = raw_rnt
        else:
            rockbox_no_themes = str(raw_rnt or "").strip().lower() in (
                "true",
                "1",
                "yes",
            )
        rockbox_folder_path = str(mapping.get("rockbox_folder_path") or "")
        rockbox_folder_path = rockbox_folder_path.replace("\\", "/").strip().strip("/")

        def _bool_attr(*keys: str) -> bool:
            for key in keys:
                raw_val = mapping.get(key)
                if isinstance(raw_val, bool):
                    if raw_val:
                        return True
                elif str(raw_val or "").strip().lower() in ("true", "1", "yes"):
                    return True
            return False

        is_240p_themes = _bool_attr(
            "is_240p_themes",
            "is_rb_240p_themes",
            "is_rockbox_240p_themes",
            "is_240p_rockbox",
        )
        is_240p_rockbox = is_240p_themes
        raw_hw_type = (
            mapping.get("supported_types")
            or mapping.get("supported_device_types")
            or mapping.get("hardware_type")
            or mapping.get("hw_type")
            or mapping.get("device_types")
            or ""
        )
        hw_type = _normalize_hw_types(raw_hw_type)
        if str(mapping.get("type_a_only") or "").strip().lower() in ("true", "1", "yes"):
            hw_type = "A"
        elif str(mapping.get("type_b_only") or "").strip().lower() in ("true", "1", "yes"):
            hw_type = "B"
        desc = str(mapping.get("description") or description or "").strip()
        type_a_asset = str(mapping.get("type_a_asset") or "").strip()
        type_b_asset = str(mapping.get("type_b_asset") or "").strip()
        asset_pattern = str(mapping.get("asset_pattern") or "").strip()
        raw_slug = str(mapping.get("slug") or "").strip()
        project_site, www_url, chat_url, issues_url, author, author_url = _credit_fields(mapping)
    except Exception:
        return out

    if not name or not repo or not raw_device:
        return out
    if repo.lower() == SKIPPED_UPDATE_REPO.lower():
        return out
    if ptype and ptype.lower() not in ("img", "firmware", "rom"):
        return out
    if handler and "firmware" not in handler.lower():
        return out
    if min_version:
        from .config import APP_VERSION
        from .updates import parse_version
        cur_v = parse_version(APP_VERSION)
        req_v = parse_version(min_version)
        if cur_v and req_v and cur_v < req_v:
            return out

    devices = [d.strip().upper() for d in raw_device.split(",") if d.strip()]
    for device in devices:
        pkg_name = raw_pkg_name
        if not pkg_name:
            pkg_name = "rom.zip" if device == "Y1" else f"rom_{device.lower()}.zip"
        slug = raw_slug if (raw_slug and len(devices) == 1) else _slug_for(name, device)
        out.append(
            FirmwarePackage(
                slug=slug,
                name=name,
                model=device,
                repo=resolve_firmware_repo(repo),
                package_name=pkg_name,
                package_names=dict(package_names),
                description=desc,
                icon=icon,
                icon_dark=icon_dark,
                image=image,
                post_install=post_install,
                post_install_2=post_install_2,
                derivative=resolve_firmware_repo(derivative) if derivative else "",
                info_repo=resolve_firmware_repo(info_repo) if info_repo else "",
                apk_repo=apk_repo,
                do_not_keep_data=do_not_keep_data,
                post_install_once=post_install_once,
                pmt_format_needed=pmt_format_needed,
                type_a_asset=type_a_asset,
                type_b_asset=type_b_asset,
                hw_type=hw_type,
                is_240p_rockbox=is_240p_rockbox,
                is_240p_themes=is_240p_themes,
                rockbox_folder_path=rockbox_folder_path,
                rockbox_no_themes=rockbox_no_themes,
                asset_pattern=asset_pattern,
                portable_zips=portable_zips,
                brand=brand,
                install_first=(
                    resolve_firmware_repo(install_first) if install_first else ""
                ),
                install_first_version=install_first_version,
                install_first_when=install_first_when,
                install_first_once=install_first_once,
                keep_data_on_first_install=keep_data_on_first_install,
                rb_themes_path_fix=rb_themes_path_fix,
                is_rockbox_android_port=is_rockbox_android_port,
                is_rockbox_port=is_rockbox_port,
                project_site=project_site,
                www_url=www_url,
                chat_url=chat_url,
                issues_url=issues_url,
                author=author,
                author_url=author_url,
            )
        )
    return out


def parse_manifest_packages(packages_data: list) -> list[FirmwarePackage]:
    """Parse package dicts from ``firmware-releases.json`` / ``firmware-feed.xml``."""
    entries: list[FirmwarePackage] = []
    for item in packages_data or []:
        if isinstance(item, dict):
            entries.extend(_packages_from_mapping(item))
    return entries


def catalogue_repos() -> list[str]:
    """Firmware repositories the catalogue lists, for a reachability check.

    ``slidia_manifest.xml`` is authoritative; the static table in ``catalog.py``
    covers a first run that has never fetched it.
    """
    repos: list[str] = []
    for entry in (load_cached_manifest() or []):
        repo = (getattr(entry, "repo", "") or "").strip()
        if repo and repo not in repos:
            repos.append(repo)
    if not repos:
        try:
            from .catalog import _catalog_packages

            for entry in _catalog_packages():
                repo = (getattr(entry, "repo", "") or "").strip()
                if repo and repo not in repos:
                    repos.append(repo)
        except Exception:
            pass
    return repos


def _fetch_xml(url: str) -> str:
    resp = requests_module().get(url, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    return resp.text


def fetch_manifest():
    """Fetch + parse the live manifest (primary URL, then fallback, then
    ``innioasis.app`` static feeds).

    Returns a list of ``FirmwarePackage`` or ``None`` when all sources fail.
    """
    for url in CATALOG_MANIFEST_URLS:
        try:
            text = _fetch_xml(url)
            entries = parse_manifest_xml(text)
            if entries:
                logger.info("Live catalog: %d packages from %s", len(entries), url)
                return with_bundled_credits(entries)
        except Exception as e:
            logger.debug("Manifest fetch failed for %s: %s", url, e)

    try:
        from . import feed_fallback

        feed_pkgs = feed_fallback.get_packages_from_feed(force_refresh=True)
        entries = parse_manifest_packages(feed_pkgs)
        if entries:
            logger.info("Live catalog: %d packages from innioasis.app fallback feed", len(entries))
            return with_bundled_credits(entries)
    except Exception as e:
        logger.debug("Fallback feed manifest lookup failed: %s", e)

    return None


def cache_manifest(entries):
    """Persist the parsed manifest so offline launches reuse it."""
    try:
        import json

        data = [
            {"name": e.name, "repo": e.repo, "device": e.model,
             "package_name": e.package_name,
             "package_names": getattr(e, "package_names", {}) or {},
             "slug": e.slug,
             "portable_zips": getattr(e, "portable_zips", "") or "",
             "asset_pattern": getattr(e, "asset_pattern", "") or "",
             "type_a_asset": getattr(e, "type_a_asset", "") or "",
             "type_b_asset": getattr(e, "type_b_asset", "") or "",
             "hw_type": getattr(e, "hw_type", "") or "",
             "is_240p_rockbox": bool(getattr(e, "is_240p_rockbox", False)),
             "is_240p_themes": bool(getattr(e, "is_240p_themes", False) or getattr(e, "is_240p_rockbox", False)),
             "rb_themes_path_fix": getattr(e, "rb_themes_path_fix", None),
             "is_rockbox_android_port": getattr(e, "is_rockbox_android_port", None),
             "is_rockbox_port": getattr(e, "is_rockbox_port", None),
             "rockbox_folder_path": getattr(e, "rockbox_folder_path", "") or "",
             "rockbox_no_themes": bool(getattr(e, "rockbox_no_themes", False)),
             "icon": getattr(e, "icon", "") or "",
             "icon_dark": getattr(e, "icon_dark", "") or "",
             "image": getattr(e, "image", "") or "",
             "post_install": getattr(e, "post_install", "") or "",
             "post_install_2": getattr(e, "post_install_2", "") or "",
             "derivative": getattr(e, "derivative", "") or "",
             "info_repo": getattr(e, "info_repo", "") or "",
             "apk_repo": getattr(e, "apk_repo", "") or "",
             "brand": getattr(e, "brand", "") or "",
             "install_first": getattr(e, "install_first", "") or "",
             "install_first_version": getattr(e, "install_first_version", "") or "",
             "install_first_when": getattr(e, "install_first_when", "") or "",
             "install_first_once": bool(getattr(e, "install_first_once", False)),
             "keep_data_on_first_install": bool(getattr(e, "keep_data_on_first_install", False)),
             "do_not_keep_data": bool(getattr(e, "do_not_keep_data", False)),
             "post_install_once": bool(getattr(e, "post_install_once", False)),
             "PMT_format_needed": bool(getattr(e, "pmt_format_needed", False)),
             "description": getattr(e, "description", "") or "",
             "project_site": getattr(e, "project_site", "") or "",
             "www_url": getattr(e, "www_url", "") or "",
             "chat_url": getattr(e, "chat_url", "") or "",
             "issues_url": getattr(e, "issues_url", "") or "",
             "author": getattr(e, "author", "") or "",
             "author_url": getattr(e, "author_url", "") or ""}
            for e in entries
        ]
        _cache_root().joinpath("packages.json").write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8"
        )
    except Exception as e:
        logger.debug("Manifest cache write failed: %s", e)


def load_cached_manifest(max_age=MANIFEST_CACHE_TTL_SECONDS):
    """Restore the last parsed manifest from disk (None when stale/missing).

    ``max_age=None`` ignores the freshness window: the window seeds its
    catalogue from this copy before the UI is built, where an old catalogue is
    still better than none (the worker replaces it as soon as it has the live
    one, and every attribute it carries applies to the first click).
    """
    try:
        import json

        path = _cache_root() / "packages.json"
        if not path.exists():
            return None
        if max_age is not None and (time.time() - path.stat().st_mtime) > max_age:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if (
            isinstance(data, list)
            and data
            and not any(isinstance(e, dict) and "is_240p_themes" in e for e in data)
        ):
            # Cache predates is_240p_themes parsing: expire timed reads so the
            # updated bundled snapshot / live manifest repopulates the flag.
            if max_age is not None:
                return None
            # For offline/seed reads (max_age=None), backfill is_240p_themes
            # from the bundled snapshot so upgraded users never lose the flag.
            try:
                snap = load_snapshot_manifest() or []
                snap_240p = {
                    (str(s.repo or "").lower(), str(s.model or "").upper()): bool(
                        getattr(s, "is_240p_themes", False) or getattr(s, "is_240p_rockbox", False)
                    )
                    for s in snap
                }
                for e in data:
                    if isinstance(e, dict):
                        k = (str(e.get("repo", "")).lower(), str(e.get("device", "")).upper())
                        if snap_240p.get(k):
                            e["is_240p_themes"] = True
                            e["is_240p_rockbox"] = True
            except Exception:
                pass
        entries = []
        for e in data:
            if not (e.get("name") and e.get("repo")):
                continue
            project_site, www_url, chat_url, issues_url, author, author_url = _credit_fields(e)
            entries.append(FirmwarePackage(
                slug=e.get("slug", ""), name=e.get("name", ""),
                model=e.get("device", ""), repo=e.get("repo", ""),
                package_name=e.get("package_name", "rom.zip"),
                package_names=dict(e.get("package_names") or {}),
                portable_zips=e.get("portable_zips", "") or "",
                asset_pattern=e.get("asset_pattern", "") or "",
                type_a_asset=e.get("type_a_asset", "") or "",
                type_b_asset=e.get("type_b_asset", "") or "",
                hw_type=e.get("hw_type", "") or "",
                is_240p_rockbox=bool(e.get("is_240p_rockbox", False) or e.get("is_240p_themes", False)),
                is_240p_themes=bool(e.get("is_240p_themes", False) or e.get("is_240p_rockbox", False)),
                rb_themes_path_fix=e.get("rb_themes_path_fix", None),
                is_rockbox_android_port=e.get("is_rockbox_android_port", None),
                is_rockbox_port=e.get("is_rockbox_port", None),
                rockbox_folder_path=e.get("rockbox_folder_path", "") or "",
                rockbox_no_themes=bool(e.get("rockbox_no_themes", False)),
                icon=e.get("icon", "") or "",
                icon_dark=e.get("icon_dark", "") or "",
                image=e.get("image", "") or "",
                post_install=e.get("post_install", "") or "",
                post_install_2=e.get("post_install_2", "") or "",
                derivative=e.get("derivative", "") or "",
                info_repo=e.get("info_repo", "") or "",
                apk_repo=e.get("apk_repo", "") or "",
                brand=e.get("brand", "") or "",
                install_first=e.get("install_first", "") or "",
                install_first_version=e.get("install_first_version", "") or "",
                install_first_when=e.get("install_first_when", "") or "",
                install_first_once=bool(e.get("install_first_once", False)),
                keep_data_on_first_install=bool(e.get("keep_data_on_first_install", False)),
                do_not_keep_data=bool(e.get("do_not_keep_data", False)),
                post_install_once=bool(e.get("post_install_once", False)),
                pmt_format_needed=bool(
                    e.get("PMT_format_needed", e.get("pmt_format_needed", False))
                ),
                description=e.get("description", "") or "",
                project_site=project_site,
                www_url=www_url,
                chat_url=chat_url,
                issues_url=issues_url,
                author=author,
                author_url=author_url,
            ))
        return with_bundled_credits(entries)
    except Exception as e:
        logger.debug("Manifest cache read failed: %s", e)
        return None


def _is_github_repo_url(url) -> bool:
    """True when *url* points directly to a ``github.com/<owner>/<repo>`` page.

    GitHub Pages sites (``*.github.io``) return False because they are
    standalone project websites rather than direct repository pages.
    """
    cleaned = _http_url(url)
    if not cleaned:
        return False
    try:
        from urllib.parse import urlsplit

        parsed = urlsplit(cleaned)
    except Exception:
        return False
    host = (parsed.hostname or "").lower()
    if host not in ("github.com", "www.github.com"):
        return False
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        return False
    owner = parts[0].strip().lower()
    return bool(owner) and owner not in ("orgs", "apps", "marketplace", "topics", "features")


def _github_repo_path_from_url(url) -> str:
    """Return ``owner/repo`` from a github.com repository URL, or empty string."""
    if not _is_github_repo_url(url):
        return ""
    try:
        from urllib.parse import urlsplit

        parts = [p for p in urlsplit(_http_url(url)).path.split("/") if p]
    except Exception:
        return ""
    if len(parts) < 2:
        return ""
    owner = parts[0].strip()
    repo_name = parts[1].strip()
    if repo_name.endswith(".git"):
        repo_name = repo_name[:-4]
    if not owner or not repo_name or " " in owner or " " in repo_name:
        return ""
    return f"{owner}/{repo_name}"


def _github_repo_path(package, rel=None) -> str:
    """Resolve ``owner/repo`` from *package.repo* or release URLs in *rel*."""
    if package is not None:
        raw_repo = str(getattr(package, "repo", "") or "").strip().strip("/")
        if raw_repo:
            if _http_url(raw_repo):
                from_url = _github_repo_path_from_url(raw_repo)
                if from_url:
                    return from_url
            elif "/" in raw_repo and " " not in raw_repo:
                parts = [p.strip() for p in raw_repo.split("/") if p.strip()]
                if len(parts) >= 2:
                    repo_name = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
                    if parts[0] and repo_name:
                        return f"{parts[0]}/{repo_name}"
    if isinstance(rel, dict):
        candidates = [rel.get("html_url"), rel.get("download_url")]
        assets = rel.get("assets")
        if isinstance(assets, (list, tuple)):
            for asset in assets:
                if isinstance(asset, dict):
                    candidates.append(asset.get("browser_download_url"))
        for candidate in candidates:
            from_url = _github_repo_path_from_url(candidate)
            if from_url:
                return from_url
    return ""


def _repo_fallback_url(package) -> str:
    if package is None:
        return ""
    repo = str(getattr(package, "repo", "") or "").strip().strip("/")
    direct_repo = _http_url(repo)
    if direct_repo:
        return direct_repo
    if "/" in repo and " " not in repo:
        return "https://github.com/" + repo
    return ""


def software_site_url(package) -> str:
    """Page the software name should open.

    ``www_url`` and ``project_site`` win. A post-install instructions URL is
    next when the catalogue has no project page. The GitHub repository is the
    last resort, built from ``repo`` because every release already names one.
    """
    if package is None:
        return ""
    for key in ("www_url", "project_site", "post_install", "post_install_2"):
        raw = getattr(package, key, "")
        if _is_opt_out(raw):
            return ""
        url = _http_url(raw)
        if url:
            return url
    return _repo_fallback_url(package)


def firmware_issues_url(package, rel=None) -> str:
    """Bug/issues link for the firmware header action button.

    Uses ``issues_url`` when explicitly configured; otherwise derives
    ``https://github.com/<owner>/<repo>/issues`` from ``repo`` (or ``rel``).
    """
    if package is not None:
        raw_issues = getattr(package, "issues_url", "")
        if _is_opt_out(raw_issues):
            return ""
        specified = _http_url(raw_issues)
        if specified:
            return specified
    repo_path = _github_repo_path(package, rel=rel)
    if repo_path:
        return f"https://github.com/{repo_path}/issues"
    return ""


def firmware_chat_url(package) -> str:
    """Community chat / Get help link when published; ``none`` hides it."""
    if package is None:
        return ""
    raw = getattr(package, "chat_url", "")
    if _is_opt_out(raw):
        return ""
    return _http_url(raw)


def firmware_website_url(package) -> str:
    """Project website link for the website globe action button.

    Precedence:
    1. ``www_url`` if set.
    2. ``project_site`` if set.
    3. ``post_install`` / ``post_install_2`` only when NOT a direct
       ``github.com/<owner>/<repo>`` URL (``*.github.io`` sites are allowed).
    4. Fallback to ``https://github.com/<repo>``.
    """
    if package is None:
        return ""
    for key in ("www_url", "project_site"):
        raw = getattr(package, key, "")
        if _is_opt_out(raw):
            return ""
        url = _http_url(raw)
        if url:
            return url
    for key in ("post_install", "post_install_2"):
        raw = getattr(package, key, "")
        if _is_opt_out(raw):
            return ""
        guide = _http_url(raw)
        if guide and not _is_github_repo_url(guide):
            return guide
    return _repo_fallback_url(package)


def _github_owner_from_url(url) -> str:
    """Return the GitHub owner segment from a github.com URL, or empty string."""
    cleaned = _http_url(url)
    if not cleaned:
        return ""
    try:
        from urllib.parse import urlsplit

        parsed = urlsplit(cleaned)
    except Exception:
        return ""
    host = (parsed.hostname or "").lower()
    if host not in ("github.com", "www.github.com"):
        return ""
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        return ""
    owner = parts[0].strip()
    if not owner or " " in owner or owner.lower() in ("orgs", "apps", "marketplace", "topics", "features"):
        return ""
    return owner


def _rel_github_owner(rel) -> str:
    """Derive a GitHub owner handle from release URLs in *rel*."""
    if not isinstance(rel, dict):
        return ""
    candidates = [rel.get("html_url"), rel.get("download_url")]
    assets = rel.get("assets")
    if isinstance(assets, (list, tuple)):
        for asset in assets:
            if isinstance(asset, dict):
                candidates.append(asset.get("browser_download_url"))
    for candidate in candidates:
        owner = _github_owner_from_url(candidate)
        if owner:
            return owner
    return ""


def _repo_github_owner(package) -> str:
    if package is None:
        return ""
    repo = str(getattr(package, "repo", "") or "").strip().strip("/")
    if _http_url(repo):
        return _github_owner_from_url(repo)
    owner = repo.split("/", 1)[0].strip()
    if owner and "/" in repo and " " not in owner:
        return owner
    return ""


def author_profile_url(package, rel=None) -> str:
    """Author link, derived from release metadata or repository when omitted."""
    if package is not None:
        raw_author_url = getattr(package, "author_url", "")
        if _is_opt_out(raw_author_url):
            return ""
        specified = _http_url(raw_author_url)
        if specified:
            return specified
        if _is_opt_out(getattr(package, "author", "")):
            return ""
    if isinstance(rel, dict):
        rel_author_url = _http_url(rel.get("author_url"))
        if rel_author_url:
            return rel_author_url
        rel_author = rel.get("author")
        if isinstance(rel_author, dict):
            html = _http_url(rel_author.get("html_url"))
            if html:
                return html
        rel_owner = _rel_github_owner(rel)
        if rel_owner:
            return "https://github.com/" + rel_owner
    owner = _repo_github_owner(package)
    if owner:
        return "https://github.com/" + owner
    return ""


def author_display_name(package, rel=None) -> str:
    """Author display name from *package*, *rel* metadata, or repo owner."""
    if package is not None:
        author = str(getattr(package, "author", "") or "").strip()
        if author and not _is_opt_out(author):
            return author
    if isinstance(rel, dict):
        rel_author = rel.get("author")
        if isinstance(rel_author, dict):
            login = str(rel_author.get("login") or rel_author.get("name") or "").strip()
            if login:
                return login
        elif isinstance(rel_author, str) and rel_author.strip():
            return rel_author.strip()
        rel_owner = _rel_github_owner(rel)
        if rel_owner:
            return rel_owner
    return _repo_github_owner(package)


def with_bundled_credits(entries):
    """Fill author and project links the live catalogue has not published yet.

    The bundled snapshot is the copy this build ships. A live manifest that
    predates ``project_site``, ``author`` and ``author_url`` still lists the
    same repositories, so those credits are copied across when the live row
    left them empty. A live value always wins.
    """
    if not entries:
        return entries
    try:
        from . import online_data

        snapshot = parse_manifest_xml(online_data.bundled_text("slidia_manifest.xml")) or []
    except Exception:
        return entries
    by_name_repo = {}
    by_repo = {}
    for item in snapshot:
        name = str(item.name or "").strip().lower()
        repo = str(item.repo or "").strip().lower()
        model = str(item.model or "").strip().upper()
        if not repo:
            continue
        if name:
            by_name_repo.setdefault((name, repo, model), item)
        by_repo.setdefault((repo, model), item)
    filled = []
    for entry in entries:
        name = str(entry.name or "").strip().lower()
        repo = str(entry.repo or "").strip().lower()
        model = str(entry.model or "").strip().upper()
        source = by_name_repo.get((name, repo, model)) if name else None
        if source is None:
            source = by_repo.get((repo, model))
        if source is None:
            filled.append(entry)
            continue
        updates = {}
        for attr in ("project_site", "www_url", "chat_url", "issues_url", "author", "author_url"):
            if not getattr(entry, attr, "") and getattr(source, attr, ""):
                updates[attr] = getattr(source, attr)
        filled.append(dataclasses.replace(entry, **updates) if updates else entry)
    return filled


def load_snapshot_manifest():
    """Parse the manifest snapshot bundled with the app (falling back to cached).

    Used only when neither the parsed cache nor the network produced entries:
    a fresh install with no connection still lists firmware from the copy
    baked in at packaging time (``assets/online/slidia_manifest.xml``), falling
    back to a cached copy only if the bundled asset is empty.
    """
    from_bundled = True
    try:
        from . import online_data

        read_fn = getattr(online_data, "read_text", None)
        read_patched = (
            read_fn is None
            or getattr(read_fn, "__qualname__", "") != "read_text"
            or getattr(read_fn, "__module__", "") != online_data.__name__
        )
        if read_patched:
            from_bundled = False
            text = online_data.read_text("slidia_manifest.xml")
        else:
            text = online_data.bundled_text("slidia_manifest.xml")
            if not (text or "").strip():
                from_bundled = False
                text = online_data.cached_text("slidia_manifest.xml")
    except Exception as e:
        logger.debug("Manifest snapshot unreadable: %s", e)
        return None
    if not (text or "").strip():
        return None
    entries = parse_manifest_xml(text)
    if not entries:
        return None
    if not from_bundled:
        entries = with_bundled_credits(entries)
    return entries


def refresh_catalog(force_refresh=False, check_releases=True, allow_release_network=False):
    """Best-effort live manifest refresh: network-first, cache when offline.

    The live slidia_manifest.xml is always preferred. The cached copy is used
    only when the fetch fails, then the build-time snapshot. Installs entries
    into ``catalog.LIVE_CATALOG`` (static table remains the fallback when this
    yields nothing). Returns the entry list (possibly []).

    ``check_releases`` drops entries that cannot list an installable release
    (see ``catalog.filter_unavailable_packages``), so a hand-edited manifest
    cannot leave a model in the drop-downs with nothing to install.
    ``allow_release_network`` lets that check ask GitHub about repositories the
    local release snapshot does not know yet; only the off-UI manifest worker
    enables it, because the answer is not worth blocking a caller for.
    """
    from . import catalog

    fetched = fetch_manifest()
    if fetched:
        fetched = with_bundled_credits(fetched)
        cache_manifest(fetched)
        entries = fetched
    else:
        # A failed fetch says nothing about the catalogue that is already
        # installed. Falling back over it is how a transient GitHub or CDN
        # failure shrank a live multi-model catalogue back to whatever stale
        # two-model snapshot the build happened to ship.
        existing = list(catalog.LIVE_CATALOG)
        if existing:
            logger.info(
                "Manifest fetch failed; keeping the %d-entry live catalogue",
                len(existing),
            )
            return existing
        entries = with_bundled_credits(load_cached_manifest())
    if not entries:
        # Baked in at build time: no connection, no cache, still a catalogue.
        entries = load_snapshot_manifest()
    if entries and check_releases:
        # A failed manifest fetch means no connection: keep the entry rather
        # than spend minutes on release requests that cannot be answered.
        entries = catalog.filter_unavailable_packages(
            entries, allow_network=allow_release_network and bool(fetched)
        )
    catalog.set_live_catalog(entries or [])
    return entries or []


class ManifestWorker(QThread):
    """Fetches the live catalog off the UI thread (cache-first by default)."""

    finished = Signal(list)  # entries

    def __init__(self, parent=None, force_refresh=False):
        super().__init__(parent)
        self.force_refresh = force_refresh

    def run(self):
        try:
            if self.isInterruptionRequested():
                return
            entries = refresh_catalog(
                force_refresh=self.force_refresh,
                allow_release_network=True,
            )
            if self.isInterruptionRequested():
                return
            self.finished.emit(entries)
        except Exception as e:
            if not self.isInterruptionRequested():
                logger.exception("Manifest refresh failed")
                self.finished.emit([])
