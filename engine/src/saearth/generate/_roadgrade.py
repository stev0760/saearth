"""Terrain grading under roads. Public entry point: ``saearth.generate.roads.grade_terrain``.

Method (docs/research/beamng-earth-notes.md section 3.4, BeamNG.Earth ``grading.py``):

1. Along each road: ground sampled every ``PROFILE_STEP_M`` (2 m), median filter over
   ``MEDIAN_M`` (24 m), then a Gaussian with sigma by class (``GRADE_SIGMA_M``), so the
   coarse elevation model's bumps (and the buildings and trees in a surface model) do
   not become bumps in the road. Where the result still changes grade faster than
   ``GRADE_CHANGE_MAX`` per metre (steep, winding hill roads with a short sigma) it is
   smoothed further there (``limit_grade_change``). Smoothing runs along "strokes":
   chains of edges that
   continue each other through junctions (best-aligned pairs, same class first), so a
   street is smoothed as a whole and not cut at every junction. Kernels are truncated
   and renormalised at stroke ends, never zero-padded.
2. Junctions: each node takes one height, the class-weighted mean of the smoothed
   heights of the edge ends meeting there; each edge is then corrected linearly along
   its length so both ends hit their node heights exactly. Roads that meet therefore
   share one height: no step.
3. Across: grid nodes within the core (carriageway half width plus ``SHOULDER_M``) are
   set to the road height at the nearest centreline point, so the bed is level across
   the road; beyond that the grid blends back to natural ground over a batter run of
   ``SLOPE_RUN`` times the height difference, clamped to 2..12 m. Where several roads
   reach one grid node their targets blend with weight ``1 / (1 + (d / BLEND_R_M)^2)``,
   but only roads whose targets agree: each node belongs first to the road whose
   carriageway edge is nearest (smallest distance minus half width), and another road
   joins the blend only if its target is within ``SEPARATE_DZ_M`` of that road's. Two
   roads at clearly different heights within a couple of cells of each other therefore
   no longer meet in one averaged height that suits neither: each keeps its own bed and
   the grid between them takes the step (a steep batter, at most one cell wide; where a
   road edge still hangs over lower ground the draped mesh holds it up with a retaining
   face, see ``_roaddrape``). Junctions are untouched: roads meeting there share heights.
4. Coarse grids: a terrain mesh is linear between grid nodes, so a road bed is only
   flat if every grid cell the bed touches has all its corners on the road. The core
   is therefore widened by one cell diagonal (``spacing * sqrt(2)``). This collapses to
   a few metres on a 1-2 m grid and is about 35 m on today's 25 m grid.
5. Overlapping carriageways (``align_overlaps``): where a road runs alongside a
   stronger one so close that their drawn carriageways overlap or nearly touch (a slip
   road leaving its main road, two halves of a dual carriageway), the weaker road takes
   the stronger one's height there, eased in and out along it. Each road's surface is
   level on its own profile (``_roaddrape``), so two overlapping profiles at different
   heights would leave a step where they overlap.
6. Bridges and tunnels are not graded: they give no targets, and grid nodes nearer to a
   bridge or tunnel than to any graded road (within its own widened core plus the
   longest batter run) are left untouched, including at the abutments. Their profiles
   run linearly between their end node heights (harmonic interpolation along chains
   of bridge or tunnel edges) and tunnels are reported as unsupported.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

import numpy as np
from numpy.typing import NDArray

from saearth.generate._vec import clip
from saearth.model.roadgraph import RoadEdge, RoadGraph

if TYPE_CHECKING:
    from saearth.generate.gradesep import Separation, SeparationResult

F64 = NDArray[np.float64]

PROFILE_STEP_M = 2.0
MEDIAN_M = 24.0
SHOULDER_M = 1.0
SLOPE_RUN = 2.0
BATTER_MIN_M = 2.0
BATTER_MAX_M = 12.0
BLEND_R_M = 4.0
SEPARATE_DZ_M = 1.5
"""Own choice: roads whose targets at a grid node differ by more than this do not
blend there; the road with the nearest carriageway edge wins the node."""
BRANCH_M = 10.0
"""Branch direction is taken at the point this far out (BeamNG ``BRANCH_M``)."""
STROKE_MAX_DEFLECT_DEG = 60.0
"""Own choice: two edges continue each other through a node when the turn is below this."""

GRADE_CHANGE_MAX = 0.008
"""Own choice: a road profile changes grade by at most this per metre (0.8 %, so
8 % within 10 m) where ``limit_grade_change`` can manage it. The ride detector lists
more than 1 % per metre (``roadride.GRADE_CHANGE_LIMIT``)."""
LIMIT_SIGMA_M = 10.0
"""Gaussian sigma of each extra smoothing pass of ``limit_grade_change``."""
LIMIT_PASSES = 30
CROSSING_REACH_M = 6.0
"""A level crossing's area reaches this far beyond the pin's flat length (half a wide
road plus a margin), so the whole carriageway over the rails is in it."""
OVERLAP_FADE_M = 3.0
"""Own choice: roads whose carriageway edges are this far apart or more are not
aligned; closer (or overlapping) ones are, fully once they overlap."""
OVERLAP_MAX_DZ_M = 2.0
"""Own choice: roads further apart in height than this are stacked or grade-separated,
not overlapping: left alone."""
OVERLAP_MAX_ANGLE_DEG = 30.0
"""Only roads running within this angle of each other count as alongside."""
OVERLAP_SIGMA_M = 8.0
"""The height correction is smoothed along the road with this sigma."""
OVERLAP_TAPER_M = 10.0
"""The correction fades to 0 over this distance at both ends of the road, so the
junction heights stay shared."""
DEFAULT_SIGMA_M = 12.0
# BeamNG.Earth grading.py: SIGMA_M 12 default; SIGMA_MAJOR_M 40 for motorway, trunk,
# primary (12 m kept every bump of a 30 m surface model); CLASS_SIGMA_M secondary 25,
# tertiary 20, unclassified 16, residential 14. Links take their parent's value (own).
GRADE_SIGMA_M: Mapping[str, float] = {
    "motorway": 40.0,
    "motorway_link": 40.0,
    "trunk": 40.0,
    "trunk_link": 40.0,
    "primary": 40.0,
    "primary_link": 40.0,
    "secondary": 25.0,
    "secondary_link": 25.0,
    "tertiary": 20.0,
    "tertiary_link": 20.0,
    "unclassified": 16.0,
    "residential": 14.0,
}

ProfileKind = Literal["graded", "bridge", "tunnel"]


def nearest_on_line(xy: F64, x: F64, y: F64) -> tuple[F64, F64]:
    """Distance from each point to the polyline ``xy`` and the fractional vertex index
    of the nearest point on it (the first segment on a tie), all segments at once in
    blocks of points."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    shape = x.shape
    px, py = x.ravel(), y.ravel()
    best = np.full(px.shape, np.inf)
    pos = np.zeros(px.shape)
    a = np.asarray(xy, dtype=np.float64)
    seg = a[1:] - a[:-1]
    dd = (seg * seg).sum(axis=1)
    keep = np.flatnonzero(dd > 0)
    if keep.size == 0 or px.size == 0:
        return best.reshape(shape), pos.reshape(shape)
    ax, ay = a[keep, 0], a[keep, 1]
    dx, dy, dk = seg[keep, 0], seg[keep, 1], dd[keep]
    step = max(1, 200_000 // keep.size)
    for k0 in range(0, px.size, step):
        qx, qy = px[k0 : k0 + step, None], py[k0 : k0 + step, None]
        t = np.clip(((qx - ax) * dx + (qy - ay) * dy) / dk, 0.0, 1.0)
        d = np.hypot(qx - (ax + t * dx), qy - (ay + t * dy))
        j = np.argmin(d, axis=1)
        rows = np.arange(j.size)
        best[k0 : k0 + step] = d[rows, j]
        pos[k0 : k0 + step] = keep[j] + t[rows, j]
    return best.reshape(shape), pos.reshape(shape)


@dataclass(frozen=True, eq=False)
class FlushRoads:
    """Roads that lie on the ground like the paving around them where they run through
    graded, paved ground (the aisles of a car park, ``carparks.grade_car_parks``), not
    level on their own profile with verges."""

    weights: Mapping[str, tuple[F64, F64]]
    """Edge ID -> (the edge's profile sample points, the weight at each): 1 where the
    road is part of the paved ground, 0 where it is an ordinary road."""
    junctions: Mapping[str, tuple[str, ...]]
    """Node ID -> the flush edges meeting there, for a junction of flush edges only."""

    def weight(self, owner: str, x: F64, y: F64) -> F64 | None:
        """The weight at points of the surface piece ``owner`` (an edge ID, or
        ``node:<id>`` for a junction fill), from the nearest sample of its edges; None
        for a piece that is level everywhere."""
        if owner.startswith("node:"):
            edges = self.junctions.get(owner[5:], ())
        else:
            edges = (owner,) if owner in self.weights else ()
        if not edges:
            return None
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        best = np.full(x.shape, np.inf)
        out = np.zeros(x.shape)
        for eid in edges:
            xy, w = self.weights[eid]
            d, pos = nearest_on_line(xy, x, y)
            nearer = d < best
            best[nearer] = d[nearer]
            out[nearer] = np.interp(pos[nearer], np.arange(len(w)), w)
        return out if (out > 0).any() else None


@dataclass(frozen=True, eq=False)
class EdgeProfile:
    """Centreline of one edge sampled every <= 2 m with its road height.

    ``xy[i]`` lies at arc length ``s[i]`` from the edge start; ``z[i]`` is the smoothed
    road surface height (before any mesh lift).
    """

    edge_id: str
    xy: F64
    s: F64
    z: F64
    kind: ProfileKind

    @property
    def length(self) -> float:
        return float(self.s[-1])

    def z_at(self, s: float | F64) -> F64:
        return np.asarray(np.interp(s, self.s, self.z), dtype=np.float64)


@dataclass(frozen=True, eq=False)
class GradeResult:
    heights: NDArray[np.float32]
    profiles: Mapping[str, EdgeProfile]
    """Edge ID -> profile, for every vehicle edge (sorted by ID)."""
    node_heights: Mapping[str, float]
    bridges: tuple[str, ...]
    unsupported_tunnels: tuple[str, ...]
    """Tunnel edges: not graded and not meshed; flagged for later work."""
    max_raise_m: float
    max_cut_m: float
    changed_cells: int
    spacing: float = 0.0
    origin: tuple[float, float] = (0.0, 0.0)
    clearance_m: float | None = None
    """When set, ``heights`` was also sunk so the terrain mesh lies at least this far
    below the road surface drawn with ``lift_m`` (see ``_roadsink``)."""
    lift_m: float | None = None
    max_sink_m: float = 0.0
    sunk_cells: int = 0
    separations: tuple[SeparationResult, ...] = ()
    crossings: tuple[tuple[float, float, float], ...] = ()
    """Level crossings from the pins: (x, y, radius) where the road meets a rail top and
    so cannot stay level across (``_roaddrape``: it follows the graded bed there)."""
    flush: FlushRoads | None = None
    """The roads that lie on a graded car park's ground (``carparks.grade_car_parks``):
    ``_roaddrape`` lays them on the ground there, with no verge."""

    @property
    def max_change_m(self) -> float:
        return max(self.max_raise_m, self.max_cut_m)


@dataclass(frozen=True)
class GridSpec:
    """``heights[row, col]`` is at ``(x0 + col * spacing, y0 + row * spacing)``."""

    spacing: float
    x0: float
    y0: float
    rows: int
    cols: int


def sample_bilinear(heights: NDArray[np.floating], spec: GridSpec, x: F64, y: F64) -> F64:
    """Bilinear ground height at points, clamped to the grid."""
    fx = np.clip((np.asarray(x) - spec.x0) / spec.spacing, 0.0, spec.cols - 1.0)
    fy = np.clip((np.asarray(y) - spec.y0) / spec.spacing, 0.0, spec.rows - 1.0)
    c = np.minimum(np.floor(fx).astype(np.int64), spec.cols - 2)
    r = np.minimum(np.floor(fy).astype(np.int64), spec.rows - 2)
    wx = fx - c
    wy = fy - r
    h = np.asarray(heights)
    if h.dtype != np.float64 and h.dtype.kind == "f":
        # The four corners widened after gathering (see ``sample_triangles``).
        a, b = h[r, c].astype(np.float64), h[r, c + 1].astype(np.float64)
        cc, d = h[r + 1, c].astype(np.float64), h[r + 1, c + 1].astype(np.float64)
    else:
        h = np.asarray(heights, dtype=np.float64)
        a, b, cc, d = h[r, c], h[r, c + 1], h[r + 1, c], h[r + 1, c + 1]
    south = a * (1 - wx) + b * wx
    north = cc * (1 - wx) + d * wx
    out: F64 = south * (1 - wy) + north * wy
    return out


def sample_triangles(heights: NDArray[np.floating], spec: GridSpec, x: F64, y: F64) -> F64:
    """Height of the terrain mesh as the real-terrain spike triangulates it: each cell
    (a = SW, b = SE, c = NW, d = NE) split along the SW-NE diagonal into (a, b, d) and
    (a, d, c)."""
    fx = clip((np.asarray(x) - spec.x0) / spec.spacing, 0.0, spec.cols - 1.0)
    fy = clip((np.asarray(y) - spec.y0) / spec.spacing, 0.0, spec.rows - 1.0)
    c = np.minimum(np.floor(fx).astype(np.int64), spec.cols - 2)
    r = np.minimum(np.floor(fy).astype(np.int64), spec.rows - 2)
    u = fx - c
    v = fy - r
    h = np.asarray(heights)
    if h.dtype != np.float64 and h.dtype.kind == "f":
        # A float32 grid: the four corners gathered first, then widened (exactly, as
        # widening the whole grid would), not a float64 copy of the grid per call.
        a, b = h[r, c].astype(np.float64), h[r, c + 1].astype(np.float64)
        cc, d = h[r + 1, c].astype(np.float64), h[r + 1, c + 1].astype(np.float64)
    else:
        h = np.asarray(heights, dtype=np.float64)
        a, b, cc, d = h[r, c], h[r, c + 1], h[r + 1, c], h[r + 1, c + 1]
    lower = a + u * (b - a) + v * (d - b)
    upper = a + v * (cc - a) + u * (d - cc)
    out: F64 = np.where(u >= v, lower, upper)
    return out


def densify(points: Sequence[tuple[float, float]], step: float) -> tuple[F64, F64]:
    """Polyline vertices plus evenly spaced points so no gap exceeds ``step``."""
    pts = np.asarray(points, dtype=np.float64)
    out = [pts[:1]]
    for a, b in itertools.pairwise(pts):
        n = max(1, math.ceil(float(np.hypot(*(b - a))) / step))
        t = np.arange(1, n + 1, dtype=np.float64)[:, None] / n
        out.append(a + (b - a) * t)
    xy = np.concatenate(out)
    seg = np.hypot(*np.diff(xy, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    return xy, s


def class_sigma(highway: str) -> float:
    return GRADE_SIGMA_M.get(highway, DEFAULT_SIGMA_M)


# --------------------------------------------------------------------------------------
# Strokes
# --------------------------------------------------------------------------------------

End = tuple[str, bool]
"""(edge id, at_start)."""


def outward(points: F64, s: F64, at_start: bool, reach: float) -> F64:
    """Unit direction from an edge end to the point ``reach`` along it."""
    length = float(s[-1])
    d = min(reach, length)
    if at_start:
        p0 = points[0]
        p1 = np.array([np.interp(d, s, points[:, 0]), np.interp(d, s, points[:, 1])])
    else:
        p0 = points[-1]
        p1 = np.array(
            [np.interp(length - d, s, points[:, 0]), np.interp(length - d, s, points[:, 1])]
        )
    v = p1 - p0
    n = float(np.hypot(*v))
    return np.asarray(v / n if n > 0 else np.array([1.0, 0.0]), dtype=np.float64)


def _pair_ends(
    graph: RoadGraph, edges: dict[str, RoadEdge], dense: dict[str, tuple[F64, F64]]
) -> dict[End, End]:
    at_node: dict[str, list[End]] = {}
    for eid in sorted(edges):
        e = edges[eid]
        at_node.setdefault(e.start, []).append((eid, True))
        at_node.setdefault(e.end, []).append((eid, False))
    partner: dict[End, End] = {}
    limit = math.cos(math.radians(STROKE_MAX_DEFLECT_DEG))
    for node_id in sorted(at_node):
        ends = at_node[node_id]
        if len(ends) < 2:
            continue
        dirs = {end: outward(*dense[end[0]], end[1], BRANCH_M) for end in ends}
        cands = []
        for i, a in enumerate(ends):
            for b in ends[i + 1 :]:
                straight = -float(np.dot(dirs[a], dirs[b]))
                if straight < limit:
                    continue
                same = edges[a[0]].highway == edges[b[0]].highway
                cands.append((0 if same else 1, -straight, a, b))
        cands.sort()
        for _, _, a, b in cands:
            if a in partner or b in partner:
                continue
            partner[a] = b
            partner[b] = a
    return partner


def build_strokes(
    graph: RoadGraph, edges: dict[str, RoadEdge], dense: dict[str, tuple[F64, F64]]
) -> list[list[tuple[str, bool]]]:
    """Chains of (edge id, forward) that continue each other through nodes."""
    partner = _pair_ends(graph, edges, dense)
    seen: set[str] = set()
    strokes: list[list[tuple[str, bool]]] = []
    for eid in sorted(edges):
        if eid in seen:
            continue
        seen.add(eid)
        chain: list[tuple[str, bool]] = [(eid, True)]
        # Extend past the tail (end of eid), then before the head (start of eid).
        tail: End = (eid, False)
        while (nxt := partner.get(tail)) is not None and nxt[0] not in seen:
            seen.add(nxt[0])
            forward = nxt[1]  # entering at its start means walking it forward
            chain.append((nxt[0], forward))
            tail = (nxt[0], not forward)
        head: End = (eid, True)
        while (prv := partner.get(head)) is not None and prv[0] not in seen:
            seen.add(prv[0])
            forward = not prv[1]  # we leave it at prv's end when walking forward
            chain.insert(0, (prv[0], forward))
            head = (prv[0], forward)
        strokes.append(chain)
    return strokes


# --------------------------------------------------------------------------------------
# Filters
# --------------------------------------------------------------------------------------


def median_filter(values: F64, window: int) -> F64:
    """Running median, window truncated at the ends."""
    if window <= 1 or values.size < 3:
        return values.copy()
    half = window // 2
    padded = np.concatenate([np.full(half, np.nan), values, np.full(half, np.nan)])
    view = np.lib.stride_tricks.sliding_window_view(padded, 2 * half + 1)
    out: F64 = np.nanmedian(view, axis=1)
    return out


def gaussian_filter(values: F64, sigma_samples: float) -> F64:
    """Gaussian smoothing, kernel truncated at 3 sigma and renormalised at the ends."""
    if sigma_samples <= 0 or values.size < 2:
        return values.copy()
    half = max(1, math.ceil(3.0 * sigma_samples))
    t = np.arange(-half, half + 1, dtype=np.float64)
    kernel = np.exp(-0.5 * (t / sigma_samples) ** 2)
    pad = np.zeros(half)
    num = np.convolve(np.concatenate([pad, values, pad]), kernel, mode="valid")
    den = np.convolve(np.concatenate([pad, np.ones_like(values), pad]), kernel, mode="valid")
    out: F64 = num / den
    return out


def limit_grade_change(
    z: F64,
    step: float,
    limit: float = GRADE_CHANGE_MAX,
    *,
    sigma_m: float = LIMIT_SIGMA_M,
    passes: int = LIMIT_PASSES,
    fixed: NDArray[np.bool_] | None = None,
) -> F64:
    """A profile sampled every ``step`` metres, smoothed further only where its grade
    changes faster than ``limit`` per metre. Each pass blends in a Gaussian-smoothed
    copy (sigma ``sigma_m``) with a weight that is 1 at the offending samples and fades
    out over one sigma, until no sample is over the limit or ``passes`` are done. The
    smoothing continues the profile past its ends by point reflection, so the ends keep
    their heights and the samples beside them follow (``_gaussian_odd``). Samples marked
    in ``fixed`` keep their heights (a landing at a junction)."""
    out = np.asarray(z, dtype=np.float64).copy()
    if out.size < 5 or step <= 0:
        return out
    sig = sigma_m / step
    for _ in range(passes):
        curv = np.abs(np.diff(out, 2)) / (step * step)
        over = np.zeros(out.size)
        over[1:-1] = curv > limit
        if not over.any():
            break
        weight = np.clip(gaussian_filter(over, sig) * 3.0, 0.0, 1.0)
        weight = np.maximum(weight, over)
        if fixed is not None:
            weight[fixed] = 0.0
        smooth = _gaussian_odd(out, sig)
        out = out + weight * (smooth - out)
    return out


def _gaussian_odd(values: F64, sigma_samples: float) -> F64:
    """Gaussian smoothing with the profile continued past its ends by point reflection
    (``2 z_end - z``), so a straight grade is kept as it is and each end keeps its own
    height. A kernel truncated and renormalised at the ends would pull the samples next
    to an end towards the inside of a steep climb while the end itself stays, which
    left a step of metres at the first sample (docs/spikes/22-junction-mouths.md)."""
    if sigma_samples <= 0 or values.size < 2:
        return values.copy()
    half = max(1, math.ceil(3.0 * sigma_samples))
    t = np.arange(-half, half + 1, dtype=np.float64)
    kernel = np.exp(-0.5 * (t / sigma_samples) ** 2)
    kernel /= kernel.sum()
    padded = np.pad(values, half, mode="reflect", reflect_type="odd")
    out: F64 = np.convolve(padded, kernel, mode="valid")
    return out


# --------------------------------------------------------------------------------------
# Grading
# --------------------------------------------------------------------------------------


def grade(
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    graph: RoadGraph,
    *,
    cover_cells: bool = True,
    separate_dz_m: float | None = SEPARATE_DZ_M,
    separations: Sequence[Separation] = (),
    lower_lift: float | None = None,
    pins: Sequence[tuple[str, float, float, float, float]] = (),
    align: bool = True,
) -> GradeResult:
    h0 = np.asarray(heights, dtype=np.float64)
    if h0.ndim != 2 or h0.shape[0] < 2 or h0.shape[1] < 2:
        raise ValueError(f"heights must be a 2-D grid of at least 2 x 2, got {h0.shape}")
    if not spacing > 0:
        raise ValueError(f"spacing must be positive: {spacing}")
    spec = GridSpec(float(spacing), float(origin[0]), float(origin[1]), h0.shape[0], h0.shape[1])
    widen = spacing * math.sqrt(2.0) if cover_cells else 0.0

    vehicle = {e.id: e for e in graph.edges if e.for_vehicles}
    dense = {eid: densify(e.points, PROFILE_STEP_M) for eid, e in vehicle.items()}
    graded = {eid: e for eid, e in vehicle.items() if not (e.bridge or e.tunnel)}

    # 1. Strokes over graded edges, smoothed along their length.
    smooth: dict[str, F64] = {}
    strokes = build_strokes(graph, graded, dense)
    for stroke in strokes:
        _smooth_stroke(stroke, graded, dense, h0, spec, smooth)

    # 2. One height per node, then a correction spread along each stroke.
    node_z, top = junction_heights(graph, graded, dense, smooth, strokes)
    profiles: dict[str, EdgeProfile] = {}
    corrected = correct_strokes(strokes, graded, dense, smooth, node_z, vehicle, top)
    for eid in sorted(graded):
        xy, s = dense[eid]
        profiles[eid] = EdgeProfile(eid, xy, s, corrected[eid], "graded")

    # 3. Bridges and tunnels: heights between their end nodes.
    structures = {eid: e for eid, e in vehicle.items() if e.bridge or e.tunnel}
    node_z.update(_structure_node_heights(structures, node_z, h0, spec, graph))
    for eid in sorted(structures):
        e = structures[eid]
        xy, s = dense[eid]
        z0, z1 = node_z[e.start], node_z[e.end]
        kind: ProfileKind = "tunnel" if e.tunnel else "bridge"
        profiles[eid] = EdgeProfile(eid, xy, s, z0 + (z1 - z0) * (s / s[-1]), kind)

    # 3b. Grade separations: decks lifted (or roads beneath lowered) to their headroom,
    # with ramps along the network; the grid below then builds the embankments.
    solved: tuple[SeparationResult, ...] = ()
    if separations:
        from saearth.generate._roaddrape import DRAPE_LIFT_M
        from saearth.generate._roadmesh import DECK_DEPTH_M
        from saearth.generate.gradesep import solve_separations

        def ground(x: float, y: float) -> float:
            return float(sample_bilinear(h0, spec, np.array([x]), np.array([y]))[0])

        new_z, solved = solve_separations(
            graph,
            {eid: (p.xy, p.s, p.z) for eid, p in profiles.items()},
            separations,
            ground,
            lift=DRAPE_LIFT_M if lower_lift is None else lower_lift,
            deck_depth=DECK_DEPTH_M,
        )
        for eid in sorted(profiles):
            p = profiles[eid]
            profiles[eid] = EdgeProfile(eid, p.xy, p.s, new_z[eid], p.kind)
            e = vehicle[eid]
            node_z[e.start] = float(new_z[eid][0])
            node_z[e.end] = float(new_z[eid][-1])

    # 3b'. Carriageways that overlap a stronger road take its height there.
    if align:
        aligned = align_overlaps(graded, profiles)
        for eid in sorted(aligned):
            p = profiles[eid]
            profiles[eid] = EdgeProfile(eid, p.xy, p.s, aligned[eid], p.kind)

    # 3c. Pins: roads held at a given height where they cross something at grade (a
    # level crossing: the road surface meets the rail top), with ramps to the profile.
    if pins:
        from saearth.generate.gradesep import apply_pins

        pinned = apply_pins(graph, {eid: (p.xy, p.s, p.z) for eid, p in profiles.items()}, pins)
        for eid in sorted(profiles):
            p = profiles[eid]
            profiles[eid] = EdgeProfile(eid, p.xy, p.s, pinned[eid], p.kind)
            e = vehicle[eid]
            node_z[e.start] = float(pinned[eid][0])
            node_z[e.end] = float(pinned[eid][-1])

    # 4. The grid.
    new = _grade_grid(h0, spec, graded, structures, profiles, widen, separate_dz_m)
    diff = new - h0
    return GradeResult(
        heights=new.astype(np.float32),
        profiles=dict(sorted(profiles.items())),
        node_heights=dict(sorted(node_z.items())),
        bridges=tuple(sorted(eid for eid, e in structures.items() if e.bridge and not e.tunnel)),
        unsupported_tunnels=tuple(sorted(eid for eid, e in structures.items() if e.tunnel)),
        max_raise_m=float(max(diff.max(), 0.0)),
        max_cut_m=float(max(-diff.min(), 0.0)),
        changed_cells=int(np.count_nonzero(diff)),
        spacing=float(spacing),
        origin=(float(origin[0]), float(origin[1])),
        separations=solved,
        crossings=tuple(
            (float(x), float(y), float(flat) + CROSSING_REACH_M)
            for _, x, y, _, flat in sorted(pins)
        ),
    )


def _smooth_stroke(
    stroke: list[tuple[str, bool]],
    edges: dict[str, RoadEdge],
    dense: dict[str, tuple[F64, F64]],
    h0: F64,
    spec: GridSpec,
    out: dict[str, F64],
) -> None:
    parts_xy: list[F64] = []
    offsets: list[tuple[str, bool, float]] = []
    total = 0.0
    for i, (eid, forward) in enumerate(stroke):
        xy, s = dense[eid]
        xy_dir = xy if forward else xy[::-1]
        parts_xy.append(xy_dir if i == 0 else xy_dir[1:])
        offsets.append((eid, forward, total))
        total += float(s[-1])
    xy_all = np.concatenate(parts_xy)
    seg = np.hypot(*np.diff(xy_all, axis=0).T)
    s_all = np.concatenate([[0.0], np.cumsum(seg)])
    ground = sample_bilinear(h0, spec, xy_all[:, 0], xy_all[:, 1])
    n = max(2, math.ceil(s_all[-1] / PROFILE_STEP_M) + 1)
    u = np.linspace(0.0, float(s_all[-1]), n)
    step = float(u[1] - u[0]) if n > 1 else PROFILE_STEP_M
    gu = np.interp(u, s_all, ground)
    window = 2 * round(MEDIAN_M / step / 2) + 1
    sigma = max(class_sigma(edges[eid].highway) for eid, _ in stroke)
    zu = gaussian_filter(median_filter(gu, window), sigma / step)
    zu = limit_grade_change(zu, step)
    for eid, forward, start in offsets:
        _, s = dense[eid]
        length = float(s[-1])
        along = start + (s if forward else length - s)
        along = along * (float(s_all[-1]) / total) if total > 0 else along
        out[eid] = np.interp(along, u, zu)


JUNCTION_EASE_MIN_M = 12.0
"""Own choice: a road's height correction at a junction (its node height minus its own
smoothed height there) eases in over at least this length along its stroke."""
LANDING_CURVE_RATE = 0.05
"""Own choice: where a landing meets a climbing side street a vertical curve turns the
grade by at most this per metre (a kink of 10 % within two metres at most)..."""
LANDING_CURVE_MAX_M = 10.0
"""... over at most this length."""
LANDING_MARGIN_M = 1.0
"""A side road keeps the junction's height across the main road's carriageway and this
much beyond its kerb before it climbs (``correct_strokes``)."""
JUNCTION_EASE_BEND = GRADE_CHANGE_MAX / 2.0
"""... and long enough that the ease bends the profile by at most this per metre (half
the limit, so with the road's own bends it stays under the ride detector's 1 %)."""
JUNCTION_EASE_GRADE = 0.04
"""Own choice: ... and over a length long enough that the correction adds at most about
this grade (a smoothstep's steepest grade is 1.5 times the mean)."""


def _smoothstep(t: F64) -> F64:
    c = np.clip(t, 0.0, 1.0)
    out: F64 = c * c * (3.0 - 2.0 * c)
    return out


def ease_length(delta: float) -> float:
    """Length over which a junction height correction ``delta`` is eased in along a
    stroke: at least ``JUNCTION_EASE_MIN_M``, long enough for ``JUNCTION_EASE_GRADE``
    and for the smoothstep's grade change (6 delta / L^2) to stay within
    ``JUNCTION_EASE_BEND``."""
    a = abs(delta)
    return max(
        JUNCTION_EASE_MIN_M, a / JUNCTION_EASE_GRADE, math.sqrt(6.0 * a / JUNCTION_EASE_BEND)
    )


def _landing_curve(u: F64, z: F64, at: float, level: float, sign: float) -> F64:
    """A parabolic vertical curve centred on the end of a landing at ``at`` (the landing
    lies before it for ``sign`` 1, after it for -1): tangent to the level landing at its
    start, meeting the profile at its end, as long as ``LANDING_CURVE_RATE`` asks."""
    probe = at + sign * 2.0
    rise = float(np.interp(probe, u, z)) - level
    grade = abs(rise) / 2.0
    length = min(grade / LANDING_CURVE_RATE, LANDING_CURVE_MAX_M)
    if length < 0.5:
        return z
    half = length / 2.0
    end = at + sign * half
    z_end = float(np.interp(end, u, z))
    x = sign * (u - (at - sign * half))  # distance from the curve's start
    inside = (x >= 0.0) & (x <= length)
    out = z.copy()
    out[inside] = level + (z_end - level) * (x[inside] / length) ** 2
    return out


def _stroke_nodes(
    stroke: list[tuple[str, bool]],
    edges: Mapping[str, RoadEdge],
    dense: Mapping[str, tuple[F64, F64]],
) -> tuple[list[str], list[float]]:
    """The nodes a stroke walks through, in order, and their arc length along it."""
    nodes: list[str] = []
    pos: list[float] = []
    total = 0.0
    for i, (eid, forward) in enumerate(stroke):
        e = edges[eid]
        if i == 0:
            nodes.append(e.start if forward else e.end)
            pos.append(0.0)
        total += float(dense[eid][1][-1])
        nodes.append(e.end if forward else e.start)
        pos.append(total)
    return nodes, pos


def junction_heights(
    graph: RoadGraph,
    edges: Mapping[str, RoadEdge],
    dense: Mapping[str, tuple[F64, F64]],
    smooth: Mapping[str, F64],
    strokes: Sequence[list[tuple[str, bool]]],
) -> tuple[dict[str, float], dict[str, tuple[frozenset[int], float]]]:
    """One height per node of the graded edges, and per node where a stroke passes
    through: the strokes that set its height and the half width of their road.

    Where a stroke passes through a node, the strongest such stroke (class sigma, then
    width) keeps its own smoothed height there (several equally strong ones: their
    mean), so a main road is not bent at every side street that meets it; the side
    streets take its height. Elsewhere (a node where every road ends) the class-weighted
    mean of the smoothed end heights."""
    num: dict[str, float] = {}
    den: dict[str, float] = {}
    for eid in sorted(edges):
        e = edges[eid]
        w = class_sigma(e.highway)
        z = smooth[eid]
        for node_id, value in ((e.start, z[0]), (e.end, z[-1])):
            num[node_id] = num.get(node_id, 0.0) + w * float(value)
            den[node_id] = den.get(node_id, 0.0) + w
    node_z = {n: num[n] / den[n] for n in sorted(num)}
    through: dict[str, list[tuple[float, float, float, int]]] = {}
    for k, stroke in enumerate(strokes):
        for (a, fa), (b, _fb) in itertools.pairwise(stroke):
            ea, eb = edges[a], edges[b]
            node = ea.end if fa else ea.start
            za = float(smooth[a][-1] if fa else smooth[a][0])
            strength = max(class_sigma(ea.highway), class_sigma(eb.highway))
            width = max(ea.width_m, eb.width_m)
            through.setdefault(node, []).append((strength, width, za, k))
    top: dict[str, tuple[frozenset[int], float]] = {}
    for node in sorted(through):
        cands = through[node]
        best = max((c[0], c[1]) for c in cands)
        chosen = [c for c in cands if (c[0], c[1]) == best]
        node_z[node] = float(sum(c[2] for c in chosen) / len(chosen))
        top[node] = (frozenset(c[3] for c in chosen), best[1] / 2.0)
    return node_z, top


def correct_strokes(
    strokes: Sequence[list[tuple[str, bool]]],
    edges: Mapping[str, RoadEdge],
    dense: Mapping[str, tuple[F64, F64]],
    smooth: Mapping[str, F64],
    node_z: dict[str, float],
    vehicle: Mapping[str, RoadEdge],
    top: Mapping[str, tuple[frozenset[int], float]] | None = None,
) -> dict[str, F64]:
    """Each graded edge's profile: its smoothed heights plus a correction that meets
    the node heights. The correction is set at the nodes where a stroke meets other
    roads or ends, and spread along the stroke between them, eased in over
    ``ease_length`` from each (a smoothstep across the whole stretch where two are
    closer than their ease lengths), so a side street climbs from the main road's
    height over tens of metres, not over the few metres of a short first edge.

    A stroke that meets a stronger road passing through a node (``top``) keeps the
    node height across that road's carriageway (its half width plus ``LANDING_MARGIN_M``)
    before it starts to climb: a landing, so the side road does not start its climb in
    the middle of the main road. Nodes inside a stroke where nothing else meets (degree
    2) take the corrected height (``node_z`` is updated)."""
    degree: dict[str, int] = {}
    for e in vehicle.values():
        degree[e.start] = degree.get(e.start, 0) + 1
        degree[e.end] = degree.get(e.end, 0) + 1
    top = top or {}
    out: dict[str, F64] = {}
    for index, stroke in enumerate(strokes):
        nodes, pos = _stroke_nodes(stroke, edges, dense)
        m = len(stroke)
        # The stroke's own smoothed heights as one function of arc length.
        s_parts: list[F64] = []
        z_parts: list[F64] = []
        for k, (eid, fwd) in enumerate(stroke):
            _, s = dense[eid]
            length = float(s[-1])
            along = pos[k] + (s if fwd else length - s)
            zz = smooth[eid]
            if not fwd:
                along, zz = along[::-1], zz[::-1]
            s_parts.append(along)
            z_parts.append(zz)
        s_all = np.concatenate(s_parts)
        z_all = np.concatenate(z_parts)
        order = np.argsort(s_all, kind="stable")
        s_all, z_all = s_all[order], z_all[order]

        def own(s: F64, s_all: F64 = s_all, z_all: F64 = z_all) -> F64:
            out_: F64 = np.interp(s, s_all, z_all)
            return out_

        fixed = [k for k in range(m + 1) if k in (0, m) or degree.get(nodes[k], 0) != 2]
        land = {}
        for k in fixed:
            t = top.get(nodes[k])
            land[k] = t[1] + LANDING_MARGIN_M if t is not None and index not in t[0] else 0.0

        def corr(
            s: F64,
            fixed: list[int] = fixed,
            land: dict[int, float] = land,
            pos: list[float] = pos,
            nodes: list[str] = nodes,
        ) -> F64:
            c = np.zeros_like(s)
            for a, b in itertools.pairwise(fixed):
                sa, sb = pos[a], pos[b]
                m_ab = (s >= sa - 1e-9) & (s <= sb + 1e-9)
                if not m_ab.any():
                    continue
                t = s[m_ab]
                za, zb = node_z[nodes[a]], node_z[nodes[b]]
                la, lb = land[a], land[b]
                span = sb - sa
                if la + lb >= span - 1e-6:
                    # No room for both landings: straight from one node height to the other.
                    u = (t - sa) / span if span > 1e-9 else np.zeros_like(t)
                    c[m_ab] = za + (zb - za) * _smoothstep(u) - own(t)
                    continue
                ea, eb = sa + la, sb - lb
                da = za - float(own(np.array([ea]))[0])
                db = zb - float(own(np.array([eb]))[0])
                # On a fine grid: level on the landings, the eased profile between them,
                # and a vertical curve where a landing meets the climb.
                inner = eb - ea
                u = np.linspace(sa, sb, max(2, math.ceil(span / 0.5) + 1))
                lea, leb = ease_length(da), ease_length(db)
                if lea + leb <= inner:
                    base = da * (1.0 - _smoothstep((u - ea) / lea)) + db * (
                        1.0 - _smoothstep((eb - u) / leb)
                    )
                else:
                    base = da + (db - da) * _smoothstep((u - ea) / inner)
                total = np.where(u <= ea, za, np.where(u >= eb, zb, own(u) + base))
                if la > 0.0:
                    total = _landing_curve(u, total, ea, za, 1.0)
                if lb > 0.0:
                    total = _landing_curve(u, total, eb, zb, -1.0)
                c[m_ab] = np.interp(t, u, total) - own(t)
            return c

        # The corrected profile on a regular grid per stretch between fixed nodes.
        grid_s: list[F64] = []
        grid_z: list[F64] = []
        for a, b in itertools.pairwise(fixed):
            sa, sb = pos[a], pos[b]
            n = max(2, math.ceil((sb - sa) / (PROFILE_STEP_M / 2.0)) + 1)
            u = np.linspace(sa, sb, n)
            zu = own(u) + corr(u)
            grid_s.append(u if not grid_s else u[1:])
            grid_z.append(zu if not grid_z else zu[1:])
        gs = np.concatenate(grid_s)
        gz = np.concatenate(grid_z)

        def final(s: F64, gs: F64 = gs, gz: F64 = gz) -> F64:
            out_: F64 = np.interp(s, gs, gz)
            return out_

        for k in range(1, m):
            if k not in land:
                node_z[nodes[k]] = float(final(np.array([pos[k]]))[0])
        for k, (eid, fwd) in enumerate(stroke):
            _, s = dense[eid]
            length = float(s[-1])
            along = pos[k] + (s if fwd else length - s)
            z = final(along)
            e = edges[eid]
            z[0] = node_z[e.start]
            z[-1] = node_z[e.end]
            out[eid] = z
    return out


def _road_strength(edge: RoadEdge) -> tuple[float, bool, float, str]:
    """Which of two overlapping roads keeps its height: the higher class (by its
    smoothing sigma), then a main road over its link, then the wider, then the larger
    ID (a fixed order)."""
    return (class_sigma(edge.highway), not edge.highway.endswith("_link"), edge.width_m, edge.id)


def align_overlaps(
    edges: Mapping[str, RoadEdge],
    profiles: Mapping[str, EdgeProfile],
    *,
    fade_m: float = OVERLAP_FADE_M,
    max_dz: float = OVERLAP_MAX_DZ_M,
    max_angle_deg: float = OVERLAP_MAX_ANGLE_DEG,
    sigma_m: float = OVERLAP_SIGMA_M,
    taper_m: float = OVERLAP_TAPER_M,
) -> dict[str, F64]:
    """New heights for graded edges that run alongside a stronger graded edge with
    their carriageways overlapping or less than ``fade_m`` apart. At each profile sample
    the weaker road's correction is ``w * (z_strong - z_weak)`` towards the nearest
    sample of the strongest such road, with ``w`` 1 where the carriageways overlap and
    0 at ``fade_m`` apart; corrections are smoothed (``sigma_m``) and fade to 0 over
    ``taper_m`` at both ends. Roads are done strongest first, so a road follows the
    already aligned height of the one beside it. Only edges that change are returned."""
    ids = sorted(
        (eid for eid in edges if eid in profiles and profiles[eid].kind == "graded"),
        key=lambda eid: _road_strength(edges[eid]),
        reverse=True,
    )
    if len(ids) < 2:
        return {}
    order = {eid: k for k, eid in enumerate(ids)}  # 0 = strongest
    z_flat = np.concatenate([profiles[eid].z for eid in ids]).astype(np.float64)
    xy_all = np.concatenate([profiles[eid].xy for eid in ids])
    owner = np.concatenate(
        [np.full(profiles[eid].s.size, order[eid], dtype=np.int64) for eid in ids]
    )
    start = np.concatenate([[0], np.cumsum([profiles[eid].s.size for eid in ids])])
    tangents = []
    for eid in ids:
        d = np.gradient(profiles[eid].xy, axis=0)
        n = np.hypot(d[:, 0], d[:, 1])
        n[n == 0] = 1.0
        tangents.append(d / n[:, None])
    tan_all = np.concatenate(tangents)
    start_xy = np.array([profiles[eid].xy[0] for eid in ids])
    end_xy = np.array([profiles[eid].xy[-1] for eid in ids])
    start_tan = np.array([tg[0] for tg in tangents])
    end_tan = np.array([tg[-1] for tg in tangents])
    half = np.array([edges[eid].width_m / 2.0 for eid in ids])
    reach_max = 2.0 * float(half.max()) + fade_m
    bin_m = max(reach_max, 4.0)
    bx = np.floor(xy_all[:, 0] / bin_m).astype(np.int64)
    by = np.floor(xy_all[:, 1] / bin_m).astype(np.int64)
    span = int(by.max() - by.min()) + 3
    y0 = int(by.min()) - 1
    keys = (bx - int(bx.min()) + 1) * span + (by - y0)
    x0 = int(bx.min()) - 1
    sort = np.argsort(keys, kind="stable")
    skeys = keys[sort]
    cos_min = math.cos(math.radians(max_angle_deg))
    out: dict[str, F64] = {}
    for eid in ids:
        k = order[eid]
        prof = profiles[eid]
        pts = prof.xy
        tan = tan_all[start[k] : start[k + 1]]
        px = np.floor(pts[:, 0] / bin_m).astype(np.int64)
        py = np.floor(pts[:, 1] / bin_m).astype(np.int64)
        parts_q: list[NDArray[np.int64]] = []
        parts_d: list[F64] = []
        parts_w: list[F64] = []
        parts_z: list[F64] = []
        for ddx in (-1, 0, 1):
            for ddy in (-1, 0, 1):
                key = (px + ddx - x0) * span + (py + ddy - y0)
                lo = np.searchsorted(skeys, key, side="left")
                hi = np.searchsorted(skeys, key, side="right")
                counts = hi - lo
                total = int(counts.sum())
                if total == 0:
                    continue
                q = np.repeat(np.arange(pts.shape[0]), counts)
                starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
                cand = sort[lo[q] + (np.arange(total) - np.repeat(starts, counts))]
                keep = owner[cand] < k
                keep &= np.abs(np.einsum("ij,ij->i", tan[q], tan_all[cand])) >= cos_min
                q, cand = q[keep], cand[keep]
                if q.size == 0:
                    continue
                rel = pts[q] - xy_all[cand]
                other = owner[cand]
                # A sample beyond the end of the other road continues it (a junction or a
                # joint), it does not run alongside.
                p_here = pts[q]
                past_end = np.einsum("ij,ij->i", p_here - end_xy[other], end_tan[other]) > 0.5
                before = np.einsum("ij,ij->i", p_here - start_xy[other], start_tan[other]) < -0.5
                beyond = past_end | before
                q, cand, rel, other = q[~beyond], cand[~beyond], rel[~beyond], other[~beyond]
                if q.size == 0:
                    continue
                dist = np.hypot(rel[:, 0], rel[:, 1])
                w = np.clip((half[k] + half[other] + fade_m - dist) / fade_m, 0.0, 1.0)
                zo = z_flat[cand]
                dz = zo - z_flat[start[k] + q]
                ok = (w > 0) & (np.abs(dz) <= max_dz)
                parts_q.append(q[ok])
                parts_d.append(dist[ok])
                parts_w.append(w[ok])
                parts_z.append(zo[ok])
        if not parts_q or sum(a.size for a in parts_q) == 0:
            continue
        aq = np.concatenate(parts_q)
        ad = np.concatenate(parts_d)
        pick = np.lexsort((ad, aq))
        first = np.ones(pick.size, dtype=bool)
        first[1:] = aq[pick][1:] != aq[pick][:-1]
        pick = pick[first]
        best_w = np.zeros(pts.shape[0])
        best_z = np.zeros(pts.shape[0])
        best_w[aq[pick]] = np.concatenate(parts_w)[pick]
        best_z[aq[pick]] = np.concatenate(parts_z)[pick]
        if not (best_w > 0).any():
            continue
        corr = best_w * (best_z - z_flat[start[k] : start[k + 1]])
        step = float(np.median(np.diff(prof.s))) if prof.s.size > 1 else PROFILE_STEP_M
        sig = sigma_m / max(step, 1e-6)
        num = gaussian_filter(corr, sig)
        den = gaussian_filter(best_w, sig)
        corr = np.where(den > 1e-6, num / np.maximum(den, 1e-6), 0.0) * np.clip(
            gaussian_filter(best_w, sig) * 2.0, 0.0, 1.0
        )
        length = float(prof.s[-1])
        taper = np.clip(np.minimum(prof.s, length - prof.s) / max(taper_m, 1e-6), 0.0, 1.0)
        corr = corr * taper * taper * (3.0 - 2.0 * taper)
        if np.abs(corr).max() < 1e-4:
            continue
        # The correction may bend the road by at most the grade-change limit.
        if length > 4 * PROFILE_STEP_M:
            n = math.ceil(length / PROFILE_STEP_M) + 1
            u = np.linspace(0.0, length, n)
            cu = limit_grade_change(
                np.interp(u, prof.s, corr), float(u[1] - u[0]), GRADE_CHANGE_MAX
            )
            corr = np.interp(prof.s, u, cu)
            corr[0] = corr[-1] = 0.0
        new_z = z_flat[start[k] : start[k + 1]] + corr
        z_flat[start[k] : start[k + 1]] = new_z
        out[eid] = new_z
    return out


def _structure_node_heights(
    structures: dict[str, RoadEdge],
    known: dict[str, float],
    h0: F64,
    spec: GridSpec,
    graph: RoadGraph,
) -> dict[str, float]:
    """Heights for nodes that only bridges or tunnels reach: each such node is the
    length-weighted mean of its neighbours along those edges (harmonic), anchored at
    nodes with a graded height. A chain with no anchor falls back to the ground."""
    unknown = sorted({n for e in structures.values() for n in (e.start, e.end)} - known.keys())
    if not unknown:
        return {}
    index = {n: i for i, n in enumerate(unknown)}
    size = len(unknown)
    a = np.zeros((size, size))
    b = np.zeros(size)
    eps = 1e-6
    for i, node_id in enumerate(unknown):
        node = graph.node(node_id)
        g = float(sample_bilinear(h0, spec, np.array([node.x]), np.array([node.y]))[0])
        a[i, i] += eps
        b[i] += eps * g
    for eid in sorted(structures):
        e = structures[eid]
        w = 1.0 / max(e.length, 1e-3)
        for u, v in ((e.start, e.end), (e.end, e.start)):
            if u not in index:
                continue
            i = index[u]
            a[i, i] += w
            if v in index:
                a[i, index[v]] -= w
            else:
                b[i] += w * known[v]
    z = np.linalg.solve(a, b)
    return {n: float(z[index[n]]) for n in unknown}


def _segments(
    profiles: Mapping[str, EdgeProfile], edge_ids: Sequence[str], step: float
) -> tuple[F64, F64, F64, F64, NDArray[np.int64]]:
    """Centreline pieces about ``step`` long: p0 (n,2), p1 (n,2), z0, z1, edge index."""
    p0s, p1s, z0s, z1s, idx = [], [], [], [], []
    for k, eid in enumerate(edge_ids):
        prof = profiles[eid]
        n = prof.s.size
        stride = max(1, round(step / PROFILE_STEP_M))
        keep = np.unique(np.concatenate([np.arange(0, n, stride), [n - 1]]))
        p0s.append(prof.xy[keep[:-1]])
        p1s.append(prof.xy[keep[1:]])
        z0s.append(prof.z[keep[:-1]])
        z1s.append(prof.z[keep[1:]])
        idx.append(np.full(keep.size - 1, k, dtype=np.int64))
    if not p0s:
        empty = np.zeros((0, 2))
        return empty, empty, np.zeros(0), np.zeros(0), np.zeros(0, dtype=np.int64)
    return (
        np.concatenate(p0s),
        np.concatenate(p1s),
        np.concatenate(z0s),
        np.concatenate(z1s),
        np.concatenate(idx),
    )


def _pairs(
    spec: GridSpec, p0: F64, p1: F64, reach: F64
) -> tuple[NDArray[np.int64], NDArray[np.int64], F64, F64]:
    """Every (segment, grid node) within each segment's reach box: segment index, flat
    node index, distance to the segment and the parameter t of the nearest point."""
    s = spec.spacing
    xmin = np.minimum(p0[:, 0], p1[:, 0]) - reach
    xmax = np.maximum(p0[:, 0], p1[:, 0]) + reach
    ymin = np.minimum(p0[:, 1], p1[:, 1]) - reach
    ymax = np.maximum(p0[:, 1], p1[:, 1]) + reach
    c0 = np.clip(np.ceil((xmin - spec.x0) / s), 0, spec.cols).astype(np.int64)
    c1 = np.clip(np.floor((xmax - spec.x0) / s), -1, spec.cols - 1).astype(np.int64)
    r0 = np.clip(np.ceil((ymin - spec.y0) / s), 0, spec.rows).astype(np.int64)
    r1 = np.clip(np.floor((ymax - spec.y0) / s), -1, spec.rows - 1).astype(np.int64)
    nc = np.maximum(c1 - c0 + 1, 0)
    nr = np.maximum(r1 - r0 + 1, 0)
    counts = nc * nr
    total = int(counts.sum())
    seg = np.repeat(np.arange(p0.shape[0], dtype=np.int64), counts)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]]) if counts.size else np.zeros(0, np.int64)
    local = np.arange(total, dtype=np.int64) - np.repeat(starts, counts)
    width = nc[seg]
    col = c0[seg] + local % np.maximum(width, 1)
    row = r0[seg] + local // np.maximum(width, 1)
    px = spec.x0 + col * s
    py = spec.y0 + row * s
    a = p0[seg]
    d = p1[seg] - a
    dd = np.einsum("ij,ij->i", d, d)
    t = np.where(
        dd > 0, ((px - a[:, 0]) * d[:, 0] + (py - a[:, 1]) * d[:, 1]) / np.where(dd > 0, dd, 1), 0
    )
    t = np.clip(t, 0.0, 1.0)
    dist = np.hypot(px - (a[:, 0] + t * d[:, 0]), py - (a[:, 1] + t * d[:, 1]))
    return seg, row * spec.cols + col, dist, t


