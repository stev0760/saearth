"""Every road graph clean-up rule on small hand-made graphs."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from saearth.generate.roads import (
    clean_graph,
    drop_plazas,
    edge_counts,
    keep_largest_component,
    merge_close_junctions,
    split_carriageways,
    trim_dead_ends,
)
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode


def edge(eid: str, a: str, b: str, pts: list[tuple[float, float]], **kw: Any) -> RoadEdge:
    base: dict[str, Any] = {
        "highway": "residential",
        "mode": "vehicle",
        "lanes_forward": 1,
        "lanes_backward": 1,
        "width_m": 6.0,
        "width_source": "default",
        "oneway": False,
        "speed_kmh": 40.0,
    }
    base.update(kw)
    return RoadEdge(id=eid, start=a, end=b, points=tuple(pts), **base)


def graph(
    nodes: dict[str, tuple[float, float]], edges: list[RoadEdge], boundary: tuple[str, ...] = ()
) -> RoadGraph:
    return RoadGraph(
        tuple(RoadNode(k, x, y, k in boundary) for k, (x, y) in nodes.items()), tuple(edges)
    )


def line(eid: str, a: str, b: str, nodes: dict[str, tuple[float, float]], **kw: Any) -> RoadEdge:
    return edge(eid, a, b, [nodes[a], nodes[b]], **kw)


def ids(g: RoadGraph) -> list[str]:
    return [e.id for e in g.edges]


# -- merge ------------------------------------------------------------------------------


def _offset_junction() -> tuple[dict[str, tuple[float, float]], list[RoadEdge]]:
    """Two T junctions 4 m apart on a through road: one offset crossroads."""
    n = {
        "w": (-100.0, 0.0),
        "j1": (0.0, 0.0),
        "j2": (4.0, 0.0),
        "e": (100.0, 0.0),
        "s": (0.0, -100.0),
        "nn": (4.0, 100.0),
    }
    es = [
        line("a", "w", "j1", n),
        line("conn", "j1", "j2", n),
        line("b", "j2", "e", n),
        line("c", "s", "j1", n),
        line("d", "j2", "nn", n),
    ]
    return n, es


def test_merge_by_short_connector() -> None:
    n, es = _offset_junction()
    g, step = merge_close_junctions(graph(n, es))
    assert ids(g) == ["a", "b", "c", "d"]
    assert step.removed == (("conn", "inside merged junction j1"),)
    assert step.merged == (("j2", "j1"),)
    j = g.node("j1")
    assert (j.x, j.y) == (2.0, 0.0)
    for e in g.edges:
        assert "j2" not in (e.start, e.end)
        end_pt = e.points[-1] if e.end == "j1" else e.points[0]
        assert end_pt == (2.0, 0.0)
    assert {c[0] for c in step.changed} == {"a", "b", "c", "d"}


def _two_close_junctions() -> tuple[dict[str, tuple[float, float]], list[RoadEdge]]:
    n = {"j1": (0.0, 0.0), "j2": (2.0, 1.0)}
    es = []
    for k, (dx, dy) in enumerate([(-1, 0), (0, -1), (0, 1)]):
        n[f"a{k}"] = (100.0 * dx, 100.0 * dy)
        es.append(line(f"a{k}", "j1", f"a{k}", n))
    for k, (dx, dy) in enumerate([(1, 0), (1, 1), (1, -1)]):
        n[f"b{k}"] = (2.0 + 100.0 * dx, 1.0 + 100.0 * dy)
        es.append(line(f"b{k}", "j2", f"b{k}", n))
    return n, es


def test_merge_by_distance_without_connector() -> None:
    n, es = _two_close_junctions()
    g, step = merge_close_junctions(graph(n, es))
    assert step.merged == (("j2", "j1"),)
    assert len(g.edges) == 6 and not step.removed


def test_merge_never_across_levels_or_long_connectors() -> None:
    n, es = _offset_junction()
    # A bridge connector is not a connector.
    bridged = [replace(e, bridge=True) if e.id == "conn" else e for e in es]
    _, step = merge_close_junctions(graph(n, bridged))
    assert not step.merged
    # Junctions on different layers never merge by distance, even 2 m apart.
    n3, es3 = _two_close_junctions()
    layered = [replace(e, layer=1) if e.id.startswith("b") else e for e in es3]
    _, step = merge_close_junctions(graph(n3, layered))
    assert not step.merged
    # A 20 m connector between 6 m roads is a real street.
    n2 = dict(n, j2=(20.0, 0.0), nn=(20.0, 100.0))
    es2 = [replace(e, points=(n2[e.start], n2[e.end])) for e in es]
    _, step = merge_close_junctions(graph(n2, es2))
    assert not step.merged


def test_merge_keeps_dual_carriageway_halves_one_way() -> None:
    """A side street crossing a dual carriageway: the two halves are 5 m apart, so
    their junctions merge, but both halves stay separate one-way edges."""
    n = {
        "w1": (-100.0, 2.5),
        "j1": (0.0, 2.5),
        "e1": (100.0, 2.5),
        "w2": (-100.0, -2.5),
        "j2": (0.0, -2.5),
        "e2": (100.0, -2.5),
        "s": (0.0, -100.0),
        "nn": (0.0, 100.0),
    }
    kw = {"oneway": True, "lanes_backward": 0, "width_m": 6.5, "highway": "primary"}
    es = [
        line("n_in", "e1", "j1", n, **kw),
        line("n_out", "j1", "w1", n, **kw),
        line("s_in", "w2", "j2", n, **kw),
        line("s_out", "j2", "e2", n, **kw),
        line("cross_n", "j1", "nn", n),
        line("cross_mid", "j2", "j1", n),
        line("cross_s", "s", "j2", n),
    ]
    g, step = merge_close_junctions(graph(n, es))
    assert step.merged == (("j2", "j1"),)
    assert ("cross_mid", "inside merged junction j1") in step.removed
    halves = [e for e in g.edges if e.id in ("n_in", "n_out", "s_in", "s_out")]
    assert len(halves) == 4
    assert all(e.oneway and e.lanes_backward == 0 for e in halves)
    result = clean_graph(graph(n, es))
    for e in result.graph.edges:
        if e.id in ("n_in", "n_out", "s_in", "s_out"):
            assert e.oneway


# -- plazas -----------------------------------------------------------------------------


def test_drop_plazas_by_class_and_only_mapped_widths() -> None:
    n = {"a": (0.0, 0.0), "b": (50.0, 0.0), "c": (100.0, 0.0), "d": (150.0, 0.0), "e": (200.0, 0.0)}
    es = [
        line("plaza", "a", "b", n, highway="service", width_m=25.0, width_source="tag"),
        line("square", "b", "c", n, width_m=20.0, width_source="tag", mode="both"),
        line("motorway", "c", "d", n, highway="motorway", width_m=11.0, oneway=True),
        line("wide_lanes", "d", "e", n, highway="primary", width_m=26.4, width_source="lanes"),
    ]
    g, step = drop_plazas(graph(n, es))
    assert [r[0] for r in step.removed] == ["plaza"]
    assert [r[0] for r in step.demoted] == ["square"]
    assert next(e for e in g.edges if e.id == "square").mode == "pedestrian"
    assert ids(g) == ["motorway", "square", "wide_lanes"]


# -- carriageways -----------------------------------------------------------------------


def test_split_road_becomes_one_way_keeping_right() -> None:
    """A street splits round a 10 m island: two 30 m halves between u and v."""
    n = {"w": (-100.0, 0.0), "u": (0.0, 0.0), "v": (30.0, 0.0), "e": (130.0, 0.0)}
    es = [
        line("in", "w", "u", n),
        edge("north_half", "u", "v", [(0.0, 0.0), (15.0, 5.0), (30.0, 0.0)]),
        edge("south_half", "v", "u", [(30.0, 0.0), (15.0, -5.0), (0.0, 0.0)]),
        line("out", "v", "e", n),
    ]
    g, step = split_carriageways(graph(n, es))
    north = next(e for e in g.edges if e.id == "north_half")
    south = next(e for e in g.edges if e.id == "south_half")
    # Right-hand traffic: eastbound on the south half, westbound on the north half.
    assert south.oneway and (south.start, south.end) == ("u", "v")
    assert north.oneway and (north.start, north.end) == ("v", "u")
    assert south.lanes_backward == 0 and north.lanes_backward == 0
    assert {c[0] for c in step.changed} == {"north_half", "south_half"}
    g_left, _ = split_carriageways(graph(n, es), right_hand=False)
    north_l = next(e for e in g_left.edges if e.id == "north_half")
    assert (north_l.start, north_l.end) == ("u", "v")


def test_dual_carriageway_halves_are_marked_not_merged() -> None:
    n = {"a": (-100.0, 6.0), "b": (100.0, 6.0), "c": (100.0, -6.0), "d": (-100.0, -6.0)}
    kw = {"oneway": True, "lanes_backward": 0, "highway": "primary", "name": "Bypass"}
    es = [line("west", "b", "a", n, **kw), line("east", "d", "c", n, **kw)]
    g, step = split_carriageways(graph(n, es))
    assert all(e.divided and e.oneway for e in g.edges)
    assert len(step.changed) == 2
    # Different names are different roads.
    es2 = [es[0], replace(es[1], name="Other")]
    g2, _ = split_carriageways(graph(n, es2))
    assert not any(e.divided for e in g2.edges)


# -- dead ends --------------------------------------------------------------------------


def test_trim_dead_ends_repeatedly_by_chain_length() -> None:
    n = {
        "w": (-200.0, 0.0),
        "j": (0.0, 0.0),
        "e": (200.0, 0.0),
        "k": (0.0, 10.0),  # fork point 10 m north of j
        "s1": (8.0, 18.0),  # two short stubs from k
        "s2": (-8.0, 18.0),
        "m": (0.0, -10.0),  # a 25 m stub split by a footway node at m
        "t": (0.0, -25.0),
        "cul": (300.0, -300.0),
        "x": (200.0, -100.0),
    }
    es = [
        line("main_w", "w", "j", n),
        line("main_e", "j", "e", n),
        line("trunk", "j", "k", n),
        line("stub1", "k", "s1", n),
        line("stub2", "k", "s2", n),
        line("stub_a", "j", "m", n),
        line("stub_b", "m", "t", n),
        line("foot", "m", "x", n, mode="pedestrian", highway="footway"),
        line("culdesac", "e", "cul", n),
        line("edge_of_map", "w", "x", n),
    ]
    g = graph(n, es, boundary=("x",))
    out, step = trim_dead_ends(g, min_length_m=30.0)
    removed = sorted(r[0] for r in step.removed)
    # stubs 1 and 2 (11 m each), then the fork trunk (10 m) in a second pass; the
    # 25 m stub through m (footway does not count) is one chain.
    assert removed == ["stub1", "stub2", "stub_a", "stub_b", "trunk"]
    assert "culdesac" in ids(out)  # 360 m: a real cul-de-sac
    assert "edge_of_map" in ids(out)  # runs off the extent
    assert "foot" in ids(out)
    assert step.notes[0].startswith("3 pass") or step.notes[0].startswith("2 pass")
    out2, _ = trim_dead_ends(g, min_length_m=30.0, keep_boundary=False)
    assert "edge_of_map" in ids(out2)  # 250 m long, so it stays anyway


def test_trim_demotes_shared_stubs() -> None:
    n = {"a": (0.0, 0.0), "b": (100.0, 0.0), "c": (200.0, 0.0), "s": (100.0, 10.0)}
    es = [line("x", "a", "b", n), line("y", "b", "c", n), line("st", "b", "s", n, mode="both")]
    out, step = trim_dead_ends(graph(n, es, boundary=("a", "c")))
    assert step.demoted[0][0] == "st"
    assert next(e for e in out.edges if e.id == "st").mode == "pedestrian"
    assert edge_counts(out) == (2, 1)


# -- components -------------------------------------------------------------------------


def test_keep_largest_component_reports_the_rest() -> None:
    n = {
        "a": (0.0, 0.0),
        "b": (300.0, 0.0),
        "c": (600.0, 0.0),
        "d": (0.0, 500.0),
        "e": (50.0, 500.0),
    }
    es = [
        line("big1", "a", "b", n),
        line("big2", "b", "c", n),
        line("small", "d", "e", n),
        line("walk", "c", "d", n, mode="pedestrian", highway="footway"),
    ]
    out, step = keep_largest_component(graph(n, es))
    assert [r[0] for r in step.removed] == ["small"]
    assert ids(out) == ["big1", "big2", "walk"]
    assert any("dropped: 1 edges, 50 m, first edge small" in note for note in step.notes)


def test_clean_graph_runs_all_rules_and_is_deterministic() -> None:
    n, es = _offset_junction()
    a = clean_graph(graph(n, es))
    b = clean_graph(graph(n, list(reversed(es))))
    assert [s.rule for s in a.steps] == [
        "merge_close_junctions",
        "drop_plazas",
        "split_carriageways",
        "trim_dead_ends",
        "keep_largest_component",
    ]
    assert a == b
