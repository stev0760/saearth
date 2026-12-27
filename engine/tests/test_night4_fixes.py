"""Fixes from the night4 in-game validation (2026-12-27): the next contact's help box waits
for quiet as the opening's do (N5), a burning hay stack reads as burning (F2), walkers
are cleared from a camp before its crew comes and camps keep off mapped paths (C2), a
course clock adds time for sharp bends, and a course's finish has room to stop. Invented
data; nothing here was run in the game."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from saearth.generate import story as gs
from saearth.generate import story_terrain as st
from saearth.generate.story_templates import kit
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from saearth.scm import missions as m
from saearth.scm import storymissions as sm
from saearth.scm import walk
from saearth.scm.minimal import build_minimal_scm
from test_night3_fixes import MARK, Launcher, _code, _story_doc

HELP_ON = 0x08FE


# ---- N5: the next contact's help box waits for quiet ---------------------------------


class QuietLauncher(Launcher):
    """The night3 stepper, with no help box ever up (the test reads the owed flag)."""

    def _cond(self, i: walk.Instruction) -> bool:
        if i.opcode == HELP_ON:
            return i.negated  # nothing displayed: NOT is true
        return super()._cond(i)


def _contact_chain() -> tuple[QuietLauncher, int]:
    """Two contacts: the second's first mission waits for the first's and introduces
    him (``intro``). Returns the stepper and the second's blip flag global."""
    a = sm.compile_mission(_story_doc("mission:a", 64, []), ground=lambda x, y: MARK[2])
    doc_b = _story_doc("mission:b", 65, ["mission:a"])
    doc_b["start"] = {"at": [MARK[0] + 300.0, MARK[1]]}
    b = sm.compile_mission(
        doc_b,
        ground=lambda x, y: MARK[2],
        numbers={"mission:a": 64},
        intro="Somebody at the diner has work for you.",
    )
    assert a.entry is not None and b.entry is not None
    script = m.MissionScript((a.entry, b.entry))
    script.validate()
    lj = QuietLauncher(build_minimal_scm((0.0, 0.0, 10.0), missions=script))
    return lj, m.G_OWN_BLIP_ON + 4 * (65 - m.FIRST_OWN_MISSION)


def test_the_new_contact_help_never_lands_on_the_pass_screen() -> None:
    lj, shown = _contact_chain()
    lj.run(m.MARKER_QUIET_MS + 500)
    lj.pos = MARK
    lj.run(300)
    assert lj.launched == [64]
    lj.g[m.MISSION_FLAG] = 1
    lj.run(5000)
    assert lj.g.get(shown, 0) == 0  # not passed yet: no blip, nothing owed
    lj.end_mission(64)
    # The pass screen stays up 5 s: the blip goes up at once, the box is owed.
    lj.run(5000)
    assert lj.g.get(shown) == 2
    lj.run(m.OPENING_QUIET_MS - 4000)
    assert lj.g.get(shown) == 1  # shown once all was quiet, and only once


def test_the_owed_help_waits_again_while_a_mission_runs() -> None:
    lj, shown = _contact_chain()
    lj.run(m.MARKER_QUIET_MS + 500)
    lj.pos = MARK
    lj.run(300)
    lj.g[m.MISSION_FLAG] = 1
    lj.run(2000)
    lj.end_mission(64)
    lj.run(1000)
    assert lj.g.get(shown) == 2
    lj.g[m.MISSION_FLAG] = 1  # another thread's mission (a side job) starts
    lj.run(m.OPENING_QUIET_MS * 2)
    assert lj.g.get(shown) == 2
    lj.g[m.MISSION_FLAG] = 0
    lj.run(m.OPENING_QUIET_MS + 1000)
    assert lj.g.get(shown) == 1


# ---- F2: a burning stack reads as burning --------------------------------------------


def _burn_doc() -> dict[str, Any]:
    return {
        "id": "mission:burn",
        "number": 66,
        "title": "Hay",
        "template": "field_burn",
        "start": {"at": [0.0, 0.0]},
        "time_limit_s": 0,
        "reward": {"money": 100},
        "fail": [],
        "objectives": [
            {
                "type": "burn",
                "targets_at": [[100.0, 0.0], [140.0, 0.0]],
                "heading": 0.0,
                "catch_m": 6,
                "weapon": "molotov",
                "ammo": 6,
                "text": "Burn the hay.",
            }
        ],
    }


