"""San Andreas text item placement (IPL) files: ``inst`` and ``enex`` sections.

Line formats (gtamods.com/wiki/Item_Placement and /ENEX, checked against stock files)::

    inst: id, model, interior, x, y, z, qx, qy, qz, qw, lod
    enex: x, y, z, angle, size_x, size_y, size_z, exit_x, exit_y, exit_z, exit_angle,
          target_interior, flags, "name", sky, num_peds, time_on, time_off

LOD linking: in a text IPL the ``lod`` column is the zero-based index into this same
file's ``inst`` list (-1 for none). Stock files (e.g. LA/LAe.ipl) list the LOD
instances first, with lod -1, and the detailed instances after them pointing back at
those indices; ``assign_lod_indices`` produces that layout. That LOD targets must come
first is the stock convention, not something verified against the engine.

Number formatting: positions 6 decimals (1 micrometre; far below float32 resolution at
+-3000 units, stock files use up to 6), quaternion components 10 decimals (stock uses
10), angles and enex radii 6 decimals. Trailing zeros are stripped, no exponent forms.
Parsed values are floats; write -> parse can therefore differ from the original text by
the rounding at these places (tiny stock values such as 5.5e-08 become 0).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from enum import IntFlag
from pathlib import Path

from ._text import (
    MAX_MODEL_ID,
    TextFormatError,
    check_finite,
    check_int_range,
    check_name,
    clean_lines,
    fmt_float,
    read_source,
    to_float,
    to_int,
    tokens,
    write_source,
)

POSITION_PLACES = 6
QUATERNION_PLACES = 10
#: The game's entry/exit name buffer is 8 bytes including the NUL.
MAX_ENEX_NAME_LEN = 7


def quaternion_from_heading(heading_deg: float) -> tuple[float, float, float, float]:
    """(qx, qy, qz, qw) for an inst line, rotating ``heading_deg`` degrees about +Z.

    Positive angles are counter-clockwise seen from above (RenderWare right-handed Z-up
    rotation, the same sense as the heading angles in enex lines).

    Sign convention (the known gotcha): the quaternion in an SA IPL is the CONJUGATE of
    the RenderWare/Blender quaternion for the same rotation. A plain rotation of theta
    about Z would be (0, 0, +sin(theta/2), cos(theta/2)); the file stores
    (0, 0, -sin(theta/2), cos(theta/2)). Source: the DragonFF Blender add-on's map
    importer (github.com/Parik27/DragonFF, ops/map_importer.py) builds the Blender
    quaternion as (w, x, y, z) = (-rotW, rotX, rotY, rotZ) from an inst line, and
    (-w, x, y, z) is the same rotation as the conjugate (w, -x, -y, -z). Read for the
    convention only; no code was taken from it. Not yet confirmed by an in-game test
    (planned first experiment).

    The angle is reduced to (-180, 180] so that qw >= 0, matching stock files.
    """
    check_finite("heading", heading_deg)
    angle = math.fmod(heading_deg, 360.0)
    if angle > 180.0:
        angle -= 360.0
    elif angle <= -180.0:
        angle += 360.0
    half = math.radians(angle) / 2.0
    return (0.0, 0.0, -math.sin(half), math.cos(half))


def heading_from_quaternion(qx: float, qy: float, qz: float, qw: float) -> float:
    """Inverse of ``quaternion_from_heading`` for pure Z rotations, in degrees."""
    return math.degrees(2.0 * math.atan2(-qz, qw))


class EnexFlags(IntFlag):
    """Bits of the ENEX ``flags`` column. Source: gtamods.com/wiki/ENEX (flag table);
    names for bits the wiki describes loosely are paraphrases."""

    NONE = 0
    UNKNOWN_INTERIOR = 0x1  # interior markers only
    UNKNOWN_PAIRING = 0x2  # mostly interior markers
    CREATE_LINKED_PAIR = 0x4  # create the linked pair at new game start
    REWARD_INTERIOR = 0x8
    USED_REWARD_ENTRANCE = 0x10
    CARS_AND_AIRCRAFT = 0x20
    BIKES_AND_MOTORCYCLES = 0x40
    DISABLE_ON_FOOT = 0x80  # cars/bikes only
    ACCEPT_NPC_GROUP = 0x100
    FOOD_DATE = 0x200  # cutscene related
    UNKNOWN_BURGLARY = 0x400
    DISABLE_EXIT = 0x800  # enter only
    BURGLARY_ACCESS = 0x1000
    ENTERED_WITHOUT_EXIT = 0x2000
    ENABLE_ACCESS = 0x4000  # on by default
    DELETE_ENEX_AFTER_USE = 0x8000


@dataclass(frozen=True, slots=True)
class IplInst:
    """One ``inst`` line. ``lod_index`` is an index into the same file's inst list."""

    id: int
    model: str
    interior: int
    x: float
    y: float
    z: float
    qx: float
    qy: float
    qz: float
    qw: float
    lod_index: int = -1

    def validate(self) -> None:
        check_int_range("object id", self.id, 0, MAX_MODEL_ID)
        check_name("model name", self.model)
        # Stock inst lines carry values such as 1024 here, so only a loose range is enforced.
        check_int_range("interior", self.interior, 0, 0xFFFF)
        for label, value in (
            ("x", self.x),
            ("y", self.y),
            ("z", self.z),
            ("qx", self.qx),
            ("qy", self.qy),
            ("qz", self.qz),
            ("qw", self.qw),
        ):
            check_finite(label, value)
        check_int_range("lod index", self.lod_index, -1, 0x7FFFFFFF)

    def to_line(self) -> str:
        self.validate()
        pos = [fmt_float(v, POSITION_PLACES) for v in (self.x, self.y, self.z)]
        quat = [fmt_float(v, QUATERNION_PLACES) for v in (self.qx, self.qy, self.qz, self.qw)]
        return ", ".join(
            [str(self.id), self.model, str(self.interior), *pos, *quat, str(self.lod_index)]
        )


