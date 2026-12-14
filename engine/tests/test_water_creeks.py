"""Narrow streams (docs/spikes/110): creeks drawn as dry ground beds under
``CREEK_WIDTH_M``, channels with a smooth shore for the rest (``channelbank``)."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest
from numpy.typing import NDArray

from saearth.fetch.water import RawWater
from saearth.generate import channelbank
from saearth.generate._roadgrade import GradeResult, GridSpec, sample_triangles
from saearth.generate.roads import grade_terrain
from saearth.generate.water import (
    CREEK_WIDTH_M,
    ROAD_DRY_M,
    BuiltWater,
    WaterCarve,
    build_water_bodies,
    carve_water,
    cover_water,
    estimate_levels,
)
from saearth.model.roadgraph import RoadGraph, RoadNode
from test_water_scene import EXTENT, FRAME, ORIGIN, SPACING, RawBuilder, edge, river_raw, terrain

F64 = NDArray[np.float64]
B = NDArray[np.bool_]
AXIS = np.arange(EXTENT[0], EXTENT[1] + SPACING / 2, SPACING)
NO_ROADS = RoadGraph((), ())


def strip(points: list[tuple[float, float]], widths: list[float]) -> list[tuple[float, float]]:
    """The outline of a stream along a polyline of straight legs, each leg its own
    width (a step in width at the joints)."""
    left: list[tuple[float, float]] = []
    right: list[tuple[float, float]] = []
    for ((ax, ay), (bx, by)), w in zip(itertools.pairwise(points), widths, strict=True):
        d = math.hypot(bx - ax, by - ay)
        nx, ny = -(by - ay) / d * w / 2, (bx - ax) / d * w / 2
        left += [(ax + nx, ay + ny), (bx + nx, by + ny)]
        right += [(ax - nx, ay - ny), (bx - nx, by - ny)]
    return left + right[::-1]


def stream_raw(points: list[tuple[float, float]], widths: list[float]) -> RawWater:
    b = RawBuilder()
    b.way(1, b.ring(strip(points, widths)), natural="water", water="river", name="Slope Run")
    b.way(2, b.line(points), waterway="river", name="Slope Run", width=f"{min(widths):g}")
    return b.build()


def slope() -> NDArray[np.float32]:
    """Ground falling 2 % to the east: 120 m at the west edge, 104 m at the east."""
    gx, _ = np.meshgrid(AXIS, AXIS)
    out: NDArray[np.float32] = (112.0 - 0.02 * gx).astype(np.float32)
    return out


DIAGONAL = [(-380.0, -300.0), (380.0, 300.0)]


def scene(
    raw: RawWater,
    h: NDArray[np.float32],
    graph: RoadGraph = NO_ROADS,
    *,
    width_m: float = CREEK_WIDTH_M,
    dem: NDArray[np.float32] | None = None,
) -> tuple[GradeResult, WaterCarve]:
    build = build_water_bodies(raw, FRAME, EXTENT, min_area_m2=100.0)
    levels = estimate_levels(build, h if dem is None else dem, SPACING, ORIGIN)
    graded = grade_terrain(h, SPACING, ORIGIN, graph, road_clearance_m=0.05)
    carve = carve_water(graded, graph, levels, creek_width_m=width_m)
    return graded, carve


def node_xy(r: int, c: int) -> tuple[float, float]:
    return ORIGIN[0] + c * SPACING, ORIGIN[1] + r * SPACING


def cell_of(x: float, y: float, cols: int) -> int:
    return int((y - ORIGIN[1]) // SPACING) * cols + int((x - ORIGIN[0]) // SPACING)


def centreline(points: list[tuple[float, float]], step: float = 10.0) -> list[tuple[float, float]]:
    (ax, ay), (bx, by) = points[0], points[-1]
    n = int(math.hypot(bx - ax, by - ay) // step)
    return [(ax + (bx - ax) * t / n, ay + (by - ay) * t / n) for t in range(n + 1)]


# --- D: creeks as ground -------------------------------------------------------------


def surface_at(carve: WaterCarve, x: F64, y: F64) -> tuple[F64, F64, F64, B, F64]:
    """(drawn ground, level, signed distance, dry bed, terrain) at points."""
    cut = carve.channel_cut
    assert cut is not None
    g = sample_triangles(
        np.asarray(carve.grade.heights, dtype=np.float64),
        GridSpec(SPACING, ORIGIN[0], ORIGIN[1], AXIS.size, AXIS.size),
        x,
        y,
    )
    v, lv, sd, dry = cut.surface(x, y, g)
    return v, lv, sd, dry, g


def test_a_creek_on_a_slope_is_a_dry_groove_following_its_outline() -> None:
    h = slope()
    graded, carve = scene(stream_raw(DIAGONAL, [8.0]), h)
    assert carve.creek_regions == frozenset(range(len(carve.levels.regions)))
    # Never water, and the grid itself is not cut.
    assert (carve.node_region == -1).all()
    assert not carve.bed.any()
    assert np.array_equal(np.asarray(graded.heights), np.asarray(carve.grade.heights))
    cover = cover_water(carve)
    assert not cover.rects and not cover.dropped_regions
    # Along the line the drawn ground is a groove DRY_DEPTH_M deep; beside the outline
    # it is the terrain.
    pts = np.array(centreline(DIAGONAL)[2:-2])
    v, lv, _, dry, g = surface_at(carve, pts[:, 0], pts[:, 1])
    assert np.isnan(lv).all()
    assert dry.all()
    assert np.allclose(g - v, channelbank.DRY_DEPTH_M, atol=1e-6)
    nx, ny = -0.6, 0.8  # the line's normal
    for off in (7.0, -7.0):
        q = pts + np.array([nx, ny]) * off
        v, _, _, dry, g = surface_at(carve, q[:, 0], q[:, 1])
        assert np.allclose(v, g) and not dry.any()
    # Its ground is drawn finer; trees and kit keep off it.
    assert cover.bed_cells is not None and cover.bed_cells.any()


def test_ragged_outlines_are_cleaned_by_shape() -> None:
    # A stream drawn as two overlapping polygons and a 6 m2 island: the edges inside
    # the water and the island are no shore.
    b = RawBuilder()
    b.way(1, b.ring(strip([(-390.0, 5.0), (10.0, 5.0)], [16.0])), natural="water", water="river")
    b.way(2, b.ring(strip([(-10.0, 5.0), (390.0, 5.0)], [16.0])), natural="water", water="river")
    b.way(3, b.ring([(100.0, 4.0), (103.0, 4.0), (103.0, 6.0), (100.0, 6.0)]), natural="water")
    build = build_water_bodies(b.build(), FRAME, EXTENT, min_area_m2=100.0)
    h = slope()
    levels = estimate_levels(build, h, SPACING, ORIGIN)
    graded = grade_terrain(h, SPACING, ORIGIN, NO_ROADS, road_clearance_m=0.05)
    carve = carve_water(graded, NO_ROADS, levels, creek_width_m=0.0)
    stats = carve.outline_stats
    assert stats is not None and stats.edges_not_shore >= 2
    # The overlap at x = 0 is no shore: the water runs on across it.
    v, lv, _, _, _ = surface_at(carve, np.array([0.0]), np.array([5.0]))
    assert v[0] < lv[0] - 0.5


def test_a_creek_is_grooved_under_a_bridge_but_not_under_a_culvert_road() -> None:
    h = np.full((AXIS.size, AXIS.size), 100.0, dtype=np.float32)
    raw = stream_raw([(-390.0, 5.0), (390.0, 5.0)], [8.0])
    n = {
        "bs": (150.0, -150.0),
        "ba": (150.0, -40.0),
        "bb": (150.0, 40.0),
        "bn": (150.0, 150.0),
        "cs": (-200.0, -150.0),
        "cn": (-200.0, 150.0),
    }
    graph = RoadGraph(
        tuple(RoadNode(k, x, y) for k, (x, y) in n.items()),
        (
            edge("approach_s", "bs", "ba", [n["bs"], n["ba"]]),
            edge("bridge", "ba", "bb", [n["ba"], n["bb"]], bridge=True, layer=1),
            edge("approach_n", "bb", "bn", [n["bb"], n["bn"]]),
            edge("culvert", "cs", "cn", [n["cs"], n["cn"]]),
        ),
    )
    graded, carve = scene(raw, h, graph)
    before = np.asarray(graded.heights, dtype=np.float64)
    after = np.asarray(carve.grade.heights, dtype=np.float64)
    int(np.argmin(np.abs(AXIS - 0.0)))
    int(np.argmin(np.abs(AXIS - 150.0)))
    int(np.argmin(np.abs(AXIS + 200.0)))
    # The grid is not cut; the drawn groove runs under the bridge, not under the road.
    assert np.array_equal(before, after)
    ys = np.array([5.0, 5.0])
    v, _, _, dry, g = surface_at(carve, np.array([150.0, -200.0]), ys)
    assert dry[0] and v[0] < g[0] - channelbank.DRY_DEPTH_M + 1e-6
    assert not dry[1] and v[1] == pytest.approx(g[1])
    # A road over a creek is not a road in water; over a channel it is.
    assert carve.roads_in_water == ()
    _, channel = scene(raw, h, graph, width_m=0.0)
    assert channel.roads_in_water == ("culvert",)


# --- A: channels -------------------------------------------------------------------


def visible_at(carve: WaterCarve, x: F64, y: F64) -> tuple[F64, F64]:
    cut = carve.channel_cut
    assert cut is not None
    g = sample_triangles(
        np.asarray(carve.grade.heights, dtype=np.float64),
        GridSpec(SPACING, ORIGIN[0], ORIGIN[1], AXIS.size, AXIS.size),
        x,
        y,
    )
    v, lv = cut.visible(x, y, g)
    return v, lv


def on_sill(carve: WaterCarve, x: F64, y: F64, reach: float = 3.0) -> B:
    """Points within ``reach`` of a weir's cells (the upper water ends there)."""
    cut = carve.channel_cut
    assert cut is not None
    out = np.zeros(x.shape, dtype=bool)
    for dx in (-reach, 0.0, reach):
        for dy in (-reach, 0.0, reach):
            r, c, ok = cut._cells(x + dx, y + dy)
            out |= ok & cut.sill[r, c]
    return out


