"""Service picks in the spike build: restart points now, shops and garages behind flags.

Throwaway glue until map assembly moves into the engine. The rules live in the engine
(``saearth.generate.restarts``); this file only reads the library map's picks (the
service scan's candidate layer plus the override log) and hands the build's own
footprints and roads to them.
"""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

from saearth.api.registry import EngineError
from saearth.api.services import service_state
from saearth.generate.restarts import HOSPITAL_SERVICE, POLICE_SERVICE, plan_restarts

PICK_BUILDINGS: dict = {}
"""Pick ID -> a building the build made for it (a generated building on an empty lot,
docs/spikes/26): later stages (shop doors, restarts) find the pick's door on it."""

PICK_SWAPS: dict = {}
"""Pick ID -> [candidate ID, why]: a pick that cannot get an entrance and the
next-ranked candidate of its service that takes its place in this build
(``settle_entrances``). Build-time only: the stored picks and the override log keep
the pick."""

NO_ENTRANCE: dict = {}
"""Pick ID -> the line that says why (``entrance_line``): picks this build gives no
entrance (made by hand, or no candidate of the service that gets one is left). They
keep the business's own front and name, and each is a finding."""


DOOR_FRONTS_FILE = "doorfronts.json"
"""In the build folder: the fronts the build found doors on (the facades' fronts with
the sign fronts) and the buildings' entrances, so the service scan finds its
candidates' doors as the last build did (``read_door_fronts``)."""
DOOR_FRONTS_FORMAT = 1


def write_door_fronts(path: Path, fronts, buildings) -> None:  # type: ignore[no-untyped-def]
    """``DOOR_FRONTS_FILE``: building id -> its decided front (direction, setback,
    highway, edge id, side) and building id -> its entrance point (mapped, or a big
    store's on its car park), in id order."""
    import json

    from saearth import GENERATOR_VERSION

    doc = {
        "format": DOOR_FRONTS_FORMAT,
        "generator": GENERATOR_VERSION,
        "fronts": {
            bid: [
                float(f.direction[0]),
                float(f.direction[1]),
                float(f.setback_m),
                str(f.highway),
                str(f.edge_id),
                int(f.side),
            ]
            for bid, f in sorted((fronts or {}).items())
        },
        "entrances": {
            b.id: [float(b.entrance[0]), float(b.entrance[1])]
            for b in sorted(buildings or (), key=lambda q: q.id)
            if b.entrance is not None
        },
    }
    path.write_text(
        json.dumps(doc, separators=(",", ":"), sort_keys=True), encoding="utf-8", newline="\n"
    )


def read_door_fronts(path: Path):  # type: ignore[no-untyped-def]
    """(fronts, entrances, generator) from a ``DOOR_FRONTS_FILE``, or None when there is
    none or it cannot be read (an older build, a format this engine does not know)."""
    import json

    from saearth.generate.building_class import Front

    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        if doc.get("format") != DOOR_FRONTS_FORMAT:
            return None
        fronts = {
            str(bid): Front(
                (float(v[0]), float(v[1])), float(v[2]), str(v[3]), str(v[4]), int(v[5])
            )
            for bid, v in doc["fronts"].items()
        }
        entrances = {
            str(bid): (float(v[0]), float(v[1])) for bid, v in doc.get("entrances", {}).items()
        }
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None
    return fronts, entrances, doc.get("generator")


def clear_state() -> None:
    """Forget the module state of an earlier build in this process."""
    PICK_BUILDINGS.clear()
    PICK_SWAPS.clear()
    NO_ENTRANCE.clear()


def restore_state(extra) -> None:
    """The module state as a stored world left it (``state_extra``)."""
    clear_state()
    PICK_BUILDINGS.update(extra.get("pick_buildings") or {})
    PICK_SWAPS.update(extra.get("pick_swaps") or {})
    NO_ENTRANCE.update(extra.get("no_entrance") or {})


def state_extra() -> dict:
    """The module state a stored world keeps (JSON)."""
    return {
        "pick_buildings": dict(PICK_BUILDINGS),
        "pick_swaps": {k: list(v) for k, v in PICK_SWAPS.items()},
        "no_entrance": dict(NO_ENTRANCE),
    }


def selection(state):
    """The library map's selection with this build's replacements applied."""
    from saearth.generate.poi_selection import swap_picks

    if not PICK_SWAPS:
        return state.selection
    return swap_picks(state.selection, {k: tuple(v) for k, v in PICK_SWAPS.items()})


def picks(map_entry, services=None):
    """Every pick of the library map (hand choices applied, and this build's
    replacements of picks that cannot get an entrance), or (), note."""
    if map_entry is None:
        return (), "no library map for the recipe: no service picks"
    try:
        state = service_state(map_entry)
    except EngineError as exc:
        return (), f"no service picks ({exc.message if hasattr(exc, 'message') else exc})"
    every = []
    for sel in selection(state).services:
        for p in sel.picks:
            bid = PICK_BUILDINGS.get(p.id)
            if bid is not None and p.candidate is not None:
                p = dataclasses.replace(p, candidate=dataclasses.replace(p.candidate, building=bid))
            every.append(p)
    kinds, refused = garage_kinds(every)
    gone = {pid for pid, _ in refused}
    out = [
        dataclasses.replace(p, variant=kinds[p.id]) if p.id in kinds else p
        for p in every
        if p.id not in gone and (services is None or p.service in services)
    ]
    return tuple(out), f"{len(out)} service picks from {map_entry.map_id}"


def garage_kinds(found):  # type: ignore[no-untyped-def]
    """(pick ID -> kind, refused (pick ID, why)) of the garage services with kinds (the
    mod garages: TransFender, Loco Low Co, Wheel Arch Angels), in pick order, within
    what the stock mod-shop script serves (``shop_doors.assign_garage_kinds``). A
    refused pick takes no part in the build; ``garage_kind_problems`` names it."""
    from saearth.generate.shop_doors import assign_garage_kinds, load_door_table
    from saearth.scm.modshops import SITES_BY_TYPE

    return assign_garage_kinds(found, load_door_table(), SITES_BY_TYPE)


