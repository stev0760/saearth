"""Clearance from drawn solid things: parked vehicles, restart points, teleport places and
mission points never stand inside, or closer than a stated clearance to, a building, a
garage, a stair or a wall (owner's play test of Cork, reports 175, 180, 181; docs/PLAN.md
PT-5, PT-6; a mission pickup on a porch stair, validation D1).

Three parts, all plain geometry in the plan (x, y in local metres):

- **Solids.** Every drawn solid thing as rings (``Solid``), by kind (``KINDS``):
  ``building`` (a walled footprint the build draws), ``roof`` (a roof on posts, open
  beneath: a fuel canopy, a carport), ``garage`` (a drawn garage: a safe house's garage,
  a drive-in service bay), ``spray`` (the stock Pay 'n' Spray building set), ``stair``
  (the drawn treads, risers and handrails of steps and door stairs, one triangle each),
  ``wall`` (fences and walls the kit draws, a band of their thickness) and ``pier`` (a
  pier deck over the water). ``SolidIndex`` holds them on a grid.
- **Spots.** What must stand clear (``Spot``): a parked vehicle is its plan box (the
  model's half length and width), a restart point, a teleport place or a mission point
  is a point.
- **Rules.** Which kinds a spot must keep clear of (``SOLIDS_FOR``) and by how much:
  ``VEHICLE_CLEAR_M`` round a vehicle's box, ``RESTART_CLEAR_M`` round a restart
  point and a mission point, ``POINT_CLEAR_M`` round a teleport place.

  - A parked vehicle stands on the ground (or a boat on the water) at the spot: it keeps
    clear of every kind but ``roof`` (a car under a fuel canopy or a carport is where it
    belongs).
  - A restart point is where the game puts the player down on the ground: the same
    kinds as a vehicle (under a canopy is clear ground).
  - A mission point (a start marker, a pickup, a drop-off or checkpoint marker, a person
    the script puts down) is where the player must get to on foot or by car, or where a
    person stands: the same kinds as a restart point. A car a mission makes is a vehicle.
  - A teleport place in the places file with height ``ground`` is found by the runtime
    plugin looking down from high above (``plugin/src/main.cpp``, ``Teleporter``): it
    lands on whatever is drawn there first, so a roof on posts counts, and a pier deck
    does not (standing on a deck is standing on it, not inside it).

``audit`` lists the spots that break the rules (``Clash``); ``clear_spot`` finds the
nearest clear point to move a point to. Deterministic: solids are taken in kind order,
then ID; the search visits a fixed sequence of rings and angles.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

F64 = NDArray[np.float64]

KINDS = ("building", "roof", "garage", "spray", "stair", "wall", "pier")
"""Kinds of drawn solid things, in the order an audit names them."""

VEHICLE = "vehicle"
RESTART = "restart"
PLACE = "place"
MISSION = "mission"

SOLIDS_FOR: Mapping[str, frozenset[str]] = {
    VEHICLE: frozenset({"building", "garage", "spray", "stair", "wall", "pier"}),
    RESTART: frozenset({"building", "garage", "spray", "stair", "wall", "pier"}),
    PLACE: frozenset({"building", "roof", "garage", "spray", "stair", "wall"}),
    MISSION: frozenset({"building", "garage", "spray", "stair", "wall", "pier"}),
}
"""The kinds of solid each kind of spot keeps clear of (module docstring)."""

VEHICLE_CLEAR_M = 0.3
"""Own choice: a parked vehicle's plan box keeps this far from every solid it must keep
clear of (the parking stage keeps 0.4 m from building walls at the box's corners)."""
POINT_CLEAR_M = 0.5
"""Own choice: a teleport place keeps this far from every solid (the player is about
1 m across)."""
RESTART_CLEAR_M = 1.0
"""Own choice: a restart point keeps this far from every solid: the game puts the player
down there on the ground with no say, so he must have room round him to walk away (at
``POINT_CLEAR_M`` a point at the foot of a door stair stood half a metre from its
handrails)."""
MISSION_CLEAR_M = RESTART_CLEAR_M
"""A mission point keeps the restart point's clearance: a person is put down there, or
the player must stand there to pick something up."""
STAND_HEADROOM_M = 1.9
"""Own choice: a drawn top (a step, a porch deck, a stoop, a sidewalk) lower than this
over the ground at a point leaves no room for the player to stand on the ground beneath
it, so a point there stands on that top (``clearglue.stand_ground``). A porch roof is
at least 2 m over the floor it shelters, so it never counts."""
STAIR_MIN_HEIGHT_M = 0.35
"""Own choice: a drawn stair piece counts as solid where its top stands more than this
over the ground (two risers of 0.17 m are stepped up, as at a kerb)."""
WALL_MIN_THICK_M = 0.2
"""A fence drawn as a single panel is taken as this thick."""
WALL_MIN_HEIGHT_M = 0.5
"""Fences and walls lower than this are stepped over, not a solid."""
BOX_STEP_M = 0.5
"""A vehicle's box is tested at points this far apart (edges and inside)."""
CELL_M = 16.0
"""Grid cell of ``SolidIndex``."""
REACH_M = 2.0
"""The largest margin a query may ask for (cells hold every solid this close)."""


@dataclass(frozen=True, eq=False)
class Solid:
    kind: str
    id: str
    rings: tuple[F64, ...]
    """Closed rings (closing edge implied); holes as further rings (even-odd)."""
    door: tuple[float, float, float, float] | None = None
    """A garage's door: the middle of its open side and the unit vector out of it."""
    box: tuple[float, float, float, float] = field(init=False)

    def __post_init__(self) -> None:
        pts = np.concatenate(self.rings)
        object.__setattr__(
            self,
            "box",
            (
                float(pts[:, 0].min()),
                float(pts[:, 1].min()),
                float(pts[:, 0].max()),
                float(pts[:, 1].max()),
            ),
        )

    def inside(self, x: F64, y: F64) -> NDArray[np.bool_]:
        """Even-odd inside test of points."""
        out = np.zeros(np.shape(x), dtype=bool)
        for ring in self.rings:
            if len(ring) < 3:
                continue
            ax, ay = ring[:, 0], ring[:, 1]
            bx, by = np.roll(ax, -1), np.roll(ay, -1)
            qx, qy = x[:, None], y[:, None]
            span = (ay <= qy) != (by <= qy)
            with np.errstate(divide="ignore", invalid="ignore"):
                xc = ax + (qy - ay) * (bx - ax) / (by - ay)
            cross = span & (qx < xc)
            out ^= (cross.sum(axis=1) % 2).astype(bool)
        return out

    def distance(self, x: F64, y: F64) -> F64:
        """Distance from each point to the nearest edge."""
        best = np.full(np.shape(x), np.inf)
        for ring in self.rings:
            ax, ay = ring[:, 0], ring[:, 1]
            if len(ring) == 1:
                np.minimum(best, np.hypot(x - ax[0], y - ay[0]), out=best)
                continue
            bx, by = np.roll(ax, -1), np.roll(ay, -1)
            dx, dy = bx - ax, by - ay
            dd = np.maximum(dx * dx + dy * dy, 1e-12)
            qx, qy = x[:, None], y[:, None]
            t = np.clip(((qx - ax) * dx + (qy - ay) * dy) / dd, 0.0, 1.0)
            d = np.hypot(qx - (ax + t * dx), qy - (ay + t * dy)).min(axis=1)
            np.minimum(best, d, out=best)
        return best

    def hits(self, x: F64, y: F64, margin: float) -> NDArray[np.bool_]:
        """Points inside, or within ``margin`` of an edge."""
        x0, y0, x1, y1 = self.box
        near = (x >= x0 - margin) & (x <= x1 + margin) & (y >= y0 - margin) & (y <= y1 + margin)
        out = np.zeros(np.shape(x), dtype=bool)
        if not near.any():
            return out
        nx, ny = x[near], y[near]
        hit = self.inside(nx, ny)
        if margin > 0 and not hit.all():
            hit |= self.distance(nx, ny) < margin
        out[np.flatnonzero(near)[hit]] = True
        return out


class Triangles:
    """Many small solids of one kind as triangles (the drawn pieces of stairs), tested
    all at once."""

    def __init__(self, kind: str, triangles: F64) -> None:
        self.kind = kind
        tris = np.asarray(triangles, dtype=np.float64).reshape(-1, 3, 2)
        cent = tris.mean(axis=1)
        order = np.lexsort((cent[:, 1], cent[:, 0]))
        self.tris = tris[order]
        lo = np.floor((self.tris.min(axis=1) - REACH_M) / CELL_M).astype(np.int64)
        hi = np.floor((self.tris.max(axis=1) + REACH_M) / CELL_M).astype(np.int64)
        span = hi - lo + 1
        count = span[:, 0] * span[:, 1]
        idx = np.repeat(np.arange(len(self.tris)), count)
        k = np.arange(int(count.sum())) - np.repeat(np.cumsum(count) - count, count)
        sx = np.repeat(span[:, 0], count)
        cx = np.repeat(lo[:, 0], count) + k % sx
        cy = np.repeat(lo[:, 1], count) + k // sx
        self.cells: dict[tuple[int, int], NDArray[np.int64]] = {}
        if idx.size:
            o = np.lexsort((idx, cx, cy))
            cy, cx, idx = cy[o], cx[o], idx[o]
            first = np.flatnonzero(np.r_[True, (cy[1:] != cy[:-1]) | (cx[1:] != cx[:-1])])
            last = np.r_[first[1:], len(idx)]
            for a, b in zip(first.tolist(), last.tolist(), strict=True):
                self.cells[(int(cy[a]), int(cx[a]))] = idx[a:b]

    def __len__(self) -> int:
        return len(self.tris)

    def first_hit(self, x: F64, y: F64, margin: float) -> Solid | None:
        keys = sorted(
            {
                (math.floor(float(b) / CELL_M), math.floor(float(a) / CELL_M))
                for a, b in zip(x.tolist(), y.tolist(), strict=True)
            }
        )
        found = [self.cells[k] for k in keys if k in self.cells]
        if not found:
            return None
        cand = np.unique(np.concatenate(found))
        t = self.tris[cand]
        x0, y0 = t[:, :, 0].min(axis=1) - margin, t[:, :, 1].min(axis=1) - margin
        x1, y1 = t[:, :, 0].max(axis=1) + margin, t[:, :, 1].max(axis=1) + margin
        near = (
            (x[:, None] >= x0) & (x[:, None] <= x1) & (y[:, None] >= y0) & (y[:, None] <= y1)
        ).any(axis=0)
        if not near.any():
            return None
        cand, t = cand[near], t[near]
        qx, qy = x[:, None], y[:, None]
        hit = np.zeros((len(x), len(cand)), dtype=bool)
        signs = []
        for i in range(3):
            ax, ay = t[:, i, 0], t[:, i, 1]
            bx, by = t[:, (i + 1) % 3, 0], t[:, (i + 1) % 3, 1]
            signs.append((bx - ax) * (qy - ay) - (by - ay) * (qx - ax))
            if margin > 0:
                dx, dy = bx - ax, by - ay
                dd = np.maximum(dx * dx + dy * dy, 1e-12)
                u = np.clip(((qx - ax) * dx + (qy - ay) * dy) / dd, 0.0, 1.0)
                hit |= np.hypot(qx - (ax + u * dx), qy - (ay + u * dy)) < margin
        s0, s1, s2 = signs
        area = np.abs(
            (t[:, 1, 0] - t[:, 0, 0]) * (t[:, 2, 1] - t[:, 0, 1])
            - (t[:, 1, 1] - t[:, 0, 1]) * (t[:, 2, 0] - t[:, 0, 0])
        )
        inside = (((s0 >= 0) & (s1 >= 0) & (s2 >= 0)) | ((s0 <= 0) & (s1 <= 0) & (s2 <= 0))) & (
            area > 1e-9
        )
        hit |= inside
        cols = np.flatnonzero(hit.any(axis=0))
        if cols.size == 0:
            return None
        k = int(cand[cols].min())
        tri = self.tris[k]
        cx, cy = tri.mean(axis=0)
        return Solid(self.kind, f"{self.kind}@{cx:.1f},{cy:.1f}", (tri.copy(),))


class SolidIndex:
    """Solids on a uniform grid, tested in kind order (``KINDS``), then ID; ``triangles``
    are further solids given as triangles (``Triangles``)."""

    def __init__(self, solids: Iterable[Solid], triangles: Iterable[Triangles] = ()) -> None:
        order = {k: i for i, k in enumerate(KINDS)}
        self.solids: tuple[Solid, ...] = tuple(
            sorted(solids, key=lambda s: (order.get(s.kind, len(KINDS)), s.id))
        )
        self.triangles: dict[str, Triangles] = {t.kind: t for t in triangles if len(t)}
        self.cells: dict[tuple[int, int], list[int]] = {}
        for i, s in enumerate(self.solids):
            x0, y0, x1, y1 = s.box
            for r in range(
                math.floor((y0 - REACH_M) / CELL_M), math.floor((y1 + REACH_M) / CELL_M) + 1
            ):
                for c in range(
                    math.floor((x0 - REACH_M) / CELL_M), math.floor((x1 + REACH_M) / CELL_M) + 1
                ):
                    self.cells.setdefault((r, c), []).append(i)

    def __len__(self) -> int:
        return len(self.solids) + sum(len(t) for t in self.triangles.values())

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for s in self.solids:
            out[s.kind] = out.get(s.kind, 0) + 1
        for kind, t in self.triangles.items():
            out[kind] = out.get(kind, 0) + len(t)
        return {k: out[k] for k in KINDS if k in out}

    def _near(self, x: F64, y: F64) -> list[int]:
        keys = {
            (math.floor(float(b) / CELL_M), math.floor(float(a) / CELL_M))
            for a, b in zip(x.tolist(), y.tolist(), strict=True)
        }
        found: set[int] = set()
        for k in keys:
            found.update(self.cells.get(k, ()))
        return sorted(found)

    def first_hit(
        self,
        x: F64 | Sequence[float],
        y: F64 | Sequence[float],
        margin: float,
        kinds: Iterable[str],
    ) -> Solid | None:
        """The first solid of ``kinds`` (kind order, then ID) that any of the points is
        inside or within ``margin`` of."""
        if margin > REACH_M:
            raise ValueError(f"margin {margin} is over the index's reach {REACH_M}")
        xs = np.atleast_1d(np.asarray(x, dtype=np.float64))
        ys = np.atleast_1d(np.asarray(y, dtype=np.float64))
        wanted = frozenset(kinds)
        near = [self.solids[i] for i in self._near(xs, ys)]
        for kind in KINDS:
            if kind not in wanted:
                continue
            for s in near:
                if s.kind == kind and s.hits(xs, ys, margin).any():
                    return s
            tris = self.triangles.get(kind)
            if tris is not None:
                hit = tris.first_hit(xs, ys, margin)
                if hit is not None:
                    return hit
        return None

    def clear(self, x: float, y: float, margin: float, kinds: Iterable[str]) -> bool:
        return self.first_hit([x], [y], margin, kinds) is None


# --------------------------------------------------------------------------------------
# Building the solids
# --------------------------------------------------------------------------------------


def ring(points: Iterable[Sequence[float]]) -> F64:
    return np.asarray([[float(p[0]), float(p[1])] for p in points], dtype=np.float64)


def band(points: F64, half: float) -> list[F64]:
    """Rectangles ``half`` either side of each segment of a polyline."""
    out = []
    pts = np.asarray(points, dtype=np.float64)
    for (ax, ay), (bx, by) in itertools.pairwise(pts):
        dx, dy = bx - ax, by - ay
        n = math.hypot(dx, dy)
        if n < 1e-9:
            continue
        ox, oy = -dy / n * half, dx / n * half
        out.append(
            np.array(
                [[ax + ox, ay + oy], [bx + ox, by + oy], [bx - ox, by - oy], [ax - ox, ay - oy]],
                dtype=np.float64,
            )
        )
    return out


def building_solids(
    buildings: Iterable[Any],
    *,
    left_out: Iterable[str] = (),
    roof_only: Callable[[Any], bool] | None = None,
) -> list[Solid]:
    """Drawn footprints (``model.buildings.Building``): ``roof`` for a roof on posts,
    else ``building``; ``left_out`` are footprints drawn as something else (a garage, a
    stock building set) or not drawn at all."""
    skip = set(left_out)
    out = []
    for b in buildings:
        bid = str(b.id)
        if bid in skip:
            continue
        rings = (np.asarray(b.outer, dtype=np.float64), *getattr(b, "holes", ()))
        kind = "roof" if roof_only is not None and roof_only(b) else "building"
        out.append(Solid(kind, bid, tuple(np.asarray(r, dtype=np.float64) for r in rings)))
    return out


def stair_triangles(
    structures: object,
    ground: Callable[[F64, F64], F64] | None = None,
    *,
    roles: Sequence[str] = ("steps", "rail"),
    min_height_m: float = STAIR_MIN_HEIGHT_M,
) -> Triangles:
    """The drawn triangles of the streetscape's stairs and their handrails
    (``bridges.Structures`` with look roles) whose top stands more than
    ``min_height_m`` over ``ground`` (vectorised, the frame of the drawn heights) at
    their centre: a step or two up to a door is walked over, not a solid."""
    names = list(getattr(structures, "look_names", ()))
    want = [names.index(r) for r in roles if r in names]
    parts: list[F64] = []
    tiles = getattr(structures, "tiles", {}) if want else {}
    for key in sorted(tiles):
        t = tiles[key]
        sel = np.isin(np.asarray(t.face_looks), want)
        if not sel.any():
            continue
        tris = np.asarray(t.positions, dtype=np.float64)[np.asarray(t.triangles)[sel]]
        if ground is not None:
            c = tris[:, :, :2].mean(axis=1)
            top = tris[:, :, 2].max(axis=1) - np.asarray(ground(c[:, 0], c[:, 1]))
            tris = tris[top > min_height_m]
        if len(tris):
            parts.append(tris[:, :, :2])
    return Triangles("stair", np.concatenate(parts) if parts else np.zeros((0, 3, 2)))


def wall_solids(runs: Iterable[Any]) -> list[Solid]:
    """Fences and walls of the kit (``kit.FenceRun``) at least ``WALL_MIN_HEIGHT_M``
    high, as bands of their thickness."""
    out = []
    for r in runs:
        if float(getattr(r, "height_m", 0.0)) < WALL_MIN_HEIGHT_M:
            continue
        half = max(float(getattr(r, "thick_m", 0.0)), WALL_MIN_THICK_M) / 2.0
        rings = band(np.asarray(r.points, dtype=np.float64), half)
        for k, rg in enumerate(rings):
            out.append(Solid("wall", f"{r.id}#{k}", (rg,)))
    return out


def garage_solid(kind: str, sid: str, corners: Sequence[Sequence[float]]) -> Solid:
    """A garage (or a stock garage building) from its four corners: the open side
    first (left, right), then the back (right, left), as ``house_garages`` shells,
    ``garagepads.bay_shell`` and the stock Pay 'n' Spray footprints give them."""
    pts = ring(corners)
    door = None
    if len(pts) == 4:
        mx, my = (pts[0] + pts[1]) / 2.0
        bx, by = (pts[2] + pts[3]) / 2.0
        n = math.hypot(mx - bx, my - by)
        if n > 1e-6:
            door = (float(mx), float(my), float((mx - bx) / n), float((my - by) / n))
    return Solid(kind, sid, (pts,), door)


def box_corners(
    corner: Sequence[float], front: Sequence[float], back: Sequence[float]
) -> list[tuple[float, float]]:
    """A game garage box (``shop_doors.GaragePlan``: ``corner`` and ``front`` on the
    door side, ``back`` beside ``corner``) as four corners, open side first."""
    cx, cy = float(corner[0]), float(corner[1])
    fx, fy = float(front[0]), float(front[1])
    bx, by = float(back[0]), float(back[1])
    return [(cx, cy), (fx, fy), (fx + bx - cx, fy + by - cy), (bx, by)]


def pier_solids(rects: Iterable[Any]) -> list[Solid]:
    """Pier deck rectangles (``piers.PierRect``)."""
    out = []
    for k, r in enumerate(rects):
        x0, y0, x1, y1 = (float(getattr(r, a)) for a in ("x0", "y0", "x1", "y1"))
        out.append(
            Solid(
                "pier",
                f"pier:{k}@{(x0 + x1) / 2:.0f},{(y0 + y1) / 2:.0f}",
                (np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=np.float64),),
            )
        )
    return out


