"""Sampling the DEM onto the local grid, against synthetic GeoTIFFs. All offline."""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
import rasterio
from numpy.typing import NDArray
from rasterio.transform import from_origin

from saearth.fetch.dem import DemSet, DemTile, tile_name
from saearth.generate import heightgrid
from saearth.generate.heightgrid import (
    datum_offset,
    grid_axis,
    grid_bbox,
    sample_heights,
)
from saearth.model.coords import LocalFrame

Surface = Callable[[NDArray[np.float64], NDArray[np.float64]], NDArray[np.float64]]

PER_DEG = 120  # 30 arc-second pixels: small files, same layout as the real 1 arc-second ones


def write_tile(
    folder: Path, lat: int, lon: int, surface: Surface, per_deg: int = PER_DEG, per_deg_lon: int = 0
) -> DemTile:
    """A tile laid out like Copernicus COGs: pixel centres on whole multiples of the
    pixel size, top row at lat + 1, west column at lon, south row and east column
    dropped. Values are the surface at each pixel centre."""
    n_lon = per_deg_lon or per_deg
    dy, dx = 1.0 / per_deg, 1.0 / n_lon
    lats = lat + 1 - np.arange(per_deg) * dy
    lons = lon + np.arange(n_lon) * dx
    glon, glat = np.meshgrid(lons, lats)
    values = surface(glat, glon).astype(np.float32)
    name = tile_name(lat, lon)
    path = folder / f"{name}.tif"
    transform = from_origin(lon - dx / 2, lat + 1 + dy / 2, dx, dy)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=n_lon,
        height=per_deg,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=transform,
    ) as dst:
        dst.write(values, 1)
    return DemTile(lat, lon, name, path, None)


def dem_set(
    folder: Path, tiles: list[tuple[int, int]], surface: Surface, missing: set[tuple[int, int]]
) -> DemSet:
    out = []
    for lat, lon in sorted(tiles):
        if (lat, lon) in missing:
            out.append(DemTile(lat, lon, tile_name(lat, lon), None, None))
        else:
            out.append(write_tile(folder, lat, lon, surface))
    return DemSet(tuple(out))


EQUATOR_TILES = [(-1, -1), (-1, 0), (0, -1), (0, 0)]


def planar(lat: NDArray[np.float64], lon: NDArray[np.float64]) -> NDArray[np.float64]:
    return 100.0 + 400.0 * lat + 250.0 * lon


def expected(frame: LocalFrame, axis: NDArray[np.float64], surface: Surface) -> NDArray[np.float64]:
    out = np.empty((axis.size, axis.size))
    for r, y in enumerate(axis):
        for c, x in enumerate(axis):
            lat, lon = frame.to_geodetic(float(x), float(y))
            out[r, c] = surface(np.array(lat), np.array(lon))
    return out


def test_synthetic_tile_georeferencing_matches_real_layout(tmp_path: Path) -> None:
    tile = write_tile(tmp_path, 41, -78, planar)
    assert tile.path is not None
    with rasterio.open(tile.path) as src:
        t = src.transform
        # The real N41 W078 tile reports origin (-78 - dx/2, 42 + dy/2), dx = 1/3600.
        assert t.c == pytest.approx(-78 - 0.5 / PER_DEG)
        assert t.f == pytest.approx(42 + 0.5 / PER_DEG)
        assert t.a == pytest.approx(1 / PER_DEG)
        assert t.e == pytest.approx(-1 / PER_DEG)


def test_vector_transformer_matches_local_frame() -> None:
    frame = LocalFrame(41.1378, -77.4508)
    inverse = heightgrid._inverse_transformer(frame)
    xs = np.array([0.0, 3000.0, -27000.0, 1234.5])
    ys = np.array([0.0, -3000.0, 27000.0, -987.25])
    lat, lon = heightgrid._to_geodetic(inverse, xs, ys)
    for i in range(xs.size):
        want = frame.to_geodetic(float(xs[i]), float(ys[i]))
        assert (lat[i], lon[i]) == want


def test_grid_axis() -> None:
    axis = grid_axis((-3000.0, 3000.0), 250.0)
    assert axis.size == 25
    assert axis[0] == -3000.0 and axis[-1] == 3000.0
    with pytest.raises(ValueError, match="divide"):
        grid_axis((-3000.0, 3000.0), 700.0)
    with pytest.raises(ValueError):
        grid_axis((1.0, 1.0), 1.0)


