"""Pinned places: names, the override log, the recipe setting underneath, the marker
layer, the builder's places lines and the CLI. Synthetic data only."""

from __future__ import annotations

import json
from typing import Any

import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.build.terrain import pinned_place_lines
from saearth.cli.main import EXIT_OK, main
from saearth.edits import EditLog
from saearth.library import Library, Recipe
from saearth.model import pins as mp


def call(ctx: EngineContext, function: str, **params: Any) -> Any:
    return REGISTRY.call(ctx, function, params)


def make_map(library: Library, settings: dict[str, Any] | None = None) -> str:
    recipe = Recipe.from_dict(
        {"name": "Pin town", "center": [41.0, -77.0], "settings": settings or {}}
    )
    return library.create_map(recipe).map_id


@pytest.mark.parametrize(
    ("typed", "clean"),
    [
        ("Old Mill", "old_mill"),
        ("  Brücke am Fluß!  ", "brucke_am_flu"),
        ("Мост", "most"),
        ("白川村", "baichuancun"),
        ("spawn", "spawn_place"),
        ("!!!", ""),
        ("a" * 60, "a" * 40),
    ],
)
def test_names_are_cleaned_from_any_script(typed: str, clean: str) -> None:
    assert mp.clean_pin_name(typed) == clean
    if clean:
        assert mp.name_problem(clean) == ""


def test_name_rule_and_reserved_names() -> None:
    assert mp.name_problem("old_mill") == ""
    assert "1 to 40" in mp.name_problem("Old Mill")
    assert "used by the game" in mp.name_problem("spawn")
    assert mp.name_problem("") and mp.name_problem("x" * 41)


def test_add_move_rename_remove_through_the_log(ctx: EngineContext, library: Library) -> None:
    mid = make_map(library)
    added = call(
        ctx, "add_pinned_place", map_id=mid, name="ferry_slip", x=10.004, y=-20, heading_deg=370
    )
    pin = added["pin"]
    assert pin["name"] == "ferry_slip" and pin["x"] == 10.0 and pin["heading_deg"] == 10.0
    pid = pin["id"]
    assert pid.startswith("user:")

    call(ctx, "move_pinned_place", map_id=mid, pin_id=pid, x=100, y=200)
    call(ctx, "rename_pinned_place", map_id=mid, pin_id=pid, name="the_slip")
    out = call(ctx, "move_pinned_place", map_id=mid, pin_id=pid, clear_heading=True)
    assert out["pin"] == {
        "id": pid,
        "name": "the_slip",
        "x": 100.0,
        "y": 200.0,
        "heading_deg": None,
        "origin": "edit",
    }
    entries = EditLog(library.open_map(mid).edits_path).entries()
    assert [e["op"] for e in entries] == ["add", "set", "set", "set"]
    assert {e["layer"] for e in entries} == {"pinned_places"}
    assert {e["feature"] for e in entries} == {pid}  # the id stays through rename and move

    call(ctx, "remove_pinned_place", map_id=mid, pin_id=pid)
    assert call(ctx, "list_pinned_places", map_id=mid)["pins"] == []
    EditLog(library.open_map(mid).edits_path).undo(client="test")
    assert [p["name"] for p in call(ctx, "list_pinned_places", map_id=mid)["pins"]] == ["the_slip"]


def test_refused_names_come_back_with_a_cleaned_up_one(
    ctx: EngineContext, library: Library
) -> None:
    mid = make_map(library)
    with pytest.raises(EngineError) as bad:
        call(ctx, "add_pinned_place", map_id=mid, name="Old Mill", x=0, y=0)
    assert bad.value.detail == "old_mill" and "old_mill" in bad.value.fix
    call(ctx, "add_pinned_place", map_id=mid, name="old_mill", x=0, y=0)
    with pytest.raises(EngineError, match="already") as taken:
        call(ctx, "add_pinned_place", map_id=mid, name="old_mill", x=5, y=5)
    assert taken.value.detail == "old_mill_2"
    check = call(ctx, "check_pin_name", map_id=mid, name="Old  Mill")
    assert check == {
        "name": "Old  Mill",
        "ok": False,
        "problem": check["problem"],
        "suggestion": "old_mill_2",
    }
    with pytest.raises(EngineError, match="inside the playable box"):
        call(ctx, "add_pinned_place", map_id=mid, name="far", x=3001, y=0)
    with pytest.raises(EngineError, match="no pinned place"):
        call(ctx, "rename_pinned_place", map_id=mid, pin_id="user:nope", name="x")


