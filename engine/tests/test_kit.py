"""The lived-in kit (docs/spikes/33-lived-in-kit.md): the kit style, the kit fetch's
query, parse and cache, the rules on small synthetic scenes, the keep-outs, the budget,
the offline measure and the fence geometry."""

from __future__ import annotations

import dataclasses
import itertools
import json
import os
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from saearth.fetch import kit as fkit
from saearth.generate import kit as gkit
from saearth.generate import kit_space as gspace
from saearth.generate.building_class import road_fronts
from saearth.generate.kit_fences import fence_structures, merge_structures
from saearth.generate.kit_style import KitStyle, KitStyleError, load_kit_style, parse_kit_lines
from saearth.generate.props import ground_heights
from saearth.model.buildings import Building
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import RoadEdge, RoadGraph
from test_props_rules import edge, graph, house

EXTENT = (-200.0, 200.0)
BOX = (41.13, -77.46, 41.14, -77.44)


# --------------------------------------------------------------------------------------
# Style
# --------------------------------------------------------------------------------------


def test_default_kit_file_and_preset_parse() -> None:
    style = load_kit_style("ne-us-small-town")
    assert style.roles("pole") and style.roles("dumpster") and style.roles("chainlink")
    assert style.num("poles", "span") == 30.0
    assert style.num("budget", "poles") == 1500
    for m in style.roles("chainlink"):
        assert m.axis in ("x", "y") and m.length_m > 0


def test_preset_lines_replace_keys() -> None:
    base = parse_kit_lines("kit poles span=30 setback=0.6\nkit model pole p id=1")
    top = parse_kit_lines("other line\nkit poles span=40", base=base)
    assert top.num("poles", "span") == 40.0
    assert top.num("poles", "setback") == 0.6
    assert [m.name for m in top.models] == ["p"]


def test_bad_kit_lines_are_errors() -> None:
    with pytest.raises(KitStyleError):
        parse_kit_lines("kit poles nonsense=1")
    with pytest.raises(KitStyleError):
        parse_kit_lines("kit wires span=1")
    with pytest.raises(KitStyleError):
        parse_kit_lines("kit model pole p")


# --------------------------------------------------------------------------------------
# Fetch
# --------------------------------------------------------------------------------------

SAMPLE = {
    "osm3s": {"timestamp_osm_base": "2026-11-26T00:00:00Z"},
    "elements": [
        {"type": "node", "id": 1, "lat": 41.135, "lon": -77.45, "tags": {"power": "pole"}},
        {"type": "node", "id": 2, "lat": 41.136, "lon": -77.45},
        {"type": "node", "id": 3, "lat": 41.136, "lon": -77.449},
        {"type": "node", "id": 4, "lat": 41.135, "lon": -77.451, "tags": {"name": "x"}},
        {
            "type": "way",
            "id": 10,
            "nodes": [2, 3],
            "tags": {"barrier": "fence", "fence_type": "wood", "colour": "white", "foo": "bar"},
        },
        {"type": "way", "id": 11, "nodes": [2, 3], "tags": {"highway": "residential"}},
    ],
}


def test_query_is_stable_and_names_the_tags() -> None:
    q = fkit.overpass_kit_query(*BOX)
    assert q == fkit.overpass_kit_query(*BOX)
    for text in (
        'node["power"~"^(pole|',
        'way["barrier"~"^(city_wall|fence',
        'node["advertising"]',
    ):
        assert text in q
    assert "bench" not in q  # the props source asks for benches


def test_parse_keeps_wanted_tags_only() -> None:
    raw = fkit.parse_kit_overpass(json.dumps(SAMPLE).encode())
    assert [p.feature_id for p in raw.points] == ["osm:node/1"]
    assert [w.feature_id for w in raw.ways] == ["osm:way/10"]
    assert dict(raw.ways[0].tags) == {"barrier": "fence", "colour": "white", "fence_type": "wood"}
    assert raw.counts() == {"n:power=pole": 1, "w:barrier=fence": 1}


