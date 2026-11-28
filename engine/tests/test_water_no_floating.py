"""Water never stands above the ground beside it (docs/spikes/54, fault 2): the running
minimum level profile, the edge cap, and an untagged river's width from its valley."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.generate.water import (
    DEFAULT_LINE_WIDTH_M,
    LIP_RANGE_M,
    MIN_LINE_WIDTH_M,
    build_water_bodies,
    estimate_levels,
    valley_width,
)
from test_water_scene import (
    EXTENT,
    FRAME,
    LEVEL,
    ORIGIN,
    SPACING,
    RawBuilder,
    box,
    river_raw,
    terrain,
)


def _grid() -> tuple[np.ndarray, np.ndarray]:
    axis = np.arange(EXTENT[0], EXTENT[1] + SPACING / 2, SPACING)
    return np.meshgrid(axis, axis)


def test_a_dip_then_a_bump_does_not_lift_the_reach_over_the_dip() -> None:
    # Down the valley (west to east) the data reads 104, a dip to 101, a 10 m bump
    # (canopy over a wooded stretch), then 100.5. An isotonic fit averaged the dip and
    # the bump into one level metres above the dip; the running minimum keeps the dip.
    gx, _ = _grid()
    offset = np.select(
        [gx < -250, gx < -100, gx < 50],
        [4.0, 1.0, 10.0],
        0.5,
    )
    h = (terrain() + offset).astype(np.float32)
    build = build_water_bodies(river_raw(pond=False), FRAME, EXTENT)
    levels = estimate_levels(build, h, SPACING, ORIGIN)
    river = [r for r in levels.regions if r.kind == "river"]
    assert river
    for r in river:
        assert r.chainage is not None
        _lo, hi = r.chainage
        # Any reach that reaches past the dip (chainage from x = -420) is at or below it.
        if hi > 420.0 - 250.0 + 1.0:
            assert r.level_m <= LEVEL + 1.0 + 0.01
    body = next(b for b in build.bodies if b.kind == "river")
    bc, bl, prof = levels.profiles[body.id]
    order = np.argsort(bc)
    assert np.all(np.diff(prof[order]) <= 1e-9)  # never rises downstream
    assert np.all(prof <= bl + 1e-9)  # never above the data in any bin


def test_a_pond_over_lower_ground_is_lowered_to_its_edge() -> None:
    # The data reads 103 inside the mapped pond (a flattened plateau), but the ground
    # all round it is at 101: the sheet would hang 2 m over its banks.
    b = RawBuilder()
    b.way(1, b.ring(box(-60.0, -60.0, 60.0, 60.0)), natural="water", water="pond")
    build = build_water_bodies(b.build(), FRAME, EXTENT)
    gx, gy = _grid()
    inside = (np.abs(gx) <= 60) & (np.abs(gy) <= 60)
    h = np.where(inside, 103.0, 101.0).astype(np.float32)
    (region,) = estimate_levels(build, h, SPACING, ORIGIN).regions
    assert region.level_m <= 101.0 + LIP_RANGE_M + 0.01
    # Ground well above the water keeps the data's level.
    h2 = np.where(inside, 103.0, 106.0).astype(np.float32)
    (region2,) = estimate_levels(build, h2, SPACING, ORIGIN).regions
    assert region2.level_m == pytest.approx(103.0)


def test_low_banks_on_one_stretch_lower_the_river_from_there_down() -> None:
    # The banks fall away to 98 for 150 m in the middle (a field behind no levee): the
    # river from there on is lowered towards them (the ground just outside the edge is
    # read on the 12.5 m grid, so it mixes bank and field); upstream is untouched.
    gx, gy = _grid()
    h = terrain()
    low = (gx > -50) & (gx < 100) & (np.abs(gy) > 31)
    h = np.where(low, 98.0, h).astype(np.float32)
    build = build_water_bodies(river_raw(pond=False), FRAME, EXTENT)
    levels = estimate_levels(build, h, SPACING, ORIGIN)
    river = sorted((r for r in levels.regions if r.kind == "river"), key=lambda r: r.reach)
    assert river[0].level_m == pytest.approx(LEVEL, abs=0.01)
    assert len(river) >= 2
    assert river[-1].level_m < LEVEL - 1.0


def _valley(floor_half: float, side_grade: float) -> np.ndarray:
    gx, gy = _grid()
    z = 100.0 - gx * 0.001 + side_grade * np.maximum(np.abs(gy) - floor_half, 0.0)
    return z.astype(np.float32)


def test_valley_width_follows_the_floor_and_is_bounded() -> None:
    line = np.array([[-300.0, 0.0], [300.0, 0.0]])
    wide = valley_width(line, (_valley(40.0, 0.2), SPACING, ORIGIN))
    assert wide == pytest.approx(DEFAULT_LINE_WIDTH_M["river"])
    gorge = valley_width(line, (_valley(0.0, 1.0), SPACING, ORIGIN))
    assert gorge == pytest.approx(MIN_LINE_WIDTH_M)
    mid = valley_width(line, (_valley(0.0, 0.15), SPACING, ORIGIN))
    assert mid is not None and MIN_LINE_WIDTH_M < mid < DEFAULT_LINE_WIDTH_M["river"]
    # Same inputs, same width (determinism).
    assert mid == valley_width(line, (_valley(0.0, 0.15), SPACING, ORIGIN))


def test_an_untagged_river_is_buffered_to_its_valley_floor() -> None:
    b = RawBuilder()
    b.way(1, b.line([(-380.0, 0.0), (380.0, 0.0)]), waterway="river")
    raw = b.build()
    plain = build_water_bodies(raw, FRAME, EXTENT)
    fitted = build_water_bodies(raw, FRAME, EXTENT, terrain=(_valley(0.0, 0.15), SPACING, ORIGIN))
    (a,), (c,) = plain.bodies, fitted.bodies
    assert c.area_m2 < a.area_m2
    # A width tag still wins.
    b2 = RawBuilder()
    b2.way(1, b2.line([(-380.0, 0.0), (380.0, 0.0)]), waterway="river", width="20")
    tagged = build_water_bodies(
        b2.build(), FRAME, EXTENT, terrain=(_valley(0.0, 0.15), SPACING, ORIGIN)
    )
    assert tagged.bodies[0].area_m2 == pytest.approx(a.area_m2)
