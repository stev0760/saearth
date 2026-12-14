"""Facade textures composed from (synthetic) stock pieces, and textured building meshes.

No game data: every image here is made in the test."""

from __future__ import annotations

import dataclasses
import functools
from pathlib import Path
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
PRESET_TEXT = """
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
PRESET = parse_building_preset(PRESET_TEXT)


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


def test_walkout_is_one_storey_over_a_stone_foundation_on_steep_ground() -> None:
    """docs/spikes/100: over 18 m of falling ground a two-storey house showed eight
    storeys of windows. The walk-out basement is one storey of the facade; below it the
    wall is the foundation, and the stand-in model reads the same from afar."""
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
    cliff = (100.0 + 1.5 * gx).astype(np.float32)  # 150 % rising to the east
    meshes = gb.build_building_meshes(
        roofed, cliff, 12.5, (-3000.0, -3000.0), styles=styles, looks=looks
    )
    st = meshes.standing[0]
    assert st.floor_z - st.ground_min_z > 12.0
    b = roofed[0]
    assert b.eave_m is not None and b.levels is not None
    storey = b.eave_m / b.levels
    tile = next(iter(meshes.tiles.values()))
    idx = {n: i for i, n in enumerate(meshes.look_names)}
    upper = [i for n, i in idx.items() if n.startswith("f/sheet/upper")]
    assert tile.face_looks is not None
    in_upper = np.isin(np.asarray(tile.face_looks), upper)
    window_z = tile.positions[np.unique(tile.triangles[in_upper]), 2]
    assert window_z.min() >= st.floor_z - storey - 0.05  # one storey of walk-out, no more
    found = tile.positions[np.unique(tile.triangles[tile.face_looks == idx["x/foundation"]]), 2]
    assert found.min() <= st.base_z + 1e-3 and found.max() >= st.floor_z - storey - 0.05
    # The stand-in box is split at the same height: the foundation under the walk-out.
    lod = next(iter(meshes.lod.values()))
    assert lod.colors is not None
    split = np.isclose(lod.positions[:, 2], st.floor_z - storey, atol=0.05)
    assert split.any()
    below = lod.positions[:, 2] < st.floor_z - storey - 0.5
    above = lod.positions[:, 2] > st.floor_z - storey + 0.5
    assert {tuple(c) for c in lod.colors[below, :3]}.isdisjoint(
        {tuple(c) for c in lod.colors[above, :3]}
    )


def test_upland_buildings_take_the_upland_wall_sets() -> None:
    """docs/spikes/100: high on a slope a class takes its upland wall sets; high on a
    plateau or low on a slope it keeps its own."""
    from saearth.generate.building_style import upland_buildings

    text = PRESET_TEXT.replace(
        "class house facades=sheet ", "class house facades=sheet upland=comp:1 "
    )
    preset = parse_building_preset(text + "upland above=400 slope=10\n")
    hill = _house("hill", 1000, 0, 10, 8)
    plateau = _house("plateau", -1000, 0, 10, 8)
    low = _house("low", 0, 1000, 10, 8)

    def ground(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        return np.where(x < -500, 800.0, np.where(y > 500, 100.0 + 0.3 * x, 500.0 + 0.3 * x))

    assert preset.upland is not None
    up = upland_buildings([hill, plateau, low], preset.upland, ground)
    assert up == frozenset({"hill"})
    decided = gb.decide_heights([hill, plateau, low]).buildings
    roofed = gb.decide_roofs(decided, rules=roof_rules(preset)).buildings
    styles = choose_styles(roofed, preset, {}, None, up)
    assert styles["hill"].facade == "comp"
    assert styles["plateau"].facade == styles["low"].facade == "sheet"


ROW_CLASS = (
    "class house facades=sheet roofs=roof_a flat=flat_a front=door chimney=1 overhang=0.4 "
    "pitched=yes pitch=40 attached=yes"
)


def _row_meshes(ridge: str) -> tuple[gb.BuildingMeshes, list[Building], gb.RoofResult]:
    """A terrace of three narrow, deep houses facing the road, textured, with the
    house class saying ``ridge=<ridge>``."""
    text = PRESET_TEXT.replace(
        "class house facades=sheet roofs=roof_a flat=flat_a front=door porch=1 chimney=1 "
        "overhang=0.4",
        f"{ROW_CLASS} ridge={ridge}",
    )
    preset = parse_building_preset(text)
    row = [_house(f"r{k}", 5.0 * k, 12, 5, 10, attached=True) for k in range(3)]
    decided = gb.decide_heights(row).buildings
    result = gb.decide_roofs(decided, rules=roof_rules(preset))
    roofed = list(result.buildings)
    fronts = bc.road_fronts(roofed, _graph())
    styles = choose_styles(roofed, preset, fronts, bc.attached_groups(roofed))
    keys = needed_keys(
        {b.id: b for b in roofed}, styles, {b.id: gb.ground_band_m(b) for b in roofed}
    )
    looks, _ = build_facade_looks(preset, TABLE, images(), keys)
    grid = np.full((481, 481), 100.0, dtype=np.float32)
    meshes = gb.build_building_meshes(
        roofed, grid, 12.5, (-3000.0, -3000.0), styles=styles, looks=looks
    )
    return meshes, roofed, result


def _faces(meshes: gb.BuildingMeshes, look: str) -> np.ndarray:
    tile = next(iter(meshes.tiles.values()))
    idx = list(meshes.look_names).index(look)
    assert tile.face_looks is not None
    tris = tile.triangles[tile.face_looks == idx]
    pts = tile.positions[tris].reshape(len(tris), 9)
    return np.asarray(pts[np.lexsort(pts.T[::-1])])


def test_terrace_roof_meshes_run_along_the_row() -> None:
    """With ``ridge=along_row`` the drawn roofs of a terrace run one ridge along the
    row (docs/spikes/90): the ridge at the middle of the houses' depth for the row's
    whole length, the roofs flush with the end walls (no overhang into a neighbour),
    a chimney on a party wall; the walls with their windows and doors are the same
    as without the key."""
    keyed, _, result = _row_meshes("along_row")
    plain, _, plain_result = _row_meshes("long_side")
    assert result.rows["turned across the party walls"] == 3 and plain_result.rows == {}
    roof = _faces(keyed, "r/roof_a").reshape(-1, 3)
    top = roof[np.isclose(roof[:, 2], roof[:, 2].max())]
    assert np.allclose(top[:, 1], 17.0)  # the ridge: 12 + 10 / 2, one line
    assert top[:, 0].min() == pytest.approx(0.0) and top[:, 0].max() == pytest.approx(15.0)
    assert roof[:, 0].min() >= -1e-9 and roof[:, 0].max() <= 15.0 + 1e-9  # flush ends
    assert roof[:, 1].min() == pytest.approx(12.0 - 0.4)  # the eaves still overhang
    # Without the key each house's ridge runs back from the road (y), one per house.
    flat_top = _faces(plain, "r/roof_a").reshape(-1, 3)
    ridges = flat_top[np.isclose(flat_top[:, 2], flat_top[:, 2].max())]
    assert sorted(set(np.round(ridges[:, 0], 6))) == [2.5, 7.5, 12.5]
    # The chimney of each house stands just inside its + end, on the party wall.
    chim = _faces(keyed, "x/chimney").reshape(-1, 3)
    from saearth.generate._facademesh import CHIMNEY_M, CHIMNEY_PARTY_GAP_M

    right = 5.0 - CHIMNEY_PARTY_GAP_M
    for k in range(3):
        xs = chim[(chim[:, 0] > 5.0 * k - 0.01) & (chim[:, 0] < 5.0 * k + 5.01), 0]
        assert xs.max() == pytest.approx(5.0 * k + right)
        assert xs.min() == pytest.approx(5.0 * k + right - CHIMNEY_M)
    # Walls: every bay, door and storey band is the same; only the gable triangles
    # (plain wall) moved from the road side to the party walls.
    for look in keyed.look_names:
        if look.startswith("f/") and not look.endswith("/plain"):
            assert np.array_equal(_faces(keyed, look), _faces(plain, look)), look
    assert keyed.extras["walls"] == plain.extras["walls"]
    assert [d.__dict__ for d in keyed.doors] == [d.__dict__ for d in plain.doors]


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


def test_porch_deck_and_stoop_are_in_collision() -> None:
    """A person stands on a generated porch, not in it (the owner's report 66)."""
    house = _house("h1", 0, 12, 12, 8)
    meshes, _, styles = _textured(house)
    assert styles["h1"].porch and meshes.extras.get("porch", 0) > 0
    col = next(iter(meshes.collision.values()))
    # The footprint starts at y = 12; the porch deck stands 2.2 m in front of it.
    front = col.positions[col.positions[:, 1] < 12.0 - 1.0]
    assert front.shape[0] >= 8
    assert (np.abs(front[:, 1] - (12.0 - 2.2)) < 0.05).any()  # the deck's front edge
    # The porch roof collides too, 0.25 m out past the deck (docs/spikes/30).
    assert front[:, 1].min() == pytest.approx(12.0 - 2.2 - 0.25, abs=0.05)


def test_door_piece_marker_and_walk_share_one_door() -> None:
    """The facade's door bay is centred on the door the markers use (spike 23)."""
    from saearth.generate._doorpoint import door_point

    house = _house("h1", 0, 12, 12, 8)
    meshes, _, styles = _textured(house)
    (spot,) = meshes.doors
    found = door_point(house, styles["h1"].front)
    assert found is not None
    px, py, _, _ = found
    assert (spot.x, spot.y) == pytest.approx((px, py), abs=0.05)
    assert (spot.nx, spot.ny) == pytest.approx((0.0, -1.0))
    assert spot.step in ("porch", "stoop", "none") and spot.step_top >= spot.floor
    # The door piece's triangles are centred on that point along the wall.
    tile = next(iter(meshes.tiles.values()))
    names = {n: i for i, n in enumerate(meshes.look_names)}
    door = next(n for n in names if n.startswith("f/sheet/door@"))
    pos = tile.positions[tile.triangles[tile.face_looks == names[door]].ravel()]
    assert (pos[:, 0].min() + pos[:, 0].max()) / 2 == pytest.approx(px, abs=0.05)


def test_mapped_entrance_moves_the_door_to_its_wall() -> None:
    import dataclasses

    house = dataclasses.replace(_house("h1", 0, 12, 12, 8), entrance=(12.0, 15.0))
    meshes, _, _ = _textured(house)
    (spot,) = meshes.doors
    assert spot.x == pytest.approx(12.0, abs=0.05) and spot.y == pytest.approx(15.0, abs=1.6)
    assert (spot.nx, spot.ny) == pytest.approx((1.0, 0.0))


def test_pitched_roof_collides_as_its_slopes() -> None:
    """Every roof is walkable (docs/spikes/30): a pitched roof's collision follows its
    slopes up to the ridge, not a flat lid at the eaves."""
    house = _house("h1", 0, 12, 12, 8)
    meshes, _, _ = _textured(house)
    (st,) = meshes.standing
    col = next(iter(meshes.collision.values()))
    tri = col.positions[col.triangles]
    assert tri[:, :, 2].max() == pytest.approx(st.top_z, abs=1e-6)
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.linalg.norm(n, axis=1)[:, None]
    sloped = (np.abs(n[:, 2]) > 0.2) & (np.abs(n[:, 2]) < 0.98)
    assert sloped.sum() >= 4  # two roof planes, two triangles each
    # No flat lid at the eaves any more.
    flat_at_eaves = (np.abs(n[:, 2]) > 0.999) & (np.abs(tri[:, :, 2] - st.eave_z) < 1e-6).all(
        axis=1
    )
    assert not flat_at_eaves.any()


def test_pitched_roof_collision_shapes() -> None:
    rect = np.array([[-5.0, -3.0], [5.0, -3.0], [5.0, 3.0], [-5.0, 3.0]])
    axis = np.array([1.0, 0.0])
    for form in ("gabled", "hipped"):
        pos, tri = gb.pitched_roof_collision(rect, axis, 5.0, 3.0, form, 3.0, 5.0, 0.4)
        assert tri.shape[0] == 6
        assert pos[:, 2].max() == pytest.approx(5.0)
        assert pos[:, 2].min() < 3.0  # the eaves overhang drops below the eaves line


def test_door_far_above_the_street_moves_down_its_wall() -> None:
    """A door more than ``door_move_rise_m`` over the ground outside moves down its
    wall to that ground and needs no stair (docs/spikes/30)."""
    house = _house("h1", 0, 12, 12, 8)
    decided = gb.decide_heights([house]).buildings
    roofed = gb.decide_roofs(decided, rules=roof_rules(PRESET)).buildings
    fronts = bc.road_fronts(roofed, _graph())
    styles = choose_styles(roofed, PRESET, fronts, bc.attached_groups(roofed))
    keys = needed_keys(
        {b.id: b for b in roofed}, styles, {b.id: gb.ground_band_m(b) for b in roofed}
    )
    looks, _ = build_facade_looks(PRESET, TABLE, images(), keys)
    axis = np.arange(481) * 12.5 - 3000.0
    _, gy = np.meshgrid(axis, axis)
    grid = (100.0 + 0.6 * gy).astype(np.float32)  # rises 0.6 m per metre northwards
    plain = gb.build_building_meshes(
        roofed, grid, 12.5, (-3000.0, -3000.0), styles=styles, looks=looks
    )
    moved = gb.build_building_meshes(
        roofed, grid, 12.5, (-3000.0, -3000.0), styles=styles, looks=looks, door_move_rise_m=3.0
    )
    (d0,) = plain.doors
    (d1,) = moved.doors
    assert not plain.moved_doors and moved.moved_doors[0][0] == "h1"
    assert d0.floor - d1.floor > 3.0
    assert d1.step_top == pytest.approx(d1.floor) and d1.step == "none"
    assert d1.floor == pytest.approx(100.0 + 0.6 * (d1.y - 1.0), abs=0.2)


def _same(a: Any, b: Any) -> bool:
    """Equal to the bit: arrays by dtype, shape and bytes; containers item by item."""
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        return (
            isinstance(a, np.ndarray)
            and isinstance(b, np.ndarray)
            and a.dtype == b.dtype
            and a.shape == b.shape
            and a.tobytes() == b.tobytes()
        )
    if isinstance(a, dict):
        return isinstance(b, dict) and list(a) == list(b) and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)):
        return (
            type(a) is type(b)
            and len(a) == len(b)
            and all(_same(x, y) for x, y in zip(a, b, strict=True))
        )
    if dataclasses.is_dataclass(a) and not isinstance(a, type):
        return type(a) is type(b) and all(
            _same(getattr(a, f.name), getattr(b, f.name)) for f in dataclasses.fields(a)
        )
    return bool(a == b) and type(a) is type(b)


