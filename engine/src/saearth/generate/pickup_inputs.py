"""TEMPORARY bridge: the inputs of the pickup scan, assembled from a library's cache.

Like ``saearth.generate.poi_inputs`` (whose loaders it reuses), this exists only until
map assembly moves from ``tools/spikes/realterrain.py`` into the engine's build stage,
which should then call ``saearth.generate.pickup_sites.find_sites`` with its own final
layers (graded terrain, carved water, the buildings it keeps). Delete it then.

What it loads, all offline (a missing required snapshot raises ``ScanInputError``):

- roads, water, typed buildings and land use (``poi_inputs._load_base``), the roads
  widened to the game's lanes as the build draws them, the buildings' heights decided
  as the build decides them;
- the elevation on the build's 12.5 m grid and the water levels measured from it
  (optional: without it there are no terrain sites, no stunt jumps and no levels);
- railways, the airfield and the zone plan's districts (each optional; without zones
  the map is cut into a grid of districts);
- places: OpenStreetMap points of interest and, optionally, Overture places.

Known gaps against the build: terrain is the elevation before road grading and water
carving, water depth is the carve rule's estimate, and buildings the build later drops
(on the airfield, on the railway, deleted by hand) are still here.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from saearth.edits.log import Edit
from saearth.fetch.dem import DemFetchError, fetch_dem
from saearth.fetch.lines import LineFetchError, fetch_lines
from saearth.fetch.overture_buildings import DEFAULT_RELEASE
from saearth.fetch.parking import SiteFetchError
from saearth.fetch.places import PlaceFetchError, fetch_places, places_bbox
from saearth.fetch.pois import (
    PoiRecord,
    fetch_osm_pois,
    fetch_overture_places,
    osm_records,
    overture_records,
    pois_bbox,
)
from saearth.fetch.roads import roads_bbox
from saearth.generate import zones as gzones
from saearth.generate.building_preset import DEFAULT_PRESET
from saearth.generate.buildings import decide_heights
from saearth.generate.heightgrid import grid_bbox, sample_heights
from saearth.generate.pickup_sites import (
    LandArea,
    NamedPoint,
    PickupInputs,
    RailTrack,
    Terrain,
    ZoneBox,
    grid_zones,
)
from saearth.generate.poi_candidates import local_places
from saearth.generate.poi_inputs import (
    _FETCH_ERRORS,
    GRID_SPACING_M,
    ScanInputError,
    _load_airfields,
    _load_base,
    _no_sleep,
    _offline_download,
    _offline_get,
    _offline_post,
    rail_lines_with_ids,
)
from saearth.generate.roads import widen_for_game_lanes
from saearth.generate.water import estimate_levels
from saearth.model.coords import LocalFrame

__all__ = ["PickupScanInputs", "load_pickup_inputs"]


@dataclass(frozen=True)
class PickupScanInputs:
    inputs: PickupInputs
    provenance: dict[str, object]
    notes: tuple[str, ...]


def load_pickup_inputs(
    cache_dir: Path,
    frame: LocalFrame,
    extent: tuple[float, float],
    edits: Iterable[Edit] = (),
    *,
    start: tuple[float, float] = (0.0, 0.0),
    service_points: Sequence[NamedPoint] = (),
    overture_places: bool = True,
    release: str = DEFAULT_RELEASE,
    preset: str = DEFAULT_PRESET,
    spacing: float = GRID_SPACING_M,
) -> PickupScanInputs:
    """Everything the pickup scan needs, from the cache only (see the module
    docstring). ``service_points`` are the map's picked service spots (tag
    ``service=<id>``)."""
    notes: list[str] = []
    try:
        base = _load_base(
            cache_dir, frame, extent, edits, allow_network=False, release=release, preset=preset
        )
        prov = dict(base.provenance)
        osm_p = fetch_osm_pois(
            cache_dir, *pois_bbox(frame, extent), post=_offline_post, offline=True
        )
        records: list[PoiRecord] = list(osm_records(osm_p.pois))
        prov["osm_pois"] = {"sha256": osm_p.sha256, "osm_base": osm_p.osm_base}
        if overture_places:
            ovp = fetch_overture_places(
                cache_dir,
                *pois_bbox(frame, extent),
                release=release,
                get=_offline_get,
                offline=True,
            )
            records += overture_records(ovp.data.places)
            prov["overture_places"] = {"sha256": ovp.sha256, "release": ovp.release}
    except _FETCH_ERRORS as exc:
        raise ScanInputError(str(exc)) from exc
    roads = widen_for_game_lanes(base.roads)[0]
    buildings = decide_heights(base.buildings).buildings
    lo = extent[0]
    terrain: Terrain | None = None
    levels: dict[str, float] = {}
    try:
        dem = fetch_dem(cache_dir, *grid_bbox(frame, extent), download=_offline_download)
        heights = np.asarray(sample_heights(frame, dem, extent, spacing), dtype=np.float64)
        terrain = Terrain(heights, spacing, lo, lo)
        wl = estimate_levels(base.water, heights, spacing, (lo, lo))
        for r in wl.regions:
            levels[r.body_id] = min(levels.get(r.body_id, r.level_m), r.level_m)
        prov["dem"] = "cached"
    except (DemFetchError, OSError, ValueError) as exc:
        notes.append(f"elevation not cached: no terrain sites or stunt jumps ({exc})")
    rails: list[RailTrack] = []
    try:
        lines = fetch_lines(
            cache_dir,
            *roads_bbox(frame, extent),
            post=_offline_post,
            sleep=_no_sleep,
            retries=0,
            offline=True,
        )
        rails = [
            RailTrack(i, r.points, not r.main) for i, r in rail_lines_with_ids(lines.raw, frame)
        ]
        prov["lines"] = lines.sha256
    except (LineFetchError, OSError) as exc:
        notes.append(f"railways not cached ({exc})")
    airfields = None
    try:
        airfields, prov["sites"] = _load_airfields(cache_dir, frame, extent, allow_network=False)
    except (SiteFetchError, OSError) as exc:
        notes.append(f"airfield not cached ({exc})")
    areas = tuple(LandArea(a.id, a.kind, tuple(a.rings)) for a in base.features.areas)
    zones: tuple[ZoneBox, ...]
    try:
        raw = fetch_places(
            cache_dir,
            *places_bbox(frame, extent),
            post=_offline_post,
            sleep=_no_sleep,
            retries=0,
        ).raw
        pf = gzones.build_place_features(raw, frame, extent)
        plan = gzones.build_zones(
            pf,
            gzones.land_areas_from_props(base.features),
            gzones.water_areas_from_build(base.water),
            extent=extent,
        )
        names = {d.id: d.name for d in plan.districts}
        zones = tuple(
            ZoneBox(z.district, names.get(z.district, z.name), z.kind, z.x1, z.y1, z.x2, z.y2)
            for z in plan.zones
        )
        prov["zones"] = f"{len(plan.zones)} boxes, {len(plan.districts)} districts"
    except (OSError, ValueError, PlaceFetchError, *_FETCH_ERRORS) as exc:
        zones = grid_zones(extent)
        notes.append(f"place boundaries not cached: districts are a grid ({exc})")
    points = [
        NamedPoint(p.record.id, p.x, p.y, p.record.tags, p.record.name)
        for p in local_places(records, frame, extent)
    ]
    points += list(service_points)
    inputs = PickupInputs(
        extent=extent,
        roads=roads,
        buildings=tuple(buildings),
        terrain=terrain,
        water=base.water,
        water_levels=levels,
        rails=tuple(rails),
        areas=areas,
        airfields=airfields,
        points=tuple(sorted(points, key=lambda p: p.id)),
        zones=zones,
        start=start,
    )
    return PickupScanInputs(inputs, prov, tuple(notes))
