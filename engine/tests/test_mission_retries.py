"""Retries, failures and repeats of compiled missions: objective cash is paid once per
pass, a board job never touches the campaign's counters, and a repeatable job cannot
switch gang wars off (handoff question 2, docs/story-continuity.md)."""

from __future__ import annotations

import copy
import json
from typing import Any

from saearth.api import REGISTRY, EngineContext
from saearth.api.economy import WORK_FORMAT, work_path
from saearth.library import Library, Recipe
from saearth.scm import economy as se
from saearth.scm import missions, walk
from saearth.scm import storymissions as sm
from saearth.scm.minimal import build_minimal_scm
from saearth.scm.stock import _segments, parse_missions

PAYING: dict[str, Any] = {
    "id": "mission:paid_run",
    "number": 64,
    "title": "Paid Run",
    "template": "heat",
    "start": {"at": [10, 20]},
    "reward": {"money": 500},
    "objectives": [
        {"type": "collect", "at": [30, 40], "pay": 200, "text": "Get the bag."},
        {"type": "go_to", "at": [50, 60], "wanted": 1, "pay": 150, "text": "Drop one."},
        {
            "type": "destroy",
            "vehicle": {"model": 400, "at": [55, 65]},
            "pay": 75,
            "text": "Wreck it.",
        },
        {
            "type": "ambush",
            "at": [60, 70],
            "enemies": {"model": 102, "count": 2},
            "pay": 25,
            "text": "They followed you.",
        },
        {"type": "lose_wanted", "text": "Lose the cops."},
    ],
}
TAKEOVER = {"type": "take_over_zone", "at": [5, 5], "gang": "ballas", "text": "Take it."}


def _code(doc: dict[str, Any], **kw: Any) -> list[Any]:
    compiled = sm.compile_mission(doc, ground=lambda x, y: 0.0, **kw)
    assert compiled.entry is not None, compiled.problems
    return walk.walk(compiled.entry.block)


def _scores(code: list[Any]) -> list[int]:
    return [i.operands[1].value for i in code if i.opcode == sm.OP_ADD_SCORE]


def test_objective_cash_is_paid_once_with_the_reward() -> None:
    """A failed, wasted or busted attempt after a paying objective pays nothing, so a
    retry cannot pay that objective again: the only cash is at the pass."""
    for repeatable in (False, True):
        code = _code(copy.deepcopy(PAYING), repeatable=repeatable)
        assert _scores(code) == [500 + 200 + 150 + 75 + 25], repeatable
        # The one payment sits on the pass, after the passed tune and before any
        # failure text (the failure paths are emitted after it).
        ops = [i.opcode for i in code]
        pay = ops.index(sm.OP_ADD_SCORE)
        assert ops.index(missions.OP_PLAY_MISSION_PASSED_TUNE) < pay
        failed = [
            k
            for k, i in enumerate(code)
            if i.opcode == missions.OP_PRINT_BIG and i.operands[0].value == missions.STOCK_FAILED
        ]
        assert failed and all(pay < k for k in failed)
    assert sm.objective_pay(PAYING) == 450


def test_passing_shows_the_whole_payment() -> None:
    code = _code(copy.deepcopy(PAYING))
    shown = [i for i in code if i.opcode == missions.OP_PRINT_WITH_NUMBER_BIG]
    assert [i.operands[1].value for i in shown] == [950]


def test_a_mission_is_passed_once_and_its_marker_waits_for_the_flag() -> None:
    """The pass sets the passed flag once; the launcher and the start blip offer the
    mission only while that flag is 0, and nothing else clears it."""
    compiled = sm.compile_mission(copy.deepcopy(PAYING), ground=lambda x, y: 0.0)
    assert compiled.entry is not None
    code = walk.walk(compiled.entry.block)
    flag = missions.passed_global(64)
    sets = [i for i in code if i.opcode == 0x0004 and i.operands[0].value == flag]
    assert [i.operands[1].value for i in sets] == [1]
    script = missions.MissionScript((compiled.entry,))
    data = build_minimal_scm((0.0, 0.0, 10.0), missions=script)
    main = walk.walk(data, _segments(data)[-1][2], parse_missions(data).main_size)
    writes = [i for i in main if i.opcode == 0x0004 and i.operands[0].value == flag]
    assert writes == []  # the main part never resets a passed flag
    tests = [i for i in main if i.opcode == 0x0038 and i.operands[0].value == flag]
    assert tests and all(i.operands[1].value == 0 for i in tests)


def test_a_repeatable_job_cannot_take_over_a_zone() -> None:
    job = {**copy.deepcopy(PAYING), "objectives": [TAKEOVER]}

    def zone(x: float, y: float) -> str:
        return "SZ00001"

    assert sm.compile_mission(job, zone_at=zone).entry is not None
    compiled = sm.compile_mission(job, repeatable=True, zone_at=zone)
    assert compiled.entry is None
    assert "repeatable job cannot take over a zone" in compiled.problems[0]


