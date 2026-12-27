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

from saearth.scm import brains as _brains
from saearth.scm import carried as _carried
from saearth.scm import economy as _economy
from saearth.scm import houses as _houses
from saearth.scm import layout as _layout
from saearth.scm import missions as _missions
from saearth.scm import modshops as _modshops
from saearth.scm import pickups as _pickups
from saearth.scm import shops as _shops

# The stock script reserves this much global space, and the stock external scripts
# address globals inside it, so keep the same size for when shops come back.
GLOBAL_SPACE_SIZE = 43800
MAIN_SCRIPT_SIZE = 200_000
"""The part of the game's script space that holds main.scm (gta-reversed
``CTheScripts::MAIN_SCRIPT_SIZE``): globals, header tables and the main code."""
SEGMENT_HEADER_SIZE = 8  # the 7-byte GOTO plus the segment's tag byte

# Global variables at the offsets every stock script expects them (saearth.scm.layout).
PLAYER_CHAR = 8
PLAYER_ACTOR = 12
PLAYER_GROUP = 44

OP_WAIT = 0x0001
OP_GOTO = 0x0002
OP_CREATE_PLAYER = 0x0053
OP_SET_TIME_OF_DAY = 0x00C0
OP_SET_DEATHARREST_STATE = 0x0111
OP_DO_FADE = 0x016A
OP_ADD_HOSPITAL_RESTART = 0x016C
OP_ADD_POLICE_RESTART = 0x016D
OP_SET_PLAYER_CONTROL = 0x01B4
OP_STORE_WANTED_LEVEL = 0x01C0
OP_FORCE_WEATHER_NOW = 0x01B6
OP_RELEASE_WEATHER = 0x01B7
OP_SET_WEATHER_TO_APPROPRIATE_TYPE_NOW = 0x0915
OP_SET_MAX_WANTED_LEVEL = 0x01F0
OP_GET_PLAYER_CHAR = 0x01F5
OP_SET_PROGRESS_TOTAL = 0x030D
OP_SET_INT_STAT = 0x0629
OP_SET_CAMERA_BEHIND_PLAYER = 0x0373
OP_SET_CHAR_HEADING = 0x0173
OP_SCRIPT_NAME = 0x03A4
OP_LOAD_SCENE = 0x03CB
OP_SET_TOTAL_MISSIONS = 0x042C
OP_SET_AREA_VISIBLE = 0x04BB
OP_REQUEST_COLLISION = 0x04E4
OP_GET_PLAYER_GROUP = 0x07AF
OP_BUILD_PLAYER_MODEL = 0x070D
OP_GIVE_PLAYER_CLOTHES = 0x087B
OP_ADD_SCORE = 0x0109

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
OP_SET_ZONE_GANG_STRENGTH = 0x076C  # zone label (8-byte string), gang slot, strength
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


@dataclass(frozen=True)
class Local:
    """A local variable of the running thread, by index."""

    index: int


@dataclass(frozen=True)
class Text:
    """A text argument always written length-prefixed (type 0E), as the stock script
    writes the names it compares and the animation blocks it loads."""

    text: str


@dataclass(frozen=True)
class GlobalText8:
    """An 8-byte text global variable (type 0A), by byte offset."""

    offset: int


@dataclass(frozen=True)
class GlobalText16:
    """A 16-byte text global variable (type 10), by byte offset."""

    offset: int


@dataclass(frozen=True)
class End:
    """The end of a variable argument list (a 00 byte)."""


Arg = int | float | str | Global | Label | Local | Text | GlobalText8 | GlobalText16 | End


def _encode_arg(arg: Arg, labels: dict[str, int] | None) -> bytes:
    if isinstance(arg, Global):
        return b"\x02" + struct.pack("<H", arg.offset)
    if isinstance(arg, Local):
        return b"\x03" + struct.pack("<H", arg.index)
    if isinstance(arg, GlobalText8):
        return b"\x0a" + struct.pack("<H", arg.offset)
    if isinstance(arg, GlobalText16):
        return b"\x10" + struct.pack("<H", arg.offset)
    if isinstance(arg, End):
        return b"\x00"
    if isinstance(arg, Text):
        raw_text = arg.text.encode("ascii")
        if not 1 <= len(raw_text) <= 255:
            raise ValueError(f"text length out of range: {arg.text!r}")
        return b"\x0e" + bytes([len(raw_text)]) + raw_text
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


@dataclass(frozen=True)
class CarriedCode:
    """Script code carried whole into the main part (a stock streamed script run as an
    ordinary thread, ``saearth.scm.modshops``): its jumps are written in the streamed
    form, minus the offset from the code's start, and become absolute main-part
    offsets where the code is laid out (a thread started by START_NEW_SCRIPT has no
    base for negative targets)."""

    data: bytes
    jumps: tuple[int, ...]
    """Positions of the int32 jump values in ``data``."""

    def at(self, start: int) -> bytes:
        out = bytearray(self.data)
        for vpos in self.jumps:
            value = struct.unpack_from("<i", out, vpos)[0]
            if value >= 0:
                raise ValueError(f"carried code: the jump value at {vpos} is not script-local")
            struct.pack_into("<i", out, vpos, start - value)
        return bytes(out)


class Assembler:
    """Collects opcodes and labels, then lays them out at a base offset."""

    def __init__(self) -> None:
        self._items: list[tuple[int, tuple[Arg, ...]] | str | CarriedCode] = []

    def op(self, opcode: int, *args: Arg) -> None:
        self._items.append((opcode, args))

    def label(self, name: str) -> None:
        self._items.append(name)

    def carry(self, code: CarriedCode) -> None:
        """Lay ``code`` out here, its jumps made absolute (main part only)."""
        self._items.append(code)

    def _layout(self, base: int, labels: dict[str, int] | None) -> tuple[bytes, dict[str, int]]:
        out = bytearray()
        found: dict[str, int] = {}
        for item in self._items:
            if isinstance(item, str):
                found[item] = base + len(out)
                continue
            if isinstance(item, CarriedCode):
                out += item.at(base + len(out))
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

    def labels(self, base: int) -> dict[str, int]:
        """Where each label lands when the code is laid out at ``base``."""
        return self._layout(base, None)[1]

    def assemble_mission(self, outside: dict[str, int] | None = None) -> bytes:
        """The code as a mission block: jumps to labels of this code are written as
        minus their offset from the block start (the game adds the block's base);
        labels not in this code are looked up in ``outside`` (absolute offsets in the
        main part). A jump to offset 0 cannot be written (0 reads as absolute)."""
        _, own = self._layout(0, None)
        targets: dict[str, int] = {name: -at for name, at in own.items()}
        for name, at in (outside or {}).items():
            if name in own:
                raise ValueError(f"label {name} is both in the mission and outside it")
            targets[name] = at
        for item in self._items:
            if isinstance(item, CarriedCode):
                raise ValueError("carried code belongs in the main part, not a mission block")
            if isinstance(item, str):
                continue
            for arg in item[1]:
                if isinstance(arg, Label) and targets.get(arg.name, 1) == 0:
                    raise ValueError(f"jump to {arg.name} at block offset 0")
        code, _ = self._layout(0, targets)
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


