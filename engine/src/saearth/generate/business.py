"""Service picks that read as businesses (docs/spikes/26-businesses-and-signs.md).

The service scan picks real places for the stock services (a burger bar for Burger
Shot, a corner shop for a 24/7, ...). On the map such a pick was just another extruded
building: a fast-food place looked like a house. Three rules make it a business:

- **Business front** (``front_styles``): the pick's building gets the front of its
  service's *kind* (``data/services/stock-fronts.txt``: ``front`` lines; the region's
  look of each kind in the preset's ``business`` lines): shopfront glazing on the
  street wall even when the building stands back from the street, the service's stock
  colours on the walls (``food`` and ``store`` kinds; a ``row`` business such as a
  barber or tattoo parlour keeps its row's walls), a flat roof with a parapet where the
  kind says so, an awning over the shopfront and a fascia board with the stock
  service's own sign (a stock texture read from the user's install at build time,
  names only in the repo) or, where the stock game has none, the service's own label
  drawn as text.
- **Generated building** (``generate_buildings``): a pick with no building at its
  site (a shop mapped as a point on an empty lot) gets a small building of the kind's
  size (``build=<w>x<d>``) behind its door, facing the street, kept ``CLEAR_M`` from
  every other footprint and ``KERB_M`` plus ``FORECOURT_M`` from every carriageway; the
  setback and the position along the street are tried in a fixed order, then a smaller
  size. It then goes through the same typing, facades, door, walk and restart rules as
  any building.
- **Fuel stations** (``fuel_sites``): a fuel pick gets the stock canopy and pumps of the
  ``canopy`` line on its forecourt where they fit (the canopy model as a stand-in, the
  pumps as stock objects, which the game can blow up), unless a canopy already stands
  there (a mapped canopy footprint with a stand-in).

Picks of different services on the same site share one building: the earlier
service in the services file decides the front, and a fuel pick next to a 24/7 pick
leaves the building to the 24/7 and takes the forecourt. Everything is keyed on the
pick ID and seeded by SHA-256, so a rebuild gives the same result.
"""

from __future__ import annotations

import hashlib
import math
import os
import shlex
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate.building_style import BuildingStyle
from saearth.generate.forecourts import (
    Forecourt,
    ForecourtRule,
    canopy_spot,
    pump_spots,
    pumps_under_canopy,
)
from saearth.model.buildings import Building, point_in_ring
from saearth.model.roadgraph import RoadGraph

__all__ = [
    "CLEAR_M",
    "FORECOURT_M",
    "KERB_M",
    "BusinessStyle",
    "FrontRule",
    "FrontTable",
    "GeneratedBuilding",
    "front_styles",
    "fuel_sites",
    "generate_buildings",
    "load_front_table",
    "parse_business_styles",
    "parse_front_table",
]

F64 = NDArray[np.float64]
Rgb = tuple[int, int, int]

SHOPFRONT_KINDS = frozenset({"food", "store", "row", "fuel"})
"""Front kinds that are shops: they always get a shopfront (``front_styles``)."""
CLEAR_M = 0.5
KERB_M = 1.0
FORECOURT_M = 4.0
"""Own choices: gaps to other footprints and carriageways (as the stock garages,
``saearth.generate.spray_garages``), and a forecourt in front of a generated shop."""
ENV_SERVICES_DIR = "SAEARTH_SERVICES_DIR"
VEHICLE_ROADS = frozenset(
    {
        "motorway",
        "motorway_link",
        "trunk",
        "trunk_link",
        "primary",
        "primary_link",
        "secondary",
        "secondary_link",
        "tertiary",
        "tertiary_link",
        "unclassified",
        "residential",
        "living_street",
        "service",
        "road",
        "track",
    }
)


class FrontTableError(ValueError):
    pass


@dataclass(frozen=True)
class FrontRule:
    service: str
    variant: str | None
    kind: str
    sign: str | None
    """A look of ``data/textures/stock-looks.txt`` (a stock sign texture)."""
    label: str | None
    """Text for a drawn board when the stock game has no sign for the service."""
    wall: Rgb | None
    awning: Rgb | None
    names: str = "stock"
    """``real``: a generic local business shows the place's own name from the map data
    on its board (text only, drawn at build time); ``stock``: the stock sign or label
    (chain-style services keep the stock parody brand)."""
    also: tuple[str, ...] = ()
    """Rule conditions of the service scan (as the mapping file writes them) whose
    substitute matches still count as this kind of shop for a front without a door
    (sports centres as gyms); real matches always count."""


@dataclass(frozen=True)
class CanopyRule:
    service: str
    model: str
    pumps: str | None
    pump_count: int
    smaller: tuple[str, ...] = ()
    """Smaller stock canopies tried in order where ``model`` does not fit the pad
    (``small=a,b``; docs/spikes/38)."""
    stock_pumps: tuple[str, ...] = ()
    """Stock pump models whose stock placements under the stock canopies give each
    canopy model's pump layout (``stock_pumps=a,b``; docs/spikes/75). The pumps placed
    are always ``pumps``."""
    signs: tuple[str, ...] = ()
    """Stock roadside pole signs of fuel stations, tried in order (``signs=a,b``;
    docs/spikes/75)."""


@dataclass(frozen=True)
class ExteriorRule:
    service: str
    model: str
    marker: str
    """The stock door marker name whose stock position beside the model is its door."""


