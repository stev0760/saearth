"""Airfield surface: runways, taxiways, aprons and helipads as flat ground.

Input is the parking stage's ``AirfieldSurface`` (``parking.airfield_surface``): strips
(centre line, width, surface) and areas (rings, surface) from the map data. Any
aerodrome in the data is treated the same way; nothing here knows a particular one.
Output is plain data and meshes; no game file is written (rule 6).

Grading (``grade_airfield``), on the height grid after the roads are graded:

1. Runways get a straight profile between the median terrain over their two ends
   (``RUNWAY_END_M`` of the line at each end), so the strip is one even slope.
2. Areas (aprons, helipads, runways mapped as areas) get one level each: the runway's
   height where a runway runs into the area, else the median terrain at the grid nodes
   inside it.
3. Taxiways follow the terrain smoothed over ``TAXIWAY_SMOOTH_M`` along their line,
   pinned to the runway or area level wherever they run onto one; the pin fades out
   over ``PIN_FADE_M`` so they meet without a step.
4. Every grid node within a feature's core (half width plus ``SHOULDER_M`` plus one
   cell diagonal, so every terrain cell the surface touches has all its corners on the
   target, as the road grading does) takes the target; runways win over areas, areas
   over taxiways. Beyond the core the grid blends back to the ground over
   ``BLEND_M``.

The airfield wins over roads: run it after ``roads.grade_terrain``. A road crossing a
strip then drapes onto the airfield level. Run it before ``roads.grade_terrain`` as
well to let the roads' profiles see the level (the second run then changes little).

Meshes (``airfield_meshes``): paved strips and areas (surface None or one of
``PAVED_SURFACES``) get a surface draped on the terrain exactly like a road
(``_roaddrape``), road coloured with no markings or kerbs; collision gets the road
surface. Grass and other unpaved strips are graded only, keeping the ground's own
surface type. No strip is ever a road edge: no traffic paths, no lamps, no signals.

``keep_out_lines`` gives every strip and area as (polyline, half width) pieces for the
keep-out indexes of the props, buildings and parking stages; ``paved_rings`` gives
polygons for the ground-surface layers.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from saearth.generate import _roaddrape, _roadmesh
from saearth.generate._buildgeom import triangulate
from saearth.generate._propfeatures import distance_to_rings, points_inside
from saearth.generate._roadgrade import GridSpec, densify, sample_triangles
from saearth.generate._roadmesh import RoadTileMesh
from saearth.generate.parking import AirfieldSurface
from saearth.model.coords import CORE_HALF_M, TILE_M
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

__all__ = [
    "AirfieldGrade",
    "AirfieldMeshes",
    "AreaLevel",
    "StripLevel",
    "airfield_meshes",
    "grade_airfield",
    "is_paved",
    "keep_out_edges",
    "keep_out_graph",
    "keep_out_lines",
    "paved_rings",
]

F64 = NDArray[np.float64]

PROFILE_STEP_M = 2.0
RUNWAY_END_M = 60.0
"""Own choice: the end heights of a runway are the median ground over this much line."""
TAXIWAY_SMOOTH_M = 100.0
"""Own choice: moving average window for taxiway profiles."""
PIN_FADE_M = 60.0
"""Own choice: a taxiway's pin to a runway or apron level fades out over this length."""
SHOULDER_M = 1.0
BLEND_M = 15.0
"""Own choice, as the road batter: the grid returns to the ground over this distance."""
PAVED_SURFACES = frozenset({"asphalt", "concrete", "paved", "concrete:plates", "paving_stones"})
PAVED_COLOR = _roadmesh.CLASS_COLOR["primary"]
"""A paved airfield surface has the colour of a main road (no markings yet)."""


def is_paved(surface: str | None) -> bool:
    """Paved: no surface tag or a hard one. Grass, dirt, gravel ... are graded only."""
    return surface is None or surface in PAVED_SURFACES


