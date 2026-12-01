"""The MCP front door's tool wrapper: engine errors reach the assistant as text, an
answer too large to send is refused with a way to ask for less, and the server
instructions fit what clients keep (2026-11-30: an assistant saw only "Error executing
tool" and then lost the server to a 17.6 MB marker list)."""

from __future__ import annotations

import dataclasses
from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.library import Library, Recipe
from saearth.mcp import server as mcp_server


def tool(ctx: EngineContext, name: str) -> Any:
    return mcp_server._tool(REGISTRY.get(name), ctx)


def make_map(library: Library) -> str:
    recipe = Recipe.from_dict({"name": "Marker town", "center": [41.0, -77.0]})
    return library.create_map(recipe).map_id


def test_an_engine_error_reaches_the_assistant_with_why_and_fix(ctx: EngineContext) -> None:
    with pytest.raises(ToolError) as caught:
        tool(ctx, "open_map")(map_id="nowhere")
    text = str(caught.value)
    assert "nowhere" in text
    assert "Why: The map is not in the library" in text
    assert "What to do: Pick a map from the library list." in text


def test_a_wrong_layer_name_comes_back_with_the_known_ones(
    ctx: EngineContext, library: Library
) -> None:
    mid = make_map(library)
    with pytest.raises(ToolError) as caught:
        tool(ctx, "list_map_markers")(map_id=mid, layers=["services", "findings"])
    text = str(caught.value)
    assert "unknown layer(s) ['services']" in text and "service_picks" in text


def test_error_text_has_every_part() -> None:
    exc = EngineError(1, "it failed", why="because", fix="do this", detail="x", retryable=True)
    assert mcp_server.error_text(exc).splitlines() == [
        "it failed",
        "Why: because",
        "What to do: do this",
        "Details: x",
        "The same call can work if tried again later.",
    ]


def test_an_unexpected_failure_says_so_with_its_details(ctx: EngineContext) -> None:
    def broken(ctx: EngineContext) -> Any:
        raise ValueError("bad state")

    function = dataclasses.replace(REGISTRY.get("list_maps"), fn=broken)
    with pytest.raises(ToolError) as caught:
        mcp_server._tool(function, ctx)()
    assert "internal engine error" in str(caught.value)
    assert "list_maps: ValueError: bad state" in str(caught.value)


def test_an_answer_too_large_is_refused_with_a_way_to_ask_for_less(
    ctx: EngineContext, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_map(library)
    assert tool(ctx, "list_maps")()["maps"]
    monkeypatch.setattr(mcp_server, "MAX_RESULT_BYTES", 50)
    with pytest.raises(ToolError) as caught:
        tool(ctx, "list_maps")()
    assert "too large to send" in str(caught.value)
    assert "west/south/east/north box" in str(caught.value)


def test_the_wrapper_keeps_the_signature_the_sdk_reads(ctx: EngineContext) -> None:
    import inspect

    wrapped = tool(ctx, "list_map_markers")
    assert wrapped.__name__ == "list_map_markers"
    assert list(inspect.signature(wrapped).parameters) == [
        "map_id",
        "layers",
        "west",
        "south",
        "east",
        "north",
    ]


def test_the_instructions_fit_what_clients_keep() -> None:
    assert len(mcp_server.INSTRUCTIONS) <= mcp_server.INSTRUCTIONS_MAX < 4096
    assert "always pass layers" in mcp_server.INSTRUCTIONS


def test_markers_can_be_asked_for_in_a_box(ctx: EngineContext, library: Library) -> None:
    mid = make_map(library)
    call = REGISTRY.call
    call(ctx, "add_pinned_place", {"map_id": mid, "name": "near", "x": 10, "y": 10})
    call(ctx, "add_pinned_place", {"map_id": mid, "name": "far", "x": 900, "y": -900})
    box = {"west": -50, "south": -50, "east": 50, "north": 50}
    out = call(ctx, "list_map_markers", {"map_id": mid, "layers": ["pinned_places"], **box})
    (layer,) = out["layers"]
    assert layer["count"] == 1 and [m["label"] for m in layer["markers"]] == ["near"]
    whole = call(ctx, "list_map_markers", {"map_id": mid, "layers": ["pinned_places"]})
    assert whole["layers"][0]["count"] == 2


@pytest.mark.parametrize(
    "box",
    [
        {"west": -50, "south": -50, "east": 50},
        {"west": 50, "south": -50, "east": -50, "north": 50},
    ],
)
def test_a_box_needs_all_four_sides_in_order(
    ctx: EngineContext, library: Library, box: dict[str, float]
) -> None:
    mid = make_map(library)
    with pytest.raises(EngineError):
        REGISTRY.call(ctx, "list_map_markers", {"map_id": mid, **box})
