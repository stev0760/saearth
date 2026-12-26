"""The lived-in kit's rules as data: ``kit`` lines of ``data/kit/stock-kit.txt`` (the
stock models the rules use and the universal defaults) and of the regional preset (the
regional choices, ``data/presets/<preset>.txt``), read into a ``KitStyle``.

Format, one entry per line (``#`` starts a comment)::

    kit model <role> <name> id=<id> [facing=free|along_x|along_y] [axis=x|y] [length=<m>]
        [base=<m>] [weight=<n>] [sink=<m>] [distance=<m>]
    kit <rule> key=value ...

A rule line's keys replace the same keys of earlier lines of that rule, so a preset only
names what its region changes. Unknown rules or keys are errors. Lines that do not start
with ``kit`` are skipped (the preset's other entries belong to other stages). The module
holds no region name and no place: every choice is in the files (docs/spikes/33).

The kit file's folder may hold companion tables of the same form (``COMPANION_FILES``,
today the cemetery fill's ``stock-cemetery.txt`` and the food carts'
``stock-carts.txt``): they are read after the kit file and
before the preset.
"""

from __future__ import annotations

import os
import shlex
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

__all__ = [
    "RULE_KEYS",
    "KitModel",
    "KitStyle",
    "KitStyleError",
    "default_kit_file",
    "load_kit_style",
    "parse_kit_lines",
]

ENV_KIT_FILE = "SAEARTH_KIT_FILE"
COMPANION_FILES = ("stock-cemetery.txt", "stock-carts.txt")
"""Further tables beside the kit file, read after it in this order when present."""

RULE_KEYS: Mapping[str, frozenset[str]] = {
    "keepout": frozenset(
        {"road", "walk", "stair", "building", "water", "object", "sight", "sight_height"}
    ),
    "budget": frozenset(
        {
            "per_km2",
            "per_tile",
            "poles",
            "dynamic",
            "fence_pieces",
            "fence_m",
            "built_buildings",
            "min_km2",
            "lot_m",
            "field_m",
            "field_trees",
            "field_pieces",
            "pylons",
            "graves",
        }
    ),
    "mapped": frozenset({"snap"}),
    "poles": frozenset(
        {
            "roads",
            "setback",
            "behind_walk",
            "min_fronts",
            "mapped_clear",
            "span",
            "open_span",
            "open_fronts",
            "side",
            "skip_classes",
            "skip_share",
            "skip_land",
        }
    ),
    "bins": frozenset({"classes", "min_area", "wall_gap", "share", "bags"}),
    "power": frozenset({"span", "max_span", "minor_span", "minor_max_span", "bend", "snap"}),
    "substation": frozenset({"spacing", "edge", "max", "fence_clear"}),
    "cemetery": frozenset(
        {
            "row",
            "stone",
            "rows",
            "block",
            "aisle",
            "edge",
            "jitter",
            "turn",
            "gap",
            "slope",
            "plot_step",
            "max",
            "min",
            "near",
        }
    ),
    "wires": frozenset(
        {
            "look",
            "pole",
            "pole_width",
            "pole_u",
            "pylon",
            "pylon_width",
            "pylon_u",
            "max_span",
            "line_span",
            "turn",
            "sag",
            "line_sag",
            "clear",
            "tree_reach",
            "tree_top",
            "trees",
        }
    ),
    "clutter": frozenset({"classes", "wall_gap", "per_m2", "max", "containers", "row", "back_lot"}),
    "farm": frozenset({"classes", "bales", "wall_gap"}),
    "carts": frozenset(
        {
            "park_m2",
            "park_per_m2",
            "park_max",
            "inset",
            "back",
            "classes",
            "min_fronts",
            "wall_gap",
            "spacing",
            "max",
        }
    ),
    "lots": frozenset({"classes", "share", "rear", "side", "clear", "height", "look"}),
    "fences": frozenset(
        {
            "chainlink",
            "unknown_in",
            "step",
            "gap",
            "fence_height",
            "wall_height",
            "wall_thick",
            "wood",
            "wall",
            "stone",
            "concrete",
            "hedge",
            "hedge_height",
            "hedge_thick",
            "rails",
            "turned",
        }
    ),
}
"""Every rule and the keys it takes."""

FACINGS = ("free", "along_x", "along_y")


class KitStyleError(ValueError):
    """A kit line is malformed."""


@dataclass(frozen=True)
class KitModel:
    role: str
    name: str
    model_id: int
    facing: str = "free"
    axis: str = ""
    length_m: float = 0.0
    base_m: float = 0.0
    """Half size of the part that stands on the ground, when the model overhangs it (a
    pole's crossarm): the keep-out test uses a square of this size (0: the bounds)."""
    weight: float = 1.0
    """Share of the role's placements that take this model (rules that mix by weight)."""
    sink_m: float = 0.0
    """Metres the model is set into the ground below its lowest point (0: the rule's
    own small sink)."""
    distance_m: float = 0.0
    """Draw distance when the build defines the model itself (a copied model whose
    stock distance is too short for its new use); 0: the stock distance."""


