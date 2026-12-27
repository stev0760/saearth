"""The gym machine guard (``saearth.scm.brains``, the ``SAEMACH`` thread of
``saearth.scm.minimal``) and the gym dates a new game starts with. Synthetic scripts for
the writer; the stock facts the guard rests on are read from the user's files and need
``SAEARTH_SA_INSTALL`` (skipped without it)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from saearth.build.glue import brains as brainsglue
from saearth.scm import brains as sb
from saearth.scm import layout, lift, missions, reader, walk
from saearth.scm.minimal import (
    GYM_GUARD_THREAD,
    GYM_GUARD_TICK_MS,
    StockTables,
    build_minimal_scm,
)
from saearth.scm.stock import StockHeader, _segments, parse_missions

START = (0.0, 0.0, 10.0)
GLOBAL, LOCAL = 0x02, 0x03

SET_VAR_INT = 0x0004
SET_VAR_FLOAT = 0x0005
GOTO = 0x0002
WAIT = 0x0001
IF = 0x00D6
GOTO_IF_FALSE = 0x004D
TERMINATE_THIS_SCRIPT = 0x004E
START_NEW_SCRIPT = 0x004F
IS_PLAYER_PLAYING = 0x0256
SCRIPT_NAME = 0x03A4
CLEAR_ONSCREEN_COUNTER = 0x0151
DELETE_MENU = 0x08DA
CLEAR_HELP = 0x03E6
SET_PLAYER_CONTROL = 0x01B4
SET_CHAR_COLLISION = 0x0619
RESTORE_CAMERA_JUMPCUT = 0x02EB
TERMINATE_ALL_SCRIPTS_WITH_THIS_NAME = 0x0459
GET_CHAR_AREA_VISIBLE = 0x09E8
GET_CHAR_ANIM_CURRENT_TIME = 0x0613
IS_CHAR_DEAD = 0x0118
IS_FLOAT_VAR_GREATER_THAN_NUMBER = 0x0020
GET_CURRENT_DATE = 0x0835
GOSUB = 0x0050

# A made-up header with the names the table looks for (names are interop facts).
SCRIPTS = ("NONE0", "VENDING_MACHINE", "GYMBIKE", "GYMBENCH", "GYMTREAD", "GYMDUMB")
MODELS = ("", "VENDMACH", "GYM_BIKE", "GYM_BENCH1", "GYM_TREADMILL", "GYM_MAT1")
HEADER = StockHeader(MODELS, tuple((n, 100) for n in SCRIPTS), 100, 43800)
STOCK = StockTables(HEADER.model_names, HEADER.streamed)


def _table(defined: set[str]) -> sb.BrainTable:
    table, _ = brainsglue.resolve_brains(brainsglue.load_brain_table(), HEADER, defined)
    assert table is not None
    return table


ALL_GYM = _table({"vendmach", "gym_bike", "gym_bench1", "gym_treadmill", "gym_mat1"})


def _main(data: bytes) -> list[walk.Instruction]:
    return walk.walk(data, _segments(data)[-1][2], parse_missions(data).main_size)


def _guard(code: Sequence[walk.Instruction]) -> list[walk.Instruction]:
    """The guard thread: from its SCRIPT_NAME to the next SCRIPT_NAME (or the end)."""
    start = next(
        k
        for k, ins in enumerate(code)
        if ins.opcode == SCRIPT_NAME and ins.operands[0].value == GYM_GUARD_THREAD
    )
    end = next((k for k in range(start + 1, len(code)) if code[k].opcode == SCRIPT_NAME), len(code))
    return list(code[start:end])


def _globals(code: Sequence[walk.Instruction], opcode: int) -> list[int]:
    return [
        int(ins.operands[0].value)  # type: ignore[arg-type]
        for ins in code
        if ins.opcode == opcode and ins.operands[0].tag == GLOBAL
    ]


def test_every_gym_machine_is_described() -> None:
    assert {m.script for m in sb.GYM_MACHINES} == {"GYMBIKE", "GYMBENCH", "GYMTREAD", "GYMDUMB"}
    for m in sb.GYM_MACHINES:
        assert 1 <= len(m.thread) <= 7
        assert sb.GYM_IN_USE[0] in m.flags
        # Everything the guard names lies in the machine's own stock globals, which the
        # brain table reserves while the machine is registered.
        spans = sb.STOCK_BRAIN_GLOBALS[m.script]
        for g in (*m.counters, m.menu, *m.flags):
            assert any(a <= g < b for a, b in spans), (m.script, g)
    tread = next(m for m in sb.GYM_MACHINES if m.script == "GYMTREAD")
    assert sb.GYM_IN_USE[1] in tread.flags


def test_the_guard_thread_runs_with_the_gym_brains() -> None:
    data = build_minimal_scm(START, stock=STOCK, brains=ALL_GYM)
    code = _main(data)
    guard = _guard(code)
    start = guard[0].pos
    assert any(ins.opcode == START_NEW_SCRIPT and ins.operands[0].value == start for ins in code), (
        "the main thread does not start the guard"
    )
    # It polls the player every tick and reads his area.
    assert any(i.opcode == WAIT and i.operands[0].value == GYM_GUARD_TICK_MS for i in guard)
    assert any(i.opcode == IS_PLAYER_PLAYING for i in guard)
    assert any(i.opcode == GET_CHAR_AREA_VISIBLE for i in guard)
    assert not any(i.opcode == GOSUB for i in guard)
    # It ends each machine script by the name the script gives itself.
    ended = [i.operands[0].value for i in guard if i.opcode == TERMINATE_ALL_SCRIPTS_WITH_THIS_NAME]
    assert ended == [m.thread for m in sb.GYM_MACHINES]
    # The counters, menus and flags of every machine.
    counters = {c for m in sb.GYM_MACHINES for c in m.counters}
    assert set(_globals(guard, CLEAR_ONSCREEN_COUNTER)) == counters
    assert set(_globals(guard, DELETE_MENU)) == {m.menu for m in sb.GYM_MACHINES}
    flags = {f for m in sb.GYM_MACHINES for f in m.flags}
    zeroed = {
        int(i.operands[0].value)  # type: ignore[arg-type]
        for i in guard
        if i.opcode == SET_VAR_INT and i.operands[0].tag == GLOBAL and i.operands[1].value == 0
    }
    assert zeroed == flags
    for op in (CLEAR_HELP, SET_PLAYER_CONTROL, SET_CHAR_COLLISION, RESTORE_CAMERA_JUMPCUT):
        assert any(i.opcode == op for i in guard), hex(op)
    # The player is handed back only when a machine was in use: the IF in front of the
    # menus tests the in-use flags.
    k = next(k for k, i in enumerate(guard) if i.opcode == DELETE_MENU)
    gate = max(j for j in range(k) if guard[j].opcode == IF)
    tested = {int(i.operands[0].value) for i in guard[gate + 1 : k] if i.opcode != GOTO_IF_FALSE}  # type: ignore[arg-type]
    assert tested == set(sb.GYM_IN_USE)


def test_the_guard_names_only_reserved_globals() -> None:
    data = build_minimal_scm(START, stock=STOCK, brains=ALL_GYM)
    guard = _guard(_main(data))
    reserved = list(layout.BASE_RESERVATIONS) + ALL_GYM.reservations()
    refs = {off for _, off, _ in walk.global_refs(guard)}
    stray = sorted(o for o in refs if layout.owner_of(o, reserved) is None)
    assert not stray, f"globals outside every reservation: {stray}"


def test_only_the_registered_machines_are_guarded() -> None:
    bench_only = _table({"vendmach", "gym_bench1"})
    assert [m.script for m in bench_only.gym_machines()] == ["GYMBENCH"]
    data = build_minimal_scm(START, stock=STOCK, brains=bench_only)
    guard = _guard(_main(data))
    ended = [i.operands[0].value for i in guard if i.opcode == TERMINATE_ALL_SCRIPTS_WITH_THIS_NAME]
    assert ended == ["GYMBENC"]
    reserved = list(layout.BASE_RESERVATIONS) + bench_only.reservations()
    refs = {off for _, off, _ in walk.global_refs(guard)}
    assert all(layout.owner_of(o, reserved) is not None for o in refs)
    # The treadmill's own flag is not touched when the treadmill is not registered.
    assert sb.GYM_IN_USE[1] not in refs


def test_no_guard_and_no_gym_dates_without_gym_machines() -> None:
    vending = _table({"vendmach"})
    assert vending.gym_machines() == ()
    code = _main(build_minimal_scm(START, stock=STOCK, brains=vending))
    assert not any(
        i.opcode == SCRIPT_NAME and i.operands[0].value == GYM_GUARD_THREAD for i in code
    )
    refs = {off for _, off, _ in walk.global_refs(code)}
    assert not refs & {*sb.GYM_DATE, sb.GYM_DAY_TOTAL}


def _date_writes(code: Sequence[walk.Instruction]) -> dict[int, object]:
    out: dict[int, object] = {}
    for i in code:
        if i.opcode in (SET_VAR_INT, SET_VAR_FLOAT) and i.operands[0].tag == GLOBAL:
            off = int(i.operands[0].value)  # type: ignore[arg-type]
            if off in (*sb.GYM_DATE, sb.GYM_DAY_TOTAL):
                out[off] = i.operands[1].value
    return out


def test_a_new_game_starts_the_gym_dates_as_stock_does() -> None:
    code = _main(build_minimal_scm(START, stock=STOCK, brains=ALL_GYM))
    writes = _date_writes(code)
    assert writes == {**{g: -1 for g in sb.GYM_DATE}, sb.GYM_DAY_TOTAL: 0.0}
    # Also for a map with gym rooms (the lifted lessons) and no machines.
    room = missions.RoomTrigger(1.0, 2.0, 1000.0, (50.0, 50.0, 10.0), 5, 24100)
    gym = missions.MissionEntry(
        id="job.gym_ls",
        number=missions.JOB_NUMBERS["gym_ls"],
        block=b"\x4e\x00",
        room_trigger=room,
        stock_globals=layout.GYM_SHARED,
    )
    ms = missions.MissionScript((gym,))
    assert ms.has_rooms()
    writes = _date_writes(_main(build_minimal_scm(START, missions=ms)))
    assert writes == {**{g: -1 for g in sb.GYM_DATE}, sb.GYM_DAY_TOTAL: 0.0}


# --- the workout cap release ---------------------------------------------------------

DAY, MONTH, CAP_DAY, CAP_MONTH = sb.GYM_DATE
TODAY = layout.GYM_GUARD_DATE
IS_INT_VAR_EQUAL_TO_NUMBER = 0x0038
IS_INT_VAR_GREATER_THAN_INT_VAR = 0x001C
IS_INT_VAR_EQUAL_TO_INT_VAR = 0x003A


def _release_rule(guard: Sequence[walk.Instruction]) -> list[walk.Instruction]:
    """The guard's date rule: from its GET_CURRENT_DATE up to (not including) the
    instruction its jumps land on."""
    k = next(k for k, i in enumerate(guard) if i.opcode == GET_CURRENT_DATE)
    end = next(j for j in range(k, len(guard)) if guard[j].opcode == GET_CHAR_AREA_VISIBLE)
    targets = {
        int(i.operands[0].value)  # type: ignore[arg-type]
        for i in guard[k:end]
        if i.opcode == GOTO_IF_FALSE
    }
    assert targets == {guard[end].pos}, "the rule's tests all skip to the area logic"
    return list(guard[k:end])


def _run(
    rule: Sequence[walk.Instruction], today: tuple[int, int], cap: tuple[int, int]
) -> dict[int, int]:
    """Run the rule on a small model of the global space: GET_CURRENT_DATE returns
    ``today``, the cap date is ``cap``; the machines' own "today" globals hold a marker
    so a write to them shows."""
    g: dict[int, int] = {DAY: 99, MONTH: 99, CAP_DAY: cap[0], CAP_MONTH: cap[1]}
    at = {ins.pos: k for k, ins in enumerate(rule)}

    def val(o: walk.Operand) -> int:
        assert o.tag != LOCAL, "the rule uses no locals"
        return g[int(o.value)] if o.tag == GLOBAL else int(o.value)  # type: ignore[arg-type]

    def test(ins: walk.Instruction) -> bool:
        a, b = (val(o) for o in ins.operands)
        result = {
            IS_INT_VAR_EQUAL_TO_NUMBER: a == b,
            IS_INT_VAR_GREATER_THAN_INT_VAR: a > b,
            IS_INT_VAR_EQUAL_TO_INT_VAR: a == b,
        }[ins.opcode]
        return result != ins.negated

    k, flag = 0, True
    while k < len(rule):
        ins = rule[k]
        if ins.opcode == GET_CURRENT_DATE:
            g[int(ins.operands[0].value)], g[int(ins.operands[1].value)] = today  # type: ignore[arg-type]
        elif ins.opcode == IF:
            n = int(ins.operands[0].value)  # type: ignore[arg-type]
            any_of, count = (True, n - 19) if n >= 21 else (False, n + 1)
            results = [test(c) for c in rule[k + 1 : k + 1 + count]]
            flag = any(results) if any_of else all(results)
            k += count
        elif ins.opcode == GOTO_IF_FALSE:
            if not flag:
                target = int(ins.operands[0].value)  # type: ignore[arg-type]
                if target not in at:
                    break  # the end of the rule
                k = at[target]
                continue
        elif ins.opcode == SET_VAR_INT:
            g[int(ins.operands[0].value)] = int(ins.operands[1].value)  # type: ignore[arg-type]
        else:
            raise AssertionError(f"unexpected command {ins.opcode:04X} in the rule")
        k += 1
    return g


def _machines_pass(today_day: int, cap: tuple[int, int]) -> bool:
    """The machines' own check (21380 > 21388 or 21384 > 21392) as it runs in game: the
    machines' GET_CURRENT_DATE stores the month as -1 in 21384 (and so in the cap month
    21392 too), so only the day decides."""
    return today_day > cap[0] or cap[1] < -1


# Months as the guard reads them (real) and as a machine-written cap holds them (-1).
CASES = [
    # (today as the guard reads it, cap date, released)
    ((1, 1), (31, -1), True),  # capped on a day 31 (as the machines write it), later day 1
    ((1, 2), (31, -1), True),  # the case seen in game: cap 31/-1 stayed, bike refused
    ((5, 3), (20, -1), True),  # an earlier day number of a later month
    ((21, 3), (20, -1), True),  # a later day: the machines pass anyway; release is harmless
    ((1, 1), (31, 12), True),  # a cap with a real month (set by hand): released too
    ((20, 3), (20, -1), False),  # the cap day itself: still refused
    ((20, 4), (20, -1), False),  # the same day number a month later: refused that day
    ((31, 12), (31, 12), False),  # the cap day itself, real month
    ((1, 1), (-1, -1), False),  # no cap stored
    ((31, 12), (-1, -1), False),  # no cap stored
]


def test_the_guard_releases_a_cap_once_the_day_changes() -> None:
    guard = _guard(_main(build_minimal_scm(START, stock=STOCK, brains=ALL_GYM)))
    rule = _release_rule(guard)
    # Ahead of the area logic, right after the "player playing" test, every tick.
    k = next(k for k, i in enumerate(guard) if i.opcode == GET_CURRENT_DATE)
    assert guard[k - 1].opcode == GOTO_IF_FALSE and guard[k - 2].opcode == IS_PLAYER_PLAYING
    # Today's date goes into our own scratch, never into the machines' 21380 and 21384.
    assert [o.value for o in rule[0].operands] == list(TODAY)
    for _, off, _ in walk.global_refs(rule):
        assert off not in (DAY, MONTH, sb.GYM_DAY_TOTAL)
    # The month is never compared: the guard's own month and the machines' differ.
    month_refs = [
        i
        for i in rule[1:]
        if any(o.tag == GLOBAL and o.value in (TODAY[1], CAP_MONTH) for o in i.operands)
        and i.opcode != SET_VAR_INT
    ]
    assert not month_refs
    for today, cap, released in CASES:
        g = _run(rule, today, cap)
        assert g[DAY] == 99 and g[MONTH] == 99
        if released:
            assert (g[CAP_DAY], g[CAP_MONTH]) == (-1, -1), (today, cap)
            # The machines pass at the next use (their day is at least 1).
            assert _machines_pass(today[0], (g[CAP_DAY], g[CAP_MONTH]))
        else:
            assert (g[CAP_DAY], g[CAP_MONTH]) == cap, (today, cap)


def test_no_machine_written_cap_outlives_its_day() -> None:
    """Over every cap day and every later date (the guard's month real, the machines'
    -1): released exactly when a cap is stored and today's day is another day; after
    the release the machines accept CJ, so no cap ever locks them past its own day."""
    rule = _release_rule(_guard(_main(build_minimal_scm(START, stock=STOCK, brains=ALL_GYM))))
    for cap_day in (-1, *range(1, 32)):
        cap = (cap_day, -1)
        for today in ((d, m) for d in range(1, 32) for m in (1, 2, 12)):
            g = _run(rule, today, cap)
            wanted = cap_day != -1 and today[0] != cap_day
            after = (g[CAP_DAY], g[CAP_MONTH])
            assert (after == (-1, -1) and cap_day != -1) == wanted, (today, cap)
            if not wanted:
                assert after == cap
            # Refused only on the cap day itself.
            assert _machines_pass(today[0], after) == (today[0] != cap_day), (today, cap)


def test_the_date_scratch_is_reserved_only_with_gym_machines() -> None:
    owned = [r for r in ALL_GYM.reservations() if r.owner == layout.GYM_GUARD_DATE_OWNER]
    assert [(r.start, r.end, r.shared) for r in owned] == [(TODAY[0], TODAY[1] + 4, False)]
    layout.check([*layout.BASE_RESERVATIONS, *ALL_GYM.reservations()])
    assert not layout.stock_conflicts(owned)
    vending = _table({"vendmach"})
    assert not [r for r in vending.reservations() if r.owner == layout.GYM_GUARD_DATE_OWNER]
    code = _main(build_minimal_scm(START, stock=STOCK, brains=vending))
    refs = {off for _, off, _ in walk.global_refs(code)}
    assert not refs & set(TODAY)
    assert not any(i.opcode == GET_CURRENT_DATE for i in code)


# --- stock facts, read from the user's own files -------------------------------------


def _code(block: reader.ScriptBlock) -> list[walk.Instruction]:
    return [ins.instruction for ins in block.code]


def _verify(sa_install: Path) -> bytes:
    data = (sa_install / "data" / "script" / "main.scm").read_bytes()
    try:
        lift.verify_script(data)
    except lift.LiftError:
        pytest.skip("the install's main.scm is not the 1.0 US script")
    return data


def _hang_loops(code: Sequence[walk.Instruction]) -> list[int]:
    """Positions of the loops of the shape "until the animation time passes a mark,
    WAIT 0, read the time again only while the player is not dead": the loop head
    tests a float global, the body waits, and the only read sits behind IS_CHAR_DEAD."""
    out = []
    for k in range(len(code) - 6):
        head = code[k : k + 7]
        if (
            head[0].opcode == IF
            and head[1].opcode == IS_FLOAT_VAR_GREATER_THAN_NUMBER
            and head[1].negated
            and head[2].opcode == GOTO_IF_FALSE
            and head[3].opcode == WAIT
            and head[4].opcode == IF
            and head[5].opcode == IS_CHAR_DEAD
            and head[5].negated
            and head[6].opcode == GOTO_IF_FALSE
            and code[k + 7].opcode == GET_CHAR_ANIM_CURRENT_TIME
            and code[k + 8].opcode == GOTO
            and code[k + 8].operands[0].value == -head[0].pos
        ):
            out.append(head[0].pos)
    return out


def test_the_stock_machines_hang_as_the_guard_assumes(sa_install: Path) -> None:
    _verify(sa_install)
    loops = {
        m.script: _hang_loops(_code(reader.read_installed_streamed(sa_install, m.script)))
        for m in sb.GYM_MACHINES
    }
    assert loops == {
        "GYMBIKE": [],
        "GYMBENCH": [2343, 7056, 7683],
        "GYMTREAD": [],
        "GYMDUMB": [2663, 7154],
    }


def test_the_guard_matches_the_stock_machines(sa_install: Path) -> None:
    """Each machine's name, counters, menu and end-of-use flags are what its script
    has; the use prompts of the bench and the dumbbells wait for 7320, the treadmill's
    for 7320, 7324 and 7360, and the bike's on no global; the two dates are written by
    GET_CURRENT_DATE."""
    _verify(sa_install)
    gates = {
        "GYMBIKE": set(),
        "GYMBENCH": {sb.GYM_IN_USE[0]},
        "GYMTREAD": {*sb.GYM_IN_USE, 7360},
        "GYMDUMB": {sb.GYM_IN_USE[0]},
    }
    for m in sb.GYM_MACHINES:
        code = _code(reader.read_installed_streamed(sa_install, m.script))
        assert code[0].opcode == SCRIPT_NAME and code[0].operands[0].value == m.thread
        # The prompt gate: from the loop's "player playing" test to the first help text.
        top = next(k for k, i in enumerate(code) if i.opcode == IS_PLAYER_PLAYING)
        prompt = next(k for k in range(top, len(code)) if code[k].opcode == 0x0512)
        tested = {
            int(i.operands[0].value)  # type: ignore[arg-type]
            for i in code[top + 1 : prompt]
            if i.opcode == 0x0038  # IS_INT_VAR_EQUAL_TO_NUMBER: a state flag
        }
        assert tested == gates[m.script], m.script
        shown = {
            int(i.operands[0].value)  # type: ignore[arg-type]
            for i in code
            if i.opcode in (0x04F7, CLEAR_ONSCREEN_COUNTER)
        }
        assert shown == set(m.counters), m.script
        assert set(_globals(code, DELETE_MENU)) == {m.menu}, m.script
        zeroed = {
            int(i.operands[0].value)  # type: ignore[arg-type]
            for i in code
            if i.opcode == SET_VAR_INT and i.operands[0].tag == GLOBAL and i.operands[1].value == 0
        }
        assert set(m.flags) <= zeroed, m.script
        dated = [i for i in code if i.opcode == GET_CURRENT_DATE]
        assert {tuple(o.value for o in i.operands) for i in dated} == {
            (sb.GYM_DATE[0], sb.GYM_DATE[1]),
            (sb.GYM_DATE[2], sb.GYM_DATE[3]),
        }


def test_stock_main_never_resets_the_machines(sa_install: Path) -> None:
    """Nothing in stock main.scm names the machines' stage flags or counters or ends
    the machine scripts by name: stock has no recovery for a stuck machine. Its INITIAL
    mission sets the dates to -1 and the day's total to 0.0."""
    data = _verify(sa_install)
    script = reader.read_main(data)
    watched = {g for m in sb.GYM_MACHINES for g in (*m.flags, *m.counters, m.menu)}
    names = {m.thread for m in sb.GYM_MACHINES}
    for block in (script.main, *script.missions):
        offs = {g.offset for g in block.global_refs()}
        assert not offs & watched, block.name
        for ins in block.code:
            if ins.opcode == TERMINATE_ALL_SCRIPTS_WITH_THIS_NAME:
                assert ins.instruction.operands[0].value not in names
    initial = _code(script.missions[1])
    assert _date_writes(initial) == {**{g: -1 for g in sb.GYM_DATE}, sb.GYM_DAY_TOTAL: 0.0}


