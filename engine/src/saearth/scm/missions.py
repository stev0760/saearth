"""Mission groundwork of our main.scm: the mission flag, the mission table, the job
launcher, our own text, and the state block the runtime plugin can read
(docs/spikes/56-mission-groundwork-and-firefighter.md).

How the stock game runs a mission (read from the user's own script and gta-reversed,
described in our words):

- The main script names one global as the **mission flag** (``DECLARE_MISSION_FLAG``,
  0180). The game treats the player as "on a mission" exactly while that global holds 1
  (``CTheScripts::IsPlayerOnAMission``): the for-sale and other non-mission pickups
  refuse, gang wars and the pedestrian groups change, contact blips hide, and the
  game's death and arrest handling of missions (below) only runs then. Without the
  declaration the game never sees a mission at all.
- A mission is a **block** at the end of main.scm, listed in the mission table, and is
  started by ``LOAD_AND_LAUNCH_MISSION_INTERNAL n`` (0417): the game reads up to 69,000
  bytes from the block's file offset into its mission buffer and starts them as a
  thread marked "uses mission cleanup". Only one mission runs at a time. Jumps inside a
  block are negative (relative to its start), so a block runs wherever it sits.
- Every stock mission block has the same shape: ``GOSUB body``, ``GOSUB cleanup``,
  ``TERMINATE_THIS_SCRIPT``. The body sets the flag to 1 first; the cleanup removes
  what the mission made, sets the flag to 0 and calls ``MISSION_HAS_FINISHED`` (00D8).
  When the player is wasted or busted while the flag is 1, the game clears the flag and
  unwinds the mission thread's GOSUB stack to its bottom (``DoDeathArrestCheck``), so
  the thread continues straight into the cleanup GOSUB. That is why a mission must be a
  block in that shape and launched through 0417: a plain ``START_NEW_SCRIPT`` thread
  gets no death or arrest cleanup.
- Side jobs start from a trigger thread in the main part (stock ``R3``): in the job's
  vehicle, with the flag 0, not in a minigame, the player playing, it shows a help text
  once per ride, and when the sub-mission button (19, or 14 in controller mode 3) is
  pressed and released it prints the job's title big and launches the block.

What this module writes:

- at a new game: the flag declared at the stock offset 1636 (``saearth.scm.layout``)
  and cleared, the layout mark and version, "no mission running", the stat 181 copy
  the jobs read, and each job slot's registry number;
- the launcher thread ``SAEJOBS`` (our own code in the stock trigger's shape), one
  vehicle trigger per job;
- ``SAEGYM``, our own copy of the stock ``GYM`` thread, on maps with lifted missions
  that start in an interior room (the gyms' fighting styles, ``saearth.scm.gyms``);
- ``SAEBKON``, our own copy of the small stock thread a job starts after it ends (wait
  5 s, show the stats update), so a lifted block's call into the main part has a target;
- the mission table entries and the blocks after the main part (``saearth.scm.minimal``);
- our own text entries (``fxt_entries``), shipped as an FXT file beside the zone names.

State block (byte offsets of global variables, all 32-bit unless marked; the plugin and
later co-op code read them; ``LAYOUT_VERSION`` changes when this table does):

    24000  layout mark "SAEM" (0x4D454153)
    24004  layout version
    24008  registry number of the running mission or job, -1 none
    24012  registry number of the last one started, -1 none
    24016  missions and jobs started in this game
    24020  controller mode (written by the launcher; stock g:52 in lifted jobs)
    24024  stat 181 copy (stock g:100 in lifted jobs)
    24028  game-timer scratch (stock g:64 in lifted jobs)
    24032  x, y, z scratch, 3 floats (stock g:292..300 in lifted jobs)
    24044  game time the last job ended (stock g:736 in lifted jobs)
    24048  help shown during this ride (launcher)
    24052  our own missions' on-screen timer
    24056  our own missions' on-screen counters, 4
    24072  shared job scratch (stock g:192, 224, 276..288 in lifted jobs), 6 values
    24096  job slots, 128 bytes each, slot = registry number - 1:
             +0  registry number    +4  times started    +8..+15 reserved
             +16 the job's own state, its stock globals moved here in a fixed order
             (``saearth.scm.lift.JOBS``); the three gym missions (registry 6 to
             8) share the state of slot 6, and ``SAEGYM`` reads the player's area
             into the word after it (``saearth.scm.gyms``)
    26144  launcher vehicle scratch (stock g:252)
    26148  reserved to 26176
    26176  our own missions' "passed" flags, one per registry number 64..127
    26432  our own missions' start blip handles, one per registry number
    26688  our own missions' start blip shown flags, one per registry number

    26944  our own missions' contact ped handles, one per registry number (0: none)
    27200  the opening's help box stage (0 to 4; docs/spikes/68)

Layout version 4 added the contact peds and the opening (26944 to 27204).
Layout version 3 added the start blips (26432 to 26944).
    1636   the mission flag (stock offset)

Layout version 2 (spike 56, second part) added the shared scratch at 24072 and the
launcher scratch at 26144; every version 1 offset is unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from saearth.scm.layout import Reservation

if TYPE_CHECKING:
    from saearth.scm.minimal import Arg, Assembler

__all__ = [
    "G_BLOCK",
    "G_BLOCK_END",
    "G_CURRENT",
    "G_LAUNCHES",
    "JOB_NUMBERS",
    "LAYOUT_MAGIC",
    "LAYOUT_VERSION",
    "MISSION_FLAG",
    "OUR_TEXT",
    "MissionEntry",
    "MissionScript",
    "VehicleTrigger",
    "job_slot",
]

MISSION_FLAG = 1636
"""The stock offset of the mission flag (``saearth.scm.layout``)."""

G_BLOCK = 24000
G_MAGIC = 24000
G_VERSION = 24004
G_CURRENT = 24008
G_LAST = 24012
G_LAUNCHES = 24016
G_CONTROLLER_MODE = 24020
G_CITIES = 24024
G_TIMER_SCRATCH = 24028
G_COORD_SCRATCH = 24032
G_LAST_JOB_END = 24044
G_HELP_SHOWN = 24048
G_ONSCREEN_TIMER = 24052
G_ONSCREEN_COUNTERS = 24056
MAX_COUNTERS = 4
G_SLOTS = 24096
SLOT_SIZE = 128
SLOT_STATE = 16
"""Offset of a job's own state inside its slot."""
MAX_SLOTS = 16
G_SHARED_SCRATCH = 24072
G_VEHICLE = G_SLOTS + SLOT_SIZE * MAX_SLOTS  # 26144
G_PASSED = G_VEHICLE + 32  # 26176: our own missions' "passed" flags, one per number 64..127
FIRST_OWN_MISSION = 64
MAX_OWN_MISSIONS = 64
G_OWN_BLIPS = G_PASSED + 4 * MAX_OWN_MISSIONS  # 26432
G_OWN_BLIP_ON = G_OWN_BLIPS + 4 * MAX_OWN_MISSIONS  # 26688
G_CONTACT_PEDS = G_OWN_BLIP_ON + 4 * MAX_OWN_MISSIONS  # 26944
G_OPENING = G_CONTACT_PEDS + 4 * MAX_OWN_MISSIONS  # 27200
G_BLOCK_END = G_OPENING + 4  # 27204
CONTACT_NEAR_M = 120.0
"""A contact stands at the start once the player is this close (and the mission is
available), and goes when the player is ``CONTACT_FAR_M`` away."""
CONTACT_FAR_M = 160.0
PED_TYPE_CIVMALE = 4
OPENING_FIRST_MS = 5000
OPENING_GAP_MS = 25000
OPENING_SHOW_MS = 14000
"""How long each of the opening's help boxes stays up: long enough to read 200
characters. A plain help box goes after a few seconds whatever its length."""
OPENING_QUIET_MS = 8000
"""An opening help box waits until no mission has run for this long: the stock
"MISSION PASSED!" and "MISSION FAILED!" stay up 5 s (``story_passed``) after the flag
goes back to 0 (seen in game: the boxes over pass and fail screens, night2)."""
THREAD_OPENING = "SAEOPEN"
MISSION_BLIP_SPRITE = 0
"""The start blip of our own missions: a contact-point blip, by default with the plain
sprite (each mission gives its own icon, ``PlaceTrigger.sprite``). The
radar hides contact points while any mission runs (gta-reversed ``CRadar``), as stock
mission starts disappear on a job; the launcher takes it away once the mission is
passed and puts it up when the missions it waits for are passed."""
LAYOUT_MAGIC = 0x4D45_4153  # "SAEM" in memory order
LAYOUT_VERSION = 4

