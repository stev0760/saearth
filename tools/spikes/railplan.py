#!/usr/bin/env python3
"""Plan the railways of a recipe's map from cached data and report (no game needed).

    python tools/dev.py py tools/spikes/railplan.py [--recipe recipes/lock-haven-pa.json]
        [--out local/spikes/rail]

Reads the cached railway lines, roads and elevation (offline: nothing is fetched),
runs ``saearth.generate.rail.plan_rail`` and prints the numbers of
``docs/research/trains.md`` section 9. With ``--out`` it also writes the four track
files (as they would go into the mod folder's data/paths) and ``rail.json`` (route,
crossings, beds, findings) there. Heights are the elevation model, not the graded
ground: the build script passes its graded grid instead.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from saearth.fetch.dem import fetch_dem
from saearth.fetch.lines import fetch_lines
from saearth.fetch.roads import fetch_roads, roads_bbox
from saearth.generate import rail
from saearth.generate.gradesep import plan_grade_separations
from saearth.generate.heightgrid import grid_bbox, sample_heights
from saearth.generate.roads import (
    clean_graph,
    ground_shallow_bridges,
    widen_for_game_lanes,
)
from saearth.library.recipe import Recipe
from saearth.model import coords
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import build_graph
from saearth.writers import tracks as trk

F64 = NDArray[np.float64]
SPACING = 12.5
HALF = 4100.0


def offline(url: str, path: Path) -> None:
    raise OSError(f"offline: {url} is not cached")


def bilinear(grid: NDArray[np.float32], origin: float, spacing: float) -> Callable[[F64, F64], F64]:
    n = grid.shape[0]

    def f(x: F64, y: F64) -> F64:
        fx = np.clip((x - origin) / spacing, 0, n - 1.000001)
        fy = np.clip((y - origin) / spacing, 0, n - 1.000001)
        i, j = np.floor(fx).astype(int), np.floor(fy).astype(int)
        tx, ty = fx - i, fy - j
        g = grid.astype(np.float64)
        out: F64 = (
            g[j, i] * (1 - tx) * (1 - ty)
            + g[j, i + 1] * tx * (1 - ty)
            + g[j + 1, i] * (1 - tx) * ty
            + g[j + 1, i + 1] * tx * ty
        )
        return out

    return f


def stadium(cx: float, cy: float, straight: float = 800.0, radius: float = 30.0):
    """A closed loop: two straights along x, ``2 * radius`` apart, joined by half
    circles. Points about 12 m apart (5 m on the ends)."""
    pts = []
    h = straight / 2
    n = int(straight // 12)
    for k in range(n + 1):
        pts.append((cx - h + straight * k / n, cy - radius))
    for k in range(1, 19):
        a = -math.pi / 2 + math.pi * k / 19
        pts.append((cx + h + radius * math.cos(a), cy + radius * math.sin(a)))
    for k in range(n + 1):
        pts.append((cx + h - straight * k / n, cy + radius))
    for k in range(1, 19):
        a = math.pi / 2 + math.pi * k / 19
        pts.append((cx - h + radius * math.cos(a), cy + radius * math.sin(a)))
    return pts


def ell(x0: float, y0: float, leg: float = 600.0):
    """An open L: east ``leg`` m, then north ``leg`` m, points 12 m apart."""
    n = int(leg // 12)
    pts = [(x0 + leg * k / n, y0) for k in range(n + 1)]
    pts += [(x0 + leg, y0 + leg * k / n) for k in range(1, n + 1)]
    return pts


def flattest(ground, shape, half: float):
    """The shape's offset on a 100 m grid inside the box with the least height range."""
    best = None
    for gx in range(-int(half) + 600, int(half) - 600 + 1, 100):
        for gy in range(-int(half) + 700, int(half) - 700 + 1, 100):
            pts = np.asarray(shape(float(gx), float(gy)))
            z = ground(pts[:, 0].copy(), pts[:, 1].copy())
            key = (float(z.max() - z.min()), gx, gy)
            if best is None or key < best:
                best = key
    return best


