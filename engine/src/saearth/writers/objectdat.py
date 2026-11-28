"""San Andreas ``data/object.dat``: the physics of models placed as objects.

What the game does with the file (read in gta-reversed ``CObjectData::Initialise``,
``CFileLoader::LoadLevel`` and ``LoadObjectInstance``; docs/spikes/44-knock-over-signs.md):

- It is read once, at the first ``IPL`` line of ``gta.dat``. A row whose model name no
  IDE file loaded before that line defines is skipped, so an IDE whose models need a
  row must come before the first ``IPL`` line.
- Each line is cleaned first (commas and control characters become spaces), then read
  as ``%s %f %f %f %f %f %f %f %d %d %d %d %d`` plus optional fields (fx offset and
  name, breakable values). Lines starting with ``;`` are comments; the first line
  starting with ``*`` ends the file, so rows after it are never read.
- A placed instance of a model with a row becomes a dummy (Dummys pool, 2,500 slots)
  instead of a building, and a real object (Objects pool, 350) while the player is
  within 80 m of it. With mass below 99,998 and an uproot limit below 9,999 it stays
  fixed until a hit harder than the uproot limit (mass times closing speed) frees it.
- Identical rows share one of 160 object-info slots; a row equal to an earlier one
  takes no new slot.

The map's file is the user's own ``object.dat`` with the map's rows inserted before the
end marker (``extend``), written into the map folder (ModLoader takes it in place of the
stock file, as with ``procobj.dat``). No stock row is in the repo.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from ._text import TextFormatError, check_name, fmt_fixed

OBJECT_INFO_SLOTS = 160
"""``CObjectData::NUM_OBJECT_INFOS``: distinct rows the game can hold (5 defaults
included)."""
DEFAULT_SLOTS = 5
UPROOT_NEVER = 9999.0
"""An uproot limit at or above this keeps the object fixed whatever hits it."""
MASS_IMMOVABLE = 99998.0
"""A mass at or above this disables the collision force (never moves)."""
MARKER = "; saearth: rows of the map's own models (docs/spikes/44-knock-over-signs.md)"

DAMAGE_NONE = 0
DAMAGE_CHANGE_MODEL = 1
DAMAGE_SMASH = 20
DAMAGE_CHANGE_THEN_SMASH = 21
DAMAGE_BREAKABLE = 200
DAMAGE_BREAKABLE_REMOVED = 202

RESPONSE_NONE = 0
RESPONSE_LAMPPOST = 1
RESPONSE_SMALLBOX = 2
RESPONSE_BIGBOX = 3
RESPONSE_FENCEPART = 4


@dataclass(frozen=True, slots=True)
class ObjectData:
    """One row: the columns A..L and the fx columns of the stock file's header."""

    name: str
    mass: float
    turn_mass: float
    air_resistance: float
    elasticity: float
    percent_submerged: float
    uproot_limit: float
    damage_multiplier: float
    damage_effect: int = DAMAGE_NONE
    special_response: int = RESPONSE_NONE
    camera_avoid: int = 0
    causes_explosion: int = 0
    fx_type: int = 0
    fx_offset: tuple[float, float, float] = (0.0, 0.0, 0.0)
    fx_name: str = "none"

    def values(self) -> tuple[object, ...]:
        """Every column but the name (two rows with equal values share a game slot)."""
        return (
            self.mass,
            self.turn_mass,
            self.air_resistance,
            self.elasticity,
            self.percent_submerged,
            self.uproot_limit,
            self.damage_multiplier,
            self.damage_effect,
            self.special_response,
            self.camera_avoid,
            self.causes_explosion,
            self.fx_type,
            self.fx_offset,
            self.fx_name.lower(),
        )


def _check(row: ObjectData) -> None:
    check_name("object.dat model name", row.name)
    if not 1.0 <= row.mass <= 99999.0 or not 0.0 < row.turn_mass <= 99999.0:
        raise TextFormatError(f"{row.name}: mass and turn mass must be 1..99999")
    if not 0.0 <= row.air_resistance <= 1.0 or not 0.0 <= row.elasticity <= 1.0:
        raise TextFormatError(f"{row.name}: air resistance and elasticity must be 0..1")
    if not 10.0 <= row.percent_submerged <= 120.0:
        raise TextFormatError(f"{row.name}: percent submerged must be 10..120")
    if row.uproot_limit < 0.0 or row.damage_multiplier < 0.0:
        raise TextFormatError(f"{row.name}: uproot limit and damage multiplier must be >= 0")
    if row.damage_effect >= DAMAGE_BREAKABLE:
        # The breakable effects need the breakable geometry plugin in the model and the
        # breakable columns; our writer emits neither.
        raise TextFormatError(f"{row.name}: breakable damage effects are not supported")
    if row.fx_type != 0 or row.fx_name.lower() != "none":
        raise TextFormatError(f"{row.name}: fx systems are not supported")
    for k in (row.special_response, row.camera_avoid, row.causes_explosion):
        if not 0 <= k <= 255:
            raise TextFormatError(f"{row.name}: flag columns must be 0..255")


