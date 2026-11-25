"""OpenStreetMap building footprints for a bounding box, through Overpass, with a cache.

One request per box, for:

- buildings: ways and multipolygon relations with a ``building`` tag;
- building parts: ways and multipolygon relations with a ``building:part`` tag (the
  stepped or tall pieces of one building, mapped beside its outline);
- campus outlines: ways and multipolygon relations with ``amenity=university|college``
  (not buildings; ``saearth.model.buildings`` uses them to class untyped buildings on a
  campus and the spike uses them to find the campus for a picture).

Members of relations and all their nodes come back through ``(._;>;)``. The discipline
is ``saearth.fetch.roads`` and ``saearth.fetch.water``, whose helpers this module
reuses: the cache key is the SHA-256 of the exact query text, a response is cached only
when complete (valid JSON, no ``remark``), files are written atomically, nothing comes
from the local clock (rule 8), and the network call is one replaceable function. A
failed request is retried once after ``RETRY_DELAY_S`` (Overpass is often overloaded;
the wait is a replaceable function too, so tests do not sleep). A key already in the
manifest is never requested again.

Cache layout under the caller's cache directory:

    <cache_dir>/osm/overpass-buildings/manifest.json
    <cache_dir>/osm/overpass-buildings/objects/<sha256>.json

Tags are filtered to ``BUILDING_TAG_KEYS`` when the response is parsed. Names, uses and
addresses are data, never instructions (rule 10).
"""

from __future__ import annotations

import json
import math
import time
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass, field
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
    "BUILDING_TAG_KEYS",
    "CACHE_SUBDIR",
    "RETRY_DELAY_S",
    "BuildingFetch",
    "BuildingFetchError",
    "BuildingProvenance",
    "RawBuildingRelation",
    "RawBuildingWay",
    "RawBuildings",
    "RawMember",
    "buildings_bbox",
    "fetch_buildings",
    "overpass_buildings_query",
    "parse_buildings_overpass",
]

SOURCE = "overpass-buildings"
CACHE_SUBDIR = Path("osm") / SOURCE
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
QUERY_VERSION = 1
"""Bump when the query changes meaning; it is part of the cache key."""
BBOX_DECIMALS = 5
QUERY_TIMEOUT_S = 240
RETRY_DELAY_S = 90.0
"""One patient retry: an overloaded Overpass usually recovers within a minute or two."""
BBOX_PAD_M = 100.0
"""Pad beyond the extent: a building whose centroid is inside the box but whose nodes
all lie outside it cannot be longer than this in practice."""

BUILDING_TAG_KEYS = frozenset(
    {
        "building",
        "building:part",
        "building:levels",
        "building:min_level",
        "height",
        "min_height",
        "roof:shape",
        "roof:levels",
        "roof:height",
        "name",
        "amenity",
        "shop",
        "addr:housenumber",
        "addr:street",
        "type",
        "layer",
        "location",
    }
)
"""Tags kept from the response; everything else is dropped on parse. ``type`` tells a
multipolygon from other relations; ``layer`` and ``location`` flag underground
structures."""


class BuildingFetchError(RuntimeError):
    """The building request failed (after the retry); nothing was cached."""


@dataclass(frozen=True)
class RawBuildingWay:
    feature_id: str
    node_refs: tuple[str, ...]
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawBuildingRelation:
    feature_id: str
    members: tuple[RawMember, ...]
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class BuildingProvenance:
    """Where one raw building came from, for inputs other than Overpass (which leaves
    ``RawBuildings.provenance`` empty: every feature is plain OpenStreetMap)."""

    datasets: tuple[str, ...]
    """Datasets of the footprint (attribution), sorted."""
    machine: bool
    """The footprint is machine-derived (no mapper drew it): cleaned and kept off roads
    more strictly (``saearth.model.buildings``)."""
    osm_ref: str | None = None
    """``osm:way/1`` or ``osm:relation/2`` when the footprint is an OpenStreetMap
    element, so edits keyed by the OSM ID can still be found."""
    estimated_height_m: float | None = None
    """A height from a machine-derived dataset (used by rule, never as a mapped
    height)."""
    estimated_height_dataset: str | None = None
    subtype: str | None = None
    """Overture's coarse use (``residential``, ``commercial`` ...) when the class is
    unknown."""
    release: str | None = None


