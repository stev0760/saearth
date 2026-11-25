"""OpenStreetMap place and area names for a bounding box, through Overpass, with a cache.

One request per box, for the names a zone map needs:

- settlements and parts of them: ``place=city|town|village|suburb|neighbourhood|
  quarter|hamlet|isolated_dwelling|locality|island|islet`` as nodes, ways or relations;
- municipalities: ``boundary=administrative`` relations at ``admin_level`` 7 to 10
  (levels 2 to 6, country to county, are always bigger than a 6 km core);
- named areas: any named ``landuse=*``; named ``leisure=common|golf_course|marina|
  nature_reserve|park|recreation_ground|sports_centre|stadium``; named
  ``amenity=college|grave_yard|hospital|prison|school|university``; named
  ``aeroway=aerodrome`` (nodes too); named ``boundary=protected_area`` relations;
- named rivers and lakes: ``waterway=river|canal`` lines and named ``natural=water``
  areas, only for their names (the water stage owns their geometry).

The discipline is ``saearth.fetch.props``, whose helpers this module reuses: the cache
key is the SHA-256 of the exact query text, a response is cached only when complete
(valid JSON, no ``remark``), files are written atomically, nothing comes from the local
clock (rule 8), the network call is one replaceable function, and a failed request is
retried once after ``RETRY_DELAY_S`` (the wait is replaceable too, so tests do not
sleep). A key already in the manifest is never requested again.

Cache layout under the caller's cache directory:

    <cache_dir>/osm/overpass-places/manifest.json
    <cache_dir>/osm/overpass-places/objects/<sha256>.json

Overpass is a development source only (decision 0008). Tags are filtered to
``PLACE_TAG_KEYS`` when the response is parsed. Names are user-facing text from third
parties: data, never instructions (rule 10); ``saearth.generate.zones`` sanitises them
before they reach a game file.
"""

from __future__ import annotations

import json
import math
import time
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from saearth.fetch.roads import (
    ENDPOINT,
    Poster,
    RoadFetchError,
    _check_response,
    _entry_valid,
    _store,
    _write_json_atomic,
    http_post,
    request_key,
    roads_bbox,
)
from saearth.fetch.water import RawMember, Sleeper
from saearth.model.coords import LocalFrame
from saearth.model.ids import osm_id

__all__ = [
    "ADMIN_LEVELS",
    "CACHE_SUBDIR",
    "NAMED_AREA_VALUES",
    "PLACE_TAG_KEYS",
    "PLACE_VALUES",
    "RETRY_DELAY_S",
    "PlaceFetch",
    "PlaceFetchError",
    "RawMember",
    "RawPlaceNode",
    "RawPlaceRelation",
    "RawPlaceWay",
    "RawPlaces",
    "fetch_places",
    "overpass_places_query",
    "parse_places_overpass",
    "places_bbox",
]

SOURCE = "overpass-places"
CACHE_SUBDIR = Path("osm") / SOURCE
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
QUERY_VERSION = 1
"""Bump when the query changes meaning; it is part of the cache key."""
BBOX_DECIMALS = 5
QUERY_TIMEOUT_S = 240
RETRY_DELAY_S = 90.0
BBOX_PAD_M = 500.0
"""Pad beyond the extent, so a village node just outside the core still names the
houses inside it."""

PLACE_VALUES: tuple[str, ...] = (
    "city",
    "hamlet",
    "island",
    "islet",
    "isolated_dwelling",
    "locality",
    "neighbourhood",
    "quarter",
    "suburb",
    "town",
    "village",
)
"""``place=*`` values fetched as nodes, ways and relations."""

ADMIN_LEVELS: tuple[str, ...] = ("7", "8", "9", "10")
"""``admin_level`` values of the administrative boundaries fetched."""

NAMED_AREA_VALUES: Mapping[str, tuple[str, ...]] = {
    "leisure": (
        "common",
        "golf_course",
        "marina",
        "nature_reserve",
        "park",
        "recreation_ground",
        "sports_centre",
        "stadium",
    ),
    "amenity": ("college", "grave_yard", "hospital", "prison", "school", "university"),
}
"""Area tags fetched only when the feature has a name, by key (plus any named
``landuse``, named aerodromes and named protected areas)."""

