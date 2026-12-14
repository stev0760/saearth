"""Canopy stage: long-range stand-ins for trees, as plain geometry.

Stock trees are drawn to their model's draw distance (150 m for the generic trees) and
the game's normal object scan stops at 300 m whatever the draw distance. Past that,
woods would be bare. This stage makes the geometry the caller merges into the terrain
tiles' existing long-range stand-ins (``LODsaeNNN``), so it costs no object
definition, no pool slot and no renderer list entry:

- ``canopy_points``: crown positions on a jittered grid over the forest weight of the
  props stage, plus one per given tree (street and park trees);
- ``canopy_mesh``: one closed low-poly crown per point (a pentagonal double pyramid,
  ten triangles) with baked top-to-bottom shading in the vertex colours;
- ``mottle``: per-sample colour variation for woods on coarse terrain (the scenic
  ring), where crowns would be far below a pixel.

Every random choice is a hash of a key and integer grid coordinates (``hash01``), so a
build is the same on every run and every platform.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.writers.mesh import Rgba, TriMesh, Vec3

F64 = NDArray[np.float64]
GroundFn = Callable[[F64, F64], F64]

CELL_M = 18.0
"""Spacing of the crown grid. Real crowns touch; at 300 m and beyond these read as a
lumpy canopy over the tinted ground."""
WEIGHT_MIN = 0.35
"""Forest weight below which no crown is placed (the edge of a wood is near 0.5)."""
RADIUS_M = (4.5, 7.5)
HEIGHT_M = (11.0, 19.0)
"""Crown top above the ground."""
BOTTOM_SHARE = 0.08
"""Crown bottom near the ground, so a crown reads as a tree mass, not a floating
diamond (seen at 400 m in the first run with 0.3)."""
WAIST_SHARE = 0.45
SIDES = 5
SHADE = (0.55, 0.85, 1.15)
ROUND_RINGS = ((0.38, 1.0, 0.8), (0.68, 0.88, 1.0))
"""Round crowns: (height share, radius share, shade) of the lower and upper ring."""
"""Colour factors for the bottom, waist and top vertices."""
TONE_SPREAD = 0.25
"""Each crown's colour is scaled by 1 +- this (a hash per crown)."""
LUMPY_SIDES = 6
LUMPY_RINGS = ((0.40, 1.0, 0.85), (0.70, 0.82, 1.0))
"""Lumpy crowns: (height share, radius share, shade) of the lower and upper ring."""
LUMPY_RADIUS = 0.22
LUMPY_HEIGHT = 0.06
LUMPY_TONE = 0.08
"""Lumpy crowns: each ring vertex's radius, height (share of the crown's height) and
colour vary by up to this, a hash of the crown's place and the vertex."""

_M1 = np.uint64(0xBF58476D1CE4E5B9)
_M2 = np.uint64(0x94D049BB133111EB)


def _seed(key: str) -> np.uint64:
    return np.uint64(int.from_bytes(hashlib.sha256(key.encode("utf-8")).digest()[:8], "big"))


def _mix(z: NDArray[np.uint64]) -> NDArray[np.uint64]:
    """splitmix64 finaliser (wrapping uint64 arithmetic)."""
    z = (z ^ (z >> np.uint64(30))) * _M1
    z = (z ^ (z >> np.uint64(27))) * _M2
    out: NDArray[np.uint64] = z ^ (z >> np.uint64(31))
    return out


def hash01(key: str, *coords: NDArray[np.integer] | int) -> F64:
    """A number in [0, 1) per element, from the key and integer coordinates."""
    arrays = np.broadcast_arrays(*(np.asarray(c, dtype=np.int64) for c in coords))
    with np.errstate(over="ignore"):
        z = np.full(arrays[0].shape if arrays else (), _seed(key), dtype=np.uint64)
        for a in arrays:
            z = _mix(z ^ a.astype(np.uint64))
        z = _mix(z)
    out: F64 = (z >> np.uint64(11)).astype(np.float64) / float(1 << 53)
    return out


