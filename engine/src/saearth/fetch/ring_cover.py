"""The scenic ring's land cover from ESA WorldCover instead of the Overpass queue
(``docs/spikes/71-overture-downloads.md``).

The ring's land-cover request to Overpass covers a box of up to 50 x 50 km and was the
longest wait of a new map's download (minutes, often "busy"). The same box of the
WorldCover 10 m map is about a megabyte from its public cloud files. This module turns
it into the answer the ring land-cover stage (``saearth.fetch.landcover``) would get:
areas tagged with the OSM meaning of each WorldCover class, on a grid of ``CELL_M``
cells in the map's local frame (the ring is drawn on a 250 m grid and painted at
62.5 m, so 125 m cells lose nothing it can show). Each cell takes the class most of
its ``SUB`` x ``SUB`` sample points have; runs of cells of one class along a row, and
equal runs in the rows above, are one rectangle. WorldCover's "no data" (the sea
outside its tiles) gives no area, so the ring treats it as unknown, as it does land
OpenStreetMap does not map.

Ids are synthetic (``overture_osm.synthetic_id``, at or above 2^52) and stable for the
same data and box; ring areas are never keyed by hand edits. Pure function of the
WorldCover window (rule 8).
"""

from __future__ import annotations

import json

import numpy as np

from saearth.fetch.overture_osm import synthetic_id
from saearth.fetch.worldcover import PRODUCT, WorldCover
from saearth.model.coords import LocalFrame

CELL_M = 125.0
SUB = 5
"""Sample points per cell side (25 m apart)."""
EDGE_M = 1.0
"""Each rectangle reaches this far past its cells, so the ring's paint grid, whose
points fall on the cell edges, finds every point inside an area."""
TAGS: dict[int, dict[str, str]] = {
    10: {"natural": "wood"},
    20: {"natural": "scrub"},
    30: {"natural": "grassland"},
    40: {"landuse": "farmland"},
    50: {"landuse": "residential"},
    60: {"natural": "bare_rock"},
    70: {"natural": "glacier"},
    80: {"natural": "water"},
    90: {"natural": "wetland"},
    95: {"natural": "wood"},
    100: {"natural": "grassland"},
}
"""WorldCover class -> the OSM tags the ring's cover rule reads (mangroves as wood)."""


def cell_classes(cover: WorldCover, frame: LocalFrame, ring_km: float) -> np.ndarray:
    """The majority WorldCover class of each ring cell; row 0 is the south edge."""
    half = ring_km * 1000.0
    n = round(2 * half / CELL_M)
    step = CELL_M / SUB
    offs = -half + step * (np.arange(n * SUB) + 0.5)
    xs, ys = np.meshgrid(offs, offs)
    lon, lat = frame._inverse.transform(xs.ravel(), ys.ravel())
    codes = cover.sample(np.asarray(lat), np.asarray(lon)).reshape(n * SUB, n * SUB)
    blocks = codes.reshape(n, SUB, n, SUB).transpose(0, 2, 1, 3).reshape(n, n, SUB * SUB)
    out = np.zeros((n, n), dtype=np.uint8)
    best = np.zeros((n, n), dtype=np.int32)
    for code in sorted(TAGS):
        count = (blocks == code).sum(axis=2)
        better = count > best
        out[better] = code
        best[better] = count[better]
    return out


def rectangles(classes: np.ndarray) -> list[tuple[int, int, int, int, int]]:
    """(row0, col0, row1, col1, code) rectangles (end exclusive) covering every cell of
    a known class: row runs, merged upward while the run above is the same."""
    rows, cols = classes.shape
    open_runs: dict[tuple[int, int, int], int] = {}
    out: list[tuple[int, int, int, int, int]] = []
    for r in range(rows):
        runs: set[tuple[int, int, int]] = set()
        c = 0
        line = classes[r]
        while c < cols:
            code = int(line[c])
            c1 = c + 1
            while c1 < cols and int(line[c1]) == code:
                c1 += 1
            if code in TAGS:
                runs.add((c, c1, code))
            c = c1
        for run in sorted(set(open_runs) - runs):
            out.append((open_runs.pop(run), run[0], r, run[1], run[2]))
        for run in sorted(runs):
            open_runs.setdefault(run, r)
    for run in sorted(open_runs):
        out.append((open_runs[run], run[0], rows, run[1], run[2]))
    return sorted(out)


def ring_answer(cover: WorldCover, frame: LocalFrame, ring_km: float) -> bytes:
    """The ring land-cover stage's answer (Overpass JSON) made from WorldCover."""
    half = ring_km * 1000.0
    classes = cell_classes(cover, frame, ring_km)
    elements: list[dict[str, object]] = []
    ways: list[dict[str, object]] = []
    for r0, c0, r1, c1, code in rectangles(classes):
        x0, x1 = -half + c0 * CELL_M - EDGE_M, -half + c1 * CELL_M + EDGE_M
        y0, y1 = -half + r0 * CELL_M - EDGE_M, -half + r1 * CELL_M + EDGE_M
        ring = []
        for k, (x, y) in enumerate(((x0, y0), (x1, y0), (x1, y1), (x0, y1))):
            nid = synthetic_id("ring-corner", r0, c0, code, k)
            lat, lon = frame.to_geodetic(x, y)
            elements.append({"type": "node", "id": nid, "lat": round(lat, 7), "lon": round(lon, 7)})
            ring.append(nid)
        ways.append(
            {
                "type": "way",
                "id": synthetic_id("ring-area", r0, c0, code),
                "nodes": [*ring, ring[0]],
                "tags": dict(TAGS[code]),
            }
        )
    elements.sort(key=lambda e: int(e["id"]))  # type: ignore[call-overload]
    ways.sort(key=lambda e: int(e["id"]))  # type: ignore[call-overload]
    doc = {
        "version": 0.6,
        "generator": f"saearth worldcover converter ({PRODUCT})",
        "osm3s": {
            "timestamp_osm_base": f"worldcover:{PRODUCT}",
            "copyright": "ESA WorldCover project 2021, CC BY 4.0",
        },
        "elements": [*elements, *ways],
    }
    return (json.dumps(doc, separators=(",", ":")) + "\n").encode("utf-8")
