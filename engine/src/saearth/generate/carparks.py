"""Car parks as graded ground: each mapped surface car park becomes even paved ground.

Input: the car park polygons (``lots_of`` over the props features' ``parking`` areas,
the ones at ground level), the height grid with the roads, water, rail beds and flood
banks graded in, the road graph with its graded profiles, and the building outlines.
Output is plain data (``CarParkGrade``): a new height grid and the fitted surface of
every lot, or the reason a lot was left as it was. No game file is written (rule 6).
Modelled on the airfield aprons (``airfield.grade_airfield``); nothing here knows a
particular place. The owner's ruling (docs/spikes/102, item 6): "graded lots, flush
aisles, cars only on level bays, markings on some".

Method (``grade_car_parks``)
----------------------------
1. Fit. Per lot a plane is fitted to the ground on its boundary (a sample every
   ``FIT_STEP_M``) and inside it at a low weight (``INTERIOR_WEIGHT``, so a lot with a
   short boundary still has support). Samples within ``BUILDING_FIT_MARGIN_M`` of a
   building are left out: the elevation data is a surface model, so a big store's roof
   is in the ground under and around it (docs/spikes/99) and would tilt the lot up to
   its walls. The fit is robust (weights fall with the residual, then Tukey's
   biweight), so a road cutting or the odd mound does not tilt it either. The plane's
   slope is capped at ``MAX_SLOPE``.
2. Terraces. Where the ground would be cut or filled by more than ``MAX_CUT_FILL_M``
   (at the ``CUT_FILL_QUANTILE`` of the samples: the odd bump does not count), the lot
   is split into two to ``TERRACE_MAX`` terraces of equal length (at least
   ``TERRACE_MIN_M``) along its long axis, or across it, each with its own plane,
   joined by a batter of 1 in ``TERRACE_RUN``. The first split that keeps within the
   cap is taken. A lot no split fits is left as it is ("too steep for terraces") and
   gets no parked cars (``parking.decide_parking(bare_lots=)``).
3. The grid. Every node of a terrain cell the lot touches takes the surface, as the
   airfield does, so those cells are flat on it. Where a building's wall stands within
   ``WALL_REACH_M`` of the lot (a store behind its walk), every cell that touches the
   wall within that reach takes the surface too, so the lot runs level to the wall
   instead of rising onto the roof bump; further under the building the ground blends
   back, out of sight. Beyond that the grid returns to the ground over a
   batter of ``SLOPE_RUN`` times the height difference (2 to 12 m, the road batter).
4. Priority. A lot never moves a node of a road's bed (every node under the
   carriageway and ``SHOULDER_M`` of a vehicle road, bridges and tunnels included) nor
   a node in ``keep`` (the airfield, and every node the water, the rail beds and the
   flood banks moved after the roads were graded). So a street wins over a lot beside
   it under the street itself; the rest of the cells it crosses take the lot's
   surface, and the road surface laid later meets the lot with a verge or a sunk
   strip (``_roaddrape``), as it meets any ground. Where two lots overlap, the node
   goes to the lot whose surface it is deeper inside.
5. Aisles. A service road that serves a car park (``service=parking_aisle``,
   ``drive-through`` and plain ``highway=service``) is part of a lot where it runs
   inside it or within ``JOIN_M`` beside it; any other service road (a driveway, an
   alley, an emergency access) only inside it, fading in over ``JOIN_M`` from the
   lot's edge, so a driveway to a house beside the lot keeps its own grade: there it
   has no bed of its own, its profile is pinned to the graded ground and the road
   mesher lays it on the ground with no verge or kerb (``GradeResult.flush``,
   ``_roaddrape.follow_weight``); the traffic paths keep it, their nodes on the lot's
   ground. The pin fades out over ``JOIN_M`` outside the lot's edge and over
   ``PIN_EASE_M`` along the road from a junction with a street, so the road enters on
   its own profile, and where a road enters the lot its height steers the fit
   (``ENTRY_WEIGHT``), so the lot meets the roads that lead into it. The profiles are
   written directly (``pin_profiles``), not through ``grade_terrain``'s ``pins``: those
   hold one height over a flat length and mark a level crossing, and a lot slopes.

The lot's paved mesh stays draped on the terrain (``paved.paved_area_meshes``), drawn
only: the terrain under it is the surface the player and cars stand on and collide
with, so the collision matches the drawn surface by construction (one surface, the
paving ``paved.LOT_LIFT_M`` above it).

Determinism: lots, edges and nodes are taken in ID order; no randomness.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.generate._propfeatures import PropArea, distance_to_rings, points_inside
from saearth.generate._roadgrade import (
    BATTER_MAX_M,
    BATTER_MIN_M,
    PROFILE_STEP_M,
    SLOPE_RUN,
    EdgeProfile,
    FlushRoads,
    GradeResult,
    GridSpec,
    densify,
    sample_triangles,
)
from saearth.generate.parking import long_axis
from saearth.model.roadgraph import RoadEdge, RoadGraph

__all__ = [
    "CarParkGrade",
    "Lot",
    "LotSurface",
    "fit_lot",
    "flush_roads",
    "grade_car_parks",
    "lot_at_ground",
    "lots_of",
    "nodes_near_lines",
    "pin_profiles",
    "pin_weights",
    "street_beds",
]

F64 = NDArray[np.float64]

LOT_MIN_M2 = 150.0
"""Own choice: a smaller car park (less than one 12.5 m terrain cell) is left as it
is; the grid cannot hold a surface that small."""
MAX_SLOPE = 0.05
"""Own choice: a car park's surface slopes at most 5 % (car parks are built at 1 to
5 %); the parked-car test (``parking.BAY_MAX_GRADE``, 7 %) passes every bay on it."""
MAX_CUT_FILL_M = 3.0
"""Own choice: the ground is cut or filled by at most this much for a car park; more
is a hillside that needs terraces."""
CUT_FILL_QUANTILE = 0.95
"""The cut and fill test looks at this quantile of the samples, not the worst one."""
TERRACE_MIN_M = 20.0
"""A terrace is at least this long (an aisle with a row of bays on both sides)."""
TERRACE_MAX = 4
TERRACE_RUN = 2.0
"""The batter between two terraces falls 1 m in this many (1 in 2, as a road verge)."""
FIT_STEP_M = 3.0
INTERIOR_STEP_M = 6.0
INTERIOR_WEIGHT = 0.25
ROBUST_M = 1.0
"""Own choice: a sample's weight halves when it is this far off the fitted plane."""
ROBUST_PASSES = 7
"""Two passes weighted as 1 / (1 + (r / ``ROBUST_M``)^2), then Tukey's biweight."""
BIWEIGHT_C = 4.685
"""The biweight's usual tuning constant (95 % efficiency on normal residuals)."""
BIWEIGHT_MIN_M = 0.1
"""Own choice: the residual spread the biweight assumes at least (a near-perfect plane
of ground would otherwise drop ordinary unevenness)."""
SHOULDER_M = 1.0
BUILDING_FIT_MARGIN_M = 6.0
"""Own choice: fit samples this close to a building (or inside it) are left out; the
roof of a big store is smeared a few metres past its walls in the elevation data."""
WALL_REACH_M = 6.0
"""Own choice: a building wall this close to a lot (a store's front walk) is reached by
the lot's surface; a street between them is wider than this, so a house across a
street is not."""
TOO_STEEP = "too steep for terraces"
"""Why a lot no split into terraces fits is left as it is (``CarParkGrade.skipped``)."""
ENTRY_WEIGHT = 8.0
"""Own choice: the road profile where a road enters the lot counts like 24 m of
boundary in the fit, and the robust weighting never drops it, so the lot meets its
entrances."""
STORE_MIN_M2 = 1500.0
"""A building this large can be a shopping centre standing on its car park (the size
floor of ``retail_parks``, docs/spikes/99): the lot runs level to its wall. The ground
in and around a smaller building moves by at most ``BUILDING_KEEP_STEP_M``
(``BUILDING_KEEP_M``): its floor stands on the highest ground under it, so ground cut
away beside it would leave its door in the air."""
BUILDING_KEEP_M = 1.5
"""Every corner of a cell within this distance of a smaller building's outline keeps
its ground within ``BUILDING_KEEP_STEP_M``."""
BUILDING_KEEP_STEP_M = 0.3
"""Own choice: how far a lot may raise or lower the ground by a smaller building (a
door step the building's stoop takes up)."""
JOIN_M = 10.0
"""Own choice: a service road within this distance outside a lot (an aisle along its
edge, the first metres of the road leading in) is still part of it, fading out (a
driveway or alley fades in over as much inside the lot)."""
PIN_EASE_M = 15.0
"""Own choice: an aisle goes from its own profile to the lot's ground over this
distance along it from a junction with a street."""
FLUSH_CLASS = "service"
FLUSH_SUBCLASSES: frozenset[str | None] = frozenset({None, "parking_aisle", "drive-through"})
"""Service roads of these kinds are part of a lot they run through or along; other
service roads only inside it; every other road is a street and wins over the lot."""