def format_row(row: ObjectData) -> str:
    """One line in the stock layout (tab separated, the name followed by a comma)."""
    _check(row)
    floats = (
        row.mass,
        row.turn_mass,
        row.air_resistance,
        row.elasticity,
        row.percent_submerged,
        row.uproot_limit,
        row.damage_multiplier,
    )
    cols = [f"{row.name},"] + [fmt_fixed(v, 2) for v in floats]
    cols += [
        str(row.damage_effect),
        str(row.special_response),
        str(row.camera_avoid),
        str(row.causes_explosion),
        str(row.fx_type),
        " ".join(fmt_fixed(v, 1) for v in row.fx_offset),
        row.fx_name,
    ]
    return "\t".join(cols)


def parse_row(line: str) -> ObjectData | None:
    """A data line read the way the game reads it (commas are spaces); None for blank,
    comment and end-marker lines and for lines the game would not take (fewer than 13
    values)."""
    text = "".join(" " if (c == "," or ord(c) < 32) else c for c in line).strip()
    if not text or text[0] in ";*#":
        return None
    t = text.split()
    if len(t) < 13:
        return None
    try:
        f = [float(v) for v in t[1:8]]
        i = [int(float(v)) for v in t[8:13]]
        off = tuple(float(v) for v in t[13:16]) if len(t) >= 16 else (0.0, 0.0, 0.0)
    except ValueError:
        return None
    return ObjectData(
        t[0],
        f[0],
        f[1],
        f[2],
        f[3],
        f[4],
        f[5],
        f[6],
        damage_effect=i[0],
        special_response=i[1],
        camera_avoid=i[2],
        causes_explosion=i[3],
        fx_type=i[4],
        fx_offset=(off[0], off[1], off[2]),
        fx_name=t[16] if len(t) >= 17 else "none",
    )


def read_rows(text: str) -> list[ObjectData]:
    """The rows the game reads: every data line up to the first ``*`` line."""
    out = []
    for line in text.splitlines():
        stripped = line.replace(",", " ").strip()
        if stripped.startswith("*"):
            break
        row = parse_row(line)
        if row is not None:
            out.append(row)
    return out


def row_names(text: str) -> set[str]:
    """Lower-case model names with a row the game reads."""
    return {r.name.lower() for r in read_rows(text)}


def slots_used(rows: Iterable[ObjectData]) -> int:
    """Object-info slots the rows take: the 5 defaults plus one per distinct row."""
    return DEFAULT_SLOTS + len({r.values() for r in rows})


def extend(stock: str, rows: Sequence[ObjectData], replace: Sequence[ObjectData] = ()) -> str:
    """The user's ``object.dat`` with ``rows`` inserted before its end marker (the first
    line starting with ``*``), or appended when it has none. Rows are written sorted by
    name; a name the stock file already has is refused (the game would keep both, the
    later one winning only for its own model index). ``replace``: rows that take the
    place of the stock row of the same model, line for line (a stock model the map
    copies and gives other physics: the knock-over field fence, docs/spikes/65); a name
    the stock file lacks is added with ``rows``."""
    taken = row_names(stock)
    names = [r.name.lower() for r in rows]
    if len(set(names)) != len(names):
        raise TextFormatError("duplicate model name in the map's object.dat rows")
    clash = sorted(set(names) & taken)
    if clash:
        raise TextFormatError(f"object.dat already has rows for {clash[:5]}")
    swap = {r.name.lower(): r for r in replace}
    if set(swap) & set(names):
        raise TextFormatError("a model is both added and replaced")
    lines = stock.splitlines()
    for k, line in enumerate(lines):
        row = parse_row(line)
        if row is not None and row.name.lower() in swap:
            lines[k] = format_row(swap.pop(row.name.lower()))
    rows = [*rows, *swap.values()]
    ours = [MARKER] + [format_row(r) for r in sorted(rows, key=lambda r: r.name.lower())]
    at = len(lines)
    for k, line in enumerate(lines):
        if line.replace(",", " ").strip().startswith("*"):
            at = k
            break
    out = lines[:at] + ours + [""] + lines[at:]
    return "\r\n".join(out) + "\r\n"


def write_object_dat(
    stock: str, rows: Sequence[ObjectData], path: Path, replace: Sequence[ObjectData] = ()
) -> None:
    """Write the map's ``object.dat`` (``extend``), Latin-1 with CRLF as the stock file."""
    Path(path).write_text(extend(stock, rows, replace), encoding="latin-1", newline="")