def test_grid_bbox_contains_corners_with_padding() -> None:
    frame = LocalFrame(41.1378, -77.4508)
    south, west, north, east = grid_bbox(frame, (-3000.0, 3000.0))
    for x in (-3000.0, 3000.0):
        for y in (-3000.0, 3000.0):
            lat, lon = frame.to_geodetic(x, y)
            assert south < lat < north and west < lon < east
    # 6 km of latitude (about 111.05 km per degree at 41 N) plus two pixels each side.
    assert north - south == pytest.approx(6000 / 111_050 + 4 / 3600, rel=1e-3)


def test_planar_surface_is_exact_across_equator_and_prime_meridian(tmp_path: Path) -> None:
    # Bilinear interpolation reproduces a surface linear in lat and lon exactly, so any
    # error here is a misplaced pixel, a seam or an orientation bug.
    frame = LocalFrame(0.0, 0.0)
    dem = dem_set(tmp_path, EQUATOR_TILES, planar, set())
    axis = grid_axis((-3000.0, 3000.0), 250.0)
    got = sample_heights(frame, dem, (-3000.0, 3000.0), 250.0)
    assert got.dtype == np.float32
    assert got.shape == (25, 25)
    np.testing.assert_allclose(got, expected(frame, axis, planar), atol=2e-3)


def test_planar_surface_exact_near_lock_haven(tmp_path: Path) -> None:
    frame = LocalFrame(41.1378, -77.4508)
    tiles = [(41, -78)]
    dem = dem_set(tmp_path, tiles, planar, set())
    axis = grid_axis((-3000.0, 3000.0), 500.0)
    got = sample_heights(frame, dem, (-3000.0, 3000.0), 500.0)
    np.testing.assert_allclose(got, expected(frame, axis, planar), atol=2e-2)


def test_curved_surface_within_bilinear_error_bound(tmp_path: Path) -> None:
    # h = A sin(w lat) cos(w lon); bilinear error <= (|h_aa| da^2 + |h_oo| do^2) / 8.
    amp, w = 300.0, 2 * math.pi / 0.05

    def wave(lat: NDArray[np.float64], lon: NDArray[np.float64]) -> NDArray[np.float64]:
        return 500.0 + amp * np.sin(w * lat) * np.cos(w * lon)

    frame = LocalFrame(0.0, 0.0)
    dem = dem_set(tmp_path, EQUATOR_TILES, wave, set())
    axis = grid_axis((-3000.0, 3000.0), 100.0)
    got = sample_heights(frame, dem, (-3000.0, 3000.0), 100.0)
    d = 1.0 / PER_DEG
    bound = 2 * amp * w**2 * d**2 / 8
    err = np.abs(got - expected(frame, axis, wave))
    assert err.max() <= bound + 1e-3
    assert err.max() > 0  # the check above is not vacuous


def test_orientation_south_west_is_index_zero(tmp_path: Path) -> None:
    def north_only(lat: NDArray[np.float64], lon: NDArray[np.float64]) -> NDArray[np.float64]:
        return 1000.0 * lat + 0.0 * lon

    def east_only(lat: NDArray[np.float64], lon: NDArray[np.float64]) -> NDArray[np.float64]:
        return 0.0 * lat + 1000.0 * lon

    frame = LocalFrame(0.0, 0.0)
    (tmp_path / "n").mkdir()
    (tmp_path / "e").mkdir()
    dem_n = dem_set(tmp_path / "n", EQUATOR_TILES, north_only, set())
    dem_e = dem_set(tmp_path / "e", EQUATOR_TILES, east_only, set())
    a = sample_heights(frame, dem_n, (-3000.0, 3000.0), 1000.0)
    b = sample_heights(frame, dem_e, (-3000.0, 3000.0), 1000.0)
    # Axis 0 runs south to north, axis 1 west to east.
    assert np.all(np.diff(a, axis=0) > 0)
    assert np.allclose(np.diff(a, axis=1), 0, atol=1e-2)
    assert np.all(np.diff(b, axis=1) > 0)
    assert np.allclose(np.diff(b, axis=0), 0, atol=1e-2)
    # [0, 0] is the south-west corner (-3000, -3000).
    lat, lon = frame.to_geodetic(-3000.0, -3000.0)
    assert a[0, 0] == pytest.approx(1000.0 * lat, abs=1e-2)
    assert b[0, 0] == pytest.approx(1000.0 * lon, abs=1e-2)
    assert a[0, 0] < 0 and b[0, 0] < 0


