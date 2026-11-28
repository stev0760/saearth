"""Pickups, collectibles and unique stunt jumps made by our own main.scm at a new game.

The stock game creates its free-roam world once, at a new game, from a mission of its
story script (INITIAL): weapon, armour and bribe pickups, the 50 snapshots, horseshoes
and oysters, and the 70 unique stunt jumps (docs/research/pickups-and-collectibles.md).
Our script does the same from the map's pickup layer, with the same commands, so the
game's own code collects, counts, pays and regenerates them:

    CREATE_PICKUP (0213)            model type x y z -> handle
    CREATE_PICKUP_WITH_AMMO (032B)  model type ammo x y z -> handle
    CREATE_SNAPSHOT_PICKUP (0958)   x y z -> handle
    CREATE_HORSESHOE_PICKUP (0959)  x y z -> handle
    CREATE_OYSTER_PICKUP (095A)     x y z -> handle
    ADD_STUNT_JUMP (0814)           start centre xyz, start half-size xyz,
                                    landing centre xyz, landing half-size xyz,
                                    camera xyz, reward

Argument layouts as the user's own stock script writes them (read by a throwaway decode
of their main.scm; nothing of it is kept): stock weapons are 032B with type 15 and an
ammo count, armour and bribes 0213 type 15, the collectibles three floats and a global,
the stunt jumps fifteen floats and an int, the second and fourth triples being half
sizes (the stock ones are 2 to 3 m for the start box, 5 to 18 m for the landing).

Type 15 is the game's "on street, slow" pickup: it comes back a while after being
collected (gta-reversed ``CPickup::Update``: 36 s for most models, 30 s for bribes;
measured in game in docs/spikes/25-pickups-in-game.md). Pickups take the game's model
ids, never the main script's model-name table, so they need none of the user's stock
tables.

Every handle goes to one scratch global (``PICKUP_HANDLE``); nothing reads it back.
"""

from __future__ import annotations

import math
import struct
from collections.abc import Sequence
from dataclasses import dataclass, field

__all__ = [
    "COLLECTIBLE_OPCODES",
    "MAX_PICKUPS",
    "MAX_STUNT_JUMPS",
    "OP_ADD_STUNT_JUMP",
    "OP_CREATE_PICKUP",
    "OP_CREATE_PICKUP_WITH_AMMO",
    "PICKUP_HANDLE",
    "PICKUP_ON_STREET_SLOW",
    "Collectible",
    "PickupScript",
    "ScriptPickup",
    "StuntJump",
    "read_pickup_script",
]

OP_CREATE_PICKUP = 0x0213
OP_CREATE_PICKUP_WITH_AMMO = 0x032B
OP_CREATE_SNAPSHOT_PICKUP = 0x0958
OP_CREATE_HORSESHOE_PICKUP = 0x0959
OP_CREATE_OYSTER_PICKUP = 0x095A
OP_ADD_STUNT_JUMP = 0x0814
COLLECTIBLE_OPCODES = {
    "snapshot": OP_CREATE_SNAPSHOT_PICKUP,
    "horseshoe": OP_CREATE_HORSESHOE_PICKUP,
    "oyster": OP_CREATE_OYSTER_PICKUP,
}
PICKUP_ON_STREET_SLOW = 15
"""The pickup type the stock script gives its free-roam pickups."""
PICKUP_TYPES = frozenset({2, 3, 15})
"""Types this writer accepts: on street, once, on street slow."""
MAX_PICKUPS = 620
"""The game's pickup array (gta-reversed ``MAX_NUM_PICKUPS``), shared by every pickup
including the collectibles."""
MAX_STUNT_JUMPS = 256
"""The game's stunt jump pool (gta-reversed ``STUNT_JUMP_COUNT``)."""
PICKUP_HANDLE = 28
"""Global variable that receives each new pickup's handle (own scratch slot, next to
the car generator and blip slots)."""
COORD_LIMIT = 4095.0
"""Pickup positions are stored as 16-bit eighths of a metre (``CompressedVector``)."""


def _finite(*values: float) -> bool:
    return all(math.isfinite(v) for v in values)