@dataclass(frozen=True, eq=False)
class CanopyPoints:
    x: F64
    y: F64
    radius: F64
    height: F64
    tone: F64
    """Colour factor around 1."""
    angle: F64
    """Rotation of the crown's pentagon, radians."""

    def __len__(self) -> int:
        return int(self.x.size)

    def select(self, keep: NDArray[np.bool_]) -> CanopyPoints:
        return CanopyPoints(
            self.x[keep],
            self.y[keep],
            self.radius[keep],
            self.height[keep],
            self.tone[keep],
            self.angle[keep],
        )

    @staticmethod
    def join(parts: Sequence[CanopyPoints]) -> CanopyPoints:
        if not parts:
            empty = np.zeros(0)
            return CanopyPoints(empty, empty, empty, empty, empty, empty)
        return CanopyPoints(
            *(
                np.concatenate([getattr(p, f) for p in parts])
                for f in ("x", "y", "radius", "height", "tone", "angle")
            )
        )


def _shape(key: str, ids: Sequence[NDArray[np.integer]]) -> tuple[F64, F64, F64, F64]:
    radius = RADIUS_M[0] + (RADIUS_M[1] - RADIUS_M[0]) * hash01(key + "/r", *ids)
    height = HEIGHT_M[0] + (HEIGHT_M[1] - HEIGHT_M[0]) * hash01(key + "/h", *ids)
    tone = 1.0 + TONE_SPREAD * (2.0 * hash01(key + "/t", *ids) - 1.0)
    angle = 2.0 * math.pi * hash01(key + "/a", *ids)
    return radius, height, tone, angle


def canopy_points(
    weight: NDArray[np.floating],
    origin: tuple[float, float],
    spacing: float,
    *,
    cell_m: float = CELL_M,
    key: str = "canopy",
    blocked: NDArray[np.bool_] | None = None,
) -> CanopyPoints:
    """Crowns over a forest weight grid (node (r, c) at origin + (c, r) * spacing).

    The crown grid is global (cell (i, j) spans origin + (j, i) * cell_m), each cell
    holding at most one crown jittered inside it. A crown is kept when the weight at
    its point (nearest node) is at least ``WEIGHT_MIN`` and a hash is below the weight
    rescaled to 0..1 above ``WEIGHT_MIN``: full cover deep inside, thinning at edges.
    ``blocked`` (per cell of the weight grid: roads, buildings, water) removes crowns
    whose point falls in a blocked cell.
    """
    w = np.asarray(weight, dtype=np.float64)
    rows, cols = w.shape
    span_x = (cols - 1) * spacing
    span_y = (rows - 1) * spacing
    ni = math.ceil(span_y / cell_m)
    nj = math.ceil(span_x / cell_m)
    grid_i, grid_j = np.meshgrid(np.arange(ni), np.arange(nj), indexing="ij")
    ii, jj = grid_i.ravel(), grid_j.ravel()
    ids = (ii, jj)
    x = origin[0] + (jj + 0.15 + 0.7 * hash01(key + "/x", *ids)) * cell_m
    y = origin[1] + (ii + 0.15 + 0.7 * hash01(key + "/y", *ids)) * cell_m
    inside = (x <= origin[0] + span_x) & (y <= origin[1] + span_y)
    c = np.clip(np.rint((x - origin[0]) / spacing).astype(np.int64), 0, cols - 1)
    r = np.clip(np.rint((y - origin[1]) / spacing).astype(np.int64), 0, rows - 1)
    v = w[r, c]
    cover = np.clip((v - WEIGHT_MIN) / (1.0 - WEIGHT_MIN), 0.0, 1.0)
    keep = inside & (v >= WEIGHT_MIN) & (hash01(key + "/k", *ids) < cover)
    if blocked is not None:
        bc = np.clip(np.floor((x - origin[0]) / spacing).astype(np.int64), 0, blocked.shape[1] - 1)
        br = np.clip(np.floor((y - origin[1]) / spacing).astype(np.int64), 0, blocked.shape[0] - 1)
        keep &= ~blocked[br, bc]
    radius, height, tone, angle = _shape(key, ids)
    return CanopyPoints(x, y, radius, height, tone, angle).select(keep)


