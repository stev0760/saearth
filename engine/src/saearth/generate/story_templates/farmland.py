"""Missions on farmland (story terrain kinds ``crop`` and ``field_course``,
``saearth.generate.story_fields``).

``field_burn``: hay stacked in a rival's crop field. CJ drives out to the street by the
field, is handed Molotovs and burns every marked stack (stock bales; a stack catches
when one of his fires lands by it and then burns on); the owner's men come from the
roads round the field when the first stack catches, more when half are burning. With no
Molotovs left and hay still standing the job fails. When the last stack burns somebody
calls the sheriff: lose the stars. Numbers by the difficulty row: stacks, spare
Molotovs, how many men, in how many waves, their weapon and aim, the stars.

``field_rally``: a timed run of laps round the inside of one field in an off-road
vehicle that waits at the start (a Sandking, or a buggy in an arid biome). Leaving it
for long or wrecking it fails the race. Laps by the difficulty row (the run at least
``rally_min_m``), the clock by the course rule (``kit.course_time``) at the vehicle's
field speed, slower round a tight loop.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from saearth.generate.story_templates import kit, register

START_FROM_HOME_M = 4500.0
"""A field farther than this from the contact is not used."""
GUARD_MODELS = (161, 162, 200)
"""Stock country men (peds.ide CWMYFR, CWMYHB1, CWMYHB2): the farm's hands."""
GUARD_RING_M = 2.5
"""Men who come from the same road point stand this far round it."""
SANDKING = 495
BF_INJECTION = 424
"""Stock vehicles (vehicles.ide ids): the off-road racing pickup, and the sand buggy."""
BUGGY_BIOMES = frozenset({"arid"})
"""Biomes whose open ground is sand and dirt: the light buggy there, the 4x4 pickup on
the crop rows and grass of every other biome's fields."""
FIELD_VEHICLE = {SANDKING: "sandking", BF_INJECTION: "bf_injection"}
"""The keys of ``rules.course_speed_mps`` (ground ``field``)."""
MIN_LAPS, MAX_LAPS = 2, 4
CATCH_M = 6
"""A stack catches when one of the player's fires burns this near its centre. Own
choice: the stack is about 5 m long and 3.2 m tall, and a Molotov thrown at it from a
few metres often bursts just past it; at 4 m half the long throws in validation did not
count."""


def _pick_feature(
    ctx: Any, kind: str, home: Any, key: str, ok: Any, anchor: Any
) -> Mapping[str, Any] | None:
    """The feature of a kind for this mission: fresh ones first, the nearest to the
    contact (by 500 m steps), then by id; one of the best three by the key."""
    options = []
    for f in ctx.terrain(kind):
        if not ok(f):
            continue
        ax, ay = anchor(f)
        d = kit.dist((home.x, home.y), (float(ax), float(ay)))
        if d > START_FROM_HOME_M:
            continue
        options.append((f["id"] in ctx.used_terrain, round(d / 500.0), str(f["id"]), f))
    if not options:
        return None
    options.sort(key=lambda o: o[:3])
    fresh = [o for o in options if not o[0]] or options
    chosen: Mapping[str, Any] = kit.pick(fresh[:3], key, kind)[3]
    ctx.used_terrain.add(str(chosen["id"]))
    return chosen


def _ring(points: Sequence[Sequence[float]], count: int) -> list[list[float]]:
    """``count`` spots: the points in turn, men sharing a point stand round it."""
    out: list[list[float]] = []
    for j in range(count):
        p = points[j % len(points)]
        k = j // len(points)
        if k == 0:
            out.append([round(float(p[0]), 1), round(float(p[1]), 1)])
            continue
        a = 2.0 * math.pi * k / 6.0
        out.append(
            [
                round(float(p[0]) + GUARD_RING_M * math.cos(a), 1),
                round(float(p[1]) + GUARD_RING_M * math.sin(a), 1),
            ]
        )
    return out


