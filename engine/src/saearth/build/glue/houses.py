"""Safe houses, the map's weather and its save folder in the build
(docs/spikes/32-weather-and-safe-houses.md).

- ``plan``: the safe-house layer from the library map's picks (the service scan plus
  hand choices in the override log) and the build's own footprints and roads
  (``saearth.generate.safe_houses``);
- ``house_script``: the script side, with each room's stock save spot read from the
  user's own main.scm at build time (never committed, rule 1);
- ``write_ipl``: the house doors and garages (``safehouses.ipl``);
- ``weather_cycle_for``: the map's weather sequence from the recipe's mix;
- ``finish_settings``: the weather and save sections of ``saearth-map.ini``, with the
  build fingerprint that keys the map's save folder.

Recipe settings (all optional), ``settings.safe_houses``:

    {"enabled": true, "starter": "<pick id>", "garages": true, "saving": false,
     "garage_choice": {"<pick id or house id>": false}}

``garage_choice`` sets the garage of one house; keyed by the house's stable pick id
or house id, so it survives rebuilds: ``false`` or ``"none"`` (no garage), ``true`` or
``"auto"`` (the default: a mapped garage or outbuilding, else one built onto or beside
a detached house, else none), ``"mapped"`` (only a mapped garage or outbuilding),
``"built"`` (only a garage built onto or beside the house), ``"pad"`` (the open pad).

``saving`` defaults to ``SAVING_DEFAULT`` (on since spike 37 proved it in game): save points only
appear when it is on and, in game, only while the runtime plugin keeps the save folder
on the map's own build folder.
"""

from __future__ import annotations

import hashlib
import math
import re
import struct
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from saearth.build.glue import services
from saearth.generate.safe_houses import (
    SAFE_HOUSE_SERVICE,
    DrawnDoor,
    HousePlan,
    HouseRules,
    load_house_rules,
    plan_safe_houses,
)
from saearth.model.weather import map_weather
from saearth.model.weather_cycle import WeatherCycle, weather_cycle
from saearth.scm import houses as script_houses
from saearth.writers import mapsettings

HOUSES_IPL = "safehouses.ipl"
GARAGE_KINDS = ("auto", "mapped", "built", "pad", "none")
"""The garage kinds a user can ask for per house (``garage_choice``)."""
SETTING = "safe_houses"
SAVING_DEFAULT = True
"""Save points on unless the recipe says otherwise. The owner wants this True once the
save-folder safety is proven in game (docs/spikes/32, section 5, check 7); until then
False. Flipping it is this one line."""
FINGERPRINT_SUFFIXES = (".scm", ".dat", ".ipl", ".ide", ".zon", ".fxt")
"""The build files whose contents a save depends on (script state by byte position,
placements and garages by slot, zones, the IPL list): the fingerprint covers these."""


def house_settings(settings: Mapping[str, Any] | None) -> dict[str, Any]:
    raw = (settings or {}).get(SETTING)
    raw = raw if isinstance(raw, Mapping) else {}
    starter = raw.get("starter")
    return {
        "enabled": raw.get("enabled", True) is not False,
        "starter": starter if isinstance(starter, str) and starter else None,
        "garages": raw.get("garages", True) is not False,
        # The user's garage on/off per house, by pick id or house id (stable).
        "garage_choice": {
            str(k): v
            for k, v in sorted((raw.get("garage_choice") or {}).items())
            if isinstance(v, bool) or v in GARAGE_KINDS
        }
        if isinstance(raw.get("garage_choice"), Mapping)
        else {},
        "saving": raw.get("saving", SAVING_DEFAULT) is True,
    }


def all_markers(install, stock_lines):
    """(interior-side marker name -> (x, y, z), every marker's (x, y)) of the stock
    placement files the map keeps."""
    from saearth.writers.ipl import IplEnex, parse_ipl

    inside: dict[str, tuple[float, float, float]] = {}
    every: list[tuple[float, float]] = []
    for line in stock_lines:
        parts = line.split(None, 1)
        if len(parts) != 2 or parts[0].upper() != "IPL":
            continue
        path = Path(install) / parts[1].strip().replace("\\", "/")
        if not path.is_file() or path.suffix.lower() != ".ipl":
            continue
        try:
            entries = parse_ipl(path)
        except Exception:
            continue
        for e in entries:
            if isinstance(e, IplEnex):
                every.append((float(e.x), float(e.y)))
                if not e.flags & 4:
                    inside.setdefault(e.name.upper(), (float(e.x), float(e.y), float(e.z)))
    return inside, every


