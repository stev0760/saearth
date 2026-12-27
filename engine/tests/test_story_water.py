"""Missions on the water (docs/research/terrain-missions.md): the boat put afloat and the
checkpoints on the water (``storymissions`` with ``clearglue.MissionWater``), the
build's checks that leave a mission out when its boat does not float or no boat can run
its course, and the two water templates (boat race, boat run) on the synthetic map of
test_story_generator with and without water. Invented data only."""

from __future__ import annotations

import copy
import itertools
import math
from typing import Any, cast

import numpy as np
import pytest

from saearth.build.glue import clearglue
from saearth.generate import boatwater
from saearth.generate import clearance as cl
from saearth.generate import story as gs
from saearth.generate import story_terrain as st
from saearth.generate.water import BuiltWater, WaterRect
from saearth.scm import storymissions as sm
from saearth.scm import walk
from test_story_generator import inputs

RIVER_Y = -2000.0
"""The synthetic river runs west to east along this line, 80 m wide."""
LEVEL = 100.0
"""Its drawn level (real metres); the ground beside it is at 104, its bed at 96."""
DATUM = 90.0


def river_doc(width_m: float = 54.0) -> dict[str, Any]:
    """A terrain layer with one river: its middle line every 50 m and four landings on
    the north bank, where the grid's streets (every 200 m) come down to it."""
    course = [[float(x), RIVER_Y + 6.0 * math.sin(x / 400.0)] for x in range(-2600, 2601, 50)]
    shore = [
        {"at": [float(x), RIVER_Y + 60.0], "road": "street", "launch": [float(x), RIVER_Y + 15.0],
         "to_launch_m": 45}
        for x in (-2400, -1000, 600, 2200)
    ]  # fmt: skip
    return {
        "format": 1,
        "kind": "story_terrain",
        "finder": st.FINDER_VERSION,
        "features": {
            "water": [
                {"id": "water:0_-2000", "kind": "water", "at": [0.0, RIVER_Y], "body": "w1",
                 "water_kind": "river", "area_m2": round(5200 * width_m), "length_m": 5200,
                 "width_m": width_m, "course": course, "shore": shore}
            ]
        },
    }  # fmt: skip


def built_river(gap: tuple[float, float] | None = None, step_at: float | None = None) -> Any:
    """The river as a build draws it: one plane over x -2950..2950, y -2040..-1960 at
    ``LEVEL`` over a bed 4 m under it, banks 4 m over it. ``gap``: an x range where the
    bed is dry (a ford); ``step_at``: the plane east of this x is 2 m lower (a weir)."""
    spacing = 10.0
    n = 591
    axis = -2950.0 + np.arange(n) * spacing
    gx, gy = np.meshgrid(axis, axis)
    heights = np.where(np.abs(gy - RIVER_Y) <= 40.0, LEVEL - 4.0, LEVEL + 4.0)
    if gap is not None:
        heights[(gx >= gap[0]) & (gx <= gap[1]) & (np.abs(gy - RIVER_Y) <= 40.0)] = LEVEL + 1.0
    rects = []
    if step_at is None:
        rects.append(WaterRect(-2950.0, RIVER_Y - 40, 2950.0, RIVER_Y + 40, LEVEL, "w1", 0))
    else:
        rects.append(WaterRect(-2950.0, RIVER_Y - 40, step_at, RIVER_Y + 40, LEVEL, "w1", 0))
        rects.append(WaterRect(step_at, RIVER_Y - 40, 2950.0, RIVER_Y + 40, LEVEL - 2.0, "w1", 1))
        heights[gx > step_at] -= 2.0
    return BuiltWater(rects, heights, spacing, (-2950.0, -2950.0))


def mission_water(index: cl.SolidIndex | None = None, **over: Any) -> clearglue.MissionWater:
    return clearglue.MissionWater.of_build(built_river(**over), DATUM, None, index)


@pytest.fixture(scope="module")
def water_story() -> gs.StoryResult:
    return gs.generate_story(inputs(terrain=river_doc()), "long")


def _ops(block: bytes) -> list[int]:
    return [i.opcode for i in walk.walk(block)]


def _of(story: gs.StoryResult, template: str) -> dict[str, Any]:
    return next(d for d in story.missions.values() if d["template"] == template)


