#!/usr/bin/env python3
"""Build a real-terrain spike: the 6 x 6 km core of a recipe as terrain tiles.

    python tools/dev.py py tools/spikes/realterrain.py [recipe.json] [options]
    bash tools/spikes/shoot.sh realterrain NAME [options]

Writes local/spikes/realterrain/ (never committed) and a shot list. It uses the
empty-world recipe (see docs/spikes/02-empty-world.md) and replaces the test hills
with elevation from Copernicus GLO-30, fetched through the engine's own fetch stage:

- 24 x 24 tiles of 250 m. Each tile is one model with collision and its own origin.
- One low-detail stand-in per tile, drawn from far away, linked as the tile's LOD.
- Vertex colours only: land cover is faked from slope, with a baked hillshade.

Throwaway spike code. The real pipeline will mesh adaptively and texture properly.
"""

from __future__ import annotations

import argparse
import math
import os
import shutil
import sys
from pathlib import Path

import numpy as np
from rwfury import Col, ColBounds, ColModel

sys.path.insert(0, str(Path(__file__).resolve().parent))
import emptyworld  # noqa: E402 - sibling spike script
import ring  # noqa: E402 - sibling spike script

from saearth.fetch.dem import fetch_dem  # noqa: E402
from saearth.generate.heightgrid import grid_bbox, sample_heights  # noqa: E402
from saearth.library import Recipe  # noqa: E402
from saearth.model import coords  # noqa: E402
from saearth.model.coords import LocalFrame  # noqa: E402
from saearth.scm.minimal import write_minimal_scm  # noqa: E402
from saearth.writers.col import build_col_model  # noqa: E402
from saearth.writers.dff import write_dff  # noqa: E402
from saearth.writers.gtadat import GtaDatLine, Kind, format_gta_dat  # noqa: E402
from saearth.writers.ipl import IplInst, write_ipl  # noqa: E402
from saearth.writers.mesh import TriMesh  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
NAME = "realterrain"
OUT = ROOT / "local" / "spikes" / NAME
SHOTS = ROOT / "local" / "spikes" / f"{NAME}.shots.txt"
MAP_DIR = "data/maps/saearth"
DEFAULT_RECIPE = ROOT / "recipes" / "lock-haven-pa.json"

FIRST_ID = 18631
STOCK_TXD = "lodlawnland"
SPACING = 25.0  # metres between height samples
STEPS = int(coords.TILE_M / SPACING)  # quads per tile side
LOD_STRIDE = 5  # the stand-in uses every fifth sample
DATUM_MARGIN = 20.0

# Light direction for the baked shading: from the north-west, 45 degrees up.
SUN = (-0.5, 0.5, 0.7071)
# Vertex colours come out about twice as bright in game as written.
BRIGHTNESS = 0.5
FIELD = (120, 150, 80)
FOREST = (50, 90, 50)
ROCK = (120, 115, 105)


