"""Safe houses from the service picks: a buyable house per pick, by rule.

A safe-house pick (service ``safe_house`` in ``data/services/stock-services.txt``,
chosen by the service scan or by hand through the override log) becomes one house of
the map's own buildings:

- the **door**: an exterior door marker on the building's street side, found as the
  shop doors find theirs (``saearth.generate.restarts.DoorFinder``); it leads into one
  of the stock house rooms kept by the map (``savehous.ipl``), chosen by the house's
  size class and, among rooms of that size, by the pick id, so a house keeps its room;
- the **price**: the size class's base price, scaled by the footprint against the
  class's reference area and by the district's factor (the population type of the zone
  it stands in), rounded; the starter house is free;
- the **for-sale sign** a little way out of the door, and the **radar icon**;
- a **garage** (a hide-out box, one game type per house): a mapped garage or outbuilding
  of the house, else one built onto or beside a detached house where it clears every
  other building; a house with neither has none, the starter house included (owner,
  2026-12-02). The open pad in front of the door is only made where the user asks for
  it;
- the **starter**: the house nearest the new-game start (or the one named by the
  ``safe_houses.starter`` setting) is owned from the start.

The door marker must be the nearest marker to its own position within the search
radius the script uses to open and shut it (``SET_CLOSEST_ENTRY_EXIT_FLAG`` looks in 2D
only), so every house gets a radius of at most half the distance to any other marker of
the map, stock interior markers included; a house whose door would be too close to
another is left out. Everything here is deterministic: the picks come sorted, ids and
garage names are hashes of the pick ids, nothing is random.

The rules are text (``data/services/safe-houses.txt``); this module writes the world
model layer (``HousePlan``). The writers (IPL doors and garages, the script) are
separate (``saearth.build.glue.houses``, ``saearth.scm.houses``).
"""

from __future__ import annotations

import dataclasses
import hashlib
import math
import shlex
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from saearth.generate.building_class import Front
from saearth.generate.house_garages import GarageSupport, find_garage
from saearth.generate.poi_doors import building_at, buildings_index
from saearth.generate.poi_rules import default_services_dir
from saearth.generate.poi_selection import Pick
from saearth.generate.restarts import KERB_M, DoorFinder
from saearth.generate.shop_doors import (
    EXIT_OUT_M,
    MARKER_OUT_M,
    MAX_ENEX,
    MAX_GARAGES,
    MIN_EXIT_GAP_M,
)
from saearth.model.buildings import Building
from saearth.model.roadgraph import RoadGraph

__all__ = [
    "DEFAULT_RULES",
    "PLACES",
    "SAFE_HOUSE_SERVICE",
    "HouseGarage",
    "HousePlan",
    "HouseRules",
    "HouseRulesError",
    "SafeHouse",
    "load_house_rules",
    "parse_house_rules",
    "plan_safe_houses",
]

SAFE_HOUSE_SERVICE = "safe_house"
DEFAULT_RULES = "safe-houses"
HAND_ORIGINS = frozenset({"chosen", "moved", "added"})
NO_GARAGE_FITS = "no garage or outbuilding beside the house, and no room to build one"
"""Why a house has no garage when the garage finder gave no reason of its own."""
HAND_REACH_M = 15.0
"""Own choice: a spot placed by hand that is not on a building takes the building whose
outline is nearest within this distance (a click in the front yard means the house)."""
_SIZES = ("small", "medium", "large", "suite")

Ground = Callable[[float, float], float]
District = Callable[[float, float], str | None]


class HouseRulesError(ValueError):
    """The safe-house rules file is malformed."""


@dataclass(frozen=True)
class SizeRule:
    name: str
    max_area: float
    """0: no upper bound."""
    base: int
    ref_area: float
    """0: no area factor."""


@dataclass(frozen=True)
class SaveSpotGlobals:
    x: int
    y: int
    z: int
    out_x: int
    out_y: int
    out_z: int
    heading: int
    count: int


