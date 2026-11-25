"""Facade textures composed from (synthetic) stock pieces, and textured building meshes.

No game data: every image here is made in the test."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from saearth.catalog.looks import parse_look_table
from saearth.generate import building_class as bc
from saearth.generate import buildings as gb
from saearth.generate._facademesh import front_edge, needed_keys
from saearth.generate.building_preset import parse_building_preset
from saearth.generate.building_style import choose_styles, roof_rules
from saearth.generate.facades import (
    band_key,
    band_key_height,
    build_facade_looks,
    compose_bay,
    needed_stock_looks,
    resample,
    texture_name,
)
from saearth.generate.radar import MapLayers, render_map
from saearth.model.buildings import Building, ring_centroid, signed_area
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

TABLE = parse_look_table(
    """
wall_a texture=wa txd=t metres=2
sheet_a texture=sa txd=t metres=3 height=3
win texture=wi txd=t metres=1 height=1.5
door texture=do txd=t metres=1 height=2
shop texture=sh txd=t metres=1.5 height=3
garage texture=ga txd=t metres=2.5 height=2
roof_a texture=ra txd=t metres=2
flat_a texture=fa txd=t metres=6 tint=120,120,120
conc texture=co txd=t metres=3
"""
)
PRESET = parse_building_preset(
    """
