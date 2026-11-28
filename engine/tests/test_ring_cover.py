"""Far forest cover and canopy (saearth.ring.cover)."""

from __future__ import annotations

import numpy as np

from saearth.ring import cover as rc


def _terrain(n: int = 81, spacing: float = 250.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    t = (np.arange(n) - n // 2) * spacing
    x, y = np.meshgrid(t, t)
    z = 300.0 + 150.0 * np.sin(x / 600.0) * np.cos(y / 800.0)
    return x, y, z


def test_cover_learned_from_the_core_follows_the_terrain() -> None:
    x, y, z = _terrain()
    slope = rc.slope_deg(z, 250.0)
    tpi = rc.relative_height(z, 250.0)
    # The core: woods on the upper slopes and tops only.
    forest = (tpi > 10.0).astype(float)
    core = (np.abs(x) <= 3000) & (np.abs(y) <= 3000)
    table = rc.fit_cover(slope, tpi, forest, core)
    share = rc.predict_cover(table, slope, tpi)
    assert share[tpi > 35].mean() > 0.9
    assert share[tpi < -35].mean() < 0.1
    patches = rc.patch_cover(share, x, y)
    assert set(np.unique(patches).tolist()) <= {0.0, 1.0}
    assert np.array_equal(patches, rc.patch_cover(share, x, y))
    # A treeless core gives a treeless ring.
    bare = rc.fit_cover(slope, tpi, np.zeros_like(z), core)
    assert rc.predict_cover(bare, slope, tpi).max() == 0.0


def test_patch_cover_follows_the_share() -> None:
    x, y, _ = _terrain(161, 125.0)
    share = np.full(x.shape, 0.6)
    patches = rc.patch_cover(share, x, y)
    assert abs(patches.mean() - 0.6) < 0.02
    # Coherent woods, not salt and pepper: most neighbours agree.
    agree = (patches[:, 1:] == patches[:, :-1]).mean()
    assert agree > 0.8


def test_speckle_texture_keeps_the_crown_colour_on_average() -> None:
    colour = (48.0, 54.0, 34.0)
    img = rc.canopy_speckle(colour)
    assert img.shape == (rc.SPECKLE_PX, rc.SPECKLE_PX, 4)
    mean = img[..., :3].reshape(-1, 3).mean(axis=0)
    assert np.allclose(mean, colour, atol=1.5)
    assert img[..., :3].std() > 3.0  # a pattern, not a flat colour
    assert np.array_equal(img, rc.canopy_speckle(colour))


def test_belt_points_stand_in_the_belt_where_wooded() -> None:
    size = rc.CrownSize(radius_m=9.8, height_m=18.0, spacing_m=15.9)

    def wooded_east(px: np.ndarray, py: np.ndarray) -> np.ndarray:
        return (px > 0).astype(float)

    pts = rc.belt_points(wooded_east, 3000.0, 600.0, 200.0, size)
    d = np.maximum(np.abs(pts.x), np.abs(pts.y)) - 3000.0
    assert len(pts) > 500
    assert (d > 0).all() and (d <= 600.0).all()
    assert (pts.x > 0).all()
    near = d <= 200.0
    # Near the edge at the stand-ins' spacing, further out at twice it.
    dens_near = near.sum() / (200.0 * 6000.0 / 2)
    dens_far = (~near).sum() / (400.0 * 6000.0 / 2)
    assert 2.5 < dens_near / dens_far < 5.5
    again = rc.belt_points(wooded_east, 3000.0, 600.0, 200.0, size)
    assert np.array_equal(pts.x, again.x)


def test_ridge_nodes_are_wooded_tops() -> None:
    z = np.zeros((9, 9))
    z[4, 4] = 50.0
    z[2, 2] = 50.0
    cover = np.ones_like(z)
    cover[2, 2] = 0.0
    ridge = rc.ridge_nodes(z, cover, 4.0)
    assert ridge.sum() == 1 and ridge[4, 4]
    pts = rc.ridge_points(np.array([0.0]), np.array([0.0]), 6, 70.0, rc.CrownSize(9.8, 18, 15.9))
    assert len(pts) == 6 and (np.abs(pts.x) <= 70).all()
