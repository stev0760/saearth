"""Railway beds in the world: the ground graded to the beds, the drawn bed (ballast,
rails and sleepers), keep-out strips for the other stages, and the road side of level
crossings (road profile pins and the approach points where cars wait for a train).

Inputs are the ``BedLine``s and ``LevelCrossing``s of ``saearth.generate.rail.plan_rail``
(ballast-top centre lines with widths). Everything here writes world-model layers
(height grids, meshes in local metres, plain values); no SA file is written (rule 6).
Why each rule is here is in ``docs/research/trains.md`` section 10 and
``docs/spikes/17-railway.md``.

- **Ground.** Rails win over terrain: every grid node within half the bed width plus
  ``COVER_CELLS`` cells of a bed's centre line is set to the bed height at its nearest
  point (the bed's own profile, gentle along), and beyond it the ground returns to its
  own height at ``SIDE_SLOPE`` (embankments and cuttings). Where beds overlap (yards,
  double track) the nearer one wins; beds off the route are first put on the ground
  beside the route (``conform_beds``). Then ``settle_under_beds`` lowers exactly the
  terrain corners that would still rise above the middle of a bed (``_roadsink``), so
  the rails are never cut by the ground. Beds on bridges are not graded in.
- **Tunnels.** A railway in a tunnel has no bed (``rail.build_beds``): the hill stays
  over it. At each portal no bed grades the ground more than ``PORTAL_GRADE_M`` past
  the portal line (into the hill), so the cutting stops at the headwall
  (``bridges.build_structures``) and the train runs on into the hill
  (docs/spikes/54-five-map-faults.md).
- **Drawn bed.** Flat strips at the bed's own height: ballast (``ballast`` look,
  world-metre UVs, so overlapping strips of a yard draw the same pixels) with skirts
  hanging from its edges where the ground falls away, and the track (``track`` look:
  rails on sleepers, across the strip ``u`` 0..1, along it ``v`` in strip widths) a
  little higher, over the road surface, so the rails show across a road at a level
  crossing; the ballast is left out under the carriageway there. Drawn only: the
  graded ground is the collision.
- **Road pins.** At every vehicle level crossing the road profile is pinned to the
  ballast top (the road surface meets the rail top; ``gradesep.apply_pins``).
- **Approach points.** Cars stop for a train through the stock crossing object, which
  marks car path links whose navi node lies in a 24 m box (exe ``ShouldCarStopForBridge``:
  the next link marked and the current one not). So each road through a crossing gets
  path nodes where its links' navi nodes fall in and out of the boxes: the link over
  the tracks has its navi inside a box, the one before it outside, and it is long
  enough to brake on. The path files never carry the train-crossing bit.

Deterministic: beds in a fixed order, ties broken by distance then order.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from saearth.generate import _roadmesh, _roadsink
from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.generate._roadmesh import RoadTileMesh
from saearth.generate.analysis import EditSpec, Finding, Fix, make
from saearth.generate.buildings import RoadOverlap
from saearth.generate.rail import CLASS_RANK, BedLine, LevelCrossing, RailPortal
from saearth.model.coords import CORE_HALF_M, TILE_M
from saearth.model.roadgraph import RoadEdge

F64 = NDArray[np.float64]

COVER_CELLS = 1.0
"""The flat band reaches this many cells beyond the bed edge (12.5 m on the 12.5 m
grid), so the terrain triangles under a bed mostly have all corners on it;
``settle_under_beds`` then lowers any corner that would still rise above the bed."""
SIDE_SLOPE = 0.5
"""Own choice: beyond the flat band the ground returns to its own height at this side
slope (1:2; railway embankments and cuttings are about 1:1.5), so a deep cut or fill
reaches further out and a shallow one stays close. A fixed 25 m blend over a full
cell-diagonal flat band was tried first: along a river bank it filled 15 m over a
40 m wide terrace."""
BLEND_MIN_M = 6.25
BLEND_MAX_M = 40.0
"""The blend band is at least half a cell and at most this wide."""
BALLAST_LIFT_M = 0.02
"""Ballast above the terrain: under car parks (3 cm) and roads (5 cm)."""
TRACK_LIFT_M = 0.08
"""Rails and sleepers above the terrain: over the road surface (5 cm), so the rails
show across a road at a level crossing."""
TRACK_STRIP_M = 2.72
"""Width of the track strip. ``ws_traintrax1`` (stock) has its rail centres 141 of 256
pixels apart; at standard gauge (1.5 m between rail centres) the texture is 2.72 m
wide, and its sleepers run nearly across it (2.6 m sleepers)."""
BALLAST_UV_M = 4.0
"""Metres per ballast texture repeat (``ws_traingravel``, 256 px of fine gravel)."""
BED_COLOUR = (128, 128, 128, 255)
"""Neutral vertex colour: the texture shows at its stored brightness."""
OLD_CLASS = "disused"
"""Beds of disused and abandoned lines (``rail.DISUSED_RAILWAYS``): not graded in, laid
on the final ground (``drape_beds``), no skirts, no keep-out (trees and buildings may
stand on them: an old line is overgrown and built over), drawn with ``OLD_BALLAST_LOOK``
and the track look tinted ``OLD_TRACK_COLOUR``."""
OLD_BALLAST_LOOK = "scrub"
"""Own choice: the overgrown bed takes the scrub ground look (grass and bare earth)."""
OLD_TRACK_COLOUR = (150, 108, 80, 255)
"""Own choice: rails and sleepers tinted rust brown (128 is neutral)."""
OLD_BALLAST_COLOUR = (112, 116, 96, 255)
"""Own choice: the overgrown bed a little darker and greener than the ground beside it."""
OLD_LIFT_M = 0.04
"""An old line's strips above the final ground (track a little higher still)."""
KEEP_MARGIN_M = 1.0
"""Keep-out strip beyond each side of the bed: props, trees and parked vehicles stay
this far off the ballast (a freight car is about 3 m wide, the bed 4 to 4.6 m)."""
SETTLE_ALLOW_M = 0.06
"""The ground may rise this far over the ballast top under the track strip (2 cm under
the drawn rails)."""
SKIRT_M = 2.0
"""Ballast skirts hang this far below the bed edges (hidden in the ground where the
ground is level with the bed, a face of ballast where it falls away)."""
GRADE_STEP_M = 5.0
"""Bed centre lines are thinned to about this spacing for grading."""
STOP_CLEAR_M = 3.7
"""A waiting car's front stays this far behind the barrier arm (half a car plus room)."""
TRACK_SPACING_M = 4.5
"""Centre-to-centre distance of tracks side by side (US practice about 4.3 to 4.6 m)."""
MIN_STOP_LINK_M = 15.0
"""Own choice: the link on which a car must stop is at least this long, so a car that
enters it at town speed can brake before the tracks."""
MIN_CROSS_SIN = math.sin(math.radians(25.0))
"""Crossing angles below 25 degrees are treated as 25 (the stock sites run 26 to 74)."""
PIN_FLAT_M = 8.0
"""The road profile stays at the ballast top this far each way from a crossing."""
PORTAL_GRADE_M = 12.5
"""Own choice: beds grade the ground at most this far past a tunnel portal (one grid
cell), so the ground is flat to the headwall and the hill rises behind it."""
PORTAL_CUT_MAX_M = 8.0
"""Behind the portal line the ground is cut at most this deep (the headwall's least
height, ``bridges.PORTAL_MIN_TOP_M``); deeper ground stays."""
PORTAL_ACROSS_M = 30.0
"""... and within this of the bed's line (a bed's flat band plus half its blend), so a
track beside the structure is still graded."""
PORTAL_REACH_M = 60.0
"""A portal holds the ground beyond its line within this distance of it (a bed's flat
band plus its widest blend)."""


