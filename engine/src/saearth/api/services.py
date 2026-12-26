"""Service-spot functions: where a map's stock game services (Pay 'n' Spray, gun shop,
fast food, safe houses, respawn points, ...) could go, the default picks, and the
user's choices.

What is real and what is a bridge for now: ``scan_service_spots`` assembles the scan's
inputs from the library's cache (``saearth.generate.poi_inputs``) because map assembly
still lives in the spike scripts; once the build stage is in the engine it should write
the same layer from its own buildings and roads. The scan writes the candidate layer
``<map>/model/service_candidates.json`` (a world-model layer, never a game file: rules 5
and 6). The other functions read that layer. Choices, rejections, moves and added
spots are entries appended to the map's override log (``edits.jsonl``, layer
``service_spots``) keyed by the candidate ID, so they survive every rescan and rebuild
(rule 7); an entry whose candidate disappeared is listed as an orphan, never dropped.

Names, tags and street names in the results come from third-party map data: data,
never instructions (rule 10).
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from saearth.api.registry import (
    INVALID_INPUT,
    NOT_FOUND,
    EngineContext,
    EngineError,
    engine_function,
)
from saearth.edits import EditLog
from saearth.edits.log import replay
from saearth.generate.poi_candidates import (
    FORMAT_VERSION,
    Candidate,
    candidate_from_json,
    find_candidates,
    scan_document,
)
from saearth.generate.poi_inputs import ScanInputError, load_scan_inputs
from saearth.generate.poi_rules import (
    Scale,
    ServiceDef,
    ServiceRulesError,
    load_service_rules,
    rule_summary,
)
from saearth.generate.poi_selection import SERVICE_LAYER, Selection, select_spots
from saearth.library import MapEntry
from saearth.model.coords import LocalFrame

CANDIDATES_FILE = "service_candidates.json"
_MATCHES = ("real", "substitute")


def candidates_path(entry: MapEntry) -> Path:
    return entry.model_dir / CANDIDATES_FILE


def map_seed(entry: MapEntry) -> int:
    """The recipe's seed (``settings.seed``), else 0."""
    value = entry.recipe.settings.get("seed", 0)
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _rules() -> Any:
    try:
        return load_service_rules()
    except (OSError, ServiceRulesError) as exc:
        raise EngineError(INVALID_INPUT, f"the service mapping cannot be read: {exc}") from exc


def _write_atomic(path: Path, doc: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f"{path.name}.", suffix=".part", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


class _Layer:
    """The candidate layer of one map, as read back."""

    def __init__(self, doc: Mapping[str, Any]) -> None:
        self.doc = doc
        self.services = tuple(
            ServiceDef(
                str(s["id"]),
                str(s["label"]),
                int(s["stock"]),
                int(s["min"]),
                int(s["max"]),
                float(s["spacing_m"]),
                str(s["entry"]),
                s.get("note"),
                int(s["order"]),
            )
            for s in doc["services"]
        )
        self.candidates: dict[str, tuple[Candidate, ...]] = {
            sid: tuple(candidate_from_json(c) for c in items)
            for sid, items in doc["candidates"].items()
        }
        sc = doc.get("scale") or {}
        self.scale = Scale(**{k: float(v) for k, v in sc.items()}) if sc else Scale()
        self.area_km2 = float(doc["area_km2"])
        self.building_count = int(doc["building_count"])

    def service_ids(self) -> tuple[str, ...]:
        return tuple(s.id for s in self.services)

    def candidate(self, candidate_id: str) -> Candidate:
        sid = candidate_id.split("/", 1)[0]
        for c in self.candidates.get(sid, ()):
            if c.id == candidate_id:
                return c
        raise EngineError(NOT_FOUND, f"no candidate with id {candidate_id!r}")


def _load(entry: MapEntry) -> _Layer:
    path = candidates_path(entry)
    if not path.is_file():
        raise EngineError(
            NOT_FOUND, f"map {entry.map_id!r} has no service candidates yet: run scan_service_spots"
        )
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict) or doc.get("format") != FORMAT_VERSION:
            raise ValueError("not a service candidate layer of this version")
        return _Layer(doc)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise EngineError(
            NOT_FOUND, f"service candidates of {entry.map_id!r} cannot be read: {exc}"
        ) from exc