def shade_colours(heights: np.ndarray) -> np.ndarray:
    """An RGB colour per height sample: slope picks the land cover, the sun shades it."""
    dz_dy, dz_dx = np.gradient(heights.astype(np.float64), SPACING)
    normal = np.stack([-dz_dx, -dz_dy, np.ones_like(dz_dx)], axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    light = np.clip(normal @ np.array(SUN), 0.0, 1.0)
    slope = np.degrees(np.arctan(np.hypot(dz_dx, dz_dy)))
    forest = np.clip((slope - 5.0) / 10.0, 0.0, 1.0)[..., None]
    rock = np.clip((slope - 32.0) / 8.0, 0.0, 1.0)[..., None]
    base = np.array(FIELD) * (1 - forest) + np.array(FOREST) * forest
    base = base * (1 - rock) + np.array(ROCK) * rock
    shaded = base * (0.45 + 0.75 * light[..., None]) * BRIGHTNESS
    return np.clip(shaded, 0, 255).astype(np.uint8)


def grid_mesh(
    heights: np.ndarray,
    colours: np.ndarray,
    row0: int,
    col0: int,
    stride: int,
    origin: tuple[float, float, float],
) -> TriMesh:
    """A regular grid mesh over one tile, taking every `stride`-th sample."""
    count = STEPS // stride
    positions = []
    vertex_colours = []
    for i in range(count + 1):
        for j in range(count + 1):
            row = row0 + i * stride
            col = col0 + j * stride
            x = -coords.CORE_HALF_M + col * SPACING
            y = -coords.CORE_HALF_M + row * SPACING
            positions.append((x - origin[0], y - origin[1], float(heights[row, col]) - origin[2]))
            r, g, b = (int(value) for value in colours[row, col])
            vertex_colours.append((r, g, b, 255))
    triangles = []
    side = count + 1
    for i in range(count):
        for j in range(count):
            a = i * side + j
            b = a + 1
            c = a + side
            d = c + 1
            triangles += [(a, b, d), (a, d, c)]
    return TriMesh(positions=positions, triangles=triangles, colors=vertex_colours)


def bounds_only(name: str, mesh: TriMesh) -> ColModel:
    xs, ys, zs = zip(*mesh.positions, strict=True)
    lo = (min(xs), min(ys), min(zs))
    hi = (max(xs), max(ys), max(zs))
    centre = tuple((a + b) / 2 for a, b in zip(lo, hi, strict=True))
    radius = max(math.dist(centre, p) for p in mesh.positions) + 1.0
    return ColModel(
        name=name,
        model_id=0,
        version=3,
        bounds=ColBounds(center=centre, radius=radius, min=lo, max=hi),
        vertices=[],
        faces=[],
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the real-terrain spike folder.")
    parser.add_argument("recipe", nargs="?", type=Path, default=DEFAULT_RECIPE)
    parser.add_argument("--far-clip", type=float, default=3000.0)
    parser.add_argument("--lod-distance", type=float, default=3000.0)
    args = parser.parse_args()

    install = os.environ.get("SAEARTH_SA_INSTALL")
    library = os.environ.get("SAEARTH_LIBRARY")
    if not install or not library:
        sys.exit("SAEARTH_SA_INSTALL and SAEARTH_LIBRARY must be set.")
    recipe = Recipe.load(args.recipe)
    frame = LocalFrame(*recipe.center)
    extent = (-coords.CORE_HALF_M, coords.CORE_HALF_M)
    dem = fetch_dem(Path(library) / "cache", *grid_bbox(frame, extent))
    real = sample_heights(frame, dem, extent, SPACING)
    datum = float(real.min()) - DATUM_MARGIN
    heights = real - datum
    colours = shade_colours(heights)

    if OUT.exists():
        shutil.rmtree(OUT)
    maps = OUT / MAP_DIR
    maps.mkdir(parents=True)
    models = OUT / "models"
    models.mkdir()

    ide_lines = ["objs"]
    lod_insts: list[IplInst] = []
    tile_insts: list[IplInst] = []
    col = Col()
    col.models = []
    tile_count = coords.TILE_COUNT
    for index in range(tile_count):
        tile_col, tile_row = coords.tile_col_row(index)
        bounds = coords.tile_bounds(index)
        row0 = tile_row * STEPS
        col0 = tile_col * STEPS
        patch = heights[row0 : row0 + STEPS + 1, col0 : col0 + STEPS + 1]
        origin = (
            (bounds.min_x + bounds.max_x) / 2,
            (bounds.min_y + bounds.max_y) / 2,
            float((patch.min() + patch.max()) / 2),
        )
        name = f"sae_t{index:03d}"
        lod_name = f"lod_sae{index:03d}"
        mesh = grid_mesh(heights, colours, row0, col0, 1, origin)
        lod_mesh = grid_mesh(heights, colours, row0, col0, LOD_STRIDE, origin)
        write_dff(mesh, models / f"{name}.dff", model_name=name, ambient=0.0, diffuse=0.0)
        write_dff(lod_mesh, models / f"{lod_name}.dff", model_name=lod_name, ambient=0.0, diffuse=0.0)
        col.models.append(build_col_model(mesh, model_name=name))
        col.models.append(bounds_only(lod_name, lod_mesh))
        tile_id = FIRST_ID + index
        lod_id = FIRST_ID + tile_count + index
        ide_lines.append(f"{tile_id}, {name}, {STOCK_TXD}, 299, 0")
        ide_lines.append(f"{lod_id}, {lod_name}, {STOCK_TXD}, {args.lod_distance:g}, 0")
        # LOD instances come first in the file; a tile points at its LOD by index.
        lod_insts.append(IplInst(lod_id, lod_name, 0, *origin, 0.0, 0.0, 0.0, 1.0))
        tile_insts.append(IplInst(tile_id, name, 0, *origin, 0.0, 0.0, 0.0, 1.0, lod_index=index))
    ide_lines.append("end")
    (maps / "terrain.ide").write_text("\n".join(ide_lines) + "\n", encoding="ascii", newline="\n")
    write_ipl([*lod_insts, *tile_insts], maps / "terrain.ipl")
    (maps / "terrain.col").write_bytes(col.to_bytes())

    dropped: set[str] = set()
    stock = emptyworld.filtered_stock_lines(Path(install), True, dropped, ())
    streams = emptyworld.shadow_stock_streams(Path(install), dropped, OUT / "streams")
    col_files, _ = emptyworld.shadow_stock_collision(
        Path(install), emptyworld.exterior_model_names(Path(install)), OUT / "collision"
    )
    ours = format_gta_dat(
        [
            GtaDatLine(Kind.COLFILE, f"{MAP_DIR}/terrain.col", level=0),
            GtaDatLine(Kind.IDE, f"{MAP_DIR}/terrain.ide"),
            GtaDatLine(Kind.IPL, f"{MAP_DIR}/terrain.ipl"),
        ]
    )
    text = "\n".join(stock).rstrip() + "\n\n# sa-earth real terrain spike\n" + ours
    (OUT / "data" / "gta.dat").write_text(text, encoding="latin-1", newline="\r\n")
    if args.far_clip > 0:
        ring.patch_timecyc(
            Path(install) / "data" / "timecyc.dat", OUT / "data" / "timecyc.dat", args.far_clip, -1
        )

    def ground(x: float, y: float) -> float:
        col_index = round((x + coords.CORE_HALF_M) / SPACING)
        row_index = round((y + coords.CORE_HALF_M) / SPACING)
        return float(heights[row_index, col_index])

    start = (0.0, 0.0, ground(0.0, 0.0) + 1.5)
    script_dir = OUT / "data" / "script"
    script_dir.mkdir(parents=True)
    write_minimal_scm(script_dir / "main.scm", start)

    top = float(heights.max())
    steep = np.unravel_index(int(np.argmax(np.hypot(*np.gradient(heights, SPACING)))), heights.shape)
    steep_x = -coords.CORE_HALF_M + steep[1] * SPACING
    steep_y = -coords.CORE_HALF_M + steep[0] * SPACING
    eye = ground(0.0, 0.0) + 120.0
    shots = [
        "# name x y z lookx looky lookz   |   probe name x y z",
        f"from_south 0 -2900 {top + 250:.0f} 0 0 {ground(0, 0):.0f}",
        f"from_east 2900 0 {top + 250:.0f} 0 0 {ground(0, 0):.0f}",
        f"north 0 0 {eye:.0f} 0 2500 {eye - 60:.0f}",
        f"east 0 0 {eye:.0f} 2500 0 {eye - 60:.0f}",
        f"south 0 0 {eye:.0f} 0 -2500 {eye - 60:.0f}",
        f"west 0 0 {eye:.0f} -2500 0 {eye - 60:.0f}",
        f"probe centre 0 0 {ground(0, 0) + 6:.0f}",
        f"probe steep {steep_x:.0f} {steep_y:.0f} {ground(steep_x, steep_y) + 6:.0f}",
    ]
    SHOTS.write_text("\n".join(shots) + "\n", encoding="ascii", newline="\n")

    print(f"Wrote {OUT} and {SHOTS}")
    print(
        f"{recipe.name}: real elevation {real.min():.1f}..{real.max():.1f} m, datum {datum:.1f}, "
        f"game Z {heights.min():.1f}..{heights.max():.1f}; {tile_count} tiles + {tile_count} LODs"
    )
    print(
        f"shadowed {streams} stream files and {col_files} collision archives; "
        f"far clip {args.far_clip:g}; start {start[0]:.0f}, {start[1]:.0f}, {start[2]:.1f}; "
        f"centre ground {ground(0, 0):.1f}; steepest at ({steep_x:.0f}, {steep_y:.0f})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
