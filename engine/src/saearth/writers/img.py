"""IMG version 2 (San Andreas) archive writer.

Own code rather than rwfury's ``Img.create_v2``, which silently truncates long names,
takes a dict (so it cannot report duplicates) and fills the second size field that
stock archives leave at 0. See ``docs/spikes/rwfury-audit.md``.

Layout, as in stock ``gta3.img``::

    "VER2", u32 entry count
    per entry: u32 offset (sectors), u16 size (sectors), u16 0, char[24] name
    file data, each file starting on a 2048-byte sector, zero padded

Entries are sorted by lower-cased name, so the output does not depend on input order.
"""

from __future__ import annotations

import re
import struct
from collections.abc import Iterable
from pathlib import Path

SECTOR = 2048
NAME_FIELD = 24
NAME_MAX = NAME_FIELD - 1  # NUL terminated
MAX_SECTORS = 0xFFFF  # u16 size field: about 128 MiB per file
_NAME_RE = re.compile(r"[A-Za-z0-9_.\-]+")


def _sectors(size: int) -> int:
    return (size + SECTOR - 1) // SECTOR


def write_img(entries: Iterable[tuple[str, bytes]], path: Path) -> None:
    """Write an IMG v2 archive holding ``entries`` as (file name, content) pairs.

    Names are 1..23 characters of A-Z, a-z, 0-9, ``_ . -``. Names that are equal
    ignoring case are rejected, because the game looks entries up case-insensitively.
    Empty files are rejected.
    """
    files: dict[str, tuple[str, bytes]] = {}
    for name, data in entries:
        if not 1 <= len(name) <= NAME_MAX or not _NAME_RE.fullmatch(name):
            raise ValueError(
                f"IMG entry name {name!r} must be 1..{NAME_MAX} characters of A-Z, a-z, 0-9, _ . -"
            )
        key = name.lower()
        if key in files:
            raise ValueError(f"duplicate IMG entry {name!r} (names are case-insensitive)")
        data = bytes(data)
        if not data:
            raise ValueError(f"IMG entry {name!r} is empty")
        if _sectors(len(data)) > MAX_SECTORS:
            raise ValueError(f"IMG entry {name!r} is {len(data)} bytes; the limit is 128 MiB")
        files[key] = (name, data)

    ordered = [files[key] for key in sorted(files)]
    sector = _sectors(8 + 32 * len(ordered))
    directory = bytearray(b"VER2" + struct.pack("<I", len(ordered)))
    for name, data in ordered:
        size = _sectors(len(data))
        directory += struct.pack("<IHH", sector, size, 0)
        directory += name.encode("ascii").ljust(NAME_FIELD, b"\x00")
        sector += size

    with Path(path).open("wb") as f:
        f.write(directory)
        f.write(bytes(-len(directory) % SECTOR))
        for _name, data in ordered:
            f.write(data)
            f.write(bytes(-len(data) % SECTOR))
