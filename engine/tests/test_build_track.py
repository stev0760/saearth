"""Following a running build: live state for any caller, an estimate from the stage
times of finished builds (kept in the library, outside the build output), and words for
the last stretch."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from saearth.api import buildtrack
from saearth.build.progress import STAGES

LABEL = {sid: text for sid, text, _ in STAGES}


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_times_round_trip_and_the_estimate_prefers_this_map(tmp_path: Path) -> None:
    assert buildtrack.expected(tmp_path, "a")[1] == "a typical build"
    buildtrack.record_times(tmp_path, "b", {"buildings": 100.0, "finish": 40.0})
    times, source = buildtrack.expected(tmp_path, "a")
    assert source == "the last build on this computer" and times["buildings"] == 100.0
    assert times["tiles"] == 0.0  # a stage the last build did not report counts as none
    buildtrack.record_times(tmp_path, "a", {"buildings": 50.0})
    assert buildtrack.expected(tmp_path, "a") == (
        buildtrack.expected(tmp_path, "a")[0],
        "this map's last build",
    )
    assert buildtrack.expected(tmp_path, "a")[0]["buildings"] == 50.0
    assert buildtrack.times_path(tmp_path).parent.name == "stats"


def test_a_damaged_times_file_is_ignored(tmp_path: Path) -> None:
    path = buildtrack.times_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text("{not json", encoding="utf-8")
    assert buildtrack.expected(tmp_path, "a")[1] == "a typical build"
    buildtrack.record_times(tmp_path, "a", {"roads": 1.0})
    assert len(buildtrack.load_times(tmp_path)) == 1


def test_tracker_reports_by_expected_times_and_keeps_live_state() -> None:
    clock = Clock()
    seen: list[tuple[float, str]] = []
    expect = dict.fromkeys(buildtrack._ORDER, 0.0) | {"roads": 60.0, "tiles": 30.0, "finish": 10.0}
    tracker = buildtrack.Tracker(
        "m", lambda f, m: seen.append((f, m)), expect, "this map's last build", clock
    )
    with tracker:
        assert buildtrack.live("m") is not None
        tracker(0.0, LABEL["roads"])
        clock.now += 30.0
        half = buildtrack._START["roads"] + 0.5 * buildtrack._WEIGHT["roads"]
        tracker(half, LABEL["roads"].split(":")[0] + ": half way")
        state = buildtrack.live("m")
        assert state is not None
        assert state["elapsed_s"] == 30 and state["estimate_from"] == "this map's last build"
        assert state["left_s"] == 70  # half of roads by its own progress, tiles, finish
        clock.now += 30.0
        tracker(0.5, LABEL["tiles"])
        clock.now += 30.0
        tracker(1.0, LABEL["done"])
        last = buildtrack.live("m")
        assert last is not None and last["message"].startswith("Finishing")
        assert "about 10 s" in last["message"]
        clock.now += 12.0
        times = tracker.finished()
    assert buildtrack.live("m") is None
    fractions = [f for f, _ in seen]
    assert fractions == sorted(fractions) and fractions[-1] > 0.85
    assert times["roads"] == pytest.approx(60.0) and times["finish"] == pytest.approx(12.0)


def test_a_stop_raised_by_the_report_clears_the_live_state() -> None:
    class Cancelled(Exception):
        pass

    def report(fraction: float, message: str) -> None:
        raise Cancelled()

    tracker = buildtrack.Tracker("m", report, dict(buildtrack._TYPICAL), "a typical build")
    with pytest.raises(Cancelled), tracker:
        tracker(0.0, LABEL["roads"])
    assert buildtrack.live("m") is None


def test_status_shows_a_running_build(tmp_path: Path) -> None:
    tracker = buildtrack.Tracker(
        "x", lambda f, m: None, dict(buildtrack._TYPICAL), "a typical build"
    )
    with tracker:
        tracker(0.0, LABEL["water"])
        state = buildtrack.live("x")
        assert state is not None and state["recent"][-1]["message"] == LABEL["water"]
        assert state["left_s"] is not None and state["left_s"] > 0


def test_the_last_run_says_how_a_build_ended(tmp_path: Path) -> None:
    from saearth.api import buildtrack as bt

    build = tmp_path / "build"

    def last(folder: Path, running: bool) -> dict[str, Any]:
        out = bt.last_run(folder, running_now=running)
        assert out is not None
        return out

    assert bt.last_run(build, running_now=False) is None
    bt.record_run(build, "running")
    assert last(build, True)["state"] == "running"
    # Still "running" with no build going: the engine stopped while it ran.
    cut = last(build, False)
    assert cut["state"] == "cut_off" and "did not finish" in cut["summary"]
    bt.record_run(build, "stopped", stage="Buildings", elapsed_s=12)
    stopped = last(build, False)
    assert stopped["state"] == "stopped" and "Buildings" in stopped["summary"]
    bt.record_run(build, "failed", stage="Roads", message="boom", fix="report it")
    failed = last(build, False)
    assert failed["state"] == "failed" and failed["fix"] == "report it"
    bt.record_run(build, "finished", elapsed_s=3)
    assert last(build, False)["summary"] == "The last build finished."
