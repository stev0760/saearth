"""Points of interest for a bounding box: shops, food, services, transport, with a cache.

Two sources, both read for the candidate scan of game services
(``saearth.generate.poi_candidates``):

- OpenStreetMap through Overpass (development source only, decision 0008): every
  ``shop=*``, and the ``amenity``, ``craft``, ``leisure``, ``tourism``, ``aeroway`` and
  ``healthcare`` values in ``OSM_VALUES``, as nodes, ways and relations. Ways and
  relations come back with their centre only (``out tags center``): a service spot needs
  a position and a building, and the building comes from the building stage.
- Overture Maps places (``places/place``), read straight from the public release files
  the way ``saearth.fetch.overture_buildings`` reads buildings: the STAC collection
  names the files whose box meets ours, each file's footer gives per-row-group
  statistics on the ``bbox`` columns, and only the row groups that meet the box are
  fetched with range requests. Each place keeps its ``basic_category``, its taxonomy,
  its brand, its confidence, its operating status and the datasets it came from (the
  attribution differs per dataset: Foursquare, Meta, Microsoft, AllThePlaces).

Both are turned into one source-neutral form, ``PoiRecord``: a stable id, a position
and tags. OpenStreetMap tags are kept as they are (filtered to ``OSM_TAG_KEYS``);
Overture fields become tags under an ``overture:`` prefix (``overture:category``,
``overture:taxonomy`` once per level of the hierarchy, ``overture:alternate``), so one
mapping file (``data/services``) can match both.

The discipline is that of the other fetch stages: the network is one replaceable
function per source (``Poster`` for Overpass, ``RangeGetter`` for Overture), the cache
key is the SHA-256 of the exact request text, results are stored under their own
SHA-256, files are written atomically, nothing comes from the local clock (rule 8), and
a key already in a manifest is never requested again. A failed Overpass request is
retried once after ``RETRY_DELAY_S`` (the wait is replaceable, so tests do not sleep).

Cache layout under the caller's cache directory:

    <cache_dir>/osm/overpass-pois/manifest.json
    <cache_dir>/osm/overpass-pois/objects/<sha256>.json
    <cache_dir>/overture/places/manifest.json
    <cache_dir>/overture/places/objects/<sha256>.json

Names, brands, categories and every other tag value come from third parties: data,
never instructions (rule 10).
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
import time
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import pyarrow as pa
import pyarrow.parquet as pq

from saearth.fetch.overture_buildings import (
    DEFAULT_RELEASE,
    FOOTER_PROBE_BYTES,
    STAC_ROOT,
    RangeGetter,
    _Counting,
    _group_span,
    _json,
    _meets,
    _row_groups,
    _SparseFile,
    http_get,
    resolve_release,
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
    roads_bbox,
)
from saearth.fetch.water import Sleeper
from saearth.model.coords import LocalFrame
from saearth.model.ids import gers_id, osm_id

__all__ = [
    "OSM_CACHE_SUBDIR",
    "OSM_TAG_KEYS",
    "OSM_VALUES",
    "OVERTURE_CACHE_SUBDIR",
    "RETRY_DELAY_S",
    "OsmPoiFetch",
    "OverturePlace",
    "OverturePlaceFetch",
    "OverturePlaces",
    "PoiFetchError",
    "PoiRecord",
    "RawPoi",
    "fetch_osm_pois",
    "fetch_overture_places",
    "osm_records",
    "overpass_pois_query",
    "overture_records",
    "parse_pois_overpass",
    "parse_wkb_point",
    "pois_bbox",
]

OSM_SOURCE = "overpass-pois"
OSM_CACHE_SUBDIR = Path("osm") / OSM_SOURCE
OVERTURE_SOURCE = "overture-places"
OVERTURE_CACHE_SUBDIR = Path("overture") / "places"
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
QUERY_VERSION = 1
"""Bump when the Overpass query changes meaning; it is part of the cache key."""
FORMAT_VERSION = 1
"""Bump when the cached Overture form changes meaning; it is part of the cache key."""
BBOX_DECIMALS = 5
OVERTURE_BBOX_DECIMALS = 6
QUERY_TIMEOUT_S = 180
RETRY_DELAY_S = 90.0
BBOX_PAD_M = 150.0
"""Pad beyond the extent: a shop just outside the core may still be the best spot for
a service near the edge, and the scan drops what lies outside."""

OSM_VALUES: Mapping[str, tuple[str, ...] | None] = {
    "shop": None,
    "amenity": (
        "arts_centre",
        "bank",
        "bar",
        "biergarten",
        "cafe",
        "car_rental",
        "car_wash",
        "casino",
        "cinema",
        "clinic",
        "community_centre",
        "doctors",
        "driving_school",
        "fast_food",
        "fire_station",
        "fuel",
        "gambling",
        "hospital",
        "ice_cream",
        "nightclub",
        "police",
        "pub",
        "restaurant",
        "stripclub",
        "theatre",
        "townhall",
    ),
    "craft": ("car_repair", "electronics_repair", "painter"),
    "leisure": (
        "adult_gaming_centre",
        "amusement_arcade",
        "bowling_alley",
        "dance",
        "fitness_centre",
        "marina",
        "slipway",
        "sports_centre",
    ),
    "tourism": ("guest_house", "hostel", "hotel", "motel"),
    "aeroway": ("aerodrome", "airstrip", "heliport"),
    "healthcare": ("clinic", "hospital"),
}
"""Tags fetched as nodes, ways and relations, by key; None is any value."""

OSM_TAG_KEYS = frozenset(
    {
        *OSM_VALUES,
        "name",
        "brand",
        "operator",
        "cuisine",
        "clothes",
        "sport",
        "emergency",
        "building",
        "access",
        "level",
        "location",
        "disused",
        "service:vehicle:body_repair",
        "service:vehicle:painting",
        "service:vehicle:tyres",
        "service:vehicle:car_repair",
        "service:vehicle:tuning",
        "fuel:diesel",
        "rooms",
        "stars",
    }
)
"""Tags kept from the Overpass answer; everything else is dropped on parse."""

_OVERTURE_COLUMNS = (
    "id",
    "geometry",
    "confidence",
    "names",
    "brand",
    "basic_category",
    "taxonomy",
    "operating_status",
    "sources",
    "bbox",
)
"""Columns decoded when present (schema of release 2026-11-18.0, read from the file)."""


class PoiFetchError(RuntimeError):
    """A point-of-interest request failed (after the retry); nothing was cached."""


# --------------------------------------------------------------------------------------
# Source-neutral form
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PoiRecord:
    """One point of interest from either source, in WGS84."""

    id: str
    """Stable feature id: ``osm:node/1`` (or way, relation) or ``gers:<uuid>``."""
    source: Literal["osm", "overture"]
    lat: float
    lon: float
    name: str | None
    tags: tuple[tuple[str, str], ...]
    """Sorted (key, value) pairs; a key may repeat (``overture:taxonomy``)."""
    confidence: float | None = None
    """Overture's confidence that the place exists (None for OpenStreetMap)."""
    datasets: tuple[str, ...] = ()
    """Datasets the record came from (attribution)."""
    osm_element: str | None = None
    """For OpenStreetMap ways and relations: the element id, to match a building that
    is itself the point of interest."""

    def tag(self, key: str) -> str | None:
        for k, v in self.tags:
            if k == key:
                return v
        return None

    def values(self, key: str) -> tuple[str, ...]:
        return tuple(v for k, v in self.tags if k == key)


