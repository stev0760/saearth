"""The real prop fetch and placement for the Lock Haven, PA core, end to end.

Runs only when SAEARTH_NETWORK_TESTS is set, and needs SAEARTH_LIBRARY (its cache and
its catalogue, ``<library>/catalog``; built when missing) and SAEARTH_SA_INSTALL (read
only: the catalogue build and object.dat). Run with ``-s`` to see the figures.
"""

from __future__ import annotations

import os
import time
from collections import Counter
from pathlib import Path

import pytest

from saearth.catalog.build import ensure_index
from saearth.catalog.index import Catalog
from saearth.catalog.query import required_assets
from saearth.config import ENV_LIBRARY, ENV_SA_INSTALL
from saearth.fetch.buildings import buildings_bbox, fetch_buildings
from saearth.fetch.dem import fetch_dem
from saearth.fetch.props import fetch_props, props_bbox
from saearth.fetch.roads import fetch_roads, roads_bbox
from saearth.fetch.water import fetch_water
from saearth.generate import props as gp
from saearth.generate import water as gw
from saearth.generate.heightgrid import grid_bbox, sample_heights
from saearth.generate.roads import clean_graph, terrain_height
from saearth.model.buildings import build_buildings
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import build_graph

LOCK_HAVEN = (41.1378, -77.4508)
EXTENT = (-3000.0, 3000.0)
SPACING = 12.5
ORIGIN = (-3000.0, -3000.0)
EXTERIOR_REGIONS = ("la", "sf", "vegas", "country")
EXTERIOR_IDE_FILES = ("levelmap.ide", "seabed.ide")
USEFUL_FURNITURE = frozenset(
    {"lamp", "traffic_light", "bench", "bin", "hydrant", "mailbox", "phone", "bollard", "bus_stop"}
)


def kept_by_slim_base(record: dict[str, object]) -> bool:
    """What tools/spikes/baseimg.py keeps: models defined by a non-exterior IDE file."""
    ide = str(record["ide"]).lower()
    return record["region"] not in EXTERIOR_REGIONS and not ide.endswith(EXTERIOR_IDE_FILES)


