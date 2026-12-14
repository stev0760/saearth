"""Paved forecourts and driveways for drive-in businesses (docs/spikes/30).

A Pay 'n' Spray, a fuel station, a car showroom or any service with a ``forecourt``
line in ``data/services/stock-fronts.txt`` is reached by car, so its lot gets:

- **a pad**: a paved rectangle in front of the garage door or shop front, ``depth``
  metres out from the wall (less where the street is nearer) and ``width`` metres along
  it (narrowed in 2 m steps until it keeps ``CLEAR_M`` from every other footprint and
  stays off the carriageway);
- **a driveway**: from the pad's front edge straight out to the first drawn carriageway
  (``on_carriage``: the drawn road and junction surfaces, so the real drawn width
  counts), ``drive`` metres wide, ending ``ROAD_OVERLAP_M`` inside the road so it meets
  the road without a gap. Where it crosses a sidewalk, the streetscape leaves the
  sidewalk and its kerb out under the driveway (a kerb cut) and draws the driveway
  across it;
- **a grade**: the pad and driveway rise or fall on a straight line from the door's
  floor to the road edge (``forecourt_profile``), at most ``MAX_GRADE``; grid nodes
  under them are set to that line by the caller (``grade_nodes``), never under another
  footprint or next to a carriageway.

A site whose door has no carriageway straight out within ``REACH_M``, or whose
driveway would cross another footprint, gets no forecourt and is listed with the
reason. Forecourts (and the canopies and pumps standing on them) are keep-outs for
parked vehicles, trees, street furniture and forest stands.

Pure geometry on local metres; deterministic (sites in the given order, fixed trial
order). Writes nothing (rule 6).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from saearth.model.buildings import Building, point_in_ring

F64 = NDArray[np.float64]
OnCarriage = Callable[[F64, F64], NDArray[np.bool_]]

CLEAR_M = 0.5
"""Own choice: gap kept from every other footprint."""
REACH_M = 45.0
"""Own choice: the street must be this near straight out of the door."""
ROAD_OVERLAP_M = 0.5
"""The driveway runs this far onto the road so the two meet without a gap."""
STEP_M = 0.25
MIN_WIDTH_M = 3.0
"""A pad or driveway narrower than this is no use to a car."""
MAX_GRADE = 0.12
"""Own choice: the steepest the graded forecourt line may be (a steep driveway)."""
PUMP_GAP_M = 1.0
"""Pumps keep this far from the carriageway and from footprints."""
PUMP_SPACING_M = 3.5
"""Own choice: pumps in a row this far apart (a car beside each)."""
PUMP_WALL_M = 4.5
"""Own choice: pumps stand at least this far out from the shop's front wall (the walk
along the front and a car between, docs/spikes/38)."""
DOOR_CLEAR_M = 1.5
"""Own choice: a pump's island keeps this far to either side of the line straight out
of the shop door, where the door walk runs (docs/spikes/38)."""
PUMP_LANE_M = 2.5
"""Own choice: room for a car beside the outer pumps, on the pad."""
PUMP_HALF_M = 0.6
"""Half the size of a pump island (the stock pump is about 1 m wide)."""


@dataclass(frozen=True)
class ForecourtRule:
    service: str
    depth_m: float = 10.0
    width_m: float = 12.0
    drive_m: float = 6.0


@dataclass(frozen=True)
class ForecourtSite:
    """A drive-in business's front: ``x, y`` on the front wall (the garage door or
    the shop door), ``heading_deg`` the way the front faces (game convention: 0 north,
    counter-clockwise), ``building`` the footprint it belongs to (left out of the
    clearance tests)."""

    pick_id: str
    service: str
    x: float
    y: float
    heading_deg: float
    building: str | None = None
    min_width_m: float = 0.0
    """The pad is at least this wide (a garage door)."""


@dataclass(frozen=True, eq=False)
class Forecourt:
    pick_id: str
    service: str
    origin: tuple[float, float]
    """The front point on the wall."""
    out: tuple[float, float]
    """Unit direction from the wall to the street."""
    pad: F64
    """(4, 2) counter-clockwise ring: the paved pad."""
    drive: F64 | None
    """(4, 2) counter-clockwise ring from the pad to the road, or None when the pad
    reaches the road itself."""
    road_s: float
    """Distance from the wall to the drawn carriageway, straight out."""
    depth_m: float
    width_m: float
    drive_m: float
    extra_keep: tuple[F64, ...] = field(default=())
    """Further keep-out rings standing on it (a canopy, pump islands)."""
    door: bool = True
    """The pad is in front of the shop door (``origin`` on the front wall); False for a
    pad laid beside the building (``side_pad``), whose ``origin`` is its back edge."""

    def rings(self) -> tuple[F64, ...]:
        return (self.pad,) + ((self.drive,) if self.drive is not None else ())

    def centre_line(self) -> F64:
        """(2, 2): from the wall to the road edge, along the middle."""
        o = np.asarray(self.origin)
        u = np.asarray(self.out)
        return np.array([o, o + u * (self.road_s + ROAD_OVERLAP_M)])

    def contains(self, x: F64, y: F64, grow: float = 0.0) -> NDArray[np.bool_]:
        """Points inside the pad or the driveway (grown by ``grow``)."""
        xs = np.asarray(x, dtype=np.float64)
        ys = np.asarray(y, dtype=np.float64)
        o = np.asarray(self.origin)
        u = np.asarray(self.out)
        t = np.array([-u[1], u[0]])
        s = (xs - o[0]) * u[0] + (ys - o[1]) * u[1]
        a = (xs - o[0]) * t[0] + (ys - o[1]) * t[1]
        pad: NDArray[np.bool_] = (
            (s >= -grow) & (s <= self.depth_m + grow) & (np.abs(a) <= self.width_m / 2 + grow)
        )
        if self.drive is None:
            return pad
        dr = (
            (s >= self.depth_m - grow)
            & (s <= self.road_s + ROAD_OVERLAP_M + grow)
            & (np.abs(a) <= self.drive_m / 2 + grow)
        )
        out: NDArray[np.bool_] = pad | dr
        return out


def unit_of_heading(heading_deg: float) -> F64:
    h = math.radians(heading_deg)
    return np.array([-math.sin(h), math.cos(h)])


def box(o: F64, u: F64, s0: float, s1: float, half: float, centre: float = 0.0) -> F64:
    """Counter-clockwise rectangle from ``s0`` to ``s1`` out along ``u`` and ``half``
    either side of ``centre`` along the front."""
    t = np.array([-u[1], u[0]])
    ring = np.array(
        [
            o + u * s0 + t * (centre - half),
            o + u * s1 + t * (centre - half),
            o + u * s1 + t * (centre + half),
            o + u * s0 + t * (centre + half),
        ]
    )
    area2 = float(
        np.sum(ring[:, 0] * np.roll(ring[:, 1], -1) - np.roll(ring[:, 0], -1) * ring[:, 1])
    )
    return ring if area2 > 0 else ring[::-1].copy()


def _fill(ring: F64, step: float = 1.0) -> F64:
    """Sample points over a convex quad (edges and inside)."""
    a, b, _c, d = ring
    n1 = max(math.ceil(float(np.hypot(*(b - a))) / step), 1)
    n2 = max(math.ceil(float(np.hypot(*(d - a))) / step), 1)
    i = np.linspace(0.0, 1.0, n1 + 1)
    j = np.linspace(0.0, 1.0, n2 + 1)
    ii, jj = np.meshgrid(i, j)
    p = (
        a[None, None, :]
        + (b - a)[None, None, :] * ii[..., None]
        + (d - a)[None, None, :] * jj[..., None]
    )
    out: F64 = p.reshape(-1, 2)
    return out


class _Footprints:
    def __init__(self, buildings: Sequence[Building]) -> None:
        self.rings = [np.asarray(b.outer, dtype=np.float64) for b in buildings]
        self.ids = [b.id for b in buildings]
        self.cent = (
            np.array([r.mean(axis=0) for r in self.rings])
            if self.rings
            else np.zeros((0, 2), dtype=np.float64)
        )
        self.radius = np.array([float(np.hypot(*(r - r.mean(axis=0)).T).max()) for r in self.rings])

    def blocked(self, pts: F64, gap: float, skip: str | None) -> bool:
        if not self.rings or pts.shape[0] == 0:
            return False
        c = pts.mean(axis=0)
        reach = float(np.hypot(*(pts - c).T).max()) + gap
        near = np.nonzero(np.hypot(*(self.cent - c).T) <= self.radius + reach + 1.0)[0]
        for i in near:
            if self.ids[i] == skip:
                continue
            ring = self.rings[i]
            for p in pts:
                if point_in_ring(float(p[0]), float(p[1]), ring):
                    return True
            if gap > 0:
                for k in range(len(ring)):
                    a, b = ring[k], ring[(k + 1) % len(ring)]
                    ab = b - a
                    ll = max(float(ab @ ab), 1e-12)
                    tt = np.clip(((pts - a) @ ab) / ll, 0.0, 1.0)
                    d = np.hypot(*(pts - (a + ab * tt[:, None])).T)
                    if float(d.min()) < gap:
                        return True
        return False


_PRINTS: list[tuple[Sequence[Building], tuple[Building, ...], _Footprints]] = []
"""The last ``_footprints_of``: the sequence, its buildings then, and their footprints."""


def _footprints_of(buildings: Sequence[Building]) -> _Footprints:
    """``_Footprints(buildings)``, made again only when the sequence or a building in it
    is not the one of the last call (the fuel sites ask once per site, every time for
    the map's buildings). Read only."""
    if _PRINTS:
        seq, members, prints = _PRINTS[0]
        if (
            seq is buildings
            and len(members) == len(buildings)
            and all(a is b for a, b in zip(members, buildings, strict=True))
        ):
            return prints
    prints = _Footprints(buildings)
    _PRINTS[:] = [(buildings, tuple(buildings), prints)]
    return prints


def plan_forecourts(
    sites: Sequence[ForecourtSite],
    rules: Sequence[ForecourtRule],
    buildings: Sequence[Building],
    on_carriage: OnCarriage,
    *,
    reach: float = REACH_M,
    side_for: frozenset[str] = frozenset(),
) -> tuple[list[Forecourt], list[tuple[str, str]]]:
    """(forecourts, (pick ID, reason) of the sites that got none); see the module
    notes. A service in ``side_for`` (one with pumps) whose front is missing or too
    shallow for pumps (``PUMP_FRONT_M``) gets the largest pad that has room for them
    elsewhere on its building's lot: beside the building reaching the same street
    (``side_pad``), or out from a side or the back wall to the street there (a corner
    lot, a back lane); the front pad stays when none has room (docs/spikes/38)."""
    by_service = {r.service: r for r in rules}
    prints = _Footprints(buildings)
    out: list[Forecourt] = []
    failed: list[tuple[str, str]] = []
    taken: list[Forecourt] = []
    for site in sites:
        rule = by_service.get(site.service)
        if rule is None:
            continue
        o = np.array([site.x, site.y], dtype=np.float64)
        u = unit_of_heading(site.heading_deg)
        f, why, road_s = _pad_out(
            site, o, u, rule, site.min_width_m, prints, on_carriage, taken, reach
        )
        if site.service in side_for and (f is None or _pump_depth(f) < PUMP_FRONT_M - 1e-9):
            other = _elsewhere(
                site, o, u, rule, buildings, prints, on_carriage, taken, reach, road_s
            )
            if other is not None:
                f = other
            elif f is None:
                why += "; no side or back wall has room and a street"
        if f is None:
            failed.append((site.pick_id, why))
            continue
        out.append(f)
        taken.append(f)
    return out, failed


def _pump_depth(f: Forecourt) -> float:
    return min(f.depth_m, f.road_s)


def _pad_out(
    site: ForecourtSite,
    o: F64,
    u: F64,
    rule: ForecourtRule,
    min_width: float,
    prints: _Footprints,
    on_carriage: OnCarriage,
    taken: Sequence[Forecourt],
    reach: float,
    door: bool = True,
) -> tuple[Forecourt | None, str, float | None]:
    """The pad and driveway straight out from ``o`` along ``u`` (the module notes):
    (forecourt or None, why not, distance to the carriageway or None)."""
    ss = np.arange(STEP_M, reach + 1e-9, STEP_M)
    probes = o[None, :] + u[None, :] * ss[:, None]
    hit = np.asarray(on_carriage(probes[:, 0], probes[:, 1]), dtype=bool)
    if not hit.any():
        return None, f"no carriageway within {reach:.0f} m in front", None
    road_s = float(ss[int(np.argmax(hit))]) - STEP_M / 2
    drive_m = max(rule.drive_m, MIN_WIDTH_M)
    # The driveway: straight out, clear of other footprints.
    lane = box(o, u, 0.0, road_s, drive_m / 2)
    if prints.blocked(_fill(lane), 0.0, site.building):
        return None, "a building stands between the front and the street", road_s
    depth = min(rule.depth_m, road_s)
    width = None
    w = max(rule.width_m, min_width, drive_m)
    # The road-side edge of a pad that reaches the road lies on the road's edge
    # itself: test the pad short of it, or every such pad shrank to its driveway's
    # width (docs/spikes/38).
    test_depth = depth - STEP_M if depth >= road_s - 1e-9 else depth
    while w >= max(drive_m, min_width) - 1e-9:
        pad = box(o, u, 0.0, max(test_depth, STEP_M), w / 2)
        pts = _fill(pad)
        if (
            not prints.blocked(pts, CLEAR_M, site.building)
            and not np.asarray(on_carriage(pts[:, 0], pts[:, 1]), dtype=bool).any()
            and not any(f.contains(pts[:, 0], pts[:, 1]).any() for f in taken)
        ):
            width = w
            break
        w -= 2.0
    if width is None:
        # The pad shrinks to the driveway itself.
        width = drive_m
    pad = box(o, u, 0.0, depth, width / 2)
    drive = box(o, u, depth, road_s + ROAD_OVERLAP_M, drive_m / 2) if road_s > depth else None
    f = Forecourt(
        site.pick_id,
        site.service,
        (float(o[0]), float(o[1])),
        (float(u[0]), float(u[1])),
        pad,
        drive,
        road_s,
        depth,
        width,
        drive_m,
        door=door,
    )
    return f, "", road_s


def _elsewhere(
    site: ForecourtSite,
    o: F64,
    u: F64,
    rule: ForecourtRule,
    buildings: Sequence[Building],
    prints: _Footprints,
    on_carriage: OnCarriage,
    taken: Sequence[Forecourt],
    reach: float,
    road_s: float | None,
) -> Forecourt | None:
    """The largest pad deep enough for pumps off the shop's front: beside the building
    (``side_pad``), or straight out from the middle of its side and back walls. Ties go
    to the earlier option (beside right, beside left, right wall, left wall, back)."""
    own = next((b for b in buildings if b.id == site.building), None)
    if own is None:
        return None
    options: list[Forecourt] = []
    if road_s is not None:
        side = side_pad(site, rule, buildings, prints, on_carriage, road_s, taken)
        if side is not None:
            options.append(side)
    ring = np.asarray(own.outer, dtype=np.float64)
    t = np.array([-u[1], u[0]])
    for d in (t, -t, -u):
        proj = ring @ d
        top = float(proj.max())
        rim = ring[proj >= top - 1.0]
        across = np.array([-d[1], d[0]])
        mid = float((rim @ across).mean())
        w_o = d * top + across * mid
        f, _why, _r = _pad_out(
            site, w_o, d, rule, SIDE_MIN_WIDTH_M, prints, on_carriage, taken, reach, door=False
        )
        if f is not None and _pump_depth(f) >= PUMP_FRONT_M and f.width_m >= SIDE_MIN_WIDTH_M:
            options.append(f)
    best = None
    for f in options:
        area = f.width_m * _pump_depth(f)
        if _pump_depth(f) >= PUMP_FRONT_M and (best is None or area > best[0] + 1e-9):
            best = (area, f)
    return best[1] if best is not None else None


PUMP_FRONT_M = 5.5
"""A front shallower than this (``PUMP_WALL_M`` plus ``PUMP_GAP_M``) takes no pumps: a
service in ``side_for`` then gets its pad beside the building."""
SIDE_MIN_WIDTH_M = 10.0
"""Own choice: the narrowest side pad (a row of two pumps with a car lane each side)."""
SIDE_DEPTHS_M = (16.0, 13.0, 10.0)
"""Own choice: side pad depths tried (from the road edge back along the side wall),
never more than the rule's depth."""


SIDE_ALONG_M = 2.0
"""A side pad runs at least this far back along the building's side wall (it lies on
the building's own lot, not out by the street)."""


def _street_s(
    o: F64, u: F64, t: F64, centre: float, half: float, on_carriage: OnCarriage, reach: float
) -> float | None:
    """The nearest carriageway straight out (along ``u``) from the line across a pad's
    width at ``centre`` (three probes), within ``reach`` plus ``REACH_M``; None if none."""
    ss = np.arange(-20.0, reach + REACH_M + 1e-9, STEP_M)
    best = None
    for a in (centre - half, centre, centre + half):
        p = o + t * a
        hit = np.asarray(on_carriage(p[0] + u[0] * ss, p[1] + u[1] * ss), dtype=bool)
        if hit.any():
            v = float(ss[int(np.argmax(hit))]) - STEP_M / 2
            best = v if best is None else min(best, v)
    return best


def side_pad(
    site: ForecourtSite,
    rule: ForecourtRule,
    buildings: Sequence[Building],
    prints: _Footprints,
    on_carriage: OnCarriage,
    road_s: float,
    taken: Sequence[Forecourt],
) -> Forecourt | None:
    """A pad beside the site's building, reaching the same street as its front: from
    ``CLEAR_M`` past the building's side out along the front, from the road edge back
    along the side wall. Both sides are tried at the rule's width (narrowed in 2 m steps
    to ``SIDE_MIN_WIDTH_M``) and depths ``SIDE_DEPTHS_M``; it must keep ``CLEAR_M`` from
    every footprint (its own included), stay off the carriageway and other pads. The
    side with the largest pad wins (right first on a tie); None when neither has room.
    The pad is its own driveway (it reaches the road)."""
    o = np.array([site.x, site.y], dtype=np.float64)
    u = unit_of_heading(site.heading_deg)
    t = np.array([-u[1], u[0]])
    own = next((b for b in buildings if b.id == site.building), None)
    if own is None:
        return None
    ring = np.asarray(own.outer, dtype=np.float64)
    along = (ring - o) @ t
    best: tuple[float, int, Forecourt] | None = None
    for rank, sign in enumerate((1.0, -1.0)):
        inner = (float(along.max()) if sign > 0 else float(-along.min())) + CLEAR_M
        found = None
        for depth in (d for d in SIDE_DEPTHS_M if d <= max(rule.depth_m, SIDE_DEPTHS_M[-1])):
            w = max(rule.width_m, SIDE_MIN_WIDTH_M)
            while w >= SIDE_MIN_WIDTH_M - 1e-9 and found is None:
                centre = sign * (inner + w / 2.0)
                # The street's edge straight out across the pad's width (a corner lot's
                # street comes nearer at the side).
                front = _street_s(o, u, t, centre, w / 2.0, on_carriage, road_s)
                if front is None or front - depth > -SIDE_ALONG_M:
                    w -= 2.0
                    continue
                s0 = front - depth
                origin = o + u * s0 + t * centre
                test = box(origin, u, 0.0, depth - STEP_M, w / 2.0)
                pts = _fill(test)
                if (
                    not prints.blocked(pts, CLEAR_M, None)
                    and not np.asarray(on_carriage(pts[:, 0], pts[:, 1]), dtype=bool).any()
                    and not any(f.contains(pts[:, 0], pts[:, 1]).any() for f in taken)
                ):
                    found = Forecourt(
                        site.pick_id,
                        site.service,
                        (float(origin[0]), float(origin[1])),
                        (float(u[0]), float(u[1])),
                        box(origin, u, 0.0, depth, w / 2.0),
                        None,
                        depth,
                        depth,
                        w,
                        rule.drive_m,
                        door=False,
                    )
                w -= 2.0
            if found is not None:
                break
        if found is not None:
            area = found.width_m * found.depth_m
            if best is None or area > best[0] + 1e-9:
                best = (area, rank, found)
    return best[2] if best is not None else None


def forecourt_profile(z_wall: float, z_road: float, road_s: float) -> tuple[float, float]:
    """(height at the wall, grade along ``out``): a straight line from the door's floor
    towards the road edge, limited to ``MAX_GRADE``; where the street is steeper the
    line keeps the door's floor and the driveway takes the rest near the road."""
    if road_s <= 1e-6:
        return z_wall, 0.0
    g = (z_road - z_wall) / road_s
    g = max(-MAX_GRADE, min(MAX_GRADE, g))
    return z_wall, g


def grade_nodes(
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    forecourt: Forecourt,
    z_wall: float,
    z_road: float,
    *,
    keep: Callable[[float, float], bool] | None = None,
    margin: float = 1.0,
) -> int:
    """Set the grid nodes under the forecourt (grown by ``margin``) to its graded line
    (``forecourt_profile``) in place; ``keep(x, y)`` true leaves a node alone (under
    another footprint, beside a carriageway). Returns the number of nodes changed."""
    h = heights
    rows, cols = h.shape
    z0, grade = forecourt_profile(z_wall, z_road, forecourt.road_s)
    rings = forecourt.rings()
    allp = np.vstack(rings)
    lo = allp.min(axis=0) - margin
    hi = allp.max(axis=0) + margin
    c0 = max(math.floor((lo[0] - origin[0]) / spacing), 0)
    c1 = min(math.ceil((hi[0] - origin[0]) / spacing), cols - 1)
    r0 = max(math.floor((lo[1] - origin[1]) / spacing), 0)
    r1 = min(math.ceil((hi[1] - origin[1]) / spacing), rows - 1)
    o = np.asarray(forecourt.origin)
    u = np.asarray(forecourt.out)
    changed = 0
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            x = origin[0] + c * spacing
            y = origin[1] + r * spacing
            if not bool(forecourt.contains(np.array([x]), np.array([y]), margin)[0]):
                continue
            if keep is not None and keep(x, y):
                continue
            s = float((np.array([x, y]) - o) @ u)
            z = z0 + grade * min(max(s, 0.0), forecourt.road_s)
            if abs(float(h[r, c]) - z) > 1e-6:
                h[r, c] = z
                changed += 1
    return changed


def _row_offsets(count: int, half_width: float) -> list[list[float]]:
    """Rows of ``count`` pump offsets along the front that keep ``DOOR_CLEAR_M`` either
    side of the door's line straight out (the door walk) and leave a car lane
    (``PUMP_LANE_M``) beside the outer pumps on a pad ``half_width`` either side of it,
    in the order tried: pumps alternating right and left of the door's walk, then all on
    its right, then all on its left, ``PUMP_SPACING_M`` apart on each side. Empty when
    none fits (a pad only as wide as its driveway takes no pumps)."""
    first = DOOR_CLEAR_M + PUMP_HALF_M
    both = sorted(
        (1.0 if k % 2 == 0 else -1.0) * (first + (k // 2) * PUMP_SPACING_M) for k in range(count)
    )
    right = [first + k * PUMP_SPACING_M for k in range(count)]
    left = sorted(-a for a in right)
    out = []
    for row in (both, right, left):
        fits = max(abs(a) for a in row) + PUMP_HALF_M + PUMP_LANE_M <= half_width + 1e-9
        if fits and row not in out:
            out.append(row)
    return out


def _pump_clear(
    pts: F64,
    out: F64,
    on_carriage: OnCarriage,
    prints: _Footprints,
    skip: str | None,
    keep: OnCarriage | None,
) -> bool:
    """Every pump of ``pts`` (n, 2) stands ``PUMP_GAP_M`` clear of the carriageway and
    of other footprints, and its island (``PUMP_HALF_M`` round it) off every walk,
    sidewalk and stair in ``keep``."""
    t = np.array([-out[1], out[0]])
    ring = np.vstack([pts + out * d for d in (-PUMP_GAP_M, PUMP_GAP_M)])
    if np.asarray(on_carriage(ring[:, 0], ring[:, 1]), dtype=bool).any():
        return False
    if prints.blocked(pts, PUMP_GAP_M, skip):
        return False
    if keep is not None:
        isle = np.vstack(
            [
                pts + out * du + t * dt
                for du in (-PUMP_HALF_M, 0.0, PUMP_HALF_M)
                for dt in (-PUMP_HALF_M, 0.0, PUMP_HALF_M)
            ]
        )
        if np.asarray(keep(isle[:, 0], isle[:, 1]), dtype=bool).any():
            return False
    return True


def pump_spots(
    forecourt: Forecourt,
    count: int,
    on_carriage: OnCarriage,
    buildings: Sequence[Building],
    skip: str | None = None,
    keep: OnCarriage | None = None,
) -> list[tuple[float, float]]:
    """Pumps alone on the pad where no canopy fits: a row along the front at least
    ``PUMP_WALL_M`` out from the wall and inside the pad, the door's walk left free
    (``_row_offsets``), ``PUMP_GAP_M`` clear of the carriageway and of other footprints
    and off every walk, sidewalk and stair (``keep``: true on one); empty when they do
    not fit (docs/spikes/38)."""
    if count <= 0:
        return []
    o = np.asarray(forecourt.origin)
    u = np.asarray(forecourt.out)
    t = np.array([-u[1], u[0]])
    prints = _footprints_of(buildings)
    far = min(forecourt.depth_m, forecourt.road_s) - PUMP_GAP_M
    if forecourt.door:
        rows = _row_offsets(count, forecourt.width_m / 2.0)
        near = PUMP_WALL_M
    else:
        # A side pad: one row along the street across the pad's middle, a car lane
        # behind it and beside the outer pumps.
        row = [(k - (count - 1) / 2.0) * PUMP_SPACING_M for k in range(count)]
        fits = max(abs(a) for a in row) + PUMP_HALF_M + PUMP_LANE_M <= forecourt.width_m / 2
        rows = [row] if fits else []
        near = PUMP_LANE_M + PUMP_HALF_M
    for offsets in rows:
        for s in sorted({max(forecourt.depth_m / 2, near), near, far}):
            if s < near - 1e-9 or s > far + 1e-9:
                continue
            pts = np.array([o + u * s + t * a for a in offsets])
            if _pump_clear(pts, u, on_carriage, prints, skip, keep):
                return [(float(p[0]), float(p[1])) for p in pts]
    return []


MAPPED_CANOPY_MIN_HALF_M = 2.5
"""Own choice: a mapped canopy narrower than twice this has no room for pumps under it
between its posts (docs/spikes/47)."""
MAPPED_PUMP_MAX_SPACING_M = 8.0
"""Own choice: pumps under a mapped canopy spread along it at most this far apart."""


def pumps_under_canopy(
    canopy: Building,
    count: int,
    on_carriage: OnCarriage,
    buildings: Sequence[Building],
    keep: OnCarriage | None = None,
) -> tuple[list[tuple[float, float]], float] | None:
    """Pumps under a mapped canopy (a roof on posts, docs/spikes/47): one row along the
    canopy's long axis through its middle, spread over it (``PUMP_SPACING_M`` to
    ``MAPPED_PUMP_MAX_SPACING_M`` apart, a car lane ``PUMP_LANE_M`` beyond the outer
    ones, away from the posts round the edge), clear of the carriageway and of other
    footprints and off every walk (``_pump_clear``). Returns (pump points, the row's
    direction in degrees) or None when the canopy is too narrow or the row is not
    clear."""
    from saearth.generate._buildgeom import oriented_rectangle

    if count <= 0:
        return None
    ring = np.asarray(canopy.outer, dtype=np.float64)
    centre, axis, half_l, half_w = oriented_rectangle(ring)
    if half_w < MAPPED_CANOPY_MIN_HALF_M:
        return None
    # A car lane beyond the outer pumps, under the roof (clear of its end posts).
    reach = half_l - PUMP_HALF_M - PUMP_LANE_M
    spacing = min(max(2.0 * half_l / count, PUMP_SPACING_M), MAPPED_PUMP_MAX_SPACING_M)
    if count > 1:
        spacing = min(spacing, 2.0 * reach / (count - 1))
    if reach < 0.0 or (count > 1 and spacing < PUMP_SPACING_M):
        return None
    pts = np.array([centre + axis * ((k - (count - 1) / 2.0) * spacing) for k in range(count)])
    if not all(point_in_ring(float(p[0]), float(p[1]), ring) for p in pts):
        return None
    across = np.array([-axis[1], axis[0]])
    if not _pump_clear(pts, across, on_carriage, _footprints_of(buildings), canopy.id, keep):
        return None
    return [(float(p[0]), float(p[1])) for p in pts], math.degrees(math.atan2(axis[1], axis[0]))


CANOPY_OVERHANG_M = 0.5
"""A canopy roof may reach this far past its pad's edges (never over a carriageway,
sidewalk or footprint)."""
CANOPY_SHIFT_M = 2.0
"""Canopy spots along the front are tried this far apart."""
POST_INSET = 0.9
"""Where the canopy's posts are taken to stand: the corners pulled this share of the
way from the centre."""


def canopy_spot(
    forecourt: Forecourt,
    size: tuple[float, float],
    count: int,
    on_carriage: OnCarriage,
    buildings: Sequence[Building],
    skip: str | None = None,
    keep: OnCarriage | None = None,
) -> tuple[F64, F64, list[tuple[float, float]]] | None:
    """(centre, ring, pumps) of a canopy standing on its pad, or None. ``size``: (along
    the front, out from the wall) in metres. The canopy keeps its long side along the
    front, lies inside the pad (``CANOPY_OVERHANG_M`` grace), keeps ``CLEAR_M`` from
    every footprint (its own building included) and keeps off the carriageway and every
    walk, sidewalk and stair; its pumps stand in a row under its middle, the door's walk
    left free (``pump_spots`` rules). Spots: deepest first along the door's line, then
    shifted either way in ``CANOPY_SHIFT_M`` steps."""
    lw, ld = size
    o = np.asarray(forecourt.origin)
    u = np.asarray(forecourt.out)
    t = np.array([-u[1], u[0]])
    prints = _footprints_of(buildings)
    half_w = forecourt.width_m / 2.0
    far = min(forecourt.depth_m, forecourt.road_s)
    s_hi = far + CANOPY_OVERHANG_M - ld / 2.0
    s_lo = max(PUMP_WALL_M, ld / 2.0 + CLEAR_M)
    if s_hi < s_lo - 1e-9:
        return None
    reach = half_w + CANOPY_OVERHANG_M - lw / 2.0
    if reach < -1e-9:
        return None
    shifts = [0.0]
    k = 1
    while k * CANOPY_SHIFT_M <= reach + 1e-9:
        shifts += [k * CANOPY_SHIFT_M, -k * CANOPY_SHIFT_M]
        k += 1
    pump_n = max(count, 0)
    for s in (s_hi, (s_hi + s_lo) / 2.0, s_lo):
        for a_c in shifts:
            c = o + u * s + t * a_c
            ring = box(c, u, -ld / 2.0, ld / 2.0, lw / 2.0)
            pts = _fill(ring)
            if np.asarray(on_carriage(pts[:, 0], pts[:, 1]), dtype=bool).any():
                continue
            # Its posts (the corners, a little in) off every walk, sidewalk and stair;
            # the roof may span the door walk.
            posts = c + (ring - c) * POST_INSET
            if keep is not None and np.asarray(keep(posts[:, 0], posts[:, 1]), dtype=bool).any():
                continue
            if prints.blocked(pts, CLEAR_M, None):
                continue
            pumps: list[tuple[float, float]] = []
            if pump_n:
                along = [a_c + ((q + 0.5) / pump_n - 0.5) * lw * 0.6 for q in range(pump_n)]
                if forecourt.door and any(abs(a) < DOOR_CLEAR_M + PUMP_HALF_M for a in along):
                    # Either side of the door's walk instead, still under the roof.
                    under = [
                        row
                        for row in _row_offsets(pump_n, math.inf)
                        if all(abs(a - a_c) + PUMP_HALF_M <= lw / 2.0 for a in row)
                    ]
                    if not under:
                        continue
                    along = under[0]
                pp = np.array([o + u * s + t * a for a in along])
                if not _pump_clear(pp, u, on_carriage, prints, skip, keep):
                    continue
                pumps = [(float(p[0]), float(p[1])) for p in pp]
            return c, ring, pumps
    return None


def keep_rings(forecourts: Sequence[Forecourt]) -> list[F64]:
    """Every keep-out ring: pads, driveways, canopies and pump islands."""
    out: list[F64] = []
    for f in forecourts:
        out.extend(f.rings())
        out.extend(f.extra_keep)
    return out