# --------------------------------------------------------------------------------------
# OpenStreetMap
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RawPoi:
    feature_id: str
    kind: Literal["node", "way", "relation"]
    lat: float
    lon: float
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class OsmPoiFetch:
    pois: tuple[RawPoi, ...]
    path: Path
    sha256: str
    osm_base: str | None


def pois_bbox(
    frame: LocalFrame, extent: tuple[float, float], pad_m: float = BBOX_PAD_M
) -> tuple[float, float, float, float]:
    """WGS84 (south, west, north, east) covering the local square plus ``pad_m``."""
    return roads_bbox(frame, extent, pad_m)


def _alternation(values: tuple[str, ...]) -> str:
    return "^(" + "|".join(sorted(values)) + ")$"


def _osm_box(south: float, west: float, north: float, east: float) -> str:
    if not (-90.0 <= south < north <= 90.0):
        raise ValueError(f"bad latitude range: {south}..{north}")
    if not (-180.0 <= west < east <= 180.0):
        raise ValueError(f"bad longitude range: {west}..{east} (antimeridian not supported)")
    scale = 10**BBOX_DECIMALS
    s = math.floor(south * scale) / scale
    w = math.floor(west * scale) / scale
    n = math.ceil(north * scale) / scale
    e = math.ceil(east * scale) / scale
    return (
        f"{s:.{BBOX_DECIMALS}f},{w:.{BBOX_DECIMALS}f},{n:.{BBOX_DECIMALS}f},{e:.{BBOX_DECIMALS}f}"
    )


