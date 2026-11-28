"""Shot groups for bridges and motorways (docs/spikes/21-bridges-and-motorways.md).

``bridges``: views picked from the layers, never from coordinates:

- the longest road deck over water: from the bank, from the deck, from below, from the
  side;
- every grade separation of a motorway over a vehicle road: from the road beneath and
  from the motorway, and a side view of the deck end (the abutment);
- the largest cluster of motorway links (the interchange) from the air;
- the first node where a motorway link joins a motorway (a merge), at driver height;
- each rail bed on a bridge, from the side and along it;
- the motorway's longest stretch on the ground: along the carriageway at driver height
  and from 30 m up (median and barriers);
- footbridges (pedestrian bridge edges), from the side.

``bridgedrive``: a car driven at speed over each kind of deck (river bridge, motorway
overpass, link deck) and under each motorway overpass along the road beneath, a car
pushed into a parapet at an angle, line tests from the deck through the parapet, and a
count of the cars on and under a deck.

Throwaway spike code: positions are game metres (z = real metres - datum).
"""

from __future__ import annotations

import math

import numpy as np

DRIVE_MODEL = 547
"""The car of the spike 19 drives (a Primo)."""
DRIVE_STEP_M = 3.0
FIRST_MAP_ID = 18631
MAP_TILES = 576
"""The map's first model id and tile count (as ``railway.FIRST_MAP_ID``) for sweeps."""


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    n = float(np.hypot(v[0], v[1]))
    return v / n if n > 1e-9 else np.array([1.0, 0.0])


def _at(xy: np.ndarray, z: np.ndarray, s_all: np.ndarray, s: float):
    s = min(max(s, 0.0), float(s_all[-1]))
    x = float(np.interp(s, s_all, xy[:, 0]))
    y = float(np.interp(s, s_all, xy[:, 1]))
    zz = float(np.interp(s, s_all, z))
    a, b = max(s - 1.0, 0.0), min(s + 1.0, float(s_all[-1]))
    t = _unit(
        (
            np.interp(b, s_all, xy[:, 0]) - np.interp(a, s_all, xy[:, 0]),
            np.interp(b, s_all, xy[:, 1]) - np.interp(a, s_all, xy[:, 1]),
        )
    )
    return x, y, zz, t, np.array([-t[1], t[0]])


def _stations(xy: np.ndarray) -> np.ndarray:
    return np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])


class _Lines:
    """A road edge extended through straight-on neighbours (so a drive can start before
    a short deck and end after it)."""

    def __init__(self, graph, graded) -> None:
        self.graph = graph
        self.graded = graded
        self.edges = {e.id: e for e in graph.edges}
        self.by_node: dict[str, list] = {}
        for e in graph.edges:
            if e.for_vehicles and e.id in graded.profiles:
                self.by_node.setdefault(e.start, []).append(e)
                self.by_node.setdefault(e.end, []).append(e)

    def _next(self, eid: str, node: str, d_in: np.ndarray):
        best = None
        for o in self.by_node.get(node, ()):
            if o.id == eid:
                continue
            q = self.graded.profiles[o.id]
            if o.start == node:
                v, xy, z = q.xy[min(2, len(q.xy) - 1)] - q.xy[0], q.xy, q.z
            elif o.end == node:
                v, xy, z = q.xy[max(-3, -len(q.xy))] - q.xy[-1], q.xy[::-1], q.z[::-1]
            else:
                continue
            c = float(np.dot(_unit(d_in), _unit(v)))
            if c > 0.8 and o.highway == self.edges[eid].highway:
                c += 1.0  # stay on the same class (a motorway, not its slip road)
            if best is None or c > best[0]:
                best = (c, o.id, xy, z)
        return best if best is not None and best[0] > 0.8 else None

    def line(self, eid: str, reach_m: float = 150.0):
        p = self.graded.profiles[eid]
        e = self.edges[eid]
        xy, z = p.xy.copy(), p.z.copy()
        # forward
        node, cur, d_in, run = e.end, eid, xy[-1] - xy[-3 if len(xy) > 2 else 0], 0.0
        for _ in range(6):
            nb = self._next(cur, node, d_in)
            if nb is None or run > reach_m:
                break
            _, oid, oxy, oz = nb
            xy = np.vstack([xy, oxy[1:]])
            z = np.concatenate([z, oz[1:]])
            run += float(_stations(oxy)[-1])
            o = self.edges[oid]
            node = o.end if o.start == node else o.start
            cur, d_in = oid, oxy[-1] - oxy[-3 if len(oxy) > 2 else 0]
        # backward
        node, cur, d_in, run = e.start, eid, p.xy[0] - p.xy[2 if len(p.xy) > 2 else -1], 0.0
        for _ in range(6):
            nb = self._next(cur, node, d_in)
            if nb is None or run > reach_m:
                break
            _, oid, oxy, oz = nb
            xy = np.vstack([oxy[::-1][:-1], xy])
            z = np.concatenate([oz[::-1][:-1], z])
            run += float(_stations(oxy)[-1])
            o = self.edges[oid]
            node = o.end if o.start == node else o.start
            cur, d_in = oid, oxy[-1] - oxy[-3 if len(oxy) > 2 else 0]
        return xy, z, _stations(xy)