@dataclass(frozen=True, eq=False)
class StripLevel:
    id: str
    kind: str
    paved: bool
    width_m: float
    xy: F64
    """Centre line every <= 2 m."""
    s: F64
    z: F64
    """Target height at each sample."""
    points: F64 = field(default_factory=lambda: np.zeros((0, 2)))
    """The centre line as mapped (its own vertices), for the surface mesh."""


@dataclass(frozen=True, eq=False)
class AreaLevel:
    id: str
    kind: str
    paved: bool
    rings: tuple[F64, ...]
    level: float
    source: str
    """``runway`` (level taken from a runway running into it) or ``ground`` (median)."""


@dataclass(frozen=True, eq=False)
class AirfieldGrade:
    heights: NDArray[np.float32]
    strips: tuple[StripLevel, ...]
    areas: tuple[AreaLevel, ...]
    spacing: float
    origin: tuple[float, float]
    changed_nodes: int = 0
    max_raise_m: float = 0.0
    max_cut_m: float = 0.0
    joints: tuple[tuple[str, str, float], ...] = ()
    """(taxiway, runway or area it meets, height step at the meeting before pinning)."""
    notes: tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        return not self.strips and not self.areas


def _profile_runway(h: NDArray[np.floating], spec: GridSpec, pts: F64) -> tuple[F64, F64, F64]:
    xy, s = densify([tuple(p) for p in pts], PROFILE_STEP_M)
    ground = sample_triangles(h, spec, xy[:, 0], xy[:, 1])
    length = float(s[-1])
    end = min(RUNWAY_END_M, length / 3) if length > 0 else 0.0
    za = float(np.median(ground[s <= end]))
    zb = float(np.median(ground[s >= length - end]))
    frac = s / length if length > 0 else np.zeros_like(s)
    z: F64 = za + (zb - za) * frac
    return xy, s, z


def _moving_average(values: F64, s: F64, window: float) -> F64:
    out = np.empty_like(values)
    half = window / 2
    lo = np.searchsorted(s, s - half, side="left")
    hi = np.searchsorted(s, s + half, side="right")
    csum = np.concatenate([[0.0], np.cumsum(values)])
    out[:] = (csum[hi] - csum[lo]) / np.maximum(hi - lo, 1)
    return out


def _near_line(xy: F64, x: F64, y: F64) -> tuple[F64, NDArray[np.int64], F64]:
    """Distance from each point to a densified polyline, the nearest sample index (the
    nearer end of the nearest segment) and the fractional sample position there."""
    best = np.full(x.shape, np.inf)
    idx = np.zeros(x.shape, dtype=np.int64)
    pos = np.zeros(x.shape)
    for i in range(len(xy) - 1):
        ax, ay = xy[i]
        dx, dy = xy[i + 1] - xy[i]
        dd = dx * dx + dy * dy
        if dd <= 0:
            continue
        t = np.clip(((x - ax) * dx + (y - ay) * dy) / dd, 0.0, 1.0)
        d = np.hypot(x - (ax + t * dx), y - (ay + t * dy))
        better = d < best
        best[better] = d[better]
        idx[better] = np.where(t[better] < 0.5, i, i + 1)
        pos[better] = i + t[better]
    return best, idx, pos


