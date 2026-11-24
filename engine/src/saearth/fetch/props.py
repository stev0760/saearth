"""OpenStreetMap trees, vegetated and open land and street furniture, through Overpass.

One request per box, for:

- trees: nodes ``natural=tree``, ways ``natural=tree_row``;
- areas (ways and multipolygon relations) whose cover or use matters for placing
  props: ``natural=wood|scrub|heath|grassland``, ``landuse=forest|meadow|grass|
  farmland|orchard|cemetery|residential|commercial|retail|industrial|
  recreation_ground|village_green``, ``leisure=park|garden|playground|pitch|
  golf_course|nature_reserve``, ``amenity=grave_yard|parking``;
- street furniture points: ``highway=traffic_signals|stop|give_way|street_lamp|
  bus_stop``, ``amenity=bench|waste_basket|post_box|telephone``,
  ``emergency=fire_hydrant``, ``barrier=bollard``.

The discipline is ``saearth.fetch.buildings``, whose helpers this module reuses: the
cache key is the SHA-256 of the exact query text, a response is cached only when
complete (valid JSON, no ``remark``), files are written atomically, nothing comes from
the local clock (rule 8), the network call is one replaceable function, and a failed
request is retried once after ``RETRY_DELAY_S`` (the wait is replaceable too, so tests
do not sleep). A key already in the manifest is never requested again.

Cache layout under the caller's cache directory:

    <cache_dir>/osm/overpass-props/manifest.json
    <cache_dir>/osm/overpass-props/objects/<sha256>.json

Tags are filtered to ``PROP_TAG_KEYS`` when the response is parsed. Names and every
other tag value are data, never instructions (rule 10).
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
    "AREA_VALUES",
    "CACHE_SUBDIR",
    "POINT_VALUES",
    "PROP_TAG_KEYS",
    "RETRY_DELAY_S",
    "PropFetch",
    "PropFetchError",
    "RawMember",
    "RawPropNode",
    "RawPropRelation",
    "RawPropWay",
    "RawProps",
    "fetch_props",
    "overpass_props_query",
    "parse_props_overpass",
    "props_bbox",
]

SOURCE = "overpass-props"
CACHE_SUBDIR = Path("osm") / SOURCE
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
QUERY_VERSION = 1
"""Bump when the query changes meaning; it is part of the cache key."""
BBOX_DECIMALS = 5
QUERY_TIMEOUT_S = 240
RETRY_DELAY_S = 90.0
"""One patient retry: an overloaded Overpass usually recovers within a minute or two."""
BBOX_PAD_M = 200.0
"""Pad beyond the extent, so a wood that crosses the edge keeps nodes on both sides."""

AREA_VALUES: Mapping[str, tuple[str, ...]] = {
    "natural": ("grassland", "heath", "scrub", "wood"),
    "landuse": (
        "cemetery",
        "commercial",
        "farmland",
        "forest",
        "grass",
        "industrial",
        "meadow",
        "orchard",
        "recreation_ground",
        "residential",
        "retail",
        "village_green",
    ),
    "leisure": ("garden", "golf_course", "nature_reserve", "park", "pitch", "playground"),
    "amenity": ("grave_yard", "parking"),
}
"""Area tags fetched as ways and multipolygon relations, by key."""

POINT_VALUES: Mapping[str, tuple[str, ...]] = {
    "natural": ("tree",),
    "highway": ("bus_stop", "give_way", "stop", "street_lamp", "traffic_signals"),
    "amenity": ("bench", "post_box", "telephone", "waste_basket"),
    "emergency": ("fire_hydrant",),
    "barrier": ("bollard",),
}
"""Point tags fetched as nodes, by key."""

PROP_TAG_KEYS = frozenset(
    {
        "natural",
        "landuse",
        "leisure",
        "amenity",
        "highway",
        "emergency",
        "barrier",
        "type",
        "name",
        "leaf_type",
        "leaf_cycle",
        "genus",
        "species",
        "height",
        "direction",
        "traffic_signals:direction",
        "parking",
        "layer",
        "location",
        "covered",
        "shelter",
        "denotation",
    }
)
"""Tags kept from the response; everything else is dropped on parse. ``direction``
and ``traffic_signals:direction`` say which way a sign or signal applies; ``parking``
tells surface lots from garages; ``layer``, ``location`` and ``covered`` flag things
that are not at ground level in the open; ``leaf_type`` picks conifers."""


class PropFetchError(RuntimeError):
    """The prop request failed (after the retry); nothing was cached."""


@dataclass(frozen=True)
class RawPropNode:
    """A tagged node: a tree or a piece of street furniture."""

    feature_id: str
    lat: float
    lon: float
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawPropWay:
    feature_id: str
    node_refs: tuple[str, ...]
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawPropRelation:
    feature_id: str
    members: tuple[RawMember, ...]
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawProps:
    """Every node position (lat, lon); the tagged nodes (points); ways and relations.
    Each sorted by ID. Ways include the untagged members of relations."""

    nodes: Mapping[str, tuple[float, float]]
    points: tuple[RawPropNode, ...]
    ways: tuple[RawPropWay, ...]
    relations: tuple[RawPropRelation, ...]


@dataclass(frozen=True)
class PropFetch:
    raw: RawProps
    path: Path
    sha256: str
    osm_base: str | None
    """Data timestamp reported by Overpass (provenance for a snapshot manifest)."""


def props_bbox(
    frame: LocalFrame, extent: tuple[float, float], pad_m: float = BBOX_PAD_M
) -> tuple[float, float, float, float]:
    """WGS84 (south, west, north, east) covering the local square plus ``pad_m``."""
    return roads_bbox(frame, extent, pad_m)


def _alternation(values: tuple[str, ...]) -> str:
    return "^(" + "|".join(sorted(values)) + ")$"


def overpass_props_query(south: float, west: float, north: float, east: float) -> str:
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
        f"/* saearth props v{QUERY_VERSION} */",
        f"[out:json][timeout:{QUERY_TIMEOUT_S}][bbox:{box}];",
        "(",
    ]
    for key in sorted(POINT_VALUES):
        lines.append(f'  node["{key}"~"{_alternation(POINT_VALUES[key])}"];')
    lines.append('  way["natural"="tree_row"];')
    for key in sorted(AREA_VALUES):
        pattern = _alternation(AREA_VALUES[key])
        lines.append(f'  way["{key}"~"{pattern}"];')
        lines.append(f'  relation["{key}"~"{pattern}"]["type"="multipolygon"];')
    lines += [");", "(._;>;);", "out body;"]
    return "\n".join(lines) + "\n"


def fetch_props(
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
) -> PropFetch:
    """Make sure the prop data for the box is cached and return it parsed.

    The endpoint is not part of the cache key: any Overpass mirror answers the same
    query with the same data model.
    """
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    objects.mkdir(parents=True, exist_ok=True)
    manifest_path = root / MANIFEST_NAME
    manifest = _load_manifest(manifest_path)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]

    query = overpass_props_query(south, west, north, east)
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
            raise PropFetchError(
                f"could not fetch OSM props from {endpoint} after {retries + 1} "
                "attempt(s): " + "; ".join(errors)
            )
        digest = _store(objects, data)
        entry = {"sha256": digest, "bytes": len(data), "osm_base": osm_base, "query": query}
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    base = entry.get("osm_base")
    return PropFetch(
        parse_props_overpass(path.read_bytes()),
        path,
        digest,
        base if isinstance(base, str) else None,
    )


def parse_props_overpass(data: bytes) -> RawProps:
    """Overpass JSON to the source-neutral raw form; tags filtered to
    ``PROP_TAG_KEYS``. Nodes with a point tag (``POINT_VALUES``) also become points."""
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
                (str(k), str(v))
                for k, v in tags.items()
                if k in PROP_TAG_KEYS and isinstance(v, str)
            )
        )
        if kind == "node":
            lat, lon = el.get("lat"), el.get("lon")
            if isinstance(lat, int | float) and isinstance(lon, int | float):
                fid = osm_id("node", ref)
                nodes[fid] = (float(lat), float(lon))
                if _is_point(kept):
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


def _is_point(tags: tuple[tuple[str, str], ...]) -> bool:
    return any(value in POINT_VALUES.get(key, ()) for key, value in tags)


def _load_manifest(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"version": MANIFEST_VERSION, "source": SOURCE, "requests": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"unsupported prop manifest: {path}")
    if not isinstance(data.get("requests"), dict):
        raise ValueError(f"prop manifest has no request table: {path}")
    return data
