from __future__ import annotations

import struct
from pathlib import Path

import pytest

from saearth.scm.minimal import (
    GLOBAL_SPACE_SIZE,
    OP_CREATE_PLAYER,
    OP_GOTO,
    OP_SCRIPT_NAME,
    PLAYER_CHAR,
    Assembler,
    Global,
    Label,
    build_minimal_scm,
    write_minimal_scm,
)

START = (2495.0, -1687.0, 16.0)


def segments(data: bytes) -> list[tuple[int, int, int]]:
    """(offset, tag, next offset) for each of the six header segments."""
    found = []
    offset = 0
    for _ in range(6):
        opcode, arg_type, target = struct.unpack_from("<HBi", data, offset)
        assert opcode == OP_GOTO
        assert arg_type == 1
        found.append((offset, data[offset + 7], target))
        offset = target
    return found


def test_header_segments_chain_to_the_code() -> None:
    data = build_minimal_scm(START)
    found = segments(data)
    assert [tag for _, tag, _ in found] == [ord("s"), 0, 1, 2, 3, 4]
    assert found[0][2] == 8 + GLOBAL_SPACE_SIZE
    code_start = found[-1][2]
    # The code begins with the thread name.
    assert struct.unpack_from("<H", data, code_start)[0] == OP_SCRIPT_NAME
    assert data[code_start + 2 : code_start + 11] == b"\x09MAIN\x00\x00\x00\x00"


def test_tables_describe_an_empty_script() -> None:
    data = build_minimal_scm(START)
    found = segments(data)
    models = found[1][0] + 8
    assert struct.unpack_from("<I", data, models)[0] == 1
    missions = found[2][0] + 8
    main_size, largest, count, exclusive, local_count = struct.unpack_from("<IIHHI", data, missions)
    assert main_size == len(data)
    assert (largest, count, exclusive, local_count) == (0, 0, 0, 0)
    streamed = found[3][0] + 8
    assert struct.unpack_from("<II", data, streamed) == (0, 0)
    info = found[5][0] + 8
    assert struct.unpack_from("<I", data, info)[0] == GLOBAL_SPACE_SIZE


def test_player_is_created_at_the_start_point() -> None:
    data = build_minimal_scm(START)
    expected = (
        struct.pack("<H", OP_CREATE_PLAYER)
        + b"\x04\x00"
        + b"".join(b"\x06" + struct.pack("<f", value) for value in START)
        + b"\x02"
        + struct.pack("<H", PLAYER_CHAR)
    )
    assert data.count(expected) == 1


def test_idle_loop_jumps_back_to_itself() -> None:
    data = build_minimal_scm(START)
    # The file ends with: WAIT 250 (5 bytes), GOTO <offset of that WAIT> (7 bytes).
    wait_offset = len(data) - 12
    tail = data[wait_offset:]
    assert tail[:5] == struct.pack("<H", 0x0001) + b"\x05" + struct.pack("<h", 250)
    assert tail[5:] == struct.pack("<H", OP_GOTO) + b"\x01" + struct.pack("<i", wait_offset)


def test_output_is_deterministic(tmp_path: Path) -> None:
    first = tmp_path / "a.scm"
    second = tmp_path / "b.scm"
    write_minimal_scm(first, START)
    write_minimal_scm(second, START)
    assert first.read_bytes() == second.read_bytes() == build_minimal_scm(START)


def test_argument_encoding() -> None:
    asm = Assembler()
    asm.label("top")
    asm.op(0x1234, 5, 300, 70000, -1, 1.5, "AB", Global(8), Label("top"))
    code = asm.assemble(100)
    assert code == (
        b"\x34\x12"
        + b"\x04\x05"
        + b"\x05\x2c\x01"
        + b"\x01\x70\x11\x01\x00"
        + b"\x04\xff"
        + b"\x06"
        + struct.pack("<f", 1.5)
        + b"\x09AB\x00\x00\x00\x00\x00\x00"
        + b"\x02\x08\x00"
        + b"\x01"
        + struct.pack("<i", 100)
    )


def test_long_strings_are_length_prefixed() -> None:
    asm = Assembler()
    asm.op(0x0001, "PLAYER_FACE")
    assert asm.assemble(0) == bytes([0x01, 0x00, 0x0E, 11]) + bytes("PLAYER_FACE", "ascii")


def test_bad_arguments_are_rejected() -> None:
    asm = Assembler()
    asm.op(0x0001, "X" * 256)
    with pytest.raises(ValueError):
        asm.assemble(0)
    other = Assembler()
    other.op(0x0001, True)
    with pytest.raises(TypeError):
        other.assemble(0)
