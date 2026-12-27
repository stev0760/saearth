"""The story generator's helpers a template builder uses (``saearth.generate.story``),
under stable names, so a family module does not reach into the generator's internals.

    pick(seq, *key)          one of ``seq`` by a stable hash of the key
    hash_of(*parts)          the stable hash itself (an int)
    fill(pattern, blanks)    a line with its blanks filled, within 100 characters
    line(t, slot, key)       one of the template's ``lines[slot]`` by hash
    place_line(kind, slot, fallback, key)   a line written for a place kind, else one
                             of ``fallback``
    money(metres, step, extra)   the reward by the distance rule
    time(metres, speed, row)     seconds for a leg by the time rule
    course_time(metres, vehicle, ground, row, scale)   seconds on a vehicle course's
                             clock (``rules.course_speed_mps``, the row's course_pace)
    course_speed(vehicle, ground, row, scale)   the average speed that clock allows
    course_bends(points)     the sharp bends of a course (each adds to its clock)
    clear_finish(ctx, points)    a course cut back to a finish with room to stop
    dist(a, b)               metres between two points
    trail_checkpoints(points, every, most)   checkpoints along a trail, none skippable
    others(ctx, home, lo, hi)    story places lo to hi metres from home, best first
    district(ctx, x, y, fallback)  the (name, kind words) blank of the district at a
                             point, with the words a line reads where there is no name
    rules()                  the ``rules`` of ``data/story/templates.json``
    rows()                   the difficulty rows
    terrain_rules()          ``data/story/terrain.json``
    woods_keys(spot, road)   the keys a woods mission adds to ``ctx.used_terrain`` for
                             the place in the trees and the road it is reached from

The context ``ctx`` a builder gets has ``ctx.inputs`` (the map), ``ctx.rule(name)`` (a
number of the mission's difficulty row), ``ctx.row_idx``, ``ctx.terrain(kind)`` (the
map's terrain features of a kind), ``ctx.used_terrain`` (feature ids used by the story
so far: add the ones a mission uses), ``ctx.thugs`` (stock ped models of the gangs that
come as attackers), ``ctx.grid.near(x, y, reach)`` (the nearest street point) and
``ctx.mark_visited(spot)``.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from typing import Any

from saearth.generate import story as _s

__all__ = [
    "clear_finish",
    "course_bends",
    "course_speed",
    "course_time",
    "dist",
    "district",
    "fill",
    "hash_of",
    "line",
    "money",
    "others",
    "pick",
    "place_line",
    "rows",
    "rules",
    "terrain_rules",
    "time",
    "trail_checkpoints",
    "woods_keys",
]

pick = _s._pick
hash_of = _s._hash
fill = _s.fill
line = _s._lines
place_line = _s._place_line
money = _s._money
time = _s._time
course_time = _s._course_time
course_speed = _s._course_speed
course_bends = _s._course_bends
dist = _s._dist
others = _s._others
rules = _s._rules
rows = _s._rows


def district(ctx: Any, x: float, y: float, fallback: str = "") -> tuple[str | None, str]:
    """The blank for the district at a point; ``fallback`` is the kind words a line
    gets where the map names no district there ("this side of town" when not given):
    give one that reads right in the template's own lines."""
    name, word = ctx.district(x, y)
    return name, fallback or word


SHORTCUT_RATIO = 1.6
SHORTCUT_MIN_M = 60.0
"""Own choice: two checkpoints in a row whose way along the trail is more than
``SHORTCUT_RATIO`` times the straight line between them, and longer by more than
``SHORTCUT_MIN_M``, invite riding the straight line (a hairpin, a loop through the
woods): ``trail_checkpoints`` puts one in between."""
MAX_TRAIL_CHECKPOINTS = 40
"""A course has at most this many checkpoints (``storymissions`` course points)."""