def test_reused_buildings_give_the_same_meshes_as_a_fresh_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The second pass for high doors (``move_doors``) with ``reuse`` redoes only the
    buildings whose doors it moves; the output is the same to the bit as a fresh call."""
    houses = [
        _house("h1", 0, 12, 12, 8),
        _house("h2", 20, 12, 10, 9),
        _house("h3", 40, 14, 9, 8, cls="detached"),
    ]
    row = [
        _house(f"r{k}", 60 + 8 * k, 12, 8, 10, cls="commercial", attached=True) for k in range(3)
    ]
    decided = gb.decide_heights([*houses, *row]).buildings
    roofed = gb.decide_roofs(decided, rules=roof_rules(PRESET)).buildings
    fronts = bc.road_fronts(roofed, _graph())
    styles = choose_styles(roofed, PRESET, fronts, bc.attached_groups(roofed))
    keys = needed_keys(
        {b.id: b for b in roofed}, styles, {b.id: gb.ground_band_m(b) for b in roofed}
    )
    looks, _ = build_facade_looks(PRESET, TABLE, images(), keys)
    axis = np.arange(481) * 12.5 - 3000.0
    _, gy = np.meshgrid(axis, axis)
    grid = (100.0 + 0.6 * gy).astype(np.float32)
    kw: dict[str, Any] = dict(styles=styles, looks=looks, door_move_rise_m=6.0)
    reuse = gb.BuildingMeshReuse()
    first = gb.build_building_meshes(roofed, grid, 12.5, (-3000.0, -3000.0), reuse=reuse, **kw)
    assert _same(first, gb.build_building_meshes(roofed, grid, 12.5, (-3000.0, -3000.0), **kw))
    made: list[str] = []
    piece = gb._building_piece

    def counted(b: Building, ctx: Any, moves: bool) -> Any:
        made.append(b.id)
        return piece(b, ctx, moves)

    monkeypatch.setattr(gb, "_building_piece", counted)
    moves = frozenset({"h2", "r1"})
    again = gb.build_building_meshes(
        roofed, grid, 12.5, (-3000.0, -3000.0), move_doors=moves, reuse=reuse, **kw
    )
    assert sorted(made) == ["h2", "r1"]  # only those were done again
    fresh = gb.build_building_meshes(roofed, grid, 12.5, (-3000.0, -3000.0), move_doors=moves, **kw)
    assert {bid for bid, _ in fresh.moved_doors} >= {"h2"}
    assert _same(again, fresh)
    # Other heights: nothing is reused, and the output is still the fresh one.
    other = grid + np.float32(1.0)
    changed = gb.build_building_meshes(
        roofed, other, 12.5, (-3000.0, -3000.0), move_doors=moves, reuse=reuse, **kw
    )
    assert _same(
        changed,
        gb.build_building_meshes(roofed, other, 12.5, (-3000.0, -3000.0), move_doors=moves, **kw),
    )


def test_pieces_made_in_worker_processes_give_the_same_meshes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The build's pool (``saearth.build.buildingwork``) gives the meshes of one process
    to the bit: textured houses and an attached row (party walls), a stock model's
    skirt, a pier floor, the stand-in grid, and the second pass for high doors through
    ``reuse`` (done in this process: few buildings)."""
    from saearth.build import buildingwork, workpool

    pooled_runs: list[int] = []
    real_map = workpool.map_ordered

    def counted(fn: Any, ctx: Any, items: Any, **kw: Any) -> Any:
        pooled_runs.append(sum(len(run) for run in items))
        return real_map(fn, ctx, items, **kw)

    monkeypatch.setattr(workpool, "map_ordered", counted)
    monkeypatch.setattr(buildingwork, "LEAST_IN_RUN", 1)  # several runs for two workers

    houses = [
        _house("h1", 0, 12, 12, 8),
        _house("h2", 20, 12, 10, 9),
        _house("h3", 40, 14, 9, 8, cls="detached"),
        _house("h4", 0, 40, 14, 10),
    ]
    row = [
        _house(f"r{k}", 60 + 8 * k, 12, 8, 10, cls="commercial", attached=True) for k in range(4)
    ]
    decided = gb.decide_heights([*houses, *row]).buildings
    roofed = gb.decide_roofs(decided, rules=roof_rules(PRESET)).buildings
    fronts = bc.road_fronts(roofed, _graph())
    styles = choose_styles(roofed, PRESET, fronts, bc.attached_groups(roofed))
    keys = needed_keys(
        {b.id: b for b in roofed}, styles, {b.id: gb.ground_band_m(b) for b in roofed}
    )
    looks, _ = build_facade_looks(PRESET, TABLE, images(), keys)
    axis = np.arange(481) * 12.5 - 3000.0
    _, gy = np.meshgrid(axis, axis)
    grid = (100.0 + 0.6 * gy).astype(np.float32)
    h4 = next(b for b in roofed if b.id == "h4")
    kw: dict[str, Any] = dict(
        styles=styles,
        looks=looks,
        door_move_rise_m=6.0,
        lod_stride=4,
        replaced=frozenset({"h4"}),
        skirts={"h4": (np.asarray(h4.outer, dtype=np.float64), 140.0)},
        min_floors={"h3": 130.0},
    )
    pool = buildingwork.runner(tmp_path, workers=2)
    fast = functools.partial(buildingwork.make_pieces, scratch=tmp_path, workers=2, least_in_pool=0)
    args = (roofed, grid, 12.5, (-3000.0, -3000.0))
    reuse = gb.BuildingMeshReuse()
    pooled = gb.build_building_meshes(*args, reuse=reuse, piece_runner=fast, **kw)
    assert _same(pooled, gb.build_building_meshes(*args, **kw))
    assert pooled.extras and pooled.tiles and pooled.lod and pooled.collision
    assert pooled_runs and sum(pooled_runs) == len(roofed)  # made in the workers
    assert pooled.moved_doors and any(s.id == "h4" for s in pooled.standing)
    moves = frozenset({"h2", "r1"})
    again = gb.build_building_meshes(*args, move_doors=moves, reuse=reuse, piece_runner=pool, **kw)
    assert _same(again, gb.build_building_meshes(*args, move_doors=moves, **kw))
    assert len(pooled_runs) == 1  # two buildings again: in this process
    assert not list(tmp_path.iterdir())  # the context file is gone


