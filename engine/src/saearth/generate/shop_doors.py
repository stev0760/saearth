"""Door markers for the service picks that lead into stock interiors, and the table of
what the script starts behind them.

A pick of a door service (Ammu-Nation, Burger Shot, ...) becomes one exterior door
marker (IPL ``enex``) carrying the stock marker name of the service's interior
(``data/services/stock-doors.txt``). The game pairs it by that name with the stock
interior-side marker, which the map keeps in the stock interior placement files; one
interior serves every door with its name, and leaving puts the player back at the door
used (docs/spikes/20-shop-doors.md). The marker stands just outside the footprint on
the building's front (the street side, or the side the build decided: a shopping
centre's car park side, at the pick's own unit door), found as the restart points find
theirs (``saearth.generate.restarts.DoorFinder``); leaving puts the player a few
metres further out, facing away from the door.

Garage services (Pay 'n' Spray) become a garage box (IPL ``grge``) on the forecourt in
front of the door: generated buildings are solid, so the box cannot be inside them.

The table file holds names only; the build resolves them against the user's install
(``saearth.scm.stock`` and the install's own data files) into a
``saearth.scm.shops.ShopTable``.
"""

from __future__ import annotations

import math
import re
import shlex
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from saearth.generate.buildings import roof_only
from saearth.generate.poi_rules import default_services_dir
from saearth.generate.poi_selection import Pick
from saearth.generate.restarts import KERB_M, DoorFinder, FoundDoor
from saearth.model.buildings import Building
from saearth.model.roadgraph import RoadGraph

__all__ = [
    "DEFAULT_DOORS",
    "MAX_ENEX",
    "SPREAD_METHODS",
    "DoorRule",
    "DoorTable",
    "DoorTableError",
    "EntranceSpot",
    "GaragePlan",
    "GarageRule",
    "ShopDoor",
    "ShopRule",
    "StockExpect",
    "entrance_spot",
    "load_door_table",
    "parse_door_table",
    "plan_garages",
    "plan_shop_doors",
    "spread_variants",
]

DEFAULT_DOORS = "stock-doors"
MAX_ENEX = 400
"""The game's door marker pool (gta-reversed ``CEntryExitManager::Init``)."""
MAX_GARAGES = 50
"""The game's garage array (gtamods GRGE)."""
MARKER_OUT_M = 1.0
"""Own choice: marker centre this far outside the outline."""
EXIT_OUT_M = 4.0
"""Own choice: where leaving puts the player, from the outline (stock doors: about 3 m
from the marker)."""
MIN_EXIT_GAP_M = 1.5
"""Own choice: the exit point stands at least this far beyond the marker centre (half
the marker plus room to stand), else the door is left out."""
MARKER_SIZE_M = 1.5
"""Own choice: the marker's square trigger (stock doors: 1 to 5.7 m)."""
GARAGE_DEPTH_M = 7.0
GARAGE_WIDTH_M = 5.0
GARAGE_HEIGHT_M = 4.5
"""Own choice: the drive-in box in front of the door (a stock spray box is about
8.5 x 15 x 6 m)."""
_NAME = re.compile(r"^[A-Z0-9_]{1,15}$")
_SCRIPT = re.compile(r"^([A-Z0-9_]{1,19})(?:\((-?\d+(?:,-?\d+)*)\))?$")

Ground = Callable[[float, float], float]


class DoorTableError(ValueError):
    """The stock door table is malformed."""


@dataclass(frozen=True)
class DoorRule:
    service: str
    variant: str | None
    marker: str
    sprite: int = 0


@dataclass(frozen=True)
class ShopRule:
    markers: tuple[str, ...]
    stream: tuple[str, ...]
    start: tuple[tuple[str, tuple[int, ...]], ...]
    anims: tuple[str, ...] = ()
    models: tuple[str, ...] = ()
    sets: tuple[tuple[int, int], ...] = ()
    area: int | None = None
    """Only when the player arrives in this area (interior number)."""
    load_shop: bool = True
    """Load the shop section named by the door when the game did not (``load=0``: the
    door is not a shop, for example the wardrobe's closet)."""


@dataclass(frozen=True)
class GarageRule:
    service: str
    garage_type: int
    sprite: int = 0
    stock: str | None = None
    """The stock garage (its ``grge`` name) whose building stands in at a pick."""
    models: tuple[str, ...] = ()
    """The stock models of that building, door included."""
    door: str | None = None
    """The door model among them."""


