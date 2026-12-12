"""Shopping centres: big stores and strip plazas behind their car parks (docs/spikes/99).

Synthetic footprints, car parks and shop points only (no map data, no game data)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from saearth.catalog.looks import parse_look_table
from saearth.edits import Edit
from saearth.generate import building_class as bc
from saearth.generate import buildings as gb
from saearth.generate import retail_parks as rp
from saearth.generate._facademesh import (
    ENTRY_PAIR_M,
    anchor_edge,
    depth_behind,
    dock_bays,
    entry_offsets,
    facing_edges,
    needed_keys,
)
from saearth.generate.building_edits import edited_building_values
from saearth.generate.building_preset import PresetError, parse_building_preset
from saearth.generate.building_style import choose_styles, roof_rules
from saearth.generate.business import front_styles
from saearth.generate.facades import build_facade_looks
from saearth.model.buildings import Building, ring_centroid, signed_area

PRESET_TEXT = """
region t
defaults foundation=conc soffit=wall_a chimney=wall_a porch=wall_a dock=conc canopy=conc
defaults spire=roof_a portal=panel
facade comp window=win wall=wall_a door=door shop=shop bay=3 sill=0.9
facade box upper=block wall=block door=slide shop=shop shopdoor=door dock=dockdoor bay=10
facade strip upper=wall_a wall=wall_a door=door shop=shop shopdoor=door bay=4
class house facades=comp flat=flat_a front=door
class commercial facades=comp flat=flat_a front=shop parapet=0.9
class retail facades=comp flat=flat_a front=shop parapet=0.9
class bigbox facades=box flat=flat_a front=entrance parapet=1.4 portal=3 canopy=3.5 docks=4
class plaza facades=strip flat=flat_a front=shop parapet=1.2 portal=1.8 canopy=2.8
class church facades=comp flat=flat_a
class default facades=comp flat=flat_a
landuse commercial 30:shed inf:commercial
group commercial commercial,retail,bigbox,plaza
retailpark min_area=1500 box_area=2500 box_depth=40 lot_gap=25 street=8 tenants=3 anchor=80
"""
PRESET = parse_building_preset(PRESET_TEXT)
RULE = PRESET.retailpark
TABLE = parse_look_table(
    """