def test_a_long_shopfront_is_a_row_of_shop_units() -> None:
    # The 198 m wall of the shopping centre (docs/spikes/38): a shop door piece every
    # SHOP_UNIT_M, counted from the real door; short fronts keep their one door.
    from saearth.generate._facademesh import SHOP_UNIT_M, _edge_slots

    slots = _edge_slots(40, "shop", True, True, 10, 3.0)
    doors = [j for j, k in enumerate(slots) if k == "shopdoor"]
    step = round(SHOP_UNIT_M / 3.0)
    assert 10 in doors and all((j - 10) % step == 0 for j in doors)
    assert len(doors) == len(range(10 % step, 40, step))
    assert _edge_slots(5, "shop", True, True, 2, 3.0).count("shopdoor") == 1
    # A front whose door is on another wall still gets its units.
    assert _edge_slots(40, "shop", True, False, 0, 3.0).count("shopdoor") >= 9
    # Houses are untouched.
    assert _edge_slots(40, "door", True, True, 10, 3.0).count("door") == 1


# --- lit shop-window panes (docs/spikes/47-play-test-fixes.md, reports 100-103) -------

GLASS_TABLE = parse_look_table(
    """
wall_a texture=wa txd=t metres=2
win texture=wi txd=t metres=1 height=1.5
door texture=do txd=t metres=1 height=2
shop texture=sh txd=t metres=1.2 height=3 glass=0.25,0.25,0.75,0.75
roof_a texture=ra txd=t metres=2
flat_a texture=fa txd=t metres=6 tint=120,120,120
conc texture=co txd=t metres=3
"""
)
GLASS_PRESET = parse_building_preset(
    """
region t
defaults foundation=conc soffit=wall_a chimney=wall_a porch=wall_a dock=conc canopy=conc
defaults spire=roof_a
facade comp window=win wall=wall_a door=door shop=shop bay=3 sill=0.9
class commercial facades=comp flat=flat_a front=shop parapet=0.9
class default facades=comp flat=flat_a
"""
)


