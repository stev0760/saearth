"""Map-data patches of the lifted side jobs that name stock places (docs/spikes/56).

The firefighter and the vigilante pick their places from the game's road nodes and
need no patch. Two jobs carry stock positions inline:

- **paramedic** (stock ``AMBULAN``): eight hospitals. When the job starts it measures
  the distance from the player to each of them (16 distance commands: one set per
  "cities unlocked" stage; with stat 181 at 4 the last set, all eight, is used), keeps
  the nearest as a number 1..8 and a switch on that number sets three things: the
  drop-off point where the ambulance must stop (and its blip), the point the patients
  walk to, and a box (min x, max x, min y, max y) that clamps where patients appear.
  The switch's default case repeats hospital 1. The patch writes our map's hospitals
  (the hospital respawn picks) into those 16 distance triples and nine groups of ten
  floats: drop-off on the nearest street, walk-to point at the respawn point, the box
  the whole map. With fewer than eight hospitals they repeat in order (the nearest
  choice then picks among ours only); a map with none refuses.
- **taxi** (stock ``TAXIODD``): 118 destination entries in five pools (34 Los Santos,
  45 Las Venturas, 27 San Fierro, 5 Bone County, 2 Tierra Robada, plus each switch's
  default repeating an entry; 113 text keys). Each entry prints its text key and sets
  the destination's x, y, z. Which pool is used depends on the stock zone the player
  is in (``IS_CHAR_IN_ZONE`` with eight stock labels, two tests each); a generated map
  has none of those zones, so no pool would ever be chosen. The patch points the Los
  Santos test at the whole-map zone ``SAN_AND`` (which the game always has), so the
  Los Santos pool is the one used, and fills its 34 entries (and, for safety, every
  other) with our destinations and our own text keys. The nine Pay 'n' Spray blips the
  job shows for a damaged taxi get our map's Pay 'n' Spray positions. A map with no
  destination or no Pay 'n' Spray refuses.

Every patched place is found by structure (command, locals, operand types) and the
counts must be the measured ones; anything else refuses with a ``LiftError``.
"""

from __future__ import annotations

import struct
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from saearth.scm import walk as _w

__all__ = [
    "PATCHES",
    "TAXI_POOL",
    "Destination",
    "Hospital",
    "JobMapData",
    "destination_key",
]

OP_PLAYER_MADE_PROGRESS = 0x030C
OP_SET_LVAR_FLOAT = 0x0007
OP_GOTO = 0x0002
OP_PRINT_NOW = 0x00BC
OP_IS_CHAR_IN_ZONE = 0x0154
OP_ADD_SPRITE_BLIP_FOR_COORD = 0x02A8
OP_GET_DISTANCE_BETWEEN_COORDS_3D = 0x050A
OP_SWITCH_START = 0x0871
OP_SWITCH_CONTINUED = 0x0872

HOSPITAL_SLOTS = 8
TAXI_ENTRIES = 118
TAXI_KEYS = 113
TAXI_POOL = 34
"""Entries of the pool the patched job uses (stock Los Santos)."""
TAXI_ZONES = {"LA": 2, "VE": 2, "SF": 2, "RED": 2, "FLINTC": 2, "WHET": 2, "ROBAD": 2, "BONE": 2}
TAXI_SPRAYS = 9
SPRITE_SPRAY = 63
WHOLE_MAP_ZONE = "SAN_AND"
DESTINATION_PREFIX = "SAET"


@dataclass(frozen=True)
class Hospital:
    drop: tuple[float, float, float]
    """Where the ambulance stops (on the street in front)."""
    door: tuple[float, float, float]
    """Where the patients walk to (the respawn point outside the door)."""


@dataclass(frozen=True)
class Destination:
    name: str
    """Shown in the fare text (map data, sanitised by the caller)."""
    x: float
    y: float
    z: float


@dataclass(frozen=True)
class JobMapData:
    hospitals: tuple[Hospital, ...] = ()
    destinations: tuple[Destination, ...] = ()
    sprays: tuple[tuple[float, float, float], ...] = ()
    box: tuple[float, float, float, float] = (-2950.0, 2950.0, -2950.0, 2950.0)
    """min x, max x, min y, max y of the playable map."""
    model_table: int = 0
    """Entries of the model-name table the map's script carries."""
    zone_labels: frozenset[str] = frozenset()
    """The map's own zone labels (none may be a stock taxi zone label)."""


def destination_key(index: int) -> str:
    return f"{DESTINATION_PREFIX}{index:03d}"


