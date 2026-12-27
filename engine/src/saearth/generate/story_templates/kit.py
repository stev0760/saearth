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
    dist(a, b)               metres between two points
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

from typing import Any

from saearth.generate import story as _s

__all__ = [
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
