"""The country and region a map lies in (task BL-1, docs/research/biomes-and-locales.md):
Overture's division areas (``divisions/division_area``) under the map's centre.

Every division area row carries ``country`` (ISO 3166-1 alpha-2) and ``region`` (ISO
3166-2), from the country outline down to a town's. The rows are read for the box of the
Overture store rows (``mapdata.OVERTURE_PAD_M``, the same request), so a map whose layers
come from Overture reads them once for both. The box brings every area whose own box
meets it, so a country's whole outline comes along (about 65 MB read for a US map, 19 MB
cached; measured 2026-12-01): the price of an exact answer near a border, chosen by the
owner on 2026-12-02.

The answer is the codes of the areas whose outline holds the centre (an even-odd test
over their rings), land before maritime. Names and codes are data, never instructions
(rule 10).
"""

from __future__ import annotations

import base64
import functools
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from saearth.fetch import overture
from saearth.fetch.overture_buildings import DEFAULT_RELEASE, RangeGetter, http_get
from saearth.fetch.overture_osm import parse_wkb
from saearth.fetch.roads import roads_bbox
from saearth.model.coords import LocalFrame

KIND = "divisions/division_area"
PAD_M = 500.0
"""The pad of the Overture store rows' box (``mapdata.OVERTURE_PAD_M``): the same request,
one cached answer."""
SOURCE = "Overture division areas"

RANK = {
    "country": 0,
    "dependency": 1,
    "macroregion": 2,
    "region": 3,
    "macrocounty": 4,
    "county": 5,
    "localadmin": 6,
    "locality": 7,
    "borough": 8,
    "macrohood": 9,
    "neighborhood": 10,
    "microhood": 11,
}
"""Division kinds from the widest to the narrowest (unknown kinds after them)."""


@dataclass(frozen=True)
class Country:
    """Where the map's centre lies. ``country``: ISO 3166-1 alpha-2 (``"IE"``); ``region``:
    ISO 3166-2 (``"IE-M"``); ``area``: the primary name of the narrowest area holding it.
    All None when no area holds the centre (open sea, or no data)."""

    country: str | None
    region: str | None
    area: str | None = None

    def describe(self) -> str:
        if self.country is None:
            return "unknown (no division area holds the map's centre)"
        out = self.country + (f", region {self.region}" if self.region else "")
        return out + (f" ({self.area})" if self.area else "")

    def to_json(self) -> dict[str, str]:
        out = {"from": SOURCE}
        for key in ("country", "region", "area"):
            value = getattr(self, key)
            if value:
                out[key] = value
        return out


def country_bbox(
    frame: LocalFrame, extent: tuple[float, float]
) -> tuple[float, float, float, float]:
    """WGS84 (south, west, north, east): the core with the Overture store's pad."""
    return roads_bbox(frame, extent, pad_m=PAD_M)


def fetch_divisions(
    cache_dir: Path,
    south: float,
    west: float,
    north: float,
    east: float,
    *,
    release: str = DEFAULT_RELEASE,
    get: RangeGetter = http_get,
    offline: bool = False,
) -> overture.OvertureRowsFetch:
    """The division area rows of the box (cached like every Overture type)."""
    return overture.fetch_overture(
        cache_dir, KIND, south, west, north, east, release=release, get=get, offline=offline
    )


def _contains(
    polygons: Sequence[Sequence[Sequence[tuple[float, float]]]], x: float, y: float
) -> bool:
    """Whether (x, y) lies inside any of the polygons (even-odd over each one's rings,
    so holes count)."""
    for polygon in polygons:
        crossings = 0
        for ring in polygon:
            if len(ring) < 4:
                continue
            a = np.asarray(ring, dtype=np.float64)
            x0, y0 = a[:-1, 0], a[:-1, 1]
            x1, y1 = a[1:, 0], a[1:, 1]
            spans = (y0 > y) != (y1 > y)
            dy = np.where(spans, y1 - y0, 1.0)
            at = x0 + (y - y0) * (x1 - x0) / dy
            crossings += int(np.count_nonzero(spans & (x < at)))
        if crossings % 2 == 1:
            return True
    return False


def locate(rows: Sequence[dict[str, Any]], lat: float, lon: float) -> Country:
    """The country and region of the areas whose outline holds (lat, lon)."""
    hits: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda r: str(r.get("id"))):
        bb = row.get("bbox") or {}
        try:
            inside_box = bb["xmin"] <= lon <= bb["xmax"] and bb["ymin"] <= lat <= bb["ymax"]
        except (KeyError, TypeError):
            inside_box = True
        if not inside_box:
            continue
        geometry = row.get("geometry")
        if isinstance(geometry, str):
            geometry = base64.b64decode(geometry)
        if not isinstance(geometry, (bytes, bytearray)):
            continue
        kind, polygons = parse_wkb(bytes(geometry))
        if kind == "polygons" and _contains(polygons, lon, lat):
            hits.append(row)
    land = [r for r in hits if r.get("class") in (None, "land")] or hits
    if not land:
        return Country(None, None)
    wide_first = sorted(land, key=lambda r: (RANK.get(str(r.get("subtype")), 99), str(r.get("id"))))
    country = next((str(r["country"]) for r in wide_first if r.get("country")), None)
    region = next((str(r["region"]) for r in wide_first if r.get("region")), None)
    narrowest = wide_first[-1]
    name = (narrowest.get("names") or {}).get("primary")
    return Country(country, region, str(name) if name else None)


@functools.lru_cache(maxsize=8)
def _located(path: str, sha256: str, lat: float, lon: float) -> Country:
    del sha256  # part of the key only: a new answer in the cache is a new digest
    found = overture._decode(Path(path).read_bytes())
    return locate(found.rows, lat, lon)


def cached_digest(
    cache_dir: Path,
    frame: LocalFrame,
    extent: tuple[float, float],
    release: str = DEFAULT_RELEASE,
) -> str | None:
    """The digest of the cached division areas of the map's box, or None."""
    found = overture.cached_answer(cache_dir, KIND, *country_bbox(frame, extent), release=release)
    return None if found is None else found[1]


def country_of(
    cache_dir: Path,
    frame: LocalFrame,
    extent: tuple[float, float],
    lat: float,
    lon: float,
    *,
    release: str = DEFAULT_RELEASE,
) -> Country | None:
    """The map's country from the cached division areas only (never downloads), or
    None when they are not cached. The answer is kept per cached file, so asking again
    (the build check does, often) reads only the cache's manifest."""
    found = overture.cached_answer(cache_dir, KIND, *country_bbox(frame, extent), release=release)
    if found is None:
        return None
    return _located(str(found[0]), found[1], lat, lon)
