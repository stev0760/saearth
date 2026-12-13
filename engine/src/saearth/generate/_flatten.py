"""Fewer triangles where a drawn surface is flat (docs/spikes/27-performance-and-distance.md).

Surfaces laid on the terrain (road verges, car parks) are cut at every edge of the 12.5 m
terrain grid so they follow it; on flat ground most of those cuts change nothing. This
removes a vertex wherever the triangles around it lie in one plane (within
``FLAT_TOL_M``), share one material, carry UVs that are a plane mapping of position and
colours close to their neighbours', and fills the hole again in plan: a vertex stays
only at a bend of the surface, a corner of its outline or a change of material.

Drawn meshes only: collision is never simplified here, so walking and driving are the
same. Deterministic: vertices are visited in index order, an independent set per pass.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from saearth.writers.mesh import group_rows

FLAT_TOL_M = 0.01
COLOUR_TOL = 6
PASSES = 12

F64 = NDArray[np.float64]
I64 = NDArray[np.int64]


def _ring(v: int, corners: list[list[int]]) -> tuple[list[int], bool] | None:
    """The vertices around ``v`` in order, from the corners of its triangles (all wound
    alike), and whether they close into a loop (``v`` inside the surface) or form one
    open fan (``v`` on its outline, the fan running from one outline neighbour to the
    other). None for anything else (a vertex where separate pieces touch)."""
    nxt: dict[int, int] = {}
    for a, b, c in corners:
        if a == v:
            p, q = b, c
        elif b == v:
            p, q = c, a
        else:
            p, q = a, b
        if p in nxt:
            return None
        nxt[p] = q
    targets = set(nxt.values())
    starts = [k for k in nxt if k not in targets]
    if len(starts) > 1:
        return None
    closed = not starts
    start = min(nxt) if closed else starts[0]
    loop = [start]
    while True:
        got = nxt.get(loop[-1])
        if got is None:
            break
        if got == start:
            break
        if len(loop) > len(nxt) + 1:
            return None
        loop.append(got)
    want = len(nxt) if closed else len(nxt) + 1
    return (loop, closed) if len(loop) == want else None


def _area2(a: F64, b: F64, c: F64) -> float:
    return float((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))


def _ear_clip(loop: list[int], xy: F64) -> list[tuple[int, int, int]] | None:
    """Counter-clockwise triangles filling the simple polygon ``loop`` in plan."""
    work = list(loop)
    out: list[tuple[int, int, int]] = []
    guard = 0
    while len(work) > 3:
        guard += 1
        if guard > 4 * len(loop):
            return None
        n = len(work)
        for k in range(n):
            a, b, c = work[k - 1], work[k], work[(k + 1) % n]
            if _area2(xy[a], xy[b], xy[c]) <= 1e-9:
                continue
            inside = False
            for o in work:
                if o in (a, b, c):
                    continue
                p = xy[o]
                if (
                    _area2(xy[a], xy[b], p) >= 0
                    and _area2(xy[b], xy[c], p) >= 0
                    and _area2(xy[c], xy[a], p) >= 0
                ):
                    inside = True
                    break
            if inside:
                continue
            out.append((a, b, c))
            work.pop(k)
            break
        else:
            return None
    if _area2(xy[work[0]], xy[work[1]], xy[work[2]]) <= 1e-9:
        return None
    out.append((work[0], work[1], work[2]))
    return out


def flatten(
    positions: F64,
    triangles: I64,
    face_materials: I64,
    uvs: F64 | None,
    colors: NDArray[np.uint8] | None,
    candidate_faces: NDArray[np.bool_],
) -> tuple[I64, I64, int]:
    """(triangles, face materials, vertices removed) with flat interior vertices of the
    ``candidate_faces`` removed. Positions, UVs and colours are kept as they are (the
    removed vertices are simply no longer used); faces not in ``candidate_faces`` are
    never changed, nor is any vertex they use."""
    tri = np.asarray(triangles, dtype=np.int64).copy()
    mats = np.asarray(face_materials, dtype=np.int64).copy()
    alive = np.ones(len(tri), dtype=bool)
    cand = np.asarray(candidate_faces, dtype=bool).copy()
    xy = positions[:, :2]
    # A vertex whose position another vertex shares (a seam to a piece with other UVs,
    # such as a road beside its verge) stays: removing it would leave a T-junction.
    keys = np.rint(positions / 1.0e-4).astype(np.int64)
    _, inverse = group_rows(keys)
    shared = np.bincount(inverse)[inverse] > 1
    removed = 0
    dirty: NDArray[np.bool_] | None = None
    for _ in range(PASSES):
        # Vertices that may go, decided for all at once: every face around them a
        # candidate of one material, their faces' normals all alike, their position not
        # shared; after the first pass only those next to a change are looked at again.
        n = len(positions)
        live = np.flatnonzero(alive)
        t3 = tri[live]
        flat_v = t3.reshape(-1)
        flat_f = np.repeat(live, 3)
        bad = np.zeros(n, dtype=bool)
        bad[flat_v[~np.repeat(cand[live], 3)]] = True
        order = np.argsort(flat_v, kind="stable")
        sv = flat_v[order]
        sf = flat_f[order]
        starts = np.searchsorted(sv, np.arange(n))
        ends = np.searchsorted(sv, np.arange(n), side="right")
        # Lowest and highest material around each vertex (over its corners, sorted by
        # vertex: one run per vertex that has any).
        m_lo = np.full(n, np.iinfo(np.int64).max)
        m_hi = np.full(n, np.iinfo(np.int64).min)
        has = ends > starts
        if has.any():
            sm = mats[sf]
            m_lo[has] = np.minimum.reduceat(sm, starts[has])
            m_hi[has] = np.maximum.reduceat(sm, starts[has])
        p0, p1, p2 = positions[t3[:, 0]], positions[t3[:, 1]], positions[t3[:, 2]]
        nrm = np.cross(p1 - p0, p2 - p0)
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
        # Sums per vertex in corner order, as np.add.at adds them (bincount adds its
        # weights in input order too).
        rep = np.repeat(nrm, 3, axis=0)
        acc = np.empty((n, 3))
        for j in range(3):
            acc[:, j] = np.bincount(flat_v, weights=rep[:, j], minlength=n)
        cnt = np.bincount(flat_v, minlength=n).astype(np.float64)
        mean_len = np.linalg.norm(acc, axis=1) / np.maximum(cnt, 1.0)
        ok = (cnt >= 2) & ~bad & ~shared & (m_lo == m_hi) & (mean_len > 1.0 - 1.0e-5)
        if dirty is not None:
            ok &= dirty
        locked: set[int] = set()
        new_tris: list[tuple[int, int, int]] = []
        new_mats: list[int] = []
        changed = 0
        deferred: list[int] = []
        for v in np.flatnonzero(ok).tolist():
            if v in locked:
                deferred.append(v)
                continue
            faces = sf[starts[v] : ends[v]].tolist()
            m0 = mats[faces[0]]
            ring = _ring(v, tri[faces].tolist())
            if ring is None:
                continue
            loop, closed = ring
            if any(u in locked for u in loop):
                deferred.append(v)
                continue
            if not closed:
                # On the outline: only where the outline runs straight through v.
                a_, b_ = positions[loop[0]], positions[loop[-1]]
                ab = b_ - a_
                t = float(np.dot(positions[v] - a_, ab) / max(float(np.dot(ab, ab)), 1e-12))
                off = positions[v] - (a_ + t * ab)
                if not 0.0 < t < 1.0 or float(np.linalg.norm(off)) > FLAT_TOL_M:
                    continue
                if len(loop) < 3:
                    continue
            pts = positions[loop]
            # Flat: the vertex and its ring on one plane.
            a = np.column_stack([pts[:, 0], pts[:, 1], np.ones(len(pts))])
            coef, *_ = np.linalg.lstsq(a, pts[:, 2], rcond=None)
            fit = a @ coef
            here = coef[0] * positions[v, 0] + coef[1] * positions[v, 1] + coef[2]
            if (
                np.abs(fit - pts[:, 2]).max() > FLAT_TOL_M
                or abs(here - positions[v, 2]) > FLAT_TOL_M
            ):
                continue
            if uvs is not None:
                # The UVs a plane mapping of plan position (they then stay exact).
                cu, *_ = np.linalg.lstsq(a, uvs[loop], rcond=None)
                if np.abs(a @ cu - uvs[loop]).max() > 1e-4:
                    continue
                pu = np.array([positions[v, 0], positions[v, 1], 1.0]) @ cu
                if np.abs(pu - uvs[v]).max() > 1e-4:
                    continue
            if colors is not None:
                ring_c = colors[loop].astype(np.int64)
                if np.abs(colors[v].astype(np.int64) - ring_c.mean(axis=0)).max() > COLOUR_TOL:
                    continue
            fill = _ear_clip(loop, xy)
            if fill is None:
                continue
            for f in faces:
                alive[f] = False
            new_tris += fill
            new_mats += [int(m0)] * len(fill)
            locked.add(v)
            locked.update(loop)
            changed += 1
        if not changed:
            break
        removed += changed
        dirty = np.zeros(len(positions), dtype=bool)
        dirty[list(locked)] = True
        dirty[deferred] = True
        keep = np.flatnonzero(alive)
        tri = np.concatenate([tri[keep], np.asarray(new_tris, dtype=np.int64).reshape(-1, 3)])
        mats = np.concatenate([mats[keep], np.asarray(new_mats, dtype=np.int64)])
        cand = np.concatenate([cand[keep], np.ones(len(new_tris), dtype=bool)])
        alive = np.ones(len(tri), dtype=bool)
    return tri, mats, removed