def portals_on_beds(
    portals: Sequence[RailPortal], beds: Sequence[BedLine]
) -> tuple[RailPortal, ...]:
    """Each portal at the ballast top of the nearest bed point (beds off the route are
    put on the ground after the plan: ``conform_beds``), so the opening meets the rails."""
    import dataclasses

    pts = [np.asarray(b.points, dtype=np.float64) for b in beds if len(b.points) >= 2]
    if not pts:
        return tuple(portals)
    allp = np.concatenate(pts)
    out = []
    for q in portals:
        d = np.hypot(allp[:, 0] - q.x, allp[:, 1] - q.y)
        k = int(np.argmin(d))
        out.append(dataclasses.replace(q, z=float(allp[k, 2])) if d[k] < 5.0 else q)
    return tuple(out)


BRIDGE_GRADE_M = 1.0
"""Beds grade the ground at most this far past a bridge bed's end (under the deck):
an approach embankment stops at the abutment and never fills what the bridge spans
(a road under a rail bridge, docs/spikes/54-five-map-faults.md)."""


Hold = tuple[float, float, float, float, float, float]
"""(x, y, dx, dy, beyond, until): grid points between ``beyond`` and ``until`` metres
past (x, y) along (dx, dy) are left alone by the beds."""


def bridge_holds(beds: Sequence[BedLine]) -> list[Hold]:
    """Holds at both ends of every bed on a bridge, pointing along the deck as far as
    the other end, for ``portal_hold``."""
    out: list[Hold] = []
    for bed in beds:
        if not bed.bridge or len(bed.points) < 2:
            continue
        p = np.asarray(bed.points, dtype=np.float64)
        span = float(np.hypot(*(p[-1, :2] - p[0, :2])))
        for end, other in ((p[0], p[-1]), (p[-1], p[0])):
            d = other[:2] - end[:2]
            n = float(np.hypot(*d))
            if n < 2 * BRIDGE_GRADE_M:
                continue
            out.append(
                (
                    float(end[0]),
                    float(end[1]),
                    float(d[0] / n),
                    float(d[1] / n),
                    BRIDGE_GRADE_M,
                    span - BRIDGE_GRADE_M,
                )
            )
    return out


def portal_hold(
    gx: NDArray[np.floating],
    gy: NDArray[np.floating],
    portals: Sequence[RailPortal],
    holds: Sequence[Hold] = (),
    *,
    beyond: float = PORTAL_GRADE_M,
) -> NDArray[np.bool_]:
    """Grid points the beds leave alone: past a portal line by more than
    ``PORTAL_GRADE_M`` (into the hill), or past a bridge end by more than its
    ``beyond`` (under the deck), within ``PORTAL_REACH_M`` of it."""
    out = np.zeros(np.shape(gx), dtype=bool)
    planes: list[Hold] = [(pt.x, pt.y, pt.dx, pt.dy, beyond, math.inf) for pt in portals] + list(
        holds
    )
    for x, y, dx, dy, beyond, until in planes:
        rx, ry = gx - x, gy - y
        along = rx * dx + ry * dy
        across = np.abs(rx * dy - ry * dx)
        out |= (
            (along > beyond)
            & (along < until)
            & (across < PORTAL_ACROSS_M)
            & (np.hypot(rx, ry) < PORTAL_REACH_M)
        )
    return out


# --------------------------------------------------------------------------------------
# Ground
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class BedGrade:
    heights: NDArray[np.float32]
    weight: F64
    """Per node: 1 on the flat band, falling to 0 at the edge of the blend band."""
    changed_nodes: int
    max_raise_m: float
    max_cut_m: float


def bed_order(beds: Sequence[BedLine]) -> list[BedLine]:
    """Beds in grading order: route first, then by class rank, then by ID."""
    return sorted(beds, key=lambda b: (not b.on_route, CLASS_RANK.get(b.cls, 9), b.id))