def test_fetch_caches_and_offline_misses(tmp_path: Path) -> None:
    calls: list[bytes] = []

    def post(url: str, body: bytes) -> bytes:
        calls.append(body)
        return json.dumps(SAMPLE).encode()

    with pytest.raises(fkit.KitFetchError):
        fkit.fetch_kit(tmp_path, *BOX, offline=True)
    first = fkit.fetch_kit(tmp_path, *BOX, post=post, sleep=lambda s: None)
    again = fkit.fetch_kit(tmp_path, *BOX, post=post, sleep=lambda s: None)
    assert len(calls) == 1
    assert first.sha256 == again.sha256
    assert fkit.fetch_kit(tmp_path, *BOX, offline=True).raw.points[0].feature_id == "osm:node/1"


def test_fetch_failure_caches_nothing(tmp_path: Path) -> None:
    def post(url: str, body: bytes) -> bytes:
        raise OSError("down")

    with pytest.raises(fkit.KitFetchError):
        fkit.fetch_kit(tmp_path, *BOX, post=post, sleep=lambda s: None)
    with pytest.raises(fkit.KitFetchError):
        fkit.fetch_kit(tmp_path, *BOX, offline=True)


@pytest.mark.skipif(not os.environ.get("SAEARTH_NETWORK_TESTS"), reason="network tests off")
def test_network_fetch_lock_haven(tmp_path: Path) -> None:
    from saearth.fetch.roads import roads_bbox

    frame = LocalFrame(41.1378, -77.4508)
    found = fkit.fetch_kit(tmp_path, *roads_bbox(frame, (-500.0, 500.0)))
    assert found.raw.coords


# --------------------------------------------------------------------------------------
# Scenes
# --------------------------------------------------------------------------------------


def model(
    role: str, name: str, box: tuple[float, float, float, float], height: float, **kw: Any
) -> gkit.KitModelInfo:
    return gkit.KitModelInfo(
        role=role,
        name=name,
        model_id=kw.pop("model_id", 1000),
        facing=kw.pop("facing", "along_x"),
        box=box,
        base_z=-0.5,
        height=height,
        dynamic=kw.pop("dynamic", False),
        **kw,
    )


MODELS = {
    "pole": (model("pole", "pole", (-0.25, -0.25, 0.25, 0.25), 12.0, model_id=1308),),
    "dumpster": (model("dumpster", "dump", (-1.1, -0.7, 1.1, 0.7), 1.5, model_id=1345),),
    "bags": (model("bags", "bag", (-0.5, -0.5, 0.5, 0.5), 0.9, model_id=1264),),
    "pallets": (model("pallets", "pal", (-0.9, -0.9, 0.9, 0.9), 1.5, model_id=1685),),
    "crates": (model("crates", "crate", (-1.5, -0.75, 1.5, 0.75), 1.4, model_id=944),),
    "drums": (model("drums", "drum", (-0.4, -0.4, 0.4, 0.4), 1.2, model_id=935),),
    "bale": (model("bale", "bale", (-0.8, -0.7, 0.8, 0.7), 1.6, model_id=1454),),
    "vending": (model("vending", "vend", (-0.6, -0.3, 0.6, 0.3), 2.2, model_id=1209),),
    "chainlink": (
        model(
            "chainlink",
            "c25",
            (-0.03, -12.8, 0.03, 12.8),
            1.4,
            model_id=982,
            axis="y",
            length_m=25.65,
        ),
        model(
            "chainlink", "c6", (-0.03, -3.2, 0.03, 3.2), 1.4, model_id=983, axis="y", length_m=6.45
        ),
    ),
}

STYLE = load_kit_style("ne-us-small-town")


