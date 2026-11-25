"""OpenStreetMap railway stations and halts for a box, with a cache.

One Overpass request per box for points and areas tagged ``railway=station|halt|stop``
or ``public_transport=station`` with ``train=yes`` (areas come back as their centre).
Stations of other modes (``station=subway|light_rail|monorail|funicular``, bus
stations) are dropped when parsed. The railway stage snaps the rest to the train route
(``saearth.generate.rail.StationPoint``).

The cache follows ``saearth.fetch.lines`` exactly (cache key = SHA-256 of the query
text, complete responses only, atomic writes, no clock, one replaceable network
function, one retry with a replaceable wait), in its own cache folder, so the lines
cache (and so the offline build's railways) stays valid. Names and tags are data,
never instructions (rule 10).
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

SOURCE = "overpass-stations"
CACHE_SUBDIR = Path("osm") / SOURCE
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
QUERY_VERSION = 1
BBOX_DECIMALS = 5
QUERY_TIMEOUT_S = 180
RETRY_DELAY_S = 60.0

STATION_TAG_KEYS = frozenset(
    {"railway", "public_transport", "train", "station", "name", "usage", "disused"}
)
"""Tags kept from the response."""
OTHER_MODES = frozenset({"subway", "light_rail", "monorail", "funicular", "tram"})
"""``station=*`` values that are not for trains on the main network."""

Sleeper = Callable[[float], None]


class StationFetchError(RuntimeError):
    """The request failed (after the retry), or fetching was off; nothing was cached."""


@dataclass(frozen=True)
class RawStation:
    feature_id: str
    lat: float
    lon: float
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)

    @property
    def kind(self) -> str:
        """``station``, ``halt`` or ``stop``."""
        t = self.tag_map()
        value = t.get("railway", "station")
        return value if value in ("station", "halt", "stop") else "station"


@dataclass(frozen=True)
class StationFetch:
    stations: tuple[RawStation, ...]
    path: Path
    sha256: str
    osm_base: str | None


def overpass_stations_query(south: float, west: float, north: float, east: float) -> str:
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
        f"/* saearth stations v{QUERY_VERSION} */\n"
        f"[out:json][timeout:{QUERY_TIMEOUT_S}][bbox:{box}];\n"
        "(\n"
        '  nw["railway"~"^(station|halt|stop)$"];\n'
        '  nw["public_transport"="station"]["train"="yes"];\n'
        ");\n"
        "out center tags;\n"
    )


def fetch_stations(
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
) -> StationFetch:
    """Make sure the stations for the box are cached and return them parsed. With
    ``offline`` a missing cache entry raises ``StationFetchError`` instead of fetching."""
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    objects.mkdir(parents=True, exist_ok=True)
    manifest_path = root / MANIFEST_NAME
    manifest = _load_manifest(manifest_path)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]

    query = overpass_stations_query(south, west, north, east)
    key = request_key(query)
    entry = entries.get(key)
    if entry is None or not _entry_valid(objects, entry):
        if offline:
            raise StationFetchError("railway stations are not cached for this box (offline)")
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
            raise StationFetchError(
                f"could not fetch OSM railway stations from {endpoint} after "
                f"{retries + 1} attempt(s): " + "; ".join(errors)
            )
        digest = _store(objects, data)
        entry = {"sha256": digest, "bytes": len(data), "osm_base": osm_base, "query": query}
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    base = entry.get("osm_base")
    return StationFetch(
        parse_stations_overpass(path.read_bytes()),
        path,
        digest,
        base if isinstance(base, str) else None,
    )


def parse_stations_overpass(data: bytes) -> tuple[RawStation, ...]:
    """Overpass JSON (``out center``) to stations sorted by ID; tags filtered to
    ``STATION_TAG_KEYS``. Other modes, disused stations and elements without a
    position are dropped."""
    doc = json.loads(data.decode("utf-8"))
    elements = doc.get("elements") if isinstance(doc, dict) else None
    if not isinstance(elements, list):
        raise ValueError("Overpass response has no element list")
    out: list[RawStation] = []
    for el in elements:
        if not isinstance(el, dict):
            continue
        kind, ref = el.get("type"), el.get("id")
        if kind not in ("node", "way") or not isinstance(ref, int) or ref <= 0:
            continue
        where = el if kind == "node" else el.get("center")
        if not isinstance(where, dict):
            continue
        lat, lon = where.get("lat"), where.get("lon")
        if not isinstance(lat, int | float) or not isinstance(lon, int | float):
            continue
        tags = el.get("tags") or {}
        if not isinstance(tags, dict):
            continue
        kept = tuple(
            sorted(
                (str(k), str(v))
                for k, v in tags.items()
                if k in STATION_TAG_KEYS and isinstance(v, str)
            )
        )
        t: Mapping[str, str] = dict(kept)
        if t.get("station") in OTHER_MODES or t.get("disused") == "yes":
            continue
        if t.get("railway") not in ("station", "halt", "stop") and not (
            t.get("public_transport") == "station" and t.get("train") == "yes"
        ):
            continue
        out.append(RawStation(osm_id(kind, ref), float(lat), float(lon), kept))
    out.sort(key=lambda s: s.feature_id)
    return tuple(out)


def _load_manifest(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"version": MANIFEST_VERSION, "source": SOURCE, "requests": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"unsupported stations manifest: {path}")
    if not isinstance(data.get("requests"), dict):
        raise ValueError(f"stations manifest has no request table: {path}")
    return data