def _thin(points: F64, step: float) -> F64:
    if len(points) <= 2:
        return points
    keep = [0]
    run = 0.0
    for k in range(1, len(points) - 1):
        run += float(np.hypot(*(points[k, :2] - points[k - 1, :2])))
        if run >= step:
            keep.append(k)
            run = 0.0
    keep.append(len(points) - 1)
    out: F64 = points[keep]
    return out


def grade_beds(
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    beds: Sequence[BedLine],
    *,
    cover_m: float | None = None,
    side_slope: float = SIDE_SLOPE,
    portals: Sequence[RailPortal] = (),
) -> BedGrade:
    """A new grid with the ground set to the beds (see the module notes). ``heights``
    is not modified; ``heights[row, col]`` is at ``origin + (col, row) * spacing``.
    ``portals`` hold the hill past each tunnel portal (``portal_hold``)."""
    h = np.asarray(heights, dtype=np.float64)
    rows, cols = h.shape
    cover = spacing * COVER_CELLS if cover_m is None else cover_m
    best_w = np.zeros_like(h)
    best_d = np.full_like(h, np.inf)
    best_z = np.zeros_like(h)
    for bed in bed_order(beds):
        if bed.bridge or bed.cls == OLD_CLASS or len(bed.points) < 2:
            continue
        pts = _thin(np.asarray(bed.points, dtype=np.float64), GRADE_STEP_M)
        flat = bed.width_m / 2.0 + cover
        reach = flat + BLEND_MAX_M
        for k in range(len(pts) - 1):
            a, b = pts[k], pts[k + 1]
            c0 = max(math.floor((min(a[0], b[0]) - reach - origin[0]) / spacing), 0)
            c1 = min(math.ceil((max(a[0], b[0]) + reach - origin[0]) / spacing), cols - 1)
            r0 = max(math.floor((min(a[1], b[1]) - reach - origin[1]) / spacing), 0)
            r1 = min(math.ceil((max(a[1], b[1]) + reach - origin[1]) / spacing), rows - 1)
            if c1 < c0 or r1 < r0:
                continue
            xs = origin[0] + np.arange(c0, c1 + 1) * spacing
            ys = origin[1] + np.arange(r0, r1 + 1) * spacing
            gx, gy = np.meshgrid(xs, ys)
            dx, dy = b[0] - a[0], b[1] - a[1]
            length2 = dx * dx + dy * dy
            t = (
                np.zeros_like(gx)
                if length2 <= 0
                else np.clip(((gx - a[0]) * dx + (gy - a[1]) * dy) / length2, 0.0, 1.0)
            )
            d = np.hypot(gx - (a[0] + t * dx), gy - (a[1] + t * dy))
            z = a[2] + t * (b[2] - a[2])
            dz = np.abs(z - h[r0 : r1 + 1, c0 : c1 + 1])
            blend = np.clip(dz / side_slope, BLEND_MIN_M, BLEND_MAX_M)
            w = np.clip(1.0 - (d - flat) / blend, 0.0, 1.0)
            bw = best_w[r0 : r1 + 1, c0 : c1 + 1]
            bd = best_d[r0 : r1 + 1, c0 : c1 + 1]
            bz = best_z[r0 : r1 + 1, c0 : c1 + 1]
            better = (w > bw + 1e-12) | ((w > 0) & (w >= bw - 1e-12) & (d < bd))
            bw[better] = w[better]
            bd[better] = d[better]
            bz[better] = z[better]
    holds = bridge_holds(beds)
    if portals or holds:
        rows_xy = origin[1] + np.arange(rows) * spacing
        cols_xy = origin[0] + np.arange(cols) * spacing
        gx, gy = np.meshgrid(cols_xy, rows_xy)
        best_w[portal_hold(gx, gy, portals, holds)] = 0.0
        if portals:
            # Just behind a portal: graded only where the cut stays under the headwall.
            near = portal_hold(gx, gy, portals, (), beyond=0.0) & ~portal_hold(gx, gy, portals)
            best_w[near & (h - best_z > PORTAL_CUT_MAX_M)] = 0.0
    new = h + best_w * (best_z - h)
    diff = new - h
    return BedGrade(
        heights=new.astype(np.float32),
        weight=best_w,
        changed_nodes=int(np.count_nonzero(np.abs(diff) > 1e-9)),
        max_raise_m=float(max(diff.max(), 0.0)) if diff.size else 0.0,
        max_cut_m=float(max(-diff.min(), 0.0)) if diff.size else 0.0,
    )


CONFORM_WINDOW_M = 60.0
"""Moving average over which beds off the train route follow the ground (the route's
own profile uses the same window in ``rail.RailOptions.profile_smooth_m``)."""


def conform_beds(
    beds: Sequence[BedLine],
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    *,
    window_m: float = CONFORM_WINDOW_M,
) -> list[BedLine]:
    """Beds off the route (sidings, yards, branches without trains) put on the ground
    of ``heights`` after the route's bed is graded in: each one's height is the terrain
    under it, averaged over ``window_m`` along it, so tracks beside the route lie at the
    route's height and yard tracks side by side at nearly one height (the plan gives
    them the raw elevation, which differs by metres between neighbours and would leave
    one strip floating over the other). Route beds, bridges and points outside the grid
    keep their heights."""
    h = np.asarray(heights, dtype=np.float64)
    spec = GridSpec(spacing, origin[0], origin[1], h.shape[0], h.shape[1])
    x1 = origin[0] + (spec.cols - 1) * spacing
    y1 = origin[1] + (spec.rows - 1) * spacing
    out: list[BedLine] = []
    for bed in beds:
        if bed.on_route or bed.bridge or bed.cls == OLD_CLASS or len(bed.points) < 2:
            out.append(bed)
            continue
        p = np.asarray(bed.points, dtype=np.float64)
        inside = (p[:, 0] >= origin[0]) & (p[:, 0] <= x1) & (p[:, 1] >= origin[1]) & (p[:, 1] <= y1)
        if not inside.any():
            out.append(bed)
            continue
        z = p[:, 2].copy()
        z[inside] = sample_triangles(h, spec, p[inside, 0], p[inside, 1])
        s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p[:, :2], axis=0).T))])
        c = np.concatenate([[0.0], np.cumsum(z)])
        lo = np.searchsorted(s, s - window_m / 2.0, side="left")
        hi = np.searchsorted(s, s + window_m / 2.0, side="right")
        smooth = (c[hi] - c[lo]) / np.maximum(hi - lo, 1)
        z = np.where(inside, smooth, p[:, 2])
        out.append(
            BedLine(
                id=bed.id,
                edges=bed.edges,
                points=tuple(
                    (float(a), float(b), float(c_)) for (a, b), c_ in zip(p[:, :2], z, strict=True)
                ),
                width_m=bed.width_m,
                cls=bed.cls,
                on_route=bed.on_route,
                bridge=bed.bridge,
            )
        )
    return out


