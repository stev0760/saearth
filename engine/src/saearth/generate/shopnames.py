"""Real names on generic businesses, fronts for every matched shop, and a sign front for
buildings set back from their street (docs/spikes/35-road-signs-and-names.md).

Three general rules, all from data:

- **Real names** (``FrontRule.names == "real"`` in ``data/services/stock-fronts.txt``):
  a generic local business (barber, tattoo, gym, bar, car dealer) shows the place's own
  name from the map data on its board; chain-style services keep the stock parody
  brand where the shop can be entered, and show the place's own name where it cannot
  (``board_look``). The name is third-party data: cleaned (``saearth.text.shape.clean_name``),
  measured and drawn, never interpreted (rule 10). No brand list exists anywhere:
  which service a place is comes from its shop-type tags (the service scan's rules).
- **Fronts for every matched shop** (``front_only_sites``): a candidate of the service
  scan that is a real match (or matches one of the rule's ``also`` conditions, such as
  a sports centre for a gym) and is not a pick keeps a shopfront, awning and board on
  its building, without a door or interior. Its building keeps its walls and roof (a
  row-style front): it may be one unit of a block or a mall.
- **Sign fronts** (``sign_fronts``): ``building_class.road_fronts`` measures from a
  building's centroid to the nearest public street within 60 m and skips service roads,
  so a shopping centre behind its car park has no street front, and neither its
  business front nor its tenants' name boards are drawn (the Lock Haven shopping centre
  of the owner's report). For signs only, such a building faces its car park when one
  touches it, else the nearest drivable way (service roads included) measured from its
  outline, within ``SIGN_FRONT_REACH_M``. The facades keep their own fronts.

Deterministic: every iteration is over sorted ids.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from saearth.generate.building_class import Front
from saearth.generate.business import BusinessSite, BusinessStyle, FrontTable
from saearth.model.buildings import Building
from saearth.model.roadgraph import RoadGraph
from saearth.text.shape import clean_name

F64 = NDArray[np.float64]

SIGN_FRONT_REACH_M = 150.0
"""Own choice: a store more than 150 m from any drivable way has no sign front."""
PARKING_TOUCH_M = 25.0
"""A car park within this distance of the outline is the one the building faces."""
SIGN_FRONT_SKIP = frozenset({"motorway", "motorway_link", "track", "path", "footway"})
FRONT_ONLY_KINDS = frozenset({"food", "store", "row"})
"""Front kinds a matched shop without a door may take (no fuel forecourt or canopy)."""
NO_BOARD = "none:"
"""``BusinessSite.look`` of a front with no board at all (``board_look``)."""


class CandidateLike(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def service(self) -> str: ...
    @property
    def match(self) -> str: ...
    @property
    def building(self) -> str | None: ...
    @property
    def name(self) -> str | None: ...
    @property
    def rule(self) -> str: ...
    @property
    def sources(self) -> tuple[str, ...]: ...


def is_matched(candidate: CandidateLike, also: Sequence[str]) -> bool:
    """A real match of the service scan, or a substitute whose winning rule is one the
    front rule names in ``also``."""
    return candidate.match == "real" or candidate.rule in also


@dataclass(frozen=True)
class FrontOnlyResult:
    sites: tuple[BusinessSite, ...]
    names: Mapping[str, str]
    """Site id -> the place's own name (cleaned) for every site that has one."""
    sources: Mapping[str, tuple[str, ...]]
    """Site id -> the places (feature ids) it stands for: their name boards are the
    front's board."""
    left_out: Mapping[str, int]


def front_only_sites(
    services: Sequence[str],
    candidates: Mapping[str, Sequence[CandidateLike]],
    picked: Iterable[str],
    table: FrontTable,
    styles: Mapping[str, BusinessStyle],
    drawn: Iterable[str],
    taken: Iterable[str],
) -> FrontOnlyResult:
    """Fronts for matched shops that are not picks. ``services``: service ids in the
    scan's priority order (an earlier service takes a building first); ``picked``:
    candidate ids that are picks; ``drawn``: building ids the build draws; ``taken``:
    buildings that already carry a business front."""
    picked_set = set(picked)
    drawn_set = set(drawn)
    used = set(taken)
    left: dict[str, int] = {}
    sites: list[BusinessSite] = []
    names: dict[str, str] = {}
    sources: dict[str, tuple[str, ...]] = {}

    def drop(why: str) -> None:
        left[why] = left.get(why, 0) + 1

    for service in services:
        for c in sorted(candidates.get(service, ()), key=lambda q: q.id):
            if c.id in picked_set:
                continue
            rule = table.front_for(service, getattr(c, "variant", None))
            if rule is None:
                continue
            if not is_matched(c, rule.also):
                continue
            if rule.kind not in FRONT_ONLY_KINDS or rule.kind not in styles:
                drop(f"{rule.kind} front needs a pick")
                continue
            if c.building is None:
                drop("not in a building")
                continue
            if c.building not in drawn_set:
                drop("building not drawn")
                continue
            if c.building in used:
                drop("building has a front already")
                continue
            used.add(c.building)
            style = replace(styles[rule.kind], roof="keep", tint_walls=False)
            sites.append(BusinessSite(c.id, service, c.building, rule, style, front_only=True))
            sources[c.id] = tuple(sorted(set(c.sources) | {getattr(c, "feature", c.id)}))
            name = clean_name(c.name)
            if name is not None:
                names[c.id] = name
    return FrontOnlyResult(tuple(sites), names, sources, dict(sorted(left.items())))


