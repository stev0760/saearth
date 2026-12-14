"""Streetscape and flood banks for the real-terrain spike (``realterrain.py``;
docs/spikes/23-streetscape-ground.md).

Glue between the spike and the engine stages that do the work:

- ``saearth.fetch.banks`` and ``saearth.generate.banks``: levees raised along their
  mapped lines (height from the tag, the preset or an override-log edit);
- ``saearth.generate.entrances``: mapped entrances matched to building outlines;
- ``saearth.generate.streetscape``: walks, steps, sidewalks and kerbs, door walks and
  downtown paving, by the ``street`` lines of the regional preset.

Throwaway spike code: map assembly moves into the engine later.
"""

from __future__ import annotations

import itertools
import time
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

from saearth.build import cached
from saearth.generate import banks as gbanks
from saearth.generate import entrances as gentr
from saearth.generate import streetscape as gss
from saearth.generate.street_style import load_street_style


def grade_banks(real, spacing, origin, frame, extent, library, road_graph, water, edits, preset):
    """(heights, note, grade): the levees raised into the final grid."""
    t0 = time.time()
    style = load_street_style(preset)
    raw = cached.bank_data(Path(library) / "cache", frame, extent).raw
    lines = gbanks.bank_lines(
        ((w.feature_id, w.node_refs, w.tag_map()) for w in raw.ways), raw.nodes, frame
    )
    roads = []
    if road_graph is not None:
        roads = [
            (np.asarray(e.points, dtype=np.float64), e.width_m / 2.0)
            for e in road_graph.edges
            if e.for_vehicles and not e.tunnel and not e.bridge
        ]
    grade = gbanks.grade_banks(
        real,
        spacing,
        origin,
        lines,
        height_m=style.bank_height_m,
        crest_m=style.bank_crest_m,
        slope=style.bank_slope,
        smooth_m=style.bank_smooth_m,
        clear_m=style.bank_clear_m,
        above_high_m=style.bank_above_high_m,
        roads=roads,
        water=None if water is None else water.bed,
        overrides=gbanks.bank_heights(edits, [line.id for line in lines]),
    )
    sources = Counter(src for _, src in grade.heights_used.values())
    note = (
        f"banks: {len(lines)} lines ({len(grade.crests)} raised, {len(grade.skipped)} not), "
        f"{grade.length_m:.0f} m, crest {style.bank_height_m:g} m above the lower side by "
        f"default (sources {dict(sources)}), {grade.changed_nodes} grid nodes raised by up "
        f"to {grade.max_raise_m:.1f} m; roads cut through; {time.time() - t0:.1f} s"
    )
    return grade.heights, note, grade


def match_entrances(roofed, fronts, frame, extent, library):
    """(buildings with their mapped entrance, note)."""
    cache = Path(library) / "cache"
    paths = [
        cached.road_data(cache, frame, extent).path,
        cached.building_tag_data(cache, frame, extent).path,
    ]
    nodes = gentr.entrances_from_overpass(p.read_bytes() for p in paths)
    ents = gentr.local_entrances(nodes, frame, extent)
    match = gentr.match_entrances(
        roofed, ents, street_side={k: f.direction for k, f in (fronts or {}).items()}
    )
    note = (
        f"entrances: {len(nodes)} mapped entrance nodes ({len(ents)} in the core), "
        f"{len(match.matched)} buildings take one as their door, {match.extra} more on "
        f"buildings that already have one, {len(match.skipped)} of a kind never used "
        f"(emergency, garage), {len(match.unmatched)} near no outline"
    )
    return list(match.buildings), note


class Prepared:
    """The streetscape up to the door walks (``gss.StreetBase``), with the inputs it was
    made from. The buildings stage makes it for its high-door pass; the streetscape
    stage finishes it when it is given the same inputs (it does not read the doors),
    else it starts again."""

    def __init__(
        self,
        road_graph,
        road_meshes,
        real,
        spacing,
        origin,
        preset,
        typing,
        roofed,
        long_stairs=True,
        forecourts=(),
        chain_runner=None,
    ):
        import dataclasses

        from saearth.generate import buildings as gbuildings

        style = load_street_style(preset)
        if not long_stairs:
            style = dataclasses.replace(style, door_long_rise_m=0.0)
        groups = typing.preset.groups if typing is not None else {}
        fronts = typing.fronts if typing is not None else {}
        self.kinds, bkinds = gss.street_kinds(
            road_graph, roofed, fronts, groups, style, gbuildings.rule_class
        )
        self.base = gss.prepare_streetscape(
            road_graph,
            road_meshes,
            real,
            spacing,
            origin,
            style,
            kinds=self.kinds,
            building_kinds=bkinds,
            buildings=roofed,
            forecourts=forecourts,
            chain_runner=chain_runner,
        )
        self._key = (road_graph, road_meshes, real, typing, roofed, forecourts)
        self._items = (tuple(roofed), tuple(forecourts))
        self._values = (spacing, tuple(origin), preset, bool(long_stairs))
        self._heights = np.array(real, dtype=np.float64, copy=True)

    def matches(
        self,
        road_graph,
        road_meshes,
        real,
        spacing,
        origin,
        preset,
        typing,
        roofed,
        long_stairs,
        forecourts,
    ) -> bool:
        """The same inputs: the same objects, holding the same buildings and forecourts
        and the same heights, and the same values; and not finished yet."""
        key = (road_graph, road_meshes, real, typing, roofed, forecourts)
        items = (tuple(roofed), tuple(forecourts))
        return (
            not self.base.used
            and all(a is b for a, b in zip(key, self._key, strict=True))
            and all(
                len(a) == len(b) and all(x is y for x, y in zip(a, b, strict=True))
                for a, b in zip(items, self._items, strict=True)
            )
            and (spacing, tuple(origin), preset, bool(long_stairs)) == self._values
            and np.array_equal(np.asarray(real, dtype=np.float64), self._heights, equal_nan=True)
        )


