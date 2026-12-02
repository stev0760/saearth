"""Any Overture Maps feature type for a bounding box, read from the public release files,
with a cache: the general form of ``overture_buildings`` and the places reader.

Overture publishes its themes as GeoParquet, spatially partitioned and described by a
STAC catalogue (https://stac.overturemaps.org). The box read is the one of
``saearth.fetch.overture_buildings`` (STAC collection boxes pick the files, parquet
footer statistics pick the row groups, each selected row group is one range request),
for any ``theme/type``:

    transportation/segment, transportation/connector,
    base/land, base/land_use, base/land_cover, base/water, base/infrastructure,
    divisions/division_area, places/place, buildings/building, ...

Rows are kept as plain JSON (the selected columns; ``geometry`` as base64 WKB; parquet
maps such as ``source_tags`` as objects), sorted by ``id``. The discipline is that of the
other stages: one replaceable range GET, a cache key from the exact request text (release,
type, columns, box), content-addressed canonical JSON, atomic writes, no clock (rule 8).
Tag values and names are data, never instructions (rule 10).

Which layers the engine takes from here, and which stay on OpenStreetMap through
Overpass, is decision 0014 (``docs/decisions/0014-overture-as-main-source.md``).

Cache layout:

    <cache_dir>/overture/<theme>-<type>/manifest.json
    <cache_dir>/overture/<theme>-<type>/objects/<sha256>.json
"""

from __future__ import annotations

import base64
import hashlib
import json
import struct
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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
    _round_box,
    _row_groups,
    _SparseFile,
    http_get,
    resolve_release,
)
from saearth.fetch.roads import _store, _write_json_atomic

__all__ = [
    "COLUMNS",
    "OvertureRows",
    "OvertureRowsFetch",
    "OvertureTypeError",
    "fetch_overture",
    "request_text",
]

FORMAT_VERSION = 1
MANIFEST_VERSION = 1

COLUMNS: dict[str, tuple[str, ...]] = {
    "transportation/segment": (
        "id",
        "subtype",
        "class",
        "subclass",
        "names",
        "connectors",
        "road_surface",
        "road_flags",
        "rail_flags",
        "width_rules",
        "level_rules",
        "access_restrictions",
        "speed_limits",
        "prohibited_transitions",
        "sources",
        "geometry",
        "bbox",
    ),
    "transportation/connector": ("id", "sources", "geometry", "bbox"),
    "base/land": ("id", "subtype", "class", "names", "source_tags", "sources", "geometry", "bbox"),
    "base/land_use": (
        "id",
        "subtype",
        "class",
        "names",
        "source_tags",
        "sources",
        "geometry",
        "bbox",
    ),
    "base/land_cover": ("id", "subtype", "cartography", "sources", "geometry", "bbox"),
    "base/water": (
        "id",
        "subtype",
        "class",
        "names",
        "source_tags",
        "is_intermittent",
        "sources",
        "geometry",
        "bbox",
    ),
    "base/infrastructure": (
        "id",
        "subtype",
        "class",
        "names",
        "source_tags",
        "height",
        "sources",
        "geometry",
        "bbox",
    ),
    "divisions/division": (
        "id",
        "subtype",
        "class",
        "names",
        "local_type",
        "population",
        "sources",
        "geometry",
        "bbox",
    ),
    "divisions/division_area": (
        "id",
        "subtype",
        "class",
        "admin_level",
        "names",
        "division_id",
        "country",
        "region",
        "sources",
        "geometry",
        "bbox",
    ),
}
"""Columns read per type (only those the file has); ``names`` keeps only ``primary``."""


class OvertureTypeError(RuntimeError):
    """The Overture read failed; nothing was cached."""


@dataclass(frozen=True)
class OvertureRows:
    release: str
    kind: str
    """``theme/type``."""
    bbox: tuple[float, float, float, float]
    rows: tuple[dict[str, Any], ...]
    files: tuple[str, ...]


