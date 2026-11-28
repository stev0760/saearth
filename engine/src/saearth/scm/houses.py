"""Safe houses in our own main.scm: the for-sale sign, the purchase, the door, the radar
icon, the garage and the save point (docs/spikes/32-weather-and-safe-houses.md).

The stock story script runs its houses from story tables (``BUY_PRO``, mission
``BUYPRO1``, ``PSAVE1``) that only work with the story's globals, so the map's script
does the same with the documented commands (docs/research/stock-safe-houses.md, part E):

At a new game, for each house not yet owned:

    SET_CLOSEST_ENTRY_EXIT_FLAG (09B4) door x y radius 16384 0   the door is shut
    CREATE_FORSALE_PROPERTY_PICKUP (0518) x y z price "PROP_3" -> pickup
    ADD_SHORT_RANGE_SPRITE_BLIP_FOR_CONTACT_POINT (0570) x y z 31 -> blip
    CHANGE_BLIP_DISPLAY (018B) blip 2                            icon only
    DEACTIVATE_GARAGE (02B9) name                                if it has one

and for the starter house (owned from the start) the owned icon (sprite 35) and its
garage switched on. A thread (``SAEHOME``) then watches every for-sale pickup each
frame. The game itself shows the price and the "press to buy" text and refuses when the
player is short of cash or on a mission (exe code, ``CPickup::Update``). When a pickup
is collected the thread:

- takes the price itself only if the game did not (the cash is compared with the cash
  of the frame before; GTAMods says the exe takes it, the reverse-engineered source
  does not show it, so the script works either way);
- removes the sign, turns the icon into the owned house, opens the door, switches the
  garage on, raises the property-budget stat (15) by the price, prints ``BUYPRO`` (or
  ``HSUITE`` for a hotel suite) and plays the stock mission-passed tune;
- puts up the room's save point if saving is on.

Save points (``CREATE_PICKUP 1277 3``, the stock floppy disk, type "once") stand at
the stock save spot of the room, one per room that an owned house leads into. Saving
is only offered when the runtime plugin has redirected the game's save folder to the
map's own build folder in this session (``plugin/src/mapgame.cpp``): the plugin writes
``SAVE_GATE_VALUE`` into ``G_SAVE_GATE`` every frame while the redirect holds. The
thread clears the gate, waits, and only puts up a save point, or opens the save menu,
when the value is back. Without the plugin no save point appears at all.

All state lives in a documented block of globals (``G_BLOCK``..``G_BLOCK_END``) that
the stock streamed scripts the map runs do not touch (measured: the shop, clothes,
barber, tattoo and wardrobe scripts reference globals only below 40,328), so the
plugin and later co-op code can read it: per house the pickup, the blip and the owned
flag, in house order.
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from dataclasses import dataclass

__all__ = [
    "G_BLOCK",
    "G_BLOCK_END",
    "G_SAVE_GATE",
    "MAX_HOUSES",
    "MAX_ROOMS",
    "SAVE_GATE_VALUE",
    "HouseScript",
    "SavePoint",
    "ScriptHouse",
    "house_globals",
    "read_house_script",
    "room_globals",
]

OP_SET_CLOSEST_ENTRY_EXIT_FLAG = 0x09B4
OP_CREATE_FORSALE_PROPERTY_PICKUP = 0x0518
OP_ADD_SHORT_RANGE_SPRITE_BLIP_FOR_CONTACT_POINT = 0x0570
OP_CHANGE_BLIP_DISPLAY = 0x018B
OP_REMOVE_BLIP = 0x0164
OP_ACTIVATE_GARAGE = 0x0299
OP_DEACTIVATE_GARAGE = 0x02B9
OP_HAS_PICKUP_BEEN_COLLECTED = 0x0214
OP_REMOVE_PICKUP = 0x0215
OP_CREATE_PICKUP = 0x0213
OP_STORE_SCORE = 0x010B
OP_SUB_VAL_FROM_INT_VAR = 0x000C
OP_IS_INT_VAR_GREATER_THAN_INT_VAR = 0x001C
OP_INCREMENT_INT_STAT = 0x0623
OP_PRINT_BIG = 0x00BA
OP_PLAY_MISSION_PASSED_TUNE = 0x0394
OP_ACTIVATE_SAVE_MENU = 0x03D8
OP_HAS_SAVE_GAME_FINISHED = 0x03D9
OP_SET_FADING_COLOUR = 0x0169
OP_CLEAR_AREA = 0x0395
OP_SET_CHAR_COORDINATES = 0x00A1
OP_SET_CHAR_HEADING = 0x0173
OP_RESTORE_CAMERA_JUMPCUT = 0x02EB

ENTRY_EXIT_ENABLED = 16384
"""The door marker's "enable access" flag (0x4000), as the stock script uses it."""
SPRITE_FOR_SALE = 31
SPRITE_OWNED = 35
BLIP_ONLY = 2
STAT_PROPERTY_BUDGET = 15
SAVE_PICKUP_MODEL = 1277
"""``pickupsave`` (the floppy disk), ``maps/generic/dynamic.ide``."""
PICKUP_ONCE = 3
FOR_SALE_TEXT = "PROP_3"
BOUGHT_TEXT = "BUYPRO"
SUITE_TEXT = "HSUITE"
PASSED_TUNE = 2

