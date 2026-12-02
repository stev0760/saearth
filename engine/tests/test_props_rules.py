"""Props stage rules on small synthetic scenes: mapped features, signals, stop signs,
lamps, street trees, commercial streets, parks, forest, and the keep-out tests."""

from __future__ import annotations

import dataclasses
import itertools
import math
import random
from collections.abc import Sequence

import numpy as np
import pytest

from saearth.generate import props as gp
from saearth.generate._propfeatures import PropArea, PropFeatures, PropPoint
from saearth.generate.water import Lattice, Patch, WaterBody, WaterBuild
from saearth.model.buildings import Building
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

EXTENT = (-200.0, 200.0)


# --------------------------------------------------------------------------------------
# Scene helpers (also used by the other test_props_* files)
# --------------------------------------------------------------------------------------


def edge(
    eid: str,
    start: str,
    end: str,
    pts: Sequence[tuple[float, float]],
    highway: str = "residential",
    width: float = 6.0,
    oneway: bool = False,
    lanes: int = 1,
    mode: str = "vehicle",
) -> RoadEdge:
    return RoadEdge(
        id=eid,
        start=start,
        end=end,
        points=tuple((float(x), float(y)) for x, y in pts),
        highway=highway,
        mode=mode,  # type: ignore[arg-type]
        lanes_forward=lanes,
        lanes_backward=0 if oneway else lanes,
        width_m=width,
        width_source="default",
        oneway=oneway,
        speed_kmh=40.0,
    )


def graph(*edges: RoadEdge) -> RoadGraph:
    nodes: dict[str, RoadNode] = {}
    for e in edges:
        nodes[e.start] = RoadNode(e.start, *e.points[0])
        nodes[e.end] = RoadNode(e.end, *e.points[-1])
    return RoadGraph(tuple(nodes.values()), edges)


def street(highway: str = "residential", width: float = 6.0) -> RoadGraph:
    return graph(edge("e", "a", "b", [(-150, 0), (150, 0)], highway, width))


def house(
    bid: str, cx: float, cy: float, w: float = 10.0, d: float = 10.0, cls: str = "house"
) -> Building:
    outer = np.array(
        [
            (cx - w / 2, cy - d / 2),
            (cx + w / 2, cy - d / 2),
            (cx + w / 2, cy + d / 2),
            (cx - w / 2, cy + d / 2),
        ]
    )
    return Building(bid, "building", outer, (), cls, cls, w * d, (cx, cy))


def row_of_houses(y: float, cls: str = "house", prefix: str = "h") -> list[Building]:
    return [
        house(f"{prefix}{k:02d}", float(x), y, cls=cls) for k, x in enumerate(range(-140, 141, 20))
    ]


def square(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    return np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=np.float64)


def area(aid: str, kind: str, *rings: np.ndarray, **tags: str) -> PropArea:
    return PropArea(aid, kind, tuple(rings), tuple(sorted(tags.items())))


def features(points: Sequence[PropPoint] = (), areas: Sequence[PropArea] = ()) -> PropFeatures:
    return PropFeatures(tuple(points), (), tuple(areas))


def pond(x0: float, y0: float, x1: float, y1: float) -> WaterBuild:
    lat = Lattice(EXTENT[0], EXTENT[1])
    c0, c1 = int((x0 - lat.lo) / lat.m), int((x1 - lat.lo) / lat.m)
    r0, r1 = int((y0 - lat.lo) / lat.m), int((y1 - lat.lo) / lat.m)
    body = WaterBody(
        "water:test",
        "pond",
        None,
        ("osm:way/1",),
        Patch(r0, c0, np.ones((r1 - r0, c1 - c0), bool)),
        (),
    )
    return WaterBuild(lat, (body,), (), ())


def pm(
    name: str,
    mid: int,
    role: str,
    category: str,
    facing: str = "free",
    radius: float = 5.0,
    dynamic: bool = False,
    base: float = -0.2,
) -> gp.PropModel:
    return gp.PropModel(
        name,
        mid,
        role,
        category,
        base,
        base,
        "z_min",
        "test",
        radius,
        10.0,
        150.0,
        facing,
        dynamic,
        "curated",
    )