JOB_NUMBERS: dict[str, int] = {
    "firefighter": 1,
    "vigilante": 2,
    "paramedic": 3,
    "taxi": 4,
    "betting": 5,  # the stock horse-race betting (docs/spikes/72, saearth.scm.economy)
    # the stock gyms' fighting-style missions (saearth.scm.gyms); their shared state
    # lives in the slot of gym_ls whichever of the three a map carries
    "gym_ls": 6,
    "gym_sf": 7,
    "gym_lv": 8,
}
"""Stable registry numbers of the side jobs (never reuse or renumber one: the plugin,
saves and later co-op code know a job by it). Our own generated missions will take
numbers from 64 up, by stable mission id."""

THREAD_LAUNCHER = "SAEJOBS"
THREAD_BACKON = "SAEBKON"
THREAD_ROOMS = "SAEGYM"
"""Our copy of the stock ``GYM`` thread: missions that start in an interior room."""
LAUNCHER_WAIT_MS = 70
"""The stock trigger thread's wait."""
MARKER_LEAVE_M = 3.0
"""After a mission ends (passed or failed) or a respawn (wasted, busted), no start
marker launches until the player has been off every start marker by its radius plus
this (night3 validation C1, W2: a delivery onto the contact's own marker started his next
mission over the pass screen; a bust respawn on a marker restarted the mission)."""
MARKER_QUIET_MS = 6000
"""...and not until this long after the mission flag went back to 0 or the player was
playing again: the stock "MISSION PASSED!" stays up 5 s (``story_passed``)."""
BUTTON_SUBMISSION = 19
BUTTON_SUBMISSION_MODE3 = 14
CONTROLLER_MODE_ALT = 3
TITLE_MS = 6000
TITLE_STYLE = 5
"""Side jobs print their title in this style, as the stock job trigger does."""
STORY_TITLE_STYLE = 2
"""Our own missions print their title at the bottom right, the style every stock story
mission's title uses (131 of the user's own main.scm title prints, docs/spikes/73)."""
STOCK_PASSED = "M_PASS"
"""The stock "MISSION PASSED!" with the reward under it (the user's own GXT; read,
never written)."""
STOCK_PASSED_PLAIN = "M_PASSD"
STOCK_FAILED = "M_FAIL"
STOCK_TIME = "BB_19"
"""The stock "Time" of the MAIN text table (the user's own GXT; read, never written):
the label every mission clock shows, as stock timers carry a short label of their own
("Time", "TIME", "TIME LEFT"; 65 uses of DISPLAY_ONSCREEN_TIMER_WITH_STRING, read
2026-12-27). MAIN is always loaded and translated, so it reads right in every language."""

# Our own text (key: text). Keys start with "SAE" and are checked against the user's
# own GXT at build time, because an FXT entry would override a stock key of the same
# name. FXT text carries no formatting codes.
TEXT_FIRE_HELP = "SAEFHLP"
TEXT_COP_HELP = "SAEVHLP"
TEXT_MEDIC_HELP = "SAEPHLP"
TEXT_TAXI_HELP = "SAETHLP"
TEXT_NO_SAVE = "SAENOSV"
TEXT_PASSED = "SAEPASS"
TEXT_FAILED = "SAEFAIL"
TEXT_SHOP_BUY = "SAESHP1"
TEXT_SHOP_OUT = "SAESHP2"
OUR_TEXT: dict[str, str] = {
    TEXT_FIRE_HELP: "Fire truck: press the sub-mission key to start or stop firefighter jobs.",
    TEXT_COP_HELP: "Police vehicle: press the sub-mission key to start or stop vigilante jobs.",
    TEXT_MEDIC_HELP: "Ambulance: press the sub-mission key to start or stop paramedic jobs.",
    TEXT_TAXI_HELP: "Taxi: press the sub-mission key to start or stop taxi fares.",
    TEXT_NO_SAVE: "No saving in the middle of a job.",
    TEXT_PASSED: "JOB DONE",
    TEXT_FAILED: "JOB FAILED",
    TEXT_SHOP_BUY: "Step up to the counter and spend some cash.",
    TEXT_SHOP_OUT: "Looking fresh. Head back outside.",
}

