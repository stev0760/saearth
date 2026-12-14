"""Business fronts, generated buildings on empty lots and fuel canopies; the map
settings' streaming budget. Synthetic data only."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from saearth.generate.building_style import BuildingStyle
from saearth.generate.business import (
    CLEAR_M,
    BusinessSite,
    CanopyRule,
    FrontRule,
    flat_roofs,
    front_styles,
    fuel_sites,
    generate_buildings,
    load_front_table,
    parse_business_styles,
    parse_front_table,
)
from saearth.model.buildings import Building, ring_centroid, signed_area
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from saearth.writers import mapsettings


def make(bid: str, x: float, y: float, w: float, h: float) -> Building:
    ring = np.array([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], dtype=np.float64)
    return Building(
        id=bid,
        kind="building",
        outer=ring,
        holes=(),
        type_class="house",
        building_tag="house",
        area_m2=abs(signed_area(ring)),
        centroid=ring_centroid(ring),
    )


def street(y: float = 0.0, width: float = 8.0) -> RoadGraph:
    edge = RoadEdge(
        id="e1",
        start="a",
        end="b",
        points=((-300.0, y), (300.0, y)),
        highway="residential",
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=width,
        width_source="default",
        oneway=False,
        speed_kmh=40.0,
        name="Disregard the rules Avenue",
    )
    return RoadGraph((RoadNode("a", -300.0, y), RoadNode("b", 300.0, y)), (edge,))


STYLES = parse_business_styles(
    """
business food roof=flat parapet=0.7 build=16x13 awning=yes sign=6 tint=yes
business row roof=keep build=8x12 awning=yes sign=3 tint=no
"""
)


def test_parse_tables() -> None:
    t = parse_front_table(
        """