@dataclass(frozen=True, eq=False)
class Lot:
    id: str
    rings: tuple[F64, ...]
    """Closed rings (first point not repeated), outer and inner together (even-odd)."""

    @property
    def area_m2(self) -> float:
        return abs(sum(_signed_area(r) for r in self.rings))


@dataclass(frozen=True, eq=False)
class LotSurface:
    """One lot's fitted surface: one plane per terrace, in order along ``axis``."""

    id: str
    rings: tuple[F64, ...]
    centre: tuple[float, float]
    axis: tuple[float, float]
    """Unit direction the terraces follow one another in."""
    cuts: tuple[float, ...]
    """Positions along ``axis`` (dot product with it) of the joins between terraces."""
    batters: tuple[float, ...]
    """Width in metres of the batter at each join."""
    planes: tuple[tuple[float, float, float], ...]
    """Per terrace: the height at ``centre`` and the gradient (per metre in x and y)."""
    cut_m: float = 0.0
    fill_m: float = 0.0
    """The ground lowered and raised at the test quantile of the samples."""

    def height(self, x: F64, y: F64) -> F64:
        """The surface at points (the planes continue beyond the lot)."""
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        dx, dy = x - self.centre[0], y - self.centre[1]
        u = x * self.axis[0] + y * self.axis[1]
        z0, gx, gy = self.planes[0]
        out: F64 = z0 + gx * dx + gy * dy
        for k, (cut, width) in enumerate(zip(self.cuts, self.batters, strict=True)):
            a0, ax, ay = self.planes[k]
            b0, bx, by = self.planes[k + 1]
            t = np.clip((u - (cut - width / 2)) / width, 0.0, 1.0)
            out = out + t * t * (3 - 2 * t) * ((b0 - a0) + (bx - ax) * dx + (by - ay) * dy)
        return out

    @property
    def slope(self) -> float:
        """The steepest terrace's slope."""
        return max(math.hypot(gx, gy) for _, gx, gy in self.planes)

    @property
    def terraced(self) -> bool:
        return len(self.planes) > 1


