"""Where a new game puts the player (docs/spikes/54, fault 4).

The map centre is the point the recipe names, not a place to stand: on Kiruna it lies
inside a 5,711 m2 hotel, so a new game started the player inside a building whose walls
are drawn only from outside (report 134). The rule, in order:

1. **The starter safe house.** Where the build has one, the player starts on the ground
   outside its door (the house's exit point, the spot the game puts the player after
   leaving it), facing the street.
2. **Beside a road near the centre.** Otherwise the nearest spot to the centre on a
   vehicle road's verge (``SIDE_M`` beyond the drawn carriageway's edge, either side;
   no bridge, tunnel or motorway) that is outside every building footprint, water
   quad and keep-out strip (rail beds, airfield, map edge) with ``CLEAR_M`` to spare,
   off every other carriageway, and on ground no steeper than ``MAX_SLOPE``. The player
   faces the road.
3. **The centre**, only when neither exists (a map with no roads), said in the note.

Pure function of its inputs; candidates in a fixed order, ties broken by position.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.model.buildings import point_in_ring

F64 = NDArray[np.float64]

SIDE_M = 2.0
"""Own choice: the start stands this far beyond the carriageway edge (on the verge or
sidewalk), clear of traffic."""
CLEAR_M = 1.5
"""Own choice: at least this far from a building footprint, a water quad or a keep-out
strip (a ped's radius plus room to turn)."""
STEP_M = 5.0
"""Candidates along each road at about this spacing."""
MAX_SLOPE = 0.35
"""Steepest ground (rise over run across 4 m) a start may stand on (about 19 degrees;
a ped walks 45, but a start on a steep bank reads wrong)."""
SKIP_HIGHWAYS = frozenset({"motorway", "motorway_link", "trunk", "trunk_link"})
"""No start beside a fast road."""


@dataclass(frozen=True)
class StartPoint:
    x: float
    y: float
    z: float
    """Ground (or road surface) height at the spot, game metres."""
    heading_deg: float
    """Game heading the player should face: 0 north, 90 west."""
    how: str
    """``starter house``, ``road side`` or ``centre``."""
    note: str


def _heading(dx: float, dy: float) -> float:
    return math.degrees(math.atan2(-dx, dy)) % 360.0


def _seg_dist(px: float, py: float, pts: F64) -> float:
    """Distance from a point to a polyline."""
    if len(pts) == 1:
        return float(math.hypot(px - pts[0, 0], py - pts[0, 1]))
    a = pts[:-1]
    b = pts[1:]
    d = b - a
    l2 = np.maximum((d * d).sum(axis=1), 1e-12)
    t = np.clip(((px - a[:, 0]) * d[:, 0] + (py - a[:, 1]) * d[:, 1]) / l2, 0.0, 1.0)
    qx = a[:, 0] + t * d[:, 0]
    qy = a[:, 1] + t * d[:, 1]
    return float(np.min(np.hypot(px - qx, py - qy)))


class _Strips:
    """Polylines with a half width, bbox-filtered distance tests."""

    def __init__(self, items: Sequence[tuple[F64, float]]) -> None:
        self.items = [(p, h) for p, h in items if len(p) >= 1]
        if self.items:
            self.box = np.array(
                [
                    (p[:, 0].min() - h, p[:, 1].min() - h, p[:, 0].max() + h, p[:, 1].max() + h)
                    for p, h in self.items
                ]
            )
        else:
            self.box = np.zeros((0, 4))

    def hit(self, x: float, y: float, margin: float, skip: int = -1) -> bool:
        if not self.items:
            return False
        b = self.box
        near = np.nonzero(
            (b[:, 0] - margin <= x)
            & (b[:, 2] + margin >= x)
            & (b[:, 1] - margin <= y)
            & (b[:, 3] + margin >= y)
        )[0]
        for k in near:
            if k == skip:
                continue
            p, h = self.items[k]
            if _seg_dist(x, y, p) < h + margin:
                return True
        return False


class _Rings:
    def __init__(self, rings: Sequence[F64]) -> None:
        self.rings = [np.asarray(r, dtype=np.float64) for r in rings if len(r) >= 3]
        self.box = (
            np.array(
                [(r[:, 0].min(), r[:, 1].min(), r[:, 0].max(), r[:, 1].max()) for r in self.rings]
            )
            if self.rings
            else np.zeros((0, 4))
        )

    def hit(self, x: float, y: float, margin: float) -> bool:
        if not self.rings:
            return False
        b = self.box
        near = np.nonzero(
            (b[:, 0] - margin <= x)
            & (b[:, 2] + margin >= x)
            & (b[:, 1] - margin <= y)
            & (b[:, 3] + margin >= y)
        )[0]
        for k in near:
            r = self.rings[k]
            if point_in_ring(x, y, r):
                return True
            closed = np.vstack([r, r[:1]])
            if _seg_dist(x, y, closed) < margin:
                return True
        return False


def choose_start(
    *,
    starter: Any | None,
    roads: Sequence[Any],
    footprints: Sequence[F64],
    water: Sequence[tuple[float, float, float, float]],
    keep_out: Sequence[Any],
    ground: Callable[[float, float], float],
    centre: tuple[float, float] = (0.0, 0.0),
    half_m: float | None = None,
) -> StartPoint:
    """The new-game start (see the module notes). ``starter``: the starter safe house
    (``exit`` (x, y, z) and ``heading_deg``) or None; ``roads``: road-graph edges;
    ``footprints``: outer rings of every building the build keeps; ``water``: drawn water
    quads (x0, y0, x1, y1); ``keep_out``: edges with ``points`` and ``width_m`` (rail
    beds, airfield, map edge); ``ground``: standing height at (x, y), game metres."""
    cx, cy = centre
    if starter is not None:
        ex, ey, ez = (float(v) for v in starter.exit)
        return StartPoint(
            ex,
            ey,
            ez,
            float(starter.heading_deg),
            "starter house",
            f"outside the starter safe house {starter.id} ({ex:.0f}, {ey:.0f})",
        )
    vehicle = [
        e
        for e in roads
        if e.for_vehicles
        and not e.bridge
        and not e.tunnel
        and e.highway not in SKIP_HIGHWAYS
        and len(e.points) >= 2
    ]
    carriage = _Strips(
        [
            (np.asarray(e.points, dtype=np.float64), float(e.width_m) / 2.0)
            for e in roads
            if e.for_vehicles and len(e.points) >= 1
        ]
    )
    keep = _Strips(
        [(np.asarray(k.points, dtype=np.float64), float(k.width_m) / 2.0) for k in keep_out]
    )
    rings = _Rings(footprints)
    wq = np.asarray(water, dtype=np.float64).reshape(-1, 4)
    cands: list[tuple[float, float, float, float, float]] = []
    for e in vehicle:
        p = np.asarray(e.points, dtype=np.float64)
        off = float(e.width_m) / 2.0 + SIDE_M
        for i in range(len(p) - 1):
            a, b = p[i], p[i + 1]
            seg = float(np.hypot(*(b - a)))
            if seg < 1e-6:
                continue
            ux, uy = (b - a) / seg
            nx, ny = -uy, ux
            n = max(1, int(seg // STEP_M))
            for k in range(n):
                t = (k + 0.5) / n
                mx, my = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                for side in (1.0, -1.0):
                    x, y = mx + side * nx * off, my + side * ny * off
                    # Face the road: towards the centreline.
                    h = _heading(-side * nx, -side * ny)
                    cands.append((math.hypot(x - cx, y - cy), round(x, 3), round(y, 3), h, side))
    cands.sort()
    tried = 0
    for _d, x, y, h, _side in cands:
        if half_m is not None and max(abs(x), abs(y)) > half_m - 50.0:
            continue
        tried += 1
        if carriage.hit(x, y, 0.5):
            continue
        if rings.hit(x, y, CLEAR_M):
            continue
        if len(wq) and np.any(
            (wq[:, 0] - CLEAR_M <= x)
            & (wq[:, 2] + CLEAR_M >= x)
            & (wq[:, 1] - CLEAR_M <= y)
            & (wq[:, 3] + CLEAR_M >= y)
        ):
            continue
        if keep.hit(x, y, CLEAR_M):
            continue
        z = float(ground(x, y))
        zs = [float(ground(x + dx, y + dy)) for dx, dy in ((2, 0), (-2, 0), (0, 2), (0, -2))]
        slope = max(abs(zs[0] - zs[1]), abs(zs[2] - zs[3])) / 4.0
        if not math.isfinite(z) or slope > MAX_SLOPE:
            continue
        return StartPoint(
            x,
            y,
            z,
            h,
            "road side",
            f"no starter house; beside a road {math.hypot(x - cx, y - cy):.0f} m from the "
            f"centre ({tried} spots tried)",
        )
    z = float(ground(cx, cy))
    return StartPoint(
        cx, cy, z, 0.0, "centre", "no starter house and no open road side: the centre"
    )


def inside_any(x: float, y: float, footprints: Sequence[F64]) -> bool:
    """Whether (x, y) lies inside any footprint (for the build's start check)."""
    return _Rings(footprints).hit(x, y, 0.0)
