"""Who owns which global variables of our main.scm, and which ones the stock scripts use.

The game gives a main.scm one block of global variable space (43,800 bytes on our maps,
as stock; a save keeps it whole). Our own threads, the stock streamed scripts we start
(shops, wardrobes and the like), the runtime plugin and the lifted stock side jobs all
share it. This module is the one place that says who owns what: ``check`` refuses
overlaps between our blocks, so a new block of state cannot land on an old one by
accident, and ``STOCK_SCRIPTS`` lists the globals of every stock streamed script we
start or plan to start, so a unit test (``tests/test_script_globals.py``) refuses any of
our own blocks that lands on one of them.

Our blocks (byte offsets, end exclusive; each module defines its own block from one
base number):

    8..16          player, player's ped (stock offsets, shared on purpose)
    16..20, 24..32, 36..40
                   held for the stock gym brains (GYMBIKE, GYMTREAD write them), shared
    20..24         handle: car generator (``minimal``)
    32..36         handle: blip (``minimal``)
    40..44         handle: pickup (``pickups``)
    44..48         the player group (``minimal.PLAYER_GROUP``; the stock offset, shared)
    1636..1640     the mission flag (stock offset, declared by our script)
    2824..2832     shops: loaded shop text (stock offset)
    9648..9652, 21380..21400
                   stock gym state, shared by the gym brains and the lifted gym
                   missions (``GYM_SHARED``)
    4996..5048     shops: the watcher's state, mostly at stock offsets (``shops``)
    616            the game's current language, written by our main thread as stock main
                   writes it (``shops.G_LANGUAGE``, stock offset, shared)
    2688, 2696, 21140, 40180
                   shops: the fast-food meal count, its run flag and start time and
                   JUNKFUD's "too full" flag; the watcher clears them as the stock main
                   loop does (``shops.FOOD_RESET_GLOBALS``, stock offsets, shared)
    1560, 2832     betting: the stock busy flags and request (``economy``)
    2388, 5032     stock settings the shop table sets (``stock-doors.txt`` ``global``)
    24000..27204   missions: state block and job slots (``missions``, versioned by
                   ``missions.LAYOUT_VERSION``)
    28000..28552   economy: income pickups, the job board (``economy.G_BLOCK``)
    29000..29008   mod garages: 1 while the carried mod-shop copy runs, and the
                   player's area (``modshops.G_INSTANCES``)
    29008..29012   the parachute and camera scripts' instance count
                   (``carried.G_INSTANCES``)
    29012..29020   the gym guard's copy of today's day and month, on maps with gym
                   machines (``GYM_GUARD_DATE``, reserved by ``brains.BrainTable``)
    6000..6008, 6012..6028
                   the parachute tuning, set at a new game as the stock start-up sets
                   it (``carried.TUNING``, stock offsets, shared)
    42000..43184   safe houses and save points, with the save gate the plugin writes
                   (``houses.G_BLOCK``)

The stock streamed scripts (script.img; numbers are positions in the streamed-script
table). Read from the user's own ``main.scm`` and ``script.img`` by walking every
instruction of the 78 scripts of the 79-entry table that hold code (the last, AAA, is
8 bytes and no code) and collecting every global operand (plain, text and array
globals and global array indexes). The ranges are checked, not trusted:
``tests/test_stock_walk.py`` recomputes every script's ranges from the user's files
through ``saearth.scm.reader`` and fails when they differ from this table (it skips
without ``SAEARTH_SA_INSTALL``). CARMOD1's 40328..41948 and gate 9328, and the gym
brains' 16, 24, 28, 36, agree with the earlier read in
``docs/research/gap-audits-2026-12-15/stock-features-verification.md`` sections 1.4
and 2. Read only; not tested in game. Offsets are interop facts, like opcode numbers;
no script bytes are kept. ``docs/research/script-globals.md`` has the whole map.

Some stock streamed scripts jump into the stock main part (GOSUB or START_NEW_SCRIPT
with a positive target): BCESAR2, BCESAR3, SLOT_MACHINE, BASKETB, BLACKJ, WHEELO,
LOWR_CONT and DANCE (``reader.StreamedScript.main_jumps``). Under our main.scm those
offsets hold our code, so none of them may be started until that is handled; the
scripts we start now (``runs``: among them PLAYER_PARACHUTE and CAMERA,
``saearth.scm.carried``), the brains we register (``saearth.scm.brains``) and CARMOD1
make no such jump.

- Below 9328 the stock scripts use scattered values (the player, scratch, the mission
  flag, the shop values at 2824 and 4996..5040, the gym brains' 7252..7364). Above it
  they use two bands: 9328..21412 (the shops' shared menus and arrays, vending, food
  carts, casino, burglary, dance and gym values) and 33072..43792 (one run per script,
  packed end to end: parachute, casino, gyms, basketball, the shops, CARMOD1
  40328..41948, the cranes, IMPOUND 42064..42984, VALET 42984..43792). No stock
  streamed script uses 21412..33072; our mission and economy blocks sit there.
- Our safe-house block 42000..43184 lies on the cranes', IMPOUND's and VALET's state.
  None of them is started or planned; lifting one of them (gap register TD-19) means
  moving that block first, and the save gate with it (``build.continuity`` finds a
  map's save by it).
- ``ITEM_SCRIPT_SWITCHES`` (60, 6044, 6048, 7608): read by CAMERA and
  PLAYER_PARACHUTE, written only by stock code; held back like the mod-shop gate.
- ``MOD_SHOP_GATE`` (9328): CARMOD1 waits while it is not 0. Stock main never writes
  it, only stock missions do; nothing of ours may.
- The gym brains GYMBIKE and GYMTREAD write 16 and 24, and 28 and 36. Our handles
  moved off them when the brains were registered (gap register TD-5,
  ``saearth.scm.brains``): the player group 16 -> 44, the blip handle 24 -> 32, the
  pickup handle 28 -> 40.

Stock offsets kept on purpose (interop facts, read from the user's own files):

- 8, 12: the player and the player's ped, as every stock script expects them;
- 44: the player's group, where stock keeps it (``main@56333``) and where the stock
  streamed scripts that add peds to it read it (GF_DATE, DANCE, CAMERA; read from the
  user's script.img, not tested in game);
- 16, 24, 28, 36: never ours. The stock gym machine scripts write running floats there
  (GYMBIKE 16 and 24, GYMTREAD 28 and 36; ``saearth.scm.brains``,
  ``docs/research/gap-audits-2026-12-15/stock-features-verification.md`` section 2).
  Our scratch handles moved off them: the player group 16 -> 44, the blip handle
  24 -> 32, the pickup handle 28 -> 40 (the car generator handle stays at 20). No
  stock streamed script uses 20, 32 or 40 (every script of the user's script.img read);
- 1636: the mission flag. The user's stock streamed scripts (gyms, barber, shops and
  others) read it at that offset to stay out of the way during a mission, and our
  script declares it there (``DECLARE_MISSION_FLAG``) so the game's own "on a mission"
  checks use it too.

Everything else a lifted job used at a stock offset is moved into our mission block
(``saearth.scm.missions``), so its state sits in documented places the plugin can read.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable
from dataclasses import dataclass

from saearth.scm import houses as _houses
from saearth.scm import shops as _shops

__all__ = [
    "BASE_RESERVATIONS",
    "GLOBAL_SPACE",
    "GYM_GUARD_DATE",
    "GYM_GUARD_DATE_OWNER",
    "GYM_SHARED",
    "GYM_SHARED_OWNER",
    "HELD_BACK",
    "ITEM_SCRIPT_SWITCHES",
    "LANGUAGE_OWNER",
    "MOD_SHOP_GATE",
    "MOD_SHOP_STATE",
    "STOCK_SCRIPTS",
    "Reservation",
    "StockScript",
    "check",
    "owner_of",
    "stock_conflicts",
]

GLOBAL_SPACE = 43800


@dataclass(frozen=True)
class Reservation:
    start: int
    end: int
    """Exclusive."""
    owner: str
    shared: bool = False
    """A stock offset we use on purpose because stock scripts read or write it there
    (the player, the mission flag, the shop scripts' values): exempt from
    ``stock_conflicts``."""

    def overlaps(self, other: Reservation) -> bool:
        return self.start < other.end and other.start < self.end


@dataclass(frozen=True)
class StockScript:
    """The globals one stock streamed script uses (every operand, read or written)."""

    number: int
    """Position in the stock streamed-script table."""
    name: str
    status: str
    """``runs``: our script starts it (shop table, betting, the parachute and camera
    scripts of ``saearth.scm.carried``); ``listed``: checked in the
    shop table's expect line only; ``planned``: on the plan (mod shops, gyms, vending,
    food carts, arcade, pool, casino, basketball)."""
    ranges: tuple[tuple[int, int], ...]
    """(start, end exclusive) byte offsets, merged."""


MOD_SHOP_GATE = 9328
"""CARMOD1 waits while this global is not 0; nothing of ours may write it."""
MOD_SHOP_STATE = (40328, 41948)
"""CARMOD1's own state (16 arrays of 12 values among it)."""
ITEM_SCRIPT_SWITCHES: tuple[tuple[int, str], ...] = (
    (60, "CAMERA waits while it is not 0 (stock main threads set it)"),
    (6044, "PLAYER_PARACHUTE: 1 locks the steering (stock missions set it)"),
    (6048, "PLAYER_PARACHUTE: 1 opens the canopy without the button (stock missions)"),
    (7608, "PLAYER_PARACHUTE: 1 keeps the canopy shut (stock missions set it)"),
)
"""Stock words the parachute and camera scripts only read, which switch part of them
off when not 0. Only stock code writes them; nothing of ours may."""