def district_lookup(zone_plan):
    """(x, y) -> population type name of the smallest zone box holding the point."""
    if zone_plan is None:
        return None
    from saearth.generate.zones import POP_TYPES

    names = {v: k for k, v in POP_TYPES.items()}
    boxes = sorted(((z.x2 - z.x1) * (z.y2 - z.y1), z.id, z) for z in zone_plan.zones if z.x2 > z.x1)

    def find(x: float, y: float) -> str | None:
        for _, _, z in boxes:
            if z.x1 <= x <= z.x2 and z.y1 <= y <= z.y2:
                return names.get(z.pop_type)
        return None

    return find


def preselect_garages(
    map_entry, built, road_graph, settings, ground=None, fronts=None
) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    """The real garages of the safe houses, chosen before the buildings are built (their
    footprints become drive-in garages): house building id -> ``GarageSupport``, for the
    houses whose tagged garage or outbuilding takes the stock box and whose garage the
    user has not switched off (docs/spikes/46). ``fronts``: the build's decided fronts,
    the ones the house planner finds the doors on (``plan``)."""
    opts = house_settings(settings)
    if not opts["enabled"] or not opts["garages"] or not built:
        return {}
    found, _ = services.picks(map_entry, {SAFE_HOUSE_SERVICE})
    return choose_garages(
        found,
        built,
        road_graph,
        opts["garage_choice"],
        load_house_rules(),
        ground=ground,
        fronts=fronts,
    )


def spare_garages(supports: Mapping[str, Any], built) -> frozenset[str]:  # type: ignore[no-untyped-def]
    """Ids of the guessed garages beside the safe houses that have a garage of their own
    (``supports``: house building id -> ``GarageSupport``): they are drawn as sheds
    (``house_garages.spare_garages``)."""
    from saearth.generate.house_garages import REAL_KINDS
    from saearth.generate.house_garages import spare_garages as spare_of

    by_id = {b.id: b for b in built}
    out: set[str] = set()
    for hid, f in sorted(supports.items()):
        house = by_id.get(hid)
        if house is None or not f.supported or f.kind not in REAL_KINDS:
            continue
        hx, hy = house.centroid
        near = [
            b for b in built if abs(b.centroid[0] - hx) < 90.0 and abs(b.centroid[1] - hy) < 90.0
        ]
        out.update(s for s in spare_of(house, f.footprint, near) if s != f.replaces)
    return frozenset(out)


def replaced_outbuildings(supports: Mapping[str, Any]) -> frozenset[str]:
    """Ids of the outbuildings that garages built for houses stand in the place of
    (``GarageSupport.replaces``): they are not drawn."""
    return frozenset(str(f.replaces) for f in supports.values() if getattr(f, "replaces", None))


def with_spare_garages(buildings, spare: frozenset[str]) -> list[Any]:  # type: ignore[no-untyped-def]
    """``buildings`` with the spare garages drawn as sheds."""
    from saearth.generate.house_garages import as_spare

    return [as_spare(b) if b.id in spare else b for b in buildings]


def without_garage_fronts(styles, spare: frozenset[str]) -> int:  # type: ignore[no-untyped-def]
    """Take the garage doors off the spare garages' walls: their styles (``styles``:
    building id -> ``BuildingStyle``, changed in place) lose their front. The styles are
    chosen before the safe houses' garages are, so retyping the building alone would
    leave the doors drawn. Returns how many styles changed."""
    from dataclasses import replace

    changed = 0
    for bid in sorted(spare):
        style = styles.get(bid)
        if style is not None and style.front_kind != "none":
            styles[bid] = replace(style, front_kind="none", porch=False, stoop=False)
            changed += 1
    return changed


def built_buildings(supports: Mapping[str, Any]) -> list[Any]:
    """The garages built for houses (``built_on``, ``built_beside``) as buildings, so
    the later stages keep their ground free (they are drawn as drive-in garages)."""
    import numpy as np

    from saearth.generate.house_garages import BAY_KIND, BUILT_KINDS, built_id
    from saearth.model.buildings import Building, ring_centroid, signed_area

    out = []
    for hid, f in sorted(supports.items()):
        if f.kind not in (*BUILT_KINDS, BAY_KIND) or not f.shell:
            continue
        ring = np.array(f.shell, dtype=np.float64)
        if signed_area(ring) < 0:
            ring = ring[::-1].copy()
        out.append(
            Building(
                id=str(f.footprint) if f.kind == BAY_KIND else built_id(hid, f.kind),
                kind="building",
                outer=ring,
                holes=(),
                type_class="garage",
                building_tag="garage",
                area_m2=abs(signed_area(ring)),
                centroid=ring_centroid(ring),
                attached=f.kind == "built_on",
            )
        )
    return out