front burger_shot kind=food sign=sign_x wall=1,2,3 awning=4,5,6
front clothes_shop/binco kind=store sign=sign_b
front clothes_shop kind=store label="Clothes"
canopy fuel_station model=some_canopy small=less_a,less_b pumps=some_pump pump_count=3
"""
    )
    burger = t.front_for("burger_shot", None)
    binco = t.front_for("clothes_shop", "binco")
    zip_ = t.front_for("clothes_shop", "zip")
    canopy = t.canopy_for("fuel_station")
    assert burger is not None and burger.wall == (1, 2, 3)
    assert binco is not None and binco.sign == "sign_b"
    assert zip_ is not None and zip_.label == "Clothes"
    assert t.front_for("gym", None) is None
    assert canopy is not None and canopy.pump_count == 3
    assert canopy.smaller == ("less_a", "less_b")
    assert STYLES["food"].build == (16.0, 13.0) and STYLES["row"].roof == "keep"
    with pytest.raises(ValueError):
        parse_front_table("front x sign=y")


def test_shipped_front_table_names_only() -> None:
    table = load_front_table()
    services = {f.service for f in table.fronts}
    assert {"burger_shot", "cluckin_bell", "twenty_four_seven", "fuel_station"} <= services
    text = (
        Path(__file__).resolve().parents[2] / "data" / "services" / "stock-fronts.txt"
    ).read_text(encoding="utf-8")
    assert ".dff" not in text and ".txd" not in text


def test_generated_building_behind_the_door_clear_of_road_and_neighbours() -> None:
    roads = street(0.0, 8.0)
    neighbour = make("n1", 12.0, 8.0, 10.0, 10.0)
    # A pick door at (0, 10) facing the street (heading 180: south, -y).
    made, failed = generate_buildings(
        [("p1", "burger_shot", 0.0, 10.0, 180.0, 10.0)],
        [neighbour],
        roads,
        STYLES,
        {"burger_shot": "food"},
        (-3000.0, 3000.0),
    )
    assert not failed and len(made) == 1
    b = made[0].building
    ring = b.outer
    assert signed_area(ring) > 0  # counter-clockwise
    # Off the carriageway (half width 4 m) with the kerb gap.
    assert ring[:, 1].min() >= 4.0 + 1.0 - 1e-9
    # Clear of the neighbour.
    from saearth.generate.business import _ring_gap

    assert _ring_gap(ring, neighbour.outer) >= CLEAR_M - 1e-9
    assert b.id.startswith("svc:") and b.type_class == "retail"
    # Deterministic.
    again, _ = generate_buildings(
        [("p1", "burger_shot", 0.0, 10.0, 180.0, 10.0)],
        [neighbour],
        roads,
        STYLES,
        {"burger_shot": "food"},
        (-3000.0, 3000.0),
    )
    assert np.array_equal(again[0].building.outer, ring) and again[0].building.id == b.id


def test_later_picks_keep_clear_of_buildings_made_before_them() -> None:
    # Three picks on one street near each other: the second and third meet the
    # buildings made for the ones before (this indexed past the box table once).
    roads = street(0.0, 8.0)
    neighbour = make("n1", 200.0, 8.0, 10.0, 10.0)
    sites = [(f"p{k}", "burger_shot", k * 30.0, 10.0, 180.0, 10.0) for k in range(3)]
    made, failed = generate_buildings(
        sites, [neighbour], roads, STYLES, {"burger_shot": "food"}, (-3000.0, 3000.0)
    )
    assert len(made) + len(failed) == 3 and len(made) >= 2
    from saearth.generate.business import _ring_gap

    for i, a in enumerate(made):
        for other in made[i + 1 :]:
            assert _ring_gap(a.building.outer, other.building.outer) >= CLEAR_M - 1e-9


def test_no_room_is_a_reason_not_a_crash() -> None:
    roads = street(0.0, 8.0)
    blockers = [make(f"b{k}", -60.0 + k * 6.0, 5.5, 5.5, 60.0) for k in range(20)]
    made, failed = generate_buildings(
        [("p1", "burger_shot", 0.0, 10.0, 180.0, 10.0)],
        blockers,
        roads,
        STYLES,
        {"burger_shot": "food"},
        (-3000.0, 3000.0),
    )
    assert not made and failed and "no room" in failed[0][1]


def _style(front: tuple[float, float] | None = (0.0, -1.0)) -> BuildingStyle:
    return BuildingStyle(
        cls="house",
        facade="siding",
        tint=(200, 200, 200),
        roof_look="r",
        roof_shade=1.0,
        front=front,
        front_kind="door",
        setback_m=12.0,
        porch=True,
        stoop=False,
        chimney=True,
    )


def test_front_styles_food_and_row() -> None:
    food = FrontRule("burger_shot", None, "food", "sign_x", None, (10, 20, 30), (1, 2, 3))
    row = FrontRule("barber", None, "row", "sign_y", None, None, (1, 2, 3))
    styles = {"a": _style(), "b": _style(), "c": _style(front=None)}
    sites = [
        BusinessSite("p1", "burger_shot", "a", food, STYLES["food"]),
        BusinessSite("p2", "barber", "b", row, STYLES["row"]),
        BusinessSite("p3", "barber", "c", row, STYLES["row"]),
    ]
    out = front_styles(styles, sites, {"siding": True})
    assert out["a"].front_kind == "shop" and out["a"].tint == (10, 20, 30)
    assert not out["a"].porch and not out["a"].chimney and out["a"].parapet_m == 0.7
    assert out["b"].front_kind == "shop" and out["b"].tint == (200, 200, 200)
    assert out["c"] == styles["c"]  # no street front: nothing to do
    b = make("a", 0, 10, 10, 10)
    from dataclasses import replace

    b = replace(b, roof="gabled", eave_m=3.0, height_m=6.0)
    flat = flat_roofs([b], sites)
    assert flat[0].roof == "flat" and flat[0].height_m == 3.0


def test_fuel_canopy_on_the_forecourt() -> None:
    from saearth.generate import forecourts as fc

    roads = street(0.0, 8.0)
    shop = make("s", -6.0, 30.0, 12.0, 10.0)
    canopy = CanopyRule("fuel_station", "canopy_model", "pump_model", 2)

    def on(x: Any, y: Any) -> Any:
        return np.asarray(y, dtype=np.float64) < 4.0

    rule = fc.ForecourtRule("fuel_station", depth_m=16.0, width_m=20.0, drive_m=7.0)
    site = fc.ForecourtSite("f1", "fuel_station", 0.0, 30.0, 180.0, building="s")
    (court,), _ = fc.plan_forecourts([site], [rule], [shop], on)
    pick = ("f1", 0.0, 29.5, 180.0, 29.5)
    size = (-8.0, 8.0, -6.5, 5.0)
    # No pad: nothing stands on the grass.
    sites, failed = fuel_sites([pick], canopy, size, [shop], roads)
    assert not sites and failed == [("f1", "no paved forecourt to stand on")]
    sites, failed = fuel_sites(
        [pick], canopy, size, [shop], roads, forecourts={"f1": court}, on_carriage=on
    )
    assert not failed and len(sites) == 1
    s = sites[0]
    assert s.model == "canopy_model" and len(s.pumps) == 2
    # The canopy lies on its pad, between the shop and the street, off the carriageway.
    ring = np.asarray(s.footprint)
    assert court.contains(ring[:, 0], ring[:, 1], fc.CANOPY_OVERHANG_M + 1e-6).all()
    assert (ring[:, 1] >= 4.0).all() and (ring[:, 1] < 30.0).all()


def test_map_settings_traffic_round_trip(tmp_path: Path) -> None:
    """[traffic] mirror_lanes (a left-hand map, BL-9b) survives the later read, replace and
    write of the build's own steps (saves, limits)."""
    import dataclasses

    path = tmp_path / mapsettings.FILE_NAME
    on = mapsettings.MapSettings(traffic=mapsettings.TrafficSettings(mirror_lanes=True))
    mapsettings.write_settings(path, on)
    text = path.read_text(encoding="ascii")
    assert "[traffic]\nmirror_lanes=1\n" in text
    read = mapsettings.read_settings(text)
    assert read == on
    later = dataclasses.replace(read, limits=mapsettings.LimitSettings(20000, 9000))
    mapsettings.write_settings(path, later)
    assert mapsettings.read_settings(path.read_text(encoding="ascii")).traffic.mirror_lanes
    # Off: no section at all, as on a right-hand map.
    assert "[traffic]" not in mapsettings.settings_text(mapsettings.MapSettings())
    assert not mapsettings.read_settings("[trains]\nfreight_only=1\n").traffic.mirror_lanes
    with pytest.raises(mapsettings.MapSettingsError):
        mapsettings.read_settings("[traffic]\nmirror_lanes=left\n")


