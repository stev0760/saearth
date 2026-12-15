# Gaps in the tool and the engine (audit of 2026-12-15)

Read-only audit of the repo at `main` (d098460, generator 40 merged and unreleased,
released 0.9.0). Nothing was built, run or changed; every item below comes from reading
code, git history and the docs. Where an older note says "not done", the code or the log
was checked first. Test maps are named as in `docs/test-places.md`.

How to read the status column: open = checked and not there; partly = some of it exists
(says what); unclear = could not tell from reading (says what was looked at).

## 1. Engine-function coverage

120 functions are registered with `@engine_function` in `engine/src/saearth/api/`.
Reached by the app: 87 (counting those the app reaches by the name the engine hands it:
marker edits and Setup actions, marked). On the command line: 98. Offered as MCP tools:
102 (`mcp/toolnames.py`; the list is hand-kept, withheld ones are named in its closing
note). Not reached by any front door: `build_catalog`, `search_models` (developer-only;
`docs/dev-setup.md` shows calling them through the registry).

How the app was checked: a string search of `app/src` for each name, then the dynamic
paths read by hand: `WorldMap.svelte` calls whatever `edit` descriptor a marker carries
(`api/markers.py`: service and pickup choose/move/clear, pin move/rename/remove, name
sign edit/remove, prop and kit removal, contact and mission edit/remove, safe-house
remove); `Setup.svelte` calls whatever function a setup item names (`api/setup.py`).
The read-only list calls the app does not make (`list_pinned_places`,
`list_service_candidates`, `get_service_selection`, `list_pickup_candidates`,
`get_pickup_selection`, `list_name_signs`, `list_contacts`, `list_story_places`) are
covered in the app by `list_map_markers`.

Not reached by the app, and not a read-only listing (33 in all, minus the eight
listings above): `compare_builds` (developer gate, CLI only), findings (`list_findings`,
`get_finding`, `review_finding`, `apply_finding_fix`), building and road edits
(`edit_building`, `remove_building`, `edit_buildings`, `edit_road`, `remove_road`,
`list_building_looks`), own models (`set_building_model`, `export_ground_model`,
`check_building_model`, `list_building_models`), `add_name_sign`, hand missions
(`add_mission`, `validate_mission`, `compile_mission_dry_run`, `list_missions`),
`scan_story_places` (generate_story calls it itself), `open_map`, `find_game_folders`.

Gaps in the other two doors: not on the command line: the five safe-house functions,
`get_build_status`, `stop_build`, `remove_installed_map`, `get_map_shapes`,
`data_credits`, `set_place_search_online`, `check_pin_name` and others (22 in all; the
table shows each). Not MCP, by decision (named in `toolnames.py`): `browse_folders`,
`set_place_search_online`, `download_addon`, `delete_map`, `launch_game`,
`compare_builds`, `remove_installed_map`. Not MCP and not in that list: `stop_build`,
`data_credits`, `set_library_folder`, `install_silentpatch`, `skip_addon` (the last three
are Setup actions an assistant cannot be asked to take; undocumented in the note), and
the app-only helpers `area_overlay`, `describe_weather_mix`, `describe_assistant_access`,
`ping`.

The CLI also has a command `analyze` that prints "not implemented yet"
(`cli/main.py:79`; the package `saearth/analyze` is a docstring only).

Table (App: yes = a string search found it or the app reaches it by name from the
engine; CLI and MCP: by name in `cli/main.py` and `mcp/toolnames.py`):

