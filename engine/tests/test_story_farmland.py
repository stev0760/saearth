"""Farmland story terrain and the missions made on it (docs/research/terrain-missions.md):
the finder's ``crop`` and ``field_course`` kinds on a synthetic map with the build's
farm ground (fields, a hedge, a mapped fence, a building), the two templates (field burn,
field rally), the ``burn`` objective and the course's laps: validation, compiled
structure, settling and the clean-up on every way out. Invented data only."""

from __future__ import annotations

import copy
import math
from typing import Any

import numpy as np
import pytest

from saearth.build.glue import clearglue
from saearth.generate import clearance as cl
from saearth.generate import story as gs
from saearth.generate import story_fields as sf
from saearth.generate import story_terrain as st
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from saearth.scm import storymissions as sm
from saearth.scm import walk
from test_story_generator import inputs
from test_story_terrain import BASE, square, terrain_graph, terrain_inputs

CROP = square(-1300, 200, -700, 700)
"""A 30 ha crop field north of the first street, a street along its south side."""
CLOSED = square(200, 600, 600, 1000)
"""A field with a hedge on every side and no street beside it: no way in."""
SPLIT = square(-600, 750, 0, 1250)
"""A field a mapped fence cuts in two along x = -300."""


def _edge(eid: str, a: str, b: str, pts: list[tuple[float, float]], kind: str) -> RoadEdge:
    return RoadEdge(id=eid, start=a, end=b, points=tuple(pts), highway=kind, mode="both", **BASE)


def farm_graph() -> RoadGraph:
    g = terrain_graph()
    nodes = (*g.nodes, RoadNode("f0", -1400.0, 150.0), RoadNode("f1", -100.0, 150.0),
             RoadNode("f2", -650.0, 150.0), RoadNode("f3", -650.0, 1320.0),
             RoadNode("f4", -100.0, 1320.0))  # fmt: skip
    edges = (
        *g.edges,
        _edge("fs1", "f0", "f2", [(-1400, 150), (-650, 150)], "residential"),
        _edge("fs2", "f2", "f1", [(-650, 150), (-100, 150)], "residential"),
        _edge("fk1", "f2", "f3", [(-650, 150), (-650, 1320)], "track"),
        _edge("fs3", "f3", "f4", [(-650, 1320), (-100, 1320)], "residential"),
    )
    return RoadGraph(tuple(nodes), tuple(edges))


def farm(**over: Any) -> sf.FarmGround:
    closed = np.vstack([CLOSED, CLOSED[:1]])
    base: dict[str, Any] = dict(
        biome="temperate",
        fields=(
            ("field:crop", "crop", (CROP,)),
            ("field:closed", "pasture", (CLOSED,)),
            ("field:split", "meadow", (SPLIT,)),
        ),
        hedges=tuple(closed[i : i + 2] for i in range(4)),
        barriers=(("fence", np.array([[-300.0, 700.0], [-300.0, 1300.0]])),),
        posts=np.array([[-1000.0, 450.0]]),
    )
    base.update(over)
    return sf.FarmGround(**base)


def farm_inputs(**over: Any) -> st.TerrainInputs:
    base: dict[str, Any] = dict(
        graph=farm_graph(),
        buildings=(square(500, 60, 520, 80), square(-690, 300, -670, 320)),
        farm=farm(),
    )
    base.update(over)
    return terrain_inputs(**base)


@pytest.fixture(scope="module")
def found() -> dict[str, Any]:
    return st.find_features(farm_inputs())


def _inside(p: Any, box: np.ndarray, margin: float) -> bool:
    x0, y0 = box.min(axis=0)
    x1, y1 = box.max(axis=0)
    return bool(x0 + margin <= p[0] <= x1 - margin and y0 + margin <= p[1] <= y1 - margin)


# ---- the finder ----------------------------------------------------------------------


def test_crop_stacks_are_well_inside_the_field(found: dict[str, Any]) -> None:
    cfg = st.rules()["kinds"]["crop"]
    crops = found["features"]["crop"]
    assert [c["field"] for c in crops] == ["field:crop"]
    crop = crops[0]
    assert cfg["min_stacks"] <= len(crop["stacks"]) <= cfg["max_stacks"]
    # The raster is 5 m: a spot may sit up to a cell diagonal nearer than the rule.
    slack = cfg["cell_m"] * math.sqrt(2)
    for p in crop["stacks"]:
        assert _inside(p, CROP, cfg["edge_clear_m"] - slack)
        assert math.hypot(p[0] + 680, p[1] - 310) >= cfg["building_clear_m"] - slack
        assert math.hypot(p[0] + 1000, p[1] - 450) >= cfg["clear_m"] - slack  # the post
    for a, b in zip(crop["stacks"], crop["stacks"][1:], strict=False):
        assert math.hypot(b[0] - a[0], b[1] - a[1]) >= cfg["stack_spacing_m"] - slack
    sx, sy = crop["access"]["at"]
    assert abs(sy - 150.0) < 1.0 and crop["access"]["walk_m"] <= cfg["access_reach_m"]
    lo, hi = cfg["men_from_m"]
    assert len(crop["men"]) >= cfg["min_men_points"]
    for mx, my in crop["men"]:
        d = math.hypot(mx - crop["at"][0], my - crop["at"][1])
        assert lo - 1 <= d <= hi + 1
        assert math.hypot(mx - sx, my - sy) >= cfg["men_from_access_m"] - 1