def driveway_keep_edges(pre, margin: float = 0.5) -> tuple[Any, ...]:  # type: ignore[no-untyped-def]
    """The driveways of the garages in ``pre`` (house garages and service bays) as
    keep-out edges, as the forecourts' driveways are (``forecourtglue.keep_edges``):
    no tree, bush or street object is put on the way into a garage."""
    from saearth.generate import airfield as gair

    out = []
    for key, f in sorted((pre or {}).items()):
        if len(f.driveway) != 4:
            continue
        (ax, ay), (bx, by), (cx, cy), (dx, dy) = f.driveway
        line = (((ax + bx) / 2, (ay + by) / 2), ((cx + dx) / 2, (cy + dy) / 2))
        width = math.hypot(bx - ax, by - ay) + 2 * margin
        out.append(gair._keep_edge(f"garagedrive:{key}", "forecourt", line, width))
    return tuple(out)


def driveway_obstacles(pre, step_m: float = 2.5) -> list[tuple[float, float, float]]:  # type: ignore[no-untyped-def]
    """(x, y, radius) circles along the same driveways: no parked vehicle on them."""
    out: list[tuple[float, float, float]] = []
    for _key, f in sorted((pre or {}).items()):
        if len(f.driveway) != 4:
            continue
        (ax, ay), (bx, by), (cx, cy), (dx, dy) = f.driveway
        x0, y0, x1, y1 = (ax + bx) / 2, (ay + by) / 2, (cx + dx) / 2, (cy + dy) / 2
        steps = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / step_m))
        for k in range(steps + 1):
            t = k / steps
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, step_m))
    return out


BAY_PREFIX = "bay:"
"""``preselect`` keys of garage-service bays: ``bay:<pick id>``."""


def garage_bays(
    picks, unplaced, built, road_graph, ground, fronts=None, lots=(), points=None, door_fronts=None
) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    """Drive-in bays built onto the side of the business of each garage-service pick
    whose stock garage building does not fit (``unplaced``: (pick id, why)), open to
    its road, with a driveway: ``bay:<pick id>`` -> ``GarageSupport`` (kind ``bay``).
    The box is the stock service garage's (``shop_doors.GARAGE_WIDTH_M`` x
    ``GARAGE_DEPTH_M``). For a shopping centre's bay (``retail_parks.bay_sites``):
    ``fronts`` the buildings' fronts, ``lots`` the car parks' rings (a bay opening onto
    the car park is reached from it), ``points`` the shop points by feature id (the
    pick's own place in the centre; its candidate stands at the building's middle).
    ``door_fronts``: the build's decided fronts, for the door finder that names each
    pick's business (``restarts.DoorFinder``)."""
    from saearth.generate.buildings import RETAIL_PARK_CLASSES, rule_class
    from saearth.generate.house_garages import BUILT_MARGIN_M, WALL_M, built_garage
    from saearth.generate.poi_doors import building_at, buildings_index
    from saearth.generate.restarts import DoorFinder
    from saearth.generate.retail_parks import bay_sites
    from saearth.generate.shop_doors import GARAGE_DEPTH_M, GARAGE_WIDTH_M

    wanted = {pid for pid, _ in unplaced}
    if not wanted or not built:
        return {}
    finder = DoorFinder(built, road_graph, door_fronts)
    grid = buildings_index(built)
    by_id = {b.id: b for b in built}

    def at(x: float, y: float) -> str | None:
        hit = building_at(x, y, built, grid, 0.0)
        return None if hit is None else built[hit[0]].id

    out: dict[str, Any] = {}
    for p in sorted((q for q in picks if q.id in wanted), key=lambda q: q.id):
        door, _ = finder.find(p)
        b = by_id.get(door.building) if door is not None and door.building else None
        if b is None:
            continue
        bx, by = b.centroid
        reach = 90.0 + math.sqrt(b.area_m2)
        near = [
            o for o in built if abs(o.centroid[0] - bx) < reach and abs(o.centroid[1] - by) < reach
        ]
        sites = None
        access = None
        if rule_class(b) in RETAIL_PARK_CLASSES:
            # A shopping centre: onto an end or back wall by the service's own unit, clear
            # of the store entrances, reached from the street or the car park
            # (docs/spikes/99).
            own = (p.x, p.y)
            cand = p.candidate
            for fid in (cand.feature, *cand.sources) if cand is not None else ():
                if points and fid in points:
                    own = points[fid]
                    break
            access = lot_access(finder.streets.nearest, lots)
            sites = bay_sites(
                b,
                own,
                fronts.get(b.id) if fronts else None,
                GARAGE_WIDTH_M + 2 * (WALL_M + BUILT_MARGIN_M),
                GARAGE_DEPTH_M + 2 * WALL_M + BUILT_MARGIN_M,
            )
        fact, garage = built_garage(
            b,
            near,
            width=GARAGE_WIDTH_M,
            depth=GARAGE_DEPTH_M,
            road_near=finder.streets.nearest,
            building_at=at,
            ground=ground,
            kinds=("built_on",),
            business=True,
            sites=sites,
            access_near=access,
        )
        if fact.supported and garage is not None:
            out[BAY_PREFIX + p.id] = replace(fact, footprint=f"built-bay:{p.id}")
    return out


