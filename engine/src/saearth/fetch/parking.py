"""OpenStreetMap places where vehicles stand, through Overpass, with a cache.

The parked-vehicle stage (``saearth.generate.parking``) needs more than the props fetch
brings (that one already has ``amenity=parking`` areas, and the roads fetch has
driveways and parking aisles as ``service=*`` on service roads). One request per box,
for:

- airfields: every ``aeroway=*`` node, way and multipolygon relation (aerodrome,
  runway, taxiway, apron, hangar, helipad, ...), with ``width``, ``length``,
  ``surface`` and ``ref``;
- parking detail: ``amenity=parking_space`` nodes and areas, and every road way that
  carries a ``parking:*`` tag (kerbside parking lanes; only those tags are kept);
- water: ``leisure=marina|slipway`` nodes and areas, ``man_made=pier|breakwater``
  lines and areas, ``waterway=boatyard``;
- land use with vehicles of their own: ``landuse=farmyard``, ``man_made=works``;
- services: ``amenity=police|fire_station|hospital|car_rental``,
  ``emergency=ambulance_station``, ``shop=car|car_repair`` as nodes or areas.

The discipline is ``saearth.fetch.props``, whose helpers this module reuses: the cache
key is the SHA-256 of the exact query text, a response is cached only when complete
(valid JSON, no ``remark``), files are written atomically, nothing comes from the local
clock (rule 8), the network call is one replaceable function, and a failed request is
retried once after ``RETRY_DELAY_S`` (the wait is replaceable too, so tests do not
sleep). A key already in the manifest is never requested again.

Cache layout under the caller's cache directory:

    <cache_dir>/osm/overpass-parking/manifest.json
    <cache_dir>/osm/overpass-parking/objects/<sha256>.json

The parsed form is the props fetch's ``RawProps``. Tags are filtered to
``SITE_TAG_KEYS`` plus any ``parking:*`` key. Names and every other tag value are
data, never instructions (rule 10). Overpass is a development source only (decision
0008).
"""

from __future__ import annotations

import json
import math
import time
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from saearth.fetch.props import (
    RawPropNode,
    RawPropRelation,
    RawProps,
    RawPropWay,
    props_bbox,
)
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
)
from saearth.fetch.water import RawMember, Sleeper
from saearth.model.coords import LocalFrame
from saearth.model.ids import osm_id

__all__ = [
    "CACHE_SUBDIR",
    "RETRY_DELAY_S",
    "SITE_TAG_KEYS",
    "SITE_VALUES",
    "SiteFetch",
    "SiteFetchError",
    "fetch_sites",
    "is_site",
    "keep_tag",
    "overpass_sites_query",
    "parse_sites_overpass",
    "sites_bbox",
]

SOURCE = "overpass-parking"
CACHE_SUBDIR = Path("osm") / SOURCE
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
QUERY_VERSION = 1
"""Bump when the query changes meaning; it is part of the cache key."""
BBOX_DECIMALS = 5
QUERY_TIMEOUT_S = 180
RETRY_DELAY_S = 90.0
BBOX_PAD_M = 300.0
"""Pad beyond the extent: an airfield or marina that crosses the edge stays whole."""

SITE_VALUES: Mapping[str, tuple[str, ...] | None] = {
    "aeroway": None,
    "amenity": ("car_rental", "fire_station", "hospital", "parking_space", "police"),
    "emergency": ("ambulance_station",),
    "landuse": ("farmyard",),
    "leisure": ("marina", "slipway"),
    "man_made": ("breakwater", "pier", "works"),
    "shop": ("car", "car_repair"),
    "waterway": ("boatyard",),
}
"""Tags fetched as nodes, ways and multipolygon relations, by key; None is any value."""

SITE_TAG_KEYS = frozenset(
    {
        *SITE_VALUES,
        "access",
        "area",
        "building",
        "capacity",
        "covered",
        "highway",
        "icao",
        "layer",
        "length",
        "location",
        "name",
        "operator",
        "orientation",
        "parking",
        "ref",
        "service",
        "surface",
        "type",
        "width",
    }
)
"""Tags kept from the response, plus every ``parking:*`` key (``keep_tag``)."""


def keep_tag(key: str) -> bool:
    return key in SITE_TAG_KEYS or key.startswith("parking:")


def is_site(tags: Mapping[str, str]) -> bool:
    """True when the tags name one of the fetched site kinds (not just kerb tags)."""
    for key, values in SITE_VALUES.items():
        value = tags.get(key)
        if value is not None and (values is None or value in values):
            return True
    return False


