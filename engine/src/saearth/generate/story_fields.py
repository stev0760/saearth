"""Story terrain on farmland (docs/research/terrain-missions.md): the kinds ``crop`` and
``field_course`` of ``saearth.generate.story_terrain``, found inside the fields the
build itself lays out (``saearth.generate.farmland``: mapped fields and land-cover
fields, by the map's biome), away from everything that stands in a field.

- ``crop``: a crop field with spots for hay stacks to burn (each well inside the field,
  far from its edge, buildings, roads, water, trees, poles and mapped barriers), the
  street point a person walks in from, and the road and track points the field owner's
  men come from.
- ``field_course``: a loop of checkpoints inside one field (crop, pasture or meadow) a
  car can drive round: every leg keeps a lane clear of the field's edge (where the build
  puts fences, hedges and tree lines), of other fields' edges, mapped barriers, power
  lines, railways, ditches, roads, buildings, water and trees, on gentle ground; with
  the street point a person walks in from to the start.

Strict on purpose: a course that crosses a fence line or a ditch is a broken mission,
so every field outline counts as a fence (whether the build fences that side or not)
and a course never leaves its field. The walk in from the street may climb a rail fence
(1.2 m) but never crosses a hedge, a mapped barrier, a ditch, water or a building.

Deterministic: fields by id, choices by position and a SHA-256 of the field id. Map
data is data (rule 10): no name or tag is kept, only ids and positions.

What this cannot know: a field deleted by hand or a build with farmland or land cover
switched off after the scan (the layer is found again only when the finder changes or
the scan is run again), and the kit's budget thinning (it only ever builds fewer
fences, never more).
"""

from __future__ import annotations

import hashlib
import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

__all__ = ["FarmGround", "find_courses", "find_crops"]

F64 = NDArray[np.float64]
B = NDArray[np.bool_]

COURSE_USES = ("crop", "pasture", "meadow")
"""Field uses a car may race round (an orchard is full of trees)."""
WALK_SAMPLE_M = 4.0


@dataclass(frozen=True, eq=False)
class FarmGround:
    """What the build puts on and around its fields, in the map's local metres (the
    caller reads it from the cache the way the build does,
    ``saearth.api.storyterrain``)."""

    biome: str = ""
    fields: tuple[tuple[str, str, tuple[F64, ...]], ...] = ()
    """(id, use, rings) of every field of the build's farm layout, by id."""
    hedges: tuple[F64, ...] = ()
    """Field sides the build makes hedges (no one climbs them)."""
    trees: F64 | None = None
    """(n, 2) field-edge and orchard tree points."""
    barriers: tuple[tuple[str, F64], ...] = ()
    """(kind, polyline) of mapped barriers and power lines (the kit's lines)."""
    posts: F64 | None = None
    """(n, 2) mapped poles, towers and other kit points, and the props' points (trees,
    lamps, signs)."""
    rows: tuple[F64, ...] = ()
    """Mapped tree rows."""
    rails: tuple[F64, ...] = ()
    """Railways and mapped ditches and drains."""
    water_lines: tuple[tuple[F64, float], ...] = ()
    """(centre line, half width) of mapped streams and rivers."""
    areas: tuple[tuple[F64, ...], ...] = ()
    """Rings of mapped areas that hold things (woods, scrub, cemeteries, parks, sports
    grounds, car parks)."""


def _h(*parts: object) -> int:
    return int.from_bytes(hashlib.sha256("|".join(map(str, parts)).encode()).digest()[:8], "big")


def _r1(v: float) -> float:
    return round(float(v), 1)


def _bbox(rings: Sequence[F64]) -> tuple[float, float, float, float]:
    allp = np.concatenate([np.asarray(r, dtype=np.float64) for r in rings])
    return (
        float(allp[:, 0].min()),
        float(allp[:, 1].min()),
        float(allp[:, 0].max()),
        float(allp[:, 1].max()),
    )


