"""The country and region of a map (task BL-1): Overture's division areas under its centre,
and the locale table's left-hand countries."""

from __future__ import annotations

import base64
import struct
from pathlib import Path
from typing import Any

import pytest

from saearth.fetch import country, mapdata
from saearth.generate.locales import LocaleError, load_locales, parse_locales
from saearth.model.coords import LocalFrame

Ring = list[tuple[float, float]]


def wkb_polygon(*rings: Ring) -> str:
    """A little-endian WKB polygon (base64, as the cache keeps geometry)."""
    out = struct.pack("<BII", 1, 3, len(rings))
    for ring in rings:
        out += struct.pack("<I", len(ring))
        for x, y in ring:
            out += struct.pack("<dd", x, y)
    return base64.b64encode(out).decode("ascii")


def square(x0: float, y0: float, x1: float, y1: float) -> Ring:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]


def row(
    rid: str, subtype: str, ring: Ring, cc: str | None, region: str | None, **extra: Any
) -> dict[str, Any]:
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return {
        "id": rid,
        "subtype": subtype,
        "class": extra.get("cls", "land"),
        "country": cc,
        "region": region,
        "names": {"primary": extra.get("name", rid)},
        "geometry": wkb_polygon(ring, *extra.get("holes", [])),
        "bbox": {"xmin": min(xs), "xmax": max(xs), "ymin": min(ys), "ymax": max(ys)},
    }


ROWS = [
    row("c1", "country", square(-10, 50, 0, 60), "IE", None, name="Ireland"),
    row("r1", "region", square(-10, 50, -5, 55), "IE", "IE-M", name="Munster"),
    row("l1", "locality", square(-9, 51, -8, 52), "IE", "IE-M", name="Cork"),
    row("c2", "country", square(0, 50, 10, 60), "GB", None, name="United Kingdom"),
    row("m1", "region", square(-20, 40, 20, 70), "XX", "XX-1", cls="maritime"),
]


def test_the_narrowest_area_names_the_place_and_the_codes_agree() -> None:
    found = country.locate(ROWS, 51.9, -8.47)
    assert (found.country, found.region, found.area) == ("IE", "IE-M", "Cork")
    assert found.describe() == "IE, region IE-M (Cork)"
    assert found.to_json() == {
        "from": country.SOURCE,
        "country": "IE",
        "region": "IE-M",
        "area": "Cork",
    }


def test_a_border_is_decided_by_the_outline_not_the_box() -> None:
    assert country.locate(ROWS, 55.0, 5.0).country == "GB"
    assert country.locate(ROWS, 57.0, -3.0).region is None  # in Ireland, no region row


def test_land_before_maritime_and_holes_count() -> None:
    # Only the maritime area holds this point: it answers.
    assert country.locate(ROWS, 45.0, 15.0).country == "XX"
    holed = [row("c3", "country", square(0, 0, 10, 10), "AA", None, holes=[square(4, 4, 6, 6)])]
    assert country.locate(holed, 5.0, 5.0).country is None
    assert country.locate(holed, 2.0, 2.0).country == "AA"
    assert country.locate([], 0.0, 0.0).describe().startswith("unknown")


def test_nothing_cached_means_no_answer(tmp_path: Path) -> None:
    frame = LocalFrame(51.9, -8.47)
    assert country.country_of(tmp_path, frame, (-3000.0, 3000.0), 51.9, -8.47) is None
    assert country.cached_digest(tmp_path, frame, (-3000.0, 3000.0)) is None


def test_the_country_source_shares_the_overture_store_request() -> None:
    assert mapdata.OVERTURE_PAD_M == country.PAD_M
    src = next(s for s in mapdata.SOURCES if s.id == "country")
    assert not src.required
    assert "country" in mapdata.SOURCE_IDS


def test_left_hand_countries() -> None:
    table = load_locales()
    for cc in ("IE", "GB", "JP", "IN", "AU", "ZA", "KE", "ID"):
        assert table.drives_left(cc), cc
    for cc in ("US", "SE", "DE", "RU", "ET", "CN", "FR"):
        assert not table.drives_left(cc), cc
    assert not table.drives_left(None)
    assert parse_locales("traffic left countries=ie,gb").drives_left("IE")
    with pytest.raises(LocaleError):
        parse_locales("traffic left countries=IRL")
    with pytest.raises(LocaleError):
        parse_locales("locale x")
