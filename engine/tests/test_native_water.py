"""The trap check's compiled core and the beach planner's local resampling give exactly
what the full numpy pass gives (``saearth.generate._water_native``, ``waterexit``).

The compiled half runs only when ``saearth_native`` is installed and current; the
resampling half always runs."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from saearth.generate import _water_native as wn
from saearth.generate import waterexit as we
from saearth.generate._roadgrade import GridSpec, sample_triangles

SPACING = 12.5
N = 33
ORIGIN = (-200.0, -200.0)
LEVEL = 10.0

native = wn.installed_native()
needs_native = pytest.mark.skipif(native is None, reason="saearth_native is not installed")


def grid_ground(h: np.ndarray) -> Any:
    spec = GridSpec(SPACING, ORIGIN[0], ORIGIN[1], h.shape[0], h.shape[1])

    def ground(x: Any, y: Any) -> Any:
        return sample_triangles(h, spec, np.asarray(x, dtype=float), np.asarray(y, dtype=float))

    return ground


def random_cases() -> list[tuple[we.WaterField, Any, Any, Any, Any]]:
    rng = np.random.default_rng(34)
    out = [wn.check_case()]
    for rows, cols in ((40, 57), (64, 33), (1, 30), (25, 1)):
        level = np.where(
            rng.random((rows, cols)) < 0.7, 10.0 + rng.integers(0, 3, (rows, cols)), np.nan
        )
        g = 10.0 + rng.normal(0.0, 2.0, (rows, cols)).round(1)
        g[rng.random((rows, cols)) < 0.1] = np.inf
        slope = rng.uniform(0.0, 70.0, (rows, cols)).round(0)
        tops = np.where(rng.random((rows, cols)) < 0.05, 11.5, -np.inf)
        field_ = we.WaterField(-cols * 1.0, -rows * 1.0, 2.0, level)
        out.append((field_, g, slope, tops, (cols * 1.0 - 1.0, 6.0)))
    return out


@needs_native
def test_native_core_is_the_reference() -> None:
    for field_, g, slope, tops, edge in random_cases():
        for t in (tops, None):
            for e in (edge, None):
                a = we._trap_core_on(None, field_, g, slope, t, e)
                b = we._trap_core_on(native, field_, g, slope, t, e)
                assert wn.same_report(a, b)


@needs_native
def test_native_core_on_a_whole_canal() -> None:
    h = canal()
    f = field()
    rr, cc = we._near_cells(f)
    g = np.full(f.level.shape, np.inf)
    s = np.full(f.level.shape, 90.0)
    g[rr, cc], s[rr, cc] = we._ground_at(f, grid_ground(h), rr, cc)
    a = we._trap_core_on(None, f, g, s, None, (190.0, 8.0))
    b = we._trap_core_on(native, f, g, s, None, (190.0, 8.0))
    assert a.groups and wn.same_report(a, b)


def canal() -> np.ndarray:
    """A canal along y with sheer banks 9 m high: trapped everywhere."""
    t = ORIGIN[0] + np.arange(N) * SPACING
    x, _ = np.meshgrid(t, t)
    return np.where(np.abs(x) - 12.5 <= 1e-6, LEVEL - 4.0, LEVEL + 9.0).astype(np.float64)


def field() -> we.WaterField:
    return we.water_field([(-24.0, -200.0, 24.0, 200.0, LEVEL)], (-200.0, 200.0))


def bumpy() -> np.ndarray:
    """Banks of every kind round a canal: gentle, sheer, waded shallows, bumps."""
    rng = np.random.default_rng(81)
    h = canal()
    h += rng.normal(0.0, 1.5, h.shape)
    h[:, 20:] -= 6.0
    return h


def test_resampling_a_box_gives_the_full_samples_and_count() -> None:
    """Changes of a few nodes all over the grid (its border too): the cells resampled in
    the box, with the rest kept, are the full pass bit for bit, and the local trapped
    count is the whole check's."""
    f = we.water_field(
        [(-200.0, -200.0, 24.0, 200.0, LEVEL), (40.0, -150.0, 200.0, 120.0, LEVEL - 5.0)],
        (-200.0, 200.0),
    )
    rng = np.random.default_rng(34)
    h = bumpy()
    edge = (190.0, 8.0)
    check = we._LocalCheck(f, grid_ground(h), None, edge)
    rr, cc = we._near_cells(f)
    spots = [(0, 0), (0, N - 1), (N - 1, 0), (N - 1, N - 1), (1, 16), (16, 1), (31, 16), (16, 16)]
    spots += [(int(rng.integers(0, N)), int(rng.integers(0, N))) for _ in range(40)]
    for r, c in spots:
        targets = {}
        for dr, dc in ((0, 0), (0, 1), (1, 0), (-1, 2), (2, -1)):
            r2, c2 = r + dr, c + dc
            if 0 <= r2 < N and 0 <= c2 < N:
                targets[(r2, c2)] = float(h[r2, c2] + rng.normal(0.0, 5.0))
        trial = h.copy()
        for (a, b), v in targets.items():
            trial[a, b] = v
        box = we._ground_box(f, targets, SPACING, ORIGIN, h.shape)
        count = check.try_change(grid_ground(trial), box)
        gf = np.full(f.level.shape, np.inf)
        sf = np.full(f.level.shape, 90.0)
        gf[rr, cc], sf[rr, cc] = we._ground_at(f, grid_ground(trial), rr, cc)
        assert np.array_equal(check.g.view(np.uint64), gf.view(np.uint64))
        assert np.array_equal(check.slope.view(np.uint64), sf.view(np.uint64))
        full = we.trap_report(f, grid_ground(trial), edge=edge)
        assert count == full.trapped_cells
        if rng.random() < 0.3:
            report = check.accept()
            assert wn.same_report(report, full)
            h = trial
        else:
            check.undo()
        # The box is a real saving away from the border.
        if 3 <= r <= N - 6 and 3 <= c <= N - 6:
            assert (box[1] - box[0]) * (box[3] - box[2]) < f.level.size


def test_planning_with_local_ground_is_the_same_plan() -> None:
    h = canal()
    f = field()
    before = we.trap_report(f, grid_ground(h), edge=(190.0, 8.0))
    protect = np.zeros(h.shape, dtype=bool)
    protect[10, :] = True
    plans = [
        we.plan_beaches(
            h,
            SPACING,
            ORIGIN,
            f,
            before,
            protect,
            ground_of=grid_ground,
            max_beaches=20,
            edge=(190.0, 8.0),
            local_ground=local,
        )
        for local in (False, True)
    ]
    a, b = plans
    assert a.beaches
    assert a.beaches == b.beaches and a.left == b.left
    assert np.array_equal(a.heights, b.heights)
