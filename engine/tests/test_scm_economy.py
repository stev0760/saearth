"""Income pickups, the job board and the betting watcher in our main.scm (spike 72)."""

from __future__ import annotations

from pathlib import Path

import pytest

from saearth.build.glue import economy as econglue
from saearth.scm import economy as se
from saearth.scm import houses, layout, lift, missions, walk
from saearth.scm.minimal import build_minimal_scm
from saearth.scm.stock import _segments, parse_missions

START = (0.0, 0.0, 10.0)
TERMINATE = b"\x4e\x00"


def _entry(number: int, eid: str) -> missions.MissionEntry:
    return missions.MissionEntry(id=eid, number=number, block=TERMINATE)


def _main(data: bytes) -> list[walk.Instruction]:
    table = parse_missions(data)
    return walk.walk(data, _segments(data)[-1][2], table.main_size)


def _script() -> tuple[missions.MissionScript, se.EconomyScript]:
    ms = missions.MissionScript(
        (_entry(5, "job.betting"), _entry(126, "work:a"), _entry(127, "work:b"), _entry(64, "m"))
    )
    econ = se.EconomyScript(
        houses=(se.HouseIncome(1, (1.0, 2.0, 3.0), 1000, 1000),),
        district=se.DistrictIncome((4.0, 5.0, 6.0), 5000, 10000),
        work=se.WorkBoard(
            (7.0, 8.0, 9.0), (se.WorkJob(127, "SAEW1"), se.WorkJob(126, "SAEW2")), 52
        ),
        betting_number=5,
        betting_slot=missions.job_slot(5) + missions.SLOT_STATE,
    )
    return ms, econ


def test_the_parts_land_in_the_script() -> None:
    ms, econ = _script()
    data = build_minimal_scm(START, missions=ms, economy=econ)
    code = _main(data)
    ops = [i.opcode for i in code]
    assert any(
        i.opcode == se.OP_SET_VAR_INT and [o.value for o in i.operands] == [se.G_PREVIOUS_JOB, -1]
        for i in code
    )
    assert any(
        i.opcode == se.OP_SET_VAR_INT_TO_VAR_INT
        and [o.value for o in i.operands] == [se.G_PREVIOUS_JOB, se.G_WORK_DRAW]
        for i in code
    )
    # start-up: the district pickup, the board's icon, the machine's script and brains
    assert ops.count(se.OP_CREATE_PROTECTION_PICKUP) == 2  # the district one, a house's
    assert ops.count(se.OP_ALLOCATE_STREAMED_SCRIPT_TO_OBJECT) == 1
    alloc = next(i for i in code if i.opcode == se.OP_ALLOCATE_STREAMED_SCRIPT_TO_OBJECT)
    assert [o.value for o in alloc.operands] == [6, -6, 100, 4.0, -1]
    assert ops.count(se.OP_REGISTER_ATTRACTOR_SCRIPT_BRAIN_FOR_CODE_USE) == 3
    names = [i.operands[0].value for i in code if i.opcode == 0x03A4]
    assert se.THREAD in names
    # the launches: betting and the two work variants, by mission-table index
    order = [e.number for e in ms.ordered()]
    launched = [
        int(str(i.operands[0].value))
        for i in code
        if i.opcode == se.OP_LOAD_AND_LAUNCH_MISSION_INTERNAL
    ]
    assert sorted(launched) == sorted(order.index(n) for n in (5, 126, 127))
    assert se.OP_GET_TERRITORY_UNDER_CONTROL_PERCENTAGE in ops
    assert se.OP_UPDATE_PICKUP_MONEY_PER_DAY in ops
    assert se.OP_GENERATE_RANDOM_INT_IN_RANGE in ops
    # the betting request is answered and cleared
    req = [i for i in code if i.opcode == 0x0004 and i.operands[0].value == se.BETTING_REQUEST]
    assert [i.operands[1].value for i in req] == [-1, -1]
    # the income pickup is made only once its house is owned
    owned = houses.house_globals(1)[2]
    assert any(
        i.opcode == 0x0038 and i.operands[0].value == owned and i.operands[1].value == 1
        for i in code
    )


def test_without_an_economy_the_script_is_unchanged() -> None:
    ms, _ = _script()
    assert build_minimal_scm(START, missions=ms) == build_minimal_scm(
        START, missions=ms, economy=None
    )


def test_checks() -> None:
    ms, econ = _script()
    with pytest.raises(ValueError, match="mission groundwork"):
        build_minimal_scm(START, economy=econ)
    short = missions.MissionScript((_entry(5, "job.betting"),))
    with pytest.raises(ValueError, match="not in the table"):
        build_minimal_scm(START, missions=short, economy=econ)
    bad = se.EconomyScript(houses=(se.HouseIncome(0, (0.0, 0.0, 0.0), 70000, 70000),))
    with pytest.raises(ValueError, match="income"):
        bad.validate()
    # our block overlaps no other owner's globals
    layout.check(
        list(layout.BASE_RESERVATIONS) + ms.reservations() + econ.reservations(),
        layout.GLOBAL_SPACE,
    )
    # and lies on no global of a stock script we start or plan to (CARMOD1 included)
    assert not layout.stock_conflicts(econ.reservations())