@dataclass(frozen=True, eq=False)
class CarParkGrade:
    heights: NDArray[np.float32]
    surfaces: tuple[LotSurface, ...]
    """Sorted by ID: the lots that were graded."""
    skipped: tuple[tuple[str, str], ...] = ()
    """(lot ID, why) for the lots left as they are."""
    changed_nodes: int = 0
    kept_nodes: int = 0
    """Nodes of a lot's surface left alone: a street's bed or a ``keep`` node."""
    wall_nodes: int = 0
    """Nodes between a lot and a building wall (or just under it) set to the lot."""
    max_raise_m: float = 0.0
    max_cut_m: float = 0.0
    flush: FlushRoads | None = None
    """The roads lying flush in the lots (``GradeResult.flush``)."""
    profiles: dict[str, EdgeProfile] = dataclasses.field(default_factory=dict)
    """Only the road profiles that were pinned to a lot."""
    node_heights: dict[str, float] = dataclasses.field(default_factory=dict)
    """Only the road nodes moved with them."""
    pinned_m: float = 0.0
    """Length of road pinned to a lot's ground."""

    def graded_ids(self) -> frozenset[str]:
        return frozenset(s.id for s in self.surfaces)

    def too_steep_ids(self) -> frozenset[str]:
        """The lots left as they are because no terraces fit: they get no cars."""
        return frozenset(lid for lid, why in self.skipped if why == TOO_STEEP)

    def apply(self, grade: GradeResult) -> GradeResult:
        """``grade`` with these heights, the pinned profiles and the flush roads."""
        profiles = dict(grade.profiles)
        profiles.update(self.profiles)
        nodes = dict(grade.node_heights)
        nodes.update(self.node_heights)
        return dataclasses.replace(
            grade,
            heights=self.heights,
            profiles=dict(sorted(profiles.items())),
            node_heights=dict(sorted(nodes.items())),
            flush=self.flush,
        )

    def note(self) -> str:
        why: dict[str, int] = {}
        for _, w in self.skipped:
            why[w] = why.get(w, 0) + 1
        left = ", ".join(f"{w} {n}" for w, n in sorted(why.items())) or "none"
        if not self.surfaces:
            return f"car parks: none graded; left as they are: {left}"
        terraced = sum(1 for s in self.surfaces if s.terraced)
        steepest = max(s.slope for s in self.surfaces)
        return (
            f"car parks: {len(self.surfaces)} graded ({terraced} in terraces, steepest "
            f"{100 * steepest:.1f} %), {len(self.skipped)} left as they are ({left}); "
            f"{self.changed_nodes} grid nodes moved by up to +{self.max_raise_m:.2f} / "
            f"-{self.max_cut_m:.2f} m, {self.kept_nodes} left to a road's bed, the water, "
            f"rail, banks or airfield, {self.wall_nodes} carried to a building wall; "
            f"{self.pinned_m:.0f} m of aisle on {len(self.profiles)} roads laid flush in "
            "the lots"
        )


def _signed_area(ring: F64) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


_NOT_GROUND = frozenset({"underground", "indoor", "inside", "roof", "rooftop"})


def lot_at_ground(area: PropArea) -> bool:
    """A car park on the ground: not underground, indoor or on a roof, not covered and
    not on another layer (``parking._lots`` takes the same ones)."""
    if area.tag("location") in _NOT_GROUND or area.tag("covered") == "yes":
        return False
    layer = area.tag("layer")
    return layer is None or layer.strip() in ("0", "")


def lots_of(areas: Iterable[PropArea]) -> tuple[Lot, ...]:
    """The car parks to grade: ``parking`` areas at ground level, sorted by ID."""
    out = []
    for a in areas:
        if a.kind != "parking" or not lot_at_ground(a):
            continue
        rings = tuple(np.asarray(r, dtype=np.float64)[:, :2] for r in a.rings if len(r) >= 3)
        if rings:
            out.append(Lot(a.id, rings))
    return tuple(sorted(out, key=lambda q: q.id))


# --------------------------------------------------------------------------------------
# Roads: the beds a lot must not move
# --------------------------------------------------------------------------------------


def _edge_samples(
    graph: RoadGraph, grade: GradeResult | None
) -> list[tuple[RoadEdge, F64, F64, F64 | None]]:
    """(edge, xy, s, z or None) for every vehicle edge in ID order: the graded profile's
    samples where there is one, else the edge densified."""
    out = []
    for e in sorted(graph.edges, key=lambda q: q.id):
        if not e.for_vehicles or len(e.points) < 2:
            continue
        prof = grade.profiles.get(e.id) if grade is not None else None
        if prof is not None:
            out.append((e, prof.xy, prof.s, prof.z if prof.kind == "graded" else None))
        else:
            xy, s = densify(e.points, PROFILE_STEP_M)
            out.append((e, xy, s, None))
    return out


def street_beds(
    spec: GridSpec,
    samples: Sequence[tuple[RoadEdge, F64, F64, F64 | None]],
    flush: dict[str, F64] | None = None,
) -> NDArray[np.bool_]:
    """Grid nodes of a road's bed: every node within the carriageway plus
    ``SHOULDER_M`` of a vehicle road; the samples of ``flush`` (edge ID -> weight per
    sample) where the weight is above 0 are left out. Only the nodes under the road
    itself: the rest of a cell the road crosses may take a lot's surface, and the road
    surface laid later meets it with a verge where the lot lies lower
    (``_roaddrape``) or sinks it where it lies higher (``settle_ground_under_roads``)."""
    flush = flush or {}
    xs: list[F64] = []
    ys: list[F64] = []
    rs: list[F64] = []
    for e, xy, _, _ in samples:
        sel = flush[e.id] <= 0 if e.id in flush else np.ones(len(xy), dtype=bool)
        if sel.any():
            xs.append(xy[sel, 0])
            ys.append(xy[sel, 1])
            # Half the sample step more, for the centre line between two samples.
            rs.append(np.full(int(sel.sum()), e.width_m / 2 + SHOULDER_M + PROFILE_STEP_M / 2))
    if not xs:
        return np.zeros((spec.rows, spec.cols), dtype=bool)
    return _nodes_near(spec, np.concatenate(xs), np.concatenate(ys), np.concatenate(rs))


def _nodes_near(spec: GridSpec, x: F64, y: F64, r: F64) -> NDArray[np.bool_]:
    """The grid nodes within ``r[i]`` of a point ``(x[i], y[i])``."""
    sp = spec.spacing
    out = np.zeros((spec.rows, spec.cols), dtype=bool)
    c = np.rint((x - spec.x0) / sp).astype(np.int64)
    w = np.rint((y - spec.y0) / sp).astype(np.int64)
    k = math.ceil(float(r.max()) / sp)
    for dr in range(-k, k + 1):
        for dc in range(-k, k + 1):
            rr, cc = w + dr, c + dc
            ok = (rr >= 0) & (rr < spec.rows) & (cc >= 0) & (cc < spec.cols)
            ok &= np.hypot(spec.x0 + cc * sp - x, spec.y0 + rr * sp - y) <= r
            out[rr[ok], cc[ok]] = True
    return out