# Commands (Sanny Builder library names).
OP_WAIT = 0x0001
OP_GOTO = 0x0002
OP_SET_VAR_INT = 0x0004
OP_ADD_VAL_TO_INT_VAR = 0x0008
OP_IS_INT_VAR_EQUAL_TO_NUMBER = 0x0038
OP_GOTO_IF_FALSE = 0x004D
OP_TERMINATE_THIS_SCRIPT = 0x004E
OP_GOSUB = 0x0050
OP_RETURN = 0x0051
OP_PRINT_BIG = 0x00BA
OP_HAS_DEATHARREST_BEEN_EXECUTED = 0x0112
OP_PRINT_WITH_NUMBER_BIG = 0x01E3
OP_IF = 0x00D6
OP_MISSION_HAS_FINISHED = 0x00D8
OP_IS_CHAR_IN_MODEL = 0x00DD
OP_IS_CHAR_IN_ANY_CAR = 0x00DF
OP_IS_BUTTON_PRESSED = 0x00E1
OP_ADD_SCORE = 0x0109
OP_CLEAR_ONSCREEN_TIMER = 0x014F
OP_CLEAR_ONSCREEN_COUNTER = 0x0151
OP_REMOVE_BLIP = 0x0164
OP_DECLARE_MISSION_FLAG = 0x0180
OP_ADD_BLIP_FOR_CAR = 0x0186
OP_ADD_BLIP_FOR_COORD = 0x018A
OP_CHANGE_BLIP_DISPLAY = 0x018B
OP_IS_PLAYER_PLAYING = 0x0256
OP_SET_LVAR_INT = 0x0006
OP_IS_INT_LVAR_GREATER_THAN_NUMBER = 0x0019
OP_IS_INT_LVAR_EQUAL_TO_NUMBER = 0x0039
OP_GET_CONTROLLER_MODE = 0x0293
OP_PLAY_MISSION_PASSED_TUNE = 0x0394
OP_SCRIPT_NAME = 0x03A4
OP_DISPLAY_ONSCREEN_TIMER_WITH_STRING = 0x03C3
OP_CLEAR_THIS_PRINT = 0x03D5
OP_PRINT_HELP = 0x03E5
OP_CLEAR_HELP = 0x03E6
OP_PRINT_HELP_FOREVER = 0x0512
OP_LOAD_AND_LAUNCH_MISSION_INTERNAL = 0x0417
OP_DISPLAY_NTH_ONSCREEN_COUNTER_WITH_STRING = 0x04F7
OP_GET_INT_STAT = 0x0652
OP_SHOW_UPDATE_STATS = 0x08F8
OP_IS_HELP_MESSAGE_BEING_DISPLAYED = 0x08FE
OP_IS_MINIGAME_IN_PROGRESS = 0x09BE
OP_IS_CHAR_IN_ANY_POLICE_VEHICLE = 0x056C
OP_IS_CHAR_IN_TAXI = 0x0602
OP_IS_PLAYER_IN_SHORTCUT_TAXI = 0x0596
OP_STORE_CAR_CHAR_IS_IN_NO_SAVE = 0x03C0
OP_IS_CAR_IN_WATER = 0x02BF
OP_SET_PROGRESS_TOTAL = 0x030D
OP_PLAYER_MADE_PROGRESS = 0x030C
OP_LOCATE_CHAR_IN_CAR_3D = 0x0100
OP_LOCATE_CHAR_ANY_MEANS_3D = 0x00FE
OP_LOCATE_CHAR_ON_FOOT_3D = 0x00FF
OP_CAN_PLAYER_START_MISSION = 0x03EE
OP_GET_CHAR_AREA_VISIBLE = 0x09E8
OP_ADD_SPRITE_BLIP_FOR_CONTACT_POINT = 0x02A7
OP_IS_INT_VAR_GREATER_THAN_NUMBER = 0x0018
OP_IS_NUMBER_GREATER_THAN_INT_VAR = 0x001A
OP_SUB_VAL_FROM_INT_VAR = 0x000C
OP_FREEZE_ONSCREEN_TIMER = 0x0396
OP_IS_CHAR_DEAD = 0x0118
OP_IS_CAR_DEAD = 0x0119
OP_LOCATE_CHAR_ANY_MEANS_2D = 0x00EC
OP_DOES_CHAR_EXIST = 0x056D
OP_REQUEST_MODEL = 0x0247
OP_HAS_MODEL_LOADED = 0x0248
OP_MARK_MODEL_AS_NO_LONGER_NEEDED = 0x0249
OP_CREATE_CHAR = 0x009A
OP_SET_CHAR_HEADING = 0x0173
OP_SET_CHAR_STAY_IN_SAME_PLACE = 0x0350
OP_DELETE_CHAR = 0x009B
OP_REMOVE_CHAR_ELEGANTLY = 0x034F
NOT = 0x8000

STAT_CITY_UNLOCKED = 181
MISSION_BLOCK_LIMIT = 69_000
"""Bytes the game reads into its mission buffer (gta-reversed ``MISSION_SCRIPT_SIZE``)."""
MAX_MISSION_LOCALS = 1024
"""Locals of the game's mission local storage (gta-reversed
``LocalVariablesForCurrentMission``)."""
BACKON_WAIT_MS = 5000


def passed_global(number: int) -> int:
    """Byte offset of the "passed" flag of our own mission ``number`` (64..127)."""
    if not FIRST_OWN_MISSION <= number < FIRST_OWN_MISSION + MAX_OWN_MISSIONS:
        raise ValueError(f"mission number {number} is not {FIRST_OWN_MISSION}..127")
    return G_PASSED + 4 * (number - FIRST_OWN_MISSION)


def job_slot(number: int) -> int:
    """Byte offset of the slot of the job with registry ``number``."""
    if not 1 <= number <= MAX_SLOTS:
        raise ValueError(f"job registry number {number} has no slot (1..{MAX_SLOTS})")
    return G_SLOTS + SLOT_SIZE * (number - 1)


@dataclass(frozen=True)
class VehicleTrigger:
    """Start a job from the launcher: in one of its vehicles, sub-mission button.

    The vehicle test is any of: a model in ``models``, any taxi (``taxi``: the game's
    taxi test, and not the "shortcut" taxi), any police vehicle (``police``)."""

    title_key: str
    """Printed big on launch (the job's own key in the user's GXT, as stock prints it)."""
    help_key: str
    """Our own one-time help per ride."""
    models: tuple[int, ...] = ()
    taxi: bool = False
    police: bool = False
    started_global: int | None = None
    """The job's "running" flag (after relocation); the launcher waits for 0."""
    model_titles: tuple[tuple[int, str], ...] = ()
    """A different title in some models (stock vigilante: the Hunter, the Cheetah)."""
    on_launch: tuple[tuple[int, int], ...] = ()
    """(global, value) set right after the launch, as the stock trigger does (taxi)."""

    def vehicle_conditions(self) -> list[tuple[int, tuple[Arg, ...]]]:
        actor = _g(12)
        out: list[tuple[int, tuple[Arg, ...]]] = [
            (OP_IS_CHAR_IN_MODEL, (actor, m)) for m in self.models
        ]
        if self.taxi:
            out.append((OP_IS_CHAR_IN_TAXI, (actor,)))
        if self.police:
            out.append((OP_IS_CHAR_IN_ANY_POLICE_VEHICLE, (actor,)))
        if not 1 <= len(out) <= 8:
            raise ValueError("a vehicle trigger needs 1 to 8 vehicle tests")
        return out


@dataclass(frozen=True)
class PlaceTrigger:
    """Start one of our own missions on foot at a place: once the missions it waits
    for are passed and it is not passed itself, a marker stands there; walking into it
    prints the title and launches the mission, as stock contact points do."""

    title_key: str
    x: float
    y: float
    z: float
    after: tuple[str, ...] = ()
    """Mission ids it waits for (for the record)."""
    after_numbers: tuple[int, ...] = ()
    radius: float = 1.5
    ped_model: int | None = None
    """The contact standing beside the marker while the mission is available (a stock
    ped id), or None for no one."""
    ped: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    """Where the contact stands: x, y, z and heading (game degrees)."""
    sprite: int = 0
    """The start blip's stock radar icon (0: the plain contact-point blip,
    ``MISSION_BLIP_SPRITE``)."""
    intro_key: str | None = None
    """A help line shown once, when the start blip first goes up (a new contact's
    first mission), or None."""


@dataclass(frozen=True)
class RoomTrigger:
    """Start a mission when the player is on foot in an interior room, as the stock
    ``GYM`` thread starts the fighting-style missions: inside a box around a point and
    in that interior area, not on a mission and able to start one. The mission itself
    decides what happens in the room (stock gyms: talk to the trainer) and ends when
    the player leaves it."""

    x: float
    y: float
    z: float
    reach: tuple[float, float, float]
    """Half sizes of the box around the point (x, y, z)."""
    area: int
    """The interior area the player must be in (``GET_CHAR_AREA_VISIBLE``)."""
    area_scratch: int
    """A global of ours the thread reads the player's area into."""


