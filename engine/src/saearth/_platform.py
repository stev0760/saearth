"""The one place OS-specific behaviour is allowed to live."""

from __future__ import annotations

import os
import string
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

APP_DIR_NAME = "saearth"
SETTINGS_FILE = "settings.json"

# Where San Andreas is usually installed, relative to a drive or Program Files root.
# Only probed (read), never written.
_GAME_FOLDER_NAMES = (
    Path("Rockstar Games") / "GTA San Andreas",
    Path("Rockstar Games") / "Grand Theft Auto San Andreas",
    Path("GTA San Andreas"),
    Path("Grand Theft Auto San Andreas"),
    Path("Games") / "GTA San Andreas",
    Path("Steam") / "steamapps" / "common" / "Grand Theft Auto San Andreas",
    Path("SteamLibrary") / "steamapps" / "common" / "Grand Theft Auto San Andreas",
)

# Registry values older installers wrote (read only).
_REGISTRY_KEYS = (
    (r"SOFTWARE\WOW6432Node\Rockstar Games\GTA San Andreas\Installation", "ExePath"),
    (r"SOFTWARE\Rockstar Games\GTA San Andreas\Installation", "ExePath"),
)


def _user_data_root(env: Mapping[str, str]) -> Path:
    if sys.platform == "win32":
        base = env.get("LOCALAPPDATA")
        return Path(base) if base else Path.home() / "AppData" / "Local"
    base = env.get("XDG_DATA_HOME")
    return Path(base) if base else Path.home() / ".local" / "share"


def engine_command() -> list[str]:
    """How another program starts this same engine: the bundled executable in a
    release, else this Python with the package."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, "-m", "saearth"]


def default_library_dir(env: Mapping[str, str]) -> Path:
    """Per-user data directory used when SAEARTH_LIBRARY is unset."""
    return _user_data_root(env) / APP_DIR_NAME / "library"


WORK_COPY_NAME = "SAndbox Earth work copy"


def default_work_copy_dir(env: Mapping[str, str]) -> Path:
    """Suggested place for the game work copy: a visible folder in the user's home
    (not a hidden data folder, not Program Files)."""
    home = env.get("USERPROFILE") if sys.platform == "win32" else env.get("HOME")
    return (Path(home) if home else Path.home()) / WORK_COPY_NAME


def default_settings_path(env: Mapping[str, str]) -> Path:
    """Per-user settings file used when SAEARTH_SETTINGS is unset."""
    if sys.platform == "win32":
        base = env.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Roaming"
    else:
        base = env.get("XDG_CONFIG_HOME")
        root = Path(base) if base else Path.home() / ".config"
    return root / APP_DIR_NAME / SETTINGS_FILE


def game_can_run_natively() -> bool:
    """The game, the runtime plugin and Sanny Builder are 32-bit Windows programs."""
    return sys.platform == "win32"


def filesystem_roots() -> list[Path]:
    """Top-level folders a folder browser starts from: drives on Windows, else / and
    the home folder."""
    if sys.platform == "win32":
        return [Path(f"{letter}:\\") for letter in string.ascii_uppercase if _drive(letter)]
    return [Path("/"), Path.home()]


def _drive(letter: str) -> bool:
    try:
        return Path(f"{letter}:\\").exists()
    except OSError:
        return False


def downloads_dir() -> Path:
    """The user's usual Downloads folder (it may not exist)."""
    return Path.home() / "Downloads"


def game_folder_candidates(env: Mapping[str, str]) -> list[Path]:
    """Folders where San Andreas may be installed, from common install locations and
    (on Windows) the installer's registry entry. Not checked for a game; may repeat."""
    roots: list[Path] = []
    if sys.platform == "win32":
        for key in ("ProgramFiles(x86)", "ProgramFiles", "ProgramW6432"):
            value = env.get(key)
            if value:
                roots.append(Path(value))
        roots += filesystem_roots()
        found = list(_registry_game_folders())
    else:
        home = Path.home()
        roots += [home / ".steam" / "steam", home / ".local" / "share", home / "Games"]
        found = []
    for root in roots:
        found += [root / name for name in _GAME_FOLDER_NAMES]
    return found


def _registry_game_folders() -> list[Path]:
    if sys.platform != "win32":
        return []
    import winreg

    out: list[Path] = []
    for key, value in _REGISTRY_KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
                raw, _ = winreg.QueryValueEx(handle, value)
        except OSError:
            continue
        text = str(raw).strip().strip('"')
        if text:
            path = Path(text)
            out.append(path.parent if path.suffix.lower() == ".exe" else path)
    return out


def same_folder(a: Path, b: Path) -> bool:
    """Whether two paths name the same folder, case-insensitively where the OS is."""
    return _norm(a) == _norm(b)


def inside(child: Path, parent: Path) -> bool:
    """Whether ``child`` is ``parent`` or lies under it (by name; no symlink tricks)."""
    c, p = _norm(child), _norm(parent)
    return c == p or c.startswith(p.rstrip(os.sep) + os.sep)


def folder_key(path: Path) -> str:
    """A comparable form of a path (absolute, normalised, case-folded where the OS is)."""
    return _norm(path)


def _norm(path: Path) -> str:
    return os.path.normcase(os.path.normpath(Path(path).absolute()))


def process_running(exe_name: str) -> bool:
    """Whether a process with this executable name runs (Windows: tasklist). Elsewhere
    the game cannot run natively, so False."""
    if sys.platform != "win32":
        return False
    import subprocess

    try:
        done = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {exe_name}", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return exe_name.lower() in done.stdout.lower()


