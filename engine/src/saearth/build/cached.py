"""The map data a build reads, from the library's cache only.

A build never touches the network (rule 8: the output must depend on the recipe, the
data snapshot and the generator version, not on whether the machine is online). Every
read of map data during a build goes through one of these functions: each calls the
fetch stage with the offline network of ``saearth.fetch.mapdata`` (and the stage's own
``offline`` switch where it has one), so a cache miss can never become a download.

A miss raises ``MissingInput`` naming the data source the map's download
(``fetch_map_data``) fills it from, except for the two sources whose stages have a
documented fallback (railways and stations, Overture places): those raise the stage's
own error, which the stage catches and notes in the build log. ``check_build`` reports
every miss before a build starts, so a build normally never meets one.
"""

from __future__ import annotations

import contextvars
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from saearth.fetch import (
    banks,
    buildings,
    country,
    dem,
    kit,
    landcover,
    lines,
    parking,
    places,
    pois,
    props,
    roads,
    sea,
    stations,
    water,
    worldcover,
)
from saearth.fetch.mapdata import OFFLINE, land_cover_bbox
from saearth.generate.heightgrid import grid_bbox
from saearth.model.building_sources import BuildingInputs, building_inputs
from saearth.model.coords import LocalFrame

Extent = tuple[float, float]


class MissingInput(RuntimeError):
    """Map data a build needs is not in the library's cache."""

    def __init__(self, source: str, what: str, detail: str = "") -> None:
        super().__init__(f"{what} is not downloaded for this map (data source {source!r})")
        self.source = source
        self.what = what
        self.detail = detail


_READS: contextvars.ContextVar[dict[str, list[str]] | None] = contextvars.ContextVar(
    "saearth_build_reads", default=None
)


@contextmanager
def recording() -> Iterator[dict[str, list[str]]]:
    """Collect what the build reads: data source -> the cache's SHA-256 of each read,
    sorted and without repeats (the manifest's input fingerprints)."""
    reads: dict[str, list[str]] = {}
    token = _READS.set(reads)
    try:
        yield reads
    finally:
        _READS.reset(token)
        for key in reads:
            reads[key] = sorted(set(reads[key]))


def _record(source: str, result: Any) -> Any:
    reads = _READS.get()
    if reads is not None:
        digests: list[str] = []
        if hasattr(result, "tiles"):
            digests = [f"{t.name}:{t.sha256 or 'missing'}" for t in result.tiles]
        elif hasattr(result, "snapshots"):
            digests = [f"{what}:{digest}" for what, digest in result.snapshots]
        elif getattr(result, "sha256", None):
            digests = [str(result.sha256)]
        reads.setdefault(source, []).extend(digests)
    return result


def _no_sleep(seconds: float) -> None:
    del seconds


_QUIET: dict[str, Any] = {"sleep": _no_sleep, "retries": 0, "post": OFFLINE.post}


def _miss(source: str, what: str, exc: Exception) -> MissingInput:
    return MissingInput(source, what, f"{type(exc).__name__}: {exc}")


def elevation(cache: Path, frame: LocalFrame, extent: Extent, source: str = "elevation") -> Any:
    """The elevation tiles under the box (``dem.DemSet``)."""
    try:
        return _record(
            source, dem.fetch_dem(cache, *grid_bbox(frame, extent), download=OFFLINE.download)
        )
    except Exception as exc:
        raise _miss(source, "Elevation", exc) from exc


def road_data(cache: Path, frame: LocalFrame, extent: Extent) -> Any:
    try:
        return _record(
            "roads", roads.fetch_roads(cache, *roads.roads_bbox(frame, extent), post=OFFLINE.post)
        )
    except Exception as exc:
        raise _miss("roads", "Roads", exc) from exc


def water_data(cache: Path, frame: LocalFrame, extent: Extent) -> Any:
    try:
        return _record(
            "water", water.fetch_water(cache, *roads.roads_bbox(frame, extent), **_QUIET)
        )
    except Exception as exc:
        raise _miss("water", "Water", exc) from exc


def sea_data(cache: Path, frame: LocalFrame, extent: Extent, ring_km: float) -> Any:
    """The sea as rings in the map's metres (``sea.SeaRings``), or None for a map whose
    data was fetched before the sea was a source: the build then has no sea and says so."""
    try:
        found = _record(
            "sea",
            sea.fetch_sea(
                cache, *sea.sea_bbox(frame, extent, ring_km), get=OFFLINE.get, offline=True
            ),
        )
    except Exception:
        return None
    return sea.sea_rings(found.rows, frame)


def country_data(
    cache: Path, frame: LocalFrame, extent: Extent, lat: float, lon: float
) -> country.Country | None:
    """The country and region of the map's centre (``country.Country``), or None for a
    map whose data was fetched before the country was a source (task BL-1)."""
    try:
        found = _record(
            "country",
            country.fetch_divisions(
                cache, *country.country_bbox(frame, extent), get=OFFLINE.get, offline=True
            ),
        )
    except Exception:
        return None
    return country.locate(found.data.rows, lat, lon)


def known_country(
    cache: Path, frame: LocalFrame, extent: Extent, lat: float, lon: float
) -> country.Country | None:
    """``country_data`` for the build check: the answer is kept per cached file, so a
    repeated check reads only the cache's manifest. Records no read."""
    try:
        return country.country_of(cache, frame, extent, lat, lon)
    except Exception:
        return None


