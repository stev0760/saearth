"""Forecourts and driveways of drive-in businesses in the map build (docs/spikes/30).

Glue between the build and ``saearth.generate.forecourts``: the sites from the service
picks (the stand-in Pay 'n' Spray garages where they stand, else the pick's door on
the build's footprints), the grade of the ground under them, the pumps-only fallback
of fuel picks, and the keep-outs for props, forest stands and parked vehicles.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate import forecourts as gfc


def on_carriage_of(road_meshes):
    """(x, y) -> bool array: on a drawn carriageway or junction surface."""
    from saearth.generate.streetscape import _road_samplers

    carriage, _ = _road_samplers(road_meshes)

    def on(x, y):
        return np.isfinite(carriage.top(np.asarray(x, dtype=float), np.asarray(y, dtype=float)))

    return on, carriage


def sites(map_entry, table, buildings, road_graph, spray_placed, skip=frozenset()):
    """ForecourtSite per pick of every service with a ``forecourt`` line, in pick
    order: a placed stand-in garage gives its own door side; any other pick its door
    from the door finder on the build's footprints. ``skip``: picks that take no
    forecourt (a garage bay built onto their business has its own driveway)."""
    from saearth.build.glue import services
    from saearth.generate.poi_doors import DOOR_OUT_M
    from saearth.generate.restarts import DoorFinder

    wanted = {r.service for r in table.forecourts}
    if not wanted:
        return [], []
    found, _ = services.picks(map_entry, wanted)
    # Every mapped fuel station, picked or not, gets its forecourt (docs/spikes/75).
    from saearth.build.glue import fuelglue

    found = fuelglue.with_stations(found, map_entry, wanted)
    garages = {g.pick_id: g for g in spray_placed}
    finder = DoorFinder(list(buildings), road_graph)
    out = []
    failed = []
    for p in sorted(found, key=lambda q: q.id):
        if p.id in skip:
            continue
        g = garages.get(p.id)
        if g is not None:
            out.append(
                gfc.ForecourtSite(
                    p.id,
                    p.service,
                    g.x,
                    g.y,
                    g.heading_deg,
                    building=g.building,
                    min_width_m=g.approach_width,
                )
            )
            continue
        door, why = finder.find(p)
        if door is None:
            failed.append((p.id, why or "no door"))
            continue
        d = door.door
        h = math.radians(d.heading_deg)
        ux, uy = -math.sin(h), math.cos(h)
        out.append(
            gfc.ForecourtSite(
                p.id,
                p.service,
                d.x - ux * DOOR_OUT_M,
                d.y - uy * DOOR_OUT_M,
                d.heading_deg,
                building=door.building,
            )
        )
    return out, failed


def plan_and_grade(
    map_entry,
    table,
    buildings,
    road_graph,
    road_meshes,
    spray_placed,
    real,
    spacing,
    origin,
    protect=frozenset(),
    skip=frozenset(),
):
    """(forecourts, note): planned and the ground under them graded in ``real``. A
    placed stock garage's forecourt starts at the garage's floor, and the grid nodes in
    ``protect`` (its levelled pad, ``spray_garages.level_pads``) are left alone, so the
    ground at its door stays level with the floor (docs/spikes/79)."""
    from saearth.generate import buildings as gb
    from saearth.model.buildings import point_in_ring

    site_list, failed = sites(map_entry, table, buildings, road_graph, spray_placed, skip)
    on, carriage = on_carriage_of(road_meshes)
    # Services with pumps (a canopy line) move their pad beside the building when the
    # front is too shallow for pumps (docs/spikes/38).
    side_for = frozenset(c.service for c in getattr(table, "canopies", ()))
    courts, not_placed = gfc.plan_forecourts(
        site_list, table.forecourts, buildings, on, side_for=side_for
    )
    lanes = gb._carriageways(road_graph)
    rings = [np.asarray(b.outer, dtype=np.float64) for b in buildings]
    cents = np.array([r.mean(axis=0) for r in rings]) if rings else np.zeros((0, 2))

    def keep(x, y):
        if (round((y - origin[1]) / spacing), round((x - origin[0]) / spacing)) in protect:
            return True
        q = np.array([[x, y]])
        if gb.off_carriageways(q, (lanes[0], lanes[1], lanes[2] + 3.0)).shape[0] == 0:
            return True
        near = np.nonzero(np.hypot(*(cents - q[0]).T) < 80.0)[0] if len(cents) else []
        return any(point_in_ring(x, y, rings[i]) for i in near)

    graded = 0
    from saearth.generate._roadgrade import GridSpec, sample_triangles

    spec = GridSpec(spacing, origin[0], origin[1], real.shape[0], real.shape[1])
    floors = {g.pick_id: g.floor_z for g in spray_placed}
    for f in courts:
        o = np.asarray(f.origin)
        u = np.asarray(f.out)
        z_wall = floors.get(f.pick_id)
        if z_wall is None or not f.door:
            z_wall = float(sample_triangles(real, spec, o[None, 0], o[None, 1])[0])
        rp = o + u * f.road_s
        z_road = float(
            carriage.top(np.array([rp[0] + u[0] * 0.3]), np.array([rp[1] + u[1] * 0.3]))[0]
        )
        if not math.isfinite(z_road):
            z_road = float(sample_triangles(real, spec, rp[None, 0], rp[None, 1])[0])
        graded += gfc.grade_nodes(real, spacing, origin, f, z_wall, z_road, keep=keep)
    by = {}
    for f in courts:
        by.setdefault(f.service, [0, 0])
        by[f.service][0] += 1
        by[f.service][1] += f.drive is not None
    note = (
        f"forecourts: {len(courts)} of {len(site_list)} drive-in picks ("
        + ", ".join(f"{k} {v[0]} ({v[1]} with a driveway)" for k, v in sorted(by.items()))
        + f"), {sum(1 for f in courts if not f.door)} beside their building (front too "
        + f"shallow for pumps), {graded} ground nodes graded; not placed: "
        + (", ".join(f"{i} ({r})" for i, r in list(failed) + list(not_placed)) or "none")
    )
    return courts, note


def keep_edges(courts, fuel=(), margin=0.5):
    """Pads, driveways, canopies and pumps as keep-out edges (props, forest stands)."""
    from saearth.generate import airfield as gair

    out = []
    for f in courts:
        o = np.asarray(f.origin)
        u = np.asarray(f.out)
        pad = ((float(o[0]), float(o[1])), tuple(float(v) for v in o + u * f.depth_m))
        out.append(
            gair._keep_edge(f"forecourt:{f.pick_id}", "forecourt", pad, f.width_m + 2 * margin)
        )
        if f.drive is not None:
            a = o + u * f.depth_m
            b = o + u * (f.road_s + gfc.ROAD_OVERLAP_M)
            out.append(
                gair._keep_edge(
                    f"drive:{f.pick_id}",
                    "forecourt",
                    ((float(a[0]), float(a[1])), (float(b[0]), float(b[1]))),
                    f.drive_m + 2 * margin,
                )
            )
    for s in fuel:
        sign = getattr(s, "sign", None)
        if sign is not None:
            # The pole sign by the road (docs/spikes/75): its two legs and the board.
            _m, sx, sy, sh = sign
            r = math.radians(sh)
            dx, dy = 4.0 * math.cos(r), 4.0 * math.sin(r)
            out.append(
                gair._keep_edge(
                    f"sign:{s.pick_id}", "forecourt", ((sx - dx, sy - dy), (sx + dx, sy + dy)), 3.0
                )
            )
        for k, (px, py, _h) in enumerate(s.pumps):
            out.append(
                gair._keep_edge(
                    f"pump:{s.pick_id}:{k}", "forecourt", ((px - 0.8, py), (px + 0.8, py)), 3.0
                )
            )
        if s.footprint:
            ring = np.asarray(s.footprint, dtype=np.float64)
            c = ring.mean(axis=0)
            if getattr(s, "mapped", None) is not None or len(ring) != 4:
                # A mapped canopy's own outline (docs/spikes/47): its bounding rectangle.
                from saearth.generate._buildgeom import oriented_rectangle

                c, ax, hl, hw = oriented_rectangle(ring)
                e0, e1, w = c - ax * hl, c + ax * hl, 2.0 * hw
            else:
                e0 = (ring[0] + ring[3]) / 2
                e1 = (ring[1] + ring[2]) / 2
                w = float(np.hypot(*(ring[1] - ring[2])))
            if w < 1e-6:
                e0, e1, w = c, c + 0.01, 2.0
            out.append(
                gair._keep_edge(
                    f"canopy:{s.pick_id}",
                    "forecourt",
                    ((float(e0[0]), float(e0[1])), (float(e1[0]), float(e1[1]))),
                    w + 2 * margin,
                )
            )
    return tuple(out)


def obstacles(courts, fuel=(), step_m=2.5):
    """(x, y, radius) circles over pads, driveways and pumps (parked vehicles)."""
    out = []
    for f in courts:
        o = np.asarray(f.origin)
        u = np.asarray(f.out)
        t = np.array([-u[1], u[0]])
        for s0, s1, half in (
            (0.0, f.depth_m, f.width_m / 2),
            (f.depth_m, f.road_s + gfc.ROAD_OVERLAP_M, f.drive_m / 2),
        ):
            if s1 - s0 < 0.1:
                continue
            for s in np.arange(s0, s1 + 1e-6, step_m):
                for a in np.arange(-half, half + 1e-6, step_m):
                    q = o + u * s + t * a
                    out.append((float(q[0]), float(q[1]), step_m))
    for s in fuel:
        for px, py, _h in s.pumps:
            out.append((float(px), float(py), 2.0))
        sign = getattr(s, "sign", None)
        if sign is not None:
            out.append((float(sign[1]), float(sign[2]), 4.5))
    return out


def places(courts):
    """Teleport places: one per forecourt, at its street end facing the building
    (``forecourt_<service>_<n>``)."""
    out = []
    count = {}
    for f in courts:
        k = count.get(f.service, 0)
        count[f.service] = k + 1
        o = np.asarray(f.origin)
        u = np.asarray(f.out)
        q = o + u * max(f.road_s, 2.0)
        heading = (math.degrees(math.atan2(-u[0], u[1])) + 180.0) % 360.0
        out.append(f"forecourt_{f.service}_{k} {q[0]:.1f} {q[1]:.1f} ground {heading:.0f}")
    return out


WALK_KEEP_MARGIN_M = 0.3
"""Pumps and canopy posts keep this far off a sidewalk, stair or door walk."""


def walk_test(
    scape: Any, margin: float = WALK_KEEP_MARGIN_M
) -> Callable[[Any, Any], NDArray[np.bool_]] | None:
    """(x, y) -> bool array: on (within ``margin`` of) a kerbed sidewalk, a stair, a
    landing or a door walk of the streetscape; None without a streetscape. The fuel
    pumps and canopy posts keep off them (docs/spikes/38)."""
    from saearth.generate._propspace import SegmentIndex

    if scape is None:
        return None
    segs = []
    for n, (line, half) in enumerate(tuple(scape.sidewalk_lines) + tuple(scape.keep_lines)):
        pts = np.asarray(line, dtype=np.float64)[:, :2]
        for a, b in itertools.pairwise(pts):
            segs.append((float(a[0]), float(a[1]), float(b[0]), float(b[1]), float(half), n))
    if not segs:
        return None
    index = SegmentIndex(segs, reach=30.0)

    def on(x: Any, y: Any) -> NDArray[np.bool_]:
        xs = np.atleast_1d(np.asarray(x, dtype=np.float64))
        ys = np.atleast_1d(np.asarray(y, dtype=np.float64))
        out: NDArray[np.bool_] = index.clearance(xs, ys) < margin
        return out

    return on
