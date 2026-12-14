"""``fill_even_odd`` over all edges at once against the loop per edge it replaced (the
same nodes), including the copy in ``zones``."""

from __future__ import annotations

from typing import Any

import numpy as np

from saearth.generate import _propfeatures, zones


def test_fill_matches_the_loop_per_edge() -> None:
    rng = np.random.default_rng(31)
    for case in range(80):
        rings: list[Any] = []
        for _ in range(int(rng.integers(0, 6))):
            n = int(rng.integers(1, 12))
            ring = rng.uniform(-60.0, 260.0, size=(n, 2))
            if case % 3 == 0:
                ring = np.round(ring / 5.0) * 5.0  # vertices on node rows and columns
            rings.append(ring)
        step = float(rng.choice([2.5, 5.0, 7.3, -5.0]))
        x0, y0 = float(rng.uniform(-20.0, 0.0)), float(rng.uniform(-20.0, 0.0))
        shape = (int(rng.integers(1, 60)), int(rng.integers(1, 60)))
        want = _propfeatures._fill_even_odd_py(rings, x0, y0, step, shape)
        assert np.array_equal(_propfeatures.fill_even_odd(rings, x0, y0, step, shape), want)
        assert np.array_equal(zones.fill_even_odd(rings, x0, y0, step, shape), want)
    # Rings the arrays do not take go to the reference: float32, and too short.
    other: list[Any] = [
        np.array([[0.0, 0.0], [10.0, 5.0]]),
        np.array([[0, 0], [9, 0], [0, 9]], dtype=np.float32),
    ]
    assert np.array_equal(
        _propfeatures.fill_even_odd(other, 0.0, 0.0, 1.0, (9, 9)),
        _propfeatures._fill_even_odd_py(other, 0.0, 0.0, 1.0, (9, 9)),
    )
