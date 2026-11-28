"""Path compiler on small hand-made graphs. Needs no game files."""

from __future__ import annotations

import itertools
import math
from pathlib import Path

import pytest
from rwfury import SaPathFile

from saearth.generate import _pathformat as fmt
from saearth.generate import signals
from saearth.generate._pathcheck import check_areas
from saearth.generate._pathformat import AreaFile, read_area, write_area
from saearth.generate.pathnodes import (
    CompiledPaths,
    CompileOptions,
    Crossing,
    GraphNode,
    PathGraph,
    PathLimitError,
    PedEdge,
    PedGraph,
    RoadClass,
    RoadGraph,
    VehicleEdge,
    compile_paths,
    resample_polyline,
    write_path_files,
)
from saearth.model.coords import path_cell_index


def _areas(c: CompiledPaths) -> dict[int, AreaFile]:
    return {a.area: a for a in c.areas}


def _verify(c: CompiledPaths) -> dict[int, AreaFile]:
    """Every file passes the strict invariants, survives our reader and parses in rwfury."""
    areas = _areas(c)
    assert len(areas) == 64
    assert check_areas(areas, strict=True) == []
    for name, data in c.file_bytes().items():
        area_id = int(name[5:-4])
        back = read_area(data, area_id)
        assert write_area(back) == data
        assert fmt.spare_blocks_are_stock(data)
        rw = SaPathFile.from_bytes(data, area_id=area_id)
        a = areas[area_id]
        assert (len(rw.vehicle_nodes), len(rw.ped_nodes)) == (a.vehicle_count, a.ped_count)
        assert len(rw.navi_nodes) == len(a.navi) and len(rw.links) == len(a.links)
        assert rw.link_lengths == a.lengths  # rwfury's lengths are aligned; its flags are not
        rw.validate()
    return areas


def _find(areas: dict[int, AreaFile], x: float, y: float) -> tuple[int, int]:
    best = None
    for a_id, a in areas.items():
        for nid, r in enumerate(a.nodes):
            d = math.hypot(r.x / 8 - x, r.y / 8 - y)
            if best is None or d < best[0]:
                best = (d, (a_id, nid))
    assert best is not None and best[0] < 0.2, (x, y)
    return best[1]


def _link_slot(areas: dict[int, AreaFile], k: tuple[int, int], target: tuple[int, int]) -> int:
    a = areas[k[0]]
    for j in a.link_range(k[1]):
        if a.links[j] == target:
            return j
    raise AssertionError(f"{k} is not linked to {target}")


def _navi(
    areas: dict[int, AreaFile], k: tuple[int, int], target: tuple[int, int]
) -> fmt.NaviRecord:
    j = _link_slot(areas, k, target)
    na, nn = fmt.unpack_navi_link(areas[k[0]].navi_links[j])
    return areas[na].navi[nn]


def _road(
    nodes: dict[int, tuple[float, float]],
    edges: list[VehicleEdge],
    node_kw: dict[int, dict[str, bool]] | None = None,
) -> PathGraph:
    kw = node_kw or {}
    gn = {i: GraphNode(x, y, 10.0, **kw.get(i, {})) for i, (x, y) in nodes.items()}
    return PathGraph(vehicle=RoadGraph(gn, edges))


def test_empty_graph_writes_64_empty_files(tmp_path: Path) -> None:
    c = compile_paths(PathGraph())
    areas = _verify(c)
    assert all(not a.nodes and not a.links for a in areas.values())
    paths = write_path_files(c, tmp_path)
    assert len(paths) == 64
    assert all(p.stat().st_size == fmt.file_size(0, 0, 0) for p in paths)


