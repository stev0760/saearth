"""Gang territory engine functions: the stock gang slots, each zone box's holder by rule
with hand edits, and setting or clearing a zone's gang (``saearth.generate.gangs``).

Zone boxes come from the map's last build (``model/zones.json``, written by the build
when zones are on). Before a first build they are previewed from cached map data with
the same zone stage, without the water bodies (those need the terrain); boxes can then
still change at the build, so an edit is best keyed by the district id, which is stable.
The new-game start of the preview is the map centre. Edits go into the override log
(layer ``gang_zones``) and take effect at the next build with gangs or missions on."""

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
from saearth.edits import EditLog
from saearth.generate import gangs as gg
from saearth.library import Library, MapEntry

__all__ = ["ZONES_FILE", "zone_boxes", "zones_path"]

ZONES_FILE = "zones.json"


def zones_path(entry: MapEntry) -> Path:
    return entry.model_dir / ZONES_FILE


def write_zones(entry_model_dir: Path, plan: Any, start: tuple[float, float] | None) -> Path:
    """The build's record of its zone boxes and start (read by these functions)."""
    path = Path(entry_model_dir) / ZONES_FILE
    doc = {
        "format": 1,
        "kind": "zones",
        "start": [round(start[0], 2), round(start[1], 2)] if start is not None else None,
        "boxes": [gg.ZoneBox.of(z).__dict__ for z in plan.zones],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _preview(library: Library, entry: MapEntry) -> list[gg.ZoneBox]:
    from saearth.build import cached
    from saearth.build.glue import mapextras
    from saearth.generate import props as gprops
    from saearth.model import coords

    frame = coords.LocalFrame(*entry.recipe.center)
    half = coords.CORE_HALF_M
    extent = (-half, half)
    try:
        props = gprops.build_prop_features(
            cached.prop_data(library.cache_dir, frame, extent).raw, frame, extent
        )
        plan, _ = mapextras.build_zone_plan(  # type: ignore[no-untyped-call]
            frame, extent, library.root, props, None
        )
    except (OSError, KeyError, ValueError) as exc:
        raise EngineError(
            NOT_FOUND,
            f"the zones of {entry.map_id!r} cannot be worked out: {exc}",
            fix="Download the map's data (or build it once) and try again.",
        ) from exc
    return [gg.ZoneBox.of(z) for z in plan.zones]


def zone_boxes(
    library: Library, entry: MapEntry
) -> tuple[list[gg.ZoneBox], tuple[float, float] | None, str]:
    """(boxes, new-game start, source): ``build`` or ``preview``."""
    path = zones_path(entry)
    if path.is_file():
        doc = json.loads(path.read_text(encoding="utf-8"))
        start = tuple(doc["start"]) if doc.get("start") else None
        boxes = [gg.ZoneBox(**b) for b in doc["boxes"]]
        return boxes, (float(start[0]), float(start[1])) if start else None, "build"
    return _preview(library, entry), (0.0, 0.0), "preview"


def _summary(found: list[gg.ZoneHolder]) -> list[dict[str, Any]]:
    by: dict[str, dict[str, Any]] = {}
    for h in found:
        d = by.setdefault(
            h.box.district,
            {"district": h.box.district, "name": h.box.name, "boxes": 0, "gangs": {}},
        )
        d["boxes"] += 1
        d["gangs"][h.gang] = d["gangs"].get(h.gang, 0) + 1
    return [by[k] for k in sorted(by)]


@engine_function(read_only=True)
def list_gangs(ctx: EngineContext) -> dict[str, Any]:
    """The stock game's ten gang slots: id, key, name, stock ped models, radar colour,
    whether the slot takes part in gang wars and turf colours (Ballas, Grove, Vagos
    only), and the rule's default holder per zone kind."""
    rule = gg._table()["rule"]
    return {
        "gangs": [g.to_json() for g in gg.gangs()],
        "player_gang": rule["player"]["gang"],
        "rule": {"kinds": rule["kinds"], "player": rule["player"]},
    }


@engine_function(read_only=True)
def list_gang_zones(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """Every zone box of the map with its gang and strength and where that comes from
    (rule, start: the player's gang at the new-game start, hand, district), plus a
    summary per district. ``source`` says whether the boxes are the last build's or a
    preview from cached data (boxes may still change at the first build)."""
    entry = ctx.library.open_map(map_id)
    boxes, start, source = zone_boxes(ctx.library, entry)
    found, notes = gg.holders(boxes, start, EditLog(entry.edits_path).effective())
    return {
        "map_id": entry.map_id,
        "source": source,
        "start": list(start) if start else None,
        "zones": [h.to_json() for h in found],
        "districts": _summary(found),
        "notes": notes,
    }


def _target(ctx: EngineContext, entry: MapEntry, zone: str) -> None:
    boxes, _, _ = zone_boxes(ctx.library, entry)
    if zone not in {b.id for b in boxes} | {b.district for b in boxes}:
        raise EngineError(
            NOT_FOUND,
            f"this map has no zone or district {zone}",
            fix="Use a zone or district id from list_gang_zones.",
        )


@engine_function()
def set_zone_gang(
    ctx: EngineContext, map_id: str, zone: str, gang: str, strength: int | None = None
) -> dict[str, Any]:
    """Give a zone box (its zone id) or every box of a district (its district id) to a
    gang (a key from list_gangs, or none), with a strength 0 to 255 (left out: the
    gang's default). Recorded in the override log; the next build with gangs or missions
    on sets it in the game's zone info at a new game."""
    entry = ctx.library.open_map(map_id)
    problems = gg.check_edit(gang, strength)
    if problems:
        raise EngineError(INVALID_INPUT, " ".join(problems))
    _target(ctx, entry, zone)
    props: dict[str, Any] = {"gang": gang, "strength": strength}
    edit = EditLog(entry.edits_path).append("set", gg.LAYER, zone, props, client=ctx.client)
    after = list_gang_zones(ctx, map_id)
    changed = [z for z in after["zones"] if zone in (z["zone"], z["district"])]
    return {"map_id": entry.map_id, "zones": changed, "edit": {"seq": edit.seq}}


@engine_function()
def clear_zone_gang(ctx: EngineContext, map_id: str, zone: str) -> dict[str, Any]:
    """Return a zone box or a district to the rule's default holder (the hand gang and
    strength are cleared in the override log; undo brings them back)."""
    entry = ctx.library.open_map(map_id)
    _target(ctx, entry, zone)
    edit = EditLog(entry.edits_path).append(
        "set", gg.LAYER, zone, {"gang": None, "strength": None}, client=ctx.client
    )
    after = list_gang_zones(ctx, map_id)
    changed = [z for z in after["zones"] if zone in (z["zone"], z["district"])]
    return {"map_id": entry.map_id, "zones": changed, "edit": {"seq": edit.seq}}
