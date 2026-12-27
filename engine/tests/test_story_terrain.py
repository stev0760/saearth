"""Story terrain features and the missions made on them (docs/research/terrain-missions.md):
the finder on a synthetic map (a wood with a clearing, a hill, a track, a lake, a
field), the terrain gate and the variety rule of the story generator, the two terrain
templates (manhunt, dirt race) and the mission primitives they use (get_vehicle,
course, hunt, props), their validation, compiled structure and settling. Invented data
only."""

from __future__ import annotations

import copy
import json
import math
from typing import Any

import numpy as np
import pytest

from saearth.api import REGISTRY, EngineContext
from saearth.build.glue import clearglue
from saearth.generate import clearance as cl
from saearth.generate import story as gs
from saearth.generate import story_terrain as st
from saearth.generate.water import Lattice, Patch, WaterBody, WaterBuild
from saearth.library import Library, Recipe
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from saearth.scm import storymissions as sm
from saearth.scm import walk
from test_story_generator import CONTACTS, PLACES, inputs

HALF = 1500.0
BASE: dict[str, Any] = dict(
    lanes_forward=1, lanes_backward=1, width_m=6.0, width_source="default", oneway=False,
    speed_kmh=50.0,
)  # fmt: skip


def _edge(eid: str, a: str, b: str, pts: list[tuple[float, float]], kind: str) -> RoadEdge:
    return RoadEdge(id=eid, start=a, end=b, points=tuple(pts), highway=kind, mode="both", **BASE)


def terrain_graph() -> RoadGraph:
    """A street along y = 0, one up x = 0, one by the lake, and a track from the first
    street south through the wood and east past it."""
    nodes = [
        RoadNode("w", -1450.0, 0.0), RoadNode("t0", -1000.0, 0.0), RoadNode("o", 0.0, 0.0),
        RoadNode("e", 1450.0, 0.0), RoadNode("n", 0.0, 1450.0),
        RoadNode("t1", -1000.0, -1300.0), RoadNode("t2", 600.0, -1300.0),
        RoadNode("l0", 100.0, -540.0), RoadNode("l1", 1300.0, -540.0),
    ]  # fmt: skip
    edges = [
        _edge("s1", "w", "t0", [(-1450, 0), (-1000, 0)], "residential"),
        _edge("s2", "t0", "o", [(-1000, 0), (0, 0)], "residential"),
        _edge("s3", "o", "e", [(0, 0), (1450, 0)], "residential"),
        _edge("s4", "o", "n", [(0, 0), (0, 1450)], "residential"),
        _edge("s5", "l0", "l1", [(100, -540), (1300, -540)], "residential"),
        _edge("k1", "t0", "t1", [(-1000, 0), (-1000, -650), (-1000, -1300)], "track"),
        _edge("k2", "t1", "t2", [(-1000, -1300), (-200, -1300), (600, -1300)], "track"),
    ]
    return RoadGraph(tuple(nodes), tuple(edges))


def heights(spacing: float = 12.5) -> np.ndarray:
    axis = -HALF + np.arange(int(2 * HALF / spacing) + 1) * spacing
    gx, gy = np.meshgrid(axis, axis)
    hill = 160.0 * np.exp(-((gx - 800.0) ** 2 + (gy - 800.0) ** 2) / (2 * 220.0**2))
    return np.asarray(100.0 + hill, dtype=np.float64)


def square(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    return np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=np.float64)


def lake() -> WaterBuild:
    lat = Lattice(-HALF, HALF)
    c0, c1 = int((200 + HALF) / 2), int((1200 + HALF) / 2)
    r0, r1 = int((-900 + HALF) / 2), int((-600 + HALF) / 2)
    mask = np.ones((r1 - r0, c1 - c0), dtype=bool)
    body = WaterBody("water:lake", "lake", None, ("way/1",), Patch(r0, c0, mask), ())
    return WaterBuild(lat, (body,), (), ())