wall_a texture=wa txd=t metres=2
block texture=bl txd=t metres=1.2
win texture=wi txd=t metres=1 height=1.5
door texture=do txd=t metres=4 height=3.6
slide texture=sl txd=t metres=6 height=3
shop texture=sh txd=t metres=3.6 height=3.4
dockdoor texture=dd txd=t metres=3 height=3
panel texture=pa txd=t metres=2.4
roof_a texture=ra txd=t metres=2
flat_a texture=fa txd=t metres=6 tint=120,120,120
conc texture=co txd=t metres=3
"""
)


def box(
    bid: str, x0: float, y0: float, x1: float, y1: float, cls: str = "unknown", **kw: Any
) -> Building:
    return poly(bid, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], cls, **kw)


def poly(bid: str, pts: list[tuple[float, float]], cls: str = "unknown", **kw: Any) -> Building:
    ring = np.array(pts, dtype=np.float64)
    if signed_area(ring) < 0:
        ring = ring[::-1].copy()
    return Building(
        id=bid,
        kind="building",
        outer=ring,
        holes=(),
        type_class=cls,
        building_tag="yes" if cls == "unknown" else cls,
        area_m2=abs(signed_area(ring)),
        centroid=ring_centroid(ring),
        **kw,
    )


def lot(x0: float, y0: float, x1: float, y1: float) -> tuple[np.ndarray, ...]:
    return (np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=np.float64),)


def street(bid: str, direction: tuple[float, float], setback: float) -> dict[str, bc.Front]:
    return {bid: bc.Front(direction, setback, "residential", "e1", 1)}


# A store 120 m wide and 100 m deep (y 0..100); its car park lies south of it, the street
# north of it.
STORE = (0.0, 0.0, 120.0, 100.0)
SOUTH_LOT = lot(-10.0, -90.0, 130.0, -5.0)


def test_preset_retailpark_line_and_class_options() -> None:
    assert RULE is not None
    assert (RULE.min_area_m2, RULE.box_area_m2, RULE.street_m, RULE.tenants) == (
        1500.0,
        2500.0,
        8.0,
        3,
    )
    big = PRESET.style("bigbox")
    assert (big.front, big.portal_m, big.canopy_m, big.docks) == ("entrance", 3.0, 3.5, 4)
    assert PRESET.facades["box"].piece("entrance") == "slide"
    # A preset that names a class it has no line for is refused.
    with pytest.raises(PresetError, match="retailpark class"):
        parse_building_preset(PRESET_TEXT.replace("strip=plaza", "") + "\n" + "retailpark strip=x")
    # Presets without the line type no shopping centres, and a shopping-centre class set
    # by hand there looks like the preset's retail.
    plain = parse_building_preset(PRESET_TEXT.split("retailpark")[0].replace("class bigbox", "#"))
    assert plain.retailpark is None
    assert plain.style("bigbox").cls == "retail"


def test_mapped_store_behind_its_car_park_faces_the_car_park() -> None:
    b = box("s1", *STORE, cls="retail")
    res = rp.find_retail_parks(
        [b], RULE, street("s1", (0.0, 1.0), 20.0), parking=[SOUTH_LOT], shops=[]
    )
    (out,) = res.buildings
    assert out.inferred_class == "bigbox" and out.class_reason == "retailpark:mapped"
    assert gb.rule_class(out) == "bigbox"  # refines the mapped retail
    f = res.fronts["s1"]
    assert np.allclose(f.direction, (0.0, -1.0)) and f.edge_id == "e1"
    assert res.lot_fronts == 1 and res.by_reason == {"bigbox:mapped": 1}
    # Without the rule nothing changes.
    same = rp.find_retail_parks([b], None, street("s1", (0.0, 1.0), 20.0))
    assert same.buildings[0].inferred_class is None and same.fronts["s1"].direction == (0.0, 1.0)


def test_a_shop_point_turns_a_shed_typed_by_size_into_a_store() -> None:
    b = box("s2", *STORE, inferred_class="industrial", class_reason="size")
    inside = [rp.ShopPoint("osm:node/1", 60.0, 50.0, "market")]
    res = rp.find_retail_parks([b], RULE, {}, parking=[SOUTH_LOT], shops=inside)
    assert res.buildings[0].inferred_class == "bigbox"
    assert res.buildings[0].class_reason == "retailpark:shop"
    # The same shed with no shop in it stays a shed.
    alone = rp.find_retail_parks([b], RULE, {}, parking=[SOUTH_LOT], shops=[])
    assert alone.buildings[0].inferred_class == "industrial"
    # A shop point outside the outline is no evidence.
    out = [rp.ShopPoint("osm:node/2", 60.0, -30.0, "market")]
    assert rp.find_retail_parks([b], RULE, {}, shops=out).buildings[0].inferred_class == (
        "industrial"
    )


def test_commercial_land_use_needs_a_car_park_beside_it() -> None:
    b = box("s3", *STORE, inferred_class="commercial", class_reason="landuse:commercial")
    with_lot = rp.find_retail_parks([b], RULE, {}, parking=[SOUTH_LOT])
    assert with_lot.buildings[0].class_reason == "retailpark:landuse"
    far_lot = lot(-10.0, -190.0, 130.0, -120.0)
    assert rp.find_retail_parks([b], RULE, {}, parking=[far_lot]).buildings[0].class_reason == (
        "landuse:commercial"
    )


def test_other_uses_small_shops_and_main_street_rows_are_left_alone() -> None:
    church = box("c1", *STORE, cls="church")
    small = box("k1", 0.0, 0.0, 30.0, 30.0, cls="retail")
    tall = box("t1", *STORE, cls="retail", tag_levels=4.0)
    shop = [rp.ShopPoint("p", 60.0, 50.0, "x")]
    res = rp.find_retail_parks([church, small, tall], RULE, {}, parking=[SOUTH_LOT], shops=shop)
    assert [b.inferred_class for b in res.buildings] == [None, None, None]
    # A row of attached shops at the pavement is a main street, even with a car park
    # behind it; set back behind its car park the same row is a plaza.
    row = [
        box(f"m{k}", 20.0 * k, 0.0, 20.0 * k + 20.0, 30.0, cls="retail", attached=True)
        for k in range(4)
    ]
    fronts = {b.id: bc.Front((0.0, 1.0), 4.0, "primary", "e1", 1) for b in row[:1]}
    behind = lot(-10.0, -60.0, 90.0, -3.0)
    main = rp.find_retail_parks(row, RULE, fronts, parking=[behind])
    assert all(b.inferred_class is None for b in main.buildings)
    set_back = {b.id: bc.Front((0.0, -1.0), 40.0, "primary", "e1", 1) for b in row[:1]}
    plaza = rp.find_retail_parks(row, RULE, set_back, parking=[behind])
    assert [b.inferred_class for b in plaza.buildings] == ["plaza"] * 4


def test_box_or_plaza_by_depth_and_tenants() -> None:
    strip = box("p1", 0.0, 0.0, 150.0, 30.0, cls="retail")  # 4,500 m2 but 30 m deep
    res = rp.find_retail_parks([strip], RULE, {}, parking=[lot(-10, -60, 160, -5)])
    assert res.buildings[0].inferred_class == "plaza"
    # A store holding three different shops is a plaza; a store and its own pharmacy
    # (one brand) is one store.
    b = box("p2", 0.0, 0.0, 60.0, 60.0, cls="retail")
    three = [rp.ShopPoint(f"s{k}", 10.0 + 15 * k, 30.0, f"brand{k}") for k in range(3)]
    one = [rp.ShopPoint(f"s{k}", 10.0 + 15 * k, 30.0, "brand") for k in range(3)]
    assert rp.find_retail_parks([b], RULE, {}, shops=three).buildings[0].inferred_class == ("plaza")
    assert rp.find_retail_parks([b], RULE, {}, shops=one).buildings[0].inferred_class == ("bigbox")
    # A store deeper than ``anchor`` stays a store however many shops its outline holds
    # (a big store with its wing of shop units mapped as one outline).
    deep = box("p3", *STORE, cls="retail")
    many = [rp.ShopPoint(f"s{k}", 10.0 + 10 * k, 50.0, f"brand{k}") for k in range(6)]
    assert rp.find_retail_parks([deep], RULE, {}, shops=many).buildings[0].inferred_class == (
        "bigbox"
    )


def test_hand_edits_win() -> None:
    b = box("e1", *STORE, cls="retail")
    kept = rp.find_retail_parks([b], RULE, {}, parking=[SOUTH_LOT], edited={"e1"})
    assert kept.buildings[0].inferred_class is None
    forced = box("e2", 0.0, 0.0, 30.0, 30.0, cls="plaza")
    res = rp.find_retail_parks([forced], RULE, {}, edited={"e2"})
    assert gb.rule_class(res.buildings[0]) == "plaza"
    assert res.buildings[0].class_reason == "retailpark:edit"
    edits = [
        Edit(1, "set", "buildings", "gers:a", {"building": "bigbox"}),
        Edit(2, "set", "buildings", "gers:b", {"building": "retail"}),
        Edit(3, "set", "buildings", "gers:b", {"building": None}),
        Edit(4, "set", "buildings", "gers:c", {"height_m": 9}),
    ]
    assert edited_building_values(edits) == frozenset({"gers:a"})


def test_tenant_keys_and_shop_points() -> None:
    assert rp.tenant_key("Lowe's", None) == rp.tenant_key(None, "Lowe's Home Improvement")
    assert rp.tenant_key(None, None) == ""
    from saearth.fetch.pois import PoiRecord
    from saearth.generate.poi_candidates import LocalPlace

    recs = [
        PoiRecord("osm:node/1", "osm", 0, 0, "Corner Market", (("shop", "convenience"),)),
        PoiRecord("osm:node/2", "osm", 0, 0, "Empty", (("shop", "vacant"),)),
        PoiRecord("osm:node/3", "osm", 0, 0, "Diner", (("amenity", "restaurant"),)),
        PoiRecord("gers:4", "overture", 0, 0, "Mart", (("overture:taxonomy", "shopping"),), 0.9),
        PoiRecord("gers:5", "overture", 0, 0, "Maybe", (("overture:taxonomy", "shopping"),), 0.3),
    ]
    pts = rp.shop_points([LocalPlace(r, 1.0, 2.0) for r in recs])
    assert [p.id for p in pts] == ["gers:4", "osm:node/1"]
    assert pts[1].tenant == "corner"


# An L-shaped centre: a store 100 m deep (x 0..100) with a shallow wing of shop units
# beside it (x 100..250, 30 m deep, its front 5 m back), both fronting a car park to the
# south.
CENTRE = [
    (0.0, 0.0),
    (100.0, 0.0),
    (100.0, 5.0),
    (250.0, 5.0),
    (250.0, 35.0),
    (100.0, 35.0),
    (100.0, 100.0),
    (0.0, 100.0),
]


def test_store_depth_and_entrance_on_the_store_not_the_wing() -> None:
    b = poly(
        "l1",
        [
            (0.0, 0.0),
            (100.0, 0.0),
            (100.0, 0.001),
            (250.0, 0.001),
            (250.0, 30.0),
            (100.0, 30.0),
            (100.0, 100.0),
            (0.0, 100.0),
        ],
        cls="retail",
    )
    ring = rp._ring_ccw(b.outer)
    walls = facing_edges(ring, (0.0, -1.0), 30.0)
    assert sorted(round(depth_behind(ring, k)) for k in walls) == [30, 100]
    assert rp.store_depth(b, (0.0, -1.0)) == pytest.approx(100.0, abs=0.01)
    k = anchor_edge(ring, (0.0, -1.0))
    assert k is not None
    a, c = ring[k], ring[(k + 1) % len(ring)]
    assert max(a[0], c[0]) <= 100.0 + 1e-6  # the store's own wall, not the 150 m wing
    from dataclasses import replace

    store = replace(b, inferred_class="bigbox")
    (out,), n = rp.store_entrances([store], {"l1": bc.Front((0.0, -1.0), 2.0, "", "", 1)})
    assert n == 1 and out.entrance is not None
    assert out.entrance[1] == pytest.approx(0.0, abs=1e-3)
    assert 0.0 < out.entrance[0] < 100.0
    # A long front gets a pair of entrances; the first is the main one.
    assert entry_offsets(ENTRY_PAIR_M + 10) == pytest.approx((0.3 * 100, 0.7 * 100))
    assert entry_offsets(60.0) == (30.0,)
    # A mapped entrance is kept.
    mapped = replace(store, entrance=(50.0, 100.0))
    assert rp.store_entrances([mapped], {"l1": bc.Front((0.0, -1.0), 2.0, "", "", 1)})[1] == 0


def test_dock_bays_spread_around_the_middle() -> None:
    assert dock_bays(12, 4) == [3, 5, 7, 9]
    assert dock_bays(3, 4) == [1]
    assert dock_bays(10, 0) == []


def _solid(rgb: tuple[int, int, int]) -> np.ndarray:
    img = np.zeros((32, 32, 4), dtype=np.uint8)
    img[..., :3] = rgb
    img[..., 3] = 255
    return img


def _textured(
    bs: list[Building],
    fronts: dict[str, bc.Front],
    grid: np.ndarray | None = None,
    eave: float | None = None,
) -> tuple[Any, Any, Any]:
    from dataclasses import replace

    decided = gb.decide_heights(bs).buildings
    roofed = gb.decide_roofs(decided, rules=roof_rules(PRESET)).buildings
    if eave is not None:
        roofed = tuple(replace(b, eave_m=eave, height_m=eave) for b in roofed)
    styles = choose_styles(roofed, PRESET, fronts, bc.attached_groups(roofed))
    keys = needed_keys(
        {b.id: b for b in roofed}, styles, {b.id: gb.ground_band_m(b) for b in roofed}
    )
    names = {k for k in TABLE}
    images = {n: _solid((40 + 7 * i, 90, 140)) for i, n in enumerate(sorted(names))}
    looks, _ = build_facade_looks(PRESET, TABLE, images, keys)
    if grid is None:
        grid = np.full((481, 481), 100.0, dtype=np.float32)
    meshes = gb.build_building_meshes(
        roofed, grid, 12.5, (-3000.0, -3000.0), styles=styles, looks=looks
    )
    return meshes, styles, roofed


def test_big_store_facade_entrances_portals_canopies_wing_and_docks() -> None:
    from dataclasses import replace

    b = poly("l2", CENTRE, cls="retail")
    b = replace(b, inferred_class="bigbox", class_reason="retailpark:mapped")
    fronts = {"l2": bc.Front((0.0, -1.0), 2.0, "", "", 1)}
    (b,), _ = rp.store_entrances([b], fronts)
    meshes, styles, roofed = _textured([b], fronts)
    st = styles["l2"]
    assert (st.front_kind, st.store, st.shop_wing, st.docks) == ("entrance", True, True, 4)
    assert roofed[0].eave_m == pytest.approx(gb.BIGBOX_EAVE_M)
    names = set(meshes.look_names)
    assert any(n.startswith("f/box/door@") for n in names)  # the sliding doors
    assert any(n.startswith("f/box/shop@") for n in names)  # the wing's shop units
    assert any(n.startswith("f/box/dock@") for n in names)  # the loading doors
    assert "x/portal" in names
    for part in ("portal", "canopy", "doors"):
        assert meshes.extras.get(part, 0) > 0, part
    # Deterministic.
    again, _, _ = _textured([b], fronts)
    t1, t2 = next(iter(meshes.tiles.values())), next(iter(again.tiles.values()))
    assert np.array_equal(t1.positions, t2.positions)
    # The canopies (on the car park side, y < 0) and the raised sections (over the
    # parapet) stand in the collision.
    col = next(iter(meshes.collision.values()))
    top = next(s for s in meshes.standing if s.id == "l2").top_z
    assert (col.positions[:, 1] < -3.0).any()
    assert col.positions[:, 2].max() > top + 2.5


def test_plaza_facade_units_and_covered_walk() -> None:
    from dataclasses import replace

    b = box("p9", 0.0, 0.0, 150.0, 30.0, cls="retail")
    b = replace(b, inferred_class="plaza", class_reason="retailpark:mapped")
    fronts = {"p9": bc.Front((0.0, -1.0), 30.0, "", "", 1)}  # far from the street
    meshes, styles, _ = _textured([b], fronts)
    st = styles["p9"]
    assert st.front_kind == "shop"  # kept however far the street is
    names = set(meshes.look_names)
    assert any(n.startswith("f/strip/shopdoor@") for n in names)
    assert meshes.extras.get("canopy", 0) > 0 and meshes.extras.get("portal", 0) > 0


def test_a_business_in_a_store_keeps_the_store_front() -> None:
    from dataclasses import replace

    from saearth.generate.building_style import BuildingStyle

    st = BuildingStyle("bigbox", "box", (1, 2, 3), "flat_a", 1.0, (0.0, -1.0), "entrance", 2.0)
    site = type("Site", (), {"building": "x"})()
    out = front_styles({"x": st}, [site], {"box": True}, {"x": (1.0, 0.0)}, ["comp"])
    assert out["x"] == st
    assert replace(st, cls="retail") != st


def test_a_store_stands_on_its_car_park_not_on_the_bump_under_it() -> None:
    """The elevation data puts a big store's roof into the ground under it: the floor is
    the ground in front of the main door, and the doors stand on their own ground
    (docs/spikes/99)."""
    from dataclasses import replace

    b = poly("l3", CENTRE, cls="retail")
    b = replace(b, inferred_class="bigbox", class_reason="retailpark:mapped")
    fronts = {"l3": bc.Front((0.0, -1.0), 2.0, "", "", 1)}
    (b,), _ = rp.store_entrances([b], fronts)
    # Ground at 100 m outside, rising 6 m inside the outline (rows run along y).
    ys = -3000.0 + 12.5 * np.arange(481)
    xs = -3000.0 + 12.5 * np.arange(481)
    inside = ((ys[:, None] > 10.0) & (ys[:, None] < 90.0)) & (
        (xs[None, :] > 10.0) & (xs[None, :] < 90.0)
    )
    grid = np.where(inside, 106.0, 100.0).astype(np.float32)
    meshes, _, _ = _textured([b], fronts, grid)
    stand = next(s for s in meshes.standing if s.id == "l3")
    assert stand.floor_z == pytest.approx(100.0, abs=0.05)
    (door,) = [d for d in meshes.doors if d.building == "l3"]
    assert door.floor == pytest.approx(100.0, abs=0.05) and door.step == "none"


def test_a_garage_bay_goes_to_the_tenants_end_not_the_store_door() -> None:
    """A Pay 'n' Spray picked in a shopping centre (its tyre shop at the end of the
    wing) is built onto the end wall by its own unit, never in front of the store's
    entrance (it stood in the main door, docs/spikes/99)."""
    from dataclasses import replace

    b = poly("l4", CENTRE, cls="retail")
    b = replace(b, inferred_class="bigbox", class_reason="retailpark:mapped")
    fronts = {"l4": bc.Front((0.0, -1.0), 2.0, "", "", 1)}
    (b,), _ = rp.store_entrances([b], fronts)
    assert b.entrance is not None
    sites = rp.bay_sites(b, (245.0, 20.0), (0.0, -1.0), 6.2, 7.0)
    assert sites
    centre, depth_dir, _ = sites[0]
    # The wing's end wall (x = 250), opening away from the building.
    assert np.allclose(depth_dir, (1.0, 0.0)) and centre[0] > 250.0
    # No site stands within the clearance of an entrance.
    for c, n, _ in sites:
        wall = c - n * (7.0 / 2.0 + rp.BAY_OFF_M)
        assert np.hypot(*(wall - np.asarray(b.entrance))) >= rp.ENTRY_CLEAR_M


def test_a_store_bay_is_reached_from_the_car_park() -> None:
    """A bay on a shopping centre counts the car park as its way in (the streets'
    index leaves out parking aisles, and a big centre stands far from any street)."""
    import saearth.api  # noqa: F401  (import order of the glue)
    from saearth.build.glue.houses import lot_access

    near = lot_access(lambda x, y, reach: None, [lot(0.0, 0.0, 50.0, 30.0)])  # type: ignore[no-untyped-call]
    inside = near(10.0, 10.0, 40.0)
    assert inside is not None and inside[3] == 0.0 and inside[0].width_m == 0.0
    outside = near(60.0, 10.0, 40.0)
    assert outside is not None and outside[3] == pytest.approx(10.0)
    assert near(200.0, 10.0, 40.0) is None


def test_a_big_store_keeps_its_own_name_board() -> None:
    """A business standing in or matching a big store does not take the store's own
    name off the name boards (it goes on the raised section, docs/spikes/99); in any
    other large building the business's places are left to its front as before."""
    from dataclasses import replace
    from types import SimpleNamespace

    import saearth.api  # noqa: F401  (import order of the glue)
    from saearth.build.glue.shopnames import sign_skips

    store = replace(box("st", *STORE, cls="retail"), inferred_class="bigbox")
    hall = box("hl", 0.0, 200.0, 60.0, 260.0, cls="commercial")
    plan = SimpleNamespace(
        sites=[
            SimpleNamespace(building="st", pick_id="a"),
            SimpleNamespace(building="hl", pick_id="b"),
        ],
        site_sources={"a": ("osm:node/1",), "b": ("osm:node/2",)},
        fascia={"st": (10.0, 20.0)},
    )
    skip_b, skip_p, reserved = sign_skips(plan, [store, hall], 1200.0)
    assert "osm:node/1" not in skip_p and "osm:node/2" in skip_p
    assert reserved == {"st": (10.0, 20.0)} and not skip_b


