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
a loading dock. Collision gets the tower, the dock, the porch deck and its posts and
the stoop (boxes: a person stands on them, docs/spikes/22-junction-mouths.md) and the
porch roof (one sloped quad: every roof is walkable, docs/spikes/30); chimneys and the
soffits are drawn only.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from saearth.generate._buildgeom import oriented_rectangle, triangulate
from saearth.generate._vec import cross3
from saearth.generate.canopy import hash01
from saearth.generate.facades import PANE_KEY, WINDOW_KEY, FacadeLooks, LookSpec, band_key
from saearth.generate.nightlook import PANE_LIT_SHARE, window_count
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
PANE_OUT_M = 0.04
"""Own choice: a lit pane stands this far in front of its shopfront (as a lowered door
does, 0.03 m), drawn only."""
CHIMNEY_M = 0.75
CHIMNEY_ABOVE_M = 0.9
CHIMNEY_PARTY_GAP_M = 0.05
"""Own choice: a terrace's chimney stands this far inside its own gable, so its face
never lies in the gable's plane (the two would flicker)."""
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
WALKOUT_STOREYS = 1
"""Own choice: the walk-out basement is at most this many storeys of the facade; lower,
the wall is the foundation, as a retaining wall (a door moved down the wall to the
ground stands in it, as a cellar door). Without the cap a two-storey house over 20 m of
falling ground read as a tower of eight storeys (docs/spikes/100)."""


def walkout_bottom(floor: float, base: float, storey: float) -> float:
    """Where a walk-out basement's facade ends and the foundation starts: whole storeys
    under the floor (``WALKOUT_STOREYS``), never below the bottom of the walls."""
    return max(base, floor - WALKOUT_STOREYS * storey)


STEEPLE_SIDE_M = (3.5, 6.0)
"""Own estimate: the tower's side, 60 % of the nave's width within these bounds."""
ENTRY_PAIR_M = 90.0
"""Own choice: a big store's front at least this long gets two entrances (US
supercenters have a grocery and a general-merchandise door near either end;
docs/spikes/99)."""
ENTRY_AT = 0.3
"""Where along a long front the first of a pair of entrances stands (the second
mirrors it)."""
PORTAL_W_M = (14.0, 26.0)
"""Own estimate: the width of a big store's raised entrance section, a seventh of its
front within these bounds (and at most a third of it)."""
PORTAL_FROM_M = 3.6
"""The raised section's proud panel starts this far over the floor, above the doors."""
PORTAL_OUT_M = 0.35
"""How far the raised section's panel stands proud of the wall."""
PORTAL_BACK_M = 2.5
"""How far the raised section reaches back over the roof (so it reads as a block, not
a board, from the side)."""
CANOPY_AT_M = 3.7
"""Own estimate: the underside of a store canopy over its doors and shop windows."""
CANOPY_THICK_M = 0.45
CANOPY_POST_EVERY_M = 7.5
"""Own estimate: post spacing along a plaza's canopy."""
CANOPY_FREE_M = 4.0
"""An entrance canopy no deeper than this hangs from the wall with no posts."""
FACING_COS = 0.9
"""A shopping centre's walls whose outward normal is this close to its front direction
are all front walls (a stepped front of a store and its wing of shop units)."""
WING_DEPTH_M = 45.0
"""Own choice: a big store's front wall with less building than this behind it is a
wing of shop units (strip units are 20 to 40 m deep), not the store's own front."""
STORE_GROUND_OUT_M = 3.0
"""A shopping centre's door and shop bays stand on the ground this far in front of
their wall (the highest of three points across the bay), so a store on sloping ground
or on the bump the elevation data's own roof makes keeps its doors at the car park's
level (docs/spikes/99)."""
STORE_BAND_OUT_M = 0.03
"""Those bays are drawn this far in front of the plain wall behind them (as a lowered
door is)."""
CANOPY_STEP_M = 0.5
"""A canopy along a row of shop units steps where their ground differs by more."""
ANCHOR_CAP_M = 80.0
"""Depth that counts in full when the store's own front is chosen among its front walls
(``anchor_edge``)."""
SIGN_OVER_CANOPY_M = 0.3
"""Own choice: a name board on a wall with a canopy keeps its bottom at least this far
above the slab's top (a board behind or under the slab cannot be read from the car
park; owner's play test, docs/spikes/102)."""
SIGN_BAND_MIN_M = 0.8
"""Own choice: the lowest wall above a canopy that still takes a readable board (a
plain board is 3.2 by 0.8 m)."""
SIGN_TOP_GAP_M = 0.2
"""A board above a canopy keeps this far under the top of its wall."""
FASCIA_BOARD_M = 1.2
"""Own choice: the board height a sign fascia raised over a canopy makes room for."""
FASCIA_THICK_M = 0.3
"""How far a raised sign fascia reaches back from the wall line over the roof."""


@dataclass(frozen=True)
class CanopyRun:
    """A stretch of wall with a canopy, for whatever hangs on that wall (the name
    boards go above the slab, ``saearth.generate.signs``): the wall's start and unit
    direction, the stretch along it, the slab's underside and top on the run's own
    ground, how far it reaches out, and the top of the wall above it (the parapet's
    top, or the top of a sign fascia or raised section standing there). A raised
    section over a plaza's door is a run of its own, its face ``face_out`` proud of the
    wall line."""

    building: str
    ax: float
    ay: float
    dx: float
    dy: float
    t0: float
    t1: float
    ground: float
    bottom: float
    top: float
    depth: float
    wall_top: float
    face_out: float = 0.0
    posts: tuple[tuple[float, float], ...] = ()
    """Centres of the posts under the slab's outer edge (each ``2 * POST_M`` square)."""


@dataclass(frozen=True)
class UnitDoor:
    """A drawn door bay on a shopping centre's front wall (a store entrance, a shop
    unit's door): the bay's middle on the wall, the wall's outward normal, the ground
    the bay stands on and the bay's width. The door markers of the shops in the
    building stand at these (``saearth.generate.restarts.DoorFinder``)."""

    building: str
    x: float
    y: float
    nx: float
    ny: float
    floor: float
    width: float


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
    _factors: dict[bytes, float] = field(
        default_factory=dict, init=False, repr=False, compare=False, hash=False
    )
    _norms: dict[bytes, float] = field(
        default_factory=dict, init=False, repr=False, compare=False, hash=False
    )
    """``factor`` and ``norm`` of float64 3-vectors by their bytes: pure functions of
    them, so a wall's many faces with one normal compute them once (same values to the
    bit). Other arrays are worked out every time."""

    def _factor(self, normal: F64) -> float:
        n = normal / max(float(np.linalg.norm(normal)), 1e-12)
        return self.base + self.gain * max(float(n @ np.asarray(self.sun)), 0.0)

    def factor(self, normal: F64) -> float:
        if normal.dtype != np.float64 or normal.shape != (3,):
            return self._factor(normal)
        key = normal.tobytes()
        out = self._factors.get(key)
        if out is None:
            out = self._factors[key] = self._factor(normal)
        return out

    def norm(self, normal: F64) -> float:
        """``float(np.linalg.norm(normal))``."""
        if normal.dtype != np.float64 or normal.shape != (3,):
            return float(np.linalg.norm(normal))
        key = normal.tobytes()
        out = self._norms.get(key)
        if out is None:
            out = self._norms[key] = float(np.linalg.norm(normal))
        return out


