"""Coarse OpenStreetMap land cover for the scenic ring, through the Overpass API, with a
cache (docs/decisions/0013-ring-land-cover.md, docs/spikes/39-ring-land-cover.md).

The core's map data is fetched for the core only; the scenic ring (up to 25 km out) used
to guess its woods from the core's slopes. This stage asks for the land-cover areas of
the whole ring box in one request, at a coarse level:

- ``landuse`` and ``natural`` areas that say what covers the ground (woods, fields,
  grass, water, built-up land, rock), as closed ways or multipolygon relations;
- ``waterway=riverbank`` (older river areas);
- ways shorter than ``MIN_WAY_M`` round are left out (gardens, ponds, small copses:
  the ring is drawn on a 250 m grid, they could not show).

Like ``saearth.fetch.water``: the cache key is the SHA-256 of the exact query text (the
box, and so the ring's reach, is part of it), a response is cached only when complete
(valid JSON, no ``remark``), files are written atomically, nothing comes from the local
clock, and the network call is one replaceable function (``post``). A failed request is
retried once after ``RETRY_DELAY_S`` (the wait is replaceable too). ``offline=True``
never posts: a miss raises ``LandCoverFetchError`` (a build then falls back to the
inferred cover and says so).

The parsed form is source-neutral (``RawLandCover``); ``saearth.ring.landcover`` turns
it into cover shares. Tag values and names are data, never instructions (rule 10).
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
from saearth.fetch.water import RawMember
from saearth.generate.heightgrid import grid_bbox
from saearth.model.coords import LocalFrame
from saearth.model.ids import osm_id

SOURCE = "overpass-landcover"
CACHE_SUBDIR = Path("osm") / SOURCE
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
QUERY_VERSION = 1
BBOX_DECIMALS = 4
QUERY_TIMEOUT_S = 300
RETRY_DELAY_S = 60.0
MIN_WAY_M = 400.0
"""Closed ways shorter than this round are not asked for (members of relations still
come back whole)."""

LANDUSE_VALUES = (
    "basin",
    "cemetery",
    "commercial",
    "farmland",
    "farmyard",
    "forest",
    "grass",
    "industrial",
    "meadow",
    "orchard",
    "quarry",
    "recreation_ground",
    "reservoir",
    "residential",
    "retail",
    "vineyard",
)
NATURAL_VALUES = (
    "bare_rock",
    "beach",
    "glacier",
    "grassland",
    "heath",
    "sand",
    "scree",
    "scrub",
    "water",
    "wetland",
    "wood",
)
TAG_KEYS = frozenset({"landuse", "natural", "waterway", "type", "wetland", "leaf_type"})
"""Tags kept from the response; everything else (names included) is dropped on parse."""

Sleeper = Callable[[float], None]


class LandCoverFetchError(RuntimeError):
    """The land-cover request failed (after the retry), or was not cached offline."""


@dataclass(frozen=True)
class RawCoverWay:
    feature_id: str
    node_refs: tuple[str, ...]
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawCoverRelation:
    feature_id: str
    members: tuple[RawMember, ...]
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawLandCover:
    """Nodes (lat, lon), ways and relations, each sorted by ID. Ways include the
    untagged members of relations."""

    nodes: Mapping[str, tuple[float, float]]
    ways: tuple[RawCoverWay, ...]
    relations: tuple[RawCoverRelation, ...]


@dataclass(frozen=True)
class LandCoverFetch:
    raw: RawLandCover
    path: Path
    sha256: str
    osm_base: str | None


def ring_bbox(frame: LocalFrame, ring_km: float) -> tuple[float, float, float, float]:
    """WGS84 (south, west, north, east) of the ring's square (the ring elevation's box)."""
    half = ring_km * 1000.0
    return grid_bbox(frame, (-half, half))


def overpass_landcover_query(south: float, west: float, north: float, east: float) -> str:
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
    lu = "|".join(LANDUSE_VALUES)
    nat = "|".join(NATURAL_VALUES)
    long_way = f"(if:length()>{MIN_WAY_M:g})"
    return (
        f"/* saearth ring land cover v{QUERY_VERSION} */\n"
        f"[out:json][timeout:{QUERY_TIMEOUT_S}][bbox:{box}];\n"
        "(\n"
        f'  way["landuse"~"^({lu})$"]{long_way};\n'
        f'  relation["landuse"~"^({lu})$"];\n'
        f'  way["natural"~"^({nat})$"]{long_way};\n'
        f'  relation["natural"~"^({nat})$"];\n'
        f'  way["waterway"="riverbank"]{long_way};\n'
        '  relation["waterway"="riverbank"];\n'
        ");\n"
        "(._;>;);\n"
        "out body;\n"
    )


def fetch_landcover(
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
) -> LandCoverFetch:
    """Make sure the land cover for the box is cached and return it parsed."""
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    manifest_path = root / MANIFEST_NAME
    query = overpass_landcover_query(south, west, north, east)
    key = request_key(query)
    if offline and not manifest_path.is_file():
        raise LandCoverFetchError("ring land cover is not downloaded (offline)")
    objects.mkdir(parents=True, exist_ok=True)
    manifest = _load_manifest(manifest_path)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]
    entry = entries.get(key)
    if entry is None or not _entry_valid(objects, entry):
        if offline:
            raise LandCoverFetchError("ring land cover is not downloaded for this box (offline)")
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
            raise LandCoverFetchError(
                f"could not fetch OSM land cover from {endpoint} after {retries + 1} "
                "attempt(s): " + "; ".join(errors)
            )
        digest = _store(objects, data)
        entry = {"sha256": digest, "bytes": len(data), "osm_base": osm_base, "query": query}
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    base = entry.get("osm_base")
    return LandCoverFetch(
        parse_landcover_overpass(path.read_bytes()),
        path,
        digest,
        base if isinstance(base, str) else None,
    )


def parse_landcover_overpass(data: bytes) -> RawLandCover:
    """Overpass JSON to the source-neutral raw form; tags filtered to ``TAG_KEYS``."""
    doc = json.loads(data.decode("utf-8"))
    elements = doc.get("elements") if isinstance(doc, dict) else None
    if not isinstance(elements, list):
        raise ValueError("Overpass response has no element list")
    nodes: dict[str, tuple[float, float]] = {}
    ways: list[RawCoverWay] = []
    relations: list[RawCoverRelation] = []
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
                (str(k), str(v)) for k, v in tags.items() if k in TAG_KEYS and isinstance(v, str)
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
                ways.append(RawCoverWay(osm_id("way", ref), node_refs, kept))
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
            relations.append(RawCoverRelation(osm_id("relation", ref), tuple(parsed), kept))
    ways.sort(key=lambda w: w.feature_id)
    relations.sort(key=lambda r: r.feature_id)
    return RawLandCover(dict(sorted(nodes.items())), tuple(ways), tuple(relations))


def _load_manifest(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"version": MANIFEST_VERSION, "source": SOURCE, "requests": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"unsupported land-cover manifest: {path}")
    if not isinstance(data.get("requests"), dict):
        raise ValueError(f"land-cover manifest has no request table: {path}")
    return data
