"""The far land's no-gap rule (saearth.ring.far, docs/spikes/31-night-ground-ring.md)."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.ring import far

CORE = 1000.0
SPACING = 12.5
RING_SPACING = 250.0
RING_HALF = 3000.0


def _core_heights() -> np.ndarray:
    """A hillside with a narrow valley (60 m wide, 40 m deep) crossing the east edge
    between two ring samples, and a little noise."""
    n = round(2 * CORE / SPACING) + 1
    t = np.linspace(-CORE, CORE, n)
    x, y = np.meshgrid(t, t)
    z = 100.0 + 0.05 * x + 10 * np.sin(x / 90.0) * np.cos(y / 70.0)
    z -= 40.0 * np.exp(-(((y - 125.0) / 30.0) ** 2))
    return np.asarray(z, dtype=np.float64)


def _ring_grid(core: np.ndarray, lift: float = 0.0) -> tuple[far.Grid, np.ndarray]:
    n = round(2 * RING_HALF / RING_SPACING) + 1
    t = np.linspace(-RING_HALF, RING_HALF, n)
    x, y = np.meshgrid(t, t)
    z = 100.0 + 0.05 * x + 10 * np.sin(x / 90.0) * np.cos(y / 70.0)
    # The ring's own samples on the core edge are the core's heights there.
    inside = (np.abs(x) <= CORE) & (np.abs(y) <= CORE)
    k = round(RING_SPACING / SPACING)
    off = round((RING_HALF - CORE) / RING_SPACING)
    m = round(2 * CORE / RING_SPACING) + 1
    z[off : off + m, off : off + m] = core[::k, ::k]
    assert inside.sum() == m * m
    rgb = np.full((n, n, 3), 100, dtype=np.uint8)
    cover = np.zeros((n, n))
    return far.Grid(z, RING_SPACING, RING_HALF, rgb, cover), np.full((n, n), lift)


def _floor(core: np.ndarray) -> far.Grid:
    z = far.lower_envelope(core, SPACING, far.FLOOR_STEP_M, far.LOD_PAD_M, sink=0.5)
    z = z - far.FLOOR_MARGIN_M
    n = z.shape[0]
    return far.Grid(z, far.FLOOR_STEP_M, CORE, np.full((n, n, 3), 90, np.uint8), np.zeros((n, n)))


def _green(x: float, y: float) -> tuple[int, int, int]:
    return (40, 80, 40)


def test_old_band_leaves_a_slot_over_the_valley() -> None:
    core = _core_heights()
    ring, lift = _ring_grid(core)
    old = far.band_a(ring, None, CORE, 2000.0, lift, _green, 0.0)
    rep = far.seam_report(old.positions, old.triangles, core, SPACING, CORE)
    assert rep.rim_rise_m > 10.0  # the 250 m chord over a 40 m deep valley
    assert rep.coverage == 0.0
    assert rep.floor_clearance_m is None


def test_floor_band_closes_every_gap() -> None:
    core = _core_heights()
    ring, lift = _ring_grid(core, lift=8.0)
    new = far.band_a(ring, _floor(core), CORE, 2000.0, lift, _green, 0.0)
    rep = far.seam_report(new.positions, new.triangles, core, SPACING, CORE)
    assert rep.rim_rise_m <= -far.FLOOR_MARGIN_M + 1e-6
    assert rep.rim_open_m == 0.0
    assert rep.coverage == 1.0
    assert rep.floor_clearance_m is not None
    assert rep.floor_clearance_m >= far.FLOOR_MARGIN_M - 1e-6


def test_floor_is_below_the_coarser_stand_in_ground_too() -> None:
    core = _core_heights()
    floor = _floor(core)
    # The stand-in ground: every second sample, sunk 0.5 m.
    lod = core[::2, ::2] - 0.5
    t = np.arange(-CORE + 3.0, CORE, 7.0)
    gx, gy = (a.ravel() for a in np.meshgrid(t, t))
    lod_z = far.grid_height(lod, 2 * SPACING, CORE, gx, gy)
    floor_z = far.grid_height(floor.z, far.FLOOR_STEP_M, CORE, gx, gy)
    assert float((lod_z - floor_z).min()) >= far.FLOOR_MARGIN_M - 1e-6


def test_band_mesh_is_wound_up_and_closed_at_the_rim() -> None:
    core = _core_heights()
    ring, lift = _ring_grid(core)
    mesh = far.band_a(ring, _floor(core), CORE, 2000.0, lift, _green, 0.0)
    p, t = mesh.positions, mesh.triangles
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    assert (cross > 0).all()
    # Watertight in plan: the area covered equals the band's square.
    assert float(cross.sum() / 2) == pytest.approx((2 * 2000.0) ** 2, rel=1e-9)


def test_outer_band_rim_lies_under_the_inner_band_edge() -> None:
    n = round(2 * RING_HALF / RING_SPACING) + 1
    t = np.linspace(-RING_HALF, RING_HALF, n)
    x, y = np.meshgrid(t, t)
    z = 200.0 + 60.0 * np.sin(x / 300.0) * np.cos(y / 410.0)
    ring = far.Grid(z, RING_SPACING, RING_HALF, np.full((n, n, 3), 99, np.uint8), np.zeros((n, n)))
    lift = np.zeros((n, n))
    hole = 1000.0
    inner = far.band_a(ring, None, 0.0, hole, lift, _green, 0.0)
    old = far.band_b(ring, 4, hole, RING_HALF, lift, _green, 0.0, rim_rule=False)
    new = far.band_b(ring, 4, hole, RING_HALF, lift, _green, 0.0)
    ex, ey = far.edge_points(hole, 25.0)
    edge = far.surface_z(inner.positions, inner.triangles, ex, ey)
    ox = ex + np.sign(ex) * (np.abs(ex) >= hole - 1e-6) * 0.05
    oy = ey + np.sign(ey) * (np.abs(ey) >= hole - 1e-6) * 0.05
    rise_old = far.surface_z(old.positions, old.triangles, ox, oy) - edge
    rise_new = far.surface_z(new.positions, new.triangles, ox, oy) - edge
    assert np.nanmax(rise_old) > 0.0
    assert np.nanmax(rise_new) <= -far.BAND_MARGIN_M + 0.01  # sampled 5 cm outside


def test_lower_envelope_rejects_a_step_that_does_not_tile() -> None:
    with pytest.raises(ValueError):
        far.lower_envelope(np.zeros((9, 9)), 12.5, 30.0)


def test_floor_margin_deepens_inside_the_core() -> None:
    m = far.floor_margin(121, far.FLOOR_STEP_M, 3000.0)
    assert m[0, 60] == far.FLOOR_MARGIN_M
    assert m[5, 60] == far.FLOOR_MARGIN_M  # 250 m in
    assert m[60, 60] == far.FLOOR_DEEP_MARGIN_M
    assert np.all(np.diff(m[:61, 60]) >= 0)
