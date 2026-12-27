"""Parked-vehicle stage: where the game's car generators stand, and the airfield surface.

Output is plain data (``ParkingPlan``): a sorted list of ``VehicleGenerator`` (vehicle
model id or -1 for a random car, position in local metres, the heading the nose points,
whether it stands on the ground or on the water, generator flags, a stable ID and the
rule that made it), plus ``AirfieldSurface`` (runway and taxiway centre lines with
widths, apron polygons) for the road and grading stages. The caller applies heights
(``generator_heights``) and writes the ``cars`` section of a text IPL; this module does
not depend on the writers. How the game treats a generator, and every number below
that comes from the game, is in docs/research/parked-vehicles.md.

Rules (each switchable in ``ParkingRules`` and recorded in ``VehicleGenerator.rule``)
-------------------------------------------------------------------------------------
- ``lot``: mapped surface car parks (``amenity=parking``; multi-storey, underground
  and rooftop ones are already dropped by the props features). Bays of ``BAY_WIDTH_M``
  x ``BAY_DEPTH_M`` are laid out along the mapped parking aisles inside the lot
  (``service=parking_aisle`` road edges), nose in, on both sides; a lot with no mapped
  aisle gets double rows (bay, aisle ``AISLE_M``, bay) along its long axis (minimum
  area rectangle), at the phase across the lot that fits the most bays. Every bay must
  lie inside the lot, off every carriageway and footpath, out of buildings and water,
  and on level ground (``_slope_faults``, when the caller gives the ground): the ground
  under its four wheel points falling at most ``BAY_MAX_GRADE`` along and across the
  car and within ``BAY_MAX_TWIST_M`` of one plane, no point of the footprint under a
  road or verge surface, and the aisle beside it within ``BAY_AISLE_STEP_M`` of the
  bay. A bay that fails is counted as ``lot:slope`` (``space:slope``).
  A bay is used with probability ``LOT_FILL``; the game itself will not spawn two
  vehicles closer than the sum of their radii, so used bays are also kept that far
  apart, which in practice leaves about one car in three bays: lots look used, not
  full. Mapped ``amenity=parking_space`` areas and nodes inside a lot replace the
  layout (rule ``space``, each one a bay).
- ``kerbside`` (off by default): parallel parking at the kerb of residential streets
  whose drawn carriageway leaves ``KERB_LANE_M`` per side beyond the traffic lanes
  (``lanes x KERB_TRAFFIC_LANE_M``); streets mapped ``parking:*=no`` are skipped.
  Lock Haven's residential streets are drawn too narrow for it, so it would place
  nothing there today.
- ``driveway``: one car on a ``service=driveway`` road, ``DRIVEWAY_BACK_M`` back from
  its house end (the dead end, or the end farther from other roads) when a building is
  within ``DRIVEWAY_HOUSE_M`` of that end; nose toward the house. Used with
  probability ``DRIVEWAY_FILL``.
- ``airfield``: light aircraft on aprons (``aeroway=apron``), else in front of hangars,
  else beside a runway inside the aerodrome polygon. One per ``APRON_M2_PER_AIRCRAFT``
  of apron, at least one and at most ``AIRCRAFT_MAX`` per aerodrome; nose toward the
  nearest taxiway or runway. The first is the kind's primary (the Dodo).
- ``helipad``: a helicopter on a ground-level ``aeroway=helipad``.
- ``boats``: on the water beside slipways (one), piers (one per ``PIER_M_PER_BOAT``,
  up to ``PIER_MAX``), marinas and boatyards (up to ``MARINA_MAX``); every corner of the
  hull ``BOAT_INSET_M`` inside the mapped water, and on built water only: at least
  ``boatwater.BOAT_MIN_DEPTH_M`` deep under the whole hull, with turning room
  (``boatwater.floats`` on the build's depth, ``decide_parking(depth=...)``). The boat
  takes the nearest such spot to its feature; a feature with none within its reach
  gets no boat and is named in the plan's notes.
- ``farm``: a tractor and a pickup in each ``landuse=farmyard``, near its buildings.
- ``police``, ``fire``, ``ambulance``: their vehicles beside police stations, fire
  stations, ambulance stations and hospitals with an emergency department, facing the
  nearest road.
- ``industrial``: vans and trucks in industrial land use and ``man_made=works``, in
  the yard beside a building (``YARD_WALL_M``), one per ``INDUSTRIAL_M2_PER_VEHICLE``.
- ``dealer``: random cars on car dealers', rental and repair forecourts.

Acceptance and budget
---------------------
Candidates are taken in value order (``tier``, then ``value``, then ID): tier 0 special
places, tier 1 industrial yards, dealers, driveways and the first car of every lot,
tier 2 the remaining lot bays (value ``1 - rank / bays used`` within the lot: every lot
fills to the same share before any lot goes further, so the budget takes most cars
from the biggest lots), tier 3 kerbside. A candidate is dropped when its disc (the
vehicle's radius) overlaps an accepted generator's disc or an obstacle (props). Then the
budget: at most ``ParkingBudget.total`` generators (the game holds 500 in all, shared
with any the script makes), at most ``per_lot`` per lot, and at most ``within_radius``
generators within ``radius_m`` of any accepted one (the game spawns only within about
160 m of the player and has 110 vehicle slots, shared with traffic). Thinning walks the
same order, so big car parks lose cars first and special places are kept.

Determinism: features, edges and buildings are taken in ID order; fills and model
choice come from SHA-256 of stable IDs (``_h``), never from a random generator.
"""

from __future__ import annotations

import hashlib
import itertools
import math
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.fetch.props import RawProps
from saearth.generate._propfeatures import (
    PropArea,
    PropFeatures,
    distance_to_rings,
    join_rings,
    points_inside,
)
from saearth.generate._propspace import BuildingIndex, Occupancy, SegmentIndex, WaterMask
from saearth.generate.boatwater import BOAT_MIN_DEPTH_M, DepthFn, floats
from saearth.generate.vehicles import SizedVehicle, VehicleSize, sized_kinds
from saearth.generate.water import WaterBuild
from saearth.model.buildings import Building
from saearth.model.coords import CORE_HALF_M, LocalFrame
from saearth.model.roadgraph import RoadEdge, RoadGraph

__all__ = [
    "FLAGS_ORDINARY",
    "FLAGS_SPECIAL",
    "AirArea",
    "AirStrip",
    "AirfieldSurface",
    "ParkingBudget",
    "ParkingPlan",
    "ParkingRules",
    "SiteArea",
    "SiteLine",
    "SitePoint",
    "VehicleGenerator",
    "VehicleSites",
    "airfield_surface",
    "build_vehicle_sites",
    "decide_parking",
    "generator_heights",
    "long_axis",
]

F64 = NDArray[np.float64]
GroundFn = Callable[[F64, F64], F64]

# Generator flags (the IPL ``cars`` flags column; see writers.ipl.CarGenFlags).
FORCE_SPAWN = 0x1
IGNORE_POPULATION_LIMIT = 0x2
FLAGS_ORDINARY = IGNORE_POPULATION_LIMIT
"""Without bit 1 the game spawns no parked car while 5 exist (10 by night): a town of
generators would show five cars. With it the density cap below is the only limit."""
FLAGS_SPECIAL = FORCE_SPAWN | IGNORE_POPULATION_LIMIT
"""Stock gives its airport Dodos flags 3: there even when the player arrives close by."""
ALARM_ORDINARY = 10
LOCK_ORDINARY = 10
"""Stock text and binary placement data use alarm 0..25 and lock 0..10 for most cars."""

BAY_WIDTH_M = 2.7
BAY_DEPTH_M = 5.5
AISLE_M = 7.0
ROW_PERIOD_M = 2 * BAY_DEPTH_M + AISLE_M
PHASE_STEP_M = 1.5
LOT_FILL = 0.7
LOT_NOSE_IN = 0.8
"""Share of bays where the car was driven in forwards (nose away from the aisle)."""
CAR_FOOT = (2.3, 0.95)
"""Half length and width tested inside a bay: a little smaller than a car."""
BAY_MAX_GRADE = 0.07
"""Own choice: a car stands in a bay only where the ground under its wheel points falls
at most 7 % (4 degrees) along the car and across it. A graded car park slopes at most
``carparks.MAX_SLOPE`` (5 %), so every bay on one passes whichever way it faces; the
cars seen tumbling (docs/spikes/102, item 6) stood on 10 to 20 degrees."""
BAY_MAX_TWIST_M = 0.12
"""Own choice: the four wheel points lie this close to one plane (a bay across a fold
of the ground or a terrace's batter is refused)."""
BAY_COVER_M = 0.1
"""Own choice: a road or verge surface this far or more above the ground over any point
of the footprint means the car would be made inside a road embankment."""
BAY_AISLE_STEP_M = 0.3
"""Own choice: the carriageway beside a bay is at most this far above or below it (the
step a car feels, ``roadride.EDGE_STEP_LIMIT_M``); more is a bank between them."""
BAY_AISLE_REACH_M = 4.0
"""A carriageway edge within this distance of a bay's centre is the aisle beside it
(half a bay's depth plus a margin)."""
BAY_AISLE_INSET_M = 0.3
"""The aisle's height is read this far inside its drawn edge."""
ROAD_MARGIN_M = 0.6
"""A vehicle's centre at least this far beyond a carriageway edge; corners beyond 0."""
BUILDING_MARGIN_M = 0.4
WATER_MARGIN_M = 2.0

KERB_TRAFFIC_LANE_M = 3.0
KERB_LANE_M = 2.2
KERB_SPACING_M = 6.5
KERB_FILL = 0.35
KERB_JUNCTION_CLEAR_M = 12.0
KERB_CLASSES = frozenset({"residential", "living_street", "unclassified"})
KERB_NO = frozenset({"no", "no_parking", "no_stopping", "separate", "fire_lane"})

DRIVEWAY_BACK_M = 3.5
DRIVEWAY_MIN_M = 7.0
DRIVEWAY_HOUSE_M = 30.0
DRIVEWAY_FILL = 0.6

AIRCRAFT_PITCH_M = 4.0
APRON_M2_PER_AIRCRAFT = 4000.0
AIRCRAFT_MAX = 4
APRON_WALL_M = 12.0
TAXIWAY_CLEAR_M = 3.0
HANGAR_REACH_M = 30.0
RUNWAY_SIDE_M = (15.0, 45.0)
RUNWAY_DEFAULT_WIDTH_M = 30.0
TAXIWAY_DEFAULT_WIDTH_M = 10.5
"""US taxiway design group 2 is 35 ft; a GA runway like Lock Haven's is 75..100 ft."""

BOAT_INSET_M = 1.0
DECK_CLEAR_M = 0.5
"""A moored boat's hull keeps this far from every pier deck: a boat lies beside a pier,
never under its deck (the water under a deck is water, but the deck stands about a
metre over it and is solid). More than the clearance the build's last check asks of a
vehicle (``clearance.VEHICLE_CLEAR_M``), so that check never drops a moored boat."""
SLIPWAY_REACH_M = 35.0
PIER_REACH_M = 15.0
PIER_M_PER_BOAT = 40.0
PIER_MAX = 4
MARINA_REACH_M = 25.0
MARINA_MAX = 6
MARINA_M2_PER_BOAT = 1500.0