def models(stop: bool = False) -> gp.PropModels:
    roles = {
        "tree_deciduous": (
            pm("oak_a", 1, "tree_deciduous", "tree"),
            pm("oak_b", 2, "tree_deciduous", "tree"),
        ),
        "tree_conifer": (pm("pine_a", 3, "tree_conifer", "tree"),),
        "street_tree": (
            pm("elm_a", 4, "street_tree", "tree"),
            pm("elm_b", 5, "street_tree", "tree"),
        ),
        "park_tree": (pm("elm_c", 6, "park_tree", "tree"),),
        "forest_deciduous": (pm("oak_c", 7, "forest_deciduous", "tree"),),
        "forest_conifer": (pm("pine_b", 8, "forest_conifer", "tree"),),
        "forest_group": (pm("copse", 9, "forest_group", "tree", radius=12.0),),
        "bush": (pm("bush", 10, "bush", "bush", radius=2.5),),
        "lamp_residential": (pm("lamp", 20, "lamp_residential", "lamp", "road_neg_x", 1.0, True),),
        "lamp_main": (pm("lamp_big", 21, "lamp_main", "lamp", "road_neg_x", 1.5, True),),
        "traffic_light": (
            pm("signal", 30, "traffic_light", "traffic_light", "road_neg_x", 2.0, True),
        ),
        "bench": (pm("bench", 40, "bench", "bench", "along_y", 1.3, True),),
        "bin": (pm("bin", 41, "bin", "bin", dynamic=True),),
        "hydrant": (pm("hydrant", 42, "hydrant", "hydrant", "along_x", 0.4, True),),
        "mailbox": (pm("mailbox", 43, "mailbox", "mailbox", "road_neg_y", 0.4, True),),
        "bus_stop": (pm("bus_sign", 44, "bus_stop", "bus_stop", "road_neg_x", 0.3, True),),
    }
    if stop:
        roles["stop_sign"] = (pm("stop", 50, "stop_sign", "stop_sign", "road_neg_x", 0.4, True),)
    return gp.PropModels(roles)


ALL_OFF = {
    k: False
    for k in (
        "mapped",
        "signals",
        "stop_signs",
        "lamps",
        "street_trees",
        "commercial",
        "parks",
        "forest",
    )
}


def only(*names: str) -> gp.PropRules:
    return gp.PropRules(**{**ALL_OFF, **{n: True for n in names}})


def decide(
    feats: PropFeatures | None = None,
    g: RoadGraph | None = None,
    buildings: Sequence[Building] = (),
    water: WaterBuild | None = None,
    rules: gp.PropRules | None = None,
    budget: gp.PropBudget | None = None,
    stop: bool = False,
) -> gp.PropPlan:
    return gp.decide_props(
        feats or features(),
        models(stop),
        graph=g,
        buildings=buildings,
        water=water,
        extent=EXTENT,
        rules=rules or gp.PropRules(),
        budget=budget or gp.PropBudget(),
    )


def unit(heading: float, axis: str) -> tuple[float, float]:
    a = math.radians(heading)
    if axis == "x":
        return math.cos(a), math.sin(a)
    return -math.sin(a), math.cos(a)


# --------------------------------------------------------------------------------------
# Mapped features
# --------------------------------------------------------------------------------------


def test_mapped_trees_are_placed_where_mapped_unless_on_a_road() -> None:
    pts = [
        PropPoint("osm:node/1", "tree", 10.0, 30.0, (("leaf_type", "needleleaved"),)),
        PropPoint("osm:node/2", "tree", -40.0, 50.0, ()),
        PropPoint("osm:node/3", "tree", 0.0, 0.5, ()),  # on the carriageway
    ]
    plan = decide(features(pts), street(), rules=only("mapped"))
    by_id = {p.id: p for p in plan.placements}
    assert set(by_id) == {"mapped/osm:node/1", "mapped/osm:node/2"}
    assert (by_id["mapped/osm:node/1"].x, by_id["mapped/osm:node/1"].y) == (10.0, 30.0)
    assert by_id["mapped/osm:node/1"].model == "pine_a"
    assert all(p.rule == "mapped" and p.category == "tree" and p.tier == 0 for p in plan.placements)
    assert plan.rejected == {"mapped:carriageway": 1}