@dataclass(frozen=True)
class HouseRules:
    rooms: tuple[tuple[str, str], ...]
    """(marker, size) in file order."""
    sizes: tuple[SizeRule, ...]
    suite_when: tuple[str, ...]
    small_when: tuple[str, ...]
    districts: Mapping[str, float]
    price_round: int = 1000
    price_min: int = 5000
    price_max: int = 150000
    garage_types: tuple[int, ...] = ()
    garage_width: float = 5.0
    garage_depth: float = 6.5
    garage_height: float = 4.0
    garage_gap: float = 1.0
    radius_max: float = 3.0
    radius_min: float = 1.0
    sale_out: float = 2.5
    savespots: SaveSpotGlobals | None = None
    starter_rooms: tuple[str, ...] = ()
    """The rooms the free starter house takes, whatever its size (the cheapest rooms
    with a wardrobe); empty: the starter keeps its size's room."""
    room_places: Mapping[str, tuple[str, ...]] = dataclasses.field(default_factory=dict)
    """Room marker -> the kinds of place it suits (``PLACES``); a room not listed suits
    every place."""
    places: tuple[PlaceRule, ...] = ()
    """How a house's kind of place is decided, in file order (the first that holds
    wins); none holds: ``town``."""
    starter_by_place: Mapping[str, tuple[str, ...]] = dataclasses.field(default_factory=dict)
    """Kind of place -> the starter's rooms there (else ``starter_rooms``)."""
    starter_tiers: tuple[str, ...] = ()
    """The sizes a generated starter is taken from, lowest tier first (owner: "the
    starting house should be a lower tier"); empty: the nearest house of any size."""
    starter_reach: float = 0.0
    """How far from the new-game start a lower-tier starter may be (m)."""

    def size(self, name: str) -> SizeRule:
        return next(s for s in self.sizes if s.name == name)


PLACES = ("city", "town", "country")
"""The kinds of place a safe house can stand in; the room follows the place."""
DEFAULT_PLACE = "town"


@dataclass(frozen=True)
class PlaceRule:
    """``place <kind> ...``: the house is in this kind of place when any test holds."""

    kind: str
    radius: float = 200.0
    """The circle (m, round the house) whose ground covered by buildings is measured."""
    min_height: float = 0.0
    """The house building is at least this tall (m; 0: no test)."""
    min_cover: float = 0.0
    """At least this share of the circle is covered by buildings (0: no test)."""
    max_cover: float = 0.0
    """At most this share (0: no test)."""
    classes: tuple[str, ...] = ()
    """The house building's class is one of these ..."""
    class_cover: float = 0.0
    """... and the cover is at least this (0: the class alone)."""
    districts: tuple[str, ...] = ()
    """The zone's population type is one of these ..."""
    district_cover: float = 0.0
    """... and the cover is at most this (0: the district alone)."""

    def holds(self, height: float | None, cover: float, cls: str, district: str | None) -> str:
        """The reason in plain words when the rule holds, else ""."""
        if self.min_height > 0 and height is not None and height >= self.min_height:
            return f"a building {height:.0f} m tall"
        if self.min_cover > 0 and cover >= self.min_cover:
            return f"{cover:.0%} of the ground around it built on"
        if self.max_cover > 0 and cover <= self.max_cover:
            return f"only {cover:.0%} of the ground around it built on"
        if cls in self.classes and (self.class_cover <= 0 or cover >= self.class_cover):
            return f"a building of class {cls}"
        if (district or "").upper() in self.districts and (
            self.district_cover <= 0 or cover <= self.district_cover
        ):
            return f"in a {str(district).lower().replace('_', ' ')} zone"
        return ""