def test_a_stack_burns_at_its_foot_and_top_under_the_stock_smoke() -> None:
    code = _code(_burn_doc())
    every = [i for i in code if i.opcode == sm.OP_START_SCRIPT_FIRE]
    # Lit when the stack catches (into its own handle), and lit again into the scratch
    # local by the props tick when it goes out or ages (as a camp fire).
    fires = [i for i in every if i.operands[5].value != 31]
    relit = [i for i in every if i.operands[5].value == 31]
    assert len(fires) == len(relit) == 2 * len(sm.STACK_FIRES)
    tests = [i for i in code if i.opcode == sm.OP_IS_SCRIPT_FIRE_EXTINGUISHED]
    assert len(tests) == 2 * len(sm.STACK_FIRES)
    sizes = [int(i.operands[4].value) for i in fires]  # type: ignore[arg-type]
    assert max(sizes) == 3 and sizes.count(3) >= 6  # the largest look a script fire has
    zs = sorted({round(float(i.operands[2].value), 2) for i in fires})  # type: ignore[arg-type]
    assert zs[-1] - zs[0] == pytest.approx(3.2)  # flames over the stack, not only under
    smoke = [i for i in code if i.opcode == sm.OP_CREATE_FX_SYSTEM]
    assert [str(i.operands[0].value) for i in smoke] == [sm.STACK_SMOKE[0]] * 2
    assert all(i.operands[0].tag == 0x0E for i in smoke)  # as the stock script writes it
    plays = [i for i in code if i.opcode == sm.OP_PLAY_FX_SYSTEM]
    assert len(plays) == 2


def test_every_smoke_goes_in_the_cleanup_every_way_out() -> None:
    from test_night3_fixes import _cleanup

    code = _code(_burn_doc())
    made = [int(i.operands[-1].value) for i in code if i.opcode == sm.OP_CREATE_FX_SYSTEM]  # type: ignore[arg-type]
    clean = _cleanup(code)
    kills = [int(i.operands[0].value) for i in clean if i.opcode == sm.OP_KILL_FX_SYSTEM]  # type: ignore[arg-type]
    assert sorted(kills) == sorted(made)
    removed = [i for i in clean if i.opcode == sm.OP_REMOVE_SCRIPT_FIRE]
    assert len(removed) == 2 * len(sm.STACK_FIRES)
    # A relit fire's handle is the one the cleanup removes.
    lit = {int(i.operands[5].value) for i in code if i.opcode == sm.OP_START_SCRIPT_FIRE}  # type: ignore[arg-type]
    assert {int(i.operands[0].value) for i in removed} <= lit  # type: ignore[arg-type]


# ---- C2: walkers out of a camp ---------------------------------------------------------


def test_the_camp_is_cleared_of_walkers_before_the_crew_comes() -> None:
    from test_story_woodland import build

    doc = build("camp_raid", 2)
    assert isinstance(doc, dict), doc
    code = _code(doc)
    ops = [i.opcode for i in code]
    clear = ops.index(sm.OP_CLEAR_AREA_OF_CHARS)
    crew = [k for k, o in enumerate(ops) if o == sm.OP_CREATE_CHAR]
    assert crew and clear < crew[0]
    hunt = next(o for o in doc["objectives"] if o["type"] == "hunt")
    cx, cy = hunt["area"]["at"][:2]
    x1, y1, _, x2, y2, _ = (float(v.value) for v in code[clear].operands)  # type: ignore[arg-type]
    r = float(hunt["area"]["radius"])
    assert min(x1, x2) <= cx - r and max(x1, x2) >= cx + r
    assert min(y1, y2) <= cy - r and max(y1, y2) >= cy + r
    assert ops.count(sm.OP_CLEAR_AREA_OF_CHARS) == 1


def test_camps_keep_off_mapped_paths() -> None:
    from test_story_terrain import terrain_graph, terrain_inputs

    g = terrain_graph()
    path = RoadEdge(
        id="p1", start="p0", end="p9", points=((-700.0, -1400.0), (-700.0, -25.0)),
        highway="path", mode="pedestrian", lanes_forward=1, lanes_backward=1, width_m=1.2,
        width_source="default", oneway=False, speed_kmh=5.0,
    )  # fmt: skip
    nodes = (*g.nodes, RoadNode("p0", -700.0, -1400.0), RoadNode("p9", -700.0, -25.0))
    found = st.find_features(terrain_inputs(graph=RoadGraph(nodes, (*g.edges, path))))
    clear = float(st.rules()["kinds"]["woods"]["camp_path_clear_m"])
    camps = [c for w in found["features"]["woods"] for c in w["camps"]]
    assert camps
    cell = float(st.rules()["cell_m"])
    for c in camps:
        assert abs(c["at"][0] + 700.0) >= clear - cell
    for c in found["features"]["clearing"]:
        assert abs(c["at"][0] + 700.0) >= clear - cell


