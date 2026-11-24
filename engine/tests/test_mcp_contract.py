"""Contract test: a real MCP client drives `saearth mcp` over stdio."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

from saearth import __version__
from saearth.config import ENV_LIBRARY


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
        assert sorted(tools) == ["create_map", "list_maps", "open_map"]

        for name in ("list_maps", "open_map"):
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
        assert names == ["list_maps", "open_map"]