def _plaza(bid: str, pts: list[tuple[float, float]]) -> Building:
    from dataclasses import replace

    return replace(poly(bid, pts, cls="retail"), inferred_class="plaza", class_reason="x")


def test_a_plaza_reports_its_covered_walk_and_unit_doors() -> None:
    """The facade reports every canopy along a wall with the slab's heights on the
    run's own ground and the top of the wall above it, and every door bay of the shop
    units (docs/spikes/102)."""
    from saearth.generate._facademesh import CANOPY_AT_M, CANOPY_THICK_M

    b = _plaza("p8", [(0.0, 0.0), (150.0, 0.0), (150.0, 30.0), (0.0, 30.0)])
    fronts = {"p8": bc.Front((0.0, -1.0), 30.0, "", "", 1)}
    meshes, styles, _ = _textured([b], fronts)
    st = next(s for s in meshes.standing if s.id == "p8")
    walk = [r for r in meshes.canopies if r.face_out == 0.0]
    assert walk and all(r.building == "p8" for r in meshes.canopies)
    for r in walk:
        assert (r.dx, r.dy) == pytest.approx((1.0, 0.0)) and r.ay == pytest.approx(0.0)
        assert r.bottom == pytest.approx(r.ground + CANOPY_AT_M)
        assert r.top == pytest.approx(r.bottom + CANOPY_THICK_M)
        assert r.depth == pytest.approx(2.8)
        # High enough for a board: the parapet's top, no fascia.
        assert r.wall_top == pytest.approx(st.eave_z + styles["p8"].parapet_m)
        assert r.posts and all(y == pytest.approx(-(2.8 - 0.35)) for _, y in r.posts)
    assert sum(r.t1 - r.t0 for r in walk) == pytest.approx(150.0, abs=8.0)
    assert meshes.extras.get("fascia", 0) == 0
    # The raised section over the main door: a run of its own, proud of the wall.
    (raised,) = [r for r in meshes.canopies if r.face_out > 0]
    assert raised.wall_top == pytest.approx(st.eave_z + 1.2 + 1.8)
    # A door bay every shop unit, on the front wall, facing the car park.
    doors = [u for u in meshes.unit_doors if u.building == "p8"]
    assert len(doors) >= 10
    assert all(
        u.y == pytest.approx(0.0) and (u.nx, u.ny) == pytest.approx((0.0, -1.0)) for u in doors
    )
    xs = sorted(u.x for u in doors)
    gaps = list(np.diff(xs))
    assert all(g == pytest.approx(gaps[0]) for g in gaps) and 10.0 < gaps[0] < 14.0
    (main,) = [d for d in meshes.doors if d.building == "p8"]
    assert any(abs(u.x - main.x) < 1e-6 for u in doors)  # the main door is one of them


