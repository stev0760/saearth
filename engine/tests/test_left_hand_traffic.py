"""Traffic on the left (task BL-9, docs/spikes/82): a two-way road becomes two one-way
chains, each on the left of its own direction; junctions get an entry and an exit node
per road and turn links between them; plain pass-through nodes are joined through
first."""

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
    out, split = pn.left_hand_traffic(g, merge=False)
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


def line(*edges: pn.VehicleEdge, signals: bool = False) -> pn.PathGraph:
    nodes = {
        1: pn.GraphNode(0.0, 0.0, 10.0),
        2: pn.GraphNode(100.0, 0.0, 12.0, traffic_signals=signals),
        3: pn.GraphNode(200.0, 0.0, 10.0),
    }
    return pn.PathGraph(pn.RoadGraph(nodes, edges))


def test_a_plain_pass_through_node_is_joined_through() -> None:
    # Edge 2->1 runs against the line: it is turned round first, lanes and all.
    g = line(
        pn.VehicleEdge(2, 1, points=((50.0, 1.0, 11.0),), lanes_forward=1, lanes_backward=2),
        pn.VehicleEdge(2, 3, lanes_forward=2, lanes_backward=1, width=9.0),
    )
    out, merged = pn.merge_pass_through(g)
    assert merged == 1
    (e,) = out.vehicle.edges
    assert (e.a, e.b, e.lanes_forward, e.lanes_backward, e.width) == (1, 3, 2, 1, 9.0)
    assert e.points == ((50.0, 1.0, 11.0), (100.0, 0.0, 12.0))
    assert pn.compile_paths(out).areas


@pytest.mark.parametrize(
    ("edges", "signals"),
    [
        ((pn.VehicleEdge(1, 2), pn.VehicleEdge(2, 3, lanes_backward=0)), False),
        ((pn.VehicleEdge(1, 2), pn.VehicleEdge(2, 3, bridge=True)), False),
        ((pn.VehicleEdge(1, 2, light_b=True), pn.VehicleEdge(2, 3)), False),
        ((pn.VehicleEdge(1, 2), pn.VehicleEdge(2, 3)), True),
        ((pn.VehicleEdge(1, 2), pn.VehicleEdge(2, 3), pn.VehicleEdge(2, 1)), False),
    ],
    ids=["one-way meets two-way", "bridge starts", "light into it", "signals", "junction"],
)
def test_a_node_that_means_something_is_kept(
    edges: tuple[pn.VehicleEdge, ...], signals: bool
) -> None:
    g = line(*edges, signals=signals)
    out, merged = pn.merge_pass_through(g)
    assert merged == 0
    assert out.vehicle.edges == g.vehicle.edges


def test_left_hand_traffic_joins_first_and_keeps_left_through_the_old_node() -> None:
    out, split = pn.left_hand_traffic(line(pn.VehicleEdge(1, 2), pn.VehicleEdge(2, 3)))
    assert split == 1
    east = next(e for e in out.vehicle.edges if e.a == 1)
    assert (east.b, at(out, 2)) == (3, (100.0, 0.0))
    assert any(math.dist(p, (100.0, W, 12.0)) < 1e-9 for p in east.points)


def tee(light: bool) -> pn.PathGraph:
    arms = {1: (100.0, 0.0), 2: (0.0, 100.0), 3: (-100.0, 0.0)}
    nodes = {0: pn.GraphNode(0.0, 0.0, 10.0)} | {
        k: pn.GraphNode(x, y, 10.0) for k, (x, y) in arms.items()
    }
    edges = tuple(pn.VehicleEdge(k, 0, light_b=light and k == 2) for k in arms)
    return pn.PathGraph(pn.RoadGraph(nodes, edges))


def test_an_unlit_junction_can_stay_shared() -> None:
    out, _ = pn.left_hand_traffic(tee(light=False), shared_unlit=3)
    assert not [e for e in out.vehicle.edges if not e.points and e.spawn_probability == 0]
    assert sum(1 for e in out.vehicle.edges if 0 in (e.a, e.b)) == 6  # in and out per arm
    # A lit junction still gets its entries, exits and turn links.
    lit, _ = pn.left_hand_traffic(tee(light=True), shared_unlit=3)
    assert len([e for e in lit.vehicle.edges if not e.points and e.spawn_probability == 0]) == 6
    assert pn.compile_paths(out).areas and pn.compile_paths(lit).areas
