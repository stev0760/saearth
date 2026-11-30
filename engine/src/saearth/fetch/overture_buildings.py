"""Overture Maps buildings for a bounding box, read straight from the public release
files, with a cache.

Overture publishes each monthly release as GeoParquet on public cloud storage
(https://docs.overturemaps.org/getting-data/cloud-sources/) and describes every file in
a STAC catalogue (https://stac.overturemaps.org/). A bounding box is read without
downloading the planet, in three narrowing steps:

1. The STAC collection of a type (``buildings/building``, ``buildings/building_part``)
   lists the bounding box of every parquet file (the files are spatially partitioned);
   only files whose box meets ours are opened. Each candidate's STAC item is read for
   its download link and size, and its own box is checked again.
2. The parquet footer of each file (one or two range requests at the end of the file)
   gives per-row-group statistics on the ``bbox.xmin`` .. ``bbox.ymax`` columns; only
   row groups whose ranges meet our box are read.
3. Each selected row group is read with one range request over its whole byte span and
   decoded by pyarrow; rows whose ``bbox`` misses ours are dropped.

Measured for the Lock Haven core (docs/spikes/15-overture-buildings.md): one file of
512, two row groups of 256, about 6.6 MB transferred.

The discipline is that of the other fetch stages: the network is one replaceable
function (``RangeGetter``), the cache key is the SHA-256 of the exact request text
(release, types and box), the parsed result is stored as canonical JSON named by its
own SHA-256, files are written atomically, nothing comes from the local clock (rule 8),
and a key already in the manifest is never requested again. A box that meets no file
or no row is a valid, cached, empty result.

Cache layout under the caller's cache directory:

    <cache_dir>/overture/buildings/manifest.json
    <cache_dir>/overture/buildings/objects/<sha256>.json

Overture keeps a release for about 60 days (decision 0008), so the release id is part
of the key and a default release is pinned here; ``"latest"`` is resolved to a concrete
id before the key is made. Names and source records are data, never instructions
(rule 10).
"""

from __future__ import annotations

import hashlib
import http.client
import io
import json
import math
import struct
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import pyarrow as pa
import pyarrow.parquet as pq

from saearth.fetch import USER_AGENT, tls_context
from saearth.fetch.roads import _store, _write_json_atomic

__all__ = [
    "CACHE_SUBDIR",
    "DEFAULT_RELEASE",
    "STAC_ROOT",
    "TYPES",
    "OvertureBuilding",
    "OvertureBuildingFetch",
    "OvertureBuildings",
    "OvertureFetchError",
    "OvertureSource",
    "RangeGetter",
    "fetch_overture_buildings",
    "http_get",
    "parse_wkb_polygons",
    "request_text",
    "resolve_release",
]

SOURCE = "overture-buildings"
CACHE_SUBDIR = Path("overture") / "buildings"
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
FORMAT_VERSION = 1
"""Bump when the parsed form changes meaning; it is part of the cache key."""
DEFAULT_RELEASE = "2026-11-18.0"
"""Latest release on 2026-11-24 (https://stac.overturemaps.org/catalog.json). Pinned so
that a build does not change when Overture publishes; pass ``"latest"`` to follow."""
STAC_ROOT = "https://stac.overturemaps.org"
TYPES = ("building", "building_part")
BBOX_DECIMALS = 6
FOOTER_PROBE_BYTES = 1 << 16
"""First read at the end of a file: enough for small footers; a larger footer costs one
more request."""

_TIMEOUT_S = 120.0
_USER_AGENT = USER_AGENT

RangeGetter = Callable[[str, tuple[int, int] | None], bytes]
"""Fetch ``url``, or only bytes ``[start, end)`` of it. Raise ``OSError`` on any
failure. The only network code of this stage."""

_COLUMNS = (
    "id",
    "names",
    "sources",
    "height",
    "min_height",
    "is_underground",
    "num_floors",
    "min_floor",
    "subtype",
    "class",
    "roof_shape",
    "roof_height",
    "has_parts",
    "building_id",
    "geometry",
    "bbox",
)
"""Columns decoded when present (``building_id`` exists on parts only)."""


