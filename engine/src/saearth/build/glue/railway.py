"""The railway for the real-terrain spike (``realterrain.py --rail``).

Glue between the spike and the engine modules that do the work:

- ``saearth.fetch.lines`` and ``saearth.fetch.stations``: railway lines and station
  points (cached; a failed station fetch is not fatal);
- ``saearth.generate.rail.plan_rail``: route, the four track files, level crossings
  with their barrier placements, separated crossings, bed centre lines, findings;
- ``saearth.generate.railbed``: the ground graded to the beds, the drawn bed, keep-out
  strips, road pins and approach path nodes at level crossings;
- ``saearth.writers.tracks`` and ``saearth.writers.mapsettings``: the files.

Heights: the plan is made in metres above sea level (the grids the spike grades), on
the core grid inside the map and the elevation model outside (the run-outs reach
4090 m); track nodes and drawn beds are shifted to game z by the build's datum when
written. See ``docs/spikes/17-railway.md``. Throwaway spike code.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from saearth.build import cached
from saearth.build.log import note as log_note
from saearth.fetch.lines import LineFetchError
from saearth.fetch.mapdata import WIDE_ELEVATION_HALF_M
from saearth.fetch.stations import StationFetchError
from saearth.generate import rail as grail
from saearth.generate import railbed
from saearth.generate.analysis import make
from saearth.generate.heightgrid import sample_heights
from saearth.generate.roads import terrain_height
from saearth.model import coords
from saearth.writers import mapsettings
from saearth.writers import tracks as trk
from saearth.writers.ipl import IplInst, quaternion_from_heading

WIDE_HALF_M = WIDE_ELEVATION_HALF_M  # the elevation source covers this far
"""The plan's ground reaches this far (the track coordinate limit is 4096 m)."""
CONFORM_PASSES = 3
BARRIER_IDS = {"traincross1": 1373, "traincross2": 1374}
"""Stock ids in generic/dynamic2.ide (kept by the slim base archive)."""


@dataclass
class RailBuild:
    plan: grail.RailPlan
    orphans: tuple = ()
    note: str = ""
    stations: tuple = ()
    pins: list = field(default_factory=list)
    keep: tuple = ()
    """Keep-out edges (beds plus a margin) for props, buildings and the like."""
    rail_above_bed_m: float = 0.2
    beds: list = field(default_factory=list)
    """The plan's beds with those off the route put on the ground (``conform_beds``)."""
    buildings_on_bed: tuple = ()
    no_deck: frozenset = frozenset()
    """Bridge beds over a road left short of headroom: no deck or parapets is built for
    them (``railbed.Underpass.bed``)."""
    """``buildings.find_overlaps`` against the keep-out strips (for the findings)."""


def _bilinear(grid: np.ndarray, origin: float, spacing: float):
    g = np.asarray(grid, dtype=np.float64)
    n = g.shape[0]

    def f(x, y):
        fx = np.clip((np.asarray(x) - origin) / spacing, 0, n - 1.000001)
        fy = np.clip((np.asarray(y) - origin) / spacing, 0, n - 1.000001)
        i, j = np.floor(fx).astype(int), np.floor(fy).astype(int)
        tx, ty = fx - i, fy - j
        return (
            g[j, i] * (1 - tx) * (1 - ty)
            + g[j, i + 1] * tx * (1 - ty)
            + g[j + 1, i] * (1 - tx) * ty
            + g[j + 1, i + 1] * tx * ty
        )

    return f


def ground_function(frame, library: str, core: np.ndarray, spacing: float):
    """Ground for the plan: the core grid (metres, as graded so far) inside the map,
    the elevation model out to ``WIDE_HALF_M`` outside it."""
    wide_extent = (-WIDE_HALF_M, WIDE_HALF_M)
    dem = cached.elevation(Path(library) / "cache", frame, wide_extent)
    wide = _bilinear(sample_heights(frame, dem, wide_extent, spacing), -WIDE_HALF_M, spacing)
    half = coords.CORE_HALF_M
    origin = (-half, -half)

    def ground(x, y):
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        out = np.asarray(wide(x, y), dtype=np.float64).copy()
        inside = (np.abs(x) <= half) & (np.abs(y) <= half)
        if inside.any():
            out[inside] = terrain_height(core, spacing, origin, x[inside], y[inside])
        return out

    return ground


