"""TEMPORARY bridge: the inputs of the service-spot scan and of the app's map picture,
assembled from a library's cache.

Map assembly still lives in ``tools/spikes/realterrain.py``. Until it moves into the
engine's build stage, which should call ``saearth.generate.poi_candidates.
find_candidates`` and ``saearth.generate.radar.render_map`` with its own final layers,
this module rebuilds what they need from the same cached snapshots, the way the spike
build does. Delete it once the build stage writes those layers.

- roads: OpenStreetMap roads, the map's road edits replayed, cleaned (no widening: the
  scan needs the centre lines, not the drawn widths);
- buildings: Overture footprints with the OpenStreetMap tags (``building_inputs``),
  machine footprints cleaned against the roads and water, then typed by the regional
  preset from the land use around them (``building_class``);
- places: OpenStreetMap points of interest and, optionally, Overture places;
- airfields: runways, taxiways and aprons (optional: left out when not cached), so
  the scan puts an airfield's spot on its paving;
- for the map picture (``load_map_layers``) also: water, land use and woods, the
  elevation (for the ground classes), car parks and airfield paving, railways.

Known gap: the spike build also keeps footprints off the airfield and the railway, and
removes buildings deleted by hand edits; this bridge does not, so a building-only
candidate can name a footprint the build later drops. Place candidates are keyed on the
place, not the building, and do not depend on it. The map picture shows the same
footprints, and roads at their mapped widths (the build draws them at game widths).

Offline by default: a snapshot that is not cached raises ``ScanInputError`` instead of
reaching the network; pass ``allow_network`` to fetch what is missing. The map picture
never fetches: its optional layers (elevation, airfield paving, railways) are left out
with a note when they are not cached.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from saearth.edits.log import Edit
from saearth.fetch import buildings as buildings_cache
from saearth.fetch import dem as dem_cache
from saearth.fetch import lines as lines_cache
from saearth.fetch import overture_buildings as overture_buildings_cache
from saearth.fetch import parking as sites_cache
from saearth.fetch import props as props_cache
from saearth.fetch import roads as roads_cache
from saearth.fetch import water as water_cache
from saearth.fetch.buildings import BuildingFetchError, buildings_bbox, fetch_buildings
from saearth.fetch.dem import DemFetchError, fetch_dem
from saearth.fetch.lines import LineFetchError, RawLines, fetch_lines
from saearth.fetch.overture_buildings import (
    DEFAULT_RELEASE,
    OvertureFetchError,
    fetch_overture_buildings,
    http_get,
)
from saearth.fetch.parking import SiteFetchError, fetch_sites, sites_bbox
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
from saearth.generate._propfeatures import PropFeatures, build_prop_features
from saearth.generate.airfield import paved_rings as airfield_paved_rings
from saearth.generate.building_class import LandUseArea, classify_buildings, road_fronts
from saearth.generate.building_clean import clean_machine_footprints
from saearth.generate.building_preset import DEFAULT_PRESET, load_building_preset
from saearth.generate.heightgrid import grid_bbox, sample_heights
from saearth.generate.parking import AirfieldSurface, airfield_surface, build_vehicle_sites
from saearth.generate.poi_candidates import LocalPlace, local_places
from saearth.generate.props import forest_weight
from saearth.generate.radar import MapLayers, RailLine, RoadLine, road_lines
from saearth.generate.road_edits import apply_road_edits
from saearth.generate.roads import clean_graph
from saearth.generate.surfaces import classify_surfaces, ground_layers
from saearth.generate.water import WaterBuild, build_water_bodies
from saearth.model.building_sources import overture_raw
from saearth.model.buildings import Building, build_buildings
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import RoadGraph, build_graph

__all__ = [
    "MAP_SOURCES",
    "LayerIds",
    "MapInputs",
    "ScanInputError",
    "ScanInputs",
    "load_map_layers",
    "load_scan_inputs",
    "rail_lines",
]

F64 = NDArray[np.float64]


class ScanInputError(RuntimeError):
    """A snapshot the scan needs is missing (offline) or could not be fetched."""


@dataclass(frozen=True)
class ScanInputs:
    places: tuple[LocalPlace, ...]
    buildings: tuple[Building, ...]
    roads: RoadGraph
    provenance: dict[str, object]
    airfields: AirfieldSurface | None = None
    """Runways, taxiways and aprons; None when the snapshot is not cached."""


def _offline_post(url: str, body: bytes) -> bytes:
    del body
    raise OSError(f"offline: not cached, and the network is not allowed ({url})")


def _offline_get(url: str, byte_range: tuple[int, int] | None = None) -> bytes:
    del byte_range
    raise OSError(f"offline: not cached, and the network is not allowed ({url})")


def _offline_download(url: str, dest: Path) -> bool:
    del dest
    raise OSError(f"offline: not cached, and the network is not allowed ({url})")


def _no_sleep(seconds: float) -> None:
    del seconds


_FETCH_ERRORS = (
    RoadFetchError,
    WaterFetchError,
    BuildingFetchError,
    OvertureFetchError,
    PropFetchError,
    PoiFetchError,
)


@dataclass(frozen=True)
class _Base:
    """What the scan and the map picture share."""

    roads: RoadGraph
    water: WaterBuild
    buildings: tuple[Building, ...]
    features: PropFeatures
    provenance: dict[str, object]


def _load_base(
    cache_dir: Path,
    frame: LocalFrame,
    extent: tuple[float, float],
    edits: Iterable[Edit],
    *,
    allow_network: bool,
    release: str,
    preset: str,
) -> _Base:
    """Roads, water, typed buildings and land use from the cache. Raises the fetch
    errors; the callers turn them into ``ScanInputError``."""
    post = http_post if allow_network else _offline_post
    get = http_get if allow_network else _offline_get
    quiet = {"sleep": _no_sleep, "retries": 0} if not allow_network else {}
    prov: dict[str, object] = {}
    raw_roads = fetch_roads(cache_dir, *roads_bbox(frame, extent), post=post)
    graph = build_graph(raw_roads.raw, frame, extent).graph
    roads = clean_graph(apply_road_edits(graph, list(edits)).graph).graph
    prov["roads"] = raw_roads.sha256

    water = fetch_water(cache_dir, *roads_bbox(frame, extent), post=post, **quiet)  # type: ignore[arg-type]
    bodies = build_water_bodies(water.raw, frame, extent)
    prov["water"] = water.sha256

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
    return _Base(roads, bodies, tuple(typed), features, prov)


def _load_airfields(
    cache_dir: Path, frame: LocalFrame, extent: tuple[float, float], *, allow_network: bool
) -> tuple[AirfieldSurface, str]:
    """Runways, taxiways and aprons, with the snapshot's hash. Raises
    ``SiteFetchError`` or ``OSError`` when not cached (offline) or not fetched."""
    if allow_network:
        sites = fetch_sites(cache_dir, *sites_bbox(frame, extent))
    else:
        sites = fetch_sites(
            cache_dir, *sites_bbox(frame, extent), post=_offline_post, sleep=_no_sleep, retries=0
        )
    return airfield_surface(build_vehicle_sites(sites.raw, frame, extent)), sites.sha256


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
    try:
        base = _load_base(
            cache_dir,
            frame,
            extent,
            edits,
            allow_network=allow_network,
            release=release,
            preset=preset,
        )
        # The scan's provenance has always named these inputs; water is the picture's.
        prov = {k: v for k, v in base.provenance.items() if k != "water"}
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
    except _FETCH_ERRORS as exc:
        raise ScanInputError(str(exc)) from exc
    airfields: AirfieldSurface | None = None
    try:
        airfields, sites_sha = _load_airfields(
            cache_dir, frame, extent, allow_network=allow_network
        )
        prov["sites"] = sites_sha
    except (SiteFetchError, OSError):
        prov["sites"] = None
    return ScanInputs(
        local_places(records, frame, extent), base.buildings, base.roads, prov, airfields
    )


# --------------------------------------------------------------------------------------
# The app's map picture
# --------------------------------------------------------------------------------------

MAP_SOURCES: tuple[Path, ...] = (
    roads_cache.CACHE_SUBDIR,
    water_cache.CACHE_SUBDIR,
    buildings_cache.CACHE_SUBDIR,
    overture_buildings_cache.CACHE_SUBDIR,
    props_cache.CACHE_SUBDIR,
    dem_cache.CACHE_SUBDIR,
    sites_cache.CACHE_SUBDIR,
    lines_cache.CACHE_SUBDIR,
)
"""Cache folders the map picture reads, relative to the cache root. A change to any of
their manifests (a new snapshot) changes the picture's cache key."""

