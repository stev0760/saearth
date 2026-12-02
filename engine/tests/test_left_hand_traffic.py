"""Traffic on the left (task BL-9, docs/spikes/82): a two-way road becomes two one-way
chains, each on the left of its own direction; junctions get an entry and an exit node
per road and turn links between them."""

from __future__ import annotations

import math

import pytest

from saearth.generate import pathnodes as pn

W = pn.HALF_LANE_M
BACK = pn.JUNCTION_BACK_M


def graph(lanes: tuple[int, int] = (1, 1)) -> pn.PathGraph:
    nodes = {
        1: pn.GraphNode(0.0, 0.0, 10.0),
        2: pn.GraphNode(120.0, 0.0, 10.0),
        3: pn.GraphNode(120.0, 80.0, 10.0),
    }
    edges = (
        pn.VehicleEdge(
            1, 2, points=((60.0, 0.0, 10.0),), lanes_forward=lanes[0], lanes_backward=lanes[1]
        ),
        pn.VehicleEdge(2, 3, lanes_forward=1, lanes_backward=0),  # one way: unchanged
    )
    return pn.PathGraph(pn.RoadGraph(nodes, edges))


def at(g: pn.PathGraph, n: int) -> tuple[float, float]:
    return (g.vehicle.nodes[n].x, g.vehicle.nodes[n].y)


def test_a_two_way_road_becomes_two_chains_on_the_left() -> None:
    out, split = pn.left_hand_traffic(graph())
    assert split == 1
    east = next(e for e in out.vehicle.edges if e.a == 1)
    west = next(e for e in out.vehicle.edges if e.b == 1)
    assert (east.lanes_forward, east.lanes_backward, west.lanes_forward, west.lanes_backward) == (
        1,
        0,
        1,
        0,
    )
    # East-bound keeps north of the line (its left), west-bound south; node 1 is a dead
    # end, so both meet there.
    assert all(p[1] == pytest.approx(W) for p in east.points)
    assert all(p[1] == pytest.approx(-W) for p in west.points)
    # Node 2 joins the road to a one-way street: the road's own entry and exit nodes.
    assert at(out, east.b) == pytest.approx((120.0 - BACK, W))
    assert at(out, west.a) == pytest.approx((120.0 - BACK, -W))
    assert graph().vehicle.edges[1] in out.vehicle.edges
    # The entry leads on to the one-way street's node; nothing leads into the exit.
    assert any((e.a, e.b) == (east.b, 2) for e in out.vehicle.edges)
    assert not any(e.b == west.a for e in out.vehicle.edges)


def test_lanes_are_clamped_like_a_two_way_link_and_it_compiles() -> None:
    out, _ = pn.left_hand_traffic(graph((2, 1)))
    east = next(e for e in out.vehicle.edges if e.a == 1)
    assert east.lanes_forward == pn.CompileOptions().max_lanes_two_way == 1
    assert all(p[1] == pytest.approx(W) for p in east.points)
    assert pn.compile_paths(out).areas


def test_each_direction_passes_a_through_node_on_its_own_side() -> None:
    nodes = {
        1: pn.GraphNode(0.0, 0.0, 10.0),
        2: pn.GraphNode(100.0, 0.0, 10.0),
        3: pn.GraphNode(200.0, 0.0, 10.0),
    }
    g = pn.PathGraph(pn.RoadGraph(nodes, (pn.VehicleEdge(1, 2), pn.VehicleEdge(2, 3))))
    out, split = pn.left_hand_traffic(g)
    assert split == 2
    assert 2 not in {n for e in out.vehicle.edges for n in (e.a, e.b)}
    east_in = next(e for e in out.vehicle.edges if e.a == 1)
    west_in = next(e for e in out.vehicle.edges if e.a == 3)
    assert at(out, east_in.b) == pytest.approx((100.0, W))
    assert at(out, west_in.b) == pytest.approx((100.0, -W))
    east_out = next(e for e in out.vehicle.edges if e.a == east_in.b)
    assert east_out.b == 3
    assert all(p[1] == pytest.approx(W) for p in east_out.points)
    assert pn.compile_paths(out).areas


def test_a_crossroads_gets_turn_links_and_opposing_traffic_keeps_apart() -> None:
    arms = {1: (100.0, 0.0), 2: (0.0, 100.0), 3: (-100.0, 0.0), 4: (0.0, -100.0)}
    nodes = {0: pn.GraphNode(0.0, 0.0, 10.0)} | {
        k: pn.GraphNode(x, y, 10.0) for k, (x, y) in arms.items()
    }
    g = pn.PathGraph(pn.RoadGraph(nodes, tuple(pn.VehicleEdge(0, k) for k in arms)))
    out, split = pn.left_hand_traffic(g)
    assert split == 4
    assert 0 not in {n for e in out.vehicle.edges for n in (e.a, e.b)}
    turns = [e for e in out.vehicle.edges if not e.points and e.spawn_probability == 0]
    assert len(turns) == 12
    assert all(e.light_a is False and e.light_b is False for e in turns)
    # East-bound straight across: from the west arm's entry to the east arm's exit, on
    # the north side, 2 * JUNCTION_BACK_M long.
    straight = [
        e
        for e in turns
        if at(out, e.a) == pytest.approx((-BACK, W)) and at(out, e.b) == pytest.approx((BACK, W))
    ]
    assert len(straight) == 1
    # West-bound straight across keeps 2 * W away from it.
    west = [
        e
        for e in turns
        if at(out, e.a) == pytest.approx((BACK, -W)) and at(out, e.b) == pytest.approx((-BACK, -W))
    ]
    assert len(west) == 1
    assert math.dist(at(out, west[0].a), at(out, straight[0].b)) == pytest.approx(2 * W)
    compiled = pn.compile_paths(out)
    assert compiled.areas
    assert not any("duplicate link" in n for n in compiled.report.notes)


def test_lights_follow_their_direction() -> None:
    g = graph()
    lit = pn.PathGraph(
        pn.RoadGraph(
            g.vehicle.nodes, (pn.VehicleEdge(1, 2, light_a=True, light_b=False, phase_a=1),)
        )
    )
    out, _ = pn.left_hand_traffic(lit)
    east = next(e for e in out.vehicle.edges if (e.a, e.b) == (1, 2))
    west = next(e for e in out.vehicle.edges if (e.a, e.b) == (2, 1))
    assert (east.light_a, east.light_b) == (False, False)
    assert (west.light_a, west.light_b, west.phase_b) == (False, True, 1)  # enters node 1
