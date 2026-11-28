# Pickups and collectibles: how the stock game makes them, and the candidate layer

Date: 2026-11-25. Engine code and documentation only; the game was not run for any of
this.

The owner wants everything the stock sandbox has transplanted onto a generated map, each
as a layer the user can see and adjust on the world map (STATUS, "vision"). This note
covers the planning layer that now exists (candidates and a seeded default layout for
weapon pickups, armour, bribes, parachutes, the four collectibles, unique stunt jumps
and hidden special vehicles), what the stock game does for each kind, and what the game
writer will have to do later.

Marking used below:

- **gta-reversed**: read in the gta-reversed checkout (`local/reference/gta-reversed`,
  `source/game_sa/`), used as documentation of the stock exe (owner approved, no code
  copied). File and function named.
- **Documented**: public modding documentation, URL given.
- **Counted**: counted by a throwaway script decode of the user's own stock files
  (`data/script/main.scm` opcodes, text IPLs and IDEs, the binary IPLs inside
  `gta3.img`), read-only, nothing kept or copied. Not checked in game.
- **Inference**: my own reasoning. Not tested.
- **Measured**: computed here on the cached Lock Haven data.

## 1. What was built

| Piece | Where |
|---|---|
| Rules: kinds (stock count, min, max, spacing, per-zone share, start preference, difficulty range and mix, seeded jitter) and site rules | `data/pickups/stock-pickups.txt`, format in `data/pickups/README.md`, parser `generate/pickup_rules.py` |
| Sites: typed spots generated from the map's layers, with placement checks, measures, difficulty inputs | `generate/pickup_sites.py` |
| Candidates: sites scored per kind, reasons in fixed text, graded difficulty | `generate/pickup_candidates.py` |
| Default layout: targets, seeded order, spacing, district share, difficulty mix, hand choices | `generate/pickup_selection.py` |
| Bridge that loads the layers from the cache (until map assembly moves into the engine) | `generate/pickup_inputs.py` |
| Engine functions (CLI `saearth pickups ...`, JSON-RPC, MCP) | `api/pickups.py` |
| World map layers `pickup_picks`, `pickup_candidates` | `api/markers.py`, `app/src/lib/WorldMap.svelte` |

Engine functions: `list_pickup_kinds`, `scan_pickup_spots` (cache only),
`list_pickup_candidates`, `get_pickup_selection`, `choose_pickup_spot`,
`move_pickup_spot`, `add_pickup_spot`, `clear_pickup_choice`. Hand changes are
override-log entries in layer `pickups`, keyed by candidate ID; they survive a rescan,
and an entry whose candidate is gone is reported as an orphan, never dropped. The scan
writes `<map>/model/pickup_candidates.json`; no SA file is written.

### Site types and placement