@dataclass(frozen=True)
class OvertureRowsFetch:
    data: OvertureRows
    path: Path
    sha256: str
    bytes_read: int
    requests: int


def request_text(
    release: str, kind: str, south: float, west: float, north: float, east: float
) -> str:
    box = _round_box(south, west, north, east)
    return (
        f"saearth overture rows v{FORMAT_VERSION}\nrelease={release}\ntype={kind}\n"
        f"columns={','.join(COLUMNS[kind])}\nbbox={','.join(f'{v:.6f}' for v in box)}\n"
    )


def fetch_overture(
    cache_dir: Path,
    kind: str,
    south: float,
    west: float,
    north: float,
    east: float,
    *,
    release: str = DEFAULT_RELEASE,
    get: RangeGetter = http_get,
    offline: bool = False,
) -> OvertureRowsFetch:
    """Make sure the rows of one type in the box are cached and return them."""
    if kind not in COLUMNS:
        raise ValueError(f"unknown Overture type {kind!r} (known: {sorted(COLUMNS)})")
    if not (-90.0 <= south < north <= 90.0) or not (-180.0 <= west < east <= 180.0):
        raise ValueError("bad box")
    release = resolve_release(release, get)
    root = cache_dir / "overture" / kind.replace("/", "-")
    objects = root / "objects"
    manifest_path = root / "manifest.json"
    manifest = _load_manifest(manifest_path, kind)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]
    text = request_text(release, kind, south, west, north, east)
    key = hashlib.sha256(text.encode("utf-8")).hexdigest()
    entry = entries.get(key)
    if entry is None or not _valid(objects, entry):
        if offline:
            raise OvertureTypeError(f"Overture {kind} is not cached for this box (offline)")
        counter = _Counting(get)
        try:
            data = _read(counter, release, kind, _round_box(south, west, north, east))
        except (OSError, ValueError, pa.ArrowException) as exc:
            raise OvertureTypeError(f"could not read Overture {kind} ({release}): {exc}") from exc
        blob = _encode(data)
        objects.mkdir(parents=True, exist_ok=True)
        digest = _store(objects, blob)
        entry = {
            "sha256": digest,
            "bytes": len(blob),
            "request": text,
            "bytes_read": counter.bytes,
            "requests": counter.requests,
        }
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    read, count = entry.get("bytes_read"), entry.get("requests")
    return OvertureRowsFetch(
        _decode(path.read_bytes()),
        path,
        digest,
        read if isinstance(read, int) else 0,
        count if isinstance(count, int) else 0,
    )


def cached_answer(
    cache_dir: Path,
    kind: str,
    south: float,
    west: float,
    north: float,
    east: float,
    *,
    release: str = DEFAULT_RELEASE,
) -> tuple[Path, str] | None:
    """(file, sha256) of the cached rows of one request, read from the manifest only
    (the rows are not decoded), or None when they are not cached. ``release`` must be a
    concrete release id."""
    root = cache_dir / "overture" / kind.replace("/", "-")
    entries: dict[str, dict[str, object]] = _load_manifest(root / "manifest.json", kind)["requests"]  # type: ignore[assignment]
    text = request_text(release, kind, south, west, north, east)
    entry = entries.get(hashlib.sha256(text.encode("utf-8")).hexdigest())
    if entry is None or not _valid(root / "objects", entry):
        return None
    digest = str(entry["sha256"])
    return root / "objects" / f"{digest}.json", digest


def _candidate_files(
    get: RangeGetter, release: str, kind: str, box: tuple[float, float, float, float]
) -> list[tuple[str, int]]:
    south, west, north, east = box
    url = f"{STAC_ROOT}/{release}/{kind}/collection.json"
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


def _plain(value: Any) -> Any:
    """A parquet value as plain JSON (bytes as base64, maps as objects)."""
    if isinstance(value, bytes):
        return base64.b64encode(value).decode("ascii")
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        if value and all(isinstance(v, tuple) and len(v) == 2 for v in value):
            return {str(k): _plain(v) for k, v in value}  # a parquet map
        return [_plain(v) for v in value]
    if isinstance(value, tuple):
        return [_plain(v) for v in value]
    return value


