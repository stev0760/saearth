"""The one real road fetch: OpenStreetMap for the Lock Haven, PA core, end to end.

Runs only when SAEARTH_NETWORK_TESTS is set. The cache is <SAEARTH_LIBRARY>/cache when
that is set (dev runs use local/library), else a pytest temp folder. Run with ``-s`` to
see the figures.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest

from saearth.config import ENV_LIBRARY
from saearth.fetch.dem import fetch_dem
from saearth.fetch.roads import fetch_roads, roads_bbox
from saearth.generate import roads as gr
from saearth.generate.heightgrid import grid_bbox, sample_heights
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import RoadGraph, build_graph

LOCK_HAVEN = (41.1378, -77.4508)
EXTENT = (-3000.0, 3000.0)
SPACING = 25.0


@pytest.mark.skipif(
    not os.environ.get("SAEARTH_NETWORK_TESTS"), reason="SAEARTH_NETWORK_TESTS is not set"
)
def test_lock_haven_roads_end_to_end(tmp_path: Path) -> None:
    library = os.environ.get(ENV_LIBRARY)
    cache = Path(library) / "cache" if library else tmp_path / "cache"
    frame = LocalFrame(*LOCK_HAVEN)
    times: dict[str, float] = {}

    def timed(name: str, start: float) -> None:
        times[name] = time.perf_counter() - start

    t = time.perf_counter()
    fetched = fetch_roads(cache, *roads_bbox(frame, EXTENT))
    timed("fetch roads (cached after first run)", t)
    t = time.perf_counter()
    built = build_graph(fetched.raw, frame, EXTENT)
    timed("build graph", t)
    g = built.graph
    lines = [f"OSM data timestamp {fetched.osm_base}; ways {len(fetched.raw.ways)}"]
    lines.append(f"skipped ways/segments: {len(built.skipped)}")
    lines.append(f"built: vehicle/pedestrian edges {gr.edge_counts(g)}")

    rules: list[tuple[str, Callable[[RoadGraph], tuple[RoadGraph, gr.CleanupStep]]]] = [
        ("merge_close_junctions", gr.merge_close_junctions),
        ("drop_plazas", gr.drop_plazas),
        ("split_carriageways", gr.split_carriageways),
        ("trim_dead_ends", gr.trim_dead_ends),
        ("keep_largest_component", gr.keep_largest_component),
    ]
    for name, rule in rules:
        before = gr.edge_counts(g)
        t = time.perf_counter()
        g, step = rule(g)
        timed(name, t)
        lines.append(
            f"{name}: {before} -> {gr.edge_counts(g)}; removed {len(step.removed)}, "
            f"demoted {len(step.demoted)}, merged nodes {len(step.merged)}, "
            f"changed {len(step.changed)}"
        )
        if name == "keep_largest_component":
            lines += [f"  {n}" for n in step.notes[:6]]

    vehicle = g.vehicle()
    by_class: dict[str, float] = {}
    for e in g.edges:
        by_class[e.highway] = by_class.get(e.highway, 0.0) + e.length
    lines.append("length by class after clean-up (km):")
    lines += [
        f"  {k:15s} {v / 1000:8.2f}" for k, v in sorted(by_class.items(), key=lambda kv: -kv[1])
    ]
    degree: dict[str, int] = {}
    for e in vehicle.edges:
        degree[e.start] = degree.get(e.start, 0) + 1
        degree[e.end] = degree.get(e.end, 0) + 1
    lines.append(f"vehicle junctions (3+ edges): {sum(1 for d in degree.values() if d >= 3)}")
    lines.append(
        f"bridge edges {sum(e.bridge for e in vehicle.edges)}, "
        f"tunnel edges {sum(e.tunnel for e in vehicle.edges)}, "
        f"divided halves {sum(e.divided for e in vehicle.edges)}"
    )

    t = time.perf_counter()
    dem = fetch_dem(cache, *grid_bbox(frame, EXTENT))
    heights = sample_heights(frame, dem, EXTENT, SPACING)
    timed("DEM sample (25 m)", t)
    t = time.perf_counter()
    res = gr.grade_terrain(heights, SPACING, (EXTENT[0], EXTENT[0]), vehicle)
    timed("grade terrain", t)
    lines.append(
        f"grading: max raise {res.max_raise_m:.2f} m, max cut {res.max_cut_m:.2f} m, "
        f"cells changed {res.changed_cells} of {heights.size}; "
        f"tunnels unsupported {len(res.unsupported_tunnels)}"
    )

    t = time.perf_counter()
    meshes = gr.build_road_meshes(vehicle, res)
    timed("road meshes", t)
    verts = [m.positions.shape[0] for m in meshes.tiles.values()]
    tris = [m.triangles.shape[0] for m in meshes.tiles.values()]
    lines.append(
        f"meshes: {len(meshes.tiles)} tiles, {sum(verts)} vertices, {sum(tris)} triangles, "
        f"max per tile {max(verts)} vertices / {max(tris)} triangles; junction fans "
        f"{meshes.junctions}, joints {meshes.joints}, setbacks capped {meshes.setbacks_capped}, "
        f"triangles dropped {meshes.triangles_dropped}, excluded {len(meshes.excluded)}"
    )
    pos = np.concatenate([m.positions for m in meshes.tiles.values()])
    ground = gr.terrain_height(res.heights, SPACING, (EXTENT[0], EXTENT[0]), pos[:, 0], pos[:, 1])
    gap = pos[:, 2] - gr.ROAD_LIFT_M - ground
    lines.append(
        "road bed minus terrain mesh at road vertices: "
        f"p1 {np.percentile(gap, 1):.2f}, p50 {np.percentile(gap, 50):.2f}, "
        f"p99 {np.percentile(gap, 99):.2f}, min {gap.min():.2f}, max {gap.max():.2f} m; "
        f"buried by more than the lift: {np.mean(gap < -gr.ROAD_LIFT_M) * 100:.1f} %"
    )
    lines.append("times (s): " + ", ".join(f"{k} {v:.2f}" for k, v in times.items()))
    print("\n" + "\n".join(lines))

    assert len(vehicle.edges) > 500
    assert max(verts) < 0xFFFF
    assert times["grade terrain"] < 30.0