@dataclass(frozen=True)
class BedFit:
    """Ballast top minus the terrain mesh along the beds (bridges left out), sampled
    on the bed centre lines inside the grid."""

    samples: int
    min_m: float
    max_m: float
    over_5cm_m: float
    """Bed length (m) where the two differ by more than 5 cm."""


def bed_fit(
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    beds: Sequence[BedLine],
    *,
    step_m: float = 2.0,
) -> BedFit:
    spec = GridSpec(spacing, origin[0], origin[1], *np.asarray(heights).shape)
    lo_x, lo_y = origin
    hi_x = origin[0] + (spec.cols - 1) * spacing
    hi_y = origin[1] + (spec.rows - 1) * spacing
    diffs: list[F64] = []
    for bed in bed_order(beds):
        if bed.bridge or bed.cls == OLD_CLASS or len(bed.points) < 2:
            continue
        p = _resample3(np.asarray(bed.points, dtype=np.float64), step_m)
        inside = (p[:, 0] > lo_x) & (p[:, 0] < hi_x) & (p[:, 1] > lo_y) & (p[:, 1] < hi_y)
        if not inside.any():
            continue
        q = p[inside]
        t = sample_triangles(np.asarray(heights, dtype=np.float64), spec, q[:, 0], q[:, 1])
        diffs.append(q[:, 2] - t)
    if not diffs:
        return BedFit(0, 0.0, 0.0, 0.0)
    d = np.concatenate(diffs)
    return BedFit(
        samples=int(d.size),
        min_m=float(d.min()),
        max_m=float(d.max()),
        over_5cm_m=float(np.count_nonzero(np.abs(d) > 0.05) * step_m),
    )


def _resample3(p: F64, step: float) -> F64:
    seg = np.hypot(*np.diff(p[:, :2], axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    if s[-1] <= 0:
        return p[:1]
    n = max(2, math.ceil(s[-1] / step) + 1)
    u = np.linspace(0.0, float(s[-1]), n)
    out: F64 = np.column_stack([np.interp(u, s, p[:, k]) for k in range(3)])
    return out


# --------------------------------------------------------------------------------------
# Drawn bed
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class BedMeshes:
    ballast: dict[int, RoadTileMesh] = field(default_factory=dict)
    track: dict[int, RoadTileMesh] = field(default_factory=dict)
    beds: int = 0
    triangles: int = 0
    track_length_m: float = 0.0
    old_ballast: dict[int, RoadTileMesh] = field(default_factory=dict)
    old_track: dict[int, RoadTileMesh] = field(default_factory=dict)
    """Disused and abandoned lines (``OLD_CLASS``), drawn with their own looks."""
    old_beds: int = 0
    old_triangles: int = 0
    old_length_m: float = 0.0


def strip(
    points: F64, width: float, *, along_uv_m: float | None
) -> tuple[F64, F64, NDArray[np.int64], float]:
    """A flat strip of ``width`` along a 3-D polyline: (positions, uvs, triangles,
    length). With ``along_uv_m`` the UVs run 0..1 across (left to right) and along in
    units of that many metres; without it they are world metres over
    ``BALLAST_UV_M``. Triangles face up."""
    p = np.asarray(points, dtype=np.float64)
    seg = np.hypot(*np.diff(p[:, :2], axis=0).T)
    keep = np.concatenate([[True], seg > 0.05])
    p = p[keep]
    n = len(p)
    if n < 2:
        empty = np.zeros((0, 3))
        return empty, np.zeros((0, 2)), np.zeros((0, 3), dtype=np.int64), 0.0
    tangent = np.empty((n, 2))
    tangent[1:-1] = p[2:, :2] - p[:-2, :2]
    tangent[0] = p[1, :2] - p[0, :2]
    tangent[-1] = p[-1, :2] - p[-2, :2]
    tangent /= np.maximum(np.hypot(tangent[:, 0], tangent[:, 1]), 1e-12)[:, None]
    normal = np.column_stack([-tangent[:, 1], tangent[:, 0]])
    half = width / 2.0
    left = p.copy()
    right = p.copy()
    left[:, :2] += normal * half
    right[:, :2] -= normal * half
    pos = np.empty((2 * n, 3))
    pos[0::2] = left
    pos[1::2] = right
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p[:, :2], axis=0).T))])
    if along_uv_m is None:
        uvs = pos[:, :2] / BALLAST_UV_M
    else:
        uvs = np.empty((2 * n, 2))
        uvs[0::2, 0] = 0.0
        uvs[1::2, 0] = 1.0
        uvs[0::2, 1] = s / along_uv_m
        uvs[1::2, 1] = s / along_uv_m
    i = np.arange(n - 1)
    li, ri, ln, rn = 2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 3
    tris = np.concatenate([np.column_stack([ri, rn, ln]), np.column_stack([ri, ln, li])])
    return pos, uvs, tris.astype(np.int64), float(s[-1])


