"""OpenStreetMap lines that can pass under a bridge but are not roads, with a cache.

One Overpass request per box, for:

- railways: ``railway=rail|light_rail|subway|tram|narrow_gauge|funicular|monorail|
  preserved|disused|abandoned`` (an abandoned line still runs under its bridge);
- minor waterways the water stage does not load: ``waterway=ditch|drain`` (rivers,
  streams and canals come from ``saearth.fetch.water``).

Lines only: no relations, no areas. ``bridge``, ``tunnel`` and ``layer`` are kept so a
railway that is itself on a bridge or in a tunnel is not taken as passing beneath a
road bridge. The cache follows ``saearth.fetch.water`` exactly (cache key = SHA-256 of
the query text, complete responses only, atomic writes, no clock, one replaceable
network function, one retry with a replaceable wait), in its own cache folder so the
water cache stays valid. Tag values and names are data, never instructions (rule 10).
"""

from __future__ import annotations

import json
import math
import time
import urllib.parse
from collections.abc import Callable, Mapping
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
)
from saearth.model.ids import osm_id

SOURCE = "overpass-lines"
CACHE_SUBDIR = Path("osm") / SOURCE
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
QUERY_VERSION = 1
BBOX_DECIMALS = 5
QUERY_TIMEOUT_S = 180
RETRY_DELAY_S = 60.0

RAILWAY_VALUES = (
    "abandoned",
    "disused",
    "funicular",
    "light_rail",
    "monorail",
    "narrow_gauge",
    "preserved",
    "rail",
    "subway",
    "tram",
)
WATERWAY_VALUES = ("ditch", "drain")

LINE_TAG_KEYS = frozenset(
    {"railway", "waterway", "bridge", "tunnel", "layer", "name", "usage", "service", "covered"}
)
"""Tags kept from the response; everything else is dropped on parse."""

Sleeper = Callable[[float], None]


class LineFetchError(RuntimeError):
    """The request failed (after the retry), or fetching was off; nothing was cached."""


@dataclass(frozen=True)
class RawLine:
    feature_id: str
    node_refs: tuple[str, ...]
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawLines:
    """Nodes (lat, lon) and ways, each sorted by ID."""

    nodes: Mapping[str, tuple[float, float]]
    ways: tuple[RawLine, ...]


@dataclass(frozen=True)
class LineFetch:
    raw: RawLines
    path: Path
    sha256: str
    osm_base: str | None


def overpass_lines_query(south: float, west: float, north: float, east: float) -> str:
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
    rail = "|".join(RAILWAY_VALUES)
    water = "|".join(WATERWAY_VALUES)
    return (
        f"/* saearth lines v{QUERY_VERSION} */\n"
        f"[out:json][timeout:{QUERY_TIMEOUT_S}][bbox:{box}];\n"
        "(\n"
        f'  way["railway"~"^({rail})$"];\n'
        f'  way["waterway"~"^({water})$"];\n'
        ");\n"
        "(._;>;);\n"
        "out body;\n"
    )


def fetch_lines(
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
) -> LineFetch:
    """Make sure the line data for the box is cached and return it parsed. With
    ``offline`` a missing cache entry raises ``LineFetchError`` instead of fetching."""
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    objects.mkdir(parents=True, exist_ok=True)
    manifest_path = root / MANIFEST_NAME
    manifest = _load_manifest(manifest_path)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]

    query = overpass_lines_query(south, west, north, east)
    key = request_key(query)
    entry = entries.get(key)
    if entry is None or not _entry_valid(objects, entry):
        if offline:
            raise LineFetchError("railways and drains are not cached for this box (offline)")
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
            raise LineFetchError(
                f"could not fetch OSM railways and drains from {endpoint} after "
                f"{retries + 1} attempt(s): " + "; ".join(errors)
            )
        digest = _store(objects, data)
        entry = {"sha256": digest, "bytes": len(data), "osm_base": osm_base, "query": query}
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    base = entry.get("osm_base")
    return LineFetch(
        parse_lines_overpass(path.read_bytes()),
        path,
        digest,
        base if isinstance(base, str) else None,
    )


def parse_lines_overpass(data: bytes) -> RawLines:
    """Overpass JSON to the raw form; tags filtered to ``LINE_TAG_KEYS``. Ways with
    neither a ``railway`` nor a ``waterway`` tag are skipped."""
    doc = json.loads(data.decode("utf-8"))
    elements = doc.get("elements") if isinstance(doc, dict) else None
    if not isinstance(elements, list):
        raise ValueError("Overpass response has no element list")
    nodes: dict[str, tuple[float, float]] = {}
    ways: list[RawLine] = []
    for el in elements:
        if not isinstance(el, dict):
            continue
        kind, ref = el.get("type"), el.get("id")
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
                    if k in LINE_TAG_KEYS and isinstance(v, str)
                )
            )
            if not any(k in ("railway", "waterway") for k, _ in kept):
                continue
            node_refs = tuple(osm_id("node", r) for r in refs if isinstance(r, int) and r > 0)
            ways.append(RawLine(osm_id("way", ref), node_refs, kept))
    ways.sort(key=lambda w: w.feature_id)
    return RawLines(dict(sorted(nodes.items())), tuple(ways))


def _load_manifest(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"version": MANIFEST_VERSION, "source": SOURCE, "requests": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"unsupported lines manifest: {path}")
    if not isinstance(data.get("requests"), dict):
        raise ValueError(f"lines manifest has no request table: {path}")
    return data
