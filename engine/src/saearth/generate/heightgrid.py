"""Sample the DEM onto a regular grid in local metres.

Grid convention (same as ``saearth.model.coords``): for an extent ``(lo, hi)`` and a
spacing ``s`` the grid has ``n + 1`` samples per side, ``n = (hi - lo) / s``, at
``lo + i * s`` with both ends included, so neighbouring grids share their edge rows.
The array is indexed ``heights[row, col]``:

- axis 0 (row) is local Y, south to north: row 0 is ``y = lo``;
- axis 1 (col) is local X, west to east: col 0 is ``x = lo``;
- ``heights[0, 0]`` is the south-west corner ``(lo, lo)`` and ``heights[-1, -1]`` the
  north-east corner ``(hi, hi)``.

This is flipped vertically from the usual raster convention (row 0 = north).

Heights are bilinear in the source raster: each grid point is projected to WGS84 and
interpolated between the four surrounding DEM pixel centres, across tile seams.

Vertical reference: Copernicus DEM heights are orthometric heights above the EGM2008
geoid (EPSG:3855), which is close to mean sea level. That is the reference SA's ocean
(Z = 0) wants, so heights are returned as given, with no conversion. Missing tiles
(ocean) read as 0. Copernicus is a surface model: buildings and trees are included.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
import rasterio
from numpy.typing import NDArray
from pyproj import CRS, Transformer
from rasterio.windows import Window

from saearth.fetch.dem import DemSet, DemTile
from saearth.model.coords import LocalFrame

DATUM_MARGIN_M = 20.0
"""Inland datum: lowest ring terrain minus this, so SA's ocean hides under the ground."""

_PAD_PIXELS = 2
_ROW_CHUNK = 256
_PERIMETER_SAMPLES = 64


def grid_axis(extent: tuple[float, float], spacing: float) -> NDArray[np.float64]:
    """Sample coordinates along one axis, ``lo`` to ``hi`` inclusive."""
    lo, hi = extent
    if not hi > lo:
        raise ValueError(f"extent must have hi > lo: {extent}")
    if not spacing > 0:
        raise ValueError(f"spacing must be positive: {spacing}")
    steps = (hi - lo) / spacing
    n = round(steps)
    if abs(steps - n) > 1e-9 * max(1.0, steps):
        raise ValueError(f"spacing {spacing} does not divide extent {extent}")
    return lo + np.arange(n + 1, dtype=np.float64) * spacing


def grid_bbox(frame: LocalFrame, extent: tuple[float, float]) -> tuple[float, float, float, float]:
    """WGS84 (south, west, north, east) covering the square, for ``fetch_dem``.

    Taken over a densely sampled perimeter (the local square is curved in degrees),
    then padded by two DEM pixels so the bilinear neighbours across a degree line are
    fetched too.
    """
    lo, hi = extent
    t = np.linspace(lo, hi, _PERIMETER_SAMPLES + 1)
    xs = np.concatenate([t, np.full_like(t, hi), t[::-1], np.full_like(t, lo)])
    ys = np.concatenate([np.full_like(t, lo), t, np.full_like(t, hi), t[::-1]])
    lat, lon = _to_geodetic(_inverse_transformer(frame), xs, ys)
    pad = _PAD_PIXELS / 3600.0
    return (
        max(float(lat.min()) - pad, -90.0),
        max(float(lon.min()) - pad, -180.0),
        min(float(lat.max()) + pad, 90.0),
        min(float(lon.max()) + pad, 180.0),
    )


def sample_heights(
    frame: LocalFrame, dem: DemSet, extent: tuple[float, float], spacing: float
) -> NDArray[np.float32]:
    """Heights in metres on the local grid; see the module docstring for orientation.

    ``dem`` must cover ``grid_bbox(frame, extent)``.
    """
    axis = grid_axis(extent, spacing)
    south, west, north, east = grid_bbox(frame, extent)
    mosaic = _Mosaic.build(dem, south, west, north, east)
    inverse = _inverse_transformer(frame)
    out = np.empty((axis.size, axis.size), dtype=np.float32)
    for r0 in range(0, axis.size, _ROW_CHUNK):
        ys = axis[r0 : r0 + _ROW_CHUNK]
        gx, gy = np.meshgrid(axis, ys)
        lat, lon = _to_geodetic(inverse, gx.ravel(), gy.ravel())
        out[r0 : r0 + ys.size] = mosaic.sample(lat, lon).reshape(gx.shape)
    return out


