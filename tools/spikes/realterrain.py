#!/usr/bin/env python3
"""Build the real-terrain test map (Lock Haven by default) and its shot list.

    python tools/dev.py py tools/spikes/realterrain.py [recipe.json] [options]
    bash tools/spikes/shoot.sh realterrain NAME [options]

A thin wrapper over the engine's map build (``saearth.build.pipeline``, the same code the
app's Build button runs): it parses the options into ``saearth.build.BuildOptions``,
runs the build into local/spikes/realterrain/ (never committed), copies the teleport
places, the script and the findings into the library map's build folder, and writes
the shot list for the unattended game runner from the layers the build returns. The
shot helpers stay here and in the other spike modules; they are test tooling.
"""

from __future__ import annotations

import argparse
import math
import os
import shutil
import sys
from pathlib import Path

import bridgeshots
import business
import groundcover
import looks
import mapextras
import numpy as np
import perfshots
import pickupglue
import railway
import roadshots
import services
from saearth.build.log import BuildLog
from saearth.build.options import RAIL_ABOVE_BED_M, BuildOptions
from saearth.build.pipeline import BuildInputs, publish_reports, run
from saearth.build.progress import Progress
from saearth.build.terrain import FIRST_ID, SPACING
from saearth.library import Recipe
from saearth.model import coords

ROOT = Path(__file__).resolve().parents[2]
NAME = "realterrain"
OUT = ROOT / "local" / "spikes" / NAME
SHOTS = ROOT / "local" / "spikes" / f"{NAME}.shots.txt"
DEFAULT_RECIPE = ROOT / "recipes" / "lock-haven-pa.json"
SPIKE_ARGS = ("recipe", "shots", "out")
"""Arguments of this script that are not build options."""