@dataclass(frozen=True)
class MissionEntry:
    """One mission or side job in our script's mission table."""

    id: str
    """Stable id, e.g. ``job.firefighter``."""
    number: int
    """Stable registry number (``JOB_NUMBERS``)."""
    block: bytes
    """The block, relocated except for ``externals``."""
    externals: tuple[tuple[int, int, str], ...] = ()
    """(position of a 32-bit jump value in ``block``, the value it must hold now, the
    main-part label to point it at): resolved when the main part is laid out."""
    locals_used: int = 0
    """Highest local index used plus one."""
    trigger: VehicleTrigger | None = None
    source: str = ""
    """Where the block came from, for the build log (e.g. the stock script name and
    the user's file hash)."""
    globals_used: tuple[tuple[int, int], ...] = ()
    """(start, end) of every global span the block touches after relocation."""
    respect: int = 0
    war: bool = False
    progress: int = 0
    """Progress points the block can award (its ``PLAYER_MADE_PROGRESS`` calls)."""
    text: tuple[tuple[str, str], ...] = ()
    """Our own text entries the block needs (key, text), e.g. taxi destinations."""
    place_trigger: PlaceTrigger | None = None
    """For our own missions: where on foot it starts."""
    room_trigger: RoomTrigger | None = None
    """For a lifted mission that starts in an interior room (the stock gyms)."""
    stock_globals: tuple[tuple[int, int], ...] = ()
    """(start, end) of stock offsets the block keeps on purpose because unmodified stock
    streamed scripts share them there (the gym state, ``layout.GYM_SHARED``); each must
    lie in a shared base reservation."""


