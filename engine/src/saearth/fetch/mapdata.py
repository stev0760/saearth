"""The data a new map needs, where it comes from, and fetching it into the library's
cache with progress and readable failures.

Each source is one fetch stage that already exists (``saearth.fetch.*``); this module
only lists them with their provider, licence and attribution, and calls them with the
same boxes the scans, the map picture and the map build read the cache with
(``saearth.generate.poi_inputs``, ``saearth.generate.pickup_inputs``,
``saearth.build.cached``), so that after a fetch those read everything offline: the
build itself never downloads (``build_map`` downloads one source before it starts: the
country and region of a map that lacks them). That includes the elevation a little
beyond the box (the railway planner looks past the map edge), the scenic ring's
elevation and the railway stations.

Fetches run one at a time (the public OpenStreetMap service allows few parallel
requests per client) and without the stages' long built-in retry waits. The
OpenStreetMap queries of all sources still missing are sent as one combined request
for the core and one for the scenic ring (``saearth.fetch.overpass_batch``), and the
answer is split back into each source's own cache entry, so a map costs two requests
to the public service instead of about a dozen; a query that cannot be combined, or a
combined answer that comes back incomplete, falls back to one request per source.
Before each request to the main public server its status page is read, and when it
says no slot is free the fetch waits the time it names. A busy answer
from the public Overpass service (HTTP 429, 502, 503, 504 or a timeout) is asked again
of a second public server at once, and then of both once more after a short wait shown
as progress (``patient_post``). A source that still fails is reported with why and
whether trying again can work, and what did arrive is kept in the cache, so a retry
only asks for what is missing.
"""

from __future__ import annotations

import contextlib
import hashlib
import http.client
import json
import re
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from saearth.fetch import (
    USER_AGENT,
    banks,
    buildings,
    country,
    dem,
    is_certificate_error,
    kit,
    landcover,
    lines,
    osm_details,
    overture,
    overture_buildings,
    overture_osm,
    parking,
    places,
    pois,
    props,
    ring_cover,
    roads,
    sea,
    stations,
    tls_context,
    water,
    worldcover,
)
from saearth.fetch import overpass_batch as batch
from saearth.generate.heightgrid import grid_bbox
from saearth.model.coords import LocalFrame

OVERPASS = "OpenStreetMap, through the public Overpass service (overpass-api.de)"
OVERPASS_SERVERS = (roads.ENDPOINT, "https://overpass.kumi.systems/api/interpreter")
"""Public Overpass servers, in the order they are asked; the second one is asked only
when the first is busy. Both get the same query: the box and the tags, nothing else."""
BUSY_WAIT_S = 30.0
"""How long to wait before asking the busy servers once more."""
STATUS_URL = "https://overpass-api.de/api/status"
"""The main public server's status page: free slots, or when the next one is free."""
STATUS_WAIT_MAX_S = 90.0
"""Longest wait the status page can impose before a request is sent anyway (the
server then answers busy, and the busy rule takes over)."""
RING_SOURCES = frozenset({"ring_land_cover"})
"""Sources whose query goes into the ring's combined request, not the core's."""
_BUSY = ("http 429", "http 502", "http 503", "http 504", "timed out", "timeout", "server busy")
OSM_LICENCE = "Open Database License (ODbL) 1.0"
OSM_ATTRIBUTION = "Map data © OpenStreetMap contributors, available under the ODbL"
OSM_URL = "https://www.openstreetmap.org/copyright"
OVERTURE_URL = "https://docs.overturemaps.org/attribution/"
SEA_MB_25KM = 20.0
"""What the sea's request stores for a 25 km scenic ring (measured on Astoria: every
water row of the ring's box, of which the map keeps the ocean)."""
COUNTRY_MB = 65.0
"""What the country source reads for a US map (Astoria, 2026-12-01: 64.6 MB read, 19 MB
stored), mostly the outlines of the large countries whose boxes meet the map's."""
WIDE_ELEVATION_HALF_M = 4100.0
"""The elevation source covers the box out to this (metres from the centre): the railway
planner follows lines a little past the map edge."""
COPERNICUS = "Copernicus DEM GLO-30, read from AWS Open Data (copernicus-dem-30m)"
COPERNICUS_URL = "https://registry.opendata.aws/copernicus-dem/"
COPERNICUS_LICENCE = "Copernicus DEM licence (free for any use, with attribution)"
COPERNICUS_ATTRIBUTION = (
    "Copernicus DEM, © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH "
    "2014-2018 provided under COPERNICUS by the European Union and ESA; all rights "
    "reserved"
)


@dataclass(frozen=True)
class Source:
    id: str
    label: str
    what: str
    provider: str
    url: str
    licence: str
    attribution: str
    required: bool
    estimate_mb: float
    """A rough size for a 6 x 6 km box, for the "what will be downloaded" list."""