def _fail(message: str) -> ValueError:
    """A ``saearth.scm.lift.LiftError`` (imported late: lift imports this module)."""
    from saearth.scm.lift import LiftError as _LiftError

    return _LiftError(message)


def _set_float(block: bytearray, op: _w.Operand, value: float) -> None:
    if op.tag != 0x06 or block[op.pos] != 0x06:
        raise _fail(f"patch check: no float at {op.pos}")
    struct.pack_into("<f", block, op.pos + 1, float(value))


def _set_label8(block: bytearray, op: _w.Operand, text: str) -> None:
    raw = text.encode("ascii")
    if op.tag != 0x09 or block[op.pos] != 0x09 or not 1 <= len(raw) <= 7:
        raise _fail(f"patch check: no 8-byte text at {op.pos}")
    block[op.pos + 1 : op.pos + 9] = raw.ljust(8, b"\x00")


def _is_local(op: _w.Operand, index: int) -> bool:
    return op.tag == 0x03 and op.value == index


def _at(code: Sequence[_w.Instruction]) -> dict[int, int]:
    return {ins.pos: k for k, ins in enumerate(code)}


def patch_hospitals(
    block: bytes, code: Sequence[_w.Instruction], data: JobMapData
) -> tuple[bytearray, tuple[tuple[str, str], ...], str]:
    if not data.hospitals:
        raise _fail("map check: paramedic needs at least one hospital (hospital respawn picks)")
    out = bytearray(block)
    pick = [data.hospitals[k % len(data.hospitals)] for k in range(HOSPITAL_SLOTS)]
    # The distance to each hospital: player x y z (locals 201..203), the hospital, the
    # result into local 203 + slot.
    distances = 0
    for ins in code:
        o = ins.operands
        if ins.opcode != OP_GET_DISTANCE_BETWEEN_COORDS_3D or len(o) != 7:
            continue
        if not all(_is_local(o[k], 201 + k) for k in range(3)):
            continue
        if not all(x.tag == 0x06 for x in o[3:6]) or o[6].tag != 0x03:
            raise _fail(f"patch check: hospital distance at {ins.pos} has another shape")
        slot = int(o[6].value) - 203  # type: ignore[arg-type]
        if not 1 <= slot <= HOSPITAL_SLOTS:
            raise _fail(f"patch check: hospital distance at {ins.pos} into slot {slot}")
        for k in range(3):
            _set_float(out, o[3 + k], pick[slot - 1].drop[k])
        distances += 1
    if distances != 16:
        raise _fail(f"patch check: {distances} hospital distances, measured 16")
    # The switch on the nearest hospital's number (local 213).
    switches = [
        k
        for k, ins in enumerate(code)
        if ins.opcode == OP_SWITCH_START and _is_local(ins.operands[0], 213)
    ]
    if len(switches) != 1:
        raise _fail(f"patch check: {len(switches)} hospital switches, measured 1")
    k0 = switches[0]
    first, cont = code[k0], code[k0 + 1]
    if first.operands[1].value != HOSPITAL_SLOTS or cont.opcode != OP_SWITCH_CONTINUED:
        raise _fail("patch check: the hospital switch has another shape")
    cases: dict[int, int] = {}
    pairs = list(first.operands[4:]) + list(cont.operands)
    for v, lab in zip(pairs[0::2], pairs[1::2], strict=True):
        if isinstance(v.value, int) and isinstance(lab.value, int) and 1 <= v.value <= 8:
            cases[v.value] = -lab.value
    target0 = first.operands[3].value
    if not isinstance(target0, int):
        raise _fail("patch check: the hospital switch has another shape")
    default = -target0
    if sorted(cases) != list(range(1, HOSPITAL_SLOTS + 1)):
        raise _fail("patch check: the hospital switch does not list hospitals 1..8")
    where = _at(code)
    want = (167, 168, 169, 173, 174, 175, 197, 198, 199, 200)
    groups = 0
    for slot, target in [*sorted(cases.items()), (1, default)]:
        at = where.get(target)
        run = code[at : at + 11] if at is not None else []
        if len(run) != 11 or run[10].opcode != OP_GOTO:
            raise _fail(f"patch check: hospital case {slot} has another shape")
        h = pick[slot - 1]
        values = (*h.drop, *h.door, *data.box)
        for ins, local, value in zip(run[:10], want, values, strict=True):
            if ins.opcode != OP_SET_LVAR_FLOAT or not _is_local(ins.operands[0], local):
                raise _fail(f"patch check: hospital case {slot} has another shape")
            _set_float(out, ins.operands[1], value)
        groups += 1
    note = (
        f"{len(data.hospitals)} hospitals in its {HOSPITAL_SLOTS} slots, "
        f"{distances} distances and {groups} cases patched"
    )
    return out, (), note


