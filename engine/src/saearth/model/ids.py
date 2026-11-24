"""Stable feature IDs.

Every world-model feature carries an ID that survives regeneration, because the
override log is keyed by it (rule 7). Preference order: Overture GERS ID, then OSM ID,
then a hash of the geometry.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Any

# Geometry is hashed in WGS84 degrees rounded to 7 places (about 1 cm) so that float
# noise between fetches does not change the ID.
GEOMETRY_DECIMALS = 7
GEOMETRY_HASH_HEX_CHARS = 20

OSM_TYPES = ("node", "way", "relation")


def gers_id(gers: str) -> str:
    value = gers.strip().lower()
    if not value:
        raise ValueError("empty GERS id")
    return f"gers:{value}"


def osm_id(osm_type: str, osm_ref: int) -> str:
    if osm_type not in OSM_TYPES:
        raise ValueError(f"unknown OSM element type: {osm_type!r}")
    if osm_ref <= 0:
        raise ValueError(f"OSM id must be positive: {osm_ref}")
    return f"osm:{osm_type}/{osm_ref}"


def geometry_id(kind: str, coordinates: Any) -> str:
    """Hash a GeoJSON-style geometry (type plus nested coordinate lists)."""
    canonical = json.dumps(
        {"type": kind, "coordinates": _round_coords(coordinates)},
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"geom:{digest[:GEOMETRY_HASH_HEX_CHARS]}"


def stable_id(
    *,
    gers: str | None = None,
    osm: tuple[str, int] | None = None,
    geometry: tuple[str, Any] | None = None,
) -> str:
    """Pick the best available ID: GERS, else OSM, else geometry hash."""
    if gers:
        return gers_id(gers)
    if osm is not None:
        return osm_id(*osm)
    if geometry is not None:
        return geometry_id(*geometry)
    raise ValueError("a feature needs a GERS id, an OSM id or a geometry")


def _round_coords(value: Any) -> Any:
    if isinstance(value, bool):
        raise TypeError("booleans are not coordinates")
    if isinstance(value, int | float):
        rounded = round(float(value), GEOMETRY_DECIMALS)
        return 0.0 if rounded == 0 else rounded  # fold -0.0 into 0.0
    if isinstance(value, Sequence) and not isinstance(value, str | bytes):
        return [_round_coords(item) for item in value]
    raise TypeError(f"not a coordinate: {value!r}")
