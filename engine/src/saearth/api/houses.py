"""Safe houses of a built map, with their garages, for the app's Library.

Reads the house layer the last build wrote beside the map (``safehouses.json`` in the
build output) and the map's recipe; writes only the recipe setting
``settings.safe_houses.garage_choice`` (a garage switched off or back on per house,
keyed by the house's stable pick id), which takes effect at the next build
(``saearth.build.glue.houses``).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from saearth.api.registry import (
    INVALID_INPUT,
    NOT_FOUND,
    EngineContext,
    EngineError,
    engine_function,
)
from saearth.build import runner
from saearth.build.glue.houses import LAYER_FILE, SETTING, house_settings
from saearth.library import Recipe

GARAGE_WORDS = {
    "tagged": "In a mapped garage",
    "outbuilding": "In a shed or outbuilding beside the house",
    "pad": "Open pad",
    "none": "No garage",
}
"""What each kind of garage support means, in plain words."""

PAD_WARNING = (
    "An open pad is a marked space, not a building: a car not fully inside the marked "
    "space is removed when you walk away."
)


def _garage(house: Mapping[str, Any], choice: bool | None) -> dict[str, Any]:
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
    wanted = built_on if choice is None else choice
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
        "changes_next_build": wanted != built_on,
        "pad_warning": PAD_WARNING if has_garage and kind == "pad" and wanted else "",
    }


@engine_function(read_only=True)
def list_safe_houses(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """The safe houses of the map's last build: each with its size, price, whether it
    is the starter, and its garage (in a mapped garage, in an outbuilding, an open pad,
    or none; why; whether the user switched it off), and whether a garage choice made
    since takes effect at the next build. Empty before the first build."""
    entry = ctx.library.open_map(map_id)
    path = runner.out_dir(entry) / LAYER_FILE
    wanted = house_settings(entry.recipe.settings)
    choices = wanted["garage_choice"]
    starter_choice = wanted["starter"]
    if not path.is_file():
        return {
            "map_id": entry.map_id,
            "built": False,
            "houses": [],
            "pad_warning": PAD_WARNING,
            "starter_choice": starter_choice,
        }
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
    out = []
    for h in houses:
        if not isinstance(h, dict):
            continue
        pick = str(h.get("pick_id") or h.get("id"))
        choice = choices.get(pick, choices.get(str(h.get("id"))))
        out.append(
            {
                "id": h.get("id"),
                "pick_id": pick,
                "name": h.get("name"),
                "size": h.get("size"),
                "price": h.get("price"),
                "starter": bool(h.get("starter")),
                # The user picked this house as the starter for the next build.
                "starter_wanted": starter_choice is not None
                and starter_choice in (pick, str(h.get("id"))),
                "district": h.get("district"),
                "position": (h.get("door") or [None, None])[:2],
                "garage": _garage(h, choice if isinstance(choice, bool) else None),
            }
        )
    return {
        "map_id": entry.map_id,
        "built": True,
        "houses": out,
        "pad_warning": PAD_WARNING,
        "starter_choice": starter_choice,
    }


@engine_function(idempotent=True)
def set_house_garage(ctx: EngineContext, map_id: str, house: str, garage: bool) -> dict[str, Any]:
    """Switch the garage of one safe house off (garage false) or back on, by the house's
    pick id from list_safe_houses. Kept in the map's recipe; it takes effect at the next
    build."""
    entry = ctx.library.open_map(map_id)
    known = {str(h["pick_id"]) for h in list_safe_houses(ctx, map_id)["houses"]}
    if known and house not in known:
        raise EngineError(
            NOT_FOUND,
            f"No safe house {house!r} in the last build",
            fix="Use a pick id from list_safe_houses.",
        )
    doc = entry.recipe.to_dict()
    settings = dict(doc.get("settings") or {})
    section = dict(settings.get(SETTING) or {})
    choice = dict(section.get("garage_choice") or {})
    if garage:
        choice.pop(house, None)  # on is the default
    else:
        choice[house] = False
    if choice:
        section["garage_choice"] = dict(sorted(choice.items()))
    else:
        section.pop("garage_choice", None)
    if section:
        settings[SETTING] = section
    else:
        settings.pop(SETTING, None)
    doc["settings"] = settings
    Recipe.from_dict(doc).save(entry.recipe_path)
    out: dict[str, Any] = list_safe_houses(ctx, map_id)
    return out


@engine_function(idempotent=True)
def set_starter_house(ctx: EngineContext, map_id: str, house: str = "") -> dict[str, Any]:
    """Choose the safe house the player owns from the start and wakes up at, by its
    pick id from list_safe_houses; "" takes the choice back, and the house nearest the
    new-game start is the starter again. The starter is free and the new game begins
    outside it. Kept in the map's recipe; it takes effect at the next build, and that
    build starts from a new game."""
    entry = ctx.library.open_map(map_id)
    if house:
        known = {str(h["pick_id"]) for h in list_safe_houses(ctx, map_id)["houses"]}
        if known and house not in known:
            raise EngineError(
                NOT_FOUND,
                f"No safe house {house!r} in the last build",
                fix="Use a pick id from list_safe_houses.",
            )
    doc = entry.recipe.to_dict()
    settings = dict(doc.get("settings") or {})
    section = dict(settings.get(SETTING) or {})
    if house:
        section["starter"] = house
    else:
        section.pop("starter", None)
    if section:
        settings[SETTING] = section
    else:
        settings.pop(SETTING, None)
    doc["settings"] = settings
    Recipe.from_dict(doc).save(entry.recipe_path)
    out: dict[str, Any] = list_safe_houses(ctx, map_id)
    return out