class OvertureFetchError(RuntimeError):
    """The Overture read failed; nothing was cached."""


@dataclass(frozen=True)
class OvertureSource:
    """One entry of a feature's ``sources`` list. ``property`` is empty for the source
    of the whole feature and a JSON pointer (``/properties/height``) for one value."""

    dataset: str
    property: str
    record_id: str | None
    license: str | None
    confidence: float | None


@dataclass(frozen=True)
class OvertureBuilding:
    id: str
    """The GERS id as given (a UUID); ``saearth.model.ids.gers_id`` makes the stable ID."""
    kind: Literal["building", "part"]
    polygons: tuple[tuple[tuple[tuple[float, float], ...], ...], ...]
    """Polygons, each a tuple of rings (outer first), each ring of (lon, lat) with the
    closing point repeated as in WKB."""
    height: float | None
    min_height: float | None
    num_floors: int | None
    min_floor: int | None
    roof_shape: str | None
    roof_height: float | None
    building_class: str | None
    subtype: str | None
    name: str | None
    is_underground: bool
    has_parts: bool
    building_id: str | None
    """For parts: the GERS id of the building they belong to."""
    sources: tuple[OvertureSource, ...]

    def datasets(self) -> tuple[str, ...]:
        """Datasets the feature itself (its footprint) comes from, sorted."""
        own = {s.dataset for s in self.sources if not s.property}
        return tuple(sorted(own or {s.dataset for s in self.sources}))

    def property_dataset(self, name: str) -> str | None:
        """The dataset a property came from: a property-level source when there is one,
        else the feature's own source."""
        pointer = f"/properties/{name}"
        for s in self.sources:
            if s.property == pointer:
                return s.dataset
        own = self.datasets()
        return own[0] if own else None

    def osm_element(self) -> tuple[str, int] | None:
        """(``way`` / ``relation`` / ``node``, id) when the footprint comes from
        OpenStreetMap, read from a record id like ``w123@4``."""
        for s in self.sources:
            if s.property or s.dataset != "OpenStreetMap" or not s.record_id:
                continue
            ref = s.record_id.split("@", 1)[0]
            kind = {"w": "way", "r": "relation", "n": "node"}.get(ref[:1])
            if kind and ref[1:].isdigit() and int(ref[1:]) > 0:
                return kind, int(ref[1:])
        return None


@dataclass(frozen=True)
class OvertureBuildings:
    release: str
    bbox: tuple[float, float, float, float]
    """(south, west, north, east) as requested, rounded to ``BBOX_DECIMALS``."""
    buildings: tuple[OvertureBuilding, ...]
    """Buildings then parts, each sorted by id."""
    files: tuple[str, ...]
    """Release files that were opened (provenance)."""
    skipped: tuple[tuple[str, str], ...]
    """(id, why) for rows that could not be read."""


@dataclass(frozen=True)
class OvertureBuildingFetch:
    data: OvertureBuildings
    path: Path
    sha256: str
    release: str
    bytes_read: int
    """Bytes transferred when the entry was first fetched (0 is never cached)."""
    requests: int


def http_get(url: str, byte_range: tuple[int, int] | None = None) -> bytes:
    """The only network code: one HTTPS GET, optionally of a byte range."""
    headers = {"User-Agent": _USER_AGENT}
    if byte_range is not None:
        start, end = byte_range
        if not 0 <= start < end:
            raise ValueError(f"bad byte range {byte_range}")
        headers["Range"] = f"bytes={start}-{end - 1}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_S, context=tls_context()) as response:
            status = response.status
            data: bytes = response.read()
    except urllib.error.HTTPError as exc:
        raise OSError(f"HTTP {exc.code} {exc.reason} for {url}") from exc
    except urllib.error.URLError as exc:
        raise OSError(f"network unavailable: {exc.reason}") from exc
    except (http.client.HTTPException, TimeoutError) as exc:
        raise OSError(f"HTTP error: {exc!r}") from exc
    if byte_range is not None:
        if status != 206:
            raise OSError(f"server ignored the range request (HTTP {status}) for {url}")
        if len(data) != byte_range[1] - byte_range[0]:
            raise OSError(f"short range read: {len(data)} of {byte_range[1] - byte_range[0]}")
    return data