def terrain_inputs(**over: Any) -> st.TerrainInputs:
    base: dict[str, Any] = dict(
        half=HALF,
        heights=heights(),
        woods=((square(-1400, -1400, -200, -25), square(-900, -900, -830, -830)),),
        fields=((square(200, -480, 900, -100),),),
        graph=terrain_graph(),
        buildings=(square(500, 60, 520, 80), square(560, 60, 580, 80)),
        water=lake(),
    )
    base.update(over)
    return st.TerrainInputs(**base)


@pytest.fixture(scope="module")
def found() -> dict[str, Any]:
    return st.find_features(terrain_inputs())


# ---- the finder ----------------------------------------------------------------------


def test_finder_lists_every_kind(found: dict[str, Any]) -> None:
    c = found["counts"]
    assert c["woods"] == 1 and c["clearing"] >= 1 and c["high_ground"] >= 1
    assert c["offroad"] >= 1 and c["water"] == 1 and c["fields"] == 1
    assert found["finder"] == st.FINDER_VERSION
    json.dumps(found)  # plain data


def test_woods_interior_is_deep_and_away_from_streets(found: dict[str, Any]) -> None:
    cfg = st.rules()["kinds"]["woods"]
    wood = found["features"]["woods"][0]
    assert len(wood["interior"]) >= cfg["min_interior_points"]
    for x, y, _ in wood["interior"]:
        assert (
            -1400 + cfg["interior_from_edge_m"] - 13 <= x <= -200 - cfg["interior_from_edge_m"] + 13
        )
        assert abs(y) >= cfg["street_clear_m"] - 13  # the street on y = 0
    assert any(e["road"] == "street" for e in wood["edges"])
    camp = wood["camps"][0]
    assert len(camp["hide"]) >= cfg["camp_min_points"] and camp["walk_m"] > 0
    for x, y in camp["hide"]:
        assert math.hypot(x - camp["at"][0], y - camp["at"][1]) <= cfg["camp_radius_m"] + 1


def test_clearing_high_ground_course_water_and_field(found: dict[str, Any]) -> None:
    f = found["features"]
    assert any(abs(c["at"][0] + 865) < 40 and abs(c["at"][1] + 865) < 40 for c in f["clearing"])
    top = max(f["high_ground"], key=lambda h: h["z"])
    assert math.hypot(top["at"][0] - 800, top["at"][1] - 800) < 30
    assert top["street"]["drop_m"] > 100
    course = f["offroad"][0]
    assert course["length_m"] >= st.rules()["kinds"]["offroad"]["min_length_m"]
    assert course["start_street"] == [-1000.0, 0.0]
    water = f["water"][0]
    assert water["length_m"] >= 800 and water["shore"]
    for s in water["shore"]:
        lx, ly = s["launch"]
        assert 200 <= lx <= 1200 and -900 <= ly <= -600
    assert f["fields"][0]["access"]["road"] == "street"


def test_a_clearing_has_trees_right_round_it() -> None:
    """The corners of a large open gap in the woods pass a wooded share measured over a
    wide box, but trees do not ring them: only the real hole is a clearing (finder 2)."""
    wood = square(-1400, -1400, -200, -25)
    hole = square(-640, -900, -560, -820)
    gap = square(-700, -700, -300, -500)  # 8 ha of open ground: no clearing, nor its corners
    got = st.find_features(terrain_inputs(woods=((wood, hole, gap),)))["features"]["clearing"]
    assert [c["id"] for c in got] == ["clearing:-600_-862"]
    cfg = st.rules()["kinds"]["clearing"]
    c = got[0]
    assert c["ring_wooded_share"] >= cfg["ring_wooded_share"]
    assert c["flat_radius_m"] >= cfg["min_flat_radius_m"] and c["woods"]
    assert c["access"]["road"] in cfg["access_roads"]
    # The same patch with the old loose numbers listed four corners of the gap too.
    loose = copy.deepcopy(st.rules())
    loose["kinds"]["clearing"].update(min_area_m2=600, min_flat_radius_m=10, ring_wooded_share=0)
    found = st.find_features(terrain_inputs(woods=((wood, hole, gap),)), loose)
    assert len(found["features"]["clearing"]) == 5
    # A clearing outside every listed wood is not one: a hole in a wood too small to list.
    small = terrain_inputs(
        woods=((square(-700, -700, -450, -450), square(-600, -600, -540, -540)),)
    )
    assert st.find_features(small)["features"]["clearing"] == []