SOURCES: tuple[Source, ...] = (
    Source(
        "elevation",
        "Elevation",
        "The shape of the ground (hills, valleys, river banks).",
        COPERNICUS,
        COPERNICUS_URL,
        COPERNICUS_LICENCE,
        COPERNICUS_ATTRIBUTION,
        False,
        31.0,
    ),
    Source(
        "ring_elevation",
        "Scenic ring elevation",
        "The shape of the land around the map, out to the scenic ring's reach.",
        COPERNICUS,
        COPERNICUS_URL,
        COPERNICUS_LICENCE,
        COPERNICUS_ATTRIBUTION,
        False,
        31.0,
    ),
    Source(
        "ring_land_cover",
        "Scenic ring land cover",
        "Where the land around the map is wooded, open, built up or water, for the "
        "scenic ring's forest.",
        OVERPASS,
        OSM_URL,
        OSM_LICENCE,
        OSM_ATTRIBUTION,
        False,
        25.0,
    ),
    Source(
        "land_cover",
        "Land cover",
        "Where the ground of the map is wooded, farmed, grass, built up or water, seen "
        "from satellite at 10 m: trees for woods the map data does not have.",
        "ESA WorldCover 10 m 2021, read from AWS Open Data (esa-worldcover)",
        "https://esa-worldcover.org/en/data-access",
        worldcover.LICENCE,
        worldcover.ATTRIBUTION,
        False,
        0.3,
    ),
    Source(
        "roads",
        "Roads",
        "Streets, roads, paths and bridges.",
        OVERPASS,
        OSM_URL,
        OSM_LICENCE,
        OSM_ATTRIBUTION,
        True,
        4.0,
    ),
    Source(
        "water",
        "Water",
        "Rivers, lakes, coastlines and streams.",
        OVERPASS,
        OSM_URL,
        OSM_LICENCE,
        OSM_ATTRIBUTION,
        True,
        1.0,
    ),
    Source(
        "sea",
        "Sea",
        "Where the sea and tidal estuaries are, out to the scenic ring's reach, so the "
        "map's water there lies at sea level.",
        "Overture Maps Foundation base release (ocean areas, closed from OpenStreetMap's "
        "coastline), read by box from its public files",
        OVERTURE_URL,
        OSM_LICENCE,
        "© OpenStreetMap contributors, Overture Maps Foundation",
        False,
        SEA_MB_25KM,
    ),
    Source(
        "buildings",
        "Building footprints",
        "The outline and height of every building.",
        "Overture Maps Foundation buildings release, read by box from its public files",
        OVERTURE_URL,
        "ODbL (OpenStreetMap and Microsoft footprints); some regions CC BY 4.0 (Google, Esri)",
        "© OpenStreetMap contributors, Overture Maps Foundation; Global ML Building "
        "Footprints licensed by Microsoft under the ODbL",
        True,
        7.0,
    ),
    Source(
        "building_tags",
        "Building details",
        "What each mapped building is (house, church, shop) and its roof.",
        OVERPASS,
        OSM_URL,
        OSM_LICENCE,
        OSM_ATTRIBUTION,
        True,
        3.0,
    ),
    Source(
        "land_use",
        "Land use and trees",
        "Woods, fields, parks, car parks, single trees and street furniture.",
        OVERPASS,
        OSM_URL,
        OSM_LICENCE,
        OSM_ATTRIBUTION,
        True,
        4.0,
    ),
    Source(
        "pois",
        "Shops and services",
        "Points of interest such as fuel stations, restaurants, police and hospitals.",
        OVERPASS,
        OSM_URL,
        OSM_LICENCE,
        OSM_ATTRIBUTION,
        True,
        0.5,
    ),
    Source(
        "places",
        "More shops and services",
        "Extra points of interest where the map data has few.",
        "Overture Maps Foundation places release, read by box from its public files",
        OVERTURE_URL,
        "CDLA Permissive 2.0 for most sources (others per source)",
        "Overture Maps Foundation (overturemaps.org), and per source as listed there",
        False,
        2.0,
    ),
    Source(
        "airfields",
        "Car parks and airfields",
        "Runways, taxiways and aprons, and larger paved areas.",
        OVERPASS,
        OSM_URL,
        OSM_LICENCE,
        OSM_ATTRIBUTION,
        False,
        0.5,
    ),
    Source(
        "railways",
        "Railways",
        "Railway lines, sidings, crossings and stations.",
        OVERPASS,
        OSM_URL,
        OSM_LICENCE,
        OSM_ATTRIBUTION,
        False,
        0.5,
    ),
    Source(
        "banks",
        "Flood banks",
        "Levees and embankments, raised as banks the elevation data cannot show.",
        OVERPASS,
        OSM_URL,
        OSM_LICENCE,
        OSM_ATTRIBUTION,
        False,
        0.1,
    ),
    Source(
        "kit",
        "Small things",
        "Power poles and lines, fences and walls, billboards, vending machines and other "
        "small things the lived-in kit places where they are mapped.",
        OVERPASS,
        OSM_URL,
        OSM_LICENCE,
        OSM_ATTRIBUTION,
        False,
        0.5,
    ),
    Source(
        "country",
        "Country and region",
        "Which country and region the map lies in (their outlines), for the side traffic "
        "drives on and the look of its buildings, road markings and signs.",
        "Overture Maps Foundation divisions release, read by box from its public files",
        OVERTURE_URL,
        OSM_LICENCE,
        "© OpenStreetMap contributors, Overture Maps Foundation",
        False,
        COUNTRY_MB,
    ),
    Source(
        "districts",
        "Districts and place names",
        "Neighbourhood and town names and their boundaries, for the map's zones.",
        OVERPASS,
        OSM_URL,
        OSM_LICENCE,
        OSM_ATTRIBUTION,
        False,
        0.5,
    ),
)
DETAILS = Source(
    "details",
    "Road and rail details",
    "Lane counts, sidewalks, steps, side tracks and small things such as masts and "
    "picnic tables: the OpenStreetMap details the Overture files do not carry, in one "
    "small request. Only for maps whose roads come from Overture.",
    OVERPASS,
    OSM_URL,
    OSM_LICENCE,
    OSM_ATTRIBUTION,
    False,
    0.5,
)
"""The small Overpass request that completes the layers read from Overture (only for
maps whose data source is ``overture``; ``saearth.fetch.osm_details``)."""
SOURCE_IDS = tuple(s.id for s in SOURCES)
ALL_SOURCE_IDS = (*SOURCE_IDS, DETAILS.id)
OSM_SOURCE_IDS = frozenset({s.id for s in SOURCES if s.provider == OVERPASS} | {DETAILS.id})
"""Sources fetched by Overpass queries (some answered from Overture for an Overture map)."""
"""Every source id a fetch can be asked for (``only``)."""

