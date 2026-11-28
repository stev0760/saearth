#!/usr/bin/env python3
"""Measure the far land's seams in a built map folder (docs/spikes/31-night-ground-ring.md).

    python tools/dev.py py tools/spikes/seams.py <map folder> [--json OUT]

Reads the folder's own files only: the ring models (``LODsaering*``, placed by
``ring.ipl``) and the ground stand-ins (``LODsae###``, placed by the terrain placement
files). The core's ground is taken from the stand-ins' ground grids (their vertices on
the 25 m stand-in lattice; the stand-in ground is the terrain sunk 0.5 m), so edge
points come every 25 m. It reports, by ``saearth.ring.far.seam_report``:

- how far the always-drawn far mesh's rim stands above the core's edge (positive: a
  slot that shows the sky when looked at from inside), and over how much edge;
- whether the far mesh covers the core (a floor) and its least clearance under the
  core's ground.

And the stand-in reach: at the draw-distance factors 1.0 and 1.8, the share of the
core farther than the stand-ins' draw distance from the centre and from a corner
tile (ground that nothing but the far mesh can draw). Read only.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from saearth.catalog.dffread import read_dff
from saearth.model import coords
from saearth.ring import far

LATTICE_M = 25.0


def placements(maps: Path) -> dict[str, tuple[int, tuple[float, float, float]]]:
    out = {}
    for ipl in sorted(maps.glob("*.ipl")):
        for line in ipl.read_text(encoding="latin-1").splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 11 and parts[0].isdigit():
                out[parts[1].lower()] = (
                    int(parts[0]),
                    tuple(float(v) for v in parts[3:6]),
                )
    return out


def draw_distances(maps: Path) -> dict[str, float]:
    out = {}
    for ide in sorted(maps.glob("*.ide")):
        for line in ide.read_text(encoding="latin-1").splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 5 and parts[0].isdigit():
                out[parts[1].lower()] = float(parts[3])
    return out


def world_mesh(path: Path, origin) -> tuple[np.ndarray, np.ndarray, list[str], np.ndarray]:
    dff = read_dff(path.read_bytes())
    g = dff.geometries[0]
    pos = np.asarray(g.positions, dtype=np.float64) + np.asarray(origin)
    names = [m[1] for m in g.materials]
    return (
        pos,
        np.asarray(g.triangles, dtype=np.int64),
        names,
        np.asarray(g.triangle_materials),
    )


def core_grid(folder: Path, places) -> np.ndarray:
    """Ground heights of the core on the 25 m lattice from the stand-ins (NaN where a
    tile has no stand-in)."""
    n = round(2 * coords.CORE_HALF_M / LATTICE_M) + 1
    grid = np.full((n, n), np.nan)
    for name, (_, origin) in places.items():
        if not (name.startswith("lodsae") and name[6:9].isdigit()):
            continue
        path = folder / "models" / f"LODsae{name[6:]}.dff"
        if not path.exists():
            continue
        pos, tri, names, mats = world_mesh(path, origin)
        ground = {i for i, nm in enumerate(names) if nm.startswith("sael") and nm[4:].isdigit()}
        used = np.unique(tri[np.isin(mats, list(ground))]) if ground else np.arange(len(pos))
        p = pos[used]
        fx = (p[:, 0] + coords.CORE_HALF_M) / LATTICE_M
        fy = (p[:, 1] + coords.CORE_HALF_M) / LATTICE_M
        on = (np.abs(fx - np.rint(fx)) < 0.01) & (np.abs(fy - np.rint(fy)) < 0.01)
        c = np.rint(fx[on]).astype(int)
        r = np.rint(fy[on]).astype(int)
        z = p[on, 2]
        ok = (r >= 0) & (r < n) & (c >= 0) & (c < n)
        for rr, cc, zz in zip(r[ok], c[ok], z[ok], strict=True):
            # The highest vertex at a lattice point is the ground (skirts hang below).
            if not np.isfinite(grid[rr, cc]) or zz > grid[rr, cc]:
                grid[rr, cc] = zz
    return grid


def reach_shares(lod_distance: float) -> dict[str, float]:
    """Share of tile centres beyond the stand-in reach, from the centre and from the
    middle of the south edge, at factors 1.0 and 1.8."""
    out = {}
    t = -coords.CORE_HALF_M + coords.TILE_M * (np.arange(coords.TILES_PER_SIDE) + 0.5)
    x, y = np.meshgrid(t, t)
    for label, (cx, cy) in {
        "centre": (0.0, 0.0),
        "south_edge": (0.0, -coords.CORE_HALF_M + 50.0),
    }.items():
        d = np.hypot(x - cx, y - cy)
        for f in (1.0, 1.8):
            out[f"{label}_f{f:g}"] = float(np.mean(d > lod_distance * f))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    folder = args.folder.resolve()
    maps = folder / "data" / "maps" / "saearth"
    places = placements(maps)
    dists = draw_distances(maps)
    grid = core_grid(folder, places)
    missing = int(np.isnan(grid).sum())
    # Lattice points of a tile without a stand-in stay NaN: left out of the measures.
    meshes = []
    for name, (_, origin) in sorted(places.items()):
        if name.startswith("lodsaering"):
            path = folder / "models" / f"LODsaering{name[10:]}.dff"
            pos, tri, _, _ = world_mesh(path, origin)
            meshes.append((pos, tri))
    if not meshes:
        print("no ring models", file=sys.stderr)
        return 1
    offset = 0
    allp, allt = [], []
    for pos, tri in meshes:
        allp.append(pos)
        allt.append(tri + offset)
        offset += len(pos)
    pos = np.concatenate(allp)
    tri = np.concatenate(allt)
    rep = far.seam_report(
        pos,
        tri,
        grid,
        LATTICE_M,
        coords.CORE_HALF_M,
        sample_m=LATTICE_M,
        inner_sample_m=50.0,
    )
    lod_d = max(
        (d for n, d in dists.items() if n.startswith("lodsae") and n[6:9].isdigit()),
        default=math.nan,
    )
    out = {
        "folder": str(folder),
        "stand_in_lattice_points_missing": missing,
        "rim_rise_m": round(rep.rim_rise_m, 2),
        "rim_open_m": rep.rim_open_m,
        "floor_clearance_m": None
        if rep.floor_clearance_m is None
        else round(rep.floor_clearance_m, 2),
        "coverage": round(rep.coverage, 4),
        "stand_in_draw_distance": lod_d,
        "core_beyond_stand_in_reach": reach_shares(lod_d),
        "ring_vertices": len(pos),
        "ring_triangles": len(tri),
    }
    for line in rep.lines():
        print(line)
    print(json.dumps(out, indent=1))
    if args.json:
        args.json.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
