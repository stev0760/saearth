"""Hand edits of the name boards, read from the override log (rule 7; docs/spikes/60).

A board's stable id is ``sign:<building id>|<place id>``: the building's footprint id and
the place whose name it shows (its feature id in the map data, or ``user:<hex>`` for a
board added by hand). Never an index, so ids hold across rebuilds of the same data.

Layer ``name_signs``:

- ``delete``: no board for that place on that building;
- ``set``: ``text`` (what the board says, instead of the mapped name), ``size``
  (``normal`` or ``big``), ``along_m`` (the board's centre along the street wall, metres
  from the wall's start; out of range is clamped onto the wall), ``height_m`` (the
  board's centre above the building's floor). A null value restores the rule's choice;
- ``add``: a board on a building that got none, feature ``sign:<building>|user:<hex>``,
  props ``{"text": ..., "kind": "shop" | "food" | "office" | ...}`` plus the ``set`` keys.

Text typed by a user goes through exactly the checks map names go through
(``signs.sign_name``: cleaned, every character drawable by a bundled font); a text that
fails is left out with that reason. Text is data, never instructions; boards carry text
only, no logos.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from saearth.edits import Edit, replay

__all__ = [
    "KINDS",
    "NAME_SIGNS_LAYER",
    "SignEdits",
    "check_sign_props",
    "sign_edits",
    "sign_id",
    "split_sign_id",
]

NAME_SIGNS_LAYER = "name_signs"
MAX_TEXT = 60
SIZES = ("normal", "big")
KINDS: Mapping[str, tuple[tuple[str, str], ...]] = {
    "shop": (("shop", "yes"),),
    "food": (("amenity", "restaurant"),),
    "office": (("office", "yes"),),
    "health": (("amenity", "clinic"),),
    "civic": (("amenity", "townhall"),),
    "other": (("amenity", "yes"),),
}
"""Tags a hand-added board's place gets, so the preset's sign kinds style it."""
KEYS = ("text", "size", "along_m", "height_m", "kind")


def sign_id(building: str, place: str) -> str:
    return f"sign:{building}|{place}"


def split_sign_id(feature: str) -> tuple[str, str] | None:
    if not feature.startswith("sign:") or "|" not in feature:
        return None
    building, _, place = feature[5:].partition("|")
    return (building, place) if building and place else None


def check_sign_props(props: Mapping[str, Any], *, adding: bool = False) -> list[str]:
    """Why a sign edit cannot be applied, in plain words (empty: it can)."""
    problems = []
    for key, value in props.items():
        if key not in KEYS:
            problems.append(f"{key}: not a name-board property ({', '.join(KEYS)})")
        elif value is None:
            continue
        elif key == "text":
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= MAX_TEXT:
                problems.append(f"text: 1 to {MAX_TEXT} characters")
        elif key == "size" and value not in SIZES:
            problems.append(f"size: {' or '.join(SIZES)}")
        elif key == "kind" and value not in KINDS:
            problems.append(f"kind: one of {', '.join(KINDS)}")
        elif key in ("along_m", "height_m"):
            hi = 500.0 if key == "along_m" else 60.0
            if (
                isinstance(value, bool)
                or not isinstance(value, int | float)
                or not 0 <= value <= hi
            ):
                problems.append(f"{key}: a number from 0 to {hi:g}")
    if adding and not (isinstance(props.get("text"), str) and props["text"].strip()):
        problems.append("text: a new board needs its text")
    return problems


@dataclass(frozen=True)
class SignEdits:
    removed: frozenset[str] = frozenset()
    """Place ids whose board is removed."""
    props: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    """Place id -> the set keys in effect."""
    added: Mapping[str, tuple[str, Mapping[str, Any]]] = field(default_factory=dict)
    """Hand-added place id -> (building id, props)."""
    orphans: tuple[tuple[int, str, str], ...] = ()


def sign_edits(edits: Iterable[Edit]) -> SignEdits:
    """The ``name_signs`` edits in effect (replayed: a later delete withdraws an add)."""
    mine = [e for e in edits if e.layer == NAME_SIGNS_LAYER]
    orphans: list[tuple[int, str, str]] = []
    good: list[Edit] = []
    for e in mine:
        parts = split_sign_id(e.feature)
        if parts is None:
            orphans.append((e.seq, e.feature, "not a board id (sign:<building>|<place>)"))
            continue
        bad = check_sign_props(e.props or {}, adding=e.op == "add")
        if bad:
            orphans.append((e.seq, e.feature, "; ".join(bad)))
            continue
        good.append(e)
    # Generated boards are the base that set and delete apply to; it is not known
    # here, so every edited feature id stands in the base unless it was added.
    added_ids = {e.feature for e in good if e.op == "add"}
    base: dict[str, dict[str, Any]] = {e.feature: {} for e in good if e.feature not in added_ids}
    result = replay({NAME_SIGNS_LAYER: base}, good)
    features = result.features.get(NAME_SIGNS_LAYER, {})
    removed = set()
    props: dict[str, dict[str, Any]] = {}
    added: dict[str, tuple[str, dict[str, Any]]] = {}
    for feature in sorted({e.feature for e in good}):
        building, place = split_sign_id(feature) or ("", "")
        if feature not in features:
            if feature not in added_ids:
                removed.add(place)
            continue
        p = {k: v for k, v in features[feature].items() if v is not None}
        if feature in added_ids:
            added[place] = (building, p)
        elif p:
            props[place] = p
    orphans += [(o.edit.seq, o.edit.feature, o.reason) for o in result.orphans]
    return SignEdits(frozenset(removed), props, added, tuple(sorted(orphans)))
