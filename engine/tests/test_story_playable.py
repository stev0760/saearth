"""Story fixes from the in-game validation of the terrain missions
(docs/research/terrain-missions.md): boat water planned by the build's own rules, a
mission the build would leave out replaced at generation, a mission's last point off the
start markers, a contact's last line, the variety rule, the boat run's crew, the course
clocks, checkpoints a loop cannot skip, the end of a timed descent, the field burn's
catch radius and mission points clear of pickups. Invented data only."""

from __future__ import annotations

import itertools
import math
from typing import Any

import numpy as np
import pytest

from saearth.build.glue import clearglue
from saearth.generate import boatwater
from saearth.generate import clearance as cl
from saearth.generate import story as gs
from saearth.generate import story_terrain as st
from saearth.generate.story_templates import farmland, highground, kit
from saearth.generate.water import Lattice, Patch, WaterBody, WaterBuild
from saearth.scm import storymissions as sm
from test_story_generator import grid_graph, inputs
from test_story_terrain import terrain_doc, terrain_graph
from test_story_water import river_doc

# ---- W1: boat water the build will draw ----------------------------------------------

HALF = 1500.0
SPACING = 12.5
RIVER_X = (-1400.0, 1400.0)


def river(width: float, fall: float, y_bank: float = -560.0, half: float = HALF) -> Any:
    """(water, heights): a straight river west to east whose north bank is at
    ``y_bank``, ``width`` wide, its surface falling ``fall`` metres from west to east;
    the elevation records the surface on the water and stands 4 m over it beside."""
    lat = Lattice(-half, half)
    y0, y1 = y_bank - width, y_bank
    c0, c1 = int((RIVER_X[0] + half) / 2), int((RIVER_X[1] + half) / 2)
    r0, r1 = int((y0 + half) / 2), int((y1 + half) / 2)
    body = WaterBody(
        "water:river", "river", None, ("way/1",),
        Patch(r0, c0, np.ones((r1 - r0, c1 - c0), dtype=bool)), (np.zeros((0, 2)),),
    )  # fmt: skip
    axis = -half + np.arange(int(2 * half / SPACING) + 1) * SPACING
    gx, gy = np.meshgrid(axis, axis)
    t = np.clip((gx - RIVER_X[0]) / (RIVER_X[1] - RIVER_X[0]), 0.0, 1.0)
    surface = 100.0 + fall * (1.0 - t)
    wet = (gy >= y0) & (gy <= y1) & (gx >= RIVER_X[0]) & (gx <= RIVER_X[1])
    heights = np.where(wet, surface, surface + 4.0)
    return WaterBuild(lat, (body,), (), ()), np.asarray(heights, dtype=np.float64)


def found_water(width: float, fall: float) -> tuple[list[dict[str, Any]], Any]:
    water, heights = river(width, fall)
    got = st.find_features(
        st.TerrainInputs(half=HALF, heights=heights, graph=terrain_graph(), water=water)
    )
    planned = boatwater.PlannedWater(water, heights, SPACING, (-HALF, -HALF))
    return got["features"]["water"], planned


def test_wide_level_water_gives_launches_the_build_floats_a_boat_at() -> None:
    feats, planned = found_water(200.0, 0.0)
    assert len(feats) == 1
    w = feats[0]
    assert w["level_m"] == pytest.approx(100.0, abs=0.01)
    hl, hw = boatwater.REFERENCE_HULL_M
    for s in w["shore"]:
        x, y = s["launch"]
        assert boatwater.floats(
            planned.depth, np.array([x]), np.array([y]), np.array([0.0]),
            np.array([hl]), np.array([hw]),
        )[0]  # fmt: skip
    # The middle line is boat-deep and on one level all along.
    course = [tuple(p) for p in w["course"]]
    assert boatwater.channel_problem(planned.depth, planned.level, course) is None