@dataclass(frozen=True)
class FrontTable:
    fronts: tuple[FrontRule, ...]
    canopies: tuple[CanopyRule, ...] = ()
    exteriors: tuple[ExteriorRule, ...] = ()
    forecourts: tuple[ForecourtRule, ...] = ()
    """Drive-in services: paved pad and driveway sizes (``saearth.generate.forecourts``)."""

    def front_for(self, service: str, variant: str | None) -> FrontRule | None:
        for f in self.fronts:
            if f.service == service and (f.variant is None or f.variant == variant):
                return f
        return None

    def canopy_for(self, service: str) -> CanopyRule | None:
        return next((c for c in self.canopies if c.service == service), None)


def _rgb(text: str, at: str) -> Rgb:
    parts = [int(v) for v in text.split(",")]
    if len(parts) != 3 or not all(0 <= c <= 255 for c in parts):
        raise FrontTableError(f"{at}: colour {text!r} must be r,g,b in 0..255")
    return (parts[0], parts[1], parts[2])


def _names(value: str, at: str) -> str:
    if value not in ("real", "stock"):
        raise FrontTableError(f"{at}: name= must be real or stock, got {value!r}")
    return value


def parse_front_table(text: str, where: str = "stock-fronts") -> FrontTable:
    """``front <service>[/<variant>] kind=<kind> [sign=<look>] [label="..."]
    [wall=r,g,b] [awning=r,g,b]`` and ``canopy <service> model=<name> [pumps=<name>]
    [pump_count=<n>]``, ``exterior <service> model=<name> marker=<MARKER>`` and
    ``forecourt <service> [depth=<m>] [width=<m>] [drive=<m>]`` lines."""
    fronts: list[FrontRule] = []
    canopies: list[CanopyRule] = []
    exteriors: list[ExteriorRule] = []
    forecourts: list[ForecourtRule] = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        words = shlex.split(line)
        at = f"{where}:{n}"
        if len(words) < 2:
            raise FrontTableError(f"{at}: needs a service")
        kv = {}
        for w in words[2:]:
            if "=" not in w:
                raise FrontTableError(f"{at}: {w!r} is not key=value")
            k, v = w.split("=", 1)
            kv[k] = v
        if words[0] == "front":
            service, _, variant = words[1].partition("/")
            if "kind" not in kv:
                raise FrontTableError(f"{at}: front needs kind=")
            fronts.append(
                FrontRule(
                    service,
                    variant or None,
                    kv["kind"],
                    kv.get("sign"),
                    kv.get("label"),
                    _rgb(kv["wall"], at) if "wall" in kv else None,
                    _rgb(kv["awning"], at) if "awning" in kv else None,
                    _names(kv.get("name", "stock"), at),
                    tuple(v for v in kv.get("also", "").split("|") if v),
                )
            )
        elif words[0] == "canopy":
            if "model" not in kv:
                raise FrontTableError(f"{at}: canopy needs model=")
            canopies.append(
                CanopyRule(
                    words[1],
                    kv["model"],
                    kv.get("pumps"),
                    int(kv.get("pump_count", "2")),
                    tuple(v for v in kv.get("small", "").split(",") if v),
                    tuple(v for v in kv.get("stock_pumps", "").split(",") if v),
                    tuple(v for v in kv.get("signs", "").split(",") if v),
                )
            )
        elif words[0] == "forecourt":
            try:
                forecourts.append(
                    ForecourtRule(
                        words[1],
                        float(kv.get("depth", "10")),
                        float(kv.get("width", "12")),
                        float(kv.get("drive", "6")),
                    )
                )
            except ValueError as exc:
                raise FrontTableError(f"{at}: forecourt sizes must be numbers") from exc
        elif words[0] == "exterior":
            if "model" not in kv or "marker" not in kv:
                raise FrontTableError(f"{at}: exterior needs model= and marker=")
            exteriors.append(ExteriorRule(words[1], kv["model"], kv["marker"]))
        else:
            if words[0] == "fuelsign":
                continue  # read by saearth.generate.fuel_signs.parse_sign_rule
            raise FrontTableError(f"{at}: unknown line kind {words[0]!r}")
    return FrontTable(tuple(fronts), tuple(canopies), tuple(exteriors), tuple(forecourts))


def default_services_dir() -> Path | None:
    env = os.environ.get(ENV_SERVICES_DIR)
    if env:
        return Path(env)
    repo = Path(__file__).resolve().parents[4] / "data" / "services"
    return repo if repo.is_dir() else None


def load_front_table(path: Path | None = None) -> FrontTable:
    if path is None:
        base = default_services_dir()
        if base is None:
            raise FrontTableError(f"no services directory found (set {ENV_SERVICES_DIR})")
        path = base / "stock-fronts.txt"
    return parse_front_table(path.read_text(encoding="utf-8"), path.stem)


@dataclass(frozen=True)
class BusinessStyle:
    """The region's look of one kind of business (preset ``business`` lines)."""

    kind: str
    roof: str = "keep"
    """``flat`` (a flat roof with ``parapet``) or ``keep``."""
    parapet_m: float = 0.6
    build: tuple[float, float] = (14.0, 11.0)
    """Width along the street and depth of a generated building."""
    awning: bool = True
    sign_w: float = 5.0
    """Width of the fascia board (less on a narrow front)."""
    tint_walls: bool = True


