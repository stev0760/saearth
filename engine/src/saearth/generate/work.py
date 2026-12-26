"""Repeatable paid jobs: work variants from the story templates (docs/spikes/72).

After the story, or beside it, a map always offers paid work at one fixed place, the
**job board**. Each time the player steps into its marker the script draws one of the
map's work variants at random. The variants are ordinary mission documents made by the
story generator itself (``saearth.generate.story``), so every template and every rule
that keeps a story's points reachable applies to them too:

- the board is the story place nearest the new-game start that no contact uses (else
  the nearest place at all);
- the generator runs again and again with the board as its only contact, each run
  salted with its number, so each run draws other templates, places, routes and
  targets; from each run the missions of the allowed templates are kept (at most an
  even share per template, so one kind does not crowd out the rest) until there are
  ``count`` of them;
- every variant starts at the board and waits for nothing; its pay is set by rule:
  the variants keep the story rule's proportions (longer jobs pay more) and pay on
  average ``pay_share`` of the cheapest house (``data/services/economy.json``, work),
  counting the objectives' pay that comes with the reward.

Deterministic for a map: the salts are fixed, the generator is deterministic. Nothing
here writes SA files; the variants are compiled at build time like story missions.
"""

from __future__ import annotations

import dataclasses
import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from saearth.generate import economy
from saearth.generate import story as gs

__all__ = ["BOARD_CONTACT", "WorkResult", "board_place", "numbered", "work_rules", "work_variants"]

BOARD_CONTACT = "work:board"
"""The generator's one contact while it makes variants (the variants carry none)."""
MAX_RUNS = 64


def work_rules() -> Mapping[str, Any]:
    rules: Mapping[str, Any] = economy.economy_rules()["work"]
    return rules


@dataclass
class WorkResult:
    board: dict[str, Any] | None = None
    """The board: place id, name, marker spot (x, y) and facing."""
    jobs: list[dict[str, Any]] = field(default_factory=list)
    """Mission documents (no number yet: the build gives them free ones)."""
    notes: list[str] = field(default_factory=list)


def board_place(inputs: gs.StoryInputs) -> Mapping[str, Any] | None:
    """The story place the board stands at (see the module docstring)."""
    used = {str(c.get("place")) for c in inputs.contacts}
    places = [p for p in inputs.places if p.get("door") or p.get("position")]

    def where(p: Mapping[str, Any]) -> tuple[float, float]:
        at = p.get("door") or {}
        pos = at.get("position") if isinstance(at, Mapping) else None
        pos = pos or p.get("position") or (0.0, 0.0)
        return float(pos[0]), float(pos[1])

    def key(p: Mapping[str, Any]) -> tuple[float, str]:
        x, y = where(p)
        return math.hypot(x - inputs.start[0], y - inputs.start[1]), str(p["id"])

    free = sorted((p for p in places if str(p["id"]) not in used), key=key)
    if free:
        return free[0]
    return min(places, key=key) if places else None


def _hash(*parts: object) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode("utf-8")).hexdigest()[:12]


def work_variants(
    inputs: gs.StoryInputs,
    count: int | None = None,
    templates: Sequence[str] | None = None,
) -> WorkResult:
    """The map's work variants (see the module docstring)."""
    rules = work_rules()
    count = int(rules["count"] if count is None else count)
    allowed = tuple(templates if templates is not None else rules["templates"])
    out = WorkResult()
    board = board_place(inputs)
    if board is None:
        out.notes.append("work: the map has no story place for a job board")
        return out
    contact = {"id": BOARD_CONTACT, "name": None, "place": str(board["id"]), "role": "work"}
    share = max(1, math.ceil(count / max(len(allowed), 1)))
    per_template: dict[str, int] = {}
    seen: set[str] = set()
    for run in range(MAX_RUNS):
        if len(out.jobs) >= count:
            break
        salted = dataclasses.replace(
            inputs, map_id=f"{inputs.map_id}|work|{run}", contacts=(contact,)
        )
        story = gs.generate_story(salted, "long")
        for c in story.chain:
            doc = story.missions.get(c["id"])
            if doc is None or len(out.jobs) >= count:
                continue
            kind = str(c["template"])
            if kind not in allowed or per_template.get(kind, 0) >= share:
                continue
            body = {k: v for k, v in doc.items() if k not in ("id", "number")}
            sig = _hash(kind, body.get("objectives"))
            if sig in seen:
                continue
            seen.add(sig)
            per_template[kind] = per_template.get(kind, 0) + 1
            job = dict(body)
            job["id"] = f"mission:w_{kind}_{sig}"
            job["unlocks_after"] = []
            job["contact"] = None
            out.jobs.append(job)
            if out.board is None:
                start = job.get("start") or {}
                out.board = {
                    "place": str(board["id"]),
                    "name": gs.plain_name(board.get("name")) or "",
                    "at": list(start.get("at") or ()),
                    "heading": start.get("heading", 0.0),
                }
    if not out.jobs:
        out.notes.append("work: no template the map can host gave a job")
        return out
    _set_pay(out.jobs, inputs.house_prices or economy.rule_prices())
    kinds = ", ".join(f"{k} {v}" for k, v in sorted(per_template.items()))
    out.notes.append(f"work: {len(out.jobs)} variants ({kinds}) at {board['id']}")
    if len(out.jobs) < count:
        out.notes.append(f"work: only {len(out.jobs)} of {count} variants found")
    return out


def _set_pay(jobs: list[dict[str, Any]], prices: Sequence[int]) -> None:
    """Pay by rule: what a job pays in all when it is passed (its reward plus the pay of
    its objectives, which the script pays with the reward; ``objective_pay``) is on
    average ``pay_share`` of the cheapest house, each job keeping its share of the story
    rule's proportions. Only the reward is set; the objectives' pay stays as made, so a
    job whose objectives alone pay more than its share gets the smallest reward."""
    from saearth.scm.storymissions import objective_pay

    rules = work_rules()
    step = max(int(economy.economy_rules()["rewards"]["money_step"]), 1)
    extra = [objective_pay(j) for j in jobs]
    raw = [
        max(int((j.get("reward") or {}).get("money", 0)) + e, 1)
        for j, e in zip(jobs, extra, strict=True)
    ]
    target = economy.quantile_price(prices, 0.0) * float(rules["pay_share"])
    factor = target / (sum(raw) / len(raw))
    for j, r, e in zip(jobs, raw, extra, strict=True):
        reward: dict[str, Any] = dict(j.get("reward") or {})
        reward["money"] = max(step, int(math.ceil((r * factor - e) / step) * step))
        j["reward"] = reward


def numbered(
    jobs: Sequence[Mapping[str, Any]], taken: set[int], first: int = 64, last: int = 127
) -> list[dict[str, Any]]:
    """The jobs with free registry numbers from the top down (``last`` first), so they
    keep clear of the story's numbers, which grow from ``first`` up; a job without a
    free number is left out."""
    out = []
    free = [n for n in range(last, first - 1, -1) if n not in taken]
    for job, n in zip(jobs, free, strict=False):
        out.append({**job, "number": n})
    return out
