"""Sign board pictures: a place's name drawn on a plain board, packed into atlases.

A board is a ``SLOT_W`` x ``SLOT_H`` picture (4 : 1; a large board for big stores is
twice as wide and twice as tall). Its look is a ``BoardStyle`` from the regional
preset (``sign style`` lines, ``saearth.generate.signs``): a board colour, a text
colour, an optional border and an optional band along the bottom. Text is drawn by
``saearth.text`` (bundled fonts, HarfBuzz shaping, NumPy fill), so the same name and
style give the same pixels on every machine.

Fitting the name (``fit_name``), first that works:

1. one line at the full size (the font's height filling ``TEXT_FILL`` of the board);
2. one line shrunk to the board width, down to ``MIN_SHRINK`` of the full size;
3. two lines split at the space that balances them best, each at most half the
   height, not below ``MIN_TWO_LINE`` of the full size;
4. shortened: words dropped from the end (characters, for a name without spaces)
   until one line fits at ``MIN_SHRINK``; the rest is left out, and the fit says so.

Atlases (``pack_atlas``): boards of one tile share one texture, ``ATLAS_W`` wide and a
power of two tall (at most ``ATLAS_MAX_H``), compressed as DXT1 in the build.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.text.fonts import FontSet
from saearth.text.raster import render_line
from saearth.text.shape import ShapedLine, shape_line

__all__ = [
    "ATLAS_MAX_H",
    "ATLAS_W",
    "SLOT_H",
    "SLOT_W",
    "BoardStyle",
    "Fit",
    "draw_board",
    "fit_name",
    "pack_atlas",
]

U8 = NDArray[np.uint8]
F32 = NDArray[np.float32]
Rgb = tuple[int, int, int]

SLOT_W, SLOT_H = 256, 64
ATLAS_W = 512
ATLAS_MAX_H = 1024
TEXT_FILL = 0.78
MIN_SHRINK = 0.55
MIN_TWO_LINE = 0.5
MARGIN = 0.10
"""Own choices: share of the board height kept clear round the text."""


@dataclass(frozen=True)
class BoardStyle:
    name: str
    board: Rgb
    text: Rgb
    border: Rgb | None = None
    band: Rgb | None = None


@dataclass(frozen=True, eq=False)
class Fit:
    lines: tuple[ShapedLine, ...]
    size: float
    """Font size in ems per board height (multiply by the height in pixels)."""
    how: str
    """``full``, ``shrunk``, ``two lines`` or ``shortened``."""
    shown: str


def _line(text: str, fonts: FontSet) -> ShapedLine:
    return shape_line(text, fonts)


def fit_name(name: str, fonts: FontSet, aspect: float) -> Fit | None:
    """How ``name`` goes on a board ``aspect`` times as wide as tall (sizes relative to
    the board height); None when no character of it can be drawn."""
    inner_h = 1.0 - 2 * MARGIN
    inner_w = aspect - 2 * MARGIN
    one = _line(name, fonts)
    if not one.glyphs:
        return None
    em_h = max(one.ascender - one.descender, 1e-6)
    full = TEXT_FILL * inner_h / em_h
    if one.width * full <= inner_w:
        return Fit((one,), full, "full", name)
    shrink = inner_w / one.width
    if shrink >= MIN_SHRINK * full:
        return Fit((one,), shrink, "shrunk", name)
    words = name.split(" ")
    if len(words) > 1:
        best: tuple[float, ShapedLine, ShapedLine] | None = None
        for k in range(1, len(words)):
            a = _line(" ".join(words[:k]), fonts)
            b = _line(" ".join(words[k:]), fonts)
            w = max(a.width, b.width)
            if best is None or w < best[0]:
                best = (w, a, b)
        if best is not None:
            w, a, b = best
            em2 = max(a.ascender - a.descender, b.ascender - b.descender, 1e-6)
            size = min(0.92 * inner_h / 2 / em2, inner_w / max(w, 1e-6))
            if size >= MIN_TWO_LINE * full:
                return Fit((a, b), size, "two lines", name)
    # Shortened: drop words from the end, then characters (a name without spaces, or
    # one long first word).
    tries: list[str] = []
    if len(words) > 1:
        tries += [" ".join(words[:n]) for n in range(len(words) - 1, 0, -1)]
    tries += [name[:n] for n in range(len(name) - 1, 0, -1)]
    for raw in tries:
        text = raw.rstrip(" -,.;:/&")
        if not text:
            continue
        cand = _line(text, fonts)
        if not cand.glyphs:
            continue
        size = min(full, inner_w / max(cand.width, 1e-6))
        if size >= MIN_SHRINK * full:
            return Fit((cand,), size, "shortened", text)
    return None


def draw_board(fit: Fit, style: BoardStyle, fonts: FontSet, width: int, height: int) -> U8:
    """The board as RGBA (opaque)."""
    img = np.empty((height, width, 3), dtype=np.float32)
    img[:] = style.board
    if style.band is not None:
        bh = max(round(height * 0.14), 2)
        img[height - bh :, :] = style.band
    if style.border is not None:
        t = max(round(height * 0.06), 1)
        img[:t, :] = style.border
        img[-t:, :] = style.border
        img[:, :t] = style.border
        img[:, -t:] = style.border
    size_px = fit.size * height
    cover = np.zeros((height, width), dtype=np.float32)
    n = len(fit.lines)
    inner_top = MARGIN * height
    inner_h = height * (1.0 - 2 * MARGIN)
    slot = inner_h / n
    for i, line in enumerate(fit.lines):
        em = line.ascender - line.descender
        text_h = em * size_px
        top = inner_top + slot * i + (slot - text_h) / 2.0
        baseline = top + line.ascender * size_px
        x0 = (width - line.width * size_px) / 2.0
        cover = np.maximum(cover, render_line(line, fonts, size_px, width, height, x0, baseline))
    a = cover[..., None]
    img = img * (1.0 - a) + np.asarray(style.text, dtype=np.float32) * a
    out = np.empty((height, width, 4), dtype=np.uint8)
    out[..., :3] = np.clip(np.rint(img), 0, 255).astype(np.uint8)
    out[..., 3] = 255
    return out


@dataclass(frozen=True)
class AtlasSlot:
    x: int
    y: int
    w: int
    h: int


def pack_atlas(sizes: Sequence[tuple[int, int]]) -> tuple[list[AtlasSlot | None], int]:
    """Shelf packing in the given order (rows of ``SLOT_H`` multiples, ``ATLAS_W``
    wide). Returns a slot per board (None: no room left) and the atlas height (a power
    of two, at least ``SLOT_H``)."""
    slots: list[AtlasSlot | None] = []
    x = y = 0
    row_h = 0
    for w, h in sizes:
        if x + w > ATLAS_W:
            x = 0
            y += row_h
            row_h = 0
        if y + h > ATLAS_MAX_H:
            slots.append(None)
            continue
        slots.append(AtlasSlot(x, y, w, h))
        x += w
        row_h = max(row_h, h)
    used = y + row_h
    height = SLOT_H
    while height < used:
        height *= 2
    return slots, height
