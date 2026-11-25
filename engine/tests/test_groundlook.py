"""Ground looks: look per cell, textured tile mesh, tints and stand-in colours."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.catalog.looks import LookTableError, load_look_table, parse_look_table
from saearth.generate import groundlook as gl
from saearth.generate.surfaces import Surface


def lookset() -> gl.LookSet:
    return gl.LookSet.build(
        {
            "grass_field": (100.0, 120.0, 60.0),
            "wood": (110.0, 90.0, 60.0),
            "paved": (70.0, 70.0, 72.0),
        },
        {"grass_field": 250 / 30, "wood": 250 / 30, "paved": 250 / 24},
    )


def test_snap_period() -> None:
    assert gl.snap_period(8.0) == pytest.approx(250 / 31)
    assert gl.snap_period(1000.0) == 250.0
    assert 250 / gl.snap_period(6.25) == pytest.approx(40)
    with pytest.raises(ValueError):
        gl.snap_period(0)


def test_appearance_replaces_under_road() -> None:
    c = np.array([[Surface.UNDER_ROAD, Surface.WOOD], [Surface.ROAD, Surface.UNDER_ROAD]])
    w = np.array([[Surface.URBAN_GRASS, Surface.WOOD], [Surface.FIELD, Surface.UNDER_ROAD]])
    out = gl.appearance_classes(c, w)
    assert out.tolist() == [[Surface.URBAN_GRASS, Surface.WOOD], [Surface.FIELD, Surface.FIELD]]
    assert gl.appearance_classes(c).tolist()[0][0] == Surface.FIELD


def test_every_class_with_a_look_is_in_the_table() -> None:
    table = load_look_table()
    for name in gl.GROUND_LOOK.values():
        assert name in table


def test_look_indices_fallback() -> None:
    ls = lookset()
    cells = np.array([[Surface.WOOD, Surface.ROCK], [Surface.PAVED, Surface.FIELD]], dtype=np.uint8)
    idx = gl.look_indices(cells, ls)
    names = [[ls.names[i] for i in row] for row in idx]
    assert names == [["wood", "grass_field"], ["paved", "grass_field"]]


def test_node_colours_average_neighbours() -> None:
    cells = np.zeros((2, 2, 3))
    cells[0, 0] = 100.0
    nodes = gl.node_colours(cells)
    assert nodes.shape == (3, 3, 3)
    assert nodes[0, 0, 0] == 100.0
    assert nodes[1, 1, 0] == 25.0
    assert nodes[2, 2, 0] == 0.0


def tile_inputs(steps: int = 4) -> tuple[np.ndarray, np.ndarray, gl.LookSet]:
    h = np.arange((steps + 1) ** 2, dtype=np.float64).reshape(steps + 1, steps + 1) * 0.1
    looks = np.zeros((steps, steps), dtype=np.int64)
    looks[:, steps // 2 :] = 1
    return h, looks, lookset()


def test_ground_tile_layout_and_uvs() -> None:
    steps = 4
    h, looks, ls = tile_inputs(steps)
    cell_rgb = gl.cell_colours(looks, ls)
    node_rgb = gl.node_colours(cell_rgb)
    shade = np.ones_like(h)
    g = gl.ground_tile(
        h, 12.5, (-25.0, -25.0), 0, 0, steps, looks, node_rgb, shade, ls, (0.0, 0.0, 1.0)
    )
    assert g.triangles.shape == (2 * steps * steps, 3)
    assert g.face_looks.tolist() == np.repeat(looks.ravel(), 2).tolist()
    # Vertices are duplicated only on the boundary column (one extra per node there).
    assert len(g.positions) == (steps + 1) ** 2 + (steps + 1)
    # Triangle order and winding as the plain grid: first cell (a, b, d), (a, d, c).
    p = g.positions[g.triangles[0]]
    assert p[0, :2].tolist() == [-25.0, -25.0] and p[1, :2].tolist() == [-12.5, -25.0]
    assert p[2, :2].tolist() == [-12.5, -12.5]
    assert p[0, 2] == pytest.approx(h[0, 0] - 1.0)
    # UVs in metres from the tile corner over the look's repeat.
    period = ls.periods[looks[0, 0]]
    assert g.uvs[g.triangles[0][1]].tolist() == pytest.approx([12.5 / period, 0.0])
    # Inside an area the tint is neutral: the texture shows at its own colour.
    inside = g.colors[g.triangles[0][0], :3]
    assert inside.tolist() == [128, 128, 128]


def test_ground_tile_tint_ramps_across_boundary() -> None:
    steps = 4
    h, looks, ls = tile_inputs(steps)
    node_rgb = gl.node_colours(gl.cell_colours(looks, ls))
    g = gl.ground_tile(
        h, 12.5, (0.0, 0.0), 0, 0, steps, looks, node_rgb, np.ones_like(h), ls, (0, 0, 0)
    )
    # On the boundary column the two looks' vertices both aim at the same blended colour.
    on_line = np.isclose(g.positions[:, 0], 25.0)
    by_look: dict[int, np.ndarray] = {}
    for f, tri in zip(g.face_looks, g.triangles, strict=True):
        for v in tri:
            if on_line[v]:
                by_look[int(f)] = g.colors[v, :3].astype(float)
    left, right = by_look[0] * ls.means[0] / 128, by_look[1] * ls.means[1] / 128
    assert np.allclose(left, right, atol=2.5)


def test_ground_tile_deterministic() -> None:
    h, looks, ls = tile_inputs(6)
    node_rgb = gl.node_colours(gl.cell_colours(looks, ls))
    shade = gl.hillshade(h, 12.5, (-0.5, 0.5, 0.7071))
    a = gl.ground_tile(h, 12.5, (0, 0), 1, 1, 4, looks, node_rgb, shade, ls, (0, 0, 0))
    b = gl.ground_tile(h, 12.5, (0, 0), 1, 1, 4, looks, node_rgb, shade, ls, (0, 0, 0))
    assert np.array_equal(a.positions, b.positions) and np.array_equal(a.colors, b.colors)


def test_lod_colours_box_filter() -> None:
    cells = np.zeros((20, 20, 3))
    cells[:10, :10] = 90.0
    lod = gl.lod_colours(cells, 10)
    assert lod.shape == (3, 3, 3)
    assert lod[0, 0, 0] == 90.0
    assert lod[1, 1, 0] == pytest.approx(22.5)
    assert lod[2, 2, 0] == 0.0


def test_hillshade_range() -> None:
    flat = gl.hillshade(np.zeros((4, 4)), 10.0, (0.0, 0.0, 1.0))
    assert np.allclose(flat, 1.2)


def test_look_table_parse_errors() -> None:
    ok = parse_look_table("a texture=x txd=y.txd metres=5  # c\n\n# only comment\n")
    assert ok["a"].txd == "y" and ok["a"].metres == 5.0
    for bad in (
        "a texture=x txd=y",
        "a texture=x txd=y metres=-1",
        "a foo=1 texture=x txd=y metres=1",
        "a texture=x txd=y metres=1\na texture=x txd=y metres=1",
    ):
        with pytest.raises(LookTableError):
            parse_look_table(bad)


def test_gather_textures_from_synthetic_archive(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from saearth.catalog.looks import gather_textures
    from saearth.writers.img import write_img
    from saearth.writers.txd import Texture, build_txd

    px = bytes([10, 200, 30, 255]) * 64
    a = build_txd([Texture("grassy", 8, 8, px), Texture("other", 8, 8, px)])
    b = build_txd([Texture("rocky", 8, 8, px)])
    (tmp_path / "models").mkdir()
    write_img([("one.txd", a), ("two.txd", b)], tmp_path / "models" / "gta3.img")
    table = parse_look_table(
        "grass texture=GRASSY txd=one metres=8\n"
        "rock texture=rocky txd=one metres=8\n"
        "none texture=missing txd=one metres=8\n"
    )
    got, problems = gather_textures(tmp_path, table)
    assert set(got) == {"grass", "rock"}
    assert got["grass"].name == "grassy"
    assert any("rock" in p and "another" in p for p in problems)
    assert any("none" in p and "not in gta3.img" in p for p in problems)


def test_tile_skirts_face_outwards() -> None:
    h = np.full((9, 9), 10.0)
    pos, tris, nodes = gl.tile_skirts(h, 10.0, (0.0, 0.0), 0, 0, 8, 4, 3.0, (40.0, 40.0, 0.0))
    assert tris.shape == (4 * 2 * 2, 3) and nodes.shape == (len(pos),)
    assert pos[:, 2].min() == 7.0 and pos[:, 2].max() == 10.0
    t = pos[tris]
    normal = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    centre = t.mean(axis=1)
    outward = (normal[:, :2] * centre[:, :2]).sum(axis=1)  # tile centre is the origin
    assert (outward > 0).all()
    assert np.allclose(normal[:, 2], 0.0)


def test_tint_sets_target_colour() -> None:
    table = parse_look_table("w texture=x txd=y metres=8 tint=50,100,25\n")
    assert table["w"].tint == (50.0, 100.0, 25.0)
    with pytest.raises(LookTableError):
        parse_look_table("w texture=x txd=y metres=8 tint=1,2\n")
    ls = gl.LookSet.build(
        {"wood": (100.0, 100.0, 100.0)}, {"wood": 10.0}, {"wood": (50.0, 100.0, 25.0)}
    )
    looks = np.zeros((2, 2), dtype=np.int64)
    rgb = gl.cell_colours(looks, ls)
    node = gl.node_colours(rgb)
    g = gl.ground_tile(
        np.zeros((3, 3)), 10.0, (0, 0), 0, 0, 2, looks, node, np.ones((3, 3)), ls, (0, 0, 0)
    )
    assert g.colors[0, :3].tolist() == [64, 128, 32]


def test_stock_looks_found_in_install() -> None:
    """Every texture named in data/textures/stock-looks.txt is in the user's gta3.img
    (game files: skipped unless SAEARTH_SA_INSTALL is set)."""
    import os
    from pathlib import Path

    from saearth.catalog.looks import gather_textures

    install = os.environ.get("SAEARTH_SA_INSTALL")
    if not install:
        pytest.skip("SAEARTH_SA_INSTALL is not set")
    table = load_look_table()
    got, problems = gather_textures(Path(install), table)
    assert set(got) == set(table), problems
    assert not problems


def test_draped_faces_take_the_look_and_colour_of_the_ground_under_them() -> None:
    from saearth.generate.groundlook import LookSet, draped_look, ground_tile

    looks = LookSet.build(
        {"grass_lawn": (90.0, 120.0, 60.0), "wood": (60.0, 70.0, 40.0)},
        {"grass_lawn": 6.25, "wood": 10.0},
    )
    heights = np.zeros((3, 3))
    cell_looks = np.array([[0, 1], [0, 1]], dtype=np.int64)
    node_rgb = np.full((3, 3, 3), 100.0)
    node_rgb[:, 2] = 50.0
    shade = np.ones((3, 3))
    # One face over each cell, one corner exactly on a grid node.
    tris = np.array(
        [
            [[0.0, 0.0, 0.0], [5.0, 1.0, 0.0], [1.0, 5.0, 0.0]],
            [[12.5, 0.0, 0.0], [18.0, 2.0, 0.0], [14.0, 6.0, 0.0]],
        ]
    )
    d = draped_look(tris, 12.5, (0.0, 0.0), cell_looks, node_rgb, shade, looks)
    assert d.face_looks.tolist() == [0, 1]
    ground = ground_tile(
        heights, 12.5, (0.0, 0.0), 0, 0, 2, cell_looks, node_rgb, shade, looks, (0.0, 0.0, 0.0)
    )
    # The corner on node (0, 0) with look 0 has the ground mesh's colour there.
    at = np.flatnonzero(np.abs(ground.positions[:, :2]).sum(axis=1) < 1e-9)
    assert any((ground.colors[i] == d.colors[0, 0]).all() for i in at)
    # Colour fades between nodes (100 at x = 0 to 50 at x = 25).
    assert d.colors[1, 1, 0] < d.colors[1, 0, 0]
    assert np.allclose(d.uvs[0, 1], [5.0 / 6.25, 1.0 / 6.25])
