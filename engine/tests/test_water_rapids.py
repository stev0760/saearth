"""Rivers down a slope: rapids where reaches meet, banks graded back (docs/spikes/116)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from saearth.generate import water as gwater
from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.generate.roads import grade_terrain
from saearth.generate.surfaces import (
    BED_BANK_RISE_M,
    GroundLayers,
    Surface,
    classify_surfaces,
)
from saearth.model.roadgraph import RoadGraph
from saearth.writers.water import WaterPlane, WaterVertex, format_water, parse_water
from test_water_scene import EXTENT, FRAME, ORIGIN, SPACING, RawBuilder

AXIS = np.arange(EXTENT[0], EXTENT[1] + SPACING / 2, SPACING)
HALF = 30.0
TOP = 108.0
FALL = 0.01
"""The water surface falls 1 m per 100 m along the river."""
BANK = 1.0
"""Banks rise 1 in 1 from the water's edge (a cut the carve must grade back)."""
BANK_HEIGHT = 15.0


def _surface(s: np.ndarray) -> np.ndarray:
    return TOP - FALL * (s + 400.0)


def _scene(*, diagonal: bool = False, dry_rings: tuple[np.ndarray, ...] = ()):  # type: ignore[no-untyped-def]
    """A 60 m wide river falling 1 in 100 through the box, along x or along the
    diagonal y = x; the elevation data reads its surface inside and banks rising 1 in 1
    to 15 m outside."""
    b = RawBuilder()
    if diagonal:
        u = np.array([1.0, 1.0]) / math.sqrt(2.0)
        v = np.array([-1.0, 1.0]) / math.sqrt(2.0)
        ends = (-560.0, 560.0)
        ring = [
            tuple(ends[0] * u - HALF * v),
            tuple(ends[1] * u - HALF * v),
            tuple(ends[1] * u + HALF * v),
            tuple(ends[0] * u + HALF * v),
        ]
        line = [tuple(ends[0] * u), tuple(ends[1] * u)]
    else:
        ring = [(-420.0, -HALF), (420.0, -HALF), (420.0, HALF), (-420.0, HALF)]
        line = [(-420.0, 0.0), (420.0, 0.0)]
    b.way(
        1,
        b.ring([(float(x), float(y)) for x, y in ring]),
        natural="water",
        water="river",
        name="Slope",
    )
    b.way(2, b.line([(float(x), float(y)) for x, y in line]), waterway="river", name="Slope")
    build = gwater.build_water_bodies(b.build(), FRAME, EXTENT, dry_rings=dry_rings)
    gx, gy = np.meshgrid(AXIS, AXIS)
    if diagonal:
        along = (gx + gy) / math.sqrt(2.0)
        across = np.abs(gy - gx) / math.sqrt(2.0)
    else:
        along, across = gx, np.abs(gy)
    water = _surface(along)
    h = water + np.minimum(BANK * np.maximum(across - HALF, 0.0), BANK_HEIGHT)
    h = np.where(across > HALF, h + 0.4, h).astype(np.float32)
    g = RoadGraph((), ())
    graded = grade_terrain(h, SPACING, ORIGIN, g, road_clearance_m=0.05)
    levels = gwater.estimate_levels(build, h, SPACING, ORIGIN)
    carve = gwater.carve_water(graded, g, levels)
    cover = gwater.cover_water(carve)
    return levels, carve, cover, graded