OVERTURE = "overture"
OVERPASS_ONLY = "overpass"
DATA_SOURCES = (OVERTURE, OVERPASS_ONLY)
"""Where a map's OpenStreetMap layers come from (pinned per map in its recipe, setting
``map_data``): ``overture`` reads roads, rail, water, land use, power lines, fences and
place names from the Overture release files (OpenStreetMap's data, kept with its ids)
and the scenic ring's land cover from ESA WorldCover, and asks the public Overpass
service only for what those lack (``OVERTURE_GAPS``); ``overpass`` is how every map was
fetched before (spike 71), and stays so for maps already fetched that way."""
OVERTURE_SERVED = frozenset({"roads", "water", "land_use", "railways", "kit", "districts"})
"""Sources whose OpenStreetMap queries are answered from Overture rows (one stage query
each, except the stations query of ``railways``, which still goes to Overpass)."""
CONVERTED_QUERIES = frozenset(
    {
        "saearth roads",
        "saearth water",
        "saearth props",
        "saearth lines",
        "saearth kit",
        "saearth places",
    }
)
"""The stage queries the Overture converter answers, by the name in their first line."""
REFINED_BY_DETAILS = frozenset({"saearth roads", "saearth lines", "saearth kit"})
"""Converted answers that take OpenStreetMap's own tags from the details request."""
OVERTURE_GAPS = (
    "building details (what each building is, its roof, its address), shops and services, "
    "car parks and airfields, railway stations, flood banks, and, in the small details "
    "request, the road tags Overture does not carry (lanes, sidewalks, steps), side "
    "tracks and old lines, and small things such as masts, picnic tables and advertising"
)
"""What a map whose data comes from Overture still asks of the public Overpass service."""
OVERTURE_PAD_M = country.PAD_M
"""The Overture rows are read once for a box this far past the core: it holds every
stage's own box (the place names' is the widest). The country source reads the same
division-area request, so one cached answer serves both."""
OVERTURE_PROVIDER = (
    "OpenStreetMap, read from the Overture Maps Foundation release files "
    "(details from OpenStreetMap through Overpass)"
)
WORLDCOVER_PROVIDER = "ESA WorldCover 10 m 2021, read from AWS Open Data (esa-worldcover)"


def _offline_post(url: str, body: bytes) -> bytes:
    del body
    raise OSError(f"offline: not cached ({url})")


def _offline_get(url: str, byte_range: tuple[int, int] | None = None) -> bytes:
    del byte_range
    raise OSError(f"offline: not cached ({url})")


def _offline_download(url: str, dest: Path) -> bool:
    del dest
    raise OSError(f"offline: not cached ({url})")


def _no_sleep(seconds: float) -> None:
    del seconds


def is_busy(exc: BaseException) -> bool:
    """Whether an error says the service is busy (worth asking again), not that the
    query or the network is wrong."""
    text = str(exc).lower()
    return any(code in text for code in _BUSY)


def patient_post(
    post: Callable[[str, bytes], bytes],
    say: Callable[[str], None],
    *,
    sleep: Callable[[float], None] = time.sleep,
    servers: Sequence[str] = OVERPASS_SERVERS,
    wait_s: float = BUSY_WAIT_S,
    status: Callable[..., bytes] | None = None,
) -> Callable[[str, bytes], bytes]:
    """``post`` that rides out a busy public Overpass: on a busy answer it asks the
    other server at once, then waits ``wait_s`` (counting down through ``say``, which
    may raise to stop) and asks both once more. Other errors, and requests to other
    addresses, pass straight through. When every try is busy the last error is raised
    with all of them in its text. ``status``: a GET for the main server's status page
    (``status_wait``), read before each request to that server; None: not read."""

    def call(url: str, body: bytes) -> bytes:
        if url not in servers:
            return post(url, body)
        order = [url, *(s for s in servers if s != url)]
        plan = [(s, 0.0) for s in order] + [
            (s, wait_s if k == 0 else 0.0) for k, s in enumerate(order)
        ]
        errors: list[str] = []
        for server, wait in plan:
            if wait > 0:
                _count_down(wait, say, sleep)
            if status is not None and server == STATUS_SERVER:
                status_wait(status, say, sleep)
            try:
                return post(server, body)
            except OSError as exc:
                if not is_busy(exc):
                    raise
                errors.append(f"{_host(server)}: {exc}")
                say(f"{_host(server)} is busy")
        raise OSError("every public server was busy: " + "; ".join(errors))

    return call


STATUS_SERVER = OVERPASS_SERVERS[0]
_SLOTS_FREE = re.compile(r"^(\d+) slots? available now", re.MULTILINE)
_SLOT_AFTER = re.compile(r"in (\d+) seconds?", re.MULTILINE)


def status_delay(text: str) -> float:
    """Seconds the status page asks us to wait before the next request (0: a slot is
    free, or the page says nothing we understand)."""
    free = _SLOTS_FREE.search(text)
    if free is not None and int(free.group(1)) > 0:
        return 0.0
    waits = [int(m.group(1)) for m in _SLOT_AFTER.finditer(text)]
    return float(min(waits)) if waits else 0.0


def status_wait(
    get: Callable[[str], bytes],
    say: Callable[[str], None],
    sleep: Callable[[float], None] = time.sleep,
    url: str = STATUS_URL,
) -> float:
    """Read the status page and wait (counting down) until it says a slot is free, at
    most ``STATUS_WAIT_MAX_S``. A page that cannot be read is ignored. Returns the
    wait."""
    try:
        text = get(url).decode("utf-8", "replace")
    except (OSError, ValueError):
        return 0.0
    wait = min(status_delay(text), STATUS_WAIT_MAX_S)
    if wait > 0:
        left = round(wait)
        while left > 0:
            say(f"the OpenStreetMap service has no free slot; asking in {left} s")
            step = min(5, left)
            sleep(step)
            left -= step
    return wait


def _count_down(seconds: float, say: Callable[[str], None], sleep: Callable[[float], None]) -> None:
    left = round(seconds)
    while left > 0:
        say(f"the OpenStreetMap service is busy; asking again in {left} s")
        step = min(5, left)
        sleep(step)
        left -= step


def _host(url: str) -> str:
    return url.split("//", 1)[-1].split("/", 1)[0]


@dataclass(frozen=True)
class Network:
    """The network functions the stages use; replaced in tests."""

    post: Callable[[str, bytes], bytes] = roads.http_post
    get: Callable[..., bytes] = overture_buildings.http_get
    download: Callable[[str, Path], bool] = dem.http_download
    status: Callable[[str], bytes] | None = None
    """GET of the public Overpass server's status page (short timeout); None: the page
    is not read. ``fetch`` sets it for the real network only."""


STATUS_TIMEOUT_S = 10.0


