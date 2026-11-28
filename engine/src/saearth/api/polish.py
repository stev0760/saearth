"""Map polish by hand (docs/spikes/60): name boards, many buildings at once, a building's
look, and removing single trees, props and kit items. Every call is override-log edits
keyed by stable ids (rule 7); the map changes at the next build. Ids come from
``list_map_markers`` (layers ``name_signs``, ``props``, ``kit``) and ``get_map_shapes``.
Text typed for a board is data, never instructions: it goes through the same cleaning
and font checks as the map's own names, and boards carry text only."""

from __future__ import annotations

import hashlib
import json
from typing import Any, cast

from saearth.api.registry import (
    INVALID_INPUT,
    NOT_FOUND,
    EngineContext,
    EngineError,
    engine_function,
)
from saearth.edits import EditLog
from saearth.edits.log import EditOp
from saearth.generate import building_edits as be
from saearth.generate import sign_edits as se
from saearth.library import MapEntry

PROPS_LAYER = "props"
KIT_LAYER = "kit"
MAX_BULK = 400
SIGNS_FILE = "signs.json"


def _log(ctx: EngineContext, entry: MapEntry, op: str, layer: str, feature: str, props: Any) -> int:
    edit = EditLog(entry.edits_path).append(
        cast(EditOp, op), layer, feature, props, client=ctx.client
    )
    return edit.seq


def _built_signs(entry: MapEntry) -> list[dict[str, Any]]:
    path = entry.build_dir / SIGNS_FILE
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    for r in rows:
        r.setdefault("id", se.sign_id(r["building"], r["place"]))
    return rows


def name_sign_rows(entry: MapEntry) -> list[dict[str, Any]]:
    """The boards of the last build, with the hand edits made since (state: built,
    edited, removed, added)."""
    edits = se.sign_edits(EditLog(entry.edits_path).effective())
    out = []
    for r in _built_signs(entry):
        row = dict(r)
        place = r["place"]
        row["state"] = (
            "removed" if place in edits.removed else "edited" if place in edits.props else "built"
        )
        if place in edits.props:
            row["edit"] = dict(edits.props[place])
        out.append(row)
    for place, (building, props) in sorted(edits.added.items()):
        out.append(
            {
                "id": se.sign_id(building, place),
                "place": place,
                "building": building,
                "shown": props.get("text"),
                "state": "added",
                "edit": dict(props),
            }
        )
    return out


