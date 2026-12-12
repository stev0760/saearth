"""Hand edits to building footprints, read from the override log (rule 7).

Layer ``buildings``, keyed by the footprint's stable id (``osm:way/1``, ``gers:<uuid>``;
an Overture footprint derived from OSM also answers to its OSM id):

- ``delete``: the building is left out (read where the buildings stage drops them);
- ``set``: change what the generator decides from, before any rule runs:
  ``height_m`` (1 to 300, taken as a mapped height), ``levels`` (1 to 80, taken as mapped
  storeys) and ``building`` (a building value of ``TYPE_CLASSES``, e.g. ``house``,
  ``retail``, ``hospital``, ``university``: the class follows from it as from a mapped
  tag). A null value restores the mapped value. A look can be chosen too, limited to
  what the regional preset has: ``facade`` (a wall set), ``roof`` (a roof look) and
  ``shopfront`` (``on``/``off``); those are read where the styles are chosen
  (``look_overrides``, ``saearth.generate.building_style.choose_styles``). ``model``
  (``assets/<sha256>.glb``, a file in the map's ``assets`` folder) draws the user's own
  model in the building's place (``model_overrides``, decision 0017).

Anything else (an unknown key, a bad value, a building that no longer exists) is not
applied and comes back as an orphan with the reason. Values are data, never
instructions.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from saearth.edits import Edit
from saearth.generate.custom_models import ASSET_RE
from saearth.model.buildings import TYPE_CLASSES, Building, type_class_for

__all__ = [
    "BUILDINGS_LAYER",
    "EDIT_KEYS",
    "LOOK_KEYS",
    "Looks",
    "apply_building_edits",
    "check_building_edit",
    "edited_building_values",
    "look_overrides",
    "looks_of",
    "model_overrides",
]

BUILDINGS_LAYER = "buildings"
LOOK_KEYS = ("facade", "roof", "shopfront")
MODEL_KEY = "model"
EDIT_KEYS = ("height_m", "levels", "building", *LOOK_KEYS, MODEL_KEY)


@dataclasses.dataclass(frozen=True)
class Looks:
    facades: frozenset[str]
    roofs: frozenset[str]


def looks_of(preset: Any) -> Looks:
    """The wall sets and roof looks a ``BuildingPreset`` has."""
    roofs: set[str] = set()
    for c in preset.classes.values():
        roofs |= {n for n, _ in c.roofs} | {n for n, _ in c.flat}
    return Looks(frozenset(preset.facades), frozenset(roofs))


def check_building_edit(props: Mapping[str, Any], looks: Looks | None = None) -> list[str]:
    """Why a ``set`` cannot be applied, in plain words (empty: it can). With ``looks``
    the facade and roof names are checked against the preset's."""
    problems = []
    for key, value in props.items():
        if key in LOOK_KEYS and value is not None:
            if key == "shopfront" and value not in ("on", "off"):
                problems.append("shopfront: on or off")
            elif key in ("facade", "roof") and not isinstance(value, str):
                problems.append(f"{key}: a look name")
            elif looks is not None and key == "facade" and value not in looks.facades:
                problems.append(f"facade: one of {', '.join(sorted(looks.facades))}")
            elif looks is not None and key == "roof" and value not in looks.roofs:
                problems.append(f"roof: one of {', '.join(sorted(looks.roofs))}")
            continue
        if key not in EDIT_KEYS:
            problems.append(f"{key}: not an editable building property ({', '.join(EDIT_KEYS)})")
        elif value is None:
            continue
        elif key in ("height_m", "levels"):
            lo, hi = (1.0, 300.0) if key == "height_m" else (1.0, 80.0)
            if (
                isinstance(value, bool)
                or not isinstance(value, int | float)
                or not lo <= value <= hi
            ):
                problems.append(f"{key}: a number from {lo:g} to {hi:g}")
        elif key == MODEL_KEY and (not isinstance(value, str) or not ASSET_RE.match(value)):
            problems.append("model: a file of the map's assets folder (assets/<sha256>.glb)")
        elif key == "building" and value not in TYPE_CLASSES:
            problems.append(f"building: one of {', '.join(sorted(TYPE_CLASSES))}")
    return problems