# fmt: off
STOCK_SCRIPTS: tuple[StockScript, ...] = (
    StockScript(0, "PLAYER_PARACHUTE", "runs", (
        (8, 16), (276, 288), (292, 304), (1636, 1640), (5988, 5996), (6000, 6008), (6012, 6040),
        (6044, 6056), (7608, 7612), (33072, 33084),
    )),
    StockScript(4, "SLOT_MACHINE", "planned", (
        (8, 16), (64, 68), (288, 304), (13584, 13612), (13616, 13620), (13628, 13880),
        (13888, 13900),
    )),
    StockScript(5, "ROULETTE", "planned", (
        (8, 16), (64, 68), (288, 304), (616, 620), (4996, 5000), (5024, 5028), (6092, 6096),
        (13584, 13608), (13616, 13628), (13908, 13960), (13976, 15716), (33592, 34848),
        (37300, 37304), (37880, 37884),
    )),
    StockScript(6, "OTB_SCRIPT", "runs", (
        (8, 16), (292, 304), (1560, 1564), (1636, 1640), (2832, 2836),
    )),
    StockScript(7, "ARCADE", "planned", (
        (8, 16), (292, 304), (1560, 1564), (1636, 1640), (2832, 2836),
    )),
    StockScript(8, "VENDING_MACHINE", "planned", (
        (8, 16), (64, 68), (288, 304), (1664, 1668), (13580, 13588),
    )),
    StockScript(9, "FOOD_VENDOR", "planned", (
        (8, 16), (64, 68), (288, 304), (13584, 13588), (13604, 13628),
    )),
    StockScript(11, "GYMBIKE", "planned", (
        (8, 20), (24, 28), (616, 620), (1628, 1632), (1636, 1640), (7252, 7260), (7316, 7324),
        (9648, 9652), (21380, 21400), (34848, 34936),
    )),
    StockScript(12, "GYMBENCH", "planned", (
        (8, 16), (616, 620), (1628, 1632), (1636, 1640), (7252, 7260), (7264, 7312), (7316, 7324),
        (9648, 9652), (21380, 21400), (34856, 34860), (34872, 34876), (34936, 34968),
        (34972, 34992), (35048, 35052),
    )),
    StockScript(13, "GYMTREAD", "planned", (
        (8, 16), (28, 32), (36, 40), (616, 620), (1628, 1632), (1636, 1640), (7260, 7264),
        (7268, 7272), (7312, 7364), (9648, 9652), (21380, 21400), (34856, 34860), (34992, 34996),
        (35000, 35036),
    )),
    StockScript(14, "GYMDUMB", "planned", (
        (8, 16), (616, 620), (1628, 1632), (1636, 1640), (7252, 7256), (7264, 7296), (7304, 7312),
        (7316, 7324), (9648, 9652), (21380, 21400), (34856, 34860), (34872, 34876),
        (35036, 35040), (35044, 35128),
    )),
    StockScript(15, "BASKETB", "planned", (
        (8, 16), (68, 84), (272, 276), (288, 304), (1636, 1640), (4064, 4068), (7612, 7616),
        (7684, 7688), (7700, 7716), (35128, 35304),
    )),
    StockScript(16, "VIDPOK", "planned", (
        (8, 16), (68, 84), (288, 304), (35304, 36284), (36800, 36804), (37880, 37884),
    )),
    StockScript(17, "BLACKJ", "planned", (
        (8, 16), (288, 304), (616, 620), (4996, 5000), (5024, 5028), (36284, 37304),
        (37880, 37884),
    )),
    StockScript(18, "WHEELO", "planned", (
        (8, 16), (68, 84), (288, 304), (616, 620), (4996, 5000), (5024, 5028), (36800, 36820),
        (37300, 37304), (37308, 37804), (37880, 37884),
    )),
    StockScript(21, "POOL_SCRIPT", "planned", (
        (8, 16), (288, 304), (1560, 1564), (1636, 1640), (2832, 2836), (5024, 5028),
        (37828, 37840), (37848, 37852), (37880, 37884),
    )),
    StockScript(29, "FOODBRAINS", "runs", (
        (8, 16), (2708, 2712), (4996, 5004),
    )),
    StockScript(30, "OTB_AMBIENCE", "runs", (
        (8, 16), (1636, 1640), (4996, 5004), (5036, 5040), (11524, 11528),
    )),
    StockScript(36, "SHOPKEEPER", "runs", (
        (8, 16), (2708, 2712), (4996, 5004), (5028, 5032),
    )),
    StockScript(37, "CUSTOMER_PANIC", "runs", (
        (8, 16), (4996, 5004), (5024, 5028),
    )),
    StockScript(38, "BAR_STAFF", "listed", (
        (4996, 5000), (5028, 5032), (37880, 37884), (37888, 37896),
    )),
    StockScript(39, "BOUNCER", "listed", (
        (8, 16), (4996, 5000), (37884, 37888), (38152, 38156),
    )),
    StockScript(40, "OTB_STAFF", "runs", (
        (4996, 5000), (5028, 5032), (11524, 11528),
    )),
    StockScript(43, "OTBWTCH", "runs", (
        (4996, 5000), (5024, 5028), (11524, 11528),
    )),
    StockScript(44, "OTBSLP", "runs", (
        (4996, 5000), (5024, 5028), (11524, 11528),
    )),
    StockScript(45, "OTBTILL", "runs", (
        (4996, 5000), (5024, 5028), (11524, 11528),
    )),
    StockScript(60, "AMMU", "runs", (
        (8, 16), (276, 288), (512, 516), (616, 620), (1812, 1824), (1832, 1836), (1964, 1968),
        (2172, 2176), (2180, 2184), (2372, 2376), (2388, 2392), (2712, 2724), (2744, 2768),
        (2824, 2832), (2868, 2872), (7452, 7456), (9660, 9664), (9668, 9700), (9704, 9896),
        (10060, 10064), (10176, 10184), (10256, 10308), (11016, 11032), (21096, 21100),
        (38160, 38556), (40324, 40328),
    )),
    StockScript(61, "TATTOO", "runs", (
        (8, 16), (180, 184), (276, 288), (512, 516), (616, 620), (2712, 2724), (2744, 2756),
        (2824, 2832), (9660, 9664), (9672, 9896), (9992, 10044), (10052, 10184), (10188, 10192),
        (11016, 11032), (38556, 38916), (40324, 40328),
    )),
    StockScript(62, "BARBER", "runs", (
        (8, 16), (180, 184), (276, 288), (512, 516), (616, 620), (676, 680), (1636, 1640),
        (2704, 2708), (2712, 2724), (2824, 2832), (9660, 9664), (9668, 9692), (9704, 10048),
        (10060, 10064), (10168, 10184), (10996, 11000), (11004, 11032), (38916, 39224),
        (40324, 40328),
    )),
    StockScript(63, "WARDROBE", "runs", (
        (8, 16), (180, 184), (276, 288), (512, 516), (616, 620), (9668, 9676), (9684, 9692),
        (9700, 9704), (9752, 9800), (9896, 10048), (10056, 10064), (10068, 10072), (10168, 10176),
        (10180, 10192), (10196, 10252), (39224, 39916), (40004, 40016),
    )),
    StockScript(64, "CLOTHES", "runs", (
        (8, 16), (180, 184), (276, 288), (512, 516), (616, 620), (2504, 2508), (2824, 2832),
        (5032, 5036), (9660, 9664), (9668, 10048), (10052, 10192), (10196, 10220), (11016, 11032),
        (39916, 40128), (40324, 40328),
    )),
    StockScript(65, "JUNKFUD", "runs", (
        (8, 16), (68, 84), (112, 116), (180, 184), (276, 288), (352, 356), (512, 516), (616, 620),
        (676, 680), (2688, 2692), (2696, 2704), (2708, 2744), (2824, 2832), (9660, 9664),
        (9668, 9676), (9684, 9692), (10176, 10180), (10252, 10256), (10992, 10996),
        (11004, 11032), (21140, 21144), (40128, 40328),
    )),
    StockScript(66, "CARMOD1", "planned", (
        (8, 16), (276, 288), (616, 620), (2824, 2832), (9328, 9332), (9676, 9684), (9692, 9700),
        (9704, 9896), (9992, 10040), (10056, 10064), (10176, 10184), (11016, 11020),
        (11032, 11036), (40328, 41948),
    )),
    StockScript(75, "CAMERA", "runs", (
        (8, 16), (44, 48), (60, 64), (1560, 1564), (1636, 1640), (5000, 5004), (6052, 6056),
    )),
    StockScript(77, "HOTDOG", "planned", (
        (8, 16), (64, 68), (292, 304), (13584, 13588),
    )),
)
# fmt: on

