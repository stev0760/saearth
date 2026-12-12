"""The game writer's plan for the pickup layer: what our main.scm creates and what the
placement file holds for a map's pickups, collectibles, stunt jumps and hidden vehicles.

Input: the pickup selection (``saearth.generate.pickup_selection``: the default layout
with the user's choices, moves and added spots) and the built world (``BuildWorld``:
the build's own graded ground, road and walk surfaces, water levels and footprints with
their roofs). Output: ``PickupWorld``, which the writers turn into SA files:

- ``script``: weapons, armour, bribes, health, adrenaline, parachutes (type 15 pickups:
  they come back a while after being collected), snapshots, horseshoes, oysters and the
  unique stunt jumps, made by our main.scm at a new game as the stock INITIAL mission
  makes them (``saearth.scm.pickups``);
- ``insts()``: spray tags and stunt jump ramps for a placement file (the game registers
  any placed tag model as a tag);
- ``car_generators()``: hidden vehicles, within the car generator budget left by the
  parked vehicles;
- ``places``: one teleport place per kind, for the plugin's F7 / F6 keys;
- ``findings()``: picks that could not be written and the game limits a selection
  exceeds, for the "needs a look" list. Nothing is dropped silently.

Heights come from the built world, never from the elevation data the scan used: a pick
stands ``LIFT_M`` above the built surface at its point (the road or walk where there is
one, else the graded ground; the ground under a bridge for under-deck picks, the deck
for deck picks, the roof of the built footprint holding a roof pick, the bed of built
water for oysters), plus the kind's float (snapshots). A pick whose surface the build
does not have (no footprint under a roof pick, no water under an oyster, no deck) is
dropped with a finding.

Spray tags go on the nearest wall of a built footprint, facing out, ``tag_height`` above
the ground at the wall; a pick with no built wall within ``WALL_REACH_M`` is dropped.
Only footprints with walls down to the ground count (``has_ground_walls``): a roof on
posts (a canopy, carport or shelter) or a part raised off the ground has open sides, and
a tag on its outline floats in the air (docs/spikes/47, report 96).

Stunt jumps are re-flown on the built ground: the scan found take-offs on the elevation
data, which is a surface model, so a "crest" there may be a roof line. A crest take-off
is kept only when the built ground crests too. Every jump gets the stock ramp of the
items file, placed on the take-off line just off the carriageway (traffic keeps its
road), and is flown from the ramp's lip at ``JUMP_SPEEDS``; the start box sits in the
air just past the lip (the game arms a jump only for a car in the box, at 20 m/s or
more, touching nothing: gta-reversed ``CStuntJumpManager::Update``), the landing box
covers the landings of the slow and the fast flight, the camera stands to the side.
A jump whose flight meets a building, lands in water, in a building or off the map, or
whose ramp has no room, is dropped with a finding.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from saearth.generate import analysis
from saearth.generate.boatwater import BOAT_MIN_DEPTH_M, floats
from saearth.generate.buildings import roof_only
from saearth.generate.pickup_items import PickupItems, weighted_choice
from saearth.generate.pickup_rules import KindDef
from saearth.generate.pickup_selection import (
    CAR_GENERATOR_SLOTS,
    PICKUP_LAYER,
    TAG_SLOTS,
    PickupPick,
    PickupSelection,
)
from saearth.generate.pickup_sites import _Buildings, _Segments
from saearth.generate.poi_doors import heading_of
from saearth.generate.vehicles import DEFAULT_SIZES
from saearth.model.buildings import Building
from saearth.model.roadgraph import RoadGraph
from saearth.scm.pickups import (
    MAX_PICKUPS,
    MAX_STUNT_JUMPS,
    Collectible,
    PickupScript,
    ScriptPickup,
    StuntJump,
)

__all__ = [
    "COLLECTIBLE_KINDS",
    "LIFT_M",
    "BuildWorld",
    "Dropped",
    "JumpPlacement",
    "PickupWorld",
    "Placed",
    "TagPlacement",
    "VehiclePlacement",
    "plan_pickup_world",
]

HeightFn = Callable[[float, float], float]

COLLECTIBLE_KINDS = {"snapshot": "snapshot", "horseshoe": "horseshoe", "oyster": "oyster"}
"""Kind id -> the collectible the script creates."""
TAG_KIND = "spray_tag"
JUMP_KIND = "stunt_jump"

LIFT_M = 0.6
"""A pickup's centre above the surface it lies on (seen in game: a horseshoe this high
on a runway rests just above it, docs/spikes/25)."""
OYSTER_BED_M = 0.5
OYSTER_MIN_DEPTH_M = 1.0
"""Built water at least this deep at an oyster, else it is dropped."""
DECK_MIN_M = 2.0
"""A built surface at least this far above the ground is a deck (a bridge)."""
WALL_REACH_M = 6.0
TAG_HALF_WIDTH_M = 1.1
TAG_OUT_M = 0.02
"""The tag model's origin this far out from the wall (its plane is 1 to 3 cm in front
of the origin)."""
TAG_FRONT_M = 1.5
"""Open ground needed in front of a tag (the player sprays it from there)."""
RAISED_BASE_M = 0.5
"""A footprint whose mapped ``min_height`` is above this has no wall at the ground."""

JUMP_SPEEDS = (20.0, 32.0)
"""Take-off speeds flown (m/s): the game arms a jump from 20 m/s."""
JUMP_RAMP_SEARCH_M = 25.0
JUMP_RAMP_ROAD_CLEAR_M = 0.5
JUMP_RAMP_GROUND_RISE_M = 0.5
JUMP_RAMP_GROUND_DROP_M = 1.0
JUMP_START_AHEAD_M = 3.0
JUMP_START_HALF = (3.5, 3.5, 2.5)
JUMP_START_ABOVE_M = 1.5
JUMP_LANDING_PAD_M = 8.0
JUMP_LANDING_HALF_WIDTH_M = 7.0
JUMP_MIN_LENGTH_M = 25.0
JUMP_MAX_RANGE_M = 180.0
JUMP_MAX_LANDING_GRADE = 0.35
JUMP_CAMERA_SIDE_M = 25.0
JUMP_CAMERA_ABOVE_M = 6.0
JUMP_REWARD = 500
"""The stock reward per jump (all 70 stock jumps pay 500)."""
CREST_RUN_M = 25.0
CREST_GRADE = 0.03
CREST_CHANGE = 0.08
GRAVITY = 9.81

VEHICLE_LIFT_M = 0.5
"""As the parked vehicles (``saearth.generate.parking.GROUND_LIFT_M``)."""
VEHICLE_SPACE_M = {"vehicle_land": 4.0, "vehicle_air": 8.0}
VEHICLE_MAX_UNEVEN_M = 1.0
BOAT_SEARCH_M = 60.0
"""Own choice: a hidden boat (or hovercraft) is put on the nearest built water that
floats it (``boatwater.floats``: ``BOAT_MIN_DEPTH_M`` under the whole hull, with
turning room) within this of its shore site. The carve's bank slopes put such water
about 25 m off the bank of a lake or river."""
BOAT_HULL = DEFAULT_SIZES["marina"]
"""The hull tested for every hidden boat: the generous size of a marina boat (the
items file gives no sizes, and the largest stock boats are about this long)."""
PLACE_STAND_M = 10.0


@dataclass(frozen=True)
class BuildWorld:
    """The built map as the pickup writer needs it (game z throughout)."""

    ground: HeightFn
    """The graded terrain."""
    surface: HeightFn
    """The top of a built road, walk or deck at the point; NaN where there is none."""
    water: HeightFn
    """The built water level at the point; NaN where dry."""
    buildings: Sequence[Building]
    """The footprints the build extrudes."""
    roof_z: Mapping[str, float]
    """Top of each built footprint, by building id."""
    roads: RoadGraph | None
    """The build's carriageways (already widened to the game's lanes)."""
    extent: tuple[float, float]
    edge_m: float = 60.0

    def standing(self, x: float, y: float) -> float:
        """What a pickup on the ground lies on: a road or walk at the point, else the
        ground; a surface far above the ground is a deck, not this point's ground."""
        g = float(self.ground(x, y))
        s = float(self.surface(x, y))
        if math.isfinite(s) and s - g < DECK_MIN_M:
            return max(g, s)
        return g