def _colour(paint: Rgb3, norm: Rgb3, k: float, n: int) -> U8:
    c = [min(max(round(128.0 * paint[i] / max(norm[i], 1.0) * k), 0), 255) for i in range(3)]
    out = np.empty((n, 4), dtype=np.uint8)
    out[:] = (c[0], c[1], c[2], 255)
    return out


_FANS: dict[int, I64] = {}


def _fan(n: int) -> I64:
    """``[[0, j, j + 1] for j in 1 .. n - 2]`` (int64), shared: callers never write to
    it (``LookBuilder.add`` stores a shifted copy)."""
    tri = _FANS.get(n)
    if tri is None:
        tri = np.array([[0, j, j + 1] for j in range(1, n - 1)], dtype=np.int64)
        tri.setflags(write=False)
        _FANS[n] = tri
    return tri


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
        self._face(pts, uv, key, cross3(pts[1] - pts[0], pts[2] - pts[0]), scale)

    def _face(self, pts: F64, uv: F64, key: str, normal: F64, scale: float) -> None:
        """``face`` with its first-corner normal already worked out."""
        if self.shade.norm(normal) < 1e-9:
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
            if self.shade.norm(normal) < 1e-9:
                return
        spec = self.looks[key]
        k = self.shade.factor(normal) * scale
        col = _colour(self.paint_of(key), spec.norm, k, pts.shape[0])
        tri = _fan(pts.shape[0])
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
        if pts.dtype != np.float64:
            self.face(pts, np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]]), key, scale=scale)
            return
        # ``cross3(pts[1] - pts[0], pts[2] - pts[0])`` from the same float64 values: the
        # same products and differences in the same order.
        x0, y0, z0_, x1, y1, z1_ = (float(v) for v in (*pts[0], *pts[2]))
        ax, ay, az = float(pts[1, 0]) - x0, float(pts[1, 1]) - y0, float(pts[1, 2]) - z0_
        bx, by, bz = x1 - x0, y1 - y0, z1_ - z0_
        normal = np.array([ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx])
        self._face(pts, np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]]), key, normal, scale)

    def panes(
        self,
        a: F64,
        b: F64,
        z0: float,
        z1: float,
        key: str,
        seed: str,
        *,
        share: float = PANE_LIT_SHARE,
        out_key: str = PANE_KEY,
        top: float = math.inf,
    ) -> None:
        """Lit panes over one bay from ``a`` to ``b`` (``z0`` its floor, ``z1`` its top):
        the bay look's ``panes``, each drawn with a seeded ``share`` (``seed`` names the
        bay: the same panes every build) as a quad of ``out_key`` just in front of the
        glass, none reaching above ``top``. By day it shows the glass's own dark colour;
        at night ``saearth.generate.nightlook`` lights it. Shopfronts use ``PANE_KEY``,
        houses and upper storeys ``WINDOW_KEY``."""
        spec = self.looks[key]
        if not spec.panes or spec.glass is None or out_key not in self.looks or share <= 0:
            return
        d = b - a
        length = float(np.hypot(*d))
        if length < 1e-6:
            return
        out = np.array([d[1], -d[0]]) / length * PANE_OUT_M
        normal = np.array([d[1], -d[0], 0.0])
        bay = _colour(self.wall_paint, spec.norm, self.shade.factor(normal), 1)[0, :3]
        glass = spec.glass
        day = [min(max(round(glass[i] * float(bay[i]) / 128.0), 0), 255) for i in range(3)]
        # One number per pane, as hash01 gives pane by pane (it works element-wise).
        lit = hash01("night/pane/" + seed, np.arange(len(spec.panes), dtype=np.int64))
        for i, (u0, v0, u1, v1) in enumerate(spec.panes):
            if float(lit[i]) >= share:
                continue
            pa, pb = a + d * u0 + out, a + d * u1 + out
            za, zb = z1 - v1 * (z1 - z0), z1 - v0 * (z1 - z0)
            if zb > top + 1e-3:
                continue
            pts = np.array(
                [[pa[0], pa[1], za], [pb[0], pb[1], za], [pb[0], pb[1], zb], [pa[0], pa[1], zb]]
            )
            col = np.tile(np.array([*day, 255], dtype=np.uint8), (4, 1))
            uv = np.array([[0.0, 1.0], [1.0, 1.0], [1.0, 0.0], [0.0, 0.0]])
            tri = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)
            self.out.add(pts, tri, col, uv, out_key)
            self.counter["panes"] = self.counter.get("panes", 0) + 2

    def windows(
        self,
        a: F64,
        c: F64,
        bays: tuple[int, int],
        z0: float,
        z1: float,
        storey: float,
        key: str,
        seed: str,
        share: float,
    ) -> None:
        """Lit windows of a wall drawn with the bay look ``key`` from ``a`` to ``c``
        (bays ``bays[0]`` to ``bays[1]`` of the edge, one texture repeat a bay) between
        ``z0`` and ``z1`` in storeys of ``storey`` (one repeat a storey, the texture's
        top at each storey's top): panes only, a seeded ``share`` of them, ``WINDOW_KEY``
        (docs/spikes/47)."""
        if share <= 0 or storey <= 0 or not self.looks[key].panes:
            return
        j0, j1 = bays
        if j1 <= j0:
            return
        step = (c - a) / (j1 - j0)
        s = 0
        while z0 + s * storey < z1 - 0.5:
            zs = z0 + s * storey
            for j in range(j0, j1):
                self.panes(
                    a + step * (j - j0),
                    a + step * (j - j0 + 1),
                    zs,
                    zs + storey,
                    key,
                    f"{seed}/{j}/{s}",
                    share=share,
                    out_key=WINDOW_KEY,
                    top=z1,
                )
            s += 1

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
        normal = cross3(pts[1] - pts[0], pts[2] - pts[0])
        if abs(normal[2]) > 0.999 * self.shade.norm(normal):
            uv = pts[:, :2] / np.array([spec.width_m, spec.height_m])
        else:
            d = e / max(self.shade.norm(e), 1e-12)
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


