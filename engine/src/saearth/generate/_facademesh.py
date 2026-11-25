"""Textured building geometry: facades in bays and storeys, roofs with eaves, extras.

Private to ``saearth.generate.buildings`` (``build_building_meshes(..., styles=,
looks=)``). One call of ``facade_building`` adds one building's detailed mesh to a
``LookBuilder`` (positions, triangles, vertex colours, UVs and a look key per triangle)
and returns the simple boxes the extras add to collision.

Walls, per edge of the drawn outline (outer ring and courtyards):

- a foundation strip from the bottom of the walls to the floor (``x/foundation``);
- party walls (an edge along an attached neighbour), edges shorter than
  ``MIN_BAY_EDGE_M`` and gable triangles: the plain wall, metric UVs;
- otherwise a whole number of bays (``round(length / bay)``, at least one), so no
  window is cut at a corner: a ground-floor band (on the street side the door,
  shopfront, garage or loading doors, ``BuildingStyle.front_kind``), then the upper
  storeys repeating one texture per storey, then a parapet strip on flat roofs.

V runs downwards (texture rows top to bottom, see ``saearth.generate.facades``).
Vertex colours: ``128 * paint / look norm * shade``; the shade is the buildings' baked
sun (``buildings.SUN``), the paint the building's tint (``BuildingStyle.tint``).

Extras (all from the style, see ``saearth.generate.building_style``): eaves and gable
overhang with soffits on pitched roofs, a chimney, a porch with a shed roof on posts or
a concrete stoop at the door, a parapet with inner faces, a church tower with a spire,
a loading dock. Collision gets only the tower and the dock (boxes); porches, chimneys
and eaves are drawn only.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from saearth.generate._buildgeom import oriented_rectangle, triangulate
from saearth.generate.facades import FacadeLooks, band_key
from saearth.model.buildings import Building

if TYPE_CHECKING:
    from saearth.generate.building_style import BuildingStyle

F64 = NDArray[np.float64]
I64 = NDArray[np.int64]
U8 = NDArray[np.uint8]
Rgb3 = tuple[float, float, float]

MIN_BAY_EDGE_M = 1.6
"""Own choice: shorter edges are drawn as plain wall (no window squeezed in)."""
PARTY_GAP_M = 0.6
"""An edge whose sample points lie this close to another building's outline is a party
wall (the attached rule uses 0.6 m)."""
CHIMNEY_M = 0.75
CHIMNEY_ABOVE_M = 0.9
PORCH_DECK_M = 0.35
PORCH_ROOF_M = 2.7
POST_M = 0.2
STOOP_M = (1.6, 1.0, 0.3)
"""Own estimates: width, depth and height of a concrete front step."""
STOOP_DROP_M = 1.2
"""Own choice: no stoop where the ground under the building falls more than this (the
step would stand on a tall concrete pillar; run fac2)."""
DOCK_DEPTH_M, DOCK_HEIGHT_M = 3.0, 1.2
"""Own estimates: a truck dock about 4 ft high."""
WALKOUT_M = 1.8
"""Own choice: where the ground falls more than this under a building, the wall below
the floor is drawn as more storeys of the facade (a walk-out basement on a hillside)
instead of a concrete plinth, which read as a grey wedge on steep streets (run fac2)."""
STEEPLE_SIDE_M = (3.5, 6.0)
"""Own estimate: the tower's side, 60 % of the nave's width within these bounds."""


@dataclass
class LookBuilder:
    """Positions, triangles, colours, UVs and a look index per triangle; the look keys
    are shared across builders through ``registry``."""

    registry: dict[str, int]
    pos: list[F64] = field(default_factory=list)
    tri: list[I64] = field(default_factory=list)
    col: list[U8] = field(default_factory=list)
    uv: list[F64] = field(default_factory=list)
    looks: list[I64] = field(default_factory=list)
    count: int = 0

    def add(self, pos: F64, tri: I64, col: U8, uv: F64, key: str) -> None:
        idx = self.registry.setdefault(key, len(self.registry))
        self.pos.append(pos)
        self.tri.append(tri + self.count)
        self.col.append(col)
        self.uv.append(uv)
        self.looks.append(np.full(tri.shape[0], idx, dtype=np.int64))
        self.count += pos.shape[0]

    def extend(self, other: LookBuilder) -> None:
        """Append another builder's faces (same registry)."""
        shift = self.count
        for pos, tri, col, uv, lk in zip(
            other.pos, other.tri, other.col, other.uv, other.looks, strict=True
        ):
            self.pos.append(pos)
            self.tri.append(tri + shift)
            self.col.append(col)
            self.uv.append(uv)
            self.looks.append(lk)
        self.count += other.count

    @property
    def triangle_count(self) -> int:
        return int(sum(t.shape[0] for t in self.tri))