SITE_REACH_M = 35.0
SITE_ROAD_M = 6.0
SPOT_PITCH_M = 3.0
YARD_WALL_M = (3.0, 25.0)
INDUSTRIAL_M2_PER_VEHICLE = 15000.0
INDUSTRIAL_MAX = 6
FARM_COUNT = 2
DEALER_COUNT = {"car_dealer": 6, "car_rental": 4, "car_repair": 2}
EMERGENCY_COUNT = {"police": 2, "fire_station": 1, "ambulance_station": 1, "hospital": 1}
EMERGENCY_KIND = {
    "police": "police",
    "fire_station": "fire",
    "ambulance_station": "ambulance",
    "hospital": "ambulance",
}

_NOT_GROUND = frozenset({"underground", "indoor", "inside", "roof", "rooftop"})

# --------------------------------------------------------------------------------------
# Site features (from saearth.fetch.parking)
# --------------------------------------------------------------------------------------

_AERO_AREA = frozenset({"aerodrome", "apron", "hangar", "helipad", "heliport"})
_AERO_LINE = frozenset({"runway", "taxiway"})


@dataclass(frozen=True)
class SitePoint:
    id: str
    kind: str
    x: float
    y: float
    tags: tuple[tuple[str, str], ...]

    def tag(self, key: str) -> str | None:
        return dict(self.tags).get(key)


@dataclass(frozen=True, eq=False)
class SiteLine:
    id: str
    kind: str
    points: F64
    tags: tuple[tuple[str, str], ...]

    def tag(self, key: str) -> str | None:
        return dict(self.tags).get(key)


@dataclass(frozen=True, eq=False)
class SiteArea:
    id: str
    kind: str
    rings: tuple[F64, ...]
    tags: tuple[tuple[str, str], ...]

    def tag(self, key: str) -> str | None:
        return dict(self.tags).get(key)

    @property
    def area_m2(self) -> float:
        return _rings_area(self.rings)

    @property
    def centroid(self) -> tuple[float, float]:
        allp = np.concatenate(self.rings)
        return float(allp[:, 0].mean()), float(allp[:, 1].mean())


@dataclass(frozen=True, eq=False)
class VehicleSites:
    """Everything sorted by ID. ``kerb_tags`` holds the ``parking:*`` tags of road ways
    by their feature ID (matched to road edges through ``RoadEdge.source_id``)."""

    points: tuple[SitePoint, ...]
    lines: tuple[SiteLine, ...]
    areas: tuple[SiteArea, ...]
    kerb_tags: Mapping[str, tuple[tuple[str, str], ...]] = field(default_factory=dict)
    dropped: tuple[tuple[str, str], ...] = ()

    def areas_of(self, *kinds: str) -> tuple[SiteArea, ...]:
        return tuple(a for a in self.areas if a.kind in kinds)

    def lines_of(self, *kinds: str) -> tuple[SiteLine, ...]:
        return tuple(ln for ln in self.lines if ln.kind in kinds)

    def points_of(self, *kinds: str) -> tuple[SitePoint, ...]:
        return tuple(p for p in self.points if p.kind in kinds)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for label, items in (("point", self.points), ("line", self.lines), ("area", self.areas)):
            for item in items:
                key = f"{label}:{item.kind}"
                out[key] = out.get(key, 0) + 1
        if self.kerb_tags:
            out["kerb_tagged_ways"] = len(self.kerb_tags)
        return dict(sorted(out.items()))


def site_kind(tags: Mapping[str, str]) -> str | None:
    """The site kind of a feature's tags, or None. First match in this order wins."""
    aero = tags.get("aeroway")
    if aero is not None:
        if aero in _AERO_AREA or aero in _AERO_LINE:
            return "heliport" if aero == "heliport" else aero
        return None
    amenity = tags.get("amenity")
    if amenity in ("police", "fire_station", "parking_space", "car_rental"):
        return amenity
    if amenity == "hospital":
        return "hospital" if tags.get("emergency") not in ("no",) else None
    if tags.get("emergency") == "ambulance_station":
        return "ambulance_station"
    if tags.get("landuse") == "farmyard":
        return "farmyard"
    leisure = tags.get("leisure")
    if leisure in ("marina", "slipway"):
        return leisure
    if tags.get("waterway") == "boatyard":
        return "marina"
    man_made = tags.get("man_made")
    if man_made in ("pier", "works"):
        return man_made
    shop = tags.get("shop")
    if shop == "car":
        return "car_dealer"
    if shop == "car_repair":
        return "car_repair"
    return None


_LINE_KINDS = frozenset({"runway", "taxiway", "pier", "slipway"})


def build_vehicle_sites(
    raw: RawProps,
    frame: LocalFrame,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
) -> VehicleSites:
    """Points inside the extent, lines and areas touching it, in local metres. Closed
    ways are areas unless the kind is a line kind and ``area=yes`` is not set."""
    lo, hi = extent
    projected: dict[str, tuple[float, float]] = {}
    dropped: list[tuple[str, str]] = []

    def line(refs: Sequence[str]) -> F64 | None:
        pts = []
        for ref in refs:
            if ref not in projected:
                if ref not in raw.nodes:
                    return None
                projected[ref] = frame.to_local(*raw.nodes[ref])
            pts.append(projected[ref])
        return np.array(pts, dtype=np.float64)

    def touches(pts: F64) -> bool:
        return bool(
            pts[:, 0].max() >= lo
            and pts[:, 0].min() <= hi
            and pts[:, 1].max() >= lo
            and pts[:, 1].min() <= hi
        )

    points: list[SitePoint] = []
    for node in raw.points:
        tags = node.tag_map()
        kind = site_kind(tags)
        if kind is None:
            continue
        x, y = frame.to_local(node.lat, node.lon)
        if lo <= x <= hi and lo <= y <= hi:
            points.append(SitePoint(node.feature_id, kind, x, y, node.tags))
    ways = {w.feature_id: w for w in raw.ways}
    lines: list[SiteLine] = []
    areas: list[SiteArea] = []
    kerb: dict[str, tuple[tuple[str, str], ...]] = {}
    for way in raw.ways:
        tags = way.tag_map()
        if "highway" in tags:
            ktags = tuple((k, v) for k, v in way.tags if k.startswith("parking:"))
            if ktags:
                kerb[way.feature_id] = ktags
        kind = site_kind(tags)
        if kind is None:
            continue
        pts = line(way.node_refs)
        if pts is None or len(pts) < 2:
            dropped.append((way.feature_id, "way with missing nodes"))
            continue
        if not touches(pts):
            continue
        closed = len(way.node_refs) >= 4 and way.node_refs[0] == way.node_refs[-1]
        if closed and (kind not in _LINE_KINDS or tags.get("area") == "yes"):
            areas.append(SiteArea(way.feature_id, kind, (pts[:-1],), way.tags))
        elif kind in _LINE_KINDS:
            lines.append(SiteLine(way.feature_id, kind, pts, way.tags))
        else:
            dropped.append((way.feature_id, "area way is not closed"))
    for rel in raw.relations:
        tags = rel.tag_map()
        kind = site_kind(tags)
        if kind is None or tags.get("type") != "multipolygon":
            continue
        pieces = [
            ways[m.ref].node_refs
            for m in rel.members
            if m.kind == "way" and m.ref in ways and m.role in ("outer", "inner", "")
        ]
        rings = []
        for ring in join_rings(pieces):
            pts = line(ring[:-1])
            if pts is not None and len(pts) >= 3:
                rings.append(pts)
        if not rings:
            dropped.append((rel.feature_id, "multipolygon with no closed ring"))
            continue
        if any(touches(r) for r in rings):
            areas.append(SiteArea(rel.feature_id, kind, tuple(rings), rel.tags))
    points.sort(key=lambda p: p.id)
    lines.sort(key=lambda s: s.id)
    areas.sort(key=lambda a: a.id)
    return VehicleSites(
        tuple(points),
        tuple(lines),
        tuple(areas),
        dict(sorted(kerb.items())),
        tuple(sorted(dropped)),
    )


# --------------------------------------------------------------------------------------
# Airfield surface
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class AirStrip:
    """A runway or taxiway centre line, to be built as flat paved ground."""

    id: str
    kind: str
    """``runway`` or ``taxiway``."""
    points: F64
    width_m: float
    width_source: str
    """``tag`` (the ``width`` tag) or ``default`` (``RUNWAY_DEFAULT_WIDTH_M`` ...)."""
    surface: str | None
    ref: str | None

    @property
    def length_m(self) -> float:
        return _polyline_length(self.points)


@dataclass(frozen=True, eq=False)
class AirArea:
    """An apron, a helipad or a runway mapped as an area: flat paved ground."""

    id: str
    kind: str
    rings: tuple[F64, ...]
    surface: str | None

    @property
    def area_m2(self) -> float:
        return _rings_area(self.rings)


@dataclass(frozen=True, eq=False)
class AirfieldSurface:
    strips: tuple[AirStrip, ...]
    areas: tuple[AirArea, ...]
    aerodromes: tuple[tuple[str, str | None, tuple[F64, ...] | None, tuple[float, float]], ...]
    """(feature ID, name, rings or None for a node, centre)."""


def _width(tag: str | None) -> float | None:
    if tag is None:
        return None
    text = tag.strip().lower().replace(",", ".")
    factor = 1.0
    for suffix, f in ((" m", 1.0), ("m", 1.0), (" ft", 0.3048), ("ft", 0.3048), ("'", 0.3048)):
        if text.endswith(suffix):
            text, factor = text[: -len(suffix)].strip(), f
            break
    try:
        value = float(text) * factor
    except ValueError:
        return None
    return value if 1.0 <= value <= 120.0 else None


def airfield_surface(sites: VehicleSites) -> AirfieldSurface:
    """Runways and taxiways as centre lines with a width, aprons and helipads (and
    runways mapped as areas) as polygons, aerodromes by outline or centre."""
    strips = []
    for ln in sites.lines_of("runway", "taxiway"):
        tagged = _width(ln.tag("width"))
        default = RUNWAY_DEFAULT_WIDTH_M if ln.kind == "runway" else TAXIWAY_DEFAULT_WIDTH_M
        strips.append(
            AirStrip(
                ln.id,
                ln.kind,
                ln.points,
                tagged if tagged is not None else default,
                "tag" if tagged is not None else "default",
                ln.tag("surface"),
                ln.tag("ref"),
            )
        )
    areas = [
        AirArea(a.id, a.kind, a.rings, a.tag("surface"))
        for a in sites.areas_of("apron", "helipad", "runway", "taxiway")
    ]
    dromes: list[tuple[str, str | None, tuple[F64, ...] | None, tuple[float, float]]] = []
    for a in sites.areas_of("aerodrome"):
        dromes.append((a.id, a.tag("name"), a.rings, a.centroid))
    for p in sites.points_of("aerodrome"):
        dromes.append((p.id, p.tag("name"), None, (p.x, p.y)))
    dromes.sort(key=lambda d: d[0])
    return AirfieldSurface(tuple(strips), tuple(areas), tuple(dromes))


