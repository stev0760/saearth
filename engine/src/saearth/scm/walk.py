"""Walk San Andreas script bytes instruction by instruction, without decompiling.

An instruction is a 16-bit command number (bit 15 set: the condition is negated) and
its parameters. Every parameter starts with a type byte that fixes its length:

    00        end of a variable-length list (no value)
    01        int32            02  global variable (u16 byte offset)
    03        local (u16 index) 04  int8          05  int16         06  float32
    07 0C 12  global array     08 0D 13  local array   (u16 base, u16 index variable,
              u8 size, u8 flags; flags bit 7: the index variable is a global)
    09        8-byte string    0E  length-prefixed string (u8 length, then the text)
    0A 10     global text variable (8 and 16 bytes; u16 byte offset)
    0B 11     local text variable (u16 index)
    0F        16-byte string

How many parameters a command takes is not in the bytes; ``saearth.scm.opcodes``
holds the counts. The walker refuses what it does not know (an unknown command, an
unknown type byte) instead of guessing, so a walk that succeeds has read every byte as
the game would. One command has no type bytes: 05B6 (SAVE_STRING_TO_DEBUG_FILE) is
followed by 128 untyped bytes the game skips; the walker keeps them as one operand of
the pseudo type ``DEBUG_BYTES`` (the stock main part has 211 of them).

Jump targets inside a mission block are negative: minus the offset from the block's
start (the game adds the block's base). Positive targets are absolute offsets in the
main part of the script. ``Instruction.targets`` gives both, with the position of each
32-bit value so it can be patched in place.
"""

from __future__ import annotations

import struct
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from saearth.scm.opcodes import LABEL_PARAMS, PARAM_COUNTS, VARARGS

__all__ = [
    "DEBUG_BYTES",
    "GLOBAL_ARRAY_TAGS",
    "GLOBAL_TAGS",
    "Instruction",
    "Operand",
    "WalkError",
    "check_targets",
    "global_refs",
    "highest_local",
    "walk",
]

NEGATED = 0x8000
OP_DEBUG_STRING = 0x05B6
DEBUG_BYTES = 0x100
"""Pseudo type of the 128 untyped bytes after 05B6 (no type byte in the data)."""
DEBUG_LENGTH = 128

GLOBAL_TAGS = frozenset({0x02, 0x0A, 0x10})
"""Type bytes whose u16 value is a global byte offset."""
GLOBAL_ARRAY_TAGS = frozenset({0x07, 0x0C, 0x12})
LOCAL_ARRAY_TAGS = frozenset({0x08, 0x0D, 0x13})
ARRAY_INDEX_GLOBAL = 0x80
TEXT_GLOBAL_SIZE = {0x02: 4, 0x0A: 8, 0x10: 16}
"""Bytes of global space a global operand of each type covers."""

_FIXED = {0x01: 4, 0x02: 2, 0x03: 2, 0x04: 1, 0x05: 2, 0x06: 4, 0x09: 8, 0x0A: 2}
_FIXED.update({0x0B: 2, 0x0F: 16, 0x10: 2, 0x11: 2})
for _t in GLOBAL_ARRAY_TAGS | LOCAL_ARRAY_TAGS:
    _FIXED[_t] = 6


class WalkError(ValueError):
    """The bytes are not script code the walker can read exactly."""


@dataclass(frozen=True)
class Operand:
    pos: int
    """Offset of the type byte, relative to the start of the walked data (for
    ``DEBUG_BYTES``: of the first of the 128 bytes)."""
    tag: int
    value: int | float | str | bytes | tuple[int, int, int, int] | None
    """int for 01 02 03 04 05 0A 0B 10 11, float for 06, str for 09 0E 0F, (base,
    index variable, size, flags) for arrays, None for 00, the raw bytes for
    ``DEBUG_BYTES``."""

    @property
    def size(self) -> int:
        if self.tag == 0x00:
            return 1
        if self.tag == DEBUG_BYTES:
            return DEBUG_LENGTH
        if self.tag == 0x0E:
            assert isinstance(self.value, str)
            return 2 + len(self.value.encode("latin-1"))
        return 1 + _FIXED[self.tag]


@dataclass(frozen=True)
class Instruction:
    pos: int
    opcode: int
    """Without the negation bit."""
    negated: bool
    operands: tuple[Operand, ...]
    end: int

    def targets(self) -> list[tuple[int, int]]:
        """(position of the int32 value, target) of each jump parameter."""
        out = []
        for k in LABEL_PARAMS.get(self.opcode, ()):
            if k >= len(self.operands):
                raise WalkError(f"command {self.opcode:04X} at {self.pos} lacks parameter {k}")
            o = self.operands[k]
            if o.tag != 0x01:
                raise WalkError(f"jump target of {self.opcode:04X} at {self.pos} is not an int32")
            assert isinstance(o.value, int)
            out.append((o.pos + 1, o.value))
        return out


