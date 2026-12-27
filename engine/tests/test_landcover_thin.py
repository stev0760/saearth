"""Land-cover woods kept cheap: small unmapped woodlots alone in a tile are left out, and
their trunks collide only near roads (docs/spikes/59)."""

from __future__ import annotations

import numpy as np

from saearth.generate.stands import Stands, thin_unmapped


def stands(tiles: list[int], xs: list[float]) -> Stands:
    n = len(tiles)
    f = np.zeros(n)
    i = np.zeros(n, dtype=np.int64)
    return Stands(
        np.asarray(xs, dtype=np.float64), f, f, i, i, f + 1.0, f, f, f, f,
        np.ones(n, dtype=bool), np.asarray(tiles, dtype=np.int64), f, ("oak",),
    )  # fmt: skip


def test_small_unmapped_woodlots_alone_in_a_tile_are_left_out() -> None:
    # Tile 1: 3 mapped + 2 unmapped trees (kept: the tile has a mapped wood).
    # Tile 2: 2 unmapped trees only (dropped: under the minimum).
    # Tile 3: 5 unmapped trees only (kept: at the minimum).
    tiles = [1, 1, 1, 1, 1, 2, 2, 3, 3, 3, 3, 3]
    xs = [0.0, 1, 2, 3, 4, 5, 6, 100, 101, 102, 103, 104]
    mapped = np.array([True] * 3 + [False] * 9)
    s = stands(tiles, xs)
    out, st = thin_unmapped(s, mapped, None, min_tile_trees=5, collide_reach_m=None)
    assert sorted(set(out.tile.tolist())) == [1, 3]
    assert len(out) == 10 and st["dropped_tiles"] == 1 and st["dropped_trees"] == 2


def test_unmapped_trunks_far_from_roads_do_not_collide_mapped_ones_do() -> None:
    s = stands([1, 1, 1, 1], [0.0, 10.0, 100.0, 200.0])
    mapped = np.array([True, False, False, True])

    def road_distance(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.abs(np.asarray(x))  # a road along x = 0

    out, st = thin_unmapped(s, mapped, road_distance, min_tile_trees=1, collide_reach_m=30.0)
    assert out.collide.tolist() == [True, True, False, True]
    assert st["collision_off"] == 1


def test_land_cover_trees_by_a_river_are_kept_in_a_sparse_tile() -> None:
    # The scene's river runs along y = 0, 60 m wide (|y| <= 30). A tile with a handful
    # of land-cover trees on its bank keeps them (a riverside gallery, RIVERSIDE_M);
    # the same few trees 100 m from the water are a woodlot and go.
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    from saearth.build.glue.forest import RIVERSIDE_M, riverside_test
    from saearth.generate.water import build_water_bodies
    from test_water_scene import EXTENT, FRAME, river_raw

    test = riverside_test(build_water_bodies(river_raw(pond=False), FRAME, EXTENT))
    ys = np.array([0.0, 35.0, 30.0 + RIVERSIDE_M - 3.0, 30.0 + RIVERSIDE_M + 5.0, 130.0])
    assert test(np.zeros(5), ys).tolist() == [True, True, True, False, False]
    assert test(np.array([5000.0]), np.array([0.0])).tolist() == [False]

    near = stands([1, 1, 1], [0.0, 10.0, 20.0])
    near = Stands(**{**near.__dict__, "y": np.array([40.0, 45.0, 50.0])})
    far = stands([2, 2, 2], [0.0, 10.0, 20.0])
    far = Stands(**{**far.__dict__, "y": np.array([130.0, 135.0, 140.0])})
    for s, kept in ((near, 3), (far, 0)):
        mapped = test(s.x, s.y)
        out, _ = thin_unmapped(s, mapped, None, min_tile_trees=150, collide_reach_m=None)
        assert len(out) == kept


def test_no_river_keeps_nothing_extra() -> None:
    from saearth.build.glue.forest import riverside_test

    assert riverside_test(None)(np.zeros(3), np.zeros(3)).tolist() == [False] * 3
