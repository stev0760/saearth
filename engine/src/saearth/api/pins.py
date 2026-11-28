"""Pinned places: the user's own teleport spots on one map. Each pin is a hand edit in
the map's override log (layer ``pinned_places``, ``saearth.model.pins``), so it survives
rescans and rebuilds and undo works through the log. The next build writes them into
the places file the runtime plugin's teleport keys read (F7 next, F6 previous)."""

from __future__ import annotations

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
from saearth.model import pins as mp


def _half(entry: MapEntry) -> float:
    return entry.recipe.core_km * 500.0


def map_pins(entry: MapEntry) -> list[mp.Pin]:
    edits = EditLog(entry.edits_path).effective()
    return mp.effective_pins(entry.recipe.settings, edits, _half(entry))


def _free_name(name: str, taken: set[str]) -> str:
    if name not in taken:
        return name
    for n in range(2, 1000):
        tail = f"_{n}"
        candidate = name[: mp.MAX_NAME - len(tail)] + tail
        if candidate not in taken:
            return candidate
    return name


def name_check(entry: MapEntry, name: str, keep: str | None = None) -> dict[str, Any]:
    """Whether ``name`` can name a pin of this map (``keep``: the pin being renamed),
    the reason if not, and a cleaned-up name to offer."""
    taken = {p.name for p in map_pins(entry) if p.id != keep}
    problem = mp.name_problem(name)
    if not problem and name in taken:
        problem = f'Another pin of this map is called "{name}" already.'
    cleaned = mp.clean_pin_name(name) or "place"
    suggestion = _free_name(cleaned, taken)
    return {"name": name, "ok": not problem, "problem": problem, "suggestion": suggestion}


def _checked_name(entry: MapEntry, name: str, keep: str | None = None) -> str:
    check = name_check(entry, name, keep)
    if not check["ok"]:
        raise EngineError(
            INVALID_INPUT,
            check["problem"],
            why="The game's teleport list reads a pin name as one word of small letters "
            "a to z, digits and underscores.",
            fix=f'Use "{check["suggestion"]}" instead, or another name like it.',
            detail=check["suggestion"],
        )
    return name


def _position(entry: MapEntry, x: float, y: float) -> tuple[float, float]:
    half = _half(entry)
    if not (-half <= x <= half and -half <= y <= half):
        raise EngineError(
            INVALID_INPUT,
            f"A pin must lie inside the playable box: x and y within -{half:g}..{half:g}",
        )
    return round(x, 2), round(y, 2)


def _find(entry: MapEntry, pin_id: str) -> mp.Pin:
    pin = next((p for p in map_pins(entry) if p.id == pin_id), None)
    if pin is None:
        raise EngineError(NOT_FOUND, f"this map has no pinned place {pin_id!r}")
    return pin


def _result(entry: MapEntry, pin_id: str, op: str, seq: int) -> dict[str, Any]:
    pin = next((p for p in map_pins(entry) if p.id == pin_id), None)
    return {
        "map_id": entry.map_id,
        "pin": None if pin is None else pin.to_json(),
        "edit": {"seq": seq, "op": op, "layer": mp.LAYER, "feature": pin_id},
    }