@dataclass(frozen=True)
class Placed:
    pick_id: str
    kind: str
    item: str
    x: float
    y: float
    z: float
    surface: str


@dataclass(frozen=True)
class TagPlacement:
    pick_id: str
    model: str
    model_id: int
    x: float
    y: float
    z: float
    rotation_deg: float
    """The model's turn about +Z (counter-clockwise from its own axes)."""
    facing_deg: float
    """Game heading the tag faces (0 north, counter-clockwise)."""
    ground_z: float


@dataclass(frozen=True)
class JumpPlacement:
    pick_id: str
    jump: StuntJump
    ramp_model: str
    ramp_id: int
    ramp_xyz: tuple[float, float, float]
    heading_deg: float
    run_up_start: tuple[float, float]
    length_m: tuple[float, float]
    trigger: str
    crosses: tuple[str, ...]


@dataclass(frozen=True)
class VehiclePlacement:
    pick_id: str
    kind: str
    item: str
    model_id: int
    x: float
    y: float
    z: float
    heading_deg: float


@dataclass(frozen=True)
class Dropped:
    pick_id: str
    kind: str
    label: str
    x: float
    y: float
    reason: str
    origin: str


@dataclass(frozen=True)
class PickupWorld:
    script: PickupScript
    placed: tuple[Placed, ...]
    tags: tuple[TagPlacement, ...]
    jumps: tuple[JumpPlacement, ...]
    vehicles: tuple[VehiclePlacement, ...]
    dropped: tuple[Dropped, ...]
    limits: tuple[str, ...]
    places: tuple[str, ...]
    counts: Mapping[str, tuple[int, int]] = field(default_factory=dict)
    """Per kind: (selected, written)."""
    examples: Mapping[str, Placed | TagPlacement | JumpPlacement | VehiclePlacement] = field(
        default_factory=dict
    )
    """Per kind: the written pick its teleport place leads to (the easiest, then the
    nearest to the map centre)."""

    def insts(self) -> list[tuple[int, str, float, float, float, float]]:
        """(model id, model name, x, y, z, rotation about +Z in degrees) of the placed
        objects: tags in pick order, then the stunt jump ramps."""
        out = [(t.model_id, t.model, t.x, t.y, t.z, t.rotation_deg) for t in self.tags]
        out += [(j.ramp_id, j.ramp_model, *j.ramp_xyz, j.heading_deg) for j in self.jumps]
        return out

    def car_generators(self) -> list[VehiclePlacement]:
        return list(self.vehicles)

    def summary(self) -> dict[str, Any]:
        return {
            "kinds": {k: {"selected": s, "written": w} for k, (s, w) in self.counts.items()},
            "pickups": self.script.pickup_count,
            "pickup_slots": MAX_PICKUPS,
            "tags": len(self.tags),
            "tag_slots": TAG_SLOTS,
            "stunt_jumps": len(self.jumps),
            "jump_slots": MAX_STUNT_JUMPS,
            "vehicles": len(self.vehicles),
            "dropped": len(self.dropped),
            "limits": list(self.limits),
        }

    def findings(self) -> list[analysis.Finding]:
        out: list[analysis.Finding] = []
        for d in self.dropped:
            fixes: tuple[analysis.Fix, ...] = ()
            if d.origin != "added":
                fixes = (
                    analysis.Fix(
                        "Rule out this spot (the layout takes the next best one)",
                        (
                            analysis.EditSpec(
                                "add" if d.origin == "default" else "set",
                                PICKUP_LAYER,
                                d.pick_id,
                                {"state": "rejected"},
                            ),
                        ),
                    ),
                )
            out.append(
                analysis.make(
                    "pickup_not_written",
                    "low",
                    (d.x, d.y),
                    (d.pick_id,),
                    f"{d.label} {d.pick_id} was not written into the game: {d.reason}.",
                    fixes,
                    {"kind": d.kind, "reason": d.reason},
                )
            )
        for note in self.limits:
            out.append(
                analysis.make(
                    "pickup_limit",
                    "medium",
                    None,
                    (f"limit:{note.split(':', 1)[0]}",),
                    note,
                    (),
                    {},
                )
            )
        return out


