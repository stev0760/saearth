"""No highway speed at level junctions (``CompileOptions.highway_clear_m``,
docs/spikes/95): the path nodes of a road with the highway bit lose it within the given
distance of a junction where a car can turn or a road without the bit joins."""

from __future__ import annotations

from saearth.generate import _pathformat as fmt
from saearth.generate import pathnodes as pn

ON = pn.CompileOptions(highway_clear_m=150.0)


def fast(a: int, b: int, **kw: object) -> pn.VehicleEdge:
    return pn.VehicleEdge(a, b, highway=True, **kw)  # type: ignore[arg-type]


def bits(compiled: pn.CompiledPaths) -> dict[tuple[float, float], bool]:
    """Vehicle path node position -> whether it has the highway bit."""
    out: dict[tuple[float, float], bool] = {}
    for area in compiled.areas:
        for n in area.nodes[: area.vehicle_count]:
            assert bool(n.flags & fmt.FLAG_HIGHWAY) != bool(n.flags & fmt.FLAG_NOT_HIGHWAY)
            out[(n.x / fmt.POSITION_SCALE, n.y / fmt.POSITION_SCALE)] = bool(
                n.flags & fmt.FLAG_HIGHWAY
            )
    return out


def tee(side: pn.VehicleEdge) -> pn.PathGraph:
    """A fast road along y = 0 from x = -600 to 600 with a road joining at the origin."""
    nodes = {
        1: pn.GraphNode(-600.0, 0.0, 10.0),
        2: pn.GraphNode(0.0, 0.0, 10.0),
        3: pn.GraphNode(600.0, 0.0, 10.0),
        4: pn.GraphNode(0.0, -300.0, 10.0),
    }
    return pn.PathGraph(pn.RoadGraph(nodes, (fast(1, 2), fast(2, 3), side)))


def test_off_by_default_so_a_plain_compile_keeps_every_bit() -> None:
    got = bits(pn.compile_paths(tee(pn.VehicleEdge(2, 4))))
    assert got[(0.0, 0.0)] and got[(60.0, 0.0)] and got[(-60.0, 0.0)]


def test_a_street_joining_a_fast_road_slows_it_near_the_junction_only() -> None:
    compiled = pn.compile_paths(tee(pn.VehicleEdge(2, 4)), ON)
    got = bits(compiled)
    for x in (-120.0, -60.0, 0.0, 60.0, 120.0):
        assert not got[(x, 0.0)], x
    for x in (-600.0, -180.0, 180.0, 600.0):
        assert got[(x, 0.0)], x
    assert any(
        n == "highway speed: 1 level junctions on roads with the highway bit; "
        "the bit taken off 5 path nodes within 150 m of them"
        for n in compiled.report.notes
    )


def test_two_fast_roads_meeting_at_a_right_angle_are_a_level_junction() -> None:
    got = bits(pn.compile_paths(tee(fast(2, 4)), ON))
    assert not got[(0.0, 0.0)] and not got[(120.0, 0.0)] and not got[(0.0, -120.0)]
    assert got[(180.0, 0.0)] and got[(0.0, -180.0)]


def test_a_slip_road_leaving_at_a_flat_angle_changes_nothing() -> None:
    # A one-way carriageway and a slip road one way off it, 20 degrees from it: no car
    # can turn more than 45 degrees there.
    nodes = {
        1: pn.GraphNode(-600.0, 0.0, 10.0),
        2: pn.GraphNode(0.0, 0.0, 10.0),
        3: pn.GraphNode(600.0, 0.0, 10.0),
        4: pn.GraphNode(564.0, -205.0, 10.0),
    }
    edges = (
        fast(1, 2, lanes_backward=0),
        fast(2, 3, lanes_backward=0),
        fast(2, 4, lanes_backward=0),
    )
    compiled = pn.compile_paths(pn.PathGraph(pn.RoadGraph(nodes, edges)), ON)
    assert all(bits(compiled).values())
    assert not any(n.startswith("highway speed") for n in compiled.report.notes)


