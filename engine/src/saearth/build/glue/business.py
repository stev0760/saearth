"""Businesses and name signs for the real-terrain spike (``realterrain.py``;
docs/spikes/26-businesses-and-signs.md).

Glue between the spike and the engine stages that do the work:

- ``saearth.generate.business``: service picks that read as businesses (stock fronts,
  generated buildings on empty lots, fuel canopies and pumps);
- ``saearth.generate.signs`` and ``saearth.text``: name signs from the map data.

Also the ``biz`` shot group: cameras on every service pick, the fuel site of reports
77/78, a downtown block, the largest named store and three high doors, picked from the
library's picks and the map data (stable between builds), and ``bizcost``: the four
standard sweeps. Throwaway spike code: map assembly moves into the engine later.
"""

from __future__ import annotations

import itertools
import math
from pathlib import Path

import numpy as np

from saearth.build import cached
from saearth.build.log import note as log_note
from saearth.fetch.pois import (
    osm_records,
    overture_records,
)
from saearth.generate.poi_candidates import local_places

SHOP_SERVICES = (
    "ammu_nation",
    "burger_shot",
    "cluckin_bell",
    "well_stacked_pizza",
    "tattoo",
    "gym",
    "twenty_four_seven",
    "barber",
    "clothes_shop",
    "fuel_station",
)


def load_places(library, frame, extent):
    """Named places from the cached OpenStreetMap and Overture snapshots (offline)."""
    cache = Path(library) / "cache"
    recs = list(osm_records(cached.osm_pois(cache, frame, extent).pois))
    try:
        recs += list(overture_records(cached.overture_places(cache, frame, extent).data.places))
    except Exception as exc:
        log_note(f"places: no Overture places ({exc})")
    return [p for p in local_places(recs, frame, extent) if p.record.name]


def _unit(heading_deg):
    h = math.radians(heading_deg)
    return -math.sin(h), math.cos(h)


def _cam(name, x, y, z, lx, ly, lz):
    return f"{name} {x:.1f} {y:.1f} {z:.1f} {lx:.1f} {ly:.1f} {lz:.1f}"


def pick_shots(picks, ground):
    """A camera on each pick of the business services, from the street side of its
    door (the library's door, else the pick spot), 16 m out and 3.5 m up."""
    out = []
    seen = {}
    for p in sorted(picks, key=lambda q: (q.service, q.id)):
        if p.service not in SHOP_SERVICES:
            continue
        c = p.candidate
        if c is not None and c.door is not None:
            dx, dy, h = c.door.x, c.door.y, c.door.heading_deg
        else:
            dx, dy, h = p.x, p.y, p.heading_deg if p.heading_deg is not None else 0.0
        ux, uy = _unit(h)
        k = seen.get(p.service, 0)
        seen[p.service] = k + 1
        gz = ground(dx, dy)
        cx, cy = dx + ux * 16.0, dy + uy * 16.0
        out.append(_cam(f"biz_{p.service}{k}", cx, cy, ground(cx, cy) + 3.5, dx, dy, gz + 2.5))
    return out


def downtown_spot(places, buildings):
    """The named place with the most named places within 60 m that stand in a
    building (a downtown block), and the building centroid list."""
    pts = np.array([[p.x, p.y] for p in places])
    if len(pts) == 0:
        return None
    best = None
    for p in places:
        d = np.hypot(pts[:, 0] - p.x, pts[:, 1] - p.y)
        n = int((d < 60.0).sum())
        key = (n, p.record.id)
        if best is None or key > best[0]:
            best = (key, p)
    return best[1]


