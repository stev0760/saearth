"""The stock gyms' fighting styles, lifted from the user's own main.scm at build time.

How a stock gym works (read from the user's own main.scm and script.img, not tested in
game; docs/research/gap-audits-2026-12-15/stock-features-verification.md section 2):

- The stock start-up starts the thread ``GYM`` (main part, offset 75338, 495 bytes).
  Every 70 ms, with the mission flag 0, the player playing and able to start a mission,
  it checks three rooms: on foot inside a 50 x 50 x 10 m box around a point in a stock
  gym interior, and in that interior's area (5, 6, 7), it launches the room's mission
  (114 ``GYMLS``, 115 ``GYMSF``, 116 ``GYMLV``). Besides that it switches the gym doors
  on once the story has opened them (stock 5392, set by the story) and off during
  other missions (stock 172 and 9664); our maps have no stock story and their gym
  doors are open from the start, so our copy leaves that part out.
- Each mission runs as long as the player stays in the room: the trainer offers the
  room's style (boxing, kung fu, kick boxing: ``GIVE_MELEE_ATTACK_TO_CHAR`` 5, 6, 7)
  once the muscle stat is high enough, the player must beat him, and the style is the
  player's. Every position they name lies inside the room; they make no call into the
  main part. So they run on our maps unchanged, as the shop scripts do, as long as
  the map's gym doors lead into the stock rooms (``data/services/stock-doors.txt``).
- They set 9648 to 1 while they run: the gym machine scripts (``saearth.scm.brains``)
  work during a mission only then, and share the workout date and total at
  21380..21396 with them; those stay at the stock offsets (``layout.GYM_SHARED``).
  The rest of their state moves into one slot of our mission block
  (``saearth.scm.lift`` ``GYM_STATE``).

Our script carries a room's mission only when the map has a gym door into that room,
and our own copy of the thread (``SAEGYM``, ``missions.MissionScript.emit_rooms``)
checks only those rooms. The points, boxes, areas and mission numbers are read from the
user's own thread at build time and checked; nothing of the stock script is in the repo
besides names, sizes, offsets and hash prefixes.
"""

from __future__ import annotations

import dataclasses
import hashlib
import struct
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from saearth.scm import lift as _lift
from saearth.scm import missions as _m
from saearth.scm import walk as _w
from saearth.scm.stock import StockScmError, _segments, parse_missions

__all__ = [
    "AREA_SCRATCH",
    "GYM_JOBS",
    "StockRoom",
    "gyms_from_install",
    "lift_gyms",
    "read_rooms",
]

THREAD_NAME = "GYM"
THREAD_AT = 75_338
THREAD_SIZE = 495
THREAD_FINGERPRINT = "dda66b944a616af1"
"""Where the stock ``GYM`` thread sits in the 1.0 US main part, its size and the first
16 hex digits of its SHA-256 (checked, never trusted alone)."""

GYM_JOBS = ("gym_ls", "gym_sf", "gym_lv")
"""The gym missions in ``lift.JOBS``, in stock mission order."""

OP_LOCATE_CHAR_ON_FOOT_3D = 0x00FF
OP_GET_CHAR_AREA_VISIBLE = 0x09E8
OP_IS_INT_VAR_EQUAL_TO_NUMBER = 0x0038
OP_LOAD_AND_LAUNCH_MISSION_INTERNAL = 0x0417
PLAYER_PED = 12

AREA_SCRATCH = _lift.JOBS["gym_ls"].state_end()
"""The word after the gyms' shared state: our thread reads the player's area into it
(the stock thread uses 2880)."""


@dataclass(frozen=True)
class StockRoom:
    """One room the stock ``GYM`` thread checks."""

    mission: int
    """The stock mission it launches."""
    x: float
    y: float
    z: float
    reach: tuple[float, float, float]
    area: int


def _thread_start(data: bytes) -> int:
    try:
        code = _segments(data)[-1][2]
        main_size = parse_missions(data).main_size
    except StockScmError as exc:
        raise _lift.LiftError(f"header check: {exc}") from exc
    needle = struct.pack("<H", _lift.OP_SCRIPT_NAME) + b"\x09" + THREAD_NAME.encode() + b"\0"
    hits = []
    at = data.find(needle, code, main_size)
    while at >= 0:
        hits.append(at)
        at = data.find(needle, at + 1, main_size)
    if len(hits) != 1:
        raise _lift.LiftError(f"thread check: {len(hits)} threads name themselves GYM, not 1")
    if hits[0] != THREAD_AT:
        raise _lift.LiftError(f"thread check: GYM is at {hits[0]}, measured at {THREAD_AT}")
    return hits[0]