# ---- the generator ------------------------------------------------------------------


def test_water_templates_need_boatable_water(water_story: gs.StoryResult) -> None:
    plain = gs.generate_story(inputs(), "long")
    assert not {"boat_race", "boat_run"} & {c["template"] for c in plain.chain}
    used = [c["template"] for c in water_story.chain]
    assert {"boat_race", "boat_run"} <= set(used)
    assert used[-1] == "finale"
    # A creek the boat would scrape along gives no boat mission (the builder says why).
    narrow = gs.generate_story(inputs(terrain=river_doc(width_m=12.0)), "long")
    assert not {"boat_race", "boat_run"} & {c["template"] for c in narrow.chain}


def test_boat_race_document(water_story: gs.StoryResult) -> None:
    doc = _of(water_story, "boat_race")
    get, course = doc["objectives"]
    assert get["type"] == "get_vehicle" and get["vehicle"]["model"] in sm.BOATS
    # 54 m of open water: the dinghy, not a sports boat.
    assert get["vehicle"]["model"] == 473
    assert get["vehicle"]["board_from"][1] == RIVER_Y + 60.0
    assert get["leave_s"] >= 10 and get["warn_text"] and get["left_text"] and get["wrecked_text"]
    assert course["on_water"] and course["in_vehicle"] and course["seconds"] >= 60
    # About 250 m apart: up to 16 on a one-way course, a few more out to a turn and back
    # (the story the variety rule makes here races 3.6 km out and back).
    assert course["radius"] == 10 and 3 <= len(course["points"]) <= 24
    # Every checkpoint on the river, the straight lines between them clear of the banks.
    for _x, y in course["points"]:
        assert abs(y - RIVER_Y) <= 25.0
    assert doc["time_out_text"] and doc.get("briefing")
    assert not doc.get("time_limit_s")


def test_boat_run_document(water_story: gs.StoryResult) -> None:
    doc = _of(water_story, "boat_run")
    kinds = [ob["type"] for ob in doc["objectives"]]
    assert kinds[0] == "collect" and kinds[1] == "get_vehicle" and kinds[-1] == "deliver"
    assert "course" in kinds
    course_k = kinds.index("course") + 1
    boat = doc["objectives"][1]
    assert boat["keep_until"] == course_k  # he steps ashore after the water leg
    landing = doc["objectives"][-1]["at"]
    assert landing[1] == RIVER_Y + 60.0 and landing != doc["objectives"][0]["at"]
    # The first rows are on the clock; later rows bring the police and a crew.
    if "lose_wanted" in kinds:
        assert doc["objectives"][0]["wanted"] >= 2 and not doc.get("time_limit_s")
    else:
        assert doc["time_limit_s"] > 0 and doc["fail"] == ["time_out"] and doc["time_out_text"]
    assert sm.validate_mission(doc, check_refs=False) == []


def test_boat_run_scales_with_the_row() -> None:
    from saearth.generate import story_templates

    t = next(t for t in gs.templates()["templates"] if t["id"] == "boat_run")
    builder = story_templates.registered()["boat_run"]
    got = {}
    for row_idx in (0, 2, 5):
        ctx = gs._Ctx(
            inputs(terrain=river_doc()), None, {}, thugs=(105,),  # type: ignore[arg-type]
            row=gs._rows()[row_idx], row_idx=row_idx,
        )  # fmt: skip
        home = type("H", (), {"x": 0.0, "y": -1500.0})()
        blanks = {"contact": ("Ada Quill", "the contact")}
        got[row_idx] = builder(ctx, t, home, blanks, "k", 3)
    kinds = {r: [ob["type"] for ob in d["objectives"]] for r, d in got.items()}
    assert "lose_wanted" not in kinds[0] and got[0]["time_limit_s"] > 0
    assert "lose_wanted" in kinds[2] and "hunt" not in kinds[2] and "arm" not in got[2]
    assert "lose_wanted" in kinds[5] and "hunt" in kinds[5]
    crew = next(ob for ob in got[5]["objectives"] if ob["type"] == "hunt")
    deliver = got[5]["objectives"][-1]
    row = gs._rows()[5]
    # Up from the far landing beyond the road point, away from the water, standing
    # (aim and notice by the row) until the player comes near one: he sees them first.
    assert len(crew["targets_at"]) == row["boat_ambush"]
    for x, y in crew["targets_at"]:
        assert y > RIVER_Y + 60.0
        assert math.hypot(x - deliver["at"][0], y - deliver["at"][1]) >= 15.0
    assert crew["accuracy"] == row["boat_crew_accuracy"]
    assert crew["notice_m"] == row["boat_crew_notice_m"] < crew["reveal_m"]
    assert crew["enemies"]["weapon"] == row["boat_crew_weapon"]
    # The contact hands over a gun for the crew (validation B2: none was given).
    assert got[5]["arm"]["weapon"] == row["raid_arm"]
    assert got[5]["reward"]["money"] > got[0]["reward"]["money"]


