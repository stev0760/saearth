"""Story engine functions: the map's own missions as documents (docs/spikes/56, part D).

A mission is a document (``saearth.scm.storymissions``), kept as a hand edit in the map's
override log (layer ``story_missions``, keyed by the mission id; rule 7), so it survives
rebuilds, undo works through the log, and the next build compiles it into the map's
script. Text in a document is data, never instructions (rule 10)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from saearth.api.registry import (
    INVALID_INPUT,
    NOT_FOUND,
    EngineContext,
    EngineError,
    engine_function,
)
from saearth.edits import EditLog
from saearth.library import MapEntry
from saearth.scm import storymissions as sm

__all__ = [
    "generated_base",
    "generated_path",
    "generated_story",
    "map_blockers",
    "map_missions",
    "write_blockers",
]


def _half(entry: MapEntry) -> float:
    return entry.recipe.core_km * 500.0 - 50.0


GENERATED_FILE = "story_missions.json"
"""The generated story of a map (``generate_story``), kept in its model folder: the base
the override log's mission edits are replayed over."""


def generated_path(entry: MapEntry) -> Path:
    return entry.model_dir / GENERATED_FILE


BLOCKERS_FILE = "story_blockers.json"
"""The map's building footprints for the mission check (``saearth.generate.story_reach``),
kept in its model folder by the story-place scan and the story generator."""
_blockers_cache: dict[str, tuple[int, Any]] = {}


def write_blockers(entry: MapEntry, buildings: Any) -> Any:
    """Keep the map's building footprints for the mission check; returns them."""
    from saearth.api.services import _write_atomic
    from saearth.generate.story_reach import Blockers

    found = Blockers.of_buildings(buildings)
    _write_atomic(entry.model_dir / BLOCKERS_FILE, found.to_json())
    return found


