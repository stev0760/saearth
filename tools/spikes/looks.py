"""The "looks" shot group: views for judging textures and the long-range hand-over.

Used by ``realterrain.py --shots looks``. Every view is found from the layers, never
from Lock Haven coordinates: the town hall street, the longest main road and motorway,
the largest car park, the longest runway, the deepest woods, the river bank, and
fast camera sweeps across tiles (``sweep`` command of the runtime plugin).

Throwaway spike code like the rest of tools/spikes.
"""

from __future__ import annotations

import math

import numpy as np
from saearth.model import coords

EYE_M = 1.8
SWEEP_SECONDS = 24.0
SWEEP_EVERY_MS = 600


def _view(name, x, y, z, lx, ly, lz) -> str:
    return f"{name} {x:.1f} {y:.1f} {z:.1f} {lx:.1f} {ly:.1f} {lz:.1f}"


def _along(xy: np.ndarray, at: int, ahead_m: float) -> tuple[np.ndarray, np.ndarray]:
    """The point at index ``at`` and a point about ``ahead_m`` further along."""
    p = xy[at]
    s = 0.0
    for k in range(at + 1, len(xy)):
        s += float(np.hypot(*(xy[k] - xy[k - 1])))
        if s >= ahead_m:
            return p, xy[k]
    return p, xy[-1]


def _road_pair(name, road_graph, graded, ground, classes, prefer_long=True) -> list[str]:
    if road_graph is None or graded is None:
        return []
    cands = sorted(
        (-len(graded.profiles[e.id].xy), e.id)
        for e in road_graph.edges
        if e.highway in classes
        and not e.bridge
        and not e.tunnel
        and e.id in graded.profiles
        and len(graded.profiles[e.id].xy) >= 30
    )
    if not cands:
        return []
    edge_id = cands[0][1]
    xy = np.asarray(graded.profiles[edge_id].xy, dtype=float)
    p, q = _along(xy, len(xy) // 3, 70.0)
    gp, gq = ground(*p), ground(*q)
    d = (q - p) / max(float(np.hypot(*(q - p))), 1e-6)
    side = np.array([-d[1], d[0]])
    back = p - d * 120 + side * 40
    return [
        _view(f"{name}_ground", p[0], p[1], gp + EYE_M, q[0], q[1], gq + 1.0),
        _view(f"{name}_air", back[0], back[1], gp + 70, p[0], p[1], gp),
    ]


def _area(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))) / 2


