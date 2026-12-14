# Backlog

Ordered for the next localisation passes. Nothing here is a behaviour change
to the updater, flashing, or the network path.

Continue this work from these notes. Do not open a second i18n branch for the
same batch.

## Done in this pass

- Coverage checker `scripts/i18n/check_catalogs.py` and the read-only workflow
  `.github/workflows/check-i18n-catalogs.yml` (`permissions: contents: read`,
  daily `41 4 * * *`, no secrets, no translation API).
- 698 placeholder, URL, link-target, and markup mismatches repaired.
  `try-anyway` is the href again. `https://innioasis.app/guide.html` is the
  driver link again. `<b>`, `<span style='color:#ff5252; …'>`, and `<br>`
  are the English tags again. Translated words inside those tags were kept.
- `{model}` restored on `flash_connect_paperclip_prompt` in every non-English
  catalog. Where the sentence was the older "power off" tip, the name was
  appended so substitution still works. See the long-tail note below.
- Launch languages (the 30 in the inventory table) now use the current
  English paperclip instruction, including the A5 variant: firmware update
  mode, the hidden button in the place the English names, then plug the USB
  cable back in. `{model}` sits in the sentence, not after it.
- The Rockbox 240p theme warning and the "multiple releases on one model"
  settings were filled for launch languages that still had the English
  sentence. Where a catalog already had `rockbox_y1_theme_warning_prompt`,
  the notice body was taken from that sentence rather than written again.

## P1 — long-tail paperclip wording

Outside the 30 launch languages, `flash_connect_paperclip_prompt` is still
the older tip ("power the player off with a paperclip") plus ` {model}` on
the end. The current English sentence is a different instruction: put the
player into firmware update mode, press the hidden button between the
headphone and USB ports, then plug the USB cable back in. Rewriting that
sentence for the other ~220 catalogs is the next safety pass. Do it one
language group at a time, and do not append the placeholder a second time.

`flash_connect_paperclip_prompt_a5` has no placeholder. Launch languages
match the current English. The long tail still has the older power-off tip.

## P1 — thin catalogs

These still show a lot of English on screen. Do not machine-fill all of
them in one review:

| Locale | Coverage | English sentences left (`same_gap`) |
| --- | ---: | ---: |
| jam | 69.90% | 348 |
| la | 78.98% | 243 |
| new | 86.76% | 153 |
| yue | 87.80% | 141 |
| sn | 92.56% | 86 |

`tl` (Filipino) is the thinnest launch catalog, at 97.92% with 24 gaps.
Japanese is at 96.71% with 38 gaps. The long Japanese leftovers include
`settings_enable_y1`, `settings_firmware_up_to_date`,
`settings_no_devices_tracked`, `sel_type_help_tooltip`, and
`install_success_status_fmt`.

## P1 — hand table in `src/i18n.py`

For French, Spanish, German, Japanese, and Simplified Chinese, the paperclip
strings inside `_STRINGS` are still the older power-off tip. The JSON catalog
is what the screen shows, so the UI has the new sentence. `_STRINGS` was not
edited: that module is also the translator. Copy the catalog sentence back
into the string table only, in a change that does not touch `tr()` or
catalog loading. Until then, deleting the catalog key would bring the old
tip back.

## P2 — link labels that survived as one word

Where the opening `<a href>` had been deleted, the repair wrapped the word
that was still sitting in front of `</a>`. The URL and the tag are right.
The visible label is sometimes only that leftover word (`Driver`,
`Isnulfeyyen`, `試下`) rather than a full "installed the drivers" or
"try anyway". A later pass can replace the label without touching the href.

## P2 — static pages

There is no app-owned HTML tree and no `_locale.html` copies. The checker
reports zero files and checks `lang`, `dir="rtl"`, and `img alt` if any
appear outside `vendor/` and `tools/`. SP Flash Tool help under `tools/` and
mtkclient notes under `vendor/` stay out of scope. Do not translate them here.

## P2 — English variants

`en`, `en-GB`, and `en-US` are allowed to match the source. The checker does
not call that a gap. A spelling pass is separate work.

## P3 — repeated placeholders

`install_first_hint` and `install_first_need_body` use `{software}` and
`{target}` twice in English. Reviewed translations often say each name once
and still carry every name. The checker compares the set of names, not how
many times each appears. Do not pad a good sentence with a second copy of a
placeholder just to match the count.
