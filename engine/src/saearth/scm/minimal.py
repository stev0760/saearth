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

import re
import struct
from collections.abc import Sequence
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
OP_ADD_HOSPITAL_RESTART = 0x016C
OP_ADD_POLICE_RESTART = 0x016D
OP_SET_PLAYER_CONTROL = 0x01B4
OP_FORCE_WEATHER_NOW = 0x01B6
OP_SET_MAX_WANTED_LEVEL = 0x01F0
OP_GET_PLAYER_CHAR = 0x01F5
OP_SET_PROGRESS_TOTAL = 0x030D
OP_SET_INT_STAT = 0x0629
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


# Restart points: (x, y, z, heading in degrees). After being wasted the game puts the
# player at the nearest hospital point, after being busted at the nearest police point.
# The game keeps at most ten of each in fixed arrays (CRestart in plugin-sdk) and does
# not check the count, so more would overwrite whatever follows them.
RestartPoint = tuple[float, float, float, float]
MAX_RESTART_POINTS = 10

# The town number on a restart point is compared with the "cities unlocked" stat
# (181): a point is skipped only when its town is greater than the stat, so town 0
# passes whatever the stat holds. It does not tie a point to a zone; the zone level
# only weights the distance when choosing between points (gta-reversed CRestart).
RESTART_TOWN = 0

# Stat 181 counts the cities passed. While it is 0 the game gives the player four stars
# inside the stock San Fierro outline, while it is 1 or less inside the stock Las
# Venturas outline (CGameLogic::SetPlayerWantedLevelForForbiddenTerritories in
# gta-reversed). Those outlines cover most of the -3000..3000 box, so most of a
# generated map. 4 is the value the stock story sets when every city is open.
STAT_CITY_UNLOCKED = 181
ALL_CITIES_UNLOCKED = 4

# SET_ZONE_POPULATION_TYPE (0767): zone label (8-byte string), population type (the
# section index in popcycle.dat, 0..19). The stock script sets 340 zones this way at
# start-up, e.g. "67 07 09 'MARKST' 00 00 04 0E" for MARKST -> 14 (SHOPPING_POSH). The
# label is the first field of an info.zon line; the game finds it with
# CTheZones::FindZoneByLabel, which returns -1 for an unknown label, so every label
# passed here must be in the zone file. A zone never set keeps RESIDENTIAL_AVERAGE.
OP_SET_ZONE_POPULATION_TYPE = 0x0767
MAX_POPULATION_TYPE = 19
ZonePopulation = tuple[str, int]

# Parked-vehicle generators made by the script, as the stock script makes its own:
# CREATE_CAR_GENERATOR (014B) x y z heading model colour1 colour2 force_spawn
# alarm_percent door_lock_percent min_delay max_delay -> handle, then
# SWITCH_CAR_GENERATOR (014C) handle count, where 101 means "for ever" (stock bytes:
# "4B 01 06 x 06 y 06 z 06 90.0 05 432 04 -1 04 -1 04 1 04 0 04 0 04 0 05 10000
# 02 <var>", then "4C 01 02 <var> 04 0" and later 101). Heading is in degrees, 0 with
# the nose to +Y (north). Unlike generators from a text placement file, which the game
# makes only when the exe first starts a game, these are made again by every new game.
# The opcode has no argument for the "ignore the parked-car population limit" flag; in
# the 1.0 exe script-made generators were seen with it set, and the runtime plugin
# sets it as a guard (docs/spikes/12-zones-parked-airfield.md).
OP_CREATE_CAR_GENERATOR = 0x014B
OP_SWITCH_CAR_GENERATOR = 0x014C
CAR_GENERATOR_FOREVER = 101
CAR_GENERATOR_HANDLE = 20
"""Global variable that holds each new generator's handle while it is switched on."""
MAX_CAR_GENERATORS = 500


@dataclass(frozen=True)
class CarGenerator:
    """One parked-vehicle generator for the script (``model_id`` -1: a random car)."""

    x: float
    y: float
    z: float
    heading_deg: float
    model_id: int = -1
    colour1: int = -1
    colour2: int = -1
    force_spawn: bool = False
    alarm: int = 0
    door_lock: int = 0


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


def _restart_points(
    points: Sequence[RestartPoint] | None, start: tuple[float, float, float], kind: str
) -> list[RestartPoint]:
    if points is None:
        # Placeholder until restart points are chosen from map data: the player start.
        return [(float(start[0]), float(start[1]), float(start[2]), 0.0)]
    found = [(float(x), float(y), float(z), float(heading)) for x, y, z, heading in points]
    if not found:
        raise ValueError(f"at least one {kind} restart point is needed")
    if len(found) > MAX_RESTART_POINTS:
        raise ValueError(f"at most {MAX_RESTART_POINTS} {kind} restart points, got {len(found)}")
    return found


def _zone_population(entries: Sequence[ZonePopulation] | None) -> list[ZonePopulation]:
    found: list[ZonePopulation] = []
    for label, pop_type in entries or ():
        text = str(label).upper()
        if not 1 <= len(text) <= 7 or not all(
            ch.isascii() and (ch.isalnum() or ch == "_") for ch in text
        ):
            raise ValueError(f"zone label {label!r} must be 1..7 characters of A-Z, 0-9 and '_'")
        if isinstance(pop_type, bool) or not isinstance(pop_type, int):
            raise ValueError(f"population type for {label} must be an int, got {pop_type!r}")
        if not 0 <= pop_type <= MAX_POPULATION_TYPE:
            raise ValueError(
                f"population type for {label} is {pop_type}, not 0..{MAX_POPULATION_TYPE}"
            )
        found.append((text, pop_type))
    return found