@dataclass(frozen=True)
class MissionScript:
    entries: tuple[MissionEntry, ...] = ()
    extra_text: dict[str, str] = field(default_factory=dict)
    opening: tuple[tuple[str, str], ...] = ()
    """The opening's help boxes at a new game (key, text), shown once each, in order,
    a while apart (docs/spikes/68); empty: none."""

    completed: tuple[str, ...] = ()
    restored_respect: int = 0

    def restore(self, asm: Assembler) -> None:
        """Seed only logical progress, after the new player and territory exist."""
        if not self.completed:
            return
        from saearth.scm.storymissions import OP_PLAYER_MADE_PROGRESS, OP_SET_GANG_WARS_ACTIVE

        if not 0 <= self.restored_respect <= MAX_OWN_MISSIONS * 100:
            raise ValueError("Invalid transferred mission respect")
        wars = False
        for e in self.ordered():
            if e.place_trigger and e.id in self.completed:
                asm.op(OP_SET_VAR_INT, _g(passed_global(e.number)), 1)
                asm.op(OP_PLAYER_MADE_PROGRESS, 1)
                wars |= e.war
        if self.restored_respect:
            asm.op(OP_AWARD_PLAYER_MISSION_RESPECT, self.restored_respect)
        if wars:
            asm.op(OP_SET_GANG_WARS_ACTIVE, 1)

    def ordered(self) -> list[MissionEntry]:
        """Entries in mission-table order (by registry number)."""
        return sorted(self.entries, key=lambda e: e.number)

    def index_of(self, entry: MissionEntry) -> int:
        return self.ordered().index(entry)

    def largest_block(self) -> int:
        return max((len(e.block) for e in self.entries), default=0)

    def progress_total(self) -> int:
        """The map's progress total: the points the map's own missions and jobs can
        award, counted as the stock game counts them (one per job's completion call)."""
        return sum(e.progress for e in self.entries)

    def largest_locals(self) -> int:
        return max((e.locals_used for e in self.entries), default=0)

    def reservations(self) -> list[Reservation]:
        out = [Reservation(G_BLOCK, G_BLOCK_END, "missions: state block and job slots")]
        return out

    def validate(self) -> None:
        ids = [e.id for e in self.entries]
        numbers = [e.number for e in self.entries]
        if len(set(ids)) != len(ids) or len(set(numbers)) != len(numbers):
            raise ValueError("mission ids and registry numbers must be unique")
        for e in self.entries:
            if not 1 <= e.number <= MAX_SLOTS and e.trigger is not None:
                raise ValueError(f"{e.id}: a triggered job needs a slot number 1..{MAX_SLOTS}")
            if not 0 < len(e.block) <= MISSION_BLOCK_LIMIT:
                raise ValueError(
                    f"{e.id}: block is {len(e.block)} bytes; the game reads at most "
                    f"{MISSION_BLOCK_LIMIT}"
                )
            if e.locals_used > MAX_MISSION_LOCALS:
                raise ValueError(
                    f"{e.id}: {e.locals_used} locals, the game has {MAX_MISSION_LOCALS}"
                )
            for pos, _, _ in e.externals:
                if not 0 <= pos <= len(e.block) - 4:
                    raise ValueError(f"{e.id}: external jump at {pos} is outside the block")
            for start, end in e.stock_globals:
                if not _held_for_stock(start, end):
                    raise ValueError(
                        f"{e.id}: keeps stock globals {start}..{end} that no shared base "
                        "reservation holds"
                    )
            for start, end in e.globals_used:
                kept = any(a <= start and end <= b for a, b in e.stock_globals)
                if not kept and not _allowed_global(start, end):
                    raise ValueError(
                        f"{e.id}: uses globals {start}..{end} outside the player, the mission "
                        "flag and the mission block"
                    )
            r = e.room_trigger
            if r is not None:
                if not 1 <= e.number <= MAX_SLOTS:
                    raise ValueError(f"{e.id}: a room trigger needs a slot number 1..{MAX_SLOTS}")
                if not _allowed_global(r.area_scratch, r.area_scratch + 4):
                    raise ValueError(f"{e.id}: the room's area scratch is outside the block")
                if not 0 < r.area < 256 or min(r.reach) <= 0.0:
                    raise ValueError(f"{e.id}: room area {r.area}, reach {r.reach}")
        for key, text in self.text().items():
            if not key.startswith("SAE") or not 4 <= len(key) <= 7:
                raise ValueError(f"our text key {key!r} must be SAE plus 1..4 characters")
            if not text:
                raise ValueError(f"text for {key} is empty")

    def text(self) -> dict[str, str]:
        out = dict(OUR_TEXT)
        for e in self.ordered():
            out.update(dict(e.text))
        out.update(self.extra_text)
        out.update(dict(self.opening))
        return out

    def fxt_entries(self) -> dict[str, str]:
        return self.text()

    # ---- emitted code ----------------------------------------------------------------

    def startup(self, asm: Assembler) -> None:
        """New-game set-up, emitted early in MAIN."""
        asm.op(OP_DECLARE_MISSION_FLAG, _g(MISSION_FLAG))
        asm.op(OP_SET_VAR_INT, _g(MISSION_FLAG), 0)
        asm.op(OP_SET_VAR_INT, _g(G_MAGIC), LAYOUT_MAGIC)
        asm.op(OP_SET_VAR_INT, _g(G_VERSION), LAYOUT_VERSION)
        asm.op(OP_SET_VAR_INT, _g(G_CURRENT), -1)
        asm.op(OP_SET_VAR_INT, _g(G_LAST), -1)
        asm.op(OP_GET_INT_STAT, STAT_CITY_UNLOCKED, _g(G_CITIES))
        # The progress total the stats screen divides by: what this map can award
        # (MAIN set it to 0 just before; stock sets its own story total the same way).
        asm.op(OP_SET_PROGRESS_TOTAL, self.progress_total())
        asm.op(OP_SET_MISSION_RESPECT_TOTAL, MISSION_RESPECT_TOTAL)
        for e in self.ordered():
            if 1 <= e.number <= MAX_SLOTS:
                asm.op(OP_SET_VAR_INT, _g(job_slot(e.number)), e.number)
        if self.opening:
            asm.op(OP_SET_VAR_INT, _g(G_OPENING), 0)

    def emit_opening(self, asm: Assembler) -> None:
        """The opening thread (label ``op_start``): each help box once, in order, after
        no mission has run, no help box has been up and the player has been playing
        for ``OPENING_QUIET_MS`` without a break (a mission's "MISSION PASSED!" or
        "MISSION FAILED!" stays up 5 s after the mission flag goes back to 0, and a box
        must not land on it); a box stays up for ``OPENING_SHOW_MS`` and is then taken
        down. When a mission starts or the player stops playing while a box is up, the
        box goes at once and is shown again later. The thread's place and the stage
        global are kept in the save, so after a load it carries on; it ends after the
        last one. The quiet time is counted on the thread's own timer (local 32,
        TIMERA, which the game counts up in milliseconds)."""
        if not self.opening:
            return
        from saearth.scm.minimal import Local

        quiet = Local(32)
        asm.label("op_start")
        asm.op(OP_SCRIPT_NAME, THREAD_OPENING)
        asm.op(OP_WAIT, OPENING_FIRST_MS)
        calm = [
            (OP_IS_PLAYER_PLAYING, (_g(8),)),
            (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (_g(MISSION_FLAG), 0)),
        ]
        for k, (key, _) in enumerate(self.opening):
            ready, waited, shown = f"op_w{k}", f"op_q{k}", f"op_s{k}"
            if k:
                asm.op(OP_WAIT, OPENING_GAP_MS)
            asm.op(OP_SET_LVAR_INT, quiet, 0)
            asm.label(ready)
            asm.op(OP_WAIT, 500)
            _if(asm, [*calm, (NOT | OP_IS_HELP_MESSAGE_BEING_DISPLAYED, ())], waited)
            _if(asm, [(OP_IS_INT_LVAR_GREATER_THAN_NUMBER, (quiet, OPENING_QUIET_MS))], ready)
            asm.op(OP_PRINT_HELP_FOREVER, key)
            asm.op(OP_SET_LVAR_INT, quiet, 0)
            asm.label(shown)
            asm.op(OP_WAIT, 500)
            # A mission started (or the player is dead or busted): the box goes now and
            # comes again once all is quiet.
            _if(asm, calm, f"op_x{k}")
            _if(asm, [(OP_IS_INT_LVAR_GREATER_THAN_NUMBER, (quiet, OPENING_SHOW_MS))], shown)
            asm.op(OP_SET_VAR_INT, _g(G_OPENING), k + 1)
            asm.op(OP_CLEAR_HELP)
            asm.op(OP_GOTO, _l(f"op_n{k}"))
            asm.label(f"op_x{k}")
            asm.op(OP_CLEAR_HELP)
            asm.label(waited)
            asm.op(OP_SET_LVAR_INT, quiet, 0)
            asm.op(OP_GOTO, _l(ready))
            asm.label(f"op_n{k}")
        asm.op(OP_TERMINATE_THIS_SCRIPT)

    def emit_threads(self, asm: Assembler) -> None:
        """The launcher and the BACKON thread (labels ``lj_start``, ``mj_backon``).

        Our own missions start on foot at their markers, as stock contact points do:
        no mission running, the player playing and able to start one
        (``CAN_PLAYER_START_MISSION``, as the stock triggers and our room thread test).
        On top of that the launcher holds every marker (its local 0) from the moment a
        mission runs or the player is not playing (wasted, busted) until he has been
        clear of every start marker (``MARKER_LEAVE_M`` beyond its radius) and
        ``MARKER_QUIET_MS`` have gone by (its own timer, local 32, TIMERA), so a mission
        that ends on its contact's marker, or a respawn on one, never starts the next
        one at once. The hold is the thread's own state (kept in the save with it); a
        new game starts held, so a start on a marker needs a step off it too."""
        self.emit_opening(asm)
        player, actor = _g(8), _g(12)
        flag = _g(MISSION_FLAG)
        from saearth.scm.minimal import Local

        hold, quiet = Local(0), Local(32)
        asm.label("mj_backon")
        asm.op(OP_SCRIPT_NAME, THREAD_BACKON)
        asm.op(OP_WAIT, BACKON_WAIT_MS)
        asm.op(OP_SHOW_UPDATE_STATS, 1)
        asm.op(OP_TERMINATE_THIS_SCRIPT)

        self.emit_rooms(asm)
        jobs = [e for e in self.ordered() if e.trigger is not None]
        places = [e.place_trigger for e in self.ordered() if e.place_trigger is not None]
        asm.label("lj_start")
        asm.op(OP_SCRIPT_NAME, THREAD_LAUNCHER)
        if places:
            asm.op(OP_SET_LVAR_INT, hold, 1)
            asm.op(OP_SET_LVAR_INT, quiet, 0)
        asm.label("lj_loop")
        asm.op(OP_WAIT, LAUNCHER_WAIT_MS)
        asm.op(OP_GET_CONTROLLER_MODE, _g(G_CONTROLLER_MODE))
        _if(asm, [(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (flag, 0))], "lj_busy" if places else "lj_loop")
        _if(asm, [(NOT | OP_IS_INT_VAR_EQUAL_TO_NUMBER, (_g(G_CURRENT), -1))], "lj_idle")
        asm.op(OP_SET_VAR_INT, _g(G_CURRENT), -1)
        asm.label("lj_idle")
        self._start_blips(asm, quiet if places else None)
        _if(asm, [(OP_IS_PLAYER_PLAYING, (player,))], "lj_busy" if places else "lj_loop")
        if places:
            self._release_hold(asm, places, hold, quiet)
        _if(asm, [(OP_IS_CHAR_IN_ANY_CAR, (actor,))], "lj_out")
        _if(asm, [(NOT | OP_IS_MINIGAME_IN_PROGRESS, ())], "lj_loop")
        # The vehicle must not be in water (stock: every job).
        asm.op(OP_STORE_CAR_CHAR_IS_IN_NO_SAVE, actor, _g(G_VEHICLE))
        _if(asm, [(NOT | OP_IS_CAR_IN_WATER, (_g(G_VEHICLE),))], "lj_loop")
        for k, e in enumerate(jobs):
            t = e.trigger
            assert t is not None
            nxt = f"lj_n{k}"
            _if(asm, t.vehicle_conditions(), nxt, any_of=True)
            extra: list[tuple[int, tuple[Arg, ...]]] = []
            if t.started_global is not None:
                extra.append((OP_IS_INT_VAR_EQUAL_TO_NUMBER, (_g(t.started_global), 0)))
            if t.taxi:
                extra.append((NOT | OP_IS_PLAYER_IN_SHORTCUT_TAXI, (player,)))
            if extra:
                _if(asm, extra, nxt)
            _if(
                asm,
                [
                    (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (_g(G_HELP_SHOWN), 0)),
                    (NOT | OP_IS_HELP_MESSAGE_BEING_DISPLAYED, ()),
                ],
                f"lj_h{k}",
            )
            asm.op(OP_PRINT_HELP, t.help_key)
            asm.op(OP_SET_VAR_INT, _g(G_HELP_SHOWN), 1)
            asm.label(f"lj_h{k}")
            _if(
                asm,
                [(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (_g(G_CONTROLLER_MODE), CONTROLLER_MODE_ALT))],
                f"lj_b{k}_{BUTTON_SUBMISSION}",
            )
            self._press(asm, k, e, BUTTON_SUBMISSION_MODE3, nxt)
            self._press(asm, k, e, BUTTON_SUBMISSION, nxt)
            asm.label(f"lj_go{k}")
            for j, (model, key) in enumerate(t.model_titles):
                _if(asm, [(OP_IS_CHAR_IN_MODEL, (actor, model))], f"lj_t{k}_{j}")
                asm.op(OP_PRINT_BIG, key, TITLE_MS, TITLE_STYLE)
                asm.op(OP_GOTO, _l(f"lj_tt{k}"))
                asm.label(f"lj_t{k}_{j}")
            asm.op(OP_PRINT_BIG, t.title_key, TITLE_MS, TITLE_STYLE)
            asm.label(f"lj_tt{k}")
            # On a mission from here: no other thread starts one in the frame we wait
            # (the mission sets the flag again when it starts).
            asm.op(OP_SET_VAR_INT, flag, 1)
            asm.op(OP_WAIT, 0)
            asm.op(OP_SET_VAR_INT, _g(G_CURRENT), e.number)
            asm.op(OP_SET_VAR_INT, _g(G_LAST), e.number)
            asm.op(OP_ADD_VAL_TO_INT_VAR, _g(G_LAUNCHES), 1)
            asm.op(OP_ADD_VAL_TO_INT_VAR, _g(job_slot(e.number) + 4), 1)
            asm.op(OP_LOAD_AND_LAUNCH_MISSION_INTERNAL, self.index_of(e))
            for off, value in t.on_launch:
                asm.op(OP_SET_VAR_INT, _g(off), value)
            asm.op(OP_GOTO, _l("lj_loop"))
            asm.label(nxt)
        asm.op(OP_GOTO, _l("lj_loop"))
        # Out of any car: our own missions start on foot at their markers, unless held
        # (just after a mission or a respawn) or the player cannot start one now.
        asm.label("lj_out")
        if places:
            _if(
                asm,
                [
                    (OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (hold, 0)),
                    (OP_CAN_PLAYER_START_MISSION, (player,)),
                ],
                "lj_help",
            )
        for k, e in enumerate(self.ordered()):
            p = e.place_trigger
            if p is None:
                continue
            nxt = f"lj_p{k}"
            conds: list[tuple[int, tuple[Arg, ...]]] = [
                (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (_g(passed_global(e.number)), 0))
            ]
            conds += [
                (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (_g(passed_global(n)), 1)) for n in p.after_numbers
            ]
            for c in range(0, len(conds), 8):
                _if(asm, conds[c : c + 8], nxt)
            r = float(p.radius)
            _if(asm, [(OP_LOCATE_CHAR_ON_FOOT_3D, (actor, p.x, p.y, p.z, r, r, 2.0, 1))], nxt)
            asm.op(OP_PRINT_BIG, p.title_key, TITLE_MS, STORY_TITLE_STYLE)
            asm.op(OP_SET_VAR_INT, flag, 1)  # as above: before the frame we wait
            asm.op(OP_WAIT, 0)
            asm.op(OP_SET_VAR_INT, _g(G_CURRENT), e.number)
            asm.op(OP_SET_VAR_INT, _g(G_LAST), e.number)
            asm.op(OP_ADD_VAL_TO_INT_VAR, _g(G_LAUNCHES), 1)
            asm.op(OP_LOAD_AND_LAUNCH_MISSION_INTERNAL, self.index_of(e))
            asm.op(OP_GOTO, _l("lj_loop"))
            asm.label(nxt)
        # The ride is over: take the help text down as stock does.
        asm.label("lj_help")
        _if(asm, [(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (_g(G_HELP_SHOWN), 1))], "lj_loop")
        for key in sorted({e.trigger.help_key for e in jobs if e.trigger is not None}):
            asm.op(OP_CLEAR_THIS_PRINT, key)
        asm.op(OP_SET_VAR_INT, _g(G_HELP_SHOWN), 0)
        asm.op(OP_GOTO, _l("lj_loop"))
        if places:
            # A mission runs or the player is not playing: hold the markers and start
            # the quiet time again.
            asm.label("lj_busy")
            asm.op(OP_SET_LVAR_INT, hold, 1)
            asm.op(OP_SET_LVAR_INT, quiet, 0)
            asm.op(OP_GOTO, _l("lj_loop"))

    @staticmethod
    def _release_hold(asm: Assembler, places: list[PlaceTrigger], hold: Arg, quiet: Arg) -> None:
        """Let the markers go once the quiet time is over and the player is clear of
        every start marker (each point once; passed missions' too, so a marker next to
        another needs no second walk). LOCATE tests a box, so clear of the box is clear
        of the circle."""
        _if(
            asm,
            [
                (OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (hold, 1)),
                (OP_IS_INT_LVAR_GREATER_THAN_NUMBER, (quiet, MARKER_QUIET_MS)),
            ],
            "lj_held",
        )
        reach: dict[tuple[float, float], float] = {}
        for p in places:
            xy = (float(p.x), float(p.y))
            reach[xy] = max(reach.get(xy, 0.0), float(p.radius) + MARKER_LEAVE_M)
        near: list[tuple[int, tuple[Arg, ...]]] = [
            (OP_LOCATE_CHAR_ANY_MEANS_2D, (_g(12), x, y, r, r, 0))
            for (x, y), r in sorted(reach.items())
        ]
        for c in range(0, len(near), 8):
            _if(asm, near[c : c + 8], f"lj_cl{c}", any_of=True)
            asm.op(OP_GOTO, _l("lj_held"))
            asm.label(f"lj_cl{c}")
        asm.op(OP_SET_LVAR_INT, hold, 0)
        asm.label("lj_held")

    def has_rooms(self) -> bool:
        return any(e.room_trigger is not None for e in self.entries)

    def emit_rooms(self, asm: Assembler) -> None:
        """The room thread (label ``gy_start``), our copy of the stock ``GYM`` thread:
        every 70 ms, with no mission running and the player playing and able to start
        one, on foot in a room's box and in its area, it launches the room's mission.
        As our launcher does, the flag is set a frame before the launch, so no other
        thread starts a mission in the frame we wait. Nothing without room triggers."""
        rooms = [e for e in self.ordered() if e.room_trigger is not None]
        if not rooms:
            return
        player, actor = _g(8), _g(12)
        flag = _g(MISSION_FLAG)
        asm.label("gy_start")
        asm.op(OP_SCRIPT_NAME, THREAD_ROOMS)
        asm.label("gy_loop")
        asm.op(OP_WAIT, LAUNCHER_WAIT_MS)
        _if(asm, [(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (flag, 0))], "gy_loop")
        _if(asm, [(OP_IS_PLAYER_PLAYING, (player,))], "gy_loop")
        _if(asm, [(OP_CAN_PLAYER_START_MISSION, (player,))], "gy_loop")
        for e in rooms:
            r = e.room_trigger
            assert r is not None
            nxt = f"gy_n{e.number}"
            rx, ry, rz = (float(v) for v in r.reach)
            locate = (actor, float(r.x), float(r.y), float(r.z), rx, ry, rz, 0)
            _if(asm, [(OP_LOCATE_CHAR_ON_FOOT_3D, locate)], nxt)
            asm.op(OP_GET_CHAR_AREA_VISIBLE, actor, _g(r.area_scratch))
            _if(asm, [(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (_g(r.area_scratch), int(r.area)))], nxt)
            asm.op(OP_SET_VAR_INT, flag, 1)
            asm.op(OP_WAIT, 0)
            asm.op(OP_SET_VAR_INT, _g(G_CURRENT), e.number)
            asm.op(OP_SET_VAR_INT, _g(G_LAST), e.number)
            asm.op(OP_ADD_VAL_TO_INT_VAR, _g(G_LAUNCHES), 1)
            asm.op(OP_ADD_VAL_TO_INT_VAR, _g(job_slot(e.number) + 4), 1)
            asm.op(OP_LOAD_AND_LAUNCH_MISSION_INTERNAL, self.index_of(e))
            asm.op(OP_GOTO, _l("gy_loop"))
            asm.label(nxt)
        asm.op(OP_GOTO, _l("gy_loop"))

    def _start_blips(self, asm: Assembler, quiet: Arg | None = None) -> None:
        """Our own missions' radar blips: up while the mission can be started (not
        passed, the missions it waits for passed), down otherwise. A new contact's help
        box (``intro_key``) is owed when the blip goes up (its shown flag 2) and shown
        once all is quiet, as the opening's boxes wait: the player playing, no help box
        up, and no mission run for ``OPENING_QUIET_MS`` (the launcher's quiet timer
        ``quiet``, reset while a mission runs), so it never lands on the last mission's
        "MISSION PASSED!" (validation night4 N5); then the flag goes to 1."""
        for e in self.ordered():
            p = e.place_trigger
            if p is None:
                continue
            k = e.number - FIRST_OWN_MISSION
            handle, shown = _g(G_OWN_BLIPS + 4 * k), _g(G_OWN_BLIP_ON + 4 * k)
            conds: list[tuple[int, tuple[Arg, ...]]] = [
                (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (_g(passed_global(e.number)), 0))
            ]
            conds += [
                (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (_g(passed_global(n)), 1)) for n in p.after_numbers
            ]
            down, done = f"lj_bd{e.number}", f"lj_bx{e.number}"
            for c in range(0, len(conds), 8):
                _if(asm, conds[c : c + 8], down)
            _if(asm, [(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (shown, 0))], done)
            asm.op(OP_ADD_SPRITE_BLIP_FOR_CONTACT_POINT, p.x, p.y, p.z, int(p.sprite), handle)
            # Once: the shown flag is kept in the save and only goes back to 0 when the
            # mission is passed; 2 while the new contact's help box is still owed.
            asm.op(OP_SET_VAR_INT, shown, 2 if p.intro_key and quiet is not None else 1)
            if p.intro_key and quiet is None:
                asm.op(OP_PRINT_HELP, p.intro_key)
            asm.op(OP_GOTO, _l(done))
            asm.label(down)
            _if(asm, [(NOT | OP_IS_INT_VAR_EQUAL_TO_NUMBER, (shown, 0))], done)
            asm.op(OP_REMOVE_BLIP, handle)
            asm.op(OP_SET_VAR_INT, shown, 0)
            asm.label(done)
            if p.intro_key and quiet is not None:
                later = f"lj_bi{e.number}"
                _if(
                    asm,
                    [
                        (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (shown, 2)),
                        (OP_IS_PLAYER_PLAYING, (_g(8),)),
                        (OP_IS_INT_LVAR_GREATER_THAN_NUMBER, (quiet, OPENING_QUIET_MS)),
                        (NOT | OP_IS_HELP_MESSAGE_BEING_DISPLAYED, ()),
                    ],
                    later,
                )
                asm.op(OP_PRINT_HELP, p.intro_key)
                asm.op(OP_SET_VAR_INT, shown, 1)
                asm.label(later)
            if p.ped_model is not None:
                self._contact_ped(asm, e.number, p, conds)

    @staticmethod
    def _contact_ped(asm: Assembler, number: int, p: PlaceTrigger, conds: list[Any]) -> None:
        """The contact stands beside the marker while the mission is available and the
        player is near; created when the model is in (no waiting in the launcher),
        removed out of sight once the mission is gone, deleted when the player is far.
        ``DOES_CHAR_EXIST`` decides, not a flag: peds are not kept in a save."""
        ped = _g(G_CONTACT_PEDS + 4 * (number - FIRST_OWN_MISSION))
        actor = _g(12)
        x, y, z, heading = p.ped
        model = int(p.ped_model or 0)
        gone, far, done = f"lj_cg{number}", f"lj_cf{number}", f"lj_cx{number}"
        for c in range(0, len(conds), 8):
            _if(asm, conds[c : c + 8], gone)
        _if(
            asm,
            [(OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, x, y, CONTACT_NEAR_M, CONTACT_NEAR_M, 0))],
            far,
        )
        _if(asm, [(NOT | OP_DOES_CHAR_EXIST, (ped,))], done)
        asm.op(OP_REQUEST_MODEL, model)
        _if(asm, [(OP_HAS_MODEL_LOADED, (model,))], done)
        asm.op(OP_CREATE_CHAR, PED_TYPE_CIVMALE, model, x, y, z, ped)
        asm.op(OP_SET_CHAR_HEADING, ped, float(heading))
        asm.op(OP_SET_CHAR_STAY_IN_SAME_PLACE, ped, 1)
        asm.op(OP_MARK_MODEL_AS_NO_LONGER_NEEDED, model)
        asm.op(OP_GOTO, _l(done))
        asm.label(far)
        _if(
            asm,
            [(NOT | OP_LOCATE_CHAR_ANY_MEANS_2D, (actor, x, y, CONTACT_FAR_M, CONTACT_FAR_M, 0))],
            done,
        )
        _if(asm, [(OP_DOES_CHAR_EXIST, (ped,))], done)
        asm.op(OP_DELETE_CHAR, ped)
        asm.op(OP_SET_VAR_INT, ped, 0)
        asm.op(OP_GOTO, _l(done))
        asm.label(gone)
        _if(asm, [(OP_DOES_CHAR_EXIST, (ped,))], done)
        asm.op(OP_REMOVE_CHAR_ELEGANTLY, ped)
        asm.op(OP_SET_VAR_INT, ped, 0)
        asm.label(done)

    @staticmethod
    def _press(asm: Assembler, k: int, e: MissionEntry, button: int, skip: str) -> None:
        """Wait for a press and the release of ``button``; abort to the loop if the
        player stops being able to start the job meanwhile; jump to the launch."""
        t = e.trigger
        assert t is not None
        if button == BUTTON_SUBMISSION:
            asm.label(f"lj_b{k}_{button}")
        _if(asm, [(OP_IS_BUTTON_PRESSED, (0, button))], skip)
        asm.label(f"lj_w{k}_{button}")
        asm.op(OP_WAIT, 0)
        _if(asm, [(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (_g(MISSION_FLAG), 0))], "lj_loop")
        _if(asm, [(OP_IS_PLAYER_PLAYING, (_g(8),))], "lj_loop")
        _if(asm, t.vehicle_conditions(), "lj_loop", any_of=True)
        _if(asm, [(NOT | OP_IS_MINIGAME_IN_PROGRESS, ())], "lj_loop")
        _if(asm, [(OP_IS_BUTTON_PRESSED, (0, button))], f"lj_go{k}")
        asm.op(OP_GOTO, _l(f"lj_w{k}_{button}"))