def scene(
    buildings: list[Building],
    *,
    keep: Sequence[RoadEdge] = (),
    walks: Sequence[tuple[Any, float]] = (),
    features: gkit.KitFeatures | None = None,
    extra_edges: Sequence[RoadEdge] = (),
    style: KitStyle = STYLE,
    sidewalks: Sequence[tuple[Any, float]] = (),
) -> tuple[gkit.KitPlan, gspace.KitSpace, RoadGraph]:
    g = graph(edge("e", "a", "b", [(-180, 0), (180, 0)]), *extra_edges)
    space = gspace.KitSpace.build(
        graph=g,
        buildings=buildings,
        water=None,
        extent=EXTENT,
        keep_edges=keep,
        walk_lines=walks,
        sidewalk_lines=sidewalks,
    )
    plan = gkit.decide_kit(
        style,
        MODELS,
        space,
        features=features,
        graph=g,
        buildings=buildings,
        fronts=road_fronts(buildings, g),
    )
    return plan, space, g


def row_of_houses(n: int = 12, y: float = 15.0) -> list[Building]:
    return [house(f"h{k:02d}", -165 + k * 30.0, y) for k in range(n)]


def test_poles_stand_on_the_fronted_side_off_the_road() -> None:
    plan, _space, _ = scene(row_of_houses())
    poles = [p for p in plan.placements if p.category == "pole"]
    assert len(poles) == 6  # 3.3 fronts per 100 m: the open span, 60 m
    for p in poles:
        assert p.y > 3.0  # north, the side the houses are on, beyond the 3 m half width
        assert p.y < 10.0
    xs = sorted(p.x for p in poles)
    assert min(np.diff(xs)) >= 15.0 - 1e-6
    # The heading runs the model's x (the line) along the street.
    assert all(round(p.heading) % 180 == 0 for p in poles)


def test_closer_houses_take_the_shorter_span() -> None:
    houses = [house(f"h{k:02d}", -170 + k * 14.0, 15.0) for k in range(24)]
    plan, _, _ = scene(houses)
    xs = sorted(p.x for p in plan.placements if p.category == "pole")
    assert len(xs) == 12
    assert np.allclose(np.diff(xs), 30.0)


def test_no_poles_without_fronting_buildings() -> None:
    plan, _, _ = scene([])
    assert not [p for p in plan.placements if p.category == "pole"]


def test_poles_step_past_a_walk() -> None:
    walk = (np.array([(-180.0, 4.8), (180.0, 4.8)]), 0.9)
    plan, _space, _ = scene(row_of_houses(), walks=[walk])
    poles = [p for p in plan.placements if p.category == "pole"]
    assert poles
    for p in poles:
        assert abs(p.y - 4.8) > 0.9 + 0.25  # not on the walking line


def test_poles_stand_behind_a_kerbed_sidewalk_not_in_it() -> None:
    # A 1.5 m sidewalk drawn at the kerb of the 6 m street (3.0 to 4.5 m north): the
    # first pole spot (3.8 m) is in it; the pole goes to its back edge, the walk keeps
    # its whole width (docs/spikes/38; spike 36 picture 13).
    side = (np.array([(-180.0, 3.75), (180.0, 3.75)]), 0.75)
    plan, space, _ = scene(row_of_houses(), sidewalks=[side])
    poles = [p for p in plan.placements if p.category == "pole"]
    assert poles
    for p in poles:
        assert p.y >= 4.5 + STYLE.num("poles", "behind_walk", 0.5) - 1e-6
    objs = [(p.id, p.category, np.array([[p.x, p.y]]), False) for p in plan.placements]
    assert "sidewalk" not in gspace.measure(objs, space, row_of_houses())
    # Without the sidewalk layer the same poles would stand in it.
    bare, _, _ = scene(row_of_houses())
    assert any(3.0 < p.y < 4.5 for p in bare.placements if p.category == "pole")


def test_a_stair_keeps_poles_out() -> None:
    from saearth.generate.airfield import _keep_edge

    stair = _keep_edge("stair:0", "stairs", ((-200.0, 4.5), (200.0, 4.5)), 4.0)
    plan, _, _ = scene(row_of_houses(), keep=[stair])
    for p in plan.placements:
        if p.category == "pole":
            assert abs(p.y - 4.5) > 2.0