def board_look(
    site: BusinessSite,
    names: Mapping[str, str],
    door_services: Iterable[str] | None = None,
    table: FrontTable | None = None,
) -> str | None:
    """The texture key of a site whose board shows the place's own name, else None
    (the rule's stock sign or label). A generic service (``names == "real"``) always
    shows the name; a chain-style service shows its stock parody brand only where the
    shop can be entered: a matched shop without a door (``front_only``, which is also a
    pick left without an entrance) or a pick of a service the build gives no doors to
    (not in ``door_services``; None: every pick has one) shows its own name instead (the
    owner's decisions of 2026-11-27, docs/spikes/38, and 2026-12-02).

    Without a name, a shop that can be entered keeps the stock board. One that cannot
    never shows a game sign or brand (owner, 2026-12-02: no game shop on a business the
    player cannot walk into): it takes the generic label of its service (``table``'s
    rule without a variant, when that rule is a drawn label and not a stock sign, such
    as "Clothes"), else no board (``NO_BOARD``). A generic service's drawn label (a
    rule with ``names == "real"`` and no stock sign, such as "Gym") stays."""
    entered = not site.front_only and (door_services is None or site.service in door_services)
    if site.rule.names != "real" and entered:
        return None
    name = names.get(site.pick_id)
    if name is not None:
        return "name:" + name
    if entered or (site.rule.names == "real" and site.rule.sign is None):
        return None
    generic = table.front_for(site.service, None) if table is not None else None
    if generic is not None and generic.sign is None and generic.label:
        return "name:" + generic.label
    return NO_BOARD


# --------------------------------------------------------------------------------------
# Sign fronts for buildings set back from their street
# --------------------------------------------------------------------------------------


def _densify(ring: F64, step: float) -> F64:
    pts: list[F64] = []
    n = len(ring)
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        m = max(1, math.ceil(float(np.hypot(*(b - a))) / step))
        f = np.linspace(0.0, 1.0, m, endpoint=False)[:, None]
        pts.append(a + f * (b - a))
    return np.vstack(pts)


def _nearest_on_segments(pts: F64, a: F64, b: F64) -> tuple[float, int, F64]:
    """(distance, index of the point of ``pts``, nearest segment point) over all points
    and segments (brute force; the caller keeps both small)."""
    d = b - a
    l2 = np.maximum((d * d).sum(axis=1), 1e-12)
    best = (math.inf, -1, np.zeros(2))
    for i, p in enumerate(pts):
        t = np.clip(((p - a) * d).sum(axis=1) / l2, 0.0, 1.0)
        q = a + t[:, None] * d
        dist = np.hypot(q[:, 0] - p[0], q[:, 1] - p[1])
        k = int(np.argmin(dist))
        if float(dist[k]) < best[0]:
            best = (float(dist[k]), i, q[k])
    return best


def _point_dists(pts: F64, a: F64, b: F64) -> F64:
    """Per point of ``pts``: the distance to the nearest of the segments a-b."""
    d = b - a
    l2 = np.maximum((d * d).sum(axis=1), 1e-12)
    out = np.empty(len(pts))
    for i, p in enumerate(pts):
        t = np.clip(((p - a) * d).sum(axis=1) / l2, 0.0, 1.0)
        q = a + t[:, None] * d
        out[i] = float(np.hypot(q[:, 0] - p[0], q[:, 1] - p[1]).min())
    return out