def test_finder_is_deterministic_and_thresholds_are_data() -> None:
    a = st.find_features(terrain_inputs())
    assert a == st.find_features(terrain_inputs())
    small = terrain_inputs(woods=((square(-700, -700, -400, -400),),))
    assert st.find_features(small)["counts"]["woods"] == 0
    flat = terrain_inputs(heights=None)
    got = st.find_features(flat)
    assert got["counts"]["high_ground"] == 0 and got["notes"]


# ---- the generator ------------------------------------------------------------------


def terrain_doc() -> dict[str, Any]:
    """A terrain layer for the synthetic map of test_story_generator: a wood with two
    camps south-west of the centre and a track course in the south."""
    hide = [[-1800.0 + 30 * i, -1500.0 + 25 * (i % 3)] for i in range(8)]
    camps = [
        {"at": [-1700.0, -1450.0], "hide": hide, "street": [-1400.0, -1200.0], "walk_m": 390},
        {"at": [-2100.0, -1900.0], "hide": [[x - 400, y - 450] for x, y in hide],
         "street": [-1400.0, -1200.0], "walk_m": 980},
    ]  # fmt: skip
    pts = [[-500.0 + 25 * k, -2300.0 + 8 * math.sin(k / 5), 120.0 + k * 0.4] for k in range(80)]
    return {
        "format": 1,
        "kind": "story_terrain",
        "finder": st.FINDER_VERSION,
        "features": {
            "woods": [
                {"id": "woods:-1700_-1450", "kind": "woods", "at": [-1700.0, -1450.0],
                 "interior": [[*p, 100.0] for p in hide],
                 "edges": [{"at": [-1400.0, -1200.0], "road": "street"}], "camps": camps}
            ],
            "offroad": [
                {"id": "offroad:-500_-2300", "kind": "offroad", "at": pts[0][:2],
                 "length_m": 1975, "climb_m": 31.6, "max_grade": 0.05, "wooded_share": 0.8,
                 "ends_at_street": True, "points": pts}
            ],
        },
    }  # fmt: skip


@pytest.fixture(scope="module")
def terrain_story() -> gs.StoryResult:
    return gs.generate_story(inputs(terrain=terrain_doc()), "long")


def test_terrain_templates_need_their_terrain() -> None:
    plain = gs.generate_story(inputs(), "long")
    assert not {"manhunt", "dirt_race"} & {c["template"] for c in plain.chain}
    assert any("manhunt: not offered" in n for n in plain.notes)
    t = {t["id"]: t for t in gs.templates()["templates"]}
    assert gs.offered(inputs(terrain=terrain_doc()), t["manhunt"])
    only_woods = terrain_doc()
    del only_woods["features"]["offroad"]
    assert not gs.offered(inputs(terrain=only_woods), t["dirt_race"])


WOODS_FAMILY = ("manhunt", "hunted", "camp_raid", "dead_drops")
"""The woods family of ``variety.families``; the synthetic map's wood offers them all."""


def test_every_terrain_template_is_in_one_family() -> None:
    families = st.rules()["variety"]["families"]
    named = [t for ts in families.values() for t in ts]
    terrain = sorted(str(t["id"]) for t in gs.templates()["templates"] if gs.is_terrain(t))
    assert sorted(named) == terrain  # each once, none missing, none unknown
    assert tuple(families["woods"]) == WOODS_FAMILY


