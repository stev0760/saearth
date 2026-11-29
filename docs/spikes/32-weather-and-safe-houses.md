# Spike 32: the map's weather, safe houses and safe saving

Date: 2026-11-26 (night). Map: Lock Haven (test case only; every rule here is general).
Phase 1 was **offline only**: the game was busy with the benchmark, so nothing below was
run in the game yet. Marks: **measured** (read from the user's install, read-only, with
throwaway scripts in the scratch folder; nothing of it kept), **read** (gta-reversed as
documentation, no code copied; GTAMods), **built** (the engine wrote it and the tests or
a build check it), **inferred** (my reasoning; needs the game).

## Answer in short

| Part | Built | Status |
|---|---|---|
| Weather follows the map's mix | the build turns the recipe's mix (`settings.weather`, else the place's default profile) into a 64-hour weather sequence; the plugin writes it into the game's own weather lists | built and tested offline; **needs the game** |
| Safe houses | buyable houses at the `safe_house` picks: door into a stock house room, for-sale sign and price, radar icons, wardrobe, garage where the lot takes one, a free starter house, hand choice through the override log | built and tested offline; **needs the game** |
| Saving | per-map, per-build save folder through the plugin, a plugin-to-script gate, save points in the rooms | built; **save points OFF by default** until proven in game |
| Clothes shops and barbers | already in the door table; nothing new needed offline | wired (`--shops ...,clothes_shop,barber`), **not on by default**, needs the game |

## 1. Weather

### How the game picks its weather (read, measured)

- The exe changes the weather on the hour of the game clock. It keeps an old and a new
  type, blends from one to the other over the hour, and at each hour steps one entry
  along a list of 64 types (`CWeather::Update`, read). A forced type (script command
  `FORCE_WEATHER_NOW`, or the plugin's test mode) wins over the list.
- There are five lists, one per stock weather region (default, LA, SF, Vegas, desert),
  and the region comes from the camera position by stock city boxes
  (`CWeather::FindWeatherRegion`, read) that cover most of the -3000..3000 area our maps
  use. **Measured** in the user's 1.0 exe: five 64-byte lists at 0x8D5EB0, 0x40 apart, in
  `.data` (bytes, not the 16-bit type gta-reversed suggests), matching the stock lists
  in gta-reversed. Their FNV-1a hash (0x835EF5A9) is the plugin's check; the lists are
  not copied anywhere.
- Rain falls while either type of the pair is a rain type (8, 16); **lightning and
  thunder only come while both are** (read). Fog is type 9, sandstorm 19, cloud 15;
  13/14 are the countryside sunny types the stock default list uses.
- Our script used to force type 1 (sunny) for good.

### What the build does (built)

- `saearth.model.weather_cycle.weather_cycle(mix, map_id)`: 64 entries from the shares by
  largest remainder (every kind with a share gets at least one entry, a storm at least
  two). `rain` is laid as single rain entries between dry ones (showers, no thunder),
  `storm` as runs of two or three (the inner hours get lightning), fog and sandstorm in
  runs of one to three, cloud before and after rain where the mix has cloud for it, sun
  in between. Episodes are shuffled by a generator seeded from the map id (rule 8: same
  map, same weather; two maps with the same mix differ). Entry 0 is sunny whenever the
  mix has sun, so a new game starts sunny. 64 hours are 2 days 16 hours, so the same
  weather comes back at another time of day each cycle (the alignment repeats every 8
  game days).
- The build writes it as `[weather] list=` into `saearth-map.ini`.
- The plugin (`plugin/src/mapgame.cpp`, new; `main.cpp` only calls it) checks the five
  lists still hold the stock bytes and writes the map's list into all five at load, so
  the region no longer matters. The test mode's forced sunny shots still win.
- The script releases the weather (`RELEASE_WEATHER`, then
  `SET_WEATHER_TO_APPROPRIATE_TYPE_NOW`, which starts on entry 0) instead of forcing
  sunny.
- `BUILD_USES_WEATHER` is now True; the app's "builds do not use the weather yet" note
  is gone (the "test runs are always sunny" note stays, still true).

Lock Haven (no weather in its recipe, so the default for its climate class): profile
`continental`; the 64 hours are 33 sunny, 14 cloudy, 9 showers, 3 fog, 5 storm (two
storm runs); a new game starts extra sunny (type 13). Tested offline over 200 seeds per
shipped profile and four sunless custom mixes: the counts the build reports are always
what the hour pairs give the player. A mix with too few dry hours to keep showers apart
(for example rain only) gets storms instead, and the counts say so.

Without the plugin (or with an older one) the game falls back to the stock regional
lists (LA smog, SF fog and desert sandstorms in parts of the map). Every map that needs
the raised pools already requires the current plugin at install.

## 2. Safe houses

### Design (built)

From the agreed design: houses can be seeded by rule (the service scan's `safe_house`
picks, `stock=30 min=2 max=12 spacing=600` in `stock-services.txt`) or chosen by hand
(the existing override log of the service layer: `services add <map> safe_house x y`,
`services choose`, `services move`), and houses without a garage are valid.

- **The house** is a real building of the map: the pick's building; the door is found
  on its street side by the same machinery as the shop doors (`DoorFinder`, door
  points, entrances), the door marker 1 m out, the exit 4 m out facing the street.
- **The room**: one of the stock house rooms the map keeps (`savehous.ipl`), by size
  class: small (footprint up to 110 m2, or a flat or garage pick: `SVLASM`, `SVSFSM`),
  medium (to 200 m2: `SVLAMD`, `SVVGMD`, `SVSFMD`, `SVCUNT`), large (`SVSFBG`,
  `SVVGHO1`, `SVVGHO2`), suite for motels, hotels, guest houses (`SVHOT1`). Among rooms
  of one size the pick id chooses, so a house keeps its room when other picks change.
  Several houses may share a room (stock puts 8 doors on one).
- **The price**: base by size (12,000 / 30,000 / 70,000; suite 25,000) times the
  footprint against the class's reference area (0.75 to 1.5) times a factor by the
  zone's population type (rich 1.6, secluded rich 1.8, poor 0.6, gang land 0.5,
  countryside 0.8, business 1.2, posh shopping 1.4, else 1), rounded to 1,000, clamped
  to 5,000..150,000. The starter house is free. All numbers are text in
  `data/services/safe-houses.txt`.
- **The door** is shut at a new game and opened at purchase with
  `SET_CLOSEST_ENTRY_EXIT_FLAG`, which looks for the nearest marker in 2D only. So each
  house gets a search radius of at most 3 m and at most 0.45 times the distance to any
  other marker of the map (the stock interior markers included: they stand at stock
  coordinates inside our core); a door nearer than 2.2 m to another marker leaves the
  house out.
- **The sign**: the stock for-sale pickup 2.5 m out of the door with the price; the game
  shows "press to buy" and refuses on short cash or a mission (exe). The script charges
  the price only if the game did not (it compares the cash with the frame before), so it
  works whichever owns the money step (the research note's open question).
- **On purchase** (our thread `SAEHOME`): the sign goes, the icon turns from for-sale (31)
  to owned house (35), the door opens, the garage is switched on, the property-budget
  stat (15, the stats screen) rises by the price, `BUYPRO` ("Property bought!") or
  `HSUITE` for a suite, the stock mission-passed tune.
- **The wardrobe**: every stock room has a closet door named `CHANGER` into the shared
  changing room (area 14); the interior watcher now starts the user's stock `WARDROBE`
  script there (`shop CHANGER stream=WARDROBE start=WARDROBE area=14 load=0`). The
  watcher learned two general options: `area=` (match only on arrival in that interior:
  the way back is named `CHANGER` too) and `load=0` (no shop section by the door's name).
- **The garage**: a hide-out box (one game type per house: 16 types, each stores its own
  four cars) beside the front door, on the first side whose box is clear of every
  footprint and of the carriageway, where the front yard is at least 6.5 m deep; none
  for suites or where it does not fit. Shut at a new game, switched on at purchase.
- **The starter house**: the house nearest the new-game start (a house before a hotel
  suite; or `settings.safe_houses.starter = "<pick id>"`), owned from the start, free,
  and always in one of the cheapest stock rooms that still has a wardrobe, whatever the
  building's size (`starter rooms=SVLASM,SVSFSM` in the data file; owner's rule,
  2026-11-26 night: it "just needs to have a wardrobe").
- **Stable ids**: house `sh` + 10 hex digits of the pick id's hash; garage `s` + 6.
- **State for later co-op and story work**: all house state lives in one documented
  block of script globals (42000..43184: the save gate, cash, per house pickup, blip,
  owned; per room save pickup, up, wanted), which no stock streamed script the map runs
  touches (**measured**: the shop, clothes, barber, tattoo and wardrobe scripts reference
  globals only below 40,328).

### Lock Haven (built)

Build `local/spikes/n32-a` (own output folder, app defaults plus `clothes_shop,barber`,
nothing published to the library or installed): 12 houses from the 12 picks (11 by the
scan, 1 by hand), **6 with a garage** (hide-out types 16, 17, 18, 24, 25, 26) and **6
without** (3 hotel suites, 2 front yards too shallow, 1 with no clear side); prices
**15,000 to 67,000** (small 15,000; medium 22,000 to 29,000; large 58,000 to 67,000;
suites 20,000 to 25,000; the counts are from build `n32-a`, before the starter-room
rule, which changes only the starter's room); 6 rooms used, each with its stock save spot; door radii 3 m
(no conflict with any other marker). main.scm 99,799 bytes of the game's 200,000; the
script holds 11 for-sale signs, 11 door shut-offs and 11 door openings
(`read_house_script`). The shop table now has 8 entries (the wardrobe included). The
house layer is written beside the map as `safehouses.json`. No stock garage is kept by
the empty-world recipe (measured), so no hide-out type is shared.

### Hand choice (built)

A hand-chosen house is recorded as a hand-added safe-house spot
in the library map's override log (`local/library/maps/lock-haven-pa/edits.jsonl`, seq
8, spot `safe_house/user:96b2721960757d0d`), never in code; the door finder lands on
the building there. The spot itself stands in the front yard; the new hand rule (a
spot placed by hand within 15 m of a building takes that building) puts the house on
`gers:7b1e1fe6-85b3-4db1-a34c-a32f725b156f`, 3.4 m away, a medium house (SVVGMD), no
garage (front yard 5.2 m). As the **starter** it now takes a cheapest room (SVLASM or
SVSFSM, by its id) instead of SVVGMD. It is the starter (the house nearest the start;
hotel suites only count when there is no house). If it is the wrong building, `services
move lock-haven-pa safe_house/user:96b2721960757d0d <x> <y>` fixes it.

## 3. Saving

### The problems (from the research note)

- A save holds the script's globals and threads by byte position, and pickups, doors,
  garages, zones, tags and car generators by slot. Nothing checks it against the map
  being loaded; a save of another build scrambles or crashes the new one.
- The work copy saves into the owner's real save folder (Documents), so a save of ours
  could overwrite the owner's slots, and a stock save could be loaded into our map.

### The design (built; needs the game)

1. **A folder per map and build.** The build hashes the files a save depends on (the
   script, every `.ipl`, `.ide`, `.dat`, `.zon`, `.fxt` under the map folder, with the
   generator version) into a 16-digit fingerprint and writes `[saves] map= build=` into
   `saearth-map.ini`. The plugin points the game's save-file name buffer
   (`C_PcSave::DefaultPCSaveFileName` at 0xC16F18, **measured**: the 1.0 exe's
   `SetSaveDirectory` at 0x619040 writes exactly that address and `GenerateGameFilename`
   at 0x6190A0 reads it) at `saearth-saves/<map>/<build>/GTASAsf` in the work copy, in
   every menu and game frame (only while the buffer holds the game's own form or ours).
   Saves of our maps therefore never touch the Documents folder, the load menu of our
   map never shows the owner's saves, and a rebuilt map starts with empty slots: an
   older build's saves are never offered to it. A help box says once per session that
   older builds left saves behind. A map built before this change still gets a folder
   of its own (`<map>/unversioned`) once the new plugin runs.
2. **A gate the script checks.** While the redirect holds, the plugin writes a mark
   (0x53414553) into a script global every frame. The house thread puts a save point
   up, and opens the save menu, only after clearing that global, waiting and finding the
   mark back. Without the plugin, or with an older one, no save point ever appears.
3. **Save points**: the stock floppy disk (model 1277, type "once") at the room's own
   stock save spot, read at build time from the values the user's main.scm sets in the
   stock save-spot globals (**measured**: each of the ten rooms gets exactly its own
   spot; the next room is at least 19 m further), one per room an owned house leads to;
   after saving the player stands at the stock "out" spot.
4. **Default: off.** Save points appear only with `settings.safe_houses.saving = true`.
   The owner wants them **on by default once check 7 below passes**: that is one line,
   `SAVING_DEFAULT = False` to `True` in `engine/src/saearth/build/glue/houses.py`.
   The redirect itself is on whenever a map is active (it also protects the owner's
   saves from the load menu of our maps).

What remains before saving can be switched on by default: the game checks in section 5
(the redirect, the gate, a save and a load of the same build, a rebuild refusing the
old save, the Documents folder untouched).

## 4. Clothes shops and barbers

The door table already maps all six stock clothing chains by shop type and the barber
to their stock interiors and scripts; nothing new was needed offline. They stay out of
the default shop list until a purchase is seen in game (the owner's rule: only what was
tried goes on by default).

## 5. What needs the game (Phase 2)

Nothing here has been run in the game. About 60 to 75 minutes, muted, with a
**separate** check that the Documents save folder is unchanged (list it read-only
before and after; never write there). In order:

1. **Plugin log** (2 min): `weather: the map's 64-hour list in all 5 regions` and
   `saves: redirected to ...\saearth-saves\lock-haven-pa\<build>`.
2. **Weather** (10 min): release the test mode's forced weather (`weather -1`), step the
   clock through 6 to 8 hours, pictures each hour: showers, fog, a storm with lightning.
3. **Starter / hand-chosen house** (10 min): `house_starter`: owned icon,
   door opens into SVVGMD, closet `CHANGER` opens the wardrobe menu, clothes change,
   back into the house (the watcher must not restart the wardrobe there), out to the
   street at the door.
4. **Purchase** (10 min, research test 1): `house_sh991f219644` (2883.2, 906.4, small,
   $15,000, with garage): with cash, stand on the sign, Tab: cash falls by the price
   **once**, "Property bought!", icon 31 to 35, door opens; short of cash: refused.
   Shot group `houses` does the cheapest house unattended.
5. **Garage** (10 min): `house_garage_sh4690526c59` (-968.7, 605.4; house
   `house_sh4690526c59`, large, $67,000): buy, drive a car into the box, leave, come
   back: is it stored (doorless hide-out, untested)?
6. **House without garage**: `house_sh1d41c3249d` (1723.7, 1322.0, $22,000): buyable, no
   box. Hotel suite: `house_sh6cea9d8460` (372.3, -504.9, a chain hotel, $25,000):
   "Hotel suite purchased!".
7. **Saving** (20 min, needs a second build with `settings.safe_houses.saving = true`):
   floppy appears in an owned room only with the plugin; save; the file appears under
   the work copy's `saearth-saves/lock-haven-pa/<build>/` and nowhere in Documents; the
   load menu lists only that save; load it: houses owned, doors open, cash. Rebuild with
   one changed price: the load menu is empty, the help box about older builds shows.
8. **Clothes and barber** (10 min): `clothes_shop_<n>` and `barber_<n>` places of the
   same build: buy one item each.

Until 7 passes, save points stay off by default; then flip `SAVING_DEFAULT`.

Owner's answers (2026-11-26 night): the hand-chosen house as the free starter is right;
hotel-suite prices of $20,000 to $25,000 are fine; saving on by default once proven.

## 6. In game (2026-11-27, Phase 2)

Build `local/spikes/n32g` (app defaults, `--safe-houses`, shops plus `clothes_shop,barber`,
recipe copy with `safe_houses.saving = true`; fingerprint `2b2f410ce6af277d`), plugin
`local/hold-n32/plugin/saearth.asi` (md5 70f41c58; main.cpp with the benchmark `bench`
command and a weather field in the `scripts` log line, mapedge.cpp, mapgame.cpp). Four
muted unattended runs; no crash. Pictures and logs: `local/shots/n32-run1` .. `n32-run4`.

| Check | Result | Evidence |
|---|---|---|
| 1 plugin log | **pass** | `weather: the map's 64-hour list in all 5 regions (first 13)`, `saves: redirected to ...\saearth-saves\lock-haven-pab2f410ce6af277d` |
| 2 weather | **pass** | run 4, outdoors: list position 0,1,2,3,4 on the hour with types 13,13,14,16,14 = the map's list; rain type 16 at 15:00 (`scripts w1..w4`). Indoors (z above 950) the list does not advance (stock rule, run 3) |
| 3 starter / hand-chosen house | **fail (door)** | the starter's door marker stands under the roof of an attached lower building: the teleport lands on that roof (`n32-run1/starter_enter.png`), the door cannot be reached. The bought small house also missed: its marker was 2.2 m under the porch/stoop surface |
| 3b wardrobe | **pass** | through the suite's closet: area 14, the stock wardrobe script running (`warrobe`), back in the room with no wardrobe restarted (`n32-run2/wardrobe_menu.png`, `back_in_suite`) |
| 4 purchase | **pass** | sign and price shown (`n32-run1/buy_before.png`), Tab: cash 200,000 to 185,000 (the price once), "Property bought!" (`buy_after.png`); with $100: refused, cash unchanged; suite: 200,000 to 175,000 and the door leads in (`door_used=SVHOT1`, area 5, `suite_inside.png`). The exe takes the money; the script did not charge twice |
| 5 garage | **inconclusive** | car left in the box stayed in the vehicle pool while the player was 380 m away, so storage was not exercised |
| 6 no-garage house / suite | **pass** (buy) | no box written for them; suite bought and entered |
| 7 saving | **not safe yet** | the floppy appears only with the plugin's gate; the save menu lists 8 empty slots (the owner's 6 saves are not offered, `n32-run2/save_menu2.png`); a save went to `local/work-copy/saearth-saves/lock-haven-pa/2b2f410ce6af277d/GTASAsf1.b` and no `GTASAsf*.b` in Documents changed; a "rebuilt" map (other build id) shows the help box (`n32-run4/older_saves.png`). **But the game rewrote `Documents/GTA San Andreas User Files/gta_sa.set` (the settings file) at the moment of saving** (md5 d2e83c65 to 4726bc2b; size the same); tests stopped there, nothing deleted or restored. Load was not tried |
| 8 clothes / barber | not run | out of time |

What follows:

- Door markers: the build now puts a house marker on the drawn door's step (porch deck,
  stoop, stair top) within 3 m (`door_ground`, tests pass); not yet seen in game: the
  rebuild `n32h` failed in another agent's work in progress
  (`ne-us-small-town.txt:252: unknown entry 'roadsign'`). A door under another
  building's roof needs a rule too (move the marker or pick another face); open.
- Saving stays **off**: before `SAVING_DEFAULT` can flip, the plugin must also keep the
  game's settings file out of Documents (redirect the whole user-files folder for our
  maps, or restore it), and a load must be seen in game.

