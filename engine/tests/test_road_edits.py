"""Hand edits from the override log applied to the road graph, and surviving rebuilds."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from saearth.edits import EditLog
from saearth.generate.road_edits import (
    apply_road_edits,
    base_edge_id,
    deleted_features,
    junction_feature_id,
    reviewed_findings,
)
from saearth.generate.roads import ground_shallow_bridges
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import RawRoads, RawWay, RoadGraph, build_graph

FRAME = LocalFrame(41.14, -77.45)


def raw_crossing() -> RawRoads:
    """An east-west street and a north-south road crossing with no shared node, both
    on the ground, each 200 m long."""
    nodes: dict[str, tuple[float, float]] = {}
    for name, (x, y) in {
        "w": (-100.0, 0.0),
        "e": (100.0, 0.0),
        "s": (0.0, -100.0),
        "a": (0.0, -20.0),
        "b": (0.0, 20.0),
        "n": (0.0, 100.0),
    }.items():
        nodes[f"osm:node/{name}"] = FRAME.to_geodetic(x, y)
    ways = (
        RawWay(
            "osm:way/1",
            ("osm:node/w", "osm:node/e"),
            (("highway", "residential"), ("name", "Main Street")),
        ),
        RawWay("osm:way/2", ("osm:node/s", "osm:node/a"), (("highway", "primary"),)),
        RawWay(
            "osm:way/3",
            ("osm:node/a", "osm:node/b"),
            (("bridge", "yes"), ("highway", "primary"), ("layer", "1")),
        ),
        RawWay("osm:way/4", ("osm:node/b", "osm:node/n"), (("highway", "primary"),)),
    )
    return RawRoads(nodes, ways)


def build() -> RoadGraph:
    return build_graph(raw_crossing(), FRAME, (-500.0, 500.0)).graph


def test_set_delete_and_orphans(tmp_path: Path) -> None:
    log = EditLog(tmp_path / "edits.jsonl")
    log.append("set", "roads", "osm:way/1#0", {"layer": -1, "tunnel": True})
    log.append("delete", "roads", "osm:way/4#0")
    log.append("set", "roads", "osm:way/99#0", {"bridge": True})
    log.append("set", "roads", "osm:way/2#0", {"colour": "red"})
    log.append("set", "roads", "osm:way/2#0", {"layer": 9})
    log.append("add", "roads", "osm:way/100#0", {"highway": "primary"})
    log.append("set", "buildings", "osm:way/7", {"height": 5})
    result = apply_road_edits(build(), log.effective())
    out = {e.id: e for e in result.graph.edges}
    assert out["osm:way/1#0"].tunnel and out["osm:way/1#0"].layer == -1
    assert "osm:way/4#0" not in out
    reasons = {feature: why for _, feature, why in result.orphans}
    assert reasons["osm:way/99#0"] == "feature not found"
    assert "unknown road property" in reasons["osm:way/2#0"] or "layer" in reasons["osm:way/2#0"]
    assert "not supported" in reasons["osm:way/100#0"]
    assert len(result.orphans) == 4
    assert ("osm:way/4#0", "removed") in result.applied


def test_null_restores_the_generated_value(tmp_path: Path) -> None:
    log = EditLog(tmp_path / "edits.jsonl")
    log.append("set", "roads", "osm:way/3#0", {"bridge": False})
    log.append("set", "roads", "osm:way/3#0", {"bridge": None})
    out = {e.id: e for e in apply_road_edits(build(), log.effective()).graph.edges}
    assert out["osm:way/3#0"].bridge


def test_junction_edit_joins_two_crossing_edges(tmp_path: Path) -> None:
    log = EditLog(tmp_path / "edits.jsonl")
    fid = junction_feature_id("osm:way/1#0", "osm:way/3#0")
    log.append("set", "roads", "osm:way/3#0", {"bridge": False, "layer": 0})
    log.append("add", "junctions", fid, {"edges": ["osm:way/1#0", "osm:way/3#0"]})
    result = apply_road_edits(build(), log.effective())
    out = {e.id: e for e in result.graph.edges}
    assert {"osm:way/1#0~j0", "osm:way/1#0~j1", "osm:way/3#0~j0", "osm:way/3#0~j1"} <= set(out)
    at_node = [e for e in result.graph.edges if fid in (e.start, e.end)]
    assert len(at_node) == 4
    node = result.graph.node(fid)
    assert abs(node.x) < 1e-6 and abs(node.y) < 1e-6
    assert base_edge_id("osm:way/1#0~j0") == "osm:way/1#0"
    # Withdrawn by a later delete.
    log.append("delete", "junctions", fid)
    again = apply_road_edits(build(), log.effective())
    assert "osm:way/1#0" in {e.id for e in again.graph.edges}


def test_edit_survives_regeneration_and_pins_the_bridge_rule(tmp_path: Path) -> None:
    """A deck the bridge rule would flatten (flat ground, nothing beneath once the
    street is gone) stays a deck when the log says keep, on every rebuild."""
    heights = np.full((81, 81), 100.0, dtype=np.float32)
    origin = (-500.0, -500.0)
    log = EditLog(tmp_path / "edits.jsonl")
    log.append("delete", "roads", "osm:way/1#0")

    def regenerate() -> dict[str, bool]:
        g = apply_road_edits(build(), log.effective()).graph
        g, _ = ground_shallow_bridges(g, heights, 12.5, origin)
        return {e.id: e.bridge for e in g.edges}

    assert regenerate()["osm:way/3#0"] is False
    log.append("set", "roads", "osm:way/3#0", {"deck": "keep"})
    first = regenerate()
    second = regenerate()
    assert first == second
    assert first["osm:way/3#0"] is True
    assert "osm:way/1#0" not in first


def test_deleted_features_and_reviews(tmp_path: Path) -> None:
    log = EditLog(tmp_path / "edits.jsonl")
    log.append("delete", "buildings", "osm:way/5")
    log.append("delete", "buildings", "osm:way/6")
    log.append("add", "buildings", "osm:way/6", {})
    log.append("add", "findings", "crossing_at_grade:abc", {"reviewed": True})
    log.append("add", "findings", "retaining_wall:def", {"reviewed": True})
    log.append("delete", "findings", "retaining_wall:def")
    edits = log.effective()
    assert deleted_features(edits, "buildings") == frozenset({"osm:way/5"})
    assert list(reviewed_findings(edits)) == ["crossing_at_grade:abc"]