FOUR = {
    "woods": ["manhunt", "hunted", "camp_raid", "dead_drops"],
    "high_ground": ["dirt_race", "downhill"],
    "water": ["boat_race", "boat_run"],
    "farmland": ["field_burn", "field_rally"],
}


@pytest.mark.parametrize("number", range(6))
def test_variety_plan_gives_every_family_a_turn_first(number: int) -> None:
    rule = st.rules()["variety"]
    fam_of = {t: f for f, ts in FOUR.items() for t in ts}
    plan = gs.terrain_plan(FOUR, 5, "some-map", number)
    firsts = [tried[0] for tried in plan]
    assert len(plan) == 5
    # Each of the four families once before any family gets a second.
    assert {fam_of[t] for t in firsts[:4]} == set(FOUR)
    per_family: dict[str, int] = {}
    for t in firsts:
        per_family[fam_of[t]] = per_family.get(fam_of[t], 0) + 1
    assert max(per_family.values()) <= int(rule["per_family"])
    assert all(firsts.count(t) <= int(rule["per_template"]) for t in firsts)
    assert len(set(firsts)) == len(firsts)  # no repeat while a family has a template left
    # A slot falls back on its own family's other templates first.
    for tried in plan:
        own = [t for t in tried if fam_of[t] == fam_of[tried[0]]]
        assert tried[: len(own)] == tuple(own) and set(own) == set(FOUR[fam_of[tried[0]]])
    # A medium story: two families, the others' templates as fall-backs.
    two = gs.terrain_plan(FOUR, 2, "some-map", number)
    chosen = {fam_of[t[0]] for t in two}
    assert len(chosen) == 2
    assert all(set(t) >= set(FOUR[f]) for t in two for f in FOUR if f not in chosen)


def test_variety_plan_turns_with_the_story_number() -> None:
    plans = [tuple(t[0] for t in gs.terrain_plan(FOUR, 5, "some-map", n)) for n in range(6)]
    assert len(set(plans)) == 6
    # The woods template a story asks for first goes round all four in four numbers.
    woods_first = [next(t for t in p if t in FOUR["woods"]) for p in plans[:4]]
    assert sorted(woods_first) == sorted(FOUR["woods"])
    # A family alone repeats only to fill the share, at most per_template times.
    alone = gs.terrain_plan({"high_ground": ["dirt_race"]}, 5, "some-map", 0)
    assert [t[0] for t in alone] == ["dirt_race", "dirt_race"]


def test_variety_rule_counts_by_story_size() -> None:
    rule = st.rules()["variety"]
    got = {}
    for size in gs.SIZES:
        shape = gs.templates()["sizes"][size]
        planned = int(shape["contacts"]) * int(shape["per_contact"])
        share = round(float(rule["share"]) * planned)
        got[size] = max(int(rule["min"]), min(int(rule["max"]), share))
    # A long story can show four families; four in five missions stay in town.
    assert got == {"short": 1, "medium": 2, "long": 5}


@pytest.mark.parametrize("number", range(4))
def test_variety_rule_keeps_the_gang_missions_and_recruiting(number: int) -> None:
    """On the synthetic map (a wood and a track), every story number: the two families
    both come, the woods template turns with the number, nothing terrain in the opening
    share, the gang missions, the finale and recruiting on the required route stay."""
    story = gs.generate_story(inputs(terrain=terrain_doc(), number=number), "long")
    chain = story.chain
    used = [c["template"] for c in chain]
    rule = st.rules()["variety"]
    terrain = [u for u in used if u in (*WOODS_FAMILY, "dirt_race")]
    assert int(rule["min"]) <= len(terrain) <= int(rule["max"])
    assert "dirt_race" in terrain and set(terrain) & set(WOODS_FAMILY)
    regular = [c for c in chain if c["template"] != "errand"]
    first_terrain = min(k for k, c in enumerate(regular) if c["template"] in terrain)
    assert first_terrain >= math.ceil(float(rule["from_share"]) * len(regular))
    plain = gs.generate_story(inputs(number=number), "long")
    gang = set(gs.templates()["rules"]["respect"]["gang_templates"])
    assert gang & {c["template"] for c in plain.chain} <= set(used)
    assert used[-1] == "finale"
    order = [c["id"] for c in chain]
    gives = [m for m in order if story.missions[m]["reward"].get("respect")]
    assert len(gives) == 1 and story.missions[gives[0]]["template"] in gang
    _, required = gs.required_route(story.missions, order)
    assert gives[0] in required


