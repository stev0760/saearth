"""The game's current language in its stock global (616): the stock main loop writes it
every frame, and the shop scripts, the mod-shop script and the gym machines read it to
lay out their menus. Our main thread writes it when the map runs one of them. Synthetic
script for the writer; the reads of the stock side need ``SAEARTH_SA_INSTALL`` and skip
without it."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from saearth.scm import brains as sb
from saearth.scm import layout, lift, reader, walk
from saearth.scm import shops as s
from saearth.scm.minimal import StockTables, build_minimal_scm
from saearth.scm.stock import _segments, parse_missions

GLOBAL = 0x02
GET_CURRENT_LANGUAGE = 0x09FB
HAS_LANGUAGE_CHANGED = 0x0A0F
IS_PLAYER_PLAYING = 0x0256
WAIT = 0x0001
GOTO = 0x0002

START = (0.0, 0.0, 5.0)
STOCK = StockTables(("", "TRAY", "GYM_BIKE"), (("AAA", 8), ("JUNKFUD", 13002), ("GYMBIKE", 9000)))
FOOD = s.ShopTable(entries=(s.ShopEntry(("FDBURG",), (1,), ((1, ()),)),))


def _main(data: bytes) -> list[walk.Instruction]:
    return walk.walk(data, _segments(data)[-1][2], parse_missions(data).main_size)


def _writes(code: Sequence[walk.Instruction]) -> list[int]:
    """Indexes of the instructions that write the language global."""
    return [
        k
        for k, ins in enumerate(code)
        if ins.opcode == GET_CURRENT_LANGUAGE
        and [(o.tag, o.value) for o in ins.operands] == [(GLOBAL, s.G_LANGUAGE)]
    ]


def test_the_main_thread_writes_the_language_with_shops() -> None:
    code = _main(build_minimal_scm(START, stock=STOCK, shops=FOOD))
    (k,) = _writes(code)
    # In the main thread's own loop: the write, a wait, and a jump back to the write.
    assert code[k + 1].opcode == WAIT
    back = code[k + 2]
    assert back.opcode == GOTO and back.operands[0].value == code[k].pos
    refs = {off for _, off, _ in walk.global_refs(code)}
    stray = sorted(o for o in refs if layout.owner_of(o, layout.BASE_RESERVATIONS) is None)
    assert not stray, f"globals outside every reservation: {stray}"


def test_the_gym_machines_get_the_language_and_the_vending_machines_do_not() -> None:
    gym = sb.BrainTable((sb.ObjectBrain("GYMBIKE", 2, -2),))
    assert len(_writes(_main(build_minimal_scm(START, stock=STOCK, brains=gym)))) == 1
    vend = sb.BrainTable((sb.ObjectBrain("VENDING_MACHINE", 2, -1),))
    assert _writes(_main(build_minimal_scm(START, stock=STOCK, brains=vend))) == []


def test_no_language_write_without_a_script_that_reads_it() -> None:
    assert _writes(_main(build_minimal_scm(START))) == []


def test_the_language_is_held_as_a_shared_stock_offset() -> None:
    held = [r for r in layout.BASE_RESERVATIONS if r.start <= s.G_LANGUAGE < r.end]
    assert len(held) == 1 and held[0].shared and held[0].owner == layout.LANGUAGE_OWNER
    # Every stock script that reads it is in the table with it.
    readers = {"AMMU", "TATTOO", "BARBER", "WARDROBE", "CLOTHES", "JUNKFUD", "CARMOD1"}
    readers |= {"GYMBIKE", "GYMBENCH", "GYMTREAD", "GYMDUMB"}
    for x in layout.STOCK_SCRIPTS:
        if x.name in readers:
            assert any(a <= s.G_LANGUAGE < b for a, b in x.ranges), x.name
    # The gym machines' reservations leave it to the base one: no overlap.
    every = sb.BrainTable(
        tuple(sb.ObjectBrain(n, 1, -(k + 1)) for k, n in enumerate(sorted(sb.STOCK_BRAIN_GLOBALS)))
    )
    layout.check([*layout.BASE_RESERVATIONS, *every.reservations()])


def _code(block: reader.ScriptBlock) -> list[walk.Instruction]:
    return [ins.instruction for ins in block.code]


def test_the_stock_side_is_what_the_write_copies(sa_install: Path) -> None:
    """Stock main writes the language every frame while the player plays (one story
    mission block writes it too; none we lift); the shop and mod-shop scripts write it
    only after the language changed while they run, and the gym machines read it and
    never write it."""
    data = (sa_install / "data" / "script" / "main.scm").read_bytes()
    try:
        lift.verify_script(data)
    except lift.LiftError:
        pytest.skip("the install's main.scm is not the 1.0 US script")
    script = reader.read_main(data)
    main = _code(script.main)
    (k,) = _writes(main)
    # Inside the main loop: the nearest IS_PLAYER_PLAYING before it gates the loop body.
    gate = max(j for j in range(k) if main[j].opcode == IS_PLAYER_PLAYING)
    assert k - gate < 12
    # The lifted gym missions (stock blocks 114..116) do not use it at all.
    for k in (114, 115, 116):
        assert all(g.offset != s.G_LANGUAGE for g in script.missions[k].global_refs())
    for name in ("AMMU", "TATTOO", "BARBER", "WARDROBE", "CLOTHES", "JUNKFUD", "CARMOD1"):
        code = _code(reader.read_installed_streamed(sa_install, name))
        writes = _writes(code)
        assert writes, name
        for w in writes:
            # The write follows a language-changed test a few instructions before it.
            assert any(code[j].opcode == HAS_LANGUAGE_CHANGED for j in range(max(0, w - 16), w))
    for name in ("GYMBIKE", "GYMBENCH", "GYMTREAD", "GYMDUMB"):
        block = reader.read_installed_streamed(sa_install, name)
        assert _writes(_code(block)) == [], name
        assert any(g.offset == s.G_LANGUAGE for g in block.global_refs()), name