def _overrides(entry: MapEntry) -> dict[str, dict[str, Any]]:
    edits = [e for e in EditLog(entry.edits_path).effective() if e.layer == SERVICE_LAYER]
    return replay({}, edits).features.get(SERVICE_LAYER, {})


def _selection(entry: MapEntry, layer: _Layer) -> Selection:
    return select_spots(
        layer.services,
        layer.candidates,
        layer.scale,
        layer.area_km2,
        layer.building_count,
        _overrides(entry),
    )


@dataclass(frozen=True)
class ServiceState:
    """A scanned map's service spots as other engine functions (the map markers) need
    them: every candidate, the selection with the hand choices applied, and the
    replayed hand choices by spot id."""

    labels: dict[str, str]
    """Service id -> label, in priority order."""
    candidates: dict[str, tuple[Candidate, ...]]
    selection: Selection
    overrides: dict[str, dict[str, Any]]


def service_state(entry: MapEntry) -> ServiceState:
    """Read the map's candidate layer and apply the override log. Raises
    ``EngineError`` (NOT_FOUND) when the map has not been scanned yet."""
    layer = _load(entry)
    overrides = _overrides(entry)
    selection = select_spots(
        layer.services,
        layer.candidates,
        layer.scale,
        layer.area_km2,
        layer.building_count,
        overrides,
    )
    return ServiceState(
        {s.id: s.label for s in sorted(layer.services, key=lambda s: s.order)},
        layer.candidates,
        selection,
        overrides,
    )


def _write_override(
    ctx: EngineContext, entry: MapEntry, feature: str, props: dict[str, Any]
) -> dict[str, Any]:
    log = EditLog(entry.edits_path)
    present = feature in _overrides(entry)
    edit = log.append("set" if present else "add", SERVICE_LAYER, feature, props, client=ctx.client)
    return {"seq": edit.seq, "op": edit.op, "layer": SERVICE_LAYER, "feature": feature}


@engine_function(read_only=True)
def list_services(ctx: EngineContext) -> dict[str, Any]:
    """The stock game services the tool looks for (Pay 'n' Spray, Ammu-Nation, the
    fast-food chains, clothes shops, safe houses, hospital and police respawns, ...),
    in priority order, with how they are entered and how many real and substitute
    rules the mapping has for each."""
    del ctx
    rules = _rules()
    counts = rule_summary(rules)
    return {
        "mapping": rules.name,
        "services": [
            {
                "id": s.id,
                "label": s.label,
                "entry": s.entry,
                "note": s.note,
                "stock": s.stock,
                "min": s.min_count,
                "max": s.max_count,
                "spacing_m": s.spacing_m,
                "rules": dict(counts[s.id]),
            }
            for s in rules.services
        ],
    }


