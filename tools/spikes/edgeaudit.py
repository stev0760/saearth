"""The map edge and the water traps measured on a built map folder (docs/spikes/34).

    python tools/dev.py py tools/spikes/edgeaudit.py <map folder> --layers <layers.pkl>

Reads the folder's ``terrain.col`` back and places every collision model where the
placement files put it, then:

- walks the whole perimeter every metre and tests horizontal probes at four heights
  above the ground (0.5, 2, 10 and 25 m) from 20 m inside the edge to 5 m outside it
  against the collision (``saearth.generate.mapedge.audit_walls``); open sea sides from
  the folder's ``saearth-map.ini`` are skipped;
- runs the water trap check with every steep collision face as a wall
  (``saearth.generate.waterexit``).

The ground and the water planes come from a pickle of the build's layers (``heights``,
``datum``, ``water``), as ``local/spikes/e34/build.py`` writes it. Prints JSON.
"""

from __future__ import annotations

import argparse
import json
import math
import pickle
import sys
from pathlib import Path

import numpy as np
from rwfury import Col
from saearth.build.glue import edgeglue
from saearth.build.terrain import MAP_DIR, SPACING
from saearth.generate import mapedge, waterexit
from saearth.model import coords
from saearth.writers import mapsettings
from saearth.writers.ipl import IplInst, parse_ipl


def placed_meshes(folder: Path) -> list[tuple[np.ndarray, np.ndarray]]:
    maps = folder / MAP_DIR
    col = Col.from_file(str(maps / "terrain.col"))
    where: dict[str, tuple[float, float, float]] = {}
    for ipl in sorted(maps.glob("*.ipl")):
        for e in parse_ipl(ipl):
            if isinstance(e, IplInst) and e.model not in where:
                where[e.model] = (e.x, e.y, e.z)
    out = []
    for m in col.models:
        o = where.get(m.name)
        if o is None or not m.faces:
            continue
        v = np.asarray(m.vertices, dtype=np.float64) + np.asarray(o)
        f = np.array([(q.a, q.b, q.c) for q in m.faces], dtype=np.int64)
        out.append((v, f))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--layers", type=Path, required=True)
    ap.add_argument("--step", type=float, default=1.0)
    args = ap.parse_args()
    layers = pickle.loads(args.layers.read_bytes())
    heights = np.asarray(layers["heights"], dtype=np.float64)
    datum = float(layers["datum"])
    origin = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
    meshes = placed_meshes(args.folder)
    ground = edgeglue._terrain(heights, SPACING, origin)  # type: ignore[no-untyped-call]
    ini = args.folder / mapsettings.FILE_NAME
    sea: tuple[str, ...] = ()
    if ini.is_file():
        sea = mapsettings.read_settings(ini.read_text(encoding="ascii")).edge.sea_sides
    res = mapedge.audit_walls(
        meshes, ground, step_m=args.step, skip=(lambda side, s: side in sea) if sea else None
    )
    out: dict[str, object] = {
        "collision_models_placed": len(meshes),
        "faces": int(sum(f.shape[0] for _, f in meshes)),
        "perimeter": {
            "probes": res["probes"],
            "blocked": res["blocked"],
            "open_m": res["open_m"],
            "open_stretches": [[s, round(a, 1), round(b, 1)] for s, a, b in res["open_stretches"]],
        },
    }
    water = layers.get("water")
    if water is not None:
        field = waterexit.water_field(
            edgeglue._rects(water, datum),  # type: ignore[no-untyped-call]
            (-3000.0, 3000.0),
        )
        walls = waterexit.wall_segments(meshes)
        rep = waterexit.trap_report(field, ground, walls, edge=edgeglue.EDGE_BAND)
        out["water"] = {
            "summary": rep.summary(),
            "trapped_shore_m": rep.trapped_shore_m,
            "stretches": [
                {
                    "x": g.x,
                    "y": g.y,
                    "shore_m": g.shore_m,
                    "distance_m": g.distance_m if math.isfinite(g.distance_m) else None,
                }
                for g in sorted(rep.groups, key=lambda g: -g.shore_m)
            ],
        }
    json.dump(out, sys.stdout, indent=1)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
