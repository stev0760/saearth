"""Side jobs lifted from the user's own main.scm (docs/spikes/56), glue for the build.

``side_job_script`` lifts the wanted jobs (``saearth.scm.lift``) and returns the
``MissionScript`` for the map's main.scm plus notes for the build log. A job that does
not lift is left out with a note naming the failed check; the map builds without it.
``write_text`` writes our own text entries (``saearth.scm.missions.OUR_TEXT``) as an
FXT file, after checking that none of our keys is a key of the user's own GXT (an FXT
entry would override it).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = [
    "FXT_PATH",
    "SIDE_JOBS",
    "gang_strengths",
    "gangs_on",
    "side_job_script",
    "wanted_jobs",
    "write_text",
]

FXT_PATH = "text/saearth_script.fxt"
SIDE_JOBS = (
    "firefighter",
    "vigilante",
    "paramedic",
    "taxi",
    "missions",
    "gangs",
    "income",
    "work",
    "betting",
)
"""Values the switch accepts (``--side-jobs firefighter,vigilante,paramedic,taxi``);
``missions`` compiles the map's own mission documents (``saearth.scm.storymissions``)
and implies ``gangs``: gang territory by rule and hand edits (``saearth.generate.gangs``)
set in the zone info at a new game. ``income``, ``work`` and ``betting`` are the money
parts (``saearth.build.glue.economy``, docs/spikes/72): cash pickups at owned houses and
for held districts, the job board's repeatable paid jobs, the stock horse-race betting."""
LIFTED = ("firefighter", "vigilante", "paramedic", "taxi", "betting")
NO_TAXI_STOP = frozenset({"motorway", "motorway_link", "trunk", "trunk_link"})
STREET_REACH_M = 80.0
"""How far from a hospital or a place its street stop may be."""
CAR_CLEARANCE_M = 1.0
"""Height of a stopped car's centre over the road surface."""


def wanted_jobs(value: str) -> list[str]:
    names = [v.strip() for v in value.split(",") if v.strip()]
    bad = [n for n in names if n not in SIDE_JOBS]
    if bad:
        raise ValueError(f"side jobs {bad} are not known (known: {list(SIDE_JOBS)})")
    return sorted(set(names), key=SIDE_JOBS.index)


def gangs_on(value: str) -> bool:
    names = wanted_jobs(value)
    return "gangs" in names or "missions" in names


def gang_strengths(zone_plan, start, edits=()):
    """((label, gang slot, strength) per held box, notes) for the build."""
    from saearth.generate import gangs as gg

    if zone_plan is None:
        return [], ["gangs: no zones, so no territory"]
    boxes = [gg.ZoneBox.of(z) for z in zone_plan.zones]
    found, notes = gg.holders(boxes, (float(start[0]), float(start[1])), edits)
    held = gg.script_strengths(found)
    by: dict[str, int] = {}
    for h in found:
        if h.gang != gg.NONE:
            by[h.gang] = by.get(h.gang, 0) + 1
    hand = sum(1 for h in found if h.source in ("hand", "district"))
    notes = [
        f"gangs: {len(held)} of {len(boxes)} zone boxes held "
        f"({', '.join(f'{k} {v}' for k, v in sorted(by.items())) or 'none'}), {hand} by hand edit"
    ] + [f"gangs: {n}" for n in notes]
    return held, notes


def side_job_script(
    install: str | Path,
    value: str,
    unlock_cities: bool = True,
    map_data=None,
    edits=(),
    ground=None,
    half: float = 2950.0,
    story=None,
    points=None,
    water=None,
):
    """(MissionScript or None, notes). ``map_data`` (``job_map_data``) feeds the jobs
    that name stock places (paramedic, taxi). With ``missions`` in ``value`` the map's
    own mission documents (layer ``story_missions`` of ``edits``) are compiled too; a
    document that does not compile is left out with its problems in the notes.
    ``story`` (``StoryContext``) carries the generated story, the zone plan, the
    contacts and the start: takeovers get their zone label, contacts stand at their
    markers, and the opening's help boxes are added. ``points``
    (``clearglue.MissionPoints``): the missions' points are kept clear of the drawn
    solids before they are compiled. ``water`` (``clearglue.MissionWater``): boats
    put afloat and checkpoints on the water's surface (``storymissions.compile_mission``)."""
    from saearth.scm.lift import lift_jobs_from_install
    from saearth.scm.missions import MissionScript

    names = wanted_jobs(value)
    if not names:
        return None, []
    if not unlock_cities:
        return None, ["side jobs: left out, they need every stock city open (stat 181)"]
    lifted = [n for n in names if n in LIFTED]
    entries, notes = lift_jobs_from_install(Path(install), lifted, map_data) if lifted else ([], [])
    opening: tuple[tuple[str, str], ...] = ()
    if "missions" in names:
        own, own_notes, opening = story_entries(edits, ground, half, story, points, water)
        entries += own
        notes += own_notes
    if not entries:
        return None, notes
    script = MissionScript(tuple(entries), opening=opening)
    if opening:
        notes.append(f"side jobs: the opening, {len(opening)} help boxes")
    script.validate()
    for e in script.ordered():
        notes.append(f"side jobs: {e.id} (registry {e.number}) {e.source}")
    return script, notes


