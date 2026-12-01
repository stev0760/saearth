"""The sea (docs/spikes/81): ocean rings from Overture rows, the sea as water at sea level
reaching the box's border, the datum, and the scenic ring under the sea. Synthetic and
offline."""

from __future__ import annotations

import base64
import struct

import numpy as np

from saearth.fetch import sea as fsea
from saearth.fetch.water import RawWater
from saearth.generate import sea as gsea
from saearth.generate.heightgrid import DATUM_MARGIN_M, datum_offset
from saearth.generate.roads import grade_terrain
from saearth.generate.water import (
    BORDER_M,
    SEA_LEVEL_M,
    WaterBuild,
    WaterCarve,
    WaterCover,
    WaterLevels,
    build_water_bodies,
    carve_water,
    check_cover,
    cover_water,
    estimate_levels,
)
from saearth.model.roadgraph import RoadGraph
from test_water_scene import EXTENT, FRAME, ORIGIN, SPACING

NO_WATER = RawWater({}, (), ())


def north_sea_ring(y0: float = 100.0) -> np.ndarray:
    """The sea north of y0, well past the box on three sides (as an ocean tile is)."""
    return np.array(
        [(-5000.0, y0), (5000.0, y0), (5000.0, 5000.0), (-5000.0, 5000.0), (-5000.0, y0)]
    )


def coast_terrain() -> np.ndarray:
    """Land rising south of y = 100 from 2 m; the sea reads 0 (as the elevation data
    reads the open sea)."""
    n = round((EXTENT[1] - EXTENT[0]) / SPACING) + 1
    ys = EXTENT[0] + np.arange(n) * SPACING
    rows = np.where(ys >= 100.0, 0.0, 2.0 + (100.0 - ys) * 0.02)
    return np.repeat(rows[:, None], n, axis=1).astype(np.float32)


def run_sea() -> tuple[WaterBuild, WaterLevels, WaterCarve, WaterCover]:
    g = RoadGraph((), ())
    h = coast_terrain()
    build = build_water_bodies(NO_WATER, FRAME, EXTENT, sea=[north_sea_ring()])
    levels = estimate_levels(build, h, SPACING, ORIGIN)
    graded = grade_terrain(h, SPACING, ORIGIN, g, road_clearance_m=0.05)
    carve = carve_water(graded, g, levels)
    return build, levels, carve, cover_water(carve)


def test_the_sea_is_one_body_at_sea_level() -> None:
    build, levels, _, _ = run_sea()
    assert [b.kind for b in build.bodies] == ["sea"]
    assert [(r.kind, r.level_m) for r in levels.regions] == [("sea", SEA_LEVEL_M)]


def test_the_sea_bed_is_carved_and_the_land_kept() -> None:
    _, _, carve, cover = run_sea()
    h = np.asarray(cover.grade.heights, dtype=np.float64)
    n = h.shape[0]
    ys = EXTENT[0] + np.arange(n) * SPACING
    deep = ys >= 300.0  # 200 m out: past the bank ramp
    assert float(h[deep].max()) <= SEA_LEVEL_M - 7.9
    land = ys <= 50.0
    assert float(h[land].min()) >= 2.0
    assert carve.bed.any()


def test_the_seas_rectangles_reach_the_border_and_flood_nothing() -> None:
    _, _, carve, cover = run_sea()
    assert cover.rects
    assert all(r.level_m == SEA_LEVEL_M for r in cover.rects)
    hi = EXTENT[1]
    assert max(r.y1 for r in cover.rects) == hi
    assert min(r.x0 for r in cover.rects) == -hi and max(r.x1 for r in cover.rects) == hi
    check = check_cover(carve, cover)
    assert check.flooded_dry_m2 == 0 and check.overlap_m2 == 0


def test_inland_water_still_keeps_off_the_border() -> None:
    # Only the sea reaches the border (the game forces border corners to Z 0).
    from test_water_cover import run

    _, cover = run()
    assert all(
        abs(v) <= EXTENT[1] - BORDER_M for r in cover.rects for v in (r.x0, r.y0, r.x1, r.y1)
    )


def test_the_datum_is_sea_level_only_with_the_sea_in_view() -> None:
    lowest = -3.6
    assert datum_offset([lowest], coast_in_view=True) == 0.0
    assert datum_offset([lowest], coast_in_view=False) == lowest - DATUM_MARGIN_M
    ring = [north_sea_ring(20000.0)]  # the sea 20 km north
    assert gsea.in_view(ring, (-25000.0, 25000.0), 250.0)
    assert not gsea.in_view(ring, EXTENT, SPACING)
    assert not gsea.in_view([], (-25000.0, 25000.0), 250.0)