def _g(offset: int) -> Arg:
    from saearth.scm.minimal import Global

    return Global(offset)


def _l(name: str) -> Arg:
    from saearth.scm.minimal import Label

    return Label(name)


def _if(
    asm: Assembler,
    conds: list[tuple[int, tuple[Arg, ...]]],
    false_label: str,
    any_of: bool = False,
) -> None:
    from saearth.scm.minimal import _if as if_

    if_(asm, conds, false_label, any_of=any_of)


def _held_for_stock(start: int, end: int) -> bool:
    from saearth.scm.layout import BASE_RESERVATIONS

    return any(r.shared and r.start <= start and end <= r.end for r in BASE_RESERVATIONS)


def _allowed_global(start: int, end: int) -> bool:
    if start >= 8 and end <= 20:
        return True
    if start >= MISSION_FLAG and end <= MISSION_FLAG + 4:
        return True
    return start >= G_BLOCK and end <= G_BLOCK_END


# ---- helpers for our own missions (the stock shape) ----------------------------------


def mission_shell(
    asm: Assembler, name: str, number: int, body: str, cleanup: str, dead: str | None = None
) -> None:
    """The opening every mission block needs, in the stock shape: GOSUB ``body``, GOSUB
    ``cleanup``, end. A death or arrest during the body lands in the cleanup. Emit the
    body (ending in ``mission_body_end``) and the cleanup (ending in ``mission_cleanup``)
    after it, under those labels. The opening sits at offset 0, so no jump may target
    offset 0 (it would read as an absolute address)."""
    asm.op(OP_GOSUB, _l(body))
    if dead is not None:
        # Wasted or busted lands here with the body's GOSUB unwound, as in the stock
        # missions, which print their failure text here (``dead``: a subroutine).
        _if(asm, [(OP_HAS_DEATHARREST_BEEN_EXECUTED, ())], "shell_alive")
        asm.op(OP_GOSUB, _l(dead))
        asm.label("shell_alive")
    asm.op(OP_GOSUB, _l(cleanup))
    asm.op(OP_TERMINATE_THIS_SCRIPT)
    asm.label(body)
    asm.op(OP_SCRIPT_NAME, name)
    asm.op(OP_SET_VAR_INT, _g(MISSION_FLAG), 1)
    asm.op(OP_SET_VAR_INT, _g(G_CURRENT), number)