def test_glue_builds_income_from_the_house_script() -> None:
    hs = houses.HouseScript(
        (
            houses.ScriptHouse("a", (0.0, 0.0, 0.0), 2.0, (1.0, 1.0, 1.0), 0, owned=True),
            houses.ScriptHouse("b", (50.0, 0.0, 0.0), 2.0, (51.0, 1.0, 1.0), 25000),
            houses.ScriptHouse("c", (90.0, 0.0, 0.0), 2.0, (91.0, 1.0, 1.0), 60000),
        )
    )
    ms, econ, notes = econglue.economy_parts("income", None, hs, START)
    assert ms is None and econ is not None
    assert [(h.index, h.per_day) for h in econ.houses] == [(1, 1000), (2, 2400)]
    assert econ.district is not None and econ.district.at == (1.0, 1.0, 1.0)
    assert econ.district.full_per_day == 6250  # a quarter of the cheapest (25,000)
    assert any("income from 2 houses" in n for n in notes)
    # nothing asked: nothing made
    assert econglue.economy_parts("taxi", None, hs, START)[1] is None


def test_betting_lifts_from_the_users_script(sa_install: Path) -> None:
    data = (sa_install / "data" / "script" / "main.scm").read_bytes()
    try:
        lift.verify_script(data)
    except lift.LiftError:
        pytest.skip("the install's main.scm is not the 1.0 US script")
    entry = lift.lift_job(data, lift.JOBS["betting"])
    assert entry.trigger is None and entry.number == missions.JOB_NUMBERS["betting"]
    ms = missions.MissionScript((entry,))
    ms, econ, _ = econglue.economy_parts("betting", ms, None, START, betting_doors=1)
    assert econ is not None and econ.betting_number == entry.number
    slot = missions.job_slot(entry.number) + missions.SLOT_STATE
    assert econ.betting_slot == slot  # the block's language (stock 616) lives there
    built = build_minimal_scm(START, missions=ms, economy=econ)
    table = parse_missions(built)
    start, end = table.block(0)
    walk.check_targets(walk.walk(built, start, end), start)


def _launch_windows(data: bytes) -> list[list[walk.Instruction]]:
    """For each mission launch in the main part: the instructions from the last check
    that no mission runs up to the launch."""
    code = _main(data)
    flag = missions.MISSION_FLAG
    out = []
    for k, i in enumerate(code):
        if i.opcode != 0x0417:
            continue
        c = max(
            j
            for j in range(k)
            if code[j].opcode == 0x0038
            and code[j].operands[0].value == flag
            and code[j].operands[1].value == 0
        )
        out.append(code[c:k])
    return out


def test_a_launcher_is_on_a_mission_before_it_waits() -> None:
    """Every launcher sets the mission flag before the frame it waits ahead of the
    launch, so no other launcher (the board, the story markers, the vehicle jobs) starts
    a second mission in that frame."""
    from saearth.scm import storymissions as sm
    from test_scm_missions import _synthetic_job

    story = sm.compile_mission(
        {
            "id": "mission:m",
            "number": 64,
            "title": "One Block",
            "start": {"at": [8, 9]},
            "objectives": [{"type": "deliver", "at": [100, 100], "text": "Go."}],
            "reward": {"money": 400},
        }
    ).entry
    assert story is not None
    ms, econ = _script()
    scripts = [
        missions.MissionScript((*ms.entries[:3], story)),
        missions.MissionScript((*ms.entries[:3], _synthetic_job())),
    ]
    seen = 0
    for script in scripts:
        for window in _launch_windows(build_minimal_scm(START, missions=script, economy=econ)):
            seen += 1
            on = [
                j
                for j, i in enumerate(window)
                if i.opcode == 0x0004
                and i.operands[0].value == missions.MISSION_FLAG
                and i.operands[1].value == 1
            ]
            waits = [j for j, i in enumerate(window) if i.opcode == 0x0001]
            assert on, [i.opcode for i in window]
            assert not waits or min(waits) > min(on), [i.opcode for i in window]
    # Per script: the board's two jobs, betting, and the story marker or the vehicle job.
    assert seen == 8


def test_the_board_counts_jobs_finished_not_started() -> None:
    """G_WORK_DONE goes up when a board job is passed (its pass path), never when one is
    drawn at the board, and a story mission leaves it alone."""
    from saearth.scm import storymissions as sm

    def adds(code: list[walk.Instruction]) -> int:
        return sum(1 for i in code if i.opcode == 0x0008 and i.operands[0].value == se.G_WORK_DONE)

    ms, econ = _script()
    assert adds(_main(build_minimal_scm(START, missions=ms, economy=econ))) == 0
    job = {
        "id": "mission:w_run",
        "number": 127,
        "title": "Run",
        "start": {"at": [8, 9]},
        "objectives": [{"type": "deliver", "at": [100, 100], "text": "Go."}],
        "reward": {"money": 400},
    }
    passed = sm.compile_mission(job, repeatable=True).entry
    story = sm.compile_mission(job).entry
    assert passed is not None and story is not None
    code = walk.walk(passed.block)
    assert adds(code) == 1 and adds(walk.walk(story.block)) == 0
    # After the pay, before the failure path.
    ops = [i.opcode for i in code]
    done = se.G_WORK_DONE
    at = next(k for k, i in enumerate(code) if i.opcode == 0x0008 and i.operands[0].value == done)
    assert ops.index(0x0109) < at