## 7. After the game checks (offline, 2026-11-27)

### The whole user-files folder (built, compiled to scratch; needs the game)

- **How the exe finds it** (read in gta-reversed `FileMgr.cpp`, measured in the 1.0
  exe): one function, `InitUserDirectories` (0x744FB0), fills three 256-byte buffers once
  (0xC92368 the user-files folder, 0xC92268 its Gallery, 0xC92168 its User Tracks) and
  returns the first; while the first is not empty it returns it without looking at
  Documents. Every user file goes through it: `CFileMgr::SetDirMyDocuments` (settings
  `gta_sa.set`, the stats page, screenshots, user tracks) and the save directory set at
  start-up. The exe calls it from exactly three places (0x538860 `SetDirMyDocuments`,
  0x619075, 0x747470), all by `call`; the function's code addresses the three buffers.
  So there is a single source: fill the buffers before the game's first call.
- **What the plugin now does** (`RedirectUserFolder` in `plugin/src/mapgame.cpp`, one
  call in `main.cpp`): with one of our maps active, at load it points the three buffers
  at `<work copy>\saearth-user` (and its `Gallery`, `User Tracks`), so the game neither
  reads nor writes the owner's Documents folder. On first use it **copies** the owner's
  `gta_sa.set` there (the source is only read; an existing copy is kept), so controls
  and video settings carry over. Saves still go one level further, to
  `saearth-saves/<map>/<build>` (unchanged). The save gate stays shut unless the user
  folder is ours as well. The log line says `user files: ... (settings copied ...)` and
  warns if the game had already read its folder before the plugin loaded (then the
  settings were read from Documents once; writes still go to ours).