def mission_body_end(asm: Assembler) -> None:
    asm.op(OP_RETURN)


def mission_cleanup(asm: Assembler) -> None:
    """The end of a cleanup: timers and counters off, the flag cleared, the game told."""
    asm.op(OP_CLEAR_ONSCREEN_TIMER, _g(G_ONSCREEN_TIMER))
    for k in range(MAX_COUNTERS):
        asm.op(OP_CLEAR_ONSCREEN_COUNTER, _g(G_ONSCREEN_COUNTERS + 4 * k))
    asm.op(OP_SET_VAR_INT, _g(MISSION_FLAG), 0)
    asm.op(OP_SET_VAR_INT, _g(G_CURRENT), -1)
    asm.op(OP_MISSION_HAS_FINISHED)
    asm.op(OP_RETURN)


def mission_passed(asm: Assembler, reward: int) -> None:
    """Big "job done", the stock passed tune, the reward (the HUD shows the gain)."""
    asm.op(OP_PRINT_BIG, TEXT_PASSED, 5000, 1)
    asm.op(OP_PLAY_MISSION_PASSED_TUNE, 1)
    if reward:
        asm.op(OP_ADD_SCORE, _g(8), int(reward))


def mission_failed(asm: Assembler) -> None:
    asm.op(OP_PRINT_BIG, TEXT_FAILED, 5000, 1)


