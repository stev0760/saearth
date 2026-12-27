"""The stock scripts of two things the player carries: the parachute and the camera.

Read from the user's own ``main.scm`` and ``script.img`` through ``saearth.scm.reader``
(``docs/research/script-globals.md``, "The parachute and the camera"; not tested in
game):

- The stock main loop starts the streamed script PLAYER_PARACHUTE (table entry 0,
  thread name PLCHUTE) while the player has the parachute (weapon 46), and CAMERA (entry
  75) while the player has the camera (weapon 43) and no mission runs (global 1636 is
  0): main@60316..60390 and main@60394..60475. Each frame: when the condition holds and
  no instance runs (the count goes into stock's scratch 2852), stream the script and
  start it once it is loaded; when it does not hold, mark the script no longer needed.
  Neither script jumps into the stock main part.
- PLAYER_PARACHUTE is what opens the parachute: it plays the freefall animations, lets
  the player steer, opens the canopy on the fire button (17) and lands. Nothing else in
  the stock scripts opens it, so without the script the player most likely falls with a
  pack he cannot open (inferred: the exe side was not read). It reads six tuning floats
  that only the stock new-game start-up (mission 0) sets (``TUNING``); left at 0 they
  would hold the player still in the air (6016 caps the fall speed; read, not tested).
  ``read_tuning`` takes them from the user's own mission 0 at build time; nothing of the
  stock script is kept in the repo besides offsets.
- CAMERA is the group photo. While the player stands still holding the camera with
  members in his group, pressing aim (button 6) has up to three of them line up in front
  of him and wave or gesture; with one beside him, a help text (``CAM_001``) offers to
  hand the camera over, the member then takes the picture of the player (``CAM_002``,
  button 4 takes it, 15 cancels) and gives the camera back. Taking photos with the camera
  and the snapshots are the exe's own and work without it.

``CarriedScripts.emit_thread`` does what the stock main loop does, with the instance
count in our own global (``G_INSTANCES``); ``startup_ops`` sets the parachute's tuning
as the stock start-up does. Our script never writes the words that would switch part of
either script off (``layout.HELD_BACK``).
"""

from __future__ import annotations

import math
import struct
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from saearth.scm import walk as _w
from saearth.scm.layout import Reservation
from saearth.scm.stock import parse_missions

if TYPE_CHECKING:
    from saearth.scm.minimal import Arg, Assembler

__all__ = [
    "CAMERA_SCRIPT",
    "G_BLOCK_END",
    "G_INSTANCES",
    "PARACHUTE_MODELS",
    "PARACHUTE_SCRIPT",
    "TUNING",
    "TUNING_OWNER",
    "WEAPON_CAMERA",
    "WEAPON_PARACHUTE",
    "CarriedScripts",
    "read_tuning",
]

PARACHUTE_SCRIPT = "PLAYER_PARACHUTE"
CAMERA_SCRIPT = "CAMERA"
WEAPON_PARACHUTE = 46
WEAPON_CAMERA = 43
PARACHUTE_MODELS = {307: "PARACHUTE", 336: "PARA_COLLISION"}
"""The main.scm model-table entries PLAYER_PARACHUTE names (as -307 and -336): the
canopy it attaches to the player and the invisible object that tells when the canopy
hits something. Both are defined by ``levelxre.ide``, which every map keeps."""

TUNING = (6000, 6004, 6012, 6016, 6020, 6024)
"""The parachute's tuning floats (stock offsets) that PLAYER_PARACHUTE reads and only
the stock start-up writes: canopy speeds (6000, 6004, 6012), the freefall speed limit
(6016), the freefall glide (6020) and a sideways drift (6024)."""
TUNING_OWNER = "parachute tuning (stock offsets, set at a new game as stock does)"

G_INSTANCES = 29008
"""Our scratch global: instances of the item script being checked (the stock main loop
keeps it in 2852)."""
G_BLOCK_END = 29012
THREAD = "SAEITEM"

OP_WAIT = 0x0001
OP_GOTO = 0x0002
OP_SET_VAR_FLOAT = 0x0005
OP_IS_INT_VAR_EQUAL_TO_NUMBER = 0x0038
OP_GOTO_IF_FALSE = 0x004D
OP_IF = 0x00D6
OP_IS_PLAYER_PLAYING = 0x0256
OP_SCRIPT_NAME = 0x03A4
OP_HAS_CHAR_GOT_WEAPON = 0x0491
OP_STREAM_SCRIPT = 0x08A9
OP_HAS_STREAMED_SCRIPT_LOADED = 0x08AB
OP_MARK_STREAMED_SCRIPT_AS_NO_LONGER_NEEDED = 0x090F
OP_START_NEW_STREAMED_SCRIPT = 0x0913
OP_GET_NUMBER_OF_INSTANCES_OF_STREAMED_SCRIPT = 0x0926
PLAYER_CHAR = 8
PLAYER_PED = 12
MISSION_FLAG = 1636