- **Is the change seen in run 3 ordinary?** Yes. The stock game writes `gta_sa.set` in
  ordinary play (read in gta-reversed): on quitting through the menu
  (`DrawQuitGameScreen`), on every radio station change (`ScrollRadioStations`) and on
  most settings toggles (`MenuManager_Process`, `MenuManager_Input`), and the save menu
  is one of those paths. Our unattended runs end by closing the game without the menu,
  which is why the earlier runs left it alone. So any session of the work copy, the
  owner's own play included, has been rewriting the owner's settings file all along;
  the new redirect ends that too.
- Before flipping `SAVING_DEFAULT`: one run to see the log line, a save and a load of the
  same build, and the Documents folder identical before and after (listing, sizes,
  times, hashes).

### House doors (built, tested offline)

- The house marker now uses the door **as the facades draw it** (`DoorSpot` of the house's
  building, after the streetscape has moved doors more than `move_rise` above the ground
  down their wall, `spikes/30`): the marker stands in front of the door on its step (porch
  deck, stoop, stair top or sill), so marker and drawn door agree.
- A door is rejected when its marker, its exit, the for-sale sign or the 2.5 m approach in
  front of it lies inside any building footprint (another building's roof over it, as at
  the hand-chosen house in run 1) or the exit would be on the carriageway; the next drawn door
  is tried (nearest the street door first), then the street door the shops use. A house
  with no reachable door is not a safe house at all, so never the starter.
