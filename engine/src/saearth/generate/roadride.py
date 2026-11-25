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

from saearth.generate._roadgrade import EdgeProfile
from saearth.model.roadgraph import RoadEdge, RoadGraph

F64 = NDArray[np.float64]
HeightFn = Callable[[F64, F64], F64]


class TopFn(Protocol):
    """Height of the highest surface at points, at most ``below`` where given; NaN
    where there is none."""

    def __call__(self, x: F64, y: F64, below: F64 | None = None) -> F64: ...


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
        ``below``, triangles higher than it at a point are ignored there."""
        x = np.asarray(x, dtype=np.float64).ravel()
        y = np.asarray(y, dtype=np.float64).ravel()
        out = np.full(x.size, np.nan)
        if self.tris.shape[0] == 0 or x.size == 0:
            return out
        col = np.floor((x - self.x0) / self.bin_m).astype(np.int64)
        row = np.floor((y - self.y0) / self.bin_m).astype(np.int64)
        inside = (col >= 0) & (col < self.cols) & (row >= 0) & (row < self.cols)
        key = np.where(inside, row * self.cols + col, -1)
        lo = np.searchsorted(self.keys, key, side="left")
        hi = np.searchsorted(self.keys, key, side="right")
        hi = np.where(inside, hi, lo)
        counts = hi - lo
        total = int(counts.sum())
        if total == 0:
            return out
        q = np.repeat(np.arange(x.size, dtype=np.int64), counts)
        starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
        pair = lo[q] + (np.arange(total, dtype=np.int64) - np.repeat(starts, counts))
        t = self.tris[self.owner[pair]]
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


def surface_sampler(
    triangles: Iterable[F64], *, bin_m: float = 4.0, min_normal_z: float = 0.05
) -> SurfaceSampler:
    """A sampler over (n, 3, 3) triangle blocks; triangles whose unit normal has a
    vertical part below ``min_normal_z`` (skirts, retaining faces) are left out."""
    blocks = [np.asarray(b, dtype=np.float64).reshape(-1, 3, 3) for b in triangles]
    tris = np.concatenate(blocks) if blocks else np.zeros((0, 3, 3))
    if tris.shape[0]:
        e1 = tris[:, 1] - tris[:, 0]
        e2 = tris[:, 2] - tris[:, 0]
        n = np.cross(e1, e2)
        length = np.linalg.norm(n, axis=1)
        keep = (length > 1e-12) & (np.abs(n[:, 2]) >= min_normal_z * np.maximum(length, 1e-12))
        tris = tris[keep]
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
    for e in sorted(graph.edges, key=lambda e: e.id):
        prof = profiles.get(e.id)
        if not e.for_vehicles or prof is None or prof.kind == "tunnel" or prof.length < 2 * step:
            continue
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
        zc = top(x, y, cap)
        zl = top(x + nx * off, y + ny * off, cap)
        zr = top(x - nx * off, y - ny * off, cap)
        crossfall = (zl - zr) / (2.0 * off)
        grade = _centred(zc, s)
        grade_change = _centred(grade, s)
        twist = _centred(crossfall, s)
        edge_step = np.full(n, np.nan)
        if ground is not None and prof.kind != "bridge":
            # A deck edge stands over what it spans by design (no railings yet).
            reach = e.width_m / 2.0
            steps = []
            for sgn in (1.0, -1.0):
                ix = x + sgn * nx * (reach - EDGE_PROBE_M)
                iy = y + sgn * ny * (reach - EDGE_PROBE_M)
                ox = x + sgn * nx * (reach + EDGE_PROBE_M)
                oy = y + sgn * ny * (reach + EDGE_PROBE_M)
                inner = top(ix, iy, cap)
                outer = top(ox, oy, cap)
                g = ground(ox, oy)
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