@dataclass(frozen=True)
class KitStyle:
    models: tuple[KitModel, ...] = ()
    rules: Mapping[str, Mapping[str, str]] = field(default_factory=dict)

    def roles(self, role: str) -> tuple[KitModel, ...]:
        return tuple(m for m in self.models if m.role == role)

    def text(self, rule: str, key: str, default: str = "") -> str:
        return str(self.rules.get(rule, {}).get(key, default))

    def num(self, rule: str, key: str, default: float = 0.0) -> float:
        value = self.rules.get(rule, {}).get(key)
        if value is None:
            return default
        try:
            return float(value)
        except ValueError as exc:
            raise KitStyleError(f"kit {rule} {key}={value!r} is not a number") from exc

    def words(self, rule: str, key: str) -> frozenset[str]:
        return frozenset(v for v in self.text(rule, key).split(",") if v)


def parse_kit_lines(
    text: str,
    where: str = "kit",
    base: KitStyle | None = None,
) -> KitStyle:
    """The ``kit`` lines of ``text`` on top of ``base`` (models are added; a model of the
    same role and name replaces the earlier one; rule keys replace earlier keys)."""
    models: dict[tuple[str, str], KitModel] = {}
    if base is not None:
        models = {(m.role, m.name.lower()): m for m in base.models}
    rules: dict[str, dict[str, str]] = {
        k: dict(v) for k, v in (base.rules.items() if base is not None else ())
    }
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        at = f"{where}:{number}"
        try:
            words = shlex.split(line)
        except ValueError as err:
            raise KitStyleError(f"{at}: {err}") from err
        if words[0] != "kit":
            continue
        if len(words) < 2:
            raise KitStyleError(f"{at}: kit needs an entry")
        entry, rest = words[1], words[2:]
        if entry == "region":
            continue
        if entry == "model":
            if len(rest) < 2:
                raise KitStyleError(f"{at}: kit model takes a role and a name")
            pairs = _pairs(rest[2:], at)
            unknown = set(pairs) - {
                "id",
                "facing",
                "axis",
                "length",
                "base",
                "weight",
                "sink",
                "distance",
            }
            if unknown:
                raise KitStyleError(f"{at}: unknown kit model keys {sorted(unknown)}")
            if "id" not in pairs:
                raise KitStyleError(f"{at}: kit model needs id=")
            facing = pairs.get("facing", "free")
            if facing not in FACINGS:
                raise KitStyleError(f"{at}: facing must be one of {FACINGS}")
            axis = pairs.get("axis", "")
            if axis not in ("", "x", "y"):
                raise KitStyleError(f"{at}: axis must be x or y")
            try:
                model_id = int(pairs["id"])
                length = float(pairs.get("length", "0"))
                base_m = float(pairs.get("base", "0"))
                weight = float(pairs.get("weight", "1"))
                sink = float(pairs.get("sink", "0"))
                distance = float(pairs.get("distance", "0"))
            except ValueError as exc:
                raise KitStyleError(f"{at}: bad number in kit model") from exc
            if weight < 0 or sink < 0 or distance < 0:
                raise KitStyleError(f"{at}: weight, sink and distance cannot be negative")
            role, name = rest[0], rest[1]
            models[(role, name.lower())] = KitModel(
                role, name, model_id, facing, axis, length, base_m, weight, sink, distance
            )
            continue
        if entry not in RULE_KEYS:
            raise KitStyleError(f"{at}: unknown kit rule {entry!r}")
        pairs = _pairs(rest, at)
        unknown = set(pairs) - RULE_KEYS[entry]
        if unknown:
            raise KitStyleError(f"{at}: unknown kit {entry} keys {sorted(unknown)}")
        rules.setdefault(entry, {}).update(pairs)
    ordered = tuple(models[k] for k in sorted(models))
    return KitStyle(ordered, {k: dict(sorted(v.items())) for k, v in sorted(rules.items())})


def _pairs(items: list[str], at: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise KitStyleError(f"{at}: expected key=value, got {item!r}")
        key, value = item.split("=", 1)
        out[key] = value
    return out


def default_kit_file() -> Path | None:
    """``SAEARTH_KIT_FILE`` if set, else ``data/kit/stock-kit.txt`` of the checkout."""
    env = os.environ.get(ENV_KIT_FILE)
    if env:
        return Path(env)
    path = Path(__file__).resolve().parents[4] / "data" / "kit" / "stock-kit.txt"
    return path if path.is_file() else None


def load_kit_style(preset: str | Path | None = None, kit_file: Path | None = None) -> KitStyle:
    """The kit file's lines, then the preset's ``kit`` lines on top (``preset``: a name in
    the presets folder or a path; None: the kit file alone)."""
    from saearth.generate.building_preset import default_presets_dir

    path = kit_file or default_kit_file()
    if path is None:
        raise KitStyleError("no data/kit/stock-kit.txt")
    style = parse_kit_lines(path.read_text(encoding="utf-8"), str(path.name))
    for name in COMPANION_FILES:
        companion = path.with_name(name)
        if companion != path and companion.is_file():
            style = parse_kit_lines(companion.read_text(encoding="utf-8"), name, style)
    if preset is None:
        return style
    ppath = Path(preset)
    if not ppath.suffix:
        folder = default_presets_dir()
        if folder is None:
            raise KitStyleError("no data/presets folder")
        ppath = folder / f"{preset}.txt"
    return parse_kit_lines(ppath.read_text(encoding="utf-8"), ppath.name, style)
