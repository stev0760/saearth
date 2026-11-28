# Bundled fonts

Fonts for the name signs the build draws (`saearth.text`, `docs/spikes/26-businesses-and-signs.md`).
All are from the Noto project, licensed under the SIL Open Font License 1.1 (`OFL.txt`
in this folder): they may be bundled and redistributed with software, including MIT
software, keep their licence and names, and may not be sold on their own. Downloaded
2026-11-26 from `https://github.com/notofonts/notofonts.github.io/raw/main/fonts/<family>/hinted/ttf/`.

| File | Covers | Copyright (from the font's name table) | Version | SHA-256 |
|---|---|---|---|---|
| NotoSans-Bold.ttf | Latin, Greek, Cyrillic | Copyright 2022 The Noto Project Authors (https://github.com/notofonts/latin-greek-cyrillic) | 2.015 | 1df075a380fc7cb898acf64c1f7b3b4dd780de3caa860178bf929de35817a913 |
| NotoSansArabic-Bold.ttf | Arabic | Copyright 2022 The Noto Project Authors (https://github.com/notofonts/arabic) | 2.013 | 4e5462d2e8be880317b9f49b5b2da109ddb6a3563d91cc604b67f3535832a555 |
| NotoSansHebrew-Bold.ttf | Hebrew | Copyright 2024 The Noto Project Authors (https://github.com/notofonts/hebrew) | 3.001 | da9226e886c245a7e11673c24dec82bded64d8574c1e1f03983bf89297d2aaa8 |
| NotoSansDevanagari-Bold.ttf | Devanagari | Copyright 2022 The Noto Project Authors (https://github.com/notofonts/devanagari) | 2.007 | 6a09c8d797cfc803d32cdc731e809424d74cbaff59f503de34ade421a08e5bc2 |
| NotoSansThai-Bold.ttf | Thai | Copyright 2022 The Noto Project Authors (https://github.com/notofonts/thai) | 2.002 | 2ac6c6e8a478e23b15f76e4894af1fa2210f8f350e4e6e54aad530bec03efbfb |

`OFL.txt` is the licence text as shipped with Noto Sans (latin-greek-cyrillic); the
other families use the same licence text with their own copyright line, given above.

Chinese, Japanese and Korean are not bundled (one font is 8 to 16 MB). Put a font file
in a folder and name it in `SAEARTH_FONTS_EXTRA_DIR`; it is used after these, for the
characters they lack.
