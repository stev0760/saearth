#!/usr/bin/env python3
"""Build the spike 1 mod folder: does scenery outside the world box render?

    python tools/dev.py py tools/spikes/ring.py [options]
    python tools/dev.py py tools/spikes/run_unattended.py \
        --shots local/spikes/ring.shots.txt --label NAME

Writes local/spikes/ring/ (never committed) and a matching shot list,
local/spikes/ring.shots.txt. The stock map is left in place; this only adds big
coloured pyramids as seen from a viewpoint 400 m above east Los Santos:

    variant T ("true position"): one object per marker, placed at the marker's real
        position. Bearings north of east.
    variant E ("edge anchored"): one single object placed just inside the box edge
        whose mesh contains every marker. Bearings south of east.

Markers are listed by distance from the viewpoint (--distances, km). Each pyramid is
scaled with its distance, so they all look the same size if they render: about 20
degrees wide and 8 degrees tall. Colours go red, yellow, green, magenta, in the order
of the distances.

The far clip and fog start of every weather can be overridden through a patched copy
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
SHOTS = ROOT / "local" / "spikes" / "ring.shots.txt"
MAP_DIR = "data/maps/saearth"

VIEWPOINT = (2600.0, -1700.0, 400.0)  # above east Los Santos
ANCHOR = (2900.0, -1700.0, 0.0)  # where the edge-anchored object is placed
FIRST_ID = 18631  # stock definitions end at 18630
STOCK_TXD = "lodlawnland"  # an existing stock texture archive; the models use no textures

COLOURS = [(230, 40, 40), (240, 220, 40), (40, 200, 70), (230, 50, 220)]
FIRST_BEARING_DEG = 15.0
BEARING_STEP_DEG = 20.0
WIDTH_PER_M = 0.35
HEIGHT_PER_M = 0.15
BASE_Z = -20.0

TIMECYC_FAR_CLIP = 27
TIMECYC_FOG_START = 28
TIMECYC_MIN_FIELDS = 40

Vec3 = tuple[float, float, float]


def pyramid(centre: Vec3, distance: float, rgb: tuple[int, int, int]) -> TriMesh:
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


def bounds_only_col(name: str, mesh: TriMesh, include_origin: bool) -> ColModel:
    """Collision entry with bounds and nothing to collide with.

    The game only draws an object whose bounding rectangle touches the -3000..3000 box
    (seen in game: a mesh lying wholly outside is never drawn, wherever the object
    itself is placed). With include_origin the bounds are stretched to cover the
    object's own position, which for the edge-anchored variant is inside the box.
    """
    points = [*mesh.positions, (0.0, 0.0, 0.0)] if include_origin else list(mesh.positions)
    xs, ys, zs = zip(*points, strict=True)
    lo = (min(xs), min(ys), min(zs))
    hi = (max(xs), max(ys), max(zs))
    centre = tuple((a + b) / 2 for a, b in zip(lo, hi, strict=True))
    radius = max(math.dist(centre, p) for p in points) + 1.0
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
        if fog_start >= 0:
            fields[TIMECYC_FOG_START] = f"{fog_start:.2f}"
        lines[index] = "\t".join(fields)
        changed += 1
    target.write_text("\r\n".join(lines) + "\r\n", encoding="latin-1", newline="")
    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the scenic ring spike folder.")
    parser.add_argument("--far-clip", type=float, default=0.0, help="0 keeps the stock file")
    parser.add_argument(
        "--fog-start",
        type=float,
        default=None,
        help="default: 90%% of far clip; negative keeps the stock values",
    )
    parser.add_argument("--draw-distance", type=float, default=40000.0)
    parser.add_argument("--distances", default="5,10,20,30", help="km from the viewpoint")
    parser.add_argument("--variants", default="te", help="which variants to place: t, e or te")
    parser.add_argument(
        "--col", choices=["colfile", "loose", "none"], default="colfile", help="how collision ships"
    )
    parser.add_argument("--ide-flags", type=int, default=0)
    parser.add_argument(
        "--bounds",
        choices=["origin", "mesh"],
        default="origin",
        help="collision bounds cover the object position too (origin) or the mesh only",
    )
    args = parser.parse_args()
    distances = [float(value) * 1000.0 for value in args.distances.split(",")]
    if len(distances) > len(COLOURS):
        sys.exit(f"At most {len(COLOURS)} distances.")

    install = os.environ.get("SAEARTH_SA_INSTALL")
    if not install:
        sys.exit("SAEARTH_SA_INSTALL is not set; needed to read stock gta.dat and timecyc.dat.")
    if OUT.exists():
        shutil.rmtree(OUT)
    maps = OUT / MAP_DIR
    maps.mkdir(parents=True)

    # The stock game has room for only a handful of extra collision entries while
    # the stock map is loaded (four new models load, eight crash the collision
    # loader), so the edge-anchored variant is one model holding all its pyramids.
    models: list[tuple[str, Vec3, list[TriMesh]]] = []
    edge_parts: list[TriMesh] = []
    shots: list[tuple[str, Vec3]] = []
    rows = []
    for variant, sign in (("t", 1.0), ("e", -1.0)):
        if variant not in args.variants:
            continue
        for index, distance in enumerate(distances):
            angle = math.radians(sign * (FIRST_BEARING_DEG + BEARING_STEP_DEG * index))
            world = (
                VIEWPOINT[0] + distance * math.cos(angle),
                VIEWPOINT[1] + distance * math.sin(angle),
                0.0,
            )
            name = f"sae_ring_{variant}{index}"
            if variant == "t":
                models.append((name, world, [pyramid((0.0, 0.0, 0.0), distance, COLOURS[index])]))
                origin = world
            else:
                local = (world[0] - ANCHOR[0], world[1] - ANCHOR[1], world[2] - ANCHOR[2])
                edge_parts.append(pyramid(local, distance, COLOURS[index]))
                origin = ANCHOR
            shots.append((f"{variant}{index}_{distance / 1000:g}km", world))
            rows.append((name, distance, world, origin))
    if edge_parts:
        models.append(("sae_ring_e", ANCHOR, edge_parts))

    ide_lines = ["objs"]
    insts: list[IplInst] = []
    cols: list[ColModel] = []
    for model_id, (name, origin, parts) in enumerate(models, start=FIRST_ID):
        mesh = merge(parts)
        write_dff(mesh, OUT / f"{name}.dff", model_name=name)
        cols.append(bounds_only_col(name, mesh, include_origin=args.bounds == "origin"))
        ide_lines.append(
            f"{model_id}, {name}, {STOCK_TXD}, {args.draw_distance:g}, {args.ide_flags}"
        )
        insts.append(IplInst(model_id, name, 0, *origin, 0.0, 0.0, 0.0, 1.0))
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

    # ModLoader does not merge a mod's data/gta.dat into the stock one: it replaces it.
    # So the spike's gta.dat is the stock file from the user's install plus our lines.
    stock = (Path(install) / "data" / "gta.dat").read_text(encoding="latin-1")
    col_lines = (
        [GtaDatLine(Kind.COLFILE, f"{MAP_DIR}/ring.col", level=0)] if args.col == "colfile" else []
    )
    ours = format_gta_dat(
        [
            *col_lines,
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

    # One picture per marker, aimed at the middle of the pyramid, plus the city.
    vx, vy, vz = VIEWPOINT
    shot_lines = ["# name x y z lookx looky lookz"]
    for name, world in shots:
        height = math.dist(world[:2], VIEWPOINT[:2]) * HEIGHT_PER_M / 2
        shot_lines.append(
            f"{name} {vx:.0f} {vy:.0f} {vz:.0f} {world[0]:.0f} {world[1]:.0f} {height:.0f}"
        )
    shot_lines.append(f"city {vx:.0f} {vy:.0f} {vz:.0f} {vx - 1400:.0f} {vy:.0f} 0")
    SHOTS.write_text("\n".join(shot_lines) + "\n", encoding="ascii", newline="\n")

    print(f"Wrote {OUT} and {SHOTS}")
    print(f"draw distance {args.draw_distance:g}; ide flags {args.ide_flags}; {note}")
    for name, distance, world, origin in rows:
        print(
            f"  {name}  {distance / 1000:>5g} km  mesh at ({world[0]:8.0f}, {world[1]:8.0f})"
            f"  object at ({origin[0]:8.0f}, {origin[1]:8.0f})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
