# Spike 60: ready for hand edits through an assistant (MCP), and the next game proof

Date: 2026-11-28, overnight. Lane: scm and the edit front doors. Nothing here was run in
the game. The q60 build and its shot lists are for the game lane.

## For the owner, this morning

Ask an assistant (Claude with the `saearth` MCP server) in plain words. Every change is
an entry in the map's override log, keyed by a stable id. It survives every rebuild and
undo works. Changes show up at the next build.

| You can ask | Example request | Tool(s) |
|---|---|---|
| Pin a teleport spot | "Pin a teleport called rec_center at the Student Recreation Center, facing west." | `add_pinned_place`, `move_pinned_place`, `rename_pinned_place`, `remove_pinned_place` |
| Choose where a shop or service goes | "Make the SCC Student Recreation Center the gym." / "Don't put a Burger Shot at the mall." | `list_service_candidates`, `choose_service_spot` (chosen true or false), `get_service_selection` |
| Move or add a service spot | "Move the Pay 'n' Spray door 10 m east." / "Add a tattoo parlour at this spot." | `move_service_spot`, `add_service_spot`, `clear_service_choice` |
| Choose the safe houses | "Use this house as a safe house." | the `safe_house` service in the service tools |
| Place pickups, collectibles, jumps, hidden cars | "Put a snapshot at the old train station." | `list_pickup_candidates`, `choose_pickup_spot`, `move_pickup_spot`, `add_pickup_spot` |
| **Change a building's height, storeys or kind** (new) | "The Jersey Shore Hospital came out a plain block: make it a hospital." / "The big-box store is too tall: 9 m." | `edit_building` (height_m, levels, building: house, retail, hospital, university, church and so on) |
| **Remove a stray building** (new) | "Remove the duplicate footprint gers:..." | `remove_building` |
| **Change a road** (new for lanes and width) | "That side street is too narrow: 7 m." / "Make Main Street two lanes each way." / "That's not a bridge." | `edit_road` (lanes_forward, lanes_backward, width_m, bridge, tunnel, layer, deck), `remove_road` |
| **Fix a name board** (new) | "The Hangar 2 board should just say 'Hangar 2 Avionics'." / "Make the hospital's board big." / "Move that board 4 m along the wall, 3 m up." | `list_name_signs`, `edit_name_sign` (text, size, along_m, height_m, restore) |
| **Add or remove a name board** (new) | "Put a board saying 'Jersey Shore Hospital' on the hospital." / "Remove the board on the dentist." | `add_name_sign` (text, kind), `remove_name_sign` |
| **Change many buildings at once** (new) | "Make every building in the campus area a university building." (a polygon of map points, or a list of ids) | `edit_buildings` |
| **Choose a building's look** (new) | "Give the old mill the brick mill walls and a metal roof." / "No shopfront on that house." | `list_building_looks`, `edit_building` / `edit_buildings` with facade, roof, shopfront |
| **Remove a single street prop or kit item** (new) | "Remove the lamp post in front of the bar door." | `list_map_markers` layers `props`, `kit`, then `remove_prop`, `remove_kit_item` |
| Review what the build guessed | "What needs a look on Lock Haven? Apply the suggested fix for the flattened bridge." | `list_findings`, `get_finding`, `apply_finding_fix`, `review_finding` |
| Weather | "Make Lock Haven's weather more continental." | `get_map_weather`, `set_map_weather`, `suggest_weather` |
| Build switches | "Turn trains off." / "Switch on the firefighter and taxi jobs and my missions." | `set_build_switches` (forest, shops, pickups, parked vehicles, trains, name signs, ring, land cover, farmland; **new: side_jobs**) |
| Look at the map | "Show me the map around downtown and list the buildings with their ids." / "Where are the mission starts and contacts?" | `get_world_map`, `get_map_shapes`, `list_map_markers` (new layers: name boards, props, kit (these three off by default), story places, contacts, mission starts) |
| Story places and contacts | "Which story places did Lock Haven get? Rename the bartender at the Old Corner Bar to Abe." | `scan_story_places`, `list_story_places`, `list_contacts`, `edit_contact` |
| Write a mission | "Add a delivery mission: Abel at the Old Corner Bar asks me to fetch a crate from Hangar 9 and bring it to Clinton Lanes within 5 minutes, for $750." | `validate_mission`, `add_mission`, `edit_mission`, `remove_mission`, `compile_mission_dry_run`, `list_missions` |
| Build and install | "Build Lock Haven and install it." | `check_build`, `build_map`, `install_map`, `activate_map` (starting the game stays yours) |