@dataclass(frozen=True)
class Shade:
    sun: tuple[float, float, float]
    base: float
    gain: float

    def factor(self, normal: F64) -> float:
        n = normal / max(float(np.linalg.norm(normal)), 1e-12)
        return self.base + self.gain * max(float(n @ np.asarray(self.sun)), 0.0)


def _colour(paint: Rgb3, norm: Rgb3, k: float, n: int) -> U8:
    c = [min(max(round(128.0 * paint[i] / max(norm[i], 1.0) * k), 0), 255) for i in range(3)]
    return np.tile(np.array([c[0], c[1], c[2], 255], dtype=np.uint8), (n, 1))


class Painter:
    """Adds faces with the right colour and UVs for a building."""

    def __init__(
        self,
        out: LookBuilder,
        looks: FacadeLooks,
        shade: Shade,
        wall_paint: Rgb3,
        roof_paint: Rgb3,
        counter: dict[str, int],
    ) -> None:
        self.out = out
        self.looks = looks
        self.shade = shade
        self.wall_paint = wall_paint
        self.roof_paint = roof_paint
        self.counter = counter
        self.what = "walls"

    def paint_of(self, key: str) -> Rgb3:
        if key.startswith("f/"):
            return self.wall_paint
        if key.startswith("r/"):
            return self.roof_paint
        return self.looks[key].reading

    def face(self, pts: F64, uv: F64, key: str, *, scale: float = 1.0) -> None:
        """A planar convex polygon (counter-clockwise seen from its front)."""
        if pts.shape[0] < 3:
            return
        normal = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        if float(np.linalg.norm(normal)) < 1e-9:
            # Degenerate first corner: use the polygon's Newell normal.
            normal = np.zeros(3)
            for i in range(len(pts)):
                a, b = pts[i], pts[(i + 1) % len(pts)]
                normal += np.array(
                    [
                        (a[1] - b[1]) * (a[2] + b[2]),
                        (a[2] - b[2]) * (a[0] + b[0]),
                        (a[0] - b[0]) * (a[1] + b[1]),
                    ]
                )
            if float(np.linalg.norm(normal)) < 1e-9:
                return
        spec = self.looks[key]
        k = self.shade.factor(normal) * scale
        col = _colour(self.paint_of(key), spec.norm, k, pts.shape[0])
        tri = np.array([[0, j, j + 1] for j in range(1, pts.shape[0] - 1)], dtype=np.int64)
        self.out.add(pts.astype(np.float64), tri, col, uv.astype(np.float64), key)
        self.counter[self.what] = self.counter.get(self.what, 0) + tri.shape[0]

    def quad(
        self,
        a: F64,
        b: F64,
        z0: float,
        z1: float,
        key: str,
        uv: tuple[float, float, float, float],
        *,
        scale: float = 1.0,
    ) -> None:
        """A vertical quad from ``a`` to ``b`` (2-D), facing right of a->b; uv is
        (u at a, u at b, v at z0, v at z1)."""
        if z1 - z0 < 1e-4:
            return
        pts = np.array([[a[0], a[1], z0], [b[0], b[1], z0], [b[0], b[1], z1], [a[0], a[1], z1]])
        u0, u1, v0, v1 = uv
        self.face(pts, np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]]), key, scale=scale)

    def metric_quad(
        self, a: F64, b: F64, z0: float, z1: float, key: str, run: float, *, scale: float = 1.0
    ) -> None:
        spec = self.looks[key]
        length = float(np.hypot(*(b - a)))
        self.quad(
            a,
            b,
            z0,
            z1,
            key,
            (
                run / spec.width_m,
                (run + length) / spec.width_m,
                -z0 / spec.height_m,
                -z1 / spec.height_m,
            ),
            scale=scale,
        )

    def metric_face(self, pts: F64, key: str, *, down: bool = False) -> None:
        """A face with UVs from its own plane (x, y for flat faces; along the first
        edge and up the slope otherwise)."""
        spec = self.looks[key]
        if down:
            pts = pts[::-1]
        e = pts[1] - pts[0]
        normal = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        if abs(normal[2]) > 0.999 * float(np.linalg.norm(normal)):
            uv = pts[:, :2] / np.array([spec.width_m, spec.height_m])
        else:
            d = e / max(float(np.linalg.norm(e)), 1e-12)
            rel = pts - pts[0]
            u = rel @ d
            up = rel - np.outer(u, d)
            v = -np.sign(up[:, 2] + 1e-12) * np.linalg.norm(up, axis=1)
            uv = np.column_stack([u / spec.width_m, v / spec.height_m])
        self.face(pts, uv, key)

    def box(self, ring: F64, z0: float, z1: float, side_key: str, top_key: str | None) -> None:
        """Walls of a counter-clockwise ring from z0 to z1, and a flat top."""
        run = 0.0
        for k in range(len(ring)):
            a, b = ring[k], ring[(k + 1) % len(ring)]
            self.metric_quad(a, b, z0, z1, side_key, run)
            run += float(np.hypot(*(b - a)))
        if top_key is not None:
            self.metric_face(np.column_stack([ring, np.full(len(ring), z1)]), top_key)