def test_the_stock_workout_cap_as_the_guard_assumes(sa_install: Path) -> None:
    """Each machine: GET_CURRENT_DATE writes today's day and month into 21380 and 21384
    just before the daily check "21380 > 21388 or 21384 > 21392"; once the day's total
    passes 200.0 it writes the cap date into 21388 and 21392; nothing else writes the
    four dates; the total goes back to 0.0 only behind its own "> 200.0" test."""
    _verify(sa_install)
    gate_at = {"GYMBIKE": 1187, "GYMBENCH": 882, "GYMTREAD": 795, "GYMDUMB": 1032}
    cap_at = {"GYMBIKE": 6167, "GYMBENCH": 5919, "GYMTREAD": 5264, "GYMDUMB": 6040}
    reset_at = {"GYMBIKE": 5301, "GYMBENCH": 6939, "GYMTREAD": 5368, "GYMDUMB": 7036}

    def ops(ins: walk.Instruction) -> list[object]:
        return [o.value for o in ins.operands]

    for m in sb.GYM_MACHINES:
        code = _code(reader.read_installed_streamed(sa_install, m.script))
        dated = [k for k, i in enumerate(code) if i.opcode == GET_CURRENT_DATE]
        assert [code[k].pos for k in dated] == [gate_at[m.script], cap_at[m.script]], m.script
        gate, cap = dated
        assert ops(code[gate]) == [DAY, MONTH]
        assert code[gate + 1].opcode == IF and ops(code[gate + 1]) == [21]
        for c, pair in zip(
            code[gate + 2 : gate + 4], ((DAY, CAP_DAY), (MONTH, CAP_MONTH)), strict=True
        ):
            assert c.opcode == IS_INT_VAR_GREATER_THAN_INT_VAR and not c.negated
            assert ops(c) == list(pair) and all(o.tag == GLOBAL for o in c.operands)
        assert code[gate + 4].opcode == GOTO_IF_FALSE
        assert ops(code[cap]) == [CAP_DAY, CAP_MONTH]
        test = code[cap - 2]
        assert code[cap - 3].opcode == IF and ops(code[cap - 3]) == [0]
        assert test.opcode == IS_FLOAT_VAR_GREATER_THAN_NUMBER and not test.negated
        assert ops(test) == [sb.GYM_DAY_TOTAL, 200.0]
        # The four dates appear only in the two date reads and the check.
        named = {
            k
            for k, i in enumerate(code)
            if any(o.tag == GLOBAL and o.value in sb.GYM_DATE for o in i.operands)
        }
        assert named == {gate, gate + 2, gate + 3, cap}, m.script
        # The total back to 0.0: once, behind "21396 > 200.0".
        resets = [
            k
            for k, i in enumerate(code)
            if i.opcode == SET_VAR_FLOAT and ops(i)[0] == sb.GYM_DAY_TOTAL
        ]
        assert [code[k].pos for k in resets] == [reset_at[m.script]], m.script
        (r,) = resets
        assert code[r - 2].opcode == IS_FLOAT_VAR_GREATER_THAN_NUMBER
        assert ops(code[r - 2]) == [sb.GYM_DAY_TOTAL, 200.0]
        assert ops(code[r]) == [sb.GYM_DAY_TOTAL, 0.0]
