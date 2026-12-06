"""Direct hand edits of buildings and roads (docs/spikes/60): what a findings fix can
do, available by feature id for map polish. Each call is one entry in the override log
keyed by the feature's stable id (rule 7); the map changes at the next build, and an
edit the build cannot apply (the feature is gone, a bad value) is reported there as an
orphan. Feature ids come from ``get_map_shapes`` or ``list_map_markers``."""

from __future__ import annotations

import re
from typing import Any, cast

from saearth.api.registry import INVALID_INPUT, EngineContext, EngineError, engine_function
from saearth.edits import EditLog
from saearth.edits.log import EditOp
from saearth.generate import building_edits as be
from saearth.generate import road_edits as re_

_BUILDING_ID = re.compile(r"(osm:(way|relation)/\d+(#\d+)?|gers:[0-9a-fA-F-]{8,64})")
_EDGE_ID = re.compile(r"osm:way/\d+#\d+")


def _append(
    ctx: EngineContext, map_id: str, op: str, layer: str, feature: str, props: dict[str, Any] | None
) -> dict[str, Any]:
    entry = ctx.library.open_map(map_id)
    edit = EditLog(entry.edits_path).append(
        cast(EditOp, op), layer, feature, props, client=ctx.client
    )
    return {
        "map_id": entry.map_id,
        "edit": {"seq": edit.seq, "op": op, "layer": layer, "feature": feature, "props": props},
        "takes_effect": "at the next build",
    }


def _building(building_id: str) -> str:
    if not _BUILDING_ID.fullmatch(building_id):
        raise EngineError(
            INVALID_INPUT,
            f"{building_id!r} is not a building id (osm:way/<n>, osm:relation/<n> or gers:<id>)",
            fix="Find the building's id with get_map_shapes.",
        )
    return building_id


@engine_function()
def edit_building(
    ctx: EngineContext,
    map_id: str,
    building_id: str,
    height_m: float | None = None,
    levels: float | None = None,
    building: str | None = None,
    restore: list[str] | None = None,
) -> dict[str, Any]:
    """Change what the generator decides a building from: its height in metres (1 to
    300), its storeys (1 to 80) or its building value (house, retail, hospital,
    university, church, ... ; bigbox for one big store behind its parking lot, plaza for
    a strip of shop units; the class and look follow from it). restore lists keys
    (height_m, levels, building) to give back to the map data. Recorded in the override
    log under the building's id; applied at the next build."""
    _building(building_id)
    props: dict[str, Any] = {}
    for key, value in (("height_m", height_m), ("levels", levels), ("building", building)):
        if value is not None:
            props[key] = value
    for key in restore or ():
        props[key] = None
    if not props:
        raise EngineError(INVALID_INPUT, "give height_m, levels, building or restore")
    problems = be.check_building_edit(props)
    if problems:
        raise EngineError(INVALID_INPUT, "; ".join(problems))
    return _append(ctx, map_id, "set", be.BUILDINGS_LAYER, building_id, props)


@engine_function()
def remove_building(ctx: EngineContext, map_id: str, building_id: str) -> dict[str, Any]:
    """Leave a building out of the map (a stray or duplicate footprint). Recorded in the
    override log; undo works through the log."""
    _building(building_id)
    return _append(ctx, map_id, "delete", be.BUILDINGS_LAYER, building_id, None)


@engine_function()
def edit_road(
    ctx: EngineContext,
    map_id: str,
    edge_id: str,
    lanes_forward: int | None = None,
    lanes_backward: int | None = None,
    width_m: float | None = None,
    bridge: bool | None = None,
    tunnel: bool | None = None,
    layer: int | None = None,
    deck: str | None = None,
) -> dict[str, Any]:
    """Change a road edge (id osm:way/<n>#<k> from get_map_shapes): lanes each way (0 to
    6), drawn width in metres (3 to 40), bridge, tunnel, layer (-5 to 5) or deck (auto,
    keep, ground: overrides the bridge rule). What is left out stays. Recorded in the
    override log; applied at the next build."""
    if not _EDGE_ID.fullmatch(edge_id):
        raise EngineError(INVALID_INPUT, f"{edge_id!r} is not a road edge id (osm:way/<n>#<k>)")
    given = {
        "lanes_forward": lanes_forward,
        "lanes_backward": lanes_backward,
        "width_m": width_m,
        "bridge": bridge,
        "tunnel": tunnel,
        "layer": layer,
        "deck": deck,
    }
    props = {k: v for k, v in given.items() if v is not None}
    if not props:
        raise EngineError(INVALID_INPUT, "give at least one road property to change")
    bad = [why for k, v in props.items() if (why := re_._check(k, v))]
    if bad:
        raise EngineError(INVALID_INPUT, "; ".join(bad))
    return _append(ctx, map_id, "set", re_.ROADS_LAYER, edge_id, props)


@engine_function()
def remove_road(ctx: EngineContext, map_id: str, edge_id: str) -> dict[str, Any]:
    """Leave a road edge out of the map (id osm:way/<n>#<k>). Recorded in the override
    log; applied at the next build."""
    if not _EDGE_ID.fullmatch(edge_id):
        raise EngineError(INVALID_INPUT, f"{edge_id!r} is not a road edge id (osm:way/<n>#<k>)")
    return _append(ctx, map_id, "delete", re_.ROADS_LAYER, edge_id, None)
