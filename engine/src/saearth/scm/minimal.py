"""A minimal, story-free main.scm written directly, with no external compiler.

This is the smallest script that boots a new game: it names the main thread, sets a
few global rules, creates the player at a given point, fades the screen in and then
idles. It has no missions and no streamed (external) scripts, so nothing in it refers
to the stock map.

File layout (San Andreas PC, checked against the header of a stock main.scm):

    segment 0  jump; byte 's'; the global variable space
    segment 1  jump; byte 0; model name table (count, then 24-byte names)
    segment 2  jump; byte 1; main size, largest mission size, mission counts, offsets
    segment 3  jump; byte 2; streamed script table
    segment 4  jump; byte 3; one unused 32-bit value
    segment 5  jump; byte 4; global space size and three small counters
    then the main code

Each segment starts with a GOTO to the next one. Jump targets are absolute file
offsets. Arguments are tagged: 01 int32, 02 global variable, 04 int8, 05 int16,
06 float32, 09 eight-character string, 0E length-prefixed string.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

# The stock script reserves this much global space, and the stock external scripts
# address globals inside it, so keep the same size for when shops come back.
GLOBAL_SPACE_SIZE = 43800
SEGMENT_HEADER_SIZE = 8  # the 7-byte GOTO plus the segment's tag byte

# Global variables at the offsets every stock script expects them.
PLAYER_CHAR = 8
PLAYER_ACTOR = 12
PLAYER_GROUP = 16

OP_WAIT = 0x0001
OP_GOTO = 0x0002
OP_CREATE_PLAYER = 0x0053
OP_SET_TIME_OF_DAY = 0x00C0
OP_SET_DEATHARREST_STATE = 0x0111
OP_DO_FADE = 0x016A
OP_SET_PLAYER_CONTROL = 0x01B4
OP_FORCE_WEATHER_NOW = 0x01B6
OP_SET_MAX_WANTED_LEVEL = 0x01F0
OP_GET_PLAYER_CHAR = 0x01F5
OP_SET_PROGRESS_TOTAL = 0x030D
OP_SET_CAMERA_BEHIND_PLAYER = 0x0373
OP_SCRIPT_NAME = 0x03A4
OP_LOAD_SCENE = 0x03CB
OP_SET_TOTAL_MISSIONS = 0x042C
OP_SET_AREA_VISIBLE = 0x04BB
OP_REQUEST_COLLISION = 0x04E4
OP_GET_PLAYER_GROUP = 0x07AF
OP_BUILD_PLAYER_MODEL = 0x070D
OP_GIVE_PLAYER_CLOTHES = 0x087B

# The player's starting outfit: (texture, model, body part). Without it the player
# model has nothing to draw.
DEFAULT_CLOTHES = (
    ("VEST", "VEST", 0),
    ("PLAYER_FACE", "HEAD", 1),
    ("JEANSDENIM", "JEANS", 2),
    ("SNEAKERBINCBLK", "SNEAKER", 3),
)


@dataclass(frozen=True)
class Global:
    """A global variable, named by its byte offset in the global space."""

    offset: int


@dataclass(frozen=True)
class Label:
    """An absolute jump target, resolved when the code is laid out."""

    name: str


Arg = int | float | str | Global | Label


def _encode_arg(arg: Arg, labels: dict[str, int] | None) -> bytes:
    if isinstance(arg, Global):
        return b"\x02" + struct.pack("<H", arg.offset)
    if isinstance(arg, Label):
        target = 0 if labels is None else labels[arg.name]
        return b"\x01" + struct.pack("<i", target)
    if isinstance(arg, bool):
        raise TypeError("pass 0 or 1, not a bool")
    if isinstance(arg, float):
        return b"\x06" + struct.pack("<f", arg)
    if isinstance(arg, int):
        if -128 <= arg <= 127:
            return b"\x04" + struct.pack("<b", arg)
        if -32768 <= arg <= 32767:
            return b"\x05" + struct.pack("<h", arg)
        return b"\x01" + struct.pack("<i", arg)
    if isinstance(arg, str):
        raw = arg.encode("ascii")
        if len(raw) <= 7:
            return b"\x09" + raw.ljust(8, b"\x00")
        if len(raw) > 255:
            raise ValueError(f"string too long: {arg!r}")
        return b"\x0e" + bytes([len(raw)]) + raw  # length-prefixed string
    raise TypeError(f"unsupported argument: {arg!r}")


class Assembler:
    """Collects opcodes and labels, then lays them out at a base offset."""

    def __init__(self) -> None:
        self._items: list[tuple[int, tuple[Arg, ...]] | str] = []

    def op(self, opcode: int, *args: Arg) -> None:
        self._items.append((opcode, args))

    def label(self, name: str) -> None:
        self._items.append(name)

    def _layout(self, base: int, labels: dict[str, int] | None) -> tuple[bytes, dict[str, int]]:
        out = bytearray()
        found: dict[str, int] = {}
        for item in self._items:
            if isinstance(item, str):
                found[item] = base + len(out)
                continue
            opcode, args = item
            out += struct.pack("<H", opcode)
            for arg in args:
                out += _encode_arg(arg, labels)
        return bytes(out), found

    def assemble(self, base: int) -> bytes:
        # Every argument has a fixed size, so one pass finds the label positions
        # and a second pass writes them.
        _, labels = self._layout(base, None)
        code, _ = self._layout(base, labels)
        return code


def _segment(start: int, tag: int, body: bytes) -> bytes:
    """A header segment that begins at file offset `start`."""
    end = start + SEGMENT_HEADER_SIZE + len(body)
    return struct.pack("<HBi", OP_GOTO, 1, end) + bytes([tag]) + body


def main_code(start: tuple[float, float, float]) -> Assembler:
    x, y, z = (float(value) for value in start)
    asm = Assembler()
    asm.op(OP_SCRIPT_NAME, "MAIN")
    asm.op(OP_DO_FADE, 0, 0)  # start black
    asm.op(OP_SET_TOTAL_MISSIONS, 0)
    asm.op(OP_SET_PROGRESS_TOTAL, 0)
    asm.op(OP_SET_MAX_WANTED_LEVEL, 6)
    asm.op(OP_SET_DEATHARREST_STATE, 0)
    asm.op(OP_SET_TIME_OF_DAY, 12, 0)
    # asm.op(OP_REQUEST_COLLISION, x, y)
    # asm.op(OP_LOAD_SCENE, x, y, z)
    asm.op(OP_CREATE_PLAYER, 0, x, y, z, Global(PLAYER_CHAR))
    asm.op(OP_GET_PLAYER_CHAR, Global(PLAYER_CHAR), Global(PLAYER_ACTOR))
    asm.op(OP_GET_PLAYER_GROUP, Global(PLAYER_CHAR), Global(PLAYER_GROUP))
    asm.op(OP_SET_CAMERA_BEHIND_PLAYER)
    asm.op(OP_FORCE_WEATHER_NOW, 1)
    asm.op(OP_WAIT, 0)
    for texture, model, part in DEFAULT_CLOTHES:
        asm.op(OP_GIVE_PLAYER_CLOTHES, Global(PLAYER_CHAR), texture, model, part)
    asm.op(OP_BUILD_PLAYER_MODEL, Global(PLAYER_CHAR))
    asm.op(OP_SET_AREA_VISIBLE, 0)
    asm.op(OP_SET_PLAYER_CONTROL, Global(PLAYER_CHAR), 1)
    asm.op(OP_DO_FADE, 1000, 1)  # fade in over one second
    asm.label("idle")
    asm.op(OP_WAIT, 250)
    asm.op(OP_GOTO, Label("idle"))
    return asm


def build_minimal_scm(start: tuple[float, float, float]) -> bytes:
    """The bytes of a main.scm that starts the player at `start` and does nothing else."""
    out = bytearray()
    out += _segment(0, ord("s"), bytes(GLOBAL_SPACE_SIZE))
    # One blank model name, as every stock script has.
    out += _segment(len(out), 0, struct.pack("<I", 1) + bytes(24))

    code = main_code(start)
    # The mission segment needs the size of the main part, which depends on what
    # follows it, so measure the remaining pieces first. All have fixed sizes.
    missions_body_size = 4 + 4 + 2 + 2 + 4
    streamed_body = struct.pack("<II", 0, 0)
    unused_body = struct.pack("<I", 0)
    info_body = struct.pack("<IBBH", GLOBAL_SPACE_SIZE, 0, 0, 0)
    code_start = (
        len(out)
        + SEGMENT_HEADER_SIZE * 4
        + missions_body_size
        + len(streamed_body)
        + len(unused_body)
        + len(info_body)
    )
    code_bytes = code.assemble(code_start)
    main_size = code_start + len(code_bytes)

    # main size, largest mission size, missions, exclusive missions, largest locals
    out += _segment(len(out), 1, struct.pack("<IIHHI", main_size, 0, 0, 0, 0))
    out += _segment(len(out), 2, streamed_body)
    out += _segment(len(out), 3, unused_body)
    out += _segment(len(out), 4, info_body)
    assert len(out) == code_start
    out += code_bytes
    return bytes(out)


def write_minimal_scm(path: Path, start: tuple[float, float, float]) -> None:
    Path(path).write_bytes(build_minimal_scm(start))
