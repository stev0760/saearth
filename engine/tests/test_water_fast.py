"""The water stage's faster paths against the rules they replace (same output, bit for
bit): ``rasterise_line_patch`` against the full-lattice line rule, and ``cover_water``
with the group masks kept across its fill passes."""

from __future__ import annotations

import itertools
import math
from typing import Any

import numpy as np

from saearth.generate import water
from saearth.generate.water import Lattice, rasterise_line, rasterise_line_patch


def _rasterise_line_reference(points: np.ndarray, width: float, lat: Lattice) -> np.ndarray:
    """The line rule as it was: every segment drawn into a full-lattice mask."""
    n = lat.n
    out = np.zeros((n, n), dtype=bool)
    half = width / 2.0
    for (ax, ay), (bx, by) in itertools.pairwise(points):
        c0 = max(math.floor((min(ax, bx) - half - lat.lo) / lat.m), 0)
        c1 = min(math.ceil((max(ax, bx) + half - lat.lo) / lat.m), n - 1)
        r0 = max(math.floor((min(ay, by) - half - lat.lo) / lat.m), 0)
        r1 = min(math.ceil((max(ay, by) + half - lat.lo) / lat.m), n - 1)
        if c1 < c0 or r1 < r0:
            continue
        gx, gy = np.meshgrid(lat.x(np.arange(c0, c1 + 1)), lat.y(np.arange(r0, r1 + 1)))
        dx, dy = bx - ax, by - ay
        dd = dx * dx + dy * dy
        t = np.clip(((gx - ax) * dx + (gy - ay) * dy) / dd, 0.0, 1.0) if dd > 0 else 0.0
        dist = np.hypot(gx - (ax + t * dx), gy - (ay + t * dy))
        out[r0 : r1 + 1, c0 : c1 + 1] |= dist <= half
    return out


def test_line_patch_matches_the_full_lattice_rule() -> None:
    lat = Lattice(-200.0, 200.0)
    rng = np.random.default_rng(7)
    cases = [
        np.array([[0.0, 0.0], [50.0, 10.0]]),
        np.array([[-250.0, -10.0], [250.0, 30.0]]),  # runs off both sides
        np.array([[300.0, 300.0], [400.0, 350.0]]),  # wholly outside
        np.array([[5.0, 5.0], [5.0, 5.0]]),  # a zero-length segment
        np.array([[1.0, 1.0]]),  # a single point: no segment
        np.array([[-199.0, -199.0], [199.0, 199.0], [-199.0, 199.0]]),
    ]
    cases += [rng.uniform(-260.0, 260.0, size=(int(rng.integers(2, 9)), 2)) for _ in range(60)]
    for points in cases:
        for width in (0.5, 3.0, 7.3, 22.0):
            want = _rasterise_line_reference(points, width, lat)
            assert np.array_equal(rasterise_line(points, width, lat), want)
            got = rasterise_line_patch(points, width, lat)
            if got is None:
                assert not want.any() or len(points) < 2
                continue
            r0, c0, mask = got
            full = np.zeros_like(want)
            full[r0 : r0 + mask.shape[0], c0 : c0 + mask.shape[1]] = mask
            assert np.array_equal(full, want)


def test_cover_passes_share_the_masks_without_changing_the_cover(monkeypatch: Any) -> None:
    """``_cover_group`` with and without the kept masks gives the same cover on a
    scene that takes fill passes."""
    from test_water_cover import run

    for step in (False, True):
        carve, with_memo = run(step=step)
        _check_without_memo(carve, with_memo, monkeypatch)


def _check_without_memo(carve, with_memo, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    plain = water._cover_group

    def no_memo(*args, **kwargs):  # type: ignore[no-untyped-def]
        kwargs.pop("memo", None)
        return plain(*args[:11], **kwargs)  # every pass makes its masks again

    monkeypatch.setattr(water, "_cover_group", no_memo)
    without = water.cover_water(carve, max_quads=255)
    monkeypatch.setattr(water, "_cover_group", plain)
    assert with_memo.rects == without.rects
    assert np.array_equal(with_memo.grade.heights, without.grade.heights)
    assert with_memo.filled_nodes == without.filled_nodes
