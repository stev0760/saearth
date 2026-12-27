"""Road surface laid on the graded terrain. Public entry points:
``saearth.generate.roads.settle_ground_under_roads`` and
``saearth.generate.roads.build_road_meshes(..., drape=True)``.

Two rules for the surface height (``build_road_meshes(section=...)``):

- ``"level"`` (the default since docs/spikes/19-hillside-roads.md): the surface is the
  smoothed road profile ``P`` plus ``lift``, level across every cross-section, whatever
  the ground does. ``settle`` (with ``rise`` 0, ``LEVEL_RISE_M``) first sinks the
  ground under the road to at most ``P``. Where the ground beside an edge lies lower,
  the edge gets a verge: a slope of 1 in ``VERGE_RUN`` from the edge down and outward
  until it meets the ground (``verge_feet``), drawn and collided as ground. Where it
  would run into another road or need more than ``VERGE_MAX_M``, the rest is a
  vertical retaining face at the verge's foot. The 12.5 m grid cannot hold two road
  beds a few cells apart; under ``"follow"`` each road then took the tilt of the cells
  it shares, and the surface twisted and stepped on hillside curves (the owner's
  reports 5, 6 and 26).
  Two exceptions follow the ground as under ``"follow"`` (``follow_weight``): a road
  over a level crossing, and the aisles inside a graded car park
  (``GradeResult.flush``), which are part of the car park's surface and get no verge.
- ``"follow"`` (docs/spikes/10-drivable-roads.md): the surface follows the terrain,
  as described below.

The terrain mesh is the height grid with every cell split along its south-west to
north-east diagonal (``_roadgrade.sample_triangles``). Each road surface triangle
(ribbons and junction fills from ``_roadmesh.surface_pieces``) is clipped at the grid
lines and the cell diagonals, so every resulting polygon lies inside one terrain
triangle, and each vertex is set to

    z = max(T, P - hold * r) + lift

where ``T`` is the terrain mesh height there, ``P`` the smoothed road profile (the
height the road was graded to, level across), ``r`` a weight that is 0 at a bridge
abutment and rises to 1 over ``ABUTMENT_RAMP_M`` and ``hold`` is ``DRAPE_HOLD_M``.
Where the graded ground is within ``hold`` of the profile (almost everywhere) the road
lies exactly ``lift`` above the terrain: no wall, no gap, and no terrain sunk under it.
Where the ground falls further below the profile (a road edge hanging over a lower
road beside it, ground left ungraded at a bridge) the road is held at ``P - hold``
and that stretch of outer edge gets a skirt down into the ground: a retaining face.

Before meshing, ``settle`` caps the ground under every road triangle at
``P + rise * r`` (``DRAPE_RISE_M``) by sinking it exactly where it is higher
(``_roadsink``, lowering only the corners above the road), so the road never climbs
more than ``rise`` above its profile and meets the bridge decks (``r = 0``) at the deck
height. Decks keep their straight profile and are not draped; the ground under them is
sunk at least ``lift`` below their top as before.

Polygons are clipped with the same canonical cut rule as the tile clipper (the cut
point of an edge is interpolated between its endpoints in sorted order), so two road
triangles sharing an edge produce bit-identical vertices on it, and the 250 m tile
lines are grid lines, so nothing crosses a tile.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.generate._roadgrade import EdgeProfile, GradeResult, GridSpec, sample_triangles
from saearth.model.roadgraph import RoadGraph

F64 = NDArray[np.float64]

DRAPE_LIFT_M = 0.05
"""Draped road surface above the terrain mesh. Own choice, checked in game against
z-fighting with the coplanar ground (docs/spikes/10-drivable-roads.md)."""
DRAPE_HOLD_M = 1.0
"""Own choice: the road follows the ground down to at most this far below its smoothed
profile; lower ground is bridged by a held surface and a retaining face. Chosen from a
sweep (0.3, 0.6, 1.0 m) on Lock Haven: smaller values leave more edge steps, which is
what gets cars stuck; see docs/spikes/10-drivable-roads.md."""
DRAPE_RISE_M = 1.0
"""Own choice, same sweep: ground more than this above the profile under a road is
sunk; below it the road rides over the ground."""
ABUTMENT_RAMP_M = 25.0
"""Own choice: over this distance from a bridge abutment the road is eased from the
deck height (exactly on the profile) to the draped surface."""
RETAIN_MIN_GAP_M = 0.1
"""An outer road edge more than this above the ground gets a skirt (retaining face)."""
LEVEL_RISE_M = 0.0
"""``"level"`` sections: the ground under a road is sunk to at most its profile."""
VERGE_RUN = 2.0
"""Own choice: the verge falls 1 m for every ``VERGE_RUN`` m outward (1 in 2, 27
degrees; road embankments are built at 1 in 1.5 to 1 in 3, and a car drives down 1 in
2 without trouble)."""
VERGE_MAX_M = 8.0
"""Own choice: the widest verge (4 m of fill at 1 in 2); a deeper drop keeps the rest
as a vertical retaining face at the verge's foot."""
VERGE_STEP_M = 0.5
"""Steps of the search for where the verge meets the ground."""
VERGE_MIN_GAP_M = 0.03
"""An edge less than this above the ground gets no verge (the ``lift`` lip remains)."""
VERGE_BURY_M = 0.3
"""The verge runs this much further out past where it meets the ground, so its foot
lies just under the terrain mesh and no seam shows."""
VERGE_CLEAR_M = 0.5
"""A verge stops this short of another road surface."""
BANK_MAX_DROP_M = 4.0
"""Own choice: where a verge runs into another, lower road before it meets the ground
(two roads side by side at different heights, as where they leave a junction at an
acute angle on different grades), it becomes a steeper bank straight down to that
road's surface, up to this drop; more is a stacked hillside and keeps a vertical
retaining face."""
CROSSING_RAMP_M = 15.0
"""Level sections: at a level crossing the road follows the graded rail bed (the rails
cross the road on their own grade, so a level cross-section leaves one rail standing
proud); the following eases back to level over this distance."""


