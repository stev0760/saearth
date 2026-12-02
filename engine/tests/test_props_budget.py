"""Props stage: budget thinning order, the forest weight field, grounding and the
model choice from a (synthetic) catalogue."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from saearth.catalog.index import Catalog
from saearth.catalog.tags import TagEntry
from saearth.generate import props as gp
from saearth.generate._propfeatures import PropPoint
from saearth.model.coords import tile_index
from test_props_rules import area, decide, features, only, row_of_houses, square, street


def scene() -> tuple[Any, Any, Any]:
    pts = [
        PropPoint(f"osm:node/{k}", "tree", float(x), 40.0, ())
        for k, x in enumerate(range(-100, 101, 25))
    ]
    wood = area("osm:way/60", "wood", square(-180, 60, 180, 190))
    return features(pts, [wood]), street(), row_of_houses(-25.0)


def test_budget_thins_least_valuable_first() -> None:
    feats, g, homes = scene()
    rules = only("mapped", "street_trees", "lamps")
    full = decide(feats, g, homes, rules=rules)
    cap = 12
    small = decide(feats, g, homes, rules=rules, budget=gp.PropBudget(total=cap, per_tile=cap))
    assert len(small.placements) == cap
    assert small.before == full.before  # counted before thinning
    kept = {p.id for p in small.placements}
    assert {p.id for p in full.placements if p.rule == "mapped"} <= kept
    # Whatever was dropped ranks below everything kept.
    rank = {p.id: (p.tier, -p.value, p.id) for p in full.placements}
    worst_kept = max(rank[i] for i in kept)
    assert all(rank[p.id] > worst_kept for p in full.placements if p.id not in kept)
    assert small.rejected["budget"] == len(full.placements) - cap
    assert {p.rule for p in small.placements} == {"mapped", "lamps"}  # street trees went first


def test_signals_outlast_mapped_trees_when_the_budget_is_full() -> None:
    """A dense city's mapped trees alone can fill the budget (Cork); traffic lights are
    traffic controls and are kept first."""
    from test_props_rules import crossroads

    trees = [
        PropPoint(f"osm:node/{100 + k}", "tree", float(x), float(y), ())
        for k, (x, y) in enumerate((x, y) for x in range(-90, 91, 15) for y in (30.0, -30.0))
    ]
    feats = features([PropPoint("osm:node/9", "traffic_signals", 2.0, 1.0, ()), *trees])
    rules = only("mapped", "signals")
    full = decide(feats, crossroads(), rules=rules)
    lights = [p for p in full.placements if p.rule == "signals"]
    mapped = [p for p in full.placements if p.rule == "mapped"]
    assert len(lights) == 4 and len(mapped) > 4
    small = decide(feats, crossroads(), rules=rules, budget=gp.PropBudget(total=6, per_tile=6))
    assert sum(p.rule == "signals" for p in small.placements) == 4
    assert len(small.placements) == 6


def test_interior_forest_goes_before_street_trees_and_mapped_trees() -> None:
    feats, g, homes = scene()
    rules = only("mapped", "street_trees", "forest")
    full = decide(feats, g, homes, rules=rules)
    assert {p.tier for p in full.placements} == {0, 3, 5}
    street_trees = sum(p.rule == "street_trees" for p in full.placements)
    cap = 9 + street_trees
    small = decide(feats, g, homes, rules=rules, budget=gp.PropBudget(total=cap, per_tile=cap))
    assert sum(p.rule == "mapped" for p in small.placements) == 9
    assert not any(p.tier == 5 for p in small.placements)
    assert len(small.placements) == cap


def test_per_tile_and_dynamic_caps() -> None:
    feats, g, homes = scene()
    rules = only("mapped", "street_trees", "forest", "lamps")
    plan = decide(feats, g, homes, rules=rules, budget=gp.PropBudget(per_tile=12, dynamic=2))
    tiles: dict[int, int] = {}
    for p in plan.placements:
        tiles[p.tile] = tiles.get(p.tile, 0) + 1
        assert p.tile == tile_index(p.x, p.y)
    assert max(tiles.values()) <= 12
    assert plan.densest_tile[1] == max(tiles.values())
    assert sum(p.dynamic for p in plan.placements) <= 2
    assert plan.peak_within[0] <= len(plan.placements)


def test_counts_by_category_before_and_after() -> None:
    feats, g, homes = scene()
    plan = decide(feats, g, homes, budget=gp.PropBudget(total=40, per_tile=40))
    assert sum(plan.after.values()) == len(plan.placements) == 40
    assert plan.after == plan.counts("category")
    assert plan.by_rule == plan.counts("rule")
    for key, n in plan.after.items():
        assert plan.before[key] >= n


# --------------------------------------------------------------------------------------
# Forest weight and grounding
# --------------------------------------------------------------------------------------


def test_forest_weight_is_feathered_and_keeps_clearings() -> None:
    wood = area("osm:way/1", "wood", square(-100, -100, 100, 100), square(-25, -25, 25, 25))
    park = area("osm:way/2", "park", square(110, -50, 190, 50))
    feats = features(areas=[wood, park])
    w = gp.forest_weight(feats, (-200.0, -200.0), 10.0, (41, 41), feather_m=40.0)

    def at(x: float, y: float) -> float:
        return float(w[round((y + 200) / 10), round((x + 200) / 10)])

    assert w.dtype == np.float32 and w.shape == (41, 41)
    assert at(-60, -60) == pytest.approx(1.0)
    assert at(-180, -180) == 0.0 and at(150, 0) == 0.0  # outside; a park is not a wood
    assert at(0, 0) == pytest.approx(0.0, abs=0.05)  # the clearing
    assert 0.2 < at(-100, -60) < 0.8  # the edge is feathered
    assert at(-120, -60) < at(-100, -60) < at(-80, -60)
    assert float(w.min()) >= 0.0 and float(w.max()) <= 1.0


def test_ground_heights_take_the_lowest_terrain_under_the_foot() -> None:
    feats, g, homes = scene()
    plan = decide(feats, g, homes, rules=only("mapped", "lamps"))

    def slope(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return 100.0 + 0.2 * x

    z = gp.ground_heights(plan.placements, slope)
    for p, zi in zip(plan.placements, z, strict=True):
        low = 100.0 + 0.2 * (p.x - p.foot_m)
        assert zi == pytest.approx(low - p.base_z - p.sink_m)
    trees = [p for p in plan.placements if p.category == "tree"]
    lamps = [p for p in plan.placements if p.category == "lamp"]
    assert trees and lamps
    assert all(p.sink_m == gp.TREE_SINK_M and p.foot_m == gp.TREE_FOOT_M for p in trees)
    assert all(p.sink_m == gp.FURNITURE_SINK_M for p in lamps)


# --------------------------------------------------------------------------------------
# Model choice from the catalogue
# --------------------------------------------------------------------------------------


def record(mid: int, name: str, kind: str, subtype: str | None, **extra: Any) -> dict[str, Any]:
    z_min = extra.pop("z_min", 0.0)
    ground = extra.pop("ground_z", z_min)
    style = extra.pop("style", "country")
    rec = {
        "id": mid,
        "name": name,
        "region": extra.pop("region", "generic"),
        "ide": "data/maps/generic/vegepart.ide",
        "draw_distance": 150.0,
        "dff": {"bbox": [-3.0, -2.0, z_min, 3.0, 2.0, z_min + 10.0]},
        "col": {"img": "gta3.img", "entry": "x.col"},
        "footprint": {
            "z_min": z_min,
            "z_max": z_min + 10.0,
            "ground_z": ground,
            "ground_from": "floor" if ground != z_min else "z_min",
        },
        "auto": {"kind": kind, "subtype": subtype, "confidence": 0.9, "attrs": {"style": style}},
        "placed": {"count": 3},
    }
    rec.update(extra)
    return rec


def tag(name: str, *tags: str, **values: str) -> TagEntry:
    return TagEntry(name, dict(values), list(tags), ["test.tags:1"])


def test_choose_models_by_role_climate_and_kept_set() -> None:
    records = [
        record(1, "elm", "tree", "deciduous"),
        record(2, "maple", "tree", "deciduous", style="la"),
        record(3, "palm", "tree", "palm"),
        record(4, "oak_untagged", "tree", "deciduous"),
        record(5, "fircopse", "tree", "conifer"),
        record(6, "pine", "tree", "conifer"),
        record(7, "lamp_a", "street_furniture", "lamp", z_min=-3.4, ground_z=-2.9),
        record(8, "lamp_far", "street_furniture", "lamp", region="la"),
        record(9, "cone", "street_furniture", "traffic_light"),
    ]
    tags = {
        "elm": tag("elm", "temperate", "street_tree", kind="tree"),
        "maple": tag("maple", "temperate", "street_tree", kind="tree"),
        "palm": tag("palm", "temperate", "street_tree", kind="tree"),
        "fircopse": tag("fircopse", "temperate", "forest_group", kind="tree"),
        "pine": tag("pine", "temperate", "forest_tree", kind="tree"),
        "lamp_a": tag("lamp_a", "residential_lamp", "road_side_neg_x", kind="street_furniture"),
        "lamp_far": tag("lamp_far", "residential_lamp", kind="street_furniture"),
    }
    cat = Catalog.from_records(records, tags)
    keep = {"elm", "maple", "palm", "oak_untagged", "fircopse", "pine", "lamp_a", "cone"}
    chosen = gp.choose_models(cat, keep=keep, dynamic={"lamp_a"})
    names = {role: [m.name for m in ms] for role, ms in chosen.roles.items()}
    # Climate tag required, palms never; ordered by name within the kept variants.
    assert names["street_tree"] == ["elm", "maple"]
    assert names["tree_deciduous"] == ["elm", "maple"]
    # A group model only serves the group role.
    assert names["forest_group"] == ["fircopse"]
    assert names["tree_conifer"] == ["pine"]
    assert names["forest_conifer"] == ["pine"]
    # Furniture: curated lines only (the automatic traffic_light here is a cone).
    assert names["traffic_light"] == []
    assert names["lamp_residential"] == ["lamp_a"]
    assert chosen.not_kept["lamp_residential"] == ("lamp_far",)
    lamp = chosen.roles["lamp_residential"][0]
    assert lamp.base_z == -3.4 and lamp.ground_z == -2.9 and "base plate" in lamp.base_reason
    assert lamp.facing == "road_neg_x" and lamp.dynamic and lamp.model_id == 7
    assert "traffic_light" in chosen.missing and "stop_sign" in chosen.missing
    # Fallbacks: the main-road lamp role falls back to the residential lamp.
    assert chosen.variants("lamp_main") == chosen.roles["lamp_residential"]
    # The pick is a hash of the key: stable, and both variants get used.
    picks = {chosen.pick("street_tree", f"k{i}").name for i in range(40)}  # type: ignore[union-attr]
    assert picks == {"elm", "maple"}
    assert chosen.pick("street_tree", "k1") == chosen.pick("street_tree", "k1")


def test_forest_with_stands_only_along_roads_and_no_floor() -> None:
    """With forest stands the stock forest keeps to the road band and takes no budget
    floor: street trees are not thinned for it."""
    from dataclasses import replace

    _, g, homes = scene()
    pts = [
        PropPoint(f"osm:node/{k}", "tree", float(x), -40.0, ())
        for k, x in enumerate(range(-100, 101, 25))
    ]
    feats = features(pts, [area("osm:way/61", "wood", square(-180, 10, 180, 190))])
    rules = replace(only("mapped", "street_trees", "forest"), forest_reach_m=30.0)
    plan = decide(feats, g, homes, rules=rules)
    forest = [p for p in plan.placements if p.rule == "forest"]
    # The road runs along y = 0 (3 m half width), the wood from y = 10 to 190.
    assert forest and all(abs(p.y) <= 30.0 + 3.0 for p in forest)
    street_trees = sum(p.rule == "street_trees" for p in plan.placements)
    cap = 9 + street_trees
    small = decide(feats, g, homes, rules=rules, budget=gp.PropBudget(total=cap, per_tile=cap))
    assert sum(p.rule == "street_trees" for p in small.placements) == street_trees
    assert not any(p.rule == "forest" for p in small.placements)


def test_keep_out_test_matches_props_clearances() -> None:
    _, g, homes = scene()
    keep = gp.keep_out_test(
        graph=g,
        buildings=homes,
        water=None,
        extent=(-3000.0, 3000.0),
        road_m=2.5,
        path_m=1.5,
        building_m=3.0,
        water_m=2.0,
        lines=[(np.array([[-100.0, 100.0], [100.0, 100.0]]), 1.0)],
    )
    x = np.array([0.0, 0.0, 0.0, 0.0, 50.0])
    y = np.array([0.0, 5.0, 12.0, 100.0, 150.0])
    free = keep.free(x, y)
    assert not free[0] and not free[3]  # on the road; on the extra line
    assert free[4]
    assert keep.road_distance(np.array([0.0]), np.array([20.0]))[0] == pytest.approx(17.0)