def plan(
    frame,
    extent,
    library: str,
    core: np.ndarray,
    spacing: float,
    road_graph,
    edits,
    rail_above_bed_m: float,
) -> RailBuild | None:
    cache = Path(library) / "cache"
    try:
        raw = cached.rail_lines(cache, frame, extent).raw
    except LineFetchError as exc:
        log_note(f"rail: no railways ({exc})")
        return None
    ways = grail.rail_ways_from_raw(
        ((w.feature_id, w.node_refs, w.tag_map()) for w in raw.ways), raw.nodes, frame
    )
    rail_edits, orphans = grail.rail_edits(ways, edits)
    station_note = ""
    stations: tuple = ()
    try:
        found = cached.rail_stations(cache, frame, extent).stations
        stations = grail.station_points(
            ((s.feature_id, s.lat, s.lon, s.kind, s.tag_map().get("name")) for s in found),
            frame,
        )
        station_note = f"{len(stations)} stations or halts mapped"
    except StationFetchError as exc:
        station_note = f"stations not loaded ({exc})"
    ground = ground_function(frame, library, core, spacing)
    options = grail.RailOptions(play_half_m=coords.CORE_HALF_M, rail_above_bed_m=rail_above_bed_m)
    p = grail.plan_rail(
        ways, ground, roads=road_graph, stations=stations, edits=rail_edits, options=options
    )
    # Beds off the route follow the ground beside the route once its bed is in.
    origin = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
    route_beds = [b for b in p.beds if b.on_route]
    first = railbed.grade_beds(core, spacing, origin, route_beds, portals=p.portals).heights
    beds = railbed.conform_beds(p.beds, first, spacing, origin)
    for _ in range(CONFORM_PASSES):
        # Again on the ground graded with every bed, so neighbouring yard tracks settle
        # on one surface instead of each on its own smoothed raw ground.
        graded_all = railbed.grade_beds(core, spacing, origin, beds, portals=p.portals).heights
        beds = railbed.conform_beds(beds, graded_all, spacing, origin)
    p = dataclasses.replace(p, portals=railbed.portals_on_beds(p.portals, beds))
    pins = railbed.crossing_pins(p.crossings, beds, rail_above_bed_m=rail_above_bed_m)
    # Roads under rail bridges with too little room: lowered under the deck.
    unders = railbed.underpasses(p.separated, {e.id: e for e in road_graph.edges}, beds, ground)
    pins = sorted(
        [*pins, *(u.pin for u in unders if u.pin is not None)], key=lambda q: (q.edge, q.x, q.y)
    )
    low = [u for u in unders if u.pin is None]
    if unders:
        extra = [
            make(
                "rail_bridge_low" if u.pin is None else "rail_underpass_cut",
                "medium" if u.pin is None else "low",
                (u.x, u.y),
                [u.edge, u.rail_edge],
                (
                    f"Road {u.edge} passes under the rail bridge {u.rail_edge} with "
                    f"{u.bed_z - railbed.UNDERPASS_DECK_M - u.ground_z:.1f} m of headroom on "
                    f"the ground; it would have to be lowered {_lowering(u):.1f} m (more than "
                    f"{railbed.UNDERPASS_MAX_CUT_M:.0f} m), so it is left short of headroom "
                    "and the rail bridge gets no deck or parapets (the rails are drawn at "
                    "grade across the road)."
                )
                if u.pin is None
                else (
                    f"Road {u.edge} is lowered {u.ground_z - u.pin.z:.1f} m into a cutting to pass "
                    f"under the rail bridge {u.rail_edge} with "
                    f"{railbed.UNDERPASS_HEADROOM_M:.1f} m of headroom. Check the ramps."
                ),
                (),
                {"bed_z": round(u.bed_z, 2), "ground_z": round(u.ground_z, 2)},
            )
            for u in unders
        ]
        p = dataclasses.replace(p, findings=(*p.findings, *extra))
    st = p.stats
    r = p.route
    note = (
        f"rail: {st['ways']} ways, {st['edges']} edges, {len(p.beds)} beds; {station_note}; "
        + (
            f"route {r.mode} {r.length_m:.0f} m one way ({r.core_length_m:.0f} m in the map), "
            f"loop {r.loop_length_m:.0f} m, {len(r.nodes)} nodes, stations {list(r.stations)}; "
            if r is not None
            else "no route; "
        )
        + f"level crossings {st['level_crossings']} (vehicle on the route "
        f"{st['level_crossings_vehicle_on_route']}), separated {st['separated_crossings']}; "
        f"{len(pins)} road pins; {len(p.findings)} findings; "
        f"tunnels kept under their hill {len(st['tunnels_held'])} of {len(st['tunnels'])} "
        f"({len(p.portals)} portals), "
        f"track pieces not drawn {st['fragments_not_drawn']}; roads under rail bridges "
        f"lowered {len(unders) - len(low)}, left short {len(low)}"
    )
    return RailBuild(
        plan=p,
        orphans=tuple(orphans),
        note=note,
        stations=stations,
        pins=[(q.edge, q.x, q.y, q.z, q.flat_m) for q in pins],
        keep=railbed.keep_out_edges(beds),
        beds=beds,
        rail_above_bed_m=rail_above_bed_m,
        no_deck=frozenset(u.bed for u in unders if u.pin is None and u.bed),
    )


