"""Read the header tables of the user's own stock main.scm at build time.

Two tables of the stock script are what the stock streamed scripts (script.img) are
coupled to, besides the global variables:

- the **model name table** (header segment 1): a streamed script that names a model by
  a negative number means entry ``-n`` of the main script's table (for example the food
  trays the fast-food scripts create), so a main.scm that runs those scripts must carry
  the same names at the same positions;
- the **streamed script table** (header segment 3): one entry per script, with its name
  (which must exist in script.img) and its size in bytes. The game reads the scripts'
  sizes from here, not from script.img, and numbers them by their position here; stock
  scripts start each other by those numbers (gta-reversed
  ``CStreamedScripts::ReadStreamedScriptData``).

Both are read from the user's install (``SAEARTH_SA_INSTALL``) and written only into the
built map folder (rule 1: nothing read here is committed or shared). Only names and
sizes are read; no script code.

Header layout: see ``saearth.scm.minimal``. Model names are 24 bytes, NUL padded;
streamed entries are a 20-byte name, a 32-bit offset (ignored by the game) and a 32-bit
size.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "MODEL_NAME_LEN",
    "SCRIPT_NAME_LEN",
    "MissionTable",
    "StockHeader",
    "StockScmError",
    "parse_header",
    "parse_missions",
    "read_header",
]

MODEL_NAME_LEN = 24
SCRIPT_NAME_LEN = 20
_SEGMENTS = 6
_GOTO = 0x0002


class StockScmError(ValueError):
    """The file is not a San Andreas main.scm with the expected header."""


@dataclass(frozen=True)
class StockHeader:
    model_names: tuple[str, ...]
    """Entry 0 first (stock: blank)."""
    streamed: tuple[tuple[str, int], ...]
    """(name, size in bytes) in table order."""
    largest_streamed: int
    global_space: int
    """Bytes of global variable space (segment 0 body)."""


def _segments(data: bytes) -> list[tuple[int, int, int]]:
    """(start, tag, next) of the six header segments."""
    out = []
    pos = 0
    for _ in range(_SEGMENTS):
        if pos + 8 > len(data):
            raise StockScmError("header ends early")
        op, arg_type, target = struct.unpack_from("<HBi", data, pos)
        if op != _GOTO or arg_type != 1 or not pos < target <= len(data):
            raise StockScmError(f"no header jump at byte {pos}")
        out.append((pos, data[pos + 7], target))
        pos = target
    return out


def _name(raw: bytes) -> str:
    return raw.split(b"\x00", 1)[0].decode("latin-1")


def parse_header(data: bytes) -> StockHeader:
    segs = _segments(data)
    expected = (ord("s"), 0, 1, 2, 3, 4)
    if tuple(tag for _, tag, _ in segs) != expected:
        raise StockScmError("segment tags are not those of a San Andreas main.scm")
    start, _, end = segs[1]
    (count,) = struct.unpack_from("<I", data, start + 8)
    if start + 12 + count * MODEL_NAME_LEN > end:
        raise StockScmError("model name table runs past its segment")
    names = tuple(
        _name(data[start + 12 + k * MODEL_NAME_LEN : start + 12 + (k + 1) * MODEL_NAME_LEN])
        for k in range(count)
    )
    start, _, end = segs[3]
    largest, n = struct.unpack_from("<II", data, start + 8)
    entry = SCRIPT_NAME_LEN + 8
    if start + 16 + n * entry > end:
        raise StockScmError("streamed script table runs past its segment")
    streamed = []
    for k in range(n):
        base = start + 16 + k * entry
        name = _name(data[base : base + SCRIPT_NAME_LEN])
        (size,) = struct.unpack_from("<I", data, base + SCRIPT_NAME_LEN + 4)
        streamed.append((name, int(size)))
    g_start, _, g_end = segs[0]
    return StockHeader(names, tuple(streamed), int(largest), g_end - g_start - 8)


def read_header(path: Path) -> StockHeader:
    """The header tables of the main.scm at ``path`` (only its first 64 kB are read)."""
    with Path(path).open("rb") as handle:
        data = handle.read(1 << 16)
    return parse_header(data)


@dataclass(frozen=True)
class MissionTable:
    """Header segment 2: where the main part ends and where each mission block starts.

    Layout: u32 main size, u32 largest mission size, u16 mission count, u16 exclusive
    mission count, u32 largest local-variable count, then one u32 absolute file offset
    per mission. A mission block runs from its offset to the next one (the last to the
    end of the file)."""

    main_size: int
    largest_mission: int
    exclusive: int
    largest_locals: int
    offsets: tuple[int, ...]
    file_size: int

    def block(self, index: int) -> tuple[int, int]:
        """(start, end) file offsets of mission ``index``."""
        start = self.offsets[index]
        end = self.offsets[index + 1] if index + 1 < len(self.offsets) else self.file_size
        return start, end


def parse_missions(data: bytes) -> MissionTable:
    """The mission table of a whole main.scm (ours or stock), checked for consistency:
    offsets rising, the first at or after the main part, the last inside the file."""
    segs = _segments(data)
    start, tag, end = segs[2]
    if tag != 1:
        raise StockScmError("segment 2 is not the mission table")
    if start + 8 + 16 > end:
        raise StockScmError("mission table is too short")
    main_size, largest, count, exclusive, locals_ = struct.unpack_from("<IIHHI", data, start + 8)
    if start + 24 + 4 * count > end:
        raise StockScmError("mission offsets run past their segment")
    offsets = struct.unpack_from(f"<{count}I", data, start + 24)
    if main_size > len(data):
        raise StockScmError("main size is past the end of the file")
    previous = main_size
    for k, off in enumerate(offsets):
        if off < previous or off >= len(data):
            raise StockScmError(f"mission {k} offset {off} is out of order or outside the file")
        previous = off
    return MissionTable(
        int(main_size), int(largest), int(exclusive), int(locals_), tuple(offsets), len(data)
    )