def grade_airfield(
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    surface: AirfieldSurface,
    *,
    blend_m: float = BLEND_M,
) -> AirfieldGrade:
    """The height grid with every strip and area of ``surface`` levelled (module
    docstring). ``heights[row, col]`` is at ``origin + (col, row) * spacing``."""
    h0 = np.asarray(heights, dtype=np.float64)
    spec = GridSpec(spacing, origin[0], origin[1], h0.shape[0], h0.shape[1])
    notes: list[str] = []
    runways = [st for st in surface.strips if st.kind == "runway" and len(st.points) >= 2]
    taxiways = [st for st in surface.strips if st.kind != "runway" and len(st.points) >= 2]
    strips: list[StripLevel] = []
    for st in sorted(runways, key=lambda q: q.id):
        xy, s, z = _profile_runway(h0, spec, st.points)
        strips.append(
            StripLevel(st.id, st.kind, is_paved(st.surface), st.width_m, xy, s, z, st.points)
        )
    run_levels = list(strips)

    areas: list[AreaLevel] = []
    for ar in sorted(surface.areas, key=lambda q: q.id):
        rings = tuple(np.asarray(r, dtype=np.float64) for r in ar.rings if len(r) >= 3)
        if not rings:
            continue
        level = None
        source = "ground"
        for rl in run_levels:
            inside = points_inside(rings, rl.xy[:, 0], rl.xy[:, 1])
            if inside.any():
                level = float(np.median(rl.z[inside]))
                source = "runway"
                break
        if level is None:
            allp = np.concatenate(rings)
            x0, y0 = allp.min(axis=0)
            x1, y1 = allp.max(axis=0)
            cols = np.arange(
                max(math.floor((x0 - origin[0]) / spacing), 0),
                min(math.ceil((x1 - origin[0]) / spacing), spec.cols - 1) + 1,
            )
            rows = np.arange(
                max(math.floor((y0 - origin[1]) / spacing), 0),
                min(math.ceil((y1 - origin[1]) / spacing), spec.rows - 1) + 1,
            )
            gx, gy = np.meshgrid(origin[0] + cols * spacing, origin[1] + rows * spacing)
            inside = points_inside(rings, gx.ravel(), gy.ravel())
            if inside.any():
                level = float(np.median(h0[np.ix_(rows, cols)].ravel()[inside]))
            else:
                cx, cy = allp.mean(axis=0)
                level = float(sample_triangles(h0, spec, np.array([cx]), np.array([cy]))[0])
        areas.append(AreaLevel(ar.id, ar.kind, is_paved(ar.surface), rings, level, source))

    joints: list[tuple[str, str, float]] = []
    for st in sorted(taxiways, key=lambda q: q.id):
        xy, s = densify([tuple(p) for p in st.points], PROFILE_STEP_M)
        ground = sample_triangles(h0, spec, xy[:, 0], xy[:, 1])
        z = _moving_average(ground, s, TAXIWAY_SMOOTH_M)
        pin = np.full(z.shape, np.nan)
        for rl in run_levels:
            d, k, _ = _near_line(rl.xy, xy[:, 0], xy[:, 1])
            on = d <= rl.width_m / 2
            if on.any():
                pin[on & np.isnan(pin)] = rl.z[k[on & np.isnan(pin)]]
                joints.append((st.id, rl.id, float(np.max(np.abs(z[on] - rl.z[k[on]])))))
        for al in areas:
            on = points_inside(al.rings, xy[:, 0], xy[:, 1]) & np.isnan(pin)
            if on.any():
                pin[on] = al.level
                joints.append((st.id, al.id, float(np.max(np.abs(z[on] - al.level)))))
        pinned = ~np.isnan(pin)
        if pinned.any():
            # Difference to the pin at the nearest pinned sample, fading with distance.
            ps = s[pinned]
            dz = (pin - z)[pinned]
            j = np.clip(np.searchsorted(ps, s), 0, len(ps) - 1)
            jm = np.clip(j - 1, 0, len(ps) - 1)
            use_prev = np.abs(s - ps[jm]) < np.abs(s - ps[j])
            near = np.where(use_prev, jm, j)
            dist = np.abs(s - ps[near])
            fade = np.clip(1.0 - dist / PIN_FADE_M, 0.0, 1.0)
            z = z + dz[near] * fade
            z[pinned] = pin[pinned]
        strips.append(
            StripLevel(st.id, st.kind, is_paved(st.surface), st.width_m, xy, s, z, st.points)
        )

    # Grid targets: (priority, distance beyond the core, target) per node; lower wins.
    diag = spacing * math.sqrt(2.0)
    n_rows, n_cols = h0.shape
    best_pri = np.full(h0.shape, 99, dtype=np.int64)
    best_out = np.full(h0.shape, np.inf)
    target = np.full(h0.shape, np.nan)
    blend_out = np.full(h0.shape, np.inf)
    blend_target = np.full(h0.shape, np.nan)

    def window(x0: float, y0: float, x1: float, y1: float) -> tuple[slice, slice, F64, F64]:
        pad = diag + SHOULDER_M + blend_m
        c0 = max(math.floor((x0 - pad - origin[0]) / spacing), 0)
        c1 = min(math.ceil((x1 + pad - origin[0]) / spacing), n_cols - 1)
        r0 = max(math.floor((y0 - pad - origin[1]) / spacing), 0)
        r1 = min(math.ceil((y1 + pad - origin[1]) / spacing), n_rows - 1)
        cs = np.arange(c0, c1 + 1)
        rs = np.arange(r0, r1 + 1)
        gx, gy = np.meshgrid(origin[0] + cs * spacing, origin[1] + rs * spacing)
        return slice(r0, r1 + 1), slice(c0, c1 + 1), gx, gy

    def claim(rs: slice, cs: slice, pri: int, out_d: F64, tz: F64) -> None:
        bp = best_pri[rs, cs]
        bo = best_out[rs, cs]
        core = out_d <= 0
        better = core & ((pri < bp) | ((pri == bp) & (out_d < bo)))
        bp[better] = pri
        bo[better] = out_d[better]
        target[rs, cs][better] = tz[better]
        bl = blend_out[rs, cs]
        soft = ~core & (out_d < blend_m) & (out_d < bl)
        bl[soft] = out_d[soft]
        blend_target[rs, cs][soft] = tz[soft]

    half_diag = diag / 2

    def beyond(gx: F64, gy: F64, dist: F64, cell_dist: F64, reach: float) -> F64:
        """Per node: <= 0 for the corners of every terrain cell the feature (grown by
        ``reach``) may touch (cell centre within ``reach`` plus half a diagonal), so
        those cells are flat on the target; else the distance beyond that reach."""
        touched = cell_dist <= reach + half_diag
        core = np.zeros(gx.shape, dtype=bool)
        core[:-1, :-1] |= touched
        core[1:, :-1] |= touched
        core[:-1, 1:] |= touched
        core[1:, 1:] |= touched
        far = np.maximum(dist - reach - half_diag, 1e-3)
        out: F64 = np.where(core, np.minimum(dist - reach - diag, 0.0), far)
        return out

    def centres(gx: F64, gy: F64) -> tuple[F64, F64]:
        return (gx[:-1, :-1] + spacing / 2).ravel(), (gy[:-1, :-1] + spacing / 2).ravel()

    priority = {"runway": 0, "area": 1, "taxiway": 2}
    for sl in strips:
        if len(sl.xy) < 2:
            continue
        x0, y0 = sl.xy.min(axis=0)
        x1, y1 = sl.xy.max(axis=0)
        rs, cs, gx, gy = window(x0, y0, x1, y1)
        if gx.shape[0] < 2 or gx.shape[1] < 2:
            continue
        d, _, at = _near_line(sl.xy, gx.ravel(), gy.ravel())
        cx, cy = centres(gx, gy)
        dc, _, _ = _near_line(sl.xy, cx, cy)
        reach = sl.width_m / 2 + SHOULDER_M
        out_d = beyond(
            gx, gy, d.reshape(gx.shape), dc.reshape(gx.shape[0] - 1, gx.shape[1] - 1), reach
        )
        tz = np.interp(at, np.arange(len(sl.z)), sl.z).reshape(gx.shape)
        claim(rs, cs, priority["runway" if sl.kind == "runway" else "taxiway"], out_d, tz)
    for al in areas:
        allp = np.concatenate(al.rings)
        x0, y0 = allp.min(axis=0)
        x1, y1 = allp.max(axis=0)
        rs, cs, gx, gy = window(x0, y0, x1, y1)
        if gx.shape[0] < 2 or gx.shape[1] < 2:
            continue
        fx, fy = gx.ravel(), gy.ravel()
        d = np.where(points_inside(al.rings, fx, fy), 0.0, distance_to_rings(al.rings, fx, fy))
        cx, cy = centres(gx, gy)
        dc = np.where(points_inside(al.rings, cx, cy), 0.0, distance_to_rings(al.rings, cx, cy))
        out_d = beyond(
            gx,
            gy,
            d.reshape(gx.shape),
            dc.reshape(gx.shape[0] - 1, gx.shape[1] - 1),
            SHOULDER_M,
        )
        claim(rs, cs, priority["area"], out_d, np.full(gx.shape, al.level))

    out = h0.copy()
    core = ~np.isnan(target)
    out[core] = target[core]
    soft = ~core & ~np.isnan(blend_target)
    w = np.clip(blend_out[soft] / blend_m, 0.0, 1.0)
    w = w * w * (3 - 2 * w)
    out[soft] = blend_target[soft] * (1 - w) + h0[soft] * w
    delta = out - h0
    changed = int(np.count_nonzero(np.abs(delta) > 1e-6))
    if not strips and not areas and surface.aerodromes:
        notes.append("aerodromes without runways, taxiways or aprons: nothing graded")
    return AirfieldGrade(
        heights=out.astype(np.float32),
        strips=tuple(strips),
        areas=tuple(areas),
        spacing=spacing,
        origin=origin,
        changed_nodes=changed,
        max_raise_m=float(max(delta.max(initial=0.0), 0.0)),
        max_cut_m=float(max(-delta.min(initial=0.0), 0.0)),
        joints=tuple(sorted(joints)),
        notes=tuple(notes),
    )


