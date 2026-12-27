"""Missions on the high ground (story terrain kind ``descent``).

``downhill``: a timed run from the high ground down into town, along the map's own
tracks and paths and then its streets (``story_terrain._descent``). Where a car gets
near the top, a mountain bike waits up there and the player drives up to it, as in the
stock mountain-bike races; where none does, a dirt bike waits where the way up leaves
the streets, the player rides it up to the top (checkpoints, no clock) and the clock
starts there. Leaving the bike for long or wrecking it fails the run; the time by the
race rule at a downhill speed of the vehicle, tightening with the difficulty row. The
player keeps the bike at the finish in town.

Why these vehicles: a bicycle is the stock game's own downhill (and makes the descent
the engine, unlike the motor bikes of the dirt race); a pedal bike cannot climb 150 to
300 m at grades up to 0.5 in a sane time, so a top no car reaches gets the dirt bike,
which climbs it and runs the descent faster (its own speed in the time rule).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from typing import Any

from saearth.generate.story_templates import kit, register

MOUNTAIN_BIKE = 510
SANCHEZ = 468
"""Stock vehicles (vehicles.ide ids, read in the user's own file): the mountain bike
(mtbike) and the dirt bike (sanchez)."""
SPEED_MPS = {MOUNTAIN_BIKE: 8.5, SANCHEZ: 12.0}
"""Own choice: the speed the time limit allows down a trail on each (the dirt race
allows 13 on its tracks, the street race 17). Not timed in game."""
MTB_MIN_FACTOR = 0.9
"""The bicycle's clock tightens with the difficulty row no further than this factor:
pedalled, it has no top speed to spare (handling.cfg gives MTB a top speed of 140
against DIRTBIKE's 190, the user's file), and row 5's 0.75 would ask 11.3 m/s on average,
the flat streets to the finish included."""
CHECKPOINT_EVERY_M = 180.0
MAX_CHECKPOINTS = 24
CLIMB_EVERY_M = 200.0
MAX_CLIMB_CHECKPOINTS = 14
BIKE_IN = 1
"""The bike stands this many points (25 m each) along the way from its start."""
START_FROM_HOME_M = 5000.0


def _heading(a: Sequence[float], b: Sequence[float]) -> float:
    """Game heading (0 north, 90 west) from a towards b."""
    return round(math.degrees(math.atan2(-(b[0] - a[0]), b[1] - a[1])) % 360.0, 1)


def checkpoints(
    points: Sequence[tuple[float, float]], every: float, most: int
) -> list[tuple[float, float]]:
    """Points about ``every`` metres apart along the way (wider when it would take more
    than ``most``), its end the last."""
    length = sum(kit.dist(a, b) for a, b in itertools.pairwise(points))
    every = max(every, length / most)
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


def _r(p: Sequence[float]) -> list[float]:
    return [round(float(p[0]), 1), round(float(p[1]), 1)]


@register("downhill")
def downhill(
    ctx: Any, t: Mapping[str, Any], home: Any, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    options = []
    for d in ctx.terrain("descent"):
        pts = list(d.get("points") or [])
        climb = d.get("climb")
        if len(pts) < BIKE_IN + 4 or (climb and len(climb.get("points") or []) < BIKE_IN + 3):
            continue
        first = climb["points"][0] if climb else pts[0]
        far = kit.dist((home.x, home.y), (float(first[0]), float(first[1])))
        if far > START_FROM_HOME_M:
            continue
        options.append((d["id"] in ctx.used_terrain, round(far / 500.0), str(d["id"]), d))
    if not options:
        return "no way down from the high ground into town within 5 km of the contact"
    options.sort(key=lambda o: o[:3])
    fresh = [o for o in options if not o[0]] or options
    chosen: Mapping[str, Any] = kit.pick(fresh[:2], key, "descent")[3]
    ctx.used_terrain.add(str(chosen["id"]))
    down = [(float(p[0]), float(p[1])) for p in chosen["points"]]
    climb = chosen.get("climb")
    up = [(float(p[0]), float(p[1])) for p in climb["points"]] if climb else []
    model = SANCHEZ if climb else MOUNTAIN_BIKE
    what = "dirt" if climb else "mtb"
    ride_from = up if climb else down
    bike_at = ride_from[BIKE_IN]
    heading = _heading(bike_at, ride_from[BIKE_IN + 1])
    top = down[0]
    fills = {
        **blanks,
        "district": kit.district(ctx, top[0], top[1]),
        "place2": kit.district(ctx, down[-1][0], down[-1][1], "town"),
    }
    length = sum(kit.dist(a, b) for a, b in itertools.pairwise(down))
    rules = kit.rules()
    row = dict(ctx.row or kit.rows()[0])
    if model == MOUNTAIN_BIKE:
        row["time_factor"] = max(float(row["time_factor"]), MTB_MIN_FACTOR)
    # The clock runs from the top (the first checkpoint down): the drive there and the
    # ride up are not in it.
    limit = kit.time(length / float(rules["road_factor"]), SPEED_MPS[model], row)
    # The row's time off the bike, and more: a bike on a steep trail throws its rider.
    leave = int(ctx.rule("leave_s")) + int(rules["slow_mount_extra_s"])
    lines = t["lines"]

    def line(slot: str) -> str:
        return kit.fill(str(kit.pick(lines[slot], key, slot)), fills)

    objectives: list[dict[str, Any]] = [
        {
            "type": "get_vehicle",
            "vehicle": {"model": model, "at": _r(bike_at), "heading": heading},
            "leave_s": leave,
            "text": line(f"get_{what}"),
            "warn_text": line("warn"),
            "left_text": line("left"),
            "wrecked_text": line("wrecked"),
        }
    ]
    metres = kit.dist((home.x, home.y), bike_at) + length
    if climb:
        up_ride = up[BIKE_IN:]
        objectives.append(
            {
                "type": "course",
                "points": [
                    _r(p) for p in checkpoints(up_ride, CLIMB_EVERY_M, MAX_CLIMB_CHECKPOINTS)
                ],
                "radius": 8,
                "in_vehicle": True,
                "text": line("climb"),
            }
        )
        metres += sum(kit.dist(a, b) for a, b in itertools.pairwise(up_ride))
    down_ride = down if climb else down[BIKE_IN:]
    objectives.append(
        {
            "type": "course",
            "points": [_r(p) for p in checkpoints(down_ride, CHECKPOINT_EVERY_M, MAX_CHECKPOINTS)],
            "radius": 8,
            "in_vehicle": True,
            "seconds": limit,
            "text": line("descend" if climb else "course"),
        }
    )
    return {
        "reward": {"money": kit.money(metres, step, 400)},
        "objectives": objectives,
        "time_out_text": line("time_out"),
        "_blanks": fills,
    }