@pytest.mark.parametrize(
    ("width", "fall", "why"),
    [
        (36.0, 0.0, "too shallow for a boat to float and turn, banks ramp to the bed"),
        (16.0, 0.0, "a narrow channel: its bed is a metre at most"),
        (200.0, 40.0, "steps down in short reaches: every course would cross a weir"),
    ],
)
def test_water_the_build_draws_too_shallow_or_stepped_gives_no_boat_water(
    width: float, fall: float, why: str
) -> None:
    feats, _ = found_water(width, fall)
    assert feats == [], why


def test_no_boat_water_without_the_elevation() -> None:
    water, _ = river(200.0, 0.0)
    got = st.find_features(
        st.TerrainInputs(half=HALF, heights=None, graph=terrain_graph(), water=water)
    )
    assert got["features"]["water"] == []
    assert any("boat water" in n for n in got["notes"])


@pytest.fixture(scope="module")
def planned_story() -> tuple[gs.StoryResult, Any]:
    """A long story on the synthetic town with a wide river the finder planned."""
    water, heights = river(220.0, 0.0, y_bank=-1890.0, half=2950.0)
    found = st.find_features(
        st.TerrainInputs(half=2950.0, heights=heights, graph=grid_graph(), water=water)
    )
    assert found["features"]["water"]
    planned = boatwater.PlannedWater(water, heights, SPACING, (-2950.0, -2950.0))
    return gs.generate_story(inputs(terrain=found), "long"), planned


def test_a_story_never_holds_a_boat_mission_the_build_would_leave_out(
    planned_story: tuple[gs.StoryResult, Any],
) -> None:
    """Every boat and course of the story passes the build's own test
    (``storymissions._afloat`` with ``clearglue.MissionWater``) on the water the build
    will draw; and water the build would not draw gives the story no boat mission."""
    story, planned = planned_story
    water = clearglue.MissionWater(planned.depth, planned.level, 0.0)
    boats = [d for d in story.missions.values() if d["template"] in ("boat_race", "boat_run")]
    assert boats
    for doc in boats:
        _, _, problems = sm._afloat(doc, water)
        assert problems == [], (doc["template"], problems)
    shallow, sh_heights = river(36.0, 0.0, y_bank=-1890.0, half=2950.0)
    found = st.find_features(
        st.TerrainInputs(half=2950.0, heights=sh_heights, graph=grid_graph(), water=shallow)
    )
    story2 = gs.generate_story(inputs(terrain=found), "long")
    assert not {"boat_race", "boat_run"} & {c["template"] for c in story2.chain}


# ---- the general guard: a mission the build would leave out is replaced ---------------


def test_a_mission_that_would_not_compile_is_replaced_not_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    good = gs._CORE_BUILDERS["chase"]

    def broken(*args: Any) -> Any:
        built = good(*args)
        if isinstance(built, dict):
            built = {**built, "fail": ["no_such_fail"]}
        return built

    monkeypatch.setitem(gs._CORE_BUILDERS, "chase", broken)
    story = gs.generate_story(inputs(), "long")
    assert "chase" not in {c["template"] for c in story.chain}
    assert any(
        s["template"] == "chase" and "would not compile" in s["reason"] for s in story.skipped
    )
    # The chain stays whole: every slot went to another template.
    plain = len(gs.generate_story(inputs(), "long").chain)
    monkeypatch.setitem(gs._CORE_BUILDERS, "chase", good)
    assert len(story.chain) == len(gs.generate_story(inputs(), "long").chain) == plain


# ---- C1: no mission ends on a start marker ---------------------------------------------


@pytest.mark.parametrize("number", [0, 1, 2])
def test_no_mission_ends_on_a_contact_s_start_marker(number: int) -> None:
    story = gs.generate_story(inputs(number=number, terrain=terrain_doc()), "long")
    starts = {tuple(d["start"]["at"]) for d in story.missions.values()}
    ended = 0
    for doc in story.missions.values():
        end = gs._end_point(doc)
        if end is None:
            continue
        ob, field_name, radius = end
        at = ob["at"] if field_name == "at" else ob["points"][-1]
        need = gs.MARKER_RADIUS_M + radius + gs.END_MARGIN_M
        for s in starts:
            assert math.dist(at, s) >= need - 1e-6, (doc["template"], at, s)
        ended += 1
    assert ended >= 10


