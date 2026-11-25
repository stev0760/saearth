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
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

MARKER = ".saearth-work-copy"
AUTOSTART = "saearth-autostart"
LOG = "saearth-runtime.log"
IN_GAME = "game state 9"
SHOTS_DONE = "shots done"
SHOTS_FILE = "saearth-shots.txt"
SHOTS_FOLDER = "saearth-shots"
ROOT = Path(__file__).resolve().parents[2]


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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--timeout", type=float, default=150.0, help="give up after this long")
    parser.add_argument("--hold", type=float, default=8.0, help="stay in game this long")
    parser.add_argument("--shots", type=Path, help="shot list file")
    parser.add_argument("--label", default="run", help="folder name under local/shots/")
    args = parser.parse_args()

    copy = Path(os.environ["SAEARTH_WORK_COPY"])
    if not (copy / MARKER).is_file():
        sys.exit("No work copy.")
    log = copy / LOG
    log.unlink(missing_ok=True)
    shutil.rmtree(copy / SHOTS_FOLDER, ignore_errors=True)
    (copy / SHOTS_FILE).unlink(missing_ok=True)
    if args.shots:
        shutil.copyfile(args.shots, copy / SHOTS_FILE)
    (copy / AUTOSTART).write_text("remove this file to turn autostart off\n", encoding="ascii")
    process = subprocess.Popen([str(copy / "gta_sa.exe")], cwd=copy)
    focus(process.pid)
    outcome = "timeout"
    deadline = time.monotonic() + args.timeout
    try:
        while time.monotonic() < deadline:
            time.sleep(0.5)
            text = log.read_text(encoding="latin-1") if log.exists() else ""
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
                text = log.read_text(encoding="latin-1")
                outcome = "fault in game" if "FAULT" in text else "in game"
                break
    finally:
        if process.poll() is None:
            process.kill()
        (copy / AUTOSTART).unlink(missing_ok=True)
        (copy / SHOTS_FILE).unlink(missing_ok=True)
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
        for bitmap in sorted((copy / SHOTS_FOLDER).glob("*.bmp")):
            picture = target / (bitmap.stem + ".png")
            to_png(bitmap, picture)
            print(f"  picture: {picture}")
    return 0 if outcome in ("in game", "shots done") else 1


if __name__ == "__main__":
    raise SystemExit(main())