# --------------------------------------------------------------------------------------
# Keep-outs and layers
# --------------------------------------------------------------------------------------


def _ring_lines(rings: Sequence[F64]) -> list[tuple[F64, float]]:
    """A polygon as lines with a half width that together cover it: its outline, and
    chords across it every few metres (each chord half the step wide)."""
    out: list[tuple[F64, float]] = []
    allp = np.concatenate(rings)
    for ring in rings:
        out.append((np.vstack([ring, ring[:1]]), 0.5))
    y0 = float(allp[:, 1].min())
    y1 = float(allp[:, 1].max())
    step = 4.0
    for y in np.arange(y0 + step / 2, y1, step):
        xs = []
        for ring in rings:
            ax, ay = ring[:, 0], ring[:, 1]
            bx, by = np.roll(ax, -1), np.roll(ay, -1)
            for i in range(len(ax)):
                lo, hi = (ay[i], by[i]) if ay[i] < by[i] else (by[i], ay[i])
                if lo <= y < hi and ay[i] != by[i]:
                    xs.append(ax[i] + (y - ay[i]) * (bx[i] - ax[i]) / (by[i] - ay[i]))
        xs.sort()
        for k in range(0, len(xs) - 1, 2):
            out.append((np.array([(xs[k], y), (xs[k + 1], y)]), step / 2 + 0.1))
    return out


