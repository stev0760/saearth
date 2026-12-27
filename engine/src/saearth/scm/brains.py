"""Stock object brains: street machines, food carts and gym machines that run the
user's own stock streamed scripts (script.img) by themselves.

The stock start-up code attaches a streamed script to a model with
``ALLOCATE_STREAMED_SCRIPT_TO_OBJECT`` (0929: script, model, chance, radius, type). When
an object of that model comes within the radius of the player, the game starts the
script and hands it the object; the script then does everything itself (the vending
machine takes a dollar and gives health, the food cart makes its vendor, the gym
machines run their exercise). A model number below zero means an entry of the main
script's model name table, which our script carries over from the user's own one
(``saearth.scm.stock``), so the numbers are resolved by name at build time from the
user's files (``data/services/stock-brains.txt``, ``saearth.build.glue.brains``).

Only objects get a brain: a placed model needs an ``object.dat`` row (the game makes a
dummy of it and an object of the dummy when the player comes near), as every machine
and cart named in the table has (read from the user's object.dat).

The stock registrations, read from the user's own main.scm (main part, offsets
58677..58909; docs/research/gap-audits-2026-12-15/stock-features-verification.md
sections 2 and 4 say the same): VENDING_MACHINE on seven machine models, chance 100,
radius 6 m; FOOD_VENDOR on the three carts, radius 70 m; GYMBIKE, GYMBENCH, GYMTREAD and
GYMDUMB on the four gym machines, radius 20 m; type -1 for all of them.

The scripts share the main script's global variables. Which ones each touches was read
from the user's script.img (every instruction of each script, with the research
disassembler; nothing of it is in the repo) and is reserved below while the brain is
registered (``BrainTable.reservations``), so no block of our own can land on them. Two
of the gym scripts write the low globals 16, 24, 28 and 36 (GYMBIKE keeps a running
float in 16 and 24, GYMTREAD in 28 and 36); those four are reserved for good in
``saearth.scm.layout`` whether or not the gym brains are registered.

A gym machine script can hang after a death or an arrest (read from the user's
script.img, not tested in game; ``docs/research/script-globals.md``, "Gym machines after a
death"). GYMBENCH waits for its get-on animation (@2343..@2406) and its get-off animation
(@7056..@7120 after more than four reps, @7683..@7747 otherwise), GYMDUMB for its pick-up
(@2663..@2729) and put-down (@7154..@7221), in loops that skip the animation read while the
player is dead and leave only once the animation time passes a mark. After a death the
animation is gone (the game then reads 0.0, gta-reversed ``GetCharAnimCurrentTime``), so
the loop never ends and never returns to the script's top, where the out-of-range exit
is; the engine does not end a brain when its object goes (``~CObject`` only takes the
object off the waiting list). Even without a hang, a brain that ends by range after a
death leaves the shared "in use" flag 7320 and its counters on screen: only GYMTREAD's
start clears 7320. Stock main.scm has nothing that ends or resets them (no reference to
these globals, no TERMINATE_ALL_SCRIPTS_WITH_THIS_NAME for the gym names), so stock
behaves the same; our script adds its own guard (``GYM_MACHINES``, the ``SAEMACH``
thread in ``saearth.scm.minimal``).

The cans and bottles the vending script hands over (model table entries 172 and 124)
and the gym scripts' pedals, barbell and dumbbells are created without a model request,
in the stock script as here: stock main never requests them either (only one story
mission does, for its own use, and releases it again). The game requests a model for
an object that has none drawn when it comes into view (gta-reversed
``CRenderer::ScanSectorList_RequestModels``), so the can appears as soon as the model
is streamed in. Our script does the same as stock and adds no request.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from saearth.scm.layout import GYM_GUARD_DATE, GYM_GUARD_DATE_OWNER, GYM_SHARED, Reservation
from saearth.scm.shops import G_LANGUAGE

__all__ = [
    "GYM_DATE",
    "GYM_DAY_TOTAL",
    "GYM_IN_USE",
    "GYM_MACHINES",
    "GYM_SCRATCH",
    "OP_ALLOCATE_STREAMED_SCRIPT_TO_OBJECT",
    "STOCK_BRAIN_GLOBALS",
    "BrainTable",
    "GymMachine",
    "ObjectBrain",
]

OP_ALLOCATE_STREAMED_SCRIPT_TO_OBJECT = 0x0929

GYM_DATE = (21380, 21384, 21388, 21392)
"""The gym machines' dates, read from the user's script.img (each machine the same way,
e.g. GYMBIKE): today's day and month (21380, 21384), written by GET_CURRENT_DATE just
before the daily check (@1187), and the day and month the daily workout cap was reached
(21388, 21392), written by GET_CURRENT_DATE once the day's total passes 200.0 (@6150,
@6167). The check (@1195) lets CJ train when "21380 > 21388 or 21384 > 21392". The stock
new-game start-up (the INITIAL mission, block 1 @274876..274897) sets all four to -1;
ours does the same. The guard thread puts the cap date back to -1 when the check would
never pass again (``minimal._emit_gym_guard``)."""
GYM_DAY_TOTAL = 21396
"""The day's workout total (a float), 0.0 at a new game as in stock INITIAL (@274904)."""