def overpass_pois_query(south: float, west: float, north: float, east: float) -> str:
    """The exact query text for a box (also the cache key's input)."""
    box = _osm_box(south, west, north, east)
    lines = [
        f"/* saearth pois v{QUERY_VERSION} */",
        f"[out:json][timeout:{QUERY_TIMEOUT_S}][bbox:{box}];",
        "(",
    ]
    for key in sorted(OSM_VALUES):
        values = OSM_VALUES[key]
        if values is None:
            lines.append(f'  nwr["{key}"];')
        else:
            lines.append(f'  nwr["{key}"~"{_alternation(values)}"];')
    lines.append('  nwr["leisure"="pitch"]["sport"~"basketball"];')
    lines += [");", "out tags center;"]
    return "\n".join(lines) + "\n"


def fetch_osm_pois(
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
    offline: bool = False,
) -> OsmPoiFetch:
    """Make sure the OpenStreetMap points of interest of the box are cached and return
    them parsed. With ``offline`` a missing cache entry raises ``PoiFetchError``
    instead of reaching the network."""
    root = cache_dir / OSM_CACHE_SUBDIR
    objects = root / "objects"
    manifest_path = root / MANIFEST_NAME
    manifest = _load_manifest(manifest_path, OSM_SOURCE)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]
    query = overpass_pois_query(south, west, north, east)
    key = request_key(query)
    entry = entries.get(key)
    if entry is None or not _entry_valid(objects, entry):
        if offline:
            raise PoiFetchError("OpenStreetMap points of interest for this box are not cached")
        objects.mkdir(parents=True, exist_ok=True)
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
            raise PoiFetchError(
                f"could not fetch OSM points of interest from {endpoint} after "
                f"{retries + 1} attempt(s): " + "; ".join(errors)
            )
        digest = _store(objects, data)
        entry = {"sha256": digest, "bytes": len(data), "osm_base": osm_base, "query": query}
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    base = entry.get("osm_base")
    return OsmPoiFetch(
        parse_pois_overpass(path.read_bytes()),
        path,
        digest,
        base if isinstance(base, str) else None,
    )


def parse_pois_overpass(data: bytes) -> tuple[RawPoi, ...]:
    """Overpass JSON (``out tags center``) to raw points, sorted by id; tags filtered to
    ``OSM_TAG_KEYS``. Elements without a position or without a kept tag other than the
    name are skipped."""
    doc = json.loads(data.decode("utf-8"))
    elements = doc.get("elements") if isinstance(doc, dict) else None
    if not isinstance(elements, list):
        raise ValueError("Overpass response has no element list")
    out: dict[str, RawPoi] = {}
    for el in elements:
        if not isinstance(el, dict):
            continue
        kind, ref = el.get("type"), el.get("id")
        if kind not in ("node", "way", "relation") or not isinstance(ref, int) or ref <= 0:
            continue
        tags = el.get("tags") or {}
        if not isinstance(tags, dict):
            continue
        kept = tuple(
            sorted(
                (str(k), str(v))
                for k, v in tags.items()
                if k in OSM_TAG_KEYS and isinstance(v, str) and v
            )
        )
        if not any(k in OSM_VALUES for k, _ in kept):
            continue
        if kind == "node":
            lat, lon = el.get("lat"), el.get("lon")
        else:
            centre = el.get("center")
            lat, lon = (
                (centre.get("lat"), centre.get("lon")) if isinstance(centre, dict) else (None, None)
            )
        if not isinstance(lat, int | float) or not isinstance(lon, int | float):
            continue
        fid = osm_id(str(kind), ref)
        out[fid] = RawPoi(fid, kind, float(lat), float(lon), kept)
    return tuple(out[k] for k in sorted(out))


def osm_records(pois: Sequence[RawPoi]) -> tuple[PoiRecord, ...]:
    """The source-neutral form of OpenStreetMap points, sorted by id."""
    out = [
        PoiRecord(
            id=p.feature_id,
            source="osm",
            lat=p.lat,
            lon=p.lon,
            name=p.tag_map().get("name"),
            tags=p.tags,
            datasets=("OpenStreetMap",),
            osm_element=p.feature_id if p.kind != "node" else None,
        )
        for p in pois
    ]
    return tuple(sorted(out, key=lambda r: r.id))