- Measure in the build log: `door markers on open ground: N of N`, and the picks left
  without a reachable door. Lock Haven (build `local/spikes/n32i`, offline): **12 of 12**
  markers on open ground, 0 picks without a reachable door; the starter's marker moved
  onto its porch deck (z 40.0, was 39.3 on the terrain) and the small house's onto its
  stoop (55.4, was 54.1). Headroom is not measured beyond footprints: a house's own porch
  roof over its deck is expected. In run 1 the starter "door on a roof" was the harness:
  `hold ... ground` looks down from 1500 m and lands on the porch roof; the in-game check
  must **walk** from the exit to the door (`walk`), not teleport onto it.

### What the garage test must do to exercise storage

Run 2 did not exercise it: the car never left the vehicle pool (the player went 380 m
away for 20 s). The game stores a hide-out's cars and removes them
(`CGarage::StoreAndRemoveCarsForThisHideOut`, 0x449900, read; called from
`CGarages` when a hide-out is left) and brings them back when the player returns; the
hide-out branch of the garage update is not reversed in gta-reversed, so the exact
trigger (door closed, player distance) is inferred. The test should: buy the
house; drive the car fully into the box and stop; get out and **walk** out of the box
(not teleport) so the garage sees the player leave on foot; wait 10 s near it (the close
state); then go more than 400 m away for at least 60 s of game time so the car is
streamed out and its pool slot freed (log `cars` far away: the model must be gone from
the pool); come back near the box and wait 10 s; log `cars` near the box. Stored: the car
is there again (a fresh vehicle, the same model and colours). Then the same with a
second car to see the slot count. A doorless box may never "close"; if nothing is
stored, the next step is a garage door model.

