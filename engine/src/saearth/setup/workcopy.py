"""The game work copy: a full copy of the user's game folder that is the only game
folder the tool writes into, and the add-ons it needs (ASI loader, ModLoader, the
runtime plugin).

A work copy carries the marker file ``.saearth-work-copy`` (the same one
``tools/workcopy.py`` writes). Nothing is ever written into a folder without it, and
the game folder itself is only read.
"""

from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from saearth import _platform
from saearth.setup.gameinfo import GAME_EXE, SILENT_LOADER, ULTIMATE_LOADER, looks_like_game_folder

MARKER = ".saearth-work-copy"
PARTIAL_SUFFIX = ".partial"
PARTIAL_MARKER = ".saearth-work-copy-partial"
MODLOADER_ASI = "modloader.asi"
MODLOADER_DIR = "modloader"
PLUGIN_ASI = "saearth.asi"
_CHUNK = 8 << 20
_SPARE_BYTES = 512 << 20
"""Free space to keep beyond the copy itself."""

Progress = Callable[[float, str], None]


class WorkCopyError(RuntimeError):
    """A work-copy step cannot be done. ``why`` and ``fix`` are for the user."""

    def __init__(self, message: str, why: str = "", fix: str = "") -> None:
        super().__init__(message)
        self.why = why
        self.fix = fix


def is_work_copy(folder: Path) -> bool:
    return (folder / MARKER).is_file()


def require_work_copy(folder: Path) -> None:
    if not is_work_copy(folder):
        raise WorkCopyError(
            f"{folder} is not a work copy made by this tool",
            "The tool only ever writes into a folder it created itself, so it cannot "
            "damage a game folder by mistake.",
            "Create a work copy first, or choose the folder of one you made before.",
        )


def folder_size(folder: Path) -> tuple[int, int]:
    """(bytes, files) under a folder."""
    total = files = 0
    for path in _walk(folder):
        total += path.stat().st_size
        files += 1
    return total, files


def _walk(folder: Path) -> Iterator[Path]:
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            yield path


def _existing_parent(path: Path) -> Path:
    for candidate in (path, *path.parents):
        if candidate.exists():
            return candidate
    return path


def free_bytes(path: Path) -> int | None:
    try:
        return shutil.disk_usage(_existing_parent(path)).free
    except OSError:
        return None


def check_target(install: Path, target: Path) -> None:
    """Refuse a work-copy location that overlaps the game folder or is in use."""
    if _platform.inside(target, install) or _platform.inside(install, target):
        raise WorkCopyError(
            "The work copy cannot be inside the game folder, or the game folder inside it",
            "The game folder is never written to; a copy inside it would change it.",
            "Choose a folder somewhere else, for example the suggested one.",
        )
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        if is_work_copy(target):
            raise WorkCopyError(
                f"There is already a work copy at {target}",
                "A work copy is only made once.",
                "Use it as it is (choose it as the work copy), or pick another folder.",
            )
        raise WorkCopyError(
            f"{target} already exists and is not empty",
            "The tool does not copy into a folder that holds other files.",
            "Pick a new or empty folder.",
        )


def create(install: Path, target: Path, progress: Progress) -> dict[str, object]:
    """Copy the game folder to ``target`` (into ``<target>.partial`` first, renamed at
    the end, so an interrupted copy is never taken for a finished one)."""
    if not looks_like_game_folder(install):
        raise WorkCopyError(
            f"{install} does not look like a San Andreas folder",
            "It has no gta_sa.exe or no models/gta3.img.",
            "Choose the game folder first.",
        )
    check_target(install, target)
    total, count = folder_size(install)
    free = free_bytes(target)
    if free is not None and free < total + _SPARE_BYTES:
        raise WorkCopyError(
            f"Not enough free space for the work copy ({_gb(total)} needed, {_gb(free)} free)",
            "The work copy is a full copy of the game folder.",
            "Free some space on that drive or choose a folder on another drive.",
        )
    partial = target.with_name(target.name + PARTIAL_SUFFIX)
    if partial.exists():
        if not (partial / PARTIAL_MARKER).is_file():
            raise WorkCopyError(
                f"{partial} exists and was not made by this tool",
                "The copy is made in that folder first.",
                "Move or delete that folder, or pick another location.",
            )
        progress(0.0, "removing an earlier unfinished copy")
        shutil.rmtree(partial)
    partial.mkdir(parents=True)
    (partial / PARTIAL_MARKER).write_text("Unfinished SAndbox Earth work copy.\n", "utf-8")
    done = 0
    last = -1.0
    for source in _walk(install):
        relative = source.relative_to(install)
        dest = partial / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        with source.open("rb") as src, dest.open("wb") as out:
            while chunk := src.read(_CHUNK):
                out.write(chunk)
                done += len(chunk)
                fraction = done / total if total else 1.0
                if fraction - last >= 0.005:
                    last = fraction
                    progress(
                        0.99 * fraction, f"copying {_gb(done)} of {_gb(total)}: {relative.name}"
                    )
        shutil.copystat(source, dest)
    (partial / MARKER).write_text(
        "Created by SAndbox Earth as a work copy of the game. Safe to delete this whole "
        "folder; the game folder it was copied from is never changed.\n",
        encoding="utf-8",
    )
    (partial / PARTIAL_MARKER).unlink()
    if target.exists():
        target.rmdir()  # checked empty above
    partial.rename(target)
    progress(1.0, "done")
    return {"path": str(target), "bytes": total, "files": count}