def trail_checkpoints(
    points: Sequence[tuple[float, float]], every: float, most: int
) -> list[tuple[float, float]]:
    """Checkpoints along a trail (its first point is where the ride starts, not a
    checkpoint): points about ``every`` metres apart along the way (wider when it would
    take more than ``most``), its end the last; then, wherever the straight line from
    one checkpoint (or the start) to the next is much shorter than the trail between
    them (``SHORTCUT_RATIO``, ``SHORTCUT_MIN_M``), the trail point farthest off that line
    is put in too, until no such stretch is left, so a hairpin or a loop cannot be
    skipped (validation H4: two checkpoints 30 m apart and 200 m apart on the trail)."""
    pts = [(float(p[0]), float(p[1])) for p in points]
    cum = [0.0]
    for p, q in itertools.pairwise(pts):
        cum.append(cum[-1] + dist(p, q))
    length = cum[-1]
    every = max(every, length / max(1, most))
    picked: list[int] = []
    run = 0.0
    for i in range(1, len(pts)):
        run += cum[i] - cum[i - 1]
        if run >= every:
            picked.append(i)
            run = 0.0
    end = len(pts) - 1
    if picked and dist(pts[picked[-1]], pts[end]) < every / 2.0:
        picked[-1] = end
    elif not picked or picked[-1] != end:
        picked.append(end)
    # A shortcut between two checkpoints in a row: the farthest trail point between
    # them goes in, and both halves are looked at again.
    out = [0, *picked]
    k = 0
    while k < len(out) - 1 and len(out) - 1 < MAX_TRAIL_CHECKPOINTS:
        a, b = out[k], out[k + 1]
        trail = cum[b] - cum[a]
        straight = dist(pts[a], pts[b])
        if b - a >= 2 and trail > SHORTCUT_RATIO * straight and trail - straight > SHORTCUT_MIN_M:
            far = max(
                range(a + 1, b), key=lambda i: (dist(pts[i], pts[a]) + dist(pts[i], pts[b]), -i)
            )
            out.insert(k + 1, far)
            continue
        k += 1
    return [pts[i] for i in out[1:]]


FINISH_CLEAR_M = 8.0
"""Own choice: a vehicle course's finish stands at least this far from every building
footprint (validation night4: a dirt race ended in a back yard against a house's porch)."""
RUNOUT_M = 20.0
RUNOUT_CLEAR_M = 3.0
"""Own choice: the ``RUNOUT_M`` straight on from the finish along the course's last
heading, where a rider at race speed comes to a stop (12 m/s braking at about 5 m/s2
takes some 15 m), keeps ``RUNOUT_CLEAR_M`` from every footprint."""
FINISH_BACK_M = 300.0
"""A finish is moved back along the course by at most this much; a course with no clear
finish within it keeps its end."""


def clear_finish(ctx: Any, points: Sequence[Sequence[float]]) -> list[Sequence[float]]:
    """``points`` (a vehicle course, its first point where the ride starts) up to the last
    point that makes a finish with room to stop: ``FINISH_CLEAR_M`` from every building
    footprint, and the ``RUNOUT_M`` straight on from it along the way it is reached
    ``RUNOUT_CLEAR_M`` clear of them, so a rider crossing the line does not end in a yard
    or a wall. The finish moves back along the course at most ``FINISH_BACK_M`` and never
    to the first two points; where no point qualifies, the course is kept whole."""
    import math

    pts = list(points)
    if len(pts) < 4:
        return pts
    back = 0.0
    for k in range(len(pts) - 1, 1, -1):
        if k < len(pts) - 1:
            back += dist(_xy(pts[k]), _xy(pts[k + 1]))
        if back > FINISH_BACK_M:
            break
        fx, fy = _xy(pts[k])
        if not ctx.clear(fx, fy, FINISH_CLEAR_M):
            continue
        # The heading the finish is reached on: from a point about 15 m before it.
        j = k - 1
        while j > 0 and dist(_xy(pts[j]), (fx, fy)) < 15.0:
            j -= 1
        hx, hy = fx - float(pts[j][0]), fy - float(pts[j][1])
        n = math.hypot(hx, hy)
        if n < 1e-6:
            continue
        steps = int(RUNOUT_M // 2.0)
        if all(
            ctx.clear(fx + hx / n * 2.0 * i, fy + hy / n * 2.0 * i, RUNOUT_CLEAR_M)
            for i in range(1, steps + 1)
        ):
            return pts[: k + 1]
    return pts


def _xy(p: Sequence[float]) -> tuple[float, float]:
    return float(p[0]), float(p[1])


def terrain_rules() -> dict[str, Any]:
    from saearth.generate import story_terrain

    return story_terrain.rules()


def woods_keys(spot: tuple[float, float], road: tuple[float, float]) -> tuple[str, str]:
    """The keys a mission in the woods adds to ``ctx.used_terrain`` beside the wood's id:
    the place in the trees and the road it is reached from (a map's single wood holds
    several camps, and one story should not send the player to the same one twice)."""
    return (
        f"woods-spot:{round(spot[0])}_{round(spot[1])}",
        f"woods-road:{round(road[0])}_{round(road[1])}",
    )
