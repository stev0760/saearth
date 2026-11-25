"""Which stock vehicle stands at which kind of place (parked-vehicle generators).

One table, ``VEHICLE_KINDS``: a place kind (``car``, ``light_aircraft``, ``police`` ...)
to the stock vehicles that may stand there, by name and model id only (no assets,
rule 1). The first entry of a kind is its primary vehicle: the first generator of
every place of that kind gets it (so the one apron at a small airfield always gets a
Dodo), later ones pick by weight from a hash of their stable ID.

``car`` is the random generator (model -1): the game picks a car from the zone's
traffic mix (popcycle car groups among the models it has loaded), never a boat and
never anything longer than 8 m.

Sizes: ``radius`` is the model's bounding-sphere radius and ``half_length`` /
``half_width`` half its collision box, measured on the 1.0 US vehicle models (the
embedded collision of each ``.dff`` in ``models/gta3.img``); they are numbers about the
models, not data from them. The game will not spawn a generator's vehicle while another
vehicle or a pedestrian lies within the sum of the two radii
(``CCarGenerator::CheckForBlockage``), so the stage spaces generators by them.

``read_vehicle_ids`` reads ``data/vehicles.ide`` from the user's install at build time
(read only) and ``check_vehicle_table`` reports table entries the install does not
define, so a wrong id never reaches a game file.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "RANDOM_CAR",
    "VEHICLE_KINDS",
    "VehicleModel",
    "check_vehicle_table",
    "read_vehicle_ids",
]


@dataclass(frozen=True)
class VehicleModel:
    name: str
    """Stock model name (``vehicles.ide``), or ``random`` for model -1."""
    model_id: int
    weight: float
    radius: float
    half_length: float
    half_width: float
    water: bool = False
    """A boat: stands on the water surface, not the ground."""


RANDOM_CAR = VehicleModel("random", -1, 1.0, 2.9, 2.6, 1.15)
"""A typical saloon's size (premier, sentinel: radius 2.8) with a little margin."""


def _v(
    name: str, model_id: int, weight: float, radius: float, length: float, width: float
) -> VehicleModel:
    return VehicleModel(name, model_id, weight, radius, length / 2, width / 2)


def _boat(
    name: str, model_id: int, weight: float, radius: float, length: float, width: float
) -> VehicleModel:
    return VehicleModel(name, model_id, weight, radius, length / 2, width / 2, water=True)


VEHICLE_KINDS: Mapping[str, tuple[VehicleModel, ...]] = {
    "car": (RANDOM_CAR,),
    "light_aircraft": (
        _v("dodo", 593, 4.0, 6.62, 10.68, 12.56),
        _v("cropdust", 512, 1.0, 5.99, 6.06, 11.14),
        _v("stunt", 513, 1.0, 4.68, 6.67, 8.70),
    ),
    "helicopter": (
        _v("maverick", 487, 2.0, 5.50, 11.10, 2.32),
        _v("sparrow", 469, 1.0, 4.90, 10.48, 2.42),
    ),
    "police": (
        _v("copcarru", 599, 1.0, 2.96, 5.91, 2.92),
        _v("copcarla", 596, 1.0, 2.76, 5.54, 2.41),
    ),
    "fire": (
        _v("firetruk", 407, 2.0, 4.18, 8.39, 2.85),
        _v("firela", 544, 1.0, 4.96, 10.35, 2.81),
    ),
    "ambulance": (_v("ambulan", 416, 1.0, 3.93, 7.28, 2.71),),
    "farm": (
        _v("tractor", 531, 2.0, 1.98, 3.60, 1.94),
        _v("walton", 478, 1.0, 2.68, 5.23, 2.45),
        _v("sadler", 543, 1.0, 2.67, 5.33, 2.37),
        _v("bobcat", 422, 1.0, 2.68, 5.25, 2.25),
    ),
    "industrial": (
        _v("benson", 499, 1.0, 3.41, 6.45, 2.62),
        _v("mule", 414, 1.0, 3.61, 6.54, 2.51),
        _v("yankee", 456, 1.0, 4.56, 8.42, 3.22),
        _v("pony", 413, 1.0, 2.81, 5.82, 2.26),
        _v("burrito", 482, 1.0, 2.73, 5.62, 2.30),
        _v("boxville", 498, 1.0, 3.66, 6.59, 2.82),
        _v("flatbed", 455, 0.5, 4.55, 9.15, 3.30),
    ),
    "boat": (
        _boat("dinghy", 473, 2.0, 2.61, 4.88, 2.88),
        _boat("reefer", 453, 1.0, 6.02, 11.94, 5.11),
        _boat("speeder", 452, 1.0, 5.92, 11.84, 3.60),
    ),
    "marina": (
        _boat("speeder", 452, 1.0, 5.92, 11.84, 3.60),
        _boat("dinghy", 473, 1.0, 2.61, 4.88, 2.88),
        _boat("tropic", 454, 0.5, 8.37, 15.73, 6.58),
        _boat("jetmax", 493, 0.5, 6.79, 13.53, 4.77),
    ),
}
"""Place kind -> vehicles, primary first. Model ids are the 1.0 US ``vehicles.ide``."""


def read_vehicle_ids(path: Path) -> dict[int, str]:
    """Model id -> lower-case name from a ``vehicles.ide`` (its ``cars`` section).

    Tolerates the stock file's quirks (tabs, a missing comma after ``dodo``)."""
    out: dict[int, str] = {}
    section: str | None = None
    for raw in path.read_text(encoding="latin-1").splitlines():
        toks = [t for t in re.split(r"[\s,]+", raw.split("#", 1)[0].strip()) if t]
        if not toks:
            continue
        head = toks[0].lower()
        if section is None:
            section = head
            continue
        if head == "end":
            section = None
            continue
        if section == "cars" and len(toks) >= 2 and toks[0].isdigit():
            out[int(toks[0])] = toks[1].lower()
    return dict(sorted(out.items()))


def check_vehicle_table(
    ids: Mapping[int, str],
    kinds: Mapping[str, tuple[VehicleModel, ...]] = VEHICLE_KINDS,
) -> list[str]:
    """Problems: table entries whose id the install does not define, or defines under
    another name. Empty when every fixed model is present."""
    problems = []
    for kind in sorted(kinds):
        for model in kinds[kind]:
            if model.model_id < 0:
                continue
            have = ids.get(model.model_id)
            if have is None:
                problems.append(f"{kind}: {model.name} ({model.model_id}) is not defined")
            elif have != model.name:
                problems.append(
                    f"{kind}: id {model.model_id} is {have!r} in this install, not {model.name!r}"
                )
    return problems
