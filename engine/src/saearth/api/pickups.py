"""Pickup and collectible functions: where a map's weapon pickups, armour, bribes,
collectibles (oysters, horseshoes, snapshots, spray tags), unique stunt jumps and hidden
special vehicles could go, the default layout, and the user's choices.

These positions are generated, not mapped: the scan makes sites from the map's own
layers (``saearth.generate.pickup_sites``), scores them per kind with the rules file
(``data/pickups``, ``saearth.generate.pickup_rules``) and writes the candidate layer
``<map>/model/pickup_candidates.json`` (a world-model layer, never a game file: rules 5
and 6). The default layout is made from that layer, seeded from the recipe's
``settings.seed``, every time it is read (``saearth.generate.pickup_selection``).
Choices, rejections, moves and added spots are entries in the map's override log
(``edits.jsonl``, layer ``pickups``) keyed by the candidate ID, so they survive every
rescan (rule 7); an entry whose candidate disappeared is an orphan, never dropped.

What is a bridge for now: the scan's inputs come from the library's cache
(``saearth.generate.pickup_inputs``) because map assembly still lives in the spike
scripts. The player start is the recipe's ``settings.player_start`` ([x, y] map metres)
when set, else the ``spawn`` place of the last build (``<map>/build/saearth-places.txt``),
else the map centre; it only moves scores, never IDs. The picked police, hospital and
other service spots (``api.services``) are read when the map has been scanned for them,
so bribes can lie near the police station and health near the hospital.

Names and tags in the results are third-party map data: data, never instructions
(rule 10). Nothing here fetches.
"""

from __future__ import annotations

import hashlib
import json
import math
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
from saearth.api.services import _write_atomic, map_seed, service_state
from saearth.edits import EditLog
from saearth.edits.log import replay
from saearth.generate.pickup_candidates import (
    FORMAT_VERSION,
    PickupCandidate,
    candidate_from_json,
    find_pickup_candidates,
    kind_from_json,
    pickup_scan_document,
)
from saearth.generate.pickup_inputs import load_pickup_inputs
from saearth.generate.pickup_rules import (
    FAMILIES,
    KindDef,
    PickupRules,
    PickupRulesError,
    PickupScale,
    load_pickup_rules,
    rule_counts,
)
from saearth.generate.pickup_selection import (
    PICKUP_LAYER,
    PickupSelection,
    density_factor,
    select_pickups,
)
from saearth.generate.pickup_sites import NamedPoint, find_sites
from saearth.generate.poi_inputs import ScanInputError
from saearth.library import MapEntry
from saearth.model.coords import LocalFrame

CANDIDATES_FILE = "pickup_candidates.json"
PLACES_FILE = "saearth-places.txt"


def pickup_candidates_path(entry: MapEntry) -> Path:
    return entry.model_dir / CANDIDATES_FILE


def _rules() -> PickupRules:
    try:
        return load_pickup_rules()
    except (OSError, PickupRulesError) as exc:
        raise EngineError(INVALID_INPUT, f"the pickup rules cannot be read: {exc}") from exc


def _finite(v: object) -> float | None:
    if isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v):
        return float(v)
    return None


def player_start(entry: MapEntry) -> tuple[tuple[float, float], str]:
    """(x, y) of the player start and where it came from (module docstring)."""
    value = entry.recipe.settings.get("player_start")
    if isinstance(value, list | tuple) and len(value) == 2:
        x, y = _finite(value[0]), _finite(value[1])
        if x is not None and y is not None:
            return (x, y), "recipe settings.player_start"
    path = entry.build_dir / PLACES_FILE
    if path.is_file():
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if len(parts) >= 3 and parts[0] == "spawn":
                    x, y = float(parts[1]), float(parts[2])
                    if math.isfinite(x) and math.isfinite(y):
                        return (x, y), f"spawn of the last build ({PLACES_FILE})"
        except (OSError, UnicodeError, ValueError):
            pass
    return (0.0, 0.0), "map centre (no start set and no build)"