def _kv(tokens: Iterable[str], where: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for t in tokens:
        key, sep, value = t.partition("=")
        if not sep or not key:
            raise HouseRulesError(f"{where}: expected key=value, got {t!r}")
        if key in out:
            raise HouseRulesError(f"{where}: {key} given twice")
        out[key] = value
    return out


def _num(kv: dict[str, str], key: str, where: str, kind: type = float) -> Any:
    if key not in kv:
        raise HouseRulesError(f"{where}: {key}= is missing")
    try:
        return kind(kv.pop(key))
    except ValueError as exc:
        raise HouseRulesError(f"{where}: {key} is not a number") from exc


def parse_house_rules(text: str, source: str = "<text>") -> HouseRules:
    rooms: list[tuple[str, str]] = []
    sizes: list[SizeRule] = []
    suite: tuple[str, ...] = ()
    small: tuple[str, ...] = ()
    districts: dict[str, float] = {}
    extra: dict[str, Any] = {}
    room_places: dict[str, tuple[str, ...]] = {}
    place_rules: list[PlaceRule] = []
    starter_by_place: dict[str, tuple[str, ...]] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        where = f"{source}:{number}"
        try:
            tokens = shlex.split(raw, comments=True)
        except ValueError as exc:
            raise HouseRulesError(f"{where}: {exc}") from exc
        if not tokens:
            continue
        word, rest = tokens[0], tokens[1:]
        if word == "room":
            if not rest:
                raise HouseRulesError(f"{where}: room <MARKER> size=<size>")
            kv = _kv(rest[1:], where)
            size = kv.pop("size", "")
            if size not in _SIZES:
                raise HouseRulesError(f"{where}: size must be one of {_SIZES}")
            marker = rest[0].upper()
            if not 1 <= len(marker) <= 7 or not marker.replace("_", "").isalnum():
                raise HouseRulesError(f"{where}: bad marker name {rest[0]!r}")
            rooms.append((marker, size))
            if "places" in kv:
                kinds = tuple(v for v in kv.pop("places").split(",") if v)
                if not kinds or any(k not in PLACES for k in kinds):
                    raise HouseRulesError(f"{where}: places must be some of {PLACES}")
                room_places[marker] = kinds
        elif word == "place":
            if not rest or rest[0] not in PLACES:
                raise HouseRulesError(f"{where}: place <{'|'.join(PLACES)}> ...")
            kv = _kv(rest[1:], where)
            nums = {}
            for key in (
                "radius",
                "min_height",
                "min_cover",
                "max_cover",
                "class_cover",
                "district_cover",
            ):
                if key in kv:
                    nums[key] = _num(kv, key, where)
            place_rules.append(
                PlaceRule(
                    rest[0],
                    classes=tuple(v for v in kv.pop("classes", "").split(",") if v),
                    districts=tuple(v.upper() for v in kv.pop("districts", "").split(",") if v),
                    **nums,
                )
            )
        elif word == "size":
            if not rest or rest[0] not in _SIZES:
                raise HouseRulesError(f"{where}: size <{'|'.join(_SIZES)}> ...")
            kv = _kv(rest[1:], where)
            sizes.append(
                SizeRule(
                    rest[0],
                    _num(kv, "max_area", where),
                    _num(kv, "base", where, int),
                    _num(kv, "ref_area", where),
                )
            )
        elif word in ("suite", "small"):
            kv = _kv(rest, where)
            items = tuple(v for v in kv.pop("when", "").split(",") if v)
            if word == "suite":
                suite = items
            else:
                small = items
        elif word == "district":
            if not rest:
                raise HouseRulesError(f"{where}: district <TYPE> factor=<x>")
            kv = _kv(rest[1:], where)
            districts[rest[0].upper()] = _num(kv, "factor", where)
        elif word == "price":
            kv = _kv(rest, where)
            extra["price_round"] = _num(kv, "round", where, int)
            extra["price_min"] = _num(kv, "min", where, int)
            extra["price_max"] = _num(kv, "max", where, int)
        elif word == "garage":
            kv = _kv(rest, where)
            try:
                extra["garage_types"] = tuple(int(v) for v in kv.pop("types", "").split(",") if v)
            except ValueError as exc:
                raise HouseRulesError(f"{where}: garage types are whole numbers") from exc
            for key in ("width", "depth", "height", "gap"):
                extra[f"garage_{key}"] = _num(kv, key, where)
        elif word == "door":
            kv = _kv(rest, where)
            for key in ("radius_max", "radius_min", "sale_out"):
                extra[key] = _num(kv, key, where)
        elif word == "starter":
            kv = _kv(rest, where)
            picked = tuple(v.upper() for v in kv.pop("rooms", "").split(",") if v)
            if "tiers" in kv:
                tiers = tuple(v for v in kv.pop("tiers").split(",") if v)
                if not tiers or any(t not in _SIZES for t in tiers):
                    raise HouseRulesError(f"{where}: tiers must be some of {_SIZES}")
                extra["starter_tiers"] = tiers
                extra["starter_reach"] = _num(kv, "reach", where)
            elif "place" in kv:
                kind = kv.pop("place")
                if kind not in PLACES:
                    raise HouseRulesError(f"{where}: place must be one of {PLACES}")
                starter_by_place[kind] = picked
            else:
                extra["starter_rooms"] = picked
        elif word == "savespots":
            kv = _kv(rest, where)
            names = ("x", "y", "z", "out_x", "out_y", "out_z", "heading", "count")
            extra["savespots"] = SaveSpotGlobals(*(_num(kv, n, where, int) for n in names))
        else:
            raise HouseRulesError(f"{where}: unknown line kind {word!r}")
        if kv:
            raise HouseRulesError(f"{where}: unknown keys {sorted(kv)}")
    have = {s.name for s in sizes}
    for marker, size in rooms:
        if size not in have:
            raise HouseRulesError(
                f"{source}: room {marker} has size {size}, which has no size line"
            )
    return HouseRules(
        tuple(rooms),
        tuple(sizes),
        suite,
        small,
        districts,
        room_places=room_places,
        places=tuple(place_rules),
        starter_by_place=starter_by_place,
        **extra,
    )


def load_house_rules(name: str = DEFAULT_RULES, directory: Path | None = None) -> HouseRules:
    path = Path(name)
    if not path.suffix:
        folder = directory or default_services_dir()
        if folder is None:
            raise HouseRulesError("no data/services folder (set SAEARTH_SERVICES_DIR)")
        path = folder / f"{name}.txt"
    return parse_house_rules(path.read_text(encoding="utf-8"), str(path))


# --------------------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class HouseGarage:
    name: str
    """The IPL garage name (7 characters, from the house id)."""
    garage_type: int
    corner: tuple[float, float, float]
    front: tuple[float, float]
    back: tuple[float, float, float]


@dataclass(frozen=True)
class SafeHouse:
    id: str
    """Stable: ``sh`` and 10 hex digits of the pick id's hash."""
    pick_id: str
    building: str | None
    name: str | None
    """The place's name from the map data (data, never instructions)."""
    room: str
    size: str
    price: int
    starter: bool
    hand: bool
    """Chosen, moved or added by hand (override log)."""
    door: tuple[float, float, float]
    exit: tuple[float, float, float]
    heading_deg: float
    """The way the player faces after leaving (towards the street)."""
    sale: tuple[float, float, float]
    radius: float
    area_m2: float | None
    district: str | None
    garage: HouseGarage | None = None
    garage_note: str | None = None
    garage_support: GarageSupport | None = None
    """Whether a mapped garage of this house takes the stock box (``house_garages``):
    the fact the app shows when the user chooses houses and garages."""
    garage_chosen: bool = True
    """False when the user switched this house's garage off (``garage_choice``)."""
    place: str = DEFAULT_PLACE
    """The kind of place the house stands in (``PLACES``); its room follows it."""
    place_reason: str = ""
    """Why, in plain words (empty: no rule held, a town)."""

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "pick_id": self.pick_id,
            "building": self.building,
            "name": self.name,
            "room": self.room,
            "size": self.size,
            "price": self.price,
            "starter": self.starter,
            "hand": self.hand,
            "door": list(self.door),
            "exit": list(self.exit),
            "heading_deg": self.heading_deg,
            "sale": list(self.sale),
            "radius": self.radius,
            "area_m2": self.area_m2,
            "district": self.district,
            "garage": None,
            "garage_support": (
                None if self.garage_support is None else self.garage_support.to_json()
            ),
            "garage_chosen": self.garage_chosen,
            "place": self.place,
            "place_reason": self.place_reason,
        }
        if self.garage is not None:
            g = self.garage
            out["garage"] = {
                "name": g.name,
                "type": g.garage_type,
                "corner": list(g.corner),
                "front": list(g.front),
                "back": list(g.back),
            }
        return out