def resolve_release(release: str, get: RangeGetter = http_get) -> str:
    """A concrete release id; ``"latest"`` is looked up in the STAC root catalogue."""
    if release != "latest":
        return release
    doc = _json(get(f"{STAC_ROOT}/catalog.json", None), "STAC catalogue")
    latest = doc.get("latest")
    if not isinstance(latest, str) or not latest:
        raise OvertureFetchError("the STAC catalogue names no latest release")
    return latest


def request_text(
    release: str, south: float, west: float, north: float, east: float, types: Sequence[str]
) -> str:
    """The exact request (also the cache key's input)."""
    box = _round_box(south, west, north, east)
    return (
        f"saearth overture buildings v{FORMAT_VERSION}\n"
        f"release={release}\n"
        f"types={','.join(types)}\n"
        f"bbox={','.join(f'{v:.{BBOX_DECIMALS}f}' for v in box)}\n"
    )


def fetch_overture_buildings(
    cache_dir: Path,
    south: float,
    west: float,
    north: float,
    east: float,
    *,
    release: str = DEFAULT_RELEASE,
    get: RangeGetter = http_get,
    types: Sequence[str] = TYPES,
) -> OvertureBuildingFetch:
    """Make sure the buildings of the box are cached and return them parsed."""
    if not (-90.0 <= south < north <= 90.0):
        raise ValueError(f"bad latitude range: {south}..{north}")
    if not (-180.0 <= west < east <= 180.0):
        raise ValueError(f"bad longitude range: {west}..{east} (antimeridian not supported)")
    unknown = set(types) - set(TYPES)
    if unknown:
        raise ValueError(f"unknown Overture building types {sorted(unknown)}")
    release = resolve_release(release, get)
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    objects.mkdir(parents=True, exist_ok=True)
    manifest_path = root / MANIFEST_NAME
    manifest = _load_manifest(manifest_path)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]
    text = request_text(release, south, west, north, east, types)
    key = hashlib.sha256(text.encode("utf-8")).hexdigest()
    entry = entries.get(key)
    if entry is None or not _entry_valid(objects, entry):
        counter = _Counting(get)
        try:
            data = _read_box(counter, release, _round_box(south, west, north, east), types)
        except (OSError, ValueError, pa.ArrowException) as exc:
            raise OvertureFetchError(
                f"could not read Overture buildings (release {release}): {exc}"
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
    return OvertureBuildingFetch(
        _decode(path.read_bytes()),
        path,
        digest,
        release,
        read if isinstance(read, int) else 0,
        count if isinstance(count, int) else 0,
    )


# --------------------------------------------------------------------------------------
# Reading the release files
# --------------------------------------------------------------------------------------


class _Counting:
    def __init__(self, get: RangeGetter) -> None:
        self.get = get
        self.bytes = 0
        self.requests = 0

    def __call__(self, url: str, byte_range: tuple[int, int] | None) -> bytes:
        data = self.get(url, byte_range)
        self.bytes += len(data)
        self.requests += 1
        return data


class _SparseFile(io.RawIOBase):
    """A read-only remote file served from fetched spans; a read outside them is
    fetched as it stands. pyarrow reads the footer and row groups through it."""

    def __init__(self, url: str, size: int, get: RangeGetter) -> None:
        super().__init__()
        self.url = url
        self.size = size
        self.get = get
        self.pos = 0
        self.spans: list[tuple[int, bytes]] = []

    def prefetch(self, start: int, end: int) -> None:
        start, end = max(start, 0), min(end, self.size)
        if start < end and self._slice(start, end) is None:
            self.spans.append((start, self.get(self.url, (start, end))))

    def _slice(self, start: int, end: int) -> bytes | None:
        for s, data in self.spans:
            if s <= start and end <= s + len(data):
                return data[start - s : end - s]
        return None

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = 0) -> int:
        base = {0: 0, 1: self.pos, 2: self.size}[whence]
        self.pos = base + offset
        return self.pos

    def read(self, size: int | None = -1) -> bytes:
        if size is None or size < 0:
            size = self.size - self.pos
        end = min(self.pos + size, self.size)
        if end <= self.pos:
            return b""
        data = self._slice(self.pos, end)
        if data is None:
            self.prefetch(self.pos, end)
            data = self._slice(self.pos, end)
        assert data is not None
        self.pos = end
        return data

    def readinto(self, buffer: Any) -> int:
        data = self.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)


