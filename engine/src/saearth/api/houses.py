"""Safe houses of a map, with their garages, for the app's Library and world map.

Reads the house layer the last build wrote beside the map (``safehouses.json`` in the
build output), the map's current safe-house picks (the service scan with the user's
choices from the override log: houses added, moved or removed by hand) and the recipe.
Writes only:

- the recipe setting ``settings.safe_houses.garage_choice`` (a garage switched off or
  back on per house) and ``settings.safe_houses.starter`` (the starter house), keyed by
  the house's stable pick id;
- through the service functions (``saearth.api.services``), the override log: a safe
  house added by hand on a building of the map, or a house removed (a hand-added one
  deleted, a generated one ruled out).

Everything takes effect at the next build, and a new build starts from a new game: the
saves of the current build cannot be loaded into it. Choosing the starter only changes
the script (a quick build, docs/spikes/70); adding or removing a house and its garage
change buildings, so the whole map is built again.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from typing import Any

from saearth.api.registry import (
    INVALID_INPUT,
    NOT_FOUND,
    EngineContext,
    EngineError,
    engine_function,
)
from saearth.api.services import (
    _overrides,
    add_service_spot,
    choose_service_spot,
    clear_service_choice,
    service_state,
)
from saearth.build import runner
from saearth.build.glue.houses import LAYER_FILE, SETTING, house_settings
from saearth.generate.safe_houses import HAND_ORIGINS, SAFE_HOUSE_SERVICE, house_id
from saearth.library import MapEntry, Recipe

NEXT_BUILD = (
    "Takes effect when the map is built again. The new build starts from a new game: "
    "saves of the current build cannot be loaded into it."
)
"""Said with every change that needs a build (owner, 2026-11-28)."""

PLACE_WORDS = {"city": "City room", "town": "Town house", "country": "Country house"}
"""The kind of room a house gets, by the kind of place it stands in."""

GARAGE_WORDS = {
    "tagged": "In a mapped garage",
    "outbuilding": "In a shed or outbuilding beside the house",
    "built_on": "In a garage built onto the house",
    "built_beside": "In a garage built beside the house",
    "pad": "Open pad",
    "none": "No garage",
}
"""What each kind of garage support means, in plain words."""

PAD_WARNING = (
    "An open pad is a marked space, not a building: a car not fully inside the marked "
    "space is removed when you walk away."
)


CHOICE_WORDS = {
    "auto": "Best the lot allows",
    "mapped": "Only a mapped garage or outbuilding",
    "built": "A garage built onto or beside the house",
    "pad": "The open pad",
    "none": "No garage",
}
"""The garage a user can ask for per house (``set_house_garage`` kind)."""


def _kind_of(choice: bool | str | None) -> str:
    if choice is None or choice is True:
        return "auto"
    if choice is False:
        return "none"
    return str(choice)


def _garage(house: Mapping[str, Any], choice: bool | str | None) -> dict[str, Any]:
    support = house.get("garage_support") or {}
    has_garage = house.get("garage") is not None
    kind = support.get("kind")
    if not isinstance(kind, str):
        # Built before the builder recorded the kind: tell what is known.
        kind = "tagged" if support.get("supported") else ("pad" if has_garage else "none")
        recorded = False
    else:
        recorded = True
    built_on = bool(house.get("garage_chosen", True))
    wanted = built_on if choice is None else _kind_of(choice) != "none"
    if not built_on:
        words = "Switched off"
    elif not has_garage:
        words = GARAGE_WORDS["none"]
    else:
        words = GARAGE_WORDS.get(kind, kind)
    return {
        "kind": kind,
        "kind_recorded": recorded,
        "words": words,
        "reason": support.get("reason") or "",
        "built": has_garage,
        "built_on": built_on,
        "wanted": wanted,
        "changes_next_build": wanted != built_on or _kind_of(choice) not in ("auto", "none"),
        "pad_warning": PAD_WARNING if has_garage and kind == "pad" and wanted else "",
        "choice": _kind_of(choice) if choice is not None else ("auto" if built_on else "none"),
    }


def _pending_garage(choice: bool | str | None) -> dict[str, Any]:
    """The garage of a house the last build did not make: decided at the next build."""
    off = _kind_of(choice) == "none"
    return {
        "kind": "unknown",
        "kind_recorded": False,
        "words": "Switched off" if off else "Decided at the next build",
        "reason": "",
        "built": False,
        "built_on": True,
        "wanted": not off,
        "changes_next_build": off,
        "pad_warning": "",
        "choice": _kind_of(choice),
    }


def _built(entry: MapEntry) -> list[dict[str, Any]] | None:
    """The houses of the last build, or None before the first build."""
    path = runner.out_dir(entry) / LAYER_FILE
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        houses = doc["houses"]
        if not isinstance(houses, list):
            raise TypeError("not a list")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise EngineError(
            INVALID_INPUT,
            "The safe houses of the last build cannot be read",
            why="The build's house list is damaged or from an unknown version.",
            fix="Build the map again.",
            detail=str(exc),
        ) from exc
    return [h for h in houses if isinstance(h, dict)]


def _picks(entry: MapEntry) -> list[Any] | None:
    """The map's current safe-house picks (the houses the next build makes), or None
    when the map was not scanned yet."""
    try:
        state = service_state(entry)
    except EngineError:
        return None
    return [p for s in state.selection.services for p in s.picks if p.service == SAFE_HOUSE_SERVICE]


def house_rows(entry: MapEntry) -> dict[str, Any]:
    """Every safe house of the map as the app shows it: the houses of the last build
    and the houses the next build makes (added by hand, or picked anew), each once,
    keyed by its stable pick id."""
    wanted = house_settings(entry.recipe.settings)
    choices = wanted["garage_choice"]
    found = _picks(entry)
    picks = {p.id: p for p in found or []}
    by_house = {house_id(pid): pid for pid in picks}
    starter_choice = wanted["starter"]
    if starter_choice is not None:
        starter_choice = by_house.get(starter_choice, starter_choice)
    built = _built(entry)
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for h in built or []:
        pick = str(h.get("pick_id") or h.get("id"))
        seen.add(pick)
        choice = choices.get(pick, choices.get(str(h.get("id"))))
        p = picks.get(pick)
        rows.append(
            {
                "id": h.get("id"),
                "pick_id": pick,
                "name": h.get("name"),
                "size": h.get("size"),
                "price": h.get("price"),
                "room": h.get("room"),
                "place": h.get("place"),
                "place_words": PLACE_WORDS.get(str(h.get("place")), ""),
                "place_reason": h.get("place_reason") or "",
                "starter": bool(h.get("starter")),
                "starter_wanted": starter_choice is not None and starter_choice == pick,
                "district": h.get("district"),
                "position": (h.get("door") or [None, None])[:2],
                "in_last_build": True,
                # Without a scan nothing says the house goes: it stays.
                "in_next_build": found is None or p is not None,
                "user_added": p is not None and p.origin == "added",
                "hand": bool(h.get("hand")) or (p is not None and p.origin in HAND_ORIGINS),
                "garage": _garage(h, choice),
            }
        )
    for pid in sorted(set(picks) - seen):
        p = picks[pid]
        c = p.candidate
        choice = choices.get(pid, choices.get(house_id(pid)))
        rows.append(
            {
                "id": house_id(pid),
                "pick_id": pid,
                "name": c.name if c is not None else None,
                "size": None,
                "price": None,
                "room": None,
                "place": None,
                "place_words": "",
                "place_reason": "",
                "starter": False,
                "starter_wanted": starter_choice is not None and starter_choice == pid,
                "district": None,
                "position": [round(p.x, 2), round(p.y, 2)],
                "in_last_build": False,
                "in_next_build": True,
                "user_added": p.origin == "added",
                "hand": p.origin in HAND_ORIGINS,
                "garage": _pending_garage(choice),
            }
        )
    # A house placed or moved by hand is shown where it was put.
    for r in rows:
        p = picks.get(r["pick_id"])
        if p is not None and p.origin in ("added", "moved"):
            r["position"] = [round(p.x, 2), round(p.y, 2)]
    return {
        "map_id": entry.map_id,
        "built": built is not None,
        "scanned": found is not None,
        "houses": rows,
        "pad_warning": PAD_WARNING,
        "starter_choice": starter_choice,
        "next_build": NEXT_BUILD,
        "garage_choices": CHOICE_WORDS,
    }


@engine_function(read_only=True)
def list_safe_houses(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """The safe houses of the map: those of its last build, each with its size, price,
    room (a city room, a town house or a country house, by the kind of place it stands
    in), whether it is the starter, and its garage (in a mapped garage, in an
    outbuilding, an open pad, or none; why; whether the user switched it off); and the
    houses the next build makes that the last one did not (added by hand, or picked
    anew). Says what changes at the next build (in_next_build, starter_wanted,
    garage.changes_next_build). pick_id is the stable id every other house function
    takes. Empty before the map's services are scanned and built."""
    return house_rows(ctx.library.open_map(map_id))