def write_text(out: Path, script, install: str | Path) -> list[str]:
    """Write our FXT; returns the files written (relative to ``out``)."""
    from saearth.writers.gxt import gxt_key_hash, read_gxt, write_fxt

    entries = script.fxt_entries()
    gxt_path = Path(install) / "text" / "american.gxt"
    if gxt_path.is_file():
        stock = read_gxt(gxt_path)
        taken: set[int] = set()
        for table in stock.tables:
            taken |= table.hashes()
        clash = sorted(k for k in entries if gxt_key_hash(k) in taken)
        if clash:
            raise ValueError(f"our text keys {clash} are keys of the user's own GXT")
    write_fxt(out / FXT_PATH, entries, header="sa-earth script text")
    return [FXT_PATH]


def _street_points(road_graph):
    pts = []
    for e in getattr(road_graph, "edges", ()) if road_graph is not None else ():
        if e.for_vehicles and e.highway not in NO_TAXI_STOP and not e.bridge and not e.tunnel:
            pts.extend((float(x), float(y)) for x, y in e.points)
    return pts


def _nearest(points, x: float, y: float):
    best, dist = None, STREET_REACH_M**2
    for px, py in points:
        d = (px - x) ** 2 + (py - y) ** 2
        if d < dist:
            best, dist = (px, py), d
    return best


def _fxt_name(name: str) -> str | None:
    import unicodedata

    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    plain = " ".join(plain.replace("#", " ").replace("~", " ").split())
    if not plain or any(not 0x20 <= ord(c) < 0x7F for c in plain):
        return None
    return plain[:60]


def job_map_data(restarts, road_graph, zone_plan, garages, ground, model_table: int):
    """The map data the place-naming jobs need, all from the build's own layers:
    hospitals from the hospital respawn picks (not the player-start fallback), each with
    its nearest street point as the ambulance stop; taxi destinations from the mapped
    district names of the zone plan (largest first), each at the nearest ordinary street
    point to the centre of its largest box; the Pay 'n' Spray garages."""
    from saearth.model import coords
    from saearth.scm import jobpatch as jp

    streets = _street_points(road_graph)
    hospitals = []
    for site in getattr(restarts, "hospitals", ()) if restarts is not None else ():
        if site.how == "start":
            continue
        door = (float(site.x), float(site.y), float(site.z))
        stop = _nearest(streets, site.x, site.y) or (site.x, site.y)
        drop = (stop[0], stop[1], float(ground(stop[0], stop[1])) + CAR_CLEARANCE_M)
        hospitals.append(jp.Hospital(drop, door))
    dests = []
    if zone_plan is not None:
        boxes: dict[str, list] = {}
        for z in zone_plan.zones:
            boxes.setdefault(z.district, []).append(z)
        ranked = []
        for d in zone_plan.districts:
            if d.source != "mapped" or d.id not in boxes:
                continue
            area = sum((z.x2 - z.x1) * (z.y2 - z.y1) for z in boxes[d.id])
            ranked.append((-area, d.id, d))
        seen = set()
        for _, _, d in sorted(ranked, key=lambda t: (t[0], t[1])):
            name = _fxt_name(d.name)
            if name is None or name.lower() in seen:
                continue
            big = max(boxes[d.id], key=lambda z: ((z.x2 - z.x1) * (z.y2 - z.y1), z.id))
            stop = _nearest(streets, (big.x1 + big.x2) / 2, (big.y1 + big.y2) / 2)
            if stop is None:
                continue
            seen.add(name.lower())
            z = float(ground(stop[0], stop[1])) + CAR_CLEARANCE_M
            dests.append(jp.Destination(name, stop[0], stop[1], z))
    sprays = []
    for g in garages or ():
        if "spray" in g.service:
            sprays.append(
                ((g.corner[0] + g.front[0]) / 2, (g.corner[1] + g.front[1]) / 2, g.corner[2])
            )
    half = coords.CORE_HALF_M - 50.0
    labels = frozenset(z.label for z in zone_plan.zones) if zone_plan is not None else frozenset()
    return jp.JobMapData(
        hospitals=tuple(hospitals),
        destinations=tuple(dests),
        sprays=tuple(sprays),
        box=(-half, half, -half, half),
        model_table=model_table,
        zone_labels=labels,
    )