def read_tuning(main_scm: bytes) -> dict[int, float]:
    """The parachute tuning the stock new-game start-up (mission 0 of ``main_scm``) sets:
    {offset: value} for each of ``TUNING`` set there exactly once by SET_VAR_FLOAT. An
    offset set never or more than once is left out (the caller then leaves the
    parachute out)."""
    table = parse_missions(main_scm)
    start, end = table.block(0)
    found: dict[int, list[float]] = {}
    for ins in _w.walk(main_scm, start, end):
        if ins.opcode != OP_SET_VAR_FLOAT or len(ins.operands) != 2:
            continue
        target, value = ins.operands
        if target.tag == 0x02 and target.value in TUNING and value.tag == 0x06:
            assert isinstance(value.value, float)
            found.setdefault(int(target.value), []).append(value.value)
    return {off: vals[0] for off, vals in found.items() if len(vals) == 1}


def _f32(v: float) -> float:
    return float(struct.unpack("<f", struct.pack("<f", v))[0])


@dataclass(frozen=True)
class CarriedScripts:
    """Which item scripts our main.scm starts, by their streamed-table numbers."""

    parachute: int | None = None
    """PLAYER_PARACHUTE's number (stock 0), or None: the map gives no parachute."""
    camera: int | None = None
    """CAMERA's number (stock 75), or None: the map gives no camera."""
    tuning: Mapping[int, float] | None = None
    """The parachute tuning (``read_tuning``); needed with ``parachute``."""

    def reservations(self) -> list[Reservation]:
        out = [Reservation(G_INSTANCES, G_BLOCK_END, "carried items: script instance count")]
        if self.parachute is not None:
            out += [Reservation(off, off + 4, TUNING_OWNER, shared=True) for off in TUNING]
        return out

    def validate(self, streamed: int = 82) -> None:
        if self.parachute is None and self.camera is None:
            raise ValueError("carried items: neither the parachute nor the camera")
        for n in (self.parachute, self.camera):
            if n is not None and not 0 <= n < streamed:
                raise ValueError(f"streamed script number {n} is not 0..{streamed - 1}")
        if self.parachute is not None and self.parachute == self.camera:
            raise ValueError("the parachute and the camera need two scripts")
        if self.parachute is not None:
            tuning = self.tuning or {}
            if sorted(tuning) != sorted(TUNING):
                raise ValueError(f"the parachute needs its tuning for {list(TUNING)}")
            if not all(math.isfinite(v) for v in tuning.values()):
                raise ValueError("the parachute tuning must be finite")

    def startup_ops(self) -> Iterator[tuple[int, tuple[object, ...]]]:
        """(opcode, args) at a new game: the parachute tuning, as the stock start-up
        sets it (one SET_VAR_FLOAT each; the global as ("G", offset))."""
        if self.parachute is None or self.tuning is None:
            return
        for off in TUNING:
            yield OP_SET_VAR_FLOAT, (("G", off), _f32(float(self.tuning[off])))

    def emit_thread(self, asm: Assembler) -> None:
        """The thread (label ``ci_start``): every frame while the player plays, the stock
        start conditions of main@60316 (parachute) and main@60394 (camera)."""
        from saearth.scm.minimal import End, Global, Label

        def if_(conds: list[tuple[int, tuple[Arg, ...]]], false: str) -> None:
            asm.op(OP_IF, len(conds) - 1)
            for op, args in conds:
                asm.op(op, *args)
            asm.op(OP_GOTO_IF_FALSE, Label(false))

        asm.label("ci_start")
        asm.op(OP_SCRIPT_NAME, THREAD)
        asm.label("ci_loop")
        asm.op(OP_WAIT, 0)
        if_([(OP_IS_PLAYER_PLAYING, (Global(PLAYER_CHAR),))], "ci_loop")
        items: list[tuple[str, int, list[tuple[int, tuple[Arg, ...]]]]] = []
        if self.parachute is not None:
            has = (OP_HAS_CHAR_GOT_WEAPON, (Global(PLAYER_PED), WEAPON_PARACHUTE))
            items.append(("ci_p", self.parachute, [has]))
        if self.camera is not None:
            has = (OP_HAS_CHAR_GOT_WEAPON, (Global(PLAYER_PED), WEAPON_CAMERA))
            free = (OP_IS_INT_VAR_EQUAL_TO_NUMBER, (Global(MISSION_FLAG), 0))
            items.append(("ci_c", self.camera, [has, free]))
        for k, (name, n, conds) in enumerate(items):
            nxt = "ci_loop" if k == len(items) - 1 else f"{items[k + 1][0]}_check"
            asm.label(f"{name}_check")
            if_(conds, f"{name}_off")
            asm.op(OP_GET_NUMBER_OF_INSTANCES_OF_STREAMED_SCRIPT, n, Global(G_INSTANCES))
            if_([(OP_IS_INT_VAR_EQUAL_TO_NUMBER, (Global(G_INSTANCES), 0))], nxt)
            asm.op(OP_STREAM_SCRIPT, n)
            if_([(OP_HAS_STREAMED_SCRIPT_LOADED, (n,))], nxt)
            asm.op(OP_START_NEW_STREAMED_SCRIPT, n, End())
            asm.op(OP_GOTO, Label(nxt))
            asm.label(f"{name}_off")
            asm.op(OP_MARK_STREAMED_SCRIPT_AS_NO_LONGER_NEEDED, n)
        asm.op(OP_GOTO, Label("ci_loop"))
