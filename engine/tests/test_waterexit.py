"""Ways out of the water (saearth.generate.waterexit, docs/spikes/34): the trap check on
synthetic banks and the beach rule."""

from __future__ import annotations

from typing import Any

import numpy as np

from saearth.generate import waterexit as we
from saearth.generate._roadgrade import GridSpec, sample_triangles

SPACING = 12.5
N = 33  # a 400 m square of terrain nodes
ORIGIN = (-200.0, -200.0)
LEVEL = 10.0


def grid_ground(h: np.ndarray) -> Any:
    spec = GridSpec(SPACING, ORIGIN[0], ORIGIN[1], h.shape[0], h.shape[1])

    def ground(x: Any, y: Any) -> Any:
        return sample_triangles(h, spec, np.asarray(x, dtype=float), np.asarray(y, dtype=float))

    return ground


def canal(bank_height: float, wall_cells: int = 1) -> np.ndarray:
    """A canal along y: bed nodes 4 m under the water at x -12.5..12.5, land beside it
    rising to LEVEL + bank_height over ``wall_cells`` grid cells from the first land
    node; the water planes cover x -24..24 (spilling under the bank)."""
    t = ORIGIN[0] + np.arange(N) * SPACING
    x, _ = np.meshgrid(t, t)
    d = np.abs(x) - 12.5  # distance outside the last bed node
    h = np.where(
        d <= 1e-6, LEVEL - 4.0, LEVEL + np.clip(d / (wall_cells * SPACING), 0, 1) * bank_height
    )
    return h.astype(np.float64)


def field() -> we.WaterField:
    return we.water_field([(-24.0, -200.0, 24.0, 200.0, LEVEL)], (-200.0, 200.0))


def test_water_field_rasterises_rectangles() -> None:
    f = we.water_field([(-4.0, -4.0, 4.0, 2.0, 5.0), (0.0, 0.0, 2.0, 2.0, 6.0)], (-100.0, 100.0))
    wet = np.isfinite(f.level)
    assert wet.sum() == 4 * 3
    assert np.nanmax(f.level) == 6.0 and np.nanmin(f.level) == 5.0


def test_gentle_banks_are_no_trap() -> None:
    h = canal(bank_height=3.0, wall_cells=2)  # 3 m over 25 m: 7 degrees
    r = we.trap_report(field(), grid_ground(h))
    assert r.trapped_shore_m == 0.0 and r.bodies_without_exit == 0
    assert r.exit_shore_m > 0


def test_quay_walls_trap_the_swimmer() -> None:
    h = canal(bank_height=12.0, wall_cells=1)  # 12 m in one cell: 44 degrees
    r = we.trap_report(field(), grid_ground(h))
    assert r.bodies == 1 and r.bodies_without_exit == 1
    assert r.trapped_shore_m > 300.0
    assert r.groups and all(not np.isfinite(g.distance_m) for g in r.groups)


def test_a_structure_wall_blocks_an_otherwise_good_bank() -> None:
    h = canal(bank_height=3.0, wall_cells=2)
    # Quay faces standing 3 m over the water along both shores (the water's edge is
    # near x = +-19.5 on this bank).
    faces = []
    for x in (-20.0, 20.0):
        pos = np.array([[x, -200.0, LEVEL - 4], [x, 200.0, LEVEL - 4], [x, 200.0, LEVEL + 3]])
        faces.append((pos, np.array([[0, 1, 2]])))
    walls = we.wall_segments(faces)
    assert walls.shape == (2, 5)
    r = we.trap_report(field(), grid_ground(h), walls)
    assert r.bodies_without_exit == 1


def test_one_exit_serves_the_swim_reach() -> None:
    h = canal(bank_height=12.0, wall_cells=1)
    # A gentle ramp on the east bank near y = 0.
    t = ORIGIN[0] + np.arange(N) * SPACING
    rows = np.abs(t) <= 13.0
    for c in range(N):
        if 25.0 <= t[c] <= 75.0:
            h[rows, c] = LEVEL + (t[c] - 25.0) * 0.2
    r = we.trap_report(field(), grid_ground(h))
    assert r.bodies_without_exit == 0
    # Shore near the ramp is served, shore 150 m away is not.
    assert r.trapped_shore_m > 0
    assert all(abs(g.y) > we.SWIM_REACH_M - 20 for g in r.groups)


def test_beaches_free_a_trapped_canal_without_new_water() -> None:
    h = canal(bank_height=6.0, wall_cells=1)  # 6 m in one cell: 26 degrees... steeper
    h[:, :] = np.where(h > LEVEL, LEVEL + 9.0, h)  # sheer: 9 m straight up at the edge
    f = field()
    before = we.trap_report(f, grid_ground(h))
    assert before.trapped_shore_m > 0
    protect = np.zeros(h.shape, dtype=bool)
    plan = we.plan_beaches(
        h, SPACING, ORIGIN, f, before, protect, ground_of=grid_ground, max_beaches=20
    )
    after = we.trap_report(f, grid_ground(plan.heights))
    assert plan.beaches
    assert after.trapped_shore_m < before.trapped_shore_m
    assert after.bodies_without_exit == 0
    # No land node was lowered to or below the water: the water planes stay valid.
    lowered = plan.heights < h - 1e-6
    assert np.all(plan.heights[lowered & (h > LEVEL)] >= LEVEL + we.DRY_M - 1e-6)
    # Deterministic.
    again = we.plan_beaches(
        h, SPACING, ORIGIN, f, before, protect, ground_of=grid_ground, max_beaches=20
    )
    assert np.array_equal(again.heights, plan.heights)


def test_protected_nodes_are_never_cut() -> None:
    h = canal(bank_height=9.0, wall_cells=1)
    f = field()
    before = we.trap_report(f, grid_ground(h))
    protect = np.ones(h.shape, dtype=bool)
    plan = we.plan_beaches(
        h, SPACING, ORIGIN, f, before, protect, ground_of=grid_ground, max_beaches=5
    )
    assert not plan.beaches and plan.left
    assert np.array_equal(plan.heights, h.astype(np.float32))


def test_protected_lines_mark_nodes_near_them() -> None:
    m = we.protected_nodes(
        (N, N), SPACING, ORIGIN, [(np.array([[-200.0, 0.0], [200.0, 0.0]]), 4.0)]
    )
    t = ORIGIN[1] + np.arange(N) * SPACING
    rows = np.nonzero(m.any(axis=1))[0]
    assert set(np.abs(t[rows])) <= {0.0, 12.5}


def test_a_trial_budget_stops_the_planner_and_says_so() -> None:
    # With a sea the planner gets a budget of tries (docs/spikes/81).
    h = canal(bank_height=6.0, wall_cells=1)
    h[:, :] = np.where(h > LEVEL, LEVEL + 9.0, h)
    f = field()
    before = we.trap_report(f, grid_ground(h))
    protect = np.zeros(h.shape, dtype=bool)
    plan = we.plan_beaches(
        h, SPACING, ORIGIN, f, before, protect, ground_of=grid_ground, max_trials=0
    )
    assert not plan.beaches
    assert plan.left and all(why == "trial budget reached" for _, _, why in plan.left)
    free = we.plan_beaches(h, SPACING, ORIGIN, f, before, protect, ground_of=grid_ground)
    assert free.beaches