def _read(
    get: RangeGetter, release: str, kind: str, box: tuple[float, float, float, float]
) -> OvertureRows:
    south, west, north, east = box
    rows: list[dict[str, Any]] = []
    files: list[str] = []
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
        columns = [c for c in COLUMNS[kind] if c in names]
        for g in _row_groups(pf, box):
            remote.prefetch(*_group_span(pf, g))
            table = pf.read_row_group(g, columns=columns)
            for row in table.to_pylist():
                bb = row.get("bbox") or {}
                if not _meets(
                    [bb.get(k, 0.0) for k in ("xmin", "ymin", "xmax", "ymax")],
                    west,
                    south,
                    east,
                    north,
                ):
                    continue
                if isinstance(row.get("names"), dict):
                    row["names"] = {"primary": row["names"].get("primary")}
                rows.append({k: _plain(v) for k, v in row.items()})
    rows.sort(key=lambda r: str(r.get("id")))
    return OvertureRows(release, kind, box, tuple(rows), tuple(sorted(files)))


def _encode(data: OvertureRows) -> bytes:
    doc = {
        "format": FORMAT_VERSION,
        "release": data.release,
        "type": data.kind,
        "bbox": list(data.bbox),
        "files": list(data.files),
        "rows": list(data.rows),
    }
    return (
        json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
    ).encode("utf-8")


def _decode(blob: bytes) -> OvertureRows:
    doc = json.loads(blob.decode("utf-8"))
    if doc.get("format") != FORMAT_VERSION:
        raise ValueError("unsupported Overture rows cache entry")
    s, w, n, e = doc["bbox"]
    return OvertureRows(
        doc["release"], doc["type"], (s, w, n, e), tuple(doc["rows"]), tuple(doc["files"])
    )


def _valid(objects: Path, entry: dict[str, object]) -> bool:
    digest, size = entry.get("sha256"), entry.get("bytes")
    if not isinstance(digest, str) or not isinstance(size, int):
        return False
    path = objects / f"{digest}.json"
    return path.is_file() and path.stat().st_size == size


def _load_manifest(path: Path, kind: str) -> dict[str, object]:
    if not path.is_file():
        return {"version": MANIFEST_VERSION, "source": f"overture-{kind}", "requests": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"unsupported Overture manifest: {path}")
    if not isinstance(data.get("requests"), dict):
        raise ValueError(f"Overture manifest has no request table: {path}")
    return data


def wkb_geometry(row: dict[str, Any]) -> bytes:
    """The row's geometry as WKB bytes."""
    return base64.b64decode(str(row["geometry"]))


def osm_record(row: dict[str, Any]) -> str | None:
    """``osm:way/123`` (or node, relation) when the feature comes from OpenStreetMap,
    from a record id like ``w123@4``; the engine's id for the same OSM element."""
    for s in row.get("sources") or ():
        if not isinstance(s, dict) or s.get("property") or s.get("dataset") != "OpenStreetMap":
            continue
        ref = str(s.get("record_id") or "").split("@", 1)[0]
        kind = {"w": "way", "r": "relation", "n": "node"}.get(ref[:1])
        if kind and ref[1:].isdigit():
            return f"osm:{kind}/{int(ref[1:])}"
    return None


def datasets(rows: Sequence[dict[str, Any]]) -> dict[str, int]:
    """How many rows each source dataset gave (provenance and credits)."""
    out: dict[str, int] = {}
    for row in rows:
        own = sorted(
            {
                str(s.get("dataset"))
                for s in row.get("sources") or ()
                if isinstance(s, dict) and not s.get("property")
            }
        )
        for d in own or ["(none)"]:
            out[d] = out.get(d, 0) + 1
    return dict(sorted(out.items()))
