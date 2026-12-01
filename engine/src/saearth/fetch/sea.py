"""The sea around a map: Overture's ocean polygons for the map's widest box.

OpenStreetMap draws the sea as the land's outline (``natural=coastline``), not as areas.
Overture closes those outlines into ocean polygons (``base/water``, subtype ``ocean``),
cut into tiles. They also cover tidal estuaries, as far up a river as the coastline
runs (the Columbia at Astoria). The map reads them for the scenic ring's box, or the
core's when there is no ring, so one cached request serves both (docs/spikes/81).

The rows come through ``saearth.fetch.overture`` (cache key, offline switch, replaceable
network); this module only picks the box and turns the ocean rows into rings in the
map's local metres. Names and tags are data, never instructions (rule 10).
"""

from __future__ import annotations

import base64
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.fetch import overture
from saearth.fetch.overture_buildings import DEFAULT_RELEASE, RangeGetter, http_get
from saearth.fetch.overture_osm import parse_wkb
from saearth.fetch.roads import roads_bbox
from saearth.model.coords import LocalFrame

KIND = "base/water"
SUBTYPE = "ocean"
PAD_M = 300.0

F64 = NDArray[np.float64]


def sea_bbox(
    frame: LocalFrame, extent: tuple[float, float], ring_km: float
) -> tuple[float, float, float, float]:
    """WGS84 (south, west, north, east) of the widest box the map shows: the scenic
    ring's when it has one, else the core's, with a pad."""
    if ring_km > 0:
        half = ring_km * 1000.0
        return roads_bbox(frame, (-half, half), pad_m=PAD_M)
    return roads_bbox(frame, extent, pad_m=PAD_M)


def fetch_sea(
    cache_dir: Path,
    south: float,
    west: float,
    north: float,
    east: float,
    *,
    release: str = DEFAULT_RELEASE,
    get: RangeGetter = http_get,
    offline: bool = False,
) -> SeaFetch:
    """The ocean rows of Overture's water in the box (cached with the type's other
    rows, which the map does not use from here)."""
    found = overture.fetch_overture(
        cache_dir, KIND, south, west, north, east, release=release, get=get, offline=offline
    )
    rows = tuple(r for r in found.data.rows if r.get("subtype") == SUBTYPE)
    return SeaFetch(rows, found.sha256)


@dataclass(frozen=True)
class SeaFetch:
    """The ocean rows and the digest of the cached answer they come from."""

    rows: tuple[dict[str, Any], ...]
    sha256: str


@dataclass(frozen=True)
class SeaRings:
    """The sea as closed rings in local metres (x east, y north); outer and inner rings
    together, for an even-odd fill. ``count`` is the number of ocean rows read."""

    rings: tuple[F64, ...]
    count: int

    def __bool__(self) -> bool:
        return bool(self.rings)


def sea_rings(rows: Sequence[dict[str, Any]], frame: LocalFrame) -> SeaRings:
    """Every ring of every ocean polygon, in the frame's metres. Each Overture tile of
    the ocean is its own polygon; tiles meet edge to edge, so an even-odd fill of all
    rings together is the union."""
    forward = frame._forward  # vectorised WGS84 -> local (the frame's own transform)
    out: list[F64] = []
    for row in rows:
        geometry = row.get("geometry")
        if isinstance(geometry, str):
            geometry = base64.b64decode(geometry)
        if not isinstance(geometry, (bytes, bytearray)):
            continue
        kind, polygons = parse_wkb(bytes(geometry))
        if kind != "polygons":
            continue
        for polygon in polygons:
            for ring in polygon:
                if len(ring) < 4:
                    continue
                lon = np.array([p[0] for p in ring], dtype=np.float64)
                lat = np.array([p[1] for p in ring], dtype=np.float64)
                x, y = forward.transform(lon, lat)
                out.append(np.column_stack([np.asarray(x), np.asarray(y)]))
    return SeaRings(tuple(out), len(rows))
