"""Car park grading on synthetic terrain: the fitted surface, its slope cap, terraces,
lots left alone, the grid, road beds and kept nodes, building roofs and walls."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.generate import carparks as gc
from saearth.generate._propfeatures import PropArea, points_inside
from saearth.generate._roadgrade import BATTER_MAX_M, SLOPE_RUN, GridSpec, sample_triangles
from saearth.generate.roads import grade_terrain
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from test_props_rules import edge

SPACING = 12.5
ORIGIN = (-500.0, -500.0)
N = 81  # 1000 m square of nodes
SPEC = GridSpec(SPACING, ORIGIN[0], ORIGIN[1], N, N)


def grid(fn) -> np.ndarray:  # type: ignore[no-untyped-def]
    ys, xs = np.mgrid[0:N, 0:N] * SPACING
    out: np.ndarray = fn(xs + ORIGIN[0], ys + ORIGIN[1]).astype(np.float32)
    return out


def bumpy(slope: float = 0.02) -> np.ndarray:
    return grid(lambda x, y: 100.0 + slope * x + 0.6 * np.sin(x / 9.0) * np.cos(y / 7.0))


def rect(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    return np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=np.float64)


def lot(lid: str, ring: np.ndarray) -> gc.Lot:
    return gc.Lot(lid, (ring,))


def graph_of(*edges: RoadEdge) -> RoadGraph:
    nodes: dict[str, RoadNode] = {}
    for e in edges:
        nodes[e.start] = RoadNode(e.start, *e.points[0])
        nodes[e.end] = RoadNode(e.end, *e.points[-1])
    return RoadGraph(tuple(nodes.values()), edges)


def inside_points(ring: np.ndarray, step: float = 2.0) -> tuple[np.ndarray, np.ndarray]:
    gx, gy = np.meshgrid(
        np.arange(ring[:, 0].min() + 1, ring[:, 0].max(), step),
        np.arange(ring[:, 1].min() + 1, ring[:, 1].max(), step),
    )
    x, y = gx.ravel(), gy.ravel()
    keep = points_inside((ring,), x, y)
    return x[keep], y[keep]


def slopes(h: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    e = 0.02
    z = sample_triangles(h, SPEC, x, y)
    return np.hypot(
        (sample_triangles(h, SPEC, x + e, y) - z) / e, (sample_triangles(h, SPEC, x, y + e) - z) / e
    )


def test_lots_of_keeps_ground_level_car_parks_in_id_order() -> None:
    ring = rect(0, 0, 40, 30)
    areas = [
        PropArea("osm:way/3", "parking", (ring,), (("amenity", "parking"),)),
        PropArea("osm:way/1", "parking", (ring,), (("parking", "underground"),)),
        PropArea("osm:way/2", "parking", (ring,), (("location", "underground"),)),
        PropArea("osm:way/4", "parking", (ring,), (("layer", "1"),)),
        PropArea("osm:way/5", "industrial", (ring,), ()),
        PropArea("osm:way/0", "parking", (ring,), (("covered", "yes"),)),
    ]
    lots = gc.lots_of(areas)
    assert [q.id for q in lots] == ["osm:way/1", "osm:way/3"]
    assert lots[0].area_m2 == pytest.approx(1200.0)


def test_a_lot_on_a_gentle_slope_becomes_one_plane() -> None:
    ring = rect(-60, -40, 60, 40)
    h = bumpy(0.02)
    result = gc.grade_car_parks(h, SPACING, ORIGIN, [lot("osm:way/1", ring)])
    (surf,) = result.surfaces
    assert len(surf.planes) == 1 and not surf.terraced
    z0, gx, gy = surf.planes[0]
    assert gx == pytest.approx(0.02, abs=0.004) and abs(gy) < 0.004
    assert z0 == pytest.approx(100.0, abs=0.2)
    # The terrain mesh inside the lot is the plane: no bump left.
    x, y = inside_points(ring)
    z = sample_triangles(result.heights, SPEC, x, y)
    assert np.abs(z - surf.height(x, y)).max() < 1e-3
    assert np.abs(sample_triangles(h, SPEC, x, y) - surf.height(x, y)).max() > 0.3
    assert slopes(result.heights, x, y).max() < 0.021
    # Far from the lot nothing moves; the input is not modified.
    far = np.abs(np.asarray(result.heights) - h) > 1e-6
    ys, xs = np.nonzero(far)
    assert xs.size == result.changed_nodes > 0
    assert (np.abs(ORIGIN[0] + xs * SPACING) <= 60 + 2 * SPACING + BATTER_MAX_M).all()
    assert h[0, 0] == pytest.approx(float(bumpy(0.02)[0, 0]))
    assert "1 graded" in result.note()


def test_the_slope_is_capped() -> None:
    ring = rect(-40, -30, 40, 30)
    h = grid(lambda x, y: 100.0 + 0.09 * x + 0.0 * y)
    result = gc.grade_car_parks(h, SPACING, ORIGIN, [lot("osm:way/1", ring)])
    (surf,) = result.surfaces
    assert surf.slope == pytest.approx(gc.MAX_SLOPE)
    assert len(surf.planes) == 1
    # 9 % ground under a 5 % surface over 80 m: at most 1.6 m of cut and fill.
    assert surf.cut_m == pytest.approx(surf.fill_m, abs=0.2)
    assert 1.0 < surf.cut_m < 1.7
    x, y = inside_points(ring)
    assert slopes(result.heights, x, y).max() == pytest.approx(gc.MAX_SLOPE, abs=1e-3)


def test_a_long_lot_on_a_hill_is_terraced_with_a_batter() -> None:
    ring = rect(-150, -30, 150, 30)
    h = grid(lambda x, y: 100.0 + 0.12 * x + 0.0 * y)
    result = gc.grade_car_parks(h, SPACING, ORIGIN, [lot("osm:way/1", ring)])
    (surf,) = result.surfaces
    # One 5 % plane would need 10.5 m of cut and fill at the ends.
    assert surf.terraced
    assert max(surf.cut_m, surf.fill_m) <= gc.MAX_CUT_FILL_M
    assert surf.axis == pytest.approx((1.0, 0.0))
    assert all(p[1] == pytest.approx(gc.MAX_SLOPE) for p in surf.planes)
    assert len(surf.cuts) == len(surf.batters) == len(surf.planes) - 1
    # The batter between two terraces falls 1 in TERRACE_RUN.
    cut, width = surf.cuts[0], surf.batters[0]
    lo = float(surf.height(np.array([cut - width / 2]), np.array([0.0]))[0])
    hi = float(surf.height(np.array([cut + width / 2]), np.array([0.0]))[0])
    step = (hi - lo) - gc.MAX_SLOPE * width
    assert width == pytest.approx(gc.TERRACE_RUN * step, rel=0.05)
    assert "1 in terraces" in result.note()


def test_a_hill_too_steep_for_terraces_is_left_alone() -> None:
    ring = rect(-30, -30, 30, 30)
    h = grid(lambda x, y: 100.0 + 0.7 * x + 0.0 * y)
    result = gc.grade_car_parks(h, SPACING, ORIGIN, [lot("osm:way/1", ring)])
    assert not result.surfaces
    assert dict(result.skipped) == {"osm:way/1": "too steep for terraces"}
    assert np.array_equal(result.heights, h)
    assert "too steep for terraces 1" in result.note()


def test_the_fit_ignores_a_bump_on_the_boundary() -> None:
    ring = rect(-60, -40, 60, 40)
    flat = grid(lambda x, y: 100.0 + 0.0 * x)
    # A bump along the north edge (a road cutting, a mound).
    bump = grid(lambda x, y: 100.0 + 6.0 * ((y > 38) & (np.abs(x) < 50)))
    a = gc.fit_lot(lot("osm:way/1", ring), flat, SPEC)
    b = gc.fit_lot(lot("osm:way/1", ring), bump, SPEC)
    assert a is not None and b is not None
    x, y = inside_points(ring)
    assert np.abs(b.height(x, y) - a.height(x, y)).max() < 0.25


def test_a_store_roof_in_the_ground_does_not_tilt_the_lot_and_the_lot_runs_to_its_wall() -> None:
    # A store north of the lot, 6 m beyond its edge; the elevation data has its 6 m roof
    # in the ground under it and smeared 5 m past its walls.
    ring = rect(-60, -60, 60, 20)
    store = rect(-50, 26, 50, 90)
    h = grid(lambda x, y: 100.0 + 6.0 * ((x > -55) & (x < 55) & (y > 19) & (y < 95)) + 0.0 * x)
    plain = gc.grade_car_parks(h, SPACING, ORIGIN, [lot("osm:way/1", ring)])
    shop = gc.grade_car_parks(h, SPACING, ORIGIN, [lot("osm:way/1", ring)], buildings=[store])
    (s_plain,), (s_shop,) = plain.surfaces, shop.surfaces
    x, y = inside_points(ring)
    # Without the outline the roof samples pull the lot up toward the store.
    dev_shop = np.abs(s_shop.height(x, y) - 100.0).max()
    dev_plain = np.abs(s_plain.height(x, y) - 100.0).max()
    assert dev_shop < 0.15
    assert dev_plain > 2 * dev_shop
    # The ground from the lot's edge to the wall and just under it is the lot's surface.
    gx = np.linspace(-40, 40, 9)
    for yy in (21.0, 23.0, 25.0, 27.0, 30.0):
        gy = np.full(gx.size, yy)
        z = sample_triangles(shop.heights, SPEC, gx, gy)
        assert np.abs(z - s_shop.height(gx, gy)).max() < 1e-3, yy
    gy = np.full(gx.size, 25.0)
    assert np.abs(sample_triangles(plain.heights, SPEC, gx, gy) - 100.0).min() > 1.0
    assert shop.wall_nodes > 0
    assert "carried to a building wall" in shop.note()


def test_small_lots_and_lots_off_the_grid_are_left() -> None:
    h = bumpy()
    result = gc.grade_car_parks(
        h,
        SPACING,
        ORIGIN,
        [lot("osm:way/1", rect(0, 0, 10, 10)), lot("osm:way/2", rect(900, 900, 990, 990))],
    )
    assert not result.surfaces and result.changed_nodes == 0
    assert dict(result.skipped) == {
        "osm:way/1": "smaller than a terrain cell",
        "osm:way/2": "outside the grid",
    }
    assert np.array_equal(result.heights, h)


def test_a_streets_bed_and_kept_nodes_are_not_moved() -> None:
    ring = rect(-60, 8, 60, 88)
    street = edge("street", "a", "b", [(-200, 0), (200, 0)], "residential", 8.0)
    g = graph_of(street)
    h = bumpy(0.03)
    graded = grade_terrain(h, SPACING, ORIGIN, g)
    samples = gc._edge_samples(g, graded)
    bed = gc.street_beds(SPEC, samples)
    rows = np.flatnonzero(bed.any(axis=1))
    # Every corner of a cell the carriageway and shoulder touch: two rows each side.
    assert (ORIGIN[1] + rows * SPACING).tolist() == [-12.5, 0.0, 12.5]
    keep = np.zeros(h.shape, dtype=bool)
    keep[46, 40] = True  # a node inside the lot
    result = gc.grade_car_parks(
        graded.heights, SPACING, ORIGIN, [lot("osm:way/1", ring)], g, grade=graded, keep=keep
    )
    moved = np.abs(np.asarray(result.heights) - np.asarray(graded.heights)) > 1e-6
    assert moved.any()
    assert not (moved & bed).any()
    assert not moved[46, 40]
    assert result.kept_nodes > 0
    after = result.apply(graded)
    assert np.array_equal(after.heights, result.heights)
    assert after.profiles is graded.profiles


def test_nodes_near_lines_covers_the_cells_a_strip_touches() -> None:
    line = (np.array([(-100.0, 3.0), (100.0, 3.0)]), 5.0)
    keep = gc.nodes_near_lines((N, N), SPACING, ORIGIN, [line], margin=1.0)
    rows = np.flatnonzero(keep.any(axis=1))
    assert (ORIGIN[1] + rows * SPACING).tolist() == [-12.5, 0.0, 12.5]
    cols = np.flatnonzero(keep.any(axis=0))
    assert ORIGIN[0] + cols[0] * SPACING == pytest.approx(-112.5)
    assert ORIGIN[0] + cols[-1] * SPACING == pytest.approx(112.5)


def test_the_edge_meets_the_ground_on_a_batter_without_cliffs() -> None:
    # A lot cut 1.5 m into a slope: outside it the grid returns to the ground no
    # steeper than the road batter (1 in SLOPE_RUN) once past the lot's own cells.
    ring = rect(-40, -30, 40, 30)
    h = grid(lambda x, y: 100.0 + 0.08 * x + 0.0 * y)
    result = gc.grade_car_parks(h, SPACING, ORIGIN, [lot("osm:way/1", ring)])
    out = np.asarray(result.heights, dtype=np.float64)
    step = max(np.abs(np.diff(out, axis=0)).max(), np.abs(np.diff(out, axis=1)).max())
    # Between two nodes 12.5 m apart: the ground's own 1 m, plus at most the batter.
    assert step <= SPACING / SLOPE_RUN + 1e-6


def test_grading_is_deterministic_and_order_free() -> None:
    h = bumpy(0.03)
    lots = [lot("osm:way/1", rect(-70, 30, 70, 110)), lot("osm:way/2", rect(150, 150, 230, 210))]
    a = gc.grade_car_parks(h, SPACING, ORIGIN, lots)
    b = gc.grade_car_parks(h, SPACING, ORIGIN, lots[::-1])
    assert np.array_equal(a.heights, b.heights)
    assert [s.id for s in a.surfaces] == [s.id for s in b.surfaces] == ["osm:way/1", "osm:way/2"]


def test_overlapping_lots_give_a_node_to_the_lot_it_is_deeper_inside() -> None:
    h = grid(lambda x, y: 100.0 + 0.04 * x + 0.0 * y)
    a = lot("osm:way/1", rect(-100, -40, 10, 40))
    b = lot("osm:way/2", rect(-10, -40, 100, 40))
    result = gc.grade_car_parks(h, SPACING, ORIGIN, [a, b])
    sa, sb = result.surfaces
    x = np.array([-80.0, 80.0])
    y = np.zeros(2)
    z = sample_triangles(result.heights, SPEC, x, y)
    assert z[0] == pytest.approx(float(sa.height(x[:1], y[:1])[0]), abs=1e-3)
    assert z[1] == pytest.approx(float(sb.height(x[1:], y[1:])[0]), abs=1e-3)