# Opcodes of the interior watcher (Sanny Builder opcode library names).
OP_SET_VAR_INT = 0x0004
OP_SET_LVAR_INT = 0x0006
OP_IS_INT_VAR_EQUAL_TO_NUMBER = 0x0038
OP_IS_INT_LVAR_EQUAL_TO_NUMBER = 0x0039
OP_IS_INT_LVAR_GREATER_THAN_NUMBER = 0x0019
OP_IS_INT_VAR_EQUAL_TO_INT_VAR = 0x003A
OP_GOTO_IF_FALSE = 0x004D
OP_START_NEW_SCRIPT = 0x004F
OP_SET_VAR_INT_TO_VAR_INT = 0x0084
OP_SET_LVAR_INT_TO_VAR_INT = 0x008B
OP_SUB_INT_LVAR_FROM_INT_LVAR = 0x0062
OP_IS_INT_LVAR_GREATER_OR_EQUAL_TO_NUMBER = 0x0029
OP_GET_GAME_TIMER = 0x01BD
OP_GET_CURRENT_LANGUAGE = 0x09FB
OP_IF = 0x00D6
OP_REQUEST_MODEL = 0x0247
OP_HAS_MODEL_LOADED = 0x0248
OP_MARK_MODEL_AS_NO_LONGER_NEEDED = 0x0249
OP_IS_PLAYER_PLAYING = 0x0256
OP_LOAD_ALL_MODELS_NOW = 0x038B
OP_ADD_SHORT_RANGE_SPRITE_BLIP_FOR_COORD = 0x04CE
OP_REQUEST_ANIMATION = 0x04ED
OP_HAS_ANIMATION_LOADED = 0x04EE
OP_REMOVE_ANIMATION = 0x04EF
OP_REMOVE_DECISION_MAKER = 0x065C
OP_CLEAR_CHAR_DECISION_MAKER_EVENT_RESPONSE = 0x0708
OP_LOAD_SHOP = 0x075E
OP_GET_LOADED_SHOP = 0x07B0
OP_COPY_CHAR_DECISION_MAKER = 0x07E5
OP_IS_VAR_TEXT_LABEL_EMPTY = 0x0844
OP_IS_VAR_TEXT_LABEL16_EMPTY = 0x0846
OP_IS_VAR_TEXT_LABEL16_EQUAL_TO_TEXT_LABEL = 0x08F9
OP_STREAM_SCRIPT = 0x08A9
OP_HAS_STREAMED_SCRIPT_LOADED = 0x08AB
OP_MARK_STREAMED_SCRIPT_AS_NO_LONGER_NEEDED = 0x090F
OP_START_NEW_STREAMED_SCRIPT = 0x0913
OP_GET_NUMBER_OF_INSTANCES_OF_STREAMED_SCRIPT = 0x0926
OP_GET_NAME_OF_ENTRY_EXIT_CHAR_USED = 0x094B
OP_GET_CHAR_AREA_VISIBLE = 0x09E8
OP_DOES_DECISION_MAKER_EXIST = 0x09F2
OP_SET_VAR_FLOAT = 0x0005
OP_SET_LVAR_INT_TO_LVAR_INT = 0x0085
OP_CLEAR_ONSCREEN_COUNTER = 0x0151
OP_RESTORE_CAMERA_JUMPCUT = 0x02EB
OP_CLEAR_HELP = 0x03E6
OP_TERMINATE_ALL_SCRIPTS_WITH_THIS_NAME = 0x0459
OP_SET_CHAR_COLLISION = 0x0619
OP_DELETE_MENU = 0x08DA
OP_GET_CURRENT_DATE = 0x0835
OP_IS_INT_VAR_GREATER_THAN_INT_VAR = 0x001C
NOT = 0x8000
"""Added to a condition's opcode to negate it."""

BLIP_HANDLE = 32
"""Global variable that holds each new radar blip's handle (own scratch slot; not 24,
which a stock gym brain writes, ``saearth.scm.layout``)."""
SHOP_THREAD = "SAESHOP"
GYM_GUARD_THREAD = "SAEMACH"
GYM_GUARD_TICK_MS = 100
MAX_STREAMED_SCRIPTS = 82
"""The game's streamed script slots (gta-reversed ``CStreamedScripts``)."""
MODEL_NAME_LEN = 24
STREAMED_NAME_LEN = 20

Condition = tuple[int, tuple[Arg, ...]]


def _if(
    asm: Assembler, conds: Sequence[Condition], false_label: str, *, any_of: bool = False
) -> None:
    """IF <conds> (all, or any with ``any_of``) ELSE GOTO ``false_label``; 1..8 conditions."""
    n = len(conds)
    if not 1 <= n <= 8:
        raise ValueError("an IF takes 1 to 8 conditions")
    asm.op(OP_IF, 0 if n == 1 else (20 if any_of else 0) + n - 1)
    for opcode, args in conds:
        asm.op(opcode, *args)
    asm.op(OP_GOTO_IF_FALSE, Label(false_label))


def _reads_language(
    shops: _shops.ShopTable | None,
    brains: _brains.BrainTable | None,
    mod_shops: _modshops.ModShopScript | None,
) -> bool:
    """True when a stock script the map runs reads the language global
    (``shops.G_LANGUAGE``): the shop scripts, the mod-shop script, or an object brain
    whose stock globals hold it (the gym machines)."""
    if (shops is not None and shops.entries) or mod_shops is not None:
        return True
    if brains is None:
        return False
    g = _shops.G_LANGUAGE
    return any(
        a <= g < b
        for name in brains.scripts()
        for a, b in _brains.STOCK_BRAIN_GLOBALS.get(name, ())
    )


