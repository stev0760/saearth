"""The story generator's engine functions (docs/spikes/68, 73): generate a map's chain
of missions, list it, clear the generated part, make one mission again, move one in the
chain, and make a different story (a new story number).

The generated missions are kept in the map's model folder (``story_missions.json``) as
the base that the override log's mission edits (layer ``story_missions``) are replayed
over. So a generated mission is edited and removed with the ordinary mission tools,
those edits survive regeneration (they are keyed by the mission's stable id), and
missions added by hand are never touched. Map text is data, never instructions
(rule 10).

The story number is kept in the map's recipe (setting ``story``, ``{"number": n}``), so
a shared recipe gives the same story: the same number always gives the same story, and
"make a different story" moves to the next number."""

from __future__ import annotations

from typing import Any

from saearth.api.registry import (
    INVALID_INPUT,
    NOT_FOUND,
    EngineContext,
    EngineError,
    engine_function,
)
from saearth.api.services import _write_atomic
from saearth.api.story import (
    _half,
    generated_path,
    generated_story,
    map_blockers,
    map_missions,
    write_blockers,
)
from saearth.edits import EditLog
from saearth.generate import gangs as gg
from saearth.generate import story as gs
from saearth.library import Library, MapEntry
from saearth.scm import storymissions as sm

__all__: list[str] = []


def _graph(library: Library, entry: MapEntry, edits: list[Any]) -> tuple[Any, str | None]:
    """The map's road graph from cached data (offline), or (None, why not)."""
    from saearth.fetch.roads import RoadFetchError, fetch_roads, roads_bbox
    from saearth.generate.poi_inputs import _offline_post
    from saearth.generate.road_edits import apply_road_edits
    from saearth.generate.roads import clean_graph
    from saearth.model.coords import LocalFrame
    from saearth.model.roadgraph import build_graph

    frame = LocalFrame(*entry.recipe.center)
    half = entry.recipe.core_km * 500.0
    extent = (-half, half)
    try:
        raw = fetch_roads(library.cache_dir, *roads_bbox(frame, extent), post=_offline_post)
    except (RoadFetchError, OSError, ValueError) as exc:
        return None, f"no cached roads ({exc}): no chase, race or drug run"
    graph = build_graph(raw.raw, frame, extent).graph
    return clean_graph(apply_road_edits(graph, edits).graph).graph, None


def _zones(
    library: Library,
    entry: MapEntry,
    edits: list[Any],
    start: tuple[float, float] | None = None,
) -> tuple[list[gg.ZoneBox], tuple[gs.Zone, ...], tuple[float, float] | None, str]:
    """(boxes, zones with their holders, the last build's start or None, source). The
    player's gang holds the zone of ``start`` when given, else of the build's start."""
    from saearth.api.gangs import zone_boxes

    boxes, built, source = zone_boxes(library, entry)
    found, _ = gg.holders(boxes, start if start is not None else built, edits)
    zones = tuple(
        gs.Zone(
            id=h.box.id,
            district=h.box.district,
            name=h.box.name,
            kind=h.box.kind,
            box=(float(h.box.x1), float(h.box.y1), float(h.box.x2), float(h.box.y2)),
            gang=h.gang,
            strength=h.strength,
        )
        for h in found
    )
    return boxes, zones, built if source == "build" else None, source


def _refs(entry: MapEntry, known: set[str]) -> dict[str, Any]:
    from saearth.api import storyplaces

    return {
        "places": frozenset(p["id"] for p in storyplaces.places_json(entry)),
        "contacts": frozenset(c["id"] for c in storyplaces.contacts_json(entry)),
        "missions_known": frozenset(known),
        "blockers": map_blockers(entry),
    }


def _blockers(library: Library, entry: MapEntry, edits: list[Any]) -> tuple[Any, str | None]:
    """The map's building footprints: kept ones, else read from cached map data (offline)
    and kept; (None, why) when the data is missing."""
    found = map_blockers(entry)
    if found is not None:
        return found, None
    from saearth.generate.poi_inputs import ScanInputError, load_scan_inputs
    from saearth.model.coords import LocalFrame

    half = entry.recipe.core_km * 500.0
    try:
        inputs = load_scan_inputs(
            library.cache_dir,
            LocalFrame(*entry.recipe.center),
            (-half, half),
            edits,
            overture_places=False,
        )
    except (ScanInputError, OSError, ValueError) as exc:
        return None, f"no building data ({exc}): mission points not checked against buildings"
    return write_blockers(entry, inputs.buildings), None


