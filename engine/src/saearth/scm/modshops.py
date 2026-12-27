"""The mod garages: a copy of the stock mod-shop script with the map's garages in it,
carried in our own main.scm and run there as an ordinary thread.

How the stock mod shops work (read from the user's own main.scm and script.img through
``saearth.scm.reader``; ``docs/research/mod-shop-script.md``):

- The stock streamed script CARMOD1 serves every mod shop. It holds the stock world
  points itself: per site, the point where a stopped car starts the shop (checked by
  LOCATE_STOPPED_CHAR_IN_CAR_3D), and the same point again as the exit, where the car is
  put back after the visit (three SET_VAR_FLOAT into 41712..41720); and one exit heading
  per kind (SET_CAR_HEADING), not per site. 3 ordinary sites (TransFender, game garage
  type 38), 1 lowrider site (Loco Low Co, 36), 1 street-racer site (Wheel Arch Angels,
  37). Nothing in main feeds it a point, so arbitrary garages need a copy with the
  points rewritten.
- The copy is made at build time from the user's own file: ``patch`` rewrites only the
  float values at the walked offsets (the same size, so every jump and the streamed
  table's size stay valid), and refuses a script whose shape differs from the one
  measured (``STOCK_SHAPE``). A site the map does not use gets ``UNUSED_POINT``, which no
  car reaches. Nothing of the stock script is in the repo besides offsets, sizes and a
  hash prefix (rule 1).
- The stock main starts it at main@60190: when any of its mod garages is open
  (IS_GARAGE_OPEN; the exe opens a tuning garage's door only for a car of its kind), and
  no instance runs, it streams and starts script 66; else it marks it no longer needed.
  The stock start-up (mission 0) changes the garage types with CHANGE_GARAGE_TYPE;
  ``startup_ops`` does that and activates them.

How the copy reaches the game (``carry``): a patched ``carmod1.scm`` handed to ModLoader
as a loose file was not used in game (2026-12-26: ModLoader gives it to its main-script
handler and the game ran the stock CARMOD1 from script.img). So nothing is streamed: the
patched code is carried inside our main.scm and started with START_NEW_SCRIPT, as the
stock start-up starts its own main-part threads. Three things change on the way in:

- Jumps. A streamed script addresses its own code with negative targets (minus the
  offset from its start); the game adds the base it set when it started the streamed
  script. A thread started with START_NEW_SCRIPT has no such base (gta-reversed
  ``CTheScripts::StartNewScript`` leaves it null, ``CRunningScript::UpdatePC`` adds it
  to a negative target), so every jump is rewritten to the absolute offset where the
  code lands (``minimal.CarriedCode``). The walk finds every one; CARMOD1 has no jump
  into the main part.
- The instance guard. GET_NUMBER_OF_INSTANCES_OF_STREAMED_SCRIPT counts only streamed
  copies, and no stock command tells whether a main-part thread runs. So our thread
  sets ``G_INSTANCES`` to 1 when it starts the copy, and the copy clears it right
  before each of its TERMINATE_THIS_SCRIPT (one SET_VAR_INT put in front of each; a
  jump to the terminate lands on it). Everything after an inserted instruction moves;
  the walked positions are carried along (``Carried.moved``).
- When it ends. Only through its cleanup subroutine, which always terminates: when the
  player is not playing (dead or arrested), when the player's car leaves the 4 m box
  around the exit after a visit, or when the car is destroyed in the shop. Not on
  driving away, leaving the car or the door closing, in the stock game either; a copy
  started by an opening door idles until then (``tests/test_scm_modshops.py``
  ``test_when_the_users_script_ends``). Our thread restarts it at once while the door
  is still open, as the stock main restarts the streamed one.
- Saving. A streamed script is never saved; a main-part thread is (with its locals and
  our flag), so a copy idling when the game is saved is running again after a load,
  with the flag still 1. Consistent: the flag is set right before START_NEW_SCRIPT and
  cleared right before a terminate, with no WAIT between, so at every frame boundary
  (and so in every save) the flag is 1 exactly when a copy runs.

The stock CARMOD1 is never started on our maps: nothing in our main.scm streams or
starts script 66.
- CARMOD1 waits while global 9328 is not 0 (``layout.MOD_SHOP_GATE``) and keeps its own
  state in 40328..41948 (``layout.MOD_SHOP_STATE``): nothing here writes either.

The one-heading-per-kind limit: CARMOD1 leaves every ordinary-car site with the one
heading of the ordinary branch. The copy takes it from the first TransFender site; the
others may face another way, so our thread (``HeadingFix``) turns the car of a later
TransFender site to its own garage's heading on the first frame it stands back at that
site's exit after an interior, inside the fade-in CARMOD1 starts right after its own
SET_CAR_HEADING (no WAIT between placing the car, turning it and starting the fade).
Without the fix the car would still stand inside the box (the stop point is several
metres from every wall), only turned.
"""

