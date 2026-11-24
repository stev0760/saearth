"""San Andreas ``data/water.dat``: water planes (quads and triangles).

Layout (gtamods.com/wiki/Water.dat is a stub for SA; the layout below follows the
GTAForums "SADoc: water.dat" topic and was checked against the stock file, read only)::

    processed
    x y z  flow_x flow_y wave_amplitude wave_frequency   (x3 or x4 corners)  flags

The first line is the literal word ``processed`` (a stock-file header). Each following
line is one plane: 3 corners (triangle, 22 fields) or 4 corners (quad, 29 fields) of
seven numbers each, then one integer. Stock separation is whitespace; we use four spaces
between corners and two before the flag like the stock file. Corner order of quads in
the stock file is (min x, min y), (max x, min y), (min x, max y), (max x, max y).

Field names for the four per-corner parameters are the best reading of the sources:
the 4th and 5th are the flow (current) speed along x and y (0 in nearly all stock
planes) and the 6th and 7th the wave amplitude and frequency/size (stock values such
as 0.199 / 0.241). The names are unverified in game. The trailing integer is the
visibility/type flag: stock uses 1 (visible, 284 planes), 3 (21 planes) and 0
(invisible, 2 planes); ``VISIBLE`` documents 1 and the others are passed through.

Number formatting: every number is written with exactly 5 decimals, the stock file's
precision for the parameter columns (x/y/z are whole numbers there, so 5 decimals is
exact for them and simply a bit longer). Fixed width keeps output stable.

ModLoader merges ``water.dat`` from a mod folder (std.data.md, "water.dat: Override,
Merge"), so a mod-folder ``data/water.dat`` does not need to replace the whole file.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from ._text import (
    TextFormatError,
    check_finite,
    check_int_range,
    clean_lines,
    fmt_fixed,
    read_source,
    to_float,
    to_int,
    tokens,
    write_source,
)

HEADER = "processed"
PLACES = 5
VISIBLE = 1
#: Water planes beyond the world are pointless; only catches unit mix-ups.
MAX_COORD = 100000.0


@dataclass(frozen=True, slots=True)
class WaterVertex:
    x: float
    y: float
    z: float
    flow_x: float = 0.0
    flow_y: float = 0.0
    wave_amplitude: float = 0.0
    wave_frequency: float = 0.0

    def _values(self) -> tuple[float, ...]:
        return (
            self.x,
            self.y,
            self.z,
            self.flow_x,
            self.flow_y,
            self.wave_amplitude,
            self.wave_frequency,
        )

    def validate(self) -> None:
        for value in self._values():
            check_finite("water vertex value", value)
            if abs(value) > MAX_COORD:
                raise TextFormatError(f"water vertex value {value} is out of range")

    def to_text(self) -> str:
        self.validate()
        return " ".join(fmt_fixed(v, PLACES) for v in self._values())


@dataclass(frozen=True, slots=True)
class WaterPlane:
    """A triangle (3 vertices) or quad (4 vertices) plus the trailing flag."""

    vertices: tuple[WaterVertex, ...]
    flags: int = VISIBLE

    def validate(self) -> None:
        if len(self.vertices) not in (3, 4):
            raise TextFormatError(f"a water plane has 3 or 4 corners, got {len(self.vertices)}")
        for vertex in self.vertices:
            vertex.validate()
        check_int_range("water flags", self.flags, 0, 255)

    def to_line(self) -> str:
        self.validate()
        return "    ".join(v.to_text() for v in self.vertices) + f"  {self.flags}"


def format_water(planes: Iterable[WaterPlane]) -> str:
    """water.dat text: header line, then one line per plane in input order."""
    lines = [HEADER]
    lines.extend(plane.to_line() for plane in planes)
    return "".join(f"{line}\n" for line in lines)


def write_water(planes: Iterable[WaterPlane], path: Path) -> None:
    """Write a water.dat (LF, ASCII). Raises TextFormatError on invalid planes."""
    write_source(path, format_water(planes))


def parse_water(text_or_path: str | Path) -> list[WaterPlane]:
    """Parse water.dat. A ``Path`` is read, a ``str`` is the text. The ``processed``
    header is optional."""
    planes: list[WaterPlane] = []
    for number, line in clean_lines(read_source(text_or_path)):
        toks = tokens(line)
        if toks == [HEADER]:
            continue
        if len(toks) not in (22, 29):
            raise TextFormatError(
                f"line {number}: a water plane needs 22 or 29 fields, got {len(toks)}"
            )
        corners = (len(toks) - 1) // 7
        vertices = tuple(
            WaterVertex(*(to_float(t, number) for t in toks[i * 7 : i * 7 + 7]))
            for i in range(corners)
        )
        planes.append(WaterPlane(vertices, to_int(toks[-1], number)))
    return planes
