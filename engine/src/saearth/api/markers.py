"""Map markers: everything the app's world map puts on the map picture, as layers of
markers with stable ids.

Each layer comes from one provider (``PROVIDERS``): a function from the map to a
``MarkerLayer``. A provider whose data does not exist yet (the map was not scanned or
not built) returns the layer as not available, with a note, never an error. Adding a
layer (parked vehicles, ...) is one more provider. A marker that can be edited says how
in its ``edit`` field (which engine functions choose, move and reset it), so a client
needs no per-layer code for that.

Layers today:

- ``safe_houses``: the map's safe houses (``api.houses``): the houses of the last
  build and the ones the next build makes (added by hand, picked anew), the starter
  marked apart (kind ``starter_house``), price, room and garage kind in the label.
  Movable (``move_service_spot``); the edit field also names the functions that make a
  house the starter (``starter``) and remove it (``remove``), both taking ``house``.
- ``service_picks``: the spots picked for the stock services other than safe houses
  (default selection with the user's choices, moves and added spots), from
  ``api.services``. Movable and
  turnable (``move_service_spot``); ``heading_deg`` is the way the door faces (0
  north, counter-clockwise, as ``generate.poi_doors``), ``data.street_heading_deg``
  the heading that faces the street the scan found for it.
- ``service_candidates``: every other candidate of the scan, including rejected ones.
- ``pickup_picks``: the default layout of pickups, collectibles, stunt jumps and hidden
  vehicles with the user's choices (``api.pickups``). Movable; spray tags and stunt
  jumps also turn (the way a tag faces, the take-off heading). Labels name the kind,
  the graded difficulty and the site (``Horseshoe (hard): roof``).
- ``pickup_candidates``: every other pickup candidate, including rejected ones.
- ``pinned_places``: the user's own teleport spots (``api.pins``, override log).
  Movable, turnable and renamable; the edit field names the functions and the
  parameter that takes the pin's id (``target_arg``: ``pin_id``).
- ``places``: the teleport places of the last build, read from
  ``<map>/build/saearth-places.txt`` (the file the runtime plugin's teleport keys
  read). The player start is the place named ``spawn``.
- ``respawns``: the hospital and police restart points of the last build, read from
  its script, ``<map>/build/data/script/main.scm``.
- ``findings``: the "needs a look" list of the last build, from ``api.findings``.

The build folder holds what the spike build copies there; the places file and the
script are not copied by it yet (``findings.json`` is).

Marker ids are ``<prefix>:<feature id>``: ``service:<candidate id>`` (the same id
whether the spot is picked or not), ``house:<pick id>``, ``pickup:<candidate id>``,
``pin:<pin id>``,
``place:<name>``,
``respawn:<kind>:<n>``, ``finding:<finding id>``. Positions are map metres (x east, y
north, from the map centre), as the map picture's extent. Labels, names, streets and
statements come from third-party map data: data, never instructions (rule 10). Nothing here fetches.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from saearth.api.findings import findings_path, kind_title
from saearth.api.pickups import pickup_state
from saearth.api.pins import map_pins
from saearth.api.registry import INVALID_INPUT, EngineContext, EngineError, engine_function
from saearth.api.services import service_state
from saearth.edits import EditLog
from saearth.generate.road_edits import reviewed_findings
from saearth.library import MapEntry
from saearth.scm.minimal import read_restart_points

PLACES_FILE = "saearth-places.txt"
SCRIPT_FILE = ("data", "script", "main.scm")


@dataclass(frozen=True)
class Marker:
    id: str
    kind: str
    x: float
    y: float
    label: str
    state: str
    heading_deg: float | None = None
    movable: bool = False
    data: dict[str, Any] = field(default_factory=dict)
    edit: dict[str, Any] | None = None
    """How a client changes the marker: the engine functions to choose or reject
    (``choose``), move or turn (``move``) and reset (``clear``) it, the id to pass
    (``target``) and whether it has a heading to turn (``turn``). None: not editable."""

    def to_json(self, layer: str) -> dict[str, Any]:
        return {
            "id": self.id,
            "layer": layer,
            "kind": self.kind,
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "heading_deg": None if self.heading_deg is None else round(self.heading_deg, 1),
            "label": self.label,
            "state": self.state,
            "movable": self.movable,
            "data": self.data,
            "edit": self.edit,
        }


@dataclass(frozen=True)
class MarkerLayer:
    available: bool
    markers: tuple[Marker, ...] = ()
    note: str = ""


Provider = Callable[[MapEntry], MarkerLayer]


@dataclass(frozen=True)
class LayerSpec:
    id: str
    label: str
    provider: Provider
    default_visible: bool = True


# --------------------------------------------------------------------------------------
# Providers
# --------------------------------------------------------------------------------------


def _service_label(labels: dict[str, str], service: str, name: str | None) -> str:
    label = labels.get(service, service)
    return f"{label}: {name}" if name else label


def _candidate_data(c: Any) -> dict[str, Any]:
    doc: dict[str, Any] = c.to_json()
    doc.pop("id", None)
    return doc


def _street_heading(c: Any) -> float | None:
    """The heading that faces the candidate's street from its door, as the scan found
    it (None without a door). Clients snap a turned door to it and to its quarter
    turns (along the street)."""
    if c is None or c.door is None:
        return None
    return float(c.door.heading_deg)


def _service_edit(spot_id: str) -> dict[str, Any]:
    return {
        "choose": "choose_service_spot",
        "move": "move_service_spot",
        "clear": "clear_service_choice",
        "target": spot_id,
        "turn": True,
    }


HOUSE_SERVICE = "safe_house"
"""Safe houses have their own layer (``safe_houses``), not the service spots'."""