Sites come from: the elevation (hilltops with prominence and view drop, cliff edges),
water (under water on a 20 m lattice with the bed depth the water stage would carve,
dry banks, islands), bridges (dry ground under the deck near each end, the deck),
buildings with decided heights (roofs graded climb / jump / from the air, landmarks,
the yard and the wall behind a building away from its street front), roads (beside
alleys, past dead ends, on the carriageway every 120 m, stunt jumps), land-use areas
(park, wood, cemetery, sport, grass, farmland, scrub, car parks), the airfield, railways
(yards and sidings, running lines) and places (OpenStreetMap and Overture points, plus
the map's picked service spots for `near:service=...` conditions).

Every ground site is checked against: building footprints, vehicle carriageways at the
game's drawn width (`widen_for_game_lanes`, so nothing lands on the widened tarmac),
railways (2.5 m bed plus 1 m), runways, water, and a 60 m margin inside the map edge
(nothing is solid past the edge). A failing site is nudged up to 11 m, else dropped.
`road` sites (bribes) and `jump` sites sit on the carriageway on purpose; roofs sit in
their building; underwater sites must be in water and off any causeway.

Each candidate carries a height rule, not a z: `surface` (`ground`, `wall`, `under_deck`,
`deck`, `roof` with the roof height, `underwater` with the depth below the level,
`road`), `ground_m` (the elevation, or the water level, in the elevation data's metres;
the writer subtracts the build's datum) and `float_m` (snapshots float 3 m up).

### Why the IDs are keyed as they are

These positions are generated, not mapped, so there is no feature ID to borrow. A site
ID is `<type>:<anchor>` and a candidate ID `<kind>/<site id>`. The anchor is the mapped
feature the site comes from plus a role (`roof:<building id>`, `dead_end:<road node>`,
`under_bridge:<bridge way>@<cell>`), and for sites spread along or across a feature a cell
of a fixed lattice (`road:<way>@<col>_<row>` on 120 m, alleys on 40 m, areas on 150 m
blocks). Roads are anchored on the way's own ID (`RoadEdge.source_id`), not the edge ID,
whose `#segment` suffix changes when a junction on the way changes, and the point is the
way's point nearest the cell centre, so splitting the way changes nothing (tested).
Terrain and water sites use the lattice cell alone (`hilltop:dem@<col>_<row>` on 25 m,
`underwater:water@...` on 20 m, shores on 40 m): a water body's ID is its smallest member
feature, which a newly mapped overlapping water feature would change. So an ID changes only when its own feature changes or a
lattice site moves to another cell; a new building elsewhere or a re-tagged shop renames
nothing (tested: adding a house adds candidates and renames none). The player start only
moves scores, never IDs.

### Stunt jumps

A take-off is a dead end, the outside of a bend of 35 degrees or more, or a crest (the
road climbs 3% and then falls 3%, change 8% or more), with a straight run-up of at least
50 m. The car is flown as a point mass at 30 m/s (own estimate) off the road's own climb
when it climbs at least 5 degrees, else off a placed ramp (14 degrees, 0.8 m lip, marked
`needs_ramp`). A jump is kept when it flies 25 m or more, rises 2 m over the ground,
clears every building, lands on dry ground at most 35% steep inside the map, and is worth
it: a natural take-off, a drop of 3 m or more, or water, a road or a railway under it. Each
jump carries take-off, heading, run-up start, landing point and box size, a camera point
25 m to the side, launch angle and what it crosses: what the IPL JUMP line or opcode
0814 needs (section 3).

## 2. Lock Haven (measured)

Scan of the cached Lock Haven data on a copy of the library: about 50 s, 26,530 sites,
layer file 6.7 MB, two scans byte-identical. Player start: the `spawn` of the last build.
Default layout, seed 0 (districts: how many zone districts the picks fall in, and the
most in one):

| Kind | Stock | Picks | Easy / medium / hard | Districts (max) | Where the picks went |
|---|---|---|---|---|---|
| Oyster | 50 | 50 | 15 / 20 / 15 | 17 (13) | under water (river, depth 1 to 4 m) |
| Horseshoe | 50 | 50 | 15 / 20 / 15 | 20 (10) | roofs 31, under bridges 9, hilltops 6, islands 3, cliff 1 |
| Snapshot | 50 | 50 | 38 / 2 / 10 | 17 (10) | landmarks 29, roofs 9, hilltops 5, bridge decks 4, islands 3 |
| Spray tag | 100 | 100 | 100 / 0 / 0 | 27 (20) | back walls 85, under bridges 15 |
| Unique stunt jump | 70 | 70 | 9 / 59 / 2 | 16 (18) | 233 candidates; nearly all need a ramp |
| Police bribe | 49 | 49 | all easy | 14 (10) | on roads, near the picked police stations first |
| Body armour | 47 | 47 | 36 / 2 / 9 | 20 (9) | rail yards 17, behind sheds 13, roofs 9, others |
| Parachute | 8 | 8 | 6 / 0 / 2 | 6 (3) | hilltops 6, tall roofs 2 |
| Melee | 51 | 51 | all easy | 23 (11) | alleys 20, sport grounds 11, bars and other places 7, behind buildings 7 |
| Gifts and tools | 85 | 85 | all easy | 29 (11) | parks, behind buildings, cemeteries, grass |
| Pistol | 15 | 15 | all easy | 7 (4) | alleys and dead ends near the start |
| Shotgun | 15 | 15 | all easy | 5 (4) | behind country houses, a field |
| SMG | 22 | 22 | 21 / 1 / 0 | 7 (6) | rail yards, under bridges |
| Thrown | 25 | 25 | 24 / 1 / 0 | 11 (7) | rail yards, industrial yards |
| Rifle | 10 | 10 | 6 / 4 / 0 | 4 (3) | cliffs and hilltops, far out |
| Assault rifle | 12 | 12 | 10 / 0 / 2 | 6 (4) | rail yards, roofs, far out |
| Heavy weapon | 16 | 16 | all hard | 7 (4) | high roofs, far out |
| Health, adrenaline | 0 | 0 | | | no free-roam stock pickup; candidates exist |
| Hidden vehicles (land, air, boat) | estimates 20, 12, 4 | 6, 3, 2 | | | rail yards, airfield, hilltops, river bank |

Totals: 505 pickups (of 620 slots), 100 tags (of 150), 70 stunt jumps (of 256), 11 car
generators (the build already makes 450 of 500).

**Follow-up the same day (owner's answer to question 1): targets follow density too.**
The target is now stock x area factor x density factor, where the density factor is
the map's buildings per km2 over 300, clamped to 0.25 .. 1: the measure the service
spots use. The kind's `min` stays a floor, and the target never exceeds the area-scaled
stock count. Lock Haven (5585 buildings, 155 per km2, factor 0.517), picks before and
after: oyster, horseshoe, snapshot 50 to 26 each; spray tag 100 to 52; stunt jump 70 to
36; bribe 49 to 25; armour 47 to 24; parachute 8 to 4; melee 51 to 26; gifts 85 to 44;
pistol and shotgun 15 to 8; SMG 22 to 11; thrown 25 to 13; rifle 10 to 5; assault 12 to
6; heavy 16 to 8; hidden vehicles 6, 3, 2 unchanged (their `max` was already below).
In all 686 to 359 picks: 260 pickups, 52 tags, 36 jumps, 11 vehicles. The table above
is the layout before this change.

What I looked at on the world map (screenshots `local/shots/worldmap/40-...` to `44-...`):
oysters lie in the river, spread along it; under-bridge horseshoes sit at the ends of the
Jay Street bridge; the river island holds a horseshoe and a snapshot; spray tags cluster
downtown and in industry; stunt jumps (arrows) spread over the whole map. Tuned on the way
(rules, not the map): cliffs dominated horseshoes and snapshots (Lock Haven's ridges give
900 cliff edges), so cliffs score lower and snapshots no longer use them; rail yards took
too much armour; tags only go on walls (a tag is a model on a wall); every site keeps 60 m
off the map edge; the candidate cap keeps the best of each difficulty band and of each zone
district, so a kind's mix and its zone spread can be met (before that, 57 of 100 tags fell
in one district); road and alley sites are taken one per road way per lattice cell, so a
new junction on a road does not rename them; water sites are keyed on their lattice cell
alone, because a water body's ID is its smallest member feature and changes when a new
overlapping water feature is mapped.

Not right yet:

- Copernicus GLO-30 is a surface model, so buildings and trees show in it. Downtown
  "crests" may be roof lines, not road crests: several picked jumps take off on downtown
  streets. The build grades roads on its own terrain; the jump finder should use that
  graded terrain once map assembly is in the engine.
- Spray tags are all easy (a back wall is on foot, hidden 1); the 15% hard share in
  their mix cannot be met with the current difficulty grading.
- Roof sites use the centroid; a roof that is pitched may not hold a pickup there.
- Hidden vehicles: the space around the spot is not checked.

## 3. How the stock game creates and tracks each kind

### Common facts (gta-reversed)

- The pickup array holds 620 pickups (`MAX_NUM_PICKUPS`, `Pickups.h`); collectibles,
  weapons, armour, bribes, save disks and info icons all share it. Past 620 the game
  creates no more pickups and does not crash (documented, https://gtamods.com/wiki/0213).
- Pickup types (`ePickupType`, `Pickup.h`; same table at the gtamods 0213 page): 2
  ON_STREET, 3 ONCE, 15 ON_STREET_SLOW, 20 SNAPSHOT, and others. After collection an
  ON_STREET pickup comes back after 30 s (`CPickup::Update`); for ON_STREET_SLOW the
  transcribed value is 36 s for non-bribes, which may be a transcription of 6 minutes
  (uncertain).
- Script opcodes (`Enums/eScriptCommands.h`): 0213 create pickup, 032B create pickup
  with ammo, 0214 has been collected, 0958 snapshot, 0959 horseshoe, 095A oyster, 0814
  add stunt jump, 014B / 014C car generators, 0702 / 0703 tag percentage and status in
  an area.
- Where the stock world comes from (counted): all 50 snapshots, 50 horseshoes, 50
  oysters, 70 stunt jumps and the free-roam weapon, armour and bribe pickups (371 pickup
  calls, nearly all type 15) are created once by the INITIAL mission of main.scm at a new
  game. Car generators come from INITIAL and INITIL2.

### Weapon pickups (counted; models from `Enums/eModelID.h`)

Type 15, created by INITIAL: melee 51 (knuckles 4, golf club 4, nightstick 7, knife 4,
bat 3, shovel 10, pool cue 3, katana 7, chainsaw 9); gifts 58 (flowers 39, cane 17,
two dildos); thrown 22 plus 3 satchels; pistols 15; shotguns 15; SMGs 22; assault 12;
rifles 10; heavy 16; spraycan 3, extinguisher 4, camera 20; parachute 8 (on high
points). The jetpack is created only by missions. The data file groups gifts and tools
into one kind of 85 (58 + 27) and thrown with satchels into 25. No stats track them.

The IPL `pick` section also exists (`CFileLoader::LoadPickup`, `id x y z`, one
ON_STREET pickup with default ammo), but its id is a separate weapon table (documented,
https://gtamods.com/wiki/PICK), it cannot place armour, health or bribes, and the stock
map uses it only five times. A pickup save overwrites the whole array on load (below),
so PICK pickups only matter on a new game.

### Body armour, health, police bribe, adrenaline (gta-reversed and counted)

- Armour (model 1242): 47 in INITIAL. Fills armour to the maximum; not picked up when
  armour is within 0.2 of it (`GivePlayerGoodiesWithPickUpMI`, `CanPlayerPick`).
- Bribe (1247): 49 in INITIAL. Wanted level minus one and stat 182
  (NUMBER_OF_POLICE_BRIBES) plus one; not picked up at no stars.
- Health (1240): no free-roam heart in the stock game; about 21 in missions. The data
  file has it with stock 0 (none by default).
- Adrenaline (1241): the engine supports it (20 s of adrenaline mode), the stock script
  places none. Stock 0 in the data file.

Owner question: should a sandbox map add health and adrenaline anyway (GTA tone first
says stock, which has none)?

### Spray tags (gta-reversed and counted)

- 100 stock tags, all in Los Santos text IPLs, instances of 8 tag models in
  `dynamic2.ide` (flag IS_TAG, 0x100000).
- Any entity with a tag model registers itself with `CTagManager::AddTag` when its model
  is set; no script call. At most 150 tags (`MAX_TAGS`). A tag counts as sprayed when its
  alpha passes 228; the game itself shows "n of total" where the total is the number of
  registered tags. Stat 322 (TAGS_SPRAYED). The completion reward is script: weapons in
  the Johnson house and better-armed gang members (documented in walkthroughs).
- Save: `CTagManager::Save` writes the count and one alpha byte per tag in registration
  order; `Load` skips the count and reads as many bytes as the current map has.
  Inference: a save made with a different number of tags misaligns the save and the
  load fails at the next block check; the same number in another order puts the sprayed
  states on the wrong tags.

### Snapshots, horseshoes, oysters (gta-reversed and counted)

- 50 of each, created in INITIAL by 0958 / 0959 / 095A. Horseshoe model 954, oyster 953;
  snapshots are pickups of type SNAPSHOT (20).
- Horseshoe: stat 241 plus one, luck (233) up by 1000 / total (242), $100 each, $100,000
  for all (gta-reversed; gtamods says $10,000: uncertain). Oyster: stat 243 against 244,
  $100 each, $100,000 for all. Snapshot: `CPickups::PictureTaken` takes the nearest
  SNAPSHOT pickup within 20 x 90 / camera FOV metres whose 0.2 m sphere is visible;
  stat 231 against 232.
- The totals (232, 242, 244) are never set by main.scm, and gtamods says the total is the
  number placed, so the create opcodes most likely raise the total (inference). A map
  with fewer than 50 then still completes the set.
- Completion rewards are script pickups in the main segment (weapons at the Four Dragons,
  the Doherty garage; oysters give lung capacity and girlfriend tolerance): these belong
  to the story script, which our maps do not run.

### Unique stunt jumps (gta-reversed and counted)

- 70 stock jumps, all from 0814 in INITIAL, reward 500 each. No stock IPL has a `jump`
  section, but the loader reads one (`CFileLoader::LoadStuntJump`): 16 values, start box
  (min xyz, max xyz), landing box (min xyz, max xyz), camera xyz, reward.
- At most 256 jumps (`STUNT_JUMP_COUNT`). A jump arms when the player drives a car (not a
  boat or aircraft) into the start box fast enough; the camera cuts to the fixed point
  in slow motion; reaching the landing box marks it done, pays the reward, stat 145
  (found: 144), $10,000 for all.
- Save: the whole jump records (boxes, camera, reward, done and found flags) are saved.
  Inference: an old save keeps the old jumps' geometry.

### Hidden special vehicles (gta-reversed and counted)

At most 500 car generators (`NUM_CAR_GENERATORS`); only those not from streamed IPLs are
saved. The stock special vehicles (Hunter, Rhino, Hydra, Vortex, karts, Sea Sparrow and
others) are all script generators (014B), not IPL. A Lock Haven build already makes 450
parked-vehicle generators, so only about 50 are left: the data file keeps hidden vehicles
to 11 by default. That fits the same pattern cheaply, so it is in; the space around the
spot is not checked yet.

### Save-game implications (inference)

The pickup array (all 620 records), stunt jumps, script car generators, tags and stats
are all in the save, and the stock world is created once at a new game. A map's pickups,
collectibles and jumps therefore only appear on a new game, and a save from another
build of the map brings back the old ones (or fails to load when the tag count differs).
Treat saves as tied to one map build and start a new game per map version.

## 4. What the game writer has to do later

Done 2026-11-26: `docs/spikes/25-pickups-in-game.md`. Settled there in game: type 15
pickups come back after 6 minutes (bribes 5), not 36 s; the collectible commands raise
the totals; 0814 takes centre and half sizes; snapshots pay $100 each (gta-reversed's
$100,000 per photo is a transcription slip; $100,000 is the completion bonus).

1. **Pickups and collectibles from the script.** Our main.scm (`scm/minimal.py`) should
   create the picks at a new game, as INITIAL does: 032B / 0213 type 15 for weapons,
   armour and bribes (model per kind and variant; a weapon class kind needs a concrete
   weapon per pick, chosen from the variant list by the seed), 0958 / 0959 / 095A for
   snapshots, horseshoes and oysters. z from the height rule: ground or water level minus
   the build's datum, plus roof height, minus depth, plus float. The plugin could do the
   same instead of the script.
2. **Count limit.** Pickups other than tags plus save disks and info icons must stay under
   620; the selection reports the total (260 for Lock Haven since the density follow-up; 505 before).
3. **Spray tags as map objects.** A stock tag model placed in an IPL on the wall, facing
   out (the pick's heading), about 1.5 to 3 m up; it needs a collision entry like every
   placed object. At most 150. Tag order and count change the save (section 3).
4. **Stunt jumps.** An IPL `jump` line or 0814 per pick: a start box around the take-off
   (a few metres along the heading, at road height), the landing box from the landing
   point and box size (z from the terrain), the camera point raised about 6 m, reward 500.
   Jumps marked `needs_ramp` need a ramp object at the take-off, facing the heading; which
   stock ramp model fits is an open question (the catalogue survey has candidates).
5. **Hidden vehicles.** Car generators (014B, or IPL `cars` lines) with a model per
   variant, within the 500 budget shared with parked vehicles; check the space.
6. **Snapshots.** Nothing more than 0958 at the float height; the photo check is the
   game's own.
7. **Completion rewards** are story script; out of scope unless the owner wants them.

## 5. Open questions for the owner

1. Answered: targets also follow building density (section 2, follow-up).
2. Answered: health and adrenaline stay at none by default; the world map's "Add spot"
   control places them (and any other kind) by hand.
3. The player start for scoring comes from the recipe (`settings.player_start`), else
   the last build's spawn, else the map centre; `near:service=` conditions use the
   service picks as they stand at scan time. Both are inputs outside the recipe and the
   data snapshot (rule 8): the layout changes after a rebuild moves the spawn or the
   service picks change, until the next rescan. Should the recipe always name the start,
   and should the pickup scan run after the service scan as one step?
4. Answered: spray tags keep the even spread for now.
5. Saves are tied to one map build (section 3). Acceptable, or should the plugin rebuild
   pickups on load?