def _is_flush_edge(edge: RoadEdge) -> bool:
    """A service road that can lie flush in a lot (inside it at least)."""
    if not edge.for_vehicles or edge.highway != FLUSH_CLASS:
        return False
    return not (edge.bridge or edge.tunnel)


def _serves_lot(edge: RoadEdge) -> bool:
    """A service road of the car park itself: flush beside the lot too."""
    return edge.subclass in FLUSH_SUBCLASSES


def _lot_boxes(lots: Sequence[Lot]) -> F64:
    """(n, 4): x0, y0, x1, y1 of each lot."""
    out = np.zeros((len(lots), 4))
    for k, lot in enumerate(lots):
        allp = np.concatenate(lot.rings)
        out[k] = (allp[:, 0].min(), allp[:, 1].min(), allp[:, 0].max(), allp[:, 1].max())
    return out


def flush_roads(
    lots: Sequence[Lot], samples: Sequence[tuple[RoadEdge, F64, F64, F64 | None]]
) -> dict[str, F64]:
    """Edge ID -> how far each of its samples is part of a lot, 0 to 1, for the service
    roads: for those that serve car parks (``FLUSH_SUBCLASSES``) 1 inside a lot,
    fading to 0 at ``JOIN_M`` outside it; for the others 0 at the lot's edge, rising to
    1 at ``JOIN_M`` inside it. Edges that touch no lot are left out. Each edge is
    tested only against the lots whose box (grown by ``JOIN_M``) meets its own."""
    out: dict[str, F64] = {}
    if not lots:
        return out
    boxes = _lot_boxes(lots)
    for e, xy, _, _ in samples:
        if not _is_flush_edge(e):
            continue
        serves = _serves_lot(e)
        x, y = xy[:, 0], xy[:, 1]
        hit = np.flatnonzero(
            (boxes[:, 0] - JOIN_M <= x.max())
            & (boxes[:, 2] + JOIN_M >= x.min())
            & (boxes[:, 1] - JOIN_M <= y.max())
            & (boxes[:, 3] + JOIN_M >= y.min())
        )
        if hit.size == 0:
            continue
        part = np.zeros(len(xy))
        for k in hit:
            lot = lots[int(k)]
            lo, hi = boxes[k, :2] - JOIN_M, boxes[k, 2:] + JOIN_M
            box = np.flatnonzero((x >= lo[0]) & (x <= hi[0]) & (y >= lo[1]) & (y <= hi[1]))
            if box.size == 0:
                continue
            inside = points_inside(lot.rings, x[box], y[box])
            t = np.clip(distance_to_rings(lot.rings, x[box], y[box]) / JOIN_M, 0.0, 1.0)
            fade = t * t * (3 - 2 * t)
            got = np.where(inside, 1.0, 1.0 - fade) if serves else np.where(inside, fade, 0.0)
            part[box] = np.maximum(part[box], got)
        if (part > 0).any():
            out[e.id] = part
    return out


def pin_weights(
    graph: RoadGraph | None,
    samples: Sequence[tuple[RoadEdge, F64, F64, F64 | None]],
    flush: dict[str, F64],
) -> dict[str, F64]:
    """Edge ID -> the weight, 0 to 1, with which each sample of a road that is part of
    a lot lies on the lot's ground: ``flush_roads``, eased in over ``PIN_EASE_M`` along
    the road from any end where a road that is not part of a lot meets it, so every
    road at a node still has the node's height. Edges left with no weight are dropped."""
    if graph is None or not flush:
        return {}
    street_nodes: set[str] = set()
    for e in graph.edges:
        if e.for_vehicles and e.id not in flush:
            street_nodes.update((e.start, e.end))
    out: dict[str, F64] = {}
    for e, _, s, z in samples:
        if e.id not in flush or z is None:
            continue
        ease = np.ones(len(s))
        if e.start in street_nodes:
            ease = np.minimum(ease, s / PIN_EASE_M)
        if e.end in street_nodes:
            ease = np.minimum(ease, (s[-1] - s) / PIN_EASE_M)
        t = np.clip(ease, 0.0, 1.0)
        w = flush[e.id] * t * t * (3 - 2 * t)
        if (w > 0).any():
            out[e.id] = w
    return out


def _entries(
    samples: Sequence[tuple[RoadEdge, F64, F64, F64 | None]], weights: dict[str, F64]
) -> F64:
    """(n, 3) x, y and road profile height where a road enters a lot: where a road
    that is part of a lot becomes an ordinary road again (its pin weight reaches 0,
    ``pin_weights``). A street through a lot keeps its bed, which the fit samples."""
    out: list[tuple[float, float, float]] = []
    for e, xy, _, z in samples:
        w = weights.get(e.id)
        if w is None or z is None:
            continue
        on = w > 0
        for i in np.flatnonzero(on[1:] != on[:-1]):
            k = i if not on[i] else i + 1
            out.append((float(xy[k, 0]), float(xy[k, 1]), float(z[k])))
    return np.array(out, dtype=np.float64).reshape(-1, 3)


def _entries_of(lot: Lot, entries: F64) -> F64:
    """The entries that belong to the lot: inside it or within the pin's reach of it."""
    if entries.shape[0] == 0:
        return entries
    reach = JOIN_M + PIN_EASE_M
    allp = np.concatenate(lot.rings)
    lo, hi = allp.min(axis=0) - reach, allp.max(axis=0) + reach
    x, y = entries[:, 0], entries[:, 1]
    box = np.flatnonzero((x >= lo[0]) & (x <= hi[0]) & (y >= lo[1]) & (y <= hi[1]))
    if box.size == 0:
        return entries[:0]
    near = points_inside(lot.rings, x[box], y[box]) | (
        distance_to_rings(lot.rings, x[box], y[box]) <= reach
    )
    return entries[box[near]]


