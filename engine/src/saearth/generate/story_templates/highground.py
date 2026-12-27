"""Missions on the high ground (story terrain kind ``descent``).

``downhill``: a timed run from the high ground down into town, along the map's own
tracks and paths and then its streets (``story_terrain._descent``). Where a car gets
near the top, a mountain bike waits up there and the player drives up to it, as in the
stock mountain-bike races; where none does, a dirt bike waits where the way up leaves
the streets, the player rides it up to the top (checkpoints, no clock) and the clock
starts there. Leaving the bike for long or wrecking it fails the run; the clock by the
course rule (``kit.course_time``) at the vehicle's descent speed, from a first-time
rider's on the first row to a good run's on the last. The timed run ends where the
descent ends (``run_end``: a long near-flat tail is not ridden against the clock), and
its checkpoints leave no hairpin or loop to cut (``kit.trail_checkpoints``); its sharp
bends add time (``kit.course_bends``), and its finish has room to stop
(``kit.clear_finish``). The player keeps the bike at the finish.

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
VEHICLE = {MOUNTAIN_BIKE: "mountain_bike", SANCHEZ: "dirt_bike"}
"""The keys of ``rules.course_speed_mps`` (ground ``descent``). The mountain bike's good
speed is lower than the dirt bike's: pedalled, it has no top speed to spare
(handling.cfg gives MTB a top speed of 140 against DIRTBIKE's 190, the user's file)."""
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
    than ``most``), its end the last, and none a hairpin or a loop lets the rider skip
    (``kit.trail_checkpoints``)."""
    return kit.trail_checkpoints(points, every, most)


def run_end(points: Sequence[Sequence[Any]]) -> int:
    """How many points of a way down (x, y, z, ...) the timed run keeps: all of them, or,
    when the way still runs on for more than ``max_flat_tail_m`` once less than
    ``flat_tail_fall_m`` of fall is left to it, up to ``flat_runout_m`` past the point
    where that is so, or to the last street point within that run-out
    (``kinds.descent`` of ``data/story/terrain.json``): the run ends where the descent
    ends (validation H4: the last 1.6 km of a way down fell 19 m)."""
    cfg = kit.terrain_rules()["kinds"]["descent"]
    fall = float(cfg.get("flat_tail_fall_m", 0.0))
    if fall <= 0.0 or len(points) < 2 or len(points[0]) < 3:
        return len(points)
    zs = [float(p[2]) for p in points]
    cum = [0.0]
    for a, b in itertools.pairwise(points):
        cum.append(cum[-1] + kit.dist((float(a[0]), float(a[1])), (float(b[0]), float(b[1]))))
    low = math.inf
    left = [0.0] * len(zs)
    for i in range(len(zs) - 1, -1, -1):
        low = min(low, zs[i])
        left[i] = zs[i] - low
    i = next(k for k, v in enumerate(left) if v <= fall)
    if cum[-1] - cum[i] <= float(cfg["max_flat_tail_m"]):
        return len(points)
    want = cum[i] + float(cfg["flat_runout_m"])
    j = next((k for k in range(i, len(cum)) if cum[k] >= want), len(cum) - 1)
    # On a street where the run-out reaches one: the finish is in town where it can be.
    on_street = [k for k in range(i, j + 1) if len(points[k]) > 3 and points[k][3] == "street"]
    return (on_street[-1] if on_street else j) + 1


def _run(d: Mapping[str, Any]) -> list[Sequence[Any]] | None:
    """The way down's points the timed run keeps (``run_end``), or None when the run so
    cut is shorter or drops less than the finder's least (``min_length_m``,
    ``min_drop_m``)."""
    pts = list(d.get("points") or [])
    keep = pts[: run_end(pts)]
    if len(keep) == len(pts):
        return pts
    cfg = kit.terrain_rules()["kinds"]["descent"]
    length = sum(
        kit.dist((float(a[0]), float(a[1])), (float(b[0]), float(b[1])))
        for a, b in itertools.pairwise(keep)
    )
    drop = float(keep[0][2]) - min(float(p[2]) for p in keep)
    if length < float(cfg["min_length_m"]) or drop < float(cfg["min_drop_m"]):
        return None
    return keep


def _r(p: Sequence[float]) -> list[float]:
    return [round(float(p[0]), 1), round(float(p[1]), 1)]


@register("downhill")
def downhill(
    ctx: Any, t: Mapping[str, Any], home: Any, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    options = []
    for d in ctx.terrain("descent"):
        run = _run(d)
        if run is None:
            continue
        pts = run
        climb = d.get("climb")
        if len(pts) < BIKE_IN + 4 or (climb and len(climb.get("points") or []) < BIKE_IN + 3):
            continue
        first = climb["points"][0] if climb else pts[0]
        far = kit.dist((home.x, home.y), (float(first[0]), float(first[1])))
        if far > START_FROM_HOME_M:
            continue
        options.append((d["id"] in ctx.used_terrain, round(far / 500.0), str(d["id"]), d, pts))
    if not options:
        return "no way down from the high ground into town within 5 km of the contact"
    options.sort(key=lambda o: o[:3])
    fresh = [o for o in options if not o[0]] or options
    picked = kit.pick(fresh[:2], key, "descent")
    chosen: Mapping[str, Any] = picked[3]
    ctx.used_terrain.add(str(chosen["id"]))
    # The finish where a rider has room to stop, clear of houses and yards.
    down = [(float(p[0]), float(p[1])) for p in kit.clear_finish(ctx, picked[4])]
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
    row = ctx.row or kit.rows()[0]
    # The clock runs from the top (the first checkpoint down): the drive there and the
    # ride up are not in it.
    limit = kit.course_time(length, VEHICLE[model], "descent", row, bends=kit.course_bends(down))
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