def tree_points(x: F64, y: F64, *, key: str = "trees") -> CanopyPoints:
    """One crown per given tree position (in the given order, which must be stable)."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    ids = (np.arange(x.size),)
    radius, height, tone, angle = _shape(key, ids)
    return CanopyPoints(x, y, radius, height, tone, angle)


def points_in_box(points: CanopyPoints, x0: float, y0: float, x1: float, y1: float) -> CanopyPoints:
    """Crowns whose centre lies in [x0, x1) x [y0, y1) (one tile)."""
    keep = (points.x >= x0) & (points.x < x1) & (points.y >= y0) & (points.y < y1)
    return points.select(keep)


def _shade(base: F64, values: list[float], factor: float) -> Rgba:
    """``np.clip(np.rint(base * factor), 0, 255)`` as ints, with alpha 255. ``values`` is
    ``base.tolist()``: the same products on Python floats, and ``round`` rounds half to
    even as ``np.rint`` does; numpy itself for a product that is not finite."""
    f = float(factor)
    out = []
    for c in values:
        v = c * f
        if not math.isfinite(v):
            r, g, b = (int(w) for w in np.clip(np.rint(base * factor), 0, 255))
            return (r, g, b, 255)
        k = round(v)
        out.append(0 if k < 0 else 255 if k > 255 else k)
    return (out[0], out[1], out[2], 255)


def canopy_mesh(
    points: CanopyPoints,
    ground: GroundFn,
    origin: tuple[float, float, float],
    color: tuple[int, int, int],
    shape: str = "cone",
    crown_colors: NDArray[np.floating] | None = None,
    shades: tuple[float, float, float] = SHADE,
    lumpy_shades: tuple[float, float] = (LUMPY_RINGS[0][2], LUMPY_RINGS[1][2]),
) -> TriMesh | None:
    """Closed crowns standing on ``ground(x, y)``, in the frame of ``origin``, coloured
    ``color`` times the shade and the crown's tone. None when there are no points.

    ``shape``: "cone" is a pentagonal double pyramid (7 vertices, 10 triangles);
    "round" a broadleaf blob, two pentagonal rings between a low and a high point
    (12 vertices, 20 triangles), whose outline reads as rounded from a distance;
    "lumpy" a tree top: two rings of ``LUMPY_SIDES`` vertices each a little in or out
    and up or down (a hash per crown and vertex), the top off centre (14 vertices, 24
    triangles), so the outline is irregular as a tree's is and no two crowns are alike.

    ``crown_colors`` (k, 3): each crown's own base colour instead of ``color``.
    ``shades``: the bottom, waist and top colour factors; ``lumpy_shades``: the lumpy
    crown's lower and upper ring factors (softer ones for crowns seen close by)."""
    if shape not in ("cone", "round", "lumpy"):
        raise ValueError(f"crown shape {shape!r} must be 'cone', 'round' or 'lumpy'")
    n = len(points)
    if n == 0:
        return None
    g = np.asarray(ground(points.x, points.y), dtype=np.float64)
    positions: list[Vec3] = []
    colors: list[Rgba] = []
    triangles: list[tuple[int, int, int]] = []
    base = np.asarray(color, dtype=np.float64)
    base_of: list[Any] = [base, base.tolist()]

    def rgba(factor: float) -> Rgba:
        if base_of[0] is not base:
            base_of[:] = [base, base.tolist()]
        return _shade(base, base_of[1], factor)

    jit = (
        hash01(
            "crown/lumpy",
            np.round(points.x * 10).astype(np.int64)[:, None],
            np.round(points.y * 10).astype(np.int64)[:, None] * 64
            + np.arange(2 * LUMPY_SIDES + 2)[None, :],
        )
        if shape == "lumpy"
        else None
    )

    for k in range(n):
        if crown_colors is not None:
            base = np.asarray(crown_colors[k], dtype=np.float64)
        cx = float(points.x[k]) - origin[0]
        cy = float(points.y[k]) - origin[1]
        z0 = float(g[k]) - origin[2]
        h = float(points.height[k])
        rad = float(points.radius[k])
        tone = float(points.tone[k])
        start = len(positions)
        positions.append((cx, cy, z0 + BOTTOM_SHARE * h))
        colors.append(rgba(shades[0] * tone))
        positions.append((cx, cy, z0 + h))
        colors.append(rgba(shades[2] * tone))
        bottom, top = start, start + 1
        if shape == "cone":
            for s in range(SIDES):
                a = float(points.angle[k]) + 2.0 * math.pi * s / SIDES
                positions.append(
                    (cx + rad * math.cos(a), cy + rad * math.sin(a), z0 + WAIST_SHARE * h)
                )
                colors.append(rgba(shades[1] * tone))
            for s in range(SIDES):
                p = start + 2 + s
                q = start + 2 + (s + 1) % SIDES
                triangles.append((p, q, top))
                triangles.append((q, p, bottom))
            continue
        if jit is not None:
            j = jit[k]
            # Top off centre by up to a fifth of the radius.
            tx = cx + 0.2 * rad * (2 * j[0] - 1)
            ty = cy + 0.2 * rad * (2 * j[1] - 1)
            positions[start + 1] = (tx, ty, z0 + h * (0.94 + 0.06 * j[0]))
            for ring, (share, scale, _) in enumerate(LUMPY_RINGS):
                shade = lumpy_shades[ring]
                for s in range(LUMPY_SIDES):
                    q = 2 + ring * LUMPY_SIDES + s
                    a = float(points.angle[k]) + 2.0 * math.pi * (s + 0.5 * ring) / LUMPY_SIDES
                    r_k = scale * rad * (1.0 + LUMPY_RADIUS * (2 * j[q] - 1))
                    z_k = z0 + h * (share + LUMPY_HEIGHT * (2 * j[(q + 5) % len(j)] - 1))
                    positions.append((cx + r_k * math.cos(a), cy + r_k * math.sin(a), z_k))
                    colors.append(
                        rgba(shade * tone * (1.0 + LUMPY_TONE * (2 * j[(q + 3) % len(j)] - 1)))
                    )
            low, high = start + 2, start + 2 + LUMPY_SIDES
            for s in range(LUMPY_SIDES):
                s1 = (s + 1) % LUMPY_SIDES
                triangles.append((low + s1, low + s, bottom))
                triangles.append((high + s, high + s1, top))
                triangles.append((low + s, low + s1, high + s))
                triangles.append((low + s1, high + s1, high + s))
            continue
        # Round: a lower and an upper ring, the upper one turned half a step.
        for ring, (share, scale, shade) in enumerate(ROUND_RINGS):
            for s in range(SIDES):
                a = float(points.angle[k]) + 2.0 * math.pi * (s + 0.5 * ring) / SIDES
                positions.append(
                    (cx + scale * rad * math.cos(a), cy + scale * rad * math.sin(a), z0 + share * h)
                )
                colors.append(rgba(shade * tone))
        low, high = start + 2, start + 2 + SIDES
        for s in range(SIDES):
            s1 = (s + 1) % SIDES
            triangles.append((low + s1, low + s, bottom))
            triangles.append((high + s, high + s1, top))
            triangles.append((low + s, low + s1, high + s))
            triangles.append((low + s1, high + s1, high + s))
    return TriMesh(positions=positions, triangles=triangles, colors=colors)