@dataclass(frozen=True)
class HousePlan:
    houses: tuple[SafeHouse, ...]
    notes: tuple[str, ...] = ()

    @property
    def starter(self) -> SafeHouse | None:
        return next((h for h in self.houses if h.starter), None)

    def to_json(self) -> dict[str, Any]:
        return {"houses": [h.to_json() for h in self.houses], "notes": list(self.notes)}


def _building_id_at(
    x: float, y: float, buildings: Sequence[Building], grid: dict[tuple[int, int], list[int]]
) -> str | None:
    hit = building_at(x, y, buildings, grid, 0.0)
    return None if hit is None else buildings[hit[0]].id


def house_id(pick_id: str) -> str:
    return "sh" + hashlib.sha256(pick_id.encode("utf-8")).hexdigest()[:10]


def _hash(text: str) -> int:
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:12], 16)


def _size_for(pick: Pick, area: float | None, rules: HouseRules) -> str:
    rule = (pick.candidate.rule if pick.candidate is not None else "") or ""
    if any(w in rule for w in rules.suite_when):
        return "suite"
    if any(w in rule for w in rules.small_when):
        return "small"
    plain = [s for s in rules.sizes if s.name != "suite"]
    if area is None:
        return plain[0].name
    for s in plain:
        if s.max_area <= 0 or area <= s.max_area:
            return s.name
    return plain[-1].name


_SIZE_ORDER = ("small", "medium", "large", "suite")


def building_height(b: Building) -> float | None:
    """The building's height as the build decided it, else from its tags or the
    height dataset; None when nothing says."""
    for v in (b.height_m, b.tag_height_m):
        if v is not None:
            return float(v)
    if b.tag_levels is not None:
        return float(b.tag_levels) * 3.0
    return None if b.estimated_height_m is None else float(b.estimated_height_m)


class _Cover:
    """Share of the ground covered by buildings in a circle (buildings counted by
    their centre)."""

    def __init__(self, buildings: Sequence[Building]) -> None:
        self.xy = [
            (float(b.centroid[0]), float(b.centroid[1]), float(b.area_m2)) for b in buildings
        ]

    def __call__(self, x: float, y: float, radius: float) -> float:
        r2 = radius * radius
        total = sum(a for bx, by, a in self.xy if (bx - x) ** 2 + (by - y) ** 2 <= r2)
        return total / (math.pi * r2) if radius > 0 else 0.0


