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