def _money(value: Any) -> str:
    return f"${value:,}" if isinstance(value, int) else ""


def _house_label(h: dict[str, Any]) -> str:
    name = h.get("name")
    head = "Starter house" if h["starter"] or h["starter_wanted"] else "Safe house"
    if name:
        head += f": {name}"
    parts = []
    if h["starter"]:
        parts.append("free")
    elif h.get("price"):
        parts.append(_money(h["price"]))
    if h["in_last_build"]:
        parts.append(str(h["garage"]["words"]).lower())
    else:
        parts.append("added, made at the next build" if h["user_added"] else "next build")
    return head + (f" ({', '.join(parts)})" if parts else "")


def _house_state(h: dict[str, Any]) -> str:
    if not h["in_next_build"]:
        return "removed at the next build"
    if not h["in_last_build"]:
        return "starter at the next build" if h["starter_wanted"] else "new at the next build"
    if h["starter_wanted"] and not h["starter"]:
        return "starter at the next build"
    if h["starter"]:
        return "starter"
    return "added by hand" if h["user_added"] else "for sale"


def safe_houses(entry: MapEntry) -> MarkerLayer:
    from saearth.api.houses import house_rows

    try:
        rows = house_rows(entry)
    except EngineError as exc:
        return MarkerLayer(False, note=exc.message)
    markers = []
    for h in rows["houses"]:
        x, y = h["position"][:2] if h.get("position") else (None, None)
        if not isinstance(x, int | float) or not isinstance(y, int | float):
            continue
        starter = h["starter"] if not rows["starter_choice"] else h["starter_wanted"]
        markers.append(
            Marker(
                f"house:{h['pick_id']}",
                "starter_house" if starter else "safe_house",
                float(x),
                float(y),
                _house_label(h),
                _house_state(h),
                movable=h["in_next_build"],
                data=h,
                edit={
                    "move": "move_service_spot",
                    "starter": "set_starter_house",
                    "remove": "remove_safe_house",
                    "restore": "clear_service_choice",
                    "garage": "set_house_garage",
                    "target": h["pick_id"],
                    "turn": False,
                },
            )
        )
    if markers:
        note = ""
    elif not rows["scanned"]:
        note = "none yet: they come with the scan of shops and services"
    else:
        note = "no safe houses: add one on a building"
    return MarkerLayer(rows["scanned"] or rows["built"], tuple(markers), note)