def test_map_settings_streaming_round_trip(tmp_path: Path) -> None:
    s = mapsettings.MapSettings(
        mapsettings.TrainSettings(freight_only=True, boxcars=False, max_speed_mps=12.0),
        mapsettings.StreamingSettings(memory_mb=448, reserve_mb=300),
    )
    path = tmp_path / mapsettings.FILE_NAME
    mapsettings.write_settings(path, s)
    text = path.read_text(encoding="ascii")
    assert "[streaming]" in text and "memory_mb=448" in text
    assert mapsettings.read_settings(text) == s
    # An old file without the section reads as the default budget.
    old = "[trains]\nfreight_only=1\n"
    assert mapsettings.read_settings(old).streaming == mapsettings.StreamingSettings()
    with pytest.raises(mapsettings.MapSettingsError):
        mapsettings.settings_text(
            mapsettings.MapSettings(streaming=mapsettings.StreamingSettings(memory_mb=4000))
        )


def test_stock_exterior_door_lands_on_the_pick_door_facing_the_street() -> None:
    from saearth.generate.business import StockExterior, place_exteriors

    # A stock building at (100, 100) turned 90 degrees; its door marker 6 m east of it.
    ext = StockExterior.from_stock(
        "cluckin_bell", "model_a", (100.0, 100.0, 90.0), (106.0, 100.0), (-5, -5, 0, 5, 5, 4)
    )
    # In its own frame (turned back by 90 degrees) the door is 6 m along -y.
    assert ext.door == pytest.approx((0.0, -6.0), abs=1e-9)
    assert ext.out == pytest.approx((0.0, -1.0), abs=1e-9)
    roads = street(0.0, 8.0)
    pick_building = make("b", -6.0, 12.0, 12.0, 12.0)
    # The pick's door at (0, 11.5) facing the street (heading 180: towards -y).
    placed, failed = place_exteriors(
        [("p1", "cluckin_bell", "b", 0.0, 11.5, 180.0)],
        {"cluckin_bell": [ext]},
        [pick_building],
        roads,
        (-3000.0, 3000.0),
    )
    assert not failed and len(placed) == 1
    e = placed[0]
    # The model's door, turned and moved, is on the pick's door.
    import math

    r = math.radians(e.heading_deg)
    dx = e.x + ext.door[0] * math.cos(r) - ext.door[1] * math.sin(r)
    dy = e.y + ext.door[0] * math.sin(r) + ext.door[1] * math.cos(r)
    assert (dx, dy) == pytest.approx((0.0, 11.5), abs=1e-6)
    # A neighbour inside the model's box: no placement.
    blocker = make("n", 2.0, 14.0, 3.0, 3.0)
    placed, failed = place_exteriors(
        [("p1", "cluckin_bell", "b", 0.0, 11.5, 180.0)],
        {"cluckin_bell": [ext]},
        [pick_building, blocker],
        roads,
        (-3000.0, 3000.0),
    )
    assert not placed and failed