def test_two_way_road_across_a_cell_boundary() -> None:
    # x = 0 is the line between path cells 35 and 36 (row 4).
    g = _road({1: (-100.0, 10.0), 2: (100.0, 10.0)}, [VehicleEdge(1, 2)])
    c = compile_paths(g)
    areas = _verify(c)
    west, east = path_cell_index(-1, 10), path_cell_index(1, 10)
    assert (west, east) == (35, 36)
    assert areas[west].vehicle_count > 0 and areas[east].vehicle_count > 0
    # the cross-cell link names the other file's area and node id, both ways
    w_last = max(range(areas[west].vehicle_count), key=lambda n: areas[west].nodes[n].x)
    e_first = min(range(areas[east].vehicle_count), key=lambda n: areas[east].nodes[n].x)
    assert (east, e_first) in [areas[west].links[j] for j in areas[west].link_range(w_last)]
    assert (west, w_last) in [areas[east].links[j] for j in areas[east].link_range(e_first)]
    navi = _navi(areas, (west, w_last), (east, e_first))
    assert (navi.area, navi.node) == (west, w_last)  # the lower (area, node) end owns it
    assert (navi.dx, navi.dy) == (-100, 0)  # pointing toward the owner
    assert (navi.left_lanes, navi.right_lanes) == (1, 1)
    # spacing: 200 m at 40 m = 5 links, all lengths 40
    lengths = [n for a in areas.values() for n in a.lengths]
    assert lengths == [40] * 10
    assert sum(len(a.navi) for a in areas.values()) == 5


def test_output_is_deterministic_and_independent_of_edge_order() -> None:
    nodes = {1: (-100.0, 10.0), 2: (100.0, 10.0), 3: (0.0, 200.0), 4: (300.0, -50.0)}
    edges = [
        VehicleEdge(1, 2, points=((0.0, 30.0, 10.0),)),
        VehicleEdge(2, 3, lanes_backward=0),
        VehicleEdge(2, 4, road_class=RoadClass.HIGHWAY),
    ]
    a = compile_paths(_road(nodes, edges)).file_bytes()
    b = compile_paths(_road(nodes, edges)).file_bytes()
    c = compile_paths(_road(nodes, list(reversed(edges)))).file_bytes()
    assert a == b == c


def test_one_way_lanes_are_encoded_against_the_navi_direction() -> None:
    # Eastbound one-way, two lanes, one 40 m link. Node a is emitted first (id 0) and
    # so owns the navi node; the direction points west, toward a. Traffic runs east,
    # away from the owner, which is the right-lanes field (bits 11-13): 2 << 11.
    g = _road(
        {1: (100.0, 5.0), 2: (140.0, 5.0)}, [VehicleEdge(1, 2, lanes_forward=2, lanes_backward=0)]
    )
    areas = _verify(compile_paths(g))
    cell = path_cell_index(120, 5)
    area = areas[cell]
    assert len(area.navi) == 1
    navi = area.navi[0]
    assert (navi.area, navi.node) == (cell, 0)
    assert (navi.dx, navi.dy) == (-100, 0)
    assert navi.flags == 0x1000
    assert (navi.x, navi.y) == (120 * 8, 5 * 8)


def test_one_way_pair_keeps_right() -> None:
    # A divided road: eastbound on the south carriageway, westbound on the north one.
    nodes = {1: (100.0, 0.0), 2: (160.0, 0.0), 3: (160.0, 12.0), 4: (100.0, 12.0)}
    edges = [
        VehicleEdge(1, 2, lanes_forward=2, lanes_backward=0),
        VehicleEdge(3, 4, lanes_forward=2, lanes_backward=0),
    ]
    areas = _verify(compile_paths(_road(nodes, edges)))
    for navi in (n for a in areas.values() for n in a.navi):
        # lanes moving along (dx, dy) are "left"; check travel direction per carriageway
        along = navi.left_lanes > 0
        travel_x = navi.dx if along else -navi.dx
        if navi.y == 0:
            assert travel_x > 0  # south carriageway runs east
        else:
            assert travel_x < 0  # north carriageway runs west
        assert sorted((navi.left_lanes, navi.right_lanes)) == [0, 2]