class StoryContext:
    """What the map's own missions need from the build besides the override log."""

    def __init__(
        self,
        base: Any = None,
        zone_plan: Any = None,
        contacts: Any = (),
        places: Any = (),
        start: Any = None,
        chain: Any = (),
        city: Any = None,
        shop_doors: Any = None,
    ) -> None:
        self.base = dict(base or {})
        self.zone_plan = zone_plan
        self.contacts = list(contacts)
        self.places = list(places)
        self.start = start
        self.chain = list(chain)
        self.city = city
        """The map's own name (its recipe name) for the opening's {city}."""
        self.shop_doors = None if shop_doors is None else list(shop_doors)
        """The build's shop doors (``ShopDoor``): an errand's blip goes to the outside
        of the door of its shop; None (no shop stage): errands use their own point."""


def story_context(map_entry, zone_plan, start, edits, shop_doors=None):
    """The generated story, contacts and places of a map entry (none without one)."""
    if map_entry is None:
        return StoryContext(zone_plan=zone_plan, start=start, shop_doors=shop_doors)
    from saearth.api.story import generated_story
    from saearth.generate import story_places as sp

    story = generated_story(map_entry) or {}
    contacts, places = [], []
    path = map_entry.model_dir / "story_places.json"
    if path.is_file():
        import json

        doc = json.loads(path.read_text(encoding="utf-8"))
        places = list(doc.get("places", ()))
        base = [
            sp.Contact(str(c["id"]), str(c["name"]), str(c["role"]), int(c["model"]),
                       str(c["place"]), str(c["zone"]))
            for c in doc.get("contacts", ())
        ]  # fmt: skip
        contacts = [c.to_json() for c in sp.effective_contacts(base, list(edits))]
    return StoryContext(
        base=story.get("missions", {}),
        zone_plan=zone_plan,
        contacts=contacts,
        places=places,
        start=start,
        chain=story.get("chain", ()),
        city=map_entry.recipe.name,
        shop_doors=shop_doors,
    )


def _opening(docs, story, compiled_ids):
    from saearth.generate.story import opening_boxes

    district = None
    if story.zone_plan is not None and story.start is not None:
        x, y = float(story.start[0]), float(story.start[1])
        inside = [z for z in story.zone_plan.zones if z.x1 <= x <= z.x2 and z.y1 <= y <= z.y2]
        if inside:
            district = min(inside, key=lambda z: ((z.x2 - z.x1) * (z.y2 - z.y1), z.id)).name
    order = [c["id"] for c in story.chain if c["id"] in compiled_ids]
    order += sorted(
        (k for k in compiled_ids if k not in order), key=lambda k: int(docs[k].get("number", 0))
    )
    first = next((k for k in order if not docs[k].get("unlocks_after")), None)
    contact = place = None
    if first is not None:
        doc = docs[first]
        c = next((c for c in story.contacts if c["id"] == doc.get("contact")), None)
        p = next(
            (p for p in story.places if p["id"] == (doc.get("start") or {}).get("place")), None
        )
        contact = c["name"] if c else None
        place = (p.get("name") or p.get("label")) if p else None
    return opening_boxes(district, contact, place, story.city)


SHOP_DOOR_REACH_M = 300.0
"""An errand's shop: the door made for its spot, else the nearest door of that kind
of shop this close to its point."""


def _shop_finder(doors):
    """``shop_at(service, pick, x, y)`` over the build's doors (None: no door stage,
    then the errand's own point stands)."""
    if doors is None:
        return None

    def shop_at(service, pick, x, y):
        same = [d for d in doors if d.service == service]
        exact = [d for d in same if pick and d.pick_id == pick]
        near = sorted(
            (d for d in same if (d.exit_x - x) ** 2 + (d.exit_y - y) ** 2 <= SHOP_DOOR_REACH_M**2),
            key=lambda d: ((d.exit_x - x) ** 2 + (d.exit_y - y) ** 2, d.pick_id),
        )
        found = (exact or near or [None])[0]
        if found is None:
            return None
        return float(found.exit_x), float(found.exit_y), float(found.exit_z)

    return shop_at