| Function | Module | App | CLI | MCP |
|---|---|---|---|---|
| area_overlay | areas | yes | - | - |
| describe_assistant_access | assistant | yes | - | - |
| activate_map | build | yes | yes | yes |
| build_map | build | yes | yes | yes |
| check_build | build | yes | yes | yes |
| compare_builds | build | - | yes | - |
| deactivate_map | build | yes | yes | yes |
| get_build_status | build | yes | - | yes |
| get_map_biome_and_locale | build | yes | yes | yes |
| install_map | build | yes | yes | yes |
| launch_game | build | yes | yes | - |
| list_installed_maps | build | yes | yes | yes |
| read_runtime_log | build | yes | yes | yes |
| remove_installed_map | build | yes | - | - |
| set_build_switches | build | yes | yes | yes |
| stop_build | build | yes | - | - |
| build_catalog | catalog | - | - | - |
| search_models | catalog | - | - | - |
| generate_work | economy | yes | yes | yes |
| get_economy | economy | yes | yes | yes |
| apply_finding_fix | findings | - | yes | yes |
| get_finding | findings | - | yes | yes |
| list_findings | findings | - | yes | yes |
| review_finding | findings | - | yes | yes |
| clear_zone_gang | gangs | yes | yes | yes |
| list_gang_zones | gangs | yes | yes | yes |
| list_gangs | gangs | yes | yes | yes |
| set_zone_gang | gangs | yes | yes | yes |
| check_building_model | groundmodel | - | yes | yes |
| export_ground_model | groundmodel | - | yes | yes |
| list_building_models | groundmodel | - | yes | yes |
| add_safe_house | houses | yes | - | yes |
| list_safe_houses | houses | yes | - | yes |
| remove_safe_house | houses | yes (marker edit) | - | yes |
| set_house_garage | houses | yes | - | yes |
| set_starter_house | houses | yes | - | yes |
| data_credits | mapdata | yes | - | - |
| describe_data_sources | mapdata | yes | yes | yes |
| fetch_map_data | mapdata | yes | yes | yes |
| search_places | mapdata | yes | yes | yes |
| edit_building | mapedits | - | yes | yes |
| edit_road | mapedits | - | yes | yes |
| remove_building | mapedits | - | yes | yes |
| remove_road | mapedits | - | yes | yes |
| set_building_model | mapedits | - | yes | yes |
| create_map | maps | yes | yes | yes |
| delete_map | maps | yes | yes | - |
| list_maps | maps | yes | yes | yes |
| open_map | maps | - | yes | yes |
| ping | maps | yes (handshake) | - | - |
| rename_map | maps | yes | yes | yes |
| list_map_markers | markers | yes | yes | yes |
| add_pickup_spot | pickups | yes | yes | yes |
| choose_pickup_spot | pickups | yes (marker edit) | yes | yes |
| clear_pickup_choice | pickups | yes (marker edit) | yes | yes |
| get_pickup_selection | pickups | - | yes | yes |
| list_pickup_candidates | pickups | - | yes | yes |
| list_pickup_kinds | pickups | yes | yes | yes |
| move_pickup_spot | pickups | yes (marker edit) | yes | yes |
| scan_pickup_spots | pickups | yes | yes | yes |
| add_pinned_place | pins | yes | yes | yes |
| check_pin_name | pins | yes | - | yes |
| list_pinned_places | pins | - | yes | yes |
| move_pinned_place | pins | yes (marker edit) | yes | yes |
| remove_pinned_place | pins | yes (marker edit) | yes | yes |
| rename_pinned_place | pins | yes (marker edit) | yes | yes |
| add_name_sign | polish | - | yes | yes |
| edit_buildings | polish | - | yes | yes |
| edit_name_sign | polish | yes (marker edit) | yes | yes |
| list_building_looks | polish | - | yes | yes |
| list_name_signs | polish | - | yes | yes |
| remove_kit_item | polish | yes (marker edit) | yes | yes |
| remove_name_sign | polish | yes (marker edit) | yes | yes |
| remove_prop | polish | yes (marker edit) | yes | yes |
| add_service_spot | services | yes | yes | yes |
| choose_service_spot | services | yes (marker edit) | yes | yes |
| clear_service_choice | services | yes (marker edit) | yes | yes |
| get_service_selection | services | - | yes | yes |
| list_service_candidates | services | - | yes | yes |
| list_services | services | yes | yes | yes |
| move_service_spot | services | yes (marker edit) | yes | yes |
| scan_service_spots | services | yes | yes | yes |
| browse_folders | setup | yes | - | - |
| build_base_archive | setup | yes (Setup action) | yes | yes |
| create_work_copy | setup | yes | yes | yes |
| download_addon | setup | yes | yes | - |
| find_game_folders | setup | - | yes | yes |
| get_setup_status | setup | yes | yes | yes |
| install_asi_loader | setup | yes (Setup action) | yes | yes |
| install_modloader | setup | yes (Setup action) | yes | yes |
| install_runtime_plugin | setup | yes (Setup action) | yes | yes |
| install_silentpatch | setup | yes (Setup action) | - | - |
| set_game_folder | setup | yes | yes | yes |
| set_library_folder | setup | yes (Setup action) | - | - |
| set_place_search_online | setup | yes | - | - |
| set_work_copy | setup | yes (Setup action) | yes | yes |
| skip_addon | setup | yes (Setup action) | - | - |
| add_mission | story | - | yes | yes |
| compile_mission_dry_run | story | - | yes | yes |
| edit_mission | story | yes | yes | yes |
| list_missions | story | - | yes | yes |
| remove_mission | story | yes | yes | yes |
| validate_mission | story | - | yes | yes |
| clear_story | storygen | yes | yes | yes |
| generate_story | storygen | yes | yes | yes |
| list_story | storygen | yes | yes | yes |
| make_different_story | storygen | yes | yes | yes |
| move_mission | storygen | yes | yes | yes |
| remake_mission | storygen | yes | yes | yes |
| edit_contact | storyplaces | yes (marker edit) | yes | yes |
| list_contacts | storyplaces | - | yes | yes |
| list_story_places | storyplaces | - | yes | yes |
| scan_story_places | storyplaces | - | yes | yes |
| describe_weather_mix | weather | yes | - | - |
| get_map_weather | weather | yes | yes | yes |
| list_weather_profiles | weather | yes | yes | yes |
| set_map_weather | weather | yes | yes | yes |
| suggest_weather | weather | yes | yes | yes |
| get_map_shapes | worldmap | yes | - | yes |
| get_world_map | worldmap | yes | yes | yes |
120 [87, 98, 102]

## 2. Gap items

Columns: item; what is missing or wrong; source; status; size and why; needs the owner
(decision, which).