# --------------------------------------------------------------------------------------
# Overture places
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class OverturePlace:
    id: str
    """The GERS id as given (lower case)."""
    lon: float
    lat: float
    name: str | None
    brand: str | None
    basic_category: str | None
    taxonomy_primary: str | None
    hierarchy: tuple[str, ...]
    alternates: tuple[str, ...]
    confidence: float | None
    operating_status: str | None
    datasets: tuple[str, ...]


@dataclass(frozen=True)
class OverturePlaces:
    release: str
    bbox: tuple[float, float, float, float]
    """(south, west, north, east) as requested, rounded to ``OVERTURE_BBOX_DECIMALS``."""
    places: tuple[OverturePlace, ...]
    """Sorted by id."""
    files: tuple[str, ...]
    row_groups: int
    """Row groups read, over all files (provenance and cost)."""
    row_groups_total: int
    """Row groups in the files that were opened."""
    skipped: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class OverturePlaceFetch:
    data: OverturePlaces
    path: Path
    sha256: str
    release: str
    bytes_read: int
    requests: int


def overture_request_text(
    release: str, south: float, west: float, north: float, east: float
) -> str:
    """The exact request (also the cache key's input)."""
    box = _round_box(south, west, north, east)
    return (
        f"saearth overture places v{FORMAT_VERSION}\n"
        f"release={release}\n"
        f"bbox={','.join(f'{v:.{OVERTURE_BBOX_DECIMALS}f}' for v in box)}\n"
    )


def fetch_overture_places(
    cache_dir: Path,
    south: float,
    west: float,
    north: float,
    east: float,
    *,
    release: str = DEFAULT_RELEASE,
    get: RangeGetter = http_get,
    offline: bool = False,
) -> OverturePlaceFetch:
    """Make sure the Overture places of the box are cached and return them parsed. With
    ``offline`` a missing cache entry raises ``PoiFetchError`` instead of reaching the
    network (``"latest"`` cannot be resolved offline)."""
    if not (-90.0 <= south < north <= 90.0):
        raise ValueError(f"bad latitude range: {south}..{north}")
    if not (-180.0 <= west < east <= 180.0):
        raise ValueError(f"bad longitude range: {west}..{east} (antimeridian not supported)")
    if release == "latest" and offline:
        raise PoiFetchError("the latest Overture release cannot be looked up offline")
    release = resolve_release(release, get)
    root = cache_dir / OVERTURE_CACHE_SUBDIR
    objects = root / "objects"
    manifest_path = root / MANIFEST_NAME
    manifest = _load_manifest(manifest_path, OVERTURE_SOURCE)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]
    text = overture_request_text(release, south, west, north, east)
    key = hashlib.sha256(text.encode("utf-8")).hexdigest()
    entry = entries.get(key)
    if entry is None or not _entry_valid(objects, entry):
        if offline:
            raise PoiFetchError(f"Overture places (release {release}) for this box are not cached")
        objects.mkdir(parents=True, exist_ok=True)
        counter = _Counting(get)
        try:
            data = _read_places(counter, release, _round_box(south, west, north, east))
        except (OSError, ValueError, pa.ArrowException) as exc:
            raise PoiFetchError(
                f"could not read Overture places (release {release}): {exc}"
            ) from exc
        blob = _encode(data)
        digest = _store(objects, blob)
        entry = {
            "sha256": digest,
            "bytes": len(blob),
            "release": release,
            "request": text,
            "bytes_read": counter.bytes,
            "requests": counter.requests,
        }
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    read = entry.get("bytes_read")
    count = entry.get("requests")
    return OverturePlaceFetch(
        _decode(path.read_bytes()),
        path,
        digest,
        release,
        read if isinstance(read, int) else 0,
        count if isinstance(count, int) else 0,
    )


def overture_records(
    places: Sequence[OverturePlace], *, drop_closed: bool = True
) -> tuple[PoiRecord, ...]:
    """The source-neutral form of Overture places, sorted by id. Places whose operating
    status says they are closed are left out unless ``drop_closed`` is false."""
    out: list[PoiRecord] = []
    for p in places:
        if drop_closed and p.operating_status in ("permanently_closed", "closed"):
            continue
        tags: list[tuple[str, str]] = []
        if p.basic_category:
            tags.append(("overture:category", p.basic_category))
        if p.taxonomy_primary:
            tags.append(("overture:primary", p.taxonomy_primary))
        tags += [("overture:taxonomy", h) for h in p.hierarchy]
        tags += [("overture:alternate", a) for a in p.alternates]
        if p.brand:
            tags.append(("brand", p.brand))
        if p.name:
            tags.append(("name", p.name))
        out.append(
            PoiRecord(
                id=gers_id(p.id),
                source="overture",
                lat=p.lat,
                lon=p.lon,
                name=p.name,
                tags=tuple(sorted(set(tags))),
                confidence=p.confidence,
                datasets=p.datasets,
            )
        )
    return tuple(sorted(out, key=lambda r: r.id))


