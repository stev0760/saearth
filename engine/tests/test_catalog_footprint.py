"""Footprint numbers on shapes whose answers are known exactly."""

from __future__ import annotations

import math

import numpy as np
import pytest
from numpy.typing import NDArray

from saearth.catalog.footprint import (
    compute_footprint,
    convex_hull,
    mask_bits,
    min_area_rect,
    polygon_area,
)

Mesh = tuple[NDArray[np.float64], NDArray[np.int32]]

BOX_FACES = [
    (0, 2, 3),
    (0, 3, 1),
    (4, 5, 7),
    (4, 7, 6),
    (0, 1, 5),
    (0, 5, 4),
    (2, 6, 7),
    (2, 7, 3),
    (0, 4, 6),
    (0, 6, 2),
    (1, 3, 7),
    (1, 7, 5),
]


def box(x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> Mesh:
    points = [(x, y, z) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]
    return np.array(points, dtype=np.float64), np.array(BOX_FACES, dtype=np.int32)


def union(*meshes: Mesh) -> Mesh:
    positions = []
    faces = []
    base = 0
    for p, f in meshes:
        positions.append(p)
        faces.append(f + base)
        base += len(p)
    return np.vstack(positions), np.vstack(faces).astype(np.int32)


def rotate(mesh: Mesh, degrees: float, shift: tuple[float, float] = (0.0, 0.0)) -> Mesh:
    a = math.radians(degrees)
    rot = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    p, f = mesh
    return p @ rot.T + np.array([shift[0], shift[1], 0.0]), f


def test_box() -> None:
    fp = compute_footprint(*box(-5, -2, 0, 5, 2, 3))
    lot = fp.lot
    assert (lot.rect.width, lot.rect.depth, lot.rect.angle) == (10.0, 4.0, 0.0)
    assert (lot.rect.cx, lot.rect.cy) == (0.0, 0.0)
    assert lot.hull_area == pytest.approx(40.0)
    assert lot.area == pytest.approx(40.0)
    assert lot.fill_hull == pytest.approx(1.0)
    assert lot.fill_rect == pytest.approx(1.0)
    assert lot.mask == "f" * 16
    # No floor triangle within the ground band (the bottom faces down, the roof is
    # 3 m up), so the ground is the lowest vertex.
    assert (fp.ground_z, fp.ground_from) == (0.0, "z_min")
    assert (fp.z_min, fp.z_max) == (0.0, 3.0)
    # Everything above 2 m is the roof, which covers the same plan.
    assert fp.structure is not None
    assert fp.structure.rect.width == pytest.approx(10.0)


def test_box_off_origin_reports_its_centre() -> None:
    fp = compute_footprint(*box(10, 20, 0, 16, 24, 5))
    assert (fp.lot.rect.cx, fp.lot.rect.cy) == pytest.approx((13.0, 22.0))
    assert (fp.lot.rect.width, fp.lot.rect.depth) == pytest.approx((6.0, 4.0))


def test_l_shape() -> None:
    # Three 1 x 1 squares: a 2 x 1 bar along X plus a 1 x 1 square on its left end.
    fp = compute_footprint(*union(box(0, 0, 0, 2, 1, 3), box(0, 1, 0, 1, 2, 3)))
    lot = fp.lot
    assert (lot.rect.width, lot.rect.depth) == pytest.approx((2.0, 2.0))
    assert lot.hull_area == pytest.approx(3.5)  # the hull cuts the missing corner
    assert lot.area == pytest.approx(3.0)
    assert lot.fill_hull == pytest.approx(3.0 / 3.5)
    assert lot.fill_rect == pytest.approx(0.75)
    bits = mask_bits(lot.mask)
    assert bits[:4, :].all()  # the bar: lower half, full width
    assert bits[4:, :4].all() and not bits[4:, 4:].any()  # the square: upper left only


@pytest.mark.parametrize("degrees", [30.0, 115.0, -60.0])
def test_rotated_box(degrees: float) -> None:
    fp = compute_footprint(*rotate(box(-5, -2, 0, 5, 2, 3), degrees, (7.0, -3.0)))
    rect = fp.lot.rect
    assert rect.width == pytest.approx(10.0, abs=0.01)
    assert rect.depth == pytest.approx(4.0, abs=0.01)
    assert rect.angle == pytest.approx(degrees % 180.0, abs=0.05)
    assert (rect.cx, rect.cy) == pytest.approx((7.0, -3.0), abs=0.01)
    assert fp.lot.fill_rect == pytest.approx(1.0, abs=0.02)
    assert fp.lot.area == pytest.approx(40.0, rel=0.02)


def test_building_on_its_lot() -> None:
    slab = box(-15, -10, -0.2, 15, 10, 0.0)
    house = box(-6, -4, 0.0, 6, 4, 6.0)
    fp = compute_footprint(*union(slab, house))
    assert (fp.ground_z, fp.ground_from) == (0.0, "floor")
    assert (fp.lot.rect.width, fp.lot.rect.depth) == pytest.approx((30.0, 20.0))
    assert fp.structure is not None
    s = fp.structure
    assert (s.rect.width, s.rect.depth) == pytest.approx((12.0, 8.0))
    assert s.area == pytest.approx(96.0, rel=0.01)
    assert s.fill_rect == pytest.approx(1.0)


def test_flat_model_has_no_structure() -> None:
    fp = compute_footprint(*box(0, 0, 0, 20, 20, 0.5))
    assert fp.structure is None


def test_hull_and_rect_helpers() -> None:
    square = np.array([[0, 0], [1, 0], [1, 1], [0, 1], [0.5, 0.5], [0.5, 0.0]], dtype=np.float64)
    hull = convex_hull(square)
    assert hull == [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]  # collinear point dropped
    assert polygon_area(hull) == pytest.approx(1.0)
    rect = min_area_rect(hull)
    assert (rect.width, rect.depth, rect.angle) == (1.0, 1.0, 0.0)
    many = np.random.default_rng(1).normal(size=(500, 2))  # exercises the interior filter
    full = convex_hull(many)
    assert all(
        (bx - ax) * (py - ay) - (by - ay) * (px - ax) >= -1e-9
        for (ax, ay), (bx, by) in zip(full, full[1:] + full[:1], strict=True)
        for px, py in many.round(3)
    )


def test_empty_geometry() -> None:
    fp = compute_footprint(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int32))
    assert fp.lot.area == 0.0 and fp.structure is None