### 2.1 The desktop app

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision |
|---|---|---|---|---|---|---|
| A1 | Build panel says every new build starts a new game | `BuildPanel.svelte` lines 609, 712 and 885 say a new build always starts from a new game. `check_build` already returns `rebuild.saves.carry_over` (yes, no, maybe, with a sentence) from `rebuildplan.save_outlook`, but `RebuildPlan` in `types.ts` has no `saves` field and no component reads it. `KNOWN_ISSUES.md` ("Saves do not carry over a rebuild") says the same. PLAN agreed: "the app says when an edit will start a new save". | PLAN "Rebuilding only what an edit touches"; `api/build.py:220-279`; `build/rebuildplan.py:219` | open (engine side done 0970851) | small: read one field and show its sentence | no |
| A2 | Stored work size not shown, no way to free it | PLAN agreed "show its size in the app before the release". The engine sends `rebuild.stored_bytes` (`runner.py:515`); `BuildPanel.svelte` never shows it. No engine function removes a map's stored work or tile store (about 1.5 GB world plus about 1 GB tiles a map, spike 105, 109), only `remove_installed_map`. | PLAN same section; STATUS "Edits"; `types.ts:372` | open | small to show; medium to add a "free the stored work" function and button (it makes the next build full) | yes: should the app offer to delete stored work |
| A3 | Hand editing in the app stops at markers | The app cannot edit a building or road (height, storeys, value, bridge, lanes, remove), pick a wall set or shopfront for many buildings, set or check an own model, add a name board to a building, add or validate a hand mission, or review and fix a finding. These exist only through MCP and CLI. The app shows findings as a count and a map layer but has no review or fix. Decision 0017 says so for models ("no view or button for this yet"). | coverage table; decision 0017 "Not yet"; `BuildPanel.svelte:756` | open | large: building and road selection and forms, a findings review view | yes: which of these are for app users and which stay assistant-only (PLAN 2026-11-28 names assistant users as a separate kind) |
| A4 | Zone names cannot be edited | STATUS "Not built yet": zone names to be hand-editable keyed on the stable district id (`zone:osm:...`). No engine function, no override layer, nothing in app, CLI or MCP. | STATUS "Not built yet" line 496; grep of `api/` | open (verified) | medium: a layer, a function, the zone writer reading it, an app field | no (agreed in principle) |
| A5 | Several recipe settings have no switch anywhere | `start_money`, `weapon_tiers`, `streaming_memory_mb` and `far_clip_m` are read from the recipe (`build/options.py`, `scm/settings`) but no engine function sets them and the app has no field; `set_build_switches` lacks them. STATUS names `lane_mirror` as "not in the app" (the setting no longer exists: `options.py` says it was dropped when the mirror became the left-hand route). A user or modder must edit `recipe.json` by hand. | `build/options.py:278-300`; `api/build.py:335`; spike 20 | open | small each | no |
| A6 | Gang editor hard to find | Folded section "Gangs and their districts" under the Build panel, shut by default; the owner did not know it existed. | PLAN "Decisions waiting" and goal B | open | small | yes: whether it needs to be easier to find |
| A7 | Content security policy still null | Decision 0005 placeholder 4: "tighten it once the basemap source is fixed". The basemap was settled on 2026-11-30 (decision 0008 addendum). `tauri.conf.json` still has `"csp": null`. | decision 0005; `app/src-tauri/tauri.conf.json:25` | open | small to medium: tighten, then test the map tiles, fonts and the engine WebSocket | no |
| A8 | Assistant edits do not show in an open panel | Select the map again to see a change made by an assistant. | KNOWN_ISSUES "The app and builds"; PLAN "The assistant (MCP) connection" (the library list refreshes on window focus; the folds do not) | open | medium: a change signal from the engine to the app | no |
| A9 | Library screen is a stand-in | Decision 0005 placeholder 3: a grid of cards with thumbnails and ratings was designed; no thumbnail or site-analysis code exists (`saearth/analyze` is empty; "how well will this place play" is parked). I did not read the current Library screen line by line. | decision 0005; PLAN "Parked: Tool" | unclear (no thumbnails found by search of `+page.svelte`) | large (the report) / small (thumbnails from `get_world_map`) | yes: is the card grid still wanted |
| A10 | Biome label says "not tested in game yet" while the user page says each was seen | The app marks arid, boreal, mediterranean and tropical-savanna from `data/biomes/biomes.txt` (`tested=no`); `KNOWN_ISSUES.md` says each has been seen in game. | `BuildPanel.svelte:939`; `biomes.txt`; KNOWN_ISSUES | open | small | yes: PLAN lists "what `tested=` means in `biomes.txt`" as waiting for him |
| A11 | Recipe file written without a lock or an atomic rename | A change by the app and one by an assistant at the same moment can lose one. PLAN found it on 2026-11-28 and fixed only the override log's lock. `Recipe.save` is a plain `write_text`; also a crash mid-write can leave a half recipe. | PLAN "The assistant (MCP) connection" ("Still open"); `library/recipe.py:88` | open (verified) | small | no |
| A12 | Command line gaps and a stub | No CLI for safe houses (five functions), build status, stop, `get_map_shapes`, `data_credits`; `analyze` is a stub that exits "not implemented". CLAUDE.md says every function has three front doors. | coverage table; `cli/main.py:79` | open | small each | no |

