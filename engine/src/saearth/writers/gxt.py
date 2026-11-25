"""Game text: San Andreas GXT files (read, merge, write) and ModLoader FXT files.

GXT (San Andreas, checked read only against the developer's stock american.gxt, and
gta-reversed ``CText::Load`` / ``CKeyArray``):

    u16 version (4), u16 bits per character (8)
    "TABL" u32 size, then size / 12 entries: char name[8], u32 file offset
    each table at its offset, in TABL order, the start aligned to 4 bytes with zeros:
        a mission table first repeats its name in 8 bytes; MAIN (always first) does not
        "TKEY" u32 size, then size / 8 entries: u32 offset into TDAT data, u32 key hash,
            sorted by hash (the game finds keys by binary search)
        "TDAT" u32 size, then NUL-terminated 8-bit strings

The key hash is CRC-32 of the upper-case key without the final inversion (``CKeyGen::
GetUppercaseKey``): ``zlib.crc32(key.upper()) ^ 0xFFFFFFFF``. Only hashes are stored, so
a key's name cannot be read back. Zone names are looked up in the MAIN table (the game
keeps MAIN and one mission table loaded; ``TheText.Get`` searches MAIN first).

Stock strings are laid out in their own order, not hash order, and the stock file ends
without padding. ``read_gxt`` keeps the string order, so ``write_gxt(read_gxt(data))``
gives back the same bytes for the stock file. ``merge_main`` replaces the text of keys
that exist in place and appends new keys at the end of MAIN's strings.

FXT (ModLoader ``std.text``; parser ``src/shared/fxt_parser/fxt_parser.hpp`` in the
upstream repo): plain text, one ``KEY text`` per line, ``#`` starts a comment, the key
ends at the first whitespace, the text is the rest of the line with trailing whitespace
trimmed, lines up to 1023 bytes. ModLoader hashes keys over their first 7 characters and
its hook on ``CText::Get`` answers from the FXT entries before the GXT, so an FXT entry
overrides a stock key of the same name (``fxt.hpp``: ``GxtHook`` checks ``FindFromKey``
first, then calls the original function).
"""

from __future__ import annotations

import re
import struct
import zlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

GXT_VERSION = 4
GXT_ENCODING_BITS = 8
TABLE_NAME_SIZE = 8
MAIN_TABLE = "MAIN"
MAX_KEY_LEN = 7
"""Zone keys are 8-byte fields; ModLoader's FXT hash reads at most 7 characters."""
FXT_MAX_LINE = 1023

_KEY_RE = re.compile(r"[A-Z0-9_]+")
_FXT_KEY_RE = re.compile(r"[A-Za-z0-9_]+")


class GxtFormatError(ValueError):
    """Raised for malformed GXT data on read and for invalid input on write."""


def gxt_key_hash(key: str) -> int:
    """The hash the game stores for ``key`` (upper-cased first)."""
    return zlib.crc32(key.upper().encode("ascii")) ^ 0xFFFFFFFF


def check_key(key: str) -> None:
    if not key or len(key) > MAX_KEY_LEN or not _KEY_RE.fullmatch(key):
        raise GxtFormatError(f"text key {key!r} must be 1..{MAX_KEY_LEN} of A-Z, 0-9 and '_'")


def check_text(text: bytes) -> None:
    """Game text is 8-bit; no NUL, no line breaks (a line break ends an FXT entry)."""
    if b"\x00" in text or b"\n" in text or b"\r" in text:
        raise GxtFormatError(f"text may not contain NUL or line breaks: {text!r}")


@dataclass(frozen=True)
class GxtTable:
    name: str
    entries: tuple[tuple[int, bytes], ...]
    """(key hash, text) in the order the strings are laid out in TDAT."""

    def get(self, key: str) -> bytes | None:
        wanted = gxt_key_hash(key)
        for h, text in self.entries:
            if h == wanted:
                return text
        return None

    def hashes(self) -> frozenset[int]:
        return frozenset(h for h, _ in self.entries)


@dataclass(frozen=True)
class Gxt:
    tables: tuple[GxtTable, ...]
    """MAIN first, then the mission tables in TABL order."""

    @property
    def main(self) -> GxtTable:
        return self.tables[0]


def _chunk(data: bytes, offset: int, magic: bytes) -> tuple[int, int]:
    """(data start, size) of the chunk with ``magic`` at ``offset``."""
    if data[offset : offset + 4] != magic:
        raise GxtFormatError(f"expected {magic.decode()} at {offset}")
    (size,) = struct.unpack_from("<I", data, offset + 4)
    start = offset + 8
    if start + size > len(data):
        raise GxtFormatError(f"{magic.decode()} at {offset} runs past the end of the file")
    return start, size


