"""Queries the generator needs, as plain functions over a loaded ``Catalog``.

- ``find_models``: filter by kind and attributes.
- ``building_candidates``: rank whole stock buildings for a target footprint.
- ``required_assets``: what a set of models needs kept in a base archive.

Footprint matching (``building_candidates``)
--------------------------------------------
The target is an oriented rectangle (width, depth, angle) and an area; optionally a
height and the target's own 8 x 8 occupancy mask in the frame of that rectangle
(``footprint.mask_hex`` layout: rows along ``depth``, columns along ``width``). When
depth > width the rectangle is turned by 90 degrees so width is the long side, and the
mask is turned with it. Each
candidate is measured on its *structure* footprint (what stands on its lot; the lot
footprint when it has no structure). Stock instances cannot be scaled in the game, so
size matters directly, and the fit measures that do not depend on size are reported
separately:

- ``size_error`` = sqrt((ln(w_m / w_t)^2 + ln(d_m / d_t)^2) / 2): the RMS log ratio of
  the sides (0.1 is about 10 % off on both sides). Width is the long side for both.
- ``aspect_error`` = |ln((w_m / d_m) / (w_t / d_t))| (scale-free).
- ``fill_error`` = |fill_m - fill_t| with fill = area / (width x depth) (scale-free).
- ``shape_iou`` (when the target mask is given): intersection over union of the two
  masks, best of the model as is and turned 180 degrees (scale-free).
- ``height_error`` = |ln(h_m / h_t)| when a target height is given.

cost = (size_error / 0.15)^2 + (aspect_error / 0.25)^2 + (fill_error / 0.2)^2
       [+ ((1 - shape_iou) / 0.3)^2] [+ (height_error / 0.35)^2]
fit = exp(-cost / 2), and score = fit x (0.6 + 0.4 x trust), where trust is the product
of the kind confidence and the whole-building confidence (1.0 when curated). Each
candidate also says how to place it: ``heading`` (degrees counter-clockwise, about +Z,
to apply to the model; ``heading_alt`` is the same turned 180 degrees, since the stock
data does not say which side is the front) and ``origin_offset``: where the model's
origin goes relative to the target rectangle's centre for that heading, so the
model's structure rectangle lands on the target. Set the model's base at the terrain
height minus ``ground_z``.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any

import numpy as np

from saearth.catalog.footprint import mask_bits, mask_hex_from_bits
from saearth.catalog.index import Catalog

SIZE_SCALE = 0.15
ASPECT_SCALE = 0.25
FILL_SCALE = 0.2
SHAPE_SCALE = 0.3
HEIGHT_SCALE = 0.35
#: Candidates whose long or short side is off by more than this factor are skipped.
MAX_SIDE_RATIO = 2.0


def _final(record: dict[str, Any]) -> dict[str, Any]:
    final = record.get("final")
    if final is None:
        auto = record.get("auto") or {}
        final = {
            "kind": auto.get("kind", "unknown"),
            "subtype": auto.get("subtype"),
            "confidence": float(auto.get("confidence", 0.0)),
            "attrs": auto.get("attrs") or {},
            "tags": [],
            "source": "auto",
        }
    return final


def model_dimensions(record: dict[str, Any]) -> dict[str, Any] | None:
    """Plan and height of a record's structure (lot when there is none)."""
    fp = record.get("footprint")
    if not fp:
        return None
    outline = fp.get("structure") or fp["lot"]
    rect = outline["rect"]
    return {
        "width": float(rect["width"]),
        "depth": float(rect["depth"]),
        "angle": float(rect["angle"]),
        "cx": float(rect["cx"]),
        "cy": float(rect["cy"]),
        "area": float(outline["area"]),
        "fill": float(outline["fill_rect"]),
        "mask": str(outline["mask"]),
        "height": float(fp["z_max"]) - float(fp["ground_z"]),
        "ground_z": float(fp["ground_z"]),
        "from": "structure" if fp.get("structure") else "lot",
    }


def summary(record: dict[str, Any]) -> dict[str, Any]:
    """A compact view of one record for callers (MCP, UI)."""
    final = _final(record)
    dims = model_dimensions(record)
    placed = record.get("placed") or {}
    return {
        "id": record["id"],
        "name": record["name"],
        "region": record["region"],
        "ide": record["ide"],
        "kind": final["kind"],
        "subtype": final["subtype"],
        "confidence": round(float(final["confidence"]), 3),
        "source": final.get("source", "auto"),
        "attrs": final.get("attrs", {}),
        "tags": final.get("tags", []),
        "width": round(dims["width"], 2) if dims else None,
        "depth": round(dims["depth"], 2) if dims else None,
        "height": round(dims["height"], 2) if dims else None,
        "placed": int(placed.get("count", 0)),
        "lod": placed.get("lod"),
        "txd": record.get("txd"),
    }