def refused_doors(
    prepared: Prepared, doors, shopfronts=frozenset(), door_runner=None
) -> frozenset[str]:
    """``refused_high_doors`` of the streetscape ``prepared`` would give with ``doors``,
    from the high doors' outcomes alone (nothing is drawn; ``prepared`` is only read).
    ``door_runner``: the door walks on all cores (``streetwork.door_runner``)."""
    high = gss.high_door_outcomes(
        prepared.base, doors, frozenset(shopfronts), door_runner=door_runner
    )
    return frozenset(h.building for h in high if h.how not in SERVED)


def build(
    road_graph,
    road_meshes,
    real,
    spacing,
    origin,
    preset,
    typing,
    roofed,
    doors,
    long_stairs=True,
    forecourts=(),
    shopfronts=frozenset(),
    prepared: Prepared | None = None,
    chain_runner=None,
    door_runner=None,
):
    """(streetscape, note). ``shopfronts``: buildings with a shopfront (no stair along
    their wall, docs/spikes/47). ``prepared``: the part before the door walks, made
    earlier from the same inputs (used only when they are the same). ``chain_runner``,
    ``door_runner``: how the kerb chains and the door walks are shared out
    (``saearth.build.streetwork``)."""
    t0 = time.time()
    if prepared is None or not prepared.matches(
        road_graph,
        road_meshes,
        real,
        spacing,
        origin,
        preset,
        typing,
        roofed,
        long_stairs,
        forecourts,
    ):
        prepared = Prepared(
            road_graph,
            road_meshes,
            real,
            spacing,
            origin,
            preset,
            typing,
            roofed,
            long_stairs=long_stairs,
            forecourts=forecourts,
            chain_runner=chain_runner,
        )
    kinds = prepared.kinds
    scape = gss.finish_streetscape(
        prepared.base, doors, frozenset(shopfronts), door_runner=door_runner
    )
    st = scape.structures
    looks = Counter()
    for t in st.tiles.values():
        for k, n in zip(*np.unique(t.face_looks, return_counts=True), strict=True):
            looks[st.look_names[int(k)]] += int(n)
    c = scape.counts
    tall = max(scape.stairs, key=lambda s: (s.rise_m, s.id), default=None)
    note = (
        f"streetscape: street kinds {dict(sorted(Counter(kinds.values()).items()))}; "
        f"walks {c.get('walks_drawn_m', 0):.0f} m on {c.get('walks_drawn_edges', 0):.0f} edges "
        f"({c.get('walks_on_carriageway_m', 0):.0f} m on carriageways and "
        f"{c.get('walks_taken_by_sidewalks_m', 0):.0f} m in kerbed sidewalks left out, "
        f"{c.get('walk_pads', 0):.0f} pads); sidewalks {c.get('sidewalk_m', 0):.0f} m "
        f"({c.get('joined_m', 0):.0f} m from mapped sidewalks at the kerb), kerb stones "
        f"{c.get('kerb_only_m', 0):.0f} m; {c.get('stairs', 0):.0f} stairs with "
        f"{c.get('stairs_risers', 0):.0f} risers"
        + (f" (tallest {tall.id} {tall.rise_m:.1f} m, {tall.risers} risers)" if tall else "")
        + f"; door walks {c.get('door_walks', 0):.0f} ({c.get('door_walks_m', 0):.0f} m, "
        f"{c.get('door_walks_with_steps', 0):.0f} with steps, {c.get('door_walk_risers', 0):.0f} "
        f"risers), steps only {c.get('door_steps_only', 0):.0f}, long stairs at high doors "
        f"{c.get('door_long_stairs', 0):.0f} (high doors by outcome "
        f"{dict(sorted(Counter(h.how for h in scape.high_doors).items()))}), doors too high "
        f"{c.get('doors_too_high', 0):.0f}, no target {c.get('doors_without_target', 0):.0f}, "
        f"blocked {c.get('doors_blocked_by_building', 0):.0f}; paved rings "
        f"{c.get('paved_rings', 0):.0f}; {st.triangles} render + {st.collision_triangles} "
        f"collision triangles in {len(st.tiles)} tiles, by look {dict(looks)}; "
        f"{time.time() - t0:.1f} s"
    )
    return scape, note


