"""Junction control: all-way stops, minor-road stops and their light timing
(docs/spikes/45-stop-junctions.md). Synthetic data only."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from saearth.generate import junctioncontrol as jc
from saearth.generate import roadsigns as grs
from saearth.generate.kit_space import KitSpace
from saearth.generate.roadsign_rules import RoadSignRules, parse_roadsign_rules
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

BASE = """
roadsign traffic side=right
roadsign place setback=0.45 back=2.0 height=2.1 band=0.55 clear=0.25 edge=40 tries=0,2,4,7
roadsign control fallback=stop major=primary,secondary,tertiary minor=residential
roadsign control all_way=equal
roadsign kinds control=yes oneway=no dead_end=no rail=no crossing=no warn=no
roadsign kinds speed=no names=no text=no
roadsign caps total=100 per_tile=40
roadsign face stop shape=octagon size=0.75x0.75
roadsign face give_way shape=triangle_down size=0.9x0.8
"""
EXTENT = (-3000.0, 3000.0)


def edge(eid: str, a: str, b: str, pts: Sequence[tuple[float, float]], hw: str) -> RoadEdge:
    return RoadEdge(
        id=eid,
        start=a,
        end=b,
        points=tuple(pts),
        highway=hw,
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=7.0,
        width_source="default",
        oneway=False,
        speed_kmh=40.0,
    )


def cross(ns: str = "residential", we: str = "residential", south: str | None = None) -> RoadGraph:
    """Two roads crossing at J; ``south`` overrides the class of the south leg (None:
    no south leg)."""
    nodes = (
        RoadNode("J", 0.0, 0.0),
        RoadNode("N", 0.0, 200.0),
        RoadNode("S", 0.0, -200.0),
        RoadNode("E", 200.0, 0.0),
        RoadNode("W", -200.0, 0.0),
    )
    edges = [
        edge("n", "J", "N", [(0, 0), (0, 200)], ns),
        edge("e", "J", "E", [(0, 0), (200, 0)], we),
        edge("w", "W", "J", [(-200, 0), (0, 0)], we),
    ]
    if south != "":
        edges.append(edge("s", "S", "J", [(0, -200), (0, 0)], south or ns))
    return RoadGraph(nodes, tuple(edges))


def rules(extra: str = "") -> RoadSignRules:
    return parse_roadsign_rules((BASE, "base"), (extra, "preset"))


def posts(graph: RoadGraph, extra: str = "", **kw: Any) -> list[grs.SignPost]:
    ks = KitSpace.build(graph=graph, buildings=(), water=None, extent=EXTENT)
    inputs = grs.SignInputs(graph, grs.SignSpace(ks, 0.55, 0.25), **kw)
    sp = grs.plan_road_signs(inputs, rules(extra), EXTENT)
    return [p for p in sp.posts if p.kind == "control"]


def test_equal_four_way_is_an_all_way_stop_timed_like_a_light() -> None:
    cp = jc.decide(cross(), rules(), EXTENT)
    assert cp.all_way == {"J": "rule"}
    assert sorted(cp.timed()) == [("J", "e"), ("J", "n"), ("J", "s"), ("J", "w")]
    ps = posts(cross())
    assert len(ps) == 4 and {p.face for p in ps} == {"stop"}


def test_all_way_off_by_default_and_timing_switch() -> None:
    assert not jc.decide(cross(), rules("roadsign control all_way=mapped"), EXTENT).all_way
    cp = jc.decide(cross(), rules("roadsign control stop_timing=none"), EXTENT)
    assert cp.all_way and cp.timed() == []
    with pytest.raises(ValueError):
        jc.decide(cross(), rules("roadsign control stop_timing=maybe"), EXTENT)


def test_three_way_service_leg_and_signals_are_not_all_way() -> None:
    assert not jc.decide(cross(south=""), rules(), EXTENT).all_way
    assert not jc.decide(cross(south="service"), rules(), EXTENT).all_way
    cp = jc.decide(cross(), rules(), EXTENT, lit=frozenset({"J"}))
    assert not cp.all_way and not cp.minor
    assert not posts(cross(), lit=frozenset({"J"}))


def test_minor_road_onto_a_main_road_gets_signs_but_no_timing() -> None:
    g = cross(ns="residential", we="tertiary")
    cp = jc.decide(g, rules(), EXTENT)
    assert not cp.all_way and cp.timed() == []
    assert sorted(cp.minor) == [("J", "n"), ("J", "s")]
    assert len(posts(g)) == 2


def test_main_road_that_ends_at_the_junction_signs_nobody() -> None:
    # A tertiary stem ending at a residential street: the main road does not pass through.
    g2 = RoadGraph(
        cross().nodes,
        (
            edge("n", "J", "N", [(0, 0), (0, 200)], "tertiary"),
            edge("e", "J", "E", [(0, 0), (200, 0)], "residential"),
            edge("w", "W", "J", [(-200, 0), (0, 0)], "residential"),
        ),
    )
    assert not jc.decide(g2, rules(), EXTENT).minor


def test_mapped_signs_win() -> None:
    one = grs.PointIn("osm:node/1", 0.5, -12.0, {"highway": "stop"})
    cp = jc.decide(cross(), rules(), EXTENT, stops=[one])
    assert not cp.all_way and cp.mapped == [("J", "s", "stop")]
    ps = posts(cross(), stops=[one])
    assert len(ps) == 1 and ps[0].source == "mapped"
    # A stop mapped on every approach is a mapped all-way stop, timed too, also at a T.
    each = [
        grs.PointIn(f"osm:node/{i}", x, y, {"highway": "stop"})
        for i, (x, y) in enumerate([(-12.0, -0.5), (0.5, 12.0), (12.0, 0.5)])
    ]
    cp = jc.decide(cross(south=""), rules("roadsign control all_way=mapped"), EXTENT, stops=each)
    assert cp.all_way == {"J": "mapped"} and len(cp.timed()) == 3
    allway = grs.PointIn("osm:node/9", 0.5, -12.0, {"highway": "stop", "stop": "all"})
    cp = jc.decide(cross(), rules("roadsign control all_way=mapped"), EXTENT, stops=[allway])
    assert cp.all_way == {"J": "mapped"} and len(cp.timed()) == 4


def test_no_control_kind_no_timing() -> None:
    r = rules("roadsign kinds control=no")
    cp = jc.for_build(cross(), r, EXTENT, None, None)
    assert not cp.all_way and cp.timed() == []


def test_deterministic() -> None:
    a = jc.decide(cross(), rules(), EXTENT)
    b = jc.decide(cross(), rules(), EXTENT)
    assert a == b


def test_a_driveway_at_an_all_way_stop_is_neither_signed_nor_timed() -> None:
    g = cross()
    g = RoadGraph(
        (*g.nodes, RoadNode("D", 30.0, 30.0)),
        (*g.edges, edge("d", "D", "J", [(30, 30), (0, 0)], "service")),
    )
    cp = jc.decide(g, rules(), EXTENT)
    assert cp.all_way == {"J": "rule"}
    assert ("J", "d") not in cp.timed() and len(cp.timed()) == 4
    assert len(posts(g)) == 4