def http_status_get(url: str) -> bytes:
    """One short GET of a status page (the busy public server may not answer it)."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(
            request, timeout=STATUS_TIMEOUT_S, context=tls_context()
        ) as response:
            data: bytes = response.read()
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError) as exc:
        raise OSError(f"status page unavailable: {exc}") from exc
    return data


OFFLINE = Network(_offline_post, _offline_get, _offline_download)


def _run(
    source_id: str,
    cache_dir: Path,
    frame: LocalFrame,
    extent: tuple[float, float],
    net: Network,
    release: str,
    ring_km: float = 0.0,
) -> None:
    """Fetch (or find in the cache) one source. Raises the stage's error."""
    quiet: dict[str, Any] = {"sleep": _no_sleep, "retries": 0}
    offline = net is OFFLINE
    if source_id == "elevation":
        wide = (min(extent[0], -WIDE_ELEVATION_HALF_M), max(extent[1], WIDE_ELEVATION_HALF_M))
        dem.fetch_dem(cache_dir, *grid_bbox(frame, extent), download=net.download)
        dem.fetch_dem(cache_dir, *grid_bbox(frame, wide), download=net.download)
    elif source_id == "ring_elevation":
        if ring_km > 0:
            ring = (-ring_km * 1000.0, ring_km * 1000.0)
            dem.fetch_dem(cache_dir, *grid_bbox(frame, ring), download=net.download)
    elif source_id == "ring_land_cover":
        if ring_km > 0:
            landcover.fetch_landcover(
                cache_dir,
                *landcover.ring_bbox(frame, ring_km),
                post=net.post,
                offline=offline,
                **quiet,
            )
    elif source_id == "land_cover":
        worldcover.fetch_worldcover(
            cache_dir, *land_cover_bbox(frame, extent), get=net.get, offline=offline
        )
    elif source_id == "roads":
        roads.fetch_roads(cache_dir, *roads.roads_bbox(frame, extent), post=net.post)
    elif source_id == "water":
        water.fetch_water(cache_dir, *roads.roads_bbox(frame, extent), post=net.post, **quiet)
    elif source_id == "sea":
        sea.fetch_sea(
            cache_dir,
            *sea.sea_bbox(frame, extent, ring_km),
            release=release,
            get=net.get,
            offline=offline,
        )
    elif source_id == "country":
        country.fetch_divisions(
            cache_dir,
            *country.country_bbox(frame, extent),
            release=release,
            get=net.get,
            offline=offline,
        )
    elif source_id == "buildings":
        overture_buildings.fetch_overture_buildings(
            cache_dir, *buildings.buildings_bbox(frame, extent), release=release, get=net.get
        )
    elif source_id == "building_tags":
        buildings.fetch_buildings(
            cache_dir, *buildings.buildings_bbox(frame, extent), post=net.post, **quiet
        )
    elif source_id == "land_use":
        props.fetch_props(cache_dir, *props.props_bbox(frame, extent), post=net.post, **quiet)
    elif source_id == "pois":
        pois.fetch_osm_pois(
            cache_dir, *pois.pois_bbox(frame, extent), post=net.post, offline=offline, **quiet
        )
    elif source_id == "places":
        pois.fetch_overture_places(
            cache_dir,
            *pois.pois_bbox(frame, extent),
            release=release,
            get=net.get,
            offline=offline,
        )
    elif source_id == "airfields":
        parking.fetch_sites(cache_dir, *parking.sites_bbox(frame, extent), post=net.post, **quiet)
    elif source_id == "railways":
        lines.fetch_lines(
            cache_dir, *roads.roads_bbox(frame, extent), post=net.post, offline=offline, **quiet
        )
        stations.fetch_stations(
            cache_dir, *roads.roads_bbox(frame, extent), post=net.post, offline=offline, **quiet
        )
    elif source_id == "details":
        osm_details.fetch_details(
            cache_dir, *roads.roads_bbox(frame, extent), post=net.post, offline=offline, **quiet
        )
    elif source_id == "banks":
        banks.fetch_banks(
            cache_dir, *roads.roads_bbox(frame, extent), post=net.post, offline=offline, **quiet
        )
    elif source_id == "kit":
        kit.fetch_kit(
            cache_dir, *roads.roads_bbox(frame, extent), post=net.post, offline=offline, **quiet
        )
    elif source_id == "districts":
        places.fetch_places(cache_dir, *places.places_bbox(frame, extent), post=net.post, **quiet)
    else:
        raise KeyError(source_id)


def land_cover_bbox(
    frame: LocalFrame, extent: tuple[float, float]
) -> tuple[float, float, float, float]:
    """The box the core's land cover is read for: the core plus 50 m."""
    return roads.roads_bbox(frame, extent, pad_m=50.0)


def _extent(core_km: float) -> tuple[float, float]:
    half = core_km * 500.0
    return (-half, half)


def elevation_tiles(frame: LocalFrame, extent: tuple[float, float]) -> list[str]:
    return [dem.tile_name(lat, lon) for lat, lon in dem.tiles_for_bbox(*grid_bbox(frame, extent))]


def is_cached(
    source_id: str,
    cache_dir: Path,
    frame: LocalFrame,
    extent: tuple[float, float],
    release: str,
    *,
    ring_km: float = 0.0,
) -> bool:
    if source_id == "country":
        # The manifest says it; reading the rows (tens of MB) is not needed.
        return country.cached_digest(cache_dir, frame, extent, release) is not None
    try:
        _run(source_id, cache_dir, frame, extent, OFFLINE, release, ring_km)
    except Exception:  # any failure offline means: not (fully) cached
        return False
    return True


def _estimate(
    source: Source, frame: LocalFrame, extent: tuple[float, float], ring_km: float
) -> float:
    if source.id == "elevation":
        return source.estimate_mb * len(elevation_tiles(frame, extent))
    if source.id == "ring_elevation":
        if ring_km <= 0:
            return 0.0
        ring = elevation_tiles(frame, (-ring_km * 1000.0, ring_km * 1000.0))
        return source.estimate_mb * len(set(ring) - set(elevation_tiles(frame, extent)))
    if source.id == "sea":
        reach = ring_km if ring_km > 0 else (extent[1] - extent[0]) / 2000.0
        return source.estimate_mb * (reach / 25.0) ** 2
    if source.id == "country":
        return source.estimate_mb  # the outlines of the country, not the map's area
    if source.id == "ring_land_cover":
        # The estimate is for a 20 km ring (a 40 km box), rural land.
        return source.estimate_mb * (ring_km / 20.0) ** 2 if ring_km > 0 else 0.0
    return source.estimate_mb * ((extent[1] - extent[0]) / 6000.0) ** 2