# --------------------------------------------------------------------------------------
# Spots and the audit
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Spot:
    kind: str
    """``vehicle``, ``restart`` or ``place``."""
    id: str
    x: float
    y: float
    heading_deg: float = 0.0
    """A vehicle's nose: degrees counter-clockwise from +X (``parking`` convention)."""
    half_length: float = 0.0
    half_width: float = 0.0
    what: str = ""
    """More about the spot for the report (the rule that made it, a model)."""

    def points(self) -> tuple[F64, F64]:
        if self.half_length <= 0 and self.half_width <= 0:
            return np.array([self.x]), np.array([self.y])
        return box_points(self.x, self.y, self.heading_deg, self.half_length, self.half_width)


def box_points(
    x: float, y: float, heading_deg: float, half_length: float, half_width: float
) -> tuple[F64, F64]:
    """Points on and inside a box, ``BOX_STEP_M`` apart, corners included."""
    nl = max(math.ceil(2 * half_length / BOX_STEP_M), 1)
    nw = max(math.ceil(2 * half_width / BOX_STEP_M), 1)
    u = np.linspace(-half_length, half_length, nl + 1)
    v = np.linspace(-half_width, half_width, nw + 1)
    uu, vv = np.meshgrid(u, v)
    h = math.radians(heading_deg)
    c, s = math.cos(h), math.sin(h)
    px = x + uu.ravel() * c - vv.ravel() * s
    py = y + uu.ravel() * s + vv.ravel() * c
    return px, py