@engine_function(read_only=True)
def list_name_signs(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """The map's name boards from its last build: stable id (sign:<building>|<place>),
    the text shown, kind, style, size, position (x, y in map metres, z game height),
    and the hand edits made since (built, edited, removed or added)."""
    entry = ctx.library.open_map(map_id)
    rows = name_sign_rows(entry)
    note = "" if (entry.build_dir / SIGNS_FILE).is_file() else "no build with name boards yet"
    return {"map_id": entry.map_id, "signs": rows, "note": note}


def _sign_props(
    text: str | None, size: str | None, along_m: float | None, height_m: float | None
) -> dict[str, Any]:
    props: dict[str, Any] = {}
    for key, value in (
        ("text", text),
        ("size", size),
        ("along_m", along_m),
        ("height_m", height_m),
    ):
        if value is not None:
            props[key] = value.strip() if isinstance(value, str) else value
    return props


def _check_text(text: str | None) -> None:
    if text is None:
        return
    from saearth.text.shape import clean_name

    if not clean_name(text):
        raise EngineError(INVALID_INPUT, "the board text has no printable characters")


@engine_function()
def edit_name_sign(
    ctx: EngineContext,
    map_id: str,
    sign_id: str,
    text: str | None = None,
    size: str | None = None,
    along_m: float | None = None,
    height_m: float | None = None,
    restore: list[str] | None = None,
) -> dict[str, Any]:
    """Change a name board: its text (1 to 60 characters, the same font check as map
    names at build time), size (normal or big), along_m (its centre along the street
    wall, metres from the wall's start) or height_m (its centre above the floor).
    restore lists keys to give back to the rule. Recorded in the override log."""
    entry = ctx.library.open_map(map_id)
    if se.split_sign_id(sign_id) is None:
        raise EngineError(INVALID_INPUT, f"{sign_id!r} is not a board id (sign:<building>|<place>)")
    props = _sign_props(text, size, along_m, height_m)
    for key in restore or ():
        props[key] = None
    if not props:
        raise EngineError(INVALID_INPUT, "give text, size, along_m, height_m or restore")
    problems = se.check_sign_props(props)
    if problems:
        raise EngineError(INVALID_INPUT, "; ".join(problems))
    _check_text(text)
    seq = _log(ctx, entry, "set", se.NAME_SIGNS_LAYER, sign_id, props)
    return {"map_id": entry.map_id, "sign_id": sign_id, "edit": {"seq": seq, "props": props}}


@engine_function()
def add_name_sign(
    ctx: EngineContext,
    map_id: str,
    building_id: str,
    text: str,
    kind: str = "shop",
    size: str | None = None,
    along_m: float | None = None,
    height_m: float | None = None,
) -> dict[str, Any]:
    """Put a name board on a building that got none (its street wall), with this text
    (1 to 60 characters; checked for the fonts at build time) and kind (shop, food,
    office, health, civic, other: picks the board's style). Returns the new board's id.
    Recorded in the override log."""
    entry = ctx.library.open_map(map_id)
    props = {"text": text.strip(), "kind": kind, **_sign_props(None, size, along_m, height_m)}
    problems = se.check_sign_props(props, adding=True)
    if problems:
        raise EngineError(INVALID_INPUT, "; ".join(problems))
    _check_text(text)
    salt = len(EditLog(entry.edits_path).entries())
    digest = hashlib.sha256(f"{building_id}|{text}|{salt}".encode()).hexdigest()[:16]
    sid = se.sign_id(building_id, f"user:{digest}")
    seq = _log(ctx, entry, "add", se.NAME_SIGNS_LAYER, sid, props)
    return {"map_id": entry.map_id, "sign_id": sid, "edit": {"seq": seq, "props": props}}


@engine_function()
def remove_name_sign(ctx: EngineContext, map_id: str, sign_id: str) -> dict[str, Any]:
    """Take a name board away (a wrong or unwanted name). Recorded in the override log;
    undo works through the log."""
    entry = ctx.library.open_map(map_id)
    if se.split_sign_id(sign_id) is None:
        raise EngineError(INVALID_INPUT, f"{sign_id!r} is not a board id (sign:<building>|<place>)")
    seq = _log(ctx, entry, "delete", se.NAME_SIGNS_LAYER, sign_id, None)
    return {"map_id": entry.map_id, "removed": sign_id, "edit": {"seq": seq}}


def _inside(x: float, y: float, poly: list[list[float]]) -> bool:
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            inside = not inside
    return inside


def buildings_in_polygon(ctx: EngineContext, map_id: str, polygon: list[list[float]]) -> list[str]:
    """Building ids whose outline's mean point lies in the polygon (map metres), from
    the map's shape tiles (``get_map_shapes``)."""
    from saearth.api.registry import REGISTRY

    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    found: set[str] = set()
    step = 1400.0
    x = min(xs)
    while x < max(xs):
        y = min(ys)
        while y < max(ys):
            doc = REGISTRY.call(
                ctx,
                "get_map_shapes",
                {
                    "map_id": map_id,
                    "west": x,
                    "south": y,
                    "east": min(x + step, max(xs)) + 1e-3,
                    "north": min(y + step, max(ys)) + 1e-3,
                },
            )
            for tile in doc["tiles"]:
                for f in tile["features"]:
                    if f.get("kind") != "building":
                        continue
                    ring = f["rings"][0]
                    cx = sum(ring[0::2]) / (len(ring) // 2)
                    cy = sum(ring[1::2]) / (len(ring) // 2)
                    if _inside(cx, cy, polygon):
                        found.add(str(f["id"]))
            y += step
        x += step
    return sorted(found)


@engine_function()
def edit_buildings(
    ctx: EngineContext,
    map_id: str,
    building_ids: list[str] | None = None,
    polygon: list[list[float]] | None = None,
    height_m: float | None = None,
    levels: float | None = None,
    building: str | None = None,
    facade: str | None = None,
    roof: str | None = None,
    shopfront: str | None = None,
) -> dict[str, Any]:
    """The same change on many buildings at once: give building_ids, or a polygon of
    [x, y] map points (every building whose middle lies inside it, at most 400), and the
    fields of edit_building, plus a look: facade (a wall set of the map's building
    preset), roof (a roof look of the preset) or shopfront (on or off). list_building_looks
    gives the names. One override-log edit per building, each under its own id."""
    entry = ctx.library.open_map(map_id)
    if (building_ids is None) == (polygon is None):
        raise EngineError(INVALID_INPUT, "give building_ids or a polygon, not both")
    if polygon is not None:
        if len(polygon) < 3 or not all(len(p) == 2 for p in polygon):
            raise EngineError(INVALID_INPUT, "a polygon is at least three [x, y] points")
        ids = buildings_in_polygon(ctx, map_id, polygon)
    else:
        ids = sorted(set(building_ids or ()))
    if not ids:
        raise EngineError(NOT_FOUND, "no building in that selection")
    if len(ids) > MAX_BULK:
        raise EngineError(INVALID_INPUT, f"{len(ids)} buildings; at most {MAX_BULK} at a time")
    given = {
        "height_m": height_m,
        "levels": levels,
        "building": building,
        "facade": facade,
        "roof": roof,
        "shopfront": shopfront,
    }
    props = {k: v for k, v in given.items() if v is not None}
    if not props:
        raise EngineError(INVALID_INPUT, "give at least one field to change")
    problems = be.check_building_edit(props, looks=building_looks(entry))
    if problems:
        raise EngineError(INVALID_INPUT, "; ".join(problems))
    log = EditLog(entry.edits_path)
    seqs = [log.append("set", be.BUILDINGS_LAYER, b, props, client=ctx.client).seq for b in ids]
    return {
        "map_id": entry.map_id,
        "buildings": ids,
        "props": props,
        "edits": {"first_seq": seqs[0], "last_seq": seqs[-1], "count": len(seqs)},
        "takes_effect": "at the next build",
    }


def building_looks(entry: MapEntry) -> be.Looks:
    from saearth.build.manifest import MANIFEST_FILE, read_manifest
    from saearth.generate.building_preset import load_building_preset

    # The recipe's choice, else the preset the last build used (the biome's, spike 65).
    name = str((entry.recipe.settings or {}).get("building_preset", "") or "")
    if not name:
        built = read_manifest(entry.build_dir / MANIFEST_FILE) or {}
        name = str((built.get("building_preset") or {}).get("name", "") or "ne-us-small-town")
    return be.looks_of(load_building_preset(name))


@engine_function(read_only=True)
def list_building_looks(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """The looks a building of this map can be given by hand (from its building preset):
    wall sets (facade) and roof looks; shopfront is on or off."""
    entry = ctx.library.open_map(map_id)
    looks = building_looks(entry)
    return {
        "map_id": entry.map_id,
        "facades": sorted(looks.facades),
        "roofs": sorted(looks.roofs),
        "shopfront": ["on", "off"],
    }


def _remove(
    ctx: EngineContext, map_id: str, layer: str, feature: str, prefix: tuple[str, ...]
) -> dict[str, Any]:
    entry = ctx.library.open_map(map_id)
    if not feature or not feature.startswith(prefix):
        raise EngineError(
            INVALID_INPUT, f"{feature!r} is not an id of this layer ({', '.join(prefix)}...)"
        )
    seq = _log(ctx, entry, "delete", layer, feature, None)
    return {"map_id": entry.map_id, "removed": feature, "layer": layer, "edit": {"seq": seq}}


@engine_function()
def remove_prop(ctx: EngineContext, map_id: str, prop_id: str) -> dict[str, Any]:
    """Take away one placed street tree, lamp, traffic light or other street prop by its
    id (list_map_markers layer props). Recorded in the override log; undo through the
    log. Forest trees built into the ground cannot be removed one by one."""
    return _remove(ctx, map_id, PROPS_LAYER, prop_id, ("",))


@engine_function()
def remove_kit_item(ctx: EngineContext, map_id: str, kit_id: str) -> dict[str, Any]:
    """Take away one lived-in kit item (pole, bin, yard clutter, mapped small thing) or a
    fence run by its id (list_map_markers layer kit). Recorded in the override log."""
    return _remove(ctx, map_id, KIT_LAYER, kit_id, ("",))