@register("field_burn")
def field_burn(
    ctx: Any, t: Mapping[str, Any], home: Any, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    stacks_n = int(ctx.rule("burn_stacks"))
    field = _pick_feature(
        ctx,
        "crop",
        home,
        key,
        lambda f: len(f.get("stacks", ())) >= stacks_n and len(f.get("men", ())) >= 1,
        lambda f: f["access"]["at"],
    )
    if field is None:
        return (
            f"no crop field with room for {stacks_n} hay stacks and a street beside it "
            "within 4.5 km"
        )
    street = (float(field["access"]["at"][0]), float(field["access"]["at"][1]))
    stacks = [[float(p[0]), float(p[1])] for p in field["stacks"][:stacks_n]]
    men = list(field["men"])
    count = int(ctx.rule("burn_guards"))
    second = count // 2 if int(ctx.rule("burn_waves")) >= 2 else 0
    first = count - second
    # The second wave from another road point where there is one.
    first_at = _ring(men[: max(1, len(men) // 2)] if second else men, first)
    second_at = _ring(men[len(men) // 2 :] or men, second) if second else []
    fills = {**blanks, "district": kit.district(ctx, street[0], street[1], "the edge of town")}
    lines = t["lines"]

    def line(slot: str) -> str:
        return kit.fill(str(kit.pick(lines[slot], key, slot)), fills)

    burn: dict[str, Any] = {
        "type": "burn",
        "targets_at": stacks,
        "heading": float(field.get("heading", 0.0)),
        "catch_m": CATCH_M,
        "weapon": "molotov",
        "ammo": stacks_n + int(ctx.rule("burn_spare")),
        "guards": {
            "model": int(kit.pick(GUARD_MODELS, key, "guards")),
            "weapon": str(ctx.rule("burn_weapon")),
            "accuracy": int(ctx.rule("burn_accuracy")),
        },
        "guards_at": first_at,
        "reinforce_at": second_at,
        "wanted": int(ctx.rule("burn_wanted")),
        "arrive_text": line("arrive"),
        "out_text": line("out"),
        "count_text": line("count"),
        "text": line("burn"),
    }
    walk = float(field["access"].get("walk_m", 0.0))
    metres = kit.dist((home.x, home.y), street) + 2.0 * walk + 2.0 * float(field["reach_m"])
    return {
        "reward": {"money": kit.money(metres, step, 450)},
        "objectives": [
            {
                "type": "go_to",
                "at": [round(street[0], 1), round(street[1], 1)],
                "radius": 15,
                "text": line("go_to"),
            },
            burn,
            {"type": "lose_wanted", "text": line("lose")},
        ],
        "_blanks": fills,
    }


@register("field_rally")
def field_rally(
    ctx: Any, t: Mapping[str, Any], home: Any, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    want = float(ctx.rule("rally_min_m"))

    def fits(f: Mapping[str, Any]) -> bool:
        laps = math.ceil(want / max(1.0, float(f["loop_m"])))
        return MIN_LAPS <= max(MIN_LAPS, laps) <= MAX_LAPS and len(f["loop"]) * MAX_LAPS <= 40

    course = _pick_feature(ctx, "field_course", home, key, fits, lambda f: f["access"]["at"])
    if course is None:
        return "no loop round a field within 4.5 km of the contact for a run of that length"
    loop = [(float(p[0]), float(p[1])) for p in course["loop"]]
    laps = max(MIN_LAPS, math.ceil(want / float(course["loop_m"])))
    buggy = str(course.get("biome", "")) in BUGGY_BIOMES
    what = "buggy" if buggy else "truck"
    start = loop[0]
    fills = {**blanks, "district": kit.district(ctx, start[0], start[1], "the edge of town")}
    lines = t["lines"]

    def line(slot: str) -> str:
        return kit.fill(str(kit.pick(lines[slot], key, slot)), fills)

    length = float(course["loop_m"]) * laps
    rules = kit.rules()
    row = ctx.row or kit.rows()[0]
    # The clock runs from the start of the race, the walk to the vehicle not in it.
    # A tight loop of short legs is slower: a turn at every corner (rules.field_corners).
    fc = rules["field_corners"]
    mean_leg = float(course["loop_m"]) / len(loop)
    corners = (float(fc["base_mps"]) + mean_leg / float(fc["per_m"])) / float(fc["full_mps"])
    corners = max(float(fc["min_share"]), min(1.0, corners))
    model = BF_INJECTION if buggy else SANDKING
    limit = kit.course_time(length, FIELD_VEHICLE[model], "field", row, corners)
    street = (float(course["access"]["at"][0]), float(course["access"]["at"][1]))
    to_start = kit.dist((home.x, home.y), street)
    points = [[round(x, 1), round(y, 1)] for x, y in [*loop[1:], loop[0]]]
    return {
        "reward": {"money": kit.money(length + to_start, step, 350)},
        "objectives": [
            {
                "type": "get_vehicle",
                "vehicle": {
                    "model": model,
                    "at": [round(start[0], 1), round(start[1], 1)],
                    "heading": float(course["heading"]),
                },
                "leave_s": int(ctx.rule("leave_s")),
                "text": line(f"get_{what}"),
                "warn_text": line(f"warn_{what}"),
                "left_text": line(f"left_{what}"),
                "wrecked_text": line(f"wrecked_{what}"),
            },
            {
                "type": "course",
                "points": points,
                "laps": laps,
                "radius": 10,
                "in_vehicle": True,
                "seconds": limit,
                "text": line(f"laps_{laps}"),
            },
        ],
        "time_out_text": line("time_out"),
        "_blanks": fills,
    }