def patch_destinations(
    block: bytes, code: Sequence[_w.Instruction], data: JobMapData
) -> tuple[bytearray, tuple[tuple[str, str], ...], str]:
    if not data.destinations:
        raise _fail("map check: taxi needs at least one named destination")
    if not data.sprays:
        raise _fail("map check: taxi needs a Pay 'n' Spray for its damaged-taxi blips")
    clash = sorted(set(TAXI_ZONES) & data.zone_labels)
    if clash:
        raise _fail(f"map check: the map has zones labelled {clash}, as stock taxi zones")
    out = bytearray(block)
    dests = list(data.destinations[:TAXI_POOL])
    # Destination entries: PRINT_NOW <key>, then locals 121, 122, 123 set to floats.
    entries = []
    for k, ins in enumerate(code):
        key = ins.operands[0].value if ins.opcode == OP_PRINT_NOW and ins.operands else None
        if not (isinstance(key, str) and key.startswith("TX_") and ins.operands[0].tag == 9):
            continue
        run = code[k + 1 : k + 4]
        if len(run) == 3 and all(
            r.opcode == OP_SET_LVAR_FLOAT
            and _is_local(r.operands[0], 121 + j)
            and r.operands[1].tag == 0x06
            for j, r in enumerate(run)
        ):
            entries.append((ins, run))
    keys: list[str] = []
    for ins, _ in entries:
        if ins.operands[0].value not in keys:
            keys.append(str(ins.operands[0].value))
    if len(entries) != TAXI_ENTRIES or len(keys) != TAXI_KEYS:
        raise _fail(
            f"patch check: {len(entries)} taxi destinations with {len(keys)} keys, "
            f"measured {TAXI_ENTRIES} and {TAXI_KEYS}"
        )
    if not all(k.startswith("TX_LS") for k in keys[:TAXI_POOL]):
        raise _fail("patch check: the first taxi pool is not the one the patch uses")
    for ins, run in entries:
        j = keys.index(str(ins.operands[0].value)) % len(dests)
        _set_label8(out, ins.operands[0], destination_key(j))
        d = dests[j]
        for r, value in zip(run, (d.x, d.y, d.z), strict=True):
            _set_float(out, r.operands[1], value)
    # Zone tests: the Los Santos test becomes the whole map.
    zones = Counter(
        str(ins.operands[1].value)
        for ins in code
        if ins.opcode == OP_IS_CHAR_IN_ZONE and ins.operands[1].tag == 9
    )
    if dict(zones) != TAXI_ZONES:
        raise _fail(f"patch check: taxi zone tests {dict(zones)}, measured {TAXI_ZONES}")
    for ins in code:
        if ins.opcode == OP_IS_CHAR_IN_ZONE and ins.operands[1].value == "LA":
            _set_label8(out, ins.operands[1], WHOLE_MAP_ZONE)
    # The Pay 'n' Spray blips.
    blips = [
        ins
        for ins in code
        if ins.opcode == OP_ADD_SPRITE_BLIP_FOR_COORD
        and all(o.tag == 0x06 for o in ins.operands[:3])
    ]
    if len(blips) != TAXI_SPRAYS or any(b.operands[3].value != SPRITE_SPRAY for b in blips):
        raise _fail(f"patch check: {len(blips)} taxi spray blips, measured {TAXI_SPRAYS}")
    for n, ins in enumerate(blips):
        spot = data.sprays[n % len(data.sprays)]
        for k in range(3):
            _set_float(out, ins.operands[k], spot[k])
    text = tuple((destination_key(j), f"Take me to {d.name}.") for j, d in enumerate(dests))
    note = (
        f"{len(dests)} destinations in {TAXI_ENTRIES} entries, the Los Santos zone test "
        f"on {WHOLE_MAP_ZONE}, {len(data.sprays)} Pay 'n' Spray for {TAXI_SPRAYS} blips"
    )
    return out, text, note


PatchFn = Callable[
    [bytes, Sequence[_w.Instruction], JobMapData],
    tuple[bytearray, tuple[tuple[str, str], ...], str],
]
PATCHES: dict[str, PatchFn] = {
    "hospitals": patch_hospitals,
    "destinations": patch_destinations,
}