def test_mapped_pole_suppresses_the_fallback_nearby() -> None:
    features = gkit.KitFeatures(
        (gkit.KitPoint("osm:node/1", "pole", 0.0, 6.0, (("power", "pole"),)),), (), {}
    )
    plan, _, _ = scene(row_of_houses(), features=features)
    poles = [p for p in plan.placements if p.category == "pole"]
    assert any(p.rule == "mapped" for p in poles)
    near = [p for p in poles if p.rule == "poles" and abs(p.x) < 25.0]
    assert not near


def test_dumpster_behind_a_commercial_building() -> None:
    shop = house("s1", 0.0, 20.0, 20.0, 14.0, cls="commercial")
    plan, _, _ = scene([shop])
    dumps = [p for p in plan.placements if p.category == "dumpster"]
    assert len(dumps) == 1
    d = dumps[0]
    assert d.y > 27.0  # the back wall faces north, away from the street
    assert d.y < 30.5


def test_clutter_beside_industrial_buildings_not_on_the_street_side() -> None:
    mill = house("m1", 0.0, 40.0, 40.0, 30.0, cls="industrial")
    plan, _, _ = scene([mill])
    piles = [p for p in plan.placements if p.rule == "clutter"]
    assert piles
    assert all(p.y > 25.5 for p in piles)  # never between the mill and the street


def test_farm_bales() -> None:
    barn = house("f1", 0.0, 40.0, 20.0, 12.0, cls="farm")
    plan, _, _ = scene([barn])
    # The preset sets the count (3 since docs/spikes/57).
    assert len([p for p in plan.placements if p.category == "bale"]) == int(
        STYLE.num("farm", "bales")
    )


def test_kit_never_stands_in_a_keep_out() -> None:
    houses = [*row_of_houses(), house("s1", 0.0, -25.0, 20.0, 14.0, cls="commercial")]
    plan, space, _ = scene(houses)
    objs = [
        (
            p.id,
            p.category,
            gspace.footprint_points(p.x, p.y, p.heading, plan.footprints[p.id], 0.5),
            p.id in plan.tall,
        )
        for p in plan.placements
    ]
    assert gspace.measure(objs, space, houses) == {}


def test_measure_finds_an_overlap() -> None:
    houses = row_of_houses()
    _, space, _ = scene(houses)
    bad = [
        (
            "on-road",
            "pole",
            gspace.footprint_points(0.0, 0.0, 0.0, (-0.25, -0.25, 0.25, 0.25)),
            True,
        ),
        (
            "in-house",
            "dumpster",
            gspace.footprint_points(-165.0, 15.0, 0.0, (-1, -0.7, 1, 0.7)),
            False,
        ),
    ]
    rows = gspace.measure(bad, space, houses)
    assert rows["carriageway"] == {"pole": 1}
    assert rows["building"] == {"dumpster": 1}


def test_budget_caps_poles() -> None:
    style = parse_kit_lines("kit budget poles=3", base=STYLE)
    plan, _, _ = scene(row_of_houses(), style=style)
    assert len([p for p in plan.placements if p.category == "pole"]) == 3
    assert plan.rejected.get("budget:poles", 0) > 0


def test_budget_caps_dynamic() -> None:
    models = dict(MODELS)
    models["dumpster"] = (model("dumpster", "dyn", (-1.1, -0.7, 1.1, 0.7), 1.5, dynamic=True),)
    style = parse_kit_lines("kit budget dynamic=1", base=STYLE)
    shops = [house(f"s{k}", -150 + k * 40.0, 20.0, 20.0, 14.0, cls="commercial") for k in range(5)]
    g = graph(edge("e", "a", "b", [(-180, 0), (180, 0)]))
    space = gspace.KitSpace.build(graph=g, buildings=shops, water=None, extent=EXTENT)
    plan = gkit.decide_kit(
        style, models, space, features=None, graph=g, buildings=shops, fronts=road_fronts(shops, g)
    )
    assert sum(p.dynamic for p in plan.placements) == 1


