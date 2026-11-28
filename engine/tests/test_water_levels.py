"""Water levels from a synthetic height grid."""

from __future__ import annotations

import pytest

from saearth.generate.water import build_water_bodies, estimate_levels
from test_water_scene import EXTENT, FRAME, LEVEL, ORIGIN, SPACING, river_raw, terrain


def test_flat_river_and_pond_levels() -> None:
    build = build_water_bodies(river_raw(), FRAME, EXTENT)
    levels = estimate_levels(build, terrain(), SPACING, ORIGIN)
    river = [r for r in levels.regions if r.kind == "river"]
    assert len(river) == 1
    assert river[0].level_m == pytest.approx(LEVEL, abs=0.01)
    pond = next(r for r in levels.regions if r.kind == "pond")
    assert pond.level_m == pytest.approx(103.0, abs=0.01)


def test_river_steps_down_in_reaches() -> None:
    build = build_water_bodies(river_raw(), FRAME, EXTENT)
    levels = estimate_levels(build, terrain(step=True), SPACING, ORIGIN)
    river = sorted((r for r in levels.regions if r.kind == "river"), key=lambda r: r.reach)
    assert [round(r.level_m, 2) for r in river] == [LEVEL, LEVEL - 1.5]
    # Upstream reach is the west half (higher), its chainage ends near x = 0.
    assert river[0].chainage is not None and river[1].chainage is not None
    assert river[0].chainage[1] == pytest.approx(river[1].chainage[0])
    assert 380.0 < river[0].chainage[1] < 470.0  # the stem starts at x = -420
    total = sum(r.patch.area_m2 for r in river)
    whole = next(b for b in build.bodies if b.kind == "river").area_m2
    assert total == pytest.approx(whole)


def test_small_step_stays_one_reach() -> None:
    import numpy as np

    h = terrain()
    axis = np.arange(EXTENT[0], EXTENT[1] + SPACING / 2, SPACING)
    gx, gy = np.meshgrid(axis, axis)
    inside = np.abs(gy) <= 30
    h = np.where(inside, h - 0.0008 * (gx + 400), h).astype(np.float32)  # 0.64 m fall
    build = build_water_bodies(river_raw(), FRAME, EXTENT)
    levels = estimate_levels(build, h, SPACING, ORIGIN)
    river = [r for r in levels.regions if r.kind == "river"]
    assert len(river) == 1
    assert river[0].level_m < LEVEL - 0.4  # flat at the lowest point of the reach


def test_stepped_lake_takes_its_dominant_plateau() -> None:
    """A hydro-flattened pool reads as plateaus stepping down to a dam: the level is the
    plateau most of the lake sits on, not a low percentile."""
    import numpy as np

    from test_water_scene import RawBuilder, box

    b = RawBuilder()
    b.way(1, b.ring(box(-200.0, 100.0, 200.0, 300.0)), natural="water", water="reservoir")
    build = build_water_bodies(b.build(), FRAME, EXTENT)
    axis = np.arange(EXTENT[0], EXTENT[1] + SPACING / 2, SPACING)
    gx, gy = np.meshgrid(axis, axis)
    h = np.full(gx.shape, 120.0)
    lake = (np.abs(gx) <= 200) & (gy >= 100) & (gy <= 300)
    h = np.where(lake, np.where(gx < 100, 105.0, 104.0), h).astype(np.float32)
    (region,) = estimate_levels(build, h, SPACING, ORIGIN).regions
    assert region.level_m == pytest.approx(105.0)


def test_a_narrow_buffered_river_steps_down_its_valley() -> None:
    # A river 20 m wide with one 40 m wide pool at its head, falling 1 m per 50 m: the
    # few interior grid nodes all sit in the pool, so it is levelled from every node
    # inside it, not from those few (which gave one flat level for the whole fall).
    import numpy as np

    from test_water_scene import RawBuilder

    b = RawBuilder()
    outline = [
        (-390.0, -20.0),
        (-320.0, -20.0),
        (-320.0, -10.0),
        (390.0, -10.0),
        (390.0, 10.0),
        (-320.0, 10.0),
        (-320.0, 20.0),
        (-390.0, 20.0),
    ]
    b.way(1, b.ring(outline), natural="water", water="river", name="Narrow Run")
    build = build_water_bodies(b.build(), FRAME, EXTENT)
    axis = np.arange(EXTENT[0], EXTENT[1] + SPACING / 2, SPACING)
    gx, _ = np.meshgrid(axis, axis)
    h = (120.0 - (gx + 400.0) / 50.0).astype(np.float32)
    levels = estimate_levels(build, h, SPACING, ORIGIN)
    assert len(levels.regions) > 3
    lv = [r.level_m for r in sorted(levels.regions, key=lambda r: r.reach)]
    assert max(lv) - min(lv) > 8.0