def garage_kind_problems(map_entry) -> list[str]:  # type: ignore[no-untyped-def]
    """Plain sentences for the mod garages the build leaves out (too many of a kind for
    the stock mod-shop script, or more than its sites), from the map's selection and the
    door table alone (``runner.check``)."""
    if map_entry is None:
        return []
    try:
        state = service_state(map_entry)
    except EngineError:
        return []
    every = [p for sel in state.selection.services for p in sel.picks]
    _, refused = garage_kinds(every)
    return [f"{pid} is left out: {why}." for pid, why in refused]


def door_finder(map_entry, buildings, road_graph, fronts=None, meshes=None):
    """The build's door finder (``restarts.DoorFinder``): on the build's footprints
    and roads with its decided fronts (the facades' fronts and the sign fronts) and,
    once the walls are drawn (``meshes``), the door bays of the shopping centres and
    the posts of their covered walks. Every pick of the map claims its door bay in pick
    order, so each stage that asks (the business boards, the shop doors, the restart
    points) finds a pick at the same bay."""
    from saearth.generate.restarts import DoorFinder

    canopies = getattr(meshes, "canopies", ()) if meshes is not None else ()
    finder = DoorFinder(
        list(buildings or ()),
        road_graph,
        fronts,
        getattr(meshes, "unit_doors", ()) if meshes is not None else (),
        [p for run in canopies for p in run.posts],
    )
    if finder.unit_doors:
        finder.claim(picks(map_entry)[0])
    return finder


def pick_unit_doors(map_entry, buildings, road_graph, fronts, meshes):
    """Pick id -> the drawn door bay its door stands at, for the picks in a shopping
    centre's row of shop units (``door_finder``)."""
    finder = door_finder(map_entry, buildings, road_graph, fronts, meshes)
    if not finder.unit_doors:
        return {}
    out = {}
    for p in picks(map_entry)[0]:
        u = finder.unit_door(p)
        if u is not None:
            out[p.id] = u
    return out


def settle_entrances(map_entry, install, buildings, road_graph, wanted, fronts=None):
    """Find which picks of the door services ``wanted`` (``"all"``: every one) cannot
    get an entrance on the build's footprints and roads, and the next-ranked candidate
    of the same service that can take each one's place (owner, 2026-11-29 and
    2026-12-02: a game shop goes only where the player can walk in). Fills
    ``PICK_SWAPS`` and ``NO_ENTRANCE``; returns (replacements, note).

    The test is the shop doors' own (``shop_doors.entrance_spot``) plus the interior
    being kept in the map. A replacement must stand in a walled building the build
    draws: no building is generated for it at this stage. A pick made by hand is never
    replaced, only reported.

    ``fronts``: the build's decided fronts (``restarts.DoorFinder``). The walls are not
    drawn yet, so a pick in a row of shop units is tested at the point of the front
    wall nearest it; its marker later stands at the drawn door bay nearest that
    (at most half a unit along the same wall)."""
    from saearth.build.glue import stock as gstock
    from saearth.generate.poi_selection import replace_unenterable
    from saearth.generate.restarts import DoorFinder
    from saearth.generate.shop_doors import (
        claim_entrances,
        clash_why,
        door_clash,
        entrance_spot,
        load_door_table,
        taken_doors,
    )

    PICK_SWAPS.clear()
    NO_ENTRANCE.clear()
    if map_entry is None or not wanted:
        return (), "entrances: no door services"
    try:
        state = service_state(map_entry)
    except EngineError:
        return (), "entrances: no service picks"
    table = load_door_table()
    stock_lines = gstock.filtered_stock_lines(Path(install), False, set(), ())
    links, _count, _where = kept_interior_markers(install, stock_lines)
    finder = DoorFinder(list(buildings), road_graph, fronts)
    drawn = {b.id for b in buildings}
    original = {p.id for sel in state.selection.services for p in sel.picks}
    door_services = sorted(
        {d.service for d in table.doors if "all" in wanted or d.service in wanted}
    )

    def own_building(p):
        bid = PICK_BUILDINGS.get(p.id)
        if bid is not None and p.candidate is not None:
            p = dataclasses.replace(p, candidate=dataclasses.replace(p.candidate, building=bid))
        return p

    def gets_door(p):
        rule = table.door_for(p.service, p.variant)
        return p.service in door_services and rule is not None and rule.marker in links

    # The picks' doors in the services' priority order (the selection's order): a pick
    # whose door would stand on an earlier one's gets none (``claim_entrances``) and
    # gives way to the next-ranked candidate of its service like any other.
    claims = claim_entrances(
        finder,
        [own_building(p) for sel in state.selection.services for p in sel.picks],
        gets_door,
    )
    taken = taken_doors(claims)

    def why_not(p):
        rule = table.door_for(p.service, p.variant)
        if rule is None:
            return None  # no door is made for it: nothing to replace
        if rule.marker not in links:
            return f"interior {rule.marker} is not kept in this map"
        p = own_building(p)
        if p.id in claims:
            spot, why, note = claims[p.id]
        else:
            # A candidate tried in a failed pick's place: clear of every door claimed.
            spot, why, note = entrance_spot(finder, p)
            clash = door_clash(spot, taken) if spot is not None else None
            if clash is not None:
                spot, why = None, clash_why(*clash)
        if spot is None:
            return why or note or "no door"
        if p.id not in original and spot.found.building not in drawn:
            return "not in a building the build draws"
        return None

    _sel, found = replace_unenterable(state.selection, why_not, door_services)
    for r in found:
        if r.new is not None and r.new.candidate is not None:
            PICK_SWAPS[r.old.id] = [r.new.candidate.id, r.why]
        else:
            NO_ENTRANCE[r.old.id] = entrance_line(r)
    by_service: dict = {}
    for r in found:
        n = by_service.setdefault(r.old.service, [0, 0, 0])
        n[0 if r.new is not None else (1 if r.by_hand else 2)] += 1
    head = (
        f"{len(found)} picks cannot get an entrance ("
        + ", ".join(
            f"{sid} {a} replaced, {b} kept by hand, {c} with no candidate left"
            for sid, (a, b, c) in sorted(by_service.items())
        )
        + ")"
    )
    return found, "entrances: " + "; ".join([head, *(entrance_line(r) for r in found)])


