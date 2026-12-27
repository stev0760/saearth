"""Zones and place names, parked vehicles and the airfield surface for realterrain.py.

Used behind ``--zones``, ``--parked`` and ``--airfield`` (``--parked`` implies
``--airfield``). The decisions are made by the engine (``saearth.generate.zones``,
``parking``, ``airfield``); this file joins them to the spike's folder, gta.dat and
shot list, following the integration notes in docs/research/zones-and-names.md and
docs/research/parked-vehicles.md.

Shot names never carry map text (rule 10): zones are named by kind, parked-vehicle
places by rule.

Throwaway spike code like the rest of ``tools/spikes``.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from saearth.build import cached
from saearth.generate import airfield as gair
from saearth.generate import parking as gpark
from saearth.generate import props as gprops
from saearth.generate import zones as gz
from saearth.generate.vehicles import (
    VEHICLE_KINDS,
    check_vehicle_table,
    read_vehicle_ids,
    read_vehicle_sizes,
)
from saearth.model import coords
from saearth.scm.minimal import CarGenerator
from saearth.writers.gxt import write_fxt
from saearth.writers.ipl import IplCar, car_angle_from_heading, write_ipl
from saearth.writers.zon import LEVEL_LOS_SANTOS, info_lines, map_lines, write_zon

FXT_PATH = "text/saearth_zones.fxt"
PARKED_IPL = "parked.ipl"


# --------------------------------------------------------------------------------------
# Zones
# --------------------------------------------------------------------------------------


def build_zone_plan(frame, extent, library, prop_features, water_bodies):
    """The zone plan, with the named-area minimum chosen by the box budget."""
    raw = cached.place_data(Path(library) / "cache", frame, extent).raw
    places = gz.build_place_features(raw, frame, extent)
    land = gz.land_areas_from_props(prop_features) if prop_features is not None else ()
    water = gz.water_areas_from_build(water_bodies) if water_bodies is not None else ()
    plan, tries = gz.choose_min_named_cells(places, land, water)
    chosen = next(t for t in tries if t.boxes == len(plan.zones) and t.cell_m == plan.cell_m)
    default = next(t for t in tries if t.min_named_cells == gz.MIN_NAMED_CELLS)
    gained = sorted(set(chosen.names) - set(default.names))
    lost = sorted(set(default.names) - set(chosen.names))
    sweep = "; ".join(
        f"min {t.min_named_cells}: {t.boxes} boxes on {t.cell_m:g} m, {len(t.names)} names"
        for t in tries
    )
    note = (
        f"zones: {len(plan.zones)} boxes of {gz.MAX_ZONES} ({gz.MAX_ZONES - len(plan.zones)} "
        f"spare) on a {plan.cell_m:g} m grid, {len(plan.districts)} districts "
        f"({plan.stats['mapped']} mapped, {plan.stats['invented']} invented), whole map "
        f"'{plan.map_name}'; named-area minimum {chosen.min_named_cells} cells "
        f"(default {gz.MIN_NAMED_CELLS}): gained {gained or 'none'}, lost {lost or 'none'}; "
        f"sweep {sweep}; {len(plan.dropped)} features dropped"
        + (f"; {'; '.join(plan.notes)}" if plan.notes else "")
    )
    return plan, note


def write_zone_files(plan, out: Path, notes=None) -> list[str]:  # type: ignore[no-untyped-def]
    """info.zon, map.zon and the FXT name file, all from the one plan. map.zon: the main
    town's map zones at the Los Santos level (city police), then one over the whole core
    at the countryside level (the ranger and the sheriff; ``generate.policezones``).
    Returns the paths written, relative to ``out``; the police note goes to ``notes``."""
    from saearth.generate.policezones import town_boxes
    from saearth.writers.zon import LEVEL_COUNTRYSIDE, ZONE_MAP, ZoneLine

    write_zon(out / "data" / "info.zon", info_lines(plan.zones))
    boxes, police_note = town_boxes(plan.zones)
    town = [
        ZoneLine(
            f"SAEPD{k:02d}",
            ZONE_MAP,
            b.x1,
            b.y1,
            -500,
            b.x2,
            b.y2,
            2000,
            LEVEL_LOS_SANTOS,
            "UNUSED",
        )
        for k, b in enumerate(boxes)
    ]
    write_zon(out / "data" / "map.zon", town + map_lines(level=LEVEL_COUNTRYSIDE))
    if notes is not None:
        notes.append(police_note)
    (out / FXT_PATH).parent.mkdir(parents=True, exist_ok=True)
    write_fxt(out / FXT_PATH, plan.text_entries(), header="sa-earth zone names")
    return ["data/info.zon", "data/map.zon", FXT_PATH]


def zone_shots(plan, ground) -> list[str]:
    """Teleports into the largest box of each kind (and of the town's own district),
    the HUD on so the area name can show, then one point outside every box (the
    whole-map name) and a scan of every 100 m of the core for the names the game
    reports."""
    lines = ["hud 1"]
    by_kind: dict[str, object] = {}
    for z in plan.zones:
        area = (z.x2 - z.x1) * (z.y2 - z.y1)
        if not (-2900 < (z.x1 + z.x2) / 2 < 2900 and -2900 < (z.y1 + z.y2) / 2 < 2900):
            continue
        best = by_kind.get(z.kind)
        if best is None or area > (best.x2 - best.x1) * (best.y2 - best.y1):
            by_kind[z.kind] = z
    for kind in sorted(by_kind):
        z = by_kind[kind]
        x, y = (z.x1 + z.x2) / 2 + 0.37, (z.y1 + z.y2) / 2 + 0.37
        if kind == "water":
            lines.append(f"hold zone_{kind} {x:.1f} {y:.1f} {ground(x, y) + 3:.1f} 5 freeze")
        else:
            lines.append(f"hold zone_{kind} {x:.1f} {y:.1f} ground 5")
    lines.append("hold zone_outside 3040.0 0.4 300 5 freeze")
    lines.append("zonescan 100")
    lines.append("hud 0")
    return lines


# --------------------------------------------------------------------------------------
# Airfield
# --------------------------------------------------------------------------------------


def fetch_vehicle_sites(frame, extent, library):
    raw = cached.site_data(Path(library) / "cache", frame, extent).raw
    return gpark.build_vehicle_sites(raw, frame, extent)


def slipway_ids(sites) -> frozenset[str]:
    """Feature IDs of the mapped slipways (``leisure=slipway`` lines and areas), which
    the water carve matches to road edges."""
    if sites is None:
        return frozenset()
    return frozenset(
        [ln.id for ln in sites.lines_of("slipway")] + [a.id for a in sites.areas_of("slipway")]
    )


def slipway_note(carve) -> str:
    """The slipways graded into the water (``carve``: the water cover, which leaves out
    those whose water is not drawn, or the carve) and those left as roads."""
    ramps = "; ".join(
        f"{r.edge_id} lowered {r.lowered_m:.2f} m, {r.grade:.0%} above the water, "
        f"{r.wet_m:.1f} m under it, end {r.under_m:.2f} m deep"
        for r in carve.slipways
    )
    left = "; ".join(carve.slipway_notes)
    return (
        f"slipways graded into the water: {len(carve.slipways)}"
        + (f" ({ramps})" if ramps else "")
        + (f"; {left}" if left else "")
    )


def airfield_note(grade: gair.AirfieldGrade, meshes) -> str:
    steps = ", ".join(f"{a}->{b} {d:.2f} m" for a, b, d in grade.joints[:8])
    runways = [s for s in grade.strips if s.kind == "runway"]
    rw = ", ".join(
        f"{s.id} {'paved' if s.paved else 'grass'} {s.s[-1]:.0f} m x {s.width_m:g} m "
        f"rise {s.z[-1] - s.z[0]:+.2f} m"
        for s in runways
    )
    return (
        f"airfield: {len(grade.strips)} strips ({rw}), {len(grade.areas)} areas "
        f"(levels {', '.join(f'{a.kind} {a.source}' for a in grade.areas)}); "
        f"{grade.changed_nodes} grid nodes moved by up to +{grade.max_raise_m:.2f} / "
        f"-{grade.max_cut_m:.2f} m; joint steps before pinning: {steps or 'none'}; "
        f"mesh {meshes.triangles if meshes else 0} triangles"
        + (f", skipped {meshes.skipped}" if meshes and meshes.skipped else "")
        + (f"; {'; '.join(grade.notes)}" if grade.notes else "")
    )


def airfield_shots(grade: gair.AirfieldGrade, ground) -> list[str]:
    """Along the longest paved runway at eye height, from above the apron, and the
    player standing and in a car on the runway."""
    lines: list[str] = []
    runways = sorted(
        (s for s in grade.strips if s.kind == "runway"), key=lambda s: (-s.s[-1], s.id)
    )
    if runways:
        r = runways[0]
        a, b = r.xy[0], r.xy[-1]
        d = (b - a) / max(float(np.hypot(*(b - a))), 1e-6)
        e = a + d * 40
        lines.append(
            f"runway_along {e[0]:.1f} {e[1]:.1f} {ground(e[0], e[1]) + 1.8:.1f} "
            f"{b[0]:.1f} {b[1]:.1f} {ground(b[0], b[1]) + 1.0:.1f}"
        )
        m = r.xy[len(r.xy) // 2]
        side = np.array([-d[1], d[0]]) * 60
        lines.append(
            f"runway_side {m[0] + side[0]:.1f} {m[1] + side[1]:.1f} "
            f"{ground(m[0], m[1]) + 8:.1f} {m[0]:.1f} {m[1]:.1f} {ground(m[0], m[1]):.1f}"
        )
        lines.append(f"probe runway_mid {m[0]:.1f} {m[1]:.1f} {ground(m[0], m[1]) + 3:.1f}")
        lines.append(f"hold runway_car {m[0]:.1f} {m[1]:.1f} ground 1")
        lines.append("vehicle 400")
        lines.append(f"hold runway_car_held {m[0]:.1f} {m[1]:.1f} ground 3")
        lines.append("leave")
    for al in grade.areas:
        if al.kind != "apron":
            continue
        allp = np.concatenate(al.rings)
        cx, cy = (float(v) for v in allp.mean(axis=0))
        lines.append(
            f"apron_above {cx - 80:.1f} {cy - 80:.1f} {ground(cx, cy) + 35:.1f} "
            f"{cx:.1f} {cy:.1f} {ground(cx, cy):.1f}"
        )
    return lines


# --------------------------------------------------------------------------------------
# Car parks
# --------------------------------------------------------------------------------------


def grade_car_parks(
    frame, extent, library, graded, road_graph, air_surface, spacing, origin, keep, buildings
):
    """(the road grade result with the mapped car parks graded into the ground, the
    ``carparks.CarParkGrade``, a note): ``generate.carparks``, docs/spikes/102. The
    airfield's strips and aprons and the nodes in ``keep`` keep their ground; the fit
    keeps off ``buildings`` (outlines). A map whose land use is not downloaded is left
    as it is."""
    from saearth.generate import carparks as gcp

    try:
        raw = cached.prop_data(Path(library) / "cache", frame, extent).raw
    except Exception as exc:  # no land use data: no car parks to grade
        return graded, None, f"car parks: not graded, no land use data ({type(exc).__name__})"
    lots = gcp.lots_of(gprops.build_prop_features(raw, frame, extent).areas_of("parking"))
    keep = np.asarray(keep, dtype=bool) if keep is not None else None
    if air_surface is not None:
        air = gcp.nodes_near_lines(
            graded.heights.shape,
            spacing,
            origin,
            gair.keep_out_lines(air_surface),
            gair.SHOULDER_M + gair.BLEND_M,
        )
        keep = air if keep is None else keep | air
    result = gcp.grade_car_parks(
        graded.heights,
        spacing,
        origin,
        lots,
        road_graph,
        grade=graded,
        keep=keep,
        buildings=buildings,
    )
    return result.apply(graded), result, result.note()


# --------------------------------------------------------------------------------------
# Parked vehicles
# --------------------------------------------------------------------------------------


def build_parking(
    install,
    sites,
    prop_features,
    prop_plan,
    road_graph,
    building_set,
    water_bodies,
    extra_obstacles=(),
    right_hand=True,
    decks=(),
    depth=None,
    ground=None,
    road_meshes=None,
    bare_lots=(),
):
    """The parked-vehicle plan, with vehicle ids and sizes read from the install.
    ``extra_obstacles`` are more (x, y, radius) circles to keep clear (railway beds);
    ``right_hand``: the driving side, for cars parked at the kerb; ``decks``: the pier
    decks that are drawn, which moored boats lie beside; ``depth``: the built water's
    depth at points (``water.BuiltWater.depth``), which boats need under the hull.
    ``ground`` (the built ground's height at arrays of x, y) and ``road_meshes`` (the
    drawn roads and verges) let car park bays be refused where they are not level;
    ``bare_lots`` are car parks too steep to grade, which get no cars."""
    road_top = None
    if road_meshes is not None:
        from saearth.generate.streetscape import _road_samplers

        road_top = _road_samplers(road_meshes)[1].top
    ids = read_vehicle_ids(Path(install) / "data" / "vehicles.ide")
    problems = check_vehicle_table(ids)
    names = {m.name for ms in VEHICLE_KINDS.values() for m in ms if m.model_id >= 0}
    sizes = read_vehicle_sizes(Path(install), names)
    obstacles = []
    if prop_plan is not None:
        obstacles = [
            (p.x, p.y, gprops.CLEARANCE_M.get(p.category, 1.0)) for p in prop_plan.placements
        ]
    obstacles = [*obstacles, *extra_obstacles]
    plan = gpark.decide_parking(
        prop_features,
        sites,
        graph=road_graph,
        buildings=building_set.buildings if building_set is not None else (),
        water=water_bodies,
        obstacles=obstacles,
        available=ids,
        sizes=sizes,
        rules=gpark.ParkingRules(right_hand=right_hand),
        decks=decks,
        depth=depth,
        ground=ground,
        road_top=road_top,
        bare_lots=bare_lots,
    )
    note = (
        f"parked: {len(plan.generators)} generators, by rule {dict(plan.after)}, before "
        f"budget {dict(plan.before)}; models {dict(plan.by_model)}; peak "
        f"{plan.peak_within[0]} within {plan.peak_within[3]:g} m at "
        f"({plan.peak_within[1]:.0f}, {plan.peak_within[2]:.0f}); sizes read for "
        f"{len(sizes)} of {len(names)} models; table problems {problems or 'none'}; "
        f"rejected {dict(plan.rejected)}; {'; '.join(plan.notes)}"
    )
    return plan, note


def write_parked(plan, ground, water_level, maps: Path) -> tuple[str, list]:
    """One text IPL with the cars section. ``ground`` and ``water_level`` give game Z
    for arrays of x, y. Returns the file name and the written lines (with z)."""
    zs = gpark.generator_heights(plan.generators, ground, water_level)
    cars = [
        IplCar(
            g.x,
            g.y,
            float(z),
            car_angle_from_heading(g.heading),
            g.model_id,
            -1,
            -1,
            g.flags,
            g.alarm,
            g.door_lock,
            -1,
            -1,
        )
        for g, z in zip(plan.generators, zs, strict=True)
    ]
    write_ipl(cars, maps / PARKED_IPL)
    return PARKED_IPL, list(zip(plan.generators, zs, strict=True))


def script_generators(plan, ground, water_level) -> list:
    """The generators for main.scm (made again at every new game), z as for the IPL."""
    zs = gpark.generator_heights(plan.generators, ground, water_level)
    return [
        CarGenerator(
            g.x,
            g.y,
            float(z),
            math.degrees(car_angle_from_heading(g.heading)),
            g.model_id,
            force_spawn=bool(g.flags & 1),
            alarm=g.alarm,
            door_lock=g.door_lock,
        )
        for g, z in zip(plan.generators, zs, strict=True)
    ]


def water_level_fn(carve, spacing, datum):
    """Game-Z water level at points: the highest finite level among the four grid nodes
    round each point (a boat near the bank must not read land)."""
    levels = np.asarray(carve.levels_at_nodes, dtype=np.float64)
    rows, cols = levels.shape

    def level(x, y):
        fx = (np.asarray(x) + coords.CORE_HALF_M) / spacing
        fy = (np.asarray(y) + coords.CORE_HALF_M) / spacing
        c0 = np.clip(np.floor(fx).astype(int), 0, cols - 2)
        r0 = np.clip(np.floor(fy).astype(int), 0, rows - 2)
        quad = np.stack(
            [levels[r0, c0], levels[r0, c0 + 1], levels[r0 + 1, c0], levels[r0 + 1, c0 + 1]]
        )
        best = quad.max(axis=0)
        return np.where(np.isfinite(best), best - datum, np.nan)

    return level


PARKED_SHOT_RULES = ("airfield", "lot", "fire", "boats", "helipad", "police", "ambulance")


def parked_shots(plan, ground) -> list[str]:
    """For the apron, the biggest car park, a fire station, the slipway (and the
    helipad, police, ambulance when present): stand about 150 m away and wait (the game
    spawns ordinary parked cars 140 to 160 m from the player), log the vehicles there;
    then stand 45 m away and let every generator in range spawn as after a respawn,
    take a camera view from there (the player is moved under it) and log again."""
    lines = ["hud 0"]
    groups: dict[str, dict[str, list]] = {}
    for g in plan.generators:
        groups.setdefault(g.rule, {}).setdefault(g.source, []).append(g)
    for rule in PARKED_SHOT_RULES:
        if rule not in groups:
            continue
        source = max(sorted(groups[rule]), key=lambda s: len(groups[rule][s]))
        gens = groups[rule][source]
        cx = float(np.mean([g.x for g in gens]))
        cy = float(np.mean([g.y for g in gens]))
        # Stand 150 m to the south-west (or the side that stays in the core).
        ang = math.radians(225.0)
        sx, sy = cx + 150 * math.cos(ang), cy + 150 * math.sin(ang)
        if not (-2950 < sx < 2950 and -2950 < sy < 2950):
            sx, sy = cx - 150 * math.cos(ang), cy - 150 * math.sin(ang)
        name = f"parked_{rule}"
        lines.append(f"hold {name}_far {sx:.1f} {sy:.1f} ground 4")
        lines.append(f"cars {name}_far 60 {cx:.1f} {cy:.1f}")
        ex, ey = cx + (sx - cx) * 0.3, cy + (sy - cy) * 0.3
        gz_ = ground(cx, cy)
        # Then as after a start or respawn nearby: everything in range spawns at once.
        lines.append(f"hold {name}_close {ex:.1f} {ey:.1f} ground 1")
        lines.append("gens")
        lines.append("wait 3000")
        lines.append(
            f"{name} {ex:.1f} {ey:.1f} {ground(ex, ey) + 18:.1f} {cx:.1f} {cy:.1f} {gz_:.1f} 2000"
        )
        lines.append(f"cars {name}_near 60 {cx:.1f} {cy:.1f}")
    return lines


def parked_restart_shots(plan, ground) -> list[str]:
    """A second new game, then the apron (or the biggest group) again."""
    if not plan.generators:
        return []
    air = [g for g in plan.generators if g.rule == "airfield"] or list(plan.generators)
    cx = float(np.mean([g.x for g in air]))
    cy = float(np.mean([g.y for g in air]))
    return [
        "newgame",
        "gens",
        f"hold parked_after_restart {cx - 120:.1f} {cy - 120:.1f} ground 4",
        f"cars parked_after_restart 80 {cx:.1f} {cy:.1f}",
        f"parked_after_restart_view {cx - 40:.1f} {cy - 40:.1f} {ground(cx, cy) + 18:.1f} "
        f"{cx:.1f} {cy:.1f} {ground(cx, cy):.1f} 2000",
    ]


def extra_places(parking_plan, air_grade) -> list[str]:
    """Teleport places for the owner: the apron, the biggest car park, a fire station,
    the slipway and the helipad, by rule (never by map text), standing beside them."""
    lines: list[str] = []
    if air_grade is not None:
        for al in air_grade.areas:
            if al.kind == "apron":
                allp = np.concatenate(al.rings)
                cx, cy = (float(v) for v in allp.mean(axis=0))
                lines.append(f"apron {cx:.1f} {cy:.1f} ground")
                break
        runways = sorted(
            (s for s in air_grade.strips if s.kind == "runway" and s.paved),
            key=lambda s: (-s.s[-1], s.id),
        )
        if runways:
            r = runways[0]
            a, b = r.xy[0], r.xy[-1]
            heading = math.degrees(math.atan2(-(b[0] - a[0]), b[1] - a[1])) % 360.0
            e = a + (b - a) / max(float(np.hypot(*(b - a))), 1e-6) * 30
            lines.append(f"runway_end {e[0]:.1f} {e[1]:.1f} ground {heading:.0f}")
    if parking_plan is not None:
        names = {
            "lot": "car_park",
            "fire": "fire_station",
            "boats": "slipway",
            "helipad": "helipad",
            "police": "police",
            "ambulance": "ambulance",
        }
        groups: dict[str, dict[str, list]] = {}
        for g in parking_plan.generators:
            groups.setdefault(g.rule, {}).setdefault(g.source, []).append(g)
        for rule, name in names.items():
            if rule not in groups:
                continue
            source = max(sorted(groups[rule]), key=lambda s: len(groups[rule][s]))
            gens = groups[rule][source]
            cx = float(np.mean([g.x for g in gens]))
            cy = float(np.mean([g.y for g in gens]))
            if rule == "boats":
                # Stand on the bank, not on the water: 25 m toward the nearest generator's
                # nose opposite (boats face away from the slipway).
                h = math.radians(gens[0].heading)
                cx, cy = cx - 25 * math.cos(h), cy - 25 * math.sin(h)
            else:
                cx, cy = cx + 12.0, cy + 12.0
            lines.append(f"{name} {cx:.1f} {cy:.1f} ground")
    return lines
