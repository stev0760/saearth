"""Where a building's door is: the one rule the facade (the door piece), the door
markers of shops and restart points (``poi_doors``) and the door walks
(``streetscape``) all use, so they agree (docs/spikes/23-streetscape-ground.md).

- A mapped entrance (``Building.entrance``): the nearest point of the outline to it,
  facing out of that wall.
- Otherwise the street side: where a ray from the centroid towards the street leaves
  the outline, facing along the ray; for a concave outline whose centroid lies outside
  it, the outline point nearest the street side.

The door finder (``restarts.DoorFinder``) gives this rule the build's decided front,
and puts a pick in a row of shop units at its own unit's door bay instead.

Plain geometry, no stage imports (the facade module imports it).
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from saearth.model.buildings import Building, point_in_ring

F64 = NDArray[np.float64]

FAR_M = 60.0
"""The street-side probe for concave outlines (``building_class.FRONT_REACH_M``)."""


def ray_exit(cx: float, cy: float, ux: float, uy: float, ring: F64) -> float | None:
    """Smallest t > 0 where the ray (cx, cy) + t (ux, uy) crosses the ring."""
    best: float | None = None
    nxt = np.roll(ring, -1, axis=0)
    for (ax, ay), (bx, by) in zip(ring, nxt, strict=True):
        ex, ey = bx - ax, by - ay
        den = ux * ey - uy * ex
        if abs(den) < 1e-12:
            continue
        t = ((ax - cx) * ey - (ay - cy) * ex) / den
        s = ((ax - cx) * uy - (ay - cy) * ux) / den
        if t > 1e-6 and -1e-9 <= s <= 1 + 1e-9 and (best is None or t < best):
            best = float(t)
    return best


def nearest_on_ring(x: float, y: float, ring: F64) -> tuple[float, float, int]:
    """(px, py, edge index) of the ring point nearest (x, y)."""
    nxt = np.roll(ring, -1, axis=0)
    d = nxt - ring
    l2 = np.maximum((d * d).sum(axis=1), 1e-12)
    t = np.clip(((np.array([x, y]) - ring) * d).sum(axis=1) / l2, 0.0, 1.0)
    p = ring + t[:, None] * d
    k = int(np.argmin(np.hypot(p[:, 0] - x, p[:, 1] - y)))
    return float(p[k, 0]), float(p[k, 1]), k


def outward_normal(ring: F64, k: int) -> tuple[float, float]:
    """Unit outward normal of edge ``k`` of a counter-clockwise ring."""
    a, b = ring[k], ring[(k + 1) % len(ring)]
    d = b - a
    n = float(np.hypot(*d)) or 1.0
    return float(d[1] / n), float(-d[0] / n)


def door_point(
    b: Building, front: tuple[float, float] | None
) -> tuple[float, float, float, float] | None:
    """(px, py, ux, uy): the door on the building's outline and the way it faces, or
    None (no mapped entrance and no street front)."""
    ring = np.asarray(b.outer, dtype=np.float64)
    if b.entrance is not None:
        px, py, k = nearest_on_ring(b.entrance[0], b.entrance[1], ring)
        ux, uy = outward_normal(ring, k)
        return px, py, ux, uy
    if front is None:
        return None
    cx, cy = b.centroid
    ux, uy = float(front[0]), float(front[1])
    t = ray_exit(cx, cy, ux, uy, ring) if point_in_ring(cx, cy, ring) else None
    if t is not None:
        return cx + ux * t, cy + uy * t, ux, uy
    px, py, _ = nearest_on_ring(cx + ux * FAR_M, cy + uy * FAR_M, ring)
    return px, py, ux, uy