def street_view(name, x, y, road_graph, ground, eye=1.7, back=14.0):
    """A camera on the nearest carriageway to (x, y), ``back`` metres along it, eye
    height ``eye``, looking at the point 3 m up."""
    best = None
    for e in road_graph.edges:
        if e.highway in ("motorway", "motorway_link", "footway", "path", "steps", "cycleway"):
            continue
        pts = np.asarray(e.points, dtype=float)
        for a, b in itertools.pairwise(pts):
            ab = b - a
            t = float(np.clip(((x - a[0]) * ab[0] + (y - a[1]) * ab[1]) / max(ab @ ab, 1e-9), 0, 1))
            q = a + ab * t
            d = math.hypot(q[0] - x, q[1] - y)
            if best is None or d < best[0]:
                best = (d, q, ab / max(np.linalg.norm(ab), 1e-9))
    if best is None:
        return []
    _, q, u = best
    out = []
    for sgn, tag in ((1.0, "a"), (-1.0, "b")):
        cx, cy = q[0] + u[0] * back * sgn, q[1] + u[1] * back * sgn
        out.append(_cam(f"{name}_{tag}", cx, cy, ground(cx, cy) + eye, x, y, ground(x, y) + 3.0))
    return out


def biz_shots(picks, places, buildings, road_graph, ground, high_doors, fuel_spot=(-934.0, -752.0)):
    out = ["clock 13", "hud 0"]
    out += pick_shots(picks, ground)
    fx, fy = fuel_spot
    # Reports 77/78: the player stood at about (-935, -758) facing the empty lot.
    out.append(
        _cam(
            "biz_fuel_7778",
            -935.0,
            -772.0,
            ground(-935.0, -772.0) + 4.0,
            fx,
            fy,
            ground(fx, fy) + 2.0,
        )
    )
    spot = downtown_spot(places, buildings)
    if spot is not None:
        out += street_view("biz_downtown", spot.x, spot.y, road_graph, ground)
        out += street_view(
            "biz_downtown_far", spot.x, spot.y, road_graph, ground, eye=1.7, back=35.0
        )
    # The largest building holding a named shop.
    from saearth.model.buildings import point_in_ring

    shops = [p for p in places if p.record.tag("shop") or p.record.tag("overture:category")]
    best = None
    for b in sorted(buildings, key=lambda q: -q.area_m2)[:200]:
        for p in shops:
            if point_in_ring(p.x, p.y, b.outer):
                best = (b, p)
                break
        if best:
            break
    if best is not None:
        b, p = best
        out += street_view(
            "biz_bigstore", b.centroid[0], b.centroid[1], road_graph, ground, eye=4.0, back=45.0
        )
        # From higher up as well: the store stands behind its car park.
        out += street_view(
            "biz_bigstore_high",
            b.centroid[0],
            b.centroid[1],
            road_graph,
            ground,
            eye=25.0,
            back=60.0,
        )
    for k, d in enumerate(high_doors[:3]):
        _bid, x, y, nx, ny, drop = d
        cx, cy = x + nx * 12.0 - ny * 6.0, y + ny * 12.0 + nx * 6.0
        out.append(
            _cam(f"biz_highdoor{k}", cx, cy, ground(cx, cy) + 3.0, x, y, ground(x, y) + drop / 2)
        )
    return out


def cost_shots(first_id, tiles):
    """The four standard sweeps (as spike 24's stress list, one round)."""
    return [
        "clock 12",
        "hud 0",
        f"sweep sweep_town -510 -169 -25 890 -169 -25 24 600 {first_id} {tiles}",
        f"sweep sweep_we -2600 600 194 2600 600 194 24 600 {first_id} {tiles}",
        f"sweep sweep_sn -900 -2600 -40 -900 2600 -40 24 600 {first_id} {tiles}",
        f"sweep sweep_low -2400 1900 -8 600 2400 -8 24 600 {first_id} {tiles}",
    ]