def _lit_approaches(
    areas: dict[int, AreaFile], centre: tuple[int, int]
) -> list[tuple[tuple[int, int], fmt.NaviRecord]]:
    """(far end, navi) of every link at ``centre``, for links whose light faces it."""
    out = []
    a = areas[centre[0]]
    for j in a.link_range(centre[1]):
        far = a.links[j]
        navi = _navi(areas, centre, far)
        if navi.light_behaviour:
            lit_end = (navi.area, navi.node) if navi.light_toward_owner else None
            if lit_end is None:
                lit_end = far if (navi.area, navi.node) == centre else centre
            out.append((far, navi))
            assert lit_end == centre
    return out


def _four_way(angle: float, arm: float = 60.0) -> dict[int, AreaFile]:
    nodes = {0: (100.0, 100.0)}
    for k in range(4):  # arms at angle, angle + 90, ...
        ca = math.cos(math.radians(angle + 90 * k))
        sa = math.sin(math.radians(angle + 90 * k))
        nodes[k + 1] = (100.0 + arm * ca, 100.0 + arm * sa)
    edges = [VehicleEdge(0, k) for k in (1, 2, 3, 4)]
    return _verify(compile_paths(_road(nodes, edges, {0: {"traffic_signals": True}})))


def test_four_way_junction_with_traffic_lights() -> None:
    areas = _four_way(0.0)
    centre = _find(areas, 100, 100)
    assert areas[centre[0]].nodes[centre[1]].link_count == 4
    lit = _lit_approaches(areas, centre)
    assert len(lit) == 4
    for far, navi in lit:
        r = areas[far[0]].nodes[far[1]]
        dx, dy = 100 - r.x / 8, 100 - r.y / 8
        # a stop node 16 m out: the navi node (where cars stop) sits 8 m from the centre
        assert math.hypot(dx, dy) == pytest.approx(16.0, abs=0.2)
        assert math.hypot(navi.x / 8 - 100, navi.y / 8 - 100) == pytest.approx(8.0, abs=0.2)
        assert navi.light_behaviour == (1 if abs(dy) > abs(dx) else 2)
        assert navi.light_toward_owner == ((navi.area, navi.node) == centre)
    assert {r.flood_fill for a in areas.values() for r in a.nodes} == {1}


@pytest.mark.parametrize("angle", [0.0, 20.0, 55.0, 100.0])
def test_four_way_signalised_junction_gets_two_alternating_phase_groups(angle: float) -> None:
    areas = _four_way(angle)
    centre = _find(areas, 100, 100)
    lit = _lit_approaches(areas, centre)
    assert len(lit) == 4
    by_axis: dict[int, set[int]] = {}
    for far, navi in lit:
        r = areas[far[0]].nodes[far[1]]
        axis = round(math.degrees(math.atan2(r.y / 8 - 100, r.x / 8 - 100)) % 180.0)
        by_axis.setdefault(round(axis / 90.0) % 2, set()).add(navi.light_behaviour)
    # each road keeps one phase in both directions, and the two roads differ
    assert len(by_axis) == 2
    assert all(len(v) == 1 for v in by_axis.values())
    assert {next(iter(v)) for v in by_axis.values()} == {
        signals.PHASE_NORTH_SOUTH,
        signals.PHASE_WEST_EAST,
    }
    # and the phases follow the game's orientation windows, which the light models use
    for far, navi in lit:
        r = areas[far[0]].nodes[far[1]]
        assert navi.light_behaviour == signals.phase_of_direction(100 - r.x / 8, 100 - r.y / 8)


def test_skewed_junction_still_alternates() -> None:
    # Two roads crossing at 50 degrees, both inside the north-south window (65 and 115):
    # one road must take the other phase.
    nodes = {0: (100.0, 100.0)}
    for k, ang in enumerate((65.0, 115.0, 245.0, 295.0)):
        nodes[k + 1] = (
            100.0 + 60 * math.cos(math.radians(ang)),
            100.0 + 60 * math.sin(math.radians(ang)),
        )
    edges = [VehicleEdge(0, k) for k in (1, 2, 3, 4)]
    areas = _verify(compile_paths(_road(nodes, edges, {0: {"traffic_signals": True}})))
    lit = _lit_approaches(areas, _find(areas, 100, 100))
    phases = sorted(n.light_behaviour for _, n in lit)
    assert phases == [1, 1, 2, 2]


