"""Name-board edits, bulk building edits, looks by hand, prop and kit removal and the new
marker layers (docs/spikes/60). The engine functions write the override log; a re-plan
on synthetic inputs proves each edit takes effect."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.edits import EditLog
from saearth.generate import building_edits as be
from saearth.generate import sign_edits as se
from saearth.generate.building_preset import load_building_preset
from saearth.generate.building_style import BuildingStyle, apply_look_overrides
from saearth.generate.signs import NamedPlace, SignSite, parse_sign_rules, plan_signs
from saearth.library import Library, Recipe
from saearth.text import FontSet, load_font_set

RULES = """
sign style a board=20,30,90 text=250,240,210 border=200,170,60
sign kind food styles=a
sign kind shop styles=a
sign kind other styles=a
sign match food amenity=cafe|restaurant
sign match shop shop=*
sign rule max=10 per_tile=6 board=3.2 big=12 big_area=1000 projecting=0.0 min_confidence=0.5
"""


@pytest.fixture(scope="module")
def fonts() -> FontSet:
    return load_font_set()


def call(ctx: EngineContext, function: str, **params: Any) -> Any:
    return REGISTRY.call(ctx, function, params)


def make_map(library: Library) -> str:
    return library.create_map(
        Recipe.from_dict({"name": "Polish town", "center": [41.0, -77.0]})
    ).map_id


def _site(bid: str, x0: float, w: float = 20.0) -> SignSite:
    ring = np.array([[x0, 10.0], [x0 + w, 10.0], [x0 + w, 25.0], [x0, 25.0]])
    return SignSite(bid, ring, "retail", 300.0, 1.0, 1, 0.0, 4.0, 4.5, (0.0, -1.0), "primary")


def test_board_ids_and_edit_replay() -> None:
    sid = se.sign_id("gers:b1", "osm:node/7")
    assert sid == "sign:gers:b1|osm:node/7"
    assert se.split_sign_id(sid) == ("gers:b1", "osm:node/7")
    assert se.check_sign_props({"size": "huge"}) and se.check_sign_props({"colour": 1})
    assert se.check_sign_props({}, adding=True)


def test_sign_edits_take_effect_in_the_plan(
    ctx: EngineContext, library: Library, fonts: FontSet
) -> None:
    map_id = make_map(library)
    a, b, c = (se.sign_id(f"b{k}", f"osm:node/{k}") for k in (1, 2, 3))
    call(
        ctx,
        "edit_name_sign",
        map_id=map_id,
        sign_id=a,
        text="Abe's Place",
        along_m=4.0,
        height_m=3.0,
    )
    call(ctx, "remove_name_sign", map_id=map_id, sign_id=b)
    added = call(
        ctx, "add_name_sign", map_id=map_id, building_id="b4", text="Corner Store", kind="shop"
    )
    with pytest.raises(EngineError, match="size"):
        call(ctx, "edit_name_sign", map_id=map_id, sign_id=c, size="huge")
    with pytest.raises(EngineError, match="board id"):
        call(ctx, "remove_name_sign", map_id=map_id, sign_id="b3")
    edits = EditLog(library.open_map(map_id).edits_path).effective()
    assert [(e.op, e.layer) for e in edits] == [
        ("set", "name_signs"),
        ("delete", "name_signs"),
        ("add", "name_signs"),
    ]
    rules = parse_sign_rules(RULES)
    sites = [_site("b1", 0.0), _site("b2", 40.0), _site("b3", 80.0), _site("b4", 120.0)]
    places = [
        NamedPlace(f"osm:node/{k}", f"Made-up Shop {k}", 40.0 * (k - 1) + 5, 15.0, (("shop", "x"),))
        for k in (1, 2, 3)
    ]
    building_of = {f"osm:node/{k}": f"b{k}" for k in (1, 2, 3)}
    before = plan_signs(places, sites, building_of, rules, fonts)
    after = plan_signs(places, sites, building_of, rules, fonts, edits=se.sign_edits(edits))
    assert {s.building for s in before.signs} == {"b1", "b2", "b3"}
    got = {s.building: s for s in after.signs}
    assert set(got) == {"b1", "b3", "b4"}
    assert got["b1"].shown == "Abe's Place"
    assert (
        abs(got["b1"].board.centre[0] - 4.0) < 1e-6 and abs(got["b1"].board.centre[2] - 3.0) < 1e-6
    )
    assert got["b4"].shown == "Corner Store" and got["b4"].place == added["sign_id"].split("|")[1]
    assert after.left_out.get("removed by hand") == 1
    # Deterministic.
    again = plan_signs(places, sites, building_of, rules, fonts, edits=se.sign_edits(edits))
    assert [s.shown for s in again.signs] == [s.shown for s in after.signs]


def test_list_name_signs_reads_the_last_build(ctx: EngineContext, library: Library) -> None:
    map_id = make_map(library)
    entry = library.open_map(map_id)
    entry.build_dir.mkdir(parents=True, exist_ok=True)
    rows = [
        {
            "place": "osm:node/1",
            "building": "b1",
            "shown": "Shop",
            "kind": "shop",
            "centre": [1, 2, 3],
        }
    ]
    (entry.build_dir / "signs.json").write_text(json.dumps(rows))
    call(ctx, "remove_name_sign", map_id=map_id, sign_id=se.sign_id("b1", "osm:node/1"))
    listed = call(ctx, "list_name_signs", map_id=map_id)["signs"]
    assert listed[0]["id"] == "sign:b1|osm:node/1" and listed[0]["state"] == "removed"
    layers = call(ctx, "list_map_markers", map_id=map_id, layers=["name_signs"])["layers"]
    assert layers[0]["markers"][0]["state"] == "removed"


def test_bulk_building_edit_and_looks(ctx: EngineContext, library: Library) -> None:
    map_id = make_map(library)
    looks = call(ctx, "list_building_looks", map_id=map_id)
    facade = looks["facades"][0]
    roof = looks["roofs"][0]
    out = call(
        ctx,
        "edit_buildings",
        map_id=map_id,
        building_ids=["osm:way/1", "osm:way/2"],
        building="university",
        facade=facade,
        roof=roof,
        shopfront="off",
    )
    assert out["buildings"] == ["osm:way/1", "osm:way/2"] and out["edits"]["count"] == 2
    with pytest.raises(EngineError, match="facade"):
        call(
            ctx, "edit_buildings", map_id=map_id, building_ids=["osm:way/1"], facade="no-such-wall"
        )
    with pytest.raises(EngineError, match="not both"):
        call(ctx, "edit_buildings", map_id=map_id, building="house")
    edits = EditLog(library.open_map(map_id).edits_path).effective()
    over = be.look_overrides(edits)
    assert over["osm:way/1"] == {"facade": facade, "roof": roof, "shopfront": "off"}
    preset = load_building_preset()
    base = BuildingStyle(
        "retail", sorted(preset.facades)[-1], None, "x", 1.0, (0.0, -1.0), "shop", 3.0
    )
    styles = apply_look_overrides({"osm:way/1": base, "osm:way/9": base}, over, preset)
    assert styles["osm:way/1"].facade == facade and styles["osm:way/1"].roof_look == roof
    assert styles["osm:way/1"].front_kind != "shop"
    assert styles["osm:way/9"] == base


def test_polygon_selection_helper() -> None:
    from saearth.api.polish import _inside

    square = [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]]
    assert _inside(5.0, 5.0, square) and not _inside(15.0, 5.0, square)


def test_prop_and_kit_removal_round_trip(ctx: EngineContext, library: Library) -> None:
    map_id = make_map(library)
    entry = library.open_map(map_id)
    entry.build_dir.mkdir(parents=True, exist_ok=True)
    for name, pid in (("props.json", "lamps/osm:way/1/0"), ("kit.json", "kit/bins/3")):
        (entry.build_dir / name).write_text(
            json.dumps([{"id": pid, "model": "m", "x": 1.0, "y": 2.0, "rule": "r"}])
        )
    call(ctx, "remove_prop", map_id=map_id, prop_id="lamps/osm:way/1/0")
    call(ctx, "remove_kit_item", map_id=map_id, kit_id="kit/bins/3")
    from saearth.generate.road_edits import deleted_features

    edits = EditLog(entry.edits_path).effective()
    assert deleted_features(edits, "props") == frozenset({"lamps/osm:way/1/0"})
    assert deleted_features(edits, "kit") == frozenset({"kit/bins/3"})
    layers = call(ctx, "list_map_markers", map_id=map_id, layers=["props", "kit", "missions"])[
        "layers"
    ]
    by = {layer["id"]: layer for layer in layers}
    assert by["props"]["markers"][0]["state"] == "removed"
    assert by["kit"]["markers"][0]["edit"]["clear"] == "remove_kit_item"
    assert by["missions"]["available"]
