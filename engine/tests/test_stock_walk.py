"""The walker reads every stock script, and the reader finds what a patch needs.

Synthetic tests use bytes our own assembler writes (no game bytes, rule 1). The tests
marked with ``sa_install`` read the user's own ``main.scm`` and ``script.img`` and skip
without ``SAEARTH_SA_INSTALL``."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from saearth.scm import brains, layout, reader, walk
from saearth.scm.minimal import Assembler, End, Global, Label, Local, Text
from saearth.scm.opcodes import LABEL_PARAMS, PARAM_COUNTS
from saearth.scm.stock import read_header

# ---- the walker's new entries --------------------------------------------------------


def _round_trip(asm: Assembler) -> list[walk.Instruction]:
    data = asm.assemble_mission()
    code = walk.walk(data)
    assert code[-1].end == len(data)
    assert walk.check_targets(code, 0) == []
    return code


def test_new_commands_walk_back_as_written() -> None:
    """A few of the stock commands the table gained, written by our assembler and read
    back: the walker splits them where the assembler joined them."""
    asm = Assembler()
    asm.op(0x0001, 0)  # WAIT (a mission block cannot jump to its offset 0)
    asm.label("top")
    asm.op(0x0A0F)  # HAS_LANGUAGE_CHANGED
    asm.op(0x08DA, Global(9676))  # DELETE_MENU
    asm.op(0x0103, Global(12), 1042.5, -1019.25, 31.125, 4.0, 4.0, 2.0, 1)
    asm.op(0x0175, Global(41724), 180.0)  # SET_CAR_HEADING (already known)
    asm.op(0x02FA, "VECMOD", 38)  # CHANGE_GARAGE_TYPE
    asm.op(0x03B0, "BODLAWN")  # IS_GARAGE_OPEN
    asm.op(0x07FB, "CARMOD1", 0)  # SWITCH_ENTRY_EXIT
    asm.op(0x075D, Text("CARMODS"))  # LOAD_PRICES
    asm.op(0x0707, Label("top"))  # SKIP_CUTSCENE_START_INTERNAL
    asm.op(0x004F, Label("top"), 1, Local(3), End())  # START_NEW_SCRIPT, varargs
    code = _round_trip(asm)
    assert code.pop(0).opcode == 0x0001
    assert [i.opcode for i in code] == [
        0x0A0F, 0x08DA, 0x0103, 0x0175, 0x02FA, 0x03B0, 0x07FB, 0x075D, 0x0707, 0x004F,
    ]  # fmt: skip
    assert [len(i.operands) for i in code[:8]] == [0, 1, 8, 2, 2, 1, 2, 1]
    assert [o.value for o in code[2].operands[1:4]] == [1042.5, -1019.25, 31.125]
    assert code[4].operands[0].value == "VECMOD" and code[4].operands[1].value == 38
    assert code[7].operands[0].value == "CARMODS"
    assert [t for _, t in code[8].targets()] == [-code[0].pos]
    assert [t for _, t in code[9].targets()] == [-code[0].pos]


def test_a_label_command_is_checked_like_a_jump() -> None:
    # SKIP_CUTSCENE_START_INTERNAL into the middle of an instruction
    raw = struct.pack("<H", 0x0001) + b"\x04\x00"
    raw += struct.pack("<H", 0x0707) + b"\x01" + struct.pack("<i", -1)
    with pytest.raises(walk.WalkError, match="not an instruction"):
        walk.check_targets(walk.walk(raw), 0)
    assert LABEL_PARAMS[0x0707] == (0,)


def test_the_debug_string_command_skips_128_bytes() -> None:
    payload = b"debug".ljust(128, b"\x00")
    raw = struct.pack("<H", 0x05B6) + payload + struct.pack("<H", 0x0001) + b"\x04\x00"
    code = walk.walk(raw)
    assert [i.opcode for i in code] == [0x05B6, 0x0001]
    assert code[0].end == 130 and code[0].operands[0].tag == walk.DEBUG_BYTES
    assert code[0].operands[0].value == payload and code[0].operands[0].size == 128
    assert walk.global_refs(code) == [] and walk.highest_local(code) == -1
    with pytest.raises(walk.WalkError, match="debug string runs past"):
        walk.walk(struct.pack("<H", 0x05B6) + bytes(127))


def test_the_table_has_one_count_per_command() -> None:
    assert all(0 <= n <= 20 for n in PARAM_COUNTS.values())
    assert 0x05B6 not in PARAM_COUNTS
    # parsed from one dict literal: a command listed twice would silently keep the last
    # count, so the source must name each command once
    src = (Path(walk.__file__).parent / "opcodes.py").read_text(encoding="utf-8")
    body = src.split("PARAM_COUNTS: dict[int, int] = {", 1)[1].split("\n}", 1)[0]
    keys = [line.split(":", 1)[0].strip() for line in body.splitlines() if "0x" in line]
    keys = [k for k in keys if k.startswith("0x")]
    assert len(keys) == len(set(keys)) == len(PARAM_COUNTS)


# ---- the reader on a synthetic streamed script ---------------------------------------


def _synthetic_streamed() -> bytes:
    asm = Assembler()
    asm.op(0x03A4, "TEST")  # SCRIPT_NAME
    asm.label("loop")
    asm.op(0x0001, 0)  # WAIT
    asm.op(0x00D6, 0)  # IF
    asm.op(0x0038, Global(9328), 0)  # IS_INT_VAR_EQUAL_TO_NUMBER
    asm.op(0x004D, Label("loop"))  # GOTO_IF_FALSE
    asm.op(0x0103, Global(12), 100.5, -200.25, 10.0, 4.0, 4.0, 2.0, 1)
    asm.op(0x0005, Global(41712), 100.5)  # SET_VAR_FLOAT
    asm.op(0x0175, Global(41724), 90.0)  # SET_CAR_HEADING
    asm.op(0x0050, Label("main_sub"))  # GOSUB into the main part
    asm.op(0x0002, Label("loop"))
    return asm.assemble_mission({"main_sub": 5000})


def test_the_reader_lists_globals_floats_and_triples_with_offsets() -> None:
    data = _synthetic_streamed()
    script = reader.read_streamed_bytes("TEST", data, number=7)
    assert script.number == 7 and script.end == len(data)
    assert [i.opcode for i in script.code][:5] == [0x03A4, 0x0001, 0x00D6, 0x0038, 0x004D]
    # every global, with the position of its u16 in the script
    offsets = [(g.offset, g.size) for g in script.global_refs()]
    assert offsets == [(9328, 4), (12, 4), (41712, 4), (41724, 4)]
    for g in script.global_refs():
        assert struct.unpack_from("<H", data, g.value_pos)[0] == g.offset
    assert script.global_ranges() == ((12, 16), (9328, 9332), (41712, 41716), (41724, 41728))
    # every float, with the position of its 4 bytes
    for f in script.floats():
        assert struct.unpack_from("<f", data, f.value_pos)[0] == f.value
    locate = next(i for i in script.code if i.opcode == 0x0103)
    assert [t.value for t in locate.triples] == [(100.5, -200.25, 10.0), (4.0, 4.0, 2.0)]
    assert locate.triples[0].operand == 1
    heading = script.at(next(i.pos for i in script.code if i.opcode == 0x0175))
    assert heading.floats[0].value == 90.0
    # a patch in place keeps every offset
    patched = bytearray(data)
    struct.pack_into("<f", patched, locate.triples[0].value_pos[0], -2500.0)
    again = reader.read_streamed_bytes("TEST", bytes(patched))
    assert [i.pos for i in again.code] == [i.pos for i in script.code]
    assert next(i for i in again.code if i.opcode == 0x0103).triples[0].value[0] == -2500.0
    # the jump into the main part is reported, not refused
    assert [t for _, t in script.main_jumps] == [5000]


def test_merge_ranges_joins_touching_ranges() -> None:
    assert reader.merge_ranges([(8, 12), (12, 16), (20, 24), (22, 30)]) == ((8, 16), (20, 30))


# ---- the user's own scripts ----------------------------------------------------------


def _scripts(install: Path) -> tuple[Path, list[tuple[str, int]]]:
    folder = install / "data" / "script"
    return folder, list(read_header(folder / "main.scm").streamed)


def test_every_stock_streamed_script_walks(sa_install: Path) -> None:
    """Every script in the user's script.img walks to its table size, every jump in it
    lands on one of its instructions, and every jump into the main part lands on an
    instruction of the stock main part. Entries too short to hold a script (the 8-byte
    last entry of the stock table holds two numbers, not code) are not code."""
    _, table = _scripts(sa_install)
    walked, not_code = [], []
    for name, size in table:
        if size <= 8:
            not_code.append(name)
            with pytest.raises(walk.WalkError):
                reader.read_installed_streamed(sa_install, name)
            continue
        script = reader.read_installed_streamed(sa_install, name)
        assert script.end == size and script.code
        walked.append(name)
    assert len(not_code) <= 1
    assert len(walked) == len(table) - len(not_code)


def test_the_stock_main_script_walks(sa_install: Path) -> None:
    data = (sa_install / "data" / "script" / "main.scm").read_bytes()
    main = reader.read_main(data)
    assert main.main.code and main.missions
    assert all(block.code[-1].instruction.end == block.end for block in main.missions)
    assert main.main.code[-1].instruction.end == main.main.end


def test_the_stock_script_table_matches_the_users_files(sa_install: Path) -> None:
    """``layout.STOCK_SCRIPTS`` recomputed from the user's files through the reader: the
    table can never drift from what the scripts name."""
    for entry in layout.STOCK_SCRIPTS:
        script = reader.read_installed_streamed(sa_install, entry.name)
        assert script.number == entry.number, entry.name
        assert script.global_ranges() == entry.ranges, entry.name

    # a script our main.scm starts or registers as a brain must not jump into the main
    # part: those offsets hold our code, not the stock subroutines
    started = {s.name for s in layout.STOCK_SCRIPTS if s.status == "runs"}
    for name in sorted(started | set(brains.STOCK_BRAIN_GLOBALS)):
        assert not reader.read_installed_streamed(sa_install, name).main_jumps, name


def test_the_mod_shop_script_holds_the_points_a_patch_rewrites(sa_install: Path) -> None:
    """CARMOD1 (docs/research/mod-shop-script.md): 8 stopped-in-car checks and 5 exit
    points, 13 positions in all, and the 3 exit headings; no jump into the main part."""
    script = reader.read_installed_streamed(sa_install, "CARMOD1")
    assert not script.main_jumps
    locates = [i for i in script.code if i.opcode == 0x0103]
    assert len(locates) == 8 and all(i.triples[0].operand == 1 for i in locates)
    exits = [
        i
        for i in script.code
        if i.opcode == 0x0005 and i.globals[0].offset == 41712 and i.floats[0].value != 0.0
    ]
    assert len(exits) == 5
    headings = [i for i in script.code if i.opcode == 0x0175 and i.globals[0].offset == 41724]
    assert sorted({i.floats[0].value for i in headings}) == [0.0, 90.0, 180.0]
    assert any(g.offset == layout.MOD_SHOP_GATE for g in script.global_refs())