def test_mapped_furniture_on_the_carriageway_is_pushed_to_the_kerb() -> None:
    pts = [
        PropPoint("osm:node/5", "bench", 20.0, 1.0, ()),
        PropPoint("osm:node/6", "post_box", -30.0, -12.0, ()),
    ]
    plan = decide(features(pts), street(), rules=only("mapped"))
    bench = next(p for p in plan.placements if p.category == "bench")
    assert bench.x == pytest.approx(20.0) and bench.y == pytest.approx(3.0 + gp.STOP_KERB_M)
    # along_y: the bench's long side (y) runs along the road
    assert abs(unit(bench.heading, "y")[0]) == pytest.approx(1.0, abs=1e-6)
    box = next(p for p in plan.placements if p.category == "mailbox")
    assert (box.x, box.y) == (-30.0, -12.0)
    # road_neg_y: its -y side faces the road (north of it), so +y points south
    assert unit(box.heading, "y")[1] == pytest.approx(-1.0, abs=1e-6)


# --------------------------------------------------------------------------------------
# Signals and stop signs
# --------------------------------------------------------------------------------------


def crossroads(oneway_east: bool = False, highway: str = "secondary") -> RoadGraph:
    arms = {"w": (-100, 0), "e": (100, 0), "s": (0, -100), "n": (0, 100)}
    edges = []
    for name, (x, y) in arms.items():
        if name == "e" and oneway_east:
            edges.append(edge(name, "c", name, [(0, 0), (x, y)], highway, 8.0, oneway=True))
        else:
            edges.append(edge(name, name, "c", [(x, y), (0, 0)], highway, 8.0))
    return graph(*edges)


def test_signals_one_per_approach_on_the_right_facing_the_traffic() -> None:
    feats = features([PropPoint("osm:node/9", "traffic_signals", 2.0, 1.0, ())])
    plan = decide(feats, crossroads(), rules=only("signals"))
    assert plan.signal_junctions == ("c",)
    lights = {p.id.rsplit("/", 1)[1]: p for p in plan.placements}
    assert set(lights) == {"w", "e", "s", "n"}
    for name, (dx, dy) in {"w": (1, 0), "e": (-1, 0), "s": (0, 1), "n": (0, -1)}.items():
        p = lights[name]
        # Behind the crossing road, on the right of traffic travelling (dx, dy).
        assert p.x * dx + p.y * dy < -4.0
        assert p.x * dy - p.y * dx == pytest.approx(4.0 + gp.SIGNAL_KERB_M)
        # +y runs with the approaching traffic (heads face it), -x reaches over the road.
        assert unit(p.heading, "y") == pytest.approx((dx, dy), abs=1e-6)
        assert p.category == "traffic_light" and p.rule == "signals"


def test_left_hand_signals_stand_on_the_left_still_facing_the_traffic() -> None:
    feats = features([PropPoint("osm:node/9", "traffic_signals", 2.0, 1.0, ())])
    rules = dataclasses.replace(only("signals"), right_hand=False)
    plan = decide(feats, crossroads(), rules=rules)
    right = decide(feats, crossroads(), rules=only("signals"))
    lights = {p.id.rsplit("/", 1)[1]: p for p in plan.placements}
    right_lights = {p.id.rsplit("/", 1)[1]: p for p in right.placements}
    assert set(lights) == {"w", "e", "s", "n"}
    for name, (dx, dy) in {"w": (1, 0), "e": (-1, 0), "s": (0, 1), "n": (0, -1)}.items():
        p = lights[name]
        assert p.x * dx + p.y * dy < -4.0
        # On the left of traffic travelling (dx, dy).
        assert p.x * dy - p.y * dx == pytest.approx(-(4.0 + gp.SIGNAL_KERB_M))
        # The same heading as on the right (heads face the arriving cars), so the same
        # phase; the arm would reach away from the road, so the short-arm model.
        assert p.heading == pytest.approx(right_lights[name].heading)
        assert unit(p.heading, "y") == pytest.approx((dx, dy), abs=1e-6)
        assert p.model == "signal" and p.category == "traffic_light"
    assert plan.signal_phases == right.signal_phases