def _glass_images() -> dict[str, np.ndarray]:
    out = images()
    shop = solid((200, 200, 180), 64, 32)
    shop[16:48, 8:24, :3] = (30, 30, 30)  # the glass: the middle half each way
    out["shop"] = shop
    return out


def test_look_table_reads_the_glass_pane() -> None:
    from saearth.catalog.looks import LookTableError

    assert GLASS_TABLE["shop"].glass == (0.25, 0.25, 0.75, 0.75)
    assert GLASS_TABLE["win"].glass is None
    for bad in ("0.5,0.2,0.4,0.8", "0.1,0.2,0.3", "0,0,1,1.2", "a,b,c,d"):
        with pytest.raises(LookTableError):
            parse_look_table(f"shop texture=sh txd=t metres=1 glass={bad}")


def test_shop_bay_panes_sit_on_the_composed_glass() -> None:
    keys = {"f/comp/shop@3.0", "p/pane"}
    looks, tex = build_facade_looks(GLASS_PRESET, GLASS_TABLE, _glass_images(), keys)
    spec = looks["f/comp/shop@3.0"]
    assert len(spec.panes) == 2  # two 1.2 m pieces fit a 3 m bay
    img = next(t.rgba for t in tex if t.name == spec.texture)
    assert img is not None
    h, w = img.shape[:2]
    for u0, v0, u1, v1 in spec.panes:
        assert 0 <= u0 < u1 <= 1 and 0 <= v0 < v1 <= 1
        cut = img[round(v0 * h) + 2 : round(v1 * h) - 2, round(u0 * w) + 2 : round(u1 * w) - 2]
        assert cut.size and (cut[..., :3] < 80).all()  # all glass (resampled), no frame
        above = img[round(v0 * h) - 6, round((u0 + u1) / 2 * w), :3]
        assert (above > 150).all()  # the frame just above the pane
    assert spec.glass == pytest.approx((35.0, 35.0, 35.0), abs=10)
    pane = looks["p/pane"]
    flat = next(t.rgba for t in tex if t.name == pane.texture)
    assert flat is not None and (flat[..., :3] == 128).all()
    assert (
        "p/pane" not in needed_stock_looks(GLASS_PRESET, keys)
        and needed_stock_looks(GLASS_PRESET, {"p/pane"}) == set()
    )
    # A shop piece without a known pane: no panes.
    looks2, _ = build_facade_looks(PRESET, TABLE, images(), {"f/comp/shop@3.0"})
    assert looks2["f/comp/shop@3.0"].panes == ()