def keep_out_lines(surface: AirfieldSurface) -> list[tuple[F64, float]]:
    """Every strip (centre line, half width) and every area (outline and chords) of the
    airfield, for keep-out indexes: props, trees, buildings-on-road checks."""
    out: list[tuple[F64, float]] = []
    for st in sorted(surface.strips, key=lambda q: q.id):
        if len(st.points) >= 2:
            out.append((np.asarray(st.points, dtype=np.float64), st.width_m / 2))
    for ar in sorted(surface.areas, key=lambda q: q.id):
        rings = [np.asarray(r, dtype=np.float64) for r in ar.rings if len(r) >= 3]
        if rings:
            out += _ring_lines(rings)
    return out


def keep_out_edges(surface: AirfieldSurface) -> tuple[RoadEdge, ...]:
    """``keep_out_lines`` as road-graph edges (``highway`` the strip or area kind), for
    stages that take keep-outs as edges. These are never part of the road graph."""
    out: list[RoadEdge] = []
    for st in sorted(surface.strips, key=lambda q: q.id):
        if len(st.points) >= 2:
            pts = tuple((float(x), float(y)) for x, y in st.points)
            out.append(_keep_edge(st.id, st.kind, pts, st.width_m))
    for ar in sorted(surface.areas, key=lambda q: q.id):
        rings = [np.asarray(r, dtype=np.float64) for r in ar.rings if len(r) >= 3]
        if not rings:
            continue
        for k, (line, half) in enumerate(_ring_lines(rings)):
            pts = tuple((float(x), float(y)) for x, y in line)
            out.append(_keep_edge(f"{ar.id}#keep{k}", ar.kind, pts, 2 * half))
    return tuple(out)


