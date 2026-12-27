"""Missions in the woods (story terrain kind ``woods``).

``manhunt``: a crew is hiding in a wood of the map; CJ drives to where a street meets
the trees, goes in and hunts them on foot (a search area on the radar, each man shown
when CJ is close, the whole crew turning on him once one of them notices), then walks
back out to the road. Their camp (a fire, a woodpile, crates) is at the middle of the
area. Numbers by the difficulty row: how many, their weapon and aim, how close CJ gets
before they notice him. The contact hands CJ a gun after the briefing (``arm``: the
camp raid's, a pistol early and the country rifle later), unless he carries one of that
kind: every mission that sends him against an armed crew in the woods does.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from saearth.generate.story_templates import kit, register
from saearth.generate.story_templates.woodland import ARM_AMMO

AREA_MIN_M = 60.0
AREA_MAX_M = 350.0
AREA_PAD_M = 35.0
"""The search area: the camp's distance to its farthest man plus this, kept within
``AREA_MIN_M`` .. ``AREA_MAX_M``."""
CAMP_FROM_EDGE_M = (120.0, 700.0)
"""How far into the wood the camp is, from where CJ goes in."""
EDGE_FROM_HOME_M = 4500.0
"""Woods whose nearest street edge is farther than this from the contact are not used."""
PROP_OFFSETS = (("woodpile", 2.5, 0.0), ("crate", -2.0, 2.0), ("crate", 0.5, -2.5))
"""The camp beside its fire: (prop, metres east, metres north)."""


@register("manhunt")
def manhunt(
    ctx: Any, t: Mapping[str, Any], home: Any, blanks: dict[str, Any], key: str, step: int
) -> dict[str, Any] | str:
    count = int(ctx.rule("hunt_targets"))
    options = []
    for w in ctx.terrain("woods"):
        for c in w.get("camps", ()):
            if "street" not in c or len(c["hide"]) < count:
                continue
            if not CAMP_FROM_EDGE_M[0] <= float(c["walk_m"]) <= CAMP_FROM_EDGE_M[1]:
                continue
            edge = (float(c["street"][0]), float(c["street"][1]))
            home_d = kit.dist((home.x, home.y), edge)
            if home_d > EDGE_FROM_HOME_M:
                continue
            # A camp or a road the story has sent the player to already is left out.
            spot = (float(c["at"][0]), float(c["at"][1]))
            if any(k in ctx.used_terrain for k in kit.woods_keys(spot, edge)):
                continue
            options.append(
                (
                    w["id"] in ctx.used_terrain,
                    round(home_d / 500.0),
                    str(w["id"]),
                    tuple(c["at"]),
                    w,
                    c,
                )
            )
    if not options:
        return (
            f"no camp in a wood with {count} hiding places, 120 to 700 m from a street, "
            "within 4.5 km"
        )
    options.sort(key=lambda o: o[:4])
    fresh = [o for o in options if not o[0]] or options
    _, _, _, _, wood, chosen = kit.pick(fresh[:3], key, "camp")
    camp = (float(chosen["at"][0]), float(chosen["at"][1]))
    edge = (float(chosen["street"][0]), float(chosen["street"][1]))
    around = [(float(p[0]), float(p[1])) for p in chosen["hide"][:count]]
    reach = max(math.hypot(p[0] - camp[0], p[1] - camp[1]) for p in around)
    ctx.used_terrain.update({str(wood["id"]), *kit.woods_keys(camp, edge)})
    radius = max(AREA_MIN_M, min(AREA_MAX_M, reach + AREA_PAD_M))
    fills = {**blanks, "district": kit.district(ctx, edge[0], edge[1])}
    weapon = str(ctx.rule("hunt_weapon"))
    model = kit.pick(ctx.thugs, key, "crew")
    hunt: dict[str, Any] = {
        "type": "hunt",
        "area": {"at": [round(camp[0], 1), round(camp[1], 1)], "radius": round(radius)},
        "targets_at": [[round(x, 1), round(y, 1)] for x, y in around],
        "enemies": {"model": model, "weapon": weapon},
        "accuracy": int(ctx.rule("hunt_accuracy")),
        "reveal_m": 45,
        "notice_m": int(ctx.rule("hunt_notice_m")),
        "text": kit.fill(kit.line(t, "hunt", key), fills),
    }
    props: list[dict[str, Any]] = [
        {"prop": "fire", "at": [round(camp[0], 1), round(camp[1], 1)], "objective": 2}
    ]
    for j, (name, dx, dy) in enumerate(PROP_OFFSETS):
        props.append(
            {
                "prop": name,
                "at": [round(camp[0] + dx, 1), round(camp[1] + dy, 1)],
                "heading": float(kit.hash_of(key, "prop", j) % 360),
                "objective": 2,
            }
        )
    walk = kit.dist(edge, camp)
    metres = kit.dist((home.x, home.y), edge) + 2.0 * walk
    weapon = str(ctx.rule("raid_arm"))
    return {
        "reward": {"money": kit.money(metres, step, 400)},
        "arm": {"weapon": weapon, "ammo": ARM_AMMO[weapon]},
        "objectives": [
            {
                "type": "go_to",
                "at": [round(edge[0], 1), round(edge[1], 1)],
                "radius": 10,
                "text": kit.fill(kit.line(t, "go_to", key), fills),
            },
            hunt,
            {
                "type": "deliver",
                "at": [round(edge[0], 1), round(edge[1], 1)],
                "radius": 12,
                "text": kit.fill(kit.line(t, "leave", key), fills),
            },
        ],
        "props": props,
        "_blanks": fills,
    }
