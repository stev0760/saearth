#!/usr/bin/env python3
"""Build the spike 1 mod folder: does scenery outside the world box render?

    python tools/dev.py py tools/spikes/ring.py [--far-clip N] [--draw-distance N]
    python tools/dev.py workcopy spike ring

Writes local/spikes/ring/ (never committed). The stock map is left in place; this
only adds eight big coloured pyramids over the sea around Los Santos, as seen from
the east side of the city:

    variant T ("true position"): the object sits at its real position, wholly
        outside the -3000..3000 box. Placed to the NORTH-EAST.
    variant E ("edge anchored"): the object sits just inside the box edge and
        its mesh reaches out to the same kind of distance. Placed to the SOUTH-EAST.

    distance from the viewpoint    colour
    5 km                           red
    10 km                          yellow
    20 km                          green
    30 km                          magenta

Each pyramid is scaled with its distance, so all eight look the same size if they
render: about 20 degrees wide and 8 degrees tall. The nearer ones sit lower on the
compass (closer to due east), the 30 km ones closest to due north / due south.

The far clip and fog start of every weather are overridden through a patched copy
of the timecyc.dat from the user's own install (read from SAEARTH_SA_INSTALL).
Throwaway spike code: clarity over polish.
"""

from __future__ import annotations

import argparse
import math
import os
import shutil
import sys
from pathlib import Path

from rwfury import Col, ColBounds, ColModel
from saearth.writers.dff import write_dff
from saearth.writers.gtadat import GtaDatLine, Kind, format_gta_dat
from saearth.writers.ipl import IplInst, write_ipl
from saearth.writers.mesh import TriMesh

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "local" / "spikes" / "ring"
MAP_DIR = "data/maps/saearth"

VIEWPOINT = (2600.0, -1700.0)  # east Los Santos, near the player's start
ANCHOR = (2900.0, -1700.0, 0.0)  # where edge-anchored objects are placed
FIRST_ID = 18631  # stock definitions end at 18630
STOCK_TXD = "lodlawnland"  # an existing stock texture archive; the models use no textures

DISTANCES_KM = (5, 10, 20, 30)
BEARINGS_DEG = (15.0, 35.0, 55.0, 75.0)  # from due east; T is north of east, E south
COLOURS = {
    5: (230, 40, 40),
    10: (240, 220, 40),
    20: (40, 200, 70),
    30: (230, 50, 220),
}
WIDTH_PER_M = 0.35
HEIGHT_PER_M = 0.15
BASE_Z = -20.0

TIMECYC_FAR_CLIP = 27
TIMECYC_FOG_START = 28
TIMECYC_MIN_FIELDS = 40


def pyramid(centre: tuple[float, float, float], distance: float, rgb: tuple[int, int, int]):
    """A square pyramid in model space, centred on `centre`."""
    half = distance * WIDTH_PER_M / 2
    cx, cy, cz = centre
    positions = [
        (cx - half, cy - half, cz + BASE_Z),
        (cx + half, cy - half, cz + BASE_Z),
        (cx + half, cy + half, cz + BASE_Z),
        (cx - half, cy + half, cz + BASE_Z),
        (cx, cy, cz + distance * HEIGHT_PER_M),
    ]
    # Counter-clockwise seen from outside.
    triangles = [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)]
    dark = tuple(int(c * 0.45) for c in rgb)
    colours = [(*dark, 255)] * 4 + [(*rgb, 255)]
    return TriMesh(positions=positions, triangles=triangles, colors=colours)


def merge(parts: list[TriMesh]) -> TriMesh:
    positions: list = []
    triangles: list = []
    colours: list = []
    for part in parts:
        base = len(positions)
        positions.extend(part.positions)
        colours.extend(part.colors or [])
        triangles.extend((a + base, b + base, c + base) for a, b, c in part.triangles)
    return TriMesh(positions=positions, triangles=triangles, colors=colours)


def bounds_only_col(name: str, mesh: TriMesh) -> ColModel:
    """Collision entry with correct bounds and nothing to collide with."""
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