def _emit_shop_watcher(asm: Assembler, table: _shops.ShopTable) -> None:
    """The interior watcher thread (see ``saearth.scm.shops``). Locals: 0 state (0
    outside, 1 loading, 2 done for this interior), 1 entry number (1-based, 0 none),
    2 scratch, 3 and 4 the meal reset's timer scratch (stock uses main-only globals
    21136 and 21132 for them)."""
    s = _shops
    state, entry, scratch = Local(0), Local(1), Local(2)
    now, since = Local(3), Local(4)
    area, entered = Global(s.G_AREA), Global(s.G_AREA_ENTERED)
    door = GlobalText16(s.G_DOOR_NAME)
    loaded_shop = GlobalText8(s.G_LOADED_SHOP)
    makers = (
        (Global(s.G_DECISION_CUSTOMERS), s.CUSTOMER_EVENTS_CLEARED),
        (Global(s.G_DECISION_STAFF), s.STAFF_EVENTS_CLEARED),
    )
    asm.label("sw_start")
    asm.op(OP_SCRIPT_NAME, SHOP_THREAD)
    for g, _ in makers:
        asm.op(OP_SET_VAR_INT, g, -1)
    asm.op(OP_SET_LVAR_INT, state, 0)
    asm.op(OP_SET_LVAR_INT, entry, 0)
    asm.label("sw_loop")
    asm.op(OP_WAIT, 0)
    _if(asm, [(OP_IS_PLAYER_PLAYING, (Global(PLAYER_CHAR),))], "sw_loop")
    # The fast-food meal count, cleared as the stock main loop clears it (main@60102:
    # every frame while the player plays, three minutes of game time after the first
    # meal of a run). Only the stock main part does it; without it an overeaten player
    # could never buy food again.
    asm.op(OP_GET_GAME_TIMER, now)
    _if(asm, [(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (Global(s.G_MEAL_WINDOW), 1))], "sw_fed")
    asm.op(OP_SET_LVAR_INT_TO_VAR_INT, since, Global(s.G_MEAL_WINDOW_START))
    asm.op(OP_SUB_INT_LVAR_FROM_INT_LVAR, now, since)
    _if(asm, [(OP_IS_INT_LVAR_GREATER_OR_EQUAL_TO_NUMBER, (now, s.MEAL_WINDOW_MS))], "sw_fed")
    asm.op(OP_SET_VAR_INT, Global(s.G_MEAL_WINDOW), 0)
    asm.op(OP_SET_VAR_INT, Global(s.G_MEALS), 0)
    asm.op(OP_SET_VAR_INT, Global(s.G_FOOD_REFUSED), 0)
    asm.label("sw_fed")
    asm.op(OP_GET_CHAR_AREA_VISIBLE, Global(PLAYER_ACTOR), area)
    _if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (state, 0))], "sw_inside")
    # Outside: wait for the player to arrive in an interior through a door marker.
    _if(asm, [(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (area, 0))], "sw_arrived")
    asm.op(OP_GOTO, Label("sw_loop"))
    asm.label("sw_arrived")
    asm.op(OP_GET_NAME_OF_ENTRY_EXIT_CHAR_USED, Global(PLAYER_ACTOR), door)
    _if(asm, [(NOT | OP_IS_VAR_TEXT_LABEL16_EMPTY, (door,))], "sw_loop")
    asm.op(OP_SET_VAR_INT_TO_VAR_INT, entered, area)
    asm.op(OP_STORE_WANTED_LEVEL, Global(PLAYER_CHAR), Global(s.G_WANTED_AT_ENTRY))
    asm.op(OP_GET_LOADED_SHOP, loaded_shop)
    asm.op(OP_SET_VAR_INT, Global(s.G_SHOP_CLOSED), 0)
    asm.op(OP_SET_VAR_INT, Global(s.G_SHOP_RUNNING), 0)
    asm.op(OP_SET_LVAR_INT, state, 2)
    asm.op(OP_SET_LVAR_INT, entry, 0)
    for k, e in enumerate(table.entries, start=1):
        if e.area is not None:
            _if(asm, [(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (area, e.area))], f"sw_a{k}")
        for c, names in enumerate(_shops.chunks(e.names)):
            skip = f"sw_m{k}_{c}"
            _if(
                asm,
                [(OP_IS_VAR_TEXT_LABEL16_EQUAL_TO_TEXT_LABEL, (door, Text(str(n)))) for n in names],
                skip,
                any_of=True,
            )
            asm.op(OP_SET_LVAR_INT, entry, k)
            asm.op(OP_SET_LVAR_INT, state, 1)
            asm.label(skip)
        # If the game did not load the shop section itself, load it by the name used.
        for j, n in enumerate(e.names if e.load_shop else ()):
            skip = f"sw_l{k}_{j}"
            _if(
                asm,
                [
                    (OP_IS_VAR_TEXT_LABEL16_EQUAL_TO_TEXT_LABEL, (door, Text(n))),
                    (OP_IS_VAR_TEXT_LABEL_EMPTY, (loaded_shop,)),
                ],
                skip,
            )
            asm.op(OP_LOAD_SHOP, Text(n[:7]))
            asm.op(OP_GET_LOADED_SHOP, loaded_shop)
            asm.label(skip)
        if e.area is not None:
            asm.label(f"sw_a{k}")
    asm.op(OP_GOTO, Label("sw_loop"))

    asm.label("sw_inside")
    _if(asm, [(OP_IS_INT_VAR_EQUAL_TO_INT_VAR, (area, entered))], "sw_leave")
    _if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (state, 1))], "sw_loop")
    for k in range(1, len(table.entries) + 1):
        nxt = f"sw_d{k}"
        _if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (entry, k))], nxt)
        asm.op(OP_GOTO, Label(f"sw_load{k}"))
        asm.label(nxt)
    asm.op(OP_GOTO, Label("sw_loop"))

    for k, e in enumerate(table.entries, start=1):
        asm.label(f"sw_load{k}")
        for j, sc in enumerate(e.stream):
            asm.op(OP_GET_NUMBER_OF_INSTANCES_OF_STREAMED_SCRIPT, sc, scratch)
            skip = f"sw_s{k}_{j}"
            _if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (scratch, 0))], skip)
            asm.op(OP_STREAM_SCRIPT, sc)
            asm.label(skip)
        for a in e.anims:
            asm.op(OP_REQUEST_ANIMATION, Text(a))
        for m in e.models:
            asm.op(OP_REQUEST_MODEL, m)
        asm.op(OP_LOAD_ALL_MODELS_NOW)
        ready: list[Condition] = [(OP_HAS_STREAMED_SCRIPT_LOADED, (sc,)) for sc in e.stream]
        ready += [(OP_HAS_ANIMATION_LOADED, (Text(a),)) for a in e.anims]
        ready += [(OP_HAS_MODEL_LOADED, (m,)) for m in e.models]
        for k8 in range(0, len(ready), 8):
            _if(asm, ready[k8 : k8 + 8], "sw_loop")
        for g, events in makers:
            skip = f"sw_dm{k}_{g.offset}"
            _if(asm, [(NOT | OP_DOES_DECISION_MAKER_EXIST, (g,))], skip)
            asm.op(OP_COPY_CHAR_DECISION_MAKER, s.DECISION_MAKER_TEMPLATE, g)
            for ev in events:
                asm.op(OP_CLEAR_CHAR_DECISION_MAKER_EVENT_RESPONSE, g, ev)
            asm.label(skip)
        for off, value in e.sets:
            asm.op(OP_SET_VAR_INT, Global(off), value)
        for sc, args in e.start:
            asm.op(OP_START_NEW_STREAMED_SCRIPT, sc, *args, End())
        asm.op(OP_SET_VAR_INT, Global(s.G_SHOP_RUNNING), 1)
        asm.op(OP_SET_LVAR_INT, state, 2)
        asm.op(OP_GOTO, Label("sw_loop"))

    asm.label("sw_leave")
    for k, e in enumerate(table.entries, start=1):
        nxt = f"sw_f{k}"
        _if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (entry, k))], nxt)
        for a in e.anims:
            asm.op(OP_REMOVE_ANIMATION, Text(a))
        for m in e.models:
            asm.op(OP_MARK_MODEL_AS_NO_LONGER_NEEDED, m)
        for sc in e.stream:
            asm.op(OP_MARK_STREAMED_SCRIPT_AS_NO_LONGER_NEEDED, sc)
        asm.label(nxt)
    for g, _ in makers:
        skip = f"sw_rm{g.offset}"
        _if(asm, [(OP_DOES_DECISION_MAKER_EXIST, (g,))], skip)
        asm.op(OP_REMOVE_DECISION_MAKER, g)
        asm.label(skip)
        asm.op(OP_SET_VAR_INT, g, -1)
    asm.op(OP_SET_VAR_INT, Global(s.G_SHOP_CLOSED), 0)
    asm.op(OP_SET_VAR_INT, Global(s.G_SHOP_RUNNING), 0)
    asm.op(OP_GET_LOADED_SHOP, loaded_shop)
    asm.op(OP_SET_LVAR_INT, state, 0)
    asm.op(OP_SET_LVAR_INT, entry, 0)
    asm.op(OP_GOTO, Label("sw_loop"))


