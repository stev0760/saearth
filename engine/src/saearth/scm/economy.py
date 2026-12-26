"""Money without cheats in our main.scm: income pickups, the job board, the betting
watcher (docs/spikes/72-economy-and-betting.md).

All three use the stock game's own mechanisms, read from the user's own script (named
here in our words, no stock bytes):

- **Income** is the stock asset pickup (``CREATE_PROTECTION_PICKUP``, 04A6): a cash
  pickup the game fills by itself at a rate per game day (24 real minutes) while the
  player is more than 10 m away, up to a limit, and pays out when walked into
  (gta-reversed ``CPickup::Update``). The stock script makes one when an asset is
  acquired, with the limit equal to one day's pay, and prints ``ASS_LUV`` with the
  limit. It pays for territory the same way: one pickup at the player's home whose rate
  a small thread sets every 20 s from the share of gang territory held
  (``GET_TERRITORY_UNDER_CONTROL_PERCENTAGE``, 08E2; ``UPDATE_PICKUP_MONEY_PER_DAY``,
  094A, which keeps what has filled). Ours: one pickup per owned safe house (made when
  the house is bought: its owned flag in the safe-house block, ``saearth.scm.houses``),
  one for the held districts at the starter house; rates and limits by rule
  (``saearth.generate.economy``).
- **The job board**: a marker at a fixed place of the map (with its radar icon) where
  repeatable paid jobs start, one of the map's work variants chosen at random each time
  (``GENERATE_RANDOM_INT_IN_RANGE``, as the stock side jobs draw theirs). The variants
  are ordinary compiled mission blocks (``saearth.scm.storymissions``) without a start
  marker of their own, so the story launcher never offers them.
- **Betting**: the stock betting machine runs its own streamed script (OTB_SCRIPT,
  attached at start-up to model-table entry 6 as the stock script attaches it). When the
  player uses it, that script asks the main script for the betting screen by setting
  global 2832 to 4 and gives up three frames later if no mission has started; the stock
  main loop answers by launching mission block OTB. Our watcher answers the same way
  (every frame) and launches our copy of that block (``saearth.scm.lift``, job
  ``betting``).

Globals: a block of our own (``G_BLOCK``..``G_BLOCK_END``) plus the stock request global
2832 and the stock "busy" flags 1560 the betting machine reads (kept at 0). The block
sits in the largest stretch of global space (21412..33072) that none of the stock
streamed scripts touches, above the mission block, so it is clear of the shop scripts
we start and of every one we plan to start: the mod-shop script CARMOD1 keeps its state
at 40328..41948, where this block used to sit, and the gym, vending and
food-cart brains keep theirs lower down. Every offset below is ``G_BLOCK`` plus a fixed
step, so moving the block is one number. Who uses which globals: ``saearth.scm.layout``
and ``docs/research/script-globals.md``.

Nothing reads this block from a save: progress transfer (``saearth.build.continuity``)
reads the mission block, the safe-house block and the save gate only, and a build whose
script changed gets a save folder of its own (``saearth.build.glue.houses.fingerprint``
covers main.scm), so an old save is never loaded against the moved block.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from saearth.scm import houses as _houses
from saearth.scm import missions as _m
from saearth.scm.layout import Reservation

if TYPE_CHECKING:
    from saearth.scm.minimal import Arg, Assembler

__all__ = [
    "BETTING_REQUEST",
    "G_BLOCK",
    "G_BLOCK_END",
    "MAX_WORK_JOBS",
    "DistrictIncome",
    "EconomyScript",
    "HouseIncome",
    "WorkBoard",
    "WorkJob",
    "house_income_globals",
]

THREAD = "SAECASH"

G_BLOCK = 28000
"""Start of the economy block; the one number that places it (``saearth.scm.layout``)."""
G_DISTRICT_PICKUP = G_BLOCK + 0
G_DISTRICT_RATE = G_BLOCK + 4
G_TERRITORY = G_BLOCK + 8
G_WORK_DRAW = G_BLOCK + 12
G_WORK_BLIP = G_BLOCK + 16
G_WORK_DONE = G_BLOCK + 20
"""Jobs started from the board in this game."""
G_TICKS = G_BLOCK + 24
"""Half-second ticks, for the 20 s territory check."""
G_WORK_AWAY = G_BLOCK + 28
"""1 once the player has left the board after a job (a job starts only then)."""
G_WORK_HELP = G_BLOCK + 32
"""1 once the board's help box was shown in this game."""
G_PREVIOUS_JOB = G_BLOCK + 36
G_HOUSES = G_BLOCK + 40
HOUSE_STRIDE = 8
G_BLOCK_END = G_HOUSES + HOUSE_STRIDE * _houses.MAX_HOUSES  # 28552
MAX_WORK_JOBS = 32