def test_a_channel_keeps_the_grid_and_draws_its_shore_on_the_outline() -> None:
    # An 18 m channel along y = 5 on a slope: the grid is not cut; the drawn ground is
    # under the level inside the outline and over it outside, so the shore is the
    # outline, not the edge of a 12.5 m cell.
    h = slope()
    raw = stream_raw([(-390.0, 5.0), (390.0, 5.0)], [18.0])
    graded, carve = scene(raw, h)
    assert carve.channel_regions and not carve.creek_regions
    assert (np.asarray(carve.grade.heights) >= np.asarray(graded.heights) - 1e-6).all()
    xs = np.arange(-300.0, 300.0, 7.3)
    for dy, below in ((0.0, True), (-6.5, True), (6.5, True), (-9.5, False), (9.5, False)):
        ys = np.full(xs.size, 5.0 + dy)
        v, lv = visible_at(carve, xs, ys)
        assert np.isfinite(lv).all()
        free = ~on_sill(carve, xs, ys)
        assert free.sum() > xs.size // 2
        v, lv = v[free], lv[free]
        if below:
            assert (v < lv).all(), dy
        else:
            assert (v >= lv).all(), dy
    # Never above the terrain but for the lip just outside the outline.
    v, lv = visible_at(carve, xs, np.full(xs.size, 5.0 + 20.0))
    g = sample_triangles(
        np.asarray(carve.grade.heights, dtype=np.float64),
        GridSpec(SPACING, ORIGIN[0], ORIGIN[1], AXIS.size, AXIS.size),
        xs,
        np.full(xs.size, 25.0),
    )
    assert (v <= g + 1e-9).all()