def read_rooms(data: bytes) -> tuple[StockRoom, ...]:
    """The rooms of the stock ``GYM`` thread in the user's main.scm ``data`` (the 1.0 US
    script only), in mission order; LiftError naming the failed check otherwise."""
    _lift.verify_script(data)
    start = _thread_start(data)
    end = start + THREAD_SIZE
    digest = hashlib.sha256(data[start:end]).hexdigest()[:16]
    if digest != THREAD_FINGERPRINT:
        raise _lift.LiftError(f"thread check: GYM fingerprint {digest}, not {THREAD_FINGERPRINT}")
    try:
        code = _w.walk(data, start, end)
    except _w.WalkError as exc:
        raise _lift.LiftError(f"walk check: {exc}") from exc
    rooms: list[StockRoom] = []
    k = 0
    while k < len(code):
        ins = code[k]
        k += 1
        if ins.opcode != OP_LOCATE_CHAR_ON_FOOT_3D:
            continue
        ops = ins.operands
        if ops[0].tag != 0x02 or ops[0].value != PLAYER_PED or ops[7].value != 0:
            raise _lift.LiftError(f"thread check: the locate at {ins.pos} is not the player's")
        x, y, z, rx, ry, rz = (float(o.value) for o in ops[1:7])  # type: ignore[arg-type]
        area_var = area = mission = None
        while k < len(code) and mission is None:
            nxt = code[k]
            k += 1
            if nxt.opcode == OP_LOCATE_CHAR_ON_FOOT_3D:
                break
            if nxt.opcode == OP_GET_CHAR_AREA_VISIBLE:
                area_var = nxt.operands[1].value
            elif nxt.opcode == OP_IS_INT_VAR_EQUAL_TO_NUMBER and area_var is not None:
                if nxt.operands[0].value == area_var:
                    area = nxt.operands[1].value
            elif nxt.opcode == OP_LOAD_AND_LAUNCH_MISSION_INTERNAL:
                mission = nxt.operands[0].value
        if not isinstance(area, int) or not isinstance(mission, int):
            raise _lift.LiftError(f"thread check: the room at {ins.pos} has no area or mission")
        rooms.append(StockRoom(mission, x, y, z, (rx, ry, rz), area))
    wanted = sorted(_lift.JOBS[name].stock_index for name in GYM_JOBS)
    if sorted(r.mission for r in rooms) != wanted:
        raise _lift.LiftError(
            f"thread check: GYM launches {sorted(r.mission for r in rooms)}, not {wanted}"
        )
    if len({r.area for r in rooms}) != len(rooms):
        raise _lift.LiftError("thread check: two rooms share an area")
    return tuple(sorted(rooms, key=lambda r: r.mission))


def lift_gyms(data: bytes, areas: Iterable[int]) -> tuple[list[_m.MissionEntry], list[str]]:
    """(entries, notes): the gym missions of the rooms in ``areas`` (the interior areas
    the map's gym doors lead into), each lifted with its room trigger. A room no door
    leads into is left out; so is every room when a check fails (the note names it)."""
    wanted = set(areas)
    try:
        rooms = read_rooms(data)
    except _lift.LiftError as exc:
        return [], [f"gyms: not carried, {exc}"]
    by_mission = {r.mission: r for r in rooms}
    entries: list[_m.MissionEntry] = []
    notes: list[str] = []
    for name in GYM_JOBS:
        spec = _lift.JOBS[name]
        room = by_mission[spec.stock_index]
        if room.area not in wanted:
            continue
        try:
            entry = _lift.lift_job(data, spec)
        except _lift.LiftError as exc:
            notes.append(f"gyms: {spec.script_name} not carried, {exc}")
            continue
        trigger = _m.RoomTrigger(room.x, room.y, room.z, room.reach, room.area, AREA_SCRATCH)
        entries.append(dataclasses.replace(entry, room_trigger=trigger))
    unknown = sorted(wanted - {r.area for r in rooms})
    if unknown:
        notes.append(f"gyms: no stock gym room in interior areas {unknown}")
    return entries, notes


def gyms_from_install(
    install: str | Path, areas: Iterable[int]
) -> tuple[list[_m.MissionEntry], list[str]]:
    """``lift_gyms`` on the user's own main.scm."""
    path = Path(install) / "data" / "script" / "main.scm"
    try:
        data = path.read_bytes()
    except OSError as exc:
        return [], [f"gyms: cannot read the user's main.scm ({exc.strerror})"]
    return lift_gyms(data, areas)