def test_course_loops_inside_one_field(found: dict[str, Any]) -> None:
    cfg = st.rules()["kinds"]["field_course"]
    courses = {c["field"]: c for c in found["features"]["field_course"]}
    assert "field:closed" not in courses  # hedged all round: no way in
    crop = courses["field:crop"]
    assert crop["loop_m"] >= cfg["min_loop_m"] and len(crop["loop"]) >= cfg["min_points"]
    slack = cfg["cell_m"] * math.sqrt(2)
    loop = [p[:2] for p in crop["loop"]]
    for a, b in zip(loop, loop[1:] + loop[:1], strict=True):
        assert math.hypot(b[0] - a[0], b[1] - a[1]) >= cfg["min_leg_m"] - 1
        for t in np.linspace(0.0, 1.0, 20):
            p = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            assert _inside(p, CROP, cfg["lane_edge_m"] - slack)
    assert abs(crop["heading"] - sf._heading(loop[0], loop[1])) < 0.5
    # The split meadow: a course stays on one side of the fence through it.
    if "field:split" in courses:
        xs = [p[0] for p in courses["field:split"]["loop"]]
        assert max(xs) < -300 or min(xs) > -300


def test_no_farm_ground_no_farmland_kinds_and_others_unchanged() -> None:
    with_farm = st.find_features(farm_inputs())
    without = st.find_features(farm_inputs(farm=None))
    assert without["counts"]["crop"] == 0 and without["counts"]["field_course"] == 0
    for kind in ("woods", "clearing", "high_ground", "steep", "offroad", "water", "fields"):
        assert with_farm["features"][kind] == without["features"][kind]
    assert with_farm == st.find_features(farm_inputs())  # deterministic


def test_a_hedge_or_barrier_blocks_the_walk_in() -> None:
    walls = sf._Walls.of(farm())
    assert walls.crossed((100.0, 800.0), (400.0, 800.0))  # through the closed field's hedge
    assert walls.crossed((-400.0, 1000.0), (-200.0, 1000.0))  # through the mapped fence
    assert not walls.crossed((-1000.0, 150.0), (-1000.0, 400.0))


def test_a_field_without_room_is_left_out() -> None:
    small = farm(fields=(("field:small", "crop", (square(-1300, 200, -1180, 320),)),))
    got = st.find_features(farm_inputs(farm=small))
    assert got["counts"]["crop"] == 0 and got["counts"]["field_course"] == 0


# ---- the generator ------------------------------------------------------------------