def _lowering(u: railbed.Underpass) -> float:
    """How far the road would have to go down to pass under the deck with headroom."""
    return u.ground_z - (u.bed_z - railbed.UNDERPASS_DECK_M - railbed.UNDERPASS_HEADROOM_M)


def grade(heights: np.ndarray, rb: RailBuild, spacing: float) -> tuple[np.ndarray, str]:
    origin = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
    g = railbed.grade_beds(heights, spacing, origin, rb.beds, portals=rb.plan.portals)
    return g.heights, (
        f"{g.changed_nodes} nodes moved, up to +{g.max_raise_m:.2f} / -{g.max_cut_m:.2f} m"
    )


def settle(heights: np.ndarray, rb: RailBuild, spacing: float) -> tuple[np.ndarray, str]:
    """The terrain lowered wherever it would rise above a bed (after all grading)."""
    origin = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
    out = railbed.settle_under_beds(heights, spacing, origin, rb.beds, portals=rb.plan.portals)
    drop = np.asarray(heights, dtype=np.float64) - out
    return out, f"settled under beds: {int((drop > 1e-6).sum())} nodes, up to {drop.max():.2f} m"


def game_beds(rb: RailBuild, datum: float) -> list[grail.BedLine]:
    return [
        dataclasses.replace(b, points=tuple((x, y, z - datum) for x, y, z in b.points))
        for b in rb.beds
    ]


def fit_note(heights: np.ndarray, rb: RailBuild, datum: float, spacing: float) -> str:
    origin = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
    f = railbed.bed_fit(heights, spacing, origin, game_beds(rb, datum))
    return (
        f"bed fit (ballast top minus final ground, {f.samples} samples): "
        f"{f.min_m:+.2f} .. {f.max_m:+.2f} m, off by more than 5 cm over {f.over_5cm_m:.0f} m"
    )


def separation_note(
    rb: RailBuild, graded, heights: np.ndarray, datum: float, spacing: float
) -> str:
    """Road decks over the railway: the slab bottom above the rail top, and railways
    over roads (not drawn as bridges)."""
    if graded is None:
        return ""
    parts = []
    from saearth.generate._roadmesh import DECK_DEPTH_M

    lift = rb.rail_above_bed_m
    for road_id, rail_id, above in rb.plan.separated:
        prof = graded.profiles.get(road_id)
        cands = [b for b in rb.beds if rail_id in b.edges and len(b.points) >= 2]
        if prof is None or not cands:
            continue
        # The bed piece nearest the road (the route is several pieces: bridges, tunnels).
        best = None
        for bed in cands:
            q = np.asarray(bed.points)
            dq = np.hypot(prof.xy[:, None, 0] - q[None, :, 0], prof.xy[:, None, 1] - q[None, :, 1])
            ij = np.unravel_index(int(np.argmin(dq)), dq.shape)
            if best is None or dq[ij] < best[0]:
                best = (float(dq[ij]), q, ij)
        if best is None or best[0] > 15.0:
            continue
        _, p, (i, j) = best
        road_z = float(prof.z[i])
        rail_top = float(p[j, 2]) + float(lift)
        if above == "road":
            parts.append(f"{road_id} over {rail_id}: {road_z - DECK_DEPTH_M - rail_top:.2f} m")
        else:
            parts.append(f"{rail_id} over {road_id}: rail {rail_top - road_z:+.2f} m")
    return "rail separations (slab bottom to rail top): " + ("; ".join(parts) or "none")