def _gb(n: int) -> str:
    return f"{n / 1e9:.1f} GB"


# --------------------------------------------------------------------------------------
# Add-ons from a download the user made: a folder or a .zip file
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Source:
    """Files of a folder or a zip archive, by relative POSIX path."""

    files: dict[str, Callable[[], bytes]]

    def find(self, name: str) -> list[str]:
        return sorted(p for p in self.files if PurePosixPath(p).name.lower() == name)


_MAX_MEMBER_BYTES = 64 << 20
_MAX_ARCHIVE_BYTES = 256 << 20
_WINDOWS_DEVICES = frozenset(
    ["con", "prn", "aux", "nul"] + [f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10)]
)


def _safe_member(name: str) -> bool:
    """Whether a zip member name is a plain relative path that stays inside the folder
    it is unpacked into, on every OS: no absolute paths or drive letters, no "." or
    ".." parts, no ":" (Windows streams), no device names, no names Windows would
    silently change (trailing dot or space), no control characters."""
    if not name or name.startswith("/"):
        return False
    parts = name.split("/")
    for part in parts:
        if part in ("", ".", ".."):
            return False
        if ":" in part or any(ord(c) < 32 for c in part) or part[-1] in ". ":
            return False
        if part.split(".")[0].lower() in _WINDOWS_DEVICES:
            return False
    return True


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    return (info.external_attr >> 16) & 0o170000 == 0o120000


def _target(work_copy: Path, parts: tuple[str, ...]) -> Path:
    dest = work_copy.joinpath(*parts)
    if not _platform.inside(dest, work_copy) or dest == work_copy:
        raise WorkCopyError(
            f"{'/'.join(parts)} would be written outside the work copy",
            "The tool only writes inside the work copy.",
            "Download the release again from its own page and choose that file.",
        )
    return dest


def _zip_reader(archive: zipfile.ZipFile, member: str) -> Callable[[], bytes]:
    return lambda: archive.read(member)


def _open_source(path: Path) -> _Source:
    if path.is_dir():
        files: dict[str, Callable[[], bytes]] = {}
        for item in _walk(path):
            files[item.relative_to(path).as_posix()] = item.read_bytes
        return _Source(files)
    if path.is_file() and zipfile.is_zipfile(path):
        archive = zipfile.ZipFile(path)
        out: dict[str, Callable[[], bytes]] = {}
        total = 0
        for info in archive.infolist():
            if info.is_dir() or _is_symlink(info):
                continue
            name = info.filename.replace("\\", "/")
            if not _safe_member(name):
                continue
            total += info.file_size
            if info.file_size > _MAX_MEMBER_BYTES or total > _MAX_ARCHIVE_BYTES:
                raise WorkCopyError(
                    f"{path} unpacks to more than an add-on can be",
                    "The archive is much larger inside than any ModLoader or ASI loader "
                    "release, so it is not unpacked.",
                    "Download the release again from its own page and choose that file.",
                )
            out[name] = _zip_reader(archive, info.filename)
        return _Source(out)
    raise WorkCopyError(
        f"{path} is not a folder or a .zip file",
        "The download must be the .zip file itself, or the folder you unpacked it into.",
        "Choose the downloaded .zip file or the unpacked folder.",
    )


def install_modloader(work_copy: Path, source: Path) -> dict[str, object]:
    """Install ModLoader from its release (.zip, or the unpacked folder): modloader.asi
    and the modloader folder go into the work copy; mods already there are kept."""
    require_work_copy(work_copy)
    src = _open_source(source)
    asi = src.find(MODLOADER_ASI)
    if not asi:
        raise WorkCopyError(
            f"No modloader.asi in {source}",
            "This does not look like a ModLoader release.",
            "Download the ModLoader release .zip (see the link) and choose that file.",
        )
    prefix = PurePosixPath(asi[0]).parent
    count = 0
    for name, read in sorted(src.files.items()):
        rel = PurePosixPath(name)
        try:
            inner = rel.relative_to(prefix)
        except ValueError:
            continue
        top = inner.parts[0].lower()
        if inner.as_posix().lower() != MODLOADER_ASI and top != MODLOADER_DIR:
            continue
        dest = _target(work_copy, inner.parts)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(read())
        count += 1
    (work_copy / MODLOADER_DIR).mkdir(exist_ok=True)
    return {"installed": "modloader", "files": count}


