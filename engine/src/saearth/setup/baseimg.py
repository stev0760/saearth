"""The slim base archive: the user's own models/gta3.img without the stock exterior.

Port of ``tools/spikes/baseimg.py`` (and the exterior names of
``tools/spikes/emptyworld.py``) into the engine, so the app can make it; the spike
script should later call this module instead of keeping its own copy. The output is
the same file: entries sorted by name with their names unchanged, without

- model files of models defined only by the stock exterior IDE files,
- collision archives that only serve those models,
- every binary placement (.ipl) file.

It goes to ``<work copy>/modloader/saearth-base/gta3.img``. ModLoader lets an img file
in a mod folder take the place of the stock one, so a map can drop the exterior IDE
lines from gta.dat without leaving thousands of model files with no definition, and
the static-object store has room for the map's own models (see the spike script).

Built from the user's own game data; it lives only in the work copy (rule 1). A stamp
next to the work-copy marker records what it was built from, so a stale archive can be
told apart from a current one.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from saearth.build.ids import find_file
from saearth.setup.workcopy import MODLOADER_DIR, require_work_copy
from saearth.writers.img_subset import ImgEntry, read_directory, read_entry, write_subset

MOD_FOLDER = "saearth-base"
STAMP_FILE = ".saearth-base.json"
BUILDER_VERSION = 1

EXTERIOR_FOLDERS = ("\\maps\\la\\", "\\maps\\sf\\", "\\maps\\vegas\\", "\\maps\\country\\")
# levelxre.ide stays: three kept interior placement files use models it defines.
EXTERIOR_IDE_FILES = ("levelmap.ide", "seabed.ide")


def archive_path(work_copy: Path) -> Path:
    return work_copy / MODLOADER_DIR / MOD_FOLDER / "gta3.img"


def _is_exterior(line: str) -> bool:
    return any(folder in line for folder in EXTERIOR_FOLDERS) or line.endswith(EXTERIOR_IDE_FILES)


def _ide_names(install: Path, dat_files: tuple[str, ...], exterior: bool) -> set[str]:
    names: set[str] = set()
    for dat in dat_files:
        path = install / "data" / dat
        if not path.is_file():
            continue
        for raw in path.read_text(encoding="latin-1").splitlines():
            lower = raw.strip().lower()
            if not lower.startswith("ide ") or _is_exterior(lower) != exterior:
                continue
            # gta.dat names its files in another case than they have on disk.
            ide = find_file(install, raw.strip().split(" ", 1)[1].strip())
            if ide is None:
                continue
            for line in ide.read_text(encoding="latin-1").splitlines():
                fields = [field.strip() for field in line.split(",")]
                if len(fields) >= 3 and fields[0].isdigit():
                    names.add(fields[1].lower())
    return names


def exterior_model_names(install: Path) -> set[str]:
    """Lower-cased names of every model defined by a stock exterior IDE file."""
    return _ide_names(install, ("gta.dat",), exterior=True)


def kept_model_names(install: Path) -> set[str]:
    """Names defined by any IDE file that stays (default.dat and non-exterior gta.dat)."""
    return _ide_names(install, ("default.dat", "gta.dat"), exterior=False)


def _col_models(data: bytes) -> list[str]:
    from rwfury import Col

    try:
        return [model.name.lower() for model in Col.from_bytes(data).models]
    except Exception:  # an unreadable archive is kept, as the spike script does
        return []


def plan(install: Path) -> tuple[list[ImgEntry], dict[str, int]]:
    """The entries to keep, sorted by name, and what was dropped."""
    source = install / "models" / "gta3.img"
    kept_names = kept_model_names(install)
    exterior = exterior_model_names(install) - kept_names
    keep: list[ImgEntry] = []
    dropped = {"dff": 0, "col": 0, "ipl": 0}
    for entry in read_directory(source):
        stem, _, extension = entry.name.lower().rpartition(".")
        if extension == "ipl":
            dropped["ipl"] += 1
            continue
        if extension == "dff" and stem in exterior:
            dropped["dff"] += 1
            continue
        if extension == "col":
            models = _col_models(read_entry(source, entry))
            if models and all(model in exterior for model in models):
                dropped["col"] += 1
                continue
        keep.append(entry)
    # In name order, as the spike script wrote it (it listed the archive through
    # rwfury, which sorts), so both make the same file.
    keep.sort(key=lambda e: e.name)
    return keep, dropped


def _source_stamp(install: Path) -> dict[str, Any]:
    stat = (install / "models" / "gta3.img").stat()
    return {
        "builder": BUILDER_VERSION,
        "source_size": stat.st_size,
        "source_mtime_ns": stat.st_mtime_ns,
    }


def status(install: Path | None, work_copy: Path) -> str:
    """ "missing", "current", "stale" (the game's gta3.img changed since) or "present"
    (made without a stamp, for example by the developer script)."""
    if not archive_path(work_copy).is_file():
        return "missing"
    stamp_path = work_copy / STAMP_FILE
    if install is None or not stamp_path.is_file():
        return "present"
    try:
        stamp = json.loads(stamp_path.read_text(encoding="utf-8"))
        expected = _source_stamp(install)
    except (OSError, ValueError):
        return "present"
    return "current" if all(stamp.get(k) == v for k, v in expected.items()) else "stale"


def build(install: Path, work_copy: Path, progress: Callable[[float, str], None]) -> dict[str, Any]:
    """Write the base archive into the work copy. Reads the game folder only."""
    require_work_copy(work_copy)
    progress(0.02, "reading the model lists of your game")
    keep, dropped = plan(install)
    target = archive_path(work_copy)
    progress(0.1, f"writing {len(keep)} entries")
    written = write_subset(
        install / "models" / "gta3.img",
        keep,
        target,
        lambda f: progress(0.1 + 0.88 * f, "writing the base archive"),
    )
    (work_copy / STAMP_FILE).write_text(
        json.dumps(_source_stamp(install), indent=2) + "\n", encoding="utf-8"
    )
    progress(1.0, "done")
    return {
        "path": str(target),
        "entries": len(keep),
        "bytes": written,
        "dropped": dropped,
    }