def test_a_low_plaza_wall_gets_a_sign_fascia_above_its_covered_walk() -> None:
    """Where the wall above the canopy is too low for a readable board, the facade
    raises a sign fascia on the wall line (not a board on the canopy's edge)."""
    from saearth.generate._facademesh import (
        FASCIA_BOARD_M,
        SIGN_BAND_MIN_M,
        SIGN_OVER_CANOPY_M,
        SIGN_TOP_GAP_M,
    )

    b = _plaza("p7", [(0.0, 0.0), (150.0, 0.0), (150.0, 30.0), (0.0, 30.0)])
    fronts = {"p7": bc.Front((0.0, -1.0), 30.0, "", "", 1)}
    meshes, styles, _ = _textured([b], fronts, eave=3.4)
    st = next(s for s in meshes.standing if s.id == "p7")
    walk = [r for r in meshes.canopies if r.face_out == 0.0]
    wall_top = st.eave_z + styles["p7"].parapet_m
    for r in walk:
        assert wall_top - r.top < SIGN_OVER_CANOPY_M + SIGN_BAND_MIN_M + SIGN_TOP_GAP_M
        assert r.wall_top == pytest.approx(
            r.top + SIGN_OVER_CANOPY_M + FASCIA_BOARD_M + SIGN_TOP_GAP_M
        )
    assert meshes.extras.get("fascia", 0) > 0
    # The fascia stands on the wall line (y from 0 back over the roof), in collision too.
    col = next(iter(meshes.collision.values()))
    high = col.positions[col.positions[:, 2] > wall_top + 0.5]
    on_line = high[(high[:, 1] > -0.01) & (high[:, 1] < 0.31)]
    assert len(on_line) and on_line[:, 2].max() == pytest.approx(walk[0].wall_top, abs=0.6)