def sources_for(data_source: str) -> tuple[Source, ...]:
    """The sources a map with this data source has, each with the provider, licence and
    size it really comes with: for ``overture``, the converted layers name Overture
    (OpenStreetMap's data, ODbL) and the ring's land cover names ESA WorldCover."""
    if data_source not in DATA_SOURCES:
        raise ValueError(f"unknown map data source {data_source!r}; use one of {DATA_SOURCES}")
    if data_source == OVERPASS_ONLY:
        return SOURCES
    out = []
    for s in SOURCES:
        if s.id in OVERTURE_SERVED:
            mb = {
                "roads": 4.0,
                "water": 3.0,
                "land_use": 5.0,
                "railways": 1.0,
                "kit": 1.0,
                "districts": 6.0,
            }[s.id]
            s = replace(
                s,
                provider=OVERTURE_PROVIDER,
                url=OVERTURE_URL,
                attribution="© OpenStreetMap contributors, Overture Maps Foundation",
                estimate_mb=mb,
            )
        elif s.id == "ring_land_cover":
            s = replace(
                s,
                provider=WORLDCOVER_PROVIDER,
                url="https://esa-worldcover.org/en/data-access",
                licence=worldcover.LICENCE,
                attribution=worldcover.ATTRIBUTION,
                estimate_mb=1.5,
            )
        out.append(s)
        if s.id == "railways":
            out.append(DETAILS)
    return tuple(out)


def describe(
    cache_dir: Path,
    lat: float,
    lon: float,
    core_km: float,
    release: str,
    ring_km: float = 0.0,
    data_source: str = OVERPASS_ONLY,
) -> list[dict[str, Any]]:
    """Every source with its provider, licence, attribution, size estimate and whether
    the library's cache already holds it for this area. ``ring_km``: the scenic ring's
    reach (its elevation is a source of its own; 0: no ring). ``data_source``: the
    map's (``DATA_SOURCES``)."""
    frame = LocalFrame(lat, lon)
    extent = _extent(core_km)
    out = []
    for s in sources_for(data_source):
        cached = is_cached(s.id, cache_dir, frame, extent, release, ring_km=ring_km)
        estimate = _estimate(s, frame, extent, ring_km)
        out.append(
            {
                "id": s.id,
                "label": s.label,
                "what": s.what,
                "provider": s.provider,
                "url": s.url,
                "licence": s.licence,
                "attribution": s.attribution,
                "required": s.required,
                "estimate_mb": round(estimate, 1),
                "cached": cached,
            }
        )
    return out


@dataclass(frozen=True)
class Outcome:
    id: str
    state: str
    """"cached" (already there), "fetched", "failed"."""
    message: str = ""
    why: str = ""
    fix: str = ""
    detail: str = ""
    retryable: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "state": self.state,
            "message": self.message,
            "why": self.why,
            "fix": self.fix,
            "detail": self.detail,
            "retryable": self.retryable,
        }


def explain_failure(source: Source, exc: BaseException) -> Outcome:
    """Turn a stage's error into words for the user."""
    text = str(exc)
    lower = text.lower()
    public_osm = source.provider == OVERPASS
    if lower.startswith("old copy"):
        return Outcome(
            source.id,
            "failed",
            f"{source.label}: the service answered from an old copy",
            "The second public OpenStreetMap server answered with data months out of date; "
            "it is not used. The roads use the Overture attributes until the details come.",
            "Press Try again later, when the main server has a free slot.",
            text,
            True,
        )
    if "http 429" in lower or "rate limited" in lower:
        why = "The public map service asked us to slow down: too many requests right now."
        fix = "Wait a minute or two, then press Try again. What already arrived is kept."
        return Outcome(
            source.id, "failed", f"{source.label}: the service is busy", why, fix, text, True
        )
    if any(
        code in lower
        for code in ("http 504", "http 503", "http 502", "server busy", "timed out", "timeout")
    ):
        why = (
            "The public OpenStreetMap service is shared by everyone and is often busy; "
            "it did not answer in time."
            if public_osm
            else "The data service did not answer in time."
        )
        fix = "Try again in a few minutes. What already arrived is kept."
        return Outcome(
            source.id, "failed", f"{source.label}: the service is busy", why, fix, text, True
        )
    if is_certificate_error(text):
        # Before the plain no-connection case: its text also says the network is
        # unavailable, but the connection did reach the service.
        return Outcome(
            source.id,
            "failed",
            f"{source.label}: the secure connection was refused",
            "The data service's security certificate could not be checked on this computer.",
            "Check that the computer's date and time are right; security software that "
            "scans web traffic can also cause this. Then press Try again. If it keeps "
            "failing, use the newest version of SAndbox Earth.",
            text,
            True,
        )
    if "network unavailable" in lower or "getaddrinfo" in lower or "urlopen error" in lower:
        return Outcome(
            source.id,
            "failed",
            f"{source.label}: no connection",
            "The computer could not reach the data service.",
            "Check the internet connection, then press Try again.",
            text,
            True,
        )
    if "incomplete result" in lower or "incomplete response" in lower or "short range" in lower:
        return Outcome(
            source.id,
            "failed",
            f"{source.label}: the answer was cut short",
            "The service sent an incomplete answer, which is not kept.",
            "Press Try again.",
            text,
            True,
        )
    if source.id == "elevation" and "404" in lower:
        return Outcome(
            source.id,
            "failed",
            "Elevation: no tile for part of this area",
            "Copernicus has no public elevation tile there (open sea, or a country whose "
            "tiles are not public).",
            "The map can still be drawn; the ground is treated as flat where data is missing.",
            text,
            False,
        )
    return Outcome(
        source.id,
        "failed",
        f"{source.label}: could not be fetched",
        "The data service answered with something the tool did not expect.",
        "Press Try again. If it keeps failing, report it with the details.",
        text,
        True,
    )