# --------------------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class VehicleGenerator:
    id: str
    """Stable: ``<rule>/<source feature>/<n or bay key>``."""
    rule: str
    kind: str
    """Key of ``VEHICLE_KINDS`` (``car`` is a random generator)."""
    model: str
    model_id: int
    """-1 for a random car from the zone's traffic mix, else a vehicles.ide id."""
    x: float
    y: float
    heading: float
    """Degrees counter-clockwise from +X that the nose points, in [0, 360)."""
    surface: str
    """``ground`` (z = terrain + ``GROUND_LIFT_M``) or ``water`` (z = water level)."""
    flags: int
    alarm: int
    door_lock: int
    tier: int
    value: float
    source: str
    radius: float


@dataclass(frozen=True)
class ParkingRules:
    lots: bool = True
    kerbside: bool = False
    driveways: bool = True
    airfields: bool = True
    helipads: bool = True
    boats: bool = True
    farms: bool = True
    emergency: bool = True
    industrial: bool = True
    dealers: bool = True
    lot_fill: float = LOT_FILL
    driveway_fill: float = DRIVEWAY_FILL
    kerb_fill: float = KERB_FILL
    right_hand: bool = True


@dataclass(frozen=True)
class ParkingBudget:
    """Caps (module docstring). The game's array holds 500 generators, shared with any
    the main script creates (the engine's minimal script creates none; the slim base
    drops every stock binary placement file and stock text files have none)."""

    total: int = 450
    per_lot: int = 20
    radius_m: float = 160.0
    within_radius: int = 30


@dataclass(frozen=True)
class ParkingPlan:
    generators: tuple[VehicleGenerator, ...]
    """Sorted by ID."""
    airfield: AirfieldSurface
    before: Mapping[str, int]
    """By rule: accepted by the keep-out and spacing tests, before the budget."""
    after: Mapping[str, int]
    by_model: Mapping[str, int]
    rejected: Mapping[str, int]
    peak_within: tuple[int, float, float, float]
    """(generators, x, y, radius): the most within the budget radius of a generator."""
    notes: tuple[str, ...] = ()
    emptied: tuple[tuple[str, float, float, int], ...] = ()
    """(source id, x, y, accepted) for sites that had generators accepted by the
    keep-out and spacing tests but lost them all to the budget; x, y is the mean of
    the accepted spots."""
    bays: tuple[tuple[str, str, float, float, float], ...] = ()
    """Every car park bay that passed the footprint and slope tests, filled or not:
    (lot ID, rule, x, y, heading), sorted; the bay lines are drawn from them
    (``baylines``)."""

    def counts(self, by: str = "rule") -> dict[str, int]:
        out: dict[str, int] = {}
        for g in self.generators:
            key = str(getattr(g, by))
            out[key] = out.get(key, 0) + 1
        return dict(sorted(out.items()))


GROUND_LIFT_M = 0.5
"""The game casts a ray down from the generator's z + 1 m to find the ground, so z a
little above the terrain finds it even where the mesh and our height grid differ."""


def generator_heights(
    generators: Sequence[VehicleGenerator],
    ground: GroundFn,
    water_level: GroundFn | None = None,
) -> F64:
    """The z to write per generator: ground + ``GROUND_LIFT_M``, or the water level for
    boats (the game uses a boat's z as given). ``water_level`` is required when any
    generator stands on water."""
    if not generators:
        return np.zeros(0)
    x = np.array([g.x for g in generators])
    y = np.array([g.y for g in generators])
    wet = np.array([g.surface == "water" for g in generators])
    z = np.asarray(ground(x, y), dtype=np.float64) + GROUND_LIFT_M
    if wet.any():
        if water_level is None:
            raise ValueError("boats need a water level function")
        z[wet] = np.asarray(water_level(x[wet], y[wet]), dtype=np.float64)
    out: F64 = z
    return out


# --------------------------------------------------------------------------------------
# Geometry helpers
# --------------------------------------------------------------------------------------


def _h(*parts: object) -> float:
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / float(1 << 64)


def _rings_area(rings: Sequence[F64]) -> float:
    total = 0.0
    for ring in rings:
        x, y = ring[:, 0], ring[:, 1]
        total += 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))
    return abs(total)


def _polyline_length(points: F64) -> float:
    seg = np.diff(points, axis=0)
    return float(np.hypot(seg[:, 0], seg[:, 1]).sum())


def _deg(dx: float, dy: float) -> float:
    return math.degrees(math.atan2(dy, dx)) % 360.0


def _hull(points: F64) -> F64:
    pts = sorted({(round(float(x), 6), round(float(y), 6)) for x, y in points})
    if len(pts) < 3:
        return np.array(pts, dtype=np.float64).reshape(-1, 2)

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
    return np.array(lower[:-1] + upper[:-1], dtype=np.float64)


def long_axis(points: F64) -> tuple[float, float]:
    """Unit direction of the long side of the minimum-area rectangle around the points,
    pointing into the half plane x > 0 (or +y when vertical)."""
    hull = _hull(points)
    if len(hull) < 2:
        return (1.0, 0.0)
    best: tuple[float, float, float] | None = None
    for a, b in zip(hull, np.roll(hull, -1, axis=0), strict=True):
        d = b - a
        n = float(np.hypot(*d))
        if n < 1e-9:
            continue
        ux, uy = float(d[0]) / n, float(d[1]) / n
        u = hull @ np.array([ux, uy])
        v = hull @ np.array([-uy, ux])
        du, dv = float(u.max() - u.min()), float(v.max() - v.min())
        area = du * dv
        if dv > du:
            ux, uy = -uy, ux
        if best is None or area < best[0] - 1e-9:
            best = (area, ux, uy)
    if best is None:
        return (1.0, 0.0)
    _, ux, uy = best
    if ux < -1e-12 or (abs(ux) <= 1e-12 and uy < 0):
        ux, uy = -ux, -uy
    return (ux, uy)


def _stations(points: F64, step: float, first: float) -> list[tuple[float, float, float, float]]:
    """(x, y, tx, ty) every ``step`` metres from ``first`` along the polyline."""
    seg = np.diff(points, axis=0)
    lengths = np.hypot(seg[:, 0], seg[:, 1])
    total = float(lengths.sum())
    cum = np.concatenate([[0.0], np.cumsum(lengths)])
    out = []
    s = first
    while s <= total + 1e-9 and step > 0:
        i = min(max(int(np.searchsorted(cum, s, side="right") - 1), 0), len(lengths) - 1)
        if lengths[i] > 0:
            t = (s - cum[i]) / lengths[i]
            x, y = points[i] + t * seg[i]
            out.append(
                (float(x), float(y), float(seg[i, 0] / lengths[i]), float(seg[i, 1] / lengths[i]))
            )
        s += step
    return out


def _corners(x: F64, y: F64, heading: F64, hl: F64, hw: F64) -> tuple[F64, F64]:
    """(n, 5) arrays: centre and the four corners of each footprint."""
    c, s = np.cos(np.radians(heading)), np.sin(np.radians(heading))
    fx, fy = c * hl, s * hl
    sx, sy = -s * hw, c * hw
    xs = np.stack([x, x + fx + sx, x + fx - sx, x - fx + sx, x - fx - sx], axis=1)
    ys = np.stack([y, y + fy + sy, y + fy - sy, y - fy + sy, y - fy - sy], axis=1)
    return xs, ys


def _segments_of(
    lines: Iterable[tuple[F64, float]],
) -> list[tuple[float, float, float, float, float, int]]:
    out: list[tuple[float, float, float, float, float, int]] = []
    for n, (pts, half) in enumerate(lines):
        for (ax, ay), (bx, by) in itertools.pairwise(pts):
            out.append((float(ax), float(ay), float(bx), float(by), half, n))
    return out


# --------------------------------------------------------------------------------------
# Keep-out
# --------------------------------------------------------------------------------------


class _WetMask:
    """Water body cells on the water lattice, not dilated: inside water or not."""

    def __init__(self, water: WaterBuild | None) -> None:
        self.mask: NDArray[np.bool_] | None = None
        self.lattice = water.lattice if water is not None else None
        if water is None or not water.bodies:
            return
        lat = water.lattice
        full = np.zeros((lat.n, lat.n), dtype=bool)
        for body in water.bodies:
            h, w = body.patch.mask.shape
            if h and w:
                full[body.patch.r0 : body.patch.r0 + h, body.patch.c0 : body.patch.c0 + w] |= (
                    body.patch.mask
                )
        self.mask = full

    def wet(self, x: F64, y: F64) -> NDArray[np.bool_]:
        out = np.zeros(np.shape(x), dtype=bool)
        if self.mask is None or self.lattice is None:
            return out
        lat = self.lattice
        c = np.floor((np.asarray(x) - lat.lo) / lat.m).astype(np.int64)
        r = np.floor((np.asarray(y) - lat.lo) / lat.m).astype(np.int64)
        ok = (c >= 0) & (c < lat.n) & (r >= 0) & (r < lat.n)
        out[ok] = self.mask[r[ok], c[ok]]
        return out


@dataclass
class _Ctx:
    extent: tuple[float, float]
    roads: SegmentIndex
    roads_no_driveways: SegmentIndex
    paths: SegmentIndex
    air: SegmentIndex
    buildings: BuildingIndex
    building_list: tuple[Building, ...]
    water: WaterMask
    wet: _WetMask
    rejected: dict[str, int]
    kinds: Mapping[str, tuple[SizedVehicle, ...]] = field(default_factory=dict)
    decks: F64 | None = None
    """Pier decks as (n, 4) rows x0, y0, x1, y1; None where the map has none."""
    depth: DepthFn | None = None
    """The built water's depth at points (``boatwater``); None when the caller has
    only the mapped outlines (boats are then tested against those alone)."""
    ground: GroundFn | None = None
    """The built ground's height at points; None: bays are not tested for slope."""
    road_top: GroundFn | None = None
    """The highest drawn road or verge surface at points, NaN where there is none."""
    slope_faults: dict[str, int] = field(default_factory=dict)
    """Bays refused as not level, by the first test that failed."""
    bare_lots: frozenset[str] = frozenset()
    """Car parks that get no cars: left on the raw hillside (``carparks.TOO_STEEP``)."""
    bays: list[tuple[str, str, float, float, float]] = field(default_factory=list)
    """Every lot bay that passed the footprint and slope tests: (lot ID, rule, x, y,
    heading), filled or not (``ParkingPlan.bays``)."""

    @property
    def random_car(self) -> SizedVehicle:
        return self.kinds["car"][0]

    def count(self, reason: str, n: int = 1) -> None:
        if n:
            self.rejected[reason] = self.rejected.get(reason, 0) + n


def _space(
    graph: RoadGraph,
    buildings: Sequence[Building],
    water: WaterBuild | None,
    airfield: AirfieldSurface,
    extent: tuple[float, float],
) -> _Ctx:
    roads: list[tuple[F64, float]] = []
    drive_free: list[tuple[F64, float]] = []
    paths: list[tuple[F64, float]] = []
    for edge in graph.edges:
        if edge.tunnel:
            continue
        pts = np.asarray(edge.points, dtype=np.float64)
        half = edge.width_m / 2
        if edge.for_vehicles:
            roads.append((pts, half))
            if edge.subclass != "driveway":
                drive_free.append((pts, half))
        elif edge.mode == "pedestrian":
            paths.append((pts, half))
    air = [(s.points, s.width_m / 2) for s in airfield.strips]
    blist = tuple(sorted(buildings, key=lambda b: b.id))
    return _Ctx(
        extent,
        SegmentIndex(_segments_of(roads), reach=60.0),
        SegmentIndex(_segments_of(drive_free), reach=60.0),
        SegmentIndex(_segments_of(paths), reach=30.0),
        SegmentIndex(_segments_of(air), reach=60.0),
        BuildingIndex([b.rings for b in blist], reach=5.0),
        blist,
        WaterMask(water, WATER_MARGIN_M),
        _WetMask(water),
        {},
    )


