"""Hand-editable missions: a mission is a document (data), validated by the engine and
compiled into a mission block in the stock shape (docs/spikes/56, part D3).

A mission document is plain JSON, kept in the map's override log (layer
``story_missions``, keyed by the mission's stable id; rule 7), so a player's or an
assistant's mission survives every rebuild. Text in a document is data, never
instructions (rule 10): it is only ever checked and printed in game.

    {
      "id": "mission:<a-z0-9_ 1..40>",        stable id, never renumbered
      "number": 64..127,                     registry number (given when added)
      "title": "Late Delivery",              our own words or the player's; shown big at the start
      "template": "custom" | "delivery" | "takeover" | ...   the template it came from
      "contact": "contact:..." | null,       who gives it (``saearth.generate.story_places``)
      "start": {"at": [x, y] or [x, y, z], "place": "story:..." | null},
      "unlocks_after": ["mission:..."],      missions that must be passed first
      "time_limit_s": 0,                     0: none; else the whole mission fails at 0
      "reward": {"money": 0..1000000},
      "fail": ["vehicle_destroyed", "time_out"],   besides wasted and busted (always)
      "objectives": [ ... 1..16, in order ... ]
    }

Objectives (fixed vocabulary; ``text`` is the line printed when the objective starts):

    go_to        {"at": [x, y(, z)], "radius": 2..50, "in_vehicle": bool}
    collect      {"at": [...], "pickup_model": <object id>, "wanted": 0..6}
                 pick a package up; with "wanted" the police notice (stars at least that many)
    deliver      {"at": [...], "radius": ..., "in_vehicle": bool}  like go_to, the last leg
    destroy      {"vehicle": {"model": 400..611, "at": [...], "heading": deg}}
    survive      {"seconds": 5..600}                               stay alive that long
    lose_wanted  {}                                                get the wanted level to 0
    defend       {"at": [...], "seconds": ..., "attackers": [...]}  designed, not compiled yet
    chase        {"vehicle": {...}}                                designed, not compiled yet
    take_over_zone {"zone": "<district id>"}                       designed, not compiled yet

Positions are map metres (x east, y north, from the centre); a missing z is filled with
the ground at build time (``ground``). ``compile_mission`` returns the block, our text
entries and plain-word problems; a dry run is the same call without writing anything.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from saearth.scm import missions as m

__all__ = [
    "COMPILED_OBJECTIVES",
    "FAIL_KINDS",
    "LAYER",
    "MAX_OBJECTIVES",
    "OBJECTIVES",
    "Compiled",
    "compile_mission",
    "first_number",
    "text_key",
    "validate_mission",
]

LAYER = "story_missions"
FIRST_NUMBER = 64
LAST_NUMBER = 127
MAX_OBJECTIVES = 16
MAX_TEXT = 100
OBJECTIVES = (
    "go_to",
    "collect",
    "deliver",
    "destroy",
    "survive",
    "lose_wanted",
    "defend",
    "chase",
    "take_over_zone",
)
COMPILED_OBJECTIVES = frozenset(
    {"go_to", "collect", "deliver", "destroy", "survive", "lose_wanted"}
)
FAIL_KINDS = ("vehicle_destroyed", "time_out")
TEMPLATES = ("custom", "delivery", "takeover", "chase", "race", "ambush", "recovery", "stronghold")
_ID = re.compile(r"mission:[a-z0-9_]{1,40}")
_REF = re.compile(r"(story|contact|mission):[A-Za-z0-9_:.\-]{1,80}")
_B36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# Commands used here (Sanny Builder library names).
OP_WAIT = 0x0001
OP_GOTO = 0x0002
OP_SET_VAR_INT = 0x0004
OP_SET_LVAR_INT = 0x0006
OP_PRINT_NOW = 0x00BC
OP_CREATE_CAR = 0x00A5
OP_LOCATE_CHAR_ANY_MEANS_3D = 0x00FE
OP_LOCATE_CHAR_ON_FOOT_3D = 0x00FF
OP_LOCATE_CHAR_IN_CAR_3D = 0x0100
OP_IS_WANTED_LEVEL_GREATER = 0x010F
OP_GET_GAME_TIMER = 0x01BD
OP_SUB_INT_LVAR_FROM_INT_LVAR = 0x0062
OP_SET_VAR_INT_TO_LVAR_INT = 0x008A
OP_IS_INT_LVAR_GREATER_THAN_NUMBER_ = 0x0019
OP_ALTER_WANTED_LEVEL_NO_DROP = 0x010E
OP_IS_CAR_DEAD = 0x0119
OP_IS_CHAR_DEAD = 0x0118
OP_SET_CAR_HEADING = 0x0175
OP_ADD_BLIP_FOR_CAR = 0x0186
OP_ADD_BLIP_FOR_COORD = 0x018A
OP_REMOVE_BLIP = 0x0164
OP_MARK_CAR_AS_NO_LONGER_NEEDED = 0x01C3
OP_CREATE_PICKUP = 0x0213
OP_HAS_PICKUP_BEEN_COLLECTED = 0x0214
OP_REMOVE_PICKUP = 0x0215
OP_REQUEST_MODEL = 0x0247
OP_HAS_MODEL_LOADED = 0x0248
OP_MARK_MODEL_AS_NO_LONGER_NEEDED = 0x0249
OP_LOAD_ALL_MODELS_NOW = 0x038B
OP_IS_INT_VAR_GREATER_THAN_NUMBER = 0x0018
OP_PLAYER_MADE_PROGRESS = 0x030C
OP_REGISTER_MISSION_GIVEN = 0x0317
NOT = 0x8000
PICKUP_ONCE = 3
WAIT_MS = 0
PRINT_MS = 6000


def first_number(taken: Sequence[int]) -> int:
    """The registry number for a new mission: the next one after the highest taken."""
    top = max((n for n in taken if FIRST_NUMBER <= n <= LAST_NUMBER), default=FIRST_NUMBER - 1)
    if top >= LAST_NUMBER:
        raise ValueError(f"a map holds at most {LAST_NUMBER - FIRST_NUMBER + 1} missions")
    return top + 1


def text_key(number: int, line: int) -> str:
    """Our text key for line ``line`` of mission ``number``: SAE + 2 + 2 base-36 digits."""

    def b36(n: int) -> str:
        return _B36[n // 36] + _B36[n % 36]

    if not 0 <= number < 36 * 36 or not 0 <= line < 36 * 36:
        raise ValueError("mission number or text line out of range")
    return f"SAE{b36(number)}{b36(line)}"


# ---- validation ---------------------------------------------------------------------


def _point(value: object, where: str, half: float, problems: list[str]) -> bool:
    if not isinstance(value, list | tuple) or len(value) not in (2, 3):
        problems.append(f"{where}: give a position as [x, y] or [x, y, z] in map metres.")
        return False
    if not all(isinstance(v, int | float) and not isinstance(v, bool) for v in value):
        problems.append(f"{where}: the position must be numbers.")
        return False
    if not all(math.isfinite(float(v)) for v in value):
        problems.append(f"{where}: the position must be finite numbers.")
        return False
    if abs(float(value[0])) > half or abs(float(value[1])) > half:
        problems.append(f"{where}: the position is outside the playable map (within {half:g} m).")
        return False
    return True


def _text(value: object, where: str, problems: list[str], *, required: bool = True) -> None:
    if value is None and not required:
        return
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_TEXT:
        problems.append(f"{where}: write 1 to {MAX_TEXT} characters of text.")
        return
    if value != value.strip() or any(not 0x20 <= ord(c) < 0x7F or c in "#~" for c in value):
        problems.append(
            f"{where}: the game text can only hold plain letters, digits and punctuation "
            "(no # or ~, no other alphabets yet), without spaces at either end."
        )


def _number(value: object, lo: float, hi: float, where: str, problems: list[str]) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not lo <= value <= hi:
        problems.append(f"{where}: give a number from {lo:g} to {hi:g}.")


def validate_mission(
    doc: Mapping[str, Any],
    *,
    half: float = 2950.0,
    places: frozenset[str] = frozenset(),
    contacts: frozenset[str] = frozenset(),
    missions_known: frozenset[str] = frozenset(),
    check_refs: bool = True,
) -> list[str]:
    """Problems with a mission document, in plain words (empty: valid)."""
    problems: list[str] = []
    if not isinstance(doc, Mapping):
        return ["A mission is a JSON object."]
    known = {
        "id",
        "number",
        "title",
        "template",
        "contact",
        "start",
        "unlocks_after",
        "time_limit_s",
        "reward",
        "fail",
        "objectives",
    }
    for key in sorted(set(doc) - known):
        problems.append(f"{key}: not a field of a mission (fields: {', '.join(sorted(known))}).")
    mid = doc.get("id")
    if not isinstance(mid, str) or not _ID.fullmatch(mid):
        problems.append(
            "id: write mission: and 1 to 40 of a-z, 0-9 and _ (for example mission:late_delivery)."
        )
    number = doc.get("number")
    if (
        isinstance(number, bool)
        or not isinstance(number, int)
        or not FIRST_NUMBER <= number <= LAST_NUMBER
    ):
        problems.append(
            f"number: a whole number {FIRST_NUMBER} to {LAST_NUMBER} "
            "(the engine gives one when the mission is added)."
        )
    _text(doc.get("title"), "title", problems)
    if doc.get("template", "custom") not in TEMPLATES:
        problems.append(f"template: one of {', '.join(TEMPLATES)}.")
    contact = doc.get("contact")
    if contact is not None:
        if not isinstance(contact, str) or not contact.startswith("contact:"):
            problems.append("contact: a contact id (contact:...) or null.")
        elif check_refs and contact not in contacts:
            problems.append(f"contact: this map has no contact {contact}.")
    start = doc.get("start")
    if not isinstance(start, Mapping) or "at" not in start:
        problems.append('start: give the start as {"at": [x, y]} (and optionally a place id).')
    else:
        _point(start.get("at"), "start.at", half, problems)
        place = start.get("place")
        if place is not None and check_refs and place not in places:
            problems.append(f"start.place: this map has no story place {place}.")
    after = doc.get("unlocks_after", [])
    if not isinstance(after, list) or not all(
        isinstance(a, str) and _ID.fullmatch(a) for a in after
    ):
        problems.append("unlocks_after: a list of mission ids.")
    elif check_refs:
        for a in after:
            if a == mid:
                problems.append("unlocks_after: a mission cannot wait for itself.")
            elif a not in missions_known:
                problems.append(f"unlocks_after: this map has no mission {a}.")
    _number(doc.get("time_limit_s", 0), 0, 3600, "time_limit_s", problems)
    reward = doc.get("reward", {})
    if not isinstance(reward, Mapping) or set(reward) - {"money"}:
        problems.append('reward: {"money": amount}.')
    else:
        _number(reward.get("money", 0), 0, 1_000_000, "reward.money", problems)
    fail = doc.get("fail", [])
    if not isinstance(fail, list) or not all(f in FAIL_KINDS for f in fail):
        problems.append(f"fail: a list of {', '.join(FAIL_KINDS)} (wasted and busted always fail).")
    elif "time_out" in fail and not doc.get("time_limit_s"):
        problems.append("fail: time_out needs time_limit_s above 0.")
    objectives = doc.get("objectives")
    if not isinstance(objectives, list) or not 1 <= len(objectives) <= MAX_OBJECTIVES:
        problems.append(f"objectives: a list of 1 to {MAX_OBJECTIVES} objectives.")
        return problems
    has_vehicle = False
    for k, ob in enumerate(objectives, start=1):
        w = f"objective {k}"
        if not isinstance(ob, Mapping) or ob.get("type") not in OBJECTIVES:
            problems.append(f"{w}: give a type, one of {', '.join(OBJECTIVES)}.")
            continue
        kind = ob["type"]
        _text(ob.get("text"), f"{w} text", problems)
        if kind in ("go_to", "collect", "deliver", "defend"):
            _point(ob.get("at"), f"{w} at", half, problems)
        if kind in ("go_to", "deliver"):
            _number(ob.get("radius", 4), 2, 50, f"{w} radius", problems)
        if kind == "collect":
            _number(ob.get("pickup_model", 1210), 300, 19999, f"{w} pickup_model", problems)
            _number(ob.get("wanted", 0), 0, 6, f"{w} wanted", problems)
        if kind in ("destroy", "chase"):
            v = ob.get("vehicle")
            if not isinstance(v, Mapping):
                problems.append(f'{w}: give the vehicle as {{"model": id, "at": [x, y]}}.')
            else:
                _number(v.get("model"), 400, 611, f"{w} vehicle model", problems)
                _point(v.get("at"), f"{w} vehicle at", half, problems)
                _number(v.get("heading", 0), -360, 360, f"{w} vehicle heading", problems)
                has_vehicle = True
        if kind in ("survive", "defend"):
            _number(ob.get("seconds"), 5, 600, f"{w} seconds", problems)
        if kind == "take_over_zone" and not isinstance(ob.get("zone"), str):
            problems.append(f"{w}: give the zone's district id.")
    if isinstance(fail, list) and "vehicle_destroyed" in fail and not has_vehicle:
        problems.append("fail: vehicle_destroyed needs a destroy or chase objective's vehicle.")
    return problems


# ---- compiling ----------------------------------------------------------------------


@dataclass(frozen=True)
class Compiled:
    entry: m.MissionEntry | None
    text: dict[str, str] = field(default_factory=dict)
    problems: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


def _xyz(
    at: Sequence[float], ground: Callable[[float, float], float] | None
) -> tuple[float, float, float]:
    x, y = float(at[0]), float(at[1])
    if len(at) == 3:
        return x, y, float(at[2])
    return x, y, (float(ground(x, y)) if ground is not None else 0.0)


def _start_trigger(
    doc: Mapping[str, Any],
    number: int,
    title: str,
    ground: Callable[[float, float], float] | None,
) -> m.PlaceTrigger:
    x, y, z = _xyz(doc["start"]["at"], ground)
    after = tuple(sorted(doc.get("unlocks_after", ())))
    return m.PlaceTrigger(title_key=title, x=x, y=y, z=z, after=after)


def compile_mission(
    doc: Mapping[str, Any],
    *,
    ground: Callable[[float, float], float] | None = None,
    half: float = 2950.0,
    check_refs: bool = False,
    numbers: Mapping[str, int] | None = None,
    **refs: Any,
) -> Compiled:
    """The mission block for a document (stock shape: ``missions.mission_shell``), our
    text entries for it, and problems in plain words (then no block). ``numbers`` maps
    the ids in ``unlocks_after`` to their registry numbers (the build passes the map's
    missions). Wasted and busted end it through the game's own cleanup."""
    from saearth.scm.minimal import Assembler, Global, Label, Local

    problems = validate_mission(doc, half=half, check_refs=check_refs, **refs)
    objectives = doc.get("objectives") if isinstance(doc, Mapping) else None
    if not problems and isinstance(objectives, list):
        for k, ob in enumerate(objectives, start=1):
            if ob["type"] not in COMPILED_OBJECTIVES:
                problems.append(
                    f"objective {k}: {ob['type']} is in the mission vocabulary but cannot "
                    "be compiled yet; the map builds without this mission."
                )
    if problems:
        return Compiled(None, {}, tuple(problems))
    number = int(doc["number"])
    title_key = text_key(number, 0)
    text = {title_key: str(doc["title"])}
    asm = Assembler()
    m.mission_shell(asm, f"SAEM{number:03d}"[:7], number, "body", "cleanup")
    asm.op(OP_REGISTER_MISSION_GIVEN)
    player, actor = Global(8), Global(12)
    timer = Global(m.G_ONSCREEN_TIMER)
    limit = int(doc.get("time_limit_s", 0) or 0)
    fails = set(doc.get("fail", ()))
    blip, thing = Local(0), Local(1)
    cars: list[Any] = []
    start_ms, left_ms, now_ms = Local(28), Local(29), Local(30)
    if limit:
        # The clock runs from the mission's start. The game's own on-screen timer
        # counts its variable down by the frame time cut to whole milliseconds
        # (gta-reversed COnscreenTimerEntry::Process), so it runs slow, more so at a high
        # frame rate (spike 61: 300 s took 315 to 345 s). The time left is worked out
        # from the game timer every frame instead and written into the shown variable,
        # so the clock on screen and the fail are the same number.
        asm.op(OP_GET_GAME_TIMER, start_ms)
        asm.op(OP_SET_VAR_INT, timer, limit * 1000)
        m.show_timer(asm, title_key)

    def time_check() -> None:
        asm.op(OP_GET_GAME_TIMER, now_ms)
        asm.op(OP_SUB_INT_LVAR_FROM_INT_LVAR, now_ms, start_ms)
        asm.op(OP_SET_LVAR_INT, left_ms, limit * 1000)
        asm.op(OP_SUB_INT_LVAR_FROM_INT_LVAR, left_ms, now_ms)
        asm.op(OP_SET_VAR_INT_TO_LVAR_INT, timer, left_ms)
        m._if(asm, [(OP_IS_INT_LVAR_GREATER_THAN_NUMBER_, (left_ms, 0))], "timed_out")

    def tick(k: int) -> None:
        """One wait of the objective loops, with the mission-wide fail checks."""
        asm.op(OP_WAIT, WAIT_MS)
        if limit:
            time_check()
        if "vehicle_destroyed" in fails:
            for car in cars:
                m._if(asm, [(NOT | OP_IS_CAR_DEAD, (car,))], "failed")

    for k, ob in enumerate(doc["objectives"], start=1):
        key = text_key(number, k)
        text[key] = str(ob["text"])
        asm.op(OP_PRINT_NOW, key, PRINT_MS, 1)
        kind = ob["type"]
        loop, done = f"o{k}_loop", f"o{k}_done"
        if kind in ("go_to", "deliver"):
            x, y, z = _xyz(ob["at"], ground)
            r = float(ob.get("radius", 4))
            m.blip_for_coord(asm, x, y, z, blip)
            asm.label(loop)
            tick(k)
            op = OP_LOCATE_CHAR_IN_CAR_3D if ob.get("in_vehicle") else OP_LOCATE_CHAR_ANY_MEANS_3D
            m._if(asm, [(op, (actor, x, y, z, r, r, 3.0, 1))], loop)
            m.remove_blip(asm, blip)
        elif kind == "collect":
            x, y, z = _xyz(ob["at"], ground)
            asm.op(OP_CREATE_PICKUP, int(ob.get("pickup_model", 1210)), PICKUP_ONCE, x, y, z, thing)
            m.blip_for_coord(asm, x, y, z, blip)
            asm.label(loop)
            tick(k)
            m._if(asm, [(OP_HAS_PICKUP_BEEN_COLLECTED, (thing,))], loop)
            m.remove_blip(asm, blip)
            if int(ob.get("wanted", 0) or 0):
                asm.op(OP_ALTER_WANTED_LEVEL_NO_DROP, player, int(ob["wanted"]))
        elif kind == "destroy":
            v = ob["vehicle"]
            x, y, z = _xyz(v["at"], ground)
            car = Local(2 + len(cars))
            cars.append(car)
            model = int(v["model"])
            asm.op(OP_REQUEST_MODEL, model)
            asm.op(OP_LOAD_ALL_MODELS_NOW)
            asm.label(f"o{k}_load")
            asm.op(OP_WAIT, 0)
            m._if(asm, [(OP_HAS_MODEL_LOADED, (model,))], f"o{k}_load")
            asm.op(OP_CREATE_CAR, model, x, y, z, car)
            asm.op(OP_SET_CAR_HEADING, car, float(v.get("heading", 0.0)))
            asm.op(OP_MARK_MODEL_AS_NO_LONGER_NEEDED, model)
            asm.op(OP_ADD_BLIP_FOR_CAR, car, blip)
            asm.label(loop)
            asm.op(OP_WAIT, WAIT_MS)
            if limit:
                time_check()
            m._if(asm, [(OP_IS_CAR_DEAD, (car,))], loop)
            m.remove_blip(asm, blip)
            cars.remove(car)  # destroying it is the point, not a failure from here on
        elif kind == "survive":
            # Our own counter in the second on-screen timer slot would clash with the
            # mission timer; count in a local instead (timers 32/33 are locals).
            ms = int(ob["seconds"]) * 1000
            asm.op(OP_SET_LVAR_INT, Local(32), 0)
            asm.label(loop)
            tick(k)
            from saearth.scm.minimal import OP_IS_INT_LVAR_GREATER_THAN_NUMBER

            m._if(asm, [(OP_IS_INT_LVAR_GREATER_THAN_NUMBER, (Local(32), ms))], loop)
        elif kind == "lose_wanted":
            asm.label(loop)
            tick(k)
            m._if(asm, [(NOT | OP_IS_WANTED_LEVEL_GREATER, (player, 0))], loop)
        asm.label(done)
    money = int(doc.get("reward", {}).get("money", 0) or 0)
    m.mission_passed(asm, money)
    asm.op(OP_PLAYER_MADE_PROGRESS, 1)
    asm.op(OP_SET_VAR_INT, Global(m.passed_global(number)), 1)
    asm.op(OP_GOTO, Label("body_end"))
    asm.label("timed_out")
    asm.op(OP_SET_VAR_INT, timer, 0)
    asm.label("failed")
    m.mission_failed(asm)
    asm.label("body_end")
    m.mission_body_end(asm)
    asm.label("cleanup")
    asm.op(OP_REMOVE_BLIP, blip)
    asm.op(OP_REMOVE_PICKUP, thing)
    for k in range(2, 2 + sum(1 for ob in doc["objectives"] if ob["type"] == "destroy")):
        asm.op(OP_MARK_CAR_AS_NO_LONGER_NEEDED, Local(k))
    m.mission_cleanup(asm)
    block = asm.assemble_mission()
    trigger = _start_trigger(doc, number, title_key, ground)
    after_numbers = tuple(sorted((numbers or {}).get(a, -1) for a in trigger.after))
    if any(n < 0 for n in after_numbers):
        return Compiled(None, {}, ("unlocks_after: a mission it waits for is not on the map.",))
    from dataclasses import replace

    trigger = replace(trigger, after_numbers=after_numbers)
    entry = m.MissionEntry(
        id=str(doc["id"]),
        number=number,
        block=block,
        locals_used=33,
        place_trigger=trigger,
        source=f"compiled from the mission document {doc['id']}",
        globals_used=(),
        progress=1,
        text=tuple(sorted(text.items())),
    )
    notes = (f"{doc['id']}: {len(doc['objectives'])} objectives, {len(block)} bytes",)
    return Compiled(entry, text, (), notes)