POST_BAY_CLEAR_M = 0.15
"""A porch post keeps this far (beyond its own half width) from the edge of the
stair's bay, the steps' width centred on the door."""


def porch_posts(mid: float, width: float, door_t: float, stair_w: float) -> list[float]:
    """Positions along the wall of a porch's posts: one inside each outer corner and,
    on a porch wider than 5 m, one in the middle; a post that would stand in the bay
    where the steps come down from the deck (``stair_w`` wide, centred on ``door_t``)
    moves to the nearer side of the bay while it stays on the deck, else it goes."""
    lo, hi = mid - width / 2 + 0.25, mid + width / 2 - 0.25
    wanted = [lo, hi] + ([mid] if width > 5.0 else [])
    half = stair_w / 2 + POST_M / 2 + POST_BAY_CLEAR_M
    b0, b1 = door_t - half, door_t + half
    out: list[float] = []
    for t in wanted:
        if b0 < t < b1:
            t = b0 if t - b0 <= b1 - t else b1
            if not lo - 1e-9 <= t <= hi + 1e-9:
                other = b1 if t == b0 else b0
                if not lo - 1e-9 <= other <= hi + 1e-9:
                    continue
                t = other
        if all(abs(t - u) >= 2 * POST_M for u in out):
            out.append(t)
    return sorted(out)


def _out_rect(a: F64, d: F64, nrm: F64, t0: float, t1: float, depth: float) -> F64:
    """Counter-clockwise rectangle standing out from a wall: from ``t0`` to ``t1``
    along the wall (start ``a``, unit direction ``d``), ``depth`` along the outward
    normal ``nrm``."""
    q0, q1 = a + d * t0, a + d * t1
    return np.array([q0, q0 + nrm * depth, q1 + nrm * depth, q1])


def _band_rect(a: F64, d: F64, nrm: F64, t0: float, t1: float, n0: float, n1: float) -> F64:
    """Counter-clockwise rectangle along a wall from ``t0`` to ``t1`` and between the
    offsets ``n0 < n1`` along the outward normal (negative: inside the outline)."""
    q0, q1 = a + d * t0, a + d * t1
    return np.array([q0 + nrm * n0, q0 + nrm * n1, q1 + nrm * n1, q1 + nrm * n0])


def entry_offsets(length: float) -> tuple[float, ...]:
    """Where a big store's entrances stand along a front edge of ``length``: the middle,
    or two near either end of a long front (``ENTRY_PAIR_M``; the first is the main
    entrance, docs/spikes/99)."""
    if length >= ENTRY_PAIR_M:
        return (ENTRY_AT * length, (1.0 - ENTRY_AT) * length)
    return (0.5 * length,)


def _second_entry(grid: list[float], door_j: int, length: float) -> int | None:
    """The bay of a long front's second entrance: the bay holding the mirror of the
    main door (``entry_offsets``), when it is at least two bays away."""
    if length < ENTRY_PAIR_M:
        return None
    t = length - (grid[door_j] + grid[door_j + 1]) / 2.0
    for j in range(len(grid) - 1):
        if grid[j] <= t < grid[j + 1]:
            return j if abs(j - door_j) >= 2 else None
    return None


def depth_behind(ring: F64, k: int) -> float:
    """How much building stands behind edge ``k`` of a counter-clockwise ring: from the
    edge's middle straight in to where the outline is left again."""
    from saearth.generate._doorpoint import ray_exit

    a, c = ring[k], ring[(k + 1) % len(ring)]
    length = float(np.hypot(*(c - a)))
    if length < 1e-9:
        return 0.0
    d = (c - a) / length
    inward = (-d[1], d[0])
    mid = (a + c) / 2.0
    t = ray_exit(float(mid[0] + inward[0] * 1e-3), float(mid[1] + inward[1] * 1e-3), *inward, ring)
    return 0.0 if t is None else float(t)


def facing_edges(ring: F64, front: tuple[float, float], min_len: float) -> list[int]:
    """Edges of a counter-clockwise ring at least ``min_len`` long whose outward normal
    is within ``FACING_COS`` of ``front``."""
    out = []
    for k in range(len(ring)):
        a, c = ring[k], ring[(k + 1) % len(ring)]
        length = float(np.hypot(*(c - a)))
        if length < min_len:
            continue
        if (c[1] - a[1]) / length * front[0] - (c[0] - a[0]) / length * front[1] >= FACING_COS:
            out.append(k)
    return out


def anchor_edge(ring: F64, front: tuple[float, float], min_len: float = 8.0) -> int | None:
    """The front wall of a store's own sales floor among the walls facing ``front``: the
    longest with the most building behind it (length times depth, the depth counted up
    to ``ANCHOR_CAP_M``), so a shallow wing of shop units beside it is passed over."""
    best: tuple[float, int] | None = None
    for k in facing_edges(ring, front, min_len):
        a, c = ring[k], ring[(k + 1) % len(ring)]
        score = float(np.hypot(*(c - a))) * min(depth_behind(ring, k), ANCHOR_CAP_M)
        if best is None or score > best[0] + 1e-9:
            best = (score, k)
    return None if best is None else best[1]


def looks_have(looks: FacadeLooks, facade: str, band: str) -> bool:
    """Whether the look keys made for a facade include a ground band of ``band``."""
    prefix = f"f/{facade}/{band}@"
    return any(k.startswith(prefix) for k in looks.specs)


