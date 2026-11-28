"""Collision too far from its tile model's origin is cut and moved, never clamped or
dropped (docs/spikes/59)."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.build import colfit
from saearth.generate.bridges import CollisionTile
from saearth.generate.buildings import BuildingTileMesh
from saearth.model import coords


def wall(x0: float, x1: float, y: float) -> np.ndarray:
    """An upright wall quad from x0 to x1 at y, 0..10 m high, as two triangles."""
    a, b = [x0, y, 0.0], [x1, y, 0.0]
    c, d = [x1, y, 10.0], [x0, y, 10.0]
    return np.array([[a, b, c], [a, c, d]], dtype=np.float64)


def area(tris: np.ndarray) -> float:
    return float(
        np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1).sum() / 2
    )


def test_a_600_m_building_wall_is_cut_into_the_tiles_it_crosses() -> None:
    # The wall's centroid is in one tile; it runs 300 m either side of it.
    cx, cy = 125.0, 125.0
    tris = wall(cx - 300.0, cx + 300.0, cy)
    home = coords.tile_index(cx, cy)
    mesh = BuildingTileMesh(home, tris.reshape(-1, 3), np.arange(6).reshape(-1, 3), None, None)
    with pytest.raises(ValueError, match="COL3"):
        ox, oy = colfit.tile_centre(home)
        colfit.check_part(
            tris.reshape(-1, 3) - [ox, oy, 0.0], (ox, oy, 0.0), "sae_t", lambda x, y: ["b:long"]
        )
    out, moved = colfit.refit_building_tiles({home: mesh})
    assert moved == 2
    assert len(out) >= 3  # the wall crosses at least three 250 m tiles
    total = 0.0
    for t, m in out.items():
        p = np.asarray(m.positions)
        ox, oy = colfit.tile_centre(t)
        assert np.abs(p[:, 0] - ox).max() <= colfit.REACH_M
        assert np.abs(p[:, 1] - oy).max() <= colfit.REACH_M
        colfit.check_part(p - [ox, oy, 0.0], (ox, oy, 0.0), f"t{t}")
        total += area(p[np.asarray(m.triangles)])
    assert abs(total - area(tris)) < 1e-6  # nothing dropped


def test_structure_collision_keeps_its_surfaces_when_moved() -> None:
    tris = wall(-200.0, 400.0, 10.0)
    home = coords.tile_index(100.0, 10.0)
    tile = CollisionTile(
        home, tris.reshape(-1, 3), np.arange(6).reshape(-1, 3), np.array([7, 7], np.uint8)
    )
    near = wall(100.0, 110.0, 20.0)
    tile2 = CollisionTile(
        home, near.reshape(-1, 3), np.arange(6).reshape(-1, 3), np.array([3, 3], np.uint8)
    )
    out, moved = colfit.refit_collision_tiles({home: tile})
    assert moved == 2
    assert all(set(np.asarray(c.surfaces).tolist()) == {7} for c in out.values())
    out2, moved2 = colfit.refit_collision_tiles({home: tile2})
    assert moved2 == 0 and out2[home] is tile2


def test_the_guard_names_the_features_at_the_vertex() -> None:
    p = np.array([[0.0, -285.2, 0.0]])
    with pytest.raises(
        ValueError,
        match=r"osm:way/1 .*world \(10\.0, -275\.2\)|world \(10\.0, -275\.2\).*osm:way/1",
    ):
        colfit.check_part(p, (10.0, 10.0, 0.0), "sae_t567", lambda x, y: ["osm:way/1"])