BETTING_REQUEST = 2832
"""Stock global the betting machine's script writes 4 into to ask for the screen."""
BETTING_REQUEST_VALUE = 4
STOCK_BUSY_FLAGS = 1560
"""Stock bit flags the betting machine tests (bit 1: busy); never set on our maps."""
BETTING_SCRIPT = 6
"""OTB_SCRIPT in the stock streamed-script table (checked by the shop table's expect)."""
BETTING_MODEL = -6
"""Model-table entry 6, OTB_MACHINE (the stock model table, carried by our script)."""
BETTING_BRAINS = ((43, "OTBWTCH"), (44, "OTBSLP"), (45, "OTBTILL"))
"""The ambient betting customers' attractor scripts, registered as stock does."""
BRAIN_CHANCE = 100
BRAIN_RADIUS = 4.0

TERRITORY_EVERY_TICKS = 40
TICK_MS = 500
TIMER = 32
"""TIMERA: the thread's own millisecond timer (local 32 of a main-part thread)."""
ASSET_TEXT = "ASS_LUV"
"""Stock text: the property now earns money up to the amount shown, collect it."""
ASSET_TEXT_MS = 6000
WORK_HELP = "SAEWORK"
WORK_TEXT = {WORK_HELP: "Odd jobs: step into the marker for paid work. There is always more."}
WORK_LEAVE_M = 6.0

OP_WAIT = 0x0001
OP_GOTO = 0x0002
OP_SET_VAR_INT = 0x0004
OP_SET_LVAR_INT = 0x0006
OP_IS_INT_LVAR_GREATER_THAN_NUMBER = 0x0019
OP_SET_VAR_INT_TO_VAR_INT = 0x0084
OP_ADD_VAL_TO_INT_VAR = 0x0008
OP_MULT_INT_VAR_BY_VAL = 0x0010
OP_DIV_INT_VAR_BY_VAL = 0x0014
OP_IS_INT_VAR_GREATER_THAN_NUMBER = 0x0018
OP_IS_INT_VAR_EQUAL_TO_NUMBER = 0x0038
OP_GOTO_IF_FALSE = 0x004D
OP_PRINT_BIG = 0x00BA
OP_IF = 0x00D6
OP_IS_CHAR_IN_ANY_CAR = 0x00DF
OP_LOCATE_CHAR_ANY_MEANS_2D = 0x00EC
OP_LOCATE_CHAR_ON_FOOT_3D = 0x00FF
OP_CHANGE_BLIP_DISPLAY = 0x018B
OP_PRINT_WITH_NUMBER_NOW = 0x01E5
OP_GENERATE_RANDOM_INT_IN_RANGE = 0x0209
OP_IS_PLAYER_PLAYING = 0x0256
OP_SCRIPT_NAME = 0x03A4
OP_PRINT_HELP = 0x03E5
OP_LOAD_AND_LAUNCH_MISSION_INTERNAL = 0x0417
OP_CREATE_PROTECTION_PICKUP = 0x04A6
OP_ADD_SHORT_RANGE_SPRITE_BLIP_FOR_CONTACT_POINT = 0x0570
OP_REGISTER_ATTRACTOR_SCRIPT_BRAIN_FOR_CODE_USE = 0x0884
OP_GET_TERRITORY_UNDER_CONTROL_PERCENTAGE = 0x08E2
OP_IS_HELP_MESSAGE_BEING_DISPLAYED = 0x08FE
OP_ALLOCATE_STREAMED_SCRIPT_TO_OBJECT = 0x0929
OP_UPDATE_PICKUP_MONEY_PER_DAY = 0x094A
OP_IS_MINIGAME_IN_PROGRESS = 0x09BE
OP_GET_CURRENT_LANGUAGE = 0x09FB
NOT = 0x8000
BLIP_ONLY = 2
TITLE_MS = 6000
TITLE_STYLE = 5


def house_income_globals(index: int) -> tuple[int, int]:
    """(pickup, made) global offsets of house ``index``'s income pickup."""
    base = G_HOUSES + HOUSE_STRIDE * index
    return base, base + 4


@dataclass(frozen=True)
class HouseIncome:
    index: int
    """The house's index in the house script (its owned flag: ``house_globals``)."""
    at: tuple[float, float, float]
    """Where the cash pickup stands (the house's for-sale spot, free once bought)."""
    per_day: int
    limit: int


