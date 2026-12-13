"""Plane geometry for the buildings stage: simplification, the oriented bounding
rectangle, triangulation of polygons with holes, and exact ground extremes.

Triangulation is ear clipping (no new dependency). Holes are first joined to the outer
ring by a bridge to a mutually visible vertex (D. Eberly, "Triangulation by Ear
Clipping", Geometric Tools, 2002, section 5: the hole's rightmost vertex joined along a
ray in +x), rightmost hole first. The result is checked: the triangle areas must add up
to the polygon's area, otherwise the triangulation is reported as failed (``None``) and
the caller decides; a partial roof is never returned.

Ground extremes are exact for the terrain mesh as the game draws it (each grid cell
split along its south-west to north-east diagonal, see
``saearth.generate._roadgrade.sample_triangles``): that surface is linear on each
triangle, so over a polygon its minimum and maximum lie at a polygon vertex, where a
polygon edge crosses a grid line or a cell diagonal, or at a grid node inside the
polygon. All three sets are sampled.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.model.buildings import points_in_rings, rings_touch, self_intersections, signed_area

F64 = NDArray[np.float64]
I64 = NDArray[np.int64]

_EPS = 1e-9


# --------------------------------------------------------------------------------------
# Simplification
# --------------------------------------------------------------------------------------


def _dp_chain(points: F64, tol: float) -> list[int]:
    """Douglas-Peucker on an open chain; indices of the kept points (ends included)."""
    keep = [0, len(points) - 1]
    stack = [(0, len(points) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        a, b = points[i], points[j]
        d = b - a
        seg = points[i + 1 : j] - a
        length = math.hypot(*d)
        if length < _EPS:
            dist = np.hypot(seg[:, 0], seg[:, 1])
        else:
            dist = np.abs(seg[:, 0] * d[1] - seg[:, 1] * d[0]) / length
        k = int(np.argmax(dist))
        if dist[k] > tol:
            m = i + 1 + k
            keep.append(m)
            stack += [(i, m), (m, j)]
    return sorted(set(keep))


def simplify_ring(ring: F64, tol: float) -> F64:
    """Douglas-Peucker on a closed ring (closing edge implied), split at point 0 and the
    point farthest from it. Orientation is kept; may return fewer than 3 points."""
    n = len(ring)
    if n <= 3 or tol <= 0:
        return ring
    far = int(np.argmax(np.hypot(*(ring - ring[0]).T)))
    if far == 0:
        return ring
    first = _dp_chain(ring[: far + 1], tol)
    second = _dp_chain(np.vstack([ring[far:], ring[:1]]), tol)
    idx = first + [far + k for k in second[1:-1]]
    out: F64 = ring[idx]
    return out


def simplify_rings(
    rings: Sequence[F64], tol: float, *, max_area_change: float = 0.05
) -> tuple[F64, ...] | None:
    """Simplify an outer ring and its holes together, or return None when the result is
    not valid (fewer than 3 points, self-intersecting, rings touching, a hole outside,
    or the solid area changes by more than ``max_area_change``)."""
    out = [simplify_ring(r, tol) for r in rings]
    if any(len(r) < 3 for r in out):
        return None
    if any(self_intersections(r) for r in out):
        return None
    for k, hole in enumerate(out[1:], start=1):
        if rings_touch(hole, out[0]) or any(rings_touch(hole, o) for o in out[1:k]):
            return None
        if not points_in_rings(hole[:, 0], hole[:, 1], out[:1]).all():
            return None
    before = abs(signed_area(rings[0])) - sum(abs(signed_area(h)) for h in rings[1:])
    after = abs(signed_area(out[0])) - sum(abs(signed_area(h)) for h in out[1:])
    if before <= 0 or abs(after - before) > max_area_change * before:
        return None
    return tuple(out)


# --------------------------------------------------------------------------------------
# Oriented bounding rectangle
# --------------------------------------------------------------------------------------


def convex_hull(points: F64) -> F64:
    """Andrew's monotone chain; counter-clockwise, no repeated point."""
    pts = sorted({(float(x), float(y)) for x, y in points})
    if len(pts) <= 2:
        return np.asarray(pts, dtype=np.float64).reshape(-1, 2)

    def cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return np.asarray(lower[:-1] + upper[:-1], dtype=np.float64)


