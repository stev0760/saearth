# Brick Island Stories: notes for the San Andreas generator

Study of the earlier project (repo: `local/reference/brick-island-stories`, shortened to `BIS/` below; built copy: `E:\Games\BrickIsland`). Read-only study, written 2026-11-24.

Scope and limits of this study:
- The engine fork source is NOT present. `BIS/engine/reVC` is an empty submodule folder, and the repo has one shallow commit (`a4a244a`, release 0.2.0), so there is no commit history to read. Everything about engine changes below is reconstructed from the docs, from forge code comments that cite engine functions, and from the level file in the built copy. I could not read any C++ of the fork.
- The installed copy at `E:\Games\BrickIsland` is a build from 2026-10-16 (files in `bis/` and `data/`). It may differ from repo HEAD (0.2.0).
- Anything marked "background" is my general knowledge of San Andreas formats, not from the repo. Verify before use.

## 1. What the forge is

Sources: `BIS/CLAUDE.md`, `BIS/README.md`, `BIS/forge/pyproject.toml`, `BIS/forge/bis_forge/cli.py`, `BIS/docs/poc/vc-poc-design.md`.

- Pure Python 3.11+ package `bis_forge`, command `bis-forge`. Only runtime dependency: `kaitaistruct`. Everything else is hand-written (stdlib only: no numpy, no PIL, no GDAL). 15,157 lines in `forge/bis_forge/*.py` plus 27 test files with 379 test functions (`forge/tests/`).
- Input: the user's own LEGO Island files (`WORLD.WDB`, `ISLE.SI` and other SI scripts, `LEGO1.DLL` for tables that live in code) and the user's Vice City install. Output: a separate game folder (`build-game --lego --vc --engine --out`, `cli.py` `cmd_build_game`).
- Subcommands: `check`, `inspect-wdb`, `export-gltf`, `build-game`. `build-game` is one long function (`cli.py` line 126 to about 640) that runs the stages in order; there is no stage runner and no intermediate "world model" file between source reading and writers. (The new project's world-model layers and override log have no precedent here.)
- Stages in practice (module names): read WDB and SI (`lego_world.py`, `si.py`, `lego_paths.py`, `isle_script.py`); convert geometry to GTA space (`vc_map.py`); write DFF/TXD (`rw.py`), COL (`col.py`), IMG (`img.py`), IDE/IPL text (`vc_map.py`, `game_folder.py`); water grids (`water.py`); roads, then car paths, pavements, ped paths (`roads.py`, `car_paths.py`, `pavements.py`, `ped_paths.py`); decorations and lights (`decor.py`); vehicles and peds (`vehicle.py`, `ped.py`, `population.py`, `ped_anim.py`, `ifp.py`); zones and text (`areas.py`, `gxt.py`); radar tiles (`radar.py`, `png.py`); pickups and respawns (`sandbox.py`); main script (`scm.py`); assemble the folder (`game_folder.py`).
- Generated parsers: `forge/bis_forge/formats/` comes from isle-portable's CC0 `.ksy` specs through Kaitai (`scripts/gen_parsers.py`); never hand-edited.
- How it is run: `bis-forge build-game ... --out <folder>`, then the folder's `bis.sh` launcher (Linux). A Windows build of the game exists (the installed copy has `reVC.exe`), but `build-game` itself runs on Linux only because the output folder is made of symlinks to the Vice City files (`game_folder.py` docstring). The owner worked on Arch Linux (`BIS/CLAUDE.md`).
- Size of the generated world (installed build, `E:\Games\BrickIsland\bis`): `bis.img` 31.7 MB, `bis.col` 1.34 MB, `bis.ide` 429 lines, `bis.ipl` 8,979 lines holding 499 `inst` lines, 10 `zone` lines, 2 `cull` lines and 8,450 path lines (two `path` sections). The IDE has four `objs` sections, one `peds` and one `2dfx`. Source scene ACT1: 35 visible models, 75 plants, about 49.8k triangles, 52 textures (`BIS/docs/milestones/M0-toolchain.md`). The island is only about 230 to 300 m across (radar square 304 m, `M5-gta-mechanics.md` T5.1), so it is tiny next to a 6 x 6 km SA map and nothing here was tested at that scale.
- Determinism: not claimed anywhere in the docs and never tested as byte-identical, as far as I can see. Supporting evidence only: no `random` import anywhere in `forge/bis_forge`, 71 `sorted(` calls, and a manifest of generated files (`.bis-forge-manifest.json`, `game_folder.py`). Not determined.

## 2. World geometry

Sources: `BIS/docs/poc/vc-poc-design.md` (the best single document), `forge/bis_forge/rw.py`, `col.py`, `img.py`, `vc_map.py`, `water.py`, `docs/spikes/collision.md`, `docs/spikes/scale.md`.

What wrote what (all own code, no third-party writer library):
- DFF and TXD: `rw.py`, written from scratch against librw source. Layout facts that mattered (all VC, `rw.py` docstring): stamp `0x1003FFFF` on every chunk; every Clump, Frame, Geometry, Material, Texture and Atomic needs an Extension chunk even if empty (a missing Clump extension double-frees); the BinMesh PLG is required (nothing in the load path builds meshes and GL3 dereferences the header); triangles on disk are `u16 v1, v0, matId, v2`; geometry flags POSITIONS+TEXTURED+PRELIT+MODULATE, no normals. It also writes skinned peds and multi-frame vehicle clumps (`write_skinned_dff`, `write_clump_dff`).
- TXD: D3D8 native, format C8888 uncompressed, BGRA, one level (no DXT, no mipmaps). VC's world pipe ignores material colour, so colour was baked into prelit vertex colours.
- COL: COL1 only, `col.py` (record writer and reader, weld, degenerate and duplicate removal, vertex-cluster simplification, sphere cover for lamps, ground ray tests). Surface ids by texture: tarmac 1, grass 2, gravel 3, sand 33, cliff 26, pavement 5.
- IMG: version 1 (.img plus separate .dir), `img.py`. 32-byte dir records, entries padded to 2048-byte sectors, base names at most 19 characters (TXD and COL slot names are char[20]), no `_l<digit>` in names (the loader reads it as an LOD suffix).
- IDE/IPL: text, own writers. IPL rotations needed the conjugate quaternion (`-qx -qy -qz qw`).
- Water: `water.py` writes `waterpro.dat` (21,444 bytes, VC layout: 48 levels, 64x64 coarse and 128x128 fine grids) and `water.dat`.
- Radar: `radar.py` rasterises the map from above at 1024 px, cut into 8x8 tiles `bi_rad00..63` in the IMG, with its own PNG writer (`png.py`).
- Text: `gxt.py` edits VC's GXT files byte for byte (an unedited file round-trips identically).

Limits and crashes hit, and the fix (stock VC limits were removed by the engine fork, see section 6):
- 600 collision faces and about 50 KB per COL record in stock reVC; 25 of 34 buildings exceeded 600 faces; simplification by vertex clustering lost up to 2.65 m on thin parts (`spikes/collision.md`). Fix: the fork raised it (4,096 candidates, 3,000 faces, 262,144 bytes) and forge asks the engine which limit applies via a feature string.
- Stock model budget: only 77 free models (ids from 4800), 8 TXDs, about 100 collision models. Fix: the fork raised `SIMPLEMODELSIZE` to 6,000, `TXDSTORESIZE` to 1,600, `NUMCOLMODELS` to 6,600 (`M1-island.md` T1.10).
- Draw distance over 300 turns a model into a big building with no collision (`vc-poc-design.md` section 3); keep 299.
- `CDIMAGE` and all `IDE` lines must precede the first `IPL` line; the `CDIMAGE` path must be 60 characters or fewer.
- Keeping all stock IDE files was required: without them gta3.img's unowned models overflow a 256-entry table (the new project's spike 03 hit the same wall and slimmed the archive instead).
- Every placed model needs a COL record (an empty one is allowed).
- Water: the engine hard-codes sea height 6.0 in a few places, so the whole map was set to sea level 6. The water mask is drawn by whole 64 m tiles regardless of dry tiles, so land below the sea (the cave) showed water. Fix: IPL `cull` zones with the water-fudge attribute (0x400), and shifting the whole island by the smallest whole-metre amount that leaves all below-sea land in dry tiles (`water.water_shift`, 3 m for ACT1).
- Coordinates: LEGO is left-handed Y-up; swapping Y and Z is a reflection, so DFF triangle order flips (`a,c,b`) while COL keeps `a,b,c` because the game normal is `(c-a)x(b-a)`. Forge asserts 99%+ normal agreement against source normals (measured 99.7%).
- Collision from render geometry worked: no holes of 0.5 m or more, hairline cracks under 2 cm at T-junctions (`spikes/collision.md`). Same idea applies to terrain tiles in SA.