def test_a_channel_is_drawn_as_continuous_water_under_its_banks() -> None:
    _graded, carve = scene(stream_raw(DIAGONAL, [18.0]), slope(), width_m=0.0)
    cover = cover_water(carve)
    assert cover.rects and not cover.dropped_regions
    assert cover.uncovered_area_m2 == 0.0
    # Along the line the water is drawn and the drawn ground is under it.
    pts = np.array(centreline(DIAGONAL)[3:-3])
    pts = pts[~on_sill(carve, pts[:, 0], pts[:, 1])]
    lv = BuiltWater(cover.rects, cover.grade.heights, SPACING, ORIGIN).level(pts[:, 0], pts[:, 1])
    v, _own = visible_at(carve, pts[:, 0], pts[:, 1])
    assert np.isfinite(lv).all()
    assert (v < lv).all()
    # They lie wide under the banks: far fewer than the outline's 2 m steps (about 475
    # along this diagonal).
    assert len(cover.rects) < 250


def test_the_finer_ground_meets_the_grid_and_hides_it() -> None:
    _graded, carve = scene(stream_raw(DIAGONAL, [18.0]), slope(), width_m=0.0)
    cover = cover_water(carve)
    h = np.asarray(cover.grade.heights, dtype=np.float64)
    ground = channelbank.channel_ground(h, SPACING, ORIGIN, cover.channel_cut, 0.0)
    assert ground.changed.any() and ground.tiles
    spec = GridSpec(SPACING, ORIGIN[0], ORIGIN[1], AXIS.size, AXIS.size)
    draw = np.asarray(ground.draw_heights, dtype=np.float64)
    # Nodes are lowered only inside the covered area; outside it the grid is the same.
    inside = np.zeros(h.shape, dtype=bool)
    cov = ground.covered
    inside[1:-1, 1:-1] = cov[:-1, :-1] & cov[:-1, 1:] & cov[1:, :-1] & cov[1:, 1:]
    assert np.array_equal(draw[~inside], h[~inside])
    for part in ground.tiles.values():
        tri = part.positions[part.triangles]
        # Every face lies on or over the drawn grid (the grid never shows through).
        cen = tri.mean(axis=1)
        below = sample_triangles(draw, spec, cen[:, 0], cen[:, 1])
        assert (cen[:, 2] >= below - 1e-6).all()
        # A vertex on a node of the area's edge has the grid's own height (no gap).
        fx = (part.positions[:, 0] - ORIGIN[0]) / SPACING
        fy = (part.positions[:, 1] - ORIGIN[1]) / SPACING
        on_node = (np.abs(fx - np.round(fx)) < 1e-9) & (np.abs(fy - np.round(fy)) < 1e-9)
        r = np.round(fy[on_node]).astype(int)
        c = np.round(fx[on_node]).astype(int)
        edge = ~inside[r, c]
        assert np.allclose(part.positions[on_node][edge, 2], h[r[edge], c[edge]])


