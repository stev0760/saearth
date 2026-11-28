"""Glyph outlines filled into a coverage image with NumPy.

The outlines come from HarfBuzz (``hb.Font.draw_glyph_with_pen``, in font units).
Curves are flattened into ``CURVE_STEPS`` straight pieces each; the polygon is filled
with the non-zero winding rule at ``SUPERSAMPLE`` x ``SUPERSAMPLE`` samples per pixel
(sample centres, spans by a difference array), and the samples are averaged into a
coverage value per pixel in [0, 1]. Only float64 arithmetic in a fixed order: the same
outlines give the same pixels on every machine.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from saearth.text.fonts import FontSet
from saearth.text.shape import ShapedLine

__all__ = ["CURVE_STEPS", "SUPERSAMPLE", "fill_polygons", "render_line", "text_mask"]

F64 = NDArray[np.float64]
F32 = NDArray[np.float32]

CURVE_STEPS = 6
SUPERSAMPLE = 4


@dataclass
class _Pen:
    """A fontTools-style pen collecting closed polylines (font units)."""

    contours: list[list[tuple[float, float]]] = field(default_factory=list)
    _cur: list[tuple[float, float]] = field(default_factory=list)

    def moveTo(self, p: tuple[float, float]) -> None:
        if self._cur:
            self.contours.append(self._cur)
        self._cur = [(float(p[0]), float(p[1]))]

    def lineTo(self, p: tuple[float, float]) -> None:
        self._cur.append((float(p[0]), float(p[1])))

    def qCurveTo(self, *points: tuple[float, float]) -> None:
        # TrueType: off-curve points with implied on-curve midpoints, the last on-curve.
        pts = [(float(x), float(y)) for x, y in points]
        start = self._cur[-1]
        offs = pts[:-1]
        end = pts[-1]
        for i, c in enumerate(offs):
            e = (
                end
                if i == len(offs) - 1
                else ((c[0] + offs[i + 1][0]) / 2, (c[1] + offs[i + 1][1]) / 2)
            )
            for k in range(1, CURVE_STEPS + 1):
                t = k / CURVE_STEPS
                a = (1 - t) * (1 - t)
                b = 2 * (1 - t) * t
                d = t * t
                self._cur.append(
                    (a * start[0] + b * c[0] + d * e[0], a * start[1] + b * c[1] + d * e[1])
                )
            start = e
        if not offs:
            self._cur.append(end)

    def curveTo(self, *points: tuple[float, float]) -> None:
        p0 = self._cur[-1]
        c1, c2, p3 = ((float(x), float(y)) for x, y in points[-3:])
        for k in range(1, CURVE_STEPS + 1):
            t = k / CURVE_STEPS
            u = 1 - t
            w0, w1, w2, w3 = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
            self._cur.append(
                (
                    w0 * p0[0] + w1 * c1[0] + w2 * c2[0] + w3 * p3[0],
                    w0 * p0[1] + w1 * c1[1] + w2 * c2[1] + w3 * p3[1],
                )
            )

    def closePath(self) -> None:
        if self._cur:
            self.contours.append(self._cur)
        self._cur = []

    endPath = closePath


def fill_polygons(contours: list[F64], width: int, height: int) -> F32:
    """Coverage in [0, 1] of closed polygons (pixel coordinates, y down) under the
    non-zero winding rule."""
    s = SUPERSAMPLE
    hw, hh = width * s, height * s
    if not contours:
        return np.zeros((height, width), dtype=np.float32)
    segs = []
    for c in contours:
        if len(c) < 3:
            continue
        a = c * s
        b = np.roll(a, -1, axis=0)
        segs.append(np.hstack([a, b]))
    if not segs:
        return np.zeros((height, width), dtype=np.float32)
    e = np.vstack(segs)
    e = e[e[:, 1] != e[:, 3]]
    up = e[:, 3] > e[:, 1]
    y0 = np.where(up, e[:, 1], e[:, 3])
    y1 = np.where(up, e[:, 3], e[:, 1])
    x0 = np.where(up, e[:, 0], e[:, 2])
    x1 = np.where(up, e[:, 2], e[:, 0])
    wind = np.where(up, 1, -1)
    slope = (x1 - x0) / (y1 - y0)
    hi = np.zeros((hh, hw), dtype=bool)
    r0 = max(int(np.floor(y0.min())), 0)
    r1 = min(int(np.ceil(y1.max())), hh)
    for r in range(r0, r1):
        yc = r + 0.5
        m = (y0 <= yc) & (yc < y1)
        if not m.any():
            continue
        xs = x0[m] + (yc - y0[m]) * slope[m]
        ws = wind[m]
        order = np.lexsort((ws, xs))
        xs = xs[order]
        ws = ws[order]
        acc = np.cumsum(ws)
        inside = acc[:-1] != 0
        if not inside.any():
            continue
        xa = xs[:-1][inside]
        xb = xs[1:][inside]
        ca = np.clip(np.ceil(xa - 0.5), 0, hw).astype(np.int64)
        cb = np.clip(np.ceil(xb - 0.5), 0, hw).astype(np.int64)
        diff = np.zeros(hw + 1, dtype=np.int64)
        np.add.at(diff, ca, 1)
        np.add.at(diff, cb, -1)
        hi[r] = np.cumsum(diff[:-1]) > 0
    cov = hi.reshape(height, s, width, s).mean(axis=(1, 3))
    return cov.astype(np.float32)


def _line_contours(
    line: ShapedLine, fonts: FontSet, size_px: float, x0: float, baseline: float
) -> list[F64]:
    out: list[F64] = []
    for g in line.glyphs:
        font = fonts.fonts[g.font]
        pen = _Pen()
        font.font.draw_glyph_with_pen(g.gid, pen)
        pen.closePath()
        k = size_px / font.upem
        gx = x0 + g.x * size_px
        gy = baseline - g.y * size_px
        for c in pen.contours:
            a = np.asarray(c, dtype=np.float64)
            pts = np.column_stack([gx + a[:, 0] * k, gy - a[:, 1] * k])
            out.append(pts)
    return out


def render_line(
    line: ShapedLine,
    fonts: FontSet,
    size_px: float,
    width: int,
    height: int,
    x0: float,
    baseline: float,
) -> F32:
    """Coverage of ``line`` drawn ``size_px`` per em, pen starting at (``x0``,
    ``baseline``) in a ``width`` x ``height`` image (y down)."""
    return fill_polygons(_line_contours(line, fonts, size_px, x0, baseline), width, height)


def text_mask(line: ShapedLine, fonts: FontSet, size_px: float, pad: int = 2) -> F32:
    """The line alone, tightly sized (for tests and previews)."""
    w = max(int(np.ceil(line.width * size_px)) + 2 * pad, 1)
    h = max(int(np.ceil((line.ascender - line.descender) * size_px)) + 2 * pad, 1)
    return render_line(line, fonts, size_px, w, h, pad, pad + line.ascender * size_px)
