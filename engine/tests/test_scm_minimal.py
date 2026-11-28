from __future__ import annotations

import struct
from pathlib import Path

import pytest

from saearth.scm.minimal import (
    GLOBAL_SPACE_SIZE,
    MAX_RESTART_POINTS,
    OP_ADD_HOSPITAL_RESTART,
    OP_ADD_POLICE_RESTART,
    OP_CREATE_PLAYER,
    OP_GOTO,
    OP_SCRIPT_NAME,
    OP_SET_INT_STAT,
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


def restart_op(opcode: int, point: tuple[float, float, float, float]) -> bytes:
    """016C/016D as San Andreas reads them: x, y, z, heading as floats, then town 0."""
    return (
        struct.pack("<H", opcode)
        + b"".join(b"\x06" + struct.pack("<f", value) for value in point)
        + b"\x04\x00"
    )


def test_restart_points_default_to_the_player_start() -> None:
    data = build_minimal_scm(START)
    placeholder = (*START, 0.0)
    assert data.count(restart_op(OP_ADD_HOSPITAL_RESTART, placeholder)) == 1
    assert data.count(restart_op(OP_ADD_POLICE_RESTART, placeholder)) == 1


def test_given_restart_points_are_written_in_order() -> None:
    hospitals = [(10.0, 20.0, 30.0, 90.0), (-1.5, 2.5, 3.5, 180.0)]
    police = [(100.0, -200.0, 5.0, 270.0)]
    data = build_minimal_scm(START, hospitals=hospitals, police=police)
    expected = b"".join(restart_op(OP_ADD_HOSPITAL_RESTART, p) for p in hospitals) + b"".join(
        restart_op(OP_ADD_POLICE_RESTART, p) for p in police
    )
    at = data.find(expected)
    assert at > 0
    # Registered before the player exists, and only these points.
    assert at < data.find(struct.pack("<H", OP_CREATE_PLAYER) + b"\x04\x00\x06")
    assert data.count(struct.pack("<H", OP_ADD_HOSPITAL_RESTART) + b"\x06") == 2
    assert data.count(struct.pack("<H", OP_ADD_POLICE_RESTART) + b"\x06") == 1
    # The header still describes the longer script.
    assert segments(data)[-1][2] == segments(build_minimal_scm(START))[-1][2]
    missions = segments(data)[2][0] + 8
    assert struct.unpack_from("<I", data, missions)[0] == len(data)


def test_restart_point_counts_are_checked() -> None:
    with pytest.raises(ValueError):
        build_minimal_scm(START, hospitals=[])
    with pytest.raises(ValueError):
        build_minimal_scm(START, police=[(0.0, 0.0, 0.0, 0.0)] * (MAX_RESTART_POINTS + 1))
    build_minimal_scm(START, police=[(0.0, 0.0, 0.0, 0.0)] * MAX_RESTART_POINTS)


def test_all_cities_are_unlocked_by_default() -> None:
    # 0629 SET_INT_STAT 181 4: stat id as int16 (181 does not fit int8), value as int8.
    unlock = struct.pack("<H", OP_SET_INT_STAT) + b"\x05" + struct.pack("<h", 181) + b"\x04\x04"
    data = build_minimal_scm(START)
    assert data.count(unlock) == 1
    assert data.find(unlock) < data.find(struct.pack("<H", OP_CREATE_PLAYER) + b"\x04\x00\x06")
    plain = build_minimal_scm(START, unlock_cities=False)
    assert unlock not in plain
    assert len(data) - len(plain) == len(unlock)


def test_bad_arguments_are_rejected() -> None:
    asm = Assembler()
    asm.op(0x0001, "X" * 256)
    with pytest.raises(ValueError):
        asm.assemble(0)
    other = Assembler()
    other.op(0x0001, True)
    with pytest.raises(TypeError):
        other.assemble(0)


def test_start_heading_turns_the_player_after_it_is_made() -> None:
    from saearth.scm import walk
    from saearth.scm.stock import _segments, parse_missions

    plain = build_minimal_scm((1.0, 2.0, 3.0))
    assert plain == build_minimal_scm((1.0, 2.0, 3.0), start_heading=None)
    data = build_minimal_scm((1.0, 2.0, 3.0), start_heading=450.0)
    table = parse_missions(data)
    code = walk.walk(data, _segments(data)[-1][2], table.main_size)
    ops = [i.opcode for i in code]
    turn = ops.index(0x0173)
    assert ops[turn - 1] == 0x01F5 and ops[turn - 2] == 0x0053  # after the player is made
    assert code[turn].operands[0].value == 12 and code[turn].operands[1].value == 90.0
    assert 0x0173 not in [i.opcode for i in walk.walk(plain, _segments(plain)[-1][2])]