class _LotEdge:
    """What ``lot_access`` returns for a car park: no width (its edge is the way)."""

    id = "car park"
    highway = "service"
    width_m = 0.0
    name = None


def lot_access(road_near, lots):  # type: ignore[no-untyped-def]
    """``road_near`` that also finds the car parks (``lots``: their rings): the nearest
    of the nearest street and the nearest point of a car park (0 m inside one)."""
    import numpy as np

    from saearth.model.buildings import point_in_ring

    rings = [np.asarray(r[0], dtype=np.float64) for r in lots if len(r)]
    boxes = [(r.min(axis=0), r.max(axis=0)) for r in rings]

    def near(x, y, reach):  # type: ignore[no-untyped-def]
        best = road_near(x, y, reach)
        p = np.array([x, y], dtype=np.float64)
        for ring, (lo, hi) in zip(rings, boxes, strict=True):
            if p[0] < lo[0] - reach or p[0] > hi[0] + reach:
                continue
            if p[1] < lo[1] - reach or p[1] > hi[1] + reach:
                continue
            if point_in_ring(x, y, ring):
                return (_LotEdge(), x, y, 0.0)
            a, b = ring, np.roll(ring, -1, axis=0)
            d = b - a
            t = np.clip(((p - a) * d).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-12), 0, 1)
            q = a + t[:, None] * d
            dist = np.hypot(q[:, 0] - x, q[:, 1] - y)
            k = int(np.argmin(dist))
            if dist[k] <= reach and (best is None or dist[k] < best[3]):
                best = (_LotEdge(), float(q[k, 0]), float(q[k, 1]), float(dist[k]))
        return best

    return near


def store_picks(picks, built) -> frozenset[str]:  # type: ignore[no-untyped-def]
    """The picks whose business is a shopping centre (``RETAIL_PARK_CLASSES``)."""
    from saearth.generate.buildings import RETAIL_PARK_CLASSES, rule_class

    cls = {b.id: rule_class(b) for b in built}
    return frozenset(
        p.id
        for p in picks
        if p.candidate is not None
        and p.candidate.building is not None
        and cls.get(p.candidate.building) in RETAIL_PARK_CLASSES
    )


def bay_pick_ids(pre) -> frozenset[str]:  # type: ignore[no-untyped-def]
    """The garage-service picks that have a bay built onto their business: they take
    no second garage in front of it (one pick, one garage; a pick with a deep
    forecourt and free ground beside it used to get both)."""
    return frozenset(k[len(BAY_PREFIX) :] for k in (pre or {}) if k.startswith(BAY_PREFIX))


def bay_garage_plans(pre, table, z_of, start: int = 0, variants=None) -> list[Any]:  # type: ignore[no-untyped-def]
    """The service garage boxes of the bays in ``pre`` (``shop_doors.GaragePlan``).
    ``variants``: pick ID -> its kind (the mod garages' kinds pick the garage line)."""
    from saearth.generate.shop_doors import GARAGE_HEIGHT_M, GaragePlan

    out = []
    for key, f in sorted((pre or {}).items()):
        if not key.startswith(BAY_PREFIX) or not f.box:
            continue
        pid = key[len(BAY_PREFIX) :]
        rule = table.garage_for(pid.split("/", 1)[0], (variants or {}).get(pid))
        if rule is None:
            continue
        (lx, ly), (rx, ry), _, (bx, by) = f.box
        zs = [float(z_of(x, y)) for x, y in f.box]
        z = min(zs) - 0.5
        out.append(
            GaragePlan(
                pid,
                rule.service,
                rule.garage_type,
                (lx, ly, round(z, 3)),
                (rx, ry),
                (bx, by, round(max(zs) - 0.5 + GARAGE_HEIGHT_M, 3)),
                f"saeb{start + len(out):03d}",
                rule.sprite,
                rule.ipl_type,
            )
        )
    return out


