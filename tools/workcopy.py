#!/usr/bin/env python3
"""Game work copy and spike harness. Run through the task runner:

    python tools/dev.py workcopy create           copy the SA install into the work copy
    python tools/dev.py workcopy status           show what is set up
    python tools/dev.py workcopy modloader <dir>  install ModLoader from an extracted release
    python tools/dev.py workcopy spike <name>     install local/spikes/<name> and launch
    python tools/dev.py workcopy spike <name> --no-launch
    python tools/dev.py workcopy clean            remove every installed spike folder
    python tools/dev.py workcopy launch           start the game from the work copy

The SA install (SAEARTH_SA_INSTALL) is only ever read. Everything is written to the
work copy (SAEARTH_WORK_COPY), and only to a folder this tool created itself: it
carries a marker file, and nothing is written to a folder without it.

Spike folders are hand-made ModLoader folders. They usually contain game-format
files, so they live under local/spikes/, which is not committed.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPIKES = ROOT / "local" / "spikes"
MARKER = ".saearth-work-copy"
GAME_EXE = "gta_sa.exe"
SPIKE_PREFIX = "saearth-spike-"


def env_path(name: str) -> Path:
    value = os.environ.get(name)
    if not value:
        sys.exit(f"{name} is not set. Put it in local/dev.env or the environment.")
    return Path(value).resolve()


def sa_install() -> Path:
    path = env_path("SAEARTH_SA_INSTALL")
    if not (path / GAME_EXE).is_file():
        sys.exit(f"SAEARTH_SA_INSTALL has no {GAME_EXE}: {path}")
    return path


def work_copy(*, must_exist: bool = True) -> Path:
    path = env_path("SAEARTH_WORK_COPY")
    if must_exist and not (path / MARKER).is_file():
        sys.exit(f"No work copy at {path}. Run: python tools/dev.py workcopy create")
    return path


def refuse_overlap(install: Path, copy: Path) -> None:
    if copy == install or install in copy.parents or copy in install.parents:
        sys.exit("The work copy must be a separate folder, not inside or around the SA install.")


def cmd_create(args: argparse.Namespace) -> int:
    del args
    install = sa_install()
    copy = work_copy(must_exist=False)
    refuse_overlap(install, copy)
    if copy.exists():
        sys.exit(f"Already exists, not touching it: {copy}")
    print(f"Copying {install}\n     to {copy} ...", flush=True)
    shutil.copytree(install, copy)
    (copy / MARKER).write_text(
        "Created by sa-earth tools/workcopy.py. Safe to delete this whole folder.\n",
        encoding="utf-8",
    )
    print("Done. Add ModLoader to it before running spikes (see docs/dev-setup.md).")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    del args
    copy = work_copy(must_exist=False)
    rows = {
        "SA install": os.environ.get("SAEARTH_SA_INSTALL", "(not set)"),
        "work copy": str(copy),
        "work copy created": (copy / MARKER).is_file(),
        "ASI loader (vorbisFile.dll + vorbisHooked.dll)": all(
            _has(copy, name) for name in ("vorbisfile.dll", "vorbishooked.dll")
        ),
        "ModLoader (modloader.asi + modloader/)": _has(copy, "modloader.asi")
        and (copy / "modloader").is_dir(),
        "CLEO (cleo.asi)": _has(copy, "cleo.asi"),
        "installed spikes": ", ".join(p.name for p in _installed_spikes(copy)) or "none",
    }
    for label, value in rows.items():
        print(f"{label + ':':50} {value}")
    return 0


def cmd_modloader(args: argparse.Namespace) -> int:
    source = Path(args.folder).resolve()
    asi = source / "modloader.asi"
    data = source / "modloader"
    if not asi.is_file() or not data.is_dir():
        sys.exit(f"Not an extracted ModLoader release (modloader.asi + modloader/): {source}")
    copy = work_copy()
    shutil.copy2(asi, copy / asi.name)
    # Existing mods and settings in the work copy's modloader folder are kept.
    shutil.copytree(data, copy / data.name, dirs_exist_ok=True)
    print(f"Installed ModLoader into {copy}")
    return 0


def cmd_spike(args: argparse.Namespace) -> int:
    source = (SPIKES / args.name).resolve()
    if source.parent != SPIKES.resolve() or not source.is_dir():
        sys.exit(f"No spike folder: {SPIKES / args.name}")
    copy = work_copy()
    modloader = copy / "modloader"
    if not modloader.is_dir():
        sys.exit("ModLoader is not installed in the work copy (see docs/dev-setup.md).")
    if not args.keep_others:
        _remove_spikes(copy)
    target = modloader / f"{SPIKE_PREFIX}{args.name}"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)
    print(f"Installed {source.name} -> {target}")
    return 0 if args.no_launch else _launch(copy)


def cmd_clean(args: argparse.Namespace) -> int:
    del args
    removed = _remove_spikes(work_copy())
    print(f"Removed {removed} spike folder(s).")
    return 0


def cmd_launch(args: argparse.Namespace) -> int:
    del args
    return _launch(work_copy())


def _launch(copy: Path) -> int:
    if sys.platform != "win32":
        print("Skipped launching: the game only runs natively on Windows.")
        return 0
    exe = copy / GAME_EXE
    if not exe.is_file():
        sys.exit(f"No {GAME_EXE} in the work copy.")
    subprocess.Popen([str(exe)], cwd=copy)
    print(f"Launched {exe}")
    return 0


def _installed_spikes(copy: Path) -> list[Path]:
    modloader = copy / "modloader"
    if not modloader.is_dir():
        return []
    return sorted(p for p in modloader.iterdir() if p.is_dir() and p.name.startswith(SPIKE_PREFIX))


def _remove_spikes(copy: Path) -> int:
    spikes = _installed_spikes(copy)
    for path in spikes:
        shutil.rmtree(path)
    return len(spikes)


def _has(folder: Path, lowercase_name: str) -> bool:
    return folder.is_dir() and any(p.name.lower() == lowercase_name for p in folder.iterdir())


def main() -> int:
    parser = argparse.ArgumentParser(description="Game work copy and spike harness.")
    commands = parser.add_subparsers(metavar="<command>", required=True)
    commands.add_parser("create", help="copy the SA install into the work copy").set_defaults(
        handler=cmd_create
    )
    commands.add_parser("status", help="show what is set up").set_defaults(handler=cmd_status)
    modloader = commands.add_parser("modloader", help="install ModLoader into the work copy")
    modloader.add_argument("folder", help="extracted ModLoader release folder")
    modloader.set_defaults(handler=cmd_modloader)
    spike = commands.add_parser("spike", help="install a spike folder and launch the game")
    spike.add_argument("name", help="folder name under local/spikes/")
    spike.add_argument("--no-launch", action="store_true", help="install only")
    spike.add_argument("--keep-others", action="store_true", help="leave other spikes installed")
    spike.set_defaults(handler=cmd_spike)
    commands.add_parser("clean", help="remove installed spike folders").set_defaults(
        handler=cmd_clean
    )
    commands.add_parser("launch", help="start the game from the work copy").set_defaults(
        handler=cmd_launch
    )
    args = parser.parse_args()
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
