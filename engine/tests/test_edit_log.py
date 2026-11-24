from __future__ import annotations

import json
from pathlib import Path

import pytest

from saearth.edits import (
    EditLog,
    EditLogError,
    NothingToRedoError,
    NothingToUndoError,
)
from saearth.edits.log import Features


@pytest.fixture
def log(tmp_path: Path) -> EditLog:
    return EditLog(tmp_path / "edits.jsonl")


def base() -> Features:
    return {
        "buildings": {"gers:a": {"height": 9.0, "style": "brick"}, "gers:b": {"height": 4.0}},
        "roads": {"osm:way/1": {"lanes": 2}},
    }


def test_missing_file_is_an_empty_log(log: EditLog) -> None:
    assert log.entries() == []
    assert log.effective() == []
    assert log.replay(base()).features == base()


def test_append_and_replay(log: EditLog) -> None:
    log.append("set", "buildings", "gers:a", {"height": 12.0, "style": None}, client="ui")
    log.append("delete", "roads", "osm:way/1")
    log.append("add", "pois", "geom:1", {"kind": "shop", "at": [1.0, 2.0]})
    start = base()
    result = log.replay(start)
    assert result.orphans == ()
    assert result.features == {
        "buildings": {"gers:a": {"height": 12.0}, "gers:b": {"height": 4.0}},
        "roads": {},
        "pois": {"geom:1": {"kind": "shop", "at": [1.0, 2.0]}},
    }
    assert start == base()  # the generated base is never changed in place


def test_log_is_append_only_jsonl(log: EditLog) -> None:
    log.append("set", "buildings", "gers:a", {"height": 1.0}, client="mcp:test")
    first = log.path.read_bytes()
    log.append("delete", "buildings", "gers:b")
    log.undo()
    log.redo()
    raw = log.path.read_bytes()
    assert raw.startswith(first)
    assert b"\r" not in raw
    lines = [json.loads(line) for line in raw.decode().splitlines()]
    assert [line["seq"] for line in lines] == [0, 1, 2, 3]
    assert [line["op"] for line in lines] == ["set", "delete", "undo", "redo"]
    assert lines[0] == {
        "v": 1,
        "seq": 0,
        "op": "set",
        "layer": "buildings",
        "feature": "gers:a",
        "props": {"height": 1.0},
        "client": "mcp:test",
    }


def test_undo_and_redo(log: EditLog) -> None:
    first = log.append("set", "buildings", "gers:a", {"height": 1.0})
    second = log.append("set", "buildings", "gers:a", {"height": 2.0})
    assert log.undo() == second
    assert log.effective() == [first]
    assert log.replay(base()).features["buildings"]["gers:a"]["height"] == 1.0
    assert log.undo() == first
    assert log.replay(base()).features == base()
    assert log.redo() == first
    assert log.redo() == second
    assert log.effective() == [first, second]
    assert log.replay(base()).features["buildings"]["gers:a"]["height"] == 2.0


def test_new_edit_clears_redo(log: EditLog) -> None:
    log.append("set", "buildings", "gers:a", {"height": 1.0})
    log.undo()
    assert log.can_redo()
    third = log.append("set", "buildings", "gers:b", {"height": 3.0})
    assert not log.can_redo()
    with pytest.raises(NothingToRedoError):
        log.redo()
    assert log.effective() == [third]


def test_nothing_to_undo(log: EditLog) -> None:
    assert not log.can_undo()
    with pytest.raises(NothingToUndoError):
        log.undo()
    assert not log.path.exists()


def test_edits_survive_regeneration(log: EditLog) -> None:
    log.append("set", "buildings", "gers:a", {"height": 30.0})
    log.append("set", "buildings", "gers:gone", {"height": 5.0})
    log.append("delete", "roads", "osm:way/404")
    log.append("add", "buildings", "gers:b", {"height": 1.0})
    regenerated: Features = {"buildings": {"gers:a": {"height": 10.0}, "gers:b": {"height": 4.0}}}
    result = log.replay(regenerated)
    assert result.features["buildings"] == {"gers:a": {"height": 30.0}, "gers:b": {"height": 4.0}}
    assert [(o.edit.feature, o.reason) for o in result.orphans] == [
        ("gers:gone", "feature not found"),
        ("osm:way/404", "feature not found"),
        ("gers:b", "feature already exists"),
    ]


def test_replay_is_deterministic(log: EditLog) -> None:
    for height in range(20):
        log.append("set", "buildings", "gers:a", {"height": float(height)})
        if height % 3 == 0:
            log.undo()
    first = log.replay(base())
    second = EditLog(log.path).replay(base())
    assert first == second


def test_invalid_edits_are_rejected_and_not_written(log: EditLog) -> None:
    with pytest.raises(EditLogError):
        log.append("delete", "roads", "osm:way/1", {"lanes": 1})
    with pytest.raises(EditLogError):
        log.append("set", "", "gers:a", {})
    with pytest.raises(EditLogError):
        log.append("set", "buildings", "gers:a", {"bad": object()})
    with pytest.raises(EditLogError):
        log.append("rename", "buildings", "gers:a", {})  # type: ignore[arg-type]
    assert not log.path.exists()


@pytest.mark.parametrize(
    "line",
    [
        "not json",
        "[1, 2]",
        '{"v":1,"seq":5,"op":"undo"}',
        '{"v":1,"seq":0,"op":"undo"}',
        '{"v":2,"seq":0,"op":"set","layer":"a","feature":"b"}',
        '{"seq":0,"op":"set","layer":"a","feature":"b"}',
        '{"v":1,"seq":0,"op":"set","layer":"a"}',
    ],
)
def test_corrupt_logs_are_reported(log: EditLog, line: str) -> None:
    log.path.write_text(line + "\n", encoding="utf-8")
    with pytest.raises(EditLogError):
        log.effective()