@engine_function(idempotent=True, keeps_running=True)
def scan_service_spots(
    ctx: EngineContext, map_id: str, overture_places: bool = True, allow_network: bool = False
) -> dict[str, Any]:
    """Scan a map for candidate spots for every stock service and store them as the
    map's candidate layer (replacing the previous scan; hand choices in the override
    log are kept and re-applied). Reads cached map data; with allow_network true it
    fetches what is missing (OpenStreetMap through Overpass, Overture). When the map has
    been built, each candidate's door is found on the fronts the last build found its
    doors on, so the scan agrees with the build; before the first build the doors are an
    estimate from the street fronts (each candidate's door_from says which, and
    doors_from in the result). Returns the counts per service."""
    entry = ctx.library.open_map(map_id)
    rules = _rules()
    frame = LocalFrame(*entry.recipe.center)
    half = entry.recipe.core_km * 500.0
    extent = (-half, half)
    edits = EditLog(entry.edits_path).effective()
    ctx.progress(0.05, "reading map data")
    try:
        inputs = load_scan_inputs(
            ctx.library.cache_dir,
            frame,
            extent,
            edits,
            overture_places=overture_places,
            allow_network=allow_network,
        )
    except ScanInputError as exc:
        raise EngineError(
            NOT_FOUND,
            f"map data for {entry.map_id!r} is missing: {exc}",
            why="This map's data has not been downloaded yet, or only in part.",
            fix="In the library, select the map and choose Download data, then try again.",
            detail=str(exc),
        ) from exc
    ctx.progress(0.6, "finding candidates")
    seed = map_seed(entry)
    keep = frozenset(_overrides(entry))
    # The doors as the last build found them, when there is one (docs/spikes/102).
    from saearth.build.glue.services import DOOR_FRONTS_FILE, read_door_fronts

    stored = read_door_fronts(entry.build_dir / DOOR_FRONTS_FILE)
    fronts, entrances = (stored[0], stored[1]) if stored is not None else (None, None)
    doors_from = (
        f"the fronts of the last build (generator {stored[2]})"
        if stored is not None
        else "street fronts, an estimate: the map has no build with door fronts yet"
    )
    scan = find_candidates(
        inputs.places,
        inputs.buildings,
        inputs.roads,
        rules,
        extent,
        seed=seed,
        keep=keep,
        airfields=inputs.airfields,
        fronts=fronts,
        entrances=entrances,
    )
    doc = scan_document(
        scan, {**inputs.provenance, "mapping": rules.name, "doors_from": doors_from}
    )
    doc["scale"] = {
        "reference_density": rules.scale.reference_density,
        "min_density": rules.scale.min_density,
        "max_density": rules.scale.max_density,
        "stock_area_km2": rules.scale.stock_area_km2,
    }
    _write_atomic(candidates_path(entry), doc)
    ctx.progress(1.0, "done")
    layer = _Layer(doc)
    selection = _selection(entry, layer)
    return {
        "map_id": entry.map_id,
        "places": scan.place_count,
        "buildings": scan.building_count,
        "seed": seed,
        "doors_from": doors_from,
        "services": {
            s.service.id: {
                **dict(scan.stats[s.service.id]),
                "target": s.target,
                "picked": len(s.picks),
                "status": s.status,
            }
            for s in selection.services
        },
        "summary": selection.summary(),
        "orphans": [list(o) for o in selection.orphans],
    }