def keep_out_graph(edges: Sequence[RoadEdge], graph: RoadGraph | None = None) -> RoadGraph:
    """A graph of ``graph``'s edges plus the keep-out ``edges`` (with end nodes), for a
    stage that only reads carriageway geometry from a graph (canopy posts, the
    buildings-on-road check). Never hand it to the road, path or props rules."""
    nodes = list(graph.nodes) if graph is not None else []
    for e in edges:
        nodes.append(RoadNode(e.start, *e.points[0]))
        nodes.append(RoadNode(e.end, *e.points[-1]))
    return RoadGraph(tuple(nodes), (tuple(graph.edges) if graph is not None else ()) + tuple(edges))


def _keep_edge(eid: str, kind: str, pts: tuple[tuple[float, float], ...], width: float) -> RoadEdge:
    return RoadEdge(
        id=eid,
        start=f"{eid}@a",
        end=f"{eid}@b",
        points=pts,
        highway=kind,
        mode="vehicle",
        lanes_forward=0,
        lanes_backward=0,
        width_m=width,
        width_source="tag",
        oneway=False,
        speed_kmh=0.0,
    )


def _strip_quads(xy: F64, half: float) -> list[F64]:
    quads = []
    for a, b in itertools.pairwise(xy):
        d = b - a
        n = float(np.hypot(*d))
        if n <= 1e-9:
            continue
        px, py = -d[1] / n * half, d[0] / n * half
        quads.append(
            np.array(
                [
                    (a[0] - px, a[1] - py),
                    (b[0] - px, b[1] - py),
                    (b[0] + px, b[1] + py),
                    (a[0] + px, a[1] + py),
                ]
            )
        )
    return quads


def paved_rings(surface: AirfieldSurface, *, paved_only: bool = True) -> list[tuple[F64, ...]]:
    """Polygons (ring sets) covering the airfield's strips and areas, for the ground
    surface layers. With ``paved_only`` grass and other unpaved pieces are left out."""
    out: list[tuple[F64, ...]] = []
    for st in sorted(surface.strips, key=lambda q: q.id):
        if len(st.points) < 2 or (paved_only and not is_paved(st.surface)):
            continue
        out += [(q,) for q in _strip_quads(np.asarray(st.points, dtype=np.float64), st.width_m / 2)]
    for ar in sorted(surface.areas, key=lambda q: q.id):
        if paved_only and not is_paved(ar.surface):
            continue
        rings = tuple(np.asarray(r, dtype=np.float64) for r in ar.rings if len(r) >= 3)
        if rings:
            out.append(rings)
    return out


# --------------------------------------------------------------------------------------
# Meshes
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class AirfieldMeshes:
    tiles: dict[int, RoadTileMesh] = field(default_factory=dict)
    triangles: int = 0
    pieces: int = 0
    skipped: tuple[tuple[str, str], ...] = ()


def _ccw(ring: F64) -> F64:
    x, y = ring[:, 0], ring[:, 1]
    area = float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))
    return ring if area > 0 else ring[::-1]


