"""Zone files: ``data/info.zon`` (named navigation zones) and ``data/map.zon`` (levels).

Both are IPL-style text with one ``zone`` section. Each line (stock files read only
from the developer's install, and gta-reversed ``CFileLoader::LoadZone``, which scans
``"%s %d %f %f %f %f %f %f %d %s"`` after commas become spaces):

    LABEL, TYPE, X1, Y1, Z1, X2, Y2, Z2, LEVEL, TEXT_KEY

- ``LABEL``: the zone's own label, at most 7 characters, stored upper case (the game
  copies 7 characters into an 8-byte field). Scripts address a zone by it
  (``SET_ZONE_POPULATION_TYPE`` and friends look it up with ``FindZoneByLabel``), and
  boxes that share a label share one zone-info record (population type, gang and dealer
  strength). Stock labels are unique per box but one (``MONINT``).
- ``TYPE``: 0 navigation zone (every stock info.zon line), 1 local navigation zone,
  3 map zone (every stock map.zon line).
- the box: the game keeps whole metres (int16, truncated), edges inclusive.
- ``LEVEL``: 0 countryside, 1 Los Santos, 2 San Fierro, 3 Las Venturas. For map zones it
  is what the game uses to pick police, medic, fire and taxi models; level 0 also stops
  ambulances and fire engines streaming for accidents and fires.
- ``TEXT_KEY``: the GXT key of the name shown on screen, at most 7 characters. Stock
  map.zon lines use ``UNUSED``.

Limits (gta-reversed TheZones.h, the research notes): 380 navigation zones, 380 zone
infos and 39 map zones. ``CTheZones::Init`` creates one of each before the files load
(``SAN_AND`` and ``THEMAP``, both -3000..3000), so a file may add at most 379
navigation zones and 38 map zones. Output: LF endings, ASCII, whole-number coordinates.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ._text import (
    TextFormatError,
    check_int_range,
    clean_lines,
    read_source,
    to_float,
    to_int,
    tokens,
    write_source,
)

INFO_ZON_NAME = "info.zon"
MAP_ZON_NAME = "map.zon"

ZONE_NAVI = 0
ZONE_LOCAL_NAVI = 1
ZONE_MAP = 3
ZONE_TYPES = (ZONE_NAVI, ZONE_LOCAL_NAVI, ZONE_MAP)

LEVEL_COUNTRYSIDE = 0
LEVEL_LOS_SANTOS = 1
LEVEL_SAN_FIERRO = 2
LEVEL_LAS_VENTURAS = 3

MAX_LABEL_LEN = 7
MAX_NAVI_ZONES = 379
"""380 in the game, minus ``SAN_AND`` which the game creates itself."""
MAX_MAP_ZONES = 38
"""39 in the game, minus ``THEMAP``."""
COORD_LIMIT = 32767
"""Coordinates are stored as int16."""
MAP_TEXT_KEY = "UNUSED"

_LABEL_RE = re.compile(r"[A-Z0-9_]+")


@dataclass(frozen=True)
class ZoneLine:
    """One zone line. Coordinates are whole metres; ``x1 <= x2`` and so on."""

    label: str
    zone_type: int
    x1: int
    y1: int
    z1: int
    x2: int
    y2: int
    z2: int
    level: int
    text_key: str


def check_label(what: str, label: str) -> None:
    if not label or len(label) > MAX_LABEL_LEN or not _LABEL_RE.fullmatch(label):
        raise TextFormatError(
            f"{what} {label!r} must be 1..{MAX_LABEL_LEN} characters of A-Z, 0-9 and '_'"
        )


def _check(line: ZoneLine) -> None:
    check_label("zone label", line.label)
    if line.zone_type not in ZONE_TYPES:
        raise TextFormatError(
            f"zone {line.label}: type {line.zone_type} is not one of {ZONE_TYPES}"
        )
    for name in ("x1", "y1", "z1", "x2", "y2", "z2"):
        check_int_range(f"zone {line.label} {name}", getattr(line, name), -COORD_LIMIT, COORD_LIMIT)
    if not (line.x1 <= line.x2 and line.y1 <= line.y2 and line.z1 <= line.z2):
        raise TextFormatError(f"zone {line.label}: box corners are not min then max")
    check_int_range(f"zone {line.label} level", line.level, 0, 3)
    if line.zone_type == ZONE_MAP and line.text_key == MAP_TEXT_KEY:
        return
    check_label(f"zone {line.label} text key", line.text_key)


def format_zon(lines: Iterable[ZoneLine]) -> str:
    """The text of a zone file; lines in the given order (it matters: of two boxes the
    same size, the game shows the one listed first)."""
    items = list(lines)
    navi = sum(1 for z in items if z.zone_type != ZONE_MAP)
    maps = len(items) - navi
    if navi > MAX_NAVI_ZONES:
        raise TextFormatError(f"{navi} navigation zones, the game takes {MAX_NAVI_ZONES}")
    if maps > MAX_MAP_ZONES:
        raise TextFormatError(f"{maps} map zones, the game takes {MAX_MAP_ZONES}")
    out = ["zone"]
    for z in items:
        _check(z)
        out.append(
            f"{z.label}, {z.zone_type}, {z.x1}, {z.y1}, {z.z1}, {z.x2}, {z.y2}, {z.z2}, "
            f"{z.level}, {z.text_key}"
        )
    out.append("end")
    return "\n".join(out) + "\n"


def parse_zon(source: str | Path) -> list[ZoneLine]:
    """Lines of the ``zone`` section. Reads stock files too: their coordinates are
    fractional and are truncated toward zero, as the game does."""
    text = read_source(source)
    section: str | None = None
    found: list[ZoneLine] = []
    for number, line in clean_lines(text):
        word = line.lower()
        if word in ("zone", "end") or ("," not in line and len(tokens(line)) == 1):
            section = None if word == "end" else word
            continue
        if section != "zone":
            continue
        parts = tokens(line)
        if len(parts) != 10:
            raise TextFormatError(f"line {number}: expected 10 fields, got {len(parts)}")
        coords = [int(to_float(p, number)) for p in parts[2:8]]
        found.append(
            ZoneLine(
                label=parts[0].upper(),
                zone_type=to_int(parts[1], number),
                x1=coords[0],
                y1=coords[1],
                z1=coords[2],
                x2=coords[3],
                y2=coords[4],
                z2=coords[5],
                level=to_int(parts[8], number),
                text_key=parts[9].upper(),
            )
        )
    return found


def write_zon(path: Path, lines: Sequence[ZoneLine]) -> None:
    write_source(path, format_zon(lines))


def read_zon(path: Path) -> list[ZoneLine]:
    return parse_zon(path)


class ZoneBox(Protocol):
    """What ``info_lines`` needs of a zone (``saearth.generate.zones.Zone`` has it)."""

    @property
    def label(self) -> str: ...
    @property
    def text_key(self) -> str: ...
    @property
    def x1(self) -> int: ...
    @property
    def y1(self) -> int: ...
    @property
    def z1(self) -> int: ...
    @property
    def x2(self) -> int: ...
    @property
    def y2(self) -> int: ...
    @property
    def z2(self) -> int: ...


def info_lines(zones: Iterable[ZoneBox], level: int = LEVEL_LOS_SANTOS) -> list[ZoneLine]:
    """Navigation zone lines for info.zon, in the given order. The level field of a
    navigation zone is not what sets the level (map.zon does); stock lines use 1."""
    return [
        ZoneLine(z.label, ZONE_NAVI, z.x1, z.y1, z.z1, z.x2, z.y2, z.z2, level, z.text_key)
        for z in zones
    ]


def map_lines(
    level: int = LEVEL_LOS_SANTOS,
    extent: tuple[int, int] = (-3000, 3000),
    z_range: tuple[int, int] = (-500, 2000),
    label: str = "SAEMAP",
) -> list[ZoneLine]:
    """One map zone over the whole core: the level the game uses everywhere in it."""
    lo, hi = extent
    return [ZoneLine(label, ZONE_MAP, lo, lo, z_range[0], hi, hi, z_range[1], level, MAP_TEXT_KEY)]
