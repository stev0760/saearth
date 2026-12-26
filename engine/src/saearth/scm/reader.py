"""Read the user's stock scripts instruction by instruction: what a later patch needs.

A stock streamed script (one entry of ``data/script/script.img``) is a block of code
like a mission block: it runs from its first byte, its jumps inside itself are
negative (minus the offset from the script's start), a positive jump target is an
offset in the main part of the running ``main.scm`` (a few stock scripts call a main
subroutine or start a main thread that way), and its size is the one in the stock ``main.scm``'s
streamed-script table, not the sector-rounded size in ``script.img``
(``saearth.scm.stock``). ``read_streamed`` walks one whole script with
``saearth.scm.walk``, checks that every jump lands on an instruction it found, and
returns the instruction list with its jumps into the main part and, for each
instruction, every global it names and
every float literal and float triple with the byte offset of its value, so a patch step
can rewrite a value in place without decompiling anything.

``read_main`` does the same for the main part and every mission block of a whole
``main.scm``.

Everything here is read from the user's own files (``SAEARTH_SA_INSTALL``) and kept in
memory only; nothing read is written to the repo or a map (rule 1). The reader never
writes a script.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from saearth.catalog.sources import ImgArchive
from saearth.scm import walk as _w
from saearth.scm.stock import StockHeader, _segments, parse_header, parse_missions

__all__ = [
    "FloatRef",
    "FloatTriple",
    "GlobalRef",
    "MainScript",
    "ReadInstruction",
    "ScriptBlock",
    "StreamedScript",
    "merge_ranges",
    "read_installed_streamed",
    "read_main",
    "read_streamed",
    "read_streamed_bytes",
    "read_streamed_data",
]

FLOAT = 0x06


@dataclass(frozen=True)
class GlobalRef:
    """One global variable the instruction names."""

    value_pos: int
    """Byte offset of the u16 global offset, from the start of the walked block."""
    offset: int
    """Byte offset of the global in the global space."""
    size: int
    """Bytes of global space covered: 4 for a plain global, 8 or 16 for a text global,
    the whole span for an array's base; 4 for a global used as an array index."""
    operand: int
    """Index of the operand among the instruction's operands."""


@dataclass(frozen=True)
class FloatRef:
    """One float literal (type byte 06)."""

    value_pos: int
    """Byte offset of the 4 bytes of the value, from the start of the walked block."""
    value: float
    operand: int


@dataclass(frozen=True)
class FloatTriple:
    """Three float literals in a row in one instruction: where a stock script keeps a
    position (x, y, z) or a box corner. Which triples are positions is up to the caller
    (a size, a colour or an offset can also be three floats)."""

    value_pos: tuple[int, int, int]
    value: tuple[float, float, float]
    operand: int
    """Index of the first of the three operands."""


@dataclass(frozen=True)
class ReadInstruction:
    instruction: _w.Instruction
    globals: tuple[GlobalRef, ...]
    floats: tuple[FloatRef, ...]
    triples: tuple[FloatTriple, ...]
    """Non-overlapping, from the first operand on: four floats in a row give one
    triple (the first three)."""

    @property
    def pos(self) -> int:
        return self.instruction.pos

    @property
    def opcode(self) -> int:
        return self.instruction.opcode


@dataclass(frozen=True)
class ScriptBlock:
    """One walked block of code: a streamed script, the main part or a mission block."""

    name: str
    start: int
    """Byte offset of the block in the data it was read from (0 for a streamed
    script)."""
    end: int
    code: tuple[ReadInstruction, ...]

    def global_refs(self) -> list[GlobalRef]:
        return [g for ins in self.code for g in ins.globals]

    def global_ranges(self) -> tuple[tuple[int, int], ...]:
        """Every global byte the block names, as merged (start, end exclusive) ranges;
        ranges that touch are joined."""
        return merge_ranges((g.offset, g.offset + g.size) for g in self.global_refs())

    def floats(self) -> list[FloatRef]:
        return [f for ins in self.code for f in ins.floats]

    def triples(self) -> list[FloatTriple]:
        return [t for ins in self.code for t in ins.triples]

    def at(self, pos: int) -> ReadInstruction:
        """The instruction that starts at ``pos``."""
        for ins in self.code:
            if ins.pos == pos:
                return ins
        raise KeyError(pos)


@dataclass(frozen=True)
class StreamedScript(ScriptBlock):
    number: int = -1
    """Position in the stock streamed-script table (the number 0913 and 08A9 take)."""
    main_jumps: tuple[tuple[int, int], ...] = ()
    """(position of the int32 value, main-part offset) of each jump into the main part
    of the running main.scm (GOSUB or START_NEW_SCRIPT with a positive target)."""


@dataclass(frozen=True)
class MainScript:
    main: ScriptBlock
    missions: tuple[ScriptBlock, ...]


