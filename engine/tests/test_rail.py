"""Railway stage (``saearth.generate.rail``) on synthetic data."""

from __future__ import annotations

import itertools
import math

import numpy as np
from numpy.typing import NDArray

from saearth.generate import rail
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from saearth.writers import tracks as trk

F64 = NDArray[np.float64]
OPTS = rail.RailOptions(play_half_m=1000.0, coord_limit_m=1900.0, run_out_m=600.0)


def flat(x: F64, y: F64) -> F64:
    out: F64 = np.full_like(x, 100.0)
    return out


def way(
    wid: str,
    pts: list[tuple[float, float]],
    *,
    usage: str | None = "main",
    service: str | None = None,
    refs: list[str] | None = None,
    bridge: bool = False,
    railway: str = "rail",
) -> rail.RailWay:
    r = refs or [f"{wid}:n{i}" for i in range(len(pts))]
    return rail.RailWay(
        wid, tuple(r), tuple(pts), railway, usage=usage, service=service, bridge=bridge
    )


def line_ways() -> list[rail.RailWay]:
    """A main line across the box west to east with a gentle curve, in two ways sharing
    node 'j', and a siding leaving at 'j'."""
    west = [(-1500.0, 0.0), (-500.0, 0.0), (0.0, 0.0)]
    east = [(0.0, 0.0), (400.0, 30.0), (800.0, 100.0), (1500.0, 250.0)]
    siding = [(0.0, 0.0), (100.0, -8.0), (300.0, -10.0)]
    return [
        way("osm:way/2", east, refs=["j", "e1", "e2", "e3"]),
        way("osm:way/1", west, refs=["w0", "w1", "j"]),
        way("osm:way/3", siding, usage=None, service="siding", refs=["j", "s1", "s2"]),
    ]


def road(eid: str, a: tuple[float, float], b: tuple[float, float], **kw: object) -> RoadEdge:
    return RoadEdge(
        id=eid,
        start=f"{eid}:a",
        end=f"{eid}:b",
        points=(a, b),
        highway="residential",
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=8.0,
        width_source="default",
        oneway=False,
        speed_kmh=40.0,
        **kw,  # type: ignore[arg-type]
    )


def graph_of(*edges: RoadEdge) -> RoadGraph:
    nodes = []
    for e in edges:
        nodes.append(RoadNode(e.start, *e.points[0]))
        nodes.append(RoadNode(e.end, *e.points[-1]))
    return RoadGraph(tuple(sorted(nodes, key=lambda n: n.id)), tuple(edges))


def test_classify() -> None:
    assert rail.classify(way("a", [(0, 0), (1, 0)])) == "main"
    assert rail.classify(way("a", [(0, 0), (1, 0)], usage="branch")) == "branch"
    assert rail.classify(way("a", [(0, 0), (1, 0)], usage=None)) == "line"
    assert rail.classify(way("a", [(0, 0), (1, 0)], service="yard")) == "yard"
    assert rail.classify(way("a", [(0, 0), (1, 0)], usage="industrial")) == "spur"
    assert rail.classify(way("a", [(0, 0), (1, 0)], railway="abandoned")) == "disused"
    assert rail.classify(way("a", [(0, 0), (1, 0)], railway="disused")) == "disused"
    assert rail.classify(way("a", [(0, 0), (1, 0)], railway="razed")) == "inactive"
    assert rail.classify(way("a", [(0, 0), (1, 0)], railway="tram")) == "tram"


def test_ways_join_into_one_main_line_and_the_siding_stays_off_it() -> None:
    g = rail.build_rail_graph(line_ways())
    lines = rail.build_lines(g, OPTS)
    assert len(lines) == 1
    main = lines[0]
    assert {e for e, _ in main.edges} == {"osm:way/1#0", "osm:way/2#0"}
    assert main.points[0][0] < main.points[-1][0] or main.points[0][0] > main.points[-1][0]
    assert main.core_length_m > 1900


def test_there_and_back_route_is_a_valid_track() -> None:
    plan = rail.plan_rail(line_ways(), flat, options=OPTS)
    r = plan.route
    assert r is not None and r.mode == "there_and_back"
    tf = plan.track_files["tracks.dat"]
    assert trk.check_track(tf) == []
    n = len(r.nodes)
    one_way = (n + 2) // 2
    # the return leg repeats the outbound nodes in reverse, without the two ends
    out = [(p.x, p.y) for p in r.nodes[:one_way]]
    back = [(p.x, p.y) for p in r.nodes[one_way:]]
    assert back == out[-2:0:-1]
    # exactly six station flags; with no real stops they sit at the run-out ends
    flagged = [k for k, p in enumerate(r.nodes) if p.flag]
    assert len(flagged) == 6
    for k in flagged:
        p = r.nodes[k]
        assert max(abs(p.x), abs(p.y)) > OPTS.play_half_m + 400
    # the turns are past the box edge by the run-out, inside the coordinate limit
    assert min(r.run_out_m) >= OPTS.min_run_out_m
    assert all(max(abs(p.x), abs(p.y)) <= OPTS.coord_limit_m for p in r.nodes)
    # node steps: at most the spacing, and never a derailing turn
    steps = [math.dist(a, b) for a, b in itertools.pairwise(out)]
    assert max(steps) <= OPTS.max_spacing_m + 0.3
    assert plan.stats["derail_risk_nodes"] == 0
    assert plan.stats["turn_max_deg"] < 5.13
    # rails at ground + ballast + rail
    assert all(abs(p.z - 100.5) <= 0.125 for p in r.nodes)
    # the unused track files hold a placeholder loop far away
    for name in ("tracks2.dat", "tracks3.dat", "tracks4.dat"):
        t = plan.track_files[name]
        assert trk.check_track(t, track_id=trk.FILE_NAMES.index(name)) == []
        assert all(min(abs(p.x), abs(p.y)) > 3500 for p in t.nodes)