def _house_prices(entry: MapEntry) -> tuple[int, ...]:
    """ECONOMY (docs/spikes/72): the buyable prices of the last build's safe houses
    (empty before a first build: the house rules then stand in)."""
    from saearth.build import runner
    from saearth.generate import economy

    return economy.prices_from_file(runner.out_dir(entry) / "safehouses.json")


STORY_SETTING = "story"
"""The recipe setting that keeps the story number: ``{"number": n}``."""


def story_number(entry: MapEntry) -> int:
    """The map's kept story number (0 when none is kept)."""
    section = entry.recipe.settings.get(STORY_SETTING)
    try:
        return max(0, int((section or {}).get("number", 0))) if isinstance(section, dict) else 0
    except (TypeError, ValueError):
        return 0


def _keep_number(entry: MapEntry, number: int) -> MapEntry:
    """Keep the story number in the map's recipe (0 removes the setting)."""
    from saearth.library import Recipe

    if number == story_number(entry):
        return entry
    doc = entry.recipe.to_dict()
    settings = dict(doc.get("settings") or {})
    if number:
        settings[STORY_SETTING] = {"number": int(number)}
    else:
        settings.pop(STORY_SETTING, None)
    doc["settings"] = settings
    recipe = Recipe.from_dict(doc)
    recipe.save(entry.recipe_path)
    import dataclasses

    return dataclasses.replace(entry, recipe=recipe)


def _shops(entry: MapEntry) -> tuple[dict[str, Any], ...]:
    """The map's shops an errand can use: the service picks of the shop kinds the next
    build makes doors for (the map's build settings), with their spots."""
    from saearth.build import runner
    from saearth.build.glue import services

    wanted = {v for v in runner.options_for(entry).shops.split(",") if v}
    wanted &= set(sm.SHOP_SERVICES)
    if not wanted:
        return ()
    found, _ = services.picks(entry, wanted)  # type: ignore[no-untyped-call]
    return tuple(
        {"service": p.service, "pick": p.id, "x": round(p.x, 1), "y": round(p.y, 1)}
        for p in sorted(found, key=lambda p: (p.service, p.id))
    )


def _inputs(
    ctx: EngineContext,
    entry: MapEntry,
    start: list[float] | None,
    number: int,
    notes: list[str],
) -> tuple[gs.StoryInputs, list[Any], Any, str, str]:
    """(inputs, edits, zone boxes, start_from, zones_from) for the generator."""
    from saearth.api import storyplaces

    if not storyplaces.story_path(entry).is_file():
        storyplaces.scan_story_places(ctx, entry.map_id)
        notes.append("story places scanned first (offline)")
    edits = list(EditLog(entry.edits_path).effective())
    places = tuple(storyplaces.places_json(entry))
    contacts = tuple(storyplaces.contacts_json(entry))
    _, _, built_start, _ = _zones(ctx.library, entry, edits)
    if start is not None:
        if len(start) != 2:
            raise EngineError(INVALID_INPUT, "start: give [x, y] in map metres")
        origin, how = (float(start[0]), float(start[1])), "given"
    elif built_start is not None:
        origin, how = built_start, "the last build's new-game start"
    else:
        origin, how = (0.0, 0.0), "the map centre (no build yet)"
    boxes, zones, _, source = _zones(ctx.library, entry, edits, origin)
    graph, why = _graph(ctx.library, entry, edits)
    if why:
        notes.append(why)
    blockers, why = _blockers(ctx.library, entry, edits)
    if why:
        notes.append(why)
    try:
        shops = _shops(entry)
    except (EngineError, OSError, ValueError) as exc:
        shops = ()
        notes.append(f"no shops for errands ({exc})")
    from saearth.api.storyterrain import load_terrain

    terrain = load_terrain(ctx.library, entry, notes)
    inputs = gs.StoryInputs(
        map_id=entry.map_id,
        places=places,
        contacts=contacts,
        zones=zones,
        streets=gs.streets_of(graph),
        graph=graph,
        start=origin,
        half=_half(entry),
        blockers=blockers,
        # ECONOMY (docs/spikes/72): rewards follow the last build's house prices.
        house_prices=_house_prices(entry),
        shops=shops,
        city=entry.recipe.name,
        number=number,
        terrain=terrain,
    )
    return inputs, edits, boxes, how, source