def test_explicit_phases_are_kept_and_unlit_approaches_stay_dark() -> None:
    nodes = {0: (100.0, 100.0), 1: (160.0, 100.0), 2: (100.0, 160.0), 3: (40.0, 100.0)}
    edges = [
        VehicleEdge(1, 0, light_b=True, phase_b=1),  # an east-west road given phase 1
        VehicleEdge(0, 2, light_a=False),
        VehicleEdge(3, 0, light_b=True, phase_b=1),
    ]
    areas = _verify(compile_paths(_road(nodes, edges, {0: {"traffic_signals": True}})))
    centre = _find(areas, 100, 100)
    lit = _lit_approaches(areas, centre)
    assert sorted(n.light_behaviour for _, n in lit) == [1, 1]
    assert all(abs(areas[f[0]].nodes[f[1]].y / 8 - 100) < 0.2 for f, _ in lit)


def test_one_way_approach_is_lit_only_toward_the_junction() -> None:
    nodes = {0: (100.0, 100.0), 1: (160.0, 100.0), 2: (40.0, 100.0)}
    edges = [VehicleEdge(1, 0, lanes_backward=0), VehicleEdge(0, 2, lanes_backward=0)]
    areas = _verify(compile_paths(_road(nodes, edges, {0: {"traffic_signals": True}})))
    lit = _lit_approaches(areas, _find(areas, 100, 100))
    assert [round(areas[f[0]].nodes[f[1]].x / 8) for f, _ in lit] == [116]


def test_short_link_between_two_signals_gets_a_light_each_way() -> None:
    nodes = {0: (100.0, 100.0), 1: (120.0, 100.0), 2: (60.0, 100.0), 3: (160.0, 100.0)}
    edges = [VehicleEdge(2, 0), VehicleEdge(0, 1), VehicleEdge(1, 3)]
    sig = {"traffic_signals": True}
    areas = _verify(compile_paths(_road(nodes, edges, {0: sig, 1: sig})))
    mid = _find(areas, 110, 100)  # the 20 m link is split in the middle
    for end in ((100, 100), (120, 100)):
        lit = _lit_approaches(areas, _find(areas, *end))
        assert mid in [f for f, _ in lit]


def test_dead_end_with_parking() -> None:
    g = _road({1: (0.5, 0.5), 2: (20.5, 0.5)}, [VehicleEdge(1, 2)], {2: {"parking": True}})
    areas = _verify(compile_paths(g))
    end = _find(areas, 20.5, 0.5)
    rec = areas[end[0]].nodes[end[1]]
    assert rec.link_count == 1
    assert rec.flags & fmt.FLAG_PARKING
    other = _find(areas, 0.5, 0.5)
    assert not areas[other[0]].nodes[other[1]].flags & fmt.FLAG_PARKING


def test_disconnected_island_gets_its_own_flood_fill_id() -> None:
    nodes = {1: (-2900.0, -2900.0), 2: (-2880.0, -2900.0), 3: (2000.0, 2000.0), 4: (2030.0, 2000.0)}
    g = _road(nodes, [VehicleEdge(3, 4), VehicleEdge(1, 2)])
    areas = _verify(compile_paths(g))
    first = _find(areas, -2900, -2900)
    island = _find(areas, 2000, 2000)
    assert areas[first[0]].nodes[first[1]].flood_fill == 1  # cell 0 comes first
    assert areas[island[0]].nodes[island[1]].flood_fill == 2


