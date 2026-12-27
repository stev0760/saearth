"""Races off the road (story terrain kind ``offroad``).

``dirt_race``: a dirt bike (a Sanchez) or, on an easy course in the open, a quad waits
where a street meets the map's own tracks; timed checkpoints along the course to its
end, where it meets a street again where it can. Leaving the bike for long or wrecking
it fails the race. Time by the race rule at a dirt speed, tightening with the
difficulty row.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping
from typing import Any

from saearth.generate.story_templates import kit, register

SANCHEZ = 468
QUAD = 471
"""Stock vehicles (vehicles.ide ids, read in the user's own file): the dirt bike and the
quad."""
QUAD_MAX_GRADE = 0.2
QUAD_MAX_WOODED = 0.5
"""A quad on a course no steeper than this and mostly in the open; else the bike."""
DIRT_SPEED_MPS = 13.0
"""Own choice: the speed the time limit allows on dirt (the street race allows 17)."""
CHECKPOINT_EVERY_M = 220.0
MAX_CHECKPOINTS = 16
BIKE_IN_M = 2
"""The vehicle stands this many course points (25 m each) in from the street."""
START_FROM_HOME_M = 4500.0


def _heading(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Game heading (0 north, 90 west) from a towards b."""
    return round(math.degrees(math.atan2(-(b[0] - a[0]), b[1] - a[1])) % 360.0, 1)


def _checkpoints(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Points about ``CHECKPOINT_EVERY_M`` apart along the course, its end the last."""
    length = sum(kit.dist(a, b) for a, b in itertools.pairwise(points))
    every = max(CHECKPOINT_EVERY_M, length / MAX_CHECKPOINTS)
    out: list[tuple[float, float]] = []
    run = 0.0
    for a, b in itertools.pairwise(points):
        run += kit.dist(a, b)
        if run >= every:
            out.append(b)
            run = 0.0
    end = points[-1]
    if out and kit.dist(out[-1], end) < every / 2.0:
        out[-1] = end
    elif not out or out[-1] != end:
        out.append(end)
    return out


@register("dirt_race")
def dirt_race(
    ctx: Any, t: Mapping[str, Any], home: Any, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    courses = []
    for c in ctx.terrain("offroad"):
        pts: list[Any] = list(c.get("points") or [])
        if len(pts) < BIKE_IN_M + 4:
            continue
        d = kit.dist((home.x, home.y), (float(pts[0][0]), float(pts[0][1])))
        if d > START_FROM_HOME_M:
            continue
        courses.append(
            (c["id"] in ctx.used_terrain, not c.get("ends_at_street"), round(d / 500.0), c["id"], c)
        )
    if not courses:
        return "no off-road course of tracks within 4.5 km of the contact"
    courses.sort(key=lambda item: item[:4])
    fresh = [item for item in courses if not item[0]] or courses
    course = kit.pick(fresh[:2], key, "course")[4]
    ctx.used_terrain.add(str(course["id"]))
    pts = [(float(p[0]), float(p[1])) for p in course["points"]]
    bike_at = pts[BIKE_IN_M]
    heading = _heading(bike_at, pts[BIKE_IN_M + 1])
    ride = pts[BIKE_IN_M:]
    checkpoints = _checkpoints(ride)
    quad = (
        float(course.get("max_grade", 1.0)) <= QUAD_MAX_GRADE
        and float(course.get("wooded_share", 1.0)) <= QUAD_MAX_WOODED
    )
    model = QUAD if quad else SANCHEZ
    what = "quad" if quad else "bike"
    end = checkpoints[-1]
    fills = {
        **blanks,
        "district": kit.district(ctx, bike_at[0], bike_at[1]),
        "place2": kit.district(ctx, end[0], end[1]),
    }
    length = sum(kit.dist(a, b) for a, b in itertools.pairwise(ride))
    to_start = kit.dist((home.x, home.y), bike_at)
    rules = kit.rules()
    row = ctx.row or kit.rows()[0]
    # The time runs from the start of the race (the first checkpoint's line), so the
    # drive to the bike is not in it; the course is ridden at a dirt speed.
    limit = kit.time(length / float(rules["road_factor"]), DIRT_SPEED_MPS, row)
    leave = max(10, 25 - 3 * int(ctx.row_idx))
    lines = t["lines"]
    return {
        "reward": {"money": kit.money(length + to_start, step, 350)},
        "objectives": [
            {
                "type": "get_vehicle",
                "vehicle": {
                    "model": model,
                    "at": [round(bike_at[0], 1), round(bike_at[1], 1)],
                    "heading": heading,
                },
                "leave_s": leave,
                "text": kit.fill(kit.line(t, f"get_{what}", key), fills),
                "warn_text": kit.fill(str(kit.pick(lines[f"warn_{what}"], key, "warn")), fills),
                "left_text": kit.fill(str(kit.pick(lines[f"left_{what}"], key, "left")), fills),
                "wrecked_text": kit.fill(
                    str(kit.pick(lines[f"wrecked_{what}"], key, "wrecked")), fills
                ),
            },
            {
                "type": "course",
                "points": [[round(x, 1), round(y, 1)] for x, y in checkpoints],
                "radius": 8,
                "in_vehicle": True,
                "seconds": limit,
                "text": kit.fill(kit.line(t, "course", key), fills),
            },
        ],
        "time_out_text": kit.fill(kit.line(t, "time_out", key), fills),
        "_blanks": fills,
    }
