"""What a map keeps of the user's stock game files: the kept ``gta.dat`` lines, the model
names of the kept IDE files, and the far clip written into a copy of ``timecyc.dat``.

Moved from ``tools/spikes/emptyworld.py``, ``tools/spikes/baseimg.py`` and
``tools/spikes/ring.py``; the spike scripts import these from here. The game folder is
only read.
"""

from __future__ import annotations

from pathlib import Path

from saearth.build.ids import find_file

# Stock gta.dat lines to drop, matched case-insensitively against the path.
EXTERIOR_FOLDERS = ("\\maps\\la\\", "\\maps\\sf\\", "\\maps\\vegas\\", "\\maps\\country\\")
EXTERIOR_IPL_FILES = (
    "levelmap.ipl",
    "seabed.ipl",
    "paths.ipl",
    "paths2.ipl",
    "paths3.ipl",
    "paths4.ipl",
    "paths5.ipl",
    "cull.ipl",
    "tunnels.ipl",
    "occlusf.ipl",
    "occluveg.ipl",
    "occlula.ipl",
    "audiozon.ipl",
)
# levelxre.ide stays: three kept interior placement files use models it defines.
EXTERIOR_IDE_FILES = ("levelmap.ide", "seabed.ide")

TIMECYC_FAR_CLIP = 27
TIMECYC_FOG_START = 28
TIMECYC_MIN_FIELDS = 40


def filtered_stock_lines(
    install: Path, keep_ides: bool, dropped: set[str], keep_files: tuple[str, ...]
) -> list[str]:
    kept = []
    for raw in (install / "data" / "gta.dat").read_text(encoding="latin-1").splitlines():
        line = raw.strip()
        lower = line.lower()
        kind = lower.split(" ", 1)[0] if line else ""
        if lower.endswith(keep_files):
            kept.append(line)
            continue
        if kind == "ipl" and (
            any(folder in lower for folder in EXTERIOR_FOLDERS)
            or lower.endswith(EXTERIOR_IPL_FILES)
        ):
            dropped.add(lower.replace("/", "\\").rsplit("\\", 1)[-1].removesuffix(".ipl"))
            continue
        if (
            kind == "ide"
            and not keep_ides
            and (
                any(folder in lower for folder in EXTERIOR_FOLDERS)
                or lower.endswith(EXTERIOR_IDE_FILES)
            )
        ):
            continue
        kept.append(line)
    return kept


def kept_model_names(install: Path) -> set[str]:
    """Names defined by any IDE file that stays (default.dat and non-exterior gta.dat)."""
    names: set[str] = set()
    for dat in ("default.dat", "gta.dat"):
        for raw in (install / "data" / dat).read_text(encoding="latin-1").splitlines():
            lower = raw.strip().lower()
            if not lower.startswith("ide "):
                continue
            if any(folder in lower for folder in EXTERIOR_FOLDERS) or lower.endswith(
                EXTERIOR_IDE_FILES
            ):
                continue
            rel = raw.strip().split(" ", 1)[1].strip()
            path = find_file(install, rel)
            if path is None:
                raise FileNotFoundError(f"{dat} lists {rel}, which is not in the game folder")
            for line in path.read_text(encoding="latin-1").splitlines():
                fields = [field.strip() for field in line.split(",")]
                if len(fields) >= 3 and fields[0].isdigit():
                    names.add(fields[1].lower())
    return names


def object_dat_names(install: Path) -> set[str]:
    """Lower-case model names with an object.dat entry (the game makes Dummys of them),
    read as the game reads the file: commas and tabs are separators (many stock rows have
    no comma after the name) and the first ``*`` line ends it
    (``saearth.writers.objectdat``; docs/spikes/44-knock-over-signs.md)."""
    from saearth.writers.objectdat import row_names

    return row_names((install / "data" / "object.dat").read_text(encoding="latin-1"))


def patch_timecyc(source: Path, target: Path, far_clip: float, fog_start: float) -> int:
    lines = source.read_text(encoding="latin-1").splitlines()
    changed = 0
    for index, line in enumerate(lines):
        fields = line.split()
        if line.lstrip().startswith("//") or len(fields) < TIMECYC_MIN_FIELDS:
            continue
        fields[TIMECYC_FAR_CLIP] = f"{far_clip:.2f}"
        if fog_start >= 0:
            fields[TIMECYC_FOG_START] = f"{fog_start:.2f}"
        lines[index] = "\t".join(fields)
        changed += 1
    target.write_text("\r\n".join(lines) + "\r\n", encoding="latin-1", newline="")
    return changed


def dropped_ide_paths(install: Path) -> list[str]:
    """The stock exterior IDE files a map without the stock exterior leaves out (the
    rule of ``filtered_stock_lines``): their ids are free for the map's own models
    (``saearth.build.ids``)."""
    out = []
    for raw in (install / "data" / "gta.dat").read_text(encoding="latin-1").splitlines():
        line = raw.strip()
        lower = line.lower()
        if not lower.startswith("ide "):
            continue
        if any(folder in lower for folder in EXTERIOR_FOLDERS) or lower.endswith(
            EXTERIOR_IDE_FILES
        ):
            out.append(line.split(None, 1)[1].strip())
    return out
