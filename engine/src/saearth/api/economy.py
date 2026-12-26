"""Money without cheats for a map: what it pays and where (docs/spikes/72).

``get_economy`` says, for the app and the assistant, what the map's money looks like:
the house prices the rules read, what the story pays, what each owned house and the
held districts pay per game day, the job board and its variants, and whether betting
is on. ``generate_work`` makes the job board's work variants (``saearth.generate.work``)
and keeps them in the model folder (``work_jobs.json``); the build compiles them.
Everything is switched on per map with the build switches (``side_jobs``: ``income``,
``work``, ``betting``).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from saearth.api.registry import EngineContext, EngineError, engine_function
from saearth.library import MapEntry

__all__ = ["WORK_FILE", "load_work", "work_path"]

WORK_FILE = "work_jobs.json"
WORK_FORMAT = 1


def work_path(entry: MapEntry) -> Path:
    return entry.model_dir / WORK_FILE


def load_work(entry: MapEntry) -> dict[str, Any] | None:
    """The kept work variants, or None."""
    path = work_path(entry)
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("format") == WORK_FORMAT else None


def _prices(entry: MapEntry) -> tuple[tuple[int, ...], str]:
    from saearth.build import runner
    from saearth.generate import economy

    built = economy.prices_from_file(runner.out_dir(entry) / "safehouses.json")
    if built:
        return built, "the last build's safe houses"
    return economy.rule_prices(), "the house rules (no build yet)"


def _switches(entry: MapEntry) -> set[str]:
    return {v for v in str(entry.recipe.settings.get("side_jobs", "")).split(",") if v}


def _compiled_missions(entry: MapEntry) -> tuple[set[str] | None, str]:
    """The story missions the build compiles, by id, and where that comes from in
    words: the up-to-date last build's index (``save-index``), else None (every
    mission document is counted, an estimate)."""
    from saearth.build import rebuildplan, runner

    estimate = (
        "An estimate from the mission documents: a build can leave a mission out (for "
        "example a shop errand whose shop has no usable door), and then the story pays less."
    )
    build = rebuildplan.save_id(runner.out_dir(entry))
    if not build or not runner.status(entry).get("current"):
        return None, estimate
    try:
        index = json.loads(
            (entry.path / "save-index" / f"{build}.json").read_text(encoding="utf-8")
        )
        missions = set(index["missions"])
    except (OSError, ValueError, KeyError, TypeError):
        return None, estimate
    return missions, "Counted from the last build, which is up to date: only the missions it made."


def _job_pay(job: dict[str, Any]) -> int:
    """What one finished run of a job pays: the reward plus its objectives' pay."""
    from saearth.scm.storymissions import objective_pay

    return int((job.get("reward") or {}).get("money", 0) or 0) + objective_pay(job)