GRID_SPACING_M = 12.5
"""Ground class cell size, as the spike build's terrain grid."""

RAIL_HALF_WIDTH_M = 2.5
"""Half width of a railway bed for the ground classes (no grass under the track)."""

_SIDINGS = frozenset({"yard", "siding", "spur", "crossover"})
_RAILWAYS = frozenset({"rail", "light_rail", "narrow_gauge", "tram", "subway", "preserved"})


@dataclass(frozen=True)
class LayerIds:
    """Stable feature ids, one per entry of the ``MapLayers`` list of the same name, so
    the map's vector shapes can name what they draw."""

    water_rings: tuple[str, ...] = ()
    water_lines: tuple[str, ...] = ()
    paved_rings: tuple[str, ...] = ()
    building_rings: tuple[str, ...] = ()
    roads: tuple[str, ...] = ()
    rails: tuple[str, ...] = ()


@dataclass(frozen=True)
class MapInputs:
    layers: MapLayers
    notes: tuple[str, ...]
    """One line per optional layer that was left out, and why."""
    provenance: dict[str, object]
    ids: LayerIds = LayerIds()


def load_map_layers(
    cache_dir: Path,
    frame: LocalFrame,
    extent: tuple[float, float],
    edits: Iterable[Edit] = (),
    *,
    release: str = DEFAULT_RELEASE,
    preset: str = DEFAULT_PRESET,
    spacing: float = GRID_SPACING_M,
) -> MapInputs:
    """The layers of the map picture, from the cache only (never the network). Roads,
    water, buildings and land use are needed (``ScanInputError`` when one is missing);
    the elevation, the airfield paving and the railways are optional and left out with
    a note."""
    try:
        base = _load_base(
            cache_dir, frame, extent, edits, allow_network=False, release=release, preset=preset
        )
    except _FETCH_ERRORS as exc:
        raise ScanInputError(str(exc)) from exc
    notes: list[str] = []
    prov = dict(base.provenance)
    lo, hi = extent
    origin = (lo, lo)
    n = round((hi - lo) / spacing) + 1
    shape = (n, n)

    heights: F64
    try:
        dem = fetch_dem(cache_dir, *grid_bbox(frame, extent), download=_offline_download)
        heights = np.asarray(sample_heights(frame, dem, extent, spacing), dtype=np.float64)
        if heights.shape != shape:
            raise ValueError(f"height grid {heights.shape}, expected {shape}")
    except (DemFetchError, OSError, ValueError) as exc:
        heights = np.zeros(shape, dtype=np.float64)
        notes.append(f"elevation not cached: no rock from slopes ({exc})")

    parking = base.features.areas_of("parking")
    paved: list[Sequence[F64]] = [tuple(a.rings) for a in parking]
    paved_ids = [a.id for a in parking]
    try:
        air, prov["sites"] = _load_airfields(cache_dir, frame, extent, allow_network=False)
        air_rings = [tuple(r) for r in airfield_paved_rings(air)]
        paved += air_rings
        # The airfield's paving is one shape per strip or area, in the stage's order.
        paved_ids += [f"airfield:paved#{k}" for k in range(len(air_rings))]
    except (SiteFetchError, OSError) as exc:
        notes.append(f"airfield paving not cached ({exc})")

    rails: list[RailLine] = []
    rail_ids: list[str] = []
    try:
        lines = fetch_lines(
            cache_dir,
            *roads_bbox(frame, extent),
            post=_offline_post,
            sleep=_no_sleep,
            retries=0,
            offline=True,
        )
        named = rail_lines_with_ids(lines.raw, frame)
        rails = [r for _, r in named]
        rail_ids = [i for i, _ in named]
        prov["lines"] = lines.sha256
    except (LineFetchError, OSError) as exc:
        notes.append(f"railways not cached ({exc})")

    rings = [(b.outer, *b.holes) for b in base.buildings]
    ground = ground_layers(
        shape,
        origin,
        spacing,
        features=base.features,
        forest=forest_weight(base.features, origin, spacing, shape),
        graph=base.roads,
        building_rings=rings,
        bed=_bed_nodes(base.water, origin, spacing, shape),
        paved_rings=paved,
        rail_lines=[(np.asarray(r.points, dtype=np.float64), RAIL_HALF_WIDTH_M) for r in rails],
    )
    classes = classify_surfaces(heights, spacing, ground).classes
    bodies = [b for b in base.water.bodies if b.rings]
    wlines = [line for line in base.water.lines if len(line.points) > 1]
    roads: list[tuple[str, RoadLine]] = []
    for edge in base.roads.edges:
        roads += [(edge.id, line) for line in road_lines([edge])]
    layers = MapLayers(
        extent=extent,
        cell_classes=classes,
        cell_spacing=spacing,
        water_rings=[b.rings for b in bodies],
        water_lines=[
            (np.asarray(line.points, dtype=np.float64), line.width_m or 3.0) for line in wlines
        ],
        paved_rings=paved,
        building_rings=rings,
        roads=[line for _, line in roads],
        rails=rails,
    )
    ids = LayerIds(
        water_rings=tuple(b.id for b in bodies),
        water_lines=tuple(line.feature_id for line in wlines),
        paved_rings=tuple(paved_ids),
        building_rings=tuple(b.id for b in base.buildings),
        roads=tuple(i for i, _ in roads),
        rails=tuple(rail_ids),
    )
    return MapInputs(layers, tuple(notes), prov, ids)


