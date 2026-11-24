"""Area functions: geometry of a recipe's footprint, for previews in any front door."""

from __future__ import annotations

import itertools
import math
from typing import Any

from saearth.api.registry import EngineContext, engine_function
from saearth.library import Recipe
from saearth.model.coords import (
    CORE_HALF_M,
    MAX_CORE_KM,
    PATH_CELL_M,
    PATH_CELLS_PER_SIDE,
    LocalFrame,
)

# Straight lines in the local frame are sampled at least this often, so they stay
# true when a map draws them in another projection.
_MAX_STEP_M = 1000.0
_DEGREE_DECIMALS = 7


@engine_function(read_only=True)
def area_overlay(
    ctx: EngineContext,
    lat: float,
    lon: float,
    core_km: float = MAX_CORE_KM,
    ring_km: float = 25.0,
) -> dict[str, Any]:
    """GeoJSON outline of a map area centred on a WGS84 point.

    Features are tagged by "kind": "limit" (the fixed 6 x 6 km box), "core" (the
    playable box of this recipe), "grid" (the 750 m path-cell grid) and "ring" (the
    outer edge of the scenic ring, a square reaching ring_km from the centre).
    """
    del ctx
    recipe = Recipe.from_dict(
        {"name": "overlay", "center": [lat, lon], "core_km": core_km, "ring_km": ring_km}
    )
    frame = LocalFrame(lat, lon)
    core_half = recipe.core_km * 500.0
    features = [
        _feature("limit", "Polygon", [_square(frame, CORE_HALF_M)]),
        _feature("core", "Polygon", [_square(frame, core_half)]),
        _feature("grid", "MultiLineString", _grid(frame)),
    ]
    if recipe.ring_km > 0:
        features.append(_feature("ring", "Polygon", [_square(frame, recipe.ring_km * 1000.0)]))
    return {"type": "FeatureCollection", "features": features}


def _feature(kind: str, geometry_type: str, coordinates: Any) -> dict[str, Any]:
    return {
        "type": "Feature",
        "properties": {"kind": kind},
        "geometry": {"type": geometry_type, "coordinates": coordinates},
    }


def _square(frame: LocalFrame, half: float) -> list[list[float]]:
    """Closed ring, counter-clockwise from the south-west corner."""
    corners = [(-half, -half), (half, -half), (half, half), (-half, half), (-half, -half)]
    ring: list[list[float]] = []
    for start, end in itertools.pairwise(corners):
        ring.extend(_line(frame, start, end)[:-1])
    ring.append(ring[0])
    return ring


def _grid(frame: LocalFrame) -> list[list[list[float]]]:
    """Interior lines of the 750 m path-cell grid: north-south first, then east-west."""
    lines = []
    offsets = [-CORE_HALF_M + PATH_CELL_M * i for i in range(1, PATH_CELLS_PER_SIDE)]
    for x in offsets:
        lines.append(_line(frame, (x, -CORE_HALF_M), (x, CORE_HALF_M)))
    for y in offsets:
        lines.append(_line(frame, (-CORE_HALF_M, y), (CORE_HALF_M, y)))
    return lines


def _line(
    frame: LocalFrame, start: tuple[float, float], end: tuple[float, float]
) -> list[list[float]]:
    steps = max(1, math.ceil(math.dist(start, end) / _MAX_STEP_M))
    points = []
    for step in range(steps + 1):
        t = step / steps
        x = start[0] + (end[0] - start[0]) * t
        y = start[1] + (end[1] - start[1]) * t
        point_lat, point_lon = frame.to_geodetic(x, y)
        points.append([round(point_lon, _DEGREE_DECIMALS), round(point_lat, _DEGREE_DECIMALS)])
    return points
