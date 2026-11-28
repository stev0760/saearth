"""Built maps in the work copy: install, switch, remove, and launch the game.

Several maps can be installed; one at a time is active, that is, seen by the game.
(Owner's decision of 2026-11-26: several built maps kept, one active.) The layout in
the work copy::

    saearth-maps/<map id>/map/             the map's ModLoader folder, while inactive
    saearth-maps/<map id>/exe/             its files that belong beside gta_sa.exe
                                           (saearth-places.txt, saearth-map.ini)
    saearth-maps/<map id>/installed.json   what was installed (name, output hash, size)
    modloader/saearth-map-<map id>/        the active map's folder (moved here)
    saearth-places.txt, saearth-map.ini    the active map's copies, beside the exe
    saearth-active.json                    which map is active

Switching moves folders within the work copy (a rename, instant, nothing copied) and
copies the two small exe-side files, so it is clean and reversible: deactivating puts
everything back where it was. Only ever inside a folder with the work-copy marker;
the game folder itself is never touched. Nothing changes while the game runs (Windows
keeps its files open).

Development spike folders (``modloader/saearth-spike-*``, ``tools/workcopy.py spike``)
are copies of ``local/spikes/<name>``; activating a map removes them, and installing a
spike deactivates the active map, so the game never loads two maps.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from saearth import _platform
from saearth.setup.gameinfo import GAME_EXE
from saearth.setup.workcopy import (
    MODLOADER_DIR,
    WorkCopyError,
    folder_size,
    free_bytes,
    require_work_copy,
)

MAPS_DIR = "saearth-maps"
MAP_PREFIX = "saearth-map-"
SPIKE_PREFIX = "saearth-spike-"
ACTIVE_FILE = "saearth-active.json"
INSTALLED_FILE = "installed.json"
PLACES_FILE = "saearth-places.txt"
MAP_SETTINGS_FILE = "saearth-map.ini"
EXE_SIDE_FILES = (PLACES_FILE, MAP_SETTINGS_FILE)
"""Files of a built map that belong next to gta_sa.exe, not in the ModLoader folder."""
AUTOSTART_FILE = "saearth-autostart"
SHOTS_FILE = "saearth-shots.txt"
RUNTIME_LOG = "saearth-runtime.log"
MODLOADER_LOG = "modloader.log"
SPARE_BYTES = 256 << 20
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")

Progress = Callable[[float, str], None]


def _no_progress(fraction: float, message: str) -> None:
    del fraction, message


def _check_id(map_id: str) -> None:
    if not _ID.fullmatch(map_id):
        raise WorkCopyError(f"not a valid map id: {map_id!r}")


def _refuse_while_running(work_copy: Path, action: str) -> None:
    """Refuse while the game runs from this work copy. A game started from another
    folder (the user's own install, another copy) does not hold this copy's files; a
    running game whose folder cannot be read counts as this copy's, to be safe."""
    images = _platform.running_images(GAME_EXE)
    if any(p is not None and _platform.inside(p, work_copy) for p in images):
        raise WorkCopyError(
            f"The game is running, so the map cannot be {action} now",
            "While the game runs from the game copy it keeps the map's files open.",
            "Close the game, then try again.",
        )
    if any(p is None for p in images):
        raise WorkCopyError(
            f"A game is running, so the map cannot be {action} now",
            "SAndbox Earth cannot tell which folder that game was started from (Windows "
            "does not show it, for example when the game runs as administrator), so it "
            "may be the game copy, whose files it would keep open.",
            "Close the game, then try again.",
        )


def maps_root(work_copy: Path) -> Path:
    return work_copy / MAPS_DIR


def _store(work_copy: Path, map_id: str) -> Path:
    return maps_root(work_copy) / map_id


def _active_folder(work_copy: Path, map_id: str) -> Path:
    return work_copy / MODLOADER_DIR / f"{MAP_PREFIX}{map_id}"


def active_map(work_copy: Path) -> str | None:
    try:
        doc = json.loads((work_copy / ACTIVE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    value = doc.get("map_id") if isinstance(doc, dict) else None
    return value if isinstance(value, str) and _ID.fullmatch(value) else None


def _spike_folders(work_copy: Path) -> list[Path]:
    modloader = work_copy / MODLOADER_DIR
    if not modloader.is_dir():
        return []
    return sorted(p for p in modloader.iterdir() if p.is_dir() and p.name.startswith(SPIKE_PREFIX))


def _read_installed(store: Path) -> dict[str, Any]:
    try:
        doc = json.loads((store / INSTALLED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def list_installed(work_copy: Path) -> dict[str, Any]:
    """The installed maps, which one is active, and any development spike folders."""
    require_work_copy(work_copy)
    active = active_map(work_copy)
    maps = []
    root = maps_root(work_copy)
    if root.is_dir():
        for store in sorted(p for p in root.iterdir() if p.is_dir() and _ID.fullmatch(p.name)):
            info = _read_installed(store)
            if not info:
                continue
            maps.append(
                {
                    "map_id": store.name,
                    "name": info.get("name", store.name),
                    "output_sha256": info.get("output_sha256"),
                    "bytes": info.get("bytes"),
                    "active": store.name == active,
                }
            )
    return {
        "active": active,
        "maps": maps,
        "spikes": [p.name.removeprefix(SPIKE_PREFIX) for p in _spike_folders(work_copy)],
    }


def deactivate(work_copy: Path) -> dict[str, Any]:
    """Take the active map out of the game: its folder goes back to ``saearth-maps``
    and its exe-side files are removed. Nothing to do when no map is active."""
    require_work_copy(work_copy)
    map_id = active_map(work_copy)
    if map_id is None:
        return {"deactivated": None}
    _refuse_while_running(work_copy, "switched")
    folder = _active_folder(work_copy, map_id)
    store = _store(work_copy, map_id)
    if folder.is_dir():
        target = store / "map"
        if target.exists():
            shutil.rmtree(target)
        store.mkdir(parents=True, exist_ok=True)
        folder.rename(target)
    for name in EXE_SIDE_FILES:
        (work_copy / name).unlink(missing_ok=True)
    (work_copy / ACTIVE_FILE).unlink(missing_ok=True)
    return {"deactivated": map_id}


def activate(work_copy: Path, map_id: str) -> dict[str, Any]:
    """Make an installed map the one the game loads. The map active before goes back
    to ``saearth-maps`` (it stays installed); development spike folders are removed."""
    require_work_copy(work_copy)
    _check_id(map_id)
    store = _store(work_copy, map_id)
    if not _read_installed(store):
        raise WorkCopyError(
            f"The map {map_id!r} is not installed in the work copy",
            "Only an installed map can be switched on.",
            "Install it first (Build, then Install).",
        )
    modloader = work_copy / MODLOADER_DIR
    if not modloader.is_dir():
        raise WorkCopyError(
            "ModLoader is not installed in the work copy",
            "Maps are loaded by ModLoader.",
            "Finish Setup first.",
        )
    _refuse_while_running(work_copy, "switched")
    if active_map(work_copy) == map_id and _active_folder(work_copy, map_id).is_dir():
        return {"active": map_id, "changed": False, "removed_spikes": []}
    previous = deactivate(work_copy)["deactivated"]
    removed = []
    for spike in _spike_folders(work_copy):
        shutil.rmtree(spike)
        removed.append(spike.name.removeprefix(SPIKE_PREFIX))
    # Stray map folders (for example from a copy made by hand) would load twice.
    for stray in sorted(modloader.glob(f"{MAP_PREFIX}*")):
        other = stray.name.removeprefix(MAP_PREFIX)
        if (
            stray.is_dir()
            and _ID.fullmatch(other)
            and not (_store(work_copy, other) / "map").exists()
        ):
            _store(work_copy, other).mkdir(parents=True, exist_ok=True)
            stray.rename(_store(work_copy, other) / "map")
    source = store / "map"
    if not source.is_dir():
        raise WorkCopyError(f"The installed copy of {map_id!r} is incomplete; install it again")
    source.rename(_active_folder(work_copy, map_id))
    for name in EXE_SIDE_FILES:
        beside = work_copy / name
        kept = store / "exe" / name
        if kept.is_file():
            shutil.copyfile(kept, beside)
        else:
            beside.unlink(missing_ok=True)
    (work_copy / ACTIVE_FILE).write_text(
        json.dumps({"map_id": map_id}) + "\n", encoding="utf-8", newline="\n"
    )
    return {"active": map_id, "changed": True, "previous": previous, "removed_spikes": removed}


def install(
    work_copy: Path,
    map_id: str,
    built: Path,
    *,
    name: str,
    output_sha256: str,
    activate_now: bool = True,
    progress: Progress = _no_progress,
) -> dict[str, Any]:
    """Copy a built map folder into the work copy (into ``<id>.partial`` first, renamed
    when complete), replacing an earlier install of the same map, and make it active
    unless ``activate_now`` is false."""
    require_work_copy(work_copy)
    _check_id(map_id)
    if not built.is_dir():
        raise WorkCopyError(f"There is no built map at {built}", fix="Build the map first.")
    _refuse_while_running(work_copy, "installed")
    total, count = folder_size(built)
    free = free_bytes(work_copy)
    if free is not None and free < total + SPARE_BYTES:
        raise WorkCopyError(
            f"Not enough free space to install the map ({total / 1e9:.1f} GB needed, "
            f"{free / 1e9:.1f} GB free)",
            "Each installed map is a full copy of the built map in the work copy.",
            "Remove a map you no longer play from the game copy, or free some space.",
        )
    was_active = active_map(work_copy) == map_id
    if was_active:
        deactivate(work_copy)
    root = maps_root(work_copy)
    root.mkdir(exist_ok=True)
    partial = root / f"{map_id}.partial"
    if partial.exists():
        shutil.rmtree(partial)
    (partial / "map").mkdir(parents=True)
    (partial / "exe").mkdir()
    done = 0
    files = sorted(p for p in built.rglob("*") if p.is_file())
    for k, path in enumerate(files):
        rel = path.relative_to(built)
        exe_side = len(rel.parts) == 1 and rel.name in EXE_SIDE_FILES
        dest = partial / ("exe" if exe_side else "map") / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
        done += path.stat().st_size
        if k % 25 == 0:
            progress(
                0.95 * done / max(total, 1), f"copying {done / 1e6:.0f} of {total / 1e6:.0f} MB"
            )
    (partial / INSTALLED_FILE).write_text(
        json.dumps(
            {"map_id": map_id, "name": name, "output_sha256": output_sha256, "bytes": total},
            indent=1,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    store = _store(work_copy, map_id)
    if store.exists():
        shutil.rmtree(store)
    partial.rename(store)
    out: dict[str, Any] = {"map_id": map_id, "bytes": total, "files": count, "active": False}
    if activate_now or was_active:
        out |= {"active": True, "activation": activate(work_copy, map_id)}
    progress(1.0, "done")
    return out


def remove(work_copy: Path, map_id: str) -> dict[str, Any]:
    """Remove an installed map from the work copy (the library keeps its build)."""
    require_work_copy(work_copy)
    _check_id(map_id)
    _refuse_while_running(work_copy, "removed")
    if active_map(work_copy) == map_id:
        deactivate(work_copy)
    store = _store(work_copy, map_id)
    existed = store.is_dir()
    if existed:
        shutil.rmtree(store)
    return {"map_id": map_id, "removed": existed}


def installed_size(work_copy: Path, map_id: str) -> int:
    store = _store(work_copy, map_id)
    folder = store / "map" if (store / "map").is_dir() else _active_folder(work_copy, map_id)
    return folder_size(folder)[0] if folder.is_dir() else 0


# --------------------------------------------------------------------------------------
# Launching and reading what happened
# --------------------------------------------------------------------------------------


def launch(work_copy: Path) -> dict[str, Any]:
    """Start the game from the work copy for a person at the machine (not muted, no
    test mode). Refuses when no map is active or the game already runs."""
    require_work_copy(work_copy)
    if not _platform.game_can_run_natively():
        raise WorkCopyError(
            "The game can only be started on Windows",
            "San Andreas is a Windows program.",
            "Copy the work copy to a Windows computer to play.",
        )
    if active_map(work_copy) is None and not _spike_folders(work_copy):
        raise WorkCopyError(
            "No map is switched on in the game copy",
            "The game would start with an empty world.",
            "Install a map, or switch one on in the Library.",
        )
    images = _platform.running_images(GAME_EXE)
    if any(p is not None and _platform.inside(p, work_copy) for p in images):
        raise WorkCopyError(
            "The game is already running",
            "It was started from the game copy before.",
            "Switch to the game window, or close it first.",
        )
    if images:
        where = next((p.parent for p in images if p is not None), None)
        raise WorkCopyError(
            "Another San Andreas is running",
            (f"It was started from {where}, not from the game copy. " if where else "")
            + "Only one copy of the game can run at a time.",
            "Close that game first, then press Play again.",
        )
    exe = work_copy / GAME_EXE
    if not exe.is_file():
        raise WorkCopyError(f"No {GAME_EXE} in the work copy")
    (work_copy / AUTOSTART_FILE).unlink(missing_ok=True)
    pid = _platform.start_program(exe)
    return {"started": True, "pid": pid, "map_id": active_map(work_copy)}


def prepare_unattended(work_copy: Path, shots: Path | None) -> Path:
    """For the muted test runner (``tools/spikes/run_unattended.py``): clear the last
    run's log and pictures, put the shot list in place and switch on the plugin's
    autostart test mode (muted, no device dialog, a new game at once). Returns the
    executable to start. ``finish_unattended`` switches the test mode off again."""
    require_work_copy(work_copy)
    (work_copy / RUNTIME_LOG).unlink(missing_ok=True)
    shutil.rmtree(work_copy / "saearth-shots", ignore_errors=True)
    (work_copy / SHOTS_FILE).unlink(missing_ok=True)
    if shots is not None:
        shutil.copyfile(shots, work_copy / SHOTS_FILE)
    (work_copy / AUTOSTART_FILE).write_text(
        "remove this file to turn autostart off\n", encoding="ascii"
    )
    return work_copy / GAME_EXE


def finish_unattended(work_copy: Path) -> None:
    (work_copy / AUTOSTART_FILE).unlink(missing_ok=True)
    (work_copy / SHOTS_FILE).unlink(missing_ok=True)


_FAULT = re.compile(r"FAULT\b.*?code=(\w+).*?addr=(\w+)", re.I)


def read_runtime_log(work_copy: Path, tail_lines: int = 80) -> dict[str, Any]:
    """The runtime plugin's log of the last run and the end of ModLoader's log, with a
    plain message when the game crashed (the faulting address is in the log)."""
    require_work_copy(work_copy)

    def lines(path: Path) -> list[str]:
        try:
            return path.read_text(encoding="latin-1").splitlines()
        except OSError:
            return []

    whole = lines(work_copy / RUNTIME_LOG)
    runtime = whole[-tail_lines:]
    loader = lines(work_copy / MODLOADER_DIR / MODLOADER_LOG)[-tail_lines:]
    fault = next((m for line in whole for m in [_FAULT.search(line)] if m), None)
    in_game = any("game state 9" in line for line in whole)
    if fault is not None:
        summary = (
            f"The game crashed (code {fault.group(1)} at address {fault.group(2)}). The "
            "details below say where; please include them in a report."
        )
        state = "crashed"
    elif not whole:
        summary = "No log from the game yet: it has not been started with the runtime plugin."
        state = "none"
    elif in_game:
        summary = "The last run reached the game."
        state = "ok"
    else:
        summary = "The last run ended before the game was reached."
        state = "early"
    return {
        "state": state,
        "summary": summary,
        "fault_code": fault.group(1) if fault else None,
        "fault_address": fault.group(2) if fault else None,
        "runtime_log": runtime,
        "modloader_log": loader,
        "running": _platform.process_running(GAME_EXE),
    }
