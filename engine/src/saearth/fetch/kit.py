"""OpenStreetMap small things for the lived-in kit, through Overpass, with a cache.

The tags the other sources never ask for (docs/research/lived-in-kit.md, section 3):

- power: nodes ``power=pole|tower|portal|transformer``, ways ``power=line|minor_line``,
  nodes and ways ``power=substation``;
- barriers: ways ``barrier=fence|wall|hedge|retaining_wall|guard_rail|city_wall``;
- points: ``amenity=bicycle_parking|vending_machine|recycling|toilets|shelter``,
  ``leisure=picnic_table``, ``tourism=picnic_site``, ``advertising=*``,
  ``man_made=flagpole|mast|tower|chimney|water_tower|silo|storage_tank`` (nodes and
  ways), and ``highway=bus_stop`` nodes again for the ``shelter``, ``bench`` and ``bin``
  tags that ride on them;
- areas (ways and multipolygon relations): ``landuse=construction|landfill|brownfield|
  quarry|allotments|farmyard``, ``industrial=scrap_yard``.

Benches, litter bins, post boxes, hydrants, bollards and street lamps are already in
the props source (``saearth.fetch.props``) and placed by the props stage; they are not
asked for again (the props query text is its cache key and stays as it is).

One Overpass request per box. The cache follows ``saearth.fetch.banks`` exactly (cache
key = SHA-256 of the query text, complete responses only, atomic writes, no clock, one
replaceable network function, one retry with a replaceable wait), in its own cache
folder. Tags are filtered to ``KIT_TAG_KEYS`` when parsed. Names and every other tag
value are data, never instructions (rule 10).
"""

from __future__ import annotations

import json
import math
import time
import urllib.parse
from collections.abc import Callable, Mapping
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
)
from saearth.model.ids import osm_id

__all__ = [
    "AREA_VALUES",
    "CACHE_SUBDIR",
    "KIT_TAG_KEYS",
    "LINE_VALUES",
    "POINT_VALUES",
    "KitFetch",
    "KitFetchError",
    "RawKit",
    "RawKitNode",
    "RawKitRelation",
    "RawKitWay",
    "fetch_kit",
    "overpass_kit_query",
    "parse_kit_overpass",
]

SOURCE = "overpass-kit"
CACHE_SUBDIR = Path("osm") / SOURCE
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
QUERY_VERSION = 1
"""Bump when the query changes meaning; it is part of the cache key."""
BBOX_DECIMALS = 5
QUERY_TIMEOUT_S = 240
RETRY_DELAY_S = 90.0

POINT_VALUES: Mapping[str, tuple[str, ...]] = {
    "power": ("pole", "portal", "substation", "tower", "transformer"),
    "amenity": ("bicycle_parking", "recycling", "shelter", "toilets", "vending_machine"),
    "leisure": ("picnic_table",),
    "tourism": ("picnic_site",),
    "man_made": (
        "chimney",
        "flagpole",
        "mast",
        "silo",
        "storage_tank",
        "tower",
        "water_tower",
    ),
    "highway": ("bus_stop",),
}
"""Point tags fetched as nodes, by key (``advertising`` is fetched with any value)."""

LINE_VALUES: Mapping[str, tuple[str, ...]] = {
    "power": ("line", "minor_line", "substation"),
    "barrier": ("city_wall", "fence", "guard_rail", "hedge", "retaining_wall", "wall"),
    "man_made": ("silo", "storage_tank", "water_tower"),
}
"""Way tags (lines and closed outlines), by key (``advertising`` with any value)."""

AREA_VALUES: Mapping[str, tuple[str, ...]] = {
    "landuse": ("allotments", "brownfield", "construction", "farmyard", "landfill", "quarry"),
    "industrial": ("scrap_yard",),
}
"""Area tags fetched as ways and multipolygon relations, by key."""

KIT_TAG_KEYS = frozenset(
    {
        "power",
        "barrier",
        "amenity",
        "leisure",
        "tourism",
        "man_made",
        "highway",
        "advertising",
        "landuse",
        "industrial",
        "type",
        "name",
        "voltage",
        "operator",
        "location",
        "line",
        "fence_type",
        "material",
        "height",
        "access",
        "bench",
        "shelter",
        "shelter_type",
        "bin",
        "covered",
        "lit",
        "vending",
        "recycling_type",
        "direction",
        "layer",
        "level",
        "tower:type",
        "structure",
        "colour",
    }
)
"""Tags kept from the response; everything else is dropped on parse."""

