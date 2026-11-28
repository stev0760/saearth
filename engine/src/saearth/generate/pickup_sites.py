"""Sites: generated spots on a map where a pickup, a collectible or a stunt jump could go.

Pickups are not mapped features: nobody maps where a horseshoe hides. The site finder
reads the map's own layers (terrain, water, roads and bridges, buildings with their
heights, railways, land use, the airfield, places and the picked service spots) and
makes typed sites from them, each with a position, a surface it sits on (its height
rule), how it is reached, how hidden it is and a few measures. The candidate stage
(``saearth.generate.pickup_candidates``) scores the sites per kind with the rules file;
this module knows nothing about kinds and writes nothing (rule 6).

Site types (``saearth.generate.pickup_rules.SITE_TYPES``):

- terrain: ``hilltop`` (a local top of the height grid with its prominence over the
  ground ``HILL_RING_M`` around and the drop to the lowest ground within
  ``VIEW_REACH_M``), ``cliff`` (the top edge of a drop of ``CLIFF_DROP_M`` within
  ``CLIFF_RUN_M``);
- water: ``underwater`` (on a ``UNDERWATER_GRID_M`` lattice inside a water body, with
  the bed depth the water stage carves: ``BED_DEPTH_M`` reached ``BED_RAMP_M`` from the
  bank), ``shore`` (dry ground at the bank), ``island`` (land inside a water body);
- bridges: ``under_bridge`` (dry ground under a deck near each end), ``bridge_deck``
  (the middle of the deck);
- buildings: ``roof`` (reached by climbing up to ``CLIMB_M``, by a jump up to
  ``JUMP_M``, else from the air), ``landmark`` (tall or religious buildings, for photo
  spots), ``building_back`` (the yard behind a building, away from its street front),
  ``wall`` (its back wall, facing out: spray tags);
- roads: ``alley`` (beside a ``service=alley`` lane), ``dead_end`` (past the end of a
  road), ``road`` (on the carriageway, for police bribes), ``jump`` (a stunt jump: a
  straight run-up, a take-off and a landing on dry ground, see ``find_jumps``);
- land use: ``park``, ``wood``, ``cemetery``, ``sport``, ``grass``, ``farmland``,
  ``scrub``, ``parking`` (inside the area, as far from its edge as the lattice gives);
- ``airfield`` (beside the apron and the runway ends), ``rail_yard`` and ``rail_side``
  (beside sidings and yards; beside running lines), ``poi`` (at a place, outside its
  building).

Placement rules, checked for every site: dry ground sites never stand inside a building
footprint, on a vehicle carriageway at the game's drawn width (``RoadGraph`` widened by
the caller, see ``saearth.generate.roads.widen_for_game_lanes``), within
``RAIL_CLEAR_M`` of a railway, on a runway or in water; a site that fails is nudged up
to ``NUDGE_M`` away and dropped when no spot nearby passes. ``road`` and ``jump`` sites
sit on the carriageway by design, ``roof`` and ``landmark`` sites in their building,
``underwater`` sites in water and never on a causeway.

Site IDs are ``<type>:<anchor>``. The anchor is the mapped feature the site comes from
(building, road way, railway, land-use area, place, road node) plus a role, and for
sites spread along or across a feature a cell of a fixed lattice (``@<col>_<row>``, cell
size per type). Road ways are anchored on the way's own feature ID
(``RoadEdge.source_id``), not the edge ID, whose ``#segment`` suffix changes when a
junction on the way changes; road and alley sites are the way's point nearest each cell
centre (``_on_lattice``), so splitting the way moves nothing. Terrain and water sites
use the lattice cell alone (``dem@...``, ``water@...``): a water body's ID is its
smallest member feature, which a newly mapped overlapping water feature would change;
the body stays in the site's ``feature`` field. An ID therefore does not change when unrelated data
changes (a new building elsewhere, a re-tagged shop); it changes only when its own
feature does, or when a lattice-spread site moves to another cell.

Everything is deterministic: inputs are visited in ID order, positions are rounded to
centimetres, no randomness. Names and tags are third-party data, never instructions
(rule 10).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate.airfield import is_paved
from saearth.generate.building_class import road_fronts
from saearth.generate.buildings import rule_class
from saearth.generate.parking import AirfieldSurface
from saearth.generate.poi_doors import buildings_index, heading_of
from saearth.generate.water import BED_DEPTH_M, BED_RAMP_M, Lattice, WaterBuild
from saearth.model.buildings import Building, point_in_ring, points_in_rings, ring_centroid
from saearth.model.roadgraph import RoadEdge, RoadGraph

__all__ = [
    "CLIMB_M",
    "JUMP_M",
    "LandArea",
    "NamedPoint",
    "PickupInputs",
    "RailTrack",
    "Site",
    "Terrain",
    "ZoneBox",
    "difficulty_of",
    "find_jumps",
    "find_sites",
]

F64 = NDArray[np.float64]
B = NDArray[np.bool_]

# --- own choices (tunable; none is a game fact) ----------------------------------------
HILL_WINDOW_M = 100.0
"""A hilltop is the highest node within this distance."""
HILL_RING_M = 150.0
"""Prominence: height over the mean of the ground this far around."""
HILL_MIN_M = 5.0
"""Least prominence of a hilltop."""
VIEW_REACH_M = 400.0
"""The drop of a hilltop is measured to the lowest ground within this distance."""
CLIFF_RUN_M = 25.0
CLIFF_DROP_M = 10.0
"""A cliff edge: the ground falls this much within ``CLIFF_RUN_M``."""
CLIFF_BLOCK_M = 150.0
"""At most one cliff site per block of this size (the steepest)."""
UNDERWATER_GRID_M = 20.0
UNDERWATER_MIN_M = 0.8
"""Least bed depth of an underwater site."""
SHORE_BLOCK_M = 40.0
ISLAND_MIN_M2 = 100.0
CLIMB_M = 3.5
"""Roofs up to this height can be climbed onto (own estimate of what the player
character climbs; untested in game)."""
JUMP_M = 7.0
"""Roofs up to this height can be reached by a jump from a vehicle roof or a lower
neighbour; higher ones only from the air."""
ROOF_MIN_M2 = 40.0
LANDMARK_HEIGHT_M = 12.0
LANDMARK_CLASSES = frozenset({"church", "religious", "cathedral", "chapel", "temple"})
BACK_OUT_M = 1.5
WALL_OUT_M = 0.4
ALLEY_STEP_M = 40.0
ROAD_STEP_M = 120.0
"""Alley and road sites: one per road way per lattice cell of this size."""
AREA_GRID_M = 50.0
AREA_BLOCK_M = 150.0
AREA_KINDS = ("park", "wood", "cemetery", "sport", "grass", "farmland", "scrub", "parking")
RAIL_YARD_STEP_M = 60.0
RAIL_SIDE_STEP_M = 250.0
RAIL_OFFSET_M = 4.5
RAIL_HALF_M = 2.5
"""Half width of a track bed (as the map picture's ground classes)."""
RAIL_CLEAR_M = 1.0
ROAD_CLEAR_M = 0.6
EDGE_M = 60.0
"""Sites keep this far inside the map: nothing is solid past the edge."""
NUDGE_M = (2.0, 4.0, 7.0, 11.0)
DEAD_END_OUT_M = 5.0
DEAD_END_SKIP = frozenset({"driveway", "parking_aisle", "drive-through"})
LANDUSE_CELL_M = 10.0
"""Cell of the land-use lookup grid."""
MEASURE_REACH_M = 200.0
"""The ``road`` and ``bridge`` measures are capped here (200 means 200 or more)."""
SITE_CAP_PER_TYPE = 6000
"""Sites kept per type (ID order), so a huge map stays bounded."""

# Stunt jumps.
JUMP_SPEED_MS = 30.0
"""Take-off speed (108 km/h; own estimate of a stock car at the end of a short run-up)."""
JUMP_RAMP_DEG = 14.0
JUMP_LIP_M = 0.8
"""A placed ramp: its angle and the height of its lip above the road."""
JUMP_NATURAL_DEG = 5.0
"""A road that climbs at least this steeply into the take-off needs no ramp."""
JUMP_RUNUP_M = 50.0
JUMP_RUNUP_TURN_DEG = 20.0
JUMP_BEND_DEG = 35.0
JUMP_CREST_GRADE = 0.03
JUMP_CREST_CHANGE = 0.08
JUMP_MIN_LENGTH_M = 25.0
JUMP_MIN_APEX_M = 2.0
JUMP_MAX_RANGE_M = 160.0
JUMP_MIN_DROP_M = 3.0
JUMP_MAX_LANDING_GRADE = 0.35
JUMP_CAMERA_SIDE_M = 25.0
GRAVITY = 9.81
_DENSE_M = 5.0
_LATTICE_STEP_M = 2.0
_CELL = 50.0


# --------------------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Terrain:
    """Real elevation (metres, before any datum) on a regular grid: ``heights[r, c]``
    is at ``(x0 + c * spacing, y0 + r * spacing)``."""

    heights: F64
    spacing: float
    x0: float
    y0: float

    def at(self, x: F64 | float, y: F64 | float) -> F64:
        """Bilinear height at points (clamped to the grid)."""
        h = self.heights
        fx = (np.asarray(x, dtype=np.float64) - self.x0) / self.spacing
        fy = (np.asarray(y, dtype=np.float64) - self.y0) / self.spacing
        fx = np.clip(fx, 0.0, h.shape[1] - 1.000001)
        fy = np.clip(fy, 0.0, h.shape[0] - 1.000001)
        c = np.floor(fx).astype(np.int64)
        r = np.floor(fy).astype(np.int64)
        tx, ty = fx - c, fy - r
        a = h[r, c] * (1 - tx) + h[r, c + 1] * tx
        b = h[r + 1, c] * (1 - tx) + h[r + 1, c + 1] * tx
        out: F64 = a * (1 - ty) + b * ty
        return out

    def at1(self, x: float, y: float) -> float:
        return float(self.at(np.array([x]), np.array([y]))[0])


@dataclass(frozen=True)
class RailTrack:
    id: str
    points: F64
    yard: bool
    """A yard, siding or spur (else a running line)."""


@dataclass(frozen=True)
class LandArea:
    id: str
    kind: str
    rings: tuple[F64, ...]
    """Outer and inner rings together (even-odd)."""


@dataclass(frozen=True)
class NamedPoint:
    """A place from the map data, or a picked service spot (tag ``service=<id>``)."""

    id: str
    x: float
    y: float
    tags: tuple[tuple[str, str], ...]
    name: str | None = None


@dataclass(frozen=True)
class ZoneBox:
    district: str
    """Stable district ID (``zone:...``), never a per-build zone label."""
    name: str
    kind: str
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def size(self) -> float:
        return (self.x2 - self.x1) + (self.y2 - self.y1)


@dataclass(frozen=True)
class PickupInputs:
    extent: tuple[float, float]
    roads: RoadGraph
    """Roads at the game's drawn widths."""
    buildings: tuple[Building, ...]
    """Typed buildings with heights decided."""
    terrain: Terrain | None = None
    water: WaterBuild | None = None
    water_levels: Mapping[str, float] = field(default_factory=dict)
    """Water body ID -> level (metres, as the elevation data)."""
    rails: tuple[RailTrack, ...] = ()
    areas: tuple[LandArea, ...] = ()
    airfields: AirfieldSurface | None = None
    points: tuple[NamedPoint, ...] = ()
    zones: tuple[ZoneBox, ...] = ()
    start: tuple[float, float] = (0.0, 0.0)
    """The player start (see ``saearth.api.pickups``)."""


# --------------------------------------------------------------------------------------
# Sites
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Site:
    id: str
    type: str
    x: float
    y: float
    heading_deg: float | None
    surface: str
    """The height rule: ``ground``, ``wall`` (on a wall, about head height),
    ``under_deck`` (the ground under a bridge), ``deck`` (a bridge deck), ``roof``
    (``offset_m`` above the ground), ``underwater`` (``offset_m`` below the water
    level), ``road`` (on the carriageway)."""
    offset_m: float
    access: str
    hidden: int
    """0 in plain view, 1 tucked away, 2 well hidden."""
    metrics: Mapping[str, float]
    feature: str | None = None
    building: str | None = None
    building_class: str | None = None
    tags: tuple[tuple[str, str], ...] = ()
    reasons: tuple[str, ...] = ()
    jump: Mapping[str, Any] | None = None
    ground_m: float | None = None
    """Ground (or water level for ``underwater``) height, metres as the elevation data;
    the build subtracts its datum."""
    landuse: str = "none"
    district: str = ""
    district_name: str = ""
    zone_kind: str = ""

    def metric(self, name: str) -> float | None:
        return self.metrics.get(name)

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "position": [self.x, self.y],
            "heading_deg": self.heading_deg,
            "surface": self.surface,
            "offset_m": self.offset_m,
            "ground_m": self.ground_m,
            "access": self.access,
            "hidden": self.hidden,
            "metrics": dict(sorted(self.metrics.items())),
            "feature": self.feature,
            "building": self.building,
            "building_class": self.building_class,
            "tags": [list(t) for t in self.tags],
            "reasons": list(self.reasons),
            "jump": None if self.jump is None else dict(self.jump),
            "landuse": self.landuse,
            "district": self.district,
            "district_name": self.district_name,
            "zone_kind": self.zone_kind,
        }

    @staticmethod
    def from_json(doc: Mapping[str, Any]) -> Site:
        return Site(
            id=str(doc["id"]),
            type=str(doc["type"]),
            x=float(doc["position"][0]),
            y=float(doc["position"][1]),
            heading_deg=None if doc.get("heading_deg") is None else float(doc["heading_deg"]),
            surface=str(doc["surface"]),
            offset_m=float(doc.get("offset_m", 0.0)),
            ground_m=None if doc.get("ground_m") is None else float(doc["ground_m"]),
            access=str(doc["access"]),
            hidden=int(doc.get("hidden", 0)),
            metrics={str(k): float(v) for k, v in dict(doc.get("metrics", {})).items()},
            feature=doc.get("feature"),
            building=doc.get("building"),
            building_class=doc.get("building_class"),
            tags=tuple((str(a), str(b)) for a, b in doc.get("tags", ())),
            reasons=tuple(str(r) for r in doc.get("reasons", ())),
            jump=doc.get("jump"),
            landuse=str(doc.get("landuse", "none")),
            district=str(doc.get("district", "")),
            district_name=str(doc.get("district_name", "")),
            zone_kind=str(doc.get("zone_kind", "")),
        )


