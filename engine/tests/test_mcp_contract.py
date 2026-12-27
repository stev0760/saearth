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
            "activate_map",
            "add_mission",
            "add_name_sign",
            "add_pickup_spot",
            "add_pinned_place",
            "add_safe_house",
            "add_service_spot",
            "apply_finding_fix",
            "build_base_archive",
            "build_map",
            "check_build",
            "check_building_model",
            "check_pin_name",
            "choose_pickup_spot",
            "choose_service_spot",
            "clear_pickup_choice",
            "clear_service_choice",
            "clear_story",
            "clear_zone_gang",
            "compile_mission_dry_run",
            "create_map",
            "create_work_copy",
            "deactivate_map",
            "describe_data_sources",
            "edit_building",
            "edit_buildings",
            "edit_contact",
            "edit_mission",
            "edit_name_sign",
            "edit_road",
            "export_ground_model",
            "fetch_map_data",
            "find_game_folders",
            "generate_story",
            "generate_work",
            "get_build_status",
            "get_economy",
            "get_finding",
            "get_gameplay",
            "get_map_biome_and_locale",
            "get_map_shapes",
            "get_map_weather",
            "get_pickup_selection",
            "get_service_selection",
            "get_setup_status",
            "get_world_map",
            "install_asi_loader",
            "install_map",
            "install_modloader",
            "install_runtime_plugin",
            "list_building_looks",
            "list_building_models",
            "list_contacts",
            "list_findings",
            "list_gang_zones",
            "list_gangs",
            "list_installed_maps",
            "list_map_markers",
            "list_maps",
            "list_missions",
            "list_name_signs",
            "list_pickup_candidates",
            "list_pickup_kinds",
            "list_pinned_places",
            "list_safe_houses",
            "list_service_candidates",
            "list_services",
            "list_story",
            "list_story_places",
            "list_story_terrain",
            "list_weather_profiles",
            "make_different_story",
            "move_mission",
            "move_pickup_spot",
            "move_pinned_place",
            "move_service_spot",
            "open_map",
            "read_runtime_log",
            "remake_mission",
            "remove_building",
            "remove_kit_item",
            "remove_mission",
            "remove_name_sign",
            "remove_pinned_place",
            "remove_prop",
            "remove_road",
            "remove_safe_house",
            "rename_map",
            "rename_pinned_place",
            "review_finding",
            "scan_pickup_spots",
            "scan_service_spots",
            "scan_story_places",
            "scan_story_terrain",
            "search_places",
            "set_build_switches",
            "set_building_model",
            "set_game_folder",
            "set_gameplay",
            "set_house_garage",
            "set_map_weather",
            "set_starter_house",
            "set_work_copy",
            "set_zone_gang",
            "suggest_weather",
            "validate_mission",
        ]
        for name in ("search_places", "fetch_map_data"):
            hint = tools[name].annotations
            assert hint is not None
            assert hint.open_world_hint is True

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
        assert sorted(schema["properties"]) == [
            "core_km",
            "lat",
            "lon",
            "name",
            "ring_km",
            "weather_mix",
            "weather_profile",
        ]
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
        # The engine's own words reach the assistant, not only "Error executing tool".
        text = " ".join(getattr(c, "text", "") for c in missing.content)
        assert "Why: The map is not in the library" in text, text

    assert (library / "maps" / "san-diego-ca" / "recipe.json").is_file()


async def test_read_only_mode_hides_writing_tools(tmp_path: Path) -> None:
    async with Client(server(tmp_path / "library", "--read-only")) as client:
        names = sorted(tool.name for tool in (await client.list_tools()).tools)
        assert names == [
            "check_build",
            "check_pin_name",
            "compile_mission_dry_run",
            "describe_data_sources",
            "find_game_folders",
            "get_build_status",
            "get_economy",
            "get_finding",
            "get_gameplay",
            "get_map_biome_and_locale",
            "get_map_weather",
            "get_pickup_selection",
            "get_service_selection",
            "get_setup_status",
            "list_building_looks",
            "list_contacts",
            "list_findings",
            "list_gang_zones",
            "list_gangs",
            "list_installed_maps",
            "list_map_markers",
            "list_maps",
            "list_missions",
            "list_name_signs",
            "list_pickup_candidates",
            "list_pickup_kinds",
            "list_pinned_places",
            "list_safe_houses",
            "list_service_candidates",
            "list_services",
            "list_story",
            "list_story_places",
            "list_story_terrain",
            "list_weather_profiles",
            "open_map",
            "read_runtime_log",
            "search_places",
            "suggest_weather",
            "validate_mission",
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
