"""Byte layout of San Andreas ``nodes<N>.dat`` path files: reader and writer.

This is our own codec for the layout the game's loader reads. It differs from
rwfury's in one place that matters: after the link lengths come 192 spare bytes
*before* the intersection flags, and 192 more after them. rwfury reads the flags
straight after the lengths, so its ``intersection_flags`` are shifted by 192 and the
last 192 real flags land in its ``trailing_data``. The writer here never clamps: a
value that does not fit its field raises ``PathFormatError``.

Layout (little endian), with N nodes, V navi nodes and L links:

    header      5 x u32: N, vehicle nodes, ped nodes, V, L
    nodes       N x 28 bytes (vehicle nodes first, then ped nodes)
    navi nodes  V x 14 bytes
    links       (L + 192) x 4 bytes: L used, 192 spare entries (area 0xFFFF, node 0)
    navi links  L x u16: navi node id (10 bits) | navi area (6 bits) << 10
    lengths     (L + 192) bytes: L used, 192 zero
    junctions   (L + 192) bytes: intersection flags, L used, 192 zero

See docs/research/path-nodes-format.md for every field and the measurements.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

HEADER = struct.Struct("<5I")
NODE = struct.Struct("<II3hhHHHBBI")
NAVI = struct.Struct("<2hHH2bI")
LINK = struct.Struct("<HH")

SPARE_LINKS = 192
SPARE_LINK_ENTRY = b"\xff\xff\x00\x00"
POSITION_SCALE = 8
DIRECTION_SCALE = 100
HEURISTIC_COST = 0x7FFE
AREA_COUNT = 64

# Node flags word.
LINK_COUNT_MASK = 0x0000000F
TRAFFIC_SHIFT = 4
TRAFFIC_MASK = 0x00000030
FLAG_ROADBLOCKS = 1 << 6
FLAG_BOATS = 1 << 7
FLAG_BIT8 = 1 << 8  # set exactly when traffic level >= 2 in every stock node
FLAG_BIT10 = 1 << 10
FLAG_NOT_HIGHWAY = 1 << 12
FLAG_HIGHWAY = 1 << 13
SPAWN_SHIFT = 16
SPAWN_MASK = 0x000F0000
FLAG_BIT20 = 1 << 20
FLAG_PARKING = 1 << 21
FLAG_BIT23 = 1 << 23

# Navi node flags word.
NAVI_WIDTH_MASK = 0xFF
NAVI_LEFT_SHIFT = 8
NAVI_RIGHT_SHIFT = 11
NAVI_LANE_MASK = 0x7
NAVI_LIGHT_DIRECTION = 1 << 14
NAVI_LIGHT_SHIFT = 16
NAVI_LIGHT_MASK = 0x3
NAVI_TRAIN_CROSSING = 1 << 18

# Intersection flags (one byte per link).
JUNCTION_ROAD_CROSS = 1 << 0
JUNCTION_PED_LIGHT = 1 << 1

# Hard limits that come from field widths.
MAX_NAVI_PER_AREA = 1 << 10
MAX_LINKS_PER_NODE = 15
MAX_U16 = 0xFFFF
MAX_FLOOD_FILL = 0xFF
MAX_LINK_LENGTH = 0xFF


class PathFormatError(ValueError):
    """A record does not fit the file format."""


@dataclass
class NodeRecord:
    """One 28-byte path node. Positions are raw file units (1/8 m)."""

    x: int
    y: int
    z: int
    link_base: int
    area: int
    node: int
    width: int
    flood_fill: int
    flags: int
    heuristic: int = HEURISTIC_COST
    mem_address: int = 0  # a runtime pointer in stock files; unused on load
    zero: int = 0

    @property
    def link_count(self) -> int:
        return self.flags & LINK_COUNT_MASK

    @property
    def traffic_level(self) -> int:
        return (self.flags & TRAFFIC_MASK) >> TRAFFIC_SHIFT

    @property
    def spawn_probability(self) -> int:
        return (self.flags & SPAWN_MASK) >> SPAWN_SHIFT


@dataclass
class NaviRecord:
    """One 14-byte navi node. ``area``/``node`` name the owner path node."""

    x: int
    y: int
    area: int
    node: int
    dx: int
    dy: int
    flags: int

    @property
    def width(self) -> int:
        return self.flags & NAVI_WIDTH_MASK

    @property
    def left_lanes(self) -> int:
        return (self.flags >> NAVI_LEFT_SHIFT) & NAVI_LANE_MASK

    @property
    def right_lanes(self) -> int:
        return (self.flags >> NAVI_RIGHT_SHIFT) & NAVI_LANE_MASK

    @property
    def light_behaviour(self) -> int:
        return (self.flags >> NAVI_LIGHT_SHIFT) & NAVI_LIGHT_MASK

    @property
    def light_toward_owner(self) -> bool:
        return bool(self.flags & NAVI_LIGHT_DIRECTION)


@dataclass
class AreaFile:
    """The tables of one ``nodes<area>.dat``."""

    area: int
    vehicle_count: int = 0
    nodes: list[NodeRecord] = field(default_factory=list)
    navi: list[NaviRecord] = field(default_factory=list)
    links: list[tuple[int, int]] = field(default_factory=list)
    navi_links: list[int] = field(default_factory=list)  # packed u16
    lengths: list[int] = field(default_factory=list)
    junctions: list[int] = field(default_factory=list)

    @property
    def ped_count(self) -> int:
        return len(self.nodes) - self.vehicle_count

    def is_vehicle(self, node: int) -> bool:
        return node < self.vehicle_count

    def link_range(self, node: int) -> range:
        rec = self.nodes[node]
        return range(rec.link_base, rec.link_base + rec.link_count)


def pack_navi_link(area: int, navi: int) -> int:
    if not 0 <= area < AREA_COUNT or not 0 <= navi < MAX_NAVI_PER_AREA:
        raise PathFormatError(f"navi link ({area}, {navi}) does not fit 6 + 10 bits")
    return (area << 10) | navi


def unpack_navi_link(value: int) -> tuple[int, int]:
    return value >> 10, value & (MAX_NAVI_PER_AREA - 1)


def file_size(nodes: int, navi: int, links: int) -> int:
    """Exact byte length of a file with these counts."""
    return HEADER.size + NODE.size * nodes + NAVI.size * navi + 8 * links + 6 * SPARE_LINKS


def read_area(data: bytes, area: int) -> AreaFile:
    """Parse one file. Bytes beyond the computed length (IMG sector padding) are ignored."""
    if len(data) < HEADER.size:
        raise PathFormatError("path file is shorter than its header")
    total, vehicles, peds, navi_count, link_count = HEADER.unpack_from(data, 0)
    if total != vehicles + peds:
        raise PathFormatError(f"header node count {total} != {vehicles} + {peds}")
    size = file_size(total, navi_count, link_count)
    if len(data) < size:
        raise PathFormatError(f"path file has {len(data)} bytes, its header needs {size}")
    out = AreaFile(area=area, vehicle_count=vehicles)
    off = HEADER.size
    for _ in range(total):
        mem, zero, x, y, z, heur, base, ar, nid, width, flood, flags = NODE.unpack_from(data, off)
        out.nodes.append(NodeRecord(x, y, z, base, ar, nid, width, flood, flags, heur, mem, zero))
        off += NODE.size
    for _ in range(navi_count):
        x, y, ar, nid, dx, dy, flags = NAVI.unpack_from(data, off)
        out.navi.append(NaviRecord(x, y, ar, nid, dx, dy, flags))
        off += NAVI.size
    for _ in range(link_count):
        out.links.append(LINK.unpack_from(data, off))
        off += LINK.size
    off += LINK.size * SPARE_LINKS
    out.navi_links = list(struct.unpack_from(f"<{link_count}H", data, off))
    off += 2 * link_count
    out.lengths = list(data[off : off + link_count])
    off += link_count + SPARE_LINKS
    out.junctions = list(data[off : off + link_count])
    return out


def spare_blocks_are_stock(data: bytes) -> bool:
    """True if the spare link entries and both 192-byte tails hold the stock filler."""
    _, _, _, navi_count, link_count = HEADER.unpack_from(data, 0)
    total = HEADER.unpack_from(data, 0)[0]
    off = HEADER.size + NODE.size * total + NAVI.size * navi_count + LINK.size * link_count
    if data[off : off + LINK.size * SPARE_LINKS] != SPARE_LINK_ENTRY * SPARE_LINKS:
        return False
    off += LINK.size * SPARE_LINKS + 3 * link_count
    if any(data[off : off + SPARE_LINKS]):
        return False
    off += SPARE_LINKS + link_count
    return not any(data[off : off + SPARE_LINKS])


def write_area(area: AreaFile) -> bytes:
    """Serialise one file. Raises ``PathFormatError`` on any value that does not fit."""
    links = len(area.links)
    if not (len(area.navi_links) == len(area.lengths) == len(area.junctions) == links):
        raise PathFormatError(f"area {area.area}: per-link tables differ in length")
    if not 0 <= area.vehicle_count <= len(area.nodes):
        raise PathFormatError(f"area {area.area}: vehicle count out of range")
    if len(area.nodes) > MAX_U16 or links > MAX_U16:
        raise PathFormatError(f"area {area.area}: more than {MAX_U16} nodes or links")
    if len(area.navi) > MAX_NAVI_PER_AREA:
        raise PathFormatError(f"area {area.area}: more than {MAX_NAVI_PER_AREA} navi nodes")
    out = bytearray()
    out += HEADER.pack(len(area.nodes), area.vehicle_count, area.ped_count, len(area.navi), links)
    try:
        for n in area.nodes:
            out += NODE.pack(
                n.mem_address, n.zero, n.x, n.y, n.z, n.heuristic, n.link_base,
                n.area, n.node, n.width, n.flood_fill, n.flags,
            )  # fmt: skip
        for v in area.navi:
            out += NAVI.pack(v.x, v.y, v.area, v.node, v.dx, v.dy, v.flags)
        for link_area, link_node in area.links:
            out += LINK.pack(link_area, link_node)
        out += SPARE_LINK_ENTRY * SPARE_LINKS
        out += struct.pack(f"<{links}H", *area.navi_links)
        out += bytes(area.lengths) + bytes(SPARE_LINKS)
        out += bytes(area.junctions) + bytes(SPARE_LINKS)
    except (struct.error, ValueError) as exc:
        raise PathFormatError(f"area {area.area}: {exc}") from exc
    return bytes(out)