### 2.2 The modder path (custom edits through the released tool and MCP alone)

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision |
|---|---|---|---|---|---|---|
| M1 | The isolated modder test was never run | PLAN: a modder's agent with only a 3D program and the released tool's MCP connection, on another map. Its stated blocker (a release carrying the four model tools) is gone: 0.8.7 and 0.9.0 carry them (CHANGELOG 0.8.7). The owner "has ideas for it". Until it runs, "everything a model must meet is in the tool descriptions" (decision 0017) is a claim, not a result. | PLAN "Open after the session of 2026-12-12", custom models; decision 0017 | open | medium: a session and a write-up | yes: when, and on which map |
| M2 | A modder cannot add things, only change or remove | MCP can add name boards, safe houses, service and pickup spots, pins and missions. It cannot add a building, a road, a prop or kit item (only `remove_prop`, `remove_kit_item`), place a model anywhere (free placement), or put one model over several buildings. | `toolnames.py`; decision 0017 "Not yet" | open | large: new override layers, generators that read them, stable ids | yes: how far custom placement goes |
| M3 | Own textures and ready-made DFF, TXD, COL are not taken | Models use stock texture names only. Decision 0007 says images and game-format files are accepted in principle, "not built". | decisions 0007, 0017 | open | large: converters, TXD writer for user images, limits | yes: 0007 and 0017 "to confirm" items, and whether textures are wanted |
| M4 | Custom-model rough edges | (a) Build log gives a model's floor in map heights, `check_building_model` in game heights: "make them one" (not found fixed; unclear). (b) `export_ground_model` takes at most a 1 km box; a model outside it is made blind. (c) Doors, door walks, stairs and collision of models never walked in game. (d) a few stray ground triangles outside the outlines (8 a side, later 4) not looked into. (e) A model building gets no shop front or name board. (f) `set_building_model` without a file also clears `height_m`. (g) A user model is listed under "stock stand-in" findings. | PLAN custom models; decision 0017 "Not yet"; spike 101 run 7-8 | open / unclear for (a) | medium in all, each small | no |
| M5 | Withheld tools a modder may still need | `compare_builds` (to check an edit changed only what was meant) is CLI only; `launch_game` is withheld by owner rule (correct); `delete_map` withheld. A modder with only MCP cannot compare two builds or free space. | `toolnames.py` closing note | open, partly by design | small | yes for `compare_builds`: an assistant version limited to the library? |
| M6 | The assistant's instruction text is at its cap | `INSTRUCTIONS` is 3,993 of 4,000 characters (Claude Code cuts at 4,096); a test enforces it. Any new tool group needs text removed first. | `mcp/server.py`; `tests/test_mcp_tools.py:97` | open | small now, grows with each tool | no |
| M7 | Recipe-only settings and zone names | A5 and A4 also block a modder: start money, weapon tiers, zone names. | see A4, A5 | open | see there | no |
| M8 | Sharing recipes plus edits has no function | CLAUDE rule 3 says users share recipes plus edits. There is no export or import of a recipe, override log and `assets/` folder; models are kept by content hash in `assets/` (decision 0017: "Sharing a map must carry the map's assets folder", marked not built). A map found in the game copy cannot be brought back (KNOWN_ISSUES). Recipes have no format version (see R8). | CLAUDE.md rule 3; decision 0017; KNOWN_ISSUES; grep of `api/` | open | medium: a bundle format, import with id handling | yes: bundle format and what it carries |

### 2.3 The build system

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision |
|---|---|---|---|---|---|---|
| B1 | Incremental plan step 3: typed stage boundaries and "unchanged output ends the rebuild" | Agreed by the owner ("Agreed with the proposal. Go"); no commit since (log search for stage boundaries, early stop). Spike 109 measured 35 to 50 s of stages that run after an edit though their output does not change. Estimates: about 180 s (building edit) and 110 s (prop removal) on Lock Haven. | PLAN "Rebuilding only what an edit touches" step 3; STATUS 12-15 | open (agreed, not started) | large: stage inputs and outputs typed, per-stage change test | no (agreed) |
| B2 | Step 4: per region or per building, edits in seconds | Deferred by the owner 2026-12-14. Changes output, so a generator bump; needs props and kit per region, buildings and streetscape per building. | PLAN same; spike 109 end | open (deferred) | large | yes: when to take it up |
| B3 | Road, junction, rail, bank edits and removing a building are still full builds | They change the grading, so by nature whole-map. A user editing a street waits for a full build (Lock Haven about 4 minutes, a dense city 10 to 15). | KNOWN_ISSUES; STATUS 12-15; spike 106 | open | large (a local re-grade is new generation work) | yes together with B2 |
| B4 | Side items agreed with the plan | (a) stable model ids per tile "after step 2": unclear whether done (tile store exists, spike 109; did not find a note on model ids). (b) fixed atlas per preset: decided at step 3. (c) "app shows what will be rebuilt and an estimate": done (`BuildPanel.svelte:595`). (d) "app says when an edit starts a new save": not done (A1). (e) "show stored size": not done (A2). | PLAN "Agreed with it" paragraph | partly | small to medium | no |
| B5 | Save upgrader | Deferred until after the speed work; nothing designed. A save is per map and per build id (`saearth-saves/<map>/<build>/`); any change to script, data, placements or zone files makes a new save folder. First task named by the owner: list what a save holds that a rebuild moves (mission numbers and flags, player place, owned houses, collectibles, zone holders, parked cars). The owner expects it to be complex and possibly unstable. | PLAN "The owner's word of 2026-12-13"; KNOWN_ISSUES | open (deferred) | large: reverse engineering the save format, mapping old to new ids | yes: it is now "after the Rust work" on his list; is it next |
| B6 | Maps are 6 x 6 km only | `check_build` refuses a smaller box; a larger world is "research first, no scale shrinking". Recipes allow `core_km` up to the maximum but any value but 6 is refused at build. | STATUS "Not built yet"; `api/build.py:189`, `build/runner.py:249`; PLAN Parked | open (verified) | large for larger; small for "smaller than 6 km" | yes: whether smaller boxes are wanted |
| B7 | Memory with many worker processes not stated or measured | A single process peaked at 3.6 GB (Lock Haven) and 5.7 GB (dense city) before the pools; workers default to the core count up to a cap (`_platform.build_workers`). Nothing says how much RAM a build needs now, or that it falls back on a low-memory PC. No RAM figure in README or `package-readme.txt`. | PLAN "Rust work: the first measurements"; `_platform.py:369` | unclear (not measured in the records) | small to measure; medium if a limit by memory is added | yes: a stated minimum |
| B8 | Disk use of stored work vs the stated space | README says "1 to 3.5 GB per map". The stored world (about 1.5 GB), tile store (about 1 GB) and built map (about 0.8 GB) and its install copy add up to the top of that or past it; `check_build`'s space test counts only `BUILD_BYTES` (800 MB) plus spare. | `runner.py:58,388`; spikes 70, 109; README line 76 | unclear (sizes from different maps) | small | no |
| B9 | Native module scope | `engine/native` now holds the encoder, terrain, water and cover loops, but its Cargo description says "the DXT texture encoder" and the Python fallbacks are kept. The three native test files skip when the module is missing. The module is Windows- and Linux-tested in CI by unit gates only; the output-hash gates (decision 0018) are run by hand on frozen copies. | `engine/native/Cargo.toml`; `tests/test_native_*.py`; decision 0018 | partly | small (text) / medium (an automated hash gate needs game files, which CI cannot have) | no |
| B10 | A real sleep and wake test | A build is meant to survive the app's connection dropping (spike 70, a9dbee3). "Not tested with a real sleep and wake." Closing the app stops the build by decision (KNOWN_ISSUES). | PLAN "Next build job" | unclear | small | no |

