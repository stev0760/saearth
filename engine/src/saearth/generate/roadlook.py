"""Road looks: which texture each road surface triangle gets, and the road textures.

Stock road textures are made for the stock roads' widths: most carry one lane with a
line on one texture edge, at fixed positions. Our roads come in any width and lane
count, so instead of mapping widths onto them, the build composes its own road
textures at build time from a plain stock tarmac (taken from the user's install, never
stored in the repository) with the markings drawn on (``compose_road``). The road mesh
already runs ``u`` from 0 on the left edge to 1 on the right and ``v`` along the road
in road widths (``_roadmesh.UV_PER_WIDTH``), so a composed texture covers one road
width by one road width and lines land where they belong for any width.

- ``road_look(edge)`` names the look of a carriageway: class group plus lane layout,
  for example ``main_b1f1`` (one lane each way) or ``motorway_b0f2`` (one-way, two).
- ``JUNCTION_SUFFIX`` looks (``main_plain``) are the same tarmac without markings: the
  junction fills have planar UVs and get no markings (junction markings are not done).
- ``MARKINGS`` is the one regional table: line colours, double centre lines, dash
  lengths and which classes are marked: ``us`` (yellow centre lines, as in the
  Americas) and ``white`` (every line white). A map's locale names one; on a left-hand
  map the lines are mirrored across the road.

Pure array work on RGBA images; tests use synthetic images.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.model.roadgraph import RoadEdge

U8 = NDArray[np.uint8]

UNPAVED_SURFACES = frozenset(
    {
        "unpaved",
        "gravel",
        "fine_gravel",
        "dirt",
        "earth",
        "ground",
        "grass",
        "mud",
        "sand",
        "compacted",
    }
)
GRAVEL_SURFACES = frozenset({"gravel", "fine_gravel", "compacted"})

GROUP_OF: Mapping[str, str] = {
    "motorway": "motorway",
    "motorway_link": "motorway",
    "trunk": "motorway",
    "trunk_link": "motorway",
    "primary": "main",
    "primary_link": "main",
    "secondary": "main",
    "secondary_link": "main",
    "tertiary": "main",
    "tertiary_link": "main",
    "unclassified": "minor",
    "residential": "minor",
    "living_street": "minor",
    "road": "minor",
    "busway": "minor",
    "service": "service",
    "track": "track",
}
BASE_OF_GROUP: Mapping[str, str] = {
    "motorway": "tarmac_motorway",
    "main": "tarmac_main",
    "minor": "tarmac_minor",
    "service": "tarmac_service",
}
"""Stock base look (``data/textures/stock-looks.txt``) of each paved group."""
JUNCTION_SUFFIX = "_plain"
SKIRT_LOOK = "deck_side"
"""Retaining faces and bridge deck sides and undersides."""
VERGE_LOOK = "verge"
"""Verges sloping from a raised road edge down to the ground (level sections)."""
VERGE_BASE_LOOK = "bank"
"""The stock ground look a verge is drawn with."""
MAX_LANES_DRAWN = 4
"""Lane counts per direction above this draw as this many (fewer textures)."""


def is_unpaved(edge: RoadEdge) -> bool:
    surface = edge.surface or ""
    return surface in UNPAVED_SURFACES or (edge.highway == "track" and not surface)


def group_of(edge: RoadEdge) -> str:
    return GROUP_OF.get(edge.highway, "minor")


def road_look(edge: RoadEdge) -> str:
    """The look of a carriageway (see the module notes)."""
    if is_unpaved(edge) or group_of(edge) == "track":
        return "track_gravel" if (edge.surface or "") in GRAVEL_SURFACES else "track_dirt"
    group = group_of(edge)
    back = min(edge.lanes_backward, MAX_LANES_DRAWN)
    fwd = min(edge.lanes_forward, MAX_LANES_DRAWN)
    if edge.oneway:
        back = 0
    return f"{group}_b{back}f{max(fwd, 1)}"


def junction_look(edge: RoadEdge) -> str:
    """The plain look of a junction fill whose busiest branch is ``edge``."""
    look = road_look(edge)
    if look.startswith("track"):
        return look
    return group_of(edge) + JUNCTION_SUFFIX


def base_look(look: str) -> str:
    """The stock base texture look of a road look."""
    if look.startswith("track") or look == SKIRT_LOOK:
        return look
    if look == VERGE_LOOK:
        return VERGE_BASE_LOOK
    return BASE_OF_GROUP[look.split("_", 1)[0]]


@dataclass(frozen=True)
class Marking:
    """Regional road markings."""

    centre_rgb: tuple[int, int, int]
    centre_double: bool
    edge_rgb: tuple[int, int, int]
    left_edge_oneway_rgb: tuple[int, int, int]
    """Left edge line of a one-way carriageway (yellow in the US on divided roads)."""
    lane_rgb: tuple[int, int, int]
    line_m: float
    double_gap_m: float
    dash_on: float
    """Share of a repeat (one road width) a lane dash covers."""
    marked_groups: frozenset[str]
    edge_lines_groups: frozenset[str]
    lane_m: float = 3.5


YELLOW = (214, 170, 46)
WHITE = (222, 222, 216)
MARKINGS: Mapping[str, Marking] = {
    "us": Marking(
        centre_rgb=YELLOW,
        centre_double=True,
        edge_rgb=WHITE,
        left_edge_oneway_rgb=YELLOW,
        lane_rgb=WHITE,
        line_m=0.13,
        double_gap_m=0.12,
        dash_on=0.3,
        marked_groups=frozenset({"motorway", "main"}),
        edge_lines_groups=frozenset({"motorway", "main"}),
    ),
    # Europe, the British Isles and most of the world outside the Americas: every line
    # white, a single dashed centre line.
    "white": Marking(
        centre_rgb=WHITE,
        centre_double=False,
        edge_rgb=WHITE,
        left_edge_oneway_rgb=WHITE,
        lane_rgb=WHITE,
        line_m=0.12,
        double_gap_m=0.12,
        dash_on=0.3,
        marked_groups=frozenset({"motorway", "main"}),
        edge_lines_groups=frozenset({"motorway", "main"}),
    ),
}
"""The one table of regional differences in road markings (a locale names one,
``data/locales/locales.txt``)."""
DEFAULT_MARKINGS = "us"


@dataclass(frozen=True)
class Line:
    u: float
    """Centre across the road, 0 left edge, 1 right edge."""
    width_u: float
    rgb: tuple[int, int, int]
    dashed: bool = False


def parse_look(look: str) -> tuple[str, int, int]:
    """(group, lanes backward, lanes forward) of a lane look like ``main_b1f1``."""
    group, lanes = look.split("_", 1)
    b, f = lanes[1:].split("f")
    return group, int(b), int(f)


def look_lines(
    look: str, width_m: float, region: str = DEFAULT_MARKINGS, *, right_hand: bool = True
) -> list[Line]:
    """The markings of a lane look on a road ``width_m`` wide. ``right_hand``: the
    driving side; on the left the lines are mirrored across the road (the forward lanes
    are on the left of the centre line, the median edge of a one-way carriageway on its
    right)."""
    lines = _right_hand_lines(look, width_m, region)
    if right_hand:
        return lines
    return [Line(1.0 - ln.u, ln.width_u, ln.rgb, ln.dashed) for ln in lines]


def _right_hand_lines(look: str, width_m: float, region: str) -> list[Line]:
    if look.endswith(JUNCTION_SUFFIX) or look.startswith("track"):
        return []
    group, back, fwd = parse_look(look)
    style = MARKINGS[region]
    if group not in style.marked_groups:
        return []
    w = max(width_m, 1.0)
    lw = style.line_m / w
    lines: list[Line] = []
    lanes = back + fwd
    inset = max(0.25, (width_m - lanes * style.lane_m) / 2.0)
    if group in style.edge_lines_groups:
        left_rgb = style.left_edge_oneway_rgb if back == 0 else style.edge_rgb
        lines.append(Line(inset / w, lw, left_rgb))
        lines.append(Line(1.0 - inset / w, lw, style.edge_rgb))
    inner = (width_m - 2 * inset) / max(lanes, 1)

    def at(k: int) -> float:
        return (inset + k * inner) / w

    if back > 0:
        c = at(back)
        if style.centre_double:
            off = (style.double_gap_m + style.line_m) / 2.0 / w
            lines += [Line(c - off, lw, style.centre_rgb), Line(c + off, lw, style.centre_rgb)]
        else:
            lines.append(Line(c, lw, style.centre_rgb, dashed=True))
    for k in list(range(1, back)) + list(range(back + 1, lanes)):
        lines.append(Line(at(k), lw, style.lane_rgb, dashed=True))
    return lines


def tile_to(base: U8, size: tuple[int, int], repeats: tuple[float, float]) -> U8:
    """Resample ``base`` (h, w, 4) onto an image of ``size`` (h, w) holding
    ``repeats`` (across, along) copies of it (nearest pixel; the copies wrap)."""
    bh, bw = base.shape[:2]
    h, w = size
    xs = (np.floor((np.arange(w) + 0.5) / w * repeats[0] * bw).astype(np.int64)) % bw
    ys = (np.floor((np.arange(h) + 0.5) / h * repeats[1] * bh).astype(np.int64)) % bh
    out: U8 = base[ys][:, xs].copy()
    return out


def compose_road(
    base: U8,
    base_metres: float,
    width_m: float,
    lines: Iterable[Line],
    size: int = 512,
    dash_on: float = 0.3,
) -> U8:
    """A ``size`` x ``size`` RGBA road texture covering ``width_m`` across (u, columns)
    by ``width_m`` along (v, rows): the base tarmac at a whole number of repeats about
    ``base_metres`` each way, so it wraps along the road, and the lines painted on with
    soft edges. Dashed lines cover the first ``dash_on`` of the rows."""
    n = max(1, round(width_m / base_metres))
    img = tile_to(np.asarray(base, dtype=np.uint8), (size, size), (n, n)).astype(np.float64)
    u = (np.arange(size) + 0.5) / size
    v = (np.arange(size) + 0.5) / size
    for line in lines:
        half = line.width_u / 2.0
        px = 1.0 / size
        cover = np.clip((half + px / 2 - np.abs(u - line.u)) / px, 0.0, 1.0)
        rows = np.ones(size) if not line.dashed else (v < dash_on).astype(np.float64)
        alpha = rows[:, None] * cover[None, :] * 0.92
        paint = np.array(line.rgb, dtype=np.float64)
        # Keep some of the tarmac grain in the paint.
        grain = img[..., :3].mean(axis=-1, keepdims=True) / max(img[..., :3].mean(), 1.0)
        target = np.clip(paint[None, None, :] * (0.8 + 0.2 * grain), 0, 255)
        img[..., :3] = img[..., :3] * (1 - alpha[..., None]) + target * alpha[..., None]
    img[..., 3] = 255
    out: U8 = np.clip(np.rint(img), 0, 255).astype(np.uint8)
    return out


def across_texture(base: U8) -> U8:
    """A stock track texture turned so its features run along the road (rows = v):
    the axis whose column means vary more is taken as across."""
    b = np.asarray(base, dtype=np.uint8)
    lum = b[..., :3].astype(np.float64).mean(axis=-1)
    across_cols = lum.mean(axis=0).std()  # variation from column to column
    across_rows = lum.mean(axis=1).std()
    out: U8 = b if across_cols >= across_rows else np.ascontiguousarray(b.transpose(1, 0, 2))
    return out


def nominal_widths(edges: Iterable[RoadEdge]) -> dict[str, float]:
    """Median drawn width per road look, the width its texture is composed for."""
    widths: dict[str, list[float]] = {}
    for edge in edges:
        if not edge.for_vehicles:
            continue
        widths.setdefault(road_look(edge), []).append(edge.width_m)
    return {k: float(np.median(v)) for k, v in sorted(widths.items())}
