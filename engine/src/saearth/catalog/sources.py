"""Read-only access to the inputs of the catalogue in a San Andreas install.

Everything here opens files for reading only; nothing is ever written next to the
install. Paths inside the game's text files use backslashes and arbitrary case, so
they are resolved case-insensitively against the real folder tree.

- ``gta.dat`` and ``default.dat``: the list of IDE and IPL files the game loads.
- IDE files: a lenient parser for the sections the catalogue needs (``objs``,
  ``tobj``, ``anim`` and ``txdp``). The strict parser in ``saearth.writers.ide`` is
  for our own output and rejects stock oddities such as a six-field ``objs`` line.
- IMG v2 archives: the directory, and entry bytes through a read-only memory map.
- ``surfinfo.dat``: the surface (collision material) names, in id order.
"""

from __future__ import annotations

import mmap
import struct
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType

from saearth.writers._text import clean_lines, tokens

IMG_SECTOR = 2048
DAT_FILES = ("data/default.dat", "data/gta.dat")
IMG_FILES = ("models/gta3.img", "models/gta_int.img")
SURFINFO = "data/surfinfo.dat"

#: IDE sections that define static (map) models. ``anim`` models are static objects
#: with a baked animation (rotating signs, doors); they are placed like any other.
STATIC_SECTIONS = ("objs", "tobj", "anim")


class SourceError(ValueError):
    """A required input is missing or unreadable."""


def resolve(root: Path, relative: str) -> Path:
    """``relative`` (any case, either slash) inside ``root``, matched against the real
    folder listing one component at a time: an exact name wins, else the first
    case-insensitive match in sorted order. The result therefore carries the on-disk
    spelling on every platform. A component that does not exist is kept as written,
    so the result can be checked with ``is_file``."""
    current = root
    for part in relative.replace("\\", "/").split("/"):
        if not part or part == ".":
            continue
        chosen = part
        if current.is_dir():
            names = sorted(child.name for child in current.iterdir())
            if part not in names:
                lower = part.lower()
                chosen = next((n for n in names if n.lower() == lower), part)
        current = current / chosen
    return current


@dataclass(frozen=True, slots=True)
class DatLine:
    """One ``IDE`` or ``IPL`` line of a .dat file, path as written (backslashes)."""

    kind: str  # "ide" or "ipl"
    path: str
    dat: str  # which .dat file listed it


def read_dat_lines(install: Path) -> list[DatLine]:
    """IDE and IPL lines of default.dat then gta.dat, in the order the game reads them."""
    out: list[DatLine] = []
    for dat in DAT_FILES:
        path = resolve(install, dat)
        if not path.is_file():
            raise SourceError(f"{dat} not found in the SA install")
        for _number, line in clean_lines(path.read_bytes().decode("latin-1")):
            head, _, rest = line.partition(" ")
            kind = head.lower()
            if kind in ("ide", "ipl") and rest.strip():
                out.append(DatLine(kind, rest.strip(), dat))
    return out


@dataclass(frozen=True, slots=True)
class IdeDef:
    """One static model definition line."""

    id: int
    name: str
    txd: str
    draw_distance: float
    flags: int
    section: str  # objs, tobj or anim
    time_on: int | None = None
    time_off: int | None = None
    anim: str | None = None


@dataclass(frozen=True, slots=True)
class IdeFile:
    models: list[IdeDef]
    #: (child txd, parent txd) pairs from the ``txdp`` section.
    txd_parents: list[tuple[str, str]]
    skipped_lines: int


def _number(token: str) -> float:
    return float(token)


def parse_ide_lenient(text: str) -> IdeFile:
    """Static model lines and txd parents. Unknown sections are skipped; a malformed
    line is counted in ``skipped_lines`` instead of raising (stock data is not ours)."""
    models: list[IdeDef] = []
    parents: list[tuple[str, str]] = []
    skipped = 0
    section: str | None = None
    for _, line in clean_lines(text):
        toks = tokens(line)
        if section is None:
            section = toks[0].lower()
            continue
        if toks[0].lower() == "end":
            section = None
            continue
        try:
            if section == "objs" and len(toks) in (5, 6):
                # Six fields is the older form with a mesh count before the distance.
                dd = toks[4] if len(toks) == 6 else toks[3]
                models.append(
                    IdeDef(int(toks[0]), toks[1], toks[2], _number(dd), int(toks[-1]), "objs")
                )
            elif section == "tobj" and len(toks) == 7:
                models.append(
                    IdeDef(
                        int(toks[0]),
                        toks[1],
                        toks[2],
                        _number(toks[3]),
                        int(toks[4]),
                        "tobj",
                        time_on=int(toks[5]),
                        time_off=int(toks[6]),
                    )
                )
            elif section == "anim" and len(toks) == 6:
                models.append(
                    IdeDef(
                        int(toks[0]),
                        toks[1],
                        toks[2],
                        _number(toks[4]),
                        int(toks[5]),
                        "anim",
                        anim=toks[3],
                    )
                )
            elif section == "txdp" and len(toks) == 2:
                parents.append((toks[0], toks[1]))
            elif section in ("objs", "tobj", "anim", "txdp"):
                skipped += 1
        except ValueError:
            skipped += 1
    return IdeFile(models, parents, skipped)


@dataclass(frozen=True, slots=True)
class ImgEntry:
    name: str
    offset: int  # bytes
    size: int  # bytes, sector-rounded (the directory stores sectors)


class ImgArchive:
    """An IMG v2 archive opened read-only. Use as a context manager."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._file = path.open("rb")
        try:
            head = self._file.read(8)
            if len(head) < 8 or head[:4] != b"VER2":
                raise SourceError(f"{path.name} is not an IMG version 2 archive")
            (count,) = struct.unpack("<I", head[4:8])
            directory = self._file.read(32 * count)
            if len(directory) != 32 * count:
                raise SourceError(f"{path.name}: directory is truncated")
            self.directory_bytes = head + directory
            entries: list[ImgEntry] = []
            for i in range(count):
                offset, sectors, sectors2 = struct.unpack_from("<IHH", directory, 32 * i)
                raw = directory[32 * i + 8 : 32 * i + 32].split(b"\x00", 1)[0]
                size = max(sectors, sectors2) * IMG_SECTOR
                entries.append(ImgEntry(raw.decode("latin-1"), offset * IMG_SECTOR, size))
            self.entries = entries
            self._map = mmap.mmap(self._file.fileno(), 0, access=mmap.ACCESS_READ)
        except BaseException:
            self._file.close()
            raise
        self.by_name: dict[str, ImgEntry] = {}
        for entry in entries:
            self.by_name.setdefault(entry.name.lower(), entry)

    def read(self, entry: ImgEntry) -> bytes:
        """Entry bytes, sector padded (the directory does not store the exact size)."""
        end = min(entry.offset + entry.size, len(self._map))
        return self._map[entry.offset : end]

    def close(self) -> None:
        self._map.close()
        self._file.close()

    def __enter__(self) -> ImgArchive:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def iter_extension(self, extension: str) -> Iterator[ImgEntry]:
        suffix = "." + extension.lower()
        for entry in self.entries:
            if entry.name.lower().endswith(suffix):
                yield entry


def read_surface_names(install: Path) -> list[str]:
    """Surface names in id order (the first column of each data line of
    surfinfo.dat). Empty when the file is missing; ids are then shown as numbers."""
    path = resolve(install, SURFINFO)
    if not path.is_file():
        return []
    names = []
    for _, line in clean_lines(path.read_bytes().decode("latin-1")):
        names.append(line.split()[0])
    return names
