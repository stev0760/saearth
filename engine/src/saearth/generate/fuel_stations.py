"""Fuel stations: every mapped one, and the stock game's own way of building one
(docs/spikes/75-fuel-stations.md).

Two general rules, both from data:

- **Stations** (``group_stations``): every real match of the ``fuel_station`` service
  scan is a fuel station, picked or not. The scan often holds one station twice (the
  mapped forecourt area and a separate place point); candidates on the same building,
  or within ``MERGE_M`` of each other, are one station. A station holding a pick is
  that pick; any other station stands for itself, led by the candidate most likely to
  have a usable door (one with a door, then one with a building, then by ID). Picks get
  their service as before; every station gets the look of one.
- **The stock arrangement** (``layouts_from_stock``, ``place_layout``): the stock game
  builds its country stations from a canopy model and separate pumps. Where each pump
  stands, how it is turned and how high it sits relative to its canopy is read from
  the stock placements of the user's own install at build time (names only in the
  repository), so a canopy placed by the build carries its pumps the way the stock
  game does, on the canopy's own raised islands.

Deterministic: candidates are taken in ID order; nothing is random.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

MERGE_M = 40.0
"""Candidates this near each other are one station (the 40 m of a fuel pick beside
its shop, ``bizfronts``)."""
LAYOUT_GROW_M = 1.5
"""A stock pump belongs to a stock canopy when it stands inside the canopy's
footprint grown by this."""


class CandidateLike(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def x(self) -> float: ...
    @property
    def y(self) -> float: ...
    @property
    def building(self) -> str | None: ...
    @property
    def door(self) -> object | None: ...
    @property
    def match(self) -> str: ...


@dataclass(frozen=True)
class Station:
    """One mapped fuel station."""

    id: str
    """The leading candidate's ID (the pick's, where the station holds one)."""
    members: tuple[str, ...]
    """Every candidate ID of the station, sorted."""
    pick: str | None
    """The pick's ID, or None for a station that is not a pick."""


def group_stations(
    candidates: Iterable[CandidateLike],
    picks: Iterable[str],
    merge_m: float = MERGE_M,
) -> list[Station]:
    """Fuel stations from the scan's candidates of the service (real matches only) and
    the IDs of its picks (a pick of a substitute match leads its own station). Two
    candidates are one station when they share a building or stand within ``merge_m``
    of each other (and so on, transitively). Sorted by the leading ID."""
    pick_set = set(picks)
    items = sorted(
        (c for c in candidates if c.match == "real" or c.id in pick_set), key=lambda c: c.id
    )
    parent = list(range(len(items)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(items):
        for j in range(i + 1, len(items)):
            b = items[j]
            same = a.building is not None and a.building == b.building
            if same or math.hypot(a.x - b.x, a.y - b.y) <= merge_m:
                ri, rj = root(i), root(j)
                if ri != rj:
                    parent[max(ri, rj)] = min(ri, rj)
    groups: dict[int, list[CandidateLike]] = {}
    for i, c in enumerate(items):
        groups.setdefault(root(i), []).append(c)
    out = []
    for members in groups.values():
        in_pick = sorted(c.id for c in members if c.id in pick_set)
        if in_pick:
            lead = in_pick[0]
        else:
            lead = min(members, key=lambda c: (c.door is None, c.building is None, c.id)).id
        out.append(
            Station(lead, tuple(sorted(c.id for c in members)), in_pick[0] if in_pick else None)
        )
    return sorted(out, key=lambda s: s.id)


@dataclass(frozen=True)
class PumpLayout:
    """The pumps of a stock canopy, in the canopy model's own frame."""

    canopy: str
    pumps: tuple[tuple[float, float, float, float], ...]
    """(x, y, height of the pump's base above the canopy's floor, heading relative to
    the canopy's), sorted. Every pump of a layout stands at one height: the lowest
    seen in the stock placement (a stock site on a slope sets its pumps a little
    apart; the canopy's islands are level)."""
    models: tuple[str, ...]
    """The stock pump model of each pump, in the same order."""


def layouts_from_stock(
    canopies: Mapping[str, Sequence[tuple[float, float, float, float]]],
    pumps: Sequence[tuple[float, float, float, float, str]],
    boxes: Mapping[str, tuple[float, float, float, float, float]],
    pump_floor: Mapping[str, float],
    grow: float = LAYOUT_GROW_M,
) -> dict[str, PumpLayout]:
    """The pump layout of each canopy model from the stock placements: ``canopies``:
    model name -> its stock placements (x, y, z, heading in degrees); ``pumps``: every
    stock pump placement (x, y, z, heading, model); ``boxes``: canopy model -> its
    collision box (xmin, xmax, ymin, ymax, zmin) in its own frame; ``pump_floor``: pump
    model -> the z of its base in its own frame (collision zmin). The first stock
    placement (in sorted order) with at least one pump inside its grown footprint gives
    the layout; a model with none has no layout."""
    out: dict[str, PumpLayout] = {}
    for name in sorted(canopies):
        box = boxes.get(name)
        if box is None:
            continue
        x0, x1, y0, y1, z0 = box
        for cx, cy, cz, ch in sorted(canopies[name]):
            r = math.radians(-ch)
            c, s = math.cos(r), math.sin(r)
            found = []
            for px, py, pz, ph, model in pumps:
                dx, dy = px - cx, py - cy
                lx, ly = dx * c - dy * s, dx * s + dy * c
                if x0 - grow <= lx <= x1 + grow and y0 - grow <= ly <= y1 + grow:
                    rel = (ph - ch + 180.0) % 360.0 - 180.0
                    base = (pz + pump_floor.get(model, 0.0)) - (cz + z0)
                    found.append((round(lx, 3), round(ly, 3), base, round(rel, 2), model))
            if found:
                level = round(max(0.0, min(f[2] for f in found)), 3)
                rows = sorted((f[0], f[1], level, f[3], f[4]) for f in found)
                out[name] = PumpLayout(
                    name, tuple((a, b, z, h) for a, b, z, h, _m in rows), tuple(r[4] for r in rows)
                )
                break
    return out


def place_layout(
    layout: PumpLayout, x: float, y: float, heading_deg: float
) -> tuple[tuple[float, float, float], ...]:
    """World (x, y, heading) of the layout's pumps for its canopy placed at (x, y)
    turned ``heading_deg``, in the layout's order."""
    r = math.radians(heading_deg)
    c, s = math.cos(r), math.sin(r)
    return tuple(
        (x + lx * c - ly * s, y + lx * s + ly * c, (heading_deg + rh) % 360.0)
        for lx, ly, _lz, rh in layout.pumps
    )


PUMP_SPACING_M = 6.0
"""The stock spacing of pumps in a row under a long canopy (``desn2_tscanopy``)."""
MAX_PUMPS = 8


def pumps_for_length(length_m: float, lane_m: float, least: int = 2) -> int:
    """How many pumps a row under a roof ``length_m`` long takes at the stock spacing,
    with a car lane of ``lane_m`` at each end: at least ``least``, at most ``MAX_PUMPS``."""
    usable = length_m - 2.0 * lane_m
    n = math.floor(usable / PUMP_SPACING_M) + 1 if usable > 0 else 0
    return max(least, min(MAX_PUMPS, n))
