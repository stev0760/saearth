"""The engine functions exposed as MCP tools.

Kept apart from ``saearth.mcp.server`` so that the rest of the engine can read the
list without importing the MCP SDK."""

from __future__ import annotations

# Engine functions exposed as MCP tools. The list grows as features land.
TOOL_NAMES = (
    "list_maps",
    "open_map",
    "create_map",
    "rename_map",
    "list_findings",
    "get_finding",
    "review_finding",
    "apply_finding_fix",
    "list_services",
    "scan_service_spots",
    "list_service_candidates",
    "get_service_selection",
    "choose_service_spot",
    "move_service_spot",
    "add_service_spot",
    "clear_service_choice",
    "list_pickup_kinds",
    "scan_pickup_spots",
    "list_pickup_candidates",
    "get_pickup_selection",
    "choose_pickup_spot",
    "move_pickup_spot",
    "add_pickup_spot",
    "clear_pickup_choice",
    "get_world_map",
    "get_map_shapes",
    "list_map_markers",
    "list_pinned_places",
    "check_pin_name",
    "add_pinned_place",
    "move_pinned_place",
    "rename_pinned_place",
    "remove_pinned_place",
    "edit_building",
    "remove_building",
    "set_building_model",
    "export_ground_model",
    "check_building_model",
    "list_building_models",
    "edit_road",
    "remove_road",
    "list_name_signs",
    "edit_name_sign",
    "add_name_sign",
    "remove_name_sign",
    "edit_buildings",
    "list_building_looks",
    "remove_prop",
    "remove_kit_item",
    "scan_story_places",
    "list_story_places",
    "scan_story_terrain",
    "list_story_terrain",
    "list_contacts",
    "edit_contact",
    "list_missions",
    "validate_mission",
    "add_mission",
    "edit_mission",
    "remove_mission",
    "compile_mission_dry_run",
    "generate_story",
    "list_story",
    "clear_story",
    "make_different_story",
    "remake_mission",
    "move_mission",
    "list_gangs",
    "list_gang_zones",
    "set_zone_gang",
    "clear_zone_gang",
    "list_weather_profiles",
    "suggest_weather",
    "get_map_weather",
    "set_map_weather",
    "get_setup_status",
    "find_game_folders",
    "set_game_folder",
    "set_work_copy",
    "create_work_copy",
    "install_asi_loader",
    "install_modloader",
    "install_runtime_plugin",
    "build_base_archive",
    "search_places",
    "describe_data_sources",
    "fetch_map_data",
    "check_build",
    "get_map_biome_and_locale",
    "set_build_switches",
    "build_map",
    "get_build_status",
    "install_map",
    "list_installed_maps",
    "activate_map",
    "deactivate_map",
    "read_runtime_log",
    "list_safe_houses",
    "set_house_garage",
    "set_starter_house",
    "add_safe_house",
    "remove_safe_house",
    "get_economy",
    "generate_work",
    "get_gameplay",
    "set_gameplay",
)
"""Left out on purpose, because they need the user's own say:

- Progress transfer and its preview are local app actions on personal saves.

- ``browse_folders``: the app's folder picker; an agent is given paths by its user
  instead of listing the user's folders.
- ``set_place_search_online``: the user's own privacy choice.
- ``download_addon``: downloads and installs third-party programs (ModLoader, an ASI
  loader) into the work copy. The user agrees to each download in the app, after
  seeing the file, its source, licence and size; an agent cannot give that consent.
- ``delete_map``: deletes a map's folder with its hand edits and cannot be undone.
- ``launch_game``: starting the game is the user's act (owner, 2026-11-26:
  "Assistants may copy and install mods into the copy. Not the original"; the
  game is started by the person at the computer).
- ``compare_builds``: a developer's gate that hashes any folders it is given; it reads
  paths outside the library, and an assistant has no use for it (the CLI has it).
- ``remove_installed_map``: frees space by deleting an installed copy; the user's
  own housekeeping (it can be installed again from the library's build).

``rename_map`` is exposed: it only changes the shown name and can be undone."""
