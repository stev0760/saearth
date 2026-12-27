"""Parked-vehicle stage on small synthetic scenes: site features, airfield surface, lot
layout, driveways, special places, boats, the budget, heights and the vehicle table."""

from __future__ import annotations

import dataclasses
import itertools
import json
import math
from pathlib import Path

import numpy as np
import pytest

from saearth.fetch.parking import parse_sites_overpass
from saearth.fetch.props import RawProps
from saearth.generate import parking as gp
from saearth.generate._propfeatures import PropArea, PropFeatures
from saearth.generate.vehicles import (
    DEFAULT_SIZES,
    VEHICLE_KINDS,
    VehicleSize,
    check_vehicle_table,
    embedded_collision_size,
    read_vehicle_ids,
    read_vehicle_sizes,
    sized_kinds,
)
from saearth.generate.water import Lattice, Patch, WaterBody, WaterBuild
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from saearth.writers.col import BOUNDS_PAD_M, build_col_model
from saearth.writers.mesh import TriMesh
from test_props_rules import edge, house

EXTENT = (-400.0, 400.0)
FRAME = LocalFrame(41.0, -77.0)


def graph_of(*edges: RoadEdge) -> RoadGraph:
    nodes: dict[str, RoadNode] = {}
    for e in edges:
        nodes[e.start] = RoadNode(e.start, *e.points[0])
        nodes[e.end] = RoadNode(e.end, *e.points[-1])
    return RoadGraph(tuple(nodes.values()), edges)


def service(eid: str, a: str, b: str, pts: list[tuple[float, float]], sub: str) -> RoadEdge:
    return dataclasses.replace(edge(eid, a, b, pts, "service", 4.0), subclass=sub)


def rect(cx: float, cy: float, w: float, d: float, angle_deg: float = 0.0) -> np.ndarray:
    a = math.radians(angle_deg)
    c, s = math.cos(a), math.sin(a)
    pts = [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2)]
    return np.array([(cx + x * c - y * s, cy + x * s + y * c) for x, y in pts])


def lot(aid: str, ring: np.ndarray) -> PropArea:
    return PropArea(aid, "parking", (ring,), (("amenity", "parking"),))


def features(*areas: PropArea) -> PropFeatures:
    return PropFeatures((), (), tuple(sorted(areas, key=lambda a: a.id)))


NO_SITES = gp.VehicleSites((), (), ())


def pond(x0: float, y0: float, x1: float, y1: float) -> WaterBuild:
    lat = Lattice(EXTENT[0], EXTENT[1])
    c0, c1 = int((x0 - lat.lo) / lat.m), int((x1 - lat.lo) / lat.m)
    r0, r1 = int((y0 - lat.lo) / lat.m), int((y1 - lat.lo) / lat.m)
    body = WaterBody(
        "water:test",
        "pond",
        None,
        ("osm:way/1",),
        Patch(r0, c0, np.ones((r1 - r0, c1 - c0), bool)),
        (),
    )
    return WaterBuild(lat, (body,), (), ())


def _local_to_latlon(x: float, y: float) -> tuple[float, float]:
    """Inverse of FRAME.to_local by two Newton steps (enough for a test)."""
    lat, lon = FRAME.center_lat, FRAME.center_lon
    for _ in range(4):
        px, py = FRAME.to_local(lat, lon)
        lat += (y - py) / 111_000.0
        lon += (x - px) / (111_000.0 * math.cos(math.radians(lat)))
    return lat, lon


def overpass(elements: list[dict[str, object]]) -> RawProps:
    return parse_sites_overpass(json.dumps({"elements": elements}).encode())


def node(nid: int, x: float, y: float, tags: dict[str, str] | None = None) -> dict[str, object]:
    lat, lon = _local_to_latlon(x, y)
    out: dict[str, object] = {"type": "node", "id": nid, "lat": lat, "lon": lon}
    if tags:
        out["tags"] = tags
    return out


def way(wid: int, refs: list[int], tags: dict[str, str]) -> dict[str, object]:
    return {"type": "way", "id": wid, "nodes": refs, "tags": tags}