def test_signal_phases_alternate_and_match_the_light_models() -> None:
    feats = features([PropPoint("osm:node/9", "traffic_signals", 2.0, 1.0, ())])
    plan = decide(feats, crossroads(), rules=only("signals"))
    phases = {e: ph for n, e, ph in plan.signal_phases if n == "c"}
    assert phases == {"w": 2, "e": 2, "s": 1, "n": 1}
    for p in plan.placements:
        assert gp.light_phase(p) == phases[p.id.rsplit("/", 1)[1]]
    assert not any("another phase" in n for n in plan.notes)


def test_skewed_crossing_alternates_and_turns_the_light_into_its_window() -> None:
    # two roads crossing at 50 degrees, both approach axes inside the 60-150 window
    arms = {"a": 65.0, "b": 115.0, "c2": 245.0, "d": 295.0}
    edges = []
    for name, ang in arms.items():
        x, y = 100 * math.cos(math.radians(ang)), 100 * math.sin(math.radians(ang))
        edges.append(edge(name, name, "c", [(x, y), (0, 0)], "secondary", 8.0))
    feats = features([PropPoint("osm:node/9", "traffic_signals", 0.0, 0.0, ())])
    plan = decide(feats, graph(*edges), rules=only("signals"))
    phases = {e: ph for _, e, ph in plan.signal_phases}
    assert phases["a"] == phases["c2"] != phases["b"] == phases["d"]
    assert len(plan.placements) == 4
    for p in plan.placements:
        name = p.id.rsplit("/", 1)[1]
        assert gp.light_phase(p) == phases[name]
        # turned by no more than needed to reach the window
        travel = (arms[name] + 180.0) % 360.0
        off = abs((p.heading + 90.0 - travel + 180.0) % 360.0 - 180.0)
        assert off < 25.0


def test_no_signal_for_a_one_way_exit() -> None:
    feats = features([PropPoint("osm:node/9", "traffic_signals", 0.0, 0.0, ())])
    plan = decide(feats, crossroads(oneway_east=True), rules=only("signals"))
    assert sorted(p.id.rsplit("/", 1)[1] for p in plan.placements) == ["n", "s", "w"]


def test_unmapped_junction_gets_no_signals() -> None:
    plan = decide(features(), crossroads(), rules=only("signals"))
    assert plan.placements == ()


def t_junction() -> RoadGraph:
    return graph(
        edge("w", "w", "c", [(-100, 0), (0, 0)], "secondary", 7.5),
        edge("e", "c", "e", [(0, 0), (100, 0)], "secondary", 7.5),
        edge("s", "s", "c", [(0, -100), (0, 0)], "residential", 6.0),
    )


def test_stop_sign_on_the_minor_approach() -> None:
    plan = decide(features(), t_junction(), rules=only("stop_signs"), stop=True)
    assert len(plan.placements) == 1
    sign = plan.placements[0]
    assert sign.x == pytest.approx(3.0 + gp.STOP_KERB_M)
    assert sign.y == pytest.approx(-(7.5 / 2 + gp.SIGNAL_BACK_M))
    assert unit(sign.heading, "y") == pytest.approx((0.0, 1.0), abs=1e-6)


def test_left_hand_stop_sign_on_the_left_facing_the_traffic() -> None:
    rules = dataclasses.replace(only("stop_signs"), right_hand=False)
    plan = decide(features(), t_junction(), rules=rules, stop=True)
    assert len(plan.placements) == 1
    sign = plan.placements[0]
    assert sign.x == pytest.approx(-(3.0 + gp.STOP_KERB_M))
    assert unit(sign.heading, "y") == pytest.approx((0.0, 1.0), abs=1e-6)


def test_stop_sign_without_a_stock_model_is_reported_not_faked() -> None:
    plan = decide(features(), t_junction(), rules=only("stop_signs"))
    assert plan.placements == ()
    assert plan.rejected == {"stop_signs:no model for stop_sign": 1}


