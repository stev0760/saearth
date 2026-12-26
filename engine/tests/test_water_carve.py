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


def test_a_narrow_channel_between_grid_nodes_shows_its_water() -> None:
    # A 6 m wide mapped stream running between two rows of 12.5 m grid nodes, with the
    # elevation 1 m above its level everywhere: no node lies in it, yet its drawn ground
    # (the channel's own surface, ``channelbank``) lies under its level inside it and
    # over it beside it, and the grid itself is not cut. With the handover width at 0
    # it is a channel (by default so narrow a stream is a creek: test_water_creeks).
    from saearth.generate._roadgrade import GridSpec, sample_triangles
    from test_water_scene import RawBuilder

    b = RawBuilder()
    outline = [(-390.0, 3.0), (390.0, 3.0), (390.0, 9.0), (-390.0, 9.0)]
    b.way(1, b.ring(outline), natural="water", water="river", name="Thin Run")
    build = build_water_bodies(b.build(), FRAME, EXTENT, min_area_m2=100.0)
    gx, _ = np.meshgrid(AXIS, AXIS)
    h = np.full(gx.shape, 100.0, dtype=np.float32)
    levels = estimate_levels(build, h - 1.0, SPACING, ORIGIN)
    graded = grade_terrain(h, SPACING, ORIGIN, RoadGraph((), ()), road_clearance_m=0.05)
    carve = carve_water(graded, RoadGraph((), ()), levels, creek_width_m=0.0)
    level = levels.regions[0].level_m
    assert carve.channel_cut is not None
    assert (np.asarray(carve.grade.heights) >= np.asarray(graded.heights) - 1e-6).all()
    xs = np.arange(-300.0, 300.0, 10.0)
    spec = GridSpec(SPACING, ORIGIN[0], ORIGIN[1], AXIS.size, AXIS.size)
    for y, under in ((6.0, True), (1.0, False), (11.0, False)):
        ys = np.full(xs.size, y)
        g = sample_triangles(np.asarray(carve.grade.heights, dtype=np.float64), spec, xs, ys)
        v, _ = carve.channel_cut.visible(xs, ys, g)
        assert ((v < level) if under else (v >= level)).all(), y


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


# --- slipways (docs/spikes/102) ----------------------------------------------------

SLIP = "osm:way/900"


def slipway_roads(*, tail: bool = False, end_y: float = 31.0) -> RoadGraph:
    """A lane along the north bank and a slipway road from it down to the water's edge
    (the river's bank is at y = 30). With ``tail`` another road leaves the slipway's
    water end, so that end is a junction, not a dead end."""
    from saearth.model.roadgraph import RoadNode
    from test_water_scene import edge

    n = {"w": (-300.0, 90.0), "top": (-250.0, 90.0), "e": (-200.0, 90.0), "foot": (-250.0, end_y)}
    es = [
        edge("lane_w", "w", "top", [n["w"], n["top"]]),
        edge("lane_e", "top", "e", [n["top"], n["e"]]),
        edge(
            "slip#0",
            "top",
            "foot",
            [n["top"], n["foot"]],
            highway="service",
            width_m=4.0,
            source_id=SLIP,
        ),
    ]
    if tail:
        n["far"] = (-150.0, end_y)
        es.append(edge("shore", "foot", "far", [n["foot"], n["far"]], highway="service"))
    return RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in n.items()), tuple(es))


def slip_setup(graph: RoadGraph, slipways: tuple[str, ...] = (SLIP,)):  # type: ignore[no-untyped-def]
    h = terrain()
    build = build_water_bodies(river_raw(), FRAME, EXTENT)
    levels = estimate_levels(build, h, SPACING, ORIGIN)
    graded = grade_terrain(h, SPACING, ORIGIN, graph)
    return graded, carve_water(graded, graph, levels, slipways=slipways)


def test_a_slipway_ends_under_the_surface() -> None:
    from saearth.generate._roadgrade import GridSpec, sample_triangles
    from saearth.generate.water import (
        SLIPWAY_DIP_M,
        SLIPWAY_GRADE,
        BuiltWater,
        check_cover,
        cover_water,
    )

    graded, carve = slip_setup(slipway_roads())
    (ramp,) = carve.slipways
    assert ramp.edge_id == "slip#0" and ramp.at_end and not carve.slipway_notes
    old, new = graded.profiles["slip#0"], carve.grade.profiles["slip#0"]
    # The road was a dry pad above the water; now its end is under the surface.
    assert old.z[-1] > LEVEL
    assert new.z[-1] == pytest.approx(LEVEL - SLIPWAY_DIP_M, abs=1e-6)
    assert ramp.end_z == new.z[-1] and ramp.under_m == pytest.approx(SLIPWAY_DIP_M)
    assert carve.grade.node_heights["foot"] == pytest.approx(new.z[-1])
    # Drivable all the way: never steeper than the limit, never climbing, and the land
    # end still meets the lane where it did.
    slope = np.diff(new.z) / np.diff(new.s)
    assert slope.min() >= -SLIPWAY_GRADE - 1e-9 and slope.max() <= 1e-9
    assert new.z[0] == old.z[0]
    assert carve.grade.node_heights["top"] == graded.node_heights["top"]
    assert (new.z <= old.z + 1e-12).all()
    # The ground lies under the ramp, and it is a ramp into water, not a road in water.
    heights = np.asarray(carve.grade.heights, dtype=np.float64)
    spec = GridSpec(SPACING, *ORIGIN, *heights.shape)
    under = sample_triangles(heights, spec, new.xy[:, 0], new.xy[:, 1])
    assert (under <= new.z + 1e-6).all()
    assert under[-1] < LEVEL
    assert "slip#0" not in carve.roads_in_water
    # Water is drawn over the ramp's end, and the cover is still sound.
    cover = cover_water(carve)
    built = BuiltWater(cover.rects, cover.grade.heights, SPACING, ORIGIN)
    ex, ey = new.xy[-1:, 0], new.xy[-1:, 1]
    assert built.level(ex, ey)[0] == pytest.approx(LEVEL)
    assert built.depth(ex, ey)[0] >= SLIPWAY_DIP_M - 1e-3
    check = check_cover(carve, cover)
    assert check.flooded_dry_m2 == 0.0 and check.missed_water_m2 == 0.0
    # The bed goes on down beyond the end: a boat floats off the ramp.
    assert carve.depth[node(-250.0, 12.5)] > SLIPWAY_DIP_M