def test_board_and_campaign_counters_are_separate() -> None:
    """A board job writes no passed flag and no progress; the board's own state lives in
    the economy block, away from the missions block's passed flags."""
    job = {**copy.deepcopy(PAYING), "number": 127}
    entry = sm.compile_mission(job, ground=lambda x, y: 0.0, repeatable=True).entry
    assert entry is not None and entry.progress == 0 and entry.respect == 0
    code = walk.walk(entry.block)
    lo, hi = missions.G_PASSED, missions.G_PASSED + 4 * missions.MAX_OWN_MISSIONS
    written = {
        i.operands[0].value
        for i in code
        if i.opcode == 0x0004 and isinstance(i.operands[0].value, int)
    }
    assert not any(lo <= g < hi for g in written)
    assert sm.OP_PLAYER_MADE_PROGRESS not in {i.opcode for i in code}
    board = {se.G_WORK_DRAW, se.G_WORK_DONE, se.G_WORK_AWAY, se.G_PREVIOUS_JOB}
    assert all(se.G_BLOCK <= g < se.G_BLOCK_END for g in board)
    assert all(not missions.G_BLOCK <= g < missions.G_BLOCK_END for g in board)


def test_takeover_of_a_grove_zone_skips_the_war() -> None:
    """Grove already holds the zone on arrival: straight to the objective's end, with no
    rivals made and no zone strength set on that path."""
    code = _code(
        {**copy.deepcopy(PAYING), "objectives": [TAKEOVER]}, zone_at=lambda x, y: "SZ00001"
    )
    offsets = [i.pos for i in code]
    gotos = [i for i in code if i.opcode == 0x0002]
    # The first GOTO after the first zone strength reads is the skip.
    first_read = next(k for k, i in enumerate(code) if i.opcode == 0x076D)
    skip = next(i for i in gotos if i.pos > code[first_read].pos)
    target = offsets.index(-skip.operands[0].value)
    between = code[code.index(skip) + 1 : target]
    assert any(i.opcode == 0x076C for i in between)  # the war path sets strength
    after = code[target:]
    tail = after[: next(k for k, i in enumerate(after) if i.opcode == missions.OP_PRINT_BIG)]
    assert not {0x009A, 0x076C} & {i.opcode for i in tail}


def call(ctx: EngineContext, function: str, **params: Any) -> Any:
    return REGISTRY.call(ctx, function, params)


def test_money_view_counts_what_the_script_pays(ctx: EngineContext, library: Library) -> None:
    entry = library.create_map(Recipe.from_dict({"name": "Paid town", "center": [41, -77]}))
    job = {**copy.deepcopy(PAYING), "id": "mission:w_heat_1", "number": 127}
    path = work_path(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        json.dumps({"format": WORK_FORMAT, "board": {"at": [1, 2]}, "jobs": [job]}).encode()
    )
    story = {k: v for k, v in copy.deepcopy(PAYING).items() if k not in ("id", "number")}
    call(ctx, "add_mission", map_id=entry.map_id, document=story)
    info = call(ctx, "get_economy", map_id=entry.map_id)
    assert [j["pay"] for j in info["work"]["jobs"]] == [950]
    # The first third's cash includes the objectives, paid at the same passes.
    assert info["story"]["pays"] == 500 and info["story"]["objective_pay"] == 450
    assert info["story"]["first_third_pays"] == 950


def test_money_view_counts_what_the_build_compiled(
    ctx: EngineContext, library: Library, monkeypatch: Any
) -> None:
    """A mission the build left out (a shop errand with no usable door) pays nothing;
    the money view counts what the up-to-date last build made, else says it estimates."""
    from saearth.build import rebuildplan, runner

    entry = library.create_map(Recipe.from_dict({"name": "Paid town", "center": [41, -77]}))
    story = {k: v for k, v in copy.deepcopy(PAYING).items() if k not in ("id", "number")}
    kept = call(ctx, "add_mission", map_id=entry.map_id, document=story)["mission"]["id"]
    call(ctx, "add_mission", map_id=entry.map_id, document={**story, "title": "Left Out"})
    info = call(ctx, "get_economy", map_id=entry.map_id)["story"]
    assert info["missions"] == 2 and info["pays"] == 1000 and info["estimate"]
    assert "estimate" in info["counted_from"]
    build = "00000000000000aa"
    folder = entry.path / "save-index"
    folder.mkdir()
    (folder / f"{build}.json").write_text(
        json.dumps({"format": 1, "missions": {kept: {}}, "houses": [], "zones": {}})
    )
    monkeypatch.setattr(rebuildplan, "save_id", lambda out: build)
    monkeypatch.setattr(runner, "status", lambda e: {"built": True, "current": True})
    info = call(ctx, "get_economy", map_id=entry.map_id)["story"]
    assert info["missions"] == 1 and info["pays"] == 500 and info["objective_pay"] == 450
    assert info["left_out"] == ["Left Out"] and not info["estimate"]
    # Out of date: back to every document, as an estimate.
    monkeypatch.setattr(runner, "status", lambda e: {"built": True, "current": False})
    info = call(ctx, "get_economy", map_id=entry.map_id)["story"]
    assert info["missions"] == 2 and info["estimate"]