def parse_business_styles(text: str, where: str = "preset") -> dict[str, BusinessStyle]:
    """The ``business <kind> [roof=flat|keep] [parapet=<m>] [build=<w>x<d>]
    [awning=yes|no] [sign=<m>] [tint=yes|no]`` lines of a regional preset."""
    out: dict[str, BusinessStyle] = {}
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        words = shlex.split(line)
        if words[0] != "business":
            continue
        at = f"{where}:{n}"
        if len(words) < 2:
            raise FrontTableError(f"{at}: business needs a kind")
        kv = dict(w.split("=", 1) for w in words[2:])
        w, _, d = kv.get("build", "14x11").partition("x")
        out[words[1]] = BusinessStyle(
            words[1],
            kv.get("roof", "keep"),
            float(kv.get("parapet", "0.6")),
            (float(w), float(d)),
            kv.get("awning", "yes") == "yes",
            float(kv.get("sign", "5.0")),
            kv.get("tint", "yes") == "yes",
        )
    return out


# --------------------------------------------------------------------------------------
# Generated buildings for picks on empty lots
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class GeneratedBuilding:
    pick_id: str
    service: str
    building: Building
    setback_m: float
    shift_m: float
    scale: float
    front: tuple[float, float] = (0.0, 1.0)
    """Unit direction from the building to the street its pick faces: the door (the
    building's ``entrance``) and the shopfront go on that wall."""