def test_water_missions_compile_in_a_dry_run(water_story: gs.StoryResult) -> None:
    numbers = {k: int(d["number"]) for k, d in water_story.missions.items()}
    for template in ("boat_race", "boat_run"):
        doc = _of(water_story, template)
        compiled = sm.compile_mission(doc, ground=lambda x, y: 4.0, numbers=numbers)
        assert compiled.entry is not None, compiled.problems
        assert walk.check_targets(walk.walk(compiled.entry.block), 0) == []
        assert any("dry run" in n for n in compiled.notes)
        for line in compiled.text.values():
            assert len(line) <= 100 and "{" not in line and "#" not in line


# ---- the build's water ------------------------------------------------------------


def test_boat_put_afloat_near_its_bank_and_anchored(water_story: gs.StoryResult) -> None:
    doc = _of(water_story, "boat_race")
    numbers = {k: int(d["number"]) for k, d in water_story.missions.items()}
    compiled = sm.compile_mission(doc, ground=lambda x, y: 14.0, numbers=numbers,
                                  water=mission_water())  # fmt: skip
    assert compiled.entry is not None, compiled.problems
    ins = walk.walk(compiled.entry.block)
    car = next(i for i in ins if i.opcode == sm.OP_CREATE_CAR)
    model, _x, y, z = (cast(float, o.value) for o in car.operands[:4])
    assert model == 473 and z == pytest.approx(LEVEL - DATUM + sm.BOAT_LIFT_M)
    # Pulled from the finder's launch towards the bank as far as it still floats.
    assert RIVER_Y + 15.0 < y <= RIVER_Y + 40.0
    ops = [i.opcode for i in ins]
    assert ops[ops.index(sm.OP_CREATE_CAR) + 2] == sm.OP_ANCHOR_BOAT
    # Checkpoints at the water's surface, drawn as big as they count.
    cps = [i for i in ins if i.opcode == sm.OP_CREATE_CHECKPOINT]
    assert cps and all(c.operands[3].value == pytest.approx(LEVEL - DATUM) for c in cps)
    assert all(c.operands[7].value == pytest.approx(10.0) for c in cps)
    assert any("moved" in n and "to float" in n for n in compiled.notes)


def test_a_boat_that_does_not_float_leaves_the_mission_out() -> None:
    doc = _race_doc()
    doc["objectives"][0]["vehicle"]["at"] = [0.0, 500.0]  # dry land
    del doc["objectives"][0]["vehicle"]["board_from"]
    compiled = sm.compile_mission(doc, ground=lambda x, y: 0.0, water=mission_water())
    assert compiled.entry is None
    assert any("does not float" in p for p in compiled.problems)
    # A build with no water at all leaves it out too, in plain words.
    none = sm.compile_mission(_race_doc(), water=clearglue.NO_MISSION_WATER)
    assert none.entry is None and "draws no water" in " ".join(none.problems)


def test_a_course_no_boat_can_run_leaves_the_mission_out() -> None:
    ford = sm.compile_mission(_race_doc(), water=mission_water(gap=(300.0, 360.0)))
    assert ford.entry is None and "deep" in " ".join(ford.problems)
    weir = sm.compile_mission(_race_doc(), water=mission_water(step_at=330.0))
    assert weir.entry is None and "weir" in " ".join(weir.problems)
    assert sm.compile_mission(_race_doc(), water=mission_water()).entry is not None