def test_flags_from_road_class() -> None:
    nodes = {1: (10.0, 10.0), 2: (50.0, 10.0), 3: (90.0, 10.0)}
    edges = [
        VehicleEdge(1, 2, road_class=RoadClass.HIGHWAY, spawn_probability=7),
        VehicleEdge(2, 3, road_class=RoadClass.TRACK, roadblocks=True, median=5.0),
    ]
    areas = _verify(compile_paths(_road(nodes, edges)))
    a = _find(areas, 10, 10)
    rec = areas[a[0]].nodes[a[1]]
    assert rec.flags & fmt.FLAG_HIGHWAY and not rec.flags & fmt.FLAG_NOT_HIGHWAY
    assert rec.traffic_level == 0 and rec.spawn_probability == 7
    c = _find(areas, 90, 10)
    rec = areas[c[0]].nodes[c[1]]
    assert rec.traffic_level == 3 and rec.flags & fmt.FLAG_BIT8 and rec.flags & fmt.FLAG_ROADBLOCKS
    assert rec.width == 40
    # the junction takes the busiest traffic level of its edges and the highway bit
    j = _find(areas, 50, 10)
    rec = areas[j[0]].nodes[j[1]]
    assert rec.traffic_level == 0 and rec.flags & fmt.FLAG_HIGHWAY


def _ped_beside_road(
    crossing_z: float, signals: bool, crossing: Crossing | None = None
) -> dict[int, AreaFile]:
    road_nodes = {
        1: GraphNode(100.0, 100.0, 10.0),
        2: GraphNode(130.0, 100.0, 10.0, traffic_signals=signals),
    }
    ped_nodes = {
        10: GraphNode(100.0, 106.0, 10.0),
        11: GraphNode(130.0, 106.0, 10.0),
        12: GraphNode(125.0, 94.0, crossing_z),
    }
    ped_edges = [PedEdge(10, 11), PedEdge(11, 12, crossing=crossing)]
    g = PathGraph(RoadGraph(road_nodes, [VehicleEdge(1, 2)]), PedGraph(ped_nodes, ped_edges))
    return _verify(compile_paths(g))


def test_ped_path_beside_a_road() -> None:
    areas = _ped_beside_road(10.0, signals=False)
    cell = path_cell_index(110, 100)
    area = areas[cell]
    # the 30 m path beside the road is split at the 25 m ped spacing: 4 ped nodes
    assert area.vehicle_count == 2 and area.ped_count == 4
    flood = [r.flood_fill for r in area.nodes]
    assert flood == [1] * 6  # vehicle and ped components are numbered apart
    peds = range(area.vehicle_count, len(area.nodes))
    for n in peds:
        assert all(area.navi_links[j] == 0 for j in area.link_range(n))
        assert area.nodes[n].width == 16
        assert not area.nodes[n].flags & (fmt.FLAG_HIGHWAY | fmt.FLAG_NOT_HIGHWAY)
    beside = _find(areas, 100, 106)
    j = _link_slot(areas, beside, _find(areas, 115, 106))
    assert area.junctions[j] == 0
    cross = _link_slot(areas, _find(areas, 130, 106), _find(areas, 125, 94))
    assert area.junctions[cross] == fmt.JUNCTION_ROAD_CROSS


def test_ped_crossing_at_lights_and_under_a_bridge() -> None:
    lit = _ped_beside_road(10.0, signals=True)
    k = _link_slot(lit, _find(lit, 130, 106), _find(lit, 125, 94))
    assert lit[path_cell_index(110, 100)].junctions[k] == 3
    under = _ped_beside_road(2.0, signals=True)
    k = _link_slot(under, _find(under, 130, 106), _find(under, 125, 94))
    assert under[path_cell_index(110, 100)].junctions[k] == 0
    forced = _ped_beside_road(2.0, signals=False, crossing=Crossing.SIGNALISED)
    k = _link_slot(forced, _find(forced, 130, 106), _find(forced, 125, 94))
    assert forced[path_cell_index(110, 100)].junctions[k] == 3


