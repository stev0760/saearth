"""The real building fetch for the Lock Haven, PA core, end to end on graded terrain.

Runs only when SAEARTH_NETWORK_TESTS is set. Cache: <SAEARTH_LIBRARY>/cache when set,
else a pytest temp folder. Run with ``-s`` to see the figures.
"""

from __future__ import annotations

import os
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from saearth.config import ENV_LIBRARY
from saearth.fetch.buildings import buildings_bbox, fetch_buildings
from saearth.fetch.dem import fetch_dem
from saearth.fetch.roads import fetch_roads, roads_bbox
from saearth.fetch.water import fetch_water
from saearth.generate import buildings as gb
from saearth.generate import roads as gr
from saearth.generate import water as gw
from saearth.generate.heightgrid import grid_bbox, sample_heights
from saearth.model.buildings import build_buildings
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import build_graph

LOCK_HAVEN = (41.1378, -77.4508)
EXTENT = (-3000.0, 3000.0)
SPACING = 12.5
ORIGIN = (-3000.0, -3000.0)
LOD_STRIDE = 10


@pytest.mark.skipif(
    not os.environ.get("SAEARTH_NETWORK_TESTS"), reason="SAEARTH_NETWORK_TESTS is not set"
)
def test_lock_haven_buildings_end_to_end(tmp_path: Path) -> None:
    library = os.environ.get(ENV_LIBRARY)
    cache = Path(library) / "cache" if library else tmp_path / "cache"
    frame = LocalFrame(*LOCK_HAVEN)
    times: dict[str, float] = {}
    lines: list[str] = []

    t = time.perf_counter()
    fetched = fetch_buildings(cache, *buildings_bbox(frame, EXTENT))
    times["fetch"] = time.perf_counter() - t
    tagged = sum(1 for w in fetched.raw.ways if w.tag_map().keys() & {"building", "building:part"})
    lines.append(
        f"OSM building data {fetched.osm_base}: {len(fetched.raw.ways)} ways "
        f"({tagged} tagged as building or part), {len(fetched.raw.relations)} relations"
    )
    t = time.perf_counter()
    bset = build_buildings(fetched.raw, frame, EXTENT)
    times["model"] = time.perf_counter() - t
    lines.append(f"model: {bset.notes[0]}")
    reasons = Counter("below minimum area" if "below" in why else why for _, why in bset.dropped)
    lines.append(f"dropped: {dict(sorted(reasons.items()))}")
    lines += [f"  repaired {fid}: {why}" for fid, why in bset.repaired]
    lines.append(f"classes: {dict(sorted(Counter(b.type_class for b in bset.buildings).items()))}")
    lines.append(
        f"attached {sum(b.attached for b in bset.buildings)}, on campus "
        f"{sum(b.on_campus for b in bset.buildings)}, campuses "
        f"{[(c.id, c.name) for c in bset.campuses]}"
    )

    t = time.perf_counter()
    hres = gb.decide_heights(bset.buildings)
    roofs = gb.decide_roofs(hres.buildings)
    times["heights and roofs"] = time.perf_counter() - t
    shares = ", ".join(f"{k} {v * 100:.1f} %" for k, v in hres.shares().items())
    lines.append(f"height source: {shares}")
    lines.append(f"height rule rows: {dict(hres.by_rule)}")
    lines.append(f"tag values ignored: {len(hres.ignored)} {list(hres.ignored)[:5]}")
    lines.append(f"roofs: {dict(roofs.by_form)}; houses kept flat because {dict(roofs.reasons)}")
    eaves = np.array([b.height_m for b in roofs.buildings])
    lines.append(
        f"building height p10 {np.percentile(eaves, 10):.1f}, p50 "
        f"{np.percentile(eaves, 50):.1f}, p90 {np.percentile(eaves, 90):.1f}, "
        f"max {eaves.max():.1f} m"
    )

    heights = sample_heights(frame, fetch_dem(cache, *grid_bbox(frame, EXTENT)), EXTENT, SPACING)
    graph = gr.clean_graph(
        build_graph(fetch_roads(cache, *roads_bbox(frame, EXTENT)).raw, frame, EXTENT).graph
    ).graph
    water = gw.build_water_bodies(fetch_water(cache, *roads_bbox(frame, EXTENT)).raw, frame, EXTENT)
    levels = gw.estimate_levels(water, heights, SPACING, ORIGIN)
    graded = gr.grade_terrain(heights, SPACING, ORIGIN, graph, road_clearance_m=gr.ROAD_CLEARANCE_M)
    final = gw.carve_water(graded, graph, levels).grade.heights

    t = time.perf_counter()
    meshes = gb.build_building_meshes(
        roofs.buildings, final, SPACING, ORIGIN, lod_stride=LOD_STRIDE
    )
    times["meshes"] = time.perf_counter() - t
    t = time.perf_counter()
    overlaps = gb.find_overlaps(roofs.buildings, graph, water)
    times["overlaps"] = time.perf_counter() - t

    service = sum(r.service for r in overlaps.roads)
    lines.append(
        f"overlaps: {len(overlaps.roads)} on a carriageway ({service} of them service roads), "
        f"{len(overlaps.water)} in water"
    )
    lines += [f"  {fid}: {why}" for fid, why in overlaps.needs_a_look()[:12]]
    lines.append(f"skipped: {list(meshes.skipped)}")
    lines.append(f"collision split at tile lines: {list(meshes.collision_split)}")
    lines.append(f"collision excluded: {list(meshes.collision_excluded)}")
    lines.append(f"roofs flattened: {list(meshes.roofs_flattened)}")
    sq = np.array([v for _, v in meshes.squared]) if meshes.squared else np.zeros(1)
    lines.append(
        f"pitched houses squared to their rectangle: {len(meshes.squared)}, area change "
        f"p50 {np.percentile(sq, 50):.1f} %, max {sq.max():.1f} %"
    )
    stats = meshes.stats()
    for name, s in stats.items():
        lines.append(
            f"{name}: {s['tiles']} tiles, {s['triangles']} triangles, {s['vertices']} vertices; "
            f"per tile max {s['max_triangles']} triangles, {s['max_vertices']} vertices "
            f"(tile {s['max_tile']})"
        )
    per_tile = Counter(st.tile for st in meshes.standing)
    dense, count = max(per_tile.items(), key=lambda kv: (kv[1], -kv[0]))
    lines.append(f"densest tile {dense}: {count} buildings")
    lift = np.array([st.floor_z - st.ground_min_z for st in meshes.standing])
    lines.append(
        f"floor above lowest ground (slope under footprint): p50 {np.percentile(lift, 50):.2f}, "
        f"p90 {np.percentile(lift, 90):.2f}, max {lift.max():.2f} m"
    )
    lines.append("times (s): " + ", ".join(f"{k} {v:.2f}" for k, v in times.items()))
    print("\n" + "\n".join(lines))

    assert len(bset.buildings) > 500
    assert sum(hres.by_source.values()) == len(bset.buildings)
    assert stats["collision"]["max_vertices"] < 65535
    assert stats["collision"]["max_triangles"] < 65535
    assert all(st.base_z < st.ground_min_z <= st.floor_z < st.eave_z for st in meshes.standing)