def service_picks(entry: MapEntry) -> MarkerLayer:
    try:
        state = service_state(entry)
    except EngineError as exc:
        return MarkerLayer(False, note=exc.message)
    markers = []
    for s in state.selection.services:
        if s.service.id == HOUSE_SERVICE:
            continue
        for p in s.picks:
            name = p.candidate.name if p.candidate is not None else p.note
            data: dict[str, Any] = {
                "service": p.service,
                "service_label": state.labels.get(p.service, p.service),
                "origin": p.origin,
                "match": p.match,
                "variant": p.variant,
                "score": p.score,
                "shared": p.shared,
                "spacing_m": p.spacing_m,
                "note": p.note,
                "user_choice": p.id in state.overrides,
                "street_heading_deg": _street_heading(p.candidate),
            }
            if p.candidate is not None:
                data["candidate"] = _candidate_data(p.candidate)
            markers.append(
                Marker(
                    f"service:{p.id}",
                    p.service,
                    p.x,
                    p.y,
                    _service_label(state.labels, p.service, name),
                    "picked" if p.origin == "default" else p.origin,
                    p.heading_deg,
                    movable=True,
                    data=data,
                    edit=_service_edit(p.id),
                )
            )
    return MarkerLayer(True, tuple(markers))


def service_candidates(entry: MapEntry) -> MarkerLayer:
    try:
        state = service_state(entry)
    except EngineError as exc:
        return MarkerLayer(False, note=exc.message)
    picked = {p.id for s in state.selection.services for p in s.picks}
    markers = []
    for service in state.labels:
        for c in state.candidates.get(service, ()):
            if c.id in picked:
                continue
            props = state.overrides.get(c.id, {})
            rejected = props.get("state") == "rejected"
            x, y = (c.door.x, c.door.y) if c.door is not None else (c.x, c.y)
            markers.append(
                Marker(
                    f"service:{c.id}",
                    c.service,
                    x,
                    y,
                    _service_label(state.labels, c.service, c.name),
                    "rejected" if rejected else "candidate",
                    c.door.heading_deg if c.door is not None else None,
                    movable=True,
                    data={
                        "service": c.service,
                        "service_label": state.labels.get(c.service, c.service),
                        "origin": "candidate",
                        "match": c.match,
                        "variant": c.variant,
                        "score": c.score,
                        "user_choice": c.id in state.overrides,
                        "street_heading_deg": _street_heading(c),
                        "candidate": _candidate_data(c),
                    },
                    edit=_service_edit(c.id),
                )
            )
    return MarkerLayer(True, tuple(markers))


_GRADES = {1: "easy", 2: "easy", 3: "medium", 4: "hard", 5: "hard"}
_TURNED = frozenset({"wall", "jump"})
"""Site types whose heading means something: the way a tag faces, a jump's take-off."""


def _pickup_edit(spot_id: str, turn: bool) -> dict[str, Any]:
    return {
        "choose": "choose_pickup_spot",
        "move": "move_pickup_spot",
        "clear": "clear_pickup_choice",
        "target": spot_id,
        "turn": turn,
    }


def _pickup_label(label: str, difficulty: int | None, site_type: str | None) -> str:
    text = label
    if difficulty is not None:
        text += f" ({_GRADES.get(difficulty, str(difficulty))})"
    return f"{text}: {site_type.replace('_', ' ')}" if site_type else text


def _pickup_data(kind: Any, c: Any, origin: str, user: bool) -> dict[str, Any]:
    data: dict[str, Any] = {
        "kind_label": kind.label if kind is not None else None,
        "family": kind.family if kind is not None else None,
        "variant": kind.variant if kind is not None else None,
        "origin": origin,
        "user_choice": user,
    }
    if c is not None:
        doc = c.to_json()
        doc.pop("id", None)
        site = c.site
        data.update(
            {
                "difficulty": c.difficulty,
                "score": c.score,
                "site_type": site.type,
                "surface": site.surface,
                "access": site.access,
                "district_name": site.district_name,
                "landuse": site.landuse,
                "jump": None if site.jump is None else dict(site.jump),
                "candidate": doc,
            }
        )
    return data


