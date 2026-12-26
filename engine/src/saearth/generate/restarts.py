"""Respawn (restart) points from the hospital and police picks of the service scan.

After being wasted the game puts the player at the nearest hospital restart point,
after being busted at the nearest police one (``ADD_HOSPITAL_RESTART`` /
``ADD_POLICE_RESTART`` in the script, ``saearth.scm.minimal``). This module turns the
picks into those points, on the map the build actually builds:

- The pick's building is looked up in the build's own footprints (the scan's bridge
  rebuilds the buildings itself and can name a footprint the build reshapes or drops).
  A pick whose building is gone uses the building at its place, else the place itself.
- The door is recomputed on that footprint with the same rule as the scan
  (``saearth.generate.poi_doors``): on the street front, facing the street. A building
  with no street within the scan's reach faces the nearest street within
  ``WIDE_REACH_M``.
- The build's decided fronts come first (``DoorFinder(fronts=)``): the fronts the
  facades are drawn with (a shopping centre faces its car park,
  ``saearth.generate.retail_parks``) and the sign fronts of buildings with no street
  in reach (``saearth.generate.shopnames``), so a door is on the wall the drawn front
  and the boards are on, not on the wall nearest some far street (owner's play test,
  docs/spikes/102: a shop's marker stood on the blank back wall of a plaza). The room
  in front of a door on such a front is measured straight out of it, to the first
  carriageway; with none within ``WIDE_REACH_M`` no street limits it.
- A shopping centre drawn as a row of shop units (a retail-park class with no
  entrance of its own) gives each pick its own door: the drawn door bay
  (``_facademesh.UnitDoor``) nearest the pick's own point, a bay no other pick has
  taken while one is free (``DoorFinder.claim``). Before the walls are drawn (the
  business stage's entrance test) the door is the point of the front walls nearest the
  pick; the drawn bay is at most half a unit from it along the same wall.
- A point stepped out of a door keeps ``POST_CLEAR_M`` from the posts of a covered
  walk (``DoorFinder(posts=)``).
- The point stands ``STEP_OUT_M`` outside the outline along the door heading, so the
  player is not put inside the (solid) building, but stays ``KERB_M`` short of the
  carriageway and outside every other footprint (attached rows). Height: the ground
  there (the game adds 1 m when it puts the player down).
- Drawn solids (``saearth.generate.clearance``, given as ``solids``): the point keeps
  ``clearance.RESTART_CLEAR_M`` from every solid a restart point keeps clear of (the
  building, its door stair and handrails, a garage, a wall), so the player comes back
  on clear ground and can walk away (owner's play test of Cork, report 175: the
  player came back inside the front steps of a police station). Where the stepped-out
  point is not clear, it moves further out along the door heading (past the foot of
  the door's stair) as far as the kerb allows, else to the nearest clear point within
  ``SOLID_REACH_M`` that is ``KERB_M`` off the carriageway; the heading stays the
  door's.
- Heading: the door heading (the way the player looks stepping out, towards the
  street). The game turns it into the player's heading in degrees, 0 north,
  counter-clockwise (gta-reversed ``CGameLogic::RestorePlayerStuffDuringResurrection``),
  the convention of ``poi_doors``.

Limits: the game keeps ``MAX_RESTART_POINTS`` (10) of each kind in fixed arrays and
does not check the count (gta-reversed ``CRestart``); gtamods documents 8 hospital
points as the safe number. Picks beyond the cap are dropped by score.

With no usable pick of a kind (a map with no hospital, clinic or doctors, or no police
station, office or fire station in its data: the service table's substitutes come
first, ``data/services``), the point is placed by rule at a central building: the
building with a street front of at least ``CENTRAL_MIN_AREA_M2`` nearest the player
start, standing outside its street door like any other pick (``how`` ``central``); the
plan's notes say so for the findings. Only with no such building is the player start
itself used.

Pure function of its inputs; iteration in pick order, ties by ID (rule 8).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from saearth.generate import clearance
from saearth.generate._facademesh import MIN_BAY_EDGE_M, POST_M, UnitDoor, facing_edges
from saearth.generate.building_class import Front, road_fronts
from saearth.generate.buildings import RETAIL_PARK_CLASSES, roof_only, rule_class
from saearth.generate.poi_doors import (
    DOOR_OUT_M,
    Door,
    StreetIndex,
    building_at,
    buildings_index,
    door_for_building,
    door_for_point,
    heading_of,
)
from saearth.generate.poi_selection import Pick
from saearth.model.buildings import Building, signed_area
from saearth.model.roadgraph import RoadGraph

__all__ = [
    "CENTRAL_MIN_AREA_M2",
    "CENTRAL_REACH_M",
    "HOSPITAL_SERVICE",
    "KERB_M",
    "MAX_RESTART_POINTS",
    "POLICE_SERVICE",
    "POST_CLEAR_M",
    "STEP_OUT_M",
    "WIDE_REACH_M",
    "DoorFinder",
    "FoundDoor",
    "RestartPlan",
    "RestartSite",
    "front_wall_point",
    "plan_restarts",
]

HOSPITAL_SERVICE = "hospital"
POLICE_SERVICE = "police"

ROOF_SITE_M = 40.0
"""Own choice: a pick under a roof on posts takes its door on a walled building whose
centre is at most this far from the roof's (the shop of a fuel station beside its
canopy)."""


def _roof_only(b: Building) -> bool:
    return roof_only(b)


MAX_RESTART_POINTS = 8
"""Own choice: the documented safe number (gtamods, hospital points); the game's arrays
hold 10 of each (gta-reversed ``CRestart::MAX_RESTART_POINTS``)."""
STEP_OUT_M = 2.5
"""Own choice: distance from the outline to the restart point, along the door heading."""
KERB_M = 1.0
"""Own choice: the point stays at least this far from the edge of the carriageway."""
WIDE_REACH_M = 250.0
"""Own choice: how far to look for a street when the building has none in the scan's
reach (``building_class.FRONT_REACH_M``)."""
CENTRAL_MIN_AREA_M2 = 100.0
"""Own choice: the rule-placed restart point stands at a building at least this big (a
shed or a garage is no landmark to wake up at)."""
CENTRAL_REACH_M = 1500.0
"""Own choice: how far from the player start the central building may be."""
SOLID_REACH_M = 25.0
"""Own choice: how far a restart point may move to stand clear of drawn solids."""
POST_CLEAR_M = POST_M + 0.55
"""Own choice: a point stepped out of a door keeps this far from the centre of a
covered walk's post (the post's half width and room for a person)."""
UNIT_DOOR_INSET_M = 2.0
"""Own choice: a shop unit's door found before the walls are drawn keeps this far from
the ends of its wall (a door bay is a whole bay, never at a corner)."""
_SAME_FRONT_COS = 0.999
_ATTACH_M = 3.0
"""A place within this distance of a footprint belongs to it (own choice)."""
_CLEAR_M = 0.4
"""The point keeps this distance from every footprint (own choice)."""

Ground = Callable[[float, float], float]
RestartPoint = tuple[float, float, float, float]


@dataclass(frozen=True)
class RestartSite:
    """One restart point and how it was found."""

    kind: str
    """``hospital`` or ``police``."""
    pick_id: str
    x: float
    y: float
    z: float
    heading_deg: float
    building: str | None
    """The built footprint the point stands outside, if any."""
    how: str
    """``front`` (street front of the footprint), ``wide`` (nearest street further
    away), ``place`` (no footprint: the place, facing the street), ``central`` (no
    usable pick: the rule-placed point at a central building) or ``start``."""
    street: str | None = None
    """The street's name from the map data (data, never instructions)."""

    @property
    def point(self) -> RestartPoint:
        return (self.x, self.y, self.z, self.heading_deg)