def write_files(out: Path, rb: RailBuild, datum: float, settings: mapsettings.MapSettings) -> str:
    folder = out / trk.MOD_DIR
    for name, tf in rb.plan.track_files.items():
        track_id = trk.FILE_NAMES.index(name)
        shifted = trk.shifted(tf, -datum) if track_id == 0 and rb.plan.route is not None else tf
        trk.write_tracks(folder / name, shifted, track_id=track_id)
    mapsettings.write_settings(out / mapsettings.FILE_NAME, settings)
    return (
        f"track files in {trk.MOD_DIR.as_posix()} ({', '.join(trk.FILE_NAMES)}); "
        f"{mapsettings.FILE_NAME}: freight_only={settings.trains.freight_only}, "
        f"max_speed_mps={settings.trains.max_speed_mps:g}"
    )


def barrier_insts(rb: RailBuild, ground, datum: float) -> list[IplInst]:
    """The stock barrier pairs at vehicle crossings on the train route, standing on the
    road height at the crossing."""
    out = []
    for c in rb.plan.crossings:
        if not c.on_route or c.road_mode == "pedestrian":
            continue
        road_z = float(ground(c.x, c.y))
        for b in c.barriers:
            out.append(
                IplInst(
                    BARRIER_IDS[b.model],
                    b.model,
                    0,
                    b.x,
                    b.y,
                    road_z + b.z_above_road_m,
                    *quaternion_from_heading(b.heading_deg),
                )
            )
    return out


def approach_cuts(rb: RailBuild, road_graph, graded) -> tuple[dict[str, list[float]], list[str]]:
    """Path node cuts per road edge at vehicle crossings on the route (stations along
    the graded profile), and the problems found."""
    cuts: dict[str, list[float]] = {}
    problems: list[str] = []
    edges = {e.id: e for e in road_graph.edges}
    for c in rb.plan.crossings:
        if not c.on_route or c.road_mode == "pedestrian" or not c.barriers:
            continue
        for eid in c.road_edges or (c.road_edge,):
            prof = graded.profiles.get(eid)
            if prof is None or eid not in edges:
                continue
            a = railbed.approach_cuts(c, eid, prof.xy)
            # Profile stations and polyline stations agree (the profile is the densified
            # polyline); cuts are distances from the profile's first point.
            cuts.setdefault(eid, []).extend(a.cuts)
            problems += [f"{c.id} {eid}: {p}" for p in a.problems]
    return {k: sorted(v) for k, v in cuts.items()}, problems


def radar_lines(rb: RailBuild):
    from saearth.generate.radar import RailLine

    return [
        RailLine(np.asarray(b.points)[:, :2], b.cls in grail.THROUGH_CLASSES)
        for b in rb.beds
        if len(b.points) >= 2 and b.cls != "disused"
    ]


def route_point(rb: RailBuild, x: float, y: float) -> tuple[float, float, float, float, float]:
    """The route centre point nearest (x, y) inside the map: (x, y, z, dx, dy) with the
    direction of travel; z in plan metres."""
    c = np.asarray(rb.plan.route.centre)
    half = coords.CORE_HALF_M - 50
    inside = (np.abs(c[:, 0]) < half) & (np.abs(c[:, 1]) < half)
    d = np.hypot(c[:, 0] - x, c[:, 1] - y)
    d[~inside] = np.inf
    k = int(np.argmin(d))
    k2 = min(k + 5, len(c) - 1)
    k1 = max(k2 - 10, 0)
    dx, dy = c[k2, 0] - c[k1, 0], c[k2, 1] - c[k1, 1]
    n = math.hypot(dx, dy) or 1.0
    return float(c[k, 0]), float(c[k, 1]), float(c[k, 2]), dx / n, dy / n


def yard_centre(rb: RailBuild) -> tuple[float, float] | None:
    pts = [np.asarray(b.points)[:, :2] for b in rb.beds if b.cls == "yard"]
    if not pts:
        return None
    allp = np.concatenate(pts)
    inside = (np.abs(allp[:, 0]) < coords.CORE_HALF_M) & (np.abs(allp[:, 1]) < coords.CORE_HALF_M)
    if not inside.any():
        return None
    x, y = allp[inside].mean(axis=0)
    return float(x), float(y)


def crossing_list(rb: RailBuild):
    """Vehicle level crossings on the route, busiest road class first, then by ID."""
    rank = {"primary": 0, "secondary": 1, "tertiary": 2, "unclassified": 3, "residential": 4}
    cs = [c for c in rb.plan.crossings if c.on_route and c.road_mode != "pedestrian"]
    return sorted(cs, key=lambda c: (rank.get(c.road_highway, 9), c.id))