def edited_building_values(edits: Iterable[Edit] | None) -> frozenset[str]:
    """The features (ids as edited: ``gers:...`` or ``osm:way/...``) whose building value
    a ``set`` edit gives (a later null or delete takes it back). The shopping-centre rule
    leaves them as the edit says (``saearth.generate.retail_parks``)."""
    out: set[str] = set()
    for e in edits or ():
        if e.layer != BUILDINGS_LAYER:
            continue
        if e.op == "delete":
            out.discard(e.feature)
            continue
        if e.op != "set" or "building" not in e.props or check_building_edit(e.props):
            continue
        if e.props["building"] is None:
            out.discard(e.feature)
        else:
            out.add(e.feature)
    return frozenset(out)


def look_overrides(edits: Iterable[Edit]) -> dict[str, dict[str, str]]:
    """Building id -> the look keys in effect (facade, roof, shopfront), from the
    ``buildings`` set edits (a later delete of the building drops them)."""
    out: dict[str, dict[str, str]] = {}
    for e in edits:
        if e.layer != BUILDINGS_LAYER:
            continue
        if e.op == "delete":
            out.pop(e.feature, None)
            continue
        if e.op != "set" or check_building_edit(e.props):
            continue
        cur = out.setdefault(e.feature, {})
        for key in LOOK_KEYS:
            if key in e.props:
                if e.props[key] is None:
                    cur.pop(key, None)
                else:
                    cur[key] = str(e.props[key])
        if not cur:
            out.pop(e.feature, None)
    return out


def model_overrides(edits: Iterable[Edit]) -> dict[str, str]:
    """Building id (as edited) -> the model file in effect (``assets/<sha256>.glb``),
    from the ``buildings`` set edits; a null ``model`` or a delete of the building takes
    it back."""
    out: dict[str, str] = {}
    for e in edits:
        if e.layer != BUILDINGS_LAYER:
            continue
        if e.op == "delete":
            out.pop(e.feature, None)
            continue
        if e.op != "set" or MODEL_KEY not in e.props or check_building_edit(e.props):
            continue
        if e.props[MODEL_KEY] is None:
            out.pop(e.feature, None)
        else:
            out[e.feature] = str(e.props[MODEL_KEY])
    return out


def apply_building_edits(
    buildings: Sequence[Building], edits: Iterable[Edit]
) -> tuple[list[Building], list[tuple[str, str]], list[tuple[int, str, str]]]:
    """(buildings with the ``set`` edits applied, applied (id, what), orphans (seq, id,
    why)). Deletes are left to the buildings stage (``deleted_features``)."""
    merged: dict[str, dict[str, Any]] = {}
    seq_of: dict[str, int] = {}
    orphans: list[tuple[int, str, str]] = []
    for e in edits:
        if e.layer != BUILDINGS_LAYER:
            continue
        if e.op == "delete":
            merged.pop(e.feature, None)
            continue
        if e.op != "set":
            orphans.append((e.seq, e.feature, "adding buildings is not supported yet"))
            continue
        bad = check_building_edit(e.props)
        if bad:
            orphans.append((e.seq, e.feature, "; ".join(bad)))
            continue
        merged.setdefault(e.feature, {}).update(e.props)
        seq_of[e.feature] = e.seq
    out: list[Building] = []
    applied: list[tuple[str, str]] = []
    seen: set[str] = set()
    for b in buildings:
        key = b.id if b.id in merged else (b.osm_ref if b.osm_ref in merged else None)
        if key is None:
            out.append(b)
            continue
        seen.add(key)
        props = merged[key]
        changes: dict[str, Any] = {}
        if "height_m" in props:
            changes["tag_height_m"] = (
                None if props["height_m"] is None else float(props["height_m"])
            )
        if "levels" in props:
            changes["tag_levels"] = None if props["levels"] is None else float(props["levels"])
        if props.get("building") is not None:
            tag = str(props["building"])
            tags = dict(b.use_tags)
            changes["building_tag"] = tag
            changes["type_class"] = type_class_for(tags, tag, b.on_campus)
        out.append(dataclasses.replace(b, **changes))
        applied.append((b.id, ", ".join(f"{k}={v}" for k, v in sorted(props.items()))))
    for key in sorted(set(merged) - seen):
        orphans.append((seq_of.get(key, -1), key, "no building with this id in the map data"))
    return out, applied, sorted(orphans)