def choose_garages(
    found, built, road_graph, garage_choice, rules, ground=None, fronts=None
) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    """``preselect_garages`` for given picks: house building id -> ``GarageSupport``.
    Preference per house: a mapped garage, an outbuilding beside it, a garage built
    onto or beside a detached house, else nothing: the house then has no garage, unless
    the user asked for the open pad, which the house planner makes; a user's
    ``garage_choice`` narrows it. A hotel gets none of them: its suite has no garage,
    so no footprint beside it is turned into one. ``fronts``: the build's decided
    fronts, so the door a garage keeps clear of is the one the house planner uses."""
    from saearth.generate.house_garages import (
        DOOR_BLOCKED,
        built_garage,
        find_garage,
        own_outbuildings,
    )
    from saearth.generate.poi_doors import building_at, buildings_index
    from saearth.generate.restarts import DoorFinder
    from saearth.generate.safe_houses import house_id

    finder = DoorFinder(built, road_graph, fronts)
    grid = buildings_index(built)
    by_id = {b.id: b for b in built}

    def at(x: float, y: float) -> str | None:
        hit = building_at(x, y, built, grid, 0.0)
        return None if hit is None else built[hit[0]].id

    out: dict[str, Any] = {}
    taken: set[str] = set()
    made: list[Any] = []  # garages built so far: later houses keep off their ground

    def at_or_made(x: float, y: float) -> str | None:
        from saearth.model.buildings import point_in_ring

        for g in made:
            if point_in_ring(x, y, g.outer):
                return str(g.id)
        return at(x, y)

    for p in sorted((q for q in found if q.service == SAFE_HOUSE_SERVICE), key=lambda q: q.id):
        choice = garage_choice.get(p.id, garage_choice.get(house_id(p.id), True))
        if choice in (False, "none", "pad"):
            continue
        rule = (p.candidate.rule if p.candidate is not None else "") or ""
        if any(w in rule for w in rules.suite_when):
            # A hotel suite has no garage (the house planner's rule): the garage or
            # outbuilding mapped beside a hotel keeps its own walls.
            continue
        door, _ = finder.find(p)
        house = by_id.get(door.building) if door is not None and door.building else None
        if house is None or house.id in out:
            continue
        fact = None
        # A garage keeps clear of the way from the house's door to its road.
        door_xy = (float(door.door.x), float(door.door.y))
        if choice != "built":
            fact = find_garage(
                house,
                built,
                width=rules.garage_width,
                depth=rules.garage_depth,
                road_near=finder.streets.nearest,
                building_at=at,
                taken=frozenset(taken),
                door=door_xy,
            )
        # A mapped garage or outbuilding beside the door is the last choice, not none:
        # tried again without the door rule when no garage can be built clear of it.
        crowding = fact is not None and not fact.supported and fact.reason == DOOR_BLOCKED
        if (fact is None or not fact.supported) and choice != "mapped":
            hx, hy = house.centroid
            near = [
                b
                for b in built
                if abs(b.centroid[0] - hx) < 90.0 and abs(b.centroid[1] - hy) < 90.0
            ]
            built_fact, garage = built_garage(
                house,
                near,
                width=rules.garage_width,
                depth=rules.garage_depth,
                road_near=finder.streets.nearest,
                building_at=at_or_made,
                ground=ground,
                door=door_xy,
                # A small outbuilding beside the house is where its garage goes.
                replaceable=[b for b in own_outbuildings(house, near) if b.id not in taken],
            )
            if built_fact.supported and garage is not None:
                fact = replace(built_fact, footprint=garage.id)
                made.append(garage)
                if built_fact.replaces is not None:
                    taken.add(built_fact.replaces)
        if crowding and (fact is None or not fact.supported):
            fact = find_garage(
                house,
                built,
                width=rules.garage_width,
                depth=rules.garage_depth,
                road_near=finder.streets.nearest,
                building_at=at,
                taken=frozenset(taken),
            )
        if fact is not None and fact.supported and fact.footprint is not None:
            out[house.id] = fact
            taken.add(fact.footprint)
    return out