@dataclass
class _Cand:
    id: str
    rule: str
    kind: str
    model: SizedVehicle
    x: float
    y: float
    heading: float
    tier: int
    value: float
    source: str
    flags: int
    alarm: int
    lock: int
    group: str = ""
    """Budget group (a lot's ID) for ``ParkingBudget.per_lot``; empty for none."""


_CODES = {
    1: "outside",
    2: "carriageway",
    3: "footpath",
    4: "building",
    5: "water",
    6: "dry",
    7: "outside area",
    8: "taxiway",
    9: "shallow",
}


def _check(
    ctx: _Ctx,
    x: F64,
    y: F64,
    heading: F64,
    hl: F64,
    hw: F64,
    *,
    water: bool = False,
    rings: Sequence[F64] | None = None,
    driveway: bool = False,
    air: bool = False,
) -> NDArray[np.int8]:
    """0 for a free footprint, else the first failing reason's code (``_CODES``)."""
    n = len(x)
    code = np.zeros(n, dtype=np.int8)
    if n == 0:
        return code
    xs, ys = _corners(x, y, heading, hl, hw)
    fx, fy = xs.ravel(), ys.ravel()
    lo, hi = ctx.extent
    out = ((xs < lo + 1) | (xs > hi - 1) | (ys < lo + 1) | (ys > hi - 1)).any(axis=1)
    code[out] = 1
    if rings is not None:
        inside = points_inside(rings, fx, fy).reshape(n, 5).all(axis=1)
        code[(code == 0) & ~inside] = 7
    roads = ctx.roads_no_driveways if driveway else ctx.roads
    clear = roads.clearance(fx, fy).reshape(n, 5)
    bad = (clear[:, 0] < ROAD_MARGIN_M) | (clear[:, 1:] < 0.0).any(axis=1)
    if water:
        bad = clear.min(axis=1) < 0.0
    code[(code == 0) & bad] = 2
    pclear = ctx.paths.clearance(fx, fy).reshape(n, 5)
    code[(code == 0) & (pclear < 0.0).any(axis=1)] = 3
    if not water:
        blocked = ctx.buildings.blocked(fx, fy, BUILDING_MARGIN_M).reshape(n, 5).any(axis=1)
        code[(code == 0) & blocked] = 4
    if air:
        aclear = ctx.air.clearance(fx, fy).reshape(n, 5)
        code[(code == 0) & (aclear < TAXIWAY_CLEAR_M).any(axis=1)] = 8
    if water:
        # Every corner pushed out by the inset must still be in the water.
        xi, yi = _corners(x, y, heading, hl + BOAT_INSET_M, hw + BOAT_INSET_M)
        wet = ctx.wet.wet(xi.ravel(), yi.ravel()).reshape(n, 5).all(axis=1)
        code[(code == 0) & ~wet] = 6
        if ctx.depth is not None:
            # Built water under the whole hull, deep enough, with turning room.
            code[(code == 0) & ~floats(ctx.depth, x, y, heading, hl, hw)] = 9
    else:
        wet = ctx.water.wet(fx, fy).reshape(n, 5).any(axis=1)
        code[(code == 0) & wet] = 5
    return code


def _filter(
    ctx: _Ctx,
    rule: str,
    cands: list[_Cand],
    *,
    rings: Sequence[F64] | None = None,
    driveway: bool = False,
    foot: tuple[float, float] | None = None,
) -> list[_Cand]:
    """Candidates whose footprint passes ``_check`` (the model's half sizes, or
    ``foot``); failures counted by reason."""
    if not cands:
        return []
    x = np.array([c.x for c in cands])
    y = np.array([c.y for c in cands])
    hd = np.array([c.heading for c in cands])
    hl = np.array([foot[0] if foot else c.model.half_length for c in cands])
    hw = np.array([foot[1] if foot else c.model.half_width for c in cands])
    code = _check(ctx, x, y, hd, hl, hw, rings=rings, driveway=driveway)
    for k, name in _CODES.items():
        ctx.count(f"{rule}:{name}", int((code == k).sum()))
    return [c for c, k in zip(cands, code, strict=True) if k == 0]


def _lattice(x: F64, y: F64, heading: F64, hl: float, hw: float) -> tuple[F64, F64]:
    """(n, 9) arrays: a 3 x 3 lattice over each footprint, its centre first, then its
    four corners (the wheel points: front left, front right, back left, back right),
    then the middles of its four sides."""
    c, s = np.cos(np.radians(heading)), np.sin(np.radians(heading))
    along = np.array([0.0, 1.0, 1.0, -1.0, -1.0, 1.0, -1.0, 0.0, 0.0]) * hl
    across = np.array([0.0, 1.0, -1.0, 1.0, -1.0, 0.0, 0.0, 1.0, -1.0]) * hw
    xs = x[:, None] + c[:, None] * along - s[:, None] * across
    ys = y[:, None] + s[:, None] * along + c[:, None] * across
    return xs, ys


def wheel_tilt(z: F64, hl: float, hw: float) -> tuple[F64, F64, F64]:
    """From the heights (n, 4) of the wheel points (front left, front right, back left,
    back right; ``_lattice`` order): the fall along the car and across it (as grades)
    and the twist, how far the four points lie from one plane (metres)."""
    fl, fr, bl, br = z[:, 0], z[:, 1], z[:, 2], z[:, 3]
    pitch = np.abs((fl + fr) - (bl + br)) / (4.0 * hl)
    roll = np.abs((fl + bl) - (fr + br)) / (4.0 * hw)
    twist = np.abs((fl - fr) - (bl - br)) / 2.0
    return pitch, roll, twist


def _slope_faults(ctx: _Ctx, cands: Sequence[_Cand], foot: tuple[float, float]) -> list[str]:
    """Per bay: '' when it is level, else the first test that failed: ``tilted`` (the
    wheel points fall more than ``BAY_MAX_GRADE`` along or across the car), ``twisted``
    (they lie more than ``BAY_MAX_TWIST_M`` off one plane), ``under a road or verge``
    (a drawn road or verge surface ``BAY_COVER_M`` or more above the ground over a
    point of the footprint) or ``aisle step`` (the carriageway beside the bay more
    than ``BAY_AISLE_STEP_M`` above or below the bay's nearest end). Without a ground
    function every bay passes."""
    out = [""] * len(cands)
    if ctx.ground is None or not cands:
        return out
    n = len(cands)
    x = np.array([c.x for c in cands])
    y = np.array([c.y for c in cands])
    hd = np.array([c.heading for c in cands])
    xs, ys = _lattice(x, y, hd, *foot)
    z = np.asarray(ctx.ground(xs.ravel(), ys.ravel()), dtype=np.float64).reshape(n, 9)
    pitch, roll, twist = wheel_tilt(z[:, 1:5], *foot)
    covered = np.zeros(n, dtype=bool)
    if ctx.road_top is not None:
        top = np.asarray(ctx.road_top(xs.ravel(), ys.ravel()), dtype=np.float64).reshape(n, 9)
        covered = (np.isfinite(top) & (top - z >= BAY_COVER_M)).any(axis=1)
    for k in range(n):
        if pitch[k] > BAY_MAX_GRADE or roll[k] > BAY_MAX_GRADE:
            out[k] = "tilted"
        elif twist[k] > BAY_MAX_TWIST_M:
            out[k] = "twisted"
        elif covered[k]:
            out[k] = "under a road or verge"
    # The aisle beside each remaining bay, at the point of its drawn edge nearest the bay.
    rest = [k for k in range(n) if not out[k]]
    ex: list[float] = []
    ey: list[float] = []
    rows: list[int] = []
    if rest:
        for k, near in zip(rest, ctx.roads.nearest_many(x[rest], y[rest]), strict=True):
            if near is None or near.clearance > BAY_AISLE_REACH_M or near.distance < 1e-6:
                continue
            half = near.distance - near.clearance
            t = max(half - BAY_AISLE_INSET_M, 0.0) / near.distance
            ex.append(near.px + (float(x[k]) - near.px) * t)
            ey.append(near.py + (float(y[k]) - near.py) * t)
            rows.append(k)
    if rows:
        ax, ay = np.array(ex), np.array(ey)
        aisle = np.asarray(ctx.ground(ax, ay), dtype=np.float64)
        if ctx.road_top is not None:
            top = np.asarray(ctx.road_top(ax, ay), dtype=np.float64)
            aisle = np.where(np.isfinite(top), top, aisle)
        idx = np.array(rows)
        d = np.hypot(xs[idx] - ax[:, None], ys[idx] - ay[:, None])
        end = z[idx, np.argmin(d, axis=1)]
        for k, bad in zip(rows, np.abs(aisle - end) > BAY_AISLE_STEP_M, strict=True):
            if bad:
                out[k] = "aisle step"
    return out


def _pick(ctx: _Ctx, kind: str, key: str, rank: int) -> SizedVehicle:
    """The kind's primary for rank 0, else a weighted pick from the stable key."""
    choices = ctx.kinds[kind]
    if rank == 0 or len(choices) == 1:
        return choices[0]
    total = sum(c.weight for c in choices)
    target = _h(key, "model") * total
    acc = 0.0
    for c in choices:
        acc += c.weight
        if target < acc:
            return c
    return choices[-1]


def _to_road(ctx: _Ctx, x: float, y: float, fallback: float) -> float:
    """Heading from the point toward the nearest carriageway (nose out to the road)."""
    near = ctx.roads.nearest(x, y)
    if near is None or near.distance < 1e-6:
        return fallback
    return _deg(near.px - x, near.py - y)


# --------------------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------------------


def _aisles_in(area: PropArea, aisles: Sequence[RoadEdge]) -> list[RoadEdge]:
    out = []
    x0, y0, x1, y1 = area.bbox()
    for edge in aisles:
        pts = np.asarray(edge.points, dtype=np.float64)
        if pts[:, 0].max() < x0 or pts[:, 0].min() > x1 or pts[:, 1].max() < y0:
            continue
        if pts[:, 1].min() > y1:
            continue
        mids = (pts[:-1] + pts[1:]) / 2
        if points_inside(area.rings, mids[:, 0], mids[:, 1]).any():
            out.append(edge)
    return out


def _bays_along_aisles(
    area: PropArea, aisles: Sequence[RoadEdge]
) -> list[tuple[str, float, float, float]]:
    bays = []
    for edge in aisles:
        pts = np.asarray(edge.points, dtype=np.float64)
        off = edge.width_m / 2 + BAY_DEPTH_M / 2 + 0.2
        for k, (x, y, tx, ty) in enumerate(_stations(pts, BAY_WIDTH_M, BAY_WIDTH_M / 2)):
            for side in (1, -1):
                nx, ny = -ty * side, tx * side
                bays.append(
                    (
                        f"{edge.id}/{'l' if side > 0 else 'r'}{k}",
                        x + nx * off,
                        y + ny * off,
                        _deg(nx, ny),
                    )
                )
    return bays