def _bed_nodes(
    water: WaterBuild, origin: tuple[float, float], spacing: float, shape: tuple[int, int]
) -> NDArray[np.bool_]:
    """Per height-grid node: under water, sampled from the water stage's 2 m lattice."""
    lat = water.lattice
    xs = origin[0] + np.arange(shape[1]) * spacing
    ys = origin[1] + np.arange(shape[0]) * spacing
    cols = np.clip(np.floor((xs - lat.lo) / lat.m).astype(np.int64), 0, lat.n - 1)
    rows = np.clip(np.floor((ys - lat.lo) / lat.m).astype(np.int64), 0, lat.n - 1)
    out = np.zeros(shape, dtype=bool)
    for body in water.bodies:
        p = body.patch
        h, w = p.mask.shape
        rr = rows - p.r0
        cc = cols - p.c0
        ri = np.nonzero((rr >= 0) & (rr < h))[0]
        ci = np.nonzero((cc >= 0) & (cc < w))[0]
        if ri.size == 0 or ci.size == 0:
            continue
        out[np.ix_(ri, ci)] |= p.mask[np.ix_(rr[ri], cc[ci])]
    return out


def rail_lines(raw: RawLines, frame: LocalFrame) -> list[RailLine]:
    """Railways from the cached line snapshot as map lines: running lines with ticks,
    yards and sidings plain. Abandoned and disused lines and tunnels are left out. Tag
    values are data (rule 10)."""
    return [line for _, line in rail_lines_with_ids(raw, frame)]


def rail_lines_with_ids(raw: RawLines, frame: LocalFrame) -> list[tuple[str, RailLine]]:
    """``rail_lines`` with each line's feature id."""
    out: list[tuple[str, RailLine]] = []
    for way in raw.ways:
        tags = way.tag_map()
        if tags.get("railway") not in _RAILWAYS or tags.get("tunnel", "no") != "no":
            continue
        pts = [frame.to_local(*raw.nodes[r]) for r in way.node_refs if r in raw.nodes]
        if len(pts) < 2:
            continue
        line = RailLine(np.asarray(pts, dtype=np.float64), tags.get("service") not in _SIDINGS)
        out.append((way.feature_id, line))
    return out
