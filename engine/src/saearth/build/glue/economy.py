"""Money without cheats, glue for the build (docs/spikes/72).

``economy_parts`` turns the build switches ``income``, ``work`` and ``betting`` (values
of ``side_jobs``) into the script's economy part (``saearth.scm.economy``) and the extra
mission blocks it launches:

- ``income``: a cash pickup per buyable safe house of the house script, made when the
  house is bought, and one at the starter house for the held districts; rates by rule
  from the map's prices (``saearth.generate.economy``);
- ``work``: the map's work variants (``work_jobs.json`` in the model folder, made by
  ``generate_work``) compiled like story missions, with free numbers from the top
  down and no start marker of their own; the board at its story place;
- ``betting``: the lifted stock betting block (side job ``betting``, lifted with the
  other side jobs) and its watcher; it needs a betting-shop door (shop
  ``betting_shop``), else there is no machine to use and the build says so.
"""

from __future__ import annotations

import dataclasses
from typing import Any

__all__ = ["BETTING_MARKER", "economy_parts", "work_doc"]

BETTING_MARKER = "GENOTB"
"""The stock betting-shop interior's door marker (``data/services/stock-doors.txt``)."""


def work_doc(map_entry: Any) -> Any:
    """The map's kept work variants (``generate_work``), or None."""
    if map_entry is None:
        return None
    from saearth.api.economy import load_work

    return load_work(map_entry)


def economy_parts(
    value: str,
    mission_script: Any,
    house_script: Any,
    start: Any,
    work_doc: Any = None,
    ground: Any = None,
    half: float = 2950.0,
    zone_plan: Any = None,
    betting_doors: int = 0,
    points: Any = None,
) -> tuple[Any, Any, list[str]]:
    """(mission script, economy script or None, notes). ``points``
    (``clearglue.MissionPoints``): the work variants' points and the board are kept
    clear of the drawn solids before they are compiled."""
    from saearth.build.glue.sidejobs import wanted_jobs
    from saearth.generate import economy as ge
    from saearth.scm import economy as se
    from saearth.scm import lift
    from saearth.scm import missions as m

    names = set(wanted_jobs(value))
    notes: list[str] = []
    if not names & {"income", "work", "betting"}:
        return mission_script, None, notes
    houses_in = tuple(house_script.houses) if house_script is not None else ()
    prices = tuple(sorted(h.price for h in houses_in if not h.owned and h.price > 0))
    prices = prices or ge.rule_prices()
    incomes: list[se.HouseIncome] = []
    district = None
    if "income" in names:
        for i, h in enumerate(houses_in):
            if h.owned or h.price <= 0:
                continue
            got = ge.house_income(int(h.price))
            if got.per_day > 0:
                incomes.append(se.HouseIncome(i, tuple(map(float, h.sale)), got.per_day, got.limit))
        home = next((h for h in houses_in if h.owned), None)
        at = tuple(map(float, home.sale)) if home is not None else tuple(map(float, start))
        full = ge.district_income(prices)
        district = se.DistrictIncome(at, full.per_day, full.limit)  # type: ignore[arg-type]
        notes.append(
            f"economy: income from {len(incomes)} houses "
            f"({', '.join(str(x.per_day) for x in incomes)} "
            f"a game day), districts up to {full.per_day} a game day at "
            f"{'the starter house' if home is not None else 'the start'}"
        )
    entries = list(mission_script.entries) if mission_script is not None else []
    extra: dict[str, str] = dict(mission_script.extra_text) if mission_script is not None else {}
    work = None
    if "work" in names:
        work, work_entries, work_notes = _work(work_doc, entries, ground, half, zone_plan, points)
        entries += work_entries
        notes += work_notes
    betting_number = betting_slot = None
    if "betting" in names:
        number = m.JOB_NUMBERS["betting"]
        if any(e.number == number for e in entries):
            betting_number = number
            betting_slot = lift.JOBS["betting"].global_map()[616]
            if betting_doors == 0:
                notes.append("economy: betting lifted, but the map has no betting-shop door")
            else:
                notes.append(f"economy: betting at {betting_doors} betting-shop doors")
        else:
            notes.append("economy: betting left out, the stock betting block did not lift")
    econ = se.EconomyScript(
        houses=tuple(incomes),
        district=district,
        work=work,
        betting_number=betting_number,
        betting_slot=betting_slot,
    )
    extra.update(econ.text())
    if entries:
        if mission_script is None:
            mission_script = m.MissionScript(tuple(entries), extra_text=extra)
        else:
            mission_script = dataclasses.replace(
                mission_script, entries=tuple(entries), extra_text=extra
            )
        mission_script.validate()
    elif econ.work is not None or econ.betting_number is not None:
        econ = dataclasses.replace(econ, work=None, betting_number=None, betting_slot=None)
    return mission_script, econ, notes


def _work(
    work_doc: Any,
    entries: list[Any],
    ground: Any,
    half: float,
    zone_plan: Any,
    points: Any = None,
):
    from saearth.generate import work as gw
    from saearth.generate.economy import economy_rules
    from saearth.scm import economy as se
    from saearth.scm import storymissions as sm

    if not work_doc or not work_doc.get("jobs") or not work_doc.get("board"):
        return None, [], ["economy: no work variants for this map (make them: generate_work)"]
    rules = economy_rules()["work"]
    taken = {int(e.number) for e in entries}
    jobs = gw.numbered(work_doc["jobs"][: se.MAX_WORK_JOBS], taken)
    zones = zone_plan.zones if zone_plan is not None else ()
    zone_at = sm.zone_finder(zones)
    out, board_jobs, notes = [], [], []
    for doc in jobs:
        if points is not None and not sm.validate_mission(doc, half=half, check_refs=False):
            doc, moved = points.settle(doc, zone_at)
            notes += [f"economy: work {n}" for n in moved]
        compiled = sm.compile_mission(
            doc, ground=ground, half=half, numbers={}, zone_at=zone_at, repeatable=True
        )
        entry = compiled.entry
        if entry is None or entry.place_trigger is None:
            notes.append(f"economy: work {doc['id']} left out: " + " ".join(compiled.problems))
            continue
        title = entry.place_trigger.title_key
        out.append(dataclasses.replace(entry, place_trigger=None, id=str(doc["id"])))
        board_jobs.append(se.WorkJob(int(doc["number"]), title))
    if not board_jobs:
        return None, [], [*notes, "economy: no work variant compiled"]
    bx, by = (float(v) for v in work_doc["board"]["at"][:2])
    if points is not None:
        bx, by, moved = points.settle_point(bx, by, "the job board")
        notes += [f"economy: {n}" for n in moved]
    bz = float(ground(bx, by)) if ground is not None else 0.0
    board = se.WorkBoard(
        (bx, by, bz), tuple(board_jobs), int(rules["sprite"]), float(rules["radius"])
    )
    notes.append(
        f"economy: job board at {work_doc['board'].get('name') or work_doc['board']['place']} "
        f"with {len(board_jobs)} variants, numbers {board_jobs[-1].number}..{board_jobs[0].number}"
    )
    return board, out, notes
