"""Which stock vehicle stands at which kind of place (parked-vehicle generators).

One table, ``VEHICLE_KINDS``: a place kind (``car``, ``light_aircraft``, ``police`` ...)
to the stock vehicles that may stand there, by name, model id, weight and whether it
floats only (no assets and no measured game data, rule 1). The first entry of a kind
is its primary vehicle: the first generator of every place of that kind gets it (so
the one apron at a small airfield always gets a Dodo), later ones pick by weight from a
hash of their stable ID.

``car`` is the random generator (model -1): the game picks a car from the zone's
traffic mix (popcycle car groups among the models it has loaded), never a boat and
never anything longer than 8 m.

Sizes are read at build time from the user's install (read only):
``read_vehicle_sizes`` takes each model's bounds from the collision embedded in its
``.dff`` in ``models/gta3.img``. ``radius`` is the bounding-sphere radius and
``half_length`` / ``half_width`` half the extent of the collision box along the model's
Y and X axes. The game will not spawn a generator's vehicle while another vehicle or a
pedestrian lies within the sum of the two radii (``CCarGenerator::CheckForBlockage``),
so the parking stage spaces generators by them. A model the install does not give a
size for gets its kind's ``DEFAULT_SIZES`` entry: round, generous estimates of our own
(a saloon, a fire engine, a light aircraft ...), not numbers read from the game.

``read_vehicle_ids`` reads ``data/vehicles.ide`` from the user's install at build time
(read only) and ``check_vehicle_table`` reports table entries the install does not
define, so a wrong id never reaches a game file.
"""

from __future__ import annotations

import re
import struct
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "DEFAULT_SIZES",
    "RANDOM_CAR",
    "RANDOM_CAR_SIZE",
    "VEHICLE_KINDS",
    "SizedVehicle",
    "VehicleModel",
    "VehicleSize",
    "check_vehicle_table",
    "embedded_collision_size",
    "read_vehicle_ids",
    "read_vehicle_sizes",
    "sized_kinds",
]


@dataclass(frozen=True)
class VehicleModel:
    name: str
    """Stock model name (``vehicles.ide``), or ``random`` for model -1."""
    model_id: int
    weight: float
    water: bool = False
    """A boat: stands on the water surface, not the ground."""


@dataclass(frozen=True)
class VehicleSize:
    radius: float
    half_length: float
    half_width: float


@dataclass(frozen=True)
class SizedVehicle:
    """A table entry with the size the stage uses for it."""

    name: str
    model_id: int
    weight: float
    radius: float
    half_length: float
    half_width: float
    water: bool = False


RANDOM_CAR = VehicleModel("random", -1, 1.0)
RANDOM_CAR_SIZE = VehicleSize(3.0, 2.6, 1.2)
"""Own estimate for whatever car the game picks: a family saloon with a margin."""


def _v(name: str, model_id: int, weight: float) -> VehicleModel:
    return VehicleModel(name, model_id, weight)


def _boat(name: str, model_id: int, weight: float) -> VehicleModel:
    return VehicleModel(name, model_id, weight, water=True)


VEHICLE_KINDS: Mapping[str, tuple[VehicleModel, ...]] = {
    "car": (RANDOM_CAR,),
    "light_aircraft": (_v("dodo", 593, 4.0), _v("cropdust", 512, 1.0), _v("stunt", 513, 1.0)),
    "helicopter": (_v("maverick", 487, 2.0), _v("sparrow", 469, 1.0)),
    "police": (_v("copcarru", 599, 1.0), _v("copcarla", 596, 1.0)),
    "fire": (_v("firetruk", 407, 2.0), _v("firela", 544, 1.0)),
    "ambulance": (_v("ambulan", 416, 1.0),),
    "farm": (
        _v("tractor", 531, 2.0),
        _v("walton", 478, 1.0),
        _v("sadler", 543, 1.0),
        _v("bobcat", 422, 1.0),
    ),
    "industrial": (
        _v("benson", 499, 1.0),
        _v("mule", 414, 1.0),
        _v("yankee", 456, 1.0),
        _v("pony", 413, 1.0),
        _v("burrito", 482, 1.0),
        _v("boxville", 498, 1.0),
        _v("flatbed", 455, 0.5),
    ),
    "boat": (_boat("dinghy", 473, 2.0), _boat("reefer", 453, 1.0), _boat("speeder", 452, 1.0)),
    "marina": (
        _boat("speeder", 452, 1.0),
        _boat("dinghy", 473, 1.0),
        _boat("tropic", 454, 0.5),
        _boat("jetmax", 493, 0.5),
    ),
}
"""Place kind -> vehicles, primary first. Model ids are the 1.0 US ``vehicles.ide``."""