def test_over_limit_cell_is_refused_with_cell_and_limit() -> None:
    # A 25 x 25 street grid at 30 m in cell 0: 1200 links, each its own navi node,
    # and no edge has a point that thinning could remove.
    nodes = {r * 25 + c: (-2990.0 + 30 * c, -2990.0 + 30 * r) for r in range(25) for c in range(25)}
    edges = [VehicleEdge(r * 25 + c, r * 25 + c + 1) for r in range(25) for c in range(24)]
    edges += [VehicleEdge(r * 25 + c, (r + 1) * 25 + c) for r in range(24) for c in range(25)]
    with pytest.raises(PathLimitError) as err:
        compile_paths(_road(nodes, edges), CompileOptions(thin=False))
    assert [(p.cell, p.limit, p.value, p.maximum) for p in err.value.problems] == [
        (0, "navi nodes", 1200, 1024)
    ]
    assert "nodes0.dat: navi nodes is 1200, the maximum is 1024" in str(err.value)
    with pytest.raises(PathLimitError):
        compile_paths(_road(nodes, edges))  # thinning cannot remove whole edges


def test_over_limit_cell_is_thinned() -> None:
    # A zig-zag of 0.6 m steps and 1.5 m amplitude: every vertex survives a 1 m tolerance.
    pts = tuple(
        (-2990.0 + 0.6 * i, -2700.0 + (1.5 if i % 2 else 0.0), 10.0) for i in range(1, 1150)
    )
    nodes = {1: (-2990.0, -2700.0), 2: (-2990.0 + 0.6 * 1150, -2700.0)}
    g = _road(nodes, [VehicleEdge(1, 2, points=pts)])
    with pytest.raises(PathLimitError):
        compile_paths(g, CompileOptions(thin=False, min_spacing=0.1))
    c = compile_paths(g, CompileOptions(min_spacing=0.1))
    areas = _verify(c)
    assert c.report.thinned_edges == 1
    assert max(len(a.navi) for a in areas.values()) <= 1024


def test_too_many_links_at_one_node() -> None:
    nodes = {0: (100.0, 100.0)}
    edges = []
    for k in range(16):
        ang = 2 * math.pi * k / 16
        nodes[k + 1] = (100.0 + 20 * math.cos(ang), 100.0 + 20 * math.sin(ang))
        edges.append(VehicleEdge(0, k + 1))
    with pytest.raises(PathLimitError, match="links at node"):
        compile_paths(_road(nodes, edges))