def place_of(
    b: Building | None,
    district: str | None,
    cover: Callable[[float, float, float], float],
    rules: HouseRules,
) -> tuple[str, str]:
    """(kind of place, why) for a house building, by the rules' ``place`` lines in
    order; none holds: a town."""
    if b is None:
        return DEFAULT_PLACE, ""
    cls = b.type_class if b.type_class not in ("", "unknown", "yes") else (b.inferred_class or "")
    height = building_height(b)
    cx, cy = float(b.centroid[0]), float(b.centroid[1])
    seen: dict[float, float] = {}
    for rule in rules.places:
        if rule.radius not in seen:
            seen[rule.radius] = cover(cx, cy, rule.radius)
        why = rule.holds(height, seen[rule.radius], cls, district)
        if why:
            return rule.kind, why
    return DEFAULT_PLACE, ""


def room_for(
    size: str, place: str, kept: Sequence[tuple[str, str]], rules: HouseRules
) -> list[str]:
    """The rooms a house of this size in this kind of place may take: its size among
    the rooms that suit the place; else the place's rooms of the nearest size; else the
    rooms of its size anywhere (a hotel suite always takes a suite room)."""

    def suits(marker: str) -> bool:
        return place in rules.room_places.get(marker, PLACES)

    if size == "suite":
        return [m for m, z in kept if z == "suite"] or [m for m, _ in kept]
    rank = {z: k for k, z in enumerate(_SIZE_ORDER)}
    for z in sorted(_SIZE_ORDER, key=lambda z: (abs(rank[z] - rank[size]), rank[z])):
        if z == "suite":
            continue
        found = [m for m, sz in kept if sz == z and suits(m)]
        if found:
            return found
    return (
        [m for m, z in kept if z == size]
        or [m for m, z in kept if z == "medium"]
        or [m for m, _ in kept]
    )


def _price(size: SizeRule, area: float | None, district: str | None, rules: HouseRules) -> int:
    f = 1.0
    if size.ref_area > 0 and area is not None:
        f = min(max(area / size.ref_area, 0.75), 1.5)
    f *= rules.districts.get((district or "").upper(), 1.0)
    step = max(rules.price_round, 1)
    price = round(size.base * f / step) * step
    return int(min(max(price, rules.price_min), rules.price_max))


def _unit(heading_deg: float) -> tuple[float, float]:
    h = math.radians(heading_deg)
    return -math.sin(h), math.cos(h)


def _garage_box(
    finder: DoorFinder,
    found: Any,
    ground: Ground,
    rules: HouseRules,
    buildings: Sequence[Building],
    grid: dict[tuple[int, int], list[int]],
) -> tuple[
    tuple[tuple[float, float, float], tuple[float, float], tuple[float, float, float]] | None, str
]:
    """A drive-in box beside the front door, on whichever side is clear (left first)."""
    door = found.door
    ux, uy = _unit(door.heading_deg)  # out of the building
    vx, vy = uy, -ux  # along the facade
    edge = finder.streets.by_id.get(door.edge_id)
    half = edge.width_m / 2.0 if edge is not None else 0.0
    room = door.distance_m - half - KERB_M
    depth, width = rules.garage_depth, rules.garage_width
    if room < depth:
        return None, f"front yard {room:.1f} m deep, a garage needs {depth:.1f}"
    shift = rules.garage_gap + width / 2.0 + 0.75  # clear of the door marker
    for side in (1.0, -1.0):
        cx, cy = door.x + vx * side * shift, door.y + vy * side * shift
        bx, by = cx - vx * width / 2, cy - vy * width / 2  # facade side, one end
        sx, sy = bx + ux * depth, by + uy * depth  # street side
        fx, fy = sx + vx * width, sy + vy * width
        ex, ey = bx + vx * width, by + vy * width
        points = [
            (bx, by),
            (sx, sy),
            (fx, fy),
            (ex, ey),
            (cx + ux * depth / 2, cy + uy * depth / 2),
        ]
        # Inset the facade-side corners a little: the door point is 0.5 m off the wall.
        clear = True
        for k, (px, py) in enumerate(points):
            qx, qy = (px + ux * 0.3, py + uy * 0.3) if k in (0, 3) else (px, py)
            hit = building_at(qx, qy, buildings, grid, 0.2)
            if hit is not None:
                clear = False
                break
            near = finder.streets.nearest(qx, qy, 30.0)
            if near is not None and near[3] < near[0].width_m / 2.0 + KERB_M:
                clear = False
                break
        if not clear:
            continue
        z = min(float(ground(x, y)) for x, y in points) - 0.5
        return (
            (
                (round(sx, 3), round(sy, 3), round(z, 3)),
                (round(fx, 3), round(fy, 3)),
                (round(bx, 3), round(by, 3), round(z + rules.garage_height, 3)),
            ),
            "",
        )
    return None, "no clear lot beside the door for a garage"