# --------------------------------------------------------------------------------------


class _World:
    """Indexes over the built world."""

    def __init__(self, w: BuildWorld) -> None:
        self.w = w
        self.blds = _Buildings(sorted(w.buildings, key=lambda b: b.id))
        self.roads = _Segments()
        if w.roads is not None:
            for e in sorted(w.roads.edges, key=lambda e: e.id):
                if e.for_vehicles and not e.tunnel and len(e.points) >= 2:
                    self.roads.add(e.id, np.asarray(e.points, dtype=np.float64), e.width_m / 2.0)
        self.roads.freeze()

    def in_map(self, x: float, y: float) -> bool:
        lo, hi = self.w.extent
        m = self.w.edge_m
        return lo + m <= x <= hi - m and lo + m <= y <= hi - m

    def building(self, x: float, y: float) -> Building | None:
        i = self.blds.holding(x, y)
        return None if i is None else self.blds.items[i]

    def road_clear(self, x: float, y: float) -> float:
        return self.roads.clearance(x, y, 20.0)[0]

    def wet(self, x: float, y: float) -> bool:
        lv = float(self.w.water(x, y))
        return math.isfinite(lv) and lv > float(self.w.ground(x, y)) + 0.05

    def depth(self, x: Any, y: Any) -> Any:
        """Built water depth at points (arrays): the level less the ground, ``-inf``
        where the build draws no water (``boatwater.DepthFn``)."""
        out = np.full(len(x), -np.inf)
        for i, (px, py) in enumerate(zip(x, y, strict=True)):
            lv = float(self.w.water(float(px), float(py)))
            if math.isfinite(lv):
                out[i] = lv - float(self.w.ground(float(px), float(py)))
        return out

    def wall(self, x: float, y: float) -> tuple[float, float, float, float, float] | None:
        """(x, y, outward nx, ny, room along the edge) of the nearest built wall within
        ``WALL_REACH_M``, the point slid along the edge to keep a tag's half width."""
        cell = 50.0
        gx, gy = math.floor(x / cell), math.floor(y / cell)
        best: tuple[float, tuple[float, float, float, float, float]] | None = None
        seen: set[int] = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i in self.blds.grid.get((gx + dx, gy + dy), []):
                    if i in seen:
                        continue
                    seen.add(i)
                    b = self.blds.items[i]
                    if not has_ground_walls(b):
                        continue
                    ring = np.asarray(b.outer, dtype=np.float64)
                    n = len(ring)
                    for k in range(n):
                        a, c = ring[k], ring[(k + 1) % n]
                        d = c - a
                        length = float(np.hypot(*d))
                        if length < 2.0 * TAG_HALF_WIDTH_M:
                            continue
                        u = d / length
                        t = float(np.clip((np.array([x, y]) - a) @ u, 0.0, length))
                        t = min(max(t, TAG_HALF_WIDTH_M), length - TAG_HALF_WIDTH_M)
                        p = a + u * t
                        dist = float(np.hypot(p[0] - x, p[1] - y))
                        if dist > WALL_REACH_M:
                            continue
                        # Outer rings are counter-clockwise: outward is to the right.
                        nx, ny = float(u[1]), float(-u[0])
                        key = (dist, (float(p[0]), float(p[1]), nx, ny, length))
                        if best is None or key[0] < best[0]:
                            best = key
        return None if best is None else best[1]