def _emit_gym_guard(asm: Assembler, machines: Sequence[_brains.GymMachine]) -> None:
    """The gym machine guard thread (``saearth.scm.brains``, "a gym machine script can
    hang"). Stock has no such thread; a death, an arrest or leaving the room in the
    middle of a workout otherwise leaves a machine script stuck or its state set, and
    no machine in any gym offers its prompt again.

    - After a death or an arrest (the player not playing, then playing again: he is at
      a restart point outdoors, far from every gym room), it ends every instance of the
      registered machine scripts, as each ends itself by range, so a stuck one is gone
      and the next visit starts fresh ones.
    - Then, and also when the player arrives outdoors from an interior while a machine
      was in use, it clears what the machines' own end-of-use blocks clear: the
      counters, the shared stage flags and, when a machine was in use, its menu, the
      help box, the player's control, collision and camera.

    - Every tick while the player plays, it releases a workout cap once the day has
      changed (a departure from stock, on purpose). Each machine lets CJ train only when
      "today's day > the cap day or today's month > the cap month" (21380 > 21388 or
      21384 > 21392, ``brains.GYM_DATE``). In game the machines' own GET_CURRENT_DATE
      stores the month as -1 in both 21384 and 21392 (seen every run, cause unknown),
      while the same command in this thread reads the real month; so only the day
      decides for the machines, and a cap on day d refuses every day up to d of every
      later month, a cap on day 31 for good. The rule therefore ignores the month: when
      a cap day is stored (21388 not -1) and today's day, read here, is another day, it
      puts 21388 and 21392 back to -1, their new-game value, and the check passes at the
      next use. On the cap day itself nothing is written and CJ is refused, as in stock;
      the same day number a month later (the guard cannot tell the months apart) is
      refused for that one day too. Today's date goes into our own scratch
      (``layout.GYM_GUARD_DATE``), never into the machines' 21380 and 21384; the day's
      total 21396 is left to the machines, which set it back to 0.0 when a capped
      session ends.

    Locals: 0 is 1 while the player is dead or busted, 1 the area at the last tick, 2
    the area now. No GOSUB, so a death cannot rewind the thread's stack."""
    down, last, now = Local(0), Local(1), Local(2)
    flags = sorted({f for m in machines for f in m.flags})
    in_use = [g for g in _brains.GYM_IN_USE if g in flags]
    day, month = (Global(g) for g in _layout.GYM_GUARD_DATE)
    cap_day, cap_month = (Global(g) for g in _brains.GYM_DATE[2:])
    asm.label("gg_start")
    asm.op(OP_SCRIPT_NAME, GYM_GUARD_THREAD)
    asm.op(OP_SET_LVAR_INT, down, 0)
    asm.op(OP_SET_LVAR_INT, last, 0)
    asm.label("gg_loop")
    asm.op(OP_WAIT, GYM_GUARD_TICK_MS)
    _if(asm, [(OP_IS_PLAYER_PLAYING, (Global(PLAYER_CHAR),))], "gg_down")
    # The workout cap: released when a cap day is stored and today is another day. The
    # month plays no part (the machines' own month reads -1 in game, see the docstring).
    asm.op(OP_GET_CURRENT_DATE, day, month)
    _if(
        asm,
        [
            (NOT | OP_IS_INT_VAR_EQUAL_TO_NUMBER, (cap_day, -1)),
            (NOT | OP_IS_INT_VAR_EQUAL_TO_INT_VAR, (day, cap_day)),
        ],
        "gg_dated",
    )
    asm.op(OP_SET_VAR_INT, cap_day, -1)
    asm.op(OP_SET_VAR_INT, cap_month, -1)
    asm.label("gg_dated")
    asm.op(OP_GET_CHAR_AREA_VISIBLE, Global(PLAYER_ACTOR), now)
    _if(asm, [(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (down, 1))], "gg_area")
    asm.op(OP_SET_LVAR_INT, down, 0)
    for m in machines:
        asm.op(OP_TERMINATE_ALL_SCRIPTS_WITH_THIS_NAME, m.thread)
    asm.op(OP_GOTO, Label("gg_reset"))
    asm.label("gg_area")
    # Arrived outdoors from an interior with a machine still marked in use.
    _if(
        asm,
        [
            (OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (now, 0)),
            (NOT | OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (last, 0)),
        ],
        "gg_keep",
    )
    _if(
        asm,
        [(NOT | OP_IS_INT_VAR_EQUAL_TO_NUMBER, (Global(g), 0)) for g in in_use],
        "gg_keep",
        any_of=True,
    )
    asm.op(OP_GOTO, Label("gg_reset"))
    asm.label("gg_keep")
    asm.op(OP_SET_LVAR_INT_TO_LVAR_INT, last, now)
    asm.op(OP_GOTO, Label("gg_loop"))
    asm.label("gg_down")
    asm.op(OP_SET_LVAR_INT, down, 1)
    asm.op(OP_GOTO, Label("gg_loop"))

    asm.label("gg_reset")
    for g in sorted({c for m in machines for c in m.counters}):
        asm.op(OP_CLEAR_ONSCREEN_COUNTER, Global(g))
    _if(
        asm,
        [(NOT | OP_IS_INT_VAR_EQUAL_TO_NUMBER, (Global(g), 0)) for g in in_use],
        "gg_flags",
        any_of=True,
    )
    for m in machines:
        asm.op(OP_DELETE_MENU, Global(m.menu))
    asm.op(OP_CLEAR_HELP)
    asm.op(OP_SET_PLAYER_CONTROL, Global(PLAYER_CHAR), 1)
    asm.op(OP_SET_CHAR_COLLISION, Global(PLAYER_ACTOR), 1)
    asm.op(OP_RESTORE_CAMERA_JUMPCUT)
    asm.label("gg_flags")
    for g in flags:
        asm.op(OP_SET_VAR_INT, Global(g), 0)
    asm.op(OP_SET_LVAR_INT_TO_LVAR_INT, last, now)
    asm.op(OP_GOTO, Label("gg_loop"))