def entrance_line(r) -> str:
    """One build-log line for a pick without an entrance (``settle_entrances``)."""
    if r.new is not None:
        return f"{r.old.id} ({r.why}) is replaced by {r.new.id} at {r.new.x:.0f},{r.new.y:.0f}"
    if r.by_hand:
        return (
            f"{r.old.id} ({r.why}) was picked by hand: kept, without an entrance and "
            "without the game shop's front"
        )
    return (
        f"{r.old.id} ({r.why}): no other candidate of {r.old.service} gets an entrance, "
        "kept without one and without the game shop's front"
    )


def restart_plan(
    map_entry, buildings, road_graph, ground, start_ground, solids=None, fronts=None, meshes=None
):
    """(plan, note) with the build's footprints and roads; ``solids`` (a
    ``clearance.SolidIndex``): the drawn solid things the points keep clear of;
    ``fronts`` and ``meshes``: the build's decided fronts and drawn buildings
    (``door_finder``)."""
    found, note = picks(map_entry, {HOSPITAL_SERVICE, POLICE_SERVICE})
    plan = plan_restarts(
        found,
        buildings or (),
        road_graph,
        ground,
        start_ground,
        solids=solids,
        finder=door_finder(map_entry, buildings, road_graph, fronts, meshes),
    )
    parts = [note]
    for kind, sites in (("hospital", plan.hospitals), ("police", plan.police)):
        parts.append(
            f"{len(sites)} {kind} restart points ("
            + ", ".join(f"{s.how} {s.x:.0f},{s.y:.0f} h{s.heading_deg:.0f}" for s in sites)
            + ")"
        )
    parts += list(plan.notes)
    return plan, "restarts: " + "; ".join(parts)


def restart_places(plan) -> list[str]:
    """Teleport places at the restart points (standing on them, facing the street)."""
    lines = []
    for kind, sites in (("hospital", plan.hospitals), ("police", plan.police)):
        for k, s in enumerate(sites):
            if s.how != "start":
                lines.append(f"{kind}_{k} {s.x:.1f} {s.y:.1f} ground {s.heading_deg:.0f}")
    return lines


def restart_shots(plan) -> list[str]:
    """Kill (hospital) and arrest (police) 40 m to the side of each restart point (the
    command logs where the player comes back and takes a picture there), then a camera
    looking back at the point from the street, and once half-way between the first two
    points. No report lines: those go into the owner's reports file."""
    lines: list[str] = []
    for kind, sites, cmd in (
        ("hospital", plan.hospitals, "kill"),
        ("police", plan.police, "arrest"),
    ):
        real = [s for s in sites if s.how != "start"]
        for k, s in enumerate(real):
            h = math.radians(s.heading_deg)
            ux, uy = -math.sin(h), math.cos(h)
            # 40 m along the street (to the side of the door), on the ground.
            px, py = s.x + uy * 40.0, s.y - ux * 40.0
            name = f"{kind}{k}"
            # A camera out towards the street looking back at the point and the door.
            ex, ey = s.x + ux * 12.0, s.y + uy * 12.0
            lines += [
                f"hold {name}_before {px:.1f} {py:.1f} ground 3",
                f"{cmd} {name} 14",
                f"{name}_lookback {ex:.1f} {ey:.1f} {s.z + 4.0:.1f} "
                f"{s.x - ux * 4.0:.1f} {s.y - uy * 4.0:.1f} {s.z + 2.0:.1f}",
                "control 1",
            ]
        if len(real) >= 2:
            a, b = real[0], real[1]
            mx, my = (a.x + b.x) / 2, (a.y + b.y) / 2
            lines += [
                f"hold {kind}_mid_before {mx:.1f} {my:.1f} ground 3",
                f"{cmd} {kind}_mid 14",
            ]
    return lines


# ---- Shop doors and garages (docs/spikes/20-shop-doors.md) ---------------------------


def kept_interior_markers(install, stock_lines):
    """(names an exterior door can link to, number of markers already in use, interior
    marker position by name) from the stock placement files the map keeps."""
    from saearth.writers.ipl import IplEnex, parse_ipl

    names, count, where = set(), 0, {}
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
                count += 1
                if not e.flags & 4:
                    names.add(e.name.upper())
                    where.setdefault(e.name.upper(), (e.x, e.y, e.z))
    return names, count, where


def kept_interior_areas(install, stock_lines, names):
    """{marker name: interior area} of the interior markers ``names`` in the stock
    placement files the map keeps (the area the marker stands in, its enex interior
    number); names not found are left out."""
    from saearth.writers.ipl import IplEnex, parse_ipl

    wanted = {n.upper() for n in names}
    out = {}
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
            if not isinstance(e, IplEnex) or e.flags & 4 or e.target_interior <= 0:
                continue
            if e.name.upper() in wanted:
                out.setdefault(e.name.upper(), int(e.target_interior))
    return out


def _ide_names(install, stock_lines):
    names = set()
    for line in [*stock_lines, "IDE DATA\\DEFAULT.IDE", "IDE DATA\\PEDS.IDE"]:
        parts = line.split(None, 1)
        if len(parts) != 2 or parts[0].upper() != "IDE":
            continue
        path = Path(install) / parts[1].strip().replace("\\", "/")
        if not path.is_file():
            continue
        for raw in path.read_text(encoding="latin-1").splitlines():
            f = [x.strip() for x in raw.split(",")]
            if len(f) >= 2 and f[0].isdigit():
                names.add(f[1].upper())
    return names


def _ped_ids(install):
    out = {}
    for raw in (Path(install) / "data" / "peds.ide").read_text(encoding="latin-1").splitlines():
        f = [x.strip() for x in raw.split(",")]
        if len(f) >= 2 and f[0].isdigit():
            out[f[1].upper()] = int(f[0])
    return out