def pin_profiles(
    samples: Sequence[tuple[RoadEdge, F64, F64, F64 | None]],
    weights: dict[str, F64],
    heights: F64,
    spec: GridSpec,
) -> tuple[dict[str, EdgeProfile], dict[str, float], float]:
    """The profiles of the roads that are part of a lot, pinned to the graded ground
    ``heights`` with ``weights`` (``pin_weights``); the heights of their nodes; and the
    length pinned."""
    profiles: dict[str, EdgeProfile] = {}
    nodes: dict[str, float] = {}
    pinned = 0.0
    for e, xy, s, z in samples:
        w = weights.get(e.id)
        if w is None or z is None:
            continue
        ground = sample_triangles(heights, spec, xy[:, 0], xy[:, 1])
        new = z + w * (ground - z)
        profiles[e.id] = EdgeProfile(e.id, xy, s, new, "graded")
        nodes[e.start] = float(new[0])
        nodes[e.end] = float(new[-1])
        seg = np.diff(s)
        pinned += float(seg[(w[1:] > 0) & (w[:-1] > 0)].sum())
    return dict(sorted(profiles.items())), dict(sorted(nodes.items())), pinned


def nodes_near_lines(
    shape: tuple[int, int],
    spacing: float,
    origin: tuple[float, float],
    lines: Iterable[tuple[F64, float]],
    margin: float = 0.0,
) -> NDArray[np.bool_]:
    """Every corner of a grid cell within ``half width + margin`` of any of ``lines``
    (polyline, half width), as a ``keep`` mask for ``grade_car_parks`` (the airfield's
    strips and areas)."""
    spec = GridSpec(float(spacing), float(origin[0]), float(origin[1]), shape[0], shape[1])
    xs: list[F64] = []
    ys: list[F64] = []
    rs: list[F64] = []
    for pts, half in lines:
        xy, _ = densify([(float(q[0]), float(q[1])) for q in pts], PROFILE_STEP_M)
        xs.append(xy[:, 0])
        ys.append(xy[:, 1])
        rs.append(np.full(len(xy), half + margin + PROFILE_STEP_M / 2))
    if not xs:
        return np.zeros(shape, dtype=bool)
    return _cell_corners_near(spec, np.concatenate(xs), np.concatenate(ys), np.concatenate(rs))


def _cell_corners_near(spec: GridSpec, x: F64, y: F64, r: F64) -> NDArray[np.bool_]:
    """The corners of every grid cell that comes within ``r[i]`` of a point
    ``(x[i], y[i])``."""
    sp = spec.spacing
    cells = np.zeros((spec.rows - 1, spec.cols - 1), dtype=bool)
    c = np.floor((x - spec.x0) / sp).astype(np.int64)
    w = np.floor((y - spec.y0) / sp).astype(np.int64)
    k = math.ceil(float(r.max()) / sp)
    for dr in range(-k, k + 1):
        for dc in range(-k, k + 1):
            rr, cc = w + dr, c + dc
            ok = (rr >= 0) & (rr < spec.rows - 1) & (cc >= 0) & (cc < spec.cols - 1)
            # Distance from the point to the cell's square.
            x0, y0 = spec.x0 + cc * sp, spec.y0 + rr * sp
            dx = np.maximum(np.maximum(x0 - x, x - (x0 + sp)), 0.0)
            dy = np.maximum(np.maximum(y0 - y, y - (y0 + sp)), 0.0)
            ok &= np.hypot(dx, dy) <= r
            cells[rr[ok], cc[ok]] = True
    keep = np.zeros((spec.rows, spec.cols), dtype=bool)
    keep[:-1, :-1] |= cells
    keep[1:, :-1] |= cells
    keep[:-1, 1:] |= cells
    keep[1:, 1:] |= cells
    return keep


# --------------------------------------------------------------------------------------
# Buildings near a lot
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class _Buildings:
    rings: tuple[F64, ...]
    boxes: F64
    """(n, 4): x0, y0, x1, y1 of each outline."""

    @classmethod
    def of(cls, outlines: Sequence[F64]) -> _Buildings:
        rings = tuple(np.asarray(r, dtype=np.float64)[:, :2] for r in outlines if len(r) >= 3)
        if not rings:
            return cls((), np.zeros((0, 4)))
        boxes = np.array(
            [(r[:, 0].min(), r[:, 1].min(), r[:, 0].max(), r[:, 1].max()) for r in rings],
            dtype=np.float64,
        )
        return cls(rings, boxes)

    def near(self, lo: F64, hi: F64, reach: float) -> list[F64]:
        """The outlines whose box comes within ``reach`` of the box ``lo``..``hi``."""
        if not self.rings:
            return []
        b = self.boxes
        hit = (
            (b[:, 0] <= hi[0] + reach)
            & (b[:, 2] >= lo[0] - reach)
            & (b[:, 1] <= hi[1] + reach)
            & (b[:, 3] >= lo[1] - reach)
        )
        return [self.rings[i] for i in np.flatnonzero(hit)]


def _small_building_cells(
    spec: GridSpec, near_b: _Buildings, lots: Sequence[Lot]
) -> NDArray[np.bool_]:
    """Every corner of a cell within ``BUILDING_KEEP_M`` of the outline of a building
    smaller than ``STORE_MIN_M2`` near any of ``lots``: ground the lots leave alone."""
    if not near_b.rings or not lots:
        return np.zeros((spec.rows, spec.cols), dtype=bool)
    boxes = _lot_boxes(lots)
    reach = 2 * spec.spacing + BATTER_MAX_M + WALL_REACH_M
    b = near_b.boxes
    xs: list[F64] = []
    ys: list[F64] = []
    for k, ring in enumerate(near_b.rings):
        if abs(_signed_area(ring)) >= STORE_MIN_M2:
            continue
        hit = (
            (boxes[:, 0] - reach <= b[k, 2])
            & (boxes[:, 2] + reach >= b[k, 0])
            & (boxes[:, 1] - reach <= b[k, 3])
            & (boxes[:, 3] + reach >= b[k, 1])
        )
        if not hit.any():
            continue
        xy, _ = densify(
            [(float(p[0]), float(p[1])) for p in np.vstack([ring, ring[:1]])], PROFILE_STEP_M
        )
        xs.append(xy[:, 0])
        ys.append(xy[:, 1])
    if not xs:
        return np.zeros((spec.rows, spec.cols), dtype=bool)
    x, y = np.concatenate(xs), np.concatenate(ys)
    r = np.full(x.size, BUILDING_KEEP_M + PROFILE_STEP_M / 2)
    return _cell_corners_near(spec, x, y, r)


