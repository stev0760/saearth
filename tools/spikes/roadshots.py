"""Shots for checking draped roads in game (docs/spikes/10-drivable-roads.md).

Throwaway spike code, used by realterrain.py. Every line is a shot-list line for the
plugin: ``name x y z lookx looky lookz`` or ``probe name x y z``, in game Z.
"""

from __future__ import annotations

import math

import numpy as np

# The ten worst road-edge steps measured before draping (local metres), from the
# measurement of 2026-11-24 (Renovo Road, Upperhill Drive, Sugar Run Road, ...).
WORST_BEFORE = (
    ("renovo", -1869.8, 2129.6),
    ("upperhill", 621.6, 383.5),
    ("sugarrun", -2567.8, 1779.4),
    ("hillside", 2167.4, 1323.0),
    ("glenn", -1151.6, 108.3),
    ("linridge", 303.5, 718.2),
    ("paulmack", 788.5, -881.2),
    ("mwaylink", -2291.4, -2955.0),
    ("service", 2295.9, 1086.6),
    ("lockport", 1036.6, 298.9),
)
UNIVERSITY_DRIVE = (-1132.6, 248.8)
JAY_STREET_BRIDGE = "osm:way/42958041#0"
ROUTED = ("primary", "secondary", "tertiary", "residential", "unclassified")


def _unit(dx: float, dy: float) -> tuple[float, float]:
    n = math.hypot(dx, dy) or 1.0
    return dx / n, dy / n