def test_a_reach_step_is_a_weir_on_the_upper_side() -> None:
    _graded, carve = scene(stream_raw([(-380.0, 0.0), (380.0, 0.0)], [18.0]), slope())
    regs = sorted(carve.channel_regions, key=lambda k: carve.levels.regions[k].reach)
    assert len(regs) >= 2
    cut = carve.channel_cut
    assert cut is not None and cut.sill.any()
    rr, cc = np.nonzero(cut.sill)
    x = cut.lattice_lo + (cc + cut.c0 + 0.5) * cut.lattice_m
    y = cut.lattice_lo + (rr + cut.r0 + 0.5) * cut.lattice_m
    # In the water and its lip (the weir across the stream), not out on the banks.
    own = cut.owners(x, y)
    sd = np.array(
        [
            cut.signed_distance(int(cut.region_body[o]), np.array([px]), np.array([py]))[0]
            for o, px, py in zip(own, x, y, strict=True)
        ]
    )
    wet = sd < channelbank.LEVEE_M
    assert wet.any()
    v, lv = visible_at(carve, x[wet], y[wet])
    assert (v >= lv + channelbank.SILL_LIFT_M - 1e-9).all()


def road_beside(y_road: float) -> RoadGraph:
    n = {"w": (-390.0, y_road), "e": (390.0, y_road)}
    return RoadGraph(
        tuple(RoadNode(k, x, y) for k, (x, y) in n.items()),
        (edge("lane", "w", "e", [n["w"], n["e"]]),),
    )