def patch_timecyc(source: Path, target: Path, far_clip: float, fog_start: float) -> int:
    lines = source.read_text(encoding="latin-1").splitlines()
    changed = 0
    for index, line in enumerate(lines):
        fields = line.split()
        if line.lstrip().startswith("//") or len(fields) < TIMECYC_MIN_FIELDS:
            continue
        fields[TIMECYC_FAR_CLIP] = f"{far_clip:.2f}"
        fields[TIMECYC_FOG_START] = f"{fog_start:.2f}"
        lines[index] = "\t".join(fields)
        changed += 1
    target.write_text("\r\n".join(lines) + "\r\n", encoding="latin-1", newline="")
    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the scenic ring spike folder.")
    parser.add_argument("--far-clip", type=float, default=32000.0, help="0 keeps the stock file")
    parser.add_argument("--fog-start", type=float, default=None, help="default: 90%% of far clip")
    parser.add_argument("--draw-distance", type=float, default=40000.0)
    parser.add_argument("--variants", default="te", help="which variants to place: t, e or te")
    parser.add_argument(
        "--col", choices=["colfile", "loose", "none"], default="colfile", help="how collision ships"
    )
    args = parser.parse_args()

    if OUT.exists():
        shutil.rmtree(OUT)
    maps = OUT / MAP_DIR
    maps.mkdir(parents=True)

    ide_lines = ["objs"]
    insts: list[IplInst] = []
    cols: list[ColModel] = []
    model_id = FIRST_ID
    rows = []
    # The stock game has room for only a handful of extra collision entries while
    # the stock map is loaded (four new models load, eight crash the collision
    # loader), so the edge-anchored variant is one model holding all four pyramids.
    models: list[tuple[str, tuple[float, float, float], list[TriMesh]]] = []
    edge_parts: list[TriMesh] = []
    for variant, sign in (("t", 1.0), ("e", -1.0)):
        if variant not in args.variants:
            continue
        for km, bearing in zip(DISTANCES_KM, BEARINGS_DEG, strict=True):
            distance = km * 1000.0
            angle = math.radians(sign * bearing)
            world = (
                VIEWPOINT[0] + distance * math.cos(angle),
                VIEWPOINT[1] + distance * math.sin(angle),
                0.0,
            )
            if variant == "t":
                part = pyramid((0.0, 0.0, 0.0), distance, COLOURS[km])
                models.append((f"sae_ring_t{km:02d}", world, [part]))
                rows.append((f"sae_ring_t{km:02d}", "T", km, world, world))
            else:
                local_centre = tuple(w - a for w, a in zip(world, ANCHOR, strict=True))
                edge_parts.append(pyramid(local_centre, distance, COLOURS[km]))
                rows.append(("sae_ring_e", "E", km, world, ANCHOR))
    if edge_parts:
        models.append(("sae_ring_e", ANCHOR, edge_parts))

    for name, origin, parts in models:
        mesh = merge(parts)
        write_dff(mesh, OUT / f"{name}.dff", model_name=name)
        cols.append(bounds_only_col(name, mesh))
        ide_lines.append(f"{model_id}, {name}, {STOCK_TXD}, {args.draw_distance:g}, 0")
        insts.append(IplInst(model_id, name, 0, *origin, 0.0, 0.0, 0.0, 1.0))
        model_id += 1
    ide_lines.append("end")

    (maps / "ring.ide").write_text("\n".join(ide_lines) + "\n", encoding="ascii", newline="\n")
    write_ipl(insts, maps / "ring.ipl")
    col = Col()
    col.models = cols
    if args.col == "colfile":
        (maps / "ring.col").write_bytes(col.to_bytes())
    elif args.col == "loose":
        # Streamed like the stock archives: ModLoader treats a loose .col as if it
        # were inside gta3.img.
        (OUT / "sae_ring.col").write_bytes(col.to_bytes())
    install = os.environ.get("SAEARTH_SA_INSTALL")
    if not install:
        sys.exit("SAEARTH_SA_INSTALL is not set; needed to read stock gta.dat and timecyc.dat.")
    # ModLoader does not merge a mod's data/gta.dat into the stock one: it replaces it
    # (found the hard way: the first run loaded no stock map and crashed). So the
    # spike's gta.dat is the stock file from the user's install plus our lines.
    stock = (Path(install) / "data" / "gta.dat").read_text(encoding="latin-1")
    ours = format_gta_dat(
        [
            *(
                [GtaDatLine(Kind.COLFILE, f"{MAP_DIR}/ring.col", level=0)]
                if args.col == "colfile"
                else []
            ),
            GtaDatLine(Kind.IDE, f"{MAP_DIR}/ring.ide"),
            GtaDatLine(Kind.IPL, f"{MAP_DIR}/ring.ipl"),
        ]
    )
    merged = stock.rstrip() + "\n\n# sa-earth ring spike\n" + ours
    (OUT / "data" / "gta.dat").write_text(merged, encoding="latin-1", newline="\r\n")

    note = "stock far clip"
    if args.far_clip > 0:
        fog = args.fog_start if args.fog_start is not None else args.far_clip * 0.9
        count = patch_timecyc(
            Path(install) / "data" / "timecyc.dat", OUT / "data" / "timecyc.dat", args.far_clip, fog
        )
        note = f"far clip {args.far_clip:g}, fog start {fog:g} on {count} timecyc rows"

    print(f"Wrote {OUT}")
    print(f"draw distance {args.draw_distance:g}; {note}")
    for name, variant, km, world, origin in rows:
        print(
            f"  {name}  {variant} {km:>2} km  mesh at ({world[0]:8.0f}, {world[1]:8.0f})"
            f"  object at ({origin[0]:8.0f}, {origin[1]:8.0f})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
