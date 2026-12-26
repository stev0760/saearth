"""The fast-food meal count: the stock food script (JUNKFUD) counts meals and refuses to
sell more after 11 (the player throws up); only the stock main loop clears the count,
three minutes of game time after the first meal of a run. Our shop watcher does the same
(``saearth.scm.shops``). Synthetic script for the writer; the reads of the stock side
need ``SAEARTH_SA_INSTALL`` and skip without it."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from saearth.scm import layout, lift, reader, walk
from saearth.scm import shops as s
from saearth.scm.minimal import StockTables, build_minimal_scm
from saearth.scm.stock import _segments, parse_missions

GLOBAL, LOCAL = 0x02, 0x03
SET_VAR_INT = 0x0004
ADD_VAL_TO_INT_VAR = 0x0008
IS_NUMBER_GREATER_THAN_INT_VAR = 0x001A
IS_INT_VAR_GREATER_OR_EQUAL_TO_NUMBER = 0x0028
IS_INT_LVAR_GREATER_OR_EQUAL_TO_NUMBER = 0x0029
IS_INT_VAR_EQUAL_TO_NUMBER = 0x0038
SUB_INT_VAR_FROM_INT_VAR = 0x0060
SUB_INT_LVAR_FROM_INT_LVAR = 0x0062
SET_LVAR_INT_TO_VAR_INT = 0x008B
GET_GAME_TIMER = 0x01BD

STOCK = StockTables(("", "TRAY"), (("AAA", 8), ("JUNKFUD", 13002), ("FOODBRAINS", 4000)))
FOOD = s.ShopTable(
    entries=(s.ShopEntry(("FDBURG",), (1, 2), ((1, ()), (2, (2,))), ("FOOD",), (-1,)),)
)


def _args(ins: walk.Instruction) -> list[tuple[int, object]]:
    return [(o.tag, o.value) for o in ins.operands]


def _main(data: bytes) -> list[walk.Instruction]:
    return walk.walk(data, _segments(data)[-1][2], parse_missions(data).main_size)


def _is(ins: walk.Instruction, opcode: int, *args: tuple[int | None, object]) -> bool:
    """``ins`` is ``opcode`` with these (tag, value) operands; a tag of None matches any
    number literal."""
    if ins.opcode != opcode or ins.negated or len(ins.operands) != len(args):
        return False
    for (tag, value), o in zip(args, ins.operands, strict=True):
        if tag is None:
            if o.tag in (GLOBAL, LOCAL) or o.value != value:
                return False
        elif (o.tag, o.value) != (tag, value):
            return False
    return True


def _find(code: Sequence[walk.Instruction], opcode: int, *args: tuple[int | None, object]) -> int:
    hits = [k for k, ins in enumerate(code) if _is(ins, opcode, *args)]
    assert hits, f"no {opcode:04X} {args}"
    return hits[0]


def test_the_shop_watcher_clears_the_meal_count_as_stock_main_does() -> None:
    data = build_minimal_scm((0.0, 0.0, 5.0), stock=STOCK, shops=FOOD)
    code = _main(data)
    k = _find(code, IS_INT_VAR_EQUAL_TO_NUMBER, (GLOBAL, s.G_MEAL_WINDOW), (None, 1))
    timer = code[k - 2]
    assert timer.opcode == GET_GAME_TIMER and timer.operands[0].tag == LOCAL
    now = timer.operands[0].value
    since = code[k + 2]
    assert since.opcode == SET_LVAR_INT_TO_VAR_INT
    assert _args(since)[1] == (GLOBAL, s.G_MEAL_WINDOW_START)
    assert _is(code[k + 3], SUB_INT_LVAR_FROM_INT_LVAR, (LOCAL, now), _args(since)[0])
    assert _is(code[k + 5], IS_INT_LVAR_GREATER_OR_EQUAL_TO_NUMBER, (LOCAL, now), (None, 180_000))
    cleared = {ins.operands[0].value for ins in code[k + 7 : k + 10] if ins.opcode == SET_VAR_INT}
    assert cleared == {s.G_MEAL_WINDOW, s.G_MEALS, s.G_FOOD_REFUSED}
    for ins in code[k + 7 : k + 10]:
        assert _args(ins)[1][1] == 0
    # Every global the script names is in a reservation of the layout.
    refs = {off for _, off, _ in walk.global_refs(code)}
    stray = sorted(o for o in refs if layout.owner_of(o, layout.BASE_RESERVATIONS) is None)
    assert not stray, f"globals outside every reservation: {stray}"
    assert set(s.FOOD_RESET_GLOBALS) <= refs


def test_no_meal_reset_without_shops() -> None:
    refs = {off for _, off, _ in walk.global_refs(_main(build_minimal_scm((0.0, 0.0, 5.0))))}
    assert not refs & set(s.FOOD_RESET_GLOBALS)


def test_the_meal_globals_are_held_as_shared_stock_offsets() -> None:
    layout.check(layout.BASE_RESERVATIONS, layout.GLOBAL_SPACE)
    for g in s.FOOD_RESET_GLOBALS:
        held = [r for r in layout.BASE_RESERVATIONS if r.start <= g < r.end]
        assert len(held) == 1 and held[0].shared
    junkfud = next(x for x in layout.STOCK_SCRIPTS if x.name == "JUNKFUD")
    assert all(any(a <= g < b for a, b in junkfud.ranges) for g in s.FOOD_RESET_GLOBALS)


def _code(block: reader.ScriptBlock) -> list[walk.Instruction]:
    return [ins.instruction for ins in block.code]


def test_the_stock_side_is_what_the_reset_copies(sa_install: Path) -> None:
    """JUNKFUD opens a run on the first meal and counts meals; the stock main loop, and
    nothing else in main.scm, clears the count three minutes after the run opened."""
    data = (sa_install / "data" / "script" / "main.scm").read_bytes()
    try:
        lift.verify_script(data)
    except lift.LiftError:
        pytest.skip("the install's main.scm is not the 1.0 US script")
    food = _code(reader.read_installed_streamed(sa_install, "JUNKFUD"))
    k = _find(food, GET_GAME_TIMER, (GLOBAL, s.G_MEAL_WINDOW_START))
    assert _is(food[k + 1], SET_VAR_INT, (GLOBAL, s.G_MEAL_WINDOW), (None, 1))
    _find(food, ADD_VAL_TO_INT_VAR, (GLOBAL, s.G_MEALS), (None, 1))
    _find(food, IS_NUMBER_GREATER_THAN_INT_VAR, (None, 11), (GLOBAL, s.G_MEALS))
    _find(food, IS_INT_VAR_GREATER_OR_EQUAL_TO_NUMBER, (GLOBAL, s.G_MEALS), (None, 11))
    # JUNKFUD never clears the count or the run flag itself.
    counted = (s.G_MEAL_WINDOW, s.G_MEALS)
    assert not any(_is(ins, SET_VAR_INT, (GLOBAL, g), (None, 0)) for ins in food for g in counted)

    script = reader.read_main(data)
    main = _code(script.main)
    k = _find(main, IS_INT_VAR_EQUAL_TO_NUMBER, (GLOBAL, s.G_MEAL_WINDOW), (None, 1))
    window = main[k : k + 12]
    sub = next(ins for ins in window if ins.opcode == SUB_INT_VAR_FROM_INT_VAR)
    assert _args(sub)[1] == (GLOBAL, s.G_MEAL_WINDOW_START)
    test = next(ins for ins in window if ins.opcode == IS_INT_VAR_GREATER_OR_EQUAL_TO_NUMBER)
    assert _args(test)[0] == _args(sub)[0] and _args(test)[1][1] == s.MEAL_WINDOW_MS
    cleared = {
        ins.operands[0].value
        for ins in window
        if ins.opcode == SET_VAR_INT and ins.operands[1].value == 0
    }
    assert {s.G_MEAL_WINDOW, s.G_MEALS, s.G_FOOD_REFUSED} <= cleared
    # No mission block touches the count or the run flag.
    for block in script.missions:
        offs = {g.offset for g in block.global_refs()}
        assert not offs & set(counted), block.name