def capture_queries(
    source_id: str,
    frame: LocalFrame,
    extent: tuple[float, float],
    release: str,
    ring_km: float = 0.0,
) -> list[str]:
    """The Overpass query texts a source's stage sends, found by running it against a
    throwaway cache with a recording post (no network, the real cache untouched)."""
    seen: list[str] = []
    net = Network(batch.recorder(seen), _offline_get, _offline_download)
    # A stage that stops early has still told us its queries.
    with (
        tempfile.TemporaryDirectory(prefix="saearth-capture-") as tmp,
        contextlib.suppress(Exception),
    ):
        _run(source_id, Path(tmp), frame, extent, net, release, ring_km)
    return seen


@dataclass
class _Batch:
    """The combined requests' answers: query text -> that query's own answer, and the
    error of a group whose request failed (source id -> error)."""

    answers: dict[str, bytes]
    failed: dict[str, BaseException]
    requests: int = 0


def _fetch_batched(
    missing: Sequence[Source],
    frame: LocalFrame,
    extent: tuple[float, float],
    release: str,
    ring_km: float,
    post: Callable[[str, bytes], bytes],
    progress: Callable[[float, str], None],
    skip: frozenset[str] = frozenset(),
) -> _Batch:
    """Send the queries of the missing OpenStreetMap sources as one request per group
    (core, ring) and split the answers per query. A group with a single query is left to
    its stage; an answer that cannot be split leaves its group to the stages too.
    ``skip``: queries answered otherwise (from Overture), left out."""
    groups: dict[str, list[tuple[str, batch.Part]]] = {"core": [], "ring": []}
    for source in missing:
        if source.id not in OSM_SOURCE_IDS:
            continue
        group = "ring" if source.id in RING_SOURCES else "core"
        for query in capture_queries(source.id, frame, extent, release, ring_km):
            if query in skip:
                continue
            part = batch.parse_query(query)
            if part is not None:
                groups[group].append((source.id, part))
    out = _Batch({}, {})
    for group, members in groups.items():
        parts = [p for _, p in members]
        if len(parts) < 2:
            continue
        ids = sorted({sid for sid, _ in members})
        progress(
            0.0,
            f"OpenStreetMap data ({group}, {len(ids)} sources): one request to "
            f"{_host(OVERPASS_SERVERS[0])}",
        )
        out.requests += 1
        try:
            data = post(OVERPASS_SERVERS[0], batch.encode(batch.combine(parts, group)))
            split = batch.split_answer(data, len(parts))
        except batch.BatchError as exc:
            # Incomplete or unreadable: each source asks on its own, as before.
            progress(0.0, f"OpenStreetMap data ({group}): {exc}; asking per source")
            continue
        except OSError as exc:
            # Busy after every retry, or no network: asking a dozen more times now
            # would only add load; each source reports it and can be tried again.
            for sid in ids:
                out.failed[sid] = exc
            continue
        for part, answer in zip(parts, split, strict=True):
            out.answers[part.query] = answer
    return out


def _title(query: str) -> str:
    """``saearth roads`` from a stage query's first line ``/* saearth roads v1 */``."""
    first = query.lstrip().split("\n", 1)[0]
    match = re.match(r"^/\* (saearth [a-z ]+?) v\d+ \*/$", first)
    return match.group(1) if match else ""


def _cache_entry(cache_dir: Path, query: str) -> tuple[Path, str, dict[str, Any]] | None:
    """The OpenStreetMap stage cache entry for a query: (manifest, key, entry)."""
    key = hashlib.sha256(query.encode("utf-8")).hexdigest()
    for manifest in sorted((cache_dir / "osm").glob("*/manifest.json")):
        try:
            doc = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        entry = (doc.get("requests") or {}).get(key)
        if isinstance(entry, dict):
            return manifest, key, entry
    return None


def entry_source(cache_dir: Path, query: str) -> str | None:
    """Where a cached stage answer came from: its data timestamp (``osm_base``), which
    is ``overture:<release>`` (``+osm:<time>`` with the details), ``worldcover:...``, or
    an Overpass time; None when the query is not cached."""
    found = _cache_entry(cache_dir, query)
    if found is None:
        return None
    base = found[2].get("osm_base")
    return str(base) if base is not None else ""


def map_data_source(cache_dir: Path, lat: float, lon: float, core_km: float, release: str) -> str:
    """The data source a map should be pinned to when it has none yet: ``overpass``
    when its roads are already cached from Overpass (a map fetched before spike 71: it
    keeps its data and ids), else ``overture``."""
    frame = LocalFrame(lat, lon)
    for query in capture_queries("roads", frame, _extent(core_km), release):
        base = entry_source(cache_dir, query)
        if base is not None and not base.startswith("overture:"):
            return OVERPASS_ONLY
    return OVERTURE


def _drop_entry(cache_dir: Path, query: str) -> None:
    """Forget one stage cache entry (the stored answer stays on disk, unreferenced)."""
    found = _cache_entry(cache_dir, query)
    if found is None:
        return
    manifest, key, _ = found
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    doc["requests"].pop(key, None)
    roads._write_json_atomic(manifest, doc)


@dataclass
class _Conversion:
    """Answers made from Overture rows (and WorldCover for the ring), by query."""

    answers: dict[str, bytes] = field(default_factory=dict)
    queries: dict[str, str] = field(default_factory=dict)
    """Converted query -> its source id."""
    store: overture_osm.OsmStore | None = None
    ring_query: str | None = None
    notes: list[str] = field(default_factory=list)


def overture_rows(
    cache_dir: Path,
    frame: LocalFrame,
    extent: tuple[float, float],
    release: str,
    get: Callable[..., bytes],
    progress: Callable[[float, str], None] | None = None,
    *,
    offline: bool = False,
) -> dict[str, tuple[dict[str, Any], ...]]:
    """Every Overture type the converter reads, for the map's box (four at a time; each
    type is cached on its own). Raises ``OvertureTypeError`` when one cannot be read."""
    box = roads.roads_bbox(frame, extent, pad_m=OVERTURE_PAD_M)

    def one(kind: str) -> tuple[str, tuple[dict[str, Any], ...], int]:
        found = overture.fetch_overture(
            cache_dir, kind, *box, release=release, get=get, offline=offline
        )
        return kind, found.data.rows, found.bytes_read

    out: dict[str, tuple[dict[str, Any], ...]] = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for kind, rows, read in pool.map(one, overture_osm.STORE_TYPES):
            out[kind] = rows
            if progress is not None:
                progress(0.0, f"Overture {kind}: {len(rows)} rows ({read / 1e6:.1f} MB read)")
    return out