_ACCESS_COST = {
    "on_foot": 0,
    "vehicle": 1,
    "climb": 1,
    "swim": 1,
    "jump": 2,
    "boat": 2,
    "dive": 2,
    "air": 3,
}


def difficulty_of(site: Site) -> tuple[int, list[str]]:
    """Graded difficulty 1 (easy) .. 5 (hard): how hard to reach plus how hidden, plus
    one when the site lies far from any road. With the reasons (fixed text)."""
    cost = _ACCESS_COST.get(site.access, 0)
    why = [f"reached {site.access.replace('_', ' ')} (+{cost})"]
    grade = 1 + cost
    if site.hidden:
        grade += site.hidden
        why.append(f"hidden {site.hidden} (+{site.hidden})")
    road = site.metrics.get("road")
    if road is not None and road >= 150.0:
        grade += 1
        why.append("150 m or more from a road (+1)")
    return max(1, min(grade, 5)), why


def _q(v: float, cell: float) -> int:
    return math.floor(v / cell)


def _cell_key(x: float, y: float, cell: float) -> str:
    return f"{_q(x, cell)}_{_q(y, cell)}"


def _r(v: float) -> float:
    return round(float(v), 2)


# --------------------------------------------------------------------------------------
# Spatial helpers
# --------------------------------------------------------------------------------------


