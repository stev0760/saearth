"""Following a running build: what it is doing now, how long it has run, about how long
is left, and the stage times of finished builds that the estimate comes from.

The engine's build reports ``(fraction, message)``; this wraps that report so that

- any caller (a second window, a reload) can ask ``get_build_status`` for the running
  build's stage, elapsed time, estimate and last messages (``live``);
- the bar moves by the stage times of the last build on this computer instead of the
  builder's fixed weights;
- the quiet last stretch after the last stage says what it is doing.

Stage times are kept in the library (``stats/build-times.json``), never in a map's
build output or manifest, so they cannot change what a build writes (rule 8). Times
here are measured with a monotonic clock and are only shown to the user.

How the last build of a map ended is kept beside its build (``build/last-run.json``,
not part of the output either): running, finished, stopped or failed, with the stage
it reached. A build can end while no window watches it (the app's connection dropped
while the computer slept), so this is how the app learns what happened. A record that
still says running while no build of the map runs means the engine itself stopped
during the build (the app was closed, the computer restarted).
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from saearth.build.progress import STAGES

STATS_DIR = "stats"
TIMES_FILE = "build-times.json"
KEEP_BUILDS = 20
RECENT_LINES = 12
FINISH = "finish"
"""The stretch after the last stage: checking the files and putting the build in place."""

_LABEL_TO_STAGE = {text: sid for sid, text, _ in STAGES}
_STAGE_TEXT = {sid: text for sid, text, _ in STAGES}
_ORDER = [sid for sid, _, _ in STAGES if sid != "done"]
_TYPICAL = {sid: weight for sid, _, weight in STAGES if sid != "done"} | {FINISH: 45.0}
"""Seconds per stage of the builder's own reference build, used before any build has
finished on this computer."""
_START: dict[str, float] = {}
_WEIGHT: dict[str, float] = {}
_total = sum(w for _, _, w in STAGES)
_acc = 0.0
for _sid, _, _w in STAGES:
    _START[_sid] = _acc / _total
    _WEIGHT[_sid] = _w / _total
    _acc += _w

RUN_FILE = "last-run.json"
RUN_STATES = ("running", "finished", "stopped", "failed")

_LIVE: dict[str, dict[str, Any]] = {}
_STOPS: dict[str, threading.Event] = {}
_LIVE_LOCK = threading.Lock()


def times_path(library_root: Path) -> Path:
    return library_root / STATS_DIR / TIMES_FILE


def load_times(library_root: Path) -> list[dict[str, Any]]:
    """Finished builds' stage times, oldest first (empty when none or unreadable)."""
    try:
        doc = json.loads(times_path(library_root).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return []
    builds = doc.get("builds") if isinstance(doc, dict) else None
    return [b for b in builds or [] if isinstance(b, dict) and isinstance(b.get("seconds"), dict)]


def record_times(library_root: Path, map_id: str, seconds: dict[str, float]) -> None:
    """Add a finished build's stage times (kept: the last ``KEEP_BUILDS``)."""
    builds = load_times(library_root)
    builds.append(
        {"map_id": map_id, "seconds": {k: round(float(v), 1) for k, v in seconds.items()}}
    )
    path = times_path(library_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"version": 1, "builds": builds[-KEEP_BUILDS:]}, indent=1)
    fd, tmp = tempfile.mkstemp(prefix=TIMES_FILE, dir=path.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    Path(tmp).replace(path)


def expected(library_root: Path, map_id: str) -> tuple[dict[str, float], str]:
    """Seconds per stage to expect, and where that comes from: this map's last
    build, else the last build of any map on this computer, else the reference."""
    builds = load_times(library_root)
    mine = [b for b in builds if b.get("map_id") == map_id]
    pick, source = (
        (mine[-1], "this map's last build")
        if mine
        else (builds[-1], "the last build on this computer")
        if builds
        else (None, "a typical build")
    )
    if pick is None:
        return dict(_TYPICAL), source
    seconds = {k: float(v) for k, v in pick["seconds"].items() if isinstance(v, (int, float))}
    return {k: seconds.get(k, 0.0) for k in (*_ORDER, FINISH)}, source


def record_run(build_dir: Path, state: str, **fields: Any) -> None:
    """Keep how the map's build is going or how it ended (``RUN_STATES``); fields:
    stage (the stage label it reached), elapsed_s, message, why, fix, detail. Never
    raises: this record must not be what fails a build."""
    if state not in RUN_STATES:
        raise ValueError(state)
    doc = {"version": 1, "state": state} | {k: v for k, v in fields.items() if v is not None}
    try:
        build_dir.mkdir(parents=True, exist_ok=True)
        path = build_dir / RUN_FILE
        fd, tmp = tempfile.mkstemp(prefix=RUN_FILE, dir=build_dir)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(doc, indent=1))
        Path(tmp).replace(path)
    except OSError:
        pass