# An L-shaped plaza: a wing along y = 0..30 and one along x = 0..30, its car park to
# the west. Its centroid lies in the notch, outside the outline.
ELL = [(0.0, 0.0), (100.0, 0.0), (100.0, 30.0), (30.0, 30.0), (30.0, 100.0), (0.0, 100.0)]


def test_an_l_shaped_plaza_takes_its_shop_doors_on_the_car_park_front() -> None:
    """A plaza with no street within the fronts' reach: the door finder's own rule put
    a shop's door on the blank back wall, towards a far street (owner's play test,
    docs/spikes/102). With the build's decided fronts the door is on the car park
    side, at a drawn door bay of the pick's own unit; two picks do not share a bay."""
    from saearth.generate.poi_doors import heading_of
    from saearth.generate.restarts import POST_CLEAR_M, DoorFinder, plan_restarts
    from saearth.generate.shop_doors import MARKER_OUT_M, entrance_spot
    from test_restarts import pick, street

    b = _plaza("pl", ELL)
    fronts = {"pl": bc.Front((-1.0, 0.0), 4.0, "", "", 1)}
    roads = street(200.0)  # 164 m north of the centroid
    meshes, _, roofed = _textured([b], fronts)
    shops = [
        pick("clothes_shop", "n1", 10.0, 80.0, "pl"),
        pick("barber", "n2", 11.0, 79.0, "pl"),
    ]
    # The finder's own rule: the wide front, a point of the notch's wall.
    old, _ = DoorFinder(roofed, roads).find(shops[0])
    assert old is not None and old.how == "wide" and old.door.x > 29.0

    bays = [u for u in meshes.unit_doors if u.building == "pl"]
    assert len(bays) >= 4 and all(u.x == pytest.approx(0.0) for u in bays)
    posts = [p for r in meshes.canopies for p in r.posts]
    finder = DoorFinder(roofed, roads, fronts, meshes.unit_doors, posts)
    finder.claim(shops)
    taken = []
    for p in shops:
        spot, why, _ = entrance_spot(finder, p)
        assert spot is not None, why
        d = spot.found.door
        assert spot.found.how == "front" and d.heading_deg == heading_of(-1.0, 0.0)
        u = finder.unit_door(p)
        assert u is not None and u in bays
        # The marker stands in front of the middle of its door bay, clear of the posts.
        assert spot.marker == pytest.approx((-MARKER_OUT_M, u.y), abs=0.01)
        assert spot.exit[0] < spot.marker[0] - 1.4
        for q in (spot.marker, spot.exit):
            assert min(np.hypot(px - q[0], py - q[1]) for px, py in posts) >= POST_CLEAR_M
        taken.append(u)
    assert taken[0] != taken[1]
    # Each took a bay near its own point: the nearest and the next one along.
    near = sorted(bays, key=lambda u: abs(u.y - 80.0))[:2]
    assert set(taken) == set(near)
    # The same pick has the same bay in a second finder that claims with the same list.
    again = DoorFinder(roofed, roads, fronts, meshes.unit_doors, posts)
    again.claim(shops)
    assert [again.unit_door(p) for p in shops] == taken

    # Before the walls are drawn: the point of the front wall nearest the pick, on the
    # same wall and within half a shop unit of the bay it gets.
    early, _ = DoorFinder(roofed, roads, fronts).find(shops[0])
    assert early is not None and early.how == "front"
    assert early.door.x == pytest.approx(-0.5) and abs(early.door.y - taken[0].y) <= 6.0
    assert early.door.heading_deg == heading_of(-1.0, 0.0)

    # A restart point of a pick in the plaza comes out on the car park side too.
    clinic = pick("hospital", "n3", 15.0, 20.0, "pl")
    plan = plan_restarts([clinic], roofed, roads, lambda x, y: 0.0, (0.0, 0.0, 0.0), finder=finder)
    (site,) = plan.hospitals
    assert site.how == "front" and site.x < 0.0 and 0.0 < site.y < 100.0


def test_decided_fronts_leave_a_street_front_door_where_it_was() -> None:
    """A building whose decided front is its nearest street's keeps the door, the
    heading and the room the finder's own rule gives it."""
    from saearth.generate.restarts import DoorFinder
    from test_restarts import make, pick, street

    b = make("h1", -10.0, 20.0, 20.0, 12.0)
    roads = street()
    plain = DoorFinder([b], roads)
    same = DoorFinder([b], roads, dict(plain.fronts))
    p = pick("hospital", "n1", 0.0, 26.0, "h1")
    assert not same.off_street
    assert same.find(p)[0] == plain.find(p)[0]