def crossing_weight(x: F64, y: F64, crossings: F64, ramp_m: float = CROSSING_RAMP_M) -> F64:
    """1 inside a level crossing's radius, falling to 0 at ``ramp_m`` beyond it.
    ``crossings`` (k, 3): x, y, radius (``GradeResult.crossings``)."""
    out: F64 = 1.0 - ramp_weight(x, y, crossings, ramp_m)
    return out


def follow_weight(grade: GradeResult, owner: str, x: F64, y: F64) -> F64 | None:
    """Level sections: how far the surface piece ``owner`` (an edge ID or ``node:<id>``)
    follows the ground instead of its level profile at the points: 1 inside a level
    crossing (``crossing_weight``) and where the road lies flush in a graded car park
    (``FlushRoads``), 0 where it stays level. None when it is 0 everywhere."""
    w: F64 | None = None
    if grade.crossings:
        w = crossing_weight(x, y, np.array(grade.crossings))
    if grade.flush is not None:
        f = grade.flush.weight(owner, x, y)
        if f is not None:
            w = f if w is None else np.maximum(w, f)
    if w is None or not (w > 0).any():
        return None
    return w


# Vertex: x, y, zp (profile height plus lift), u, v, r (abutment weight).
_V = tuple[float, float, float, float, float, float]


@dataclass(frozen=True)
class DrapeStats:
    clipped_from: int
    """Road surface triangles before clipping (decks excluded)."""
    triangles: int
    """Draped triangles after clipping."""
    held_vertices: int
    """Vertices held above the ground (ground lower than ``P - hold``)."""
    vertices: int


