"""The data a new map needs, where it comes from, and fetching it into the library's
cache with progress and readable failures.

Each source is one fetch stage that already exists (``saearth.fetch.*``); this module
only lists them with their provider, licence and attribution, and calls them with the
same boxes the scans, the map picture and the map build read the cache with
(``saearth.generate.poi_inputs``, ``saearth.generate.pickup_inputs``,
``saearth.build.cached``), so that after a fetch those read everything offline: a build
never downloads. That includes the elevation a little beyond the box (the railway
planner looks past the map edge), the scenic ring's elevation and the railway
stations.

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
import http.client
import re
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from saearth.fetch import (
    USER_AGENT,
    banks,
    buildings,
    dem,
    kit,
    landcover,
    lines,
    overture_buildings,
    parking,
    places,
    pois,
    props,
    roads,
    stations,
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
SOURCE_IDS = tuple(s.id for s in SOURCES)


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
        with urllib.request.urlopen(request, timeout=STATUS_TIMEOUT_S) as response:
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
    if source.id == "ring_land_cover":
        # The estimate is for a 20 km ring (a 40 km box), rural land.
        return source.estimate_mb * (ring_km / 20.0) ** 2 if ring_km > 0 else 0.0
    return source.estimate_mb * ((extent[1] - extent[0]) / 6000.0) ** 2


def describe(
    cache_dir: Path,
    lat: float,
    lon: float,
    core_km: float,
    release: str,
    ring_km: float = 0.0,
) -> list[dict[str, Any]]:
    """Every source with its provider, licence, attribution, size estimate and whether
    the library's cache already holds it for this area. ``ring_km``: the scenic ring's
    reach (its elevation is a source of its own; 0: no ring)."""
    frame = LocalFrame(lat, lon)
    extent = _extent(core_km)
    out = []
    for s in SOURCES:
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
) -> _Batch:
    """Send the queries of the missing OpenStreetMap sources as one request per group
    (core, ring) and split the answers per query. A group with a single query is left to
    its stage; an answer that cannot be split leaves its group to the stages too."""
    groups: dict[str, list[tuple[str, batch.Part]]] = {"core": [], "ring": []}
    for source in missing:
        if source.provider != OVERPASS:
            continue
        group = "ring" if source.id in RING_SOURCES else "core"
        for query in capture_queries(source.id, frame, extent, release, ring_km):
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
) -> list[Outcome]:
    """Fetch every source (or the ``only`` ones) that is not cached yet, one at a time.
    ``sleep`` is the wait between tries of a busy server (replaced in tests).
    ``combine``: send the OpenStreetMap queries as combined requests (the module
    text); False sends one request per source, as before."""
    net = net or Network(status=http_status_get)
    frame = LocalFrame(lat, lon)
    extent = _extent(core_km)
    chosen = [s for s in SOURCES if only is None or s.id in only]
    cached = {
        s.id: is_cached(s.id, cache_dir, frame, extent, release, ring_km=ring_km) for s in chosen
    }
    batched = _Batch({}, {})
    if combine and net is not OFFLINE:

        def say_batch(text: str) -> None:
            progress(0.0, f"OpenStreetMap data: {text}")

        batched = _fetch_batched(
            [s for s in chosen if not cached[s.id]],
            frame,
            extent,
            release,
            ring_km,
            patient_post(net.post, say_batch, sleep=sleep, status=net.status),
            progress,
        )
    results: list[Outcome] = []
    for k, source in enumerate(chosen):
        base = k / len(chosen)
        if cached[source.id]:
            results.append(Outcome(source.id, "cached", f"{source.label}: already downloaded"))
            continue
        if source.id in batched.failed:
            results.append(explain_failure(source, batched.failed[source.id]))
            continue
        progress(base, f"{source.label}: downloading from {source.provider.split(',')[0]}")
        here = net
        if net is not OFFLINE:

            def say(text: str, base: float = base, label: str = source.label) -> None:
                progress(base, f"{label}: {text}")

            patient = patient_post(net.post, say, sleep=sleep, status=net.status)
            here = replace(net, post=batch.replaying(batched.answers, patient))
        try:
            _run(source.id, cache_dir, frame, extent, here, release, ring_km)
        except Exception as exc:  # every stage error is reported, the others still run
            if type(exc).__name__ == "Cancelled":
                raise  # the caller pressed Stop during a wait
            results.append(explain_failure(source, exc))
            continue
        results.append(Outcome(source.id, "fetched", f"{source.label}: downloaded"))
    progress(1.0, "done")
    return results