class _Segments:
    """Line segments with a half width each, in 50 m buckets: clearance queries
    (distance from a point to the nearest segment's edge)."""

    def __init__(self) -> None:
        self._a: list[F64] = []
        self._b: list[F64] = []
        self._half: list[float] = []
        self._owner: list[str] = []
        self.a = np.zeros((0, 2))
        self.b = np.zeros((0, 2))
        self.half = np.zeros(0)
        self.owner: list[str] = []
        self.grid: dict[tuple[int, int], list[int]] = {}

    def add(self, owner: str, points: F64, half: float) -> None:
        pts = np.asarray(points, dtype=np.float64)[:, :2]
        for p0, p1 in itertools.pairwise(pts):
            n = max(1, math.ceil(float(np.hypot(*(p1 - p0))) / 25.0))
            f = np.linspace(0.0, 1.0, n + 1)[:, None]
            seg = p0 + f * (p1 - p0)
            for k in range(n):
                self._a.append(seg[k])
                self._b.append(seg[k + 1])
                self._half.append(half)
                self._owner.append(owner)

    def freeze(self) -> _Segments:
        if self._a:
            self.a = np.asarray(self._a)
            self.b = np.asarray(self._b)
            self.half = np.asarray(self._half)
        self.owner = list(self._owner)
        reach = float(self.half.max()) if self.half.size else 0.0
        self.pad = math.ceil((reach + 12.5) / _CELL)
        for i, (x, y) in enumerate((self.a + self.b) / 2):
            self.grid.setdefault((math.floor(x / _CELL), math.floor(y / _CELL)), []).append(i)
        return self

    def _near(self, x: float, y: float, reach: float) -> NDArray[np.int64]:
        r = self.pad + math.ceil(reach / _CELL)
        gx, gy = math.floor(x / _CELL), math.floor(y / _CELL)
        cand: list[int] = []
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                cand += self.grid.get((gx + dx, gy + dy), [])
        return np.asarray(sorted(cand), dtype=np.int64)

    def clearance(
        self, x: float, y: float, reach: float = 100.0, skip: str | None = None
    ) -> tuple[float, str | None]:
        """(distance from the point to the nearest segment's edge, negative inside;
        that segment's owner), capped at ``reach``."""
        idx = self._near(x, y, reach)
        if idx.size == 0:
            return reach, None
        if skip is not None:
            idx = np.asarray([i for i in idx if self.owner[i] != skip], dtype=np.int64)
            if idx.size == 0:
                return reach, None
        sa, sb = self.a[idx], self.b[idx]
        d = sb - sa
        l2 = np.maximum((d * d).sum(axis=1), 1e-12)
        t = np.clip(((np.array([x, y]) - sa) * d).sum(axis=1) / l2, 0.0, 1.0)
        p = sa + t[:, None] * d
        dist = np.hypot(p[:, 0] - x, p[:, 1] - y) - self.half[idx]
        k = int(np.argmin(dist))
        if dist[k] > reach:
            return reach, None
        return float(dist[k]), self.owner[int(idx[k])]


class _Buildings:
    def __init__(self, buildings: Sequence[Building]) -> None:
        self.items = list(buildings)
        self.grid = buildings_index(self.items)

    def holding(self, x: float, y: float) -> int | None:
        gx, gy = math.floor(x / _CELL), math.floor(y / _CELL)
        for i in sorted(self.grid.get((gx, gy), []), key=lambda j: self.items[j].id):
            b = self.items[i]
            if point_in_ring(x, y, b.outer) and not any(point_in_ring(x, y, h) for h in b.holes):
                return i
        return None


def _roof_height(b: Building) -> float:
    for v in (b.height_m, b.eave_m, b.tag_height_m):
        if v is not None and math.isfinite(v) and v > 0:
            return float(v)
    return 6.0


