"""The compiled surface lookup and water-cover loops give exactly what the numpy
reference gives (``saearth.generate._terrain_native``): ``SurfaceSampler.top``,
``water._cell_min_rows`` and ``water._greedy``, compared to the bit on random and
awkward input. Skipped when ``saearth_native`` is not installed or not current."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from saearth.generate import _terrain_native as tn
from saearth.generate import roadride, water
from saearth.generate._roadgrade import GridSpec

native = tn.installed_native()
pytestmark = pytest.mark.skipif(native is None, reason="saearth_native is not installed")


def same(a: Any, b: Any) -> bool:
    a, b = np.asarray(a), np.asarray(b)
    return bool(a.dtype == b.dtype and a.shape == b.shape and a.tobytes() == b.tobytes())


def test_the_load_check_passes() -> None:
    assert native is not None
    assert tn._self_check(native)


def test_surface_top_matches_on_random_surfaces() -> None:
    assert native is not None
    rng = np.random.default_rng(11)
    for case in range(25):
        n = int(rng.integers(1, 400))
        tris = rng.uniform(-50.0, 50.0, size=(n, 3, 3))
        if case % 3 == 0:
            tris[:, :, 2] = np.round(tris[:, :, 2])  # stacked ties
        if case % 4 == 0:
            tris[: n // 2, :, :2] = np.round(tris[: n // 2, :, :2])  # shared corners
        s = roadride.surface_sampler([tris], bin_m=float(rng.choice([1.0, 4.0, 7.5])))
        m = int(rng.integers(1, 600))
        x = rng.uniform(-60.0, 60.0, m)
        y = rng.uniform(-60.0, 60.0, m)
        x[: m // 4] = np.round(x[: m // 4])  # on bin lines and corners
        y[: m // 4] = np.round(y[: m // 4])
        x[0], y[0] = -0.0, 0.0
        belows: list[Any] = [None, rng.uniform(-60.0, 60.0, m), np.array([3.0]), 7.0]
        for below in belows:
            want = roadride._top_py(s, x, y, below)
            index = tn._new_index(native, s)
            got = tn._top_native(index, x, y, below)
            assert got is not None
            assert same(want, got)
            assert same(want, s.top(x, y, below))


def test_surface_top_declines_what_it_does_not_take() -> None:
    assert native is not None
    tris = np.array([[[0.0, 0.0, 1.0], [4.0, 0.0, 1.0], [0.0, 4.0, 1.0]]])
    s = roadride.surface_sampler([tris])
    x = np.array([1.0, np.nan, 2.0])
    y = np.array([1.0, 1.0, np.inf])
    assert tn._top_native(tn._new_index(native, s), x, y, None) is None
    assert same(s.top(x, y), roadride._top_py(s, x, y))
    empty = roadride.surface_sampler([np.zeros((0, 3, 3))])
    assert same(empty.top(x, y), roadride._top_py(empty, x, y))
    assert s.top(np.zeros(0), np.zeros(0)).shape == (0,)


def test_cell_minimum_matches_on_random_grids() -> None:
    assert native is not None
    rng = np.random.default_rng(5)
    for case in range(12):
        rows, cols = (int(v) for v in rng.integers(2, 40, size=2))
        h = rng.normal(50.0, 8.0, size=(rows, cols))
        if case % 2:
            h = np.round(h)  # ties between the edges' minima
        h[0, 0] = -0.0
        spacing = float(rng.choice([12.5, 10.0, 7.3]))
        spec = GridSpec(spacing, float(rng.uniform(-90.0, -10.0)), -60.0, rows, cols)
        lat = water.Lattice(-100.0, 100.0, float(rng.choice([2.0, 2.5])))
        for _ in range(4):
            r0, c0 = (int(v) for v in rng.integers(0, 40, size=2))
            nr, nc = (int(v) for v in rng.integers(1, 60, size=2))
            want = water._cell_min_rows_py(h, spec, lat, r0, c0, nr, nc)
            got = tn.cell_min_rows(native, h, spec, lat, r0, c0, nr, nc)
            assert got is not None
            assert same(want, got)
            # A float32 grid widens exactly on both sides.
            h32: Any = h.astype(np.float32)
            assert same(
                water._cell_min_rows_py(h32, spec, lat, r0, c0, nr, nc),
                water._cell_min_rows(h32, spec, lat, r0, c0, nr, nc),
            )


def test_greedy_matches_on_random_windows() -> None:
    assert native is not None
    rng = np.random.default_rng(9)
    for case in range(40):
        rows, cols = (int(v) for v in rng.integers(1, 70, size=2))
        todo = rng.random((rows, cols)) < float(rng.uniform(0.05, 0.9))
        if case % 3 == 0:
            r, c = int(rng.integers(0, rows)), int(rng.integers(0, cols))
            todo[r : r + 20, c : c + 30] = True  # a large block
        free = todo | (rng.random((rows, cols)) < float(rng.uniform(0.0, 0.8)))
        for reject in (False, True):
            min_cells = float(rng.choice([0.0, 6.5, 75.0]))
            min_side = int(rng.integers(0, 6))
            t1, f1 = todo.copy(), free.copy()
            t2, f2 = todo.copy(), free.copy()
            want = water._greedy_py(t1, f1, reject, min_cells, min_side)
            got = tn.greedy(native, t2, f2, reject, min_cells, min_side)
            assert got == want
            assert same(t1, t2) and same(f1, f2)


def test_ring_surface_matches_on_random_meshes() -> None:
    from saearth.ring import far

    assert native is not None
    rng = np.random.default_rng(17)
    for case in range(10):
        n = int(rng.integers(3, 500))
        positions = rng.uniform(-900.0, 900.0, size=(n, 3))
        if case % 2:
            positions[:, :2] = np.round(positions[:, :2] / 50.0) * 50.0  # on cell lines
        triangles = rng.integers(0, n, size=(int(rng.integers(1, 400)), 3))
        m = int(rng.integers(1, 800))
        xs = rng.uniform(-950.0, 950.0, m)
        ys = rng.uniform(-950.0, 950.0, m)
        xs[: m // 5] = np.round(xs[: m // 5] / 100.0) * 100.0
        for take in ("max", "min"):
            want = far._surface_z_py(positions, triangles, xs, ys, take=take)
            got = tn.mesh_surface_z(positions, triangles, xs, ys, take == "max")
            assert got is not None
            assert same(want, got)
            assert same(want, far.surface_z(positions, triangles, xs, ys, take=take))
    # Declined: a negative index (numpy counts it from the end) and a NaN point.
    pos = np.array([[0.0, 0.0, 1.0], [9.0, 0.0, 1.0], [0.0, 9.0, 1.0]])
    assert tn.mesh_surface_z(pos, np.array([[0, 1, -1]]), np.ones(2), np.ones(2), True) is None
    assert (
        tn.mesh_surface_z(pos, np.array([[0, 1, 2]]), np.array([np.nan]), np.ones(1), True) is None
    )


def test_line_cells_match_the_loop_per_line() -> None:
    from saearth.generate import surfaces

    assert native is not None
    rng = np.random.default_rng(8)
    for case in range(20):
        lines: list[Any] = []
        for _ in range(int(rng.integers(0, 40))):
            n = int(rng.integers(1, 7))
            pts = rng.uniform(-80.0, 380.0, size=(n, 2))
            if case % 3 == 0:
                pts = np.round(pts / 2.5) * 2.5  # on cell lines
            half: Any = float(rng.choice([0.5, 1.5, 3.0, 4.25, 9.0]))
            if case % 4 == 1:
                half = np.float32(half)
            lines.append((pts, half))
        spacing = float(rng.choice([2.5, 5.0, 12.5]))
        origin = (float(rng.uniform(-10.0, 0.0)), -5.0)
        shape = (int(rng.integers(5, 90)), int(rng.integers(5, 90)))
        want = surfaces._line_cells_py(lines, origin, spacing, shape)
        got = tn.line_cells(surfaces._line_points(lines, spacing), origin, spacing, shape)
        assert got is not None
        assert same(want, got)
        assert same(want, surfaces.line_cells(lines, origin, spacing, shape))


def test_segment_hits_match_the_clearance_test() -> None:
    from saearth.generate._propspace import CELL_M, SegmentIndex

    assert native is not None
    rng = np.random.default_rng(23)
    for case in range(12):
        n = int(rng.integers(1, 300))
        a = rng.uniform(-400.0, 400.0, size=(n, 2))
        b = a + rng.uniform(-60.0, 60.0, size=(n, 2))
        if case % 3 == 0:
            b[: n // 3] = a[: n // 3]  # zero-length segments
        half = rng.choice([0.0, 1.5, 3.0, 7.0], size=n)
        segs = [
            (float(a[k, 0]), float(a[k, 1]), float(b[k, 0]), float(b[k, 1]), float(half[k]), k)
            for k in range(n)
        ]
        index = SegmentIndex(segs, reach=float(rng.choice([5.0, 30.0])))
        m = int(rng.integers(1, 500))
        x = rng.uniform(-450.0, 450.0, m)
        y = rng.uniform(-450.0, 450.0, m)
        x[: m // 4] = np.round(x[: m // 4] / CELL_M) * CELL_M  # on cell lines
        for margin in (0.0, 0.4, 2.5, -1.0):
            want = index.clearance(x, y) < margin
            grid = tn._new_segment_grid(native, index, CELL_M)
            raw = grid.hits(x, y, margin)
            assert raw is not None
            assert same(want, np.frombuffer(raw, dtype=np.bool_))
            assert same(want, index.hits(x, y, margin))
    empty = SegmentIndex([], reach=30.0)
    assert same(
        empty.hits(np.zeros(3), np.zeros(3), 1.0), empty.clearance(np.zeros(3), np.zeros(3)) < 1.0
    )