def _intro(contact, place, city=None):
    """The help line that introduces a contact when their first mission appears."""
    from saearth.generate import story as gs

    raw = gs.templates()["briefings"]["contact_help"]
    text = (
        str(gs._pick(raw, contact or "", place or "", "intro"))
        if isinstance(raw, list)
        else str(raw)
    )
    blanks = {
        "contact": (gs.plain_name(contact), "Someone"),
        "place": (gs.plain_name(place), "their place"),
        "city": (gs.city_name(city), "this town"),
    }
    return gs.fill(text, blanks, gs.MAX_HELP)


@dataclass(frozen=True)
class RecruitingRoute:
    """Recruiting on the compiled story's main route (``recruiting_route``)."""

    end: str | None
    """The story's end: its last finale, else its last mission; None without missions."""
    required: tuple[str, ...]
    """The missions a player must pass to reach the end, in play order."""
    respect: int
    """The respect those missions give in the compiled script."""

    @property
    def opens(self) -> bool:
        """Whether a player who plays only the main route can recruit before the end."""
        from saearth.generate.story import RECRUITING_OPENS_AT

        return self.end is None or self.respect >= RECRUITING_OPENS_AT


def recruiting_route(entries, templates, first=()) -> RecruitingRoute:
    """Recruiting on the main route of compiled story missions (``entries``, as
    ``story_entries`` returns them; side jobs are ignored): what the end waits for in the
    compiled script, after missions left out at build time passed their waits on, and the
    respect those missions really award. ``templates`` gives each mission id its template
    (for the finale and the errands), ``first`` the generated chain order."""
    from saearth.generate import story as gs
    from saearth.scm import storymissions as sm

    own = {e.id: e for e in entries if e.place_trigger is not None}
    graph = {
        k: {
            "template": str(templates.get(k, "custom")),
            "unlocks_after": list(e.place_trigger.after),
            "number": e.number,
        }
        for k, e in sorted(own.items())
    }
    end, required = gs.required_route(graph, sm.story_order(graph, list(first)))
    return RecruitingRoute(end, tuple(required), sum(int(own[k].respect) for k in required))


def _keep_recruiting(docs, chain, base, compiled_by, compile_one) -> list[str]:
    """Recruiting stays open on the compiled main route (the owner's rule: side missions
    stay optional, recruiting respect is guaranteed on the way to the finale). Missions
    left out at build time, removed or moved by hand, or a reward edit that dropped the
    respect can take it off that route; then the first required generated mission that
    can carry it (``first_gang_mission``'s rule) gets it again, and ``compiled_by`` is
    updated. A reward whose respect was set by hand is never changed. Returns build
    notes in plain words."""
    from saearth.generate import story as gs

    if not base:
        return []
    templates = {k: str(d.get("template", "custom")) for k, d in docs.items()}
    entries = [compiled_by[k].entry for k in sorted(compiled_by) if compiled_by[k].entry]
    route = recruiting_route(entries, templates, chain)
    if route.opens:
        return []
    promised = templates.get(str(route.end)) == "finale" or any(
        isinstance(d.get("reward"), dict) and d["reward"].get("respect") for d in base.values()
    )
    if not promised:
        return []
    where = "the finale" if templates.get(str(route.end)) == "finale" else "the story's end"

    def free(mid: str) -> bool:
        reward = docs[mid].get("reward")
        if mid not in base:
            return False
        if isinstance(reward, dict) and "respect" in reward:
            return reward == base[mid].get("reward")
        return True

    table = gs.templates()
    points = int(table["rules"]["respect"]["first_gang_mission"])
    chosen = gs.recruiting_recipient(docs, [m for m in route.required if free(m)], table)
    if chosen is not None:
        reward = dict(docs[chosen].get("reward") or {})
        reward["respect"] = max(int(reward.get("respect", 0) or 0), points)
        compiled = compile_one({**docs[chosen], "reward": reward})
        if compiled.entry is not None:
            compiled_by[chosen] = compiled
            title = docs[chosen].get("title") or chosen
            return [
                f'missions: "{title}" gives {points} respect, so that recruiting opens on '
                f"the missions a player must do before {where}."
            ]
    return [
        f"missions: recruiting does not open on the missions a player must do before "
        f"{where}: none of them can give the respect (they are errands, made by hand or "
        "have respect set by hand). Players can recruit only after optional missions, "
        "if at all."
    ]


