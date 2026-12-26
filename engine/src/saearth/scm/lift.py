"""Lift a stock side job out of the user's own main.scm at build time.

The stock side jobs (firefighter first) are mission blocks near the end of the user's
main.scm (docs/research/stock-side-jobs.md). They carry no world positions (the
firefighter asks the game's own road nodes for its fire spots, which on our maps are
our path nodes), so they can run on our maps as they are, apart from three kinds of
reference that point outside the block:

- **global variables**: the player (8, 12) and the mission flag (1636) stay where they
  are, and so does state a job shares with unmodified stock streamed scripts (the gym
  missions and the gym machines, ``JobSpec.keep``); everything else the job keeps at a
  stock offset is moved into our mission
  block (``saearth.scm.missions``): job state into the job's slot, the shared scratch
  values into the shared places;
- **jumps into the main part** (positive targets): the firefighter has one, the start
  of the small stock thread that shows the stats update after a job; it is pointed at
  our own copy (``SAEBKON``);
- jumps inside the block are negative (relative to its start) and stay as they are.

Everything is checked before a byte is changed, and anything unexpected refuses the
lift with a ``LiftError`` naming the check (the build then goes on without the job):

1. the file: exactly the San Andreas PC 1.0 US script this lifter was checked
   against (size and SHA-256); any other version or a modified file is refused;
2. the header: six segments, 43,800 bytes of globals, the mission table consistent;
3. the block: found by its script name (exactly one block holds it, and the table
   entry agrees), its size and SHA-256 prefix as measured;
4. the walk: every byte read as instructions, ending exactly at the block end, every
   inner jump on an instruction, the outer jumps exactly the expected ones;
5. the globals: exactly the expected set, each mapped; every patched place holds the
   expected old bytes.

Nothing here contains stock bytes or text: the job table below holds names, sizes,
hash prefixes and variable offsets (interop facts). The bytes are read from the
user's install while building and written only into the built map.
"""

from __future__ import annotations

import hashlib
import struct
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from saearth.scm import jobpatch as _jp
from saearth.scm import missions as _m
from saearth.scm import walk as _w
from saearth.scm.stock import StockScmError, parse_header, parse_missions

__all__ = [
    "JOBS",
    "KNOWN_SCRIPTS",
    "JobSpec",
    "LiftError",
    "Relocated",
    "lift_job",
    "lift_jobs_from_install",
    "relocate",
    "verify_script",
]

OP_SCRIPT_NAME = 0x03A4
GLOBAL_SPACE = 43_800

KNOWN_SCRIPTS: dict[str, tuple[int, str]] = {
    "601def3baae766ce6a23e2f0b9b48f6b33c9a64e2fc32eb4f22ddea8b868b0fa": (
        3_079_599,
        "San Andreas PC 1.0 US",
    ),
}
"""SHA-256 -> (size, version) of the main.scm files the lifter was checked against.
A fact about the owner's install; other copies of the same version have the same file."""

KEEP_GLOBALS = frozenset({8, 12, _m.MISSION_FLAG})
"""Stock offsets a lifted job keeps: the player, the player's ped, the mission flag."""

SHARED_GLOBALS: dict[int, int] = {
    52: _m.G_CONTROLLER_MODE,
    64: _m.G_TIMER_SCRATCH,
    100: _m.G_CITIES,
    292: _m.G_COORD_SCRATCH,
    296: _m.G_COORD_SCRATCH + 4,
    300: _m.G_COORD_SCRATCH + 8,
    736: _m.G_LAST_JOB_END,
    192: _m.G_SHARED_SCRATCH,
    224: _m.G_SHARED_SCRATCH + 4,
    276: _m.G_SHARED_SCRATCH + 8,
    280: _m.G_SHARED_SCRATCH + 12,
    284: _m.G_SHARED_SCRATCH + 16,
    288: _m.G_SHARED_SCRATCH + 20,
}
"""Stock scratch and shared values the jobs use, and where they live on our maps."""


class LiftError(ValueError):
    """A check of the lift failed; the message names it."""