def resolve_shop_table(install, table, markers_used, stock_lines, blips, globals_on):
    """(StockTables, ShopTable, notes): the door table's names resolved against the
    user's own main.scm header, peds.ide and kept IDE files."""
    from saearth.scm.minimal import StockTables
    from saearth.scm.shops import ShopEntry, ShopTable
    from saearth.scm.stock import read_header

    header = read_header(Path(install) / "data" / "script" / "main.scm")
    differs = table.expect.check(
        [n for n, _ in header.streamed], len(header.model_names), header.global_space
    )
    if differs:
        # Not the script the table's offsets were read from: no shop scripts.
        return (
            None,
            None,
            ["main.scm is not the expected stock script, no shops: " + "; ".join(differs)],
        )
    scripts = {n.upper(): i for i, (n, _) in enumerate(header.streamed)}
    table_models = {n.upper(): i for i, n in enumerate(header.model_names) if n}
    peds = _ped_ids(install)
    defined = _ide_names(install, stock_lines)
    notes, entries = [], []
    for rule in table.shops:
        if not set(rule.markers) & markers_used:
            continue
        missing = [s for s in rule.stream if s.upper() not in scripts]
        if missing:
            notes.append(f"shop {','.join(rule.markers)}: scripts {missing} not in main.scm")
            continue
        models = []
        bad = []
        for m in rule.models:
            if m.upper() in peds:
                models.append(peds[m.upper()])
            elif m.upper() in table_models:
                models.append(-table_models[m.upper()])
                if m.upper() not in defined:
                    bad.append(m)
            else:
                bad.append(m)
        if bad:
            notes.append(f"shop {','.join(rule.markers)}: models not defined in this map {bad}")
            continue
        entries.append(
            ShopEntry(
                names=rule.markers,
                stream=tuple(scripts[s.upper()] for s in rule.stream),
                start=tuple((scripts[s.upper()], args) for s, args in rule.start),
                anims=rule.anims,
                models=tuple(models),
                sets=rule.sets,
                area=rule.area,
                load_shop=rule.load_shop,
            )
        )
    stock = StockTables(tuple(header.model_names), tuple(header.streamed))
    shop_table = ShopTable(tuple(entries), tuple(table.globals) if globals_on else (), tuple(blips))
    notes.append(
        f"script: {len(entries)} shop entries, {len(header.streamed)} streamed scripts and "
        f"{len(header.model_names)} model names taken from the user's main.scm"
    )
    return stock, shop_table, notes


def plan_shops(
    map_entry,
    install,
    stock_lines,
    built,
    road_graph,
    ground,
    wanted,
    garages_on,
    skip=(),
    fronts=None,
    meshes=None,
    zone_plan=None,
):
    """(doors, garages, table, notes) for the picks of the wanted services. ``fronts``
    and ``meshes``: the build's decided fronts and drawn buildings (``door_finder``);
    ``zone_plan``: its districts, for a door table that spreads shop variants by
    district (``shop_doors.spread_variants``)."""
    from saearth.generate.shop_doors import load_door_table, plan_garages, plan_shop_doors

    table = load_door_table()
    found, note = picks(map_entry)
    links, reserved, inside = kept_interior_markers(install, stock_lines)
    notes = [note, f"{reserved} stock door markers kept, {len(links)} interiors to link to"]
    finder = door_finder(map_entry, built, road_graph, fronts, meshes)
    doors, door_notes = plan_shop_doors(
        found,
        built or (),
        road_graph,
        ground,
        table,
        links,
        services=None if "all" in wanted else wanted,
        reserved=reserved,
        finder=finder,
        district_of=district_lookup(zone_plan),
    )
    notes += list(door_notes)
    garages = ()
    if garages_on:
        rest = [p for p in found if p.id not in set(skip)]
        garages, g_notes = plan_garages(rest, built or (), road_graph, ground, table, finder=finder)
        notes += list(g_notes)
    return doors, garages, table, notes, inside


def district_lookup(zone_plan):
    """(x, y) -> the district ID of the smallest zone box holding the map point (the
    game's own rule), or None; None without a zone plan."""
    if zone_plan is None:
        return None
    boxes = sorted(((z.x2 - z.x1) * (z.y2 - z.y1), z.id, z) for z in zone_plan.zones)

    def find(x, y):
        for _, _, z in boxes:
            if z.x1 <= x <= z.x2 and z.y1 <= y <= z.y2:
                return z.district
        return None

    return find


def write_shop_ipl(doors, garages, path):
    from saearth.generate.shop_doors import MARKER_SIZE_M
    from saearth.writers.ipl import EnexFlags, IplEnex, IplGarage, write_ipl

    entries = []
    for d in doors:
        entries.append(
            IplEnex(
                d.x,
                d.y,
                d.z,
                0.0,
                MARKER_SIZE_M,
                MARKER_SIZE_M,
                8.0,
                d.exit_x,
                d.exit_y,
                d.exit_z,
                d.heading_deg,
                0,
                int(EnexFlags.CREATE_LINKED_PAIR),
                d.marker,
                0,
                2,
                0,
                24,
            )
        )
    names = [g.name.lower() for g in garages]
    if len(set(names)) != len(names):
        # The game finds a garage by its name (the first match): one name, one garage.
        raise ValueError(f"two garages share a name: {sorted(names)}")
    for g in garages:
        entries.append(IplGarage(*g.corner, *g.front, *g.back, 1, g.written_type, g.name))
    write_ipl(entries, path)


def shop_places(doors, garages) -> list[str]:
    """Teleport places in front of each door and garage, facing it. A garage's place is
    its apron: ``clearance.APRON_M`` out from the middle of its door, facing the door
    (the middle of the door itself is under the door's header, and the plugin puts a
    ``ground`` place on the first thing drawn there: the roof)."""
    from saearth.generate import clearance

    lines = []
    for k, d in enumerate(doors):
        face = (d.heading_deg + 180) % 360
        lines.append(f"{d.service}_{k} {d.exit_x:.1f} {d.exit_y:.1f} ground {face:.0f}")
    for k, g in enumerate(garages):
        box = clearance.garage_solid(
            "garage", g.name, clearance.box_corners(g.corner, g.front, g.back)
        )
        out = clearance.apron(box)
        if out is None:
            x = (g.corner[0] + g.front[0]) / 2
            y = (g.corner[1] + g.front[1]) / 2
            lines.append(f"{g.service}_{k} {x:.1f} {y:.1f} ground")
            continue
        x, y, ux, uy = out
        face = math.degrees(math.atan2(ux, -uy)) % 360.0  # towards the door (-u)
        lines.append(f"{g.service}_{k} {x:.1f} {y:.1f} ground {face:.0f}")
    return lines