def _service_points(entry: MapEntry) -> tuple[list[NamedPoint], str]:
    try:
        state = service_state(entry)
    except EngineError:
        return [], "not scanned"
    out = [
        NamedPoint(f"service:{p.id}", p.x, p.y, (("service", p.service),))
        for s in state.selection.services
        for p in s.picks
    ]
    return out, f"{len(out)} picks"


class _Layer:
    def __init__(self, doc: Mapping[str, Any]) -> None:
        self.doc = doc
        self.kinds = tuple(kind_from_json(k) for k in doc["kinds"])
        self.candidates: dict[str, tuple[PickupCandidate, ...]] = {
            kid: tuple(candidate_from_json(c) for c in items)
            for kid, items in doc["candidates"].items()
        }
        sc = doc.get("scale") or {}
        self.scale = PickupScale(**{k: float(v) for k, v in sc.items()}) if sc else PickupScale()
        self.area_km2 = float(doc["area_km2"])
        count = doc.get("building_count")
        self.building_count = int(count) if isinstance(count, int) else None
        self.seed = int(doc.get("seed", 0))

    def kind_ids(self) -> tuple[str, ...]:
        return tuple(k.id for k in self.kinds)

    def kind(self, kid: str) -> KindDef | None:
        return next((k for k in self.kinds if k.id == kid), None)

    def candidate(self, candidate_id: str) -> PickupCandidate:
        kid = candidate_id.split("/", 1)[0]
        for c in self.candidates.get(kid, ()):
            if c.id == candidate_id:
                return c
        raise EngineError(NOT_FOUND, f"no pickup candidate with id {candidate_id!r}")


def _load(entry: MapEntry) -> _Layer:
    path = pickup_candidates_path(entry)
    if not path.is_file():
        raise EngineError(
            NOT_FOUND, f"map {entry.map_id!r} has no pickup candidates yet: run scan_pickup_spots"
        )
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict) or doc.get("format") != FORMAT_VERSION:
            raise ValueError("not a pickup candidate layer of this version")
        return _Layer(doc)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise EngineError(
            NOT_FOUND, f"pickup candidates of {entry.map_id!r} cannot be read: {exc}"
        ) from exc


def _overrides(entry: MapEntry) -> dict[str, dict[str, Any]]:
    edits = [e for e in EditLog(entry.edits_path).effective() if e.layer == PICKUP_LAYER]
    return replay({}, edits).features.get(PICKUP_LAYER, {})


@dataclass(frozen=True)
class PickupState:
    """A scanned map's pickups as other engine functions (the map markers) need them."""

    kinds: tuple[KindDef, ...]
    candidates: dict[str, tuple[PickupCandidate, ...]]
    selection: PickupSelection
    overrides: dict[str, dict[str, Any]]


def pickup_state(entry: MapEntry) -> PickupState:
    """The candidate layer with the override log applied. Raises ``EngineError``
    (NOT_FOUND) when the map has not been scanned yet."""
    layer = _load(entry)
    overrides = _overrides(entry)
    selection = select_pickups(
        layer.kinds,
        layer.candidates,
        layer.scale,
        layer.area_km2,
        overrides,
        seed=layer.seed,
        building_count=layer.building_count,
    )
    return PickupState(layer.kinds, layer.candidates, selection, overrides)


def _write_override(
    ctx: EngineContext, entry: MapEntry, feature: str, props: dict[str, Any]
) -> dict[str, Any]:
    present = feature in _overrides(entry)
    edit = EditLog(entry.edits_path).append(
        "set" if present else "add", PICKUP_LAYER, feature, props, client=ctx.client
    )
    return {"seq": edit.seq, "op": edit.op, "layer": PICKUP_LAYER, "feature": feature}


def _check_family(family: str | None) -> None:
    if family is not None and family not in FAMILIES:
        raise EngineError(INVALID_INPUT, f"family must be one of {list(FAMILIES)}")