def has_ground_walls(b: Building) -> bool:
    """Whether the built footprint has walls standing on the ground all round: not a
    roof on posts (``roof`` ``slab``, the canopy class: ``building=roof``, carports,
    shelters, fuel station roofs) and not raised off the ground by ``min_height``."""
    if roof_only(b):
        return False
    return not (b.tag_min_height_m is not None and b.tag_min_height_m > RAISED_BASE_M)


def _dir(heading_deg: float) -> tuple[float, float]:
    r = math.radians(heading_deg)
    return -math.sin(r), math.cos(r)


def _label(kinds: Mapping[str, KindDef], kid: str) -> str:
    k = kinds.get(kid)
    return k.label if k is not None else kid


def _surface_z(pick: PickupPick, kind: KindDef, ww: _World) -> tuple[float | None, str]:
    """(z of the pickup's centre, surface used) or (None, why not)."""
    w = ww.w
    c = pick.candidate
    surface = c.site.surface if c is not None and pick.origin != "moved" else "ground"
    x, y = pick.x, pick.y
    if not ww.in_map(x, y):
        return None, "outside the map's solid core"
    g = float(w.ground(x, y))
    if surface == "roof":
        b = ww.building(x, y)
        if b is None or b.id not in w.roof_z:
            return None, "no built building under this roof spot"
        return float(w.roof_z[b.id]) + LIFT_M + kind.float_m, surface
    if surface == "underwater":
        lv = float(w.water(x, y))
        if not math.isfinite(lv) or lv - g < OYSTER_MIN_DEPTH_M:
            return None, "no built water at least 1 m deep here"
        return min(g + OYSTER_BED_M, lv - 0.5), surface
    if surface == "deck":
        s = float(w.surface(x, y))
        if not math.isfinite(s) or s - g < DECK_MIN_M:
            return None, "no built bridge deck here"
        return s + LIFT_M + kind.float_m, surface
    if ww.building(x, y) is not None:
        return None, "inside a built building"
    if ww.wet(x, y):
        return None, "in built water"
    if surface == "under_deck":
        return g + LIFT_M + kind.float_m, surface
    return w.standing(x, y) + LIFT_M + kind.float_m, "ground" if surface == "wall" else surface


def _tag(
    pick: PickupPick, items: PickupItems, ww: _World, seed: int
) -> tuple[TagPlacement | None, str]:
    if not items.tags:
        return None, "no tag model in the items file"
    if not ww.in_map(pick.x, pick.y):
        return None, "outside the map's solid core"
    found = ww.wall(pick.x, pick.y)
    if found is None:
        return None, f"no built wall within {WALL_REACH_M:g} m"
    px, py, nx, ny, _ = found
    fx, fy = px + nx * TAG_FRONT_M, py + ny * TAG_FRONT_M
    if ww.building(fx, fy) is not None:
        return None, "the wall's front is inside another building"
    if ww.wet(fx, fy):
        return None, "the wall's front is in water"
    if ww.road_clear(fx, fy) < 0.0:
        return None, "the wall's front is on a carriageway"
    ground = ww.w.standing(px + nx * 0.5, py + ny * 0.5)
    model = items.tags[weighted_choice(items.tags, f"{seed}|{pick.id}|tag")]
    facing = heading_of(nx, ny)
    # The model faces its own axis at tag_face_deg from +X; turn it so that axis points
    # along (nx, ny): angle of (nx, ny) from +X minus the axis' own angle.
    rotation = (math.degrees(math.atan2(ny, nx)) - items.tag_face_deg) % 360.0
    return (
        TagPlacement(
            pick.id,
            model.name,
            model.model_id,
            round(px + nx * TAG_OUT_M, 3),
            round(py + ny * TAG_OUT_M, 3),
            round(ground + items.tag_height_m, 3),
            round(rotation, 2),
            facing,
            round(ground, 3),
        ),
        "",
    )


def _ride_z(ww: _World, x: float, y: float) -> float:
    return ww.w.standing(x, y)