def _round_box(
    south: float, west: float, north: float, east: float
) -> tuple[float, float, float, float]:
    scale = 10**BBOX_DECIMALS
    return (
        math.floor(south * scale) / scale,
        math.floor(west * scale) / scale,
        math.ceil(north * scale) / scale,
        math.ceil(east * scale) / scale,
    )


def _meets(a: Sequence[float], west: float, south: float, east: float, north: float) -> bool:
    """``a`` is (xmin, ymin, xmax, ymax)."""
    return a[0] <= east and a[2] >= west and a[1] <= north and a[3] >= south


def _json(data: bytes, what: str) -> dict[str, Any]:
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{what} is not JSON: {exc}") from exc
    if not isinstance(doc, dict):
        raise ValueError(f"{what} is not a JSON object")
    return doc


def _candidate_files(
    get: RangeGetter, release: str, kind: str, box: tuple[float, float, float, float]
) -> list[tuple[str, int]]:
    """(https url, size) of the release files of one type whose box meets ours."""
    south, west, north, east = box
    url = f"{STAC_ROOT}/{release}/buildings/{kind}/collection.json"
    coll = _json(get(url, None), f"STAC collection {url}")
    items = [
        str(link["href"])
        for link in coll.get("links", [])
        if isinstance(link, dict) and link.get("rel") == "item" and "href" in link
    ]
    boxes = coll.get("extent", {}).get("spatial", {}).get("bbox", [])
    # The first box is the whole collection; the rest are the files in item order. When
    # the counts disagree the collection boxes cannot be trusted and every item is read.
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


def _row_groups(pf: pq.ParquetFile, box: tuple[float, float, float, float]) -> list[int]:
    south, west, north, east = box
    md = pf.metadata
    paths = {md.schema.column(i).path: i for i in range(md.num_columns)}
    cols = [paths.get(f"bbox.{k}") for k in ("xmin", "ymin", "xmax", "ymax")]
    keep: list[int] = []
    for g in range(md.num_row_groups):
        rg = md.row_group(g)
        lows: list[float] = []
        highs: list[float] = []
        for c in cols:
            stats = rg.column(c).statistics if c is not None else None
            if stats is None or not stats.has_min_max:
                lows.append(-math.inf)
                highs.append(math.inf)
            else:
                lows.append(float(stats.min))
                highs.append(float(stats.max))
        # Row bbox (xmin, ymin, xmax, ymax): some row meets ours only if the smallest
        # xmin <= east, the largest xmax >= west, and the same for y.
        if lows[0] <= east and highs[2] >= west and lows[1] <= north and highs[3] >= south:
            keep.append(g)
    return keep


def _group_span(pf: pq.ParquetFile, g: int) -> tuple[int, int]:
    rg = pf.metadata.row_group(g)
    starts: list[int] = []
    ends: list[int] = []
    for c in range(rg.num_columns):
        col = rg.column(c)
        start = col.data_page_offset
        if col.has_dictionary_page and col.dictionary_page_offset is not None:
            start = min(start, col.dictionary_page_offset)
        starts.append(start)
        ends.append(start + col.total_compressed_size)
    return min(starts), max(ends)