def test_lit_panes_are_a_seeded_share_in_front_of_the_glass() -> None:
    from saearth.generate._facademesh import PANE_OUT_M
    from saearth.generate.nightlook import PANE_LIT_SHARE

    def build() -> tuple[gb.BuildingMeshes, Any]:
        # A long shop block on the street: 15 bays of 3 m.
        b = _house("shops", -22.5, 6, 45, 12, cls="commercial")
        decided = gb.decide_heights([b]).buildings
        roofed = gb.decide_roofs(decided, rules=roof_rules(GLASS_PRESET)).buildings
        fronts = bc.road_fronts(roofed, _graph())
        styles = choose_styles(roofed, GLASS_PRESET, fronts, bc.attached_groups(roofed))
        keys = needed_keys(
            {x.id: x for x in roofed}, styles, {x.id: gb.ground_band_m(x) for x in roofed}
        )
        assert "p/pane" in keys
        looks, _ = build_facade_looks(GLASS_PRESET, GLASS_TABLE, _glass_images(), keys)
        grid = np.full((481, 481), 100.0, dtype=np.float32)
        m = gb.build_building_meshes(
            roofed, grid, 12.5, (-3000.0, -3000.0), styles=styles, looks=looks
        )
        return m, looks

    meshes, _looks = build()
    tile = next(iter(meshes.tiles.values()))
    idx = {n: i for i, n in enumerate(meshes.look_names)}
    pane_tris = tile.triangles[tile.face_looks == idx["p/pane"]]
    shop_key = next(n for n in meshes.look_names if n.startswith("f/comp/shop@"))
    shop_tris = tile.triangles[tile.face_looks == idx[shop_key]]
    n_panes = len(pane_tris) // 2
    n_slots = 2 * 15  # two panes a bay; a few bays are the shop door
    assert 0.2 * n_slots <= n_panes <= 0.8 * n_slots
    assert abs(n_panes / n_slots - PANE_LIT_SHARE) < 0.3
    assert meshes.extras.get("panes", 0) == 2 * n_panes
    # In front of the shop wall (the street side faces -y, y = 6), within the band.
    pv = tile.positions[np.unique(pane_tris)]
    sv = tile.positions[np.unique(shop_tris)]
    front = sv[:, 1].min()
    assert np.allclose(pv[:, 1], front - PANE_OUT_M, atol=1e-6)
    assert pv[:, 2].min() > sv[:, 2].min() and pv[:, 2].max() < sv[:, 2].max()
    # By day a pane shows the glass's dark colour: darker than the wall around it.
    assert tile.colors is not None
    assert tile.colors[np.unique(pane_tris), :3].max() < tile.colors[np.unique(shop_tris), :3].min()
    # The same panes every build (rule 8).
    again, _ = build()
    t2 = next(iter(again.tiles.values()))
    assert np.array_equal(t2.positions, tile.positions)