from __future__ import annotations

import hashlib
import math
import struct
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from saearth.scm import reader as _reader
from saearth.scm import walk as _w
from saearth.scm.layout import Reservation

if TYPE_CHECKING:
    from saearth.scm.minimal import Arg, Assembler

__all__ = [
    "G_AREA",
    "G_INSTANCES",
    "INSTANCE_CLEAR_SIZE",
    "SCRIPT_NAME",
    "SITES_BY_TYPE",
    "STOCK_SHAPE",
    "TYPE_LOCO_LOW",
    "TYPE_TRANSFENDER",
    "TYPE_WHEEL_ARCH",
    "UNUSED_POINT",
    "Carried",
    "HeadingFix",
    "ModShopError",
    "ModShopScript",
    "ModShopShape",
    "PatchedScript",
    "ScriptGarage",
    "Site",
    "SiteSlot",
    "carry",
    "check_shape",
    "installed_script",
    "patch",
    "patch_installed",
    "stock_stops",
]

SCRIPT_NAME = "CARMOD1"
TYPE_LOCO_LOW = 36
TYPE_WHEEL_ARCH = 37
TYPE_TRANSFENDER = 38
"""The game's tuning garage types (gta-reversed ``TUNING_LOCO_LOW_CO``,
``TUNING_WHEEL_ARCH_ANGELS``, ``TUNING_TRANSFENDER``)."""

UNUSED_POINT = (0.0, 0.0, -1000.0)
"""Where a site the map does not use is moved: 1 km under the map, which no car reaches
(the game puts a car that falls below the world back on the ground)."""

EXIT_GLOBALS = (41712, 41716, 41720)
"""CARMOD1's exit point (x, y, z), set per site and read when the car is put back."""
PLAYER_PED = 12

OP_LOCATE_STOPPED_CHAR_IN_CAR_3D = 0x0103
OP_SET_VAR_FLOAT = 0x0005
OP_SET_CAR_HEADING = 0x0175

# Our main.scm side.
G_INSTANCES = 29000
"""Our global: 1 while the carried copy runs (set by our thread when it starts it,
cleared by the copy right before it ends itself; the stock main keeps a count of
streamed instances in 2852). Read by the in-game test. After a visit it reads 1 again
at once while the door is open: our thread starts a fresh copy."""
G_AREA = 29004
"""Our scratch global: the player's area (interior), read each frame by the heading fix
(the shop watcher keeps its own in 5000)."""
G_BLOCK_END = 29008
THREAD = "SAEMODS"