def crossing_view(c, graded, back_m: float = 25.0):
    """A point on the crossing's road ``back_m`` from the tracks and the heading that
    faces the tracks from there: (x, y, heading in game degrees)."""
    prof = graded.profiles.get(c.road_edge) if graded is not None else None
    if prof is None:
        return c.x, c.y, 0.0
    xy = np.asarray(prof.xy)
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
    k = int(np.argmin(np.hypot(xy[:, 0] - c.x, xy[:, 1] - c.y)))
    s0 = float(s[k])
    side = -1.0 if s0 > s[-1] - s0 else 1.0
    d = min(max(s0 + side * back_m, 0.0), float(s[-1]))
    x, y = float(np.interp(d, s, xy[:, 0])), float(np.interp(d, s, xy[:, 1]))
    heading = math.degrees(math.atan2(-(c.x - x), c.y - y)) % 360.0
    return x, y, heading


def places(rb: RailBuild, graded) -> list[str]:
    """Teleport places: each vehicle level crossing on the route (standing on the road
    25 m back, facing the tracks) and the yard."""
    lines: list[str] = []
    for k, c in enumerate(crossing_list(rb)):
        x, y, h = crossing_view(c, graded)
        lines.append(f"rail_crossing_{k + 1} {x:.1f} {y:.1f} ground {h:.0f}")
    yc = yard_centre(rb)
    if yc is not None:
        lines.append(f"rail_yard {yc[0]:.1f} {yc[1]:.1f} ground")
    if rb.plan.route is not None:
        x, y, _, dx, dy = route_point(rb, 0.0, 0.0)
        lines.append(f"rail_downtown {x + 12 * dy:.1f} {y - 12 * dx:.1f} ground")
    return lines


def path_check(rb: RailBuild, areas, cuts, problems) -> str:
    """Navi nodes in the crossings' light boxes after compiling: at each crossing on the
    route, how many navi nodes lie in its boxes (the link over the tracks should), and
    the approach problems."""
    from saearth.generate import _pathformat as fmt

    navi = [(v.x / fmt.POSITION_SCALE, v.y / fmt.POSITION_SCALE) for a in areas for v in a.navi]
    parts = []
    for k, c in enumerate(crossing_list(rb)):
        boxes = railbed.crossing_boxes([c])
        inside = railbed.navi_in_boxes(navi, boxes)
        parts.append(f"crossing {k + 1} ({c.road_highway}): {len(inside)} navi in its boxes")
    cut_count = sum(len(v) for v in cuts.values())
    text = (
        f"rail approach nodes: {cut_count} on {len(cuts)} road edges; "
        + "; ".join(parts)
        + f"; {len(problems)} problems"
    )
    for p in problems:
        text += f"\n  rail approach: {p}"
    return text


def findings(rb: RailBuild, building_set) -> list:
    """The railway's findings: the plan's, buildings on the bed, hand edits of the
    railways layer that were not applied."""
    from saearth.generate import analysis

    out = list(rb.plan.findings)
    centroids = (
        {b.id: b.centroid for b in building_set.buildings} if building_set is not None else {}
    )
    out += railbed.detect_buildings_on_beds(rb.buildings_on_bed, centroids)
    out += analysis.detect_edit_orphans(rb.orphans)
    return out


FIRST_MAP_ID = 18631
MAP_TILES = 576
"""The sweep command counts the map's tiles from this id (realterrain.FIRST_ID)."""
TRAIN_WAIT_S = 300
"""How long a shot waits for a random train to come by."""