def _fan_joints(xy: F64, half: float) -> list[F64]:
    """Triangles filling the wedge on the outside of each bend of a strip."""
    out = []
    for i in range(1, len(xy) - 1):
        a, b, c = xy[i - 1], xy[i], xy[i + 1]
        d1, d2 = b - a, c - b
        n1, n2 = float(np.hypot(*d1)), float(np.hypot(*d2))
        if n1 <= 1e-9 or n2 <= 1e-9:
            continue
        cross = d1[0] * d2[1] - d1[1] * d2[0]
        if abs(cross) / (n1 * n2) < 1e-3:
            continue
        p1 = np.array([-d1[1], d1[0]]) / n1 * half
        p2 = np.array([-d2[1], d2[0]]) / n2 * half
        sign = -1.0 if cross > 0 else 1.0  # the outer side of the bend
        out.append(np.array([b, b + sign * p1, b + sign * p2]))
    return out


def airfield_meshes(
    grade: AirfieldGrade,
    heights: NDArray[np.floating],
    *,
    lift: float = _roaddrape.DRAPE_LIFT_M,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    tile_m: float = TILE_M,
) -> AirfieldMeshes:
    """Draped surface meshes per tile for the paved strips and areas of ``grade``, on
    the final ``heights`` grid (same spacing and origin as the grade)."""
    h = np.asarray(heights, dtype=np.float64)
    spec = GridSpec(grade.spacing, grade.origin[0], grade.origin[1], h.shape[0], h.shape[1])
    no_abutments = np.zeros((0, 3))
    pieces: list[_roadmesh._Piece] = []
    skipped: list[tuple[str, str]] = []

    def add(tris2d: list[F64], what: str) -> None:
        if not tris2d:
            return
        pts = np.concatenate(tris2d)
        pos = np.column_stack([pts, np.full(len(pts), -1.0e6)])
        tris = np.arange(len(pts), dtype=np.int64).reshape(-1, 3)
        uvs = pos[:, :2] / 10.0
        d = _roaddrape.drape_piece(spec, h, pos, uvs, tris, no_abutments, lift=lift, hold=0.0)
        if d is None:
            skipped.append((what, "nothing inside the grid"))
            return
        pieces.append(_roadmesh._Piece(d.positions, d.uvs, PAVED_COLOR, d.triangles))

    def ccw_tri(t: F64) -> F64:
        a, b, c = t
        cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return t if cross > 0 else t[[0, 2, 1]]

    for sl in grade.strips:
        if not sl.paved:
            continue
        pts = np.asarray(sl.points if len(sl.points) >= 2 else sl.xy, dtype=np.float64)
        quads = _strip_quads(pts, sl.width_m / 2)
        tris: list[F64] = []
        for q in quads:
            tris += [ccw_tri(q[[0, 1, 2]]), ccw_tri(q[[0, 2, 3]])]
        tris += [ccw_tri(t) for t in _fan_joints(pts, sl.width_m / 2)]
        add(tris, sl.id)
    for al in grade.areas:
        if not al.paved:
            continue
        outer = max(al.rings, key=lambda r: abs(_signed_area(r)))
        holes = [r for r in al.rings if r is not outer]
        result = triangulate(_ccw(outer), [_ccw(r)[::-1] for r in holes])
        if result is None:
            skipped.append((al.id, "could not triangulate"))
            continue
        tpts, ttri = result
        add([ccw_tri(tpts[t]) for t in ttri], al.id)
    stats = _roadmesh._Stats()
    builders = _roadmesh._tile(pieces, tile_m, extent, stats)
    tiles = _roadmesh._finish(builders)
    return AirfieldMeshes(
        tiles=tiles,
        triangles=sum(int(m.triangles.shape[0]) for m in tiles.values()),
        pieces=len(pieces),
        skipped=tuple(skipped),
    )


def _signed_area(ring: F64) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)) / 2
