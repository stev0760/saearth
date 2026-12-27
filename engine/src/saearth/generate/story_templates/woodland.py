"""More missions in the woods (story terrain kinds ``woods`` and ``clearing``), after the
manhunt (``woods.py``). Each one keeps the player's way in and out on ground the finder
checked: the straight walk from a street to a camp crosses no water, building or steep
ground (``story_terrain._camps``), as does the walk to a clearing
(``story_terrain._clearings``).

``hunted``: a pickup deep in the woods is a setup. CJ parks where a street meets the
trees, walks in to the package by a fire nobody is sitting at, and once he has it armed
men come out of the trees behind him (each made out of his view, 35 to 150 m from him)
and hunt him while he runs back to the road; on the higher rows a second group comes
from the sides once he is on his way. The contact hands him a pistol first.

``camp_raid``: a rival crew's camp in a clearing (else at a camp deep in the trees): a
fire, chairs, a woodpile and their stash of crates. CJ goes in on foot from the road,
the crew stands round the fire with lookouts facing the way in, then he takes the stash
(a bag) and brings it to the contact; on the higher rows more of them come back through
the trees from the sides and he must get out to the road first.

``dead_drops``: bags thrown into the woods, against the clock: each bag shown on the
radar in turn (a search in the trees against a time limit would be a guess), all within
one camp's hiding places, then back out to the road.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from typing import Any

from saearth.generate.story_templates import kit, register

Pt = tuple[float, float]

EDGE_FROM_HOME_M = 4500.0
"""Woods whose way in is farther than this from the contact are not used."""
HUNTED_WALK_M = (150.0, 700.0)
"""How far the package is from the road: far enough to be a run, near enough to finish."""
RAID_WALK_M = (100.0, 450.0)
"""How far a clearing camp is from where the car stops (an access closer than this is a
camp the player would drive into)."""
RAID_CAMP_WALK_M = (150.0, 700.0)
"""The same for a camp deep in the trees (no clearing near enough)."""
DROPS_WALK_M = (120.0, 600.0)
SPOT_FROM_MEET_M = (45.0, 140.0)
"""Where men may come from: this far from the place the player is when they come (the
script makes a man only 35 to 150 m from the player, ``storymissions.SPAWN_NEAR_M``)."""
THEN_AFTER_M = 60.0
"""The second group of the hunted comes once the player is this far on his way out."""
DOUBLE_UP_M = 2.5
"""Two men on one spot stand this far apart."""
FIRE_RING_M = 3.2
LOOKOUT_M = 11.0
STASH_M = 6.5
CROWDS = 8
"""At most this many men in one objective (the mission format's limit)."""
PACKAGE = 1210
"""The briefcase (dynamic.ide), the package of the other generated pickups."""
BAG = 1550
"""CJ_MONEY_BAG (dynamic2.ide, gta3.img; id read in the user's own files)."""
COUNTRY_TOUGHS = (161, 162, 200)
"""CWMYFR, CWMYHB1, CWMYHB2 (peds.ide, STAT_TOUGH_GUY; ids read in the user's own
peds.ide): the crew that camps in the woods. Not a gang's ped type, so a kill provokes
no gang war."""
HUNTED_ARM = ("pistol", 85)
ARM_AMMO = {"pistol": 68, "shotgun": 24, "rifle": 30}
RUN_MPS = 4.5
"""Own choice: the pace a dead-drops time limit allows on foot in the trees (CJ sprints
faster, but not for long and not through undergrowth)."""


def _sub(a: Pt, b: Pt) -> Pt:
    return a[0] - b[0], a[1] - b[1]


def _unit(a: Pt, b: Pt) -> Pt:
    dx, dy = _sub(b, a)
    n = math.hypot(dx, dy) or 1.0
    return dx / n, dy / n


def _frame(p: Pt, origin: Pt, toward: Pt) -> tuple[float, float]:
    """(metres along origin->toward, metres to the side) of p."""
    ux, uy = _unit(origin, toward)
    dx, dy = _sub(p, origin)
    return dx * ux + dy * uy, -dx * uy + dy * ux


def _at(origin: Pt, toward: Pt, along: float, side: float) -> Pt:
    ux, uy = _unit(origin, toward)
    return origin[0] + along * ux - side * uy, origin[1] + along * uy + side * ux


def _r(p: Pt) -> list[float]:
    return [round(p[0], 1), round(p[1], 1)]


def _heading(a: Pt, b: Pt) -> float:
    """Game heading (0 north, 90 west) from a towards b."""
    return round(math.degrees(math.atan2(-(b[0] - a[0]), b[1] - a[1])) % 360.0, 1)


def _spread(points: Sequence[Pt], n: int, origin: Pt) -> list[Pt]:
    """Up to n of the points, far apart: the nearest to origin first, then each next the
    one farthest from those taken (ties by position)."""
    left = sorted(points, key=lambda p: (kit.dist(p, origin), p))
    out: list[Pt] = []
    while left and len(out) < n:
        if not out:
            pick = left[0]
        else:
            pick = max(left, key=lambda p: (min(kit.dist(p, q) for q in out), -p[0], -p[1]))
        out.append(pick)
        left.remove(pick)
    return out


def _men(spots: Sequence[Pt], count: int, away: Pt) -> list[Pt]:
    """``count`` men on these spots in turn; a second man on a spot stands beside the
    first (across the line to ``away``)."""
    out: list[Pt] = []
    for j in range(count):
        p = spots[j % len(spots)]
        lap = j // len(spots)
        if lap:
            ux, uy = _unit(p, away)
            side = DOUBLE_UP_M * lap
            p = (p[0] - side * uy, p[1] + side * ux)
        out.append(p)
    return out


def _crew_models(ctx: Any, key: str) -> list[int]:
    """The stock models of one of the gangs that come as attackers (not the Ballas or
    the Vagos: no gang war), so a crew wears one gang's look."""
    from saearth.generate import gangs as gg
    from saearth.generate import story

    groups = [
        list(g.ped_models)
        for k in story.THUG_GANGS
        for g in [gg.gang_by_key(k)]
        if g is not None and g.ped_models
    ]
    if not groups:
        return [int(m) for m in ctx.thugs[:3]]
    return [int(m) for m in kit.pick(groups, key, "crew")[:3]]


_keys = kit.woods_keys


def _taken(ctx: Any, meet: Pt, road: Pt) -> bool:
    """Whether the story has sent the player to this place in the woods or up this road
    already (a mission there again would repeat the walk in: left out instead)."""
    return any(k in ctx.used_terrain for k in _keys(meet, road))


def _freshness(ctx: Any, wood_id: str, meet: Pt, road: Pt) -> tuple[bool, bool]:
    """(always False: taken places are left out, ``_taken``; the wood used already):
    sorted first, so an unused wood comes first."""
    return (_taken(ctx, meet, road), wood_id in ctx.used_terrain)


def _home(home: Any) -> Pt:
    return float(home.x), float(home.y)


def _first_spots(near: Sequence[Pt], meet: Pt, road: Pt) -> tuple[list[Pt], list[Pt]]:
    """(behind, beside) of the places near the package: behind, farther from the road
    than the package; beside, 40 to 75 m out to a side of the way to the road and not
    ahead along it."""
    gap = kit.dist(meet, road)
    behind = [p for p in near if kit.dist(p, road) >= gap + 20.0]
    beside = []
    for p in near:
        along, side = _frame(p, meet, road)
        if abs(side) >= 30.0 and -30.0 <= along <= 25.0 and kit.dist(p, meet) <= 75.0:
            beside.append(p)
    return behind, [p for p in beside if p not in behind]


def _near_points_of(points: Sequence[Pt], taken: Sequence[Pt]) -> list[Pt]:
    return [p for p in points if p not in taken]


def _near_points(w: Mapping[str, Any], c: Mapping[str, Any]) -> list[Pt]:
    """A camp's hiding places and the wood's interior points (where a person stands)."""
    pts = [(float(p[0]), float(p[1])) for p in c.get("hide", ())]
    pts += [(float(p[0]), float(p[1])) for p in w.get("interior", ())]
    return sorted(set(pts))


# ---- hunted ----------------------------------------------------------------------------


@register("hunted")
def hunted(
    ctx: Any, t: Mapping[str, Any], home: Any, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    men = int(ctx.rule("hunted_men"))
    then = min(int(ctx.rule("hunted_then")), CROWDS - men)
    options = []
    for w in ctx.terrain("woods"):
        for c in w.get("camps", ()):
            if "street" not in c:
                continue
            walk = float(c["walk_m"])
            if not HUNTED_WALK_M[0] <= walk <= HUNTED_WALK_M[1]:
                continue
            road: Pt = (float(c["street"][0]), float(c["street"][1]))
            meet: Pt = (float(c["at"][0]), float(c["at"][1]))
            home_d = kit.dist(_home(home), road)
            if home_d > EDGE_FROM_HOME_M or _taken(ctx, meet, road):
                continue
            near = [
                p
                for p in _near_points(w, c)
                if SPOT_FROM_MEET_M[0] <= kit.dist(p, meet) <= SPOT_FROM_MEET_M[1]
            ]
            behind, beside = _first_spots(near, meet, road)
            if not behind or len(behind) + len(beside) < 2:
                continue
            options.append(
                (_freshness(ctx, str(w["id"]), meet, road), round(home_d / 500.0),
                 _keys(meet, road)[0], meet, road, near, str(w["id"]))
            )  # fmt: skip
    if not options:
        return (
            "no camp in a wood 150 to 700 m from a street by a walk the finder checked, with "
            "places behind it for men to come from, within 4.5 km, not used by the story yet"
        )
    options.sort(key=lambda o: o[:3])
    fresh = [o for o in options if o[0] == options[0][0]]
    _, _, _, meet, road, near, wood_id = kit.pick(fresh[:3], key, "camp")
    ctx.used_terrain.update({wood_id, *_keys(meet, road)})
    walk = kit.dist(meet, road)
    # The setup springs at the package: some come from his sides there (off the screen
    # while he faces the package, near enough for a pistol to reach him as he runs), the
    # rest from behind him as he turns for the road. Never from between him and it.
    behind, beside = _first_spots(near, meet, road)
    n_beside = men // 2 if beside else 0
    side_spots = _spread(beside, min(len(beside), max(1, (n_beside + 1) // 2)), meet)
    back_spots = _spread(behind, min(len(behind), max(1, (men - n_beside + 1) // 2)), meet)
    first_spots = [*side_spots, *back_spots]
    # The second group from the sides once he is on his way, never on the path ahead.
    on_way = _at(meet, road, THEN_AFTER_M, 0.0)
    sides = []
    for p in _near_points_of(near, first_spots):
        along, side = _frame(p, meet, road)
        if (
            abs(side) >= 40.0
            and along <= walk - THEN_AFTER_M
            and 45.0 <= kit.dist(p, on_way) <= 130.0
        ):
            sides.append(p)
    later_spots = _spread(sides, min(len(sides), max(1, (then + 1) // 2)), meet) if then else []
    if then and not later_spots:
        men, then = min(CROWDS, men + 1), 0  # no room on the sides: one more behind instead
    first_men = [
        *(_men(side_spots, n_beside, road) if n_beside else []),
        *_men(back_spots, men - n_beside, road),
    ]
    later_men = _men(later_spots, then, road) if then else []
    crew = _crew_models(ctx, key)
    fills = {**blanks}
    escape: dict[str, Any] = {
        "type": "escape",
        "at": _r(road),
        "radius": 8,
        "enemies": {"model": crew[0], "models": crew, "weapon": str(ctx.rule("hunted_weapon"))},
        "enemies_at": [_r(p) for p in [*first_men, *later_men]],
        "accuracy": int(ctx.rule("hunted_accuracy")),
        "text": kit.fill(kit.line(t, "escape", key), fills),
    }
    if later_men:
        escape["first"] = len(first_men)
        # LOCATE_CHAR_ANY_MEANS_2D tests a box, not a circle (gta-reversed LocateChar
        # commands): the trigger is the box round the road whose half side is the
        # package's larger offset from it less the way he has come, so he starts
        # outside it whatever the angle.
        box = max(abs(meet[0] - road[0]), abs(meet[1] - road[1]))
        escape["then_m"] = round(max(20.0, box - THEN_AFTER_M))
        escape["then_weapon"] = str(ctx.rule("hunted_then_weapon"))
    # The package by a fire somebody left burning, a chair beside it.
    fire = _at(meet, road, -3.0, 0.0)
    chair = _at(meet, road, -3.0, 2.2)
    props = [
        {"prop": "fire", "at": _r(fire), "objective": 2},
        {"prop": "chair", "at": _r(chair), "heading": _heading(chair, fire), "objective": 2},
        {"prop": "crate", "at": _r(_at(meet, road, 0.0, -1.4)),
         "heading": float(kit.hash_of(key, "crate") % 360), "objective": 2},
    ]  # fmt: skip
    metres = kit.dist(_home(home), road) + 2.0 * walk
    return {
        "reward": {"money": kit.money(metres, step, 450)},
        "arm": {"weapon": HUNTED_ARM[0], "ammo": HUNTED_ARM[1]},
        "objectives": [
            {"type": "go_to", "at": _r(road), "radius": 10,
             "text": kit.fill(kit.line(t, "go_to", key), fills)},
            {"type": "collect", "at": _r(meet), "pickup_model": PACKAGE,
             "text": kit.fill(kit.line(t, "collect", key), fills)},
            escape,
        ],
        "props": props,
        "_blanks": fills,
    }  # fmt: skip


# ---- camp raid -------------------------------------------------------------------------


def _raid_sites(ctx: Any, home: Any, then: int) -> list[tuple[Any, ...]]:
    """(used, not a clearing, distance band, id, wood id, centre, way in, spots) of every
    camp the raid can use: clearings first, then camps deep in the trees."""
    woods = {str(w["id"]): w for w in ctx.terrain("woods")}
    out = []
    for c in ctx.terrain("clearing"):
        wid = str(c.get("woods"))
        acc = c.get("access") or {}
        if wid not in woods or acc.get("road") not in ("street", "track"):
            continue
        if not RAID_WALK_M[0] <= float(acc.get("m", 0)) <= RAID_WALK_M[1]:
            continue
        way: Pt = (float(acc["at"][0]), float(acc["at"][1]))
        home_d = kit.dist(_home(home), way)
        if home_d > EDGE_FROM_HOME_M:
            continue
        centre: Pt = (float(c["at"][0]), float(c["at"][1]))
        if _taken(ctx, centre, way) or str(c["id"]) in ctx.used_terrain:
            continue
        spots = [(float(p[0]), float(p[1])) for p in c.get("around", ())]
        fresh = _freshness(ctx, wid, centre, way)
        fresh = (fresh[0] or str(c["id"]) in ctx.used_terrain, fresh[1])
        out.append((fresh, False, round(home_d / 500.0), str(c["id"]), wid, centre, way, spots))
    for w in woods.values():
        for c in w.get("camps", ()):
            if "street" not in c:
                continue
            if not RAID_CAMP_WALK_M[0] <= float(c["walk_m"]) <= RAID_CAMP_WALK_M[1]:
                continue
            way = (float(c["street"][0]), float(c["street"][1]))
            home_d = kit.dist(_home(home), way)
            if home_d > EDGE_FROM_HOME_M:
                continue
            centre = (float(c["at"][0]), float(c["at"][1]))
            if _taken(ctx, centre, way):
                continue
            cid = _keys(centre, way)[0]
            fresh = _freshness(ctx, str(w["id"]), centre, way)
            out.append((fresh, True, round(home_d / 500.0), cid, str(w["id"]), centre, way,
                        _near_points(w, c)))  # fmt: skip
    keep = []
    for site in out:
        if then and len(_raid_flanks(site[5], site[6], site[7])) < 2:
            continue
        keep.append(site)
    return sorted(keep, key=lambda s: s[:4])


def _raid_flanks(centre: Pt, way: Pt, spots: Sequence[Pt]) -> list[Pt]:
    """Where more of them come back from: 50 to 150 m from the camp, off to the sides of
    the way out (never on it, and off the view of a player looking down it)."""
    out = []
    for p in spots:
        d = kit.dist(p, centre)
        if not 50.0 <= d <= 150.0:
            continue
        along, side = _frame(p, centre, way)
        angle = math.degrees(math.atan2(abs(side), along))
        if 50.0 <= angle <= 150.0:
            out.append(p)
    return out


@register("camp_raid")
def camp_raid(
    ctx: Any, t: Mapping[str, Any], home: Any, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    guards = int(ctx.rule("raid_guards"))
    lookouts = int(ctx.rule("raid_lookouts"))
    then = int(ctx.rule("raid_then"))
    sites = _raid_sites(ctx, home, then)
    if not sites:
        return (
            "no clearing 100 to 450 m (or camp 150 to 700 m) from a street or track by a walk "
            "the finder checked, within 4.5 km, not used by the story yet"
            + (", with room for more men round it" if then else "")
        )
    fresh = [s for s in sites if s[0] == sites[0][0]]
    fresh = [s for s in fresh if not s[1]] or fresh  # a real clearing where there is one
    _, _, _, site_id, wood_id, centre, way, spots = kit.pick(fresh[:3], key, "site")
    ctx.used_terrain.update({site_id, wood_id, *_keys(centre, way)})
    # The crew round the fire, facing it, and the lookouts facing the way in.
    base = math.atan2(way[1] - centre[1], way[0] - centre[0])
    ring = [
        (centre[0] + FIRE_RING_M * math.cos(base + math.pi * (1 + 2 * j) / guards),
         centre[1] + FIRE_RING_M * math.sin(base + math.pi * (1 + 2 * j) / guards))
        for j in range(guards)
    ]  # fmt: skip
    watch = [
        _at(centre, way, LOOKOUT_M * math.cos(a), LOOKOUT_M * math.sin(a))
        for a in ((0.0,) if lookouts == 1 else (-0.6, 0.6))[:lookouts]
    ]
    stash = _at(centre, way, -STASH_M, 0.0)
    bag = _at(centre, way, -STASH_M + 1.6, 0.0)
    chairs = [
        (centre[0] + FIRE_RING_M * math.cos(base + math.pi * 2 * j / guards),
         centre[1] + FIRE_RING_M * math.sin(base + math.pi * 2 * j / guards))
        for j in (1, guards - 1)
    ]  # fmt: skip
    props: list[dict[str, Any]] = [{"prop": "fire", "at": _r(centre), "objective": 2}]
    for ch in chairs:
        props.append(
            {"prop": "chair", "at": _r(ch), "heading": _heading(ch, centre), "objective": 2}
        )
    turn = _heading(stash, centre)
    props += [
        {"prop": "woodpile", "at": _r(_at(centre, way, 0.0, 6.0)), "heading": turn, "objective": 2},
        {"prop": "military_crate", "at": _r(stash), "heading": turn, "objective": 2},
        {"prop": "gun_crate", "at": _r(_at(centre, way, -STASH_M, 1.6)), "heading": turn,
         "objective": 2},
        {"prop": "ammo_box", "at": _r(_at(centre, way, -STASH_M, -1.5)), "heading": turn,
         "objective": 2},
    ]  # fmt: skip
    fills = {**blanks}
    walk = kit.dist(centre, way)
    hunt = {
        "type": "hunt",
        "area": {"at": _r(centre), "radius": 30},
        "marker": "point",
        "targets_at": [_r(p) for p in [*ring, *watch]],
        "face_at": _r(centre),
        "lookouts": len(watch),
        "enemies": {"model": COUNTRY_TOUGHS[0], "models": list(COUNTRY_TOUGHS),
                    "weapon": str(ctx.rule("raid_weapon"))},
        "accuracy": int(ctx.rule("raid_accuracy")),
        "reveal_m": 60,
        "notice_m": int(ctx.rule("raid_notice_m")),
        "text": kit.fill(kit.line(t, "hunt", key), fills),
    }  # fmt: skip
    objectives: list[dict[str, Any]] = [
        {"type": "go_to", "at": _r(way), "radius": 10,
         "text": kit.fill(kit.line(t, "go_to", key), fills)},
        hunt,
        {"type": "collect", "at": _r(bag), "pickup_model": BAG,
         "text": kit.fill(kit.line(t, "collect", key), fills)},
    ]  # fmt: skip
    if then:
        flanks = _spread(_raid_flanks(centre, way, spots), max(2, (then + 1) // 2), centre)
        objectives.append(
            {
                "type": "escape",
                "at": _r(way),
                "radius": 8,
                "enemies": {
                    "model": COUNTRY_TOUGHS[0],
                    "models": list(COUNTRY_TOUGHS),
                    "weapon": str(ctx.rule("raid_then_weapon")),
                },
                "enemies_at": [_r(p) for p in _men(flanks, then, centre)],
                "accuracy": int(ctx.rule("raid_accuracy")),
                "text": kit.fill(kit.line(t, "escape", key), fills),
            }
        )
    objectives.append(
        {
            "type": "deliver",
            "at": [home.x, home.y],
            "radius": 4,
            "text": kit.fill(kit.line(t, "deliver", key), fills),
        }
    )
    weapon = str(ctx.rule("raid_arm"))
    metres = 2.0 * kit.dist(_home(home), way) + 2.0 * walk
    return {
        "reward": {"money": kit.money(metres, step, 500)},
        "arm": {"weapon": weapon, "ammo": ARM_AMMO[weapon]},
        "objectives": objectives,
        "props": props,
        "_blanks": fills,
    }


# ---- dead drops ------------------------------------------------------------------------


@register("dead_drops")
def dead_drops(
    ctx: Any, t: Mapping[str, Any], home: Any, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    count = int(ctx.rule("drop_count"))
    options = []
    for w in ctx.terrain("woods"):
        for c in w.get("camps", ()):
            if "street" not in c or len(c["hide"]) < count:
                continue
            if not DROPS_WALK_M[0] <= float(c["walk_m"]) <= DROPS_WALK_M[1]:
                continue
            road: Pt = (float(c["street"][0]), float(c["street"][1]))
            home_d = kit.dist(_home(home), road)
            if home_d > EDGE_FROM_HOME_M:
                continue
            meet = (float(c["at"][0]), float(c["at"][1]))
            if _taken(ctx, meet, road):
                continue
            options.append(
                (_freshness(ctx, str(w["id"]), meet, road), round(home_d / 500.0),
                 _keys(meet, road)[0], road, c, str(w["id"]), meet)
            )  # fmt: skip
    if not options:
        return (
            f"no camp with {count} hiding places 120 to 600 m from a street by a walk the "
            "finder checked, within 4.5 km, not used by the story yet"
        )
    options.sort(key=lambda o: o[:3])
    fresh = [o for o in options if o[0] == options[0][0]]
    _, _, _, road, camp, wood_id, meet = kit.pick(fresh[:3], key, "camp")
    ctx.used_terrain.update({wood_id, *_keys(meet, road)})
    hide = [(float(p[0]), float(p[1])) for p in camp["hide"]]
    picked = _spread(hide, count, road)
    # Nearest first from the road, then each next the nearest left.
    route: list[Pt] = []
    here = road
    left = list(picked)
    while left:
        nxt = min(left, key=lambda p: (kit.dist(here, p), p))
        route.append(nxt)
        left.remove(nxt)
        here = nxt
    legs = [road, *route, road]
    on_foot = sum(kit.dist(a, b) for a, b in itertools.pairwise(legs))
    # The time rule with the walk at a running pace: the drive by road at the drive
    # speed, then the walk, times the row's factor, plus its margin; and, as the race,
    # time to find a car (the clock starts at the contact).
    row = ctx.row or kit.rows()[0]
    rules = kit.rules()
    road_m = kit.dist(_home(home), road) * float(rules["road_factor"])
    raw = road_m / float(rules["drive_speed_mps"]) + on_foot / RUN_MPS
    margin = float(row["margin_s"]) + float(rules["car_margin_s"])
    limit = int(math.ceil((raw * float(row["time_factor"]) + margin) / 10.0) * 10)
    fills = {**blanks}
    objectives: list[dict[str, Any]] = [
        {
            "type": "go_to",
            "at": _r(road),
            "radius": 10,
            "text": kit.fill(kit.line(t, "go_to", key), fills),
        }
    ]
    # The bags between the first and the last take the "next" lines in turn, so two in a
    # row never read the same.
    nexts = sorted(t["lines"]["next"], key=lambda line: (kit.hash_of(key, "next", line), line))
    for j, p in enumerate(route):
        if j == 0:
            text = kit.line(t, "first", key)
        elif j == len(route) - 1:
            text = kit.line(t, "last", key)
        else:
            text = str(nexts[(j - 1) % len(nexts)])
        objectives.append(
            {"type": "collect", "at": _r(p), "pickup_model": BAG, "text": kit.fill(text, fills)}
        )
    objectives.append(
        {
            "type": "deliver",
            "at": _r(road),
            "radius": 10,
            "text": kit.fill(kit.line(t, "deliver", key), fills),
        }
    )
    metres = kit.dist(_home(home), road) + on_foot
    return {
        "reward": {"money": kit.money(metres, step, 350)},
        "time_limit_s": limit,
        "fail": ["time_out"],
        "objectives": objectives,
        "time_out_text": kit.fill(kit.line(t, "time_out", key), fills),
        "_blanks": fills,
    }
