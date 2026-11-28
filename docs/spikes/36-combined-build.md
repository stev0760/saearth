# Spike 36: the first combined build, and the in-game truth for the overnight work

Date: 2026-11-27. Map: Lock Haven. Code: commit `266f6de` (the overnight work of spikes
29 to 35), plus the small uncommitted changes listed under "Changes made". Game: the
work copy, stock 1.0 exe through DXVK, unattended and muted through
`tools/spikes/run_unattended.py`. Words used: **seen** (in a picture I looked at),
**logged** (from the plugin's runtime log), **measured** (offline, on built files),
**inferred** (my reading, not checked).

Each overnight agent built and looked at its own build only. This spike builds
everything together, checks the combined output offline, then checks each feature in
the game.

## Result in short

- The combined build builds, is deterministic, and boots and plays without a crash
  through 8 unattended runs and the benchmark. There were 0 faults in every runtime log.
- The pools at game init (**logged**): building 10,567 of 13,000, dummy 1,912 of 2,500,
  colmodel 4,767 of 10,150, pointer nodes 76,335 of 140,000 (raised), txd 3,705 of 5,000.
- These **pass in game**:
  - the exit-sign text;
  - the switchback stair walked up and down (the spike 30 landing fix);
  - pumps at all 6 fuel sites;
  - the map-edge put-backs (on foot east and west, under the floor, aircraft);
  - the edge fence and closure stopping cars;
  - walking to the starter house door and entering it;
  - the wardrobe;
  - a house purchase (charged once);
  - weather following the map's list;
  - the stop, one-way, no-entry, street-name, railway and crossing signs;
  - night without glow;
  - chain-link and generated fences solid for the player and cars.
- **Saving is not safe, and the reason is new.** The plugin's user-files redirect does
  not hold. The game's user-folder buffer goes back to `Documents\GTA San Andreas User
  Files` after the plugin sets it, so the save gate stays shut (no save can be made).
  **Logged:** the buffer holds the Documents path. **Inferred:** the owner's settings
  file is therefore still exposed in ordinary play (menu quit, radio change). Documents
  was unchanged in every run (listed with hashes before and after).
- New problems that belong to no one's list:
  - motorway traffic queues at the edge closure instead of turning round;
  - pumps stand on the sidewalk in front of a shop door;
  - a canopy stands on grass beside its empty pad;
  - a utility pole stands in the middle of a sidewalk;
  - the shopping centre is one huge blank wall;
  - an all-white picture after the aircraft turn-round.

## 1. The command

Harness build, the spike 27 flag set plus `--safe-houses`, every default-on switch left
on. Script: `local/spikes/c36/build.sh <label> [recipe.json] [extra options]`. It wraps
`tools/spikes/realterrain.py` without copying reports into the library, like spike 35's
`run.py`. `build2.sh` is the same through spike 34's `local/spikes/e34/build.py`, which
also saves a pickle of the layers for `edgeaudit.py`.

    python tools/dev.py py local/spikes/c36/run.py recipes/lock-haven-pa.json --out local/spikes/<label> \
      --lod-col --lod-tiles "$(cat local/spikes/lod-tiles.txt)" --ring-km 20 --far-clip 22000 \
      --roads --water --buildings --props --surfaces --tree-lods --zones --parked --airfield \
      --rail-freight-only --rail-boxcars --rail-max-speed 12 \
      --shops ammu_nation,burger_shot,cluckin_bell,well_stacked_pizza,tattoo,gym,twenty_four_seven \
      --garages --safe-houses

The builds:

| Build | What | Time | Notes |
|---|---|---|---|
| `c36a`, `c36b` | the command above, the committed tree, built at the same time | 1,187 s, 1,190 s | each slowed by the other |
| `c36f` | the same, after the fence keep-out change (below) | 1,260 s | with a layer pickle (`local/spikes/c36/c36f.pkl`); **the installed build** |
| `c36s` | `c36f` plus a recipe copy with `settings.safe_houses.saving = true` (`local/spikes/c36/recipe-saving.json`) and `--shops ...,clothes_shop,barber` | 1,252 s | for checks 9 and 10; fingerprint `a708b9cfd90e9098` |
| product path | `saearth build lock-haven-pa` (the engine function `build_map` the app calls) on a copy of the library (`local/tmp-c36lib`, so the shared library was not touched) | 1,284 s | completes; 780 MB; 380 findings |

The map folder is 780 MB with 2,933 files (**measured**).

**Product path against the harness.** I compared the option sets
(`local/spikes/c36/optdiff.py`) and the outputs (`local/spikes/c36/product-vs-harness.txt`).
- The app defaults now switch on the same features as the harness command, safe houses
  included. They differ only in the ring: the recipe says `ring_km` 25, so the app
  builds a 25 km ring with a 27,000 m far clip, where the harness uses 20 km and 22,000 m.
- The larger ring lowers the lowest ring ground, so the datum moves and every Z in the
  map moves by about +1.5 m (`floor_z` 5.5 against 7). That changes 111 files.
- The library recipe's pinned place (`jay_street_bridge`) is in the product build only.
- Clothes shops, barbers and save points are off on both paths.

## 2. The build logs (`local/spikes/c36/c36a.build.txt`)

Every measure line, **measured**:

| Line | Combined build |
|---|---|
| stair measure | 7 walk pieces on a carriageway (the same 7 as every build since spike 30: mapped footways); 10 rails over a sidewalk; 5 door stairs with a straight run over 3 m (steepest 3.61 m); 0 objects on stairs or forecourts |
| kit measure | 3,510 objects and runs, 0 overlaps at zero margin |
| kit | 1,997 objects (1,500 poles), 1,513 fence runs 26,685 m (back lots 24,913 m) |
| road signs | 493 posts, 176 models (ids 4484..4667), 853 placements, 3 exit boards with stock text; 0 posts in a keep-out |
| seams (`tools/spikes/seams.py`, `local/spikes/c36/seams.json`) | ring rim -3.0 m, 0 m open, floor clearance 3.0 m, floor covers 100 % |
| map edge | 64 crossings, 110 guard objects, 24,000 m walled, 0 m unwalled; audit on the written collision: 24,000 of 24,000 probes blocked. `tools/spikes/edgeaudit.py` on `c36f` (`local/spikes/c36/edgeaudit.json`): 879 collision models, 1,184,375 faces, 24,000 of 24,000 probes blocked, 0 m open |
| water exits | 242 m of trapped shore in 6 stretches (536 m before beaches), 0 of 30 bodies with no way out, 9 beaches cut. `edgeaudit.py` agrees: 242 m in 6 stretches, the worst 124 m at (1933, 175), 106 m from a way out |
| safe houses | 12 houses, door markers on open ground 12 of 12, 0 picks without a reachable door |
| fuel | 6 picks: 2 canopies with 2 pumps each, 4 with pumps alone. The spike 30 pipeline fix writes them (`fuel.ipl`, 12 pumps) |
| forecourts | 14 of 16 drive-in picks |
| night look | 2,350 of 2,350 models with night colours, 2,117 lights |
| plant budget | at most 212 scatter faces in a 100 m disc (256 slots) |
| weather | profile continental, 64-hour list, starts on type 13 |

There were no warnings in the log. The findings file holds 380 entries, the same
categories as before.

**Ids and pools.**

- Model ids (**measured**):
  - the tiles use 2,390 ids; 10,026 of the 11,265 free ids are left;
  - the map defines 2,746 ids and the whole gta.dat 5,777;
  - **no duplicate model id or model name across every IDE gta.dat loads**, stock
    included (`local/spikes/c36/collide.py`).
- gta.dat: no duplicate line except the stock `SPLASH loadsc2`.
- Text IPL instances of the map: 12,147. By IPL:

  | IPL | Instances |
  |---|---|
  | terrain | 2,390 |
  | props | 6,654 |
  | kit | 1,997 |
  | road signs | 853 |
  | edge | 110 |
  | pickups | 45 |
  | bridges | 26 |
  | rail | 36 |
  | sprays | 15 |
  | fuel | 14 |
  | stand-ins | 5 |
  | ring | 2 |

- The build log estimates about 74,400 world-cell pointer nodes.

Pools at game init, **logged** in the game with the combined build:

| Pool | Used / size | Note |
|---|---|---|
| building | 10,567 / 13,000 (81 %) | not raised by the plugin. Spike 35's estimate was about 10,750; spike 31's `n31-final` logged 9,730, so this build has 837 more (mostly the 853 sign placements; not split further). 2,433 left |
| dummy | 1,912 / 2,500 (76 %) | the edge's movable objects and the kit's dynamic object are among them |
| object | 2 / 350 | |
| colmodel | 4,767 / 10,150 | |
| pointer nodes (single) | 76,335 / 140,000 | raised from 70,000 by the plugin; the stock pool would overflow |
| pointer nodes (double) | 2,092 / 3,200 | |
| txd | 3,705 / 5,000 | |
| streaming at the town sweeps | 130 to 163 MB of 384 | |

The plugin raises only the pointer-node pool and the two render lists (1,000 to 4,000).
The building pool at 81 % is the limit to watch. A larger map or a denser town (Cochem)
will reach it first.

**Determinism.** `c36a` and `c36b` were built at the same time from the same tree.
`tools/spikes/outhash.py` finds them byte for byte the same (2,933 files). `c36f`, built
after my change, is also the same as `c36a`.

## 3. Collisions between features

`local/spikes/c36/collide.py` scans the built folder offline: placed instances of
different IPLs within 1 m of each other, and objects within 1.5 m of house doors, exits
and for-sale signs. `chainlink.py` lists objects on a chain-link piece's length. Found,
**measured**:

- Sign posts against sign posts: 184 pairs. These are plates sharing a post (by design).
- Edge gate bars against gate boxes: 6 pairs (by design).
- Nothing within 1.5 m of any house door, exit or sale sign.
- **Kit fences were never a keep-out for the stages after the kit.** The sign stage
  places after the kit on the kit's own keep-out space. That space held the kit's point
  objects but not its chain-link pieces or its generated fence and wall runs. On Lock
  Haven the closest case is a no-entry post 0.31 m from a chain-link piece (not
  touching). The gap is general: a sign could stand in a fence on another map.
  - Fixed: `generate/kit.py` gets `fence_keep_layer(plan)`, with every chain-link piece
    along its plan box and every fence run along its centre line, grown by 0.15 m.
  - `build/glue/kitglue.py` adds it to the kit space after the kit is planned.
  - The sign measure in `generate/roadsigns.py` now also tests posts against kit fences.
  - Test: `tests/test_kit.py::test_fences_become_a_keep_out_for_later_stages`.
  - `python tools/dev.py check` passes (1,565 passed at the end, with the
    coordinator's version commit). The Lock Haven output is unchanged byte for byte
    (`c36f` = `c36a`).
- Found in game, not fixed (see section 5): the fuel canopy and pumps against the
  forecourt pad, and pumps on the sidewalk.

## 4. The plugin

Compiled from the committed sources (`main.cpp` with `bench`, `mapgame.cpp`,
`mapedge.cpp`) to `local/spikes/c36/plugin/saearth.asi` (md5 `e2e00ed4`). After the save
check failed, I added a log line that says why the save gate is shut. `KeepSaves` now
returns the gate's state when it changes, and `main.cpp` logs it. That build is
`local/spikes/c36/plugin/saearth-diag.asi` (md5 `43c3ec3e`) and is the one installed.

## 5. In game

All runs used the `c36f` build except run F, which used `c36s`. The shot lists are in
`local/spikes/c36/runs/`; `gen.py` writes them from the build's own places file, sign
list, house list and layer pickle. Pictures and logs are in `local/shots/c36-run<X>/`.
No run faulted: 0 `FAULT` lines in every runtime log, and every run ended with
`RESULT: shots done`.

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | Boot, new game, pools, streaming | **pass** | pools above; `limits: pointer node pool 140000`; `weather: the map's 64-hour list in all 5 regions` (run A log) |
| 2 | Exit-sign text (spike 35 item 1) | **pass** | All 3 boards read correctly from the approach: upright, not mirrored, centred, in front of the board (`c36-runA/text0_front15.png`, `text1_front15.png`, `text2_front15.png`). The text fades with distance (at 250 m the board shows no text, `text0_front250.png`). From behind, the board is plain white (`text0_behind15.png`; a bright white back face, cosmetic). After 700 m away and back the text is there and nothing crashed (`text0_back30.png`) |
| 3a | Edge put-back on foot | **pass** | **logged**: `out of bounds at (3040.0, -1000.0) on foot put back at the last safe place (2880.0, -1000.0)`; the same at the west edge |
| 3b | Below the floor | **pass** | `fell below the floor at (100.0, 100.0, 3.0) ... put back`. It was put back to the last safe place, which was 3 km away at the west edge: correct by the rule, but surprising |
| 3c | Aircraft | **pass** | `aircraft at (3150, 0, 242) turned round to (2880, 0), heading 90`, with the message (`heli_out.png`). That picture is otherwise all white: cause unknown |
| 3d | Edge fence and wall stop a car | **pass** | a car launched at 40 m/s from 100 m inside came to rest at x -2989.6 against the wooden edge fence (`car3_fence.png`) |
| 3e | Roadblocks | **pass** (look) | barriers, "CLOSED TO TRAFFIC" boards, the fence running off both sides (`place_edge_main.png`, `c36-runD/r92_day.png`); the motorway closure is visible from about 150 m |
| 3f | Traffic turning round | **fail (motorway)**, inconclusive (minor road) | Throughway east: 8 vehicles within 200 m all at about 0 m/s, queued at the closure, some drivers out of their cars (`car2_closure.png`). At the minor road, two cars' headings reversed between two samples 30 s apart (weak) |
| 3g | Boat at the wall in the water; apron | not exercised | the boat was in shallow water and moved 15 m; the apron probe stood inside the wall |
| 4a | Switchback stair, whole walk (landing fix) | **pass** | the player walked from the street (z 42.2) up the switchbacks to the door (z 48.9), past the landing where spike 30 fell off, and back down to the street, every step on the stair collision (`c36-runB` log `walk sw2_*`, `swdown_*`; `sw2_21.png`) |
| 4b | Pumps and canopies (pipeline fix) | **pass, with look problems** | pump objects (model 1686) logged within 25 m of 4 of the 5 forecourt places. The fifth (fuel 3) has its canopy and pumps 40 m from its forecourt place, seen there (`canopy3_view.png`). 12 pumps and 2 canopies written. Problems: at fuel 0 the pumps stand on the sidewalk right in front of the shop door (`fc_fuel_station_gers_08be...png`); fuel 3's canopy and pumps stand on grass 40 m from their own empty forecourt pad (`c36-runC/canopy3_view.png`); the sixth site has a canopy on grass with no pad (`canopy5_view.png`) |
| 4c | Spike 30 passes hold | **pass** | report 81/84 stairs, the moved door, the tree off the stair (`r81_cam.png`, `r84_cam.png`, `r93_cam_tree.png`); standing on a porch roof (`porch_roof_centre.png`); a Landstalker up the Pay 'n' Spray driveway (`spray_driveway`: arrived, roll at most 1.2 degrees, 4 wheels down) |
| 5a | Walk to the starter house door | **pass** | from the exit marker the player walked 6 m to the door marker and was inside the stock room (`door_used=SVSFSM`, area 6; `starter_inside.png`). Walked, not teleported |
| 5b | Wardrobe | **pass** | area 14, stock `warrobe` script running, back in the house with no wardrobe restart (`wardrobe_menu.png`, `back_in_house`) |
| 5c | Buy a house | **pass** | $200,000 to $185,000 once, "Property bought!" (`buy_after.png`) |
| 5d | Garage stores a car | **likely pass** | car driven into the box, player walked out, then 70 s 3 km away (vehicle pool 12 to 5). Back at the box a Landstalker stood at the same spot and heading (`cars garage_cars_2`: 3 m from the box centre, -25 degrees). Whether it is the stored car or one that never left the pool is **inferred**, not proven |
| 5e | Weather follows the list | **pass** | outdoors with the weather released, the list position moved 1 to 5 on the hour with types 14, 16, 14, 13 = positions 2 to 5 of the map's list (`c36-runE` log `scripts wx0..wx4`). Run C's attempt was invalid: its camera shots force the clock |
| 6 | Night and ring | **pass** at 3 spots | r90, r92 and a main street at 12:00 and 00:00 (`c36-runD/*_day.png`, `*_night.png`): no glowing ground or ring, lit windows, no sky through the ring. The pale-blue box at the rail yard (spike 31's note) is still there |
| 7 | Lived-in kit | **pass** for collision | Chain-link (`kit_chainlink_view.png`): looks right; the player walking into it stopped at the fence and slid along it, and a car stopped. The longest generated fence: player stopped, car stopped. Back-lot fence: car stopped; on foot inconclusive (the place faces the run's end). Poles stand along streets; one stands in the middle of a sidewalk (`main_day.png`, `main_night.png`). Clutter in the industrial yard is visible at 50 m (`yard_at*.png`). The industrial buildings round it are plain grey boxes |
| 8 | Signs, names, fronts, shopping centre | **pass** for signs, **look problem** for the centre | stop, one-way arrow, no-entry, street-name blades from both sides, railway advance and pedestrian crossing (`c36-runE/sign_*.png`). The shopping centre's west wall is one huge blank wall with tiny tenant boards and a wavy texture (`mall_west_wide.png`). My barber and bar cameras landed inside walls (no evidence) |
| 9 | Clothes shop and barber | **not proven** | built into `c36s`; the harness did not get the player through either door (`door_used` stayed empty at `barber_25` and `clothes_shop_24`); nothing bought. The same as spike 20 |
| 10 | Saving | **fail: user-files redirect does not hold** | below |
| 11 | Benchmark | **pass** (no fault, about the same as `n31-final` and `p30-after3`), one 1 s hitch | section 6 |

**The saving check in detail (runs F, F2, F3 on `c36s`).**

- Before every launch: no `gta_sa.exe` running.
- I listed `Documents\GTA San Andreas User Files` read-only (names, sizes, times, MD5) in
  `local/hold-c36/docs-before.txt`. Every run's log showed the redirect line `user files:
  ...\work-copy\saearth-user (settings ...)` with no warning.
- I bought the hotel suite ($200,000 to $175,000), entered it (area 5) and walked to the
  save spot of spike 32. No floppy and no save menu appeared, twice; nothing was saved.
- The plugin with the gate log (F3) logged `saves: gate shut: the user-files folder is
  not ours (E:\Users\...\Documents\GTA San Andreas User Files)`. After the plugin fills
  the exe's user-folder buffer (0xC92368) at load, something puts the Documents path
  back before the first menu frame. The plugin's own check then keeps the save gate
  shut, as designed.
- The reversed `InitUserDirectories` returns early when the buffer is not empty. The
  1.0 exe's function does not start that way (**measured**, read only from the work
  copy's exe): its first bytes at 0x744FB0 are `83 EC 0C 8D 44 24 00 50 E9 ..`, that is
  `sub esp,0Ch; lea eax,[esp]; push eax; jmp 0x406807` into the exe's protected code.
  There is no test of the buffer at the entry.
  - **Inferred:** the shipped 1.0 function refills the buffer whatever it holds, so a
    buffer filled before the call is not enough.
  - Another module (ModLoader, GInputSA) writing the buffer is not ruled out.
  - Fix direction: patch the function's entry to return our buffer (as the limits are
    patched), or keep a hook that restores the buffer and the save base before the game
    reads the settings. Then repeat check 10.
- Consequences:
  - no save can be made with our maps until this is fixed (safe);
  - the settings file is still the owner's, so the stock writes (menu quit, radio
    change) still go to Documents, as research found.
- Documents was unchanged after every run, the save attempts included
  (`local/hold-c36/docs-after-save.txt`).
- Load and the rebuilt-map refusal through the load menu were not tried: there was no
  save. The rebuilt-map help box ("This map was rebuilt. Saves of its older builds are
  kept ...") **is seen** in every `c36f` run, because the spike 32 save of build
  `2b2f410c` is in `saearth-saves`.
- Saving stays off by default (`SAVING_DEFAULT` unchanged).

**Also seen, belonging to nobody's list:**

- A "Respect - Lost / Upgraded" help box at the start of most runs (a stock stat message).
- Traffic queues at closures.
- Pumps on a sidewalk.
- A canopy beside its pad.
- A pole on a sidewalk.
- The mall wall.
- The aircraft white frame.
- At the Throughway closure, peds walking on the carriageway among the stopped cars.

**Pictures looked at.**

- All of run A.
- Runs B to E: every camera and place shot except some of the 22-frame walk sequences.
  Of those I sampled `sw2_21` and `swdown_10` and read the rest from the log.
- Run F: the barber and clothes entries and the save room.

Also seen, from the pictures:

- At the `sign_warn` spot a car hangs about 3 m above a slope in the woods
  (`c36-runE/sign_warn_ws_roadwarning_01.png`; cause unknown).
- The clothes shop door marker of `clothes_shop_24` stands in front of a windowless grey
  wall (`c36-runF/clothes_in.png`).
- Two "Fultz Auto Body" name boards stand free in the lot either side of a Pay 'n'
  Spray (`fc_pay_n_spray_osm_way_1546069290.png`).

## 6. Benchmark

`python tools/dev.py py tools/spikes/benchmark.py run --world lock-haven --copy
local/work-copy --runs 3 --label c36`, all six Lock Haven routes. The build was `c36f`
with plugin md5 `43c3ec3e`; spike 29 used `53b066c4`, spikes 30 and 31 `70f41c58`. The
same machine, DXVK, 2560x1440, draw distance 1.8. CPU before the runs was 5.5, 6.9 and
10.1 %; other load during them was 0.0 %. No fault in any run. The results are in
`local/bench/c36/results.md` and `results.json`.

| Route | c36 avg | 1 % low | 2-frame 1 % low | Worst ms | Frames >50 ms | Spread % | Spike 29 avg / 2-frame 1 % low / worst | n31-final avg / 2-frame 1 % low | p30-after3 avg / 1 % low |
|---|---|---|---|---|---|---|---|---|---|
| downtown | 106.4 | 46.2 | 68.4 | 38.7 | 0 | 2.5 | 81.6 / 48.7 / 41.9 | 104.4 / 63.8 | 102.4 / 42.9 |
| residential | 108.1 | 41.4 | 59.6 | **996.2** | 8 | 1.8 | 92.3 / 59.7 / 69.3 | | 106.8 / 46.9 |
| country_town | 116.7 | 50.6 | 77.4 | 32.4 | 0 | 0.7 | 104.8 / 72.3 / 27.5 | | |
| forest_road | 112.2 | 49.7 | 75.8 | 33.4 | 0 | 1.1 | 110.8 / 80.1 / 26.8 | 113.7 / 71.6 | |
| motorway | 108.7 | 48.1 | 71.2 | 36.3 | 0 | 3.2 | 104.8 / 64.4 / 60.8 | 105.8 / 65.3 | |
| densest | 104.8 | 46.1 | 67.9 | 30.1 | 0 | 3.7 | 83.9 / 55.9 / 33.4 | | |

Triangles a frame were 237k to 517k (spike 29: 108k to 295k). Streaming was 121 to 199
MB of 384 (spike 29: 83 to 154). Draw calls were 666 to 1,184, about the same as
before. Visible entities were 25 to 54 (spike 29: 18 to 33).

**Reading the table (measured, plus inference where marked):**

- The combined build is not slower than any earlier Lock Haven build on any route.
  Against spike 29 the averages are up by 1 to 30 %. That comparison is not like for
  like: other work and another plugin changed since then. Against `n31-final` and
  `p30-after3`, the nearer builds, the averages are within about 2 %.
- So the kit, signs, edges, safe houses and fuel together cost no frame rate that these
  routes can show. The triangles and the streaming memory did grow.
- **One hitch:** in run 2 of the residential route one frame took 996 ms (frame 6,659 of
  8,668, about 77 % along the route). The next 200 frames held 7 more over 50 ms. Runs 1
  and 3 of the same route had worst frames of 34 and 26 ms.
- The cause is not known. **Inferred:** a one-off stall (streaming, a DXVK shader
  compile or the OS) rather than a feature, as it did not repeat. It is the one
  stability mark on the build.

## 7. Still unverified

- A save and a load (blocked by the redirect).
- The load menu's refusal of an older build.
- Clothes and barber purchases.
- A boat and a swimmer at the edge wall in the water.
- The apron beyond the wall.
- Trains passing the wall.
- Bikes jumping the fence.
- Whether the garage car was stored or just stayed in the pool.
- Pumps exploding.
- Pole headings against the road.
- The 30 m pop-in of crates and drums measured against distance (only seen at 50 m).
- First-person floor flicker.
- Cochem with the combined feature set.

## 8. Most visible remaining problems, in priority order

1. **The user-files redirect does not hold** (saving blocked, settings file still
   exposed). Find what rewrites 0xC92368 after the plugin loads (watch the address, or
   patch `InitUserDirectories` to return our buffer), then repeat check 10.
2. **Motorway traffic queues at the edge closures** instead of taking the turn-round
   links. Traffic stands still and drivers get out: very visible on the Throughway.
3. **Fuel canopies and pumps against their forecourts.** Pumps alone stand on the
   sidewalk in front of the shop door. A canopy stands on grass next to its own empty
   pad, and one canopy has no pad. Rule wanted: the canopy and pumps on the pad (try the
   pad first), and pumps never on a walk or in front of a door.
4. **The shopping centre** reads as one blank wall with tiny boards.
5. **Utility poles on the sidewalk.** At least one stands in the middle of the walk.
6. The all-white picture after the aircraft turn-round (not known whether a player sees
   it).
7. The white back face of the exit boards; the plain grey industrial boxes.

## 9. What is installed

`local/work-copy`:

| Item | State |
|---|---|
| Map | `c36f` as a spike folder (`modloader/saearth-spike-c36f`), with its places and map settings beside the exe |
| App-installed map | `lock-haven-pa` (`n32g`), switched off and kept in `saearth-maps` |
| Plugin | `saearth.asi` md5 `43c3ec3e` (committed sources plus the gate log) |
| Backups | the previous plugin (md5 `70f41c58`), places file, map ini and `saearth-active.json` in `local/hold-c36/` |
| Reports | checked at the end, after the benchmark: `saearth-reports.txt` unchanged (94 lines, md5 71339d0e); `saearth-reports/` holds 94 files |
| Documents | `Documents\GTA San Andreas User Files` identical to the listing before the job (`local/hold-c36/docs-before.txt`, `docs-after.txt`) |
| Save | the spike 32 save under `saearth-saves/lock-haven-pa/2b2f410ce6af277d/` is untouched; no new save |
| `saearth-user` | holds a copy of the owner's settings file, made by the plugin on first use |

To go back to `n32g`: `python tools/dev.py workcopy clean`, then `python tools/dev.py
engine activate lock-haven-pa`, and copy `local/hold-c36/saearth.asi.70f41c58` to the
work copy's `saearth.asi`.

## Changes made (not committed)

- `engine/src/saearth/generate/kit.py`, `build/glue/kitglue.py`,
  `generate/roadsigns.py`, `engine/tests/test_kit.py`: the fence keep-out (section 3).
- `plugin/src/mapgame.cpp`, `plugin/src/main.cpp`: the save-gate state log (section 4).

For the coordinator:

- `GENERATOR_VERSION` was not bumped for the overnight default flips (kit, signs, edges
  and others change the output for the same recipe). The kit agent left that bump to
  you.
- On stop and speed-limit signs: the coordinator settled that no stock object exists
  (`docs/research/stock-road-signs.md`), so the generated plates are final; they read
  well in game.

## Files

- Scripts: `local/spikes/c36/` (`build.sh`, `build2.sh`, `run.py`, `optdiff.py`,
  `collide.py`, `chainlink.py`, `gen.py`, `runs/*.shots.txt`).
- Logs: `local/spikes/c36/*.build.txt`, `*.run.txt`, `c36a.hash.json`, `seams.json`,
  `product-vs-harness.txt`.
- Pictures: `local/shots/c36-runA` to `c36-runF3`.
- The best: `local/shots/c36-best/` with `index.txt`.
