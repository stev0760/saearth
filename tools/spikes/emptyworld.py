#!/usr/bin/env python3
"""Build the empty-world spike: no stock exterior map, our own ground under the player.

    python tools/dev.py py tools/spikes/emptyworld.py [options]
    python tools/dev.py workcopy spike emptyworld --no-launch
    python tools/dev.py py tools/spikes/run_unattended.py \
        --shots local/spikes/emptyworld.shots.txt --label NAME

Writes local/spikes/emptyworld/ (never committed) and a shot list. The mod's gta.dat
is the stock one from the user's install with the exterior map lines removed, plus
our lines. The ground is a block of 250 m tiles of gentle hills around the stock
new-game start point, each tile one model with collision, built with the engine's
own writers.

Questions this answers: does the game run with the stock exterior gone, do generated
tiles render, and does the player stand on generated collision.
Throwaway spike code.
"""

from __future__ import annotations

import argparse
import math
import os
import shutil
import struct
import sys
from pathlib import Path

from rwfury import Col, ColBounds, ColModel, Img
from saearth.model import coords
from saearth.scm.minimal import write_minimal_scm
from saearth.writers.col import build_col_model
from saearth.writers.dff import write_dff
from saearth.writers.gtadat import GtaDatLine, Kind, format_gta_dat
from saearth.writers.ipl import IplInst, write_ipl
from saearth.writers.mesh import TriMesh

ROOT = Path(__file__).resolve().parents[2]
NAME = "emptyworld"
OUT = ROOT / "local" / "spikes" / NAME
SHOTS = ROOT / "local" / "spikes" / f"{NAME}.shots.txt"
MAP_DIR = "data/maps/saearth"

START = (2495.0, -1687.0)  # where the stock script puts the player in a new game
FIRST_ID = 18631
STOCK_TXD = "lodlawnland"
QUADS_PER_SIDE = 10
BASE_Z = 14.0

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


def height(x: float, y: float) -> float:
    """Gentle hills, continuous across tiles."""
    return BASE_Z + 4.0 * math.sin(x / 90.0) * math.cos(y / 70.0)


def tile_mesh(bounds: coords.Bounds, origin: tuple[float, float, float]) -> TriMesh:
    step = (bounds.max_x - bounds.min_x) / QUADS_PER_SIDE
    positions = []
    colours = []
    for row in range(QUADS_PER_SIDE + 1):
        for col in range(QUADS_PER_SIDE + 1):
            x = bounds.min_x + col * step
            y = bounds.min_y + row * step
            z = height(x, y)
            positions.append((x - origin[0], y - origin[1], z - origin[2]))
            shade = 0.75 + 0.25 * ((row + col) % 2)
            lift = (z - BASE_Z) / 4.0  # -1..1
            colours.append(
                (
                    int((70 + 30 * lift) * shade),
                    int((130 + 40 * lift) * shade),
                    int((60 + 20 * lift) * shade),
                    255,
                )
            )
    triangles = []
    side = QUADS_PER_SIDE + 1
    for row in range(QUADS_PER_SIDE):
        for col in range(QUADS_PER_SIDE):
            a = row * side + col
            b = a + 1
            c = a + side
            d = c + 1
            triangles += [(a, b, d), (a, d, c)]  # counter-clockwise seen from above
    return TriMesh(positions=positions, triangles=triangles, colors=colours)


def empty_binary_ipl() -> bytes:
    """A binary placement file with no instances and no parked cars: the 76-byte
    header only, with every count zero and both data offsets pointing at its end."""
    header = bytearray(76)
    header[0:4] = b"bnry"
    struct.pack_into("<I", header, 28, 76)  # offset of the (empty) instance block
    struct.pack_into("<I", header, 60, 76)  # offset of the (empty) car block
    return bytes(header)


def shadow_stock_streams(install: Path, dropped: set[str], target: Path) -> int:
    """The game streams the stock *_streamN.ipl files in gta3.img by position even when
    their parent text file is no longer in gta.dat (seen in game: fault at 0x405CB6).
    ModLoader lets a loose file replace an archive entry of the same name, so shadow
    every stream file of a dropped parent with an empty one."""
    target.mkdir(parents=True, exist_ok=True)
    count = 0
    for name in Img.from_file(str(install / "models" / "gta3.img")).list_files():
        lower = name.lower()
        # Besides the *_streamN files of dropped parents, gta3.img holds five scripted
        # placement files with no parent (barriers1, barriers2, carter, crack,
        # truthsfarm) that place exterior models; they go too.
        if lower.endswith(".ipl") and (
            "_stream" not in lower or lower.split("_stream")[0] in dropped
        ):
            (target / lower).write_bytes(empty_binary_ipl())
            count += 1
    return count