def shop_shots(
    doors, garages, inside=None, services_order=("ammu_nation", "burger_shot")
) -> list[str]:
    """Walk-in tests: a picture of the door from the street, step into the marker, log
    the script state inside, stand on the shop's counter spot, press the select key
    twice, log money and weapons, close the menu, step into the interior's door marker
    and log where the player comes out. The first door of each listed service."""
    inside = inside or {}
    # The shot runner parks the script threads unless told not to; here they must run.
    lines = ["keepscripts", "money 5000"]
    for service in services_order:
        mine = [d for d in doors if d.service == service]
        if not mine:
            continue
        d = mine[0]
        tag = service.split("_")[0]
        h = math.radians(d.heading_deg)
        ux, uy = -math.sin(h), math.cos(h)
        cx, cy = d.exit_x + ux * 6.0, d.exit_y + uy * 6.0
        lines += [
            f"hold {tag}_outside {d.exit_x:.1f} {d.exit_y:.1f} ground 2",
            f"{tag}_door {cx:.1f} {cy:.1f} {d.z + 3.0:.1f} {d.x:.1f} {d.y:.1f} {d.z + 1.0:.1f}",
            "control 1",
            f"hold {tag}_enter {d.x:.1f} {d.y:.1f} ground 8",
            f"scripts {tag}_inside picture",
            "wait 3000",
            f"counter {tag}_counter 4",
            f"scripts {tag}_menu picture",
            "key space 300",
            "wait 2000",
            f"scripts {tag}_choice picture",
            "key space 300",
            "wait 2500",
            f"scripts {tag}_bought picture",
            "key enter 300",
            "wait 1500",
            "key enter 300",
            "wait 1500",
            f"scripts {tag}_closed",
        ]
        if d.marker in inside:
            ix, iy, iz = inside[d.marker]
            lines += [
                "control 1",
                f"hold {tag}_leave {ix:.2f} {iy:.2f} {iz + 0.6:.2f} 6",
                f"scripts {tag}_out picture",
            ]
    return lines


def spray_shots(garages, placed=()) -> list[str]:
    """The first garage: a car with two stars on the street in front of it, driven in
    under its own power along the approach to the middle of the box, left alone while
    the door closes and opens, then driven back out to the street; the cars near it are
    logged before and after, and a camera across the street takes the garage."""
    lines = ["keepscripts", "money 5000"]
    for k, g in enumerate(garages[:1]):
        cx = (g.front[0] + g.back[0]) / 2
        cy = (g.front[1] + g.back[1]) / 2
        stand = next((p for p in placed if p.pick_id == g.pick_id), None)
        if stand is not None:
            (ex, ey), _ = stand.approach
            h = math.radians(stand.heading_deg)
            ux, uy = -math.sin(h), math.cos(h)
            ax, ay = ex + ux * 2.0, ey + uy * 2.0  # on the carriageway, in front
            mx, my = ex - ux * 1.0, ey - uy * 1.0  # just off the road, lined up
        else:
            sx, sy = (g.corner[0] + g.front[0]) / 2, (g.corner[1] + g.front[1]) / 2
            dx, dy = sx - cx, sy - cy
            n = math.hypot(dx, dy) or 1.0
            ux, uy = dx / n, dy / n
            ax, ay = cx + ux * 14.0, cy + uy * 14.0
            mx, my = cx + ux * 9.0, cy + uy * 9.0
        vx, vy = ax + ux * 14.0 - uy * 6.0, ay + uy * 14.0 + ux * 6.0
        lines += [
            f"cars spray{k}_traffic_before 80 {cx:.1f} {cy:.1f}",
            f"spray{k}_view {vx:.1f} {vy:.1f} {g.corner[2] + 7.0:.1f} "
            f"{cx:.1f} {cy:.1f} {g.corner[2] + 2.0:.1f} 3000",
            f"hold spray{k}_street {ax:.1f} {ay:.1f} ground 2",
            "vehicle 400",
            f"hold spray{k}_ready {ax:.1f} {ay:.1f} ground 2",
            "wanted 2",
            "control 1",
            f"drive spray{k}_in 4 {ax:.1f} {ay:.1f} {mx:.1f} {my:.1f} {cx:.1f} {cy:.1f}",
            # Follow-camera pictures only: a fixed-camera shot moves the player.
            "wait 2500",
            f"scripts spray{k}_inside picture",
            "wait 9000",
            f"scripts spray{k}_after picture",
            "control 1",
            f"drive spray{k}_out 4 {cx:.1f} {cy:.1f} {mx:.1f} {my:.1f} {ax:.1f} {ay:.1f}",
            f"scripts spray{k}_out picture",
            "leave",
            "wait 20000",
            f"cars spray{k}_traffic_after 80 {cx:.1f} {cy:.1f}",
            f"spray{k}_view_after {vx:.1f} {vy:.1f} {g.corner[2] + 7.0:.1f} "
            f"{cx:.1f} {cy:.1f} {g.corner[2] + 2.0:.1f} 3000",
        ]
    return lines


def shop_tour_shots(doors, inside) -> list[str]:
    """One door per marker name: walk in, log the scripts, stand on the counter spot
    when the shop script has one (picture of the menu), close the menu with the quit
    key twice and log whether the player has control again (no control forced), walk
    out through the interior's own door and log where the player is. Then a second
    door of a marker with several doors (in, out: back at that door's exit), and a
    death and an arrest with a shop menu open (the scripts must end, control return)."""
    lines = ["keepscripts", "money 5000", "control 1"]
    seen: dict[str, object] = {}
    for d in doors:
        if d.marker in seen:
            continue
        seen[d.marker] = d
        tag = d.marker.lower()
        lines += [
            f"hold tour_{tag}_enter {d.x:.1f} {d.y:.1f} ground 6",
            f"scripts tour_{tag}_inside picture",
            "wait 2000",
            f"counter tour_{tag}_counter 3",
            f"scripts tour_{tag}_menu picture",
            "key enter 300",
            "wait 1500",
            "key enter 300",
            "wait 2000",
            f"scripts tour_{tag}_closed",
        ]
        if d.marker in inside:
            ix, iy, iz = inside[d.marker]
            lines += [
                f"hold tour_{tag}_leave {ix:.2f} {iy:.2f} {iz + 0.6:.2f} 6",
                f"scripts tour_{tag}_out",
                "control 1",
            ]
    # A second door into an interior already used: leaving must come out at this door.
    for marker, first in seen.items():
        others = [d for d in doors if d.marker == marker and d is not first]
        if others and marker in inside:
            d = others[0]
            ix, iy, iz = inside[marker]
            tag = marker.lower()
            lines += [
                f"hold tour2_{tag}_enter {d.x:.1f} {d.y:.1f} ground 6",
                f"scripts tour2_{tag}_inside",
                "wait 2000",
                f"hold tour2_{tag}_leave {ix:.2f} {iy:.2f} {iz + 0.6:.2f} 6",
                f"scripts tour2_{tag}_out picture",
                "control 1",
            ]
            break
    # Wasted and busted with a shop menu open.
    for cmd, marker in (("kill", "AMMUN1"), ("arrest", "FDBURG")):
        d = seen.get(marker)
        if d is None:
            continue
        tag = marker.lower()
        lines += [
            f"hold menu{cmd}_{tag}_enter {d.x:.1f} {d.y:.1f} ground 6",
            "wait 2000",
            f"counter menu{cmd}_{tag}_counter 3",
            f"scripts menu{cmd}_{tag}_menu",
            f"{cmd} menu{cmd}_{tag} 14",
            "wait 3000",
            f"scripts menu{cmd}_{tag}_after picture",
            "control 1",
        ]
    return lines


