# Glossary

Terms for the Updater CE catalogs (`assets/i18n/<locale>.json`).

This app stores UI copy as message ids (`nav_home`, `flash_connect_paperclip_prompt`),
not as English sentences used as keys. The English wording is the `en` value
in `src/i18n.py` `_STRINGS`. A catalog value is the sentence the app shows.
Do not translate the id.

The sibling sites use the same product names and the same wording for shared
UI. Their glossaries are `i18n-housekeeping/GLOSSARY.md` in
`y1-community/Innioasis-Updater` and `y1-community/InnioasisY1Themes`.
Polish has a reviewed guide in those repositories at `docs/i18n-glossary-pl.md`.
This repo does not carry that file. For `pl`, follow it: informal ty,
imperative buttons, firmware left as firmware, theme as motyw. Do not soften
"do not unplug", "charge first", or a wrong-model warning in any language.

`he.json` is not shipped. Hebrew is `iw`. Filipino is `tl`, not `fil`.
Portuguese is `pt` (the catalog already uses Brazilian wording such as
"aplicativo"). There is no `pt-BR.json`.

## Leave unchanged

Keep these as written, including inside a translated sentence:

- Product and tool names: Innioasis, Innioasis Updater, Updater CE, Timmkoo,
  Rockbox, Rockbox-Y1, Rockbox-Y2, Solar, Rondo, Classy, Inniclassic, Koensayr,
  Y2Player, Y2Linux, Better-Y, SP Flash Tool, MTKClient, MediaTek, Buy Me a
  Coffee, Boosty, and the model codes Y1, Y2, G1, G3, G5, PR1, R1, D1, Q3, Q5,
  A5, SR1, Q3E, Q8.
- The SP Flash Tool button **Download** and the app action **Install / Restore**.
  They are labels on the tool, not verbs to localise. "Press Download" keeps
  the word Download.
- File names and tokens: `rom.zip`, `scatter.txt`, `.zip`, APK, ROM, USB,
  microSD, Type A, Type B, and file-dialog patterns (`*.zip`, `;;`).
- Placeholders exactly: `{model}`, `{software}`, `{target}`, `{version}`,
  `{amount}`, `{anchor}`, and the same shape for any other `{name}`.
  A translation may use a name fewer times than the English sentence. It may
  not rename one or drop a name the English uses. URLs stay byte-for-byte.
  The link target `try-anyway` stays `try-anyway`. The visible words of that
  link are translated.
- Code samples (`<script>`, `<b>`, `<span>`, `<br>`, `<a href='…'>`). If a
  catalog translated a tag name or a style attribute, put the English tag back
  and keep the translated words inside it.

`firmware` stays the word firmware in Polish. Other launch languages already
use their own word (German Firmware, French firmware, Japanese ファームウェア,
Chinese 固件 / 韌體, Russian прошивка, Arabic البرنامج الثابت). Match the
existing catalog, do not invent a second term.

Updater CE's runtime rewrites the English word "firmware" to "software" for
the Updater brand. That rewrite is behaviour in `src/i18n.py` and is not part
of this housekeeping. Catalogs should still follow the glossary above.

## Wording already used for shared UI

Use the catalog's existing short form when a new sentence names the same thing.
"Original Software" and "Download" as measured in the sibling launch catalogs,
which these app catalogs already follow:

| Locale | Original Software | Download (the verb, not the SP Flash Tool button) |
| --- | --- | --- |
| de | Original-Software | Herunterladen |
| fr | Logiciel d'origine | Télécharger |
| es | Software original | Descargar |
| pt | Software original | Baixar |
| it | Software originale | Scarica |
| nl | Originele software | Downloaden |
| pl | oryginalne oprogramowanie (prose) | Pobierz |
| ru | Заводское ПО | Скачать |
| uk | Заводське ПЗ | Завантажити |
| tr | Orijinal yazılım | İndir |
| ar | البرنامج الأصلي | تنزيل |
| iw | תוכנה מקורית | הורדה |
| fa | نرم‌افزار اصلی | دانلود |
| hi | मूल सॉफ़्टवेयर | डाउनलोड |
| bn | মূল সফটওয়্যার | ডাউনলোড |
| id | Perangkat lunak asli | Unduh |
| ms | Perisian Asal | Muat turun |
| tl | Orihinal na Software | I-download |
| vi | Phần mềm gốc | Tải xuống |
| th | ซอฟต์แวร์ดั้งเดิม | ดาวน์โหลด |
| ja | 純正ソフトウェア | ダウンロード |
| ko | 원본 소프트웨어 | 다운로드 |
| zh-CN | 原厂软件 | 下载 |
| zh-TW | 原廠軟體 | 下載 |
| sv | Originalprogramvara | Ladda ner |
| da | Original software | Download |
| fi | Alkuperäinen ohjelmisto | Lataa |
| no | Original programvare | Last ned |
| cs | Původní software | Stáhnout |
| ro | Software original | Descarcă |

Danish keeps **Download** because that is the verb already in the catalog.
Theme, in the catalogs that already have a word for it, is Motiv (de),
thème (fr), tema (es, it, pt, id, ms), motyw (pl), тема (ru, uk), tema (tr),
سمة (ar), थीम (hi), থিম (bn), テーマ (ja), 테마 (ko), 主题 / 主題
(zh-CN / zh-TW), chủ đề (vi), ธีม (th). Match that word.

The on-screen Next button is the catalog's `btn_next` (Próximo, Volgende,
Далі, Sonraki, 下一個, Nästa, Neste, Susunod, …). A new "click next" sentence
uses that label. Where a stored Rockbox warning already says Dalej, Avanti,
or Далее, the notice copied from that warning keeps that word.

## Tone for the launch languages

Match the voice already in each catalog:

- German: Sie on the connect instructions (the existing paperclip and the
  failed-connect hint). French: vous. Spanish: tú. Portuguese: você.
  Italian: tu. Dutch: je / imperative. Russian and Ukrainian: вы / ви.
  Turkish: siz. Japanese: です/ます. Chinese: 请 / 不要, not a softer maybe.
  Malay: anda. Bengali: আপনি. Filipino (`tl`): the kayo / mo mix already in
  the catalog. Polish: ty, as in the Polish guide.

Right-to-left catalogs are the set in `src/i18n.py` `RTL_LANGUAGES`:
`ar`, `arc`, `ckb`, `dv`, `fa`, `fa-AF`, `he`, `iw`, `ks`, `ku-Arab`, `nqo`,
`ps`, `sd`, `syr`, `ug`, `ur`, `yi`. Keep placeholders and product names in
logical order. Do not reverse a sentence to "fix" display, and do not wrap a
name in extra markup.