# ---- the clock: sharp bends ------------------------------------------------------------


def _zigzag(n: int, leg: float = 60.0) -> list[tuple[float, float]]:
    pts = [(0.0, 0.0)]
    for k in range(n + 1):
        x, y = pts[-1]
        pts.append((x + leg, y) if k % 2 == 0 else (x, y + leg))
    return pts


def test_bends_are_counted_once_each() -> None:
    assert kit.course_bends([(0.0, 0.0), (500.0, 0.0), (1000.0, 0.0)]) == 0
    assert kit.course_bends(_zigzag(10)) == 10
    # A gentle curve (5 degrees every 25 m) is no sharp bend.
    pts = [(0.0, 0.0)]
    h = 0.0
    for _ in range(40):
        h += math.radians(5.0)
        pts.append((pts[-1][0] + 25.0 * math.cos(h), pts[-1][1] + 25.0 * math.sin(h)))
    assert kit.course_bends(pts) == 0


def test_a_twisty_course_gets_time_for_its_bends_and_never_asks_above_a_good_run() -> None:
    rules = kit.rules()
    bend = rules["course_bend"]
    metres = 3333.0
    free = float(bend["free_per_km"]) * metres / 1000.0
    for row in kit.rows():
        plain = kit.course_time(metres, "dirt_bike", "descent", row)
        assert kit.course_time(metres, "dirt_bike", "descent", row, bends=int(free)) == plain
        twisty = kit.course_time(metres, "dirt_bike", "descent", row, bends=26)
        assert twisty > plain
        good = float(rules["course_speed_mps"]["dirt_bike"]["descent"][1])
        good_run = metres / good + (26 - free) * float(bend["cost_s"])
        assert twisty >= good_run
    # The night4 Durango downhill, 3,333 m timed with 26 bends: a rider averaging 10.7
    # m/s passes every row.
    for row in kit.rows():
        assert metres / 10.7 <= kit.course_time(metres, "dirt_bike", "descent", row, bends=26)


# ---- the finish: room to stop ----------------------------------------------------------


class _Ctx:
    def __init__(self, rings: list[list[tuple[float, float]]]) -> None:
        from saearth.generate.story_reach import Blockers

        self.blockers = Blockers((f"b{k}", r) for k, r in enumerate(rings))

    def clear(self, x: float, y: float, clearance: float | None = None) -> bool:
        return bool(self.blockers.clear(x, y, 1.5 if clearance is None else clearance))


def test_a_finish_running_on_into_a_house_moves_back_along_the_course() -> None:
    course = [(float(x), 0.0) for x in range(0, 501, 25)]
    house = [(512.0, -6.0), (524.0, -6.0), (524.0, 6.0), (512.0, 6.0)]
    got = kit.clear_finish(_Ctx([house]), course)
    fx, fy = got[-1]
    assert len(got) < len(course)
    ctx = _Ctx([house])
    assert ctx.clear(fx, fy, kit.FINISH_CLEAR_M)
    for i in range(1, 11):
        assert ctx.clear(fx + 2.0 * i, fy, kit.RUNOUT_CLEAR_M)
    assert got == course[: len(got)]


def test_a_finish_in_the_open_and_a_map_without_footprints_keep_the_course() -> None:
    course = [(float(x), 0.0) for x in range(0, 501, 25)]
    far = [(700.0, 200.0), (720.0, 200.0), (720.0, 220.0), (700.0, 220.0)]
    assert kit.clear_finish(_Ctx([far]), course) == course
    assert kit.clear_finish(_Ctx([]), course) == course


def test_the_finish_never_moves_back_past_its_limit() -> None:
    course = [(float(x), 0.0) for x in range(0, 1001, 25)]
    wall = [(-10.0, -3.0), (1100.0, -3.0), (1100.0, -2.0), (-10.0, -2.0)]  # beside it all
    assert kit.clear_finish(_Ctx([wall]), course) == course


def test_story_generator_version_is_bumped() -> None:
    assert gs.GENERATOR_VERSION >= 11 and st.FINDER_VERSION >= 8
    assert np.isfinite(kit.FINISH_BACK_M)