# ---- Stock Pay 'n' Spray buildings standing in at the picks --------------------------


def _stock_grge(install, name):
    """The stock garage line named ``name`` (8 numbers) from the install's text IPLs."""
    for path in sorted((Path(install) / "data" / "maps").rglob("*")):
        if path.suffix.lower() != ".ipl":
            continue
        section = None
        for raw in path.read_text(encoding="latin-1").splitlines():
            line = raw.strip()
            low = line.lower()
            if low in ("grge", "end") or (section is None and low and "," not in low):
                section = low if low != "end" else None
                continue
            if section == "grge":
                f = [v.strip() for v in line.split(",")]
                if len(f) == 11 and f[10].lower() == name.lower():
                    return tuple(float(v) for v in f[:8])
    return None


def _stock_ids(install, names):
    """Stock model id by name (lower case) from the install's map IDE files."""
    wanted = {n.lower() for n in names}
    out = {}
    for path in sorted((Path(install) / "data" / "maps").rglob("*")):
        if path.suffix.lower() != ".ide":
            continue
        for raw in path.read_text(encoding="latin-1").splitlines():
            f = [v.strip() for v in raw.split(",")]
            if len(f) >= 2 and f[0].isdigit() and f[1].lower() in wanted:
                out[f[1].lower()] = int(f[0])
    return out


def load_spray_set(install, library, rule, stops=()):
    """(StockGarageSet, catalog, note) for a garage rule with ``stock=``, read from the
    user's own install: the stock garage box, the stock placements of the named models
    (the binary placement files in gta3.img) nearest to it, their collision boxes; the
    rule's ``swap`` models drawn in their places. ``stops``: stock stop points (the mod
    shop's, ``scm.modshops.stock_stops``); the one inside the box is the set's stop."""
    import struct

    from saearth.catalog.build import ensure_index
    from saearth.catalog.index import Catalog
    from saearth.catalog.sources import ImgArchive
    from saearth.generate.spray_garages import StockGarageSet
    from saearth.writers.ipl import heading_from_quaternion

    box = _stock_grge(install, rule.stock)
    if box is None:
        return None, None, f"stock garage {rule.stock} not found in the install"
    ids = _stock_ids(install, rule.models)
    missing = [m for m in rule.models if m.lower() not in ids]
    if missing:
        return None, None, f"stock garage models {missing} not defined in the install"
    by_id = {v: k for k, v in ids.items()}
    cx, cy = (box[0] + box[5] + box[3] - box[0]) / 2, (box[1] + box[6] + box[4] - box[1]) / 2
    best = {}
    with ImgArchive(Path(install) / "models" / "gta3.img") as img:
        for name in sorted(img.by_name):
            if not name.endswith(".ipl"):
                continue
            data = img.read(img.by_name[name])
            if data[:4] != b"bnry":
                continue
            count = struct.unpack_from("<i", data, 4)[0]
            offset = struct.unpack_from("<i", data, 0x1C)[0]
            for k in range(count):
                x, y, z, qx, qy, qz, qw, mid, _, _ = struct.unpack_from(
                    "<7f3i", data, offset + 40 * k
                )
                if mid not in by_id:
                    continue
                d = math.hypot(x - cx, y - cy)
                key = by_id[mid]
                if d < 30.0 and (key not in best or d < best[key][0]):
                    best[key] = (d, x, y, z, heading_from_quaternion(qx, qy, qz, qw))
    if len(best) != len(rule.models):
        return None, None, f"stock placements of {sorted(set(ids) - set(best))} not found"
    catalog_dir = Path(library) / "catalog"
    ensure_index(Path(install), catalog_dir)
    cat = Catalog.load(catalog_dir)
    placements, bboxes = [], {}
    for m in rule.models:
        _, x, y, z, h = best[m.lower()]
        placements.append((m, x, y, z, h))
        rec = cat.get(m.lower())
        if rec is None:
            return None, None, f"stock model {m} is not in the catalogue"
        bboxes[m] = rec["col"]["bbox"]
    stock = StockGarageSet.from_placements(box, placements, bboxes, rule.door, stops)
    if rule.swap:
        missing = [new for _, new in rule.swap if cat.get(new.lower()) is None]
        if missing:
            return None, None, f"stock models {missing} are not in the catalogue"
        stock = stock.renamed(rule.swap)
    # What the drawn models paint (a set that draws its kind's sign takes no second one).
    drawn = []
    for sm in stock.models:
        rec = cat.get(sm.name.lower()) or {}
        for t in (rec.get("dff") or {}).get("textures") or ():
            if str(t).lower() not in drawn:
                drawn.append(str(t).lower())
    stock = dataclasses.replace(
        stock, textures=tuple(drawn), roof_front=_roof_front(install, cat, stock, rule)
    )
    note = (
        f"stock garage {rule.stock}{'/' + rule.variant if rule.variant else ''}: "
        f"{len(placements)} models, box {stock.door_width:.1f} m wide, footprint "
        f"{stock.footprint}" + (f", stop point {stock.stop}" if stock.stop else "")
    )
    return stock, cat, note


