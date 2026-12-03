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


# --- houses by hand, before any build ---------------------------------------------------


def _scanned(library: Library) -> str:
    """A map whose service scan (default mapping) found three houses on one street."""
    from saearth.api.services import candidates_path
    from saearth.generate.poi_candidates import find_candidates, scan_document
    from saearth.generate.poi_rules import load_service_rules
    from test_poi_candidates import make, street

    rules = load_service_rules()
    blds = [make(f"b:h{k}", -400.0 + k * 300.0, 15.0, 12.0, 10.0, "house") for k in range(3)]
    scan = find_candidates([], blds, street(), rules, (-1000.0, 1000.0))
    entry = library.create_map(Recipe.from_dict({"name": "Hand Town", "center": [41.0, -77.0]}))
    doc = scan_document(scan)
    doc["scale"] = {
        "reference_density": rules.scale.reference_density,
        "min_density": rules.scale.min_density,
        "max_density": rules.scale.max_density,
        "stock_area_km2": rules.scale.stock_area_km2,
    }
    path = candidates_path(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")
    return entry.map_id


@pytest.fixture
def shapes(monkeypatch: pytest.MonkeyPatch) -> None:
    """The map's shapes: one building, 50 x 40 .. 62 x 50 (no map data needed)."""
    import saearth.api.worldmap as worldmap

    ring = [50.0, 40.0, 62.0, 40.0, 62.0, 50.0, 50.0, 50.0]

    def fake(ctx: EngineContext, map_id: str, *box: float) -> dict[str, Any]:
        feature = {"id": "osm:way/77", "layer": "building", "kind": "building", "rings": [ring]}
        return {"tiles": [{"col": 0, "row": 0, "features": [feature]}]}

    monkeypatch.setattr(worldmap, "get_map_shapes", fake)


def test_a_house_added_by_hand_can_be_the_starter_before_any_build(
    ctx: EngineContext, library: Library, shapes: None
) -> None:
    map_id = _scanned(library)
    before = call(ctx, "list_safe_houses", map_id=map_id)
    assert before["built"] is False and before["scanned"] is True
    generated = [h["pick_id"] for h in before["houses"]]
    assert generated and all(not h["in_last_build"] for h in before["houses"])
    # A click beside the building (within 15 m) takes it; the spot goes on the building.
    added = call(ctx, "add_safe_house", map_id=map_id, x=65.0, y=45.0)
    pick = added["pick_id"]
    assert pick.startswith("safe_house/user:") and added["building"] == "osm:way/77"
    assert added["spot"] == [56.0, 45.0] and "new game" in added["next_build"]
    rows = {h["pick_id"]: h for h in call(ctx, "list_safe_houses", map_id=map_id)["houses"]}
    assert rows[pick]["user_added"] and rows[pick]["in_next_build"]
    assert rows[pick]["garage"]["words"] == "Decided at the next build"
    # The starter: chosen before the next build, by pick id or house id.
    out = call(ctx, "set_starter_house", map_id=map_id, house=added["house_id"])
    assert out["starter_choice"] == pick
    assert next(h for h in out["houses"] if h["pick_id"] == pick)["starter_wanted"]
    assert house_settings(library.open_map(map_id).recipe.settings)["starter"] == pick
    # Twice on one building, or off any building: refused in plain words.
    with pytest.raises(EngineError, match="already a safe house"):
        call(ctx, "add_safe_house", map_id=map_id, x=55.0, y=45.0)
    with pytest.raises(EngineError, match="no building there"):
        call(ctx, "add_safe_house", map_id=map_id, x=300.0, y=300.0)
    # Removing it deletes the hand edit and the starter choice with it.
    gone = call(ctx, "remove_safe_house", map_id=map_id, house=pick)
    assert gone["how"] == "deleted" and all(h["pick_id"] != pick for h in gone["houses"])
    assert house_settings(library.open_map(map_id).recipe.settings)["starter"] is None
    # A generated house is ruled out, and comes back through the service choice.
    out = call(ctx, "remove_safe_house", map_id=map_id, house=generated[0])
    assert out["how"] == "ruled out"
    assert all(h["pick_id"] != generated[0] for h in out["houses"])
    with pytest.raises(EngineError, match="No safe house"):  # not built, not picked
        call(ctx, "remove_safe_house", map_id=map_id, house=generated[0])
    call(ctx, "clear_service_choice", map_id=map_id, spot_id=generated[0])
    back = call(ctx, "list_safe_houses", map_id=map_id)["houses"]
    assert any(h["pick_id"] == generated[0] for h in back)


def test_a_hand_house_survives_a_new_scan_and_reaches_the_build(
    ctx: EngineContext, library: Library, shapes: None
) -> None:
    """The house is an edit in the override log: a new scan keeps it, and the build's
    house planner makes it (the starter, when chosen)."""
    from saearth.build.glue import services
    from saearth.generate.safe_houses import load_house_rules, plan_safe_houses
    from test_restarts import flat, make, street

    map_id = _scanned(library)
    pick = call(ctx, "add_safe_house", map_id=map_id, x=56.0, y=45.0)["pick_id"]
    call(ctx, "set_starter_house", map_id=map_id, house=pick)
    _scanned_again = library.open_map(map_id)
    from saearth.api.services import candidates_path

    doc = json.loads(candidates_path(_scanned_again).read_text(encoding="utf-8"))
    candidates_path(_scanned_again).write_text(json.dumps(doc), encoding="utf-8")
    entry = library.open_map(map_id)
    found, _ = services.picks(entry, {"safe_house"})  # type: ignore[no-untyped-call]
    assert pick in {p.id for p in found}
    house = make("osm:way/77", 50.0, 40.0, 12.0, 10.0)
    rules = load_house_rules()
    plan = plan_safe_houses(
        found,
        [house],
        street(y=20.0),
        flat,
        rules,
        [m for m, _ in rules.rooms],
        [],
        starter_id=house_settings(entry.recipe.settings)["starter"],
    )
    mine = next(h for h in plan.houses if h.pick_id == pick)
    assert mine.building == "osm:way/77" and mine.starter and mine.hand


def test_safe_houses_have_their_own_marker_layer(
    ctx: EngineContext, library: Library, shapes: None
) -> None:
    """On the world map the houses are a layer of their own, on by default, the
    starter marked apart; the service spots layer no longer holds them."""
    map_id = _scanned(library)
    pick = call(ctx, "add_safe_house", map_id=map_id, x=56.0, y=45.0)["pick_id"]
    call(ctx, "set_starter_house", map_id=map_id, house=pick)
    out = call(ctx, "list_map_markers", map_id=map_id, layers=["safe_houses", "service_picks"])
    houses, services = out["layers"]
    assert houses["id"] == "safe_houses" and houses["default_visible"] and houses["available"]
    assert all(m["data"]["service"] != "safe_house" for m in services["markers"])
    mine = next(m for m in houses["markers"] if m["id"] == f"house:{pick}")
    assert mine["kind"] == "starter_house" and mine["state"] == "starter at the next build"
    assert mine["label"].startswith("Starter house") and mine["movable"]
    assert mine["edit"]["starter"] == "set_starter_house"
    assert mine["edit"]["remove"] == "remove_safe_house" and mine["edit"]["target"] == pick
    others = [m for m in houses["markers"] if m["id"] != mine["id"]]
    assert others and all(m["kind"] == "safe_house" for m in others)
    assert all("Safe house" in m["label"] for m in others)


def test_the_garage_kind_can_be_forced_per_house(
    ctx: EngineContext, built: str, library: Library
) -> None:
    out = call(ctx, "set_house_garage", map_id=built, house="safe_house/b0002", kind="built")
    pad = next(h for h in out["houses"] if h["pick_id"] == "safe_house/b0002")["garage"]
    assert pad["choice"] == "built" and pad["changes_next_build"]
    settings = library.open_map(built).recipe.settings
    assert house_settings(settings)["garage_choice"] == {"safe_house/b0002": "built"}
    call(ctx, "set_house_garage", map_id=built, house="safe_house/b0002", kind="auto")
    assert "safe_houses" not in (library.open_map(built).recipe.settings or {})
    with pytest.raises(EngineError, match="Unknown garage kind"):
        call(ctx, "set_house_garage", map_id=built, house="safe_house/b0002", kind="castle")


def test_a_pad_choice_skips_every_built_garage() -> None:
    from saearth.build.glue.houses import choose_garages
    from saearth.generate.safe_houses import load_house_rules
    from test_house_garages import make as gmake
    from test_restarts import pick, street

    house = gmake("osm:way/1", -6, 15, 12, 10, "house", "house")
    p = pick("safe_house", "osm:way/1", 0.0, 20.0, "osm:way/1")
    rules = load_house_rules()
    auto = choose_garages([p], [house], street(), {}, rules)
    assert auto["osm:way/1"].kind == "built_on" and auto["osm:way/1"].driveway
    assert choose_garages([p], [house], street(), {p.id: "pad"}, rules) == {}
    assert choose_garages([p], [house], street(), {p.id: "mapped"}, rules) == {}


def test_a_hotel_has_no_footprint_turned_into_a_garage() -> None:
    """A hotel suite has no garage, so the garage mapped beside a hotel keeps its own
    walls: the build does not turn it into a drive-in garage nobody can use."""
    import dataclasses

    from saearth.build.glue.houses import choose_garages
    from saearth.generate.safe_houses import load_house_rules
    from test_house_garages import make as gmake
    from test_restarts import pick, street

    house = gmake("osm:way/1", -6, 15, 12, 20, "house", "house")
    garage = gmake("osm:way/g", 8.0, 16.0, 6.0, 8.0, "garage", "garage")
    p = pick("safe_house", "osm:way/1", 0.0, 20.0, "osm:way/1")
    rules = load_house_rules()
    mapped = choose_garages([p], [house, garage], street(), {}, rules)
    assert mapped["osm:way/1"].kind == "tagged" and mapped["osm:way/1"].driveway
    assert p.candidate is not None
    hotel = dataclasses.replace(p, candidate=dataclasses.replace(p.candidate, rule="tourism=hotel"))
    assert choose_garages([hotel], [house, garage], street(), {}, rules) == {}
