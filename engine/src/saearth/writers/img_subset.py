"""Copy chosen entries of an existing IMG v2 archive into a new one, byte for byte.

Unlike ``saearth.writers.img.write_img`` (for our own files, which checks names
strictly and sorts them), this keeps the source's entry order and names unchanged
(stock archives have names our own writer refuses, such as names with brackets) and
copies each entry's sectors verbatim, streaming, so a large archive never sits in
memory.

IMG v2 layout: "VER2", u32 entry count, then per entry: u32 offset (sectors), u16 size
(sectors), u16 0, char[24] name (NUL padded); the directory is padded to a whole
sector, then the entries follow in order, each a whole number of 2048-byte sectors.
"""

from __future__ import annotations

import struct
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

SECTOR = 2048
NAME_FIELD = 24
_ENTRY = 32
_COPY_SECTORS = 4096
"""Sectors copied per read (8 MiB)."""


class ImgFormatError(ValueError):
    """The file is not an IMG v2 archive."""


@dataclass(frozen=True)
class ImgEntry:
    name: str
    offset: int
    """In sectors."""
    sectors: int


def read_directory(path: Path) -> list[ImgEntry]:
    """The entries of an IMG v2 archive, in file order."""
    with path.open("rb") as handle:
        head = handle.read(8)
        if len(head) != 8 or head[:4] != b"VER2":
            raise ImgFormatError(f"{path} is not an IMG version 2 archive")
        (count,) = struct.unpack_from("<I", head, 4)
        raw = handle.read(count * _ENTRY)
    if len(raw) != count * _ENTRY:
        raise ImgFormatError(f"{path}: the directory ends early")
    entries = []
    for k in range(count):
        offset, size, _ = struct.unpack_from("<IHH", raw, k * _ENTRY)
        name = raw[k * _ENTRY + 8 : (k + 1) * _ENTRY].split(b"\x00", 1)[0].decode("latin-1")
        entries.append(ImgEntry(name, offset, size))
    return entries


def read_entry(path: Path, entry: ImgEntry) -> bytes:
    with path.open("rb") as handle:
        handle.seek(entry.offset * SECTOR)
        return handle.read(entry.sectors * SECTOR)


def write_subset(
    source: Path,
    entries: Sequence[ImgEntry],
    target: Path,
    progress: Callable[[float], None] | None = None,
) -> int:
    """Write ``entries`` (from ``source``'s directory) to a new archive at ``target``
    in the order given. Returns the bytes written. Writes ``<target>.tmp`` first."""
    header = 8 + _ENTRY * len(entries)
    first = -(-header // SECTOR)
    directory = bytearray(b"VER2" + struct.pack("<I", len(entries)))
    offset = first
    for entry in entries:
        raw = entry.name.encode("latin-1")
        if len(raw) >= NAME_FIELD:
            raise ValueError(f"name too long for an IMG entry: {entry.name}")
        if entry.sectors > 0xFFFF:
            raise ValueError(f"entry too large for IMG v2: {entry.name}")
        directory += struct.pack("<IHH", offset, entry.sectors, 0) + raw.ljust(NAME_FIELD, b"\0")
        offset += entry.sectors
    total = offset * SECTOR
    tmp = target.with_name(target.name + ".tmp")
    target.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with source.open("rb") as src, tmp.open("wb") as out:
        out.write(bytes(directory).ljust(first * SECTOR, b"\x00"))
        written = first * SECTOR
        for entry in entries:
            src.seek(entry.offset * SECTOR)
            left = entry.sectors
            while left:
                step = min(left, _COPY_SECTORS)
                data = src.read(step * SECTOR)
                if len(data) != step * SECTOR:
                    data = data.ljust(step * SECTOR, b"\x00")  # a short last entry
                out.write(data)
                written += len(data)
                left -= step
            if progress is not None:
                progress(written / total)
    tmp.replace(target)
    return written
