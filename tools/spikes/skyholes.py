#!/usr/bin/env python3
"""Count sky showing through the ground in sweep pictures (the hand-over test).

    python tools/dev.py py tools/spikes/skyholes.py local/work-copy/saearth-shots [prefix]

The sweep camera looks 8 degrees down, so the lower part of every picture should be
ground. Pixels there with the sky's colour are holes: cracks between a tile and its
stand-in, or terrain drawn see-through for a moment. Prints per sweep the share of
such pixels in the lower 55 % of each picture and the number of pictures with any
noticeable hole. Reads the BMPs the plugin leaves in the work copy (run it right after
the run, before the next one replaces them).
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

import numpy as np


def read_bmp(path: Path) -> np.ndarray:
    """A 24- or 32-bit uncompressed BMP as (h, w, 3) RGB, row 0 at the top."""
    data = path.read_bytes()
    offset = struct.unpack_from("<I", data, 10)[0]
    w, h = struct.unpack_from("<ii", data, 18)
    bpp = struct.unpack_from("<H", data, 28)[0] // 8
    stride = (w * bpp + 3) // 4 * 4
    rows = np.frombuffer(data, np.uint8, count=stride * abs(h), offset=offset)
    img = rows.reshape(abs(h), stride)[:, : w * bpp].reshape(abs(h), w, bpp)[..., 2::-1]
    return img[::-1] if h > 0 else img


def sky_share(img: np.ndarray) -> float:
    h = img.shape[0]
    low = img[int(h * 0.45) :].astype(np.int32)
    r, g, b = low[..., 0], low[..., 1], low[..., 2]
    sky = (g > 190) & (b > 190) & (r < 160) & (b - r > 70)
    return float(sky.mean())


def main() -> int:
    folder = Path(sys.argv[1])
    prefix = sys.argv[2] if len(sys.argv) > 2 else "sweep_"
    by: dict[str, list[float]] = {}
    for bmp in sorted(folder.glob(prefix + "*.bmp")):
        name = bmp.stem.rsplit("_", 1)[0]
        by.setdefault(name, []).append(sky_share(read_bmp(bmp)))
    for name, shares in by.items():
        a = np.array(shares)
        print(
            f"{name}: {len(a)} pictures, sky in lower part mean {a.mean() * 100:.3f} %, "
            f"max {a.max() * 100:.2f} %, pictures with > 0.05 %: {(a > 0.0005).sum()}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