def test_a_last_point_on_a_marker_moves_to_a_street_beyond_it() -> None:
    ctx, _, _ = gs._setup(inputs())
    s = ctx.grid.near(0.0, 0.0, 200.0)
    assert s is not None
    ctx.markers = ((s.x, s.y),)
    built = {"objectives": [{"type": "deliver", "at": [s.x, s.y], "radius": 6}]}
    got = gs._clear_of_markers(ctx, built)["objectives"][0]["at"]
    assert math.dist(got, (s.x, s.y)) >= gs.MARKER_RADIUS_M + 6 + gs.END_MARGIN_M
    assert ctx.grid.near(got[0], got[1], 0.5) is not None  # a street point
    # Off the streets: the nearest clear point on a ring round the marker.
    ctx.markers = ((s.x + 80.0, s.y + 80.0),)
    built = {"objectives": [{"type": "deliver", "at": [s.x + 80.0, s.y + 80.0], "radius": 6}]}
    got = gs._clear_of_markers(ctx, built)["objectives"][0]["at"]
    assert math.dist(got, ctx.markers[0]) >= gs.MARKER_RADIUS_M + 6 + gs.END_MARGIN_M


# ---- text: a contact's last mission does not ask for more ------------------------------


def _more_chunks() -> list[str]:
    lines = set(gs.templates()["errands"].get("outros_more", []))
    for p in gs.personas()["personas"].values():
        lines |= set(p.get("outros_more", []))
    out = []
    for line in lines:
        body = line.split(": ", 1)[-1]
        out.append(max(body.replace("}", "{").split("{")[::2], key=len).strip())
    return out


@pytest.mark.parametrize("size", ["short", "long"])
def test_a_contact_s_last_mission_never_asks_him_back(size: str) -> None:
    chunks = _more_chunks()
    assert chunks
    for number in (0, 1, 2, 3):
        story = gs.generate_story(inputs(number=number), size)
        last: dict[str, dict[str, Any]] = {}
        for c in story.chain:
            last[c["contact"]] = story.missions[c["id"]]
        for doc in last.values():
            if doc["template"] == "finale":
                continue
            assert not any(ch in doc["outro"] for ch in chunks), doc["outro"]


BLANKS = {
    "first": ("Ann", "Ann"),
    "home": ("the bar", "the bar"),
    "city": ("Town", "this town"),
}


def test_last_outro_pools_leave_out_the_asking_lines() -> None:
    for role in ("bar", None):
        more = gs._outros_more(role, "delivery")
        for k in range(30):
            line, raw = gs._outro(role, "delivery", BLANKS, f"k{k}", last=True)
            assert raw not in more and line
    line, raw = gs._outro(None, "errand", BLANKS, "k", last=True)
    assert raw not in set(gs.templates()["errands"]["outros_more"])


# ---- variety ----------------------------------------------------------------------------


def test_a_terrain_template_repeats_only_when_the_map_offers_nothing_else() -> None:
    offered = {"dirt_race", "downhill", "manhunt"}
    assert gs._terrain_ok("dirt_race", {}, offered, 2)
    assert not gs._terrain_ok("dirt_race", {"dirt_race": 1}, offered, 2)
    assert gs._terrain_ok("dirt_race", {"dirt_race": 1, "downhill": 1, "manhunt": 1}, offered, 2)
    assert not gs._terrain_ok(
        "dirt_race", {"dirt_race": 2, "downhill": 1, "manhunt": 1}, offered, 2
    )


def _two_families() -> dict[str, Any]:
    doc = terrain_doc()
    doc["features"]["water"] = river_doc()["features"]["water"]
    return doc