def _jump(pick: PickupPick, items: PickupItems, ww: _World) -> tuple[JumpPlacement | None, str]:
    ramp = items.ramp
    if ramp is None:
        return None, "no ramp model in the items file"
    j = pick.candidate.site.jump if pick.candidate is not None else None
    heading = pick.heading_deg
    if heading is None and j is not None:
        heading = float(j["heading_deg"])
    if heading is None:
        return None, "no take-off heading (give the spot a heading)"
    hx, hy = _dir(heading)
    x0, y0 = pick.x, pick.y
    trigger = str(j.get("trigger", "")) if j is not None else "hand"
    if j is not None and pick.origin == "moved":
        trigger = "hand"
    if trigger == "crest":
        zb = _ride_z(ww, x0 - hx * CREST_RUN_M, y0 - hy * CREST_RUN_M)
        z0 = _ride_z(ww, x0, y0)
        zf = _ride_z(ww, x0 + hx * CREST_RUN_M, y0 + hy * CREST_RUN_M)
        up, down = (z0 - zb) / CREST_RUN_M, (zf - z0) / CREST_RUN_M
        if not (up >= CREST_GRADE and down <= -CREST_GRADE and up - down >= CREST_CHANGE):
            return None, (
                "the crest is only in the elevation data (roofs or trees), not on the built road"
            )
    # The ramp: on the take-off line, just off the carriageway.
    base = None
    step = 0.0
    while step <= JUMP_RAMP_SEARCH_M:
        bx, by = x0 + hx * step, y0 + hy * step
        if _ramp_fits(ww, bx, by, hx, hy, ramp.length_m, ramp.width_m):
            base = (bx, by)
            break
        step += 1.0
    if base is None:
        return None, "no room for the ramp off the carriageway on the take-off line"
    for k in range(int(step)):
        px, py = x0 + hx * k, y0 + hy * k
        if ww.building(px, py) is not None or ww.wet(px, py):
            return None, "a building or water between the road and the ramp"
    bx, by = base
    bz = float(ww.w.ground(bx, by))
    lip_x, lip_y = bx + hx * ramp.length_m, by + hy * ramp.length_m
    lip_z = bz + ramp.lip_m
    theta = math.atan2(ramp.lip_m, ramp.length_m)
    flights = []
    crosses: set[str] = set()
    for v in JUMP_SPEEDS:
        got = _fly(ww, lip_x, lip_y, lip_z, hx, hy, v, theta, crosses)
        if isinstance(got, str):
            return None, got
        flights.append(got)
    (near_s, _), (far_s, _) = flights
    if near_s < JUMP_MIN_LENGTH_M:
        return None, f"flies only {near_s:.0f} m at {JUMP_SPEEDS[0]:g} m/s"
    s0 = max(near_s - JUMP_LANDING_PAD_M, 3.0)
    s1 = far_s + JUMP_LANDING_PAD_M
    corners = []
    for s in (s0, s1):
        for side in (-1.0, 1.0):
            corners.append(
                (
                    lip_x + hx * s - hy * side * JUMP_LANDING_HALF_WIDTH_M,
                    lip_y + hy * s + hx * side * JUMP_LANDING_HALF_WIDTH_M,
                )
            )
    ss = np.linspace(s0, s1, 12)
    zs = [_ride_z(ww, lip_x + hx * s, lip_y + hy * s) for s in ss]
    lo_z, hi_z = min(zs) - 2.0, max(zs) + 5.0
    xs = [c[0] for c in corners]
    ys = [c[1] for c in corners]
    landing = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (lo_z + hi_z) / 2)
    landing_half = ((max(xs) - min(xs)) / 2, (max(ys) - min(ys)) / 2, (hi_z - lo_z) / 2)
    start = (
        lip_x + hx * JUMP_START_AHEAD_M,
        lip_y + hy * JUMP_START_AHEAD_M,
        lip_z + JUMP_START_ABOVE_M,
    )
    # Camera: to the side of the slow flight's middle, on the side without a building.
    mid = near_s / 2.0
    mx, my = lip_x + hx * mid, lip_y + hy * mid
    cam = None
    for side in (1.0, -1.0):
        cx, cy = mx - hy * side * JUMP_CAMERA_SIDE_M, my + hx * side * JUMP_CAMERA_SIDE_M
        b = ww.building(cx, cy)
        top = ww.w.roof_z.get(b.id, 0.0) if b is not None else _ride_z(ww, cx, cy)
        cam_z = max(top, lip_z) + JUMP_CAMERA_ABOVE_M
        if b is None:
            cam = (cx, cy, cam_z)
            break
        if cam is None:
            cam = (cx, cy, cam_z)
    assert cam is not None
    run = j.get("run_up_start") if j is not None else None
    run_up = (
        (float(run[0]), float(run[1]))
        if run is not None and pick.origin != "moved"
        else (x0 - hx * 60.0, y0 - hy * 60.0)
    )

    def r3(v: tuple[float, float, float]) -> tuple[float, float, float]:
        return (round(v[0], 2), round(v[1], 2), round(v[2], 2))

    return (
        JumpPlacement(
            pick.id,
            StuntJump(
                r3(start),
                JUMP_START_HALF,
                r3(landing),
                r3(landing_half),
                r3(cam),
                JUMP_REWARD,
            ),
            ramp.name,
            ramp.model_id,
            r3((bx, by, bz)),
            round(heading % 360.0, 2),
            (round(run_up[0], 2), round(run_up[1], 2)),
            (round(near_s, 1), round(far_s, 1)),
            trigger,
            tuple(sorted(crosses)),
        ),
        "",
    )