GYM_IN_USE = (7320, 7324)
"""The shared "a machine is in use" stage (7320, which all four machines set) and the
treadmill's own flag (7324). The bench's and the dumbbells' use prompts wait for 7320 to
be 0, the treadmill's for 7320 and 7324 (and its own 7360); the bike's prompt tests only
its own locals (read from the user's script.img)."""


@dataclass(frozen=True)
class GymMachine:
    """What our guard clears for one stock gym machine script, read from the user's
    script.img: the values the script's own end-of-use block clears."""

    script: str
    """The name in the streamed script table (as in ``STOCK_BRAIN_GLOBALS``)."""
    thread: str
    """The name the script gives itself (SCRIPT_NAME), which
    TERMINATE_ALL_SCRIPTS_WITH_THIS_NAME takes."""
    counters: tuple[int, ...]
    """Globals of the on-screen counters it shows."""
    menu: int
    """The global that holds its weight or level menu."""
    flags: tuple[int, ...]
    """Shared stage flags its end-of-use block sets back to 0."""


GYM_MACHINES: tuple[GymMachine, ...] = (
    # GYMBIKE end of use @5524..@5745; GYMBENCH @7364..@7599 and @7925..@8086;
    # GYMTREAD @3606..@3801; GYMDUMB @7448..@7686.
    GymMachine("GYMBIKE", "GYMBIKE", (34868, 34872, 34876), 34848, (7320, 7252, 7256, 7316)),
    GymMachine("GYMBENCH", "GYMBENC", (34952, 7272), 34936, (7320, 7252, 7316)),
    GymMachine("GYMTREAD", "GYMTREA", (35000, 35004, 35012), 34992, (7320, 7324, 7316)),
    GymMachine("GYMDUMB", "GYMDUMB", (35052, 7272), 35036, (7320, 7252, 7316)),
)

GYM_SCRATCH = (16, 24, 28, 36)
"""Low globals the stock gym brains write (GYMBIKE: 16 and 24, GYMTREAD: 28 and 36);
read from the user's script.img. Reserved in ``layout.BASE_RESERVATIONS``."""

STOCK_BRAIN_GLOBALS: dict[str, tuple[tuple[int, int], ...]] = {
    # (start, end exclusive) byte ranges each stock brain script reads or writes,
    # besides the player (8), the player's ped (12) and the mission flag (1636), which
    # our script keeps at the stock offsets. Read from the user's script.img.
    "VENDING_MACHINE": ((64, 68), (288, 304), (1664, 1668), (13580, 13588)),
    "FOOD_VENDOR": ((64, 68), (288, 304), (13584, 13588), (13604, 13628)),
    "GYMBIKE": (
        (16, 20),
        (24, 28),
        (616, 620),
        (1628, 1632),
        (7252, 7260),
        (7316, 7324),
        (9648, 9652),
        (21380, 21400),
        (34848, 34936),
    ),
    "GYMBENCH": (
        (616, 620),
        (1628, 1632),
        (7252, 7260),
        (7264, 7312),
        (7316, 7324),
        (9648, 9652),
        (21380, 21400),
        (34856, 34860),
        (34872, 34876),
        (34936, 34992),
        (35048, 35052),
    ),
    "GYMTREAD": (
        (28, 32),
        (36, 40),
        (616, 620),
        (1628, 1632),
        (7260, 7264),
        (7268, 7272),
        (7312, 7364),
        (9648, 9652),
        (21380, 21400),
        (34856, 34860),
        (34992, 34996),
        (35000, 35036),
    ),
    "GYMDUMB": (
        (616, 620),
        (1628, 1632),
        (7252, 7256),
        (7264, 7296),
        (7304, 7312),
        (7316, 7324),
        (9648, 9652),
        (21380, 21400),
        (34856, 34860),
        (34872, 34876),
        (35036, 35040),
        (35044, 35128),
    ),
}