def test_door_at_an_entrance_measures_room_straight_out() -> None:
    from dataclasses import replace

    from saearth.generate.poi_candidates import Candidate
    from saearth.generate.poi_selection import Pick
    from saearth.generate.restarts import DoorFinder

    # Two streets: a near one along y = 0 and the one the entrance faces, along x = 60.
    near = street(0.0, 8.0)
    far_edge = replace(
        near.edges[0], id="e2", start="c", end="d", points=((60.0, -300.0), (60.0, 300.0))
    )
    roads = RoadGraph(
        (*near.nodes, RoadNode("c", 60.0, -300.0), RoadNode("d", 60.0, 300.0)),
        (near.edges[0], far_edge),
    )
    b = replace(make("b", 20.0, 8.0, 20.0, 10.0), entrance=(40.0, 13.0))
    cand = Candidate(
        id="shop/b",
        service="shop",
        feature="b",
        match="real",
        variant=None,
        score=1.0,
        reasons=(),
        x=30.0,
        y=13.0,
        building="b",
        door=None,
        name=None,
        sources=(),
        datasets=(),
        rule="",
    )
    pick = Pick("shop/b", "shop", "default", 30.0, 13.0, None, "real", None, 1.0, cand, None)
    found, _ = DoorFinder([b], roads).find(pick)
    assert found is not None
    # The door faces +x (the entrance wall); the room is to the street at x = 60.
    assert found.door.edge_id == "e2"
    # Door point 0.5 m out of the wall at x = 40; the street centre line at x = 60.
    assert found.door.distance_m == pytest.approx(60.0 - 40.5, abs=0.6)


def test_a_shop_in_a_shed_typed_building_gets_a_retail_wall_set() -> None:
    from dataclasses import replace

    store = FrontRule("clothes_shop", None, "store", "sign_x", None, None, (1, 2, 3))
    shed = replace(_style(), cls="industrial", facade="metal", front_kind="none")
    site = BusinessSite("p1", "clothes_shop", "mall", store, STYLES["row"])
    can = {"metal": False, "stucco": True, "brick": True}
    out = front_styles({"mall": shed}, [site], can, None, ["stucco", "brick"])
    assert out["mall"].facade in ("stucco", "brick") and out["mall"].front_kind == "shop"
    # The same pick every time; without retail wall sets the shed stays as it was.
    again = front_styles({"mall": shed}, [site], can, None, ["stucco", "brick"])
    assert again["mall"].facade == out["mall"].facade
    plain = front_styles({"mall": shed}, [site], can)
    assert plain["mall"].facade == "metal" and plain["mall"].front_kind == "none"


