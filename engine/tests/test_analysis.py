"""The "needs a look" detectors, each on a small synthetic case."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate import analysis
from saearth.generate.crossings import UnderLine
from saearth.generate.gradesep import plan_grade_separations
from saearth.generate.roads import grade_terrain
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode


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


CROSS = {"s": (0.0, -100.0), "n": (0.0, 100.0), "w": (-100.0, 0.0), "e": (100.0, 0.0)}


def kinds(found: list[analysis.Finding]) -> list[str]:
    return [f.kind for f in found]


def flat_terrain(z: float = 0.0) -> analysis.HeightFn:
    def fn(x: NDArray[np.float64], y: NDArray[np.float64]) -> NDArray[np.float64]:
        return np.full(np.shape(x), z, dtype=np.float64)

    return fn


def test_ids_are_stable_and_ignore_measurements() -> None:
    a = analysis.make("retaining_wall", "low", (1.0, 2.0), ("b", "a"), "x", (), {"height_m": 2})
    b = analysis.make("retaining_wall", "high", (9.0, 9.0), ("a", "b"), "y", (), {"height_m": 7})
    assert a.id == b.id and a.id.startswith("retaining_wall:")
    assert analysis.make("grade_break", "low", None, ("a", "b"), "z").id != a.id
    # Every finding can be marked reviewed through the override log.
    review = a.fixes[-1].edits[0]
    assert (review.op, review.layer, review.feature) == ("add", "findings", a.id)


def test_at_grade_crossing_without_junction() -> None:
    g = graph(
        CROSS,
        [
            edge("a", "s", "n", [CROSS["s"], CROSS["n"]]),
            edge("b", "w", "e", [CROSS["w"], CROSS["e"]]),
        ],
    )
    (f,) = analysis.detect_crossings(g)
    assert (f.kind, f.severity, f.features) == ("crossing_at_grade", "high", ("a", "b"))
    labels = [fix.label for fix in f.fixes]
    assert labels[0] == "Join them in a junction here"
    junction = f.fixes[0].edits[0]
    assert junction.layer == "junctions" and junction.props == {"edges": ["a", "b"]}
    bridge = f.fixes[1].edits[0]
    assert bridge.to_json() == {
        "op": "set",
        "layer": "roads",
        "feature": "a",
        "props": {"bridge": True, "layer": 1, "deck": "keep"},
    }


def test_separated_crossing_reports_what_was_built() -> None:
    n = CROSS | {"ds": (0.0, -20.0), "dn": (0.0, 20.0)}
    g0 = graph(
        n,
        [
            edge("u1", "s", "ds", [n["s"], n["ds"]], highway="primary"),
            edge("deck", "ds", "dn", [n["ds"], n["dn"]], highway="primary", bridge=True, layer=1),
            edge("u2", "dn", "n", [n["dn"], n["n"]], highway="primary"),
            edge("low", "w", "e", [n["w"], n["e"]]),
        ],
    )
    g, plan = plan_grade_separations(g0)
    axis = np.arange(-200.0, 200.1, 12.5)
    h = np.zeros((axis.size, axis.size), dtype=np.float32)
    res = grade_terrain(h, 12.5, (-200.0, -200.0), g, separations=plan.separations)
    (f,) = analysis.detect_crossings(g, res.separations)
    assert f.kind == "grade_separation_built" and f.severity == "medium"
    assert f.data["headroom_m"] >= 4.95 and f.data["raised_m"] > 1.0
    # Short of headroom when the solver could not reach it.
    short = [type(res.separations[0])(**{**res.separations[0].__dict__, "met": False})]
    (g2,) = analysis.detect_crossings(g, short)
    assert g2.kind == "crossing_low_headroom" and g2.severity == "high"


def test_flattened_bridges_grouped_per_chain() -> None:
    g = graph(
        CROSS,
        [edge("b1", "s", "n", [CROSS["s"], CROSS["n"]], mapped_bridge=True, name="Main")],
    )
    (f,) = analysis.detect_flattened_bridges(g, {"b1": "bridge chain of b1: ..."})
    assert f.kind == "bridge_flattened" and f.features == ("b1",)
    assert f.fixes[0].edits[0].props == {"deck": "keep"}
    assert f.data["names"] == {"b1": "Main"}
    assert "Main" not in f.statement  # map text stays in data


def test_road_end_step() -> None:
    n = {"a": (0.0, 0.0), "b": (50.0, 0.0), "c": (100.0, 0.0), "d": (50.0, 50.0)}
    g = graph(
        n,
        [
            edge("x", "a", "b", [n["a"], n["b"]]),
            edge("y", "b", "c", [n["b"], n["c"]]),
            edge("z", "b", "d", [n["b"], n["d"]]),
        ],
    )
    xy = {e.id: np.array(e.points, dtype=np.float64) for e in g.edges}
    z = {"x": np.array([3.0, 0.0]), "y": np.array([0.0, 0.0]), "z": np.array([0.0, 0.2])}
    found = analysis.detect_road_end_steps(g, z.get, xy.get, flat_terrain())
    assert [(f.kind, f.features) for f in found] == [("road_end_step", ("a", "x"))]
    assert found[0].data["step_m"] == 3.0


def test_retaining_wall_and_skip() -> None:
    n = {"a": (0.0, 0.0), "b": (100.0, 0.0)}
    g = graph(n, [edge("x", "a", "b", [n["a"], n["b"]])])
    xy = {"x": np.column_stack([np.linspace(0, 100, 51), np.zeros(51)])}
    z = {"x": np.where(np.linspace(0, 100, 51) > 50, 3.5, 0.0)}
    (f,) = analysis.detect_retaining_walls(g, z.get, xy.get, flat_terrain())
    assert f.kind == "retaining_wall" and f.severity == "medium" and f.data["height_m"] == 3.5
    skip_all = analysis.detect_retaining_walls(
        g, z.get, xy.get, flat_terrain(), skip=lambda x, y: np.ones(np.shape(x), dtype=bool)
    )
    assert skip_all == []


def test_grade_break() -> None:
    n = {"a": (0.0, 0.0), "b": (20.0, 0.0)}
    g = graph(n, [edge("x", "a", "b", [n["a"], n["b"]])])
    s = np.arange(0.0, 21.0, 2.0)
    z = {"x": np.where(s > 10, (s - 10) * 0.3, 0.0)}
    xy = {"x": np.column_stack([s, np.zeros_like(s)])}
    (f,) = analysis.detect_grade_breaks(g, z.get, {"x": s}.get, xy.get)
    assert f.kind == "grade_break" and f.data["break"] >= 0.29


def test_water_without_bridge() -> None:
    g = graph(CROSS, [edge("r", "w", "e", [CROSS["w"], CROSS["e"]])])
    water = [UnderLine("osm:way/50", "water", ((0.0, -50.0), (0.0, 50.0)))]
    (f,) = analysis.detect_water_without_bridge(g, water)
    assert f.kind == "water_without_bridge" and "osm:way/50" in f.features
    assert f.fixes[0].edits[0].props == {"bridge": True, "deck": "keep"}
    (by_stage,) = analysis.detect_water_without_bridge(g, [], in_water=["r"])
    assert by_stage.features == ("r",) and by_stage.position == (100.0, 0.0)
    bridged = graph(CROSS, [edge("r", "w", "e", [CROSS["w"], CROSS["e"]], bridge=True)])
    assert analysis.detect_water_without_bridge(bridged, water) == []


def test_buildings_on_roads() -> None:
    @dataclass
    class Overlap:
        building_id: str
        edge_id: str
        highway: str
        depth_m: float

    (f,) = analysis.detect_buildings_on_roads(
        [Overlap("osm:way/7", "osm:way/1#0", "residential", 1.25)], {"osm:way/7": (5.0, 6.0)}
    )
    assert f.kind == "building_on_road" and f.position == (5.0, 6.0)
    assert f.fixes[0].edits[0].to_json() == {
        "op": "delete",
        "layer": "buildings",
        "feature": "osm:way/7",
    }


def test_traffic_islands_and_cleanup_dead_ends() -> None:
    n = {"a": (0.0, 0.0), "b": (100.0, 0.0), "c": (200.0, 0.0), "d": (300.0, 0.0)}
    main = [edge("ab", "a", "b", [n["a"], n["b"]]), edge("bc", "b", "c", [n["b"], n["c"]])]
    trap = edge("cd", "c", "d", [n["c"], n["d"]], oneway=True)
    g = graph(n, [*main, trap])
    (f,) = analysis.detect_traffic_islands(g, {"residential"})
    assert f.kind == "traffic_island" and f.features == ("cd",)
    assert analysis.detect_traffic_islands(graph(n, main), {"residential"}) == []
    # A one-way road from the map edge to the map edge is not an island.
    edge_nodes = (
        RoadNode("a", 0.0, 0.0),
        RoadNode("x", 0.0, 100.0, boundary=True),
        RoadNode("y", 100.0, 100.0, boundary=True),
    )
    through = RoadGraph(
        edge_nodes,
        (
            edge("in", "x", "a", [(0.0, 100.0), (0.0, 0.0)], oneway=True),
            edge("out", "a", "y", [(0.0, 0.0), (100.0, 100.0)], oneway=True),
        ),
    )
    assert analysis.detect_traffic_islands(through, {"residential"}) == []
    before = graph(n, [*main, edge("cd", "c", "d", [n["c"], n["d"]])])
    after = graph(n, [main[0]])
    (d,) = analysis.detect_cleanup_dead_ends(before, after)
    assert d.kind == "dead_end_from_cleanup" and d.features == ("b",)


def test_small_detectors_and_document() -> None:
    g = graph(CROSS, [edge("r", "w", "e", [CROSS["w"], CROSS["e"]])])
    found = (
        analysis.detect_unlit_signals(g, [("w", "r", 1)])
        + analysis.detect_dropped_names(
            [("osm:way/8", "named area under 4 cells"), ("osm:way/9", "no usable name")],
            {"osm:way/8": (1.0, 1.0)},
        )
        + analysis.detect_emptied_parking([("osm:way/10", 3.0, 4.0, 5)])
        + analysis.detect_stage_notes([("water", "15 small water pieces dropped")])
        + analysis.detect_edit_orphans([(4, "osm:way/99#0", "feature not found")])
    )
    assert kinds(found) == [
        "signal_unlit",
        "named_area_dropped",
        "parked_site_emptied",
        "stage_note",
        "edit_not_applied",
    ]
    # A note keeps its id when only its numbers change.
    again = analysis.detect_stage_notes([("water", "16 small water pieces dropped")])
    assert again[0].id == found[3].id
    doc = analysis.findings_document(analysis.assemble(found + found), generator="1")
    assert doc["summary"]["total"] == 5
    assert [f["severity"] for f in doc["findings"]] == sorted(
        (f["severity"] for f in doc["findings"]),
        key=analysis.SEVERITIES.index,
    )
    json.dumps(doc)  # plain JSON


def test_long_span_finding_is_one_per_deck_with_a_stable_id() -> None:
    from saearth.generate.bridges import StructureNote
    from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

    deck = RoadEdge(
        id="d",
        start="a",
        end="b",
        points=((0.0, 0.0), (100.0, 0.0)),
        highway="primary",
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=8.2,
        width_source="default",
        oneway=False,
        speed_kmh=40.0,
        bridge=True,
    )
    g = RoadGraph((RoadNode("a", 0.0, 0.0), RoadNode("b", 100.0, 0.0)), (deck,))
    notes = [
        StructureNote("long_span", ("d",), 30.0, 0.0, {"span_m": 50.0}),
        StructureNote("long_span", ("d",), 70.0, 0.0, {"span_m": 60.0}),
    ]
    (f,) = analysis.detect_structure_notes(g, notes)
    assert f.kind == "bridge_long_span"
    assert f.position == (70.0, 0.0)
    assert f.data["span_m"] == 60.0
    # The id does not depend on where the span lies or how long it is.
    moved = [StructureNote("long_span", ("d",), 10.0, 0.0, {"span_m": 47.0})]
    assert analysis.detect_structure_notes(g, moved)[0].id == f.id