### 2.4 Tech debt

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision |
|---|---|---|---|---|---|---|
| T1 | Untyped build glue | mypy skips `saearth.build.glue.*` (about 14,500 lines), `build/pipeline.py` (4,386 lines) and `build/terrain.py` (904): `ignore_errors = true`. Only `tilework` and the entry points are typed. Computing and writing are still mixed in places, against CLAUDE rule 6. The typing was named "follow-up work" at the move on 2026-11-26. | `engine/pyproject.toml` overrides; STATUS "Not built yet" | open | large | no |
| T2 | `build/pipeline.py` is 4,386 lines | One file runs the stages in order and holds much of their code. The tiles stage was moved out (`tilework.py`, `buildingwork.py`, `streetwork.py`, `stages.py`); the rest not. It is also where the car-park branch conflicts (PLAN). | line count; PLAN "Open after 2026-12-12" | open | large | no |
| T3 | Empty packages | `saearth/analyze` (site metrics, suitability report) and `saearth/preflight` (budget and limit validator) are docstrings only. The build's own preflight lives in `build/runner.py`. | the two `__init__.py` files; CLI `analyze` | open | small to remove or rename; large to build the report | yes: build the "how well will this play" report or drop the stub |
| T4 | Tests that skip, and what they wait on | About 30 skip sites in 25 files. Network tests (OSM, Overture, DEM, roads, water, zones, parking, props, kit, place search, TLS) wait on `SAEARTH_NETWORK_TESTS`; game-file tests (`test_cemetery`, `test_groundlook`, `test_knock_over_signs`, `test_scm_missions`, `test_scm_economy`, parking, props, `conftest`) wait on `SAEARTH_SA_INSTALL`; native tests on the module. CI sets none of the first two, so the real `main.scm` compile checks and the network paths never run in CI. | `grep` of `engine/tests` | open (by design, rule 1) | medium: a nightly network job is possible; game-file tests cannot be in public CI | yes: a scheduled network-test job? |
| T5 | No end-to-end build test in CI | No test builds a map: the golden recipes are only parsed (`test_recipe.py`). Build equality is checked by hand (`tools/spikes/outhash.py`, `incremental_gate.py`, `compare_builds`) on frozen copies with the owner's game. A regression in a stage shows only at the next hand build. | decision 0018; `engine/tests/` | open | medium: a small synthetic-world build with no game files | yes: acceptable to build one from synthetic data |
| T6 | App has no tests, plugin has no tests | `app/` has only `svelte-check` and `pnpm build` (CI); no component or end-to-end test. The Rust app shell is compiled only at release, never in CI (`ci.yml` app job is ubuntu with pnpm only). `plugin/` (C++) has no tests, only in-game runs. | `ci.yml`; `app/package.json`; `plugin/` | open | medium each | no |
| T7 | No TODO or FIXME notes in code | A search of engine, native, app, shell, plugin and tools found none. Open work is kept in PLAN and spikes only. | grep | n/a (a finding, not a gap) | | |
| T8 | Decisions still marked proposed or not built | 0017 (custom models): "proposed", with four items approved and four "to confirm" (floor contract, where files live, tool name, limits). 0007: "accepted in principle; not built" (the .glb slice shipped under 0017, textures and game-format files did not). 0003 (terrain library): "to be confirmed when terrain work starts"; no code or dependency refers to pydelatin now, so it is moot or its outcome is unrecorded. 0005: items 3 and 4 open (A7, A9). 0011: loader choice "still needs the in-game check"; unclear whether it was done. 0016 leaves open whether a release should check for a newer SilentPatch. | `docs/decisions/` headers | open | small | yes: confirm or amend 0017 and 0007; retire 0003 |
| T9 | Agent worktrees and branches left | 37 worktrees and 33 branches in the repo, many `worktree-agent-*`. One must stay (the car-park step 2, `agent-a2948763a03c6813d`, commit `20280b0`) and the PLAN says the rest are removed when that work is taken out. | `git worktree list`; PLAN "Housekeeping" | open | small, but must not remove the car-park one | yes: when to clean |
| T10 | Local-only backups | Two pre-scrub history bundles in `local/` (never pushed): delete or keep. | PLAN "Decisions waiting" | open (not rechecked) | small | yes |

