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
