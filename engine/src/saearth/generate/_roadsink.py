"""Keep the rendered terrain below the road surface.

The terrain mesh is the height grid with every cell split along its south-west to
north-east diagonal (``_roadgrade.sample_triangles``), so it is linear on each terrain
triangle. The road surface is linear on each road triangle. Where a road triangle R
overlaps a terrain triangle T, ``terrain - road`` is linear on the convex polygon
T n R, so it is at most ``-clearance`` everywhere on it exactly when it is at its
corners. Those corners are:

1. road triangle vertices,
2. grid vertices inside a road triangle,
3. points where a road triangle edge crosses a grid line (x or y) or a cell diagonal
   (the lines x - y = const through the grid vertices).

For each such point q with violation ``d = terrain(q) - road(q) + clearance > 0`` the
grid vertices that carry q (non-zero barycentric weight in its terrain triangle) are
lowered. With ``spread="all"`` every carrying vertex goes down by d. With
``spread="above"`` only the carrying vertices that stand above the target height at q
go down, all by the same amount ``d / sum(w_k)`` over those vertices. Where every
carrying vertex is above (ground a little high under a road) that is the same as
``"all"``; where only one corner is high (a lower road whose edge grazes a cell
shared with a road above it) only that corner moves, and the lower road's own bed is
never dug. Either way a vertex takes the largest lowering any constraint asks of it.
Lowering never raises the terrain anywhere, so one pass over the original grid meets
every constraint at once and the result is exact.
"""

from __future__ import annotations

from typing import Literal

import numpy as np
from numpy.typing import NDArray

from saearth.generate._roadgrade import GridSpec, sample_triangles

F64 = NDArray[np.float64]
I64 = NDArray[np.int64]


def _repeat_ranges(lo: I64, hi: I64) -> tuple[I64, I64]:
    """For each i, the integers lo[i]..hi[i] inclusive: (owner index, value)."""
    counts = np.maximum(hi - lo + 1, 0)
    owner = np.repeat(np.arange(lo.size, dtype=np.int64), counts)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]]).astype(np.int64)
    value = lo[owner] + (np.arange(int(counts.sum()), dtype=np.int64) - np.repeat(starts, counts))
    return owner, value


def line_hits(spec: GridSpec, p: F64, q: F64) -> tuple[I64, F64]:
    """Crossings of segments p[i] -> q[i] (xy) with every grid line and cell diagonal:
    (segment index, parameter t in [0, 1])."""
    owners: list[I64] = []
    ts: list[F64] = []
    s = spec.spacing
    families = (
        ((p[:, 0] - spec.x0) / s, (q[:, 0] - spec.x0) / s),
        ((p[:, 1] - spec.y0) / s, (q[:, 1] - spec.y0) / s),
        (
            ((p[:, 0] - spec.x0) - (p[:, 1] - spec.y0)) / s,
            ((q[:, 0] - spec.x0) - (q[:, 1] - spec.y0)) / s,
        ),
    )
    for fp, fq in families:
        lo = np.ceil(np.minimum(fp, fq)).astype(np.int64)
        hi = np.floor(np.maximum(fp, fq)).astype(np.int64)
        moving = fq != fp
        hi = np.where(moving, hi, lo - 1)
        owner, k = _repeat_ranges(lo, hi)
        t = (k - fp[owner]) / (fq[owner] - fp[owner])
        owners.append(owner)
        ts.append(np.clip(t, 0.0, 1.0))
    return np.concatenate(owners), np.concatenate(ts)


def triangle_weights(spec: GridSpec, x: F64, y: F64) -> tuple[I64, F64]:
    """Flat grid indices (n, 3) and barycentric weights (n, 3) of the terrain triangle
    holding each point, matching ``sample_triangles``."""
    fx = np.clip((x - spec.x0) / spec.spacing, 0.0, spec.cols - 1.0)
    fy = np.clip((y - spec.y0) / spec.spacing, 0.0, spec.rows - 1.0)
    c = np.minimum(np.floor(fx).astype(np.int64), spec.cols - 2)
    r = np.minimum(np.floor(fy).astype(np.int64), spec.rows - 2)
    u = fx - c
    v = fy - r
    a = r * spec.cols + c
    b = a + 1
    cc = a + spec.cols
    d = cc + 1
    lower = u >= v
    idx = np.where(lower[:, None], np.stack([a, b, d], 1), np.stack([a, d, cc], 1))
    w = np.where(lower[:, None], np.stack([1 - u, u - v, v], 1), np.stack([1 - v, u, v - u], 1))
    return idx.astype(np.int64), w


def _inside_grid(spec: GridSpec, x: F64, y: F64) -> NDArray[np.bool_]:
    x1 = spec.x0 + (spec.cols - 1) * spec.spacing
    y1 = spec.y0 + (spec.rows - 1) * spec.spacing
    eps = 1e-9
    return (x >= spec.x0 - eps) & (x <= x1 + eps) & (y >= spec.y0 - eps) & (y <= y1 + eps)