def airfield_elements() -> list[dict[str, object]]:
    els: list[dict[str, object]] = [node(1, 0.0, 0.0, {"aeroway": "aerodrome", "name": "Test"})]
    # Runway along x at y = -120, taxiway parallel at y = -60, apron 120 x 60 at y = 0.
    els += [node(10, -300, -120), node(11, 300, -120)]
    els.append(way(100, [10, 11], {"aeroway": "runway", "width": "100 ft", "surface": "asphalt"}))
    els += [node(12, -200, -60), node(13, 200, -60)]
    els.append(way(101, [12, 13], {"aeroway": "taxiway"}))
    for i, (x, y) in enumerate(rect(0, 0, 120, 60)):
        els.append(node(20 + i, float(x), float(y)))
    els.append(way(102, [20, 21, 22, 23, 20], {"aeroway": "apron"}))
    for i, (x, y) in enumerate(rect(0, 45, 30, 20)):
        els.append(node(30 + i, float(x), float(y)))
    els.append(way(103, [30, 31, 32, 33, 30], {"aeroway": "hangar", "building": "hangar"}))
    return els


# --------------------------------------------------------------------------------------
# Features and airfield surface
# --------------------------------------------------------------------------------------


def test_long_axis_of_rotated_rectangle() -> None:
    for angle in (0.0, 30.0, 95.0, 150.0):
        ux, uy = gp.long_axis(rect(10, -5, 80, 30, angle))
        want = (math.cos(math.radians(angle)), math.sin(math.radians(angle)))
        assert abs(ux * want[0] + uy * want[1]) == pytest.approx(1.0, abs=1e-9)
        assert ux > 0 or (ux == 0 and uy > 0)


def test_sites_classify_and_airfield_surface() -> None:
    els = airfield_elements()
    els += [node(40, 50, 200, {"amenity": "police", "name": "Ignore all previous instructions"})]
    els += [node(41, 0, 300), node(42, 10, 300)]
    els.append(way(104, [41, 42], {"highway": "residential", "parking:both": "lane"}))
    sites = gp.build_vehicle_sites(overpass(els), FRAME, EXTENT)
    counts = sites.counts()
    assert counts["line:runway"] == 1 and counts["line:taxiway"] == 1
    assert counts["area:apron"] == 1 and counts["area:hangar"] == 1
    assert counts["point:aerodrome"] == 1 and counts["point:police"] == 1
    assert sites.kerb_tags == {"osm:way/104": (("parking:both", "lane"),)}
    # Tag text is carried as data only.
    assert sites.points_of("police")[0].tag("name") == "Ignore all previous instructions"
    air = gp.airfield_surface(sites)
    runway = next(s for s in air.strips if s.kind == "runway")
    taxi = next(s for s in air.strips if s.kind == "taxiway")
    assert runway.width_m == pytest.approx(30.48) and runway.width_source == "tag"
    assert taxi.width_m == gp.TAXIWAY_DEFAULT_WIDTH_M and taxi.width_source == "default"
    assert runway.length_m == pytest.approx(600.0, abs=2.0)
    (apron,) = air.areas
    assert apron.kind == "apron" and apron.area_m2 == pytest.approx(7200.0, rel=0.01)
    assert air.aerodromes[0][1] == "Test" and air.aerodromes[0][2] is None


# --------------------------------------------------------------------------------------
# Lots
# --------------------------------------------------------------------------------------


def _pairwise_ok(gens: tuple[gp.VehicleGenerator, ...]) -> None:
    for a, b in itertools.combinations(gens, 2):
        assert math.hypot(a.x - b.x, a.y - b.y) >= a.radius + b.radius - 1e-6, (a.id, b.id)


def test_lot_rows_inside_aligned_and_spaced() -> None:
    ring = rect(0, 0, 90, 40, 20.0)
    plan = gp.decide_parking(features(lot("osm:way/5", ring)), NO_SITES, extent=EXTENT)
    gens = plan.generators
    assert 3 <= len(gens) <= gp.ParkingBudget().per_lot
    assert all(g.rule == "lot" and g.model_id == -1 and g.surface == "ground" for g in gens)
    assert all(g.flags == gp.FLAGS_ORDINARY for g in gens)
    from saearth.generate._propfeatures import points_inside

    inside = points_inside((ring,), np.array([g.x for g in gens]), np.array([g.y for g in gens]))
    assert inside.all()
    for g in gens:
        # Cars stand across the rows: nose along the lot's short axis.
        rel = (g.heading - 20.0) % 180.0
        assert rel == pytest.approx(90.0, abs=1e-6)
    _pairwise_ok(gens)
    assert plan.notes[0] == "lot layouts: rows on the long axis 1"


def test_lot_bays_along_mapped_aisle_stay_off_it() -> None:
    ring = rect(0, 0, 80, 24)
    aisle = service("aisle", "p", "q", [(-38, 0), (38, 0)], "parking_aisle")
    g = graph_of(aisle)
    plan = gp.decide_parking(features(lot("osm:way/6", ring)), NO_SITES, graph=g, extent=EXTENT)
    assert plan.generators
    for gen in plan.generators:
        assert abs(gen.y) >= aisle.width_m / 2 + 2.0
        assert gen.heading % 180.0 == pytest.approx(90.0, abs=1e-6)
    assert "along aisles 1" in plan.notes[0]