def test_a_road_beside_a_channel_keeps_its_ground() -> None:
    # A channel along y = 5 and a road 15 m from its middle: the road's ground is
    # never cut, the bank falls from its edge at most 1:1, and no water is drawn on it.
    h = slope()
    graph = road_beside(20.0)
    _graded, carve = scene(stream_raw([(-390.0, 5.0), (390.0, 5.0)], [18.0]), h, graph)
    xs = np.arange(-300.0, 300.0, 3.1)
    for y in (18.0, 20.0, 22.0):
        v, lv = visible_at(carve, xs, np.full(xs.size, y))
        g = sample_triangles(
            np.asarray(carve.grade.heights, dtype=np.float64),
            GridSpec(SPACING, ORIGIN[0], ORIGIN[1], AXIS.size, AXIS.size),
            xs,
            np.full(xs.size, y),
        )
        assert np.allclose(v, g)
    cover = cover_water(carve)
    water = BuiltWater(cover.rects, cover.grade.heights, SPACING, ORIGIN)
    lv = water.level(xs, np.full(xs.size, 20.0))
    road_z = sample_triangles(
        np.asarray(cover.grade.heights, dtype=np.float64),
        GridSpec(SPACING, ORIGIN[0], ORIGIN[1], AXIS.size, AXIS.size),
        xs,
        np.full(xs.size, 20.0),
    )
    assert (~np.isfinite(lv) | (road_z >= lv + ROAD_DRY_M)).all()


# --- the handover ------------------------------------------------------------------


def widening_scene(widths: list[float]) -> tuple[GradeResult, WaterCarve]:
    points = [(-380.0, 0.0), (0.0, 0.0), (380.0, 0.0)]
    return scene(stream_raw(points, widths), slope())


def test_a_stream_that_widens_across_the_handover_changes_once() -> None:
    _, carve = widening_scene([8.0, 18.0])
    regions = carve.levels.regions
    order = sorted(range(len(regions)), key=lambda k: regions[k].reach)
    kinds = ["creek" if k in carve.creek_regions else "channel" for k in order]
    assert kinds[0] == "creek" and kinds[-1] == "channel"
    switch = kinds.index("channel")
    assert all(k == "channel" for k in kinds[switch:])
    # Downstream is east (the ground falls that way): the creek reaches lie west.
    for k in order[:switch]:
        assert regions[k].chainage is not None
    west = [k for k in carve.creek_regions]
    east = [k for k in carve.channel_regions]
    assert max(regions[k].patch.c0 for k in west) < max(regions[k].patch.c0 for k in east)


def test_a_stream_narrowing_downstream_stays_a_channel() -> None:
    _, carve = widening_scene([18.0, 8.0])
    # Wide upstream (west): every reach is a channel, the narrow ones downstream too.
    assert carve.channel_regions == frozenset(range(len(carve.levels.regions)))


# --- what must not change, and the budget ---------------------------------------------


@pytest.mark.parametrize("width_m", [0.0, 1000.0])
def test_a_broad_river_is_untouched_by_the_handover(width_m: float) -> None:
    h = terrain()
    build = build_water_bodies(river_raw(), FRAME, EXTENT)
    levels = estimate_levels(build, h, SPACING, ORIGIN)
    graded = grade_terrain(h, SPACING, ORIGIN, NO_ROADS, road_clearance_m=0.05)
    ref = carve_water(graded, NO_ROADS, levels)
    other = carve_water(graded, NO_ROADS, levels, creek_width_m=width_m)
    assert not ref.creek_regions and not ref.channel_regions
    assert np.array_equal(np.asarray(ref.grade.heights), np.asarray(other.grade.heights))
    assert np.array_equal(ref.node_region, other.node_region)
    assert cover_water(ref).rects == cover_water(other).rects
    # Its bed keeps its river-bed and bank cells.
    cover = cover_water(other)
    assert cover.narrow_bed is not None and not cover.narrow_bed.any()
    assert np.array_equal(cover.class_bed, cover.bed)


def test_a_channel_left_out_for_the_budget_becomes_a_dry_bed() -> None:
    _graded, carve = scene(stream_raw(DIAGONAL, [8.0]), slope(), width_m=0.0)
    cover = cover_water(carve, max_quads=0)
    assert not cover.rects
    assert sorted(cover.channels_as_creeks) == sorted(cover.channels)
    cut = cover.channel_cut
    assert cut is not None and cut.dry is not None and cut.dry.any()
    assert not (cut.owner >= 0).any()  # no channel's ground is cut for water
    pts = np.array(centreline(DIAGONAL)[2:-2])
    g = sample_triangles(
        np.asarray(cover.grade.heights, dtype=np.float64),
        GridSpec(SPACING, ORIGIN[0], ORIGIN[1], AXIS.size, AXIS.size),
        pts[:, 0],
        pts[:, 1],
    )
    v, lv, _, dry = cut.surface(pts[:, 0], pts[:, 1], g)
    assert dry.all() and np.isnan(lv).all()
    assert np.allclose(g - v, channelbank.DRY_DEPTH_M, atol=1e-6)