@engine_function()
def generate_story(
    ctx: EngineContext,
    map_id: str,
    size: str = "medium",
    start: list[float] | None = None,
    number: int | None = None,
) -> dict[str, Any]:
    """Generate the map's story: a few contacts spread over the map, each giving a
    chain of missions (the player goes back to the same contact for the next one; a
    contact's chain opens the next contact's), from the templates the map has what it
    needs for (timed delivery, collect and lose the heat, chase, defend, zone takeover,
    street race, drug run), with everyday errands at the map's own shops early on,
    difficulty rising along the story, rewards and time limits by rule from distances.
    Size is short, medium or long. ``number`` is the story number (kept with the map;
    left out: the kept one): the same number always gives the same story. Replaces the
    previous generated story; hand edits of generated missions (by id) and missions
    added by hand are kept. Reads cached map data only; scans the story places first if
    the map has none. ``start`` (x, y in map metres) overrides the new-game start,
    which is otherwise the last build's, else the map centre."""
    if size not in gs.SIZES:
        raise EngineError(INVALID_INPUT, f"size: one of {', '.join(gs.SIZES)}")
    if number is not None and (isinstance(number, bool) or not 0 <= int(number) <= 999_999):
        raise EngineError(INVALID_INPUT, "number: a story number from 0 to 999999")
    entry = ctx.library.open_map(map_id)
    if number is not None:
        entry = _keep_number(entry, int(number))
    number = story_number(entry)
    notes: list[str] = []
    inputs, edits, boxes, how, source = _inputs(ctx, entry, start, number, notes)
    origin = inputs.start
    hand = sm.effective_missions({}, edits)
    result = gs.generate_story(inputs, size, [int(d.get("number", 0)) for d in hand.values()])
    refs = _refs(entry, set(result.missions) | set(hand))
    zone_at = sm.zone_finder(boxes)
    numbers = {k: int(d["number"]) for k, d in {**hand, **result.missions}.items()}
    kept: dict[str, dict[str, Any]] = {}
    for mid, doc in result.missions.items():
        problems = sm.validate_mission(doc, half=_half(entry), check_refs=True, **refs)
        if not problems:
            compiled = sm.compile_mission(doc, half=_half(entry), numbers=numbers, zone_at=zone_at)
            problems = list(compiled.problems)
        if problems:
            notes.append(f"{mid} left out: " + " ".join(problems))
            continue
        kept[mid] = {k: v for k, v in doc.items() if k != "id"}

    # A mission left out passes its own wait on, so the chain after it stays whole
    # (else everything waiting for it would never unlock).
    for mid, after in sm.pass_on_waits(result.missions, set(kept)).items():
        kept[mid]["unlocks_after"] = after
    chain = [
        {**c, "unlocks_after": kept[c["id"]]["unlocks_after"]}
        for c in result.chain
        if c["id"] in kept
    ]
    # A failed compile may have removed the mission that would unlock recruiting.
    if kept and not any(d.get("reward", {}).get("respect") for d in kept.values()):
        recipient = gs.first_gang_mission(kept, [c["id"] for c in chain], gs.templates())
        if recipient is not None:
            points = gs.templates()["rules"]["respect"]["first_gang_mission"]
            kept[recipient]["reward"] = {**kept[recipient].get("reward", {}), "respect": points}
            notes.append(f"Recruiting reward moved to {recipient} after validation.")
    _write_atomic(
        generated_path(entry),
        {
            "format": 1,
            "kind": "story_missions",
            "generator": gs.GENERATOR_VERSION,
            "size": size,
            "number": number,
            "start": [round(origin[0], 1), round(origin[1], 1)],
            "start_from": how,
            "zones_from": source,
            "missions": kept,
            "chain": chain,
            "skipped": result.skipped,
        },
    )
    edited = sorted({e.feature for e in edits if e.layer == sm.LAYER and e.feature in kept})
    return {
        "map_id": entry.map_id,
        "size": size,
        "number": number,
        "start": [round(origin[0], 1), round(origin[1], 1)],
        "start_from": how,
        "chain": chain,
        "skipped": result.skipped,
        "hand_missions": sorted(hand),
        "hand_edited": edited,
        "notes": notes + result.notes,
    }


def _origin(mid: str, base: dict[str, Any], edits: list[Any]) -> str:
    if mid not in base:
        return "hand"
    mine = [e for e in edits if e.layer == sm.LAYER and e.feature == mid and e.op == "set"]
    return "generated, edited" if mine else "generated"