def _operand(data: bytes, pos: int, end: int) -> Operand:
    if pos >= end:
        raise WalkError(f"parameter runs past the end at {pos}")
    tag = data[pos]
    if tag == 0x00:
        return Operand(pos, tag, None)
    if tag == 0x0E:
        if pos + 2 > end:
            raise WalkError(f"string runs past the end at {pos}")
        n = data[pos + 1]
        if pos + 2 + n > end:
            raise WalkError(f"string runs past the end at {pos}")
        return Operand(pos, tag, data[pos + 2 : pos + 2 + n].decode("latin-1"))
    size = _FIXED.get(tag)
    if size is None:
        raise WalkError(f"unknown parameter type {tag:#04x} at {pos}")
    if pos + 1 + size > end:
        raise WalkError(f"parameter runs past the end at {pos}")
    body = data[pos + 1 : pos + 1 + size]
    value: int | float | str | tuple[int, int, int, int]
    if tag == 0x01:
        value = struct.unpack("<i", body)[0]
    elif tag in (0x02, 0x03, 0x0A, 0x0B, 0x10, 0x11):
        value = struct.unpack("<H", body)[0]
    elif tag == 0x04:
        value = struct.unpack("<b", body)[0]
    elif tag == 0x05:
        value = struct.unpack("<h", body)[0]
    elif tag == 0x06:
        value = struct.unpack("<f", body)[0]
    elif tag in (0x09, 0x0F):
        value = body.split(b"\x00", 1)[0].decode("latin-1")
    else:
        value = struct.unpack("<HHBB", body)
    return Operand(pos, tag, value)


def walk(data: bytes, start: int = 0, end: int | None = None) -> list[Instruction]:
    """Every instruction from ``start`` to ``end`` (default: the end of ``data``); the
    last one must end exactly at ``end``."""
    stop = len(data) if end is None else end
    out: list[Instruction] = []
    pos = start
    while pos < stop:
        if pos + 2 > stop:
            raise WalkError(f"half a command at {pos}")
        raw = struct.unpack_from("<H", data, pos)[0]
        opcode = raw & ~NEGATED & 0xFFFF
        q = pos + 2
        ops: list[Operand] = []
        if opcode == OP_DEBUG_STRING:
            if q + DEBUG_LENGTH > stop:
                raise WalkError(f"debug string runs past the end at {pos}")
            ops.append(Operand(q, DEBUG_BYTES, bytes(data[q : q + DEBUG_LENGTH])))
            q += DEBUG_LENGTH
        elif opcode in VARARGS:
            fixed = VARARGS[opcode]
            for _ in range(fixed):
                o = _operand(data, q, stop)
                if o.tag == 0x00:
                    raise WalkError(f"list end in a fixed parameter at {q}")
                ops.append(o)
                q += o.size
            while True:
                o = _operand(data, q, stop)
                ops.append(o)
                q += o.size
                if o.tag == 0x00:
                    break
        elif opcode in PARAM_COUNTS:
            for _ in range(PARAM_COUNTS[opcode]):
                o = _operand(data, q, stop)
                if o.tag == 0x00:
                    raise WalkError(f"list end in a fixed parameter at {q}")
                ops.append(o)
                q += o.size
        else:
            raise WalkError(f"unknown command {opcode:04X} at {pos}")
        out.append(Instruction(pos, opcode, bool(raw & NEGATED), tuple(ops), q))
        pos = q
    if pos != stop:
        raise WalkError(f"the walk ends at {pos}, not at {stop}")
    return out


def check_targets(code: Sequence[Instruction], block_start: int) -> list[tuple[int, int]]:
    """Check that every negative (block-relative) jump lands on an instruction of
    ``code``, a walk of a mission block that begins at ``block_start`` in the walked
    data. Returns the positive (main-part) targets as (value position, target)."""
    starts = {ins.pos - block_start for ins in code}
    external = []
    for ins in code:
        for vpos, target in ins.targets():
            if target < 0:
                if -target not in starts:
                    raise WalkError(
                        f"jump at {ins.pos} to block offset {-target} is not an instruction"
                    )
            elif target == 0:
                raise WalkError(f"jump at {ins.pos} to offset 0")
            else:
                external.append((vpos, target))
    return external


def global_refs(code: Iterable[Instruction]) -> list[tuple[int, int, int]]:
    """(position of the u16 value, global byte offset, bytes covered) of every global
    variable reference: plain and text globals, the base of global arrays and the index
    variable of any array whose index is a global. An array's base covers its whole
    span (size elements of 4, 8 or 16 bytes)."""
    out = []
    for ins in code:
        for o in ins.operands:
            if o.tag in GLOBAL_TAGS:
                assert isinstance(o.value, int)
                out.append((o.pos + 1, o.value, TEXT_GLOBAL_SIZE[o.tag]))
            elif o.tag in GLOBAL_ARRAY_TAGS or o.tag in LOCAL_ARRAY_TAGS:
                assert isinstance(o.value, tuple)
                base, index, size, flags = o.value
                if o.tag in GLOBAL_ARRAY_TAGS:
                    width = {0x07: 4, 0x0C: 8, 0x12: 16}[o.tag]
                    out.append((o.pos + 1, base, width * max(size, 1)))
                if flags & ARRAY_INDEX_GLOBAL:
                    out.append((o.pos + 3, index, 4))
    return out


def highest_local(code: Iterable[Instruction]) -> int:
    """The highest local variable index the code uses (-1 for none), counting the
    slots of local text variables and local arrays; the timers 32 and 33 of a mission
    count as ordinary locals here."""
    top = -1
    for ins in code:
        for o in ins.operands:
            if o.tag == 0x03:
                assert isinstance(o.value, int)
                top = max(top, o.value)
            elif o.tag in (0x0B, 0x11):
                assert isinstance(o.value, int)
                top = max(top, o.value + (1 if o.tag == 0x0B else 3))
            elif o.tag in LOCAL_ARRAY_TAGS or o.tag in GLOBAL_ARRAY_TAGS:
                assert isinstance(o.value, tuple)
                base, index, size, flags = o.value
                if o.tag in LOCAL_ARRAY_TAGS:
                    per = {0x08: 1, 0x0D: 2, 0x13: 4}[o.tag]
                    top = max(top, base + per * max(size, 1) - 1)
                if not flags & ARRAY_INDEX_GLOBAL:
                    top = max(top, index)
    return top
