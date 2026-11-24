"""How the stock map places each model: counts, LOD links, tilt and height range.

Sources:

- the text IPL files listed in gta.dat (``inst`` sections only), and
- the binary placement files inside the IMG archives (``bnry``): the streamed
  ``<base>_stream<N>.ipl`` files that belong to the text file ``<base>.ipl``, and a
  few scripted files with no parent text file.

Binary layout (gtamods.com/wiki/IPL, binary section): ``bnry``, then i32 counts
(instances, three unused, parked cars, one unused) and i32 offsets; the instance block
offset is at byte 28. Each instance is 40 bytes: f32 x, y, z, f32 qx, qy, qz, qw,
i32 model id, i32 interior, i32 lod.

LOD links: in a text file ``lod`` is an index into that file's own ``inst`` list. In a
stream file it is an index into the ``inst`` list of its parent text file (that is
where the stock LOD instances live). The build checks this assumption against the
data and reports how many links resolve to a model whose name starts with ``LOD``.
"""

from __future__ import annotations

import math
import struct
from collections import Counter
from dataclasses import dataclass, field

from saearth.writers._text import clean_lines, tokens

BINARY_MAGIC = b"bnry"
TILT_DEGREES = 2.0  # a placement tilted more than this counts as off upright


@dataclass(frozen=True, slots=True)
class Inst:
    model_id: int
    interior: int
    x: float
    y: float
    z: float
    qx: float
    qy: float
    qz: float
    qw: float
    lod: int


def parse_text_insts(text: str) -> tuple[list[Inst], int]:
    """``inst`` lines of a text IPL, leniently: (instances, skipped lines)."""
    out: list[Inst] = []
    skipped = 0
    section: str | None = None
    for _number, line in clean_lines(text):
        toks = tokens(line)
        if section is None:
            section = toks[0].lower()
            continue
        if toks[0].lower() == "end":
            section = None
            continue
        if section != "inst":
            continue
        if len(toks) < 10:
            skipped += 1
            continue
        try:
            x, y, z, qx, qy, qz, qw = (float(t) for t in toks[3:10])
            lod = int(float(toks[10])) if len(toks) >= 11 else -1
            out.append(Inst(int(toks[0]), int(float(toks[2])), x, y, z, qx, qy, qz, qw, lod))
        except ValueError:
            skipped += 1
    return out, skipped


def parse_binary_insts(buf: bytes) -> list[Inst]:
    if bytes(buf[:4]) != BINARY_MAGIC or len(buf) < 76:
        raise ValueError("not a binary IPL")
    (count,) = struct.unpack_from("<i", buf, 4)
    (offset,) = struct.unpack_from("<i", buf, 28)
    if count < 0 or offset < 0 or offset + 40 * count > len(buf):
        raise ValueError("binary IPL instance block runs past the end")
    out = []
    for i in range(count):
        x, y, z, qx, qy, qz, qw, model, interior, lod = struct.unpack_from(
            "<7f3i", buf, offset + 40 * i
        )
        out.append(Inst(model, interior, x, y, z, qx, qy, qz, qw, lod))
    return out


def tilt_degrees(inst: Inst) -> float:
    """Angle between the placed model's +Z and world +Z."""
    norm = inst.qx**2 + inst.qy**2 + inst.qz**2 + inst.qw**2
    if norm <= 0:
        return 0.0
    cos = 1.0 - 2.0 * (inst.qx**2 + inst.qy**2) / norm
    return math.degrees(math.acos(max(-1.0, min(1.0, cos))))


@dataclass(slots=True)
class PlacementStats:
    count: int = 0
    interior_count: int = 0  # placed with an interior id other than 0 (or 13)
    tilted: int = 0
    tilt_max: float = 0.0
    z_min: float = math.inf
    z_max: float = -math.inf
    files: set[str] = field(default_factory=set)
    lod_partners: Counter[int] = field(default_factory=Counter)  # this -> its LOD
    lod_children: Counter[int] = field(default_factory=Counter)  # who uses this as LOD
    lod_unresolved: int = 0
    #: exterior placements by stock city (see ``city_at``)
    cities: Counter[str] = field(default_factory=Counter)


def city_at(x: float, y: float) -> str:
    """Which stock city a world position falls in, by rough rectangles around the
    three cities (Los Santos south-east, San Fierro west, Las Venturas north-east);
    everything else is country. Only used to say where a generic model is used."""
    if x >= 44.0 and y <= -768.0:
        return "la"
    if x <= -1213.0 and -1115.0 <= y <= 1659.0:
        return "sf"
    if x >= 869.0 and y >= 596.0:
        return "vegas"
    return "country"


@dataclass(slots=True)
class PlacementSummary:
    stats: dict[int, PlacementStats] = field(default_factory=dict)
    instances: int = 0
    lod_links: int = 0
    lod_links_unresolved: int = 0
    #: of the resolved stream links, how many point at a model whose name starts "LOD"
    stream_links_checked: int = 0
    stream_links_lod_named: int = 0
    skipped_lines: int = 0
    files: list[str] = field(default_factory=list)

    def get(self, model_id: int) -> PlacementStats:
        stats = self.stats.get(model_id)
        if stats is None:
            stats = self.stats[model_id] = PlacementStats()
        return stats


def add_file(
    summary: PlacementSummary,
    label: str,
    insts: list[Inst],
    lod_targets: list[Inst] | None,
    names: dict[int, str],
    is_stream: bool,
) -> None:
    """Fold one file's instances into ``summary``. ``lod_targets`` is the inst list
    that this file's lod indices point into (the file itself, or its parent text file;
    None when it has no parent)."""
    summary.files.append(label)
    for inst in insts:
        summary.instances += 1
        stats = summary.get(inst.model_id)
        stats.count += 1
        stats.files.add(label)
        if (inst.interior & 0xFF) not in (0, 13):
            stats.interior_count += 1
        else:
            stats.cities[city_at(inst.x, inst.y)] += 1
        tilt = tilt_degrees(inst)
        if tilt > TILT_DEGREES:
            stats.tilted += 1
        stats.tilt_max = max(stats.tilt_max, tilt)
        stats.z_min = min(stats.z_min, inst.z)
        stats.z_max = max(stats.z_max, inst.z)
        if inst.lod < 0:
            continue
        summary.lod_links += 1
        if lod_targets is None or inst.lod >= len(lod_targets):
            stats.lod_unresolved += 1
            summary.lod_links_unresolved += 1
            continue
        target = lod_targets[inst.lod].model_id
        stats.lod_partners[target] += 1
        summary.get(target).lod_children[inst.model_id] += 1
        if is_stream:
            summary.stream_links_checked += 1
            if names.get(target, "").lower().startswith("lod"):
                summary.stream_links_lod_named += 1