def _gap_mask(pos: F64, gaps: Sequence[tuple[float, float, float]]) -> NDArray[np.bool_]:
    """Per quad of a strip (pairs of points): its centre lies within a gap circle."""
    centre = (pos[0:-2:2, :2] + pos[1:-1:2, :2] + pos[2::2, :2] + pos[3::2, :2]) / 4.0
    out = np.zeros(len(centre), dtype=bool)
    for gx, gy, r in gaps:
        out |= np.hypot(centre[:, 0] - gx, centre[:, 1] - gy) <= r
    return out


def _skirts(pos: F64, depth: float) -> tuple[F64, F64, NDArray[np.int64]]:
    """Vertical faces hanging ``depth`` below both long edges of a strip (outward)."""
    n = len(pos) // 2
    left, right = pos[0::2], pos[1::2]
    parts_p: list[F64] = []
    parts_t: list[NDArray[np.int64]] = []
    base = 0
    for edge, outward_left in ((left, True), (right, False)):
        low = edge - np.array([0.0, 0.0, depth])
        quad = np.empty((2 * n, 3))
        quad[0::2] = edge
        quad[1::2] = low
        i = np.arange(n - 1)
        top, bot, top2, bot2 = 2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 3
        if outward_left:
            tris = np.concatenate(
                [np.column_stack([top, top2, bot]), np.column_stack([bot, top2, bot2])]
            )
        else:
            tris = np.concatenate(
                [np.column_stack([top, bot, top2]), np.column_stack([bot, bot2, top2])]
            )
        parts_p.append(quad)
        parts_t.append(tris + base)
        base += 2 * n
    all_p = np.concatenate(parts_p)
    along = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pos[0::2, :2], axis=0).T))])
    u = np.repeat(np.concatenate([along, along]) / BALLAST_UV_M, 2)
    v = np.tile(np.array([0.0, depth / BALLAST_UV_M]), 2 * n)
    return all_p, np.column_stack([u, v]), np.concatenate(parts_t).astype(np.int64)


def bed_meshes(
    beds: Sequence[BedLine],
    *,
    gaps: Sequence[tuple[float, float, float]] = (),
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    tile_m: float = TILE_M,
    skirt_m: float = SKIRT_M,
) -> BedMeshes:
    """Ballast and track strips for every bed at the bed's own height (flat across,
    ``BALLAST_LIFT_M`` and ``TRACK_LIFT_M`` above the ballast top), ballast skirts
    hanging ``skirt_m`` below its edges (where the ground falls away beside an
    embankment), split per tile. ``gaps`` are (x, y, radius) circles where the ballast
    is left out (the carriageway at a level crossing: the road is drawn there and the
    track runs over it). The terrain must lie below the strips: ``settle_under_beds``."""
    ballast: list[_roadmesh._Piece] = []
    track: list[_roadmesh._Piece] = []
    old_ballast: list[_roadmesh._Piece] = []
    old_track: list[_roadmesh._Piece] = []
    length = 0.0
    old_length = 0.0
    for bed in bed_order(beds):
        if len(bed.points) < 2:
            continue
        pts = np.asarray(bed.points, dtype=np.float64)
        if bed.cls == OLD_CLASS:
            pos, uvs, tris, run = strip(pts, bed.width_m, along_uv_m=None)
            if tris.shape[0]:
                old_ballast.append(
                    _roadmesh._Piece(
                        pos + np.array([0.0, 0.0, OLD_LIFT_M]), uvs, OLD_BALLAST_COLOUR, tris
                    )
                )
            pos, uvs, tris, run = strip(pts, TRACK_STRIP_M, along_uv_m=TRACK_STRIP_M)
            if tris.shape[0]:
                old_track.append(
                    _roadmesh._Piece(
                        pos + np.array([0.0, 0.0, 2 * OLD_LIFT_M]), uvs, OLD_TRACK_COLOUR, tris
                    )
                )
                old_length += run
            continue
        pos, uvs, tris, run = strip(pts, bed.width_m, along_uv_m=None)
        if tris.shape[0]:
            pos = pos + np.array([0.0, 0.0, BALLAST_LIFT_M])
            nq = tris.shape[0] // 2
            keep_q = ~_gap_mask(pos, gaps) if gaps else np.ones(nq, dtype=bool)
            keep = np.concatenate([keep_q, keep_q])
            if keep.any():
                ballast.append(_roadmesh._Piece(pos, uvs, BED_COLOUR, tris[keep]))
            if skirt_m > 0:
                sp, su, st = _skirts(pos, skirt_m)
                keep_s = np.concatenate([keep_q, keep_q, keep_q, keep_q])
                if keep_s.any():
                    ballast.append(_roadmesh._Piece(sp, su, BED_COLOUR, st[keep_s]))
        pos, uvs, tris, run = strip(pts, TRACK_STRIP_M, along_uv_m=TRACK_STRIP_M)
        if tris.shape[0]:
            pos = pos + np.array([0.0, 0.0, TRACK_LIFT_M])
            track.append(_roadmesh._Piece(pos, uvs, BED_COLOUR, tris))
            length += run
    stats = _roadmesh._Stats()
    b_tiles = _roadmesh._finish(_roadmesh._tile(ballast, tile_m, extent, stats))
    t_tiles = _roadmesh._finish(_roadmesh._tile(track, tile_m, extent, stats))
    ob_tiles = _roadmesh._finish(_roadmesh._tile(old_ballast, tile_m, extent, stats))
    ot_tiles = _roadmesh._finish(_roadmesh._tile(old_track, tile_m, extent, stats))
    tri_count = sum(int(m.triangles.shape[0]) for m in (*b_tiles.values(), *t_tiles.values()))
    old_tris = sum(int(m.triangles.shape[0]) for m in (*ob_tiles.values(), *ot_tiles.values()))
    return BedMeshes(
        ballast=b_tiles,
        track=t_tiles,
        beds=len(track),
        triangles=tri_count,
        track_length_m=length,
        old_ballast=ob_tiles,
        old_track=ot_tiles,
        old_beds=len(old_track),
        old_triangles=old_tris,
        old_length_m=old_length,
    )