class _Water:
    def __init__(self, build: WaterBuild | None) -> None:
        self.build = build
        if build is None:
            self.mask: B = np.zeros((1, 1), dtype=bool)
            self.owner: NDArray[np.int32] = np.full((1, 1), -1, dtype=np.int32)
            self.lat: Lattice | None = None
            return
        lat = build.lattice
        self.lat = lat
        self.mask = np.zeros((lat.n, lat.n), dtype=bool)
        self.owner = np.full((lat.n, lat.n), -1, dtype=np.int32)
        for k, body in enumerate(build.bodies):
            p = body.patch
            h, w = p.mask.shape
            view = self.owner[p.r0 : p.r0 + h, p.c0 : p.c0 + w]
            view[p.mask & (view < 0)] = k
            self.mask[p.r0 : p.r0 + h, p.c0 : p.c0 + w] |= p.mask

    def cell(self, x: float, y: float) -> tuple[int, int] | None:
        lat = self.lat
        if lat is None or not (lat.lo <= x < lat.hi and lat.lo <= y < lat.hi):
            return None
        return (
            min(int((y - lat.lo) // lat.m), lat.n - 1),
            min(int((x - lat.lo) // lat.m), lat.n - 1),
        )

    def body_at(self, x: float, y: float) -> int | None:
        rc = self.cell(x, y)
        if rc is None:
            return None
        k = int(self.owner[rc])
        return k if k >= 0 else None

    def wet(self, x: float, y: float) -> bool:
        rc = self.cell(x, y)
        return rc is not None and bool(self.mask[rc])


class _Context:
    """Everything the placement check and the measures need, built once."""

    def __init__(self, inp: PickupInputs) -> None:
        self.inp = inp
        self.blds = _Buildings(sorted(inp.buildings, key=lambda b: b.id))
        self.carriageways = _Segments()
        self.bridges = _Segments()
        self.rails = _Segments()
        self.runways = _Segments()
        for e in sorted(inp.roads.edges, key=lambda e: e.id):
            if e.tunnel or len(e.points) < 2:
                continue
            pts = np.asarray(e.points, dtype=np.float64)
            if e.bridge:
                self.bridges.add(e.id, pts, e.width_m / 2.0)
            elif e.for_vehicles:
                self.carriageways.add(e.id, pts, e.width_m / 2.0)
        for t in inp.rails:
            self.rails.add(t.id, t.points, RAIL_HALF_M)
        if inp.airfields is not None:
            for st in inp.airfields.strips:
                if st.kind == "runway" and len(st.points) > 1:
                    self.runways.add(st.id, st.points, st.width_m / 2.0)
        self.carriageways.freeze()
        self.bridges.freeze()
        self.rails.freeze()
        self.runways.freeze()
        self.water = _Water(inp.water)
        self.runway_areas = [
            a.rings
            for a in (inp.airfields.areas if inp.airfields is not None else ())
            if a.kind == "runway" and a.rings
        ]
        self.areas = sorted(inp.areas, key=lambda a: a.id)
        self._landuse_grid()
        self.zones = sorted(enumerate(inp.zones), key=lambda kz: (kz[1].size, kz[0]))

    def problem(
        self, x: float, y: float, surface: str, *, skip_road: str | None = None
    ) -> str | None:
        """Why a spot fails the placement rules for its surface, or None."""
        lo, hi = self.inp.extent
        if not (lo + EDGE_M <= x <= hi - EDGE_M and lo + EDGE_M <= y <= hi - EDGE_M):
            return "at the map edge"
        if surface in ("roof", "deck"):
            return None
        if surface == "underwater":
            if not self.water.wet(x, y):
                return "not in water"
            if self.carriageways.clearance(x, y, 10.0)[0] < ROAD_CLEAR_M:
                return "on a causeway"
            return None
        if self.blds.holding(x, y) is not None:
            return "inside a building"
        if surface != "road":
            if self.carriageways.clearance(x, y, 10.0, skip_road)[0] < ROAD_CLEAR_M:
                return "on a carriageway"
            if self.water.wet(x, y):
                return "in water"
        if self.rails.clearance(x, y, 10.0)[0] < RAIL_CLEAR_M:
            return "on a railway"
        if self.runways.clearance(x, y, 10.0)[0] < 2.0 or any(
            sum(point_in_ring(x, y, r) for r in rings) % 2 for rings in self.runway_areas
        ):
            return "on a runway"
        return None

    def nudge(self, x: float, y: float, surface: str) -> tuple[float, float] | None:
        """The spot itself if it passes, else the nearest passing spot within
        ``NUDGE_M`` (8 directions per ring, fixed order), else None."""
        if self.problem(x, y, surface) is None:
            return x, y
        for r in NUDGE_M:
            for k in range(8):
                a = k * math.pi / 4.0
                nx, ny = x + r * math.cos(a), y + r * math.sin(a)
                if self.problem(nx, ny, surface) is None:
                    return nx, ny
        return None

    def _landuse_grid(self) -> None:
        """Land-use kind per ``LANDUSE_CELL_M`` cell of the extent (the smallest area
        holding the cell centre wins), so lookups are one index."""
        lo, hi = self.inp.extent
        m = LANDUSE_CELL_M
        n = max(1, math.ceil((hi - lo) / m))
        self.lu_n = n
        self.lu_kinds = sorted({a.kind for a in self.areas})
        self.lu: NDArray[np.int16] = np.full((n, n), -1, dtype=np.int16)
        sized = []
        for a in self.areas:
            rings = [np.asarray(r, dtype=np.float64)[:, :2] for r in a.rings if len(r) >= 3]
            if not rings:
                continue
            rlo = np.min([r.min(axis=0) for r in rings], axis=0)
            rhi = np.max([r.max(axis=0) for r in rings], axis=0)
            sized.append((-float((rhi - rlo).prod()), a.id, a.kind, rings, rlo, rhi))
        for _size, _aid, kind, rings, rlo, rhi in sorted(sized):
            c0 = max(0, math.floor((rlo[0] - lo) / m))
            c1 = min(n - 1, math.floor((rhi[0] - lo) / m))
            r0 = max(0, math.floor((rlo[1] - lo) / m))
            r1 = min(n - 1, math.floor((rhi[1] - lo) / m))
            if c1 < c0 or r1 < r0:
                continue
            cs = np.arange(c0, c1 + 1)
            rs = np.arange(r0, r1 + 1)
            gx, gy = np.meshgrid(lo + (cs + 0.5) * m, lo + (rs + 0.5) * m)
            inside = points_in_rings(gx.ravel(), gy.ravel(), rings).reshape(gx.shape)
            view = self.lu[r0 : r1 + 1, c0 : c1 + 1]
            view[inside] = self.lu_kinds.index(kind)

    def landuse(self, x: float, y: float) -> str:
        lo, _hi = self.inp.extent
        c = math.floor((x - lo) / LANDUSE_CELL_M)
        r = math.floor((y - lo) / LANDUSE_CELL_M)
        if not (0 <= c < self.lu_n and 0 <= r < self.lu_n):
            return "none"
        k = int(self.lu[r, c])
        return self.lu_kinds[k] if k >= 0 else "none"

    def zone(self, x: float, y: float) -> ZoneBox | None:
        for _, z in self.zones:
            if z.x1 <= x <= z.x2 and z.y1 <= y <= z.y2:
                return z
        return None


# --------------------------------------------------------------------------------------
# Site makers
# --------------------------------------------------------------------------------------


def _max_filter(h: F64, r: int) -> F64:
    """Square moving maximum of radius r (separable; edges padded with -inf)."""
    pad = np.pad(h, r, constant_values=-np.inf)
    rows = np.lib.stride_tricks.sliding_window_view(pad, 2 * r + 1, axis=0).max(axis=-1)
    out: F64 = np.lib.stride_tricks.sliding_window_view(rows, 2 * r + 1, axis=1).max(axis=-1)
    return out


def _terrain_sites(ctx: _Context) -> list[Site]:
    t = ctx.inp.terrain
    if t is None:
        return []
    h = t.heights
    out: list[Site] = []
    r = max(1, round(HILL_WINDOW_M / t.spacing))
    peak = (h >= _max_filter(h, r)) & np.isfinite(h)
    rows, cols = np.nonzero(peak)
    angles = np.linspace(0.0, 2 * math.pi, 16, endpoint=False)
    reach = round(VIEW_REACH_M / t.spacing)
    for rr, cc in sorted(zip(rows.tolist(), cols.tolist(), strict=True)):
        x, y = t.x0 + cc * t.spacing, t.y0 + rr * t.spacing
        ring = t.at(x + HILL_RING_M * np.cos(angles), y + HILL_RING_M * np.sin(angles))
        prom = float(h[rr, cc] - ring.mean())
        if prom < HILL_MIN_M:
            continue
        win = h[max(rr - reach, 0) : rr + reach + 1, max(cc - reach, 0) : cc + reach + 1]
        drop = float(h[rr, cc] - np.nanmin(win))
        out.append(
            Site(
                f"hilltop:dem@{_cell_key(x, y, 25.0)}",
                "hilltop",
                x,
                y,
                None,
                "ground",
                0.0,
                "on_foot",
                0,
                {"height": round(prom, 1), "drop": round(drop, 1)},
                reasons=(
                    f"a hilltop {prom:.0f} m above the ground {HILL_RING_M:.0f} m around",
                    f"{drop:.0f} m above the lowest ground within {VIEW_REACH_M:.0f} m",
                ),
            )
        )
    # Cliff edges: the steepest drop per block.
    k = max(1, round(CLIFF_RUN_M / t.spacing))
    best: dict[tuple[int, int], tuple[float, int, int, int, int]] = {}
    for dr, dc in ((k, 0), (-k, 0), (0, k), (0, -k), (k, k), (k, -k), (-k, k), (-k, -k)):
        a = h[max(0, -dr) : h.shape[0] - max(0, dr), max(0, -dc) : h.shape[1] - max(0, dc)]
        b = h[max(0, dr) : h.shape[0] - max(0, -dr) + 0, max(0, dc) : h.shape[1] - max(0, -dc)]
        fall = a - b
        hit_r, hit_c = np.nonzero(fall >= CLIFF_DROP_M)
        for i, j in zip(hit_r.tolist(), hit_c.tolist(), strict=True):
            r0, c0 = i + max(0, -dr), j + max(0, -dc)
            x, y = t.x0 + c0 * t.spacing, t.y0 + r0 * t.spacing
            key = (_q(x, CLIFF_BLOCK_M), _q(y, CLIFF_BLOCK_M))
            d = float(fall[i, j])
            if key not in best or (d, -r0, -c0) > (best[key][0], -best[key][1], -best[key][2]):
                best[key] = (d, r0, c0, dr, dc)
    for _key, (d, r0, c0, dr, dc) in sorted(best.items()):
        x, y = t.x0 + c0 * t.spacing, t.y0 + r0 * t.spacing
        out.append(
            Site(
                f"cliff:dem@{_cell_key(x, y, 25.0)}",
                "cliff",
                x,
                y,
                heading_of(float(dc), float(dr)),
                "ground",
                0.0,
                "on_foot",
                1,
                {"drop": round(d, 1), "height": round(d, 1)},
                reasons=(f"the ground falls {d:.0f} m within {CLIFF_RUN_M:.0f} m",),
            )
        )
    return out


def _bank_distance(mask: B, lat: Lattice, x: F64, y: F64, reach: float) -> F64:
    from saearth.generate.water import _bank_distance as bank

    return bank(mask, lat, x, y, reach)


def _smoothstep(t: F64) -> F64:
    t = np.clip(t, 0.0, 1.0)
    out: F64 = t * t * (3 - 2 * t)
    return out


def _water_sites(ctx: _Context) -> list[Site]:
    w = ctx.water
    build = ctx.inp.water
    if build is None or w.lat is None:
        return []
    lat = w.lat
    out: list[Site] = []
    g = UNDERWATER_GRID_M
    areas = [round(b.area_m2) for b in build.bodies]
    for k, body in sorted(enumerate(build.bodies), key=lambda kb: kb[1].id):
        p = body.patch
        h, wd = p.mask.shape
        x_lo, x_hi = lat.lo + p.c0 * lat.m, lat.lo + (p.c0 + wd) * lat.m
        y_lo, y_hi = lat.lo + p.r0 * lat.m, lat.lo + (p.r0 + h) * lat.m
        ix = np.arange(math.ceil(x_lo / g), math.floor(x_hi / g) + 1)
        iy = np.arange(math.ceil(y_lo / g), math.floor(y_hi / g) + 1)
        if ix.size == 0 or iy.size == 0:
            continue
        gx, gy = np.meshgrid(ix * g, iy * g)
        xs, ys = gx.ravel(), gy.ravel()
        cc = np.clip(((xs - lat.lo) // lat.m).astype(np.int64), 0, lat.n - 1)
        rr = np.clip(((ys - lat.lo) // lat.m).astype(np.int64), 0, lat.n - 1)
        own = w.owner[rr, cc] == k
        if not own.any():
            continue
        xs, ys = xs[own], ys[own]
        ramp = BED_RAMP_M.get(body.kind, 20.0)
        depth_full = BED_DEPTH_M.get(body.kind, 2.0)
        dist = _bank_distance(w.mask, lat, xs, ys, ramp * 1.5)
        depth = depth_full * _smoothstep(dist / ramp)
        level = ctx.inp.water_levels.get(body.id)
        for x, y, d, b in zip(xs.tolist(), ys.tolist(), depth.tolist(), dist.tolist(), strict=True):
            if d < UNDERWATER_MIN_M:
                continue
            # Shallow water is a swim; deeper a dive, and the deepest is well hidden.
            access = "swim" if d < 1.5 else "dive"
            hidden = 1 if d >= 3.0 else 0
            out.append(
                Site(
                    f"underwater:water@{_cell_key(x, y, g)}",
                    "underwater",
                    x,
                    y,
                    None,
                    "underwater",
                    round(d, 2),
                    access,
                    hidden,
                    {"depth": round(d, 2), "area": areas[k]},
                    feature=body.id,
                    ground_m=None if level is None else round(level, 2),
                    reasons=(
                        f"under water in a {body.kind}, about {d:.1f} m deep "
                        f"({b:.0f} m from the bank)",
                    ),
                )
            )
    # Shores: the dry cell next to the bank, one per block, nearest the block centre.
    mask = w.mask
    pad = np.pad(mask, 1, constant_values=False)
    land_next = mask & ~(pad[:-2, 1:-1] & pad[2:, 1:-1] & pad[1:-1, :-2] & pad[1:-1, 2:])
    rr, cc = np.nonzero(land_next)
    shores: dict[tuple[int, int], tuple[float, float, float, int]] = {}
    for r0, c0 in zip(rr.tolist(), cc.tolist(), strict=True):
        sx, sy = float(lat.x(c0)), float(lat.y(r0))
        key = (_q(sx, SHORE_BLOCK_M), _q(sy, SHORE_BLOCK_M))
        cx, cy = (key[0] + 0.5) * SHORE_BLOCK_M, (key[1] + 0.5) * SHORE_BLOCK_M
        sd = math.hypot(sx - cx, sy - cy)
        if key not in shores or (sd, sx, sy) < shores[key][:3]:
            shores[key] = (sd, sx, sy, int(w.owner[r0, c0]))
    bodies = build.bodies
    for key, (_d, sx, sy, k) in sorted(shores.items()):
        # Step out of the water towards dry land.
        spot = None
        for step in (3.0, 5.0, 8.0):
            for a8 in range(8):
                ang = a8 * math.pi / 4.0
                nx, ny = sx + step * math.cos(ang), sy + step * math.sin(ang)
                if not w.wet(nx, ny):
                    spot = (nx, ny)
                    break
            if spot is not None:
                break
        if spot is None or k < 0:
            continue
        body = bodies[k]
        out.append(
            Site(
                f"shore:water@{key[0]}_{key[1]}",
                "shore",
                spot[0],
                spot[1],
                None,
                "ground",
                0.0,
                "on_foot",
                0,
                {"area": areas[k]},
                feature=body.id,
                reasons=(f"on the bank of a {body.kind}",),
            )
        )
    # Islands: inner rings of a body that hold dry land.
    for body in sorted(bodies, key=lambda b: b.id):
        rings = [np.asarray(r, dtype=np.float64)[:, :2] for r in body.rings]
        for i, ring in enumerate(rings):
            if len(ring) < 4:
                continue
            area = abs(_ring_area(ring))
            if area < ISLAND_MIN_M2:
                continue
            cx, cy = ring_centroid(ring)
            inside_other = any(
                j != i and point_in_ring(float(cx), float(cy), other)
                for j, other in enumerate(rings)
            )
            if not inside_other or w.wet(float(cx), float(cy)):
                continue
            out.append(
                Site(
                    f"island:water@{_cell_key(float(cx), float(cy), 50.0)}",
                    "island",
                    float(cx),
                    float(cy),
                    None,
                    "ground",
                    0.0,
                    "swim",
                    1,
                    {"area": round(area)},
                    feature=body.id,
                    reasons=(f"on an island of {area:.0f} m2 in a {body.kind}",),
                )
            )
    for pt in ctx.inp.points:
        tags = dict(pt.tags)
        if tags.get("place") not in ("island", "islet"):
            continue
        out.append(
            Site(
                f"island:{pt.id}",
                "island",
                pt.x,
                pt.y,
                None,
                "ground",
                0.0,
                "swim",
                1,
                {},
                feature=pt.id,
                tags=pt.tags,
                reasons=("a mapped island",),
            )
        )
    return out


def _ring_area(ring: F64) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def _along(points: F64, s: float) -> tuple[float, float, float, float]:
    """(x, y, ux, uy) at chainage s along a polyline."""
    seg = np.hypot(*np.diff(points, axis=0).T)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    s = min(max(s, 0.0), float(cum[-1]))
    k = min(int(np.searchsorted(cum, s, side="right")) - 1, len(points) - 2)
    k = max(k, 0)
    L = max(float(seg[k]), 1e-9)
    t = (s - cum[k]) / L
    p = points[k] + t * (points[k + 1] - points[k])
    u = (points[k + 1] - points[k]) / L
    return float(p[0]), float(p[1]), float(u[0]), float(u[1])


def _length(points: F64) -> float:
    return float(np.hypot(*np.diff(points, axis=0).T).sum()) if len(points) > 1 else 0.0


def _bridge_sites(ctx: _Context) -> list[Site]:
    out: list[Site] = []
    t = ctx.inp.terrain
    for e in sorted(ctx.inp.roads.edges, key=lambda e: e.id):
        if not e.bridge or len(e.points) < 2:
            continue
        pts = np.asarray(e.points, dtype=np.float64)[:, :2]
        L = _length(pts)
        if L < 15.0:
            continue
        src = e.source_id or e.id
        mx, my, ux, uy = _along(pts, L / 2)
        deck_h = None
        if t is not None:
            ends = t.at(pts[[0, -1], 0], pts[[0, -1], 1])
            deck_h = float((ends[0] + ends[1]) / 2 - t.at1(mx, my))
        out.append(
            Site(
                f"bridge_deck:{src}@{_cell_key(mx, my, 50.0)}",
                "bridge_deck",
                mx,
                my,
                heading_of(ux, uy),
                "deck",
                round(max(deck_h or 0.0, 0.0), 1),
                "on_foot",
                0,
                {"length": round(L, 1)},
                feature=src,
                reasons=(f"on a bridge deck {L:.0f} m long",),
            )
        )
        for fracs in ((0.15, 0.3, 0.45), (0.85, 0.7, 0.55)):
            for f in fracs:
                x, y, ux, uy = _along(pts, L * f)
                if ctx.problem(x, y, "under_deck") is not None:
                    continue
                clear = None
                if t is not None:
                    ends = t.at(pts[[0, -1], 0], pts[[0, -1], 1])
                    deck = float(ends[0] + (ends[1] - ends[0]) * f)
                    clear = deck - t.at1(x, y)
                height = round(clear, 1) if clear is not None else 5.0
                out.append(
                    Site(
                        f"under_bridge:{src}@{_cell_key(x, y, 25.0)}",
                        "under_bridge",
                        x,
                        y,
                        heading_of(ux, uy),
                        "under_deck",
                        0.0,
                        "on_foot",
                        1,
                        {"height": height, "length": round(L, 1)},
                        feature=src,
                        reasons=(f"on the ground under a bridge {L:.0f} m long",),
                    )
                )
                break
    return out


def _ray_exit(cx: float, cy: float, ux: float, uy: float, ring: F64) -> float | None:
    best: float | None = None
    nxt = np.roll(ring, -1, axis=0)
    for (ax, ay), (bx, by) in zip(ring, nxt, strict=True):
        ex, ey = bx - ax, by - ay
        den = ux * ey - uy * ex
        if abs(den) < 1e-12:
            continue
        tt = ((ax - cx) * ey - (ay - cy) * ex) / den
        s = ((ax - cx) * uy - (ay - cy) * ux) / den
        if tt > 1e-6 and -1e-9 <= s <= 1 + 1e-9 and (best is None or tt < best):
            best = float(tt)
    return best


def _building_sites(ctx: _Context) -> list[Site]:
    out: list[Site] = []
    blds = ctx.blds.items
    fronts = road_fronts(blds, ctx.inp.roads)
    lo, hi = ctx.inp.extent
    for b in blds:
        cx, cy = float(b.centroid[0]), float(b.centroid[1])
        if not (lo <= cx <= hi and lo <= cy <= hi) or b.kind != "building":
            continue
        cls = rule_class(b)
        height = _roof_height(b)
        ring = np.asarray(b.outer, dtype=np.float64)[:, :2]
        inside = point_in_ring(cx, cy, ring)
        if b.area_m2 >= ROOF_MIN_M2 and inside:
            access = "climb" if height <= CLIMB_M else "jump" if height <= JUMP_M else "air"
            out.append(
                Site(
                    f"roof:{b.id}",
                    "roof",
                    cx,
                    cy,
                    None,
                    "roof",
                    round(height, 1),
                    access,
                    1,
                    {"height": round(height, 1), "area": round(b.area_m2)},
                    feature=b.id,
                    building=b.id,
                    building_class=cls,
                    reasons=(f"on the roof of a {cls} building {height:.1f} m high",),
                )
            )
            if height >= LANDMARK_HEIGHT_M or cls in LANDMARK_CLASSES:
                out.append(
                    Site(
                        f"landmark:{b.id}",
                        "landmark",
                        cx,
                        cy,
                        None,
                        "roof",
                        round(height, 1),
                        "on_foot",
                        0,
                        {"height": round(height, 1), "area": round(b.area_m2)},
                        feature=b.id,
                        building=b.id,
                        building_class=cls,
                        reasons=(f"a landmark: a {cls} building {height:.0f} m high",),
                    )
                )
        front = fronts.get(b.id)
        if front is None or not inside or b.area_m2 < 30.0:
            continue
        ux, uy = -front.direction[0], -front.direction[1]
        tt = _ray_exit(cx, cy, ux, uy, ring)
        if tt is None:
            continue
        wx, wy = cx + ux * tt, cy + uy * tt
        heading = heading_of(ux, uy)
        for typ, out_m, surface, hidden, why in (
            ("building_back", BACK_OUT_M, "ground", 1, "behind a building, away from the street"),
            ("wall", WALL_OUT_M, "wall", 1, "on the back wall of a building"),
        ):
            px, py = wx + ux * out_m, wy + uy * out_m
            if ctx.problem(px, py, surface) is not None:
                continue
            out.append(
                Site(
                    f"{typ}:{b.id}",
                    typ,
                    px,
                    py,
                    heading,
                    surface,
                    0.0,
                    "on_foot",
                    hidden,
                    {"height": round(height, 1)},
                    feature=b.id,
                    building=b.id,
                    building_class=cls,
                    reasons=(f"{why} ({cls})",),
                )
            )
    return out


def _vehicle_degree(graph: RoadGraph) -> dict[str, int]:
    deg: dict[str, int] = {}
    for e in graph.edges:
        if e.for_vehicles:
            deg[e.start] = deg.get(e.start, 0) + 1
            deg[e.end] = deg.get(e.end, 0) + 1
    return deg


def _on_lattice(
    edges: Sequence[RoadEdge], cell: float
) -> dict[str, tuple[float, float, float, float, float]]:
    """One point per (road way, lattice cell): of the way's centre line sampled every
    ``_LATTICE_STEP_M``, the point nearest the cell centre. Keyed ``<way>@<col>_<row>``,
    so the point and its key do not depend on how the way is split into edges.
    Returns (x, y, ux, uy, width)."""
    best: dict[str, tuple[float, float, float, float, float, float]] = {}
    for e in sorted(edges, key=lambda e: e.id):
        pts = np.asarray(e.points, dtype=np.float64)[:, :2]
        if len(pts) < 2:
            continue
        src = e.source_id or e.id
        for p0, p1 in itertools.pairwise(pts):
            d = p1 - p0
            seg = float(np.hypot(*d))
            if seg < 1e-6:
                continue
            u = d / seg
            n = max(1, math.ceil(seg / _LATTICE_STEP_M))
            for k in range(n + 1):
                x, y = (p0 + d * (k / n)).tolist()
                cx, cy = _q(x, cell), _q(y, cell)
                dist = math.hypot(x - (cx + 0.5) * cell, y - (cy + 0.5) * cell)
                key = f"{src}@{cx}_{cy}"
                cand = (round(dist, 3), x, y, float(u[0]), float(u[1]), e.width_m)
                if key not in best or cand[:3] < best[key][:3]:
                    best[key] = cand
    return {k: v[1:] for k, v in sorted(best.items())}


def _road_sites(ctx: _Context) -> list[Site]:
    out: list[Site] = []
    graph = ctx.inp.roads
    nodes = {n.id: n for n in graph.nodes}
    deg = _vehicle_degree(graph)
    alleys = [
        e for e in graph.edges if e.highway == "service" and e.subclass == "alley" and not e.tunnel
    ]
    for key, (x, y, ux, uy, w) in _on_lattice(alleys, ALLEY_STEP_M).items():
        for side in (1.0, -1.0):
            off = w / 2.0 + 0.8
            px, py = x - uy * off * side, y + ux * off * side
            if ctx.problem(px, py, "ground") is None:
                out.append(
                    Site(
                        f"alley:{key}",
                        "alley",
                        px,
                        py,
                        heading_of(ux, uy),
                        "ground",
                        0.0,
                        "on_foot",
                        1,
                        {},
                        feature=key.split("@", 1)[0],
                        reasons=("in an alley",),
                    )
                )
                break
    streets = [
        e
        for e in graph.edges
        if e.for_vehicles
        and not e.bridge
        and not e.tunnel
        and e.highway not in ("motorway", "motorway_link", "service")
    ]
    highway = {e.source_id or e.id: e.highway for e in sorted(streets, key=lambda e: e.id)}
    for key, (x, y, ux, uy, _w) in _on_lattice(streets, ROAD_STEP_M).items():
        hw = highway.get(key.split("@", 1)[0], "")
        out.append(
            Site(
                f"road:{key}",
                "road",
                x,
                y,
                heading_of(ux, uy),
                "road",
                0.0,
                "on_foot",
                0,
                {},
                feature=key.split("@", 1)[0],
                reasons=(f"on a {hw} road",),
            )
        )
    for e in sorted(graph.edges, key=lambda e: e.id):
        if len(e.points) < 2 or e.tunnel:
            continue
        pts = np.asarray(e.points, dtype=np.float64)[:, :2]
        if not e.for_vehicles or e.bridge:
            continue
        if e.subclass in DEAD_END_SKIP:
            continue
        for node_id, p_end, p_prev in ((e.end, pts[-1], pts[-2]), (e.start, pts[0], pts[1])):
            node = nodes.get(node_id)
            if node is None or node.boundary or deg.get(node_id, 0) != 1:
                continue
            d = p_end - p_prev
            u = d / max(float(np.hypot(*d)), 1e-9)
            ex = float(p_end[0] + u[0] * (e.width_m / 2.0 + DEAD_END_OUT_M))
            ey = float(p_end[1] + u[1] * (e.width_m / 2.0 + DEAD_END_OUT_M))
            out.append(
                Site(
                    f"dead_end:{node_id}",
                    "dead_end",
                    ex,
                    ey,
                    heading_of(float(u[0]), float(u[1])),
                    "ground",
                    0.0,
                    "on_foot",
                    1,
                    {},
                    feature=node_id,
                    reasons=(f"past the dead end of a {e.highway} road",),
                )
            )
    return out


def _area_sites(ctx: _Context) -> list[Site]:
    out: list[Site] = []
    g = AREA_GRID_M
    for a in ctx.areas:
        if a.kind not in AREA_KINDS:
            continue
        rings = [np.asarray(r, dtype=np.float64)[:, :2] for r in a.rings if len(r) >= 3]
        if not rings:
            continue
        lo = np.maximum(np.min([r.min(axis=0) for r in rings], axis=0), ctx.inp.extent[0])
        hi = np.minimum(np.max([r.max(axis=0) for r in rings], axis=0), ctx.inp.extent[1])
        if (hi <= lo).any():
            continue
        area = abs(sum(_ring_area(r) for r in rings[:1])) - sum(
            abs(_ring_area(r)) for r in rings[1:]
        )
        step = g if area < 1_000_000 else 2 * g
        ix = np.arange(math.ceil(lo[0] / step), math.floor(hi[0] / step) + 1) * step
        iy = np.arange(math.ceil(lo[1] / step), math.floor(hi[1] / step) + 1) * step
        if ix.size == 0 or iy.size == 0:
            cx, cy = (lo + hi) / 2
            xs, ys = np.array([cx]), np.array([cy])
        else:
            gx, gy = np.meshgrid(ix, iy)
            xs, ys = gx.ravel().astype(np.float64), gy.ravel().astype(np.float64)
        inside = points_in_rings(xs, ys, rings)
        xs, ys = xs[inside], ys[inside]
        if xs.size == 0:
            continue
        edge = np.full(xs.size, np.inf)
        for r in rings:
            sa, sb = r, np.roll(r, -1, axis=0)
            for p0, p1 in zip(sa, sb, strict=True):
                d = p1 - p0
                l2 = max(float(d @ d), 1e-12)
                tt = np.clip(((xs - p0[0]) * d[0] + (ys - p0[1]) * d[1]) / l2, 0.0, 1.0)
                edge = np.minimum(edge, np.hypot(xs - p0[0] - tt * d[0], ys - p0[1] - tt * d[1]))
        blocks: dict[tuple[int, int], tuple[float, float, float]] = {}
        for x, y, d in zip(xs.tolist(), ys.tolist(), edge.tolist(), strict=True):
            key = (_q(x, AREA_BLOCK_M), _q(y, AREA_BLOCK_M))
            if key not in blocks or (-d, x, y) < (-blocks[key][2], blocks[key][0], blocks[key][1]):
                blocks[key] = (x, y, d)
        hidden = 1 if a.kind in ("wood", "scrub") else 0
        for key, (x, y, d) in sorted(blocks.items()):
            out.append(
                Site(
                    f"{a.kind}:{a.id}@{key[0]}_{key[1]}",
                    a.kind,
                    x,
                    y,
                    None,
                    "ground",
                    0.0,
                    "on_foot",
                    hidden,
                    {"area": round(area)},
                    feature=a.id,
                    reasons=(f"in a {a.kind} area, {d:.0f} m from its edge",),
                )
            )
    return out


def _airfield_sites(ctx: _Context) -> list[Site]:
    air = ctx.inp.airfields
    if air is None:
        return []
    out: list[Site] = []
    for a in sorted(air.areas, key=lambda a: a.id):
        if a.kind != "apron" or not a.rings:
            continue
        ring = np.asarray(a.rings[0], dtype=np.float64)[:, :2]
        cx, cy = ring_centroid(ring)
        out.append(
            Site(
                f"airfield:{a.id}:apron",
                "airfield",
                float(cx),
                float(cy),
                None,
                "ground",
                0.0,
                "on_foot",
                0,
                {"area": round(a.area_m2)},
                feature=a.id,
                reasons=(f"on an {'paved ' if is_paved(a.surface) else ''}apron of the airfield",),
            )
        )
    for st in sorted(air.strips, key=lambda s: s.id):
        if st.kind != "runway" or len(st.points) < 2:
            continue
        pts = np.asarray(st.points, dtype=np.float64)[:, :2]
        for end, (p, q) in (("end0", (pts[0], pts[1])), ("end1", (pts[-1], pts[-2]))):
            d = p - q
            u = d / max(float(np.hypot(*d)), 1e-9)
            off = st.width_m / 2.0 + 12.0
            x, y = float(p[0] - u[1] * off), float(p[1] + u[0] * off)
            out.append(
                Site(
                    f"airfield:{st.id}:{end}",
                    "airfield",
                    x,
                    y,
                    heading_of(float(u[0]), float(u[1])),
                    "ground",
                    0.0,
                    "on_foot",
                    0,
                    {"length": round(_length(pts))},
                    feature=st.id,
                    reasons=("beside the end of a runway",),
                )
            )
    return out


def _rail_sites(ctx: _Context) -> list[Site]:
    out: list[Site] = []
    for t in sorted(ctx.inp.rails, key=lambda t: t.id):
        pts = np.asarray(t.points, dtype=np.float64)[:, :2]
        if len(pts) < 2:
            continue
        L = _length(pts)
        step = RAIL_YARD_STEP_M if t.yard else RAIL_SIDE_STEP_M
        typ = "rail_yard" if t.yard else "rail_side"
        n = max(1, math.floor(L / step))
        for k in range(n):
            x, y, ux, uy = _along(pts, (k + 0.5) * L / n)
            for side in (1.0, -1.0):
                px, py = x - uy * RAIL_OFFSET_M * side, y + ux * RAIL_OFFSET_M * side
                if ctx.problem(px, py, "ground") is None:
                    out.append(
                        Site(
                            f"{typ}:{t.id}@{_cell_key(x, y, 25.0)}",
                            typ,
                            px,
                            py,
                            heading_of(ux, uy),
                            "ground",
                            0.0,
                            "on_foot",
                            1 if t.yard else 0,
                            {},
                            feature=t.id,
                            reasons=(
                                "beside a siding in a rail yard" if t.yard else "beside a railway",
                            ),
                        )
                    )
                    break
    return out


def _poi_sites(ctx: _Context) -> list[Site]:
    out: list[Site] = []
    lo, hi = ctx.inp.extent
    for pt in sorted(ctx.inp.points, key=lambda p: p.id):
        if dict(pt.tags).get("service") is not None and pt.id.startswith("service:"):
            continue
        if not (lo <= pt.x <= hi and lo <= pt.y <= hi):
            continue
        x, y = pt.x, pt.y
        bi = ctx.blds.holding(x, y)
        if bi is not None:
            b = ctx.blds.items[bi]
            # Step out of the building towards the nearest street.
            near = ctx.carriageways.clearance(x, y, 200.0)
            del near
            ring = np.asarray(b.outer, dtype=np.float64)[:, :2]
            best: tuple[float, float, float] | None = None
            for k in range(16):
                a = k * math.pi / 8.0
                tt = _ray_exit(x, y, math.cos(a), math.sin(a), ring)
                if tt is None:
                    continue
                px, py = x + math.cos(a) * (tt + 1.0), y + math.sin(a) * (tt + 1.0)
                if best is None or tt < best[0]:
                    best = (tt, px, py)
            if best is None:
                continue
            x, y = best[1], best[2]
        out.append(
            Site(
                f"poi:{pt.id}",
                "poi",
                x,
                y,
                None,
                "ground",
                0.0,
                "on_foot",
                0,
                {},
                feature=pt.id,
                tags=pt.tags,
                reasons=("at a mapped place",),
            )
        )
    return out


# --------------------------------------------------------------------------------------
# Stunt jumps
# --------------------------------------------------------------------------------------


def _dense(points: F64) -> F64:
    out = [points[0]]
    for p0, p1 in itertools.pairwise(points):
        n = max(1, math.ceil(float(np.hypot(*(p1 - p0))) / _DENSE_M))
        for k in range(1, n + 1):
            out.append(p0 + (p1 - p0) * (k / n))
    return np.asarray(out)


def _dirs(pts: F64) -> F64:
    d = np.diff(pts, axis=0)
    n = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)
    out: F64 = d / n[:, None]
    return out


def _angle(u: F64, v: F64) -> float:
    return math.degrees(math.acos(max(-1.0, min(1.0, float(u @ v)))))


def _launches(e: RoadEdge, pts: F64, z: F64, deg: Mapping[str, int]) -> list[tuple[int, str]]:
    """(index into pts, why) of take-off points for travel along pts."""
    out: list[tuple[int, str]] = []
    n = len(pts)
    if n < 4:
        return out
    u = _dirs(pts)
    w = max(1, round(15.0 / _DENSE_M))
    for i in range(w, n - w):
        a = u[max(i - w, 0) : i].mean(axis=0)
        b = u[i : min(i + w, n - 1)].mean(axis=0)
        a /= max(float(np.hypot(*a)), 1e-9)
        b /= max(float(np.hypot(*b)), 1e-9)
        if _angle(a, b) >= JUMP_BEND_DEG:
            out.append((i, "bend"))
    c = max(1, round(25.0 / _DENSE_M))
    for i in range(c, n - c):
        up = (z[i] - z[i - c]) / (c * _DENSE_M)
        down = (z[i + c] - z[i]) / (c * _DENSE_M)
        if up >= JUMP_CREST_GRADE and down <= -JUMP_CREST_GRADE and up - down >= JUMP_CREST_CHANGE:
            out.append((i, "crest"))
    if deg.get(e.end, 0) == 1:
        out.append((n - 1, "dead_end"))
    return out


def find_jumps(ctx_or_inputs: PickupInputs | _Context) -> list[Site]:
    """Stunt jump sites: take-offs at dead ends, the outside of sharp bends and road
    crests, each with a straight run-up of at least ``JUMP_RUNUP_M``, flown as a
    point mass at ``JUMP_SPEED_MS`` off the road's own climb (a natural take-off when
    it climbs at least ``JUMP_NATURAL_DEG``) or a placed ramp (``JUMP_RAMP_DEG``,
    ``JUMP_LIP_M``). A jump is kept when it flies at least ``JUMP_MIN_LENGTH_M``, rises
    ``JUMP_MIN_APEX_M`` over the ground, clears every building, lands on dry ground
    that is not too steep and is worth it: a natural take-off, a drop of
    ``JUMP_MIN_DROP_M`` or more, or water, a road or a railway under it."""
    ctx = ctx_or_inputs if isinstance(ctx_or_inputs, _Context) else _Context(ctx_or_inputs)
    t = ctx.inp.terrain
    if t is None:
        return []
    deg = _vehicle_degree(ctx.inp.roads)
    found: dict[str, Site] = {}
    for e in sorted(ctx.inp.roads.edges, key=lambda e: e.id):
        if not e.for_vehicles or e.bridge or e.tunnel or len(e.points) < 2:
            continue
        if e.subclass in DEAD_END_SKIP:
            continue
        base = _dense(np.asarray(e.points, dtype=np.float64)[:, :2])
        for forward in (True, False):
            pts = base if forward else base[::-1].copy()
            fake = e if forward else replace(e, start=e.end, end=e.start)
            z = t.at(pts[:, 0], pts[:, 1])
            for i, why in _launches(fake, pts, z, deg):
                site = _fly(ctx, e, pts, z, i, why)
                if site is not None and site.id not in found:
                    found[site.id] = site
    return [found[k] for k in sorted(found)]


def _fly(ctx: _Context, e: RoadEdge, pts: F64, z: F64, i: int, why: str) -> Site | None:
    t = ctx.inp.terrain
    assert t is not None
    if i < 2:
        return None
    u = _dirs(pts)
    head = u[max(i - 3, 0) : i].mean(axis=0)
    head /= max(float(np.hypot(*head)), 1e-9)
    # Run-up: back along the road while it stays straight.
    run = 0.0
    k = i - 1
    while k >= 0 and _angle(u[k], head) <= JUMP_RUNUP_TURN_DEG:
        run += float(np.hypot(*(pts[k + 1] - pts[k])))
        k -= 1
    if run < JUMP_RUNUP_M:
        return None
    back = max(1, round(15.0 / _DENSE_M))
    grade = (z[i] - z[max(i - back, 0)]) / (min(back, i) * _DENSE_M)
    natural = math.degrees(math.atan(grade)) >= JUMP_NATURAL_DEG
    theta = math.atan(grade) if natural else math.radians(JUMP_RAMP_DEG)
    x0, y0 = float(pts[i][0]), float(pts[i][1])
    z0 = float(z[i]) + (0.0 if natural else JUMP_LIP_M)
    vx = JUMP_SPEED_MS * math.cos(theta)
    vz = JUMP_SPEED_MS * math.sin(theta)
    steps = np.arange(1.0, JUMP_MAX_RANGE_M + 1.0)
    xs = x0 + head[0] * steps
    ys = y0 + head[1] * steps
    tt = steps / vx
    zs = z0 + vz * tt - 0.5 * GRAVITY * tt * tt
    gs = t.at(xs, ys)
    below = np.nonzero((zs <= gs) & (steps >= 3.0))[0]
    if below.size == 0:
        return None
    land = int(below[0])
    length = float(steps[land])
    clear = zs[: land + 1] - gs[: land + 1]
    apex = float(clear.max())
    if length < JUMP_MIN_LENGTH_M or apex < JUMP_MIN_APEX_M:
        return None
    lx, ly = float(xs[land]), float(ys[land])
    lo, hi = ctx.inp.extent
    if not (lo + EDGE_M <= lx <= hi - EDGE_M and lo + EDGE_M <= ly <= hi - EDGE_M):
        return None
    crosses: set[str] = set()
    for j in range(0, land + 1, 2):
        px, py = float(xs[j]), float(ys[j])
        bi = ctx.blds.holding(px, py)
        if bi is not None:
            b = ctx.blds.items[bi]
            if zs[j] < gs[j] + _roof_height(b) + 1.0:
                return None
            crosses.add("building")
        if ctx.water.wet(px, py):
            crosses.add("water")
        if j > 6 and ctx.carriageways.clearance(px, py, 5.0, e.id)[0] < 0:
            crosses.add("road")
        if ctx.rails.clearance(px, py, 5.0)[0] < 0:
            crosses.add("railway")
    if ctx.water.wet(lx, ly) or ctx.blds.holding(lx, ly) is not None:
        return None
    if ctx.rails.clearance(lx, ly, 5.0)[0] < RAIL_CLEAR_M:
        return None
    g_land = abs(float(gs[min(land + 3, len(gs) - 1)] - gs[max(land - 3, 0)])) / 6.0
    if g_land > JUMP_MAX_LANDING_GRADE:
        return None
    drop = float(z[i] - gs[land])
    if not (natural or drop >= JUMP_MIN_DROP_M or crosses & {"water", "road", "railway"}):
        return None
    air = float(tt[land])
    hx, hy = float(head[0]), float(head[1])
    mid = land // 2
    cam = (float(xs[mid] - hy * JUMP_CAMERA_SIDE_M), float(ys[mid] + hx * JUMP_CAMERA_SIDE_M))
    start = pts[k + 1]
    heading = heading_of(hx, hy)
    octant = round(heading / 45.0) % 8
    src = e.source_id or e.id
    reasons = [
        f"take-off at a {why.replace('_', ' ')} after a {run:.0f} m straight run-up",
        "the road climbs into it: no ramp needed"
        if natural
        else f"needs a ramp ({JUMP_RAMP_DEG:.0f} degrees)",
        f"flies {length:.0f} m, {air:.1f} s, up to {apex:.1f} m over the ground",
    ]
    if drop >= 1.0:
        reasons.append(f"lands {drop:.0f} m lower")
    if crosses:
        reasons.append("over " + ", ".join(sorted(crosses)))
    return Site(
        f"jump:{src}@{_cell_key(x0, y0, 25.0)}:{octant}",
        "jump",
        x0,
        y0,
        heading,
        "road",
        0.0,
        "vehicle",
        2 if length >= 80.0 else 1 if length >= 50.0 else 0,
        {
            "length": round(length, 1),
            "air": round(air, 2),
            "height": round(apex, 1),
            "drop": round(drop, 1),
        },
        feature=src,
        reasons=tuple(reasons),
        jump={
            "takeoff": [_r(x0), _r(y0)],
            "heading_deg": heading,
            "run_up_m": round(run, 1),
            "run_up_start": [_r(start[0]), _r(start[1])],
            "landing": [_r(lx), _r(ly)],
            "landing_box_m": [12.0, 8.0],
            "camera": [_r(cam[0]), _r(cam[1])],
            "camera_above_m": 6.0,
            "needs_ramp": not natural,
            "launch_deg": round(math.degrees(theta), 1),
            "speed_ms": JUMP_SPEED_MS,
            "trigger": why,
            "crosses": sorted(crosses),
        },
    )


# --------------------------------------------------------------------------------------
# The stage
# --------------------------------------------------------------------------------------


def find_sites(inp: PickupInputs) -> tuple[tuple[Site, ...], dict[str, Any]]:
    """Every site of the map, sorted by ID, with stats (per type: made, kept, and why
    sites were dropped)."""
    ctx = _Context(inp)
    raw: list[Site] = []
    raw += _terrain_sites(ctx)
    raw += _water_sites(ctx)
    raw += _bridge_sites(ctx)
    raw += _building_sites(ctx)
    raw += _road_sites(ctx)
    raw += _area_sites(ctx)
    raw += _airfield_sites(ctx)
    raw += _rail_sites(ctx)
    raw += _poi_sites(ctx)
    raw += find_jumps(ctx)
    stats: dict[str, dict[str, int]] = {}
    seen: dict[str, Site] = {}
    t = inp.terrain
    for s in sorted(raw, key=lambda s: s.id):
        st = stats.setdefault(s.type, {"made": 0, "kept": 0})
        st["made"] += 1
        if s.id in seen:
            st["duplicate"] = st.get("duplicate", 0) + 1
            continue
        if st["kept"] >= SITE_CAP_PER_TYPE:
            st["over_cap"] = st.get("over_cap", 0) + 1
            continue
        x, y = s.x, s.y
        if s.surface in ("ground", "wall", "under_deck") and s.type not in ("wall",):
            spot = ctx.nudge(x, y, s.surface)
            if spot is None:
                why = ctx.problem(x, y, s.surface) or "no spot"
                st[why] = st.get(why, 0) + 1
                continue
            x, y = spot
        else:
            why_not = ctx.problem(x, y, s.surface, skip_road=None)
            if why_not is not None:
                st[why_not] = st.get(why_not, 0) + 1
                continue
        st["kept"] += 1
        seen[s.id] = _enrich(ctx, s, x, y, t)
    return tuple(seen[k] for k in sorted(seen)), {k: stats[k] for k in sorted(stats)}


def _enrich(ctx: _Context, s: Site, x: float, y: float, t: Terrain | None) -> Site:
    inp = ctx.inp
    metrics = dict(s.metrics)
    metrics["start"] = round(math.hypot(x - inp.start[0], y - inp.start[1]), 1)
    road = ctx.carriageways.clearance(x, y, MEASURE_REACH_M)[0]
    metrics["road"] = round(max(road, 0.0), 1)
    bridge = ctx.bridges.clearance(x, y, MEASURE_REACH_M)[0]
    metrics["bridge"] = round(max(bridge, 0.0), 1)
    z = ctx.zone(x, y)
    ground = s.ground_m
    if ground is None and t is not None and s.surface != "underwater":
        ground = round(t.at1(x, y), 2)
    return replace(
        s,
        x=_r(x),
        y=_r(y),
        metrics=metrics,
        ground_m=ground,
        landuse=ctx.landuse(x, y),
        district=z.district if z is not None else "",
        district_name=z.name if z is not None else "",
        zone_kind=z.kind if z is not None else "",
    )


def grid_zones(extent: tuple[float, float], cell_m: float = 1500.0) -> tuple[ZoneBox, ...]:
    """Fallback districts when the map has no zone plan: a square grid, named by its
    cell (``zone:grid:<col>_<row>``), kind ``unknown``."""
    lo, hi = extent
    n = max(1, round((hi - lo) / cell_m))
    step = (hi - lo) / n
    out = []
    for r in range(n):
        for c in range(n):
            out.append(
                ZoneBox(
                    f"zone:grid:{c}_{r}",
                    f"grid {c}-{r}",
                    "unknown",
                    lo + c * step,
                    lo + r * step,
                    lo + (c + 1) * step,
                    lo + (r + 1) * step,
                )
            )
    return tuple(out)


def iter_types(sites: Iterable[Site]) -> dict[str, int]:
    out: dict[str, int] = {}
    for s in sites:
        out[s.type] = out.get(s.type, 0) + 1
    return dict(sorted(out.items()))