@engine_function(read_only=True)
def list_pinned_places(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """The map's pinned places: the user's own teleport spots, each with its stable id,
    name, position in map metres (x east, y north, from the centre) and facing
    (heading_deg, 0 north, counter-clockwise; null: none), and where it comes from
    (edit, or recipe: the older hand-written recipe setting). In game the teleport keys
    (F7 next, F6 previous) go through them after the next build."""
    entry = ctx.library.open_map(map_id)
    return {"map_id": entry.map_id, "pins": [p.to_json() for p in map_pins(entry)]}


@engine_function(read_only=True)
def check_pin_name(
    ctx: EngineContext, map_id: str, name: str, pin_id: str | None = None
) -> dict[str, Any]:
    """Whether a name can be used for a pin of this map (pin_id: the pin being renamed),
    why not in plain words, and a cleaned-up name made from it (any script; the same
    transliteration as map folder ids), free on this map. Changes nothing."""
    return name_check(ctx.library.open_map(map_id), name, pin_id)


@engine_function()
def add_pinned_place(
    ctx: EngineContext,
    map_id: str,
    name: str,
    x: float,
    y: float,
    heading_deg: float | None = None,
) -> dict[str, Any]:
    """Pin a teleport spot on the map at x, y (map metres from the centre, inside the
    playable box), named name (1 to 40 of a-z, 0-9 and _, unique on the map; a refused
    name comes back with a cleaned-up one to use), optionally facing heading_deg (0
    north, counter-clockwise). Recorded in the override log; returns the pin with its
    stable id."""
    entry = ctx.library.open_map(map_id)
    _checked_name(entry, name)
    rx, ry = _position(entry, x, y)
    log = EditLog(entry.edits_path)
    pin_id = mp.new_pin_id(name, rx, ry, len(log.entries()))
    props: dict[str, Any] = {"name": name, "x": rx, "y": ry}
    if heading_deg is not None:
        props["heading_deg"] = round(heading_deg % 360.0, 1)
    edit = log.append("add", mp.LAYER, pin_id, props, client=ctx.client)
    return _result(entry, pin_id, "add", edit.seq)


def _set(ctx: EngineContext, entry: MapEntry, pin: mp.Pin, props: dict[str, Any]) -> dict[str, Any]:
    # A recipe pin is the base the log edits: "set" applies to it as to any base.
    edit = EditLog(entry.edits_path).append("set", mp.LAYER, pin.id, props, client=ctx.client)
    return _result(entry, pin.id, "set", edit.seq)


@engine_function()
def move_pinned_place(
    ctx: EngineContext,
    map_id: str,
    pin_id: str,
    x: float | None = None,
    y: float | None = None,
    heading_deg: float | None = None,
    clear_heading: bool = False,
) -> dict[str, Any]:
    """Move or turn a pinned place: x, y (give both, inside the playable box) and/or
    heading_deg (0 north, counter-clockwise); clear_heading true takes its facing away.
    What is left out stays. Recorded in the override log under the pin's id."""
    entry = ctx.library.open_map(map_id)
    pin = _find(entry, pin_id)
    if (x is None) != (y is None):
        raise EngineError(INVALID_INPUT, "give both x and y, or neither")
    if clear_heading and heading_deg is not None:
        raise EngineError(INVALID_INPUT, "give heading_deg or clear_heading, not both")
    props: dict[str, Any] = {}
    if x is not None and y is not None:
        props["x"], props["y"] = _position(entry, x, y)
    if heading_deg is not None:
        props["heading_deg"] = round(heading_deg % 360.0, 1)
    if clear_heading:
        props["heading_deg"] = None
    if not props:
        raise EngineError(INVALID_INPUT, "give a position (x, y), a heading, or clear_heading")
    return _set(ctx, entry, pin, props)


@engine_function()
def rename_pinned_place(ctx: EngineContext, map_id: str, pin_id: str, name: str) -> dict[str, Any]:
    """Give a pinned place a new name (the same rule as add_pinned_place; a refused
    name comes back with a cleaned-up one). Its id stays. Recorded in the override log."""
    entry = ctx.library.open_map(map_id)
    pin = _find(entry, pin_id)
    _checked_name(entry, name, keep=pin.id)
    return _set(ctx, entry, pin, {"name": name})


@engine_function()
def remove_pinned_place(ctx: EngineContext, map_id: str, pin_id: str) -> dict[str, Any]:
    """Remove a pinned place. Recorded in the override log (undo works through the log),
    so a pin from the recipe setting is removed too without rewriting the recipe."""
    entry = ctx.library.open_map(map_id)
    pin = _find(entry, pin_id)
    edit = EditLog(entry.edits_path).append("delete", mp.LAYER, pin.id, client=ctx.client)
    return {
        "map_id": entry.map_id,
        "removed": pin.to_json(),
        "edit": {"seq": edit.seq, "op": "delete", "layer": mp.LAYER, "feature": pin.id},
    }