def last_run(build_dir: Path, running_now: bool) -> dict[str, Any] | None:
    """How the map's last build went, with a plain ``summary``, or None when no build
    was recorded. ``running_now``: a build of the map runs at the moment; without one a
    record that says "running" becomes "cut_off" (the engine stopped mid-build)."""
    try:
        doc = json.loads((build_dir / RUN_FILE).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(doc, dict) or doc.get("state") not in RUN_STATES:
        return None
    out = {k: v for k, v in doc.items() if k != "version"}
    stage = out.get("stage")
    at = f" during: {stage}" if stage else ""
    if out["state"] == "running":
        if running_now:
            out["summary"] = "Building now."
        else:
            out["state"] = "cut_off"
            out["summary"] = (
                f"The last build did not finish: SAndbox Earth was closed or the computer "
                f"restarted while it ran{at}. The map as it was built before is kept."
            )
    elif out["state"] == "stopped":
        out["summary"] = (
            f"The last build was stopped before it finished{at}. The map as it was built "
            "before is kept."
        )
    elif out["state"] == "failed":
        out["summary"] = (
            f"The last build ended with an error{at}. The map as it was built before is kept."
        )
    else:
        out["summary"] = "The last build finished."
    return out


def request_stop(map_id: str) -> bool:
    """Ask the running build of the map in this engine to stop at its next check (for a
    window that did not start it). False when no build of the map runs here."""
    with _LIVE_LOCK:
        event = _STOPS.get(map_id)
    if event is None:
        return False
    event.set()
    return True


def live(map_id: str) -> dict[str, Any] | None:
    """The running build of the map in this engine, as last reported, or None."""
    with _LIVE_LOCK:
        state = _LIVE.get(map_id)
        return None if state is None else dict(state, recent=list(state["recent"]))


class Tracker:
    """Wraps a build's progress report (see the module text). Use as a context manager
    around the build; ``seconds()`` gives the stage times when it finished."""

    def __init__(
        self,
        map_id: str,
        report: Callable[[float, str], None],
        expect: dict[str, float],
        source: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.map_id = map_id
        self._report = report
        self._expect = expect
        self._source = source
        self._clock = clock
        self._started = clock()
        self._stage = ""
        self._stage_started = self._started
        self._times: dict[str, float] = {}
        self._fraction = 0.0
        self._recent: list[dict[str, Any]] = []
        self._stop = threading.Event()

    def __enter__(self) -> Tracker:
        with _LIVE_LOCK:
            _LIVE[self.map_id] = self._state("starting", None)
            _STOPS[self.map_id] = self._stop
        return self

    def __exit__(self, *exc: object) -> None:
        with _LIVE_LOCK:
            _LIVE.pop(self.map_id, None)
            _STOPS.pop(self.map_id, None)

    @property
    def stage_label(self) -> str:
        """The stage the build is in, as a user reads it (empty before the first)."""
        if not self._stage:
            return ""
        if self._stage == FINISH:
            return "Finishing"
        return _STAGE_TEXT[self._stage].split(":")[0]

    def elapsed(self) -> float:
        """Seconds since the build started (monotonic clock, shown only)."""
        return self._clock() - self._started

    def stop_requested(self) -> bool:
        """Whether another window asked this build to stop (``request_stop``)."""
        return self._stop.is_set()

    def finished(self) -> dict[str, float]:
        """Stage times, the last stretch included; call when the build has returned."""
        self._close_stage(self._clock())
        return dict(self._times)

    def __call__(self, fraction: float, message: str) -> None:
        now = self._clock()
        stage = _LABEL_TO_STAGE.get(message)
        if stage is not None:
            self._close_stage(now)
            self._stage = FINISH if stage == "done" else stage
            self._stage_started = now
        if self._stage == FINISH:
            seconds = round(self._expect.get(FINISH, 0.0))
            message = "Finishing: checking the new files and putting the build in place" + (
                f" (about {seconds} s)" if seconds else ""
            )
        share = None
        if stage is None and self._stage in _START and _WEIGHT[self._stage] > 0:
            share = (fraction - _START[self._stage]) / _WEIGHT[self._stage]
            share = min(max(share, 0.0), 1.0)
        left = self._left(now, share)
        total = sum(self._expect.values()) or 1.0
        self._fraction = max(self._fraction, min(1.0, max(0.0, 1.0 - left / total)))
        with _LIVE_LOCK:
            _LIVE[self.map_id] = self._state(message, left, now)
        self._report(self._fraction, message)

    def _close_stage(self, now: float) -> None:
        if self._stage:
            self._times[self._stage] = self._times.get(self._stage, 0.0) + now - self._stage_started
            self._stage_started = now

    def _left(self, now: float, share: float | None) -> float:
        """Seconds left by the expected stage times (the current stage by its own
        progress where it reports one, else by the time spent in it)."""
        if not self._stage:
            return sum(self._expect.values())
        if self._stage == FINISH:
            later: list[str] = []
        else:
            later = [*_ORDER[_ORDER.index(self._stage) + 1 :], FINISH]
        expect_here = self._expect.get(self._stage, 0.0)
        spent = now - self._stage_started
        here = expect_here * (1.0 - share) if share is not None else expect_here - spent
        return max(here, 0.0) + sum(self._expect.get(s, 0.0) for s in later)

    def _state(self, message: str, left: float | None, now: float | None = None) -> dict[str, Any]:
        now = self._clock() if now is None else now
        elapsed = now - self._started
        if not self._recent or self._recent[-1]["message"].split(":")[0] != message.split(":")[0]:
            self._recent.append({"elapsed_s": round(elapsed), "message": message})
        else:
            self._recent[-1] = {"elapsed_s": round(elapsed), "message": message}
        self._recent = self._recent[-RECENT_LINES:]
        over = (
            self._stage not in ("", FINISH)
            and now - self._stage_started > self._expect.get(self._stage, 0.0) * 1.5 + 30.0
        )
        return {
            "message": message,
            "fraction": round(self._fraction, 4),
            "elapsed_s": round(elapsed),
            "left_s": None if left is None else round(left),
            "estimate_from": self._source,
            "slower_than_expected": over,
            "recent": list(self._recent),
        }