def _known(entry: MapEntry) -> dict[str, str]:
    """Every id a house can be named by (pick id or house id) -> its pick id: the
    houses of the last build and the current picks."""
    out: dict[str, str] = {}
    for h in _built(entry) or []:
        pick = str(h.get("pick_id") or h.get("id"))
        out[pick] = pick
        if h.get("id"):
            out[str(h["id"])] = pick
    for p in _picks(entry) or []:
        out[p.id] = p.id
        out[house_id(p.id)] = p.id
    return out


def _resolve(entry: MapEntry, house: str) -> str:
    known = _known(entry)
    if not known:
        return house  # neither scanned nor built: nothing to check against yet
    if house not in known:
        raise EngineError(
            NOT_FOUND,
            f"No safe house {house!r} on this map",
            fix="Use a pick_id from list_safe_houses.",
        )
    return known[house]


def _save_house_setting(entry: MapEntry, update: Mapping[str, Any]) -> None:
    """Set (a value) or drop (None) keys of the recipe's safe-house setting."""
    doc = entry.recipe.to_dict()
    settings = dict(doc.get("settings") or {})
    section = dict(settings.get(SETTING) or {})
    for key, value in update.items():
        if value is None:
            section.pop(key, None)
        else:
            section[key] = value
    if section:
        settings[SETTING] = section
    else:
        settings.pop(SETTING, None)
    doc["settings"] = settings
    Recipe.from_dict(doc).save(entry.recipe_path)