def looks_shots(
    *,
    heights,
    spacing,
    ground,
    road_graph,
    graded,
    prop_features,
    surface_grid,
    places: list[str],
    air_grade,
    water_shots: list[str],
    first_id: int,
) -> list[str]:
    out: list[str] = []
    half = coords.CORE_HALF_M
    named = {}
    for line in places:
        parts = line.split()
        if parts and not parts[0].startswith("#") and len(parts) >= 3:
            named[parts[0]] = (float(parts[1]), float(parts[2]))
    # Town: the street in front of the town hall, looking along the nearest road.
    if "downtown" in named and road_graph is not None:
        x, y = named["downtown"]
        best = None
        for e in road_graph.edges:
            if not e.for_vehicles or e.bridge:
                continue
            pts = np.asarray(e.points, dtype=float)
            for k in range(len(pts) - 1):
                dd = float(np.hypot(pts[k, 0] - x, pts[k, 1] - y))
                if best is None or dd < best[0]:
                    best = (dd, pts[k], pts[k + 1])
        if best is not None:
            d = best[2] - best[1]
            d = d / max(float(np.hypot(*d)), 1e-6)
            g = ground(x, y)
            out.append(_view("town_ground", x, y, g + EYE_M, x + d[0] * 80, y + d[1] * 80, g + 2))
            out.append(_view("town_air", x - 220, y - 220, g + 140, x, y, g))
    out += _road_pair("mainroad", road_graph, graded, ground, ("primary", "secondary"))
    out += _road_pair("motorway", road_graph, graded, ground, ("motorway", "trunk"))
    out += _road_pair("residential", road_graph, graded, ground, ("residential",))
    # Largest car park, from its side and above.
    if prop_features is not None:
        lots = [
            (sum(_area(r) for r in a.rings), a.id, a)
            for a in prop_features.areas_of("parking")
            if all(np.abs(r).max() < half - 100 for r in a.rings)
        ]
        if lots:
            lot = max(lots, key=lambda t: (t[0], t[1]))[2]
            ring = max(lot.rings, key=_area)
            cx, cy = (float(v) for v in ring.mean(axis=0))
            r = math.sqrt(_area(ring) / math.pi)
            g = ground(cx, cy)
            out.append(_view("carpark_side", cx - r - 25, cy - 10, g + 6, cx, cy, g))
            out.append(_view("carpark_air", cx - r - 60, cy - r - 60, g + 70, cx, cy, g))
    # Helipad and apron (places from the parking stage), and the largest commercial
    # area (its yards are paved by the surfaces rule), each from above at an angle.
    for label in ("helipad", "apron"):
        if label in named:
            x, y = named[label]
            g = ground(x, y)
            out.append(_view(f"{label}_air", x - 45, y - 45, g + 35, x, y, g))
    if prop_features is not None:
        shops = [
            (sum(_area(r) for r in a.rings), a.id, a)
            for a in prop_features.areas_of("commercial")
            if all(np.abs(r).max() < half - 100 for r in a.rings)
        ]
        if shops:
            area = max(shops, key=lambda t: (t[0], t[1]))[2]
            ring = max(area.rings, key=_area)
            cx, cy = (float(v) for v in ring.mean(axis=0))
            g = ground(cx, cy)
            out.append(_view("commercial_air", cx - 90, cy - 90, g + 60, cx, cy, g))
    # Runway: along it at eye height.
    if air_grade is not None:
        runways = sorted(
            (s for s in air_grade.strips if s.kind == "runway"), key=lambda s: (-s.s[-1], s.id)
        )
        if runways:
            rw = runways[0]
            a, b = np.asarray(rw.xy[0]), np.asarray(rw.xy[-1])
            d = (b - a) / max(float(np.hypot(*(b - a))), 1e-6)
            e = a + d * 60
            out.append(_view("runway", e[0], e[1], ground(*e) + EYE_M, b[0], b[1], ground(*b) + 1))
            m = np.asarray(rw.xy[len(rw.xy) // 2])
            side = np.array([-d[1], d[0]]) * 150
            out.append(
                _view(
                    "runway_air",
                    m[0] + side[0],
                    m[1] + side[1],
                    ground(*m) + 60,
                    m[0],
                    m[1],
                    ground(*m),
                )
            )
    # Woods: the cell deepest inside woods (most wood cells around it).
    if surface_grid is not None:
        from saearth.generate.surfaces import Surface

        wood = (surface_grid.classes == Surface.WOOD).astype(float)
        k = 6
        pad = np.pad(wood, k)
        c = np.cumsum(np.cumsum(pad, 0), 1)
        n = 2 * k + 1
        tot = c[n - 1 :, n - 1 :].copy()
        tot[1:, :] -= c[:-n, n - 1 :][: tot.shape[0] - 1]
        tot[:, 1:] -= c[n - 1 :, :-n][:, : tot.shape[1] - 1]
        tot[1:, 1:] += c[:-n, :-n][: tot.shape[0] - 1, : tot.shape[1] - 1]
        inset = int(400 / spacing)
        tot[:inset] = tot[-inset:] = 0
        tot[:, :inset] = tot[:, -inset:] = 0
        row, col = np.unravel_index(int(np.argmax(tot)), tot.shape)
        x = -half + (col + 0.5) * spacing
        y = -half + (row + 0.5) * spacing
        g = ground(x, y)
        out.append(
            _view("woods_ground", x, y, g + EYE_M, x + 60, y + 20, ground(x + 60, y + 20) + 2)
        )
        out.append(_view("woods_air", x - 250, y - 250, g + 120, x, y, g))
        # Field: the cell deepest inside open field.
        field = (surface_grid.classes == Surface.FIELD).astype(float)
        pad = np.pad(field, k)
        c = np.cumsum(np.cumsum(pad, 0), 1)
        tot = c[n - 1 :, n - 1 :].copy()
        tot[1:, :] -= c[:-n, n - 1 :][: tot.shape[0] - 1]
        tot[:, 1:] -= c[n - 1 :, :-n][:, : tot.shape[1] - 1]
        tot[1:, 1:] += c[:-n, :-n][: tot.shape[0] - 1, : tot.shape[1] - 1]
        tot[:inset] = tot[-inset:] = 0
        tot[:, :inset] = tot[:, -inset:] = 0
        row, col = np.unravel_index(int(np.argmax(tot)), tot.shape)
        x = -half + (col + 0.5) * spacing
        y = -half + (row + 0.5) * spacing
        g = ground(x, y)
        out.append(_view("field_ground", x, y, g + EYE_M, x + 80, y, ground(x + 80, y) + 2))
    # River bank: the bank view of the water group, renamed.
    for line in water_shots:
        if line.split()[0].startswith(("bank", "river")):
            out.append("look_" + line)
            break
    # The HUD radar: standing in town and on the main road with the HUD on.
    for label in ("downtown", "highway"):
        if label in named:
            x, y = named[label]
            out += ["hud 1", f"hold radar_{label} {x:.1f} {y:.1f} ground+1 3", "hud 0"]
    # Distant views over the whole core (stand-ins and the ring).
    top = float(heights.max())
    out.append(_view("overview", 0, -2900, top + 20, 0, 1500, top - 200))
    # Fast sweeps across tiles (SWEEP_SECONDS each, 125 to 215 m/s), a picture every
    # SWEEP_EVERY_MS of game time. A second new game before the second sweep: the
    # plugin's streaming fix must hold for it too.
    tile_count = coords.TILE_COUNT
    for name, (x0, y0), (x1, y1), above in (
        ("sweep_we", (-2600.0, 600.0), (2600.0, 600.0), 40.0),
        ("sweep_sn", (-900.0, -2600.0), (-900.0, 2600.0), -40.0),
        ("sweep_low", (-2400.0, 1900.0), (600.0, 2400.0), -8.0),
    ):
        if name == "sweep_sn":
            out.append("newgame")
        # above < 0: the plugin follows the ground, -above metres over it.
        if above > 0:
            ts = np.linspace(0, 1, 200)
            zs = [ground(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t) for t in ts]
            z = max(zs) + above
        else:
            z = above
        out.append(
            f"sweep {name} {x0:.0f} {y0:.0f} {z:.0f} {x1:.0f} {y1:.0f} {z:.0f} "
            f"{SWEEP_SECONDS:g} {SWEEP_EVERY_MS} {first_id} {tile_count}"
        )
    # The pause map last: a menu that does not open cannot hold up the sweeps.
    out.append("pausemap pause_map")
    out.append("pausemap pause_map_revealed reveal")
    return out


# --------------------------------------------------------------------------------------
# Building views (docs/spikes/18-facades.md): picked from the layers, the same cameras
# with and without facades so before/after pairs line up.
# --------------------------------------------------------------------------------------


def _road_segments(road_graph, classes=None):
    """(starts, ends, highway) of drivable, at-grade road segments."""
    a, b, hw = [], [], []
    for e in road_graph.edges if road_graph is not None else ():
        if not e.for_vehicles or e.bridge or e.tunnel or e.highway in ("motorway", "trunk"):
            continue
        if classes is not None and e.highway not in classes:
            continue
        pts = np.asarray(e.points, dtype=float)
        a.append(pts[:-1])
        b.append(pts[1:])
        hw += [e.highway] * (len(pts) - 1)
    if not a:
        return np.zeros((0, 2)), np.zeros((0, 2)), []
    return np.concatenate(a), np.concatenate(b), hw


def _nearest_on(segs, x, y):
    """(point, unit direction) of the nearest segment point to (x, y)."""
    a, b, _ = segs
    d = b - a
    l2 = np.maximum((d * d).sum(axis=1), 1e-9)
    t = np.clip(((np.array([x, y]) - a) * d).sum(axis=1) / l2, 0, 1)
    p = a + t[:, None] * d
    k = int(np.argmin(np.hypot(p[:, 0] - x, p[:, 1] - y)))
    return p[k], d[k] / max(float(np.hypot(*d[k])), 1e-6)


def _street_and_air(name, segs, x, y, ground, *, back=28.0, air=60.0, away=0.0):
    """A street view from the road near (x, y), standing ``back`` metres along it (and
    ``away`` metres further from the building, for large ones) and looking at (x, y),
    plus an oblique view from above."""
    p, d = _nearest_on(segs, x, y)
    to = np.array([x - p[0], y - p[1]])
    n = float(np.hypot(*to))
    side = to / n if n > 1e-3 else np.array([-d[1], d[0]])
    eye = p - d * back - side * away
    g = ground(x, y)
    up = np.array([x, y]) - side * (air * 1.6)
    return [
        _view(f"{name}_street", eye[0], eye[1], ground(*eye) + EYE_M, x, y, g + 4),
        _view(f"{name}_air", up[0], up[1], g + air, x, y, g),
    ]


def building_views(*, building_set, road_graph, prop_features, ground, places) -> list[str]:
    """Street and oblique views of buildings: downtown, the largest row of attached
    buildings, the residential street with most machine-mapped footprints, the largest
    industrial area, the campus, the largest church, and a low aerial over the town."""
    if building_set is None or road_graph is None:
        return []
    half = coords.CORE_HALF_M - 150
    segs = _road_segments(road_graph)
    if segs[0].shape[0] == 0:
        return []
    out: list[str] = []
    named = {}
    for line in places:
        parts = line.split()
        if parts and not parts[0].startswith("#") and len(parts) >= 3:
            named[parts[0]] = (float(parts[1]), float(parts[2]))
    blds = [b for b in building_set.buildings if max(abs(b.centroid[0]), abs(b.centroid[1])) < half]
    if "downtown" in named:
        x, y = named["downtown"]
        p, d = _nearest_on(segs, x, y)
        g = ground(*p)
        q = p + d * 70
        out.append(_view("bld_downtown_street", p[0], p[1], g + EYE_M, q[0], q[1], g + 3))
        back = p - d * 70 + np.array([-d[1], d[0]]) * 25
        out.append(_view("bld_downtown_low", back[0], back[1], g + 30, p[0], p[1], g))
    # Largest group of attached buildings (outlines within 0.7 m of each other).
    att = [b for b in blds if b.attached]
    if att:
        parent = list(range(len(att)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        cells: dict = {}
        for i, b in enumerate(att):
            for px, py in b.outer:
                cells.setdefault((int(px // 5), int(py // 5)), []).append((i, px, py))
        for (cx, cy), pts in cells.items():
            near = []
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    near += cells.get((cx + dx, cy + dy), [])
            for i, px, py in pts:
                for j, qx, qy in near:
                    if i != j and abs(px - qx) < 0.7 and abs(py - qy) < 0.7:
                        parent[find(i)] = find(j)
        groups: dict = {}
        for i in range(len(att)):
            groups.setdefault(find(i), []).append(att[i])
        best = max(groups.values(), key=lambda g_: (len(g_), min(b.id for b in g_)))
        cx = float(np.mean([b.centroid[0] for b in best]))
        cy = float(np.mean([b.centroid[1] for b in best]))
        out += _street_and_air("bld_row", segs, cx, cy, ground)
        # The largest row of house-sized attached buildings (each under 200 m2).
        small = [g_ for g_ in groups.values() if len(g_) > 1 and all(b.area_m2 < 200 for b in g_)]
        if small:
            best = max(small, key=lambda g_: (len(g_), min(b.id for b in g_)))
            cx = float(np.mean([b.centroid[0] for b in best]))
            cy = float(np.mean([b.centroid[1] for b in best]))
            out += _street_and_air("bld_houserow", segs, cx, cy, ground, back=20, air=40)
    # The residential street with the most machine-mapped footprints near it.
    res = _road_segments(road_graph, ("residential",))
    machine = np.array([b.centroid for b in blds if b.machine]).reshape(-1, 2)
    if res[0].shape[0] and machine.shape[0]:
        mids = (res[0] + res[1]) / 2
        counts = np.array(
            [int((np.hypot(*(machine - mids[k]).T) < 60).sum()) for k in range(mids.shape[0])]
        )
        # The two best streets at least 500 m apart (two different neighbourhoods).
        picks = []
        for k in np.argsort(-counts, kind="stable"):
            if all(float(np.hypot(*(mids[k] - mids[j]))) >= 500 for j in picks):
                picks.append(int(k))
            if len(picks) == 2:
                break
        for name, k in zip(("bld_houses", "bld_houses2"), picks, strict=False):
            p = mids[k]
            d = res[1][k] - res[0][k]
            d = d / max(float(np.hypot(*d)), 1e-6)
            g = ground(*p)
            q = p + d * 60
            out.append(_view(f"{name}_street", p[0], p[1], g + EYE_M, q[0], q[1], g + 2))
            side = np.array([-d[1], d[0]])
            up = p - d * 90 + side * 50
            out.append(_view(f"{name}_air", up[0], up[1], g + 55, p[0], p[1], g))
    # Industrial: the largest industrial land-use area, else the largest building.
    target = None
    if prop_features is not None:
        inds = [
            (sum(_area(r) for r in a.rings), a.id, a)
            for a in prop_features.areas_of("industrial")
            if all(np.abs(r).max() < half for r in a.rings)
        ]
        if inds:
            area = max(inds, key=lambda t: (t[0], t[1]))[2]
            ring = max(area.rings, key=_area)
            target = tuple(float(v) for v in ring.mean(axis=0))
    if target is None and blds:
        big = max(blds, key=lambda b: (b.area_m2, b.id))
        target = big.centroid
    if target is not None:
        out += _street_and_air("bld_industrial", segs, *target, ground, back=40, air=70, away=40)
    # Campus.
    if building_set.campuses:
        campus = max(building_set.campuses, key=lambda c: (sum(_area(r) for r in c.rings), c.id))
        ring = max(campus.rings, key=_area)
        cx, cy = (float(v) for v in ring.mean(axis=0))
        out += _street_and_air("bld_campus", segs, cx, cy, ground, back=35, air=70)
    # Church: the largest building tagged as one.
    churches = [
        b
        for b in blds
        if b.type_class == "church" or ("amenity", "place_of_worship") in tuple(b.use_tags)
    ]
    if churches:
        ch = max(churches, key=lambda b: (b.area_m2, b.id))
        out += _street_and_air(
            "bld_church",
            segs,
            *ch.centroid,
            ground,
            back=30,
            air=45,
            away=max(10.0, 0.6 * float(np.sqrt(ch.area_m2))),
        )
    if "downtown" in named:
        x, y = named["downtown"]
        g = ground(x, y)
        out.append(_view("bld_town_air", x + 260, y - 200, g + 110, x, y, g))
    return out


def town_sweep(places, first_id: int) -> list[str]:
    """A low camera sweep through downtown, west to east 25 m over the ground, for the
    frame rate where the buildings are densest (the other sweeps cross mostly woods)."""
    for line in places:
        parts = line.split()
        if parts and parts[0] == "downtown" and len(parts) >= 3:
            x, y = float(parts[1]), float(parts[2])
            return [
                f"sweep sweep_town {x - 700:.0f} {y:.0f} -25 {x + 700:.0f} {y:.0f} -25 "
                f"{SWEEP_SECONDS:g} {SWEEP_EVERY_MS} {first_id} {coords.TILE_COUNT}"
            ]
    return []