G_BLOCK = 42000
G_SAVE_GATE = 42000
"""Written by the runtime plugin while the save folder is the map's own."""
SAVE_GATE_VALUE = 0x5341_4553
"""The plugin's "saves are redirected" mark (any value no game state holds)."""
G_MONEY_LAST = 42004
G_MONEY_NOW = 42008
G_SCRATCH = 42012
G_SAVE_ON = 42016
"""1 when saving is switched on for this map (set at start-up)."""
G_HOUSES = 42032
HOUSE_STRIDE = 12
MAX_HOUSES = 64
G_ROOMS = G_HOUSES + HOUSE_STRIDE * MAX_HOUSES  # 42800
ROOM_STRIDE = 12
MAX_ROOMS = 32
G_BLOCK_END = G_ROOMS + ROOM_STRIDE * MAX_ROOMS  # 43184, below the 43800 bytes
THREAD = "SAEHOME"


def house_globals(index: int) -> tuple[int, int, int]:
    """(pickup, blip, owned) global offsets of house ``index`` (0-based)."""
    base = G_HOUSES + HOUSE_STRIDE * index
    return base, base + 4, base + 8


def room_globals(index: int) -> tuple[int, int, int]:
    """(save pickup, save point up, save point wanted) global offsets of room
    ``index``: wanted once an owned house leads into the room, up once the disk
    stands there."""
    base = G_ROOMS + ROOM_STRIDE * index
    return base, base + 4, base + 8


@dataclass(frozen=True)
class SavePoint:
    """The save spot of one room: where the disk stands and where the player is put
    after saving (stock values read from the user's script at build time)."""

    room: str
    x: float
    y: float
    z: float
    out_x: float
    out_y: float
    out_z: float
    heading_deg: float


@dataclass(frozen=True)
class ScriptHouse:
    id: str
    door: tuple[float, float, float]
    """The house's exterior door marker (the 09B4 search point)."""
    radius: float
    """09B4 search radius: no other door marker is nearer the door than twice this."""
    sale: tuple[float, float, float]
    price: int
    owned: bool = False
    garage: str | None = None
    room: int = -1
    """Index into ``HouseScript.saves``, -1 when the room has no save point."""
    suite: bool = False


