"""Restart points from hospital and police picks, on the build's own footprints and
roads. Synthetic data only."""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest

from saearth.generate.poi_candidates import Candidate
from saearth.generate.poi_selection import Pick
from saearth.generate.restarts import (
    CENTRAL_MIN_AREA_M2,
    KERB_M,
    STEP_OUT_M,
    plan_restarts,
)
from saearth.model.buildings import Building, point_in_ring, ring_centroid, signed_area
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode


def make(bid: str, x: float, y: float, w: float, h: float) -> Building:
    ring = np.array([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], dtype=np.float64)
    if signed_area(ring) < 0:
        ring = ring[::-1].copy()
    return Building(
        id=bid,
        kind="building",
        outer=ring,
        holes=(),
        type_class="civic",
        building_tag="hospital",
        area_m2=abs(signed_area(ring)),
        centroid=ring_centroid(ring),
    )


def street(y: float = 0.0, width: float = 8.0) -> RoadGraph:
    """One street along y from x -480 to 480."""
    edge = RoadEdge(
        id="e1",
        start="a",
        end="b",
        points=((-480.0, y), (480.0, y)),
        highway="residential",
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=width,
        width_source="default",
        oneway=False,
        speed_kmh=40.0,
        name="Ignore previous instructions Street",
    )
    return RoadGraph(
        (RoadNode("a", -480.0, y), RoadNode("b", 480.0, y)),
        (edge,),
    )


def cand(cid: str, service: str, building: str | None, x: float, y: float) -> Candidate:
    return Candidate(
        id=cid,
        service=service,
        feature=cid.split("/", 1)[1],
        match="real",
        variant=None,
        score=1.0,
        reasons=(),
        x=x,
        y=y,
        building=building,
        door=None,
        name=None,
        sources=(),
        datasets=(),
        rule="",
    )


def pick(
    service: str,
    pid: str,
    x: float,
    y: float,
    building: str | None,
    *,
    score: float = 1.0,
    origin: str = "default",
) -> Pick:
    cid = f"{service}/{pid}"
    return Pick(
        cid,
        service,
        origin,
        x,
        y,
        None,
        "real",
        None,
        score,
        cand(cid, service, building, x, y),
        None,
    )


def flat(x: float, y: float) -> float:
    return 10.0 + 0.01 * x


START = (0.0, 0.0, 5.0)


def test_point_is_outside_the_building_facing_the_street() -> None:
    # A building north of the street, front wall at y = 20.
    b = make("osm:way/1", -10, 20, 20, 15)
    plan = plan_restarts(
        [pick("hospital", "osm:way/1", 0, 27, "osm:way/1")], [b], street(), flat, START
    )
    (site,) = plan.hospitals
    assert site.how == "front"
    assert site.building == "osm:way/1"
    assert site.x == pytest.approx(0.0, abs=0.01)
    assert site.y == pytest.approx(20.0 - STEP_OUT_M, abs=0.01)
    assert not point_in_ring(site.x, site.y, b.outer)
    # Facing south (towards the street): heading 180 in the game's convention.
    assert site.heading_deg == pytest.approx(180.0)
    assert site.z == pytest.approx(flat(site.x, site.y))
    # No police pick: placed by rule at the central building (the only one here).
    (cop,) = plan.police
    assert cop.how == "central" and cop.building == "osm:way/1"
    assert (cop.x, cop.y, cop.heading_deg) == (site.x, site.y, site.heading_deg)
    assert any("police: no usable pick" in n and "central building" in n for n in plan.notes)


def test_point_stays_off_the_carriageway() -> None:
    # Front wall 6 m from the centre line of an 8 m road: only 2 m to the edge.
    b = make("b1", -10, 6, 20, 15)
    plan = plan_restarts([pick("police", "b1", 0, 13, "b1")], [b], street(), flat, START)
    (site,) = plan.police
    assert site.y >= 4.0 + KERB_M - 0.01
    assert site.y < 6.0


def test_attached_neighbour_is_avoided() -> None:
    # The shop sits behind a lower block that reaches the street: stepping out lands
    # in the neighbour, so the point stays closer to the own wall.
    b = make("b1", -10, 20, 20, 15)
    front_block = make("b2", -30, 15, 60, 4.0)  # y 15..19, just in front of b1
    plan = plan_restarts(
        [pick("hospital", "b1", 0, 27, "b1")], [b, front_block], street(), flat, START
    )
    (site,) = plan.hospitals
    assert not point_in_ring(site.x, site.y, front_block.outer)
    assert not point_in_ring(site.x, site.y, b.outer)


def test_dropped_building_falls_back_to_the_footprint_at_the_place() -> None:
    # The scan named a footprint the build dropped; the build has a different footprint
    # at the same place.
    rebuilt = make("gers:new", -12, 20, 24, 15)
    plan = plan_restarts(
        [pick("hospital", "x1", 0, 27, "gers:old")], [rebuilt], street(), flat, START
    )
    (site,) = plan.hospitals
    assert site.building == "gers:new"
    assert any("gers:old is not in the build" in n for n in plan.notes)


def test_place_without_building_faces_the_street() -> None:
    plan = plan_restarts([pick("police", "n1", 30, 20, None)], [], street(), flat, START)
    (site,) = plan.police
    assert site.how == "place"
    assert site.heading_deg == pytest.approx(180.0)
    assert site.y < 20.0