@engine_function(read_only=True)
def list_story(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """The map's story as it will be built: every mission (generated, generated and
    edited by hand, or added by hand) in chain order, with its contact and place
    names, what it waits for, its reward and time limit, and whether it compiles now
    (a point the player must reach inside a building is a problem; buildings_checked
    says whether the map's footprints were there to check against); generated missions
    removed by hand; templates the generator skipped and why."""
    from saearth.api import storyplaces

    entry = ctx.library.open_map(map_id)
    story = generated_story(entry) or {}
    base = story.get("missions", {})
    edits = list(EditLog(entry.edits_path).effective())
    docs = map_missions(entry)
    try:
        contacts = {c["id"]: c for c in storyplaces.contacts_json(entry)}
        places = {p["id"]: p for p in storyplaces.places_json(entry)}
    except EngineError:
        contacts, places = {}, {}
    try:
        boxes, _, _, _ = _zones(ctx.library, entry, edits)
        zone_at = sm.zone_finder(boxes)
    except EngineError:
        zone_at = None
    numbers = {k: int(d.get("number", 0)) for k, d in docs.items()}
    order = sm.story_order(docs, [c["id"] for c in story.get("chain", ())])
    icons = sm.contact_icons(
        docs,
        {k: c.get("name") for k, c in contacts.items()},
        [c["id"] for c in story.get("chain", ())],
    )
    blockers = map_blockers(entry)
    out = []
    for mid in order:
        doc = docs[mid]
        compiled = sm.compile_mission(
            doc, half=_half(entry), numbers=numbers, zone_at=zone_at, blockers=blockers
        )
        contact = contacts.get(str(doc.get("contact") or ""), {})
        place = places.get(str((doc.get("start") or {}).get("place") or ""), {})
        out.append(
            {
                "id": mid,
                "number": numbers[mid],
                "title": doc.get("title"),
                "template": doc.get("template"),
                "origin": _origin(mid, base, edits),
                "contact": doc.get("contact"),
                "contact_name": contact.get("name"),
                "place": place.get("id"),
                "place_name": place.get("name") or place.get("label"),
                "unlocks_after": list(doc.get("unlocks_after", ())),
                "reward": dict(doc.get("reward", {})),
                "time_limit_s": int(doc.get("time_limit_s", 0) or 0),
                "fail": list(doc.get("fail", ())),
                "objectives": [o.get("type") for o in doc.get("objectives", ())],
                "icon": icons.get(str(doc.get("contact") or "")) or sm.icon_for(doc),
                "briefing": list(doc.get("briefing", ())),
                "shop": next(
                    (
                        o.get("service")
                        for o in doc.get("objectives", ())
                        if o.get("type") == "shop"
                    ),
                    None,
                ),
                "compiles": compiled.entry is not None,
                "problems": list(compiled.problems),
            }
        )
    return {
        "map_id": entry.map_id,
        "generated": bool(story),
        "size": story.get("size"),
        "number": story_number(entry),
        "generated_number": story.get("number", 0) if story else None,
        "generator": story.get("generator"),
        "generator_now": gs.GENERATOR_VERSION,
        "start": story.get("start"),
        "start_from": story.get("start_from"),
        "missions": out,
        "removed": sorted(set(base) - set(docs)),
        "skipped": list(story.get("skipped", ())),
        "buildings_checked": blockers is not None,
    }


@engine_function()
def clear_story(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """Remove the map's generated story (the generated missions). Missions added by
    hand stay; hand edits of generated missions stay in the override log and apply
    again if the same missions are generated later."""
    entry = ctx.library.open_map(map_id)
    story = generated_story(entry) or {}
    base = story.get("missions", {})
    edits = list(EditLog(entry.edits_path).effective())
    path = generated_path(entry)
    if path.is_file():
        path.unlink()
    left = map_missions(entry)
    idle = sorted({e.seq for e in edits if e.layer == sm.LAYER and e.feature in base})
    waiting = sorted(k for k, d in left.items() if set(d.get("unlocks_after", ())) & set(base))
    return {
        "map_id": entry.map_id,
        "removed": len(base),
        "kept": sorted(left),
        "idle_edits": idle,
        "waiting_on_removed": waiting,
    }


@engine_function()
def make_different_story(
    ctx: EngineContext, map_id: str, size: str | None = None
) -> dict[str, Any]:
    """Make a different story for the map: the next story number (kept with the map),
    then the story generated for it, as generate_story does. Hand edits of the old
    story's missions do not carry over (they stay in the log, idle); missions added by
    hand are kept. ``size`` left out: the size of the story the map has now, else
    medium."""
    entry = ctx.library.open_map(map_id)
    story = generated_story(entry) or {}
    size = size or str(story.get("size") or "medium")
    out: dict[str, Any] = generate_story(ctx, map_id, size, None, story_number(entry) + 1)
    return out


def _story_docs(entry: MapEntry) -> tuple[dict[str, dict[str, Any]], list[str], dict[str, Any]]:
    """(the map's missions, their play order, the generated story file or {})."""
    story = generated_story(entry) or {}
    docs = map_missions(entry)
    order = sm.story_order(docs, [c["id"] for c in story.get("chain", ())])
    return docs, order, story


@engine_function()
def remake_mission(
    ctx: EngineContext, map_id: str, mission_id: str, what: str = "kind"
) -> dict[str, Any]:
    """Make one mission of the story again, the rest unchanged: what = "place" (the
    same kind of mission and contact, other places), "kind" (another kind of mission
    from the same contact) or "contact" (another of the map's contacts gives it, from
    their place). Its place in the chain and its reward stay. Recorded in the override
    log as a hand edit of the mission (undo works through the log), so it is kept when
    the story is made again; each call gives another one."""
    from saearth.api.story import _problems, _refuse

    if what not in gs.REMAKE_WHAT:
        raise EngineError(INVALID_INPUT, f"what: one of {', '.join(gs.REMAKE_WHAT)}")
    entry = ctx.library.open_map(map_id)
    docs, order, story = _story_docs(entry)
    if mission_id not in docs:
        raise EngineError(NOT_FOUND, f"this map has no mission {mission_id}")
    notes: list[str] = []
    start = story.get("start")
    inputs, edits, _, _, _ = _inputs(ctx, entry, start, story_number(entry), notes)
    variant = 1 + sum(
        1
        for e in edits
        if e.layer == sm.LAYER and e.feature == mission_id and "objectives" in (e.props or {})
    )
    size = str(story.get("size") or "medium")
    fields = gs.remake_mission(inputs, docs, order, mission_id, what, variant, size)
    if isinstance(fields, str):
        raise EngineError(
            INVALID_INPUT,
            fields[:1].upper() + fields[1:],
            fix="Try another of place, kind or contact, or change the mission by hand.",
        )
    doc = {**docs[mission_id], **fields}
    problems = _problems(entry, doc, docs)
    if problems:
        raise _refuse(problems)
    edit = EditLog(entry.edits_path).append("set", sm.LAYER, mission_id, fields, client=ctx.client)
    return {
        "map_id": entry.map_id,
        "mission": doc,
        "changed": sorted(fields),
        "edit": {"seq": edit.seq},
        "notes": notes,
    }


@engine_function()
def move_mission(
    ctx: EngineContext, map_id: str, mission_id: str, direction: str = "earlier"
) -> dict[str, Any]:
    """Move a mission one step earlier or later in the story: it trades places with
    the mission it waits for (earlier) or with the next one that waits for it (later;
    the same contact's first). The two take each other's place in the chain, so what
    waited for one now waits for the other. Recorded in the override log as hand edits
    of what each mission waits for."""
    if direction not in ("earlier", "later"):
        raise EngineError(INVALID_INPUT, "direction: earlier or later")
    entry = ctx.library.open_map(map_id)
    docs, order, _ = _story_docs(entry)
    if mission_id not in docs:
        raise EngineError(NOT_FOUND, f"this map has no mission {mission_id}")
    rank = {k: j for j, k in enumerate(order)}
    contact = docs[mission_id].get("contact")
    if direction == "earlier":
        near = [str(a) for a in docs[mission_id].get("unlocks_after", ()) if str(a) in docs]
        if not near:
            raise EngineError(INVALID_INPUT, "this mission is already at the start of its chain")
        other = max(near, key=lambda k: rank[k])
    else:
        near = [k for k, d in docs.items() if mission_id in d.get("unlocks_after", ())]
        if not near:
            raise EngineError(INVALID_INPUT, "no mission comes after this one")
        other = min(near, key=lambda k: (docs[k].get("contact") != contact, rank[k]))
    changed = sm.swap_in_chain(docs, mission_id, other)
    log = EditLog(entry.edits_path)
    seqs = [
        log.append("set", sm.LAYER, k, {"unlocks_after": after}, client=ctx.client).seq
        for k, after in sorted(changed.items())
    ]
    docs, order, _ = _story_docs(entry)
    return {
        "map_id": entry.map_id,
        "moved": mission_id,
        "swapped_with": other,
        "order": order,
        "edits": seqs,
    }
