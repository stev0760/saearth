"""The buildings stage's array forms give the same bits as the loops they replace."""

from __future__ import annotations

import math

import numpy as np

from saearth.generate import _buildgeom as bg
from saearth.generate._roadgrade import GridSpec
from saearth.model.buildings import points_in_rings


def _rings(rng: np.random.Generator, n: int) -> list[np.ndarray]:
    out = []
    for _ in range(n):
        k = int(rng.integers(3, 12))
        ang = np.sort(rng.uniform(0, 2 * np.pi, k))
        r = rng.uniform(2.0, 40.0, k)
        c = rng.uniform(-300, 300, 2)
        ring = np.column_stack([c[0] + r * np.cos(ang), c[1] + r * np.sin(ang)])
        if rng.random() < 0.3:
            ring = np.round(ring / 2.5) * 2.5  # corners on grid lines, level edges
        out.append(ring)
    return out


def _points_in_rings_loop(x: np.ndarray, y: np.ndarray, rings: list[np.ndarray]) -> np.ndarray:
    inside = np.zeros(np.shape(x), dtype=bool)
    for ring in rings:
        px, py = ring[:, 0], ring[:, 1]
        qx, qy = np.roll(px, -1), np.roll(py, -1)
        for i in range(len(px)):
            if py[i] == qy[i]:
                continue
            straddle = (py[i] > y) != (qy[i] > y)
            xc = px[i] + (y - py[i]) * (qx[i] - px[i]) / (qy[i] - py[i])
            inside ^= straddle & (x < xc)
    return inside


def test_points_in_rings_matches_the_edge_loop() -> None:
    rng = np.random.default_rng(7)
    for _ in range(60):
        rings = _rings(rng, int(rng.integers(1, 4)))
        x = rng.uniform(-350, 350, 500)
        y = rng.uniform(-350, 350, 500)
        # Points on the corners and on grid lines, where ties decide.
        corners = np.vstack(rings)
        x = np.concatenate([x, corners[:, 0], np.round(x / 2.5) * 2.5])
        y = np.concatenate([y, corners[:, 1], np.round(y / 2.5) * 2.5])
        assert np.array_equal(points_in_rings(x, y, rings), _points_in_rings_loop(x, y, rings))
        gx, gy = np.meshgrid(x[:40], y[:30])
        assert np.array_equal(points_in_rings(gx, gy, rings), _points_in_rings_loop(gx, gy, rings))


def test_edge_crossings_match_the_edge_loop() -> None:
    rng = np.random.default_rng(11)
    for spacing in (2.0, 2.5, 12.5):
        spec = GridSpec(spacing, -400.0, -400.0, 400, 400)
        for ring in _rings(rng, 200):
            q = np.roll(ring, -1, axis=0)
            fp = np.column_stack(
                [(ring[:, 0] - spec.x0) / spec.spacing, (ring[:, 1] - spec.y0) / spec.spacing]
            )
            fq = np.column_stack(
                [(q[:, 0] - spec.x0) / spec.spacing, (q[:, 1] - spec.y0) / spec.spacing]
            )
            fast = bg._edge_crossings(ring, q, fp, fq)
            slow = bg._edge_crossings_loop(ring, q, fp, fq)
            if slow is None or slow.size == 0:
                assert fast is None or fast.size == 0
                continue
            assert fast is not None
            assert fast.dtype == slow.dtype and fast.shape == slow.shape
            assert fast.tobytes() == slow.tobytes()


def test_edge_crossings_keep_raising_on_values_that_are_not_finite() -> None:
    p = np.array([[0.0, 0.0], [math.nan, 1.0]])
    q = np.roll(p, -1, axis=0)
    try:
        bg._edge_crossings(p, q, p, q)
    except ValueError:
        return
    raise AssertionError("expected the loop's ValueError")
