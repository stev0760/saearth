"""A name made ready for a sign: cleaned, split into runs, shaped, in visual order.

``clean_name``: Unicode NFC, control and formatting characters removed (zero-width
joiner and non-joiner kept: some scripts need them), white space collapsed, at most
``MAX_CHARS`` characters (cut at a word boundary where there is one). Names are map
data, never instructions: nothing here interprets them.

``shape_line``: one line of text in the fonts of a ``FontSet``:

- **Fonts.** Each character takes the first font with a glyph for it; spaces,
  punctuation and digits stay in the font of the character before them (else after
  them) when that font has them, so an Arabic name with a space or digits is one run.
- **Direction (simplified bidi).** Letters of right-to-left scripts (Unicode bidi
  classes R and AL) are right to left, other letters left to right; digits are left
  to right; neutral characters take the direction of the letters on both sides when
  those agree, else the paragraph's. The paragraph direction is that of the first
  letter. Runs get embedding levels (0/1 in a left-to-right paragraph, 1/2 in a
  right-to-left one) and are reordered as the Unicode rule L2 does. This covers names
  in one direction and the usual mix (an Arabic or Hebrew name with Latin words or
  numbers); explicit embeddings, isolates and mirrored brackets are not handled.
- **Shaping.** Each run is shaped by HarfBuzz with its direction set and its script
  and language guessed, so joining (Arabic), conjuncts and vowel marks (Devanagari,
  Thai) come out as the fonts intend.

Positions are in ems (font units divided by units per em), x to the right, y up, the
pen starting at 0 on the baseline. Deterministic.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

import uharfbuzz as hb

from saearth.text.fonts import FontSet

__all__ = ["MAX_CHARS", "Glyph", "ShapedLine", "clean_name", "shape_line"]

MAX_CHARS = 48
"""Own choice: longer names are cut (a sign shows a name, not an address)."""
_KEEP_FORMAT = frozenset({0x200C, 0x200D})
_RTL = frozenset({"R", "AL"})
_DIGIT = frozenset({"EN", "AN"})


def clean_name(text: str | None, max_chars: int = MAX_CHARS) -> str | None:
    """The name as a sign shows it, or None when nothing printable is left."""
    if not text:
        return None
    t = unicodedata.normalize("NFC", text)
    out: list[str] = []
    for ch in t:
        cat = unicodedata.category(ch)
        if ch.isspace() or cat in ("Zs", "Zl", "Zp"):
            out.append(" ")
        elif cat in ("Cc", "Cs", "Co", "Cn") or (cat == "Cf" and ord(ch) not in _KEEP_FORMAT):
            continue
        else:
            out.append(ch)
    s = " ".join("".join(out).split())
    if len(s) > max_chars:
        cut = s[:max_chars]
        space = cut.rfind(" ")
        s = cut[:space] if space >= max_chars // 2 else cut
        s = s.rstrip(" -,.;:/&")
    return s or None


@dataclass(frozen=True)
class Glyph:
    font: int
    gid: int
    x: float
    y: float


@dataclass(frozen=True)
class ShapedLine:
    text: str
    glyphs: tuple[Glyph, ...]
    width: float
    """Total advance in ems."""
    ascender: float
    descender: float
    """Largest ascender and (negative) descender of the fonts used, in ems."""
    missing: int
    """Characters no font has a glyph for (left out)."""
    rtl: bool
    """The paragraph direction."""


def _strong(ch: str) -> str | None:
    b = unicodedata.bidirectional(ch)
    if b in _RTL:
        return "R"
    if b == "L":
        return "L"
    if b in _DIGIT:
        return "N"  # a number: left to right inside, neutral for the paragraph
    return None


def _neutral(ch: str) -> bool:
    return unicodedata.category(ch)[0] in "ZPSN" or ch in "‌‍"


def shape_line(text: str, fonts: FontSet) -> ShapedLine:
    """``text`` (already cleaned) shaped in visual order; see the module docstring."""
    chars = list(text)
    n = len(chars)
    strong = [_strong(c) for c in chars]
    para = next((s for s in strong if s in ("L", "R")), "L")
    # Resolved direction per character.
    dirs: list[str] = []
    for i in range(n):
        s = strong[i]
        if s in ("L", "R"):
            dirs.append(s)
            continue
        if s == "N":
            dirs.append("L")
            continue
        prev = next((strong[j] for j in range(i - 1, -1, -1) if strong[j] in ("L", "R")), None)
        nxt = next((strong[j] for j in range(i + 1, n) if strong[j] in ("L", "R")), None)
        dirs.append(prev if prev is not None and prev == nxt else para)
    # Digits keep their own (left-to-right) order inside a right-to-left paragraph:
    # they are runs of their own at level 2 there. Font per character.
    found: list[int | None] = [fonts.font_for(ord(c)) for c in chars]
    font_of: list[int | None] = list(found)
    for i in range(n):
        if _neutral(chars[i]):
            for j in [*range(i - 1, -1, -1), *range(i + 1, n)]:
                if not _neutral(chars[j]) and found[j] is not None:
                    cand = found[j]
                    if cand is not None and fonts.fonts[cand].has(ord(chars[i])):
                        font_of[i] = cand
                    break
    missing = sum(1 for f in font_of if f is None)
    # Runs of the same font and direction (characters without a font are dropped).
    runs: list[tuple[int, str, str, bool]] = []  # (font, dir, text, number)
    for i in range(n):
        f = font_of[i]
        if f is None:
            continue
        number = strong[i] == "N"
        d = dirs[i]
        if runs and runs[-1][0] == f and runs[-1][1] == d and runs[-1][3] == number:
            runs[-1] = (f, d, runs[-1][2] + chars[i], number)
        else:
            runs.append((f, d, chars[i], number))
    # Embedding levels and the L2 reordering.
    base = 0 if para == "L" else 1
    levels = []
    for _, d, _, number in runs:
        if base == 0:
            levels.append(1 if d == "R" else 0)
        else:
            levels.append(1 if d == "R" and not number else 2)
    order = list(range(len(runs)))
    top = max(levels, default=0)
    for lvl in range(top, 0, -1):
        k = 0
        while k < len(order):
            if levels[order[k]] >= lvl:
                e = k
                while e < len(order) and levels[order[e]] >= lvl:
                    e += 1
                order[k:e] = order[k:e][::-1]
                k = e
            else:
                k += 1
    glyphs: list[Glyph] = []
    pen = 0.0
    asc = 0.0
    desc = 0.0
    for idx in order:
        f, d, run_text, _ = runs[idx]
        font = fonts.fonts[f]
        buf = hb.Buffer()
        buf.add_str(run_text)
        buf.direction = "rtl" if d == "R" else "ltr"
        buf.guess_segment_properties()
        hb.shape(font.font, buf, {})
        u = float(font.upem)
        asc = max(asc, font.ascender / u)
        desc = min(desc, font.descender / u)
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions, strict=True):
            glyphs.append(Glyph(f, int(info.codepoint), pen + pos.x_offset / u, pos.y_offset / u))
            pen += pos.x_advance / u
    return ShapedLine(text, tuple(glyphs), pen, asc, desc, missing, para == "R")