def drape_beds(
    beds: Sequence[BedLine],
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    *,
    step_m: float = GRADE_STEP_M,
) -> list[BedLine]:
    """Old lines' beds (``OLD_CLASS``) put on the final ground point by point (every
    ``step_m``), the rest unchanged; points outside the grid keep their heights."""
    import dataclasses

    h = np.asarray(heights, dtype=np.float64)
    spec = GridSpec(spacing, origin[0], origin[1], h.shape[0], h.shape[1])
    x1 = origin[0] + (spec.cols - 1) * spacing
    y1 = origin[1] + (spec.rows - 1) * spacing
    out: list[BedLine] = []
    for bed in beds:
        if bed.cls != OLD_CLASS or len(bed.points) < 2:
            out.append(bed)
            continue
        p = _resample3(np.asarray(bed.points, dtype=np.float64), step_m)
        inside = (p[:, 0] >= origin[0]) & (p[:, 0] <= x1) & (p[:, 1] >= origin[1]) & (p[:, 1] <= y1)
        p = p[inside]
        if len(p) < 2:
            continue
        p[:, 2] = sample_triangles(h, spec, p[:, 0], p[:, 1])
        out.append(
            dataclasses.replace(bed, points=tuple((float(a), float(b), float(c)) for a, b, c in p))
        )
    return out


def settle_under_beds(
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    beds: Sequence[BedLine],
    *,
    width_m: float = TRACK_STRIP_M,
    clearance_m: float = -SETTLE_ALLOW_M,
    portals: Sequence[RailPortal] = (),
) -> NDArray[np.float32]:
    """The grid lowered exactly where the terrain mesh would rise above a bed under the
    middle ``width_m`` of it, less ``clearance_m`` (``_roadsink.sink``, high corners
    only), so the rails and sleepers of ``bed_meshes`` are never cut by the ground. The
    default allows the ground up to ``SETTLE_ALLOW_M`` over the ballast top: settling
    the whole ballast width to the ballast top was tried first and dragged the bed's
    middle down by 5 to 20 cm (it is drawn at its own height, so it floated). Beds on
    bridges are left out. Grid heights only go down."""
    h = np.asarray(heights, dtype=np.float64)
    spec = GridSpec(spacing, origin[0], origin[1], h.shape[0], h.shape[1])
    tris: list[F64] = []
    for bed in bed_order(beds):
        if bed.bridge or bed.cls == OLD_CLASS or len(bed.points) < 2:
            continue
        pos, _, t, _ = strip(np.asarray(bed.points, dtype=np.float64), width_m, along_uv_m=1.0)
        if t.shape[0]:
            tris.append(pos[t])
    if not tris:
        return h.astype(np.float32)
    out = _roadsink.sink(h, spec, np.concatenate(tris), clearance_m, spread="above")
    if portals:
        # Behind a portal line the hill stays (the headwall hides the last metre of rails).
        gx, gy = np.meshgrid(
            origin[0] + np.arange(h.shape[1]) * spacing, origin[1] + np.arange(h.shape[0]) * spacing
        )
        keep = portal_hold(gx, gy, portals, (), beyond=0.0)
        out[keep] = h[keep]
    return out.astype(np.float32)


def crossing_gaps(
    crossings: Sequence[LevelCrossing], road_widths: Mapping[str, float]
) -> list[tuple[float, float, float]]:
    """Ballast gaps at vehicle level crossings: a circle reaching the carriageway's
    edge along the track (half the widest road width over the crossing's sine) plus
    1 m."""
    out: list[tuple[float, float, float]] = []
    for c in crossings:
        if c.road_mode == "pedestrian":
            continue
        width = max(
            (road_widths.get(e, 8.0) for e in (c.road_edges or (c.road_edge,))), default=8.0
        )
        sin_a = max(math.sin(math.radians(abs(c.angle_deg))), MIN_CROSS_SIN)
        out.append((c.x, c.y, width / 2.0 / sin_a + 1.0))
    return out


# --------------------------------------------------------------------------------------
# Keep-out strips and buildings on the bed
# --------------------------------------------------------------------------------------


def keep_out_edges(
    beds: Sequence[BedLine], margin_m: float = KEEP_MARGIN_M
) -> tuple[RoadEdge, ...]:
    """Each bed (bridges included) as a road-graph edge as wide as the bed plus
    ``margin_m`` each side, ``highway="rail"``, for stages that keep things off
    carriageways (props, the buildings-on-road check). Never part of the road graph."""
    out: list[RoadEdge] = []
    for bed in bed_order(beds):
        if len(bed.points) < 2 or bed.cls == OLD_CLASS:
            continue
        pts = tuple((float(x), float(y)) for x, y, _ in bed.points)
        out.append(
            RoadEdge(
                id=bed.id,
                start=f"{bed.id}@a",
                end=f"{bed.id}@b",
                points=pts,
                highway="rail",
                mode="vehicle",
                lanes_forward=0,
                lanes_backward=0,
                width_m=bed.width_m + 2.0 * margin_m,
                width_source="tag",
                oneway=False,
                speed_kmh=0.0,
            )
        )
    return tuple(out)