@dataclass(frozen=True)
class StockExpect:
    """What the user's stock main.scm must look like for the table's global offsets and
    script numbers to mean what they say (an unmodified 1.0 script)."""

    streamed: int | None = None
    models: int | None = None
    global_space: int | None = None
    scripts: tuple[tuple[int, str], ...] = ()
    """(number, name) pairs: stock scripts start each other by these numbers."""

    def check(self, streamed: Sequence[str], models: int, global_space: int) -> list[str]:
        """Differences between the expectation and a script header (empty: matches)."""
        out = []
        if self.streamed is not None and len(streamed) != self.streamed:
            out.append(f"{len(streamed)} streamed scripts, expected {self.streamed}")
        if self.models is not None and models != self.models:
            out.append(f"{models} model names, expected {self.models}")
        if self.global_space is not None and global_space != self.global_space:
            out.append(f"{global_space} bytes of globals, expected {self.global_space}")
        for n, name in self.scripts:
            got = streamed[n].upper() if n < len(streamed) else None
            if got != name:
                out.append(f"script {n} is {got}, expected {name}")
        return out


SPREAD_METHODS = ("distance", "district", "rotation", "off")
"""How a service's door variants are spread over one map's picks (``spread_variants``):

- ``distance``: far apart. The pick nearest the map's centre gets the base variant,
  then the pick farthest from every pick already given one gets the next variant, and
  so on; once every variant is given, each other pick takes the variant of the nearest
  pick that set one. Picks close together share a shop, a far part of the map has a
  different one.
- ``district``: one variant per district (the zone plan's districts): districts in
  order of their pick nearest the map's centre, the first gets the base variant, the
  next ones the next variants, round again when there are more districts than
  variants. Without a zone plan it works as ``distance``.
- ``rotation``: the picks in order of their IDs, variants given in turn.
- ``off``: every pick the base variant (the plain door line), as before variants.
"""


@dataclass(frozen=True)
class DoorTable:
    doors: tuple[DoorRule, ...]
    shops: tuple[ShopRule, ...]
    garages: tuple[GarageRule, ...] = ()
    globals: tuple[tuple[int, int], ...] = ()
    expect: StockExpect = StockExpect()
    spread: str = "off"
    """How the door variants of the ``spread_services`` are spread (``SPREAD_METHODS``)."""
    spread_services: tuple[str, ...] = ()

    def door_for(self, service: str, variant: str | None) -> DoorRule | None:
        for d in self.doors:
            if d.service == service and d.variant in (None, variant):
                return d
        return None

    def variants(self, service: str) -> tuple[str, ...]:
        """The service's door variants in table order (the first is the base)."""
        return tuple(
            d.variant for d in self.doors if d.service == service and d.variant is not None
        )

    def garage_for(self, service: str) -> GarageRule | None:
        for g in self.garages:
            if g.service == service:
                return g
        return None


