"""Drawn solid things and the spots that keep clear of them, for the build (glue).

The rules are in ``saearth.generate.clearance``; this file gathers the build's drawn
solids (footprints, garages, the stock Pay 'n' Spray sets, stairs, walls, pier decks)
into one index, keeps the parked vehicles, the teleport places and the mission points
clear of them, gives the surface a mission point stands on (``StandGround``: the drawn
steps, porch decks and sidewalks too, not only the terrain and the roads), and writes
the audit of the finished map (``clearance.json`` and the findings).
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from saearth.generate import clearance as cl

REPORT_FILE = "clearance.json"
PLACE_REACH_M = 30.0
"""Own choice: how far a teleport place may move to stand clear of drawn solids."""


def solid_index(
    built: Sequence[Any] | None,
    *,
    skipped: Iterable[str] = (),
    spray_placed: Sequence[Any] = (),
    garage_pre: Mapping[str, Any] | None = None,
    bay_garages: Sequence[Any] = (),
    scape: Any = None,
    kit_plan: Any = None,
    pier_plan: Any = None,
    ground: Callable[[Any, Any], Any] | None = None,
) -> cl.SolidIndex:
    """Every drawn solid thing of the build:

    - ``built``: the footprints the build keeps; a footprint drawn as something else (a
      stock Pay 'n' Spray set, a safe house's garage, ``garage_pre``) or not drawn
      (``skipped``, the building meshes' list) is left out as a building;
    - ``garage_pre``: the garages drawn as drive-in shells (safe houses' garages and the
      service bays built onto a business), ``bay_garages``: the service bays built
      round a garage box in front of a business (``garagepads.bay_shell``);
    - ``spray_placed``: the stock Pay 'n' Spray sets (their footprints);
    - ``scape``: the streetscape's stairs and handrails, standing more than
      ``clearance.STAIR_MIN_HEIGHT_M`` over ``ground`` (vectorised, real metres);
    - ``kit_plan``: the kit's fences and walls; ``pier_plan``: pier decks."""
    from saearth.generate.buildings import roof_only
    from saearth.generate.garagepads import bay_shell

    pre = garage_pre or {}
    left = {str(g.building) for g in spray_placed if g.building}
    left |= {str(f.footprint) for f in pre.values() if f.footprint and f.shell}
    solids = cl.building_solids(built or (), left_out=left | set(skipped), roof_only=roof_only)
    for key, f in sorted(pre.items()):
        if len(f.shell or ()) == 4:
            solids.append(cl.garage_solid("garage", str(f.footprint or key), f.shell))
    for g in bay_garages:
        solids.append(cl.garage_solid("garage", f"bay:{g.pick_id}", bay_shell(g)))
    for g in spray_placed:
        solids.append(cl.garage_solid("spray", str(g.pick_id), g.footprint))
    if kit_plan is not None:
        solids += cl.wall_solids(kit_plan.runs)
    if pier_plan is not None:
        solids += cl.pier_solids(pier_plan.rects)
    tris = []
    if scape is not None:
        tris.append(cl.stair_triangles(scape.structures, ground))
    return cl.SolidIndex(solids, tris)


# --- parked vehicles -------------------------------------------------------------------


def vehicle_sizes(install: str | Path | None, model_ids: Iterable[int]) -> dict[int, Any]:
    """Model id -> ``vehicles.VehicleSize`` read from the user's own files (a model
    whose size cannot be read is left out: it is taken as ``RANDOM_CAR_SIZE``)."""
    from saearth.generate.vehicles import read_vehicle_ids, read_vehicle_sizes

    wanted = sorted({int(m) for m in model_ids if int(m) >= 0})
    if install is None or not wanted:
        return {}
    ide = Path(install) / "data" / "vehicles.ide"
    if not ide.is_file():
        return {}
    ids = read_vehicle_ids(ide)
    names = {ids[m] for m in wanted if m in ids}
    sizes = read_vehicle_sizes(Path(install), names)
    return {m: sizes[ids[m]] for m in wanted if m in ids and ids[m] in sizes}


def car_spot(gen: Any, label: str, sizes: Mapping[int, Any]) -> cl.Spot:
    """A script car generator (``scm.minimal.CarGenerator``: the game's angle, nose
    on +Y) as a vehicle spot with its model's plan box."""
    from saearth.generate.vehicles import RANDOM_CAR_SIZE

    size = sizes.get(int(gen.model_id), RANDOM_CAR_SIZE)
    return cl.Spot(
        cl.VEHICLE,
        label,
        float(gen.x),
        float(gen.y),
        float(gen.heading_deg) + 90.0,
        float(size.half_length),
        float(size.half_width),
        f"model {gen.model_id}",
    )


def keep_cars_clear(
    gens: Sequence[Any], labels: Sequence[str], index: cl.SolidIndex, sizes: Mapping[int, Any]
) -> tuple[list[Any], list[str], list[cl.Clash]]:
    """(kept generators, their labels, the clashes of the dropped ones): a parked
    vehicle inside or against a drawn solid is not spawned (the player could not drive
    it out: owner's play test of Cork, reports 180 and 181)."""
    kept, kept_labels, dropped = [], [], []
    for g, label in zip(gens, labels, strict=True):
        clash = cl.check(car_spot(g, label, sizes), index)
        if clash is None:
            kept.append(g)
            kept_labels.append(label)
        else:
            dropped.append(clash)
    return kept, kept_labels, dropped


# --- teleport places --------------------------------------------------------------------


def _ground_line(line: str) -> list[str] | None:
    parts = line.split()
    if len(parts) < 4 or parts[0].startswith("#") or not parts[3].startswith("ground"):
        return None
    try:
        float(parts[1])
        float(parts[2])
    except ValueError:
        return None
    return parts


def place_spots(lines: Iterable[str], skip: Iterable[str] = ()) -> list[cl.Spot]:
    """The places with height ``ground`` (the plugin looks down for it) as point spots;
    places named in ``skip`` are left out."""
    left_out = set(skip)
    out = []
    for line in lines:
        parts = _ground_line(line)
        if parts is None or parts[0] in left_out:
            continue
        out.append(cl.Spot(cl.PLACE, parts[0], float(parts[1]), float(parts[2])))
    return out


def keep_places_clear(
    lines: Sequence[str], index: cl.SolidIndex, skip: Iterable[str] = ()
) -> tuple[list[str], list[str]]:
    """(lines, notes): every place with height ``ground`` that stands inside or within
    ``clearance.POINT_CLEAR_M`` of a drawn solid moves to the nearest clear point
    within ``PLACE_REACH_M``; a place inside a garage moves to the garage's apron first.
    Places named in ``skip`` (the owner's pinned places) stay where they are."""
    left_out = set(skip)
    kinds = cl.SOLIDS_FOR[cl.PLACE]
    margin = cl.margin_for(cl.PLACE)
    out, notes = [], []
    for line in lines:
        parts = _ground_line(line)
        if parts is None or parts[0] in left_out:
            out.append(line)
            continue
        x, y = float(parts[1]), float(parts[2])
        hit = index.first_hit([x], [y], margin, kinds)
        if hit is None:
            out.append(line)
            continue
        sx, sy, toward = x, y, None
        ap = cl.apron(hit)
        if ap is not None and hit.kind in ("garage", "spray"):
            sx, sy, toward = ap[0], ap[1], (ap[2], ap[3])
        spot = cl.clear_spot(index, sx, sy, cl.PLACE, reach_m=PLACE_REACH_M, toward=toward)
        if spot is None:
            notes.append(
                f"place {parts[0]} at ({x:.1f}, {y:.1f}) by {hit.kind} {hit.id}: no clear "
                f"ground within {PLACE_REACH_M:.0f} m, left where it is"
            )
            out.append(line)
            continue
        parts[1], parts[2] = f"{spot[0]:.1f}", f"{spot[1]:.1f}"
        notes.append(
            f"place {parts[0]} moved from ({x:.1f}, {y:.1f}) by {hit.kind} {hit.id} "
            f"to ({spot[0]:.1f}, {spot[1]:.1f})"
        )
        out.append(" ".join(parts))
    return out, notes


# --- restart points ---------------------------------------------------------------------


def restart_spots(plan: Any) -> list[cl.Spot]:
    """The hospital and police restart points (not the player start) as point spots."""
    if plan is None:
        return []
    out = []
    for kind, sites in (("hospital", plan.hospitals), ("police", plan.police)):
        for k, s in enumerate(sites):
            if s.how != "start":
                out.append(cl.Spot(cl.RESTART, f"{kind}_{k}", s.x, s.y, what=s.pick_id))
    return out


# --- mission points ---------------------------------------------------------------------

MISSION_REACH_M = 10.0
"""Own choice: how far a mission point may move to stand clear of drawn solids (it stays
at the place the mission names: the door, the yard, the lot)."""
PICKUP_CLEAR_M = 5.0
"""Own choice: a mission's start marker, and each point the player walks onto, keeps at
least this far from every pickup of the map (a pickup triggers within about a metre;
its help text shows while the player stands on it)."""
PICKUP_CLEAR_TYPES = frozenset({"go_to", "deliver", "collect"})
"""The objectives whose point the player walks onto."""
STAND_CLEAR_M = 1.5
"""Own choice: a start marker and each point the player walks onto keep this far from
every drawn solid (a person needs room round him; the story generator keeps the same
from building footprints, ``story_reach.PERSON_CLEAR_M``)."""
APPROACH_M = 4.0
APPROACH_STEP_M = 1.0
APPROACH_SIDES = 2
STEP_UP_M = 0.6
WALL_REACH_M = 1.5
WALL_RISE_M = 1.0
"""Own choice: such a point has standing room (validation night4 N1: a contact's start
marker half inside a block against a wall, reachable from one side only). Nothing within
``WALL_REACH_M`` of it rises more than ``WALL_RISE_M`` over where the player stands there
(the ground, or any drawn top: a wall, a plinth, a terrace), and a straight walk of
``APPROACH_M`` reaches it from at least ``APPROACH_SIDES`` directions at least 90
degrees apart (of eight): ``APPROACH_STEP_M`` steps that keep 0.5 m from every solid,
climb or drop at most ``STEP_UP_M`` each (a kerb, a steep path; not a wall or a ledge)
and pass under no drawn top higher than the wall rise."""
TRUNK_CLEAR_M = 1.2
"""Own choice: a mission point (a person, a marker, a prop) keeps this far from the
centre of a tree trunk that collides (stock-style trunks are 0.3 m half wide in every
preset's ``forest collide``), so a man in the woods is never put inside a tree."""
TRUNK_BOX_CLEAR_M = 0.6
"""The same for every tested point of a vehicle's plan box."""


class Trunks:
    """The colliding tree trunks of the forest stands, by position, for the mission
    points to keep clear of (``clear``)."""

    CELL_M = 8.0

    def __init__(self, x: Any, y: Any) -> None:
        xs = np.asarray(x, dtype=np.float64)
        ys = np.asarray(y, dtype=np.float64)
        self.cells: dict[tuple[int, int], list[tuple[float, float]]] = {}
        for px, py in zip(xs.tolist(), ys.tolist(), strict=True):
            key = (int(px // self.CELL_M), int(py // self.CELL_M))
            self.cells.setdefault(key, []).append((px, py))
        self.count = int(xs.size)

    @classmethod
    def of_stands(cls, stands: Any) -> Trunks | None:
        """The trunks of the stands that collide, or None without stands."""
        if stands is None or not len(stands):
            return None
        keep = np.asarray(stands.collide, dtype=bool)
        return cls(np.asarray(stands.x)[keep], np.asarray(stands.y)[keep])

    def clear(self, x: float, y: float, reach: float) -> bool:
        """No trunk centre within ``reach`` of (x, y)."""
        cx, cy = int(x // self.CELL_M), int(y // self.CELL_M)
        span = int(reach // self.CELL_M) + 1
        r2 = reach * reach
        for i in range(cx - span, cx + span + 1):
            for j in range(cy - span, cy + span + 1):
                for px, py in self.cells.get((i, j), ()):
                    if (px - x) ** 2 + (py - y) ** 2 < r2:
                        return False
        return True


def walk_blocks(meshes: Iterable[Mapping[int, Any] | None]) -> list[np.ndarray]:
    """The (n, 3, 3) triangles of drawn collision meshes (tile -> a mesh with
    ``positions`` in local metres, real heights, and ``triangles``), tiles in order."""
    out = []
    for tiles in meshes:
        for key in sorted(tiles or {}):
            t = tiles[key]
            tris = np.asarray(t.triangles, dtype=np.int64)
            if len(tris):
                out.append(np.asarray(t.positions, dtype=np.float64)[tris])
    return out


class StandGround:
    """The height the player stands at on a point (game metres): ``base`` (the terrain,
    or the road surface where a road is), or the highest drawn top over it lower than
    ``clearance.STAND_HEADROOM_M`` (a step, a stair tread, a porch deck, a stoop, a
    sidewalk: there is no room to stand beneath it). ``meshes``: the drawn collision
    meshes (``walk_blocks``) in real metres; ``datum`` turns real metres into game
    metres. The drawn surface is gathered at the first call."""

    def __init__(
        self,
        base: Callable[[float, float], float],
        meshes: Iterable[Mapping[int, Any] | None],
        datum: float,
    ) -> None:
        self.base = base
        self.datum = float(datum)
        self._meshes: list[Mapping[int, Any] | None] | None = list(meshes)
        self._sampler: Any = None

    def _surface(self) -> Any:
        if self._meshes is not None:
            from saearth.generate.roadride import surface_sampler

            blocks = walk_blocks(self._meshes)
            self._sampler = surface_sampler(blocks) if blocks else None
            self._meshes = None
        return self._sampler

    def drawn_top(self, x: float, y: float, base: float) -> float:
        """The highest drawn top at the point no higher than the headroom over ``base``
        (game metres); NaN where there is none."""
        s = self._surface()
        if s is None:
            return math.nan
        cap = np.array([base + self.datum + cl.STAND_HEADROOM_M])
        return float(s.top(np.array([x]), np.array([y]), below=cap)[0]) - self.datum

    def __call__(self, x: float, y: float) -> float:
        g = float(self.base(x, y))
        top = self.drawn_top(x, y, g)
        return max(g, top) if math.isfinite(top) else g

    def highest_top(self, x: float, y: float) -> float:
        """The highest drawn top at the point (game metres), however high; NaN where
        nothing is drawn there."""
        s = self._surface()
        if s is None:
            return math.nan
        return float(s.top(np.array([x]), np.array([y]))[0]) - self.datum


class MissionPoints:
    """Keeps the points of mission documents clear of the drawn solids (``settle``),
    the way restart points are: a point inside or by a solid moves to the nearest
    clear point within ``MISSION_REACH_M``; one that cannot is left where it is and
    named in plain words. ``size_of``: a vehicle model's ``VehicleSize`` (None: the
    size of a random car). Every point settled is kept (``spots``) for the audit of the
    finished map, and every change (``changed``) for its report. ``pickups``: the points
    of the map's pickups (a safe house's for-sale sign, weapons, armour, collectibles); a
    start marker and every point the player walks onto keep ``PICKUP_CLEAR_M`` from
    each (validation F4: a contact's marker on a for-sale sign showed "Press TAB to
    purchase" through the whole briefing)."""

    def __init__(
        self,
        index: cl.SolidIndex,
        size_of: Callable[[int], Any] | None = None,
        trunks: Trunks | None = None,
        pickups: Sequence[tuple[float, float]] = (),
        ground: Callable[[float, float], float] | None = None,
    ) -> None:
        self.index = index
        self.size_of = size_of
        self.trunks = trunks
        self.ground = ground
        self.pickups = (
            np.asarray([[float(q[0]), float(q[1])] for q in pickups], dtype=np.float64)
            if len(pickups)
            else np.zeros((0, 2))
        )
        self.spots: list[cl.Spot] = []
        self.changed: list[str] = []

    def _standing_room(self, px: float, py: float) -> bool:
        """Room to stand at the point and a clear way to it (``STAND_CLEAR_M``,
        ``APPROACH_M`` and the rest): solids from the index, heights from ``ground``
        (without one, the solids only)."""
        kinds = cl.SOLIDS_FOR[cl.MISSION]
        if not self.index.clear(px, py, STAND_CLEAR_M, kinds):
            return False
        ground = self.ground
        tops = getattr(ground, "highest_top", None)

        def blocked_over(qx: float, qy: float, stand: float) -> bool:
            if tops is None:
                return False
            t = float(tops(qx, qy))
            return math.isfinite(t) and t > stand + WALL_RISE_M

        z0 = float(ground(px, py)) if ground is not None else 0.0
        if blocked_over(px, py, z0):
            return False
        dirs = [math.radians(45.0 * k) for k in range(8)]
        if ground is not None:
            for a in dirs:
                qx, qy = px + WALL_REACH_M * math.cos(a), py + WALL_REACH_M * math.sin(a)
                if float(ground(qx, qy)) > z0 + WALL_RISE_M or blocked_over(qx, qy, z0):
                    return False
        steps = round(APPROACH_M / APPROACH_STEP_M)
        open_dirs = []
        for k, a in enumerate(dirs):
            prev = z0
            ok = True
            for i in range(1, steps + 1):
                d = i * APPROACH_STEP_M
                qx, qy = px + d * math.cos(a), py + d * math.sin(a)
                if not self.index.clear(qx, qy, cl.POINT_CLEAR_M, kinds):
                    ok = False
                    break
                if ground is not None:
                    z = float(ground(qx, qy))
                    if abs(z - prev) > STEP_UP_M or blocked_over(qx, qy, z):
                        ok = False
                        break
                    prev = z
            if ok:
                open_dirs.append(k)
        # Two of them at least 90 degrees apart (two steps of 45).
        return any(min((b - a) % 8, (a - b) % 8) >= 2 for a in open_dirs for b in open_dirs)

    def _pickup_clear(self, px: float, py: float) -> bool:
        """No pickup within ``PICKUP_CLEAR_M`` of the point."""
        if not self.pickups.size:
            return True
        d = np.hypot(self.pickups[:, 0] - px, self.pickups[:, 1] - py)
        return bool((d >= PICKUP_CLEAR_M).all())

    def _box(self, doc: Mapping[str, Any], p: Any) -> tuple[float, float, float]:
        from saearth.generate.vehicles import RANDOM_CAR_SIZE

        node: Any = doc
        for key in p.path[:-1]:
            node = node[key]
        model = node.get("model")
        if model is None:
            model = ((node.get("protect") or {}).get("vehicle") or {}).get("model")
        size = None
        if model is not None and self.size_of is not None:
            size = self.size_of(int(model))
        size = size or RANDOM_CAR_SIZE
        # Game heading (0 north, the nose on +Y) to the spot's (counter-clockwise from +X).
        return p.heading + 90.0, float(size.half_length), float(size.half_width)

    def _trunk_check(
        self, box: tuple[float, float, float] | None
    ) -> Callable[[float, float], bool]:
        """A test that a point (or a vehicle's plan box there) keeps clear of trunks."""
        trunks = self.trunks
        assert trunks is not None
        if box is None:
            return lambda px, py: trunks.clear(px, py, TRUNK_CLEAR_M)

        def box_clear(px: float, py: float) -> bool:
            bx, by = cl.box_points(px, py, box[0], box[1], box[2])
            return all(
                trunks.clear(float(qx), float(qy), TRUNK_BOX_CLEAR_M)
                for qx, qy in zip(bx, by, strict=True)
            )

        return box_clear

    def settle(
        self,
        doc: Mapping[str, Any],
        zone_at: Callable[[float, float], str | None] | None = None,
    ) -> tuple[dict[str, Any], list[str]]:
        """(the document with its points moved clear, notes in plain words). A point
        given with a height by hand stays as written. A gang member or the start of a
        takeover moves only within its zone (``zone_at``); the start marker moves only
        where the contact beside it stands clear too."""
        from saearth.scm import storymissions as sm

        name = f'"{doc.get("title") or doc.get("id")}"'
        start = doc["start"]
        heading = float(start.get("heading", 0.0) or 0.0)
        with_contact = bool(doc.get("contact"))
        moved: dict[tuple[str | int, ...], list[float]] = {}
        notes: list[str] = []
        for p in sm.placed_points(doc):
            if p.kind in (sm.BOAT, sm.ON_WATER):
                # Afloat: put on the drawn water when the mission is compiled
                # (``MissionWater``), never moved onto the bank as a car would be.
                continue
            vehicle = p.kind == sm.VEHICLE
            kind = cl.VEHICLE if vehicle else cl.MISSION
            box = self._box(doc, p) if vehicle else None
            checks: list[Callable[[float, float], bool]] = []
            names: list[str] = []
            if p.path == ("start", "at") and with_contact:

                def contact_clear(px: float, py: float) -> bool:
                    cx, cy = sm.contact_spot(px, py, heading)
                    margin = cl.margin_for(cl.MISSION)
                    return self.index.clear(cx, cy, margin, cl.SOLIDS_FOR[cl.MISSION])

                checks.append(contact_clear)
                names.append("where the contact beside it is by a drawn solid")
            if self.trunks is not None:
                checks.append(self._trunk_check(box))
                names.append("by a tree trunk")
            ob = doc["objectives"][int(p.path[1])] if p.path[0] == "objectives" else None
            walked_onto = p.path == ("start", "at") or (
                ob is not None and p.path[-1] == "at" and ob.get("type") in PICKUP_CLEAR_TYPES
            )
            if walked_onto and self.pickups.size:
                checks.append(self._pickup_clear)
                names.append("by a pickup")
            if walked_onto:
                checks.append(self._standing_room)
                names.append(
                    "with no room to stand (a solid within 1.5 m, a wall or a ledge beside "
                    "it, or no clear way in from two sides)"
                )
            if zone_at is not None and ob is not None and ob.get("type") == "take_over_zone":
                zone = zone_at(p.x, p.y)
                if zone is not None:
                    checks.append(lambda px, py, z=zone: zone_at(px, py) == z)
                    names.append("out of its zone")

            def why(
                px: float, py: float, checks: list[Any] = checks, names: list[str] = names
            ) -> str:
                failed = [n for c, n in zip(checks, names, strict=True) if not c(px, py)]
                return " and ".join(failed) or "by a drawn solid"

            def ok(px: float, py: float, checks: list[Any] = checks) -> bool:
                return all(c(px, py) for c in checks)

            x, y = p.x, p.y
            label = f"{doc.get('id')}: {p.where}"
            what = f"mission {name}"
            spot_box = (box[0], box[1], box[2]) if box is not None else (0.0, 0.0, 0.0)
            if not p.given_z:
                got = cl.clear_spot(self.index, x, y, kind, reach_m=MISSION_REACH_M, ok=ok, box=box)
                if got is None:
                    spot = cl.Spot(kind, label, x, y, *spot_box, what)
                    clash = cl.check(spot, self.index)
                    by = (
                        f"{'inside' if clash.inside else 'by'} a drawn {clash.solid_kind} "
                        f"({clash.solid_id})"
                        if clash is not None
                        else why(x, y)
                    )
                    line = (
                        f"mission {name}: {p.where} at ({x:.1f}, {y:.1f}) stands {by}, and "
                        f"no clear ground within {MISSION_REACH_M:.0f} m; left where it is, "
                        "the player may not be able to reach it"
                    )
                    notes.append(line)
                    self.changed.append(line)
                elif (got[0], got[1]) != (x, y):
                    spot = cl.Spot(kind, label, x, y, *spot_box, what)
                    clash = cl.check(spot, self.index)
                    by = (
                        f"by a drawn {clash.solid_kind} ({clash.solid_id})"
                        if clash is not None
                        else why(x, y)
                    )
                    line = (
                        f"mission {name}: {p.where} was {by}, moved "
                        f"{math.hypot(got[0] - x, got[1] - y):.1f} m from ({x:.1f}, {y:.1f}) "
                        f"to ({got[0]:.1f}, {got[1]:.1f})"
                    )
                    notes.append(line)
                    self.changed.append(line)
                    moved[p.path] = [got[0], got[1]]
                    x, y = got
            self.spots.append(cl.Spot(kind, label, x, y, *spot_box, what))
        return (sm.with_points(doc, moved) if moved else dict(doc)), notes

    def settle_point(self, x: float, y: float, what: str) -> tuple[float, float, list[str]]:
        """A single marker the player walks onto (a job board), kept clear like a
        mission point: (x, y, notes)."""
        got = cl.clear_spot(self.index, x, y, cl.MISSION, reach_m=MISSION_REACH_M)
        notes = []
        if got is None:
            notes.append(
                f"{what} at ({x:.1f}, {y:.1f}) stands by a drawn solid, and no clear ground "
                f"within {MISSION_REACH_M:.0f} m; left where it is"
            )
        elif got != (x, y):
            notes.append(
                f"{what} was by a drawn solid, moved from ({x:.1f}, {y:.1f}) to "
                f"({got[0]:.1f}, {got[1]:.1f})"
            )
            x, y = got
        self.changed += notes
        self.spots.append(cl.Spot(cl.MISSION, what, x, y, what=what))
        return x, y, notes


BOAT_SIZE = (4.0, 1.5)
"""(half length, half width) of a boat whose size cannot be read from the user's files:
about a speedboat's (own choice; the stock speeder is about 8 by 3 m)."""


class MissionWater:
    """The water a build draws, for the points of a mission that stand on it
    (``storymissions.compile_mission``'s ``water``): a boat put afloat and checkpoints on
    the surface. ``depth`` and ``level`` are ``water.BuiltWater``'s (real metres;
    ``datum`` turns them into game metres), ``size_of`` a vehicle model's size,
    ``index`` the drawn solids a boat keeps clear of (a pier deck over the water)."""

    def __init__(
        self,
        depth: Callable[[Any, Any], Any],
        level: Callable[[Any, Any], Any],
        datum: float,
        size_of: Callable[[int], Any] | None = None,
        index: cl.SolidIndex | None = None,
    ) -> None:
        self.depth = depth
        self.level = level
        self.datum = float(datum)
        self.size_of = size_of
        self.index = index

    @classmethod
    def of_build(
        cls,
        built: Any,
        datum: float,
        size_of: Callable[[int], Any] | None = None,
        index: cl.SolidIndex | None = None,
    ) -> MissionWater:
        """From the build's ``water.BuiltWater``."""
        return cls(built.depth, built.level, datum, size_of, index)

    def _z(self, x: float, y: float) -> float:
        return float(self.level(np.array([x]), np.array([y]))[0]) - self.datum

    def place_boat(
        self,
        model: int,
        x: float,
        y: float,
        heading: float,
        board_from: Sequence[float] | None = None,
        toward: Sequence[float] | None = None,
    ) -> tuple[float, float, float] | str:
        """(x, y, z) where the boat floats (``boatwater.boat_spot``; z the drawn level
        plus ``storymissions.BOAT_LIFT_M``, game metres), or why it cannot, in plain
        words. ``heading`` in game degrees (0 north). ``toward`` (the first checkpoint
        of a course it is taken on): the boat then waits where it can run straight out
        to the deepest water near it, not in a pocket behind a bar."""
        from saearth.generate import boatwater
        from saearth.scm.storymissions import BOAT_LIFT_M

        size = self.size_of(int(model)) if self.size_of is not None else None
        hl, hw = (
            (float(size.half_length), float(size.half_width)) if size is not None else BOAT_SIZE
        )
        ccw = float(heading) + 90.0
        index = self.index
        margin = cl.margin_for(cl.VEHICLE)
        kinds = cl.SOLIDS_FOR[cl.VEHICLE]

        def ok(px: float, py: float) -> bool:
            if index is not None:
                bx, by = cl.box_points(px, py, ccw, hl, hw)
                if index.first_hit(bx, by, margin, kinds) is not None:
                    return False
            if toward is None:
                return True
            # Not in a pocket behind a bar: a straight run out to the deepest water
            # near it.
            dx, dy, _ = boatwater._deepest(self.depth, px, py, boatwater.COURSE_REACH_M)
            return boatwater.channel_problem(self.depth, self.level, [(px, py), (dx, dy)]) is None

        start = (float(board_from[0]), float(board_from[1])) if board_from else None
        got = boatwater.boat_spot(
            self.depth, float(x), float(y), ccw, hl, hw, board_from=start, ok=ok
        )
        if got is None:
            return (
                f"the boat at ({x:.0f}, {y:.0f}) does not float there: no spot within "
                f"{boatwater.BOARD_REACH_M:.0f} m is on drawn water "
                f"{boatwater.BOAT_MIN_DEPTH_M:g} m deep with room to turn and clear of "
                "drawn solids"
            )
        return got[0], got[1], round(self._z(*got) + BOAT_LIFT_M, 2)

    def course(
        self, points: Sequence[Sequence[float]], start: Sequence[float] | None = None
    ) -> list[tuple[float, float, float]] | str:
        """The checkpoints fitted to the drawn water (``boatwater.settle_course``: moved
        off shallows, one put in where a straight run between two would cross them) at
        the water's surface (game metres), or why a boat cannot run them, in plain
        words. ``start``: where the boat waits, the run to the first checkpoint is
        checked too."""
        from saearth.generate import boatwater

        pts = [(float(p[0]), float(p[1])) for p in points]
        first = (float(start[0]), float(start[1])) if start is not None else None
        fitted, problem = boatwater.settle_course(self.depth, self.level, pts, start=first)
        if problem is not None:
            return f"the course on the water cannot be run by boat: {problem}"
        return [(x, y, round(self._z(x, y), 2)) for x, y in fitted]


class _NoWater:
    """A build that draws no water (``--no-water``): a mission on the water is left out."""

    WHY = "this build draws no water (water switched off), so it has no place for a boat"

    def place_boat(self, *args: Any, **kw: Any) -> str:
        return self.WHY

    def course(self, *args: Any, **kw: Any) -> str:
        return self.WHY


NO_MISSION_WATER = _NoWater()


# --- the audit of the finished map ------------------------------------------------------


def write_report(
    out: Path,
    index: cl.SolidIndex,
    spots: Sequence[cl.Spot],
    clashes: Sequence[cl.Clash],
    changed: Mapping[str, Sequence[str]],
) -> str:
    """Write ``clearance.json`` (the rules, the solids, the spots checked and every
    clash left, and what the build changed to keep clear) and return the log note."""
    tally = cl.tally(spots, clashes)
    data = {
        "rules": {
            "vehicle_clear_m": cl.VEHICLE_CLEAR_M,
            "restart_clear_m": cl.RESTART_CLEAR_M,
            "point_clear_m": cl.POINT_CLEAR_M,
            "mission_clear_m": cl.MISSION_CLEAR_M,
            "mission_reach_m": MISSION_REACH_M,
            "stand_headroom_m": cl.STAND_HEADROOM_M,
            "stair_min_height_m": cl.STAIR_MIN_HEIGHT_M,
            "apron_m": cl.APRON_M,
            "solids_for": {k: sorted(v) for k, v in cl.SOLIDS_FOR.items()},
        },
        "solids": index.counts(),
        "checked": tally,
        "clashes": [
            {
                "spot": c.spot.kind,
                "id": c.spot.id,
                "what": c.spot.what,
                "x": round(c.spot.x, 2),
                "y": round(c.spot.y, 2),
                "solid": c.solid_kind,
                "solid_id": c.solid_id,
                "inside": c.inside,
            }
            for c in clashes
        ],
        "changed": {k: list(v) for k, v in sorted(changed.items())},
    }
    (out / REPORT_FILE).write_text(
        json.dumps(data, indent=1, ensure_ascii=True) + "\n", encoding="ascii", newline="\n"
    )
    left = ", ".join(
        f"{kind} {sum(v for k, v in row.items() if k != 'checked')} of {row['checked']}"
        for kind, row in tally.items()
    )
    moved = ", ".join(f"{len(v)} {k}" for k, v in sorted(changed.items()) if v) or "nothing"
    return (
        f"clearance: spots inside or against a drawn solid: {left or 'none checked'} "
        f"(solids {index.counts()}); changed to keep clear: {moved}"
    )


def findings(clashes: Sequence[cl.Clash]) -> list[Any]:
    """One finding per clash left in the finished map."""
    from saearth.generate.analysis import make

    what = {
        cl.VEHICLE: "A parked vehicle",
        cl.RESTART: "A respawn point",
        cl.PLACE: "A teleport place",
        cl.MISSION: "A mission point",
    }
    out = []
    for c in clashes:
        how = "inside" if c.inside else "against"
        label = what.get(c.spot.kind, c.spot.kind)
        if c.spot.kind == cl.VEHICLE and c.spot.what.startswith("mission "):
            label = "A car a mission makes"
        out.append(
            make(
                "spot_in_solid",
                "medium",
                (c.spot.x, c.spot.y),
                (f"{c.spot.kind}:{c.spot.id}", c.solid_id),
                f"{label} ({c.spot.id}) stands {how} a "
                f"{c.solid_kind} ({c.solid_id}): the player could be stuck there.",
                (),
                {"spot": c.spot.kind, "solid": c.solid_kind, "inside": c.inside},
            )
        )
    return out


def terrain_ground(grid: Any, spacing: float, origin: tuple[float, float], half: float):  # type: ignore[no-untyped-def]
    """A vectorised ground sampler on a height grid, clipped to the core."""
    from saearth.build.terrain import terrain_height

    def ground(x: Any, y: Any) -> Any:
        xs = np.clip(np.asarray(x, dtype=np.float64), -half, half)
        ys = np.clip(np.asarray(y, dtype=np.float64), -half, half)
        return terrain_height(grid, spacing, origin, xs, ys)

    return ground
