"""Crossings, the bridge rule and grade separation on synthetic crossings."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from saearth.generate import pathnodes
from saearth.generate._roaddrape import abutment_points
from saearth.generate.crossings import (
    UnderLine,
    edge_rank,
    find_crossings,
    line_rank,
    polyline_crossings,
    split_polyline,
)
from saearth.generate.gradesep import (
    DECK_MARGIN_M,
    VEHICLE_HEADROOM_M,
    plan_grade_separations,
    ramp_grade,
)
from saearth.generate.roads import DECK_DEPTH_M, grade_terrain, ground_shallow_bridges
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

SPACING = 12.5
LO, HI = -400.0, 400.0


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


def flat(z: float = 100.0) -> tuple[NDArray[np.float32], tuple[float, float]]:
    axis = np.arange(LO, HI + SPACING / 2, SPACING)
    gx, _ = np.meshgrid(axis, axis)
    return np.full(gx.shape, z, dtype=np.float32), (LO, LO)


def overpass(
    *,
    deck_half: float = 30.0,
    upper: dict[str, Any] | None = None,
    deck: dict[str, Any] | None = None,
    lower: dict[str, Any] | None = None,
    lower_kind: str = "road",
) -> RoadGraph:
    """A north-south road with a deck from y = -deck_half to +deck_half over an east-west
    road (or footpath) at y = 0. No shared node at the crossing."""
    n = {
        "s": (0.0, -380.0),
        "ds": (0.0, -deck_half),
        "dn": (0.0, deck_half),
        "n": (0.0, 380.0),
        "w": (-380.0, 0.0),
        "e": (380.0, 0.0),
    }
    up = {"highway": "primary"} | (upper or {})
    dk = {"highway": "primary", "bridge": True, "layer": 1} | (deck or {})
    lo: dict[str, Any] = {}
    if lower_kind == "path":
        lo = {"highway": "footway", "mode": "pedestrian", "width_m": 2.0}
    lo |= lower or {}
    edges = [
        edge("up_s", "s", "ds", [n["s"], n["ds"]], **up),
        edge("deck", "ds", "dn", [n["ds"], n["dn"]], **dk),
        edge("up_n", "dn", "n", [n["dn"], n["n"]], **up),
        edge("low", "w", "e", [n["w"], n["e"]], **lo),
    ]
    return graph(n, edges)


def rail_line(x0: float = -380.0, x1: float = 380.0, **kw: Any) -> UnderLine:
    return UnderLine("osm:way/9", "rail", ((x0, 0.0), (x1, 0.0)), subtype="rail", **kw)


def z_at(res: Any, eid: str, x: float, y: float) -> float:
    p = res.profiles[eid]
    k = int(np.argmin(np.hypot(p.xy[:, 0] - x, p.xy[:, 1] - y)))
    return float(p.z[k])


# -- crossings -----------------------------------------------------------------------


def test_polyline_crossings_and_split() -> None:
    hits = polyline_crossings([(0.0, -5.0), (0.0, 5.0)], [(-5.0, 0.0), (5.0, 0.0)])
    assert len(hits) == 1
    x, y, sa, sb, angle = hits[0]
    assert (x, y, sa, sb) == pytest.approx((0.0, 0.0, 5.0, 5.0))
    assert angle == pytest.approx(90.0)
    pieces = split_polyline([(0.0, 0.0), (10.0, 0.0)], [3.0, 7.0])
    assert pieces == [((0.0, 0.0), (3.0, 0.0)), ((3.0, 0.0), (7.0, 0.0)), ((7.0, 0.0), (10.0, 0.0))]


def test_find_crossings_skips_edges_that_meet() -> None:
    g = overpass()
    found = find_crossings(g)
    assert [(c.a, c.b) for c in found] == [("deck", "low")]
    # A junction at the crossing: no crossing without a shared node any more.
    n = {"a": (-10.0, 0.0), "b": (10.0, 0.0), "c": (0.0, -10.0), "d": (0.0, 10.0), "m": (0.0, 0.0)}
    g2 = graph(
        n,
        [
            edge("x1", "a", "m", [n["a"], n["m"]]),
            edge("x2", "m", "b", [n["m"], n["b"]]),
            edge("y1", "c", "m", [n["c"], n["m"]]),
            edge("y2", "m", "d", [n["m"], n["d"]]),
        ],
    )
    assert find_crossings(g2) == ()


def test_rank_follows_tags() -> None:
    assert edge_rank(edge("a", "x", "y", [(0, 0), (1, 0)], bridge=True, layer=1)) == 3
    assert edge_rank(edge("a", "x", "y", [(0, 0), (1, 0)], tunnel=True, layer=-1)) == -3
    assert edge_rank(edge("a", "x", "y", [(0, 0), (1, 0)], mapped_bridge=True, layer=1)) == 3
    assert line_rank(rail_line()) == 0
    assert line_rank(rail_line(bridge=True, layer=1)) == 3
    assert line_rank(UnderLine("w", "water", ((0, 0), (1, 0)))) == -1


# -- the bridge rule -----------------------------------------------------------------


def test_bridge_on_flat_ground_with_nothing_beneath_is_grounded() -> None:
    h, origin = flat()
    g = overpass().subgraph(lambda e: e.id != "low")
    out, step = ground_shallow_bridges(g, h, SPACING, origin)
    deck = next(e for e in out.edges if e.id == "deck")
    assert not deck.bridge and deck.mapped_bridge
    assert len(step.notes) == 1


def test_railway_beneath_keeps_the_deck_on_flat_ground() -> None:
    h, origin = flat()
    g = overpass().subgraph(lambda e: e.id != "low")
    out, _ = ground_shallow_bridges(g, h, SPACING, origin, under=[rail_line()])
    assert next(e for e in out.edges if e.id == "deck").bridge
    # A railway on its own bridge at the same level is not beneath.
    out, _ = ground_shallow_bridges(g, h, SPACING, origin, under=[rail_line(bridge=True, layer=1)])
    assert not next(e for e in out.edges if e.id == "deck").bridge


def test_short_bridge_over_a_footpath_keeps_its_deck() -> None:
    h, origin = flat()
    g = overpass(deck_half=3.0, lower_kind="path")
    out, _ = ground_shallow_bridges(g, h, SPACING, origin)
    assert next(e for e in out.edges if e.id == "deck").bridge


def test_hand_edit_overrides_the_bridge_rule() -> None:
    h, origin = flat()
    alone = overpass(deck={"deck": "keep"}).subgraph(lambda e: e.id != "low")
    out, _ = ground_shallow_bridges(alone, h, SPACING, origin)
    assert next(e for e in out.edges if e.id == "deck").bridge
    over_road = overpass(deck={"deck": "ground"})
    out, step = ground_shallow_bridges(over_road, h, SPACING, origin)
    assert not next(e for e in out.edges if e.id == "deck").bridge
    assert "hand edit" in step.notes[0]


# -- grade separation ----------------------------------------------------------------


def test_overpass_on_flat_ground_is_raised_to_headroom() -> None:
    h, origin = flat()
    g, plan = plan_grade_separations(overpass())
    assert len(plan.separations) == 1
    sep = plan.separations[0]
    assert (sep.upper, sep.lower, sep.method) == ("deck", "low", "raise")
    res = grade_terrain(h, SPACING, origin, g, separations=plan.separations)
    (solved,) = res.separations
    assert solved.met
    assert solved.clearance_m >= VEHICLE_HEADROOM_M - 0.05
    top = z_at(res, "deck", 0.0, 0.0)
    low = z_at(res, "low", 0.0, 0.0)
    assert top - DECK_DEPTH_M - low >= VEHICLE_HEADROOM_M
    # The road beneath stays on the ground; the upper road comes down to it on ramps no
    # steeper than its class allows, and the ground follows it as an embankment.
    assert low == pytest.approx(100.0, abs=0.01)
    for eid in ("up_s", "up_n"):
        p = res.profiles[eid]
        slope = np.abs(np.diff(p.z) / np.diff(p.s))
        assert slope.max() <= ramp_grade("primary") * 1.01 + 1e-6
    assert z_at(res, "up_s", 0.0, -375.0) == pytest.approx(100.0, abs=0.01)
    col = round((0.0 - LO) / SPACING)
    row = round((-60.0 - LO) / SPACING)
    assert res.heights[row, col] > 103.0


def test_layer_without_bridge_tag_gets_an_invented_deck() -> None:
    n = {"s": (0.0, -380.0), "n": (0.0, 380.0), "w": (-380.0, 0.0), "e": (380.0, 0.0)}
    g0 = graph(
        n,
        [
            edge("upper", "s", "n", [n["s"], n["n"]], highway="primary", layer=1),
            edge("low", "w", "e", [n["w"], n["e"]]),
        ],
    )
    g, plan = plan_grade_separations(g0)
    pieces = {e.id: e for e in g.edges}
    assert "upper" not in pieces
    decks = [e for e in g.edges if e.invented_bridge]
    assert [d.id for d in decks] == ["upper~g1"]
    half = (8.2 / 2 + DECK_MARGIN_M) / 1.0
    assert decks[0].length == pytest.approx(2 * half)
    assert plan.invented[0][0] == "upper~g1"
    h, origin = flat()
    res = grade_terrain(h, SPACING, origin, g, separations=plan.separations)
    assert all(r.met for r in res.separations)


def test_short_tunnel_beneath_becomes_a_cutting() -> None:
    n = {"s": (0.0, -380.0), "n": (0.0, 380.0), "w": (-50.0, 0.0), "e": (50.0, 0.0)}
    n |= {"ww": (-380.0, 0.0), "ee": (380.0, 0.0)}
    g0 = graph(
        n,
        [
            edge("upper", "s", "n", [n["s"], n["n"]], highway="primary"),
            edge("tun", "w", "e", [n["w"], n["e"]], tunnel=True, layer=-1),
            edge("w_app", "ww", "w", [n["ww"], n["w"]]),
            edge("e_app", "e", "ee", [n["e"], n["ee"]]),
        ],
    )
    g, plan = plan_grade_separations(g0)
    assert plan.cuttings == ("tun",)
    tun = next(e for e in g.edges if e.id == "tun")
    assert not tun.tunnel and tun.mapped_tunnel
    assert plan.separations[0].method == "cut"
    assert any(e.invented_bridge for e in g.edges)
    h, origin = flat()
    res = grade_terrain(h, SPACING, origin, g, separations=plan.separations)
    (solved,) = res.separations
    assert solved.met and solved.cut_m > 5.0 and solved.raised_m == 0.0
    assert z_at(res, "tun", 0.0, 0.0) < 100.0 - VEHICLE_HEADROOM_M
    deck = next(e.id for e in g.edges if e.invented_bridge)
    assert z_at(res, deck, 0.0, 0.0) == pytest.approx(100.0, abs=0.01)


def test_same_rank_crossing_is_listed_not_changed() -> None:
    n = {"s": (0.0, -100.0), "n": (0.0, 100.0), "w": (-100.0, 0.0), "e": (100.0, 0.0)}
    g0 = graph(
        n,
        [edge("a", "s", "n", [n["s"], n["n"]]), edge("b", "w", "e", [n["w"], n["e"]])],
    )
    g, plan = plan_grade_separations(g0)
    assert g.edges == g0.edges
    assert [(c.a, c.b) for c in plan.at_grade] == [("a", "b")]
    assert plan.separations == ()


def test_short_deck_is_lengthened_into_its_approaches() -> None:
    g, plan = plan_grade_separations(overpass(deck_half=3.0))
    invented = sorted(e.id for e in g.edges if e.invented_bridge)
    assert invented == ["up_n~g0", "up_s~g1"]
    assert plan.short_decks == ()
    span = sum(e.length for e in g.edges if e.bridge)
    assert span == pytest.approx(2 * (8.2 / 2 + DECK_MARGIN_M), abs=1e-6)


def test_railway_beneath_raises_the_deck() -> None:
    h, origin = flat()
    g0 = overpass().subgraph(lambda e: e.id != "low")
    g, plan = plan_grade_separations(g0, [rail_line()])
    assert [(s.lower, s.lower_kind) for s in plan.separations] == [("osm:way/9", "rail")]
    res = grade_terrain(h, SPACING, origin, g, separations=plan.separations)
    assert res.separations[0].met
    assert z_at(res, "deck", 0.0, 0.0) >= 100.0 + VEHICLE_HEADROOM_M + DECK_DEPTH_M - 0.05


def test_a_link_to_the_road_beneath_does_not_defeat_the_raise() -> None:
    """A slip road from the upper road down to the lower one: the ramp reaches the
    lower road through it, and the solver still ends with full headroom."""
    g = overpass()
    n = {k: (v.x, v.y) for k, v in ((nd.id, nd) for nd in g.nodes)}
    n |= {"j": (0.0, -150.0), "k": (-120.0, 0.0)}
    g = RoadGraph(
        tuple(RoadNode(k, x, y) for k, (x, y) in n.items()),
        (
            *(e for e in g.edges if e.id not in ("up_s", "low")),
            edge("up_s1", "s", "j", [n["s"], n["j"]], highway="primary"),
            edge("up_s2", "j", "ds", [n["j"], n["ds"]], highway="primary"),
            edge("slip", "j", "k", [n["j"], n["k"]], highway="primary_link"),
            edge("low_w", "w", "k", [n["w"], n["k"]]),
            edge("low_e", "k", "e", [n["k"], n["e"]]),
        ),
    )
    h, origin = flat()
    g2, plan = plan_grade_separations(g)
    res = grade_terrain(h, SPACING, origin, g2, separations=plan.separations)
    assert all(r.met for r in res.separations)


def test_lower_road_lies_on_its_profile_under_the_deck() -> None:
    h, origin = flat()
    g, plan = plan_grade_separations(overpass())
    res = grade_terrain(h, SPACING, origin, g, separations=plan.separations)
    pts = abutment_points(g, res.profiles)
    assert any(abs(x) < 1e-6 and abs(y) < 1e-6 for x, y, _ in pts)


# -- path nodes on two levels --------------------------------------------------------


def test_path_nodes_on_two_levels_never_link() -> None:
    nodes = {
        0: pathnodes.GraphNode(-100.0, 0.0, 10.0),
        1: pathnodes.GraphNode(100.0, 0.0, 10.0),
        2: pathnodes.GraphNode(0.0, -100.0, 17.0),
        3: pathnodes.GraphNode(0.0, 100.0, 17.0),
    }
    edges = [
        pathnodes.VehicleEdge(0, 1, points=((0.0, 0.0, 10.0),)),
        pathnodes.VehicleEdge(2, 3, points=((0.0, 0.0, 17.0),), bridge=True),
    ]
    ped_nodes = {
        10: pathnodes.GraphNode(-30.0, -50.0, 10.0),
        11: pathnodes.GraphNode(30.0, -50.0, 10.0),
    }
    ped = [pathnodes.PedEdge(10, 11)]
    compiled = pathnodes.compile_paths(
        pathnodes.PathGraph(
            vehicle=pathnodes.RoadGraph(nodes=nodes, edges=edges),
            ped=pathnodes.PedGraph(nodes=ped_nodes, edges=ped),
        )
    )
    vehicle = [n for a in compiled.areas for n in a.nodes[: a.vehicle_count]]
    low = {n.flood_fill for n in vehicle if n.z == 80}
    high = {n.flood_fill for n in vehicle if n.z == 136}
    assert low and high and not (low & high)
    # The footway passes under the deck (z gap over the crossing tolerance): no road
    # crossing flag on it from the deck.
    assert all(j == 0 for a in compiled.areas for j in a.junctions if a.ped_count)