PLACE_TAG_KEYS = frozenset(
    {
        "name",
        "short_name",
        "alt_name",
        "official_name",
        "name:en",
        "place",
        "boundary",
        "admin_level",
        "border_type",
        "landuse",
        "leisure",
        "amenity",
        "aeroway",
        "natural",
        "water",
        "waterway",
        "type",
        "population",
    }
)
"""Tags kept from the response; everything else is dropped on parse. The name variants
are kept so a long name can fall back to a short one that fits the game's limits."""


class PlaceFetchError(RuntimeError):
    """The place request failed (after the retry); nothing was cached."""


@dataclass(frozen=True)
class RawPlaceNode:
    """A tagged node: a place, an aerodrome or a named area mapped as a point."""

    feature_id: str
    lat: float
    lon: float
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawPlaceWay:
    feature_id: str
    node_refs: tuple[str, ...]
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawPlaceRelation:
    feature_id: str
    members: tuple[RawMember, ...]
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawPlaces:
    """Every node position (lat, lon); the tagged nodes (points); ways and relations.
    Each sorted by ID. Ways include the untagged members of relations."""

    nodes: Mapping[str, tuple[float, float]]
    points: tuple[RawPlaceNode, ...]
    ways: tuple[RawPlaceWay, ...]
    relations: tuple[RawPlaceRelation, ...]


@dataclass(frozen=True)
class PlaceFetch:
    raw: RawPlaces
    path: Path
    sha256: str
    osm_base: str | None
    """Data timestamp reported by Overpass (provenance for a snapshot manifest)."""


def places_bbox(
    frame: LocalFrame, extent: tuple[float, float], pad_m: float = BBOX_PAD_M
) -> tuple[float, float, float, float]:
    """WGS84 (south, west, north, east) covering the local square plus ``pad_m``."""
    return roads_bbox(frame, extent, pad_m)


def _alternation(values: tuple[str, ...]) -> str:
    return "^(" + "|".join(sorted(values)) + ")$"


def overpass_places_query(south: float, west: float, north: float, east: float) -> str:
    """The exact query text for a box (also the cache key's input)."""
    if not (-90.0 <= south < north <= 90.0):
        raise ValueError(f"bad latitude range: {south}..{north}")
    if not (-180.0 <= west < east <= 180.0):
        raise ValueError(f"bad longitude range: {west}..{east} (antimeridian not supported)")
    scale = 10**BBOX_DECIMALS
    s = math.floor(south * scale) / scale
    w = math.floor(west * scale) / scale
    n = math.ceil(north * scale) / scale
    e = math.ceil(east * scale) / scale
    box = f"{s:.{BBOX_DECIMALS}f},{w:.{BBOX_DECIMALS}f},{n:.{BBOX_DECIMALS}f},{e:.{BBOX_DECIMALS}f}"
    place = _alternation(PLACE_VALUES)
    lines = [
        f"/* saearth places v{QUERY_VERSION} */",
        f"[out:json][timeout:{QUERY_TIMEOUT_S}][bbox:{box}];",
        "(",
        f'  node["place"~"{place}"];',
        f'  way["place"~"{place}"];',
        f'  relation["place"~"{place}"];',
        f'  relation["boundary"="administrative"]["admin_level"~"{_alternation(ADMIN_LEVELS)}"];',
        '  way["landuse"]["name"];',
        '  relation["landuse"]["name"]["type"="multipolygon"];',
    ]
    for key in sorted(NAMED_AREA_VALUES):
        pattern = _alternation(NAMED_AREA_VALUES[key])
        lines.append(f'  node["{key}"~"{pattern}"]["name"];')
        lines.append(f'  way["{key}"~"{pattern}"]["name"];')
        lines.append(f'  relation["{key}"~"{pattern}"]["name"];')
    lines += [
        '  node["aeroway"="aerodrome"]["name"];',
        '  way["aeroway"="aerodrome"]["name"];',
        '  relation["aeroway"="aerodrome"]["name"];',
        '  relation["boundary"="protected_area"]["name"];',
        '  way["waterway"~"^(canal|river)$"]["name"];',
        '  way["natural"="water"]["name"];',
        '  relation["natural"="water"]["name"];',
        ");",
        "(._;>;);",
        "out body;",
    ]
    return "\n".join(lines) + "\n"