def oriented_rectangle(points: F64) -> tuple[F64, F64, float, float]:
    """Minimum-area enclosing rectangle (rotating calipers over the hull edges).

    Returns (centre, unit axis along the long side, half length L, half width W) with
    ``L >= W``. Ties go to the first hull edge, so the result is deterministic.
    """
    hull = convex_hull(points)
    best: tuple[float, F64, F64, float, float] | None = None
    for i in range(len(hull)):
        d = hull[(i + 1) % len(hull)] - hull[i]
        length = math.hypot(*d)
        if length < _EPS:
            continue
        a = d / length
        b = np.array([-a[1], a[0]])
        s = hull @ a
        t = hull @ b
        area = float((s.max() - s.min()) * (t.max() - t.min()))
        if best is None or area < best[0] - 1e-9:
            centre = a * (s.max() + s.min()) / 2 + b * (t.max() + t.min()) / 2
            best = (area, centre, a, float(s.max() - s.min()) / 2, float(t.max() - t.min()) / 2)
    if best is None:
        c = points.mean(axis=0)
        return c, np.array([1.0, 0.0]), 0.0, 0.0
    _, centre, a, half_s, half_t = best
    if half_t > half_s:
        a = np.array([-a[1], a[0]])
        half_s, half_t = half_t, half_s
    # Canonical direction: the axis points into the half plane x > 0 (or +y).
    if a[0] < -_EPS or (abs(a[0]) <= _EPS and a[1] < 0):
        a = -a
    return centre, a, half_s, half_t


def rectangle_ring(centre: F64, axis: F64, half_l: float, half_w: float) -> F64:
    """The four corners, counter-clockwise, starting at (-L, -W) in the rectangle frame."""
    b = np.array([-axis[1], axis[0]])
    corners = [(-half_l, -half_w), (half_l, -half_w), (half_l, half_w), (-half_l, half_w)]
    out: F64 = np.array([centre + s * axis + t * b for s, t in corners], dtype=np.float64)
    return out


# --------------------------------------------------------------------------------------
# Triangulation
# --------------------------------------------------------------------------------------


def _cross(o: F64, a: F64, b: F64) -> float:
    return float((a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]))


def _bridge(pts: F64, poly: list[int], m: int) -> int | None:
    """Position in ``poly`` of a vertex visible from hole vertex ``m`` (Eberly)."""
    mx, my = pts[m]
    best_x = math.inf
    best_edge = -1
    best_pt: tuple[float, float] | None = None
    n = len(poly)
    for k in range(n):
        a, b = pts[poly[k]], pts[poly[(k + 1) % n]]
        if (a[1] > my) == (b[1] > my) and a[1] != my and b[1] != my:
            continue
        if a[1] == b[1]:
            cands = [p for p in (a, b) if p[1] == my and p[0] >= mx]
            for p in cands:
                if p[0] < best_x:
                    best_x, best_edge, best_pt = float(p[0]), k, (float(p[0]), float(p[1]))
            continue
        t = (my - a[1]) / (b[1] - a[1])
        if not -_EPS <= t <= 1 + _EPS:
            continue
        x = a[0] + t * (b[0] - a[0])
        if x >= mx - _EPS and x < best_x:
            best_x, best_edge, best_pt = float(x), k, (float(x), float(my))
    if best_pt is None:
        return None
    a_pos, b_pos = best_edge, (best_edge + 1) % n
    a, b = pts[poly[a_pos]], pts[poly[b_pos]]
    for pos, p in ((a_pos, a), (b_pos, b)):
        if abs(p[0] - best_pt[0]) < _EPS and abs(p[1] - best_pt[1]) < _EPS:
            return pos
    cand = a_pos if a[0] > b[0] else b_pos
    mpt = pts[m]
    ipt = np.array(best_pt)
    ppt = pts[poly[cand]]
    # Reflex vertices inside the triangle (M, I, P) block the view; take the one with
    # the smallest angle to the ray instead.
    tri_sign = _cross(mpt, ipt, ppt)
    best_angle = math.inf
    best_dist = math.inf
    chosen = cand
    for pos in range(n):
        v = poly[pos]
        if pos == cand:
            continue
        p = pts[v]
        prev, nxt = pts[poly[pos - 1]], pts[poly[(pos + 1) % n]]
        if _cross(prev, p, nxt) > 0:  # convex in a counter-clockwise polygon
            continue
        s1 = _cross(mpt, ipt, p) * tri_sign
        s2 = _cross(ipt, ppt, p) * tri_sign
        s3 = _cross(ppt, mpt, p) * tri_sign
        if s1 >= 0 and s2 >= 0 and s3 >= 0:
            d = p - mpt
            angle = abs(math.atan2(d[1], d[0]))
            dist = math.hypot(*d)
            if angle < best_angle - 1e-12 or (
                abs(angle - best_angle) <= 1e-12 and dist < best_dist
            ):
                best_angle, best_dist, chosen = angle, dist, pos
    return chosen


