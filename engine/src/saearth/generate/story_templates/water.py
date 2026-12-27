"""Missions on the water (story terrain kind ``water``, docs/research/terrain-missions.md).

``boat_race``: a boat waits at a landing (a shore point a street or track reaches);
timed checkpoints on the water along the channel to another landing, or out to a turn
and back when the stretch has no second landing far enough away. Leaving the boat for
long or wrecking it fails the race.

``boat_run``: a package waits at a landing; CJ takes it on foot, gets into the boat
moored there and takes it by water to another landing, then walks it up to the road
where the buyer waits. Early in the story the buyer will not wait long (a time limit);
later the pickup brings the police (lose them on the water), and late in the story a
crew waits up from the far landing (standing, facing the water, until the player comes
near one or hurts one), and the contact hands over a gun first.

Both put the boat afloat at the build (``storymissions`` ``get_vehicle`` with a boat:
on water the build draws, with room to turn) and their checkpoints on the water's
surface (``course`` with ``on_water``); the build checks that a boat can run the straight
lines between the checkpoints and leaves the mission out when it cannot. The boat is
chosen by the water's size; its clock follows the course rule (``kit.course_time``,
``rules.course_speed_mps`` of ``data/story/templates.json``, ground ``water``).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from typing import Any

from saearth.generate.story_templates import kit, register
from saearth.generate.story_templates.woodland import ARM_AMMO

DINGHY = 473
SPEEDER = 452
JETMAX = 493
"""Stock boats (vehicles.ide ids, read in the user's own file)."""
BOAT_NAMES = {DINGHY: "dinghy", SPEEDER: "speeder", JETMAX: "jetmax"}
"""The keys of ``rules.course_speed_mps`` (ground ``water``)."""
SMALL_WATER_M = 60.0
"""Own choice: water narrower than this (the finder's navigable width: banks 8 m off
on both sides) gets the dinghy: slow, short and forgiving between close banks; a sports
boat would be on the bank at the first bend."""
WIDE_WATER_M = 150.0
WIDE_COURSE_M = 2500.0
"""Own choice: a race on water this wide over a course this long gets the Jetmax, the
fastest boat a civilian has; between the two the Speeder."""
MIN_WIDTH_M = 20.0
MIN_LENGTH_M = 1000.0
"""Own choice: a stretch narrower or shorter than this gives no boat mission (a creek a
boat scrapes along is worse than no boat mission). The finder lists water 8 m clear of
the banks; these keep the barely qualifying ones out."""
RACE_LEG_M = (1200.0, 3600.0)
"""Own choice: a race runs this far on the water."""
RUN_LEG_M = (800.0, 4000.0)
"""Own choice: a boat run's leg on the water."""
LANDING_FROM_HOME_M = 4500.0
"""A landing farther than this from the contact is not used."""
CHECKPOINT_EVERY_M = 250.0
MAX_CHECKPOINTS = 16
CHECKPOINT_RADIUS_M = 10
"""Own choice: a checkpoint on the water counts within this many metres and is drawn as
big (a land checkpoint is 6 m; a boat turns wide)."""
CHORD_SHARE = 0.4
"""The straight line between two checkpoints stays within this share of the stretch's
navigable width of its middle line, so it keeps clear of the banks."""
LINE_REACH = (80.0, 1.25)
"""Own choice: a landing is used only when its launch point is within the larger of
80 m and 1.25 times the water's width of the stretch's middle line; farther out it is
in a side arm or behind an island, and the course would double back to reach the
line."""
CREW_BACK_M = 20.0
"""Own choice: the crew at the far landing stands this far beyond the road point, away
from the water, so the player stepping ashore is at least this far from them (plus the
walk up from the launch point) and sees them first."""
CREW_APART_M = 6.0
"""Own choice: the crew stands in a line across, this far apart (not one cluster a
single burst finds)."""
CREW_AREA_M = 30
CREW_REVEAL_M = 70
"""The crew's area (the ``hunt`` objective's least radius) and how near the player
comes before each man shows on the radar."""


def _heading(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Game heading (0 north, 90 west) from a towards b."""
    return round(math.degrees(math.atan2(-(b[0] - a[0]), b[1] - a[1])) % 360.0, 1)


def _xy(p: Sequence[Any]) -> tuple[float, float]:
    return float(p[0]), float(p[1])


def _nearest(course: Sequence[tuple[float, float]], p: tuple[float, float]) -> int:
    return min(range(len(course)), key=lambda i: (kit.dist(course[i], p), i))


def _off_line(a: tuple[float, float], b: tuple[float, float], p: tuple[float, float]) -> float:
    """Distance of p from the segment a-b."""
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / n))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


def _checkpoints(path: list[tuple[float, float]], tolerance: float) -> list[tuple[float, float]]:
    """Checkpoints along ``path`` (its first point is where the boat starts, not a
    checkpoint): each the farthest path point whose straight line from the last one
    stays within ``tolerance`` of every path point between them and is at most
    ``CHECKPOINT_EVERY_M`` (or the length over ``MAX_CHECKPOINTS``) long; the path's
    end the last."""
    length = sum(kit.dist(a, b) for a, b in itertools.pairwise(path))
    every = max(CHECKPOINT_EVERY_M, length / MAX_CHECKPOINTS)

    def straight(i: int, j: int) -> bool:
        return all(_off_line(path[i], path[j], path[m]) <= tolerance for m in range(i + 1, j))

    picked: list[int] = []
    i = 0
    while i < len(path) - 1:
        best = i + 1
        for j in range(i + 1, len(path)):
            if kit.dist(path[i], path[j]) > every:
                break
            if straight(i, j):
                best = j
        picked.append(best)
        i = best
    # A last checkpoint a few metres short of the end is no checkpoint: run on to the
    # end from the one before it where the line allows.
    if len(picked) >= 2 and kit.dist(path[picked[-2]], path[-1]) < every / 3.0:
        before = picked[-3] if len(picked) >= 3 else 0
        if kit.dist(path[before], path[-1]) <= every * 1.2 and straight(before, len(path) - 1):
            del picked[-2]
    # A straight run longer than the spacing (out from a landing to the middle line)
    # gets checkpoints along it too.
    out: list[tuple[float, float]] = []
    prev = path[0]
    for j in picked:
        p = path[j]
        n = math.ceil(kit.dist(prev, p) / every)
        for q in range(1, n):
            out.append((prev[0] + (p[0] - prev[0]) * q / n, prev[1] + (p[1] - prev[1]) * q / n))
        out.append(p)
        prev = p
    return out


def _path(course: list[tuple[float, float]], i: int, j: int) -> list[tuple[float, float]]:
    """The course's middle line from index i to index j (either way)."""
    return course[i : j + 1] if i <= j else course[j : i + 1][::-1]


def _length(path: Sequence[tuple[float, float]]) -> float:
    return sum(kit.dist(a, b) for a, b in itertools.pairwise(path))


def _boat(width: float, length: float, race: bool) -> int:
    if width < SMALL_WATER_M:
        return DINGHY
    if race and width >= WIDE_WATER_M and length >= WIDE_COURSE_M:
        return JETMAX
    return SPEEDER


def _speed(model: int, row: Mapping[str, Any] | None) -> float:
    """The average speed the clock allows the boat on the row (``kit.course_speed``)."""
    return kit.course_speed(BOAT_NAMES[model], "water", row)


def _waters(ctx: Any) -> list[tuple[Mapping[str, Any], list[tuple[float, float]]]]:
    out = []
    for w in ctx.terrain("water"):
        if float(w.get("width_m", 0)) < MIN_WIDTH_M or float(w.get("length_m", 0)) < MIN_LENGTH_M:
            continue
        course = [_xy(p) for p in w.get("course") or ()]
        if len(course) >= 2 and w.get("shore"):
            out.append((w, course))
    return out


def _legs(
    ctx: Any, home: Any, span: tuple[float, float], out_and_back: bool
) -> list[tuple[Any, ...]]:
    """Every (start landing, end landing or None for out and back, path) of the map's
    boatable water, best first: fresh water, landings no mission has used yet, a second
    landing, a near start, the leg nearest 2 km, then by position."""
    found: list[tuple[Any, ...]] = []
    for w, course in _waters(ctx):
        used = w["id"] in ctx.used_terrain
        tol = max(4.0, CHORD_SHARE * float(w["width_m"]) / 2.0)
        reach = max(LINE_REACH[0], LINE_REACH[1] * float(w["width_m"]))
        shore = sorted(
            (
                s
                for s in w["shore"]
                if kit.dist(_xy(s["launch"]), course[_nearest(course, _xy(s["launch"]))]) <= reach
            ),
            key=lambda s: (s["at"][0], s["at"][1]),
        )
        for a in shore:
            a_at, a_l = _xy(a["at"]), _xy(a["launch"])
            home_d = kit.dist((home.x, home.y), a_at)
            if home_d > LANDING_FROM_HOME_M:
                continue
            ia = _nearest(course, a_l)
            for b in shore:
                if b is a:
                    continue
                ib = _nearest(course, _xy(b["launch"]))
                path = [a_l, *_path(course, ia, ib)[1:-1], _xy(b["launch"])]
                leg = _length(path)
                if span[0] <= leg <= span[1]:
                    seen = _landing(a) in ctx.used_terrain or _landing(b) in ctx.used_terrain
                    found.append((used, seen, 0, round(home_d / 500.0),
                                  round(abs(leg - 2000.0) / 250.0), str(w["id"]), a_at,
                                  w, a, b, path, tol))  # fmt: skip
            if not out_and_back:
                continue
            # Out to a turn and back: the longer way along the stretch from the landing.
            for end in (0, len(course) - 1):
                way = _path(course, ia, end)
                run = [a_l, *way[1:]]
                half = min(span[1] / 2.0, _length(run))
                if half < span[0] / 2.0:
                    continue
                cut = [run[0]]
                for p in run[1:]:
                    if _length(cut) >= half:
                        break
                    cut.append(p)
                path = cut + cut[-2::-1]
                score = round(abs(_length(path) - 2000.0) / 250.0)
                seen = _landing(a) in ctx.used_terrain
                found.append((used, seen, 1, round(home_d / 500.0), score,
                              str(w["id"]), a_at, w, a, None, path, tol))  # fmt: skip
    found.sort(key=lambda f: f[:7])
    return found


def _landing(shore: Mapping[str, Any]) -> str:
    """The key a landing is kept under in ``ctx.used_terrain``: the next water mission
    starts or ends at another one where the water has one."""
    return f"landing:{round(float(shore['at'][0]))}_{round(float(shore['at'][1]))}"


def _take(ctx: Any, w: Mapping[str, Any], *landings: Mapping[str, Any] | None) -> None:
    ctx.used_terrain.add(str(w["id"]))
    for s in landings:
        if s is not None:
            ctx.used_terrain.add(_landing(s))


def _boat_objective(
    t: Mapping[str, Any],
    model: int,
    landing: Mapping[str, Any],
    toward: tuple[float, float],
    leave: int,
    fills: dict[str, Any],
    key: str,
    line: str,
) -> dict[str, Any]:
    launch = _xy(landing["launch"])
    lines = t["lines"]
    return {
        "type": "get_vehicle",
        "vehicle": {
            "model": model,
            "at": [round(launch[0], 1), round(launch[1], 1)],
            "heading": _heading(launch, toward),
            "board_from": [round(float(landing["at"][0]), 1), round(float(landing["at"][1]), 1)],
        },
        "leave_s": leave,
        "text": kit.fill(kit.line(t, line, key), fills),
        "warn_text": kit.fill(str(kit.pick(lines["warn"], key, "warn")), fills),
        "left_text": kit.fill(str(kit.pick(lines["left"], key, "left")), fills),
        "wrecked_text": kit.fill(str(kit.pick(lines["wrecked"], key, "wrecked")), fills),
    }


def _course(points: list[tuple[float, float]], text: str, seconds: int = 0) -> dict[str, Any]:
    ob: dict[str, Any] = {
        "type": "course",
        "points": [[round(x, 1), round(y, 1)] for x, y in points],
        "radius": CHECKPOINT_RADIUS_M,
        "in_vehicle": True,
        "on_water": True,
        "text": text,
    }
    if seconds:
        ob["seconds"] = seconds
    return ob


@register("boat_race")
def boat_race(
    ctx: Any, t: Mapping[str, Any], home: Any, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    legs = _legs(ctx, home, RACE_LEG_M, out_and_back=True)
    if not legs:
        return (
            "no boatable water (20 m clear of its banks, 1 km long) with a landing within "
            "4.5 km of the contact and room for a 1.2 km course"
        )
    fresh = [f for f in legs if not f[0]] or legs
    *_, w, a, b, path, tol = kit.pick(fresh[:3], key, "leg")
    _take(ctx, w, a, b)
    checkpoints = _checkpoints(path, tol)
    length = _length(path)
    model = _boat(float(w["width_m"]), length, race=True)
    start = _xy(a["at"])
    end = _xy(b["at"]) if b is not None else start
    fills = {
        **blanks,
        "district": kit.district(ctx, start[0], start[1]),
        "place2": kit.district(ctx, end[0], end[1]),
    }
    row = ctx.row or kit.rows()[0]
    # The clock runs from the first checkpoint's line: the course at the boat's speed.
    limit = kit.course_time(length, BOAT_NAMES[model], "water", row)
    leave = int(ctx.rule("leave_s")) + int(kit.rules()["slow_mount_extra_s"])
    to_start = kit.dist((home.x, home.y), start)
    course_line = "course_back" if b is None else "course"
    return {
        "reward": {"money": kit.money(length + to_start, step, 350)},
        "objectives": [
            _boat_objective(t, model, a, checkpoints[0], leave, fills, key, "get_boat"),
            _course(checkpoints, kit.fill(kit.line(t, course_line, key), fills), limit),
        ],
        "time_out_text": kit.fill(kit.line(t, "time_out", key), fills),
        "_blanks": fills,
    }


@register("boat_run")
def boat_run(
    ctx: Any, t: Mapping[str, Any], home: Any, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    legs = _legs(ctx, home, RUN_LEG_M, out_and_back=False)
    if not legs:
        return (
            "no boatable water (20 m clear of its banks, 1 km long) with two landings "
            "0.8 to 4 km apart on the water, one within 4.5 km of the contact"
        )
    fresh = [f for f in legs if not f[0]] or legs
    *_, w, a, b, path, tol = kit.pick(fresh[:3], key, "leg")
    _take(ctx, w, a, b)
    checkpoints = _checkpoints(path, tol)
    length = _length(path)
    model = _boat(float(w["width_m"]), length, race=False)
    a_at, b_at = _xy(a["at"]), _xy(b["at"])
    b_launch = _xy(b["launch"])
    fills = {
        **blanks,
        "district": kit.district(ctx, a_at[0], a_at[1]),
        "place2": kit.district(ctx, b_at[0], b_at[1]),
    }
    wanted = int(ctx.rule("boat_wanted"))
    crew = int(ctx.rule("boat_ambush"))
    leave = int(ctx.rule("leave_s")) + int(kit.rules()["slow_mount_extra_s"])
    lines = t["lines"]
    collect: dict[str, Any] = {
        "type": "collect",
        "at": [round(a_at[0], 1), round(a_at[1], 1)],
        "text": kit.fill(kit.line(t, "collect", key), fills),
    }
    if wanted:
        collect["wanted"] = wanted
    objectives: list[dict[str, Any]] = [collect]
    boat = _boat_objective(
        t, model, a, checkpoints[0], leave, fills, key, "get_boat_hot" if wanted else "get_boat"
    )
    objectives.append(boat)
    if wanted:
        objectives.append(
            {"type": "lose_wanted", "text": kit.fill(kit.line(t, "lose", key), fills)}
        )
    objectives.append(_course(checkpoints, kit.fill(kit.line(t, "course", key), fills)))
    boat["keep_until"] = len(objectives)  # he steps ashore at the far landing
    if crew:
        # Waiting up from the far landing, beyond the road point, facing the water: a
        # crew he sees (and, armed, can answer) before it sees him (``hunt``: standing
        # until he comes ``notice_m`` from one or hurts one).
        ux, uy = b_at[0] - b_launch[0], b_at[1] - b_launch[1]
        n = math.hypot(ux, uy) or 1.0
        ux, uy = ux / n, uy / n
        cx, cy = b_at[0] + ux * CREW_BACK_M, b_at[1] + uy * CREW_BACK_M
        spots = []
        for j in range(crew):
            side = (j - (crew - 1) / 2.0) * CREW_APART_M
            spots.append([round(cx - uy * side, 1), round(cy + ux * side, 1)])
        objectives.append(
            {
                "type": "hunt",
                "area": {"at": [round(cx, 1), round(cy, 1)], "radius": CREW_AREA_M},
                "targets_at": spots,
                "enemies": {
                    "model": kit.pick(ctx.thugs, key, "crew"),
                    "weapon": str(ctx.rule("boat_crew_weapon")),
                },
                "accuracy": int(ctx.rule("boat_crew_accuracy")),
                "reveal_m": CREW_REVEAL_M,
                "notice_m": int(ctx.rule("boat_crew_notice_m")),
                "face_at": [round(b_launch[0], 1), round(b_launch[1], 1)],
                "marker": "point",
                "text": kit.fill(kit.line(t, "ambush", key), fills),
            }
        )
    objectives.append(
        {
            "type": "deliver",
            "at": [round(b_at[0], 1), round(b_at[1], 1)],
            "radius": 6,
            "text": kit.fill(kit.line(t, "deliver", key), fills),
        }
    )
    to_start = kit.dist((home.x, home.y), a_at)
    walk = float(a.get("to_launch_m", 0)) + float(b.get("to_launch_m", 0))
    out: dict[str, Any] = {
        "reward": {"money": kit.money(length + to_start + walk, step, 450 + 150 * crew)},
        "objectives": objectives,
        "_blanks": fills,
    }
    if crew:
        # The contact hands over the row's gun for the crew (as every mission against
        # an armed crew does), unless the player carries one of that kind.
        weapon = str(ctx.rule("raid_arm"))
        out["arm"] = {"weapon": weapon, "ammo": ARM_AMMO[weapon]}
    if not wanted:
        # The buyer will not wait: the drive to the landing (and, as every clock that
        # starts at the contact, time to find a car), the walks to and from the water
        # on foot, the water at the boat's speed.
        row = ctx.row or kit.rows()[0]
        rules = kit.rules()
        drive = kit.time(to_start, None, row) + float(rules["car_margin_s"])
        # The water and the walks by the course rule (never above the boat's good
        # speed, nor CJ's good pace on foot).
        boat_s = length / _speed(model, row)
        walk_s = walk / kit.course_speed("on_foot", "open", row)
        total = int(math.ceil((drive + boat_s + walk_s) / 10.0) * 10)
        out["time_limit_s"] = total
        out["fail"] = ["time_out"]
        out["time_out_text"] = kit.fill(str(kit.pick(lines["time_out"], key, "time_out")), fills)
    return out