def test_variety_rule_gives_another_woods_mission_for_another_number() -> None:
    woods = set()
    for number in range(4):
        story = gs.generate_story(inputs(terrain=terrain_doc(), number=number), "long")
        woods |= {c["template"] for c in story.chain} & set(WOODS_FAMILY)
    assert len(woods) >= 2


def test_terrain_missions_compile_and_read_right(terrain_story: gs.StoryResult) -> None:
    numbers = {k: int(d["number"]) for k, d in terrain_story.missions.items()}
    seen = set()
    for doc in terrain_story.missions.values():
        assert sm.validate_mission(doc, check_refs=False) == [], doc["id"]
        compiled = sm.compile_mission(
            doc, ground=lambda x, y: 0.0, numbers=numbers, zone_at=lambda x, y: "SZ00001"
        )
        assert compiled.entry is not None, compiled.problems
        assert walk.check_targets(walk.walk(compiled.entry.block), 0) == []
        for line in [*compiled.text.values()]:
            assert len(line) <= 100 and "{" not in line and "#" not in line
        if doc["template"] in (*WOODS_FAMILY, "dirt_race"):
            seen.add("woods" if doc["template"] in WOODS_FAMILY else doc["template"])
            assert doc.get("briefing"), doc["id"]
    assert seen == {"woods", "dirt_race"}


def _one(what: str, row: int = 2) -> tuple[dict[str, Any], dict[str, int]]:
    """One mission of a template for the synthetic map's first contact, made as the
    generator makes it, with the numbers to compile it."""
    ctx, _, with_spot = gs._setup(inputs(terrain=terrain_doc()))
    contact, home = with_spot[0]
    ctx.row_idx, ctx.row = row, gs._rows()[row]
    got = gs._build(ctx, what, home, gs._blanks(ctx, contact, home, None), f"t|{what}", 3)
    assert not isinstance(got, str), got
    built, template, title, _ = got
    doc = {
        "id": f"mission:{what}", "number": 70, "title": title, "template": template,
        "contact": None, "start": {"at": [home.x, home.y]}, "time_limit_s": 0,
        "reward": {"money": 0}, "fail": [], **built,
    }  # fmt: skip
    return doc, {doc["id"]: 70}


def _ops(block: bytes) -> list[int]:
    return [i.opcode for i in walk.walk(block)]


def test_manhunt_document_and_script() -> None:
    doc, numbers = _one("manhunt")
    kinds = [ob["type"] for ob in doc["objectives"]]
    assert kinds == ["go_to", "hunt", "deliver"]
    hunt = doc["objectives"][1]
    assert 3 <= len(hunt["targets_at"]) <= 6
    assert hunt["enemies"]["weapon"] in sm.WEAPONS
    cx, cy = hunt["area"]["at"]
    for x, y in hunt["targets_at"]:
        assert math.hypot(x - cx, y - cy) <= hunt["area"]["radius"]
    assert doc["objectives"][0]["at"] == doc["objectives"][2]["at"]  # in and out by the road
    assert {p["prop"] for p in doc["props"]} >= {"fire", "crate"}
    compiled = sm.compile_mission(doc, ground=lambda x, y: 5.0, numbers=numbers)
    assert compiled.entry is not None
    ops = _ops(compiled.entry.block)
    assert ops.count(sm.OP_CREATE_CHAR) == len(hunt["targets_at"])
    assert sm.OP_HAS_CHAR_BEEN_DAMAGED_BY_CHAR in ops and sm.OP_CHANGE_BLIP_SCALE in ops
    assert ops.count(sm.OP_CREATE_OBJECT) == len(doc["props"]) - 1
    # The camp fire: lit once near, and lit again while the hunt runs.
    assert ops.count(sm.OP_START_SCRIPT_FIRE) == 2 and sm.OP_REMOVE_SCRIPT_FIRE in ops
    assert sm.OP_IS_SCRIPT_FIRE_EXTINGUISHED in ops
    assert ops.count(sm.OP_DELETE_OBJECT) == len(doc["props"]) - 1