def _converted_queries(
    frame: LocalFrame,
    extent: tuple[float, float],
    release: str,
    ring_km: float,
    missing: Sequence[Source],
) -> dict[str, str]:
    """The missing sources' stage queries the converters answer: query -> source id."""
    out: dict[str, str] = {}
    ids = {s.id for s in missing}
    for sid in sorted(ids & OVERTURE_SERVED):
        for query in capture_queries(sid, frame, extent, release, ring_km):
            if _title(query) in CONVERTED_QUERIES:
                out[query] = sid
    if "ring_land_cover" in ids and ring_km > 0:
        for query in capture_queries("ring_land_cover", frame, extent, release, ring_km):
            out[query] = "ring_land_cover"
    return out


def _read_conversion(
    plan: _Conversion,
    cache_dir: Path,
    frame: LocalFrame,
    extent: tuple[float, float],
    release: str,
    ring_km: float,
    net: Network,
    progress: Callable[[float, str], None],
) -> None:
    """Read the Overture rows (into ``plan.store``) and the ring's WorldCover (into its
    answer). What cannot be read is taken out of ``plan.queries``: those queries go to
    Overpass one by one, as before."""
    ring = [q for q, sid in plan.queries.items() if sid == "ring_land_cover"]
    if len(ring) < len(plan.queries):
        progress(0.0, "Map data: reading the Overture files for this area")
        try:
            rows = overture_rows(cache_dir, frame, extent, release, net.get, progress)
        except Exception as exc:  # any failure: these sources go to Overpass instead
            for q in [q for q, sid in plan.queries.items() if sid != "ring_land_cover"]:
                del plan.queries[q]
            plan.notes.append(f"the Overture files could not be read ({exc}); asked Overpass")
            progress(0.0, f"Map data: {plan.notes[-1]}")
        else:
            plan.store, stats = overture_osm.build_store(rows)
            if stats.gaps:
                plan.notes.append(f"{stats.gaps} roads or railways come in pieces")
    if ring:
        progress(0.0, "Scenic ring land cover: reading ESA WorldCover")
        try:
            found = worldcover.fetch_worldcover(
                cache_dir, *landcover.ring_bbox(frame, ring_km), get=net.get
            )
        except Exception as exc:  # the ring then asks Overpass, as before
            del plan.queries[ring[0]]
            plan.notes.append(f"WorldCover could not be read for the ring ({exc})")
        else:
            plan.ring_query = ring[0]
            plan.answers[ring[0]] = ring_cover.ring_answer(found.data, frame, ring_km)


def fetch(
    cache_dir: Path,
    lat: float,
    lon: float,
    core_km: float,
    release: str,
    *,
    only: Sequence[str] | None = None,
    progress: Callable[[float, str], None],
    net: Network | None = None,
    ring_km: float = 0.0,
    sleep: Callable[[float], None] = time.sleep,
    combine: bool = True,
    data_source: str = OVERPASS_ONLY,
) -> list[Outcome]:
    """Fetch every source (or the ``only`` ones) that is not cached yet, one at a time.
    ``sleep`` is the wait between tries of a busy server (replaced in tests).
    ``combine``: send the OpenStreetMap queries as combined requests (the module
    text); False sends one request per source, as before. ``data_source``: the map's
    (``DATA_SOURCES``); with ``overture`` the converted layers come from the Overture
    files and the ring's land cover from WorldCover, and only ``OVERTURE_GAPS`` go to
    Overpass (with today's path as the fallback when those files cannot be read)."""
    net = net or Network(status=http_status_get)
    frame = LocalFrame(lat, lon)
    extent = _extent(core_km)
    sources = sources_for(data_source)
    chosen = [s for s in sources if only is None or s.id in only]
    online = net is not OFFLINE
    if data_source == OVERTURE and online:
        _refine_later(cache_dir, frame, extent, release, ring_km, {s.id for s in chosen})
    cached = {
        s.id: is_cached(s.id, cache_dir, frame, extent, release, ring_km=ring_km) for s in chosen
    }
    missing = [s for s in chosen if not cached[s.id]]
    plan = _Conversion()
    if data_source == OVERTURE and online:
        plan.queries = _converted_queries(frame, extent, release, ring_km, missing)
    planned = dict(plan.queries)
    refined = any(_title(q) in REFINED_BY_DETAILS for q in plan.queries)
    details = DETAILS
    want_details = refined and not is_cached("details", cache_dir, frame, extent, release)
    lock = threading.Lock()

    def said(frac: float, text: str) -> None:
        with lock:
            progress(frac, text)

    batched = _Batch({}, {})
    # The one Overpass request and the Overture and WorldCover reads go at the same
    # time: they do not depend on each other, and the request is the longest wait.
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = None
        if combine and online:

            def say_batch(text: str) -> None:
                said(0.0, f"OpenStreetMap data: {text}")

            asked = [s for s in missing if s.id != "details"]
            asked += [details] if want_details else []
            future = pool.submit(
                _fetch_batched,
                asked,
                frame,
                extent,
                release,
                ring_km,
                patient_post(net.post, say_batch, sleep=sleep, status=net.status),
                said,
                frozenset(plan.queries),
            )
        if plan.queries:
            _read_conversion(plan, cache_dir, frame, extent, release, ring_km, net, said)
        early: dict[str, BaseException] = {}
        if future is not None and data_source == OVERTURE:
            # The other files (elevation, footprints, places) while Overpass answers.
            for source in missing:
                if source.id in OSM_SOURCE_IDS:
                    continue
                said(0.0, f"{source.label}: downloading")
                try:
                    _run(source.id, cache_dir, frame, extent, net, release, ring_km)
                except Exception as exc:  # reported, or tried again, in the loop below
                    if type(exc).__name__ == "Cancelled":
                        raise
                    early[source.id] = exc
        if future is not None:
            batched = future.result()
    fallen = [q for q in planned if q not in plan.queries]
    if fallen and combine and online:
        # The Overture files could not be read: those stages ask Overpass, together.
        ids = {planned[q] for q in fallen}
        again = [s for s in missing if s.id in ids]
        rest = frozenset(
            q
            for s in again
            for q in capture_queries(s.id, frame, extent, release, ring_km)
            if q not in fallen
        )
        second = _fetch_batched(
            again,
            frame,
            extent,
            release,
            ring_km,
            patient_post(
                net.post,
                lambda t: said(0.0, f"OpenStreetMap data: {t}"),
                sleep=sleep,
                status=net.status,
            ),
            said,
            rest,
        )
        batched.answers.update(second.answers)
        batched.failed.update(second.failed)
    if plan.store is not None:
        _convert(
            cache_dir, frame, extent, release, net, plan, batched, want_details, sleep, progress
        )
    answers = {**batched.answers, **plan.answers}
    results: list[Outcome] = []
    for k, source in enumerate(chosen):
        base = k / len(chosen)
        if source.id in batched.failed:
            results.append(explain_failure(source, batched.failed[source.id]))
            continue
        if cached[source.id]:
            results.append(Outcome(source.id, "cached", f"{source.label}: already downloaded"))
            continue
        if source.id in early:
            results.append(explain_failure(source, early[source.id]))
            continue
        if source.id == "details" and not want_details:
            msg = f"{source.label}: not needed (no roads were read from the Overture files)"
            results.append(Outcome(source.id, "fetched", msg))
            continue
        own = [q for q, sid in plan.queries.items() if sid == source.id]
        where = source.provider.split(",")[0]
        if own and source.id == "ring_land_cover":
            where = "ESA WorldCover"
        elif own:
            where = "the Overture files"
        progress(base, f"{source.label}: downloading from {where}")
        here = net
        if online:

            def say(text: str, base: float = base, label: str = source.label) -> None:
                progress(base, f"{label}: {text}")

            patient = patient_post(net.post, say, sleep=sleep, status=net.status)
            here = replace(net, post=batch.replaying(answers, patient))
        try:
            _run(source.id, cache_dir, frame, extent, here, release, ring_km)
        except Exception as exc:  # every stage error is reported, the others still run
            if type(exc).__name__ == "Cancelled":
                raise  # the caller pressed Stop during a wait
            results.append(explain_failure(source, exc))
            continue
        message = f"{source.label}: downloaded"
        if own:
            message += f" from {where}"
        results.append(Outcome(source.id, "fetched", message))
    for note in plan.notes:
        progress(1.0, f"Map data: {note}")
    progress(1.0, "done")
    return results


