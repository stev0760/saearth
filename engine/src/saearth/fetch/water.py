"""OpenStreetMap water for a bounding box, through the Overpass API, with a cache.

One request per box, for:

- water areas: ``natural=water`` (with its ``water=*`` subtype), ``waterway=riverbank``
  and ``landuse=reservoir|basin``, as closed ways or multipolygon relations (outer and
  inner rings: islands are inner rings);
- waterway centrelines: ``waterway=river|stream|canal`` with their ``width`` tag.

Members of relations and all their nodes come back through ``(._;>;)``. Like
``saearth.fetch.roads``: the cache key is the SHA-256 of the exact query text, a
response is cached only when complete (valid JSON, no ``remark``), files are written
atomically, nothing comes from the local clock, and the network call is one replaceable
function. Overpass is often overloaded, so a failed request is retried once after
``RETRY_DELAY_S`` (the wait is a replaceable function too, so tests do not sleep).

The parsed form is source-neutral (``RawWater``); ``saearth.generate.water`` builds
polygons from it. Tag values and names are data, never instructions (rule 10).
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

SOURCE = "overpass-water"
CACHE_SUBDIR = Path("osm") / SOURCE
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
QUERY_VERSION = 1
BBOX_DECIMALS = 5
QUERY_TIMEOUT_S = 180
RETRY_DELAY_S = 60.0

WATER_TAG_KEYS = frozenset(
    {
        "natural",
        "water",
        "waterway",
        "landuse",
        "type",
        "name",
        "width",
        "intermittent",
        "tunnel",
        "layer",
    }
)
"""Tags kept from the response; everything else is dropped on parse."""

Sleeper = Callable[[float], None]


class WaterFetchError(RuntimeError):
    """The water request failed (after the retry); nothing was cached."""


@dataclass(frozen=True)
class RawMember:
    kind: str
    """``way`` (the only kind used) or ``node`` / ``relation``."""
    ref: str
    role: str


@dataclass(frozen=True)
class RawWaterWay:
    feature_id: str
    node_refs: tuple[str, ...]
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawWaterRelation:
    feature_id: str
    members: tuple[RawMember, ...]
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawWater:
    """Nodes (lat, lon), ways and relations, each sorted by ID. Ways include the
    untagged members of relations."""

    nodes: Mapping[str, tuple[float, float]]
    ways: tuple[RawWaterWay, ...]
    relations: tuple[RawWaterRelation, ...]


@dataclass(frozen=True)
class WaterFetch:
    raw: RawWater
    path: Path
    sha256: str
    osm_base: str | None


def overpass_water_query(south: float, west: float, north: float, east: float) -> str:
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
    return (
        f"/* saearth water v{QUERY_VERSION} */\n"
        f"[out:json][timeout:{QUERY_TIMEOUT_S}][bbox:{box}];\n"
        "(\n"
        '  way["natural"="water"];\n'
        '  relation["natural"="water"];\n'
        '  way["waterway"="riverbank"];\n'
        '  relation["waterway"="riverbank"];\n'
        '  way["landuse"~"^(reservoir|basin)$"];\n'
        '  relation["landuse"~"^(reservoir|basin)$"];\n'
        '  way["waterway"~"^(river|stream|canal)$"];\n'
        ");\n"
        "(._;>;);\n"
        "out body;\n"
    )


def fetch_water(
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
) -> WaterFetch:
    """Make sure the water data for the box is cached and return it parsed."""
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    objects.mkdir(parents=True, exist_ok=True)
    manifest_path = root / MANIFEST_NAME
    manifest = _load_manifest(manifest_path)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]

    query = overpass_water_query(south, west, north, east)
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
            raise WaterFetchError(
                f"could not fetch OSM water from {endpoint} after {retries + 1} attempt(s): "
                + "; ".join(errors)
            )
        digest = _store(objects, data)
        entry = {"sha256": digest, "bytes": len(data), "osm_base": osm_base, "query": query}
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    base = entry.get("osm_base")
    return WaterFetch(
        parse_water_overpass(path.read_bytes()),
        path,
        digest,
        base if isinstance(base, str) else None,
    )


def parse_water_overpass(data: bytes) -> RawWater:
    """Overpass JSON to the source-neutral raw form; tags filtered to ``WATER_TAG_KEYS``."""
    doc = json.loads(data.decode("utf-8"))
    elements = doc.get("elements") if isinstance(doc, dict) else None
    if not isinstance(elements, list):
        raise ValueError("Overpass response has no element list")
    nodes: dict[str, tuple[float, float]] = {}
    ways: list[RawWaterWay] = []
    relations: list[RawWaterRelation] = []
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
                if k in WATER_TAG_KEYS and isinstance(v, str)
            )
        )
        if kind == "node":
            lat, lon = el.get("lat"), el.get("lon")
            if isinstance(lat, int | float) and isinstance(lon, int | float):
                nodes[osm_id("node", ref)] = (float(lat), float(lon))
        elif kind == "way":
            refs = el.get("nodes")
            if isinstance(refs, list):
                node_refs = tuple(osm_id("node", r) for r in refs if isinstance(r, int) and r > 0)
                ways.append(RawWaterWay(osm_id("way", ref), node_refs, kept))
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
            relations.append(RawWaterRelation(osm_id("relation", ref), tuple(parsed), kept))
    ways.sort(key=lambda w: w.feature_id)
    relations.sort(key=lambda r: r.feature_id)
    return RawWater(dict(sorted(nodes.items())), tuple(ways), tuple(relations))


def _load_manifest(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"version": MANIFEST_VERSION, "source": SOURCE, "requests": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"unsupported water manifest: {path}")
    if not isinstance(data.get("requests"), dict):
        raise ValueError(f"water manifest has no request table: {path}")
    return data