def prop_data(cache: Path, frame: LocalFrame, extent: Extent) -> Any:
    try:
        return _record(
            "land_use", props.fetch_props(cache, *props.props_bbox(frame, extent), **_QUIET)
        )
    except Exception as exc:
        raise _miss("land_use", "Land use and trees", exc) from exc


def site_data(cache: Path, frame: LocalFrame, extent: Extent) -> Any:
    try:
        return _record(
            "airfields", parking.fetch_sites(cache, *parking.sites_bbox(frame, extent), **_QUIET)
        )
    except Exception as exc:
        raise _miss("airfields", "Car parks and airfields", exc) from exc


def place_data(cache: Path, frame: LocalFrame, extent: Extent) -> Any:
    try:
        return _record(
            "districts", places.fetch_places(cache, *places.places_bbox(frame, extent), **_QUIET)
        )
    except Exception as exc:
        raise _miss("districts", "Districts and place names", exc) from exc


def bank_data(cache: Path, frame: LocalFrame, extent: Extent) -> Any:
    try:
        return _record(
            "banks",
            banks.fetch_banks(cache, *roads.roads_bbox(frame, extent), offline=True, **_QUIET),
        )
    except Exception as exc:
        raise _miss("banks", "Flood banks", exc) from exc


def kit_data(cache: Path, frame: LocalFrame, extent: Extent) -> Any:
    """Small things for the lived-in kit. A miss raises ``KitFetchError`` (the kit stage
    goes on with its fallback rules only and says so)."""
    return _record(
        "kit",
        kit.fetch_kit(cache, *roads.roads_bbox(frame, extent), offline=True, **_QUIET),
    )


def ring_land_cover(cache: Path, frame: LocalFrame, ring_km: float) -> Any:
    """Coarse land cover of the scenic ring's box. A miss raises ``LandCoverFetchError``
    (the far land falls back to the cover inferred from the core and says so)."""
    return _record(
        "ring_land_cover",
        landcover.fetch_landcover(
            cache, *landcover.ring_bbox(frame, ring_km), offline=True, **_QUIET
        ),
    )


def core_land_cover(cache: Path, frame: LocalFrame, extent: Extent) -> Any:
    """Satellite land cover of the core (``worldcover.WorldCoverFetch``), or None when it
    is not downloaded (the forest then fills mapped woods only, and says so)."""
    try:
        found = worldcover.fetch_worldcover(
            cache, *land_cover_bbox(frame, extent), get=OFFLINE.get, offline=True
        )
    except worldcover.WorldCoverFetchError:
        return None
    return _record("land_cover", found)


def land_use_docs(cache: Path, frame: LocalFrame, extent: Extent) -> list[bytes]:
    """The cached Overpass answers that hold OSM land-use areas (land use and trees, small
    things, districts, car parks and airfields, building tags), for the land-cover
    layer's "mapped" mask (``saearth.generate.landcover.mapped_land_use``). A source
    that is not downloaded is left out."""
    out: list[bytes] = []
    for read in (prop_data, kit_data, place_data, site_data, building_tag_data):
        try:
            found = read(cache, frame, extent)
        except Exception:  # a missing optional source only narrows the mask
            continue
        out.append(Path(found.path).read_bytes())
    return out


def building_tag_data(cache: Path, frame: LocalFrame, extent: Extent) -> Any:
    try:
        return _record(
            "building_tags",
            buildings.fetch_buildings(cache, *buildings.buildings_bbox(frame, extent), **_QUIET),
        )
    except Exception as exc:
        raise _miss("building_tags", "Building details", exc) from exc


def building_data(cache: Path, frame: LocalFrame, extent: Extent, source: str) -> BuildingInputs:
    """Footprints from ``source`` ("overture" or "osm"), as ``building_inputs``."""
    building_tag_data(cache, frame, extent)  # the tags are read too; a miss names them
    try:
        found = building_inputs(cache, frame, extent, source, get=OFFLINE.get)  # type: ignore[arg-type]
    except Exception as exc:
        raise _miss("buildings", "Building footprints", exc) from exc
    _record("buildings", found)
    return found


def rail_lines(cache: Path, frame: LocalFrame, extent: Extent) -> Any:
    """Railways and drains. A miss raises ``LineFetchError`` (the stages go on without
    them and say so)."""
    return _record(
        "railways",
        lines.fetch_lines(cache, *roads.roads_bbox(frame, extent), offline=True, **_QUIET),
    )


def rail_stations(cache: Path, frame: LocalFrame, extent: Extent) -> Any:
    """Stations and halts. A miss raises ``StationFetchError`` (noted, no stations)."""
    return _record(
        "railways",
        stations.fetch_stations(cache, *roads.roads_bbox(frame, extent), offline=True, **_QUIET),
    )


def osm_pois(cache: Path, frame: LocalFrame, extent: Extent) -> Any:
    try:
        return _record(
            "pois",
            pois.fetch_osm_pois(cache, *pois.pois_bbox(frame, extent), offline=True, **_QUIET),
        )
    except Exception as exc:
        raise _miss("pois", "Shops and services", exc) from exc


def overture_places(cache: Path, frame: LocalFrame, extent: Extent) -> Any:
    """Overture places. A miss raises ``PoiFetchError`` (noted, OSM places only)."""
    return _record(
        "places",
        pois.fetch_overture_places(
            cache, *pois.pois_bbox(frame, extent), get=OFFLINE.get, offline=True
        ),
    )
