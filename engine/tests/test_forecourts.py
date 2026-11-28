"""Forecourts and driveways of drive-in businesses (docs/spikes/30), synthetic geometry."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from saearth.generate import forecourts as fc
from saearth.model.buildings import Building

RULES = [
    fc.ForecourtRule("pay_n_spray", depth_m=10.0, width_m=12.0, drive_m=6.0),
    fc.ForecourtRule("fuel_station", depth_m=14.0, width_m=16.0, drive_m=7.0),
]


def road_south_of(y_edge: float) -> fc.OnCarriage:
    """A carriageway covering everything south of ``y_edge``."""

    def on(x: Any, y: Any) -> Any:
        return np.asarray(y, dtype=np.float64) < y_edge

    return on


def box(bid: str, x0: float, y0: float, w: float, d: float) -> Building:
    ring = np.array([[x0, y0], [x0 + w, y0], [x0 + w, y0 + d], [x0, y0 + d]], dtype=np.float64)
    return Building(bid, "building", ring, (), "retail", "retail", w * d, (x0 + w / 2, y0 + d / 2))


def site(service: str = "pay_n_spray") -> fc.ForecourtSite:
    # The front wall at y = 20 facing south (heading 180), the road edge at y = 0.
    return fc.ForecourtSite("p1", service, 0.0, 20.0, 180.0, building="own")


def test_pad_and_driveway_reach_the_drawn_road_edge() -> None:
    own = box("own", -8.0, 20.0, 16.0, 12.0)
    (f,), failed = fc.plan_forecourts([site()], RULES, [own], road_south_of(0.0))
    assert not failed
    assert f.road_s == pytest.approx(20.0, abs=0.2)
    assert f.depth_m == 10.0 and f.width_m == 12.0
    assert f.drive is not None
    # The driveway ends just inside the road; the pad starts at the wall.
    assert f.drive[:, 1].min() == pytest.approx(-fc.ROAD_OVERLAP_M, abs=0.2)
    assert f.pad[:, 1].max() == pytest.approx(20.0)
    assert bool(f.contains(np.array([0.0]), np.array([5.0]))[0])
    assert not bool(f.contains(np.array([5.0]), np.array([5.0]))[0])  # beside the drive


def test_pad_narrows_for_a_neighbour_and_reaches_the_road_when_near() -> None:
    own = box("own", -8.0, 20.0, 16.0, 12.0)
    neighbour = box("n", 5.0, 8.0, 10.0, 10.0)  # beside the pad's right half
    (f,), _ = fc.plan_forecourts([site()], RULES, [own, neighbour], road_south_of(0.0))
    assert f.width_m < 12.0
    assert f.width_m >= RULES[0].drive_m
    # A street 6 m from the front: the pad reaches the road, no separate driveway.
    (g,), _ = fc.plan_forecourts([site()], RULES, [own], road_south_of(14.0))
    assert g.drive is None and g.depth_m == pytest.approx(g.road_s)


def test_no_forecourt_without_a_street_or_through_a_building() -> None:
    own = box("own", -8.0, 20.0, 16.0, 12.0)
    out, failed = fc.plan_forecourts([site()], RULES, [own], lambda x, y: np.zeros_like(x) > 1)
    assert not out and "no carriageway" in failed[0][1]
    blocker = box("b", -3.0, 5.0, 6.0, 4.0)
    out, failed = fc.plan_forecourts([site()], RULES, [own, blocker], road_south_of(0.0))
    assert not out and "building" in failed[0][1]


def test_services_without_a_rule_are_skipped() -> None:
    out, failed = fc.plan_forecourts([site(service="barber")], RULES, [], road_south_of(0.0))
    assert out == [] and failed == []


def test_grading_runs_from_the_floor_towards_the_road_within_the_limit() -> None:
    own = box("own", -8.0, 20.0, 16.0, 12.0)
    (f,), _ = fc.plan_forecourts([site()], RULES, [own], road_south_of(0.0))
    z0, g = fc.forecourt_profile(100.0, 99.0, f.road_s)
    assert z0 == 100.0 and g == pytest.approx(-1.0 / f.road_s)
    _, steep = fc.forecourt_profile(100.0, 90.0, f.road_s)
    assert steep == pytest.approx(-fc.MAX_GRADE)
    # Grid nodes under the forecourt follow the line; others are left alone.
    spacing = 2.0
    h = np.full((40, 40), 95.0)
    origin = (-40.0, -20.0)
    n = fc.grade_nodes(h, spacing, origin, f, 100.0, 99.0, margin=0.0)
    assert n > 0
    r, c = int((10.0 - origin[1]) / spacing), int((0.0 - origin[0]) / spacing)
    assert h[r, c] == pytest.approx(100.0 - 10.0 / f.road_s, abs=1e-6)
    assert h[0, 0] == 95.0


def test_pumps_alone_fit_a_shallow_pad_and_keep_off_the_road() -> None:
    own = box("own", -8.0, 20.0, 16.0, 12.0)
    (f,), _ = fc.plan_forecourts([site(service="fuel_station")], RULES, [own], road_south_of(12.0))
    spots = fc.pump_spots(f, 2, road_south_of(12.0), [own], skip="own")
    assert len(spots) == 2
    ys = [y for _, y in spots]
    assert all(12.0 + fc.PUMP_GAP_M <= y <= 20.0 for y in ys)
    assert abs(spots[0][0] - spots[1][0]) > 2.0
    # No room at all: none.
    (g,), _ = fc.plan_forecourts([site(service="fuel_station")], RULES, [own], road_south_of(18.5))
    assert fc.pump_spots(g, 2, road_south_of(18.5), [own], skip="own") == []


def test_forecourts_are_deterministic() -> None:
    own = box("own", -8.0, 20.0, 16.0, 12.0)
    a, _ = fc.plan_forecourts([site()], RULES, [own], road_south_of(0.0))
    b, _ = fc.plan_forecourts([site()], RULES, [own], road_south_of(0.0))
    assert a[0].drive is not None and b[0].drive is not None
    assert np.array_equal(a[0].pad, b[0].pad) and np.array_equal(a[0].drive, b[0].drive)


def test_fuel_pick_without_room_for_a_canopy_gets_pumps_alone() -> None:
    from saearth.generate.business import CanopyRule, fuel_sites

    own = box("own", -8.0, 20.0, 16.0, 12.0)
    on = road_south_of(12.0)
    (court,), _ = fc.plan_forecourts([site(service="fuel_station")], RULES, [own], on)
    canopy = CanopyRule("fuel_station", "canopy_model", "pump_model", 2)
    # A 20 x 12 m canopy cannot stand in 8 m between the front and the road.
    from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

    road = RoadEdge(
        id="r",
        start="a",
        end="b",
        points=((-100.0, 6.0), (100.0, 6.0)),
        highway="residential",
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=12.0,
        width_source="tag",
        oneway=False,
        speed_kmh=40.0,
    )
    roads = RoadGraph((RoadNode("a", -100.0, 6.0), RoadNode("b", 100.0, 6.0)), (road,))
    pick = ("p1", 0.0, 20.5, 180.0, 14.5)
    size = (-10.0, 10.0, -6.0, 6.0)
    sites, failed = fuel_sites([pick], canopy, size, [own], roads)
    assert not sites and failed
    sites, failed = fuel_sites(
        [pick], canopy, size, [own], roads, forecourts={"p1": court}, on_carriage=on
    )
    (s,) = sites
    assert s.model is None and len(s.pumps) == 2 and not failed


def test_pumps_leave_the_door_walk_free_and_stand_out_from_the_wall() -> None:
    own = box("own", -8.0, 20.0, 16.0, 12.0)
    (f,), _ = fc.plan_forecourts([site(service="fuel_station")], RULES, [own], road_south_of(0.0))
    spots = fc.pump_spots(f, 2, road_south_of(0.0), [own], skip="own")
    assert len(spots) == 2
    for x, y in spots:
        # The door is at x = 0 on the wall at y = 20, facing south.
        assert abs(x) >= fc.DOOR_CLEAR_M + fc.PUMP_HALF_M - 1e-9
        assert 20.0 - y >= fc.PUMP_WALL_M - 1e-9
        assert bool(f.contains(np.array([x]), np.array([y]))[0])


def test_no_pumps_on_a_sidewalk_or_on_a_pad_too_narrow_for_the_door_walk() -> None:
    own = box("own", -8.0, 20.0, 16.0, 12.0)
    on = road_south_of(12.0)
    (f,), _ = fc.plan_forecourts([site(service="fuel_station")], RULES, [own], on)
    assert fc.pump_spots(f, 2, on, [own], skip="own")

    def sidewalk(x: Any, y: Any) -> Any:
        # A sidewalk along the kerb from y = 12 to y = 17.
        yy = np.asarray(y, dtype=np.float64)
        return (yy >= 12.0) & (yy <= 17.0)

    assert fc.pump_spots(f, 2, on, [own], skip="own", keep=sidewalk) == []
    # A pad only as wide as the driveway (the shop of spike 36's picture 8): the pumps
    # would flank the door, so none.
    narrow = fc.Forecourt(
        f.pick_id, f.service, f.origin, f.out, f.pad, f.drive, f.road_s, f.depth_m, 6.0, 6.0
    )
    assert fc.pump_spots(narrow, 2, on, [own], skip="own") == []


def test_canopy_stands_on_its_pad_or_not_at_all() -> None:
    own = box("own", -8.0, 20.0, 16.0, 12.0)
    on = road_south_of(0.0)
    (f,), _ = fc.plan_forecourts([site(service="fuel_station")], RULES, [own], on)
    found = fc.canopy_spot(f, (12.0, 7.0), 2, on, [own], keep=None)
    assert found is not None
    _centre, ring, pumps = found
    assert f.contains(ring[:, 0], ring[:, 1], fc.CANOPY_OVERHANG_M + 1e-6).all()
    assert len(pumps) == 2
    assert all(abs(x) >= fc.DOOR_CLEAR_M + fc.PUMP_HALF_M - 1e-9 for x, _ in pumps)
    # Wider than the pad: no canopy (the pumps alone are tried by the caller).
    assert fc.canopy_spot(f, (30.0, 7.0), 2, on, [own]) is None
    # Deterministic.
    again = fc.canopy_spot(f, (12.0, 7.0), 2, on, [own], keep=None)
    assert again is not None and np.array_equal(again[1], ring)


def test_walk_test_reads_sidewalks_and_door_walks() -> None:
    from types import SimpleNamespace

    from saearth.build.glue import forecourtglue

    assert forecourtglue.walk_test(None) is None
    scape = SimpleNamespace(
        sidewalk_lines=[(np.array([[-50.0, 13.0], [50.0, 13.0]]), 1.0)],
        keep_lines=[(np.array([[0.0, 20.0], [0.0, 12.0]]), 0.6)],
    )
    on = forecourtglue.walk_test(scape)
    assert on is not None
    got = on(np.array([10.0, 0.0, 5.0, 10.0]), np.array([13.5, 17.0, 17.0, 15.0]))
    # On the sidewalk, on the door walk, beside the door walk, between the two.
    assert got.tolist() == [True, True, False, False]


def test_pumps_go_to_one_side_when_a_walk_crosses_the_other() -> None:
    own = box("own", -8.0, 20.0, 16.0, 12.0)
    on = road_south_of(0.0)
    wide = [fc.ForecourtRule("fuel_station", depth_m=14.0, width_m=20.0, drive_m=7.0)]
    (f,), _ = fc.plan_forecourts([site(service="fuel_station")], wide, [own], on)
    assert f.width_m == 20.0

    def walk_west(x: Any, y: Any) -> Any:
        # A walk across the pad 2 to 4 m west of the door's line.
        xx = np.asarray(x, dtype=np.float64)
        return (xx > -4.0) & (xx < -2.0)

    spots = fc.pump_spots(f, 2, on, [own], skip="own", keep=walk_west)
    assert len(spots) == 2
    assert all(x >= fc.DOOR_CLEAR_M + fc.PUMP_HALF_M - 1e-9 for x, _ in spots)


SIDE = frozenset({"fuel_station"})


def test_a_shallow_front_puts_the_pumps_beside_the_building() -> None:
    # The street 4 m in front of a 16 m wide shop: no room for pumps in front, open
    # yards either side; the pad goes beside the shop, reaching the same street.
    own = box("own", -8.0, 20.0, 16.0, 12.0)
    on = road_south_of(16.0)
    (front,), _ = fc.plan_forecourts([site(service="fuel_station")], RULES, [own], on)
    assert front.door and min(front.depth_m, front.road_s) < fc.PUMP_FRONT_M
    (f,), failed = fc.plan_forecourts(
        [site(service="fuel_station")], RULES, [own], on, side_for=SIDE
    )
    assert not failed and not f.door
    assert min(f.depth_m, f.road_s) >= fc.PUMP_FRONT_M
    xs = f.pad[:, 0]
    assert xs.min() >= 8.0 + fc.CLEAR_M - 1e-6 or xs.max() <= -8.0 - fc.CLEAR_M + 1e-6
    assert f.pad[:, 1].min() == pytest.approx(16.0, abs=0.3)  # reaches the street
    spots = fc.pump_spots(f, 2, on, [own])
    assert len(spots) == 2
    assert all(bool(f.contains(np.array([x]), np.array([y]))[0]) for x, y in spots)
    # The row runs along the street (same y).
    assert spots[0][1] == pytest.approx(spots[1][1])
    # Services without pumps keep their shallow front pad.
    (g,), _ = fc.plan_forecourts([site()], RULES, [own], on, side_for=SIDE)
    assert g.door


def test_a_corner_shop_takes_its_pad_on_the_side_street() -> None:
    # Neighbours hard against both sides and the street 4 m in front; a side street
    # 20 m east of the shop's east wall.
    own = box("own", -8.0, 20.0, 16.0, 12.0)
    west = box("w", -30.0, 14.0, 21.0, 20.0)

    def on(x: Any, y: Any) -> Any:
        xx, yy = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
        return (yy < 16.0) | (xx > 28.0)

    (f,), failed = fc.plan_forecourts(
        [site(service="fuel_station")], RULES, [own, west], on, side_for=SIDE
    )
    assert not failed and not f.door
    assert f.out[0] == pytest.approx(1.0, abs=1e-6) or f.pad[:, 0].min() > 8.0
    assert fc.pump_spots(f, 2, on, [own, west])


def test_no_room_anywhere_is_dropped_with_the_reason() -> None:
    # A building between the shop and its street 20 m away, no street off the sides or
    # the back: a side pad would stand out by the street, not on the shop's lot.
    own = box("own", -8.0, 20.0, 16.0, 12.0)
    blocker = box("b", -3.0, 5.0, 6.0, 4.0)
    out, failed = fc.plan_forecourts(
        [site(service="fuel_station")],
        RULES,
        [own, blocker],
        road_south_of(0.0),
        reach=25.0,
        side_for=SIDE,
    )
    assert not out and "no side or back wall" in failed[0][1]