def test_deterministic_and_independent_of_input_order() -> None:
    a = rail.plan_rail(line_ways(), flat, options=OPTS)
    b = rail.plan_rail(list(reversed(line_ways())), flat, options=OPTS)
    assert a.route is not None and b.route is not None
    assert trk.track_text(a.track_files["tracks.dat"]) == trk.track_text(
        b.track_files["tracks.dat"]
    )
    assert [c.id for c in a.crossings] == [c.id for c in b.crossings]
    assert [f.id for f in a.findings] == [f.id for f in b.findings]


def test_tight_corner_is_smoothed_or_reported() -> None:
    pts = [(-1500.0, 0.0), (0.0, 0.0), (1500.0 * math.cos(0.5), 1500.0 * math.sin(0.5))]
    plan = rail.plan_rail([way("osm:way/9", pts)], flat, options=OPTS)
    assert plan.stats["min_radius_before_m"] < OPTS.min_radius_m
    assert plan.stats["turn_max_deg"] < 5.13
    assert plan.stats["max_shift_m"] <= OPTS.max_shift_m + 1e-6
    if plan.stats["min_radius_after_m"] < OPTS.min_radius_m:
        assert any(f.kind == "rail_tight_curve" for f in plan.findings)


def test_grade_is_clamped_and_reported() -> None:
    def hill(x: F64, y: F64) -> F64:
        out: F64 = 100.0 + 30.0 * np.exp(-((x / 60.0) ** 2))
        return out

    plan = rail.plan_rail(line_ways(), hill, options=OPTS)
    assert plan.stats["grade_before"] > 0.2
    assert plan.stats["grade_after"] <= OPTS.max_grade + 1e-3
    assert any(f.kind == "rail_grade_clamped" for f in plan.findings)


def test_bridge_runs_straight_between_its_ends() -> None:
    def valley(x: F64, y: F64) -> F64:
        out: F64 = np.where(np.abs(x) < 50.0, 60.0, 100.0)
        return out

    ways = [
        way("osm:way/1", [(-1500.0, 0.0), (-60.0, 0.0)], refs=["a", "b"]),
        way("osm:way/2", [(-60.0, 0.0), (60.0, 0.0)], refs=["b", "c"], bridge=True),
        way("osm:way/3", [(60.0, 0.0), (1500.0, 0.0)], refs=["c", "d"]),
    ]
    plan = rail.plan_rail(ways, valley, options=OPTS)
    assert plan.route is not None
    on_deck = [p for p in plan.route.nodes if abs(p.x) < 40]
    assert on_deck and all(p.z > 99.0 for p in on_deck)


def test_closed_loop_is_kept_as_a_loop() -> None:
    ring = [
        (500.0 * math.cos(t), 500.0 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 73)[:-1]
    ]
    refs = [f"r{i}" for i in range(len(ring))]
    w = way("osm:way/5", [*ring, ring[0]], refs=[*refs, refs[0]])
    plan = rail.plan_rail([w], flat, options=OPTS)
    assert plan.route is not None and plan.route.mode == "loop"
    assert trk.check_track(plan.track_files["tracks.dat"]) == []
    assert sum(1 for p in plan.route.nodes if p.flag) == 6
    assert abs(plan.route.loop_length_m - 2 * math.pi * 500) < 30


def test_station_gets_a_flag_on_both_legs() -> None:
    st = rail.StationPoint("osm:node/7", 200.0, 20.0, "station", "Town")
    plan = rail.plan_rail(line_ways(), flat, stations=[st], options=OPTS)
    r = plan.route
    assert r is not None and r.stations == ("osm:node/7",)
    near = [p for p in r.nodes if p.flag and math.hypot(p.x - 200, p.y - 20) < 60]
    assert len(near) == 2
    assert sum(1 for p in r.nodes if p.flag) == 6