def _box_mesh(ring: F64, z0: float, z1: float) -> tuple[F64, I64]:
    """Collision box: walls and a top (welded later)."""
    pos: list[list[float]] = []
    tri: list[list[int]] = []
    n = len(ring)
    for k in range(n):
        a, b = ring[k], ring[(k + 1) % n]
        base = len(pos)
        pos += [[a[0], a[1], z0], [b[0], b[1], z0], [b[0], b[1], z1], [a[0], a[1], z1]]
        tri += [[base, base + 1, base + 2], [base, base + 2, base + 3]]
    base = len(pos)
    pos += [[p[0], p[1], z1] for p in ring]
    tri += [[base, base + j, base + j + 1] for j in range(1, n - 1)]
    return np.array(pos, dtype=np.float64), np.array(tri, dtype=np.int64)


def _rect(centre: F64, u: F64, half_u: float, half_v: float) -> F64:
    v = np.array([-u[1], u[0]])
    return np.array(
        [
            centre - u * half_u - v * half_v,
            centre + u * half_u - v * half_v,
            centre + u * half_u + v * half_v,
            centre - u * half_u + v * half_v,
        ]
    )


def _out_rect(a: F64, d: F64, nrm: F64, t0: float, t1: float, depth: float) -> F64:
    """Counter-clockwise rectangle standing out from a wall: from ``t0`` to ``t1``
    along the wall (start ``a``, unit direction ``d``), ``depth`` along the outward
    normal ``nrm``."""
    q0, q1 = a + d * t0, a + d * t1
    return np.array([q0, q0 + nrm * depth, q1 + nrm * depth, q1])


def front_edge(ring: F64, front: tuple[float, float] | None, min_len: float = 2.0) -> int | None:
    """The edge of a counter-clockwise ring whose outward normal faces ``front`` best
    (at least 0.5 in cosine), long edges preferred."""
    if front is None:
        return None
    f = np.asarray(front)
    best: tuple[float, int] | None = None
    for k in range(len(ring)):
        a, b = ring[k], ring[(k + 1) % len(ring)]
        length = float(np.hypot(*(b - a)))
        if length < min_len:
            continue
        normal = np.array([b[1] - a[1], -(b[0] - a[0])]) / length
        dot = float(normal @ f)
        if dot < 0.5:
            continue
        score = dot * math.sqrt(length)
        if best is None or score > best[0]:
            best = (score, k)
    return None if best is None else best[1]