def _meets(
    a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float
) -> bool:
    return not (a[2] < b[0] - pad or a[0] > b[2] + pad or a[3] < b[1] - pad or a[1] > b[3] + pad)


def _closed(ring: F64) -> F64:
    r = np.asarray(ring, dtype=np.float64)
    return np.vstack([r, r[:1]]) if len(r) >= 2 else r


def _area(rings: Sequence[F64]) -> float:
    total = 0.0
    for r in rings:
        r = np.asarray(r, dtype=np.float64)
        if len(r) >= 3:
            x, y = r[:, 0], r[:, 1]
            total += 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))
    return abs(total)


def _heading(a: Sequence[float], b: Sequence[float]) -> float:
    """Game heading (0 north, 90 west) from a towards b."""
    return round(math.degrees(math.atan2(-(b[0] - a[0]), b[1] - a[1])) % 360.0, 1)


# ---- the field raster -----------------------------------------------------------------


@dataclass
class _Raster:
    x0: float
    y0: float
    cell: float
    inside: B
    """Cell centres inside the field."""
    edge_d: F64
    """Metres to the nearest line that stops a car: any field's outline, a hedge, a
    mapped barrier or power line, a railway or ditch."""
    build_d: F64
    other_d: F64
    """Metres to a road or path, water, a tree, a post, a wood or a mapped area that
    holds things."""
    slope: F64
    on_map: B

    def at(self, x: Any, y: Any) -> tuple[NDArray[np.int64], NDArray[np.int64], B]:
        c = np.floor((np.asarray(x, dtype=np.float64) - self.x0) / self.cell).astype(np.int64)
        r = np.floor((np.asarray(y, dtype=np.float64) - self.y0) / self.cell).astype(np.int64)
        rows, cols = self.inside.shape
        ok = (r >= 0) & (r < rows) & (c >= 0) & (c < cols)
        return np.clip(r, 0, rows - 1), np.clip(c, 0, cols - 1), ok

    def xy(self, r: Any, c: Any) -> tuple[F64, F64]:
        return (
            np.asarray(self.x0 + (np.asarray(c) + 0.5) * self.cell, dtype=np.float64),
            np.asarray(self.y0 + (np.asarray(r) + 0.5) * self.cell, dtype=np.float64),
        )


