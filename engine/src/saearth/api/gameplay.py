"""A map's gameplay setup: Story, Free Roam or Custom, and what each switches on.

The build reads only the ``side_jobs`` build switch (``set_build_switches``). The setup
is the user's choice on top of it, so that the app, the CLI and an assistant offer the
same presets and show the same choice again later:

- ``story``: missions (which bring gang territory), the four vehicle jobs, paid work,
  income, and horse-race betting when the map has a betting shop;
- ``roam``: the four vehicle jobs (taxi, firefighter, paramedic, vigilante);
- ``custom``: whatever the user ticked, nothing included.

The chosen setup is kept in ``gameplay.json`` in the map's folder, beside the recipe
and not in it: it is not a build input (the switches it sets are), so choosing a setup
that leaves the switches as they were does not make the last build out of date or
change whether saves carry over. A map without the file (made by an older version,
or switched through ``set_build_switches`` alone) has its setup read from its
switches; a stored Story or Free Roam whose switches were changed since through
``set_build_switches`` reads as Custom. "Never chosen" (no ``side_jobs`` switch in the
recipe and no stored setup) is told apart from "Custom with everything off" (the
switch is there, empty).
"""

from __future__ import annotations

import json
from typing import Any

from saearth.api.registry import INVALID_INPUT, EngineContext, EngineError, engine_function
from saearth.library import MapEntry

__all__ = ["SETUPS", "SETUP_FILE", "describe", "presets"]

SETUP_FILE = "gameplay.json"
SETUP_FORMAT = 1
SETUPS = ("story", "roam", "custom")
SETUP_WORDS = {"story": "Story", "roam": "Free Roam", "custom": "Custom"}
ROAM_JOBS = ("firefighter", "vigilante", "paramedic", "taxi")


def _all_jobs() -> tuple[str, ...]:
    from saearth.build.glue.sidejobs import SIDE_JOBS

    return tuple(SIDE_JOBS)


def _spots(entry: MapEntry) -> dict[str, int]:
    """How many safe houses and betting shops the map's service picks have."""
    from saearth.build.glue import services

    picks, _ = services.picks(entry, {"safe_house", "betting_shop"})  # type: ignore[no-untyped-call]
    return {key: sum(p.service == key for p in picks) for key in ("safe_house", "betting_shop")}


def presets(spots: dict[str, int]) -> dict[str, list[str]]:
    """The side jobs each preset switches on, in the switch's order."""
    story = [j for j in _all_jobs() if j != "betting" or spots.get("betting_shop", 0) > 0]
    return {"story": story, "roam": [j for j in _all_jobs() if j in ROAM_JOBS]}


def _jobs(entry: MapEntry) -> list[str] | None:
    """The map's side jobs, or None when the switch was never set."""
    settings = entry.recipe.settings or {}
    if "side_jobs" not in settings:
        return None
    return [v for v in str(settings.get("side_jobs") or "").split(",") if v]


def _norm(jobs: list[str] | tuple[str, ...] | set[str]) -> frozenset[str]:
    """Missions bring gang territory with them, listed or not."""
    out = set(jobs)
    if "missions" in out:
        out.add("gangs")
    return frozenset(out)


def _is_story(jobs: list[str]) -> bool:
    # Betting belongs to Story only where a shop is; a Story chosen before a shop was
    # added (or removed) is still Story.
    full = _norm(_all_jobs())
    return _norm(jobs) in (full, full - {"betting"})


def _is_roam(jobs: list[str]) -> bool:
    return _norm(jobs) == frozenset(ROAM_JOBS)


def _stored(entry: MapEntry) -> str | None:
    path = entry.path / SETUP_FILE
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("format") != SETUP_FORMAT:
        return None
    setup = doc.get("setup")
    return setup if setup in SETUPS else None


def _setup(stored: str | None, jobs: list[str] | None) -> str | None:
    if jobs is None:
        return stored
    if stored == "story" and _is_story(jobs):
        return "story"
    if stored == "roam" and _is_roam(jobs):
        return "roam"
    if stored is not None:
        return "custom"
    # No stored choice (an older map, or switched through set_build_switches alone).
    return "story" if _is_story(jobs) else "roam" if _is_roam(jobs) else "custom"


