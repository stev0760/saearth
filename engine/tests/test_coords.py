from __future__ import annotations

import math

import pytest

from saearth.model import coords
from saearth.model.coords import Bounds, LocalFrame

LOCK_HAVEN = (41.1378, -77.4508)


def test_centre_maps_to_origin() -> None:
    frame = LocalFrame(*LOCK_HAVEN)
    x, y = frame.to_local(*LOCK_HAVEN)
    assert abs(x) < 1e-6
    assert abs(y) < 1e-6


def test_axes_point_east_and_north() -> None:
    frame = LocalFrame(*LOCK_HAVEN)
    east_x, east_y = frame.to_local(LOCK_HAVEN[0], LOCK_HAVEN[1] + 0.01)
    north_x, north_y = frame.to_local(LOCK_HAVEN[0] + 0.01, LOCK_HAVEN[1])
    assert east_x > 0
    assert abs(east_y) < 1.0
    assert north_y > 0
    assert abs(north_x) < 1e-6


def test_units_are_metres() -> None:
    # 0.01 degrees of latitude is about 1110.6 m at this latitude.
    frame = LocalFrame(*LOCK_HAVEN)
    _, y = frame.to_local(LOCK_HAVEN[0] + 0.01, LOCK_HAVEN[1])
    assert y == pytest.approx(1110.6, abs=1.0)


def test_scale_error_is_tiny_out_to_the_ring() -> None:
    # 30 km east of the centre the grid distance should match the geodesic closely.
    from pyproj import Geod

    frame = LocalFrame(*LOCK_HAVEN)
    lat, lon = frame.to_geodetic(30_000.0, 0.0)
    _, _, distance = Geod(ellps="WGS84").inv(LOCK_HAVEN[1], LOCK_HAVEN[0], lon, lat)
    assert distance == pytest.approx(30_000.0, rel=2e-5)


@pytest.mark.parametrize("point", [(0.0, 0.0), (2999.0, -2999.0), (-12_000.0, 27_000.0)])
def test_round_trip(point: tuple[float, float]) -> None:
    frame = LocalFrame(*LOCK_HAVEN)
    lat, lon = frame.to_geodetic(*point)
    x, y = frame.to_local(lat, lon)
    assert x == pytest.approx(point[0], abs=1e-4)
    assert y == pytest.approx(point[1], abs=1e-4)


def test_frame_rejects_bad_centre() -> None:
    with pytest.raises(ValueError):
        LocalFrame(90.0, 0.0)
    with pytest.raises(ValueError):
        LocalFrame(0.0, 181.0)


def test_core_bounds() -> None:
    assert coords.core_bounds() == Bounds(-3000.0, -3000.0, 3000.0, 3000.0)
    assert coords.core_bounds(4) == Bounds(-2000.0, -2000.0, 2000.0, 2000.0)
    with pytest.raises(ValueError):
        coords.core_bounds(6.5)
    with pytest.raises(ValueError):
        coords.core_bounds(0)


def test_path_cells_are_row_major_from_south_west() -> None:
    assert coords.path_cell_index(-3000.0, -3000.0) == 0
    assert coords.path_cell_index(-2250.0, -3000.0) == 1  # one cell east
    assert coords.path_cell_index(2999.9, -3000.0) == 7
    assert coords.path_cell_index(-3000.0, -2250.0) == 8  # one cell north
    assert coords.path_cell_index(0.0, 0.0) == 36
    assert coords.path_cell_index(2999.9, 2999.9) == 63


def test_closed_box_edges_belong_to_last_cell() -> None:
    assert coords.path_cell_index(3000.0, 3000.0) == 63
    assert coords.tile_index(3000.0, 3000.0) == coords.TILE_COUNT - 1


def test_outside_box_is_rejected() -> None:
    for point in [(3000.1, 0.0), (0.0, -3000.1), (math.nan, 0.0)]:
        assert not coords.in_core_box(*point)
        with pytest.raises(ValueError):
            coords.path_cell_index(*point)
        with pytest.raises(ValueError):
            coords.tile_index(*point)


def test_tile_index_and_bounds() -> None:
    assert coords.tile_index(-3000.0, -3000.0) == 0
    assert coords.tile_index(-2750.0, -3000.0) == 1
    assert coords.tile_index(-3000.0, -2750.0) == 24
    assert coords.tile_col_row(25) == (1, 1)
    assert coords.tile_bounds(25) == Bounds(-2750.0, -2750.0, -2500.0, -2500.0)
    assert coords.path_cell_bounds(63) == Bounds(2250.0, 2250.0, 3000.0, 3000.0)
    with pytest.raises(ValueError):
        coords.tile_bounds(576)
    with pytest.raises(ValueError):
        coords.path_cell_bounds(-1)


def test_every_tile_sits_inside_exactly_one_path_cell() -> None:
    counts = [0] * coords.PATH_CELL_COUNT
    for index in range(coords.TILE_COUNT):
        tile = coords.tile_bounds(index)
        cell_index = coords.tile_path_cell(index)
        cell = coords.path_cell_bounds(cell_index)
        assert cell.min_x <= tile.min_x and tile.max_x <= cell.max_x
        assert cell.min_y <= tile.min_y and tile.max_y <= cell.max_y
        centre = ((tile.min_x + tile.max_x) / 2, (tile.min_y + tile.max_y) / 2)
        assert coords.path_cell_index(*centre) == cell_index
        assert coords.tile_index(*centre) == index
        counts[cell_index] += 1
    assert counts == [9] * coords.PATH_CELL_COUNT


def test_box_helpers_skip_or_clamp_a_point_just_outside() -> None:
    import numpy as np

    from saearth.model.coords import clamp_to_core, core_mask, tile_index_or_none

    assert tile_index_or_none(3001.0, 0.0) is None
    assert tile_index_or_none(0.0, -3001.0) is None
    assert tile_index_or_none(3000.0, 3000.0) == 575
    assert tile_index_or_none(-3000.0, -3000.0) == 0
    assert clamp_to_core(3001.0, -3001.0) == (3000.0, -3000.0)
    assert clamp_to_core(12.5, -7.0) == (12.5, -7.0)
    mask = core_mask(np.array([0.0, 3000.0, 3001.0, -3000.5]), np.array([0.0, -3000.0, 0.0, 0.0]))
    assert mask.tolist() == [True, True, False, False]