def test_deleted_by_hand_edit_stays_deleted() -> None:
    plan, _, g = scene(row_of_houses())
    first = next(p for p in plan.placements if p.category == "pole")
    houses = row_of_houses()
    space = gspace.KitSpace.build(graph=g, buildings=houses, water=None, extent=EXTENT)
    again = gkit.decide_kit(
        STYLE,
        MODELS,
        space,
        features=None,
        graph=g,
        buildings=houses,
        fronts=road_fronts(houses, g),
        deleted=frozenset({first.id}),
    )
    assert first.id not in {p.id for p in again.placements}


def test_deterministic_under_shuffled_inputs() -> None:
    houses = [*row_of_houses(), house("s1", 0.0, -25.0, 20.0, 14.0, cls="commercial")]
    plan, _, g = scene(houses)
    shuffled = list(houses)
    random.Random(4).shuffle(shuffled)
    space = gspace.KitSpace.build(graph=g, buildings=shuffled, water=None, extent=EXTENT)
    again = gkit.decide_kit(
        STYLE,
        MODELS,
        space,
        features=None,
        graph=g,
        buildings=shuffled,
        fronts=road_fronts(shuffled, g),
    )
    assert again.placements == plan.placements


# --------------------------------------------------------------------------------------
# Fences
# --------------------------------------------------------------------------------------


def fence_line(kind: str, pts, **tags: str) -> gkit.KitLine:  # type: ignore[no-untyped-def]
    t = {"barrier": kind, **tags}
    return gkit.KitLine(
        "osm:way/7",
        "wall" if kind == "wall" else kind,
        np.array(pts, dtype=float),
        tuple(sorted(t.items())),
    )


def test_chain_link_pieces_fill_a_line() -> None:
    line = fence_line("fence", [(-50.0, 60.0), (-10.0, 60.0)], fence_type="chain_link")
    plan, _, _ = scene([], features=gkit.KitFeatures((), (line,), {}))
    pieces = [p for p in plan.placements if p.category == "chainlink"]
    assert [p.model for p in pieces] == ["c25", "c6", "c6"]
    # Axis y along the line (east): heading -90.
    assert all(round(p.heading) == 270 for p in pieces)


def test_chain_link_gaps_at_a_road() -> None:
    cross = edge("c", "c1", "c2", [(-30.0, 30.0), (-30.0, 90.0)])
    line = fence_line("fence", [(-60.0, 60.0), (0.0, 60.0)], fence_type="chain_link")
    plan, space, _ = scene([], features=gkit.KitFeatures((), (line,), {}), extra_edges=[cross])
    for p in plan.placements:
        if p.category == "chainlink":
            pts = gspace.footprint_points(p.x, p.y, p.heading, plan.footprints[p.id], 0.5)
            assert space.check(pts, False) in (None, "object")


def test_fences_become_a_keep_out_for_later_stages() -> None:
    # Spike 36: road signs, placed after the kit, stood on chain-link pieces.
    from saearth.generate import roadsigns as grs

    chain = fence_line("fence", [(-50.0, 60.0), (-10.0, 60.0)], fence_type="chain_link")
    wood = fence_line("fence", [(10.0, 60.0), (50.0, 60.0)], fence_type="wood")
    plan, space, _ = scene([], features=gkit.KitFeatures((), (chain, wood), {}))
    assert any(p.category == "chainlink" for p in plan.placements) and plan.runs
    layer = gkit.fence_keep_layer(plan)
    on = np.array([-45.0, -30.0, -12.0, 15.0, 30.0, 48.0])
    assert layer.hits(on, np.full(on.size, 60.0), 0.0).all()
    assert not layer.hits(on, np.full(on.size, 61.0), 0.0).any()
    space.extra = (*space.extra, layer)
    signs = grs.SignSpace(space, 0.55, 0.25)
    assert signs.reason(-30.0, 60.0) == "fence"
    assert signs.reason(30.0, 60.1) == "fence"
    assert signs.reason(-30.0, 62.0) is None


