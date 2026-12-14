"""``polyline_crossings`` with the box test over arrays against the loop over every
segment pair (the same points in the same order)."""

from __future__ import annotations

from typing import Any

import numpy as np

from saearth.generate import crossings


def test_crossings_match_the_loop_over_every_pair(monkeypatch: Any) -> None:
    monkeypatch.setattr(crossings, "_ARRAY_TEST_SEGMENTS", 2)  # the array test always
    rng = np.random.default_rng(14)
    for case in range(300):
        n, m = int(rng.integers(1, 12)), int(rng.integers(1, 60))
        p = rng.uniform(0.0, 100.0, size=(n, 2))
        q = rng.uniform(0.0, 100.0, size=(m, 2))
        if case % 3 == 0:  # shared vertices, touching ends and collinear runs
            p = np.round(p / 10.0) * 10.0
            q = np.round(q / 10.0) * 10.0
        pts_p: Any = [tuple(v) for v in p.tolist()]
        pts_q: Any = [tuple(v) for v in q.tolist()]
        if case % 5 == 0:
            pts_q = [(int(x), int(y)) for x, y in np.round(q)]
        want = crossings._polyline_crossings_py(pts_p, pts_q)
        assert crossings.polyline_crossings(pts_p, pts_q) == want
        assert crossings.polyline_crossings(pts_q, pts_p) == crossings._polyline_crossings_py(
            pts_q, pts_p
        )