def margin_for(kind: str) -> float:
    """The clearance a kind of spot keeps."""
    return {VEHICLE: VEHICLE_CLEAR_M, RESTART: RESTART_CLEAR_M, MISSION: MISSION_CLEAR_M}.get(
        kind, POINT_CLEAR_M
    )


@dataclass(frozen=True)
class Clash:
    spot: Spot
    solid_kind: str
    solid_id: str
    inside: bool
    """Inside the solid (else only closer than the clearance)."""

    def line(self) -> str:
        how = "inside" if self.inside else f"within {margin_for(self.spot.kind):g} m of"
        extra = f" ({self.spot.what})" if self.spot.what else ""
        return (
            f"{self.spot.kind} {self.spot.id}{extra} at ({self.spot.x:.1f}, {self.spot.y:.1f}) "
            f"{how} {self.solid_kind} {self.solid_id}"
        )


def check(spot: Spot, index: SolidIndex) -> Clash | None:
    """The spot's clash with the solids it must keep clear of, if any."""
    kinds = SOLIDS_FOR[spot.kind]
    xs, ys = spot.points()
    hit = index.first_hit(xs, ys, margin_for(spot.kind), kinds)
    if hit is None:
        return None
    inside = index.first_hit(xs, ys, 0.0, kinds)
    solid = inside if inside is not None else hit
    return Clash(spot, solid.kind, solid.id, inside is not None)