def _raster(fid: str, rings: Sequence[F64], inputs: Any, s: Any, cfg: Mapping[str, Any]) -> _Raster:
    from saearth.generate._propfeatures import fill_even_odd
    from saearth.generate.story_terrain import distance
    from saearth.generate.surfaces import line_cells

    farm: FarmGround = inputs.farm
    cell = float(cfg["cell_m"])
    pad = float(cfg["pad_m"])
    bx0, by0, bx1, by1 = _bbox(rings)
    x0 = math.floor((bx0 - pad) / cell) * cell
    y0 = math.floor((by0 - pad) / cell) * cell
    nc = math.ceil((bx1 + pad - x0) / cell)
    nr = math.ceil((by1 + pad - y0) / cell)
    shape = (nr, nc)
    box = (x0, y0, x0 + nc * cell, y0 + nr * cell)
    origin = (x0, y0)
    inside = fill_even_odd(
        [np.asarray(r, dtype=np.float64) for r in rings], x0 + cell / 2, y0 + cell / 2, cell, shape
    )

    def near(line: F64) -> bool:
        line = np.asarray(line, dtype=np.float64)
        if len(line) < 2:
            return False
        return _meets(
            (
                float(line[:, 0].min()),
                float(line[:, 1].min()),
                float(line[:, 0].max()),
                float(line[:, 1].max()),
            ),
            box,
            10.0,
        )

    edge_lines: list[tuple[F64, float]] = []
    for _, _, frings in farm.fields:
        if _meets(_bbox(frings), box, 10.0):
            edge_lines += [(_closed(r), 0.0) for r in frings if len(r) >= 2]
    edge_lines += [(np.asarray(h, dtype=np.float64), 0.0) for h in farm.hedges if near(h)]
    edge_lines += [(np.asarray(b, dtype=np.float64), 0.0) for _, b in farm.barriers if near(b)]
    edge_lines += [(np.asarray(b, dtype=np.float64), 1.0) for b in farm.rails if near(b)]
    edge = line_cells(edge_lines, origin, cell, shape) if edge_lines else np.zeros(shape, bool)

    builds = [
        np.asarray(b, dtype=np.float64)
        for b in inputs.buildings
        if len(b) >= 3 and near(np.asarray(b, dtype=np.float64))
    ]
    built = np.zeros(shape, dtype=bool)
    if builds:
        built |= fill_even_odd(builds, x0 + cell / 2, y0 + cell / 2, cell, shape)
        built |= line_cells([(_closed(b), 0.0) for b in builds], origin, cell, shape)

    other_lines: list[tuple[F64, float]] = []
    graph = inputs.graph
    for e in sorted(getattr(graph, "edges", ()) if graph is not None else (), key=lambda e: e.id):
        pts = np.asarray(e.points, dtype=np.float64)
        if len(pts) >= 2 and near(pts):
            other_lines.append((pts, max(1.0, float(e.width_m) / 2.0)))
    other_lines += [
        (np.asarray(p, dtype=np.float64), max(1.0, float(w)))
        for p, w in farm.water_lines
        if near(p)
    ]
    other_lines += [(np.asarray(r, dtype=np.float64), 2.0) for r in farm.rows if near(r)]
    other = line_cells(other_lines, origin, cell, shape) if other_lines else np.zeros(shape, bool)
    for spots in (farm.trees, farm.posts):
        if spots is None or len(spots) == 0:
            continue
        p: F64 = np.asarray(spots, dtype=np.float64)
        c = np.floor((p[:, 0] - x0) / cell).astype(np.int64)
        r = np.floor((p[:, 1] - y0) / cell).astype(np.int64)
        ok = (r >= 0) & (r < nr) & (c >= 0) & (c < nc)
        other[r[ok], c[ok]] = True
    held = [a for a in farm.areas if _meets(_bbox(a), box, 10.0)]
    for a in held:
        other |= fill_even_odd(
            [np.asarray(r, dtype=np.float64) for r in a], x0 + cell / 2, y0 + cell / 2, cell, shape
        )
    # The finder grid's woods (mapped and land cover) and water, at each cell centre.
    g = s.g
    cxs = x0 + (np.arange(nc) + 0.5) * cell
    cys = y0 + (np.arange(nr) + 0.5) * cell
    gc = np.clip(np.round((cxs - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
    gr = np.clip(np.round((cys - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
    other |= (s.wood | s.water)[np.ix_(gr, gc)]
    slope = g.slope[np.ix_(gr, gc)]
    on_map = s.inside[np.ix_(gr, gc)]
    return _Raster(
        x0,
        y0,
        cell,
        inside,
        distance(edge, cell, float(cfg["edge_reach_m"])),
        distance(built, cell, float(cfg["edge_reach_m"])),
        distance(other, cell, float(cfg["edge_reach_m"])),
        np.asarray(slope, dtype=np.float64),
        np.asarray(on_map, dtype=bool),
    )


# ---- the walk in ------------------------------------------------------------------------


@dataclass
class _Walls:
    """Segments a person on foot cannot cross: hedges, mapped barriers (not guard
    rails), ditches and streams."""

    a: F64
    b: F64

    @classmethod
    def of(cls, farm: FarmGround) -> _Walls:
        lines: list[F64] = [np.asarray(h, dtype=np.float64) for h in farm.hedges]
        lines += [
            np.asarray(b, dtype=np.float64)
            for kind, b in farm.barriers
            if kind not in ("guard_rail", "power_line")
        ]
        lines += [np.asarray(p, dtype=np.float64) for p, _ in farm.water_lines]
        lines += [np.asarray(r, dtype=np.float64) for r in farm.rails]
        segs_a = [ln[:-1] for ln in lines if len(ln) >= 2]
        segs_b = [ln[1:] for ln in lines if len(ln) >= 2]
        if not segs_a:
            return cls(np.zeros((0, 2)), np.zeros((0, 2)))
        return cls(np.concatenate(segs_a), np.concatenate(segs_b))

    def crossed(self, p: Sequence[float], q: Sequence[float]) -> bool:
        if not len(self.a):
            return False
        px, py, qx, qy = float(p[0]), float(p[1]), float(q[0]), float(q[1])
        ax, ay, bx, by = self.a[:, 0], self.a[:, 1], self.b[:, 0], self.b[:, 1]
        near = (
            (np.maximum(ax, bx) >= min(px, qx))
            & (np.minimum(ax, bx) <= max(px, qx))
            & (np.maximum(ay, by) >= min(py, qy))
            & (np.minimum(ay, by) <= max(py, qy))
        )
        if not near.any():
            return False
        ax, ay, bx, by = ax[near], ay[near], bx[near], by[near]

        def side(x1: Any, y1: Any, x2: Any, y2: Any, x3: Any, y3: Any) -> Any:
            return (x2 - x1) * (y3 - y1) - (y2 - y1) * (x3 - x1)

        d1 = side(ax, ay, bx, by, px, py)
        d2 = side(ax, ay, bx, by, qx, qy)
        d3 = side(px, py, qx, qy, ax, ay)
        d4 = side(px, py, qx, qy, bx, by)
        return bool(((d1 * d2 <= 0) & (d3 * d4 <= 0)).any())


def _walk_ok(walls: _Walls, s: Any, p: Sequence[float], q: Sequence[float]) -> bool:
    """A person walks straight from p to q: no hedge, barrier, ditch or stream crossed,
    no water or building cell of the finder grid on the way (the first and last 6 m
    are not tested against buildings: a street point can lie beside a wall)."""
    if walls.crossed(p, q):
        return False
    g = s.g
    length = math.hypot(q[0] - p[0], q[1] - p[1])
    n = max(1, int(length / WALK_SAMPLE_M))
    t = np.linspace(0.0, 1.0, n + 1)
    xs = p[0] + t * (q[0] - p[0])
    ys = p[1] + t * (q[1] - p[1])
    r = np.clip(np.round((ys - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
    c = np.clip(np.round((xs - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
    run = t * length
    mid = (run > 6.0) & (run < length - 6.0)
    return not bool(s.water[r, c].any() or (s.built[r, c] & mid).any())


def _street_points(s: Any, box: tuple[float, float, float, float], reach: float) -> F64:
    sx, sy, _, _ = s.roads.of("street")
    keep = (
        (sx >= box[0] - reach)
        & (sx <= box[2] + reach)
        & (sy >= box[1] - reach)
        & (sy <= box[3] + reach)
        & ~s.roads.bridge[np.isin(s.roads.cls, ("street",))]
    )
    return np.column_stack([sx[keep], sy[keep]])


def _access(
    walls: _Walls,
    s: Any,
    targets: F64,
    box: tuple[float, float, float, float],
    reach: float,
    tries: int = 60,
) -> tuple[int, F64, float] | None:
    """(index of the target, the street point, walk metres): the nearest pair of a
    street point and a target within ``reach`` whose straight walk is clear."""
    streets = _street_points(s, box, reach)
    if not len(streets) or not len(targets):
        return None
    d = np.hypot(
        streets[:, None, 0] - targets[None, :, 0], streets[:, None, 1] - targets[None, :, 1]
    )
    si, ti = np.nonzero(d <= reach)
    if not si.size:
        return None
    order = np.lexsort((ti, si, d[si, ti]))[:tries]
    for k in order:
        a, b = streets[si[k]], targets[ti[k]]
        if _walk_ok(walls, s, a, b):
            return int(ti[k]), a, float(d[si[k], ti[k]])
    return None


# ---- crops -----------------------------------------------------------------------------


def _long_axis_heading(rings: Sequence[F64]) -> float:
    outer = max((np.asarray(r, dtype=np.float64) for r in rings), key=lambda r: _area([r]))
    centre = outer.mean(axis=0)
    cov = np.cov((outer - centre).T) if len(outer) > 2 else np.eye(2)
    vals, vecs = np.linalg.eigh(cov)
    u = vecs[:, int(np.argmax(vals))]
    if u[0] < 0 or (u[0] == 0 and u[1] < 0):
        u = -u
    return round(math.degrees(math.atan2(-u[0], u[1])) % 180.0, 1)


def find_crops(inputs: Any, s: Any, cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Crop fields with room for ``min_stacks`` hay stacks (see the module docstring)."""
    farm: FarmGround | None = getattr(inputs, "farm", None)
    if farm is None:
        return []
    walls = _Walls.of(farm)
    out: list[dict[str, Any]] = []
    for fid, use, rings in farm.fields:
        if use != "crop" or _area(rings) < float(cfg["min_area_m2"]):
            continue
        ras = _raster(fid, rings, inputs, s, cfg)
        ok = (
            ras.inside
            & ras.on_map
            & (ras.edge_d >= float(cfg["edge_clear_m"]))
            & (ras.build_d >= float(cfg["building_clear_m"]))
            & (ras.other_d >= float(cfg["clear_m"]))
            & (ras.slope <= float(cfg["max_slope_deg"]))
        )
        rr, cc = np.nonzero(ok)
        if rr.size < int(cfg["min_stacks"]):
            continue
        xs, ys = ras.xy(rr, cc)
        cells = np.column_stack([xs, ys])
        found = _access(walls, s, cells, _bbox(rings), float(cfg["access_reach_m"]))
        if found is None:
            continue
        first, street, walk = found
        fx, fy = float(xs[first]), float(ys[first])
        d0 = np.hypot(xs - fx, ys - fy)
        near = np.flatnonzero(d0 <= float(cfg["spread_m"]))
        from saearth.generate.story_terrain import spread

        pick = spread(
            xs[near],
            ys[near],
            -d0[near],
            float(cfg["stack_spacing_m"]),
            int(cfg["max_stacks"]),
        )
        spots = [(float(xs[near[j]]), float(ys[near[j]])) for j in pick]
        # A walk from one stack to the next (nearest first) that nothing blocks.
        path = [spots[0]]
        left = spots[1:]
        while left:
            last = path[-1]
            left.sort(key=lambda p: (math.hypot(p[0] - last[0], p[1] - last[1]), p))
            nxt = left.pop(0)
            if _walk_ok(walls, s, last, nxt):
                path.append(nxt)
        if len(path) < int(cfg["min_stacks"]):
            continue
        cx = float(np.mean([p[0] for p in path]))
        cy = float(np.mean([p[1] for p in path]))
        reach_m = max(math.hypot(p[0] - cx, p[1] - cy) for p in path)
        men = _men(s, walls, path, (cx, cy), street, cfg)
        if len(men) < int(cfg["min_men_points"]):
            continue
        g = s.g
        out.append(
            {
                "id": f"crop:{round(cx)}_{round(cy)}",
                "kind": "crop",
                "field": fid,
                "at": [_r1(cx), _r1(cy)],
                "z": _r1(g.height(cx, cy)),
                "area_m2": round(_area(rings)),
                "heading": _long_axis_heading(rings),
                "stacks": [[_r1(x), _r1(y)] for x, y in path],
                "reach_m": round(reach_m),
                "access": {"at": [_r1(street[0]), _r1(street[1])], "walk_m": round(walk)},
                "men": men,
            }
        )
    out.sort(key=lambda f: (-len(f["stacks"]), -f["area_m2"], f["id"]))
    return sorted(out[: int(cfg["max_features"])], key=lambda f: f["id"])


def _men(
    s: Any,
    walls: _Walls,
    path: Sequence[tuple[float, float]],
    centre: tuple[float, float],
    street: F64,
    cfg: Mapping[str, Any],
) -> list[list[float]]:
    """Road and track points the owner's men come from: ``men_from_m`` from the
    stacks' middle, away from where the player walks in, with a clear run in."""
    from saearth.generate.story_terrain import spread

    lo, hi = (float(v) for v in cfg["men_from_m"])
    tx, ty, _, _ = s.roads.of("street", "track")
    bridge = s.roads.bridge[np.isin(s.roads.cls, ("street", "track"))]
    d = np.hypot(tx - centre[0], ty - centre[1])
    keep = np.flatnonzero(
        (d >= lo)
        & (d <= hi)
        & ~bridge
        & (np.hypot(tx - street[0], ty - street[1]) >= float(cfg["men_from_access_m"]))
    )
    if not keep.size:
        return []
    ok = []
    for i in keep[np.lexsort((keep, d[keep]))][:200]:
        p = (float(tx[i]), float(ty[i]))
        target = min(path, key=lambda q: (math.hypot(q[0] - p[0], q[1] - p[1]), q))
        if _walk_ok(walls, s, p, target):
            ok.append(int(i))
    if not ok:
        return []
    idx = np.asarray(ok)
    pick = spread(
        tx[idx], ty[idx], -d[idx], float(cfg["men_spacing_m"]), int(cfg["max_men_points"])
    )
    return [[_r1(tx[idx[j]]), _r1(ty[idx[j]])] for j in sorted(pick)]


# ---- courses ---------------------------------------------------------------------------


def _clear_leg(ras: _Raster, ok: B, a: Sequence[float], b: Sequence[float]) -> bool:
    n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / (ras.cell / 2.0)))
    t = np.linspace(0.0, 1.0, n + 1)
    r, c, on = ras.at(a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
    return bool(on.all() and ok[r, c].all())


def _turns(pts: Sequence[tuple[float, float]]) -> list[float]:
    """Turning angle in degrees at each vertex of a closed loop."""
    out = []
    n = len(pts)
    for i in range(n):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        h1 = math.atan2(b[1] - a[1], b[0] - a[0])
        h2 = math.atan2(c[1] - b[1], c[0] - b[0])
        out.append(abs((math.degrees(h2 - h1) + 180.0) % 360.0 - 180.0))
    return out


def _loop(ras: _Raster, ok: B, fid: str, cfg: Mapping[str, Any]) -> list[tuple[float, float]]:
    """A loop round the inside of the clear ground: rays from its deepest point, each
    as far as the ground stays clear, shortened until every leg is clear; spikes
    (turns sharper than ``max_turn_deg``) dropped."""
    from saearth.generate.story_terrain import distance

    depth = distance(~ok, ras.cell, float(cfg["max_ray_m"]))
    depth[~ok] = 0.0
    if float(depth.max()) < float(cfg["min_half_width_m"]):
        return []
    flat = np.flatnonzero(depth == depth.max())
    r0, c0 = divmod(int(flat[0]), depth.shape[1])
    cx, cy = (float(v) for v in ras.xy(r0, c0))
    rays = int(cfg["rays"])
    offset = (_h("field-course", fid) % 3600) / 10.0
    step = ras.cell / 2.0
    radii: list[float] = []
    dirs: list[tuple[float, float]] = []
    for k in range(rays):
        a = math.radians(offset + 360.0 * k / rays)
        dx, dy = math.cos(a), math.sin(a)
        t = np.arange(0.0, float(cfg["max_ray_m"]) + step, step)
        r, c, on = ras.at(cx + t * dx, cy + t * dy)
        good = on & ok[r, c]
        stop = int(np.argmin(good)) if not good.all() else len(t)
        radii.append(max(0.0, float(t[max(stop - 1, 0)]) - ras.cell))
        dirs.append((dx, dy))
    keep = [k for k in range(rays) if radii[k] >= float(cfg["min_ray_m"])]
    for _ in range(4 * rays):
        pts = [(cx + radii[k] * dirs[k][0], cy + radii[k] * dirs[k][1]) for k in keep]
        if len(keep) < int(cfg["min_points"]):
            return []
        bad = [
            j for j in range(len(keep)) if not _clear_leg(ras, ok, pts[j], pts[(j + 1) % len(keep)])
        ]
        if bad:
            j = bad[0]
            k1, k2 = keep[j], keep[(j + 1) % len(keep)]
            longer = k1 if radii[k1] >= radii[k2] else k2
            radii[longer] *= 0.85
            if radii[longer] < float(cfg["min_ray_m"]):
                keep.remove(longer)
            continue
        turns = _turns(pts)
        worst = max(range(len(keep)), key=lambda j: (turns[j], -j))
        if turns[worst] > float(cfg["max_turn_deg"]):
            keep.pop(worst)
            continue
        return pts
    return []


def find_courses(inputs: Any, s: Any, cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Loops round the inside of fields (see the module docstring)."""
    farm: FarmGround | None = getattr(inputs, "farm", None)
    if farm is None:
        return []
    walls = _Walls.of(farm)
    g = s.g
    out: list[dict[str, Any]] = []
    for fid, use, rings in farm.fields:
        if use not in COURSE_USES or _area(rings) < float(cfg["min_area_m2"]):
            continue
        ras = _raster(fid, rings, inputs, s, cfg)
        ok = (
            ras.inside
            & ras.on_map
            & (ras.edge_d >= float(cfg["lane_edge_m"]))
            & (ras.build_d >= float(cfg["building_clear_m"]))
            & (ras.other_d >= float(cfg["lane_clear_m"]))
            & (ras.slope <= float(cfg["max_slope_deg"]))
        )
        if not ok.any():
            continue
        loop = _loop(ras, ok, fid, cfg)
        if not loop:
            continue
        legs = [
            math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in itertools.pairwise([*loop, loop[0]])
        ]
        length = sum(legs)
        if length < float(cfg["min_loop_m"]) or min(legs) < float(cfg["min_leg_m"]):
            continue
        verts = np.asarray(loop, dtype=np.float64)
        found = _access(walls, s, verts, _bbox(rings), float(cfg["access_reach_m"]))
        if found is None:
            continue
        start, street, walk = found
        loop = loop[start:] + loop[:start]
        zs = [g.height(x, y) for x, y in loop]
        grade = 0.0
        for (a, za), (b, zb) in itertools.pairwise([*zip(loop, zs, strict=True), (loop[0], zs[0])]):
            grade = max(grade, abs(zb - za) / max(1.0, math.hypot(b[0] - a[0], b[1] - a[1])))
        if grade > float(cfg["max_grade"]):
            continue
        cx = float(np.mean([p[0] for p in loop]))
        cy = float(np.mean([p[1] for p in loop]))
        out.append(
            {
                "id": f"field_course:{round(cx)}_{round(cy)}",
                "kind": "field_course",
                "field": fid,
                "use": use,
                "biome": farm.biome,
                "at": [_r1(cx), _r1(cy)],
                "area_m2": round(_area(rings)),
                "loop": [[_r1(x), _r1(y), _r1(z)] for (x, y), z in zip(loop, zs, strict=True)],
                "loop_m": round(length),
                "max_grade": round(grade, 2),
                "heading": _heading(loop[0], loop[1]),
                "access": {"at": [_r1(street[0]), _r1(street[1])], "walk_m": round(walk)},
            }
        )
    out.sort(key=lambda f: (-f["loop_m"], f["id"]))
    return sorted(out[: int(cfg["max_features"])], key=lambda f: f["id"])