def detect_buildings_on_beds(
    overlaps: Iterable[RoadOverlap],
    centroid: Mapping[str, tuple[float, float]],
    building_layer: str = "buildings",
) -> list[Finding]:
    """Buildings reaching into a railway bed (``buildings.find_overlaps`` against
    ``keep_out_edges``; ``edge_id`` is the bed ID). Nothing is removed; the fix is the
    hand edit."""
    out: list[Finding] = []
    for o in overlaps:
        bid, bed_id, depth = o.building_id, o.edge_id, o.depth_m
        out.append(
            make(
                "rail_building_on_bed",
                "medium",
                centroid.get(bid),
                (bid, bed_id),
                f"Building {bid} reaches {depth:.1f} m into the railway bed {bed_id} "
                "(bed plus 1 m each side). A train would run through it. Either the "
                "footprint or the railway is mapped in the wrong place.",
                (Fix("Remove the building", (EditSpec("delete", building_layer, bid),)),),
                {"depth_m": round(depth, 2)},
            )
        )
    return out


# --------------------------------------------------------------------------------------
# Level crossings, road side
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RoadPin:
    """Hold the profile of road edge ``edge`` at ``z`` where it passes (x, y)."""

    edge: str
    x: float
    y: float
    z: float
    flat_m: float = PIN_FLAT_M


def _bed_z_near(beds: Sequence[BedLine], x: float, y: float) -> float | None:
    best: tuple[float, float] | None = None
    for bed in bed_order(beds):
        if bed.bridge or len(bed.points) < 2:
            continue
        p = np.asarray(bed.points, dtype=np.float64)
        a, b = p[:-1], p[1:]
        d = b[:, :2] - a[:, :2]
        l2 = np.maximum((d * d).sum(axis=1), 1e-12)
        t = np.clip(((x - a[:, 0]) * d[:, 0] + (y - a[:, 1]) * d[:, 1]) / l2, 0.0, 1.0)
        qx, qy = a[:, 0] + t * d[:, 0], a[:, 1] + t * d[:, 1]
        dist = np.hypot(qx - x, qy - y)
        k = int(np.argmin(dist))
        if best is None or dist[k] < best[0] - 1e-9:
            best = (float(dist[k]), float(a[k, 2] + t[k] * (b[k, 2] - a[k, 2])))
    return None if best is None or best[0] > 10.0 else best[1]


def crossing_pins(
    crossings: Sequence[LevelCrossing],
    beds: Sequence[BedLine],
    *,
    rail_above_bed_m: float = 0.2,
) -> list[RoadPin]:
    """One pin per road edge through each vehicle level crossing: the ballast top at
    the crossing (the route's rail height minus ``rail_above_bed_m``, else the nearest
    bed's height). Footway crossings get none."""
    out: list[RoadPin] = []
    for c in crossings:
        if c.road_mode == "pedestrian":
            continue
        z = c.rail_z - rail_above_bed_m if c.rail_z is not None else _bed_z_near(beds, c.x, c.y)
        if z is None:
            continue
        for edge in c.road_edges or (c.road_edge,):
            out.append(RoadPin(edge, c.x, c.y, float(z)))
    out.sort(key=lambda p: (p.edge, p.x, p.y))
    return out


UNDERPASS_DECK_M = 1.4
"""Rail deck depth under the ballast top (``bridges.StructureStyle.rail_deck_depth_m``)."""
UNDERPASS_HEADROOM_M = 5.0
"""Headroom for a road under a rail bridge (``gradesep.VEHICLE_HEADROOM_M``)."""
UNDERPASS_MAX_CUT_M = 6.0
"""Own choice: the most a road is lowered to pass under a rail bridge; more is a
finding (the bridge stays, the road passes under it short of headroom)."""
UNDERPASS_FLAT_M = 6.0


@dataclass(frozen=True)
class Underpass:
    """A road under a rail bridge: the road ``edge`` near (x, y), the ballast top over it
    (``bed_z``), the ground there (``ground_z``) and the pin the road gets (None: it
    would have to be lowered more than ``UNDERPASS_MAX_CUT_M``)."""

    edge: str
    rail_edge: str
    x: float
    y: float
    bed_z: float
    ground_z: float
    pin: RoadPin | None
    bed: str = ""
    """The bridge bed over the road. Left short (no pin): that deck is not built, since
    its parapets would stand across the road (the rails are drawn at grade)."""


def underpasses(
    separated: Sequence[tuple[str, str, str]],
    road_edges: Mapping[str, RoadEdge],
    beds: Sequence[BedLine],
    ground: object,
) -> list[Underpass]:
    """Vehicle roads under a railway on a bridge (``separated`` entries with the rail
    above): where the ground at the crossing stands higher than the ballast top less the
    deck and the headroom, the road is pinned down to that height (it then runs in a
    cutting under the deck; the bed's grading stops at the bridge ends,
    ``BRIDGE_GRADE_M``). ``ground(x, y)`` takes arrays."""
    out: list[Underpass] = []
    for road_id, rail_id, above in sorted(separated):
        e = road_edges.get(road_id)
        if above != "rail" or e is None or not e.for_vehicles or e.bridge or e.tunnel:
            continue
        cand = [b for b in beds if b.bridge and rail_id in b.edges and len(b.points) >= 2]
        if not cand:
            continue
        r2 = np.asarray(e.points, dtype=np.float64)
        road = _resample3(np.column_stack([r2, np.zeros(len(r2))]), 1.0)[:, :2]
        best: tuple[float, float, float, float] | None = None
        best_bed = ""
        for b in cand:
            p = _resample3(np.asarray(b.points, dtype=np.float64), 1.0)
            d = np.hypot(road[:, None, 0] - p[None, :, 0], road[:, None, 1] - p[None, :, 1])
            i, j = np.unravel_index(int(np.argmin(d)), d.shape)
            if best is None or float(d[i, j]) < best[0]:
                best = (float(d[i, j]), float(p[j, 0]), float(p[j, 1]), float(p[j, 2]))
                best_bed = b.id
        if best is None or best[0] > 15.0:
            continue
        _, x, y, bed_z = best
        gz = float(np.asarray(ground(np.array([x]), np.array([y])))[0])  # type: ignore[operator]
        want = bed_z - UNDERPASS_DECK_M - UNDERPASS_HEADROOM_M
        if gz <= want:
            continue
        pin = (
            RoadPin(road_id, x, y, want, UNDERPASS_FLAT_M)
            if gz - want <= UNDERPASS_MAX_CUT_M
            else None
        )
        out.append(Underpass(road_id, rail_id, x, y, bed_z, gz, pin, best_bed))
    return out


Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Approach:
    """Where a road edge through a crossing needs path nodes: ``cuts`` are distances
    along the edge's polyline (from its first point), in order. ``problems`` say what
    could not be met."""

    crossing: str
    edge: str
    cuts: tuple[float, ...]
    problems: tuple[str, ...] = ()