def merge_ranges(ranges: Iterable[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    out: list[list[int]] = []
    for a, b in sorted(ranges):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return tuple((a, b) for a, b in out)


def _read(ins: _w.Instruction) -> ReadInstruction:
    globals_: list[GlobalRef] = []
    floats: list[FloatRef] = []
    for k, o in enumerate(ins.operands):
        if o.tag in _w.GLOBAL_TAGS:
            assert isinstance(o.value, int)
            globals_.append(GlobalRef(o.pos + 1, o.value, _w.TEXT_GLOBAL_SIZE[o.tag], k))
        elif o.tag in _w.GLOBAL_ARRAY_TAGS or o.tag in _w.LOCAL_ARRAY_TAGS:
            assert isinstance(o.value, tuple)
            base, index, size, flags = o.value
            if o.tag in _w.GLOBAL_ARRAY_TAGS:
                width = {0x07: 4, 0x0C: 8, 0x12: 16}[o.tag]
                globals_.append(GlobalRef(o.pos + 1, base, width * max(size, 1), k))
            if flags & _w.ARRAY_INDEX_GLOBAL:
                globals_.append(GlobalRef(o.pos + 3, index, 4, k))
        elif o.tag == FLOAT:
            assert isinstance(o.value, float)
            floats.append(FloatRef(o.pos + 1, o.value, k))
    triples: list[FloatTriple] = []
    ops = ins.operands
    k = 0
    while k + 2 < len(ops):
        if ops[k].tag == ops[k + 1].tag == ops[k + 2].tag == FLOAT:
            trio = ops[k : k + 3]
            values = tuple(float(o.value) for o in trio if isinstance(o.value, float))
            assert len(values) == 3
            triples.append(
                FloatTriple(
                    (trio[0].pos + 1, trio[1].pos + 1, trio[2].pos + 1),
                    (values[0], values[1], values[2]),
                    k,
                )
            )
            k += 3
        else:
            k += 1
    return ReadInstruction(ins, tuple(globals_), tuple(floats), tuple(triples))


def _block(name: str, code: Sequence[_w.Instruction], start: int, end: int) -> ScriptBlock:
    return ScriptBlock(name, start, end, tuple(_read(ins) for ins in code))


def read_streamed_bytes(name: str, data: bytes, number: int = -1) -> StreamedScript:
    """Walk the streamed script ``data`` (exactly its table size, no sector padding).

    Raises ``walk.WalkError`` when a command is unknown, the walk does not end at the
    end of the data, or a negative jump does not land on one of its instructions.
    Positive jumps (into the main part) are returned in ``main_jumps``; ``read_streamed``
    checks them against the main.scm it reads."""
    code = _w.walk(data)
    outer = _w.check_targets(code, 0)
    block = _block(name, code, 0, len(data))
    return StreamedScript(
        block.name, 0, block.end, block.code, number=number, main_jumps=tuple(outer)
    )


def _streamed_data(header: StockHeader, img: ImgArchive, name: str) -> tuple[int, bytes]:
    wanted = name.upper()
    for number, (entry_name, size) in enumerate(header.streamed):
        if entry_name.upper() == wanted:
            entry = img.by_name.get(entry_name.lower() + ".scm")
            if entry is None:
                raise KeyError(f"{name} is in main.scm's table but not in script.img")
            data = img.read(entry)
            if len(data) < size:
                raise _w.WalkError(f"{name}: script.img holds {len(data)} bytes, not {size}")
            return number, bytes(data[:size])
    raise KeyError(f"{name} is not in main.scm's streamed-script table")


def read_streamed(main_scm: Path, script_img: Path, name: str) -> StreamedScript:
    """The streamed script ``name`` (case ignored) of ``script_img``, sized and numbered
    by the streamed-script table of ``main_scm``. Its jumps into the main part must
    land on instructions of ``main_scm``'s main part."""
    main = Path(main_scm).read_bytes()
    header = parse_header(main[: 1 << 16])
    with ImgArchive(Path(script_img)) as img:
        number, data = _streamed_data(header, img, name)
    script = read_streamed_bytes(name.upper(), data, number)
    if script.main_jumps:
        starts = {ins.pos for ins in _main_code(main)}
        for vpos, target in script.main_jumps:
            if target not in starts:
                raise _w.WalkError(
                    f"{script.name}: jump at {vpos} to main offset {target} is not an instruction"
                )
    return script


def read_streamed_data(main_scm: Path, script_img: Path, name: str) -> tuple[int, bytes]:
    """(number in the streamed-script table of ``main_scm``, bytes) of the streamed
    script ``name`` (case ignored) of ``script_img``, sized by that table: what a patch
    step copies and rewrites in memory (``saearth.scm.modshops``)."""
    header = parse_header(Path(main_scm).read_bytes()[: 1 << 16])
    with ImgArchive(Path(script_img)) as img:
        return _streamed_data(header, img, name)


def read_installed_streamed(install: Path, name: str) -> StreamedScript:
    """``read_streamed`` on the scripts of a San Andreas install (only read)."""
    folder = Path(install) / "data" / "script"
    return read_streamed(folder / "main.scm", folder / "script.img", name)


def _main_code(data: bytes) -> list[_w.Instruction]:
    return _w.walk(data, _segments(data)[-1][2], parse_missions(data).main_size)


def read_main(data: bytes) -> MainScript:
    """The main part and every mission block of a whole ``main.scm``. Jumps in the main
    part must land on main-part instructions; a mission block's negative jumps on its
    own instructions and its positive ones on main-part instructions."""
    table = parse_missions(data)
    code_start = _segments(data)[-1][2]
    main_code = _w.walk(data, code_start, table.main_size)
    starts = {ins.pos for ins in main_code}
    for ins in main_code:
        for vpos, target in ins.targets():
            if target not in starts:
                raise _w.WalkError(f"main part: jump at {vpos} to {target} is not an instruction")
    blocks = []
    for k in range(len(table.offsets)):
        start, end = table.block(k)
        code = _w.walk(data, start, end)
        for vpos, target in _w.check_targets(code, start):
            if target not in starts:
                raise _w.WalkError(
                    f"mission {k}: jump at {vpos} to {target} is not a main-part instruction"
                )
        blocks.append(_block(f"mission {k}", code, start, end))
    return MainScript(_block("main", main_code, code_start, table.main_size), tuple(blocks))
