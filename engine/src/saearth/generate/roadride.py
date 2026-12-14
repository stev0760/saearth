"""How the built roads drive: cross-fall, grade, grade change and twist along every road.

A detector, not a generator. It measures the road surface as built (the triangles that
ship in the tile meshes, sampled from above like a vertical line test in the game) and
not the formula that made it, so a change to the drape is measured by the same rule
before and after.

Along every vehicle edge with a profile the centreline is sampled every ``step`` metres
(``RIDE_STEP_M``). At each station the top of the drawn surface is read at the centre
and at the outer wheel track on both sides (``wheel_offset``):

- **cross-fall**: (left - right) / (distance between them); the sideways tilt a car
  feels. Real roads are built with about 2 % camber and at most 6 to 8 % bank on curves.
- **grade**: the slope along the centreline, centred differences over two steps.
- **grade change per metre**: how fast the grade changes along the road (centred
  differences of the grade); a kink or a bump. A smooth vertical curve changes grade by
  well under 1 % per metre.
- **twist per metre**: how fast the cross-fall changes along the road; a surface that
  rocks a car from side to side.
- **edge step**: the drop from the road edge to what lies just outside it (another
  surface, else the ground): what a car meets when it drives off the road.

Samples near junction nodes (where the cross-section runs into the junction fill or the
other roads; between branches at an acute angle the fill reaches out to where their kerbs
meet) and samples whose cross-section finds no surface are left out. The worst
stretch of each edge is what ``analysis.detect_rough_roads`` lists in the findings.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

from saearth.generate import _terrain_native
from saearth.generate._roadgrade import EdgeProfile
from saearth.model.roadgraph import RoadEdge, RoadGraph

F64 = NDArray[np.float64]
HeightFn = Callable[[F64, F64], F64]


class TopFn(Protocol):
    """Height of the highest surface at points, at most ``below`` where given; NaN
    where there is none. Point by point: a point's answer does not depend on the other
    points asked with it (the measures below ask for the points of many edges at once)."""

    def __call__(self, x: F64, y: F64, below: F64 | None = None) -> F64: ...


class _Probes:
    """Points gathered from many edges for one point-by-point function (a ``TopFn`` with
    ``below``, or a ``HeightFn``), asked in one call; each caller takes back its own
    slice. The answers are those of one call per edge (the function works point by
    point), without the per-call cost."""

    def __init__(self) -> None:
        self.x: list[F64] = []
        self.y: list[F64] = []
        self.cap: list[F64] = []
        self.n = 0

    def add(self, x: F64, y: F64, cap: F64 | None = None) -> slice:
        x = np.asarray(x, dtype=np.float64).ravel()
        y = np.asarray(y, dtype=np.float64).ravel()
        self.x.append(x)
        self.y.append(y)
        if cap is not None:
            self.cap.append(np.broadcast_to(np.asarray(cap, dtype=np.float64).ravel(), x.shape))
        out = slice(self.n, self.n + x.size)
        self.n += x.size
        return out

    def top(self, fn: TopFn) -> F64:
        if self.n == 0:
            return np.zeros(0)
        return fn(np.concatenate(self.x), np.concatenate(self.y), np.concatenate(self.cap))

    def height(self, fn: HeightFn) -> F64:
        if self.n == 0:
            return np.zeros(0)
        return fn(np.concatenate(self.x), np.concatenate(self.y))


_EDGES_AT_ONCE = 2000
"""Edges whose probe points are asked for together (bounds the memory)."""


RIDE_STEP_M = 1.0
CROSSFALL_LIMIT = 0.05
"""Own choice: sideways tilt above this is listed (real roads: about 2 % camber, at most
6 to 8 % bank on curves; a level GTA street is 0)."""
GRADE_CHANGE_LIMIT = 0.01
"""Own choice: grade change above 1 % per metre (10 % within 10 m) is listed."""
TWIST_LIMIT = 0.01
"""Own choice: cross-fall changing by more than 1 % per metre is listed."""
EDGE_STEP_LIMIT_M = 0.3
"""Own choice: a drop of more than this off the road edge is a step a car feels."""
WHEEL_INSET_M = 0.5
"""The outer wheel track is this far inside the drawn edge, and at most
``WHEEL_REACH_M`` from the centreline (two lanes of 5.4 m spacing: 2.7 m to the lane
centre plus about 0.8 m to the wheel)."""
WHEEL_REACH_M = 3.5
JUNCTION_CLEAR_M = 2.0
"""Samples within the widest road at a junction node plus this are left out."""
JUNCTION_MAX_M = 40.0
"""The farthest a junction fill reaches (``_roadmesh.MAX_SETBACK_M``)."""
EDGE_PROBE_M = 0.5
"""The edge step compares the surface this far inside and outside the drawn edge."""
ABOVE_M = 1.5
"""Surfaces more than this above a road's own profile (a deck crossing over it) are not
its surface: the sampling starts there, like a line test from just above the car."""


# --------------------------------------------------------------------------------------
# Sampling the built surface from above
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class SurfaceSampler:
    """The highest non-vertical triangle above points, like a downward line test.

    Triangles are binned on a square grid of ``bin_m``; a query tests the triangles of
    its bin with barycentric coordinates."""

    tris: F64
    """(n, 3, 3) triangles, vertical ones already left out."""
    bin_m: float
    x0: float
    y0: float
    cols: int
    keys: NDArray[np.int64]
    """Sorted bin keys of (triangle, bin) pairs."""
    owner: NDArray[np.int64]
    """Triangle index of each pair, in the order of ``keys``."""

    def top(self, x: F64, y: F64, below: F64 | None = None) -> F64:
        """Surface height at the points; NaN where no triangle covers a point. With
        ``below``, triangles higher than it at a point are ignored there. The compiled
        lookup answers when it is installed (``_terrain_native``), the same numbers."""
        x = np.asarray(x, dtype=np.float64).ravel()
        y = np.asarray(y, dtype=np.float64).ravel()
        if self.tris.shape[0] and x.size:
            got = _terrain_native.surface_top(self, x, y, below)
            if got is not None:
                return got
        return _top_py(self, x, y, below)


def _top_py(s: SurfaceSampler, x: F64, y: F64, below: F64 | None = None) -> F64:
    """``SurfaceSampler.top`` in numpy: the reference."""
    x = np.asarray(x, dtype=np.float64).ravel()
    y = np.asarray(y, dtype=np.float64).ravel()
    out = np.full(x.size, np.nan)
    if s.tris.shape[0] == 0 or x.size == 0:
        return out
    col = np.floor((x - s.x0) / s.bin_m).astype(np.int64)
    row = np.floor((y - s.y0) / s.bin_m).astype(np.int64)
    inside = (col >= 0) & (col < s.cols) & (row >= 0) & (row < s.cols)
    key = np.where(inside, row * s.cols + col, -1)
    lo = np.searchsorted(s.keys, key, side="left")
    hi = np.searchsorted(s.keys, key, side="right")
    hi = np.where(inside, hi, lo)
    counts = hi - lo
    total = int(counts.sum())
    if total == 0:
        return out
    q = np.repeat(np.arange(x.size, dtype=np.int64), counts)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    pair = lo[q] + (np.arange(total, dtype=np.int64) - np.repeat(starts, counts))
    t = s.tris[s.owner[pair]]
    px, py = x[q], y[q]
    ax, ay = t[:, 0, 0], t[:, 0, 1]
    bx, by = t[:, 1, 0] - ax, t[:, 1, 1] - ay
    cx, cy = t[:, 2, 0] - ax, t[:, 2, 1] - ay
    det = bx * cy - by * cx
    safe = np.where(np.abs(det) > 1e-12, det, 1.0)
    dx, dy = px - ax, py - ay
    u = (dx * cy - dy * cx) / safe
    v = (bx * dy - by * dx) / safe
    eps = 1e-7
    hit = (np.abs(det) > 1e-12) & (u >= -eps) & (v >= -eps) & (u + v <= 1 + eps)
    z = t[:, 0, 2] + u * (t[:, 1, 2] - t[:, 0, 2]) + v * (t[:, 2, 2] - t[:, 0, 2])
    if below is not None:
        cap = np.broadcast_to(np.asarray(below, dtype=np.float64).ravel(), x.shape)
        hit &= z <= cap[q]
    z = np.where(hit, z, -np.inf)
    best = np.full(x.size, -np.inf)
    np.maximum.at(best, q, z)
    out = np.where(np.isfinite(best), best, np.nan)
    return out


def sampled(tris: F64, min_normal_z: float = 0.05) -> NDArray[np.bool_]:
    """Which of the (n, 3, 3) triangles ``surface_sampler`` keeps: those whose unit
    normal has a vertical part of at least ``min_normal_z``."""
    e1 = tris[:, 1] - tris[:, 0]
    e2 = tris[:, 2] - tris[:, 0]
    n = np.cross(e1, e2)
    length = np.linalg.norm(n, axis=1)
    keep: NDArray[np.bool_] = (length > 1e-12) & (
        np.abs(n[:, 2]) >= min_normal_z * np.maximum(length, 1e-12)
    )
    return keep


def surface_sampler(
    triangles: Iterable[F64], *, bin_m: float = 4.0, min_normal_z: float = 0.05
) -> SurfaceSampler:
    """A sampler over (n, 3, 3) triangle blocks; triangles whose unit normal has a
    vertical part below ``min_normal_z`` (skirts, retaining faces) are left out."""
    blocks = [np.asarray(b, dtype=np.float64).reshape(-1, 3, 3) for b in triangles]
    tris = np.concatenate(blocks) if blocks else np.zeros((0, 3, 3))
    if tris.shape[0]:
        tris = tris[sampled(tris, min_normal_z)]
    if tris.shape[0] == 0:
        empty = np.zeros(0, dtype=np.int64)
        return SurfaceSampler(tris, bin_m, 0.0, 0.0, 1, empty, empty)
    x0 = float(np.floor(tris[:, :, 0].min() / bin_m) * bin_m)
    y0 = float(np.floor(tris[:, :, 1].min() / bin_m) * bin_m)
    span = max(float(tris[:, :, 0].max()) - x0, float(tris[:, :, 1].max()) - y0)
    cols = math.floor(span / bin_m) + 1
    c0 = np.floor((tris[:, :, 0].min(axis=1) - x0) / bin_m).astype(np.int64)
    c1 = np.floor((tris[:, :, 0].max(axis=1) - x0) / bin_m).astype(np.int64)
    r0 = np.floor((tris[:, :, 1].min(axis=1) - y0) / bin_m).astype(np.int64)
    r1 = np.floor((tris[:, :, 1].max(axis=1) - y0) / bin_m).astype(np.int64)
    nc = c1 - c0 + 1
    nr = r1 - r0 + 1
    counts = nc * nr
    total = int(counts.sum())
    owner = np.repeat(np.arange(tris.shape[0], dtype=np.int64), counts)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    local = np.arange(total, dtype=np.int64) - np.repeat(starts, counts)
    col = c0[owner] + local % nc[owner]
    row = r0[owner] + local // nc[owner]
    keys = row * cols + col
    order = np.argsort(keys, kind="stable")
    return SurfaceSampler(tris, bin_m, x0, y0, cols, keys[order], owner[order])


# --------------------------------------------------------------------------------------
# Measuring
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class RideEdge:
    """Stations along one edge. Arrays have one value per station; ``valid`` marks the
    stations that count (away from junctions, surface found)."""

    edge_id: str
    highway: str
    s: F64
    xy: F64
    centre: F64
    crossfall: F64
    grade: F64
    grade_change: F64
    twist: F64
    edge_step: F64
    valid: NDArray[np.bool_]

    def worst(self) -> dict[str, tuple[float, int]]:
        """Largest absolute value of each measure over the valid stations and its index
        (-1 when there is none)."""
        out: dict[str, tuple[float, int]] = {}
        for name in ("crossfall", "grade", "grade_change", "twist", "edge_step"):
            v = np.abs(np.asarray(getattr(self, name)))
            v = np.where(self.valid & np.isfinite(v), v, -1.0)
            k = int(np.argmax(v)) if v.size else -1
            out[name] = (float(v[k]), k) if k >= 0 and v[k] >= 0 else (0.0, -1)
        return out


@dataclass(frozen=True)
class RideLimits:
    crossfall: float = CROSSFALL_LIMIT
    grade_change: float = GRADE_CHANGE_LIMIT
    twist: float = TWIST_LIMIT
    edge_step_m: float = EDGE_STEP_LIMIT_M


@dataclass(frozen=True, eq=False)
class RideReport:
    edges: Mapping[str, RideEdge]
    limits: RideLimits = field(default_factory=RideLimits)

    def values(self, name: str, *, near: tuple[float, float, float] | None = None) -> F64:
        """All valid absolute values of a measure, optionally only within ``near``
        (x, y, radius)."""
        parts: list[F64] = []
        for eid in sorted(self.edges):
            r = self.edges[eid]
            m = r.valid.copy()
            if near is not None:
                x, y, rad = near
                m &= np.hypot(r.xy[:, 0] - x, r.xy[:, 1] - y) <= rad
            v = np.abs(np.asarray(getattr(r, name)))[m]
            parts.append(v[np.isfinite(v)])
        return np.concatenate(parts) if parts else np.zeros(0)

    def summary(self, *, near: tuple[float, float, float] | None = None) -> dict[str, Any]:
        """Percentiles and shares over the limits, for the build note and spike reports."""
        lim = self.limits
        out: dict[str, Any] = {}
        for name, limit in (
            ("crossfall", lim.crossfall),
            ("grade", None),
            ("grade_change", lim.grade_change),
            ("twist", lim.twist),
            ("edge_step", lim.edge_step_m),
        ):
            v = self.values(name, near=near)
            if v.size == 0:
                out[name] = {"samples": 0}
                continue
            row: dict[str, Any] = {
                "samples": int(v.size),
                "p50": round(float(np.percentile(v, 50)), 4),
                "p90": round(float(np.percentile(v, 90)), 4),
                "p99": round(float(np.percentile(v, 99)), 4),
                "max": round(float(v.max()), 4),
            }
            if limit is not None:
                row["over_limit"] = round(float(np.mean(v > limit)), 5)
                row["over_2x"] = round(float(np.mean(v > 2 * limit)), 5)
            out[name] = row
        return out

    def rough_edges(self) -> list[tuple[str, dict[str, tuple[float, int]]]]:
        """Edges with any measure over its limit, with their worst values (sorted by
        edge ID)."""
        lim = self.limits
        out = []
        for eid in sorted(self.edges):
            w = self.edges[eid].worst()
            if (
                w["crossfall"][0] > lim.crossfall
                or w["grade_change"][0] > lim.grade_change
                or w["twist"][0] > lim.twist
                or w["edge_step"][0] > lim.edge_step_m
            ):
                out.append((eid, w))
        return out


def wheel_offset(edge: RoadEdge) -> float:
    """Distance of the outer wheel track from the centreline."""
    return max(min(edge.width_m / 2.0 - WHEEL_INSET_M, WHEEL_REACH_M), 0.5)


def _junction_radius(graph: RoadGraph) -> dict[str, float]:
    """Nodes where three or more vehicle edges meet: how far the junction fill reaches.
    That is the widest road there plus clearance, or, between two branches at an acute
    angle, where their kerbs meet (half the widest road over the tangent of half the
    angle, as the mesh sets its ribbons back), at most ``JUNCTION_MAX_M``."""
    count: dict[str, int] = {}
    width: dict[str, float] = {}
    dirs: dict[str, list[tuple[float, float]]] = {}
    for e in graph.edges:
        if not e.for_vehicles or len(e.points) < 2:
            continue
        for n, pts in ((e.start, e.points), (e.end, e.points[::-1])):
            count[n] = count.get(n, 0) + 1
            width[n] = max(width.get(n, 0.0), e.width_m)
            (x0, y0), (x1, y1) = pts[0], pts[1]
            d = math.hypot(x1 - x0, y1 - y0) or 1.0
            dirs.setdefault(n, []).append(((x1 - x0) / d, (y1 - y0) / d))
    out: dict[str, float] = {}
    for n in sorted(count):
        if count[n] < 3:
            continue
        reach = width[n] + JUNCTION_CLEAR_M
        ds = dirs[n]
        smallest = math.pi
        for i in range(len(ds)):
            for j in range(i + 1, len(ds)):
                dot = max(-1.0, min(1.0, ds[i][0] * ds[j][0] + ds[i][1] * ds[j][1]))
                smallest = min(smallest, math.acos(dot))
        if smallest > 1e-3:
            reach = max(reach, width[n] / 2.0 / math.tan(smallest / 2.0) + JUNCTION_CLEAR_M)
        out[n] = min(reach, JUNCTION_MAX_M)
    return out


def _centred(v: F64, s: F64) -> F64:
    """Centred differences dv/ds (one-sided at the ends)."""
    if v.size < 2:
        return np.zeros_like(v)
    out: F64 = np.gradient(v, s)
    return out


def measure_ride(
    graph: RoadGraph,
    profiles: Mapping[str, EdgeProfile],
    top: TopFn,
    ground: HeightFn | None = None,
    *,
    step: float = RIDE_STEP_M,
    limits: RideLimits | None = None,
) -> RideReport:
    """Measure every vehicle edge with a graded or bridge profile on the surface ``top``
    (NaN where there is none, as ``SurfaceSampler.top``; surfaces more than ``ABOVE_M``
    over the road's profile are skipped). ``ground`` (the terrain) is
    what lies outside the road where ``top`` finds nothing; without it the edge step is
    not measured."""
    radius = _junction_radius(graph)
    out: dict[str, RideEdge] = {}
    todo = []
    for e in sorted(graph.edges, key=lambda e: e.id):
        prof = profiles.get(e.id)
        if not e.for_vehicles or prof is None or prof.kind == "tunnel" or prof.length < 2 * step:
            continue
        todo.append((e, prof))
    for c0 in range(0, len(todo), _EDGES_AT_ONCE):
        chunk = todo[c0 : c0 + _EDGES_AT_ONCE]
        tops, grounds = _Probes(), _Probes()
        asked = []
        for e, prof in chunk:
            n = math.floor(prof.length / step) + 1
            s = np.linspace(0.0, (n - 1) * step, n)
            x = np.interp(s, prof.s, prof.xy[:, 0])
            y = np.interp(s, prof.s, prof.xy[:, 1])
            tx = np.gradient(x, s)
            ty = np.gradient(y, s)
            norm = np.hypot(tx, ty)
            norm[norm == 0] = 1.0
            nx, ny = -ty / norm, tx / norm
            off = wheel_offset(e)
            cap = np.interp(s, prof.s, prof.z) + ABOVE_M
            at_c = tops.add(x, y, cap)
            at_l = tops.add(x + nx * off, y + ny * off, cap)
            at_r = tops.add(x - nx * off, y - ny * off, cap)
            sides = []
            if ground is not None and prof.kind != "bridge":
                # A deck edge stands over what it spans by design (no railings yet).
                reach = e.width_m / 2.0
                for sgn in (1.0, -1.0):
                    ix = x + sgn * nx * (reach - EDGE_PROBE_M)
                    iy = y + sgn * ny * (reach - EDGE_PROBE_M)
                    ox = x + sgn * nx * (reach + EDGE_PROBE_M)
                    oy = y + sgn * ny * (reach + EDGE_PROBE_M)
                    sides.append(
                        (tops.add(ix, iy, cap), tops.add(ox, oy, cap), grounds.add(ox, oy))
                    )
            asked.append((n, s, x, y, off, at_c, at_l, at_r, sides))
        tz = tops.top(top)
        gz = grounds.height(ground) if grounds.n and ground is not None else np.zeros(0)
        for (e, _prof), (n, s, x, y, off, at_c, at_l, at_r, sides) in zip(
            chunk, asked, strict=True
        ):
            zc, zl, zr = tz[at_c].copy(), tz[at_l], tz[at_r]
            crossfall = (zl - zr) / (2.0 * off)
            grade = _centred(zc, s)
            grade_change = _centred(grade, s)
            twist = _centred(crossfall, s)
            edge_step = np.full(n, np.nan)
            if sides:
                steps = []
                for at_i, at_o, at_g in sides:
                    inner = tz[at_i]
                    outer = tz[at_o]
                    g = gz[at_g]
                    outer = np.where(np.isfinite(outer), np.maximum(outer, g), g)
                    steps.append(np.maximum(inner - outer, 0.0))
                edge_step = np.fmax(steps[0], steps[1])
            valid = np.isfinite(zc) & np.isfinite(zl) & np.isfinite(zr)
            # Differences reach two stations either side.
            bad = ~valid
            for k in (1, 2):
                bad[k:] |= ~valid[:-k]
                bad[:-k] |= ~valid[k:]
            valid = ~bad
            for node_id in (e.start, e.end):
                r = radius.get(node_id)
                if r is None:
                    continue
                node = graph.node(node_id)
                valid &= np.hypot(x - node.x, y - node.y) > r
            out[e.id] = RideEdge(
                e.id,
                e.highway,
                s,
                np.column_stack([x, y]),
                zc,
                crossfall,
                grade,
                grade_change,
                twist,
                edge_step,
                valid,
            )
    return RideReport(out, limits or RideLimits())


def spot_table(
    report: RideReport, spots: Mapping[str, tuple[float, float]], radius: float = 40.0
) -> dict[str, dict[str, Any]]:
    """The largest value of each measure within ``radius`` of named points."""
    out: dict[str, dict[str, Any]] = {}
    for name in sorted(spots):
        x, y = spots[name]
        row: dict[str, Any] = {}
        for measure in ("crossfall", "grade", "grade_change", "twist", "edge_step"):
            v = report.values(measure, near=(x, y, radius))
            row[measure] = round(float(v.max()), 4) if v.size else None
            if measure != "grade" and v.size:
                row[measure + "_p90"] = round(float(np.percentile(v, 90)), 4)
        out[name] = row
    return out


# --------------------------------------------------------------------------------------
# Junction mouths (docs/spikes/22-junction-mouths.md)
# --------------------------------------------------------------------------------------

MOUTH_STEP_M = 0.25
"""Junction mouths are walked in steps of this length (a quarter of a wheel)."""
MOUTH_STEP_LIMIT_M = 0.10
"""Own choice: a height jump of more than this between two samples a quarter metre apart
on the drivable surface of a junction mouth is a lip a car feels (a kerb is 0.1 to
0.15 m; a 1 in 2 verge falls 0.125 m in a quarter metre but is never counted as a
step, see ``measure_mouths``)."""
MOUTH_BEYOND_M = 8.0
"""The walk runs this far beyond the junction fill along the branch."""
MOUTH_RAMP_M = 1.5
"""The mouth ramp is the steepest grade over this length along the branch centreline."""


@dataclass(frozen=True)
class Mouth:
    """One branch of a junction, walked from the node outward."""

    node: str
    edge_id: str
    highway: str
    step_m: float
    """Largest lip on the walk (0 when none)."""
    x: float
    y: float
    """Where the largest lip is."""
    ramp: float
    """Steepest grade over ``MOUTH_RAMP_M`` along the centreline on the road surface."""


@dataclass(frozen=True, eq=False)
class MouthReport:
    mouths: tuple[Mouth, ...]
    limit_m: float = MOUTH_STEP_LIMIT_M

    def over(self, limit: float | None = None) -> list[Mouth]:
        lim = self.limit_m if limit is None else limit
        return [m for m in self.mouths if m.step_m > lim]

    def summary(self) -> dict[str, Any]:
        steps = np.array([m.step_m for m in self.mouths]) if self.mouths else np.zeros(0)
        ramps = np.array([m.ramp for m in self.mouths]) if self.mouths else np.zeros(0)
        return {
            "mouths": len(self.mouths),
            "limit_m": self.limit_m,
            "over_limit": int(np.count_nonzero(steps > self.limit_m)),
            "over_0.2": int(np.count_nonzero(steps > 0.2)),
            "over_0.5": int(np.count_nonzero(steps > 0.5)),
            "step_p99": round(float(np.percentile(steps, 99)), 3) if steps.size else 0.0,
            "ramp_over_15%": int(np.count_nonzero(ramps > 0.15)),
            "ramp_over_25%": int(np.count_nonzero(ramps > 0.25)),
            "ramp_p99": round(float(np.percentile(ramps, 99)), 3) if ramps.size else 0.0,
        }


def measure_mouths(
    graph: RoadGraph,
    profiles: Mapping[str, EdgeProfile],
    road: TopFn,
    other: TopFn,
    ground: HeightFn,
    *,
    step: float = MOUTH_STEP_M,
    limit: float = MOUTH_STEP_LIMIT_M,
    extent: tuple[float, float] | None = None,
) -> MouthReport:
    """Walk every branch of every junction (three or more vehicle edges at a node) from
    the node out to ``MOUTH_BEYOND_M`` past the junction fill, along the centreline and
    the outer wheel tracks, sampling the surface a car meets every ``step``: the road
    surface ``road`` (carriageways and decks, NaN off them), else the highest of
    ``other`` (verges and the like) and the ground. A lip is a jump between two samples
    that are both on the road surface, or a rise from the road onto what lies beside it
    (a verge or wall standing over the carriageway). A drop off the road edge onto a
    lower verge is the ride detector's edge step, not a lip here. Samples within 2 m of
    the map edge (``extent``) are left out: the road ends there."""
    radius = _junction_radius(graph)
    out: list[Mouth] = []
    walks = []
    for e in sorted(graph.edges, key=lambda e: e.id):
        prof = profiles.get(e.id)
        if not e.for_vehicles or prof is None or prof.kind != "graded" or prof.length < step * 2:
            continue
        for node_id, at_start in ((e.start, True), (e.end, False)):
            r = radius.get(node_id)
            if r is None:
                continue
            walks.append((e, prof, node_id, at_start, r))
    for c0 in range(0, len(walks), _EDGES_AT_ONCE):
        chunk = walks[c0 : c0 + _EDGES_AT_ONCE]
        probes = _Probes()
        asked = []
        for e, prof, _node_id, at_start, r in chunk:
            off = wheel_offset(e)
            reach = min(r + MOUTH_BEYOND_M, prof.length)
            s = np.arange(0.0, reach + 1e-9, step)
            ss = s if at_start else prof.length - s
            x = np.interp(ss, prof.s, prof.xy[:, 0])
            y = np.interp(ss, prof.s, prof.xy[:, 1])
            tx, ty = np.gradient(x, s), np.gradient(y, s)
            norm = np.hypot(tx, ty)
            norm[norm == 0] = 1.0
            nx, ny = -ty / norm, tx / norm
            cap = np.interp(ss, prof.s, prof.z) + ABOVE_M
            tracks = []
            for o in (0.0, off, -off):
                px, py = x + nx * o, y + ny * o
                tracks.append((o, px, py, probes.add(px, py, cap)))
            asked.append((x, y, tracks))
        z_road = probes.top(road)
        z_other = probes.top(other)
        z_ground = probes.height(ground)
        for (e, _prof, node_id, _at_start, _r), (x, y, tracks) in zip(chunk, asked, strict=True):
            worst, wx, wy = 0.0, float(x[0]), float(y[0])
            ramp = 0.0
            for o, px, py, at in tracks:
                zr = z_road[at]
                zo = z_other[at]
                g = z_ground[at]
                beside = np.where(np.isfinite(zo), np.maximum(zo, g), g)
                on = np.isfinite(zr) & (zr >= beside - 0.02)
                z = np.where(on, zr, beside)
                d = np.diff(z)
                both = on[:-1] & on[1:]
                lip = np.where(both, np.abs(d), 0.0)
                rise_out = on[:-1] & ~on[1:]
                rise_in = ~on[:-1] & on[1:]
                lip = np.where(rise_out, np.maximum(d, 0.0), lip)
                lip = np.where(rise_in, np.maximum(-d, 0.0), lip)
                if extent is not None:
                    lo, hi = extent
                    inside = (
                        (np.minimum(px[:-1], px[1:]) > lo + 2.0)
                        & (np.maximum(px[:-1], px[1:]) < hi - 2.0)
                        & (np.minimum(py[:-1], py[1:]) > lo + 2.0)
                        & (np.maximum(py[:-1], py[1:]) < hi - 2.0)
                    )
                    lip = np.where(inside, lip, 0.0)
                if lip.size:
                    k = int(np.argmax(lip))
                    if float(lip[k]) > worst:
                        worst, wx, wy = float(lip[k]), float(px[k]), float(py[k])
                if o == 0.0:
                    n = max(1, round(MOUTH_RAMP_M / step))
                    if z.size > n:
                        ok = on[n:] & on[:-n]
                        g_ = np.abs(z[n:] - z[:-n]) / (n * step)
                        if ok.any():
                            ramp = float(g_[ok].max())
            out.append(Mouth(node_id, e.id, e.highway, round(worst, 4), wx, wy, round(ramp, 4)))
    return MouthReport(tuple(out), limit)


class _Meshes(Protocol):
    @property
    def tiles(self) -> Mapping[int, Any]: ...
    @property
    def decks(self) -> Mapping[int, Any]: ...
    @property
    def look_names(self) -> tuple[str, ...]: ...


def mouth_samplers(meshes: _Meshes) -> tuple[SurfaceSampler, SurfaceSampler]:
    """(road, other) samplers of built road meshes (``roads.RoadMeshes``): the
    carriageways, junction fills and decks; and the verges beside them."""
    from saearth.generate.roadlook import SKIRT_LOOK, VERGE_LOOK

    names = meshes.look_names
    verge = {i for i, n in enumerate(names) if n == VERGE_LOOK}
    skirt = {i for i, n in enumerate(names) if n == SKIRT_LOOK}
    road_blocks: list[F64] = []
    other_blocks: list[F64] = []
    for part in (*meshes.tiles.values(), *meshes.decks.values()):
        tri = part.positions[part.triangles]
        looks = part.face_looks()
        is_verge = np.array([int(k) in verge for k in looks], dtype=bool)
        is_skirt = np.array([int(k) in skirt for k in looks], dtype=bool)
        road_blocks.append(tri[~is_verge & ~is_skirt])
        other_blocks.append(tri[is_verge])
    return surface_sampler(road_blocks), surface_sampler(other_blocks)