def plan(
    map_entry,
    install,
    stock_lines,
    built,
    road_graph,
    ground,
    other_doors: Sequence[tuple[float, float]],
    zone_plan,
    settings,
    *,
    reserved_enex: int,
    reserved_garages: int,
    garages_on: bool = True,
    drawn=(),
    garage_supports=None,
    fronts=None,
):
    """(HousePlan or None, rooms by marker, rules, note). ``fronts``: the build's decided
    fronts (``restarts.DoorFinder``)."""
    opts = house_settings(settings)
    if not opts["enabled"]:
        return None, {}, None, "safe houses: off (settings.safe_houses.enabled)"
    # Without the stock script the map's own house thread needs (its save-spot values,
    # the wardrobe's number), there would be doors but no sale: no houses at all.
    from saearth.generate.shop_doors import load_door_table
    from saearth.scm.stock import read_header

    header = read_header(Path(install) / "data" / "script" / "main.scm")
    differs = load_door_table().expect.check(
        [n for n, _ in header.streamed], len(header.model_names), header.global_space
    )
    if differs:
        return None, {}, None, "safe houses: off, main.scm is not the expected stock script"
    rules = load_house_rules()
    found, pick_note = services.picks(map_entry, {SAFE_HOUSE_SERVICE})
    inside, every = all_markers(install, stock_lines)
    house_plan = plan_safe_houses(
        found,
        built or (),
        road_graph,
        ground,
        rules,
        inside.keys(),
        [*every, *other_doors],
        starter_id=opts["starter"],
        district=district_lookup(zone_plan),
        reserved_enex=reserved_enex + len(every),
        reserved_garages=reserved_garages,
        garages=garages_on and opts["garages"],
        drawn_doors=tuple(drawn),
        garage_choice=opts["garage_choice"],
        garage_supports=garage_supports,
        fronts=fronts,
    )
    hs = house_plan.houses
    with_garage = [h for h in hs if h.garage]
    prices = sorted(h.price for h in hs if not h.starter)
    note = (
        f"safe houses: {len(hs)} from {pick_note}; {len(with_garage)} with a garage, "
        f"{len(hs) - len(with_garage)} without; garages by kind "
        f"{_kinds(hs)} (no real garage: {_support_reasons(hs)}); "
        f"places {_places(hs)}; "
        + (f"prices {prices[0]}..{prices[-1]}; " if prices else "")
        + (
            f"starter {house_plan.starter.id} ({house_plan.starter.pick_id}); "
            if house_plan.starter
            else "no starter; "
        )
        + f"{sum(h.hand for h in hs)} by hand"
        + ("; " + "; ".join(house_plan.notes) if house_plan.notes else "")
    )
    return house_plan, inside, rules, note


def _kinds(houses) -> dict[str, int]:  # type: ignore[no-untyped-def]
    from collections import Counter

    c = Counter(
        (h.garage_support.kind if h.garage_support else "none") if h.garage else "none"
        for h in houses
    )
    kinds = ("tagged", "outbuilding", "built_on", "built_beside", "pad", "none")
    return {k: c[k] for k in kinds if c[k]}


def _places(houses) -> str:  # type: ignore[no-untyped-def]
    from collections import Counter

    c = Counter(h.place for h in houses)
    return ", ".join(f"{k} {c[k]}" for k in ("city", "town", "country") if c[k]) or "none"


def _support_reasons(houses) -> str:  # type: ignore[no-untyped-def]
    from collections import Counter

    c = Counter(
        h.garage_support.reason for h in houses if h.garage_support and h.garage_support.reason
    )
    return ", ".join(f"{k} {v}" for k, v in sorted(c.items())) or "all supported"


# ---- save spots from the user's script ------------------------------------------------

_SET_FLOAT = re.compile(rb"\x05\x00\x02(..)\x06(.{4})", re.DOTALL)


def stock_save_spots(scm: bytes, rules: HouseRules) -> list[tuple[float, ...]]:
    """(x, y, z, out_x, out_y, out_z, heading) of the stock save spots, from the values
    the user's main.scm sets in the globals the rules name. Only fully set spots."""
    g = rules.savespots
    if g is None:
        return []
    values: dict[int, float] = {}
    for m in _SET_FLOAT.finditer(scm):
        (off,) = struct.unpack("<H", m.group(1))
        values.setdefault(off, struct.unpack("<f", m.group(2))[0])
    out = []
    for k in range(g.count):
        keys = [base + 4 * k for base in (g.x, g.y, g.z, g.out_x, g.out_y, g.out_z, g.heading)]
        if all(key in values for key in keys):
            out.append(tuple(float(values[key]) for key in keys))
    return out