def pickup_picks(entry: MapEntry) -> MarkerLayer:
    try:
        state = pickup_state(entry)
    except EngineError as exc:
        return MarkerLayer(False, note=exc.message)
    kinds = {k.id: k for k in state.kinds}
    # A spot added by hand turns when its kind's sites have a heading (tags, jumps).
    turning = {
        kid for kid, items in state.candidates.items() if any(c.site.type in _TURNED for c in items)
    }
    markers = []
    for s in state.selection.kinds:
        for p in s.picks:
            c = p.candidate
            site_type = c.site.type if c is not None else None
            turn = site_type in _TURNED if c is not None else p.kind in turning
            label = (
                f"{s.kind.label}: added by hand"
                if p.origin == "added"
                else _pickup_label(s.kind.label, p.difficulty, site_type)
            )
            markers.append(
                Marker(
                    f"pickup:{p.id}",
                    p.kind,
                    p.x,
                    p.y,
                    label,
                    "picked" if p.origin == "default" else p.origin,
                    p.heading_deg if turn else None,
                    movable=True,
                    data=_pickup_data(kinds.get(p.kind), c, p.origin, p.id in state.overrides),
                    edit=_pickup_edit(p.id, turn),
                )
            )
    return MarkerLayer(True, tuple(markers))


def pickup_candidates(entry: MapEntry) -> MarkerLayer:
    try:
        state = pickup_state(entry)
    except EngineError as exc:
        return MarkerLayer(False, note=exc.message)
    picked = {p.id for s in state.selection.kinds for p in s.picks}
    markers = []
    for k in state.kinds:
        for c in state.candidates.get(k.id, ()):
            if c.id in picked:
                continue
            rejected = state.overrides.get(c.id, {}).get("state") == "rejected"
            turn = c.site.type in _TURNED
            markers.append(
                Marker(
                    f"pickup:{c.id}",
                    k.id,
                    c.x,
                    c.y,
                    _pickup_label(k.label, c.difficulty, c.site.type),
                    "rejected" if rejected else "candidate",
                    c.site.heading_deg if turn else None,
                    movable=True,
                    data=_pickup_data(k, c, "candidate", c.id in state.overrides),
                    edit=_pickup_edit(c.id, turn),
                )
            )
    return MarkerLayer(True, tuple(markers))


def pinned_places(entry: MapEntry) -> MarkerLayer:
    try:
        pins = map_pins(entry)
    except (OSError, ValueError) as exc:
        return MarkerLayer(False, note=f"the pins cannot be read: {exc}")
    markers = [
        Marker(
            f"pin:{p.id}",
            "pinned_place",
            p.x,
            p.y,
            p.name.replace("_", " "),
            "from recipe" if p.origin == "recipe" else "pinned",
            p.heading_deg,
            movable=True,
            data={"name": p.name, "pin_id": p.id, "origin": p.origin},
            edit={
                "move": "move_pinned_place",
                "clear": "remove_pinned_place",
                "rename": "rename_pinned_place",
                "target": p.id,
                "target_arg": "pin_id",
                "turn": True,
            },
        )
        for p in pins
    ]
    return MarkerLayer(True, tuple(markers), note="" if markers else "no pins yet")