def exterior_model_names(install: Path) -> set[str]:
    """Lower-cased names of every model defined by a stock exterior IDE file."""
    names: set[str] = set()
    for raw in (install / "data" / "gta.dat").read_text(encoding="latin-1").splitlines():
        lower = raw.strip().lower()
        if not lower.startswith("ide "):
            continue
        if not (
            any(folder in lower for folder in EXTERIOR_FOLDERS)
            or lower.endswith(EXTERIOR_IDE_FILES)
        ):
            continue
        path = install / raw.strip().split(" ", 1)[1].strip().replace("\\", "/")
        for line in path.read_text(encoding="latin-1").splitlines():
            fields = [field.strip() for field in line.split(",")]
            if len(fields) >= 3 and fields[0].isdigit():
                names.add(fields[1].lower())
    return names


def shadow_stock_collision(install: Path, exterior: set[str], target: Path) -> tuple[int, int]:
    """Without the exterior placements the game allocates a collision model for every
    defined model at start-up and fills the pool (measured: 10150 of 10150, against
    9959 on the stock map), so the first pedestrian crashes it. Shadow each collision
    archive in gta3.img that only serves exterior models with a file holding one
    unused entry, which the loader skips. Returns (files shadowed, models freed)."""
    target.mkdir(parents=True, exist_ok=True)
    placeholder = Col()
    placeholder.models = [
        ColModel(
            name="sae_unused",
            model_id=0,
            version=3,
            bounds=ColBounds(
                center=(0.0, 0.0, 0.0), radius=1.0, min=(-1.0, -1.0, -1.0), max=(1.0, 1.0, 1.0)
            ),
            vertices=[],
            faces=[],
        )
    ]
    blob = placeholder.to_bytes()
    archive = Img.from_file(str(install / "models" / "gta3.img"))
    files = 0
    models = 0
    for name in archive.list_files():
        if not name.lower().endswith(".col"):
            continue
        try:
            entries = [model.name.lower() for model in Col.from_bytes(archive.read(name)).models]
        except Exception:
            continue
        if entries and all(entry in exterior for entry in entries):
            (target / name.lower()).write_bytes(blob)
            files += 1
            models += len(entries)
    return files, models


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


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the empty-world spike folder.")
    parser.add_argument("--tiles", type=int, default=3, help="tiles per side (odd)")
    parser.add_argument(
        "--drop-ides",
        action="store_true",
        help="also drop stock exterior IDE lines (overflows the game's orphan-file directory)",
    )
    parser.add_argument("--draw-distance", type=float, default=299.0)
    parser.add_argument(
        "--big", choices=["none", "bounds", "nocol"], default="none", help="add a long-range object"
    )
    parser.add_argument("--big-z", type=float, default=-8.0, help="its height relative to ground")
    parser.add_argument("--ambient", type=float, default=1.0, help="material ambient")
    parser.add_argument("--diffuse", type=float, default=1.0, help="material diffuse")
    parser.add_argument("--stock-world", action="store_true", help="control: keep the stock map")
    parser.add_argument(
        "--script", choices=["minimal", "stock"], default="minimal", help="which main.scm runs"
    )
    parser.add_argument(
        "--keep", default="", help="comma-separated stock file names to keep, e.g. cull.ipl"
    )
    args = parser.parse_args()

    install = os.environ.get("SAEARTH_SA_INSTALL")
    if not install:
        sys.exit("SAEARTH_SA_INSTALL is not set; needed to read the stock gta.dat.")
    if OUT.exists():
        shutil.rmtree(OUT)
    maps = OUT / MAP_DIR
    maps.mkdir(parents=True)

    centre_col, centre_row = coords.tile_col_row(coords.tile_index(*START))
    reach = args.tiles // 2
    ide_lines = ["objs"]
    insts = []
    col = Col()
    col.models = []
    model_id = FIRST_ID
    for row in range(centre_row - reach, centre_row + reach + 1):
        for column in range(centre_col - reach, centre_col + reach + 1):
            index = row * coords.TILES_PER_SIDE + column
            bounds = coords.tile_bounds(index)
            cx = (bounds.min_x + bounds.max_x) / 2
            cy = (bounds.min_y + bounds.max_y) / 2
            origin = (cx, cy, BASE_Z)
            name = f"sae_t{index:03d}"
            mesh = tile_mesh(bounds, origin)
            write_dff(
                mesh,
                OUT / f"{name}.dff",
                model_name=name,
                ambient=args.ambient,
                diffuse=args.diffuse,
            )
            col.models.append(build_col_model(mesh, model_name=name))
            ide_lines.append(f"{model_id}, {name}, {STOCK_TXD}, {args.draw_distance:g}, 0")
            insts.append(IplInst(model_id, name, 0, *origin, 0.0, 0.0, 0.0, 1.0))
            model_id += 1
    if args.big != "none":
        # One long-range object (draw distance above 300, so a "big building") under
        # the whole block, to find out what such an object needs to be safe near the
        # player. --big-z moves it down, out of reach of the player's collision tests.
        half = coords.TILE_M * args.tiles / 2 + 100.0
        centre_bounds = coords.tile_bounds(centre_row * coords.TILES_PER_SIDE + centre_col)
        bx = (centre_bounds.min_x + centre_bounds.max_x) / 2
        by = (centre_bounds.min_y + centre_bounds.max_y) / 2
        big = TriMesh(
            positions=[
                (-half, -half, 0.0),
                (half, -half, 0.0),
                (half, half, 0.0),
                (-half, half, 0.0),
            ],
            triangles=[(0, 1, 2), (0, 2, 3)],
            colors=[(60, 40, 20, 255)] * 4,
        )
        big_name = "LODsaebig"
        write_dff(big, OUT / f"{big_name}.dff", model_name=big_name, ambient=0.0, diffuse=0.0)
        if args.big == "bounds":
            col.models.append(
                ColModel(
                    name=big_name,
                    model_id=0,
                    version=3,
                    bounds=ColBounds(
                        center=(0.0, 0.0, 0.0),
                        radius=half * 1.5,
                        min=(-half, -half, -1.0),
                        max=(half, half, 1.0),
                    ),
                    vertices=[],
                    faces=[],
                )
            )
        ide_lines.append(f"{model_id}, {big_name}, {STOCK_TXD}, 1500, 0")
        insts.insert(
            0, IplInst(model_id, big_name, 0, bx, by, BASE_Z + args.big_z, 0.0, 0.0, 0.0, 1.0)
        )
        model_id += 1
    ide_lines.append("end")
    (maps / "ground.ide").write_text("\n".join(ide_lines) + "\n", encoding="ascii", newline="\n")
    write_ipl(insts, maps / "ground.ipl")
    (maps / "ground.col").write_bytes(col.to_bytes())

    dropped: set[str] = set()
    if args.stock_world:
        # Control case: leave the stock map alone and only add our tiles and script.
        stock = (Path(install) / "data" / "gta.dat").read_text(encoding="latin-1").splitlines()
        shadowed = 0
    else:
        stock, shadowed = None, None
    keep_files = tuple(name.lower() for name in args.keep.split(",") if name)
    if stock is None:
        stock = filtered_stock_lines(Path(install), (not args.drop_ides), dropped, keep_files)
        shadowed = shadow_stock_streams(Path(install), dropped, OUT / "streams")
        col_files, col_models = shadow_stock_collision(
            Path(install), exterior_model_names(Path(install)), OUT / "collision"
        )
        print(f"shadowed {col_files} stock collision archives ({col_models} models)")
    ours = format_gta_dat(
        [
            GtaDatLine(Kind.COLFILE, f"{MAP_DIR}/ground.col", level=0),
            GtaDatLine(Kind.IDE, f"{MAP_DIR}/ground.ide"),
            GtaDatLine(Kind.IPL, f"{MAP_DIR}/ground.ipl"),
        ]
    )
    text = "\n".join(stock).rstrip() + "\n\n# sa-earth empty world spike\n" + ours
    (OUT / "data" / "gta.dat").write_text(text, encoding="latin-1", newline="\r\n")

    sx, sy = START
    ground = height(sx, sy)
    if args.script == "minimal":
        # ModLoader picks up data/script/main.scm from the mod folder. The stock story
        # script cannot run here: it requests exterior models that no longer exist.
        script_dir = OUT / "data" / "script"
        script_dir.mkdir(parents=True)
        write_minimal_scm(script_dir / "main.scm", (sx, sy, ground + 1.5))
    shots = [
        "# name x y z lookx looky lookz   |   probe name x y z",
        f"overview {sx - 150:.0f} {sy - 150:.0f} {ground + 120:.0f} {sx:.0f} {sy:.0f} {ground:.0f}",
        f"low {sx - 40:.0f} {sy:.0f} {ground + 6:.0f} {sx + 100:.0f} {sy:.0f} {ground:.0f}",
        f"probe drop {sx:.0f} {sy:.0f} {ground + 8:.0f}",
        f"probe slope {sx + 60:.0f} {sy + 45:.0f} {height(sx + 60, sy + 45) + 8:.0f}",
        f"probe off_edge {sx + 2000:.0f} {sy:.0f} 30",
    ]
    SHOTS.write_text("\n".join(shots) + "\n", encoding="ascii", newline="\n")

    print(f"Wrote {OUT} and {SHOTS}")
    print(
        f"{len(insts)} tiles, draw distance {args.draw_distance:g}, "
        f"{'kept' if (not args.drop_ides) else 'dropped'} stock exterior IDEs, "
        f"{len(stock)} stock gta.dat lines kept, {shadowed} stock stream files shadowed; "
        f"ground at start is z={ground:.2f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