def _notes(setup: str | None, jobs: list[str], spots: dict[str, int]) -> list[str]:
    notes = []
    if not spots["safe_house"]:
        notes.append(
            "No safe house was found on this map yet, and saving the game needs one. Add "
            "one on the world map."
        )
    if not spots["betting_shop"] and (setup == "story" or "betting" in jobs):
        notes.append(
            "No betting shop was found, so horse-race betting is left out. Scan the shops "
            "again or add a betting shop on the world map."
        )
    return notes


def describe(entry: MapEntry, spots: dict[str, int] | None = None) -> dict[str, Any]:
    """The map's gameplay setup (``get_gameplay``'s answer)."""
    spots = _spots(entry) if spots is None else spots
    jobs = _jobs(entry)
    stored = _stored(entry)
    setup = _setup(stored, jobs)
    on = [j for j in _all_jobs() if j in _norm(jobs or [])]
    return {
        "map_id": entry.map_id,
        "setup": setup,
        "setup_name": SETUP_WORDS.get(setup or "", ""),
        "chosen": jobs is not None or stored is not None,
        "side_jobs": on,
        "presets": presets(spots),
        "spots": spots,
        "notes": _notes(setup, jobs or [], spots),
    }


@engine_function(read_only=True)
def get_gameplay(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """The map's gameplay setup: setup ("story", "roam" for Free Roam, "custom", or null
    when none was ever chosen; chosen is false then, and an empty side_jobs with chosen
    true is a Custom setup with everything off), side_jobs (what the next build
    switches on; missions always bring gangs), presets (the side jobs Story and Free
    Roam switch on for this map: Story takes betting only where the map has a betting
    shop), spots (how many safe houses and betting shops the map has) and notes
    (missing safe house or betting shop, in words)."""
    return describe(ctx.library.open_map(map_id))


@engine_function(idempotent=True)
def set_gameplay(
    ctx: EngineContext, map_id: str, setup: str, side_jobs: str | None = None
) -> dict[str, Any]:
    """Choose the map's gameplay setup for the next build: "story" (missions with gang
    territory, the four vehicle jobs, paid work, income, and betting where the map has
    a betting shop; a build with missions on and no story makes a medium one), "roam"
    (Free Roam: taxi, firefighter, paramedic and vigilante) or "custom" (side_jobs,
    comma separated as for set_build_switches; left out, the current ones are kept).
    Missions bring gang territory, so custom with missions switches gangs on too.
    Switching away from Story keeps the map's story missions for later. Sets the
    side_jobs build switch and keeps the choice with the map; returns get_gameplay's
    answer."""
    from saearth.api.build import set_build_switches
    from saearth.api.services import _write_atomic
    from saearth.build.glue.sidejobs import wanted_jobs

    if setup not in SETUPS:
        raise EngineError(
            INVALID_INPUT,
            f'There is no gameplay setup "{setup}". The setups are: story, roam, custom.',
        )
    if side_jobs is not None and setup != "custom":
        raise EngineError(
            INVALID_INPUT,
            "side_jobs can only be given with the custom setup.",
            fix="Leave side_jobs out, or choose custom.",
        )
    entry = ctx.library.open_map(map_id)
    spots = _spots(entry)
    if setup == "custom":
        if side_jobs is None:
            jobs = _jobs(entry) or []
        else:
            try:
                jobs = wanted_jobs(side_jobs)
            except ValueError as exc:
                raise EngineError(INVALID_INPUT, str(exc)) from exc
        jobs = [j for j in _all_jobs() if j in _norm(jobs)]
    else:
        jobs = presets(spots)[setup]
    set_build_switches(ctx, map_id, side_jobs=",".join(jobs))
    entry = ctx.library.open_map(map_id)
    _write_atomic(entry.path / SETUP_FILE, {"format": SETUP_FORMAT, "setup": setup})
    return describe(entry, spots)