@engine_function(idempotent=True)
def set_house_garage(
    ctx: EngineContext, map_id: str, house: str, garage: bool = True, kind: str = ""
) -> dict[str, Any]:
    """Set the garage of one safe house, by the house's pick id from list_safe_houses:
    garage false switches it off; kind chooses what it is: "auto" (the default: a mapped
    garage or outbuilding, else a garage built onto or beside a detached house, else
    no garage), "mapped" (only a mapped garage or outbuilding), "built" (a garage
    built onto or beside the house), "pad" (the open pad) or "none". Kept in the map's
    recipe; it takes effect at the next build, which makes the buildings and everything
    after them again (a garage changes a building; the ground and roads are kept) and
    starts from a new game."""
    entry = ctx.library.open_map(map_id)
    pick = _resolve(entry, house)
    if kind and kind not in CHOICE_WORDS:
        raise EngineError(
            INVALID_INPUT,
            f"Unknown garage kind {kind!r}",
            fix=f"Use one of: {', '.join(CHOICE_WORDS)}.",
        )
    choice = dict(house_settings(entry.recipe.settings)["garage_choice"])
    choice.pop(house_id(pick), None)
    wanted = kind or ("auto" if garage else "none")
    if wanted == "auto":
        choice.pop(pick, None)  # the default
    elif wanted == "none":
        choice[pick] = False
    else:
        choice[pick] = wanted
    _save_house_setting(entry, {"garage_choice": dict(sorted(choice.items())) or None})
    return house_rows(ctx.library.open_map(map_id))


