"""Forest stands: the preset table, the tree kit, the stand rule and the tile output."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from saearth.generate._propfeatures import PropArea
from saearth.generate.forest_style import ForestStyle, ForestStyleError, parse_forest_style
from saearth.generate.stands import StandKit, Stands, plan_stands, stand_crowns
from saearth.generate.treekit import tree_template, vertices_per_tree
from saearth.writers.dff import MAX_VERTICES, encode_dff

PRESET = """
# a comment
street widths footway=1.8
forest kind oak   type=broadleaf leaf=leaf_a bark=bark_a height=14-20 crown=0.6 spread=0.3 lift=45
forest kind fir   type=conifer   leaf=leaf_b bark=bark_b height=16-24 crown=0.8 spread=0.2 lift=-10
forest mix broadleaved oak=1
forest mix needleleaved fir=1
forest mix mixed oak=3 fir=1
forest default mixed
forest stand spacing=6 jitter=0.9 edge=15 edge_keep=0.4 ragged=8
forest stand steep=30 steep_keep=0.5 cards=5 variants=3
forest area wood density=1.0
forest area scrub density=0.3 scale=0.6
forest clear road=2.5 path=1.5 building=3 water=2 prop=3
forest collide half=0.3 height=6 reach=all
"""

TEXTURES = {
    "leaf_a": "sae_g_leaf_a",
    "bark_a": "sae_g_bark_a",
    "leaf_b": "sae_g_leaf_b",
    "bark_b": "sae_g_bark_b",
}


def square(x0: float, y0: float, size: float, ident: str = "w/1", **tags: str) -> PropArea:
    ring = np.array([(x0, y0), (x0 + size, y0), (x0 + size, y0 + size), (x0, y0 + size)])
    return PropArea(ident, "wood", (ring,), tuple(sorted({"natural": "wood", **tags}.items())))


def flat(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.full(np.shape(x), 100.0)


def everywhere(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.ones(np.shape(x), dtype=bool)


def plan(areas: list[PropArea], style: ForestStyle | None = None, **kw: Any) -> Stands:
    style = style or parse_forest_style(PRESET)
    kw.setdefault("ground", flat)
    kw.setdefault("free", everywhere)
    return plan_stands(areas, style, extent=(-3000.0, 3000.0), **kw)


def test_parse_preset() -> None:
    style = parse_forest_style(PRESET)
    assert sorted(style.kinds) == ["fir", "oak"]
    assert style.kinds["fir"].type == "conifer"
    assert style.kinds["oak"].height_m == (14.0, 20.0)
    assert style.stand.spacing_m == 6.0 and style.stand.cards == 5
    assert style.mix(None) == (("oak", 3.0), ("fir", 1.0))
    assert style.mix("needleleaved") == (("fir", 1.0),)
    assert style.areas["scrub"].density == 0.3
    assert style.collide.reach_m is None
    assert style.looks() == set(TEXTURES)


@pytest.mark.parametrize(
    "line",
    [
        "forest kind x type=palm leaf=a bark=b",
        "forest kind x type=broadleaf leaf=a",
        "forest mix mixed nobody=1",
        "forest stand spacing=0.5",
        "forest stand jitter=2",
        "forest wobble",
        "forest stand colour=red",
    ],
)
def test_bad_lines(line: str) -> None:
    text = PRESET + line + "\n"
    with pytest.raises(ForestStyleError):
        parse_forest_style(text)


def test_template_shape() -> None:
    style = parse_forest_style(PRESET)
    for name, kind in style.kinds.items():
        t = tree_template(kind, 0, 5)
        assert t.vertex_count == vertices_per_tree(5) == 26
        assert t.positions[:, 2].max() <= t.height_m * 1.05 + 1
        assert t.positions[:, 2].min() < 0  # the trunk is sunk below the seat
        # Every card is drawn from both sides: its triangles come in reversed pairs.
        cards = t.triangles[t.face_part == 1]
        assert len(cards) == 4 * 5
        assert {tuple(sorted(c)) for c in cards[0::4]} == {tuple(sorted(c)) for c in cards[2::4]}
        assert t.uvs.min() >= 0 and t.uvs[6:].max() <= 1.0, name
    a = tree_template(style.kinds["oak"], 0, 5)
    b = tree_template(style.kinds["oak"], 1, 5)
    assert not np.allclose(a.positions, b.positions)  # variants differ
    assert np.array_equal(a.positions, tree_template(style.kinds["oak"], 0, 5).positions)


def test_stands_fill_and_edge() -> None:
    wood = square(0, 0, 300)
    s = plan([wood])
    n = len(s)
    # About one tree per spacing squared, fewer at the thinned edge.
    assert 0.6 * 300 * 300 / 36 < n < 300 * 300 / 36
    assert (s.x > 0).all() and (s.x < 300).all() and (s.y > 0).all() and (s.y < 300).all()
    inner = (np.abs(s.x - 150) < 100) & (np.abs(s.y - 150) < 100)
    outer = ~((np.abs(s.x - 150) < 135) & (np.abs(s.y - 150) < 135))
    density_inner = inner.sum() / 200**2
    density_outer = outer.sum() / (300**2 - 270**2)
    assert density_outer < 0.85 * density_inner
    # Not a visible grid: positions are spread over the cells, not on cell centres.
    frac = ((s.x - (-3000)) / 6.0) % 1.0
    assert frac.std() > 0.2


def test_stands_deterministic_and_order_free() -> None:
    a = plan([square(0, 0, 200, "w/1"), square(150, 150, 200, "w/2")])
    b = plan([square(150, 150, 200, "w/2"), square(0, 0, 200, "w/1")])
    assert len(a) == len(b)
    for f in ("x", "y", "z", "kind", "variant", "scale", "heading", "tile"):
        assert np.array_equal(getattr(a, f), getattr(b, f)), f
    # The overlap is planted once.
    pts = set(zip(np.round(a.x, 6), np.round(a.y, 6), strict=True))
    assert len(pts) == len(a)


def test_clearances_respected() -> None:
    road_y = 100.0

    def free(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.abs(np.asarray(y) - road_y) > 6.0

    occupied = np.array([[50.0, 50.0], [120.0, 160.0]])
    s = plan([square(0, 0, 200)], free=free, occupied=occupied)
    assert (np.abs(s.y - road_y) > 6.0).all()
    d = np.hypot(s.x[:, None] - occupied[None, :, 0], s.y[:, None] - occupied[None, :, 1])
    assert d.min() >= 3.0


def test_leaf_type_and_mix() -> None:
    conifers = plan([square(0, 0, 200, leaf_type="needleleaved")])
    assert set(conifers.counts()) == {"fir"}
    broad = plan([square(0, 0, 200, leaf_type="broadleaved")])
    assert set(broad.counts()) == {"oak"}
    mixed = plan([square(0, 0, 300)]).counts()
    assert mixed["oak"] > 2 * mixed["fir"] > 0


def test_steep_ground_thinner() -> None:
    def steep(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.where(np.asarray(x) > 150, np.asarray(x) * 1.0, 0.0)  # 45 degrees east half

    s = plan([square(0, 0, 300)], ground=steep)
    west = (s.x < 140).sum()
    east = (s.x > 160).sum()
    assert east < 0.7 * west


def test_scrub_sparser_and_smaller() -> None:
    style = parse_forest_style(PRESET)
    ring = square(0, 0, 300).rings
    scrub = PropArea("s/1", "scrub", ring, (("natural", "scrub"),))
    s = plan([scrub], style)
    w = plan([square(0, 0, 300)], style)
    assert len(s) < 0.45 * len(w)
    assert s.scale.max() <= 0.6 * style.stand.scale[1] + 1e-9


def test_tile_mesh_limits_and_boxes() -> None:
    style = parse_forest_style(PRESET)
    kit = StandKit(style, TEXTURES)
    s = plan([square(-125, -125, 250)], style)  # tile 300 (centre tile) and neighbours
    tile = int(np.bincount(s.tile).argmax())
    ts = kit.tile(s, tile, (0.0, 0.0, 90.0), MAX_VERTICES)
    assert ts.mesh is not None and ts.dropped == 0
    assert ts.mesh.vertex_count == ts.trees * kit.per_tree
    assert len(ts.boxes) == ts.trees  # reach=all: every trunk collides
    lo, hi, surface = ts.boxes[0]
    assert surface == 43 and hi[2] - lo[2] > 2.0 and hi[0] - lo[0] < 1.2
    data = encode_dff(ts.mesh, model_name="sae_t300", ambient=0.0, diffuse=0.0)
    assert len(data) > 0
    # A tight cap drops trees, keeping within it.
    small = kit.tile(s, tile, (0.0, 0.0, 90.0), 100 * kit.per_tree)
    assert small.trees == 100 and small.dropped == ts.trees - 100
    assert small.mesh is not None and small.mesh.vertex_count <= 100 * kit.per_tree


def test_collide_reach() -> None:
    style = parse_forest_style(PRESET.replace("reach=all", "reach=20"))

    def road_distance(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.abs(np.asarray(y) - 0.0)

    s = plan([square(-100, -100, 200)], style, road_distance=road_distance)
    assert s.collide.any() and not s.collide.all()
    assert (np.abs(s.y[s.collide]) <= 20).all()


def test_crowns_agree_with_stands() -> None:
    style = parse_forest_style(PRESET)
    kit = StandKit(style, TEXTURES)
    s = plan([square(0, 0, 300)], style)
    crowns = stand_crowns(s, kit)
    assert 0 < len(crowns) <= (300 / 18 + 2) ** 2
    # Every crown sits where trees stand: within its cell of some tree.
    d = np.hypot(crowns.x[:, None] - s.x[None, :], crowns.y[:, None] - s.y[None, :]).min(axis=1)
    assert d.max() < 18.0
    assert (crowns.height > 8).all()
    empty = s.select(np.zeros(len(s), dtype=bool))
    assert len(stand_crowns(empty, kit)) == 0


def test_no_kinds_no_stands() -> None:
    style = parse_forest_style("street widths footway=1.8\n")
    s = plan([square(0, 0, 200)], style)
    assert len(s) == 0


def test_spacing_scales_count() -> None:
    style = parse_forest_style(PRESET)
    dense = plan([square(0, 0, 300)], replace(style, stand=replace(style.stand, spacing_m=4.5)))
    sparse = plan([square(0, 0, 300)], replace(style, stand=replace(style.stand, spacing_m=9.0)))
    assert 3.0 < len(dense) / len(sparse) < 5.0


def test_crown_look_from_leaf_textures() -> None:
    """docs/spikes/28: the far crowns take the trees' own colour: a shared texture of the
    leaf textures' mean (weighted by tree count) and a prelit colour per kind that makes
    up for each kind's leaf texture against the shared one."""
    from saearth.generate.stands import crown_look, leaf_prelit
    from saearth.generate.treekit import LEAF_TINT

    style = parse_forest_style(PRESET)
    kit = StandKit(style, TEXTURES)
    s = plan([square(0, 0, 300, leaf_type="mixed")], style)
    counts = s.counts()
    assert counts["oak"] > 0 and counts["fir"] > 0
    means = {"oak": (90.0, 120.0, 60.0), "fir": (40.0, 70.0, 50.0)}
    shared, prelit = crown_look(s, kit, means)
    w_oak = counts["oak"] / (counts["oak"] + counts["fir"])
    for c in range(3):
        want = w_oak * means["oak"][c] + (1 - w_oak) * means["fir"][c]
        assert shared[c] == pytest.approx(want)
    base = leaf_prelit(kit)
    for k in ("oak", "fir"):
        # prelit x shared texture == the kind's own prelit x its own leaf texture
        for c in range(3):
            assert prelit[k][c] * shared[c] == pytest.approx(base[k][c] * means[k][c])
    # The leaf prelit is the templates' leaf grey times the tint: green above red.
    assert base["oak"][1] > base["oak"][0]
    assert base["oak"][1] / base["oak"][0] == pytest.approx(LEAF_TINT[1] / LEAF_TINT[0])
    # One kind only: the shared texture is its leaf mean and the prelit its own.
    one = s.select(s.kind == s.kinds.index("oak"))
    shared1, prelit1 = crown_look(one, kit, means)
    assert shared1 == pytest.approx(means["oak"])
    assert prelit1["oak"] == pytest.approx(base["oak"])