@dataclass(frozen=True, slots=True)
class IplEnex:
    """One ``enex`` line (entry/exit marker pair). Field names follow gtamods ENEX.

    ``size_z`` is the third radius of the entrance; it is a constant 8 in stock data.
    ``target_interior`` is the interior id the exit leads to. ``time_on``/``time_off``
    are hours 0..24. ``name`` is the interior name, up to 7 characters.
    """

    x: float
    y: float
    z: float
    enter_angle: float
    size_x: float
    size_y: float
    size_z: float
    exit_x: float
    exit_y: float
    exit_z: float
    exit_angle: float
    target_interior: int
    flags: int
    name: str
    sky: int = 0
    num_peds: int = 0
    time_on: int = 0
    time_off: int = 24

    def _floats(self) -> tuple[float, ...]:
        return (
            self.x,
            self.y,
            self.z,
            self.enter_angle,
            self.size_x,
            self.size_y,
            self.size_z,
            self.exit_x,
            self.exit_y,
            self.exit_z,
            self.exit_angle,
        )

    def validate(self) -> None:
        for value in self._floats():
            check_finite("enex coordinate or angle", value)
        check_int_range("target interior", self.target_interior, 0, 255)
        check_int_range("flags", self.flags, 0, 0xFFFF)
        check_name("enex name", self.name, MAX_ENEX_NAME_LEN)
        check_int_range("sky", self.sky, 0, 255)
        check_int_range("num peds", self.num_peds, 0, 255)
        check_int_range("time on", self.time_on, 0, 24)
        check_int_range("time off", self.time_off, 0, 24)

    def to_line(self) -> str:
        self.validate()
        parts = [fmt_float(v, POSITION_PLACES) for v in self._floats()]
        parts += [str(self.target_interior), str(self.flags), f'"{self.name}"']
        parts += [str(self.sky), str(self.num_peds), str(self.time_on), str(self.time_off)]
        return ", ".join(parts)


IplEntry = IplInst | IplEnex