STAIR_KEEP_MARGIN_M = 0.6
"""Own choice: trees, poles, furniture and parked vehicles keep this far off a stair,
landing or door walk beyond its own half width (a trunk's foot is about 0.5 m)."""


def keep_edges(scape: Any, margin: float = 0.0) -> tuple[Any, ...]:
    """Every stair, landing and door walk as a keep-out edge (props, forest stands):
    a mapped tree standing on one is dropped, the stair stays (docs/spikes/30). Its
    width is the walk's own: the props and stands add their carriageway margins (a
    tree 1.5 m, furniture 0.4 m) on top."""
    from saearth.generate import airfield as gair

    if scape is None:
        return ()
    out = []
    for k, (line, half) in enumerate(scape.keep_lines):
        pts = tuple((float(x), float(y)) for x, y in np.asarray(line)[:, :2])
        if len(pts) < 2:
            continue
        out.append(gair._keep_edge(f"stair:{k}", "stairs", pts, 2.0 * (half + margin)))
    return tuple(out)


def keep_obstacles(
    scape: Any, step_m: float = 2.0, margin: float = STAIR_KEEP_MARGIN_M
) -> list[tuple[float, float, float]]:
    """(x, y, radius) circles along every stair, landing and door walk (parked
    vehicles)."""
    if scape is None:
        return []
    out = []
    for line, half in scape.keep_lines:
        pts = np.asarray(line, dtype=np.float64)[:, :2]
        for a, b in itertools.pairwise(pts):
            n = max(int(np.hypot(*(b - a)) / step_m), 1)
            for i in range(n + 1):
                q = a + (b - a) * (i / n)
                out.append((float(q[0]), float(q[1]), half + margin))
    return out


SERVED = frozenset({"straight", "turned", "switchback"})


def shopfront_buildings(styles: Any) -> frozenset[str]:
    """Buildings whose street front is a shopfront (``front_kind`` ``shop``)."""
    if not styles:
        return frozenset()
    return frozenset(bid for bid, s in styles.items() if s.front_kind == "shop")


def refused_high_doors(scape: Any) -> frozenset[str]:
    """Buildings whose high door got no stair (no layout fits, or higher than the
    long-stair limit): the build moves those doors down their wall to the ground
    instead (docs/spikes/30)."""
    if scape is None:
        return frozenset()
    return frozenset(h.building for h in scape.high_doors if h.how not in SERVED)


def placed_objects(prop_plan: Any, stands: Any, parking_plan: Any) -> dict[str, Any]:
    """(x, y) of the placed trees, street furniture, stand trees and parked vehicles."""
    out: dict[str, Any] = {}
    if prop_plan is not None:
        veg = [(q.x, q.y) for q in prop_plan.placements if q.category in ("tree", "bush")]
        rest = [(q.x, q.y) for q in prop_plan.placements if q.category not in ("tree", "bush")]
        out["trees"] = np.array(veg, dtype=np.float64).reshape(-1, 2)
        out["furniture"] = np.array(rest, dtype=np.float64).reshape(-1, 2)
    if stands is not None:
        out["stand_trees"] = np.column_stack(
            [np.asarray(stands.x, dtype=np.float64), np.asarray(stands.y, dtype=np.float64)]
        )
    if parking_plan is not None:
        out["parked"] = np.array(
            [(g.x, g.y) for g in parking_plan.generators], dtype=np.float64
        ).reshape(-1, 2)
    return out


def measure_note(scape: Any, road_meshes: Any, objects: dict[str, Any], forecourts: Any) -> str:
    """The offline measure of stairs and walks (docs/spikes/30) as a build-log line:
    pieces on a carriageway, rails over a sidewalk, straight runs over the flight
    limit, placed objects on a stair or landing, and objects on a forecourt."""
    steepest = max((s.run_rise_m for s in scape.stairs if s.id.startswith("door:")), default=0.0)
    from saearth.generate.street_style import StreetStyle

    rep = gss.measure_crossings(
        scape.structures,
        road_meshes,
        scape.stairs,
        limit_m=StreetStyle().door_flight_rise_m,
        objects=objects,
        forecourts=forecourts,
    )
    on_court: dict[str, int] = {}
    for kind, pts in sorted(objects.items()):
        n = 0
        for f in forecourts:
            n += int(np.count_nonzero(f.contains(pts[:, 0], pts[:, 1])))
        on_court[kind] = n
    return (
        f"stair measure: on a carriageway {dict(rep.on_carriageway)} pieces "
        f"(at {[(k, round(x), round(y)) for k, x, y in rep.places[:12]]}); rails over a "
        f"sidewalk {rep.rails_on_sidewalk}; door stairs with a straight run over "
        f"{rep.limit_m:g} m {rep.flights_over_limit} (steepest run {steepest:.2f} m); "
        f"objects on stairs {dict(rep.on_stairs)} "
        f"(at {[(k, round(x), round(y)) for k, x, y in rep.stair_places[:12]]}); objects on "
        f"forecourts {on_court}"
    )