def _car_generators(entries: Sequence[CarGenerator] | None) -> list[CarGenerator]:
    found = list(entries or ())
    if len(found) > MAX_CAR_GENERATORS:
        raise ValueError(f"at most {MAX_CAR_GENERATORS} car generators, got {len(found)}")
    for g in found:
        if g.model_id != -1 and not 400 <= g.model_id <= 611:
            raise ValueError(f"car generator model {g.model_id} is not -1 or a vehicle id")
        if not (0 <= g.alarm <= 100 and 0 <= g.door_lock <= 100):
            raise ValueError("alarm and door lock are percentages")
    return found


def main_code(
    start: tuple[float, float, float],
    hospitals: Sequence[RestartPoint] | None = None,
    police: Sequence[RestartPoint] | None = None,
    unlock_cities: bool = True,
    zone_population: Sequence[ZonePopulation] | None = None,
    car_generators: Sequence[CarGenerator] | None = None,
) -> Assembler:
    x, y, z = (float(value) for value in start)
    hospital_points = _restart_points(hospitals, start, "hospital")
    police_points = _restart_points(police, start, "police")
    asm = Assembler()
    asm.op(OP_SCRIPT_NAME, "MAIN")
    asm.op(OP_DO_FADE, 0, 0)  # start black
    asm.op(OP_SET_TOTAL_MISSIONS, 0)
    asm.op(OP_SET_PROGRESS_TOTAL, 0)
    asm.op(OP_SET_MAX_WANTED_LEVEL, 6)
    asm.op(OP_SET_DEATHARREST_STATE, 0)
    asm.op(OP_SET_TIME_OF_DAY, 12, 0)
    if unlock_cities:
        asm.op(OP_SET_INT_STAT, STAT_CITY_UNLOCKED, ALL_CITIES_UNLOCKED)
    for label, pop_type in _zone_population(zone_population):
        asm.op(OP_SET_ZONE_POPULATION_TYPE, label, pop_type)
    for g in _car_generators(car_generators):
        asm.op(
            OP_CREATE_CAR_GENERATOR,
            float(g.x),
            float(g.y),
            float(g.z),
            float(g.heading_deg),
            g.model_id,
            g.colour1,
            g.colour2,
            1 if g.force_spawn else 0,
            g.alarm,
            g.door_lock,
            0,
            10000,
            Global(CAR_GENERATOR_HANDLE),
        )
        asm.op(OP_SWITCH_CAR_GENERATOR, Global(CAR_GENERATOR_HANDLE), CAR_GENERATOR_FOREVER)
    # With no points the game's choice of restart point is left unset after a death
    # or an arrest, so the player has nowhere to go.
    for px, py, pz, heading in hospital_points:
        asm.op(OP_ADD_HOSPITAL_RESTART, px, py, pz, heading, RESTART_TOWN)
    for px, py, pz, heading in police_points:
        asm.op(OP_ADD_POLICE_RESTART, px, py, pz, heading, RESTART_TOWN)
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


def build_minimal_scm(
    start: tuple[float, float, float],
    hospitals: Sequence[RestartPoint] | None = None,
    police: Sequence[RestartPoint] | None = None,
    unlock_cities: bool = True,
    zone_population: Sequence[ZonePopulation] | None = None,
    car_generators: Sequence[CarGenerator] | None = None,
) -> bytes:
    """The bytes of a main.scm that starts the player at `start` and does nothing else.

    `hospitals` and `police` are the restart points used after being wasted or busted,
    one to ten of each. Left out, each defaults to the player start, heading 0. With
    `unlock_cities` (the default) every stock city counts as open, so crossing the
    stock city boundaries does not give the player a wanted level.
    `zone_population` is (zone label, population type 0..19) per zone, set once when a
    new game starts; left out, the script is byte for byte what it was without it.
    `car_generators` are parked-vehicle generators made and switched on at every new
    game (at most 500, the game's array, shared with any made elsewhere).
    """
    out = bytearray()
    out += _segment(0, ord("s"), bytes(GLOBAL_SPACE_SIZE))
    # One blank model name, as every stock script has.
    out += _segment(len(out), 0, struct.pack("<I", 1) + bytes(24))

    code = main_code(start, hospitals, police, unlock_cities, zone_population, car_generators)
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


def write_minimal_scm(
    path: Path,
    start: tuple[float, float, float],
    hospitals: Sequence[RestartPoint] | None = None,
    police: Sequence[RestartPoint] | None = None,
    unlock_cities: bool = True,
    zone_population: Sequence[ZonePopulation] | None = None,
    car_generators: Sequence[CarGenerator] | None = None,
) -> None:
    Path(path).write_bytes(
        build_minimal_scm(start, hospitals, police, unlock_cities, zone_population, car_generators)
    )


_RESTART_RE = re.compile(
    rb"([\x6c\x6d])\x01\x06(.{4})\x06(.{4})\x06(.{4})\x06(.{4})\x04(.)", re.DOTALL
)


def read_restart_points(scm: bytes) -> dict[str, list[RestartPoint]]:
    """The hospital and police restart points of a main.scm written by
    ``build_minimal_scm``, in script order, as ``{"hospital": [...], "police": [...]}``.

    It looks for the exact argument layout this module writes (four floats and a small
    town number after opcode 016C or 016D), so it is meant for our own scripts, not for
    decompiling arbitrary ones."""
    out: dict[str, list[RestartPoint]] = {"hospital": [], "police": []}
    for m in _RESTART_RE.finditer(scm):
        x, y, z, heading = (struct.unpack("<f", m.group(k))[0] for k in (2, 3, 4, 5))
        kind = "hospital" if m.group(1)[0] == OP_ADD_HOSPITAL_RESTART & 0xFF else "police"
        out[kind].append((float(x), float(y), float(z), float(heading)))
    return out
