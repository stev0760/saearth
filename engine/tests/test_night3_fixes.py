"""Fixes from the night3 in-game validation (2026-12-27): the launcher holds the start
markers after a mission or a respawn (C1, W2), a swimmer can board the mission boat with
the enter-vehicle button (B1), the lap counter shows the number of laps apart from the
clock (R1), no walkers in the woods during a crew mission (C2), a run of bags shows how
many are left, and a burn gives the game its own fire generations limit back. Invented
data; nothing here was run in the game."""

from __future__ import annotations

import copy
import math
from typing import Any

import pytest

from saearth.generate import story as gs
from saearth.scm import missions as m
from saearth.scm import storymissions as sm
from saearth.scm import walk
from saearth.scm.minimal import build_minimal_scm
from saearth.scm.stock import _segments, parse_missions
from test_story_generator import inputs
from test_story_water import river_doc
from test_story_woodland import build

GOSUB = 0x0050
LOCATE_ANY_2D = 0x00EC
LOCATE_ON_FOOT_3D = 0x00FF
CAN_START = 0x03EE
LAUNCH = 0x0417
DISPLAY_COUNTER = 0x04F7
DISPLAY_TIMER = 0x03C3
CLEAR_COUNTER = 0x0151


def _code(doc: dict[str, Any]) -> list[walk.Instruction]:
    c = sm.compile_mission(doc, ground=lambda x, y: 5.0)
    assert c.entry is not None, c.problems
    code = walk.walk(c.entry.block)
    assert walk.check_targets(code, 0) == []
    return code


def _cleanup_start(code: list[walk.Instruction]) -> int:
    """The target of the shell's last GOSUB: pass, fail, wasted and busted all end there."""
    gosubs = [i for i in code[:8] if i.opcode == GOSUB]
    return abs(gosubs[-1].targets()[0][1])


def _cleanup(code: list[walk.Instruction]) -> list[walk.Instruction]:
    start = _cleanup_start(code)
    return [i for i in code if i.pos >= start]


def _body(code: list[walk.Instruction]) -> list[walk.Instruction]:
    start = _cleanup_start(code)
    return [i for i in code if i.pos < start]


# ---- C1 + W2: the launcher holds the markers -------------------------------------------

MARK = (10.0, 20.0, 5.0)


def _story_doc(mid: str, number: int, after: list[str]) -> dict[str, Any]:
    return {
        "id": mid,
        "number": number,
        "title": f"Job {number}",
        "template": "delivery",
        "start": {"at": [MARK[0], MARK[1]]},
        "unlocks_after": after,
        "time_limit_s": 0,
        "reward": {"money": 100},
        "fail": [],
        "objectives": [{"type": "deliver", "at": [MARK[0], MARK[1]], "text": "Back here."}],
    }