@dataclass(frozen=True)
class JobSpec:
    name: str
    script_name: str
    """The block's ``SCRIPT_NAME``."""
    stock_index: int
    """The stock table index the block was measured at (checked, not trusted)."""
    size: int
    fingerprint: str
    """First 16 hex digits of the block's SHA-256."""
    title_key: str
    help_key: str
    private: tuple[tuple[int, int], ...]
    """(stock offset, bytes) of the job's own globals, in slot order."""
    models: tuple[int, ...] = ()
    """Vehicle models that start the job (with ``taxi`` and ``police``, any of)."""
    taxi: bool = False
    police: bool = False
    started: int | None = None
    """Stock offset of the job's "running" flag (in ``private``), if the trigger tests it."""
    model_titles: tuple[tuple[int, str], ...] = ()
    on_launch: tuple[tuple[int, int], ...] = ()
    """(stock offset, value) the stock trigger sets right after the launch."""
    shared: frozenset[int] = field(default_factory=frozenset)
    """Stock offsets of ``SHARED_GLOBALS`` the job uses."""
    externals: Mapping[int, str] = field(default_factory=dict)
    """Stock main-part jump targets -> our label."""
    progress: int = 1
    """Points of its ``PLAYER_MADE_PROGRESS`` calls (measured; checked)."""
    model_table: int = 0
    """Model-table entries the block names (taxi: entry 135); the map must carry them."""
    patch: str | None = None
    """Name of the map-data patch (``saearth.scm.jobpatch.PATCHES``)."""
    launch: str = "vehicle"
    """How the job starts: ``vehicle`` (the launcher's vehicle trigger), ``request``
    (a stock object script asks for it through a global, which our own watcher answers:
    the betting machine, ``saearth.scm.economy``) or ``room`` (on foot in a stock
    interior room, our copy of the stock thread that starts it: the gyms,
    ``saearth.scm.gyms``)."""
    state_of: str | None = None
    """The job whose slot holds this one's state (None: its own). The three gym
    missions share one state, so all three map it into one slot."""
    uses: frozenset[int] | None = None
    """The offsets of ``private`` this block uses (None: all of them), for a state
    several blocks share."""
    keep: frozenset[int] = field(default_factory=frozenset)
    """Stock offsets the block keeps besides the player and the mission flag, because
    unmodified stock streamed scripts share them there (``layout.GYM_SHARED``)."""

    def global_map(self) -> dict[int, int]:
        out = {k: SHARED_GLOBALS[k] for k in self.shared}
        number = _m.JOB_NUMBERS[self.state_of or self.name]
        at = self.state_start()
        for off, size in self.private:
            out[off] = at
            at += size
        if at > _m.job_slot(number) + _m.SLOT_SIZE:
            raise LiftError(f"{self.name}: its state does not fit its slot")
        return out

    def state_start(self) -> int:
        """Where the job's state begins in the mission block."""
        return _m.job_slot(_m.JOB_NUMBERS[self.state_of or self.name]) + _m.SLOT_STATE

    def state_end(self) -> int:
        return self.state_start() + sum(size for _, size in self.private)

    def expected_globals(self) -> set[tuple[int, int]]:
        """Every (offset, bytes) the job's block must use: its own, shared and kept
        globals (the player and the mission flag may or may not appear)."""
        own = {p for p in self.private if self.uses is None or p[0] in self.uses}
        return {(k, 4) for k in self.shared | self.keep} | own

    def stock_globals(self) -> tuple[tuple[int, int], ...]:
        """The kept stock offsets as merged (start, end) spans."""
        out: list[tuple[int, int]] = []
        for k in sorted(self.keep):
            if out and out[-1][1] == k:
                out[-1] = (out[-1][0], k + 4)
            else:
                out.append((k, k + 4))
        return tuple(out)

    def trigger(self) -> _m.VehicleTrigger | None:
        if self.launch != "vehicle":
            return None
        gmap = self.global_map()
        return _m.VehicleTrigger(
            title_key=self.title_key,
            help_key=self.help_key,
            models=self.models,
            taxi=self.taxi,
            police=self.police,
            started_global=None if self.started is None else gmap[self.started],
            model_titles=self.model_titles,
            on_launch=tuple((gmap[off], v) for off, v in self.on_launch),
        )


def _words(*offsets: int) -> tuple[tuple[int, int], ...]:
    return tuple((o, 4) for o in offsets)


GYM_STATE = _words(172, 32608, 32612, 32616, 32620, 32624, 32628, 32632)
"""The gym missions' shared state at its stock offsets, in slot order."""
GYM_KEEP = frozenset({9648, 21380, 21384, 21388, 21392, 21396})
"""Stock gym state the gym machine scripts share (``layout.GYM_SHARED``)."""


