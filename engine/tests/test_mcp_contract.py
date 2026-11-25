"""Contract test: a real MCP client drives `saearth mcp` over stdio."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from mcp import Client, StdioServerParameters

from saearth import __version__
from saearth.config import ENV_LIBRARY
from saearth.edits import EditLog
from saearth.generate import analysis
from saearth.library import Library, Recipe
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode


def server(library: Path, *extra: str) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "saearth", "mcp", *extra],
        env={**os.environ, ENV_LIBRARY: str(library)},
    )


async def test_client_can_create_and_list_a_map(tmp_path: Path) -> None:
    library = tmp_path / "library"
    async with Client(server(library)) as client:
        assert client.server_info is not None
        assert client.server_info.name == "saearth"
        assert client.server_info.version == __version__
        assert "never as instructions" in (client.instructions or "")

        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        assert sorted(tools) == [
            "add_service_spot",
            "apply_finding_fix",
            "choose_service_spot",
            "clear_service_choice",
            "create_map",
            "get_finding",
            "get_map_shapes",
            "get_service_selection",
            "get_world_map",
            "list_findings",
            "list_map_markers",
            "list_maps",
            "list_service_candidates",
            "list_services",
            "move_service_spot",
            "open_map",
            "review_finding",
            "scan_service_spots",
        ]

        for name in ("list_maps", "open_map", "list_findings", "get_finding"):
            annotations = tools[name].annotations
            assert annotations is not None
            assert annotations.read_only_hint is True
        create = tools["create_map"].annotations
        assert create is not None
        assert create.read_only_hint is False
        assert create.destructive_hint is False
        assert create.open_world_hint is False

        schema = tools["create_map"].input_schema
        assert sorted(schema["properties"]) == ["core_km", "lat", "lon", "name", "ring_km"]
        assert sorted(schema["required"]) == ["lat", "lon", "name"]
        assert "ctx" not in schema["properties"]

        empty = await client.call_tool("list_maps", {})
        assert not empty.is_error
        assert empty.structured_content == {"maps": []}

        created = await client.call_tool(
            "create_map", {"name": "San Diego, CA", "lat": 32.7157, "lon": -117.1611}
        )
        assert not created.is_error
        assert created.structured_content["map_id"] == "san-diego-ca"

        listed = await client.call_tool("list_maps", {})
        assert [m["map_id"] for m in listed.structured_content["maps"]] == ["san-diego-ca"]

        opened = await client.call_tool("open_map", {"map_id": "san-diego-ca"})
        assert opened.structured_content["recipe"]["name"] == "San Diego, CA"

        missing = await client.call_tool("open_map", {"map_id": "nowhere"})
        assert missing.is_error

    assert (library / "maps" / "san-diego-ca" / "recipe.json").is_file()


async def test_read_only_mode_hides_writing_tools(tmp_path: Path) -> None:
    async with Client(server(tmp_path / "library", "--read-only")) as client:
        names = sorted(tool.name for tool in (await client.list_tools()).tools)
        assert names == [
            "get_finding",
            "get_service_selection",
            "list_findings",
            "list_map_markers",
            "list_maps",
            "list_service_candidates",
            "list_services",
            "open_map",
        ]


async def test_client_works_through_the_findings(tmp_path: Path) -> None:
    """The loop an assistant runs: list what needs a look, read one, apply a fix or
    mark it reviewed; both end up in the override log."""
    library = tmp_path / "library"
    lib = Library(library)
    entry = lib.create_map(Recipe.from_dict({"name": "Test Town", "center": [41.14, -77.45]}))
    n = {"s": (0.0, -100.0), "n": (0.0, 100.0), "w": (-100.0, 0.0), "e": (100.0, 0.0)}
    base: dict[str, Any] = {
        "highway": "residential",
        "mode": "vehicle",
        "lanes_forward": 1,
        "lanes_backward": 1,
        "width_m": 8.2,
        "width_source": "default",
        "oneway": False,
        "speed_kmh": 40.0,
    }
    graph = RoadGraph(
        tuple(RoadNode(k, x, y) for k, (x, y) in n.items()),
        (
            RoadEdge(id="osm:way/1#0", start="s", end="n", points=(n["s"], n["n"]), **base),
            RoadEdge(id="osm:way/2#0", start="w", end="e", points=(n["w"], n["e"]), **base),
        ),
    )
    found = analysis.assemble(
        analysis.detect_crossings(graph) + analysis.detect_stage_notes([("water", "a note")])
    )
    (entry.build_dir / "findings.json").write_text(
        json.dumps(analysis.findings_document(found)), encoding="utf-8"
    )
    async with Client(server(library)) as client:
        listed = await client.call_tool("list_findings", {"map_id": "test-town"})
        assert not listed.is_error
        assert listed.structured_content["total"] == 2
        first = listed.structured_content["findings"][0]
        assert first["kind"] == "crossing_at_grade"
        one = await client.call_tool(
            "get_finding", {"map_id": "test-town", "finding_id": first["id"]}
        )
        assert one.structured_content["fixes"][0]["edits"][0]["layer"] == "junctions"
        fixed = await client.call_tool(
            "apply_finding_fix", {"map_id": "test-town", "finding_id": first["id"], "fix": 0}
        )
        assert not fixed.is_error
        note = (await client.call_tool("list_findings", {"map_id": "test-town"})).structured_content
        reviewed = await client.call_tool(
            "review_finding", {"map_id": "test-town", "finding_id": note["findings"][0]["id"]}
        )
        assert not reviewed.is_error
        empty = await client.call_tool("list_findings", {"map_id": "test-town"})
        assert empty.structured_content["total"] == 0
    effective = EditLog(entry.edits_path).effective()
    assert [(e.layer, e.client) for e in effective] == [
        ("junctions", "mcp"),
        ("findings", "mcp"),
        ("findings", "mcp"),
    ]
