#!/usr/bin/env python3
"""Report catalog coverage. Fail only on broken catalogs or token mismatches.

    python3 scripts/i18n/check_catalogs.py
    python3 scripts/i18n/check_catalogs.py --json /tmp/i18n-coverage.json

Updater CE stores UI copy as message ids (``nav_home``, ``action_unpacking_fmt``)
in ``assets/i18n/<locale>.json``. The English source is the ``en`` value of each
entry in ``src/i18n.py`` ``_STRINGS``. This script only reads those tables. It
does not import the app and it does not translate.

Coverage (missing keys, and values still identical to English) is printed and
does not fail the run. The process exits 1 when a catalog is not valid JSON,
a value is not a string, a translation cannot be formatted, or a translation
does not carry the same placeholder names, URLs, link targets and markup tags
as its English source.

A translation may repeat a placeholder fewer times than the English sentence
(the reviewed install-first copy does). It may not rename one or drop a name
the English uses. English variants (``en``, ``en-GB``, ``en-US``) may keep the
source wording. Identical values there are not an untranslated gap.

Static pages: app-owned HTML outside ``vendor/`` and ``tools/`` is checked for
``lang``, for ``dir="rtl"`` on right-to-left copies, and for ``alt`` on images.
There is no alternate-language page tree in this repository. ``vendor/`` and
``tools/`` are shipped third-party help and are not part of this check.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import string
import sys
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

STRINGS_PATH = os.path.join(ROOT, "src", "i18n.py")
CATALOG_DIR = os.path.join(ROOT, "assets", "i18n")
SKIP_CATALOGS = frozenset({"languages.json"})

# Mirrors src/i18n.py RTL_LANGUAGES. The checker does not import the app.
RTL_LANGUAGES = frozenset({
    "ar", "arc", "ckb", "dv", "fa", "fa-AF", "he", "iw", "ks", "ku-Arab",
    "nqo", "ps", "sd", "syr", "ug", "ur", "yi",
})

# Product names and tokens that are correct when left in English. A sentence
# that merely mentions one of these is still a gap if the rest is English.
PROTECTED_TERMS = (
    "Innioasis Updater", "Updater CE", "Innioasis", "Updater", "Timmkoo",
    "Rockbox-Y1", "Rockbox-Y2", "Rockbox", "SP Flash Tool", "MTKClient",
    "MediaTek", "Buy Me a Coffee", "Boosty", "Y2Player", "Y2Linux", "Y2Reborn",
    "Better-Y", "Inniclassic", "Koensayr", "Original Software", "Download",
    "Install / Restore", "Solar", "Rondo", "Classy",
    "Y1", "Y2", "G1", "G3", "G5", "PR1", "R1", "D1", "Q3", "Q5", "A5", "SR1",
    "Q3E", "Q8",
)

SKIP_HTML_PREFIXES = ("vendor/", "tools/", ".venv", "dist/")

BRACE_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)(?::[^{}]*)?\}")
URL_RE = re.compile(r"https?://[^\s<>'\"\u2018\u2019]+")
HREF_RE = re.compile(
    r"""href\s*=\s*(['"\u2018\u2019])(.*?)\1""",
    re.IGNORECASE,
)
TAG_RE = re.compile(r"<\s*(/?)\s*([A-Za-z][A-Za-z0-9]*)\b[^>]*>")
HTML_LANG_RE = re.compile(r"<html\b([^>]*)>", re.IGNORECASE)
ATTR_RE = re.compile(
    r"""([A-Za-z_:][-A-Za-z0-9_:.]*)\s*=\s*(['"])(.*?)\2""",
    re.IGNORECASE,
)
IMG_RE = re.compile(r"<img\b([^>]*)>", re.IGNORECASE)

REAL_HTML = frozenset({
    "a", "b", "br", "code", "div", "em", "h1", "h2", "h3", "h4", "h5", "h6",
    "i", "iframe", "img", "kbd", "li", "ol", "p", "pre", "script", "small",
    "span", "strong", "style", "sub", "sup", "table", "td", "th", "tr", "ul",
})

TECHNICAL_RE = re.compile(
    r"^(?:"
    r"v?\d+(?:\.\d+)*(?:[-._][A-Za-z0-9]+)*"
    r"|[A-Za-z0-9]+-v?\d+(?:\.\d+)*(?:[-._][A-Za-z0-9]+)*"
    r"|[A-Z0-9]+(?:[-_.][A-Z0-9]+)+"
    r"|[\w.-]+\.(?:zip|apk|img|bin|tar|gz|md|txt|json|rar|7z|iso)"
    r"|[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
    r"|[A-Z]{1,3}\d+[A-Za-z]?"
    r"|Type[- ][AB]"
    r"|[\d.,]+\s*(?:[KMGT]B)"
    r")$",
    re.IGNORECASE,
)

CODE_MARKERS = ("<script", "<iframe", "function(", "document.createElement", "<!--")


def english_variant(code: str) -> bool:
    folded = code.lower().replace("_", "-")
    return folded == "en" or folded.startswith("en-")


def is_rtl(code: str) -> bool:
    folded = code.strip()
    return folded in RTL_LANGUAGES or folded.split("-")[0] in RTL_LANGUAGES


def load_english() -> Dict[str, str]:
    """English UI strings from ``_STRINGS`` in ``src/i18n.py`` (read-only)."""
    with open(STRINGS_PATH, "r", encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    found = None
    for node in tree.body:
        if (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "_STRINGS"
        ):
            found = node.value
            break
    if not isinstance(found, ast.Dict):
        raise RuntimeError("_STRINGS was not found in src/i18n.py")
    english: Dict[str, str] = {}
    for key_node, val_node in zip(found.keys, found.values):
        if not isinstance(key_node, ast.Constant) or not isinstance(key_node.value, str):
            continue
        if not isinstance(val_node, ast.Dict):
            continue
        for lang_node, text_node in zip(val_node.keys, val_node.values):
            if (
                isinstance(lang_node, ast.Constant)
                and lang_node.value == "en"
                and isinstance(text_node, ast.Constant)
                and isinstance(text_node.value, str)
            ):
                english[key_node.value] = text_node.value
    if not english:
        raise RuntimeError("no English strings in _STRINGS")
    return english


def build_term_re(terms: Iterable[str]) -> Optional[re.Pattern]:
    ordered = sorted({term for term in terms if term}, key=len, reverse=True)
    if not ordered:
        return None
    body = "|".join(re.escape(term) for term in ordered)
    return re.compile(rf"(?<![A-Za-z0-9])(?:{body})(?![A-Za-z0-9])")


TERM_RE = build_term_re(PROTECTED_TERMS)


def intentional_english(text: str) -> bool:
    """True when keeping the English text is the right translation.

    Product names, file names, file-dialog patterns, URLs, code samples and
    unit-only format strings are not an untranslated gap. A sentence that
    merely mentions a product is.
    """
    stripped = text.strip()
    if not stripped:
        return True
    if TECHNICAL_RE.match(stripped):
        return True
    if re.fullmatch(r"https?://\S+", stripped):
        return True
    if any(marker in stripped for marker in CODE_MARKERS):
        return True
    if ";;" in stripped and "*." in stripped:
        return True
    if " " not in stripped and re.fullmatch(r"[A-Za-z0-9_./:#@+\-]{1,80}", stripped):
        return True
    leftover = BRACE_RE.sub(" ", stripped)
    leftover = re.sub(
        r"\b(?:MB|GB|KB|TB|USB|ZIP|APK|ROM|microSD)\b",
        " ",
        leftover,
        flags=re.IGNORECASE,
    )
    if TERM_RE is not None:
        leftover = TERM_RE.sub(" ", leftover)
    leftover = re.sub(r"[\W\d_]+", "", leftover, flags=re.UNICODE)
    if len(leftover) <= 2:
        return True
    return False


def placeholder_names(text: str) -> Optional[Tuple[str, ...]]:
    """Placeholder names, or None when ``str.format`` cannot parse the text."""
    try:
        names = set()
        for _literal, field, _spec, _conversion in string.Formatter().parse(text):
            if field:
                names.add(field.split(".")[0].split("[")[0])
        return tuple(sorted(names))
    except ValueError:
        return None


def urls(text: str) -> Tuple[str, ...]:
    return tuple(URL_RE.findall(text or ""))


def hrefs(text: str) -> Tuple[str, ...]:
    return tuple(match.group(2) for match in HREF_RE.finditer(text or ""))


def tags(text: str) -> Tuple[str, ...]:
    """Real HTML tag names, or the raw token when the name was translated."""
    found: List[str] = []
    for match in TAG_RE.finditer(text or ""):
        name = match.group(2).lower()
        if name in REAL_HTML:
            found.append(name)
        else:
            found.append(match.group(0))
    # A translated tag such as ``<спан>`` has no ASCII name. Count those too,
    # so a catalog that rewrote ``<span`` still fails this check.
    for match in re.finditer(r"<[^>\s][^>]*>", text or ""):
        token = match.group(0)
        if TAG_RE.match(token):
            continue
        found.append(token)
    return tuple(sorted(found))


def check_catalog(code: str, path: str, english: Dict[str, str]) -> dict:
    row = {
        "code": code,
        "path": os.path.relpath(path, ROOT),
        "error": "",
        "catalog_keys": 0,
        "translated": 0,
        "intentional_same": 0,
        "identical_gap": 0,
        "missing": 0,
        "mismatch_count": 0,
        "mismatches": [],
    }
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        row["error"] = f"invalid JSON: {exc}"
        row["missing"] = len(english)
        return row
    if not isinstance(data, dict):
        row["error"] = "catalog must be a JSON object of message id to text"
        row["missing"] = len(english)
        return row

    row["catalog_keys"] = len(data)
    variant = english_variant(code)

    for key, source in english.items():
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            if key in data and not isinstance(value, str):
                row["error"] = f"non-string entry {key!r} -> {type(value).__name__}"
            row["missing"] += 1
            continue
        if value == source:
            if variant or intentional_english(source):
                row["intentional_same"] += 1
            else:
                row["identical_gap"] += 1
        else:
            row["translated"] += 1
        if variant:
            continue
        reasons = _mismatch_reasons(source, value)
        if reasons:
            row["mismatch_count"] += 1
            if len(row["mismatches"]) < 5:
                row["mismatches"].append(f"{key} ({', '.join(reasons)})")
    return row


def _mismatch_reasons(source: str, value: str) -> List[str]:
    reasons: List[str] = []
    source_names = placeholder_names(source)
    value_names = placeholder_names(value)
    if value_names is None:
        reasons.append("unformattable")
    elif source_names is not None and set(value_names) != set(source_names):
        reasons.append("placeholders")
    if urls(source) != urls(value):
        reasons.append("urls")
    if hrefs(source) != hrefs(value):
        reasons.append("hrefs")
    if tags(source) != tags(value):
        reasons.append("markup")
    return reasons


def iter_app_html() -> List[str]:
    """App-owned HTML. Vendor help and the SP Flash Tool tree are excluded."""
    pages: List[str] = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        rel_dir = os.path.relpath(dirpath, ROOT)
        if rel_dir == ".":
            rel_dir = ""
        kept = []
        for name in dirnames:
            rel = os.path.join(rel_dir, name) if rel_dir else name
            rel = rel.replace(os.sep, "/")
            if rel.startswith(SKIP_HTML_PREFIXES) or name.startswith("."):
                continue
            kept.append(name)
        dirnames[:] = kept
        for name in filenames:
            if not name.lower().endswith((".html", ".htm")):
                continue
            rel = os.path.join(rel_dir, name) if rel_dir else name
            rel = rel.replace(os.sep, "/")
            if rel.startswith(SKIP_HTML_PREFIXES):
                continue
            pages.append(rel)
    return pages


def check_static_pages(pages: Sequence[str]) -> List[str]:
    """lang/dir/alt on app-owned HTML. Vendor and tool help are out of scope."""
    problems: List[str] = []
    for rel in pages:
        problems.extend(_check_html_file(rel))
    return problems


def _check_html_file(rel: str) -> List[str]:
    path = os.path.join(ROOT, rel)
    try:
        text = open(path, "r", encoding="utf-8").read()
    except (OSError, UnicodeError) as exc:
        return [f"{rel}: unreadable ({exc})"]
    problems: List[str] = []
    html_match = HTML_LANG_RE.search(text)
    if html_match is not None:
        attrs = {key.lower(): val for key, _q, val in ATTR_RE.findall(html_match.group(1))}
        if "lang" not in attrs or not attrs["lang"].strip():
            problems.append(f"{rel}: <html> has no lang attribute")
        code = (attrs.get("lang") or "").strip()
        direction = (attrs.get("dir") or "").strip().lower()
        if code and is_rtl(code) and direction != "rtl":
            problems.append(f"{rel}: right-to-left lang {code} has no dir=\"rtl\"")
    for match in IMG_RE.finditer(text):
        attrs = {key.lower(): val for key, _q, val in ATTR_RE.findall(match.group(1))}
        if "alt" not in attrs:
            problems.append(f"{rel}: <img> without alt")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--json", help="Also write the machine-readable report to this path")
    args = parser.parse_args()

    try:
        english = load_english()
    except (OSError, RuntimeError, SyntaxError) as exc:
        print(f"source strings unreadable: {exc}", file=sys.stderr)
        return 1

    if not os.path.isdir(CATALOG_DIR):
        print(f"missing catalog directory {CATALOG_DIR}", file=sys.stderr)
        return 1

    rows = []
    for name in sorted(os.listdir(CATALOG_DIR)):
        if not name.endswith(".json") or name in SKIP_CATALOGS:
            continue
        code = name[:-5]
        rows.append(check_catalog(code, os.path.join(CATALOG_DIR, name), english))

    total = len(english)
    print(f"source strings: {total}  catalogs: {len(rows)}")
    print(
        f"{'locale':<12} {'translated':>10} {'same_ok':>8} {'same_gap':>8} "
        f"{'missing':>8} {'cover%':>7}  notes"
    )
    failures = 0
    for row in rows:
        covered = row["translated"] + row["intentional_same"]
        percent = (100.0 * covered / total) if total else 0.0
        notes = []
        if row["error"]:
            notes.append(row["error"])
            failures += 1
        if row["mismatch_count"]:
            failures += 1
            notes.append(f"placeholder/markup mismatch ({row['mismatch_count']})")
        print(
            f"{row['code']:<12} {row['translated']:>10} {row['intentional_same']:>8} "
            f"{row['identical_gap']:>8} {row['missing']:>8} {percent:>6.1f}%  "
            + "; ".join(notes)
        )

    pages = iter_app_html()
    static_problems = check_static_pages(pages)
    print()
    if static_problems:
        failures += len(static_problems)
        print(f"static pages: {len(pages)} app-owned HTML file(s); {len(static_problems)} problem(s)")
        for problem in static_problems:
            print(f"  {problem}")
    else:
        print(
            f"static pages: {len(pages)} app-owned HTML file(s) "
            "outside vendor/ and tools/; no lang/dir/alt problems"
        )

    print()
    if failures:
        print(f"RESULT fail  {failures} problem(s): syntax, placeholders, links, markup, or static pages")
        for row in rows:
            if not row["mismatches"] and not row["error"]:
                continue
            print(f"  {row['code']}: {row['error'] or ''}")
            for sample in row["mismatches"]:
                print(f"    {sample}")
    else:
        print("RESULT ok  no placeholder, markup, link or syntax errors")

    if args.json:
        payload = {
            "source_strings": total,
            "catalogs": rows,
            "static_problems": static_problems,
            "failures": failures,
        }
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1)
            handle.write("\n")

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