def _bays_in_rows(area: PropArea) -> list[tuple[str, float, float, float]]:
    """Double rows along the long axis at the phase that fits the most bays."""
    allp = np.concatenate(area.rings)
    ux, uy = long_axis(allp)
    nx, ny = -uy, ux
    u = allp @ np.array([ux, uy])
    v = allp @ np.array([nx, ny])
    umin, umax, vmin, vmax = float(u.min()), float(u.max()), float(v.min()), float(v.max())
    if vmax - vmin < BAY_DEPTH_M or umax - umin < BAY_WIDTH_M:
        return []
    count = int((umax - umin) // BAY_WIDTH_M)
    us = np.asarray(umin + BAY_WIDTH_M / 2 + BAY_WIDTH_M * np.arange(count), dtype=np.float64)
    best: list[tuple[str, float, float, float]] = []
    phase = 0.0
    while phase < ROW_PERIOD_M - 1e-9:
        rows: list[tuple[int, float, int]] = []
        m = 0
        start = vmin - phase
        while start + m * ROW_PERIOD_M < vmax:
            base = start + m * ROW_PERIOD_M
            rows.append((2 * m, base + BAY_DEPTH_M / 2, -1))
            rows.append((2 * m + 1, base + ROW_PERIOD_M - BAY_DEPTH_M / 2, 1))
            m += 1
        bays: list[tuple[str, float, float, float]] = []
        for index, vc, nose in rows:
            if not (vmin <= vc <= vmax):
                continue
            cx = us * ux + vc * nx
            cy = us * uy + vc * ny
            heading = _deg(nx * nose, ny * nose)
            hd = np.full(len(cx), heading)
            xs, ys = _corners(
                cx, cy, hd, np.full(len(cx), CAR_FOOT[0]), np.full(len(cx), CAR_FOOT[1])
            )
            ok = points_inside(area.rings, xs.ravel(), ys.ravel()).reshape(len(cx), 5).all(axis=1)
            for j in np.flatnonzero(ok):
                bays.append((f"{index}_{int(j)}", float(cx[j]), float(cy[j]), heading))
        if len(bays) > len(best):
            best = bays
        phase += PHASE_STEP_M
    return best


def _inside_area(rings: Sequence[F64], xy: F64) -> NDArray[np.bool_]:
    """Which of the points ``xy`` (n, 2) lie inside ``rings``: the even-odd test only
    for the points inside the rings' bounding box."""
    out = np.zeros(len(xy), dtype=bool)
    if len(xy) == 0:
        return out
    allp = np.concatenate(rings)
    lo, hi = allp.min(axis=0), allp.max(axis=0)
    box = np.nonzero(
        (xy[:, 0] >= lo[0]) & (xy[:, 0] <= hi[0]) & (xy[:, 1] >= lo[1]) & (xy[:, 1] <= hi[1])
    )[0]
    if len(box):
        out[box] = points_inside(rings, xy[box, 0], xy[box, 1])
    return out


def _lots(
    features: PropFeatures,
    sites: VehicleSites,
    graph: RoadGraph,
    ctx: _Ctx,
    rules: ParkingRules,
    layouts: dict[str, int],
) -> list[_Cand]:
    """Bays of every lot; ``layouts`` counts lots by how their bays were laid out."""
    out: list[_Cand] = []
    all_aisles = [e for e in graph.edges if e.subclass == "parking_aisle" and not e.tunnel]
    spaces = sites.areas_of("parking_space")
    space_pts = sites.points_of("parking_space")
    # Every mapped space's centre once, tested per lot only inside the lot's box: one
    # point at a time against every lot took 50 minutes on Cork (42.8 million tests).
    sp_xy = np.array([sp.centroid for sp in spaces], dtype=np.float64).reshape(-1, 2)
    pt_xy = np.array([(p.x, p.y) for p in space_pts], dtype=np.float64).reshape(-1, 2)
    for area in features.areas_of("parking"):
        if area.tag("location") in _NOT_GROUND or area.tag("covered") == "yes":
            ctx.count("lot:not at ground level")
            continue
        layer = area.tag("layer")
        if layer is not None and layer.strip() not in ("0", ""):
            ctx.count("lot:not at ground level")
            continue
        if area.id in ctx.bare_lots:
            ctx.count("lot:too steep to grade")
            continue
        bays: list[tuple[str, float, float, float]] = []
        rule = "lot"
        mapped = []
        for k in np.nonzero(_inside_area(area.rings, sp_xy))[0]:
            sp = spaces[k]
            ax = long_axis(np.concatenate(sp.rings))
            mapped.append((sp.id, float(sp_xy[k, 0]), float(sp_xy[k, 1]), _deg(*ax)))
        for k in np.nonzero(_inside_area(area.rings, pt_xy))[0]:
            p = space_pts[k]
            mapped.append((p.id, p.x, p.y, -1.0))
        if mapped:
            rule = "space"
            bays = mapped
            layouts["mapped spaces"] = layouts.get("mapped spaces", 0) + 1
        else:
            aisles = _aisles_in(area, all_aisles)
            bays = _bays_along_aisles(area, aisles) if aisles else []
            mode = "along aisles"
            if not bays:
                bays = _bays_in_rows(area)
                mode = "rows on the long axis" if bays else "too small"
            layouts[mode] = layouts.get(mode, 0) + 1
        cands = []
        for key, x, y, heading in bays:
            cid = f"{rule}/{area.id}/{key}"
            if heading < 0:
                heading = _to_road(ctx, x, y, 0.0)
            elif _h(cid, "nose") >= LOT_NOSE_IN:
                heading = (heading + 180.0) % 360.0
            cands.append(
                _Cand(
                    cid,
                    rule,
                    "car",
                    ctx.random_car,
                    x,
                    y,
                    heading,
                    2,
                    0.0,
                    area.id,
                    FLAGS_ORDINARY,
                    ALARM_ORDINARY,
                    LOCK_ORDINARY,
                    group=area.id,
                )
            )
        free = _filter(
            ctx, rule, cands, rings=None if rule == "space" else area.rings, foot=CAR_FOOT
        )
        faults = _slope_faults(ctx, free, CAR_FOOT)
        for why in faults:
            if why:
                ctx.count(f"{rule}:slope")
                ctx.slope_faults[why] = ctx.slope_faults.get(why, 0) + 1
        free = [c for c, why in zip(free, faults, strict=True) if not why]
        ctx.bays += [
            (area.id, rule, round(c.x, 3), round(c.y, 3), round(c.heading % 360.0, 3)) for c in free
        ]
        used = [c for c in free if _h(c.id, "fill") < rules.lot_fill]
        ctx.count(f"{rule}:empty bay", len(free) - len(used))
        used.sort(key=lambda c: (_h(c.id, "rank"), c.id))
        for rank, c in enumerate(used):
            # Every lot fills to the same share before any lot goes further, so thinning
            # takes most from the biggest lots and every lot keeps its first car.
            c.value = 1.0 - rank / len(used)
            c.tier = 1 if rank == 0 else 2
        out += used
    return out


def _kerb_allowed(tags: Mapping[str, str], side: str) -> bool | None:
    """True or False when the map says so for this side, None when it is silent."""
    for key in (f"parking:{side}", "parking:both", f"parking:lane:{side}", "parking:lane:both"):
        value = tags.get(key)
        if value is not None:
            return value not in KERB_NO
    return None


def _kerbside(graph: RoadGraph, sites: VehicleSites, ctx: _Ctx, rules: ParkingRules) -> list[_Cand]:
    out: list[_Cand] = []
    for edge in graph.edges:
        if edge.highway not in KERB_CLASSES or edge.tunnel or edge.bridge:
            continue
        lanes = max(edge.lanes_forward + edge.lanes_backward, 1)
        spare = edge.width_m - lanes * KERB_TRAFFIC_LANE_M
        tags = dict(sites.kerb_tags.get(edge.source_id, ()))
        pts = np.asarray(edge.points, dtype=np.float64)
        length = _polyline_length(pts)
        if length < 2 * KERB_JUNCTION_CLEAR_M + KERB_SPACING_M:
            continue
        sides = [("right", 1)] if edge.oneway else [("right", 1), ("left", -1)]
        budget_sides = [s for s in sides if _kerb_allowed(tags, s[0]) is not False]
        if spare < KERB_LANE_M * len(budget_sides) or not budget_sides:
            continue
        off = edge.width_m / 2 - KERB_LANE_M / 2
        for k, (x, y, tx, ty) in enumerate(_stations(pts, KERB_SPACING_M, KERB_JUNCTION_CLEAR_M)):
            if k * KERB_SPACING_M + KERB_JUNCTION_CLEAR_M > length - KERB_JUNCTION_CLEAR_M:
                break
            for name, sgn in budget_sides:
                # Right-hand traffic parks on the right of its own direction.
                right = sgn if rules.right_hand else -sgn
                nx, ny = ty * right, -tx * right
                heading = _deg(tx * sgn, ty * sgn)
                cid = f"kerbside/{edge.id}/{name}{k}"
                if _h(cid, "fill") >= rules.kerb_fill:
                    continue
                out.append(
                    _Cand(
                        cid,
                        "kerbside",
                        "car",
                        ctx.random_car,
                        x + nx * off,
                        y + ny * off,
                        heading,
                        3,
                        0.3,
                        edge.id,
                        FLAGS_ORDINARY,
                        ALARM_ORDINARY,
                        LOCK_ORDINARY,
                    )
                )
    # On the carriageway by design: only buildings, water and the extent are checked.
    keep = []
    for c in out:
        code = _check(
            ctx,
            np.array([c.x]),
            np.array([c.y]),
            np.array([c.heading]),
            np.array([CAR_FOOT[0]]),
            np.array([CAR_FOOT[1]]),
        )[0]
        if code in (0, 2, 3):
            keep.append(c)
        else:
            ctx.count(f"kerbside:{_CODES[int(code)]}")
    return keep


def _driveways(graph: RoadGraph, ctx: _Ctx, rules: ParkingRules) -> list[_Cand]:
    degree: dict[str, int] = {}
    for edge in graph.edges:
        if edge.for_vehicles:
            degree[edge.start] = degree.get(edge.start, 0) + 1
            degree[edge.end] = degree.get(edge.end, 0) + 1
    cents = np.array([b.centroid for b in ctx.building_list], dtype=np.float64).reshape(-1, 2)
    out: list[_Cand] = []
    for edge in graph.edges:
        if edge.subclass != "driveway" or edge.tunnel:
            continue
        pts = np.asarray(edge.points, dtype=np.float64)
        if _polyline_length(pts) < DRIVEWAY_MIN_M:
            ctx.count("driveway:too short")
            continue
        ends = [(edge.end, pts), (edge.start, pts[::-1])]
        dead = [e for e in ends if degree.get(e[0], 0) <= 1]
        if len(dead) == 1:
            toward = dead[0][1]
        else:
            # The end farther from other roads is the house end.
            tips = np.array([e[1][-1] for e in ends])
            clear = ctx.roads_no_driveways.clearance(tips[:, 0], tips[:, 1])
            toward = ends[0][1] if clear[0] >= clear[1] else ends[1][1]
        tip = toward[-1]
        if cents.size == 0 or float(np.hypot(*(cents - tip).T).min()) > DRIVEWAY_HOUSE_M:
            ctx.count("driveway:no house")
            continue
        cid = f"driveway/{edge.id}/0"
        if _h(cid, "fill") >= rules.driveway_fill:
            ctx.count("driveway:empty")
            continue
        rev = toward[::-1]
        st = _stations(rev, 1.0, DRIVEWAY_BACK_M)
        if not st:
            continue
        x, y, tx, ty = st[0]
        heading = _deg(-tx, -ty)
        out.append(
            _Cand(
                cid,
                "driveway",
                "car",
                ctx.random_car,
                x,
                y,
                heading,
                1,
                0.5,
                edge.id,
                FLAGS_ORDINARY,
                ALARM_ORDINARY,
                LOCK_ORDINARY,
            )
        )
    return _filter(ctx, "driveway", out, driveway=True, foot=CAR_FOOT)


def _grid(x0: float, y0: float, x1: float, y1: float, pitch: float) -> tuple[F64, F64]:
    xs = np.arange(math.floor(x0 / pitch) * pitch, x1 + pitch, pitch)
    ys = np.arange(math.floor(y0 / pitch) * pitch, y1 + pitch, pitch)
    gx, gy = np.meshgrid(xs, ys)
    return gx.ravel(), gy.ravel()


SPOT_SHORTLIST = 400
"""Best-scoring grid points tested per place (the footprint test is vectorised)."""


def _on_deck(ctx: _Ctx, x: F64, y: F64, margin: float) -> NDArray[np.bool_]:
    """True where a point is on a pier deck or within ``margin`` of one."""
    d = ctx.decks
    if d is None or len(d) == 0:
        return np.zeros(len(x), dtype=np.bool_)
    xx, yy = np.asarray(x)[:, None], np.asarray(y)[:, None]
    hit = (
        (xx >= d[:, 0] - margin)
        & (xx <= d[:, 2] + margin)
        & (yy >= d[:, 1] - margin)
        & (yy <= d[:, 3] + margin)
    )
    return np.asarray(hit.any(axis=1), dtype=np.bool_)


def _hull_on_deck(ctx: _Ctx, x: float, y: float, heading: float, model: SizedVehicle) -> bool:
    """Whether any part of a boat's hull is on a pier deck or within ``DECK_CLEAR_M``
    of one: the points the build's last check tests (``clearance.box_points``)."""
    if ctx.decks is None or len(ctx.decks) == 0:
        return False
    from saearth.generate.clearance import box_points

    hx, hy = box_points(x, y, heading, model.half_length, model.half_width)
    return bool(_on_deck(ctx, hx, hy, DECK_CLEAR_M).any())


def _choose_spots(
    ctx: _Ctx,
    rule: str,
    source: str,
    kind: str,
    count: int,
    x: F64,
    y: F64,
    score: F64,
    heading: Callable[[float, float], float],
    *,
    tier: int,
    flags: int,
    alarm: int = 0,
    lock: int = 0,
    water: bool = False,
    rings: Sequence[F64] | None = None,
    air: bool = False,
    start: int = 0,
) -> list[_Cand]:
    """Up to ``count`` vehicles of ``kind`` at the best-scoring free grid points, kept
    apart by the sum of their radii. Ranks run from ``start``; rank 0 gets the kind's
    primary vehicle. Points are tested best first, ``SPOT_SHORTLIST`` of them."""
    if count <= 0 or len(x) == 0:
        if count > 0:
            ctx.count(f"{rule}:no room", count)
        return []
    # Cheap centre-only test first, so the shortlist is not spent on roads and roofs.
    smallest = min(m.half_width for m in ctx.kinds[kind])
    free = ctx.roads.clearance(x, y) >= ROAD_MARGIN_M + smallest
    if water:
        free &= ctx.wet.wet(x, y)
        free &= ~_on_deck(ctx, x, y, DECK_CLEAR_M + smallest)
        if ctx.depth is not None:
            free &= np.asarray(ctx.depth(x, y)) >= BOAT_MIN_DEPTH_M
    else:
        free &= ~ctx.buildings.blocked(x, y, BUILDING_MARGIN_M + smallest)
        free &= ~ctx.water.wet(x, y)
    idx = np.flatnonzero(free)
    order = idx[np.lexsort((y[idx], x[idx], score[idx]))][:SPOT_SHORTLIST]
    px, py = x[order], y[order]
    hd = np.array([heading(float(a), float(b)) for a, b in zip(px, py, strict=True)])
    tested: dict[str, NDArray[np.bool_]] = {}

    def fits(model: SizedVehicle) -> NDArray[np.bool_]:
        if model.name not in tested:
            n = len(px)
            code = _check(
                ctx,
                px,
                py,
                hd,
                np.full(n, model.half_length),
                np.full(n, model.half_width),
                water=water,
                rings=rings,
                air=air,
            )
            tested[model.name] = code == 0
        return tested[model.name]

    chosen: list[_Cand] = []
    for i in range(len(px)):
        if len(chosen) >= count:
            break
        rank = start + len(chosen)
        cid = f"{rule}/{source}/{rank}"
        model = _pick(ctx, kind, cid, rank)
        if not fits(model)[i]:
            continue
        cx, cy = float(px[i]), float(py[i])
        if any(math.hypot(cx - c.x, cy - c.y) < model.radius + c.model.radius for c in chosen):
            continue
        if water and _hull_on_deck(ctx, cx, cy, float(hd[i]), model):
            continue
        chosen.append(
            _Cand(
                cid,
                rule,
                kind,
                model,
                cx,
                cy,
                float(hd[i]),
                tier,
                1.0 - 0.01 * rank,
                source,
                flags,
                alarm,
                lock,
            )
        )
    if len(chosen) < count:
        ctx.count(f"{rule}:no room", count - len(chosen))
    return chosen


def _building_walls(ctx: _Ctx, x0: float, y0: float, x1: float, y1: float) -> list[F64]:
    """The rings of every building whose outer ring's box meets the box (x0, y0, x1,
    y1), in list order. The boxes are made once per building list; the test is the
    same comparisons on the same float64 values (NaN boxes are kept, as before)."""
    boxes = _outer_boxes_of(ctx.building_list)
    if boxes is None:
        return _building_walls_loop(ctx.building_list, x0, y0, x1, y1)
    bx0, by0, bx1, by1 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    out = (bx1 < x0) | (bx0 > x1) | (by1 < y0) | (by0 > y1)
    rings: list[F64] = []
    blist = ctx.building_list
    for i in np.flatnonzero(~out).tolist():
        rings += list(blist[i].rings)
    return rings


def _building_walls_loop(
    buildings: Sequence[Building], x0: float, y0: float, x1: float, y1: float
) -> list[F64]:
    """``_building_walls`` building by building (the reference, and the path for rings
    that are not float64)."""
    rings = []
    for b in buildings:
        bx0, by0 = b.outer.min(axis=0)
        bx1, by1 = b.outer.max(axis=0)
        if bx1 < x0 or bx0 > x1 or by1 < y0 or by0 > y1:
            continue
        rings += list(b.rings)
    return rings


_OUTER_BOXES: dict[int, tuple[tuple[Building, ...], F64 | None]] = {}
"""Per building list (by identity): each outer ring's box (x0, y0, x1, y1) as
``outer.min``/``outer.max`` give it; None when a ring is not a float64 array."""


def _outer_boxes_of(buildings: tuple[Building, ...]) -> F64 | None:
    got = _OUTER_BOXES.get(id(buildings))
    if got is not None and got[0] is buildings:
        return got[1]
    boxes: F64 | None = np.zeros((len(buildings), 4), dtype=np.float64)
    for i, b in enumerate(buildings):
        o = b.outer
        if not isinstance(o, np.ndarray) or o.dtype != np.float64 or o.ndim != 2:
            boxes = None
            break
        assert boxes is not None
        boxes[i, :2] = o.min(axis=0)
        boxes[i, 2:] = o.max(axis=0)
    _OUTER_BOXES.clear()  # one list at a time: the build's
    _OUTER_BOXES[id(buildings)] = (buildings, boxes)
    return boxes


def _airfields(sites: VehicleSites, air: AirfieldSurface, ctx: _Ctx) -> list[_Cand]:
    out: list[_Cand] = []
    aprons = [a for a in air.areas if a.kind == "apron"]
    hangars = sites.areas_of("hangar")
    runways = [s for s in air.strips if s.kind == "runway"]
    used_aprons: set[str] = set()

    def toward_strip(x: float, y: float) -> float:
        near = ctx.air.nearest(x, y)
        if near is None or near.distance < 1e-6:
            return _to_road(ctx, x, y, 0.0)
        return _deg(near.px - x, near.py - y)

    for drome_id, _name, rings, centre in air.aerodromes:
        mine = [a for a in aprons if a.id not in used_aprons and _in_drome(a.rings, rings, centre)]
        used_aprons.update(a.id for a in mine)
        near_hangars = [h for h in hangars if _in_drome(h.rings, rings, centre)]
        out += _aircraft_at(ctx, drome_id, mine, near_hangars, runways, rings, toward_strip)
    for apron in aprons:
        if apron.id not in used_aprons:
            out += _aircraft_at(ctx, apron.id, [apron], [], [], None, toward_strip)
    return out


AERODROME_NODE_REACH_M = 2000.0
"""An aerodrome mapped only as a node claims aprons and hangars this close to it."""


def _in_drome(
    feature: Sequence[F64], drome: tuple[F64, ...] | None, centre: tuple[float, float]
) -> bool:
    allp = np.concatenate(feature)
    mx, my = float(allp[:, 0].mean()), float(allp[:, 1].mean())
    if drome is not None:
        return bool(points_inside(drome, np.array([mx]), np.array([my]))[0])
    return math.hypot(mx - centre[0], my - centre[1]) < AERODROME_NODE_REACH_M


def _aircraft_at(
    ctx: _Ctx,
    source: str,
    aprons: Sequence[AirArea],
    hangars: Sequence[SiteArea],
    runways: Sequence[AirStrip],
    drome: tuple[F64, ...] | None,
    toward: Callable[[float, float], float],
) -> list[_Cand]:
    area = sum(a.area_m2 for a in aprons)
    count = min(AIRCRAFT_MAX, max(1, int(area // APRON_M2_PER_AIRCRAFT)))
    got: list[_Cand] = []
    for apron in aprons:
        x0, y0 = np.concatenate(apron.rings).min(axis=0)
        x1, y1 = np.concatenate(apron.rings).max(axis=0)
        gx, gy = _grid(float(x0), float(y0), float(x1), float(y1), AIRCRAFT_PITCH_M)
        inside = points_inside(apron.rings, gx, gy)
        gx, gy = gx[inside], gy[inside]
        walls = _building_walls(ctx, float(x0) - 40, float(y0) - 40, float(x1) + 40, float(y1) + 40)
        # In front of the hangars, a wing length off their walls.
        d = distance_to_rings(walls, gx, gy) if walls else np.zeros(len(gx))
        score = np.abs(d - APRON_WALL_M)
        got += _choose_spots(
            ctx,
            "airfield",
            source,
            "light_aircraft",
            count - len(got),
            gx,
            gy,
            score,
            toward,
            tier=0,
            flags=FLAGS_SPECIAL,
            rings=apron.rings,
            air=True,
            start=len(got),
        )
        if len(got) >= count:
            return got
    for hangar in hangars:
        if len(got) >= count:
            break
        x0, y0 = np.concatenate(hangar.rings).min(axis=0) - HANGAR_REACH_M
        x1, y1 = np.concatenate(hangar.rings).max(axis=0) + HANGAR_REACH_M
        gx, gy = _grid(float(x0), float(y0), float(x1), float(y1), AIRCRAFT_PITCH_M)
        score = distance_to_rings(hangar.rings, gx, gy)
        keep = score <= HANGAR_REACH_M
        if drome is not None:
            keep &= points_inside(drome, gx, gy)
        got += _choose_spots(
            ctx,
            "airfield",
            source,
            "light_aircraft",
            1,
            gx[keep],
            gy[keep],
            score[keep],
            toward,
            tier=0,
            flags=FLAGS_SPECIAL,
            air=True,
            start=len(got),
        )
    if not got and drome is not None:
        for strip in runways:
            pts = strip.points
            x0, y0 = pts.min(axis=0) - RUNWAY_SIDE_M[1]
            x1, y1 = pts.max(axis=0) + RUNWAY_SIDE_M[1]
            gx, gy = _grid(float(x0), float(y0), float(x1), float(y1), AIRCRAFT_PITCH_M)
            seg = SegmentIndex(_segments_of([(pts, strip.width_m / 2)]), reach=RUNWAY_SIDE_M[1] + 5)
            d = seg.clearance(gx, gy)
            keep = (d >= RUNWAY_SIDE_M[0]) & (d <= RUNWAY_SIDE_M[1]) & points_inside(drome, gx, gy)
            got += _choose_spots(
                ctx,
                "airfield",
                source,
                "light_aircraft",
                1,
                gx[keep],
                gy[keep],
                np.abs(d[keep] - RUNWAY_SIDE_M[0]),
                toward,
                tier=0,
                flags=FLAGS_SPECIAL,
                air=True,
            )
            if got:
                break
    return got


def _helipads(sites: VehicleSites, air: AirfieldSurface, ctx: _Ctx) -> list[_Cand]:
    out = []
    pads: list[tuple[str, float, float, tuple[tuple[str, str], ...]]] = []
    for a in sites.areas_of("helipad", "heliport"):
        pads.append((a.id, *a.centroid, a.tags))
    for p in sites.points_of("helipad", "heliport"):
        pads.append((p.id, p.x, p.y, p.tags))
    for pid, x, y, tags in sorted(pads):
        t = dict(tags)
        layer = t.get("layer", "0").strip()
        if t.get("location") in _NOT_GROUND or layer not in ("0", "") or "building" in t:
            ctx.count("helipad:not at ground level")
            continue
        model = _pick(ctx, "helicopter", f"helipad/{pid}/0", 0)
        heading = _to_road(ctx, x, y, 0.0)
        code = _check(
            ctx,
            np.array([x]),
            np.array([y]),
            np.array([heading]),
            np.array([model.half_length]),
            np.array([model.half_width]),
        )[0]
        if code:
            ctx.count(f"helipad:{_CODES[int(code)]}")
            continue
        out.append(
            _Cand(
                f"helipad/{pid}/0",
                "helipad",
                "helicopter",
                model,
                x,
                y,
                heading,
                0,
                1.0,
                pid,
                FLAGS_SPECIAL,
                0,
                0,
            )
        )
    return out


def _boats(sites: VehicleSites, ctx: _Ctx, notes: list[str]) -> list[_Cand]:
    out: list[_Cand] = []
    left_out: list[str] = []
    if ctx.wet.mask is None:
        if sites.lines_of("pier", "slipway") or sites.areas_of("marina", "slipway", "pier"):
            ctx.count("boats:no water data")
        return out
    features: list[tuple[str, str, F64, F64 | None, tuple[F64, ...] | None]] = []
    for ln in sites.lines_of("slipway", "pier"):
        features.append((ln.id, ln.kind, ln.points, ln.points, None))
    for a in sites.areas_of("slipway", "pier", "marina"):
        features.append((a.id, a.kind, np.concatenate(a.rings), None, a.rings))
    for p in sites.points_of("slipway", "marina"):
        features.append((p.id, p.kind, np.array([[p.x, p.y]]), None, None))
    for fid, kind, pts, line, rings in sorted(features, key=lambda f: f[0]):
        reach = {"slipway": SLIPWAY_REACH_M, "pier": PIER_REACH_M}.get(kind, MARINA_REACH_M)
        x0, y0 = pts.min(axis=0) - reach
        x1, y1 = pts.max(axis=0) + reach
        gx, gy = _grid(float(x0), float(y0), float(x1), float(y1), SPOT_PITCH_M)
        if line is not None:
            seg = SegmentIndex(_segments_of([(line, 0.0)]), reach=reach + 5)
            d = seg.clearance(gx, gy)
        elif rings is not None:
            d = distance_to_rings(rings, gx, gy)
            d[points_inside(rings, gx, gy)] = 0.0
        else:
            d = np.hypot(gx - pts[0, 0], gy - pts[0, 1])
        keep = (d <= reach) & ctx.wet.wet(gx, gy)
        gx, gy, d = gx[keep], gy[keep], d[keep]
        if kind == "slipway":
            count, boat = 1, "boat"
        elif kind == "pier":
            length = _polyline_length(line) if line is not None else 0.0
            count, boat = min(PIER_MAX, 1 + int(length // PIER_M_PER_BOAT)), "boat"
        else:
            area = _rings_area(rings) if rings is not None else 0.0
            count = min(MARINA_MAX, max(2, int(area // MARINA_M2_PER_BOAT)))
            boat = "marina"
        anchor = pts

        def away(x: float, y: float, anchor: F64 = anchor) -> float:
            i = int(np.argmin(np.hypot(anchor[:, 0] - x, anchor[:, 1] - y)))
            return _deg(x - float(anchor[i, 0]), y - float(anchor[i, 1]))

        got = _choose_spots(
            ctx,
            "boats",
            fid,
            boat,
            count,
            gx,
            gy,
            d,
            away,
            tier=0,
            flags=FLAGS_SPECIAL,
            water=True,
        )
        out += got
        if not got and ctx.depth is not None:
            left_out.append(f"{fid} ({kind}, within {reach:g} m)")
    if left_out:
        notes.append(
            f"no boat at {len(left_out)} mapped place(s): no built water at least "
            f"{BOAT_MIN_DEPTH_M:g} m deep under the whole hull with turning room in reach: "
            + ", ".join(left_out)
        )
    return out


_SITE_RING_M = 15.0
_BOXES: dict[int, tuple[tuple[Building, ...], F64]] = {}
"""Per building list (by identity): each building's box (x0, y0, x1, y1), NaN where it
has no ring points."""


def _boxes_of(buildings: tuple[Building, ...]) -> F64:
    got = _BOXES.get(id(buildings))
    if got is not None and got[0] is buildings:
        return got[1]
    boxes = np.full((len(buildings), 4), np.nan)
    for i, b in enumerate(buildings):
        pts = [np.asarray(r, dtype=np.float64) for r in b.rings if len(r)]
        if pts:
            allp = np.concatenate(pts)
            if np.isfinite(allp).all():
                boxes[i, :2] = allp.min(axis=0)
                boxes[i, 2:] = allp.max(axis=0)
    _BOXES.clear()  # one list at a time: the build's
    _BOXES[id(buildings)] = (buildings, boxes)
    return boxes


def _site_rings(ctx: _Ctx, x: float, y: float) -> list[F64]:
    """Rings of the building under or nearest (within 15 m) a site node. A building
    whose box is more than 16 m from the node is neither under it nor within 15 m of
    it, so it is not measured; the others are measured as before, in the same order."""
    best: tuple[float, str, tuple[F64, ...]] | None = None
    boxes = _boxes_of(ctx.building_list)
    reach = _SITE_RING_M + 1.0
    far = (
        (x < boxes[:, 0] - reach)
        | (x > boxes[:, 2] + reach)
        | (y < boxes[:, 1] - reach)
        | (y > boxes[:, 3] + reach)
    )
    for i, b in enumerate(ctx.building_list):
        if far[i]:
            continue
        d = float(distance_to_rings(b.rings, np.array([x]), np.array([y]))[0])
        if points_inside(b.rings, np.array([x]), np.array([y]))[0]:
            d = 0.0
        if d <= _SITE_RING_M and (best is None or (d, b.id) < best[:2]):
            best = (d, b.id, b.rings)
    return list(best[2]) if best is not None else []


def _near_sites(
    sites: VehicleSites,
    ctx: _Ctx,
    kinds: Mapping[str, str],
    counts: Mapping[str, int],
    rule_of: Callable[[str], str],
    tier: int,
    flags: int,
    alarm: int = 0,
    lock: int = 0,
) -> list[_Cand]:
    out: list[_Cand] = []
    items: list[tuple[str, str, list[F64], tuple[float, float], bool]] = []
    for a in sites.areas_of(*kinds):
        is_building = a.tag("building") not in (None, "no")
        items.append((a.id, a.kind, list(a.rings), a.centroid, is_building))
    for p in sites.points_of(*kinds):
        items.append((p.id, p.kind, _site_rings(ctx, p.x, p.y), (p.x, p.y), True))
    for sid, kind, rings, (cx, cy), is_building in sorted(items, key=lambda i: i[0]):
        if rings:
            allp = np.concatenate(rings)
            x0, y0 = allp.min(axis=0) - SITE_REACH_M
            x1, y1 = allp.max(axis=0) + SITE_REACH_M
        else:
            x0, y0, x1, y1 = (
                cx - SITE_REACH_M,
                cy - SITE_REACH_M,
                cx + SITE_REACH_M,
                cy + SITE_REACH_M,
            )
        gx, gy = _grid(float(x0), float(y0), float(x1), float(y1), SPOT_PITCH_M)
        if rings:
            d = distance_to_rings(rings, gx, gy)
            inside = points_inside(rings, gx, gy)
            if not is_building:
                d[inside] = 0.0
        else:
            d = np.hypot(gx - cx, gy - cy)
        keep = d <= SITE_REACH_M
        gx, gy, d = gx[keep], gy[keep], d[keep]
        road = ctx.roads.clearance(gx, gy)
        # Close to the site and about a vehicle length off the road, ready to leave.
        score = d + 0.5 * np.abs(road - SITE_ROAD_M)
        rule = rule_of(kind)

        def face(x: float, y: float) -> float:
            return _to_road(ctx, x, y, 0.0)

        out += _choose_spots(
            ctx,
            rule,
            sid,
            kinds[kind],
            counts.get(kind, 1),
            gx,
            gy,
            score,
            face,
            tier=tier,
            flags=flags,
            alarm=alarm,
            lock=lock,
        )
    return out


def _yards(
    areas: Sequence[tuple[str, tuple[F64, ...]]],
    ctx: _Ctx,
    rule: str,
    kind: str,
    count_of: Callable[[float], int],
    tier: int,
) -> list[_Cand]:
    out: list[_Cand] = []
    for aid, rings in areas:
        count = count_of(_rings_area(rings))
        if count <= 0:
            continue
        allp = np.concatenate(rings)
        x0, y0 = allp.min(axis=0)
        x1, y1 = allp.max(axis=0)
        pitch = max(SPOT_PITCH_M, math.sqrt(max((x1 - x0) * (y1 - y0), 1.0) / 6000.0))
        gx, gy = _grid(float(x0), float(y0), float(x1), float(y1), pitch)
        inside = points_inside(rings, gx, gy)
        gx, gy = gx[inside], gy[inside]
        walls = _building_walls(ctx, float(x0), float(y0), float(x1), float(y1))
        if not walls or gx.size == 0:
            ctx.count(f"{rule}:no buildings")
            continue
        d = distance_to_rings(walls, gx, gy)
        keep = (d >= YARD_WALL_M[0]) & (d <= YARD_WALL_M[1])
        gx, gy, d = gx[keep], gy[keep], d[keep]
        # Prefer the yard a few metres off a wall; hash breaks the ties between yards.
        score = np.abs(d - 6.0) + np.array(
            [_h(aid, round(a, 1), round(b, 1)) for a, b in zip(gx, gy, strict=True)]
        )

        def face(x: float, y: float) -> float:
            return _to_road(ctx, x, y, 0.0)

        out += _choose_spots(
            ctx,
            rule,
            aid,
            kind,
            count,
            gx,
            gy,
            score,
            face,
            tier=tier,
            flags=FLAGS_ORDINARY,
            rings=rings,
        )
    return out


# --------------------------------------------------------------------------------------
# Acceptance and budget
# --------------------------------------------------------------------------------------


def _accept(
    cands: list[_Cand], ctx: _Ctx, obstacles: Sequence[tuple[float, float, float]]
) -> list[_Cand]:
    occupancy = Occupancy()
    for x, y, r in obstacles:
        occupancy.add(x, y, r)
    seen: set[str] = set()
    out = []
    for c in sorted(cands, key=lambda c: (c.tier, -c.value, c.id)):
        if c.id in seen:
            continue
        seen.add(c.id)
        if not occupancy.free(c.x, c.y, c.model.radius):
            ctx.count(f"{c.rule}:spacing")
            continue
        occupancy.add(c.x, c.y, c.model.radius)
        out.append(c)
    return out


def _thin(cands: list[_Cand], budget: ParkingBudget, ctx: _Ctx) -> list[_Cand]:
    """Budget in value order. The density cap holds at every kept generator: no kept
    generator has more than ``within_radius`` kept generators (itself included) within
    ``radius_m``."""
    cell = budget.radius_m
    grid: dict[tuple[int, int], list[int]] = {}
    pos: list[tuple[float, float]] = []
    load: list[int] = []
    per_group: dict[str, int] = {}
    kept: list[_Cand] = []
    for c in sorted(cands, key=lambda c: (c.tier, -c.value, c.id)):
        if len(kept) >= budget.total:
            ctx.count(f"{c.rule}:budget total")
            continue
        if c.group and per_group.get(c.group, 0) >= budget.per_lot:
            ctx.count(f"{c.rule}:budget per lot")
            continue
        gc, gr = math.floor(c.x / cell), math.floor(c.y / cell)
        near: list[int] = []
        for r in range(gr - 1, gr + 2):
            for q in range(gc - 1, gc + 2):
                for k in grid.get((r, q), ()):
                    ox, oy = pos[k]
                    if (ox - c.x) ** 2 + (oy - c.y) ** 2 <= cell * cell:
                        near.append(k)
        if len(near) + 1 > budget.within_radius or any(
            load[k] + 1 > budget.within_radius for k in near
        ):
            ctx.count(f"{c.rule}:budget density")
            continue
        for k in near:
            load[k] += 1
        grid.setdefault((gr, gc), []).append(len(pos))
        pos.append((c.x, c.y))
        load.append(len(near) + 1)
        if c.group:
            per_group[c.group] = per_group.get(c.group, 0) + 1
        kept.append(c)
    return kept


def _peak(gens: Sequence[VehicleGenerator], radius: float) -> tuple[int, float, float, float]:
    best = (0, 0.0, 0.0, radius)
    if not gens:
        return best
    xy = np.array([(g.x, g.y) for g in gens])
    for g in gens:
        n = int((np.hypot(xy[:, 0] - g.x, xy[:, 1] - g.y) <= radius).sum())
        if n > best[0]:
            best = (n, g.x, g.y, radius)
    return best


def decide_parking(
    features: PropFeatures,
    sites: VehicleSites,
    *,
    graph: RoadGraph | None = None,
    buildings: Sequence[Building] = (),
    water: WaterBuild | None = None,
    obstacles: Sequence[tuple[float, float, float]] = (),
    available: Mapping[int, str] | None = None,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    rules: ParkingRules = ParkingRules(),
    budget: ParkingBudget = ParkingBudget(),
    sizes: Mapping[str, VehicleSize] | None = None,
    decks: Sequence[Any] = (),
    depth: DepthFn | None = None,
    ground: GroundFn | None = None,
    road_top: GroundFn | None = None,
    bare_lots: Collection[str] = (),
) -> ParkingPlan:
    """Generators for the map (see the module docstring for the method).

    ``features`` are the props features (their ``parking`` and ``industrial`` areas),
    ``sites`` the parking fetch's features, ``graph`` the cleaned road graph,
    ``buildings`` the buildings that are drawn, ``water`` the water bodies,
    ``obstacles`` (x, y, radius) discs to keep clear (the props placements), and
    ``available`` the install's vehicle ids (``vehicles.read_vehicle_ids``): fixed
    models it does not define are not used. ``sizes`` are the vehicles' sizes by model
    name (``vehicles.read_vehicle_sizes`` on the install); a model without one takes
    its kind's ``vehicles.DEFAULT_SIZES`` entry. ``decks`` are the pier decks that are
    drawn (``piers.PierRect``: ``x0``, ``y0``, ``x1``, ``y1``): a boat is moored beside
    them, its hull ``DECK_CLEAR_M`` clear. ``depth`` is the built water's depth at
    points (``water.BuiltWater.depth`` on the final ground): with it a boat stands only
    where ``boatwater.floats`` holds; without it (no built water to ask) boats are
    tested against the mapped outlines alone. ``ground`` is the built ground's height at
    arrays of x, y and ``road_top`` the highest drawn road or verge surface there (NaN
    where there is none): with ``ground``, car park bays must be level
    (``_slope_faults``); without it they are not tested. ``bare_lots`` are car parks
    that get no cars at all (left on a hillside too steep to grade).
    """
    graph = graph if graph is not None else RoadGraph((), ())
    air = airfield_surface(sites)
    ctx = _space(graph, buildings, water, air, extent)
    ctx.kinds = sized_kinds(sizes)
    ctx.depth = depth
    ctx.ground = ground
    ctx.road_top = road_top
    ctx.bare_lots = frozenset(bare_lots)
    if decks:
        ctx.decks = np.array(
            [(float(r.x0), float(r.y0), float(r.x1), float(r.y1)) for r in decks],
            dtype=np.float64,
        )
    notes: list[str] = []
    cands: list[_Cand] = []
    if rules.lots:
        layouts: dict[str, int] = {}
        cands += _lots(features, sites, graph, ctx, rules, layouts)
        notes.append("lot layouts: " + ", ".join(f"{k} {v}" for k, v in sorted(layouts.items())))
        if ground is not None:
            notes.append(
                "car park bays refused as not level: "
                + (", ".join(f"{k} {v}" for k, v in sorted(ctx.slope_faults.items())) or "none")
            )
    if rules.kerbside:
        cands += _kerbside(graph, sites, ctx, rules)
    if rules.driveways:
        cands += _driveways(graph, ctx, rules)
    if rules.airfields:
        cands += _airfields(sites, air, ctx)
    if rules.helipads:
        cands += _helipads(sites, air, ctx)
    if rules.boats:
        cands += _boats(sites, ctx, notes)
    if rules.farms:
        farmyards = [(a.id, a.rings) for a in sites.areas_of("farmyard")]
        cands += _yards(farmyards, ctx, "farm", "farm", lambda a: FARM_COUNT, 0)
    if rules.emergency:
        cands += _near_sites(
            sites,
            ctx,
            {k: EMERGENCY_KIND[k] for k in EMERGENCY_COUNT},
            EMERGENCY_COUNT,
            lambda k: EMERGENCY_KIND[k] if k != "hospital" else "ambulance",
            0,
            FLAGS_SPECIAL,
        )
    if rules.industrial:
        yards = [(a.id, a.rings) for a in features.areas_of("industrial")]
        yards += [(a.id, a.rings) for a in sites.areas_of("works")]
        cands += _yards(
            sorted(yards, key=lambda t: t[0]),
            ctx,
            "industrial",
            "industrial",
            lambda a: min(INDUSTRIAL_MAX, max(1, int(a // INDUSTRIAL_M2_PER_VEHICLE))),
            1,
        )
    if rules.dealers:
        cands += _near_sites(
            sites,
            ctx,
            {k: "car" for k in DEALER_COUNT},
            DEALER_COUNT,
            lambda k: "dealer",
            1,
            FLAGS_ORDINARY,
            ALARM_ORDINARY,
            0,
        )
    if available is not None:
        kept = []
        for c in cands:
            if c.model.model_id >= 0 and available.get(c.model.model_id) != c.model.name:
                ctx.count(f"{c.rule}:model not in install")
                continue
            kept.append(c)
        if len(kept) < len(cands):
            notes.append(f"{len(cands) - len(kept)} generators dropped: model not in the install")
        cands = kept
    accepted = _accept(cands, ctx, obstacles)
    before: dict[str, int] = {}
    for c in accepted:
        before[c.rule] = before.get(c.rule, 0) + 1
    kept_cands = _thin(accepted, budget, ctx)
    kept_sources = {c.source for c in kept_cands}
    by_source: dict[str, list[tuple[float, float]]] = {}
    for c in accepted:
        if c.source not in kept_sources:
            by_source.setdefault(c.source, []).append((c.x, c.y))
    emptied = tuple(
        (
            src,
            round(math.fsum(x for x, _ in pts) / len(pts), 3),
            round(math.fsum(y for _, y in pts) / len(pts), 3),
            len(pts),
        )
        for src, pts in sorted(by_source.items())
    )
    gens = sorted(
        (
            VehicleGenerator(
                id=c.id,
                rule=c.rule,
                kind=c.kind,
                model=c.model.name,
                model_id=c.model.model_id,
                x=round(c.x, 3),
                y=round(c.y, 3),
                heading=round(c.heading % 360.0, 3),
                surface="water" if c.model.water else "ground",
                flags=c.flags,
                alarm=c.alarm,
                door_lock=c.lock,
                tier=c.tier,
                value=round(c.value, 6),
                source=c.source,
                radius=c.model.radius,
            )
            for c in kept_cands
        ),
        key=lambda g: g.id,
    )
    after: dict[str, int] = {}
    by_model: dict[str, int] = {}
    for g in gens:
        after[g.rule] = after.get(g.rule, 0) + 1
        by_model[g.model] = by_model.get(g.model, 0) + 1
    if not air.aerodromes and air.strips:
        notes.append("runways or taxiways without an aerodrome")
    return ParkingPlan(
        generators=tuple(gens),
        airfield=air,
        before=dict(sorted(before.items())),
        after=dict(sorted(after.items())),
        by_model=dict(sorted(by_model.items(), key=lambda kv: (-kv[1], kv[0]))),
        rejected=dict(sorted(ctx.rejected.items())),
        peak_within=_peak(gens, budget.radius_m),
        notes=tuple(notes),
        emptied=emptied,
        bays=tuple(sorted(ctx.bays)),
    )