def audit(spots: Iterable[Spot], index: SolidIndex) -> tuple[Clash, ...]:
    """Every spot that is inside, or closer than its clearance to, a solid it must keep
    clear of; in the spots' order."""
    out = []
    for s in spots:
        c = check(s, index)
        if c is not None:
            out.append(c)
    return tuple(out)


def tally(spots: Sequence[Spot], clashes: Sequence[Clash]) -> dict[str, dict[str, int]]:
    """Per spot kind: spots checked, and clashes by the solid's kind."""
    out: dict[str, dict[str, int]] = {}
    for s in spots:
        row = out.setdefault(s.kind, {"checked": 0})
        row["checked"] += 1
    for c in clashes:
        row = out.setdefault(c.spot.kind, {"checked": 0})
        row[c.solid_kind] = row.get(c.solid_kind, 0) + 1
    return {k: out[k] for k in (VEHICLE, RESTART, PLACE, MISSION) if k in out}


# --------------------------------------------------------------------------------------
# Moving a point clear
# --------------------------------------------------------------------------------------

APRON_M = 3.0
"""Own choice: a garage's place stands this far out from the middle of its door (on the
apron, clear of the door's header and the roof's edge)."""


def apron(solid: Solid) -> tuple[float, float, float, float] | None:
    """(x, y, ux, uy): the point ``APRON_M`` out from a garage's door and the way out."""
    if solid.door is None:
        return None
    x, y, ux, uy = solid.door
    return x + ux * APRON_M, y + uy * APRON_M, ux, uy


