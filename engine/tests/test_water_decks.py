"""Bridges over water by rule (generate.waterdecks) and the causeway finding."""

from __future__ import annotations

from typing import Any

import numpy as np

from saearth.generate import analysis
from saearth.generate.crossings import UnderLine
from saearth.generate.water import Lattice, Patch, WaterBody, WaterBuild
from saearth.generate.waterdecks import (
    CULVERT_MAX_M,
    causeway_stretches,
    plan_water_decks,
)
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

LO, HI = -200.0, 200.0


def edge(eid: str, a: str, b: str, pts: list[tuple[float, float]], **kw: Any) -> RoadEdge:
    base: dict[str, Any] = {
        "highway": "residential",
        "mode": "vehicle",
        "lanes_forward": 1,
        "lanes_backward": 1,
        "width_m": 8.2,
        "width_source": "default",
        "oneway": False,
        "speed_kmh": 40.0,
    }
    base.update(kw)
    return RoadEdge(id=eid, start=a, end=b, points=tuple(pts), **base)


def graph(nodes: dict[str, tuple[float, float]], edges: list[RoadEdge]) -> RoadGraph:
    return RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), tuple(edges))


def river(x0: float, x1: float, *, mapped: bool = True) -> WaterBuild:
    """A north-south band of water from x0 to x1 over the whole lattice."""
    lat = Lattice(LO, HI)
    n = lat.n
    xs = lat.x(np.arange(n))
    mask = np.zeros((n, n), dtype=bool)
    mask[:, (xs >= x0) & (xs <= x1)] = True
    rings = (np.array([[x0, LO], [x1, LO], [x1, HI], [x0, HI]]),) if mapped else ()
    body = WaterBody("water:osm:way/1", "river", None, ("osm:way/1",), Patch(0, 0, mask), rings)
    return WaterBuild(lat, (body,), (), ())


def crossing(bridge_x: tuple[float, float] | None, *, deck: str = "auto") -> RoadGraph:
    """An east-west road from -100 to 100; with ``bridge_x`` its middle piece is a
    mapped bridge from x0 to x1."""
    if bridge_x is None:
        return graph(
            {"a": (-100, 0), "b": (100, 0)},
            [edge("r", "a", "b", [(-100, 0), (100, 0)], deck=deck)],
        )
    x0, x1 = bridge_x
    return graph(
        {"a": (-100, 0), "p": (x0, 0), "q": (x1, 0), "b": (100, 0)},
        [
            edge("w", "a", "p", [(-100, 0), (x0, 0)]),
            edge("br", "p", "q", [(x0, 0), (x1, 0)], bridge=True),
            edge("e", "q", "b", [(x1, 0), (100, 0)]),
        ],
    )


def deck_extent(g: RoadGraph) -> tuple[float, float]:
    xs = [p[0] for e in g.edges if e.bridge for p in e.points]
    return min(xs), max(xs)


def test_a_mapped_bridge_shorter_than_its_water_is_lengthened_past_it() -> None:
    g, plan = plan_water_decks(crossing((-6.0, 6.0)), river(-10.0, 10.0))
    lo, hi = deck_extent(g)
    assert lo <= -12.0 + 1.0 and hi >= 12.0 - 1.0  # water plus the margin
    assert lo > -16.0 and hi < 16.0  # not much more
    assert plan.lengthened and not plan.invented
    assert all(e.invented_bridge for e in g.edges if e.bridge and e.id != "br")


def test_a_bridge_that_spans_its_water_is_left_alone() -> None:
    before = crossing((-20.0, 20.0))
    g, plan = plan_water_decks(before, river(-10.0, 10.0))
    assert g is before
    assert not plan.lengthened and not plan.invented


def test_a_crossing_with_no_bridge_tag_gets_a_deck_over_the_water() -> None:
    g, plan = plan_water_decks(crossing(None), river(-15.0, 15.0))
    lo, hi = deck_extent(g)
    assert lo <= -16.0 and hi >= 16.0
    assert plan.invented and not plan.culverts


