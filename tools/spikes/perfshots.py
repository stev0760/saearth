"""The ``perf`` shot group: the before and after views of docs/spikes/27-performance-and-
distance.md, found from the layers of the build by rule (no place coordinates).

- the four standard sweeps (``business.cost_shots``) and the same sweeps' render-list
  counts (the plugin logs them);
- the town from street level in the four tiles with the most buildings;
- the wooded hills from town, from the motorway and from the air at three heights, the
  aerial views flown twice: free camera with the player on foot, then in a helicopter
  (the game stops asking for detailed models with the player in a vehicle high above
  the ground: ``CRenderer::ms_bInTheSky``);
- the longest bridge and the largest buildings from 300, 600 and 1500 m;
- the near-to-far hand-over along the road with the most forest beside it.

Throwaway spike code like the rest of tools/spikes.
"""

from __future__ import annotations

import math

import numpy as np
from saearth.build.glue import business
from saearth.model import coords

HELICOPTER = 487
"""A stock helicopter model id (the aerial check flown in a vehicle)."""
EYE_M = 1.8
HALF = coords.CORE_HALF_M - 60.0
MAX_Z = 520.0
"""Fixed cameras much above this game height photograph only sky (STATUS, known
problems)."""


def _view(name, x, y, z, lx, ly, lz) -> str:
    return f"{name} {x:.1f} {y:.1f} {z:.1f} {lx:.1f} {ly:.1f} {lz:.1f}"


def _clip(x: float, y: float) -> tuple[float, float]:
    return min(max(x, -HALF), HALF), min(max(y, -HALF), HALF)


def _segments(road_graph, classes=None, bridges=False):
    a, b, ids = [], [], []
    for e in road_graph.edges:
        if not e.for_vehicles or e.tunnel or (e.bridge and not bridges):
            continue
        if classes is not None and e.highway not in classes:
            continue
        pts = np.asarray(e.points, dtype=float)
        a.append(pts[:-1])
        b.append(pts[1:])
        ids += [e.id] * (len(pts) - 1)
    if not a:
        return np.zeros((0, 2)), np.zeros((0, 2)), []
    return np.concatenate(a), np.concatenate(b), ids


def _nearest(segs, x, y):
    a, b, _ = segs
    if len(a) == 0:
        return None, None
    d = b - a
    ll = np.maximum((d**2).sum(axis=1), 1e-9)
    t = np.clip(((x - a[:, 0]) * d[:, 0] + (y - a[:, 1]) * d[:, 1]) / ll, 0, 1)
    p = a + d * t[:, None]
    k = int(np.argmin(np.hypot(p[:, 0] - x, p[:, 1] - y)))
    return p[k], d[k] / math.sqrt(ll[k])


def town_streets(building_set, road_graph, ground) -> list[str]:
    """Street level in the four tiles holding the most building footprints: 2 m over
    the road nearest the tile's building centroid, looking 70 m along it."""
    if building_set is None or road_graph is None:
        return []
    count: dict[int, list[tuple[float, float]]] = {}
    for b in building_set.buildings:
        x, y = b.centroid
        count.setdefault(coords.tile_index(x, y), []).append((x, y))
    best = sorted(count, key=lambda t: (-len(count[t]), t))[:4]
    segs = _segments(
        road_graph, {"primary", "secondary", "tertiary", "residential", "unclassified"}
    )
    out = []
    for k, t in enumerate(best):
        cx, cy = np.mean(np.asarray(count[t]), axis=0)
        p, d = _nearest(segs, cx, cy)
        if p is None:
            continue
        q = p + d * 70.0
        out.append(
            _view(f"perf_street{k}", p[0], p[1], ground(*p) + EYE_M, q[0], q[1], ground(*q) + 2.0)
        )
    return out


def _forest_target(stands, prop_features, heights_shape, spacing):
    """The densest 250 m tile of stand trees nearest the map centre among the densest
    tenth: (x, y)."""
    if stands is None or len(stands) == 0:
        return None
    tiles = np.bincount(stands.tile, minlength=coords.TILE_COUNT)
    cut = np.percentile(tiles[tiles > 0], 90)
    good = [t for t in range(coords.TILE_COUNT) if tiles[t] >= cut]
    centres = {t: coords.tile_bounds(t) for t in good}
    t = min(
        good,
        key=lambda i: (
            math.hypot(
                (centres[i].min_x + centres[i].max_x) / 2, (centres[i].min_y + centres[i].max_y) / 2
            ),
            i,
        ),
    )
    sel = stands.tile == t
    return float(stands.x[sel].mean()), float(stands.y[sel].mean())


