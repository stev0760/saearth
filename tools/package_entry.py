"""Entry point of the packaged engine (`saearth.exe`): the same command line as `saearth`.

PyInstaller freezes this file; see tools/package.py. Nothing here is used when the
engine runs from source.
"""

from __future__ import annotations

import multiprocessing
import sys


def _utf8_streams() -> None:
    """Text output as UTF-8 whatever the Windows code page is: place names from all
    over the world pass through here, and a pipe has no console to take its encoding
    from. The MCP and JSON-RPC front doors write bytes themselves and are not affected."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    _utf8_streams()
    from saearth.cli.main import main

    raise SystemExit(main())
