"""The safe houses of a built map for the app: garage kind in plain words, the open-pad
warning, and the per-house garage choice kept in the recipe for the next build."""

from __future__ import annotations

import json
from typing import Any

import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.build import runner
from saearth.build.glue.houses import LAYER_FILE, house_settings
from saearth.library import Library, Recipe


def _house(pick: str, kind: str | None, garage: bool = True, chosen: bool = True) -> dict[str, Any]:
    support: dict[str, Any] = {"supported": kind == "tagged", "reason": None if kind else "x"}
    if kind is not None:
        support["kind"] = kind
        support["reason"] = None if kind in ("tagged", "outbuilding") else "no mapped garage nearby"
    return {
        "id": "sh" + pick[-4:],
        "pick_id": pick,
        "name": None,
        "size": "small",
        "price": 14000,
        "starter": pick.endswith("0001"),
        "district": "RESIDENTIAL_AVERAGE",
        "door": [1.0, 2.0, 3.0],
        "garage": {"name": "g"} if garage else None,
        "garage_support": support,
        "garage_chosen": chosen,
    }


@pytest.fixture
def built(library: Library) -> str:
    entry = library.create_map(Recipe.from_dict({"name": "Houses", "center": [41.0, -77.0]}))
    out = runner.out_dir(entry)
    out.mkdir(parents=True)
    houses = [
        _house("safe_house/a0001", "tagged"),
        _house("safe_house/b0002", "pad"),
        _house("safe_house/c0003", "none", garage=False),
        _house("safe_house/d0004", None),  # built before the kind was recorded
    ]
    (out / LAYER_FILE).write_text(json.dumps({"houses": houses, "notes": []}), encoding="utf-8")
    return entry.map_id


def call(ctx: EngineContext, name: str, **args: Any) -> Any:
    return REGISTRY.call(ctx, name, args)


def test_list_says_where_each_car_goes(ctx: EngineContext, built: str) -> None:
    out = call(ctx, "list_safe_houses", map_id=built)
    by = {h["pick_id"]: h for h in out["houses"]}
    assert by["safe_house/a0001"]["garage"]["words"] == "In a mapped garage"
    assert by["safe_house/a0001"]["starter"] is True
    pad = by["safe_house/b0002"]["garage"]
    assert pad["words"] == "Open pad" and "removed when you walk away" in pad["pad_warning"]
    assert by["safe_house/c0003"]["garage"]["words"] == "No garage"
    old = by["safe_house/d0004"]["garage"]
    assert old["kind_recorded"] is False and old["kind"] == "pad"


def test_a_garage_switched_off_waits_for_the_next_build(
    ctx: EngineContext, built: str, library: Library
) -> None:
    out = call(ctx, "set_house_garage", map_id=built, house="safe_house/b0002", garage=False)
    pad = next(h for h in out["houses"] if h["pick_id"] == "safe_house/b0002")["garage"]
    assert pad["wanted"] is False and pad["changes_next_build"] is True
    assert pad["pad_warning"] == ""
    settings = library.open_map(built).recipe.settings
    assert house_settings(settings)["garage_choice"] == {"safe_house/b0002": False}
    call(ctx, "set_house_garage", map_id=built, house="safe_house/b0002", garage=True)
    assert "safe_houses" not in (library.open_map(built).recipe.settings or {})
    with pytest.raises(EngineError, match="No safe house"):
        call(ctx, "set_house_garage", map_id=built, house="safe_house/zzzz", garage=False)


def test_before_a_build_the_list_is_empty(ctx: EngineContext, library: Library) -> None:
    entry = library.create_map(Recipe.from_dict({"name": "New", "center": [41.0, -77.0]}))
    out = call(ctx, "list_safe_houses", map_id=entry.map_id)
    assert out["built"] is False and out["houses"] == []