def write_test_files(out: Path, ground, datum: float) -> None:
    """Track files for in-game tests 1 and 2 (docs/research/trains.md section 10):
    ``loop/``: a closed stadium loop, six flags on its south straight; ``open/``: an
    open L. Nodes follow the ground + 0.5 m. Each folder holds all four files."""
    half = coords.CORE_HALF_M
    for name, shape, flags_on in (
        ("loop", lambda x, y: stadium(x, y), range(6, 72, 12)),
        ("open", lambda x, y: ell(x, y), range(4, 40, 6)),
    ):
        rng, gx, gy = flattest(ground, shape, half)
        pts = shape(float(gx), float(gy))
        z = ground(np.asarray([p[0] for p in pts]), np.asarray([p[1] for p in pts]))
        nodes = tuple(
            trk.node(x, y, float(h) - datum + 0.5, 1 if k in flags_on else 0)
            for k, ((x, y), h) in enumerate(zip(pts, z, strict=True))
        )
        files = {
            n: trk.placeholder_loop(c)
            for n, c in zip(
                trk.FILE_NAMES,
                ((0, 0), (-4040.0, 4000.0), (4000.0, -4040.0), (-4040.0, -4040.0)),
                strict=True,
            )
        }
        files["tracks.dat"] = trk.TrackFile(nodes)
        for fname, tf in files.items():
            trk.write_tracks(out / name / fname, tf, track_id=trk.FILE_NAMES.index(fname))
        first = nodes[0]
        print(
            f"test {name}: {len(nodes)} nodes, start ({first.x}, {first.y}, {first.z}), "
            f"ground range {rng:.2f} m, 6 flags; written to {out / name}"
        )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--recipe", default="recipes/lock-haven-pa.json")
    ap.add_argument("--out", default="")
    ap.add_argument("--test-files", default="", help="write the in-game test tracks here")
    ap.add_argument(
        "--datum", type=float, default=0.0, help="subtracted from heights (the build's datum)"
    )
    args = ap.parse_args()
    library = os.environ.get("SAEARTH_LIBRARY")
    if not library:
        sys.exit("SAEARTH_LIBRARY must be set.")
    cache = Path(library) / "cache"
    recipe = Recipe.load(Path(args.recipe))
    frame = LocalFrame(*recipe.center)
    core = (-coords.CORE_HALF_M, coords.CORE_HALF_M)
    wide = (-HALF, HALF)
    dem = fetch_dem(cache, *grid_bbox(frame, wide), download=offline)
    heights = sample_heights(frame, dem, wide, SPACING)
    ground = bilinear(heights, -HALF, SPACING)
    if args.test_files:
        write_test_files(Path(args.test_files), ground, args.datum)
        return 0

    raw_lines = fetch_lines(cache, *roads_bbox(frame, core), offline=True).raw
    ways = rail.rail_ways_from_raw(
        ((w.feature_id, w.node_refs, w.tag_map()) for w in raw_lines.ways),
        raw_lines.nodes,
        frame,
    )
    raw_roads = fetch_roads(cache, *roads_bbox(frame, core)).raw
    graph = clean_graph(build_graph(raw_roads, frame, core).graph).graph
    graph, _ = widen_for_game_lanes(graph)
    core_heights = sample_heights(frame, dem, core, SPACING)
    from saearth.generate.crossings import lines_from_raw

    under = lines_from_raw(
        ((w.feature_id, w.node_refs, w.tag_map()) for w in raw_lines.ways),
        raw_lines.nodes,
        frame,
    )
    graph, _ = ground_shallow_bridges(
        graph,
        core_heights,
        SPACING,
        (-coords.CORE_HALF_M, -coords.CORE_HALF_M),
        under=under,
    )
    graph, _ = plan_grade_separations(graph, tuple(u for u in under if u.kind == "rail"))

    plan = rail.plan_rail(ways, ground, roads=graph)
    st = plan.stats
    r = plan.route
    print(f"rail ways {st['ways']}, graph edges {st['edges']} {st['edges_by_class']}")
    print(f"length by class (m): {st['length_by_class_m']}")
    print(f"inside the core (m): {st['core_length_by_class_m']}")
    print(f"continuous through lines touching the core: {st['through_lines']}")
    for ln in plan.lines[:6]:
        names = sorted(
            {e.name for e in plan.graph.edges if e.id in {i for i, _ in ln.edges} and e.name}
        )
        print(
            f"  {ln.id}: {ln.cls}, {ln.length_m:.0f} m, {ln.core_length_m:.0f} m in core, "
            f"{len(ln.edges)} edges, closed={ln.closed}, names {names}"
        )
    if r is not None:
        print(
            f"route {r.id} ({r.mode}): one way {r.length_m:.0f} m, "
            f"in core {r.core_length_m:.0f} m, loop {r.loop_length_m:.0f} m "
            f"(limit {trk.MAX_LOOP_M:.0f})"
        )
        print(f"  enters the map at {r.enters}, leaves at {r.leaves}, run-outs {r.run_out_m}")
        for k in (
            "nodes_one_way",
            "nodes_in_file",
            "file_bytes",
            "spacing_median_m",
            "spacing_min_m",
            "spacing_max_m",
            "turn_max_deg",
            "derail_risk_nodes",
            "min_radius_before_m",
            "min_radius_after_m",
            "max_shift_m",
            "grade_before",
            "grade_after",
            "grade_clamped_m",
        ):
            v = st[k]
            print(f"  {k}: {round(v, 4) if isinstance(v, float) else v}")
        c = np.asarray(r.centre)
        inside = (np.abs(c[:, 0]) <= coords.CORE_HALF_M) & (np.abs(c[:, 1]) <= coords.CORE_HALF_M)
        bed = c[:, 2] - 0.2
        dz = bed - (ground(c[:, 0].copy(), c[:, 1].copy()) + 0.3)
        print(
            "  ballast top minus (ground + 0.3 m) in the core: "
            f"min {dz[inside].min():.2f}, max {dz[inside].max():.2f}, "
            f"|dz| > 1 m over {2.0 * np.sum(np.abs(dz[inside]) > 1.0):.0f} m"
        )
        flagged = [(i, n.x, n.y) for i, n in enumerate(r.nodes) if n.flag]
        print(f"  station flags at nodes {flagged}")
    print(
        f"level crossings {st['level_crossings']} (vehicle {st['level_crossings_vehicle']}, "
        f"vehicle on the route {st['level_crossings_vehicle_on_route']}, "
        f"on the route {st['level_crossings_on_route']}), "
        f"grade-separated {st['separated_crossings']}"
    )
    for c in plan.crossings:
        print(
            f"  {c.road_edge} {c.road_highway} {list(c.road_names)} x {c.rail_edge} "
            f"({c.tracks} track(s)) at ({c.x:.0f}, {c.y:.0f}) angle {c.angle_deg:.0f}, "
            f"route {c.on_route}, barriers {len(c.barriers)}"
        )
    print(f"bridges {st['bridges']}, tunnels {st['tunnels']}")
    print(f"beds {len(plan.beds)}; findings {len(plan.findings)}:")
    for f in plan.findings:
        print(
            f"  {f.severity} {f.kind} {f.position and tuple(round(v) for v in f.position)}: "
            f"{f.statement}"
        )
    if args.out:
        out = Path(args.out)
        for name, tf in plan.track_files.items():
            trk.write_tracks(out / name, tf, track_id=trk.FILE_NAMES.index(name))
        doc = {
            "stats": {k: v for k, v in st.items() if not isinstance(v, float) or math.isfinite(v)},
            "route": None
            if r is None
            else {
                "id": r.id,
                "mode": r.mode,
                "centre": [list(p) for p in r.centre[::5]],
            },
            "crossings": [
                c.__dict__ | {"barriers": [b.__dict__ for b in c.barriers]} for c in plan.crossings
            ],
            "beds": [
                {"id": b.id, "width_m": b.width_m, "cls": b.cls, "n": len(b.points)}
                for b in plan.beds
            ],
            "findings": [f.to_json() for f in plan.findings],
        }
        (out / "rail.json").write_text(json.dumps(doc, indent=1, default=str), encoding="utf-8")
        print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