class Launcher:
    """A small stepper for the launcher thread of our main.scm: the commands it uses,
    against a pretend player. One ``frame`` runs the thread to its next WAIT and moves
    the game clock (and the thread's TIMERA) by that wait."""

    def __init__(self, data: bytes) -> None:
        table = parse_missions(data)
        code = walk.walk(data, _segments(data)[-1][2], table.main_size)
        self.at = {i.pos: i for i in code}
        self.order = [i.pos for i in code]
        start = next(
            i for i in code if i.opcode == m.OP_SCRIPT_NAME and i.operands[0].value == "SAEJOBS"
        )
        self.pc = start.pos
        self.g: dict[int, Any] = {m.MISSION_FLAG: 0, m.G_CURRENT: -1}
        self.loc: dict[int, Any] = {}
        self.pos = (500.0, 500.0, 5.0)
        self.playing = True
        self.can_start = True
        self.launched: list[int] = []

    def _next(self, pos: int) -> int:
        k = self.order.index(pos) + 1
        return self.order[k] if k < len(self.order) else -1

    def _val(self, op: walk.Operand) -> Any:
        if op.tag == 0x02:
            return self.g.get(int(op.value), 0)  # type: ignore[arg-type]
        if op.tag == 0x03:
            return self.loc.get(int(op.value), 0)  # type: ignore[arg-type]
        return op.value

    def _cond(self, i: walk.Instruction) -> bool:
        o = i.operands
        if i.opcode == 0x0038 or i.opcode == 0x0039:
            r = self._val(o[0]) == o[1].value
        elif i.opcode == 0x0019:
            r = self._val(o[0]) > o[1].value
        elif i.opcode == m.OP_IS_PLAYER_PLAYING:
            r = self.playing
        elif i.opcode == CAN_START:
            r = self.can_start and self.playing
        elif i.opcode == m.OP_IS_CHAR_IN_ANY_CAR:
            r = False
        elif i.opcode == LOCATE_ANY_2D:
            x, y, rx, ry = (float(v.value) for v in o[1:5])  # type: ignore[arg-type]
            r = abs(self.pos[0] - x) <= rx and abs(self.pos[1] - y) <= ry
        elif i.opcode == LOCATE_ON_FOOT_3D:
            x, y, z, rx, ry, rz = (float(v.value) for v in o[1:7])  # type: ignore[arg-type]
            p = self.pos
            r = abs(p[0] - x) <= rx and abs(p[1] - y) <= ry and abs(p[2] - z) <= rz
        else:
            raise AssertionError(f"condition {i.opcode:04X} not in the stepper")
        return bool(r) != i.negated

    def frame(self) -> None:
        for _ in range(100_000):
            i = self.at[self.pc]
            o = i.operands
            nxt = self._next(self.pc)
            if i.opcode == m.OP_WAIT:
                ms = max(int(o[0].value), 1)  # type: ignore[arg-type]
                self.loc[32] = self.loc.get(32, 0) + ms
                self.pc = nxt
                return
            if i.opcode == m.OP_IF:
                n = int(o[0].value)  # type: ignore[arg-type]
                count, any_of = (
                    (1, False) if n == 0 else (n + 1, False) if n < 20 else (n - 19, True)
                )
                results, p = [], nxt
                for _ in range(count):
                    results.append(self._cond(self.at[p]))
                    p = self._next(p)
                self.cond = any(results) if any_of else all(results)
                self.pc = p
                continue
            if i.opcode == m.OP_GOTO_IF_FALSE:
                self.pc = int(o[0].value) if not self.cond else nxt  # type: ignore[arg-type]
                continue
            if i.opcode == m.OP_GOTO:
                self.pc = int(o[0].value)  # type: ignore[arg-type]
                continue
            if i.opcode == m.OP_SET_VAR_INT:
                self.g[int(o[0].value)] = o[1].value  # type: ignore[arg-type]
            elif i.opcode == m.OP_SET_LVAR_INT:
                self.loc[int(o[0].value)] = o[1].value  # type: ignore[arg-type]
            elif i.opcode == m.OP_ADD_VAL_TO_INT_VAR:
                k = int(o[0].value)  # type: ignore[arg-type]
                self.g[k] = self.g.get(k, 0) + o[1].value
            elif i.opcode == LAUNCH:
                self.launched.append(self.g[m.G_CURRENT])
            elif i.opcode in (
                m.OP_SCRIPT_NAME,
                m.OP_GET_CONTROLLER_MODE,
                m.OP_ADD_SPRITE_BLIP_FOR_CONTACT_POINT,
                m.OP_REMOVE_BLIP,
                m.OP_PRINT_BIG,
                m.OP_PRINT_HELP,
                m.OP_CLEAR_THIS_PRINT,
            ):
                pass
            else:
                raise AssertionError(f"command {i.opcode:04X} not in the stepper")
            self.pc = nxt
        raise AssertionError("the launcher never waited")

    def run(self, ms: int) -> None:
        for _ in range(ms // m.LAUNCHER_WAIT_MS + 1):
            self.frame()

    def end_mission(self, number: int, passed: bool = True) -> None:
        """What a mission's own code does at its end: the passed flag, then the cleanup."""
        if passed:
            self.g[m.passed_global(number)] = 1
        self.g[m.MISSION_FLAG] = 0
        self.g[m.G_CURRENT] = -1


@pytest.fixture
def two_jobs() -> Launcher:
    """Two missions of one contact on one marker, the second after the first."""
    a = sm.compile_mission(_story_doc("mission:a", 64, []), ground=lambda x, y: MARK[2])
    b = sm.compile_mission(
        _story_doc("mission:b", 65, ["mission:a"]),
        ground=lambda x, y: MARK[2],
        numbers={"mission:a": 64},
    )
    assert a.entry is not None and b.entry is not None
    script = m.MissionScript((a.entry, b.entry))
    script.validate()
    return Launcher(build_minimal_scm((0.0, 0.0, 10.0), missions=script))


def _start_first(lj: Launcher) -> None:
    lj.run(m.MARKER_QUIET_MS + 500)
    lj.pos = MARK
    lj.run(300)
    assert lj.launched == [64]
    lj.g[m.MISSION_FLAG] = 1  # the mission sets it (and keeps it) while it runs


def test_a_marker_launches_when_walked_onto(two_jobs: Launcher) -> None:
    lj = two_jobs
    lj.run(m.MARKER_QUIET_MS + 500)
    assert lj.launched == []
    lj.pos = MARK
    lj.run(300)
    assert lj.launched == [64]


def test_a_new_game_on_a_marker_needs_a_step_off(two_jobs: Launcher) -> None:
    lj = two_jobs
    lj.pos = MARK
    lj.run(m.MARKER_QUIET_MS * 3)
    assert lj.launched == []
    lj.pos = (MARK[0] + 1.5 + m.MARKER_LEAVE_M + 0.5, MARK[1], MARK[2])
    lj.run(300)
    lj.pos = MARK
    lj.run(300)
    assert lj.launched == [64]


def test_a_mission_ending_on_the_marker_does_not_start_the_next(two_jobs: Launcher) -> None:
    """C1: the delivery ends on the contact's own marker; his next mission waits until
    the player has stepped off it, and never comes over the pass screen."""
    lj = two_jobs
    _start_first(lj)
    lj.run(20_000)  # the mission runs, the player ends it on the marker
    lj.end_mission(64)
    lj.run(m.MARKER_QUIET_MS * 4)
    assert lj.launched == [64]
    # Off the marker but not by the margin: still held.
    lj.pos = (MARK[0] + 1.5 + m.MARKER_LEAVE_M - 0.5, MARK[1], MARK[2])
    lj.run(1000)
    lj.pos = MARK
    lj.run(1000)
    assert lj.launched == [64]
    lj.pos = (MARK[0], MARK[1] + 1.5 + m.MARKER_LEAVE_M + 0.5, MARK[2])
    lj.run(300)
    lj.pos = MARK
    lj.run(300)
    assert lj.launched == [64, 65]


def test_no_launch_during_the_pass_screen_even_off_and_back(two_jobs: Launcher) -> None:
    lj = two_jobs
    _start_first(lj)
    lj.run(5000)
    lj.end_mission(64)
    lj.pos = (MARK[0] + 20.0, MARK[1], MARK[2])
    lj.run(500)
    lj.pos = MARK
    lj.run(m.MARKER_QUIET_MS - 1500)
    assert lj.launched == [64]
    # Still on the marker once the quiet time is over: held until he steps off.
    lj.run(5000)
    assert lj.launched == [64]


def test_a_respawn_on_the_marker_does_not_restart_the_mission(two_jobs: Launcher) -> None:
    """W2: busted (or wasted) during the mission, put back on its contact's marker."""
    lj = two_jobs
    _start_first(lj)
    lj.run(3000)
    lj.playing = False  # the busted sequence
    lj.end_mission(64, passed=False)
    lj.run(4000)
    lj.pos = MARK  # the respawn point is the marker
    lj.playing = True
    lj.run(m.MARKER_QUIET_MS * 3)
    assert lj.launched == [64]
    lj.pos = (MARK[0] - 10.0, MARK[1], MARK[2])
    lj.run(300)
    lj.pos = MARK
    lj.run(300)
    assert lj.launched == [64, 64]


def test_a_respawn_in_free_roam_holds_too(two_jobs: Launcher) -> None:
    lj = two_jobs
    lj.run(m.MARKER_QUIET_MS + 500)
    lj.playing = False
    lj.run(2000)
    lj.pos = MARK
    lj.playing = True
    lj.run(m.MARKER_QUIET_MS * 2)
    assert lj.launched == []


def test_no_launch_while_the_player_cannot_start_a_mission(two_jobs: Launcher) -> None:
    lj = two_jobs
    lj.run(m.MARKER_QUIET_MS + 500)
    lj.can_start = False
    lj.pos = MARK
    lj.run(2000)
    assert lj.launched == []
    lj.can_start = True
    lj.run(300)
    assert lj.launched == [64]


# ---- B1: boarding the boat from the water ----------------------------------------------


@pytest.fixture(scope="module")
def water_story() -> gs.StoryResult:
    return gs.generate_story(inputs(terrain=river_doc()), "long")


def _warps(code: list[walk.Instruction]) -> list[int]:
    return [k for k, i in enumerate(code) if i.opcode == sm.OP_WARP_CHAR_INTO_CAR]


def _gated(code: list[walk.Instruction], k: int) -> None:
    """The warp at ``k`` comes only after the swim test, the near box and a button."""
    before = code[max(0, k - 40) : k]
    assert any(i.opcode == sm.OP_IS_CHAR_SWIMMING and not i.negated for i in before)
    near = [i for i in before if i.opcode == sm.OP_LOCATE_CHAR_ANY_MEANS_CAR_2D]
    assert near and near[-1].operands[2].value == sm.BOARD_M <= 8.0
    buttons = {i.operands[1].value for i in before if i.opcode == sm.OP_IS_BUTTON_PRESSED}
    assert sm.BUTTON_ENTER_EXIT in buttons
    # On the release, never on the press: the warp follows "armed == 1" (set by a press
    # by the boat), and the press path sets it and jumps past the warp.
    test, armed_is, jump, disarm = code[k - 4 : k]
    assert test.opcode == m.OP_IF and armed_is.opcode == sm.OP_IS_INT_LVAR_EQUAL_TO_NUMBER
    assert armed_is.operands[1].value == 1 and jump.opcode == m.OP_GOTO_IF_FALSE
    armed = armed_is.operands[0].value
    assert disarm.opcode == m.OP_SET_LVAR_INT and disarm.operands[0].value == armed
    assert disarm.operands[1].value == 0
    arm = [
        j for j in range(max(0, k - 40), k - 4)
        if code[j].opcode == m.OP_SET_LVAR_INT
        and code[j].operands[0].value == armed and code[j].operands[1].value == 1
    ]  # fmt: skip
    assert len(arm) == 1 and code[arm[0] + 1].opcode == m.OP_GOTO
    assert abs(code[arm[0] + 1].operands[0].value) > code[k].pos  # type: ignore[arg-type]
    # The button tests' "not pressed" way lands on the release test.
    released = [
        i for i in before if i.opcode == m.OP_GOTO_IF_FALSE and abs(i.targets()[0][1]) == test.pos
    ]
    assert released


@pytest.mark.parametrize("template", ["boat_race", "boat_run"])
def test_both_boat_templates_board_from_the_water(
    water_story: gs.StoryResult, template: str
) -> None:
    doc = next(d for d in water_story.missions.values() if d["template"] == template)
    numbers = {k: int(d["number"]) for k, d in water_story.missions.items()}
    c = sm.compile_mission(doc, ground=lambda x, y: 5.0, numbers=numbers)
    assert c.entry is not None, c.problems
    code = walk.walk(c.entry.block)
    warps = _warps(code)
    # Before he first boards, and while he is off it (the boat is kept: leave_s).
    assert len(warps) >= 2
    for k in warps:
        _gated(code, k)
    assert sm.BOARD_HELP in c.text and "~" not in c.text[sm.BOARD_HELP]
    helps = [
        i for i in code if i.opcode == m.OP_PRINT_HELP and i.operands[0].value == sm.BOARD_HELP
    ]
    assert helps


def test_no_warp_for_a_land_vehicle() -> None:
    doc = build("hunted", 0)
    assert isinstance(doc, dict)
    bike = {
        "type": "get_vehicle",
        "vehicle": {"model": 468, "at": [100.0, 100.0]},
        "text": "Get on the bike.",
    }
    doc["objectives"].insert(0, bike)
    for p in doc.get("props", ()):
        p["objective"] = int(p.get("objective", 1)) + 1
    assert _warps(_code(doc)) == []


# ---- R1: laps and the clock ------------------------------------------------------------


def _lap_doc(laps: int) -> dict[str, Any]:
    return {
        "id": "mission:laps",
        "number": 70,
        "title": "Laps",
        "template": "field_rally",
        "start": {"at": [0.0, 0.0]},
        "time_limit_s": 0,
        "reward": {"money": 100},
        "fail": [],
        "objectives": [
            {
                "type": "course",
                "points": [[100.0, 0.0], [100.0, 100.0], [0.0, 100.0], [0.0, 10.0]],
                "radius": 10,
                "in_vehicle": True,
                "seconds": 200,
                "laps": laps,
                "text": "Two laps of the field. Hit every checkpoint before the clock runs out.",
            }
        ],
    }


def test_the_lap_counter_shows_the_number_of_laps_apart_from_the_clock() -> None:
    doc = _lap_doc(2)
    c = sm.compile_mission(doc, ground=lambda x, y: 5.0)
    assert c.entry is not None
    code = walk.walk(c.entry.block)
    timers = [i for i in code if i.opcode == DISPLAY_TIMER]
    counters = [i for i in code if i.opcode == DISPLAY_COUNTER]
    assert len(timers) == 1 and timers[0].operands[2].value == m.STOCK_TIME
    # The lap on line 1, the number of laps on line 2, each on its own counter global,
    # neither the clock's.
    assert [i.operands[2].value for i in counters] == [1, 2]
    globals_ = [i.operands[0].value for i in counters]
    assert globals_ == [m.G_ONSCREEN_COUNTERS, m.G_ONSCREEN_COUNTERS + 4]
    assert m.G_ONSCREEN_TIMER not in globals_
    labels = [c.text[str(i.operands[3].value)] for i in counters]
    assert labels == ["LAP", "TOTAL LAPS"]
    total = [
        i for i in code
        if i.opcode == m.OP_SET_VAR_INT and i.operands[0].value == m.G_ONSCREEN_COUNTERS + 4
    ]  # fmt: skip
    assert [i.operands[1].value for i in total] == [2]
    cleared = [i.operands[0].value for i in _body(code) if i.opcode == CLEAR_COUNTER]
    assert cleared == globals_
    # Every way out clears every counter (the shared cleanup).
    tail = [i.operands[0].value for i in _cleanup(code) if i.opcode == CLEAR_COUNTER]
    assert set(globals_) <= set(tail)


def test_one_lap_shows_no_lap_counter() -> None:
    code = _code(_lap_doc(1))
    assert not [i for i in code if i.opcode == DISPLAY_COUNTER]


# ---- C2: no walkers in the woods ---------------------------------------------------------


def _density(code: list[walk.Instruction]) -> list[tuple[int, float]]:
    return [
        (i.pos, float(i.operands[0].value))  # type: ignore[arg-type]
        for i in code
        if i.opcode == sm.OP_SET_PED_DENSITY_MULTIPLIER
    ]


def _objective_starts(code: list[walk.Instruction], doc: dict[str, Any]) -> list[int]:
    """Position of each objective's line print (PRINT_NOW of its text key)."""
    keys = [sm.text_key(int(doc["number"]), k) for k in range(1, len(doc["objectives"]) + 1)]
    return [
        next(i.pos for i in code if i.opcode == sm.OP_PRINT_NOW and i.operands[0].value == key)
        for key in keys
    ]


@pytest.mark.parametrize("what", ["hunted", "camp_raid", "manhunt"])
def test_woods_crew_missions_keep_walkers_away(what: str) -> None:
    doc = build(what, 5)
    assert isinstance(doc, dict), doc
    code = _code(doc)
    body = _body(code)
    kinds = [ob["type"] for ob in doc["objectives"]]
    starts = _objective_starts(code, doc)
    sets = _density(body)
    assert sets, "no walkers' density set"
    # Off after the drive out (the first go_to), before the next objective's line.
    first_off = next(p for p, v in sets if v == 0.0)
    assert kinds[0] == "go_to" and first_off < starts[1] and first_off > starts[0]
    # Back on only for a deliver to the contact; else the cleanup does it.
    back = [p for p, v in sets if v == 1.0]
    home = [
        k for k, ob in enumerate(doc["objectives"])
        if ob["type"] == "deliver"
        and math.dist(ob["at"][:2], doc["start"]["at"][:2]) <= sm.BACK_TO_START_M
    ]  # fmt: skip
    if home:
        assert len(back) == 1 and starts[home[0] - 1] < back[0] < starts[home[0]]
    else:
        assert back == []
    # Every way out (pass, fail, wasted, busted) sets it back.
    assert (0, 1.0) in [(0, v) for _, v in _density(_cleanup(code))]
    # Traffic stays.
    assert sm.OP_SET_CAR_DENSITY_MULTIPLIER not in {i.opcode for i in body}


def test_camp_raid_gives_the_walkers_back_for_the_drive_home() -> None:
    doc = build("camp_raid", 5)
    assert isinstance(doc, dict)
    assert doc["objectives"][-1]["type"] == "deliver"
    span = sm._woods_span(doc)
    assert span == frozenset(range(2, len(doc["objectives"])))


def test_dead_drops_without_a_crew_keeps_the_walkers() -> None:
    doc = build("dead_drops", 5)
    assert isinstance(doc, dict)
    assert sm._woods_span(doc) == frozenset()
    assert _density(_code(doc)) == []


def test_a_vehicle_course_in_the_woods_does_not_bring_walkers_back() -> None:
    doc = build("hunted", 0)
    assert isinstance(doc, dict)
    course = {
        "type": "course",
        "points": [[100.0, 100.0], [200.0, 100.0]],
        "radius": 8,
        "in_vehicle": True,
        "text": "Ride out.",
    }
    doc["objectives"].insert(2, course)
    code = _body(_code(doc))
    assert [v for _, v in _density(code)] == [0.0, 0.0]


# ---- dead drops: bags left -------------------------------------------------------------


def test_dead_drops_count_the_bags_left() -> None:
    doc = build("dead_drops", 5)
    assert isinstance(doc, dict)
    bags = [k for k, ob in enumerate(doc["objectives"], start=1) if ob["type"] == "collect"]
    assert len(bags) >= 2
    c = sm.compile_mission(doc, ground=lambda x, y: 5.0)
    assert c.entry is not None
    code = walk.walk(c.entry.block)
    counters = [i for i in code if i.opcode == DISPLAY_COUNTER]
    assert len(counters) == 1
    assert c.text[str(counters[0].operands[3].value)] == "BAGS LEFT"
    g = m.G_ONSCREEN_COUNTERS
    sets = [i for i in code if i.opcode == m.OP_SET_VAR_INT and i.operands[0].value == g]
    assert [i.operands[1].value for i in sets] == [len(bags)]
    subs = [i for i in code if i.opcode == sm.OP_SUB_VAL_FROM_INT_VAR and i.operands[0].value == g]
    assert len(subs) == len(bags)
    assert [i.operands[0].value for i in _body(code) if i.opcode == CLEAR_COUNTER] == [g]
    # The counter goes up with the first bag's line and down after the last bag.
    starts = _objective_starts(code, doc)
    assert starts[bags[0] - 1] < counters[0].pos < starts[bags[0]]


def test_a_single_collect_shows_no_counter_and_count_text_is_checked() -> None:
    doc = build("camp_raid", 5)
    assert isinstance(doc, dict)
    assert sm._collect_runs(doc) == {}
    assert not [i for i in _code(doc) if i.opcode == DISPLAY_COUNTER]
    other = copy.deepcopy(doc)
    k = next(j for j, ob in enumerate(other["objectives"]) if ob["type"] == "collect")
    other["objectives"].insert(k + 1, copy.deepcopy(other["objectives"][k]))
    other["objectives"][k]["count_text"] = "CRATES LEFT"
    for p in other.get("props", ()):
        if int(p.get("objective", 1)) > k + 1:
            p["objective"] = int(p["objective"]) + 1
    c = sm.compile_mission(other, ground=lambda x, y: 5.0)
    assert c.entry is not None, c.problems
    assert "CRATES LEFT" in c.text.values()
    other["objectives"][k]["count_text"] = "~r~bad"
    assert any("count_text" in p for p in sm.validate_mission(other, check_refs=False))


# ---- field burn: the game's fire generations back --------------------------------------


def test_a_burn_restores_the_stock_fire_generations_on_every_way_out() -> None:
    doc = {
        "id": "mission:burn",
        "number": 71,
        "title": "Burn",
        "template": "field_burn",
        "start": {"at": [0.0, 0.0]},
        "time_limit_s": 0,
        "reward": {"money": 100},
        "fail": [],
        "objectives": [
            {"type": "go_to", "at": [100.0, 100.0], "text": "Go."},
            {
                "type": "burn",
                "targets_at": [[150.0, 150.0], [170.0, 150.0]],
                "ammo": 5,
                "text": "Burn it.",
            },
        ],
    }
    code = _code(doc)
    body = [i for i in _body(code) if i.opcode == sm.OP_SET_MAX_FIRE_GENERATIONS]
    tail = [i for i in _cleanup(code) if i.opcode == sm.OP_SET_MAX_FIRE_GENERATIONS]
    assert [i.operands[0].value for i in body] == [sm.MAX_FIRE_GENERATIONS]
    assert [i.operands[0].value for i in tail] == [999_999]


def test_no_fire_generations_without_a_burn() -> None:
    doc = build("hunted", 0)
    assert isinstance(doc, dict)
    assert sm.OP_SET_MAX_FIRE_GENERATIONS not in {i.opcode for i in _code(doc)}