def test_dirt_race_document_and_script() -> None:
    doc, numbers = _one("dirt_race")
    get, course = doc["objectives"]
    assert get["type"] == "get_vehicle" and get["vehicle"]["model"] in (468, 471)
    assert get["leave_s"] >= 10 and get["warn_text"] and get["left_text"] and get["wrecked_text"]
    assert course["type"] == "course" and course["in_vehicle"] and course["seconds"] >= 60
    assert 4 <= len(course["points"]) <= 16 and doc.get("time_out_text")
    assert not doc["time_limit_s"]
    compiled = sm.compile_mission(doc, ground=lambda x, y: 5.0, numbers=numbers)
    assert compiled.entry is not None
    ops = _ops(compiled.entry.block)
    # One checkpoint a point, each deleted when reached, and once more in the cleanup.
    assert ops.count(sm.OP_CREATE_CHECKPOINT) == len(course["points"])
    assert ops.count(sm.OP_DELETE_CHECKPOINT) == len(course["points"]) + 1
    assert sm.OP_IS_CHAR_IN_CAR in ops and sm.OP_CREATE_CAR in ops
    # Its own lines: the warning, the left and wrecked fails and the time out.
    assert {get["warn_text"], get["left_text"], get["wrecked_text"], doc["time_out_text"]} <= set(
        compiled.text.values()
    )


# ---- the primitives -------------------------------------------------------------------


def _doc(**over: Any) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "id": "mission:prim",
        "number": 70,
        "title": "Primitives",
        "start": {"at": [0.0, 0.0]},
        "objectives": [
            {"type": "get_vehicle", "vehicle": {"model": 468, "at": [10.0, 0.0]},
             "leave_s": 15, "text": "Get on the bike."},
            {"type": "course", "points": [[50.0, 0.0], [100.0, 20.0]], "radius": 8,
             "in_vehicle": True, "seconds": 90, "text": "Ride."},
            {"type": "hunt", "area": {"at": [300.0, 300.0], "radius": 80},
             "targets_at": [[300.0, 320.0], [320.0, 300.0]],
             "enemies": {"model": 117, "weapon": "rifle"}, "text": "Find them."},
        ],
        "props": [{"prop": "crate", "at": [305.0, 305.0], "objective": 3}],
    }  # fmt: skip
    doc.update(over)
    return doc


def test_primitive_validation_in_plain_words() -> None:
    assert sm.validate_mission(_doc(), check_refs=False) == []
    bad = _doc()
    bad["objectives"][1]["points"] = [[1.0, 1.0]]
    bad["objectives"][2]["targets_at"] = []
    bad["props"] = [{"prop": "tent", "at": [0, 0]}]
    problems = " ".join(sm.validate_mission(bad, check_refs=False))
    assert "2 to 40 checkpoints" in problems and "1 to 8 points" in problems
    assert "prop 1" in problems
    timed = _doc(time_limit_s=300)
    assert any("cannot both run" in p for p in sm.validate_mission(timed, check_refs=False))
    assert sm.compile_mission(_doc(), ground=lambda x, y: 0.0).entry is not None


def test_new_points_are_placed_and_reached() -> None:
    where = [p.where for p in sm.placed_points(_doc())]
    assert "objective 1 vehicle at" in where and "objective 2 point 2" in where
    assert "objective 3 targets_at 2" in where and "prop 1 at" in where
    reach = [w for w, _ in sm.reach_points(_doc())]
    assert "objective 3 targets_at 1" in reach and "prop 1 at" in reach