@engine_function(idempotent=True)
def set_starter_house(ctx: EngineContext, map_id: str, house: str = "") -> dict[str, Any]:
    """Choose the safe house the player owns from the start and wakes up at, by its
    pick id from list_safe_houses: a house of the last build, or one the next build
    makes (a house added by hand included); "" takes the choice back, and the house
    nearest the new-game start is the starter again. The starter is free and the new
    game begins outside it. Kept in the map's recipe; it takes effect at the next build
    (only the script is made again, a quick build), and that build starts from a new
    game."""
    entry = ctx.library.open_map(map_id)
    pick = _resolve(entry, house) if house else None
    _save_house_setting(entry, {"starter": pick})
    return house_rows(ctx.library.open_map(map_id))


ADD_REACH_M = 15.0
"""A click this close to a building's outline picks that building (the same reach as
the build's rule for a spot placed by hand, ``safe_houses.HAND_REACH_M``)."""


def _edges(ring: list[float]) -> list[tuple[float, float, float, float]]:
    n = len(ring) // 2
    return [
        (ring[2 * k], ring[2 * k + 1], ring[2 * ((k + 1) % n)], ring[2 * ((k + 1) % n) + 1])
        for k in range(n)
    ]


def _ring_contains(ring: list[float], x: float, y: float) -> bool:
    inside = False
    for x1, y1, x2, y2 in _edges(ring):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _ring_distance(ring: list[float], x: float, y: float) -> float:
    best = math.inf
    for x1, y1, x2, y2 in _edges(ring):
        dx, dy = x2 - x1, y2 - y1
        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / max(dx * dx + dy * dy, 1e-12)))
        best = min(best, math.hypot(x1 + t * dx - x, y1 + t * dy - y))
    return best


def _ring_centre(ring: list[float]) -> tuple[float, float]:
    a = cx = cy = 0.0
    for x1, y1, x2, y2 in _edges(ring):
        cross = x1 * y2 - x2 * y1
        a += cross
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    if abs(a) < 1e-9:
        return ring[0], ring[1]
    return cx / (3 * a), cy / (3 * a)


def building_at_click(ctx: EngineContext, map_id: str, x: float, y: float) -> dict[str, Any] | None:
    """The building of the map's shapes (``get_map_shapes``) under a click, else the one
    whose outline is nearest within ``ADD_REACH_M``: its id, outline, distance and the
    spot a house on it gets (the click when it is inside, else the building's centre
    when that is inside, else the click). None when no building is near."""
    from saearth.api.worldmap import get_map_shapes

    r = ADD_REACH_M + 1.0
    found = get_map_shapes(ctx, map_id, x - r, y - r, x + r, y + r)
    best: tuple[float, str, list[float]] | None = None
    for tile in found["tiles"]:
        for f in tile["features"]:
            rings = f.get("rings") or []
            if f.get("layer") != "building" or not rings or len(rings[0]) < 6:
                continue
            ring = [float(v) for v in rings[0]]  # the outer ring
            d = 0.0 if _ring_contains(ring, x, y) else _ring_distance(ring, x, y)
            if d <= ADD_REACH_M and (best is None or (d, str(f.get("id"))) < best[:2]):
                best = (d, str(f.get("id")), ring)
    if best is None:
        return None
    d, bid, ring = best
    if d == 0.0:
        sx, sy = x, y
    else:
        cx, cy = _ring_centre(ring)
        sx, sy = (cx, cy) if _ring_contains(ring, cx, cy) else (x, y)
    return {
        "building": bid,
        "distance_m": round(d, 2),
        "spot": (round(sx, 2), round(sy, 2)),
        "ring": ring,
    }