region t
defaults foundation=conc soffit=wall_a chimney=wall_a porch=wall_a dock=conc canopy=conc
defaults spire=roof_a
facade sheet upper=sheet_a wall=wall_a door=door garage=garage shop=shop bay=3 tints=200,180,160
facade comp window=win wall=wall_a door=door shop=shop bay=3 sill=0.9
class house facades=sheet roofs=roof_a flat=flat_a front=door porch=1 chimney=1 overhang=0.4
class commercial facades=comp flat=flat_a front=shop parapet=0.9
class church facades=sheet roofs=roof_a pitched=yes pitch=45 span=24 area=1200 steeple=yes
class default facades=sheet flat=flat_a
"""
)


def solid(rgb: tuple[int, int, int], h: int = 32, w: int = 32) -> np.ndarray:
    img = np.zeros((h, w, 4), dtype=np.uint8)
    img[..., :3] = rgb
    img[..., 3] = 255
    return img


def images() -> dict[str, np.ndarray]:
    out = {
        "wall_a": solid((100, 100, 100)),
        "sheet_a": solid((150, 120, 90)),
        "win": solid((20, 40, 200)),
        "door": solid((200, 20, 20)),
        "shop": solid((20, 200, 20)),
        "garage": solid((240, 240, 240)),
        "roof_a": solid((60, 60, 60)),
        "flat_a": solid((90, 90, 90)),
        "conc": solid((130, 130, 130)),
    }
    # Asymmetric door: its top half is white, so up and down can be told apart.
    out["door"][:16, :, :3] = 255
    return out


def test_compose_bay_piece_stands_on_the_bottom_edge() -> None:
    img = compose_bay(
        solid((100, 100, 100), 16, 16), (1.0, 1.0), 4.0, 4.0, images()["door"], (1.0, 2.0), 0.0
    )
    assert img.shape == (256, 256, 4)
    # Rows run top to bottom: the door fills the lower half of the middle column.
    col = img[:, 128, :3]
    assert (col[:120] == 100).all()  # wall above the door
    assert (col[-60:, 0] == 200).all()  # red lower half of the door at the bottom
    assert (col[136:180] == 255).all()  # white upper half above it
    # Wall at the sides.
    assert (img[:, 5, :3] == 100).all()


def test_compose_bay_tiles_wall_whole_times_and_counts_pieces() -> None:
    wall = solid((100, 100, 100), 8, 8)
    wall[:, 0, :3] = 0  # a dark stripe on the left edge of each repeat
    img = compose_bay(wall, (1.0, 1.0), 3.0, 6.0, None)
    assert img.shape == (512, 256, 4)  # twice as tall as wide
    assert compose_bay(wall, (1.0, 1.0), 3.0, 4.2, None).shape == (256, 256, 4)
    dark = (img[0, :, 0] == 0).astype(int)
    assert dark[0] == 1 and (np.diff(dark) == 1).sum() == 2  # three whole repeats across
    img2 = compose_bay(wall, (1.0, 1.0), 4.0, 4.0, solid((0, 255, 0)), (1.5, 3.0), 0.0, count=2)
    green = img2[-1, :, 1] == 255
    runs = np.diff(green.astype(int))
    assert (runs == 1).sum() == 2  # two separate shop windows


def test_resample_box_then_bilinear() -> None:
    img = solid((10, 20, 30), 64, 64)
    out = resample(img, (8, 4))
    assert out.shape == (8, 4, 4) and (out[..., :3] == (10, 20, 30)).all()


def test_texture_names_fit_and_differ() -> None:
    a = texture_name("f/a_very_long_facade_name/shopdoor@4.0")
    b = texture_name("f/a_very_long_facade_name/shopdoor@4.5")
    assert len(a) <= 31 and len(b) <= 31 and a != b
    assert band_key("x", "door", 4.24) == "f/x/door@4.0"
    assert band_key_height(2.8) == 3.0
    with pytest.raises(ValueError):
        band_key("x", "door")


def test_build_facade_looks_specs_and_textures() -> None:
    keys = {
        "f/sheet/upper",
        "f/sheet/plain",
        "f/sheet/door@3.0",
        "f/comp/upper",
        "f/comp/shop@4.0",
        "r/roof_a",
        "r/flat_a",
        "x/foundation",
    }
    assert needed_stock_looks(PRESET, keys) == {
        "sheet_a",
        "wall_a",
        "door",
        "win",
        "shop",
        "roof_a",
        "flat_a",
        "conc",
    }
    looks, tex = build_facade_looks(PRESET, TABLE, images(), keys)
    up = looks["f/sheet/upper"]
    assert not up.metric and up.width_m == 3 and up.norm == (150.0, 120.0, 90.0)
    plain = looks["f/sheet/plain"]
    assert plain.metric and plain.width_m == 2 and plain.norm == (100.0, 100.0, 100.0)
    # A composed bay is normalised by its wall, not by its window or door.
    assert looks["f/comp/upper"].norm == (100.0, 100.0, 100.0)
    assert looks["r/flat_a"].reading == (120.0, 120.0, 120.0)
    stock = sorted(t.look for t in tex if t.look is not None)
    assert stock == ["conc", "flat_a", "roof_a", "sheet_a", "wall_a"]  # each copied once
    composed = [t for t in tex if t.rgba is not None]
    assert len(composed) == 3
    assert all(len(t.name) <= 31 for t in tex)


def _house(
    bid: str, x: float, y: float, w: float, h: float, cls: str = "house", **kw: Any
) -> Building:
    ring = np.array([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], dtype=np.float64)
    if signed_area(ring) < 0:
        ring = ring[::-1].copy()
    return Building(
        id=bid,
        kind="building",
        outer=ring,
        holes=(),
        type_class=cls,
        building_tag=cls,
        area_m2=abs(signed_area(ring)),
        centroid=ring_centroid(ring),
        **kw,
    )


def _graph() -> RoadGraph:
    edge = RoadEdge(
        id="e",
        start="a",
        end="b",
        points=((-200.0, 0.0), (200.0, 0.0)),
        highway="residential",
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=8.0,
        width_source="default",
        oneway=False,
        speed_kmh=40.0,
    )
    return RoadGraph((RoadNode("a", -200, 0), RoadNode("b", 200, 0)), (edge,))


def _textured(*bs: Building) -> tuple[gb.BuildingMeshes, Any, dict[str, Any]]:
    decided = gb.decide_heights(list(bs)).buildings
    roofed = gb.decide_roofs(decided, rules=roof_rules(PRESET)).buildings
    fronts = bc.road_fronts(roofed, _graph())
    styles = choose_styles(roofed, PRESET, fronts, bc.attached_groups(roofed))
    keys = needed_keys(
        {b.id: b for b in roofed}, styles, {b.id: gb.ground_band_m(b) for b in roofed}
    )
    looks, _ = build_facade_looks(PRESET, TABLE, images(), keys)
    grid = np.full((481, 481), 100.0, dtype=np.float32)
    meshes = gb.build_building_meshes(
        roofed, grid, 12.5, (-3000.0, -3000.0), styles=styles, looks=looks
    )
    return meshes, looks, styles


def test_textured_house_bays_doors_and_extras() -> None:
    house = _house("h1", 0, 12, 12, 8)  # 96 m2 -> 2 storeys, gabled, 8 m back from the road
    meshes, _, styles = _textured(house)
    assert meshes.textured
    tile = next(iter(meshes.tiles.values()))
    assert tile.face_looks is not None
    assert tile.face_looks.shape[0] == tile.triangle_count
    assert set(int(i) for i in tile.face_looks) <= set(range(len(meshes.look_names)))
    names = set(meshes.look_names)
    assert {"f/sheet/upper", "f/sheet/plain", "r/roof_a", "x/foundation", "x/soffit"} <= names
    assert any(n.startswith("f/sheet/door@") for n in names)
    for part in ("walls", "doors", "roof", "eaves", "porch", "chimney", "foundation"):
        assert meshes.extras.get(part, 0) > 0, part
    # Bay UVs: every vertex of a bay band has a whole-number u at its corners and
    # v from 0 (top of the storey) down to -1 (the floor of the band): V points down.
    looks_idx = {n: i for i, n in enumerate(meshes.look_names)}
    door = next(n for n in names if n.startswith("f/sheet/door@"))
    tris = tile.triangles[tile.face_looks == looks_idx[door]]
    verts = np.unique(tris.ravel())
    assert tile.uvs is not None
    uv = tile.uvs[verts]
    z = tile.positions[verts, 2]
    assert np.allclose(uv[:, 0], np.round(uv[:, 0]))
    assert np.allclose(uv[z < z.mean(), 1], 0.0) and np.allclose(uv[z > z.mean(), 1], -1.0)
    # Colours are at game brightness: the paint over the texture's mean, times shade.
    assert tile.colors is not None and tile.colors[:, 3].min() == 255
    wall, _roof = meshes.colours["h1"]
    assert wall == styles["h1"].tint
    # The stand-in box takes the same colours.
    lod = next(iter(meshes.lod.values()))
    assert lod.colors is not None


def test_textured_is_deterministic_and_party_walls_are_plain() -> None:
    row = [_house(f"r{k}", 8 * k, 12, 8, 10, cls="commercial", attached=True) for k in range(3)]
    m1, _, styles = _textured(*row)
    m2, _, _ = _textured(*reversed(row))
    t1 = next(iter(m1.tiles.values()))
    t2 = next(iter(m2.tiles.values()))
    assert np.array_equal(t1.positions, t2.positions)
    assert np.array_equal(t1.face_looks, t2.face_looks)  # type: ignore[arg-type]
    assert m1.look_names == m2.look_names
    assert {s.front_kind for s in styles.values()} == {"shop"}
    assert m1.extras.get("parapet", 0) > 0
    # Walls inside the row are drawn plain (no windows), with the parapet strip.
    idx = {n: i for i, n in enumerate(m1.look_names)}
    plain = t1.triangles[t1.face_looks == idx["f/comp/plain"]]
    xs = t1.positions[np.unique(plain.ravel()), 0]
    assert np.isclose(xs, 8.0).any() and np.isclose(xs, 16.0).any()


def test_walkout_storey_on_a_slope() -> None:
    """Where the ground falls more than WALKOUT_M under a building, the wall below the
    floor is drawn with the facade (more storeys), not as a concrete plinth."""
    house = _house("h1", 0, 12, 12, 8)
    decided = gb.decide_heights([house]).buildings
    roofed = gb.decide_roofs(decided, rules=roof_rules(PRESET)).buildings
    fronts = bc.road_fronts(roofed, _graph())
    styles = choose_styles(roofed, PRESET, fronts, bc.attached_groups(roofed))
    keys = needed_keys(
        {b.id: b for b in roofed}, styles, {b.id: gb.ground_band_m(b) for b in roofed}
    )
    looks, _ = build_facade_looks(PRESET, TABLE, images(), keys)
    x = -3000.0 + np.arange(481) * 12.5
    gx, _ = np.meshgrid(x, x)
    slope = (100.0 + 0.4 * gx).astype(np.float32)  # 40 % rising to the east
    steep = gb.build_building_meshes(
        roofed, slope, 12.5, (-3000.0, -3000.0), styles=styles, looks=looks
    )
    flat = gb.build_building_meshes(
        roofed,
        np.full((481, 481), 100.0, dtype=np.float32),
        12.5,
        (-3000.0, -3000.0),
        styles=styles,
        looks=looks,
    )
    assert steep.extras.get("basement", 0) > 0
    assert flat.extras.get("basement", 0) == 0 and flat.extras.get("foundation", 0) > 0


def test_church_steeple_in_collision() -> None:
    church = _house("c1", 0, 20, 12, 26, cls="church")
    meshes, _, styles = _textured(church)
    assert styles["c1"].steeple
    assert meshes.extras.get("steeple", 0) >= 12
    col = next(iter(meshes.collision.values()))
    top = next(s for s in meshes.standing if s.id == "c1").top_z
    assert col.positions[:, 2].max() > top + 1.0  # the tower reaches above the ridge


def test_front_edge_picks_the_street_side() -> None:
    ring = np.array([(0, 0), (10, 0), (10, 8), (0, 8)], dtype=np.float64)
    assert front_edge(ring, (0.0, -1.0)) == 0
    assert front_edge(ring, (1.0, 0.0)) == 1
    assert front_edge(ring, None) is None


def test_radar_building_colours() -> None:
    ring = np.array([(-100, -100), (100, -100), (100, 100), (-100, 100)], dtype=np.float64)
    layers = MapLayers(
        extent=(-3000.0, 3000.0), building_rings=[(ring,)], building_colours=[(10, 200, 30)]
    )
    img = render_map(layers)
    mid = img.shape[0] // 2
    assert tuple(int(v) for v in img[mid, mid, :3]) == (10, 200, 30)
