"""Pickups, collectibles, stunt jumps and hidden vehicles in the spike build
(docs/spikes/25-pickups-in-game.md).

Reads the library map's pickup layer (the selection with the override log applied,
``saearth.api.pickups.pickup_state``), plans it on the build's own world
(``saearth.generate.pickup_writer``) and hands the result to the writers: the script
part goes into main.scm, tags and ramps into ``pickups.ipl``, hidden vehicles become
car generators made by the script, one teleport place per kind, and the findings.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from saearth.api.pickups import pickup_state
from saearth.api.registry import EngineError
from saearth.generate.pickup_items import load_pickup_items
from saearth.generate.pickup_writer import BuildWorld, PickupWorld, plan_pickup_world
from saearth.scm.minimal import CarGenerator
from saearth.writers.ipl import IplInst, quaternion_from_heading, write_ipl

PICKUPS_IPL = "pickups.ipl"


def parse_kinds(text: str, all_kinds) -> set[str]:
    """``all`` (default), ``none``, or a list of kind ids; ``all,-spray_tag`` drops one."""
    out: set[str] = set()
    for tok in (t.strip() for t in text.split(",")):
        if not tok:
            continue
        if tok == "all":
            out |= set(all_kinds)
        elif tok == "none":
            out = set()
        elif tok.startswith("-"):
            out.discard(tok[1:])
        elif tok in all_kinds:
            out.add(tok)
        else:
            raise SystemExit(f"--pickups: unknown kind {tok!r} (kinds: {', '.join(all_kinds)})")
    return out


class _WaterRects:
    def __init__(self, rects, datum: float) -> None:
        self.rects = list(rects)
        self.datum = datum
        self.grid: dict[tuple[int, int], list[int]] = {}
        for i, r in enumerate(self.rects):
            for gx in range(math.floor(r.x0 / 100.0), math.floor(r.x1 / 100.0) + 1):
                for gy in range(math.floor(r.y0 / 100.0), math.floor(r.y1 / 100.0) + 1):
                    self.grid.setdefault((gx, gy), []).append(i)

    def level(self, x: float, y: float) -> float:
        for i in self.grid.get((math.floor(x / 100.0), math.floor(y / 100.0)), ()):
            r = self.rects[i]
            if r.x0 <= x <= r.x1 and r.y0 <= y <= r.y1:
                if getattr(r, "sloped", False):  # a rapid: its surface falls along it
                    return float(r.z_at(x, y)) - self.datum
                return r.level_m - self.datum
        return math.nan


def plan(
    map_entry,
    kinds_text: str,
    *,
    ground,
    road_top,
    water_cover,
    datum: float,
    buildings,
    standing,
    roads,
    extent,
    parked: int,
) -> tuple[PickupWorld | None, str]:
    """The pickup world of the build, or (None, why not)."""
    if map_entry is None:
        return None, "pickups: no library map named like the recipe"
    try:
        state = pickup_state(map_entry)
    except EngineError as exc:
        return None, f"pickups: none ({exc})"
    items = load_pickup_items()
    enabled = parse_kinds(kinds_text, [k.id for k in state.kinds])
    water = _WaterRects(water_cover.rects if water_cover is not None else (), datum)
    roof_z = {s.id: float(s.top_z) - datum for s in standing}

    def surface(x: float, y: float) -> float:
        if road_top is None:
            return math.nan
        return float(road_top(x, y))

    world = BuildWorld(
        ground=lambda x, y: float(ground(x, y)),
        surface=surface,
        water=water.level,
        buildings=buildings,
        roof_z=roof_z,
        roads=roads,
        extent=extent,
    )
    seed = int(map_entry.recipe.settings.get("seed", 0) or 0)
    pw = plan_pickup_world(
        state.selection,
        items,
        world,
        enabled=enabled,
        seed=seed,
        car_generator_budget=max(0, 500 - parked),
    )
    s = pw.summary()
    written = ", ".join(f"{k} {v['written']}/{v['selected']}" for k, v in s["kinds"].items())
    note = (
        f"pickups: {s['pickups']} pickups and collectibles, {s['tags']} tags, "
        f"{s['stunt_jumps']} stunt jumps, {s['vehicles']} hidden vehicles "
        f"(car generators left after {parked} parked: {max(0, 500 - parked)}); "
        f"{s['dropped']} not written; per kind written/selected: {written}"
    )
    if s["limits"]:
        note += "; LIMITS: " + "; ".join(s["limits"])
    return pw, note


def write_ipl_file(pw: PickupWorld, maps: Path) -> str | None:
    insts = [
        IplInst(mid, name, 0, x, y, z, *quaternion_from_heading(rot))
        for mid, name, x, y, z, rot in pw.insts()
    ]
    if not insts:
        return None
    write_ipl(insts, maps / PICKUPS_IPL)
    return PICKUPS_IPL


def car_generators(pw: PickupWorld) -> list[CarGenerator]:
    """Hidden vehicles as script car generators: always there (force spawn), unlocked."""
    return [
        CarGenerator(v.x, v.y, v.z, v.heading_deg, v.model_id, force_spawn=True)
        for v in pw.vehicles
    ]


def shots(pw: PickupWorld) -> list[str]:
    """The `pickups` shot group: for each kind's example, teleport there (the place),
    log what is near and the stats."""
    out = ["keepscripts", "control 1", "stats pickups_start"]
    for line in pw.places:
        name = line.split()[0]
        out += [f"place {name}", f"pickups {name} 30", f"stats {name}"]
    return out


WEAPON_OF_MODEL = {
    331: 1,
    333: 2,
    334: 3,
    335: 4,
    336: 5,
    337: 6,
    338: 7,
    339: 8,
    341: 9,
    321: 10,
    322: 11,
    325: 14,
    326: 15,
    342: 16,
    343: 17,
    344: 18,
    346: 22,
    347: 23,
    348: 24,
    349: 25,
    350: 26,
    351: 27,
    352: 28,
    353: 29,
    355: 30,
    356: 31,
    372: 32,
    357: 33,
    358: 34,
    359: 35,
    360: 36,
    361: 37,
    362: 38,
    363: 39,
    365: 41,
    366: 42,
    367: 43,
    371: 46,
}
"""Weapon type of each weapon model (the game's weapon.dat order), for the log only."""


def _see(name: str, x: float, y: float, z: float, back: float = 4.0, up: float = 1.5) -> str:
    """A fixed camera picture of the point from the south-west."""
    return f"{name} {x - back:.1f} {y - back:.1f} {z + up:.1f} {x:.1f} {y:.1f} {z:.1f}"


def collect_shots(pw: PickupWorld, wait_back: bool = False) -> list[str]:
    """The `collect` shot group: for one written pick of each kind, a picture of it,
    then collect it the way a player does (walk into it, take a photo with the camera,
    spray the tag, drive through the jump, look at the hidden vehicle) and log the
    stats, money, weapon and armour before and after. Read-only commands: nothing
    files a report. At the end, wait for the first pickup to come back."""
    from saearth.generate.pickup_writer import (
        JumpPlacement,
        Placed,
        TagPlacement,
        VehiclePlacement,
    )

    out = [
        "keepscripts",
        "control 1",
        "hud 1",
        "stats collect_start",
        "tags tags_all 9000",
    ]
    first: Placed | None = None
    for kind, what in pw.examples.items():
        n = kind
        if isinstance(what, Placed) and kind == "snapshot":
            # Snapshots show only through the camera (stock); stand 10 m off, aim, fire.
            place = next((p for p in pw.places if p.startswith(f"pickup_{kind} ")), None)
            out += [
                _see(f"see_{n}", what.x, what.y, what.z, 6.0, 1.0),
                "control 1",
                "give 43 50",
            ]
            if place is not None:
                f = place.split()
                out += [f"place pickup_{kind}", f"push face_{n} {f[4]} 0 0.5"]
            out += [
                f"stats {n}_before",
                "aimfire 3500 1800",
                f"stats {n}_after",
                f"pickups {n}_after 40",
            ]
        elif isinstance(what, Placed):
            out += [_see(f"see_{n}", what.x, what.y, what.z), "control 1"]
            if kind == "police_bribe":
                out.append("wanted 2")
            if kind == "health":
                out.append("stats health_note")
            out += [f"stats {n}_before"]
            if what.surface == "under_deck":
                # The teleport finds the deck above: stand beside it and walk in.
                out += [
                    f"place pickup_{kind}",
                    f"walk get_{n} {what.x:.2f} {what.y:.2f} {what.z:.2f} 8",
                ]
            else:
                z = (
                    f"{what.z - 0.6:.2f}"
                    if what.surface in ("roof", "deck", "underwater")
                    else "ground"
                )
                out += [f"hold get_{n} {what.x:.2f} {what.y:.2f} {z} 3"]
            out += [f"stats {n}_after"]
            out += [f"pickups {n}_after 20"]
            if first is None and kind.startswith("weapon_"):
                first = what
            out += [
                f"hold away_{n} {what.x + 15:.1f} {what.y:.1f} ground 1",
                "wanted 0",
            ]
        elif isinstance(what, TagPlacement):
            ux = math.cos(math.radians(what.facing_deg + 90))
            uy = math.sin(math.radians(what.facing_deg + 90))
            fx, fy = what.x + ux * 1.2, what.y + uy * 1.2
            out += [
                (
                    f"see_{n} {what.x + ux * 5.0:.1f} {what.y + uy * 5.0:.1f} "
                    f"{what.z + 0.3:.1f} {what.x:.1f} {what.y:.1f} {what.z:.1f}"
                ),
                "control 1",
                "give 41 500",
                f"hold front_{n} {fx:.2f} {fy:.2f} ground 1",
                f"push face_{n} {(what.facing_deg + 180) % 360:.0f} 0 0.5",
                f"tags {n}_before 5",
                f"stats {n}_before",
                "aimfire 9000 800",
                f"tags {n}_after 5",
                (
                    f"see_{n}_sprayed {what.x + ux * 5.0:.1f} {what.y + uy * 5.0:.1f} "
                    f"{what.z + 0.3:.1f} {what.x:.1f} {what.y:.1f} {what.z:.1f}"
                ),
                "control 1",
                f"stats {n}_after",
            ]
        elif isinstance(what, JumpPlacement):
            rx, ry, rz = what.ramp_xyz
            hx = -math.sin(math.radians(what.heading_deg))
            hy = math.cos(math.radians(what.heading_deg))
            sx, sy = rx - hx * 25.0, ry - hy * 25.0
            out += [
                _see(f"see_{n}_ramp", rx, ry, rz + 1.0, 8.0, 3.0),
                "control 1",
                f"jumps {n} 400",
                f"hold run_{n} {sx:.1f} {sy:.1f} ground 1",
                "vehicle 411",
                f"push {n} {what.heading_deg:.0f} -42 9",
                f"jumps {n}_after 400",
                f"stats {n}_after",
                "leave",
            ]
        elif isinstance(what, VehiclePlacement):
            out += [
                f"hold near_{n} {what.x + 12:.1f} {what.y:.1f} ground 1",
                "gens",
                "wait 1500",
                f"cars {n} 30 {what.x:.1f} {what.y:.1f}",
                _see(f"see_{n}", what.x, what.y, what.z, 9.0, 4.0),
                "control 1",
            ]
    if wait_back and first is not None:
        # Type 15 pickups come back about 6 minutes after being collected (probe).
        out += [
            f"hold back_{first.kind} {first.x + 15:.1f} {first.y:.1f} ground 1",
            "wait 370000",
            f"pickups back_{first.kind} 30",
            _see(f"see_back_{first.kind}", first.x, first.y, first.z),
        ]
    out.append("stats collect_end")
    return out


def ride_top(ride, datum: float, lift: float):
    """The built road and walk top at a point, game z (NaN where there is none)."""
    if ride is None:
        return None
    sampler = ride[1]

    def top(x: float, y: float) -> float:
        t = float(sampler.top(np.array([x]), np.array([y]))[0])
        return t - datum - lift if np.isfinite(t) else math.nan

    return top