def _ear_clip(pts: F64, poly: list[int]) -> list[tuple[int, int, int]] | None:
    idx = list(poly)
    tris: list[tuple[int, int, int]] = []
    guard = 0
    while len(idx) > 3:
        n = len(idx)
        found = False
        for k in range(n):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % n]
            a, b, c = pts[i0], pts[i1], pts[i2]
            cr = _cross(a, b, c)
            if cr <= _EPS:
                continue
            others = [j for j in idx if j not in (i0, i1, i2)]
            if others:
                q = pts[others]
                same = (
                    (np.hypot(*(q - a).T) < 1e-7)
                    | (np.hypot(*(q - b).T) < 1e-7)
                    | (np.hypot(*(q - c).T) < 1e-7)
                )
                d1 = (b[0] - a[0]) * (q[:, 1] - a[1]) - (b[1] - a[1]) * (q[:, 0] - a[0])
                d2 = (c[0] - b[0]) * (q[:, 1] - b[1]) - (c[1] - b[1]) * (q[:, 0] - b[0])
                d3 = (a[0] - c[0]) * (q[:, 1] - c[1]) - (a[1] - c[1]) * (q[:, 0] - c[0])
                inside = (d1 >= -_EPS) & (d2 >= -_EPS) & (d3 >= -_EPS) & ~same
                if inside.any():
                    continue
            tris.append((i0, i1, i2))
            idx.pop(k)
            found = True
            break
        if not found:
            # Drop a degenerate (collinear or doubled-back) corner without a triangle.
            for k in range(n):
                a, b, c = pts[idx[k - 1]], pts[idx[k]], pts[idx[(k + 1) % n]]
                if abs(_cross(a, b, c)) <= 1e-7:
                    idx.pop(k)
                    found = True
                    break
        if not found:
            return None
        guard += 1
        if guard > 4 * len(poly) + 10:
            return None
    if len(idx) == 3 and _cross(pts[idx[0]], pts[idx[1]], pts[idx[2]]) > _EPS:
        tris.append((idx[0], idx[1], idx[2]))
    return tris