def running_images(exe_name: str) -> list[Path | None]:
    """Where each running process with this executable name was started from: one entry
    per process, its full image path, or None when it cannot be read (for example a
    game started as administrator). Windows: tasklist for the process ids, then the
    image path of each. Linux: a Wine process shows the Windows path in its command
    line; a ``Z:`` path maps to ``/``, any other drive is unknown (None). Elsewhere: no
    processes."""
    if sys.platform == "win32":
        return [_windows_image(pid) for pid in _windows_pids(exe_name)]
    if sys.platform.startswith("linux"):
        return _wine_images(exe_name, Path("/proc"))
    return []


def _windows_pids(exe_name: str) -> list[int]:
    import csv
    import subprocess

    try:
        done = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {exe_name}", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return []
    pids = []
    for row in csv.reader(done.stdout.splitlines()):
        if len(row) >= 2 and row[0].lower() == exe_name.lower() and row[1].isdigit():
            pids.append(int(row[1]))
    return pids


def _windows_image(pid: int) -> Path | None:
    """The full image path of a process, or None when Windows does not tell."""
    import ctypes
    from ctypes import wintypes

    query_limited_information = 0x1000
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined,unused-ignore]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    handle = kernel32.OpenProcess(query_limited_information, False, pid)
    if not handle:
        return None
    try:
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        ok = kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size))
        return Path(buffer.value) if ok and buffer.value else None
    finally:
        kernel32.CloseHandle(handle)


def _wine_images(exe_name: str, proc: Path) -> list[Path | None]:
    found: list[Path | None] = []
    try:
        entries = sorted(proc.iterdir())
    except OSError:
        return found
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            argv0 = (entry / "cmdline").read_bytes().split(b"\0", 1)[0].decode("utf-8", "replace")
        except OSError:
            continue
        windows = argv0.replace("/", "\\")
        if not windows.lower().endswith("\\" + exe_name.lower()) and windows.lower() != (
            exe_name.lower()
        ):
            continue
        if windows[:3].lower() == "z:\\":
            found.append(Path("/" + windows[3:].replace("\\", "/")))
        elif argv0.startswith("/"):
            found.append(Path(argv0))
        else:
            found.append(None)
    return found


def start_program(exe: Path) -> int:
    """Start a program in its own folder, detached from the engine; returns its PID."""
    import subprocess

    flags = 0
    if sys.platform == "win32":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    process = subprocess.Popen([str(exe)], cwd=exe.parent, creationflags=flags)
    return process.pid


class FileLock:
    """An exclusive lock held on a file for as long as this object is open, between
    processes. The operating system releases it when the holding process ends, however
    it ends, so a lock file left behind by a crash never blocks anyone (stale-safe
    without process ids). Windows: ``msvcrt.locking`` on the first byte; elsewhere
    ``fcntl.flock``."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._handle: Any = None

    def acquire(self) -> bool:
        """Take the lock without waiting; False when another process holds it."""
        if self._handle is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+b")
        try:
            if sys.platform == "win32":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        handle.seek(0)
        handle.truncate()
        handle.write(f"pid {os.getpid()}\n".encode("ascii"))
        handle.flush()
        self._handle = handle
        return True

    def release(self) -> None:
        handle, self._handle = self._handle, None
        if handle is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass  # closing the file below releases it as well
        finally:
            handle.close()

    def held_elsewhere(self) -> bool:
        """Whether another process holds the lock now (takes and drops it to see)."""
        if self._handle is not None or not self.path.exists():
            return False
        if self.acquire():
            self.release()
            return False
        return True


# --- worker processes of a build ------------------------------------------------------

BUILD_WORKERS_ENV = "SAEARTH_BUILD_WORKERS"
"""Worker processes for the parallel stages of a build (1: everything in the build's own
process, no pool)."""

BUILD_WORKERS_CAP = 12
"""Most worker processes by default. Measured on the tiles of the Lock Haven test map
(a 12-core, 24-thread machine shared with other work): 16 workers were no faster than
12, and each worker holds its own copy of the engine and the map's shared inputs."""

_MAX_WINDOWS_WORKERS = 61
"""The most worker processes Python's pool takes on Windows."""


def cpu_count() -> int:
    """Logical CPUs this process may run on."""
    if hasattr(os, "sched_getaffinity"):
        try:
            return max(1, len(os.sched_getaffinity(0)))
        except OSError:
            pass
    return max(1, os.cpu_count() or 1)


def build_workers(env: Mapping[str, str]) -> int:
    """Worker processes for a build: ``SAEARTH_BUILD_WORKERS`` when set to a whole number
    of at least 1 (at most 61 on Windows), else the CPUs up to ``BUILD_WORKERS_CAP``."""
    raw = env.get(BUILD_WORKERS_ENV, "").strip()
    if raw:
        try:
            value = int(raw)
        except ValueError:
            raise ValueError(f"{BUILD_WORKERS_ENV} must be a whole number, got {raw!r}") from None
        if value < 1:
            raise ValueError(f"{BUILD_WORKERS_ENV} must be at least 1, got {value}")
        return min(value, _MAX_WINDOWS_WORKERS) if sys.platform == "win32" else value
    return min(cpu_count(), BUILD_WORKERS_CAP)


def process_context() -> Any:
    """The multiprocessing context for worker processes: spawn on every OS. A fork
    would copy the whole build (gigabytes) and is unsafe beside the build's threads;
    spawn behaves the same on Windows, Linux and in the packaged engine, whose entry
    point calls ``multiprocessing.freeze_support``."""
    import multiprocessing

    return multiprocessing.get_context("spawn")
