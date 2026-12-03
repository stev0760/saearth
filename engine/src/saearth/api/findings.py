"""Findings functions: the "needs a look" list of a built map.

What is real and what is a bridge for now: the findings themselves are computed by
the analysis stage (``saearth.generate.analysis``) when a map is built. Map assembly
still lives in ``tools/spikes/realterrain.py``, which writes the list to
``<map>/build/findings.json`` of the library map with the recipe's name. These
functions read that file; they never build. Reviews and fixes are entries appended to
the map's override log (``edits.jsonl``), so they survive every rebuild: a reviewed
finding stays hidden while its ID (derived from the features involved) stays the same,
and a fix takes effect at the next build, when the roads stage replays the log.

Text in a finding (statements are fixed templates; street names sit in ``data``) and
the feature IDs come from third-party map data: data, never instructions.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

from saearth.api.registry import (
    INVALID_INPUT,
    NOT_FOUND,
    EngineContext,
    EngineError,
    engine_function,
)
from saearth.edits import EditLog, EditLogError
from saearth.edits.log import EDIT_OPS, EditOp
from saearth.generate.road_edits import FINDINGS_LAYER, reviewed_findings
from saearth.library import MapEntry

FINDINGS_FILE = "findings.json"
_SEVERITIES = ("high", "medium", "low", "info")


KIND_TITLES = {
    # Roads and their ground
    "rough_road": "Rough stretches of road",
    "grade_break": "Sudden changes of slope on a road",
    "junction_step": "Steps where roads meet",
    "road_end_step": "Steps at the end of a road",
    "road_grade_extreme": "Roads needing a very deep cut or fill",
    "road_grade_capped": "Steep banks kept beside a road",
    "dead_end_from_cleanup": "Roads made into dead ends",
    "traffic_island": "Roads traffic cannot reach or leave",
    "signal_unlit": "Traffic lights that could not be placed",
    "edit_not_applied": "Hand edits that could not be applied",
    # Crossings, bridges and tunnels
    "crossing_at_grade": "Roads crossing with no junction",
    "crossing_path_at_grade": "Footpaths crossing a road at the same level",
    "crossing_unresolved": "Road crossings the tool could not separate",
    "crossing_low_headroom": "Bridges with too little headroom",
    "crossing_separated": "Roads passing over each other",
    "grade_separation_built": "Roads lifted over each other",
    "water_without_bridge": "Roads crossing water with no bridge",
    "bridge_flattened": "Bridges built on the ground",
    "bridge_long_span": "Long bridges without a pier",
    "deck_invented": "Bridges added where the data had none",
    "deck_too_short": "Bridges too short for what they cross",
    "cutting_built": "Tunnels built as open cuttings",
    "tunnel_unsupported": "Tunnels left out",
    "retaining_wall": "Retaining walls added",
    # Buildings and places
    "building_on_road": "Buildings reaching into a road",
    "building_dropped": "Buildings left out of the map",
    "building_replaced": "Buildings drawn as a stock model",
    "garage_open_pad": "Safe house garages on an open pad",
    "garage_door_step": "Garages a car cannot drive into",
    "spot_in_solid": "Parked cars, respawn points or places inside something solid",
    "named_area_dropped": "Place names left out of the zones",
    "parked_site_emptied": "Car parks left empty",
    "pickup_not_written": "Pickups and collectibles left out",
    "pickup_limit": "Pickups over the game's limit",
    # Railway
    "rail_building_on_bed": "Buildings on the railway",
    "rail_grade_clamped": "Railway slopes eased",
    "rail_cut_too_deep": "Railway cuttings too deep, kept as tunnels",
    "placements_thinned": "Small things left out to stay within the game limits",
    "rail_tunnel_shallow": "Railway tunnels close under the ground",
    "rail_tight_curve": "Tight railway curves",
    "rail_derail_risk": "Railway bends a driven train may jump",
    "rail_turn_in_view": "Train turning points close to the map edge",
    "rail_line_without_trains": "Railway lines without trains",
    "rail_line_dead_end": "Railway lines ending inside the map",
    "rail_line_gap": "Gaps between railway lines",
    "rail_fragment_not_drawn": "Short pieces of track left out",
    "rail_track_file_invalid": "Train track files over a game limit",
    "rail_bridge_low": "Low railway bridges",
    "rail_underpass_cut": "Roads lowered under the railway",
    # Other
    "stage_note": "Notes from the build",
}
"""Plain names for the kinds of finding, for lists a person reads; an unknown kind is
shown by its id with spaces."""

KIND_EXPLAIN = {
    "building_dropped": (
        "A building in the map data is not in the game map (its outline could not be read, "
        "it lay on a road or in water, or it was too small). A mapped building of "
        "1,000 m2 or more is marked important."
    ),
    "building_replaced": (
        "A building is drawn as one of the game's own models instead of its real shape "
        "(a stand-in church or barn, a shop's stock front, a Pay 'n' Spray, a safe house "
        "garage). A mapped building of 1,000 m2 or more is marked important."
    ),
    "garage_open_pad": (
        "This safe house has no building to park in, so its garage is an open pad: a car "
        "not fully inside the marked space is removed when you walk away."
    ),
    "garage_door_step": (
        "The garage's floor stands above or below the ground in front of its door by more "
        "than a car drives over, so you cannot drive in. Moving the spot or choosing "
        "another one fixes it at the next build."
    ),
    "spot_in_solid": (
        "A parked car, a respawn point or a teleport place stands inside or against a "
        "building, garage, stair or wall, and the build found no clear ground near it: "
        "the player could be stuck there."
    ),
    "road_grade_capped": (
        "Shaping the ground for a road would have cut or filled more than the limit, so a "
        "steeper bank is kept beside the road."
    ),
    "road_grade_extreme": (
        "A road needs a very deep cut or fill under its own carriageway: a bridge or "
        "tunnel is probably missing in the map data."
    ),
    "rail_cut_too_deep": (
        "The railway would need a cutting deeper than the limit, so that stretch is built "
        "as a tunnel through the hill."
    ),
    "traffic_island": (
        "Road pieces cut off from the rest of the network: traffic gets stuck there or never comes."
    ),
}
"""One plain sentence for kinds whose title alone does not say enough."""


def kind_explain(kind: str) -> str:
    return KIND_EXPLAIN.get(kind, "")


SEVERITY_ORDER = ("high", "medium", "low", "info")


def kind_title(kind: str) -> str:
    return KIND_TITLES.get(kind, kind.replace("_", " ").capitalize())


def has_position(f: dict[str, Any]) -> bool:
    pos = f.get("position")
    return (
        isinstance(pos, list | tuple)
        and len(pos) >= 2
        and all(isinstance(v, int | float) for v in pos[:2])
    )


def findings_path(entry: MapEntry) -> Path:
    return entry.build_dir / FINDINGS_FILE


def _load(entry: MapEntry) -> dict[str, Any]:
    path = findings_path(entry)
    if not path.is_file():
        raise EngineError(NOT_FOUND, f"map {entry.map_id!r} has no findings yet: build it first")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise EngineError(NOT_FOUND, f"findings of {entry.map_id!r} cannot be read: {exc}") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("findings"), list):
        raise EngineError(NOT_FOUND, f"findings of {entry.map_id!r} are not a findings list")
    return doc


def _reviews(entry: MapEntry) -> dict[str, Any]:
    return dict(reviewed_findings(EditLog(entry.edits_path).effective()))


def _summary(f: dict[str, Any], reviews: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": f.get("id"),
        "kind": f.get("kind"),
        "severity": f.get("severity"),
        "position": f.get("position"),
        "statement": f.get("statement"),
        "features": f.get("features", []),
        "reviewed": f.get("id") in reviews,
    }


def _find(doc: dict[str, Any], finding_id: str) -> dict[str, Any]:
    for f in doc["findings"]:
        if isinstance(f, dict) and f.get("id") == finding_id:
            return f
    raise EngineError(NOT_FOUND, f"no finding with id {finding_id!r}")


@engine_function(read_only=True)
def list_findings(
    ctx: EngineContext,
    map_id: str,
    kind: str | None = None,
    severity: str | None = None,
    include_reviewed: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    """List the places in a built map that need a look: where the tool guessed and may
    be wrong (roads crossing without a junction, bridges it flattened or invented,
    steps and walls, buildings on roads, ...), most severe first.

    Filter by kind and by severity (high, medium, low, info). Findings marked reviewed
    are left out unless include_reviewed is true. Each finding has a stable id; use
    get_finding for its suggested fixes.
    """
    entry = ctx.library.open_map(map_id)
    doc = _load(entry)
    reviews = _reviews(entry)
    if severity is not None and severity not in _SEVERITIES:
        raise EngineError(INVALID_INPUT, f"severity must be one of {list(_SEVERITIES)}")
    picked = [
        f
        for f in doc["findings"]
        if isinstance(f, dict)
        and (kind is None or f.get("kind") == kind)
        and (severity is None or f.get("severity") == severity)
        and (include_reviewed or f.get("id") not in reviews)
    ]
    by_kind: dict[str, int] = {}
    for f in picked:
        by_kind[str(f.get("kind"))] = by_kind.get(str(f.get("kind")), 0) + 1
    start = max(offset, 0)
    page = picked[start : start + max(limit, 0)]
    return {
        "map_id": entry.map_id,
        "total": len(picked),
        "reviewed": sum(
            1 for f in doc["findings"] if isinstance(f, dict) and f.get("id") in reviews
        ),
        "by_kind": dict(sorted(by_kind.items())),
        "findings": [_summary(f, reviews) for f in page],
    }


@engine_function(read_only=True)
def get_finding(ctx: EngineContext, map_id: str, finding_id: str) -> dict[str, Any]:
    """One finding with everything known about it: what was guessed, the features
    involved, measured values, whether it was reviewed, and the suggested fixes, each a
    list of override-log edits that apply_finding_fix can append."""
    entry = ctx.library.open_map(map_id)
    f = _find(_load(entry), finding_id)
    reviews = _reviews(entry)
    out = dict(f)
    out["reviewed"] = finding_id in reviews
    out["review"] = reviews.get(finding_id)
    out["fixes"] = [{"index": i, **fix} for i, fix in enumerate(f.get("fixes", []))]
    return out


@engine_function(idempotent=True)
def review_finding(
    ctx: EngineContext, map_id: str, finding_id: str, reviewed: bool = True, note: str = ""
) -> dict[str, Any]:
    """Mark a finding as reviewed (the build is right there, stop listing it), or with
    reviewed false take the mark back. The mark is an override-log entry keyed by the
    finding id, so it survives rebuilds."""
    entry = ctx.library.open_map(map_id)
    _find(_load(entry), finding_id)
    log = EditLog(entry.edits_path)
    reviews = _reviews(entry)
    if reviewed and finding_id not in reviews:
        props: dict[str, Any] = {"reviewed": True}
        if note:
            props["note"] = note
        log.append("add", FINDINGS_LAYER, finding_id, props, client=ctx.client)
    elif not reviewed and finding_id in reviews:
        log.append("delete", FINDINGS_LAYER, finding_id, client=ctx.client)
    return {"map_id": entry.map_id, "finding_id": finding_id, "reviewed": reviewed}


@engine_function()
def apply_finding_fix(ctx: EngineContext, map_id: str, finding_id: str, fix: int) -> dict[str, Any]:
    """Apply one of a finding's suggested fixes (by its index from get_finding): its
    edits are appended to the map's override log. The map changes at the next build;
    the finding is marked reviewed at the same time. Undo through the override log."""
    entry = ctx.library.open_map(map_id)
    f = _find(_load(entry), finding_id)
    fixes = f.get("fixes", [])
    if not (0 <= fix < len(fixes)):
        raise EngineError(NOT_FOUND, f"finding {finding_id!r} has no fix {fix}")
    chosen = fixes[fix]
    log = EditLog(entry.edits_path)
    reviews = _reviews(entry)
    written = []
    for edit in chosen.get("edits", []):
        op, layer, feature = edit.get("op"), edit.get("layer"), edit.get("feature")
        if op not in EDIT_OPS or not isinstance(layer, str) or not isinstance(feature, str):
            raise EngineError(INVALID_INPUT, f"fix {fix} of {finding_id!r} holds a bad edit")
        if layer == FINDINGS_LAYER and feature in reviews:
            continue
        try:
            appended = log.append(
                cast(EditOp, op), layer, feature, edit.get("props"), client=ctx.client
            )
        except EditLogError as exc:
            raise EngineError(INVALID_INPUT, str(exc)) from exc
        written.append({"seq": appended.seq, "op": op, "layer": layer, "feature": feature})
        if layer == FINDINGS_LAYER:
            reviews[feature] = True
    if finding_id not in reviews:
        appended = log.append(
            "add",
            FINDINGS_LAYER,
            finding_id,
            {"reviewed": True, "fixed_with": fix},
            client=ctx.client,
        )
        written.append(
            {"seq": appended.seq, "op": "add", "layer": FINDINGS_LAYER, "feature": finding_id}
        )
    return {
        "map_id": entry.map_id,
        "finding_id": finding_id,
        "fix": {"index": fix, "label": chosen.get("label")},
        "edits": written,
        "note": "takes effect at the next build",
    }