def test_a_stand_past_the_box_edge_is_not_planted_not_raised() -> None:
    # Bellefonte, 2026-11-27: tile_index raised for points just outside the core box.
    # A wood across the east edge, planned on an extent 20 m larger than the box.
    stands = plan_stands(
        [square(2900.0, 0.0, 120.0)],
        parse_forest_style(PRESET),
        extent=(-3020.0, 3020.0),
        ground=flat,
        free=everywhere,
    )
    assert len(stands) > 0
    assert stands.x.max() <= 3000.0


def test_vegetation_belts_by_height_over_the_sea() -> None:
    """docs/spikes/100: a wood that does not say its leaf type takes the kinds of the
    belt its ground reaches; the line wanders by the blend; a mapped leaf type wins."""
    style = parse_forest_style(PRESET + "forest zone above=1000 kinds=fir:1 blend=50\n")
    assert [z.above_m for z in style.zones] == [1000.0]

    def slope_up(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return 600.0 + np.asarray(x, dtype=np.float64)  # 600 m at x = 0, 1,400 m at 800

    s = plan([square(0, 0, 800)], style, ground=slope_up)
    low = s.x < 340  # under 940 m: always under the belt
    high = s.x > 460  # over 1,060 m: always in it
    assert set(np.array(s.kinds)[s.kind[low]]) == {"oak", "fir"}  # the default mix
    assert set(np.array(s.kinds)[s.kind[high]]) == {"fir"}
    # The datum moves the belt: the same ground 500 m higher over the sea.
    s2 = plan([square(0, 0, 800)], style, ground=slope_up, datum=500.0)
    assert set(np.array(s2.kinds)[s2.kind[s2.x < 340]]) == {"fir"}
    # A wood mapped as broadleaved keeps its oaks above the line.
    s3 = plan([square(0, 0, 800, leaf_type="broadleaved")], style, ground=slope_up)
    assert set(s3.counts()) == {"oak"}
    with pytest.raises(ForestStyleError, match="unknown kind"):
        parse_forest_style(PRESET + "forest zone above=1000 kinds=palm:1\n")


def test_a_mapped_wood_takes_the_belt_kinds_of_its_own_leaf_type() -> None:
    """docs/spikes/100: the Taygetos firs are mapped as needleleaved woods. In a belt a
    mapped wood takes the belt's kinds of its own type, or keeps its mix when the belt
    has none; a mixed wood only from a belt with both types."""
    style = parse_forest_style(PRESET + "forest zone above=0 kinds=oak:1,fir:1" + "\n")
    needle = plan([square(0, 0, 300, leaf_type="needleleaved")], style)
    assert set(needle.counts()) == {"fir"}
    broad = plan([square(0, 0, 300, leaf_type="broadleaved")], style)
    assert set(broad.counts()) == {"oak"}
    mixed = plan([square(0, 0, 300, leaf_type="mixed")], style).counts()
    assert mixed["fir"] > 0.6 * mixed["oak"] > 0  # the belt's 1:1, not the mix's 1:3
    only_oak = parse_forest_style(PRESET + "forest zone above=0 kinds=oak:1" + "\n")
    assert set(plan([square(0, 0, 300, leaf_type="needleleaved")], only_oak).counts()) == {"fir"}
    assert set(plan([square(0, 0, 300, leaf_type="mixed")], only_oak).counts()) == {"oak", "fir"}
