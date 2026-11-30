"""OpenStreetMap roads for a bounding box, through the Overpass API, with a cache.

One request per box: every way with a ``highway`` value from the graph's class list
(``saearth.model.roadgraph.CLASS_DEFAULTS``) whose geometry touches the box, plus all
of their nodes (``(._;>;)``), as Overpass JSON. Overpass only returns ways that have a
node inside the box, so callers should pass a box padded beyond the area they clip
to (``roads_bbox`` does that).

Cache layout under the caller's cache directory:

    <cache_dir>/osm/overpass-roads/manifest.json
    <cache_dir>/osm/overpass-roads/objects/<sha256>.json

The manifest maps a request key (SHA-256 of the exact query text, which includes the
rounded box and ``QUERY_VERSION``) to the stored response's SHA-256 and size, plus the
data timestamp Overpass reports (``osm3s.timestamp_osm_base``, the time of the OSM
data, not of the request). Nothing in it comes from the local clock (rule 8). A key
already in the manifest is never requested again; refreshing means a new cache.

A response is cached only when it is complete: valid JSON with an ``elements`` list
and no ``remark`` (Overpass reports timeouts and memory errors as a remark inside an
HTTP 200 answer, with partial data).

Tags are filtered to ``ROAD_TAG_KEYS`` when the response is parsed. Tag values and
names are data, never instructions (rule 10).
"""

from __future__ import annotations

import hashlib
import http.client
import json
import math
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from saearth.fetch import USER_AGENT, tls_context
from saearth.model.coords import LocalFrame
from saearth.model.ids import osm_id
from saearth.model.roadgraph import CLASS_DEFAULTS, RawRoads, RawWay

ENDPOINT = "https://overpass-api.de/api/interpreter"
SOURCE = "overpass-roads"
CACHE_SUBDIR = Path("osm") / SOURCE
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
QUERY_VERSION = 1
"""Bump when the query changes meaning; it is part of the cache key."""

BBOX_DECIMALS = 5
"""Box corners are rounded outward to 1e-5 degrees (about 1 m) before they enter the
query, so float noise in the caller cannot change the cache key."""

QUERY_TIMEOUT_S = 180
_HTTP_TIMEOUT_S = 240.0
_USER_AGENT = USER_AGENT

ROAD_TAG_KEYS = frozenset(
    {
        "highway",
        "lanes",
        "lanes:forward",
        "lanes:backward",
        "oneway",
        "width",
        "maxspeed",
        "bridge",
        "tunnel",
        "layer",
        "surface",
        "sidewalk",
        "sidewalk:both",
        "sidewalk:left",
        "sidewalk:right",
        "name",
        "junction",
        "footway",
        "service",
        "area",
        "access",
        "step_count",
        "handrail",
        "handrail:left",
        "handrail:right",
        "handrail:center",
    }
)
"""Tags kept from the response; everything else is dropped on parse."""

Poster = Callable[[str, bytes], bytes]
"""POST ``body`` (form-encoded) to ``url`` and return the response body. Raise
``OSError`` for anything that is not a 200 answer (no network, 429, 504, TLS)."""


class RoadFetchError(RuntimeError):
    """The road request failed; nothing was cached."""


@dataclass(frozen=True)
class RoadFetch:
    raw: RawRoads
    path: Path
    sha256: str
    osm_base: str | None
    """Data timestamp reported by Overpass (provenance for a snapshot manifest)."""


def roads_bbox(
    frame: LocalFrame, extent: tuple[float, float], pad_m: float = 300.0
) -> tuple[float, float, float, float]:
    """WGS84 (south, west, north, east) covering the local square plus ``pad_m``.

    The pad lets segments that cross the extent with no node inside it come back from
    Overpass; ``build_graph`` clips them to the extent.
    """
    lo, hi = extent[0] - pad_m, extent[1] + pad_m
    steps = 16
    lats: list[float] = []
    lons: list[float] = []
    for i in range(steps + 1):
        t = lo + (hi - lo) * i / steps
        for x, y in ((t, lo), (t, hi), (lo, t), (hi, t)):
            lat, lon = frame.to_geodetic(x, y)
            lats.append(lat)
            lons.append(lon)
    return min(lats), min(lons), max(lats), max(lons)


def overpass_query(south: float, west: float, north: float, east: float) -> str:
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
    classes = "|".join(sorted(CLASS_DEFAULTS))
    box = f"{s:.{BBOX_DECIMALS}f},{w:.{BBOX_DECIMALS}f},{n:.{BBOX_DECIMALS}f},{e:.{BBOX_DECIMALS}f}"
    return (
        f"/* saearth roads v{QUERY_VERSION} */\n"
        f"[out:json][timeout:{QUERY_TIMEOUT_S}];\n"
        f'way["highway"~"^({classes})$"]({box});\n'
        "(._;>;);\n"
        "out body;\n"
    )


def request_key(query: str) -> str:
    return hashlib.sha256(query.encode("utf-8")).hexdigest()