def find_models(
    catalog: Catalog,
    *,
    kind: str | None = None,
    subtype: str | None = None,
    style: str | None = None,
    use: str | None = None,
    size: str | None = None,
    whole: str | None = None,
    region: str | None = None,
    tag: str | None = None,
    name_contains: str | None = None,
    min_confidence: float = 0.0,
    placed_only: bool = False,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Records matching every given filter, most confident first, then by name."""
    needle = name_contains.lower() if name_contains else None
    out = []
    for record in catalog:
        final = _final(record)
        attrs = final.get("attrs") or {}
        if kind is not None and final["kind"] != kind:
            continue
        if subtype is not None and final.get("subtype") != subtype:
            continue
        if style is not None and attrs.get("style") != style:
            continue
        if use is not None and attrs.get("use") != use:
            continue
        if size is not None and attrs.get("size") != size:
            continue
        if whole is not None and attrs.get("whole") != whole:
            continue
        if region is not None and record["region"] != region:
            continue
        if tag is not None and tag not in (final.get("tags") or []):
            continue
        if needle is not None and needle not in str(record["name"]).lower():
            continue
        if float(final["confidence"]) < min_confidence:
            continue
        if placed_only and not (record.get("placed") or {}).get("count"):
            continue
        out.append(record)
    out.sort(key=lambda r: (-float(_final(r)["confidence"]), str(r["name"]).lower()))
    return out if limit is None else out[:limit]


def _rotate(x: float, y: float, degrees: float) -> tuple[float, float]:
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    return x * c - y * s, x * s + y * c


def _iou(a: str, b: str) -> float:
    ma = mask_bits(a)
    best = 0.0
    for candidate in (mask_bits(b), mask_bits(b)[::-1, ::-1]):
        union = int(np.logical_or(ma, candidate).sum())
        if union:
            best = max(best, int(np.logical_and(ma, candidate).sum()) / union)
    return best


def fit_measures(
    dims: dict[str, Any],
    width: float,
    depth: float,
    area: float,
    height: float | None = None,
    mask: str | None = None,
) -> dict[str, float]:
    """The fit measures and ``fit`` for one model against a target (see module doc)."""
    wm, dm = max(dims["width"], 1e-3), max(dims["depth"], 1e-3)
    size_error = math.sqrt((math.log(wm / width) ** 2 + math.log(dm / depth) ** 2) / 2.0)
    aspect_error = abs(math.log((wm / dm) / (width / depth)))
    fill_t = min(1.0, area / (width * depth))
    fill_error = abs(dims["fill"] - fill_t)
    cost = (
        (size_error / SIZE_SCALE) ** 2
        + (aspect_error / ASPECT_SCALE) ** 2
        + (fill_error / FILL_SCALE) ** 2
    )
    out = {
        "size_error": size_error,
        "aspect_error": aspect_error,
        "fill_error": fill_error,
        "scale_width": width / wm,
        "scale_depth": depth / dm,
    }
    if mask is not None:
        iou = _iou(mask, dims["mask"])
        out["shape_iou"] = iou
        cost += ((1.0 - iou) / SHAPE_SCALE) ** 2
    if height is not None and height > 0 and dims["height"] > 0:
        height_error = abs(math.log(dims["height"] / height))
        out["height_error"] = height_error
        cost += (height_error / HEIGHT_SCALE) ** 2
    out["fit"] = math.exp(-cost / 2.0)
    return out


def building_candidates(
    catalog: Catalog,
    *,
    width: float,
    depth: float,
    angle: float = 0.0,
    area: float | None = None,
    height: float | None = None,
    mask: str | None = None,
    style: str | None = None,
    use: str | None = None,
    min_confidence: float = 0.4,
    include_parts: bool = False,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Ranked stock buildings for a target footprint; see the module docstring.

    Only models whose final kind is building, whose ``whole`` attribute is whole (or
    any, with ``include_parts``), with a collision entry and a footprint, at or above
    ``min_confidence``. ``style`` and ``use`` filter when given.
    """
    if width <= 0 or depth <= 0:
        raise ValueError("target width and depth must be positive")
    if depth > width:
        # Turn the target frame by 90 degrees so width is the long side, and its mask
        # with it (the mask's rows run along the depth axis).
        width, depth = depth, width
        angle += 90.0
        if mask is not None:
            mask = mask_hex_from_bits(np.rot90(mask_bits(mask), k=1))
    area = width * depth if area is None else area
    if area <= 0:
        raise ValueError("target area must be positive")
    out = []
    for record in catalog:
        final = _final(record)
        attrs = final.get("attrs") or {}
        if final["kind"] != "building" or float(final["confidence"]) < min_confidence:
            continue
        if not include_parts and attrs.get("whole") != "whole":
            continue
        if style is not None and attrs.get("style") != style:
            continue
        if use is not None and attrs.get("use") != use:
            continue
        if not record.get("col"):
            continue
        dims = model_dimensions(record)
        if dims is None or dims["width"] <= 0 or dims["depth"] <= 0:
            continue
        ratio_w = dims["width"] / width
        ratio_d = dims["depth"] / depth
        if not (
            1 / MAX_SIDE_RATIO <= ratio_w <= MAX_SIDE_RATIO
            and 1 / MAX_SIDE_RATIO <= ratio_d <= MAX_SIDE_RATIO
        ):
            continue
        measures = fit_measures(dims, width, depth, area, height, mask)
        whole_conf = float(
            attrs.get("whole_confidence", 1.0 if final.get("source") != "auto" else 0.5)
        )
        trust = float(final["confidence"]) * whole_conf
        score = measures["fit"] * (0.6 + 0.4 * min(1.0, trust))
        heading = math.fmod(angle - dims["angle"] + 360.0, 360.0)
        candidates = []
        for h in (heading, math.fmod(heading + 180.0, 360.0)):
            dx, dy = _rotate(-dims["cx"], -dims["cy"], h)
            candidates.append((h, dx, dy))
        out.append(
            {
                "name": record["name"],
                "id": record["id"],
                "score": round(score, 4),
                "fit": round(measures["fit"], 4),
                "trust": round(trust, 3),
                "measures": {k: round(v, 4) for k, v in measures.items() if k != "fit"},
                "model": {
                    k: (round(v, 3) if isinstance(v, float) else v)
                    for k, v in dims.items()
                    if k != "mask"
                },
                "heading": round(candidates[0][0], 2),
                "origin_offset": [round(candidates[0][1], 3), round(candidates[0][2], 3)],
                "heading_alt": round(candidates[1][0], 2),
                "origin_offset_alt": [round(candidates[1][1], 3), round(candidates[1][2], 3)],
                "ground_z": round(dims["ground_z"], 3),
                "style": attrs.get("style"),
                "use": attrs.get("use"),
            }
        )
    out.sort(key=lambda c: (-float(c["score"]), str(c["name"]).lower()))
    return out[:limit]


def required_assets(catalog: Catalog, names: Iterable[str]) -> dict[str, Any]:
    """Everything the given models need kept in a base archive.

    For each model: its .dff entry, its texture archive and that archive's parents
    (``txdp``), the .col archive holding its collision model, and its LOD partners
    (every LOD model its stock placements link to), followed transitively with the
    same needs. A .col archive holds many collision models and is kept or dropped
    whole, so ``col_members`` lists every model each kept archive serves.

    Result: {models (sorted, LODs included), lods_added, entries {img: [entry
    names]}, dff, txd, col, col_members {col entry: [model names]}, missing (names
    not in the catalogue), missing_files [(model, what)]}.
    """
    queue = [n.lower() for n in names]
    seen: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    lods_added: list[str] = []
    requested = set(queue)
    while queue:
        key = queue.pop(0)
        if key in seen:
            continue
        record = catalog.get(key)
        if record is None:
            missing.append(key)
            continue
        seen[key] = record
        placed = record.get("placed") or {}
        for lod in [placed.get("lod"), *(placed.get("lod_alternatives") or [])]:
            if lod and str(lod).lower() not in seen:
                if str(lod).lower() not in requested:
                    lods_added.append(str(lod))
                    requested.add(str(lod).lower())
                queue.append(str(lod).lower())

    entries: dict[str, set[str]] = {}
    dff: set[str] = set()
    txd: set[str] = set()
    col: set[str] = set()
    problems: list[tuple[str, str]] = []
    for key in sorted(seen):
        record = seen[key]
        name = str(record["name"])
        if record.get("dff"):
            entries.setdefault(record["dff"]["img"], set()).add(record["dff"]["entry"])
            dff.add(record["dff"]["entry"])
        else:
            problems.append((name, "dff"))
        archives: list[tuple[str, str | None, str]] = []
        if record.get("txd_entry"):
            archives.append(
                (str(record["txd"]), record["txd_entry"]["img"], record["txd_entry"]["entry"])
            )
        elif record.get("txd"):
            archives.append((str(record["txd"]), None, ""))
        for parent in record.get("txd_parents") or []:
            archives.append((str(parent["name"]), parent.get("img"), str(parent["entry"])))
        for archive, img, entry in archives:
            if img is None:
                problems.append((name, f"txd {archive}"))
                continue
            entries.setdefault(img, set()).add(entry)
            txd.add(entry)
        if record.get("col"):
            entries.setdefault(record["col"]["img"], set()).add(record["col"]["entry"])
            col.add(record["col"]["entry"])
        elif (
            not str(name).lower().startswith("lod")
            and (record.get("placed") or {}).get("lod_of_count", 0) == 0
        ):
            problems.append((name, "col"))
    members: dict[str, list[str]] = {}
    for record in catalog:
        c = record.get("col")
        if c and c["entry"] in col:
            members.setdefault(c["entry"], []).append(str(record["name"]))
    return {
        "models": sorted(str(seen[k]["name"]) for k in seen),
        "lods_added": sorted(lods_added, key=str.lower),
        "entries": {img: sorted(v, key=str.lower) for img, v in sorted(entries.items())},
        "dff": sorted(dff, key=str.lower),
        "txd": sorted(txd, key=str.lower),
        "col": sorted(col, key=str.lower),
        "col_members": {k: sorted(v, key=str.lower) for k, v in sorted(members.items())},
        "missing": sorted(missing),
        "missing_files": problems,
    }
