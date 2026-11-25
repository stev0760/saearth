"""The real place fetch and zone plan for the Lock Haven, PA core, end to end.

Runs only when SAEARTH_NETWORK_TESTS is set, and needs SAEARTH_LIBRARY (its cache).
Run with ``-s`` to see the zone list.
"""

from __future__ import annotations

import os
from collections import Counter
from pathlib import Path

import pytest

from saearth.config import ENV_LIBRARY
from saearth.fetch.places import fetch_places, places_bbox
from saearth.fetch.props import fetch_props, props_bbox
from saearth.fetch.roads import roads_bbox
from saearth.fetch.water import fetch_water
from saearth.generate import props as gp
from saearth.generate import water as gw
from saearth.generate import zones as gz
from saearth.model.coords import LocalFrame
from saearth.writers.gxt import format_fxt
from saearth.writers.zon import format_zon, info_lines, map_lines

LOCK_HAVEN = (41.1378, -77.4508)
EXTENT = (-3000.0, 3000.0)


@pytest.mark.skipif(
    not os.environ.get("SAEARTH_NETWORK_TESTS"), reason="SAEARTH_NETWORK_TESTS is not set"
)
def test_lock_haven_zones_end_to_end() -> None:
    library = os.environ.get(ENV_LIBRARY)
    if not library:
        pytest.skip(f"{ENV_LIBRARY} is needed for the cache")
    cache = Path(library) / "cache"
    frame = LocalFrame(*LOCK_HAVEN)
    fetched = fetch_places(cache, *places_bbox(frame, EXTENT))
    places = gz.build_place_features(fetched.raw, frame, EXTENT)
    land = gz.land_areas_from_props(
        gp.build_prop_features(fetch_props(cache, *props_bbox(frame, EXTENT)).raw, frame, EXTENT)
    )
    water = gz.water_areas_from_build(
        gw.build_water_bodies(fetch_water(cache, *roads_bbox(frame, EXTENT)).raw, frame, EXTENT)
    )
    plan = gz.build_zones(places, land, water)

    print(f"OSM data {fetched.osm_base}; map name {plan.map_name!r}; {plan.stats}; {plan.notes}")
    for d in plan.districts:
        kinds = Counter(z.kind for z in plan.zones if z.district == d.id)
        print(f"  {d.text_key} {d.source:8s} {d.category:14s} {d.name!r}", end=" ")
        print(f"<- {d.original!r} {dict(kinds)}")

    assert plan.map_name == "Lock Haven"
    assert sum((z.x2 - z.x1) * (z.y2 - z.y1) for z in plan.zones) == 6000 * 6000
    assert len(plan.zones) <= gz.DEFAULT_BUDGET
    names = {d.name for d in plan.districts}
    assert {"Lock Haven", "Downtown Lock Haven", "Flemington"} <= names
    format_zon(info_lines(plan.zones) + map_lines())
    format_fxt(plan.text_entries())
