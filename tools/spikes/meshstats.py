"""Geometry, ids and sizes of a built map folder, measured from the files the game reads.

    python tools/dev.py py tools/spikes/meshstats.py <map folder> [--json OUT] [--at X,Y ...]

For every placement in the map's own placement files whose model the map defines
(``data/maps/saearth/*.ide``) it reads the model file and counts vertices and
triangles, by texture name. It then reports, for each point given with ``--at`` (game
x, y; default the map origin and a wooded spot), the working set at the stock
draw-distance factor 1.0 and at the dev machine's 1.8: every detailed placement whose
own draw distance times the factor reaches the point (distance from the placement's
position, as docs/research/stock-streaming-and-standins.md section 5 did), split by kind
of geometry (the texture's name decides: ``KIND_RULES``), and the stand-ins within
their own distance. Also: model ids used (and in which ranges), model counts and
largest models, stand-in sizes, folder size. Read only.

Kinds are a guide for comparing builds (the same rules on both sides), not exact.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from saearth.catalog.dffread import read_dff

KIND_RULES = (
    ("tree", ("sae_g_tree_",)),
    ("walk", ("sae_g_walk_",)),
    ("kerb", ("sae_g_kerb",)),
    ("paved", ("sae_g_paved", "sae_g_concrete")),
    ("lawn", ("sae_g_grass_lawn",)),
    (
        "ground_other",
        (
            "sae_g_grass",
            "sae_g_wood",
            "sae_g_scrub",
            "sae_g_rock",
            "sae_g_bank",
            "sae_g_river_bed",
            "sae_g_tarmac",
            "sae_g_track",
            "sae_g_ballast",
        ),
    ),
    ("bridge", ("sae_g_bridge", "sae_g_guardrail", "sae_g_deck")),
    ("road", ("sae_r_",)),
    ("facade", ("sae_f_",)),
    ("building", ("sae_l_", "sae_a", "svc", "saesign", "sae_s")),
)
"""Texture name prefixes by kind (the build's texture names: ``sae_g_`` ground and
structure looks, ``sae_r_`` road looks, ``sae_l_`` and ``sae_f_`` building looks,
``svc`` and ``saesign`` business fronts and name signs); the first rule that matches
wins. Stand-in textures are counted under their own name."""


def _kind(texture: str, names: dict[str, str]) -> str:
    t = texture.lower()
    if t in names:
        return names[t]
    for kind, prefixes in KIND_RULES:
        if t.startswith(prefixes):
            return kind
    if not t:
        return "untextured"
    return "other:" + t


def read_ides(maps: Path) -> dict[int, tuple[str, str, float]]:
    out: dict[int, tuple[str, str, float]] = {}
    for ide in sorted(maps.glob("*.ide")):
        section = ""
        for raw in ide.read_text(encoding="latin-1").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line in ("objs", "tobj", "txdp", "anim", "2dfx", "path", "cars", "peds"):
                section = line
                continue
            if line == "end":
                section = ""
                continue
            if section != "objs":
                continue
            f = [x.strip() for x in line.split(",")]
            if len(f) >= 4 and f[0].isdigit():
                out[int(f[0])] = (f[1], f[2], float(f[3]))
    return out


def read_ipls(maps: Path) -> list[tuple[int, str, float, float, float, int, str]]:
    out = []
    for ipl in sorted(maps.glob("*.ipl")):
        section = ""
        for raw in ipl.read_text(encoding="latin-1").splitlines():
            line = raw.strip()
            if line in ("inst", "cars", "enex", "pick", "jump", "zone", "cull", "occl"):
                section = line
                continue
            if line == "end":
                section = ""
                continue
            if section != "inst":
                continue
            f = [x.strip() for x in line.split(",")]
            if len(f) >= 11 and f[0].lstrip("-").isdigit():
                out.append(
                    (int(f[0]), f[1], float(f[3]), float(f[4]), float(f[5]), int(f[10]), ipl.name)
                )
    return out


def model_stats(path: Path, names: dict[str, str]) -> dict[str, object]:
    data = read_dff(path.read_bytes())
    kinds: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    verts = tris = 0
    textures = set()
    mat_list: list[str] = []
    for g in data.geometries:
        verts += g.vertex_count
        tris += g.triangle_count
        if g.triangle_count == 0:
            continue
        mats = [m[1] for m in g.materials] or [""]
        mat_list.extend(str(m).lower() for m in mats)
        tm = np.asarray(g.triangle_materials)
        counts = np.bincount(tm, minlength=len(mats))
        for i, c in enumerate(counts):
            if c:
                k = _kind(mats[i] if i < len(mats) else "", names)
                kinds[k][1] += int(c)
                textures.add(mats[i] if i < len(mats) else "")
        # Vertices by kind: each vertex counted once, for the first triangle using it.
        owner = np.full(g.vertex_count, -1, dtype=np.int64)
        flat = np.asarray(g.triangles).reshape(-1)
        mat3 = np.repeat(tm, 3)
        order = np.arange(len(flat))[::-1]
        owner[flat[order]] = mat3[order]
        for i in np.unique(owner[owner >= 0]):
            k = _kind(mats[i] if i < len(mats) else "", names)
            kinds[k][0] += int((owner == i).sum())
    return {
        "vertices": verts,
        "triangles": tris,
        "geometries": len(data.geometries),
        "materials": sum(len(g.materials) for g in data.geometries),
        "kinds": {k: v for k, v in sorted(kinds.items())},
        "material_textures": mat_list,
        "bytes": path.stat().st_size,
    }


def texture_names(folder: Path) -> dict[str, str]:
    del folder
    return {}


def ranges(ids: list[int]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for i in sorted(ids):
        if out and i == out[-1][1] + 1:
            out[-1] = (out[-1][0], i)
        else:
            out.append((i, i))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--at", action="append", default=[])
    ap.add_argument("--tile", action="append", type=int, default=[])
    args = ap.parse_args()
    folder: Path = args.folder
    maps = folder / "data" / "maps" / "saearth"
    models = folder / "models"
    ides = read_ides(maps)
    insts = [i for i in read_ipls(maps) if i[0] in ides]
    names = texture_names(folder)
    stats: dict[str, dict[str, object]] = {}
    for _mid, (name, _txd, _dd) in sorted(ides.items()):
        p = models / f"{name}.dff"
        if p.is_file():
            stats[name] = model_stats(p, names)
    points = [tuple(float(v) for v in a.split(",")) for a in args.at] or [
        (0.0, 0.0),
        (550.0, 875.0),
    ]
    report: dict[str, object] = {"folder": str(folder)}
    size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
    report["folder_mb"] = round(size / 1e6, 1)
    own = sorted(ides)
    report["ids"] = {"count": len(own), "ranges": ranges(own)[:60], "max": max(own)}
    lods = [n for n in stats if n.lower().startswith("lod")]
    det = [n for n in stats if not n.lower().startswith("lod")]

    def dist(vals: list[int]) -> list[int]:
        if not vals:
            return [0, 0, 0]
        a = np.asarray(vals)
        return [int(np.median(a)), int(np.percentile(a, 90)), int(a.max())]

    report["models"] = {
        "detailed": len(det),
        "stand_ins": len(lods),
        "detailed_vertices_median_p90_max": dist([int(stats[n]["vertices"]) for n in det]),
        "stand_in_vertices_median_p90_max": dist([int(stats[n]["vertices"]) for n in lods]),
        "stand_in_triangles_median_p90_max": dist([int(stats[n]["triangles"]) for n in lods]),
        "stand_in_textured": sum(
            1 for n in lods if any(not k.startswith("untextured") for k in stats[n]["kinds"])
        ),
        "over_60000_vertices": sorted(
            (n, stats[n]["vertices"]) for n in stats if int(stats[n]["vertices"]) > 60000
        ),
        "largest": sorted(((stats[n]["vertices"], n) for n in stats), reverse=True)[:5],
        "stand_in_mb": round(sum(int(stats[n]["bytes"]) for n in lods) / 1e6, 1),
        "detailed_mb": round(sum(int(stats[n]["bytes"]) for n in det) / 1e6, 1),
    }
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for n in det:
        for k, (v, t) in stats[n]["kinds"].items():
            totals[k][0] += v
            totals[k][1] += t
    report["detailed_kinds_whole_map"] = dict(sorted(totals.items()))
    sets = {}
    for x, y in points:
        for mult in (1.0, 1.8):
            kinds: dict[str, list[int]] = defaultdict(lambda: [0, 0])
            mkinds: dict[str, list[int]] = defaultdict(lambda: [0, 0])
            n_det = n_lod = n_mat = 0
            mat_kinds: dict[str, int] = defaultdict(int)
            tex_kinds: dict[str, set[str]] = defaultdict(set)
            lod_v = lod_t = 0
            for mid, name, ix, iy, _iz, _lod, _f in insts:
                if name not in stats:
                    continue
                dd = ides[mid][2]
                d = math.hypot(ix - x, iy - y)
                is_lod = name.lower().startswith("lod")
                if is_lod:
                    if d <= dd and dd < 5000:
                        n_lod += 1
                        lod_v += int(stats[name]["vertices"])
                        lod_t += int(stats[name]["triangles"])
                    continue
                if d > dd * mult:
                    continue
                n_det += 1
                mk = {"sae_t": "ground", "sae_s": "street", "sae_f": "forest"}.get(
                    name[:5], "other"
                )
                n_mat += int(stats[name]["materials"])
                for tex in stats[name]["material_textures"]:
                    mat_kinds[_kind(tex, names)] += 1
                    tex_kinds[_kind(tex, names)].add(tex)
                mkinds[mk][0] += int(stats[name]["vertices"])
                mkinds[mk][1] += int(stats[name]["triangles"])
                for k, (v, t) in stats[name]["kinds"].items():
                    kinds[k][0] += v
                    kinds[k][1] += t
            tv = sum(v for v, _ in kinds.values())
            tt = sum(t for _, t in kinds.values())
            sets[f"{x:g},{y:g} x{mult:g}"] = {
                "detailed_models": n_det,
                "vertices": tv,
                "triangles": tt,
                "by_kind": {
                    k: [v, t, round(100.0 * t / max(tt, 1), 1)]
                    for k, (v, t) in sorted(kinds.items())
                },
                "by_model_kind": dict(sorted(mkinds.items())),
                "materials": n_mat,
                "materials_by_kind": dict(sorted(mat_kinds.items())),
                "distinct_textures": len(set().union(*tex_kinds.values())) if tex_kinds else 0,
                "distinct_textures_by_kind": {k: len(v) for k, v in sorted(tex_kinds.items())},
                "stand_ins_in_range": n_lod,
                "stand_in_vertices": lod_v,
                "stand_in_triangles": lod_t,
            }
    report["working_sets"] = sets
    for n in stats:
        stats[n]["materials_by_kind"] = dict(
            sorted(
                (k, sum(1 for t in stats[n]["material_textures"] if _kind(t, names) == k))
                for k in {_kind(t, names) for t in stats[n]["material_textures"]}
            )
        )
    if args.tile:
        report["tiles"] = {
            n: {k: v for k, v in stats[n].items() if k != "material_textures"}
            for n in stats
            if any(n.endswith(f"{t:03d}") or f"{t:03d}_" in n for t in args.tile)
        }
    text = json.dumps(report, indent=1)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