OP_WAIT = 0x0001
OP_GOTO = 0x0002
OP_SET_VAR_INT = 0x0004
OP_SET_LVAR_INT = 0x0006
OP_TERMINATE_THIS_SCRIPT = 0x004E
OP_START_NEW_SCRIPT = 0x004F
OP_IS_INT_VAR_EQUAL_TO_NUMBER = 0x0038
OP_IS_INT_LVAR_EQUAL_TO_NUMBER = 0x0039
OP_GOTO_IF_FALSE = 0x004D
OP_SET_CAR_HEADING_OUR = 0x0175
OP_LOCATE_CAR_3D = 0x01AF
OP_IF = 0x00D6
OP_IS_CHAR_IN_ANY_CAR = 0x00DF
OP_IS_PLAYER_PLAYING = 0x0256
OP_ACTIVATE_GARAGE = 0x0299
OP_CHANGE_GARAGE_TYPE = 0x02FA
OP_SET_CAMERA_BEHIND_PLAYER = 0x0373
OP_SCRIPT_NAME = 0x03A4
OP_IS_GARAGE_OPEN = 0x03B0
OP_STORE_CAR_CHAR_IS_IN_NO_SAVE = 0x03C0
OP_GET_CHAR_AREA_VISIBLE = 0x09E8
STREAMED_ONLY = frozenset({0x08A9, 0x08AB, 0x090F, 0x0913, 0x0926})
"""STREAM_SCRIPT, HAS_STREAMED_SCRIPT_LOADED, MARK_STREAMED_SCRIPT_AS_NO_LONGER_NEEDED,
START_NEW_STREAMED_SCRIPT, GET_NUMBER_OF_INSTANCES_OF_STREAMED_SCRIPT: commands that
name a streamed script; the carried copy must name none, and our thread uses none."""
INSTANCE_CLEAR_SIZE = 7
"""Bytes of the SET_VAR_INT G_INSTANCES 0 put before each TERMINATE_THIS_SCRIPT."""
LABEL_START = "mg_carmod"
LABEL_END = "mg_carmod_end"
PLAYER_CHAR = 8

FIX_REACH_M = 2.0
"""Own choice: the car counts as put back at a site's exit within this many metres (the
script puts it exactly there; the shop itself waits for it to leave a 4 m box)."""


class ModShopError(ValueError):
    """The user's mod-shop script is not the one measured, or the sites do not fit it."""


@dataclass(frozen=True)
class SiteSlot:
    """One site of the script: the instructions that hold its point."""

    checks: tuple[int, ...]
    """Positions of the LOCATE_STOPPED_CHAR_IN_CAR_3D instructions that test it."""
    exit: tuple[int, int, int]
    """Positions of the three SET_VAR_FLOAT that set its exit (x, y, z)."""


@dataclass(frozen=True)
class ModShopShape:
    """Where a mod-shop script keeps its world points (instruction positions), and what
    else must hold for a patch at those positions to mean what it says."""

    size: int
    fingerprint: str | None
    """First 16 hex digits of the script's SHA-256, or None (not checked)."""
    slots: tuple[tuple[int, tuple[SiteSlot, ...]], ...]
    """(garage type, its sites in script order)."""
    headings: tuple[tuple[int, int], ...]
    """(garage type, position of the SET_CAR_HEADING its exit uses)."""
    exit_zeroing: tuple[int, ...] = ()
    """Positions of SET_VAR_FLOAT into the exit globals that are not sites (the start
    zeroes them): allowed, never patched."""

    def caps(self) -> dict[int, int]:
        return {t: len(s) for t, s in self.slots}


STOCK_SHAPE = ModShopShape(
    size=24_477,
    fingerprint="b2562d2e8ea363f8",
    slots=(
        (
            TYPE_TRANSFENDER,
            (
                SiteSlot((1588, 1941), (1985, 1995, 2005)),
                SiteSlot((1625, 2026), (2070, 2080, 2090)),
                SiteSlot((1662, 2111), (2155, 2165, 2175)),
            ),
        ),
        (TYPE_LOCO_LOW, (SiteSlot((2572,), (2857, 2867, 2877)),)),
        (TYPE_WHEEL_ARCH, (SiteSlot((3260,), (3560, 3570, 3580)),)),
    ),
    headings=((TYPE_TRANSFENDER, 9797), (TYPE_LOCO_LOW, 9827), (TYPE_WHEEL_ARCH, 9857)),
    exit_zeroing=(1242, 1252, 1262),
)
"""CARMOD1 of the 1.0 US script.img (streamed table entry 66), walked through
``saearth.scm.reader`` (``docs/research/mod-shop-script.md``): 8 stop checks, 5 exit
runs, 3 exit headings. Checked against the user's file by
``tests/test_scm_modshops.py`` when ``SAEARTH_SA_INSTALL`` is set."""

SITES_BY_TYPE: Mapping[int, int] = STOCK_SHAPE.caps()
"""How many garages of each tuning type a map may have: the stock script's sites."""


@dataclass(frozen=True)
class Site:
    """One mod garage of the map, as the script sees it."""

    garage_type: int
    x: float
    y: float
    z: float
    """The stop point (and exit) inside the garage box, game coordinates."""
    heading: float
    """The heading the car leaves with (game degrees, 0 north, counter-clockwise)."""