Format transfer to San Andreas (background, verify against rwfury and real files):
- Transfers conceptually: RenderWare chunk structure (12-byte header, Extension chunks, BinMesh PLG, frame NodeName plugin), COL1 record layout (SA reads COL1; COL2/COL3 add shadow meshes), welding and simplification logic, surface-id tagging, name-length discipline, sector-padded IMG logic.
- VC-specific, must change: IMG v1 (.dir) versus SA IMG v2 (single file with a header, 32-byte entries); IDE `objs` line (VC has a mesh count field, SA does not); IPL `inst` fields (SA has an interior field and an LOD index, VC has scale); VC stamp `0x1003FFFF` versus SA's `0x1803FFFF` generation; TXD platform (VC code wrote D3D8 natives; SA PC uses D3D9 natives, normally DXT1/DXT5); SA geometry has an extra night vertex colour plugin; SA's binary IPL streaming; SA has no IPL `path` section. The new project already planned `rwfury` for much of this (`docs/HANDOFF.md` section 3), and spike 03 has its own findings.

## 3. Paths (the important part)

Primary sources: `forge/bis_forge/roads.py`, `car_paths.py`, `pavements.py`, `ped_paths.py`, `lego_paths.py`, `docs/milestones/M4-living-island.md` (T4.6, boats, parked cars), `M2-pepper.md` (T2.6), `docs/polish-notes.md`, tests in `forge/tests/test_traffic.py` and `test_lego_paths.py`.