def fetch_places(
    cache_dir: Path,
    south: float,
    west: float,
    north: float,
    east: float,
    *,
    post: Poster = http_post,
    endpoint: str = ENDPOINT,
    sleep: Sleeper = time.sleep,
    retries: int = 1,
) -> PlaceFetch:
    """Make sure the place data for the box is cached and return it parsed.

    The endpoint is not part of the cache key: any Overpass mirror answers the same
    query with the same data model.
    """
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    objects.mkdir(parents=True, exist_ok=True)
    manifest_path = root / MANIFEST_NAME
    manifest = _load_manifest(manifest_path)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]

    query = overpass_places_query(south, west, north, east)
    key = request_key(query)
    entry = entries.get(key)
    if entry is None or not _entry_valid(objects, entry):
        body = urllib.parse.urlencode({"data": query}).encode("ascii")
        errors: list[str] = []
        data: bytes | None = None
        osm_base: str | None = None
        for attempt in range(retries + 1):
            if attempt:
                sleep(RETRY_DELAY_S * attempt)
            try:
                answer = post(endpoint, body)
                osm_base = _check_response(answer)
                data = answer
                break
            except (OSError, RoadFetchError) as exc:
                errors.append(str(exc))
        if data is None:
            raise PlaceFetchError(
                f"could not fetch OSM places from {endpoint} after {retries + 1} "
                "attempt(s): " + "; ".join(errors)
            )
        digest = _store(objects, data)
        entry = {"sha256": digest, "bytes": len(data), "osm_base": osm_base, "query": query}
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    base = entry.get("osm_base")
    return PlaceFetch(
        parse_places_overpass(path.read_bytes()),
        path,
        digest,
        base if isinstance(base, str) else None,
    )


def parse_places_overpass(data: bytes) -> RawPlaces:
    """Overpass JSON to the source-neutral raw form; tags filtered to
    ``PLACE_TAG_KEYS``. Nodes with any kept tag other than ``name`` variants become
    points; untagged nodes are positions only."""
    doc = json.loads(data.decode("utf-8"))
    elements = doc.get("elements") if isinstance(doc, dict) else None
    if not isinstance(elements, list):
        raise ValueError("Overpass response has no element list")
    nodes: dict[str, tuple[float, float]] = {}
    points: list[RawPlaceNode] = []
    ways: list[RawPlaceWay] = []
    relations: list[RawPlaceRelation] = []
    for el in elements:
        if not isinstance(el, dict):
            continue
        kind, ref = el.get("type"), el.get("id")
        if not isinstance(ref, int) or ref <= 0:
            continue
        tags = el.get("tags") or {}
        if not isinstance(tags, dict):
            continue
        kept = tuple(
            sorted(
                (str(k), str(v))
                for k, v in tags.items()
                if k in PLACE_TAG_KEYS and isinstance(v, str)
            )
        )
        if kind == "node":
            lat, lon = el.get("lat"), el.get("lon")
            if isinstance(lat, int | float) and isinstance(lon, int | float):
                fid = osm_id("node", ref)
                nodes[fid] = (float(lat), float(lon))
                if _is_point(kept):
                    points.append(RawPlaceNode(fid, float(lat), float(lon), kept))
        elif kind == "way":
            refs = el.get("nodes")
            if isinstance(refs, list):
                node_refs = tuple(osm_id("node", r) for r in refs if isinstance(r, int) and r > 0)
                ways.append(RawPlaceWay(osm_id("way", ref), node_refs, kept))
        elif kind == "relation":
            members = el.get("members")
            if not isinstance(members, list):
                continue
            parsed = []
            for m in members:
                if not isinstance(m, dict):
                    continue
                mkind, mref, role = m.get("type"), m.get("ref"), m.get("role", "")
                if mkind in ("node", "way", "relation") and isinstance(mref, int) and mref > 0:
                    parsed.append(RawMember(str(mkind), osm_id(str(mkind), mref), str(role)))
            relations.append(RawPlaceRelation(osm_id("relation", ref), tuple(parsed), kept))
    points.sort(key=lambda p: p.feature_id)
    ways.sort(key=lambda w: w.feature_id)
    relations.sort(key=lambda r: r.feature_id)
    return RawPlaces(dict(sorted(nodes.items())), tuple(points), tuple(ways), tuple(relations))


_POINT_KEYS = frozenset({"place", "aeroway", "amenity", "leisure", "landuse"})


def _is_point(tags: tuple[tuple[str, str], ...]) -> bool:
    return any(key in _POINT_KEYS for key, _ in tags)


def _load_manifest(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"version": MANIFEST_VERSION, "source": SOURCE, "requests": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"unsupported place manifest: {path}")
    if not isinstance(data.get("requests"), dict):
        raise ValueError(f"place manifest has no request table: {path}")
    return data
