"""Narrow streams (docs/spikes/110): creeks drawn as ground under ``CREEK_WIDTH_M``, a
flat-bottomed channel of whole terrain cells for the rest."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest
from numpy.typing import NDArray

from saearth.fetch.water import RawWater
from saearth.generate._roadgrade import GradeResult
from saearth.generate.roads import grade_terrain
from saearth.generate.water import (
    CHANNEL_DEPTH_M,
    CREEK_DEPTH_M,
    CREEK_MAX_DEPTH_M,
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


def test_a_creek_on_a_slope_is_ground_with_a_continuous_shallow_bed() -> None:
    h = slope()
    graded, carve = scene(stream_raw(DIAGONAL, [8.0]), h)
    assert carve.levels.regions
    assert carve.creek_regions == frozenset(range(len(carve.levels.regions)))
    assert not carve.channel_regions
    # Never water: no node is a water node, nothing is drawn.
    assert (carve.node_region == -1).all()
    assert not carve.bed.any()
    cover = cover_water(carve)
    assert not cover.rects
    assert not cover.dropped_regions
    assert len(cover.creeks) == len(carve.levels.regions)
    # The creek look runs along the whole line, cell by cell (no gaps, no notches).
    cells = cover.creek_cells
    assert cells is not None
    cols = cells.shape[1]
    for x, y in centreline(DIAGONAL)[2:-2]:
        assert cells.ravel()[cell_of(x, y, cols)], (x, y)
    # A shallow groove: lowered nodes are the corners of creek cells, each lowered by
    # CREEK_DEPTH_M to CREEK_MAX_DEPTH_M; nothing else moves.
    before = np.asarray(graded.heights, dtype=np.float64)
    after = np.asarray(carve.grade.heights, dtype=np.float64)
    drop = before - after
    corners = np.zeros(before.shape, dtype=bool)
    for dr in (0, 1):
        for dc in (0, 1):
            corners[dr : dr + cells.shape[0], dc : dc + cells.shape[1]] |= cells
    assert (drop[~corners] == 0).all()
    assert drop[corners].min() >= CREEK_DEPTH_M - 1e-4
    assert drop[corners].max() <= CREEK_MAX_DEPTH_M + 1e-4


def test_a_creek_bed_never_rises_downstream() -> None:
    # A bump across the creek (a culvert bank the elevation records): the bed through it
    # stays at the lowest ground upstream, as far as CREEK_MAX_DEPTH_M allows.
    h = slope()
    gx, gy = np.meshgrid(AXIS, AXIS)
    bump = (np.abs(gx - 50.0) < 20.0) & (np.abs(gy - 40.0) < 40.0)
    h = np.where(bump, h + 1.0, h).astype(np.float32)
    graded, carve = scene(stream_raw(DIAGONAL, [8.0]), h)
    after = np.asarray(carve.grade.heights, dtype=np.float64)
    before = np.asarray(graded.heights, dtype=np.float64)
    lowered = before - after > 1e-6
    rr, cc = np.nonzero(lowered & bump)
    assert rr.size
    # In the bump the bed is deeper than the plain groove.
    assert (before[rr, cc] - after[rr, cc]).max() > CREEK_DEPTH_M + 0.4


def test_a_creek_under_a_bridge_is_carved_but_not_under_a_culvert_road() -> None:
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
    r = int(np.argmin(np.abs(AXIS - 0.0)))
    under_bridge = int(np.argmin(np.abs(AXIS - 150.0)))
    under_road = int(np.argmin(np.abs(AXIS + 200.0)))
    assert after[r, under_bridge] < before[r, under_bridge] - CREEK_DEPTH_M + 1e-4
    assert after[r, under_road] == before[r, under_road]
    # A road over a creek is not a road in water; over a channel it is.
    assert carve.roads_in_water == ()
    _, channel = scene(raw, h, graph, width_m=0.0)
    assert channel.roads_in_water == ("culvert",)


# --- A: channels -------------------------------------------------------------------


def test_a_channel_is_a_flat_band_of_whole_cells_drawn_as_one_continuous_water() -> None:
    h = slope()
    graded, carve = scene(stream_raw(DIAGONAL, [8.0]), h, width_m=0.0)
    assert carve.channel_regions == frozenset(range(len(carve.levels.regions)))
    assert not carve.creek_regions
    before = np.asarray(graded.heights, dtype=np.float64)
    after = np.asarray(carve.grade.heights, dtype=np.float64)
    cut = after < before - 1e-6
    lvl = np.array([r.level_m for r in carve.levels.regions])
    rr, cc = np.nonzero(cut)
    assert rr.size
    # Flat bottom: every cut node at a reach's level less CHANNEL_DEPTH_M (a node two
    # reaches share takes the lower), and it is water.
    assert (carve.node_region[rr, cc] >= 0).all()
    off = np.abs(after[rr, cc][:, None] + CHANNEL_DEPTH_M - lvl[None, :]).min(axis=1)
    assert off.max() < 1e-4
    assert (after[rr, cc] <= lvl[carve.node_region[rr, cc]] - CHANNEL_DEPTH_M + 1e-4).all()
    # No single-node notch: every cut node is a corner of a cell whose four corners are
    # all cut.
    whole = cut[:-1, :-1] & cut[1:, :-1] & cut[:-1, 1:] & cut[1:, 1:]
    corner_of_whole = np.zeros(cut.shape, dtype=bool)
    for dr in (0, 1):
        for dc in (0, 1):
            corner_of_whole[dr : dr + whole.shape[0], dc : dc + whole.shape[1]] |= whole
    assert (cut <= corner_of_whole).all()
    # The cover draws the band continuously along the stream, and only the band.
    cover = cover_water(carve)
    assert cover.rects and not cover.dropped_regions
    assert cover.uncovered_area_m2 == 0.0 and cover.flooded_dry_m2 == 0.0
    water = BuiltWater(cover.rects, cover.grade.heights, SPACING, ORIGIN)
    band = np.zeros(whole.shape, dtype=bool)
    for cells in carve.channel_cells.values():
        band.ravel()[cells] = True
    br, bc = np.nonzero(band)
    cx = (ORIGIN[0] + (bc + 0.5) * SPACING).astype(np.float64)
    cy = (ORIGIN[1] + (br + 0.5) * SPACING).astype(np.float64)
    assert np.isfinite(water.level(cx, cy)).all()
    for q in cover.rects:
        mx, my = (q.x0 + q.x1) / 2, (q.y0 + q.y1) / 2
        assert band.ravel()[cell_of(mx, my, band.shape[1])]


def road_beside(y_road: float) -> RoadGraph:
    n = {"w": (-390.0, y_road), "e": (390.0, y_road)}
    return RoadGraph(
        tuple(RoadNode(k, x, y) for k, (x, y) in n.items()),
        (edge("lane", "w", "e", [n["w"], n["e"]]),),
    )


@pytest.mark.parametrize("road_z", [100.0, 98.7])
def test_a_road_beside_a_channel_yields_beyond_its_surface_only_when_it_stands_high(
    road_z: float,
) -> None:
    # A channel along y = 5 at level 99 (it lies 1 m under flat ground at 100), and a
    # road 15 m from it, inside the road's carving protection (half width + shoulder +
    # one cell diagonal).
    h = np.full((AXIS.size, AXIS.size), 100.0, dtype=np.float32)
    road_row = np.abs(AXIS - 20.0) <= 6.25
    h[road_row, :] = road_z
    raw = stream_raw([(-390.0, 5.0), (390.0, 5.0)], [14.0])
    dem = h.copy()
    dem[np.abs(AXIS - 5.0) < 8.0, :] = 99.0
    graph = road_beside(20.0)
    graded, carve = scene(raw, h, graph, width_m=0.0, dem=dem)
    level = carve.levels.regions[0].level_m
    assert level == pytest.approx(99.0, abs=0.01)
    before = np.asarray(graded.heights, dtype=np.float64)
    after = np.asarray(carve.grade.heights, dtype=np.float64)
    cut = after < before - 1e-6
    ys = AXIS[np.nonzero(cut.any(axis=1))[0]]
    half = 3.0 + 1.0  # the lane's half width + shoulder (``SHOULDER_M``)
    # The road's own ground is never cut.
    assert not (np.abs(ys - 20.0) <= half).any()
    if road_z >= level + ROAD_DRY_M:
        # The node row at y = 12.5, inside the protection, is cut: the band is whole.
        assert 12.5 in ys and 0.0 in ys
    else:
        # A road that stands low keeps all of its protection.
        assert not (np.abs(ys - 20.0) <= half + SPACING * math.sqrt(2)).any()
    # The road is never under water.
    cover = cover_water(carve)
    water = BuiltWater(cover.rects, cover.grade.heights, SPACING, ORIGIN)
    xs = np.arange(-380.0, 380.0, 5.0)
    lv = water.level(xs, np.full(xs.size, 20.0))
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


def test_a_channel_left_out_for_the_budget_becomes_a_creek_bed() -> None:
    graded, carve = scene(stream_raw(DIAGONAL, [8.0]), slope(), width_m=0.0)
    cover = cover_water(carve, max_quads=0)
    assert not cover.rects
    assert sorted(cover.channels_as_creeks) == sorted(cover.channels)
    assert cover.creek_cells is not None and cover.creek_cells.any()
    before = np.asarray(graded.heights, dtype=np.float64)
    after = np.asarray(cover.grade.heights, dtype=np.float64)
    drop = before - after
    assert drop.max() <= CREEK_MAX_DEPTH_M + 1e-4  # no channel trench is left
    assert drop.max() >= CREEK_DEPTH_M - 1e-4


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
        assert v1.creek_cells is not None and v2.creek_cells is not None
        assert np.array_equal(v1.creek_cells, v2.creek_cells)
        assert c1.creek_regions == c2.creek_regions
        assert c1.channel_regions == c2.channel_regions