def house_script(
    house_plan: HousePlan,
    install,
    rules: HouseRules,
    inside: Mapping[str, tuple[float, float, float]],
    saving: bool,
) -> tuple[script_houses.HouseScript, list[str]]:
    """The script side of the plan, each used room with its stock save spot."""
    notes: list[str] = []
    scm = (Path(install) / "data" / "script" / "main.scm").read_bytes()
    spots = stock_save_spots(scm, rules)
    used = sorted({h.room for h in house_plan.houses})
    saves: list[script_houses.SavePoint] = []
    index: dict[str, int] = {}

    def dist(s: tuple[float, ...], w: tuple[float, float, float]) -> float:
        return float(((s[0] - w[0]) ** 2 + (s[1] - w[1]) ** 2 + (s[2] - w[2]) ** 2) ** 0.5)

    # Each stock spot belongs to the interior marker nearest it (rooms of one interior
    # number share a visibility area but stand apart); a room takes the nearest of its
    # own spots within 25 m.
    owner = {k: min(inside, key=lambda n: (dist(s, inside[n]), n)) for k, s in enumerate(spots)}
    for room in used:
        where = inside.get(room)
        if where is None:
            continue
        mine = [s for k, s in enumerate(spots) if owner[k] == room and dist(s, where) < 25.0]
        if not mine:
            notes.append(f"room {room}: no stock save spot found, no save point")
            continue
        s = min(mine, key=lambda t: dist(t, where))
        index[room] = len(saves)
        saves.append(script_houses.SavePoint(room, *s))
    houses = tuple(
        script_houses.ScriptHouse(
            h.id,
            h.door,
            h.radius,
            h.sale,
            h.price,
            owned=h.starter,
            garage=h.garage.name if h.garage else None,
            room=index.get(h.room, -1),
            suite=h.size == "suite",
        )
        for h in house_plan.houses
    )
    notes.append(
        f"{len(saves)} rooms with a save point, {len(spots)} stock save spots read; "
        f"saving {'on' if saving else 'off'}"
    )
    return script_houses.HouseScript(houses, tuple(saves), saving), notes


def write_ipl(house_plan: HousePlan, path: Path) -> None:
    from saearth.generate.shop_doors import MARKER_SIZE_M
    from saearth.writers.ipl import EnexFlags, IplEnex, IplGarage
    from saearth.writers.ipl import write_ipl as write

    entries: list[Any] = []
    for h in house_plan.houses:
        entries.append(
            IplEnex(
                h.door[0],
                h.door[1],
                h.door[2],
                0.0,
                MARKER_SIZE_M,
                MARKER_SIZE_M,
                8.0,
                h.exit[0],
                h.exit[1],
                h.exit[2],
                h.heading_deg,
                0,
                int(EnexFlags.CREATE_LINKED_PAIR),
                h.room,
                0,
                2,
                0,
                24,
            )
        )
    for h in house_plan.houses:
        if h.garage is not None:
            g = h.garage
            entries.append(IplGarage(*g.corner, *g.front, *g.back, 1, g.garage_type, g.name))
    write(entries, path)


def places(house_plan: HousePlan | None) -> list[str]:
    """Teleport places in front of each house door, facing it: ``house_starter``,
    ``house_<id>``, and for each garage ``house_garage_<id>`` in the street before it."""
    if house_plan is None:
        return []
    lines = []
    for h in house_plan.houses:
        face = (h.heading_deg + 180) % 360
        name = "house_starter" if h.starter else f"house_{h.id}"
        lines.append(f"{name} {h.exit[0]:.1f} {h.exit[1]:.1f} ground {face:.0f}")
        if h.garage is not None:
            c, f = h.garage.corner, h.garage.front
            gx, gy = (c[0] + f[0]) / 2, (c[1] + f[1]) / 2
            lines.append(f"house_garage_{h.id} {gx:.1f} {gy:.1f} ground {face:.0f}")
    return lines


# ---- weather and the save folder -----------------------------------------------------


def weather_cycle_for(recipe, map_id: str) -> tuple[WeatherCycle, str]:
    """The map's weather sequence (the recipe's mix, else the place's default)."""
    weather = map_weather(recipe.settings, *recipe.center)
    cycle = weather_cycle(weather.mix, map_id)
    counts = ", ".join(f"{k} {n}" for k, n in cycle.counts.items() if n)
    return cycle, (
        f"weather: profile {weather.profile} ({weather.source}); 64-hour cycle: {counts}; "
        f"starts on type {cycle.types[0]}"
    )


def fingerprint(out: Path, generator: str = "") -> str:
    """16 hex digits over the build files a save depends on (sorted paths and bytes)."""
    digest = hashlib.sha256(f"saearth-build|{generator}".encode())
    files = sorted(
        p for p in Path(out).rglob("*") if p.is_file() and p.suffix.lower() in FINGERPRINT_SUFFIXES
    )
    for p in files:
        rel = p.relative_to(out).as_posix()
        if rel == mapsettings.FILE_NAME:
            continue
        digest.update(rel.encode() + b"\0")
        digest.update(hashlib.sha256(p.read_bytes()).digest())
    return digest.hexdigest()[:16]