def woods(stands, prop_features, heights, spacing, ground, road_graph, places) -> list[str]:
    target = _forest_target(stands, prop_features, heights.shape, spacing)
    if target is None:
        return []
    wx, wy = target
    wz = ground(wx, wy)
    out = []
    town = next((p.split() for p in places if p.split()[:1] == ["downtown"]), None)
    if town is not None:
        tx, ty = float(town[1]), float(town[2])
        out.append(_view("perf_woods_from_town", tx, ty, ground(tx, ty) + 30.0, wx, wy, wz + 20))
    if road_graph is not None:
        segs = _segments(road_graph, {"motorway", "trunk"})
        p, _ = _nearest(segs, wx, wy)
        if p is not None:
            out.append(
                _view("perf_woods_from_motorway", p[0], p[1], ground(*p) + 3.0, wx, wy, wz + 20)
            )
    # From the air: 1.5 km out on the line from the map centre, three heights.
    norm = math.hypot(wx, wy)
    ux, uy = (wx / norm, wy / norm) if norm > 1 else (0.0, 1.0)
    ex, ey = _clip(wx - ux * 1500.0, wy - uy * 1500.0)
    for h in (120, 300, 450):
        ez = min(ground(ex, ey) + h, MAX_Z + 200.0)
        out.append(_view(f"perf_woods_air{h}", ex, ey, ez, wx, wy, wz))
    return out


def aerial_sweeps(stands, prop_features, heights, spacing, ground, first_id, tiles) -> list[str]:
    """Straight flights towards the woods at 150 and 350 m over the start point's
    ground, first with the player on foot (free camera), then in a helicopter."""
    target = _forest_target(stands, prop_features, heights.shape, spacing)
    if target is None:
        return []
    wx, wy = target
    norm = math.hypot(wx, wy)
    ux, uy = (wx / norm, wy / norm) if norm > 1 else (0.0, 1.0)
    x0, y0 = _clip(wx - ux * 1800.0, wy - uy * 1800.0)
    x1, y1 = _clip(wx - ux * 200.0, wy - uy * 200.0)
    lines = []
    for mode in ("foot", "heli"):
        if mode == "heli":
            lines.append(f"vehicle {HELICOPTER}")
        for h in (150, 350):
            z = ground(x0, y0) + h
            lines.append(
                f"sweep perf_air_{mode}{h} {x0:.0f} {y0:.0f} {z:.0f} {x1:.0f} {y1:.0f} {z:.0f} "
                f"12 2000 {first_id} {tiles}"
            )
        if mode == "heli":
            lines.append("leave")
    return lines


def distance_views(structures, road_graph, building_set, meshes, ground) -> list[str]:
    """The longest bridge deck and the two largest buildings from 300, 600 and 1500 m,
    the eye 40 m over its ground (inside the core), on the side towards the centre."""
    targets = []
    lamps = list(getattr(structures, "lamps", ()) or ())
    if lamps:
        # The longest lit bridge: the bridge with the most stock lamps on its parapets.
        by: dict[str, list] = {}
        for lamp in lamps:
            by.setdefault(lamp.bridge, []).append(lamp)
        best = max(sorted(by), key=lambda b: len(by[b]))
        xs = [lamp.x for lamp in by[best]]
        ys = [lamp.y for lamp in by[best]]
        targets.append(("litbridge", float(np.mean(xs)), float(np.mean(ys)), 2.0))
    if building_set is not None and meshes is not None:
        by_id = {b.id: b for b in building_set.buildings}
        scored = []
        for s in getattr(meshes, "standing", ()):
            b = by_id.get(s.id)
            if b is None:
                continue
            height = float(s.top_z - s.ground_min_z)
            scored.append((-(b.area_m2 * max(height, 3.0)), b.id, b.centroid, height))
        for _, _, (x, y), h in sorted(scored)[:2]:
            targets.append((f"bld{len(targets)}", float(x), float(y), h / 2))
    out = []
    for name, x, y, up in targets:
        norm = math.hypot(x, y)
        ux, uy = (x / norm, y / norm) if norm > 50 else (0.0, 1.0)
        for d in (300, 600, 1500):
            ex, ey = _clip(x - ux * d, y - uy * d)
            gz = ground(ex, ey)
            out.append(
                _view(f"perf_{name}_{d}m", ex, ey, min(gz + 40.0, MAX_Z), x, y, ground(x, y) + up)
            )
    return out