def test_signalised_junction_gets_no_stop_signs() -> None:
    feats = features([PropPoint("osm:node/9", "traffic_signals", 0.0, 0.0, ())])
    plan = decide(feats, t_junction(), rules=only("signals", "stop_signs"), stop=True)
    assert {p.category for p in plan.placements} == {"traffic_light"}


# --------------------------------------------------------------------------------------
# Lamps, street trees, commercial streets
# --------------------------------------------------------------------------------------


def test_lamps_alternate_sides_set_back_where_built_up() -> None:
    homes = row_of_houses(25.0) + row_of_houses(-25.0, prefix="s")
    plan = decide(features(), street(), homes, rules=only("lamps"))
    lamps = sorted(plan.placements, key=lambda p: p.x)
    assert len(lamps) >= 4
    for a, b in itertools.pairwise(lamps):
        assert b.x - a.x == pytest.approx(gp.LAMP_SPACING_M["residential"], abs=0.01)
        assert math.copysign(1, a.y) != math.copysign(1, b.y)
    for p in lamps:
        assert abs(p.y) == pytest.approx(3.0 + gp.LAMP_SETBACK_M)
        # The arm (-x) reaches over the road: +x points away from it.
        assert unit(p.heading, "x")[1] * p.y > 0
        assert p.dynamic and p.model == "lamp"
    assert decide(features(), street(), rules=only("lamps")).placements == ()


def test_lamp_model_by_road_class() -> None:
    homes = row_of_houses(25.0)
    plan = decide(features(), street("secondary", 7.5), homes, rules=only("lamps"))
    assert {p.model for p in plan.placements} == {"lamp_big"}


def test_street_trees_both_sides_with_jitter_off_the_carriageway() -> None:
    plan = decide(features(), street(), rules=only("street_trees"))
    trees = plan.placements
    assert len(trees) > 10
    assert {math.copysign(1, p.y) for p in trees} == {1.0, -1.0}
    offsets = sorted(abs(p.y) for p in trees)
    assert offsets[0] >= 3.0 + gp.MARGINS_M["tree"][0]
    assert len({round(o, 3) for o in offsets}) > len(offsets) // 2  # jittered
    assert {p.model for p in trees} == {"elm_a", "elm_b"}


def test_commercial_street_gets_hydrants_and_bins() -> None:
    shops = row_of_houses(18.0, cls="retail") + row_of_houses(-18.0, cls="retail", prefix="r")
    plan = decide(features(), street("tertiary", 7.0), shops, rules=only("commercial"))
    kinds = {p.category for p in plan.placements}
    assert kinds == {"hydrant", "bin"}
    # Hydrants on the right-hand side of the edge's direction (+x): south.
    assert all(p.y < 0 for p in plan.placements if p.category == "hydrant")
    homes = row_of_houses(18.0)
    assert (
        decide(features(), street("tertiary", 7.0), homes, rules=only("commercial")).placements
        == ()
    )


# --------------------------------------------------------------------------------------
# Parks and forest
# --------------------------------------------------------------------------------------


def test_parks_get_trees_and_bushes_but_not_on_the_pitch() -> None:
    park = area("osm:way/50", "park", square(-150, 20, 150, 190))
    pitch = area("osm:way/51", "sport", square(-40, 60, 40, 120))
    plan = decide(features(areas=[park, pitch]), street(), rules=only("parks"))
    assert {p.category for p in plan.placements} == {"tree", "bush"}
    for p in plan.placements:
        assert -150 <= p.x <= 150 and 20 <= p.y <= 190
        assert not (-40 <= p.x <= 40 and 60 <= p.y <= 120)
        assert p.source == "osm:way/50"