def test_recipe_pins_are_the_base_the_log_edits(ctx: EngineContext, library: Library) -> None:
    mid = make_map(
        library, {"pinned_places": [{"name": "bridge", "x": 748.9, "y": 122.2, "heading_deg": 347}]}
    )
    pins = call(ctx, "list_pinned_places", map_id=mid)["pins"]
    assert pins == [
        {
            "id": "recipe:bridge",
            "name": "bridge",
            "x": 748.9,
            "y": 122.2,
            "heading_deg": 347.0,
            "origin": "recipe",
        }
    ]
    before = library.open_map(mid).recipe_path.read_text(encoding="utf-8")
    call(ctx, "rename_pinned_place", map_id=mid, pin_id="recipe:bridge", name="jay_bridge")
    call(ctx, "add_pinned_place", map_id=mid, name="bridge", x=1, y=2)
    names = [p["name"] for p in call(ctx, "list_pinned_places", map_id=mid)["pins"]]
    assert names == ["jay_bridge", "bridge"]
    call(ctx, "remove_pinned_place", map_id=mid, pin_id="recipe:bridge")
    assert [p["name"] for p in call(ctx, "list_pinned_places", map_id=mid)["pins"]] == ["bridge"]
    # The recipe file is never rewritten for a pin.
    assert library.open_map(mid).recipe_path.read_text(encoding="utf-8") == before


def test_builder_writes_log_pins_after_recipe_pins_and_skips_repeats(library: Library) -> None:
    mid = make_map(library, {"pinned_places": [{"name": "old_mill", "x": 120.04, "y": -45.5}]})
    entry = library.open_map(mid)
    log = EditLog(entry.edits_path)
    log.append(
        "add", "pinned_places", "user:a", {"name": "ferry", "x": -10, "y": 20, "heading_deg": 347.4}
    )
    log.append("add", "pinned_places", "user:b", {"name": "old_mill", "x": 5, "y": 5})  # repeat
    log.append("add", "pinned_places", "user:c", {"name": "Bad Name", "x": 5, "y": 5})
    log.append("add", "roads", "osm:way/1", {"name": "not a pin"})
    lines = pinned_place_lines(entry.recipe.settings, log.effective())
    assert lines == ["old_mill 120.0 -45.5 ground", "ferry -10.0 20.0 ground 347"]


def test_pins_are_a_marker_layer_with_their_own_edit_functions(
    ctx: EngineContext, library: Library
) -> None:
    mid = make_map(library)
    pid = call(ctx, "add_pinned_place", map_id=mid, name="lookout", x=50, y=60)["pin"]["id"]
    layers = call(ctx, "list_map_markers", map_id=mid, layers=["pinned_places"])["layers"]
    (marker,) = layers[0]["markers"]
    assert marker["id"] == f"pin:{pid}" and marker["label"] == "lookout" and marker["movable"]
    assert marker["heading_deg"] is None
    assert marker["edit"] == {
        "move": "move_pinned_place",
        "clear": "remove_pinned_place",
        "rename": "rename_pinned_place",
        "target": pid,
        "target_arg": "pin_id",
        "turn": True,
    }


def test_cli_pins(capsys: pytest.CaptureFixture[str], library: Library) -> None:
    mid = make_map(library)
    root = str(library.root)
    assert (
        main(["--library", root, "pins", "add", mid, "hill_top", "10", "20", "--heading", "90"])
        == EXIT_OK
    )
    pid = json.loads(capsys.readouterr().out)["pin"]["id"]
    assert main(["--library", root, "pins", "list", mid]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["pins"][0]["id"] == pid


def test_the_build_passes_the_hand_edits_to_the_pins() -> None:
    """Guard: the pipeline's call must hand the override log to pinned_place_lines, or
    pins made in the app silently stop reaching the game."""
    import ast
    from pathlib import Path

    import saearth.build.pipeline as pipeline

    tree = ast.parse(Path(pipeline.__file__).read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "pinned_place_lines"
    ]
    assert calls and all(len(c.args) + len(c.keywords) == 2 for c in calls)
