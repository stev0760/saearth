"""GXT and FXT text: write, read back, compare; merging; the stock files (read only)."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest

from saearth.writers.gxt import (
    Gxt,
    GxtFormatError,
    GxtTable,
    format_fxt,
    gxt_key_hash,
    merge_main,
    parse_fxt,
    read_gxt,
    write_fxt,
    write_gxt,
    write_gxt_file,
)


def h(key: str) -> int:
    return gxt_key_hash(key)


SAMPLE = Gxt(
    (
        GxtTable("MAIN", ((h("SAN_AND"), b"San Andreas"), (h("GAN"), b"Ganton"))),
        GxtTable("MIS1", ((h("M1_A"), b"Go to the ~y~car~s~."),)),
        GxtTable("MIS22", ((h("M2_A"), b"x"), (h("M2_B"), b""))),
    )
)


def test_key_hash_is_crc32_without_final_inversion() -> None:
    assert h("san_and") == h("SAN_AND") == zlib.crc32(b"SAN_AND") ^ 0xFFFFFFFF


def test_round_trip_and_layout(tmp_path: Path) -> None:
    data = write_gxt(SAMPLE)
    assert struct.unpack_from("<HH", data, 0) == (4, 8)
    assert data[4:8] == b"TABL"
    assert read_gxt(data) == SAMPLE
    # Tables start on 4-byte boundaries; mission tables repeat their name.
    for i in range(3):
        name, offset = struct.unpack_from("<8sI", data, 12 + i * 12)
        assert offset % 4 == 0
        if i:
            assert data[offset : offset + 8] == name
    path = tmp_path / "text" / "american.gxt"
    write_gxt_file(path, SAMPLE)
    assert read_gxt(path) == SAMPLE


def test_keys_are_sorted_by_hash() -> None:
    data = write_gxt(SAMPLE)
    (offset,) = struct.unpack_from("<I", data, 20)
    assert data[offset : offset + 4] == b"TKEY"
    (size,) = struct.unpack_from("<I", data, offset + 4)
    hashes = [struct.unpack_from("<II", data, offset + 8 + i * 8)[1] for i in range(size // 8)]
    assert hashes == sorted(hashes)


def test_merge_overrides_only_when_allowed() -> None:
    merged = merge_main(
        SAMPLE, {"SN00001": b"Lock Haven", "SAN_AND": b"Lock Haven"}, allow_override=["SAN_AND"]
    )
    back = read_gxt(write_gxt(merged))
    assert back.main.get("SN00001") == b"Lock Haven"
    assert back.main.get("SAN_AND") == b"Lock Haven"
    assert back.main.get("GAN") == b"Ganton"
    assert back.tables[1:] == SAMPLE.tables[1:]
    # Existing strings keep their place; the new one goes last.
    assert [e[0] for e in back.main.entries] == [h("SAN_AND"), h("GAN"), h("SN00001")]
    with pytest.raises(GxtFormatError):
        merge_main(SAMPLE, {"SAN_AND": b"x"})
    with pytest.raises(GxtFormatError):
        merge_main(SAMPLE, {"BAD KEY": b"x"})
    with pytest.raises(GxtFormatError):
        merge_main(SAMPLE, {"OK": b"two\nlines"})


def test_rejects_wrong_files() -> None:
    with pytest.raises(GxtFormatError):
        read_gxt(b"\x00\x01\x10\x00TABL\x00\x00\x00\x00")
    with pytest.raises(GxtFormatError):
        write_gxt(Gxt((GxtTable("MIS1", ()),)))


def test_fxt_round_trip(tmp_path: Path) -> None:
    texts = {"SN00002": "Downtown Lock Haven", "SAN_AND": "Lock Haven", "SN00001": "St. Agnes"}
    text = format_fxt(texts, header="Zone names for one map\nGenerated")
    lines = text.splitlines()
    assert lines[:2] == ["# Zone names for one map", "# Generated"]
    assert lines[2:] == ["SAN_AND Lock Haven", "SN00001 St. Agnes", "SN00002 Downtown Lock Haven"]
    path = tmp_path / "zones.fxt"
    write_fxt(path, texts)
    assert parse_fxt(path) == texts


@pytest.mark.parametrize("bad", ["a # comment", "~r~red", " lead", "", "caf" + chr(0xE9)])
def test_fxt_rejects_text_it_cannot_carry(bad: str) -> None:
    with pytest.raises(GxtFormatError):
        format_fxt({"KEY": bad})


def test_fxt_parser_reads_like_modloader() -> None:
    text = "# c\nKEY1 two words   \nkey2\tTab  # trailing comment\nNOVALUE\n\n"
    assert parse_fxt(text) == {"KEY1": "two words", "KEY2": "Tab"}


@pytest.mark.game_files
def test_stock_gxt_round_trips_byte_for_byte(sa_install: Path) -> None:
    files = sorted((sa_install / "text").glob("*.gxt"))
    assert files
    for path in files:
        data = path.read_bytes()
        assert write_gxt(read_gxt(data)) == data, path.name


@pytest.mark.game_files
def test_stock_merge_and_zone_keys(sa_install: Path) -> None:
    stock = read_gxt(sa_install / "text" / "american.gxt")
    assert stock.main.get("SAN_AND") == b"San Andreas"
    assert stock.main.get("REST") == b"Restricted Area"
    # The generator's key scheme (SN + 5 digits) never hits a stock MAIN key.
    ours = {h(f"SN{i:05d}") for i in range(1, 1000)}
    assert not ours & stock.main.hashes()
    merged = read_gxt(
        write_gxt(merge_main(stock, {"SN00001": b"Lock Haven"}, allow_override=["SAN_AND"]))
    )
    assert merged.main.get("SN00001") == b"Lock Haven"
    assert merged.tables[1:] == stock.tables[1:]