def _read_table(data: bytes, offset: int, name: str, is_main: bool) -> GxtTable:
    pos = offset
    if not is_main:
        stored = data[pos : pos + TABLE_NAME_SIZE].split(b"\x00", 1)[0].decode("ascii")
        if stored != name:
            raise GxtFormatError(f"table {name}: its body is named {stored!r}")
        pos += TABLE_NAME_SIZE
    kstart, ksize = _chunk(data, pos, b"TKEY")
    if ksize % 8:
        raise GxtFormatError(f"table {name}: TKEY size {ksize} is not a multiple of 8")
    dstart, dsize = _chunk(data, kstart + ksize, b"TDAT")
    blob = data[dstart : dstart + dsize]
    keyed: list[tuple[int, int]] = []
    for i in range(ksize // 8):
        text_offset, key_hash = struct.unpack_from("<II", data, kstart + i * 8)
        if text_offset >= dsize:
            raise GxtFormatError(f"table {name}: text offset {text_offset} out of range")
        keyed.append((text_offset, key_hash))
    hashes = [h for _, h in keyed]
    if hashes != sorted(hashes) or len(set(hashes)) != len(hashes):
        raise GxtFormatError(f"table {name}: keys are not sorted and unique")
    offsets = sorted(o for o, _ in keyed)
    if len(set(offsets)) != len(offsets):
        raise GxtFormatError(f"table {name}: two keys share one string")
    by_offset = {o: h for o, h in keyed}
    entries: list[tuple[int, bytes]] = []
    expected = 0
    for o in offsets:
        if o != expected:
            raise GxtFormatError(f"table {name}: strings are not contiguous at {o}")
        end = blob.find(b"\x00", o)
        if end < 0:
            raise GxtFormatError(f"table {name}: string at {o} has no terminator")
        entries.append((by_offset[o], blob[o:end]))
        expected = end + 1
    if expected != dsize:
        raise GxtFormatError(f"table {name}: {dsize - expected} unused bytes after the strings")
    return GxtTable(name, tuple(entries))


def read_gxt(source: bytes | Path) -> Gxt:
    """Parse a San Andreas GXT file (8-bit text only)."""
    data = source.read_bytes() if isinstance(source, Path) else source
    if len(data) < 12:
        raise GxtFormatError("file too short for a GXT header")
    version, bits = struct.unpack_from("<HH", data, 0)
    if version != GXT_VERSION or bits != GXT_ENCODING_BITS:
        raise GxtFormatError(f"not a San Andreas 8-bit GXT (version {version}, {bits} bits)")
    tstart, tsize = _chunk(data, 4, b"TABL")
    if tsize % 12 or tsize == 0:
        raise GxtFormatError(f"TABL size {tsize} is not a positive multiple of 12")
    tables: list[GxtTable] = []
    for i in range(tsize // 12):
        raw_name = data[tstart + i * 12 : tstart + i * 12 + TABLE_NAME_SIZE]
        name = raw_name.split(b"\x00", 1)[0].decode("ascii")
        (offset,) = struct.unpack_from("<I", data, tstart + i * 12 + TABLE_NAME_SIZE)
        tables.append(_read_table(data, offset, name, is_main=i == 0))
    if tables[0].name != MAIN_TABLE:
        raise GxtFormatError(f"first table is {tables[0].name!r}, not {MAIN_TABLE}")
    return Gxt(tuple(tables))


def _table_name(name: str) -> bytes:
    raw = name.encode("ascii")
    if not raw or len(raw) >= TABLE_NAME_SIZE:
        raise GxtFormatError(f"table name {name!r} must be 1..{TABLE_NAME_SIZE - 1} characters")
    return raw.ljust(TABLE_NAME_SIZE, b"\x00")


def _table_body(table: GxtTable, is_main: bool) -> bytes:
    blob = bytearray()
    keyed: list[tuple[int, int]] = []
    seen: set[int] = set()
    for key_hash, text in table.entries:
        check_text(text)
        if key_hash in seen:
            raise GxtFormatError(f"table {table.name}: key hash {key_hash:#010x} twice")
        seen.add(key_hash)
        keyed.append((key_hash, len(blob)))
        blob += text + b"\x00"
    keyed.sort()
    tkey = b"".join(struct.pack("<II", offset, key_hash) for key_hash, offset in keyed)
    out = bytearray() if is_main else bytearray(_table_name(table.name))
    out += b"TKEY" + struct.pack("<I", len(tkey)) + tkey
    out += b"TDAT" + struct.pack("<I", len(blob)) + blob
    return bytes(out)


def write_gxt(gxt: Gxt) -> bytes:
    """The bytes of a GXT file: tables in order, each start aligned to 4 bytes."""
    if not gxt.tables or gxt.tables[0].name != MAIN_TABLE:
        raise GxtFormatError(f"the first table must be {MAIN_TABLE}")
    names = [t.name for t in gxt.tables]
    if len(set(names)) != len(names):
        raise GxtFormatError("table names must be unique")
    header = struct.pack("<HH", GXT_VERSION, GXT_ENCODING_BITS)
    tabl_size = 12 * len(gxt.tables)
    pos = len(header) + 8 + tabl_size
    bodies: list[bytes] = []
    entries = bytearray()
    for i, table in enumerate(gxt.tables):
        pos += -pos % 4
        entries += _table_name(table.name) + struct.pack("<I", pos)
        body = _table_body(table, is_main=i == 0)
        bodies.append(body)
        pos += len(body)
    out = bytearray(header + b"TABL" + struct.pack("<I", tabl_size) + entries)
    for body in bodies:
        out += bytes(-len(out) % 4)
        out += body
    return bytes(out)


def merge_main(gxt: Gxt, texts: Mapping[str, bytes], *, allow_override: Iterable[str] = ()) -> Gxt:
    """A copy of ``gxt`` with ``texts`` (key name to 8-bit text) set in MAIN.

    A key whose hash is already in MAIN is an error unless it is listed in
    ``allow_override``: a new key that happens to share a stock hash would silently
    replace stock text. Existing strings keep their place; new keys are appended in
    sorted key order (deterministic)."""
    allowed = {k.upper() for k in allow_override}
    main = gxt.main
    existing = main.hashes()
    new: dict[int, bytes] = {}
    for key in sorted(texts):
        check_key(key)
        text = texts[key]
        check_text(text)
        h = gxt_key_hash(key)
        if h in existing and key.upper() not in allowed:
            raise GxtFormatError(f"key {key} already exists in {MAIN_TABLE} (hash {h:#010x})")
        if h in new:
            raise GxtFormatError(f"key {key} collides with another new key (hash {h:#010x})")
        new[h] = text
    replaced = [(h, new.pop(h) if h in new else text) for h, text in main.entries]
    appended = [(gxt_key_hash(k), texts[k]) for k in sorted(texts) if gxt_key_hash(k) in new]
    merged = GxtTable(main.name, tuple(replaced + appended))
    return Gxt((merged, *gxt.tables[1:]))


def write_gxt_file(path: Path, gxt: Gxt) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(write_gxt(gxt))


# --------------------------------------------------------------------------------------
# FXT
# --------------------------------------------------------------------------------------


def format_fxt(texts: Mapping[str, str], header: str = "") -> str:
    """FXT text: ``KEY text`` lines sorted by key; ``header`` lines become comments.

    Text is checked to be printable ASCII without ``#`` (a comment would cut it) and
    without ``~`` (it starts a game formatting code); keys follow ``check_key``."""
    out = [f"# {line}".rstrip() for line in header.splitlines()]
    for key in sorted(texts):
        check_key(key)
        text = texts[key]
        if not text or text != text.strip():
            raise GxtFormatError(f"text for {key} is empty or has outer whitespace")
        if any(not (0x20 <= ord(ch) < 0x7F) or ch in "#~" for ch in text):
            raise GxtFormatError(f"text for {key} has a character FXT cannot carry: {text!r}")
        line = f"{key} {text}"
        if len(line) > FXT_MAX_LINE:
            raise GxtFormatError(f"line for {key} is longer than {FXT_MAX_LINE} bytes")
        out.append(line)
    return "\n".join(out) + "\n"


def parse_fxt(source: str | Path) -> dict[str, str]:
    """Entries of an FXT file, read the way ModLoader's parser reads them."""
    text = source.read_bytes().decode("latin-1") if isinstance(source, Path) else source
    found: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0]
        parts = re.split(r"[ \t\v\f]", line, maxsplit=1)
        if len(parts) != 2 or not parts[0] or not parts[1]:
            continue
        key, value = parts[0], parts[1].rstrip(" \t\v\f")
        if not _FXT_KEY_RE.fullmatch(key) or not value:
            continue
        found[key.upper()] = value
    return found


def write_fxt(path: Path, texts: Mapping[str, str], header: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(format_fxt(texts, header).encode("ascii"))