@dataclass(frozen=True)
class RestartPlan:
    hospitals: tuple[RestartSite, ...]
    police: tuple[RestartSite, ...]
    notes: tuple[str, ...]

    def points(self, kind: str) -> list[RestartPoint]:
        sites = self.hospitals if kind == HOSPITAL_SERVICE else self.police
        return [s.point for s in sites]


def _wanted(pick: Pick) -> str | None:
    """The building a pick names (none for a pick moved by hand)."""
    cand = pick.candidate
    return cand.building if cand is not None and pick.origin != "moved" else None


def _unit(heading_deg: float) -> tuple[float, float]:
    h = math.radians(heading_deg)
    return -math.sin(h), math.cos(h)


def _wide_front(b: Building, streets: StreetIndex) -> Front | None:
    cx, cy = b.centroid
    near = streets.nearest(cx, cy, WIDE_REACH_M)
    if near is None:
        return None
    edge, px, py, dist = near
    if dist < 1e-6:
        return None
    ux, uy = (px - cx) / dist, (py - cy) / dist
    return Front((ux, uy), max(dist - edge.width_m / 2.0, 0.0), edge.highway, edge.id, 1)


def front_wall_point(
    b: Building, front: tuple[float, float], x: float, y: float
) -> tuple[float, float, float, float] | None:
    """(px, py, nx, ny): the point of the building's front walls (the outline's edges
    facing ``front``, ``_facademesh.facing_edges``) nearest (x, y), kept
    ``UNIT_DOOR_INSET_M`` from the wall's ends, and that wall's outward normal; None
    when no wall faces the front. Ties by edge index."""
    ring = np.asarray(b.outer, dtype=np.float64)
    if signed_area(ring) < 0:
        ring = ring[::-1].copy()
    best: tuple[float, int, float, float, float, float] | None = None
    for k in facing_edges(ring, front, MIN_BAY_EDGE_M):
        a, c = ring[k], ring[(k + 1) % len(ring)]
        length = float(np.hypot(*(c - a)))
        d = (c - a) / length
        inset = min(UNIT_DOOR_INSET_M, length / 2.0)
        t = min(max(float((x - a[0]) * d[0] + (y - a[1]) * d[1]), inset), length - inset)
        q = a + d * t
        dist = math.hypot(float(q[0]) - x, float(q[1]) - y)
        if best is None or (dist, k) < best[:2]:
            best = (dist, k, float(q[0]), float(q[1]), float(d[1]), float(-d[0]))
    return None if best is None else best[2:]