def test_a_narrow_stream_under_a_road_is_a_culvert() -> None:
    before = crossing(None)
    g, plan = plan_water_decks(before, river(-2.0, 2.0))
    assert g is before
    assert plan.culverts and plan.culverts[0][1] <= CULVERT_MAX_M


def test_a_buffered_centreline_lengthens_a_deck_but_invents_none() -> None:
    g, plan = plan_water_decks(crossing((-6.0, 6.0)), river(-10.0, 10.0, mapped=False))
    lo, hi = deck_extent(g)
    assert lo <= -11.0 and hi >= 11.0 and plan.lengthened
    g2, plan2 = plan_water_decks(crossing(None), river(-15.0, 15.0, mapped=False))
    assert not any(e.bridge for e in g2.edges)
    assert plan2.skipped


def test_a_road_along_the_shore_is_left_alone() -> None:
    # Water north of the road only, reaching over its northern half.
    lat = Lattice(LO, HI)
    n = lat.n
    ys = lat.y(np.arange(n))
    mask = np.zeros((n, n), dtype=bool)
    mask[ys >= 1.0, :] = True
    body = WaterBody(
        "water:osm:way/2", "lake", None, ("osm:way/2",), Patch(0, 0, mask), (np.zeros((3, 2)),)
    )
    before = crossing(None)
    g, plan = plan_water_decks(before, WaterBuild(lat, (body,), (), ()))
    assert g is before
    assert not plan.invented and not plan.culverts


def test_a_hand_edit_keeps_the_road_on_the_ground() -> None:
    before = crossing(None, deck="ground")
    g, plan = plan_water_decks(before, river(-15.0, 15.0))
    assert g is before
    assert plan.skipped


def test_water_decks_are_deterministic() -> None:
    a = plan_water_decks(crossing((-6.0, 6.0)), river(-10.0, 10.0))
    b = plan_water_decks(crossing((-6.0, 6.0)), river(-10.0, 10.0))
    assert [(e.id, e.points, e.bridge) for e in a[0].edges] == [
        (e.id, e.points, e.bridge) for e in b[0].edges
    ]
    assert a[1] == b[1]


def test_causeway_finding_needs_drawn_water_on_both_sides() -> None:
    g = crossing(None)
    road = g.edges[0]
    line = UnderLine("osm:way/9", "water", ((0.0, -50.0), (0.0, 50.0)))

    def wide(x: float, y: float) -> bool:
        return -15.0 <= x <= 15.0

    def narrow(x: float, y: float) -> bool:
        return -2.0 <= x <= 2.0

    def nothing(x: float, y: float) -> bool:
        return False

    stretches, _ = causeway_stretches(road, wide)
    assert len(stretches) == 1 and stretches[0][2] > CULVERT_MAX_M
    assert causeway_stretches(road, narrow)[0] == []
    old = analysis.detect_water_without_bridge(g, [line], in_water=["r"])
    assert len(old) == 1
    assert len(analysis.detect_water_without_bridge(g, [line], visible=wide)) == 1
    assert analysis.detect_water_without_bridge(g, [line], visible=narrow) == []
    assert analysis.detect_water_without_bridge(g, [line], in_water=["r"], visible=nothing) == []


def test_lengthened_decks_are_listed_as_findings() -> None:
    g, plan = plan_water_decks(crossing((-6.0, 6.0)), river(-10.0, 10.0))
    found = analysis.detect_water_decks(g, plan)
    assert found and all(f.kind == "deck_invented" for f in found)


def test_an_abandoned_railway_is_nothing_beneath_a_road() -> None:
    from saearth.generate.crossings import lines_from_raw
    from saearth.model.coords import LocalFrame

    frame = LocalFrame(40.0, -77.0)
    nodes = {"1": (40.0, -77.001), "2": (40.0, -76.999)}
    ways = [
        ("osm:way/1", ("1", "2"), {"railway": "abandoned"}),
        ("osm:way/2", ("1", "2"), {"railway": "rail"}),
        ("osm:way/3", ("1", "2"), {"railway": "disused"}),
    ]
    assert [ln.id for ln in lines_from_raw(ways, nodes, frame)] == ["osm:way/2", "osm:way/3"]
