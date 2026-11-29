"""The description of the assistant (MCP) connection, and two writers on one edit log."""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest

from saearth import _platform
from saearth.api import REGISTRY, EngineContext
from saearth.config import ENV_LIBRARY, ENV_WORK_COPY, Config
from saearth.edits import EditLog
from saearth.mcp.toolnames import TOOL_NAMES


def _ctx(tmp_path: Path, **kwargs: Path | None) -> EngineContext:
    config = Config(
        library=tmp_path / "library",
        sa_install=None,
        work_copy=kwargs.get("work_copy"),
        settings_path=None,
    )
    return EngineContext(config=config)


def test_command_is_this_engine_and_snippets_agree(tmp_path: Path) -> None:
    out = REGISTRY.call(_ctx(tmp_path), "describe_assistant_access", {})
    assert out["command"] == sys.executable
    assert out["args"] == ["-m", "saearth", "mcp"]
    # A library that is not the per-user default must be handed to the new process.
    assert out["env"] == {ENV_LIBRARY: str((tmp_path / "library").resolve())}
    server = json.loads(out["snippets"]["json"])["mcpServers"][out["server_name"]]
    assert server == {"command": out["command"], "args": out["args"], "env": out["env"]}
    line = out["snippets"]["claude_code"]
    assert line.startswith(f"claude mcp add {out['server_name']} -s user -e ")
    assert line.endswith(" -m saearth mcp") and " -- " in line


def test_frozen_release_starts_its_own_executable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert _platform.engine_command() == [sys.executable]
    out = REGISTRY.call(_ctx(tmp_path), "describe_assistant_access", {})
    assert out["args"] == ["mcp"]


def test_paths_from_the_environment_are_passed_on(tmp_path: Path) -> None:
    copy = tmp_path / "game copy"
    out = REGISTRY.call(_ctx(tmp_path, work_copy=copy), "describe_assistant_access", {})
    assert out["env"][ENV_WORK_COPY] == str(copy.resolve())
    # A path with a space is quoted on the command line.
    assert f'"{ENV_WORK_COPY}={copy.resolve()}"' in out["snippets"]["claude_code"]


def test_tools_come_from_the_exposed_list(tmp_path: Path) -> None:
    out = REGISTRY.call(_ctx(tmp_path), "describe_assistant_access", {})
    listed = [t["name"] for g in out["tools"] for t in g["tools"]]
    assert sorted(listed) == sorted(TOOL_NAMES) and out["tool_count"] == len(TOOL_NAMES)
    assert {"list_safe_houses", "set_house_garage"} <= set(listed)
    assert all(t["about"] for g in out["tools"] for t in g["tools"])
    assert "Other" not in [g["title"] for g in out["tools"]]
    assert "launch_game" in out["not_available"] and "delete_map" in out["not_available"]
    assert not set(out["not_available"]) & set(TOOL_NAMES)


def test_read_only_variant_lists_only_tools_that_change_nothing(tmp_path: Path) -> None:
    out = REGISTRY.call(_ctx(tmp_path), "describe_assistant_access", {"read_only": True})
    assert out["args"][-1] == "--read-only"
    tools = [t for g in out["tools"] for t in g["tools"]]
    assert tools and not any(t["changes_things"] for t in tools)
    assert 0 < out["tool_count"] < len(TOOL_NAMES)


def test_two_writers_on_one_edit_log_keep_it_readable(tmp_path: Path) -> None:
    path = tmp_path / "edits.jsonl"
    errors: list[BaseException] = []

    def work(who: int) -> None:
        try:
            for i in range(20):
                EditLog(path).append("add", "pinned_places", f"user:{who}-{i}", {"n": i})
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(w,)) for w in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    entries = EditLog(path).entries()
    assert [e["seq"] for e in entries] == list(range(80))


def test_barbers_and_clothes_shops_are_ordinary_shops() -> None:
    from saearth.build.options import TESTED_SHOPS, UNTRIED_SHOPS, BuildOptions

    assert {"barber", "clothes_shop"} <= set(TESTED_SHOPS) and not UNTRIED_SHOPS

    plain = BuildOptions.from_recipe(25.0, {})
    assert plain.shop_services() == set(TESTED_SHOPS)
    asked = BuildOptions.from_recipe(25.0, {"untried_shops": True})
    assert asked.shop_services() == set(TESTED_SHOPS) | set(UNTRIED_SHOPS)
    # Shops switched off wins.
    assert BuildOptions.from_recipe(25.0, {"untried_shops": True, "shops": False}).shops == ""


def test_story_rewards_are_scaled() -> None:
    # The fixed money_scale is gone: a story's rewards follow the map's house prices
    # (saearth.generate.economy, tests/test_economy.py); the base rule is scale 1.
    from saearth.generate import story as gs

    rules = gs._rules()
    assert "money_scale" not in rules
    base = rules["money_base"] + rules["money_per_km"] * 2 + rules["money_per_mission_in_chain"]
    assert gs._money(2000.0, 1) == int(-(-base // rules["money_step"]) * rules["money_step"])


def test_starter_house_choice_is_kept_in_the_recipe(tmp_path: Path) -> None:
    from saearth.build.glue.houses import house_settings
    from saearth.library import Library, Recipe

    ctx = _ctx(tmp_path)
    recipe = Recipe(name="Starter Test", center=(41.0, -77.0), core_km=6.0, ring_km=0.0)
    entry = Library(ctx.config.library).create_map(recipe)
    pick = "safe_house/user:1"
    out = REGISTRY.call(ctx, "set_starter_house", {"map_id": entry.map_id, "house": pick})
    assert out["starter_choice"] == pick and out["built"] is False
    kept = Library(ctx.config.library).open_map(entry.map_id).recipe.settings
    assert house_settings(kept)["starter"] == pick
    out = REGISTRY.call(ctx, "set_starter_house", {"map_id": entry.map_id, "house": ""})
    assert out["starter_choice"] is None
    kept = Library(ctx.config.library).open_map(entry.map_id).recipe.settings
    assert house_settings(kept)["starter"] is None