def test_a_boat_keeps_clear_of_a_pier_over_the_water() -> None:
    # A pier deck over the water right where the boat would go.
    pier = cl.Solid(
        "pier", "pier:1", (cl.ring([(-20, -1990), (20, -1990), (20, -1950), (-20, -1950)]),)
    )
    water = mission_water(index=cl.SolidIndex([pier]))
    got = water.place_boat(473, 0.0, -1985.0, 90.0, board_from=(0.0, -1940.0))
    assert not isinstance(got, str)
    hl, hw = clearglue.BOAT_SIZE
    bx, by = cl.box_points(got[0], got[1], 180.0, hl, hw)
    assert cl.SolidIndex([pier]).first_hit(bx, by, cl.margin_for(cl.VEHICLE), {"pier"}) is None


def test_boat_spot_and_channel_rules() -> None:
    built = built_river()
    # From the bank: the first floating spot on the way out.
    spot = boatwater.boat_spot(built.depth, 0.0, RIVER_Y, 0.0, 2.0, 1.0, board_from=(0.0, -1900.0))
    assert spot is not None and RIVER_Y < spot[1] < RIVER_Y + 40.0
    assert boatwater.boat_spot(built.depth, 0.0, 0.0, 0.0, 2.0, 1.0, reach_m=10.0) is None
    pts = [(-500.0, RIVER_Y), (0.0, RIVER_Y), (500.0, RIVER_Y)]
    assert boatwater.channel_problem(built.depth, built.level, pts) is None
    cut = [(-500.0, RIVER_Y), (0.0, -1800.0)]
    assert "no water is drawn" in str(boatwater.channel_problem(built.depth, built.level, cut))


# ---- the compiled structure: keep, fails and cleanup ---------------------------------


def _race_doc() -> dict[str, Any]:
    return {
        "id": "mission:water", "number": 71, "title": "Water", "template": "boat_race",
        "start": {"at": [0.0, -1900.0]},
        "objectives": [
            {"type": "get_vehicle",
             "vehicle": {"model": 473, "at": [0.0, RIVER_Y + 10], "heading": 270.0,
                         "board_from": [0.0, RIVER_Y + 60]},
             "leave_s": 20, "text": "Get in the boat.", "warn_text": "Get back in the boat.",
             "left_text": "You left the boat behind.", "wrecked_text": "The boat is wrecked."},
            {"type": "course", "points": [[200.0, RIVER_Y], [450.0, RIVER_Y], [700.0, RIVER_Y]],
             "radius": 10, "in_vehicle": True, "on_water": True, "seconds": 90,
             "text": "Run the course."},
        ],
        "time_out_text": "Out of time.",
    }  # fmt: skip


def test_run_steps_ashore_after_its_keep_ends(water_story: gs.StoryResult) -> None:
    doc = copy.deepcopy(_of(water_story, "boat_run"))
    numbers = {k: int(d["number"]) for k, d in water_story.missions.items()}
    kept = sm.compile_mission(doc, ground=lambda x, y: 14.0, numbers=numbers, water=mission_water())
    assert kept.entry is not None, kept.problems
    whole = copy.deepcopy(doc)
    del whole["objectives"][1]["keep_until"]
    always = sm.compile_mission(whole, ground=lambda x, y: 14.0, numbers=numbers,
                                water=mission_water())  # fmt: skip
    assert always.entry is not None
    # Without keep_until the off-the-boat check runs in every later objective too.
    count = sm.OP_IS_CHAR_IN_CAR
    assert _ops(kept.entry.block).count(count) < _ops(always.entry.block).count(count)
    bad = copy.deepcopy(doc)
    bad["objectives"][1]["keep_until"] = 1
    assert any("keep_until" in p for p in sm.validate_mission(bad, check_refs=False))


def test_every_exit_takes_the_mission_away() -> None:
    compiled = sm.compile_mission(_race_doc(), water=mission_water())
    assert compiled.entry is not None
    ops = _ops(compiled.entry.block)
    # The boat's blip and the boat, the checkpoints (each when reached and once more in
    # the cleanup when live), the coordinate blip: the cleanup runs on a pass, every
    # fail (left, wrecked, out of time) and on wasted or busted (the stock shell).
    assert ops.count(sm.OP_CREATE_CHECKPOINT) == 3
    assert ops.count(sm.OP_DELETE_CHECKPOINT) == 3 + 1
    assert sm.OP_MARK_CAR_AS_NO_LONGER_NEEDED in ops and sm.OP_REMOVE_BLIP in ops
    text = set(compiled.text.values())
    assert {"You left the boat behind.", "The boat is wrecked.", "Out of time."} <= text