def install_asi_loader(work_copy: Path, source: Path) -> dict[str, object]:
    """Install an ASI loader from its download: Silent's ASI Loader (vorbisFile.dll and
    vorbisHooked.dll) or Ultimate ASI Loader (dinput8.dll)."""
    require_work_copy(work_copy)
    src = _open_source(source)
    silent = [src.find(name) for name in SILENT_LOADER]
    if all(silent):
        picks = [found[0] for found in silent]
        kind = "silent"
    elif src.find(ULTIMATE_LOADER):
        picks = [src.find(ULTIMATE_LOADER)[0]]
        kind = "ultimate"
    else:
        raise WorkCopyError(
            f"No ASI loader files in {source}",
            "An ASI loader is vorbisFile.dll with vorbisHooked.dll (Silent's ASI Loader) "
            "or dinput8.dll (Ultimate ASI Loader).",
            "Choose the downloaded loader .zip file or the folder you unpacked it into.",
        )
    for name in picks:
        target = _target(work_copy, (_proper_name(PurePosixPath(name).name),))
        target.write_bytes(src.files[name]())
    return {"installed": f"asi-loader:{kind}", "files": len(picks)}


SILENTPATCH_ASI = "SilentPatchSA.asi"
SILENTPATCH_INI = "SilentPatchSA.ini"
SILENTPATCH_SKIPPED = ".saearth-skip-silentpatch"
"""In the work copy: the user chose to go without SilentPatch for this copy."""
_ASI_FOLDERS = ("", "scripts", "plugins")
"""Where ASI loaders look for .asi files: next to the exe, scripts/, plugins/."""


def install_silentpatch(work_copy: Path, source: Path) -> dict[str, object]:
    """Install SilentPatch for San Andreas from its release (.zip, or the unpacked
    folder): SilentPatchSA.asi goes next to gta_sa.exe, and SilentPatchSA.ini too unless
    the copy has one already (the user's own settings are kept). A skip made earlier is
    taken back."""
    require_work_copy(work_copy)
    src = _open_source(source)
    asi = src.find(SILENTPATCH_ASI.lower())
    if not asi:
        raise WorkCopyError(
            f"No {SILENTPATCH_ASI} in {source}",
            "This does not look like a SilentPatch release for San Andreas (SilentPatchSA.zip).",
            "Download SilentPatchSA.zip from its release page and choose that file.",
        )
    _target(work_copy, (SILENTPATCH_ASI,)).write_bytes(src.files[asi[0]]())
    count = 1
    ini = src.find(SILENTPATCH_INI.lower())
    if ini and not (work_copy / SILENTPATCH_INI).exists():
        _target(work_copy, (SILENTPATCH_INI,)).write_bytes(src.files[ini[0]]())
        count += 1
    (work_copy / SILENTPATCH_SKIPPED).unlink(missing_ok=True)
    return {"installed": "silentpatch", "files": count}


def find_silentpatch(work_copy: Path) -> Path | None:
    """SilentPatchSA.asi where an ASI loader finds it (next to the exe, scripts/ or
    plugins/; any letter case), or None."""
    for folder in _ASI_FOLDERS:
        place = work_copy / folder if folder else work_copy
        try:
            for item in place.iterdir():
                if item.name.lower() == SILENTPATCH_ASI.lower() and item.is_file():
                    return item
        except OSError:
            continue
    return None


def silentpatch_skipped(work_copy: Path) -> bool:
    return (work_copy / SILENTPATCH_SKIPPED).is_file()


def skip_silentpatch(work_copy: Path, skip: bool) -> None:
    """Mark (or unmark) that this copy goes without SilentPatch. Writes only a marker
    file in the work copy."""
    require_work_copy(work_copy)
    marker = work_copy / SILENTPATCH_SKIPPED
    if skip:
        marker.write_text(
            "SAndbox Earth: the user chose to play this copy without SilentPatch.\n",
            encoding="utf-8",
        )
    else:
        marker.unlink(missing_ok=True)


def _proper_name(name: str) -> str:
    lower = name.lower()
    return {"vorbisfile.dll": "vorbisFile.dll", "vorbishooked.dll": "vorbisHooked.dll"}.get(
        lower, lower
    )


def bundled_plugin(configured: Path | None) -> Path | None:
    """The runtime plugin to install: the configured file, else one next to the engine
    executable (a release bundle), else the build output of a source checkout."""
    candidates: list[Path] = [configured] if configured is not None else []
    candidates.append(Path(sys.executable).resolve().parent / PLUGIN_ASI)
    candidates.append(Path(__file__).resolve().parents[4] / "plugin" / "build" / PLUGIN_ASI)
    for path in candidates:
        if path.is_file():
            return path
    return None


def file_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


def install_plugin(work_copy: Path, plugin: Path) -> dict[str, object]:
    require_work_copy(work_copy)
    shutil.copyfile(plugin, work_copy / PLUGIN_ASI)
    return {"installed": "plugin", "files": 1, "from": str(plugin)}


def has_modloader(work_copy: Path) -> bool:
    try:
        names = {p.name.lower() for p in work_copy.iterdir()}
    except OSError:
        return False
    return MODLOADER_ASI in names and (work_copy / MODLOADER_DIR).is_dir()


def has_exe(folder: Path) -> bool:
    return (folder / GAME_EXE).is_file()