@pytest.mark.parametrize("number", [0, 1, 2, 3])
def test_no_repeat_while_others_are_left_and_no_family_twice_in_a_row(number: int) -> None:
    story = gs.generate_story(inputs(number=number, terrain=_two_families()), "long")
    offered = {
        str(t["id"])
        for t in gs.templates()["templates"]
        if gs.is_terrain(t) and gs.offered(inputs(terrain=_two_families()), t)
    }
    fam_of = {t: f for f, ts in gs.terrain_families(offered).items() for t in ts}
    made = [c["template"] for c in story.chain if c["template"] in offered]
    if len(set(made)) < len(made):
        assert set(made) == offered  # a repeat only once every one was made
    by_contact: dict[str, list[str]] = {}
    for c in story.chain:
        by_contact.setdefault(c["contact"], []).append(c["template"])
    for chain in by_contact.values():
        for a, b in itertools.pairwise(chain):
            if a in fam_of and b in fam_of:
                assert fam_of[a] != fam_of[b], chain


# ---- B2: the boat run's crew and its gun -------------------------------------------------


def test_every_row_with_a_crew_hands_over_a_gun_and_aims_lower_than_a_raid() -> None:
    rows = gs._rows()
    for row in rows:
        if int(row["boat_ambush"]):
            assert row["raid_arm"] in ("pistol", "rifle", "shotgun")
            assert int(row["boat_crew_accuracy"]) <= int(row["raid_accuracy"])
            assert int(row["boat_ambush"]) <= int(row["raid_guards"])
    assert [int(r["boat_ambush"]) for r in rows] == sorted(int(r["boat_ambush"]) for r in rows)


# ---- clocks ---------------------------------------------------------------------------------

MEASURED_GOOD = {
    ("dirt_bike", "descent"): 12.3,
    ("sandking", "field"): 16.0,
    ("speeder", "water"): 25.0,
}
"""The averages the in-game validation measured for a good (harness-driven) run: no
course clock may ask more of a player than these on its hardest row."""


@pytest.mark.parametrize(("vehicle", "ground"), sorted(MEASURED_GOOD))
def test_good_speeds_stay_at_or_under_the_measured_runs(vehicle: str, ground: str) -> None:
    first, good = gs._rules()["course_speed_mps"][vehicle][ground]
    assert good <= MEASURED_GOOD[(vehicle, ground)]
    assert first <= 0.7 * good  # the first row stays relaxed


def test_the_validated_courses_are_fair_and_the_boat_race_bites() -> None:
    rows = gs._rows()
    # A 4,143 m way down: the harness's 12.3 m/s fits on the hardest row.
    assert kit.course_time(4143.0, "dirt_bike", "descent", rows[-1]) >= 4143.0 / 12.3
    # Two laps of a 1,962 m field loop: a steady 16 m/s fits on the hardest row.
    assert kit.course_time(3925.0, "sandking", "field", rows[-1]) >= 3925.0 / 16.0
    # A 1,205 m boat race: a good run (about 48 s) fits on the hardest row with about a
    # quarter to spare, not the 80 s of before (a margin that was most of the clock), and
    # a first-time driver at 16 m/s still has a quarter of a minute on the first row.
    hard = kit.course_time(1205.0, "speeder", "water", rows[-1])
    assert 48.0 + 5.0 <= hard <= 65.0
    assert kit.course_time(1205.0, "speeder", "water", rows[0]) >= 1205.0 / 16.0 + 15.0
    # A long course keeps the whole margin.
    long_race = kit.course_time(3400.0, "speeder", "water", rows[-1])
    assert long_race >= 3400.0 / 24.0 + float(rows[-1]["margin_s"])


def test_timed_walks_never_ask_more_than_a_good_pace_on_foot() -> None:
    for ground in ("woods", "open"):
        first, good = gs._rules()["course_speed_mps"]["on_foot"][ground]
        for row in gs._rows():
            assert first <= kit.course_speed("on_foot", ground, row) <= good
    assert "foot_speed_mps" not in gs._rules()


