"""Segment indexes built over arrays against the loops they replaced: the same rows,
the same cells in the same order, the same lists."""

from __future__ import annotations

import itertools
from typing import Any

import numpy as np

from saearth.generate import _propspace as ps
from saearth.generate.kit_space import LineLayer


def _rows_reference(lines: Any) -> list[tuple[float, float, float, float, float, int]]:
    segs = []
    for n, (pts, half) in enumerate(lines):
        p = np.asarray(pts, dtype=np.float64).reshape(-1, np.asarray(pts).shape[-1])[:, :2]
        for (ax, ay), (bx, by) in itertools.pairwise(p):
            segs.append((float(ax), float(ay), float(bx), float(by), float(half), n))
    return segs


def test_line_layer_and_cells_match_the_loops() -> None:
    rng = np.random.default_rng(6)
    for case in range(25):
        lines: list[Any] = []
        for _ in range(int(rng.integers(0, 30))):
            k = int(rng.integers(1, 8))
            pts = rng.uniform(-500.0, 500.0, size=(k, int(rng.choice([2, 3]))))
            if case % 3 == 0:
                pts = np.round(pts / 40.0) * 40.0  # on cell lines
            half: Any = float(rng.choice([0.5, 3.0, 12.0]))
            if case % 4 == 1:
                half = np.float32(half)
            lines.append((pts, half))
        layer = LineLayer("test", lines)
        want = ps.SegmentIndex(_rows_reference(lines))
        assert layer.segments.tobytes() == want.data.tobytes()
        assert list(layer.index.cells.items()) == list(want.cells.items())
        assert list(want.cells.items()) == list(ps._segment_cells_loop(want.data, 30.0).items())