def sign_fronts(
    buildings: Sequence[Building],
    graph: RoadGraph | None,
    have: Mapping[str, Front],
    parking: Sequence[Sequence[F64]] = (),
    reach_m: float = SIGN_FRONT_REACH_M,
) -> dict[str, Front]:
    """Fronts for signs of the buildings ``have`` lacks: towards a car park that touches
    the outline (the nearest one), else towards the nearest drivable way (service roads
    and parking aisles included) measured from the outline, within ``reach_m``.
    ``parking``: car park rings (outer and inner rings of each, even-odd)."""
    out: dict[str, Front] = {}
    segs_a: list[F64] = []
    segs_b: list[F64] = []
    seg_edge: list[tuple[str, str]] = []
    for e in sorted(graph.edges, key=lambda q: q.id) if graph is not None else ():
        if not e.for_vehicles or e.bridge or e.tunnel or e.highway in SIGN_FRONT_SKIP:
            continue
        p = np.asarray(e.points, dtype=np.float64)[:, :2]
        segs_a.append(p[:-1])
        segs_b.append(p[1:])
        seg_edge += [(e.id, e.highway)] * (len(p) - 1)
    A = np.vstack(segs_a) if segs_a else np.zeros((0, 2))
    B = np.vstack(segs_b) if segs_b else np.zeros((0, 2))
    lot_a: list[F64] = []
    lot_b: list[F64] = []
    lot_n: list[int] = []
    for n_lot, rings in enumerate(parking):
        for ring in rings:
            r = np.asarray(ring, dtype=np.float64)[:, :2]
            lot_a.append(r)
            lot_b.append(np.roll(r, -1, axis=0))
            lot_n += [n_lot] * len(r)
    LN = np.asarray(lot_n, dtype=np.int64)
    LA = np.vstack(lot_a) if lot_a else np.zeros((0, 2))
    LB = np.vstack(lot_b) if lot_b else np.zeros((0, 2))
    for b in sorted(buildings, key=lambda q: q.id):
        if b.id in have:
            continue
        ring = np.asarray(b.outer, dtype=np.float64)[:, :2]
        lo, hi = ring.min(axis=0), ring.max(axis=0)
        centre = np.asarray(b.centroid, dtype=np.float64)
        pts = _densify(ring, 4.0)
        found: tuple[float, F64, str, str, F64] | None = None
        for a_, b_, reach, kind in ((LA, LB, PARKING_TOUCH_M, "parking"), (A, B, reach_m, "road")):
            if a_.shape[0] == 0:
                continue
            near = (
                (np.maximum(a_[:, 0], b_[:, 0]) >= lo[0] - reach)
                & (np.minimum(a_[:, 0], b_[:, 0]) <= hi[0] + reach)
                & (np.maximum(a_[:, 1], b_[:, 1]) >= lo[1] - reach)
                & (np.minimum(a_[:, 1], b_[:, 1]) <= hi[1] + reach)
            )
            idx = np.flatnonzero(near)
            if idx.size == 0:
                continue
            dist, i_pt, q = _nearest_on_segments(pts, a_[idx], b_[idx])
            if dist > reach:
                continue
            here = pts[i_pt]
            if kind == "parking":
                # Face the side of the outline the car park borders most: the mean of
                # the outline's points within reach of it.
                # The car park with the longest frontage along the outline wins.
                best_lot = None
                for lot in sorted(set(LN[idx].tolist())):
                    sel = idx[LN[idx] == lot]
                    near = pts[_point_dists(pts, a_[sel], b_[sel]) <= reach]
                    if len(near) and (best_lot is None or len(near) > len(best_lot)):
                        best_lot = near
                assert best_lot is not None
                q = best_lot.mean(axis=0)
                found = (dist, q, "parking", "parking", centre)
            else:
                k = int(idx[0])
                # The edge of the nearest segment.
                dd = []
                for j in idx:
                    d = B[j] - A[j]
                    t = float(np.clip(((q - A[j]) @ d) / max(float(d @ d), 1e-12), 0.0, 1.0))
                    dd.append(float(np.hypot(*(A[j] + t * d - q))))
                k = int(idx[int(np.argmin(dd))])
                found = (dist, q, seg_edge[k][1], seg_edge[k][0], here)
            break
        if found is None:
            continue
        dist, q, highway, edge_id, here = found
        # From the nearest point of the outline towards the way (the wall that faces it),
        # from the centroid when the outline touches it.
        to = q - here if (dist > 0.5 and highway != "parking") else q - centre
        n = float(np.hypot(*to))
        if n < 1e-6:
            continue
        direction = (float(to[0] / n), float(to[1] / n))
        out[b.id] = Front(direction, float(dist), highway, edge_id, 0)
    return out
