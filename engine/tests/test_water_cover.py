"""Water rectangles: coverage, no flooding, count, determinism."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from saearth.generate.roads import grade_terrain
from saearth.generate.water import (
    BORDER_M,
    WaterCover,
    build_water_bodies,
    carve_water,
    check_cover,
    cover_water,
    estimate_levels,
)
from saearth.model.roadgraph import RoadGraph
from test_water_scene import EXTENT, FRAME, LEVEL, ORIGIN, SPACING, river_raw, roads, terrain


def run(graph: RoadGraph | None = None, *, step: bool = False, max_quads: int = 255):  # type: ignore[no-untyped-def]
    g = graph if graph is not None else RoadGraph((), ())
    h = terrain(step=step)
    build = build_water_bodies(river_raw(), FRAME, EXTENT)
    levels = estimate_levels(build, h, SPACING, ORIGIN)
    graded = grade_terrain(h, SPACING, ORIGIN, g, road_clearance_m=0.05)
    carve = carve_water(graded, g, levels)
    return carve, cover_water(carve, max_quads=max_quads)


def test_cover_is_complete_and_floods_nothing() -> None:
    carve, cover = run()
    check = check_cover(carve, cover)
    assert check.missed_water_m2 == 0
    assert check.flooded_dry_m2 == 0 and check.flooded_lod_m2 == 0
    assert check.overlap_m2 == 0
    assert cover.flooded_dry_m2 == 0 and cover.uncovered_area_m2 == 0


def test_low_field_behind_the_levee_stays_dry() -> None:
    _, cover = run()
    for r in cover.rects:
        overlap_x = min(r.x1, 300.0) - max(r.x0, 100.0)
        overlap_y = min(r.y1, 150.0) - max(r.y0, 70.0)
        assert overlap_x <= 0 or overlap_y <= 0, r


def test_count_is_small_and_quads_are_valid() -> None:
    _, cover = run()
    assert 2 <= len(cover.rects) <= 30
    assert cover.unique_corners <= 4 * len(cover.rects)
    limit = EXTENT[1] - BORDER_M
    for r in cover.rects:
        for v in (r.x0, r.y0, r.x1, r.y1):
            assert v % 2 == 0 and abs(v) <= limit
        assert r.x1 > r.x0 and r.y1 > r.y0
        corners = r.corners(datum=50.0)
        assert corners[0][:2] == (r.x0, r.y0) and corners[3][:2] == (r.x1, r.y1)
        assert {c[2] for c in corners} == {r.level_m - 50.0}
    assert {round(r.level_m, 3) for r in cover.rects} == {LEVEL, 103.0}


def test_causeway_below_the_level_is_never_covered() -> None:
    _, cover = run(roads())
    for r in cover.rects:
        if r.level_m != LEVEL:
            continue
        crosses = r.x0 < -197.0 and r.x1 > -203.0 and r.y0 < 25.0 and r.y1 > -25.0
        assert not crosses, r
    # Under the bridge there is water.
    assert any(r.x0 <= 150.0 <= r.x1 and r.y0 <= 0.0 <= r.y1 for r in cover.rects)


def test_steps_give_two_levels_that_never_overlap() -> None:
    carve, cover = run(step=True)
    river = [r for r in cover.rects if r.level_m < 102.0]
    assert {r.level_m for r in river} == {LEVEL, LEVEL - 1.5}
    for a in river:
        for b in river:
            if a.level_m > b.level_m:
                assert min(a.x1, b.x1) <= max(a.x0, b.x0) or min(a.y1, b.y1) <= max(a.y0, b.y0)
    check = check_cover(carve, cover)
    assert check.flooded_dry_m2 == 0 and check.missed_water_m2 == 0


def test_budget_drops_smallest_and_restores_ground() -> None:
    carve, full = run()
    river_quads = sum(1 for r in full.rects if r.level_m == LEVEL)
    carve, cover = run(max_quads=river_quads)
    assert all(r.level_m == LEVEL for r in cover.rects)
    assert any("quad budget" in why for _, why in cover.dropped_regions)
    # The pond's ground went back to the graded heights: no dry hole.
    pond = np.isin(
        carve.node_region, [k for k, g in enumerate(carve.levels.regions) if g.kind == "pond"]
    )
    assert np.allclose(np.asarray(cover.grade.heights)[pond], np.asarray(carve.before)[pond])


def test_cover_is_deterministic() -> None:
    _, a = run(roads())
    _, b = run(roads())
    assert a.rects == b.rects
    assert np.array_equal(np.asarray(a.grade.heights), np.asarray(b.grade.heights))


def test_block_and_corner_counts() -> None:
    _, cover = run()
    assert isinstance(cover, WaterCover)
    blocks = 0
    for r in cover.rects:
        bx = math.ceil((r.x1 + 3000) / 500) - int((r.x0 + 3000) // 500)
        by = math.ceil((r.y1 + 3000) / 500) - int((r.y0 + 3000) // 500)
        blocks += bx * by
    assert blocks == cover.block_entries


def _falling_river() -> tuple[Any, Any, Any, Any]:
    """A river 60 m wide falling about 5 m along x, banks rising 1:20."""
    from test_water_scene import RawBuilder, box

    b = RawBuilder()
    b.way(1, b.ring(box(-390.0, -30.0, 390.0, 30.0)), natural="water", water="river", name="Falls")
    build = build_water_bodies(b.build(), FRAME, EXTENT)
    axis = np.arange(EXTENT[0], EXTENT[1] + SPACING / 2, SPACING)
    gx, gy = np.meshgrid(axis, axis)
    h = (120.0 - (gx + 400.0) / 150.0 + 0.05 * np.maximum(np.abs(gy) - 30.0, 0.0)).astype(
        np.float32
    )
    g = RoadGraph((), ())
    return build, h, g, grade_terrain(h, SPACING, ORIGIN, g, road_clearance_m=0.05)


def test_fit_water_is_the_plain_three_steps_when_every_river_fits() -> None:
    from saearth.generate.water import fit_water

    build, h, g, graded = _falling_river()
    fit = fit_water(build, h, SPACING, ORIGIN, graded, g)
    plain = cover_water(carve_water(graded, g, estimate_levels(build, h, SPACING, ORIGIN)))
    assert fit.steps == {} and fit.gaps == ()
    assert len(fit.levels.regions) == 3
    assert fit.cover.rects == plain.rects
    assert np.array_equal(fit.cover.grade.heights, plain.grade.heights)


def test_a_river_the_limits_cannot_draw_whole_gets_longer_reaches(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    # With room for only 20 distinct corners the plain cover leaves two of the three
    # reaches out (dry gaps in the river); the fit grows the river's step until it is
    # drawn whole in fewer reaches.
    from saearth.generate import water as gwater

    build, h, g, graded = _falling_river()
    monkeypatch.setattr(gwater, "MAX_CORNERS", 20)
    plain = cover_water(carve_water(graded, g, estimate_levels(build, h, SPACING, ORIGIN)))
    assert len(plain.dropped_regions) == 2
    fit = gwater.fit_water(build, h, SPACING, ORIGIN, graded, g)
    assert fit.cover.dropped_regions == ()
    assert fit.gaps == ()
    (body,) = fit.steps
    assert fit.steps[body] > gwater.REACH_STEP_M
    assert len(fit.levels.regions) < 3
    assert "reach steps grown" in fit.note()
