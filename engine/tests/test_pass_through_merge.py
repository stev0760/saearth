"""Joining edges through plain pass-through nodes (``pathnodes.merge_pass_through``).
No build uses it now: it was made for the path-file route to left-hand traffic, which
the plugin's lane mirror replaced (docs/spikes/93, 95). Whether every map should join
such nodes is open (PLAN BL-9c)."""

from __future__ import annotations

import pytest

from saearth.generate import pathnodes as pn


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
