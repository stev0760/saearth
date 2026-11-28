"""A failed build tells the user where it failed, whether a switch can get around it,
and carries the traceback's closing lines in its details for a report."""

from __future__ import annotations

import pytest

from saearth.api import build as build_api
from saearth.api.build import STAGE_SWITCHES, failure_detail, failure_fix
from saearth.build import runner
from saearth.build.options import FOREST_CHOICES
from saearth.build.progress import STAGE_IDS


def _inner() -> None:
    raise ValueError("point (1053.5, -3001.4) is outside the core box")


def _failed() -> runner.BuildFailed:
    try:
        _inner()
    except ValueError as exc:
        return runner.BuildFailed("kit", exc)
    raise AssertionError("unreachable")


def test_detail_has_the_message_and_where_it_was_raised() -> None:
    detail = failure_detail(_failed())
    assert detail.startswith("ValueError: point (1053.5, -3001.4) is outside the core box")
    assert "Traceback" in detail and "_inner" in detail


def test_detail_keeps_only_the_closing_lines_of_a_long_traceback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(build_api, "TRACE_LINES", 3)
    detail = failure_detail(_failed())
    lines = detail.split("\n\n", 1)[1].splitlines()
    assert lines[0] == "..." and len(lines) == 4
    assert lines[-1] == "ValueError: point (1053.5, -3001.4) is outside the core box"


def test_fix_names_a_switch_only_where_one_turns_the_stage_off() -> None:
    assert set(STAGE_SWITCHES) <= set(STAGE_IDS)
    assert "Forest in mapped woods" in failure_fix("forest")
    assert "Off" in failure_fix("forest") and "off" in FOREST_CHOICES
    kit = failure_fix("kit")
    assert "No switch" in kit and "Report it" in kit
    assert "No switch" in failure_fix(None)


def test_outdated_does_not_blame_the_user_for_new_defaults() -> None:
    from saearth.api.build import BUILDER_CHANGED, DEFAULTS_CHANGED, plain_outdated

    assert plain_outdated([BUILDER_CHANGED, DEFAULTS_CHANGED]) == [BUILDER_CHANGED]
    alone = plain_outdated([DEFAULTS_CHANGED])
    assert len(alone) == 1 and "standard settings" in alone[0]
    edits = "There are hand edits made after the build."
    assert plain_outdated([edits]) == [edits]


def test_the_reasons_match_the_builder_words() -> None:
    from saearth.api.build import BUILDER_CHANGED, DEFAULTS_CHANGED
    from saearth.build.manifest import outdated

    why = outdated(
        {
            "generator_version": -1,
            "recipe_sha256": "r",
            "edits_sha256": "e",
            "layers": {},
            "options": {"a": 1},
        },
        recipe_sha256="r",
        edits_sha256="e",
        layers={},
        options={"a": 2},
    )
    assert why == [BUILDER_CHANGED, DEFAULTS_CHANGED]


def test_plugin_need_in_plain_words_for_each_pool() -> None:
    from saearth.api.build import _plugin_need

    dummy = _plugin_need(
        {
            "runtime_plugin": {
                "reason": "dummy_pool",
                "dummies": 2650,
                "dummy_stock_pool": 2500,
                "dummy_raised_pool": 6000,
            }
        }
    )
    assert "None" not in dummy
    assert "about 2650, stock 2500, raised to 6000" in dummy
    assert "pointer nodes" not in dummy
    nodes = _plugin_need({"runtime_plugin": {"pointer_nodes": 76302, "stock_pool": 70000}})
    assert "about 76302 pointer nodes, stock 70000" in nodes and "small movable" not in nodes
    both = _plugin_need(
        {
            "runtime_plugin": {
                "pointer_nodes": 76302,
                "stock_pool": 70000,
                "dummies": 2650,
                "dummy_stock_pool": 2500,
            }
        }
    )
    assert "pointer nodes" in both and "small movable" in both
    assert "None" not in _plugin_need({"runtime_plugin": {"reason": "something new"}})