## Files

New: `engine/src/saearth/model/weather_cycle.py`, `engine/src/saearth/scm/houses.py`,
`engine/src/saearth/generate/safe_houses.py`, `engine/src/saearth/build/glue/houses.py`,
`data/services/safe-houses.txt`, `plugin/src/mapgame.cpp`,
`engine/tests/test_safe_houses.py`, this note.

Changed (small edits): `scm/minimal.py` (house thread, weather release, watcher `area`
and `load`), `scm/shops.py`, `generate/shop_doors.py`, `build/glue/services.py`,
`writers/mapsettings.py` (`[weather]`, `[saves]`), `model/weather.py`
(`BUILD_USES_WEATHER = True`), `build/pipeline.py`, `build/options.py`
(`safe_houses`), `tools/spikes/realterrain.py` (`--safe-houses`, shot group `houses`),
`plugin/src/main.cpp` (four calls, the `tab` key), `plugin/build.py` (compiles every
`src/*.cpp`), `data/services/stock-doors.txt` (wardrobe), READMEs,
`engine/tests/test_build.py`. Library (not code): the hand-added spot in
`local/library/maps/lock-haven-pa/edits.jsonl`.

Saves live in the work copy (`saearth-saves/`); installing, switching or removing maps
leaves them alone (checked in `setup/profiles.py` and `tools/workcopy.py`), deleting the
work copy deletes them.
