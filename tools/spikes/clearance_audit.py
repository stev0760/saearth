"""Parked vehicles, restart points and teleport places against the drawn solid things of
a built map, offline from its stored build state (owner's play test of Cork, reports
175, 180, 181).

    python tools/dev.py py tools/spikes/clearance_audit.py <library> <map id> <scratch>

The map's stored world (``<library>/maps/<id>/build/stages/world``, what the next build
would take from the store) is loaded as it is, whatever code stored it, and the build's
stages from the shops on (``pipeline._finish``: shops, safe houses, pickups, the script,
restart points, places, findings) run on it with the code checked out now, into the
scratch folder (it must not exist). Those stages end with the clearance check
(``saearth.build.glue.clearglue``): every parked-car generator of the script (hidden
pickup vehicles included), every hospital and police restart point and every teleport
place with height ``ground`` against the build's footprints, garages, Pay 'n' Spray
sets, stairs, walls and pier decks (``saearth.generate.clearance``). The tool prints
that check's ``clearance.json``: the counts per kind of spot and of solid, every clash
left, and what the build moved or dropped to keep clear.

``--before`` runs the same stages without the rules that keep the spots clear (no
vehicle dropped, no place moved, restart points as stepped out of their door, a bay's
place in the middle of its door, as up to 0.8.0), so the check shows what a build made
before them.

Stages before the cut (the parking plan among them) are not run again: a change to
them shows only after a full build. Writes nothing into the library (the scratch folder
holds the map folder the tail of the build writes). Needs ``SAEARTH_SA_INSTALL``.
Copy the library first if it is not yours (the build's tail reads it).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def _before() -> None:
    """Switch off the rules that keep the spots clear (``--before``)."""
    from saearth.build.glue import clearglue, services

    def keep_all_cars(gens, labels, index, sizes):  # type: ignore[no-untyped-def]
        return list(gens), list(labels), []

    def keep_all_places(lines, index, skip=()):  # type: ignore[no-untyped-def]
        return list(lines), []

    plan = services.restart_plan

    def restarts_as_stepped_out(*args, solids=None):  # type: ignore[no-untyped-def]
        return plan(*args, solids=None)

    def bay_place_in_door(doors, garages):  # type: ignore[no-untyped-def]
        lines = [ln for ln in shop_places(doors, ()) if ln]
        for k, g in enumerate(garages):
            x = (g.corner[0] + g.front[0]) / 2
            y = (g.corner[1] + g.front[1]) / 2
            lines.append(f"{g.service}_{k} {x:.1f} {y:.1f} ground")
        return lines

    shop_places = services.shop_places
    clearglue.keep_cars_clear = keep_all_cars
    clearglue.keep_places_clear = keep_all_places
    services.restart_plan = restarts_as_stepped_out
    services.shop_places = bay_place_in_door


def run_tail(library_root: Path, map_id: str, out: Path, before: bool = False) -> dict:
    from saearth.build import pipeline, runner
    from saearth.build import stages as gstages
    from saearth.build.glue import services
    from saearth.build.log import BuildLog, logging_to
    from saearth.build.pipeline import BuildInputs
    from saearth.build.progress import Progress
    from saearth.edits import EditLog
    from saearth.library import Library
    from saearth.scm.settings import ScriptSettings

    if before:
        _before()
    install = Path(os.environ["SAEARTH_SA_INSTALL"])
    library = Library(library_root)
    entry = library.open_map(map_id)
    opts = runner.options_for(entry).normalised()
    edits = EditLog(entry.edits_path).effective()
    inputs = BuildInputs(entry.recipe, library.root, install, entry, edits)
    store = runner.stage_store(library, entry, install)
    restored = store.load(gstages.WORLD, out)
    services.PICK_BUILDINGS.clear()
    services.PICK_BUILDINGS.update(restored.extra.get("pick_buildings") or {})
    script_settings = ScriptSettings.from_recipe(inputs.recipe.settings)
    start_money = script_settings.start_money if opts.start_money is None else opts.start_money
    log = BuildLog()
    known = set(pipeline._STATE)
    state = {k: v for k, v in restored.state.items() if k in known}
    # The state holds the folders the stored build wrote into (its own output folder):
    # point them at the scratch folder, never at the library's.
    first = Path(state["models"]).parent
    for k, v in list(state.items()):
        if isinstance(v, Path):
            try:
                state[k] = out / Path(v).relative_to(first)
            except ValueError as exc:
                raise SystemExit(f"state {k} = {v} is outside the stored output folder") from exc
    with logging_to(log):
        pipeline._finish(
            opts,
            inputs,
            out,
            log=log,
            progress=Progress(None, None),
            source=f"clearance audit {map_id}",
            script_settings=script_settings,
            start_money=start_money,
            head_layers=None,
            **state,
        )
    from saearth.build.glue.clearglue import REPORT_FILE

    return json.loads((out / REPORT_FILE).read_text(encoding="ascii"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("library", type=Path)
    ap.add_argument("map_id")
    ap.add_argument("scratch", type=Path, help="a folder that does not exist yet")
    ap.add_argument("--json", action="store_true", help="print the whole report as JSON")
    ap.add_argument(
        "--before", action="store_true", help="without the rules that keep the spots clear"
    )
    args = ap.parse_args()
    if args.scratch.exists():
        print(f"{args.scratch} exists; give a new folder", file=sys.stderr)
        return 2
    report = run_tail(args.library, args.map_id, args.scratch, args.before)
    if args.json:
        print(json.dumps(report, indent=1))
        return 0
    print(f"{args.map_id}: solids {report['solids']}")
    for kind, row in report["checked"].items():
        clashes = {k: v for k, v in row.items() if k != "checked"}
        print(f"  {kind}: {row['checked']} checked, {sum(clashes.values())} clash {clashes}")
    for c in report["clashes"]:
        how = "inside" if c["inside"] else "against"
        print(
            f"  clash {c['spot']} {c['id']} ({c['x']}, {c['y']}) {how} {c['solid']} {c['solid_id']}"
        )
    for kind, lines in report["changed"].items():
        for line in lines:
            print(f"  changed {kind}: {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
