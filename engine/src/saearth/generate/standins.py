"""Stock stand-ins: a stock model in place of an extruded building, where one fits.

The stock set is mostly one-off pieces (docs/research/stock-catalog-survey.md), but for
a few classes a stock model is clearly better than an extrusion: a barn, a small
country church with its spire, a fuel station canopy. The regional preset lists, per
class, the stock models (by name only) that may stand in (``standin`` lines of
``saearth.generate.building_preset``); this module decides, per building, whether one
of them fits the footprint and how to place it.

Fit: the footprint's oriented rectangle against the model's footprint (from the
catalogue, ``saearth.catalog.query.model_dimensions``), with the catalogue's own
measures (``fit_measures``): a model is used only when its size error (log ratio of
the sides) is at most the rule's ``max_error`` and its aspect error at most
``MAX_ASPECT_ERROR``. The best fit wins, ties by name; the heading (one of the two
that line up the long sides) is the one whose model front points closer to the street
when the building has one, else the first. Nothing here is random.

What a placement costs (``StandinPlan.cost``): one object definition per distinct model
(the slim base archive drops the exterior definitions, so each one comes back in the
map's own IDE), its model file copied loose into the build folder, its collision entry
copied into the map's collision file, and one placed object per building.
"""

from __future__ import annotations

import functools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from saearth.catalog.query import fit_measures
from saearth.generate._buildgeom import oriented_rectangle
from saearth.generate.building_preset import StandinRule
from saearth.model.buildings import Building

__all__ = [
    "MAX_ASPECT_ERROR",
    "Standin",
    "StandinPlan",
    "StandinRule",
    "choose_standins",
]

MAX_ASPECT_ERROR = 0.35
"""Own choice: the model's side ratio within about 40 % of the footprint's."""


@dataclass(frozen=True)
class Standin:
    building_id: str
    model: str
    x: float
    y: float
    """Where the model's origin goes (local metres)."""
    heading_deg: float
    """Rotation about Z, counter-clockwise from the model's own frame."""
    size_error: float
    aspect_error: float
    fit: float
    footprint: tuple[float, float, float]
    """Centre x, y and the area of the footprint's oriented rectangle."""


@dataclass(frozen=True, eq=False)
class StandinPlan:
    placements: tuple[Standin, ...]
    rejected: Mapping[str, int] = field(default_factory=dict)
    """Why buildings of a stand-in class kept their extrusion."""

    def cost(self) -> dict[str, int]:
        """Definitions, model files, collision entries and placed objects."""
        models = {p.model for p in self.placements}
        return {
            "definitions": len(models),
            "model_files": len(models),
            "collision_entries": len(models),
            "objects": len(self.placements),
        }


def _rotate(x: float, y: float, degrees: float) -> tuple[float, float]:
    r = math.radians(degrees)
    c, s = math.cos(r), math.sin(r)
    return (x * c - y * s, x * s + y * c)


def _facing(heading: float, front: tuple[float, float]) -> float:
    """Minus the cosine between the model's -Y side, turned by ``heading``, and the
    direction to the street (smaller is better)."""
    fx, fy = _rotate(0.0, -1.0, heading)
    return -(fx * front[0] + fy * front[1])


def choose_standins(
    buildings: Sequence[Building],
    classes: Mapping[str, str],
    rules: Sequence[StandinRule],
    dims: Mapping[str, Mapping[str, Any]],
    fronts: Mapping[str, tuple[float, float]] | None = None,
    ground: Callable[[str, float, float, float], str | None] | None = None,
) -> StandinPlan:
    """Stand-ins for the buildings whose class (``classes[id]``, the class the rules
    use) has a rule. ``dims``: model name -> ``model_dimensions`` of its catalogue
    record (models missing from it are skipped). ``fronts``: building ID -> unit
    direction to its street. ``ground(model, x, y, heading)``: why the placed model
    cannot stand on the ground there (``standin_pad.slope_reason``), or None; a building
    it refuses keeps its extrusion (``<class>: slope``)."""
    by_cls: dict[str, list[StandinRule]] = {}
    for rule in rules:
        by_cls.setdefault(rule.cls, []).append(rule)
    placements: list[Standin] = []
    rejected: dict[str, int] = {}

    def reject(why: str) -> None:
        rejected[why] = rejected.get(why, 0) + 1

    for b in sorted(buildings, key=lambda x: x.id):
        cls = classes.get(b.id)
        if cls not in by_cls or b.kind == "part":  # a stand-in takes a whole building
            continue
        tags = set(b.use_tags)
        cands = [r for r in by_cls[cls] if all(t in tags for t in r.tags)]
        if not cands:
            reject(f"{cls}: tags")
            continue
        centre, axis, half_l, half_w = oriented_rectangle(b.outer)
        width, depth = 2.0 * half_l, 2.0 * half_w
        if width <= 0.5 or depth <= 0.5:
            reject(f"{cls}: degenerate")
            continue
        angle = math.degrees(math.atan2(float(axis[1]), float(axis[0])))
        best: tuple[float, str, dict[str, float], float] | None = None
        for rule in cands:
            for model in rule.models:
                d = dims.get(model)
                if d is None or d["width"] <= 0 or d["depth"] <= 0:
                    continue
                m = fit_measures(dict(d), width, depth, b.area_m2)
                if m["size_error"] > rule.max_error or m["aspect_error"] > MAX_ASPECT_ERROR:
                    continue
                key = (-m["fit"], model)
                if best is None or key < (-best[0], best[1]):
                    best = (m["fit"], model, m, rule.max_error)
        if best is None:
            reject(f"{cls}: no model fits")
            continue
        fit, model, measures, _ = best
        d = dims[model]
        heading = math.fmod(angle - float(d["angle"]) + 360.0, 360.0)
        options = [heading, math.fmod(heading + 180.0, 360.0)]
        front = (fronts or {}).get(b.id)
        if front is not None:
            # The model's front is taken as its -Y side (the stock convention for
            # buildings facing a street is not known; this only picks between two).
            options.sort(key=functools.partial(_facing, front=front))
        h = options[0]
        dx, dy = _rotate(-float(d["cx"]), -float(d["cy"]), h)
        if ground is not None and ground(model, float(centre[0]) + dx, float(centre[1]) + dy, h):
            reject(f"{cls}: slope")
            continue
        placements.append(
            Standin(
                b.id,
                model,
                float(centre[0]) + dx,
                float(centre[1]) + dy,
                h,
                measures["size_error"],
                measures["aspect_error"],
                fit,
                (float(centre[0]), float(centre[1]), width * depth),
            )
        )
    return StandinPlan(tuple(placements), dict(sorted(rejected.items())))