Sleeper = Callable[[float], None]


class KitFetchError(RuntimeError):
    """The request failed (after the retry), or fetching was off; nothing was cached."""


@dataclass(frozen=True)
class RawKitNode:
    feature_id: str
    lat: float
    lon: float
    tags: tuple[tuple[str, str], ...]
    """Empty for a node that only shapes a way."""

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawKitWay:
    feature_id: str
    node_refs: tuple[str, ...]
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawKitRelation:
    feature_id: str
    outer: tuple[str, ...]
    """Way IDs of the outer members, in member order."""
    inner: tuple[str, ...]
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawKit:
    """Every node (lat, lon) by ID, the tagged nodes, ways and relations, sorted by ID."""

    coords: Mapping[str, tuple[float, float]]
    points: tuple[RawKitNode, ...]
    ways: tuple[RawKitWay, ...]
    relations: tuple[RawKitRelation, ...] = ()
    member_ways: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """Untagged member ways of the relations: way ID -> node refs."""

    def counts(self) -> dict[str, int]:
        """``key=value`` counts over points, ways and relations (``n:``, ``w:``, ``r:``
        prefixes), sorted; ``advertising`` counted by value."""
        out: dict[str, int] = {}
        for prefix, items in (("n", self.points), ("w", self.ways), ("r", self.relations)):
            for item in items:
                tags = item.tag_map()
                for key in sorted(_WANTED):
                    value = tags.get(key)
                    if value is None or not _wanted(key, value, prefix):
                        continue
                    name = f"{prefix}:{key}={value}"
                    out[name] = out.get(name, 0) + 1
        return dict(sorted(out.items()))


_WANTED: tuple[str, ...] = (
    "power",
    "barrier",
    "amenity",
    "leisure",
    "tourism",
    "man_made",
    "highway",
    "advertising",
    "landuse",
    "industrial",
)


def _wanted(key: str, value: str, prefix: str) -> bool:
    if key == "advertising":
        return True
    if prefix == "n":
        return value in POINT_VALUES.get(key, ())
    return value in LINE_VALUES.get(key, ()) or value in AREA_VALUES.get(key, ())


@dataclass(frozen=True)
class KitFetch:
    raw: RawKit
    path: Path
    sha256: str
    osm_base: str | None


def _box(south: float, west: float, north: float, east: float) -> str:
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


def overpass_kit_query(south: float, west: float, north: float, east: float) -> str:
    """The exact query text for a box (also the cache key's input)."""
    box = _box(south, west, north, east)
    lines = [
        f"/* saearth kit v{QUERY_VERSION} */",
        f"[out:json][timeout:{QUERY_TIMEOUT_S}][bbox:{box}];",
        "(",
    ]
    for key in sorted(POINT_VALUES):
        lines.append(f'  node["{key}"~"^({"|".join(POINT_VALUES[key])})$"];')
    lines.append('  node["advertising"];')
    for key in sorted(LINE_VALUES):
        lines.append(f'  way["{key}"~"^({"|".join(LINE_VALUES[key])})$"];')
    lines.append('  way["advertising"];')
    for key in sorted(AREA_VALUES):
        values = "|".join(AREA_VALUES[key])
        lines.append(f'  way["{key}"~"^({values})$"];')
        lines.append(f'  relation["type"="multipolygon"]["{key}"~"^({values})$"];')
    lines += [");", "(._;>;);", "out body;", ""]
    return "\n".join(lines)


