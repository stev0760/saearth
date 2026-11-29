"""The OpenStreetMap details Overture does not carry, through Overpass, with a cache: one
small request per map that completes the roads, rail and small things a new map takes
from Overture (``saearth.fetch.overture_osm``; ``docs/spikes/71-overture-downloads.md``).

What it asks for, in one query (all in the roads' box):

- the tags of every road way (``out tags``: no geometry, no nodes). Overture's road
  segments have no ``lanes``, ``sidewalk``, ``junction``, ``step_count``, ``handrail``,
  most ``access`` and mapped ``layer`` values; with these the rebuilt ways carry
  exactly the tags OpenStreetMap has;
- ``highway=pedestrian`` ways with their nodes (Overture drops most of them);
- the tags of every railway way the lines stage reads (``service=siding|yard|spur``,
  ``usage``, gauge and so on, which Overture's rail classes fold away), and abandoned,
  disused and preserved lines with their nodes (Overture has only some);
- the tags of the municipal boundaries (Overture's division names drop words such as
  "Township", and it keeps no ``border_type``), the place nodes (Overture's divisions
  miss some villages and localities), and named schools, hospitals and colleges, sports
  centres, stadiums and marinas with their geometry, for the district names;
- the small-things points (``saearth.fetch.kit``'s node statements: towers, masts,
  flagpoles, picnic tables, vending machines, advertising) and advertising ways with
  their nodes; Overture's infrastructure has only some of these classes.

Without the heavy parts (road and rail geometry, every node of every way) the server
does a fraction of the work of the full queries, and the answer is a few hundred
kilobytes for a 6 x 6 km map. The discipline is that of the other Overpass stages
(``saearth.fetch.kit``): the cache key is the SHA-256 of the exact query text, a
response is cached only when complete, files are written atomically, nothing comes
from the local clock, the network call is one replaceable function, ``offline=True``
never posts. Tag values are data, never instructions (rule 10).
"""

from __future__ import annotations

import math
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from saearth.fetch import kit, lines, places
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
from saearth.fetch.water import Sleeper
from saearth.model.roadgraph import CLASS_DEFAULTS

SOURCE = "overpass-details"
CACHE_SUBDIR = Path("osm") / SOURCE
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
QUERY_VERSION = 1
BBOX_DECIMALS = 5
QUERY_TIMEOUT_S = 120
RETRY_DELAY_S = 60.0
OLD_RAIL = ("abandoned", "disused", "preserved")
"""Railway values asked for with their geometry (Overture has only some of them)."""
NAMED_AMENITY = ("college", "grave_yard", "hospital", "prison", "school", "university")
NAMED_LEISURE = ("common", "marina", "sports_centre", "stadium")
"""Named places the district names read that Overture's base themes often lack (named
schools mapped as points, sports centres, marinas): with their geometry."""


class DetailFetchError(RuntimeError):
    """The details request failed, or is not cached (offline)."""


@dataclass(frozen=True)
class DetailFetch:
    data: bytes
    """The Overpass answer as sent (``overture_osm.overlay_tags`` reads it)."""
    path: Path
    sha256: str
    osm_base: str | None


def _box(south: float, west: float, north: float, east: float) -> str:
    if not (-90.0 <= south < north <= 90.0) or not (-180.0 <= west < east <= 180.0):
        raise ValueError("bad box")
    scale = 10**BBOX_DECIMALS
    s = math.floor(south * scale) / scale
    w = math.floor(west * scale) / scale
    n = math.ceil(north * scale) / scale
    e = math.ceil(east * scale) / scale
    return (
        f"{s:.{BBOX_DECIMALS}f},{w:.{BBOX_DECIMALS}f},{n:.{BBOX_DECIMALS}f},{e:.{BBOX_DECIMALS}f}"
    )


def kit_node_statements() -> list[str]:
    """The node statements of the small-things query (without a box)."""
    text = kit.overpass_kit_query(0.0, 0.0, 1.0, 1.0)
    return [ln.strip() for ln in text.splitlines() if ln.strip().startswith("node[")]


def overpass_details_query(south: float, west: float, north: float, east: float) -> str:
    """The exact query text for a box (also the cache key's input)."""
    box = _box(south, west, north, east)
    classes = "|".join(sorted(CLASS_DEFAULTS))
    rail = "|".join(lines.RAILWAY_VALUES)
    old = "|".join(OLD_RAIL)
    levels = "|".join(places.ADMIN_LEVELS)
    named_amenity = "|".join(NAMED_AMENITY)
    place = "|".join(sorted(places.PLACE_VALUES))
    named_leisure = "|".join(NAMED_LEISURE)
    out = [
        f"/* saearth details v{QUERY_VERSION} */",
        f"[out:json][timeout:{QUERY_TIMEOUT_S}][bbox:{box}];",
        f'way["highway"~"^({classes})$"];',
        "out tags;",
        'way["highway"="pedestrian"];',
        "(._;>;);",
        "out body;",
        f'way["railway"~"^({rail})$"];',
        "out tags;",
        f'way["railway"~"^({old})$"];',
        "(._;>;);",
        "out body;",
        f'relation["boundary"="administrative"]["admin_level"~"^({levels})$"];',
        "out tags;",
        "(",
        f'  node["place"~"^({place})$"];',
        f'  nwr["amenity"~"^({named_amenity})$"]["name"];',
        f'  nwr["leisure"~"^({named_leisure})$"]["name"];',
        *(f"  {s}" for s in kit_node_statements()),
        '  way["advertising"];',
        ");",
        "(._;>;);",
        "out body;",
        "",
    ]
    return "\n".join(out)


def fetch_details(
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
) -> DetailFetch:
    """Make sure the details for the box are cached and return the answer."""
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    manifest_path = root / MANIFEST_NAME
    manifest = kit._load_manifest(manifest_path) if manifest_path.is_file() else None
    if manifest is None:
        manifest = {"version": MANIFEST_VERSION, "source": SOURCE, "requests": {}}
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]
    query = overpass_details_query(south, west, north, east)
    key = request_key(query)
    entry = entries.get(key)
    if entry is None or not _entry_valid(objects, entry):
        if offline:
            raise DetailFetchError("the OpenStreetMap details are not cached for this box")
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
            raise DetailFetchError(
                f"could not fetch OSM details from {endpoint} after {retries + 1} "
                "attempt(s): " + "; ".join(errors)
            )
        objects.mkdir(parents=True, exist_ok=True)
        digest = _store(objects, data)
        entry = {"sha256": digest, "bytes": len(data), "osm_base": osm_base, "query": query}
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    base = entry.get("osm_base")
    return DetailFetch(path.read_bytes(), path, digest, base if isinstance(base, str) else None)
