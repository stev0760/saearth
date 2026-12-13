from __future__ import annotations

from typing import Any

import pytest

from saearth import __version__
from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.api.registry import (
    INVALID_INPUT,
    INVALID_PARAMS,
    METHOD_NOT_FOUND,
    NOT_FOUND,
    Registry,
)
from saearth.api.registry import engine_function as register


def test_ping(ctx: EngineContext) -> None:
    result = REGISTRY.call(ctx, "ping")
    assert result["pong"] is True
    assert result["version"] == __version__
    assert result["texture_encoder"] in ("native", "python")


def test_create_list_open(ctx: EngineContext) -> None:
    assert REGISTRY.call(ctx, "list_maps") == {"maps": []}
    created = REGISTRY.call(
        ctx, "create_map", {"name": "York, PA", "lat": 39.9626, "lon": -76.7277, "ring_km": 15}
    )
    assert created["map_id"] == "york-pa"
    assert created["recipe"]["center"] == [39.9626, -76.7277]
    assert REGISTRY.call(ctx, "list_maps") == {"maps": [created]}
    opened = REGISTRY.call(ctx, "open_map", {"map_id": "york-pa"})
    assert opened["recipe"] == created["recipe"]
    assert opened["edit_count"] == 0
    assert opened["built"] is False


@pytest.mark.parametrize(
    ("name", "arguments", "code"),
    [
        ("no_such_function", {}, METHOD_NOT_FOUND),
        ("open_map", {}, INVALID_PARAMS),
        ("open_map", {"map_id": "x", "extra": 1}, INVALID_PARAMS),
        ("open_map", {"map_id": 5}, INVALID_PARAMS),
        ("open_map", {"map_id": "missing"}, NOT_FOUND),
        ("open_map", {"map_id": "../.."}, NOT_FOUND),
        ("create_map", {"name": "x", "lat": "north", "lon": 0}, INVALID_PARAMS),
        ("create_map", {"name": "x", "lat": 99, "lon": 0}, INVALID_INPUT),
        ("create_map", {"name": "x", "lat": 1, "lon": 2, "core_km": 7}, INVALID_INPUT),
    ],
)
def test_errors_carry_codes(
    ctx: EngineContext, name: str, arguments: dict[str, Any], code: int
) -> None:
    with pytest.raises(EngineError) as raised:
        REGISTRY.call(ctx, name, arguments)
    assert raised.value.code == code


def test_annotations_are_declared() -> None:
    assert REGISTRY.get("list_maps").read_only
    assert REGISTRY.get("open_map").read_only
    create = REGISTRY.get("create_map")
    assert not create.read_only
    assert not create.destructive


def test_bound_function_hides_the_context(ctx: EngineContext) -> None:
    import inspect

    bound = REGISTRY.get("create_map").bind(ctx)
    assert list(inspect.signature(bound).parameters) == [
        "name",
        "lat",
        "lon",
        "core_km",
        "ring_km",
        "weather_profile",
        "weather_mix",
    ]
    assert bound(name="Denver, CO", lat=39.7392, lon=-104.9903)["map_id"] == "denver-co"


def test_progress_reaches_the_caller(ctx: EngineContext) -> None:
    registry = Registry()

    @register(registry=registry)
    def slow(ctx: EngineContext, steps: int) -> int:
        """Report progress a few times."""
        for step in range(steps):
            ctx.progress((step + 1) / steps, f"step {step + 1}")
        return steps

    seen: list[tuple[float, str]] = []
    result = registry.call(
        ctx.with_progress(lambda f, m: seen.append((f, m))), "slow", {"steps": 2}
    )
    assert result == 2
    assert seen == [(0.5, "step 1"), (1.0, "step 2")]


def test_registration_rules() -> None:
    registry = Registry()
    with pytest.raises(TypeError):

        @register(registry=registry)
        def no_context(value: int) -> int:
            return value

    with pytest.raises(ValueError):
        register(read_only=True, destructive=True)