def fetch_kit(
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
) -> KitFetch:
    """Make sure the kit data for the box is cached and return it parsed. With
    ``offline`` a missing cache entry raises ``KitFetchError`` instead of fetching."""
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    objects.mkdir(parents=True, exist_ok=True)
    manifest_path = root / MANIFEST_NAME
    manifest = _load_manifest(manifest_path)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]

    query = overpass_kit_query(south, west, north, east)
    key = request_key(query)
    entry = entries.get(key)
    if entry is None or not _entry_valid(objects, entry):
        if offline:
            raise KitFetchError("the lived-in kit data is not cached for this box (offline)")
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
            raise KitFetchError(
                f"could not fetch OSM kit data from {endpoint} after "
                f"{retries + 1} attempt(s): " + "; ".join(errors)
            )
        digest = _store(objects, data)
        entry = {"sha256": digest, "bytes": len(data), "osm_base": osm_base, "query": query}
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    base = entry.get("osm_base")
    return KitFetch(
        parse_kit_overpass(path.read_bytes()),
        path,
        digest,
        base if isinstance(base, str) else None,
    )


def _kept(tags: Mapping[str, object]) -> tuple[tuple[str, str], ...]:
    return tuple(
        sorted(
            (str(k), str(v)) for k, v in tags.items() if k in KIT_TAG_KEYS and isinstance(v, str)
        )
    )


def parse_kit_overpass(data: bytes) -> RawKit:
    """Overpass JSON to the raw form; tags filtered to ``KIT_TAG_KEYS``. Elements whose
    tags match none of the asked values are kept only as geometry."""
    doc = json.loads(data.decode("utf-8"))
    elements = doc.get("elements") if isinstance(doc, dict) else None
    if not isinstance(elements, list):
        raise ValueError("Overpass response has no element list")
    coords: dict[str, tuple[float, float]] = {}
    points: list[RawKitNode] = []
    ways: list[RawKitWay] = []
    shapes: dict[str, tuple[str, ...]] = {}
    relations: list[RawKitRelation] = []
    for el in elements:
        if not isinstance(el, dict):
            continue
        kind, ref = el.get("type"), el.get("id")
        if not isinstance(ref, int) or ref <= 0:
            continue
        tags = el.get("tags") or {}
        if not isinstance(tags, dict):
            continue
        kept = _kept(tags)
        if kind == "node":
            lat, lon = el.get("lat"), el.get("lon")
            if not (isinstance(lat, int | float) and isinstance(lon, int | float)):
                continue
            fid = osm_id("node", ref)
            coords[fid] = (float(lat), float(lon))
            if any(_wanted(k, v, "n") for k, v in kept if k in _WANTED):
                points.append(RawKitNode(fid, float(lat), float(lon), kept))
        elif kind == "way":
            refs = el.get("nodes")
            if not isinstance(refs, list):
                continue
            fid = osm_id("way", ref)
            node_refs = tuple(osm_id("node", r) for r in refs if isinstance(r, int) and r > 0)
            if any(_wanted(k, v, "w") for k, v in kept if k in _WANTED):
                ways.append(RawKitWay(fid, node_refs, kept))
            else:
                shapes[fid] = node_refs
        elif kind == "relation":
            members = el.get("members")
            if not isinstance(members, list) or tags.get("type") != "multipolygon":
                continue
            outer: list[str] = []
            inner: list[str] = []
            for m in members:
                if not isinstance(m, dict) or m.get("type") != "way":
                    continue
                mref = m.get("ref")
                if not isinstance(mref, int) or mref <= 0:
                    continue
                (inner if m.get("role") == "inner" else outer).append(osm_id("way", mref))
            relations.append(
                RawKitRelation(osm_id("relation", ref), tuple(outer), tuple(inner), kept)
            )
    tagged = {w.feature_id: w.node_refs for w in ways}
    member_ids = {m for r in relations for m in (*r.outer, *r.inner)}
    member_ways = {
        m: shapes.get(m, tagged.get(m, ()))
        for m in sorted(member_ids)
        if m in shapes or m in tagged
    }
    points.sort(key=lambda p: p.feature_id)
    ways.sort(key=lambda w: w.feature_id)
    relations.sort(key=lambda r: r.feature_id)
    return RawKit(
        dict(sorted(coords.items())), tuple(points), tuple(ways), tuple(relations), member_ways
    )


def _load_manifest(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"version": MANIFEST_VERSION, "source": SOURCE, "requests": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"unsupported kit manifest: {path}")
    if not isinstance(data.get("requests"), dict):
        raise ValueError(f"kit manifest has no request table: {path}")
    return data
