"""streetscape._near_any gives the same answer as measuring every pair."""

from __future__ import annotations

import numpy as np

from saearth.generate.streetscape import _near_any


def _every_pair(points: np.ndarray, centres: np.ndarray, radius: float) -> np.ndarray:
    out = np.zeros(points.shape[0], dtype=bool)
    for i, p in enumerate(points):
        if centres.shape[0]:
            out[i] = bool((np.hypot(*(centres - p).T) <= radius).any())
    return out


def test_near_any_matches_every_pair() -> None:
    rng = np.random.default_rng(7)
    for trial in range(300):
        n, m = int(rng.integers(0, 40)), int(rng.integers(0, 60))
        spread = float(rng.choice([5.0, 50.0, 2000.0]))
        radius = float(rng.choice([0.4, 1.0, 1.75, 6.0]))
        points = rng.uniform(-spread, spread, (n, 2))
        centres = rng.uniform(-spread, spread, (m, 2))
        if trial % 7 == 0 and n and m:
            # Centres exactly at the radius from a point.
            centres[0] = points[0] + [radius, 0.0]
        got = _near_any(points, centres, radius)
        assert got.dtype == bool and got.shape == (n,)
        assert (got == _every_pair(points, centres, radius)).all(), trial


def test_near_any_leaves_points_that_are_not_numbers_out() -> None:
    points = np.array([[0.0, 0.0], [np.nan, 1.0], [10.0, 10.0]])
    centres = np.array([[0.5, 0.0]])
    assert _near_any(points, centres, 1.0).tolist() == [True, False, False]


def test_cross3_is_np_cross_to_the_bit() -> None:
    from saearth.generate._vec import cross3

    rng = np.random.default_rng(3)
    for _ in range(2000):
        a, b = rng.normal(0, 1000, 3), rng.normal(0, 1, 3)
        assert cross3(a, b).tobytes() == np.cross(a, b).tobytes()
    rows_a, rows_b = rng.normal(0, 50, (64, 3)), rng.normal(0, 50, (64, 3))
    assert cross3(rows_a, rows_b).tobytes() == np.cross(rows_a, rows_b).tobytes()
    ints = np.array([1, 2, 3])
    assert cross3(ints, ints).dtype == np.cross(ints, ints).dtype


def test_swim_distance_is_the_cell_by_cell_search() -> None:
    from collections import deque

    from saearth.generate.waterexit import _STEPS, _swim_distance

    def by_cell(exits: np.ndarray, wet: np.ndarray, m: float) -> np.ndarray:
        rows, cols = wet.shape
        dist = np.full((rows, cols), np.inf)
        queue: deque[tuple[int, int]] = deque()
        for r0, c0 in zip(*np.nonzero(exits), strict=True):
            dist[r0, c0] = 0.0
            queue.append((int(r0), int(c0)))
        while queue:
            r, c = queue.popleft()
            d = dist[r, c] + m
            for dr, dc in _STEPS:
                rr, cc = r + dr, c + dc
                if 0 <= rr < rows and 0 <= cc < cols and wet[rr, cc] and dist[rr, cc] > d:
                    dist[rr, cc] = d
                    queue.append((rr, cc))
        return dist

    rng = np.random.default_rng(11)
    for _ in range(60):
        rows, cols = int(rng.integers(1, 40)), int(rng.integers(1, 40))
        wet = rng.random((rows, cols)) < float(rng.uniform(0.3, 0.95))
        exits = wet & (rng.random((rows, cols)) < 0.03)
        m = float(rng.choice([1.0, 2.0, 2.5, 0.7]))
        assert _swim_distance(exits, wet, m).tobytes() == by_cell(exits, wet, m).tobytes()


def test_near_any_handles_a_whole_town_at_once() -> None:
    """The streetscape measure asks for every walk point against every stair point."""
    import time

    rng = np.random.default_rng(5)
    points = rng.uniform(-3000, 3000, (200_000, 2))
    centres = rng.uniform(-3000, 3000, (150_000, 2))
    t0 = time.perf_counter()
    got = _near_any(points, centres, 0.6)
    assert time.perf_counter() - t0 < 30.0
    some = rng.choice(len(points), 300, replace=False)
    assert (got[some] == _every_pair(points[some], centres, 0.6)).all()
