"""Hand edits of buildings and roads by feature id (docs/spikes/60): the engine
functions write the override log, and the build's replay applies them."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.edits import EditLog
from saearth.generate.building_edits import apply_building_edits
from saearth.generate.road_edits import apply_road_edits
from saearth.library import Library, Recipe
from saearth.model.buildings import Building
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode


def call(ctx: EngineContext, function: str, **params: Any) -> Any:
    return REGISTRY.call(ctx, function, params)


def make_map(library: Library) -> str:
    return library.create_map(
        Recipe.from_dict({"name": "Edit town", "center": [41.0, -77.0]})
    ).map_id


def building(bid: str, tag: str = "yes", osm_ref: str | None = None) -> Building:
    ring = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]])
    return Building(
        id=bid,
        kind="building",
        outer=ring,
        holes=(),
        type_class="unknown",
        building_tag=tag,
        area_m2=100.0,
        centroid=(5.0, 5.0),
        osm_ref=osm_ref,
    )


def test_building_edits_round_trip(ctx: EngineContext, library: Library) -> None:
    map_id = make_map(library)
    call(
        ctx,
        "edit_building",
        map_id=map_id,
        building_id="osm:way/1",
        height_m=22.5,
        building="hospital",
    )
    call(ctx, "edit_building", map_id=map_id, building_id="gers:0123abcd-0000", levels=3)
    call(ctx, "remove_building", map_id=map_id, building_id="osm:way/3")
    with pytest.raises(EngineError, match="not a building id"):
        call(ctx, "edit_building", map_id=map_id, building_id="way 1", levels=2)
    with pytest.raises(EngineError, match="building:"):
        call(ctx, "edit_building", map_id=map_id, building_id="osm:way/1", building="castle")
    edits = EditLog(library.open_map(map_id).edits_path).effective()
    assert [(e.op, e.layer, e.feature) for e in edits] == [
        ("set", "buildings", "osm:way/1"),
        ("set", "buildings", "gers:0123abcd-0000"),
        ("delete", "buildings", "osm:way/3"),
    ]
    blds = [
        building("osm:way/1"),
        building("gers:x", osm_ref=None),
        building("gers:y", osm_ref="osm:way/9"),
    ]
    blds.append(building("gers:0123abcd-0000"))
    out, applied, orphans = apply_building_edits(blds, edits)
    by_id = {b.id: b for b in out}
    assert by_id["osm:way/1"].tag_height_m == 22.5
    assert by_id["osm:way/1"].building_tag == "hospital"
    assert by_id["osm:way/1"].type_class != "unknown"
    assert by_id["gers:0123abcd-0000"].tag_levels == 3.0
    assert len(applied) == 2 and orphans == []


def test_building_edit_of_a_missing_footprint_is_an_orphan(
    ctx: EngineContext, library: Library
) -> None:
    map_id = make_map(library)
    call(ctx, "edit_building", map_id=map_id, building_id="osm:way/77", levels=2)
    edits = EditLog(library.open_map(map_id).edits_path).effective()
    _, applied, orphans = apply_building_edits([building("osm:way/1")], edits)
    assert applied == [] and orphans[0][1] == "osm:way/77"


def test_road_lanes_and_width_edits(ctx: EngineContext, library: Library) -> None:
    map_id = make_map(library)
    call(ctx, "edit_road", map_id=map_id, edge_id="osm:way/5#0", lanes_forward=2, width_m=12.0)
    with pytest.raises(EngineError, match="lanes_backward"):
        call(ctx, "edit_road", map_id=map_id, edge_id="osm:way/5#0", lanes_backward=9)
    call(ctx, "remove_road", map_id=map_id, edge_id="osm:way/6#0")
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
    graph = RoadGraph(
        (RoadNode("a", 0.0, 0.0), RoadNode("b", 100.0, 0.0), RoadNode("c", 0.0, 100.0)),
        (
            RoadEdge(
                id="osm:way/5#0", start="a", end="b", points=((0.0, 0.0), (100.0, 0.0)), **base
            ),
            RoadEdge(
                id="osm:way/6#0", start="a", end="c", points=((0.0, 0.0), (0.0, 100.0)), **base
            ),
        ),
    )
    edits = EditLog(library.open_map(map_id).edits_path).effective()
    result = apply_road_edits(graph, edits)
    edges = {e.id: e for e in result.graph.edges}
    assert set(edges) == {"osm:way/5#0"}
    assert edges["osm:way/5#0"].lanes_forward == 2 and edges["osm:way/5#0"].width_m == 12.0
    assert edges["osm:way/5#0"].width_source == "tag"


def test_side_jobs_through_set_build_switches(ctx: EngineContext, library: Library) -> None:
    from saearth.build import runner

    map_id = make_map(library)
    out = call(ctx, "set_build_switches", map_id=map_id, side_jobs="taxi,missions,firefighter")
    assert out["side_jobs"] == "firefighter,taxi,missions"
    assert "side_jobs" not in out["switches"]
    opts = runner.options_for(library.open_map(map_id))
    assert opts.side_jobs == "firefighter,taxi,missions"
    with pytest.raises(EngineError, match="not known"):
        call(ctx, "set_build_switches", map_id=map_id, side_jobs="pimping")
    call(ctx, "set_build_switches", map_id=map_id, side_jobs="")
    assert runner.options_for(library.open_map(map_id)).side_jobs == ""
