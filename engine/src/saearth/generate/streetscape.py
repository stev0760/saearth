"""The ground level of the streetscape: walks, steps, sidewalks with kerbs, door walks
and downtown paving, by rule from the map data and the regional preset
(``street_style``; docs/spikes/23-streetscape-ground.md).

Everything here writes world-model layers (meshes in local metres, plain values); no SA
file is written (rule 6). The output has the shape of the bridge structures
(``bridges.Structures``: drawn and collided triangles per tile with a look per
triangle), so the map writer handles both alike.

- **Walks** (``highway=footway|path|cycleway|pedestrian|bridleway``): a strip of the
  mapped width (else the preset's width for the class) along the line, draped on the
  ground and on road verges, ``walk_lift_m`` over the terrain, look from the ``surface``
  tag. Left out where it lies on a carriageway (crossings: the road is there), where a
  generated sidewalk covers it, on bridges and in tunnels. Ends that stop at a
  carriageway are carried to its edge; walks meet each other on a round pad at shared
  nodes. Drawn only: the terrain under it is the collision (no grass is scattered
  there, ``walk_lines``).
- **Steps** (``highway=steps``): stairs on the real ground (``_stairs``), with the
  mapped ``step_count`` when it gives a sensible riser; handrails from the
  ``handrail*`` tags, else on both sides when the stair climbs more than the preset's
  ``rail_rise``. Collision is one ramp per flight with the stock stairs surface.
- **Sidewalks** along the drawn kerb (the road surface's outer outline, which breaks
  at every mouth, driveways included): per stretch of kerb, the road the stretch
  belongs to and its side decide. ``sidewalk=no|none|separate`` tags give none. A
  mapped sidewalk whose inner edge lies within ``join_gap_m`` of the kerb becomes the
  kerbed sidewalk out to its outer edge (and is not drawn again); one further out
  keeps its own strip and the kerb gets a kerb stone only. Where the map has neither,
  the preset's ``street sidewalk <kind> <groups>`` line decides by the kind of street
  (from the buildings that front it) and the road group. The kerb stands
  ``kerb_m`` (stock kerbs measure 0.148 m) above the road edge and collides, so cars
  mount it as in the stock game; the outer edge follows the ground within a gentle
  cross fall and hangs a face down to lower ground. A run of kerb has one width per
  face (between two corners of the kerb line, ``_faces``), and a guard keeps every
  strip off the drawn carriageway: it is narrowed where another carriageway is near
  and ends where no kerb stone fits (``_off_the_road``, docs/spikes/112).
- **Door walks**: from each drawn door (``buildings.BuildingMeshes.doors``) straight
  out to the first sidewalk, walk or carriageway within ``door_reach_m`` (not through
  another building); from a porch or stoop, or wherever the ground falls, the walk
  becomes steps by the stair rule.
- **Downtown paving**: rings around the buildings of the preset's ``paving_kinds``
  streets, for the ground surface stage (paved ground cells between buildings and
  street).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate import _roaddrape, roadlook
from saearth.generate._buildgeom import oriented_rectangle, rectangle_ring
from saearth.generate._facademesh import DoorSpot
from saearth.generate._propspace import BuildingIndex, SegmentIndex
from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.generate._stairs import StairPlan, StairSpec, plan_stair
from saearth.generate._vec import clip
from saearth.generate.bridges import (
    Structures,
    _BatchBuilder,
    _Builder,
    chain_segments,
    offsets,
)
from saearth.generate.forecourts import Forecourt
from saearth.generate.roadlook import lone_trail_ids
from saearth.generate.roadride import SurfaceSampler, sampled, surface_sampler
from saearth.generate.street_style import ROLES, UNPAVED_ROLES, StreetStyle
from saearth.generate.surfaces import Surface
from saearth.heartbeat import beat
from saearth.model.buildings import Building
from saearth.model.coords import CORE_HALF_M, TILE_M
from saearth.model.roadgraph import RoadEdge, RoadGraph

F64 = NDArray[np.float64]
LOOK = {role: i for i, role in enumerate(ROLES)}

WALK_CLASSES = frozenset({"footway", "path", "cycleway", "pedestrian", "bridleway"})
WALK_STEP_M = 0.5
"""Walk centre lines are sampled this finely for the keep-out tests."""
VERGE_LIFT_M = 0.015
"""A walk over a road verge lies this far above it."""
PAD_SIDES = 8
SIDEWALK_PROBE_M = 0.6
"""Kerb stretches are matched to the road whose centre line is nearest this far inside."""
KERB_STONE_M = 0.3
"""Width of the kerb top where the sidewalk itself is a mapped walk further out."""
CROSS_FALL = 0.10
"""The sidewalk's outer edge rises or falls at most this much per metre of width from
the kerb top (and never below the road edge) to meet the ground beside it."""
MIN_RUN_M = 3.0
"""Sidewalk stretches shorter than this are left out."""
SKIRT_BURY_M = 0.15
RAIL_POST_M = 2.5
"""Most distance between handrail posts (stock stair rails: about 2 to 3 m)."""
NOT_STREET = frozenset({"motorway", "motorway_link", "trunk", "trunk_link"})


# --------------------------------------------------------------------------------------
# Kinds of street
# --------------------------------------------------------------------------------------


def street_kinds(
    graph: RoadGraph,
    buildings: Sequence[Building],
    fronts: Mapping[str, object],
    groups: Mapping[str, str],
    style: StreetStyle,
    rule_class: Callable[[Building], str],
) -> tuple[dict[str, str], dict[str, str]]:
    """(edge ID -> kind, building ID -> kind). A building's kind is the first
    ``style.kinds`` rule its class, its land-use group (``groups``: class -> group,
    the preset's ``group`` lines) or its campus flag meets. A street's kind is the kind
    most of the buildings fronting it have (at least ``fronts_min`` of them and a
    ``fronts_share`` of them); streets with too few take the kind of the streets they
    meet (three rounds), else ``rural``."""
    bkind: dict[str, str] = {}
    for b in buildings:
        cls = rule_class(b)
        group = groups.get(cls, "")
        for rule in style.kinds:
            if (rule.campus and b.on_campus) or cls in rule.classes or group in rule.groups:
                bkind[b.id] = rule.name
                break
    votes: dict[str, dict[str, int]] = {}
    for bid, front in sorted(fronts.items()):
        kind = bkind.get(bid)
        edge_id = getattr(front, "edge_id", None)
        if kind is None or edge_id is None:
            continue
        votes.setdefault(edge_id, {}).setdefault(kind, 0)
        votes[edge_id][kind] += 1
    kinds: dict[str, str] = {}
    for edge_id, v in votes.items():
        total = sum(v.values())
        kind, count = max(sorted(v.items()), key=lambda kv: kv[1])
        if total >= style.fronts_min and count >= style.fronts_share * total:
            kinds[edge_id] = kind
    incident = graph.incident()
    vehicle = [e for e in graph.edges if e.for_vehicles]
    for _ in range(3):
        add: dict[str, str] = {}
        for e in vehicle:
            if e.id in kinds:
                continue
            near: dict[str, int] = {}
            for node in (e.start, e.end):
                for other in incident.get(node, ()):
                    k = kinds.get(other.id)
                    if other.id != e.id and k is not None and other.highway == e.highway:
                        near[k] = near.get(k, 0) + 1
            if near:
                add[e.id] = max(sorted(near.items()), key=lambda kv: kv[1])[0]
        if not add:
            break
        kinds.update(add)
    for e in vehicle:
        kinds.setdefault(e.id, "rural")
    return dict(sorted(kinds.items())), dict(sorted(bkind.items()))


# --------------------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class StairInfo:
    id: str
    """The steps edge, or ``door:<building>`` for the steps of a door walk."""
    x: float
    y: float
    length_m: float
    rise_m: float
    risers: int
    rails: int
    extended_m: float
    run_rise_m: float = -1.0
    """Most rise of one straight run without a landing (negative: the whole rise)."""

    def __post_init__(self) -> None:
        if self.run_rise_m < 0:
            object.__setattr__(self, "run_rise_m", self.rise_m)


@dataclass(frozen=True)
class HighDoor:
    building: str
    x: float
    y: float
    nx: float
    ny: float
    drop_m: float
    """Door step over the ground just outside it."""
    how: str
    """``straight``, ``turned``, ``landing`` (a long stair was built) or why not."""


@dataclass(frozen=True, eq=False)
class Streetscape:
    structures: Structures
    """Drawn and collided triangles per tile (looks: ``street_style.ROLES``)."""
    ped_z: Mapping[str, tuple[F64, F64]]
    """Steps edge ID -> (distance along its points, walking height) for the path nodes."""
    walk_lines: tuple[tuple[F64, float], ...]
    """(centre line, half width) of everything walked on that lies on the terrain:
    the ground surface stage scatters no grass under them."""
    paved_rings: tuple[tuple[F64, ...], ...]
    """Paved ground for the surface stage (downtown, between buildings and street)."""
    stairs: tuple[StairInfo, ...] = ()
    counts: Mapping[str, float] = field(default_factory=dict)
    notes: tuple[str, ...] = ()
    high_doors: tuple[HighDoor, ...] = ()
    """Doors whose step stands more than the preset's ``doors max_rise`` over the ground
    in front of them, and what they got."""
    keep_lines: tuple[tuple[F64, float], ...] = ()
    """(centre line, half width) of every stair, landing and door walk (mapped steps
    included): keep-outs for trees, street furniture, forest stands and parked
    vehicles, which are planned after the streetscape (docs/spikes/30)."""
    sidewalk_lines: tuple[tuple[F64, float], ...] = ()
    """(centre line, half width) of every kerbed sidewalk drawn along the kerb (the
    strips ``walk_lines`` leaves out): kit poles and fuel pumps keep off them
    (docs/spikes/38)."""


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------


class _Ground:
    """Terrain and road surfaces under the streetscape. ``carriage_of_top``: which of
    ``top``'s triangles are ``carriage``'s, in its order; then a pickled ground leaves
    ``carriage`` out and makes it again from ``top`` (the same sampler: the same
    triangles in the same order), so a worker process is sent the road once."""

    def __init__(
        self,
        heights: NDArray[np.floating],
        spec: GridSpec,
        carriage: SurfaceSampler,
        top: SurfaceSampler,
        carriage_of_top: NDArray[np.bool_] | None = None,
    ) -> None:
        self.h = np.asarray(heights, dtype=np.float64)
        self.spec = spec
        self.carriage = carriage
        self.top_all = top
        self.carriage_of_top = carriage_of_top

    def __getstate__(self) -> dict[str, Any]:
        state = dict(self.__dict__)
        if self.carriage_of_top is not None:
            del state["carriage"]
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.__dict__.update(state)
        if "carriage" not in state:
            self.carriage = surface_sampler([self.top_all.tris[self.carriage_of_top]])

    def terrain(self, x: F64, y: F64) -> F64:
        lo, hi = self.spec.x0, self.spec.x0 + (self.spec.cols - 1) * self.spec.spacing
        xs = clip(np.asarray(x, dtype=np.float64), lo, hi)
        lo, hi = self.spec.y0, self.spec.y0 + (self.spec.rows - 1) * self.spec.spacing
        ys = clip(np.asarray(y, dtype=np.float64), lo, hi)
        out: F64 = sample_triangles(self.h, self.spec, xs, ys)
        return out

    def on_carriage(self, x: F64, y: F64) -> NDArray[np.bool_]:
        out: NDArray[np.bool_] = np.isfinite(self.carriage.top(x, y))
        return out

    def surface(self, x: F64, y: F64) -> F64:
        """The highest of the terrain and the drawn road surfaces (verges included)."""
        g = self.terrain(x, y)
        t = self.top_all.top(x, y)
        out: F64 = np.where(np.isfinite(t), np.maximum(g, t), g)
        return out


def _road_samplers(road_meshes: object) -> tuple[SurfaceSampler, SurfaceSampler]:
    """(carriageways and junctions only, everything drawn on the ground road)."""
    carriage, top, _ = _road_samplers_of_top(road_meshes)
    return carriage, top


def _road_samplers_of_top(
    road_meshes: object,
) -> tuple[SurfaceSampler, SurfaceSampler, NDArray[np.bool_]]:
    """``_road_samplers`` and which of the second's triangles are the first's."""
    names = tuple(getattr(road_meshes, "look_names", ()))
    verge = names.index(roadlook.VERGE_LOOK) if roadlook.VERGE_LOOK in names else -1
    skirt = names.index(roadlook.SKIRT_LOOK) if roadlook.SKIRT_LOOK in names else -1
    carriage: list[F64] = []
    allt: list[F64] = []
    of_top: list[NDArray[np.bool_]] = []
    for part in getattr(road_meshes, "tiles", {}).values():
        tris = part.positions[part.triangles]
        looks = part.face_looks()
        allt.append(tris[looks != skirt])
        carriage.append(tris[(looks != verge) & (looks != skirt)])
        of_top.append((looks != verge)[looks != skirt])
    top = surface_sampler(allt)
    mask = np.zeros(0, dtype=bool)
    if allt:
        joined = np.concatenate([np.asarray(t, dtype=np.float64).reshape(-1, 3, 3) for t in allt])
        if joined.shape[0]:
            mask = np.concatenate(of_top)[sampled(joined)]
    return surface_sampler(carriage), top, mask


def _polyline_s(points: F64) -> F64:
    out: F64 = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(points[:, :2], axis=0).T))])
    return out


def _densify(points: F64, step: float) -> F64:
    s = _polyline_s(points)
    n = max(2, math.ceil(s[-1] / step) + 1)
    t = np.unique(np.concatenate([np.linspace(0.0, s[-1], n), s]))
    out: F64 = np.column_stack([np.interp(t, s, points[:, 0]), np.interp(t, s, points[:, 1])])
    return out


def _tile_add(b: _Builder, tris: F64, uv: F64, look: int, collide: Surface | None) -> None:
    """Triangles (n, 3, 3) to the tiles holding their centroids."""
    if tris.shape[0] == 0:
        return
    cen = tris.mean(axis=1)
    keys = [b.tile_of(float(x), float(y)) for x, y in cen[:, :2]]
    order = np.argsort(np.asarray(keys), kind="stable")
    keys_sorted = np.asarray(keys)[order]
    starts = np.flatnonzero(np.r_[True, keys_sorted[1:] != keys_sorted[:-1]])
    ends = np.r_[starts[1:], len(order)]
    for s0, s1 in zip(starts, ends, strict=True):
        sel = order[s0:s1]
        b._add(
            int(keys_sorted[s0]),
            tris[sel],
            uv[sel],
            look,
            render=True,
            both_sides=False,
            collide=collide,
        )


def _ribbon(pts: F64, half: F64 | float) -> tuple[F64, NDArray[np.int64]]:
    """A strip along ``pts`` (m, 2): vertices (2m, 2) left/right, triangles counter-
    clockwise from above."""
    p3 = np.column_stack([pts, np.zeros(len(pts))])
    off = offsets(p3, False)
    hw = np.broadcast_to(np.asarray(half, dtype=np.float64), (len(pts),))
    left = pts - off * hw[:, None]
    right = pts + off * hw[:, None]
    verts = np.empty((2 * len(pts), 2))
    verts[0::2] = left
    verts[1::2] = right
    tris = []
    for i in range(len(pts) - 1):
        a, b_, c, d = 2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2
        tris += [(a, b_, c), (a, c, d)]
    t = np.array(tris, dtype=np.int64).reshape(-1, 3)
    # Counter-clockwise seen from above.
    v = verts[t]
    area = (v[:, 1, 0] - v[:, 0, 0]) * (v[:, 2, 1] - v[:, 0, 1]) - (v[:, 1, 1] - v[:, 0, 1]) * (
        v[:, 2, 0] - v[:, 0, 0]
    )
    t[area < 0] = t[area < 0][:, [0, 2, 1]]
    return verts, t


def _drape(
    ground: _Ground, verts: F64, tris: NDArray[np.int64], lift: float
) -> tuple[F64, F64] | None:
    """Clip a flat polygon mesh at the terrain triangles and lay it on the ground and
    road verges: (triangles (n, 3, 3), UVs (n, 3, 2) in metres)."""
    pos = np.column_stack([verts, np.full(len(verts), -1.0e6)])
    d = _roaddrape.drape_piece(
        ground.spec, ground.h, pos, verts.copy(), tris, np.zeros((0, 3)), lift=lift, hold=0.0
    )
    if d is None:
        return None
    p = d.positions.copy()
    top = ground.top_all.top(p[:, 0], p[:, 1])
    over = np.isfinite(top)
    p[over, 2] = np.maximum(p[over, 2], top[over] + VERGE_LIFT_M)
    return p[d.triangles], d.uvs[d.triangles]


# --------------------------------------------------------------------------------------
# The stage
# --------------------------------------------------------------------------------------


def build_streetscape(
    graph: RoadGraph,
    road_meshes: object,
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    style: StreetStyle,
    *,
    kinds: Mapping[str, str],
    building_kinds: Mapping[str, str] | None = None,
    buildings: Sequence[Building] = (),
    doors: Sequence[DoorSpot] = (),
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    tile_m: float = TILE_M,
    forecourts: Sequence[Forecourt] = (),
    shopfronts: frozenset[str] = frozenset(),
) -> Streetscape:
    """The streetscape on the final ground ``heights`` (metres, the grid the roads were
    draped on); see the module notes. ``shopfronts``: buildings whose front is a
    shopfront; a high door there gets no stair along the wall (docs/spikes/47)."""
    base = prepare_streetscape(
        graph,
        road_meshes,
        heights,
        spacing,
        origin,
        style,
        kinds=kinds,
        building_kinds=building_kinds,
        buildings=buildings,
        extent=extent,
        tile_m=tile_m,
        forecourts=forecourts,
    )
    return finish_streetscape(base, doors, shopfronts)


@dataclass(eq=False)
class StreetBase:
    """The streetscape up to the door walks (sidewalks, forecourts, walks and mapped
    steps): none of it reads the doors. ``finish_streetscape`` adds the door walks and
    paving to it (once: it consumes the base); ``high_door_outcomes`` reads it only."""

    style: StreetStyle
    building_kinds: Mapping[str, str] | None
    buildings: Sequence[Building]
    ground: _Ground
    carriage: SurfaceSampler
    builder: _BatchBuilder
    counts: dict[str, float]
    notes: list[str]
    walk_lines: list[tuple[F64, float]]
    stairs: list[StairInfo]
    ped_z: dict[str, tuple[F64, F64]]
    first_keep: int
    spec_base: StairSpec
    walk_index: SegmentIndex
    vehicle_index: SegmentIndex
    side_index: SegmentIndex
    side_strips: list[tuple[float, float, float, float, float, int]]
    used: bool = False


def prepare_streetscape(
    graph: RoadGraph,
    road_meshes: object,
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    style: StreetStyle,
    *,
    kinds: Mapping[str, str],
    building_kinds: Mapping[str, str] | None = None,
    buildings: Sequence[Building] = (),
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    tile_m: float = TILE_M,
    forecourts: Sequence[Forecourt] = (),
    chain_runner: ChainRunner | None = None,
) -> StreetBase:
    """Steps 1 to 3 of ``build_streetscape``: everything before the door walks.
    ``chain_runner``: how the kerb chains' runs are made (``_sidewalks``)."""
    h = np.asarray(heights, dtype=np.float64)
    spec = GridSpec(spacing, origin[0], origin[1], h.shape[0], h.shape[1])
    carriage, top, carriage_of_top = _road_samplers_of_top(road_meshes)
    ground = _Ground(h, spec, carriage, top, carriage_of_top)
    b = _BatchBuilder(extent, tile_m)
    counts: dict[str, float] = {}
    notes: list[str] = []
    walk_lines: list[tuple[F64, float]] = []
    stairs: list[StairInfo] = []
    ped_z: dict[str, tuple[F64, F64]] = {}
    by_id = {e.id: e for e in graph.edges}

    # Walks that a generated sidewalk may take over (the mapped sidewalks).
    walk_edges = [
        e
        for e in graph.edges
        if e.highway in WALK_CLASSES and not e.bridge and not e.tunnel and len(e.points) >= 2
    ]
    walk_width = {e.id: _walk_width(e, style) for e in walk_edges}
    walk_index = SegmentIndex(
        [
            (*p0, *p1, walk_width[e.id] / 2.0, k)
            for k, e in enumerate(walk_edges)
            for p0, p1 in zip(e.points[:-1], e.points[1:], strict=True)
        ],
        reach=12.0,
    )
    vehicle_edges = [e for e in graph.edges if e.for_vehicles and not e.tunnel]
    vehicle_index = SegmentIndex(
        [
            (*p0, *p1, e.width_m / 2.0, k)
            for k, e in enumerate(vehicle_edges)
            for p0, p1 in zip(e.points[:-1], e.points[1:], strict=True)
        ],
        reach=20.0,
    )

    # 1. Sidewalks along the kerb.
    side_strips = _sidewalks(
        b,
        ground,
        road_meshes,
        style,
        kinds,
        vehicle_edges,
        vehicle_index,
        walk_edges,
        walk_index,
        counts,
        forecourts,
        chain_runner,
    )
    side_index = SegmentIndex(side_strips, reach=8.0)

    # 1b. Forecourts and driveways of drive-in businesses (docs/spikes/30): paved
    # pads and drives draped on the (graded) ground; the sidewalks broke for them.
    paved_m2 = 0.0
    for f in forecourts:
        o = np.asarray(f.origin)
        u = np.asarray(f.out)
        parts = [(np.array([o, o + u * f.depth_m]), f.width_m / 2.0)]
        if f.drive is not None:
            parts.append(
                (
                    np.array([o + u * f.depth_m, o + u * (f.road_s + FORECOURT_ROAD_OVERLAP_M)]),
                    f.drive_m / 2.0,
                )
            )
        for run, half in parts:
            if _polyline_s(run)[-1] < 0.2:
                continue
            draped = _ribbon_on_ground(ground, run, half, style.walk_lift_m)
            if draped is None:
                continue
            tris, uv = draped
            _tile_add(b, tris, uv, LOOK["asphalt"], None)
            walk_lines.append((run, half))
            paved_m2 += 2.0 * half * float(_polyline_s(run)[-1])
    counts["forecourts"] = float(len(forecourts))
    counts["forecourt_paved_m2"] = round(paved_m2, 1)

    # 2. Walks.
    _walks(b, ground, style, walk_edges, walk_width, side_index, graph, counts, walk_lines)

    # 3. Steps.
    first_keep = len(walk_lines)
    spec_base = StairSpec(
        style.riser_m, style.tread_m, style.ramp_grade, style.extend_m, style.walk_lift_m
    )
    for e in sorted(graph.edges, key=lambda x: x.id):
        beat()
        if e.highway != "steps" or e.bridge or e.tunnel or len(e.points) < 2:
            continue
        info = _steps_edge(b, ground, style, spec_base, e, ped_z, side_index)
        if info is not None:
            stairs.append(info)
            walk_lines.append((np.asarray(e.points, dtype=np.float64), info_half(e, style)))
    counts["stairs"] = float(len(stairs))
    counts["stairs_risers"] = float(sum(s.risers for s in stairs))
    del by_id
    b.flush()  # kept as tile arrays while the base waits for the door walks
    return StreetBase(
        style,
        building_kinds,
        buildings,
        ground,
        carriage,
        b,
        counts,
        notes,
        walk_lines,
        stairs,
        ped_z,
        first_keep,
        spec_base,
        walk_index,
        vehicle_index,
        side_index,
        side_strips,
    )


def high_door_outcomes(
    base: StreetBase,
    doors: Sequence[DoorSpot],
    shopfronts: frozenset[str] = frozenset(),
    door_runner: DoorRunner | None = None,
) -> tuple[HighDoor, ...]:
    """The ``high_doors`` that ``finish_streetscape(base, doors, shopfronts)`` would
    report, without drawing anything: the doors no higher than ``doors max_rise`` are
    passed over, and the long stairs are planned but not built. ``base`` is only read.
    ``door_runner``: as for ``finish_streetscape`` (the door walks on all cores, folded
    in their order)."""
    high: list[HighDoor] = []
    if doors:
        _door_walks(
            base.builder,
            base.ground,
            base.style,
            base.spec_base,
            doors,
            base.carriage,
            base.walk_index,
            base.side_index,
            base.vehicle_index,
            _building_index(base.buildings),
            {},
            base.building_kinds or {},
            {},
            [],
            [],
            high,
            shopfronts,
            decide_only=True,
            runner=door_runner,
        )
    return tuple(high)


def _building_index(buildings: Sequence[Building]) -> BuildingIndex | None:
    rings = [(bb.outer, *bb.holes) for bb in buildings]
    return BuildingIndex(rings) if rings else None


def finish_streetscape(
    base: StreetBase,
    doors: Sequence[DoorSpot] = (),
    shopfronts: frozenset[str] = frozenset(),
    door_runner: DoorRunner | None = None,
) -> Streetscape:
    """Steps 4 and 5 of ``build_streetscape`` on ``base`` (which it consumes).
    ``door_runner``: how the door walks' runs are made (``_door_walks``)."""
    if base.used:
        raise ValueError("a streetscape base is finished only once")
    base.used = True
    style = base.style
    buildings = base.buildings
    building_kinds = base.building_kinds
    b = base.builder
    counts = base.counts
    walk_lines = base.walk_lines
    stairs = base.stairs
    high_doors: list[HighDoor] = []
    side_strips = base.side_strips

    # 4. Door walks.
    if doors:
        bindex = _building_index(buildings)
        bid_of = {k: bb.id for k, bb in enumerate(buildings)}
        _door_walks(
            b,
            base.ground,
            style,
            base.spec_base,
            doors,
            base.carriage,
            base.walk_index,
            base.side_index,
            base.vehicle_index,
            bindex,
            bid_of,
            building_kinds or {},
            counts,
            walk_lines,
            stairs,
            high_doors,
            shopfronts,
            runner=door_runner,
        )

    # 5. Downtown paving rings.
    paved: list[tuple[F64, ...]] = []
    if building_kinds:
        for bb in sorted(buildings, key=lambda x: x.id):
            beat()
            if building_kinds.get(bb.id) not in style.paving_kinds:
                continue
            centre, axis, half_l, half_w = oriented_rectangle(bb.outer)
            ring = rectangle_ring(
                centre, axis, half_l + style.paving_ring_m, half_w + style.paving_ring_m
            )
            paved.append((ring,))
    counts["paved_rings"] = float(len(paved))

    tiles, coll = b.finish()
    structures = Structures(
        tiles=tiles,
        collision=coll,
        look_names=ROLES,
        looks=dict(style.looks),
    )
    return Streetscape(
        structures,
        base.ped_z,
        tuple(walk_lines),
        tuple(paved),
        tuple(stairs),
        dict(sorted(counts.items())),
        tuple(base.notes),
        tuple(high_doors),
        tuple(walk_lines[base.first_keep :]),
        tuple(
            (np.array([[ax, ay], [bx, by]], dtype=np.float64), float(half) - SIDE_STRIP_PAD_M)
            for ax, ay, bx, by, half, _ in side_strips
        ),
    )


def info_half(e: RoadEdge, style: StreetStyle) -> float:
    return _walk_width(e, style) / 2.0


def _walk_width(e: RoadEdge, style: StreetStyle) -> float:
    if e.width_source == "tag":
        return max(e.true_width_m, style.min_width_m)
    return max(style.width_of(e.highway, e.subclass), style.min_width_m)


# --------------------------------------------------------------------------------------
# Sidewalks
# --------------------------------------------------------------------------------------


def _tag_side(e: RoadEdge, side: str) -> bool | None:
    """True/False from the edge's ``sidewalk`` tag for this side ("left"/"right" of the
    edge's direction), None when it says nothing."""
    tag = (e.sidewalk or "").lower()
    if tag in ("no", "none", "separate"):
        return False
    if tag in ("both", "yes"):
        return True
    if tag in ("left", "right"):
        return tag == side
    return None


@dataclass(frozen=True, eq=False)
class _SidewalkContext:
    """What every chain of kerb reads, the same for all of them (sent once to each
    worker process when the chains are shared out)."""

    ground: _Ground
    style: StreetStyle
    kinds: Mapping[str, str]
    vehicle_edges: Sequence[RoadEdge]
    vehicle_index: SegmentIndex
    walk_edges: Sequence[RoadEdge]
    walk_index: SegmentIndex
    forecourts: Sequence[Forecourt]
    extent: tuple[float, float]
    tile_m: float


@dataclass(eq=False)
class TileDraw:
    """What a builder drew, per tile: render (positions, UVs, looks, parts) and
    collision (positions, surfaces), as ``_Builder`` keeps them before ``finish``."""

    render: dict[int, tuple[F64, F64, list[int], list[int]]]
    coll: dict[int, tuple[F64, list[int]]]

    @staticmethod
    def of(b: _BatchBuilder) -> TileDraw:
        b.flush()
        return TileDraw(
            {
                k: (np.concatenate(pos), np.concatenate(uv), looks, b.parts.get(k, []))
                for k, (pos, uv, looks) in b.render.items()
            },
            {k: (np.concatenate(cpos), surf) for k, (cpos, surf) in b.coll.items()},
        )

    def into(self, b: _BatchBuilder) -> None:
        """Append to ``b``'s tiles after what it holds: each tile's triangles in the
        order one builder would have drawn them in."""
        b.flush()
        for k, (pos, uv, looks, parts) in self.render.items():
            rpos, ruv, rlooks = b.render.setdefault(k, ([], [], []))
            rpos.append(pos)
            ruv.append(uv)
            rlooks.extend(looks)
            b.parts.setdefault(k, []).extend(parts)
        for k, (cpos, surf) in self.coll.items():
            cp, cs = b.coll.setdefault(k, ([], []))
            cp.append(cpos)
            cs.extend(surf)


@dataclass(eq=False)
class _ChainsDone:
    """A run of kerb chains worked out: what they drew, their length sums' terms in
    order, their kerb cuts' lengths in order and their strips."""

    draw: TileDraw
    adds: list[tuple[str, float]]
    cuts_m: list[float]
    strips: list[tuple[float, float, float, float, float, int]]


def sidewalk_chains(ctx: _SidewalkContext, chains: Sequence[tuple[F64, bool]]) -> _ChainsDone:
    """The sidewalks of consecutive kerb chains ((points, closed) each): a function of
    the context and the chains alone, so a worker process gives what this process
    would."""
    b = _BatchBuilder(ctx.extent, ctx.tile_m)
    adds: list[tuple[str, float]] = []
    cuts_m: list[float] = []
    strips: list[tuple[float, float, float, float, float, int]] = []
    for pts, closed in chains:
        beat()
        _sidewalk_chain(ctx, b, pts, closed, adds, cuts_m, strips)
    return _ChainsDone(TileDraw.of(b), adds, cuts_m, strips)


ChainRunner = Callable[
    [
        Callable[[_SidewalkContext, Sequence[tuple[F64, bool]]], _ChainsDone],
        _SidewalkContext,
        Sequence[tuple[F64, bool]],
    ],
    list[_ChainsDone],
]


def _sidewalks(
    b: _BatchBuilder,
    ground: _Ground,
    road_meshes: object,
    style: StreetStyle,
    kinds: Mapping[str, str],
    vehicle_edges: Sequence[RoadEdge],
    vehicle_index: SegmentIndex,
    walk_edges: Sequence[RoadEdge],
    walk_index: SegmentIndex,
    counts: dict[str, float],
    forecourts: Sequence[Forecourt] = (),
    runner: ChainRunner | None = None,
) -> list[tuple[float, float, float, float, float, int]]:
    """Kerbed sidewalks along the ground road's outline; returns the strips as index
    segments (centre line, half width) for the walks to stay off. The sidewalk and its
    kerb break where a forecourt's driveway crosses (a kerb cut, docs/spikes/30).
    ``runner(fn, ctx, chains)``: ``fn`` over runs of the chains (in worker processes),
    the results in the order of the runs; by default the chains in one run here."""
    outline = np.asarray(getattr(road_meshes, "road_outline", np.zeros((0, 2, 3))))
    strips: list[tuple[float, float, float, float, float, int]] = []
    if outline.shape[0] == 0:
        return strips
    chains: list[tuple[F64, bool]] = []
    for chain in chain_segments(outline):
        pts = np.concatenate([outline[chain, 0], outline[chain[-1:], 1]])
        closed = bool(np.allclose(pts[0], pts[-1], atol=1e-4)) and len(chain) > 2
        if closed:
            pts = pts[:-1]
        chains.append((pts, closed))
    ctx = _SidewalkContext(
        ground,
        style,
        kinds,
        vehicle_edges,
        vehicle_index,
        walk_edges,
        walk_index,
        forecourts,
        (b.lo, b.hi),
        b.tile_m,
    )
    done = (runner or _one_run)(sidewalk_chains, ctx, chains)
    total = {"sidewalk_m": 0.0, "kerb_only_m": 0.0, "joined_m": 0.0}
    cut_m = 0.0
    for part in done:
        part.draw.into(b)
        # The sums in the order one pass over the chains makes them.
        for key, length in part.adds:
            total[key] += length
        for length in part.cuts_m:
            cut_m += length
        strips.extend(part.strips)
    counts.update(total)
    counts["kerb_cut_m"] = round(cut_m, 1)
    return strips


def _one_run(fn: Callable[[Any, Any], Any], ctx: Any, items: Sequence[Any]) -> list[Any]:
    """The default runner: all the items as one run, in this process."""
    return [fn(ctx, items)]


def _sidewalk_chain(
    ctx: _SidewalkContext,
    b: _BatchBuilder,
    pts: F64,
    closed: bool,
    adds: list[tuple[str, float]],
    cuts_m: list[float],
    strips: list[tuple[float, float, float, float, float, int]],
) -> None:
    """One chain of kerb: its sidewalk drawn into ``b``, its length sums' terms added
    to ``adds`` and ``cuts_m``, its strips to ``strips``."""
    cuts = [
        f
        for f in ctx.forecourts
        if bool(f.contains(pts[:, 0], pts[:, 1], KERB_CUT_REACH_M).any())
        or _ring_near(np.vstack(f.rings()), pts)
    ]
    if cuts:
        pts = _densify_closed(pts, closed, KERB_CUT_STEP_M)
    nseg = len(pts) - (0 if closed else 1)
    if nseg < 1:
        return
    off = offsets(pts, closed)
    widths = np.zeros(nseg)
    kerbs = np.zeros(nseg)
    joined = np.zeros(nseg, dtype=bool)
    # Every segment's kerb point, normal and probes at once: the same arithmetic,
    # element by element, as one segment at a time; the lookups below are per point.
    seg_all = pts[(np.arange(nseg) + 1) % len(pts), :2] - pts[:nseg, :2]
    len_all = np.hypot(seg_all[:, 0], seg_all[:, 1])
    with np.errstate(divide="ignore", invalid="ignore"):
        # outward (road on the left); unused where the segment is too short
        nrm_all = np.column_stack([seg_all[:, 1], -seg_all[:, 0]]) / len_all[:, None]
    # A zero-length segment (skipped below) gets a finite dummy normal so its
    # probes, never read, do not break the per-point lookups.
    nrm_all[~np.isfinite(nrm_all).all(axis=1)] = 0.0
    mid_all = (pts[:nseg, :2] + pts[(np.arange(nseg) + 1) % len(pts), :2]) / 2.0
    cut_all = np.zeros(nseg, dtype=bool)
    if cuts:
        look_all = mid_all + nrm_all * 1.0
        for f in cuts:
            cut_all |= f.contains(look_all[:, 0], look_all[:, 1], 0.3)
    probe_all = mid_all - nrm_all * SIDEWALK_PROBE_M
    near_all = ctx.vehicle_index.nearest_many(probe_all[:, 0], probe_all[:, 1])
    # The edge of a junction's fill runs from one street's kerb to the next one's, and
    # where a narrow street leaves a wide one nearly straight on it lies along the wide
    # street's kerb line for metres, well outside the narrow street's own width. Such a
    # piece (off the kerb line of the road nearest to it) goes with the kerb it
    # continues: it takes the road of the piece before or after it that runs on into it
    # without a corner.
    heading_all = np.arctan2(seg_all[:, 1], seg_all[:, 0])
    owner = ctx.vehicle_index.data[:, 5]
    loose = [
        near is not None and near.clearance > KERB_OFF_LINE_M - SIDEWALK_PROBE_M
        for near in near_all
    ]
    taken = [False] * nseg
    for order, step in ((range(nseg), -1), (range(nseg - 1, -1, -1), 1)):
        for i in order:
            j = (i + step) % nseg if closed else i + step
            mine, theirs = near_all[i], near_all[j] if 0 <= j < nseg and j != i else None
            if not loose[i] or taken[i] or mine is None or theirs is None:
                continue
            if loose[j] and not taken[j]:
                continue
            if owner[theirs.segment] == owner[mine.segment]:
                continue
            if len_all[i] < 1e-6 or len_all[j] < 1e-6:
                continue
            turn = abs((heading_all[j] - heading_all[i] + math.pi) % (2 * math.pi) - math.pi)
            if turn < math.radians(CORNER_DEG):
                near_all[i] = theirs
                taken[i] = True
    beside_probes = (mid_all[:, None, :] + nrm_all[:, None, :] * BESIDE_DD[None, :, None]).reshape(
        -1, 2
    )
    beside_clear = ctx.walk_index.clearance(beside_probes[:, 0], beside_probes[:, 1]).reshape(
        nseg, -1
    )
    beside_rows = beside_probes.reshape(nseg, -1, 2)
    want: list[tuple[int, float, float]] = []
    for i in range(nseg):
        seg = seg_all[i]
        length = float(len_all[i])
        if length < 1e-6:
            continue
        nrm = nrm_all[i]
        mid = mid_all[i]
        if cuts and cut_all[i]:
            cuts_m.append(length)
            continue
        near = near_all[i]
        if near is None:
            continue
        e = ctx.vehicle_edges[int(ctx.vehicle_index.data[near.segment, 5])]
        if e.highway in NOT_STREET or e.bridge:
            continue
        side = (
            "left" if near.tx * (mid[1] - near.py) - near.ty * (mid[0] - near.px) > 0 else "right"
        )
        tagged = _tag_side(e, side)
        if tagged is False:
            continue
        rule = ctx.style.sidewalk(ctx.kinds.get(e.id, "rural"), roadlook.group_of(e))
        rule_w = rule.width_m if rule is not None else (1.5 if tagged else 0.0)
        kerb = rule.kerb_m if rule is not None else 0.15
        # A mapped walk alongside, on the outer side.
        d_in, d_out, beside = _walk_beside(
            ctx.walk_index,
            ctx.walk_edges,
            mid,
            nrm,
            seg / length,
            probes=beside_rows[i],
            clear=beside_clear[i],
        )
        if d_in is not None and d_out is not None and beside is not None:
            street_walk = rule_w > 0 or bool(tagged) or beside.subclass == "sidewalk"
            if not street_walk:
                w = 0.0
            elif d_in <= ctx.style.join_gap_m:
                # The mapped sidewalk is at the kerb: it becomes the kerbed sidewalk.
                w = min(max(d_out, rule_w), ctx.style.join_max_width_m)
                joined[i] = True
            else:
                # The mapped sidewalk runs further out (a verge between): a kerb.
                w = KERB_STONE_M
        else:
            w = rule_w
        if w <= 0:
            continue
        want.append((i, w, kerb))
    # Stay off other carriageways (all the segments' probes in one lookup).
    dds = [np.arange(0.25, w + 0.01, 0.25) for _, w, _ in want]
    if want:
        all_probes = np.concatenate(
            [
                mid_all[i][None, :] + nrm_all[i][None, :] * dd[:, None]
                for (i, _, _), dd in zip(want, dds, strict=True)
            ]
        )
        all_hit = ctx.ground.on_carriage(all_probes[:, 0], all_probes[:, 1])
        at = 0
        for (i, w, kerb), dd in zip(want, dds, strict=True):
            hit = all_hit[at : at + len(dd)]
            at += len(dd)
            if hit.any():
                w = float(dd[int(np.argmax(hit))]) - 0.3
            if w < KERB_STONE_M:
                continue
            widths[i] = w
            kerbs[i] = kerb
    # Smooth the widths along the chain (median of 5) and cut into runs.
    if nseg >= 5:
        pad = np.pad(widths, 2, mode="wrap" if closed else "edge")
        stack = np.stack([pad[k : k + nseg] for k in range(5)])
        smooth = np.median(stack, axis=0)
        widths = np.where(widths > 0, np.maximum(smooth, KERB_STONE_M), 0.0)
    # A run of kerb is drawn face by face: between two corners of the kerb line it has
    # one width (the median of its pieces), so a wide sidewalk and a narrow one that
    # meet round a corner each keep their own.
    drawn: list[tuple[F64, F64, F64, float, bool, bool]] = []
    for a, n_all in _runs(widths > 0, closed):
        idx_all = [(a + k) % nseg for k in range(n_all)]
        whole = pts[[(a + k) % len(pts) for k in range(n_all + 1)]]
        if float(np.hypot(*np.diff(whole[:, :2], axis=0).T).sum()) < MIN_RUN_M:
            continue
        ring = closed and n_all == nseg
        shift, faces = _faces(whole[:, :2], ring)
        if shift:
            idx_all = idx_all[shift:] + idx_all[:shift]
            a = (a + shift) % nseg
        face_w = _face_widths(
            [float(np.median(widths[idx_all[k0:k1]])) for k0, k1 in faces],
            [float(len_all[idx_all[k0:k1]].sum()) for k0, k1 in faces],
        )
        # Faces of one width (a kerb stone, or a sidewalk) go on as one strip.
        first = 0
        for nxt in range(1, len(faces) + 1):
            if nxt < len(faces) and face_w[nxt] == face_w[first]:
                continue
            k0, k1 = faces[first][0], faces[nxt - 1][1]
            w = face_w[first]
            first = nxt
            idx = idx_all[k0:k1]
            vidx = [(a + k) % len(pts) for k in range(k0, k1 + 1)]
            run_pts = pts[vidx]
            keep = _kerb_keep(run_pts)
            drawn.append(
                (
                    run_pts[keep],
                    off[vidx][keep],
                    np.full(len(keep), w),
                    float(np.max(kerbs[idx])),
                    w <= KERB_STONE_M + 1e-6,
                    bool(joined[idx].mean() > 0.5),
                )
            )
    guarded = _off_the_road(ctx.ground, [(p, o, w) for p, o, w, _, _, _ in drawn])
    for (_, _, _, kerb, is_stone, is_joined), parts in zip(drawn, guarded, strict=True):
        for part_pts, part_off, part_w in parts:
            _sidewalk_strip(b, ctx.ground, part_pts, part_off, part_w, kerb, ctx.style, is_stone)
            length = float(np.hypot(*np.diff(part_pts[:, :2], axis=0).T).sum())
            if is_stone:
                adds.append(("kerb_only_m", length))
            else:
                adds.append(("sidewalk_m", length))
                if is_joined:
                    adds.append(("joined_m", length))
            mid = part_pts[:, :2] + part_off * (part_w / 2.0)[:, None]
            for k in range(len(mid) - 1):
                half = float(max(part_w[k], part_w[k + 1])) / 2.0 + SIDE_STRIP_PAD_M
                strips.append((*mid[k], *mid[k + 1], half, 0))


KERB_OFF_LINE_M = 0.3
"""A kerb piece this far or more outside the width of the road nearest to it is not on
that road's kerb line (the edge of a junction's fill)."""
CORNER_DEG = 30.0
"""The kerb line turns a corner where it turns by this or more at one point (as the road
surface's ``CONTINUATION_MAX_DEG``: less is the same street going on)."""


def _faces(xy: F64, ring: bool) -> tuple[int, list[tuple[int, int]]]:
    """A run of kerb (its points; on a ``ring`` the last is the first again) cut at its
    corners into faces: (pieces to turn a ring by so that it starts at a corner, the
    faces as (first piece, one past the last) after that turn)."""
    n = len(xy) - 1
    d = np.diff(xy, axis=0)
    length = np.hypot(d[:, 0], d[:, 1])
    heading = np.arctan2(d[:, 1], d[:, 0])
    for k in range(n):
        # A piece without length turns nothing: it heads as the piece before it.
        if length[k] < 1e-6:
            heading[k] = heading[k - 1] if k else heading[int(np.argmax(length >= 1e-6))]
    turn = np.abs((np.diff(heading) + math.pi) % (2 * math.pi) - math.pi)
    corners = [k + 1 for k in np.flatnonzero(turn >= math.radians(CORNER_DEG)).tolist()]
    shift = 0
    if ring:
        wrap = abs((heading[0] - heading[-1] + math.pi) % (2 * math.pi) - math.pi)
        if wrap < math.radians(CORNER_DEG) and corners:
            shift = corners[0]
            corners = [k - shift for k in corners[1:]] + [k + n - shift for k in corners[:1]]
            corners = [k for k in corners if 0 < k < n]
    cuts = [0, *corners, n]
    return shift, list(itertools.pairwise(cuts))


def _face_widths(median: Sequence[float], length: Sequence[float]) -> list[float]:
    """The width of each face of a run from the median of its own pieces. A face shorter
    than ``MIN_RUN_M`` (the cut corner between two streets) is no face of its own: it
    takes the narrower of the nearest long faces either side, or, in a run without a
    long face, all take the run's median."""
    long = [k for k, m in enumerate(length) if m >= MIN_RUN_M]
    if not long:
        return [float(np.median(np.asarray(median)))] * len(median)
    out = list(median)
    for k in range(len(out)):
        if length[k] >= MIN_RUN_M:
            continue
        before = [j for j in long if j < k]
        after = [j for j in long if j > k]
        near = [median[j] for j in (before[-1:] + after[:1])]
        out[k] = min(near)
    return out


GUARD_STEP_M = 0.5
"""The guard tests a sidewalk against the carriageway this often along its kerb."""
GUARD_CLEAR_M = 0.3
"""A sidewalk is drawn to this short of the first carriageway found across it (as the
rule for a whole kerb piece's width, above)."""
GUARD_MIN_RUN_M = 1.0
"""What is left of a run between two places with no room for a kerb is drawn only when
it is at least this long."""


def _off_the_road(
    ground: _Ground, runs: Sequence[tuple[F64, F64, F64]]
) -> list[list[tuple[F64, F64, F64]]]:
    """The guard that keeps a kerbed sidewalk off the drawn carriageway
    (docs/spikes/112). ``runs``: the kerb points, mitred offsets and the width at each
    point of every run as it would be drawn. For each run its parts as (points, offsets,
    widths): the run itself where all of it is clear.

    A kerb piece's width is measured across its middle only, and a corner stands on a
    mitred offset of up to twice the width: where two streets leave at an acute angle,
    or the road's outline turns in at a junction mouth, the strip or its corner lay on
    the other carriageway. So every ``GUARD_STEP_M`` along the kerb, and along the mitre
    at every point, the strip is probed across its width; where a carriageway is found
    it is narrowed to ``GUARD_CLEAR_M`` short of it (which also holds the mitre there),
    and where less than a kerb stone is left the run ends. Points are added only where
    the width changes, so a clear run keeps its points."""
    probes: list[F64] = []
    plans: list[tuple[F64, list[tuple[F64, F64, F64]]]] = []
    for pts, off, wv in runs:
        w_max = float(wv.max())
        dd = np.arange(0.25, w_max + 0.01, 0.25)
        if dd.size == 0 or dd[-1] < w_max - 1e-6:
            dd = np.append(dd, w_max)
        xy = pts[:, :2]
        probes.append((xy[:, None, :] + off[:, None, :] * dd[None, :, None]).reshape(-1, 2))
        cells: list[tuple[F64, F64, F64]] = []
        for k in range(len(pts) - 1):
            seg = xy[k + 1] - xy[k]
            length = float(np.hypot(seg[0], seg[1]))
            if length < 1e-6:
                cells.append((np.zeros(0), np.zeros(2), np.zeros(0)))
                continue
            count = max(1, math.ceil(length / GUARD_STEP_M))
            t = (np.arange(count) + 0.5) / count
            nrm = np.array([seg[1], -seg[0]]) / length
            at = xy[k][None, :] + seg[None, :] * t[:, None]
            probes.append((at[:, None, :] + nrm[None, None, :] * dd[None, :, None]).reshape(-1, 2))
            cells.append((t, nrm, wv[k] + (wv[k + 1] - wv[k]) * t))
        plans.append((dd, cells))
    out: list[list[tuple[F64, F64, F64]]] = []
    if not probes:
        return out
    every = np.concatenate(probes)
    hit_all = ground.on_carriage(every[:, 0], every[:, 1])
    at_probe = 0

    def room(want: F64, dd: F64) -> F64:
        """The width that fits at each probed place: the one wanted, or to short of the
        first carriageway found within it."""
        nonlocal at_probe
        n = want.size
        hit = hit_all[at_probe : at_probe + n * dd.size].reshape(n, dd.size)
        at_probe += n * dd.size
        hit = hit & (dd[None, :] <= want[:, None] + 1e-6)
        first = dd[np.argmax(hit, axis=1)] - GUARD_CLEAR_M
        fits: F64 = np.where(hit.any(axis=1), np.minimum(first, want), want)
        return fits

    for (pts, off, wv), (dd, cells) in zip(runs, plans, strict=True):
        corner = room(wv, dd)
        along = [room(want, dd) for _, _, want in cells]
        if bool((corner >= wv).all()) and all(
            bool((fits >= want).all()) for fits, (_, _, want) in zip(along, cells, strict=True)
        ):
            out.append([(pts, off, wv)])
            continue
        # The run as places in order: its points and, between them, the probed places
        # that are narrowed or stand next to a narrowed one.
        p_out: list[F64] = []
        o_out: list[F64] = []
        w_out: list[float] = []
        for k in range(len(pts)):
            p_out.append(pts[k])
            o_out.append(off[k])
            w_out.append(float(corner[k]))
            if k == len(pts) - 1:
                break
            t, nrm, want = cells[k]
            if t.size == 0:
                continue
            fits = along[k]
            narrow = fits < want
            near = narrow.copy()
            near[1:] |= narrow[:-1]
            near[:-1] |= narrow[1:]
            near[0] |= bool(corner[k] < wv[k])
            near[-1] |= bool(corner[k + 1] < wv[k + 1])
            for i in np.flatnonzero(near):
                p_out.append(pts[k] + (pts[k + 1] - pts[k]) * float(t[i]))
                o_out.append(nrm)
                w_out.append(float(fits[i]))
        all_p = np.array(p_out)
        all_o = np.array(o_out)
        all_w = np.array(w_out)
        parts: list[tuple[F64, F64, F64]] = []
        for a, n_run in _runs(all_w >= KERB_STONE_M - 1e-9, closed=False):
            sl = slice(a, a + n_run)
            if n_run < 2:
                continue
            length = float(np.hypot(*np.diff(all_p[sl, :2], axis=0).T).sum())
            if length < GUARD_MIN_RUN_M:
                continue
            parts.append((all_p[sl], all_o[sl], all_w[sl]))
        out.append(parts)
    return out


SIDE_STRIP_PAD_M = 0.1
"""The sidewalk strips the walks keep off are this much wider than the drawn walk."""
BESIDE_DD = np.arange(0.0, 8.0 + 0.01, 0.25)
"""``_walk_beside``'s probe distances at its default reach."""
KERB_CUT_REACH_M = 2.0
KERB_CUT_STEP_M = 0.5
FORECOURT_ROAD_OVERLAP_M = 0.5
"""The drawn driveway runs this far onto the road (as ``forecourts.ROAD_OVERLAP_M``)."""


def _ring_near(ring_pts: F64, pts: F64, reach: float = 30.0) -> bool:
    lo = ring_pts.min(axis=0) - reach
    hi = ring_pts.max(axis=0) + reach
    p = pts[:, :2]
    inside = (p[:, 0] >= lo[0]) & (p[:, 0] <= hi[0]) & (p[:, 1] >= lo[1]) & (p[:, 1] <= hi[1])
    return bool(inside.any())


def _densify_closed(pts: F64, closed: bool, step: float) -> F64:
    """Points (x, y, z) of a chain with extra points at most ``step`` apart."""
    ring = np.vstack([pts, pts[:1]]) if closed else pts
    out = [ring[:1]]
    for a, c in itertools.pairwise(ring):
        n = max(1, math.ceil(float(np.hypot(*(c[:2] - a[:2]))) / step))
        t = np.linspace(0.0, 1.0, n + 1)[1:]
        out.append(a[None, :] + (c - a)[None, :] * t[:, None])
    dense = np.vstack(out)
    return dense[:-1] if closed else dense


def _kerb_keep(
    pts: F64, tol: float = 0.03, turn_deg: float = 3.0, most: float = 25.0
) -> NDArray[np.int64]:
    """Vertices of a kerb run to keep: ends, turns over ``turn_deg``, and enough others
    that the kerb's height stays within ``tol`` and no piece is longer than ``most``."""
    n = len(pts)
    keep = np.zeros(n, dtype=bool)
    keep[0] = keep[-1] = True
    if n <= 2:
        return np.flatnonzero(keep)
    d = np.diff(pts[:, :2], axis=0)
    ang = np.arctan2(d[:, 1], d[:, 0])
    turn = np.abs((np.diff(ang) + math.pi) % (2 * math.pi) - math.pi)
    keep[1:-1] |= turn > math.radians(turn_deg)
    s = _polyline_s(pts)
    kept = np.flatnonzero(keep)
    stack = [(int(a), int(c)) for a, c in itertools.pairwise(kept)]
    while stack:
        a, c = stack.pop()
        if c <= a + 1:
            continue
        t = (s[a + 1 : c] - s[a]) / max(s[c] - s[a], 1e-9)
        dev = np.abs(pts[a + 1 : c, 2] - (pts[a, 2] + t * (pts[c, 2] - pts[a, 2])))
        k = int(np.argmax(dev))
        if dev[k] > tol or s[c] - s[a] > most:
            m = a + 1 + k
            if dev[k] <= tol:
                # Too long but straight: cut at the vertex nearest the middle (cutting at
                # the first one kept nearly every vertex of a straight kerb).
                m = a + 1 + int(np.argmin(np.abs(s[a + 1 : c] - (s[a] + s[c]) / 2)))
            keep[m] = True
            stack += [(a, m), (m, c)]
    out: NDArray[np.int64] = np.flatnonzero(keep)
    return out


def _runs(mask: NDArray[np.bool_], closed: bool) -> list[tuple[int, int]]:
    """(start, length) of runs of True; on a closed chain a run may wrap."""
    n = len(mask)
    if not mask.any():
        return []
    if mask.all():
        return [(0, n)]
    start = 0
    if closed:
        start = int(np.argmin(mask))  # begin on a False so no run wraps over the start
    out = []
    k = 0
    while k < n:
        i = (start + k) % n
        if mask[i]:
            m = 0
            while k + m < n and mask[(start + k + m) % n]:
                m += 1
            out.append((i, m))
            k += m
        else:
            k += 1
    return out


def _walk_beside(
    walk_index: SegmentIndex,
    walk_edges: Sequence[RoadEdge],
    mid: F64,
    nrm: F64,
    along: F64,
    reach: float = 8.0,
    *,
    probes: F64 | None = None,
    clear: F64 | None = None,
) -> tuple[float | None, float | None, RoadEdge | None]:
    """(inner, outer) distance from the kerb point ``mid`` along ``nrm`` of a mapped
    walk running beside the kerb (within 35 degrees of it) and the walk, or Nones.
    ``probes`` and ``clear``: the probe points and their clearances, when the caller
    measured them already (for the default ``reach``)."""
    dd = np.arange(0.0, reach + 0.01, 0.25)
    if probes is None or clear is None:
        probes = mid[None, :] + nrm[None, :] * dd[:, None]
        clear = walk_index.clearance(probes[:, 0], probes[:, 1])
    inside = clear <= 0.0
    if not inside.any():
        return None, None, None
    k = int(np.argmax(inside))
    near = walk_index.nearest(float(probes[k, 0]), float(probes[k, 1]))
    if near is None or abs(near.tx * along[0] + near.ty * along[1]) < math.cos(math.radians(35)):
        return None, None, None
    m = k
    while m + 1 < len(dd) and inside[m + 1]:
        m += 1
    edge = walk_edges[int(walk_index.data[near.segment, 5])]
    return float(dd[k]), float(dd[m]) + 0.25, edge


def _sidewalk_strip(
    b: _Builder,
    ground: _Ground,
    pts: F64,
    off: F64,
    widths: F64,
    kerb: float,
    style: StreetStyle,
    stone: bool = False,
) -> None:
    """One kerbed sidewalk run: the kerb face, the top and the outer face. ``widths``:
    the strip's width at each point; ``stone``: a kerb stone only (the kerb's look on
    top)."""
    z_edge = pts[:, 2]
    inner = np.column_stack([pts[:, :2], z_edge + kerb])
    outer_xy = pts[:, :2] + off * widths[:, None]
    g_out = ground.surface(outer_xy[:, 0], outer_xy[:, 1])
    fall = np.minimum(CROSS_FALL * widths, kerb)
    z_out = np.clip(g_out + style.walk_lift_m, z_edge + kerb - fall, z_edge + kerb + fall)
    outer = np.column_stack([outer_xy, z_out])
    base = np.column_stack([pts[:, :2], z_edge])
    look_top = LOOK["kerb"] if stone else LOOK["sidewalk"]
    s = _polyline_s(pts)
    up = (0.0, 0.0, 1.0)
    for k in range(len(pts) - 1):
        mid = (pts[k, :2] + pts[k + 1, :2]) / 2
        tile = b.tile_of(float(mid[0]), float(mid[1]))
        seg = pts[k + 1, :2] - pts[k, :2]
        nrm = np.array([seg[1], -seg[0], 0.0]) / max(float(np.hypot(*seg)), 1e-9)
        # Top (world UVs).
        quad = np.array([inner[k], outer[k], outer[k + 1], inner[k + 1]])
        b.quad(tile, quad, quad[:, :2].copy(), look_top, up, collide=Surface.PAVED)
        # Kerb face towards the road.
        face = np.array([base[k], base[k + 1], inner[k + 1], inner[k]])
        uv = np.array([[s[k], kerb], [s[k + 1], kerb], [s[k + 1], 0.0], [s[k], 0.0]])
        b.quad(tile, face, uv, LOOK["kerb"], -nrm, collide=Surface.PAVED)
        # Outer face down to lower ground (drawn only).
        lo0 = min(g_out[k], z_out[k]) - SKIRT_BURY_M
        lo1 = min(g_out[k + 1], z_out[k + 1]) - SKIRT_BURY_M
        if z_out[k] - g_out[k] > 0.05 or z_out[k + 1] - g_out[k + 1] > 0.05:
            face = np.array(
                [outer[k], outer[k + 1], [*outer[k + 1, :2], lo1], [*outer[k, :2], lo0]]
            )
            uv = np.array(
                [
                    [s[k], 0.0],
                    [s[k + 1], 0.0],
                    [s[k + 1], z_out[k + 1] - lo1],
                    [s[k], z_out[k] - lo0],
                ]
            )
            b.quad(tile, face, uv, LOOK["kerb"], nrm, collide=None)
    # End faces (where the sidewalk stops at a mouth).
    for k, sign in ((0, -1.0), (len(pts) - 1, 1.0)):
        t = pts[min(k + 1, len(pts) - 1), :2] - pts[max(k - 1, 0), :2]
        t = t / max(float(np.hypot(*t)), 1e-9)
        lo = min(z_edge[k], g_out[k]) - SKIRT_BURY_M
        face = np.array([base[k], [*outer[k, :2], lo], outer[k], inner[k]])
        face[0, 2] = lo
        width = float(widths[k])
        uv = np.array([[0.0, kerb], [width, kerb], [width, 0.0], [0.0, 0.0]])
        tile = b.tile_of(float(pts[k, 0]), float(pts[k, 1]))
        b.quad(tile, face, uv, LOOK["kerb"], (t[0] * sign, t[1] * sign, 0.0), collide=None)


# --------------------------------------------------------------------------------------
# Walks
# --------------------------------------------------------------------------------------


def _walks(
    b: _Builder,
    ground: _Ground,
    style: StreetStyle,
    walk_edges: Sequence[RoadEdge],
    walk_width: Mapping[str, float],
    side_index: SegmentIndex,
    graph: RoadGraph,
    counts: dict[str, float],
    walk_lines: list[tuple[F64, float]],
) -> None:
    drawn_m = 0.0
    drawn_edges = 0
    absorbed_m = 0.0
    on_road_m = 0.0
    # Paths alone in the woods or the hills with no surface tag are drawn as dirt, by the
    # rule a story course counts trail by (``roadlook.LONE_TRAIL``).
    lone = lone_trail_ids(graph)
    dirt_m = 0.0
    ends: dict[str, list[tuple[float, int, float]]] = {}
    for e in sorted(walk_edges, key=lambda x: x.id):
        beat()
        w = walk_width[e.id]
        role = style.walk_role(e.surface, e.id in lone)
        look = LOOK[role]
        lift = style.walk_lift_m + 0.002 * look
        pts = _densify(np.asarray(e.points, dtype=np.float64), WALK_STEP_M)
        on_road = ground.on_carriage(pts[:, 0], pts[:, 1])
        absorbed = side_index.clearance(pts[:, 0], pts[:, 1]) <= 0.0
        keep = ~on_road & ~absorbed
        seglen = np.hypot(*np.diff(pts, axis=0).T)
        on_road_m += float(seglen[(on_road[:-1] & on_road[1:])].sum())
        absorbed_m += float(seglen[(absorbed[:-1] & absorbed[1:]) & ~on_road[:-1]].sum())
        k = 0
        any_drawn = False
        while k < len(pts):
            if not keep[k]:
                k += 1
                continue
            m = k
            while m + 1 < len(pts) and keep[m + 1]:
                m += 1
            run = pts[k : m + 1]
            # Carry an end that stops at a carriageway to the carriageway's edge.
            if k > 0 and on_road[k - 1]:
                run = np.vstack([_edge_point(ground, pts[k], pts[k - 1]), run])
            if m + 1 < len(pts) and on_road[m + 1]:
                run = np.vstack([run, _edge_point(ground, pts[m], pts[m + 1])])
            if len(run) >= 2 and _polyline_s(run)[-1] >= 0.3:
                run = _thin(run)
                draped = _ribbon_on_ground(ground, run, w / 2.0, lift)
                if draped is not None:
                    _tile_add(b, draped[0], draped[1], look, None)
                    drawn_m += float(_polyline_s(run)[-1])
                    if role in UNPAVED_ROLES:
                        dirt_m += float(_polyline_s(run)[-1])
                    walk_lines.append((run.copy(), w / 2.0))
                    any_drawn = True
            k = m + 1
        if any_drawn:
            drawn_edges += 1
            if keep[0]:
                ends.setdefault(e.start, []).append((w, look, lift))
            if keep[-1]:
                ends.setdefault(e.end, []).append((w, look, lift))
    # Pads where walks meet.
    pads = 0
    for node_id, here in sorted(ends.items()):
        if len(here) < 2:
            continue
        node = graph.node(node_id)
        w, look, lift = max(here)
        ang = (np.arange(PAD_SIDES) + 0.5) * 2 * math.pi / PAD_SIDES
        ring = np.column_stack([node.x + w / 2 * np.cos(ang), node.y + w / 2 * np.sin(ang)])
        verts = np.vstack([[node.x, node.y], ring])
        tris = np.array(
            [(0, 1 + i, 1 + (i + 1) % PAD_SIDES) for i in range(PAD_SIDES)], dtype=np.int64
        )
        z = ground.surface(verts[:, 0], verts[:, 1]) + lift + 0.001
        if float(np.ptp(z)) > PAD_FLAT_M:
            draped = _drape(ground, verts, tris, lift + 0.001)
        else:
            p3 = np.column_stack([verts, np.full(len(verts), float(z.max()))])
            draped = (p3[tris], verts[tris])
        if draped is not None:
            _tile_add(b, draped[0], draped[1], look, None)
            pads += 1
    counts["walks_drawn_m"] = round(drawn_m, 1)
    counts["walks_drawn_unpaved_m"] = round(dirt_m, 1)
    counts["walks_drawn_edges"] = float(drawn_edges)
    counts["walks_on_carriageway_m"] = round(on_road_m, 1)
    counts["walks_taken_by_sidewalks_m"] = round(absorbed_m, 1)
    counts["walk_pads"] = float(pads)


WALK_SAMPLE_M = 1.0
"""Walks are laid on the ground from samples this far apart along them."""
WALK_TOL_M = 0.015
"""A walk's surface stays within this of the ground plus its lift (well inside the lift,
so the ground never shows through)."""
WALK_PIECE_M = 25.0
"""Longest straight piece of a walk between two vertices."""
WALK_BEND_M = 0.05
"""A walk keeps the vertices of its line that matter to within this much sideways."""
PAD_FLAT_M = 0.02
"""A pad where walks meet is one flat polygon when the ground under it varies less."""


def _ribbon_on_ground(
    ground: _Ground, run: F64, half: float, lift: float
) -> tuple[F64, F64] | None:
    """A walk strip along ``run`` laid on the ground (terrain and road verges) with as few
    pieces as keep it within ``WALK_TOL_M`` of the ground plus ``lift``: vertices at the
    run's own bends and where the ground's slope changes, none in between. Returns
    (triangles (n, 3, 3), UVs (n, 3, 2) in world metres) like ``_drape``."""
    s_run = _polyline_s(run)
    if s_run[-1] < 1e-6:
        return None
    n = max(2, math.ceil(s_run[-1] / WALK_SAMPLE_M) + 1)
    s = np.unique(np.concatenate([np.linspace(0.0, s_run[-1], n), s_run]))
    pts = np.column_stack([np.interp(s, s_run, run[:, 0]), np.interp(s, s_run, run[:, 1])])
    p3 = np.column_stack([pts, np.zeros(len(pts))])
    off = offsets(p3, False)
    lines = [pts - off * half, pts, pts + off * half]
    z = [ground.surface(q[:, 0], q[:, 1]) + lift for q in lines]
    corner = np.isin(s, s_run[_keep_path(run, WALK_BEND_M)])
    keep = corner.copy()
    for zz in z:
        keep |= _keep_profile(s, zz, tol=WALK_TOL_M, most=WALK_PIECE_M)
    idx = np.flatnonzero(keep)
    # A middle line only where the ground across the walk is not flat.
    across = float(np.max(np.abs(z[1] - (z[0] + z[2]) / 2.0)))
    use = (0, 1, 2) if across > WALK_TOL_M else (0, 2)
    rows = [np.column_stack([lines[k][idx], z[k][idx]]) for k in use]
    tris: list[F64] = []
    for a in range(len(idx) - 1):
        for r in range(len(rows) - 1):
            p00, p01 = rows[r][a], rows[r][a + 1]
            p10, p11 = rows[r + 1][a], rows[r + 1][a + 1]
            for t in ((p00, p10, p11), (p00, p11, p01)):
                tri = np.array(t)
                area = (tri[1, 0] - tri[0, 0]) * (tri[2, 1] - tri[0, 1]) - (
                    tri[1, 1] - tri[0, 1]
                ) * (tri[2, 0] - tri[0, 0])
                if abs(area) < 1e-9:
                    continue
                tris.append(tri if area > 0 else tri[[0, 2, 1]])
    if not tris:
        return None
    out = np.asarray(tris)
    return out, out[:, :, :2].copy()


def _keep_path(pts: F64, tol: float) -> NDArray[np.bool_]:
    """Vertices of a line to keep so it stays within ``tol`` sideways (Douglas-Peucker
    in plan)."""
    keep = np.zeros(len(pts), dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, c = stack.pop()
        if c <= a + 1:
            continue
        d = pts[c, :2] - pts[a, :2]
        ln = float(np.hypot(*d))
        rel = pts[a + 1 : c, :2] - pts[a, :2]
        if ln < 1e-9:
            dev = np.hypot(rel[:, 0], rel[:, 1])
        else:
            dev = np.abs(rel[:, 0] * d[1] - rel[:, 1] * d[0]) / ln
        k = int(np.argmax(dev))
        if dev[k] > tol:
            m = a + 1 + k
            keep[m] = True
            stack += [(a, m), (m, c)]
    return keep


def _thin(run: F64, step: float = 5.0) -> F64:
    """Keep the run's own corners and points about every ``step`` metres."""
    if len(run) <= 2:
        return run
    keep = [0]
    acc = 0.0
    # Each step's length and each corner's turn measured for all at once: the same
    # element-wise arithmetic as one point at a time.
    d = run[1:] - run[:-1]
    hyp = np.hypot(d[:, 0], d[:, 1])
    turn = np.abs(d[:-1, 0] * d[1:, 1] - d[:-1, 1] * d[1:, 0]) / np.maximum(
        hyp[:-1] * hyp[1:], 1e-12
    )
    steps = hyp.tolist()
    turns = turn.tolist()
    for k in range(1, len(run) - 1):
        acc += steps[k - 1]
        if acc >= step or turns[k - 1] > 0.05:
            keep.append(k)
            acc = 0.0
    keep.append(len(run) - 1)
    out: F64 = run[keep]
    return out


def _edge_point(ground: _Ground, inside_off: F64, on_road: F64) -> F64:
    """The carriageway's edge between a point off it and a point on it (bisection)."""
    a, c = np.asarray(inside_off, dtype=np.float64), np.asarray(on_road, dtype=np.float64)
    for _ in range(8):
        m = (a + c) / 2
        if ground.on_carriage(np.array([m[0]]), np.array([m[1]]))[0]:
            c = m
        else:
            a = m
    out: F64 = c
    return out


# --------------------------------------------------------------------------------------
# Stairs
# --------------------------------------------------------------------------------------


def _rails_from_tags(e: RoadEdge) -> tuple[bool, bool] | None:
    tag = (e.handrail or "").lower()
    if not tag:
        return None
    if tag in ("no", "none"):
        return (False, False)
    if tag == "left":
        return (True, False)
    if tag == "right":
        return (False, True)
    return (True, True)


def _steps_edge(
    b: _Builder,
    ground: _Ground,
    style: StreetStyle,
    spec: StairSpec,
    e: RoadEdge,
    ped_z: dict[str, tuple[F64, F64]],
    side_index: SegmentIndex | None = None,
) -> StairInfo | None:
    full = np.asarray(e.points, dtype=np.float64)
    width = _walk_width(e, style)
    # Mapped steps usually end on the road's centre line: the stair stops at the kerb
    # or the sidewalk it reaches, never on the carriageway (docs/spikes/30).
    trimmed = _trim_ends_at_street(full, ground.carriage, side_index)
    if trimmed is None:
        return None
    pts, s_off, cut = trimmed
    ext = (not cut[0], not cut[1])
    plan = plan_stair(pts, ground.surface, spec, extend=ext)
    count = e.step_count
    if count:
        riser = plan.rise_m / count
        if 0.1 <= riser <= 0.22:
            plan = plan_stair(pts, ground.surface, replace(spec, riser_m=riser), extend=ext)
    rails = _rails_from_tags(e)
    if rails is None:
        both = plan.rise_m > style.rail_rise_m
        if both and style.rail_both_m > 0 and width < style.rail_both_m:
            rails = (False, True)
        else:
            rails = (both, both)
    add_stair(b, ground, plan, width, rails, style.rail_height_m)
    cum = _polyline_s(full)
    ped_z[e.id] = (cum, plan.collision_z(cum - s_off))
    mid = pts[len(pts) // 2]
    return StairInfo(
        e.id,
        float(mid[0]),
        float(mid[1]),
        float(cum[-1]),
        round(plan.rise_m, 2),
        plan.risers,
        int(rails[0]) + int(rails[1]),
        round(sum(plan.extended_m), 2),
    )


def add_stair(
    b: _Builder,
    ground: _Ground,
    plan: StairPlan,
    width: float,
    rails: tuple[bool, bool],
    rail_height: float,
    *,
    lift: float = 0.06,
    walk_look: int = LOOK["walk"],
) -> None:
    """The stair's treads, risers, sides, sloped walks, collision ramp and rails."""
    half = width / 2.0
    up = np.array([0.0, 0.0, 1.0])
    steps_look = LOOK["steps"]

    def frame(s: float) -> tuple[F64, F64, F64]:
        p, t = plan.point(s)
        n = np.array([t[1], -t[0]])  # right of travel
        return p, t, n

    # Treads and the faces between surface pieces.
    pieces: list[tuple[float, float, float | None]] = [(tr.s0, tr.s1, tr.z) for tr in plan.treads]
    pieces += [(r0, r1, None) for r0, r1 in plan.ramps]
    pieces.sort()
    for s0, s1, z in pieces:
        if z is not None:
            p0, _t0, n0 = frame(s0)
            p1, _t1, n1 = frame(s1)
            q = np.array(
                [
                    [*(p0 - n0 * half), z],
                    [*(p0 + n0 * half), z],
                    [*(p1 + n1 * half), z],
                    [*(p1 - n1 * half), z],
                ]
            )
            tile = b.tile_of(float(p0[0]), float(p0[1]))
            b.quad(tile, q, q[:, :2].copy(), steps_look, up, collide=None)
        else:
            ss = np.unique(np.concatenate([[s0, s1], plan.s[(plan.s > s0) & (plan.s < s1)]]))
            zz = np.interp(ss, plan.s, plan.envelope) + lift
            keep = _keep_profile(ss, zz)
            ss, zz = ss[keep], zz[keep]
            for k in range(len(ss) - 1):
                p0, _, n0 = frame(float(ss[k]))
                p1, _, n1 = frame(float(ss[k + 1]))
                q = np.array(
                    [
                        [*(p0 - n0 * half), zz[k]],
                        [*(p0 + n0 * half), zz[k]],
                        [*(p1 + n1 * half), zz[k + 1]],
                        [*(p1 - n1 * half), zz[k + 1]],
                    ]
                )
                tile = b.tile_of(float(p0[0]), float(p0[1]))
                b.quad(tile, q, q[:, :2].copy(), walk_look, up, collide=None)
                _sides(
                    b, ground, plan, float(ss[k]), float(ss[k + 1]), zz[k : k + 2], half, steps_look
                )
    # Stringers: one cheek wall per side of each flight, its top along the nosings
    # (the collision ramp), down to the ground.
    flights: list[list[float]] = []
    for tr in plan.treads:
        if flights and abs(tr.s0 - flights[-1][1]) < 1e-3:
            flights[-1][1] = tr.s1
        else:
            flights.append([tr.s0, tr.s1])
    cp = plan.collision
    for f0, f1 in flights:
        ss = np.unique(np.concatenate([[f0, f1], cp[(cp[:, 0] > f0) & (cp[:, 0] < f1), 0]]))
        zz = plan.collision_z(ss)
        for k in range(len(ss) - 1):
            _sides(b, ground, plan, float(ss[k]), float(ss[k + 1]), zz[k : k + 2], half, steps_look)
    # Risers: wherever the surface jumps between neighbouring pieces.
    for k in range(len(pieces) - 1):
        _a0, a1, za = pieces[k]
        c0, _c1, zc = pieces[k + 1]
        if abs(a1 - c0) > 1e-3:
            continue
        z_left = za if za is not None else float(np.interp(a1, plan.s, plan.envelope)) + lift
        z_right = zc if zc is not None else float(np.interp(c0, plan.s, plan.envelope)) + lift
        if abs(z_left - z_right) < 0.01:
            continue
        p, t, n = frame(c0)
        lo, hi = sorted((z_left, z_right))
        q = np.array(
            [
                [*(p - n * half), lo],
                [*(p + n * half), lo],
                [*(p + n * half), hi],
                [*(p - n * half), hi],
            ]
        )
        facing = -t if z_right > z_left else t
        uv = np.array([[0.0, hi - lo], [width, hi - lo], [width, 0.0], [0.0, 0.0]])
        tile = b.tile_of(float(p[0]), float(p[1]))
        b.quad(tile, q, uv, steps_look, (facing[0], facing[1], 0.0), collide=None)
    # The bottom riser of a stair that starts or ends above the ground.
    for s_end, sign in ((float(plan.s[0]), -1.0), (float(plan.s[-1]), 1.0)):
        z_top = float(plan.surface(np.array([s_end]))[0])
        g = float(ground.surface(*[np.array([v]) for v in frame(s_end)[0]])[0])
        if z_top - g > 0.03:
            p, t, n = frame(s_end)
            lo = g - SKIRT_BURY_M
            q = np.array(
                [
                    [*(p - n * half), lo],
                    [*(p + n * half), lo],
                    [*(p + n * half), z_top],
                    [*(p - n * half), z_top],
                ]
            )
            uv = np.array([[0.0, z_top - lo], [width, z_top - lo], [width, 0.0], [0.0, 0.0]])
            tile = b.tile_of(float(p[0]), float(p[1]))
            b.quad(tile, q, uv, steps_look, (t[0] * sign, t[1] * sign, 0.0), collide=None)
    # Collision: the ramp profile, where it stands clear of the ground or is a flight.
    # Split at every bend of the line, so a landing that turns (a switchback) gets a
    # quad per leg instead of one twisted across the turn (seen in game, docs/spikes/30).
    cp = plan.collision
    turn = np.abs(np.diff(np.unwrap(np.arctan2(plan.tangent[:, 1], plan.tangent[:, 0]))))
    bends = plan.s[1:][turn > math.radians(5.0)]
    bends = bends[(bends > cp[0, 0]) & (bends < cp[-1, 0])]
    if bends.size:
        s_all = np.unique(np.concatenate([cp[:, 0], bends, bends - 1e-3]))
        cp = np.column_stack([s_all, np.interp(s_all, cp[:, 0], cp[:, 1])])
    for k in range(len(cp) - 1):
        s0, z0 = float(cp[k, 0]), float(cp[k, 1])
        s1, z1 = float(cp[k + 1, 0]), float(cp[k + 1, 1])
        if s1 - s0 < 1e-3:
            continue
        sm = (s0 + s1) / 2
        flight = any(tr.s0 - 0.5 <= sm <= tr.s1 + 0.5 for tr in plan.treads)
        # The real ground, not the planner's (a switchback's is its designed profile).
        pm, _, _ = frame(min(max(sm, float(plan.s[0])), float(plan.s[-1])))
        gm = float(ground.surface(np.array([pm[0]]), np.array([pm[1]]))[0])
        if not flight and (z0 + z1) / 2 - gm < 0.1:
            continue
        p0, _, n0 = frame(max(s0, float(plan.s[0])))
        p1, _, n1 = frame(min(s1, float(plan.s[-1])))
        if s0 < plan.s[0]:
            p0 = p0 - frame(float(plan.s[0]))[1] * (float(plan.s[0]) - s0)
        if s1 > plan.s[-1]:
            p1 = p1 + frame(float(plan.s[-1]))[1] * (s1 - float(plan.s[-1]))
        q = np.array(
            [
                [*(p0 - n0 * half), z0],
                [*(p0 + n0 * half), z0],
                [*(p1 + n1 * half), z1],
                [*(p1 - n1 * half), z1],
            ]
        )
        tile = b.tile_of(float(p0[0]), float(p0[1]))
        b.quad(tile, q, q[:, :2].copy(), steps_look, up, render=False, collide=Surface.STAIRS)
    # Handrails (drawn only): posts and a rail along the collision ramp.
    if not any(rails):
        return
    rail_look = LOOK["rail"]
    s_lo, s_hi = _rail_span(plan)
    if s_hi - s_lo < 0.4:
        return
    span = s_hi - s_lo
    nposts = max(2, math.ceil(span / RAIL_POST_M) + 1)
    post_s = np.linspace(s_lo + 0.15, s_hi - 0.15, nposts)
    # The rail bends only where the collision ramp does (vertices at grade changes).
    rail_s = np.unique(
        np.concatenate([post_s[[0, -1]], cp[(cp[:, 0] > s_lo) & (cp[:, 0] < s_hi), 0]])
    )
    for side, on in ((-1.0, rails[0]), (1.0, rails[1])):
        if not on:
            continue
        off = side * (half - 0.08)
        for s in post_s:
            p, t, n = frame(float(s))
            c = p + n * off
            z0 = float(plan.surface(np.array([s]))[0])
            z1 = float(plan.collision_z(np.array([s]))[0]) + rail_height
            _box(b, c, t, 0.03, 0.03, z0, z1, rail_look)
        for k in range(len(rail_s) - 1):
            pa, _ta, na = frame(float(rail_s[k]))
            pb, _tb, nb = frame(float(rail_s[k + 1]))
            za = float(plan.collision_z(np.array([rail_s[k]]))[0]) + rail_height
            zb = float(plan.collision_z(np.array([rail_s[k + 1]]))[0]) + rail_height
            _tube(b, pa + na * off, pb + nb * off, za, zb, 0.03, rail_look)


RAIL_PROUD_M = 0.25
"""Rails run where the stair has risers or stands this far over the ground, and
``RAIL_RUN_ON_M`` past that; a level walk on from the foot of a stair has none, so no
rail runs on across a sidewalk (docs/spikes/30)."""
RAIL_RUN_ON_M = 0.1
RAIL_CLEAR_M = 0.1
"""A stair (its rails at its edges) keeps this far off a sidewalk."""


def _rail_span(plan: StairPlan) -> tuple[float, float]:
    """(first, last) station of the handrails along ``plan``."""
    marks = [t.s0 for t in plan.treads] + [t.s1 for t in plan.treads]
    proud = plan.s[(plan.envelope - plan.ground) > RAIL_PROUD_M]
    marks += [float(proud.min()), float(proud.max())] if proud.size else []
    if not marks:
        return float(plan.s[0]), float(plan.s[0])
    lo = max(float(plan.s[0]), min(marks) - RAIL_RUN_ON_M)
    hi = min(float(plan.s[-1]), max(marks) + RAIL_RUN_ON_M)
    return lo, hi


def _keep_profile(s: F64, z: F64, tol: float = 0.02, most: float = 6.0) -> NDArray[np.bool_]:
    """Stations to keep so the profile stays within ``tol`` (Douglas-Peucker) and no
    piece is longer than ``most``."""
    keep = np.zeros(len(s), dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(s) - 1)]
    while stack:
        a, c = stack.pop()
        if c <= a + 1:
            continue
        t = (s[a + 1 : c] - s[a]) / max(s[c] - s[a], 1e-9)
        dev = np.abs(z[a + 1 : c] - (z[a] + t * (z[c] - z[a])))
        k = int(np.argmax(dev))
        if dev[k] > tol or s[c] - s[a] > most:
            m = a + 1 + k
            if dev[k] <= tol:
                # Too long but within tolerance: cut at the station nearest the middle.
                m = a + 1 + int(np.argmin(np.abs(s[a + 1 : c] - (s[a] + s[c]) / 2)))
            keep[m] = True
            stack += [(a, m), (m, c)]
    return keep


def _sides(
    b: _Builder,
    ground: _Ground,
    plan: StairPlan,
    s0: float,
    s1: float,
    z: F64,
    half: float,
    look: int,
) -> None:
    """Vertical side faces from the surface down to the ground where it stands clear."""
    pa, ta = plan.point(s0)
    pb, tb = plan.point(s1)
    ends = []
    for side in (-1.0, 1.0):
        na = np.array([ta[1], -ta[0]]) * side
        nb = np.array([tb[1], -tb[0]]) * side
        ends.append((na, pa + na * half, pb + nb * half))
    # The ground under both sides' ends in one lookup (per point, as two lookups gave).
    (_, a0, c0), (_, a1, c1) = ends
    g4 = ground.surface(
        np.array([a0[0], c0[0], a1[0], c1[0]]), np.array([a0[1], c0[1], a1[1], c1[1]])
    )
    for k, (na, a, c) in enumerate(ends):
        g = g4[2 * k : 2 * k + 2]
        if float(z[0] - g[0]) < 0.04 and float(z[1] - g[1]) < 0.04:
            continue
        lo = g - SKIRT_BURY_M
        q = np.array([[*a, lo[0]], [*c, lo[1]], [*c, z[1]], [*a, z[0]]])
        length = float(np.hypot(*(c - a)))
        uv = np.array([[0.0, z[0] - lo[0]], [length, z[1] - lo[1]], [length, 0.0], [0.0, 0.0]])
        tile = b.tile_of(float(a[0]), float(a[1]))
        b.quad(tile, q, uv, look, (na[0], na[1], 0.0), collide=None)


def _box(
    b: _Builder, c: F64, t: F64, hl: float, hw: float, z0: float, z1: float, look: int
) -> None:
    n = np.array([t[1], -t[0]])
    corners = [c - t * hl - n * hw, c + t * hl - n * hw, c + t * hl + n * hw, c - t * hl + n * hw]
    tile = b.tile_of(float(c[0]), float(c[1]))
    for i in range(4):
        j = (i + 1) % 4
        q = np.array([[*corners[i], z0], [*corners[j], z0], [*corners[j], z1], [*corners[i], z1]])
        edge = corners[j] - corners[i]
        out = np.array([edge[1], -edge[0], 0.0])
        uv = np.array([[0.0, z1 - z0], [0.1, z1 - z0], [0.1, 0.0], [0.0, 0.0]])
        b.quad(tile, q, uv, look, out, collide=None)


def _tube(b: _Builder, a: F64, c: F64, za: float, zc: float, r: float, look: int) -> None:
    """A square rail from (a, za) to (c, zc)."""
    d = c - a
    length = float(np.hypot(*d))
    if length < 1e-4:
        return
    t = d / length
    n = np.array([t[1], -t[0]])
    tile = b.tile_of(float(a[0]), float(a[1]))
    for side, normal in ((1.0, (n[0], n[1], 0.0)), (-1.0, (-n[0], -n[1], 0.0))):
        q = np.array(
            [
                [*(a + n * r * side), za - r],
                [*(c + n * r * side), zc - r],
                [*(c + n * r * side), zc + r],
                [*(a + n * r * side), za + r],
            ]
        )
        uv = np.array([[0.0, 0.1], [length, 0.1], [length, 0.0], [0.0, 0.0]])
        b.quad(tile, q, uv, look, normal, collide=None)
    q = np.array(
        [
            [*(a - n * r), za + r],
            [*(a + n * r), za + r],
            [*(c + n * r), zc + r],
            [*(c - n * r), zc + r],
        ]
    )
    b.quad(
        tile,
        q,
        np.array([[0, 0], [0.1, 0], [0.1, length], [0, length]], dtype=float),
        look,
        (0.0, 0.0, 1.0),
        collide=None,
    )


def _nearest_target(
    start: F64, n: F64, reach: float, indices: Sequence[SegmentIndex]
) -> F64 | None:
    """A walk line from ``start`` to the nearest edge of any strip of ``indices``
    (centre lines with half widths) within ``reach``: a straight first metre along
    ``n`` (the steps), then on to the target. None when nothing is near.

    ``n`` is a direction only: it is normalised here. (Before spike 30 the long stairs
    passed the stair's whole last leg as ``n``, so the "first metre" jumped that many
    metres on, across the street, and the walk came back to the sidewalk: the railed
    walks across the carriageway of reports 80 to 85 and 92.)"""
    best: tuple[float, F64] | None = None
    for idx in indices:
        near = idx.nearest(float(start[0]), float(start[1]))
        if near is None or near.clearance > reach:
            continue
        p = np.array([near.px, near.py])
        away = start - p
        length = float(np.hypot(*away))
        if length < 1e-6:
            continue
        half = near.distance - near.clearance
        edge = p + away / length * max(half - 0.2, 0.0)
        if best is None or near.clearance < best[0]:
            best = (near.clearance, edge)
    if best is None or best[0] < 0.3:
        return None
    norm = float(np.hypot(*n))
    unit = n / norm if norm > 1e-9 else np.zeros(2)
    first = start + unit * min(1.0, best[0] / 2.0)
    out: F64 = np.array([start, first, best[1]])
    return out


CLIP_STEP_M = 0.1
ONTO_SIDEWALK_M = 0.2
"""A door walk ends this far onto the first sidewalk it reaches (so the two surfaces
meet without a gap); at a kerb with no sidewalk it ends at the carriageway's edge."""


def _clip_at_street(
    line: F64, carriage: SurfaceSampler, side_index: SegmentIndex
) -> tuple[F64, str | None]:
    """(line, why): ``line`` cut where it first reaches a sidewalk (``ONTO_SIDEWALK_M``
    onto it) or a drawn carriageway or junction (at its edge, found to 2 cm); ``why``
    is ``sidewalk``, ``kerb`` or None when it reaches neither. A door walk or stair
    never runs on into or across a road (docs/spikes/30)."""
    seg = _polyline_s(line)
    total = float(seg[-1])
    if total < 1e-6:
        return line, None
    ss = np.arange(CLIP_STEP_M, total + 1e-9, CLIP_STEP_M)
    if ss.size == 0 or ss[-1] < total - 1e-9:
        ss = np.append(ss, total)
    px = np.interp(ss, seg, line[:, 0])
    py = np.interp(ss, seg, line[:, 1])
    road = np.isfinite(carriage.top(px, py))
    side = side_index.clearance(px, py) <= 0.0
    k_road = int(np.argmax(road)) if road.any() else None
    k_side = int(np.argmax(side)) if side.any() else None
    if k_road is None and k_side is None:
        return line, None
    if k_side is not None and (k_road is None or k_side < k_road):
        cut = float(ss[k_side]) + ONTO_SIDEWALK_M
        if k_road is not None:
            cut = min(cut, float(ss[k_road]) - CLIP_STEP_M)
        why = "sidewalk"
    else:
        assert k_road is not None
        lo = float(ss[k_road - 1]) if k_road > 0 else 0.0
        hi = float(ss[k_road])
        for _ in range(4):
            mid = (lo + hi) / 2
            x = np.array([np.interp(mid, seg, line[:, 0])])
            y = np.array([np.interp(mid, seg, line[:, 1])])
            if np.isfinite(carriage.top(x, y))[0]:
                hi = mid
            else:
                lo = mid
        cut = lo
        why = "kerb"
    cut = min(cut, total)
    keep = seg < cut - 1e-6
    end = np.array([np.interp(cut, seg, line[:, 0]), np.interp(cut, seg, line[:, 1])])
    out: F64 = np.vstack([line[keep], end[None, :]])
    return out, why


def _trim_ends_at_street(
    line: F64, carriage: SurfaceSampler, side_index: SegmentIndex | None
) -> tuple[F64, float, tuple[bool, bool]] | None:
    """(line, metres cut at the start, (start cut, end cut)): ``line`` with the parts
    at either end that lie on a drawn carriageway or a sidewalk cut off (it keeps
    ``ONTO_SIDEWALK_M`` onto a sidewalk, and ends at a carriageway's edge); None when
    less than half a metre is left."""
    seg = _polyline_s(line)
    total = float(seg[-1])
    if total < 1e-6:
        return None
    ss = np.unique(np.concatenate([np.arange(0.0, total, CLIP_STEP_M), [total]]))
    px = np.interp(ss, seg, line[:, 0])
    py = np.interp(ss, seg, line[:, 1])
    road = np.isfinite(carriage.top(px, py))
    side = (
        side_index.clearance(px, py) <= 0.0
        if side_index is not None
        else np.zeros(ss.shape, dtype=bool)
    )
    street = road | side
    if not street[0] and not street[-1]:
        return line, 0.0, (False, False)
    free = np.flatnonzero(~street)
    if free.size == 0:
        return None
    i0, i1 = int(free[0]), int(free[-1])
    s0, s1 = float(ss[i0]), float(ss[i1])
    if i0 > 0:
        s0 = max(0.0, s0 - (ONTO_SIDEWALK_M if side[i0 - 1] and not road[i0 - 1] else 0.0))
    if i1 < len(ss) - 1:
        s1 = min(total, s1 + (ONTO_SIDEWALK_M if side[i1 + 1] and not road[i1 + 1] else 0.0))
    if s1 - s0 < 0.5:
        return None
    keep = (seg > s0 + 1e-6) & (seg < s1 - 1e-6)
    a = np.array([np.interp(s0, seg, line[:, 0]), np.interp(s0, seg, line[:, 1])])
    b = np.array([np.interp(s1, seg, line[:, 0]), np.interp(s1, seg, line[:, 1])])
    out: F64 = np.vstack([a[None, :], line[keep][:, :2], b[None, :]])
    return out, s0, (i0 > 0, i1 < len(ss) - 1)


def run_rise(plan: StairPlan, riser: float, landing_m: float = 1.0) -> float:
    """The most a stair climbs in one straight run: treads closer than ``landing_m``
    belong to one run (a shorter level stretch is no landing)."""
    if not plan.treads:
        return 0.0
    runs: list[list[float]] = []
    last_end = -math.inf
    for t in plan.treads:
        if runs and t.s0 - last_end < landing_m:
            runs[-1].append(t.z)
        else:
            runs.append([t.z])
        last_end = t.s1
    return max(max(r) - min(r) + riser for r in runs)


def _footprint_points(plan: StairPlan, half: float, s0: float, s1: float) -> F64:
    """Points over the stair's footprint between stations ``s0`` and ``s1``: the
    centre line and both edges."""
    sel = (plan.s >= s0) & (plan.s <= s1)
    xy = plan.xy[sel]
    tg = plan.tangent[sel]
    nrm = np.column_stack([tg[:, 1], -tg[:, 0]])
    out: F64 = np.vstack([xy, xy + nrm * half, xy - nrm * half])
    return out


# --------------------------------------------------------------------------------------
# Door walks
# --------------------------------------------------------------------------------------


LONG_STEP_M = 0.25
LANDING_M = 1.4
DOOR_FRONT_M = (0.5, 1.5, 2.5)
"""Where a door is entered and walked out of: points this far out from its wall."""
DOOR_CLEAR_M = 0.3
"""Own choice: a long stair's edge keeps at least this far from where another door is
entered and walked out of (docs/spikes/47: a stair across a shop front beside its
door)."""
"""Own choices: probe step along a long stair, and the landing out from the door
before a stair that turns along the wall."""
FLIGHT_GAP_M = 0.3
"""Gap between the flights of a stair that switches back."""
FLIGHT_TOL_M = 0.05
"""A straight run may climb this much over ``door_flight_rise_m`` (whole risers)."""
END_ABOVE_M = 0.3
"""A planned stair whose foot still stands more than this over the ground is refused
(it would end in the air)."""


def _switchback(
    start: F64,
    n: F64,
    d: F64,
    top: float,
    drop: float,
    spec: StairSpec,
    flight: float,
    width: float,
) -> tuple[F64, F64]:
    """(points, designed heights at them) of a stair that leaves the door on a short
    landing, then runs along the wall in flights of at most ``flight`` rise, turning
    back on a level landing ``width + FLIGHT_GAP_M`` further out after each."""
    count = max(1, math.ceil(drop / flight - 1e-6))
    rise = drop / count
    run = rise / spec.max_grade * 1.02
    pitch = width + FLIGHT_GAP_M
    p = start + n * (width / 2 + 0.2)
    pts = [start, p]
    zs = [top, top]
    z = top
    way = d.copy()
    for k in range(count):
        p = p + way * run
        z -= rise
        pts.append(p)
        zs.append(z)
        if k < count - 1:
            p = p + n * pitch
            pts.append(p)
            zs.append(z)
            way = -way
    return np.array(pts), np.array(zs)


def _designed_ground(ground: _Ground, pts: F64, zs: F64, half: float) -> Callable[[F64, F64], F64]:
    """The ground raised to a designed stair profile along ``pts`` (heights ``zs`` at
    the vertices) within ``half`` of the line: the stair planner's envelope then
    follows the design (level landings, flights at the stair's own grade)."""
    a = pts[:-1]
    b = pts[1:]
    za = zs[:-1]
    zb = zs[1:]

    def g(x: F64, y: F64) -> F64:
        xs = np.asarray(x, dtype=np.float64)
        ys = np.asarray(y, dtype=np.float64)
        base = ground.surface(xs, ys)
        best_d = np.full(xs.shape, np.inf)
        best_z = np.full(xs.shape, -np.inf)
        for k in range(len(a)):
            ab = b[k] - a[k]
            ll = max(float(ab @ ab), 1e-12)
            t = clip(((xs - a[k][0]) * ab[0] + (ys - a[k][1]) * ab[1]) / ll, 0.0, 1.0)
            dd = np.hypot(xs - (a[k][0] + ab[0] * t), ys - (a[k][1] + ab[1] * t))
            zz = za[k] + (zb[k] - za[k]) * t
            better = dd < best_d - 1e-9
            best_d = np.where(better, dd, best_d)
            best_z = np.where(better, zz, best_z)
        out: F64 = np.where(best_d <= half + 0.1, np.maximum(base, best_z), base)
        return out

    return g


def _long_stair(
    b: _Builder,
    ground: _Ground,
    style: StreetStyle,
    spec: StairSpec,
    door: DoorSpot,
    start: F64,
    n: F64,
    drop: float,
    carriage: SurfaceSampler,
    bindex: BuildingIndex | None,
    targets: Sequence[SegmentIndex],
    side_index: SegmentIndex,
    walk_lines: list[tuple[F64, float]],
    stairs: list[StairInfo],
    *,
    along_wall: bool = True,
    other_doors: F64 | None = None,
    draw: bool = True,
    door_hash: tuple[_CentreHash, NDArray[np.bool_]] | None = None,
) -> str:
    """A stair from a high door down to the ground, then the walk on to the nearest
    sidewalk, walk or carriageway edge, with handrails (docs/spikes/26 and 30). Tried
    in order, the first that passes wins:

    - up to ``door_flight_rise_m``: straight out, else a landing in front of the door
      and the stair turning along the wall (either way);
    - higher (or when those do not fit): flights of at most ``door_flight_rise_m``
      along the wall that switch back on level landings, either way.

    ``along_wall`` False (a shopfront, docs/spikes/47): only the straight stair; one
    along the wall would run across the shop's windows and units, so the door moves
    down its wall instead (``refused_high_doors``).

    Every layout must keep the stair off other buildings, carriageways and sidewalks,
    more than ``DOOR_CLEAR_M`` from where any other door (``other_doors``) is entered,
    end on the ground, and climb at most ``door_flight_rise_m`` in any straight run;
    its walk to the street ends at the first sidewalk or kerb and its whole footprint
    keeps off the carriageway. Returns how (``straight``, ``turned``, ``switchback``)
    or why not. ``door_hash`` (in place of ``other_doors``): every door's entry points
    hashed once at radius ``half + DOOR_CLEAR_M``, and which of them are not other
    doors'. ``draw`` False: decide only, build nothing."""
    if drop > style.door_long_rise_m:
        return "higher than doors long_rise"
    grade = spec.max_grade
    half = style.door_walk_m / 2.0
    if door_hash is not None and door_hash[0].radius != half + DOOR_CLEAR_M:
        raise ValueError("door hash radius differs from the stair's clearance")
    flight = style.door_flight_rise_m if style.door_flight_rise_m > 0 else math.inf
    max_run = drop / grade * 2.0 + 4.0

    def foot(origin: F64, d: F64, top: float) -> float | None:
        """Distance along ``d`` where a stair at the steepest grade from ``top`` meets
        the ground."""
        ss = np.arange(LONG_STEP_M, max_run + 1e-6, LONG_STEP_M)
        px = origin[0] + d[0] * ss
        py = origin[1] + d[1] * ss
        g = ground.surface(px, py)
        hit = np.nonzero(top - ss * grade <= g + 0.05)[0]
        return float(ss[hit[0]]) if hit.size else None

    tangent = np.array([-n[1], n[0]])
    options: list[tuple[str, F64, Callable[[F64, F64], F64]]] = []
    if drop <= flight + 1e-6:
        s_out = foot(start, n, door.step_top)
        if s_out is not None:
            options.append(
                ("straight", np.array([start, start + n * (s_out + 0.3)]), ground.surface)
            )
        land = start + n * LANDING_M
        for sign in (1.0, -1.0) if along_wall else ():
            d = tangent * sign
            s_side = foot(land, d, door.step_top)
            if s_side is not None:
                options.append(
                    (
                        "turned",
                        np.array([start, land, land + d * (s_side + 0.3)]),
                        ground.surface,
                    )
                )
    if math.isfinite(flight) and along_wall:
        for sign in (1.0, -1.0):
            pts, zs = _switchback(
                start, n, tangent * sign, door.step_top, drop, spec, flight, style.door_walk_m
            )
            options.append(("switchback", pts, _designed_ground(ground, pts, zs, half)))
    why = "no room"
    for how, line, gfn in options:
        # The stair part must stand clear of buildings, roads and sidewalks.
        seg = _polyline_s(line)
        ss = np.arange(0.2, seg[-1], LONG_STEP_M)
        px = np.interp(ss, seg, line[:, 0])
        py = np.interp(ss, seg, line[:, 1])
        if bindex is not None and bindex.blocked(px, py, 0.0).any():
            why = "no room: blocked by a building"
            continue
        if door_hash is not None:
            hashed, skip = door_hash
            crosses = bool((~skip).any()) and bool(
                hashed.near(np.column_stack([px, py]), skip).any()
            )
        else:
            crosses = bool(
                other_doors is not None
                and len(other_doors)
                and _near_any(np.column_stack([px, py]), other_doors, half + DOOR_CLEAR_M).any()
            )
        if crosses:
            why = "no room: would cross another door"
            continue
        if (
            np.isfinite(carriage.top(px, py)).any()
            or (side_index.clearance(px, py) <= half + RAIL_CLEAR_M).any()
        ):
            why = "no room: the street is too near"
            continue
        # On from the foot to the nearest sidewalk, walk or carriageway when one is near.
        tail = _nearest_target(line[-1], line[-1] - line[-2], style.door_reach_m, targets)
        full = line
        reached: str | None = None
        if tail is not None:
            tail, reached = _clip_at_street(tail, carriage, side_index)
            tseg = _polyline_s(tail)
            ts = np.arange(0.3, tseg[-1], LONG_STEP_M)
            tx = np.interp(ts, tseg, tail[:, 0])
            ty = np.interp(ts, tseg, tail[:, 1])
            if len(tail) >= 2 and (bindex is None or not bindex.blocked(tx, ty, 0.0).any()):
                full = np.vstack([line, tail[1:]])
            else:
                reached = None
        try:
            plan = plan_stair(
                full, gfn, spec, pins={0: door.step_top}, extend=(False, reached is None)
            )
        except ValueError:
            continue
        if plan.envelope[0] < door.step_top - 0.05:
            continue
        g_end = float(ground.surface(plan.xy[-1:, 0], plan.xy[-1:, 1])[0])
        if plan.envelope[-1] - g_end > END_ABOVE_M:
            why = "no room: the stair would end above the ground"
            continue
        r_run = run_rise(plan, spec.riser_m)
        if r_run > flight + FLIGHT_TOL_M:
            why = f"a straight run would climb {r_run:.1f} m"
            continue
        # The whole drawn footprint, the walk on included, keeps off the carriageway.
        foot_pts = _footprint_points(plan, half, float(plan.s[0]), float(plan.s[-1]) - 0.3)
        if np.isfinite(carriage.top(foot_pts[:, 0], foot_pts[:, 1])).any():
            why = "no room: the walk would cross a carriageway"
            continue
        if not draw:
            return how
        add_stair(
            b,
            ground,
            plan,
            style.door_walk_m,
            (True, True),
            style.rail_height_m,
            lift=style.walk_lift_m,
        )
        walk_lines.append((plan.xy.copy(), half))
        stairs.append(
            StairInfo(
                f"door:{door.building}",
                float(start[0]),
                float(start[1]),
                float(plan.s[-1] - plan.s[0]),
                round(plan.rise_m, 2),
                plan.risers,
                2,
                round(sum(plan.extended_m), 2),
                round(r_run, 2),
            )
        )
        return how
    return why


def _door_walks(
    b: _BatchBuilder,
    ground: _Ground,
    style: StreetStyle,
    spec: StairSpec,
    doors: Sequence[DoorSpot],
    carriage: SurfaceSampler,
    walk_index: SegmentIndex,
    side_index: SegmentIndex,
    vehicle_index: SegmentIndex,
    bindex: BuildingIndex | None,
    bid_of: Mapping[int, str],
    building_kinds: Mapping[str, str],
    counts: dict[str, float],
    walk_lines: list[tuple[F64, float]],
    stairs: list[StairInfo],
    high: list[HighDoor] | None = None,
    shopfronts: frozenset[str] = frozenset(),
    *,
    decide_only: bool = False,
    runner: DoorRunner | None = None,
) -> None:
    """The door walks. ``decide_only``: only the outcomes of the high doors (``high``),
    nothing drawn: a door no higher than ``door_max_rise_m`` over the ground outside it
    never becomes a high door, so it is passed over at once, and a long stair is
    planned but not built (``high_door_outcomes``)."""
    reach = style.door_reach_m
    dd = np.arange(0.25, reach + 1e-6, 0.25)
    # Where each drawn door is entered: a stair keeps clear of every other door.
    fronts = np.array(
        [(d.x + d.nx * m, d.y + d.ny * m, d.x, d.y) for d in doors for m in DOOR_FRONT_M],
        dtype=np.float64,
    ).reshape(-1, 4)
    # The doors' starts, the ground there and the probes straight out, measured for all
    # doors at once (each value as for one door alone: the lookups are per point).
    todo = [
        d
        for d in sorted(doors, key=lambda d: d.building)
        if not (building_kinds and building_kinds.get(d.building, "rural") not in style.door_kinds)
    ]
    ns = [np.array([d.nx, d.ny]) for d in todo]
    starts = [np.array([d.x, d.y]) + n * d.step_depth for d, n in zip(todo, ns, strict=True)]
    g_starts: list[float] = []
    if todo:
        sxy = np.array(starts)
        g_starts = ground.surface(sxy[:, 0], sxy[:, 1]).tolist()
    if decide_only:
        keep_k = [k for k, d in enumerate(todo) if d.step_top - g_starts[k] > style.door_max_rise_m]
        todo = [todo[k] for k in keep_k]
        ns = [ns[k] for k in keep_k]
        starts = [starts[k] for k in keep_k]
        g_starts = [g_starts[k] for k in keep_k]
    targets: list[NDArray[np.bool_]] = []
    all_probes = np.zeros((0, len(dd), 2))
    if todo:
        all_probes = np.array(starts)[:, None, :] + np.array(ns)[:, None, :] * dd[None, :, None]
        flat = all_probes.reshape(-1, 2)
        flat_target = (
            np.isfinite(carriage.top(flat[:, 0], flat[:, 1]))
            | (side_index.clearance(flat[:, 0], flat[:, 1]) <= 0.0)
            | (walk_index.clearance(flat[:, 0], flat[:, 1]) <= 0.0)
        )
        targets = list(flat_target.reshape(len(todo), len(dd)))
    if carriage is not ground.carriage:
        raise ValueError("the door walks' carriageways are the ground's")
    ctx = _DoorContext(
        ground,
        style,
        spec,
        walk_index,
        side_index,
        vehicle_index,
        bindex,
        fronts,
        shopfronts,
        decide_only,
        dd,
        (b.lo, b.hi),
        b.tile_m,
    )
    items = [
        (door, ns[j], starts[j], g_starts[j], all_probes[j], targets[j])
        for j, door in enumerate(todo)
    ]
    done = (runner or _one_run)(door_walk_run, ctx, items)
    tally = dict.fromkeys(DOOR_TALLY, 0)
    walk_m = 0.0
    for part in done:
        if not decide_only:
            part.draw.into(b)
        for key, value in part.tally.items():
            tally[key] += value
        # The metres in the order one pass over the doors adds them.
        for dist in part.walk_m:
            walk_m += dist
        walk_lines.extend(part.walk_lines)
        stairs.extend(part.stairs)
        if high is not None:
            high.extend(part.high)
    made = tally["made"]
    long_made = tally["long_made"]
    steps_only = tally["steps_only"]
    sideways = tally["sideways"]
    too_high = tally["too_high"]
    no_target = tally["no_target"]
    blocked = tally["blocked"]
    with_steps = tally["with_steps"]
    on_road = tally["on_road"]
    door_steps = tally["door_steps"]
    counts["door_walks"] = float(made - steps_only)
    counts["door_steps_only"] = float(steps_only)
    counts["door_walks_to_nearest"] = float(sideways)
    counts["doors_too_high"] = float(too_high)
    counts["door_long_stairs"] = float(long_made)
    counts["door_walks_m"] = round(walk_m, 1)
    counts["door_walks_with_steps"] = float(with_steps)
    counts["door_walk_risers"] = float(door_steps)
    counts["doors_without_target"] = float(no_target)
    counts["doors_blocked_by_building"] = float(blocked)
    counts["door_walks_refused_on_road"] = float(on_road)


DOOR_TALLY = (
    "made",
    "long_made",
    "steps_only",
    "sideways",
    "too_high",
    "no_target",
    "blocked",
    "with_steps",
    "on_road",
    "door_steps",
)
"""The door walks' whole-number counts (their sums do not depend on the order)."""

DoorItem = tuple[DoorSpot, F64, F64, float, F64, NDArray[np.bool_]]
"""A door to walk out of: the door, its outward direction, the start of its walk, the
ground there, the probes straight out and which of them reach a target."""


@dataclass(eq=False)
class _DoorContext:
    """What every door walk reads, the same for all of them (sent once to each worker
    process when the doors are shared out)."""

    ground: _Ground
    style: StreetStyle
    spec: StairSpec
    walk_index: SegmentIndex
    side_index: SegmentIndex
    vehicle_index: SegmentIndex
    bindex: BuildingIndex | None
    fronts: F64
    """Where each drawn door is entered (x, y) and the door (x, y)."""
    shopfronts: frozenset[str]
    decide_only: bool
    dd: F64
    """The probe distances straight out of a door."""
    extent: tuple[float, float]
    tile_m: float
    hashed: list[_CentreHash] = field(default_factory=list)

    def front_hash(self) -> _CentreHash:
        """The entry points hashed once, at the long stairs' clearance."""
        if not self.hashed:
            self.hashed.append(
                _CentreHash(
                    np.ascontiguousarray(self.fronts[:, :2]),
                    self.style.door_walk_m / 2.0 + DOOR_CLEAR_M,
                )
            )
        return self.hashed[0]


@dataclass(eq=False)
class _DoorsDone:
    """A run of door walks worked out: what they drew, their counts, the metres walked
    in order, and their walk lines, stairs and high doors in order."""

    draw: TileDraw
    tally: dict[str, int]
    walk_m: list[float]
    walk_lines: list[tuple[F64, float]]
    stairs: list[StairInfo]
    high: list[HighDoor]


DoorRunner = Callable[
    [Callable[[_DoorContext, Sequence[DoorItem]], _DoorsDone], _DoorContext, Sequence[DoorItem]],
    list[_DoorsDone],
]


def door_walk_run(ctx: _DoorContext, items: Sequence[DoorItem]) -> _DoorsDone:
    """The walks of consecutive doors: a function of the context and the doors alone,
    so a worker process gives what this process would."""
    b = _BatchBuilder(ctx.extent, ctx.tile_m)
    tally = dict.fromkeys(DOOR_TALLY, 0)
    walk_m: list[float] = []
    walk_lines: list[tuple[F64, float]] = []
    stairs: list[StairInfo] = []
    high: list[HighDoor] = []
    for item in items:
        beat()
        _door_walk(ctx, b, item, tally, walk_m, walk_lines, stairs, high)
    return _DoorsDone(TileDraw.of(b), tally, walk_m, walk_lines, stairs, high)


def _door_walk(
    ctx: _DoorContext,
    b: _BatchBuilder,
    item: DoorItem,
    tally: dict[str, int],
    walk_m: list[float],
    walk_lines: list[tuple[F64, float]],
    stairs: list[StairInfo],
    high: list[HighDoor],
) -> None:
    """One door's walk (or stair, or why not), drawn into ``b`` unless
    ``ctx.decide_only``; its counts, metres, walk line, stair and high door added to
    the lists."""
    door, n, start, g_start, probes, target = item
    line: F64 | None = None
    dist = 0.0
    if target.any():
        k = int(np.argmax(target))
        dist = float(ctx.dd[k])
        clear = ctx.bindex is None or k == 0
        if not clear and ctx.bindex is not None:
            clear = not ctx.bindex.blocked(probes[:k, 0], probes[:k, 1], 0.0).any()
        if clear:
            line = np.array([start, start + n * (dist + 0.2)])
    if line is None:
        # Nothing straight out (or a building in the way): the nearest sidewalk,
        # walk or carriageway within reach, with a short straight start for the steps.
        line = _nearest_target(
            start, n, ctx.style.door_reach_m, (ctx.side_index, ctx.walk_index, ctx.vehicle_index)
        )
        if line is not None and ctx.bindex is not None:
            seg = _polyline_s(line)
            ss = np.arange(0.3, seg[-1], 0.25)
            px = np.interp(ss, seg, line[:, 0])
            py = np.interp(ss, seg, line[:, 1])
            if ctx.bindex.blocked(px, py, 0.0).any():
                line = None
        if line is None:
            if target.any():
                tally["blocked"] += 1
            else:
                tally["no_target"] += 1
            return
        dist = float(_polyline_s(line)[-1])
        tally["sideways"] += 1
    drop = door.step_top - g_start
    # The walk ends at the first sidewalk or kerb it reaches (docs/spikes/30).
    line, reached = _clip_at_street(line, ctx.ground.carriage, ctx.side_index)
    dist = float(_polyline_s(line)[-1])
    if dist < 0.5 and drop < ctx.style.door_steps_from_m:
        return
    if drop > ctx.style.door_max_rise_m:
        # The door stands high above the ground on this side (a floor set by the
        # highest ground under a house on a slope): a long stair down to the
        # ground by rule (docs/spikes/26), else nothing.
        how = "off"
        if ctx.style.door_long_rise_m > 0.0:
            how = _long_stair(
                b,
                ctx.ground,
                ctx.style,
                ctx.spec,
                door,
                start,
                n,
                drop,
                ctx.ground.carriage,
                ctx.bindex,
                (ctx.side_index, ctx.walk_index, ctx.vehicle_index),
                ctx.side_index,
                walk_lines,
                stairs,
                along_wall=door.building not in ctx.shopfronts,
                draw=not ctx.decide_only,
                door_hash=(
                    ctx.front_hash(),
                    ~(np.hypot(ctx.fronts[:, 2] - door.x, ctx.fronts[:, 3] - door.y) > 0.5),
                ),
            )
        if high is not None:
            high.append(
                HighDoor(
                    door.building,
                    float(door.x),
                    float(door.y),
                    float(n[0]),
                    float(n[1]),
                    round(drop, 2),
                    how,
                )
            )
        if how in ("straight", "turned", "switchback"):
            tally["long_made"] += 1
        else:
            tally["too_high"] += 1
        return
    pins = {0: door.step_top} if drop > 0.03 else None
    if len(line) < 2 or dist < 0.05:
        return
    try:
        plan = plan_stair(
            line, ctx.ground.surface, ctx.spec, pins=pins, extend=(False, reached is None)
        )
        if plan.rise_m > ctx.style.door_max_rise_m:
            # The ground falls too far towards the street (a house high above it):
            # only the steps down to the ground, no walk.
            run = max(drop, 0.0) / ctx.spec.max_grade + 0.6
            short = np.array([start, start + n * min(run, dist)])
            plan = plan_stair(short, ctx.ground.surface, ctx.spec, pins=pins, extend=(False, True))
            tally["steps_only"] += 1
    except ValueError:
        return
    foot_pts = _footprint_points(
        plan, ctx.style.door_walk_m / 2.0, float(plan.s[0]), float(plan.s[-1]) - 0.3
    )
    if np.isfinite(ctx.ground.carriage.top(foot_pts[:, 0], foot_pts[:, 1])).any():
        tally["on_road"] += 1
        return
    add_stair(
        b,
        ctx.ground,
        plan,
        ctx.style.door_walk_m,
        (False, False),
        ctx.style.rail_height_m,
        lift=ctx.style.walk_lift_m,
    )
    tally["made"] += 1
    walk_m.append(dist)
    walk_lines.append((line, ctx.style.door_walk_m / 2.0))
    if plan.risers:
        tally["with_steps"] += 1
        tally["door_steps"] += plan.risers
        stairs.append(
            StairInfo(
                f"door:{door.building}",
                float(start[0]),
                float(start[1]),
                float(plan.s[-1] - plan.s[0]),
                round(plan.rise_m, 2),
                plan.risers,
                0,
                round(sum(plan.extended_m), 2),
                round(run_rise(plan, ctx.spec.riser_m), 2),
            )
        )


# --------------------------------------------------------------------------------------
# Offline measure: stairs, walks and rails on carriageways (docs/spikes/30)
# --------------------------------------------------------------------------------------

MEASURE_INSET_M = 0.4
"""A piece counts as on a carriageway when the drawn road lies under its triangle's
centre and this far round it (walks carried to a road edge end on its rim)."""
MEASURE_CELL_M = 4.0
"""Triangles in touching cells of this size are one piece."""
WALK_ROLES = ("walk", "bricks", "asphalt", "gravel", "dirt")


@dataclass(frozen=True)
class CrossingReport:
    """Stair, walk and rail pieces standing on a carriageway, rails across a sidewalk,
    and door stairs whose straight runs climb more than the flight limit."""

    on_carriageway: Mapping[str, int]
    """Pieces by kind (``steps``, ``rail``, ``walk``) whose triangles lie on a drawn
    carriageway or junction."""
    rails_on_sidewalk: int
    """Rail pieces whose triangles lie over a sidewalk's walking surface."""
    flights_over_limit: int
    """Door stairs with a straight run climbing more than ``limit_m``."""
    limit_m: float
    places: tuple[tuple[str, float, float], ...] = ()
    """(kind, x, y) of each piece on a carriageway (a sample for teleport places)."""
    on_stairs: Mapping[str, int] = field(default_factory=dict)
    """Placed objects (trees, furniture, stand trees, parked vehicles: the caller's
    kinds) standing on a stair or landing (within ``MEASURE_ON_STAIR_M`` of a tread
    or rail triangle)."""
    stair_places: tuple[tuple[str, float, float], ...] = ()

    @property
    def crossings(self) -> int:
        return int(sum(self.on_carriageway.values()))


def _cell_pieces(xy: F64) -> list[F64]:
    """Group points into pieces: cells of ``MEASURE_CELL_M`` that touch (8 ways)."""
    if xy.shape[0] == 0:
        return []
    cells = np.floor(xy / MEASURE_CELL_M).astype(np.int64)
    keys = sorted({(int(a), int(b)) for a, b in cells})
    seen: set[tuple[int, int]] = set()
    groups: list[list[tuple[int, int]]] = []
    present = set(keys)
    for k in keys:
        if k in seen:
            continue
        stack, group = [k], []
        seen.add(k)
        while stack:
            c = stack.pop()
            group.append(c)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    q = (c[0] + dx, c[1] + dy)
                    if q in present and q not in seen:
                        seen.add(q)
                        stack.append(q)
        groups.append(group)
    out = []
    lookup = {tuple(c): i for i, g in enumerate(groups) for c in g}
    idx = np.array([lookup[(int(a), int(b))] for a, b in cells])
    for i in range(len(groups)):
        out.append(xy[idx == i])
    return out


MEASURE_ON_STAIR_M = 0.6


def _near_any(points: F64, centres: F64, radius: float) -> NDArray[np.bool_]:
    """Which ``points`` lie within ``radius`` of any of ``centres`` (cell hash: the
    centres in the 3 x 3 cells round a point's cell, ``hypot(dx, dy) <= radius``).
    The hash is built once and the points are measured a cell at a time (it was built
    again for every call and every point measured alone; the same answer,
    docs/spikes/70)."""
    return _CentreHash(centres, radius).near(points)


class _CentreHash:
    """``_near_any``'s cell hash of ``centres``, built once and asked many times; a
    query may leave some centres out (``skip``): the answer is then ``_near_any``'s
    for the other centres alone (the cells do not depend on which centres are in)."""

    def __init__(self, centres: F64, radius: float) -> None:
        self.centres = centres
        self.radius = radius
        self.cell = max(radius, 1.0)
        self.keys: dict[tuple[int, int], NDArray[np.int64]] = {}
        if centres.shape[0] == 0:
            return
        cc = np.floor(centres / self.cell).astype(np.int64)
        order = np.lexsort((cc[:, 1], cc[:, 0]))
        sc = cc[order]
        first = np.flatnonzero(np.r_[True, (sc[1:] != sc[:-1]).any(axis=1)])
        last = np.r_[first[1:], len(order)]
        self.keys = {
            (int(sc[a, 0]), int(sc[a, 1])): order[a:b] for a, b in zip(first, last, strict=True)
        }

    def near(self, points: F64, skip: NDArray[np.bool_] | None = None) -> NDArray[np.bool_]:
        out = np.zeros(points.shape[0], dtype=bool)
        if points.shape[0] == 0 or self.centres.shape[0] == 0:
            return out
        if skip is not None and bool(skip.all()):
            return out
        keys = self.keys
        cell = self.cell
        radius = self.radius
        centres = self.centres
        finite = np.flatnonzero(np.isfinite(points).all(axis=1))
        if finite.size == 0:
            return out
        pc = np.floor(points[finite] / cell).astype(np.int64)
        cells, inverse = np.unique(pc, axis=0, return_inverse=True)
        inverse = inverse.ravel()
        groups = np.argsort(inverse, kind="stable")
        bounds = np.searchsorted(inverse[groups], np.arange(len(cells) + 1))
        for g, (a, b) in enumerate(cells.tolist()):
            found = [
                keys[(a + dx, b + dy)]
                for dx in (-1, 0, 1)
                for dy in (-1, 0, 1)
                if (a + dx, b + dy) in keys
            ]
            if not found:
                continue
            take = np.concatenate(found)
            if skip is not None:
                take = take[~skip[take]]
                if take.size == 0:
                    continue
            near = centres[take]
            idx = finite[groups[bounds[g] : bounds[g + 1]]]
            pts = points[idx]
            d = np.hypot(near[None, :, 0] - pts[:, None, 0], near[None, :, 1] - pts[:, None, 1])
            out[idx] = (d <= radius).any(axis=1)
        return out


def measure_crossings(
    structures: Structures,
    road_meshes: object,
    stairs: Sequence[StairInfo] = (),
    *,
    limit_m: float = 3.0,
    objects: Mapping[str, F64] | None = None,
    forecourts: Sequence[Forecourt] = (),
) -> CrossingReport:
    """Measure the drawn streetscape against the drawn roads (independent of how the
    pieces were planned): steps, rails and walks whose triangles stand on a carriageway
    (``MEASURE_INSET_M`` inside it), rails over a sidewalk, and door stairs whose
    straight run climbs more than ``limit_m`` (``StairInfo.run_rise_m``)."""
    carriage, _ = _road_samplers(road_meshes)
    names = list(structures.look_names)
    want = {k: names.index(k) for k in ("steps", "rail", *WALK_ROLES) if k in names}
    side = names.index("sidewalk") if "sidewalk" in names else -1
    cents: dict[str, list[F64]] = {"steps": [], "rail": [], "walk": []}
    side_tris: list[F64] = []
    for key in sorted(structures.tiles):
        t = structures.tiles[key]
        tris = t.positions[t.triangles]
        looks = np.asarray(t.face_looks)
        for role, k in want.items():
            sel = tris[looks == k]
            if sel.shape[0]:
                kind = "walk" if role in WALK_ROLES else role
                cents[kind].append(sel.mean(axis=1))
        if side >= 0:
            sel = tris[looks == side]
            if sel.shape[0]:
                side_tris.append(sel)
    on: dict[str, int] = {}
    places: list[tuple[str, float, float]] = []
    d = MEASURE_INSET_M
    rail_c = np.zeros((0, 3))
    for kind in ("steps", "rail", "walk"):
        c = np.concatenate(cents[kind]) if cents[kind] else np.zeros((0, 3))
        if kind == "rail":
            rail_c = c
        if c.shape[0] == 0:
            on[kind] = 0
            continue
        x, y = c[:, 0], c[:, 1]
        hit = np.isfinite(carriage.top(x, y))
        for f in forecourts:
            hit &= ~f.contains(x, y, 0.5)  # a driveway meets the road by design
        for dx, dy in ((d, 0.0), (-d, 0.0), (0.0, d), (0.0, -d)):
            hit &= np.isfinite(carriage.top(x + dx, y + dy))
        pieces = _cell_pieces(c[hit, :2])
        on[kind] = len(pieces)
        places += [(kind, float(p[:, 0].mean()), float(p[:, 1].mean())) for p in pieces]
    on_stairs: dict[str, int] = {}
    stair_places: list[tuple[str, float, float]] = []
    if objects:
        steps_c = np.concatenate(cents["steps"]) if cents["steps"] else np.zeros((0, 3))
        stair_c = np.vstack([steps_c, rail_c])[:, :2]
        for kind in sorted(objects):
            pts = np.asarray(objects[kind], dtype=np.float64).reshape(-1, 2)
            hit = _near_any(pts, stair_c, MEASURE_ON_STAIR_M)
            on_stairs[kind] = int(hit.sum())
            stair_places += [(kind, float(x), float(y)) for x, y in pts[hit]]
    rails_side = 0
    if side_tris and rail_c.shape[0]:
        walk_top = surface_sampler(side_tris)
        over = np.isfinite(walk_top.top(rail_c[:, 0], rail_c[:, 1]))
        rails_side = len(_cell_pieces(rail_c[over, :2]))
    flights = sum(
        1
        for s in stairs
        if s.id.startswith("door:")
        and (s.run_rise_m if s.run_rise_m >= 0 else s.rise_m) > limit_m + FLIGHT_TOL_M
    )
    return CrossingReport(
        dict(sorted(on.items())),
        rails_side,
        flights,
        limit_m,
        tuple(sorted(places)),
        on_stairs,
        tuple(sorted(stair_places)),
    )