@dataclass(frozen=True)
class PatchedScript:
    data: bytes
    headings: dict[int, float]
    """The exit heading written per garage type (types without a site keep the stock
    value and are left out)."""
    sites: dict[int, tuple[Site, ...]]
    """The sites per type, in script order."""


def _index(script: _reader.StreamedScript) -> dict[int, _reader.ReadInstruction]:
    return {ins.pos: ins for ins in script.code}


def check_shape(
    script: _reader.StreamedScript, data: bytes, shape: ModShopShape = STOCK_SHAPE
) -> list[str]:
    """What differs between the walked ``script`` (from ``data``) and ``shape``; empty
    when a patch at the shape's positions rewrites exactly the world points."""
    out: list[str] = []
    if len(data) != shape.size:
        out.append(f"{len(data)} bytes, measured {shape.size}")
    if shape.fingerprint is not None:
        got = hashlib.sha256(data).hexdigest()[:16]
        if got != shape.fingerprint:
            out.append(f"fingerprint {got}, measured {shape.fingerprint}")
    if script.main_jumps:
        out.append(f"{len(script.main_jumps)} jumps into the main part, measured none")
    at = _index(script)
    checks = set()
    exits = set(shape.exit_zeroing)
    for _, slots in shape.slots:
        for slot in slots:
            for pos in slot.checks:
                checks.add(pos)
                ins = at.get(pos)
                ops = ins.instruction.operands if ins is not None else ()
                if (
                    ins is None
                    or ins.opcode != OP_LOCATE_STOPPED_CHAR_IN_CAR_3D
                    or ops[0].tag != 0x02
                    or ops[0].value != PLAYER_PED
                    or not ins.triples
                    or ins.triples[0].operand != 1
                ):
                    out.append(f"no stop check of the player's car at {pos}")
            for pos, glob in zip(slot.exit, EXIT_GLOBALS, strict=True):
                exits.add(pos)
                ins = at.get(pos)
                if (
                    ins is None
                    or ins.opcode != OP_SET_VAR_FLOAT
                    or not ins.globals
                    or ins.globals[0].offset != glob
                    or len(ins.floats) != 1
                ):
                    out.append(f"no exit value for {glob} at {pos}")
    for pos, glob in zip(shape.exit_zeroing, EXIT_GLOBALS * 8, strict=False):
        ins = at.get(pos)
        if ins is None or ins.opcode != OP_SET_VAR_FLOAT or [f.value for f in ins.floats] != [0.0]:
            out.append(f"no zeroing of the exit at {pos}")
        elif not ins.globals or ins.globals[0].offset != glob:
            out.append(f"the zeroing at {pos} is not of {glob}")
    for _, pos in shape.headings:
        ins = at.get(pos)
        if ins is None or ins.opcode != OP_SET_CAR_HEADING or len(ins.floats) != 1:
            out.append(f"no exit heading at {pos}")
    # Nothing else in the script may hold a stop check or set the exit: a point the
    # patch does not know about would stay where the stock game has it.
    for ins in script.code:
        if ins.opcode == OP_LOCATE_STOPPED_CHAR_IN_CAR_3D and ins.pos not in checks:
            out.append(f"a stop check at {ins.pos} the shape does not list")
        elif (
            ins.opcode == OP_SET_VAR_FLOAT
            and ins.globals
            and ins.globals[0].offset in EXIT_GLOBALS
            and ins.pos not in exits
        ):
            out.append(f"an exit value at {ins.pos} the shape does not list")
    return out


def _group(sites: Sequence[Site], shape: ModShopShape) -> dict[int, tuple[Site, ...]]:
    caps = shape.caps()
    by_type: dict[int, list[Site]] = {}
    for s in sites:
        if s.garage_type not in caps:
            raise ModShopError(f"garage type {s.garage_type} is not a mod-shop type {sorted(caps)}")
        if not all(math.isfinite(v) for v in (s.x, s.y, s.z, s.heading)):
            raise ModShopError(f"site {s} is not a finite point")
        by_type.setdefault(s.garage_type, []).append(s)
    for t, group in by_type.items():
        if len(group) > caps[t]:
            raise ModShopError(
                f"{len(group)} garages of type {t}; the mod-shop script has {caps[t]} sites"
            )
    return {t: tuple(g) for t, g in by_type.items()}