def rail_shots(rb: RailBuild, graded, ground, datum: float, top: float) -> list[str]:
    """The ``rail`` shot group: the line from the air, the yard, a train through
    downtown, each of the first three level crossings on the route (waiting for a train:
    arms down, traffic held, logged by the plugin's ``xing`` command), and the radar."""
    shots: list[str] = []
    if rb.plan.route is None:
        return shots
    x, y, _, dx, dy = route_point(rb, 0.0, 0.0)
    gz = ground(x, y)
    # From the air: 150 m up, 250 m to the side, looking at the line downtown.
    shots.append(
        f"rail_air {x - 250 * dy:.1f} {y + 250 * dx:.1f} {gz + 150:.1f} {x:.1f} {y:.1f} {gz:.1f}"
    )
    shots.append(
        f"rail_line_high {x - 600 * dx:.1f} {y - 600 * dy:.1f} {gz + 400:.1f} "
        f"{x + 300 * dx:.1f} {y + 300 * dy:.1f} {gz:.1f}"
    )
    shots.append(
        f"rail_ground {x + 9 * dy:.1f} {y - 9 * dx:.1f} {gz + 1.8:.1f} "
        f"{x + 60 * dx:.1f} {y + 60 * dy:.1f} {gz + 0.5:.1f}"
    )
    yc = yard_centre(rb)
    if yc is not None:
        yz = ground(*yc)
        shots.append(
            f"rail_yard_air {yc[0]:.1f} {yc[1] - 180:.1f} {yz + 120:.1f} "
            f"{yc[0]:.1f} {yc[1]:.1f} {yz:.1f}"
        )
    shots += ["hud 1", f"hold rail_radar {x:.1f} {y:.1f} ground+1 4", "hud 0"]
    # A train through downtown: stand 15 m beside the line.
    shots.append(
        f"trainwait rail_downtown {x + 15 * dy:.1f} {y - 15 * dx:.1f} ground+2 "
        f"{TRAIN_WAIT_S} 8 2000"
    )
    # Frame rate along the line (wall clock, pictures included), right after the wait
    # so a train is likely near: 1 km at 12 m over the ground, 30 s.
    shots.append(
        f"sweep rail_sweep {x - 500 * dx:.1f} {y - 500 * dy:.1f} -12 "
        f"{x + 500 * dx:.1f} {y + 500 * dy:.1f} -12 30 3000 {FIRST_MAP_ID} {MAP_TILES}"
    )
    for k, c in enumerate(crossing_list(rb)[:3]):
        vx, vy, _ = crossing_view(c, graded, 30.0)
        cz = ground(c.x, c.y)
        shots.append(
            f"xing rail_xing_{k + 1} {vx:.1f} {vy:.1f} {ground(vx, vy) + 6:.1f} "
            f"{c.x:.1f} {c.y:.1f} {cz + 1:.1f} {TRAIN_WAIT_S} 20 6"
        )
    return shots


def drive_shots(rb: RailBuild, datum: float) -> list[str]:
    """Player-driven train tests (not in the default group: run as their own list):
    a freight made 400 m before the tightest turn of the route inside the map, ridden
    and driven through it at 60 m/s (over the 50 m/s derail speed), then one made
    500 m before the east or north turn, driven at 25 m/s out through the fold and
    back."""
    r = rb.plan.route
    if r is None:
        return []
    nodes = np.array([(n.x, n.y, n.z - datum) for n in r.nodes[: len(r.nodes) // 2 + 1]])
    half = coords.CORE_HALF_M
    inside = (np.abs(nodes[:, 0]) < half - 100) & (np.abs(nodes[:, 1]) < half - 100)
    d1 = np.diff(nodes[:, :2], axis=0)
    ang = np.degrees(np.arctan2(d1[:, 1], d1[:, 0]))
    turn = np.abs((np.diff(ang) + 180.0) % 360.0 - 180.0)
    turn[~inside[1:-1]] = 0.0
    k = int(np.argmax(turn)) + 1
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*d1.T))])
    back = int(np.searchsorted(s, max(s[k] - 400.0, 0.0)))
    out = [
        f"# tightest turn {turn.max():.2f} deg at node {k} ({nodes[k, 0]:.0f}, {nodes[k, 1]:.0f})",
        f"trainmake 0 {nodes[back, 0]:.1f} {nodes[back, 1]:.1f} {nodes[back, 2]:.1f} 1",
        "trainride",
        "traindrive rail_curve_fast 60 25",
        "trainspeed 0",
        "leave",
    ]
    end = int(np.searchsorted(s, s[-1] - 500.0))
    out += [
        f"trainmake 0 {nodes[end, 0]:.1f} {nodes[end, 1]:.1f} {nodes[end, 2]:.1f} 1",
        "trainride",
        "traindrive rail_fold 25 80",
        "trainspeed 0",
        "leave",
    ]
    return out


def obstacles(rb: RailBuild, step_m: float = 3.0) -> list[tuple[float, float, float]]:
    """The beds as (x, y, radius) circles every ``step_m`` (for parked vehicles)."""
    out: list[tuple[float, float, float]] = []
    for e in rb.keep:
        p = np.asarray(e.points, dtype=np.float64)
        seg = np.hypot(*np.diff(p, axis=0).T)
        s = np.concatenate([[0.0], np.cumsum(seg)])
        for d in np.arange(0.0, s[-1] + 1e-9, step_m):
            x, y = float(np.interp(d, s, p[:, 0])), float(np.interp(d, s, p[:, 1]))
            if abs(x) <= coords.CORE_HALF_M and abs(y) <= coords.CORE_HALF_M:
                out.append((x, y, e.width_m / 2.0 + step_m / 2.0))
    return out
