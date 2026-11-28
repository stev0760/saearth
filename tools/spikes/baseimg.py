#!/usr/bin/env python3
"""Build a slim base gta3.img without the stock exterior, and install it.

    python tools/dev.py py tools/spikes/baseimg.py

Reads models/gta3.img from the user's install (SAEARTH_SA_INSTALL, read only) and
writes a copy without:

- model files of models defined only by the stock exterior IDE files,
- collision archives that only serve those models,
- every binary placement (.ipl) file.

The result goes to <work copy>/modloader/saearth-base/gta3.img. ModLoader lets an
img file in a mod folder take the place of the stock one, so with this installed a
map can drop the exterior IDE lines from gta.dat without leaving thousands of model
files with no definition (which overflows a fixed directory in the game), and the
static-object store (14000 definitions, full on the stock game) has room for ours.

The file is built from the user's own game data and lives only in the work copy.
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

from rwfury import Col, Img
from saearth.build.glue.stock import kept_model_names

sys.path.insert(0, str(Path(__file__).resolve().parent))
import emptyworld

MARKER = ".saearth-work-copy"
MOD_FOLDER = "saearth-base"


SECTOR = 2048


def write_plain_img(entries: list[tuple[str, bytes]], path: Path) -> None:
    """IMG version 2, entries in the order given. The engine's own writer is stricter
    about names than the stock archive is (stock has names with brackets), so this
    copies names through unchanged."""
    header_size = 8 + 32 * len(entries)
    offset = -(-header_size // SECTOR)
    directory = bytearray(b"VER2" + struct.pack("<I", len(entries)))
    for name, data in entries:
        sectors = -(-len(data) // SECTOR)
        raw = name.encode("latin-1")
        if len(raw) > 23:
            raise ValueError(f"name too long for an IMG entry: {name}")
        directory += struct.pack("<IHH", offset, sectors, 0) + raw.ljust(24, b"\x00")
        offset += sectors
    with path.open("wb") as handle:
        handle.write(directory.ljust(-(-header_size // SECTOR) * SECTOR, b"\x00"))
        for _, data in entries:
            handle.write(data.ljust(-(-len(data) // SECTOR) * SECTOR, b"\x00"))


def main() -> int:
    install = Path(os.environ.get("SAEARTH_SA_INSTALL", ""))
    work_copy = Path(os.environ.get("SAEARTH_WORK_COPY", ""))
    if not (install / "models" / "gta3.img").is_file():
        sys.exit("SAEARTH_SA_INSTALL is not set or has no models/gta3.img.")
    if not (work_copy / MARKER).is_file():
        sys.exit("No work copy. Run: python tools/dev.py workcopy create")

    kept = kept_model_names(install)
    exterior = emptyworld.exterior_model_names(install) - kept
    archive = Img.from_file(str(install / "models" / "gta3.img"))
    entries: list[tuple[str, bytes]] = []
    dropped = {"dff": 0, "col": 0, "ipl": 0}
    kept_bytes = 0
    for name in archive.list_files():
        lower = name.lower()
        stem, _, extension = lower.rpartition(".")
        if extension == "ipl":
            dropped["ipl"] += 1
            continue
        if extension == "dff" and stem in exterior:
            dropped["dff"] += 1
            continue
        data = archive.read(name)
        if extension == "col":
            try:
                models = [model.name.lower() for model in Col.from_bytes(data).models]
            except Exception:
                models = []
            if models and all(model in exterior for model in models):
                dropped["col"] += 1
                continue
        entries.append((name, data))
        kept_bytes += len(data)

    target = work_copy / "modloader" / MOD_FOLDER / "gta3.img"
    target.parent.mkdir(parents=True, exist_ok=True)
    write_plain_img(entries, target)
    print(f"Wrote {target}")
    print(
        f"kept {len(entries)} entries ({kept_bytes / 1e6:.0f} MB); dropped "
        f"{dropped['dff']} exterior models, {dropped['col']} collision archives, "
        f"{dropped['ipl']} placement files"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