def test_creeks_and_channels_are_deterministic() -> None:
    for width in (CREEK_WIDTH_M, 0.0):
        runs = []
        for _ in range(2):
            _, carve = scene(stream_raw(DIAGONAL, [8.0]), slope(), width_m=width)
            cover = cover_water(carve)
            runs.append((carve, cover))
        (c1, v1), (c2, v2) = runs
        assert np.array_equal(np.asarray(v1.grade.heights), np.asarray(v2.grade.heights))
        assert v1.rects == v2.rects
        assert v1.bed_cells is not None and v2.bed_cells is not None
        assert np.array_equal(v1.bed_cells, v2.bed_cells)
        assert c1.creek_regions == c2.creek_regions
        assert c1.channel_regions == c2.channel_regions


def test_banks_take_the_ground_beside_them_and_only_the_waterline_is_wet() -> None:
    _graded, carve = scene(stream_raw(DIAGONAL, [18.0]), slope(), width_m=0.0)
    cover = cover_water(carve)
    h = np.asarray(cover.grade.heights, dtype=np.float64)
    planes = tuple((q.x0, q.y0, q.x1, q.y1, q.level_m) for q in cover.rects)
    ground = channelbank.channel_ground(h, SPACING, ORIGIN, cover.channel_cut, 0.0, planes=planes)
    kinds = np.concatenate([t.kinds for t in ground.tiles.values()])
    pos = [t.positions[t.triangles] for t in ground.tiles.values()]
    tri = np.concatenate(pos)
    cells = np.concatenate([t.cells for t in ground.tiles.values()])
    finer = ground.changed.ravel()[cells]  # the cells beside them keep their plain ground
    cen = tri.mean(axis=1)
    cut = cover.channel_cut
    assert cut is not None
    _, lv, _, _ = cut.surface(cen[:, 0], cen[:, 1], cen[:, 2])
    # Away from the weirs, where a face's corners belong to reaches at two levels.
    keep = finer & np.isfinite(lv) & ~on_sill(carve, cen[:, 0], cen[:, 1], reach=8.0)
    # and away from a reach left out for the limits (a dry bed beside the water).
    keep &= cut.dry_owners(cen[:, 0], cen[:, 1]) < 0
    tri, kinds, lv = tri[keep], kinds[keep], lv[keep]
    top = tri[:, :, 2].max(axis=1)
    low = tri[:, :, 2].min(axis=1)
    # Faces well over the water (the bank and beyond) are the ground's own look.
    assert (kinds[low > lv + 2 * channelbank.WET_M] == channelbank.FACE_GROUND).all()
    assert (kinds == channelbank.FACE_BED).any() and (kinds == channelbank.FACE_WET).any()
    # Bed faces lie wholly under the water. The wet strip is cut along its own line:
    # its faces lie under ``WET_M`` over the water, the ground faces beside it over it
    # (no face of the finer squares' steps crosses it).
    bed = kinds == channelbank.FACE_BED
    assert (top[bed] < lv[bed] + 1e-6).all()
    wet = kinds == channelbank.FACE_WET
    assert (top[wet] <= lv[wet] + channelbank.WET_M + 1e-6).all()
    # No corner of a ground face lies under the wet line of its water (faces whose
    # corners all belong to one reach).
    gt = tri[kinds == channelbank.FACE_GROUND]
    flat = gt.reshape(-1, 3)
    _, own, sd, _ = cut.surface(flat[:, 0], flat[:, 1], flat[:, 2])
    own = own.reshape(-1, 3)
    sd = sd.reshape(-1, 3)
    one = np.isfinite(own).all(axis=1) & (np.ptp(own, axis=1) < 1e-9)
    assert one.sum() > 100
    # Low ground further than WET_REACH_M from the outline is ground, not shore (the
    # cut is straight across each finer square: allow one square's width).
    shore = sd[one] < channelbank.WET_REACH_M - 12.5 / channelbank.SUB
    low = gt[one, :, 2] < own[one] + channelbank.WET_M - 1e-6
    assert not (shore & low).any()