### 3.1 The VC mechanism being fed (this is what SA does not have)
VC's IPL `path` section is compiled at load by the engine (`CFileLoader::LoadPedPathNode`, `LoadCarPathNode`, `CPathFind::StoreDetachedNodeInfoCar/Ped`, `PreparePathDataForType`). Forge exploits "detached groups":
- A group is a header (`0, -1` ped, `1, -1` car, `2, -1` water) plus exactly 12 node lines (`ped_paths.py`, `car_paths.py`). Line fields: type (2 internal node, 1 external connector, 0 unused), next, cross, x, y, z (all in sixteenths of a metre), width or median, left lanes, right lanes, speed limit, flags, spawn rate.
- The engine links two groups wherever two connector nodes lie within 1 m of each other in x and y. Forge therefore makes every node its own group (one internal node plus up to 11 connectors) and creates every link by giving both end groups a connector at a shared spot. Caps: 1,214 detached ped groups, 1,024 detached car groups, 3,500 car links (`NUMDETACHED_*`, `NUM_CARPATHLINKS`).
- Ped links: connectors sit on a grid far off the map (2.5 m apart, origin (-2350, -1950)) so only intended pairs meet. Car links: connectors lie on the road between the two nodes (cars steer from link to link along them), at least 1.5 m from every other link's spot, trying fractions 0.5, 0.4, 0.6, 0.33... along the segment.
- This is a trick specific to VC's compile step. SA has only the finished data (3.8).

### 3.2 Pedestrian paths, first version (source data: the original game's own graph)
- Source: LEGO Island ships a walking graph (`Isle.gph` inside `ISLE.SI`: 1,148 nodes, 1,719 edges, 547 convex boundaries, `M1-island.md`). `lego_paths.py` parses it.
- Algorithm (`ped_paths.build_ped_paths`): walkable cells = boundaries non-player actors may enter, minus invisible `INV_*` and player-only `USR*` cells. One ped node in the middle of every edge shared by two walkable cells; a dead-end cell gets one node in its middle; every cell links all its nodes (cells are convex, so the straight line stays inside). Node height is probed against the generated collision (within 2.5 m of the source height, 0.3 m above the sea); only the largest connected group is kept; width is 0.65 per metre of the edge clamped to 1..8 file units.
- Result: 443 nodes and 551 links at first, later 514 nodes with pavements.
- Lesson: this worked only because the source game already had a walkable graph. A real-world generator has none, so the pavement algorithm below is the relevant one.

### 3.3 Roads as a graph (for cars and for pavements)
LEGO Island has no road graph (the race track meets roads without shared edges, a bridge crosses a road, dirt junctions are mixed cells). So forge derived roads from the generated collision (`roads.py`):
1. Road mask: a 0.5 m grid of points that lie in a path cell, whose collision surface is road (tarmac, grey race track, or bridge deck), lie on the cell's fitted plane within 0.15 m, are above the sea and have 3 m of headroom (excludes the start gantry). The grid has levels: a bridge and the road beneath share x,y with different heights, and points are neighbours only when heights are within 0.4 m.
2. Zhang-Suen thinning to centre lines (CACM 1984), plus a chamfer distance transform for width.
3. Trace into a graph: line ends and junctions become nodes, runs between them chains; corner stubs removed (`_drop_corners`), spurs and chains narrower than 2.9 m dropped (footpaths), loops cut at the far point, Douglas-Peucker simplification (0.3 m), links of at most 12 m (nodes closer than 3 m merge).
- For the SA generator this raster step is NOT needed: OSM and Overture give a vector road graph with class, lanes, one-way and width. The clean-up rules below transfer.