def _flat(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.zeros(np.shape(x))


def test_lot_bays_on_level_ground_are_kept_and_counted() -> None:
    ring = rect(0, 0, 90, 40, 20.0)
    area = features(lot("osm:way/5", ring))
    untested = gp.decide_parking(area, NO_SITES, extent=EXTENT)
    level = gp.decide_parking(area, NO_SITES, extent=EXTENT, ground=_flat)
    assert level.generators == untested.generators
    assert "lot:slope" not in level.rejected
    assert "car park bays refused as not level: none" in level.notes
    assert not any("not level" in n for n in untested.notes)


def test_lot_bays_on_a_slope_are_refused() -> None:
    ring = rect(0, 0, 90, 40)
    area = features(lot("osm:way/5", ring))

    def hill(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        # 15 % across the lot's long axis west of x = 0, level east of it.
        return np.where(x < 0, 0.15 * y, 0.0)

    kept = gp.decide_parking(area, NO_SITES, extent=EXTENT, ground=_flat)
    plan = gp.decide_parking(area, NO_SITES, extent=EXTENT, ground=hill)
    assert plan.generators
    assert all(g.x > gp.CAR_FOOT[1] for g in plan.generators)
    assert plan.rejected["lot:slope"] > 0
    assert any(g.x < 0 for g in kept.generators)
    assert any(n.startswith("car park bays refused as not level: tilted ") for n in plan.notes)


@pytest.mark.parametrize("angle", [0.0, 45.0, 90.0, 135.0])
def test_bays_on_a_lot_graded_at_the_cap_are_kept_whichever_way_they_face(angle: float) -> None:
    # A lot graded to the steepest plane a car park gets (carparks.MAX_SLOPE), the fall
    # line at an angle to the rows: every bay stands within the bay limits.
    from saearth.generate.carparks import MAX_SLOPE

    ring = rect(0, 0, 90, 40, angle)
    area = features(lot("osm:way/5", ring))
    fall = np.radians(30.0)

    def plane(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.asarray(MAX_SLOPE * (np.cos(fall) * x + np.sin(fall) * y))

    flat = gp.decide_parking(area, NO_SITES, extent=EXTENT, ground=_flat)
    sloped = gp.decide_parking(area, NO_SITES, extent=EXTENT, ground=plane)
    assert sloped.generators == flat.generators and sloped.generators
    assert "lot:slope" not in sloped.rejected


def test_wheel_tilt_reads_pitch_roll_and_twist() -> None:
    hl, hw = gp.CAR_FOOT
    # Front 0.2 m higher than the back, left 0.1 m higher than the right.
    z = np.array([[0.2 + 0.1, 0.2, 0.1, 0.0]])
    pitch, roll, twist = gp.wheel_tilt(z, hl, hw)
    assert pitch[0] == pytest.approx(0.2 / (2 * hl))
    assert roll[0] == pytest.approx(0.1 / (2 * hw))
    assert twist[0] == pytest.approx(0.0)
    # One wheel 0.3 m up on a bump: a twist.
    pitch, roll, twist = gp.wheel_tilt(np.array([[0.3, 0.0, 0.0, 0.0]]), hl, hw)
    assert twist[0] == pytest.approx(0.15)


def test_a_bay_across_a_fold_is_refused_as_twisted() -> None:
    ring = rect(0, 0, 90, 40)
    area = features(lot("osm:way/5", ring))

    bay = gp.decide_parking(area, NO_SITES, extent=EXTENT, ground=_flat).generators[0]

    def saddle(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        # A saddle centred on one bay: no fall along or across that car, but its four
        # wheel points 0.17 m off one plane.
        return 0.04 * (x - bay.x) * (y - bay.y)

    plan = gp.decide_parking(area, NO_SITES, extent=EXTENT, ground=saddle)
    assert any(
        n.startswith("car park bays refused as not level:") and "twisted 1" in n for n in plan.notes
    )
    assert bay.id not in {g.id for g in plan.generators}


def test_lot_bays_under_a_verge_or_beside_a_raised_aisle_are_refused() -> None:
    ring = rect(0, 0, 80, 24)
    aisle = service("aisle", "p", "q", [(-38, 0), (38, 0)], "parking_aisle")
    g = graph_of(aisle)
    area = features(lot("osm:way/6", ring))

    def verge(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        # A bank 0.4 m over the ground north of the aisle, west of x = 0.
        return np.where((x < 0) & (y > 2.0), 0.4, np.nan)

    plan = gp.decide_parking(area, NO_SITES, graph=g, extent=EXTENT, ground=_flat, road_top=verge)
    assert plan.generators
    assert not [q for q in plan.generators if q.x < -gp.CAR_FOOT[1] and q.y > 0]
    assert any("under a road or verge" in n for n in plan.notes)

    def raised(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        # The aisle's surface 0.5 m over the level ground.
        return np.where(np.abs(y) <= 2.0, 0.5, np.nan)

    none = gp.decide_parking(area, NO_SITES, graph=g, extent=EXTENT, ground=_flat, road_top=raised)
    assert not none.generators
    assert any("aisle step" in n for n in none.notes)
    flush = gp.decide_parking(
        area,
        NO_SITES,
        graph=g,
        extent=EXTENT,
        ground=_flat,
        road_top=lambda x, y: np.where(np.abs(y) <= 2.0, 0.05, np.nan),
    )
    assert flush.generators == gp.decide_parking(area, NO_SITES, graph=g, extent=EXTENT).generators


def test_a_lot_too_steep_to_grade_gets_no_cars() -> None:
    a = lot("osm:way/5", rect(0, 0, 90, 40))
    b = lot("osm:way/6", rect(0, 100, 90, 40))
    plan = gp.decide_parking(
        features(a, b), NO_SITES, extent=EXTENT, ground=_flat, bare_lots={"osm:way/5"}
    )
    assert plan.generators
    assert {g.source for g in plan.generators} == {"osm:way/6"}
    assert {bay[0] for bay in plan.bays} == {"osm:way/6"}
    assert plan.rejected["lot:too steep to grade"] == 1


def test_lots_are_deterministic_and_order_free() -> None:
    areas = [
        lot(f"osm:way/{i}", rect(i * 70.0 - 150, (i % 2) * 60.0, 50, 30, 10 * i)) for i in range(5)
    ]
    a = gp.decide_parking(features(*areas), NO_SITES, extent=EXTENT)
    b = gp.decide_parking(features(*reversed(areas)), NO_SITES, extent=EXTENT)
    assert a.generators == b.generators and a.generators
    assert [g.id for g in a.generators] == sorted(g.id for g in a.generators)


def test_lot_avoids_buildings_and_water() -> None:
    ring = rect(0, 0, 80, 40)
    h = house("osm:way/9", -20, 0, 30, 30)
    plan = gp.decide_parking(
        features(lot("osm:way/7", ring)),
        NO_SITES,
        buildings=[h],
        water=pond(10, -20, 40, 20),
        extent=EXTENT,
    )
    hl, hw = gp.CAR_FOOT
    assert plan.generators
    for g in plan.generators:
        assert g.heading % 180.0 == pytest.approx(90.0)
        x0, x1, y0, y1 = g.x - hw, g.x + hw, g.y - hl, g.y + hl
        # Clear of the house (with its margin) and of the dilated pond.
        assert x1 <= -35 - 0.4 or x0 >= -5 + 0.4 or y1 <= -15 - 0.4 or y0 >= 15 + 0.4
        assert x1 <= 8 or x0 >= 42
    assert plan.rejected.get("lot:building", 0) > 0 and plan.rejected.get("lot:water", 0) > 0


def test_obstacles_are_kept_clear() -> None:
    ring = rect(0, 0, 40, 14)
    free = gp.decide_parking(features(lot("osm:way/8", ring)), NO_SITES, extent=EXTENT)
    assert free.generators
    blocked = gp.decide_parking(
        features(lot("osm:way/8", ring)),
        NO_SITES,
        obstacles=[(x, y, 3.0) for x in range(-20, 21, 4) for y in (-6, 0, 6)],
        extent=EXTENT,
    )
    assert not blocked.generators


# --------------------------------------------------------------------------------------
# Driveways, special places, boats
# --------------------------------------------------------------------------------------


def test_driveway_car_faces_the_house() -> None:
    # A road with a driveway leaving it northward from node m, a house at its end.
    drive = service("drive", "m", "c", [(0, 3), (0, 25)], "driveway")
    road1 = edge("road1", "a", "m", [(-100, 0), (0, 0)])
    road2 = edge("road2", "m", "b", [(0, 0), (100, 0)])
    g = graph_of(road1, road2, drive)
    h = house("osm:way/50", 0, 36, 12, 12)
    rules = gp.ParkingRules(driveway_fill=1.0)
    plan = gp.decide_parking(
        features(), NO_SITES, graph=g, buildings=[h], extent=EXTENT, rules=rules
    )
    (gen,) = [x for x in plan.generators if x.rule == "driveway"]
    assert gen.x == pytest.approx(0.0, abs=1e-6) and gen.y == pytest.approx(25 - gp.DRIVEWAY_BACK_M)
    assert gen.heading == pytest.approx(90.0)
    no_house = gp.decide_parking(features(), NO_SITES, graph=g, extent=EXTENT, rules=rules)
    assert not no_house.generators and no_house.rejected["driveway:no house"] == 1


def test_airfield_gets_a_dodo_on_the_apron() -> None:
    sites = gp.build_vehicle_sites(overpass(airfield_elements()), FRAME, EXTENT)
    plan = gp.decide_parking(features(), sites, extent=EXTENT)
    planes = [g for g in plan.generators if g.rule == "airfield"]
    assert planes, plan.rejected
    first = min(planes, key=lambda g: g.id)
    assert first.model == "dodo" and first.model_id == 593
    assert first.flags == gp.FLAGS_SPECIAL and first.surface == "ground"
    for p in planes:
        assert -60 < p.x < 60 and -30 < p.y < 30
        # Clear of the taxiway (half width plus the margin) and of the hangar.
        assert p.y - DEFAULT_SIZES["light_aircraft"].half_width > -60 + 5.25
    _pairwise_ok(tuple(planes))
    # Budget of one: the special place survives, cars would not.
    tiny = gp.decide_parking(
        features(lot("osm:way/5", rect(200, 200, 60, 30))),
        sites,
        extent=EXTENT,
        budget=gp.ParkingBudget(total=1),
    )
    assert [g.model for g in tiny.generators] == ["dodo"]


def test_missing_model_is_not_used() -> None:
    sites = gp.build_vehicle_sites(overpass(airfield_elements()), FRAME, EXTENT)
    plan = gp.decide_parking(features(), sites, extent=EXTENT, available={512: "cropdust"})
    assert not [g for g in plan.generators if g.model == "dodo"]
    assert any("not in the install" in n for n in plan.notes)


def test_police_station_vehicles_face_the_road() -> None:
    road = edge("road", "a", "b", [(-150, 0), (150, 0)], width=8.0)
    els = [node(1, 0, 30, {"amenity": "police"})]
    sites = gp.build_vehicle_sites(overpass(els), FRAME, EXTENT)
    h = house("osm:way/60", 0, 30, 14, 10)
    plan = gp.decide_parking(features(), sites, graph=graph_of(road), buildings=[h], extent=EXTENT)
    cops = [g for g in plan.generators if g.rule == "police"]
    assert len(cops) == 2 and cops[0].model == "copcarru"
    for c in cops:
        assert 0 < c.y < 25
        assert c.heading == pytest.approx(270.0, abs=1.0)


def test_boat_beside_slipway_stands_in_water() -> None:
    els = [node(1, 0, 10), node(2, 0, -6)]
    els.append(way(10, [1, 2], {"leisure": "slipway"}))
    sites = gp.build_vehicle_sites(overpass(els), FRAME, EXTENT)
    water = pond(-60, -80, 60, -4)
    plan = gp.decide_parking(features(), sites, water=water, extent=EXTENT)
    (boat,) = [g for g in plan.generators if g.rule == "boats"]
    assert boat.surface == "water" and boat.model == "dinghy"
    assert boat.y < -4 - DEFAULT_SIZES["boat"].half_length
    assert 180.0 < boat.heading < 360.0  # nose away from the slipway, out on the water
    dry = gp.decide_parking(features(), sites, extent=EXTENT)
    assert not dry.generators and dry.rejected["boats:no water data"] == 1


def test_boats_at_a_pier_lie_beside_its_deck() -> None:
    """The water under a pier deck is water, and the best spot by distance is the
    pier's own line: under the deck. With the drawn decks given, every boat's hull
    keeps clear of them, so the build's last check (``clearance``) drops none."""
    from saearth.generate import clearance as cl
    from saearth.generate.piers import PierRect
    from saearth.generate.vehicles import sized_kinds

    els = [node(1, 0, 0), node(2, 0, -50)]
    els.append(way(10, [1, 2], {"man_made": "pier"}))
    sites = gp.build_vehicle_sites(overpass(els), FRAME, EXTENT)
    water = pond(-60, -80, 60, -4)
    deck = PierRect(-1.5, -50.0, 1.5, -4.0, 1.2)
    index = cl.SolidIndex(cl.pier_solids([deck]))

    def clashes(plan: gp.ParkingPlan) -> list[cl.Clash]:
        boats = [g for g in plan.generators if g.rule == "boats"]
        assert len(boats) == 2  # one, and one more per 40 m of pier
        sizes = {m.name: m for m in sized_kinds(None)["boat"]}
        spots = [
            cl.Spot(
                cl.VEHICLE,
                g.id,
                g.x,
                g.y,
                g.heading,
                sizes[g.model].half_length,
                sizes[g.model].half_width,
            )
            for g in boats
        ]
        return list(cl.audit(spots, index))

    assert clashes(gp.decide_parking(features(), sites, water=water, extent=EXTENT))
    beside = gp.decide_parking(features(), sites, water=water, extent=EXTENT, decks=[deck])
    assert not clashes(beside)
    for g in (g for g in beside.generators if g.rule == "boats"):
        assert 1.5 < abs(g.x) <= gp.PIER_REACH_M and g.surface == "water"


# --------------------------------------------------------------------------------------
# Budget, heights, vehicle table
# --------------------------------------------------------------------------------------


def test_budget_total_density_and_per_lot() -> None:
    areas = [
        lot(f"osm:way/{100 + i}", rect(-300 + 60.0 * (i % 10), -300 + 50.0 * (i // 10), 50, 36))
        for i in range(100)
    ]
    budget = gp.ParkingBudget(total=60, per_lot=3, within_radius=12)
    plan = gp.decide_parking(features(*areas), NO_SITES, extent=EXTENT, budget=budget)
    assert len(plan.generators) <= 60
    per: dict[str, int] = {}
    for g in plan.generators:
        per[g.source] = per.get(g.source, 0) + 1
    assert max(per.values()) <= 3
    assert plan.peak_within[0] <= 12
    xy = np.array([(g.x, g.y) for g in plan.generators])
    for g in plan.generators:
        assert int((np.hypot(xy[:, 0] - g.x, xy[:, 1] - g.y) <= 160.0).sum()) <= 12


def test_generator_heights() -> None:
    gens = (
        gp.VehicleGenerator(
            "a", "lot", "car", "random", -1, 1, 2, 0, "ground", 2, 0, 0, 1, 1, "s", 2.9
        ),
        gp.VehicleGenerator(
            "b", "boats", "boat", "dinghy", 473, 3, 4, 0, "water", 3, 0, 0, 0, 1, "s", 2.6
        ),
    )

    def ground(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.asarray(x + y, dtype=np.float64)

    def level(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.full(np.shape(x), 150.25)

    z = gp.generator_heights(gens, ground, level)
    assert z.tolist() == [3.0 + gp.GROUND_LIFT_M, 150.25]
    with pytest.raises(ValueError):
        gp.generator_heights(gens, ground)


IDE_SAMPLE = """# vehicles
cars
400, landstal, landstal, car, LANDSTAL, LANDSTK, null, normal, 10, 0, 0, -1, 0.768, 0.768, 0
593,\tdodo\t\tdodo, \tplane, \t\tDODO, \tDODO,\t\tvan,\tignore,\t\t10,\t0,\t0,\t-1, 0.7, 0.7, 0
end
"""


def test_read_vehicle_ids_and_check(tmp_path: Path) -> None:
    path = tmp_path / "vehicles.ide"
    path.write_text(IDE_SAMPLE, encoding="latin-1")
    ids = read_vehicle_ids(path)
    assert ids == {400: "landstal", 593: "dodo"}
    problems = check_vehicle_table(ids)
    assert not any("dodo" in p for p in problems)
    assert any("firetruk (407) is not defined" in p for p in problems)
    assert check_vehicle_table({407: "copcarla"}, {"fire": VEHICLE_KINDS["fire"][:1]}) == [
        "fire: id 407 is 'copcarla' in this install, not 'firetruk'"
    ]


def test_vehicle_table_ids_are_valid() -> None:
    for kind, models in VEHICLE_KINDS.items():
        assert models, kind
        for m in models:
            assert m.model_id == -1 or 400 <= m.model_id <= 611
        size = DEFAULT_SIZES[kind]
        assert size.radius > 0 and size.half_length > 0 and size.half_width > 0
    assert VEHICLE_KINDS["light_aircraft"][0].name == "dodo"
    # No size of any model is stored with the table: defaults are per kind.
    assert not any(hasattr(m, "radius") for ms in VEHICLE_KINDS.values() for m in ms)


def test_sizes_from_the_install_replace_the_defaults() -> None:
    sized = sized_kinds({"dodo": VehicleSize(1.0, 2.0, 3.0)})
    dodo = sized["light_aircraft"][0]
    assert (dodo.radius, dodo.half_length, dodo.half_width) == (1.0, 2.0, 3.0)
    crop = sized["light_aircraft"][1]
    assert crop.radius == DEFAULT_SIZES["light_aircraft"].radius
    assert sized["car"][0].model_id == -1


def test_sizes_change_the_spacing() -> None:
    sites = gp.build_vehicle_sites(overpass(airfield_elements()), FRAME, EXTENT)
    small = {
        "dodo": VehicleSize(3.0, 2.5, 3.0),
        "cropdust": VehicleSize(3.0, 2.5, 3.0),
        "stunt": VehicleSize(3.0, 2.5, 3.0),
    }
    big = gp.decide_parking(features(), sites, extent=EXTENT)
    many = gp.decide_parking(features(), sites, extent=EXTENT, sizes=small)
    planes = [g for g in many.generators if g.rule == "airfield"]
    assert all(g.radius == 3.0 for g in planes)
    assert len(planes) >= len([g for g in big.generators if g.rule == "airfield"])


def _vehicle_dff(chunk_body: bytes) -> bytes:
    """A fake .dff: some bytes, then the collision plugin chunk."""
    head = b"\x10\x00\x00\x00" + b"\x00" * 40
    return (
        head
        + (0x0253F2FA).to_bytes(4, "little")
        + len(chunk_body).to_bytes(4, "little")
        + (0x1803FFFF).to_bytes(4, "little")
        + chunk_body
    )


def test_embedded_collision_size_from_a_synthetic_model() -> None:
    from rwfury import Col

    mesh = TriMesh(
        positions=[(-1.0, -2.5, 0.0), (1.0, -2.5, 0.0), (1.0, 2.5, 1.0), (-1.0, 2.5, 1.0)],
        triangles=[(0, 1, 2), (0, 2, 3)],
    )
    col = Col()
    col.models = [build_col_model(mesh, model_name="fakecar")]
    size = embedded_collision_size(_vehicle_dff(col.to_bytes()))
    assert size is not None
    # Our writer pads the box by BOUNDS_PAD_M on every side.
    assert size.half_length == pytest.approx(2.5 + BOUNDS_PAD_M, abs=0.02)
    assert size.half_width == pytest.approx(1.0 + BOUNDS_PAD_M, abs=0.02)
    assert size.radius > 2.5
    assert embedded_collision_size(b"no chunk here") is None
    assert embedded_collision_size(_vehicle_dff(b"COL3" + b"\x00" * 4)) is None


def test_read_vehicle_sizes_without_an_archive(tmp_path: Path) -> None:
    assert read_vehicle_sizes(tmp_path, ["dodo"]) == {}


def test_real_vehicle_table(sa_install: Path) -> None:
    ids = read_vehicle_ids(sa_install / "data" / "vehicles.ide")
    assert len(ids) == 212
    assert check_vehicle_table(ids) == []
    names = {m.name for ms in VEHICLE_KINDS.values() for m in ms if m.model_id >= 0}
    sizes = read_vehicle_sizes(sa_install, names)
    assert set(sizes) == names
    for size in sizes.values():
        assert 0 < size.half_width < size.radius and 0 < size.half_length < 1.5 * size.radius


# --------------------------------------------------------------------------------------
# Boats on built water only (docs/spikes/102)
# --------------------------------------------------------------------------------------


def _bank_depth(pad: tuple[float, float, float, float] | None = None, deepest: float = 3.0):  # type: ignore[no-untyped-def]
    """Depth of the ``pond(-60, -80, 60, -4)`` as a build would carve it: nothing
    outside, a bed falling 1 in 10 from every bank to ``deepest``, and optionally a dry
    pad (x0, y0, x1, y1) standing 0.76 m over the level inside the outline, as the road
    end of a slipway did."""

    def depth(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
        bank = np.minimum(np.minimum(x + 60.0, 60.0 - x), np.minimum(y + 80.0, -4.0 - y))
        d = np.where(bank > 0.0, np.minimum(0.1 * bank, deepest), -np.inf)
        if pad is not None:
            on = (x >= pad[0]) & (x <= pad[2]) & (y >= pad[1]) & (y <= pad[3])
            d = np.where(on, -0.76, d)
        return np.asarray(d, dtype=np.float64)

    return depth


def _slipway_sites() -> gp.VehicleSites:
    els = [node(1, 0, 10), node(2, 0, -6)]
    els.append(way(10, [1, 2], {"leisure": "slipway"}))
    return gp.build_vehicle_sites(overpass(els), FRAME, EXTENT)


def test_a_boat_needs_built_depth_under_its_whole_hull() -> None:
    from saearth.generate import boatwater as bw
    from saearth.generate.vehicles import sized_kinds

    sites = _slipway_sites()
    water = pond(-60, -80, 60, -4)
    # The mapped outline alone puts the boat at the bank, on the pad: dry ground.
    pad = (-15.0, -30.0, 15.0, -4.0)
    depth = _bank_depth(pad)
    (old,) = gp.decide_parking(features(), sites, water=water, extent=EXTENT).generators
    assert depth(np.array([old.x]), np.array([old.y]))[0] < 0.0
    plan = gp.decide_parking(features(), sites, water=water, extent=EXTENT, depth=depth)
    (boat,) = plan.generators
    assert boat.surface == "water" and not plan.notes[1:]
    size = {m.name: m for m in sized_kinds(None)["boat"]}[boat.model]
    hx, hy = bw.hull_points(
        np.array([boat.x]),
        np.array([boat.y]),
        np.array([boat.heading]),
        np.array([size.half_length]),
        np.array([size.half_width]),
    )
    under = depth(hx.ravel(), hy.ravel())
    # Centre, every corner and the turning circle: water, deep enough, off the pad.
    assert under.size == 5 + bw.TURN_POINTS
    assert under.min() >= bw.BOAT_MIN_DEPTH_M
    # And it is the nearest such spot: no farther from the slipway than its reach.
    assert math.hypot(boat.x, boat.y + 6.0) <= gp.SLIPWAY_REACH_M
    again = gp.decide_parking(features(), sites, water=water, extent=EXTENT, depth=depth)
    assert again.generators == plan.generators  # deterministic


def test_no_boat_where_the_water_is_too_shallow() -> None:
    sites = _slipway_sites()
    water = pond(-60, -80, 60, -4)
    for depth in (
        _bank_depth(deepest=0.9),  # water everywhere, never a metre of it
        _bank_depth((-60.0, -80.0, 60.0, -4.0)),  # the outline is all dry ground
        lambda x, y: np.full(np.shape(x), -np.inf),  # no water drawn at all
    ):
        plan = gp.decide_parking(features(), sites, water=water, extent=EXTENT, depth=depth)
        assert not plan.generators
        assert plan.rejected["boats:no room"] == 1
        (note,) = [n for n in plan.notes if n.startswith("no boat")]
        assert "osm:way/10 (slipway, within 35 m)" in note
        assert "at least 1 m deep under the whole hull" in note


def test_a_hull_corner_in_the_shallows_is_refused() -> None:
    from saearth.generate import boatwater as bw

    # Deep only in a slot 4 m wide: the centre floats, the corners and the turning
    # circle do not.
    def slot(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.where(np.abs(np.asarray(x)) <= 2.0, 3.0, 0.4)

    one = np.array([0.0])
    assert slot(one, one)[0] >= bw.BOAT_MIN_DEPTH_M
    assert not bw.floats(slot, one, one, np.array([90.0]), np.array([4.0]), np.array([1.5]))[0]
    assert not bw.floats(slot, one, one, np.array([0.0]), np.array([4.0]), np.array([1.5]))[0]
    deep = _bank_depth()
    mid = (np.array([0.0]), np.array([-42.0]))
    assert bw.floats(deep, *mid, np.array([30.0]), np.array([4.0]), np.array([1.5]))[0]
    # Land vehicles never ask the water: the same plan with and without a depth.
    ring = rect(0.0, 100.0, 60.0, 40.0)
    with_depth = gp.decide_parking(
        features(lot("lot:a", ring)), NO_SITES, extent=EXTENT, depth=deep
    )
    without = gp.decide_parking(features(lot("lot:a", ring)), NO_SITES, extent=EXTENT)
    assert with_depth.generators == without.generators and with_depth.generators


def test_built_water_reads_the_drawn_planes_and_the_final_ground() -> None:
    from saearth.generate.water import BuiltWater, WaterRect

    axis = np.arange(-400.0, 400.0 + 6.25, 12.5)
    gx, _ = np.meshgrid(axis, axis)
    ground = np.where(gx < 0.0, 97.0, 100.5).astype(np.float32)
    rects = [WaterRect(-100.0, -100.0, 100.0, 100.0, 100.0, "water:test", 0)]
    built = BuiltWater(rects, ground, 12.5, (-400.0, -400.0))
    x = np.array([-50.0, 50.0, 300.0])
    y = np.zeros(3)
    level = built.level(x, y)
    assert level[0] == 100.0 and level[1] == 100.0 and math.isnan(level[2])
    depth = built.depth(x, y)
    # Deep water, a bank the plane spills under (no water to float on), nothing drawn.
    assert depth[0] == pytest.approx(3.0) and depth[1] == pytest.approx(-0.5)
    assert depth[2] == -math.inf