### 2.5 Release and platforms

| ID | Item | What is missing or wrong | Source | Status | Size | Owner decision |
|---|---|---|---|---|---|---|
| R1 | Release workflow from a tag since the Rust step | The tag run of 0.9.0 failed on a workflow mistake; the zip came from a run started by hand on `main` at cc2b056 (differs from the tag only in the two workflow files) and was attached by hand. The next tag is the first real test. | STATUS 12-15; `docs/release.md` | open | small | no |
| R2 | The 0.9.0 zip started | Not downloaded and started. (Earlier zips of 0.8.x were started: engine version and handshake.) | STATUS "Not verified"; release.md | open | small | no |
| R3 | Frozen engine running a pooled build | The package smoke test reads the version and the rule tables only (release.md step 5). The package step did run for 0.9.0 (that is how the zip was made), but nothing checks that the frozen engine's worker processes start (spawn plus `freeze_support` in `package_entry.py`). STATUS and PLAN list "the package step since the worker pools" as unverified; the zip existing shows the step ran, not that a pooled build works inside it. | `tools/package.py`; `package_entry.py:24`; release.md | partly | small: run one build from the unpacked zip | no |
| R4 | A build stopped from the app with workers running | Unit test only (`test_tilework.py:171`, a stop request stops the pool). Not tried from the app with a real pool. | STATUS; PLAN | partly | small | no |
| R5 | Linux: app and a native-module map build | CI builds and tests the native module on Linux (STATUS and BUILDING.md; `ci.yml`). Not done: a map built with it on Linux, the desktop app on Linux, the pool on Linux for a real build. The plugin, the game and the packaged app are Windows only (rule: plugin Windows only). | STATUS "Not built yet"; BUILDING.md section Linux | partly | medium (the app on Linux needs a Tauri build and a packaging path) | yes: is Linux for the app a goal, or the engine and MCP only |
| R6 | First-run setup from nothing | Not clicked through on a computer that never had developer tools. A tester's 0.7.7 downloads failed (spike 78; fixed in 0.7.8, not retested there). The owner ran the packaged app on two computers. | release.md "Not proven" | open | medium: needs a clean machine or VM and a person | no |
| R7 | Updating from an older version | Each version is a new folder to unzip; the old folder can be deleted; maps (`%LOCALAPPDATA%\saearth`) and settings (`%APPDATA%\saearth`) stay. Consequences with no handling found: the assistant connection must be set again after every update (the path changes; PLAN "A. MCP test"); a map built by an older generator is "out of date" and must be rebuilt, losing its saves; the plugin in the game copy is updated by Setup. No in-app update check or notice. | release.md; PLAN goal A; KNOWN_ISSUES | open | medium: a stable launcher path for MCP; an update note in the app | yes: an update check, and whether a stable path for MCP is wanted |
| R8 | No format version on recipes or the library | `Recipe` has `extra="forbid"` and no format version; the override log has a version and a migration table (`edits/migrations.py`, empty today). A recipe from a newer version, or one with a setting key a later version removes, fails to load. Rule 3 makes recipes the thing users share. | `library/recipe.py:22`; `edits/migrations.py` | open | small to medium | yes: how recipes are versioned before they are shared |
| R9 | Licences and notices | (a) The elevation licence text "was not re-read" and has no decision note (NOTICE.md; PLAN). (b) `THIRD-PARTY-LICENSES.txt` is made from Python packages and the native crates; Tauri's crates and the JavaScript packages bundled in the app (Svelte, MapLibre GL, BSD-3 which asks for its notice) are named in NOTICE.md without their texts. Not checked whether the zip carries them another way. (c) The app is unsigned (SmartScreen); no installer by owner's choice. | `NOTICE.md:32,44-45`; `tools/package.py:256`; release.md | open / unclear for (b) | small (a, b), medium plus cost for signing | yes: elevation licence note; code signing |
| R10 | System requirements | README and `package-readme.txt` give disk and WebView2 but no RAM or CPU figure, and times are only from a 24-core PC ("no figure is promised"). | README line 74-77; B7 | open | small | no |

### 2.6 Documentation state