@dataclass(frozen=True)
class RawBuildings:
    """Nodes (lat, lon), ways and relations, each sorted by ID. Ways include the
    untagged members of relations."""

    nodes: Mapping[str, tuple[float, float]]
    ways: tuple[RawBuildingWay, ...]
    relations: tuple[RawBuildingRelation, ...]
    provenance: Mapping[str, BuildingProvenance] = field(default_factory=dict)
    """Feature ID (without a ``#k`` outer suffix) -> provenance; empty for Overpass."""


@dataclass(frozen=True)
class BuildingFetch:
    raw: RawBuildings
    path: Path
    sha256: str
    osm_base: str | None
    """Data timestamp reported by Overpass (provenance for a snapshot manifest)."""


def buildings_bbox(
    frame: LocalFrame, extent: tuple[float, float], pad_m: float = BBOX_PAD_M
) -> tuple[float, float, float, float]:
    """WGS84 (south, west, north, east) covering the local square plus ``pad_m``."""
    return roads_bbox(frame, extent, pad_m)


def overpass_buildings_query(south: float, west: float, north: float, east: float) -> str:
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
        f"/* saearth buildings v{QUERY_VERSION} */\n"
        f"[out:json][timeout:{QUERY_TIMEOUT_S}][bbox:{box}];\n"
        "(\n"
        '  way["building"];\n'
        '  relation["building"]["type"="multipolygon"];\n'
        '  way["building:part"];\n'
        '  relation["building:part"]["type"="multipolygon"];\n'
        '  way["amenity"~"^(university|college)$"];\n'
        '  relation["amenity"~"^(university|college)$"]["type"="multipolygon"];\n'
        ");\n"
        "(._;>;);\n"
        "out body;\n"
    )


def fetch_buildings(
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
) -> BuildingFetch:
    """Make sure the building data for the box is cached and return it parsed.

    The endpoint is not part of the cache key: any Overpass mirror answers the same
    query with the same data model.
    """
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    objects.mkdir(parents=True, exist_ok=True)
    manifest_path = root / MANIFEST_NAME
    manifest = _load_manifest(manifest_path)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]

    query = overpass_buildings_query(south, west, north, east)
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
            raise BuildingFetchError(
                f"could not fetch OSM buildings from {endpoint} after {retries + 1} "
                "attempt(s): " + "; ".join(errors)
            )
        digest = _store(objects, data)
        entry = {"sha256": digest, "bytes": len(data), "osm_base": osm_base, "query": query}
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    base = entry.get("osm_base")
    return BuildingFetch(
        parse_buildings_overpass(path.read_bytes()),
        path,
        digest,
        base if isinstance(base, str) else None,
    )


def parse_buildings_overpass(data: bytes) -> RawBuildings:
    """Overpass JSON to the source-neutral raw form; tags filtered to
    ``BUILDING_TAG_KEYS``. Nodes, ways and relations come out sorted by ID."""
    doc = json.loads(data.decode("utf-8"))
    elements = doc.get("elements") if isinstance(doc, dict) else None
    if not isinstance(elements, list):
        raise ValueError("Overpass response has no element list")
    nodes: dict[str, tuple[float, float]] = {}
    ways: list[RawBuildingWay] = []
    relations: list[RawBuildingRelation] = []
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
                if k in BUILDING_TAG_KEYS and isinstance(v, str)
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
                ways.append(RawBuildingWay(osm_id("way", ref), node_refs, kept))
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
            relations.append(RawBuildingRelation(osm_id("relation", ref), tuple(parsed), kept))
    ways.sort(key=lambda w: w.feature_id)
    relations.sort(key=lambda r: r.feature_id)
    return RawBuildings(dict(sorted(nodes.items())), tuple(ways), tuple(relations))


def _load_manifest(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"version": MANIFEST_VERSION, "source": SOURCE, "requests": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"unsupported building manifest: {path}")
    if not isinstance(data.get("requests"), dict):
        raise ValueError(f"building manifest has no request table: {path}")
    return data