def _house_arg(a: object) -> Arg:
    if isinstance(a, tuple) and len(a) == 2 and a[0] == "G":
        return Global(int(a[1]))
    return a  # type: ignore[return-value]


def _emit_house_thread(
    asm: Assembler, script: _houses.HouseScript, on_mission_guard: bool = False
) -> None:
    """The safe-house thread (see ``saearth.scm.houses``): purchases, then save points.
    Local 32 is the thread's own millisecond timer (TIMERA). With ``on_mission_guard``
    (a map with missions) a save disk picked up while the mission flag is set shows a
    help text instead of the save menu, as stock save points refuse during a mission."""
    h = _houses
    player, actor = Global(PLAYER_CHAR), Global(PLAYER_ACTOR)
    last, now, scratch = Global(h.G_MONEY_LAST), Global(h.G_MONEY_NOW), Global(h.G_SCRATCH)
    gate, save_on = Global(h.G_SAVE_GATE), Global(h.G_SAVE_ON)
    timer = Local(32)
    asm.label("hs_start")
    asm.op(OP_SCRIPT_NAME, h.THREAD)
    asm.op(h.OP_STORE_SCORE, player, last)
    asm.op(OP_SET_LVAR_INT, timer, 0)
    asm.label("hs_loop")
    asm.op(OP_WAIT, 0)
    _if(asm, [(OP_IS_PLAYER_PLAYING, (player,))], "hs_loop")
    for i, house in enumerate(script.houses):
        if house.owned:
            continue
        pick, blip, owned = (Global(g) for g in h.house_globals(i))
        skip = f"hs_nb{i}"
        _if(
            asm,
            [
                (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (owned, 0)),
                (h.OP_HAS_PICKUP_BEEN_COLLECTED, (pick,)),
            ],
            skip,
        )
        if script.exe_takes_money is None:
            # Charge only when the game did not: the cash then stands above last
            # frame's cash less the price.
            paid = f"hs_paid{i}"
            asm.op(h.OP_STORE_SCORE, player, now)
            asm.op(OP_SET_VAR_INT_TO_VAR_INT, scratch, last)
            asm.op(h.OP_SUB_VAL_FROM_INT_VAR, scratch, int(house.price))
            _if(asm, [(h.OP_IS_INT_VAR_GREATER_THAN_INT_VAR, (now, scratch))], paid)
            asm.op(OP_ADD_SCORE, player, -int(house.price))
            asm.label(paid)
        elif script.exe_takes_money is False:
            asm.op(OP_ADD_SCORE, player, -int(house.price))
        asm.op(OP_SET_VAR_INT, owned, 1)
        asm.op(h.OP_REMOVE_PICKUP, pick)
        asm.op(h.OP_REMOVE_BLIP, blip)
        asm.op(
            h.OP_ADD_SHORT_RANGE_SPRITE_BLIP_FOR_CONTACT_POINT,
            *(float(v) for v in house.door),
            h.SPRITE_OWNED,
            blip,
        )
        asm.op(h.OP_CHANGE_BLIP_DISPLAY, blip, h.BLIP_ONLY)
        asm.op(
            h.OP_SET_CLOSEST_ENTRY_EXIT_FLAG,
            float(house.door[0]),
            float(house.door[1]),
            float(house.radius),
            h.ENTRY_EXIT_ENABLED,
            1,
        )
        if house.garage:
            asm.op(h.OP_ACTIVATE_GARAGE, house.garage)
        asm.op(h.OP_INCREMENT_INT_STAT, h.STAT_PROPERTY_BUDGET, int(house.price))
        asm.op(h.OP_PRINT_BIG, h.SUITE_TEXT if house.suite else h.BOUGHT_TEXT, 5000, 2)
        asm.op(h.OP_PLAY_MISSION_PASSED_TUNE, h.PASSED_TUNE)
        if house.room >= 0:
            asm.op(OP_SET_VAR_INT, Global(h.room_globals(house.room)[2]), 1)
        asm.label(skip)
    for r, spot in enumerate(script.saves):
        pickup, up, want = (Global(g) for g in h.room_globals(r))
        put = f"hs_np{r}"
        # Put the disk up once the room is wanted, only with the plugin's gate open
        # (tried every 3 s; each try waits for the plugin to write the gate again).
        _if(
            asm,
            [
                (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (save_on, 1)),
                (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (want, 1)),
                (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (up, 0)),
                (OP_IS_INT_LVAR_GREATER_THAN_NUMBER, (timer, 3000)),
            ],
            put,
        )
        asm.op(OP_SET_LVAR_INT, timer, 0)
        asm.op(OP_SET_VAR_INT, gate, 0)
        asm.op(OP_WAIT, 100)
        _if(asm, [(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (gate, h.SAVE_GATE_VALUE))], put)
        asm.op(
            h.OP_CREATE_PICKUP,
            h.SAVE_PICKUP_MODEL,
            h.PICKUP_ONCE,
            float(spot.x),
            float(spot.y),
            float(spot.z),
            pickup,
        )
        asm.op(OP_SET_VAR_INT, up, 1)
        asm.label(put)
        done = f"hs_ns{r}"
        _if(
            asm,
            [
                (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (up, 1)),
                (h.OP_HAS_PICKUP_BEEN_COLLECTED, (pickup,)),
            ],
            done,
        )
        asm.op(OP_SET_PLAYER_CONTROL, player, 0)
        shut = f"hs_sx{r}"
        if on_mission_guard:
            free = f"hs_sf{r}"
            flag = Global(_missions.MISSION_FLAG)
            _if(asm, [(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (flag, 1))], free)
            asm.op(_missions.OP_PRINT_HELP, _missions.TEXT_NO_SAVE)
            asm.op(OP_GOTO, Label(shut))
            asm.label(free)
        asm.op(OP_SET_VAR_INT, gate, 0)
        asm.op(OP_WAIT, 100)
        _if(asm, [(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (gate, h.SAVE_GATE_VALUE))], shut)
        asm.op(h.OP_ACTIVATE_SAVE_MENU)
        wait, back = f"hs_sw{r}", f"hs_sd{r}"
        asm.label(wait)
        _if(asm, [(NOT | h.OP_HAS_SAVE_GAME_FINISHED, ())], back)
        asm.op(OP_WAIT, 0)
        asm.op(OP_GOTO, Label(wait))
        asm.label(back)
        asm.op(h.OP_SET_FADING_COLOUR, 0, 0, 0)
        asm.op(OP_DO_FADE, 1000, 0)
        asm.label(shut)
        # The disk again (a "once" pickup is gone once used), the player beside it.
        asm.op(h.OP_REMOVE_PICKUP, pickup)
        asm.op(
            h.OP_CREATE_PICKUP,
            h.SAVE_PICKUP_MODEL,
            h.PICKUP_ONCE,
            float(spot.x),
            float(spot.y),
            float(spot.z),
            pickup,
        )
        asm.op(h.OP_CLEAR_AREA, float(spot.out_x), float(spot.out_y), float(spot.out_z), 1.0, 1)
        asm.op(
            h.OP_SET_CHAR_COORDINATES,
            actor,
            float(spot.out_x),
            float(spot.out_y),
            float(spot.out_z),
        )
        asm.op(h.OP_SET_CHAR_HEADING, actor, float(spot.heading_deg))
        asm.op(OP_WAIT, 0)
        asm.op(OP_DO_FADE, 1000, 1)
        asm.op(h.OP_RESTORE_CAMERA_JUMPCUT)
        asm.op(OP_SET_CAMERA_BEHIND_PLAYER)
        asm.op(OP_WAIT, 500)
        _if(asm, [(OP_IS_PLAYER_PLAYING, (player,))], done)
        asm.op(OP_SET_PLAYER_CONTROL, player, 1)
        asm.label(done)
    asm.op(h.OP_STORE_SCORE, player, last)
    asm.op(OP_GOTO, Label("hs_loop"))


