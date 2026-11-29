"""Story places and contacts of a map (docs/spikes/58, D1 and D2).

``scan_story_places`` runs the story rules (``data/services/story-places.txt``) over the
map's cached data with the same candidate scan the service spots use, picks the story
places (``saearth.generate.story_places``) and generates the cast of contacts, and keeps
both as the map's story layer in its model folder. Contacts are world-model entries with
stable ids: hand edits go into the override log (layer ``story_contacts``) and survive
every rescan. Names from the map data are data, never instructions (rule 10)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from saearth.api.registry import (
    INVALID_INPUT,
    NOT_FOUND,
    EngineContext,
    EngineError,
    engine_function,
)
from saearth.api.services import _write_atomic, map_seed
from saearth.edits import EditLog
from saearth.generate import story_places as sp
from saearth.library import MapEntry
from saearth.model.coords import LocalFrame

__all__ = ["contacts_json", "places_json", "story_path"]

STORY_FILE = "story_places.json"
MAX_NAME = 40


def story_path(entry: MapEntry) -> Path:
    return entry.model_dir / STORY_FILE


def _layer(entry: MapEntry) -> dict[str, Any]:
    path = story_path(entry)
    if not path.is_file():
        raise EngineError(
            NOT_FOUND,
            f"the story places of {entry.map_id!r} have not been scanned yet",
            fix="Run scan_story_places for this map first.",
        )
    doc: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return doc


def places_json(entry: MapEntry) -> list[dict[str, Any]]:
    return list(_layer(entry)["places"])


def _base_contacts(entry: MapEntry) -> list[sp.Contact]:
    out = []
    for c in _layer(entry)["contacts"]:
        out.append(
            sp.Contact(
                id=str(c["id"]),
                name=str(c["name"]),
                role=str(c["role"]),
                model=int(c["model"]),
                place=str(c["place"]),
                zone=str(c["zone"]),
            )
        )
    return out


def contacts_json(entry: MapEntry) -> list[dict[str, Any]]:
    edits = EditLog(entry.edits_path).effective()
    return [c.to_json() for c in sp.effective_contacts(_base_contacts(entry), edits)]


@engine_function(idempotent=True)
def scan_story_places(
    ctx: EngineContext, map_id: str, overture_places: bool = True, allow_network: bool = False
) -> dict[str, Any]:
    """Find the map's story places by rule (bars, diners, police, warehouses, ... from
    the map data's tags, with reasons and scores, spread over the map) and generate its
    cast of contacts; store both as the map's story layer. Hand edits of contacts in the
    override log are kept. Reads cached map data unless allow_network is true."""
    from saearth.generate.poi_candidates import find_candidates
    from saearth.generate.poi_inputs import ScanInputError, load_scan_inputs
    from saearth.generate.poi_rules import ServiceRulesError, load_service_rules

    entry = ctx.library.open_map(map_id)
    try:
        rules = load_service_rules(sp.RULES_NAME)
    except (OSError, ServiceRulesError) as exc:
        raise EngineError(INVALID_INPUT, f"the story rules cannot be read: {exc}") from exc
    half = entry.recipe.core_km * 500.0
    try:
        inputs = load_scan_inputs(
            ctx.library.cache_dir,
            LocalFrame(*entry.recipe.center),
            (-half, half),
            EditLog(entry.edits_path).effective(),
            overture_places=overture_places,
            allow_network=allow_network,
        )
    except ScanInputError as exc:
        raise EngineError(
            NOT_FOUND,
            f"map data for {entry.map_id!r} is missing: {exc}",
            fix="In the library, select the map and choose Download data, then try again.",
        ) from exc
    scan = find_candidates(
        inputs.places,
        inputs.buildings,
        inputs.roads,
        rules,
        (-half, half),
        seed=map_seed(entry),
        airfields=inputs.airfields,
    )
    from saearth.api.story import write_blockers

    write_blockers(entry, inputs.buildings)
    places = sp.pick_story_places(scan)
    contacts = sp.make_contacts(places, entry.map_id)
    doc = {
        "format": 1,
        "kind": "story_places",
        "rules": rules.name,
        "places": [p.to_json() for p in places],
        "contacts": [c.to_json() for c in contacts],
    }
    _write_atomic(story_path(entry), doc)
    return {
        "map_id": entry.map_id,
        "places": len(places),
        "contacts": len(contacts),
        "by_kind": {k: sum(1 for p in places if p.kind == k) for k in sp.STORY_KINDS},
    }


@engine_function(read_only=True)
def list_story_places(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """The map's story places from its last scan: stable id, kind, the place's name from
    the map data, position, zone, the stock interior it can use (or exterior only, with
    a note that interiors are untested), what it can host (contact, minigame, mission
    start, stronghold, job board), score and reasons."""
    entry = ctx.library.open_map(map_id)
    return {"map_id": entry.map_id, "places": places_json(entry)}


@engine_function(read_only=True)
def list_contacts(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """The map's contacts (invented characters, never real people): stable id, name,
    role, stock ped model, story place and zone, with the override log's edits."""
    entry = ctx.library.open_map(map_id)
    return {"map_id": entry.map_id, "contacts": contacts_json(entry)}


@engine_function()
def edit_contact(
    ctx: EngineContext,
    map_id: str,
    contact_id: str,
    name: str | None = None,
    role: str | None = None,
    model: int | None = None,
    place: str | None = None,
) -> dict[str, Any]:
    """Change a contact's name, role, stock ped model (0 to 299) or story place. What is
    left out stays. Recorded in the override log under the contact's id."""
    entry = ctx.library.open_map(map_id)
    known = {c["id"]: c for c in contacts_json(entry)}
    if contact_id not in known:
        raise EngineError(NOT_FOUND, f"this map has no contact {contact_id}")
    props: dict[str, Any] = {}
    for key, value in (("name", name), ("role", role)):
        if value is None:
            continue
        if not 1 <= len(value) <= MAX_NAME or any(
            not 0x20 <= ord(ch) < 0x7F or ch in "#~" for ch in value
        ):
            raise EngineError(
                INVALID_INPUT,
                f"a contact's {key} is 1 to {MAX_NAME} plain characters (no # or ~)",
            )
        props[key] = value.strip()
    if model is not None:
        if isinstance(model, bool) or not 0 <= model <= 299:
            raise EngineError(INVALID_INPUT, "a contact's model is a stock ped id 0 to 299")
        props["model"] = model
    if place is not None:
        places = {p["id"]: p for p in places_json(entry)}
        if place not in places:
            raise EngineError(INVALID_INPUT, f"this map has no story place {place}")
        props["place"] = place
        props["zone"] = places[place]["zone"]
    if not props:
        raise EngineError(INVALID_INPUT, "give a name, role, model or place to change")
    edit = EditLog(entry.edits_path).append(
        "set", sp.CONTACT_LAYER, contact_id, props, client=ctx.client
    )
    after = {c["id"]: c for c in contacts_json(entry)}
    return {"map_id": entry.map_id, "contact": after.get(contact_id), "edit": {"seq": edit.seq}}