def finish_settings(out: Path, map_id: str, cycle: WeatherCycle | None, generator: str = "") -> str:
    """Add the weather and save sections to the map's ``saearth-map.ini``. Returns the
    build fingerprint."""
    import dataclasses

    path = Path(out) / mapsettings.FILE_NAME
    current = (
        mapsettings.read_settings(path.read_text(encoding="ascii"))
        if path.is_file()
        else mapsettings.MapSettings()
    )
    build = fingerprint(out, generator)
    safe_id = re.sub(r"[^a-z0-9-]", "-", map_id.lower()).strip("-")[:80] or "map"
    updated = dataclasses.replace(
        current,
        weather=mapsettings.WeatherSettings(cycle.types if cycle is not None else ()),
        saves=mapsettings.SaveSettings(
            safe_id,
            build,
            script_houses.G_SAVE_GATE,
            script_houses.SAVE_GATE_VALUE,
        ),
    )
    mapsettings.write_settings(path, updated)
    return build


def drawn_doors(building_meshes, datum: float) -> list[DrawnDoor]:
    """The doors as the facades draw them, step tops in game metres."""
    return [
        DrawnDoor(d.building, d.x, d.y, d.nx, d.ny, d.step_top - datum, d.step_depth)
        for d in (building_meshes.doors if building_meshes is not None else ())
    ]


def door_ground(heights, spacing, core_origin, scape, building_meshes, datum, ride, lift_m):
    """The ground a door marker stands on: the terrain, the road top where a road is,
    and the top of the drawn door's step (porch deck, stoop, or the top of a long stair
    at a door high over the ground, docs/spikes/26) within 3 m."""
    import math

    import numpy as np

    from saearth.build.terrain import terrain_height
    from saearth.model import coords

    del scape  # every door counts, high or not
    # Every drawn door's step (porch deck, stoop or sill), not only the high ones: a
    # marker under a porch deck cannot be reached (seen in game, docs/spikes/32).
    steps = [
        (d.x, d.y, d.step_top - datum)
        for d in (building_meshes.doors if building_meshes is not None else ())
    ]

    def ground(x: float, y: float) -> float:
        xs = np.clip(np.array([x]), -coords.CORE_HALF_M, coords.CORE_HALF_M)
        ys = np.clip(np.array([y]), -coords.CORE_HALF_M, coords.CORE_HALF_M)
        g = float(terrain_height(heights, spacing, core_origin, xs, ys)[0])
        for hx, hy, hz in steps:
            if math.hypot(hx - x, hy - y) < 3.0 and hz > g:
                return float(hz)
        if ride is None:
            return g
        top = float(ride[1].top(np.array([x]), np.array([y]))[0]) - datum
        return max(g, top - (lift_m or 0.0)) if np.isfinite(top) else g

    return ground


def house_shots(house_plan: HousePlan | None) -> list[str]:
    """Unattended checks (docs/spikes/32): the starter house's door from the street, in
    through it; then the cheapest house for sale: stand on its sign with cash, press the
    stock buy key (Tab), log the cash and look; walk in. The plugin's ``scripts`` line
    logs the cash; pictures show the sign, the icon and the room."""
    import math

    if house_plan is None or not house_plan.houses:
        return []
    lines = ["keepscripts", "money 200000"]
    starter = house_plan.starter
    for_sale = sorted((h for h in house_plan.houses if not h.starter), key=lambda h: h.price)
    picked = [("starter", starter)] if starter is not None else []
    if for_sale:
        picked.append(("buy", for_sale[0]))
    for tag, h in picked:
        rad = math.radians(h.heading_deg)
        ux, uy = -math.sin(rad), math.cos(rad)
        cx, cy = h.exit[0] + ux * 6.0, h.exit[1] + uy * 6.0
        lines += [
            f"hold house_{tag}_outside {h.exit[0]:.1f} {h.exit[1]:.1f} ground 2",
            f"house_{tag}_door {cx:.1f} {cy:.1f} {h.door[2] + 3.0:.1f} "
            f"{h.door[0]:.1f} {h.door[1]:.1f} {h.door[2] + 1.0:.1f}",
            "control 1",
        ]
        if tag == "buy":
            lines += [
                f"hold house_buy_sign {h.sale[0]:.1f} {h.sale[1]:.1f} ground 3",
                "scripts house_buy_before picture",
                "key tab 300",
                "wait 4000",
                "scripts house_buy_after picture",
                "wait 4000",
                "control 1",
            ]
        lines += [
            f"hold house_{tag}_enter {h.door[0]:.1f} {h.door[1]:.1f} ground 8",
            f"scripts house_{tag}_inside picture",
        ]
    return lines


LAYER_FILE = "safehouses.json"


def write_files(house_plan: HousePlan, out: Path, maps: Path) -> None:
    """The house layer as JSON beside the map (for the app and the checks) and the
    doors and garages as ``safehouses.ipl``."""
    import json

    (Path(out) / LAYER_FILE).write_text(
        json.dumps(house_plan.to_json(), indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    write_ipl(house_plan, Path(maps) / HOUSES_IPL)
