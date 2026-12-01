"""Cleaning of machine-derived footprints: squaring, vertex budget, minimum area,
duplicates, roads and water, shared walls. Mapped footprints are never changed."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import numpy as np

from saearth.generate import building_clean as bc
from saearth.model.buildings import (
    Building,
    BuildingSet,
    ring_centroid,
    self_intersections,
    signed_area,
)
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode


def rot(pts: Sequence[tuple[float, float]], deg: float, at: tuple[float, float] = (0, 0)) -> Any:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([(at[0] + x * c - y * s, at[1] + x * s + y * c) for x, y in pts])


def make(bid: str, ring: Any, *, machine: bool = True, **kw: Any) -> Building:
    r = np.asarray(ring, dtype=np.float64)
    if signed_area(r) < 0:
        r = r[::-1].copy()
    return Building(
        id=bid,
        kind="building",
        outer=r,
        holes=(),
        type_class="unknown",
        building_tag="yes",
        area_m2=abs(signed_area(r)),
        centroid=ring_centroid(r),
        machine=machine,
        datasets=("Microsoft ML Buildings",) if machine else ("OpenStreetMap",),
        **kw,
    )


def box(x: float, y: float, w: float, h: float) -> list[tuple[float, float]]:
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def corner_angles(ring: Any) -> list[float]:
    out = []
    n = len(ring)
    for i in range(n):
        a, b, c = ring[i - 1], ring[i], ring[(i + 1) % n]
        u, v = a - b, c - b
        cos = float(np.dot(u, v) / (np.linalg.norm(u) * np.linalg.norm(v)))
        out.append(math.degrees(math.acos(max(-1.0, min(1.0, cos)))))
    return out


def test_near_rectangle_is_squared() -> None:
    # A 12 x 8 house traced with corners 3 degrees off, rotated 30 degrees.
    skew = [(0, 0), (12, 0.6), (12.2, 8.3), (-0.2, 8)]
    ring = rot(skew, 30)
    out = bc.orthogonalise(ring)
    assert out is not None and len(out) == 4
    assert all(abs(a - 90.0) < 1e-6 for a in corner_angles(out))
    assert abs(signed_area(out) - signed_area(ring)) < 0.1 * abs(signed_area(ring))
    assert signed_area(out) > 0


def test_l_shape_keeps_six_square_corners() -> None:
    ell = [(0, 0), (10, 0.3), (10, 4), (4, 4.2), (4, 9), (0, 9)]
    out = bc.orthogonalise(rot(ell, -12, (500, 500)))
    assert out is not None and len(out) == 6
    assert all(abs(a - 90.0) < 1e-6 or abs(a - 270.0) < 1e-6 for a in corner_angles(out))


def test_round_and_skewed_outlines_are_left_alone() -> None:
    circle = np.array([(10 * math.cos(t), 10 * math.sin(t)) for t in np.linspace(0, 6.2, 24)])
    assert bc.orthogonalise(circle) is None
    rhombus = np.array([(0, 0), (10, 0), (14, 8), (4, 8)], dtype=np.float64)
    assert bc.orthogonalise(rhombus) is None


def test_vertex_budget() -> None:
    blob = np.array(
        [
            (20 * math.cos(t) + 0.2 * math.sin(9 * t), 12 * math.sin(t))
            for t in np.linspace(0, 6.27, 60)
        ]
    )
    out = bc.fit_vertex_budget(blob, 16)
    assert 3 <= len(out) <= 16 and not self_intersections(out)
    small = np.array(box(0, 0, 5, 5), dtype=np.float64)
    assert bc.fit_vertex_budget(small, 16) is small


def edge(eid: str, pts: list[tuple[float, float]], highway: str = "residential") -> RoadEdge:
    return RoadEdge(
        id=eid,
        start=f"{eid}a",
        end=f"{eid}b",
        points=tuple(pts),
        highway=highway,
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=8.0,
        width_source="default",
        oneway=False,
        speed_kmh=40.0,
    )


def test_the_pass() -> None:
    mapped = make("osm:way/1", box(0, 0, 10, 10), machine=False)
    twin = make("gers:a-twin", box(1, 1, 10, 10))  # 81 % of the mapped house
    tiny = make("gers:b-tiny", box(100, 100, 3, 4))  # 12 m2
    on_road = make("gers:c-road", box(200, 2, 10, 10))  # 2 m into a 4 m half width
    beside_road = make("gers:d-beside", box(240, 4.5, 10, 10))
    row_a = make("gers:e-row", box(400, 100, 6, 10))
    row_b = make("gers:f-row", box(406.3, 100, 6, 10))  # 0.3 m gap: one terrace
    alone = make("gers:g-alone", box(500, 100, 10, 10))
    mapped_on_road = make("osm:way/2", box(260, 2, 10, 10), machine=False)
    graph = RoadGraph(
        (RoadNode("ra", 150, 0), RoadNode("rb", 300, 0)),
        (edge("r", [(150, 0), (300, 0)]),),
    )
    bs = (mapped, twin, tiny, on_road, beside_road, row_a, row_b, alone, mapped_on_road)
    bset = BuildingSet(tuple(sorted(bs, key=lambda b: b.id)), (), (), ())
    res = bc.clean_machine_footprints(bset, graph)
    kept = {b.id: b for b in res.buildings.buildings}
    assert set(kept) == {
        "osm:way/1",
        "osm:way/2",
        "gers:d-beside",
        "gers:e-row",
        "gers:f-row",
        "gers:g-alone",
    }
    why = dict(res.dropped)
    assert why["gers:a-twin"].startswith("duplicate: 81 % shared with mapped osm:way/1")
    assert why["gers:b-tiny"].startswith("small")
    assert why["gers:c-road"].startswith("on road: reaches 2.0 m into residential r")
    assert res.counts() == {"duplicate": 1, "on road": 1, "small": 1}
    assert kept["gers:e-row"].attached and kept["gers:f-row"].attached
    assert not kept["gers:g-alone"].attached
    assert kept["osm:way/1"] is mapped and kept["osm:way/2"] is mapped_on_road  # untouched
    assert dict(res.buildings.dropped)["gers:b-tiny"] == why["gers:b-tiny"]
    again = bc.clean_machine_footprints(bset, graph)
    assert [b.id for b in again.buildings.buildings] == [b.id for b in res.buildings.buildings]
    assert all(
        np.array_equal(a.outer, b.outer)
        for a, b in zip(again.buildings.buildings, res.buildings.buildings, strict=True)
    )


def test_larger_machine_footprint_wins_a_machine_duplicate() -> None:
    big = make("gers:z-big", box(0, 0, 20, 10))
    small = make("gers:a-small", box(2, 2, 6, 6))
    res = bc.clean_machine_footprints(BuildingSet((small, big), (), (), ()))
    assert [b.id for b in res.buildings.buildings] == ["gers:z-big"]
    assert "shared with machine gers:z-big" in dict(res.dropped)["gers:a-small"]


def test_a_bridge_structure_with_a_road_bridge_through_it_is_left_out() -> None:
    # As by Astoria's bridge (docs/spikes/81): the truss mapped as a 61 m building.
    truss = replace(
        make("gers:a-truss", box(0, -20, 100, 40), machine=False), building_tag="bridge_structure"
    )
    skyway = replace(make("osm:way/7", box(300, -3, 20, 6), machine=False), building_tag="bridge")
    house = make("osm:way/8", box(500, -5, 10, 10), machine=False)
    deck = replace(edge("deck", [(-50, 0), (150, 0)]), bridge=True)
    walk = replace(
        edge("walk", [(290, 0), (330, 0)], highway="footway"), mode="pedestrian", bridge=True
    )
    under = replace(edge("over", [(490, 0), (520, 0)]), bridge=True)
    graph = RoadGraph(
        (
            RoadNode("decka", -50, 0),
            RoadNode("deckb", 150, 0),
            RoadNode("walka", 290, 0),
            RoadNode("walkb", 330, 0),
            RoadNode("overa", 490, 0),
            RoadNode("overb", 520, 0),
        ),
        (deck, walk, under),
    )
    bset = BuildingSet(tuple(sorted((truss, skyway, house), key=lambda b: b.id)), (), (), ())
    out, dropped = bc.drop_bridge_structures(bset, graph)
    assert [bid for bid, _ in dropped] == ["gers:a-truss"]
    assert {b.id for b in out.buildings} == {"osm:way/7", "osm:way/8"}
    assert "gers:a-truss" in out.dropped_where
    assert ("gers:a-truss", dropped[0][1]) in out.dropped


def test_no_bridge_through_means_nothing_left_out() -> None:
    truss = replace(
        make("gers:a-truss", box(0, -20, 100, 40), machine=False), building_tag="bridge_structure"
    )
    bset = BuildingSet((truss,), (), (), ())
    graph = RoadGraph(
        (RoadNode("ra", 0, 50), RoadNode("rb", 100, 50)), (edge("r", [(0, 50), (100, 50)]),)
    )
    out, dropped = bc.drop_bridge_structures(bset, graph)
    assert dropped == () and out is bset