def stair_walk_shots(high_doors, stairs, ground):
    """Walk the player up the first long straight stairs (three at most): stand at the
    foot, walk to the door, a picture at the top (the log has the heights)."""
    by_building = {s.id.split(":", 1)[1]: s for s in stairs if s.id.startswith("door:")}
    out = ["hud 0", "control 1"]
    k = 0
    for h in high_doors:
        if h.how != "straight" or h.building not in by_building:
            continue
        s = by_building[h.building]
        fx, fy = s.x + h.nx * (s.length_m + 1.5), s.y + h.ny * (s.length_m + 1.5)
        out += [
            f"hold stair{k}_foot {fx:.1f} {fy:.1f} ground 3",
            f"walk stair{k}_top {h.x + h.nx * 0.5:.1f} {h.y + h.ny * 0.5:.1f} "
            f"{ground(h.x, h.y) + h.drop_m:.1f} 30",
        ]
        k += 1
        if k == 3:
            break
    return out


TEST_NAMES = (
    "Книжная лавка",  # Cyrillic
    "مقهى النخلة 24",  # Arabic with digits
    "מאפיית העמק",  # Hebrew
    "नया भोजनालय",  # Devanagari
    "ร้านกาแฟสวน",  # Thai
    "春天小吃店",  # Chinese
    "Café Žlutá Lámpa",  # Latin with diacritics
    "Αρτοποιείο Νεφέλη",  # Greek
)
"""Made-up names (no real place) for the spike's script test (--sign-test-names)."""


def with_test_names(places, buildings, placed_ids=None):
    """The places with the names of the eight nearest the downtown spot (of those in
    ``placed_ids`` when given: places that got a sign) replaced by made-up names in
    other scripts (spike only: shows each script in game)."""
    import dataclasses

    spot = downtown_spot(places, buildings)
    if spot is None:
        return places
    pool = [p for p in places if placed_ids is None or p.record.id in placed_ids]
    near = sorted(pool, key=lambda p: (math.hypot(p.x - spot.x, p.y - spot.y), p.record.id))
    swap = {p.record.id: TEST_NAMES[k] for k, p in enumerate(near[: len(TEST_NAMES)])}
    out = []
    for p in places:
        if p.record.id in swap:
            p = dataclasses.replace(p, record=dataclasses.replace(p.record, name=swap[p.record.id]))
        out.append(p)
    return out


def door_tests(doors, inside, buildings, limit=6):
    """Walk in and out through the doors of the given buildings (stock exteriors,
    generated buildings, high doors): stand in the marker, log the area, then stand in
    the interior's own door marker and log where the player comes out."""
    out = ["keepscripts", "control 1"]
    k = 0
    for d in doors:
        if d.building not in buildings or d.marker not in inside:
            continue
        ix, iy, iz = inside[d.marker]
        tag = f"door{k}_{d.service}"
        out += [
            "control 1",
            f"hold {tag}_enter {d.x:.1f} {d.y:.1f} ground 6",
            f"scripts {tag}_inside picture",
            "control 1",
            f"hold {tag}_leave {ix:.2f} {iy:.2f} {iz + 0.6:.2f} 6",
            f"scripts {tag}_out picture",
        ]
        k += 1
        if k == limit:
            break
    return out


def sign_shots(plan, datum, test_only=False, limit=12):
    """A camera 7 m in front of signs, looking at the board: the made-up names in other
    scripts (``--sign-test-names``) first, then big boards, then projecting ones."""
    if plan is None:
        return []
    signs = list(plan.signs)
    chosen = [s for s in signs if s.name in TEST_NAMES]
    if not test_only:
        chosen += [s for s in signs if s.big][:3]
        chosen += [s for s in signs if s.projecting][:2]
    out = ["clock 13", "hud 0"]
    for k, s in enumerate(chosen[:limit]):
        cx, cy, cz = s.board.centre
        ox, oy = s.board.out
        d = 14.0 if s.big else 7.0
        if s.projecting:
            # Look along the street at the board's face.
            px, py = cx + ox * d, cy + oy * d
        else:
            px, py = cx + ox * d, cy + oy * d
        z = cz - datum
        out.append(_cam(f"sign{k:02d}", px, py, z - 0.8, cx, cy, z))
    return out