### 3.4 Car paths (`car_paths.build_car_paths`)
- Drop plaza links (road wider than 9 m: forecourts, car parks, start areas), because traffic circles and wanders off there.
- Repeatedly cut dead ends back to the nearest junction, because VC traffic turns round on the spot at a dead end. Keep only the largest connected component.
- Lanes: one lane each way. The engine's lane offset is `(lane + 0.5) * LANE_WIDTH + median/2` to the right of the link line. Forge sets each link's median so cars sit in the middle of their half of the road: `median = clamp(width/2 - LANE_WIDTH, 0, 2.0)`.
- Lane direction: a link takes its lane counts from the lower-numbered node's connector (which the engine pairs first); traffic heading to that node uses the left lanes. A one-way link has 0 lanes the other way (`link_lanes`).
- One-way roads: only one case was handled, a road splitting round an obstacle (the gas station pump island): two short chains (under 40 m) between the same two junctions are made one-way each, keeping right. Recorded reason: two-way traffic on both halves met head on and locked up (`M4` T4.6). No general one-way tag handling and no turn restrictions.
- Speeds: the speed-limit field is written as 0 for every node, flags 0, spawn rate 1 (`_line` in `car_paths.py`). No traffic lights, no signs and no junction control were authored. No zebra crossings (a "crossing" is a ped-path notion only, 3.5).
- Boats: a ring of 60 water-path nodes round the island in deep water (`water.sea_route`: rays out from the island centre, 18 m past the last land or shallows, pushed out where a leg crosses shallows), written as path type 2.
- Size on ACT1: 63 car nodes. The race track got no traffic (it meets roads only at dead ends).
- Parked vehicles: `clear_of_traffic` moves a parked car sideways just far enough that passing traffic clears it (footprint reach across the link plus half lane plus median plus 0.3 m margin; up to 6 iterations of at most 1 m). Reason: traffic queued behind a car parked in a lane for good.

### 3.5 Pedestrian pavements (`pavements.py`) and crossings
From the road network (plazas excluded):
- Every road node gets a corner point between each two neighbouring roads, 0.8 m beyond the road's edge, on the angle bisector with the mitre distance scaled by `1/sin(turn/2)`, capped at 2.5 times the offset. A road end gets one corner on each side. Corners are ordered by angle so each road has a left and a right corner at each end.
- If nobody can stand there (drop, bank, inside a building, anything but a bridge overhead within 20 m) the corner moves to the kerb (0.4 m inside the road edge) or is left out. A pavement link that is blocked steps in to the kerb and back (kerb twins).
- Pavement links: left corner of u to right corner of v, along both sides of each road. A link is kept only if a ped can stand every 1 m along it (ground within 0.6 m of the previous sample, open sky or bridge overhead, above the sea).
- Crossings: at every node that is not a plain two-road bend (junctions and road ends) the two corners either side of each road are linked across it and recorded as crossings. Result on ACT1: 338 of 514 nodes beside the roads, 48 crossings.
- Original walking nodes that lay on roads were removed (`_on_road`); paths ending at a road were joined to the nearest pavement point within 8 m, snapping to a corner within 1.5 m or splitting a pavement link with a new node.
- The race track got no pavement (barriers leave nowhere to stand).

### 3.6 What went wrong and what fixed it
From `M4-living-island.md` T4.6 and `docs/polish-notes.md`:
- Traffic spawned on fewer than 1 in 1,000 attempts: VC spawns cars 100 to 120 m ahead or 40 m to the side and the island is 230 m. Fix: engine change `TRAFFICSCALE 0.5`. Traffic also would not spawn with a ped within 5 m of the spot, and pavement peds are closer than that to the lanes. Fix: engine relaxed to 2 m in game mode.
- Lane width 5 m versus roads 3.2 and 6.3 m wide: engine change `LANEWIDTH 2.2`.
- Head-on lock-up on a road split in two: one-way halves.
- Vehicle limit: 12 times the ini multiplier (0.6) was filled by parked vehicles, so no fire truck or ambulance came. Engine change `MAXVEHICLES 24`.
- Parked cars blocking lanes: moved (above).
- Crossings could not be flagged: for detached groups VC sets the crosses-road flag on the wrong connection (`PreparePathDataForType` indexes `m_connections[j]` with a temp node index). Fix: crossings are not marked in the file at all (`PedPaths.crossings` is generator-side only); peds just walk across.
- Peds in cars: with no ped model allowed to drive any car class, VC put its own MALE01 behind the wheel. Fix: the ped IDE "cars can drive" mask is all 11 classes (`population.py`).
- Known and accepted by the owner as "GTA flavour": traffic on the inside of an elevated hairpin can drop off the edge; a car sometimes catches on a barrier at a ramp start (cleared when off screen); cars wait for a pedestrian standing near a junction; emergency vehicles drive off the island because roads end at the shore.
- Peds walking into walls was NOT recorded as a problem; the standability checks (1 m samples, 0.6 m step limit, open-sky test) were designed in from the start.
- Headless check: 3 minutes with the camera on the central junction, eight cars throughout, none stuck.