def dock_bays(n: int, docks: int) -> list[int]:
    """Bays of a back wall of ``n`` bays that get a loading door: up to ``docks``, every
    other bay around the middle."""
    count = min(docks, max(n // 2, 0))
    if count <= 0:
        return []
    start = n // 2 - (count - 1)
    return [j for j in (start + 2 * i for i in range(count)) if 0 <= j < n]


LIT_FACING = 0.3
"""Lit windows go on the walls whose outward normal faces the street at least this much
(cosine); all walls of a building with no street front."""


def _lit_windows(
    bid: str, style: BuildingStyle, outer: F64, bay: float, at: Placed, spec: LookSpec
) -> tuple[frozenset[int], float]:
    """(edges of the outer ring that get lit windows, the share of their panes lit) for
    about ``nightlook.window_count`` lit panes on the building's street walls."""
    count = window_count(bid, style.cls)
    if count <= 0 or not spec.panes or spec.metric:
        return frozenset(), 0.0
    f = None if style.front is None else np.asarray(style.front, dtype=np.float64)
    storeys = max(1, math.ceil((at.eave_z - at.floor) / max(at.storey, 1e-6) - 0.25))
    edges = []
    panes = 0
    for k in range(len(outer)):
        a, c = outer[k], outer[(k + 1) % len(outer)]
        length = float(np.hypot(*(c - a)))
        if length < MIN_BAY_EDGE_M:
            continue
        normal = np.array([c[1] - a[1], -(c[0] - a[0])]) / length
        if f is not None and float(normal @ f) < LIT_FACING:
            continue
        edges.append(k)
        panes += max(1, round(length / bay)) * storeys * len(spec.panes)
    if not panes:
        return frozenset(), 0.0
    return frozenset(edges), min(1.0, count / panes)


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


@dataclass(frozen=True)
class DoorSpot:
    """A drawn door (for the door walk and its steps): the door's centre on the wall,
    the wall's outward normal, the floor, and the step in front of it (a porch deck or
    a stoop; ``none``: the door opens at floor height)."""

    building: str
    x: float
    y: float
    nx: float
    ny: float
    floor: float
    step_top: float
    """Top of the porch deck or stoop (the floor when there is none)."""
    step_depth: float
    """How far the deck or stoop stands out from the wall."""
    step_width: float
    step: str
    """``porch``, ``stoop`` or ``none``."""


DOOR_WALK_M = 1.2
"""Own choice: the width of the steps down from a stoop and of the walk to the street."""


def _door_edge(
    b: Building,
    outer: F64,
    fe: int | None,
    style: BuildingStyle,
    door_at: tuple[float, float, float, float] | None,
    party: Callable[[str, F64, F64], bool] | None,
) -> tuple[int | None, float | None]:
    """(edge of the drawn outer ring holding the door, door centre along it); without
    ``door_at``, the street front with its middle bay (None)."""
    if style.front_kind not in ("door", "shop", "entrance") or door_at is None:
        return fe, None
    px, py = door_at[0], door_at[1]
    best: tuple[float, int, float] | None = None
    for k in range(len(outer)):
        a, c = outer[k], outer[(k + 1) % len(outer)]
        length = float(np.hypot(*(c - a)))
        if length < MIN_BAY_EDGE_M:
            continue
        if b.attached and party is not None and party(b.id, a, c):
            continue
        d = (c - a) / length
        t = float(np.clip((px - a[0]) * d[0] + (py - a[1]) * d[1], 0.0, length))
        q = a + d * t
        dist = float(np.hypot(q[0] - px, q[1] - py))
        if best is None or (dist, k) < best[:2]:
            best = (dist, k, t)
    if best is None:
        return fe, None
    return best[1], best[2]


def _bay_grid(length: float, n: int, centre: float | None) -> tuple[list[float], int]:
    """Bay boundaries along an edge of ``n`` equal bays and the door bay's index. With
    ``centre`` the grid is shifted so that a whole bay is centred there (the part bays
    left at the two ends are plain wall); else the plain grid and the middle bay."""
    bw = length / n
    plain = [length * j / n for j in range(n + 1)]
    if centre is None:
        return plain, n // 2
    centre = min(max(centre, bw / 2), length - bw / 2)
    o = (centre - bw / 2) % bw
    if o < 0.02 * bw or o > 0.98 * bw:
        o = 0.0
    m = math.floor((length - o) / bw + 1e-9)
    if m < 1:
        return plain, n // 2
    grid = [o + bw * j for j in range(m + 1)]
    door_j = min(max(round((centre - bw / 2 - o) / bw), 0), m - 1)
    return grid, door_j


SHOP_UNIT_M = 12.0
"""Own choice: a long shopfront is a row of shop units this wide, each with its own
door piece (the shopping centre's 198 m blank wall, docs/spikes/36 and 38)."""


def _shop_units(slots: list[str], door_j: int, bay_m: float) -> list[str]:
    """A shopfront band of at least two shop units gets a shop door piece every
    ``SHOP_UNIT_M``, counted from the real door's bay (the extra doors are drawn only;
    the real door keeps its markers and walk)."""
    n = len(slots)
    unit = max(2, round(SHOP_UNIT_M / max(bay_m, 0.5)))
    if n < 2 * unit:
        return slots
    out = list(slots)
    for j in range(n):
        if out[j] == "shop" and (j - door_j) % unit == 0:
            out[j] = "shopdoor"
    return out


def _edge_slots(
    n: int, kind: str, is_front: bool, is_door: bool, door_j: int, bay_m: float = 0.0
) -> list[str]:
    """Bay kinds of a ground band of ``n`` bays: the street front's band
    (``_door_slot``) with its door at ``door_j``; the door bay alone on another wall (a
    mapped entrance); else windows. With ``bay_m`` a long shopfront is split into shop
    units (``_shop_units``)."""
    if is_front and kind != "none":
        if is_door or kind not in ("door", "shop"):
            slots = _door_slot(n, kind, door_j)
            return _shop_units(slots, door_j, bay_m) if kind == "shop" and bay_m > 0 else slots
        # The door is on another wall: the front keeps its windows.
        if kind == "shop":
            return _shop_units(["shop"] * n, n // 2, bay_m) if bay_m > 0 else ["shop"] * n
        return ["upper"] * n
    if is_door and kind in ("door", "shop", "entrance"):
        slots = ["upper"] * n
        slots[door_j] = "shopdoor" if kind == "shop" else "door"
        return slots
    return ["upper"] * n


def _door_slot(n: int, kind: str, door_j: int | None = None) -> list[str]:
    """Bay kinds along a street-side ground band of ``n`` bays (the door at ``door_j``,
    the middle bay by default)."""
    j = n // 2 if door_j is None else door_j
    if kind == "shop":
        slots = ["shop"] * n
        slots[j] = "shopdoor"
        return slots
    if kind == "garage":
        return ["garage"] * n
    if kind == "dock":
        return ["dock" if (k % 2 == 1 or n == 1) else "upper" for k in range(n)]
    # ``door`` and ``entrance`` (a big store's plain front: its door bay only).
    slots = ["upper"] * n
    slots[j] = "door"
    return slots


PORTAL_KEY = "x/portal"
"""The look of raised entrance sections and store canopies (the preset's ``portal``
default, else its ``canopy`` look)."""


def _portal(
    p: Painter,
    a: F64,
    d: F64,
    nrm: F64,
    t0: float,
    t1: float,
    floor: float,
    eave_z: float,
    parapet: float,
    rise: float,
    collision: list[tuple[F64, I64]],
) -> None:
    """A raised entrance section over a store's doors: a panel standing proud of the
    wall from above the doors to ``rise`` over the parapet, and a block behind it over
    the roof, so it reads as a solid tower from the side (docs/spikes/99)."""
    z_top = eave_z + parapet + rise
    z0 = min(floor + PORTAL_FROM_M, eave_z - 0.5)
    p.what = "portal"
    front = _band_rect(a, d, nrm, t0, t1, 0.0, PORTAL_OUT_M)
    p.box(front, z0, z_top, PORTAL_KEY, PORTAL_KEY)
    p.metric_face(np.column_stack([front, np.full(4, z0)]), PORTAL_KEY, down=True)
    back = _band_rect(a, d, nrm, t0, t1, -PORTAL_BACK_M, 0.0)
    p.box(back, eave_z, z_top, PORTAL_KEY, PORTAL_KEY)
    collision.append(_box_mesh(front, z0, z_top))
    collision.append(_box_mesh(back, eave_z, z_top))
    p.what = "walls"


def _canopy(
    p: Painter,
    a: F64,
    d: F64,
    nrm: F64,
    span: tuple[float, float],
    floor: float,
    base: float,
    depth: float,
    posts: bool,
    collision: list[tuple[F64, I64]],
) -> tuple[tuple[float, float], ...] | None:
    """A flat canopy along a wall from ``span[0]`` to ``span[1]``, ``depth`` deep, its
    underside ``CANOPY_AT_M`` over the floor; with ``posts`` it stands on a row of posts
    along its outer edge (a plaza's covered walk), else it hangs from the wall. Returns
    the posts' centres, or None when the stretch is too short for a canopy."""
    t0, t1 = span
    if t1 - t0 < 1.0:
        return None
    post_at: list[tuple[float, float]] = []
    z0 = floor + CANOPY_AT_M
    z1 = z0 + CANOPY_THICK_M
    slab = _band_rect(a, d, nrm, t0, t1, 0.02, depth)
    p.what = "canopy"
    p.box(slab, z0, z1, PORTAL_KEY, PORTAL_KEY)
    p.metric_face(np.column_stack([slab, np.full(4, z0)]), "x/soffit", down=True)
    collision.append(_box_mesh(slab, z0, z1))
    if posts:
        n = max(1, round((t1 - t0) / CANOPY_POST_EVERY_M))
        for i in range(n + 1):
            t = min(max(t0 + (t1 - t0) * i / n, t0 + POST_M), t1 - POST_M)
            centre = a + d * t + nrm * (depth - 0.35)
            sq = _rect(centre, d, POST_M, POST_M)
            p.box(sq, base, z0, PORTAL_KEY, None)
            collision.append(_box_mesh(sq, base, z0))
            post_at.append((float(centre[0]), float(centre[1])))
    p.what = "walls"
    return tuple(post_at)


def _sign_fascia(
    p: Painter,
    a: F64,
    d: F64,
    nrm: F64,
    span: tuple[float, float],
    slab_top: float,
    wall_top: float,
    key: str,
    collision: list[tuple[F64, I64]],
) -> float:
    """The top of the wall above a canopy, raised where it is too low for a readable
    name board: a wall with less than ``SIGN_BAND_MIN_M`` (plus the gaps) above the
    slab gets a sign fascia on the wall line, in the wall's own look, tall enough for
    a board of ``FASCIA_BOARD_M`` (the board never goes on the canopy's outer edge;
    owner, docs/spikes/102). A wall high enough is left as it is."""
    if wall_top >= slab_top + SIGN_OVER_CANOPY_M + SIGN_BAND_MIN_M + SIGN_TOP_GAP_M - 1e-6:
        return wall_top
    top = slab_top + SIGN_OVER_CANOPY_M + FASCIA_BOARD_M + SIGN_TOP_GAP_M
    panel = _band_rect(a, d, nrm, span[0], span[1], -FASCIA_THICK_M, 0.0)
    p.what = "fascia"
    p.box(panel, wall_top, top, key, key)
    collision.append(_box_mesh(panel, wall_top, top))
    p.what = "walls"
    return top


def _store_extras(
    p: Painter,
    style: BuildingStyle,
    bay: float,
    entry_bays: list[tuple[F64, F64, float, list[tuple[float, float]]]],
    canopy_spans: list[tuple[F64, F64, float, float, float]],
    portal_spots: list[tuple[F64, F64, float, float, float]],
    levels: tuple[float, float, float],
    collision: list[tuple[F64, I64]],
    building: str = "",
    plain: str | None = None,
    canopy_out: list[CanopyRun] | None = None,
) -> None:
    """A shopping centre's raised entrance sections and canopies: over each entrance of
    a big store (a section a seventh of the front wide within ``PORTAL_W_M``, its canopy
    hanging from the wall or on posts when deep), along each run of shop units (a
    covered walk on posts), and over a plaza's door. Each stands on its bays' own
    ground (the last value of every item). ``levels``: base, eave and parapet height.

    Every canopy drawn is reported in ``canopy_out`` (``CanopyRun``) with the top of
    the wall above it; along a run of shop units that wall is raised by a sign fascia
    in the look ``plain`` where it is too low for a board (``_sign_fascia``)."""
    base, eave_z, parapet = levels
    wall_top = eave_z + parapet

    def report(
        a: F64,
        d: F64,
        span: tuple[float, float],
        z0: float,
        top: float,
        posts: tuple[tuple[float, float], ...],
        face_out: float = 0.0,
    ) -> None:
        if canopy_out is None:
            return
        canopy_out.append(
            CanopyRun(
                building,
                float(a[0]),
                float(a[1]),
                float(d[0]),
                float(d[1]),
                float(span[0]),
                float(span[1]),
                float(z0),
                float(z0 + CANOPY_AT_M),
                float(z0 + CANOPY_AT_M + CANOPY_THICK_M),
                float(style.canopy_m),
                float(top),
                float(face_out),
                posts,
            )
        )

    for ea, ed, elen, centres in entry_bays:
        enrm = np.array([ed[1], -ed[0]])
        w = min(max(elen / 7.0, PORTAL_W_M[0]), PORTAL_W_M[1], elen / 3.0)
        for tc, z0 in centres:
            t0, t1 = max(tc - w / 2.0, 0.0), min(tc + w / 2.0, elen)
            if style.portal_m > 0:
                _portal(p, ea, ed, enrm, t0, t1, z0, eave_z, parapet, style.portal_m, collision)
            if style.canopy_m > 0:
                span = (t0 + 1.0, t1 - 1.0)
                posts = _canopy(
                    p,
                    ea,
                    ed,
                    enrm,
                    span,
                    z0,
                    base,
                    style.canopy_m,
                    style.canopy_m > CANOPY_FREE_M,
                    collision,
                )
                if posts is not None:
                    raised = style.portal_m > 0
                    report(
                        ea,
                        ed,
                        span,
                        z0,
                        wall_top + (style.portal_m if raised else 0.0),
                        posts,
                        PORTAL_OUT_M if raised else 0.0,
                    )
    if style.canopy_m > 0:
        for sa, sd, s0, s1, z0 in canopy_spans:
            snrm = np.array([sd[1], -sd[0]])
            posts = _canopy(p, sa, sd, snrm, (s0, s1), z0, base, style.canopy_m, True, collision)
            if posts is None:
                continue
            top = wall_top
            if plain is not None:
                slab_top = z0 + CANOPY_AT_M + CANOPY_THICK_M
                top = _sign_fascia(p, sa, sd, snrm, (s0, s1), slab_top, wall_top, plain, collision)
            report(sa, sd, (s0, s1), z0, top, posts)
    if style.portal_m > 0:
        for sa, sd, door_t, slen, z0 in portal_spots:
            snrm = np.array([sd[1], -sd[0]])
            w = min(max(2.0 * bay, 8.0), slen / 3.0)
            t0, t1 = max(door_t - w / 2.0, 0.0), min(door_t + w / 2.0, slen)
            _portal(p, sa, sd, snrm, t0, t1, z0, eave_z, parapet, style.portal_m, collision)
            if style.canopy_m > 0:
                # The raised section's face above the covered walk, proud of the wall.
                report(sa, sd, (t0, t1), z0, wall_top + style.portal_m, (), PORTAL_OUT_M)


def _bay_grounds(
    ground_at: Callable[[F64], F64],
    a: F64,
    d: F64,
    grid: list[float],
    lo: float,
    hi: float,
) -> list[float]:
    """The ground each bay of a wall stands on: the highest of three points across the
    bay ``STORE_GROUND_OUT_M`` in front of the wall, between ``lo`` and ``hi``."""
    nrm = np.array([d[1], -d[0]])
    ts = []
    for j in range(len(grid) - 1):
        w = grid[j + 1] - grid[j]
        ts += [grid[j] + 0.15 * w, grid[j] + 0.5 * w, grid[j + 1] - 0.15 * w]
    pts = a[None, :] + np.asarray(ts)[:, None] * d[None, :] + nrm[None, :] * STORE_GROUND_OUT_M
    g = np.asarray(ground_at(pts), dtype=np.float64).reshape(-1, 3).max(axis=1)
    return [float(min(max(round(float(z), 2), lo), hi)) for z in g]


def _canopy_runs(
    grid: list[float], zs: list[float], slots: list[str]
) -> list[tuple[float, float, float]]:
    """(start, end, ground) runs of a row of shop bays whose ground stays within
    ``CANOPY_STEP_M`` of the run's first bay (the run takes its highest ground)."""
    out: list[tuple[float, float, float]] = []
    j = 0
    n = len(grid) - 1
    while j < n:
        m = j
        while m + 1 < n and abs(zs[m + 1] - zs[j]) <= CANOPY_STEP_M:
            m += 1
        out.append((grid[j], grid[m + 1], max(zs[j : m + 1])))
        j = m + 1
    return out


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
    door_at: tuple[float, float, float, float] | None = None,
    door_out: list[DoorSpot] | None = None,
    door_low: float | None = None,
    ground_at: Callable[[F64], F64] | None = None,
    canopy_out: list[CanopyRun] | None = None,
    unit_door_out: list[UnitDoor] | None = None,
    tri_fn: Callable[..., tuple[F64, I64] | None] = triangulate,
) -> list[tuple[F64, I64]]:
    """Add one building (see the module docstring); returns extra collision boxes.

    ``door_at`` is the door from ``_doorpoint.door_point`` (point on the outline and the
    way it faces): the door bay is centred on it, on the drawn wall nearest it (a mapped
    entrance may be on another wall than the street front), so the door piece, the
    door markers and the door walk agree. Without it the door is the middle bay of the
    street front. ``door_out`` receives the drawn door (``DoorSpot``).

    ``door_low`` moves the door down its wall to that height (the ground in front of
    it): the door bay is drawn there, over the walk-out storey, and the bay at the
    floor keeps a window, so a door high over a falling street needs no stair
    (docs/spikes/30).

    ``ground_at`` (the terrain height at (n, 2) points): a shopping centre's walls are
    drawn plain from the foundation up, with every door, shop and dock bay standing on
    its own ground (``_bay_grounds``), and its canopies and raised sections on theirs
    (docs/spikes/99).

    ``canopy_out`` receives every canopy drawn along a wall (``CanopyRun``) and
    ``unit_door_out`` every door bay of a shopping centre's front walls
    (``UnitDoor``), in ring and bay order. ``tri_fn``: ``triangulate`` or one that
    gives the same answers (the caller's memo of it)."""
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
        tri = tri_fn(drawn[0], drawn[1:])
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
    de, d_centre = _door_edge(b, outer, fe, style, door_at, party)
    # A shopping centre's back wall takes its loading doors (docs/spikes/99).
    be = (
        front_edge(outer, (-style.front[0], -style.front[1]))
        if style.docks > 0 and style.front is not None
        else None
    )
    # A shopping centre: every wall facing its front is a front wall; its door wall is
    # the store's own front (entrances) or the plaza's door row, a shallow wing beside a
    # big store is a row of shop units (docs/spikes/99).
    store_fronts = (
        set(facing_edges(outer, style.front, MIN_BAY_EDGE_M))
        if style.store and style.front is not None
        else set()
    )
    entry_bays: list[tuple[F64, F64, float, list[tuple[float, float]]]] = []
    canopy_spans: list[tuple[F64, F64, float, float, float]] = []
    portal_spots: list[tuple[F64, F64, float, float, float]] = []
    store_door_z: float | None = None
    bay = bay_m
    upper_metric = looks[upper].metric
    parapet = style.parapet_m if form == "flat" else 0.0
    one_storey = at.ground_h >= at.eave_z - at.floor - 1e-6
    lit_edges, lit = _lit_windows(b.id, style, outer, bay, at, looks[upper])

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
            store_wall = (
                style.store
                and ground_at is not None
                and r_idx == 0
                and not is_party
                and length >= MIN_BAY_EDGE_M
            )
            walkout = (
                at.ground_min is not None
                and floor - at.ground_min > WALKOUT_M
                and not is_party
                and length >= MIN_BAY_EDGE_M
            )
            if store_wall:
                # Plain from the foundation up; its bays stand on their own ground.
                p.what = "walls"
                p.metric_quad(a, c, base, eave_z, plain, run)
            elif walkout:
                low = walkout_bottom(floor, base, at.storey)
                if low > base + 1e-6:
                    p.what = "foundation"
                    p.metric_quad(a, c, base, low, "x/foundation", run)
                p.what = "basement"
                if upper_metric:
                    p.metric_quad(a, c, low, floor, upper, run)
                else:
                    nb = max(1, round(length / bay))
                    below = (floor - low) / at.storey
                    p.quad(a, c, low, floor, upper, (0.0, float(nb), below, 0.0))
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
            on_door = r_idx == 0 and k == de
            grid, door_j = _bay_grid(length, n, d_centre if on_door else None)
            n = len(grid) - 1
            d_unit = (c - a) / length
            zs = (
                _bay_grounds(ground_at, a, d_unit, grid, base + 0.2, floor + parapet)
                if store_wall and ground_at is not None
                else [floor] * n
            )
            if r_idx == 0 and (k in store_fronts or (style.store and k == de)):
                # A shopping centre's front wall (see above).
                if style.front_kind == "entrance" and on_door:
                    slots = _edge_slots(n, "entrance", True, True, door_j, length / n)
                    j2 = _second_entry(grid, door_j, length)
                    if j2 is not None and slots[j2] == "upper":
                        slots[j2] = "door"
                    entry_bays.append(
                        (
                            a.copy(),
                            d_unit.copy(),
                            length,
                            [
                                ((grid[j] + grid[j + 1]) / 2.0, zs[j])
                                for j in range(n)
                                if slots[j] == "door"
                            ],
                        )
                    )
                elif style.front_kind == "shop" or (
                    style.front_kind == "entrance"
                    and depth_behind(outer, k) < WING_DEPTH_M
                    and looks_have(looks, fac, "shop")
                ):
                    slots = _edge_slots(n, "shop", True, on_door, door_j, length / n)
                    if length >= 2.0:
                        for s0, s1, z0 in _canopy_runs(grid, zs, slots):
                            canopy_spans.append((a.copy(), d_unit.copy(), s0, s1, z0))
                    if on_door and style.front_kind == "shop" and length >= 12.0:
                        door_t = (grid[door_j] + grid[door_j + 1]) / 2.0
                        portal_spots.append((a.copy(), d_unit.copy(), door_t, length, zs[door_j]))
                else:
                    slots = ["upper"] * n
                if unit_door_out is not None:
                    for j in range(n):
                        if slots[j] in ("door", "shopdoor"):
                            mid = a + d_unit * ((grid[j] + grid[j + 1]) / 2.0)
                            unit_door_out.append(
                                UnitDoor(
                                    b.id,
                                    float(mid[0]),
                                    float(mid[1]),
                                    float(d_unit[1]),
                                    float(-d_unit[0]),
                                    float(zs[j]),
                                    float(grid[j + 1] - grid[j]),
                                )
                            )
            else:
                slots = _edge_slots(
                    n, style.front_kind, r_idx == 0 and k == fe, on_door, door_j, length / n
                )
            if r_idx == 0 and k == be and k != fe and not is_party:
                for j in dock_bays(n, style.docks):
                    if slots[j] == "upper":
                        slots[j] = "dock"
            if store_wall:
                # Each door, shop and dock bay on its own ground (docs/spikes/99).
                nrm_k = np.array([d_unit[1], -d_unit[0]]) * STORE_BAND_OUT_M
                for j in range(n):
                    kind = slots[j]
                    if kind == "upper":
                        continue
                    key = band_key(fac, kind, at.ground_h)
                    q0, q1 = a + d_unit * grid[j] + nrm_k, a + d_unit * grid[j + 1] + nrm_k
                    p.what = "doors"
                    p.quad(
                        q0, q1, zs[j], zs[j] + at.ground_h, key, (float(j), float(j + 1), 0.0, -1.0)
                    )
                    if kind == "shop":
                        p.panes(q0, q1, zs[j], zs[j] + at.ground_h, key, f"{b.id}/{r_idx}/{k}/{j}")
                    p.what = "walls"
                if on_door and slots[door_j] in ("door", "shopdoor"):
                    store_door_z = zs[door_j]
                if parapet > 0:
                    p.what = "parapet"
                    p.metric_quad(a, c, eave_z, eave_z + parapet, plain, run)
                    p.metric_quad(c, a, eave_z, eave_z + parapet, plain, run, scale=0.8)
                    p.what = "walls"
                run += length
                continue
            if door_low is not None and on_door and slots[door_j] in ("door", "shopdoor"):
                # The door moves down the wall to the ground (docs/spikes/30).
                low_kind = slots[door_j]
                slots[door_j] = "shop" if low_kind == "shopdoor" else "upper"
                out_n = np.array([d_unit[1], -d_unit[0]]) * 0.03
                p.what = "doors"
                p.quad(
                    a + d_unit * grid[door_j] + out_n,
                    a + d_unit * grid[door_j + 1] + out_n,
                    door_low,
                    door_low + at.ground_h,
                    band_key(fac, low_kind, at.ground_h),
                    (float(door_j), float(door_j + 1), 0.0, -1.0),
                )
                p.what = "walls"
            for t0, t1 in ((0.0, grid[0]), (grid[-1], length)):
                if t1 - t0 > 1e-3:
                    # Part bays left where the door bay is centred on the door: plain.
                    p.metric_quad(a + d_unit * t0, a + d_unit * t1, floor, top, plain, run + t0)
            # Ground band, in runs of equal bay kinds.
            j = 0
            while j < n:
                m = j
                while m + 1 < n and slots[m + 1] == slots[j]:
                    m += 1
                kind = slots[j]
                pa = a + d_unit * grid[j]
                pc = a + d_unit * grid[m + 1]
                if kind == "upper":
                    if upper_metric:
                        p.metric_quad(pa, pc, floor, g_top, upper, run + grid[j])
                    else:
                        p.quad(pa, pc, floor, g_top, upper, (float(j), float(m + 1), 0.0, -1.0))
                        p.windows(
                            pa,
                            pc,
                            (j, m + 1),
                            floor,
                            g_top,
                            g_top - floor,
                            upper,
                            f"w/{b.id}/{r_idx}/{k}/g",
                            lit if r_idx == 0 and k in lit_edges else 0.0,
                        )
                else:
                    key = band_key(fac, kind, at.ground_h)
                    p.what = "doors"
                    p.quad(pa, pc, floor, g_top, key, (float(j), float(m + 1), 0.0, -1.0))
                    p.what = "walls"
                    if kind == "shop":
                        for jj in range(j, m + 1):
                            p.panes(
                                a + d_unit * grid[jj],
                                a + d_unit * grid[jj + 1],
                                floor,
                                g_top,
                                key,
                                f"{b.id}/{r_idx}/{k}/{jj}",
                            )
                j = m + 1
            # Upper storeys over the whole bays (the part bays are plain wall).
            ua, uc = a + d_unit * grid[0], a + d_unit * grid[-1]
            if not one_storey and top > g_top + 1e-3:
                if upper_metric:
                    p.metric_quad(ua, uc, g_top, top, upper, run + grid[0])
                else:
                    storeys = (top - g_top) / at.storey
                    p.quad(ua, uc, g_top, top, upper, (0.0, float(n), 0.0, -storeys))
                    p.windows(
                        ua,
                        uc,
                        (0, n),
                        g_top,
                        top,
                        at.storey,
                        upper,
                        f"w/{b.id}/{r_idx}/{k}",
                        lit if r_idx == 0 and k in lit_edges else 0.0,
                    )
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
        if b.row_trim is not None:
            # A terrace's roof ends flush on its party walls: an overhang there would
            # lie in the neighbour's roof plane and flicker against it.
            e_l = half_l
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
            if b.row_trim is not None:
                # On a terrace the stack stands on the party wall at the ridge: here
                # at the ridge's + end, just inside the house's own gable, so each
                # house of a row puts its stack on a different party wall.
                pos = centre + axis * (half_l - CHIMNEY_M / 2 - CHIMNEY_PARTY_GAP_M)
            sq = _rect(pos, axis, CHIMNEY_M / 2, CHIMNEY_M / 2)
            p.box(sq, eave_z, top_z + CHIMNEY_ABOVE_M, "x/chimney", "x/chimney")
    else:
        tri = tri_fn(drawn[0], drawn[1:])
        if tri is None and len(drawn) > 1:
            tri = tri_fn(drawn[0])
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

    # --- shopping-centre fronts (docs/spikes/99) ----------------------------------
    _store_extras(
        p,
        style,
        bay,
        entry_bays,
        canopy_spans,
        portal_spots,
        (base, eave_z, parapet),
        collision,
        building=b.id,
        plain=plain,
        canopy_out=canopy_out,
    )

    # --- street side extras (at the door) ---------------------------------------
    xe = de if de is not None else fe
    if xe is not None:
        a, c = outer[xe], outer[(xe + 1) % len(outer)]
        length = float(np.hypot(*(c - a)))
        d = (c - a) / length
        nrm = np.array([d[1], -d[0]])
        n = max(1, round(length / bay))
        grid, door_j = _bay_grid(length, n, d_centre if xe == de else None)
        door_t = (grid[door_j] + grid[door_j + 1]) / 2.0
        step_kind, step_top, step_depth, step_width = "none", floor, 0.0, DOOR_WALK_M
        if store_door_z is not None:
            step_top = store_door_z
        drop = floor - at.ground_min if at.ground_min is not None else 0.0
        if door_low is not None:
            step_top = door_low
            drop = math.inf  # no porch or stoop at the floor: the door is down below
        if style.porch and pitched and length >= 3.5 and drop <= WALKOUT_M:
            p.what = "porch"
            w = min(length - 1.0, 7.5)
            mid = min(max(door_t, w / 2), length - w / 2)
            depth = 2.2
            deck = _out_rect(a, d, nrm, mid - w / 2, mid + w / 2, depth)
            deck_top = floor + PORCH_DECK_M
            p.box(deck, base, deck_top, "x/porch", "x/porch")
            collision.append(_box_mesh(deck, base, deck_top))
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
            # The porch roof is walkable (docs/spikes/30): one sloped quad.
            collision.append((top_pts.copy(), np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)))
            # Posts at the outer corners (and the middle of a wide porch), none in the
            # stair's bay at the door (docs/spikes/54, fault 7).
            stair_w = min(DOOR_WALK_M + 0.4, max(w - 1.0, 0.8))
            post_ts = porch_posts(mid, w, door_t, stair_w)
            for t_ in post_ts:
                cpos = a + d * t_ + nrm * (depth - 0.25)
                sq = _rect(cpos, d, POST_M / 2, POST_M / 2)
                p.box(sq, deck_top, z_lo, "x/soffit", None)
                collision.append(_box_mesh(sq, deck_top, z_lo))
            # Steps come down from the deck's front edge, centred on the door.
            step_kind, step_top, step_depth = "porch", deck_top, depth
            step_width = stair_w
        elif style.stoop and style.front_kind in ("door", "shop") and drop <= STOOP_DROP_M:
            p.what = "stoop"
            sw, sd, sh = STOOP_M
            mid = min(max(door_t, sw / 2), length - sw / 2)
            step = _out_rect(a, d, nrm, mid - sw / 2, mid + sw / 2, sd)
            p.box(step, base, floor + sh, "x/foundation", "x/foundation")
            collision.append(_box_mesh(step, base, floor + sh))
            step_kind, step_top, step_depth, step_width = "stoop", floor + sh, sd, sw
        if style.dock and length >= 8.0:
            p.what = "dock"
            w = min(length * 0.6, 24.0)
            mid = length / 2
            dk = _out_rect(a, d, nrm, mid - w / 2, mid + w / 2, DOCK_DEPTH_M)
            p.box(dk, base, floor + DOCK_HEIGHT_M, "x/dock", "x/dock")
            collision.append(_box_mesh(dk, base, floor + DOCK_HEIGHT_M))

        if door_out is not None and style.front_kind in ("door", "shop", "entrance") and xe == de:
            dp = a + d * door_t
            door_out.append(
                DoorSpot(
                    b.id,
                    float(dp[0]),
                    float(dp[1]),
                    float(nrm[0]),
                    float(nrm[1]),
                    float(
                        store_door_z
                        if store_door_z is not None
                        else (floor if door_low is None else door_low)
                    ),
                    float(step_top),
                    float(step_depth),
                    float(step_width),
                    step_kind,
                )
            )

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
    if any(s.portal_m > 0 or s.canopy_m > 0 for s in styles.values()):
        keys.add(PORTAL_KEY)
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
            "entrance": ("door",),
        }.get(s.front_kind, ())
        if s.docks > 0:
            kinds = (*kinds, "dock")
        if s.store and s.front_kind == "entrance" and s.shop_wing:
            kinds = (*kinds, "shop", "shopdoor")
        for kind in kinds:
            keys.add(band_key(s.facade, kind, h))
        if "shop" in kinds:
            keys.add(PANE_KEY)
    if styles:
        keys.add(WINDOW_KEY)
    return keys
