"""SET_ZONE_POPULATION_TYPE in the minimal script: bytes, validation, compatibility."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from saearth.scm.minimal import (
    OP_SET_ZONE_POPULATION_TYPE,
    build_minimal_scm,
    write_minimal_scm,
)

START = (2495.0, -1687.0, 16.0)


def test_default_is_unchanged() -> None:
    plain = build_minimal_scm(START)
    assert build_minimal_scm(START, zone_population=None) == plain
    assert build_minimal_scm(START, zone_population=[]) == plain
    assert b"\x67\x07\x09" not in plain


def test_encoding_matches_the_stock_script() -> None:
    # Stock main.scm sets MARKST to 14 as: 67 07 | 09 "MARKST\0\0" | 04 0E.
    data = build_minimal_scm(START, zone_population=[("MARKST", 14)])
    assert data.count(b"\x67\x07\x09MARKST\x00\x00\x04\x0e") == 1
    assert OP_SET_ZONE_POPULATION_TYPE == 0x0767


def test_each_entry_adds_one_13_byte_command_and_keeps_the_header_right() -> None:
    plain = build_minimal_scm(START)
    entries = [("SZ00001", 9), ("sz00002", 5), ("SAN_AND", 3)]
    data = build_minimal_scm(START, zone_population=entries)
    assert len(data) == len(plain) + 13 * len(entries)
    assert data.count(b"\x67\x07\x09SZ00002\x00\x04\x05") == 1  # upper-cased
    # The main-size field still matches the file.
    offset = 0
    for _ in range(2):  # past the globals and the model table to the mission segment
        offset = struct.unpack_from("<HBi", data, offset)[2]
    assert struct.unpack_from("<I", data, offset + 8)[0] == len(data)


def test_write_passes_it_through(tmp_path: Path) -> None:
    path = tmp_path / "main.scm"
    write_minimal_scm(path, START, zone_population=[("SZ00001", 10)])
    assert path.read_bytes() == build_minimal_scm(START, zone_population=[("SZ00001", 10)])


@pytest.mark.parametrize(
    "bad",
    [[("TOOLONG1", 1)], [("", 1)], [("A B", 1)], [("OK", 20)], [("OK", -1)], [("OK", True)]],
)
def test_rejects_bad_entries(bad: list[tuple[str, int]]) -> None:
    with pytest.raises(ValueError):
        build_minimal_scm(START, zone_population=bad)


def test_car_generators_are_made_and_switched_on_at_every_new_game() -> None:
    import struct

    from saearth.scm.minimal import (
        CAR_GENERATOR_FOREVER,
        CAR_GENERATOR_HANDLE,
        CarGenerator,
        build_minimal_scm,
    )

    gens = [
        CarGenerator(10.5, -20.25, 31.0, 90.0, 593, force_spawn=True),
        CarGenerator(1.0, 2.0, 3.0, 180.0, -1, alarm=10, door_lock=10),
    ]
    plain = build_minimal_scm((0.0, 0.0, 10.0))
    scm = build_minimal_scm((0.0, 0.0, 10.0), car_generators=gens)
    assert scm.count(b"\x4b\x01") >= 2 and plain.count(b"\x4b\x01\x06") == 0
    first = (
        b"\x4b\x01"
        + b"\x06"
        + struct.pack("<f", 10.5)
        + b"\x06"
        + struct.pack("<f", -20.25)
        + b"\x06"
        + struct.pack("<f", 31.0)
        + b"\x06"
        + struct.pack("<f", 90.0)
        + b"\x05"
        + struct.pack("<h", 593)
        + b"\x04\xff\x04\xff\x04\x01\x04\x00\x04\x00\x04\x00"
        + b"\x05"
        + struct.pack("<h", 10000)
        + b"\x02"
        + struct.pack("<H", CAR_GENERATOR_HANDLE)
    )
    switch = (
        b"\x4c\x01\x02"
        + struct.pack("<H", CAR_GENERATOR_HANDLE)
        + b"\x04"
        + bytes([CAR_GENERATOR_FOREVER])
    )
    assert first + switch in scm
    assert scm.count(switch) == 2
    with pytest.raises(ValueError):
        build_minimal_scm((0.0, 0.0, 10.0), car_generators=[CarGenerator(0, 0, 0, 0, 12)])
    with pytest.raises(ValueError):
        build_minimal_scm((0.0, 0.0, 10.0), car_generators=[CarGenerator(0, 0, 0, 0)] * 501)