@dataclass(frozen=True)
class FoundDoor:
    """A pick's door on the build's own footprints and roads."""

    door: Door
    building: str | None
    how: str
    """``front``, ``wide`` or ``place`` (see ``RestartSite.how``)."""
    note: str | None = None


class DoorFinder:
    """Doors of picks on the build's own footprints and roads (shared by the restart
    points and the shop doors).

    ``fronts``: the build's decided fronts (the facades' fronts with the sign fronts);
    they come before the finder's own street fronts and the wide front. ``unit_doors``:
    the door bays drawn on the shopping centres' front walls; ``posts``: the centres of
    the covered walks' posts (module docstring)."""

    def __init__(
        self,
        buildings: Sequence[Building],
        roads: RoadGraph | None,
        fronts: Mapping[str, Front] | None = None,
        unit_doors: Sequence[UnitDoor] = (),
        posts: Sequence[tuple[float, float]] = (),
    ) -> None:
        self.buildings = buildings
        self.streets = StreetIndex(roads)
        self.by_id = {b.id: i for i, b in enumerate(buildings)}
        self.grid = buildings_index(buildings)
        own = road_fronts(buildings, roads) if roads is not None else {}
        self.street_fronts: Mapping[str, Front] = own
        """The buildings' own street fronts (``road_fronts``), before the decided ones."""
        self.fronts = dict(own)
        self.given: set[str] = set()
        """Buildings whose front the build decided."""
        self.off_street: set[str] = set()
        """Those whose decided front is not their nearest street's (a car park side)."""
        for bid in sorted(fronts or {}):
            if bid not in self.by_id:
                continue
            f = (fronts or {})[bid]
            mine = own.get(bid)
            if (
                mine is None
                or mine.edge_id != f.edge_id
                or mine.direction[0] * f.direction[0] + mine.direction[1] * f.direction[1]
                < _SAME_FRONT_COS
            ):
                self.off_street.add(bid)
            self.given.add(bid)
            self.fronts[bid] = f
        self.unit_doors: dict[str, list[UnitDoor]] = {}
        for u in unit_doors:
            self.unit_doors.setdefault(u.building, []).append(u)
        self.posts = np.asarray(list(posts), dtype=np.float64).reshape(-1, 2)
        self._claims: dict[str, dict[int, str]] = {}
        self._bay_of: dict[str, tuple[str, int]] = {}

    def _site(self, pick: Pick) -> tuple[Building | None, str | None, str | None]:
        """(building, roof note, why not): the built footprint a pick's door goes on
        (None: a free-standing place); ``why not`` is set when the pick stands under a
        roof on posts with no walled building beside it."""
        return self._site_at(pick.id, _wanted(pick), pick.x, pick.y)

    def _site_at(
        self, pid: str, wanted: str | None, x: float, y: float
    ) -> tuple[Building | None, str | None, str | None]:
        """``_site`` for the place ``pid`` at (x, y) whose building is ``wanted``."""
        b: Building | None = None
        if wanted is not None and wanted in self.by_id:
            b = self.buildings[self.by_id[wanted]]
        else:
            hit = building_at(x, y, self.buildings, self.grid, _ATTACH_M)
            if hit is not None:
                b = self.buildings[hit[0]]
        if b is not None and _roof_only(b):
            # A roof on posts (a fuel canopy) has no wall for a door: the door goes on
            # the nearest walled building of the same site (docs/spikes/46, 47).
            walled = self._walled_near(b)
            if walled is None:
                return (
                    None,
                    None,
                    f"{pid}: its building {b.id} is a roof on posts and no walled "
                    f"building stands within {ROOF_SITE_M:.0f} m, left out",
                )
            return (
                walled,
                f"{pid}: its building {b.id} is a roof on posts, door on {walled.id}",
                None,
            )
        return b, None, None

    def _multi_unit(self, b: Building) -> bool:
        """A shopping centre drawn as a row of shop units, with no entrance of its
        own: each pick in it takes its own unit's door."""
        return b.entrance is None and b.id in self.given and rule_class(b) in RETAIL_PARK_CLASSES

    def _bay(self, pid: str, x: float, y: float, bid: str, bays: Sequence[UnitDoor]) -> int:
        """The drawn door bay of the pick ``pid`` at (x, y): the nearest to its own
        point that no other pick has taken; the nearest of all when every bay is taken.
        A pick keeps its bay for the finder's life. Ties by bay order."""
        have = self._bay_of.get(pid)
        if have is not None and have[0] == bid:
            return have[1]
        order = sorted(
            range(len(bays)),
            key=lambda i: (math.hypot(bays[i].x - x, bays[i].y - y), i),
        )
        claims = self._claims.setdefault(bid, {})
        i = next((j for j in order if j not in claims), order[0])
        claims.setdefault(i, pid)
        self._bay_of[pid] = (bid, i)
        return i

    def claim(self, picks: Sequence[Pick]) -> None:
        """Give every pick standing in a row of shop units its door bay, in the order
        given. Every stage that places things at those doors claims with the same
        list (all the map's picks), so a pick has the same bay in each."""
        for p in picks:
            b, _, _ = self._site(p)
            if b is not None and self._multi_unit(b) and self.unit_doors.get(b.id):
                self._bay(p.id, p.x, p.y, b.id, self.unit_doors[b.id])

    def unit_door(self, pick: Pick) -> UnitDoor | None:
        """The drawn door bay a pick's door stands at, or None (not in a row of shop
        units, or no bay drawn)."""
        b, _, _ = self._site(pick)
        if b is None or not self._multi_unit(b) or not self.unit_doors.get(b.id):
            return None
        bays = self.unit_doors[b.id]
        return bays[self._bay(pick.id, pick.x, pick.y, b.id, bays)]

    def _unit_door(self, pid: str, x: float, y: float, b: Building, front: Front) -> Door | None:
        """The door of the pick ``pid`` at (x, y) in a row of shop units (module
        docstring), or None when the building has no wall facing its front."""
        bays = self.unit_doors.get(b.id)
        if bays:
            u = bays[self._bay(pid, x, y, b.id, bays)]
            px, py, nx, ny = u.x, u.y, u.nx, u.ny
        else:
            hit = front_wall_point(b, front.direction, x, y)
            if hit is None:
                return None
            px, py, nx, ny = hit
        edge = self.streets.by_id.get(front.edge_id)
        dist = max(front.setback_m, 0.0) + (edge.width_m / 2.0 if edge is not None else 0.0)
        return Door(
            round(px + nx * DOOR_OUT_M, 2),
            round(py + ny * DOOR_OUT_M, 2),
            heading_of(nx, ny),
            front.edge_id,
            edge.name if edge is not None else None,
            front.highway,
            round(dist, 1),
        )

    def find(self, pick: Pick) -> tuple[FoundDoor | None, str | None]:
        """(door, note); the door is None when no street is near enough."""
        return self.find_at(pick.id, _wanted(pick), pick.x, pick.y)

    def find_at(
        self, pid: str, wanted: str | None, x: float, y: float
    ) -> tuple[FoundDoor | None, str | None]:
        """``find`` for a place that is not a pick (the service scan's candidates):
        ``pid`` names it in the notes, ``wanted`` is its building (None: the building
        at (x, y), if any) and (x, y) its own point."""
        b, roof_note, why_not = self._site_at(pid, wanted, x, y)
        if why_not is not None:
            return None, why_not
        door: Door | None = None
        how = "place"
        if b is not None:
            front = self.fronts.get(b.id)
            how = "front"
            if front is None:
                front = _wide_front(b, self.streets)
                how = "wide"
            if front is not None:
                unit = self._unit_door(pid, x, y, b, front) if self._multi_unit(b) else None
                door = unit if unit is not None else door_for_building(b, front, self.streets)
                if b.entrance is not None or unit is not None or b.id in self.off_street:
                    door = self._straight_out(door, b.id in self.off_street)
            else:
                b = None
        if door is None:
            door = door_for_point(x, y, self.streets)
            how = "place"
        if door is None:
            near = self.streets.nearest(x, y, WIDE_REACH_M)
            if near is None:
                return None, f"{pid}: no street within {WIDE_REACH_M:.0f} m, left out"
            edge, px, py, dist = near
            heading = 0.0 if dist < 1e-6 else math.degrees(math.atan2(-(px - x), py - y))
            door = Door(x, y, round(heading % 360.0, 1), edge.id, edge.name, edge.highway, dist)
        note = roof_note
        if wanted is not None and wanted not in self.by_id:
            note = f"{pid}: building {wanted} is not in the build, used {how}"
        return FoundDoor(door, b.id if b is not None else None, how, note), note

    def _walled_near(self, roof: Building) -> Building | None:
        """The walled building nearest a roof on posts (outline to centroid gap), within
        ``ROOF_SITE_M``, with a street front; ties by ID."""
        rx, ry = roof.centroid
        best: tuple[float, str] | None = None
        for b in self.buildings:
            if b.id == roof.id or _roof_only(b) or b.id not in self.fronts:
                continue
            d = math.hypot(b.centroid[0] - rx, b.centroid[1] - ry)
            if d <= ROOF_SITE_M and (best is None or (d, b.id) < best):
                best = (d, b.id)
        return None if best is None else self.buildings[self.by_id[best[1]]]

    def central(self, x: float, y: float) -> FoundDoor | None:
        """The street door of the building with a street front, of at least
        ``CENTRAL_MIN_AREA_M2``, nearest (x, y) within ``CENTRAL_REACH_M``; ties by ID."""
        best: tuple[float, str] | None = None
        for b in self.buildings:
            if b.id not in self.fronts or b.area_m2 < CENTRAL_MIN_AREA_M2:
                continue
            d = math.hypot(b.centroid[0] - x, b.centroid[1] - y)
            if d <= CENTRAL_REACH_M and (best is None or (d, b.id) < best):
                best = (d, b.id)
        if best is None:
            return None
        b = self.buildings[self.by_id[best[1]]]
        door = door_for_building(b, self.fronts[b.id], self.streets)
        if b.id in self.off_street:
            door = self._straight_out(door, True)
        return FoundDoor(door, b.id, "central")

    def _straight_out(self, door: Door, open_room: bool = False) -> Door:
        """A door at a mapped (or generated) entrance may face another street than the
        building's nearest one: the room in front of it is measured straight out of
        the door, to the first carriageway within ``WIDE_REACH_M`` (docs/spikes/26).
        ``open_room`` (a door on a front that is not the nearest street's, a car park
        side): with no carriageway that near, no street limits the room."""
        ux, uy = _unit(door.heading_deg)
        s = 0.5
        while s <= WIDE_REACH_M:
            x, y = door.x + ux * s, door.y + uy * s
            near = self.streets.nearest(x, y, 30.0)
            if near is not None:
                edge, _, _, dist = near
                if dist <= edge.width_m / 2.0:
                    return Door(
                        door.x,
                        door.y,
                        door.heading_deg,
                        edge.id,
                        edge.name,
                        edge.highway,
                        round(s + edge.width_m / 2.0, 1),
                    )
            s += 0.5
        if open_room:
            return Door(door.x, door.y, door.heading_deg, "", None, door.highway, WIDE_REACH_M)
        return door

    def _off_posts(self, x: float, y: float) -> bool:
        """True when the point keeps ``POST_CLEAR_M`` from every covered walk's post."""
        if not len(self.posts):
            return True
        gap = np.hypot(self.posts[:, 0] - x, self.posts[:, 1] - y)
        return bool(gap.min() >= POST_CLEAR_M)

    def clear(self, x: float, y: float) -> bool:
        """True when the point is outside every footprint, by the clearance ``step_out``
        keeps. ``step_out`` falls back to the door point itself when no step is clear,
        and that point can be inside a building: where the wall the door was put on
        faces a notch or a yard of the building's own outline, or a neighbor built
        against it."""
        return building_at(x, y, self.buildings, self.grid, _CLEAR_M) is None and self._off_posts(
            x, y
        )

    def step_out(self, found: FoundDoor, out_m: float) -> tuple[float, float, float]:
        """(x, y, distance) of the point ``out_m`` from the outline (from the spot for a
        free-standing place) along the door heading, held ``KERB_M`` short of the
        carriageway and outside every footprint; the distance actually used comes
        back as the third value."""
        door = found.door
        ux, uy = _unit(door.heading_deg)
        edge = self.streets.by_id.get(door.edge_id)
        half = edge.width_m / 2.0 if edge is not None else 0.0
        # The door point is already poi_doors.DOOR_OUT_M outside the outline (a
        # free-standing place: the spot itself).
        base = DOOR_OUT_M if found.building is not None else 0.0
        room = door.distance_m - half - KERB_M - base
        wanted = max(min(out_m - base, room), 0.0)
        steps = sorted({round(wanted * f, 2) for f in (1.0, 0.75, 0.5, 0.25, 0.0)}, reverse=True)
        for d in steps:
            x, y = door.x + ux * d, door.y + uy * d
            if self.clear(x, y):
                return x, y, d + base
        return door.x, door.y, base

    def off_carriageway(self, x: float, y: float) -> bool:
        """True when the point stands at least ``KERB_M`` off the nearest carriageway."""
        near = self.streets.nearest(x, y, 30.0)
        return near is None or near[3] >= near[0].width_m / 2.0 + KERB_M

    def clear_of(
        self, found: FoundDoor, x: float, y: float, solids: clearance.SolidIndex
    ) -> tuple[float, float, str | None]:
        """(x, y, how): the point moved clear of the drawn ``solids`` (module docstring),
        how it moved (``out``, ``near``) or None when it was clear; the point unchanged
        and ``blocked`` when no clear point is within reach."""
        kind = clearance.RESTART
        margin = clearance.margin_for(kind)
        kinds = clearance.SOLIDS_FOR[kind]
        if solids.clear(x, y, margin, kinds):
            return x, y, None
        door = found.door
        ux, uy = _unit(door.heading_deg)
        # Further out along the door heading: past the foot of the door's own stair.
        d0 = (x - door.x) * ux + (y - door.y) * uy
        d = d0 + 0.25
        while d <= d0 + SOLID_REACH_M:
            px, py = round(door.x + ux * d, 1), round(door.y + uy * d, 1)
            if not self.off_carriageway(px, py):
                break
            if solids.clear(px, py, margin, kinds):
                return px, py, "out"
            d += 0.25
        spot = clearance.clear_spot(
            solids, x, y, kind, reach_m=SOLID_REACH_M, toward=(ux, uy), ok=self.off_carriageway
        )
        if spot is None:
            return x, y, "blocked"
        return spot[0], spot[1], "near"