def _roof_front(install, cat, stock, rule):  # type: ignore[no-untyped-def]
    """The front edge of a set's roof over its door (``spray_garages.roof_front_edge``),
    measured on its drawn models' triangles in the user's own archive; None when they
    cannot be read."""
    import numpy as np

    from saearth.build.glue.bizfronts import _stock_mesh
    from saearth.catalog.sources import ImgArchive
    from saearth.generate.spray_garages import roof_front_edge

    door = (rule.placed_door or "").lower()
    points = []
    with ImgArchive(Path(install) / "models" / "gta3.img") as img:
        for sm in stock.models:
            if sm.name.lower() == door:
                continue
            got = _stock_mesh(img, cat, sm.name)
            if got is None:
                return None
            pos = np.asarray(got[0], dtype=np.float64)
            c, s = math.cos(math.radians(sm.heading_deg)), math.sin(math.radians(sm.heading_deg))
            points.append(
                np.column_stack(
                    [
                        sm.x + pos[:, 0] * c - pos[:, 1] * s,
                        sm.y + pos[:, 0] * s + pos[:, 1] * c,
                        sm.z + pos[:, 2],
                    ]
                )
            )
    if not points:
        return None
    return roof_front_edge(np.vstack(points), stock.door_width / 2.0)


def load_garage_sets(install, library):  # type: ignore[no-untyped-def]
    """([(garage line, set, catalog)], notes): the stock set of every garage line with
    ``stock=`` (the Pay 'n' Spray's, the mod garages' kinds), in table order; a line
    whose set cannot be read is left out (its picks get a bay or a box) and the note
    says why. The mod garages' sets carry the stock stop point of their stock box, read
    from the user's own mod-shop script (``scm.modshops.stock_stops``)."""
    from saearth.generate.shop_doors import load_door_table
    from saearth.scm import modshops

    out, notes = [], []
    stops = None
    for rule in load_door_table().garages:
        if rule.stock is None:
            continue
        found = ()
        if rule.garage_type in modshops.SITES_BY_TYPE:
            if stops is None:
                try:
                    stops = modshops.stock_stops(modshops.installed_script(install)[1])
                except (modshops.ModShopError, OSError, KeyError, ValueError) as exc:
                    stops = []
                    notes.append(f"mod garages: no stock stop points ({exc})")
            found = tuple(stops)
        st, cat, note = load_spray_set(install, library, rule, found)
        notes.append(note)
        if st is not None:
            out.append((rule, st, cat))
    return out, notes


def sets_by_pick(found, garage_sets):  # type: ignore[no-untyped-def]
    """Pick ID -> (set, garage line) for the picks whose garage line has a set: the line
    of the pick's service and kind (``DoorTable.garage_for``)."""
    from saearth.generate.shop_doors import load_door_table

    table = load_door_table()
    by_rule = {(r.service, r.variant): (st, r) for r, st, _ in garage_sets}
    out = {}
    for p in found:
        rule = table.garage_for(p.service, p.variant)
        if rule is not None and (rule.service, rule.variant) in by_rule:
            out[p.id] = by_rule[(rule.service, rule.variant)]
    return out


def set_label(g) -> str:  # type: ignore[no-untyped-def]
    """What stands in a stand-in garage's place, in words (the building findings)."""
    rule = getattr(g, "rule", None)
    if rule is None or rule.service == "pay_n_spray":
        return "the stock Pay 'n' Spray"
    return f"the stock mod garage ({rule.label or rule.variant or rule.service})"


def _spec(real, spacing, origin):  # type: ignore[no-untyped-def]
    from saearth.generate._roadgrade import GridSpec

    rows, cols = real.shape
    return GridSpec(float(spacing), float(origin[0]), float(origin[1]), rows, cols)


def steep_sprays(real, placed, spacing, origin):  # type: ignore[no-untyped-def]
    """(placements kept, (pick ID, reason) of those on ground too steep to level)."""
    from saearth.generate.spray_garages import too_steep

    return too_steep(real, _spec(real, spacing, origin), placed)


def level_spray_pads(real, placed, road_graph, spacing, origin):  # type: ignore[no-untyped-def]
    """The ground under each garage and in front of its door set to its floor by whole
    terrain cells (``spray_garages.level_pads``), raised or lowered, in place; nodes
    near a carriageway are left alone. Returns the ``SprayPads``."""
    import numpy as np

    from saearth.generate import buildings as gb
    from saearth.generate.spray_garages import level_pads

    lanes = gb._carriageways(road_graph)
    wide = (lanes[0], lanes[1], lanes[2] + 5.5)

    def keep(points):  # type: ignore[no-untyped-def]
        return np.array(
            [gb.off_carriageways(q[None, :], wide).shape[0] == 0 for q in points], dtype=bool
        )

    return level_pads(real, _spec(real, spacing, origin), placed, keep)


def door_step_items(real, placed, spacing, origin):  # type: ignore[no-untyped-def]
    """(pick ID, building, x, y, step metres) of each garage a car cannot drive into:
    its floor and the ground in front of its door differ by more than
    ``spray_garages.DOOR_STEP_MAX_M`` on the finished ground."""
    from saearth.generate.spray_garages import door_steps

    if real is None or not placed:
        return ()
    return tuple(
        (g.pick_id, g.building, g.x, g.y, step)
        for g, step in door_steps(real, _spec(real, spacing, origin), placed)
    )


def spray_keep_edges(placed):
    """The approach and the garage as keep-out edges (props, parked cars)."""
    from saearth.generate import airfield as gair

    return tuple(
        gair._keep_edge(f"spray:{g.pick_id}", "garage", g.approach, g.approach_width + 2.0)
        for g in placed
    )


def spray_obstacles(placed, step_m=3.0):
    """(x, y, radius) circles along each approach and garage (parked vehicles)."""
    out = []
    for g in placed:
        (ax, ay), (bx, by) = g.approach
        length = math.hypot(bx - ax, by - ay)
        n = max(int(length / step_m), 1)
        for k in range(n + 1):
            t = k / n
            out.append((ax + (bx - ax) * t, ay + (by - ay) * t, g.approach_width / 2 + 1.0))
    return out