**Not possible yet** (in priority order):

1. **Name boards on a different wall.** A board can be moved along its street wall and
   up or down, but not onto another side of the building.
2. **Board pictures or logos.** Boards carry text only, by design (no brand logos).
3. **Plain blocks that stay plain.** If a big store or the hospital is still a plain box
   after `edit_building` with building retail or hospital (or a chosen facade), the facade rules
   refuse that footprint for its size or shape. That is a generator fault to report, not
   an edit.
4. **Adding** trees, props or kit items (only removing them).
5. **Forest trees one by one.** They are built into the ground tiles; a forest stand can
   only be changed through its map data.
6. **Adding roads** (only changing or removing them).
7. **Forcing or refusing a stock stand-in model** for a building.
8. The props and kit marker layers need one new build: their reports (`props.json`,
   `kit.json`) are written from now on. q60a was built before that change.

## What was done

### 1. Start heading

`saearth.scm.minimal` takes `start_heading` (game degrees). It sets the player's heading
(`SET_CHAR_HEADING` on the player's ped) right after the player is made. The pipeline
passes `start_pick.heading_deg`. Left out, the script is byte for byte as before. Test:
`test_start_heading_turns_the_player_after_it_is_made`.

### 2. New edit kinds (implemented, tested)

| Engine function | Layer and op | Applied where | Test |
|---|---|---|---|
| `edit_building` | `buildings` `set`: height_m, levels, building (a value of the class table) | `saearth.generate.building_edits.apply_building_edits`, right after the footprints are cleaned and before any rule runs | `test_map_edits.py` |
| `remove_building` | `buildings` `delete` | already read by the buildings stage | same |
| `edit_road` | `roads` `set`: lanes_forward, lanes_backward, width_m (new), bridge, tunnel, layer, deck | `saearth.generate.road_edits.apply_road_edits` (lanes and width added) | same |
| `remove_road` | `roads` `delete` | already read | same |
| `set_build_switches side_jobs` | recipe setting `side_jobs` | `BuildOptions.from_recipe` | same |

All of them are exposed in the CLI (`saearth edit building|remove-building|road|remove-road`)
and in the MCP tool list.

`side_jobs` is kept out of the app's switch list (`check_build` switches), as the app
lane decided ("until proven in game"). It is reachable through MCP and the CLI so the
owner can build missions today.

Bug fixed on the way: `open_map` crashed on a map folder without a `build` folder.

### 3. The MCP front door, driven end to end

- Method: `python -m saearth mcp` was started over stdio by an MCP client (as a desktop
  client starts it).
- Data: a private library `local/spikes/q60/library`, holding a copy of the Lock Haven
  entry; its cache and catalogue are junctions to `local/library`.
- Tools listed: 71.

Real edits made, one of each kind. Each landed in
`local/spikes/q60/library/maps/lock-haven-pa/edits.jsonl` keyed by its stable id, client
`mcp`:

| seq | Tool | Layer, feature |
|---|---|---|
| 9 | `add_pinned_place` rec_center | `pinned_places` `user:e2dd9aba3ae9265d` |
| 10 | `edit_building` Jersey Shore Hospital, building=hospital | `buildings` `gers:725cf61e-...` |
| 11 | `edit_building` the big-box store, building=retail, height 9 m | `buildings` `gers:749a2076-...` |
| 12 | `edit_road` width 7 m | `roads` `osm:way/1056522280#0` |
| 13 | `edit_contact` Abel Holloway, role bar owner | `story_contacts` `contact:6473cc4e4cd05d58` |
| 14, 15 | `add_mission` Last Orders, Hot Goods | `story_missions` `mission:last_orders`, `mission:hot_goods` |
| 16, 17 | `add_mission` then `remove_mission` Scratch Test | `story_missions` `mission:scratch_test` |
| 18 | `choose_service_spot` the SCC Student Recreation Center as the gym | `service_spots` `gym/osm:way/192560148` |
| 19 | `review_finding` | `findings` `building_dropped:2078d57b2860` |

Also driven:

- `set_map_weather` (recipe), `set_build_switches` with side_jobs (recipe);
- `validate_mission`, `compile_mission_dry_run`: Last Orders 401 bytes, Hot Goods 291
  bytes, both compile;
- `scan_story_places`, `list_contacts`, `list_missions`, `get_finding`,
  `list_map_markers`, `get_map_shapes` (used to find a road edge id),
  `get_service_selection`.

The first tool call used the wrong argument name (`spot_id` for `candidate_id`). The MCP
layer refused it with a validation message, so a client sees the error and retries.

**Survives a rebuild:** see "The q60 build" below.

### 4. The q60 build and shot lists

Build `local/spikes/q60/q60a`:

- Script: `local/spikes/q60/build.sh`. The spike 41 flags plus
  `--side-jobs firefighter,vigilante,paramedic,taxi,missions`, from the private library
  `local/spikes/q60/library`.
- Started 02:15. Exit 0, 1,286 s.
- The tree hash changed during the build. The polish code of part 5 was written after
  the stages it touches had run, so this build has none of it.

The MCP edits survived the rebuild (build log):

- `building edits: 2 applied, orphans []` (the hospital and the big-box store);
- `roads: ... 1 hand edits applied, 0 not` (the 7 m street);
- the Rec Center is gym pick `gym_2` at (-610.9, 211.2);
- the pin `rec_center` is in `saearth-places.txt`;
- both missions compiled: `missions: mission:hot_goods ... 291 bytes`,
  `mission:last_orders ... 401 bytes`.

Side jobs lifted (all four):

- paramedic with the map's 2 hospitals;
- taxi with 29 district destinations and 4 Pay 'n' Spray garages.

`main.scm` (measured with the walker):

- 167,080 bytes; main part 101,296;
- 6 mission blocks (FIRETRU, COPCAR, AMBULAN, TAXIODD, SAEM064, SAEM065);
- progress total 6 (four jobs and two missions);
- the player turned to the starter house's heading, 151.9 degrees, after being made.

Shot lists, in `local/spikes/q60/`. Each one's expected values are in its header, it
starts with `keepscripts`, and it uses `key 2 600`, per the game lane's finding.

| List | What it proves |
|---|---|
| `vigilante.shots.txt` | start from a police car (596), flag and registry 2, a suspect within reach, leaving ends it |
| `paramedic.shots.txt` | start from an ambulance (416), registry 3. The drop-offs in the block are our two hospital picks: (-1682.3, -704.2) and (496.5, -70.8). Loading a patient needs a hand |
| `taxi.shots.txt` | start from a taxi (420), registry 4, the "started" flag set by the launcher. 29 destinations such as "Take me to Flemington." Loading a fare needs a hand or waiting |
| `last_orders.shots.txt` | the on-foot marker at the Old Corner Bar starts registry 64; collect at Hangar 9, deliver at Clinton Lanes inside 300 s; passed flag 26176 set, +$750 |
| `hot_goods.shots.txt` | the marker at KBR Bingo starts registry 65; collect at Four Star Storage gives 2 stars, `wanted 0` clears them; passed flag 26180, +$500 |

These lists were generated by `local/spikes/q60/make_shots.py` from the build itself.

### 5. Name boards, bulk edits, looks, props and kit (implemented after the build)

| Piece | Where | Proof offline |
|---|---|---|
| Board ids: `sign:`, the building's id, a vertical bar, the place id (the building's stable id and the name's source feature, never an order) | `saearth.generate.sign_edits`; written into `signs.json`, which is now kept in the library map's `build/` | `test_polish_edits.py` |
| Layer `name_signs`: `set` text, size, along_m, height_m; `delete`; `add` a board (text, kind) on a building | read by `signs.plan_signs(edits=...)` through `bizfronts.plan_name_signs`; typed text goes through `sign_name` (the same cleaning and font check as map names) | a re-plan: edited text, position and height land; the removed board is gone (reason "removed by hand"); the added board appears on its building; the result is deterministic |
| `edit_buildings`: ids or a polygon, at most 400 buildings | `saearth.api.polish`; the polygon is read from the map's shape tiles | the campus polygon on Lock Haven: 48 buildings, 48 edits. Re-applied to the real 5,688 footprints: 50 applied (with the hospital and the big-box store), 0 orphans |
| Looks: facade, roof, shopfront on/off, limited to the preset's names (`list_building_looks`) | `building_edits.look_overrides`, then `building_style.apply_look_overrides` in `plan_facades` (after the business fronts: a hand choice wins) | test: chosen facade and roof set; a shopfront turned off; others untouched |
| `remove_prop`, `remove_kit_item` | layer `props` (new filter after the props are planned) and `kit` (already read); reports `props.json` and `kit.json` written and kept | test: removal round trip; marker state "removed" |
| Marker layers `name_signs`, `props`, `kit` (off by default), `story_places`, `contacts`, `missions` | `saearth.api.markers` | Lock Haven private copy: 378 boards, 24 story places, 8 contacts, 2 missions |

All are exposed in the CLI (`saearth signs ...`, `saearth edit buildings`, `edit looks`, `edit remove-prop`, `edit remove-kit`)
and in MCP.

Driven through MCP on the private copy:

- `list_building_looks`;
- `edit_name_sign` (the Hangar 2 board's text);
- `add_name_sign` ("Jersey Shore Hospital" on the hospital);
- `remove_name_sign`;
- `edit_buildings` with the campus polygon;
- `list_map_markers` with the new layers.

The edits are in its `edits.jsonl` at seq 20 to 70.

Left for the generator lane:

- the findings test `test_every_kind_the_builder_makes_has_a_plain_title` fails on
  `placements_thinned`, an uncommitted pool-guard finding in `pipeline.py` that is not
  from this lane.

## Follow-up from the in-game run (spike 61)

**The time limit failed late** ("Last Orders": 300 s fired 315 to 345 s after the
collect).

- What our code did:
  - it set the shown timer's variable at the mission start;
  - it let the game count that variable down;
  - it failed when the variable reached 0, checked every frame in the objective loops.
- Why that was late: the game counts a shown timer down by the frame time cut to whole
  milliseconds (gta-reversed `COnscreenTimerEntry::Process`: `(uint32)GetTimeStepInMS()`).
  The clock therefore runs slow, by a few per cent at 60 fps and more at higher frame
  rates (inferred as the cause; it matches the 5 to 15 % seen).
- The fix: the time left is now computed every frame from the game timer, against a
  start taken at the mission start, and written into the variable the clock shows. The
  fail fires when that reaches 0, so the shown clock and the fail are the same number.
- The clock runs from the mission start, not from the collect.
- An idle camera hiding the HUD does not change it.
- Test: `test_time_limit_runs_on_the_game_timer_and_writes_the_shown_clock`.

**Mission start blips** (layout version 3):

- An available mission of our own (not passed, the missions it waits for passed) gets a
  contact-point radar blip at its start: `ADD_SPRITE_BLIP_FOR_CONTACT_POINT`, plain
  sprite.
- The launcher puts it up and takes it down; the handles and shown flags are at 26432
  and 26688.
- The radar hides contact points while any mission runs, as with stock mission starts.
- A mission's start is its contact's place, so the contact's blip is the mission blip.
  A contact with no mission available shows none, as stock contacts do.
- Test: `test_available_missions_have_a_start_blip`.

**Shot lists:** the vigilante list now uses `toblip ... char` (the level-1 suspect is on
foot) and reads the end 65 s after leaving the car (stock "seconds to return"). It was
regenerated in `local/spikes/q60/`.