def _convert(
    cache_dir: Path,
    frame: LocalFrame,
    extent: tuple[float, float],
    release: str,
    net: Network,
    plan: _Conversion,
    batched: _Batch,
    want_details: bool,
    sleep: Callable[[float], None],
    progress: Callable[[float, str], None],
) -> None:
    """Fetch the details (from the combined answer, else alone), put them onto the
    store, and answer every converted query from it."""
    assert plan.store is not None
    found: osm_details.DetailFetch | None = None
    if want_details and "details" not in batched.failed:

        def say(text: str) -> None:
            progress(0.0, f"Road and rail details: {text}")

        patient = patient_post(net.post, say, sleep=sleep, status=net.status)
        try:
            found = osm_details.fetch_details(
                cache_dir,
                *roads.roads_bbox(frame, extent),
                post=batch.replaying(batched.answers, patient),
                sleep=_no_sleep,
                retries=0,
            )
        except osm_details.DetailFetchError as exc:
            batched.failed["details"] = exc
    elif not want_details:
        with contextlib.suppress(osm_details.DetailFetchError):
            found = osm_details.fetch_details(
                cache_dir, *roads.roads_bbox(frame, extent), offline=True
            )
    if found is not None and stale_details(found.osm_base, release):
        # A mirror months behind answered: its tags would undo newer mapping on the
        # Overture geometry. Forget it; the next download asks again.
        plan.notes.append(
            f"the OpenStreetMap service answered from an old copy ({found.osm_base}); the "
            "road and rail details were left out (try again later)"
        )
        details_query = osm_details.overpass_details_query(*roads.roads_bbox(frame, extent))
        _drop_entry(cache_dir, details_query)
        batched.answers.pop(details_query, None)
        batched.failed["details"] = OSError(
            f"old copy: the server's data is of {found.osm_base}, months older than the "
            "Overture files"
        )
        found = None
    if found is not None:
        tagged, added = overture_osm.overlay_tags(plan.store, found.data)
        progress(0.0, f"Road and rail details: {tagged} ways with OSM tags, {added} ways added")
    else:
        plan.notes.append(
            "roads, railways and small things use the Overture attributes only until the "
            "road and rail details arrive (try again later)"
        )
    plain = f"overture:{release}"
    refined = f"{plain}+osm:{found.osm_base}" if found is not None else plain
    for query in plan.queries:
        if query == plan.ring_query:
            continue
        label = refined if _title(query) in REFINED_BY_DETAILS else plain
        plan.answers[query] = overture_osm.answer(plan.store, query, release, label)


STALE_DAYS = 60
"""An Overpass answer whose data is this much older than the Overture release is a
stale mirror (spike 55 measured one six months behind; spike 71 saw it answer)."""


def stale_details(osm_base: str | None, release: str) -> bool:
    """Whether a details answer's data time is too old to put onto this release."""
    import datetime as dt

    try:
        data = dt.date.fromisoformat(str(osm_base)[:10])
        rel = dt.date.fromisoformat(release[:10])
    except ValueError:
        return False
    return (rel - data).days > STALE_DAYS


def _refine_later(
    cache_dir: Path,
    frame: LocalFrame,
    extent: tuple[float, float],
    release: str,
    ring_km: float,
    ids: set[str],
) -> None:
    """Forget the converted answers that were made without the details (the details
    request had failed), so this fetch makes them again from the cached Overture rows,
    with OpenStreetMap's tags when the details arrive this time. Same ids either way."""
    for sid in sorted(OVERTURE_SERVED & ids):
        for query in capture_queries(sid, frame, extent, release, ring_km):
            if _title(query) not in REFINED_BY_DETAILS:
                continue
            base = entry_source(cache_dir, query)
            if base is not None and base.startswith("overture:") and "+osm:" not in base:
                _drop_entry(cache_dir, query)
