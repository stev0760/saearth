"""What kind of San Andreas install a folder holds. Reads only.

The executable is identified the way plugin-sdk does it at run time
(``local/tools/plugin-sdk/shared/GameVersion.cpp``, ``detect_game_id``): one 32-bit
word at a fixed address that differs between the releases. Here the word is read from
the file on disk by mapping the address through the PE section table, which gives the
same answer for executables that are not packed (the common 1.0 US executables are
not). A packed or unknown executable is reported as "not recognised", which is a
warning, not proof of a wrong version.

The main.scm check reuses the expectation of the shop table
(``data/services/stock-doors.txt``, ``expect`` line): an unmodified 1.0 script. A
different script only means the generated map gets no shops.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

GAME_EXE = "gta_sa.exe"
MAIN_SCM = Path("data") / "script" / "main.scm"

# (address, word, id, label, supported). Order as in plugin-sdk's detect_game_id, plus
# its commented-out first test for the original 1.0 US executable.
_SIGNATURES: tuple[tuple[int, int, str, str, bool], ...] = (
    (0x401000, 0x53EC8B55, "1.0-us-compact", "1.0 US (compact executable)", True),
    (0x401000, 0x16197BE9, "1.0-us-hoodlum", "1.0 US", True),
    (0x82457C, 0x94BF, "1.0-us", "1.0 US", True),
    (0x8245BC, 0x94BF, "1.0-eu", "1.0 EU", False),
    (0x8252FC, 0x94BF, "1.01-us", "1.01 US", False),
    (0x82533C, 0x94BF, "1.01-eu", "1.01 EU", False),
    (0x858D51, 0x3539F633, "steam", "Steam (3.0)", False),
    (0x858C61, 0x3539F633, "steam-lv", "Steam (3.0, LV)", False),
)

# Files of an ASI loader, lower case. Silent's loader replaces the stock vorbisFile.dll
# and adds vorbisHooked.dll (the stock game has no vorbisHooked.dll); Ultimate ASI
# Loader is usually installed as dinput8.dll for this game.
SILENT_LOADER = ("vorbisfile.dll", "vorbishooked.dll")
ULTIMATE_LOADER = "dinput8.dll"


@dataclass(frozen=True)
class ExeVersion:
    id: str
    """One of the ids above, "unknown" (not recognised) or "missing"."""
    label: str
    supported: bool
    size: int | None = None


def exe_version(folder: Path) -> ExeVersion:
    exe = folder / GAME_EXE
    try:
        data = exe.read_bytes()
    except OSError:
        return ExeVersion("missing", "no gta_sa.exe", False)
    return identify_exe(data)


def identify_exe(data: bytes) -> ExeVersion:
    """The release of an executable's bytes (see the module docstring)."""
    reader = _PeReader.parse(data)
    if reader is not None:
        for address, word, ident, label, supported in _SIGNATURES:
            if reader.word(address) == word:
                return ExeVersion(ident, label, supported, len(data))
    return ExeVersion("unknown", "not recognised", False, len(data))


@dataclass(frozen=True)
class _PeReader:
    data: bytes
    image_base: int
    sections: tuple[tuple[int, int, int, int], ...]
    """(virtual address, virtual size, raw size, raw offset)."""

    @classmethod
    def parse(cls, data: bytes) -> _PeReader | None:
        try:
            if data[:2] != b"MZ":
                return None
            (pe,) = struct.unpack_from("<I", data, 0x3C)
            if data[pe : pe + 4] != b"PE\x00\x00":
                return None
            (count,) = struct.unpack_from("<H", data, pe + 6)
            (opt_size,) = struct.unpack_from("<H", data, pe + 20)
            (magic,) = struct.unpack_from("<H", data, pe + 24)
            if magic != 0x10B:  # 32-bit images only
                return None
            (base,) = struct.unpack_from("<I", data, pe + 24 + 28)
            table = pe + 24 + opt_size
            sections = []
            for k in range(count):
                vsize, va, rsize, roff = struct.unpack_from("<IIII", data, table + 40 * k + 8)
                sections.append((va, vsize, rsize, roff))
        except struct.error:
            return None
        return cls(data, base, tuple(sections))

    def word(self, address: int) -> int | None:
        rva = address - self.image_base
        for va, vsize, rsize, roff in self.sections:
            if va <= rva < va + max(vsize, rsize):
                offset = rva - va
                if offset + 4 > rsize or roff + offset + 4 > len(self.data):
                    return None
                return int(struct.unpack_from("<I", self.data, roff + offset)[0])
        return None


@dataclass(frozen=True)
class ScriptCheck:
    state: str
    """"stock", "modified", "missing" or "unknown" (the expectation was not readable)."""
    differences: tuple[str, ...] = ()


def main_scm_check(folder: Path) -> ScriptCheck:
    """Whether the folder's main.scm is the unmodified 1.0 script the shops need."""
    from saearth.generate.shop_doors import DoorTableError, load_door_table
    from saearth.scm.stock import StockScmError, read_header

    path = folder / MAIN_SCM
    if not path.is_file():
        return ScriptCheck("missing")
    try:
        header = read_header(path)
    except (OSError, StockScmError) as exc:
        return ScriptCheck("modified", (str(exc),))
    try:
        expect = load_door_table().expect
    except (OSError, DoorTableError) as exc:
        return ScriptCheck("unknown", (f"the shop table could not be read: {exc}",))
    differs = expect.check(
        [n for n, _ in header.streamed], len(header.model_names), header.global_space
    )
    return ScriptCheck("modified" if differs else "stock", tuple(differs))


def asi_loader(folder: Path) -> str | None:
    """Which ASI loader a game folder has: "silent", "ultimate" or None."""
    names = _names(folder)
    if all(name in names for name in SILENT_LOADER):
        return "silent"
    if ULTIMATE_LOADER in names:
        return "ultimate"
    return None


def other_mods(folder: Path) -> list[str]:
    """Plugins and replaced libraries in a game folder that will load in a copy of it:
    .asi files, CLEO and a replaced d3d9.dll (sorted)."""
    names = _names(folder)
    found = sorted(n for n in names if n.endswith(".asi") and n not in _OURS)
    if "d3d9.dll" in names:
        found.append("d3d9.dll")
    if "cleo" in names:
        found.append("cleo (folder)")
    return found


_OURS = frozenset({"modloader.asi", "saearth.asi"})


def _names(folder: Path) -> set[str]:
    try:
        return {p.name.lower() for p in folder.iterdir()}
    except OSError:
        return set()


def looks_like_game_folder(folder: Path) -> bool:
    return (folder / GAME_EXE).is_file() and (folder / "models" / "gta3.img").is_file()