def _nearest_per_node_edge(
    node: NDArray[np.int64], edge: NDArray[np.int64], dist: F64
) -> NDArray[np.int64]:
    """Indices of the nearest pair for each (node, edge)."""
    order = np.lexsort((dist, edge, node))
    n, e = node[order], edge[order]
    first = np.ones(order.size, dtype=bool)
    first[1:] = (n[1:] != n[:-1]) | (e[1:] != e[:-1])
    result: NDArray[np.int64] = order[first]
    return result


def _grade_grid(
    h0: F64,
    spec: GridSpec,
    graded: dict[str, RoadEdge],
    structures: dict[str, RoadEdge],
    profiles: Mapping[str, EdgeProfile],
    widen: float,
    separate_dz_m: float | None = SEPARATE_DZ_M,
) -> F64:
    flat = h0.ravel().copy()
    size = flat.size
    step = min(max(spec.spacing / 2.0, PROFILE_STEP_M), 10.0)

    # Graded roads.
    ids = sorted(graded)
    core = np.array([graded[i].width_m / 2.0 + SHOULDER_M + widen for i in ids])
    p0, p1, z0, z1, eidx = _segments(profiles, ids, step)
    if p0.shape[0] == 0:
        return h0.copy()
    seg, node, dist, t = _pairs(spec, p0, p1, core[eidx] + BATTER_MAX_M)
    sel = _nearest_per_node_edge(node, eidx[seg], dist)
    seg, node, dist, t = seg[sel], node[sel], dist[sel], t[sel]
    zr = z0[seg] + t * (z1[seg] - z0[seg])
    nearest_road = np.full(size, np.inf)
    np.minimum.at(nearest_road, node, dist)
    if separate_dz_m is not None and node.size:
        # The road whose carriageway edge is nearest owns the node; only roads whose
        # target agrees with its target blend in.
        e_of = eidx[seg]
        half = np.array([graded[i].width_m / 2.0 for i in ids])[e_of]
        order = np.lexsort((e_of, dist - half, node))
        first = np.ones(order.size, dtype=bool)
        first[1:] = node[order][1:] != node[order][:-1]
        owner_z = np.zeros(size)
        owner_z[node[order[first]]] = zr[order[first]]
        agree = np.abs(zr - owner_z[node]) <= separate_dz_m
        seg, node, dist, t, zr = seg[agree], node[agree], dist[agree], t[agree], zr[agree]
    rc = core[eidx[seg]]
    g = flat[node]
    run = np.clip(SLOPE_RUN * np.abs(zr - g), BATTER_MIN_M, BATTER_MAX_M)
    tt = np.clip((dist - rc) / run, 0.0, 1.0)
    influence = np.where(dist <= rc, 1.0, 1.0 - tt * tt * (3.0 - 2.0 * tt))
    weight = influence / (1.0 + (dist / BLEND_R_M) ** 2)
    strength = np.zeros(size)
    np.maximum.at(strength, node, influence)
    wsum = np.bincount(node, weights=weight, minlength=size)
    zsum = np.bincount(node, weights=weight * zr, minlength=size)

    # Bridges and tunnels protect the ground nearer to them than to any graded road.
    protected = np.zeros(size, dtype=bool)
    if structures:
        sids = sorted(structures)
        score = np.array([structures[i].width_m / 2.0 + SHOULDER_M + widen for i in sids])
        q0, q1, _, _, qidx = _segments(profiles, sids, step)
        qseg, qnode, qdist, _ = _pairs(spec, q0, q1, score[qidx] + BATTER_MAX_M)
        inside = qdist <= score[qidx[qseg]] + BATTER_MAX_M
        nearest_structure = np.full(size, np.inf)
        np.minimum.at(nearest_structure, qnode[inside], qdist[inside])
        protected = nearest_structure < nearest_road

    touch = (strength > 0) & (wsum > 0) & ~protected
    target = np.where(wsum > 0, zsum / np.where(wsum > 0, wsum, 1.0), flat)
    flat[touch] = flat[touch] + strength[touch] * (target[touch] - flat[touch])
    return flat.reshape(h0.shape)