def abutment_points(graph: RoadGraph, profiles: Mapping[str, EdgeProfile]) -> F64:
    """(k, 3) points where the road must lie exactly on its profile: x, y and a radius
    inside which the abutment weight is 0. These are the nodes where a bridge deck
    meets a graded road (radius: the widest road there) and the points where a graded
    road passes under a deck without meeting it (radius: the deck's half width plus
    2 m, measured along the lower road at the crossing angle), so the headroom solved
    in grading (``gradesep``) is the headroom drawn."""
    from saearth.generate.crossings import find_crossings

    kinds: dict[str, set[str]] = {}
    width: dict[str, float] = {}
    for e in graph.edges:
        prof = profiles.get(e.id)
        if prof is None or not e.for_vehicles:
            continue
        for n in (e.start, e.end):
            kinds.setdefault(n, set()).add(prof.kind)
            width[n] = max(width.get(n, 0.0), e.width_m)
    nodes = sorted(n for n, k in kinds.items() if "bridge" in k and "graded" in k)
    rows = [(graph.node(n).x, graph.node(n).y, width[n]) for n in nodes]
    decks = sorted(eid for eid, p in profiles.items() if p.kind == "bridge")
    if decks:
        by_id = {e.id: e for e in graph.edges}
        for c in find_crossings(graph, edges=decks):
            if not c.b_is_edge:
                continue
            pa, pb = profiles.get(c.a), profiles.get(c.b)
            if pa is None or pb is None or {pa.kind, pb.kind} != {"bridge", "graded"}:
                continue
            deck = by_id[c.a] if pa.kind == "bridge" else by_id[c.b]
            s = max(math.sin(math.radians(c.angle_deg)), 0.25)
            rows.append((c.x, c.y, (deck.width_m / 2.0 + 2.0) / s))
    if not rows:
        return np.zeros((0, 3))
    return np.array(rows, dtype=np.float64)


