"""Road graph building from a small hand-written raw response."""

from __future__ import annotations

import math

import pytest

from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import (
    CLASS_DEFAULTS,
    RawRoads,
    RawWay,
    RoadGraph,
    build_graph,
    parse_lanes,
    parse_speed_kmh,
    parse_width_m,
    way_attributes,
)

FRAME = LocalFrame(41.1378, -77.4508)
EXTENT = (-500.0, 500.0)


def _raw() -> RawRoads:
    pts: dict[str, tuple[float, float]] = {
        # crossroads
        "c": (0.0, 0.0),
        "n": (0.0, 100.0),
        "s": (0.0, -100.0),
        "e": (100.0, 0.0),
        "w": (-100.0, 0.0),
        "f": (0.0, -50.0),
        "fw": (-40.0, -50.0),
        "fe": (40.0, -50.0),
        # one-way pair and a reversed one-way
        "p1": (-100.0, 200.0),
        "p2": (100.0, 200.0),
        "q1": (100.0, 212.0),
        "q2": (-100.0, 212.0),
        "r1": (-100.0, 260.0),
        "r2": (100.0, 260.0),
        # leaving the extent
        "x1": (400.0, -400.0),
        "x2": (700.0, -400.0),
        # skipped
        "k1": (-300.0, -300.0),
        "k2": (-250.0, -300.0),
        "k3": (-250.0, -250.0),
        # roundabout entry
        "a0": (300.0, 230.0),
    }
    for i in range(8):
        ang = 2 * math.pi * i / 8 - math.pi / 2
        pts[f"o{i}"] = (300.0 + 20.0 * math.cos(ang), 300.0 + 20.0 * math.sin(ang))
    for i in range(6):
        ang = 2 * math.pi * i / 6
        pts[f"l{i}"] = (-300.0 + 15.0 * math.cos(ang), 300.0 + 15.0 * math.sin(ang))
    nodes = {f"osm:node/{k}": FRAME.to_geodetic(x, y) for k, (x, y) in pts.items()}

    def way(wid: int, refs: list[str], **tags: str) -> RawWay:
        return RawWay(
            f"osm:way/{wid}", tuple(f"osm:node/{r}" for r in refs), tuple(sorted(tags.items()))
        )

    ring = [f"o{i}" for i in range(8)] + ["o0"]
    loop = [f"l{i}" for i in range(6)] + ["l0"]
    ways = (
        way(1, ["w", "c", "e"], highway="residential", name="Main St", sidewalk="both"),
        way(2, ["s", "f", "c", "n"], highway="tertiary", lanes="3", maxspeed="25 mph"),
        way(3, ["p1", "p2"], highway="primary", oneway="yes", name="Bypass"),
        way(4, ["q1", "q2"], highway="primary", oneway="yes", name="Bypass"),
        way(5, ["r1", "r2"], highway="secondary", oneway="-1", width="7 m"),
        way(6, ring, highway="primary", junction="roundabout"),
        way(7, ["a0", "o2"], highway="primary"),
        way(8, ["x1", "x2"], highway="service", service="driveway"),
        way(9, ["fw", "f", "fe"], highway="footway", footway="crossing"),
        way(10, ["k1", "k2"], highway="proposed"),
        way(11, ["k1", "k2", "k3", "k1"], highway="pedestrian", area="yes"),
        way(12, loop, highway="service"),
        way(13, ["k2", "k3"], highway="motorway"),
    )
    return RawRoads(nodes, ways)


def _graph() -> tuple[RoadGraph, tuple[tuple[str, str], ...]]:
    built = build_graph(_raw(), FRAME, EXTENT)
    return built.graph, built.skipped


def _edges(graph: RoadGraph, prefix: str) -> list[str]:
    return [e.id for e in graph.edges if e.id.startswith(prefix)]


def test_crossroads_split_at_shared_nodes() -> None:
    g, _ = _graph()
    assert _edges(g, "osm:way/1#") == ["osm:way/1#0", "osm:way/1#1"]
    # Way 2 is split at the footway crossing and at the crossroads.
    assert _edges(g, "osm:way/2#") == ["osm:way/2#0", "osm:way/2#1", "osm:way/2#2"]
    centre = g.node("osm:node/c")
    assert abs(centre.x) < 1e-6 and abs(centre.y) < 1e-6
    degree = sum(1 for e in g.edges if "osm:node/c" in (e.start, e.end))
    assert degree == 4
    main = next(e for e in g.edges if e.id == "osm:way/1#0")
    assert main.mode == "both"  # sidewalk=both
    assert main.name == "Main St"
    assert main.width_m == CLASS_DEFAULTS["residential"].width_m
    assert main.width_source == "default"
    assert (main.lanes_forward, main.lanes_backward, main.oneway) == (1, 1, False)


def test_lane_and_speed_tags() -> None:
    g, _ = _graph()
    e = next(e for e in g.edges if e.id == "osm:way/2#0")
    assert (e.lanes_forward, e.lanes_backward) == (2, 1)
    assert e.width_source == "lanes"
    assert e.width_m == pytest.approx(3 * CLASS_DEFAULTS["tertiary"].lane_width_m)
    assert e.speed_kmh == pytest.approx(25 * 1.609344)