def test_wood_fence_and_wall_become_runs_and_geometry() -> None:
    wood = fence_line("fence", [(-50.0, 60.0), (-10.0, 60.0)], fence_type="wood")
    wall = gkit.KitLine(
        "osm:way/8",
        "wall",
        np.array([(10.0, 60.0), (40.0, 60.0)]),
        (("barrier", "wall"), ("material", "stone")),
    )
    plan, _, _ = scene([], features=gkit.KitFeatures((), (wood, wall), {}))
    kinds = sorted((r.kind, r.look) for r in plan.runs)
    assert kinds == [("panel", "wood"), ("wall", "stone")]
    st = fence_structures(
        plan.runs, {"wood": "wall_barnwood", "stone": "wall_stone"}, lambda x, y: np.zeros_like(x)
    )
    assert st.triangles > 0 and st.collision_triangles > 0
    assert set(st.looks.values()) == {"wall_barnwood", "wall_stone"}
    # A wall's top faces up; every triangle stays inside its tile.
    tops = []
    for t in st.tiles.values():
        tri = t.positions.reshape(-1, 3, 3)
        n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        tops += list(n[np.abs(n[:, 2]) > 1e-6][:, 2])
    assert tops and all(z > 0 for z in tops)


def test_a_mapped_hedge_is_built_as_a_solid_hedge_block() -> None:
    # Spike 54: mapped hedges were skipped ("mapped lines not built yet").
    hedge = fence_line("hedge", [(-50.0, 60.0), (-10.0, 60.0)])
    plan, _, _ = scene([], features=gkit.KitFeatures((), (hedge,), {}))
    (run,) = plan.runs
    assert (run.kind, run.look) == ("hedge", "hedge")
    assert run.height_m == pytest.approx(STYLE.num("fences", "hedge_height"))
    assert run.thick_m == pytest.approx(STYLE.num("fences", "hedge_thick")) and run.thick_m > 0.5
    assert not any("hedge" in n for n in plan.notes)
    st = fence_structures(plan.runs, {"hedge": "wall_hedge"}, lambda x, y: np.zeros_like(x))
    assert st.triangles > 0 and st.collision_triangles > 0
    assert set(st.looks.values()) == {"wall_hedge"}
    # A style without a hedge look leaves hedges out and says so.
    bare = dataclasses.replace(
        STYLE,
        rules={
            **STYLE.rules,
            "fences": {k: v for k, v in STYLE.rules["fences"].items() if k != "hedge"},
        },
    )
    plan2, _, _ = scene([], features=gkit.KitFeatures((), (hedge,), {}), style=bare)
    assert not plan2.runs
    assert any("hedge 1" in n for n in plan2.notes)


def test_merge_structures_moves_look_indices() -> None:
    a = fence_structures(
        [gkit.FenceRun("r1", "w", "panel", "wood", np.array([(0.0, 0.0), (4.0, 0.0)]), 1.2, 0.0)],
        {"wood": "A"},
        lambda x, y: np.zeros_like(x),
    )
    b = fence_structures(
        [gkit.FenceRun("r2", "w", "wall", "wall", np.array([(0.0, 1.0), (4.0, 1.0)]), 1.6, 0.3)],
        {"wall": "B"},
        lambda x, y: np.zeros_like(x),
    )
    m = merge_structures(a, b)
    assert m.look_names == ("fence_wood", "fence_wall")
    tile = next(iter(m.tiles.values()))
    assert set(tile.face_looks.tolist()) == {0, 1}
    assert m.triangles == a.triangles + b.triangles


def test_ground_heights_for_kit_placements() -> None:
    plan, _, _ = scene(row_of_houses())
    z = ground_heights(plan.placements, lambda x, y: np.full_like(x, 10.0))
    assert np.allclose(z, 10.0 + 0.5 - 0.03)


def test_features_from_raw() -> None:
    raw = fkit.parse_kit_overpass(json.dumps(SAMPLE).encode())
    frame = LocalFrame(41.1355, -77.45)
    f = gkit.build_kit_features(raw, frame, (-500.0, 500.0))
    assert [p.kind for p in f.points] == ["pole"]
    assert [ln.kind for ln in f.lines] == ["fence"]
    assert f.counts == {"n:power=pole": 1, "w:barrier=fence": 1}