def write_spray_models(stock, cat, install, placed, models, col, first_id, datum, rule):
    """IDE lines, loose model files and collision (from the user's own gta3.img, into
    the build folder only) and the placements of the stand-in garages; plus a
    ``GaragePlan`` per garage for its box (game heights). A placement that carries its
    own set and garage line (``SprayPlacement.stock``, ``.rule``: the mod garages'
    kinds) uses them; ``stock`` and ``rule`` are the rest's. Each model is defined
    once, whichever sets use it."""
    from rwfury import Col

    from saearth.catalog.sources import ImgArchive
    from saearth.generate.shop_doors import GaragePlan
    from saearth.writers.ipl import IplInst, quaternion_from_heading

    ide_lines, insts, boxes = [], [], []
    ids = {}
    names = []
    for g in placed:
        for sm in (g.stock or stock).models:
            if sm.name.lower() not in {n.lower() for n in names}:
                names.append(sm.name)
    with ImgArchive(Path(install) / "models" / "gta3.img") as img:
        for k, m in enumerate(names):
            rec = cat.get(m.lower())
            mid = first_id + k
            ids[m.lower()] = (mid, rec["name"])
            (models / f"{rec['name']}.dff").write_bytes(
                img.read(img.by_name[rec["dff"]["entry"].lower()])
            )
            archive = Col.from_bytes(img.read(img.by_name[rec["col"]["entry"].lower()]))
            entry = next(e for e in archive.models if e.name.lower() == m.lower())
            entry.model_id = 0
            col.models.append(entry)
            ide_lines.append(
                f"{mid}, {rec['name']}, {rec['txd']}, "
                f"{max(float(rec['draw_distance']), 299.0):g}, {int(rec.get('flags') or 0)}"
            )
    for n, g in enumerate(placed):
        st, rl = g.stock or stock, g.rule or rule
        floor = g.floor_z - datum
        for sm in st.models:
            mid, name = ids[sm.name.lower()]
            x, y = g.to_world(sm.x, sm.y)
            insts.append(
                IplInst(
                    mid,
                    name,
                    0,
                    round(x, 4),
                    round(y, 4),
                    round(floor + sm.z, 4),
                    *quaternion_from_heading(g.model_heading(sm.heading_deg)),
                )
            )
        (p1, pf, p2) = (g.to_world(*pt) for pt in st.box)
        trigger = None
        if st.stop is not None:
            tx, ty = g.to_world(st.stop[0], st.stop[1])
            trigger = (round(tx, 3), round(ty, 3), round(floor + st.stop[2], 3))
        boxes.append(
            GaragePlan(
                g.pick_id,
                g.service,
                rl.garage_type,
                (round(p1[0], 3), round(p1[1], 3), round(floor, 3)),
                (round(pf[0], 3), round(pf[1], 3)),
                (round(p2[0], 3), round(p2[1], 3), round(floor + st.box_height, 3)),
                f"saes{n:03d}",
                rl.sprite,
                rl.ipl_type,
                g.building,
                trigger,
                # A car leaves facing into the garage, away from its door, as at every
                # stock mod garage (docs/research/mod-shop-script.md).
                round((g.heading_deg + 180.0) % 360.0, 3),
            )
        )
    return ide_lines, insts, boxes


def tier_shots(doors, inside=None) -> list[str]:
    """Start money (logged before anything changes it), then the first Ammu-Nation:
    the pistol list with every tier unlocked, the third pistol bought with enough
    money, and the shotgun list."""
    d = next((x for x in doors if x.service == "ammu_nation"), None)
    lines = ["keepscripts", "scripts tiers_start_money", "control 1"]
    if d is None:
        return lines
    k = list(doors).index(d)
    # The door seen with the normal follow camera, standing in front of it facing it
    # (are the door markers drawn in normal play?).
    lines += [f"place {d.service}_{k}", "wait 1500", "scripts tiers_door_view picture"]
    lines += [
        "money 5000",
        f"hold tiers_enter {d.x:.1f} {d.y:.1f} ground 6",
        "wait 2000",
        "counter tiers_counter 3",
        "scripts tiers_categories picture",
        "key space 400",
        "wait 2500",
        "scripts tiers_pistols picture",
        "key down 400",
        "wait 1500",
        "key down 400",
        "wait 1500",
        "key space 400",
        "wait 2500",
        "scripts tiers_third picture",
        "key space 400",
        "wait 3000",
        "scripts tiers_bought picture",
        "key enter 400",
        "wait 2500",
        "key enter 400",
        "wait 2500",
        "key enter 400",
        "wait 3000",
        "scripts tiers_closed",
    ]
    if inside and d.marker in inside:
        ix, iy, iz = inside[d.marker]
        lines += [
            "control 1",
            f"hold tiers_leave {ix:.2f} {iy:.2f} {iz + 0.6:.2f} 6",
            "scripts tiers_out",
            "control 1",
        ]
    return lines


def quit_check_shots(doors, inside) -> list[str]:
    """The barber and the clothes shops: stand on the spot their script waits at, look
    at the menu, buy the first item, then quit with the quit key and wait long enough
    for the getting-up animation; log control and money after each step; leave."""
    lines = ["keepscripts", "money 5000", "control 1"]
    for service, spot in (("barber", 2712), ("clothes_shop", 40032)):
        d = next((x for x in doors if x.service == service), None)
        if d is None:
            continue
        tag = f"quit_{d.marker.lower()}"
        lines += [
            f"hold {tag}_enter {d.x:.1f} {d.y:.1f} ground 6",
            "wait 2500",
            f"counter {tag}_spot 4 {spot}",
            f"scripts {tag}_menu picture",
            "key space 400",
            "wait 3000",
            f"scripts {tag}_select picture",
            "key space 400",
            "wait 6000",
            f"scripts {tag}_bought picture",
            "key enter 400",
            "wait 5000",
            f"scripts {tag}_quit1 picture",
            "key enter 400",
            "wait 6000",
            f"scripts {tag}_quit2 picture",
        ]
        if d.marker in inside:
            ix, iy, iz = inside[d.marker]
            lines += [
                f"hold {tag}_leave {ix:.2f} {iy:.2f} {iz + 0.6:.2f} 6",
                f"scripts {tag}_out",
                "control 1",
            ]
    return lines