def _at(xy: F64, s: F64, d: float) -> tuple[float, float]:
    return float(np.interp(d, s, xy[:, 0])), float(np.interp(d, s, xy[:, 1]))


def _in_boxes(p: tuple[float, float], boxes: Sequence[Box], margin: float = 0.0) -> bool:
    return any(
        b[0] - margin <= p[0] <= b[2] + margin and b[1] - margin <= p[1] <= b[3] + margin
        for b in boxes
    )


def crossing_boxes(crossings: Iterable[LevelCrossing]) -> list[Box]:
    """Every light box of the barriers placed at these crossings."""
    return [b.light_box for c in crossings for b in c.barriers if b.light_box is not None]


def approach_cuts(
    crossing: LevelCrossing,
    edge: str,
    xy: F64,
    *,
    barrier_back_m: float = 4.8,
    boxes: Sequence[Box] | None = None,
) -> Approach:
    """Path node positions along road edge ``edge`` (polyline ``xy``) through
    ``crossing`` so that, on each side, the link over the tracks has its navi node
    (the link's midpoint) inside the crossing's light boxes and the link before it has
    its navi outside every box and is at least ``MIN_STOP_LINK_M`` long. The node next
    to the tracks stands far enough back that a car waiting at it is behind the arm."""
    p = np.asarray(xy, dtype=np.float64)
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    total = float(s[-1])
    boxes = crossing_boxes([crossing]) if boxes is None else list(boxes)
    d = np.hypot(p[:, 0] - crossing.x, p[:, 1] - crossing.y)
    k = int(np.argmin(d))
    # Refine the crossing station on the segments next to the nearest vertex.
    best = (float(d[k]), float(s[k]))
    for j in (k - 1, k):
        if 0 <= j < len(p) - 1:
            a, b = p[j], p[j + 1]
            ab = b - a
            l2 = float(ab @ ab)
            if l2 <= 0:
                continue
            t = min(max(float((np.array([crossing.x, crossing.y]) - a) @ ab) / l2, 0.0), 1.0)
            q = a + t * ab
            dist = float(np.hypot(q[0] - crossing.x, q[1] - crossing.y))
            if dist < best[0]:
                best = (dist, float(s[j] + t * math.sqrt(l2)))
    s0 = best[1]
    sin_a = max(math.sin(math.radians(abs(crossing.angle_deg))), MIN_CROSS_SIN)
    across = barrier_back_m + STOP_CLEAR_M + (crossing.tracks - 1) * TRACK_SPACING_M / 2.0
    d1 = across / sin_a
    cuts: list[float] = []
    problems: list[str] = []
    for sign in (-1.0, 1.0):
        room = s0 if sign < 0 else total - s0
        side = "start" if sign < 0 else "end"
        if room < 0.5:
            continue  # the crossing is this edge's end node: the next edge has that side
        if room <= d1 + 1.0:
            problems.append(
                f"towards the {side} the edge ends {room:.1f} m from the tracks, before the "
                f"waiting point ({d1:.1f} m)"
            )
            continue
        cuts.append(s0 + sign * d1)
        d2 = d1 + MIN_STOP_LINK_M
        found = False
        while d2 < room - 1.0:
            if not boxes or not _in_boxes(_at(p, s, s0 + sign * (d1 + d2) / 2.0), boxes, 0.5):
                found = True
                break
            d2 += 1.0
        if found:
            cuts.append(s0 + sign * d2)
        else:
            problems.append(
                f"towards the {side} the road reaches a junction {room:.1f} m from the tracks: "
                "the link before the waiting point has its navi inside a light box or is "
                "shorter than the braking link"
            )
    cuts.sort()
    lo = max([c for c in cuts if c < s0], default=0.0)
    hi = min([c for c in cuts if c > s0], default=total)
    if boxes and not _in_boxes(_at(p, s, (lo + hi) / 2.0), boxes):
        problems.append(
            "the link over the tracks has its navi outside the light boxes: cars will not "
            "stop for trains"
        )
    return Approach(crossing.id, edge, tuple(round(c, 3) for c in cuts), tuple(problems))


def split_polyline(xy: F64, cuts: Sequence[float]) -> list[F64]:
    """``xy`` cut at the given distances along it: pieces that share their end points,
    each with the original vertices between its cuts."""
    p = np.asarray(xy, dtype=np.float64)
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    total = float(s[-1])
    marks = [c for c in sorted(cuts) if 1e-6 < c < total - 1e-6]
    pieces: list[F64] = []
    start = 0.0
    for c in [*marks, total]:
        inner = p[(s > start + 1e-9) & (s < c - 1e-9)]
        a = np.array([_at(p, s, start)])
        b = np.array([_at(p, s, c)])
        pieces.append(np.vstack([a, inner, b]))
        start = c
    return pieces


def navi_in_boxes(
    navi: Iterable[tuple[float, float]], boxes: Sequence[Box]
) -> list[tuple[float, float]]:
    """The navi positions (metres) that fall inside any light box."""
    return [(x, y) for x, y in navi if _in_boxes((x, y), boxes)]
