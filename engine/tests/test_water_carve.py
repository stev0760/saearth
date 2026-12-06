"""Carving river beds into a road-graded grid."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.generate.roads import grade_terrain
from saearth.generate.water import (
    BED_DEPTH_M,
    BED_RAMP_M,
    SILL_M,
    build_water_bodies,
    carve_water,
    estimate_levels,
)
from saearth.model.roadgraph import RoadGraph
from test_water_scene import (
    EXTENT,
    FRAME,
    LEVEL,
    ORIGIN,
    SPACING,
    river_raw,
    roads,
    terrain,
)

AXIS = np.arange(EXTENT[0], EXTENT[1] + SPACING / 2, SPACING)


def setup(graph: RoadGraph, *, step: bool = False):  # type: ignore[no-untyped-def]
    h = terrain(step=step)
    build = build_water_bodies(river_raw(), FRAME, EXTENT)
    levels = estimate_levels(build, h, SPACING, ORIGIN)
    graded = grade_terrain(h, SPACING, ORIGIN, graph, road_clearance_m=0.05)
    return h, graded, carve_water(graded, graph, levels)


def node(x: float, y: float) -> tuple[int, int]:
    return int(np.argmin(np.abs(AXIS - y))), int(np.argmin(np.abs(AXIS - x)))


def test_depth_profile_ramps_from_the_bank() -> None:
    _h, _graded, carve = setup(RoadGraph((), ()))
    col = node(-250.0, 0.0)[1]
    rows = [node(-250.0, y)[0] for y in (-25.0, -12.5, 0.0)]
    depths = [float(carve.depth[r, col]) for r in rows]
    assert 0 < depths[0] < depths[1] <= depths[2] <= BED_DEPTH_M["river"] + 1e-6
    # Half width 30 m against a 40 m ramp: the middle is not at full depth.
    t = min(30.0 / BED_RAMP_M["river"], 1.0)
    assert depths[2] == pytest.approx(BED_DEPTH_M["river"] * t * t * (3 - 2 * t), abs=0.6)
    bed = np.asarray(carve.grade.heights)
    assert bed[rows[2], col] == pytest.approx(LEVEL - depths[2], abs=1e-3)


def test_banks_and_land_are_untouched() -> None:
    _h, graded, carve = setup(RoadGraph((), ()))
    land = np.ix_(np.abs(AXIS) > 40.0, AXIS < 150.0)  # west of the pond
    assert np.array_equal(np.asarray(carve.grade.heights)[land], np.asarray(graded.heights)[land])
    assert (np.asarray(carve.grade.heights) <= np.asarray(graded.heights) + 1e-6).all()


def test_island_is_not_carved() -> None:
    _h, graded, carve = setup(RoadGraph((), ()))
    r, c = node(0.0, 0.0)
    assert carve.grade.heights[r, c] == graded.heights[r, c]
    assert not carve.bed[r, c]


def test_bed_under_a_bridge_is_carved_but_not_under_a_causeway() -> None:
    g = roads()
    _h, graded, carve = setup(g)
    r, c = node(150.0, 0.0)
    assert carve.depth[r, c] > 1.0  # under the bridge
    r2, c2 = node(-200.0, 0.0)
    assert carve.grade.heights[r2, c2] == graded.heights[r2, c2]  # under the causeway
    assert carve.roads_in_water == ("causeway",)
    assert carve.protected_nodes > 0


def test_sill_at_a_reach_step() -> None:
    _h, _graded, carve = setup(RoadGraph((), ()), step=True)
    heights = np.asarray(carve.grade.heights)
    r = node(0.0, 25.0)[0]
    upper = node(-12.5, 25.0)[1]  # last upper-reach node before x = 0
    assert heights[r, upper] >= LEVEL - SILL_M - 1e-3
    deep = node(-200.0, 0.0)
    assert heights[deep] < LEVEL - 1.0


def test_carve_requires_road_grading_first() -> None:
    build = build_water_bodies(river_raw(), FRAME, EXTENT)
    levels = estimate_levels(build, terrain(), SPACING, ORIGIN)
    graded = grade_terrain(terrain(), SPACING, ORIGIN, RoadGraph((), ()))
    from dataclasses import replace

    with pytest.raises(ValueError, match="roads first"):
        carve_water(replace(graded, spacing=0.0), RoadGraph((), ()), levels)


def test_a_buffered_river_cuts_no_trench_through_high_ground() -> None:
    # A centreline river (no mapped area) over flat ground at 100 m with a 15 m mound
    # across it: the mound is a guess gone wrong (a culvert, a valley side), not water.
    from test_water_scene import RawBuilder

    b = RawBuilder()
    b.way(1, b.line([(-390.0, 0.0), (390.0, 0.0)]), waterway="river", width="30")
    build = build_water_bodies(b.build(), FRAME, EXTENT)
    gx, _ = np.meshgrid(AXIS, AXIS)
    h = np.full(gx.shape, 100.0, dtype=np.float32)
    h[:, np.abs(AXIS) < 30.0] = 115.0
    levels = estimate_levels(build, h, SPACING, ORIGIN)
    graded = grade_terrain(h, SPACING, ORIGIN, RoadGraph((), ()), road_clearance_m=0.05)
    carve = carve_water(graded, RoadGraph((), ()), levels)
    r, c = node(0.0, 0.0)
    assert carve.grade.heights[r, c] == pytest.approx(115.0)
    r, c = node(-300.0, 0.0)
    assert carve.grade.heights[r, c] < 100.0  # the river itself is carved


def test_a_narrow_creek_between_grid_nodes_gets_its_channel_cut() -> None:
    # A 6 m wide mapped creek running between two rows of 12.5 m grid nodes, with the
    # elevation 1 m above its level everywhere: no node lies in it, yet the nodes of the
    # cells it runs through are cut under its level so the water shows.
    from saearth.generate.water import CHANNEL_DEPTH_M
    from test_water_scene import RawBuilder

    b = RawBuilder()
    outline = [(-390.0, 3.0), (390.0, 3.0), (390.0, 9.0), (-390.0, 9.0)]
    b.way(1, b.ring(outline), natural="water", water="river", name="Thin Run")
    build = build_water_bodies(b.build(), FRAME, EXTENT, min_area_m2=100.0)
    gx, _ = np.meshgrid(AXIS, AXIS)
    h = np.full(gx.shape, 100.0, dtype=np.float32)
    levels = estimate_levels(build, h - 1.0, SPACING, ORIGIN)
    graded = grade_terrain(h, SPACING, ORIGIN, RoadGraph((), ()), road_clearance_m=0.05)
    carve = carve_water(graded, RoadGraph((), ()), levels)
    level = levels.regions[0].level_m
    for y in (0.0, 12.5):
        r, c = node(0.0, y)
        assert carve.grade.heights[r, c] <= level - CHANNEL_DEPTH_M + 1e-4
        assert carve.node_region[r, c] >= 0
    r, c = node(0.0, 25.0)
    assert carve.grade.heights[r, c] == pytest.approx(100.0)


def test_a_map_without_water_is_left_as_graded() -> None:
    # A mountain map whose only water is creeks too small to keep has no water region at
    # all: the grid is the road grade, unchanged, and nothing is water.
    from test_water_scene import RawBuilder

    build = build_water_bodies(RawBuilder().build(), FRAME, EXTENT)
    h = terrain()
    levels = estimate_levels(build, h, SPACING, ORIGIN)
    assert not levels.regions
    graded = grade_terrain(h, SPACING, ORIGIN, RoadGraph((), ()), road_clearance_m=0.05)
    carve = carve_water(graded, RoadGraph((), ()), levels)
    assert np.array_equal(np.asarray(carve.grade.heights), np.asarray(graded.heights))
    assert not carve.bed.any()
    assert (carve.node_region == -1).all()