def test_settling_keeps_points_out_of_tree_trunks() -> None:
    doc = _doc()
    # A trunk right under a man in hiding and under the bike.
    trunks = clearglue.Trunks([300.0, 10.0], [320.0, 0.0])
    points = clearglue.MissionPoints(cl.SolidIndex([]), None, trunks)
    moved, notes = points.settle(copy.deepcopy(doc))
    hx, hy = moved["objectives"][2]["targets_at"][0]
    assert math.hypot(hx - 300.0, hy - 320.0) >= clearglue.TRUNK_CLEAR_M
    vx, vy = moved["objectives"][0]["vehicle"]["at"]
    assert (vx, vy) != (10.0, 0.0)
    assert len(notes) == 2 and all("tree trunk" in n for n in notes)
    # Without trunks nothing moves.
    same, none = clearglue.MissionPoints(cl.SolidIndex([])).settle(copy.deepcopy(doc))
    assert same == doc and not none


def test_trunks_come_from_the_stands_that_collide() -> None:
    from types import SimpleNamespace

    stands = SimpleNamespace(
        x=np.array([0.0, 5.0, 10.0]), y=np.array([0.0, 0.0, 0.0]),
        collide=np.array([True, False, True]),
    )  # fmt: skip

    class Plan(SimpleNamespace):
        def __len__(self) -> int:
            return 3

    trunks = clearglue.Trunks.of_stands(Plan(**vars(stands)))
    assert trunks is not None and trunks.count == 2
    assert not trunks.clear(0.5, 0.0, 1.2) and trunks.clear(5.0, 0.0, 1.2)
    assert clearglue.Trunks.of_stands(None) is None


def test_every_template_has_a_builder() -> None:
    have = gs.builders()
    assert {t["id"] for t in gs.templates()["templates"]} <= set(have)
    # The family modules are named, not listed by pkgutil (the frozen release): the
    # list must hold every builder module of the package's source.
    import pkgutil

    from saearth.generate import story_templates

    found = sorted(
        m.name
        for m in pkgutil.iter_modules(story_templates.__path__)
        if m.name != "kit" and not m.name.startswith("_")
    )
    assert story_templates.families() == found
    ghost = {"id": "no_such_builder", "terrain": {"woods": 1}}
    assert not gs.offered(inputs(terrain=terrain_doc()), ghost)


def test_remake_keeps_a_terrain_mission_whole(terrain_story: gs.StoryResult) -> None:
    order = [c["id"] for c in terrain_story.chain]
    mid, doc = next(
        (k, d) for k, d in terrain_story.missions.items() if d["template"] in WOODS_FAMILY
    )
    got = gs.remake_mission(
        inputs(terrain=terrain_doc()), terrain_story.missions, order, mid, "place", 1, "long"
    )
    assert isinstance(got, dict) and got["template"] == doc["template"] and got["props"]


def test_list_story_terrain(ctx: EngineContext, library: Library) -> None:
    entry = library.create_map(Recipe.from_dict({"name": "Terrain town", "center": [41.0, -77.0]}))
    entry.model_dir.mkdir(parents=True, exist_ok=True)
    (entry.model_dir / "story_terrain.json").write_text(
        json.dumps(st.find_features(terrain_inputs())), encoding="utf-8"
    )
    got = REGISTRY.call(ctx, "list_story_terrain", {"map_id": entry.map_id})
    assert got["counts"]["woods"] == 1
    assert isinstance(got["features"]["woods"][0]["interior"], int)
    full = REGISTRY.call(
        ctx, "list_story_terrain", {"map_id": entry.map_id, "kind": "offroad", "points": True}
    )
    assert set(full["features"]) == {"offroad"}
    assert isinstance(full["features"]["offroad"][0]["points"], list)
    _ = PLACES, CONTACTS
