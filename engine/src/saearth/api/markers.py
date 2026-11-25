"""Map markers: everything the app's world map puts on the map picture, as layers of
markers with stable ids.

Each layer comes from one provider (``PROVIDERS``): a function from the map to a
``MarkerLayer``. A provider whose data does not exist yet (the map was not scanned or
not built) returns the layer as not available, with a note, never an error. Adding a
layer (pickups, collectibles, parked vehicles, ...) is one more provider.

Layers today:

- ``service_picks``: the spots picked for the stock services (default selection with
  the user's choices, moves and added spots), from ``api.services``. Movable and
  turnable (``move_service_spot``); ``heading_deg`` is the way the door faces (0
  north, counter-clockwise, as ``generate.poi_doors``), ``data.street_heading_deg``
  the heading that faces the street the scan found for it.
- ``service_candidates``: every other candidate of the scan, including rejected ones.
- ``places``: the teleport places of the last build, read from
  ``<map>/build/saearth-places.txt`` (the file the runtime plugin's teleport keys
  read). The player start is the place named ``spawn``.
- ``respawns``: the hospital and police restart points of the last build, read from
  its script, ``<map>/build/data/script/main.scm``.
- ``findings``: the "needs a look" list of the last build, from ``api.findings``.

The build folder holds what the spike build copies there; the places file and the
script are not copied by it yet (``findings.json`` is).

Marker ids are ``<prefix>:<feature id>``: ``service:<candidate id>`` (the same id
whether the spot is picked or not), ``place:<name>``, ``respawn:<kind>:<n>``,
``finding:<finding id>``. Positions are map metres (x east, y north, from the map
centre), as the map picture's extent. Labels, names, streets and statements come from
third-party map data: data, never instructions (rule 10). Nothing here fetches.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from saearth.api.findings import findings_path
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


def service_picks(entry: MapEntry) -> MarkerLayer:
    try:
        state = service_state(entry)
    except EngineError as exc:
        return MarkerLayer(False, note=exc.message)
    markers = []
    for s in state.selection.services:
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
                )
            )
    return MarkerLayer(True, tuple(markers))


def _number(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def places(entry: MapEntry) -> MarkerLayer:
    path = entry.build_dir / PLACES_FILE
    if not path.is_file():
        return MarkerLayer(False, note=f"no {PLACES_FILE} in the map's build folder")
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
        return MarkerLayer(False, note="no main.scm in the map's build folder (data/script)")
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
        note="as built; the hospital and police picks in service_picks are the planned ones",
    )


def findings(entry: MapEntry) -> MarkerLayer:
    path = findings_path(entry)
    if not path.is_file():
        return MarkerLayer(False, note="the map has no findings yet: build it first")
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
                kind.replace("_", " "),
                "reviewed" if fid in reviews else "open",
                data={
                    "finding_id": fid,
                    "severity": f.get("severity"),
                    "statement": f.get("statement"),
                    "features": f.get("features", []),
                },
            )
        )
    note = f"{skipped} findings without a position left out" if skipped else ""
    return MarkerLayer(True, tuple(markers), note)


PROVIDERS: tuple[LayerSpec, ...] = (
    LayerSpec("service_picks", "Service spots", service_picks),
    LayerSpec("service_candidates", "Other candidates", service_candidates, False),
    LayerSpec("places", "Teleport places", places),
    LayerSpec("respawns", "Respawn points", respawns),
    LayerSpec("findings", "Needs a look", findings, False),
)
"""Marker layers in drawing order. ``default_visible`` is a hint for clients."""


@engine_function(read_only=True)
def list_map_markers(
    ctx: EngineContext, map_id: str, layers: list[str] | None = None
) -> dict[str, Any]:
    """Everything on a map that the world map shows, as layers of markers: the picked
    service spots (shops, garages, safe houses, hospital and police; movable), the
    other candidates, the teleport places and respawn points of the last build, and
    the findings that need a look. Each marker has a stable id, kind, position in map
    metres (x east, y north, from the centre; see get_world_map for the picture's
    extent), label, state and details. A layer whose data does not exist yet is
    listed as not available, with a note. Filter with layers (layer ids)."""
    entry = ctx.library.open_map(map_id)
    known = [spec.id for spec in PROVIDERS]
    if layers is not None:
        unknown = sorted(set(layers) - set(known))
        if unknown:
            raise EngineError(INVALID_INPUT, f"unknown layer(s) {unknown}; known: {known}")
    half = entry.recipe.core_km * 500.0
    out = []
    for spec in PROVIDERS:
        if layers is not None and spec.id not in layers:
            continue
        layer = spec.provider(entry)
        out.append(
            {
                "id": spec.id,
                "label": spec.label,
                "available": layer.available,
                "default_visible": spec.default_visible,
                "note": layer.note,
                "count": len(layer.markers),
                "markers": [m.to_json(spec.id) for m in layer.markers],
            }
        )
    return {
        "map_id": entry.map_id,
        "extent": {"west": -half, "east": half, "south": -half, "north": half},
        "layers": out,
    }
