from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from saearth.library import Recipe, RecipeError

REPO_ROOT = Path(__file__).resolve().parents[2]

HANDOFF_SHAPE = {
    "name": "Lock Haven, PA",
    "center": [41.1378, -77.4508],
    "core_km": 6,
    "ring_km": 25,
}

GOLDEN_NAMES = {
    "Lock Haven, PA",
    "State College, PA",
    "York, PA",
    "Pittsburgh, PA",
    "San Diego, CA",
    "Denver, CO",
    "Cork, Ireland",
}


def test_handoff_shape_loads() -> None:
    recipe = Recipe.from_dict(HANDOFF_SHAPE)
    assert recipe.name == "Lock Haven, PA"
    assert recipe.center == (41.1378, -77.4508)
    assert recipe.settings == {}
    assert recipe.generator_version is None
    assert recipe.snapshot_id is None


def test_keys_are_not_renamed() -> None:
    keys = list(Recipe.from_dict(HANDOFF_SHAPE).to_dict())
    assert keys[:4] == ["name", "center", "core_km", "ring_km"]
    assert set(keys) == {*keys[:4], "settings", "generator_version", "snapshot_id"}


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    recipe = Recipe.from_dict(HANDOFF_SHAPE | {"settings": {"style": "brick"}, "snapshot_id": "ab"})
    path = tmp_path / "recipe.json"
    recipe.save(path)
    assert Recipe.load(path) == recipe
    raw = path.read_bytes()
    assert raw.endswith(b"}\n")
    assert b"\r" not in raw
    recipe.save(path)
    assert path.read_bytes() == raw


@pytest.mark.parametrize(
    "change",
    [
        {"name": "   "},
        {"center": [91.0, 0.0]},
        {"center": [0.0, 200.0]},
        {"center": [1.0]},
        {"core_km": 6.5},
        {"core_km": 0},
        {"ring_km": 31},
        {"ring_km": 2},
        {"surprise": 1},
    ],
)
def test_invalid_recipes_are_rejected(change: dict[str, Any]) -> None:
    with pytest.raises(RecipeError):
        Recipe.from_dict(HANDOFF_SHAPE | change)


def test_ring_can_be_disabled() -> None:
    assert Recipe.from_dict(HANDOFF_SHAPE | {"ring_km": 0}).ring_km == 0


def test_load_reports_bad_files(tmp_path: Path) -> None:
    with pytest.raises(RecipeError):
        Recipe.load(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(RecipeError):
        Recipe.load(bad)


def test_golden_recipes_are_valid_and_canonical() -> None:
    paths = sorted((REPO_ROOT / "recipes").glob("*.json"))
    recipes = [Recipe.load(path) for path in paths]
    assert {recipe.name for recipe in recipes} == GOLDEN_NAMES
    for path, recipe in zip(paths, recipes, strict=True):
        # Stored exactly as the engine would write them.
        assert path.read_text(encoding="utf-8") == recipe.to_json()
        assert json.loads(path.read_text(encoding="utf-8"))["core_km"] == 6