SEARCH_STEP_M = 0.5
SEARCH_ANGLE_DEG = 15.0


def clear_spot(
    index: SolidIndex,
    x: float,
    y: float,
    kind: str,
    *,
    reach_m: float,
    toward: tuple[float, float] | None = None,
    ok: Callable[[float, float], bool] | None = None,
    box: tuple[float, float, float] | None = None,
) -> tuple[float, float] | None:
    """The nearest point to (x, y), at most ``reach_m`` away, that keeps the clearance
    of ``kind`` and passes ``ok``: the point itself when it does, else on rings
    ``SEARCH_STEP_M`` apart, each visited from the direction ``toward`` (a unit vector;
    default +Y) both ways round in ``SEARCH_ANGLE_DEG`` steps, each rounded to 0.1 m
    (as the places file writes it) before it is tested. None when no point within
    reach does. ``box`` (heading in degrees counter-clockwise from +X, half length,
    half width): the whole plan box of a vehicle at the point keeps the clearance."""
    kinds = SOLIDS_FOR[kind]
    margin = margin_for(kind)

    def good(px: float, py: float) -> bool:
        if box is None:
            clear = index.clear(px, py, margin, kinds)
        else:
            bx, by = box_points(px, py, box[0], box[1], box[2])
            clear = index.first_hit(bx, by, margin, kinds) is None
        return clear and (ok is None or ok(px, py))

    if good(x, y):
        return x, y
    base = math.atan2(toward[1], toward[0]) if toward is not None else math.pi / 2
    steps = round(180.0 / SEARCH_ANGLE_DEG)
    order = [0.0]
    for k in range(1, steps + 1):
        order += [k * SEARCH_ANGLE_DEG, -k * SEARCH_ANGLE_DEG]
    order = order[:-1] if steps * SEARCH_ANGLE_DEG >= 180.0 else order
    r = SEARCH_STEP_M
    while r <= reach_m + 1e-9:
        for a in order:
            t = base + math.radians(a)
            # Tested as written (the places file keeps 0.1 m).
            px, py = round(x + r * math.cos(t), 1), round(y + r * math.sin(t), 1)
            if good(px, py):
                return px, py
        r += SEARCH_STEP_M
    return None