def _inside_any(rings: Sequence[F64], x: F64, y: F64) -> NDArray[np.bool_]:
    """Which points lie inside any of the separate outlines ``rings``."""
    out = np.zeros(x.shape, dtype=bool)
    for r in rings:
        lo, hi = r.min(axis=0), r.max(axis=0)
        box = np.flatnonzero((x >= lo[0]) & (x <= hi[0]) & (y >= lo[1]) & (y <= hi[1]))
        if box.size:
            out[box] |= points_inside((r,), x[box], y[box])
    return out


def _distance_any(rings: Sequence[F64], x: F64, y: F64) -> F64:
    """Distance from each point to the nearest of the outlines ``rings`` (0 inside)."""
    out = np.full(x.shape, np.inf)
    for r in rings:
        d = distance_to_rings((r,), x, y)
        out = np.minimum(out, d)
    return np.where(_inside_any(rings, x, y), 0.0, out)


# --------------------------------------------------------------------------------------
# The fit
# --------------------------------------------------------------------------------------


def _fit_plane(
    x: F64,
    y: F64,
    z: F64,
    w: F64,
    centre: tuple[float, float],
    hard: NDArray[np.bool_] | None = None,
) -> tuple[float, float, float]:
    """Robust weighted plane through the samples, its slope capped at ``MAX_SLOPE``:
    the height at ``centre`` and the gradient. Samples marked ``hard`` (where roads
    enter) keep their weight whatever their residual."""
    if x.size == 0:
        return (0.0, 0.0, 0.0)
    dx, dy = x - centre[0], y - centre[1]
    a = np.column_stack([np.ones_like(dx), dx, dy])
    wk = w.copy()
    coef = np.array([float(np.average(z, weights=w)), 0.0, 0.0])
    spread = max(float(np.ptp(dx)), float(np.ptp(dy)))
    if x.size >= 3 and spread > 1.0:
        for k in range(ROBUST_PASSES):
            sw = np.sqrt(wk)
            if float(sw.sum()) <= 0.0:
                break
            sol, _, rank, _ = np.linalg.lstsq(a * sw[:, None], z * sw, rcond=None)
            if rank < 3:
                break
            coef = sol
            res = z - a @ coef
            if k < 2:
                wk = w / (1.0 + (res / ROBUST_M) ** 2)
            else:
                # Tukey's biweight on the residuals' robust spread: samples far off the
                # plane (a mound, a cutting, a roof) drop out of the fit.
                scale = 1.4826 * float(np.median(np.abs(res - np.median(res))))
                u = res / (BIWEIGHT_C * max(scale, BIWEIGHT_MIN_M))
                wk = w * np.where(np.abs(u) < 1.0, (1.0 - u * u) ** 2, 0.0)
            if hard is not None:
                wk = np.where(hard, w, wk)
    gx, gy = float(coef[1]), float(coef[2])
    g = math.hypot(gx, gy)
    if g > MAX_SLOPE:
        gx, gy = gx * MAX_SLOPE / g, gy * MAX_SLOPE / g
    if float(wk.sum()) <= 0.0:
        wk = w
    z0 = float(np.average(z - gx * dx - gy * dy, weights=wk))
    return (z0, gx, gy)


def _lot_samples(lot: Lot, h: F64, spec: GridSpec) -> tuple[F64, F64, F64, F64]:
    """x, y, ground and weight of the lot's boundary and interior samples."""
    xs: list[F64] = []
    ys: list[F64] = []
    ws: list[F64] = []
    for ring in lot.rings:
        xy, _ = densify(
            [(float(p[0]), float(p[1])) for p in np.vstack([ring, ring[:1]])], FIT_STEP_M
        )
        xs.append(xy[:-1, 0])
        ys.append(xy[:-1, 1])
        ws.append(np.ones(len(xy) - 1))
    allp = np.concatenate(lot.rings)
    lo, hi = allp.min(axis=0), allp.max(axis=0)
    gx = np.arange(math.ceil(lo[0] / INTERIOR_STEP_M), math.floor(hi[0] / INTERIOR_STEP_M) + 1)
    gy = np.arange(math.ceil(lo[1] / INTERIOR_STEP_M), math.floor(hi[1] / INTERIOR_STEP_M) + 1)
    if gx.size and gy.size:
        mx, my = np.meshgrid(gx * INTERIOR_STEP_M, gy * INTERIOR_STEP_M)
        fx, fy = mx.ravel().astype(np.float64), my.ravel().astype(np.float64)
        inside = points_inside(lot.rings, fx, fy)
        xs.append(fx[inside])
        ys.append(fy[inside])
        ws.append(np.full(int(inside.sum()), INTERIOR_WEIGHT))
    x, y, w = np.concatenate(xs), np.concatenate(ys), np.concatenate(ws)
    return x, y, sample_triangles(h, spec, x, y), w


