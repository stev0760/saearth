"""``sample_triangles`` on a float32 grid widens only the corners it reads: the same
numbers as widening the whole grid first."""

from __future__ import annotations

from typing import Any

import numpy as np

from saearth.generate._roadgrade import GridSpec, sample_bilinear, sample_triangles


def _reference(heights: np.ndarray, spec: GridSpec, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    fx = np.clip((np.asarray(x) - spec.x0) / spec.spacing, 0.0, spec.cols - 1.0)
    fy = np.clip((np.asarray(y) - spec.y0) / spec.spacing, 0.0, spec.rows - 1.0)
    c = np.minimum(np.floor(fx).astype(np.int64), spec.cols - 2)
    r = np.minimum(np.floor(fy).astype(np.int64), spec.rows - 2)
    u = fx - c
    v = fy - r
    h = np.asarray(heights, dtype=np.float64)
    a, b, cc, d = h[r, c], h[r, c + 1], h[r + 1, c], h[r + 1, c + 1]
    lower = a + u * (b - a) + v * (d - b)
    upper = a + v * (cc - a) + u * (d - cc)
    out: np.ndarray = np.where(u >= v, lower, upper)
    return out


def test_float32_grids_sample_as_if_widened_first() -> None:
    rng = np.random.default_rng(12)
    for dtype in (np.float32, np.float16, np.float64):
        h: Any = rng.normal(150.0, 40.0, size=(37, 29)).astype(dtype)
        spec = GridSpec(12.5, -100.0, -80.0, 37, 29)
        x = rng.uniform(-150.0, 300.0, 500)
        y = rng.uniform(-120.0, 400.0, 500)
        x[:50] = np.round(x[:50] / 12.5) * 12.5
        got = sample_triangles(h, spec, x, y)
        want = _reference(h, spec, x, y)
        assert got.dtype == want.dtype and got.tobytes() == want.tobytes()
        one = sample_triangles(h, spec, x[3], y[3])
        assert np.asarray(one).tobytes() == np.asarray(_reference(h, spec, x[3], y[3])).tobytes()


def test_float32_grids_sample_bilinear_as_if_widened_first() -> None:
    rng = np.random.default_rng(13)
    h = rng.normal(150.0, 40.0, size=(21, 33)).astype(np.float32)
    spec = GridSpec(12.5, -100.0, -80.0, 21, 33)
    x = rng.uniform(-150.0, 400.0, 500)
    y = rng.uniform(-120.0, 300.0, 500)
    got = sample_bilinear(h, spec, x, y)
    want = sample_bilinear(h.astype(np.float64), spec, x, y)
    assert got.dtype == want.dtype and got.tobytes() == want.tobytes()