def _read_box(
    get: RangeGetter, release: str, box: tuple[float, float, float, float], types: Sequence[str]
) -> OvertureBuildings:
    south, west, north, east = box
    records: list[OvertureBuilding] = []
    skipped: list[tuple[str, str]] = []
    files: list[str] = []
    for kind in types:
        for url, size in _candidate_files(get, release, kind, box):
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
            names = set(pf.schema_arrow.names)
            columns = [c for c in _COLUMNS if c in names]
            for g in _row_groups(pf, box):
                remote.prefetch(*_group_span(pf, g))
                table = pf.read_row_group(g, columns=columns)
                for row in table.to_pylist():
                    bb = row.get("bbox") or {}
                    row_box = [bb.get(k, 0.0) for k in ("xmin", "ymin", "xmax", "ymax")]
                    if not _meets(row_box, west, south, east, north):
                        continue
                    rec, why = _record(row, "part" if kind == "building_part" else "building")
                    if rec is None:
                        skipped.append((str(row.get("id")), why))
                    else:
                        records.append(rec)
    records.sort(key=lambda r: (r.kind != "building", r.id))
    return OvertureBuildings(
        release, box, tuple(records), tuple(sorted(files)), tuple(sorted(skipped))
    )


# --------------------------------------------------------------------------------------
# Rows
# --------------------------------------------------------------------------------------