def farm_doc() -> dict[str, Any]:
    """A terrain layer for the synthetic map of test_story_generator: a crop field with
    eight stack spots and a course round a field, north-east of the centre."""
    stacks = [[1500.0 + 40 * (i % 4), 1500.0 + 45 * (i // 4)] for i in range(8)]
    loop = [[1400.0 + 260 * math.cos(a), 1300.0 + 180 * math.sin(a), 110.0]
            for a in np.linspace(0, 2 * math.pi, 9)[:-1]]  # fmt: skip
    return {
        "format": 1,
        "kind": "story_terrain",
        "finder": st.FINDER_VERSION,
        "features": {
            "crop": [
                {"id": "crop:1560_1520", "kind": "crop", "field": "f1", "at": [1560.0, 1520.0],
                 "z": 100.0, "area_m2": 200000, "heading": 30.0, "stacks": stacks,
                 "reach_m": 90, "access": {"at": [1450.0, 1400.0], "walk_m": 60},
                 "men": [[1800.0, 1450.0], [1650.0, 1750.0], [1300.0, 1700.0]]}
            ],
            "field_course": [
                {"id": "field_course:1400_1300", "kind": "field_course", "field": "f2",
                 "use": "pasture", "biome": "temperate", "at": [1400.0, 1300.0],
                 "area_m2": 300000, "loop": loop, "loop_m": 1400, "max_grade": 0.02,
                 "heading": sf._heading(loop[0], loop[1]),
                 "access": {"at": [1700.0, 1300.0], "walk_m": 40}}
            ],
        },
    }  # fmt: skip


@pytest.fixture(scope="module")
def farm_story() -> gs.StoryResult:
    return gs.generate_story(inputs(terrain=farm_doc()), "long")


def _one(story: gs.StoryResult, template: str) -> dict[str, Any]:
    return next(d for d in story.missions.values() if d["template"] == template)


def test_farmland_templates_need_their_terrain(farm_story: gs.StoryResult) -> None:
    plain = gs.generate_story(inputs(), "long")
    assert not {"field_burn", "field_rally"} & {c["template"] for c in plain.chain}
    assert any("field_burn: not offered" in n for n in plain.notes)
    used = [c["template"] for c in farm_story.chain]
    assert "field_burn" in used and "field_rally" in used
    assert used[-1] == "finale"


def test_every_row_has_the_farmland_numbers() -> None:
    for row in gs.templates()["difficulty"]["rows"]:
        for key in ("burn_stacks", "burn_spare", "burn_guards", "burn_waves", "burn_weapon",
                    "burn_accuracy", "burn_wanted", "rally_min_m"):  # fmt: skip
            assert key in row
        assert row["burn_weapon"] in sm.WEAPONS
        assert row["burn_stacks"] <= st.rules()["kinds"]["crop"]["min_stacks"]


def test_field_burn_document(farm_story: gs.StoryResult) -> None:
    doc = _one(farm_story, "field_burn")
    kinds = [ob["type"] for ob in doc["objectives"]]
    assert kinds == ["go_to", "burn", "lose_wanted"]
    burn = doc["objectives"][1]
    n = len(burn["targets_at"])
    assert 3 <= n <= 6 and burn["weapon"] == "molotov" and burn["ammo"] > n
    assert burn["guards"]["model"] in (161, 162, 200) and burn["guards"]["weapon"] in sm.WEAPONS
    assert 2 <= len(burn["guards_at"]) + len(burn["reinforce_at"]) <= 7
    assert burn["wanted"] >= 1 and burn["arrive_text"] and burn["out_text"]
    assert doc.get("briefing") and doc["objectives"][0]["at"] == [1450.0, 1400.0]
    assert sm.validate_mission(doc, check_refs=False) == []


def _ops(block: bytes) -> list[int]:
    return [i.opcode for i in walk.walk(block)]


def test_burn_script_and_every_way_out_cleans_up(farm_story: gs.StoryResult) -> None:
    doc = _one(farm_story, "field_burn")
    burn = doc["objectives"][1]
    n = len(burn["targets_at"])
    men = len(burn["guards_at"]) + len(burn["reinforce_at"])
    numbers = {k: int(d["number"]) for k, d in farm_story.missions.items()}
    compiled = sm.compile_mission(doc, ground=lambda x, y: 5.0, numbers=numbers)
    assert compiled.entry is not None, compiled.problems
    code = walk.walk(compiled.entry.block)
    assert walk.check_targets(code, 0) == []
    ops = [i.opcode for i in code]
    bales = len(sm.BALE_STACK)
    assert ops.count(sm.OP_CREATE_OBJECT) == n * bales
    assert ops.count(sm.OP_GET_NUMBER_OF_FIRES_IN_RANGE) == n
    # Each stack fire is lit when its stack catches and lit again in the props tick
    # when it goes out (as the camp fires are).
    assert ops.count(sm.OP_START_SCRIPT_FIRE) == 2 * n * len(sm.STACK_FIRES)
    assert ops.count(sm.OP_CREATE_CHAR) == men
    assert sm.OP_SET_MAX_FIRE_GENERATIONS in ops and sm.OP_GET_AMMO_IN_CHAR_WEAPON in ops
    give = [i for i in code if i.opcode == sm.OP_GIVE_WEAPON_TO_CHAR]
    assert any(i.operands[1].value == sm.FIRE_WEAPONS["molotov"][0] for i in give)
    # The clean-up (run after a pass, a fail and a death alike, mission_shell): every
    # bale taken away, every script fire removed, every fire round the field put out,
    # the stack and guard markers taken off and the guards released.
    assert ops.count(sm.OP_DELETE_OBJECT) == n * bales
    # The cleanup's removals, plus the old fire removed at each relight.
    assert ops.count(sm.OP_REMOVE_SCRIPT_FIRE) == 2 * n * len(sm.STACK_FIRES)
    ext = [i for i in code if i.opcode == sm.OP_EXTINGUISH_FIRE_AT_POINT]
    assert len(ext) == 1
    cx = sum(p[0] for p in burn["targets_at"]) / n
    cy = sum(p[1] for p in burn["targets_at"]) / n
    reach = max(math.hypot(p[0] - cx, p[1] - cy) for p in burn["targets_at"])
    radius = ext[0].operands[3].value
    assert isinstance(radius, float) and radius >= reach + 30
    assert ops.count(sm.OP_MARK_CHAR_AS_NO_LONGER_NEEDED) >= men
    # Its own fail line and the arrival line are in the text.
    assert {burn["out_text"], burn["arrive_text"], burn["count_text"]} <= set(
        compiled.text.values()
    )
    # The shell: the body, then the death subroutine only after a death, then the
    # clean-up in every case.
    gosubs = [i for i in code[:8] if i.opcode == 0x0050]
    assert len(gosubs) == 3


def test_field_rally_document_and_script(farm_story: gs.StoryResult) -> None:
    doc = _one(farm_story, "field_rally")
    get, course = doc["objectives"]
    assert get["type"] == "get_vehicle" and get["vehicle"]["model"] == 495
    assert get["vehicle"]["at"] == [round(1400.0 + 260, 1), 1300.0]
    assert get["leave_s"] >= 10 and get["warn_text"] and get["left_text"] and get["wrecked_text"]
    assert course["type"] == "course" and course["in_vehicle"] and course["seconds"] >= 60
    assert 2 <= course["laps"] <= 4 and course["points"][-1] == get["vehicle"]["at"]
    assert course["text"].startswith(("Two", "Three", "Four"))
    assert doc.get("time_out_text") and not doc["time_limit_s"]
    numbers = {k: int(d["number"]) for k, d in farm_story.missions.items()}
    compiled = sm.compile_mission(doc, ground=lambda x, y: 5.0, numbers=numbers)
    assert compiled.entry is not None, compiled.problems
    ops = _ops(compiled.entry.block)
    stops = len(course["points"]) * course["laps"]
    assert ops.count(sm.OP_CREATE_CHECKPOINT) == stops
    assert ops.count(sm.OP_DELETE_CHECKPOINT) == stops + 1
    assert "LAP" in compiled.text.values()


def test_rally_takes_a_buggy_in_the_desert(farm_story: gs.StoryResult) -> None:
    dry = farm_doc()
    dry["features"]["field_course"][0]["biome"] = "arid"
    story = gs.generate_story(inputs(terrain=dry), "long")
    doc = _one(story, "field_rally")
    get = doc["objectives"][0]
    assert get["vehicle"]["model"] == 424 and "buggy" in get["text"]


def test_burn_and_laps_validation_in_plain_words() -> None:
    doc = {
        "id": "mission:burn", "number": 70, "title": "Hay", "start": {"at": [0.0, 0.0]},
        "objectives": [
            {"type": "burn", "targets_at": [[50.0, 50.0]], "weapon": "rocket",
             "guards_at": [[100.0, 0.0]], "catch_m": 30, "text": "Burn it."},
            {"type": "course", "points": [[0.0, 0.0], [50.0, 0.0], [50.0, 50.0]], "laps": 30,
             "text": "Drive."},
        ],
    }  # fmt: skip
    problems = " ".join(sm.validate_mission(doc, check_refs=False))
    assert "weapon: one of molotov, flamethrower" in problems
    assert "guards: give the guards" in problems and "catch_m" in problems
    assert "laps: give a number from 1 to 5" in problems
    ok: dict[str, Any] = copy.deepcopy(doc)
    ok["objectives"][0].update(weapon="molotov", catch_m=4, guards={"model": 161})
    ok["objectives"][1]["laps"] = 3
    assert sm.validate_mission(ok, check_refs=False) == []
    assert sm.compile_mission(ok, ground=lambda x, y: 0.0).entry is not None


def test_burn_points_are_placed_reached_and_settled(farm_story: gs.StoryResult) -> None:
    doc = _one(farm_story, "field_burn")
    burn = doc["objectives"][1]
    where = [p.where for p in sm.placed_points(doc)]
    assert "objective 2 targets_at 1" in where and "objective 2 guards_at 1" in where
    if burn["reinforce_at"]:
        assert "objective 2 reinforce_at 1" in where
    reach = [w for w, _ in sm.reach_points(doc)]
    assert "objective 2 guards_at 1" in reach
    gx, gy = burn["guards_at"][0]
    trunks = clearglue.Trunks([gx], [gy])
    moved, notes = clearglue.MissionPoints(cl.SolidIndex([]), None, trunks).settle(
        copy.deepcopy(doc)
    )
    mx, my = moved["objectives"][1]["guards_at"][0]
    assert math.hypot(mx - gx, my - gy) >= clearglue.TRUNK_CLEAR_M - 1e-6 and notes


def test_lines_fit_and_have_no_blanks_left(farm_story: gs.StoryResult) -> None:
    for template in ("field_burn", "field_rally"):
        doc = _one(farm_story, template)
        compiled = sm.compile_mission(
            doc, ground=lambda x, y: 0.0, numbers={k: 64 for k in farm_story.missions}
        )
        assert compiled.entry is not None
        for line in compiled.text.values():
            assert len(line) <= 100 and "{" not in line and "#" not in line and "~" not in line