def datum_offset(
    ring_heights: NDArray[np.floating] | Sequence[float], coast_in_view: bool
) -> float:
    """Z offset subtracted from real heights.

    0 when the coast is in view (SA's ocean is the real sea). Otherwise the lowest ring
    terrain minus 20 m, which puts SA's hardcoded ocean under the ground everywhere.
    """
    if coast_in_view:
        return 0.0
    values = np.asarray(ring_heights, dtype=np.float64)
    if values.size == 0:
        raise ValueError("ring_heights is empty")
    lowest = float(values.min())
    if not math.isfinite(lowest):
        raise ValueError("ring_heights contains non-finite values")
    return lowest - DATUM_MARGIN_M


def _inverse_transformer(frame: LocalFrame) -> Transformer:
    """Vectorised local -> WGS84. Same projection as LocalFrame (a test pins that);
    built per call because Transformer objects are not shared across threads."""
    local = CRS.from_proj4(
        f"+proj=tmerc +lat_0={frame.center_lat!r} +lon_0={frame.center_lon!r} "
        "+k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs"
    )
    return Transformer.from_crs(local, CRS.from_epsg(4326), always_xy=True)


def _to_geodetic(
    inverse: Transformer, xs: NDArray[np.float64], ys: NDArray[np.float64]
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    lon, lat = inverse.transform(xs, ys)
    return np.asarray(lat, dtype=np.float64), np.asarray(lon, dtype=np.float64)


class _Mosaic:
    """DEM pixel centres on one global lattice: lat = k / n_lat, lon = j / n_lon.

    Copernicus tiles are point registered with the shared south row and east column
    removed, so every lattice node belongs to exactly one tile. Nodes in missing tiles
    stay 0. Stored south-up: ``data[k - k0, j - j0]``.
    """

    def __init__(self, data: NDArray[np.float64], k0: int, j0: int, n_lat: int, n_lon: int):
        self.data = data
        self.k0 = k0
        self.j0 = j0
        self.n_lat = n_lat
        self.n_lon = n_lon

    @classmethod
    def build(cls, dem: DemSet, south: float, west: float, north: float, east: float) -> _Mosaic:
        needed = {
            (t.lat, t.lon): t
            for t in dem.tiles
            if t.lat <= north and t.lat + 1 >= south and t.lon <= east and t.lon + 1 >= west
        }
        for lat in range(math.floor(south), math.floor(north) + 1):
            for lon in range(math.floor(west), math.floor(east) + 1):
                if (lat, lon) not in needed:
                    raise ValueError(f"DEM set does not include tile at ({lat}, {lon})")
        present = [t for _, t in sorted(needed.items()) if not t.missing]
        lattices = {(t.lat, t.lon): _lattice(t) for t in present}
        spacings = set(lattices.values())
        if len({n for n, _ in spacings}) > 1:
            raise ValueError(
                f"DEM tiles with different latitude spacings in one area: {sorted(spacings)}"
            )
        # Across a Copernicus latitude band edge (50, 60, 70 and 80 degrees) the tiles
        # have fewer columns per degree further from the equator: the mosaic takes the
        # finest lattice and resamples the coarser tiles onto it, east-west only. An
        # area inside one band takes the single-lattice path, unchanged.
        n_lat, n_lon = max(spacings) if spacings else (3600, 3600)
        k0 = math.floor(south * n_lat) - 1
        k1 = math.ceil(north * n_lat) + 1
        j0 = math.floor(west * n_lon) - 1
        j1 = math.ceil(east * n_lon) + 1
        data = np.zeros((k1 - k0 + 1, j1 - j0 + 1), dtype=np.float64)
        for tile in present:
            if lattices[(tile.lat, tile.lon)][1] == n_lon:
                cls._fill(data, tile, k0, j0, n_lat, n_lon)
            else:
                cls._fill_resampled(data, tile, k0, j0, n_lat, n_lon)
        return cls(data, k0, j0, n_lat, n_lon)

    @staticmethod
    def _fill_resampled(
        data: NDArray[np.float64], tile: DemTile, k0: int, j0: int, n_lat: int, n_lon: int
    ) -> None:
        """A tile with fewer columns per degree than the mosaic: its rows go in as they
        are, its columns are interpolated linearly onto the mosaic's longitudes (held
        at the tile's last column towards its east edge)."""
        assert tile.path is not None
        with rasterio.open(tile.path) as src:
            t = src.transform
            tile_n_lon = round(1.0 / abs(t.a))
            width = src.width
            k_top = _lattice_index(t.f + 0.5 * t.e, n_lat, tile.name)
            j_left_tile = _lattice_index(t.c + 0.5 * t.a, tile_n_lon, tile.name)
            k_hi = min(k_top, k0 + data.shape[0] - 1)
            k_lo = max(k_top - src.height + 1, k0)
            # Mosaic columns whose longitude lies inside this tile.
            west = j_left_tile / tile_n_lon
            east = (j_left_tile + width) / tile_n_lon
            j_lo = max(math.ceil(west * n_lon - 1e-9), j0)
            j_hi = min(math.ceil(east * n_lon - 1e-9) - 1, j0 + data.shape[1] - 1)
            if k_lo > k_hi or j_lo > j_hi:
                return
            window = Window(0, k_top - k_hi, width, k_hi - k_lo + 1)
            block = src.read(1, window=window).astype(np.float64)
            nodata = src.nodata
        if nodata is not None:
            block[block == nodata] = 0.0
        block[~np.isfinite(block)] = 0.0
        cols = np.arange(j_lo, j_hi + 1, dtype=np.float64) / n_lon * tile_n_lon - j_left_tile
        cols = np.clip(cols, 0.0, width - 1.0)
        c0 = np.floor(cols).astype(np.int64)
        c1 = np.minimum(c0 + 1, width - 1)
        w = cols - c0
        resampled = block[:, c0] * (1.0 - w) + block[:, c1] * w
        data[k_lo - k0 : k_hi - k0 + 1, j_lo - j0 : j_hi - j0 + 1] = resampled[::-1, :]

    @staticmethod
    def _fill(
        data: NDArray[np.float64], tile: DemTile, k0: int, j0: int, n_lat: int, n_lon: int
    ) -> None:
        assert tile.path is not None
        with rasterio.open(tile.path) as src:
            t = src.transform
            # Lattice index of pixel (row 0, col 0) centre.
            k_top = _lattice_index(t.f + 0.5 * t.e, n_lat, tile.name)
            j_left = _lattice_index(t.c + 0.5 * t.a, n_lon, tile.name)
            # Tile rows r map to k = k_top - r; cols c to j = j_left + c.
            k_hi = min(k_top, k0 + data.shape[0] - 1)
            k_lo = max(k_top - src.height + 1, k0)
            j_lo = max(j_left, j0)
            j_hi = min(j_left + src.width - 1, j0 + data.shape[1] - 1)
            if k_lo > k_hi or j_lo > j_hi:
                return
            window = Window(j_lo - j_left, k_top - k_hi, j_hi - j_lo + 1, k_hi - k_lo + 1)
            block = src.read(1, window=window).astype(np.float64)
            nodata = src.nodata
        if nodata is not None:
            block[block == nodata] = 0.0
        block[~np.isfinite(block)] = 0.0
        data[k_lo - k0 : k_hi - k0 + 1, j_lo - j0 : j_hi - j0 + 1] = block[::-1, :]

    def sample(self, lat: NDArray[np.float64], lon: NDArray[np.float64]) -> NDArray[np.float64]:
        fk = lat * self.n_lat - self.k0
        fj = lon * self.n_lon - self.j0
        k = np.floor(fk).astype(np.int64)
        j = np.floor(fj).astype(np.int64)
        rows, cols = self.data.shape
        if k.min() < 0 or j.min() < 0 or k.max() + 1 >= rows or j.max() + 1 >= cols:
            raise ValueError("sample point outside the DEM mosaic")
        wk = fk - k
        wj = fj - j
        d = self.data
        south = d[k, j] * (1.0 - wj) + d[k, j + 1] * wj
        north = d[k + 1, j] * (1.0 - wj) + d[k + 1, j + 1] * wj
        result: NDArray[np.float64] = south * (1.0 - wk) + north * wk
        return result


def _lattice(tile: DemTile) -> tuple[int, int]:
    """Pixels per degree (lat, lon) of a tile."""
    assert tile.path is not None
    with rasterio.open(tile.path) as src:
        n_lat = round(1.0 / abs(src.transform.e))
        n_lon = round(1.0 / abs(src.transform.a))
        if (
            abs(n_lat * abs(src.transform.e) - 1.0) > 1e-9
            or abs(n_lon * abs(src.transform.a) - 1.0) > 1e-9
        ):
            raise ValueError(f"tile {tile.name} pixel size is not 1/N degree")
        if src.transform.b != 0 or src.transform.d != 0 or src.transform.e >= 0:
            raise ValueError(f"tile {tile.name} is rotated or not north-up")
    return n_lat, n_lon


def _lattice_index(value: float, per_degree: int, name: str) -> int:
    scaled = value * per_degree
    index = round(scaled)
    if abs(scaled - index) > 1e-6:
        raise ValueError(f"tile {name} pixel centres are not on the 1/{per_degree} degree grid")
    return index