JOBS: dict[str, JobSpec] = {
    "firefighter": JobSpec(
        name="firefighter",
        script_name="FIRETRU",
        stock_index=123,
        size=11_394,
        fingerprint="4e656b875d4758df",
        models=(407,),
        title_key="FIRE_M",
        help_key=_m.TEXT_FIRE_HELP,
        started=596,
        # running, help stage, completed (1, then 2 once the reward text showed),
        # level, fires out, the timer, two zone-name text variables, two counters
        private=(
            *_words(596, 600, 5956, 32852, 32856, 32860),
            (32864, 8),
            (32872, 8),
            *_words(32880, 32884),
        ),
        shared=frozenset({52, 64, 100, 292, 296, 300, 736}),
        externals={98073: "mj_backon"},
    ),
    "vigilante": JobSpec(
        name="vigilante",
        script_name="COPCAR",
        stock_index=124,
        size=19_361,
        fingerprint="855756c2877a512c",
        # any police vehicle or the Hunter; the title by vehicle as the stock trigger
        models=(425,),
        police=True,
        title_key="COP_M",
        model_titles=((425, "COP_M3"), (415, "COP_M2")),
        help_key=_m.TEXT_COP_HELP,
        private=(
            *_words(444, 448, 452, 456, 460, 464, 468, 472, 1664, 5952),
            *_words(13584, 13616, 13620, 32888, 32892, 32896),
            (32900, 8),
            *_words(32908),
        ),
        shared=frozenset({52, 64, 100, 192, 276, 280, 284, 288, 292, 296, 300, 736}),
    ),
    "paramedic": JobSpec(
        name="paramedic",
        script_name="AMBULAN",
        stock_index=122,
        size=15_080,
        fingerprint="9807a964eb23aae0",
        models=(416,),
        title_key="AMBUL_M",
        help_key=_m.TEXT_MEDIC_HELP,
        started=592,
        private=_words(592, 1648, 5948, 32840, 32844, 32848),
        shared=frozenset({52, 100, 736}),
        externals={98073: "mj_backon"},
        patch="hospitals",
    ),
    "taxi": JobSpec(
        name="taxi",
        script_name="TAXIODD",
        stock_index=121,
        size=19_257,
        fingerprint="166c70a38304613d",
        taxi=True,
        title_key="TAXI_M",
        help_key=_m.TEXT_TAXI_HELP,
        started=728,
        on_launch=((728, 1),),
        private=_words(720, 728, 732, 1644, 5964, *range(32792, 32840, 4)),
        shared=frozenset({52, 224, 736}),
        model_table=136,
        patch="destinations",
    ),
    # The stock horse-race betting screen (Inside Track). The betting machine's own
    # streamed script (OTB_SCRIPT, on model-table entry 6) asks for it by setting
    # global 2832 to 4; our watcher launches this block (docs/spikes/72). Its only
    # state of the stock script's is the current language (616), read for the text
    # scale; our watcher writes it into the slot before each launch.
    "betting": JobSpec(
        name="betting",
        script_name="OTB",
        stock_index=7,
        size=14_474,
        fingerprint="9bd61782e2897247",
        title_key="",
        help_key="",
        private=_words(616),
        shared=frozenset({64, 276, 280, 284}),
        progress=0,
        launch="request",
    ),
    # The stock gyms' fighting-style missions (saearth.scm.gyms): each runs while the
    # player is in its gym room, the trainer teaches the style once the muscle stat is
    # high enough and the trainer is beaten. They work only inside the stock gym
    # interiors (every position they name is in the room), make no call into the main
    # part and share one state: which style the player last learned (stock 32620,
    # 32624, 32628, read by all three), a "progress given" flag each (32612, 32616,
    # 32632), a flag only GYMLS clears (32608) and the area scratch 172. 9648 and
    # 21380..21396 stay where they are: the stock gym machine scripts share them.
    "gym_ls": JobSpec(
        name="gym_ls",
        script_name="GYMLS",
        stock_index=114,
        size=6_247,
        fingerprint="aed7b535f208e766",
        title_key="",
        help_key="",
        private=GYM_STATE,
        uses=frozenset({172, 32608, 32612, 32620, 32624, 32628}),
        keep=GYM_KEEP,
        state_of="gym_ls",
        launch="room",
    ),
    "gym_sf": JobSpec(
        name="gym_sf",
        script_name="GYMSF",
        stock_index=115,
        size=5_703,
        fingerprint="763888e90fd79066",
        title_key="",
        help_key="",
        private=GYM_STATE,
        uses=frozenset({172, 32616, 32620, 32624, 32628}),
        keep=GYM_KEEP,
        state_of="gym_ls",
        launch="room",
    ),
    "gym_lv": JobSpec(
        name="gym_lv",
        script_name="GYMLV",
        stock_index=116,
        size=5_577,
        fingerprint="f95929c3d4445cc8",
        title_key="",
        help_key="",
        private=GYM_STATE,
        uses=frozenset({172, 32620, 32624, 32628, 32632}),
        shared=frozenset({292, 296, 300}),
        keep=GYM_KEEP,
        state_of="gym_ls",
        launch="room",
    ),
}