HELD_BACK: tuple[Reservation, ...] = (
    *(Reservation(o, o + 4, f"{why} (kept 0, never ours)") for o, why in ITEM_SCRIPT_SWITCHES),
    Reservation(MOD_SHOP_GATE, MOD_SHOP_GATE + 4, "stock mod-shop gate (kept 0, never ours)"),
    Reservation(*MOD_SHOP_STATE, "stock mod-shop script CARMOD1 (never ours)"),
)
"""Stock ranges entered in the build-time table, so ``check`` refuses any block of ours
placed on them; they are not ours, so ``stock_conflicts`` skips them."""

GYM_BRAINS = "stock gym brains write these (GYMBIKE, GYMTREAD)"
GYM_SHARED_OWNER = "stock gym state (the gym brains and the lifted gym missions share it)"
GYM_SHARED: tuple[tuple[int, int], ...] = ((9648, 9652), (21380, 21400))
"""Stock offsets the gym machine brains (GYMBIKE, GYMBENCH, GYMTREAD, GYMDUMB) and the
lifted fighting-style missions (GYMLS, GYMSF, GYMLV) both use, so both stay at them:
9648 is "a gym mission runs" (the brains work during a mission only while it is 1), and
21380..21400 the date of the last workout and the day's workout total. Read from the
user's script.img and main.scm; held in the base reservations under one owner."""