DEFAULT_SIZES: Mapping[str, VehicleSize] = {
    "car": RANDOM_CAR_SIZE,
    "light_aircraft": VehicleSize(7.5, 6.0, 7.0),
    "helicopter": VehicleSize(6.5, 6.5, 1.5),
    "police": VehicleSize(3.0, 3.0, 1.5),
    "fire": VehicleSize(5.5, 5.5, 1.5),
    "ambulance": VehicleSize(4.5, 4.0, 1.5),
    "farm": VehicleSize(3.0, 3.0, 1.3),
    "industrial": VehicleSize(5.0, 5.0, 1.7),
    "boat": VehicleSize(6.5, 6.5, 2.8),
    "marina": VehicleSize(9.0, 8.5, 3.5),
}
"""Own estimates per kind, used for a model the install gives no size for: each a
little larger than a typical vehicle of the kind, so spacing errs on the safe side."""


def sized_kinds(
    sizes: Mapping[str, VehicleSize] | None = None,
    kinds: Mapping[str, tuple[VehicleModel, ...]] = VEHICLE_KINDS,
    defaults: Mapping[str, VehicleSize] = DEFAULT_SIZES,
) -> dict[str, tuple[SizedVehicle, ...]]:
    """The table with a size for every entry: from ``sizes`` (by model name, as read
    by ``read_vehicle_sizes``), else the kind's default. The random car always takes
    ``RANDOM_CAR_SIZE`` (the game picks the model)."""
    sizes = sizes or {}
    out: dict[str, tuple[SizedVehicle, ...]] = {}
    for kind in sorted(kinds):
        row = []
        for m in kinds[kind]:
            size = RANDOM_CAR_SIZE if m.model_id < 0 else sizes.get(m.name, defaults[kind])
            row.append(
                SizedVehicle(
                    m.name,
                    m.model_id,
                    m.weight,
                    size.radius,
                    size.half_length,
                    size.half_width,
                    m.water,
                )
            )
        out[kind] = tuple(row)
    return out


CHUNK_COLLISION = 0x0253F2FA
"""RenderWare plugin chunk holding a vehicle's embedded collision (a COL3 model)."""


def embedded_collision_size(dff: bytes) -> VehicleSize | None:
    """The size from the first embedded collision model of a vehicle ``.dff``: the
    bounding-sphere radius and half the box extent along Y (length) and X (width).
    None when the file has no such chunk or it cannot be read."""
    from saearth.catalog.colread import ColError, read_col_archive

    tag = struct.pack("<I", CHUNK_COLLISION)
    at = dff.find(tag)
    while at >= 0:
        if at + 12 <= len(dff):
            _, size, _ = struct.unpack_from("<III", dff, at)
            body = bytes(dff[at + 12 : at + 12 + size])
            if body[:3] == b"COL":
                try:
                    models = read_col_archive(body)
                except (ColError, struct.error):
                    models = []
                if models:
                    c = models[0]
                    (x0, y0, _), (x1, y1, _) = c.bounds_min, c.bounds_max
                    if c.radius > 0 and x1 > x0 and y1 > y0:
                        return VehicleSize(
                            round(float(c.radius), 3),
                            round(float(y1 - y0) / 2, 3),
                            round(float(x1 - x0) / 2, 3),
                        )
        at = dff.find(tag, at + 4)
    return None


def read_vehicle_sizes(install: Path, names: Iterable[str]) -> dict[str, VehicleSize]:
    """Sizes of the named vehicle models from the install's ``models/gta3.img`` (read
    only). Models missing from the archive or without embedded collision are left out;
    an install without the archive gives an empty mapping."""
    from saearth.catalog.sources import ImgArchive, SourceError

    path = Path(install) / "models" / "gta3.img"
    if not path.is_file():
        return {}
    out: dict[str, VehicleSize] = {}
    try:
        with ImgArchive(path) as img:
            for name in sorted({n.lower() for n in names}):
                entry = img.by_name.get(f"{name}.dff")
                if entry is None:
                    continue
                size = embedded_collision_size(img.read(entry))
                if size is not None:
                    out[name] = size
    except SourceError:
        return {}
    return out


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