def test_the_far_picture_keeps_the_streams() -> None:
    _graded, carve = scene(stream_raw(DIAGONAL, [8.0]), slope())
    names = [f"{r.body_id}#{r.reach}" for r in carve.levels.regions]
    _lo, _m, cells = channelbank.far_cells(carve.levels, [], names)
    assert (cells == 2).any() and not (cells == 1).any()
    _lo, _m, cells = channelbank.far_cells(carve.levels, names[:1], names[1:])
    assert (cells == 1).any() and (cells == 2).any()


def test_low_ground_beside_a_channel_under_its_water_is_lifted_only_if_later_lowered() -> None:
    # Ground beside the outline under a channel's water is held at its lip only where a
    # stage after the cover lowered it; ground the cover already saw low stays as it
    # is, under the water the cover drew there (no dry flat at the lip).
    _graded, carve = scene(stream_raw(DIAGONAL, [18.0]), slope(), width_m=0.0)
    cover = cover_water(carve)
    cut = cover.channel_cut
    assert cut is not None
    h = np.asarray(cover.grade.heights, dtype=np.float64)
    # A spot 8 to 12 m outside the outline, in a reach's zone, away from the weirs.
    gx, gy = np.meshgrid(np.arange(-200.0, 200.0, 2.0), np.arange(-200.0, 200.0, 2.0))
    _, lv, sd, _, _ = surface_at(carve, gx.ravel(), gy.ravel())
    pick = np.isfinite(lv) & (sd > 8.0) & (sd < 12.0)
    pick &= ~on_sill(carve, gx.ravel(), gy.ravel(), reach=20.0)
    i = int(np.flatnonzero(pick)[0])
    px, py, level = float(gx.ravel()[i]), float(gy.ravel()[i]), float(lv[i])
    plane = (px - 15.0, py - 15.0, px + 15.0, py + 15.0, level)
    planes = (*((q.x0, q.y0, q.x1, q.y1, q.level_m) for q in cover.rects), plane)
    low = h.copy()
    gx2, gy2 = np.meshgrid(AXIS, AXIS)
    near = (np.abs(gx2 - px) < 20.0) & (np.abs(gy2 - py) < 20.0)
    low[near] = np.minimum(low[near], level - 3.0)

    def drawn(cover_heights: NDArray[np.float64]) -> F64:
        ground = channelbank.channel_ground(
            low, SPACING, ORIGIN, cut, 0.0, planes=planes, cover_heights=cover_heights
        )
        pts = np.concatenate([t.positions for t in ground.tiles.values()])
        inside = (np.abs(pts[:, 0] - px) < 6.0) & (np.abs(pts[:, 1] - py) < 6.0)
        assert inside.sum() > 10
        return pts[inside, 2]

    # Lowered after the cover: held over the water.
    assert (drawn(h) >= level + 0.1).all()
    # Low when the cover was planned: left low, under the water drawn there (but for
    # the odd vertex of a cell beside a raised one).
    assert (drawn(low) < level - 2.0).mean() > 0.8


