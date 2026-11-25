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