def forest_road(road_graph, stands, ground) -> list[str]:
    """Along the road segment with the most stand trees within 60 m: from 2.5 m over
    the road looking 400 m ahead, and from 40 m up looking the same way."""
    if road_graph is None or stands is None or len(stands) == 0:
        return []
    segs = _segments(road_graph)
    a, b, _ = segs
    if len(a) == 0:
        return []
    cell = 60.0
    keys = np.floor(stands.x / cell).astype(np.int64) * 100003 + np.floor(stands.y / cell).astype(
        np.int64
    )
    uniq, counts = np.unique(keys, return_counts=True)
    density = dict(zip(uniq.tolist(), counts.tolist(), strict=True))
    mid = (a + b) / 2
    length = np.hypot(*(b - a).T)
    score = np.array(
        [
            density.get(math.floor(x / cell) * 100003 + math.floor(y / cell), 0) if ln > 5 else 0
            for (x, y), ln in zip(mid, length, strict=True)
        ]
    )
    k = int(np.argmax(score))
    p = mid[k]
    d = (b[k] - a[k]) / max(float(length[k]), 1e-6)
    q = p + d * 400.0
    q = np.asarray(_clip(*q))
    return [
        _view("perf_forestroad_low", p[0], p[1], ground(*p) + 2.5, q[0], q[1], ground(*q) + 5),
        _view("perf_forestroad_high", p[0], p[1], ground(*p) + 40.0, q[0], q[1], ground(*q)),
        f"sweep perf_forestroad_sweep {p[0]:.0f} {p[1]:.0f} -25 {q[0]:.0f} {q[1]:.0f} -25 12 1500 "
        "{first_id} {tiles}",
    ]


def perf_shots(layers, places, first_id, tiles) -> list[str]:
    ground = layers["ground_bilinear"]
    heights = layers["heights"]
    stands = layers.get("stands")
    lines = ["clock 12", "hud 0"]
    lines += business.cost_shots(first_id, tiles)[2:]
    lines += town_streets(layers["building_set"], layers["road_graph"], ground)
    lines += woods(
        stands, layers["prop_features"], heights, 12.5, ground, layers["road_graph"], places
    )
    lines += distance_views(
        layers["structures"],
        layers["road_graph"],
        layers["building_set"],
        layers["building_meshes"],
        ground,
    )
    lines += [
        s.format(first_id=first_id, tiles=tiles)
        for s in forest_road(layers["road_graph"], stands, ground)
    ]
    lines += aerial_sweeps(stands, layers["prop_features"], heights, 12.5, ground, first_id, tiles)
    lines += collision_checks(stands, layers.get("scape"), ground)
    return lines


def collision_checks(stands, scape, ground) -> list[str]:
    """Collision after the split by kind: a trunk box of the forest model (line tests
    at a stand tree from 4 m south, looking north) and the kerb of the street model
    (vertical line tests across a paved collision face, both ways)."""
    out = []
    if stands is not None and len(stands):
        k = int(np.flatnonzero(stands.collide)[len(stands) // 2])
        x, y = float(stands.x[k]), float(stands.y[k])
        out.append(f"rays perf_trunk {x:.1f} {y - 4.0:.1f} ground 0 8 0 15")
    if scape is not None:
        from saearth.generate.surfaces import Surface

        def from_centre(c):  # type: ignore[no-untyped-def]
            b = coords.tile_bounds(c.tile)
            return (math.hypot(b.min_x + b.max_x, b.min_y + b.max_y), c.tile)

        # The paved collision nearest the map centre: a kerbed sidewalk in town.
        for t in sorted(scape.structures.collision.values(), key=from_centre):
            sel = np.flatnonzero(t.surfaces == int(Surface.PAVED))
            if sel.size == 0:
                continue
            c = t.positions[t.triangles[sel[len(sel) // 2]]].mean(axis=0)
            x, y = float(c[0]), float(c[1])
            out += [
                f"hold perf_kerb {x:.1f} {y:.1f} ground 2 freeze",
                f"zline perf_kerb_x {x - 6:.1f} {y:.1f} {x + 6:.1f} {y:.1f} 0.25",
                f"zline perf_kerb_y {x:.1f} {y - 6:.1f} {x:.1f} {y + 6:.1f} 0.25",
            ]
            break
    return out
