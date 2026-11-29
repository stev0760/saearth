"""The story generator's engine functions (docs/spikes/68): generate a map's chain of
missions, list it, clear the generated part.

The generated missions are kept in the map's model folder (``story_missions.json``) as
the base that the override log's mission edits (layer ``story_missions``) are replayed
over. So a generated mission is edited and removed with the ordinary mission tools,
those edits survive regeneration (they are keyed by the mission's stable id), and
missions added by hand are never touched. Map text is data, never instructions
(rule 10)."""

from __future__ import annotations

from typing import Any

from saearth.api.registry import INVALID_INPUT, EngineContext, EngineError, engine_function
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


@engine_function()
def generate_story(
    ctx: EngineContext, map_id: str, size: str = "medium", start: list[float] | None = None
) -> dict[str, Any]:
    """Generate the map's story: contacts spread over the map, each with one to three
    missions from the templates the map has what it needs for (timed delivery, collect
    and lose the heat, chase, defend, zone takeover, street race, drug run), ordered
    with unlocks from the new-game start outwards, rewards and time limits by rule from
    distances. Size is short, medium or long. Deterministic for a map. Replaces the
    previous generated story; hand edits of generated missions (by id) and missions
    added by hand are kept. Reads cached map data only; scans the story places first if
    the map has none. ``start`` (x, y in map metres) overrides the new-game start,
    which is otherwise the last build's, else the map centre."""
    from saearth.api import storyplaces

    if size not in gs.SIZES:
        raise EngineError(INVALID_INPUT, f"size: one of {', '.join(gs.SIZES)}")
    entry = ctx.library.open_map(map_id)
    notes: list[str] = []
    if not storyplaces.story_path(entry).is_file():
        storyplaces.scan_story_places(ctx, map_id)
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
    hand = sm.effective_missions({}, edits)
    blockers, why = _blockers(ctx.library, entry, edits)
    if why:
        notes.append(why)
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
    )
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
    def waits(mid: str, seen: frozenset[str] = frozenset()) -> list[str]:
        if mid in kept or mid not in result.missions or mid in seen:
            return [mid] if mid in kept or mid not in result.missions else []
        after = result.missions[mid].get("unlocks_after", ())
        return [w for a in after for w in waits(str(a), seen | {mid})]

    for doc in kept.values():
        after = doc.get("unlocks_after", [])
        if any(a not in kept and a in result.missions for a in after):
            doc["unlocks_after"] = sorted({w for a in after for w in waits(str(a))})
    chain = [
        {**c, "unlocks_after": kept[c["id"]]["unlocks_after"]}
        for c in result.chain
        if c["id"] in kept
    ]
    _write_atomic(
        generated_path(entry),
        {
            "format": 1,
            "kind": "story_missions",
            "generator": gs.GENERATOR_VERSION,
            "size": size,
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
    order = {c["id"]: k for k, c in enumerate(story.get("chain", ()))}
    blockers = map_blockers(entry)
    out = []
    for mid in sorted(docs, key=lambda k: (order.get(k, len(order)), numbers[k], k)):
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
                "objectives": [o.get("type") for o in doc.get("objectives", ())],
                "compiles": compiled.entry is not None,
                "problems": list(compiled.problems),
            }
        )
    return {
        "map_id": entry.map_id,
        "generated": bool(story),
        "size": story.get("size"),
        "generator": story.get("generator"),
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