@dataclass(frozen=True)
class StockTables:
    """Tables our main.scm takes over from the user's own stock main.scm at build time
    (``saearth.scm.stock``), so stock streamed scripts find what they expect."""

    model_names: tuple[str, ...]
    """The model name table, entry 0 first."""
    streamed: tuple[tuple[str, int], ...]
    """(name, size) per streamed script, in the user's order."""

    def validate(self) -> None:
        if not self.model_names:
            raise ValueError("the model name table needs at least the blank entry 0")
        for n in self.model_names:
            if len(n.encode("latin-1")) >= MODEL_NAME_LEN:
                raise ValueError(f"model name {n!r} is too long")
        if len(self.streamed) > MAX_STREAMED_SCRIPTS:
            raise ValueError(f"at most {MAX_STREAMED_SCRIPTS} streamed scripts")
        for name, size in self.streamed:
            if not 1 <= len(name.encode("latin-1")) < STREAMED_NAME_LEN or size < 0:
                raise ValueError(f"bad streamed script entry {name!r} {size}")


def _model_table(names: Sequence[str]) -> bytes:
    body = struct.pack("<I", len(names))
    for n in names:
        body += n.encode("latin-1").ljust(MODEL_NAME_LEN, b"\x00")
    return body


def _streamed_table(entries: Sequence[tuple[str, int]], first_offset: int) -> bytes:
    largest = max((size for _, size in entries), default=0)
    body = struct.pack("<II", largest, len(entries))
    offset = first_offset
    for name, size in entries:
        # The offset field is not read by the game; written as running byte positions
        # after the main script, as stock files have it.
        body += name.encode("latin-1").ljust(STREAMED_NAME_LEN, b"\x00")
        body += struct.pack("<II", offset, size)
        offset += size
    return body


