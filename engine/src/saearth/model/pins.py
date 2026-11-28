"""Pinned places: teleport spots the user pins on one map (the runtime plugin's teleport
keys cycle through them in game, with the places the build finds by rule).

Pins are hand edits, so they live in the map's override log (rule 7), in the layer
``pinned_places``, keyed by a stable id made when the pin is added (``user:<16 hex>``)
that renaming, moving or turning does not change. Each feature's props:

    {"name": "<[a-z0-9_]{1,40}>", "x": <m>, "y": <m>, "heading_deg": <deg, optional>}

in map metres from the centre (x east, y north), heading 0 = north, counter-clockwise.
The older recipe setting ``pinned_places`` (a list of the same objects, written by hand)
is still read: each entry is a pin with the id ``recipe:<name>``, and log edits apply
on top of it as on any generated base (a rename or a move is a ``set``, a removal a
``delete``). The recipe file itself is never rewritten for a pin.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from anyascii import anyascii

from saearth.edits import Edit, replay

__all__ = [
    "LAYER",
    "MAX_NAME",
    "NAME_RULE",
    "RESERVED_NAMES",
    "Pin",
    "clean_pin_name",
    "effective_pins",
    "name_problem",
    "new_pin_id",
]

LAYER = "pinned_places"
SETTING = "pinned_places"
MAX_NAME = 40
NAME_RULE = re.compile(r"[a-z0-9_]{1,40}")
RESERVED_NAMES = frozenset({"spawn", "keys"})
"""``spawn`` is the player start in the places file; ``keys`` is its key line."""


@dataclass(frozen=True)
class Pin:
    id: str
    name: str
    x: float
    y: float
    heading_deg: float | None = None
    origin: str = "edit"
    """``edit`` (added through the engine) or ``recipe`` (the recipe setting)."""

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "heading_deg": None if self.heading_deg is None else round(self.heading_deg, 1),
            "origin": self.origin,
        }

    def place_line(self) -> str:
        """The places-file line: ``name x y ground [heading]``."""
        line = f"{self.name} {self.x:.1f} {self.y:.1f} ground"
        if self.heading_deg is not None:
            line += f" {self.heading_deg:.0f}"
        return line


def clean_pin_name(text: str) -> str:
    """A name that follows the rule, made from what the user typed in any script: Latin
    letters lose their accents, other scripts are transliterated (AnyAscii, as map
    folder ids are), everything else becomes ``_``. "Old Mill" -> "old_mill", "Brücke"
    -> "brucke", "Мост" -> "most". Empty when nothing usable is left."""
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    if not re.search(r"[A-Za-z0-9]", folded):
        folded = anyascii(text)
    name = re.sub(r"[^a-z0-9]+", "_", folded.lower()).strip("_")
    name = name[:MAX_NAME].strip("_")
    if name in RESERVED_NAMES:
        name = f"{name}_place"
    return name


def name_problem(name: str) -> str:
    """Why a name cannot be used, in plain words, or "" when it can."""
    if not NAME_RULE.fullmatch(name):
        return (
            "A pin name is 1 to 40 small letters a to z, digits and underscores "
            "(no spaces or other letters): the game's teleport list reads it as one word."
        )
    if name in RESERVED_NAMES:
        return f'"{name}" is used by the game\'s teleport list already.'
    return ""


def new_pin_id(name: str, x: float, y: float, salt: int) -> str:
    """A stable id for a new pin, from its first name and position and the length of
    the log when it was added (so re-adding after a removal gets a new id)."""
    digest = hashlib.sha256(f"{name}|{x:.2f}|{y:.2f}|{salt}".encode()).hexdigest()[:16]
    return f"user:{digest}"


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


def _pin(pid: str, props: Mapping[str, Any], origin: str, half: float) -> Pin | None:
    name = props.get("name")
    x, y = _number(props.get("x")), _number(props.get("y"))
    if not isinstance(name, str) or name_problem(name) or x is None or y is None:
        return None
    if abs(x) > half or abs(y) > half:
        return None
    heading = _number(props.get("heading_deg"))
    return Pin(pid, name, x, y, None if heading is None else heading % 360.0, origin)


def recipe_base(settings: object) -> dict[str, dict[str, Any]]:
    """The recipe setting's pins as base features ``recipe:<name>`` (first of a name)."""
    raw = settings.get(SETTING) if isinstance(settings, Mapping) else None
    base: dict[str, dict[str, Any]] = {}
    if not isinstance(raw, list):
        return base
    for item in raw:
        if isinstance(item, Mapping) and isinstance(item.get("name"), str):
            pid = f"recipe:{item['name']}"
            if pid not in base:
                base[pid] = {k: item[k] for k in ("name", "x", "y", "heading_deg") if k in item}
    return base


def effective_pins(settings: object, edits: Iterable[Edit], half: float) -> list[Pin]:
    """The map's pins: the recipe setting's, then the override log's edits of the
    ``pinned_places`` layer on top, in a stable order (recipe pins in file order, then
    pins in the order they were added). A pin that is not well formed, lies outside the
    core (``half`` metres from the centre) or repeats an earlier pin's name is left
    out."""
    base = recipe_base(settings)
    mine = [e for e in edits if e.layer == LAYER]
    features = replay({LAYER: base}, mine).features.get(LAYER, {})
    pins: list[Pin] = []
    seen: set[str] = set()
    for pid, props in features.items():
        origin = "recipe" if pid.startswith("recipe:") else "edit"
        pin = _pin(pid, props, origin, half)
        if pin is None or pin.name in seen:
            continue
        seen.add(pin.name)
        pins.append(pin)
    return pins
