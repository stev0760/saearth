"""Traffic light phases, shared by the path compiler and the props stage.

San Andreas runs one global two-phase light cycle. A lit navi node (path files) names
the phase its cars obey: 1 (``PHASE_NORTH_SOUTH``, ``LightForCars1``) or 2
(``PHASE_WEST_EAST``, ``LightForCars2``). A traffic light object shows the phase the
game derives from the heading of its forward (+y) axis, with uneven windows:
north-south when that axis points strictly between 60 and 150 degrees or between 240
and 330 degrees (counter-clockwise from +x), west-east otherwise (gta-reversed,
``CTrafficLights::FindTrafficLightTypeFromOrientation``, read only).

The stock path files follow the same rule on the travel direction of the lit link:
1685 of 1689 lit navi nodes, against 1619 for the plain ``|dy| > |dx|`` test; the four
exceptions lie within 3 degrees of a window edge. Stock light objects stand with +y
along the traffic beside them and show the phase of the nearest parallel lit navi node
in 1604 of 1605 placements. See docs/research/path-nodes-format.md.

``assign_phases`` gives the approaches of one junction phases so crossing roads
alternate: approaches are grouped by axis (a road keeps one phase in both directions),
each group takes the game's phase of its mean axis, and when both groups land in the
same window the group nearer a window edge takes the other phase. A light model on
such an approach must then be turned into the window of its phase
(``heading_for_phase``) or it would show the wrong colour.

Pure functions on plain floats; deterministic.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

PHASE_NORTH_SOUTH = 1
PHASE_WEST_EAST = 2

_NS_WINDOWS = ((60.0, 150.0), (240.0, 330.0))
_EDGES = (60.0, 150.0)  # window edges on the axis circle (angles mod 180)
SPLIT_MIN_DEG = 30.0
"""Approaches whose axes all lie within less than this of each other form one group."""
WINDOW_MARGIN_DEG = 2.0
"""How far inside a phase window ``heading_for_phase`` puts a turned heading."""


def phase_of_angle(degrees: float) -> int:
    """The phase the game shows for a forward axis at this angle (from +x, CCW)."""
    o = degrees % 360.0
    for lo, hi in _NS_WINDOWS:
        if lo < o < hi:
            return PHASE_NORTH_SOUTH
    return PHASE_WEST_EAST


def phase_of_direction(dx: float, dy: float) -> int:
    """The phase for a travel (or forward) direction vector."""
    return phase_of_angle(math.degrees(math.atan2(dy, dx)))


def _axis(dx: float, dy: float) -> float:
    return math.degrees(math.atan2(dy, dx)) % 180.0


def _circ_diff(a: float, b: float, period: float) -> float:
    d = abs(a - b) % period
    return min(d, period - d)


def _mean_axis(axes: Sequence[float]) -> float:
    sx = sum(math.cos(math.radians(2 * a)) for a in axes)
    sy = sum(math.sin(math.radians(2 * a)) for a in axes)
    return (math.degrees(math.atan2(sy, sx)) / 2.0) % 180.0


def _groups(axes: Sequence[float]) -> list[list[int]]:
    """Split approach indices into one or two axis groups (cut at the two widest gaps)."""
    n = len(axes)
    order = sorted(range(n), key=lambda i: (axes[i], i))
    if n < 2:
        return [order]
    gaps = []
    for k in range(n):
        a, b = axes[order[k]], axes[order[(k + 1) % n]]
        gaps.append((b - a if k + 1 < n else b + 180.0 - a, k))
    cuts = sorted(gaps, key=lambda g: (-g[0], g[1]))[:2]
    if cuts[1][0] < SPLIT_MIN_DEG:
        return [order]
    k1, k2 = sorted(c[1] for c in cuts)
    first = order[k1 + 1 : k2 + 1]
    second = order[k2 + 1 :] + order[: k1 + 1]
    return sorted([sorted(first), sorted(second)])


def assign_phases(directions: Sequence[tuple[float, float]]) -> list[int]:
    """Phase per approach of one junction, given each approach's travel direction."""
    if not directions:
        return []
    axes = [_axis(dx, dy) for dx, dy in directions]
    groups = _groups(axes)
    out = [0] * len(directions)
    means = [_mean_axis([axes[i] for i in g]) for g in groups]
    phases = [phase_of_angle(m) for m in means]
    if len(groups) == 2 and phases[0] == phases[1]:
        edge = [min(_circ_diff(m, e, 180.0) for e in _EDGES) for m in means]
        flip = 0 if edge[0] < edge[1] else 1
        phases[flip] = PHASE_WEST_EAST if phases[flip] == PHASE_NORTH_SOUTH else PHASE_NORTH_SOUTH
    for g, phase in zip(groups, phases, strict=True):
        for i in g:
            out[i] = phase
    return out


def heading_for_phase(forward_deg: float, phase: int) -> float:
    """``forward_deg`` if a forward axis there shows ``phase``, else the nearest angle
    ``WINDOW_MARGIN_DEG`` inside a window of that phase (in [0, 360))."""
    o = forward_deg % 360.0
    if phase_of_angle(o) == phase:
        return o
    if phase == PHASE_NORTH_SOUTH:
        targets = [lo + WINDOW_MARGIN_DEG for lo, _ in _NS_WINDOWS]
        targets += [hi - WINDOW_MARGIN_DEG for _, hi in _NS_WINDOWS]
    else:
        targets = [lo - WINDOW_MARGIN_DEG for lo, _ in _NS_WINDOWS]
        targets += [hi + WINDOW_MARGIN_DEG for _, hi in _NS_WINDOWS]
    best = min(targets, key=lambda t: (_circ_diff(o, t, 360.0), t))
    return best % 360.0
