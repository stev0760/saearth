"""Bridge: the inputs of the service-spot scan, assembled from a library's cache.

Map assembly still lives in ``tools/spikes/realterrain.py``. Until it moves into the
engine's build stage, which should call ``saearth.generate.poi_candidates.
find_candidates`` with its own final buildings and roads, this module rebuilds what the
scan needs from the same cached snapshots, the way the spike build does:

- roads: OpenStreetMap roads, the map's road edits replayed, cleaned (no widening: the
  scan needs the centre lines, not the drawn widths);
- buildings: Overture footprints with the OpenStreetMap tags (``building_inputs``),
  machine footprints cleaned against the roads and water, then typed by the regional
  preset from the land use around them (``building_class``);
- places: OpenStreetMap points of interest and, optionally, Overture places.

Known gap: the spike build also keeps footprints off the airfield and the railway, and
removes buildings deleted by hand edits; this bridge does not, so a building-only
candidate can name a footprint the build later drops. Place candidates are keyed on the
place, not the building, and do not depend on it.

Offline by default: a snapshot that is not cached raises ``ScanInputError`` instead of
reaching the network; pass ``allow_network`` to fetch what is missing.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from saearth.edits.log import Edit
from saearth.fetch.buildings import BuildingFetchError, buildings_bbox, fetch_buildings
from saearth.fetch.overture_buildings import (
    DEFAULT_RELEASE,
    OvertureFetchError,
    fetch_overture_buildings,
    http_get,
)
from saearth.fetch.pois import (
    PoiFetchError,
    PoiRecord,
    fetch_osm_pois,
    fetch_overture_places,
    osm_records,
    overture_records,
    pois_bbox,
)
from saearth.fetch.props import PropFetchError, fetch_props, props_bbox
from saearth.fetch.roads import RoadFetchError, fetch_roads, http_post, roads_bbox
from saearth.fetch.water import WaterFetchError, fetch_water
from saearth.generate._propfeatures import build_prop_features
from saearth.generate.building_class import LandUseArea, classify_buildings, road_fronts
from saearth.generate.building_clean import clean_machine_footprints
from saearth.generate.building_preset import DEFAULT_PRESET, load_building_preset
from saearth.generate.poi_candidates import LocalPlace, local_places
from saearth.generate.road_edits import apply_road_edits
from saearth.generate.roads import clean_graph
from saearth.generate.water import build_water_bodies
from saearth.model.building_sources import overture_raw
from saearth.model.buildings import Building, build_buildings
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import RoadGraph, build_graph

__all__ = ["ScanInputError", "ScanInputs", "load_scan_inputs"]


class ScanInputError(RuntimeError):
    """A snapshot the scan needs is missing (offline) or could not be fetched."""


@dataclass(frozen=True)
class ScanInputs:
    places: tuple[LocalPlace, ...]
    buildings: tuple[Building, ...]
    roads: RoadGraph
    provenance: dict[str, object]


def _offline_post(url: str, body: bytes) -> bytes:
    del body
    raise OSError(f"offline: not cached, and the network is not allowed ({url})")


def _offline_get(url: str, byte_range: tuple[int, int] | None = None) -> bytes:
    del byte_range
    raise OSError(f"offline: not cached, and the network is not allowed ({url})")


def _no_sleep(seconds: float) -> None:
    del seconds


def load_scan_inputs(
    cache_dir: Path,
    frame: LocalFrame,
    extent: tuple[float, float],
    edits: Iterable[Edit] = (),
    *,
    overture_places: bool = True,
    allow_network: bool = False,
    release: str = DEFAULT_RELEASE,
    preset: str = DEFAULT_PRESET,
) -> ScanInputs:
    """Everything the scan needs, from the cache (see the module docstring)."""
    post = http_post if allow_network else _offline_post
    get = http_get if allow_network else _offline_get
    quiet = {"sleep": _no_sleep, "retries": 0} if not allow_network else {}
    prov: dict[str, object] = {}
    try:
        raw_roads = fetch_roads(cache_dir, *roads_bbox(frame, extent), post=post)
        graph = build_graph(raw_roads.raw, frame, extent).graph
        roads = clean_graph(apply_road_edits(graph, list(edits)).graph).graph
        prov["roads"] = raw_roads.sha256

        water = fetch_water(cache_dir, *roads_bbox(frame, extent), post=post, **quiet)  # type: ignore[arg-type]
        bodies = build_water_bodies(water.raw, frame, extent)

        box = buildings_bbox(frame, extent)
        ov = fetch_overture_buildings(cache_dir, *box, release=release, get=get)
        osm_b = fetch_buildings(cache_dir, *box, post=post, **quiet)  # type: ignore[arg-type]
        bset = build_buildings(overture_raw(ov.data, osm_b.raw), frame, extent)
        bset = clean_machine_footprints(bset, roads, bodies).buildings
        prov["buildings"] = {"overture": ov.sha256, "osm_tags": osm_b.sha256}

        props = fetch_props(cache_dir, *props_bbox(frame, extent), post=post, **quiet)  # type: ignore[arg-type]
        bpreset = load_building_preset(preset)
        features = build_prop_features(props.raw, frame, extent)
        areas = [
            LandUseArea(a.id, a.kind, tuple(a.rings))
            for a in features.areas
            if a.kind in bpreset.landuse
        ]
        typed = classify_buildings(
            bset.buildings,
            bpreset,
            areas=areas,
            campuses=bset.campuses,
            fronts=road_fronts(bset.buildings, roads),
        ).buildings
        prov["land_use"] = props.sha256
        prov["preset"] = bpreset.region

        osm_p = fetch_osm_pois(
            cache_dir,
            *pois_bbox(frame, extent),
            post=post,
            offline=not allow_network,
        )
        records: list[PoiRecord] = list(osm_records(osm_p.pois))
        prov["osm_pois"] = {"sha256": osm_p.sha256, "osm_base": osm_p.osm_base}
        if overture_places:
            ovp = fetch_overture_places(
                cache_dir,
                *pois_bbox(frame, extent),
                release=release,
                get=get,
                offline=not allow_network,
            )
            records += overture_records(ovp.data.places)
            prov["overture_places"] = {"sha256": ovp.sha256, "release": ovp.release}
    except (
        RoadFetchError,
        WaterFetchError,
        BuildingFetchError,
        OvertureFetchError,
        PropFetchError,
        PoiFetchError,
    ) as exc:
        raise ScanInputError(str(exc)) from exc
    return ScanInputs(local_places(records, frame, extent), tuple(typed), roads, prov)
