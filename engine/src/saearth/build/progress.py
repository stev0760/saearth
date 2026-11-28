"""Build progress: the stages in order, each weighted by how long it takes, and the stop
check between and inside stages.

The weights are the seconds each stage took in a full Lock Haven build (one run on the
development machine, 2026-11-26, 446 s in all); they only shape the progress bar. Durations are kept
in memory for the build status and the progress messages, never written into the
build output (rule 8).
"""

from __future__ import annotations

import time
from collections.abc import Callable

STAGES: tuple[tuple[str, str, float], ...] = (
    ("elevation", "Ground: reading the elevation", 0.5),
    ("roads", "Roads: grading into the ground", 9.4),
    ("water", "Water: carving the river beds", 40.2),
    ("banks", "Flood banks", 0.5),
    ("road_surface", "Roads: surfaces and bridges", 24.8),
    ("buildings", "Buildings: shapes, facades and signs", 46.9),
    ("streetscape", "Streets: walks, steps and sidewalks", 69.3),
    ("props", "Trees and street furniture", 10.5),
    ("zones", "Zones and parked vehicles", 9.9),
    ("kit", "Small things: poles, bins and fences", 6.0),
    ("ground", "Ground: surfaces and textures", 8.4),
    ("forest", "Forest: planting the woods", 30.0),
    ("tiles", "Terrain tiles", 114.5),
    ("ring", "Scenic ring", 0.5),
    ("models", "Stand-ins, signs and radar", 62.1),
    ("files", "Placement files and railway", 4.6),
    ("paths", "Traffic paths", 2.1),
    ("shops", "Shops, garages and pickups", 4.2),
    ("script", "Game script", 0.9),
    ("places", "Teleport places", 0.5),
    ("findings", "Places that need a look", 6.5),
    ("done", "Done", 0.0),
)
STAGE_IDS = tuple(s[0] for s in STAGES)
_LABEL = {s[0]: s[1] for s in STAGES}
_WEIGHT = {s[0]: s[2] for s in STAGES}
_TOTAL = sum(_WEIGHT.values())
_START = {}
_acc = 0.0
for _id, _, _w in STAGES:
    _START[_id] = _acc / _TOTAL
    _acc += _w


def label(stage: str) -> str:
    return _LABEL[stage].split(":")[0]


class Progress:
    """Reports ``(fraction, "<stage label>: <detail>")`` and asks ``check`` (which
    raises to stop) at every report. ``timings`` collects seconds per stage."""

    def __init__(
        self,
        report: Callable[[float, str], None] | None = None,
        check: Callable[[], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._report = report
        self._check = check
        self._clock = clock
        self.current = ""
        self.order: list[str] = []
        self.timings: dict[str, float] = {}
        self._since = clock()
        self._last = (0.0, "")

    def stage(self, stage: str) -> None:
        if stage not in _LABEL:
            raise KeyError(stage)
        now = self._clock()
        if self.current:
            self.timings[self.current] = self.timings.get(self.current, 0.0) + now - self._since
        self._since = now
        self.current = stage
        self.order.append(stage)
        self._emit(_START[stage], _LABEL[stage])

    def within(self, done: int, total: int, detail: str) -> None:
        """Part of the current stage is done (``done`` of ``total``)."""
        share = _WEIGHT.get(self.current, 0.0) / _TOTAL
        fraction = _START.get(self.current, 0.0) + share * (done / total if total else 1.0)
        self._emit(fraction, f"{label(self.current)}: {detail}")

    def pulse(self) -> None:
        """Still working (``saearth.heartbeat``): runs the stop check and repeats the
        last report."""
        if self.current:
            self._emit(*self._last)

    def _emit(self, fraction: float, message: str) -> None:
        self._last = (fraction, message)
        if self._check is not None:
            self._check()
        if self._report is not None:
            self._report(min(max(fraction, 0.0), 1.0), message)