OP_SET_MISSION_RESPECT_TOTAL = 0x0997
OP_AWARD_PLAYER_MISSION_RESPECT = 0x0998
MISSION_RESPECT_TOTAL = 360
"""The mission respect a map can award in all, set at a new game as the stock script sets
its own (1,339). The game's total respect (stat 64) takes mission respect as
``awarded * 1000 / total * 0.36`` (read from the 1.0 US exe, CStats::UpdateRespectStat at
0x55BC50: besides it, running respect times 0.4, girlfriend, clothes and muscle times
0.03 each, territory and money 5 % each). With 360 one point of a mission's ``respect``
reward is one point of total respect, on every map and whatever the story's length.
Recruiting opens at 10 total respect (CStats::FindMaxNumberOfGroupMembers)."""


def story_passed(asm: Assembler, reward: int, respect: int = 0) -> None:
    """The end of one of our own story missions, as stock missions end: the stock
    "MISSION PASSED!" with the reward under it (no reward: the plain one), the passed
    tune, the money, and the mission's respect (the stock command, as stock missions
    award theirs)."""
    if reward:
        asm.op(OP_PRINT_WITH_NUMBER_BIG, STOCK_PASSED, int(reward), 5000, 1)
    else:
        asm.op(OP_PRINT_BIG, STOCK_PASSED_PLAIN, 5000, 1)
    asm.op(OP_PLAY_MISSION_PASSED_TUNE, 1)
    if reward:
        asm.op(OP_ADD_SCORE, _g(8), int(reward))
    if respect:
        asm.op(OP_AWARD_PLAYER_MISSION_RESPECT, int(respect))


def story_failed(asm: Assembler) -> None:
    """The stock red "MISSION FAILED!"."""
    asm.op(OP_PRINT_BIG, STOCK_FAILED, 5000, 1)


def show_timer(asm: Assembler, key: str = STOCK_TIME, counting_down: bool = True) -> None:
    """The on-screen timer on our timer global (milliseconds, set it first), labelled
    with the stock "Time" (``STOCK_TIME``) unless another short label is given."""
    asm.op(
        OP_DISPLAY_ONSCREEN_TIMER_WITH_STRING,
        _g(G_ONSCREEN_TIMER),
        1 if counting_down else 0,
        key,
    )


def show_counter(asm: Assembler, index: int, key: str, bar: bool = False) -> None:
    """On-screen counter ``index`` (0..3) on its global, on line ``index + 1``."""
    if not 0 <= index < MAX_COUNTERS:
        raise ValueError(f"counter {index} is not 0..{MAX_COUNTERS - 1}")
    asm.op(
        OP_DISPLAY_NTH_ONSCREEN_COUNTER_WITH_STRING,
        _g(G_ONSCREEN_COUNTERS + 4 * index),
        1 if bar else 0,
        index + 1,
        key,
    )


def blip_for_coord(asm: Assembler, x: float, y: float, z: float, handle: Arg) -> None:
    asm.op(OP_ADD_BLIP_FOR_COORD, float(x), float(y), float(z), handle)


def remove_blip(asm: Assembler, handle: Arg) -> None:
    asm.op(OP_REMOVE_BLIP, handle)
