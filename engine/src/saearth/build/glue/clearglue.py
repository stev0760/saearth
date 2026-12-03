"""Drawn solid things and the spots that keep clear of them, for the build (glue).

The rules are in ``saearth.generate.clearance``; this file gathers the build's drawn
solids (footprints, garages, the stock Pay 'n' Spray sets, stairs, walls, pier decks)
into one index, keeps the parked vehicles and the teleport places clear of them, and
writes the audit of the finished map (``clearance.json`` and the findings).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from saearth.generate import clearance as cl

REPORT_FILE = "clearance.json"
PLACE_REACH_M = 30.0
"""Own choice: how far a teleport place may move to stand clear of drawn solids."""


def solid_index(
    built: Sequence[Any] | None,
    *,
    skipped: Iterable[str] = (),
    spray_placed: Sequence[Any] = (),
    garage_pre: Mapping[str, Any] | None = None,
    bay_garages: Sequence[Any] = (),
    scape: Any = None,
    kit_plan: Any = None,
    pier_plan: Any = None,
    ground: Callable[[Any, Any], Any] | None = None,
) -> cl.SolidIndex:
    """Every drawn solid thing of the build:

    - ``built``: the footprints the build keeps; a footprint drawn as something else (a
      stock Pay 'n' Spray set, a safe house's garage, ``garage_pre``) or not drawn
      (``skipped``, the building meshes' list) is left out as a building;
    - ``garage_pre``: the garages drawn as drive-in shells (safe houses' garages and the
      service bays built onto a business), ``bay_garages``: the service bays built
      round a garage box in front of a business (``garagepads.bay_shell``);
    - ``spray_placed``: the stock Pay 'n' Spray sets (their footprints);
    - ``scape``: the streetscape's stairs and handrails, standing more than
      ``clearance.STAIR_MIN_HEIGHT_M`` over ``ground`` (vectorised, real metres);
    - ``kit_plan``: the kit's fences and walls; ``pier_plan``: pier decks."""
    from saearth.generate.buildings import roof_only
    from saearth.generate.garagepads import bay_shell

    pre = garage_pre or {}
    left = {str(g.building) for g in spray_placed if g.building}
    left |= {str(f.footprint) for f in pre.values() if f.footprint and f.shell}
    solids = cl.building_solids(built or (), left_out=left | set(skipped), roof_only=roof_only)
    for key, f in sorted(pre.items()):
        if len(f.shell or ()) == 4:
            solids.append(cl.garage_solid("garage", str(f.footprint or key), f.shell))
    for g in bay_garages:
        solids.append(cl.garage_solid("garage", f"bay:{g.pick_id}", bay_shell(g)))
    for g in spray_placed:
        solids.append(cl.garage_solid("spray", str(g.pick_id), g.footprint))
    if kit_plan is not None:
        solids += cl.wall_solids(kit_plan.runs)
    if pier_plan is not None:
        solids += cl.pier_solids(pier_plan.rects)
    tris = []
    if scape is not None:
        tris.append(cl.stair_triangles(scape.structures, ground))
    return cl.SolidIndex(solids, tris)


# --- parked vehicles -------------------------------------------------------------------


def vehicle_sizes(install: str | Path | None, model_ids: Iterable[int]) -> dict[int, Any]:
    """Model id -> ``vehicles.VehicleSize`` read from the user's own files (a model
    whose size cannot be read is left out: it is taken as ``RANDOM_CAR_SIZE``)."""
    from saearth.generate.vehicles import read_vehicle_ids, read_vehicle_sizes

    wanted = sorted({int(m) for m in model_ids if int(m) >= 0})
    if install is None or not wanted:
        return {}
    ide = Path(install) / "data" / "vehicles.ide"
    if not ide.is_file():
        return {}
    ids = read_vehicle_ids(ide)
    names = {ids[m] for m in wanted if m in ids}
    sizes = read_vehicle_sizes(Path(install), names)
    return {m: sizes[ids[m]] for m in wanted if m in ids and ids[m] in sizes}


def car_spot(gen: Any, label: str, sizes: Mapping[int, Any]) -> cl.Spot:
    """A script car generator (``scm.minimal.CarGenerator``: the game's angle, nose
    on +Y) as a vehicle spot with its model's plan box."""
    from saearth.generate.vehicles import RANDOM_CAR_SIZE

    size = sizes.get(int(gen.model_id), RANDOM_CAR_SIZE)
    return cl.Spot(
        cl.VEHICLE,
        label,
        float(gen.x),
        float(gen.y),
        float(gen.heading_deg) + 90.0,
        float(size.half_length),
        float(size.half_width),
        f"model {gen.model_id}",
    )


def keep_cars_clear(
    gens: Sequence[Any], labels: Sequence[str], index: cl.SolidIndex, sizes: Mapping[int, Any]
) -> tuple[list[Any], list[str], list[cl.Clash]]:
    """(kept generators, their labels, the clashes of the dropped ones): a parked
    vehicle inside or against a drawn solid is not spawned (the player could not drive
    it out: owner's play test of Cork, reports 180 and 181)."""
    kept, kept_labels, dropped = [], [], []
    for g, label in zip(gens, labels, strict=True):
        clash = cl.check(car_spot(g, label, sizes), index)
        if clash is None:
            kept.append(g)
            kept_labels.append(label)
        else:
            dropped.append(clash)
    return kept, kept_labels, dropped


# --- teleport places --------------------------------------------------------------------


def _ground_line(line: str) -> list[str] | None:
    parts = line.split()
    if len(parts) < 4 or parts[0].startswith("#") or not parts[3].startswith("ground"):
        return None
    try:
        float(parts[1])
        float(parts[2])
    except ValueError:
        return None
    return parts


def place_spots(lines: Iterable[str], skip: Iterable[str] = ()) -> list[cl.Spot]:
    """The places with height ``ground`` (the plugin looks down for it) as point spots;
    places named in ``skip`` are left out."""
    left_out = set(skip)
    out = []
    for line in lines:
        parts = _ground_line(line)
        if parts is None or parts[0] in left_out:
            continue
        out.append(cl.Spot(cl.PLACE, parts[0], float(parts[1]), float(parts[2])))
    return out


def keep_places_clear(
    lines: Sequence[str], index: cl.SolidIndex, skip: Iterable[str] = ()
) -> tuple[list[str], list[str]]:
    """(lines, notes): every place with height ``ground`` that stands inside or within
    ``clearance.POINT_CLEAR_M`` of a drawn solid moves to the nearest clear point
    within ``PLACE_REACH_M``; a place inside a garage moves to the garage's apron first.
    Places named in ``skip`` (the owner's pinned places) stay where they are."""
    left_out = set(skip)
    kinds = cl.SOLIDS_FOR[cl.PLACE]
    margin = cl.margin_for(cl.PLACE)
    out, notes = [], []
    for line in lines:
        parts = _ground_line(line)
        if parts is None or parts[0] in left_out:
            out.append(line)
            continue
        x, y = float(parts[1]), float(parts[2])
        hit = index.first_hit([x], [y], margin, kinds)
        if hit is None:
            out.append(line)
            continue
        sx, sy, toward = x, y, None
        ap = cl.apron(hit)
        if ap is not None and hit.kind in ("garage", "spray"):
            sx, sy, toward = ap[0], ap[1], (ap[2], ap[3])
        spot = cl.clear_spot(index, sx, sy, cl.PLACE, reach_m=PLACE_REACH_M, toward=toward)
        if spot is None:
            notes.append(
                f"place {parts[0]} at ({x:.1f}, {y:.1f}) by {hit.kind} {hit.id}: no clear "
                f"ground within {PLACE_REACH_M:.0f} m, left where it is"
            )
            out.append(line)
            continue
        parts[1], parts[2] = f"{spot[0]:.1f}", f"{spot[1]:.1f}"
        notes.append(
            f"place {parts[0]} moved from ({x:.1f}, {y:.1f}) by {hit.kind} {hit.id} "
            f"to ({spot[0]:.1f}, {spot[1]:.1f})"
        )
        out.append(" ".join(parts))
    return out, notes


# --- restart points ---------------------------------------------------------------------


def restart_spots(plan: Any) -> list[cl.Spot]:
    """The hospital and police restart points (not the player start) as point spots."""
    if plan is None:
        return []
    out = []
    for kind, sites in (("hospital", plan.hospitals), ("police", plan.police)):
        for k, s in enumerate(sites):
            if s.how != "start":
                out.append(cl.Spot(cl.RESTART, f"{kind}_{k}", s.x, s.y, what=s.pick_id))
    return out


# --- the audit of the finished map ------------------------------------------------------


def write_report(
    out: Path,
    index: cl.SolidIndex,
    spots: Sequence[cl.Spot],
    clashes: Sequence[cl.Clash],
    changed: Mapping[str, Sequence[str]],
) -> str:
    """Write ``clearance.json`` (the rules, the solids, the spots checked and every
    clash left, and what the build changed to keep clear) and return the log note."""
    tally = cl.tally(spots, clashes)
    data = {
        "rules": {
            "vehicle_clear_m": cl.VEHICLE_CLEAR_M,
            "restart_clear_m": cl.RESTART_CLEAR_M,
            "point_clear_m": cl.POINT_CLEAR_M,
            "stair_min_height_m": cl.STAIR_MIN_HEIGHT_M,
            "apron_m": cl.APRON_M,
            "solids_for": {k: sorted(v) for k, v in cl.SOLIDS_FOR.items()},
        },
        "solids": index.counts(),
        "checked": tally,
        "clashes": [
            {
                "spot": c.spot.kind,
                "id": c.spot.id,
                "what": c.spot.what,
                "x": round(c.spot.x, 2),
                "y": round(c.spot.y, 2),
                "solid": c.solid_kind,
                "solid_id": c.solid_id,
                "inside": c.inside,
            }
            for c in clashes
        ],
        "changed": {k: list(v) for k, v in sorted(changed.items())},
    }
    (out / REPORT_FILE).write_text(
        json.dumps(data, indent=1, ensure_ascii=True) + "\n", encoding="ascii", newline="\n"
    )
    left = ", ".join(
        f"{kind} {sum(v for k, v in row.items() if k != 'checked')} of {row['checked']}"
        for kind, row in tally.items()
    )
    moved = ", ".join(f"{len(v)} {k}" for k, v in sorted(changed.items()) if v) or "nothing"
    return (
        f"clearance: spots inside or against a drawn solid: {left or 'none checked'} "
        f"(solids {index.counts()}); changed to keep clear: {moved}"
    )


def findings(clashes: Sequence[cl.Clash]) -> list[Any]:
    """One finding per clash left in the finished map."""
    from saearth.generate.analysis import make

    what = {
        cl.VEHICLE: "A parked vehicle",
        cl.RESTART: "A respawn point",
        cl.PLACE: "A teleport place",
    }
    out = []
    for c in clashes:
        how = "inside" if c.inside else "against"
        out.append(
            make(
                "spot_in_solid",
                "medium",
                (c.spot.x, c.spot.y),
                (f"{c.spot.kind}:{c.spot.id}", c.solid_id),
                f"{what.get(c.spot.kind, c.spot.kind)} ({c.spot.id}) stands {how} a "
                f"{c.solid_kind} ({c.solid_id}): the player could be stuck there.",
                (),
                {"spot": c.spot.kind, "solid": c.solid_kind, "inside": c.inside},
            )
        )
    return out


def terrain_ground(grid: Any, spacing: float, origin: tuple[float, float], half: float):  # type: ignore[no-untyped-def]
    """A vectorised ground sampler on a height grid, clipped to the core."""
    from saearth.build.terrain import terrain_height

    def ground(x: Any, y: Any) -> Any:
        xs = np.clip(np.asarray(x, dtype=np.float64), -half, half)
        ys = np.clip(np.asarray(y, dtype=np.float64), -half, half)
        return terrain_height(grid, spacing, origin, xs, ys)

    return ground