GYM_GUARD_DATE: tuple[int, int] = (29012, 29016)
"""Our own scratch for today's day and month, which the gym guard thread reads with
GET_CURRENT_DATE to release a workout cap the stock date check would never pass again
(``minimal._emit_gym_guard``). Ours alone: the stock "today" globals 21380 and 21384 are
left to the machine scripts. No stock streamed script uses 21412..33072. Reserved by
``brains.BrainTable.reservations`` on maps that register a gym machine."""
GYM_GUARD_DATE_OWNER = "gym guard: today's day and month (scratch)"

FOOD_RESET_OWNER = "shops: the fast-food meal count (JUNKFUD's, cleared as stock main does)"
LANGUAGE_OWNER = "the game's current language (written by our main as stock main does)"

BASE_RESERVATIONS: tuple[Reservation, ...] = (
    Reservation(8, 16, "player, player ped (stock offsets)", shared=True),
    Reservation(16, 20, GYM_BRAINS, shared=True),
    Reservation(20, 24, "handle: car generator (minimal)"),
    Reservation(24, 32, GYM_BRAINS, shared=True),
    Reservation(32, 36, "handle: blip (minimal)"),
    Reservation(36, 40, GYM_BRAINS, shared=True),
    Reservation(40, 44, "handle: pickup (pickups)"),
    Reservation(44, 48, "player group (stock offset)", shared=True),
    Reservation(_shops.G_LANGUAGE, _shops.G_LANGUAGE + 4, LANGUAGE_OWNER, shared=True),
    Reservation(1636, 1640, "mission flag (stock offset, declared by our script)", shared=True),
    Reservation(2824, 2832, "shops: loaded shop text (stock offset)", shared=True),
    *(Reservation(a, b, GYM_SHARED_OWNER, shared=True) for a, b in GYM_SHARED),
    Reservation(
        _shops.G_SHOP_CLOSED, _shops.G_SHOP_RUNNING + 4, "shops: watcher state", shared=True
    ),
    *(Reservation(g, g + 4, FOOD_RESET_OWNER, shared=True) for g in _shops.FOOD_RESET_GLOBALS),
    Reservation(_houses.G_BLOCK, _houses.G_BLOCK_END, "safe houses and save points"),
    *HELD_BACK,
)
"""Our fixed blocks, plus the stock ranges in ``HELD_BACK``."""


