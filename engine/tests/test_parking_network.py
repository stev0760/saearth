"""The real vehicle-site fetch and parked-vehicle stage for the Lock Haven, PA core.

Runs only when SAEARTH_NETWORK_TESTS is set; needs SAEARTH_LIBRARY (its cache) and
SAEARTH_SA_INSTALL (read only: data/vehicles.ide). Run with ``-s`` to see the figures.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from saearth.config import ENV_LIBRARY, ENV_SA_INSTALL
from saearth.fetch.buildings import buildings_bbox, fetch_buildings
from saearth.fetch.parking import fetch_sites, sites_bbox
from saearth.fetch.props import fetch_props, props_bbox
from saearth.fetch.roads import fetch_roads, roads_bbox
from saearth.fetch.water import fetch_water
from saearth.generate import parking as gpark
from saearth.generate import water as gw
from saearth.generate._propfeatures import build_prop_features
from saearth.generate.roads import clean_graph
from saearth.generate.vehicles import check_vehicle_table, read_vehicle_ids
from saearth.model.buildings import build_buildings
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import build_graph

LOCK_HAVEN = (41.1378, -77.4508)
EXTENT = (-3000.0, 3000.0)


@pytest.mark.skipif(
    not os.environ.get("SAEARTH_NETWORK_TESTS"), reason="SAEARTH_NETWORK_TESTS is not set"
)
def test_lock_haven_parking_end_to_end() -> None:
    library = os.environ.get(ENV_LIBRARY)
    install = os.environ.get(ENV_SA_INSTALL)
    if not library or not install:
        pytest.skip(f"{ENV_LIBRARY} and {ENV_SA_INSTALL} are needed")
    cache = Path(library) / "cache"
    frame = LocalFrame(*LOCK_HAVEN)
    fetched = fetch_sites(cache, *sites_bbox(frame, EXTENT))
    sites = gpark.build_vehicle_sites(fetched.raw, frame, EXTENT)
    feats = build_prop_features(fetch_props(cache, *props_bbox(frame, EXTENT)).raw, frame, EXTENT)
    graph = clean_graph(
        build_graph(fetch_roads(cache, *roads_bbox(frame, EXTENT)).raw, frame, EXTENT).graph
    ).graph
    bset = build_buildings(
        fetch_buildings(cache, *buildings_bbox(frame, EXTENT)).raw, frame, EXTENT
    )
    water = gw.build_water_bodies(fetch_water(cache, *roads_bbox(frame, EXTENT)).raw, frame, EXTENT)
    ids = read_vehicle_ids(Path(install) / "data" / "vehicles.ide")
    assert check_vehicle_table(ids) == []
    plan = gpark.decide_parking(
        feats, sites, graph=graph, buildings=bset.buildings, water=water, available=ids
    )
    print(f"\nOSM data {fetched.osm_base}: sites {sites.counts()}")
    for strip in plan.airfield.strips:
        print(
            f"  {strip.kind} {strip.ref or strip.id}: {strip.length_m:.0f} m x "
            f"{strip.width_m:.1f} m ({strip.width_source}), {strip.surface}"
        )
    for area in plan.airfield.areas:
        print(f"  {area.kind} {area.id}: {area.area_m2:.0f} m2")
    print(f"generators {len(plan.generators)} by rule {plan.counts('rule')}")
    print(f"by model {dict(plan.by_model)}; peak {plan.peak_within}; {plan.notes}")
    print(f"not placed {dict(plan.rejected)}")
    assert len(plan.generators) <= gpark.ParkingBudget().total
    assert plan.peak_within[0] <= gpark.ParkingBudget().within_radius
    dodos = [g for g in plan.generators if g.model == "dodo"]
    assert dodos, "the Piper Memorial apron should get a Dodo"
    # The airport is on the east side of town.
    assert all(g.x > 2000 for g in dodos)