def drape_shots(graph, graded, original, spacing, ground, datum, building_set=None) -> list[str]:
    """``ground(x, y)`` is the final terrain in game Z; ``original`` the ungraded grid."""
    shots: list[str] = []
    edges = {e.id: e for e in graph.edges if e.for_vehicles and e.id in graded.profiles}

    def z_at(prof, i: int) -> float:
        return float(prof.z[i]) - datum

    def at_s(prof, s: float) -> tuple[float, float, float, int]:
        i = int(np.clip(np.searchsorted(prof.s, s), 0, prof.s.size - 1))
        return float(prof.xy[i, 0]), float(prof.xy[i, 1]), z_at(prof, i), i

    def edge_views(tag: str, eid: str, s0: float, side: float) -> None:
        """A low view along the kerb, a view across the edge from outside, a probe on
        the edge line."""
        e, prof = edges[eid], graded.profiles[eid]
        x, y, z, _ = at_s(prof, s0)
        ax, ay, az, _ = at_s(prof, s0 + 30.0)
        ux, uy = _unit(ax - x, ay - y)
        nx, ny = -uy * side, ux * side
        h = e.width_m / 2.0
        kx, ky = x + nx * (h + 1.5), y + ny * (h + 1.5)
        shots.append(
            f"{tag}_kerb {kx:.1f} {ky:.1f} {ground(kx, ky) + 0.7:.1f} "
            f"{ax + nx * h:.1f} {ay + ny * h:.1f} {az:.1f}"
        )
        ox, oy = x + nx * (h + 8.0), y + ny * (h + 8.0)
        shots.append(
            f"{tag}_across {ox:.1f} {oy:.1f} {ground(ox, oy) + 1.6:.1f} {x:.1f} {y:.1f} {z:.1f}"
        )
        ex, ey = x + nx * (h - 0.5), y + ny * (h - 0.5)
        shots.append(f"probe p_{tag}_edge {ex:.1f} {ey:.1f} {z + 2.0:.1f}")

    # Flat town street, straight and long: kerb views and the road seen at 50, 150 and
    # 250 m (z-fighting between road and coplanar ground shows with distance).
    gy, gx = np.gradient(np.asarray(original, dtype=np.float64), spacing)

    def cross_slope(eid: str) -> float:
        prof = graded.profiles[eid]
        m = prof.s.size // 2
        x, y = prof.xy[m]
        d = prof.xy[min(m + 1, prof.s.size - 1)] - prof.xy[max(m - 1, 0)]
        ux, uy = _unit(float(d[0]), float(d[1]))
        c = round((x + 3000.0) / spacing)
        r = round((y + 3000.0) / spacing)
        r = min(max(r, 0), gx.shape[0] - 1)
        c = min(max(c, 0), gx.shape[1] - 1)
        return float(gx[r, c] * -uy + gy[r, c] * ux)

    def straightness(eid: str) -> float:
        prof = graded.profiles[eid]
        return float(np.hypot(*(prof.xy[-1] - prof.xy[0])) / max(prof.length, 1e-6))

    flat = sorted(
        (
            (abs(cross_slope(eid)), -graded.profiles[eid].length, eid)
            for eid, e in edges.items()
            if e.highway in ROUTED
            and graded.profiles[eid].kind == "graded"
            and graded.profiles[eid].length > 270
            and straightness(eid) > 0.995
            and max(abs(c) for c in graded.profiles[eid].xy.mean(axis=0)) < 1500
        )
    )
    if flat:
        eid = flat[0][2]
        edge_views("flat", eid, 20.0, 1.0)
        prof = graded.profiles[eid]
        x, y, z, _ = at_s(prof, 2.0)
        for d in (50, 150, 250):
            tx, ty, tz, _ = at_s(prof, 2.0 + d)
            shots.append(f"flat_at{d} {x:.1f} {y:.1f} {z + 1.6:.1f} {tx:.1f} {ty:.1f} {tz:.1f}")
        tx, ty, tz, _ = at_s(prof, 150.0)
        shots.append(f"flat_above {x:.1f} {y:.1f} {z + 25:.1f} {tx:.1f} {ty:.1f} {tz:.1f}")
    # Hillside street: the steepest cross slope among routed streets.
    hill = sorted(
        (
            (-abs(cross_slope(eid)), eid)
            for eid, e in edges.items()
            if e.highway in ROUTED
            and graded.profiles[eid].kind == "graded"
            and graded.profiles[eid].length > 80
        )
    )
    if hill:
        eid = hill[0][1]
        side = -1.0 if cross_slope(eid) > 0 else 1.0  # downhill side
        edge_views("hillside", eid, graded.profiles[eid].length / 2 - 15, side)
    # The ten worst places before draping: a view from 20 m off and a probe.
    for tag, x, y in WORST_BEFORE:
        g = ground(x, y)
        cx, cy = x + 14.0, y + 14.0
        top = max(g, ground(cx, cy))
        shots.append(f"worst_{tag} {cx:.1f} {cy:.1f} {top + 6:.1f} {x:.1f} {y:.1f} {g:.1f}")
        shots.append(f"probe p_worst_{tag} {x:.1f} {y:.1f} {g + 3:.1f}")
    # Bridge abutments: both ends of the Jay Street bridge, from 25 m back on the
    # approach, plus a probe on the deck end.
    if JAY_STREET_BRIDGE in edges and graded.profiles[JAY_STREET_BRIDGE].kind == "bridge":
        prof = graded.profiles[JAY_STREET_BRIDGE]
        for tag, i, j in (
            ("a", 0, min(8, prof.s.size - 1)),
            ("b", -1, max(-9, -prof.s.size)),
        ):
            x, y = (float(v) for v in prof.xy[i])
            ux, uy = _unit(x - float(prof.xy[j][0]), y - float(prof.xy[j][1]))
            cx, cy = x + ux * 25.0 + uy * 4.0, y + uy * 25.0 - ux * 4.0
            shots.append(
                f"abutment_{tag} {cx:.1f} {cy:.1f} {ground(cx, cy) + 2.5:.1f} "
                f"{x:.1f} {y:.1f} {z_at(prof, i):.1f}"
            )
            shots.append(
                f"probe p_abutment_{tag} {x - ux * 3:.1f} {y - uy * 3:.1f} {z_at(prof, i) + 2:.1f}"
            )
        m = prof.s.size // 2
        mx, my = (float(v) for v in prof.xy[m])
        shots.append(
            f"jay_bridge_side {mx + 60:.1f} {my - 60:.1f} {z_at(prof, m) + 8:.1f} "
            f"{mx:.1f} {my:.1f} {z_at(prof, m):.1f}"
        )
    # The hill road west of the university: the steepest routed road there.
    ux0, uy0 = UNIVERSITY_DRIVE
    west = []
    for eid, e in edges.items():
        prof = graded.profiles[eid]
        cx, cy = prof.xy.mean(axis=0)
        if (
            e.highway in (*ROUTED, "service")
            and prof.kind == "graded"
            and prof.length > 60
            and ux0 - 900 < cx < ux0 - 50
            and abs(cy - uy0) < 500
        ):
            grade = abs(float(prof.z[-1] - prof.z[0])) / prof.length
            west.append((-grade, eid))
    if west:
        eid = sorted(west)[0][1]
        prof = graded.profiles[eid]
        edge_views("uni_hill", eid, prof.length / 2 - 15, 1.0)
        x, y, z, _ = at_s(prof, 5.0)
        tx, ty, tz, _ = at_s(prof, 60.0)
        shots.append(f"uni_hill_up {x:.1f} {y:.1f} {z + 1.6:.1f} {tx:.1f} {ty:.1f} {tz:.1f}")
    # Canopies (floating pieces seen by the owner): the courtyard cluster nearest the
    # university and the one near the Jay Street bridge.
    if building_set is not None:
        canopies = [b for b in building_set.buildings if b.type_class == "canopy"]
        for tag, (px, py) in (
            ("courtyard", (-990.0, 420.0)),
            ("jay_canopy", (876.0, 297.0)),
        ):
            near = sorted(
                canopies,
                key=lambda b: math.hypot(b.centroid[0] - px, b.centroid[1] - py),
            )
            if not near:
                continue
            bx, by = near[0].centroid
            cx, cy = bx + 18.0, by - 18.0
            shots.append(
                f"{tag} {cx:.1f} {cy:.1f} {ground(cx, cy) + 1.7:.1f} {bx:.1f} {by:.1f} "
                f"{ground(bx, by) + 2.5:.1f}"
            )
    return shots