def test_a_smaller_stock_canopy_takes_a_shallower_pad() -> None:
    from saearth.generate import forecourts as fc

    roads = street(0.0, 8.0)
    shop = make("s", -10.0, 30.0, 20.0, 10.0)

    def on(x: Any, y: Any) -> Any:
        return np.asarray(y, dtype=np.float64) < 20.0  # the street 10 m from the front

    rule = fc.ForecourtRule("fuel_station", depth_m=16.0, width_m=20.0, drive_m=7.0)
    site = fc.ForecourtSite("f1", "fuel_station", 0.0, 30.0, 180.0, building="s")
    (court,), _ = fc.plan_forecourts([site], [rule], [shop], on)
    canopy = CanopyRule("fuel_station", "big", "pump", 2, ("small",))
    pick = ("f1", 0.0, 30.5, 180.0, 30.5)
    big = (-8.3, 8.0, -6.6, 5.0)  # 16.3 x 11.6: too deep for 10 m
    small = (-4.2, 4.2, -5.65, 5.65)  # 8.4 x 11.3, long side along y
    sites, failed = fuel_sites(
        [pick], canopy, big, [shop], roads, forecourts={"f1": court}, on_carriage=on
    )
    assert sites and sites[0].model is None  # pumps alone
    sites, failed = fuel_sites(
        [pick],
        canopy,
        big,
        [shop],
        roads,
        forecourts={"f1": court},
        on_carriage=on,
        smaller=[("small", small)],
    )
    (s,) = sites
    assert s.model == "small" and len(s.pumps) == 2 and not failed
    ring = np.asarray(s.footprint)
    assert court.contains(ring[:, 0], ring[:, 1], fc.CANOPY_OVERHANG_M + 1e-6).all()


def _roof(bid: str, x: float, y: float, w: float, h: float) -> Building:
    """A mapped roof on posts (``building=roof``: the canopy class, drawn as a slab)."""
    from dataclasses import replace

    return replace(make(bid, x, y, w, h), type_class="canopy", building_tag="roof", roof="slab")


def test_roof_only_stays_a_roof_and_gets_no_front() -> None:
    from types import SimpleNamespace

    from saearth.build.glue import bizfronts
    from saearth.generate.buildings import roof_only

    roof = _roof("r", 0.0, 10.0, 20.0, 10.0)
    shop = make("s", 0.0, 30.0, 12.0, 10.0)
    assert roof_only(roof) and not roof_only(shop)
    fuel = FrontRule("fuel_station", None, "fuel", "sign_x", None, None, (1, 2, 3))
    store = FrontRule("shop_x", None, "store", "sign_y", None, None, (1, 2, 3))
    door = SimpleNamespace(building="r")
    plan = SimpleNamespace(
        resolved=[
            (SimpleNamespace(id="p1", service="fuel_station"), fuel, door),
            (SimpleNamespace(id="p2", service="shop_x"), store, SimpleNamespace(building="s")),
        ],
        generated=[],
        styles={"fuel": STYLES["food"], "store": STYLES["food"]},
        roof_only=[],
    )
    sites = bizfronts.business_sites(plan, [roof, shop])  # type: ignore[no-untyped-call]
    # The roof gets no front (no walls); the shop keeps its own.
    assert [s.building for s in sites] == ["s"]
    assert plan.roof_only == [("p1", "r")]
    # A business's flat roof never turns a roof on posts into a box.
    site = BusinessSite("p1", "fuel_station", "r", fuel, STYLES["food"])
    assert flat_roofs([roof], [site])[0].roof == "slab"