def assign_lod_indices(
    pairs: Sequence[tuple[IplInst, IplInst | None]],
) -> list[IplInst]:
    """Order instances for one IPL file and fill in their ``lod_index``.

    ``pairs`` holds (object, its LOD object or None). LOD objects are matched by
    identity: pass the same IplInst object for every detailed object that shares a LOD.
    A LOD object may itself have a LOD (use it as the first element of another pair);
    chains of any depth are handled, cycles are rejected.

    Result: every instance that is somebody's LOD first (parents before children, ties in
    first-seen order), then the remaining objects in input order. The lod_index of each
    returned instance is the index of its LOD in the returned list, or -1. Inputs' own
    lod_index values are ignored.
    """
    objects: dict[int, IplInst] = {}  # id() -> inst, in first-seen order
    parent: dict[int, int | None] = {}  # child id() -> its LOD id()
    for obj, lod in pairs:
        objects.setdefault(id(obj), obj)
        if lod is None:
            parent.setdefault(id(obj), None)
            continue
        if lod is obj:
            raise TextFormatError("an object cannot be its own LOD")
        objects.setdefault(id(lod), lod)
        existing = parent.get(id(obj))
        if existing is not None and existing != id(lod):
            raise TextFormatError(f"object {obj.model!r} has two different LODs")
        parent[id(obj)] = id(lod)

    def depth(key: int) -> int:
        seen = {key}
        level = 0
        cur = parent.get(key)
        while cur is not None:
            if cur in seen:
                raise TextFormatError("LOD chain contains a cycle")
            seen.add(cur)
            level += 1
            cur = parent.get(cur)
        return level

    targets = {p for p in parent.values() if p is not None}
    first_seen = {key: i for i, key in enumerate(objects)}
    lod_keys = sorted((k for k in objects if k in targets), key=lambda k: (depth(k), first_seen[k]))
    ordered = [*lod_keys, *(k for k in objects if k not in targets)]
    position = {key: i for i, key in enumerate(ordered)}
    result: list[IplInst] = []
    for key in ordered:
        lod_key = parent.get(key)
        index = -1 if lod_key is None else position[lod_key]
        result.append(replace(objects[key], lod_index=index))
    return result


def format_ipl(entries: Iterable[IplEntry]) -> str:
    """IPL text: ``inst`` section then ``enex`` section, entry order preserved.
    Checks that every lod_index points at an existing, other inst."""
    insts: list[IplInst] = []
    enexes: list[IplEnex] = []
    for entry in entries:
        if isinstance(entry, IplEnex):
            enexes.append(entry)
        else:
            insts.append(entry)
    for index, inst in enumerate(insts):
        inst.validate()
        if inst.lod_index >= len(insts):
            raise TextFormatError(
                f"inst {index} ({inst.model}) has lod index {inst.lod_index} but the "
                f"file has only {len(insts)} instances"
            )
        if inst.lod_index == index:
            raise TextFormatError(f"inst {index} ({inst.model}) is its own LOD")
    lines: list[str] = []
    for name, section in (("inst", insts), ("enex", enexes)):
        if section:
            lines.append(name)
            lines.extend(e.to_line() for e in section)
            lines.append("end")
    return "".join(f"{line}\n" for line in lines)


def write_ipl(entries: Iterable[IplEntry], path: Path) -> None:
    """Write an IPL file (LF, ASCII). Raises TextFormatError on invalid entries."""
    write_source(path, format_ipl(entries))


def parse_ipl(text_or_path: str | Path) -> list[IplEntry]:
    """Parse ``inst`` and ``enex`` sections (a ``Path`` is read, a ``str`` is the text).
    Result: all inst in file order, then all enex. Other sections are skipped."""
    insts: list[IplEntry] = []
    enexes: list[IplEntry] = []
    section: str | None = None
    for number, line in clean_lines(read_source(text_or_path)):
        toks = tokens(line)
        if section is None:
            section = toks[0].lower()
            continue
        if toks[0].lower() == "end":
            section = None
            continue
        if section == "inst":
            if len(toks) != 11:
                raise TextFormatError(f"line {number}: inst needs 11 fields, got {len(toks)}")
            f = [to_float(t, number) for t in toks[3:10]]
            insts.append(
                IplInst(
                    to_int(toks[0], number),
                    toks[1],
                    to_int(toks[2], number),
                    f[0],
                    f[1],
                    f[2],
                    f[3],
                    f[4],
                    f[5],
                    f[6],
                    to_int(toks[10], number),
                )
            )
        elif section == "enex":
            if len(toks) != 18:
                raise TextFormatError(f"line {number}: enex needs 18 fields, got {len(toks)}")
            g = [to_float(t, number) for t in toks[0:11]]
            enexes.append(
                IplEnex(
                    g[0],
                    g[1],
                    g[2],
                    g[3],
                    g[4],
                    g[5],
                    g[6],
                    g[7],
                    g[8],
                    g[9],
                    g[10],
                    to_int(toks[11], number),
                    to_int(toks[12], number),
                    toks[13].strip('"'),
                    to_int(toks[14], number),
                    to_int(toks[15], number),
                    to_int(toks[16], number),
                    to_int(toks[17], number),
                )
            )
    return [*insts, *enexes]