def parse_wkb_polygons(
    data: bytes,
) -> tuple[tuple[tuple[tuple[float, float], ...], ...], ...]:
    """Polygon or MultiPolygon WKB (2D, either byte order; ISO Z/M dimensions are read
    and the extra values dropped) to polygons of rings of (x, y)."""
    pos = 0

    def header() -> tuple[str, int, int]:
        nonlocal pos
        if len(data) < pos + 5:
            raise ValueError("truncated WKB")
        order = "<" if data[pos] == 1 else ">"
        (code,) = struct.unpack_from(order + "I", data, pos + 1)
        pos += 5
        dims = 2
        if code & 0x80000000 or code & 0x40000000:  # EWKB Z / M flags
            dims += bool(code & 0x80000000) + bool(code & 0x40000000)
            code &= 0x0FFFFFFF
        elif code >= 1000:
            dims += {1: 1, 2: 1, 3: 2}[code // 1000]
            code %= 1000
        return order, code, dims

    def polygon(order: str, dims: int) -> tuple[tuple[tuple[float, float], ...], ...]:
        nonlocal pos
        (n_rings,) = struct.unpack_from(order + "I", data, pos)
        pos += 4
        rings = []
        for _ in range(n_rings):
            (n_pts,) = struct.unpack_from(order + "I", data, pos)
            pos += 4
            values = struct.unpack_from(order + "d" * (n_pts * dims), data, pos)
            pos += 8 * n_pts * dims
            rings.append(tuple((values[i], values[i + 1]) for i in range(0, len(values), dims)))
        return tuple(rings)

    order, code, dims = header()
    if code == 3:
        return (polygon(order, dims),)
    if code == 6:
        (n_polys,) = struct.unpack_from(order + "I", data, pos)
        pos += 4
        out = []
        for _ in range(n_polys):
            sub_order, sub_code, sub_dims = header()
            if sub_code != 3:
                raise ValueError(f"MultiPolygon member of WKB type {sub_code}")
            out.append(polygon(sub_order, sub_dims))
        return tuple(out)
    raise ValueError(f"WKB geometry type {code} is not a polygon")


def _float(value: object) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None


def _int(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _record(
    row: Mapping[str, Any], kind: Literal["building", "part"]
) -> tuple[OvertureBuilding | None, str]:
    gid = row.get("id")
    if not isinstance(gid, str) or not gid.strip():
        return None, "no id"
    geom = row.get("geometry")
    if not isinstance(geom, bytes):
        return None, "no geometry"
    try:
        polygons = parse_wkb_polygons(geom)
    except (ValueError, struct.error, KeyError) as exc:
        return None, f"unreadable geometry: {exc}"
    names = row.get("names")
    sources = []
    for s in row.get("sources") or ():
        if isinstance(s, dict) and isinstance(s.get("dataset"), str):
            sources.append(
                OvertureSource(
                    dataset=s["dataset"],
                    property=_text(s.get("property")) or "",
                    record_id=_text(s.get("record_id")),
                    license=_text(s.get("license")),
                    confidence=_float(s.get("confidence")),
                )
            )
    return (
        OvertureBuilding(
            id=gid.strip().lower(),
            kind=kind,
            polygons=polygons,
            height=_float(row.get("height")),
            min_height=_float(row.get("min_height")),
            num_floors=_int(row.get("num_floors")),
            min_floor=_int(row.get("min_floor")),
            roof_shape=_text(row.get("roof_shape")),
            roof_height=_float(row.get("roof_height")),
            building_class=_text(row.get("class")),
            subtype=_text(row.get("subtype")),
            name=_text(names.get("primary")) if isinstance(names, dict) else None,
            is_underground=row.get("is_underground") is True,
            has_parts=row.get("has_parts") is True,
            building_id=_text(row.get("building_id")),
            sources=tuple(sources),
        ),
        "",
    )


# --------------------------------------------------------------------------------------
# Cache form
# --------------------------------------------------------------------------------------


def _encode(data: OvertureBuildings) -> bytes:
    doc = {
        "format": FORMAT_VERSION,
        "release": data.release,
        "bbox": list(data.bbox),
        "files": list(data.files),
        "skipped": [list(s) for s in data.skipped],
        "buildings": [
            {
                "id": b.id,
                "kind": b.kind,
                "polygons": [[[list(p) for p in ring] for ring in poly] for poly in b.polygons],
                "height": b.height,
                "min_height": b.min_height,
                "num_floors": b.num_floors,
                "min_floor": b.min_floor,
                "roof_shape": b.roof_shape,
                "roof_height": b.roof_height,
                "class": b.building_class,
                "subtype": b.subtype,
                "name": b.name,
                "is_underground": b.is_underground,
                "has_parts": b.has_parts,
                "building_id": b.building_id,
                "sources": [
                    [s.dataset, s.property, s.record_id, s.license, s.confidence] for s in b.sources
                ],
            }
            for b in data.buildings
        ],
    }
    return (json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _decode(blob: bytes) -> OvertureBuildings:
    doc = _json(blob, "cached Overture buildings")
    if doc.get("format") != FORMAT_VERSION:
        raise ValueError("unsupported cached Overture building format")

    def ring(points: Iterable[Sequence[float]]) -> tuple[tuple[float, float], ...]:
        return tuple((float(p[0]), float(p[1])) for p in points)

    buildings = tuple(
        OvertureBuilding(
            id=str(b["id"]),
            kind="part" if b["kind"] == "part" else "building",
            polygons=tuple(tuple(ring(r) for r in poly) for poly in b["polygons"]),
            height=b["height"],
            min_height=b["min_height"],
            num_floors=b["num_floors"],
            min_floor=b["min_floor"],
            roof_shape=b["roof_shape"],
            roof_height=b["roof_height"],
            building_class=b["class"],
            subtype=b["subtype"],
            name=b["name"],
            is_underground=bool(b["is_underground"]),
            has_parts=bool(b["has_parts"]),
            building_id=b["building_id"],
            sources=tuple(OvertureSource(*s) for s in b["sources"]),
        )
        for b in doc["buildings"]
    )
    s, w, n, e = (float(v) for v in doc["bbox"])
    return OvertureBuildings(
        str(doc["release"]),
        (s, w, n, e),
        buildings,
        tuple(str(f) for f in doc["files"]),
        tuple((str(a), str(b)) for a, b in doc["skipped"]),
    )


def _entry_valid(objects: Path, entry: dict[str, object]) -> bool:
    digest = entry.get("sha256")
    size = entry.get("bytes")
    if not isinstance(digest, str) or not isinstance(size, int):
        return False
    path = objects / f"{digest}.json"
    return path.is_file() and path.stat().st_size == size


def _load_manifest(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"version": MANIFEST_VERSION, "source": SOURCE, "requests": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"unsupported Overture building manifest: {path}")
    if not isinstance(data.get("requests"), dict):
        raise ValueError(f"Overture building manifest has no request table: {path}")
    return data
