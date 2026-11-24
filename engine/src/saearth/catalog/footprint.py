"""Footprint of a model seen from above, in model space.

Every number here is derived from the model's own render geometry (the DFF), in the
model's own frame (+X east, +Y north, +Z up before placement). Inputs: all vertex
positions and triangles of the model's atomics with frame transforms applied
(``model_geometry`` in build.py chooses the atomics).

How each number is computed:

``hull``
    Convex hull of the vertices projected onto the XY plane (Z dropped), by Andrew's
    monotone chain over the unique points rounded to 1 mm, collinear points removed,
    counter-clockwise, starting at the point with the lowest X (then lowest Y).
``hull_area``
    Shoelace area of that hull, m^2.
``outline``
    The hull simplified for storage: the vertex whose removal loses the least area is
    removed repeatedly while that loss is under 0.5 % of ``hull_area`` or while more
    than 24 vertices remain. Removing a vertex of a convex polygon keeps it convex and
    inside the hull, so ``outline`` is a slightly smaller convex polygon. Rounded to
    1 cm.
``rect`` (oriented bounding rectangle)
    The minimum-area rectangle enclosing the hull (rotating calipers: one side lies
    on a hull edge; every edge direction is tried, the smallest area wins, ties go to
    the smallest angle). ``width`` is its longer side, ``depth`` the shorter, ``angle``
    the direction of the long side in degrees counter-clockwise from +X, in [0, 180)
    (in [0, 90) for a square). ``cx``, ``cy`` is its centre in model space: a model
    is seldom centred on its origin, so placing it on a target footprint needs this.
``area`` (true projected area)
    Area of the union of all projected triangles (the model's shadow at noon), by
    rasterising them on a 64 x 64 grid of cells laid over ``rect`` (each cell is
    width/64 by depth/64). A cell counts when its centre lies inside or on the edge of
    at least one triangle with non-zero projected area. ``area`` = covered cells /
    4096 x width x depth. Vertical walls project to lines and add nothing on their
    own; a closed building is covered by its roof. Accuracy: about half a cell along
    the outline.
``fill_hull`` = area / hull_area, ``fill_rect`` = area / (width x depth)
    Both in 0..1. A plain box gives 1 and 1; an L made of three equal squares gives
    0.857 and 0.75; a fence or a lamp post seen from above gives values near 0.
``mask``
    The same grid reduced to 8 x 8 blocks of 8 x 8 cells; a block is set when at
    least half of its cells are covered. Row-major from the rectangle's
    (-width/2, -depth/2) corner along the width axis, as a 16-digit hex string (bit
    63 first). Scale-free: it compares shapes of any size.
``z_min``, ``z_max``
    Lowest and highest vertex Z.
``ground_z`` (ground-contact height) and ``ground_from``
    The Z at which the model meets the ground. Candidates are the triangles that face
    up and are near horizontal (unit normal Z above 0.9) with their centroid within
    1 m of ``z_min``, and within a quarter of the model's height of it: floors,
    pavements, the bottom of a lot (so the roof of a low box or the seat of a bench is
    not taken for its floor). ``ground_z`` is the
    area-weighted median of their centroid Z (``ground_from`` = "floor"). When there
    are none (a model whose lowest geometry is wall bottoms, a pole, a tree trunk),
    ``ground_z`` = ``z_min`` (``ground_from`` = "z_min"). A foundation skirt sunk below
    the stock terrain cannot be told from the geometry alone; how deep the stock map
    sinks each model would need ray casts against the terrain's collision at every
    placement, which the catalogue does not do.
``structure``
    Many stock building models carry their own lot: pavement, yard and car-park
    planes around the building. The lot measures above describe that whole plot. The
    structure measures (the same hull, rectangle, area, fills and mask) use only the
    triangles whose centroid lies more than 2 m above ``ground_z``, so they describe
    what stands on the lot. None when no triangle is that high.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

GRID = 64
MASK = 8
OUTLINE_MAX_VERTICES = 24
OUTLINE_AREA_LOSS = 0.005
MIN_EXTENT = 0.01  # metres; below this a rectangle side counts as degenerate


@dataclass(frozen=True, slots=True)
class Rect:
    cx: float
    cy: float
    width: float
    depth: float
    angle: float  # degrees, long side direction, [0, 180)

    @property
    def area(self) -> float:
        return self.width * self.depth


@dataclass(frozen=True, slots=True)
class Outline:
    """The plan-view measures of one set of triangles."""

    hull: list[tuple[float, float]]
    hull_area: float
    outline: list[tuple[float, float]]
    rect: Rect
    area: float
    fill_hull: float
    fill_rect: float
    mask: str


@dataclass(frozen=True, slots=True)
class Footprint:
    lot: Outline
    structure: Outline | None
    z_min: float
    z_max: float
    ground_z: float
    ground_from: str  # "floor" or "z_min"


def _cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def convex_hull(points: NDArray[np.float64]) -> list[tuple[float, float]]:
    """Counter-clockwise convex hull of (n, 2) points; see the module docstring."""
    if len(points) == 0:
        return []
    pts = np.unique(np.round(np.asarray(points, dtype=np.float64), 3), axis=0)
    if len(pts) > 64:
        pts = _discard_interior(pts)
    ordered = sorted((float(x), float(y)) for x, y in pts)
    if len(ordered) <= 2:
        return ordered
    lower: list[tuple[float, float]] = []
    for p in ordered:
        while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(ordered):
        while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _discard_interior(pts: NDArray[np.float64]) -> NDArray[np.float64]:
    """Drop points strictly inside the polygon of the eight extreme points (in X, Y,
    X+Y and X-Y): they cannot be on the hull. Only a speed-up."""
    x, y = pts[:, 0], pts[:, 1]
    keys = [x, x + y, y, y - x, -x, -x - y, -y, x - y]
    idx: list[int] = []
    for key in keys:
        i = int(np.argmax(key))
        if not idx or idx[-1] != i:
            idx.append(i)
    if len(idx) > 1 and idx[0] == idx[-1]:
        idx.pop()
    poly = pts[idx]
    if len(poly) < 3:
        return pts
    inside = np.ones(len(pts), dtype=bool)
    for k in range(len(poly)):
        a = poly[k]
        b = poly[(k + 1) % len(poly)]
        cross = (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0])
        inside &= cross > 1e-9
    return pts[~inside]


def polygon_area(poly: list[tuple[float, float]]) -> float:
    """Shoelace area, positive for counter-clockwise."""
    total = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        total += x0 * y1 - x1 * y0
    return total / 2.0


def simplify_hull(hull: list[tuple[float, float]], hull_area: float) -> list[tuple[float, float]]:
    poly = list(hull)
    while len(poly) > 3:
        losses = [
            abs(_cross(poly[i - 1], poly[i], poly[(i + 1) % len(poly)])) / 2.0
            for i in range(len(poly))
        ]
        best = min(range(len(poly)), key=lambda i: (losses[i], i))
        if len(poly) <= OUTLINE_MAX_VERTICES and losses[best] >= OUTLINE_AREA_LOSS * hull_area:
            break
        del poly[best]
    return [(round(x, 2), round(y, 2)) for x, y in poly]


def min_area_rect(hull: list[tuple[float, float]]) -> Rect:
    """Minimum-area enclosing rectangle of a convex polygon; see the module docstring."""
    if not hull:
        return Rect(0.0, 0.0, 0.0, 0.0, 0.0)
    pts = np.array(hull, dtype=np.float64)
    if len(pts) == 1:
        return Rect(float(pts[0, 0]), float(pts[0, 1]), 0.0, 0.0, 0.0)
    edges = np.roll(pts, -1, axis=0) - pts
    angles = np.mod(np.arctan2(edges[:, 1], edges[:, 0]), math.pi / 2.0)
    # Unique directions, rounded so near-identical edges do not compete on noise.
    candidates = sorted({round(float(a), 9) for a in angles})
    best: tuple[float, float, Rect] | None = None
    for theta in candidates:
        c, s = math.cos(theta), math.sin(theta)
        u = pts[:, 0] * c + pts[:, 1] * s
        v = -pts[:, 0] * s + pts[:, 1] * c
        du = float(u.max() - u.min())
        dv = float(v.max() - v.min())
        area = du * dv
        mu = float(u.max() + u.min()) / 2.0
        mv = float(v.max() + v.min()) / 2.0
        cx = mu * c - mv * s
        cy = mu * s + mv * c
        if du >= dv:
            width, depth, angle = du, dv, math.degrees(theta)
        else:
            width, depth, angle = dv, du, math.degrees(theta) + 90.0
        angle = math.fmod(angle, 180.0)
        if abs(width - depth) < 1e-6:
            angle = math.fmod(angle, 90.0)
        rect = Rect(cx, cy, width, depth, angle)
        key = (round(area, 9), angle)
        if best is None or key < (best[0], best[1]):
            best = (key[0], key[1], rect)
    assert best is not None
    return best[2]


def rect_axes(rect: Rect) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    a = math.radians(rect.angle)
    return np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])


def rasterise(
    xy: NDArray[np.float64], triangles: NDArray[np.int32], rect: Rect
) -> NDArray[np.bool_]:
    """GRID x GRID coverage of the projected triangles over ``rect`` (row = depth axis)."""
    covered = np.zeros((GRID, GRID), dtype=bool)
    if rect.width < MIN_EXTENT or rect.depth < MIN_EXTENT or len(triangles) == 0:
        return covered
    ax_w, ax_d = rect_axes(rect)
    rel = xy - np.array([rect.cx, rect.cy])
    u = (rel @ ax_w / rect.width + 0.5) * GRID
    v = (rel @ ax_d / rect.depth + 0.5) * GRID
    a = np.stack([u[triangles[:, 0]], v[triangles[:, 0]]], axis=1)
    b = np.stack([u[triangles[:, 1]], v[triangles[:, 1]]], axis=1)
    c = np.stack([u[triangles[:, 2]], v[triangles[:, 2]]], axis=1)
    area2 = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    keep = np.abs(area2) > 1e-9
    a, b, c, area2 = a[keep], b[keep], c[keep], area2[keep]
    flip = area2 < 0
    b2 = np.where(flip[:, None], c, b)
    c = np.where(flip[:, None], b, c)
    b = b2
    lo = np.minimum(np.minimum(a, b), c)
    hi = np.maximum(np.maximum(a, b), c)
    i0 = np.clip(np.ceil(lo[:, 0] - 0.5), 0, GRID).astype(np.int64)
    i1 = np.clip(np.floor(hi[:, 0] - 0.5), -1, GRID - 1).astype(np.int64)
    j0 = np.clip(np.ceil(lo[:, 1] - 0.5), 0, GRID).astype(np.int64)
    j1 = np.clip(np.floor(hi[:, 1] - 0.5), -1, GRID - 1).astype(np.int64)
    nw = np.maximum(i1 - i0 + 1, 0)
    nh = np.maximum(j1 - j0 + 1, 0)
    counts = nw * nh
    eps = 1e-7
    start = 0
    total_tris = len(counts)
    budget = 1 << 21
    while start < total_tris:
        stop = start
        acc = 0
        while stop < total_tris and (acc == 0 or acc + counts[stop] <= budget):
            acc += int(counts[stop])
            stop += 1
        sel = slice(start, stop)
        cnt = counts[sel]
        if acc:
            tri = np.repeat(np.arange(start, stop), cnt)
            first = np.repeat(np.cumsum(cnt) - cnt, cnt)
            k = np.arange(acc) - first
            w = nw[tri]
            ci = i0[tri] + k % w
            cj = j0[tri] + k // w
            px = ci + 0.5
            py = cj + 0.5
            inside = np.ones(acc, dtype=bool)
            for p, q in ((a, b), (b, c), (c, a)):
                pp, qq = p[tri], q[tri]
                e = (qq[:, 0] - pp[:, 0]) * (py - pp[:, 1]) - (qq[:, 1] - pp[:, 1]) * (
                    px - pp[:, 0]
                )
                inside &= e >= -eps
            covered[cj[inside], ci[inside]] = True
        start = stop
    return covered


def mask_hex(covered: NDArray[np.bool_]) -> str:
    block = GRID // MASK
    frac = covered.reshape(MASK, block, MASK, block).mean(axis=(1, 3))
    return mask_hex_from_bits(frac >= 0.5)


def mask_hex_from_bits(bits: NDArray[np.bool_]) -> str:
    """Inverse of ``mask_bits``: an 8 x 8 boolean array as the 16-digit hex string."""
    value = 0
    for bit in np.asarray(bits, dtype=bool).ravel().tolist():
        value = (value << 1) | int(bit)
    return f"{value:016x}"


def mask_bits(mask: str) -> NDArray[np.bool_]:
    value = int(mask, 16)
    bits = [(value >> (MASK * MASK - 1 - i)) & 1 for i in range(MASK * MASK)]
    return np.array(bits, dtype=bool).reshape(MASK, MASK)


GROUND_NORMAL_Z = 0.9
GROUND_BAND = 1.0
GROUND_BAND_SHARE = 0.25
STRUCTURE_ABOVE = 2.0


def measure_outline(xy: NDArray[np.float64], triangles: NDArray[np.int32]) -> Outline:
    """Hull, rectangle, area, fills and mask of the projected triangles (the hull is
    taken over the vertices the triangles use)."""
    used = xy[np.unique(triangles.ravel())] if len(triangles) else xy
    hull = convex_hull(used)
    hull_area = abs(polygon_area(hull)) if len(hull) >= 3 else 0.0
    rect = min_area_rect(hull)
    covered = rasterise(xy, triangles, rect)
    fill_rect = float(covered.mean())
    area = fill_rect * rect.area
    return Outline(
        hull=hull,
        hull_area=hull_area,
        outline=simplify_hull(hull, hull_area) if len(hull) >= 3 else hull,
        rect=rect,
        area=area,
        fill_hull=min(1.0, area / hull_area) if hull_area > 0 else 0.0,
        fill_rect=fill_rect,
        mask=mask_hex(covered),
    )


def ground_height(
    positions: NDArray[np.float64], triangles: NDArray[np.int32]
) -> tuple[float, str]:
    """(ground_z, ground_from); see the module docstring."""
    z_min = float(positions[:, 2].min())
    band = min(GROUND_BAND, GROUND_BAND_SHARE * (float(positions[:, 2].max()) - z_min))
    if len(triangles) == 0:
        return z_min, "z_min"
    a = positions[triangles[:, 0]]
    b = positions[triangles[:, 1]]
    c = positions[triangles[:, 2]]
    normal = np.cross(b - a, c - a)
    length = np.linalg.norm(normal, axis=1)
    ok = length > 1e-9
    nz = np.zeros(len(triangles))
    nz[ok] = normal[ok, 2] / length[ok]
    centroid_z = (a[:, 2] + b[:, 2] + c[:, 2]) / 3.0
    pick = ok & (nz > GROUND_NORMAL_Z) & (centroid_z <= z_min + band)
    if not pick.any():
        return z_min, "z_min"
    zs = centroid_z[pick]
    weights = length[pick] / 2.0
    order = np.argsort(zs, kind="stable")
    zs, weights = zs[order], weights[order]
    cumulative = np.cumsum(weights)
    k = int(np.searchsorted(cumulative, cumulative[-1] / 2.0))
    return float(zs[min(k, len(zs) - 1)]), "floor"


def compute_footprint(positions: NDArray[np.float64], triangles: NDArray[np.int32]) -> Footprint:
    """All footprint numbers for one model; see the module docstring."""
    positions = np.asarray(positions, dtype=np.float64)
    if len(positions) == 0:
        empty = Outline([], 0.0, [], Rect(0.0, 0.0, 0.0, 0.0, 0.0), 0.0, 0.0, 0.0, "0" * 16)
        return Footprint(empty, None, 0.0, 0.0, 0.0, "z_min")
    xy = positions[:, :2]
    ground_z, ground_from = ground_height(positions, triangles)
    lot = measure_outline(xy, triangles)
    structure = None
    if len(triangles):
        centroid_z = positions[triangles, 2].mean(axis=1)
        high = triangles[centroid_z > ground_z + STRUCTURE_ABOVE]
        if len(high):
            structure = measure_outline(xy, high)
    z = positions[:, 2]
    return Footprint(
        lot=lot,
        structure=structure,
        z_min=float(z.min()),
        z_max=float(z.max()),
        ground_z=ground_z,
        ground_from=ground_from,
    )