def parse_wkb_point(data: bytes) -> tuple[float, float]:
    """(x, y) of a Point WKB (2D, either byte order; ISO and EWKB Z/M read and dropped)."""
    if len(data) < 21:
        raise ValueError("truncated WKB point")
    order = "<" if data[0] == 1 else ">"
    (code,) = struct.unpack_from(order + "I", data, 1)
    if code & 0x80000000 or code & 0x40000000:
        code &= 0x0FFFFFFF
    elif code >= 1000:
        code %= 1000
    if code != 1:
        raise ValueError(f"WKB geometry type {code} is not a point")
    x, y = struct.unpack_from(order + "dd", data, 5)
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError("WKB point is not finite")
    return float(x), float(y)


def _round_box(
    south: float, west: float, north: float, east: float
) -> tuple[float, float, float, float]:
    scale = 10**OVERTURE_BBOX_DECIMALS
    return (
        math.floor(south * scale) / scale,
        math.floor(west * scale) / scale,
        math.ceil(north * scale) / scale,
        math.ceil(east * scale) / scale,
    )


def _candidate_files(
    get: RangeGetter, release: str, box: tuple[float, float, float, float]
) -> list[tuple[str, int]]:
    """(https url, size) of the place files whose box meets ours."""
    south, west, north, east = box
    url = f"{STAC_ROOT}/{release}/places/place/collection.json"
    coll = _json(get(url, None), f"STAC collection {url}")
    items = [
        str(link["href"])
        for link in coll.get("links", [])
        if isinstance(link, dict) and link.get("rel") == "item" and "href" in link
    ]
    boxes = coll.get("extent", {}).get("spatial", {}).get("bbox", [])
    file_boxes = boxes[1:] if len(boxes) == len(items) + 1 else [None] * len(items)
    out: list[tuple[str, int]] = []
    for href, fbox in zip(items, file_boxes, strict=True):
        if fbox is not None and not _meets(fbox, west, south, east, north):
            continue
        item = _json(get(href, None), f"STAC item {href}")
        ibox = item.get("bbox")
        if isinstance(ibox, list) and len(ibox) == 4 and not _meets(ibox, west, south, east, north):
            continue
        asset = item.get("assets", {}).get("aws", {})
        link, size = asset.get("href"), asset.get("file:size")
        if not isinstance(link, str) or not isinstance(size, int) or size < 12:
            raise ValueError(f"STAC item {href} has no usable aws asset")
        out.append((link, size))
    return sorted(out)


def _read_places(
    get: RangeGetter, release: str, box: tuple[float, float, float, float]
) -> OverturePlaces:
    south, west, north, east = box
    records: list[OverturePlace] = []
    skipped: list[tuple[str, str]] = []
    files: list[str] = []
    groups_read = 0
    groups_total = 0
    for url, size in _candidate_files(get, release, box):
        files.append(url)
        remote = _SparseFile(url, size, get)
        remote.prefetch(size - min(FOOTER_PROBE_BYTES, size), size)
        tail = remote._slice(size - 8, size) or b""
        if tail[4:] != b"PAR1":
            raise ValueError(f"{url} is not a parquet file")
        footer = struct.unpack("<I", tail[:4])[0]
        if footer + 8 > FOOTER_PROBE_BYTES:
            remote.prefetch(size - footer - 8, size)
        pf = pq.ParquetFile(remote, pre_buffer=False)
        groups_total += pf.metadata.num_row_groups
        names = set(pf.schema_arrow.names)
        columns = [c for c in _OVERTURE_COLUMNS if c in names]
        for g in _row_groups(pf, box):
            groups_read += 1
            remote.prefetch(*_group_span(pf, g))
            table = pf.read_row_group(g, columns=columns)
            for row in table.to_pylist():
                bb = row.get("bbox") or {}
                row_box = [bb.get(k, 0.0) for k in ("xmin", "ymin", "xmax", "ymax")]
                if not _meets(row_box, west, south, east, north):
                    continue
                rec, why = _place(row)
                if rec is None:
                    skipped.append((str(row.get("id")), why))
                else:
                    records.append(rec)
    records.sort(key=lambda r: r.id)
    return OverturePlaces(
        release,
        box,
        tuple(records),
        tuple(sorted(files)),
        groups_read,
        groups_total,
        tuple(sorted(skipped)),
    )


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _texts(value: object) -> tuple[str, ...]:
    if not isinstance(value, list | tuple):
        return ()
    return tuple(t for t in (_text(v) for v in value) if t is not None)