def main_code(
    start: tuple[float, float, float],
    hospitals: Sequence[RestartPoint] | None = None,
    police: Sequence[RestartPoint] | None = None,
    unlock_cities: bool = True,
    zone_population: Sequence[ZonePopulation] | None = None,
    car_generators: Sequence[CarGenerator] | None = None,
    shops: _shops.ShopTable | None = None,
    start_money: int | None = None,
    pickups: _pickups.PickupScript | None = None,
    houses: _houses.HouseScript | None = None,
    weather: bool = False,
    missions: _missions.MissionScript | None = None,
    start_heading: float | None = None,
    gang_zones: Sequence[tuple[str, int, int]] | None = None,
    economy: _economy.EconomyScript | None = None,
    *,
    brains: _brains.BrainTable | None = None,
    mod_shops: _modshops.ModShopScript | None = None,
    carried: _carried.CarriedScripts | None = None,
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
    if missions is not None:
        # The mission flag and the mission state block (saearth.scm.missions), after
        # stat 181 so its copy holds the value the jobs see.
        missions.startup(asm)
    for label, pop_type in _zone_population(zone_population):
        asm.op(OP_SET_ZONE_POPULATION_TYPE, label, pop_type)
    for label, gang, strength in gang_zones or ():
        # Territory as the stock script sets it at a new game; the zone info keeps it
        # in the save from then on (saearth.generate.gangs).
        if not (1 <= len(label) <= 7 and 0 <= gang <= 9 and 0 <= strength <= 255):
            raise ValueError(f"gang zone {label!r} {gang} {strength} is out of range")
        asm.op(OP_SET_ZONE_GANG_STRENGTH, label, gang, strength)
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
    if shops is not None:
        for off, value in shops.global_ints:
            asm.op(OP_SET_VAR_INT, Global(off), value)
        for b in shops.blips:
            asm.op(
                OP_ADD_SHORT_RANGE_SPRITE_BLIP_FOR_COORD,
                float(b.x),
                float(b.y),
                float(b.z),
                b.sprite,
                Global(BLIP_HANDLE),
            )
    if pickups is not None:
        # The free-roam world of pickups, collectibles and stunt jumps, as the stock
        # INITIAL mission makes it at a new game (saearth.scm.pickups).
        handle = Global(_pickups.PICKUP_HANDLE)
        for opcode, args in pickups.ops():
            asm.op(opcode, *(handle if a is None else a for a in args))
    if houses is not None:
        # Safe houses for sale, the starter house owned (saearth.scm.houses).
        for opcode, hargs in houses.startup_ops():
            asm.op(opcode, *(_house_arg(a) for a in hargs))
    if economy is not None:
        # Income pickups, the job board's icon, the betting machine's script
        # (saearth.scm.economy, docs/spikes/72).
        for opcode, eargs in economy.startup_ops():
            asm.op(opcode, *(_house_arg(a) for a in eargs))
    if brains is not None:
        # Street machines, food carts and gym machines run their stock scripts
        # (saearth.scm.brains), registered as the stock start-up does.
        for opcode, bargs in brains.startup_ops():
            asm.op(opcode, *bargs)
    gym_machines = brains.gym_machines() if brains is not None else ()
    if gym_machines or (missions is not None and missions.has_rooms()):
        # The gym machines' workout dates and the day's total, as the stock INITIAL
        # mission sets them at a new game (block 1 @274876..274904).
        for date_global in _brains.GYM_DATE:
            asm.op(OP_SET_VAR_INT, Global(date_global), -1)
        asm.op(OP_SET_VAR_FLOAT, Global(_brains.GYM_DAY_TOTAL), 0.0)
    if mod_shops is not None:
        # The mod garages of their game types and switched on, as the stock start-up
        # does for the stock ones (saearth.scm.modshops).
        for opcode, margs in mod_shops.startup_ops():
            asm.op(opcode, *margs)  # type: ignore[arg-type]
    if carried is not None:
        # The parachute's tuning, as the stock start-up sets it (saearth.scm.carried).
        for opcode, cargs in carried.startup_ops():
            asm.op(opcode, *(_house_arg(a) for a in cargs))
    # asm.op(OP_REQUEST_COLLISION, x, y)
    # asm.op(OP_LOAD_SCENE, x, y, z)
    asm.op(OP_CREATE_PLAYER, 0, x, y, z, Global(PLAYER_CHAR))
    asm.op(OP_GET_PLAYER_CHAR, Global(PLAYER_CHAR), Global(PLAYER_ACTOR))
    if start_heading is not None:
        # Facing the way the start was chosen to face (game degrees, 0 north, 90 west).
        asm.op(OP_SET_CHAR_HEADING, Global(PLAYER_ACTOR), float(start_heading) % 360.0)
    asm.op(OP_GET_PLAYER_GROUP, Global(PLAYER_CHAR), Global(PLAYER_GROUP))
    if missions is not None:
        missions.restore(asm)
    if start_money:
        asm.op(OP_ADD_SCORE, Global(PLAYER_CHAR), int(start_money))
    asm.op(OP_SET_CAMERA_BEHIND_PLAYER)
    if weather:
        # The map's own weather sequence, which the runtime plugin writes into the
        # game's weather lists (saearth.model.weather_cycle): start on its first entry.
        asm.op(OP_RELEASE_WEATHER)
        asm.op(OP_SET_WEATHER_TO_APPROPRIATE_TYPE_NOW)
    else:
        asm.op(OP_FORCE_WEATHER_NOW, 1)
    asm.op(OP_WAIT, 0)
    for texture, model, part in DEFAULT_CLOTHES:
        asm.op(OP_GIVE_PLAYER_CLOTHES, Global(PLAYER_CHAR), texture, model, part)
    asm.op(OP_BUILD_PLAYER_MODEL, Global(PLAYER_CHAR))
    asm.op(OP_SET_AREA_VISIBLE, 0)
    asm.op(OP_SET_PLAYER_CONTROL, Global(PLAYER_CHAR), 1)
    asm.op(OP_DO_FADE, 1000, 1)  # fade in over one second
    if shops is not None and shops.entries:
        asm.op(OP_START_NEW_SCRIPT, Label("sw_start"), End())
    if houses is not None and houses.houses:
        asm.op(OP_START_NEW_SCRIPT, Label("hs_start"), End())
    if missions is not None and missions.entries:
        asm.op(OP_START_NEW_SCRIPT, Label("lj_start"), End())
        if missions.opening:
            asm.op(OP_START_NEW_SCRIPT, Label("op_start"), End())
        if missions.has_rooms():
            # The gyms' fighting styles (saearth.scm.gyms), as the stock start-up
            # starts its GYM thread.
            asm.op(OP_START_NEW_SCRIPT, Label("gy_start"), End())
    if economy is not None and economy.needs_thread:
        asm.op(OP_START_NEW_SCRIPT, Label("ec_start"), End())
    if mod_shops is not None:
        # Our start condition for the mod-shop copy carried after it (never the stock
        # streamed CARMOD1, saearth.scm.modshops).
        asm.op(OP_START_NEW_SCRIPT, Label("mg_start"), End())
    if carried is not None:
        asm.op(OP_START_NEW_SCRIPT, Label("ci_start"), End())
    if gym_machines:
        # Our guard for the gym machine scripts after a death, an arrest or leaving the
        # room mid-workout (saearth.scm.brains); stock has none.
        asm.op(OP_START_NEW_SCRIPT, Label("gg_start"), End())
    asm.label("idle")
    if _reads_language(shops, brains, mod_shops):
        # The game's language, as the stock main loop keeps it (main@60089): the shop,
        # mod-shop and gym machine scripts lay out their menus by it, and only stock main
        # writes it at the start (``shops.G_LANGUAGE``). The language changes only in the
        # pause menu, so once a tick of this loop is soon enough; the first write comes
        # before any stock script can run.
        asm.op(OP_GET_CURRENT_LANGUAGE, Global(_shops.G_LANGUAGE))
    asm.op(OP_WAIT, 250)
    asm.op(OP_GOTO, Label("idle"))
    if shops is not None and shops.entries:
        _emit_shop_watcher(asm, shops)
    if houses is not None and houses.houses:
        _emit_house_thread(asm, houses, on_mission_guard=missions is not None)
    if missions is not None and missions.entries:
        missions.emit_threads(asm)
    if economy is not None and economy.needs_thread:
        table = missions.ordered() if missions is not None else []
        index = {e.number: k for k, e in enumerate(table)}
        economy.emit_thread(asm, index.__getitem__)
    if mod_shops is not None:
        mod_shops.emit_thread(asm)
    if carried is not None:
        carried.emit_thread(asm)
    if gym_machines:
        _emit_gym_guard(asm, gym_machines)
    return asm


def build_minimal_scm(
    start: tuple[float, float, float],
    hospitals: Sequence[RestartPoint] | None = None,
    police: Sequence[RestartPoint] | None = None,
    unlock_cities: bool = True,
    zone_population: Sequence[ZonePopulation] | None = None,
    car_generators: Sequence[CarGenerator] | None = None,
    stock: StockTables | None = None,
    shops: _shops.ShopTable | None = None,
    start_money: int | None = None,
    pickups: _pickups.PickupScript | None = None,
    houses: _houses.HouseScript | None = None,
    weather: bool = False,
    missions: _missions.MissionScript | None = None,
    start_heading: float | None = None,
    gang_zones: Sequence[tuple[str, int, int]] | None = None,
    economy: _economy.EconomyScript | None = None,
    *,
    brains: _brains.BrainTable | None = None,
    mod_shops: _modshops.ModShopScript | None = None,
    carried: _carried.CarriedScripts | None = None,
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
    `stock` carries the model name and streamed script tables of the user's own stock
    script, and `shops` the interior watcher that starts stock shop scripts
    (``saearth.scm.shops``); a shop table needs the stock tables. Left out, the script
    is byte for byte what it was without them. `start_money` is cash given when a new
    game starts (``saearth.scm.settings``); None or 0 gives none. `pickups` are the
    pickups, collectibles and stunt jumps made at a new game (``saearth.scm.pickups``);
    left out, the script is byte for byte what it was without them. `houses` are the
    safe houses (``saearth.scm.houses``). With `weather` the script releases the
    weather to the game's own lists, which the runtime plugin fills with the map's
    sequence; without it the weather stays forced sunny as before. `missions` adds the
    mission groundwork and the mission blocks (``saearth.scm.missions``): the mission
    flag, the job launcher, the mission table and the blocks after the main part; left
    out, the script is byte for byte what it was without it. `start_heading` (game
    degrees) turns the player that way right after the player is created; left out, the
    game's default facing and the bytes as before. `brains` attaches stock streamed
    scripts to models at a new game (``saearth.scm.brains``); it needs the stock tables.
    `carried` starts the stock parachute and camera scripts as the stock main loop does
    (``saearth.scm.carried``); it needs the stock tables. Left out, the bytes as before.
    """
    if start_money is not None and not 0 <= start_money <= 999_999_999:
        raise ValueError(f"start money {start_money} is out of range")
    if shops is not None:
        if stock is None:
            raise ValueError("shops need the stock tables (streamed script numbers)")
        shops.validate(GLOBAL_SPACE_SIZE, len(stock.streamed))
    if stock is not None:
        stock.validate()
    if brains is not None:
        if stock is None:
            raise ValueError("object brains need the stock tables (script and model numbers)")
        brains.validate(len(stock.streamed), len(stock.model_names))
    if mod_shops is not None:
        mod_shops.validate()
        if missions is None:
            # The missions' check below covers it otherwise.
            _layout.check(list(_layout.BASE_RESERVATIONS) + mod_shops.reservations())
    if carried is not None:
        if stock is None:
            # The parachute script names models by the main script's table, and both
            # scripts are started by their numbers in the streamed table.
            raise ValueError("the item scripts need the stock tables")
        carried.validate(len(stock.streamed))
        if missions is None:
            reserved_items = list(_layout.BASE_RESERVATIONS) + carried.reservations()
            if mod_shops is not None:
                reserved_items += mod_shops.reservations()
            _layout.check(reserved_items)
    if pickups is not None:
        pickups.validate()
    if houses is not None:
        houses.validate()
    if economy is not None:
        economy.validate()
        if (economy.work is not None or economy.betting_number is not None) and missions is None:
            raise ValueError("the job board and betting need the mission groundwork")
        numbers = {e.number for e in missions.entries} if missions is not None else set()
        wanted = [j.number for j in (economy.work.jobs if economy.work else ())]
        wanted += [economy.betting_number] if economy.betting_number is not None else []
        if not set(wanted) <= numbers:
            missing = sorted(set(wanted) - numbers)
            raise ValueError(f"economy: missions {missing} are not in the table")
    if missions is not None:
        if not unlock_cities:
            # The jobs read stat 181; below 2 they keep to the stock city outlines.
            raise ValueError("missions need unlock_cities (stat 181 = 4)")
        missions.validate()
        reserved = list(_layout.BASE_RESERVATIONS) + missions.reservations()
        for off in sorted({o for o, _ in (shops.global_ints if shops else ())}):
            if _layout.owner_of(off, reserved) is None:
                reserved.append(
                    _layout.Reservation(off, off + 4, "shops: stock setting", shared=True)
                )
        if economy is not None:
            reserved += economy.reservations()
        if brains is not None:
            reserved += brains.reservations()
        if mod_shops is not None:
            reserved += mod_shops.reservations()
        if carried is not None:
            reserved += carried.reservations()
        _layout.check(reserved, GLOBAL_SPACE_SIZE)
    out = bytearray()
    out += _segment(0, ord("s"), bytes(GLOBAL_SPACE_SIZE))
    if stock is None:
        # One blank model name, as every stock script has.
        out += _segment(len(out), 0, struct.pack("<I", 1) + bytes(24))
    else:
        out += _segment(len(out), 0, _model_table(stock.model_names))

    code = main_code(
        start,
        hospitals,
        police,
        unlock_cities,
        zone_population,
        car_generators,
        shops,
        start_money,
        pickups,
        houses,
        weather,
        missions,
        start_heading,
        gang_zones,
        economy,
        brains=brains,
        mod_shops=mod_shops,
        carried=carried,
    )
    blocks = missions.ordered() if missions is not None else []
    # The mission segment needs the size of the main part, which depends on what
    # follows it, so measure the remaining pieces first. All have fixed sizes.
    missions_body_size = 4 + 4 + 2 + 2 + 4 + 4 * len(blocks)
    streamed_len = 8 + (len(stock.streamed) * (STREAMED_NAME_LEN + 8) if stock else 0)
    unused_body = struct.pack("<I", 0)
    info_body = struct.pack("<IBBH", GLOBAL_SPACE_SIZE, 0, 0, 0)
    code_start = (
        len(out)
        + SEGMENT_HEADER_SIZE * 4
        + missions_body_size
        + streamed_len
        + len(unused_body)
        + len(info_body)
    )
    code_bytes = code.assemble(code_start)
    main_size = code_start + len(code_bytes)
    streamed_body = (
        _streamed_table(stock.streamed, main_size) if stock else struct.pack("<II", 0, 0)
    )
    assert len(streamed_body) == streamed_len

    # main size, largest mission size, missions, exclusive missions, largest locals,
    # then the absolute file offset of each block (the blocks follow the main part)
    if missions is None:
        mission_body = struct.pack("<IIHHI", main_size, 0, 0, 0, 0)
    else:
        offsets = []
        at = main_size
        for e in blocks:
            offsets.append(at)
            at += len(e.block)
        mission_body = struct.pack(
            "<IIHHI",
            main_size,
            missions.largest_block(),
            len(blocks),
            0,
            missions.largest_locals(),
        ) + struct.pack(f"<{len(blocks)}I", *offsets)
    assert len(mission_body) == missions_body_size
    out += _segment(len(out), 1, mission_body)
    out += _segment(len(out), 2, streamed_body)
    out += _segment(len(out), 3, unused_body)
    out += _segment(len(out), 4, info_body)
    assert len(out) == code_start
    out += code_bytes
    if len(out) > MAIN_SCRIPT_SIZE:
        raise ValueError(
            f"the main part is {len(out)} bytes; the game holds at most {MAIN_SCRIPT_SIZE}"
        )
    if blocks:
        labels = code.labels(code_start)
        for e in blocks:
            out += _resolve_externals(e, labels)
    return bytes(out)


def _resolve_externals(entry: _missions.MissionEntry, labels: dict[str, int]) -> bytes:
    """The block with each jump into the main part pointed at our label, after
    checking it still holds the value it was lifted with."""
    block = bytearray(entry.block)
    for pos, old, name in entry.externals:
        if name not in labels:
            raise ValueError(f"{entry.id}: no label {name} in the main part")
        if struct.unpack_from("<i", block, pos)[0] != old:
            raise ValueError(f"{entry.id}: the jump at {pos} no longer holds {old}")
        struct.pack_into("<i", block, pos, labels[name])
    return bytes(block)


def write_minimal_scm(
    path: Path,
    start: tuple[float, float, float],
    hospitals: Sequence[RestartPoint] | None = None,
    police: Sequence[RestartPoint] | None = None,
    unlock_cities: bool = True,
    zone_population: Sequence[ZonePopulation] | None = None,
    car_generators: Sequence[CarGenerator] | None = None,
    stock: StockTables | None = None,
    shops: _shops.ShopTable | None = None,
    start_money: int | None = None,
    pickups: _pickups.PickupScript | None = None,
    houses: _houses.HouseScript | None = None,
    weather: bool = False,
    missions: _missions.MissionScript | None = None,
    start_heading: float | None = None,
    gang_zones: Sequence[tuple[str, int, int]] | None = None,
    economy: _economy.EconomyScript | None = None,
    *,
    brains: _brains.BrainTable | None = None,
    mod_shops: _modshops.ModShopScript | None = None,
    carried: _carried.CarriedScripts | None = None,
) -> None:
    Path(path).write_bytes(
        build_minimal_scm(
            start,
            hospitals,
            police,
            unlock_cities,
            zone_population,
            car_generators,
            stock,
            shops,
            start_money,
            pickups,
            houses,
            weather,
            missions,
            start_heading,
            gang_zones,
            economy,
            brains=brains,
            mod_shops=mod_shops,
            carried=carried,
        )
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
