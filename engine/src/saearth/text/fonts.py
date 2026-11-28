"""The fonts signs are drawn with.

Bundled (``data/fonts`` of the source checkout, or ``SAEARTH_FONTS_DIR``): the Noto
family in bold, SIL Open Font License 1.1 (``data/fonts/OFL.txt``), which allows use,
bundling and redistribution with any software, MIT included, as long as the fonts are
not sold on their own and keep their licence:

- ``NotoSans-Bold.ttf``: Latin (with diacritics), Greek, Cyrillic;
- ``NotoSansArabic-Bold.ttf``, ``NotoSansHebrew-Bold.ttf``: right-to-left scripts;
- ``NotoSansDevanagari-Bold.ttf``, ``NotoSansThai-Bold.ttf``: scripts that need shaping.

Chinese, Japanese and Korean are not bundled (one CJK font is 8 to 16 MB); a font
dropped into an extra folder (``SAEARTH_FONTS_EXTRA_DIR``, every ``.ttf`` / ``.otf``
in name order after the bundled ones) is used for the characters the bundled fonts
lack. A name with a character no font covers is shortened or dropped by the sign rule
(``saearth.generate.signs``), with a finding.

Every character goes to the first font in the order above that has a glyph for it.
The set's ``fingerprint`` (file names and SHA-256) goes into the build log: the same
fingerprint, text and uharfbuzz version give the same pixels.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import uharfbuzz as hb

__all__ = [
    "BUNDLED",
    "ENV_FONTS_DIR",
    "ENV_FONTS_EXTRA_DIR",
    "Font",
    "FontSet",
    "FontSetError",
    "default_fonts_dirs",
    "load_font_set",
]

ENV_FONTS_DIR = "SAEARTH_FONTS_DIR"
ENV_FONTS_EXTRA_DIR = "SAEARTH_FONTS_EXTRA_DIR"
BUNDLED = (
    "NotoSans-Bold.ttf",
    "NotoSansArabic-Bold.ttf",
    "NotoSansHebrew-Bold.ttf",
    "NotoSansDevanagari-Bold.ttf",
    "NotoSansThai-Bold.ttf",
)


class FontSetError(RuntimeError):
    pass


@dataclass(frozen=True, eq=False)
class Font:
    name: str
    sha256: str
    font: hb.Font
    upem: int
    ascender: float
    """In font units, from the font's own extents."""
    descender: float

    def has(self, codepoint: int) -> bool:
        return self.font.get_nominal_glyph(codepoint) is not None


@dataclass(frozen=True, eq=False)
class FontSet:
    fonts: tuple[Font, ...]

    def font_for(self, codepoint: int) -> int | None:
        """Index of the first font with a glyph for ``codepoint`` (None: no font)."""
        for i, f in enumerate(self.fonts):
            if f.has(codepoint):
                return i
        return None

    @property
    def fingerprint(self) -> str:
        return ", ".join(f"{f.name} {f.sha256[:12]}" for f in self.fonts)


def default_fonts_dirs() -> tuple[Path, ...]:
    """The bundled folder (``SAEARTH_FONTS_DIR`` or ``data/fonts`` of the checkout),
    then the extra folder when ``SAEARTH_FONTS_EXTRA_DIR`` is set."""
    out: list[Path] = []
    env = os.environ.get(ENV_FONTS_DIR)
    if env:
        out.append(Path(env))
    else:
        repo = Path(__file__).resolve().parents[4] / "data" / "fonts"
        if repo.is_dir():
            out.append(repo)
    extra = os.environ.get(ENV_FONTS_EXTRA_DIR)
    if extra:
        out.append(Path(extra))
    return tuple(out)


def _load(path: Path) -> Font:
    data = path.read_bytes()
    face = hb.Face(hb.Blob(data))
    font = hb.Font(face)
    upem = int(face.upem)
    font.scale = (upem, upem)
    ext = font.get_font_extents("ltr")
    return Font(
        path.name,
        hashlib.sha256(data).hexdigest(),
        font,
        upem,
        float(ext.ascender),
        float(ext.descender),
    )


def load_font_set(dirs: Sequence[Path] | None = None) -> FontSet:
    """The bundled fonts in their fixed order from the first folder, then every other
    font file of the folders in name order."""
    dirs = tuple(dirs) if dirs is not None else default_fonts_dirs()
    if not dirs:
        raise FontSetError(f"no fonts folder found (set {ENV_FONTS_DIR})")
    fonts: list[Font] = []
    seen: set[str] = set()
    first = dirs[0]
    for name in BUNDLED:
        p = first / name
        if p.is_file():
            fonts.append(_load(p))
            seen.add(name.lower())
    for d in dirs:
        if not d.is_dir():
            continue
        for p in sorted(d.iterdir(), key=lambda q: q.name.lower()):
            if p.suffix.lower() in (".ttf", ".otf") and p.name.lower() not in seen:
                fonts.append(_load(p))
                seen.add(p.name.lower())
    if not fonts:
        raise FontSetError(f"no font files in {', '.join(str(d) for d in dirs)}")
    return FontSet(tuple(fonts))