def mottle(
    colours: NDArray[np.uint8],
    weight: NDArray[np.floating],
    *,
    key: str,
    strength: float = 0.3,
) -> NDArray[np.uint8]:
    """Colours (H x W x 3) scaled per sample by 1 +- ``strength`` times the weight
    (H x W), from a hash of the sample's row and column: a speckled canopy."""
    rows, cols = weight.shape
    r, c = np.meshgrid(np.arange(rows), np.arange(cols), indexing="ij")
    factor = 1.0 + strength * np.asarray(weight, dtype=np.float64) * (2.0 * hash01(key, r, c) - 1.0)
    out: NDArray[np.uint8] = np.clip(colours * factor[..., None], 0, 255).astype(np.uint8)
    return out


def densest_count(
    x: F64, y: F64, radius_m: float, cell_m: float = 25.0
) -> tuple[int, float, float]:
    """Most points within about ``radius_m`` of any bin centre, and that centre
    (points binned to ``cell_m``, a disc of bins summed). For checking renderer lists."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    if x.size == 0:
        return 0, 0.0, 0.0
    x0, y0 = float(x.min()), float(y.min())
    c = np.floor((x - x0) / cell_m).astype(np.int64)
    r = np.floor((y - y0) / cell_m).astype(np.int64)
    k = math.ceil(radius_m / cell_m)
    grid = np.zeros((int(r.max()) + 1 + 2 * k, int(c.max()) + 1 + 2 * k), dtype=np.int64)
    np.add.at(grid, (r + k, c + k), 1)
    total = np.zeros_like(grid)
    for dr in range(-k, k + 1):
        for dc in range(-k, k + 1):
            if math.hypot(dr, dc) * cell_m > radius_m:
                continue
            total += np.roll(np.roll(grid, dr, axis=0), dc, axis=1)
    flat = int(np.argmax(total))
    rr, cc = divmod(flat, total.shape[1])
    return (
        int(total[rr, cc]),
        x0 + (cc - k + 0.5) * cell_m,
        y0 + (rr - k + 0.5) * cell_m,
    )