@dataclass(frozen=True)
class Relocated:
    block: bytes
    externals: tuple[tuple[int, int, str], ...]
    """(value position, old target, label) still to resolve."""
    patched: int
    """Number of global operands rewritten."""
    locals_used: int
    globals_used: tuple[tuple[int, int], ...]


def verify_script(data: bytes, known: Mapping[str, tuple[int, str]] = KNOWN_SCRIPTS) -> str:
    """The version name of a known main.scm; LiftError for anything else."""
    digest = hashlib.sha256(data).hexdigest()
    hit = known.get(digest)
    if hit is None or hit[0] != len(data):
        raise LiftError(
            f"file check: main.scm is {len(data)} bytes, SHA-256 {digest[:16]}..., not a "
            "script this lifter was checked against (San Andreas PC 1.0 US only)"
        )
    return hit[1]


def relocate(
    block: bytes,
    global_map: Mapping[int, int],
    keep: frozenset[int] | set[int],
    external_map: Mapping[int, str],
) -> Relocated:
    """The block with its global references moved by ``global_map`` (offsets in
    ``keep`` stay) and its main-part jumps listed for ``external_map``. Refuses a block
    that does not walk cleanly, a global neither kept nor mapped, a text or array
    reference that would straddle a mapping, or an unexpected main-part jump."""
    try:
        code = _w.walk(block)
        outer = _w.check_targets(code, 0)
    except _w.WalkError as exc:
        raise LiftError(f"walk check: {exc}") from exc
    out = bytearray(block)
    externals = []
    for vpos, target in outer:
        label = external_map.get(target)
        if label is None:
            raise LiftError(f"jump check: unexpected jump into the main part, to {target}")
        externals.append((vpos, target, label))
    patched = 0
    used: set[tuple[int, int]] = set()
    for vpos, offset, size in _w.global_refs(code):
        if offset in keep:
            used.add((offset, offset + size))
            continue
        new = global_map.get(offset)
        if new is None:
            raise LiftError(f"global check: global {offset} is neither kept nor mapped")
        old = struct.pack("<H", offset)
        if bytes(out[vpos : vpos + 2]) != old:
            raise LiftError(f"patch check: bytes at {vpos} are not global {offset}")
        out[vpos : vpos + 2] = struct.pack("<H", new)
        patched += 1
        used.add((new, new + size))
    return Relocated(
        bytes(out),
        tuple(externals),
        patched,
        _w.highest_local(code) + 1,
        tuple(sorted(used)),
    )


def _find_block(data: bytes, spec: JobSpec) -> tuple[int, int]:
    try:
        header = parse_header(data)
        table = parse_missions(data)
    except StockScmError as exc:
        raise LiftError(f"header check: {exc}") from exc
    if header.global_space != GLOBAL_SPACE:
        raise LiftError(f"header check: {header.global_space} bytes of globals, not {GLOBAL_SPACE}")
    if table.exclusive != 0:
        raise LiftError("header check: the script has exclusive missions")
    # The name up to its first NUL: the stock compiler left other bytes after a short
    # name (the betting block's "OTB"); the game reads only up to the NUL.
    name = spec.script_name.encode()
    needle = struct.pack("<H", OP_SCRIPT_NAME) + b"\x09" + name + (b"\0" if len(name) < 8 else b"")
    hits = []
    for k in range(len(table.offsets)):
        start, end = table.block(k)
        if data.find(needle, start, end) >= 0:
            hits.append(k)
    if len(hits) != 1:
        raise LiftError(
            f"block check: {len(hits)} mission blocks name themselves {spec.script_name}, not 1"
        )
    k = hits[0]
    if k != spec.stock_index:
        raise LiftError(
            f"block check: {spec.script_name} is mission {k}, measured as {spec.stock_index}"
        )
    start, end = table.block(k)
    if end - start != spec.size:
        raise LiftError(f"block check: {spec.script_name} is {end - start} bytes, not {spec.size}")
    digest = hashlib.sha256(data[start:end]).hexdigest()[:16]
    if digest != spec.fingerprint:
        raise LiftError(
            f"block check: {spec.script_name} fingerprint {digest}, not {spec.fingerprint}"
        )
    return start, end


