"""Field-by-field comparison of two sets of path area files (stock vs regenerated).

Node ids differ between the sets, so everything is matched on the quantised 3-D
position of the path nodes (unique per kind in all stock files). Each metric is a
pair (matching, total) counted over the first set.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field

from saearth.generate import _pathformat as fmt
from saearth.generate._pathformat import AreaFile, NaviRecord

Key = tuple[int, int]
PosKey = tuple[bool, int, int, int]


@dataclass
class Comparison:
    metrics: dict[str, tuple[int, int]] = field(default_factory=dict)
    flag_bits: dict[int, int] = field(default_factory=dict)  # bit -> nodes differing

    def add(self, name: str, ok: bool) -> None:
        m, t = self.metrics.get(name, (0, 0))
        self.metrics[name] = (m + int(ok), t + 1)

    def ratio(self, name: str) -> float:
        m, t = self.metrics.get(name, (0, 0))
        return m / t if t else 1.0

    def table(self) -> str:
        rows = [f"{name:<34} {m:>7} / {t:<7} {100 * m / t if t else 100:7.2f}%"
                for name, (m, t) in self.metrics.items()]  # fmt: skip
        bits = ", ".join(f"bit {b}: {n}" for b, n in sorted(self.flag_bits.items()))
        return "\n".join([*rows, f"node flag bits differing: {bits or 'none'}"])


class _Index:
    def __init__(self, areas: Mapping[int, AreaFile]):
        self.areas = areas
        self.by_pos: dict[PosKey, Key] = {}
        for a_id in sorted(areas):
            for nid, r in enumerate(areas[a_id].nodes):
                self.by_pos[(areas[a_id].is_vehicle(nid), r.x, r.y, r.z)] = (a_id, nid)

    def pos(self, k: Key) -> PosKey:
        a = self.areas[k[0]]
        r = a.nodes[k[1]]
        return (a.is_vehicle(k[1]), r.x, r.y, r.z)

    def links(self, k: Key) -> dict[PosKey, int]:
        """Target position -> link index (first occurrence)."""
        a = self.areas[k[0]]
        out: dict[PosKey, int] = {}
        for j in a.link_range(k[1]):
            out.setdefault(self.pos(a.links[j]), j)
        return out

    def navi(self, k: Key, j: int) -> NaviRecord:
        narea, nnavi = fmt.unpack_navi_link(self.areas[k[0]].navi_links[j])
        return self.areas[narea].navi[nnavi]


def _navi_view(ix: _Index, k: Key, j: int, far: PosKey) -> tuple[object, ...]:
    """Navi fields expressed against link end positions instead of ids."""
    navi = ix.navi(k, j)
    owner_pos = ix.pos((navi.area, navi.node))
    me = ix.pos(k)
    owner_is_me = owner_pos == me
    toward_me = navi.left_lanes if owner_is_me else navi.right_lanes
    toward_far = navi.right_lanes if owner_is_me else navi.left_lanes
    sign = 1 if owner_is_me else -1
    light_at = None
    if navi.light_behaviour:
        light_at = me if navi.light_toward_owner == owner_is_me else far
    return (toward_me, toward_far, navi.width, navi.light_behaviour, light_at,
            (sign * navi.dx, sign * navi.dy), (navi.x, navi.y), owner_is_me)  # fmt: skip


def _pair(value: object) -> tuple[int, int]:
    assert isinstance(value, tuple)
    return value[0], value[1]


def compare_areas(stock: Mapping[int, AreaFile], ours: Mapping[int, AreaFile]) -> Comparison:
    c = Comparison()
    for a_id in sorted(stock):
        s, o = stock[a_id], ours[a_id]
        c.add("file: vehicle node count", s.vehicle_count == o.vehicle_count)
        c.add("file: ped node count", s.ped_count == o.ped_count)
        c.add("file: navi node count", len(s.navi) == len(o.navi))
        c.add("file: link count", len(s.links) == len(o.links))
    si, oi = _Index(stock), _Index(ours)
    s_ff: dict[int, set[int]] = {}
    o_ff: dict[int, set[int]] = {}
    for pk, sk in sorted(si.by_pos.items()):
        kind = "vehicle" if pk[0] else "ped"
        ok_ = oi.by_pos.get(pk)
        c.add(f"{kind} nodes present", ok_ is not None)
        if ok_ is None:
            continue
        sr = stock[sk[0]].nodes[sk[1]]
        orr = ours[ok_[0]].nodes[ok_[1]]
        c.add(f"{kind} nodes in same area", sk[0] == ok_[0])
        c.add(f"{kind} node flags", sr.flags == orr.flags)
        diff = sr.flags ^ orr.flags
        for b in range(32):
            if diff >> b & 1:
                c.flag_bits[b] = c.flag_bits.get(b, 0) + 1
        c.add(f"{kind} node width", sr.width == orr.width)
        s_ff.setdefault(sr.flood_fill * 2 + pk[0], set()).add(orr.flood_fill * 2 + pk[0])
        o_ff.setdefault(orr.flood_fill * 2 + pk[0], set()).add(sr.flood_fill * 2 + pk[0])
        c.add(f"{kind} flood-fill id", sr.flood_fill == orr.flood_fill)
        s_links, o_links = si.links(sk), oi.links(ok_)
        for far, j in sorted(s_links.items()):
            c.add(f"{kind} links present", far in o_links)
            if far not in o_links:
                continue
            q = o_links[far]
            c.add(f"{kind} link length", stock[sk[0]].lengths[j] == ours[ok_[0]].lengths[q])
            c.add(
                f"{kind} intersection flags", stock[sk[0]].junctions[j] == ours[ok_[0]].junctions[q]
            )
            if not pk[0] or pk >= far:
                continue  # navi compared once per undirected vehicle link
            sv, ov = _navi_view(si, sk, j, far), _navi_view(oi, ok_, q, far)
            c.add("navi lanes (both directions)", sv[:2] == ov[:2])
            c.add("navi width", sv[2] == ov[2])
            c.add("navi traffic light behaviour", sv[3] == ov[3])
            c.add("navi traffic light end", sv[4] == ov[4])
            c.add("navi owner same end", sv[7] == ov[7])
            (sdx, sdy), (odx, ody) = _pair(sv[5]), _pair(ov[5])
            dx = abs(sdx - odx) <= 1 and abs(sdy - ody) <= 1
            c.add("navi direction (+-1)", dx)
            sx, sy = _pair(sv[6])
            ox, oy = _pair(ov[6])
            c.add("navi position (+-0.125 m)", abs(sx - ox) <= 1 and abs(sy - oy) <= 1)
            c.add("navi position (+-1 m)", math.hypot(sx - ox, sy - oy) <= 8)
        c.add(f"{kind} link count per node", len(s_links) == len(o_links))
    # flood-fill partition: a bijection between component labels
    s_ok = sum(1 for v in s_ff.values() if len(v) == 1)
    o_ok = sum(1 for v in o_ff.values() if len(v) == 1)
    c.metrics["flood-fill components (stock -> ours 1:1)"] = (s_ok, len(s_ff))
    c.metrics["flood-fill components (ours -> stock 1:1)"] = (o_ok, len(o_ff))
    return c