def test_roads_that_are_not_slipways_are_unchanged() -> None:
    graph = slipway_roads()
    graded, plain = slip_setup(graph, ())
    assert not plain.slipways
    # Without the slipway rule the road keeps its profile and its pad.
    assert np.array_equal(plain.grade.profiles["slip#0"].z, graded.profiles["slip#0"].z)
    _graded, carve = slip_setup(graph)
    for eid in ("lane_w", "lane_e"):
        assert np.array_equal(carve.grade.profiles[eid].z, graded.profiles[eid].z)
    # Only ground round the ramp moved; the causeway scene's rule still holds.
    moved = np.asarray(carve.grade.heights) != np.asarray(plain.grade.heights)
    rows, cols = np.nonzero(moved)
    assert rows.size > 0
    assert (np.abs(AXIS[cols] + 250.0) <= 25.0).all() and (AXIS[rows] >= 0.0).all()
    _h, causeway_graded, causeway = setup(roads())
    r, c = node(-200.0, 0.0)
    assert causeway.grade.heights[r, c] == causeway_graded.heights[r, c]
    assert causeway.roads_in_water == ("causeway",)


def test_a_slipway_that_joins_a_road_at_the_water_is_left_alone() -> None:
    graded, carve = slip_setup(slipway_roads(tail=True))
    assert not carve.slipways
    assert carve.slipway_notes == (
        "slipway slip#0: its water end joins another road, left as a road",
    )
    assert np.array_equal(carve.grade.profiles["slip#0"].z, graded.profiles["slip#0"].z)


def test_a_slipway_away_from_the_water_is_left_alone() -> None:
    graded, carve = slip_setup(slipway_roads(end_y=60.0))
    assert not carve.slipways
    assert carve.slipway_notes == (
        "slipway slip#0: does not reach the mapped water, left as a road",
    )
    assert np.array_equal(
        np.asarray(carve.grade.heights),
        np.asarray(slip_setup(slipway_roads(end_y=60.0), ())[1].grade.heights),
    )
    del graded


def test_a_slipway_too_short_for_the_grade_limit_keeps_the_limit() -> None:
    from saearth.generate.water import SLIPWAY_GRADE

    # A terrace 9 m over the river from y = 40: the 59 m ramp would need more than 15 %.
    h = terrain()
    _, gy = np.meshgrid(AXIS, AXIS)
    h = np.where(gy >= 40.0, h + 9.0, h).astype(np.float32)
    graph = slipway_roads()
    build = build_water_bodies(river_raw(), FRAME, EXTENT)
    levels = estimate_levels(build, terrain(), SPACING, ORIGIN)
    graded = grade_terrain(h, SPACING, ORIGIN, graph)
    carve = carve_water(graded, graph, levels, slipways=(SLIP,))
    old, new = graded.profiles["slip#0"], carve.grade.profiles["slip#0"]
    assert (old.z[0] - LEVEL) / old.length > SLIPWAY_GRADE
    slope = np.diff(new.z) / np.diff(new.s)
    assert slope.min() >= -SLIPWAY_GRADE - 1e-9
    assert new.z[0] == old.z[0] and new.z[-1] < old.z[-1]
    (ramp,) = carve.slipways
    assert ramp.under_m < 0.0  # it ends dry, and the build says so
    (note,) = carve.slipway_notes
    assert note.startswith("slipway slip#0: too short to reach the water at 15%")


def test_a_slipway_into_water_the_cover_leaves_out_is_a_road_again() -> None:
    """The stock water limits leave the slipway's water out (here every quad): the
    ramp is not graded down into a dry hollow, its profile, its end's height and the
    ground it sank are as without the slipway rule, and the note says so. With the
    water kept the ramp stays (docs/spikes/102)."""
    from saearth.build.glue.mapextras import slipway_note
    from saearth.generate.water import cover_water

    graph = slipway_roads()
    graded, carve = slip_setup(graph)
    assert carve.slipways
    _graded, plain = slip_setup(graph, ())
    dry = cover_water(carve, max_quads=0)
    assert dry.dropped_regions and not dry.slipways
    assert np.array_equal(dry.grade.profiles["slip#0"].z, graded.profiles["slip#0"].z)
    assert dry.grade.node_heights["foot"] == graded.node_heights["foot"]
    without = cover_water(plain, max_quads=0)
    assert np.array_equal(np.asarray(dry.grade.heights), np.asarray(without.grade.heights))
    assert any("slip#0" in n and "left as a road" in n for n in dry.slipway_notes)
    assert "graded into the water: 0" in slipway_note(dry)
    # Deterministic, and the kept water keeps its ramp.
    again = cover_water(slip_setup(graph)[1], max_quads=0)
    assert np.array_equal(np.asarray(again.grade.heights), np.asarray(dry.grade.heights))
    wet = cover_water(carve)
    assert [r.edge_id for r in wet.slipways] == ["slip#0"]
    assert np.array_equal(wet.grade.profiles["slip#0"].z, carve.grade.profiles["slip#0"].z)
