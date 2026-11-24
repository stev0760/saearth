from __future__ import annotations

import struct
from pathlib import Path

import pytest
from rwfury import Img

from saearth.writers.img import SECTOR, write_img

ENTRIES = [
    ("zeta.dff", b"z" * 5000),
    ("Alpha.col", b"a" * 2048),
    ("mid.txd", bytes(range(256)) * 9),
    ("b.ipl", b"\x01"),
]


def test_round_trip(tmp_path: Path) -> None:
    out = tmp_path / "test.img"
    write_img(ENTRIES, out)
    data = out.read_bytes()
    assert len(data) % SECTOR == 0
    assert data[:4] == b"VER2"
    assert struct.unpack_from("<I", data, 4)[0] == len(ENTRIES)

    img = Img.from_file(str(out))
    assert img.version == 2
    assert [e.name for e in img.entries] == ["Alpha.col", "b.ipl", "mid.txd", "zeta.dff"]
    want = dict(ENTRIES)
    previous_end = SECTOR  # directory fits in the first sector
    for i, e in enumerate(img.entries):
        assert e.offset % SECTOR == 0
        assert e.offset == previous_end
        content = want[e.name]
        assert e.size == -(-len(content) // SECTOR) * SECTOR
        got = img.read(e.name)
        assert got[: len(content)] == content
        assert not any(got[len(content) :])  # zero padding
        previous_end = e.offset + e.size
        # stock layout: size in the first u16, the second u16 is 0
        _off, size, zero = struct.unpack_from("<IHH", data, 8 + 32 * i)
        assert (size * SECTOR, zero) == (e.size, 0)
    assert previous_end == len(data)


def test_order_independent_and_deterministic(tmp_path: Path) -> None:
    write_img(ENTRIES, tmp_path / "a.img")
    write_img(list(reversed(ENTRIES)), tmp_path / "b.img")
    assert (tmp_path / "a.img").read_bytes() == (tmp_path / "b.img").read_bytes()


def test_empty_archive(tmp_path: Path) -> None:
    write_img([], tmp_path / "e.img")
    img = Img.from_file(str(tmp_path / "e.img"))
    assert img.entries == []
    assert (tmp_path / "e.img").stat().st_size == SECTOR


def test_large_directory_spans_sectors(tmp_path: Path) -> None:
    entries = [(f"f{i:03d}.dat", bytes([i % 251 + 1])) for i in range(100)]  # 8 + 3200 bytes
    write_img(entries, tmp_path / "big.img")
    img = Img.from_file(str(tmp_path / "big.img"))
    assert img.entries[0].offset == 2 * SECTOR
    assert img.read("f099.dat")[:1] == bytes([99 % 251 + 1])


@pytest.mark.parametrize(
    "entries",
    [
        [("a.dff", b"1"), ("A.DFF", b"2")],
        [("a" * 24, b"1")],
        [("", b"1")],
        [("sub/a.dff", b"1")],
        [("a.dff", b"")],
    ],
)
def test_invalid_entries(tmp_path: Path, entries: list[tuple[str, bytes]]) -> None:
    with pytest.raises(ValueError):
        write_img(entries, tmp_path / "x.img")