def test_forest_is_denser_near_roads_and_edges_and_stays_out_of_water() -> None:
    wood = area("osm:way/60", "wood", square(-180, 10, 180, 190))
    water = pond(-30, 100, 30, 150)
    plan = decide(features(areas=[wood]), street(), water=water, rules=only("forest"))
    trees = [p for p in plan.placements if p.rule == "forest"]
    assert len(trees) > 50 and plan.forest_spacing_m == gp.FOREST_SPACING_M[0]
    xy = np.array([(p.x, p.y) for p in trees])
    assert not ((xy[:, 0] > -32) & (xy[:, 0] < 32) & (xy[:, 1] > 98) & (xy[:, 1] < 152)).any()
    near = (xy[:, 1] < 40).sum() / (360 * 30)
    inner = ((xy[:, 1] > 80) & (np.abs(xy[:, 0]) < 120) & (xy[:, 1] < 150)).sum() / (
        240 * 70 - 60 * 50
    )
    assert near > 2 * inner


def test_forest_grid_follows_the_budget_and_groups_fill_the_interior() -> None:
    wood = area("osm:way/60", "wood", square(-180, 10, 180, 190))
    budget = gp.PropBudget(total=300, per_tile=300)
    plan = decide(features(areas=[wood]), street(), rules=only("forest"), budget=budget)
    assert plan.forest_spacing_m is not None
    assert plan.forest_spacing_m > gp.FOREST_SPACING_M[0]
    assert len(plan.placements) <= 300
    groups = [p for p in plan.placements if p.model == "copse"]
    assert groups and all(p.value < gp.FOREST_GROUP_MAX_V for p in groups)
    assert all(p.tier == 5 for p in groups)


def test_broadleaf_wood_gets_no_conifers() -> None:
    wood = area("osm:way/60", "wood", square(-180, 10, 180, 190), leaf_type="broadleaved")
    plan = decide(features(areas=[wood]), street(), rules=only("forest"))
    assert {p.model for p in plan.placements} == {"oak_c"}


# --------------------------------------------------------------------------------------
# Keep-out and determinism
# --------------------------------------------------------------------------------------


def busy_scene() -> tuple[PropFeatures, RoadGraph, list[Building], WaterBuild]:
    g = graph(
        edge("e", "a", "b", [(-150, 0), (150, 0)], "residential"),
        edge("f", "b", "c", [(150, 0), (150, 150)], "tertiary", 7.0),
        edge("p", "p1", "p2", [(-150, 7), (150, 7)], "footway", 2.0, mode="pedestrian"),
    )
    homes = row_of_houses(25.0) + row_of_houses(-25.0, prefix="s") + [house("big", 0, 12, 20, 6)]
    pts = [
        PropPoint(f"osm:node/{k}", "tree", float(x), 40.0, ())
        for k, x in enumerate(range(-100, 101, 25))
    ]
    pts.append(PropPoint("osm:node/99", "bench", 60.0, -10.0, ()))
    wood = area("osm:way/60", "wood", square(-180, 60, 120, 190))
    park = area("osm:way/50", "park", square(-180, -190, 0, -40))
    return features(pts, [wood, park]), g, homes, pond(-30, 100, 30, 150)


def test_keep_out_invariants() -> None:
    feats, g, homes, water = busy_scene()
    plan = decide(feats, g, homes, water)
    assert plan.placements
    xy = np.array([(p.x, p.y) for p in plan.placements])
    for p in plan.placements:
        margins = gp.MARGINS_M["tree" if p.category in ("tree", "bush") else "furniture"]
        if p.category == "bush":
            margins = gp.MARGINS_M["bush"]
        # Not on (or too close to) the carriageways.
        assert abs(p.y) - 3.0 >= margins[0] - 1e-6 or abs(p.x) > 150
        assert abs(p.x - 150) - 3.5 >= margins[0] - 1e-6 or p.y < -5 or p.x < 140
        # Not on the footpath strip.
        assert abs(p.y - 7.0) - 1.0 >= margins[1] - 1e-6 or abs(p.x) > 150
        # Not in a building, not in the pond.
        for b in homes:
            x0, y0 = b.outer.min(axis=0)
            x1, y1 = b.outer.max(axis=0)
            assert not (x0 < p.x < x1 and y0 < p.y < y1)
        assert not (-30 <= p.x <= 30 and 100 <= p.y <= 150)
    # Clearance discs do not overlap.
    d = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1])
    np.fill_diagonal(d, np.inf)
    assert d.min() >= 2 * min(gp.CLEARANCE_M.values()) - 1e-6
    assert [p.id for p in plan.placements] == sorted(p.id for p in plan.placements)