def test_look_table_reads_several_glass_panes() -> None:
    # Spike 47 follow-up: a wall sheet with two windows lists both panes.
    from saearth.catalog.looks import LookTableError

    t = parse_look_table("sheet texture=s txd=t metres=4 glass=0.1,0.2,0.3,0.6/0.6,0.2,0.8,0.6")
    assert t["sheet"].glasses == ((0.1, 0.2, 0.3, 0.6), (0.6, 0.2, 0.8, 0.6))
    assert t["sheet"].glass == (0.1, 0.2, 0.3, 0.6)
    assert GLASS_TABLE["win"].glasses == ()
    with pytest.raises(LookTableError):
        parse_look_table("sheet texture=s txd=t metres=4 glass=0.1,0.2,0.3,0.6/0.9,0.2,0.8")


WINDOW_TABLE = parse_look_table(
    """
wall_a texture=wa txd=t metres=2
win texture=wi txd=t metres=1 height=1.5 glass=0.25,0.25,0.75,0.75
door texture=do txd=t metres=1 height=2
shop texture=sh txd=t metres=1.2 height=3 glass=0.25,0.25,0.75,0.75
roof_a texture=ra txd=t metres=2
flat_a texture=fa txd=t metres=6 tint=120,120,120
conc texture=co txd=t metres=3
"""
)