def constraint_points(spec: GridSpec, tris: F64) -> tuple[F64, F64, F64]:
    """Every corner of every (road triangle n terrain triangle) polygon: x, y, road z.
    ``tris`` is (n, 3, 3)."""
    xs: list[F64] = [tris[:, :, 0].ravel()]
    ys: list[F64] = [tris[:, :, 1].ravel()]
    zs: list[F64] = [tris[:, :, 2].ravel()]

    # 3. Edge crossings with grid lines and diagonals.
    p = np.concatenate([tris[:, 0], tris[:, 1], tris[:, 2]])
    q = np.concatenate([tris[:, 1], tris[:, 2], tris[:, 0]])
    owner, t = line_hits(spec, p[:, :2], q[:, :2])
    hit = p[owner] + t[:, None] * (q[owner] - p[owner])
    xs.append(hit[:, 0])
    ys.append(hit[:, 1])
    zs.append(hit[:, 2])

    # 2. Grid vertices inside road triangles.
    s = spec.spacing
    x = tris[:, :, 0]
    y = tris[:, :, 1]
    c0 = np.clip(np.ceil((x.min(1) - spec.x0) / s), 0, spec.cols).astype(np.int64)
    c1 = np.clip(np.floor((x.max(1) - spec.x0) / s), -1, spec.cols - 1).astype(np.int64)
    r0 = np.clip(np.ceil((y.min(1) - spec.y0) / s), 0, spec.rows).astype(np.int64)
    r1 = np.clip(np.floor((y.max(1) - spec.y0) / s), -1, spec.rows - 1).astype(np.int64)
    ncol = np.maximum(c1 - c0 + 1, 0)
    owner, k = _repeat_ranges(np.zeros_like(c0), ncol * np.maximum(r1 - r0 + 1, 0) - 1)
    width = np.maximum(ncol[owner], 1)
    gx = spec.x0 + (c0[owner] + k % width) * s
    gy = spec.y0 + (r0[owner] + k // width) * s
    a, b, c = tris[owner, 0], tris[owner, 1], tris[owner, 2]
    det = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    ok = np.abs(det) > 1e-12
    safe = np.where(ok, det, 1.0)
    l1 = ((gx - a[:, 0]) * (c[:, 1] - a[:, 1]) - (gy - a[:, 1]) * (c[:, 0] - a[:, 0])) / safe
    l2 = ((b[:, 0] - a[:, 0]) * (gy - a[:, 1]) - (b[:, 1] - a[:, 1]) * (gx - a[:, 0])) / safe
    l0 = 1.0 - l1 - l2
    tol = -1e-9
    inside = ok & (l0 >= tol) & (l1 >= tol) & (l2 >= tol)
    xs.append(gx[inside])
    ys.append(gy[inside])
    zs.append((l0 * a[:, 2] + l1 * b[:, 2] + l2 * c[:, 2])[inside])
    return np.concatenate(xs), np.concatenate(ys), np.concatenate(zs)


def sink(
    heights: F64,
    spec: GridSpec,
    tris: F64,
    clearance: float,
    *,
    spread: Literal["all", "above"] = "all",
) -> F64:
    """The grid lowered so the terrain mesh is at least ``clearance`` below every road
    triangle in ``tris`` (n, 3, 3). Grid heights only go down. ``spread`` picks how a
    violation is shared among the vertices carrying it (see the module docstring)."""
    flat = heights.ravel().astype(np.float64)
    if tris.shape[0] == 0:
        return flat.reshape(heights.shape)
    x, y, z = constraint_points(spec, tris)
    keep = _inside_grid(spec, x, y)
    x, y, z = x[keep], y[keep], z[keep]
    idx, w = triangle_weights(spec, x, y)
    terrain = np.einsum("ij,ij->i", w, flat[idx])
    # A float32 store can round a lowered height up by about 3e-5 m at 400 m; the 1 mm
    # extra keeps the guarantee after the caller's cast.
    violation = terrain - z + clearance + 1e-3
    need = violation > 0
    lower = np.zeros(flat.size)
    if spread == "all":
        for k in range(3):
            carries = need & (w[:, k] > 1e-12)
            np.maximum.at(lower, idx[carries, k], violation[carries])
        return (flat - lower).reshape(heights.shape)
    idx, w, z, violation = idx[need], w[need], z[need], violation[need]
    above = (flat[idx] > (z - clearance - 1e-3)[:, None]) & (w > 1e-12)
    wsum = np.where(above, w, 0.0).sum(axis=1)
    # The violation is the weighted sum of the vertices' heights over the target, so it
    # is positive only if some carrying vertex is above: wsum > 0 here.
    step = violation / np.where(wsum > 0, wsum, 1.0)
    for k in range(3):
        m = above[:, k]
        np.maximum.at(lower, idx[m, k], step[m])
    return (flat - lower).reshape(heights.shape)


def min_along(heights: F64, spec: GridSpec, p: F64, q: F64) -> F64:
    """Lowest terrain-mesh height along each segment p[i] -> q[i] (xy): the terrain is
    linear between grid-line and diagonal crossings, so ends plus crossings suffice."""
    lo = np.minimum(
        sample_triangles(heights, spec, p[:, 0], p[:, 1]),
        sample_triangles(heights, spec, q[:, 0], q[:, 1]),
    )
    owner, t = line_hits(spec, p, q)
    if owner.size:
        pts = p[owner] + t[:, None] * (q[owner] - p[owner])
        z = sample_triangles(heights, spec, pts[:, 0], pts[:, 1])
        np.minimum.at(lo, owner, z)
    return lo