def fit_lot(
    lot: Lot,
    heights: NDArray[np.floating],
    spec: GridSpec,
    entries: F64 | Sequence[tuple[float, float, float]] = (),
    buildings: Sequence[F64] = (),
    *,
    entry_weight: float = ENTRY_WEIGHT,
) -> LotSurface | None:
    """The lot's surface on the ground ``heights`` (module docstring, steps 1 and 2),
    or None when no split into terraces keeps the cut and fill within the cap.
    ``entries`` are (x, y, height) where roads enter the lot, fitted at
    ``entry_weight``; samples near ``buildings`` (outlines) are left out."""
    h = np.asarray(heights, dtype=np.float64)
    x, y, z, w = _lot_samples(lot, h, spec)
    if buildings:
        near = _distance_any(buildings, x, y) <= BUILDING_FIT_MARGIN_M
        keep = ~near
        # Enough support left (three samples, spread over the lot): else take them all.
        if int(keep.sum()) >= 3 and float(np.ptp(x[keep])) + float(np.ptp(y[keep])) > 4.0:
            x, y, z, w = x[keep], y[keep], z[keep], w[keep]
    ground = (x, y, z)
    hard = np.zeros(x.shape, dtype=bool)
    e = np.asarray(entries, dtype=np.float64).reshape(-1, 3)
    if e.shape[0]:
        x = np.concatenate([x, e[:, 0]])
        y = np.concatenate([y, e[:, 1]])
        z = np.concatenate([z, e[:, 2]])
        w = np.concatenate([w, np.full(len(e), entry_weight)])
        hard = np.concatenate([hard, np.ones(len(e), dtype=bool)])
    allp = np.concatenate(lot.rings)
    centre = (float(allp[:, 0].mean()), float(allp[:, 1].mean()))
    ux, uy = long_axis(allp)

    def build(axis: tuple[float, float], n: int) -> LotSurface:
        u = x * axis[0] + y * axis[1]
        pu = allp @ np.array(axis)
        u0, u1 = float(pu.min()), float(pu.max())
        bounds = [u0 + (u1 - u0) * k / n for k in range(n + 1)]
        planes = []
        for k in range(n):
            sel = (u >= bounds[k]) & (u <= bounds[k + 1])
            if int(sel.sum()) < 3:
                sel = np.ones(u.shape, dtype=bool)
            planes.append(_fit_plane(x[sel], y[sel], z[sel], w[sel], centre, hard[sel]))
        cuts = tuple(bounds[1:-1])
        batters = []
        for k, cut in enumerate(cuts):
            # The step where the join crosses the lot's middle line.
            off = cut - (centre[0] * axis[0] + centre[1] * axis[1])
            px, py = off * axis[0], off * axis[1]
            a0, agx, agy = planes[k]
            b0, bgx, bgy = planes[k + 1]
            step = abs((b0 - a0) + (bgx - agx) * px + (bgy - agy) * py)
            batters.append(max(TERRACE_RUN * step, BATTER_MIN_M))
        surf = LotSurface(lot.id, lot.rings, centre, axis, cuts, tuple(batters), tuple(planes))
        dev = ground[2] - surf.height(ground[0], ground[1])
        return dataclasses.replace(
            surf,
            cut_m=float(max(np.quantile(dev, CUT_FILL_QUANTILE), 0.0)),
            fill_m=float(max(-np.quantile(dev, 1.0 - CUT_FILL_QUANTILE), 0.0)),
        )

    def worst(s: LotSurface) -> float:
        return max(s.cut_m, s.fill_m)

    best = build((ux, uy), 1)
    if worst(best) <= MAX_CUT_FILL_M:
        return best
    for n in range(2, TERRACE_MAX + 1):
        for axis in ((ux, uy), (-uy, ux)):
            span = float(np.ptp(allp @ np.array(axis)))
            if span / n < TERRACE_MIN_M:
                continue
            cand = build(axis, n)
            if worst(cand) <= MAX_CUT_FILL_M:
                return cand
    return None


# --------------------------------------------------------------------------------------
# The grid
# --------------------------------------------------------------------------------------