def story_entries(edits, ground, half: float = 2950.0, story=None, points=None, water=None):
    """(entries, notes, opening): the map's own mission documents compiled (docs/spikes/56
    D3, 68): the generated story with the override log replayed over it. ``points``
    (``clearglue.MissionPoints``): every point of a mission moves clear of the drawn
    solids first (validation D1: a pickup on a porch stair)."""
    from saearth.scm import storymissions as sm

    story = story or StoryContext()
    docs = sm.effective_missions(story.base, list(edits))
    numbers = {k: int(v.get("number", 0)) for k, v in docs.items()}
    chain = [c["id"] for c in story.chain]
    order = sm.story_order(docs, chain)
    names = {c["id"]: c.get("name") for c in story.contacts}
    icons = sm.contact_icons(docs, names, chain)
    places = {p["id"]: (p.get("name") or p.get("label")) for p in story.places}
    # A contact is introduced by a help line when their first mission appears, except
    # the story's first contact (the opening's last box does that).
    intros = {}
    seen_contacts = set()
    for k, mid in enumerate(order):
        cid = docs[mid].get("contact")
        if not cid or cid in seen_contacts:
            continue
        seen_contacts.add(cid)
        if k:
            place = places.get(str((docs[mid].get("start") or {}).get("place") or ""))
            intros[mid] = _intro(names.get(cid), place, story.city)
    shop_at = _shop_finder(story.shop_doors)
    wars = sorted(
        numbers[k]
        for k, d in docs.items()
        if any(o.get("type") == "take_over_zone" for o in d.get("objectives", ()))
    )
    zones = story.zone_plan.zones if story.zone_plan is not None else ()
    zone_at = sm.zone_finder(zones)
    models = {c["id"]: int(c["model"]) for c in story.contacts}
    settle_notes = []
    if points is not None:
        for mid in sorted(docs):
            if not sm.validate_mission(docs[mid], half=half, check_refs=False):
                docs[mid], moved = points.settle(docs[mid], zone_at)
                settle_notes += moved

    def compile_one(doc):
        return sm.compile_mission(
            doc, ground=ground, half=half, numbers=numbers, zone_at=zone_at,
            war_numbers=wars, contacts=models, contact_icons=icons, shop_at=shop_at,
            intro=intros.get(str(doc["id"])), water=water,
        )  # fmt: skip

    compiled_by = {mid: compile_one(docs[mid]) for mid in sorted(docs)}
    # A mission left out at build time (an errand whose shop this build has no door
    # for, say) passes its wait on, so the chain after it stays whole; those missions
    # are compiled again with their new waits.
    while True:
        ok_ids = {k for k, c in compiled_by.items() if c.entry is not None}
        moved = sm.pass_on_waits(docs, ok_ids)
        moved = {k: v for k, v in moved.items() if v != docs[k].get("unlocks_after")}
        if not moved:
            break
        for mid, after in moved.items():
            docs[mid] = {**docs[mid], "unlocks_after": after}
            compiled_by[mid] = compile_one(docs[mid])
    # A cycle has no first playable mission. Reject instead of silently shipping
    # unreachable contacts. The compiled chain already bypasses omitted shops.
    waiting = set(ok_ids)
    while waiting:
        available = {
            k for k in waiting if not waiting.intersection(docs[k].get("unlocks_after", ()))
        }
        if not available:
            raise ValueError("Circular mission prerequisites: " + ", ".join(sorted(waiting)))
        waiting -= available

    recruiting = _keep_recruiting(docs, chain, story.base, compiled_by, compile_one)
    entries, notes, ok = [], [f"missions: {n}" for n in settle_notes], set()
    for mid in sorted(docs):
        compiled = compiled_by[mid]
        if compiled.entry is None:
            notes.append(f"missions: {mid} left out: " + " ".join(compiled.problems))
            continue
        entries.append(compiled.entry)
        ok.add(mid)
        notes += [f"missions: {n}" for n in compiled.notes]
    generated = sum(1 for k in ok if k in story.base)
    notes.append(
        f"missions: {len(ok)} compiled ({generated} generated, {len(ok) - generated} by hand)"
    )
    if story.base and not any(docs[k].get("template") == "finale" for k in ok):
        notes.append(
            "missions: no playable finale. Check contacts, open ground and rival districts."
        )
    notes += recruiting
    opening = _opening(docs, story, ok) if ok else ()
    return entries, notes, opening