def test_one_side_along_a_whole_street() -> None:
    from dataclasses import replace

    a = replace(edge("w1", "a", "m", [(-180, 0), (0, 0)]), name="Main Street")
    b = replace(edge("w2", "n", "m", [(180, 0), (0, 0)]), name="Main Street")  # reversed
    g = graph(a, b)
    houses = [house(f"h{k:02d}", -170 + k * 14.0, 15.0) for k in range(12)]  # west half only
    houses += [house("s00", 100.0, -15.0), house("s01", 130.0, -15.0)]  # two on the south, east
    houses += [house("n00", 60.0, 15.0)]
    space = gspace.KitSpace.build(graph=g, buildings=houses, water=None, extent=EXTENT)
    plan = gkit.decide_kit(
        STYLE,
        MODELS,
        space,
        features=None,
        graph=g,
        buildings=houses,
        fronts=road_fronts(houses, g),
    )
    poles = [p for p in plan.placements if p.category == "pole"]
    assert any(p.x > 0 for p in poles) and any(p.x < 0 for p in poles)
    assert all(p.y > 0 for p in poles)  # the street's side: north, also on the east edge


def test_no_fallback_poles_on_a_commercial_street_mapped_kept() -> None:
    shops = [house(f"s{k:02d}", -165 + k * 15.0, 15.0, cls="commercial") for k in range(20)]
    features = gkit.KitFeatures(
        (gkit.KitPoint("osm:node/1", "pole", 0.0, 6.0, (("power", "pole"),)),), (), {}
    )
    plan, _, _ = scene(shops, features=features)
    poles = [p for p in plan.placements if p.category == "pole"]
    assert [p.rule for p in poles] == ["mapped"]
    assert plan.rejected.get("poles:street kind (commercial frontage or land use)", 0) > 0


def test_no_fallback_poles_in_commercial_land_use() -> None:
    ring = np.array([(-200.0, -50.0), (200.0, -50.0), (200.0, 50.0), (-200.0, 50.0)])
    houses = row_of_houses()
    g = graph(edge("e", "a", "b", [(-180, 0), (180, 0)]))
    space = gspace.KitSpace.build(graph=g, buildings=houses, water=None, extent=EXTENT)
    plan = gkit.decide_kit(
        STYLE,
        MODELS,
        space,
        features=None,
        graph=g,
        buildings=houses,
        fronts=road_fronts(houses, g),
        pole_skip_rings=[ring],
    )
    assert not [p for p in plan.placements if p.category == "pole"]


LOTS = parse_kit_lines("kit lots share=1.0", base=STYLE)


def test_back_lot_fences_behind_the_front_wall() -> None:
    houses = [house(f"h{k:02d}", -150 + k * 16.0, 20.0) for k in range(10)]
    plan, space, _ = scene(houses, style=LOTS)
    lots = [r for r in plan.runs if r.id.startswith("kit/lots/")]
    assert lots
    for r in lots:
        assert float(np.asarray(r.points)[:, 1].min()) >= 15.0 - 1e-6  # never in the front yard
    objs = [(r.id, "lot", np.asarray(r.points), False) for r in lots]
    assert gspace.measure(objs, space, houses) == {}
    # Touching lots share a side fence: no two runs closer than 1.5 m side by side.
    side_x = sorted(
        float(np.asarray(r.points)[:, 0].mean())
        for r in lots
        if np.ptp(np.asarray(r.points)[:, 0]) < 0.1
    )
    assert all(b - a >= 1.5 for a, b in itertools.pairwise(side_x))