def lift_job(
    data: bytes,
    spec: JobSpec,
    known: Mapping[str, tuple[int, str]] = KNOWN_SCRIPTS,
    map_data: _jp.JobMapData | None = None,
) -> _m.MissionEntry:
    """The job's block from the user's main.scm ``data``, relocated for our script and,
    for a job that names stock places, patched with ``map_data`` (``saearth.scm.jobpatch``)."""
    version = verify_script(data, known)
    start, end = _find_block(data, spec)
    block = data[start:end]
    try:
        code = _w.walk(block)
    except _w.WalkError as exc:
        raise LiftError(f"walk check: {exc}") from exc
    names = [i for i in code if i.opcode == OP_SCRIPT_NAME]
    if not names or names[0].operands[0].value != spec.script_name:
        raise LiftError(f"block check: the first script name is not {spec.script_name}")
    found = {(off, size) for _, off, size in _w.global_refs(code)}
    expected = spec.expected_globals()
    kept = {(k, 4) for k in KEEP_GLOBALS}
    if not expected <= found or not found <= expected | kept:
        extra = sorted(found - expected - kept)
        missing = sorted(expected - found)
        raise LiftError(f"global check: unexpected {extra}, missing {missing}")
    progress = 0
    for i in code:
        if i.opcode == _jp.OP_PLAYER_MADE_PROGRESS:
            points = i.operands[0].value
            if not isinstance(points, int):
                raise LiftError("block check: a progress call with a variable amount")
            progress += points
    if progress != spec.progress:
        raise LiftError(f"block check: {progress} progress points, measured {spec.progress}")
    text: tuple[tuple[str, str], ...] = ()
    patch_note = ""
    if spec.patch is not None:
        if map_data is None:
            raise LiftError(f"map check: {spec.name} needs map data ({spec.patch})")
        if map_data.model_table < spec.model_table:
            raise LiftError(
                f"map check: {spec.name} needs the stock model table ({spec.model_table} "
                f"entries), the map's script has {map_data.model_table}"
            )
        patched, text, patch_note = _jp.PATCHES[spec.patch](block, code, map_data)
        block = bytes(patched)
    moved = relocate(block, spec.global_map(), KEEP_GLOBALS | spec.keep, spec.externals)
    number = _m.JOB_NUMBERS[spec.name]
    return _m.MissionEntry(
        id=f"job.{spec.name}",
        number=number,
        block=moved.block,
        externals=moved.externals,
        locals_used=moved.locals_used,
        trigger=spec.trigger(),
        source=(
            f"lifted {spec.script_name} (stock mission {spec.stock_index}, {spec.size} bytes, "
            f"{moved.patched} globals moved, {len(moved.externals)} main jump"
            f"{'; ' + patch_note if patch_note else ''}) from the user's {version} main.scm"
        ),
        globals_used=moved.globals_used,
        progress=progress,
        text=text,
        stock_globals=spec.stock_globals(),
    )


def lift_jobs_from_install(
    install: Path,
    names: list[str] | tuple[str, ...],
    map_data: _jp.JobMapData | None = None,
) -> tuple[list[_m.MissionEntry], list[str]]:
    """(entries, notes): every wanted job that lifts; a note per job that does not."""
    notes: list[str] = []
    entries: list[_m.MissionEntry] = []
    path = Path(install) / "data" / "script" / "main.scm"
    try:
        data = path.read_bytes()
    except OSError as exc:
        return [], [f"side jobs: cannot read the user's main.scm ({exc.strerror})"]
    for name in names:
        spec = JOBS.get(name)
        if spec is None:
            notes.append(f"side jobs: {name} cannot be lifted yet (known: {sorted(JOBS)})")
            continue
        try:
            entries.append(lift_job(data, spec, map_data=map_data))
        except LiftError as exc:
            notes.append(f"side jobs: {name} not lifted, {exc}")
    return entries, notes