def _place(row: Mapping[str, Any]) -> tuple[OverturePlace | None, str]:
    gid = _text(row.get("id"))
    if gid is None:
        return None, "no id"
    geom = row.get("geometry")
    if not isinstance(geom, bytes):
        return None, "no geometry"
    try:
        lon, lat = parse_wkb_point(geom)
    except (ValueError, struct.error) as exc:
        return None, f"unreadable geometry: {exc}"
    names = row.get("names")
    brand = row.get("brand")
    brand_names = brand.get("names") if isinstance(brand, dict) else None
    taxonomy = row.get("taxonomy")
    tax = taxonomy if isinstance(taxonomy, dict) else {}
    conf = row.get("confidence")
    datasets = sorted(
        {
            str(s["dataset"])
            for s in row.get("sources") or ()
            if isinstance(s, dict) and isinstance(s.get("dataset"), str)
        }
    )
    return (
        OverturePlace(
            id=gid.lower(),
            lon=lon,
            lat=lat,
            name=_text(names.get("primary")) if isinstance(names, dict) else None,
            brand=_text(brand_names.get("primary")) if isinstance(brand_names, dict) else None,
            basic_category=_text(row.get("basic_category")),
            taxonomy_primary=_text(tax.get("primary")),
            hierarchy=_texts(tax.get("hierarchy")),
            alternates=_texts(tax.get("alternates")),
            confidence=float(conf)
            if isinstance(conf, int | float) and not isinstance(conf, bool) and math.isfinite(conf)
            else None,
            operating_status=_text(row.get("operating_status")),
            datasets=tuple(datasets),
        ),
        "",
    )


def _encode(data: OverturePlaces) -> bytes:
    doc = {
        "format": FORMAT_VERSION,
        "release": data.release,
        "bbox": list(data.bbox),
        "files": list(data.files),
        "row_groups": data.row_groups,
        "row_groups_total": data.row_groups_total,
        "skipped": [list(s) for s in data.skipped],
        "places": [
            {
                "id": p.id,
                "lon": p.lon,
                "lat": p.lat,
                "name": p.name,
                "brand": p.brand,
                "basic_category": p.basic_category,
                "taxonomy_primary": p.taxonomy_primary,
                "hierarchy": list(p.hierarchy),
                "alternates": list(p.alternates),
                "confidence": p.confidence,
                "operating_status": p.operating_status,
                "datasets": list(p.datasets),
            }
            for p in data.places
        ],
    }
    return (json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _decode(blob: bytes) -> OverturePlaces:
    doc = _json(blob, "cached Overture places")
    if doc.get("format") != FORMAT_VERSION:
        raise ValueError("unsupported cached Overture place format")
    places = tuple(
        OverturePlace(
            id=str(p["id"]),
            lon=float(p["lon"]),
            lat=float(p["lat"]),
            name=p["name"],
            brand=p["brand"],
            basic_category=p["basic_category"],
            taxonomy_primary=p["taxonomy_primary"],
            hierarchy=tuple(str(h) for h in p["hierarchy"]),
            alternates=tuple(str(a) for a in p["alternates"]),
            confidence=p["confidence"],
            operating_status=p["operating_status"],
            datasets=tuple(str(d) for d in p["datasets"]),
        )
        for p in doc["places"]
    )
    s, w, n, e = (float(v) for v in doc["bbox"])
    return OverturePlaces(
        str(doc["release"]),
        (s, w, n, e),
        places,
        tuple(str(f) for f in doc["files"]),
        int(doc["row_groups"]),
        int(doc["row_groups_total"]),
        tuple((str(a), str(b)) for a, b in doc["skipped"]),
    )


def _load_manifest(path: Path, source: str) -> dict[str, object]:
    if not path.is_file():
        return {"version": MANIFEST_VERSION, "source": source, "requests": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"unsupported {source} manifest: {path}")
    if not isinstance(data.get("requests"), dict):
        raise ValueError(f"{source} manifest has no request table: {path}")
    return data