def patch(
    data: bytes,
    sites: Sequence[Site],
    shape: ModShopShape = STOCK_SHAPE,
    *,
    name: str = SCRIPT_NAME,
) -> PatchedScript:
    """A copy of the mod-shop script ``data`` with the stop points, exits and exit
    headings of ``sites`` (in order per type: the first site of a type gives the type's
    heading); every site the map does not use gets ``UNUSED_POINT``. Only float values
    at the walked positions change; the size stays. ModShopError when the script is not
    of ``shape`` or the sites do not fit it."""
    try:
        script = _reader.read_streamed_bytes(name, data)
    except _w.WalkError as exc:
        raise ModShopError(f"walk check: {exc}") from exc
    problems = check_shape(script, data, shape)
    if problems:
        raise ModShopError("shape check: " + "; ".join(problems))
    grouped = _group(sites, shape)
    at = _index(script)
    out = bytearray(data)

    def put(pos: int, value: float) -> None:
        struct.pack_into("<f", out, pos, float(value))

    for t, slots in shape.slots:
        mine = grouped.get(t, ())
        for k, slot in enumerate(slots):
            point = (mine[k].x, mine[k].y, mine[k].z) if k < len(mine) else UNUSED_POINT
            for pos in slot.checks:
                for vpos, v in zip(at[pos].triples[0].value_pos, point, strict=True):
                    put(vpos, v)
            for pos, v in zip(slot.exit, point, strict=True):
                put(at[pos].floats[0].value_pos, v)
    headings: dict[int, float] = {}
    for t, pos in shape.headings:
        if grouped.get(t):
            h = round(grouped[t][0].heading % 360.0, 3)
            put(at[pos].floats[0].value_pos, h)
            headings[t] = h
    assert len(out) == len(data)
    return PatchedScript(bytes(out), headings, grouped)


def installed_script(install: str | Path) -> tuple[int, bytes]:
    """(streamed-table number, bytes) of CARMOD1 in the user's install (only read)."""
    folder = Path(install) / "data" / "script"
    return _reader.read_streamed_data(folder / "main.scm", folder / "script.img", SCRIPT_NAME)


def patch_installed(
    install: str | Path, sites: Sequence[Site], shape: ModShopShape = STOCK_SHAPE
) -> tuple[int, PatchedScript]:
    """``patch`` on the user's own CARMOD1: (its number in the streamed table, copy)."""
    try:
        number, data = installed_script(install)
    except (OSError, KeyError, _w.WalkError) as exc:
        raise ModShopError(f"cannot read {SCRIPT_NAME}: {exc}") from exc
    return number, patch(data, sites, shape)


def stock_stops(data: bytes, shape: ModShopShape = STOCK_SHAPE) -> list[tuple[float, float, float]]:
    """The stock stop points of the script ``data`` (each site once, in script order):
    where a garage's own building says a car stops in its box. ModShopError when the
    script is not of ``shape``."""
    try:
        script = _reader.read_streamed_bytes(SCRIPT_NAME, data)
    except _w.WalkError as exc:
        raise ModShopError(f"walk check: {exc}") from exc
    problems = check_shape(script, data, shape)
    if problems:
        raise ModShopError("shape check: " + "; ".join(problems))
    at = _index(script)
    return [at[slot.checks[0]].triples[0].value for _, slots in shape.slots for slot in slots]


@dataclass(frozen=True)
class Carried:
    """The patched script made ready for our main part (``carry``)."""

    code: bytes
    """The code, jumps still in the streamed form (minus the offset from its start)."""
    jumps: tuple[int, ...]
    """Positions of the jump values in ``code`` (all of them)."""
    inserts: tuple[int, ...]
    """Positions in the original script before which the flag clear went in."""

    def moved(self, pos: int) -> int:
        """Where position ``pos`` of the original script lies in ``code`` (an inserted
        clear counts as lying before the instruction it guards)."""
        return pos + INSTANCE_CLEAR_SIZE * sum(1 for q in self.inserts if q < pos)


def _clear_flag(flag: int) -> bytes:
    return struct.pack("<HBHBb", OP_SET_VAR_INT, 0x02, flag, 0x04, 0)