def test_boats_are_not_chased_or_settled_as_cars() -> None:
    doc = _race_doc()
    kinds = {p.where: p.kind for p in sm.placed_points(doc)}
    assert kinds["objective 1 vehicle at"] == sm.BOAT
    assert kinds["objective 2 point 1"] == sm.ON_WATER
    # Settling leaves them where they are: the build puts them on the water.
    pier = cl.Solid(
        "pier", "pier:1", (cl.ring([(-5, -1995), (5, -1995), (5, -1985), (-5, -1985)]),)
    )
    moved, notes = clearglue.MissionPoints(cl.SolidIndex([pier])).settle(copy.deepcopy(doc))
    assert moved["objectives"][0]["vehicle"]["at"] == doc["objectives"][0]["vehicle"]["at"]
    assert not notes
    chase = copy.deepcopy(doc)
    chase["objectives"][0] = {"type": "chase", "vehicle": {"model": 452, "at": [0, 0]},
                              "text": "Chase it."}  # fmt: skip
    assert any("boat cannot be chased" in p for p in sm.validate_mission(chase, check_refs=False))
    land = copy.deepcopy(doc)
    land["objectives"][1]["in_vehicle"] = False
    assert any("on_water" in p for p in sm.validate_mission(land, check_refs=False))


# ---- the sea in the finder -------------------------------------------------------------


def test_the_sea_counts_along_its_coast() -> None:
    from saearth.generate.water import Lattice, Patch, WaterBody, WaterBuild
    from test_story_terrain import HALF, terrain_inputs

    lat = Lattice(-HALF, HALF)
    # The sea fills the south of the box from its edge up to y = -900 (the coast).
    rows = int((-900 + HALF) / 2)
    mask = np.ones((rows, lat.n), dtype=bool)
    sea = WaterBody("sea:ocean", "sea", None, (), Patch(0, 0, mask), ())
    found = st.find_features(terrain_inputs(water=WaterBuild(lat, (sea,), (), ())))
    waters = [w for w in found["features"]["water"] if w["water_kind"] == "sea"]
    assert len(waters) == 1
    band = st.rules()["kinds"]["water"]["sea_band_m"]
    w = waters[0]
    # Along the coast, not out across the open water or along the box's edge.
    assert w["length_m"] >= 1500
    for _, y in w["course"]:
        assert -900 - band - 10 <= y <= -900
    assert w["shore"] and all(s["launch"][1] <= -900 for s in w["shore"])
    # The track that runs on into the sea is no landing where it is under water.
    assert all(s["at"][1] > -900 for s in w["shore"])


def test_a_course_bends_round_an_island_and_drops_doubled_checkpoints() -> None:
    spacing = 10.0
    n = 101
    axis = -500.0 + np.arange(n) * spacing
    gx, gy = np.meshgrid(axis, axis)
    heights = np.full(gx.shape, LEVEL - 4.0)
    heights[(np.abs(gx) <= 60) & (gy >= -100) & (gy <= 500)] = LEVEL + 2.0  # an island
    built = BuiltWater(
        [WaterRect(-500.0, -500.0, 500.0, 500.0, LEVEL, "lake", 0)],
        heights, spacing, (-500.0, -500.0),
    )  # fmt: skip
    pts, problem = boatwater.settle_course(
        built.depth, built.level, [(-300.0, 0.0), (300.0, 0.0), (305.0, 5.0), (400.0, 0.0)]
    )
    assert problem is None
    # Round the island's south end, not across it; the checkpoint 7 m from the next
    # is merged into it.
    assert any(y < -100 for _, y in pts)
    gaps = [math.dist(a, b) for a, b in itertools.pairwise(pts)]
    assert min(gaps) >= boatwater.MIN_GAP_M and pts[-1] == (400.0, 0.0)
    assert boatwater.channel_problem(built.depth, built.level, pts) is None