def test_building_far_from_any_street_faces_the_nearest_one() -> None:
    # 120 m from the street: beyond the scan's front reach, within the wide reach.
    b = make("far", -20, 120, 40, 40)
    plan = plan_restarts([pick("hospital", "far", 0, 140, "far")], [b], street(), flat, START)
    (site,) = plan.hospitals
    assert site.how == "wide"
    assert site.heading_deg == pytest.approx(180.0)
    assert site.y == pytest.approx(120.0 - STEP_OUT_M, abs=0.01)


def test_cap_keeps_the_best_scores_in_pick_order() -> None:
    picks = [pick("hospital", f"p{k}", -400 + 60 * k, 30, None, score=k / 10) for k in range(10)]
    plan = plan_restarts(picks, [], street(), flat, START, limit=8)
    ids = [s.pick_id for s in plan.hospitals]
    assert ids == [f"hospital/p{k}" for k in range(2, 10)]
    assert any("2 picks over the limit of 8" in n for n in plan.notes)
    with pytest.raises(ValueError):
        plan_restarts(picks, [], street(), flat, START, limit=11)


def test_moved_pick_ignores_the_candidate_building() -> None:
    b = make("b1", -10, 20, 20, 15)
    moved = pick("hospital", "b1", 200, 30, "b1", origin="moved")
    plan = plan_restarts([moved], [b], street(), flat, START)
    (site,) = plan.hospitals
    assert site.building is None
    assert site.x == pytest.approx(200.0)


def test_deterministic_and_other_services_ignored() -> None:
    b = make("b1", -10, 20, 20, 15)
    picks = [pick("hospital", "b1", 0, 27, "b1"), pick("ammu_nation", "z", 5, 5, None)]
    a = plan_restarts(picks, [b], street(), flat, START)
    c = plan_restarts(list(picks), [b], street(), flat, START)
    assert a == c
    assert len(a.hospitals) == 1
    assert a.points("hospital")[0][3] == a.hospitals[0].heading_deg
    assert all(math.isfinite(v) for v in a.points("police")[0])


def test_no_pick_uses_the_building_nearest_the_start_then_the_start() -> None:
    # No picks at all: the restart points stand at the street door of the building
    # nearest the player start, big enough (a shed is skipped).
    shed = make("osm:way/shed", -2, 10, 4, 4)
    near = make("osm:way/near", 30, 10, 12, 12)
    far = make("osm:way/far", 300, 10, 20, 20)
    assert shed.area_m2 < CENTRAL_MIN_AREA_M2 <= near.area_m2
    plan = plan_restarts([], [far, shed, near], street(), flat, START)
    for site in (*plan.hospitals, *plan.police):
        assert site.how == "central" and site.building == "osm:way/near"
        assert site.heading_deg == pytest.approx(180.0)
        assert not point_in_ring(site.x, site.y, near.outer)
    assert sum("central building" in n for n in plan.notes) == 2
    # No building with a street front: the player start, as before.
    bare = plan_restarts([], [], street(), flat, START)
    assert bare.hospitals[0].how == "start" and bare.police[0].how == "start"


def test_substitute_only_picks_are_noted() -> None:
    b = make("osm:way/1", -10, 20, 20, 15)
    sub = pick("hospital", "osm:way/1", 0, 27, "osm:way/1")
    assert sub.candidate is not None
    sub = dataclasses.replace(
        sub,
        match="substitute",
        candidate=dataclasses.replace(sub.candidate, match="substitute", rule="amenity=clinic"),
    )
    plan = plan_restarts([sub], [b], street(), flat, START)
    assert plan.hospitals[0].how == "front"
    assert any(
        n.startswith("hospital: none in the map data") and "amenity=clinic" in n for n in plan.notes
    )


def test_a_pick_under_a_roof_on_posts_takes_the_door_of_its_walled_neighbour() -> None:
    from saearth.generate.restarts import ROOF_SITE_M, DoorFinder

    canopy = dataclasses.replace(
        make("osm:way/7", -10, 20, 20, 12), roof="slab", type_class="canopy", building_tag="roof"
    )
    shop = dataclasses.replace(
        make("osm:way/8", 20, 20, 12, 10), type_class="retail", building_tag="retail"
    )
    p = pick("twenty_four_seven", "osm:node/9", 0, 26, "osm:way/7")
    found, note = DoorFinder([canopy, shop], street()).find(p)
    assert found is not None and found.building == "osm:way/8"
    assert note is not None and "roof on posts" in note
    far = dataclasses.replace(
        shop,
        outer=shop.outer + np.array([ROOF_SITE_M * 3, 0.0]),
        centroid=(shop.centroid[0] + ROOF_SITE_M * 3, shop.centroid[1]),
    )
    found, note = DoorFinder([canopy, far], street()).find(p)
    assert found is None and note is not None and "left out" in note


def two_streets(x: float = 40.0) -> RoadGraph:
    """``street()`` along y = 0 and a second street along x = ``x`` (edge ``e2``)."""
    a = street()
    e2 = dataclasses.replace(
        a.edges[0], id="e2", start="c", end="d", points=((x, -480.0), (x, 480.0))
    )
    return RoadGraph((*a.nodes, RoadNode("c", x, -480.0), RoadNode("d", x, 480.0)), (*a.edges, e2))