def test_the_ring_under_the_sea_is_lowered_and_low_land_lifted() -> None:
    extent, s = (-1000.0, 1000.0), 250.0
    n = round((extent[1] - extent[0]) / s) + 1
    h = np.zeros((n, n), dtype=np.float32)
    h[:4] = -2.0  # low land in the south (a polder)
    h[4:] = 0.0  # the sea reads 0
    ring = gsea.ring_under_sea(h, [north_sea_ring(-1.0)], extent, s)
    sea_rows = ring.heights[5:]
    assert float(sea_rows.max()) == SEA_LEVEL_M - gsea.RING_SEA_DEPTH_M
    assert float(ring.heights[:4].min()) == SEA_LEVEL_M + gsea.RING_LAND_MIN_M
    assert ring.sea_nodes == (n - 5) * n + n  # row 4 is y = 0, north of -1
    assert ring.lifted == 4 * n


def _wkb_polygon(rings: list[list[tuple[float, float]]]) -> bytes:
    out = struct.pack("<BII", 1, 3, len(rings))
    for ring in rings:
        out += struct.pack("<I", len(ring))
        for x, y in ring:
            out += struct.pack("<dd", x, y)
    return out


def test_ocean_rows_become_local_rings() -> None:
    lat0, lon0 = FRAME.center_lat, FRAME.center_lon
    square = [
        (lon0 - 0.01, lat0),
        (lon0 + 0.01, lat0),
        (lon0 + 0.01, lat0 + 0.01),
        (lon0 - 0.01, lat0 + 0.01),
        (lon0 - 0.01, lat0),
    ]
    rows = [
        {"subtype": "ocean", "geometry": base64.b64encode(_wkb_polygon([square])).decode()},
        {"subtype": "ocean", "geometry": "not wkb"},
    ]
    found = fsea.sea_rings(rows[:1], FRAME)
    assert found.count == 1 and len(found.rings) == 1
    ring = found.rings[0]
    assert ring.shape == (5, 2)
    assert abs(ring[0][1]) < 1.0  # on the centre's latitude
    assert ring[2][1] > 1000.0  # 0.01 degree north is about 1.1 km


def test_the_sea_box_is_the_rings_when_there_is_one() -> None:
    core = fsea.sea_bbox(FRAME, (-3000.0, 3000.0), 0.0)
    ring = fsea.sea_bbox(FRAME, (-3000.0, 3000.0), 25.0)
    assert ring[0] < core[0] and ring[2] > core[2]
    assert ring[1] < core[1] and ring[3] > core[3]


def test_block_list_cost_counts_shared_blocks_with_their_end_marker() -> None:
    from saearth.generate.water import WaterRect, block_list_cost

    def rect(x0: float, y0: float, x1: float, y1: float) -> WaterRect:
        return WaterRect(x0, y0, x1, y1, 0.0, "water:x", 0)

    # One plane in each of two blocks: held in the blocks themselves.
    assert (
        block_list_cost([rect(-3000, -3000, -2500, -2500), rect(-2500, -3000, -2000, -2500)]) == 0
    )
    # Two planes in one block: two entries and an end marker.
    assert (
        block_list_cost([rect(-3000, -3000, -2800, -2500), rect(-2800, -3000, -2500, -2500)]) == 3
    )
    # A plane over two blocks shares both with a small one in the first.
    assert (
        block_list_cost([rect(-3000, -3000, -2000, -2500), rect(-2900, -2900, -2880, -2880)]) == 3
    )


def test_the_sea_is_covered_block_by_block() -> None:
    from saearth.generate.water import MAX_BLOCK_LIST, WATER_BLOCK_M, block_list_cost

    _, _, _, cover = run_sea()
    assert cover.block_list == block_list_cost(cover.rects) <= MAX_BLOCK_LIST
    # The test box straddles the block lines at x = 0 and y = 0 (blocks start at -3000):
    # open sea there is one plane per block, so no block holds more than two.
    per: dict[tuple[int, int], int] = {}
    for r in cover.rects:
        for bx in range(
            int((r.x0 + 3000) // WATER_BLOCK_M), int(-(-(r.x1 + 3000) // WATER_BLOCK_M))
        ):
            for by in range(
                int((r.y0 + 3000) // WATER_BLOCK_M), int(-(-(r.y1 + 3000) // WATER_BLOCK_M))
            ):
                per[(bx, by)] = per.get((bx, by), 0) + 1
    assert max(per.values()) <= 2
