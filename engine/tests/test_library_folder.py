"""The folder the maps are kept in is the user's choice (Setup), unless it is given from
outside: a library made before shows its maps at once, and nothing is moved."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.config import Config
from saearth.library import Library, Recipe
from saearth.settings import library_dir


def _ctx(tmp_path: Path, *, fixed: bool = False) -> EngineContext:
    config = Config(
        library=tmp_path / "default-library",
        sa_install=None,
        work_copy=None,
        settings_path=tmp_path / "settings.json",
        library_fixed=fixed,
    )
    return EngineContext(config=config)


def _recipe(name: str) -> Recipe:
    return Recipe(name=name, center=(41.0, -77.0), core_km=6.0, ring_km=0.0)


def _item(ctx: EngineContext) -> dict[str, Any]:
    status = REGISTRY.call(ctx, "get_setup_status", {})
    found: dict[str, Any] = next(i for i in status["items"] if i["id"] == "library")
    return found


def test_the_default_folder_until_the_user_chooses(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    assert library_dir(ctx.config) == (tmp_path / "default-library", "unset")
    item = _item(ctx)
    assert item["required"] is False and item["path"] == str(tmp_path / "default-library")
    assert item["action"]["function"] == "set_library_folder"
    assert REGISTRY.call(ctx, "list_maps", {})["maps"] == []


def test_a_library_made_before_shows_its_maps_at_once(tmp_path: Path) -> None:
    old = tmp_path / "old place"
    made = Library(old).create_map(_recipe("Old Town"))
    ctx = _ctx(tmp_path)
    out = REGISTRY.call(ctx, "set_library_folder", {"path": str(old)})
    assert out == {"path": str(old), "maps": 1}
    assert library_dir(ctx.config) == (old, "settings")
    # The very same engine context reads the new folder: no restart.
    assert [m["map_id"] for m in REGISTRY.call(ctx, "list_maps", {})["maps"]] == [made.map_id]
    assert "1 map" in str(_item(ctx)["summary"])
    assert REGISTRY.call(ctx, "ping", {})["library"] == str(old)
    # Back to the default: nothing was moved, the old library is still there.
    out = REGISTRY.call(ctx, "set_library_folder", {"path": ""})
    assert out["path"] == str(tmp_path / "default-library") and out["maps"] == 0
    assert Library(old).list_maps()


def test_an_empty_or_new_folder_starts_a_new_library(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    new = tmp_path / "bigger drive" / "maps of mine"
    assert REGISTRY.call(ctx, "set_library_folder", {"path": str(new)})["maps"] == 0
    assert new.is_dir()
    created = REGISTRY.call(ctx, "create_map", {"name": "New Town", "lat": 41.0, "lon": -77.0})
    assert (new / "maps" / created["map_id"]).is_dir()
    assert not (tmp_path / "default-library").exists()


def test_a_folder_with_other_things_in_it_is_refused(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    busy = tmp_path / "documents"
    busy.mkdir()
    (busy / "letter.txt").write_text("hello", encoding="utf-8")
    with pytest.raises(EngineError, match="other things in it"):
        REGISTRY.call(ctx, "set_library_folder", {"path": str(busy)})
    assert library_dir(ctx.config)[1] == "unset"


def test_a_folder_given_from_outside_wins(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, fixed=True)
    assert library_dir(ctx.config) == (tmp_path / "default-library", "environment")
    assert "action" not in _item(ctx)
    with pytest.raises(EngineError, match="set outside the app"):
        REGISTRY.call(ctx, "set_library_folder", {"path": str(tmp_path / "x")})


def test_the_assistant_text_needs_no_library_setting_for_a_chosen_folder(tmp_path: Path) -> None:
    """A folder chosen in the app is in the settings file; a fresh engine reads it there."""
    from saearth.config import ENV_LIBRARY

    ctx = _ctx(tmp_path)
    REGISTRY.call(ctx, "set_library_folder", {"path": str(tmp_path / "chosen")})
    assert ENV_LIBRARY not in REGISTRY.call(ctx, "describe_assistant_access", {})["env"]
