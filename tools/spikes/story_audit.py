"""Offline campaign audit on an existing development library, without saving stories.

    SAEARTH_LIBRARY=<library> python tools/dev.py py tools/spikes/story_audit.py \\
        lock-haven-pa [more map ids] [--sizes short,medium,long]

For each map (it needs cached story places, blockers, zones and a generated story) and
each story size (default: the size of the map's cached story), generates the story in
memory with the kept story number, validates and compiles every generated mission,
checks the Ballas finale, then compiles the story as a build does
(``build.glue.sidejobs.story_entries``: the map's own hand edits replayed, missions left
out at build time passing their waits on), once with every shop and once with no shop
door at all (every errand left out), and checks on the compiled script that a player
who plays only the main route can recruit before the finale
(``sidejobs.recruiting_route``). Also compiles the paid board jobs. Writes nothing to the
library but may read it; the default library is ``local/library``. It does not place
the map, simulate the game or prove a route can be driven.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

from saearth.api import EngineContext, storygen
from saearth.build.glue import sidejobs
from saearth.config import Config
from saearth.generate import story as gs
from saearth.generate import work
from saearth.scm import storymissions as sm

DOORS = (("shops", None), ("no shop doors", []))
"""(label, shop doors): every shop as the story expects it, and none at all."""


def audit(ctx: EngineContext, name: str, sizes: list[str] | None) -> list[str]:
    """Problems found on one map (empty: none); prints one line per size."""
    entry = ctx.library.open_map(name)
    for layer in ("story_places", "story_blockers", "zones", "story_missions"):
        if not (entry.model_dir / f"{layer}.json").is_file():
            raise ValueError(f"{name} needs cached {layer}")
    previous = json.loads((entry.model_dir / "story_missions.json").read_text(encoding="utf8"))
    notes: list[str] = []
    inputs, edits, boxes, _, _ = storygen._inputs(
        ctx, entry, None, storygen.story_number(entry), notes
    )
    hand = sm.effective_missions({}, edits)
    half = storygen._half(entry)
    zone_plan = type("ZonePlan", (), {"zones": boxes})()
    problems: list[str] = []
    for size in sizes or [str(previous["size"])]:
        where = f"{name} {size}"
        result = gs.generate_story(inputs, size, [d["number"] for d in hand.values()])
        docs = result.missions
        numbers = {k: int(d["number"]) for k, d in {**docs, **hand}.items()}
        zone_at = sm.zone_finder(boxes)
        refs = storygen._refs(entry, set(numbers))
        for mid, doc in docs.items():
            found = sm.validate_mission(doc, half=half, check_refs=True, **refs)
            compiled = sm.compile_mission(doc, numbers=numbers, zone_at=zone_at)
            if found or compiled.problems:
                problems.append(f"{where}: {mid} does not compile: {found} {compiled.problems}")
        order = [c["id"] for c in result.chain]
        end, required = gs.required_route(docs, order)
        if end is None or docs[end]["template"] != "finale":
            problems.append(f"{where}: the generated story has no finale")
            continue
        finale = docs[end]
        if sum(docs[k]["reward"].get("respect", 0) for k in required) < gs.RECRUITING_OPENS_AT:
            problems.append(f"{where}: the generated main route gives too little respect")
        for ob in finale["objectives"]:
            if ob["type"] == "take_over_zone" and ob["gang"] != "ballas":
                problems.append(f"{where}: the finale takes a zone from {ob['gang']}")
            for key in ("enemies", "attackers"):
                if key in ob and ob[key]["model"] not in (102, 103, 104):
                    problems.append(f"{where}: finale {key} are not Ballas")
        kinds = ",".join(o["type"] for o in finale["objectives"])
        # The compiled script, as the build makes it.
        base = {k: {f: v for f, v in d.items() if f != "id"} for k, d in docs.items()}
        templates = {
            k: str(d.get("template")) for k, d in sm.effective_missions(base, edits).items()
        }
        compiled_says = []
        for label, doors in DOORS:
            story = sidejobs.story_context(entry, zone_plan, inputs.start, edits, doors)
            story.base, story.chain = base, list(result.chain)
            entries, build_notes, _ = sidejobs.story_entries(edits, None, half, story)
            route = sidejobs.recruiting_route(entries, templates, order)
            ours = [e for e in entries if e.id in base]
            if not route.opens:
                problems.append(f"{where} ({label}): no recruiting before the finale")
            if route.end is None or templates.get(route.end) != "finale":
                problems.append(f"{where} ({label}): the compiled story has no finale")
            moved = [n for n in build_notes if "recruiting" in n]
            compiled_says.append(
                f"{label}: {len(ours)}/{len(base)} compiled, {len(route.required)} required, "
                f"respect {route.respect}" + (f", {moved[0]}" if moved else "")
            )
        board = work.work_variants(replace(inputs, shops=(), city=None, number=0))
        jobs = work.numbered(board.jobs, set(numbers.values()))
        if not jobs:
            problems.append(f"{where}: no board jobs")
        for job in jobs:
            entry_ = sm.compile_mission(job, repeatable=True).entry
            if not entry_ or entry_.progress or entry_.respect or job["reward"]["money"] <= 0:
                problems.append(f"{where}: board job {job['id']} is not a paid repeatable job")
        cash = sum(docs[k]["reward"]["money"] for k in [*required, end])
        drops = sum(o.get("pay", 0) for k in [*required, end] for o in docs[k]["objectives"])
        print(
            where, len(required) + 1, "required of", len(docs), kinds, len(jobs),
            "jobs, cash", cash, "+", drops, "|", " | ".join(compiled_says), *notes, flush=True,
        )  # fmt: skip
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("maps", nargs="+")
    parser.add_argument("--sizes", default="", help="comma-separated, e.g. short,medium,long")
    args = parser.parse_args(argv)
    sizes = [s for s in args.sizes.split(",") if s] or None
    for s in sizes or ():
        if s not in gs.SIZES:
            parser.error(f"--sizes: one of {', '.join(gs.SIZES)}")
    library = Path(os.environ.get("SAEARTH_LIBRARY") or "local/library").resolve()
    context = EngineContext(Config(library, None, None))
    problems: list[Any] = []
    for map_id in args.maps:
        problems += audit(context, map_id, sizes)
    for p in problems:
        print("PROBLEM:", p, flush=True)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