### 3.7 What depended on engine changes or engine source
- Reading the engine source was essential to learn the group and connector format, the 1 m pairing rule, the lane offset formula, which node pair a link takes its lanes from, the crosses-road bug and the caps. Each fact is cited in code comments by function name (for example `CCarPathLink::OneWayLaneOffset`, `CCarCtrl::PickNextNodeRandomly`).
- Engine changes for paths (from the docs, not from the fork source): `LANEWIDTH`, `TRAFFICSCALE`, `MAXVEHICLES`, the relaxed ped distance for spawning, and feature `traffic=1` (keeps VC's despawn distances). I cannot see how each was coded.
- Not engine-dependent: graph derivation, clean-up, pavement placement and crossing logic. These are pure geometry and port directly.

### 3.8 San Andreas path format (background, not from the repo)
SA has no path compiler in the shipped game (`docs/HANDOFF.md` section 4). `nodes0..63.dat` hold a header with counts, then node records (position as int16 in 1/8 m, link base index, area id, node id, path width, flood fill, flags such as vehicle or ped, traffic-light and speed bits), navi-node records (lane and direction data for car links), links (area id and node id), per-link lengths and intersection flags. Verify the layout in `rwfury`. Consequence: what Brick Island expressed as groups, connectors, median and lane counts must be written directly as SA node, navi-node, link, width and flag fields, and the generator must compute flood-fill ids, link lengths and area partitioning, none of which Brick Island ever had to do because the engine did it at load.

## 4. Population and life

- Peds: VC picks a model at random from the ped group of the zone the player is in (`CPopulation::AddToPopulation`). Forge writes `data/pedgrp.dat` with group 0 made of the generated ped models (exactly 16 names per group, repeated to fill), and the script sets a ped density on the default info zone `CITYINF` with no gangs and no cops (`population.py`, `scm.py` `_zone_peds`). Ped models were skinned DFFs in an IDE `peds` section: type CIVMALE, stats `STAT_SENSIBLE_GUY`, anim group `man` (names must exist in VC's data or the loader misbehaves).
- Cars: the script calls `SET_ZONE_CAR_INFO` and `SET_ZONE_CIVILIAN_CAR_INFO` on `CITYINF` for day and night (`scm.py` `_zone_cars`, class `Traffic`): car density, nine gang densities, a cop density, then thousandths share per car class and two boat classes. `default.ide` puts every stock vehicle in class `ignore` and the new ones in classes of their own, so only the island's vehicles appear. Density rule in the code comments: about road density near the player (0.5 to 1.45) x zone density x ini car multiplier (0.6); zone density 8 gave about ten cars.
- Police: about one traffic vehicle in ten a police bike, one ped in twenty a cop; engine changes in `CCarCtrl::ChoosePoliceCarModel` and others make police drive the island's police motorcycle (feature `police=1`); the police helicopter slot was rebuilt from the island helicopter (`M5` T5.7).
- Parked cars: car generators created by the script at start-up (`scm.py` `_car_generators`) with respawn delays, moved clear of lanes by `car_paths.clear_of_traffic`.
- Pickups and respawns: `sandbox.py` places 15 weapon stashes (17 pickups), hospital and police respawn points and a respray, all derived from building boxes measured at build time so the repo holds no coordinates. Rules: firm level ground a metre round, above the sea, reachable without a step over 0.6 m, weapons 10 m from respawns.
- Zones: `areas.py` writes IPL `zone` sections (10 named areas); names are GXT keys; VC has room for 20 navigation zones (19 plus the default). Overlaps are trimmed because the first listed wins. The engine had to be told to show zone names (`ZONENAMES 1`).
- Traffic lights: none made. Shops: none. Interiors: none yet. The installed `data/gta_vc.dat` has `DOOR`, `SAVEPOINT` and `VOICE` keys on its `BISMODE` line, so the later build added door markers handled in the engine. The Information Center is a solid model with no inside (`M5` T5.7).
- Radar and map: engine change plus generated radar tiles (section 2; `radar.py`, feature `map=1`).
- Night lights: 2dfx entries in an IDE `2dfx` section (51 street lamps and 17 building lights, `decor.py`). VC limits: 56 coronas, 32 point lights, 48 ground pools. Lamps fall over when hit, via an `object.dat` record.

## 5. Scripting

- Own writer, no compiler: `forge/bis_forge/scm.py` (739 lines) assembles `main.scm` bytes directly. Header (three GOTO segments, global variable space, object-name table, mission table), then typed opcode arguments (int32, global, local, int8, int16, float32). Opcode ids are the enum order in the engine's `ScriptCommands.h`, and tests (`test_scm.py`) check opcodes against the engine source in CI. The PoC script was 301 bytes: fade, time and weather, `CREATE_PLAYER`, camera, a `WAIT 250` loop that re-issues switches (script state resets on load). The installed `data/main.scm` is 1,548 bytes. There is also a disassembler (`scm.py` `disassemble`).
- Limits recorded: `SIZE_MAIN_SCRIPT` 225,512, 220 used objects, 120 mission scripts, and VC dispatches only opcode ids below 1500 in `ProcessOneCommand` (a higher id desyncs the thread).
- Free-roam trap: VC's start menu "R" key loads `data/freeroam_miami.scm`, so forge copies `main.scm` there; a missing file crashes the game.
- Engine changes for scripting: none to the VM that I can find. The fork instead moved features into the level file (a `BISMODE` line parsed by the fork: `MAP`, `DOOR`, `SAVEPOINT`, `VOICE`, ...) and planned missions as C++ inside the engine (`BIS/missions/README.md`, `CLAUDE.md` "Decisions already made"). Missions are not done.
- SA contrast: the new project plans generated SCM source compiled with Sanny Builder over a stripped base (`docs/HANDOFF.md` section 3). Brick Island's raw-bytecode writer worked because it needed a tiny script; SA's script model is much larger. Not verified.

## 6. Engine-side changes and what they mean for stock San Andreas

Source: `BIS/engine/README.md` (conventions: new code under `src/bis/`, edits marked `// BIS:`, behaviour behind `gBisMode` set only by a `BISMODE` line in the level file, and a compiled-in `BIS-ENGINE-FEATURES:` string that forge reads through `engine_features.py` to decide which limits it may use), the milestone docs, and the installed `E:\Games\BrickIsland\data\gta_vc.dat`. None of it verified in code.

| Category | What the fork did | Same need on stock SA? | Non-source route |
|---|---|---|---|
| Model and TXD limits | `SIMPLEMODELSIZE` 6,000, `TXDSTORESIZE` 1,600, `NUMCOLMODELS` 6,600, `PEDMODELSIZE` 256 (features `model-limits`, `ped-models`) | Yes, sooner (spike 03 hit the 14,000 object limit) | Limit adjuster (fastman92) or slim base archive, as spike 03 did |
| Collision limits | 4,096 candidate triangles, COL records of any size, heap buffer (`collision-limits=1`) | Probably, for dense tiles; SA's caps unknown to me | Keep tiles and records small; limit adjuster or plugin patch if needed |
| Traffic spawn distances | `TRAFFICSCALE` 0.5 | Unlikely on a 6 km map | Plugin patch of SA constants if wanted; addresses unknown to me |
| Lane width | `LANEWIDTH` 2.2 | Unknown whether SA has a fixed constant | Encode width in node data; plugin patch if there is a constant |
| Vehicle count | `MAXVEHICLES` 24 | Probably not | Limit adjuster covers pools |
| Spawn rule tweaks | Relaxed ped clearance for car spawns | Possible | Plugin patch; do not know where |
| Map and radar | Radar tiles over the island's square, `MAP`, `RADARRANGE`, pause map from the same tiles | Radar works only inside -3000..3000 in SA | Data only: replace the radar tile TXDs; no code change |
| Zone names | `ZONENAMES 1`, GXT edits | Zones and names work in the box | Data only (GXT, `info.zon`, `map.zon`) |
| Population | Ped group overrides, car class masks | Same ideas (`popcycle.dat`, `pedgrp.dat`, `cargrp.dat`) | Data only |
| Game-mode switches | Night tint of map models, no airliners, ambience off, outfit kept after respawn, sniper hit on heli, police vehicle model, door markers, save points, voices | Mostly not needed; SA night colours come from the second vertex colour set in the DFF | Data (night vertex colours), CLEO or ASI for anything runtime |
| Water | Sea level moved to the hard-coded 6.0, water-fudge cull zones, waterpro grids | Yes: SA hard-codes sea at Z 0 and seabed -70 (`HANDOFF.md` section 4) | Datum shift in the generator, as planned |
| Movable object collision | Sphere cover for toppling lamps | Maybe | Data (`object.dat`, COL spheres) |
| Dev and test hooks | `BIS_AUTOSTART`, `BIS_SCREENSHOTS`, `BIS_PLAYER_AT`, `BIS_PAD`, `BIS_QUIT_AFTER`, `BIS_CAR_AT`, `BIS_HURT`, `BIS_WANTED`, etc. (`vc-poc-design.md` section 11, `M4`, `M5`) | Yes: the largest gap | Build into the ASI plugin: autostart, scripted teleports and input, timed screenshots, structured log, clean quit, spawn helpers |
| Vehicles and anims | Anim groups swapped, boats, bikes, fire truck with three axles | Not in scope for a map generator | n/a |

## 7. Testing and tooling

- Unit tests (pytest, 27 files, 379 test functions, `forge/tests/`): golden bytes for SCM; round-trip and structural tests for rw, col, img, gxt (an unedited GXT must come out byte-identical); scenario tests for roads, car links, pavements and crossings (`test_traffic.py`: ring road becomes a loop, dead ends and footpaths leave traffic, bridge and road under it stay apart, split road one-way on the right, connectors pair on the road, parked cars move, plazas drop out, pavements line both sides with crossings and step in to the kerb).
- CI: GitHub Actions on Python 3.11 and 3.14 without game files; game-dependent tests skip unless an environment variable points at the install (same pattern as the new project's `SAEARTH_SA_INSTALL`).
- Structural self-checks in writers: names, ranges, float32 finiteness (`f32.py`), face counts, bounds, "every placed model has a COL record". A normal-agreement check after the coordinate reflection (99.7%).
- Headless runs: the fork's environment-variable hooks drive an unattended game (autostart, teleport, held pad input, scheduled screenshots, a text log of the player's state, cops, vehicles, drivers, fires, ambulances), inside a private virtual compositor (`kwin_wayland --virtual`) with null audio (`vc-poc-design.md` section 11). Pictures were checked by eye by the assistant and the owner.
- Visual checks: glTF export looked at in headless Blender; fixed-camera screenshots compared against the original game (`M1` T1.2).
- AI workflow lessons recorded in `BIS/CLAUDE.md`: explain each GTA-specific term in one or two sentences on first use; prefer reading the source over guessing a format detail and cite file and function in comments; after any converter change run it on real files and look at the output before calling it done; work milestone by milestone and record decisions in the plan; keep commits small; ask before irreversible or publishing actions; keep a list of owner decisions that need approval to reverse. The milestone docs record each decision with a date and who asked ("the user, 2026-10-12: ..."), and `docs/polish-notes.md` collects known jank so it is not lost. Spikes (`docs/spikes/`) precede design decisions, the pattern the new project already follows.

## 8. Pitfalls and lessons recorded

- No coordinates and no derived assets in the repo: everything measured at build time from the user's files (area boxes, stash spots, door lights). Matches the new project's rule 1.
- Scale: 1 LEGO unit = 1.149 m so a minifig is as tall as a VC ped (`spikes/scale.md`; `PEDHEIGHT 1.80`). Real-world data is already in metres, but ped and car size versus real streets still matters for path widths.
- Coordinate flips: a Y/Z swap is a reflection and flips triangle winding differently for render and collision. Test normals against the source data.
- Heights: the vertical datum is a design item. Brick Island shifted the whole island by a computed whole-metre amount so below-sea land sat in dry water tiles; the new project's datum rule is the same kind of fix.
- Engine-wide constants (sea level, underwater flag, sun reflection, buoys) tie the world to one number.
- Draw distance 300 boundary, per-model COL record mandatory, `_l<digit>` name trap, names of 19 characters at most.
- Texture cache: GL3 builds cache converted TXDs in `models/txd.img`; stale caches had to be refreshed when generated TXDs changed (`game_folder.py`). Not relevant to the stock SA exe, but any cache is a source of stale output.
- Linux case-insensitive lookup picks the first directory match, so an override must replace the file of the same name, not sit beside it (not relevant on Windows).
- Script state resets on load, so island switches are re-issued in a loop.
- AI that expects roads to lead somewhere (emergency vehicles, police) drives off a bounded map. In SA's 6 km box the same will happen at the edge; roads must end sensibly or be fenced.
- Data quality: the source map's roads were not a clean graph (tracks without shared edges, bridges, mixed cells), and the fix was an explicit rule pipeline (plaza, dead end, footpath width, headroom, level separation). Expect the same class of problem from OSM: overpasses, dual carriageways, roundabouts, service roads, parking aisles. This is my inference, not something the repo says about OSM.
- Process: a first proof of concept (whole island as one map, a 301-byte script, a spawn) came first, and each later feature was added with a headless check. This mirrors the new project's phase plan.

## What carries over to the San Andreas generator

Licence note. `BIS/COPYING` is the GPL-3.0 text and `BIS/COPYING.LESSER` the LGPL-3.0 text; the repo's code is LGPL-3.0-or-later (`BIS/docs/LEGAL.md`, `forge/pyproject.toml`). The owner owns this code, so the owner can reuse their own authorship in an MIT project: a copyright holder is not bound by their own licence to others. Caveats: (a) parts of forge that reimplement isle-portable loader code (`lego_world.py`, `lego1_dll.py`, `lego_paths.py`, `si.py`, the generated `formats/` parsers) derive from third-party LGPL work (the `.ksy` specs themselves are CC0) and should not move into the MIT project; none of them is useful for SA anyway; (b) code written against reVC source cites reVC functions in comments; reVC has a custom MIT-based licence with extra conditions that `LEGAL.md` marks as unreviewed, so port algorithms and the owner's own text, never reVC source text, and keep facts rather than copied prose; (c) if anyone other than the owner contributed lines, their consent would be needed (I saw no sign of that, but the history is a single shallow commit). Once copied into an MIT repo, those files should carry the owner's decision to relicense, and any file left under LGPL would bind that file. Not legal advice.

### Top things to port (priority order)
1. Road graph clean-up rules (`car_paths.build_car_paths`, `roads._drop_corners`, `_trace`, chain simplification): drop plazas and over-wide links, repeatedly cut dead ends, keep the largest connected component, simplify, cap link length, merge nodes closer than a minimum. Apply to the OSM or Overture graph, and again per 750 m path-file cell.
2. Pavement and crossing generator (`pavements.py`): mitred corner points at junctions, kerb fallback and kerb twins, standability sampling every 1 m along each link, crossing links at junctions and road ends, joining of off-road walking paths. It needs only a road graph and a ground-height function, so it ports almost line for line; replace the ground probe with the DEM plus building footprints.
3. Lane and parked-car geometry (`link_median`, `link_spots`, `clear_of_traffic`, the split-road one-way rule): the median formula and footprint-reach clearance maths transfer; the SA navi-node record must hold the equivalents.
4. Writer discipline from `rw.py`, `col.py`, `img.py`: structural validators (name length, float32 finiteness, mandatory Extension and BinMesh, bounds, a COL record for every placed model), vertex welding and clustering simplification, ground ray test (`col.ground_z`), `sphere_cover`. Versions and layouts need adapting for SA.
5. Build-time measurement instead of committed coordinates (`areas.py`, `sandbox.py`, `decor.py`): zones, respawns, pickups and lamps placed by rules over the generated world, each with firm-ground, clearance and spacing checks; lamp spacing of 24 m with side choice; the engine-feature idea (the plugin reports capabilities, the generator adapts).

Next candidates: the radar rasteriser (`radar.py`) adapted to SA's tile grid, the water-tile survey and datum shift (`water.py`), the headless test-hook pattern as ASI plugin features, the zone density and share settings from `scm.py`'s `Traffic`, the GXT round-trip writer (`gxt.py`; VC format, check against SA's GXT versions).

### Needs a different approach on stock SA (no engine source)
1. Path compilation. Brick Island relied on the engine's compile step: groups, connectors paired within 1 m, lane offsets from median and lane counts, flood fill, link lengths. On SA the generator must write finished `nodes*.dat` records (node, navi node, link tables, flood-fill ids, areas, flags) and verify them against stock files; spike 4 in `docs/HANDOFF.md` section 7 is the test. The VC compiler quirks Brick Island found (cross-road flag bug, 1 m pairing, 12-slot groups) do not apply, and SA has quirks of its own that nobody here has documented yet.
2. Traffic and ped behaviour tuning (spawn distances, lane width, vehicle caps, spawn clearance) were engine constants edited in the fork. On SA they are plugin runtime patches or limit-adjuster options; addresses unknown to me.
3. Speeds, traffic lights, junction control and one-way logic. Brick Island never authored these (speed field 0, no lights). SA node flags carry speed and traffic-light bits; the generator must design them and place traffic-light objects in the IPL to match nodes. No prior art in this repo.
4. Limits (models, collision, pools) were raised by editing source. On SA use a limit adjuster, a slim base archive (spike 03) and a budget in the generator.
5. Dev and test hooks (autostart, teleport, scripted input, screenshots, game-state log) were compiled into the engine. On SA they belong in the ASI plugin or a CLEO script. This is the highest-value idea to copy.
6. Game-mode changes (police model, airliners, outfit retention, door markers, save points) were engine edits. On SA use CLEO, main.scm and data files, case by case.
7. Script VM: forge could author raw bytecode because the opcode list was in source. For SA use Sanny Builder as decided.
8. Format versions: VC IMG v1, TXD D3D8 uncompressed, IDE and IPL field layouts, stamps and COL1-only choices must be replaced per section 2.
