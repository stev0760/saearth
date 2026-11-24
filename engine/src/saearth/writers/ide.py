"""San Andreas item definition (IDE) files: the ``objs`` and ``tobj`` sections.

Line formats (gtamods.com/wiki/Item_Definition, checked against stock files)::

    objs:  id, model, txd, draw_distance, flags
    tobj:  id, model, txd, draw_distance, flags, time_on, time_off

Only the single-draw-distance form that SA uses is supported (the older multi-mesh
form with a mesh count is rejected). Other sections (``path``, ``anim``, ``txdp``,
``2dfx`` ...) are skipped when parsing and never written.

Number formatting: the draw distance is written with up to 3 decimals, trailing zeros
stripped. Stock files use whole numbers; 3 decimals is far below the precision the game
reads (a float) and keeps the text short and stable.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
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

#: Largest draw distance accepted on write. The game stores a float; this only catches
#: obvious mistakes (unit mix-ups). Large values matter for LOD objects.
MAX_DRAW_DISTANCE = 10000.0
DRAW_DISTANCE_PLACES = 3


class IdeFlags(IntFlag):
    """Bits of the IDE flags column for SA.

    Source for every value: gtamods.com/wiki/Item_Definition, "GTA San Andreas flags"
    table. Bits the wiki marks as "not read" are left out. SA has no dedicated "LOD" or
    "ignore draw distance" bit (that exists only in Vice City); in SA a LOD model is just
    a model with a large draw distance whose instance is linked through the IPL lod index
    (see ipl.py), conventionally named with a ``LOD`` prefix.
    """

    NONE = 0
    IS_ROAD = 0x1  # model is a road
    DRAW_LAST = 0x4  # alpha/transparent: rendered after opaque geometry
    ADDITIVE = 0x8  # additive blending, DRAW_LAST is enabled implicitly
    ANIMATED_ONLY = 0x20  # only has effect on animated (anim section) objects, e.g. doors
    NO_ZBUFFER_WRITE = 0x40  # z-buffer writes disabled while rendering
    NO_SHADOWS = 0x80  # no shadows drawn on the object
    GLASS_TYPE_1 = 0x200  # breakable glass, needs object.dat for parameters
    GLASS_TYPE_2 = 0x400  # cracking glass, needs object.dat registration
    GARAGE_DOOR = 0x800  # needs object.dat registration (GRGE)
    DAMAGEABLE = 0x1000  # has an intact and a damaged state
    TREE = 0x2000  # sways in wind
    PALM = 0x4000  # palm, sways in wind
    NO_COLLIDE_WITH_FLYER = 0x8000  # ignored by planes and helicopters
    IS_TAG = 0x100000  # switches mesh 2 to mesh 1 after being sprayed
    NO_BACKFACE_CULLING = 0x200000  # texture drawn on both sides
    BREAKABLE_STATUE = 0x400000  # peds do not take cover behind it


@dataclass(frozen=True, slots=True)
class IdeObject:
    """One ``objs`` line."""

    id: int
    model: str
    txd: str
    draw_distance: float
    flags: int = 0

    def validate(self) -> None:
        check_int_range("object id", self.id, 0, MAX_MODEL_ID)
        check_name("model name", self.model)
        check_name("txd name", self.txd)
        check_finite("draw distance", self.draw_distance)
        if not 0 <= self.draw_distance <= MAX_DRAW_DISTANCE:
            raise TextFormatError(
                f"draw distance {self.draw_distance} is out of range 0..{MAX_DRAW_DISTANCE:g}"
            )
        check_int_range("flags", self.flags, 0, 0xFFFFFFFF)

    def to_line(self) -> str:
        self.validate()
        return (
            f"{self.id}, {self.model}, {self.txd}, "
            f"{fmt_float(self.draw_distance, DRAW_DISTANCE_PLACES)}, {self.flags}"
        )


@dataclass(frozen=True, slots=True)
class IdeTimedObject(IdeObject):
    """One ``tobj`` line: an object that is only shown between two hours (0..24)."""

    time_on: int = 0
    time_off: int = 24

    def validate(self) -> None:
        IdeObject.validate(self)
        check_int_range("time on", self.time_on, 0, 24)
        check_int_range("time off", self.time_off, 0, 24)

    def to_line(self) -> str:
        return f"{IdeObject.to_line(self)}, {self.time_on}, {self.time_off}"


IdeEntry = IdeObject | IdeTimedObject


def format_ide(entries: Iterable[IdeEntry]) -> str:
    """IDE text. ``objs`` section first, then ``tobj``; order within each is preserved.
    An empty section is not written. Ids must be unique."""
    objs: list[IdeObject] = []
    timed: list[IdeTimedObject] = []
    for entry in entries:
        if isinstance(entry, IdeTimedObject):
            timed.append(entry)
        else:
            objs.append(entry)
    seen: set[int] = set()
    for entry in (*objs, *timed):
        entry.validate()
        if entry.id in seen:
            raise TextFormatError(f"duplicate object id {entry.id} ({entry.model})")
        seen.add(entry.id)
    lines: list[str] = []
    for name, section in (("objs", objs), ("tobj", timed)):
        if section:
            lines.append(name)
            lines.extend(e.to_line() for e in section)
            lines.append("end")
    return "".join(f"{line}\n" for line in lines)


def write_ide(entries: Iterable[IdeEntry], path: Path) -> None:
    """Write an IDE file (LF, ASCII). Raises TextFormatError on invalid entries."""
    write_source(path, format_ide(entries))


def parse_ide(text_or_path: str | Path) -> list[IdeEntry]:
    """Parse ``objs`` and ``tobj`` sections. A ``Path`` is read, a ``str`` is the text.

    Result order: all objs in file order, then all tobj in file order. Ranges are not
    checked here (stock data is parsed leniently); ``validate`` is called on write.
    """
    objs: list[IdeEntry] = []
    timed: list[IdeEntry] = []
    section: str | None = None
    for number, line in clean_lines(read_source(text_or_path)):
        toks = tokens(line)
        if section is None:
            section = toks[0].lower()
            continue
        if toks[0].lower() == "end":
            section = None
            continue
        if section not in ("objs", "tobj"):
            continue
        want = 5 if section == "objs" else 7
        if len(toks) != want:
            raise TextFormatError(f"line {number}: {section} needs {want} fields, got {len(toks)}")
        base = (
            to_int(toks[0], number),
            toks[1],
            toks[2],
            to_float(toks[3], number),
            to_int(toks[4], number),
        )
        if section == "objs":
            objs.append(IdeObject(*base))
        else:
            timed.append(IdeTimedObject(*base, to_int(toks[5], number), to_int(toks[6], number)))
    return [*objs, *timed]


def retune_draw_distances(text: str, draw_distances: Mapping[str, float]) -> tuple[str, int]:
    """``text`` (a whole IDE file, such as one read from the user's install) with the
    draw distance of the named models' ``objs`` and ``tobj`` lines replaced.

    Names match case-insensitively. Every other byte stays as it was (line endings,
    comments, spacing of other lines, other sections), so the result is the stock file
    with only those fields changed. Returns the new text and how many lines changed.
    """
    wanted = {name.lower(): float(dd) for name, dd in draw_distances.items()}
    for name, dd in wanted.items():
        check_finite(f"draw distance of {name}", dd)
        if not 0 <= dd <= MAX_DRAW_DISTANCE:
            raise TextFormatError(f"draw distance {dd} of {name} is out of range")
    out: list[str] = []
    changed = 0
    section: str | None = None
    for raw in text.splitlines(keepends=True):
        body = raw.rstrip("\r\n")
        ending = raw[len(body) :]
        code = body.split("#", 1)[0].strip()
        toks = tokens(code) if code else []
        if toks and section is None:
            section = toks[0].lower()
        elif toks and toks[0].lower() == "end":
            section = None
        elif section in ("objs", "tobj") and len(toks) in (5, 7) and toks[1].lower() in wanted:
            fields = [field.strip() for field in code.split(",")]
            if len(fields) == len(toks):
                fields[3] = fmt_float(wanted[toks[1].lower()], DRAW_DISTANCE_PLACES)
                comment = body[len(body.split("#", 1)[0]) :]
                out.append(", ".join(fields) + comment + ending)
                changed += 1
                continue
        out.append(raw)
    return "".join(out), changed