class SiteFetchError(RuntimeError):
    """The site request failed (after the retry); nothing was cached."""


@dataclass(frozen=True)
class SiteFetch:
    raw: RawProps
    path: Path
    sha256: str
    osm_base: str | None
    """Data timestamp reported by Overpass (provenance for a snapshot manifest)."""


def sites_bbox(
    frame: LocalFrame, extent: tuple[float, float], pad_m: float = BBOX_PAD_M
) -> tuple[float, float, float, float]:
    """WGS84 (south, west, north, east) covering the local square plus ``pad_m``."""
    return props_bbox(frame, extent, pad_m)


def _selector(key: str, values: tuple[str, ...] | None) -> str:
    if values is None:
        return f'["{key}"]'
    if len(values) == 1:
        return f'["{key}"="{values[0]}"]'
    return f'["{key}"~"^(' + "|".join(sorted(values)) + ')$"]'


def overpass_sites_query(south: float, west: float, north: float, east: float) -> str:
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
    lines = [
        f"/* saearth parking v{QUERY_VERSION} */",
        f"[out:json][timeout:{QUERY_TIMEOUT_S}][bbox:{box}];",
        "(",
    ]
    for key in sorted(SITE_VALUES):
        sel = _selector(key, SITE_VALUES[key])
        lines.append(f"  node{sel};")
        lines.append(f"  way{sel};")
        lines.append(f'  relation{sel}["type"="multipolygon"];')
    lines.append('  way["highway"][~"^parking:"~"."];')
    lines += [");", "(._;>;);", "out body;"]
    return "\n".join(lines) + "\n"


def fetch_sites(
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
) -> SiteFetch:
    """Make sure the site data for the box is cached and return it parsed.

    The endpoint is not part of the cache key: any Overpass mirror answers the same
    query with the same data model.
    """
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    objects.mkdir(parents=True, exist_ok=True)
    manifest_path = root / MANIFEST_NAME
    manifest = _load_manifest(manifest_path)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]

    query = overpass_sites_query(south, west, north, east)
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
            raise SiteFetchError(
                f"could not fetch OSM vehicle sites from {endpoint} after {retries + 1} "
                "attempt(s): " + "; ".join(errors)
            )
        digest = _store(objects, data)
        entry = {"sha256": digest, "bytes": len(data), "osm_base": osm_base, "query": query}
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    base = entry.get("osm_base")
    return SiteFetch(
        parse_sites_overpass(path.read_bytes()),
        path,
        digest,
        base if isinstance(base, str) else None,
    )


def parse_sites_overpass(data: bytes) -> RawProps:
    """Overpass JSON to the source-neutral raw form; tags filtered by ``keep_tag``.
    Tagged nodes that name a site (``is_site``) also become points."""
    doc = json.loads(data.decode("utf-8"))
    elements = doc.get("elements") if isinstance(doc, dict) else None
    if not isinstance(elements, list):
        raise ValueError("Overpass response has no element list")
    nodes: dict[str, tuple[float, float]] = {}
    points: list[RawPropNode] = []
    ways: list[RawPropWay] = []
    relations: list[RawPropRelation] = []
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
                (str(k), str(v)) for k, v in tags.items() if keep_tag(str(k)) and isinstance(v, str)
            )
        )
        if kind == "node":
            lat, lon = el.get("lat"), el.get("lon")
            if isinstance(lat, int | float) and isinstance(lon, int | float):
                fid = osm_id("node", ref)
                nodes[fid] = (float(lat), float(lon))
                if is_site(dict(kept)):
                    points.append(RawPropNode(fid, float(lat), float(lon), kept))
        elif kind == "way":
            refs = el.get("nodes")
            if isinstance(refs, list):
                node_refs = tuple(osm_id("node", r) for r in refs if isinstance(r, int) and r > 0)
                ways.append(RawPropWay(osm_id("way", ref), node_refs, kept))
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
            relations.append(RawPropRelation(osm_id("relation", ref), tuple(parsed), kept))
    points.sort(key=lambda p: p.feature_id)
    ways.sort(key=lambda w: w.feature_id)
    relations.sort(key=lambda r: r.feature_id)
    return RawProps(dict(sorted(nodes.items())), tuple(points), tuple(ways), tuple(relations))


def _load_manifest(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"version": MANIFEST_VERSION, "source": SOURCE, "requests": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"unsupported site manifest: {path}")
    if not isinstance(data.get("requests"), dict):
        raise ValueError(f"site manifest has no request table: {path}")
    return data