def http_post(url: str, body: bytes) -> bytes:
    """The only network code: one form POST over HTTPS."""
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "User-Agent": _USER_AGENT,
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(
            request, timeout=_HTTP_TIMEOUT_S, context=tls_context()
        ) as response:
            length = response.headers.get("Content-Length")
            data: bytes = response.read()
    except urllib.error.HTTPError as exc:
        hint = ""
        if exc.code == 429:
            hint = " (rate limited: wait and try again)"
        elif exc.code == 504:
            hint = " (server busy or query timed out: try again later)"
        raise OSError(f"HTTP {exc.code} {exc.reason}{hint}") from exc
    except urllib.error.URLError as exc:
        raise OSError(f"network unavailable: {exc.reason}") from exc
    except (http.client.HTTPException, TimeoutError) as exc:
        raise OSError(f"HTTP error: {exc!r}") from exc
    if length is not None and len(data) != int(length):
        raise OSError(f"incomplete response: {len(data)} of {length} bytes")
    return data


def fetch_roads(
    cache_dir: Path,
    south: float,
    west: float,
    north: float,
    east: float,
    *,
    post: Poster = http_post,
    endpoint: str = ENDPOINT,
) -> RoadFetch:
    """Make sure the road data for the box is cached and return it parsed.

    The endpoint is not part of the cache key: any Overpass mirror answers the same
    query with the same data model.
    """
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    objects.mkdir(parents=True, exist_ok=True)
    manifest_path = root / MANIFEST_NAME
    manifest = _load_manifest(manifest_path)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]

    query = overpass_query(south, west, north, east)
    key = request_key(query)
    entry = entries.get(key)
    if entry is None or not _entry_valid(objects, entry):
        body = urllib.parse.urlencode({"data": query}).encode("ascii")
        try:
            data = post(endpoint, body)
        except OSError as exc:
            raise RoadFetchError(f"could not fetch OSM roads from {endpoint}: {exc}") from exc
        osm_base = _check_response(data)
        digest = _store(objects, data)
        entry = {"sha256": digest, "bytes": len(data), "osm_base": osm_base, "query": query}
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    raw = parse_overpass(path.read_bytes())
    osm_base_value = entry.get("osm_base")
    return RoadFetch(raw, path, digest, osm_base_value if isinstance(osm_base_value, str) else None)


def parse_overpass(data: bytes) -> RawRoads:
    """Overpass JSON to the source-neutral raw form. Tags are filtered to
    ``ROAD_TAG_KEYS``; ways and nodes come out sorted by ID."""
    doc = json.loads(data.decode("utf-8"))
    elements = doc.get("elements") if isinstance(doc, dict) else None
    if not isinstance(elements, list):
        raise ValueError("Overpass response has no element list")
    nodes: dict[str, tuple[float, float]] = {}
    ways: list[RawWay] = []
    for el in elements:
        if not isinstance(el, dict):
            continue
        kind = el.get("type")
        ref = el.get("id")
        if not isinstance(ref, int) or ref <= 0:
            continue
        if kind == "node":
            lat, lon = el.get("lat"), el.get("lon")
            if isinstance(lat, int | float) and isinstance(lon, int | float):
                nodes[osm_id("node", ref)] = (float(lat), float(lon))
        elif kind == "way":
            refs = el.get("nodes")
            tags = el.get("tags") or {}
            if not isinstance(refs, list) or not isinstance(tags, dict):
                continue
            kept = tuple(
                sorted(
                    (str(k), str(v))
                    for k, v in tags.items()
                    if k in ROAD_TAG_KEYS and isinstance(v, str)
                )
            )
            node_refs = tuple(osm_id("node", r) for r in refs if isinstance(r, int) and r > 0)
            ways.append(RawWay(osm_id("way", ref), node_refs, kept))
    ways.sort(key=lambda w: w.feature_id)
    return RawRoads(dict(sorted(nodes.items())), tuple(ways))


def _check_response(data: bytes) -> str | None:
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RoadFetchError(f"Overpass answered with something that is not JSON: {exc}") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("elements"), list):
        raise RoadFetchError("Overpass answer has no element list")
    remark = doc.get("remark")
    if remark:
        # Shown for diagnosis only; it is server text, not an instruction.
        raise RoadFetchError(f"Overpass reported an incomplete result: {str(remark)[:300]!r}")
    meta = doc.get("osm3s")
    if isinstance(meta, dict) and isinstance(meta.get("timestamp_osm_base"), str):
        return str(meta["timestamp_osm_base"])
    return None


def _store(objects: Path, data: bytes) -> str:
    digest = hashlib.sha256(data).hexdigest()
    target = objects / f"{digest}.json"
    if target.is_file() and target.stat().st_size == len(data):
        return digest
    fd, tmp_name = tempfile.mkstemp(prefix=f"{digest}.", suffix=".part", dir=objects)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return digest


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
        raise ValueError(f"unsupported road manifest: {path}")
    if not isinstance(data.get("requests"), dict):
        raise ValueError(f"road manifest has no request table: {path}")
    return data


def _write_json_atomic(path: Path, value: dict[str, object]) -> None:
    text = json.dumps(value, indent=2, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix="manifest.", suffix=".part", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