def test_the_collision_is_the_finer_ground_on_coarser_squares() -> None:
    # The collision has a fraction of the drawn ground's triangles, its vertices are
    # vertices of the drawn ground, and it lies close to it everywhere.
    _graded, carve = scene(stream_raw(DIAGONAL, [18.0]), slope(), width_m=0.0)
    cover = cover_water(carve)
    h = np.asarray(cover.grade.heights, dtype=np.float64)
    planes = tuple((q.x0, q.y0, q.x1, q.y1, q.level_m) for q in cover.rects)
    assert cover.channel_cut is not None
    ground = channelbank.channel_ground(h, SPACING, ORIGIN, cover.channel_cut, 0.0, planes=planes)
    assert sorted(ground.col_tiles) == sorted(ground.tiles)
    assert 0 < ground.col_triangles * 3 < ground.triangles
    drawn = np.concatenate([t.positions for t in ground.tiles.values()])
    col = np.concatenate([t.positions for t in ground.col_tiles.values()])
    known = {tuple(np.round(p, 6)) for p in drawn}
    assert all(tuple(np.round(p, 6)) in known for p in col)
    # The drawn vertices lie close to the collision's surface over them: most on it,
    # a few on a weir's step (a reach's fall within one finer square) further off.
    tri = np.concatenate([t.positions[t.triangles] for t in ground.col_tiles.values()])
    dev = []
    for p in drawn[:: max(1, len(drawn) // 4000)]:
        a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
        d = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
        ok = np.abs(d) > 1e-12
        w1 = (b[:, 1] - c[:, 1]) * (p[0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (p[1] - c[:, 1])
        w2 = (c[:, 1] - a[:, 1]) * (p[0] - c[:, 0]) + (a[:, 0] - c[:, 0]) * (p[1] - c[:, 1])
        w1 = np.where(ok, w1 / np.where(ok, d, 1.0), -1.0)
        w2 = np.where(ok, w2 / np.where(ok, d, 1.0), -1.0)
        w3 = 1.0 - w1 - w2
        hit = (w1 >= -1e-9) & (w2 >= -1e-9) & (w3 >= -1e-9)
        assert hit.any()
        k = int(np.flatnonzero(hit)[0])
        z = w1[k] * a[k, 2] + w2[k] * b[k, 2] + w3[k] * c[k, 2]
        dev.append(abs(z - p[2]))
    assert np.median(dev) < 0.01
    assert np.percentile(dev, 90) < 0.15
    assert np.percentile(dev, 99) < 0.6


def test_the_grid_under_the_finer_ground_leaves_the_collision() -> None:
    # The grid faces under the finer ground (lowered under it) are no collision; the
    # faces after the grid's (roads, buildings) stay, in order.
    from types import SimpleNamespace

    from saearth.build import models as gmodels
    from saearth.build.glue import groundcover

    steps = 4
    n = 2 * steps * steps + 3
    col = gmodels.Collision(
        np.zeros((3, 3)), np.zeros((n, 3), dtype=np.int64), np.arange(n, dtype=np.int64)
    )
    covered = np.zeros((8, 8), dtype=bool)
    covered[5, 6] = True  # in the tile at row 4, col 4: its cell (1, 2)
    covered[0, 0] = True  # another tile
    out = groundcover.without_covered(col, SimpleNamespace(covered=covered), 4, 4, steps)
    gone = {(1 * steps + 2) * 2, (1 * steps + 2) * 2 + 1}
    assert out.materials.tolist() == [i for i in range(n) if i not in gone]


def test_the_finer_collision_grows_nothing_on_its_small_faces() -> None:
    # A finer face on its cell's grass is under the plant manager's useful size: it
    # takes the grass's no-scatter twin, as road slivers do; a large face keeps it.
    from types import SimpleNamespace

    from saearth.build.glue import groundcover
    from saearth.generate import plantbudget

    steps = 2
    grass = 10  # GRASS_MEDIUM_LUSH
    mats = [grass] * (2 * steps * steps)
    pos = np.array([[0, 0, 0], [2, 0, 0], [0, 2, 0], [10, 0, 0], [0, 10, 0]], dtype=np.float64)
    part = SimpleNamespace(
        kinds=np.zeros(2, dtype=np.int8),
        cells=np.zeros(2, dtype=np.int64),
        positions=pos,
        triangles=np.array([[0, 1, 2], [0, 3, 4]], dtype=np.int64),
    )
    channel = SimpleNamespace(covered=np.zeros((steps, steps), dtype=bool))
    out = groundcover.channel_materials(mats, channel, part, 0, 0, steps)
    assert out[-2:] == [plantbudget.MEADOW, grass]


def test_a_channels_cells_keep_their_ground_class() -> None:
    # A channel's bed nodes are no river bed for the ground classes (no river-bed or
    # bank class on whole cells beside its smooth shore).
    _graded, carve = scene(stream_raw(DIAGONAL, [18.0]), slope(), width_m=0.0)
    cover = cover_water(carve)
    assert cover.narrow_bed is not None and cover.narrow_bed.any()
    assert np.array_equal(cover.narrow_bed, cover.bed)
    assert not cover.class_bed.any()


def test_a_flat_changed_cell_collides_as_two_triangles() -> None:
    n = channelbank.SUB + 1
    t = np.arange(n) / channelbank.SUB
    w, u = np.meshgrid(t, t, indexing="ij")
    plane = 100.0 + 3.0 * u - 2.0 * w  # one plane: on both triangles
    assert channelbank._flat_cell(plane.ravel())
    groove = plane.copy()
    groove[2:5, 2:5] -= 0.5  # a groove across the middle
    assert not channelbank._flat_cell(groove.ravel())
