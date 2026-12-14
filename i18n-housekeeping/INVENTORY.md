# Inventory

Measured by `python3 scripts/i18n/check_catalogs.py` on 14 December 2026.
The checker only reads `src/i18n.py` (`_STRINGS`) and `assets/i18n/*.json`.
It does not import the app.

Coverage is `(translated + intentional_same) / 1156`.

- **translated**: the catalog value differs from the English `en` string.
- **intentional_same** (`same_ok`): the value is still the English source, and
  that is correct. English variants (`en`, `en-GB`, `en-US`), product names,
  file names, file-dialog filters (`*.zip`, `;;`), URLs, and unit-only lines
  such as `{dl} MB / {tot} MB` count here.
- **identical_gap** (`same_gap`): the value is still a real English sentence.
  This does not fail the checker.
- **missing**: the key is absent or blank. The existing completeness test
  already requires every picker language to have every key, so this stays 0.
- **mismatch**: a translated value drops or renames a placeholder, URL, link
  target (`href`), or HTML tag. This fails the checker.

A translation may repeat a `{placeholder}` fewer times than the English
sentence. The reviewed install-first copy does. Dropping the name entirely
fails the check.

There is no gettext or ICU plural syntax. Singular and plural are separate
message ids (`donate_bought_coffee`, `donate_bought_coffees`). Nothing in
that shape was out of parity.

## Where the copy lives

| Location | Role |
| --- | --- |
| `src/i18n.py` `_STRINGS` | English source, plus hand copy for zh-CN, fr, es, and partial de, ja, and a few other languages. For any non-English language, a non-empty catalog value is what the screen shows. |
| `assets/i18n/<locale>.json` | Flat `{message_id: text}`. 251 catalogs. This is the file the app loads. |
| `assets/i18n/languages.json` | Names for the language picker. Not a string catalog. The checker skips it. |
| `scripts/i18n_fill.py` | Existing filler. This batch did not call it and did not add a translation API. |
| App-owned HTML | None. `vendor/` and `tools/` (SP Flash Tool help, mtkclient notes) are third-party and are not in this check. |

Right-to-left languages are `RTL_LANGUAGES` in `src/i18n.py` (`ar`, `iw`, `fa`,
`fa-AF`, `ur`, `ps`, `sd`, `ug`, `yi`, and the others listed in the glossary).
The app mirrors layout for those codes. This batch did not change that.

## Before this pass

Source strings: **1156**. Catalogs: **251** (248 plus `en`, `en-GB`, `en-US`).

Placeholder, URL, link, and markup mismatches: **698**, in **248** catalogs.
Every non-English catalog was missing `{model}` on `flash_connect_paperclip_prompt`.
The rest were eaten `{href}` values (`try-anyway` translated), the driver
link `https://innioasis.app/guide.html` dropped or rewritten, and `<b>`,
`<span>`, or `<br>` renamed.

Bands, excluding the three English catalogs, coverage before:

| Band | Catalogs |
| --- | ---: |
| 99% and above | 23 |
| 95% to 99% | 214 |
| 90% to 95% | 7 |
| 80% to 90% | 2 |
| under 80% | 2 |

The two under 80% are `jam` (69.90%) and `la` (78.98%).

## After this pass

Mismatches: **698 → 0**. Checker failures: **248 catalogs → 0**.
Static pages: **0** app-owned HTML files, so no `lang`, `dir`, or `alt` drift.

Bands after:

| Band | Catalogs |
| --- | ---: |
| 99% and above | 36 |
| 95% to 99% | 201 |
| 90% to 95% | 7 |
| 80% to 90% | 2 |
| under 80% | 2 (`jam` 69.90%, `la` 78.98%) |

`new` is 86.76% (gap 153). `yue` is 87.80% (gap 141). `sn` is 92.56% (gap 86).
Those four, plus `jam` and `la`, are the thin catalogs. Filling them was left
for a later batch. See the backlog.

Launch languages. `iw` is Hebrew, `tl` is Filipino, `pt` is the Portuguese
catalog. Cover is `(translated + same_ok) / 1156`.

| Locale | Cover before | Cover after | Gap before | Gap after | Mismatches before | Mismatches after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| de | 99.65% | 99.65% | 4 | 4 | 1 | 0 |
| fr | 99.83% | 99.83% | 2 | 2 | 1 | 0 |
| es | 99.83% | 99.83% | 2 | 2 | 1 | 0 |
| pt | 98.44% | 99.13% | 18 | 10 | 1 | 0 |
| it | 99.13% | 99.65% | 10 | 4 | 1 | 0 |
| nl | 98.53% | 99.22% | 17 | 9 | 1 | 0 |
| pl | 98.79% | 99.31% | 14 | 8 | 1 | 0 |
| ru | 98.44% | 98.96% | 18 | 12 | 1 | 0 |
| uk | 98.36% | 99.05% | 19 | 11 | 1 | 0 |
| tr | 98.79% | 99.48% | 14 | 6 | 1 | 0 |
| ar | 99.05% | 99.57% | 11 | 5 | 1 | 0 |
| iw | 98.01% | 98.70% | 23 | 15 | 1 | 0 |
| fa | 98.88% | 99.39% | 13 | 7 | 1 | 0 |
| hi | 99.05% | 99.57% | 11 | 5 | 1 | 0 |
| bn | 99.05% | 99.57% | 11 | 5 | 1 | 0 |
| id | 98.88% | 99.57% | 13 | 5 | 1 | 0 |
| ms | 98.62% | 99.31% | 16 | 8 | 1 | 0 |
| tl | 97.23% | 97.92% | 32 | 24 | 1 | 0 |
| vi | 98.70% | 99.39% | 15 | 7 | 1 | 0 |
| th | 98.88% | 99.57% | 13 | 5 | 1 | 0 |
| ja | 96.71% | 96.71% | 38 | 38 | 1 | 0 |
| ko | 99.13% | 99.65% | 10 | 4 | 1 | 0 |
| zh-CN | 99.83% | 99.83% | 2 | 2 | 1 | 0 |
| zh-TW | 98.79% | 99.48% | 14 | 6 | 1 | 0 |
| sv | 97.75% | 98.44% | 26 | 18 | 1 | 0 |
| da | 97.66% | 98.18% | 27 | 21 | 1 | 0 |
| fi | 98.70% | 99.22% | 15 | 9 | 1 | 0 |
| no | 97.84% | 98.53% | 25 | 17 | 1 | 0 |
| cs | 98.44% | 98.96% | 18 | 12 | 1 | 0 |
| ro | 98.70% | 99.39% | 15 | 7 | 1 | 0 |

German, French, Spanish, Japanese, and Simplified Chinese were already
translated for the strings this batch filled, so their coverage does not
move. Their paperclip line did change: it now follows the current English
instruction (firmware update mode, hidden button between the headphone and
USB ports, plug the cable back in) and includes `{model}`. The old line told
the reader to power the player off.

Japanese still has 38 English sentences (15 of them longer than a short
label), including release-reminder and install-status lines. That is the
next launch-language gap. `tl` remains the thinnest launch catalog at 97.92%.
