# Prior art and engine limits for a generated San Andreas world

Date: 2026-11-24. Research only: nothing was built, installed or run. Local reads were read-only (stream.ini, gta_sa.exe size, nodes files inside gta3.img).

Evidence labels: **[P]** stated by a primary source (the project's own readme, changelog or ini). **[S]** one secondary source (forum post, wiki, news page). **[R]** read from gta-reversed source (reverse-engineered; good evidence, not proof for this exe, and its `assert`s are reconstruction additions that the real exe probably lacks). **[M]** measured locally in the owner's work copy. **[I]** my inference.

Technique needs: **(a)** data files only. **(b)** an ASI plugin. **(c)** a limit adjuster (runtime memory patching of the exe). **(d)** a modified or replaced exe.

Site access note: ModDB, Nexus, gtaforums and the Project Eagle website refuse automated fetches (403 or "payment required"). Pages were read through web.archive.org copies, which rate-limited me late in the pass. The original URL is cited each time.

---

## Part 1. Prior art

### Summary table

| Project | What it does | Needs | Notes |
|---|---|---|---|
| **Project Eagle** (formerly GTA: Stars and Stripes), v1.3 June 2026, about 1.6 to 2 GB | Keeps the SA map and adds Liberty City, Vice City, Carcer City and more than a dozen new cities and regions around it, in one "USA" map | **(b)+(c)+(d)**: own `gta_pe.exe` and `PE.dat`, FLA 7.7 beta, a large ASI ("PEcore") | [P] details below |
| **SAxVCxLC** (open source on GitHub) | Adds the VC and LC maps beside SA; SA stays intact | **(b)+(c)** on a stock "HOODLUM 1.0" exe; no replaced exe | [P] best worked example of stock exe plus FLA |
| **GTA United** (2006-2012, withdrawn 2021) | Replaces the SA map with the III and VC maps | Unknown; 1.2 has "a new limit adjustment system" | [P] gtaunited.net |
| **GTA: Underground** | SA plus III, VC, Manhunt, Manhunt II and Bully maps; own SA-MP fork | Unknown for single player | [P] gtaundergroundmod.com |
| **Vice City Stories: PC Edition** | Replaces the SA map with the VCS map | "Clean gta_sa.exe" required; no adjuster named on pages I read | [S] |
| **Re: Liberty City Stories PC** | LCS on the **Vice City** engine, not SA | n/a | [S] ModDB |
| **GTA: Carcer City** | Replaces the whole map with a Rust-Belt city plus the Manhunt levels | Unknown; demo date 10 April 2026 | [P] ModDB, no technical text |
| **OpenVice** (NTAuthority) | Vice City map for SA, unreleased | Unknown | [S] |
| **MTA:SA** custom maps | Runtime object removal and addition inside a separate multiplayer client | Own client that patches the exe; not a stock exe | [P] MTA wiki |

I found no SA total conversion that runs on a stock exe with no limit adjuster at all. That is a negative search result, not proof that none exists.

### Project Eagle (what it actually is)

- A fan total conversion, "an official continuation of the abandoned S&S Mod", that "merges and expands Rockstar's fictional cities" with new cities "inspired by real U.S. locations" in "the San Andreas engine". [P] https://www.moddb.com/mods/project-eagle1 (read via https://web.archive.org/web/2024/https://www.moddb.com/mods/project-eagle1). It extends the SA map; it does not remove it. The S&S thread lists San Andreas and Robada as "mostly" or "completely" in game and other states as partial. [P] https://gtaforums.com/topic/996064-grand-theft-auto-stars-and-stripes/
- Exe and adjuster: Snapshot 1.0 changelog says "New executable: gta_pe.exe and switched to PE.dat" and "Updated Fastman Limit Adjuster configs". [P] https://www.moddb.com/mods/project-eagle1/downloads/project-eagle-snapshot-v10. v1.2 adds "Updated ASI Loader and Fastman Limit Adjuster (v7.7 Beta)" and "Modloader is now compatible (WIP Patch)". [P] https://www.moddb.com/news/project-eagle-v12-is-on-the-way (Wayback 2025). So it is not a stock-exe project: **(b)+(c)+(d)**.
- Base game requirement on its site: "GTA San Andreas 1.0 (original version)". [P] https://www.projecteaglemod.games/releases (Wayback 2026)
- Core code: a large ASI layer ("PEcore") with `PEcore.ini`, an ImGui debug menu, a crash and freeze detector that reads PDB files, a "custom save file sideloader, which saves all custom stats introduced by Project Eagle", custom IPL sections (`arpt`, `crsh`, extended pickups), `gangs.dat`, `roadsigns.dat`, and "ProperRadar ... radar LODs so the full map loads in the menu map". [P] https://www.projecteaglemod.games/changelog/pe-1.3.0 (Wayback 2026)
- Map, paths and water: "Updated radar and path files", "Remade Liberty City paths", "Remade Vice City paths", "Updated water.dat to fix several division-by-zero crashes", "Added occlusion and cull zones", "Added Binary IPLS in ..." (v1.2), "Re-exported Cottonmouth to fix crashes in the area". [P] same changelogs. Binary streamed IPLs, hand-made path files, water.dat edits and re-exporting a city to cure crashes are recurring themes.
- Stability items they publish: crash after fist fights (a limit adjuster bug, fixed in v1.2), freezes in long sessions (weather system), a freeze in one district from "map file conflict", "ID conflicts in the mod", "VC streaming errors", "crash after 5 minutes of play". [P] Snapshot 1.0 and v1.2 changelogs.
- Earlier S&S 1.4.5 (July 2024): "Unlimited IDs now supported", "Modloader fully compatible (temporary)", GRGX garage extender "for garages hacked limit", "Added entries of objects in object.dat making doors work and garages work", traffic paths merged "so cars can enter and exit" regions, "Fixed the Main.scm, now games can be saved and loaded (Original GTA SA save games can't be loaded)". [P] changelog in https://gtaforums.com/topic/996064-grand-theft-auto-stars-and-stripes/ (page 2, Wayback).
- The S&S team list has a member for "Scm / Cleo Scripting, Map modelling, Paths"; the path tool is not named. [P] same thread.
- Size in objects or area: not stated anywhere I could read. The 1.6 to 2 GB download is the only size figure.

For us: a very large map is possible on SA, but its authors needed their own exe, FLA and a large plugin, and they report adjuster bugs as crash sources. It is not evidence that a stock exe can do it.

### SAxVCxLC (best worked example: stock exe plus FLA)

- Adds the VC and LC maps to SA. Readme: "must be installed on a clean game (HOODLUM 1.0)"; "do not remove fastman92limitAdjuster.asi because this one is essential"; its own objects must not use IDs 0 to 20000. [P] https://github.com/goodidea82/SAxVCxLC (raw README: https://raw.githubusercontent.com/goodidea82/SAxVCxLC/master/README.md). So **(b)+(c)** on an unreplaced exe. It also ships `grgx.asi` (garage extender), an extended-gang-war ASI, CLEO, Project2dfx, and uses ModLoader.
- Its FLA ini is the best public record of what a three-city map raised. [P] https://raw.githubusercontent.com/goodidea82/SAxVCxLC/master/SAxVCxLC_source/base_root/fastman92limitAdjuster_GTASA.ini

| Limit | Stock | SAxVCxLC |
|---|---|---|
| ColModels | 10150 | 30150 |
| PtrNode Singles / Doubles | 70000 / 3200 | 200000 / 150000 |
| Buildings / Dummies | 13000 / 2500 | 100000 / 50000 |
| Entity index array | 40 | 1000 |
| IDE Objects Type 1 | 14000 | 30000 |
| Entry exits | 400 | 600 |
| Map zones / navigation zones | 39 / 380 | 300 / 580 |
| Cull attribute zones | 1300 | 5000 |
| Occluders | 1000 | 2000 |
| Pickups | 620 | 1620 |
| Water quads / vertices | 301 / 1021 | 2500 / 9856 |
| Visible LOD / entity pointers | 1000 / 1000 | 2000 / 2000 |
| Invisible entity pointers | 150 | 350 |
| Streaming memory ("Memory available") | 50 | 150 |
| World, paths, radar, water map size | 6000 | 24000 each |
| Renderware world map size | 20000 | 28000 |
| World sector / LOD sector size | 50 / 200 | 100 / 300 |
| FILE_TYPE DFF / TXD / COL / IPL | 20000 / 5000 / 255 / 256 | 26700 / 6950 / 290 / 300 |
| Collision size (per COL entry) | 32768 | 92768 |

- It ships a separate `radar24000.img` and a `paths.img`, built with fastman92's IMG console. [P] `SAxVCxLC_source/base/models/create_img_archive_radar24000.txt` and `..._paths.txt`.
- Known problems from its readme: a 0x00537D12 memory exception during play (the same address our ring spike hit, see Q5); error 0x5380C3 "object instance with undefined ID" under ModLoader; "model hash declared on multiple IDs"; a wrong "Paths map size" giving "file with undefined ID requested ... shopping.dat"; savegames that pick up faults "like a virus". [P] README.
- Paths were converted from the source games ("Swoorup - PathMover, COLRenamer, Conversion of LC and VC paths"), not generated. [P] README.

### GTA United (2006 to 2021)

- Replaces the SA map with the III and VC maps: "The map of 'GTA San Andreas' therefore gets replaced". [P] http://www.gtaunited.net/index.php?id=2 (Wayback 2020) and https://www.moddb.com/mods/gta-united
- 1.2 (Dec 2012): "a completely improved technical background, so there is a new limit adjustment system and also the map and script structure has been overhauled from the ground up, so the game is significantly more stable". Changelog lines: "New IPL classification", "New Limit Adjuster", "Outsourcing of interiors into streaming", "Correct working Trafficlights & Fixed Paths", "Crash-, LOD-, COL-Bugs", "Added completely new path for cars and peds", "Fixed the savegame bug". [P] http://www.gtaunited.net/index.php?id=5 (Wayback). Which adjuster, and whether an exe was shipped, is not stated.
- The authors took it down in July 2021 ahead of DMCA takedowns of SA map mods. [P] https://www.moddb.com/mods/gta-united (Final Chapter article). Relevant to publication risk.
- I found no developer write-up beyond the changelog.

### Underground, VCS PC Edition, LCS PC, Carcer City, MTA

- **Underground**: "has the in-game maps from GTA: San Andreas, GTA: III, GTA: Vice City, Manhunt, Manhunt II, and Bully SE", per-city traffic, and "a fork of the San Andreas Multiplayer modification (SA-MP version 0.3.7) called Underground Multiplayer". [P] https://gtaundergroundmod.com/. Exe and adjuster not stated.
- **Vice City Stories: PC Edition**: SA-based, "you need a clean SA with a clean gta_sa.exe". [S] https://libertycity.net/files/gta-san-andreas/55385-vice-city-stories-pc-edition.html. Project declared dead April 2020 (top post of https://gtaforums.com/topic/949961-vice-city-stories-pc-edition/). A developer there reports "still chugging on a 0xFFFFFFFF crash on the west island" while porting OpenVice. [S]
- **Re: Liberty City Stories PC** is "transfer GTA LCS to the Vice City engine", so it is not an SA conversion (this corrects the task brief). [S] https://www.moddb.com/mods/gta-re-liberty-city-stories-pc/downloads/gta-liberty-city-stories-pc-full-edition-50
- **Carcer City**: "completely replaces the original San Andreas map" with a Rust-Belt city plus the Manhunt levels; ModDB creator DeadpoolMKD (also an S&S map modeller); demo set for 10 April 2026. No technical text. [P] https://www.moddb.com/mods/gta-carcer-city (Wayback). The city also appears inside Project Eagle 1.3.
- **MTA:SA** can remove stock world objects by model and radius and add custom models at runtime. Its wiki warns "Removing world models doesn't remove their occlusions. This may cause nearby map parts to disappear". [P] https://wiki.multitheftauto.com/wiki/RemoveWorldModel. MTA patches the exe heavily in a separate client, so it is not evidence for a stock exe. The occlusion warning is a useful lesson for us: stock occlusion data survives removal of stock objects.

### Not found or not readable

Anderius, Alien City, GTA V map conversions, Criminal Russia internals, Underground's exe approach, OpenVice's notes beyond page 2 of its thread (a poster there says with the adjuster "the borders of the SA map can be expanded" [S]), and any tutorial for building a stripped-map total conversion from scratch (only a path tutorial exists, see below).

### Tools and format knowledge that are open and reusable

- **Path files**: the gtamods wiki documents the node format and lists tools: Aschratt's Path Editor (APE, in-game recording), steve-m's Path Tool with a 3ds Max exporter from spline shapes, Deniska's 3ds Max script that writes path files directly, ocram88's Path Compiler (linear ped paths), Aschratt's PathViewer, and fastman92's extended path format. "Since the built-in path compiler has apparently been removed from the game code ... custom tools and techniques are required to generate new paths for SA". [P/S] https://gtamods.com/wiki/Paths_(GTA_SA); tutorial https://www.gta-modding.com/san_andreas/tutorials/aschratts_paths_editor.html
- **IMG**: fastman92 IMG Console (shipped inside the SAxVCxLC repo). ModLoader and the ASI loaders.
- **Script-driven builds**: SAxVCxLC's repository shows rebuilding IMG archives from source folders with batch scripts. [P]
- **gta-reversed** (https://github.com/gta-reversed/gta-reversed) is the best readable reference for the loaders and limits. Reading material only.

---

## Part 2. Limits on the stock 1.0 US engine

Stock values come from gta-reversed source, from fastman92's `fastman92limitAdjuster_GTASA_dev.ini` (stock values sit in brackets in its comments: https://raw.githubusercontent.com/fastman92/fastman92_limit_adjuster/master/fastman92%20limit%20adjuster/Dev%20INI%20files/fastman92limitAdjuster_GTASA_dev.ini), and from the gtamods wiki. gta-reversed files are under https://github.com/gta-reversed/gta-reversed/blob/master/source/game_sa/ (file named in each row). "FLA" is fastman92's adjuster; "OLA" is Open Limit Adjuster (key list in its ini: https://raw.githubusercontent.com/ThirteenAG/III.VC.SA.LimitAdjuster/master/doc/III.VC.SA.LimitAdjuster.ini). "Raise by" says which of (a) to (d) is needed. Both adjusters are (c).

### Entity and object pools

| Limit | Stock | Counts | If exceeded | Source | Raise by |
|---|---|---|---|---|---|
| Buildings | 13000 | static instances loaded at once (text IPLs all at start; streamed IPLs while near) | null from pool, crash at load | Pools.cpp `CPools::Initialise` [R]; FLA "(13000)" [P] | FLA, OLA (OLA cap 32767: 16-bit index) |
| Dummys | 2500 | placements of models that have an object.dat entry | same | Pools.cpp [R]; FLA | FLA, OLA |
| Objects | 350 | dynamic objects | spawn fails | Pools.cpp [R]; FLA | FLA, OLA |
| Peds / Vehicles | 140 / 110 | live | spawn fails | Pools.cpp [R]; FLA | FLA, OLA |
| ColModel | 10150 | one `CColModel` per model with a COL entry in a loaded archive, plus ped, clump and vehicle ones | `new CColModel` returns null; the loader writes through it (Q5) | Pools.cpp [R]; FLA "ColModels (10150)" [P] | FLA, OLA |
| PtrNode Single | 70000 | one per entity per 50 m sector it overlaps, plus LOD lists | no check in the reconstruction | Pools.cpp [R]; FLA | FLA, OLA |
| PtrNode Double / EntryInfoNode | 3200 / 500 | | | same | FLA, OLA |
| Task / Event / PedIntelligence / PedAttractors | 500 / 200 / 140 / 64 | AI | | Pools.cpp [R] | FLA, OLA |
| PointRoute / PatrolRoute / NodeRoute / TaskAllocator | gta-reversed 64 / 32 / 64 / 16; FLA ini 32 / 32 / 64 / 16 | | | **sources disagree** on PointRoute | FLA, OLA |
| Entity references | 3000 | `CReferences` | `RegisterReference` silently gives up when the free list stays empty | References.h [R]; FLA "(3000)" | FLA |
| Matrices / rwObjectInstances | 900 / 1000 | | | FLA | FLA |
| QuadTreeNodes / Collision links | 400 / 50 | | | FLA | FLA, OLA |
| VehicleStructs | 50 | distinct loaded vehicle models | FLA comment: crash "after minutes of playing" | FLA | FLA, OLA |

### Model, ID and file-slot limits

| Limit | Stock | Counts | Source | Raise by |
|---|---|---|---|---|
| Model info pointers | 20000 | all DFF model IDs | Models/ModelInfo.h [R] | FLA (32-bit IDs; changelog tags it HOODLUM) |
| IDE objs type 1 (atomic) | 14000 | `objs` definitions | ModelInfo.h [R]; FLA "(14000)"; spike 03 [M]: stock definitions fill it | FLA, OLA |
| IDE type 2 (damage atomic) / timed / hier / weapon | 70 / 169 / 92 / 51 | | ModelInfo.h [R]; FLA | FLA, OLA |
| Vehicle / ped models | 212 / 278 | | ModelInfo.h [R]; FLA | FLA, OLA |
| 2dfx effects | 100 | | FLA "(100)" | FLA, OLA |
| Resource ID layout | DFF 20000, TXD 5000, COL 255, IPL 256, DAT 64, IFP 180, RRR 475, SCM 82; total 26316 | streaming ID space; TXD IDs start at 20000, COL 25000, IPL 25255, DAT 25511 | Streaming.h, constants.h [R]; FLA "[ID LIMITS]" | FLA only |
| COL slots | 255 (stored in 8 bits) | COL archives plus COLFILE lines | ColStore.cpp [R]; earlier research [M]: stock uses 251 | FLA |
| IPL slots | 256 | text and binary IPL files | constants.h [R] | FLA |
| TXD slots | 5000 | | constants.h [R]; earlier research [M]: 3276 used | FLA |
| IMG archives | 8 | | constants.h [R]; FLA | FLA; ModLoader merges |
| Extra objects directory | 550 (`EXTRA_DIR_SIZE`) | archive files with no IDE definition. The message "Too many objects without modelinfo structures" is logged when a directory is full (Directory.cpp); that it is this directory in spike 02 is [I] | constants.h, Directory.cpp [R]; FLA "(550)" | FLA, OLA |
| Cutscene / clothes directories | 512 / 550 | | FLA | FLA, OLA |
| Streaming memory | exe default 50 MB (`ms_memoryAvailable = 50 * 1024 * 1024`); `stream.ini` is meant to override. The work copy's stream.ini says `memory 13500` and `devkit_memory 13500`, which gta-reversed reads as kilobytes (about 13 MB). **Unresolved which is effective**: in the reconstruction `ReadIniFile` runs in `CGame::Init1` (Game.cpp:425), but the 50 MB assignment sits in `CStreaming::Init2`, called from FileLoader.cpp:1351 during `LoadLevel`, which is later, so 50 MB would overwrite the ini value. FLA labels stock as "(50)" | Streaming.cpp `ReadIniFile` [R]; [M] | (a) `stream.ini`; FLA, OLA |
| Streaming buffer | sized from the largest entry in any IMG | Streaming.cpp [R] | (a) |

### Placement, LOD and world grid

| Limit | Stock | Notes | Source |
|---|---|---|---|
| World bounds | -3000..3000 | `CEntity::Add` clamps bounds to -3000 and 2999 | Entity.cpp [R] |
| Sector grid | 120 x 120 of 50 m; 16 x 16 repeat sectors (vehicles, peds, objects) | | World.h [R] |
| LOD (big building) grid | 30 x 30 cells of 200 m | confirmed | World.h [R] |
| IPL instances per file | 4096 | `gpLoadedBuildings` array; FLA "(4096)". LOD indices are file-local | IplStore.h [R]; FLA [P] |
| Entity index arrays | 40 | one array per **parent text IPL that holds LODs**; a binary stream IPL's LOD indices point into its parent's array (`def.staticIdx`), so every stream file needs its parent text IPL loaded | IplStore.h/.cpp [R]; FLA "(40)" |
| Big building rule | an entity with LOD children **or** `camera LOD multiplier x draw distance > 300` becomes a big building: collision off, persistent, owns its colmodel | `LinkLods` and `CEntity::SetupBigBuilding`, FileLoader.cpp / Entity.cpp [R]. The camera multiplier defaults to 1.0 (Camera.h); the menu draw-distance slider spans 0.925 to 1.8 (MenuManager_Input.cpp). Whether the slider feeds that multiplier when IPLs load is **not verified**. If it does, a tile at 299 stops being safe above a multiplier of 1.003 [I] | [R] |
| LOD distance | 300 (`MAX_LOD_DISTANCE`), fade 20, invisible-entity 30; FLA key "LOD distance = 300.0" | | constants.h [R]; FLA |
| One-child LOD | the LOD model's own collision is deleted and the child's is assigned to it | | FileLoader.cpp `LinkLods` [R] |
| Big-building scan | the normal sector scan is cut at 300 m whatever the far clip; only the big-building scan uses the full far plane | | Renderer.cpp `ScanWorld` [R] |
| World map size | 6000 (FLA keys for world, paths, radar, water, "Renderware world map size (20000)", sector and LOD sector size) | the earlier research says FLA's world-size patch is HOODLUM-only | FLA only |

### Renderer lists

| List | Stock size | Source |
|---|---|---|
| Invisible entities | 150 | Renderer.h [R]; FLA "(150)" |
| Visible super LOD | 50 | same |
| Visible LOD (entities with LOD children) | 1000 | same |
| Visible entity (everything else) | 1000 | same |
| LOD render list | about 1021 entries (8 bytes each between `PC_Scratch`+24 and +0x2000); the size is **my arithmetic** [I]; OLA lists `LodRenderList` as adjustable [P] | Renderer.cpp [R] |
| Alpha list / boat alpha / alpha entity / underwater alpha / really-draw-last | 20 / 20 / 200 / 100 / 50 | FLA ini [P] |

The four main arrays sit end to end in memory (0xB745D8, 0xB74830, 0xB748F8, 0xB75898), so an overflow of one spills into the next, and the entity list runs on into unrelated data. The reversed `assert`s check the counts; the real exe probably does not. [R]+[I]

### Paths, zones, water, radar, other

| Limit | Stock | Notes | Source |
|---|---|---|---|
| Path areas | 64 files `nodes0..63.dat` in an IMG, 750 x 750 m, SW corner at (-3000,-3000), row major; plus 8 interior areas | the `data\paths\` copies are ignored | gtamods [P/S]; PathFind.h [R] |
| Car path links (navi nodes) per area | **1024** (10-bit id); 64 areas (6-bit) | | gtamods ("limits the number of Navi Nodes ... to 1024 per area file and the number of files/areas to 64") [P/S]; PathFind.h [R]; APE tutorial [S] |
| Links per path node | 15 (4-bit count) | | PathFind.h [R] |
| Node position | int16 in 1/8 m: about +/-4096 m; navi nodes have no Z | | wiki; CompressedVector.h [R] |
| Link length | one byte, whole metres | | wiki |
| Lanes per direction | 3 bits each | | PathFind.h [R] |
| Densest stock area [M] | 985 navi nodes, 2889 nodes, 6328 links | read from the 64 stock files | [M] |
| Node file size | 20 + 28*nodes + 14*navi + 8*links + 1152 bytes, padded to 2048 inside the IMG | **fits all 64 stock files**; the wiki's +960 variant fits only 57 (padding hides the difference), so the wiki omits a second 192-byte tail | [M] against PathFind.cpp `LoadPathFindData` [R] |
| Map / navigation zones | 39 / 380 (zone infos 380); zone coordinates are int16 | not a limit inside +/-3000 | TheZones.h, Zone.h [R]; FLA |
| Water | 301 quads, 6 triangles, 1021 vertices, list 701; 12 x 12 blocks of 500 m; 70 blocks rendered outside the world | | WaterLevel.h [R]; FLA [P] |
| Radar | 12 x 12 tiles; 175 blips; 64 sprites | a 6 km map is exactly the stock tile grid | Radar.h [R] |
| Enex | 400 | stock uses 376 per earlier research [M] | FLA |
| Occluders | 1000 map, 40 interior, 28 active | stock occluder data stays when stock objects go (MTA wiki) | Occlusion.h [R]; FLA |
| Cull attribute zones | 1300 (mirror 72, tunnel 40) | | FLA |
| Timecycle boxes | 32 | | FLA |
| Pickups / stunt jumps / car generators / garages | 620 / 256 / 500 / 50 | | Pickups.h, Garages.h [R]; FLA; sannybuilder docs |
| Coronas | 64 | | FLA |
| Collision vertex coordinates | int16 / 128: about +/-256 m from the model origin | | CompressedVector.h [R] |
| Collision per entry in a loose COL file | 32 KB static read buffer in `LoadCollisionFile`; FLA "Collision size (32768)" | IMG-streamed archives use the stream buffer | FileLoader.cpp [R]; FLA [P] |
| Far clip | 16-bit in timecyc (32767 ceiling, spike 01 [M]) | see Q2 for the altitude clamp | Timecycle.cpp [R] |
| Script limits | main segment 200000 bytes per docs.sannybuilder.com; FLA's ini says 270000 (**sources disagree**); running scripts 96, globals 16381 | | https://docs.sannybuilder.com/scm-documentation/gta-limits [S]; FLA |

### The seven questions

**Q1. NW corner (-3000..-2750, 2750..3000), long-range object crashes at 0x5A0A23.** Answer: **could not determine; no known explanation found.**
- The grid is as you guessed: 30 x 30 LOD cells of 200 m. [R] World.h. The NW tile sits in LOD cell (0, 29). The clamp and index maths in `CEntity::Add`, `GetLodSectorX/Y`, `IterateLodSectorsOverlappedByRect` and `CRenderer::ScanBigBuildingList` (which bounds-checks 0 to 29) are symmetric. I found no code path that treats the four corners differently. [R]
- gta-reversed's hook list places 0x5A0A23 inside `CObject::ProcessSamSiteBehaviour` (hooked range 0x5A07D0 to 0x5A0B50), not in lighting code. The list only holds hooked functions, so the address could be in an unhooked neighbour, and I could not check plugin-sdk (no local copy). The "player lighting" label from the spike does not match what I can read. [R]+[I]
- No forum or wiki statement about a bad NW cell was found.
- Discriminating tests (my suggestions): (1) put the stand-in on tile 552 alone with draw distance 299 and no LOD link; (2) reorder placements so tile 552 is neither last in its file nor the 576th object; (3) test the other three corners with the same file order; (4) log the pointer that faults to see whether it is a stale colmodel or LOD index. Q4 describes `LinkLods` handing a child's colmodel to a one-child LOD, which is one place an entry could go wrong.

**Q2. Camera more than about 600 m up renders only sky.** Answer: **a code-read lead that conflicts with spike 01; low confidence.**
- `CTimeCycle::Update` (Timecycle.cpp, near line 494) clamps the weather far clip: when the camera's **world Z** is above 200 and the far clip exceeds 1000, it is blended toward 1000, reaching exactly 1000 at Z 500 and staying there. [R]
- **Conflict.** Spike 01's camera was about 400 m above east Los Santos (roughly Z 400 to 440). By the clamp, a 32000 far clip would fall to roughly 9 to 11 km there, yet that run saw the 10 km marker clearly and the 20 km marker faintly. So either the clamped value does not reach the RenderWare camera's far plane in the real exe, or the far plane is not the cut-off that decides those objects. I could not settle it: in gta-reversed the RW camera far plane is set from `FindFarClipForCoors` only at spawn and enex (GameLogic.cpp:535, EntryExit.cpp:441) and at start (2000, Game.cpp:643); the per-frame transfer from the timecycle value to the camera is in code that is not reconstructed. [R]
- Other contributors that need no clamp: ordinary tiles have draw distance 299, so from 600 m up none is within its own draw distance; and with a far plane near 1000 and the camera level, the lower view edge may meet the ground beyond 1000 m when the camera is 600 m up, which looks like pure sky. [I]
- It is world Z, not height above ground. For Lock Haven (terrain to Z 388, ring to 588) any camera on a hilltop or in an aircraft is affected if the clamp is real.
- Data files cannot change a hard-coded clamp (no FLA key). An ASI plugin (b) could hook it.
- Test (my suggestion): fixed camera at Z 150, 350 and 550 with the 5, 10 and 20 km markers in view, at three pitches (level, 20 and 45 degrees down), with far clip 32000 and again with far clip 1000. If the markers survive at 350 and 550, the clamp is not what you hit.

**Q3. 0x553969 fault with a 32000 far clip on the stock map.** Answer: **good (code-read plus one inference).**
- 0x553969 lies inside `CRenderer::PreRender` (0x553910; next function 0x553A10), which calls `PreRender()` on every entity in the visible LOD, entity, super-LOD and invisible lists. [R] Renderer.cpp.
- The ordinary sector scan is limited to 300 m (`MAX_LOD_DISTANCE`) whatever the far clip; only the big-building scan uses the full far plane. [R] So a longer far clip adds only big buildings. LOD parents go to the visible LOD list (1000), other big buildings to the entity list (1000). The stock city has thousands of big buildings, so the first lists to overflow are those two, then the LOD render list (about 1021). [R]+[I]
- The real exe likely has no bounds check and the arrays are adjacent, so overflow leaves garbage pointers that `PreRender` then calls. That fits a fault in `PreRender`. [I]
- Stock list sizes: 150 / 50 / 1000 / 1000 and about 1021 (table above).

**Q4. Object with real collision faces and draw distance above 300 crashed at 0x571BA0.** Answer: **no documentation found; mechanism partly read.**
- 0x571BA0 is about 0x30 bytes into `CEntity::RegisterReference` (starts 0x571B70), which walks the entity's reference list and the global free list. [R] Entity.cpp. gta-reversed does not say how a long-range object arrives there with a bad pointer.
- What the code does with long-range objects: `LinkLods` calls `SetupBigBuilding` for anything with LOD children or multiplier x draw distance above 300. That sets collision use off, marks it persistent and says the model owns its colmodel. [R] So the engine itself drops collision on a long-range object; nothing I read documents collision on one as forbidden or allowed. `LinkLods` then, for a LOD with exactly one child, deletes the LOD model's own colmodel and assigns the child's. A long-range object whose colmodel is also registered in a streamed COL slot may therefore have two owners. [R]+[I]
- Rule that fits both spikes: long-range models get bounds-only collision (or none), tiles stay at draw distance 299 with a stand-in as parent. Caveat: see the multiplier note in Part 2.

**Q5. Collision model allocation, and cost per IDE definition.** Answer: **mechanism likely; the 9959 versus 10150 difference is not explained.**
- Cost is per COL entry, not per IDE line. At start `CColStore::LoadAllBoundingBoxes` calls `LoadAllCollision`, which requests, loads and removes every COL slot; `LoadCollisionFileFirstTime` creates one `CColModel` per entry that matches a defined model. These objects persist: `RemoveCol` only calls `RemoveCollisionVolumes`. [R] FileLoader.cpp, ColStore.cpp.
- A cache `MODELS\CINFO.BIN` can replace that pass: `CColAccel::cacheLoadCol` creates one `CColModel` per cached entry. The state selection code is not reversed. FLA has "Disable CINFO.BIN and MINFO.BIN loading". The work copy has no `models/*.bin`, so the cache is probably not in play. [R]+[M]
- Spike 02 shadowing the exterior COL archives removed the pressure, which fits: no archive entries, no colmodels. Step 3 of that recipe is the experimental confirmation. [M]
- Other allocators draw from the same pool: ped models (PedModelInfo.cpp), clumps with embedded collision (CollisionPlugin.cpp), vehicles loaded during play. The ring spike's null write at 0x537D12 lies in `LoadCollisionModelVer3` (starts 0x537CE0); its caller 0x5B515C lies in `LoadCollisionFileFirstTime` (0x5B5000 to 0x5B51E0), which does `SetColModel(new CColModel)` then dereferences `*mi->GetColModel()`. A null from a full pool would produce exactly that write. That is **consistent, but not shown**: eight new models cannot exhaust 191 free slots unless the pool was already nearly full at that point, and I could not establish the timing. [R]+[I]
- Not explained: why the stock map ends at 9959 while the no-placement build fills 10150. Candidates: cache state, or colmodel sharing that only happens when placements exist. The plugin should log the pool at each stage.
- No documentation of "cost per IDE definition" exists in anything I read.

**Q6. Writing nodes*.dat by hand or tool.** Answer: **format well documented; no turnkey generator found.**
- Format: 20-byte header (nodes, vehicle nodes, ped nodes, navi nodes, links), 28-byte nodes (vehicle first), 14-byte navi nodes, 4-byte links, a 768-byte filler, navi links (10-bit navi id, 6-bit area), link lengths, intersection flags. [P/S] https://gtamods.com/wiki/Paths_(GTA_SA)
- Pitfalls: at most 1024 navi nodes per file and 64 files; create car nodes before ped nodes (APE tutorial: "NEVER place PED Path before CarPath"); navi-node links run from the higher area/node id to the lower, "especially on area boundaries"; write the sections in the order the loader reads them: links and filler as (links + 192) four-byte entries, then navi links (links x 2 bytes), then **link lengths as (links + 192) bytes, then intersection flags as (links + 192) bytes**. The wiki shows only one 192-byte tail; the missing block sits between link lengths and intersection flags. All 64 stock files fit the loader's layout (Part 2 [M]); corrupt files only crash when the player enters the area because areas stream; files must live in an IMG ("rebuild the archive every time"); mission and interior paths are separate. [P/S]
- Tools: see Part 1. Fresh networks were made with APE (recorded in game), Max scripts (splines to nodes), or converted from another game's paths (SAxVCxLC, United). I found no tool that builds nodes from map data; the format is simple enough to write directly.
- Total conversions: United "completely new path for cars and peds" then "Fixed Paths"; S&S added paths region by region and merged them; Project Eagle "remade" LC and VC paths and still listed "Cars ignore traffic lights (not a bug, path data in progress)" in 1.2. [P]
- Capacity [M]: the densest stock area (1000-ish navi nodes) is what a generated dense town per 750 m square will hit; FLA's extended path format lifts it (c).

**Q7. Savegames when map and script are replaced.** Answer: **blocks read; how conversions cope is only partly documented.**
- A SA save writes, in order: script state, entity pools, garages, game logic, `ThePaths` (node switches), pickups, restarts, radar, zones, gangs, car generators, player, stats, set pieces, streaming, ped types, tags, IPL store, shopping, gang wars, stunt jumps, entry-exit, radio. Each is indexed by slot, ID or array position. [R] GenericGameStorage.cpp `GenericSave`. A save from another map or main.scm would point at models, enex, garages, zones and global-variable offsets that no longer match. [I]
- Conversions: S&S "Original GTA SA save games can't be loaded" and "Fixed the Main.scm, now games can be saved and loaded"; Project Eagle added a save "sideloader" for custom stats; SAxVCxLC warns that faults "copy from savegame to savegame like a virus"; United lists "Fixed the savegame bug"; FLA has "Make save of variable size". [P]
- Practical rule: new game each run (already so), stamp the build, refuse saves from another build. Not tested by me.

---

## Part 3. What this means for us

### Plain assessment

**Well-trodden ground.** Replacing the map by dropping gta.dat lines and shadowing archives; terrain as tiled DFF and COL; IDE and IPL formats; the node file format (documented, with tools to read and view paths); IMG building through ModLoader or fastman92's console; radar tile replacement; an own `main.scm`. Everything in our spikes sits here. Big conversions use binary streamed IPLs and re-export cities in pieces to cure crashes.

**Hard or fragile on a stock exe.**
- Anything that raises counts past defaults. Every large conversion I found used FLA, and the biggest also shipped its own exe. The nearest to our constraint, SAxVCxLC, keeps the exe but needs FLA.
- The distance story: far clip above 1000 only works below Z 200; the visible lists hold 1000 each; long-range objects have special rules (collision forced off, one-child LOD swaps colmodels).
- Paths: no generator exists, and a dense area sits near the 1024 navi-node cap.
- Shops and interiors depend on stock script threads (earlier research).
- Savegames do not survive a map swap; every conversion says so.

**Limits that force design choices, with realistic budgets for 6 x 6 km on a stock exe.** These budgets are my inference from the numbers above; they assume the stock exterior is stripped as in spike 03.

| Budget | Stock hard limit | Realistic design target |
|---|---|---|
| Static instances loaded at once | Buildings 13000, Dummys 2500, 4096 per IPL file, 40 entity-index arrays | Binary streamed IPLs, each under 4096 instances. On stock, a stream file's LOD indices point into its parent text IPL (spike 02's 0x405CB6 fault fits), so at most 40 parent text IPLs can carry LODs; put LOD stand-ins in few parents and children in streams of those parents. The loaded set around the player should stay under about 8000 |
| PtrNode Single | 70000 (one per entity per overlapped 50 m sector) | A 250 m tile costs about 25; an average building 2 to 4. Budget about 15000 loaded entities and keep long strips out of the sector lists |
| Unique models | 14000 in the object store; TXD 5000 | After stripping the exterior, a few thousand unique models; each costs an ID, a TXD slot and, with collision, a ColModel |
| Collision models | ColModel pool 10150. Spike 02's 9-tile empty world (stock gta3.img, exterior COL archives shadowed) used 3419 [M]; spike 03 reports no pool figure | **Estimate**: about 6000 spare. If a one-child LOD hands its colmodel to the child, 576 tiles plus 576 stand-ins cost nearer 576; I assume the worst case of 1152, leaving about 5000 for buildings and props. Share collision between repeated buildings. To do: log the colmodel pool on the slim base archive |
| Collision size | 32 KB per loose entry; +/-256 m of the origin | 25 m grid tiles fit; denser grids need splitting |
| Long-range objects in view | visible LOD and entity lists 1000 each; LOD render list about 1000 | Keep any view well under 500 long-range objects; do not let all 576 stand-ins be in range at once; prefer a few large ring bodies |
| Path nodes | 1024 navi nodes per 750 m area, 64 areas, 15 links per node | A centred 6 km map fills exactly the 64 areas. Aim for at most about 800 navi nodes per area (stock peak 985): main roads plus grid streets at roughly 60 m node spacing |
| Zones, enex, cull, occluders, water, radar | 380 / 400 / 1300 / 1000 / 301 quads / 12 x 12 | None binds a 6 km town. Strip stock occluders and cull zones with the stock exterior |
| Alpha-sorted entities | 200 | Glass, fading LODs and water-edge props can reach it; test |

**Where a limit adjuster helps and where it does not.**
- Helps: ColModel, Buildings, Dummys, PtrNode, visible, LOD and render lists, alpha lists, IPL and COL slot counts and per-file instances, ID and TXD counts, extra objects directory, water counts, extended path format, world map size (FLA only), streaming memory, collision size. OLA's ini lists pools, lists, water, entities per IPL, collision size and memory, but has no world size, ID range or path keys. FLA's ID and world-size keys are tagged HOODLUM-only in its changelog. The work copy's `gta_sa.exe` is 14,383,616 bytes [M], which matches the commonly cited size of the 1.0 US HOODLUM exe; I did not hash it.
- Does not help: the altitude far-clip clamp (no key), depth precision and fog at range, the NW stand-in crash (cause unknown), the 16-bit far clip ceiling, the interiors and shop script dependency, savegame compatibility, and bugs in the adjuster itself (Project Eagle blames a fist-fight crash on FLA).
- A stock-exe-only 6 x 6 km town looks feasible for terrain, roads, a few thousand buildings and a short ring if collision is shared and IPLs are streamed. The first limit to bind is ColModel (about 6000 spare), then PtrNode and the 1000-entry lists in dense views, then navi nodes per area.

### Could not determine

- Why a stand-in on the NW tile crashes (Q1); which function 0x5A0A23 really belongs to.
- Why the stock map uses 9959 colmodels while the no-placement build fills 10150 (Q5).
- Whether the draw-distance slider feeds the load-time multiplier behind the "big building" rule (affects the 299 rule): the multiplier is read in Renderer.cpp and FileLoader.cpp but no assignment exists in the reconstructed source.
- Which streaming memory value is effective (stream.ini 13500 KB versus the 50 MB set in `CStreaming::Init2`, which the reconstruction runs after the ini is read).
- Object counts or areas for Project Eagle, S&S, United, Underground and VCS PC; their world-size settings (only SAxVCxLC's ini is public); whether United, Underground and VCS PC ship a patched exe; any developer write-up of Project Eagle's internals.
- Anderius, Alien City, GTA V map conversions, Criminal Russia, OpenVice internals; a from-scratch total-conversion tutorial.
- Whether the work copy's exe is the HOODLUM build (size matches; not hashed).
- Hard-coded model ID ranges (peds, cars, weapons) were not re-verified here; earlier research measured IDs up to 18630 in use.
- The binary IPL file format was not re-read here; only the stock loading mechanism is confirmed from `IplStore.cpp`.

## Owner's note on distribution (2026-11-24)

On the takedown risk recorded above: this project ships a tool, not a map. Each user
builds their own map locally from their own game files and from open map data, and
shares recipes, never built maps. That is the position the project rules already
enforce (no game assets in the repo or in releases).
