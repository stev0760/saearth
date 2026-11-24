"""The real water fetch for the Lock Haven, PA core, end to end with roads.

Runs only when SAEARTH_NETWORK_TESTS is set. Cache: <SAEARTH_LIBRARY>/cache when set,
else a pytest temp folder. Run with ``-s`` to see the figures.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import numpy as np
import pytest

from saearth.config import ENV_LIBRARY
from saearth.fetch.dem import fetch_dem
from saearth.fetch.roads import fetch_roads, roads_bbox
from saearth.fetch.water import fetch_water
from saearth.generate import roads as gr
from saearth.generate import water as gw
from saearth.generate.heightgrid import grid_bbox, sample_heights
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import build_graph

LOCK_HAVEN = (41.1378, -77.4508)
EXTENT = (-3000.0, 3000.0)
SPACING = 12.5
ORIGIN = (-3000.0, -3000.0)


@pytest.mark.skipif(
    not os.environ.get("SAEARTH_NETWORK_TESTS"), reason="SAEARTH_NETWORK_TESTS is not set"
)
def test_lock_haven_water_end_to_end(tmp_path: Path) -> None:
    library = os.environ.get(ENV_LIBRARY)
    cache = Path(library) / "cache" if library else tmp_path / "cache"
    frame = LocalFrame(*LOCK_HAVEN)
    times: dict[str, float] = {}
    t = time.perf_counter()
    fetched = fetch_water(cache, *roads_bbox(frame, EXTENT))
    times["fetch water"] = time.perf_counter() - t
    t = time.perf_counter()
    build = gw.build_water_bodies(fetched.raw, frame, EXTENT)
    times["bodies"] = time.perf_counter() - t
    lines = [
        f"OSM water data {fetched.osm_base}: {len(fetched.raw.ways)} ways, "
        f"{len(fetched.raw.relations)} relations"
    ]
    lines.append(
        f"water bodies: {len(build.bodies)}, "
        f"total {sum(b.area_m2 for b in build.bodies) / 1e4:.1f} ha"
    )
    for b in sorted(build.bodies, key=lambda b: -b.area_m2):
        lines.append(f"  {b.id} {b.kind} {b.name or '-'} {b.area_m2 / 1e4:.2f} ha")
    lines.append(f"dropped at build: {len(build.dropped)}")
    lines += [f"  {fid}: {why}" for fid, why in build.dropped]

    heights = sample_heights(frame, fetch_dem(cache, *grid_bbox(frame, EXTENT)), EXTENT, SPACING)
    t = time.perf_counter()
    levels = gw.estimate_levels(build, heights, SPACING, ORIGIN)
    times["levels"] = time.perf_counter() - t
    for r in levels.regions:
        lines.append(
            f"level {r.body_id}#{r.reach} {r.kind}: {r.level_m:.2f} m from {r.samples} "
            f"samples (p10-p90 spread {r.spread_m:.2f} m), {r.patch.area_m2 / 1e4:.2f} ha"
        )

    graph = gr.clean_graph(
        build_graph(fetch_roads(cache, *roads_bbox(frame, EXTENT)).raw, frame, EXTENT).graph
    ).graph
    t = time.perf_counter()
    graded = gr.grade_terrain(heights, SPACING, ORIGIN, graph, road_clearance_m=gr.ROAD_CLEARANCE_M)
    times["roads"] = time.perf_counter() - t
    t = time.perf_counter()
    carve = gw.carve_water(graded, graph, levels)
    times["carve"] = time.perf_counter() - t
    t = time.perf_counter()
    cover = gw.cover_water(carve)
    times["cover"] = time.perf_counter() - t
    t = time.perf_counter()
    check = gw.check_cover(carve, cover)
    times["check"] = time.perf_counter() - t
    final_depth = np.where(cover.bed, carve.levels_at_nodes - np.asarray(cover.grade.heights), 0.0)
    d = final_depth[cover.bed]
    lines.append(
        f"bed: {d.size} grid nodes under water, depth p10 {np.percentile(d, 10):.2f}, "
        f"p50 {np.percentile(d, 50):.2f}, p90 {np.percentile(d, 90):.2f}, max {d.max():.2f} m; "
        f"share deeper than 1 m {np.mean(d > 1.0) * 100:.0f} %"
    )
    lines.append(
        f"nodes kept under roads {carve.protected_nodes}, bank lip {carve.lip_nodes}, "
        f"fringe filled {cover.filled_nodes}"
    )
    lines.append(f"non-bridge roads crossing water: {list(carve.roads_in_water)}")
    lines.append(
        f"quads {len(cover.rects)} (stock limit 301, budget {gw.MAX_QUADS}), distinct corners "
        f"{cover.unique_corners} (limit 1021), 500 m block entries {cover.block_entries} in "
        f"{cover.blocks_used} blocks (list 701)"
    )
    lines.append(
        f"visible water {cover.water_area_m2 / 1e4:.1f} ha, "
        f"covered {cover.covered_area_m2 / 1e4:.1f} ha, "
        f"spill under banks {cover.spill_area_m2 / 1e4:.1f} ha"
    )
    lines.append(
        f"check on a 1 m lattice ({check.points} points): dry ground under water "
        f"{check.flooded_dry_m2:.0f} m2 (stand-in terrain {check.flooded_lod_m2:.0f} m2), "
        f"water left uncovered {check.missed_water_m2:.0f} m2, overlap {check.overlap_m2:.0f} m2"
    )
    lines.append(f"dropped for the budget: {[n for n, _ in cover.dropped_regions]}")
    lines.append(f"filled away (no quad left): {list(cover.hidden_regions)}")
    lines.append("times (s): " + ", ".join(f"{k} {v:.2f}" for k, v in times.items()))
    print("\n" + "\n".join(lines))

    assert len(cover.rects) <= gw.MAX_QUADS
    assert cover.unique_corners <= 1021 and cover.block_entries <= 701
    assert check.flooded_dry_m2 == 0 and check.missed_water_m2 == 0
    river = [r for r in levels.regions if r.kind == "river" and r.patch.area_m2 > 1e5]
    assert river and all(160.0 < r.level_m < 168.0 for r in river)
