"""Tunnels keep their hill, deep cuts are not dug, track leftovers, disused lines, route
bridges and roads under rail bridges (docs/spikes/54-five-map-faults.md)."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from saearth.generate import bridges, rail, railbed
from saearth.generate._roadgrade import GridSpec
from saearth.model.roadgraph import RoadEdge

F64 = NDArray[np.float64]

OPTS = rail.RailOptions(play_half_m=1000.0, coord_limit_m=1900.0, run_out_m=600.0)
HILL_X = (-200.0, 200.0)


def hill(x: F64, y: F64) -> F64:
    """Flat at 100 m with a 120 m high ridge between x -200 and 200 (steep sides)."""
    x = np.asarray(x, dtype=np.float64)
    inside = np.clip(1.0 - np.maximum(np.abs(x) - 150.0, 0.0) / 50.0, 0.0, 1.0)
    out: F64 = 100.0 + 120.0 * inside + 0.0 * np.asarray(y)
    return out


def flat(x: F64, y: F64) -> F64:
    out: F64 = np.full_like(np.asarray(x, dtype=np.float64), 100.0)
    return out


def way(wid: str, pts: list[tuple[float, float]], refs: list[str], **kw: object) -> rail.RailWay:
    return rail.RailWay(wid, tuple(refs), tuple(pts), str(kw.pop("railway", "rail")), **kw)  # type: ignore[arg-type]


def through_hill(tunnel: bool) -> list[rail.RailWay]:
    return [
        way("osm:way/1", [(-1500.0, 0.0), (-210.0, 0.0)], ["a", "p"], usage="main"),
        way("osm:way/2", [(-210.0, 0.0), (210.0, 0.0)], ["p", "q"], usage="main", tunnel=tunnel),
        way("osm:way/3", [(210.0, 0.0), (1500.0, 0.0)], ["q", "b"], usage="main"),
    ]


def grid(fn) -> tuple[NDArray[np.float64], float, tuple[float, float]]:  # type: ignore[no-untyped-def]
    spacing = 12.5
    origin = (-1000.0, -200.0)
    xs = origin[0] + np.arange(161) * spacing
    ys = origin[1] + np.arange(33) * spacing
    gx, gy = np.meshgrid(xs, ys)
    return fn(gx, gy), spacing, origin


def test_a_mapped_tunnel_keeps_its_hill_and_gets_two_portals() -> None:
    plan = rail.plan_rail(through_hill(True), hill, options=OPTS)
    route_beds = [b for b in plan.beds if b.on_route]
    assert len(route_beds) == 2
    for b in route_beds:
        xs = np.asarray(b.points)[:, 0]
        assert not np.any((xs > -190.0) & (xs < 190.0)), "no bed inside the tunnel"
    assert len(plan.portals) == 2
    assert {round(p.dx) for p in plan.portals} == {1, -1}
    # The train still runs through: the track file covers the whole line.
    node_x = [n.x for n in plan.track_files["tracks.dat"].nodes]
    assert min(node_x) < -900 and max(node_x) > 900
    h, spacing, origin = grid(hill)
    g = railbed.grade_beds(h, spacing, origin, plan.beds, portals=plan.portals)
    assert g.max_cut_m < 15.0  # only the approach cuttings, never the ridge
    ridge = np.abs(origin[0] + np.arange(h.shape[1]) * spacing) < 150.0
    assert np.allclose(g.heights[:, ridge], h[:, ridge])


def test_without_the_tunnel_tag_a_deep_cut_is_kept_as_a_tunnel_and_reported() -> None:
    plan = rail.plan_rail(through_hill(False), hill, options=OPTS)
    assert any(f.kind == "rail_cut_too_deep" for f in plan.findings)
    assert len(plan.portals) == 2
    h, spacing, origin = grid(hill)
    g = railbed.grade_beds(h, spacing, origin, plan.beds, portals=plan.portals)
    assert g.max_cut_m <= OPTS.cut_cap_m + 1.0


def test_a_tunnel_with_no_hill_over_it_is_open_track() -> None:
    plan = rail.plan_rail(through_hill(True), flat, options=OPTS)
    assert plan.portals == ()
    assert plan.stats["tunnels_held"] == []
    assert len([b for b in plan.beds if b.on_route]) == 1


def test_a_short_track_leftover_is_not_drawn_unless_it_joins_an_old_line() -> None:
    main = way("osm:way/1", [(-1500.0, 0.0), (1500.0, 0.0)], ["a", "b"], usage="main")
    stub = way("osm:way/9", [(0.0, 300.0), (80.0, 300.0)], ["s0", "s1"], usage=None)
    plan = rail.plan_rail([main, stub], flat, options=OPTS)
    assert all("osm:way/9" not in b.edges[0] for b in plan.beds if not b.on_route)
    assert any(f.kind == "rail_fragment_not_drawn" for f in plan.findings)
    old = way("osm:way/8", [(80.0, 300.0), (900.0, 300.0)], ["s1", "o1"], railway="disused")
    plan2 = rail.plan_rail([main, stub, old], flat, options=OPTS)
    kinds = {b.cls for b in plan2.beds if not b.on_route}
    assert "disused" in kinds
    assert any(b.edges[0].startswith("osm:way/9") for b in plan2.beds if not b.on_route)
    assert not any(f.kind == "rail_fragment_not_drawn" for f in plan2.findings)


def test_a_disused_line_is_drawn_on_the_ground_with_no_crossing_and_no_grading() -> None:
    from saearth.model.roadgraph import RoadGraph, RoadNode

    main = way("osm:way/1", [(-1500.0, 0.0), (1500.0, 0.0)], ["a", "b"], usage="main")
    old = way("osm:way/8", [(-500.0, 300.0), (500.0, 300.0)], ["o0", "o1"], railway="abandoned")
    road = RoadEdge(
        id="r#0",
        start="r:a",
        end="r:b",
        points=((0.0, 200.0), (0.0, 400.0)),
        highway="residential",
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=8.0,
        width_source="default",
        oneway=False,
        speed_kmh=40.0,
    )
    roads = RoadGraph((RoadNode("r:a", 0.0, 200.0), RoadNode("r:b", 0.0, 400.0)), (road,))
    plan = rail.plan_rail([main, old], flat, roads=roads, options=OPTS)
    assert not plan.crossings and not plan.separated
    olds = [b for b in plan.beds if b.cls == "disused"]
    assert len(olds) == 1
    assert plan.route is not None and "osm:way/8" not in plan.route.line
    h = np.full((40, 40), 100.0)
    h[20, 20] = 90.0
    g = railbed.grade_beds(h, 12.5, (-250.0, 50.0), olds)
    assert g.changed_nodes == 0
    assert railbed.keep_out_edges(olds) == ()
    draped = railbed.drape_beds(olds, h, 12.5, (-250.0, 50.0))
    assert all(abs(z - 100.0) < 11.0 for _, _, z in draped[0].points)
    meshes = railbed.bed_meshes(draped)
    assert meshes.old_triangles > 0 and meshes.triangles == 0


def test_a_route_bridge_is_a_deck_and_the_approaches_do_not_fill_under_it() -> None:
    ways = [
        way("osm:way/1", [(-1500.0, 0.0), (-20.0, 0.0)], ["a", "p"], usage="main"),
        way("osm:way/2", [(-20.0, 0.0), (20.0, 0.0)], ["p", "q"], usage="main", bridge=True),
        way("osm:way/3", [(20.0, 0.0), (1500.0, 0.0)], ["q", "b"], usage="main"),
    ]
    plan = rail.plan_rail(ways, flat, options=OPTS)
    decks = [b for b in plan.beds if b.bridge]
    assert len(decks) == 1 and decks[0].on_route
    assert len(bridges.rail_bridges_from_beds(decks)) == 1
    # A road cut 8 m deep under the deck stays cut.
    spacing, origin = 12.5, (-200.0, -100.0)
    h = np.full((17, 33), 100.0)
    xs = origin[0] + np.arange(33) * spacing
    h[:, np.abs(xs) < 1.0] = 92.0
    g = railbed.grade_beds(h, spacing, origin, plan.beds)
    col = int(np.argmin(np.abs(xs)))
    assert np.allclose(g.heights[:, col], 92.0)


def test_a_road_under_a_low_rail_bridge_is_lowered_or_reported() -> None:
    deck = rail.BedLine(
        "rail-bed:x",
        ("rx#0",),
        ((-20.0, 0.0, 101.0), (20.0, 0.0, 101.0)),
        4.6,
        "main",
        True,
        bridge=True,
    )
    road = RoadEdge(
        id="r#0",
        start="r:a",
        end="r:b",
        points=((0.0, -50.0), (0.0, 50.0)),
        highway="residential",
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=8.0,
        width_source="default",
        oneway=False,
        speed_kmh=40.0,
    )
    got = railbed.underpasses([("r#0", "rx#0", "rail")], {"r#0": road}, [deck], flat)
    assert len(got) == 1 and got[0].pin is not None
    assert abs(got[0].pin.z - (101.0 - 1.4 - 5.0)) < 1e-6
    high = rail.BedLine(
        "rail-bed:x",
        ("rx#0",),
        ((-20.0, 0.0, 95.0), (20.0, 0.0, 95.0)),
        4.6,
        "main",
        True,
        bridge=True,
    )
    got = railbed.underpasses([("r#0", "rx#0", "rail")], {"r#0": road}, [high], flat)
    assert len(got) == 1 and got[0].pin is None
    # Left short: that deck gets no parapets across the road.
    assert got[0].bed == "rail-bed:x"


def test_portal_headwall_has_an_open_bore_and_a_wall_round_it() -> None:
    portal = rail.RailPortal("portal:t", 0.0, 0.0, 100.0, 1.0, 0.0, 4.6, "osm:way/2")
    h = np.full((41, 41), 100.0)
    spec = GridSpec(12.5, -250.0, -250.0, 41, 41)
    b = bridges._Builder((-3000.0, 3000.0), 250.0)
    assert bridges._portal_walls(b, [portal], bridges._Ground(h, spec)) == 1
    tiles, coll = b.finish()
    cpos = np.concatenate([c.positions for c in coll.values()]).reshape(-1, 3, 3)
    # No collision triangle covers the bore (x = 0 plane, |y| < 2.3, 100 < z < 106.5).
    centre = cpos.mean(axis=1)
    in_bore = (np.abs(centre[:, 0]) < 0.1) & (np.abs(centre[:, 1]) < 2.0) & (centre[:, 2] < 106.0)
    assert not in_bore.any()
    assert cpos[:, :, 2].max() >= 108.0
    assert sum(t.triangles.shape[0] for t in tiles.values()) > len(cpos)
