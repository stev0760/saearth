from __future__ import annotations

from typing import Any

import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.model.coords import LocalFrame

DENVER = {"lat": 39.7392, "lon": -104.9903}


def by_kind(collection: dict[str, Any]) -> dict[str, Any]:
    return {f["properties"]["kind"]: f["geometry"] for f in collection["features"]}


def test_overlay_shapes(ctx: EngineContext) -> None:
    overlay = REGISTRY.call(ctx, "area_overlay", DENVER | {"core_km": 4, "ring_km": 30})
    assert overlay["type"] == "FeatureCollection"
    shapes = by_kind(overlay)
    assert list(shapes) == ["limit", "core", "grid", "ring"]
    assert shapes["limit"]["type"] == "Polygon"
    assert shapes["grid"]["type"] == "MultiLineString"
    assert len(shapes["grid"]["coordinates"]) == 14  # 7 interior lines each way


def test_overlay_geometry_is_in_the_right_place(ctx: EngineContext) -> None:
    shapes = by_kind(REGISTRY.call(ctx, "area_overlay", DENVER | {"core_km": 4, "ring_km": 30}))
    frame = LocalFrame(DENVER["lat"], DENVER["lon"])

    def extent(ring: list[list[float]]) -> tuple[float, float, float, float]:
        local = [frame.to_local(lat, lon) for lon, lat in ring]
        xs = [x for x, _ in local]
        ys = [y for _, y in local]
        return min(xs), min(ys), max(xs), max(ys)

    for kind, half in [("limit", 3000.0), ("core", 2000.0), ("ring", 30_000.0)]:
        ring = shapes[kind]["coordinates"][0]
        assert ring[0] == ring[-1]
        assert extent(ring) == pytest.approx((-half, -half, half, half), abs=0.05)

    first_line = shapes["grid"]["coordinates"][0]
    xs = [frame.to_local(lat, lon)[0] for lon, lat in first_line]
    assert xs == pytest.approx([-2250.0] * len(xs), abs=0.05)


def test_ring_can_be_left_out(ctx: EngineContext) -> None:
    shapes = by_kind(REGISTRY.call(ctx, "area_overlay", DENVER | {"ring_km": 0}))
    assert "ring" not in shapes


def test_overlay_is_deterministic_and_validates(ctx: EngineContext) -> None:
    assert REGISTRY.call(ctx, "area_overlay", DENVER) == REGISTRY.call(ctx, "area_overlay", DENVER)
    with pytest.raises(EngineError):
        REGISTRY.call(ctx, "area_overlay", {"lat": 95, "lon": 0})