def _hash(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def _rect(cx: float, cy: float, u: F64, w: float, d: float) -> F64:
    """Counter-clockwise rectangle: front edge centre (cx, cy), ``u`` the unit
    direction from the building to the street, ``w`` along the street, ``d`` deep."""
    t = np.array([-u[1], u[0]])  # along the front, left when facing the street... ccw
    back = -u
    p0 = np.array([cx, cy]) - t * (w / 2.0)
    p1 = np.array([cx, cy]) + t * (w / 2.0)
    p2 = p1 + back * d
    p3 = p0 + back * d
    ring = np.array([p0, p1, p2, p3])
    area2 = float(
        np.sum(ring[:, 0] * np.roll(ring[:, 1], -1) - np.roll(ring[:, 0], -1) * ring[:, 1])
    )
    return ring if area2 > 0 else ring[::-1].copy()


def _seg_dist(px: F64, py: F64, a: F64, b: F64) -> F64:
    ab = b - a
    L = max(float(ab @ ab), 1e-12)
    t = np.clip(((px - a[0]) * ab[0] + (py - a[1]) * ab[1]) / L, 0.0, 1.0)
    out: F64 = np.hypot(px - (a[0] + ab[0] * t), py - (a[1] + ab[1] * t))
    return out


def _ring_gap(r1: F64, r2: F64) -> float:
    """Smallest distance between two rings' outlines (0 when they overlap)."""
    if any(point_in_ring(float(p[0]), float(p[1]), r2) for p in r1) or any(
        point_in_ring(float(p[0]), float(p[1]), r1) for p in r2
    ):
        return 0.0
    best = math.inf
    for ra, rb in ((r1, r2), (r2, r1)):
        for k in range(len(rb)):
            a, b = rb[k], rb[(k + 1) % len(rb)]
            best = min(best, float(_seg_dist(ra[:, 0], ra[:, 1], a, b).min()))
    return best


def _densify(ring: F64, step: float = 1.0) -> F64:
    out = []
    for k in range(len(ring)):
        a, b = ring[k], ring[(k + 1) % len(ring)]
        n = max(math.ceil(float(np.hypot(*(b - a))) / step), 1)
        for i in range(n):
            out.append(a + (b - a) * (i / n))
    return np.array(out)


_GAP_MARGIN_M = 1e-6
"""Rounding margin of the box tests in ``generate_buildings``."""


def _box(ring: F64) -> F64:
    """(x0, y0, x1, y1) of a ring's points."""
    return np.concatenate([ring.min(axis=0), ring.max(axis=0)])


def _boxes(rings: Sequence[F64]) -> F64:
    if not rings:
        return np.zeros((0, 4))
    return np.array([_box(r) for r in rings], dtype=np.float64).reshape(-1, 4)


def _box_gap(box: F64, boxes: F64) -> F64:
    """Distance from ``box`` to each of ``boxes`` (0 where they meet): no point of one
    lies nearer than this to a point of the other. 0 where a value is not finite (the
    test it guards is then made)."""
    gx = np.maximum(np.maximum(boxes[:, 0] - box[2], box[0] - boxes[:, 2]), 0.0)
    gy = np.maximum(np.maximum(boxes[:, 1] - box[3], box[1] - boxes[:, 3]), 0.0)
    out: F64 = np.hypot(gx, gy)
    out[~np.isfinite(out)] = 0.0
    return out


class _RoadTable:
    """The vehicle roads ``generate_buildings`` keeps a building clear of, with what
    its test needs of each worked out once."""

    def __init__(self, edges: Sequence[tuple[F64, float]]) -> None:
        self.edges = list(edges)
        self.halves = np.array([h for _, h in self.edges], dtype=np.float64)
        if self.edges:
            pts = np.concatenate([p for p, _ in self.edges])
            self.starts = np.cumsum([0] + [len(p) for p, _ in self.edges[:-1]])
            self.pts = pts
            self.boxes = _boxes([p for p, _ in self.edges])
        else:
            self.starts = np.zeros(0, dtype=np.int64)
            self.pts = np.zeros((0, 2))
            self.boxes = np.zeros((0, 4))

    def clear_of(self, dense: F64, c: F64, half_road: float) -> tuple[bool, float]:
        """The loop over the edges that tests a building's outline points ``dense``
        (centre ``c``) against every road near it, in order: (no road within its half
        width plus ``KERB_M``, ``half_road`` raised by the half widths of the roads
        tested before the first one that fails). The roads with no point within 150 m
        of ``c`` in x and none in y are passed over; a road whose box is at least the
        clearance from the outline's box cannot fail and is not measured."""
        if not self.edges:
            return True, half_road
        far = np.abs(self.pts - c)
        mins = np.minimum.reduceat(far, self.starts, axis=0)
        tested = np.flatnonzero(~(mins > 150.0).all(axis=1))
        if tested.size == 0:
            return True, half_road
        limit = self.halves[tested] + KERB_M
        gap = _box_gap(_box(dense), self.boxes[tested])
        fail_at = tested.size
        for k in np.flatnonzero(gap < limit + _GAP_MARGIN_M).tolist():
            pts, half = self.edges[int(tested[k])]
            dmin = math.inf
            for j in range(len(pts) - 1):
                dmin = min(
                    dmin, float(_seg_dist(dense[:, 0], dense[:, 1], pts[j], pts[j + 1]).min())
                )
            if dmin < half + KERB_M:
                fail_at = k
                break
        for h in self.halves[tested[:fail_at]].tolist():
            half_road = max(half_road, h)
        return fail_at == tested.size, half_road


def generate_buildings(
    sites: Sequence[tuple[str, str, float, float, float, float]],
    buildings: Sequence[Building],
    roads: RoadGraph | None,
    styles: Mapping[str, BusinessStyle],
    kinds: Mapping[str, str],
    extent: tuple[float, float],
) -> tuple[list[GeneratedBuilding], list[tuple[str, str]]]:
    """Buildings for picks on empty lots. ``sites``: (pick ID, service, door x, door y,
    door heading in game degrees, distance from the door to the street's centre line);
    ``kinds``: service -> kind. Returns (buildings, [(pick ID, why not)])."""
    made: list[GeneratedBuilding] = []
    failed: list[tuple[str, str]] = []
    rings = [b.outer for b in buildings]
    cents = np.array([b.centroid for b in buildings]) if buildings else np.zeros((0, 2))
    ring_boxes = _boxes(rings)
    edges = []
    if roads is not None:
        for e in roads.edges:
            if e.highway in VEHICLE_ROADS:
                edges.append((np.asarray(e.points, dtype=np.float64), e.width_m / 2.0))
    road_table = _RoadTable(edges)
    lo, hi = extent
    for pick_id, service, dx, dy, heading, dist in sites:
        kind = kinds.get(service)
        style = styles.get(kind or "")
        if style is None:
            failed.append((pick_id, f"no business kind for {service}"))
            continue
        h = math.radians(heading)
        u = np.array([-math.sin(h), math.cos(h)])  # towards the street
        t = np.array([-u[1], u[0]])
        street = np.array([dx, dy]) + u * dist
        half_road = 0.0
        best = None
        for scale in (1.0, 0.8, 0.65):
            w, d = style.build[0] * scale, style.build[1] * scale
            base = 6.0 + FORECOURT_M
            # First with the pick's spot 2 m inside the front (the shop door rule then
            # finds the building at the pick), then further back.
            fronts = sorted({max(dist - 2.0, base), base, base + 3.0, base + 6.0, base + 10.0})
            if dist - 2.0 > base:
                fronts.remove(dist - 2.0)
                fronts.insert(0, dist - 2.0)
            for near_road in fronts:
                extra = near_road - base
                for shift in (0.0, 4.0, -4.0, 8.0, -8.0):
                    c = street - u * near_road + t * shift
                    ring = _rect(float(c[0]), float(c[1]), u, w, d)
                    if ring[:, 0].min() < lo or ring[:, 0].max() > hi:
                        continue
                    if ring[:, 1].min() < lo or ring[:, 1].max() > hi:
                        continue
                    # Other footprints.
                    ok = True
                    if len(cents):
                        near = np.nonzero(np.hypot(*(cents - c).T) < 120.0)[0]
                        # A footprint whose box is CLEAR_M or more from the ring's box is
                        # as far from the ring: its gap test cannot fail.
                        gap = _box_gap(_box(ring), ring_boxes[near])
                        for i in near[gap < CLEAR_M + _GAP_MARGIN_M]:
                            if _ring_gap(ring, rings[i]) < CLEAR_M:
                                ok = False
                                break
                    if not ok:
                        continue
                    # Carriageways: kerb gap round the building, forecourt in front.
                    dense = _densify(ring, 1.0)
                    ok, half_road = road_table.clear_of(dense, c, half_road)
                    if not ok:
                        continue
                    best = (ring, extra, shift, scale, c)
                    break
                if best:
                    break
            if best:
                break
        if best is None:
            failed.append((pick_id, "no room for a building under the clearances"))
            continue
        ring, extra, shift, scale, front_mid = best
        area = (
            abs(
                float(
                    np.sum(
                        ring[:, 0] * np.roll(ring[:, 1], -1) - np.roll(ring[:, 0], -1) * ring[:, 1]
                    )
                )
            )
            / 2
        )
        cen = ring.mean(axis=0)
        bid = "svc:" + _hash(pick_id)[:16]
        b = Building(
            id=bid,
            kind="building",
            outer=ring,
            holes=(),
            type_class="retail",
            building_tag="retail",
            area_m2=area,
            centroid=(float(cen[0]), float(cen[1])),
            tag_levels=1.0,
            datasets=("generated",),
            entrance=(float(front_mid[0]), float(front_mid[1])),
        )
        made.append(
            GeneratedBuilding(
                pick_id,
                service,
                b,
                6.0 + FORECOURT_M + extra,
                shift,
                scale,
                (float(u[0]), float(u[1])),
            )
        )
        rings.append(ring)
        # The made building joins the footprints later picks keep clear of: its box too.
        ring_boxes = np.vstack([ring_boxes, _box(ring)[None, :]])
        cents = np.vstack([cents, cen[None, :]]) if len(cents) else cen[None, :]
    return made, failed


# --------------------------------------------------------------------------------------
# Business fronts
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class BusinessSite:
    """A pick's building in the build, with the front it gets."""

    pick_id: str
    service: str
    building: str
    rule: FrontRule
    style: BusinessStyle
    look: str | None = None
    """The board's texture key when it is not the rule's own sign or label (a real
    name drawn at build time, ``saearth.generate.shopnames``)."""
    front_only: bool = False
    """A matched shop that is not a pick: front and sign, no door or interior."""


def front_styles(
    styles: Mapping[str, BuildingStyle],
    sites: Sequence[BusinessSite],
    can_shop: Mapping[str, bool],
    fronts: Mapping[str, tuple[float, float]] | None = None,
    shop_facades: Sequence[str] = (),
) -> dict[str, BuildingStyle]:
    """``styles`` with the business fronts applied: a shopfront on the street wall
    (``can_shop[facade]``: the facade has a shop piece), no porch, the service's
    wall colour for kinds that paint their walls, a parapet on a flat roof.
    ``fronts``: the street side of generated buildings (``GeneratedBuilding.front``).
    A shop whose building's wall set has no shopfront (a shopping centre typed as a
    metal shed) takes one of ``shop_facades`` (the region's retail wall sets, picked by
    a hash of the building ID), so every shop has a shopfront (docs/spikes/38). A
    shopping centre (``RETAIL_PARK_CLASSES``) keeps its own front and walls: a pick in
    a big store or a plaza is one tenant of it (docs/spikes/99)."""
    from saearth.generate.buildings import RETAIL_PARK_CLASSES

    out = dict(styles)
    for s in sites:
        st = out.get(s.building)
        if st is not None and st.cls in RETAIL_PARK_CLASSES:
            continue
        if st is not None and fronts and s.building in fronts:
            st = replace(st, front=fronts[s.building])
        if st is None or st.front is None:
            continue
        if not can_shop.get(st.facade, False) and s.rule.kind in SHOPFRONT_KINDS:
            usable = [f for f in shop_facades if can_shop.get(f, False)]
            if usable:
                pick = int(_hash("shopfacade", s.building), 16) % len(usable)
                st = replace(st, facade=usable[pick])
        kind = "shop" if can_shop.get(st.facade, False) else st.front_kind
        tint = st.tint
        if s.style.tint_walls and s.rule.wall is not None:
            tint = s.rule.wall
        out[s.building] = replace(
            st,
            front_kind=kind,
            tint=tint,
            porch=False,
            stoop=st.stoop and kind != "shop",
            chimney=False if s.style.roof == "flat" else st.chimney,
            parapet_m=s.style.parapet_m if s.style.roof == "flat" else st.parapet_m,
            dock=False,
        )
    return out


def flat_roofs(buildings: Sequence[Building], sites: Sequence[BusinessSite]) -> list[Building]:
    """Buildings of business kinds with ``roof=flat`` drawn with a flat roof."""
    flat = {s.building for s in sites if s.style.roof == "flat"}
    out = []
    for b in buildings:
        # A roof on posts stays one: a flat roof would give it walls (docs/spikes/47).
        if b.id in flat and b.roof not in (None, "flat", "slab"):
            b = replace(b, roof="flat", roof_reason="business front", height_m=b.eave_m)
        out.append(b)
    return out


@dataclass(frozen=True)
class FuelSite:
    pick_id: str
    model: str | None
    """The canopy model; None for pumps alone on the forecourt (no room for a
    canopy, docs/spikes/30)."""
    x: float
    y: float
    heading_deg: float
    pumps: tuple[tuple[float, float, float], ...]
    """(x, y, heading) of each pump under the canopy."""
    footprint: tuple[tuple[float, float], ...] = ()
    """The canopy's outline (empty for pumps alone)."""
    mapped: str | None = None
    """The building ID of the mapped canopy (a roof on posts) the pumps stand under;
    no stock canopy is placed then (``model`` is None, docs/spikes/47)."""
    pump_dz: tuple[float, ...] = ()
    """Per pump, the height of its base above its stock canopy's floor, from the stock
    layout (docs/spikes/75): the pumps stand on the canopy's own islands. Empty: the
    pumps stand on the ground."""
    standin: str | None = None
    """The building ID of the stock canopy that stands in for the mapped one (the
    stand-in stage places it); the pumps follow that model's stock layout."""
    pump_models: tuple[str, ...] = ()
    """Per pump, the stock pump model of the stock layout; empty: the rule's pump."""
    sign: tuple[str, float, float, float] | None = None
    """The roadside pole sign: (stock model, x, y, heading), docs/spikes/75."""


def fuel_sites(
    picks: Sequence[tuple[str, float, float, float, float]],
    canopy: CanopyRule,
    size: tuple[float, float, float, float],
    buildings: Sequence[Building],
    roads: RoadGraph | None,
    taken: Sequence[F64] = (),
    forecourts: Mapping[str, Forecourt] | None = None,
    on_carriage: Callable[[F64, F64], NDArray[np.bool_]] | None = None,
    keep: Callable[[F64, F64], NDArray[np.bool_]] | None = None,
    smaller: Sequence[tuple[str, tuple[float, float, float, float]]] = (),
    canopies: Mapping[str, Building] | None = None,
    standins: Mapping[str, tuple[str, float, float, float]] | None = None,
    layouts: Mapping[str, Any] | None = None,
) -> tuple[list[FuelSite], list[tuple[str, str]]]:
    """Canopies and pumps on fuel forecourts (docs/spikes/30 and 38). ``picks``: (pick
    ID, door x, y, heading, distance to the street's centre line); ``size``: the canopy
    model's footprint (xmin, xmax, ymin, ymax) in its own frame; ``taken``: rings already
    standing (canopy footprints, generated buildings); ``forecourts``: the paved pads
    by pick ID; ``on_carriage``: true on a drawn carriageway (the road graph's
    carriageways when None); ``keep``: true on a walk, sidewalk, stair or door walk.

    Everything stands on the pick's own paved pad: the canopy where it fits on the pad
    (``forecourts.canopy_spot``), its long side along the front, else the pumps alone
    (``forecourts.pump_spots``); pumps keep off every walk and the door's walk. A pick
    without a pad gets nothing (a canopy on the grass beside an empty pad, or pumps on
    the sidewalk at the shop door, were seen in game, docs/spikes/36).

    ``canopies``: pick ID -> the mapped canopy (a roof on posts) of that station. Its
    pumps stand under it (``forecourts.pumps_under_canopy``) and no stock canopy is
    added; when they do not fit there the pick is planned as without one
    (docs/spikes/47). The row takes as many pumps as the roof's length holds at the
    stock spacing (``fuel_stations.pumps_for_length``), at least ``pump_count``.

    ``standins``: building ID -> (stock model, x, y, heading) of the stock canopy that
    stands in for a mapped one; ``layouts``: stock model (lower case) -> its stock pump
    layout (``fuel_stations.PumpLayout``). Under a stand-in, and under a stock canopy
    this stage places, the pumps stand where the stock game puts them under that
    model (docs/spikes/75)."""
    out: list[FuelSite] = []
    failed: list[tuple[str, str]] = []
    rings = list(taken)
    cents = [r.mean(axis=0) for r in rings]
    if on_carriage is None:
        edges = []
        if roads is not None:
            for e in roads.edges:
                if e.highway in VEHICLE_ROADS:
                    edges.append((np.asarray(e.points, dtype=np.float64), e.width_m / 2.0))

        def on_graph(x: F64, y: F64) -> NDArray[np.bool_]:
            xs = np.atleast_1d(np.asarray(x, dtype=np.float64))
            ys = np.atleast_1d(np.asarray(y, dtype=np.float64))
            hit = np.zeros(xs.shape, dtype=bool)
            for pts, half in edges:
                for k in range(len(pts) - 1):
                    hit |= _seg_dist(xs, ys, pts[k], pts[k + 1]) < half + KERB_M
            return hit

        on_carriage = on_graph
    # The canopy models tried, largest first: (name, footprint, long side along x).
    choices = []
    for name, box_ in ((canopy.model, size), *smaller):
        bx0, bx1, by0, by1 = box_
        choices.append((name, box_, (bx1 - bx0) >= (by1 - by0)))
    from saearth.generate.forecourts import PUMP_HALF_M, PUMP_LANE_M
    from saearth.generate.fuel_stations import place_layout, pumps_for_length

    lays = {k.lower(): v for k, v in (layouts or {}).items()}
    for pick_id, _dx, _dy, heading, _dist in picks:
        roof = (canopies or {}).get(pick_id)
        stand = (standins or {}).get(roof.id) if roof is not None else None
        lay = lays.get(stand[0].lower()) if stand is not None else None
        if roof is not None and stand is not None and lay is not None:
            # The stock canopy standing in for the mapped one carries its stock pumps.
            model, sx, sy, sh = stand
            ring = np.asarray(roof.outer, dtype=np.float64)
            out.append(
                FuelSite(
                    pick_id,
                    None,
                    sx,
                    sy,
                    sh % 360.0,
                    place_layout(lay, sx, sy, sh),
                    tuple((float(q[0]), float(q[1])) for q in ring),
                    roof.id,
                    tuple(p[2] for p in lay.pumps),
                    roof.id,
                    lay.models,
                )
            )
            continue
        under = None
        if roof is not None:
            from saearth.generate._buildgeom import oriented_rectangle

            _c, _ax, half_l, _hw = oriented_rectangle(np.asarray(roof.outer, dtype=np.float64))
            most = pumps_for_length(2.0 * half_l, PUMP_LANE_M + PUMP_HALF_M, canopy.pump_count)
            for count in range(most, canopy.pump_count - 1, -1):
                under = pumps_under_canopy(roof, count, on_carriage, buildings, keep)
                if under is not None:
                    break
        if roof is not None and under is not None:
            spots, row_deg = under
            ring = np.asarray(roof.outer, dtype=np.float64)
            c = ring.mean(axis=0)
            out.append(
                FuelSite(
                    pick_id,
                    None,
                    float(c[0]),
                    float(c[1]),
                    (row_deg - 90.0) % 360.0,
                    # The pump faces along the row, as on a pad (heading + 90 there).
                    tuple((x, y, (row_deg - 90.0) % 360.0) for x, y in spots),
                    tuple((float(q[0]), float(q[1])) for q in ring),
                    roof.id,
                )
            )
            continue
        court = (forecourts or {}).get(pick_id)
        if court is None:
            failed.append((pick_id, "no paved forecourt to stand on"))
            continue
        skip = None
        u = np.asarray(court.out)
        t = np.array([-u[1], u[0]])
        found = None
        chosen = choices[0]
        for choice in choices:
            _name, (bx0, bx1, by0, by1), lx = choice
            cw, cd = bx1 - bx0, by1 - by0
            dims = (cw, cd) if lx else (cd, cw)
            found = canopy_spot(court, dims, canopy.pump_count, on_carriage, buildings, skip, keep)
            if found is not None:
                c, ring, _ = found
                near = [i for i, q in enumerate(cents) if float(np.hypot(*(q - c))) < 120.0]
                if any(_ring_gap(ring, rings[i]) < CLEAR_M for i in near):
                    found = None
            if found is not None:
                chosen = choice
                break
        if found is None:
            spots = pump_spots(court, canopy.pump_count, on_carriage, buildings, skip, keep)
            if not spots:
                failed.append((pick_id, "no room on the pad for the canopy or pumps"))
                continue
            out.append(
                FuelSite(
                    pick_id,
                    None,
                    spots[0][0],
                    spots[0][1],
                    heading % 360.0,
                    tuple((x, y, (heading + 90.0) % 360.0) for x, y in spots),
                )
            )
            continue
        c, ring, spots = found
        model, (xmin, xmax, ymin, ymax), long_x = chosen
        # The model's long axis along the front: its x axis when wider than deep.
        along = t if long_x else u
        ang = math.degrees(math.atan2(along[1], along[0]))
        # The model origin is not its footprint centre.
        ox, oy = (xmin + xmax) / 2.0, (ymin + ymax) / 2.0
        r = math.radians(ang)
        mx = float(c[0]) - (ox * math.cos(r) - oy * math.sin(r))
        my = float(c[1]) - (ox * math.sin(r) + oy * math.cos(r))
        lay = lays.get(model.lower())
        pumps = tuple((x, y, (heading + 90.0) % 360.0) for x, y in spots)
        dz: tuple[float, ...] = ()
        kinds: tuple[str, ...] = ()
        if lay is not None:
            # Where the stock game puts the pumps under this canopy (docs/spikes/75).
            pumps = place_layout(lay, mx, my, ang % 360.0)
            dz = tuple(p[2] for p in lay.pumps)
            kinds = lay.models
        out.append(
            FuelSite(
                pick_id,
                model,
                mx,
                my,
                ang % 360.0,
                pumps,
                tuple((float(q[0]), float(q[1])) for q in ring),
                None,
                dz,
                None,
                kinds,
            )
        )
        rings.append(ring)
        cents.append(c)
    return out, failed


# --------------------------------------------------------------------------------------
# Stock exteriors
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class StockExterior:
    """A stock building of a service in its own frame (read from the user's install at
    build time: the model's stock placement and the stock door marker beside it)."""

    service: str
    model: str
    door: tuple[float, float]
    """The stock door marker, in the model's frame."""
    out: tuple[float, float]
    """Unit direction out of the door, in the model's frame."""
    bbox: tuple[float, float, float, float]
    """(xmin, ymin, xmax, ymax) of the model's collision, model frame."""
    area_m2: float | None = None
    """Plan area of the model's building (the catalogue's structure outline, without
    the lot many stock models carry); None: the collision box's."""

    @property
    def footprint_m2(self) -> float:
        """The area the replace rule measures a building against."""
        if self.area_m2 is not None and self.area_m2 > 0:
            return self.area_m2
        x0, y0, x1, y1 = self.bbox
        return (x1 - x0) * (y1 - y0)

    @classmethod
    def from_stock(
        cls,
        service: str,
        model: str,
        placed: tuple[float, float, float],
        marker: tuple[float, float],
        bbox: Sequence[float],
        area_m2: float | None = None,
    ) -> StockExterior:
        """``placed``: stock (x, y, heading in degrees); ``marker``: the stock door
        marker's (x, y); ``bbox``: the collision box (xmin, ymin, zmin, xmax, ymax,
        zmax); ``area_m2``: the plan area of the model's building, when known."""
        x, y, h = placed
        r = math.radians(-h)
        dx, dy = marker[0] - x, marker[1] - y
        mx = dx * math.cos(r) - dy * math.sin(r)
        my = dx * math.sin(r) + dy * math.cos(r)
        cx = (float(bbox[0]) + float(bbox[3])) / 2.0
        cy = (float(bbox[1]) + float(bbox[4])) / 2.0
        ox, oy = mx - cx, my - cy
        n = math.hypot(ox, oy) or 1.0
        return cls(
            service,
            model,
            (mx, my),
            (ox / n, oy / n),
            (float(bbox[0]), float(bbox[1]), float(bbox[3]), float(bbox[4])),
            area_m2,
        )


@dataclass(frozen=True)
class ExteriorPlacement:
    pick_id: str
    building: str
    model: str
    x: float
    y: float
    heading_deg: float
    shift_m: float


EXTERIOR_SHIFTS = (0.0,)
"""The stock door lands on the pick's door, where the shop's door marker is: no slide
along the street (a slid building left the marker 4 m from its door, seen in game)."""


def place_exteriors(
    picks: Sequence[tuple[str, str, str, float, float, float]],
    sets: Mapping[str, Sequence[StockExterior]],
    buildings: Sequence[Building],
    roads: RoadGraph | None,
    extent: tuple[float, float],
    ground: Callable[[str, float, float, float], str | None] | None = None,
    *,
    others: Mapping[str, int] | None = None,
) -> tuple[list[ExteriorPlacement], list[tuple[str, str]]]:
    """A stock exterior in place of a pick's building where the lot takes it.
    ``picks``: (pick ID, service, building ID, door x, door y, door heading in game
    degrees). The stock door marker goes on the pick's door, facing the street; the
    model replaces the building and must keep ``CLEAR_M`` from every other footprint,
    ``KERB_M`` from every carriageway and stay in the core, trying each stock building
    of the service (in file order) and each shift along the street in turn.
    ``ground(model, x, y, heading)`` refuses a placement on ground too steep for a
    level pad (``standin_pad.slope_reason``); the pick then keeps its generated front.

    A stock building stands in for the pick's whole building, so it does only when
    that building is the pick's alone (docs/spikes/102: a stock restaurant replaced a
    whole strip of shops). All of these must hold, else the building stays and the
    pick keeps its generated front, with the reason in ``failed``:

    - the building is not a shopping centre (``buildings.RETAIL_PARK_CLASSES``);
    - the pick is its only business: ``others`` (pick ID -> how many other businesses
      stand in its building: named places and service picks) is 0 for it;
    - its footprint is at most ``spray_garages.REPLACE_MAX_FACTOR`` times the stock
      building's (``StockExterior.footprint_m2``), the stock garage's own rule."""
    from saearth.generate.buildings import RETAIL_PARK_CLASSES, rule_class
    from saearth.generate.spray_garages import REPLACE_MAX_FACTOR

    by_id = {b.id: b for b in buildings}
    rings = {b.id: b.outer for b in buildings}
    cents = {b.id: np.asarray(b.centroid) for b in buildings}
    edges = []
    if roads is not None:
        for e in roads.edges:
            if e.highway in VEHICLE_ROADS:
                edges.append((np.asarray(e.points, dtype=np.float64), e.width_m / 2.0))
    lo, hi = extent
    out: list[ExteriorPlacement] = []
    failed: list[tuple[str, str]] = []
    for pick_id, service, bid, dx, dy, heading in picks:
        options = sets.get(service, ())
        if not options:
            continue
        target = by_id.get(bid)
        if target is not None and rule_class(target) in RETAIL_PARK_CLASSES:
            failed.append((pick_id, "its building is a shopping centre; the building stays"))
            continue
        shared = (others or {}).get(pick_id, 0)
        if shared > 0:
            failed.append(
                (
                    pick_id,
                    f"its building holds {shared} other "
                    f"{'business' if shared == 1 else 'businesses'}; the building stays",
                )
            )
            continue
        if target is not None:
            fits = [e for e in options if target.area_m2 <= REPLACE_MAX_FACTOR * e.footprint_m2]
            if not fits:
                largest = max(e.footprint_m2 for e in options)
                failed.append(
                    (
                        pick_id,
                        f"its building ({target.area_m2:.0f} m2) is "
                        f"{target.area_m2 / largest:.0f} times the stock building; "
                        "the building stays",
                    )
                )
                continue
            options = fits
        h = math.radians(heading)
        front = np.array([-math.sin(h), math.cos(h)])
        along = np.array([-front[1], front[0]])
        found = None
        steep: str | None = None
        for ext in options:
            rot = math.atan2(front[1], front[0]) - math.atan2(ext.out[1], ext.out[0])
            c, s_ = math.cos(rot), math.sin(rot)
            x0, y0, x1, y1 = ext.bbox
            corners = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
            for shift in EXTERIOR_SHIFTS:
                door = np.array([dx, dy]) + along * shift
                pdx = ext.door[0] * c - ext.door[1] * s_
                pdy = ext.door[0] * s_ + ext.door[1] * c
                origin = door - np.array([pdx, pdy])
                ring = np.column_stack(
                    [
                        origin[0] + corners[:, 0] * c - corners[:, 1] * s_,
                        origin[1] + corners[:, 0] * s_ + corners[:, 1] * c,
                    ]
                )
                if ring.min() < lo or ring.max() > hi:
                    continue
                ok = True
                centre = ring.mean(axis=0)
                for other, r in rings.items():
                    if other == bid or float(np.hypot(*(cents[other] - centre))) > 120.0:
                        continue
                    if _ring_gap(ring, r) < CLEAR_M:
                        ok = False
                        break
                if not ok:
                    continue
                dense = _densify(ring, 1.0)
                for pts, half in edges:
                    if (np.abs(pts - centre).min(axis=0) > 150.0).all():
                        continue
                    dmin = min(
                        float(_seg_dist(dense[:, 0], dense[:, 1], pts[k], pts[k + 1]).min())
                        for k in range(len(pts) - 1)
                    )
                    if dmin < half + KERB_M:
                        ok = False
                        break
                if ok and ground is not None:
                    why = ground(
                        ext.model, float(origin[0]), float(origin[1]), math.degrees(rot) % 360.0
                    )
                    if why is not None:
                        steep = steep or why
                        ok = False
                if ok:
                    found = ExteriorPlacement(
                        pick_id,
                        bid,
                        ext.model,
                        float(origin[0]),
                        float(origin[1]),
                        math.degrees(rot) % 360.0,
                        shift,
                    )
                    break
            if found:
                break
        if found is None:
            failed.append(
                (
                    pick_id,
                    f"the lot is too steep for a stock building ({steep})"
                    if steep is not None
                    else "no stock building of the service fits the lot",
                )
            )
            continue
        out.append(found)
        rings[f"exterior:{pick_id}"] = ring
        cents[f"exterior:{pick_id}"] = ring.mean(axis=0)
    return out, failed