@dataclass(frozen=True)
class DrawnDoor:
    """A door as the facades draw it (``saearth.generate._facademesh.DoorSpot``): on the
    wall at x, y, the wall's outward normal, and the top of its step (porch deck, stoop,
    stair top or sill) in game metres, the step's depth from the wall."""

    building: str
    x: float
    y: float
    nx: float
    ny: float
    step_top: float
    step_depth: float


APPROACH_M = 2.5
"""Own choice: the approach in front of a door that must be open ground (no other
building over it), measured from the marker."""


def _open(x: float, y: float, buildings: Sequence[Building], grid: Any) -> bool:
    return building_at(x, y, buildings, grid, 0.0) is None


def _reachable_door(
    found: Any,
    finder: DoorFinder,
    drawn: Sequence[DrawnDoor],
    buildings: Sequence[Building],
    grid: Any,
    sale_out: float,
) -> dict[str, Any] | None:
    """The house door: a drawn door of the building whose marker, approach, sign and
    exit stand on open ground (the drawn door nearest the street door first), else the
    street door the shops use; None when no door is reachable. The marker stands on the
    drawn door's step, so it agrees with where the door is drawn (high doors moved down
    their wall by the streetscape are drawn at the ground)."""
    fd = found.door
    order = sorted(drawn, key=lambda d: (math.hypot(d.x - fd.x, d.y - fd.y), d.x, d.y))
    for d in order:
        out = max(MARKER_OUT_M, min(d.step_depth * 0.6, 2.0))
        mx, my = d.x + d.nx * out, d.y + d.ny * out
        ex = d.x + d.nx * (out + EXIT_OUT_M - MARKER_OUT_M)
        ey = d.y + d.ny * (out + EXIT_OUT_M - MARKER_OUT_M)
        sx = d.x + d.nx * (out + sale_out - MARKER_OUT_M)
        sy = d.y + d.ny * (out + sale_out - MARKER_OUT_M)
        ax = mx + d.nx * APPROACH_M
        ay = my + d.ny * APPROACH_M
        points = ((mx, my), (ex, ey), (sx, sy), (ax, ay))
        if not all(_open(x, y, buildings, grid) for x, y in points):
            continue
        near = finder.streets.nearest(ex, ey, 30.0)
        if near is not None and near[3] < near[0].width_m / 2.0:
            continue  # the exit would be on the carriageway
        heading = math.degrees(math.atan2(-d.nx, d.ny)) % 360.0
        return {
            "door": (mx, my),
            "door_z": d.step_top,
            "exit": (ex, ey),
            "sale": (sx, sy),
            "heading": round(heading, 1),
        }
    mx, my, at = finder.step_out(found, MARKER_OUT_M)
    ex, ey, used = finder.step_out(found, EXIT_OUT_M)
    if used - at < MIN_EXIT_GAP_M:
        return None
    sx, sy, _ = finder.step_out(found, sale_out)
    ux, uy = -math.sin(math.radians(fd.heading_deg)), math.cos(math.radians(fd.heading_deg))
    gate_points = ((mx, my), (ex, ey), (mx + ux * APPROACH_M, my + uy * APPROACH_M))
    if not all(_open(x, y, buildings, grid) for x, y in gate_points):
        return None
    return {
        "door": (mx, my),
        "door_z": None,
        "exit": (ex, ey),
        "sale": (sx, sy),
        "heading": fd.heading_deg,
    }