def _window_images() -> dict[str, np.ndarray]:
    out = _glass_images()
    win = solid((220, 220, 220), 48, 32)
    win[12:36, 8:24, :3] = (25, 25, 30)  # the glass: the middle half each way
    out["win"] = win
    return out


def test_lit_windows_are_a_few_panes_on_the_street_walls() -> None:
    """Spike 47 follow-up: houses and upper storeys light a few window panes at night,
    seeded per building (some dark, some with one to three), on the walls facing the
    street, never a wall or a door; by day the pane quad is as dark as the glass."""
    from saearth.generate._facademesh import PANE_OUT_M
    from saearth.generate.facades import WINDOW_KEY
    from saearth.generate.nightlook import window_count

    def build() -> tuple[gb.BuildingMeshes, tuple[Building, ...]]:
        # 40 two-storey houses in a row on the north side of the street (y = 0).
        bs = [_house(f"h{i}", -200.0 + i * 10.0, 8.0, 8.0, 9.0, levels=2.0) for i in range(40)]
        decided = gb.decide_heights(bs).buildings
        roofed = gb.decide_roofs(decided, rules=roof_rules(GLASS_PRESET)).buildings
        fronts = bc.road_fronts(roofed, _graph())
        styles = choose_styles(roofed, GLASS_PRESET, fronts, bc.attached_groups(roofed))
        keys = needed_keys(
            {x.id: x for x in roofed}, styles, {x.id: gb.ground_band_m(x) for x in roofed}
        )
        assert WINDOW_KEY in keys
        looks, _ = build_facade_looks(GLASS_PRESET, WINDOW_TABLE, _window_images(), keys)
        assert looks["f/comp/upper"].panes  # the window piece's glass on a storey
        grid = np.full((481, 481), 100.0, dtype=np.float32)
        m = gb.build_building_meshes(
            roofed, grid, 12.5, (-3000.0, -3000.0), styles=styles, looks=looks
        )
        return m, roofed

    meshes, roofed = build()
    idx = {n: i for i, n in enumerate(meshes.look_names)}
    pos = []
    for tile in meshes.tiles.values():
        tris = tile.triangles[tile.face_looks == idx[WINDOW_KEY]]
        pos.append(tile.positions[tris].reshape(-1, 3))
        if len(tris):
            assert tile.colors is not None
            assert tile.colors[np.unique(tris), :3].max() < 60  # dark glass by day
    pts = np.concatenate(pos)
    # Every lit pane is on a street wall (the south walls at y = 8), just in front of it.
    assert np.allclose(pts[:, 1], 8.0 - PANE_OUT_M, atol=1e-6)
    lit_by_house = {b.id: 0 for b in roofed}
    for q in pts.reshape(-1, 6, 3):
        x = float(q[:, 0].mean())
        lit_by_house[f"h{int((x + 200.0) // 10.0)}"] += 1
    counts = list(lit_by_house.values())
    dark = sum(1 for c in counts if c == 0)
    assert 8 <= dark <= 32  # some houses are dark, most have a window or more
    assert max(counts) <= 6
    expected = sum(window_count(b.id, "house") for b in roofed)
    assert 0.4 * expected <= sum(counts) <= 1.6 * expected
    # The same windows every build (rule 8).
    again, _ = build()
    assert sum(len(t.triangles) for t in again.tiles.values()) == sum(
        len(t.triangles) for t in meshes.tiles.values()
    )