def plan_restarts(
    picks: Sequence[Pick],
    buildings: Sequence[Building],
    roads: RoadGraph | None,
    ground: Ground,
    start: tuple[float, float, float],
    *,
    limit: int = MAX_RESTART_POINTS,
    solids: clearance.SolidIndex | None = None,
    finder: DoorFinder | None = None,
) -> RestartPlan:
    """Hospital and police restart points for the picks of those two services (other
    picks are ignored), on the build's own footprints and roads. Each kind falls back
    to the player start (heading 0) when none of its picks gives a point; ``start`` is
    a point on the ground. With ``solids`` every point stands clear of the drawn solid
    things (module docstring). ``finder``: the build's door finder (its decided fronts
    and drawn door bays) instead of a plain one on the footprints and roads."""
    if not 1 <= limit <= 10:
        raise ValueError("the game holds 1 to 10 restart points of each kind")
    if finder is None:
        finder = DoorFinder(buildings, roads)
    notes: list[str] = []
    out: dict[str, tuple[RestartSite, ...]] = {}
    for kind in (HOSPITAL_SERVICE, POLICE_SERVICE):
        mine = [p for p in picks if p.service == kind]
        if len(mine) > limit:
            keep = sorted(mine, key=lambda p: (-(p.score or 0.0), p.id))[:limit]
            kept = {p.id for p in keep}
            notes.append(f"{kind}: {len(mine) - limit} picks over the limit of {limit} left out")
            mine = [p for p in mine if p.id in kept]
        if mine and all(p.match == "substitute" for p in mine):
            rules = sorted({p.candidate.rule for p in mine if p.candidate is not None})
            notes.append(
                f"{kind}: none in the map data, the restart points stand at stand-ins "
                f"matched by tag ({'; '.join(rules)})"
            )
        sites: list[RestartSite] = []
        for p in mine:
            found, note = finder.find(p)
            if note is not None:
                notes.append(f"{kind} pick {note}")
            if found is None:
                continue
            x, y, _ = finder.step_out(found, STEP_OUT_M)
            if solids is not None:
                x, y, moved = finder.clear_of(found, x, y, solids)
                if moved is not None:
                    notes.append(_moved_note(kind, p.id, moved))
            sites.append(
                RestartSite(
                    kind,
                    p.id,
                    round(x, 2),
                    round(y, 2),
                    round(float(ground(x, y)), 2),
                    found.door.heading_deg,
                    found.building,
                    found.how,
                    found.door.street,
                )
            )
        if not sites:
            sx, sy, sz = (float(v) for v in start)
            found = finder.central(sx, sy)
            if found is not None:
                x, y, _ = finder.step_out(found, STEP_OUT_M)
                if solids is not None:
                    x, y, moved = finder.clear_of(found, x, y, solids)
                    if moved is not None:
                        notes.append(_moved_note(kind, "central", moved))
                sites.append(
                    RestartSite(
                        kind,
                        "central",
                        round(x, 2),
                        round(y, 2),
                        round(float(ground(x, y)), 2),
                        found.door.heading_deg,
                        found.building,
                        "central",
                        found.door.street,
                    )
                )
                notes.append(
                    f"{kind}: no usable pick in the map data, the restart point was placed "
                    f"by rule at a central building ({found.building})"
                )
            else:
                sites.append(RestartSite(kind, "start", sx, sy, sz, 0.0, None, "start"))
                notes.append(f"{kind}: no usable pick, the player start is the restart point")
        out[kind] = tuple(sites)
    return RestartPlan(out[HOSPITAL_SERVICE], out[POLICE_SERVICE], tuple(notes))


def _moved_note(kind: str, pick_id: str, how: str) -> str:
    if how == "blocked":
        return (
            f"{kind} pick {pick_id}: no clear ground within {SOLID_REACH_M:.0f} m of its "
            "door, the point stays by a drawn solid"
        )
    where = "further out from its door" if how == "out" else "to the nearest clear ground"
    return f"{kind} pick {pick_id}: the point was by a drawn solid (a stair, a wall), moved {where}"