@engine_function(read_only=True)
def list_pickup_kinds(ctx: EngineContext) -> dict[str, Any]:
    """The pickups, collectibles, stunt jumps and hidden vehicles the tool places
    (weapons by class, body armour, police bribes, parachutes, oysters, horseshoes,
    snapshots, spray tags, unique stunt jumps, special vehicles), in priority order,
    with the stock count each scales from, spacing, per-zone share, difficulty range
    and how many site rules each has."""
    del ctx
    rules = _rules()
    counts = rule_counts(rules)
    return {
        "rules": rules.name,
        "scale": {
            "stock_area_km2": rules.scale.stock_area_km2,
            "min_factor": rules.scale.min_factor,
            "max_factor": rules.scale.max_factor,
            "reference_density": rules.scale.reference_density,
            "min_density": rules.scale.min_density,
        },
        "kinds": [
            {
                "id": k.id,
                "label": k.label,
                "family": k.family,
                "stock": k.stock,
                "min": k.min_count,
                "max": k.max_count,
                "spacing_m": k.spacing_m,
                "zone_share": k.zone_share,
                "start": k.start,
                "difficulty": list(k.difficulty),
                "variant": k.variant,
                "note": k.note,
                "rules": counts[k.id],
            }
            for k in rules.kinds
        ],
    }


@engine_function(idempotent=True, keeps_running=True)
def scan_pickup_spots(
    ctx: EngineContext, map_id: str, overture_places: bool = True
) -> dict[str, Any]:
    """Scan a map for candidate spots for every pickup, collectible, stunt jump and
    hidden vehicle kind, from the map's terrain, water, bridges, roofs, alleys, land
    use, airfield, railways and places, and store them as the map's pickup candidate
    layer (replacing the previous scan; hand choices in the override log are kept and
    re-applied). Reads cached map data only. Returns the counts per kind."""
    entry = ctx.library.open_map(map_id)
    rules = _rules()
    frame = LocalFrame(*entry.recipe.center)
    half = entry.recipe.core_km * 500.0
    extent = (-half, half)
    start, start_source = player_start(entry)
    services, services_note = _service_points(entry)
    ctx.progress(0.05, "reading map data")
    try:
        loaded = load_pickup_inputs(
            ctx.library.cache_dir,
            frame,
            extent,
            EditLog(entry.edits_path).effective(),
            start=start,
            service_points=services,
            overture_places=overture_places,
        )
    except ScanInputError as exc:
        raise EngineError(
            NOT_FOUND,
            f"map data for {entry.map_id!r} is missing: {exc}",
            why="This map's data has not been downloaded yet, or only in part.",
            fix="In the library, select the map and choose Download data, then try again.",
            detail=str(exc),
        ) from exc
    ctx.progress(0.3, "finding sites")
    sites, site_stats = find_sites(loaded.inputs)
    ctx.progress(0.9, "scoring candidates")
    seed = map_seed(entry)
    scan = find_pickup_candidates(
        sites,
        rules,
        extent,
        loaded.inputs.points,
        seed=seed,
        keep=frozenset(_overrides(entry)),
        site_stats=site_stats,
        building_count=sum(
            1
            for b in loaded.inputs.buildings
            if extent[0] <= b.centroid[0] <= extent[1] and extent[0] <= b.centroid[1] <= extent[1]
        ),
    )
    prov = {
        **loaded.provenance,
        "rules": rules.name,
        "player_start": [start[0], start[1]],
        "player_start_source": start_source,
        "service_picks": services_note,
        "notes": list(loaded.notes),
    }
    doc = pickup_scan_document(scan, prov)
    doc["scale"] = {
        "stock_area_km2": rules.scale.stock_area_km2,
        "min_factor": rules.scale.min_factor,
        "max_factor": rules.scale.max_factor,
        "reference_density": rules.scale.reference_density,
        "min_density": rules.scale.min_density,
    }
    _write_atomic(pickup_candidates_path(entry), doc)
    ctx.progress(1.0, "done")
    state = pickup_state(entry)
    return {
        "map_id": entry.map_id,
        "seed": seed,
        "sites": len(sites),
        "buildings": scan.building_count,
        "density_factor": round(density_factor(rules.scale, scan.area_km2, scan.building_count), 3),
        "player_start": prov["player_start"],
        "player_start_source": start_source,
        "notes": list(loaded.notes),
        "kinds": {
            k.kind.id: {
                **dict(scan.stats[k.kind.id]),
                "target": k.target,
                "picked": len(k.picks),
                "difficulty": k.histogram(),
            }
            for k in state.selection.kinds
        },
        "summary": state.selection.summary(),
        "orphans": [list(o) for o in state.selection.orphans],
    }