def _ramp_fits(
    ww: _World, bx: float, by: float, hx: float, hy: float, length: float, width: float
) -> bool:
    bz = float(ww.w.ground(bx, by))
    for along in (0.0, length / 2.0, length):
        for across in (-width / 2.0, 0.0, width / 2.0):
            px = bx + hx * along - hy * across
            py = by + hy * along + hx * across
            if not ww.in_map(px, py):
                return False
            if ww.road_clear(px, py) < JUMP_RAMP_ROAD_CLEAR_M:
                return False
            if ww.building(px, py) is not None or ww.wet(px, py):
                return False
            dz = float(ww.w.ground(px, py)) - bz
            if dz > JUMP_RAMP_GROUND_RISE_M or dz < -JUMP_RAMP_GROUND_DROP_M:
                return False
    return True


def _fly(
    ww: _World,
    x0: float,
    y0: float,
    z0: float,
    hx: float,
    hy: float,
    v: float,
    theta: float,
    crosses: set[str],
) -> tuple[float, list[tuple[float, float, float]]] | str:
    vx, vz = v * math.cos(theta), v * math.sin(theta)
    s = 1.0
    pts: list[tuple[float, float, float]] = []
    while s <= JUMP_MAX_RANGE_M:
        t = s / vx
        z = z0 + vz * t - 0.5 * GRAVITY * t * t
        x, y = x0 + hx * s, y0 + hy * s
        if not ww.in_map(x, y):
            return "the flight leaves the map's solid core"
        b = ww.building(x, y)
        if b is not None:
            if z < ww.w.roof_z.get(b.id, z) + 1.0:
                return "a built building in the flight path"
            crosses.add("building")
        g = _ride_z(ww, x, y)
        if ww.wet(x, y):
            crosses.add("water")
        if ww.road_clear(x, y) < 0.0 and s > 6.0:
            crosses.add("road")
        pts.append((x, y, z))
        if z <= g and s >= 3.0:
            if ww.wet(x, y):
                return "lands in water"
            if b is not None:
                return "lands on a building"
            g0 = _ride_z(ww, x - hx * 3.0, y - hy * 3.0)
            g1 = _ride_z(ww, x + hx * 3.0, y + hy * 3.0)
            if abs(g1 - g0) / 6.0 > JUMP_MAX_LANDING_GRADE:
                return "lands on ground too steep"
            return s, pts
        s += 1.0
    return "does not come down within the range flown"


def _vehicle(
    pick: PickupPick, kind: str, items: PickupItems, ww: _World, seed: int
) -> tuple[VehiclePlacement | None, str]:
    options = items.vehicles.get(kind, ())
    if not options:
        return None, "no vehicle model for this kind in the items file"
    item = options[weighted_choice(options, f"{seed}|{pick.id}|vehicle")]
    heading = pick.heading_deg if pick.heading_deg is not None else 0.0
    x, y = pick.x, pick.y
    if not ww.in_map(x, y):
        return None, "outside the map's solid core"
    if kind == "vehicle_boat":
        # Boats and the hovercraft alike: on built water that floats the whole hull,
        # the nearest such point to the site (rings of 5 m, eight bearings each).
        best = None
        for r in np.arange(0.0, BOAT_SEARCH_M + 0.1, 5.0):
            for a in range(0, 360, 45):
                px, py = x + r * math.cos(math.radians(a)), y + r * math.sin(math.radians(a))
                if not ww.in_map(px, py) or ww.road_clear(px, py) < 3.0:
                    continue
                h = heading_of(px - x, py - y) if r > 0 else heading
                # Game headings run from north; the hull test takes them from +X.
                if floats(
                    ww.depth,
                    np.array([px]),
                    np.array([py]),
                    np.array([h + 90.0]),
                    np.array([BOAT_HULL.half_length]),
                    np.array([BOAT_HULL.half_width]),
                )[0]:
                    best = (px, py, float(ww.w.water(px, py)), h)
                    break
            if best is not None:
                break
        if best is None:
            return None, (
                f"no built water at least {BOAT_MIN_DEPTH_M:g} m deep under the whole "
                f"hull with turning room within {BOAT_SEARCH_M:g} m"
            )
        px, py, lv, h = best
        return VehiclePlacement(
            pick.id, kind, item.name, item.model_id, round(px, 2), round(py, 2), round(lv, 2), h
        ), ""
    space = VEHICLE_SPACE_M.get(kind, 4.0)
    zs = []
    for dx in (-space, 0.0, space):
        for dy in (-space, 0.0, space):
            px, py = x + dx, y + dy
            if ww.building(px, py) is not None:
                return None, f"a built building within {space:g} m"
            if ww.wet(px, py):
                return None, f"water within {space:g} m"
            zs.append(float(ww.w.ground(px, py)))
    if max(zs) - min(zs) > VEHICLE_MAX_UNEVEN_M:
        return None, f"the ground within {space:g} m is too uneven for a {item.name}"
    if (
        ww.road_clear(x, y) < 1.0
        and pick.candidate is not None
        and pick.candidate.site.type != "parking"
    ):
        return None, "on a carriageway"
    z = float(ww.w.ground(x, y)) + VEHICLE_LIFT_M
    return VehiclePlacement(
        pick.id,
        kind,
        item.name,
        item.model_id,
        round(x, 2),
        round(y, 2),
        round(z, 2),
        round(heading % 360.0, 1),
    ), ""