def _kv(tokens: Iterable[str], where: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for t in tokens:
        if "=" not in t:
            raise DoorTableError(f"{where}: expected key=value, got {t!r}")
        k, v = t.split("=", 1)
        if k in out:
            raise DoorTableError(f"{where}: {k} given twice")
        out[k] = v
    return out


def _names(value: str, where: str) -> tuple[str, ...]:
    items = tuple(v for v in value.split(",") if v)
    for v in items:
        if not _NAME.match(v):
            raise DoorTableError(f"{where}: bad name {v!r}")
    return items


def _int(value: str, where: str) -> int:
    try:
        return int(value)
    except ValueError as exc:
        raise DoorTableError(f"{where}: not a whole number: {value!r}") from exc


def parse_door_table(text: str, source: str = "<text>") -> DoorTable:
    doors: list[DoorRule] = []
    shops: list[ShopRule] = []
    garages: list[GarageRule] = []
    globs: list[tuple[int, int]] = []
    expect = StockExpect()
    spread: tuple[str, tuple[str, ...]] | None = None
    for number, raw in enumerate(text.splitlines(), start=1):
        where = f"{source}:{number}"
        try:
            tokens = shlex.split(raw, comments=True)
        except ValueError as exc:
            raise DoorTableError(f"{where}: {exc}") from exc
        if not tokens:
            continue
        word, rest = tokens[0], tokens[1:]
        if word == "door":
            if len(rest) < 2:
                raise DoorTableError(f"{where}: door <service>[/<variant>] <MARKER>")
            service, _, variant = rest[0].partition("/")
            (marker,) = _names(rest[1], where)
            if len(marker) > 7:
                raise DoorTableError(f"{where}: a door marker name has at most 7 characters")
            kv = _kv(rest[2:], where)
            if variant and any(d.service == service and d.variant is None for d in doors):
                # The first matching line wins: after the plain line it could never match.
                raise DoorTableError(
                    f"{where}: door {service}/{variant} after the plain door line of "
                    f"{service}; the plain line must come last"
                )
            if variant and not re.match(r"^[a-z][a-z0-9_]*$", variant):
                raise DoorTableError(f"{where}: bad variant {variant!r}")
            doors.append(
                DoorRule(service, variant or None, marker, _int(kv.pop("sprite", "0"), where))
            )
        elif word == "spread":
            if len(rest) != 2 or rest[0] not in SPREAD_METHODS:
                raise DoorTableError(
                    f"{where}: spread <{'|'.join(SPREAD_METHODS)}> <service>,<service>,..."
                )
            if spread is not None:
                raise DoorTableError(f"{where}: spread given twice")
            spread = (rest[0], tuple(v for v in rest[1].split(",") if v))
            continue
        elif word == "shop":
            if not rest:
                raise DoorTableError(f"{where}: shop <MARKER,...> stream=... start=...")
            markers = _names(rest[0], where)
            kv = _kv(rest[1:], where)
            stream = _names(kv.pop("stream", ""), where)
            start: list[tuple[str, tuple[int, ...]]] = []
            for item in re.findall(r"[A-Z0-9_]+(?:\([-0-9,]+\))?", kv.pop("start", "")):
                m = _SCRIPT.match(item)
                if m is None:
                    raise DoorTableError(f"{where}: bad start item {item!r}")
                args = tuple(int(a) for a in m.group(2).split(",")) if m.group(2) else ()
                if m.group(1) not in stream:
                    raise DoorTableError(f"{where}: {m.group(1)} is started but not streamed")
                start.append((m.group(1), args))
            sets: list[tuple[int, int]] = []
            for item in (v for v in kv.pop("set", "").split(",") if v):
                off, _, val = item.partition(":")
                sets.append((_int(off, where), _int(val, where)))
            area = kv.pop("area", None)
            load = kv.pop("load", "1") != "0"
            shops.append(
                ShopRule(
                    markers,
                    stream,
                    tuple(start),
                    _names(kv.pop("anims", ""), where),
                    _names(kv.pop("models", ""), where),
                    tuple(sets),
                    None if area is None else _int(area, where),
                    load,
                )
            )
        elif word == "garage":
            if len(rest) < 2:
                raise DoorTableError(f"{where}: garage <service> <type>")
            kv = _kv(rest[2:], where)
            stock_name = kv.pop("stock", None)
            models = tuple(v for v in kv.pop("models", "").split(",") if v)
            door = kv.pop("door", None)
            if stock_name is not None and (not models or door not in models):
                raise DoorTableError(f"{where}: stock= needs models= including the door=")
            garages.append(
                GarageRule(
                    rest[0],
                    _int(rest[1], where),
                    _int(kv.pop("sprite", "0"), where),
                    stock_name,
                    models,
                    door,
                )
            )
        elif word == "expect":
            kv = _kv(rest, where)
            pairs = []
            for item in (v for v in kv.pop("scripts", "").split(",") if v):
                n, _, name = item.partition(":")
                (checked,) = _names(name, where)
                pairs.append((_int(n, where), checked))
            expect = StockExpect(
                _int(kv.pop("streamed"), where) if "streamed" in kv else None,
                _int(kv.pop("models"), where) if "models" in kv else None,
                _int(kv.pop("globals"), where) if "globals" in kv else None,
                tuple(pairs),
            )
        elif word == "global":
            if len(rest) < 2:
                raise DoorTableError(f"{where}: global <offset> <int>")
            _kv(rest[2:], where)  # note=...
            globs.append((_int(rest[0], where), _int(rest[1], where)))
            continue
        else:
            raise DoorTableError(f"{where}: unknown line kind {word!r}")
        if word != "door" and word != "garage" and kv:
            raise DoorTableError(f"{where}: unknown keys {sorted(kv)}")
        if word in ("door", "garage") and kv:
            raise DoorTableError(f"{where}: unknown keys {sorted(kv)}")
    seen: set[str] = set()
    for rule in shops:
        for marker in rule.markers:
            if marker in seen:
                raise DoorTableError(f"{source}: marker {marker} is in two shop lines")
            seen.add(marker)
    method, spread_services = spread if spread is not None else ("off", ())
    for service in spread_services:
        if not any(d.service == service and d.variant is not None for d in doors):
            raise DoorTableError(f"{source}: spread names {service}, which has no door variants")
    return DoorTable(
        tuple(doors), tuple(shops), tuple(garages), tuple(globs), expect, method, spread_services
    )


def load_door_table(name: str = DEFAULT_DOORS, directory: Path | None = None) -> DoorTable:
    path = Path(name)
    if not path.suffix:
        folder = directory or default_services_dir()
        if folder is None:
            raise DoorTableError("no data/services folder (set SAEARTH_SERVICES_DIR)")
        path = folder / f"{name}.txt"
    return parse_door_table(path.read_text(encoding="utf-8"), str(path))


@dataclass(frozen=True)
class ShopDoor:
    """One exterior door marker."""

    pick_id: str
    service: str
    marker: str
    x: float
    y: float
    z: float
    exit_x: float
    exit_y: float
    exit_z: float
    heading_deg: float
    """The way the player faces after leaving (towards the street)."""
    building: str | None
    sprite: int = 0


@dataclass(frozen=True)
class GaragePlan:
    pick_id: str
    service: str
    garage_type: int
    corner: tuple[float, float, float]
    """The box's first corner (x1, y1, z1): on the street side, left of the door."""
    front: tuple[float, float]
    """The second corner along the street side (frontX, frontY)."""
    back: tuple[float, float, float]
    """The corner beside the first one on the building side (x2, y2) and the top (z2)."""
    name: str
    sprite: int = 0


@dataclass(frozen=True)
class EntranceSpot:
    """Where a pick's door marker and its exit stand (``entrance_spot``)."""

    found: FoundDoor
    marker: tuple[float, float]
    exit: tuple[float, float]


def entrance_spot(
    finder: DoorFinder, pick: Pick
) -> tuple[EntranceSpot | None, str | None, str | None]:
    """(spot, why, note): the marker and exit of the pick's entrance on the finder's
    footprints and roads, or None and why the pick cannot get one (engine text, the
    reason the build log gives; None when the finder found no door at all, and its note
    says why). ``note`` is the finder's own remark (a building not in
    the build, a door moved off a roof on posts), or None. The one entrance test: the
    shop doors (``plan_shop_doors``) and the business stage, which keeps a game brand
    front off a shop without an entrance and finds the next-ranked candidate in its
    place (``saearth.generate.poi_selection.replace_unenterable``), both call it."""
    found, note = finder.find(pick)
    if found is None:
        # The finder's note says why (no street near enough).
        return None, None, note
    at_building = finder.by_id.get(found.building) if found.building is not None else None
    if at_building is not None and roof_only(finder.buildings[at_building]):
        # A roof on posts has no wall to hold a door (docs/spikes/47).
        return None, "its building is a roof on posts, no door", note
    mx, my, at = finder.step_out(found, MARKER_OUT_M)
    ex, ey, used = finder.step_out(found, EXIT_OUT_M)
    if used - at < MIN_EXIT_GAP_M:
        # Leaving would put the player back on the marker: no room in front.
        return None, f"{used:.1f} m in front of the door, too little room, no door", note
    if not finder.clear(mx, my) or not finder.clear(ex, ey):
        # A marker inside a building is not drawn and cannot be walked into: the
        # shop would show its radar icon and a door on the wall, and no way in
        # (owner, 2026-11-29, a clothes shop in an old town center).
        return None, "the door's marker would stand inside a building, no door", note
    return EntranceSpot(found, (mx, my), (ex, ey)), None, note


DistrictOf = Callable[[float, float], str | None]


def _round_m(value: float) -> float:
    return round(value, 3)


def spread_variants(
    picks: Sequence[Pick],
    table: DoorTable,
    linkable: Iterable[str] | None = None,
    *,
    district_of: DistrictOf | None = None,
) -> dict[str, str]:
    """Pick ID -> door variant for the picks of the table's ``spread_services`` that
    carry no variant of their own, spread by the table's ``spread`` method
    (``SPREAD_METHODS``). A pick with its own variant (chosen by hand, or from a rule)
    keeps it and its variant is given out last. Only variants whose door marker is in
    ``linkable`` (the interiors the map keeps; None: all) are given; the first variant
    of the service is the base, the one a map with a single pick gets.

    Deterministic (rule 8): positions are compared at millimetres, ties broken by pick
    ID, and the result does not depend on the order of ``picks``. ``district_of``: the
    district (an ID) at a map point, for the ``district`` method."""
    method = table.spread
    out: dict[str, str] = {}
    if method == "off":
        return out
    links = None if linkable is None else {n.upper() for n in linkable}
    for service in table.spread_services:
        variants = []
        for v in table.variants(service):
            rule = table.door_for(service, v)
            if rule is not None and (links is None or rule.marker in links):
                variants.append(v)
        mine = sorted((p for p in picks if p.service == service), key=lambda p: p.id)
        free = [p for p in mine if p.variant is None]
        if not variants or not free:
            continue
        fixed = [p for p in mine if p.variant in variants]
        taken = {p.variant for p in fixed}
        unused = [v for v in variants if v not in taken]

        def give(k: int, unused: list[str] = unused, variants: list[str] = variants) -> str:
            # The unused variants first, then all of them in turn.
            if k < len(unused):
                return unused[k]
            return variants[(k - len(unused)) % len(variants)]

        if method == "rotation":
            for k, p in enumerate(free):
                out[p.id] = give(k)
        elif method == "district" and district_of is not None:
            groups: dict[str, list[Pick]] = {}
            for p in free:
                d = district_of(p.x, p.y)
                groups.setdefault(d if d is not None else f"pick:{p.id}", []).append(p)
            held: dict[str, str] = {}
            for p in fixed:
                d = district_of(p.x, p.y)
                if d is not None and d in groups:
                    held.setdefault(d, p.variant)  # type: ignore[arg-type]
            order = sorted(
                (k for k in groups if k not in held),
                key=lambda k: (min(_round_m(math.hypot(p.x, p.y)) for p in groups[k]), k),
            )
            for k, d in enumerate(order):
                held[d] = give(k)
            for d, members in groups.items():
                for p in members:
                    out[p.id] = held[d]
        else:  # distance (and district without a zone plan)
            seeds: list[tuple[float, float, str]] = [
                (p.x, p.y, p.variant)  # type: ignore[misc]
                for p in fixed
            ]
            pending = list(free)
            for v in unused:
                if not pending:
                    break
                if not seeds:
                    best = min(pending, key=lambda p: (_round_m(math.hypot(p.x, p.y)), p.id))
                else:
                    best = min(
                        pending,
                        key=lambda p: (
                            -min(_round_m(math.hypot(p.x - sx, p.y - sy)) for sx, sy, _ in seeds),
                            p.id,
                        ),
                    )
                pending.remove(best)
                out[best.id] = v
                seeds.append((best.x, best.y, v))
            for p in pending:
                near = min(
                    range(len(seeds)),
                    key=lambda i: (_round_m(math.hypot(p.x - seeds[i][0], p.y - seeds[i][1])), i),
                )
                out[p.id] = seeds[near][2]
    return out


def plan_shop_doors(
    picks: Sequence[Pick],
    buildings: Sequence[Building],
    roads: RoadGraph | None,
    ground: Ground,
    table: DoorTable,
    linkable: Iterable[str],
    *,
    services: Iterable[str] | None = None,
    reserved: int = 0,
    finder: DoorFinder | None = None,
    district_of: DistrictOf | None = None,
) -> tuple[tuple[ShopDoor, ...], tuple[str, ...]]:
    """Door markers for the picks of door services with a ``door`` line, whose marker
    name is in ``linkable`` (the interior-side markers the map keeps). ``services``
    limits the services; ``reserved`` is the number of markers already in use (the
    stock interior side), so the total stays within ``MAX_ENEX``. ``finder``: the
    build's door finder (decided fronts, drawn door bays) instead of a plain one.

    The picks of the table's ``spread_services`` without a variant of their own get
    one by ``spread_variants``, among the picks that get an entrance (so a pick left
    without a door takes no variant from the others); ``district_of``: its districts."""
    if finder is None:
        finder = DoorFinder(buildings, roads)
    links = {n.upper() for n in linkable}
    wanted = None if services is None else set(services)
    out: list[ShopDoor] = []
    notes: list[str] = []
    room = MAX_ENEX - reserved
    spread_set = set(table.spread_services)
    spots: dict[str, tuple[EntranceSpot | None, str | None, str | None]] = {}
    for p in picks:
        if p.service in spread_set and (wanted is None or p.service in wanted):
            spots[p.id] = entrance_spot(finder, p)
    chosen = spread_variants(
        [p for p in picks if p.id in spots and spots[p.id][0] is not None],
        table,
        links,
        district_of=district_of,
    )
    for p in picks:
        if wanted is not None and p.service not in wanted:
            continue
        rule = table.door_for(p.service, p.variant or chosen.get(p.id))
        if rule is None:
            continue
        if rule.marker not in links:
            notes.append(f"{p.id}: interior {rule.marker} is not kept in this map, no door")
            continue
        if len(out) >= room:
            notes.append(f"{p.id}: door marker pool full ({MAX_ENEX}), no door")
            continue
        spot, why, note = spots[p.id] if p.id in spots else entrance_spot(finder, p)
        if note is not None:
            notes.append(note)
        if spot is None:
            if why is not None:
                notes.append(f"{p.id}: {why}")
            continue
        found, (mx, my), (ex, ey) = spot.found, spot.marker, spot.exit
        out.append(
            ShopDoor(
                p.id,
                p.service,
                rule.marker,
                round(mx, 2),
                round(my, 2),
                round(float(ground(mx, my)), 2),
                round(ex, 2),
                round(ey, 2),
                round(float(ground(ex, ey)), 2),
                found.door.heading_deg,
                found.building,
                rule.sprite,
            )
        )
    return tuple(out), tuple(notes)


def plan_garages(
    picks: Sequence[Pick],
    buildings: Sequence[Building],
    roads: RoadGraph | None,
    ground: Ground,
    table: DoorTable,
    *,
    reserved: int = 0,
    finder: DoorFinder | None = None,
) -> tuple[tuple[GaragePlan, ...], tuple[str, ...]]:
    """A drive-in box on the forecourt in front of each pick of a garage service.
    ``finder``: the build's door finder instead of a plain one."""
    if finder is None:
        finder = DoorFinder(buildings, roads)
    out: list[GaragePlan] = []
    notes: list[str] = []
    for p in picks:
        rule = table.garage_for(p.service)
        if rule is None:
            continue
        if len(out) + reserved >= MAX_GARAGES:
            notes.append(f"{p.id}: garage array full ({MAX_GARAGES}), no garage")
            continue
        found, note = finder.find(p)
        if note is not None:
            notes.append(note)
        if found is None:
            continue
        door = found.door
        h = math.radians(door.heading_deg)
        ux, uy = -math.sin(h), math.cos(h)  # out of the building, towards the street
        vx, vy = uy, -ux  # along the facade
        edge = finder.streets.by_id.get(door.edge_id)
        half = edge.width_m / 2.0 if edge is not None else 0.0
        depth = min(GARAGE_DEPTH_M, door.distance_m - half - KERB_M)
        if depth < 4.5:
            notes.append(f"{p.id}: {depth:.1f} m forecourt, too short for a car, no garage")
            continue
        # Box from the door point out to `depth`, GARAGE_WIDTH_M wide, centred on the door.
        bx, by = door.x - vx * GARAGE_WIDTH_M / 2, door.y - vy * GARAGE_WIDTH_M / 2
        sx, sy = bx + ux * depth, by + uy * depth  # street side corner
        z = min(float(ground(door.x, door.y)), float(ground(sx, sy))) - 0.5
        out.append(
            GaragePlan(
                p.id,
                p.service,
                rule.garage_type,
                (round(sx, 3), round(sy, 3), round(z, 3)),
                (round(sx + vx * GARAGE_WIDTH_M, 3), round(sy + vy * GARAGE_WIDTH_M, 3)),
                (round(bx, 3), round(by, 3), round(z + GARAGE_HEIGHT_M, 3)),
                f"saeg{len(out):03d}",
                rule.sprite,
            )
        )
    return tuple(out), tuple(notes)


def stock_marker_names(enex_names: Mapping[str, int] | Iterable[str]) -> set[str]:
    """Upper-case names (helper for callers holding counts or lists)."""
    return {str(n).upper() for n in enex_names}