def test_one_way_pair_and_reversed_one_way() -> None:
    g, _ = _graph()
    a = next(e for e in g.edges if e.id == "osm:way/3#0")
    b = next(e for e in g.edges if e.id == "osm:way/4#0")
    for e in (a, b):
        assert e.oneway and e.lanes_backward == 0
        assert e.width_m == CLASS_DEFAULTS["primary"].oneway_width_m  # not doubled
    assert a.points[0][0] < a.points[-1][0]
    assert b.points[0][0] > b.points[-1][0]
    r = next(e for e in g.edges if e.id == "osm:way/5#0")
    # oneway=-1: stored in travel direction, i.e. reversed from the way.
    assert r.oneway and r.start == "osm:node/r2" and r.end == "osm:node/r1"
    assert r.points[0][0] > r.points[-1][0]
    assert r.width_m == pytest.approx(7.0) and r.width_source == "tag"


def test_roundabout_is_one_way_and_split() -> None:
    g, _ = _graph()
    # The ring is split at the entry (o2) and at its own closing node (o0).
    ring = [e for e in g.edges if e.source_id == "osm:way/6"]
    assert [e.id for e in ring] == ["osm:way/6#0", "osm:way/6#1"]
    assert {ring[0].start, ring[0].end} == {"osm:node/o0", "osm:node/o2"}
    for e in ring:
        assert e.oneway and e.junction == "roundabout" and e.start != e.end
        assert e.width_m == CLASS_DEFAULTS["primary"].oneway_width_m
    entry = next(e for e in g.edges if e.id == "osm:way/7#0")
    assert not entry.oneway
    assert entry.end == "osm:node/o2"


def test_closed_loop_without_other_ways_is_split() -> None:
    g, _ = _graph()
    loop = [e for e in g.edges if e.source_id == "osm:way/12"]
    assert len(loop) == 2
    assert all(e.start != e.end for e in loop)
    assert {loop[0].start, loop[0].end} == {loop[1].start, loop[1].end}


def test_way_leaving_extent_is_clipped_with_boundary_node() -> None:
    g, _ = _graph()
    (e,) = [e for e in g.edges if e.source_id == "osm:way/8"]
    assert e.id == "osm:way/8#0"
    assert e.points[-1][0] == pytest.approx(500.0)
    end = g.node(e.end)
    assert end.boundary and end.id.startswith("clip:osm:way/8#0@")
    assert e.length == pytest.approx(100.0, abs=0.5)
    assert e.subclass == "driveway"


def test_footway_is_pedestrian_and_shares_crossing_node() -> None:
    g, _ = _graph()
    foot = [e for e in g.edges if e.source_id == "osm:way/9"]
    assert len(foot) == 2
    assert all(e.mode == "pedestrian" and not e.oneway for e in foot)
    assert all(e.lanes_forward == 0 and e.lanes_backward == 0 for e in foot)
    assert "osm:node/f" in {foot[0].end, foot[1].start}
    assert foot[0].subclass == "crossing"
    veh, ped = len(g.vehicle().edges), len(g.pedestrian().edges)
    assert veh == sum(1 for e in g.edges if e.mode != "pedestrian")
    assert ped == sum(1 for e in g.edges if e.mode != "vehicle")


def test_skipped_ways_are_listed() -> None:
    g, skipped = _graph()
    reasons = dict(skipped)
    assert "not a road class" in reasons["osm:way/10"]
    assert "area=yes" in reasons["osm:way/11"]
    assert not _edges(g, "osm:way/10") and not _edges(g, "osm:way/11")
    motorway = next(e for e in g.edges if e.source_id == "osm:way/13")
    assert motorway.oneway  # implied by highway=motorway


def test_build_is_order_independent() -> None:
    raw = _raw()
    shuffled = RawRoads(dict(reversed(list(raw.nodes.items()))), tuple(reversed(raw.ways)))
    a = build_graph(raw, FRAME, EXTENT)
    b = build_graph(shuffled, FRAME, EXTENT)
    assert a.graph == b.graph
    assert a.skipped == b.skipped


def test_tag_parsers() -> None:
    assert parse_width_m("7.5") == 7.5
    assert parse_width_m("7,5 m") == 7.5
    assert parse_width_m("20'") == pytest.approx(6.096)
    assert parse_width_m("12'6\"") == pytest.approx(3.81)
    assert parse_width_m("100") is None
    assert parse_width_m("wide") is None
    assert parse_lanes("2;3") == 2
    assert parse_lanes("0") is None
    assert parse_lanes("many") is None
    assert parse_speed_kmh("50") == 50.0
    assert parse_speed_kmh("30 mph") == pytest.approx(48.28, abs=0.01)
    assert parse_speed_kmh("none") is None


def test_attribute_rules() -> None:
    assert way_attributes({"highway": "motorway", "oneway": "no"}).oneway is False
    assert way_attributes({"highway": "residential", "junction": "circular"}).oneway is True
    assert way_attributes({"highway": "residential", "oneway": "reversible"}).oneway is False
    a = way_attributes({"highway": "residential", "lanes:forward": "2", "lanes:backward": "1"})
    assert (a.lanes_forward, a.lanes_backward, a.width_source) == (2, 1, "lanes")
    assert a.width_m == pytest.approx(9.0)
    b = way_attributes({"highway": "footway", "oneway": "yes"})
    assert b.mode == "pedestrian" and not b.oneway
    c = way_attributes({"highway": "living_street"})
    assert c.mode == "both"
    d = way_attributes({"highway": "residential", "bridge": "viaduct", "layer": "1"})
    assert d.bridge and d.layer == 1 and not d.tunnel
    e = way_attributes({"highway": "residential", "tunnel": "building_passage"})
    assert not e.tunnel