MAX_STREAMED_SCRIPTS = 82


@dataclass(frozen=True)
class ObjectBrain:
    """One registration: ``script`` (position in the streamed script table) on ``model``
    (negative: entry ``-model`` of the model name table)."""

    name: str
    """The script's name in the streamed script table (for the reservations and notes)."""
    script: int
    model: int
    chance: int = 100
    radius: float = 6.0
    kind: int = -1
    """The type argument: -1 for the machines (as stock), 1 for the casino games."""


@dataclass(frozen=True)
class BrainTable:
    brains: tuple[ObjectBrain, ...] = ()

    def validate(self, streamed_count: int, model_count: int) -> None:
        seen: set[int] = set()
        for b in self.brains:
            if not 0 <= b.script < min(streamed_count, MAX_STREAMED_SCRIPTS):
                raise ValueError(f"brain {b.name}: script {b.script} is not in the table")
            if not -model_count < b.model < 0:
                raise ValueError(f"brain {b.name}: model {b.model} is not a model table entry")
            if b.model in seen:
                raise ValueError(f"brain {b.name}: model {b.model} has two brains")
            seen.add(b.model)
            if not 0 < b.chance <= 100 or not 0.0 < b.radius <= 200.0:
                raise ValueError(f"brain {b.name}: chance {b.chance}, radius {b.radius}")

    def scripts(self) -> tuple[str, ...]:
        return tuple(sorted({b.name.upper() for b in self.brains}))

    def gym_machines(self) -> tuple[GymMachine, ...]:
        """The stock gym machine scripts this table registers, in ``GYM_MACHINES``
        order (what the guard thread clears; only their globals are reserved)."""
        names = set(self.scripts())
        return tuple(m for m in GYM_MACHINES if m.script in names)

    def reservations(self) -> list[Reservation]:
        """The globals of every registered stock script, merged (the low gym scratch
        offsets, the gym state the lifted gym missions share, ``layout.GYM_SHARED``, and
        the language, ``shops.G_LANGUAGE``, are in the base reservations already, so they
        are left out here), and, when a gym machine is registered, the guard thread's
        own date scratch (``layout.GYM_GUARD_DATE``)."""
        spans: list[tuple[int, int]] = []
        for name in self.scripts():
            spans += list(STOCK_BRAIN_GLOBALS.get(name, ()))
        out: list[Reservation] = []
        held = (*GYM_SHARED, (G_LANGUAGE, G_LANGUAGE + 4))
        for start, end in _subtract(_merge(spans), held):
            if end <= 40:
                continue
            out.append(
                Reservation(start, end, "stock object brains (vending, carts, gym)", shared=True)
            )
        if self.gym_machines():
            day, month = GYM_GUARD_DATE
            out.append(Reservation(day, month + 4, GYM_GUARD_DATE_OWNER))
        return out

    def startup_ops(self) -> Iterator[tuple[int, tuple[int | float, ...]]]:
        """(opcode, args) for the new-game start-up, in table order."""
        for b in self.brains:
            yield (
                OP_ALLOCATE_STREAMED_SCRIPT_TO_OBJECT,
                (b.script, b.model, b.chance, float(b.radius), b.kind),
            )


def _subtract(
    spans: Sequence[tuple[int, int]], held: Sequence[tuple[int, int]]
) -> list[tuple[int, int]]:
    """``spans`` without the parts that lie in ``held``."""
    out = list(spans)
    for a, b in held:
        nxt: list[tuple[int, int]] = []
        for s, e in out:
            if e <= a or b <= s:
                nxt.append((s, e))
                continue
            if s < a:
                nxt.append((s, a))
            if b < e:
                nxt.append((b, e))
        out = nxt
    return out


def _merge(spans: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return out
