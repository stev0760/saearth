"""The crown colour of ``canopy_mesh`` on Python floats against numpy's rule."""

from __future__ import annotations

import numpy as np

from saearth.generate import canopy


def _numpy_rule(base: np.ndarray, factor: float) -> tuple[int, int, int, int]:
    r, g, b = (int(v) for v in np.clip(np.rint(base * factor), 0, 255))
    return (r, g, b, 255)


def test_shade_matches_numpy() -> None:
    rng = np.random.default_rng(4)
    bases = [rng.uniform(-20.0, 300.0, 3) for _ in range(300)]
    bases += [np.array([0.5, 1.5, 2.5]), np.array([254.5, 255.5, -0.5]), np.array([90.0, 120, 60])]
    factors = [*rng.uniform(0.0, 2.5, 40), 1.0, 0.5, 2.0, 0.0, -1.0, 1e308, np.inf, -np.inf]
    for base in bases:
        values = base.tolist()
        for factor in factors:
            assert canopy._shade(base, values, float(factor)) == _numpy_rule(base, float(factor))