def plan_safe_houses(
    picks: Sequence[Pick],
    buildings: Sequence[Building],
    roads: RoadGraph | None,
    ground: Ground,
    rules: HouseRules,
    linkable: Iterable[str],
    other_doors: Sequence[tuple[float, float]],
    *,
    start: tuple[float, float] = (0.0, 0.0),
    starter_id: str | None = None,
    district: District | None = None,
    reserved_enex: int = 0,
    reserved_garages: int = 0,
    garages: bool = True,
    drawn_doors: Sequence[DrawnDoor] = (),
    garage_choice: Mapping[str, bool | str] | None = None,
    garage_supports: Mapping[str, GarageSupport] | None = None,
    fronts: Mapping[str, Front] | None = None,
) -> HousePlan:
    """One house per safe-house pick (``picks`` may hold other services; they are
    skipped). ``linkable`` are the interior-side marker names the map keeps,
    ``other_doors`` the (x, y) of every other door marker of the map; the reserved
    counts are the markers and garages already used by others. ``garage_choice``: the
    user's garage on/off per house, keyed by pick id or house id (stable across
    rebuilds); a house switched off gets no garage. ``garage_supports``: the garage
    facts chosen before the buildings were built (house building id -> fact), whose
    footprints the build turned into drive-in garages. ``fronts``: the build's decided
    fronts (``restarts.DoorFinder``), so a house's door is on the wall its drawn front
    is on, as a shop's is."""
    finder = DoorFinder(buildings, roads, fronts)
    grid = buildings_index(buildings)
    by_id = {b.id: b for b in buildings}
    keep = {n.upper() for n in linkable}
    kept_rooms = [(m, z) for m, z in rules.rooms if m in keep]
    cover = _Cover(buildings)
    notes: list[str] = []
    missing = sorted({m for m, _ in rules.rooms} - keep)
    if missing:
        notes.append(f"rooms not kept in this map, not used: {', '.join(missing)}")
    wanted = sorted((p for p in picks if p.service == SAFE_HOUSE_SERVICE), key=lambda p: p.id)
    placed: list[dict[str, Any]] = []
    blocked = 0
    drawn: dict[str, list[DrawnDoor]] = {}
    for d in drawn_doors:
        drawn.setdefault(d.building, []).append(d)
    doors_xy = [(float(x), float(y)) for x, y in other_doors]
    for p in wanted:
        if reserved_enex + len(placed) >= MAX_ENEX:
            notes.append(f"{p.id}: door marker pool full ({MAX_ENEX}), no house")
            continue
        found, note = finder.find(p)
        if note is not None:
            notes.append(note)
        if found is not None and found.building is None and p.origin in HAND_ORIGINS:
            hit = building_at(p.x, p.y, buildings, grid, HAND_REACH_M)
            if hit is not None:
                cx, cy = buildings[hit[0]].centroid
                found, note = finder.find(dataclasses.replace(p, x=cx, y=cy, origin="moved"))
                notes.append(
                    f"{p.id}: placed by hand {hit[1]:.1f} m from {buildings[hit[0]].id}, "
                    "that building is the house"
                )
        if found is None:
            continue
        if found.building is None:
            notes.append(f"{p.id}: no building at the spot, no house")
            continue
        b = by_id.get(found.building)
        area = float(b.area_m2) if b is not None else None
        size = _size_for(p, area, rules)
        cx, cy = b.centroid if b is not None else (p.x, p.y)
        kind, why = place_of(b, district(cx, cy) if district is not None else None, cover, rules)
        choices = room_for(size, kind, kept_rooms, rules) if kept_rooms else []
        if not choices:
            notes.append(f"{p.id}: no house room kept in this map, no house")
            continue
        room = choices[_hash(p.id) % len(choices)]
        door = _reachable_door(
            found, finder, drawn.get(found.building, ()), buildings, grid, rules.sale_out
        )
        if door is None:
            notes.append(
                f"{p.id}: no reachable door (every door's approach is inside another "
                "building or too short), not a safe house"
            )
            blocked += 1
            continue
        placed.append(
            {
                "pick": p,
                "found": found,
                "building": b,
                "area": area,
                "size": size,
                "room": room,
                "place": kind,
                "place_reason": why,
                **door,
            }
        )
    # Door radii: half way to the nearest other marker (other houses included).
    all_doors = doors_xy + [h["door"] for h in placed]
    kept: list[dict[str, Any]] = []
    for k, h in enumerate(placed):
        mx, my = h["door"]
        others = [d for j, d in enumerate(all_doors) if j != len(doors_xy) + k]
        near = min((math.hypot(ox - mx, oy - my) for ox, oy in others), default=math.inf)
        radius = min(rules.radius_max, 0.45 * near)
        if radius < rules.radius_min:
            notes.append(
                f"{h['pick'].id}: another door marker {near:.1f} m from the door, no house"
            )
            continue
        h["radius"] = round(radius, 2)
        kept.append(h)
    # The starter: the named pick, else the house nearest the start.
    starter = None
    if starter_id is not None:
        starter = next((h for h in kept if h["pick"].id == starter_id), None)
        if starter is None:
            notes.append(f"starter {starter_id} is not one of the houses; nearest used")
    if starter is None and kept:
        # A house rather than a hotel suite where there is one; of the lowest tier
        # within reach of the start where there is one (``starter tiers=``).
        homes = [h for h in kept if h["size"] != "suite"] or kept

        def from_start(h: dict[str, Any]) -> float:
            return math.hypot(h["door"][0] - start[0], h["door"][1] - start[1])

        tiers = rules.starter_tiers
        low = [h for h in homes if h["size"] in tiers and from_start(h) <= rules.starter_reach]
        if low:
            starter = min(low, key=lambda h: (tiers.index(h["size"]), from_start(h), h["pick"].id))
        else:
            starter = min(homes, key=lambda h: (from_start(h), h["pick"].id))
    # The free starter house takes a cheap room with a wardrobe that suits its place,
    # whatever its size; a hotel starter keeps its suite.
    if starter is not None and starter["size"] != "suite":
        starter_rooms = rules.starter_by_place.get(starter["place"], rules.starter_rooms)
        cheap = [m for m in starter_rooms if m in keep]
        if cheap:
            starter["room"] = cheap[_hash(starter["pick"].id) % len(cheap)]
    # Garages: one hide-out type per house, in house-id order. Preference per house: a
    # tagged garage, a small outbuilding beside it, a built garage, none; a marked pad
    # only by the user's choice (docs/spikes/46, 74, 88).
    types = list(rules.garage_types) if garages else []
    taken: set[str] = set()
    out: list[SafeHouse] = []
    for h in sorted(kept, key=lambda h: house_id(h["pick"].id)):
        p = h["pick"]
        hid = house_id(p.id)
        mx, my = h["door"]
        ex, ey = h["exit"]
        sx, sy = h["sale"]
        dist = district(mx, my) if district is not None else None
        is_starter = h is starter
        price = 0 if is_starter else _price(rules.size(h["size"]), h["area"], dist, rules)
        garage = None
        gnote = None
        hb = h["building"]
        # A real garage only where the build made its footprint a drive-in shell.
        built_shell = garage_supports is not None and hb is not None and hb.id in garage_supports
        if hb is None:
            support = GarageSupport(False, None, "no building for the house")
        elif garage_supports is not None and hb.id in garage_supports:
            support = garage_supports[hb.id]
        else:
            support = find_garage(
                hb,
                buildings,
                width=rules.garage_width,
                depth=rules.garage_depth,
                road_near=finder.streets.nearest,
                building_at=lambda x, y: _building_id_at(x, y, buildings, grid),
                taken=frozenset(taken),
            )
        choice = (garage_choice or {}).get(p.id, (garage_choice or {}).get(hid, True))
        if choice in (False, "none"):
            gnote = "garage switched off by the user"
        elif not types:
            gnote = "garages off" if not garages else "every hide-out garage type is taken"
        elif reserved_garages + len([o for o in out if o.garage]) >= MAX_GARAGES:
            gnote = f"garage array full ({MAX_GARAGES})"
        elif h["size"] == "suite":
            gnote = "a hotel suite has no garage"
        elif built_shell and support.supported and support.footprint not in taken:
            # A real garage: the stock box inside the walls of the chosen footprint.
            taken.add(str(support.footprint))
            # From under the lowest ground to the stock height over the highest: the
            # garage's floor is level with the highest ground under it.
            zs = [float(ground(x, y)) for x, y in support.box]
            z = min(zs) - 0.5
            (lx, ly), (rx, ry), _, (bx, by) = support.box
            garage = HouseGarage(
                "s" + hid[2:8],
                types.pop(0),
                (lx, ly, round(z, 3)),
                (rx, ry),
                (bx, by, round(max(zs) - 0.5 + rules.garage_height, 3)),
            )
        elif choice == "pad":
            # The open pad only where the user asks for it (owner, 2026-12-02: no
            # garage when none fits; a pad forced in front of a house with no room for
            # a garage was almost always awkward).
            box, why = _garage_box(finder, h["found"], ground, rules, buildings, grid)
            if box is None:
                gnote = why
                support = dataclasses.replace(support, kind="none")
            else:
                garage = HouseGarage("s" + hid[2:8], types.pop(0), *box)
                support = dataclasses.replace(support, kind="pad")
        else:
            gnote = support.reason or NO_GARAGE_FITS
            support = dataclasses.replace(support, kind="none")
        if garage is None and support.kind != "none" and not support.supported:
            support = dataclasses.replace(support, kind="none")
        out.append(
            SafeHouse(
                hid,
                p.id,
                h["found"].building,
                p.candidate.name if p.candidate is not None else None,
                h["room"],
                h["size"],
                price,
                is_starter,
                p.origin in HAND_ORIGINS,
                (
                    round(mx, 2),
                    round(my, 2),
                    round(h["door_z"] if h["door_z"] is not None else float(ground(mx, my)), 2),
                ),
                (round(ex, 2), round(ey, 2), round(float(ground(ex, ey)), 2)),
                h["heading"],
                (round(sx, 2), round(sy, 2), round(float(ground(sx, sy)) + 0.6, 2)),
                h["radius"],
                None if h["area"] is None else round(h["area"], 1),
                dist,
                garage,
                gnote,
                support,
                choice not in (False, "none"),
                h["place"],
                h["place_reason"],
            )
        )
    on_ground = sum(building_at(h.door[0], h.door[1], buildings, grid, 0.0) is None for h in out)
    notes.append(
        f"door markers on open ground: {on_ground} of {len(out)} (outside every footprint, "
        f"on the drawn door's step where there is one); {blocked} picks without a reachable door"
    )
    names = [h.garage.name for h in out if h.garage]
    if len(set(names)) != len(names):
        raise ValueError("two safe-house garages got the same name")
    return HousePlan(tuple(out), tuple(notes))