| ID | Item | What is stale or contradictory | Source | Status | Size | Owner decision |
|---|---|---|---|---|---|---|
| D1 | CLAUDE.md is out of date | Commands: no `native`, `lint` or `typecheck` tasks of `tools/dev.py`. Layout: no `engine/native` (Rust module), no `docs/story-writing.md`; `data/` is described as "curated tags and presets" but holds biomes, locales, kit tables, story, textures, weather, fonts, services, pickups. CLI list names `pins`, `weather`, `setup`, `places`, `maps` but not `edit`, `signs`, `story`, `gangs`, `economy`, `worldmap`, `services`, `pickups`, `findings`, `style`, `compare`, `serve`, `mcp`. The rule that tools run "inside .venv" is right. Not edited (read-only audit). | CLAUDE.md vs `dev.py` and `cli/main.py` | open | small | no |
| D2 | Spike index is missing 60 spikes | `docs/spikes/README.md` has rows for 50 of 110 spikes. Missing: 30 to 34, 36, 39, 40, 43, 44, 47, 52, 53, 55, 59, 61, 62, 64, 66 to 106 and 108. STATUS points to it for "what was run and seen". | `docs/spikes/README.md` vs the folder | open | small | no |
| D3 | KNOWN_ISSUES saves line | "A map built again starts from a new game" is correct only for most edits; an edit that changes only scripts can keep saves (A1). Also states each of four biomes "has been seen in game" while the data says `tested=no` (A10). | KNOWN_ISSUES; `rebuildplan.py` | open | small | yes for the biome wording (A10) |
| D4 | STATUS and BUILDING disagree on Linux | STATUS "Not built yet" says the native module and worker processes have not been tried on Linux; BUILDING.md says CI builds the module there since 0.9.0 and only a map build is untried. | STATUS line ~503; BUILDING.md 111-116 | open | small | no |
| D5 | Release doc vs practice | `docs/release.md` says a tag makes a draft and the owner publishes it; 0.9.0 was published as a pre-release by hand with a zip attached by hand. Its "Not proven" list and STATUS "Not verified" use different words for the same items. The frozen-engine timings in it are from 0.7.0. | release.md | open | small | no |
| D6 | PLAN "Decisions waiting on the owner (updated 2026-12-05)" | Ten days old; mixes items since done (0.8.0 draft was superseded) and still open ones; "whether small changes that do not move the script should keep the saves" is partly answered by `save_outlook`. It is the one page that should list what waits on him. | PLAN line 2017 | open | small | no |
| D7 | PLAN "Now" is a changelog | Newest note first, running to line 182, with state of 0.8.x mixed in; the entries at the end say "Not verified" lists that differ from STATUS (for example "native module on Linux outside CI"). | PLAN lines 21-182 | open | small | no |
| D8 | Cargo description of the native module | `engine/native/Cargo.toml` still says "the DXT texture encoder" only. | file | open | small | no |
| D9 | Decision 0003 and 0005 text | See T8. | decisions | open | small | yes (T8) |
| D10 | Spike 60 results | PLAN goal A: spike 60 has no results from the owner; the MCP test with him is still open. `docs/spikes/60-mcp-readiness.md` has had only scrubs since 0.6.1; later MCP work is in spike 79. | PLAN goal A | open | small | yes (the test is his to schedule) |

## 3. Decisions waiting on the owner (this area)

1. Should the app offer to free a map's stored work (the world and tile store, about 2.5 GB), and should it show the size before a build?
2. Which hand edits belong in the app (building and road edits, models, findings fixes, hand missions) and which stay with the assistant connection?
3. How far does custom placement go: add a building, a road, a prop or a model anywhere, own textures, game-format files (decisions 0007 and 0017 "to confirm")?
4. When should the isolated modder test run, and on which map?
5. Is a save upgrader next, now the speed work is out, and what is its first deliverable (the list of what a save holds)?
6. Do builds per region or per building (step 4), and local re-grading for road edits, come back, and when?
7. Are maps smaller than 6 x 6 km wanted, and should a larger world get research now?
8. Is Linux a target for the app, or the engine, CLI and MCP only?
9. What does `tested=` in `biomes.txt` mean, so the app label and the user page agree?
10. Should the gang editor be easier to find?
11. How do recipes get a format version before they are shared, and what is the bundle for sharing a recipe plus edits and models?
12. Should a stable launcher path for the assistant connection and an update check exist, so the connection survives a new version folder?
13. Is the "how well will this place play" report wanted, or should the `analyze` stub and the empty `analyze` and `preflight` packages go?
14. Should the elevation licence get a decision note, and is code signing wanted?
15. Should a scheduled job run the network tests, and may a small synthetic-world build test be added to CI?
16. When may the old agent worktrees and branches be cleaned (keeping the car-park one)? Delete or keep the two history bundles in `local/`?
17. Should `compare_builds` be given to assistants (library-limited)?

## 4. Closed since it was noted

Older notes that call these open; verified done.

- Incremental plan step 1 (two more stored cuts, hash only changed files, install copies only changed files): done (172a3db, 92c92fd; spike 105, 106; `tests/test_incremental.py`).
- Incremental plan step 2 (a tile stored by the hash of its own inputs): done (`build/tilestore.py`, `tests/test_tilestore.py`, spike 109).
- Several cores: tiles, buildings meshes, streetscape runs on worker processes (`workpool.py`, `tilework.py`, `buildingwork.py`, `streetwork.py`); tests show the pool and one process give the same result.
- "The app shows what will be rebuilt and an estimate before a build": done (`BuildPanel.svelte:595`, `check_build.rebuild`).
- "A build survives an interruption" (PLAN "Next build job"): done in a9dbee3 (spike 70); only the real sleep and wake test is missing (B10).
- The native module in CI on Linux and Windows: `ci.yml` builds it and fails if the encoder is not native.
- "A modder test needs a release with the model tools": 0.8.7 and 0.9.0 carry them.
- "The two local scripts that import engine internals" for model checks: replaced by `check_building_model` and `export_ground_model` (ac5c938).
- The release sidecar (decision 0005 placeholder 1): the zip ships `engine/saearth.exe` and the app starts it (release.md).
- Safe houses by hand in the app (PLAN "Next app job"): done 2026-11-29 (spike 74).
- A map without its country data silently using the north-eastern US look: the build downloads it (8df404a; CHANGELOG 0.9.0).
- The MCP tool count: "98 tools" in older notes; now 102.
- The assistant's tools in the app: the Assistant screen reads the list from the engine, so it cannot go stale.
- Verified still open (not closed): zone names (A4), 6 x 6 only (B6), recipe write lock (A11), step 3 (B1).