@dataclass(frozen=True)
class HouseScript:
    houses: tuple[ScriptHouse, ...]
    saves: tuple[SavePoint, ...] = ()
    saving: bool = False
    """Save points on (still only when the plugin's redirect holds)."""
    exe_takes_money: bool | None = None
    """None: the script checks; True: never charge; False: always charge."""

    def validate(self) -> None:
        if len(self.houses) > MAX_HOUSES:
            raise ValueError(f"at most {MAX_HOUSES} safe houses, got {len(self.houses)}")
        if len(self.saves) > MAX_ROOMS:
            raise ValueError(f"at most {MAX_ROOMS} rooms with a save point")
        ids = [h.id for h in self.houses]
        if len(set(ids)) != len(ids):
            raise ValueError("safe house ids must be unique")
        for h in self.houses:
            if not 0 <= h.price <= 99_999_999:
                raise ValueError(f"{h.id}: price {h.price} out of range")
            if not 0.5 <= h.radius <= 10.0:
                raise ValueError(f"{h.id}: door radius {h.radius} out of range")
            if h.garage is not None and not 1 <= len(h.garage) <= 7:
                raise ValueError(f"{h.id}: garage name {h.garage!r} must be 1..7 characters")
            if not -1 <= h.room < len(self.saves):
                raise ValueError(f"{h.id}: room index {h.room} out of range")

    # ---- start-up -------------------------------------------------------------------

    def startup_ops(self) -> Iterator[tuple[int, tuple[object, ...]]]:
        """(opcode, args) for the new-game start-up; ``("G", offset)`` marks a global,
        resolved by the caller (``saearth.scm.minimal``)."""
        yield 0x0004, (("G", G_SAVE_ON), 1 if self.saving else 0)
        for k in range(len(self.saves)):
            _, up, want = room_globals(k)
            yield 0x0004, (("G", up), 0)
            yield 0x0004, (("G", want), 0)
        for i, h in enumerate(self.houses):
            pick, blip, owned = house_globals(i)
            if h.owned:
                yield 0x0004, (("G", owned), 1)
                yield 0x0004, (("G", pick), -1)
                yield (
                    OP_ADD_SHORT_RANGE_SPRITE_BLIP_FOR_CONTACT_POINT,
                    (
                        *map(float, h.door),
                        SPRITE_OWNED,
                        ("G", blip),
                    ),
                )
                yield OP_CHANGE_BLIP_DISPLAY, (("G", blip), BLIP_ONLY)
                if h.garage:
                    yield OP_ACTIVATE_GARAGE, (h.garage,)
                if h.room >= 0:
                    yield 0x0004, (("G", room_globals(h.room)[2]), 1)
                continue
            yield 0x0004, (("G", owned), 0)
            yield (
                OP_SET_CLOSEST_ENTRY_EXIT_FLAG,
                (
                    float(h.door[0]),
                    float(h.door[1]),
                    float(h.radius),
                    ENTRY_EXIT_ENABLED,
                    0,
                ),
            )
            yield (
                OP_CREATE_FORSALE_PROPERTY_PICKUP,
                (
                    *map(float, h.sale),
                    int(h.price),
                    FOR_SALE_TEXT,
                    ("G", pick),
                ),
            )
            yield (
                OP_ADD_SHORT_RANGE_SPRITE_BLIP_FOR_CONTACT_POINT,
                (
                    *map(float, h.sale),
                    SPRITE_FOR_SALE,
                    ("G", blip),
                ),
            )
            yield OP_CHANGE_BLIP_DISPLAY, (("G", blip), BLIP_ONLY)
            if h.garage:
                yield OP_DEACTIVATE_GARAGE, (h.garage,)


def read_house_script(scm: bytes) -> dict[str, list[tuple[float, ...]]]:
    """The for-sale signs (x, y, z, price) and door switches (x, y, radius, state) of a
    main.scm written with a ``HouseScript``, in script order (for round-trip tests; it
    looks for the exact layouts written here)."""
    import re

    out: dict[str, list[tuple[float, ...]]] = {"sale": [], "door": []}
    sale = re.compile(
        rb"\x18\x05\x06(.{4})\x06(.{4})\x06(.{4})(\x01.{4}|\x05.{2}|\x04.)\x09PROP_3\x00\x00",
        re.DOTALL,
    )
    for m in sale.finditer(scm):
        x, y, z = (struct.unpack("<f", m.group(k))[0] for k in (1, 2, 3))
        raw = m.group(4)
        price = {1: "<i", 5: "<h", 4: "<b"}[raw[0]]
        out["sale"].append((x, y, z, float(struct.unpack(price, raw[1:])[0])))
    door = re.compile(
        rb"\xb4\x09\x06(.{4})\x06(.{4})\x06(.{4})\x05\x00\x40\x04([\x00\x01])", re.DOTALL
    )
    for m in door.finditer(scm):
        x, y, r = (struct.unpack("<f", m.group(k))[0] for k in (1, 2, 3))
        out["door"].append((x, y, r, float(m.group(4)[0])))
    return out