def test_output_is_independent_of_input_order() -> None:
    feats, g, homes, water = busy_scene()
    first = decide(feats, g, homes, water)
    rng = random.Random(7)
    points, areas, shuffled_homes = list(feats.points), list(feats.areas), list(homes)
    rng.shuffle(points)
    rng.shuffle(areas)
    rng.shuffle(shuffled_homes)
    edges = list(g.edges)
    rng.shuffle(edges)
    again = decide(features(points, areas), graph(*edges), shuffled_homes, water)
    assert again.placements == first.placements
    assert again.before == first.before and again.rejected == first.rejected


def test_jitter_and_model_choice_are_hashes_of_stable_ids() -> None:
    alone = decide(features(), street(), rules=only("street_trees")).placements
    # Another street elsewhere does not move or re-model the trees of the first one.
    g = graph(
        edge("e", "a", "b", [(-150, 0), (150, 0)]),
        edge("z", "c", "d", [(-150, 150), (150, 150)]),
    )
    both = decide(features(), g, rules=only("street_trees")).placements
    mine = [p for p in both if p.source == "e"]
    assert mine == list(alone)
    assert gp._h("a", 1) == gp._h("a", 1) != gp._h("a", 2)
    chosen = models().pick("street_tree", "street_trees/e/l0")
    assert chosen is not None and chosen == models().pick("street_tree", "street_trees/e/l0")


def test_signal_moves_to_the_other_kerb_when_the_usual_side_is_a_footpath() -> None:
    feats = features([PropPoint("osm:node/9", "traffic_signals", 2.0, 1.0, ())])
    g = crossroads()
    walk = edge("fw", "f1", "f2", [(-80.0, -5.2), (-3.0, -5.2)], "footway", 2.0, mode="pedestrian")
    g = graph(*g.edges, walk)
    plan = decide(feats, g, rules=only("signals"))
    lights = {p.id.rsplit("/", 1)[1]: p for p in plan.placements}
    assert set(lights) == {"w", "e", "s", "n"}
    w = lights["w"]
    assert not (w.x < -3.0 and abs(w.y + 5.2) < 2.0)  # not on the footway
    phases = {e: ph for _, e, ph in plan.signal_phases}
    assert gp.light_phase(w) == phases["w"]
    assert any(
        k.startswith("signals:placed ") and k != "signals:placed near" for k in plan.rejected
    )


def test_approach_without_a_legal_light_is_left_unlit() -> None:
    feats = features([PropPoint("osm:node/9", "traffic_signals", 2.0, 1.0, ())])
    blocks = [
        house("osm:way/80", -30.0, -5.0, 52.0, 3.0),  # usual side of the west approach
        house("osm:way/81", -30.0, 5.0, 52.0, 3.0),  # its other kerb
        house("osm:way/82", 30.0, -5.0, 52.0, 3.0),  # its far side
    ]
    plan = decide(feats, crossroads(), buildings=blocks, rules=only("signals"))
    lit = {e for _, e, _ in plan.signal_phases}
    placed = {p.id.rsplit("/", 1)[1] for p in plan.placements}
    assert "w" not in placed and "w" not in lit
    assert lit == placed and lit
    assert plan.rejected.get("signals:no legal spot", 0) >= 1
    assert any("left unlit" in n for n in plan.notes)