def ramp_weight(x: F64, y: F64, abutments: F64, ramp_m: float = ABUTMENT_RAMP_M) -> F64:
    """0 at an abutment (within its radius), rising linearly to 1 at ``ramp_m``
    beyond the radius of the nearest one. ``abutments`` as from ``abutment_points``."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    out = np.ones(x.shape)
    if abutments.shape[0] == 0 or x.size == 0:
        return out
    flat_x, flat_y = x.ravel(), y.ravel()
    best = np.full(flat_x.size, np.inf)
    ks: range | list[int] = range(abutments.shape[0])
    if np.isfinite(flat_x).all() and np.isfinite(flat_y).all():
        # Only the abutments whose reach meets the points' box (grown by a metre) can
        # have a point near them; the others changed nothing. Same order, same test.
        ax_, ay_, rad_ = abutments[:, 0], abutments[:, 1], abutments[:, 2]
        reach_ = ramp_m + rad_ + 1.0
        meet = (
            (ax_ + reach_ > float(flat_x.min()))
            & (ax_ - reach_ < float(flat_x.max()))
            & (ay_ + reach_ > float(flat_y.min()))
            & (ay_ - reach_ < float(flat_y.max()))
        )
        # A NaN in an abutment row fails every comparison: no point was near it either.
        ks = np.flatnonzero(meet).tolist()
        if len(ks) * flat_x.size > _RAMP_GRID_WORK:
            _ramp_by_cells(flat_x, flat_y, abutments, ks, ramp_m, best)
            ks = []
    for k in ks:
        ax, ay, radius = abutments[k]
        reach = ramp_m + radius
        near = (np.abs(flat_x - ax) < reach) & (np.abs(flat_y - ay) < reach)
        if near.any():
            d = np.maximum(np.hypot(flat_x[near] - ax, flat_y[near] - ay) - radius, 0.0)
            best[near] = np.minimum(best[near], d)
    res: F64 = np.clip(best / ramp_m, 0.0, 1.0).reshape(x.shape)
    return res


_RAMP_GRID_WORK = 4_000_000
"""Abutments times points above which ``ramp_weight`` finds each abutment's points from
a grid of cells rather than by testing every point."""
_RAMP_CELL_M = 32.0


def _ramp_by_cells(x: F64, y: F64, abutments: F64, ks: list[int], ramp_m: float, best: F64) -> None:
    """``ramp_weight``'s loop over the abutments ``ks`` for finite points: each
    abutment tests only the points in the grid cells its reach overlaps (a point outside
    them is a reach or more away in x or y and fails the test), with the same test and
    the same distance; ``best`` takes each point's least as before (a minimum, so the
    order the points come in does not matter)."""
    cx = np.floor(x / _RAMP_CELL_M).astype(np.int64)
    cy = np.floor(y / _RAMP_CELL_M).astype(np.int64)
    x0, y0 = int(cx.min()), int(cy.min())
    x1, y1 = int(cx.max()), int(cy.max())
    width = x1 - x0 + 1
    key = (cy - y0) * width + (cx - x0)
    order = np.argsort(key, kind="stable")
    skey = key[order]
    for k in ks:
        ax, ay, radius = abutments[k]
        reach = ramp_m + radius
        if not (math.isfinite(ax) and math.isfinite(ay) and math.isfinite(reach)):
            # No cells to bound it by: every point, as the loop it replaces.
            near_all = (np.abs(x - ax) < reach) & (np.abs(y - ay) < reach)
            if near_all.any():
                d = np.maximum(np.hypot(x[near_all] - ax, y[near_all] - ay) - radius, 0.0)
                best[near_all] = np.minimum(best[near_all], d)
            continue
        # The cells of the reach grown by a metre: a point the test passes lies in one
        # of them whatever the rounding of the bounds.
        grown = reach + 1.0
        c_lo = max(math.floor((ax - grown) / _RAMP_CELL_M), x0)
        c_hi = min(math.floor((ax + grown) / _RAMP_CELL_M), x1)
        r_lo = max(math.floor((ay - grown) / _RAMP_CELL_M), y0)
        r_hi = min(math.floor((ay + grown) / _RAMP_CELL_M), y1)
        if c_lo > c_hi or r_lo > r_hi:
            continue
        rows = np.arange(r_lo - y0, r_hi - y0 + 1, dtype=np.int64) * width
        lo = np.searchsorted(skey, rows + (c_lo - x0), side="left")
        hi = np.searchsorted(skey, rows + (c_hi - x0), side="right")
        cand = np.concatenate([order[a:b] for a, b in zip(lo.tolist(), hi.tolist(), strict=True)])
        if cand.size == 0:
            continue
        px, py = x[cand], y[cand]
        near = (np.abs(px - ax) < reach) & (np.abs(py - ay) < reach)
        idx = cand[near]
        if idx.size:
            d = np.maximum(np.hypot(px[near] - ax, py[near] - ay) - radius, 0.0)
            best[idx] = np.minimum(best[idx], d)


def draped_height(
    heights: NDArray[np.floating],
    spec: GridSpec,
    x: F64,
    y: F64,
    profile_z: F64,
    r: F64,
    *,
    hold: float = DRAPE_HOLD_M,
) -> F64:
    """The draped road height without lift, ``max(T, P - hold * r)``, at points."""
    t = sample_triangles(heights, spec, x, y)
    out: F64 = np.maximum(t, np.asarray(profile_z) - hold * np.asarray(r))
    return out


def centre_heights(
    grade: GradeResult,
    edge_ids: list[str],
    abutments: F64,
    *,
    hold: float = DRAPE_HOLD_M,
    ramp_m: float = ABUTMENT_RAMP_M,
    level: bool = False,
) -> dict[str, F64]:
    """Draped height (no lift) at every profile sample of each edge; bridge profiles
    keep their own heights. This is what path nodes should use. With ``level`` (level
    sections) the surface is the profile itself."""
    h = np.asarray(grade.heights, dtype=np.float64)
    spec = GridSpec(grade.spacing, grade.origin[0], grade.origin[1], h.shape[0], h.shape[1])
    out: dict[str, F64] = {}
    for eid in edge_ids:
        prof = grade.profiles[eid]
        if prof.kind != "graded":
            out[eid] = prof.z.copy()
            continue
        if level:
            z = prof.z.copy()
            w = follow_weight(grade, eid, prof.xy[:, 0], prof.xy[:, 1])
            if w is not None:
                r = ramp_weight(prof.xy[:, 0], prof.xy[:, 1], abutments, ramp_m)
                follow = draped_height(h, spec, prof.xy[:, 0], prof.xy[:, 1], z, r, hold=hold)
                z = z + w * (follow - z)
            out[eid] = z
            continue
        r = ramp_weight(prof.xy[:, 0], prof.xy[:, 1], abutments, ramp_m)
        out[eid] = draped_height(h, spec, prof.xy[:, 0], prof.xy[:, 1], prof.z, r, hold=hold)
    return out


# --------------------------------------------------------------------------------------
# Clipping at grid lines and cell diagonals
# --------------------------------------------------------------------------------------


def _f(v: _V, fam: int) -> float:
    return v[0] if fam == 0 else v[1] if fam == 1 else v[0] - v[1]


def _cut(a: _V, b: _V, fam: int, value: float) -> _V:
    p, q = (a, b) if a <= b else (b, a)
    fp, fq = _f(p, fam), _f(q, fam)
    t = (value - fp) / (fq - fp)
    out = [p[k] + t * (q[k] - p[k]) for k in range(6)]
    if fam < 2:
        out[fam] = value
    return (out[0], out[1], out[2], out[3], out[4], out[5])


def _clip(poly: list[_V], fam: int, value: float, keep_above: bool) -> list[_V]:
    out: list[_V] = []
    n = len(poly)
    for i in range(n):
        cur, nxt = poly[i], poly[(i + 1) % n]
        fc, fn = _f(cur, fam), _f(nxt, fam)
        cin = fc >= value if keep_above else fc <= value
        nin = fn >= value if keep_above else fn <= value
        if cin:
            out.append(cur)
        if cin != nin:
            out.append(_cut(cur, nxt, fam, value))
    return out


def _area2(poly: list[_V]) -> float:
    total = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i][0], poly[i][1]
        x1, y1 = poly[(i + 1) % n][0], poly[(i + 1) % n][1]
        total += x0 * y1 - x1 * y0
    return total


def clip_to_terrain(spec: GridSpec, tri: list[_V]) -> list[list[_V]]:
    """The parts of one triangle inside each terrain triangle it overlaps."""
    s = spec.spacing
    xs = [v[0] for v in tri]
    c0 = max(math.floor((min(xs) - spec.x0) / s), 0)
    c1 = min(math.floor((max(xs) - spec.x0) / s), spec.cols - 2)
    out: list[list[_V]] = []
    for col in range(c0, c1 + 1):
        xa = spec.x0 + col * s
        xb = spec.x0 + (col + 1) * s
        strip = _clip(_clip(tri, 0, xa, True), 0, xb, False)
        if len(strip) < 3:
            continue
        sy = [v[1] for v in strip]
        r0 = max(math.floor((min(sy) - spec.y0) / s), 0)
        r1 = min(math.floor((max(sy) - spec.y0) / s), spec.rows - 2)
        for row in range(r0, r1 + 1):
            ya = spec.y0 + row * s
            yb = spec.y0 + (row + 1) * s
            cell = _clip(_clip(strip, 1, ya, True), 1, yb, False)
            if len(cell) < 3:
                continue
            diag = xa - ya
            for keep_above in (True, False):
                part = _clip(cell, 2, diag, keep_above)
                if len(part) >= 3 and _area2(part) > 1e-9:
                    out.append(part)
    return out


def _single_terrain_triangle(spec: GridSpec, tris: F64) -> NDArray[np.bool_]:
    """Road triangles (n, 3, 2+) that lie inside one terrain triangle already."""
    s = spec.spacing
    fx = (tris[:, :, 0] - spec.x0) / s
    fy = (tris[:, :, 1] - spec.y0) / s
    c = np.floor(fx)
    r = np.floor(fy)
    same_cell = (c.min(1) == c.max(1)) & (r.min(1) == r.max(1))
    inside = (c.min(1) >= 0) & (c.max(1) <= spec.cols - 2)
    inside &= (r.min(1) >= 0) & (r.max(1) <= spec.rows - 2)
    u = fx - c
    v = fy - r
    d = u - v
    one_side = (d.min(1) >= 0) | (d.max(1) <= 0)
    res: NDArray[np.bool_] = same_cell & inside & one_side
    return res


@dataclass
class DrapedPiece:
    positions: F64
    uvs: F64
    triangles: NDArray[np.int64]
    gap: F64
    """Per vertex: road surface minus lift minus terrain (0 where draped)."""
    profile: F64 | None = None
    """Per vertex: the profile height (no lift) the piece was built at."""


def drape_piece(
    spec: GridSpec,
    heights: NDArray[np.floating],
    positions: F64,
    uvs: F64,
    triangles: NDArray[np.int64],
    abutments: F64,
    *,
    lift: float,
    hold: float = DRAPE_HOLD_M,
    ramp_m: float = ABUTMENT_RAMP_M,
) -> DrapedPiece | None:
    """Clip one surface piece (positions at profile height plus ``lift``) at the
    terrain triangles and drape it."""
    if triangles.size == 0:
        return None
    r_v = ramp_weight(positions[:, 0], positions[:, 1], abutments, ramp_m)
    attrs = np.column_stack([positions, uvs, r_v])
    tri_attr = attrs[triangles]
    simple = _single_terrain_triangle(spec, tri_attr)
    polys: list[list[_V]] = []
    for t in tri_attr[simple]:
        polys.append([(a[0], a[1], a[2], a[3], a[4], a[5]) for a in t.tolist()])
    for t in tri_attr[~simple]:
        verts: list[_V] = [(a[0], a[1], a[2], a[3], a[4], a[5]) for a in t.tolist()]
        polys.extend(clip_to_terrain(spec, verts))
    if not polys:
        return None
    index: dict[_V, int] = {}
    verts_out: list[_V] = []
    tris_out: list[tuple[int, int, int]] = []
    for poly in polys:
        ids = []
        for v in poly:
            k = index.get(v)
            if k is None:
                k = len(verts_out)
                index[v] = k
                verts_out.append(v)
            ids.append(k)
        for j in range(1, len(ids) - 1):
            tri = (ids[0], ids[j], ids[j + 1])
            if len(set(tri)) == 3:
                tris_out.append(tri)
    arr = np.array(verts_out, dtype=np.float64)
    tris = np.array(tris_out, dtype=np.int64).reshape(-1, 3)
    if tris.shape[0] == 0:
        return None
    ground = sample_triangles(heights, spec, arr[:, 0], arr[:, 1])
    profile = arr[:, 2] - lift
    z = np.maximum(ground, profile - hold * arr[:, 5])
    pos = np.column_stack([arr[:, 0], arr[:, 1], z + lift])
    # Clipping keeps only positive-area pieces, but a fan over a polygon with nearly
    # collinear vertices can still give slivers; drop the ones that face down.
    p = pos[tris]
    area = (p[:, 1, 0] - p[:, 0, 0]) * (p[:, 2, 1] - p[:, 0, 1]) - (p[:, 1, 1] - p[:, 0, 1]) * (
        p[:, 2, 0] - p[:, 0, 0]
    )
    tris = tris[area > 1e-12]
    if tris.shape[0] == 0:
        return None
    return DrapedPiece(pos, arr[:, 3:5].copy(), tris, z - ground, profile)


def settle(
    heights: NDArray[np.floating],
    spec: GridSpec,
    road_tris: F64,
    road_r: F64,
    deck_tris: F64,
    *,
    lift: float,
    rise: float = DRAPE_RISE_M,
) -> F64:
    """The grid sunk so that under every road triangle (``road_tris`` (n, 3, 3) at
    profile height plus ``lift``, ``road_r`` (n, 3) their abutment weights) the ground is
    at most ``P + rise * r`` and under every deck triangle at most ``P``."""
    from saearth.generate._roadsink import sink

    h = np.asarray(heights, dtype=np.float64)
    target = road_tris.copy()
    target[:, :, 2] = road_tris[:, :, 2] + rise * road_r
    tris = np.concatenate([target, deck_tris]) if deck_tris.size else target
    return sink(h, spec, tris, lift, spread="above")


def verge_feet(
    heights: NDArray[np.floating],
    spec: GridSpec,
    points: F64,
    normals: F64,
    other: Callable[[F64, F64], F64],
    *,
    lift: float,
    run: float = VERGE_RUN,
    max_m: float = VERGE_MAX_M,
    step: float = VERGE_STEP_M,
    min_gap: float = VERGE_MIN_GAP_M,
    bury: float = VERGE_BURY_M,
    clear: float = VERGE_CLEAR_M,
    bank_drop: float = BANK_MAX_DROP_M,
) -> tuple[F64, NDArray[np.bool_]]:
    """Where the verge below each outer edge point ends.

    ``points`` (n, 3) are road edge vertices (surface height, ``lift`` above the
    profile) and ``normals`` (n, 2) unit outward directions. The verge falls from the
    edge at 1 in ``run`` along the normal. Returns the feet (n, 3) and whether each foot
    met the ground (``False``: held above it, a retaining face goes below the foot). A
    point less than ``min_gap`` above the ground keeps its foot on itself (no verge).
    ``other(x, y)`` is the surface height of other roads (NaN where there is none). The
    search stops where it reaches one: if that road lies below the slope by at most
    ``bank_drop`` the verge ends there as a steeper bank down to its surface (counted
    as met), else ``clear`` short of it, held. It also stops at ``max_m``. A foot that
    met the ground lies ``bury`` further out, on the slope continued under the
    terrain."""
    n = points.shape[0]
    feet = points.copy()
    landed = np.ones(n, dtype=bool)
    if n == 0:
        return feet, landed
    top = points[:, 2] - lift
    gap0 = top - sample_triangles(heights, spec, points[:, 0], points[:, 1])
    todo = np.flatnonzero(gap0 > min_gap)
    if todo.size == 0:
        return feet, landed
    steps = max(1, math.ceil(max_m / step))
    d = np.arange(1, steps + 1, dtype=np.float64) * step
    px = points[todo, 0][:, None] + normals[todo, 0][:, None] * d[None, :]
    py = points[todo, 1][:, None] + normals[todo, 1][:, None] * d[None, :]
    ramp = top[todo][:, None] - d[None, :] / run
    ground = sample_triangles(heights, spec, px.ravel(), py.ravel()).reshape(px.shape)
    z_other = np.asarray(other(px.ravel(), py.ravel()), dtype=np.float64).reshape(px.shape)
    hit = np.isfinite(z_other)
    below = ramp <= ground
    k_land = np.where(below.any(axis=1), np.argmax(below, axis=1), steps)
    k_block = np.where(hit.any(axis=1), np.argmax(hit, axis=1), steps)
    lands = k_land < k_block
    rows = np.arange(todo.size)
    # Where the slope meets the ground: interpolate between steps k - 1 and k.
    kl = np.minimum(k_land, steps - 1)
    over_k = ramp[rows, kl] - ground[rows, kl]
    km = np.maximum(kl - 1, 0)
    over_p = np.where(kl > 0, ramp[rows, km] - ground[rows, km], gap0[todo])
    span = over_p - over_k
    frac = np.clip(over_p / np.where(span > 1e-9, span, 1.0), 0.0, 1.0)
    d_land = np.minimum((kl + frac) * step, max_m) + bury
    # Held: the last point clear of the block, or the full reach.
    d_hold = np.where(k_block < steps, np.maximum(k_block * step - clear, 0.0), steps * step)
    dist = np.where(lands, d_land, d_hold)
    foot_z = points[todo, 2] - dist / run
    # A lower road beside: a bank down to its surface, ending at its edge.
    kb = np.minimum(k_block, steps - 1)
    blocked = ~lands & (k_block < steps)
    d_bank = np.maximum(k_block * step, 0.5 * step)
    ramp_bank = top[todo] - d_bank / run
    z_road = np.where(blocked, z_other[rows, kb], np.nan)
    bank = blocked & (ramp_bank - z_road <= bank_drop) & (z_road - ramp_bank <= 0.5)
    dist = np.where(bank, d_bank, dist)
    foot_z = np.where(bank, np.where(z_road < ramp_bank, z_road + lift, ramp_bank + lift), foot_z)
    feet[todo, 0] = points[todo, 0] + normals[todo, 0] * dist
    feet[todo, 1] = points[todo, 1] + normals[todo, 1] * dist
    feet[todo, 2] = foot_z
    landed[todo] = lands | bank
    return feet, landed
