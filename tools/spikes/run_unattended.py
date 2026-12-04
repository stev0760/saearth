#!/usr/bin/env python3
"""Launch the work copy, start a new game with no input and report what happened.

    python tools/dev.py py tools/spikes/run_unattended.py [--hold SECONDS] [--timeout SECONDS]
    python tools/dev.py py tools/spikes/run_unattended.py --shots FILE --label NAME

With --shots, the plugin takes one screenshot per line of FILE
("name x y z lookx looky lookz": camera position and the point it looks at; other line
kinds are listed in plugin/README.md) and the pictures and the log are copied to
local/shots/NAME/.

Uses the plugin's autostart test mode (a marker file next to the game executable) and
reads saearth-runtime.log. The game is closed afterwards. Windows only.
"""

from __future__ import annotations

import argparse
import itertools
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from saearth.setup import profiles

MARKER = ".saearth-work-copy"
AUTOSTART = "saearth-autostart"
USER_SETTINGS = "saearth-user/gta_sa.set"
"""The game's settings with a map active (the plugin's user folder, docs/spikes/37)."""
LOG = "saearth-runtime.log"
IN_GAME = "game state 9"
SHOTS_DONE = "shots done"
SHOTS_FILE = "saearth-shots.txt"
SHOTS_FOLDER = "saearth-shots"
ROOT = Path(__file__).resolve().parents[2]

START_S = 120.0
"""Start-up to the first shot (load, warm-up), with room to spare."""
REFOCUS_S = 30.0
"""Seconds between putting the game window back in the foreground."""
SHOT_S = 5.0
"""A camera shot or probe: settle frames, the picture and its conversion."""
COMMAND_S = {
    "place": 8.0,
    "newgame": 60.0,
    "cars": 0.5,
    "hud": 0.5,
    "siren": 0.5,
    "traffic": 0.5,
    "clock": 0.5,
    "zonescan": 2.0,
    "gens": 0.5,
    "rays": 16.0,
    "near": 10.0,
    "vscan": 0.5,
    "zline": 0.5,
}
"""Commands that do not say how long they take; others take 1 s plus their own time."""


def shots_timeout(path: Path) -> float:
    """Seconds to allow for a shot list: start-up, then per line its own time (hold,
    kill and arrest give seconds, wait gives milliseconds) plus some slack."""
    total = START_S
    for raw in path.read_text(encoding="latin-1").splitlines():
        fields = raw.split()
        if not fields or fields[0].startswith("#"):
            continue
        word = fields[0]
        if word in ("hold",) and len(fields) >= 6:
            total += float(fields[5]) + 6.0
        elif word == "trainwait" and len(fields) >= 6:
            total += float(fields[5]) + 15.0
        elif word == "xing" and len(fields) >= 9:
            total += float(fields[8]) + 15.0
        elif word == "traindrive" and len(fields) >= 4:
            total += float(fields[3]) + 8.0
        elif word in ("trainmake", "trainspeed", "trainride"):
            total += 4.0
        elif word == "pausemap":
            total += 25.0
        elif word == "sweep" and len(fields) >= 9:
            total += float(fields[8]) + 10.0
        elif word == "bench" and len(fields) >= 10:
            pts = [float(v) for v in fields[6:]]
            xy = list(zip(pts[0::2], pts[1::2], strict=False))
            length = sum(
                ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
                for (x0, y0), (x1, y1) in itertools.pairwise(xy)
            )
            total += length / float(fields[2]) * 1.5 + 15.0
        elif word == "walk" and len(fields) >= 6:
            total += float(fields[5]) + 4.0
        elif word == "push" and len(fields) >= 5:
            total += float(fields[4]) + 8.0
        elif word == "racer" and len(fields) >= 9:
            total += float(fields[8]) + 10.0
        elif word == "drive" and len(fields) >= 7:
            pts = [float(v) for v in fields[3:]]
            xy = list(zip(pts[0::2], pts[1::2], strict=False))
            length = sum(
                ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
                for (x0, y0), (x1, y1) in itertools.pairwise(xy)
            )
            total += length / float(fields[2]) * 2.0 + 12.0
        elif word in ("kill", "arrest", "counter") and len(fields) >= 3:
            total += float(fields[2]) + 8.0
        elif word == "wait" and len(fields) >= 2:
            total += float(fields[1]) / 1000.0 + 1.0
        elif word in ("pad", "key") and len(fields) >= 3:
            total += float(fields[2]) / 1000.0 + 1.5
        elif word == "aimfire" and len(fields) >= 2:
            total += float(fields[1]) / 1000.0 + 1.5
        elif word == "place" and len(fields) >= 2 and fields[1] == "all":
            total += 12 * COMMAND_S["place"]
        elif word in COMMAND_S:
            total += COMMAND_S[word]
        elif word in (
            "vehicle",
            "leave",
            "stat",
            "wanted",
            "report",
            "money",
            "scripts",
            "control",
            "stats",
            "pickups",
            "jumps",
            "tags",
            "give",
            "photo",
        ):
            total += 2.0
        else:
            wait_ms = float(fields[7]) if word != "probe" and len(fields) >= 8 else 0.0
            total += SHOT_S + wait_ms / 1000.0
    return total