def test_signal_keeps_clear_of_a_close_parallel_carriageway() -> None:
    # A one-way pair: the light of the left carriageway must not stand in the narrow
    # strip between the two (it would be between two queues).
    feats = features([PropPoint("osm:node/9", "traffic_signals", 0.0, 0.0, ())])
    cross = edge("x", "xa", "xb", [(-6.0, -100.0), (-6.0, 100.0)], "secondary", 8.0)
    a = edge("a", "a0", "ja", [(-100.0, 2.6), (-6.0, 2.6)], "secondary", 3.0, oneway=True)
    b = edge("b", "jb", "b0", [(-6.0, -2.6), (-100.0, -2.6)], "secondary", 3.0, oneway=True)
    nodes = {
        "xa": RoadNode("xa", -6.0, -100.0),
        "xb": RoadNode("xb", -6.0, 100.0),
        "a0": RoadNode("a0", -100.0, 2.6),
        "ja": RoadNode("ja", -6.0, 2.6),
        "jb": RoadNode("jb", -6.0, -2.6),
        "b0": RoadNode("b0", -100.0, -2.6),
    }
    # Split the crossing road at both junctions.
    x1 = edge("x1", "xa", "jb", [(-6.0, -100.0), (-6.0, -2.6)], "secondary", 8.0)
    x2 = edge("x2", "jb", "ja", [(-6.0, -2.6), (-6.0, 2.6)], "secondary", 8.0)
    x3 = edge("x3", "ja", "xb", [(-6.0, 2.6), (-6.0, 100.0)], "secondary", 8.0)
    del cross
    g = RoadGraph(tuple(nodes.values()), (a, b, x1, x2, x3))
    feats = features([PropPoint("osm:node/9", "traffic_signals", -6.0, 2.6, ())])
    plan = decide(feats, g, rules=only("signals"))
    for p in plan.placements:
        if p.id.endswith("/a"):
            # Right of eastbound traffic on a is toward b: the strip between is 2.2 m.
            assert not (-1.1 < p.y < 1.1 and p.x < -6.0)


def test_a_tree_on_a_stair_or_pump_is_nudged_aside_not_dropped() -> None:
    from saearth.generate.airfield import _keep_edge

    # A door walk from a house front down to the street, and a pump keep-out.
    stair = _keep_edge("stair:0", "stairs", ((20.0, 30.0), (20.0, 4.0)), 1.2)
    pump = _keep_edge("pump:p:0", "forecourt", ((-60.8, 30.0), (-59.2, 30.0)), 3.0)
    pts = [
        PropPoint("osm:node/1", "tree", 20.0, 20.0, ()),  # on the walk
        PropPoint("osm:node/2", "tree", -60.0, 30.0, ()),  # on the pump
        PropPoint("osm:node/3", "tree", 0.0, 0.5, ()),  # on the carriageway: dropped
    ]
    plan = gp.decide_props(
        features(pts),
        models(False),
        graph=street(),
        extent=EXTENT,
        rules=only("mapped"),
        keep_out=(stair, pump),
    )
    by_id = {p.id: p for p in plan.placements}
    assert set(by_id) == {"mapped/osm:node/1", "mapped/osm:node/2"}
    walk = by_id["mapped/osm:node/1"]
    # Clear of the walk by the tree's margin, and within the nudge radius.
    assert abs(walk.x - 20.0) >= 0.6 + gp.MARGINS_M["tree"][0] - 1e-6
    assert math.hypot(walk.x - 20.0, walk.y - 20.0) <= max(gp.NUDGE_RADII_M) + 1e-6
    at_pump = by_id["mapped/osm:node/2"]
    assert math.hypot(at_pump.x + 60.0, at_pump.y - 30.0) <= max(gp.NUDGE_RADII_M) + 1e-6
    assert plan.nudged == {"mapped": 2}
    assert plan.rejected == {"mapped:carriageway": 1}
    # The same again (deterministic).
    again = gp.decide_props(
        features(pts),
        models(False),
        graph=street(),
        extent=EXTENT,
        rules=only("mapped"),
        keep_out=(stair, pump),
    )
    assert again.placements == plan.placements


def test_a_prop_1_m_past_the_box_edge_is_skipped_not_raised() -> None:
    # Bellefonte, 2026-11-27: tile_index raised for points just outside the core box.
    pts = [
        PropPoint("osm:node/1", "tree", 3001.0, 2950.0, ()),
        PropPoint("osm:node/2", "tree", 2950.0, 2950.0, ()),
    ]
    plan = gp.decide_props(features(pts), models(), extent=(2800.0, 3020.0), rules=only("mapped"))
    assert {p.id for p in plan.placements} == {"mapped/osm:node/2"}
    assert plan.rejected.get("mapped:outside the core box") == 1
