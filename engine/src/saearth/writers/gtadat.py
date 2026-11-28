r"""How a mod adds IDE, IPL, IMG and COL files to the game, and a writer for that file.

How ModLoader picks things up (read from the ModLoader 0.3.10 docs shipped in
local/tools/modloader/v0.3.10/modloader/.data/ and the upstream repo
github.com/thelink2012/modloader):

* TESTED IN GAME (2026-11-24, ModLoader 0.3.10): a ``data/gta.dat`` inside a mod
  folder REPLACES the stock ``data/gta.dat``; it is not merged, whatever the "Merge"
  column in ``plugins/gta3/std.data.md`` suggests. ModLoader logs it as
  ``Loading default level file "...<mod>/data/gta.dat"`` and none of the stock lines
  are loaded. A mod's gta.dat must therefore be complete: every stock line that should
  stay, plus the new ones. Its lines are ordinary gta.dat lines, e.g.
  ``IDE DATA\MAPS\mymap\mymap.ide`` and ``IPL DATA\MAPS\mymap\mymap.ipl``.
* The same page: "IDE and IPL that doesn't have a matching gta.dat are NOT loaded", and
  the IDE/IPL file itself is found inside the mod folder by its file name; it does not
  need to sit at the path the line names ("IPL DATA/MAPS/TEST.IPL should be structured
  like modloader/My Map/data/maps/test.ipl ... although this is NOT necessary anymore
  since Mod Loader 0.2.x"). We still mirror the path (``data/maps/<name>/<name>.ide``)
  so the folder works with either rule. CHANGELOG.md of 0.3.x says IDE/IPL files must be
  registered in gta.dat (the 0.2.x "not needed" approach was dropped as error-prone).
* IMG: ``plugins/gta3/std.stream.md``: a custom ``.img`` file is registered with an
  ``IMG``/``CDIMAGE`` line in the mod's gta.dat (std.stream "detours IMG/CDIMAGE ...
  from gta.dat") and placed in the mod folder. Alternative that needs no archive: a
  directory with an ``.img`` extension (``modloader/<Mod>/gta3.img/``) whose loose
  ``.dff``/``.txd``/``.col``/binary ``.ipl`` files are streamed as if they were inside
  that archive. Loose files in the mod folder that match names of stock streamed
  resources override them.
* COL: std.stream lists "Collision Archives (col)" among streamed resources and
  "fixes the COLFILE command in San Andreas". A collision archive that holds many models
  is registered with ``COLFILE <level> <path>`` in gta.dat (level 0 = the main world).
  Per-model ``.col`` files placed in an ``.img`` folder are streamed individually.

Not verified in game yet: the exact relative-path matching of the IMG/COLFILE files in
the mod folder; the docs above are the only source used here.

Output format: one line per entry, ``KIND path`` (``COLFILE level path``), upper-case
keyword, backslash separators like stock gta.dat, LF endings, ASCII. Entries are grouped
by kind in the order IMG/CDIMAGE, COLFILE, IDE, IPL (stock order) keeping input order
inside a group.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path, PurePosixPath, PureWindowsPath

from ._text import TextFormatError, check_int_range, clean_lines, read_source, tokens, write_source

#: File name ModLoader looks for in a mod folder.
GTA_DAT_NAME = "gta.dat"

_PATH_RE = re.compile(r"[A-Za-z0-9_\-.\\]+")


class Kind(Enum):
    IMG = "IMG"
    CDIMAGE = "CDIMAGE"
    COLFILE = "COLFILE"
    IDE = "IDE"
    IPL = "IPL"


_ORDER = {Kind.IMG: 0, Kind.CDIMAGE: 0, Kind.COLFILE: 1, Kind.IDE: 2, Kind.IPL: 3}
_EXTENSIONS = {
    Kind.IMG: ".img",
    Kind.CDIMAGE: ".img",
    Kind.COLFILE: ".col",
    Kind.IDE: ".ide",
    Kind.IPL: ".ipl",
}


def normalize_game_path(path: str) -> str:
    """Backslash separated, relative, no ``..``, no spaces or odd characters."""
    text = path.replace("/", "\\")
    if not text or not _PATH_RE.fullmatch(text):
        raise TextFormatError(
            f"gta.dat path {path!r} may only contain letters, digits, '_', '-', '.' and "
            "path separators (the game reads it with %s, so no spaces)"
        )
    if text.startswith("\\") or PureWindowsPath(text).drive or PurePosixPath(path).is_absolute():
        raise TextFormatError(f"gta.dat path {path!r} must be relative to the game folder")
    if ".." in text.split("\\") or "" in text.split("\\"):
        raise TextFormatError(f"gta.dat path {path!r} has an empty or '..' component")
    return text


@dataclass(frozen=True, slots=True)
class GtaDatLine:
    """One gta.dat line. ``level`` is only used (and required) for COLFILE."""

    kind: Kind
    path: str
    level: int | None = None

    def validate(self) -> None:
        normalized = normalize_game_path(self.path)
        # Stock gta.dat also registers zone files ("IPL DATA\MAP.ZON") as IPL lines.
        allowed = (
            (_EXTENSIONS[self.kind], ".zon") if self.kind is Kind.IPL else (_EXTENSIONS[self.kind],)
        )
        if not normalized.lower().endswith(allowed):
            raise TextFormatError(
                f"{self.kind.value} path {self.path!r} should end with {_EXTENSIONS[self.kind]}"
            )
        if self.kind is Kind.COLFILE:
            if self.level is None:
                raise TextFormatError("COLFILE needs a level")
            check_int_range("COLFILE level", self.level, 0, 255)
        elif self.level is not None:
            raise TextFormatError(f"{self.kind.value} takes no level")

    def to_line(self) -> str:
        self.validate()
        path = normalize_game_path(self.path)
        if self.kind is Kind.COLFILE:
            return f"COLFILE {self.level} {path}"
        return f"{self.kind.value} {path}"


def format_gta_dat(lines: Iterable[GtaDatLine]) -> str:
    """gta.dat text; duplicate lines are rejected."""
    items = list(lines)
    rendered = [(_ORDER[item.kind], item.to_line()) for item in items]
    if len({text.lower() for _, text in rendered}) != len(rendered):
        raise TextFormatError("duplicate gta.dat line")
    ordered = sorted(rendered, key=lambda pair: pair[0])  # stable: keeps input order
    return "".join(f"{text}\n" for _, text in ordered)


def before_first_ipl(stock_lines: Iterable[str], early: Iterable[GtaDatLine]) -> list[str]:
    """``stock_lines`` (gta.dat lines as text) with ``early`` inserted just before the
    first ``IPL`` line (appended when there is none).

    The game reads ``object.dat`` when it meets the first ``IPL`` line (gta-reversed
    ``CFileLoader::LoadLevel``) and skips a row whose model no IDE loaded so far defines,
    so an IDE whose models have object.dat rows must come before that line
    (docs/spikes/44-knock-over-signs.md)."""
    lines = list(stock_lines)
    extra = [item.to_line() for item in early]
    if not extra:
        return lines
    known = {line.strip().lower() for line in lines}
    if any(text.lower() in known for text in extra):
        raise TextFormatError("duplicate gta.dat line")
    for k, line in enumerate(lines):
        if line.strip().upper().startswith("IPL "):
            return lines[:k] + extra + lines[k:]
    return lines + extra


def write_gta_dat(lines: Iterable[GtaDatLine], path: Path) -> None:
    """Write a mod-folder gta.dat. ``path`` is the full file path (use GTA_DAT_NAME)."""
    write_source(path, format_gta_dat(lines))


def parse_gta_dat(text_or_path: str | Path) -> list[GtaDatLine]:
    """Parse IMG/CDIMAGE/COLFILE/IDE/IPL lines; other stock commands (SPLASH, EXIT,
    TEXDICTION, MODELFILE, HIERFILE) are ignored. A ``Path`` is read, a ``str`` is text."""
    result: list[GtaDatLine] = []
    for number, line in clean_lines(read_source(text_or_path)):
        toks = tokens(line)
        try:
            kind = Kind(toks[0].upper())
        except ValueError:
            continue
        if kind is Kind.COLFILE:
            if len(toks) != 3:
                raise TextFormatError(f"line {number}: COLFILE needs a level and a path")
            try:
                level = int(toks[1])
            except ValueError:
                raise TextFormatError(f"line {number}: bad COLFILE level {toks[1]!r}") from None
            result.append(GtaDatLine(kind, toks[2], level))
        else:
            if len(toks) != 2:
                raise TextFormatError(f"line {number}: {kind.value} needs exactly one path")
            result.append(GtaDatLine(kind, toks[1]))
    return result