@dataclass(frozen=True)
class Placed:
    """Where a building stands (from the mesh stage)."""

    floor: float
    base: float
    eave_z: float
    top_z: float
    storey: float
    ground_h: float
    """Height of the ground-floor band (the whole wall for one-storey buildings)."""
    ground_min: float | None = None
    """Lowest terrain under the footprint (None: no walk-out storey)."""


def _door_slot(n: int, kind: str) -> list[str]:
    """Bay kinds along a street-side ground band of ``n`` bays."""
    if kind == "shop":
        slots = ["shop"] * n
        slots[n // 2] = "shopdoor"
        return slots
    if kind == "garage":
        return ["garage"] * n
    if kind == "dock":
        return ["dock" if (k % 2 == 1 or n == 1) else "upper" for k in range(n)]
    slots = ["upper"] * n
    slots[n // 2] = "door"
    return slots


def facade_building(
    b: Building,
    style: BuildingStyle,
    looks: FacadeLooks,
    drawn: tuple[F64, ...],
    rect_info: tuple[F64, F64, float, float] | None,
    at: Placed,
    shade: Shade,
    out: LookBuilder,
    counter: dict[str, int],
    *,
    party: Callable[[str, F64, F64], bool] | None = None,
    bay_m: float = 3.0,
    canopy_posts: F64 | None = None,
) -> list[tuple[F64, I64]]:
    """Add one building (see the module docstring); returns extra collision boxes."""
    fac = style.facade
    plain = band_key(fac, "plain")
    upper = band_key(fac, "upper")
    roof_key = f"r/{style.roof_look}"
    wall_paint = style.tint if style.tint is not None else looks[plain].reading
    rr = looks[roof_key].reading
    roof_paint = (rr[0] * style.roof_shade, rr[1] * style.roof_shade, rr[2] * style.roof_shade)
    p = Painter(out, looks, shade, wall_paint, roof_paint, counter)
    collision: list[tuple[F64, I64]] = []
    form = b.roof
    floor, base, eave_z, top_z = at.floor, at.base, at.eave_z, at.top_z

    if form == "slab":
        canopy = "x/canopy"
        p.what = "canopy"
        bottom = floor + b.min_height_m
        tri = triangulate(drawn[0], drawn[1:])
        if tri is not None:
            pts, t = tri
            for z, down in ((eave_z, False), (bottom, True)):
                pos = np.column_stack([pts, np.full(len(pts), z)])
                tt = t[:, ::-1] if down else t
                spec = looks[canopy]
                col = _colour(
                    looks[canopy].reading,
                    spec.norm,
                    shade.factor(np.array([0, 0, -1.0 if down else 1.0])),
                    len(pts),
                )
                out.add(pos, tt.copy(), col, pts / np.array([spec.width_m, spec.height_m]), canopy)
                counter["canopy"] = counter.get("canopy", 0) + tt.shape[0]
        for ring in drawn:
            run = 0.0
            for k in range(len(ring)):
                a, c = ring[k], ring[(k + 1) % len(ring)]
                p.metric_quad(a, c, bottom, eave_z, canopy, run)
                run += float(np.hypot(*(c - a)))
        if canopy_posts is not None:
            h = POST_M * 0.75
            for x, y in canopy_posts:
                sq = np.array([[x - h, y - h], [x + h, y - h], [x + h, y + h], [x - h, y + h]])
                p.box(sq, base, bottom, canopy, None)
        return collision

    pitched = rect_info is not None
    outer = drawn[0]
    fe = front_edge(outer, style.front) if style.front_kind != "none" or style.porch else None
    bay = bay_m
    upper_metric = looks[upper].metric
    parapet = style.parapet_m if form == "flat" else 0.0
    one_storey = at.ground_h >= at.eave_z - at.floor - 1e-6

    # --- walls ------------------------------------------------------------------
    for r_idx, ring in enumerate(drawn):
        run = 0.0
        n_edges = len(ring)
        for k in range(n_edges):
            a, c = ring[k], ring[(k + 1) % n_edges]
            length = float(np.hypot(*(c - a)))
            if length < 1e-6:
                continue
            is_party = r_idx == 0 and b.attached and party is not None and party(b.id, a, c)
            walkout = (
                at.ground_min is not None
                and floor - at.ground_min > WALKOUT_M
                and not is_party
                and length >= MIN_BAY_EDGE_M
            )
            if walkout:
                p.what = "basement"
                if upper_metric:
                    p.metric_quad(a, c, base, floor, upper, run)
                else:
                    nb = max(1, round(length / bay))
                    below = (floor - base) / at.storey
                    p.quad(a, c, base, floor, upper, (0.0, float(nb), below, 0.0))
            else:
                p.what = "foundation"
                p.metric_quad(a, c, base, floor, "x/foundation", run)
            p.what = "walls"
            top = eave_z
            if is_party or length < MIN_BAY_EDGE_M:
                p.metric_quad(a, c, floor, top + parapet, plain, run)
                run += length
                continue
            n = max(1, round(length / bay))
            g_top = floor + at.ground_h
            if r_idx == 0 and k == fe and style.front_kind != "none":
                slots = _door_slot(n, style.front_kind)
            else:
                slots = ["upper"] * n
            # Ground band, in runs of equal bay kinds.
            j = 0
            while j < n:
                m = j
                while m + 1 < n and slots[m + 1] == slots[j]:
                    m += 1
                kind = slots[j]
                pa = a + (c - a) * (j / n)
                pc = a + (c - a) * ((m + 1) / n)
                if kind == "upper":
                    if upper_metric:
                        p.metric_quad(pa, pc, floor, g_top, upper, run + length * j / n)
                    else:
                        p.quad(pa, pc, floor, g_top, upper, (float(j), float(m + 1), 0.0, -1.0))
                else:
                    key = band_key(fac, kind, at.ground_h)
                    p.what = "doors"
                    p.quad(pa, pc, floor, g_top, key, (float(j), float(m + 1), 0.0, -1.0))
                    p.what = "walls"
                j = m + 1
            # Upper storeys.
            if not one_storey and top > g_top + 1e-3:
                if upper_metric:
                    p.metric_quad(a, c, g_top, top, upper, run)
                else:
                    storeys = (top - g_top) / at.storey
                    p.quad(a, c, g_top, top, upper, (0.0, float(n), 0.0, -storeys))
            if parapet > 0 and r_idx == 0:
                p.what = "parapet"
                p.metric_quad(a, c, top, top + parapet, plain, run)
                # Inner face, seen from the roof.
                p.metric_quad(c, a, top, top + parapet, plain, run, scale=0.8)
                p.what = "walls"
            run += length

    # --- roof -------------------------------------------------------------------
    if pitched:
        assert rect_info is not None
        rect, axis, half_l, half_w = rect_info
        centre = rect.mean(axis=0)
        ridge = top_z - eave_z
        o = style.overhang_m
        slope = ridge / max(half_w, 1e-6)
        e_l, e_w = half_l + o, half_w + o
        ez = eave_z - o * slope
        if form == "gabled":
            # Gable triangles in the wall planes (plain wall).
            p.what = "walls"
            for k, sgn in ((1, 1.0), (3, -1.0)):
                a, c = rect[k], rect[(k + 1) % 4]
                apex = centre + sgn * half_l * axis
                pts = np.array(
                    [[a[0], a[1], eave_z], [c[0], c[1], eave_z], [apex[0], apex[1], top_z]]
                )
                spec = looks[plain]
                along = np.array([0.0, float(np.hypot(*(c - a))), float(np.hypot(*(apex - a)))])
                p.face(
                    pts, np.column_stack([along / spec.width_m, -pts[:, 2] / spec.height_m]), plain
                )
            inset = 0.0
        else:
            inset = e_w
        rx = _rect(centre, axis, e_l, e_w)
        r0 = centre - (e_l - inset) * axis
        r1 = centre + (e_l - inset) * axis
        pp = [np.array([q[0], q[1], ez]) for q in rx]
        q0 = np.array([r0[0], r0[1], top_z])
        q1 = np.array([r1[0], r1[1], top_z])
        faces = [[pp[0], pp[1], q1, q0], [pp[2], pp[3], q0, q1]]
        if form == "hipped":
            faces += [[pp[1], pp[2], q1], [pp[3], pp[0], q0]]
        for face in faces:
            pts = np.array(face, dtype=np.float64)
            keep = [0] + [
                i for i in range(1, len(pts)) if np.linalg.norm(pts[i] - pts[i - 1]) > 1e-9
            ]
            pts = pts[keep]
            if len(pts) > 3 and np.linalg.norm(pts[-1] - pts[0]) <= 1e-9:
                pts = pts[:-1]
            if len(pts) < 3:
                continue
            p.what = "roof"
            p.metric_face(pts, roof_key)
            if o > 0:
                p.what = "eaves"
                p.metric_face(pts, "x/soffit", down=True)
        if style.chimney:
            p.what = "chimney"
            pos = centre + axis * (half_l * 0.6)
            sq = _rect(pos, axis, CHIMNEY_M / 2, CHIMNEY_M / 2)
            p.box(sq, eave_z, top_z + CHIMNEY_ABOVE_M, "x/chimney", "x/chimney")
    else:
        tri = triangulate(drawn[0], drawn[1:])
        if tri is None and len(drawn) > 1:
            tri = triangulate(drawn[0])
        if tri is not None:
            pts2, t = tri
            spec = looks[roof_key]
            pos = np.column_stack([pts2, np.full(len(pts2), eave_z)])
            col = _colour(roof_paint, spec.norm, shade.factor(np.array([0.0, 0.0, 1.0])), len(pts2))
            out.add(pos, t.copy(), col, pts2 / np.array([spec.width_m, spec.height_m]), roof_key)
            counter["roof"] = counter.get("roof", 0) + t.shape[0]
            if b.min_height_m > 0:
                bottom = floor + b.min_height_m
                pos = np.column_stack([pts2, np.full(len(pts2), bottom)])
                out.add(
                    pos,
                    t[:, ::-1].copy(),
                    col,
                    pts2 / np.array([spec.width_m, spec.height_m]),
                    roof_key,
                )
                counter["roof"] = counter.get("roof", 0) + t.shape[0]

    # --- street side extras -----------------------------------------------------
    if fe is not None:
        a, c = outer[fe], outer[(fe + 1) % len(outer)]
        length = float(np.hypot(*(c - a)))
        d = (c - a) / length
        nrm = np.array([d[1], -d[0]])
        n = max(1, round(length / bay))
        door_t = (n // 2 + 0.5) / n * length
        drop = floor - at.ground_min if at.ground_min is not None else 0.0
        if style.porch and pitched and length >= 3.5 and drop <= WALKOUT_M:
            p.what = "porch"
            w = min(length - 1.0, 7.5)
            mid = min(max(door_t, w / 2), length - w / 2)
            depth = 2.2
            deck = _out_rect(a, d, nrm, mid - w / 2, mid + w / 2, depth)
            deck_top = floor + PORCH_DECK_M
            p.box(deck, base, deck_top, "x/porch", "x/porch")
            z_hi = floor + min(at.ground_h, PORCH_ROOF_M + 0.4)
            z_lo = z_hi - 0.45
            ext = 0.25
            # Counter-clockwise seen from above: outer edge first, then the wall side.
            roof_r = np.array(
                [
                    a + d * (mid - w / 2 - ext) + nrm * (depth + ext),
                    a + d * (mid + w / 2 + ext) + nrm * (depth + ext),
                    a + d * (mid + w / 2 + ext),
                    a + d * (mid - w / 2 - ext),
                ]
            )
            zs = [z_lo - ext * 0.2, z_lo - ext * 0.2, z_hi, z_hi]
            top_pts = np.column_stack([roof_r, zs])
            p.metric_face(top_pts, roof_key)
            p.metric_face(top_pts, "x/soffit", down=True)
            # Posts at the outer corners (and the middle of a wide porch).
            post_ts = [mid - w / 2 + 0.25, mid + w / 2 - 0.25] + ([mid] if w > 5.0 else [])
            for t_ in post_ts:
                cpos = a + d * t_ + nrm * (depth - 0.25)
                sq = _rect(cpos, d, POST_M / 2, POST_M / 2)
                p.box(sq, deck_top, z_lo, "x/soffit", None)
        elif style.stoop and style.front_kind in ("door", "shop") and drop <= STOOP_DROP_M:
            p.what = "stoop"
            sw, sd, sh = STOOP_M
            mid = min(max(door_t, sw / 2), length - sw / 2)
            step = _out_rect(a, d, nrm, mid - sw / 2, mid + sw / 2, sd)
            p.box(step, base, floor + sh, "x/foundation", "x/foundation")
        if style.dock and length >= 8.0:
            p.what = "dock"
            w = min(length * 0.6, 24.0)
            mid = length / 2
            dk = _out_rect(a, d, nrm, mid - w / 2, mid + w / 2, DOCK_DEPTH_M)
            p.box(dk, base, floor + DOCK_HEIGHT_M, "x/dock", "x/dock")
            collision.append(_box_mesh(dk, base, floor + DOCK_HEIGHT_M))

    if style.steeple:
        p.what = "steeple"
        centre_r, axis_r, half_l_r, half_w_r = (
            (rect_info[0].mean(axis=0), rect_info[1], rect_info[2], rect_info[3])
            if rect_info is not None
            else oriented_rectangle(outer)
        )
        side = min(max(1.2 * half_w_r, STEEPLE_SIDE_M[0]), STEEPLE_SIDE_M[1], 2 * half_w_r)
        sgn = 1.0
        if style.front is not None and float(np.asarray(style.front) @ axis_r) < 0:
            sgn = -1.0
        end_mid = centre_r + sgn * half_l_r * axis_r
        room = style.setback_m if style.setback_m is not None else 0.0
        outward = room - side > 1.5
        tc = end_mid + sgn * axis_r * (side / 2 if outward else -side / 2)
        sq = _rect(tc, axis_r, side / 2, side / 2)
        tz = top_z + max(2.0, 0.5 * side)
        p.box(sq, base, tz, plain, None)
        apex = np.array([tc[0], tc[1], tz + 2.5 * side])
        for k in range(4):
            q0_, q1_ = sq[k], sq[(k + 1) % 4]
            tri_pts = np.array([[q0_[0], q0_[1], tz], [q1_[0], q1_[1], tz], apex])
            p.metric_face(tri_pts, "x/spire")
        collision.append(_box_mesh(sq, base, tz))
    return collision


def lod_colours(style: BuildingStyle, looks: FacadeLooks) -> tuple[Rgb3, Rgb3]:
    """(wall, roof) colours a textured building reads as from afar: the wall paint (or
    the wall texture's colour) and the roof look's colour with the building's shade."""
    plain = band_key(style.facade, "plain")
    wall = style.tint if style.tint is not None else looks[plain].reading
    rr = looks[f"r/{style.roof_look}"].reading
    roof = (rr[0] * style.roof_shade, rr[1] * style.roof_shade, rr[2] * style.roof_shade)
    return (float(wall[0]), float(wall[1]), float(wall[2])), roof


def needed_keys(
    buildings: Mapping[str, Building],
    styles: Mapping[str, BuildingStyle],
    ground_heights: Mapping[str, float],
) -> set[str]:
    """Every look key the buildings will use (so the textures can be made first)."""
    keys = {"x/foundation", "x/soffit", "x/chimney", "x/porch", "x/dock", "x/canopy", "x/spire"}
    for bid, s in styles.items():
        keys.add(band_key(s.facade, "plain"))
        keys.add(band_key(s.facade, "upper"))
        keys.add(f"r/{s.roof_look}")
        h = ground_heights.get(bid)
        if h is None:
            continue
        kinds = {
            "door": ("door",),
            "shop": ("shop", "shopdoor"),
            "garage": ("garage",),
            "dock": ("dock",),
        }.get(s.front_kind, ())
        for kind in kinds:
            keys.add(band_key(s.facade, kind, h))
    return keys