def river_shots(graph, graded, water, datum: float) -> list[str]:
    """A bank view along the river and a view from above a bridge over it: the longest
    bridge whose middle is over a water rectangle."""

    def over(x: float, y: float):
        return next((r for r in water.rects if r.x0 <= x <= r.x1 and r.y0 <= y <= r.y1), None)

    best = None
    for edge in graph.edges:
        profile = graded.profiles.get(edge.id)
        if not edge.bridge or profile is None or len(profile.xy) < 4:
            continue
        mid = profile.xy[len(profile.xy) // 2]
        if over(float(mid[0]), float(mid[1])) and (best is None or profile.length > best.length):
            best = profile
    if best is None:
        return []
    mx, my = (float(v) for v in best.xy[len(best.xy) // 2])
    mz = float(best.z[len(best.z) // 2]) - datum
    level = over(mx, my).level_m - datum
    dx, dy = (float(v) for v in best.xy[-1] - best.xy[0])
    norm = math.hypot(dx, dy)
    ux, uy = dx / norm, dy / norm
    # Along the river is across the bridge; take the side that stays over water.
    sides = ((-uy, ux), (uy, -ux))
    along = max(
        sides,
        key=lambda d: sum(over(mx + d[0] * s, my + d[1] * s) is not None for s in (200, 300, 400)),
    )
    bx, by = (float(v) for v in best.xy[0])
    bz = float(best.z[0]) - datum
    bank = f"river_bank {bx - ux * 15:.1f} {by - uy * 15:.1f} {bz + 2:.1f}"
    bank_look = f"{bx + along[0] * 500:.1f} {by + along[1] * 500:.1f} {level:.1f}"
    above = f"above_bridge {mx + along[0] * 80:.1f} {my + along[1] * 80:.1f} {mz + 45:.1f}"
    return [
        f"{bank} {bank_look}",
        f"{above} {mx:.1f} {my:.1f} {mz:.1f}",
        f"probe in_river {mx + along[0] * 120:.1f} {my + along[1] * 120:.1f} {level + 3:.1f}",
        # Diagnostic: stock has a lake at Z 40.6 here; with our water.dat it must be gone.
        "stock_lake -850 2100 120 -850 2500 40",
    ]


def building_shots_for(meshes, building_set, graph, graded, ground, datum: float) -> list[str]:
    """A street view down the best road through the densest tile (most buildings), an
    oblique view over that tile, and one over the largest campus outline in the data."""
    counts: dict[int, int] = {}
    for standing in meshes.standing:
        counts[standing.tile] = counts.get(standing.tile, 0) + 1
    dense = max(sorted(counts), key=lambda k: counts[k])
    box = coords.tile_bounds(dense)
    cx, cy = (box.min_x + box.max_x) / 2, (box.min_y + box.max_y) / 2
    shots = []
    rank = {
        "primary": 0,
        "secondary": 1,
        "tertiary": 2,
        "unclassified": 3,
        "residential": 4,
    }
    best = None
    if graph is not None and graded is not None:
        for edge in graph.edges:
            profile = graded.profiles.get(edge.id)
            if edge.highway not in rank or profile is None or edge.bridge:
                continue
            xy = profile.xy
            inside = np.nonzero(
                (xy[:, 0] >= box.min_x)
                & (xy[:, 0] <= box.max_x)
                & (xy[:, 1] >= box.min_y)
                & (xy[:, 1] <= box.max_y)
            )[0]
            if inside.size < 20 or inside[0] + 30 >= len(xy):
                continue
            key = (rank[edge.highway], -int(inside.size), edge.id)
            if best is None or key < best[0]:
                best = (key, profile, int(inside[0]))
    if best is not None:
        _, profile, here = best
        ahead = min(here + 40, len(profile.xy) - 1)
        x, y = (float(v) for v in profile.xy[here])
        ax, ay = (float(v) for v in profile.xy[ahead])
        z, az = float(profile.z[here]) - datum, float(profile.z[ahead]) - datum
        shots.append(f"main_street {x:.1f} {y:.1f} {z + 2:.1f} {ax:.1f} {ay:.1f} {az + 3:.1f}")
        shots.append(f"probe main_street {x:.1f} {y:.1f} {z + 4:.1f}")
    else:
        z = ground(cx, cy)
        shots.append(
            f"main_street {cx - 100:.1f} {cy:.1f} {z + 2:.1f} {cx + 100:.1f} {cy:.1f} {z + 3:.1f}"
        )
    z = ground(cx, cy)
    shots.append(
        f"town_oblique {cx - 180:.1f} {cy - 180:.1f} {z + 120:.1f} {cx:.1f} {cy:.1f} {z:.1f}"
    )

    def area(ring) -> float:
        x, y = ring[:, 0], ring[:, 1]
        return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))) / 2

    campuses = sorted(building_set.campuses, key=lambda c: (-sum(area(r) for r in c.rings), c.id))
    if campuses:
        ring = max(campuses[0].rings, key=area)
        ux, uy = (float(v) for v in ring.mean(axis=0))
        ux = min(max(ux, -coords.CORE_HALF_M + 300), coords.CORE_HALF_M - 300)
        uy = min(max(uy, -coords.CORE_HALF_M + 300), coords.CORE_HALF_M - 300)
        z = ground(ux, uy)
        shots.append(f"campus {ux:.1f} {uy - 280:.1f} {z + 150:.1f} {ux:.1f} {uy:.1f} {z:.1f}")
    return shots


SIGNAL_SHOT_REPEATS = 9
SIGNAL_SHOT_WAIT_MS = 4000  # game time between repeats; the light cycle is 32.8 s


def signal_shots(plan, graph, ground) -> list[str]:
    """The same view of the busiest signalised junction (by incident road width)
    repeated so the shots cover one light cycle and queued cars can be seen, plus one
    view each of two more junctions. Camera above a corner, between two approaches."""
    nodes = {n.id: n for n in graph.nodes}
    incident: dict[str, list] = {}
    for e in graph.edges:
        if e.for_vehicles:
            for end in {e.start, e.end}:
                incident.setdefault(end, []).append(e)

    def width(node_id: str) -> float:
        return sum(e.width_m for e in incident.get(node_id, ()))

    ranked = sorted(plan.signal_junctions, key=lambda n: (-width(n), n))
    shots = []
    for rank, node_id in enumerate(ranked[:3]):
        node = nodes[node_id]
        edges = sorted(incident.get(node_id, ()), key=lambda e: (-e.width_m, e.id))
        dirs = []
        for e in edges[:2]:
            pts = np.asarray(e.points if e.start == node_id else e.points[::-1])
            d = pts[min(3, len(pts) - 1)] - pts[0]
            dirs.append(d / (np.hypot(*d) or 1.0))
        corner = sum(dirs) if len(dirs) == 2 else dirs[0]
        corner = corner / (np.hypot(*corner) or 1.0)
        cx, cy = node.x + corner[0] * 28, node.y + corner[1] * 28
        cz, tz = ground(cx, cy) + 14, ground(node.x, node.y) + 1
        repeats = SIGNAL_SHOT_REPEATS if rank == 0 else 1
        for k in range(repeats):
            shots.append(
                f"signal{rank}_t{k} {cx:.1f} {cy:.1f} {cz:.1f} {node.x:.1f} {node.y:.1f} {tz:.1f}"
                + (f" {SIGNAL_SHOT_WAIT_MS}" if k else "")
            )
    return shots


def prop_shots(plan, features, graph, ground) -> list[str]:
    """Street level along the residential street with the most trees and lamps, a
    signalised junction, the edge of a wood from the nearest road, and a park or
    cemetery. Locations come from the placements."""
    shots = []
    by_source: dict[str, list] = {}
    for p in plan.placements:
        by_source.setdefault(p.source, []).append(p)
    if graph is not None:
        best = None
        for edge in graph.edges:
            if edge.highway != "residential" or edge.bridge or edge.length < 60:
                continue
            here = [p for p in by_source.get(edge.id, ()) if p.rule in ("lamps", "street_trees")]
            key = (len(here) / edge.length, edge.id)
            if {p.rule for p in here} == {"lamps", "street_trees"} and (
                best is None or key > best[0]
            ):
                best = (key, edge)
        if best is not None:
            pts = np.asarray(best[1].points)
            a, b = (
                pts[0] + (pts[-1] - pts[0]) * 0.15,
                pts[0] + (pts[-1] - pts[0]) * 0.85,
            )
            shots.append(
                f"props_street {a[0]:.1f} {a[1]:.1f} {ground(a[0], a[1]) + 1.8:.1f} "
                f"{b[0]:.1f} {b[1]:.1f} {ground(b[0], b[1]) + 2.5:.1f}"
            )
        nodes = {n.id: n for n in graph.nodes}
        lit = sorted(plan.signal_junctions, key=lambda n: (-len(by_source.get(n, ())), n))
        if lit:
            node = nodes[lit[0]]
            edges = [e for e in graph.edges if node.id in (e.start, e.end) and e.for_vehicles]
            edge = max(edges, key=lambda e: (e.length, e.id))
            pts = np.asarray(edge.points if edge.end == node.id else edge.points[::-1])
            d = pts[-1] - pts[0]
            d = d / (np.hypot(*d) or 1.0)
            cx, cy = node.x - d[0] * 35, node.y - d[1] * 35
            shots.append(
                f"props_junction {cx:.1f} {cy:.1f} {ground(cx, cy) + 4:.1f} "
                f"{node.x:.1f} {node.y:.1f} {ground(node.x, node.y) + 2:.1f}"
            )
            shots += signal_shots(plan, graph, ground)
    forest = [p for p in plan.placements if p.rule == "forest" and p.value >= 0.8]
    if forest:
        xy = np.array([(p.x, p.y) for p in forest])
        counts = [int((np.hypot(*(xy - xy[k]).T) < 50).sum()) for k in range(len(xy))]
        k = max(range(len(xy)), key=lambda i: (counts[i], forest[i].id))
        fx, fy = (float(v) for v in xy[k])
        eye = None
        if graph is not None:
            pts = np.array([pt for e in graph.edges if e.for_vehicles for pt in e.points])
            if pts.size:
                d = np.hypot(pts[:, 0] - fx, pts[:, 1] - fy)
                if d.min() < 200:
                    ex, ey = (float(v) for v in pts[int(np.argmin(d))])
                    away = np.array([ex - fx, ey - fy]) / max(float(d.min()), 1e-6)
                    eye = (ex + float(away[0]) * 15, ey + float(away[1]) * 15)
        if eye is None:
            eye = (fx - 60.0, fy - 60.0)
        shots.append(
            f"props_wood_edge {eye[0]:.1f} {eye[1]:.1f} {ground(*eye) + 2:.1f} "
            f"{fx:.1f} {fy:.1f} {ground(fx, fy) + 4:.1f}"
        )
    areas = {a.id: a for a in features.areas_of("park", "cemetery")}
    planted = [(len(by_source.get(a, ())), a) for a in sorted(areas) if by_source.get(a)]
    if planted:
        _, area_id = max(planted)
        spots = np.array([(p.x, p.y) for p in by_source[area_id]])
        cx, cy = (float(v) for v in spots.mean(axis=0))
        ex, ey = cx, cy - 45.0
        shots.append(
            f"props_{areas[area_id].kind} {ex:.1f} {ey:.1f} {ground(ex, ey) + 2:.1f} "
            f"{cx:.1f} {cy:.1f} {ground(cx, cy) + 2:.1f}"
        )
    return shots


SHOT_GROUPS = (
    "core",
    "signs",
    "biz",
    "bizcost",
    "biztest",
    "far",
    "roads",
    "drape",
    "water",
    "buildings",
    "props",
    "signals",
    "ground",
    "zones",
    "airfield",
    "parked",
    "restart",
    "looks",
    "rail",
    "raildrive",
    "facades",
    "respawn",
    "shops",
    "shoptour",
    "spray",
    "tiers",
    "quitcheck",
    "bridges",
    "bridgedrive",
    "pickups",
    "collect",
    "pickupback",
    "perf",
    "houses",
)
"""Shot list groups (``--shots``). ``core`` is a short overview; the rest are opt-in, so
a run stays inside the harness's time. ``restart`` starts a second new game;
``respawn`` kills and arrests the player near each restart point."""
DEFAULT_SHOTS = "core"


def style_views(plan, building_set, segs, ground) -> list[str]:
    """Views of extras that only a textured build has (so no before picture): a
    loading dock, a house with a porch close to its street, a parapet block from
    above. Picked from the styles, first by ID."""
    by_id = {b.id: b for b in building_set.buildings}
    out = []
    docks = sorted(k for k, s in plan.styles.items() if s.dock)
    if docks:
        b = by_id[docks[0]]
        out += looks._street_and_air("bld_dock", segs, *b.centroid, ground, back=35, air=50)
    porches = sorted(
        (s.setback_m, k) for k, s in plan.styles.items() if s.porch and s.setback_m is not None
    )
    if porches:
        b = by_id[porches[len(porches) // 2][1]]
        out += looks._street_and_air("bld_porch", segs, *b.centroid, ground, back=14, air=25)
    parapets = sorted(
        (-by_id[k].area_m2, k)
        for k, s in plan.styles.items()
        if s.parapet_m > 0 and s.front_kind == "shop"
    )
    if parapets:
        b = by_id[parapets[0][1]]
        out += looks._street_and_air("bld_parapet", segs, *b.centroid, ground, back=25, air=35)
    return out


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build the real-terrain spike folder.")
    parser.add_argument("recipe", nargs="?", type=Path, default=DEFAULT_RECIPE)
    parser.add_argument("--far-clip", type=float, default=3000.0)
    parser.add_argument("--ring-km", type=float, default=0.0, help="scenic ring reach, 0 for none")
    parser.add_argument("--roads", action="store_true", help="grade, draw and path the roads")
    parser.add_argument("--no-paths", action="store_true", help="with --roads: no traffic paths")
    parser.add_argument(
        "--mapped-widths",
        action="store_true",
        help="with --roads: draw mapped widths, not the game-lane minimum (8.2 m for 1 + 1)",
    )
    parser.add_argument(
        "--no-drape",
        action="store_true",
        help="with --roads: the earlier road surface (ground sunk under it, skirts everywhere)",
    )
    parser.add_argument(
        "--road-section",
        choices=("level", "follow"),
        default="level",
        help="with --roads: draped road cross-sections level on the smoothed profile with "
        "verges to the ground (default), or following the ground as before spike 19",
    )
    parser.add_argument(
        "--no-structures",
        action="store_true",
        help="with --roads: bare decks as before spike 21 (no parapets, piers, abutments, "
        "rail decks or guardrails)",
    )
    parser.add_argument(
        "--no-guardrails",
        action="store_true",
        help="with --roads: bridge structures without the roadside guardrails",
    )
    parser.add_argument(
        "--no-streetscape",
        action="store_true",
        help="no walks, steps, sidewalks, kerbs, door walks, downtown paving or mapped "
        "entrances (docs/spikes/23-streetscape-ground.md)",
    )
    parser.add_argument(
        "--kit",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="with --props: the lived-in kit (poles, bins, yard clutter, mapped small "
        "things, fences; docs/spikes/33-lived-in-kit.md)",
    )
    parser.add_argument(
        "--no-banks",
        action="store_true",
        help="no flood banks raised along mapped dykes (docs/spikes/23-streetscape-ground.md)",
    )
    parser.add_argument("--water", action="store_true", help="rivers and lakes with carved beds")
    parser.add_argument("--buildings", action="store_true", help="extruded building footprints")
    parser.add_argument(
        "--buildings-source",
        choices=("osm", "overture"),
        default="overture",
        help="with --buildings: footprints from OpenStreetMap (Overpass) or Overture",
    )
    parser.add_argument(
        "--facades",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="with --buildings: building classes from land use and the regional preset, "
        "facade and roof textures from the install, porches, chimneys, parapets, "
        "steeples, docks (default; --no-facades: vertex-colour boxes; "
        "docs/spikes/18-facades.md)",
    )
    parser.add_argument(
        "--standins",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="with --facades: stock models in place of extrusions where the preset lists "
        "one that fits (barns, small churches, fuel canopies; default)",
    )
    parser.add_argument(
        "--building-preset",
        default="",
        help="regional building preset in data/presets (with --facades); default: the map "
        "biome's preset (docs/spikes/65)",
    )
    parser.add_argument("--props", action="store_true", help="trees and street furniture")
    parser.add_argument(
        "--surfaces",
        action="store_true",
        help="collision surface ids from the ground cover",
    )
    parser.add_argument(
        "--tree-lods",
        action="store_true",
        help="with --props: trees drawn from far away",
    )
    parser.add_argument(
        "--stands",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="with --props and textures: mapped woods filled with trees built into the "
        "tiles, stock trees only along roads (default; docs/spikes/24-forest-stands.md)",
    )
    parser.add_argument(
        "--stand-spacing",
        type=float,
        default=None,
        help="mean tree spacing (preset by default)",
    )
    parser.add_argument(
        "--stand-cards",
        type=int,
        default=None,
        help="branch cards per tree (preset by default)",
    )
    parser.add_argument(
        "--round-crowns",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="with --tree-lods: broadleaf crowns (default; --no-round-crowns: pyramids)",
    )
    parser.add_argument(
        "--radar",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="radar and pause-map tiles drawn from our layers (default; --no-radar: stock)",
    )
    parser.add_argument(
        "--textures",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="ground and road textures from the user's install, draped car parks "
        "(default; --no-textures: vertex colour only; docs/spikes/16)",
    )
    parser.add_argument("--lod-distance", type=float, default=1500.0)
    parser.add_argument(
        "--lod-stride",
        type=int,
        default=2,
        help="stand-in terrain uses every Nth height sample (default 2: 25 m; 10: 125 m, "
        "the earlier stand-ins)",
    )
    parser.add_argument(
        "--lod-sink",
        type=float,
        default=0.5,
        help="stand-in terrain lowered by this (m; default 0.5, 0 for none)",
    )
    parser.add_argument(
        "--skirts",
        type=float,
        default=6.0,
        help="strips this deep under tile and stand-in edges against cracks (default 6 m, "
        "0 for none)",
    )
    parser.add_argument("--unlinked", action="store_true", help="stand-ins not linked as LODs")
    parser.add_argument(
        "--lod-col",
        action="store_true",
        help="give stand-ins a bounds-only collision entry",
    )
    parser.add_argument("--lod-far", action="store_true", help="--lod-count picks the farthest")
    parser.add_argument(
        "--lod-inset",
        type=float,
        default=0.0,
        help="keep stand-in bounds this far inside the box",
    )
    parser.add_argument("--lod-tiles", default="", help="explicit tile indices that get stand-ins")
    parser.add_argument("--tiles-per-ipl", type=int, default=144)
    parser.add_argument("--lod-count", type=int, default=0, help="0 means every tile")
    parser.add_argument("--no-lod", action="store_true", help="tiles only, no stand-ins")
    parser.add_argument("--tile-distance", type=float, default=299.0)
    parser.add_argument("--street-distance", type=float, default=120.0)
    parser.add_argument("--forest-distance", type=float, default=200.0)
    parser.add_argument("--forest-lod-distance", type=float, default=1500.0)
    parser.add_argument("--lod-look", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--flatten", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--building-atlas", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument(
        "--zones", action="store_true", help="zones, place names and population types"
    )
    parser.add_argument(
        "--parked",
        action="store_true",
        help="parked-vehicle generators (implies --airfield)",
    )
    parser.add_argument(
        "--service-restarts",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="hospital and police picks of the library map's service scan become the "
        "restart points (default; --no-service-restarts: the player start)",
    )
    parser.add_argument(
        "--shops",
        default="",
        help="door markers into stock interiors for the picks of these services "
        "(comma separated service ids, or all), with the interior watcher in the script "
        "that starts the user's stock shop scripts (docs/spikes/20-shop-doors.md); off "
        "by default",
    )
    parser.add_argument(
        "--shop-blips",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="with --shops/--garages: radar icons at the doors (default on)",
    )
    parser.add_argument(
        "--shop-globals",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="with --shops: set the stock globals of data/services/stock-doors.txt "
        "(every Ammu-Nation weapon tier); default from the recipe setting weapon_tiers "
        '("all", the default, or "stock"); --no-shop-globals keeps the stock tiers',
    )
    parser.add_argument(
        "--pickups",
        default="all",
        help="pickup kinds written into the game from the library map's pickup layer "
        "(docs/spikes/25-pickups-in-game.md): all (default), none, a list of kind ids "
        "(oyster,horseshoe,snapshot,spray_tag,stunt_jump,police_bribe,body_armour,parachute,"
        "weapon_melee,weapon_gift,weapon_pistol,...,vehicle_land,vehicle_air,vehicle_boat), "
        "or all,-<kind> to leave one out",
    )
    parser.add_argument(
        "--start-money",
        type=int,
        default=None,
        help="cash at a new game (default: the recipe setting start_money, else 500)",
    )
    parser.add_argument(
        "--garages",
        action="store_true",
        help="Pay 'n' Spray garage boxes in front of the pay_n_spray picks (off by default)",
    )
    parser.add_argument(
        "--safe-houses",
        action="store_true",
        help="buyable safe houses at the safe_house picks (docs/spikes/32; off by default)",
    )
    parser.add_argument(
        "--side-jobs",
        default="",
        help="stock side jobs lifted from the user's main.scm, comma separated "
        "(firefighter; docs/spikes/56; off by default)",
    )
    parser.add_argument(
        "--parked-ipl",
        action="store_true",
        help="with --parked: generators in a text IPL (first game after start only) "
        "instead of the script (every new game)",
    )
    parser.add_argument(
        "--airfield",
        action="store_true",
        help="runways, taxiways and aprons as flat ground",
    )
    parser.add_argument(
        "--rail",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="with --roads: the railway (track files, graded and drawn beds, level crossings "
        "with barriers, approach path nodes; default; --no-rail: none, and the stock track "
        "files load; docs/spikes/17-railway.md)",
    )
    parser.add_argument(
        "--rail-freight-only",
        action="store_true",
        help="with --rail: random trains are freight only (map setting read by the plugin; "
        "default: the stock mix with Brown Streak passenger sets)",
    )
    parser.add_argument(
        "--rail-boxcars",
        action="store_true",
        help="with --rail-freight-only: box cars mixed into the freight sets",
    )
    parser.add_argument(
        "--rail-max-speed",
        type=float,
        default=0.0,
        help="with --rail: cap on random train speed in m/s (map setting read by the plugin; "
        "default 0: stock speeds)",
    )
    parser.add_argument(
        "--rail-height",
        type=float,
        default=RAIL_ABOVE_BED_M,
        help="with --rail: track node height above the ballast top (m)",
    )
    parser.add_argument(
        "--streaming-mb",
        type=int,
        default=None,
        help="the plugin's streaming budget in MB (default: the recipe's "
        "streaming_memory_mb, else saearth.writers.mapsettings.DEFAULT_STREAMING_MB)",
    )
    parser.add_argument(
        "--no-long-stairs",
        action="store_true",
        help="no long stairs from doors high above the ground (docs/spikes/26)",
    )
    parser.add_argument(
        "--no-business",
        action="store_true",
        help="service picks keep their plain building: no business fronts, generated "
        "buildings or fuel canopies (docs/spikes/26)",
    )
    parser.add_argument(
        "--sign-test-names",
        action="store_true",
        help="spike test: the eight places nearest the downtown spot get made-up names in "
        "other scripts (Cyrillic, Arabic, Hebrew, Devanagari, Thai, Chinese, Greek)",
    )
    parser.add_argument(
        "--no-signs",
        action="store_true",
        help="no name signs from the map data (docs/spikes/26)",
    )
    parser.add_argument(
        "--no-far-land",
        dest="far_land",
        action="store_false",
        help="the old ring: a hole the size of the core, rims on chords (docs/spikes/31)",
    )
    parser.add_argument(
        "--no-far-forest",
        dest="far_forest",
        action="store_false",
        help="no inferred cover, canopy or far crowns in the ring (docs/spikes/31)",
    )
    parser.add_argument(
        "--no-ring-land-cover",
        dest="ring_land_cover",
        action="store_false",
        help="infer the ring's woods from the core instead of map data (docs/spikes/39)",
    )
    parser.add_argument(
        "--no-land-cover",
        dest="land_cover",
        action="store_false",
        help="no stand trees in unmapped woods from satellite land cover (docs/spikes/55)",
    )
    parser.add_argument(
        "--no-edge-thicket",
        dest="edge_thicket",
        action="store_false",
        help="no thicket of young trees inside the map edge in woods (docs/spikes/39)",
    )
    parser.add_argument(
        "--no-night-colours",
        dest="night_colours",
        action="store_false",
        help="no night vertex colours on generated models (docs/spikes/31)",
    )
    parser.add_argument(
        "--no-lights",
        dest="lights",
        action="store_false",
        help="no light effects on generated models (docs/spikes/31)",
    )
    parser.add_argument(
        "--no-plant-budget",
        dest="plant_budget",
        action="store_false",
        help="no thinning of grass surfaces to the plant slots (docs/spikes/31)",
    )
    parser.add_argument(
        "--no-procobj",
        dest="procobj",
        action="store_false",
        help="no procobj.dat of the map's own (docs/spikes/31)",
    )
    parser.add_argument(
        "--no-map-edge",
        dest="map_edge",
        action="store_false",
        help="no roadblocks, fences, edge wall or [edge] boundary (docs/spikes/34)",
    )
    parser.add_argument(
        "--no-water-exits",
        dest="water_exits",
        action="store_false",
        help="no beaches cut where a swimmer would be trapped (docs/spikes/34)",
    )
    parser.add_argument(
        "--no-shop-names",
        dest="shop_names",
        action="store_false",
        help="stock labels on generic businesses, not their own names (docs/spikes/35)",
    )
    parser.add_argument(
        "--no-matched-fronts",
        dest="matched_fronts",
        action="store_false",
        help="only picks get a business front (docs/spikes/35)",
    )
    parser.add_argument(
        "--no-sign-fronts",
        dest="sign_fronts",
        action="store_false",
        help="no sign front for buildings set back from their street (docs/spikes/35)",
    )
    parser.add_argument(
        "--no-road-signs",
        dest="road_signs",
        action="store_false",
        help="no stop, give way, one-way, dead end, railway or warning signs (docs/spikes/35)",
    )
    parser.add_argument(
        "--no-street-names",
        dest="street_names",
        action="store_false",
        help="no street name blades (docs/spikes/35)",
    )
    parser.add_argument(
        "--no-sign-text",
        dest="sign_text",
        action="store_false",
        help="no direction or exit signs with stock road-sign text (docs/spikes/35)",
    )
    parser.add_argument(
        "--no-knock-over-signs",
        dest="knock_over_signs",
        action="store_false",
        help="sign posts stay fixed instead of knocking over (docs/spikes/44)",
    )
    parser.add_argument(
        "--shots",
        default=DEFAULT_SHOTS,
        help="shot groups, comma separated, or all: " + ", ".join(SHOT_GROUPS),
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="output folder (default local/spikes/realterrain); the shot list goes beside it",
    )
    return parser.parse_args()


def main() -> int:
    global OUT, SHOTS
    args = parse_args()
    if args.out is not None:
        OUT = args.out.resolve()
        SHOTS = OUT.parent / f"{OUT.name}.shots.txt"
    wanted_shots = set(SHOT_GROUPS) if args.shots == "all" else set(args.shots.split(","))
    if wanted_shots - set(SHOT_GROUPS):
        sys.exit(f"unknown shot groups {sorted(wanted_shots - set(SHOT_GROUPS))}")
    known = set(BuildOptions.model_fields)
    opts = BuildOptions(
        **{k: v for k, v in vars(args).items() if k not in SPIKE_ARGS and k in known}
    )
    install = os.environ.get("SAEARTH_SA_INSTALL")
    library = os.environ.get("SAEARTH_LIBRARY")
    if not install or not library:
        sys.exit("SAEARTH_SA_INSTALL and SAEARTH_LIBRARY must be set.")
    recipe = Recipe.load(args.recipe)
    map_entry, map_edits = needslook_entry(library, recipe.name)
    inputs = BuildInputs(recipe, Path(library), Path(install), map_entry, map_edits)
    if OUT.exists():
        shutil.rmtree(OUT)
    result = run(
        opts,
        inputs,
        OUT,
        log=BuildLog(echo=print),
        progress=Progress(),
        source=f"tools/spikes/realterrain.py {recipe.name}",
    )
    publish_reports(OUT, map_entry)
    shot_note = write_shots(result.layers, result.places, wanted_shots)
    print(f"Wrote {OUT} and {SHOTS}")
    print(shot_note)
    return 0


def needslook_entry(library, recipe_name):
    from saearth.build.glue import needslook

    return needslook.map_entry_and_edits(library, recipe_name)


def write_shots(layers, places, wanted_shots) -> str:
    """The shot list for the unattended runner, from the layers of the build."""
    air_grade = layers["air_grade"]
    biz_plan = layers["biz_plan"]
    building_meshes = layers["building_meshes"]
    building_set = layers["building_set"]
    built = layers["built"]
    crowns = layers["crowns"]
    datum = layers["datum"]
    extent = layers["extent"]
    facade_plan = layers["facade_plan"]
    frame = layers["frame"]
    graded = layers["graded"]
    ground = layers["ground"]
    ground_bilinear = layers["ground_bilinear"]
    heights = layers["heights"]
    library = layers["library"]
    map_entry = layers["map_entry"]
    original = layers["original"]
    parking_plan = layers["parking_plan"]
    pickup_world = layers["pickup_world"]
    prop_features = layers["prop_features"]
    prop_plan = layers["prop_plan"]
    rail_build = layers["rail_build"]
    restarts = layers["restarts"]
    road_graph = layers["road_graph"]
    scape = layers["scape"]
    shop_doors = layers["shop_doors"]
    shop_garages = layers["shop_garages"]
    shop_inside = layers["shop_inside"]
    sign_plan = layers["sign_plan"]
    spray_placed = layers["spray_placed"]
    standin_plan = layers["standin_plan"]
    structures = layers["structures"]
    surface_grid = layers["surface_grid"]
    water = layers["water"]
    zone_plan = layers["zone_plan"]
    places = list(places)
    top = float(heights.max())
    steep = np.unravel_index(
        int(np.argmax(np.hypot(*np.gradient(heights, SPACING)))), heights.shape
    )
    steep_x = -coords.CORE_HALF_M + steep[1] * SPACING
    steep_y = -coords.CORE_HALF_M + steep[0] * SPACING
    eye = ground(0.0, 0.0) + 120.0
    road_shots: list[str] = []
    if road_graph is not None and graded is not None:
        # Street-level views along the three busiest-class roads nearest the centre.
        rank = {"primary": 0, "secondary": 1, "tertiary": 2, "residential": 3}
        candidates = sorted(
            (
                (
                    rank[edge.highway],
                    float(np.hypot(*graded.profiles[edge.id].xy.mean(axis=0))),
                    edge.id,
                )
                for edge in road_graph.edges
                if edge.highway in rank
                and edge.id in graded.profiles
                and not edge.bridge
                and len(graded.profiles[edge.id].xy) >= 40
            ),
        )
        for number, (_, _, edge_id) in enumerate(candidates[:3]):
            profile = graded.profiles[edge_id]
            here = len(profile.xy) // 4
            ahead = min(here + 40, len(profile.xy) - 1)
            x, y = (float(v) for v in profile.xy[here])
            ax, ay = (float(v) for v in profile.xy[ahead])
            z = float(profile.z[here]) - datum
            az = float(profile.z[ahead]) - datum
            road_shots.append(
                f"street{number} {x:.1f} {y:.1f} {z + 4:.1f} {ax:.1f} {ay:.1f} {az + 1:.1f}"
            )
            road_shots.append(
                f"above{number} {x:.1f} {y:.1f} {z + 60:.1f} {ax:.1f} {ay:.1f} {az:.1f}"
            )
            road_shots.append(f"probe onroad{number} {x:.1f} {y:.1f} {z + 4:.1f}")
    water_shots: list[str] = []
    if water is not None and road_graph is not None and graded is not None:
        water_shots = river_shots(road_graph, graded, water, datum)
    props_shots: list[str] = []
    if prop_plan is not None:
        props_shots = prop_shots(prop_plan, prop_features, road_graph, ground_bilinear)
    building_shots: list[str] = []
    if building_meshes is not None and building_meshes.standing:
        building_shots = building_shots_for(
            building_meshes, building_set, road_graph, graded, ground, datum
        )

    def grouped(group, lines):
        return [(group, line) for line in lines]

    signal_part = [s_ for s_ in props_shots if s_.startswith("signal")]
    props_part = [s_ for s_ in props_shots if not s_.startswith("signal")]
    ground_part = []
    if surface_grid is not None:
        ground_part += groundcover.surface_shots(surface_grid, SPACING, ground_bilinear, heights)
    if crowns is not None:
        ground_part += groundcover.woods_distance_shots(
            prop_features, SPACING, heights.shape, ground_bilinear
        )
    props_part = [s_ for s_ in props_part if s_ not in ground_part]
    town_views = [s_ for s_ in building_shots if s_.split()[0] in ("town_oblique", "main_street")]
    all_shots = [
        *grouped(
            "core",
            [
                f"from_south 0 -2900 {top + 250:.0f} 0 0 {ground(0, 0):.0f}",
                f"from_east 2900 0 {top + 250:.0f} 0 0 {ground(0, 0):.0f}",
                f"north 0 0 {eye:.0f} 0 2500 {eye - 60:.0f}",
                f"east 0 0 {eye:.0f} 2500 0 {eye - 60:.0f}",
                f"south 0 0 {eye:.0f} 0 -2500 {eye - 60:.0f}",
                f"west 0 0 {eye:.0f} -2500 0 {eye - 60:.0f}",
                f"probe centre 0 0 {ground(0, 0) + 6:.0f}",
                *town_views,
            ],
        ),
        *grouped(
            "far",
            [
                f"high_north 0 -1500 {top + 600:.0f} 0 6000 {top:.0f}",
                f"high_east -1500 0 {top + 600:.0f} 6000 0 {top:.0f}",
                f"high_south 0 1500 {top + 600:.0f} 0 -6000 {top:.0f}",
                f"high_west 1500 0 {top + 600:.0f} -6000 0 {top:.0f}",
            ],
        ),
        *grouped("roads", road_shots),
        *grouped(
            "drape",
            roadshots.drape_shots(
                road_graph,
                graded,
                original,
                SPACING,
                ground_bilinear,
                datum,
                building_set,
            )
            if road_graph is not None and graded is not None
            else (),
        ),
        *grouped("water", water_shots),
        *grouped("buildings", [s_ for s_ in building_shots if s_ not in town_views]),
        *grouped("props", props_part),
        *grouped("signals", signal_part),
        *grouped("ground", ground_part),
        *grouped(
            "ground",
            [f"probe steep {steep_x:.0f} {steep_y:.0f} {ground(steep_x, steep_y) + 6:.0f}"],
        ),
        *grouped(
            "zones",
            mapextras.zone_shots(zone_plan, ground_bilinear) if zone_plan is not None else (),
        ),
        *grouped(
            "airfield",
            mapextras.airfield_shots(air_grade, ground_bilinear) if air_grade is not None else (),
        ),
        *grouped(
            "parked",
            mapextras.parked_shots(parking_plan, ground_bilinear)
            if parking_plan is not None
            else (),
        ),
        *grouped(
            "restart",
            mapextras.parked_restart_shots(parking_plan, ground_bilinear)
            if parking_plan is not None
            else (),
        ),
    ]
    if restarts is not None:
        all_shots += grouped("respawn", services.restart_shots(restarts))
    if pickup_world is not None:
        all_shots += grouped("pickups", pickupglue.shots(pickup_world))
        all_shots += grouped("collect", pickupglue.collect_shots(pickup_world))
        all_shots += grouped("pickupback", pickupglue.collect_shots(pickup_world, wait_back=True))
    all_shots += grouped("shops", services.shop_shots(shop_doors, shop_garages, shop_inside))
    if shop_doors or shop_garages:
        all_shots += grouped("shops", ["hud 1", "pausemap shops_map reveal"])
    all_shots += grouped("shoptour", services.shop_tour_shots(shop_doors, shop_inside))
    all_shots += grouped("tiers", services.tier_shots(shop_doors, shop_inside))
    all_shots += grouped("quitcheck", services.quit_check_shots(shop_doors, shop_inside))
    all_shots += grouped("spray", services.spray_shots(shop_garages, spray_placed))
    # Safe houses (docs/spikes/32-weather-and-safe-houses.md).
    from saearth.build.glue import houses as housesglue

    all_shots += grouped("houses", housesglue.house_shots(layers.get("house_plan")))
    if wanted_shots & {"biz", "biztest", "all"} or "all" in wanted_shots:
        biz_places = business.load_places(library, frame, extent)
        biz_picks, _ = services.picks(map_entry)
        high = sorted(
            scape.high_doors if scape is not None else (),
            key=lambda h: (abs(h.drop_m - 3.0), h.building),
        )
        all_shots += grouped(
            "biz",
            business.biz_shots(
                biz_picks,
                biz_places,
                built,
                road_graph,
                ground_bilinear,
                [(h.building, h.x, h.y, h.nx, h.ny, h.drop_m) for h in high],
            ),
        )
    all_shots += grouped("signs", business.sign_shots(sign_plan, datum))
    all_shots += grouped("bizcost", business.cost_shots(FIRST_ID, coords.TILE_COUNT))
    if biz_plan is not None:
        special = {e.building for e in getattr(biz_plan, "exteriors", ())}
        special |= {g.building.id for g in biz_plan.generated}
        special |= {
            h.building
            for h in (scape.high_doors if scape is not None else ())
            if h.how in ("straight", "turned")
        }
        all_shots += grouped("biztest", business.door_tests(shop_doors, shop_inside, special))
    if scape is not None:
        all_shots += grouped(
            "biztest",
            business.stair_walk_shots(
                sorted(scape.high_doors, key=lambda h: (abs(h.drop_m - 3.0), h.building)),
                scape.stairs,
                ground_bilinear,
            ),
        )
    if rail_build is not None and rail_build.plan.route is not None:
        all_shots += grouped(
            "rail", railway.rail_shots(rail_build, graded, ground_bilinear, datum, top)
        )
        all_shots += grouped("raildrive", railway.drive_shots(rail_build, datum))
    bld_views = looks.building_views(
        building_set=building_set,
        road_graph=road_graph,
        prop_features=prop_features,
        ground=ground_bilinear,
        places=places,
    )
    if standin_plan is not None and road_graph is not None:
        segs = looks._road_segments(road_graph)
        for k, p in enumerate(standin_plan.placements[:3]):
            bld_views += looks._street_and_air(
                f"bld_standin{k}", segs, p.footprint[0], p.footprint[1], ground_bilinear
            )
    if facade_plan is not None and building_set is not None and road_graph is not None:
        bld_views += style_views(
            facade_plan, building_set, looks._road_segments(road_graph), ground_bilinear
        )
    bld_views += looks.town_sweep(places, FIRST_ID)
    # Building views: their own group, and part of "looks" (docs/spikes/18-facades.md).
    all_shots += grouped("facades", bld_views)
    if "looks" in wanted_shots:
        all_shots += grouped("looks", bld_views)
        all_shots += grouped(
            "looks",
            looks.looks_shots(
                heights=heights,
                spacing=SPACING,
                ground=ground_bilinear,
                road_graph=road_graph,
                graded=graded,
                prop_features=prop_features,
                surface_grid=surface_grid,
                places=places,
                air_grade=air_grade,
                water_shots=water_shots,
                first_id=FIRST_ID,
            ),
        )
    # Performance and distance before/after views (docs/spikes/27-performance-and-distance.md).
    all_shots += grouped("perf", perfshots.perf_shots(layers, places, FIRST_ID, coords.TILE_COUNT))
    # Bridges and motorways (docs/spikes/21-bridges-and-motorways.md).
    br_views, br_tests = bridgeshots.bridge_shots(
        road_graph, graded, water, rail_build, datum, ground_bilinear, structures
    )
    all_shots += grouped("bridges", br_views)
    all_shots += grouped("bridgedrive", br_tests)
    chosen = [line for group, line in all_shots if group in wanted_shots]
    header = (
        "# name x y z lookx looky lookz [wait_ms]   |   probe name x y z   |   commands; "
        f"groups {','.join(g for g in SHOT_GROUPS if g in wanted_shots)}"
    )
    SHOTS.write_text("\n".join([header, *chosen]) + "\n", encoding="ascii", newline="\n")
    counts = {}
    for group, _ in all_shots:
        counts[group] = counts.get(group, 0) + 1
    shot_note = f"shots: {len(chosen)} lines written; available by group {counts}"
    return shot_note


if __name__ == "__main__":
    raise SystemExit(main())
