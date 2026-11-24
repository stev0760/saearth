"""Invariant checker for a set of path area files (stock or generated).

``check_areas(areas)`` tests what all 64 stock files obey. ``strict=True`` adds the
rules our compiler guarantees but a few stock records break (each listed with its
stock count in docs/research/path-nodes-format.md). Returns a list of problems; an
empty list means the files pass.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from saearth.generate import _pathformat as fmt
from saearth.generate._pathformat import AreaFile
from saearth.model.coords import path_cell_index

Key = tuple[int, int]
_BOUNDARY_SLACK = 0.25  # metres: stock puts nodes lying on a cell line in either cell
_MAX_PROBLEMS = 50


def check_areas(areas: Mapping[int, AreaFile], strict: bool = False) -> list[str]:
    problems: list[str] = []

    def bad(msg: str) -> None:
        if len(problems) < _MAX_PROBLEMS:
            problems.append(msg)

    def node(k: Key) -> fmt.NodeRecord | None:
        area = areas.get(k[0])
        if area is None or not 0 <= k[1] < len(area.nodes):
            return None
        return area.nodes[k[1]]

    for a_id in sorted(areas):
        area = areas[a_id]
        if area.area != a_id:
            bad(f"area {a_id}: table says area {area.area}")
        if len(area.navi) > fmt.MAX_NAVI_PER_AREA:
            bad(f"area {a_id}: {len(area.navi)} navi nodes")
        expect = 0
        for nid, rec in enumerate(area.nodes):
            where = f"area {a_id} node {nid}"
            if (rec.area, rec.node) != (a_id, nid):
                bad(f"{where}: id fields say ({rec.area}, {rec.node})")
            if rec.link_base != expect:
                bad(f"{where}: link base {rec.link_base}, expected {expect}")
            expect += rec.link_count
            if rec.link_count == 0:
                bad(f"{where}: no links")
            if rec.heuristic != fmt.HEURISTIC_COST or rec.zero != 0:
                bad(f"{where}: heuristic or zero field changed")
            if bool(rec.flags & fmt.FLAG_BIT8) != (rec.traffic_level >= 2):
                bad(f"{where}: bit 8 does not follow traffic level >= 2")
            hw = (bool(rec.flags & fmt.FLAG_HIGHWAY), bool(rec.flags & fmt.FLAG_NOT_HIGHWAY))
            if area.is_vehicle(nid):
                if hw == (True, True) or (strict and hw == (False, False)):
                    bad(f"{where}: highway bits {hw}")
            elif any(hw):
                bad(f"{where}: ped node with highway bits")
            if rec.flood_fill == 0:
                bad(f"{where}: flood fill 0")
            x, y = rec.x / 8, rec.y / 8
            if not _in_cell(a_id, x, y, 0.0 if strict else _BOUNDARY_SLACK):
                bad(f"{where}: position ({x}, {y}) is outside its cell")
            targets = [area.links[j] for j in area.link_range(nid)]
            if strict and len(set(targets)) != len(targets):
                bad(f"{where}: duplicate links")
            for j in area.link_range(nid):
                _check_link(areas, a_id, nid, j, node, bad, strict)
        if expect != len(area.links):
            bad(f"area {a_id}: links used {expect}, table holds {len(area.links)}")
    refs = _navi_refs(areas)
    for a_id in sorted(areas):
        _check_navi(areas, a_id, refs.get(a_id, {}), bad, strict)
    _check_flood_fill(areas, bad)
    return problems


def _in_cell(cell: int, x: float, y: float, slack: float) -> bool:
    for dx in (0.0, -slack, slack):
        for dy in (0.0, -slack, slack):
            px = min(max(x + dx, -3000.0), 3000.0)
            py = min(max(y + dy, -3000.0), 3000.0)
            if path_cell_index(px, py) == cell:
                return True
    return False


def _check_link(areas, a_id, nid, j, node, bad, strict) -> None:  # type: ignore[no-untyped-def]
    area = areas[a_id]
    me = (a_id, nid)
    rec = area.nodes[nid]
    other = area.links[j]
    where = f"area {a_id} node {nid} link {j}"
    orec = node(other)
    if orec is None:
        bad(f"{where}: target {other} does not exist")
        return
    if other == me:
        bad(f"{where}: links to itself")
    oarea = areas[other[0]]
    if oarea.is_vehicle(other[1]) != area.is_vehicle(nid):
        bad(f"{where}: links a vehicle node with a ped node")
    back = [oarea.links[q] for q in oarea.link_range(other[1])]
    if me not in back:
        bad(f"{where}: link is not symmetric")
    d = math.dist((rec.x, rec.y, rec.z), (orec.x, orec.y, orec.z)) / 8
    want = max(1, math.floor(d))
    got = area.lengths[j]
    if got != want and (strict or got != want - 1):
        bad(f"{where}: length {got}, distance {d:.3f}")
    flag = area.junctions[j]
    if flag not in (0, fmt.JUNCTION_ROAD_CROSS, fmt.JUNCTION_ROAD_CROSS | fmt.JUNCTION_PED_LIGHT):
        bad(f"{where}: intersection flags {flag}")
    if flag and area.is_vehicle(nid):
        bad(f"{where}: intersection flags on a vehicle link")
    if me in back:
        q = oarea.link_range(other[1])[back.index(me)]
        if oarea.junctions[q] != flag:
            bad(f"{where}: intersection flags differ between the two directions")
        if oarea.navi_links[q] != area.navi_links[j]:
            bad(f"{where}: the two directions name different navi nodes")
    if not area.is_vehicle(nid):
        if area.navi_links[j] != 0:
            bad(f"{where}: ped link with a navi link")
        return
    narea, nnavi = fmt.unpack_navi_link(area.navi_links[j])
    if narea not in areas or nnavi >= len(areas[narea].navi):
        bad(f"{where}: navi ({narea}, {nnavi}) does not exist")
        return
    navi = areas[narea].navi[nnavi]
    owner = (navi.area, navi.node)
    if owner not in (me, other):
        if strict:  # two stock navi nodes are shared by two edges each
            bad(f"{where}: navi owner {owner} is not an end of the link")
        return
    far = other if owner == me else me
    if owner > far:
        bad(f"{where}: navi owner is the higher end")
    o, f = node(owner), node(far)
    assert o is not None and f is not None
    vx, vy = o.x - f.x, o.y - f.y
    length = math.hypot(vx, vy)
    if length:
        tx, ty = int(vx * 100 / length), int(vy * 100 / length)
        if abs(tx - navi.dx) > 1 or abs(ty - navi.dy) > 1:
            bad(f"{where}: navi direction ({navi.dx}, {navi.dy}), expected ({tx}, {ty})")
    if strict:
        if abs(2 * navi.x - o.x - f.x) > 2 or abs(2 * navi.y - o.y - f.y) > 2:
            bad(f"{where}: navi is not at the link midpoint")
        if navi.width != min(o.width, f.width):
            bad(f"{where}: navi width {navi.width}, ends {o.width} {f.width}")
        if navi.left_lanes + navi.right_lanes == 0:
            bad(f"{where}: navi with no lanes")


def _navi_refs(areas: Mapping[int, AreaFile]) -> dict[int, dict[int, list[tuple[Key, int]]]]:
    refs: dict[int, dict[int, list[tuple[Key, int]]]] = {}
    for b_id in sorted(areas):
        b = areas[b_id]
        for nid in range(b.vehicle_count):
            for slot, j in enumerate(b.link_range(nid)):
                narea, nnavi = fmt.unpack_navi_link(b.navi_links[j])
                refs.setdefault(narea, {}).setdefault(nnavi, []).append(((b_id, nid), slot))
    return refs


def _check_navi(areas, a_id, refs, bad, strict) -> None:  # type: ignore[no-untyped-def]
    area = areas[a_id]
    order = []
    for q, navi in enumerate(area.navi):
        where = f"area {a_id} navi {q}"
        users = refs.get(q, [])
        if not users:
            bad(f"{where}: no link uses it")
            continue
        if strict and len(users) != 2:
            bad(f"{where}: used by {len(users)} links, expected 2")
        if not _in_cell(a_id, navi.x / 8, navi.y / 8, 0.0 if strict else _BOUNDARY_SLACK):
            bad(f"{where}: position is outside its cell")
        if navi.flags & ~0x7FFFF or navi.flags & (1 << 15):
            bad(f"{where}: unknown flag bits {navi.flags:#x}")
        # traffic lights: stock uses phases 1 and 2 only, and the direction bit only
        # on lit navi nodes (1689 lit, 1213 of them with the bit)
        if navi.light_behaviour == 3:
            bad(f"{where}: traffic light phase 3")
        if navi.light_toward_owner and not navi.light_behaviour:
            bad(f"{where}: traffic light direction bit without a light")
        if strict and navi.flags & fmt.NAVI_TRAIN_CROSSING:
            bad(f"{where}: train crossing bit (never in stock)")
        owner = (navi.area, navi.node)
        slots = [s for k, s in users if k == owner]
        order.append((owner, min(slots) if slots else -1))
    if order != sorted(order):
        bad(f"area {a_id}: navi nodes are not ordered by (owner, owner link slot)")


def _check_flood_fill(areas: Mapping[int, AreaFile], bad) -> None:  # type: ignore[no-untyped-def]
    """Flood fill = connected component, numbered 1.. per kind by first (area, node)."""
    seen: dict[Key, int] = {}
    counters = {True: 0, False: 0}
    for a_id in sorted(areas):
        area = areas[a_id]
        for nid in range(len(area.nodes)):
            if (a_id, nid) in seen:
                continue
            kind = area.is_vehicle(nid)
            counters[kind] += 1
            want = counters[kind]
            stack = [(a_id, nid)]
            seen[(a_id, nid)] = want
            while stack:
                k = stack.pop()
                rec = areas[k[0]].nodes[k[1]]
                if rec.flood_fill != want:
                    bad(f"area {k[0]} node {k[1]}: flood fill {rec.flood_fill}, expected {want}")
                for j in areas[k[0]].link_range(k[1]):
                    t = areas[k[0]].links[j]
                    if t not in seen and t[0] in areas and t[1] < len(areas[t[0]].nodes):
                        seen[t] = want
                        stack.append(t)