def test_missing_tile_reads_as_zero(tmp_path: Path) -> None:
    frame = LocalFrame(0.0, 0.0)
    dem = dem_set(tmp_path, EQUATOR_TILES, planar, missing={(0, 0)})
    axis = grid_axis((-3000.0, 3000.0), 250.0)
    got = sample_heights(frame, dem, (-3000.0, 3000.0), 250.0)
    want = expected(frame, axis, planar)
    pixel_m = 111_320.0 / PER_DEG
    north_east = (axis[:, None] > pixel_m) & (axis[None, :] > pixel_m)
    assert np.all(got[north_east] == 0.0)
    south_west = (axis[:, None] < 0) & (axis[None, :] < 0)
    np.testing.assert_allclose(got[south_west], want[south_west], atol=2e-3)


def test_all_ocean_is_zero() -> None:
    frame = LocalFrame(30.3, -39.7)
    dem = DemSet((DemTile(30, -40, tile_name(30, -40), None, None),))
    got = sample_heights(frame, dem, (-3000.0, 3000.0), 500.0)
    assert np.all(got == 0.0)


def test_deterministic(tmp_path: Path) -> None:
    frame = LocalFrame(0.0, 0.0)
    dem = dem_set(tmp_path, EQUATOR_TILES, planar, set())
    a = sample_heights(frame, dem, (-3000.0, 3000.0), 100.0)
    b = sample_heights(frame, dem, (-3000.0, 3000.0), 100.0)
    assert a.tobytes() == b.tobytes()


def test_chunked_rows_match_single_chunk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    frame = LocalFrame(0.0, 0.0)
    dem = dem_set(tmp_path, EQUATOR_TILES, planar, set())
    whole = sample_heights(frame, dem, (-3000.0, 3000.0), 200.0)
    monkeypatch.setattr(heightgrid, "_ROW_CHUNK", 7)
    chunked = sample_heights(frame, dem, (-3000.0, 3000.0), 200.0)
    assert whole.tobytes() == chunked.tobytes()


def test_dem_set_must_cover_the_grid(tmp_path: Path) -> None:
    frame = LocalFrame(0.0, 0.0)
    dem = dem_set(tmp_path, [(0, 0)], planar, set())
    with pytest.raises(ValueError, match="does not include tile"):
        sample_heights(frame, dem, (-3000.0, 3000.0), 500.0)


def test_a_latitude_band_edge_is_resampled(tmp_path: Path) -> None:
    """North of 50 degrees Copernicus tiles have two thirds of the columns: the coarser
    tile is resampled onto the finer lattice, so a planar surface stays exact across
    the edge."""
    tiles = [
        write_tile(tmp_path, 49, 8, planar),
        write_tile(tmp_path, 50, 8, planar, per_deg_lon=PER_DEG * 2 // 3),
    ]
    frame = LocalFrame(50.0, 8.5)
    axis = grid_axis((-3000.0, 3000.0), 500.0)
    got = sample_heights(frame, DemSet(tuple(tiles)), (-3000.0, 3000.0), 500.0)
    np.testing.assert_allclose(got, expected(frame, axis, planar), atol=2e-2)


def test_a_latitude_spacing_mismatch_is_rejected(tmp_path: Path) -> None:
    tiles = [
        write_tile(tmp_path, 49, 8, planar),
        write_tile(tmp_path, 50, 8, planar, per_deg=PER_DEG * 2),
    ]
    frame = LocalFrame(50.0, 8.5)
    with pytest.raises(ValueError, match="latitude spacings"):
        sample_heights(frame, DemSet(tuple(tiles)), (-3000.0, 3000.0), 500.0)


def test_datum_offset() -> None:
    ring = np.array([[150.0, 212.5], [173.0, 400.0]], dtype=np.float32)
    assert datum_offset(ring, coast_in_view=True) == 0.0
    assert datum_offset(ring, coast_in_view=False) == pytest.approx(130.0)
    assert datum_offset([5.0, 30.0], coast_in_view=False) == pytest.approx(-15.0)
    with pytest.raises(ValueError):
        datum_offset(np.array([]), coast_in_view=False)