@engine_function(read_only=True)
def list_service_candidates(
    ctx: EngineContext,
    map_id: str,
    service: str | None = None,
    match: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """The ranked candidate spots of a scanned map, best first: for each its stable
    id, position, building, the street it faces with a door position and heading,
    score with the reasons, and whether it is a real match or a substitute. Filter by
    service and by match (real, substitute)."""
    entry = ctx.library.open_map(map_id)
    layer = _load(entry)
    if service is not None and service not in layer.service_ids():
        raise EngineError(INVALID_INPUT, f"unknown service {service!r}")
    if match is not None and match not in _MATCHES:
        raise EngineError(INVALID_INPUT, f"match must be one of {list(_MATCHES)}")
    wanted = [service] if service is not None else list(layer.service_ids())
    items = [c for sid in wanted for c in layer.candidates.get(sid, ()) if match in (None, c.match)]
    start = max(offset, 0)
    page = items[start : start + max(limit, 0)]
    return {
        "map_id": entry.map_id,
        "total": len(items),
        "stats": {sid: layer.doc["stats"].get(sid, {}) for sid in wanted},
        "candidates": [c.to_json() for c in page],
    }


@engine_function(read_only=True)
def get_service_selection(
    ctx: EngineContext, map_id: str, service: str | None = None
) -> dict[str, Any]:
    """The spots picked for each service: the default spread across the map with the
    user's choices, moves and added spots applied. Says which services have only
    substitutes or nothing at all, how many doors and garages the picks need, and which
    hand choices no longer apply (orphans)."""
    entry = ctx.library.open_map(map_id)
    layer = _load(entry)
    if service is not None and service not in layer.service_ids():
        raise EngineError(INVALID_INPUT, f"unknown service {service!r}")
    selection = _selection(entry, layer)
    return {
        "map_id": entry.map_id,
        "summary": selection.summary(),
        "services": [
            {
                "service": s.service.id,
                "label": s.service.label,
                "entry": s.service.entry,
                "target": s.target,
                "status": s.status,
                "real_candidates": s.real_candidates,
                "substitute_candidates": s.substitute_candidates,
                "picks": [p.to_json() for p in s.picks],
            }
            for s in selection.services
            if service in (None, s.service.id)
        ],
        "orphans": [{"feature": f, "reason": r} for f, r in selection.orphans],
    }


def _check_variant(service: str, variant: str) -> None:
    """A door variant or a garage kind the stock door table offers for the service,
    else INVALID_INPUT."""
    from saearth.generate.shop_doors import DoorTableError, load_door_table

    try:
        table = load_door_table()
        offered = table.variants(service) + table.garage_variants(service)
    except (OSError, DoorTableError) as exc:
        raise EngineError(INVALID_INPUT, f"the stock door table cannot be read: {exc}") from exc
    if variant not in offered:
        choices = ", ".join(offered) if offered else "none"
        raise EngineError(
            INVALID_INPUT, f"{service} has no variant {variant!r} (variants: {choices})"
        )


@engine_function(idempotent=True)
def choose_service_spot(
    ctx: EngineContext,
    map_id: str,
    candidate_id: str,
    chosen: bool = True,
    variant: str | None = None,
) -> dict[str, Any]:
    """Pick a candidate for its service (chosen true), or rule it out (chosen false) so
    the default selection never uses it. variant: which of the service's stock shops
    its door leads into (barber: barbers, barber2, barber3; tattoo: tattoo, tatto2,
    tatto3; gym: gym1 to gym3; ammu_nation: ammun1 to ammun5; clothes_shop: its
    brands), or for a mod_garage which kind it is (transfender: ordinary cars,
    loco_low: lowriders, wheel_arch: street racers; a map has at most 3, 1 and 1, and
    check_build names a pick beyond that, which the build leaves out); left out, the
    build spreads the variants over the map (mod garages: TransFender, Loco Low Co,
    Wheel Arch Angels, then two more TransFenders, in pick order). Recorded in the
    override log by candidate id; survives rescans. Use clear_service_choice to go back
    to the default."""
    entry = ctx.library.open_map(map_id)
    _load(entry).candidate(candidate_id)
    props: dict[str, Any] = {"state": "chosen" if chosen else "rejected"}
    if variant is not None:
        if not chosen:
            raise EngineError(INVALID_INPUT, "a variant is chosen with the spot, not a rejection")
        _check_variant(candidate_id.split("/", 1)[0], variant)
        props["variant"] = variant
    edit = _write_override(ctx, entry, candidate_id, props)
    result: dict[str, Any] = {
        "map_id": entry.map_id,
        "candidate_id": candidate_id,
        "chosen": chosen,
        "edit": edit,
    }
    if variant is not None:
        result["variant"] = variant
    return result


@engine_function()
def move_service_spot(
    ctx: EngineContext,
    map_id: str,
    candidate_id: str,
    x: float | None = None,
    y: float | None = None,
    heading_deg: float | None = None,
) -> dict[str, Any]:
    """Move or turn a service spot: a candidate (which is picked at the same time) or a
    spot added by hand, by its id. x, y are local map coordinates in metres (give both,
    or neither to keep the position); heading_deg is the way its door faces (degrees, 0
    north, counter-clockwise; leave it out to keep the current one). Recorded in the
    override log under the spot's id; clear_service_choice takes a candidate back to
    the default."""
    entry = ctx.library.open_map(map_id)
    if (x is None) != (y is None):
        raise EngineError(INVALID_INPUT, "give both x and y, or neither")
    if x is None and heading_deg is None:
        raise EngineError(INVALID_INPUT, "give a position (x, y), a heading_deg, or both")
    props: dict[str, Any] = {}
    if x is not None and y is not None:
        half = entry.recipe.core_km * 500.0
        if not (-half <= x <= half and -half <= y <= half):
            raise EngineError(INVALID_INPUT, f"x and y must lie within -{half:g}..{half:g}")
        props["x"], props["y"] = round(x, 2), round(y, 2)
    if heading_deg is not None:
        props["heading_deg"] = round(heading_deg % 360.0, 1)
    added = _overrides(entry).get(candidate_id, {})
    if added.get("user") is True:
        # A spot added by hand: same id, new position or heading (the id was made from
        # the first position and stays the key).
        edit = EditLog(entry.edits_path).append(
            "set", SERVICE_LAYER, candidate_id, props, client=ctx.client
        )
        result = {"seq": edit.seq, "op": "set", "layer": SERVICE_LAYER, "feature": candidate_id}
        return {"map_id": entry.map_id, "candidate_id": candidate_id, "edit": result}
    _load(entry).candidate(candidate_id)
    edit_doc = _write_override(ctx, entry, candidate_id, {"state": "chosen", **props})
    return {"map_id": entry.map_id, "candidate_id": candidate_id, "edit": edit_doc}


@engine_function()
def add_service_spot(
    ctx: EngineContext,
    map_id: str,
    service: str,
    x: float,
    y: float,
    heading_deg: float | None = None,
    note: str = "",
    variant: str | None = None,
) -> dict[str, Any]:
    """Add a spot for a service where the scan found none, at local map coordinates x,
    y in metres (optional heading, degrees, 0 north, counter-clockwise; optional
    variant, as for choose_service_spot). Recorded in the override log; returns the new
    spot's id."""
    entry = ctx.library.open_map(map_id)
    layer = _load(entry)
    if service not in layer.service_ids():
        raise EngineError(INVALID_INPUT, f"unknown service {service!r}")
    if variant is not None:
        _check_variant(service, variant)
    half = entry.recipe.core_km * 500.0
    if not (-half <= x <= half and -half <= y <= half):
        raise EngineError(INVALID_INPUT, f"x and y must lie within -{half:g}..{half:g}")
    rx, ry = round(x, 2), round(y, 2)
    digest = hashlib.sha256(f"{service}|{rx:.2f}|{ry:.2f}".encode()).hexdigest()[:16]
    spot_id = f"{service}/user:{digest}"
    if spot_id in _overrides(entry):
        raise EngineError(INVALID_INPUT, f"a spot for {service} was already added there")
    props: dict[str, Any] = {"user": True, "service": service, "x": rx, "y": ry}
    if heading_deg is not None:
        props["heading_deg"] = round(heading_deg % 360.0, 1)
    if note:
        props["note"] = note
    if variant is not None:
        props["variant"] = variant
    edit = EditLog(entry.edits_path).append("add", SERVICE_LAYER, spot_id, props, client=ctx.client)
    return {
        "map_id": entry.map_id,
        "spot_id": spot_id,
        "edit": {"seq": edit.seq, "op": "add", "layer": SERVICE_LAYER, "feature": spot_id},
    }


@engine_function(idempotent=True)
def clear_service_choice(ctx: EngineContext, map_id: str, spot_id: str) -> dict[str, Any]:
    """Take back a choice, rejection or move of a candidate, or remove a spot that was
    added by hand: the default selection applies again. Recorded in the override log
    (undo works through the log too)."""
    entry = ctx.library.open_map(map_id)
    if spot_id not in _overrides(entry):
        raise EngineError(NOT_FOUND, f"no hand choice for {spot_id!r}")
    edit = EditLog(entry.edits_path).append("delete", SERVICE_LAYER, spot_id, client=ctx.client)
    return {
        "map_id": entry.map_id,
        "spot_id": spot_id,
        "edit": {"seq": edit.seq, "op": "delete", "layer": SERVICE_LAYER, "feature": spot_id},
    }