@pytest.mark.skipif(
    not os.environ.get("SAEARTH_NETWORK_TESTS"), reason="SAEARTH_NETWORK_TESTS is not set"
)
def test_lock_haven_props_end_to_end(tmp_path: Path) -> None:
    library = os.environ.get(ENV_LIBRARY)
    install = os.environ.get(ENV_SA_INSTALL)
    if not library or not install:
        pytest.skip(f"{ENV_LIBRARY} and {ENV_SA_INSTALL} are needed for the catalogue")
    cache = Path(library) / "cache"
    frame = LocalFrame(*LOCK_HAVEN)
    times: dict[str, float] = {}
    lines: list[str] = []

    t = time.perf_counter()
    fetched = fetch_props(cache, *props_bbox(frame, EXTENT))
    times["fetch props"] = time.perf_counter() - t
    t = time.perf_counter()
    feats = gp.build_prop_features(fetched.raw, frame, EXTENT)
    times["features"] = time.perf_counter() - t
    lines.append(f"OSM data {fetched.osm_base}: mapped {feats.counts()}")
    wood = sum(a.area_m2 for a in feats.areas_of("wood"))
    lines.append(f"woods: {len(feats.areas_of('wood'))} areas, {wood / 1e6:.1f} km2 (whole rings)")

    t = time.perf_counter()
    graph = clean_graph(
        build_graph(fetch_roads(cache, *roads_bbox(frame, EXTENT)).raw, frame, EXTENT).graph
    ).graph
    bset = build_buildings(
        fetch_buildings(cache, *buildings_bbox(frame, EXTENT)).raw, frame, EXTENT
    )
    water = gw.build_water_bodies(fetch_water(cache, *roads_bbox(frame, EXTENT)).raw, frame, EXTENT)
    heights = sample_heights(frame, fetch_dem(cache, *grid_bbox(frame, EXTENT)), EXTENT, SPACING)
    times["roads, buildings, water, elevation"] = time.perf_counter() - t

    t = time.perf_counter()
    catalog_dir = Path(library) / "catalog"
    ensure_index(Path(install), catalog_dir)
    catalog = Catalog.load(catalog_dir)
    kept = {str(r["name"]).lower() for r in catalog if kept_by_slim_base(r)}
    object_dat = {
        line.split(",", 1)[0].strip().lower()
        for line in (Path(install) / "data" / "object.dat")
        .read_text(encoding="latin-1")
        .splitlines()
        if line.strip() and not line.lstrip().startswith((";", "#", "*"))
    }
    models = gp.choose_models(catalog, keep=kept, dynamic=object_dat)
    times["catalogue and models"] = time.perf_counter() - t

    def ground(x, y):  # type: ignore[no-untyped-def]
        return terrain_height(heights, SPACING, ORIGIN, x.clip(-3000, 3000), y.clip(-3000, 3000))

    t = time.perf_counter()
    budget = gp.PropBudget()
    plan = gp.decide_props(
        feats, models, graph=graph, buildings=bset.buildings, water=water, ground=ground
    )
    times["decide"] = time.perf_counter() - t
    t = time.perf_counter()
    z = gp.ground_heights(plan.placements, ground)
    weight = gp.forest_weight(feats, ORIGIN, SPACING, heights.shape)
    times["ground and forest weight"] = time.perf_counter() - t

    lines.append(f"before budget: {dict(plan.before)} = {sum(plan.before.values())}")
    lines.append(f"after budget:  {dict(plan.after)} = {len(plan.placements)}")
    lines.append(f"by rule: {dict(plan.by_rule)}")
    lines.append(f"not placed: {dict(plan.rejected)}")
    lines.append(
        f"budget: {budget}; with object.dat entries {sum(p.dynamic for p in plan.placements)}"
    )
    lines.append(
        f"densest tile {plan.densest_tile[0]} with {plan.densest_tile[1]}; most within "
        f"{plan.peak_within[3]:g} m of ({plan.peak_within[1]:.0f}, {plan.peak_within[2]:.0f}): "
        f"{plan.peak_within[0]}; forest grid {plan.forest_spacing_m} m"
    )
    lines.append(f"signalised junctions: {len(plan.signal_junctions)}; notes: {plan.notes}")
    for role, ms in models.roles.items():
        lines.append(f"  role {role}: {[m.name for m in ms]}")
    lines.append(f"models used: {dict(plan.models_used)}")
    by_cat: dict[str, Counter[str]] = {}
    for p in plan.placements:
        by_cat.setdefault(p.category, Counter())[p.model] += 1
    for cat, counter in sorted(by_cat.items()):
        lines.append(f"  {cat}: {dict(counter.most_common())}")
    lines.append(
        f"forest weight: {float((weight > 0.5).mean()) * 100:.1f} % of grid nodes above 0.5; "
        f"placement Z {float(z.min()):.1f}..{float(z.max()):.1f} m (real elevation)"
    )

    # What the slim base archive leaves out.
    useful = []
    for r in catalog:
        final = r["final"]
        if final["kind"] in ("tree", "bush") or (
            final["kind"] == "street_furniture" and final.get("subtype") in USEFUL_FURNITURE
        ):
            if final.get("subtype") in ("palm", "desert", "dead", "cactus"):
                continue
            if r.get("col") and r.get("footprint") and not kept_by_slim_base(r):
                useful.append(str(r["name"]))
    need = required_assets(catalog, useful)
    by_kind = Counter(catalog.get(n)["final"]["kind"] for n in useful)  # type: ignore[index]
    lines.append(
        f"useful models the slim base excludes: {len(useful)} ({dict(by_kind)}); bringing "
        f"them back needs {len(need['dff'])} model files, {len(need['col'])} collision "
        f"archives (serving {sum(len(v) for v in need['col_members'].values())} models), "
        f"{len(need['lods_added'])} LOD partners and their IDE files listed in gta.dat"
    )
    for line in lines:
        print(line)
    print("times: " + ", ".join(f"{k} {v:.1f} s" for k, v in times.items()))

    assert feats.counts().get("tree", 0) > 100
    assert plan.placements and len(plan.placements) <= budget.total
    assert plan.densest_tile[1] <= budget.per_tile
    assert sum(p.dynamic for p in plan.placements) <= budget.dynamic
    assert plan.signal_junctions
    used = {p.model.lower() for p in plan.placements}
    assert used <= kept
    assert "stop_sign" in models.missing