def _visible(cover: gwater.WaterCover, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Water is drawn over each point: a quad covers it and stands above the ground."""
    h = np.asarray(cover.grade.heights, dtype=np.float64)
    spec = GridSpec(cover.grade.spacing, *cover.grade.origin, *h.shape)
    ground = sample_triangles(h, spec, x, y)
    out = np.zeros(x.shape, dtype=bool)
    for q in cover.rects:
        hit = (x >= q.x0) & (x < q.x1) & (y >= q.y0) & (y < q.y1)
        if hit.any():
            out[hit] |= q.z_at(x[hit], y[hit]) > ground[hit]
    return out


def test_reaches_meet_on_rapids() -> None:
    levels, _carve, cover, _ = _scene()
    river = [r for r in levels.regions if r.kind == "river"]
    assert len(river) >= 3
    assert len(levels.ramps) == len(river) - 1
    assert levels.ramp_notes == ()
    assert len(cover.ramps) == len(levels.ramps) and cover.ramps_left_out == ()
    by_reach = {r.reach: r.level_m for r in river}
    for m in levels.ramps:
        assert m.axis == 0  # the river runs along x
        assert {m.z_lo_m, m.z_hi_m} == {by_reach[m.upper], by_reach[m.lower]}
        assert m.z_lo_m > m.z_hi_m  # the river flows east, downhill
        assert m.hi_m - m.lo_m >= gwater.RAMP_MIN_M
        assert m.hi_m - m.lo_m <= gwater.RAMP_MAX_M
        assert m.lo_m % 2 == 0 and m.hi_m % 2 == 0  # corners on even metres
    sloped = [q for q in cover.rects if q.sloped]
    assert sloped
    for q in sloped:
        zs = sorted({round(z, 6) for _, _, z in q.corners()})
        assert len(zs) == 2  # two corners at each reach's level
        assert q.level_m == pytest.approx(max(q.edge_levels))


@pytest.mark.parametrize("diagonal", [False, True])
def test_no_dry_ground_across_the_channel_at_a_joint(diagonal: bool) -> None:
    levels, _carve, cover, _ = _scene(diagonal=diagonal)
    assert levels.ramps and cover.ramps_left_out == ()
    for m in levels.ramps:
        mid = (m.lo_m + m.hi_m) / 2
        # Cross-sections through the rapid and 6 m on either side of it.
        for c in (m.lo_m - 6.0, m.lo_m + 1.0, mid, m.hi_m - 1.0, m.hi_m + 6.0):
            if diagonal:
                # A line across the flow (perpendicular to y = x) through the stem's
                # point at this coordinate, (c, c) on either axis.
                t = np.linspace(-(HALF - 8.0), HALF - 8.0, 25) / math.sqrt(2.0)
                x, y = c - t, c + t
            else:
                y = np.linspace(-(HALF - 6.0), HALF - 6.0, 25)
                x = np.full(y.shape, c)
            assert _visible(cover, x, y).all(), (m.name, c)
    # Along the stem from end to end, away from the box edge.
    s = np.arange(-330.0, 330.0, 1.0)
    x, y = (s / math.sqrt(2.0), s / math.sqrt(2.0)) if diagonal else (s, np.zeros_like(s))
    assert _visible(cover, x, y).all()


def test_the_fill_raises_no_ground_at_a_rapid() -> None:
    _levels, carve, cover, _ = _scene()
    lat = carve.levels.build.lattice
    band = gwater._ramp_lookup(carve.levels) >= 0
    xs = cover.grade.origin[0] + np.arange(carve.node_region.shape[1]) * cover.grade.spacing
    ys = cover.grade.origin[1] + np.arange(carve.node_region.shape[0]) * cover.grade.spacing
    gx, gy = np.meshgrid(xs, ys)
    cc = np.clip(((gx - lat.lo) // lat.m).astype(int), 0, lat.n - 1)
    rr = np.clip(((gy - lat.lo) // lat.m).astype(int), 0, lat.n - 1)
    near = gwater.dilate(band, 8)[rr, cc] & (carve.node_region >= 0)
    assert near.any()
    raised = np.asarray(cover.grade.heights) > np.asarray(carve.grade.heights) + 1e-6
    assert not (raised & near).any()


def test_the_bank_is_graded_back_within_its_width() -> None:
    _levels, carve, _cover, graded = _scene()
    h = np.asarray(carve.grade.heights, dtype=np.float64)
    before = np.asarray(graded.heights, dtype=np.float64)
    gx, gy = np.meshgrid(AXIS, AXIS)
    bed = carve.node_region >= 0
    land = ~bed & (np.abs(gx) < 330.0)
    # Every land node within the width of a bed node stands no higher than that node's
    # water plus the lip plus 1 in 2 of the distance between them.
    bx, by = gx[bed], gy[bed]
    bz = np.asarray(carve.levels_at_nodes)[bed]
    graded_some = False
    for r, c in zip(*np.nonzero(land), strict=True):
        d = np.hypot(bx - gx[r, c], by - gy[r, c])
        close = d <= gwater.BANK_WIDTH_M + 1e-6
        if not close.any():
            # Beyond the width the ground is as it was.
            assert h[r, c] == before[r, c]
            continue
        cap = (bz[close] + gwater.LIP_M + gwater.BANK_GRADE * d[close]).min()
        assert h[r, c] <= cap + 1e-4  # heights are float32
        assert h[r, c] <= before[r, c] + gwater.LIP_M + 1e-4  # never raised (bar the lip)
        graded_some |= bool(h[r, c] < before[r, c] - 1.0)
    assert graded_some  # it was a 1 in 1 cut
    assert carve.bank_nodes > 0


def test_ground_under_a_building_on_the_bank_stays() -> None:
    ring = np.array([(90.0, 40.0), (130.0, 40.0), (130.0, 60.0), (90.0, 60.0)])
    _levels, carve, _cover, graded = _scene(dry_rings=(ring,))
    h = np.asarray(carve.grade.heights)
    before = np.asarray(graded.heights)
    gx, gy = np.meshgrid(AXIS, AXIS)
    under = (gx >= 90.0) & (gx <= 130.0) & (gy >= 40.0) & (gy <= 60.0)
    assert under.any()
    assert np.array_equal(h[under], before[under])
    other_side = (gx >= 90.0) & (gx <= 130.0) & (gy <= -40.0) & (gy >= -50.0)
    assert (h[other_side] < before[other_side]).any()


def test_nothing_floats_on_a_rapid() -> None:
    levels, _carve, cover, _ = _scene()
    built = gwater.BuiltWater(
        cover.rects, cover.grade.heights, cover.grade.spacing, cover.grade.origin
    )
    m = levels.ramps[0]
    x = np.array([(m.lo_m + m.hi_m) / 2, m.lo_m - 20.0])
    y = np.zeros(2)
    lv = built.level(x, y)
    assert min(m.z_lo_m, m.z_hi_m) < lv[0] < max(m.z_lo_m, m.z_hi_m)
    assert built.on_rapid(x, y).tolist() == [True, False]
    depth = built.depth(x, y)
    assert depth[0] <= 0.0 < depth[1]


def test_a_rapid_round_trips_through_the_water_file() -> None:
    q = gwater.WaterRect(
        10.0, -20.0, 18.0, 40.0, 101.0, "water:x", 1, axis=0, edge_levels=(101.0, 100.0)
    )
    corners = q.corners(datum=90.0)
    assert [c[2] for c in corners] == [11.0, 10.0, 11.0, 10.0]
    assert float(q.z_at(14.0, 0.0)) == pytest.approx(100.5)
    plane = WaterPlane(tuple(WaterVertex(x, y, z, 0.0, 0.0, 0.05, 0.1) for x, y, z in corners))
    (back,) = parse_water(format_water([plane]))
    assert [(v.x, v.y, v.z) for v in back.vertices] == [c for c in corners]
    qy = gwater.WaterRect(0.0, 0.0, 8.0, 12.0, 5.0, "water:x", 1, axis=1, edge_levels=(3.0, 5.0))
    assert [c[2] for c in qy.corners()] == [3.0, 3.0, 5.0, 5.0]


def test_a_cell_rising_high_up_the_bank_is_bank_or_rock_not_river_bed() -> None:
    # Three columns of nodes: under water, under water, then the bank top. The left
    # cell lies in the water; the right cell has two wet corners and two high ones.
    h = np.array([[0.0, 0.0, 1.5], [0.0, 0.0, 1.5]])
    bed = np.array([[True, True, False], [True, True, False]])
    # A gentle bank lip: river bed.
    grid = classify_surfaces(h, 12.5, GroundLayers(bed=bed))
    assert grid.classes[0, 1] == Surface.RIVER_BED
    # A bank rising more than ``BED_BANK_RISE_M``: bank; steep, rock.
    tall = h.copy()
    tall[:, 2] = BED_BANK_RISE_M + 1.0
    assert classify_surfaces(tall, 12.5, GroundLayers(bed=bed)).classes[0, 1] == Surface.BANK
    tall[:, 2] = 14.0
    assert classify_surfaces(tall, 12.5, GroundLayers(bed=bed)).classes[0, 1] == Surface.ROCK
    assert classify_surfaces(tall, 12.5, GroundLayers(bed=bed)).classes[0, 0] == Surface.RIVER_BED


def test_a_reach_left_out_gets_its_bank_back(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    # Room for few corners: some reaches are left out, and the ground graded back for
    # their banks is put back as it was, since no water lies beside it.
    levels, carve, _cover, graded = _scene()
    monkeypatch.setattr(gwater, "MAX_CORNERS", 24)
    cover = gwater.cover_water(carve)
    dropped = {name for name, _ in cover.dropped_regions}
    gone = [k for k, r in enumerate(levels.regions) if f"{r.body_id}#{r.reach}" in dropped]
    assert gone and carve.bank_region is not None
    served = np.isin(carve.bank_region, gone)
    assert served.any()
    h = np.asarray(cover.grade.heights)
    assert (h[served] >= np.asarray(graded.heights)[served] - 1e-4).all()