def map_blockers(entry: MapEntry) -> Any:
    """The map's building footprints (``Blockers``), or None when none are kept yet."""
    from saearth.generate.story_reach import Blockers

    path = entry.model_dir / BLOCKERS_FILE
    if not path.is_file():
        return None
    stamp = path.stat().st_mtime_ns
    hit = _blockers_cache.get(str(path))
    if hit is not None and hit[0] == stamp:
        return hit[1]
    try:
        found = Blockers.from_json(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None
    _blockers_cache.clear()
    _blockers_cache[str(path)] = (stamp, found)
    return found


def generated_story(entry: MapEntry) -> dict[str, Any] | None:
    """The generated story file of a map, or None when it has none."""
    path = generated_path(entry)
    if not path.is_file():
        return None
    doc: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return doc


def generated_base(entry: MapEntry) -> dict[str, dict[str, Any]]:
    """The generated mission documents by id (without their id field), or none."""
    doc = generated_story(entry)
    return {k: dict(v) for k, v in (doc or {}).get("missions", {}).items()}


def map_missions(entry: MapEntry) -> dict[str, dict[str, Any]]:
    """The map's mission documents by id, in id order: the generated story with the
    override log replayed over it (hand edits and removals of generated missions, and
    hand-added missions)."""
    edits = EditLog(entry.edits_path).effective()
    return sm.effective_missions(generated_base(entry), edits)


def _refs(entry: MapEntry, docs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    from saearth.api import storyplaces

    return {
        "places": frozenset(p["id"] for p in storyplaces.places_json(entry)),
        "contacts": frozenset(c["id"] for c in storyplaces.contacts_json(entry)),
        "missions_known": frozenset(docs),
        "blockers": map_blockers(entry),
    }


def _problems(entry: MapEntry, doc: dict[str, Any], docs: dict[str, dict[str, Any]]) -> list[str]:
    try:
        refs = _refs(entry, docs)
        check = True
    except (EngineError, ImportError):
        refs, check = {"blockers": map_blockers(entry)}, False  # no scan yet: refs unchecked
    problems = sm.validate_mission(doc, half=_half(entry), check_refs=check, **refs)
    if not check:
        for key in ("contact",):
            if doc.get(key):
                problems.append(
                    f"{key}: cannot be checked before the map's story places are scanned."
                )
    return problems


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:40] or "mission"


def _refuse(problems: list[str]) -> EngineError:
    return EngineError(
        INVALID_INPUT,
        "The mission has problems: " + " ".join(problems),
        why="A mission is compiled into the game's script, so every field must be one "
        "the engine can turn into game commands.",
        fix="Change the fields named above and try again; validate_mission checks a "
        "document without saving it.",
        detail="; ".join(problems),
    )


@engine_function(read_only=True)
def list_missions(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """The map's own missions (documents kept in the override log), each with its
    stable id, registry number, title, objectives and whether it compiles now."""
    entry = ctx.library.open_map(map_id)
    docs = map_missions(entry)
    blockers = map_blockers(entry)
    out = []
    for doc in docs.values():
        numbers = {k: int(d.get("number", 0)) for k, d in docs.items()}
        compiled = sm.compile_mission(doc, half=_half(entry), numbers=numbers, blockers=blockers)
        out.append(
            {**doc, "compiles": compiled.entry is not None, "problems": list(compiled.problems)}
        )
    return {"map_id": entry.map_id, "missions": out, "vocabulary": list(sm.OBJECTIVES)}


@engine_function(read_only=True)
def validate_mission(ctx: EngineContext, map_id: str, document: dict[str, Any]) -> dict[str, Any]:
    """Check a mission document for this map without saving it: the problems in plain
    words (empty when it is valid) and whether it compiles. A document without a number
    is checked as if it had the next free one."""
    entry = ctx.library.open_map(map_id)
    docs = map_missions(entry)
    doc = dict(document)
    doc.setdefault("id", f"mission:{_slug(str(doc.get('title', '')))}")
    doc.setdefault("number", sm.first_number([d.get("number", 0) for d in docs.values()]))
    problems = _problems(entry, doc, docs)
    numbers = {k: int(d.get("number", 0)) for k, d in docs.items()}
    compiled = sm.compile_mission(doc, half=_half(entry), numbers=numbers) if not problems else None
    if compiled is not None:
        problems += list(compiled.problems)
    return {"map_id": entry.map_id, "ok": not problems, "problems": problems}


@engine_function()
def add_mission(ctx: EngineContext, map_id: str, document: dict[str, Any]) -> dict[str, Any]:
    """Add a mission document to the map (id from the title when left out, the next
    registry number from 64). Refused with plain-word problems when it is not valid.
    Recorded in the override log; the next build compiles it."""
    entry = ctx.library.open_map(map_id)
    docs = map_missions(entry)
    doc = dict(document)
    doc.setdefault("id", f"mission:{_slug(str(doc.get('title', '')))}")
    if doc["id"] in docs:
        raise EngineError(INVALID_INPUT, f"this map has a mission {doc['id']} already")
    doc["number"] = sm.first_number([d.get("number", 0) for d in docs.values()])
    doc.setdefault("template", "custom")
    problems = _problems(entry, doc, docs)
    if problems:
        raise _refuse(problems)
    mid = doc.pop("id")
    edit = EditLog(entry.edits_path).append("add", sm.LAYER, mid, doc, client=ctx.client)
    return {"map_id": entry.map_id, "mission": {"id": mid, **doc}, "edit": {"seq": edit.seq}}


@engine_function()
def edit_mission(
    ctx: EngineContext, map_id: str, mission_id: str, changes: dict[str, Any]
) -> dict[str, Any]:
    """Change fields of a mission (top-level fields of the document; the id and number
    stay). A reward is changed part by part: {"reward": {"money": 900}} keeps the
    respect; a part given as null is taken off ({"reward": {"respect": null}}). The
    changed document must still be valid. Recorded in the override log."""
    entry = ctx.library.open_map(map_id)
    docs = map_missions(entry)
    if mission_id not in docs:
        raise EngineError(NOT_FOUND, f"this map has no mission {mission_id}")
    if {"id", "number"} & set(changes):
        raise EngineError(INVALID_INPUT, "the id and the number of a mission do not change")
    changes = dict(changes)
    if isinstance(changes.get("reward"), dict):
        # The log replays a field whole, so it keeps the merged reward.
        before = docs[mission_id].get("reward")
        merged = {**(before if isinstance(before, dict) else {}), **changes["reward"]}
        changes["reward"] = {k: v for k, v in merged.items() if v is not None}
    doc = {**docs[mission_id], **changes}
    problems = _problems(entry, doc, docs)
    if problems:
        raise _refuse(problems)
    edit = EditLog(entry.edits_path).append("set", sm.LAYER, mission_id, changes, client=ctx.client)
    return {"map_id": entry.map_id, "mission": doc, "edit": {"seq": edit.seq}}


@engine_function()
def remove_mission(ctx: EngineContext, map_id: str, mission_id: str) -> dict[str, Any]:
    """Remove a mission from the map (recorded in the override log; undo works through
    the log). Missions that wait for it are reported, not changed."""
    entry = ctx.library.open_map(map_id)
    docs = map_missions(entry)
    if mission_id not in docs:
        raise EngineError(NOT_FOUND, f"this map has no mission {mission_id}")
    edit = EditLog(entry.edits_path).append("delete", sm.LAYER, mission_id, client=ctx.client)
    waiting = sorted(k for k, d in docs.items() if mission_id in d.get("unlocks_after", ()))
    return {
        "map_id": entry.map_id,
        "removed": mission_id,
        "waiting": waiting,
        "edit": {"seq": edit.seq},
    }


@engine_function(read_only=True)
def compile_mission_dry_run(
    ctx: EngineContext,
    map_id: str,
    mission_id: str | None = None,
    document: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compile a mission (a saved one by id, or a document) into a mission block
    without writing anything: whether it compiles, the problems in plain words, its
    size, the text lines it adds. Heights are left at 0 here; the build puts every
    point without a height on the ground."""
    entry = ctx.library.open_map(map_id)
    docs = map_missions(entry)
    if (mission_id is None) == (document is None):
        raise EngineError(INVALID_INPUT, "give a mission_id or a document, not both")
    if mission_id is not None:
        if mission_id not in docs:
            raise EngineError(NOT_FOUND, f"this map has no mission {mission_id}")
        doc = docs[mission_id]
    else:
        doc = dict(document or {})
        doc.setdefault("id", f"mission:{_slug(str(doc.get('title', '')))}")
        doc.setdefault("number", sm.first_number([d.get("number", 0) for d in docs.values()]))
    numbers = {k: int(d.get("number", 0)) for k, d in docs.items()}
    compiled = sm.compile_mission(doc, half=_half(entry), numbers=numbers)
    entry_ = compiled.entry
    return {
        "map_id": entry.map_id,
        "compiles": entry_ is not None,
        "problems": list(compiled.problems),
        "bytes": len(entry_.block) if entry_ is not None else 0,
        "text": compiled.text,
    }