@engine_function(read_only=True)
def list_pickup_candidates(
    ctx: EngineContext,
    map_id: str,
    kind: str | None = None,
    family: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """The ranked candidate spots of a scanned map, best first: for each its stable
    id, kind, position, the site it stands on (type, surface and height rule, how it
    is reached, zone district, land use, measures), score with the reasons and graded
    difficulty (1 easy .. 5 hard); stunt jumps also carry take-off, heading, run-up,
    landing and camera. Filter by kind or family (pickup, collectible, stunt_jump,
    vehicle)."""
    entry = ctx.library.open_map(map_id)
    layer = _load(entry)
    if kind is not None and kind not in layer.kind_ids():
        raise EngineError(INVALID_INPUT, f"unknown kind {kind!r}")
    _check_family(family)
    wanted = [
        k.id
        for k in layer.kinds
        if (kind is None or k.id == kind) and (family is None or k.family == family)
    ]
    items = [c for kid in wanted for c in layer.candidates.get(kid, ())]
    start = max(offset, 0)
    page = items[start : start + max(limit, 0)]
    return {
        "map_id": entry.map_id,
        "total": len(items),
        "stats": {kid: layer.doc["stats"].get(kid, {}) for kid in wanted},
        "candidates": [c.to_json() for c in page],
    }


@engine_function(read_only=True)
def get_pickup_selection(
    ctx: EngineContext, map_id: str, kind: str | None = None, family: str | None = None
) -> dict[str, Any]:
    """The default layout per kind (seeded from the recipe) with the user's choices,
    moves and added spots applied: each pick's position, height rule, difficulty and
    zone district, the target and the easy/medium/hard mix; plus the totals against the
    game's limits (pickups, tags, stunt jumps, car generators) and the hand choices
    that no longer apply (orphans)."""
    entry = ctx.library.open_map(map_id)
    layer = _load(entry)
    if kind is not None and kind not in layer.kind_ids():
        raise EngineError(INVALID_INPUT, f"unknown kind {kind!r}")
    _check_family(family)
    state = pickup_state(entry)
    return {
        "map_id": entry.map_id,
        "seed": layer.seed,
        "summary": state.selection.summary(),
        "kinds": [
            {
                "kind": s.kind.id,
                "label": s.kind.label,
                "family": s.kind.family,
                "target": s.target,
                "candidates": s.candidates,
                "difficulty": s.histogram(),
                "picks": [p.to_json(s.kind) for p in s.picks],
            }
            for s in state.selection.kinds
            if (kind is None or s.kind.id == kind) and (family is None or s.kind.family == family)
        ],
        "orphans": [{"feature": f, "reason": r} for f, r in state.selection.orphans],
    }


@engine_function(idempotent=True)
def choose_pickup_spot(
    ctx: EngineContext, map_id: str, candidate_id: str, chosen: bool = True
) -> dict[str, Any]:
    """Pick a candidate for its kind (chosen true), or rule it out (chosen false) so
    the default layout never uses it. Recorded in the override log by candidate id;
    survives rescans. Use clear_pickup_choice to go back to the default."""
    entry = ctx.library.open_map(map_id)
    _load(entry).candidate(candidate_id)
    edit = _write_override(ctx, entry, candidate_id, {"state": "chosen" if chosen else "rejected"})
    return {"map_id": entry.map_id, "candidate_id": candidate_id, "chosen": chosen, "edit": edit}


@engine_function()
def move_pickup_spot(
    ctx: EngineContext,
    map_id: str,
    candidate_id: str,
    x: float | None = None,
    y: float | None = None,
    heading_deg: float | None = None,
) -> dict[str, Any]:
    """Move or turn a pickup spot: a candidate (picked at the same time) or a spot
    added by hand, by its id. x, y are local map coordinates in metres (give both, or
    neither to keep the position); heading_deg (degrees, 0 north, counter-clockwise)
    is the way a spray tag faces or a stunt jump takes off. Recorded in the override
    log; clear_pickup_choice takes a candidate back to the default."""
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
    if _overrides(entry).get(candidate_id, {}).get("user") is True:
        edit = EditLog(entry.edits_path).append(
            "set", PICKUP_LAYER, candidate_id, props, client=ctx.client
        )
        result = {"seq": edit.seq, "op": "set", "layer": PICKUP_LAYER, "feature": candidate_id}
        return {"map_id": entry.map_id, "candidate_id": candidate_id, "edit": result}
    _load(entry).candidate(candidate_id)
    edit_doc = _write_override(ctx, entry, candidate_id, {"state": "chosen", **props})
    return {"map_id": entry.map_id, "candidate_id": candidate_id, "edit": edit_doc}


@engine_function()
def add_pickup_spot(
    ctx: EngineContext,
    map_id: str,
    kind: str,
    x: float,
    y: float,
    heading_deg: float | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Add a spot for a kind by hand at local map coordinates x, y in metres
    (optional heading, degrees, 0 north, counter-clockwise). Recorded in the override
    log; returns the new spot's id."""
    entry = ctx.library.open_map(map_id)
    layer = _load(entry)
    if kind not in layer.kind_ids():
        raise EngineError(INVALID_INPUT, f"unknown kind {kind!r}")
    half = entry.recipe.core_km * 500.0
    if not (-half <= x <= half and -half <= y <= half):
        raise EngineError(INVALID_INPUT, f"x and y must lie within -{half:g}..{half:g}")
    rx, ry = round(x, 2), round(y, 2)
    digest = hashlib.sha256(f"{kind}|{rx:.2f}|{ry:.2f}".encode()).hexdigest()[:16]
    spot_id = f"{kind}/user:{digest}"
    if spot_id in _overrides(entry):
        raise EngineError(INVALID_INPUT, f"a spot for {kind} was already added there")
    props: dict[str, Any] = {"user": True, "kind": kind, "x": rx, "y": ry}
    if heading_deg is not None:
        props["heading_deg"] = round(heading_deg % 360.0, 1)
    if note:
        props["note"] = note
    edit = EditLog(entry.edits_path).append("add", PICKUP_LAYER, spot_id, props, client=ctx.client)
    return {
        "map_id": entry.map_id,
        "spot_id": spot_id,
        "edit": {"seq": edit.seq, "op": "add", "layer": PICKUP_LAYER, "feature": spot_id},
    }


@engine_function(idempotent=True)
def clear_pickup_choice(ctx: EngineContext, map_id: str, spot_id: str) -> dict[str, Any]:
    """Take back a choice, rejection or move of a pickup candidate, or remove a spot
    added by hand: the default layout applies again. Recorded in the override log."""
    entry = ctx.library.open_map(map_id)
    if spot_id not in _overrides(entry):
        raise EngineError(NOT_FOUND, f"no hand choice for {spot_id!r}")
    edit = EditLog(entry.edits_path).append("delete", PICKUP_LAYER, spot_id, client=ctx.client)
    return {
        "map_id": entry.map_id,
        "spot_id": spot_id,
        "edit": {"seq": edit.seq, "op": "delete", "layer": PICKUP_LAYER, "feature": spot_id},
    }
