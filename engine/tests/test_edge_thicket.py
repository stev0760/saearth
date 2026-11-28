"""The thicket inside the map edge where woods meet it (docs/spikes/39)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pytest

from saearth.generate._propfeatures import PropArea
from saearth.generate.forest_style import ForestStyle, ForestStyleError, parse_forest_style
from saearth.generate.stands import StandKit, Stands, plan_stands
from saearth.generate.thicket import forest_runs, merge, plan_thicket

PRESET = """
forest kind oak   type=broadleaf leaf=leaf_a bark=bark_a height=14-20 crown=0.6 spread=0.3 lift=45
forest kind fir   type=conifer   leaf=leaf_b bark=bark_b height=16-24 crown=0.8 spread=0.2 lift=-10
forest mix mixed oak=3 fir=1
forest default mixed
forest stand spacing=6 jitter=0.9 edge=15 edge_keep=0.4 ragged=8 cards=5 variants=3
forest area wood density=1.0
forest collide half=0.3 height=6 reach=all
"""
TEXTURES = {
    "leaf_a": "sae_g_leaf_a",
    "bark_a": "sae_g_bark_a",
    "leaf_b": "sae_g_leaf_b",
    "bark_b": "sae_g_bark_b",
}
EDGE = (
    "forest edge spacing=2.5 start=9.5 depth=16 keep=0.9 taper=25 clear=1.2 scale=0.3-0.5 "
    "kinds=fir:2,oak:1\n"
)
HALF = 3000.0


def square(x0: float, y0: float, size: float) -> PropArea:
    ring = np.array([(x0, y0), (x0 + size, y0), (x0 + size, y0 + size), (x0, y0 + size)])
    return PropArea("w/1", "wood", (ring,), (("natural", "wood"),))


def flat(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.full(np.shape(x), 100.0)


def everywhere(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.ones(np.shape(x), dtype=bool)


def plan(areas: list[PropArea], style: ForestStyle) -> Stands:
    return plan_stands(areas, style, extent=(-HALF, HALF), ground=flat, free=everywhere)


@dataclass(frozen=True)
class Seg:
    side: str
    s0: float
    s1: float
    cover: str


def style() -> ForestStyle:
    return parse_forest_style(PRESET + EDGE)


def segs() -> list[Seg]:
    out = []
    for side in ("south", "east", "north", "west"):
        for k in range(480):
            s0 = k * 12.5
            # South: wooded from 5000 to 5900 m along; east: wooded all along; else open.
            if side == "south":
                cover = "forest" if 5000 <= s0 < 5900 else "open"
            elif side == "east":
                cover = "forest"
            else:
                cover = "open"
            out.append(Seg(side, s0, s0 + 12.5, cover))
    return out


def woods() -> Stands:
    # Woods along the south-east corner, so stand trees stand in the strip too.
    return plan([square(2500.0, -3000.0, 500.0)], style())


def test_parse_edge_line() -> None:
    edge = style().edge
    assert edge is not None
    assert edge.spacing_m == 2.5 and edge.start_m == 9.5 and edge.depth_m == 16.0
    assert edge.scale == (0.3, 0.5)
    assert edge.kinds == (("fir", 2.0), ("oak", 1.0))
    assert parse_forest_style(PRESET).edge is None
    with pytest.raises(ForestStyleError):
        parse_forest_style(PRESET + "forest edge kinds=palm:1\n")
    with pytest.raises(ForestStyleError):
        parse_forest_style(PRESET + "forest edge spacing=0.5\n")


def test_forest_runs_join_consecutive_wooded_segments() -> None:
    runs = forest_runs(segs())
    assert runs == [("south", 5000.0, 5900.0), ("east", 0.0, 6000.0)]


def test_thicket_stands_in_the_strip_on_wooded_edge_only() -> None:
    stands = woods()
    young = plan_thicket(
        forest_runs(segs()), style(), half=HALF, ground=flat, free=everywhere, stands=stands
    )
    assert len(young) > 1000
    d_south = young.y + HALF
    d_east = HALF - young.x
    d = np.minimum(d_south, d_east)
    assert d.min() >= 9.5 - 1e-6 and d.max() <= 9.5 + 16 + 1e-6
    # Only on the south side's wooded run (with the taper inside it) and the east side.
    south = d_south < d_east
    s = young.x[south] + HALF
    assert s.min() >= 5000.0 and s.max() <= 5900.0
    assert not ((young.y > HALF - 30) & (young.x < HALF - 30)).any()  # north side open
    assert not (young.x < -HALF + 30).any()  # west side open
    # Young trees, every trunk collides, no long-range crown.
    assert young.scale.min() >= 0.3 and young.scale.max() <= 0.5
    assert young.collide.all() and (young.rank >= 1.0).all()
    # Clear of the stand trees (those in the corner wood).
    corner = (young.x > 2400) & (young.y < -2400)
    assert corner.any()
    near = np.hypot(
        young.x[corner][:, None] - stands.x[None, :], young.y[corner][:, None] - stands.y[None, :]
    )
    assert near.min() >= 1.2
    # Dense: about one tree per spacing squared over the strip's outer two thirds.
    east_strip = (d_east < 9.5 + 10) & (young.y > -2000) & (young.y < 2000)
    assert east_strip.sum() / (4000 * 10.5) > 0.6 / 2.5**2


def test_thicket_is_deterministic_and_corners_planted_once() -> None:
    a = plan_thicket(
        forest_runs(segs()), style(), half=HALF, ground=flat, free=everywhere, stands=woods()
    )
    b = plan_thicket(
        forest_runs(segs()), style(), half=HALF, ground=flat, free=everywhere, stands=woods()
    )
    assert np.array_equal(a.x, b.x) and np.array_equal(a.kind, b.kind)
    pts = np.round(np.column_stack([a.x, a.y]), 3)
    assert len(np.unique(pts, axis=0)) == len(pts)
    # Sorted by tile.
    assert (np.diff(a.tile) >= 0).all()


def test_thicket_keeps_out_of_blocked_ground() -> None:
    def no_south(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.asarray(y > -HALF + 15.0)

    young = plan_thicket(
        forest_runs(segs()), style(), half=HALF, ground=flat, free=no_south, stands=woods()
    )
    assert (young.y > -HALF + 15.0).all()


def test_merge_keeps_stand_order_and_adds_the_thicket_per_tile() -> None:
    stands = woods()
    young = plan_thicket(
        forest_runs(segs()), style(), half=HALF, ground=flat, free=everywhere, stands=stands
    )
    both = merge(stands, young)
    assert len(both) == len(stands) + len(young)
    assert (np.diff(both.tile) >= 0).all()
    old = both.rank < 1.0
    assert np.array_equal(both.x[old], stands.x)
    # The kit builds them (young trees are the same templates, scaled).
    kit = StandKit(style(), TEXTURES)
    tile = int(young.tile[0])
    out = kit.tile(both, tile, (0.0, 0.0, 0.0), 64000)
    assert out.trees == int((both.tile == tile).sum())


def test_thicket_keeps_the_prop_clearance_from_placed_objects() -> None:
    # Placed objects the stands keep clear of (a prop tree at a wood edge, a kit pole, a
    # sign post) keep the young trees ``clear prop`` metres away too (docs/spikes/41).
    st = style()
    base = plan_thicket(
        forest_runs(segs()), st, half=HALF, ground=flat, free=everywhere, stands=woods()
    )
    pts = np.column_stack([base.x[::40], base.y[::40]])
    young = plan_thicket(
        forest_runs(segs()),
        st,
        half=HALF,
        ground=flat,
        free=everywhere,
        stands=woods(),
        occupied=pts,
    )
    assert 0 < len(young) < len(base)
    d = np.hypot(young.x[:, None] - pts[None, :, 0], young.y[:, None] - pts[None, :, 1])
    assert d.min() >= st.clear.prop_m
    # Nothing placed: the same trees as before.
    same = plan_thicket(
        forest_runs(segs()),
        st,
        half=HALF,
        ground=flat,
        free=everywhere,
        stands=woods(),
        occupied=np.zeros((0, 2)),
    )
    assert np.array_equal(same.x, base.x)


def test_thicket_trees_past_the_box_edge_are_not_planted_not_raised() -> None:
    # Bellefonte, 2026-11-27: tile_index raised for points just outside the core box.
    # The strip is laid out from an edge 20 m past the box, so its outer rows fall outside.
    young = plan_thicket(
        [("east", 0.0, 6040.0)], style(), half=3020.0, ground=flat, free=everywhere, stands=woods()
    )
    assert len(young) > 0
    assert young.x.max() <= 3000.0 and np.abs(young.y).max() <= 3000.0