def test_back_lot_fence_gaps_at_a_door_walk_and_a_driveway() -> None:
    from saearth.generate.airfield import _keep_edge

    houses = [house("h00", 0.0, 20.0)]
    walk = _keep_edge("stair:0", "stairs", ((0.0, 25.0), (0.0, 40.0)), 1.2)
    drive = edge("d", "d1", "d2", [(-7.5, 0.0), (-7.5, 40.0)], "service", 3.0)
    plan, _space, _ = scene(houses, keep=[walk], extra_edges=[drive], style=LOTS)
    lots = [r for r in plan.runs if r.id.startswith("kit/lots/")]
    assert lots
    for r in lots:
        pts = np.asarray(r.points)
        assert not ((np.abs(pts[:, 0]) < 0.6 + 0.5) & (pts[:, 1] > 25)).any()
        assert not (np.abs(pts[:, 0] + 7.5) < 1.5 + 0.4).any()


def test_back_lots_off_by_default_share() -> None:
    houses = [house(f"h{k:02d}", -150 + k * 16.0, 20.0) for k in range(10)]
    plan, _, _ = scene(houses, style=parse_kit_lines("kit lots share=0", base=STYLE))
    assert not [r for r in plan.runs if r.id.startswith("kit/lots/")]


# --------------------------------------------------------------------------------------
# Points just past the core box edge (Bellefonte, 2026-11-27: tile_index raised there)
# --------------------------------------------------------------------------------------

EDGE_EXTENT = (2800.0, 3020.0)
"""A kit scene whose square reaches 20 m past the east and north box edges."""


def edge_scene(features: gkit.KitFeatures, buildings: Sequence[Building] = ()) -> gkit.KitPlan:
    g = graph(edge("e", "a", "b", [(2850.0, 2900.0), (3000.0, 2900.0)]))
    space = gspace.KitSpace.build(
        graph=g,
        buildings=list(buildings),
        water=None,
        extent=EDGE_EXTENT,
        keep_edges=(),
        walk_lines=(),
        sidewalk_lines=(),
    )
    return gkit.decide_kit(
        STYLE,
        MODELS,
        space,
        features=features,
        graph=g,
        buildings=list(buildings),
        fronts=road_fronts(list(buildings), g),
    )


def test_a_kit_point_1_m_past_the_box_edge_is_skipped_not_raised() -> None:
    features = gkit.KitFeatures(
        (
            gkit.KitPoint("osm:node/1", "pole", 3001.0, 2950.0, (("power", "pole"),)),
            gkit.KitPoint("osm:node/2", "pole", 2950.0, 2950.0, (("power", "pole"),)),
        ),
        (),
        {},
    )
    plan = edge_scene(features)
    assert all(abs(p.x) <= 3000.0 and abs(p.y) <= 3000.0 for p in plan.placements)
    assert any(p.source == "osm:node/2" for p in plan.placements)
    assert not any(p.source == "osm:node/1" for p in plan.placements)


def test_chain_link_pieces_past_the_box_edge_are_skipped_not_raised() -> None:
    line = fence_line("fence", [(2960.0, 2960.0), (3010.0, 2960.0)], fence_type="chain_link")
    plan = edge_scene(gkit.KitFeatures((), (line,), {}))
    pieces = [p for p in plan.placements if p.category == "chainlink"]
    assert pieces, "the pieces inside the box are still placed"
    assert all(p.x <= 3000.0 for p in pieces)


def test_built_tiles_skip_a_building_centred_past_the_box_edge() -> None:
    inside = house("h1", 2990.0, 2900.0)
    outside = house("h2", 3001.0, 2900.0)
    assert outside.centroid[0] > 3000.0
    assert gkit._built_tiles([inside, outside], 1) == {575}


def test_a_fence_segment_past_the_box_edge_is_not_built() -> None:
    run = gkit.FenceRun(
        "r1",
        "w",
        "panel",
        "wood",
        np.array([(2995.0, 0.0), (2999.0, 0.0), (3005.0, 0.0)]),
        1.2,
        0.0,
    )
    st = fence_structures([run], {"wood": "A"}, lambda x, y: np.zeros_like(x))
    assert st.triangles > 0
    for t in st.tiles.values():
        assert t.positions.reshape(-1, 3)[:, 0].max() <= 2999.0 + 1e-6
