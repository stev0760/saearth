"""Coordinates: the local metric frame, the core box and its grids.

Local transverse Mercator centred on the recipe centre. 1 unit = 1 m = 1 SA unit,
+X east, +Y north. The core box is -3000..3000 on X and Y.

Two grids share the south-west corner (-3000, -3000) and are indexed row-major
(west to east, then south to north):

- path cells, 750 m, 8 x 8 = 64, one per nodes*.dat file;
- mesh tiles, 250 m, 24 x 24 = 576. Three tiles span one path cell, so a tile never
  straddles a path file.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import ArrayLike, NDArray
from pyproj import CRS, Transformer

CORE_HALF_M = 3000.0
CORE_SIZE_M = 2 * CORE_HALF_M

PATH_CELL_M = 750.0
PATH_CELLS_PER_SIDE = 8
PATH_CELL_COUNT = PATH_CELLS_PER_SIDE**2

TILE_M = 250.0
TILES_PER_SIDE = 24
TILE_COUNT = TILES_PER_SIDE**2
TILES_PER_PATH_CELL_SIDE = 3

MAX_CORE_KM = 6.0


@dataclass(frozen=True)
class Bounds:
    """Axis-aligned box in local metres."""

    min_x: float
    min_y: float
    max_x: float
    max_y: float


@dataclass(frozen=True)
class LocalFrame:
    """Local transverse Mercator frame centred on (lat, lon) in WGS84 degrees."""

    center_lat: float
    center_lon: float
    _forward: Transformer = field(init=False, repr=False, compare=False)
    _inverse: Transformer = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not -90.0 < self.center_lat < 90.0:
            raise ValueError(f"centre latitude out of range: {self.center_lat}")
        if not -180.0 <= self.center_lon <= 180.0:
            raise ValueError(f"centre longitude out of range: {self.center_lon}")
        local = CRS.from_proj4(
            f"+proj=tmerc +lat_0={self.center_lat!r} +lon_0={self.center_lon!r} "
            "+k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs"
        )
        wgs84 = CRS.from_epsg(4326)
        object.__setattr__(self, "_forward", Transformer.from_crs(wgs84, local, always_xy=True))
        object.__setattr__(self, "_inverse", Transformer.from_crs(local, wgs84, always_xy=True))

    def to_local(self, lat: float, lon: float) -> tuple[float, float]:
        """WGS84 degrees to local metres (x east, y north)."""
        x, y = self._forward.transform(lon, lat)
        return float(x), float(y)

    def to_geodetic(self, x: float, y: float) -> tuple[float, float]:
        """Local metres to WGS84 degrees (lat, lon)."""
        lon, lat = self._inverse.transform(x, y)
        return float(lat), float(lon)


def core_bounds(core_km: float = MAX_CORE_KM) -> Bounds:
    """The playable box for a recipe, centred on the origin."""
    if not 0.0 < core_km <= MAX_CORE_KM:
        raise ValueError(f"core_km must be in (0, {MAX_CORE_KM}]: {core_km}")
    half = core_km * 500.0
    return Bounds(-half, -half, half, half)


def in_core_box(x: float, y: float) -> bool:
    """True inside the full -3000..3000 box, edges included."""
    return -CORE_HALF_M <= x <= CORE_HALF_M and -CORE_HALF_M <= y <= CORE_HALF_M


def core_mask(x: ArrayLike, y: ArrayLike) -> NDArray[np.bool_]:
    """``in_core_box`` for arrays: True where the point is inside the box, edges
    included. Stages that place many points (trees, props) filter with it before they
    ask for a tile, so a point just past the edge is skipped instead of raising."""
    xa = np.asarray(x, dtype=np.float64)
    ya = np.asarray(y, dtype=np.float64)
    return (np.abs(xa) <= CORE_HALF_M) & (np.abs(ya) <= CORE_HALF_M)


def tile_index_or_none(x: float, y: float) -> int | None:
    """``tile_index``, or None for a point outside the core box (a caller then skips
    the point: nothing outside the box is written)."""
    return tile_index(x, y) if in_core_box(x, y) else None


def clamp_to_core(x: float, y: float) -> tuple[float, float]:
    """The nearest point inside the core box (the point itself when inside)."""
    return (
        min(max(x, -CORE_HALF_M), CORE_HALF_M),
        min(max(y, -CORE_HALF_M), CORE_HALF_M),
    )


def path_cell_index(x: float, y: float) -> int:
    """Index 0..63 of the 750 m path cell (nodes<N>.dat) containing the point."""
    col, row = _grid_col_row(x, y, PATH_CELL_M, PATH_CELLS_PER_SIDE)
    return row * PATH_CELLS_PER_SIDE + col


def path_cell_bounds(index: int) -> Bounds:
    return _grid_bounds(index, PATH_CELL_M, PATH_CELLS_PER_SIDE)


def tile_index(x: float, y: float) -> int:
    """Index 0..575 of the 250 m mesh tile containing the point."""
    col, row = _grid_col_row(x, y, TILE_M, TILES_PER_SIDE)
    return row * TILES_PER_SIDE + col


def tile_col_row(index: int) -> tuple[int, int]:
    _check_index(index, TILE_COUNT)
    row, col = divmod(index, TILES_PER_SIDE)
    return col, row


def tile_bounds(index: int) -> Bounds:
    return _grid_bounds(index, TILE_M, TILES_PER_SIDE)


def tile_path_cell(index: int) -> int:
    """The path cell a mesh tile lies in."""
    col, row = tile_col_row(index)
    return (row // TILES_PER_PATH_CELL_SIDE) * PATH_CELLS_PER_SIDE + (
        col // TILES_PER_PATH_CELL_SIDE
    )


def _grid_col_row(x: float, y: float, cell: float, per_side: int) -> tuple[int, int]:
    if not in_core_box(x, y):
        raise ValueError(f"point ({x}, {y}) is outside the core box")
    # The box is closed, so its north and east edges belong to the last cell.
    col = min(math.floor((x + CORE_HALF_M) / cell), per_side - 1)
    row = min(math.floor((y + CORE_HALF_M) / cell), per_side - 1)
    return col, row


def _grid_bounds(index: int, cell: float, per_side: int) -> Bounds:
    _check_index(index, per_side**2)
    row, col = divmod(index, per_side)
    min_x = -CORE_HALF_M + col * cell
    min_y = -CORE_HALF_M + row * cell
    return Bounds(min_x, min_y, min_x + cell, min_y + cell)


def _check_index(index: int, count: int) -> None:
    if not 0 <= index < count:
        raise ValueError(f"index {index} is outside 0..{count - 1}")