def _lane_offset(edge) -> float:
    """Right lane centre from the path line (the game's 5.4 m lanes)."""
    if edge.oneway:
        return 2.7 if (edge.lanes_forward or 1) >= 2 else 0.0
    return 2.7


def _drive(name: str, xy, z, s_all, s0: float, s1: float, lane: float, speed: float, datum):
    pts = []
    for s in np.arange(s0, s1 + 0.01, DRIVE_STEP_M):
        x, y, _, _, n = _at(xy, z, s_all, float(s))
        pts.append((x - n[0] * lane, y - n[1] * lane))
    x0, y0 = pts[0]
    return [
        f"hold {name}_0 {x0:.1f} {y0:.1f} ground+1 1",
        f"vehicle {DRIVE_MODEL}",
        "control 1",
        f"drive {name} {speed:.0f} " + " ".join(f"{a:.1f} {b:.1f}" for a, b in pts),
        "control 0",
        "leave",
    ]


def bridge_shots(
    graph, graded, water, rail_build, datum: float, ground, structures=None
) -> tuple[list, list]:
    """(views, tests) for the ``bridges`` and ``bridgedrive`` groups."""
    views: list[str] = []
    tests: list[str] = ["hud 0"]
    if graph is None or graded is None:
        return views, tests
    lines = _Lines(graph, graded)
    edges = lines.edges
    profiles = graded.profiles

    def gz(x: float, y: float) -> float:
        return float(ground(x, y))

    def cam(name, x, y, z, lx, ly, lz, wait=None):
        views.append(
            f"{name} {x:.1f} {y:.1f} {z:.1f} {lx:.1f} {ly:.1f} {lz:.1f}"
            + (f" {wait}" if wait else "")
        )

    rects = () if water is None else water.rects

    def over(x: float, y: float):
        return next((r for r in rects if r.x0 <= x <= r.x1 and r.y0 <= y <= r.y1), None)

    decks = [e for e in graph.edges if e.bridge and e.for_vehicles and e.id in profiles]

    # 1. The longest road deck over water.
    river = None
    for e in sorted(decks, key=lambda e: e.id):
        p = profiles[e.id]
        mid = p.xy[len(p.xy) // 2]
        if over(float(mid[0]), float(mid[1])) and (river is None or p.length > river[1].length):
            river = (e, p)
    if river is not None:
        e, p = river
        xy, z, s = p.xy, p.z - datum, p.s
        L = float(s[-1])
        mx, my, mz, t, n = _at(xy, z, s, L / 2)
        level = over(mx, my).level_m - datum
        # along the river: the side that stays over water
        side = max(
            (n, -n),
            key=lambda d: sum(
                over(mx + d[0] * k, my + d[1] * k) is not None for k in (80, 150, 220)
            ),
        )
        bx, by, bz, _, _ = _at(xy, z, s, L * 0.08)
        vx, vy = bx + side[0] * 110, by + side[1] * 110
        cam("br_river_bank", vx, vy, max(gz(vx, vy), level) + 2.0, mx, my, mz - 4)
        cam("br_river_side", mx + side[0] * 260, my + side[1] * 260, mz + 12, mx, my, mz - 3)
        qx, qy, qz, _, qn = _at(xy, z, s, L * 0.25)
        lane = e.width_m / 2 - 1.5
        ex, ey, ez, _, _ = _at(xy, z, s, L * 0.75)
        cam(
            "br_river_deck",
            qx - qn[0] * lane,
            qy - qn[1] * lane,
            qz + 1.6,
            ex - qn[0] * lane,
            ey - qn[1] * lane,
            ez + 1.0,
        )
        ux, uy, uz, _, _ = _at(xy, z, s, L * 0.35)
        cam("br_river_below", ux + side[0] * 30, uy + side[1] * 30, level + 2.0, mx, my, mz - 2)
        tests += _drive(
            "bd_river",
            *lines.line(e.id, 120.0),
            *_span_of(lines, e, 60.0),
            _lane_offset(e),
            20,
            datum,
        )

    # 2. Motorway grade separations over vehicle roads.
    seps = [
        r
        for r in graded.separations
        if r.separation.lower_kind == "road"
        and r.separation.upper in edges
        and edges[r.separation.upper].highway in ("motorway", "trunk")
        and r.separation.lower in edges
    ]
    seps.sort(key=lambda r: (r.separation.lower, r.separation.upper))
    seen_lower: set[str] = set()
    for k, r in enumerate(seps[:6]):
        sp = r.separation
        up, lo = edges[sp.upper], edges[sp.lower]
        deck_z = r.deck_top - datum
        # from the road beneath: 35 m before the crossing, driver height, looking at it
        lxy, lz, ls = lines.line(sp.lower, 150.0)
        s_c = float(ls[int(np.hypot(lxy[:, 0] - sp.x, lxy[:, 1] - sp.y).argmin())])
        bx, by, bz, _, bn = _at(lxy, lz - datum, ls, s_c - 35)
        off = _lane_offset(lo)
        cam(
            f"br_over{k}_under",
            bx - bn[0] * off,
            by - bn[1] * off,
            bz + 1.6,
            sp.x,
            sp.y,
            deck_z - 2.5,
        )
        # from the motorway: 70 m before the deck
        uxy, uz, us = lines.line(sp.upper, 200.0)
        s_u = float(us[int(np.hypot(uxy[:, 0] - sp.x, uxy[:, 1] - sp.y).argmin())])
        ax, ay, az, _, an = _at(uxy, uz - datum, us, s_u - 70)
        fx, fy, fz, _, _ = _at(uxy, uz - datum, us, s_u + 40)
        off_u = _lane_offset(up)
        cam(
            f"br_over{k}_top",
            ax - an[0] * off_u,
            ay - an[1] * off_u,
            az + 1.6,
            fx - an[0] * off_u,
            fy - an[1] * off_u,
            fz + 1.0,
        )
        # side view of the deck: along the road beneath, 45 m out, 4 m up
        sx, sy, sz, _, _ = _at(lxy, lz - datum, ls, s_c + 45)
        cam(f"br_over{k}_side", sx, sy, sz + 4.0, sp.x, sp.y, deck_z - 3)
        if sp.lower not in seen_lower:
            seen_lower.add(sp.lower)
            # drive the road beneath, through the crossing
            tests += _drive(f"bd_under{k}", lxy, lz, ls, s_c - 60, s_c + 50, off, 18, datum)
            tests.append(f"cars bd_cars{k} 60 {sp.x:.1f} {sp.y:.1f}")
        # drive the motorway over the deck
        tests += _drive(f"bd_over{k}", uxy, uz, us, s_u - 90, s_u + 60, off_u, 28, datum)

    # 3. The interchange from the air: the largest cluster of motorway links.
    links = [e for e in graph.edges if e.highway in ("motorway_link", "trunk_link")]
    if links:
        parent = {e.id: e.id for e in links}

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        at_node: dict[str, list[str]] = {}
        for e in links:
            at_node.setdefault(e.start, []).append(e.id)
            at_node.setdefault(e.end, []).append(e.id)
        for ids in at_node.values():
            for a in ids[1:]:
                parent[find(a)] = find(ids[0])
        groups: dict[str, list] = {}
        for e in links:
            groups.setdefault(find(e.id), []).append(e)
        ranked = sorted(
            groups.values(), key=lambda g: (-sum(x.length for x in g), min(x.id for x in g))
        )
        for j, big in enumerate(ranked[:2]):
            pts = np.concatenate([np.asarray(x.points) for x in big])
            cx, cy = (float(v) for v in pts.mean(axis=0))
            cz = gz(cx, cy)
            cam(f"br_interchange{j}_air", cx, cy - 170, cz + 130, cx, cy, cz)
            cam(f"br_interchange{j}_low", cx + 180, cy - 180, cz + 60, cx, cy, cz)

    # 4. A merge: a link ending on a motorway node where a motorway continues.
    merge = None
    for e in sorted(links, key=lambda e: e.id):
        node = e.end
        mws = [o for o in lines.by_node.get(node, ()) if o.highway in ("motorway", "trunk")]
        outs = [o for o in mws if o.start == node]
        ins = [o for o in mws if o.end == node]
        if outs and ins and e.oneway:
            merge = (e, outs[0])
            break
    if merge is not None:
        e, out = merge
        p = profiles[e.id]
        exy, ez, es = lines.line(e.id, 0.0)
        # the end of the link inside the extended line
        s_n = float(es[int(np.hypot(exy[:, 0] - p.xy[-1][0], exy[:, 1] - p.xy[-1][1]).argmin())])
        bx, by, bz, _, _ = _at(exy, ez - datum, es, s_n - 45)
        q = profiles[out.id]
        oxy, oz, os_ = q.xy, q.z - datum, q.s
        fx, fy, fz, _, _ = _at(oxy, oz, os_, min(50.0, float(os_[-1])))
        cam("br_merge_driver", bx, by, bz + 1.5, fx, fy, fz + 1.0)
        mx, my, mz, _, mn = _at(oxy, oz, os_, min(15.0, float(os_[-1])))
        cam("br_merge_air", mx + mn[0] * 45, my + mn[1] * 45, mz + 35, mx, my, mz)

    # 5. Rail beds on bridges.
    if rail_build is not None:
        half = 2950.0
        beds = [
            b
            for b in (rail_build.beds or rail_build.plan.beds)
            if b.bridge
            and len(b.points) >= 2
            and all(abs(c) < half for p_ in b.points for c in p_[:2])
        ]
        for j, b in enumerate(sorted(beds, key=lambda b: b.id)[:3]):
            pts = np.asarray(b.points, dtype=float)
            xy, z = pts[:, :2], pts[:, 2] - datum
            s = _stations(xy)
            mx, my, mz, t, n = _at(xy, z, s, float(s[-1]) / 2)
            vx, vy = mx + n[0] * 40, my + n[1] * 40
            cam(f"br_rail{j}_side", vx, vy, max(gz(vx, vy), mz - 8) + 3, mx, my, mz - 1)
            ax, ay, az, _, _ = _at(xy, z, s, 0.0)
            cam(f"br_rail{j}_along", ax - t[0] * 25, ay - t[1] * 25, az + 2.5, mx, my, mz)

    # 6. The motorway's longest edge on the ground: median and barriers.
    mw = [
        e
        for e in graph.edges
        if e.highway in ("motorway", "trunk") and not e.bridge and e.id in profiles
    ]
    if mw:
        e = max(mw, key=lambda e: (profiles[e.id].length, e.id))
        p = profiles[e.id]
        xy, z, s = p.xy, p.z - datum, p.s
        L = float(s[-1])
        mx, my, mz, t, n = _at(xy, z, s, L / 2)
        # the median side: towards the other carriageway (nearest other motorway point)
        other = min(
            (
                (
                    float(
                        np.min(np.hypot(profiles[o.id].xy[:, 0] - mx, profiles[o.id].xy[:, 1] - my))
                    ),
                    o.id,
                )
                for o in mw
                if o.id != e.id
            ),
            default=None,
        )
        med = n
        if other is not None:
            q = profiles[other[1]]
            k_ = int(np.hypot(q.xy[:, 0] - mx, q.xy[:, 1] - my).argmin())
            if float(np.dot(q.xy[k_] - (mx, my), n)) < 0:
                med = -n
        off = e.width_m / 2 - 1.2
        fx, fy, fz, _, _ = _at(xy, z, s, L / 2 + 70)
        cam(
            "br_median_driver",
            mx + med[0] * off,
            my + med[1] * off,
            mz + 1.4,
            fx + med[0] * off,
            fy + med[1] * off,
            fz + 0.8,
        )
        cam(
            "br_median_air",
            mx - t[0] * 40 - med[0] * 20,
            my - t[1] * 40 - med[1] * 20,
            mz + 30,
            mx + med[0] * 7,
            my + med[1] * 7,
            mz,
        )
        cam(
            "br_mway_shoulder",
            mx - med[0] * (e.width_m / 2 + 2.5),
            my - med[1] * (e.width_m / 2 + 2.5),
            mz + 1.7,
            fx - med[0] * 3,
            fy - med[1] * 3,
            fz + 0.5,
        )

    # 7. Footbridges (pedestrian bridge edges), side view.
    foot = [e for e in graph.edges if e.bridge and not e.for_vehicles and e.length > 8]
    for j, e in enumerate(sorted(foot, key=lambda e: (-e.length, e.id))[:2]):
        pts = np.asarray(e.points, dtype=float)
        s = _stations(pts)
        zz = np.array([gz(float(x), float(y)) for x, y in pts])
        mx, my, mz, t, n = _at(pts, zz, s, float(s[-1]) / 2)
        cam(f"br_foot{j}", mx + n[0] * 35, my + n[1] * 35, mz + 6, mx, my, mz + 2)

    # Frame rate along the motorway (guardrails, overpasses): its longest run of edges
    # on the ground, 12 m over the ground, 1 km in 24 s.
    if mw:
        e = max(mw, key=lambda e: (profiles[e.id].length, e.id))
        xy, z, s = lines.line(e.id, 600.0)
        L = float(s[-1])
        a_ = _at(xy, z, s, max(L / 2 - 500.0, 0.0))
        b_ = _at(xy, z, s, min(L / 2 + 500.0, L))
        views.append(
            f"sweep br_sweep_mway {a_[0]:.1f} {a_[1]:.1f} -12 {b_[0]:.1f} {b_[1]:.1f} -12 "
            f"24 3000 {FIRST_MAP_ID} {MAP_TILES}"
        )

    # A bridge lamp close up: from the deck 18 m before it, and from the side 30 m out.
    if structures is not None and structures.lamps:
        lamp = structures.lamps[len(structures.lamps) // 2]
        p = profiles.get(lamp.bridge)
        if p is not None:
            k = int(np.hypot(p.xy[:, 0] - lamp.x, p.xy[:, 1] - lamp.y).argmin())
            lx, ly, lz, t, n = _at(p.xy, p.z - datum, p.s, float(p.s[k]) - 18.0)
            cam("br_lamp_deck", lx, ly, lz + 1.6, lamp.x, lamp.y, lamp.z - datum + 3.0)
            out = np.array([lamp.x - p.xy[k][0], lamp.y - p.xy[k][1]])
            out = out / max(float(np.hypot(*out)), 1e-6)
            cam(
                "br_lamp_side",
                lamp.x + out[0] * 30,
                lamp.y + out[1] * 30,
                lamp.z - datum + 2.0,
                lamp.x,
                lamp.y,
                lamp.z - datum + 2.0,
            )

    # Night views of the river bridge (its lamps) and the first overpass.
    night = [
        v
        for v in views
        if v.split()[0] in ("br_river_side", "br_river_deck", "br_over0_top", "br_lamp_deck")
    ]
    if night:
        views.append("clock 0")
        views += [f"night_{v}" for v in night]
        views.append("clock 12")

    # Parapet tests on the longest motorway deck that is not over water (a car pushed
    # into the parapet at 30 degrees, line tests across the deck edge at 0.4, 1, 2 m).
    over_road = [r for r in seps]
    if over_road:
        sp = over_road[0].separation
        e = edges[sp.upper]
        p = profiles[e.id]
        L = float(p.s[-1])
        mx, my, mz, t, n = _at(p.xy, p.z - datum, p.s, L / 2)
        heading = math.degrees(math.atan2(-t[0], t[1])) % 360.0
        # 30 degrees towards the right edge
        h_push = (heading - 30.0) % 360.0
        bx, by, _, _, _ = _at(p.xy, p.z - datum, p.s, max(L / 2 - 18, 0.0))
        # A launch (speed set for 250 ms, then free physics) at 25 m/s, 30 degrees
        # into the parapet; then the same with the speed forced throughout (18 m/s).
        tests += [
            f"hold bd_push_0 {bx:.1f} {by:.1f} {mz + 1.5:.1f} 1",
            f"vehicle {DRIVE_MODEL}",
            f"push bd_launch {h_push:.1f} -25 4",
            "leave",
            f"hold bd_push_1 {bx:.1f} {by:.1f} {mz + 1.5:.1f} 1",
            f"vehicle {DRIVE_MODEL}",
            f"push bd_push {h_push:.1f} 18 4",
            "leave",
            f"rays bd_rays {mx:.1f} {my:.1f} {mz + 0.2:.1f} "
            f"{(heading - 90.0) % 360.0:.1f} 15 30 15",
        ]
    if river is not None:
        e, p = river
        L = float(p.s[-1])
        mx, my, mz, t, n = _at(p.xy, p.z - datum, p.s, L / 2)
        heading = math.degrees(math.atan2(-t[0], t[1])) % 360.0
        bx, by, bz, _, _ = _at(p.xy, p.z - datum, p.s, L / 2 - 18)
        tests += [
            f"hold bd_launch_river_0 {bx:.1f} {by:.1f} {bz + 1.5:.1f} 1",
            f"vehicle {DRIVE_MODEL}",
            f"push bd_launch_river {(heading - 30.0) % 360.0:.1f} -25 4",
            "leave",
        ]
    if mw:
        e = max(mw, key=lambda e: (profiles[e.id].length, e.id))
        p = profiles[e.id]
        L = float(p.s[-1])
        mx, my, mz, t, n = _at(p.xy, p.z - datum, p.s, L / 2)
        heading = math.degrees(math.atan2(-t[0], t[1])) % 360.0
        bx, by, bz, _, _ = _at(p.xy, p.z - datum, p.s, L / 2 - 20)
        # towards the median side found above (med is a unit vector across)
        side = 1.0 if float(np.dot(med, np.array([-t[1], t[0]]))) > 0 else -1.0
        tests += [
            f"hold bd_launch_median_0 {bx:.1f} {by:.1f} {bz + 1.5:.1f} 1",
            f"vehicle {DRIVE_MODEL}",
            f"push bd_launch_median {(heading + side * 20.0) % 360.0:.1f} -25 4",
            "leave",
        ]
    tests.append("hud 1")
    return views, tests


def _span_of(lines: _Lines, edge, margin: float) -> tuple[float, float]:
    """Stations (in the extended line of ``edge``) from ``margin`` before the deck to
    ``margin`` after it."""
    xy, _, s = lines.line(edge.id, 120.0)
    p = lines.graded.profiles[edge.id]
    a = float(s[int(np.hypot(xy[:, 0] - p.xy[0][0], xy[:, 1] - p.xy[0][1]).argmin())])
    b = float(s[int(np.hypot(xy[:, 0] - p.xy[-1][0], xy[:, 1] - p.xy[-1][1]).argmin())])
    lo, hi = min(a, b), max(a, b)
    return max(lo - margin, 0.0), min(hi + margin, float(s[-1]))
