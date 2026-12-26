"""Offline campaign audit on an existing development library, without saving stories."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

from saearth.api import EngineContext, storygen
from saearth.config import Config
from saearth.generate import story as gs
from saearth.generate import work
from saearth.scm import storymissions as sm


def audit(ctx: EngineContext, name: str) -> None:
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
    result = gs.generate_story(inputs, previous["size"], [d["number"] for d in hand.values()])
    docs = result.missions
    numbers = {k: int(d["number"]) for k, d in {**docs, **hand}.items()}
    zone_at = sm.zone_finder(boxes)
    refs = storygen._refs(entry, set(numbers))
    for mid, doc in docs.items():
        problems = sm.validate_mission(doc, half=storygen._half(entry), check_refs=True, **refs)
        compiled = sm.compile_mission(doc, numbers=numbers, zone_at=zone_at)
        if problems or compiled.problems:
            raise ValueError((name, mid, problems, compiled.problems))
    end = result.chain[-1]["id"]
    finale = docs[end]
    assert finale["template"] == "finale", name
    needed: set[str] = set()
    todo = list(finale["unlocks_after"])
    while todo:
        mid = todo.pop()
        if mid not in needed:
            needed.add(mid)
            todo.extend(docs[mid]["unlocks_after"])
    assert sum(docs[k]["reward"].get("respect", 0) for k in needed) >= 10, name
    for ob in finale["objectives"]:
        if ob["type"] == "take_over_zone":
            assert ob["gang"] == "ballas"
        for key in ("enemies", "attackers"):
            if key in ob:
                assert ob[key]["model"] in (102, 103, 104)
    kinds = ",".join(o["type"] for o in finale["objectives"])
    board = work.work_variants(replace(inputs, shops=(), city=None, number=0))
    jobs = work.numbered(board.jobs, set(numbers.values()))
    assert jobs, name
    for job in jobs:
        compiled = sm.compile_mission(job, repeatable=True)
        assert compiled.entry and not compiled.entry.progress and not compiled.entry.respect, name
        assert job["reward"]["money"] > 0
    cash = sum(docs[k]["reward"]["money"] for k in needed | {end})
    drops = sum(o.get("pay", 0) for k in needed | {end} for o in docs[k]["objectives"])
    print(
        name,
        len(needed) + 1,
        "required of",
        len(docs),
        kinds,
        len(jobs),
        "jobs, cash",
        cash,
        "+",
        drops,
        *notes,
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("maps", nargs="+")
    args = parser.parse_args()
    context = EngineContext(Config(Path("local/library").resolve(), None, None))
    for map_id in args.maps:
        audit(context, map_id)