def test_pane_looks_go_on_the_building_atlas() -> None:
    # Spike 47 follow-up: the flat pane looks join the atlas pages, so lit windows add no
    # material of their own to a tile.
    from saearth.build.glue.atlasglue import candidates
    from saearth.generate.facades import WINDOW_KEY

    keys = {"f/comp/shop@3.0", "f/comp/upper", "p/pane", WINDOW_KEY}
    looks, _ = build_facade_looks(GLASS_PRESET, WINDOW_TABLE, _window_images(), keys)
    names = candidates(looks, [])
    assert looks["p/pane"].texture in names and looks[WINDOW_KEY].texture in names
    assert looks["f/comp/shop@3.0"].texture in names


def test_a_stock_stand_in_gets_a_textured_foundation_skirt() -> None:
    """A replaced footprint draws nothing of its own but a foundation strip where the
    stock model's floor stands over the ground (docs/spikes/54)."""
    from saearth.generate import standin_pad

    house = _house("h1", 0, 12, 12, 8)
    decided = gb.decide_heights([house]).buildings
    roofed = gb.decide_roofs(decided, rules=roof_rules(PRESET)).buildings
    fronts = bc.road_fronts(roofed, _graph())
    styles = choose_styles(roofed, PRESET, fronts, bc.attached_groups(roofed))
    keys = needed_keys(
        {b.id: b for b in roofed}, styles, {b.id: gb.ground_band_m(b) for b in roofed}
    )
    looks, _ = build_facade_looks(PRESET, TABLE, images(), keys)
    grid = np.full((481, 481), 100.0, dtype=np.float32)
    ring = np.array([[0.0, 12.0], [12.0, 12.0], [12.0, 20.0], [0.0, 20.0]])
    meshes = gb.build_building_meshes(
        roofed,
        grid,
        12.5,
        (-3000.0, -3000.0),
        styles=styles,
        looks=looks,
        replaced=frozenset({"h1"}),
        skirts={"h1": (ring, 101.0)},
    )
    tile = next(iter(meshes.tiles.values()))
    assert tile.face_looks is not None
    assert set(meshes.look_names[int(i)] for i in tile.face_looks) == {"x/foundation"}
    assert meshes.extras.get("skirt", 0) == tile.triangle_count
    assert tile.positions[:, 2].min() == pytest.approx(100.0 - standin_pad.SKIRT_DEPTH_M)
