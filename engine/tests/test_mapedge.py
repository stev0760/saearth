"""The map edge's guards (saearth.generate.mapedge, docs/spikes/34): crossings, the
perimeter's barriers, the wall and apron, traffic paths cut short, the audit."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from saearth.generate import mapedge, pathnodes
from saearth.generate.mapedge import Ground
from saearth.model.coords import CORE_HALF_M
from saearth.model.roadgraph import Mode, RoadEdge, RoadGraph, RoadNode
from saearth.writers import mapsettings

HALF = CORE_HALF_M


def flat(z: float = 50.0) -> Ground:
    def ground(x: Any, y: Any) -> Any:
        return np.full(np.shape(np.asarray(x, dtype=float)), z, dtype=float)

    return ground


def _edge(
    eid: str, pts: Any, highway: str = "primary", width: float = 8.0, oneway: bool = False
) -> RoadEdge:
    mode: Mode = "pedestrian" if highway in ("footway", "path") else "vehicle"
    return RoadEdge(
        id=eid,
        start=f"{eid}a",
        end=f"{eid}b",
        points=tuple(pts),
        highway=highway,
        mode=mode,
        lanes_forward=1 if mode == "vehicle" else 0,
        lanes_backward=0 if (oneway or mode != "vehicle") else 1,
        width_m=width,
        width_source="tag",
        oneway=oneway,
        speed_kmh=50.0,
    )


def _graph(*edges: RoadEdge) -> RoadGraph:
    nodes = []
    for e in edges:
        nodes.append(RoadNode(e.start, *e.points[0]))
        nodes.append(RoadNode(e.end, *e.points[-1]))
    return RoadGraph(tuple(nodes), tuple(edges))


def test_crossings_by_kind_and_direction() -> None:
    g = _graph(
        _edge("main", [(2000.0, 100.0), (HALF, 100.0)]),
        _edge("lane", [(-HALF, -500.0), (-2900.0, -480.0)], "residential", 6.0),
        _edge("walk", [(1000.0, HALF), (1000.0, 2900.0)], "footway", 2.0),
        _edge("inside", [(0.0, 0.0), (100.0, 0.0)]),
    )
    beds = [("bed", np.array([[0.0, -2900.0], [0.0, -3900.0]]), 4.6, True)]
    rects = [(-100.0, -2998.0, 100.0, -2900.0, 40.0)]
    got = {c.feature: c for c in mapedge.find_crossings(g, beds, rects)}
    assert set(got) == {"main", "lane", "walk", "bed", "water:south:2900"}
    assert got["main"].side == "east" and got["main"].group == "main"
    assert math.isclose(got["main"].dx, -1.0) and abs(got["main"].dy) < 1e-9
    assert got["lane"].side == "west" and got["lane"].group == "minor" and got["lane"].dx > 0
    assert got["walk"].kind == "path" and got["walk"].side == "north"
    assert got["bed"].group == "rail_route" and got["bed"].dy > 0
    assert got["water:south:2900"].group == "water"


def test_flat_land_is_fenced_and_walled_all_round() -> None:
    plan = mapedge.plan_edge(flat())
    cov = plan.coverage()
    assert cov["unwalled"] == 0.0
    assert math.isclose(cov["walled"], 4 * 2 * HALF)
    assert math.isclose(cov.get("edge_wood", 0.0), 4 * 2 * HALF)
    assert plan.sea_sides == ()
    # Fences run corner to corner of the fence square, sampled about every 2 m.
    total = sum(r.length_m for r in plan.fences)
    side = 2 * (HALF - plan.style.fence_inset_m)
    assert math.isclose(total, 4 * side, rel_tol=1e-6)


def test_road_gap_block_and_safe_point() -> None:
    g = _graph(_edge("main", [(2000.0, 100.0), (HALF, 100.0)], width=10.0))
    plan = mapedge.plan_edge(flat(), graph=g)
    east = [r for r in plan.fences if r.feature == "edge:east"]
    # The east fence is cut round the road: no fence point within the carriageway.
    for r in east:
        ys = np.asarray(r.points)[:, 1]
        assert not np.any(np.abs(ys - 100.0) < 5.0)
    barriers = [b for b in plan.blocks if b.role == "barrier"]
    assert len(barriers) == 1 and barriers[0].model == "helix_barrier"
    assert math.isclose(barriers[0].x, HALF - plan.style.block_inset_m)
    # Long side across the road (the road runs east-west: across is north-south).
    assert math.isclose(abs(math.sin(math.radians(barriers[0].heading_deg))), 1.0, abs_tol=1e-9)
    assert plan.safe_points and plan.safe_points[0][0] < HALF - plan.style.vehicle_path_end_m


def test_divided_road_gets_one_closure() -> None:
    g = _graph(
        _edge("a", [(2000.0, 100.0), (HALF, 100.0)], "motorway", 8.0, oneway=True),
        _edge("b", [(HALF, 113.0), (2000.0, 113.0)], "motorway", 8.0, oneway=True),
    )
    plan = mapedge.plan_edge(flat(), graph=g)
    barriers = [b for b in plan.blocks if b.role == "barrier"]
    assert len(barriers) == 1
    assert 100.0 < barriers[0].y < 113.0


def test_open_sea_side_is_left_open() -> None:
    rects = [(-HALF + 2, -HALF + 2, HALF - 2, -2500.0, 0.0)]
    plan = mapedge.plan_edge(flat(), water_rects=rects)
    assert plan.sea_sides == ("south",)
    south = [s for s in plan.segments if s.side == "south"]
    assert all(not s.walled and s.guard == "none" for s in south)
    st = mapedge.edge_structures(plan, flat())
    # No wall face stands along the south edge.
    for c in st.collision.values():
        pos = c.positions.reshape(-1, 3, 3)
        steep = np.abs(np.cross(pos[:, 1] - pos[:, 0], pos[:, 2] - pos[:, 0])[:, 2]) < 1e-6
        assert not np.any(steep & (pos[:, :, 1].max(axis=1) < -HALF + 10))


def test_inland_water_keeps_the_wall_and_drops_the_fence() -> None:
    rects = [(-50.0, -HALF + 2, 50.0, -2900.0, 40.0)]
    plan = mapedge.plan_edge(flat(30.0), water_rects=rects)
    wet = [s for s in plan.segments if s.side == "south" and s.cover == "water"]
    assert wet and all(s.walled and s.guard == "natural" for s in wet)


def test_cliff_rising_outward_is_a_natural_barrier() -> None:
    def ground(x: Any, y: Any) -> Any:
        x = np.asarray(x, dtype=float)
        return 50.0 + np.clip(x - (HALF - 10.0), 0, None) * 3.0  # 72 degrees up to the east

    plan = mapedge.plan_edge(ground)
    east = [s for s in plan.segments if s.side == "east"]
    assert all(s.cover == "cliff" and s.walled for s in east)


def test_wall_apron_and_audit_close_the_perimeter() -> None:
    plan = mapedge.plan_edge(flat())
    st = mapedge.edge_structures(plan, flat(), fence=False)
    meshes = [(c.positions, c.triangles) for c in st.collision.values()]
    res = mapedge.audit_walls(meshes, flat(), step_m=25.0)
    assert res["open_m"] == 0.0 and res["blocked"] == res["probes"] > 0
    # Wall faces reach wall_height_m above the ground.
    allz = np.concatenate([c.positions[:, 2] for c in st.collision.values()])
    assert allz.max() >= 50.0 + plan.style.wall_height_m - 1e-6
    # The apron reaches past the edge.
    allx = np.concatenate([c.positions[:, 0] for c in st.collision.values()])
    assert allx.max() >= HALF + plan.style.apron_m - 1e-6
    # A hole in the wall shows up: drop one east tile's collision.
    east_tile = next(k for k, c in st.collision.items() if c.positions[:, 0].min() > HALF - 10)
    holed = [(c.positions, c.triangles) for k, c in st.collision.items() if k != east_tile]
    res2 = mapedge.audit_walls(holed, flat(), step_m=25.0)
    assert res2["open_m"] > 0 and any(s == "east" for s, _, _ in res2["open_stretches"])


def test_fences_are_drawn_and_collided() -> None:
    plan = mapedge.plan_edge(flat())
    st = mapedge.edge_structures(plan, flat())
    assert st.triangles > 0
    assert set(st.looks) <= {f"fence_{k}" for k in mapedge.FENCE_LOOKS}
    assert set(st.looks.values()) <= set(mapedge.FENCE_LOOKS.values())


def test_place_blocks_turns_models_long_along_y() -> None:
    g = _graph(_edge("lane", [(2000.0, 100.0), (HALF, 100.0)], "residential", 6.0))
    plan = mapedge.plan_edge(flat(), graph=g)
    boxes = {
        "Gdyn_barrier17": (998, (-0.1, -5.0, -0.3, 0.1, 5.0, 0.4)),  # long along y
        "ws_roadwarning_02": (1322, (-0.05, -0.4, -1.5, 0.05, 0.4, 1.5)),
        "trafficcone": (1238, (-0.3, -0.3, -0.3, 0.3, 0.3, 0.5)),
    }
    placed, missing = mapedge.place_blocks(plan, boxes, flat(10.0))
    assert missing == ()
    barrier = next(p for p in placed if p.role == "barrier")
    # The road runs east-west, so the barrier's long axis (its y) must run north-south:
    # its heading turns y onto north-south, i.e. heading 0 or 180.
    assert min(abs(barrier.heading_deg % 180.0), abs(barrier.heading_deg % 180.0 - 180.0)) < 1e-6
    assert math.isclose(barrier.z, 10.3)


def test_trim_paths_cuts_and_links_one_way_pairs() -> None:
    nodes = {
        0: pathnodes.GraphNode(2000.0, 0.0, 10.0),
        1: pathnodes.GraphNode(HALF, 0.0, 10.0),
        2: pathnodes.GraphNode(HALF, 14.0, 10.0),
        3: pathnodes.GraphNode(2000.0, 14.0, 10.0),
        4: pathnodes.GraphNode(0.0, 0.0, 10.0),
        5: pathnodes.GraphNode(100.0, 0.0, 10.0),
    }
    edges = [
        pathnodes.VehicleEdge(0, 1, lanes_forward=1, lanes_backward=0),  # out
        pathnodes.VehicleEdge(2, 3, lanes_forward=1, lanes_backward=0),  # in
        pathnodes.VehicleEdge(3, 0, lanes_forward=1, lanes_backward=0),  # the town between
        pathnodes.VehicleEdge(4, 5),
    ]
    pg = pathnodes.PathGraph(vehicle=pathnodes.RoadGraph(nodes=nodes, edges=edges))
    new, note = mapedge.trim_paths(pg)
    lim = HALF - mapedge.DEFAULT_STYLE.vehicle_path_end_m
    assert all(max(abs(n.x), abs(n.y)) <= lim + 1e-6 for n in new.vehicle.nodes.values())
    links = [e for e in new.vehicle.edges if e.a not in nodes or e.b not in nodes]
    assert len(new.vehicle.edges) == 5 and "1 turn-round links" in note
    turn = new.vehicle.edges[-1]
    a, b = new.vehicle.nodes[turn.a], new.vehicle.nodes[turn.b]
    assert math.isclose(a.x, lim) and math.isclose(b.x, lim) and a.y < b.y
    assert links


def test_turn_round_is_a_u_turn_bulging_towards_the_edge() -> None:
    nodes = {
        0: pathnodes.GraphNode(2000.0, 0.0, 10.0),
        1: pathnodes.GraphNode(HALF, 0.0, 10.0),
        2: pathnodes.GraphNode(HALF, 14.0, 10.0),
        3: pathnodes.GraphNode(2000.0, 14.0, 10.0),
    }
    edges = [
        pathnodes.VehicleEdge(0, 1, lanes_forward=1, lanes_backward=0),
        pathnodes.VehicleEdge(2, 3, lanes_forward=1, lanes_backward=0),
        pathnodes.VehicleEdge(3, 0, lanes_forward=1, lanes_backward=0),
    ]
    pg = pathnodes.PathGraph(vehicle=pathnodes.RoadGraph(nodes=nodes, edges=edges))
    new, _ = mapedge.trim_paths(pg)
    lim = HALF - mapedge.DEFAULT_STYLE.vehicle_path_end_m
    turn = new.vehicle.edges[-1]
    xs = [p[0] for p in turn.points]
    ys = [p[1] for p in turn.points]
    # a half circle across the 14 m median, ahead of the path ends, short of the block
    assert len(turn.points) >= 5
    assert max(xs) > lim + 5.0 and max(xs) < HALF - mapedge.DEFAULT_STYLE.block_inset_m
    assert ys == sorted(ys) and min(ys) > 0.0 and max(ys) < 14.0


def test_one_way_stub_without_a_way_back_loses_its_traffic() -> None:
    nodes = {
        0: pathnodes.GraphNode(2000.0, 0.0, 10.0),
        1: pathnodes.GraphNode(HALF, 0.0, 10.0),
        2: pathnodes.GraphNode(2000.0, 30.0, 10.0),
        3: pathnodes.GraphNode(HALF, 30.0, 10.0),
        6: pathnodes.GraphNode(1900.0, 0.0, 10.0),
        7: pathnodes.GraphNode(1900.0, 100.0, 10.0),
    }
    edges = [
        pathnodes.VehicleEdge(6, 0, lanes_forward=1, lanes_backward=0),  # feeds the exit
        pathnodes.VehicleEdge(0, 1, lanes_forward=1, lanes_backward=0),  # out, no partner
        pathnodes.VehicleEdge(2, 3),  # a two-way road beside it: a dead end, fine
        pathnodes.VehicleEdge(6, 7),  # the road the exit leaves from
    ]
    pg = pathnodes.PathGraph(vehicle=pathnodes.RoadGraph(nodes=nodes, edges=edges))
    new, note = mapedge.trim_paths(pg)
    assert "0 turn-round links, 2 one-way stub links" in note
    kept = {(e.a, e.b) for e in new.vehicle.edges}
    assert (6, 7) in kept and (6, 0) not in kept
    assert len(new.vehicle.edges) == 2  # the two-way road (cut) and the road at 6


def test_no_turn_round_between_two_bridge_decks() -> None:
    nodes = {
        0: pathnodes.GraphNode(2000.0, 0.0, 10.0),
        1: pathnodes.GraphNode(HALF, 0.0, 10.0),
        2: pathnodes.GraphNode(HALF, 14.0, 10.0),
        3: pathnodes.GraphNode(2000.0, 14.0, 10.0),
        5: pathnodes.GraphNode(1800.0, 0.0, 10.0),
    }
    edges = [
        pathnodes.VehicleEdge(0, 1, lanes_forward=1, lanes_backward=0, bridge=True),
        pathnodes.VehicleEdge(2, 3, lanes_forward=1, lanes_backward=0, bridge=True),
        pathnodes.VehicleEdge(3, 0, lanes_forward=1, lanes_backward=0),
        pathnodes.VehicleEdge(0, 5),  # the town
    ]
    pg = pathnodes.PathGraph(vehicle=pathnodes.RoadGraph(nodes=nodes, edges=edges))
    new, note = mapedge.trim_paths(pg)
    assert "0 turn-round links" in note
    # the outbound deck is out of traffic; the inbound one still brings cars in
    assert [(e.a, e.b) for e in new.vehicle.edges if e.b == 3]
    assert [(e.a, e.b) for e in new.vehicle.edges if e.a == 0] == [(0, 5)]


def test_keep_edges_cover_fence_and_blocks() -> None:
    g = _graph(_edge("main", [(2000.0, 100.0), (HALF, 100.0)]))
    plan = mapedge.plan_edge(flat(), graph=g)
    keep = mapedge.keep_edges(plan)
    assert len(keep) == len(plan.fences) + len(plan.blocks)
    assert all(e.highway == "edge" for e in keep)


def test_plan_is_deterministic() -> None:
    g = _graph(
        _edge("main", [(2000.0, 100.0), (HALF, 100.0)]),
        _edge("lane", [(-HALF, -500.0), (-2900.0, -480.0)], "residential", 6.0),
    )
    a = mapedge.plan_edge(flat(), graph=g)
    b = mapedge.plan_edge(flat(), graph=g)
    assert a.crossings == b.crossings and a.blocks == b.blocks and a.segments == b.segments


def test_edge_settings_round_trip() -> None:
    e = mapsettings.EdgeSettings(
        True,
        sea_sides=("east", "south"),
        floor_z=12.5,
        safe_points=((100.0, -2900.0, 41.5, 180.0), (-2900.0, 0.0, 60.0, -90.0)),
    )
    s = mapsettings.MapSettings(edge=e)
    text = mapsettings.settings_text(s)
    assert "[edge]" in text and "safe2=-2900,0,60,-90" in text
    assert mapsettings.read_settings(text) == s
    # Off: no section, and it reads back as off.
    plain = mapsettings.settings_text(mapsettings.MapSettings())
    assert "[edge]" not in plain
    assert mapsettings.read_settings(plain).edge == mapsettings.EdgeSettings()


def test_edge_settings_refuse_bad_values() -> None:
    import pytest

    with pytest.raises(mapsettings.MapSettingsError):
        mapsettings.settings_text(
            mapsettings.MapSettings(edge=mapsettings.EdgeSettings(True, sea_sides=("up",)))
        )
    with pytest.raises(mapsettings.MapSettingsError):
        mapsettings.settings_text(
            mapsettings.MapSettings(edge=mapsettings.EdgeSettings(True, min_x=10.0, max_x=0.0))
        )


def test_wooded_edge_without_fence_when_the_thicket_hides_it() -> None:
    # The south half of the map is woods, the north half open (owner, 2026-11-27: the
    # thicket is enough in woods). The invisible wall stays all round.
    from saearth.generate.surfaces import Surface

    n = round(2 * HALF / 12.5)
    surfaces = np.full((n, n), int(Surface.FIELD), dtype=np.int16)
    surfaces[: n // 2, :] = int(Surface.WOOD)
    fenced = mapedge.plan_edge(flat(), surfaces=surfaces)
    open_ = mapedge.plan_edge(flat(), surfaces=surfaces, forest_fence=False)
    assert fenced.segments != open_.segments
    forest = [s for s in open_.segments if s.cover == "forest"]
    assert forest and all(s.guard == "thicket" and s.walled for s in forest)
    assert all(s.guard == "edge_wood" for s in open_.segments if s.cover == "open")
    cov = open_.coverage()
    assert cov["unwalled"] == 0.0 and cov["thicket"] > 0
    # No fence on the south side, nor on the wooded halves of east and west.
    assert not any(r.feature == "edge:south" for r in open_.fences)
    for r in open_.fences:
        assert (np.asarray(r.points)[:, 1] >= -1.0).all()
    # The wall still closes the whole perimeter.
    st = mapedge.edge_structures(open_, flat())
    meshes = [(c.positions, c.triangles) for c in st.collision.values()]
    res = mapedge.audit_walls(meshes, flat(), step_m=25.0)
    assert res["open_m"] == 0.0 and res["blocked"] == res["probes"] > 0
    # The keep-outs follow the fences that are drawn.
    keep = mapedge.keep_edges(open_)
    assert not any(k.id.startswith("edge:south") for k in keep)


def test_a_path_gate_needs_a_fence_beside_it() -> None:
    g = _graph(_edge("walk", [(1000.0, 2000.0), (1000.0, HALF)], "footway", 2.0))
    fenced = mapedge.plan_edge(flat(), graph=g)
    assert any(b.feature == "walk" and b.model == "bar_barriergate1" for b in fenced.blocks)

    def cliff(x: Any, y: Any) -> Any:
        y = np.asarray(y, dtype=float)
        return 50.0 + np.maximum(0.0, y - (HALF - 30.0)) * 5.0

    lone = mapedge.plan_edge(cliff, graph=g)
    assert not any(b.feature == "walk" for b in lone.blocks)


def test_a_block_across_a_slope_sinks_instead_of_floating() -> None:
    g = _graph(_edge("lane", [(2000.0, 100.0), (HALF, 100.0)], "residential", 6.0))
    plan = mapedge.plan_edge(flat(), graph=g)
    boxes = {
        "Gdyn_barrier17": (998, (-0.1, -5.0, -0.3, 0.1, 5.0, 0.4)),
        "ws_roadwarning_02": (1322, (-0.05, -0.4, -1.5, 0.05, 0.4, 1.5)),
        "trafficcone": (1238, (-0.3, -0.3, -0.3, 0.3, 0.3, 0.5)),
    }

    def slope(x: Any, y: Any) -> Any:  # rises 0.5 m per metre northwards
        return 10.0 + 0.5 * (np.asarray(y, dtype=float) - 100.0)

    placed, _ = mapedge.place_blocks(plan, boxes, slope)
    barrier = next(p for p in placed if p.role == "barrier")
    # 10 m long across the slope: its ends are 2.5 m below and above the centre; the
    # base stands on the low end (7.5 m), never floating over it.
    assert math.isclose(barrier.z, 7.5 + 0.3, abs_tol=1e-6)