def carry(data: bytes, flag: int = G_INSTANCES, *, name: str = SCRIPT_NAME) -> Carried:
    """The streamed script ``data`` made ready to run as a main-part thread: a clear of
    global ``flag`` before each TERMINATE_THIS_SCRIPT, every jump retargeted to the
    moved instructions (a jump to a terminate lands on its clear). ModShopError when the
    script does not walk, jumps outside itself, or names a streamed script."""
    try:
        code = _w.walk(data)
        outer = _w.check_targets(code, 0)
    except _w.WalkError as exc:
        raise ModShopError(f"walk check: {exc}") from exc
    if outer:
        raise ModShopError(
            f"{name} jumps into the main part ({len(outer)} jumps); it cannot be carried"
        )
    named = sorted({f"{i.opcode:04X}" for i in code if i.opcode in STREAMED_ONLY})
    if named:
        raise ModShopError(f"{name} names a streamed script ({', '.join(named)})")
    inserts = tuple(i.pos for i in code if i.opcode == OP_TERMINATE_THIS_SCRIPT)
    if not inserts:
        raise ModShopError(f"{name} never ends itself; nothing would clear the instance flag")
    probe = Carried(b"", (), inserts)
    out = bytearray()
    jumps: list[int] = []
    for ins in code:
        if ins.opcode == OP_TERMINATE_THIS_SCRIPT:
            out += _clear_flag(flag)
        at = len(out)
        assert at == probe.moved(ins.pos) + (
            INSTANCE_CLEAR_SIZE if ins.opcode == OP_TERMINATE_THIS_SCRIPT else 0
        )
        raw = bytearray(data[ins.pos : ins.end])
        for vpos, target in ins.targets():
            rel = vpos - ins.pos
            struct.pack_into("<i", raw, rel, -probe.moved(-target))
            jumps.append(at + rel)
        out += raw
    assert len(out) == len(data) + INSTANCE_CLEAR_SIZE * len(inserts)
    return Carried(bytes(out), tuple(jumps), inserts)


# ---- our main.scm --------------------------------------------------------------------


@dataclass(frozen=True)
class ScriptGarage:
    name: str
    """The garage's name in the IPL (at most 7 characters, unique in the map)."""
    garage_type: int
    ipl_type: int
    """The type the IPL line carries; changed to ``garage_type`` at a new game."""


@dataclass(frozen=True)
class HeadingFix:
    """A site whose own heading differs from the one its kind leaves with."""

    x: float
    y: float
    z: float
    heading: float