## 5. Historical sections that could move to an archive

STATUS.md (1,166 lines; about three quarters is dated record):

- Keep: the opening paragraph and the first "State on 2026-12-15" note, "Not built yet" (after correcting lines about Linux and builds per region), "Findings that changed the plan", "Known problems", "Decisions made", "Where to find things".
- Purely historical: the older "State on" and "Written on" notes from "State on 2026-12-14" down to "State on 2026-11-30" (lines about 87 to 269); "Where things stood on 2026-11-26 and 27"; "What existed in the repo on 2026-11-26" (its status table is stale: it calls the app shell a stand-in); "The detail pass (owner, 2026-11-25)"; "Owner's play-test of 2026-11-25 evening"; "Plans agreed with the owner on 2026-11-25 night"; "Settled by the owner on 2026-11-26 morning"; "Order of work affirmed by the owner on 2026-11-26"; "Notes from the owner (2026-11-25)"; "Owner's play-test and decisions of 2026-11-26 evening"; "Frame-rate baseline, stock map against Lock Haven (2026-11-27 night)"; "Owner's decisions of 2026-11-27 morning"; "First combined build of the overnight work (2026-11-27)"; "Owner's decisions of 2026-11-27 midday"; "Owner's play-test of 2026-11-27 afternoon"; "Owner's decisions of 2026-11-28 morning".
- Pointer-only, can be dropped: "Next steps" (it says the list moved to PLAN); "Deferred ideas" (not read; check before dropping).
- Reference, move only if wanted: "What 'done' means (owner, 2026-11-25)", "The owner's vision for later stages (2026-11-24)".

PLAN.md (3,007 lines):

- Keep as current: "What this is for", the top of "Now" (generator 40 and what the owner wants next), the two goals A and B, "Rebuilding only what an edit touches", the last paragraphs of "The speed work is 0.9.0", "Decisions waiting on the owner" (after it is refreshed), "Rules that keep this on track", "Parked", "Where things stand", the "Candidate:" sections.
- Purely historical: the dated entries of "Now" below the first block (from "2026-12-15: 0.9.0 ... is tagged" down to "The work of 2026-12-04 and 05", about lines 56 to 182); "The owner's word of 2026-12-13"; "Rust work: the first measurements"; "Next work session: speed, a major version and a Rust rewrite (2026-12-12)"; "Toward an alpha to show"; "Money without cheats ... (plan approved)"; "Decided by the owner on 2026-11-29"; "Release 0.7.0 and the owner's decisions of 2026-11-29"; "Patches from the owner's run of the packaged 0.7.0"; "Retest of 0.7.1 and version 0.7.2"; "Economy and difficulty: the owner's word"; "Biomes and locales (plan approved 2026-12-01)" and "Biome and locale sessions" and "Two new test areas staged" (the tracker holds the state); "Left-hand traffic: prior art and the first look in Ghidra"; "Coasts"; "Release 0.8.0 and the owner's Cork play test"; "Night of 2026-12-02: the play-test queue as general rules"; "Dense city test" with its two subsections; "Next app job" (done); "Next build job" (its own note says it is a record); "Next world-generation job" and "The assistant (MCP) connection, visible in the app" (both look done by their status lines; the MCP one still lists two open items now in A8 and A11, so move those first).
- Mixed, triage before archiving: "Open after the session of 2026-12-12" (its own note says items were not checked off); "Queue for the next work session (from the owner's play test, 2026-11-28)" (about 240 lines; some items fixed in 0.8.1 and later); "Story structure, the way the base game paces it" (direction, reference); "The speed work is 0.9.0" body (record, with numbers the docs quote).

## 6. Not checked

- No build, no game run, no full check run, no Rust or UI build. Nothing tested; all from reading.
- GitHub state (releases, issues, whether the 0.8.0 draft still exists) was not queried.
- The app's Library screen and panels were not read line by line; app reachability is a string search plus the two dynamic paths named in section 1. A function called through a computed name elsewhere could be missed.
- PLAN sections 1083 to 2300 (biomes, locales, the 2026-11-28 queue) were skimmed by heading only; items there outside this area were left to the other audits.
- Whether the story, world-generation or stock-game items in "Open after the session of 2026-12-12" are done was not checked (other agents).
- Whether the elevation licence, the JavaScript licence texts and the MapLibre notice are in the zip another way was not checked (R9b).
- Real sizes of stored work and tile store for the current generator, and memory use with the worker pools, were not measured.
- `engine/native` internals, `plugin/` C++ and the Tauri shell were not reviewed.
- Decision 0011's in-game loader check and decision 0003's outcome could not be traced from the files read.