@dataclass(frozen=True)
class ScriptPickup:
    """One pickup: a weapon (its model id and ammo) or an item model (armour, bribe,
    health, adrenaline, parachute: ammo 0)."""

    model_id: int
    x: float
    y: float
    z: float
    ammo: int = 0
    type: int = PICKUP_ON_STREET_SLOW

    def validate(self) -> None:
        if not 1 <= self.model_id <= 19999:
            raise ValueError(f"pickup model {self.model_id} is not a model id")
        if self.type not in PICKUP_TYPES:
            raise ValueError(f"pickup type {self.type} is not one of {sorted(PICKUP_TYPES)}")
        if not 0 <= self.ammo <= 99999:
            raise ValueError(f"pickup ammo {self.ammo} is out of range")
        if not _finite(self.x, self.y, self.z) or max(abs(self.x), abs(self.y), abs(self.z)) > (
            COORD_LIMIT
        ):
            raise ValueError(f"pickup position {(self.x, self.y, self.z)} is out of range")


@dataclass(frozen=True)
class Collectible:
    """A snapshot, horseshoe or oyster."""

    kind: str
    x: float
    y: float
    z: float

    def validate(self) -> None:
        if self.kind not in COLLECTIBLE_OPCODES:
            raise ValueError(
                f"collectible kind {self.kind!r} is not one of {sorted(COLLECTIBLE_OPCODES)}"
            )
        if not _finite(self.x, self.y, self.z) or max(abs(self.x), abs(self.y), abs(self.z)) > (
            COORD_LIMIT
        ):
            raise ValueError(f"collectible position {(self.x, self.y, self.z)} is out of range")


Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class StuntJump:
    """A unique stunt jump: the box the car must fly through (centre and half sizes),
    the box it must land in, the fixed camera, and the reward."""

    start: Vec3
    start_half: Vec3
    landing: Vec3
    landing_half: Vec3
    camera: Vec3
    reward: int = 500

    def validate(self) -> None:
        values = (*self.start, *self.start_half, *self.landing, *self.landing_half, *self.camera)
        if len(values) != 15 or not _finite(*values):
            raise ValueError("a stunt jump needs fifteen finite numbers")
        if min(*self.start_half, *self.landing_half) <= 0.0:
            raise ValueError("stunt jump boxes need positive half sizes")
        if not 0 <= self.reward <= 1_000_000:
            raise ValueError(f"stunt jump reward {self.reward} is out of range")


@dataclass(frozen=True)
class PickupScript:
    """What our main.scm creates at a new game, in this order."""

    pickups: tuple[ScriptPickup, ...] = ()
    collectibles: tuple[Collectible, ...] = ()
    jumps: tuple[StuntJump, ...] = field(default_factory=tuple)

    @property
    def pickup_count(self) -> int:
        """Slots of the game's pickup array this script fills."""
        return len(self.pickups) + len(self.collectibles)

    def validate(self) -> None:
        for p in self.pickups:
            p.validate()
        for c in self.collectibles:
            c.validate()
        for j in self.jumps:
            j.validate()
        if self.pickup_count > MAX_PICKUPS:
            raise ValueError(f"at most {MAX_PICKUPS} pickups, got {self.pickup_count}")
        if len(self.jumps) > MAX_STUNT_JUMPS:
            raise ValueError(f"at most {MAX_STUNT_JUMPS} stunt jumps, got {len(self.jumps)}")

    def ops(self) -> list[tuple[int, tuple[int | float | None, ...]]]:
        """(opcode, arguments) in script order; the handle global is the last argument
        of each create command (``None`` here, filled in by the writer)."""
        out: list[tuple[int, tuple[int | float | None, ...]]] = []
        for p in self.pickups:
            pos = (float(p.x), float(p.y), float(p.z))
            if p.ammo > 0:
                out.append((OP_CREATE_PICKUP_WITH_AMMO, (p.model_id, p.type, p.ammo, *pos, None)))
            else:
                out.append((OP_CREATE_PICKUP, (p.model_id, p.type, *pos, None)))
        for c in self.collectibles:
            out.append((COLLECTIBLE_OPCODES[c.kind], (float(c.x), float(c.y), float(c.z), None)))
        for j in self.jumps:
            floats = (*j.start, *j.start_half, *j.landing, *j.landing_half, *j.camera)
            out.append((OP_ADD_STUNT_JUMP, (*(float(v) for v in floats), int(j.reward))))
        return out