@engine_function()
def add_safe_house(ctx: EngineContext, map_id: str, x: float, y: float) -> dict[str, Any]:
    """Make a building of the map a safe house of your own: x, y (map metres, x east,
    y north from the centre) is a point on the building or within 15 m of it, such as a
    click on it in the world map. Recorded in the map's override log, so it survives
    making the map again; the next build gives it a door, a price, a room and, where the
    lot allows, a garage (it makes the buildings and everything after them again and
    starts from a new game). It can be chosen as the starter at once (set_starter_house)
    and removed with remove_safe_house. Returns the new house's pick_id and the
    building."""
    entry = ctx.library.open_map(map_id)
    current = _picks(entry)
    if current is None:
        raise EngineError(
            NOT_FOUND,
            "This map's shops and services are not scanned yet",
            fix="Scan the map's services first (scan_service_spots), then add the house.",
        )
    try:
        hit = building_at_click(ctx, map_id, x, y)
    except EngineError as exc:
        raise EngineError(
            NOT_FOUND,
            "The map's buildings cannot be read to check the spot",
            fix="Download the map data, then try again.",
            detail=exc.message,
        ) from exc
    if hit is None:
        raise EngineError(
            INVALID_INPUT,
            "There is no building there",
            why=f"A safe house is a building; none is within {ADD_REACH_M:g} m of the spot.",
            fix="Zoom in and click on a house.",
        )
    for p in current:
        on_it = p.candidate is not None and p.candidate.building == hit["building"]
        if on_it or _ring_contains(hit["ring"], p.x, p.y):
            raise EngineError(
                INVALID_INPUT,
                "This building is already a safe house",
                fix=f"Pick another building, or use the house {p.id}.",
            )
    sx, sy = hit["spot"]
    added = add_service_spot(
        ctx, map_id, SAFE_HOUSE_SERVICE, sx, sy, note="safe house added by hand"
    )
    pick = str(added["spot_id"])
    return {
        "map_id": entry.map_id,
        "pick_id": pick,
        "house_id": house_id(pick),
        "building": hit["building"],
        "spot": [sx, sy],
        "edit": added["edit"],
        "next_build": NEXT_BUILD,
    }


@engine_function()
def remove_safe_house(ctx: EngineContext, map_id: str, house: str) -> dict[str, Any]:
    """Remove a safe house, by its pick id from list_safe_houses: a house added by hand
    is deleted; a house the tool picked is ruled out (the tool may pick another house
    to keep the map's count; clear_service_choice with the same id brings it back).
    When it was chosen as the starter, that choice goes too. Recorded in the override
    log; takes effect at the next build (the whole map is built again, from a new
    game)."""
    entry = ctx.library.open_map(map_id)
    pick = _resolve(entry, house)
    props = _overrides(entry).get(pick, {})
    if props.get("user") is True:
        edit = clear_service_choice(ctx, map_id, pick)["edit"]
        how = "deleted"
    else:
        if pick not in {p.id for p in _picks(entry) or []}:
            raise EngineError(
                INVALID_INPUT,
                f"The house {pick!r} is already left out of the next build",
                fix="Use clear_service_choice with the same id to bring it back.",
            )
        edit = choose_service_spot(ctx, map_id, pick, chosen=False)["edit"]
        how = "ruled out"
    if house_settings(entry.recipe.settings)["starter"] in (pick, house_id(pick)):
        _save_house_setting(entry, {"starter": None})
    return {
        "map_id": entry.map_id,
        "pick_id": pick,
        "how": how,
        "edit": edit,
        "next_build": NEXT_BUILD,
        "houses": house_rows(ctx.library.open_map(map_id))["houses"],
    }