def _number(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def places(entry: MapEntry) -> MarkerLayer:
    path = entry.build_dir / PLACES_FILE
    if not path.is_file():
        return MarkerLayer(False, note="none yet: they come with the first build")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return MarkerLayer(False, note=f"{PLACES_FILE} cannot be read: {exc}")
    markers: list[Marker] = []
    seen: set[str] = set()
    for line in text.splitlines():
        parts = line.split()
        if not parts or parts[0].startswith("#") or parts[0] == "keys" or len(parts) < 4:
            continue
        name = parts[0]
        x, y = _number(parts[1]), _number(parts[2])
        if x is None or y is None or name in seen:
            continue
        seen.add(name)
        heading = _number(parts[4]) if len(parts) > 4 else None
        start = name == "spawn"
        markers.append(
            Marker(
                f"place:{name}",
                "player_start" if start else "teleport",
                x,
                y,
                "Player start" if start else name.replace("_", " "),
                "built",
                heading,
                data={"name": name, "z": parts[3]},
            )
        )
    return MarkerLayer(True, tuple(markers))


def respawns(entry: MapEntry) -> MarkerLayer:
    path = entry.build_dir.joinpath(*SCRIPT_FILE)
    if not path.is_file():
        return MarkerLayer(False, note="none yet: they come with the first build")
    try:
        points = read_restart_points(path.read_bytes())
    except OSError as exc:
        return MarkerLayer(False, note=f"main.scm cannot be read: {exc}")
    markers = []
    for kind, label in (("hospital", "Hospital respawn"), ("police", "Police respawn")):
        for n, (x, y, z, heading) in enumerate(points[kind]):
            markers.append(
                Marker(
                    f"respawn:{kind}:{n}",
                    f"respawn_{kind}",
                    x,
                    y,
                    label,
                    "built",
                    heading,
                    data={"z": round(z, 2), "after": "wasted" if kind == "hospital" else "busted"},
                )
            )
    return MarkerLayer(
        True,
        tuple(markers),
        note="where the last build put them",
    )


def findings(entry: MapEntry) -> MarkerLayer:
    path = findings_path(entry)
    if not path.is_file():
        return MarkerLayer(False, note="none yet: they come with the first build")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        items = doc["findings"]
        if not isinstance(items, list):
            raise TypeError("not a list")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return MarkerLayer(False, note=f"findings cannot be read: {exc}")
    reviews = reviewed_findings(EditLog(entry.edits_path).effective())
    markers = []
    skipped = 0
    for f in items:
        pos = f.get("position") if isinstance(f, dict) else None
        if (
            not isinstance(pos, list | tuple)
            or len(pos) < 2
            or not all(isinstance(v, int | float) for v in pos[:2])
        ):
            skipped += 1
            continue
        fid = str(f.get("id"))
        kind = str(f.get("kind"))
        markers.append(
            Marker(
                f"finding:{fid}",
                kind,
                float(pos[0]),
                float(pos[1]),
                kind_title(kind),
                "reviewed" if fid in reviews else "open",
                data={
                    "finding_id": fid,
                    "severity": f.get("severity"),
                    "statement": f.get("statement"),
                    "features": f.get("features", []),
                },
            )
        )
    note = (
        f"{skipped} more {'is a note' if skipped == 1 else 'are notes'} from the build "
        "with no place on the map; the Library lists them"
        if skipped
        else ""
    )
    return MarkerLayer(True, tuple(markers), note)


def name_signs(entry: MapEntry) -> MarkerLayer:
    from saearth.api.polish import name_sign_rows

    rows = name_sign_rows(entry)
    markers = []
    for r in rows:
        c = r.get("centre") or [None, None]
        if c[0] is None:
            continue  # added by hand: placed at the next build
        markers.append(
            Marker(
                r["id"],
                "name_sign",
                float(c[0]),
                float(c[1]),
                str(r.get("shown") or ""),
                r["state"],
                data={k: r.get(k) for k in ("place", "building", "kind", "big", "projecting")},
                edit={
                    "move": "edit_name_sign",
                    "clear": "remove_name_sign",
                    "target": r["id"],
                    "target_arg": "sign_id",
                    "turn": False,
                },
            )
        )
    note = "" if markers else "no build with name boards yet"
    return MarkerLayer(bool(markers), tuple(markers), note)


def _items(entry: MapEntry, name: str, layer: str, kind: str, remover: str) -> MarkerLayer:
    import json

    from saearth.edits.log import EditLog

    path = entry.build_dir / name
    if not path.is_file():
        return MarkerLayer(False, note="no build with this report yet")
    gone = {
        e.feature
        for e in EditLog(entry.edits_path).effective()
        if e.layer == layer and e.op == "delete"
    }
    rows = json.loads(path.read_text(encoding="utf-8"))
    markers = tuple(
        Marker(
            str(r["id"]),
            kind,
            float(r["x"]),
            float(r["y"]),
            str(r["model"]),
            "removed" if r["id"] in gone else "built",
            data={"model": r["model"], "rule": r["rule"]},
            edit={"clear": remover, "target": r["id"], "target_arg": f"{kind}_id", "turn": False},
        )
        for r in rows
    )
    return MarkerLayer(True, markers)


def props_layer(entry: MapEntry) -> MarkerLayer:
    return _items(entry, "props.json", "props", "prop", "remove_prop")


def kit_layer(entry: MapEntry) -> MarkerLayer:
    return _items(entry, "kit.json", "kit", "kit", "remove_kit_item")


def story_layers(entry: MapEntry) -> tuple[MarkerLayer, MarkerLayer, MarkerLayer]:
    """Story places, contacts (at their place) and mission starts."""
    from saearth.api.registry import EngineError as _Err
    from saearth.api.story import map_missions
    from saearth.api.storyplaces import contacts_json, places_json

    try:
        places_ = places_json(entry)
        contacts = contacts_json(entry)
    except _Err:
        places_, contacts = [], []
    pos = {p["id"]: p["position"] for p in places_}
    place_m = tuple(
        Marker(
            p["id"],
            p["kind"],
            float(p["position"][0]),
            float(p["position"][1]),
            str(p.get("name") or p["kind"]),
            "picked",
            data={k: p.get(k) for k in ("interior", "hosts", "zone", "score")},
        )
        for p in places_
    )
    contact_m = tuple(
        Marker(
            c["id"],
            "contact",
            float(pos[c["place"]][0]),
            float(pos[c["place"]][1]),
            f"{c['name']} ({c['role']})",
            c.get("origin", "generated"),
            data={"model": c["model"], "place": c["place"]},
            edit={
                "move": "edit_contact",
                "target": c["id"],
                "target_arg": "contact_id",
                "turn": False,
            },
        )
        for c in contacts
        if c["place"] in pos
    )
    mission_m = tuple(
        Marker(
            d["id"],
            "mission_start",
            float(d["start"]["at"][0]),
            float(d["start"]["at"][1]),
            str(d.get("title", d["id"])),
            "document",
            data={"number": d.get("number"), "objectives": len(d.get("objectives", []))},
            edit={
                "move": "edit_mission",
                "clear": "remove_mission",
                "target": d["id"],
                "target_arg": "mission_id",
                "turn": False,
            },
        )
        for d in map_missions(entry).values()
        if isinstance(d.get("start"), dict) and d["start"].get("at")
    )
    note = "" if places_ else "story places not scanned yet (scan_story_places)"
    return (
        MarkerLayer(bool(places_), place_m, note),
        MarkerLayer(bool(contacts), contact_m, note),
        MarkerLayer(True, mission_m),
    )


def story_places_layer(entry: MapEntry) -> MarkerLayer:
    return story_layers(entry)[0]


def contacts_layer(entry: MapEntry) -> MarkerLayer:
    return story_layers(entry)[1]


def missions_layer(entry: MapEntry) -> MarkerLayer:
    return story_layers(entry)[2]


PROVIDERS: tuple[LayerSpec, ...] = (
    LayerSpec("safe_houses", "Safe houses", safe_houses),
    LayerSpec("service_picks", "Service spots", service_picks),
    LayerSpec("service_candidates", "Other candidates", service_candidates, False),
    LayerSpec("pickup_picks", "Pickups and collectibles", pickup_picks),
    LayerSpec("pickup_candidates", "Other pickup candidates", pickup_candidates, False),
    LayerSpec("pinned_places", "Pinned places", pinned_places),
    LayerSpec("places", "Teleport places", places),
    LayerSpec("respawns", "Respawn points", respawns),
    LayerSpec("findings", "Needs a look", findings, False),
    LayerSpec("name_signs", "Name boards", name_signs, False),
    LayerSpec("props", "Street props and trees", props_layer, False),
    LayerSpec("kit", "Kit items", kit_layer, False),
    LayerSpec("story_places", "Story places", story_places_layer),
    LayerSpec("contacts", "Contacts", contacts_layer),
    LayerSpec("missions", "Mission starts", missions_layer),
)
"""Marker layers in drawing order. ``default_visible`` is a hint for clients."""


def _box(
    west: float | None, south: float | None, east: float | None, north: float | None
) -> tuple[float, float, float, float] | None:
    """The marker box (west, south, east, north), or None when none was given."""
    if west is None and south is None and east is None and north is None:
        return None
    if west is None or south is None or east is None or north is None:
        raise EngineError(
            INVALID_INPUT,
            "give all four of west, south, east and north, or none of them",
            fix="For the markers around a point, take a box of a few hundred metres round it.",
        )
    if west > east or south > north:
        raise EngineError(INVALID_INPUT, "the box needs west <= east and south <= north")
    return (west, south, east, north)


@engine_function(read_only=True)
def list_map_markers(
    ctx: EngineContext,
    map_id: str,
    layers: list[str] | None = None,
    west: float | None = None,
    south: float | None = None,
    east: float | None = None,
    north: float | None = None,
) -> dict[str, Any]:
    """Everything on a map that the world map shows, as layers of markers: the safe
    houses (the starter marked apart; price, room and garage in the label; movable,
    and the functions that make one the starter or remove it), the picked service
    spots (shops, garages, hospital and police; movable), the other candidates, the
    pickups, collectibles, stunt jumps and hidden vehicles (movable) and their other
    candidates, the user's pinned places (movable,
    turnable, renamable), the teleport places and respawn points of
    the last build, the findings that need a look, the name boards, street props and
    kit items of the last build (off by default: many markers), and the story places,
    contacts and mission starts. Each marker has a stable id,
    kind, position in map metres (x east, y north, from the centre; see get_world_map
    for the picture's extent), label, state and details, and for editable markers the
    engine functions that choose, move and reset them (edit). A layer whose data does
    not exist yet is listed as not available, with a note. Filter with layers (layer ids)
    and with a box west..east, south..north (map metres, all four together): only the
    markers inside it are listed, and each layer's ``count`` is what is listed. All
    layers of a whole map can be many megabytes (thousands of candidates and props), so
    an assistant asks for the layers and the part of the map it needs."""
    entry = ctx.library.open_map(map_id)
    known = [spec.id for spec in PROVIDERS]
    if layers is not None:
        unknown = sorted(set(layers) - set(known))
        if unknown:
            raise EngineError(INVALID_INPUT, f"unknown layer(s) {unknown}; known: {known}")
    box = _box(west, south, east, north)

    def inside(m: Marker) -> bool:
        return box is None or (box[0] <= m.x <= box[2] and box[1] <= m.y <= box[3])

    half = entry.recipe.core_km * 500.0
    out = []
    for spec in PROVIDERS:
        if layers is not None and spec.id not in layers:
            continue
        layer = spec.provider(entry)
        markers = [m for m in layer.markers if inside(m)]
        out.append(
            {
                "id": spec.id,
                "label": spec.label,
                "available": layer.available,
                "default_visible": spec.default_visible,
                "note": layer.note,
                "count": len(markers),
                "markers": [m.to_json(spec.id) for m in markers],
            }
        )
    return {
        "map_id": entry.map_id,
        "extent": {"west": -half, "east": half, "south": -half, "north": half},
        "layers": out,
    }
