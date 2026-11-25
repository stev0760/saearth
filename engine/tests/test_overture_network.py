"""The real Overture building read for the Lock Haven, PA core.

Runs only when SAEARTH_NETWORK_TESTS is set. Cache: <SAEARTH_LIBRARY>/cache when set,
else a pytest temp folder. Run with ``-s`` to see the figures.
"""

from __future__ import annotations

import os
import time
from collections import Counter
from pathlib import Path

import pytest

from saearth.config import ENV_LIBRARY
from saearth.fetch.buildings import buildings_bbox
from saearth.fetch.overture_buildings import DEFAULT_RELEASE, fetch_overture_buildings
from saearth.model.coords import LocalFrame

LOCK_HAVEN = (41.1378, -77.4508)
EXTENT = (-3000.0, 3000.0)


@pytest.mark.skipif(
    not os.environ.get("SAEARTH_NETWORK_TESTS"), reason="SAEARTH_NETWORK_TESTS is not set"
)
def test_lock_haven_overture_buildings(tmp_path: Path) -> None:
    library = os.environ.get(ENV_LIBRARY)
    cache = Path(library) / "cache" if library else tmp_path / "cache"
    frame = LocalFrame(*LOCK_HAVEN)
    t = time.perf_counter()
    fetched = fetch_overture_buildings(cache, *buildings_bbox(frame, EXTENT))
    seconds = time.perf_counter() - t
    by = Counter(b.datasets() for b in fetched.data.buildings)
    heights = sum(b.height is not None for b in fetched.data.buildings)
    print(
        f"\nOverture {fetched.release}: {len(fetched.data.buildings)} features {dict(by)}, "
        f"{heights} with a height; first read {fetched.bytes_read} bytes in "
        f"{fetched.requests} requests; this call {seconds:.1f} s"
    )
    assert fetched.release == DEFAULT_RELEASE
    assert len(fetched.data.buildings) > 4000
    assert ("OpenStreetMap",) in by and ("Microsoft ML Buildings",) in by
    ids = [b.id for b in fetched.data.buildings]
    assert ids == sorted(ids)