def triangulate(outer: F64, holes: Sequence[F64] = ()) -> tuple[F64, I64] | None:
    """Triangles over a counter-clockwise outer ring minus clockwise holes.

    Returns (points, triangles) with every triangle counter-clockwise, or None when
    the triangulation fails the area check.
    """
    rings = [outer, *holes]
    pts = np.vstack(rings).astype(np.float64)
    offsets = np.cumsum([0] + [len(r) for r in rings])
    poly = list(range(len(outer)))
    order = sorted(range(len(holes)), key=lambda h: (-float(holes[h][:, 0].max()), h))
    for h in order:
        base = int(offsets[h + 1])
        hole = holes[h]
        k = int(np.lexsort((hole[:, 1], -hole[:, 0]))[0])
        m = base + k
        pos = _bridge(pts, poly, m)
        if pos is None:
            return None
        ring = [base + (k + j) % len(hole) for j in range(len(hole))]
        poly = poly[: pos + 1] + ring + [m] + poly[pos:]
    tris = _ear_clip(pts, poly)
    if tris is None or not tris:
        return None
    t = np.asarray(tris, dtype=np.int64)
    a, b, c = pts[t[:, 0]], pts[t[:, 1]], pts[t[:, 2]]
    area = 0.5 * (
        (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    )
    want = abs(signed_area(outer)) - sum(abs(signed_area(hh)) for hh in holes)
    if (area < -1e-9).any() or abs(float(area.sum()) - want) > 1e-6 * max(want, 1.0) + 1e-6:
        return None
    return pts, t


# --------------------------------------------------------------------------------------
# Ground under a footprint
# --------------------------------------------------------------------------------------


def _edge_crossings_loop(p: F64, q: F64, fp: F64, fq: F64) -> F64 | None:
    """``_edge_crossings`` one edge at a time (the reference the tests compare with; it
    also takes the inputs that are not finite, and raises as before on them)."""
    out: list[F64] = []
    for e in range(len(p)):
        ts: list[F64] = []
        for g0, g1 in (
            (fp[e, 0], fq[e, 0]),
            (fp[e, 1], fq[e, 1]),
            (fp[e, 0] - fp[e, 1], fq[e, 0] - fq[e, 1]),
        ):
            if abs(g1 - g0) < 1e-12:
                continue
            lo, hi = min(g0, g1), max(g0, g1)
            ks = np.arange(math.ceil(lo), math.floor(hi) + 1, dtype=np.float64)
            if ks.size:
                ts.append((ks - g0) / (g1 - g0))
        if ts:
            t = np.concatenate(ts)
            t = t[(t > 0) & (t < 1)]
            out.append(p[e] + t[:, None] * (q[e] - p[e]))
    return np.vstack(out) if out else None


def _edge_crossings(p: F64, q: F64, fp: F64, fq: F64) -> F64 | None:
    """Where each edge ``p[e] -> q[e]`` (``fp``, ``fq``: in grid units) crosses a grid
    column, a grid row or a cell diagonal, strictly between its ends: per edge, the
    columns, then the rows, then the diagonals, each in increasing grid order (None:
    no edge crosses any). Every point is computed with the same operations as
    ``_edge_crossings_loop``, so the result is the same to the bit."""
    if not (np.isfinite(fp).all() and np.isfinite(fq).all()):
        return _edge_crossings_loop(p, q, fp, fq)
    n = len(p)
    edge_of: list[NDArray[np.int64]] = []
    t_of: list[F64] = []
    for g0, g1 in (
        (fp[:, 0], fq[:, 0]),
        (fp[:, 1], fq[:, 1]),
        (fp[:, 0] - fp[:, 1], fq[:, 0] - fq[:, 1]),
    ):
        d = g1 - g0
        first = np.ceil(np.minimum(g0, g1))
        count = (np.floor(np.maximum(g0, g1)) - first + 1.0).astype(np.int64)
        count[(np.abs(d) < 1e-12) | (count < 0)] = 0
        total = int(count.sum())
        if total == 0:
            continue
        edge = np.repeat(np.arange(n, dtype=np.int64), count)
        start = np.cumsum(count) - count
        ks = first[edge] + (np.arange(total, dtype=np.int64) - start[edge]).astype(np.float64)
        edge_of.append(edge)
        t_of.append((ks - g0[edge]) / d[edge])
    if not edge_of:
        return None
    edge = np.concatenate(edge_of)
    order = np.argsort(edge, kind="stable")
    edge = edge[order]
    t = np.concatenate(t_of)[order]
    keep = (t > 0) & (t < 1)
    edge, t = edge[keep], t[keep]
    pe = p[edge]
    out: F64 = pe + t[:, None] * (q[edge] - pe)
    return out


def ground_samples(rings: Sequence[F64], spec: GridSpec) -> F64:
    """Points where the terrain mesh can reach its extremes over the solid bounded by
    ``rings``: vertices, crossings of every edge with grid lines and cell diagonals,
    and grid nodes inside. ``(k, 2)`` in local metres."""
    out: list[F64] = []
    for ring in rings:
        p = ring
        q = np.roll(ring, -1, axis=0)
        out.append(p)
        fp = np.column_stack(
            [(p[:, 0] - spec.x0) / spec.spacing, (p[:, 1] - spec.y0) / spec.spacing]
        )
        fq = np.column_stack(
            [(q[:, 0] - spec.x0) / spec.spacing, (q[:, 1] - spec.y0) / spec.spacing]
        )
        crossing = _edge_crossings(p, q, fp, fq)
        if crossing is not None:
            out.append(crossing)
    outer = rings[0]
    c0 = math.ceil((outer[:, 0].min() - spec.x0) / spec.spacing)
    c1 = math.floor((outer[:, 0].max() - spec.x0) / spec.spacing)
    r0 = math.ceil((outer[:, 1].min() - spec.y0) / spec.spacing)
    r1 = math.floor((outer[:, 1].max() - spec.y0) / spec.spacing)
    if c1 >= c0 and r1 >= r0:
        gx, gy = np.meshgrid(
            spec.x0 + np.arange(c0, c1 + 1) * spec.spacing,
            spec.y0 + np.arange(r0, r1 + 1) * spec.spacing,
        )
        gx, gy = gx.ravel(), gy.ravel()
        inside = points_in_rings(gx, gy, rings)
        out.append(np.column_stack([gx[inside], gy[inside]]))
    return np.vstack(out)


def ground_extremes(
    rings: Sequence[F64], heights: NDArray[np.floating], spec: GridSpec
) -> tuple[float, float]:
    """(lowest, highest) terrain-mesh height over the solid bounded by ``rings``."""
    pts = ground_samples(rings, spec)
    z = sample_triangles(heights, spec, pts[:, 0], pts[:, 1])
    return float(z.min()), float(z.max())