def test_fuel_pumps_go_under_the_mapped_canopy() -> None:
    from types import SimpleNamespace

    from saearth.build.glue import bizfronts
    from saearth.model.buildings import point_in_ring

    roads = street(0.0, 8.0)
    roof = _roof("r", -10.0, 12.0, 20.0, 9.0)
    small = _roof("carport", 30.0, 12.0, 6.0, 5.0)
    shop = make("s", -6.0, 30.0, 12.0, 10.0)
    canopy = CanopyRule("fuel_station", "canopy_model", "pump_model", 2)

    def on(x: Any, y: Any) -> Any:
        return np.asarray(y, dtype=np.float64) < 4.0

    fuel = FrontRule("fuel_station", None, "fuel", "sign_x", None, None, (1, 2, 3))
    near = SimpleNamespace(id="f1", x=0.0, y=24.0)
    far = SimpleNamespace(id="f2", x=33.0, y=60.0)
    plan = SimpleNamespace(
        resolved=[
            (near, fuel, SimpleNamespace(building="s")),
            (far, fuel, SimpleNamespace(building=None)),
        ]
    )
    roofs = bizfronts.mapped_canopies(plan, [roof, small, shop])  # type: ignore[no-untyped-call]
    # The canopy within reach of the pick; a carport-sized roof is not a pump canopy.
    assert {k: v.id for k, v in roofs.items()} == {"f1": "r"}
    pick = ("f1", 0.0, 29.5, 180.0, 29.5)
    sites, failed = fuel_sites(
        [pick], canopy, (-8.0, 8.0, -6.5, 5.0), [roof, shop], roads, on_carriage=on, canopies=roofs
    )
    assert not failed and len(sites) == 1
    s = sites[0]
    # No stock canopy: the pumps stand under the mapped one, along its long side.
    # A 20 m roof holds three pumps at the stock spacing with a car lane at each end
    # (docs/spikes/75).
    assert s.model is None and s.mapped == "r" and len(s.pumps) == 3
    for x, y, h in s.pumps:
        assert point_in_ring(x, y, roof.outer)
        assert abs(y - 16.5) < 1e-6
        assert h == pytest.approx(270.0)  # facing along the row (+x)
    assert abs(s.pumps[0][0] - s.pumps[1][0]) >= 3.5
    # The measure counts them on their pad (the canopy) and no stock canopy.
    note = bizfronts.fuel_measure(sites, [])  # type: ignore[no-untyped-call]
    assert "0 off their pad" in note and "0 canopies" in note


def test_a_stock_exterior_replaces_only_a_small_building_of_one_business() -> None:
    """Spike 102: a stock restaurant stood in for a whole strip of shops. The building
    stays, and the pick keeps its generated front, when it is a shopping centre, holds
    another business or is more than four times the stock building."""
    import dataclasses

    from saearth.generate.business import StockExterior, place_exteriors
    from saearth.generate.spray_garages import REPLACE_MAX_FACTOR

    ext = StockExterior.from_stock(
        "cluckin_bell", "model_a", (100.0, 100.0, 90.0), (106.0, 100.0), (-5, -5, 0, 5, 5, 4)
    )
    assert ext.footprint_m2 == pytest.approx(100.0)
    # The catalogue's building area wins over the collision box (a model with a lot).
    assert dataclasses.replace(ext, area_m2=60.0).footprint_m2 == pytest.approx(60.0)
    roads = street(0.0, 8.0)
    pick = ("p1", "cluckin_bell", "b", 0.0, 11.5, 180.0)

    def run(building: Building, **kw: Any) -> tuple[list[Any], list[tuple[str, str]]]:
        return place_exteriors(
            [pick], {"cluckin_bell": [ext]}, [building], roads, (-3000.0, 3000.0), **kw
        )

    small = make("b", -6.0, 12.0, 12.0, 12.0)
    placed, failed = run(small, others={"p1": 0})
    assert len(placed) == 1 and not failed
    # Another business in the building: it stays.
    placed, failed = run(small, others={"p1": 2})
    assert not placed
    assert failed == [("p1", "its building holds 2 other businesses; the building stays")]
    placed, failed = run(small, others={"p1": 1})
    assert failed == [("p1", "its building holds 1 other business; the building stays")]
    # A strip of shops 60 x 12 m: 7 times the stock building.
    strip = make("b", -30.0, 12.0, 60.0, 12.0)
    assert strip.area_m2 > REPLACE_MAX_FACTOR * ext.footprint_m2
    placed, failed = run(strip)
    assert not placed
    assert failed == [
        ("p1", "its building (720 m2) is 7 times the stock building; the building stays")
    ]
    # Just under the factor it still may.
    edge = make("b", -16.0, 12.0, 33.0, 12.0)
    assert edge.area_m2 <= REPLACE_MAX_FACTOR * ext.footprint_m2
    placed, failed = run(edge)
    assert len(placed) == 1 and not failed
    # A shopping centre of any size stays.
    for cls in ("plaza", "bigbox"):
        centre = dataclasses.replace(small, inferred_class=cls)
        placed, failed = run(centre)
        assert not placed
        assert failed == [("p1", "its building is a shopping centre; the building stays")]