def check(reservations: Iterable[Reservation], space: int = GLOBAL_SPACE) -> None:
    """Raise ValueError when two reservations overlap or one leaves the space."""
    found = sorted(reservations, key=lambda r: (r.start, r.end))
    for r in found:
        if not 0 <= r.start < r.end <= space:
            raise ValueError(
                f"global reservation {r.owner} {r.start}..{r.end} is outside 0..{space}"
            )
        if r.start % 4:
            raise ValueError(
                f"global reservation {r.owner} starts at {r.start}, not a multiple of 4"
            )
    for a, b in itertools.pairwise(found):
        if a.overlaps(b):
            raise ValueError(
                f"globals {a.start}..{a.end} ({a.owner}) overlap {b.start}..{b.end} ({b.owner})"
            )


def owner_of(offset: int, reservations: Iterable[Reservation]) -> str | None:
    for r in reservations:
        if r.start <= offset < r.end:
            return r.owner
    return None


def stock_conflicts(
    reservations: Iterable[Reservation], scripts: Iterable[StockScript] = STOCK_SCRIPTS
) -> list[str]:
    """Each place where one of our own (not shared) reservations lies on a global a
    stock script uses (``HELD_BACK`` is skipped: those ranges are the stock ones)."""
    out = []
    for r in reservations:
        if r.shared or r in HELD_BACK:
            continue
        for s in scripts:
            for a, b in s.ranges:
                if r.start < b and a < r.end:
                    out.append(f"{r.owner} {r.start}..{r.end} lies on {s.name} {a}..{b}")
    return out