def test_flood_fill_overflow_prunes_smallest_components() -> None:
    nodes = {}
    edges = []
    for i in range(260):
        x, y = -2900.0 + (i % 40) * 20.0, -2900.0 + (i // 40) * 20.0
        nodes[3 * i], nodes[3 * i + 1], nodes[3 * i + 2] = (x, y), (x + 5, y), (x + 10, y)
        edges.append(VehicleEdge(3 * i, 3 * i + 1))
        if i < 255:
            edges.append(VehicleEdge(3 * i + 1, 3 * i + 2))  # 255 larger components
    c = compile_paths(_road(nodes, edges))
    areas = _verify(c)
    assert max(r.flood_fill for a in areas.values() for r in a.nodes) == 255
    assert any("dropped the 5 smallest" in n for n in c.report.notes)
    with pytest.raises(PathLimitError, match="vehicle components"):
        compile_paths(_road(nodes, edges), CompileOptions(prune_components=False))


def test_bad_input_is_rejected() -> None:
    with pytest.raises(ValueError, match="outside the core box"):
        compile_paths(_road({1: (0.0, 0.0), 2: (3100.0, 0.0)}, [VehicleEdge(1, 2)]))
    with pytest.raises(ValueError, match="does not exist"):
        compile_paths(_road({1: (0.0, 0.0)}, [VehicleEdge(1, 2)]))
    with pytest.raises(ValueError, match="more than 7 lanes"):
        compile_paths(
            _road(
                {1: (0.0, 0.0), 2: (9.0, 0.0)},
                [VehicleEdge(1, 2, lanes_forward=8, lanes_backward=0)],
            ),
            CompileOptions(max_lanes_per_direction=9),
        )


def _lanes(edge: VehicleEdge, options: CompileOptions | None = None) -> tuple[int, int, int]:
    c = compile_paths(_road({1: (10.0, 10.0), 2: (30.0, 10.0)}, [edge]), options)
    navi = next(n for a in _verify(c).values() for n in a.navi)
    return navi.left_lanes, navi.right_lanes, c.report.clamped_lanes


def test_lanes_are_clamped_to_the_stock_maximum() -> None:
    # stock: two-way links are 1 + 1, one-way links have at most 2 lanes
    assert _lanes(VehicleEdge(1, 2, lanes_forward=3, lanes_backward=3)) == (1, 1, 1)
    assert _lanes(VehicleEdge(1, 2, lanes_forward=3, lanes_backward=0)) == (0, 2, 1)
    assert _lanes(VehicleEdge(1, 2, lanes_forward=1, lanes_backward=1)) == (1, 1, 0)
    wide = CompileOptions(max_lanes_two_way=2)
    assert _lanes(VehicleEdge(1, 2, lanes_forward=3, lanes_backward=3), wide) == (2, 2, 1)


def test_link_cutting_a_cell_corner_stores_its_navi_in_the_third_cell() -> None:
    # Around the cell corner at (0, 0):
    # start north-west (cell 35), end south-east (cell 28); the midpoint (-4, -4) is
    # south-west (cell 27), a file that holds neither end.
    assert [path_cell_index(*p) for p in ((-10, 2), (2, -10), (-4, -4))] == [35, 28, 27]
    # Stock does the same: 3 stock navi nodes sit in a file that holds neither end.
    g = _road({1: (-10.0, 2.0), 2: (2.0, -10.0)}, [VehicleEdge(1, 2)])
    areas = _verify(compile_paths(g))
    assert [len(areas[c].navi) for c in (27, 28, 35)] == [1, 0, 0]
    assert areas[27].vehicle_count == 0
    assert fmt.unpack_navi_link(areas[35].navi_links[0]) == (27, 0)


def test_resample_polyline_spacing_and_tolerance() -> None:
    pts = [(0.0, 0.0, 0.0), (50.0, 0.2, 0.0), (100.0, 0.0, 0.0)]
    out = resample_polyline(pts, 30.0, 1.0, 1.0)
    assert out[0] == pts[0] and out[-1] == pts[-1]
    assert len(out) == 5  # middle vertex dropped, 100 m split into 4 x 25 m
    gaps = [math.dist(p, q) for p, q in itertools.pairwise(out)]
    assert max(gaps) <= 30.0
    kept = resample_polyline(pts, 250.0, None, 1.0)
    assert kept == pts


def test_writer_refuses_values_that_do_not_fit() -> None:
    area = AreaFile(area=0, vehicle_count=1)
    area.nodes.append(fmt.NodeRecord(0, 0, 0, 0, 0, 0, 0, 300, 0))
    with pytest.raises(fmt.PathFormatError):
        write_area(area)
    with pytest.raises(fmt.PathFormatError):
        fmt.pack_navi_link(64, 0)


def test_a_path_node_1_m_past_the_box_edge_is_clamped_onto_it() -> None:
    # Bellefonte, 2026-11-27: path_cell_index raised for points just outside the box.
    # A node must exist for its links, so one just past the edge moves onto it.
    c = compile_paths(_road({1: (2950.0, 0.0), 2: (3001.0, 0.0)}, [VehicleEdge(1, 2)]))
    areas = _verify(c)
    xs = [r.x for a in areas.values() for r in a.nodes]
    assert max(xs) <= 3000 * 8
    assert any("moved onto it" in n for n in c.report.notes)
    # Nothing near the edge: the same graph object is compiled, no note.
    plain = compile_paths(_road({1: (0.0, 0.0), 2: (50.0, 0.0)}, [VehicleEdge(1, 2)]))
    assert not any("moved onto it" in n for n in plain.report.notes)