def focus(pid: int) -> None:
    """The game idles until its window is in the foreground, so put it there."""
    script = (
        "$shell = New-Object -ComObject WScript.Shell; "
        f"foreach ($i in 1..40) {{ if ($shell.AppActivate({pid})) {{ break }}; "
        "Start-Sleep -Milliseconds 250 }"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=False)


def to_png(bitmap: Path, picture: Path) -> None:
    """Convert with the imaging library that ships with Windows; no extra dependency."""
    script = (
        "Add-Type -AssemblyName System.Drawing; "
        f"$image = [System.Drawing.Image]::FromFile('{bitmap}'); "
        f"$image.Save('{picture}', [System.Drawing.Imaging.ImageFormat]::Png); $image.Dispose()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)


def read_log(log: Path) -> str:
    """The log text, or "" while it is missing or the game holds it locked."""
    try:
        return log.read_text(encoding="latin-1") if log.exists() else ""
    except OSError:
        return ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="give up after this long (default: 150 s, or from the shot list with --shots)",
    )
    parser.add_argument("--hold", type=float, default=8.0, help="stay in game this long")
    parser.add_argument("--shots", type=Path, help="shot list file")
    parser.add_argument("--label", default="run", help="folder name under local/shots/")
    args = parser.parse_args()
    if args.timeout is None:
        args.timeout = shots_timeout(args.shots) if args.shots else 150.0
        print(f"timeout {args.timeout:.0f} s")

    copy = Path(os.environ["SAEARTH_WORK_COPY"])
    if not (copy / MARKER).is_file():
        sys.exit("No work copy.")
    log = copy / LOG
    # The engine's launch code in test mode: clears the last run's log and pictures,
    # puts the shot list in place and switches on the plugin's autostart test mode
    # (muted, no device dialog, a new game at once).
    # The game rewrites its settings file whenever a test leaves an options menu (with
    # the window size the test runs in): put the player's file back afterwards
    # (docs/spikes/48-redefine-controls-crash.md).
    settings = copy / USER_SETTINGS
    settings_before = settings.read_bytes() if settings.is_file() else None
    exe = profiles.prepare_unattended(copy, args.shots)
    process = subprocess.Popen([str(exe)], cwd=copy)
    focus(process.pid)
    outcome = "timeout"
    deadline = time.monotonic() + args.timeout
    refocus = time.monotonic() + REFOCUS_S
    try:
        while time.monotonic() < deadline:
            time.sleep(0.5)
            if time.monotonic() >= refocus:
                # Another window taking the foreground stops the game drawing, and a
                # picture waits for a draw: put the game back in front now and then.
                focus(process.pid)
                refocus = time.monotonic() + REFOCUS_S
            text = read_log(log)
            if "FAULT" in text:
                outcome = "fault"
                time.sleep(2.0)
                break
            if process.poll() is not None:
                outcome = f"exited with code {process.returncode}"
                break
            if args.shots:
                if SHOTS_DONE in text:
                    outcome = "shots done"
                    break
                continue
            if IN_GAME in text:
                time.sleep(args.hold)
                text = read_log(log)
                outcome = "fault in game" if "FAULT" in text else "in game"
                break
    finally:
        if process.poll() is None:
            process.kill()
        profiles.finish_unattended(copy)
        if (
            settings_before is not None
            and settings.is_file()
            and settings.read_bytes() != settings_before
        ):
            settings.write_bytes(settings_before)
            print(f"settings: the run changed {USER_SETTINGS}; the file before it is back")
    print(f"RESULT: {outcome}")
    if log.exists():
        for line in log.read_text(encoding="latin-1").splitlines()[:60]:
            print("  " + line[:330])
    if args.shots and (copy / SHOTS_FOLDER).is_dir():
        target = ROOT / "local" / "shots" / args.label
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True)
        if log.exists():
            shutil.copyfile(log, target / LOG)
            print(f"  log: {target / LOG}")
        for frames in sorted((copy / SHOTS_FOLDER).glob("*.frames.txt")):
            # Frame times of bench lines (docs/spikes/29-benchmark.md).
            shutil.copyfile(frames, target / frames.name)
        for bitmap in sorted((copy / SHOTS_FOLDER).glob("*.bmp")):
            picture = target / (bitmap.stem + ".png")
            to_png(bitmap, picture)
            print(f"  picture: {picture}")
    return 0 if outcome in ("in game", "shots done") else 1


if __name__ == "__main__":
    raise SystemExit(main())