def _place_line(name: str, x: float, y: float, z: float | str, heading: float | None) -> str:
    zt = z if isinstance(z, str) else f"{z:.1f}"
    line = f"{name} {x:.1f} {y:.1f} {zt}"
    if heading is not None:
        line += f" {heading % 360.0:.0f}"
    return line


def _stand_near(ww: _World, x: float, y: float, dist: float) -> tuple[float, float, float] | None:
    """A free spot on open ground about ``dist`` from (x, y) (farther out when nothing
    near is free), and the heading facing (x, y). Free: in the map, outside buildings,
    water and carriageways, and not under a deck (the teleport would land on the deck)."""
    for r in (dist, dist * 2.0, dist * 3.0, dist * 5.0):
        for a in range(0, 360, 45):
            px = x + r * math.cos(math.radians(a + 225))
            py = y + r * math.sin(math.radians(a + 225))
            if not ww.in_map(px, py) or ww.building(px, py) is not None or ww.wet(px, py):
                continue
            if ww.road_clear(px, py) <= 0.5:
                continue
            s = float(ww.w.surface(px, py))
            if math.isfinite(s) and s - float(ww.w.ground(px, py)) >= DECK_MIN_M:
                continue
            return px, py, heading_of(x - px, y - py)
    return None


def plan_pickup_world(
    selection: PickupSelection,
    items: PickupItems,
    world: BuildWorld,
    *,
    enabled: Iterable[str] | None = None,
    seed: int = 0,
    car_generator_budget: int = CAR_GENERATOR_SLOTS,
    tag_slots: int = TAG_SLOTS,
    pickup_slots: int = MAX_PICKUPS,
) -> PickupWorld:
    """Everything the writers need for the selection on this built world (module
    docstring). ``enabled``: the kind ids to write (None: all). ``car_generator_budget``:
    car generators left for hidden vehicles (500 minus the parked vehicles)."""
    ww = _World(world)
    on = None if enabled is None else set(enabled)
    kinds = {k.kind.id: k.kind for k in selection.kinds}
    pickups: list[tuple[Placed, ScriptPickup]] = []
    collectibles: list[tuple[Placed, Collectible]] = []
    tags: list[TagPlacement] = []
    jumps: list[JumpPlacement] = []
    vehicles: list[VehiclePlacement] = []
    dropped: list[Dropped] = []
    limits: list[str] = []
    counts: dict[str, tuple[int, int]] = {}
    examples: dict[str, tuple[PickupPick, Any]] = {}

    def drop(p: PickupPick, why: str) -> None:
        dropped.append(Dropped(p.id, p.kind, _label(kinds, p.kind), p.x, p.y, why, p.origin))

    def rank(p: PickupPick, what: Any) -> tuple[float, float, float, str]:
        # Easiest first, a pick on open ground before one on a roof or in the water,
        # then the nearest to the map centre.
        odd = 1.0 if isinstance(what, Placed) and what.surface in ("roof", "deck") else 0.0
        return (
            odd,
            float(p.difficulty if p.difficulty is not None else 9),
            math.hypot(p.x, p.y),
            p.id,
        )

    def example(p: PickupPick, what: Any) -> None:
        cur = examples.get(p.kind)
        if cur is None or rank(p, what) < rank(*cur):
            examples[p.kind] = (p, what)

    for ks in selection.kinds:
        k = ks.kind
        if on is not None and k.id not in on:
            continue
        written = 0
        for p in ks.picks:
            if k.id == TAG_KIND:
                tag, why = _tag(p, items, ww, seed)
                if tag is None:
                    drop(p, why)
                    continue
                if len(tags) >= tag_slots:
                    drop(p, f"over the game's {tag_slots} tags")
                    continue
                tags.append(tag)
                example(p, tag)
            elif k.family == "stunt_jump":
                jp, why = _jump(p, items, ww)
                if jp is None:
                    drop(p, why)
                    continue
                if len(jumps) >= MAX_STUNT_JUMPS:
                    drop(p, f"over the game's {MAX_STUNT_JUMPS} stunt jumps")
                    continue
                jumps.append(jp)
                example(p, jp)
            elif k.family == "vehicle":
                vp, why = _vehicle(p, k.id, items, ww, seed)
                if vp is None:
                    drop(p, why)
                    continue
                if len(vehicles) >= car_generator_budget:
                    drop(p, f"no car generator left (budget {car_generator_budget})")
                    continue
                vehicles.append(vp)
                example(p, vp)
            elif k.id in COLLECTIBLE_KINDS or k.family == "pickup":
                z, surface = _surface_z(p, k, ww)
                if z is None:
                    drop(p, surface)
                    continue
                if len(pickups) + len(collectibles) >= pickup_slots:
                    drop(p, f"over the game's {pickup_slots} pickups")
                    continue
                if k.id in COLLECTIBLE_KINDS:
                    pl = Placed(p.id, k.id, COLLECTIBLE_KINDS[k.id], p.x, p.y, round(z, 2), surface)
                    collectibles.append(
                        (
                            pl,
                            Collectible(
                                COLLECTIBLE_KINDS[k.id], round(p.x, 2), round(p.y, 2), round(z, 2)
                            ),
                        )
                    )
                else:
                    options = items.for_kind(k.id, k.variant)
                    if not options:
                        drop(p, "no game model for this kind in the items file")
                        continue
                    item = (
                        options[weighted_choice(options, f"{seed}|{p.id}")]
                        if len(options) > 1
                        else options[0]
                    )
                    pl = Placed(p.id, k.id, item.name, p.x, p.y, round(z, 2), surface)
                    pickups.append(
                        (
                            pl,
                            ScriptPickup(
                                item.model_id, round(p.x, 2), round(p.y, 2), round(z, 2), item.ammo
                            ),
                        )
                    )
                example(p, pl)
            else:
                drop(p, f"kind family {k.family!r} has no game writer")
                continue
            written += 1
        counts[k.id] = (len(ks.picks), written)

    selected_pickups = sum(
        s
        for kid, (s, _) in counts.items()
        if kinds[kid].family in ("pickup", "collectible") and kid != TAG_KIND
    )
    if selected_pickups > pickup_slots:
        limits.append(
            f"pickups: {selected_pickups} pickups and collectibles selected; the game holds "
            f"{pickup_slots} (the rest were not written)"
        )
    if counts.get(TAG_KIND, (0, 0))[0] > tag_slots:
        limits.append(
            f"tags: {counts[TAG_KIND][0]} spray tags selected; the game registers {tag_slots}"
        )
    jump_sel = sum(s for kid, (s, _) in counts.items() if kinds[kid].family == "stunt_jump")
    if jump_sel > MAX_STUNT_JUMPS:
        limits.append(f"jumps: {jump_sel} stunt jumps selected; the game holds {MAX_STUNT_JUMPS}")
    veh_sel = sum(s for kid, (s, _) in counts.items() if kinds[kid].family == "vehicle")
    if veh_sel > car_generator_budget:
        limits.append(
            f"car generators: {veh_sel} hidden vehicles selected; {car_generator_budget} car "
            f"generators are left after the parked vehicles (the game holds "
            f"{CAR_GENERATOR_SLOTS})"
        )

    places: list[str] = []
    for kid in (k.kind.id for k in selection.kinds):
        if kid not in examples:
            continue
        p, what = examples[kid]
        name = f"pickup_{kid}"
        if isinstance(what, TagPlacement):
            places.append(
                _place_line(
                    name,
                    what.x + math.cos(math.radians(what.facing_deg + 90)) * 3.0,
                    what.y + math.sin(math.radians(what.facing_deg + 90)) * 3.0,
                    "ground",
                    what.facing_deg + 180.0,
                )
            )
        elif isinstance(what, JumpPlacement):
            places.append(_place_line(name, *what.run_up_start, "ground", what.heading_deg))
        elif isinstance(what, VehiclePlacement):
            spot = _stand_near(ww, what.x, what.y, 8.0)
            if spot is not None:
                places.append(_place_line(name, spot[0], spot[1], "ground", spot[2]))
        elif isinstance(what, Placed):
            if what.surface == "underwater":
                lv = float(world.water(what.x, what.y))
                places.append(_place_line(name, what.x, what.y, lv + 0.2, None))
            elif kid == "snapshot":
                # On the ground, facing it: snapshots show only through the camera.
                far = PLACE_STAND_M if what.surface not in ("roof", "deck") else 18.0
                spot = _stand_near(ww, what.x, what.y, far)
                if spot is not None:
                    places.append(_place_line(name, spot[0], spot[1], "ground", spot[2]))
            elif what.surface in ("roof", "deck"):
                places.append(_place_line(name, what.x, what.y, what.z + 0.5, None))
            else:
                spot = _stand_near(ww, what.x, what.y, 3.0)
                sx, sy, sh = spot if spot is not None else (what.x, what.y, 0.0)
                places.append(_place_line(name, sx, sy, "ground", sh))

    script = PickupScript(
        tuple(s for _, s in pickups),
        tuple(c for _, c in collectibles),
        tuple(j.jump for j in jumps),
    )
    return PickupWorld(
        script,
        tuple(pl for pl, _ in pickups) + tuple(pl for pl, _ in collectibles),
        tuple(tags),
        tuple(jumps),
        tuple(vehicles),
        tuple(dropped),
        tuple(limits),
        tuple(places),
        counts,
        {kid: what for kid, (_, what) in examples.items()},
    )