def test_level_crossing_and_barriers_follow_the_stock_pattern() -> None:
    roads = graph_of(
        road("osm:way/100#0", (-300.0, -200.0), (-300.0, 200.0), name="Main Street"),
        road("osm:way/101#0", (-600.0, -200.0), (-600.0, 200.0), bridge=True, layer=1),
    )
    plan = rail.plan_rail(line_ways(), flat, roads=roads, options=OPTS)
    assert len(plan.crossings) == 1
    c = plan.crossings[0]
    assert c.road_edge == "osm:way/100#0" and c.on_route and c.tracks == 1
    assert c.road_names == ("Main Street",)
    assert abs(c.x + 300) < 1e-6 and abs(c.y) < 1e-6
    assert plan.separated == (("osm:way/101#0", "osm:way/1#0", "road"),)
    models = sorted(b.model for b in c.barriers)
    assert models == ["traincross1", "traincross1", "traincross2", "traincross2"]
    for b in c.barriers:
        if b.model != "traincross1":
            continue
        h = math.radians(b.heading_deg)
        fx, fy = -math.sin(h), math.cos(h)
        vx, vy = c.x - b.x, c.y - b.y
        ang = math.degrees(math.atan2(fx * vy - fy * vx, fx * vx + fy * vy))
        assert -74 <= ang <= -26  # the stock range: crossing ahead and to the right
        assert abs(abs(b.x - c.x) - 5.4) < 1e-6  # along the track: half road + 1.4
        assert abs(abs(b.y - c.y) - 4.8) < 1e-6  # back from the track centre
        assert b.light_box is not None
        assert b.light_box[2] - b.light_box[0] == 24.0


def test_edits_take_a_line_off_or_put_it_on_the_route() -> None:
    ways = [*line_ways(), way("osm:way/8", [(-200.0, -700.0), (-200.0, 700.0)], usage=None)]
    base = rail.plan_rail(ways, flat, options=OPTS)
    assert base.route is not None and base.route.line == "rail-line:osm:way/1#0"
    off = rail.plan_rail(
        ways,
        flat,
        edits={"osm:way/1": {"role": "none"}, "osm:way/2": {"role": "none"}},
        options=OPTS,
    )
    assert off.route is not None and off.route.line == "rail-line:osm:way/8#0"
    assert any(f.kind == "rail_line_without_trains" for f in base.findings)


def _kinked(bridge: bool, tunnel: bool) -> list[rail.RailWay]:
    """A line with a 20-degree corner at the origin on a short middle piece."""
    a = (-1500.0, 0.0)
    b = (-30.0, 0.0)
    c = (30.0 * math.cos(0.35), 30.0 * math.sin(0.35))
    d = (1500.0 * math.cos(0.35), 1500.0 * math.sin(0.35))
    mid = rail.RailWay(
        "osm:way/2",
        ("b", "o", "c"),
        (b, (0.0, 0.0), c),
        "rail",
        usage="main",
        bridge=bridge,
        tunnel=tunnel,
    )
    return [
        rail.RailWay("osm:way/1", ("a", "b"), (a, b), "rail", usage="main"),
        mid,
        rail.RailWay("osm:way/3", ("c", "d"), (c, d), "rail", usage="main"),
    ]


def test_derail_rule_spares_tunnels_only() -> None:
    sharp = rail.RailOptions(
        play_half_m=1000.0,
        coord_limit_m=1900.0,
        run_out_m=600.0,
        max_shift_m=0.01,
        base_smooth_passes=0,
        min_spacing_m=6.0,
    )
    on_bridge = rail.plan_rail(_kinked(True, False), flat, options=sharp)
    in_tunnel = rail.plan_rail(_kinked(False, True), flat, options=sharp)
    assert on_bridge.stats["derail_risk_nodes"] > 0
    assert any(f.kind == "rail_derail_risk" for f in on_bridge.findings)
    assert in_tunnel.stats["derail_risk_nodes"] == 0


def test_rail_edits_from_the_override_log() -> None:
    from saearth.edits import Edit

    ways = line_ways()
    log = [
        Edit(0, "set", rail.RAIL_LAYER, "osm:way/1", {"role": "none"}),
        Edit(1, "set", rail.RAIL_LAYER, "osm:way/2", {"role": "fast"}),
        Edit(2, "set", rail.RAIL_LAYER, "osm:way/99", {"role": "main"}),
        Edit(3, "set", "roads", "osm:way/1", {"role": "main"}),
    ]
    edits, orphans = rail.rail_edits(ways, log)
    assert edits == {"osm:way/1": {"role": "none"}}
    assert {o[1] for o in orphans} == {"osm:way/2", "osm:way/99"}


def test_breaks_are_found() -> None:
    ways = [
        *line_ways(),
        # ends 4 m short of the main line: a missing junction
        way("osm:way/20", [(500.0, 600.0), (500.0, 50.0 + 4.0 + 50.0 * 0.0)], usage="branch"),
    ]
    plan = rail.plan_rail(ways, flat, options=OPTS)
    kinds = {f.kind for f in plan.findings}
    assert "rail_line_gap" in kinds or "rail_line_dead_end" in kinds
    gaps = [f for f in plan.findings if f.kind == "rail_line_gap"]
    assert gaps and gaps[0].data["gap_m"] < rail.BREAK_GAP_M
