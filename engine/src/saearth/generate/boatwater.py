"""Where a boat may float: one rule for every stage that puts a boat on the water.

A boat stands on built water only: the water plane the build draws, over ground the
build carved. The mapped outline is not enough: inside it the carve leaves road pads,
banks and shallows, and a boat put there stands on land or sits on the bed (the dinghy
of docs/spikes/102, report 194). The rule:

- the water is at least ``BOAT_MIN_DEPTH_M`` deep under the hull's centre and its four
  corners, and
- it has turning room in open water: the same depth at ``TURN_POINTS`` points on a
  circle of the hull's half length plus ``BOAT_TURN_M`` round the centre, so a boat is
  never boxed in between banks or in a slot of deep water its own size.

Depth is a function of points (x, y arrays in local metres) that returns the built
water's depth there: the drawn level less the final ground, zero or less on ground at
or above the level and where no water is drawn (``water.BuiltWater.depth`` in a build).
A hovercraft is a boat here: it is hidden on the water by the same test.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
from numpy.typing import NDArray

__all__ = ["BOAT_MIN_DEPTH_M", "BOAT_TURN_M", "TURN_POINTS", "DepthFn", "floats", "hull_points"]

F64 = NDArray[np.float64]
DepthFn = Callable[[F64, F64], F64]

BOAT_MIN_DEPTH_M = 1.0
"""Own choice: the least built depth under every tested point of a boat (boats in SA
draw about a metre; the carve's beds are made for it, ``water.BED_DEPTH_M``)."""
BOAT_TURN_M = 3.0
"""Own choice: the turning circle is this much wider than the hull's half length."""
TURN_POINTS = 8


def hull_points(x: F64, y: F64, heading: F64, half_length: F64, half_width: F64) -> tuple[F64, F64]:
    """(n, 5 + ``TURN_POINTS``) arrays of x and y: each hull's centre, its four corners
    and the points of its turning circle. ``heading`` in degrees counter-clockwise from
    +X, as ``parking.VehicleGenerator.heading``."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    hl = np.broadcast_to(np.asarray(half_length, dtype=np.float64), x.shape)
    hw = np.broadcast_to(np.asarray(half_width, dtype=np.float64), x.shape)
    c = np.cos(np.radians(np.asarray(heading, dtype=np.float64)))
    s = np.sin(np.radians(np.asarray(heading, dtype=np.float64)))
    fx, fy = c * hl, s * hl
    sx, sy = -s * hw, c * hw
    xs = [x, x + fx + sx, x + fx - sx, x - fx + sx, x - fx - sx]
    ys = [y, y + fy + sy, y + fy - sy, y - fy + sy, y - fy - sy]
    radius = hl + BOAT_TURN_M
    for k in range(TURN_POINTS):
        a = 2.0 * np.pi * k / TURN_POINTS
        xs.append(x + radius * np.cos(a))
        ys.append(y + radius * np.sin(a))
    return np.stack(xs, axis=1), np.stack(ys, axis=1)


def floats(
    depth: DepthFn,
    x: F64,
    y: F64,
    heading: F64,
    half_length: F64,
    half_width: F64,
    *,
    min_depth: float = BOAT_MIN_DEPTH_M,
) -> NDArray[np.bool_]:
    """Per hull: whether the built water is at least ``min_depth`` deep under its
    centre, its corners and every point of its turning circle."""
    x = np.asarray(x, dtype=np.float64)
    if x.size == 0:
        return np.zeros(x.shape, dtype=np.bool_)
    px, py = hull_points(x, y, heading, half_length, half_width)
    d = np.asarray(depth(px.ravel(), py.ravel()), dtype=np.float64).reshape(px.shape)
    ok: NDArray[np.bool_] = (d >= min_depth).all(axis=1)
    return ok