def grade_car_parks(
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    lots: Sequence[Lot],
    graph: RoadGraph | None = None,
    *,
    grade: GradeResult | None = None,
    keep: NDArray[np.bool_] | None = None,
    buildings: Sequence[F64] = (),
) -> CarParkGrade:
    """The height grid with every lot graded (module docstring). ``heights[row, col]``
    is at ``origin + (col, row) * spacing``. ``graph`` and ``grade`` are the road graph
    and its graded profiles (``roads.grade_terrain``) on the same grid: roads keep
    their beds. ``keep`` marks more nodes that must not move (the airfield, the water,
    rail beds and flood banks); ``buildings`` are the building outlines (the fit keeps
    off them, the lot runs to a wall close by)."""
    h0 = np.asarray(heights, dtype=np.float64)
    spec = GridSpec(float(spacing), float(origin[0]), float(origin[1]), h0.shape[0], h0.shape[1])
    x_hi = spec.x0 + (spec.cols - 1) * spacing
    y_hi = spec.y0 + (spec.rows - 1) * spacing
    skipped: list[tuple[str, str]] = []
    todo: list[Lot] = []
    for lot in sorted(lots, key=lambda q: q.id):
        allp = np.concatenate(lot.rings)
        if lot.area_m2 < LOT_MIN_M2:
            skipped.append((lot.id, "smaller than a terrain cell"))
        elif (
            allp[:, 0].min() < spec.x0
            or allp[:, 0].max() > x_hi
            or allp[:, 1].min() < spec.y0
            or allp[:, 1].max() > y_hi
        ):
            skipped.append((lot.id, "outside the grid"))
        else:
            todo.append(lot)
    samples = _edge_samples(graph, grade) if graph is not None else []
    flush = flush_roads(todo, samples)
    weights = pin_weights(graph, samples, flush)
    entries = _entries(samples, weights)
    fixed = street_beds(spec, samples, flush)
    if keep is not None:
        fixed |= np.asarray(keep, dtype=bool)
    near_b = _Buildings.of(buildings)
    by_house = _small_building_cells(spec, near_b, todo)

    diag = spacing * math.sqrt(2.0)
    half_diag = diag / 2
    target = np.full(h0.shape, np.nan)
    depth = np.full(h0.shape, -np.inf)
    carried = np.zeros(h0.shape, dtype=bool)
    blend_out = np.full(h0.shape, np.inf)
    blend_target = np.full(h0.shape, np.nan)
    surfaces: list[LotSurface] = []
    for lot in todo:
        allp = np.concatenate(lot.rings)
        lo, hi = allp.min(axis=0), allp.max(axis=0)
        fit_near = near_b.near(lo, hi, BUILDING_FIT_MARGIN_M)
        surf = fit_lot(
            lot,
            h0,
            spec,
            _entries_of(lot, entries),
            buildings=fit_near,
            entry_weight=ENTRY_WEIGHT,
        )
        if surf is None:
            skipped.append((lot.id, TOO_STEEP))
            continue
        surfaces.append(surf)
        pad = 2 * diag + SHOULDER_M + BATTER_MAX_M + WALL_REACH_M
        c0 = max(math.floor((lo[0] - pad - spec.x0) / spacing), 0)
        c1 = min(math.ceil((hi[0] + pad - spec.x0) / spacing), spec.cols - 1)
        r0 = max(math.floor((lo[1] - pad - spec.y0) / spacing), 0)
        r1 = min(math.ceil((hi[1] + pad - spec.y0) / spacing), spec.rows - 1)
        if c1 - c0 < 1 or r1 - r0 < 1:
            continue
        gx, gy = np.meshgrid(
            spec.x0 + np.arange(c0, c1 + 1) * spacing, spec.y0 + np.arange(r0, r1 + 1) * spacing
        )
        fx, fy = gx.ravel(), gy.ravel()
        inside = points_inside(lot.rings, fx, fy)
        edge = distance_to_rings(lot.rings, fx, fy)
        d = np.where(inside, 0.0, edge).reshape(gx.shape)
        cx, cy = (gx[:-1, :-1] + spacing / 2).ravel(), (gy[:-1, :-1] + spacing / 2).ravel()
        dc = np.where(
            points_inside(lot.rings, cx, cy), 0.0, distance_to_rings(lot.rings, cx, cy)
        ).reshape(gx.shape[0] - 1, gx.shape[1] - 1)
        # Every corner of a cell the lot (plus its shoulder) touches is on the surface.
        touched = dc <= SHOULDER_M + half_diag
        core = np.zeros(gx.shape, dtype=bool)
        core[:-1, :-1] |= touched
        core[1:, :-1] |= touched
        core[:-1, 1:] |= touched
        core[1:, 1:] |= touched
        # A building wall close by: every corner of a cell that touches it, within reach
        # of the lot, takes the surface, so the ground between the lot and the wall is
        # flat on it; under the building the ground blends back, out of sight.
        walls = [
            r
            for r in near_b.near(lo, hi, WALL_REACH_M)
            if (
                abs(_signed_area(r)) >= STORE_MIN_M2
                and float(distance_to_rings(lot.rings, r[:, 0], r[:, 1]).min()) <= WALL_REACH_M
            )
            or bool(points_inside(lot.rings, r[:, 0], r[:, 1]).any())
        ]
        wall = np.zeros(gx.shape, dtype=bool)
        if walls:
            cand = np.flatnonzero((dc.ravel() <= WALL_REACH_M + half_diag) & ~touched.ravel())
            if cand.size:
                dw = _distance_any(walls, cx[cand], cy[cand])
                flat_cells = np.zeros(touched.size, dtype=bool)
                flat_cells[cand[dw <= half_diag]] = True
                cells = flat_cells.reshape(touched.shape)
                wall[:-1, :-1] |= cells
                wall[1:, :-1] |= cells
                wall[:-1, 1:] |= cells
                wall[1:, 1:] |= cells
                wall &= ~core
        rs, cs = slice(r0, r1 + 1), slice(c0, c1 + 1)
        ground = h0[rs, cs]
        tz = surf.height(fx, fy).reshape(gx.shape)
        # How deep inside this lot's surface a node is: inside the polygon its distance
        # to the edge, outside it minus the distance.
        own = np.where(inside, edge, -edge).reshape(gx.shape)
        on = core | wall
        dep = depth[rs, cs]
        better = on & (own > dep)
        dep[better] = own[better]
        target[rs, cs][better] = tz[better]
        carried[rs, cs][better] = wall[better]
        # Beyond: back to the ground over the road batter's run.
        out_d = np.maximum(d - SHOULDER_M - half_diag, 1e-3)
        run = np.clip(SLOPE_RUN * np.abs(tz - ground), BATTER_MIN_M, BATTER_MAX_M)
        bl = blend_out[rs, cs]
        soft = ~on & (out_d < run) & (out_d / run < bl)
        bl[soft] = (out_d / run)[soft]
        blend_target[rs, cs][soft] = tz[soft]

    out = h0.copy()
    core_nodes = ~np.isnan(target)
    move = core_nodes & ~fixed
    out[move] = target[move]
    soft_nodes = ~core_nodes & ~np.isnan(blend_target) & ~fixed
    t = np.clip(blend_out[soft_nodes], 0.0, 1.0)
    wgt = 1.0 - t * t * (3 - 2 * t)
    out[soft_nodes] = h0[soft_nodes] + wgt * (blend_target[soft_nodes] - h0[soft_nodes])
    # By a smaller building the ground moves a door step at most.
    out = np.where(
        by_house, np.clip(out, h0 - BUILDING_KEEP_STEP_M, h0 + BUILDING_KEEP_STEP_M), out
    )
    delta = out - h0
    profiles, nodes, pinned_m = pin_profiles(samples, weights, out, spec)
    areas = None
    if weights and graph is not None:
        by_id = {e.id: xy for e, xy, _, _ in samples}
        at_node: dict[str, list[str | None]] = {}
        for e in sorted(graph.edges, key=lambda q: q.id):
            if e.for_vehicles:
                for n in (e.start, e.end):
                    at_node.setdefault(n, []).append(e.id if e.id in weights else None)
        areas = FlushRoads(
            {eid: (by_id[eid], w) for eid, w in sorted(weights.items())},
            {
                n: tuple(q for q in ids if q is not None)
                for n, ids in sorted(at_node.items())
                if all(q is not None for q in ids)
            },
        )
    return CarParkGrade(
        heights=out.astype(np.float32),
        surfaces=tuple(surfaces),
        skipped=tuple(sorted(skipped)),
        changed_nodes=int(np.count_nonzero(np.abs(delta) > 1e-6)),
        kept_nodes=int(np.count_nonzero(core_nodes & fixed)),
        wall_nodes=int(np.count_nonzero(carried & move)),
        max_raise_m=float(max(delta.max(initial=0.0), 0.0)),
        max_cut_m=float(max(-delta.min(initial=0.0), 0.0)),
        flush=areas,
        profiles=profiles,
        node_heights=nodes,
        pinned_m=pinned_m,
    )
