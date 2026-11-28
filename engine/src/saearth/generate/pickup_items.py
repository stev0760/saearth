"""What the game writer puts at a pick: game model ids, ammo and weights per kind.

Read from ``data/pickups/stock-items.txt`` (format in that folder's README, "Game
items"). Names, ids and counts only. In short:

    item <kind> model=<id> [ammo=<n>]
    variant <class> <name> model=<id> [ammo=<n>] weight=<n>
    tag <model name> id=<id> weight=<n>
    tag_face -x|+x|-y|+y
    tag_height <m>
    ramp <model name> id=<id> length=<m> lip=<m> width=<m>
    vehicle <kind> <name> model=<id> weight=<n>

A kind with ``variant=<class>`` in the rules file takes one of that class's variants per
pick, drawn by weight from a hash of the recipe seed and the pick's ID (so a pick keeps
its weapon until it moves or the seed changes).
"""

from __future__ import annotations

import hashlib
import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from saearth.generate.pickup_rules import default_pickups_dir

__all__ = [
    "DEFAULT_ITEMS",
    "Item",
    "PickupItems",
    "PickupItemsError",
    "Ramp",
    "TagModel",
    "load_pickup_items",
    "parse_pickup_items",
    "weighted_choice",
]

DEFAULT_ITEMS = "stock-items"
TAG_FACES = {"-x": 180.0, "+x": 0.0, "-y": 270.0, "+y": 90.0}
"""Angle of the model's facing axis from its +X axis, counter-clockwise, degrees."""


class PickupItemsError(ValueError):
    """The items file has a line the writer cannot use."""


@dataclass(frozen=True)
class Item:
    name: str
    model_id: int
    ammo: int = 0
    weight: float = 1.0


@dataclass(frozen=True)
class TagModel:
    name: str
    model_id: int
    weight: float


@dataclass(frozen=True)
class Ramp:
    name: str
    model_id: int
    length_m: float
    lip_m: float
    width_m: float


@dataclass(frozen=True)
class PickupItems:
    name: str
    items: Mapping[str, Item]
    """Per kind with one model."""
    variants: Mapping[str, tuple[Item, ...]]
    """Per weapon class."""
    vehicles: Mapping[str, tuple[Item, ...]]
    """Per hidden-vehicle kind."""
    tags: tuple[TagModel, ...]
    tag_face_deg: float
    tag_height_m: float
    ramp: Ramp | None

    def for_kind(self, kind: str, variant: str | None) -> tuple[Item, ...]:
        """The items a pick of the kind may get (one, or the class's variants)."""
        if variant is not None and variant in self.variants:
            return self.variants[variant]
        if kind in self.items:
            return (self.items[kind],)
        if kind in self.vehicles:
            return self.vehicles[kind]
        return ()


def weighted_choice(options: Sequence[Item | TagModel], key: str) -> int:
    """Index of the option chosen for ``key`` by weight (a hash, no random state)."""
    total = sum(o.weight for o in options)
    if not options or total <= 0:
        raise ValueError("nothing to choose from")
    u = int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:12], 16) / float(1 << 48)
    acc = 0.0
    for i, o in enumerate(options):
        acc += o.weight / total
        if u < acc:
            return i
    return len(options) - 1


def _fields(tokens: Sequence[str], where: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for tok in tokens:
        key, sep, value = tok.partition("=")
        if not sep or not key or key in out:
            raise PickupItemsError(f"{where}: expected key=value once, found {tok!r}")
        out[key] = value
    return out


def _int(f: Mapping[str, str], key: str, where: str, default: int | None = None) -> int:
    if key not in f:
        if default is None:
            raise PickupItemsError(f"{where}: {key}= is missing")
        return default
    try:
        return int(f[key])
    except ValueError:
        raise PickupItemsError(f"{where}: {key} must be a whole number") from None


def _float(f: Mapping[str, str], key: str, where: str, default: float | None = None) -> float:
    if key not in f:
        if default is None:
            raise PickupItemsError(f"{where}: {key}= is missing")
        return default
    try:
        v = float(f[key])
    except ValueError:
        raise PickupItemsError(f"{where}: {key} must be a number") from None
    if v != v or v < 0:
        raise PickupItemsError(f"{where}: {key} must be a positive number")
    return v


def parse_pickup_items(text: str, name: str = DEFAULT_ITEMS) -> PickupItems:
    items: dict[str, Item] = {}
    variants: dict[str, list[Item]] = {}
    vehicles: dict[str, list[Item]] = {}
    tags: list[TagModel] = []
    face = TAG_FACES["-x"]
    height = 1.6
    ramp: Ramp | None = None
    for n, raw in enumerate(text.splitlines(), start=1):
        where = f"{name}:{n}"
        try:
            tokens = shlex.split(raw, comments=True, posix=True)
        except ValueError as exc:
            raise PickupItemsError(f"{where}: {exc}") from None
        if not tokens:
            continue
        head, rest = tokens[0], tokens[1:]
        if head == "item" and rest:
            f = _fields(rest[1:], where)
            items[rest[0]] = Item(rest[0], _int(f, "model", where), _int(f, "ammo", where, 0))
        elif head in ("variant", "vehicle") and len(rest) >= 2:
            f = _fields(rest[2:], where)
            item = Item(
                rest[1],
                _int(f, "model", where),
                _int(f, "ammo", where, 0),
                _float(f, "weight", where, 1.0),
            )
            (variants if head == "variant" else vehicles).setdefault(rest[0], []).append(item)
        elif head == "tag" and rest:
            f = _fields(rest[1:], where)
            tags.append(TagModel(rest[0], _int(f, "id", where), _float(f, "weight", where, 1.0)))
        elif head == "tag_face" and len(rest) == 1 and rest[0] in TAG_FACES:
            face = TAG_FACES[rest[0]]
        elif head == "tag_height" and len(rest) == 1:
            height = _float({"h": rest[0]}, "h", where)
        elif head == "ramp" and rest:
            f = _fields(rest[1:], where)
            ramp = Ramp(
                rest[0],
                _int(f, "id", where),
                _float(f, "length", where),
                _float(f, "lip", where),
                _float(f, "width", where),
            )
        else:
            raise PickupItemsError(f"{where}: cannot read {raw.strip()!r}")
    for group in (*variants.values(), *vehicles.values()):
        if sum(i.weight for i in group) <= 0:
            raise PickupItemsError(f"{name}: a group has no weight")
    for item in (*items.values(), *(i for g in variants.values() for i in g)):
        if not 1 <= item.model_id <= 19999 or not 0 <= item.ammo <= 99999:
            raise PickupItemsError(f"{name}: {item.name} has a bad model or ammo")
    for item in (i for g in vehicles.values() for i in g):
        if not 400 <= item.model_id <= 611:
            raise PickupItemsError(f"{name}: {item.name} is not a vehicle id")
    return PickupItems(
        name,
        items,
        {k: tuple(v) for k, v in variants.items()},
        {k: tuple(v) for k, v in vehicles.items()},
        tuple(tags),
        face,
        height,
        ramp,
    )


def load_pickup_items(name: str = DEFAULT_ITEMS, directory: Path | None = None) -> PickupItems:
    path = Path(name)
    if not path.suffix:
        base = directory or default_pickups_dir()
        if base is None:
            raise PickupItemsError("no pickups directory found")
        path = base / f"{name}.txt"
    return parse_pickup_items(path.read_text(encoding="utf-8"), path.stem)