@dataclass(frozen=True)
class DistrictIncome:
    at: tuple[float, float, float]
    full_per_day: int
    """The rate with all of the gang territory held; the game's rate is this times the
    share held, set every 20 s."""
    limit: int


@dataclass(frozen=True)
class WorkJob:
    number: int
    """Registry number of the compiled variant (a block without a start marker)."""
    title_key: str


@dataclass(frozen=True)
class WorkBoard:
    at: tuple[float, float, float]
    jobs: tuple[WorkJob, ...]
    sprite: int = 0
    radius: float = 1.5


@dataclass(frozen=True)
class EconomyScript:
    houses: tuple[HouseIncome, ...] = ()
    district: DistrictIncome | None = None
    work: WorkBoard | None = None
    betting_number: int | None = None
    """Registry number of the lifted betting block, or None (no betting)."""
    betting_slot: int | None = None
    """Global the lifted block reads the language from (its stock 616)."""
    notes: tuple[str, ...] = field(default=(), compare=False)

    @property
    def needs_thread(self) -> bool:
        return bool(self.houses or self.district or self.work or self.betting_number)

    def reservations(self) -> list[Reservation]:
        out = [Reservation(G_BLOCK, G_BLOCK_END, "economy: income pickups and the job board")]
        if self.betting_number is not None:
            out += [
                Reservation(
                    STOCK_BUSY_FLAGS, STOCK_BUSY_FLAGS + 4, "betting: stock busy flags", shared=True
                ),
                Reservation(
                    BETTING_REQUEST, BETTING_REQUEST + 4, "betting: stock request", shared=True
                ),
            ]
        return out

    def text(self) -> dict[str, str]:
        return dict(WORK_TEXT) if self.work is not None else {}

    def validate(self) -> None:
        idx = [h.index for h in self.houses]
        if len(set(idx)) != len(idx) or not all(0 <= i < _houses.MAX_HOUSES for i in idx):
            raise ValueError("income houses must be distinct house indexes")
        for h in self.houses:
            if not 0 < h.per_day <= 65_535 or not h.per_day <= h.limit <= 99_999_999:
                raise ValueError(f"house {h.index}: income {h.per_day} a day, limit {h.limit}")
        if self.district is not None and not 0 <= self.district.full_per_day <= 65_535:
            raise ValueError("district income is a 16-bit number a day")
        if self.work is not None:
            if not 1 <= len(self.work.jobs) <= MAX_WORK_JOBS:
                raise ValueError(f"the job board takes 1 to {MAX_WORK_JOBS} jobs")
            for j in self.work.jobs:
                if not _m.FIRST_OWN_MISSION <= j.number < 128:
                    raise ValueError(f"work job number {j.number} is not an own mission number")
        if (self.betting_number is None) != (self.betting_slot is None):
            raise ValueError("betting needs both its registry number and its language slot")

    # ---- start-up ---------------------------------------------------------------------

    def startup_ops(self) -> Iterator[tuple[int, tuple[object, ...]]]:
        """(opcode, args) for the new-game start-up; ``("G", offset)`` marks a global."""
        yield OP_SET_VAR_INT, (("G", G_TICKS), 0)
        yield OP_SET_VAR_INT, (("G", G_WORK_AWAY), 1)
        yield OP_SET_VAR_INT, (("G", G_WORK_HELP), 0)
        yield OP_SET_VAR_INT, (("G", G_PREVIOUS_JOB), -1)
        for h in self.houses:
            _, made = house_income_globals(h.index)
            yield OP_SET_VAR_INT, (("G", made), 0)
        if self.district is not None:
            yield OP_SET_VAR_INT, (("G", G_DISTRICT_RATE), 0)
            yield (
                OP_CREATE_PROTECTION_PICKUP,
                (
                    *map(float, self.district.at),
                    int(self.district.limit),
                    0,
                    ("G", G_DISTRICT_PICKUP),
                ),
            )
        if self.work is not None:
            yield (
                OP_ADD_SHORT_RANGE_SPRITE_BLIP_FOR_CONTACT_POINT,
                (*map(float, self.work.at), int(self.work.sprite), ("G", G_WORK_BLIP)),
            )
            yield OP_CHANGE_BLIP_DISPLAY, (("G", G_WORK_BLIP), BLIP_ONLY)
        if self.betting_number is not None:
            yield OP_SET_VAR_INT, (("G", BETTING_REQUEST), -1)
            yield OP_SET_VAR_INT, (("G", STOCK_BUSY_FLAGS), 0)
            yield (
                OP_ALLOCATE_STREAMED_SCRIPT_TO_OBJECT,
                (BETTING_SCRIPT, BETTING_MODEL, BRAIN_CHANCE, BRAIN_RADIUS, -1),
            )
            for script, name in BETTING_BRAINS:
                yield OP_REGISTER_ATTRACTOR_SCRIPT_BRAIN_FOR_CODE_USE, (script, name)

    # ---- the thread ------------------------------------------------------------------

    def emit_thread(self, asm: Assembler, index_of: Callable[[int], int]) -> None:
        """The thread (label ``ec_start``). ``index_of`` gives the mission-table index of
        a registry number. Every frame: the betting request; every half second: income
        pickups for houses bought since, the territory rate every 20 s, the job board."""
        from saearth.scm.minimal import Global, Label, Local

        def g(off: int) -> Arg:
            return Global(off)

        def if_(conds: list[tuple[int, tuple[Arg, ...]]], false: str, any_of: bool = False) -> None:
            n = len(conds)
            asm.op(OP_IF, 0 if n == 1 else (20 if any_of else 0) + n - 1)
            for op, args in conds:
                asm.op(op, *args)
            asm.op(OP_GOTO_IF_FALSE, Label(false))

        player, flag = g(8), g(_m.MISSION_FLAG)
        asm.label("ec_start")
        asm.op(OP_SCRIPT_NAME, THREAD)
        asm.label("ec_loop")
        asm.op(OP_WAIT, 0)
        if self.betting_number is not None:
            # The betting machine's request: answered within the frame it waits for.
            assert self.betting_slot is not None
            if_(
                [(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (g(BETTING_REQUEST), BETTING_REQUEST_VALUE))],
                "ec_nobet",
            )
            if_([(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (flag, 0))], "ec_betdone")
            asm.op(OP_SET_VAR_INT, flag, 1)
            asm.op(OP_GET_CURRENT_LANGUAGE, g(self.betting_slot))
            self._launch(asm, self.betting_number, index_of)
            asm.label("ec_betdone")
            asm.op(OP_SET_VAR_INT, g(BETTING_REQUEST), -1)
            asm.label("ec_nobet")
        # The slower checks every half second, on the thread's own timer.
        if_([(OP_IS_INT_LVAR_GREATER_THAN_NUMBER, (Local(TIMER), TICK_MS))], "ec_loop")
        asm.op(OP_SET_LVAR_INT, Local(TIMER), 0)
        if_([(OP_IS_PLAYER_PLAYING, (player,))], "ec_loop")
        for h in self.houses:
            pick, made = house_income_globals(h.index)
            owned = _houses.house_globals(h.index)[2]
            skip = f"ec_h{h.index}"
            if_(
                [
                    (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (g(owned), 1)),
                    (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (g(made), 0)),
                ],
                skip,
            )
            asm.op(
                OP_CREATE_PROTECTION_PICKUP,
                *map(float, h.at),
                int(h.limit),
                int(h.per_day),
                g(pick),
            )
            asm.op(OP_SET_VAR_INT, g(made), 1)
            asm.op(OP_PRINT_WITH_NUMBER_NOW, ASSET_TEXT, int(h.limit), ASSET_TEXT_MS, 1)
            asm.label(skip)
        if self.district is not None:
            self._territory(asm, g, if_)
        if self.work is not None:
            self._board(asm, g, if_, index_of)
        asm.op(OP_GOTO, Label("ec_loop"))

    @staticmethod
    def _launch(asm: Assembler, number: int, index_of: Callable[[int], int]) -> None:
        from saearth.scm.minimal import Global

        asm.op(OP_SET_VAR_INT, Global(_m.G_CURRENT), number)
        asm.op(OP_SET_VAR_INT, Global(_m.G_LAST), number)
        asm.op(OP_ADD_VAL_TO_INT_VAR, Global(_m.G_LAUNCHES), 1)
        asm.op(OP_LOAD_AND_LAUNCH_MISSION_INTERNAL, index_of(number))

    def _territory(self, asm: Assembler, g: Callable[[int], Arg], if_: Callable[..., None]) -> None:
        """Every 20 s: the district pickup's rate from the share of territory held, as the
        stock thread sets the home pickup's (it keeps the money already in it)."""
        assert self.district is not None
        asm.op(OP_ADD_VAL_TO_INT_VAR, g(G_TICKS), 1)
        if_([(OP_IS_INT_VAR_GREATER_THAN_NUMBER, (g(G_TICKS), TERRITORY_EVERY_TICKS))], "ec_terr")
        asm.op(OP_SET_VAR_INT, g(G_TICKS), 0)
        asm.op(OP_GET_TERRITORY_UNDER_CONTROL_PERCENTAGE, g(G_TERRITORY))
        asm.op(OP_SET_VAR_INT_TO_VAR_INT, g(G_DISTRICT_RATE), g(G_TERRITORY))
        asm.op(OP_MULT_INT_VAR_BY_VAL, g(G_DISTRICT_RATE), int(self.district.full_per_day))
        asm.op(OP_DIV_INT_VAR_BY_VAL, g(G_DISTRICT_RATE), 100)
        asm.op(OP_UPDATE_PICKUP_MONEY_PER_DAY, g(G_DISTRICT_PICKUP), g(G_DISTRICT_RATE))
        asm.label("ec_terr")

    def _board(
        self,
        asm: Assembler,
        g: Callable[[int], Arg],
        if_: Callable[..., None],
        index_of: Callable[[int], int],
    ) -> None:
        """The job board: on foot in its marker, no mission running, not in a
        minigame, and away from it since the last job: one variant at random."""
        assert self.work is not None
        from saearth.scm.minimal import Label

        w = self.work
        x, y, z = (float(v) for v in w.at)
        actor, flag = g(12), g(_m.MISSION_FLAG)
        if_([(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (flag, 0))], "ec_wend")
        if_([(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (g(G_WORK_AWAY), 0))], "ec_wnear")
        if_(
            [(NOT | OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, x, y, WORK_LEAVE_M, WORK_LEAVE_M, 0))],
            "ec_wend",
        )
        asm.op(OP_SET_VAR_INT, g(G_WORK_AWAY), 1)
        asm.op(OP_GOTO, Label("ec_wend"))
        asm.label("ec_wnear")
        if_([(NOT | OP_IS_CHAR_IN_ANY_CAR, (actor,))], "ec_wend")
        if_([(NOT | OP_IS_MINIGAME_IN_PROGRESS, ())], "ec_wend")
        r = float(w.radius)
        if_([(OP_LOCATE_CHAR_ON_FOOT_3D, (actor, x, y, z, r, r, 2.0, 1))], "ec_whelp")
        asm.op(OP_SET_VAR_INT, g(G_WORK_AWAY), 0)
        asm.op(OP_GENERATE_RANDOM_INT_IN_RANGE, 0, len(w.jobs), g(G_WORK_DRAW))
        if len(w.jobs) > 1:
            # Move a repeated draw to the next variant without a retry loop.
            from saearth.scm.minimal import OP_IS_INT_VAR_EQUAL_TO_INT_VAR

            if_(
                [(OP_IS_INT_VAR_EQUAL_TO_INT_VAR, (g(G_WORK_DRAW), g(G_PREVIOUS_JOB)))], "ec_picked"
            )
            asm.op(OP_ADD_VAL_TO_INT_VAR, g(G_WORK_DRAW), 1)
            if_([(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (g(G_WORK_DRAW), len(w.jobs)))], "ec_picked")
            asm.op(OP_SET_VAR_INT, g(G_WORK_DRAW), 0)
            asm.label("ec_picked")
            asm.op(OP_SET_VAR_INT_TO_VAR_INT, g(G_PREVIOUS_JOB), g(G_WORK_DRAW))
        for k, j in enumerate(w.jobs):
            nxt = f"ec_wj{k}"
            if_([(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (g(G_WORK_DRAW), k))], nxt)
            asm.op(OP_PRINT_BIG, j.title_key, TITLE_MS, TITLE_STYLE)
            # On a mission before the frame we wait, so no other launcher starts one in it.
            asm.op(OP_SET_VAR_INT, flag, 1)
            asm.op(OP_WAIT, 0)
            self._launch(asm, j.number, index_of)
            asm.op(OP_GOTO, Label("ec_wend"))
            asm.label(nxt)
        asm.op(OP_GOTO, Label("ec_wend"))
        asm.label("ec_whelp")
        # Near the board: say once what it is (the help box goes by itself).
        if_(
            [
                (OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, x, y, 12.0, 12.0, 0)),
                (NOT | OP_IS_HELP_MESSAGE_BEING_DISPLAYED, ()),
                (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (g(G_WORK_HELP), 0)),
            ],
            "ec_wend",
        )
        asm.op(OP_PRINT_HELP, WORK_HELP)
        asm.op(OP_SET_VAR_INT, g(G_WORK_HELP), 1)
        asm.label("ec_wend")