@dataclass(frozen=True)
class ModShopScript:
    garages: tuple[ScriptGarage, ...]
    carried: Carried
    """The patched mod-shop script, carried in our main part (``carry``)."""
    fixes: tuple[HeadingFix, ...] = ()

    @staticmethod
    def reservations() -> list[Reservation]:
        return [Reservation(G_INSTANCES, G_BLOCK_END, "mod garages: running flag, area")]

    def validate(self) -> None:
        if not self.garages:
            raise ValueError("a mod-shop script needs at least one garage")
        names = [g.name.upper() for g in self.garages]
        if len(set(names)) != len(names):
            raise ValueError(f"mod garage names must be unique: {names}")
        for g in self.garages:
            if not 1 <= len(g.name) <= 7 or not g.name.isascii():
                raise ValueError(f"garage name {g.name!r} must be 1..7 ASCII characters")
            if g.garage_type not in SITES_BY_TYPE:
                raise ValueError(f"garage {g.name}: type {g.garage_type} is no mod-shop type")
        if not self.carried.code or not self.carried.inserts:
            raise ValueError("the carried mod-shop script is empty or never ends itself")
        for f in self.fixes:
            if not all(math.isfinite(v) for v in (f.x, f.y, f.z, f.heading)):
                raise ValueError(f"heading fix {f} is not finite")

    def startup_ops(self) -> Iterator[tuple[int, tuple[object, ...]]]:
        """(opcode, args) at a new game: each garage of its game type (the stock
        start-up's CHANGE_GARAGE_TYPE) and switched on."""
        for g in self.garages:
            if g.ipl_type != g.garage_type:
                yield OP_CHANGE_GARAGE_TYPE, (g.name.upper(), g.garage_type)
            yield OP_ACTIVATE_GARAGE, (g.name.upper(),)

    def emit_thread(self, asm: Assembler) -> None:
        """The thread (label ``mg_start``): every frame the stock start condition of
        main@60190 over our garages, starting the carried copy (``LABEL_START``) when
        none runs, then the heading fix; after it the carried copy itself. Locals: 0
        armed (the player was in an interior since the last check), 1 the car."""
        from saearth.scm.minimal import CarriedCode

        self._emit_watch(asm)
        # Every path of the thread above ends in a GOTO, and the copy ends with its own
        # TERMINATE_THIS_SCRIPT, so nothing runs into or out of it.
        asm.label(LABEL_START)
        asm.carry(CarriedCode(self.carried.code, self.carried.jumps))
        asm.label(LABEL_END)

    def _emit_watch(self, asm: Assembler) -> None:
        from saearth.scm.minimal import End, Global, Label, Local

        def if_(conds: list[tuple[int, tuple[Arg, ...]]], false: str, any_of: bool = False) -> None:
            n = len(conds)
            asm.op(OP_IF, 0 if n == 1 else (20 if any_of else 0) + n - 1)
            for op, args in conds:
                asm.op(op, *args)
            asm.op(OP_GOTO_IF_FALSE, Label(false))

        armed, car = Local(0), Local(1)
        asm.label("mg_start")
        asm.op(OP_SCRIPT_NAME, THREAD)
        asm.op(OP_SET_LVAR_INT, armed, 0)
        asm.label("mg_loop")
        asm.op(OP_WAIT, 0)
        if_([(OP_IS_PLAYER_PLAYING, (Global(PLAYER_CHAR),))], "mg_loop")
        names = [g.name.upper() for g in self.garages]
        for k in range(0, len(names), 8):
            chunk = names[k : k + 8]
            nxt = f"mg_c{k}"
            if_([(OP_IS_GARAGE_OPEN, (nm,)) for nm in chunk], nxt, any_of=True)
            asm.op(OP_GOTO, Label("mg_open"))
            asm.label(nxt)
        asm.op(OP_GOTO, Label("mg_fix"))
        asm.label("mg_open")
        if_([(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (Global(G_INSTANCES), 0))], "mg_fix")
        asm.op(OP_SET_VAR_INT, Global(G_INSTANCES), 1)
        asm.op(OP_START_NEW_SCRIPT, Label(LABEL_START), End())
        asm.label("mg_fix")
        if not self.fixes:
            asm.op(OP_GOTO, Label("mg_loop"))
            return
        asm.op(OP_GET_CHAR_AREA_VISIBLE, Global(PLAYER_PED), Global(G_AREA))
        if_([(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (Global(G_AREA), 0))], "mg_arm")
        if_([(OP_IS_INT_LVAR_EQUAL_TO_NUMBER, (armed, 1))], "mg_loop")
        # The first frame back outside: whatever happens next, disarm.
        asm.op(OP_SET_LVAR_INT, armed, 0)
        if_([(OP_IS_CHAR_IN_ANY_CAR, (Global(PLAYER_PED),))], "mg_loop")
        asm.op(OP_STORE_CAR_CHAR_IS_IN_NO_SAVE, Global(PLAYER_PED), car)
        for k, f in enumerate(self.fixes):
            nxt = f"mg_f{k}"
            if_(
                [
                    (
                        OP_LOCATE_CAR_3D,
                        (
                            car,
                            float(f.x),
                            float(f.y),
                            float(f.z),
                            FIX_REACH_M,
                            FIX_REACH_M,
                            FIX_REACH_M,
                            0,
                        ),
                    )
                ],
                nxt,
            )
            asm.op(OP_SET_CAR_HEADING_OUR, car, float(f.heading) % 360.0)
            asm.op(OP_SET_CAMERA_BEHIND_PLAYER)
            asm.op(OP_GOTO, Label("mg_loop"))
            asm.label(nxt)
        asm.op(OP_GOTO, Label("mg_loop"))
        asm.label("mg_arm")
        asm.op(OP_SET_LVAR_INT, armed, 1)
        asm.op(OP_GOTO, Label("mg_loop"))