# ---- H4: checkpoints a loop cannot skip, and the end of the descent -----------------------


def _loop_path() -> list[tuple[float, float]]:
    """East along y = 0, then a loop north and back (210 m of trail for 30 m of straight
    line), then east again; points 10 m apart."""
    pts: list[tuple[float, float]] = [(float(x), 0.0) for x in range(0, 501, 10)]
    pts += [(500.0, float(y)) for y in range(10, 91, 10)]
    pts += [(float(x), 90.0) for x in range(510, 531, 10)]
    pts += [(530.0, float(y)) for y in range(80, -1, -10)]
    pts += [(float(x), 0.0) for x in range(540, 1201, 10)]
    return pts


def test_checkpoints_leave_no_loop_to_cut() -> None:
    path = _loop_path()
    for every in (100.0, 180.0, 250.0):
        got = kit.trail_checkpoints(path, every, 24)
        assert got[-1] == path[-1]
        idx = [0] + [path.index(p) for p in got]
        cum = [0.0]
        for p, q in itertools.pairwise(path):
            cum.append(cum[-1] + math.dist(p, q))
        for i, j in itertools.pairwise(idx):
            trail, straight = cum[j] - cum[i], math.dist(path[i], path[j])
            assert trail <= kit.SHORTCUT_RATIO * straight or trail - straight <= kit.SHORTCUT_MIN_M
        assert idx == sorted(idx)


def test_a_timed_descent_ends_where_the_descent_ends() -> None:
    cfg = st.rules()["kinds"]["descent"]
    # 2 km falling 300 m, then 1.5 km falling 10 m.
    pts: list[list[float]] = [[float(x), 0.0, 400.0 - 0.15 * x] for x in range(0, 2001, 25)]
    pts += [[float(x), 0.0, 100.0 - (x - 2000) / 150.0] for x in range(2025, 3501, 25)]
    keep = highground.run_end(pts)
    end_x = pts[keep - 1][0]
    assert keep < len(pts)
    assert end_x <= 2000.0 + float(cfg["flat_runout_m"]) + 25.0
    assert pts[0][2] - pts[keep - 1][2] >= 290.0
    # A street within the run-out: the finish is on it, in town.
    marked: list[list[Any]] = [[*q, "trail"] for q in pts]
    marked[keep - 3][3] = "street"
    assert highground.run_end(marked) == keep - 2
    # A way down that keeps falling to its end is ridden whole.
    steady = [[float(x), 0.0, 400.0 - 0.1 * x] for x in range(0, 3001, 25)]
    assert highground.run_end(steady) == len(steady)


# ---- F3, F4 -----------------------------------------------------------------------------------


def test_a_stack_catches_from_a_throw_that_bursts_just_past_it() -> None:
    assert farmland.CATCH_M >= 6


def test_a_start_marker_and_a_delivery_keep_clear_of_pickups() -> None:
    idx = cl.SolidIndex([])
    doc = {
        "id": "mission:test",
        "number": 64,
        "title": "Test",
        "contact": "contact:a",
        "start": {"at": [0.0, 0.0], "heading": 0.0},
        "objectives": [{"type": "deliver", "at": [100.0, 0.0], "text": "Here."}],
    }
    sale = [(0.0, 0.0), (101.0, 0.0)]
    out, notes = clearglue.MissionPoints(idx, pickups=sale).settle(doc)
    sx, sy = out["start"]["at"]
    dx, dy = out["objectives"][0]["at"]
    for px, py in sale:
        assert math.hypot(sx - px, sy - py) >= clearglue.PICKUP_CLEAR_M
        assert math.hypot(dx - px, dy - py) >= clearglue.PICKUP_CLEAR_M
    assert len(notes) == 2 and all("pickup" in n for n in notes)
    # Without pickups nothing moves.
    same, none = clearglue.MissionPoints(idx).settle(doc)
    assert same["start"]["at"] == [0.0, 0.0] and none == []