@engine_function(read_only=True)
def get_economy(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """The map's money: the house prices the rules use (the last build's, else the
    house rules), what its story pays in all and a third of the way in, what each
    buyable house pays per game day once owned (24 real minutes) and the most its cash
    pickup holds, what the held districts pay at all of the territory, the job board
    and its work variants with their pay, and which of income, work and betting are
    switched on."""
    from saearth.api import gameplay, story
    from saearth.generate import economy
    from saearth.scm.storymissions import objective_pay

    entry = ctx.library.open_map(map_id)
    prices, source = _prices(entry)
    spots = gameplay._spots(entry)

    docs = story.map_missions(entry) or {}
    gen = story.generated_story(entry) or {}
    order = [c["id"] for c in gen.get("chain", ()) if c["id"] in docs]
    order += sorted(k for k in docs if k not in order)
    compiled, counted_from = _compiled_missions(entry)
    left_out = [k for k in order if compiled is not None and k not in compiled]
    order = [k for k in order if k not in left_out]
    pays = [int((docs[k].get("reward") or {}).get("money", 0)) for k in order]
    # Paid with each mission's reward when it is passed, so once per mission.
    extras = sum(objective_pay(docs[k]) for k in order)
    cash = [p + objective_pay(docs[k]) for p, k in zip(pays, order, strict=True)]
    third = cash[: -(-len(cash) // 3)] if cash else []
    houses = [{"price": p, **economy.house_income(p).__dict__} for p in prices]
    work = load_work(entry) or {}
    jobs = work.get("jobs", [])
    on = _switches(entry)
    return {
        "map_id": entry.map_id,
        "side_jobs": sorted(on),
        "spots": spots,
        "presets": gameplay.presets(spots),
        "prices": list(prices),
        "prices_from": source,
        "story": {
            "missions": len(pays),
            "pays": sum(pays),
            "objective_pay": extras,
            "first_third_pays": sum(third),
            "cheapest_house": min(prices) if prices else 0,
            "estimate": compiled is None,
            "left_out": [str(docs[k].get("title") or k) for k in left_out],
            "counted_from": counted_from,
        },
        "house_income": houses,
        "district_income": economy.district_income(prices).__dict__,
        "work": {
            "board": work.get("board"),
            "prepared": bool(work),
            "jobs": [
                {
                    "id": j.get("id"),
                    "template": j.get("template"),
                    "title": j.get("title"),
                    "pay": _job_pay(j),
                }
                for j in jobs
            ],
        },
        "switched_on": {k: k in on for k in ("income", "work", "betting")},
        "game_day_minutes": 24,
    }


@engine_function()
def generate_work(ctx: EngineContext, map_id: str, count: int | None = None) -> dict[str, Any]:
    """Make the map's repeatable paid jobs: a job board at the story place nearest the
    new-game start that no contact uses, and ``count`` work variants (the rule's
    number when left out) drawn from the story templates with places, routes and
    targets drawn again for each, paid by rule from the map's house prices. In game
    one of them is chosen at random each time the player steps into the board's
    marker. Deterministic for a map. Reads cached map data only; replaces the
    previous variants."""
    from saearth.api import storygen, storyplaces
    from saearth.api.registry import INVALID_INPUT
    from saearth.api.services import _write_atomic
    from saearth.api.story import _half
    from saearth.edits import EditLog
    from saearth.generate import story as gs
    from saearth.generate import work as gw

    if count is not None and not 1 <= int(count) <= 32:
        raise EngineError(INVALID_INPUT, "count: 1 to 32 work variants")
    entry = ctx.library.open_map(map_id)
    notes: list[str] = []
    if not storyplaces.story_path(entry).is_file():
        storyplaces.scan_story_places(ctx, map_id)
        notes.append("story places scanned first (offline)")
    edits = list(EditLog(entry.edits_path).effective())
    _, _, built_start, _ = storygen._zones(ctx.library, entry, edits)
    origin = built_start if built_start is not None else (0.0, 0.0)
    _, zones, _, _ = storygen._zones(ctx.library, entry, edits, origin)
    graph, why = storygen._graph(ctx.library, entry, edits)
    if why:
        notes.append(why)
    blockers, why = storygen._blockers(ctx.library, entry, edits)
    if why:
        notes.append(why)
    prices, source = _prices(entry)
    inputs = gs.StoryInputs(
        map_id=entry.map_id,
        places=tuple(storyplaces.places_json(entry)),
        contacts=tuple(storyplaces.contacts_json(entry)),
        zones=zones,
        streets=gs.streets_of(graph),
        graph=graph,
        start=origin,
        half=_half(entry),
        blockers=blockers,
        house_prices=prices,
    )
    result = gw.work_variants(inputs, count)
    doc = {
        "format": WORK_FORMAT,
        "board": result.board,
        "jobs": result.jobs,
        "prices_from": source,
        "notes": result.notes,
    }
    _write_atomic(work_path(entry), doc)
    return {
        "map_id": entry.map_id,
        "board": result.board,
        "jobs": [
            {"id": j["id"], "template": j["template"], "pay": _job_pay(j)}
            for j in result.jobs
        ],
        "notes": notes + result.notes,
    }
