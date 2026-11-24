#!/usr/bin/env python3
"""Launch the work copy, start a new game with no input and report what happened.

    python tools/dev.py py tools/spikes/run_unattended.py [--hold SECONDS] [--timeout SECONDS]

Uses the plugin's autostart test mode (a marker file next to the game executable) and
reads saearth-runtime.log. The game is closed afterwards. Windows only.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

MARKER = ".saearth-work-copy"
AUTOSTART = "saearth-autostart"
LOG = "saearth-runtime.log"
IN_GAME = "game state 9"


def focus(pid: int) -> None:
    """The game idles until its window is in the foreground, so put it there."""
    script = (
        "$shell = New-Object -ComObject WScript.Shell; "
        f"foreach ($i in 1..40) {{ if ($shell.AppActivate({pid})) {{ break }}; "
        "Start-Sleep -Milliseconds 250 }"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--timeout", type=float, default=150.0, help="give up after this long")
    parser.add_argument("--hold", type=float, default=8.0, help="stay in game this long")
    args = parser.parse_args()

    copy = Path(os.environ["SAEARTH_WORK_COPY"])
    if not (copy / MARKER).is_file():
        sys.exit("No work copy.")
    log = copy / LOG
    log.unlink(missing_ok=True)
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
            if IN_GAME in text:
                time.sleep(args.hold)
                text = log.read_text(encoding="latin-1")
                outcome = "fault in game" if "FAULT" in text else "in game"
                break
    finally:
        if process.poll() is None:
            process.kill()
        (copy / AUTOSTART).unlink(missing_ok=True)
    print(f"RESULT: {outcome}")
    if log.exists():
        for line in log.read_text(encoding="latin-1").splitlines()[:14]:
            print("  " + line[:330])
    return 0 if outcome == "in game" else 1


if __name__ == "__main__":
    raise SystemExit(main())