def test_a_two_way_fast_road_with_a_flat_side_road_is_level_all_the_same() -> None:
    # Two-way through road: a car from the far side can turn 160 degrees into it.
    g = tee(fast(2, 4))
    nodes = dict(g.vehicle.nodes)
    nodes[4] = pn.GraphNode(564.0, -205.0, 10.0)
    got = bits(pn.compile_paths(pn.PathGraph(pn.RoadGraph(nodes, g.vehicle.edges)), ON))
    assert not got[(0.0, 0.0)]


def test_the_reach_stops_at_the_next_junction_so_the_through_road_keeps_its_speed() -> None:
    """A slip road 100 m long from a freeway to a street: the slip road slows, the
    freeway does not, though parts of it are within 150 m of the street."""
    nodes = {
        1: pn.GraphNode(-600.0, 0.0, 10.0),
        2: pn.GraphNode(0.0, 0.0, 10.0),
        3: pn.GraphNode(600.0, 0.0, 10.0),
        4: pn.GraphNode(94.0, -34.0, 10.0),  # the slip road's end, at the street
        5: pn.GraphNode(94.0, -300.0, 10.0),
        6: pn.GraphNode(94.0, 300.0, 10.0),
    }
    edges = (
        fast(1, 2, lanes_backward=0),
        fast(2, 3, lanes_backward=0),
        fast(2, 4, lanes_backward=0),
        pn.VehicleEdge(4, 5),
        pn.VehicleEdge(4, 6),
    )
    got = bits(pn.compile_paths(pn.PathGraph(pn.RoadGraph(nodes, edges)), ON))
    assert not got[(94.0, -34.0)]
    assert got[(0.0, 0.0)] and got[(-60.0, 0.0)] and got[(60.0, 0.0)]
    slip_inside = [k for k in got if 0.0 < k[0] < 94.0 and k[1] < 0.0]
    assert slip_inside and not any(got[k] for k in slip_inside)


def test_a_fork_between_two_level_junctions_does_not_stay_fast_alone() -> None:
    """A one-way road forks 40 m before each branch meets a street: the fork is no level
    junction itself, but every node round it is slowed, so it is too."""
    nodes = {
        1: pn.GraphNode(-40.0, 0.0, 10.0),  # a street junction behind the fork as well
        2: pn.GraphNode(0.0, 0.0, 10.0),  # the fork
        3: pn.GraphNode(38.0, 12.0, 10.0),
        4: pn.GraphNode(38.0, -12.0, 10.0),
        5: pn.GraphNode(-40.0, 200.0, 10.0),
        6: pn.GraphNode(38.0, 200.0, 10.0),
        7: pn.GraphNode(38.0, -200.0, 10.0),
        8: pn.GraphNode(-400.0, 0.0, 10.0),
        9: pn.GraphNode(238.0, 12.0, 10.0),
        10: pn.GraphNode(238.0, -12.0, 10.0),
    }
    edges = (
        fast(8, 1, lanes_backward=0),
        fast(1, 2, lanes_backward=0),
        fast(2, 3, lanes_backward=0),
        fast(2, 4, lanes_backward=0),
        pn.VehicleEdge(1, 5),
        pn.VehicleEdge(3, 6),
        pn.VehicleEdge(4, 7),
        pn.VehicleEdge(3, 9),
        pn.VehicleEdge(4, 10),
    )
    got = bits(pn.compile_paths(pn.PathGraph(pn.RoadGraph(nodes, edges)), ON))
    assert not got[(0.0, 0.0)]
    assert got[(-400.0, 0.0)]


def test_the_result_does_not_depend_on_the_order_of_the_edges() -> None:
    g = tee(pn.VehicleEdge(2, 4))
    back = pn.PathGraph(pn.RoadGraph(g.vehicle.nodes, tuple(reversed(g.vehicle.edges))))
    assert pn.compile_paths(g, ON).file_bytes() == pn.compile_paths(back, ON).file_bytes()