# --- reading back (round-trip tests; our own scripts only) --------------------------


def _arg(data: bytes, pos: int) -> tuple[str, float | int, int] | None:
    """(kind, value, next position) of one tagged argument, or None."""
    if pos >= len(data):
        return None
    tag = data[pos]
    if tag == 0x06 and pos + 5 <= len(data):
        return "f", struct.unpack_from("<f", data, pos + 1)[0], pos + 5
    if tag == 0x01 and pos + 5 <= len(data):
        return "i", struct.unpack_from("<i", data, pos + 1)[0], pos + 5
    if tag == 0x04 and pos + 2 <= len(data):
        return "i", struct.unpack_from("<b", data, pos + 1)[0], pos + 2
    if tag == 0x05 and pos + 3 <= len(data):
        return "i", struct.unpack_from("<h", data, pos + 1)[0], pos + 3
    if tag == 0x02 and pos + 3 <= len(data):
        return "g", struct.unpack_from("<H", data, pos + 1)[0], pos + 3
    return None


_LAYOUTS: dict[int, str] = {
    OP_CREATE_PICKUP: "iifffg",
    OP_CREATE_PICKUP_WITH_AMMO: "iiifffg",
    OP_CREATE_SNAPSHOT_PICKUP: "fffg",
    OP_CREATE_HORSESHOE_PICKUP: "fffg",
    OP_CREATE_OYSTER_PICKUP: "fffg",
    OP_ADD_STUNT_JUMP: "f" * 15 + "i",
}


def _decode(data: bytes, pos: int, layout: str) -> list[float | int] | None:
    values: list[float | int] = []
    for kind in layout:
        got = _arg(data, pos)
        if got is None or got[0] != kind:
            return None
        values.append(got[1])
        pos = got[2]
    return values


def read_pickup_script(scm: bytes, code_start: int = 0) -> PickupScript:
    """The pickups, collectibles and stunt jumps of a main.scm written by
    ``saearth.scm.minimal.build_minimal_scm``, in script order. Like
    ``read_restart_points`` it looks for the exact argument layouts this writer uses
    (from ``code_start`` on: pass the start of the code to skip the header tables), so
    it is meant for our own scripts, not for decompiling arbitrary ones."""
    pickups: list[ScriptPickup] = []
    collectibles: list[Collectible] = []
    jumps: list[StuntJump] = []
    by_op = {op: kind for kind, op in COLLECTIBLE_OPCODES.items()}
    pos = code_start
    end = len(scm) - 1
    while pos < end:
        op = scm[pos] | (scm[pos + 1] << 8)
        layout = _LAYOUTS.get(op)
        values = _decode(scm, pos + 2, layout) if layout is not None else None
        if values is None:
            pos += 1
            continue
        if op == OP_CREATE_PICKUP:
            m, t, x, y, z = values[:5]
            pickups.append(ScriptPickup(int(m), float(x), float(y), float(z), 0, int(t)))
        elif op == OP_CREATE_PICKUP_WITH_AMMO:
            m, t, a, x, y, z = values[:6]
            pickups.append(ScriptPickup(int(m), float(x), float(y), float(z), int(a), int(t)))
        elif op == OP_ADD_STUNT_JUMP:
            f = [float(v) for v in values[:15]]
            jumps.append(
                StuntJump(
                    (f[0], f[1], f[2]),
                    (f[3], f[4], f[5]),
                    (f[6], f[7], f[8]),
                    (f[9], f[10], f[11]),
                    (f[12], f[13], f[14]),
                    int(values[15]),
                )
            )
        else:
            x, y, z = (float(v) for v in values[:3])
            collectibles.append(Collectible(by_op[op], x, y, z))
        assert layout is not None
        pos += 2 + len(_encoded_len(scm, pos + 2, layout))
    return PickupScript(tuple(pickups), tuple(collectibles), tuple(jumps))


def _encoded_len(data: bytes, pos: int, layout: str) -> bytes:
    start = pos
    for _ in layout:
        got = _arg(data, pos)
        assert got is not None
        pos = got[2]
    return data[start:pos]


def round_floats(values: Sequence[float]) -> tuple[float, ...]:
    """The values as the script stores them (32-bit floats)."""
    return tuple(struct.unpack("<f", struct.pack("<f", v))[0] for v in values)
