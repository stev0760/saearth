"""The real point-of-interest fetch for the Lock Haven, PA core (OpenStreetMap through
Overpass and Overture places), end to end. Runs only when SAEARTH_NETWORK_TESTS is set;
uses SAEARTH_LIBRARY's cache when set, else a temporary one. Run with ``-s`` to see the
figures."""

from __future__ import annotations

import os
from collections import Counter
from pathlib import Path

import pytest

from saearth.config import ENV_LIBRARY
from saearth.fetch.pois import (
    fetch_osm_pois,
    fetch_overture_places,
    osm_records,
    overture_records,
    pois_bbox,
)
from saearth.model.coords import LocalFrame

pytestmark = pytest.mark.skipif(
    not os.environ.get("SAEARTH_NETWORK_TESTS"), reason="SAEARTH_NETWORK_TESTS is not set"
)

LOCK_HAVEN = (41.1378, -77.4508)


def test_lock_haven_pois(tmp_path: Path) -> None:
    library = os.environ.get(ENV_LIBRARY)
    cache = Path(library) / "cache" if library else tmp_path
    box = pois_bbox(LocalFrame(*LOCK_HAVEN), (-3000.0, 3000.0))
    osm = fetch_osm_pois(cache, *box)
    ovt = fetch_overture_places(cache, *box)
    assert len(osm.pois) > 50
    assert len(ovt.data.places) > 200
    assert ovt.data.row_groups <= 4
    recs = osm_records(osm.pois) + overture_records(ovt.data.places)
    print(len(osm.pois), len(ovt.data.places), ovt.bytes_read, ovt.requests)
    print(Counter(r.source for r in recs))
