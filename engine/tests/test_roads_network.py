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
SPACING = 12.5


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
    timed(f"DEM sample ({SPACING} m)", t)
    origin = (EXTENT[0], EXTENT[0])

    def gap_line(label: str, gap: np.ndarray) -> str:
        p = np.percentile(gap, [1, 50, 90, 99])
        return (
            f"{label}: {gap.size} points, below terrain {np.mean(gap < 0) * 100:.2f} % "
            f"(worst {gap.min():.2f} m); road above terrain p1 {p[0]:.3f}, p50 {p[1]:.3f}, "
            f"p90 {p[2]:.3f}, p99 {p[3]:.3f}, max {gap.max():.2f} m"
        )

    # Before: graded only, no skirts.
    t = time.perf_counter()
    plain = gr.grade_terrain(heights, SPACING, origin, vehicle)
    timed("grade terrain", t)
    plain_meshes = gr.build_road_meshes(vehicle, plain, skirts=False)
    lines.append(
        f"grading: max raise {plain.max_raise_m:.2f} m, max cut {plain.max_cut_m:.2f} m, "
        f"cells changed {plain.changed_cells} of {heights.size}; "
        f"tunnels unsupported {len(plain.unsupported_tunnels)}"
    )
    lines.append(gap_line("before", gr.surface_clearance(plain, plain_meshes, density=4)))

    # After: graded and sunk, with skirts and decks.
    t = time.perf_counter()
    res = gr.grade_terrain(heights, SPACING, origin, vehicle, road_clearance_m=gr.ROAD_CLEARANCE_M)
    timed("grade terrain + sink", t)
    t = time.perf_counter()
    meshes = gr.build_road_meshes(vehicle, res)
    timed("road meshes + skirts + decks", t)
    after = gr.surface_clearance(res, meshes, density=4)
    lines.append(gap_line("after", after))
    lines.append(gap_line("after, bridge deck tops", gr.surface_clearance(res, meshes, decks=True)))
    sink = plain.heights.astype(np.float64) - res.heights
    moved = sink[sink > 0]
    lines.append(
        f"sinking: {res.sunk_cells} grid vertices lowered, by p50 {np.percentile(moved, 50):.2f}, "
        f"p90 {np.percentile(moved, 90):.2f}, p99 {np.percentile(moved, 99):.2f}, "
        f"max {res.max_sink_m:.2f} m"
    )
    verts = [m.positions.shape[0] for m in meshes.tiles.values()]
    tris = [m.triangles.shape[0] for m in meshes.tiles.values()]
    deck_tris = sum(m.triangles.shape[0] for m in meshes.decks.values())
    lines.append(
        f"meshes: {len(meshes.tiles)} tiles, {sum(verts)} vertices, {sum(tris)} triangles "
        f"(skirts {meshes.skirt_triangles}), max per tile {max(verts)} vertices / "
        f"{max(tris)} triangles; decks {len(meshes.decks)} tiles, {deck_tris} triangles; "
        f"junction fans {meshes.junctions}, joints {meshes.joints}, setbacks capped "
        f"{meshes.setbacks_capped}, triangles dropped {meshes.triangles_dropped}, "
        f"excluded {len(meshes.excluded)}"
    )
    lines.append("times (s): " + ", ".join(f"{k} {v:.2f}" for k, v in times.items()))
    print("\n" + "\n".join(lines))

    assert len(vehicle.edges) > 500
    assert max(verts) < 0xFFFF
    assert after.min() >= gr.ROAD_CLEARANCE_M - 1e-3
    assert times["grade terrain + sink"] < 30.0
