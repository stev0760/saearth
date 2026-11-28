# Spike 3: stock shops behind generated doors, and respawn points from the service picks

Date: 2026-11-25. Map: Lock Haven (the full test build). Game: stock 1.0 US exe, our ASI
plugin, ModLoader, the slim base archive (`tools/spikes/baseimg.py`), the engine's own
main.scm. Every in-game result below was seen in unattended, muted runs through
`tools/spikes/run_unattended.py`; pictures and logs are in `local/shots/<label>/`
(the best ones copied to `local/shots/spike20/`). Marked **read** where something was
only read (gta-reversed, the user's own script files, documentation) and **inferred**
where it is my reasoning.

## Answer in short

A stock shop works behind a generated door on our map, with our own main.scm, without
touching the user's install and without copying any game file into the map folder:

- the door is one `enex` line with the stock marker name; the stock interior (kept by
  the existing empty-world recipe) is entered and left through it;
- the game itself loads the shop's prices (shopping.dat) on entry;
- the shop logic is the user's own stock streamed scripts (script.img, untouched), which
  our main.scm starts with a small interior watcher thread written by the engine. Our
  main.scm only has to carry the user's own streamed-script table (names and sizes) and
  model-name table, read from their main.scm at build time.

Seen in game: Ammu-Nation (clerk, menu, a 9 mm bought: $5000 to $4800, weapon 22 with
30 rounds), Burger Shot (server, tray, menu, two meals bought: $5000 to $4996), menus of
Cluckin' Bell, Well Stacked Pizza, the barber and the tattoo parlour, the clothes script
starting in a SubUrban and a Binco interior, a gym and a 24/7 as walk-in rooms, the
Pay 'n' Spray (two stars cleared, $100 taken) with no door model at all, radar and pause
map icons, and restart points at the hospital and police picks.

Route 1 (our own main.scm plus the user's script.img) is the one tried and it works.
Routes 2 (patch the stock main.scm), 3 (shop logic in the plugin) and 4 (CLEO) were
not tried; see "Routes".

## Job 1: restart points from the hospital and police picks

What was built: `saearth.generate.restarts` (rules, synthetic tests in
`engine/tests/test_restarts.py`); the spike build (`tools/spikes/realterrain.py`,
default on, `--no-service-restarts` for the old behaviour) reads the library map's
picks (`service_state`, hand choices applied) and passes them with **the build's own
footprints and roads** (the list it extrudes, after cleaning, airfield and railway
keep-outs and hand deletions) to the rule:

- the pick's building is looked up in the build's footprints; if the scan's bridge
  named a footprint the build dropped, the footprint at the place is used, else the
  place itself (a note says so);
- the door is recomputed on that footprint with the scan's own door rule (street front,
  facing the street); a building with no street in the scan's 60 m reach faces the
  nearest street within 250 m (UPMC Lock Haven, whose candidate had no door);
- the point stands 2.5 m out from the wall along the door heading, at least 1 m short
  of the carriageway and outside every other footprint (attached rows), at ground level
  (the game adds 1 m when it puts the player down: **read**, gta-reversed
  `RestorePlayerStuffDuringResurrection`);
- heading: the door heading (game degrees, 0 north, counter-clockwise);
- limit: 8 per kind (gtamods documents 8 hospital points as safe; the exe's arrays hold
  10 of each and nothing checks the count, **read**, gta-reversed `CRestart`; an 11th
  entry would overwrite the other kind's list). Over the limit the best scores stay;
- no usable pick of a kind: the player start, as before.

Lock Haven: 3 hospital points (UPMC by the wide rule, Dr. Paul's Clinic and the
Castanea fire company by their fronts) and 3 police points (University Police, the
county building, Flemington borough offices).

**In game** (run `respawn1`, shot group `respawn`): `kill` 40 m from each hospital
point, `arrest` 40 m from each police point. Every time the player came back at
exactly the planned point (x, y equal to 0.1 m, z = point + 1.0 m), standing, with the
planned heading (83, 173, 285 = -75; 226 = -134, 173, 59), health 100, about 5 s after
the event. Pictures: on the ground outside, facing the street
(`spike20/respawn_clinic_facing_street.png`, `respawn_hospital_wide.png`), and from
the street looking back at the point and the building (`respawn_upmc_lookback.png`,
`respawn_clinic_lookback.png`; the fixed camera does not show the player). A kill
half-way between two hospitals went to the nearer one; the police half-way test was
1488 m against 1489 m and shows nothing. A kill and an arrest with a shop menu open
(run `shoptour1`) came back at restart points too, with the shop scripts gone and
control back; the hospital took $100 and the arrest $100 (stock fees). Inside an
interior the game measures from the door the player came in by, not from the stock
interior shell: killed inside the Ammu-Nation shell (at 286, -40) entered through the
second Ammu-Nation door (-1936, -2149), the player came back at UPMC (-1685, -687),
the hospital nearest that door, not at the clinic 240 m from the shell (run
`amm2kill`).

## a. Walk-in interiors

**Done**: `saearth.generate.shop_doors` places one exterior marker per pick of a door
service with a `door` line in `data/services/stock-doors.txt` (names only): marker
centre 1 m out from the wall on the street side, 1.5 x 1.5 m, at ground level; the
"exit" point (where leaving puts the player) 4 m out, facing the street; flags 4
(create linked pair), area 0, sky 0, 2 peds, open 0 to 24, the stock marker name.
A door with less than 1.5 m between marker and exit point (a building on the kerb) is
left out with a note. The spike build writes them to `shops.ipl` behind `--shops`.

**Read** (gta-reversed `EntryExitManager`, `EntryExit`, `FileLoader::LoadEntryExit`):
the game pairs a marker with flag 4 with the first marker of the same name without
flag 4, which for every stock shop is the interior-side marker in the stock interior
IPLs; the entrance angle is in degrees; the trigger is the marker rectangle and
`|player z - (marker z + 1)| < 1`; markers are neither drawn nor used while player
control is off.

**Kept files**: nothing beyond the existing recipe. The empty-world gta.dat already
keeps every interior IPL and IDE (`int_*`, `gen_int1..5`, `gen_intb`, `savehous`,
`stadint`, `props*`), and the slim base archive only drops exterior models from
gta3.img; gta_int.img (interior models, collision, streamed interior IPLs) is the
user's own, untouched. The kept files hold 155 door markers (stock: 376 in a full
game); the interior side of 135 names is there.

**Seen in game** (runs `shops2`, `shops4`, `shoptour1`):

- Ammu-Nation (AMMUN1), Burger Shot (FDBURG), Cluckin' Bell (FDCHICK), Well Stacked
  Pizza (FDPIZA), Victim (CSDESGN), SubUrban (LACS1), Binco (CSCHP), barber (BARBERS),
  tattoo (TATTOO), gym (GYM1), 24/7 (X7_11S): standing in the marker fades to the
  stock interior, with its own area number (1, 10, 9, 5, 5, 1, 15, 2, 16, 5, 6), lit
  normally, with the stock ambient peds (Burger Shot customers) and the interior's name
  as the zone name on the HUD.
- Leaving through the interior's own door put the player at the exit point of the door
  used (Ammu-Nation, Burger Shot, Cluckin' Bell, gym, SubUrban, Binco, barber, 24/7),
  facing the street, area 0 (`spike20/ammu_back_outside.png`).
- **One interior, many doors**: the second Ammu-Nation door (a substitute pick 2.6 km
  away) led into the same interior, and leaving came out at that second door
  (-1939.0, -2148.0; its exit point -1938.96, -2147.99), not the first.
- The HUD radar is not drawn inside (stock behaviour as far as I know: **inferred**);
  outside, the shop icons show on it.
- Not seen: the yellow cone over our exterior markers. The pictures that would show it
  were taken with fixed cameras, which turn player control off, and with control off
  the game draws no markers (**read**). Not tested further.
- Harness limits, not game findings: leaving Well Stacked Pizza and the tattoo parlour
  was not completed in the tour (the teleport landed just outside their thin interior
  markers); after a teleport straight from one interior to another of the same area
  number the watcher does not notice a change (a real player always passes area 0).

## b. Working shops

**How the stock game does it (read, from the user's own main.scm and script.img with a
local, untracked disassembler; nothing decompiled is stored in the repo):**

- The exe loads the shopping.dat section named like the marker on arrival. Seen in game:
  `GET_LOADED_SHOP` returned "AMMUN1", "FDBURG", ... after walking in through our doors,
  with nothing done by our script (the research note had this as "likely").
- The stock interior manager thread (INTMAN) reads the marker name used
  (`GET_NAME_OF_ENTRY_EXIT_CHAR_USED`), and per name group streams and starts scripts:
  AMMU; JUNKFUD plus FOODBRAINS with argument 0, 1 or 2 (pizza, chicken, burger), with
  SHOPKEEPER and CUSTOMER_PANIC streamed; CLOTHES; BARBER; TATTOO; casino, bar, betting
  and strip club sets. It loads anim blocks (INT_SHOP, FOOD) and models first and on
  leaving releases them.
- Streamed scripts are coupled to the main script in three ways: (1) **script numbers**:
  the game reads each streamed script's size and number from the main script's
  streamed-script table (names must exist in script.img; **read** gta-reversed
  `CStreamedScripts::ReadStreamedScriptData`), and stock scripts start each other by
  number (FOODBRAINS starts 36, bar and casino scripts 37 to 39); (2) **model numbers**:
  negative model ids in streamed scripts are entries of the main script's model-name
  table (food trays, the tattoo kit); (3) **globals**: the shop scripts read the player
  (8, 12), the loaded shop (2824), the area (5000), two decision makers (5024, 5028), a
  "closed" flag (4996), story-progress values (Ammu-Nation's weapon tiers: 1812 to 2388),
  help-text flags, and keep their own state in high globals (38xxx, 40xxx).
- Casino games, blackjack, slots, wheel of fortune, basketball and lowrider contest
  scripts call subroutines inside the stock main script by absolute address: they
  cannot run with any other main script. The shop scripts (AMMU, JUNKFUD, FOODBRAINS,
  SHOPKEEPER, CUSTOMER_PANIC, CLOTHES, WARDROBE, BARBER, TATTOO, SHOPPER, BROWSE) do not.

**What our main.scm does now** (`saearth.scm.minimal`, `saearth.scm.shops`; off unless
the build passes a shop table):

- the user's own streamed-script table and model-name table, copied at build time from
  their main.scm header (`saearth.scm.stock`; names and sizes only, no code), so script
  and model numbers mean what the stock scripts expect;
- an interior watcher thread (SAESHOP) written from documented opcodes: on arrival in an
  interior through a marker in its table it streams the listed scripts, loads the anim
  blocks and models, keeps the stock "interface" globals as the stock scripts expect
  them (area, entered area, loaded shop, the two decision makers, the closed flag) and
  starts the scripts with their arguments; if the game had not loaded the shop section
  it would load it by the marker name (never needed in the runs); on leaving it
  releases everything. The table (`shop` lines of `stock-doors.txt`) names scripts,
  anim blocks and models, resolved at build time against the user's main.scm header,
  `peds.ide` and the kept IDE files (a name not defined in this map drops the entry);
- before trusting the global offsets and script numbers the build checks that the
  user's main.scm is the one they were read from (`expect` line: 79 streamed scripts,
  389 model names, 43800 bytes of globals, scripts 29, 36 to 39, 60, 65 by name). A
  different script (modded, another version) gets doors but no shop scripts, with a
  note;
- `--shop-globals` (off) would set Ammu-Nation's top weapon tier (global 2388 = 3).
  With it off the stock shop offers its first tier, as at the start of the story.

**Seen in game:**

| Shop | Script started | Menu | Bought | Quit gives control back |
|---|---|---|---|---|
| Ammu-Nation (AMMUN1) | AMUNAT | yes, clerk behind counter | 9 mm, $200 (run `shopq2`) | yes |
| Burger Shot (FDBURG) | JFUD, PSHOP, SKBRAIN | yes, server and tray | 2 meals, $2 each (run `shops4`) | yes |
| Cluckin' Bell (FDCHICK) | same | yes | not tried | yes |
| Well Stacked Pizza (FDPIZA) | same | yes | not tried | yes |
| Tattoo (TATTOO) | TATTO | yes, CJ in the chair | not tried | yes |
| Barber (BARBERS) | BARB | yes, CJ in the chair | not tried | **not seen** within 2 s of two quit presses |
| SubUrban, Binco (LACS1, CSCHP) | CLOTH | not reached by the test | not tried | not tested |
| Victim (CSDESGN) | not started (harness: teleported in from the pizza interior, same area number) | | | |
| Gym, 24/7 | none (rooms only) | | | |

A death and an arrest with a shop menu open both ended the shop scripts and gave
control back after the respawn.

Notes from the runs:

- The test harness parked every script thread at the first shot (a relic of the stock
  script's opening mission); the shop runs need `keepscripts` (new). Player control
  stays off after a fixed-camera shot; with it off the game neither shows nor uses door
  markers (`control 1`, new).
- The menus react to a fresh key press. A write to the pad state after the game read
  the pads (`pad`, new) was seen by the script's button checks but never by the menus;
  writing the game's keyboard state (`key`, new) works. The full sequence in run
  `shops4` did not buy at Ammu-Nation (the first press opened the category list only);
  the purchase itself was proven in `shopq2`.

## c. Pay 'n' Spray

**Done**: `plan_garages` puts a `grge` box (type 5, flags 1 as the stock sprays) on the
forecourt in front of each pay_n_spray pick: from the door point 7 m out (less if the
street is nearer, none under 4.5 m), 5 m wide, 4.5 m high (`--garages`; new IPL writer
section `IplGarage` with a round-trip test). Lock Haven: 4 of 5 picks (one has 2.3 m).
The stock spray door models are exterior models, gone with the slim archive; **no door
model was used**.

**Seen in game** (run `shops4`): a car (model 400) with two stars, held still at the
box centre (placed there by the harness): after 4 s the stars went to 0 and $100 was
taken. Picture `spike20/spray_after_respray.png`: the car stands in front of a
generated facade; there is no visible garage, door or closing animation. In run
`shoptour1` the car was driven in under its own power from the street; it stopped at
the street-side edge of the box (about 1.2 m in) and after 10 s there was no respray.
So: a doorless garage box resprays a car that is fully inside and still; driving in has
not been shown, and the forecourt box needs a visible building (a stock spray shell or
a generated open bay) to make sense to a player.

## d. Blips; save point

Radar icons: short-range sprite blips (`ADD_SHORT_RANGE_SPRITE_BLIP_FOR_COORD`) at
each door (gun, burger, chicken, pizza, T-shirt, barber, tattoo, gym; none for the
24/7) and each garage (spray). Seen on the HUD radar outside the Ammu-Nation door and on
the pause map (`spike20/pause_map_blips.png`).

Save point: not done. **Read**: the stock save points are a main-script thread (PSAVE1)
that creates pickups of the floppy-disk model (type 3), opens the save menu
(`ACTIVATE_SAVE_MENU`) when one is collected and puts the player back at a set spot.
Writing that into our script is small, but testing it unattended would write into the
owner's save slots, and a save made with one build's main.scm will not load safely into
a rebuilt one (owner question 3).

## Routes and their costs

| Route | Tried | Works | Fragility | Redistribution |
|---|---|---|---|---|
| 1. Our main.scm + the user's script.img | yes | yes (shops above) | Couples to the stock globals and script numbers; the build checks the header and turns shops off when it differs. Casino and minigame scripts cannot run (they call into the stock main script). | Our script is our code; at build time it receives the user's streamed-script and model-name tables (names and sizes). The built main.scm therefore carries names from the game: it stays in the map folder and the library's build folder (rule 3: maps are never shared). The repo holds names, opcode numbers and global offsets in `stock-doors.txt` and the code (interop facts). |
| 2. Patch the user's stock main.scm at build time | no | | The whole story script (200 kB of main code, 135 missions) would boot on our map; it needs the stock exterior models (crash seen in spike 02) and would have to be cut down by patching code. | Derived work of the stock script, written only into the map folder. More of Rockstar's code in the built map than route 1. |
| 3. Shop logic in the plugin | no | | Reimplements menus, prices, clerk behaviour per shop; large. | Clean: no stock script used. |
| 4. CLEO | no | | Same coupling as route 1 (a CLEO script would start the same streamed scripts and need the same globals and tables); adds CLEO as a dependency. | As route 1. |

## Limits met

- Door markers: 155 kept + ours. `--shops all` on Lock Haven: 32 doors (4 dropped for
  no room), 187 of 400. All 56 default door picks would need 56 markers (one per door:
  the interior side is shared), not 112 as the research note estimated.
- Garages: 50; the stock ones were in the dropped exterior IPLs; ours 4.
- Streamed scripts: 79 of 82 (the user's table).
- Restart points: 8 per kind (own cap; arrays of 10).

## What the build installed for tonight

The work copy holds the full Lock Haven build with the usual flags (`--lod-col
--lod-tiles ... --ring-km 20 --far-clip 22000 --roads --water --buildings --props
--surfaces --tree-lods --zones --parked --airfield --rail-freight-only --rail-boxcars
--rail-max-speed 12`) plus:

- restart points from the hospital and police picks (default);
- `--shops ammu_nation,burger_shot,cluckin_bell,well_stacked_pizza,tattoo,gym,
  twenty_four_seven --garages`: 24 doors with radar icons (3 picks left out for no room
  in front); 4 stock Pay 'n' Spray buildings at the pay_n_spray picks and 1 doorless
  box where the pick has no building with a street front;
- the recipe defaults of the script settings: $500 at a new game, every Ammu-Nation
  tier;
- teleport places (F6/F7) in front of each door and garage and at each restart point.

Left out: the barber and the clothes shops (not proven, see the follow-up). Checked on
exactly this build in run `final2`: no fault; the $500 start (spent on hospital fees by
the kill tests: 500, 400, ... 0); every kill and arrest back at the planned restart
point; a Desert Eagle bought ($5000 to $3800) and out through the door; a car driven
into the first stock Pay 'n' Spray with two stars, resprayed for $100 and driven out.
The test reports of the first runs were moved out of the work copy's reports file
(`local/shots/spike20-test-reports/`); later runs wrote none; the owner's reports 1 to
58 are untouched. Start a new game (door links and garages are made at new-game start).

## Recommendation for the services layer

1. **Place doors, not buildings.** A service pick becomes one exterior marker with the
   stock name on the street side of its footprint (as now), plus a radar icon; one
   stock interior serves every door. The wizard should show the marker and its exit
   point and let the user move the door along the facade; the facade stage should put a
   door mesh at the same spot.
2. **Run shops with our own script and the user's script.img (route 1)**, the table of
   which scripts belong to which marker in data (`stock-doors.txt`), and the stock
   interface globals kept by our watcher. Check the user's main.scm against the
   expected header at build time and degrade to walk-in rooms when it differs.
3. **Grade services by what is proven**: Ammu-Nation and the three food chains are
   ready; tattoo next; barber and clothes need a test of quitting and buying; gyms,
   24/7s and safe-house interiors are rooms until their own scripts are written;
   casinos, pool, arcade and the schools are out of reach for route 1.
4. **Pay 'n' Spray** works as a garage box with no door; it needs a visible drive-in
   building (a stock spray shell placed as a stand-in, or an open bay in the generated
   building) and a drive-in test.
5. **Restart points** from the picks are done and on by default.

## Follow-up after the owner's answers (2026-11-25, evening)

The owner answered the questions below (recorded there and in `docs/STATUS.md`). What
was built and seen in game:

**Start money ($500, per-map setting).** `saearth.scm.settings.ScriptSettings` reads
`start_money` from the recipe's `settings` (default 500; `--start-money` overrides in
the spike build); the script gives it with `ADD_SCORE` after creating the player
(`build_minimal_scm(start_money=...)`, test `engine/tests/test_scm_settings.py`; 0 or
unset writes nothing, so old scripts stay byte for byte). **In game** (run `spray3`):
$500 on the HUD at a new game, before anything else touched the money.

**Every Ammu-Nation tier by default.** `weapon_tiers` in the recipe's settings: `all`
(default) sets the stock tier global (2388 = 3), `stock` (or `--no-shop-globals`)
keeps the first tier. **In game** (run `spray3`): 8 categories instead of 5 (SMG,
Rifles, Assault added; `spike20/ammu_categories_all_tiers.png`), the pistol list has the
9 mm, the silenced 9 mm and the Desert Eagle (`ammu_pistols_all_tiers.png`); a Desert
Eagle was bought with enough money ($5000 to $3800, weapon 24 with 15 rounds,
`ammu_desert_eagle_bought.png`); quitting gave control back and the door led out.
(With the stock tier the pistol list had only the 9 mm, run `shopq2`.)

**Stock Pay 'n' Spray building at each pick.** `saearth.generate.spray_garages`:
- The building is the stock garage named in `stock-doors.txt` (`garage pay_n_spray 5
  stock=CEspray models=sw_SHED02,ce_spray,CE_spraydoor1 door=CE_spraydoor1`: names
  only). At build time the spike build reads the garage box from the user's text IPLs,
  the stock placements of the named models from the binary placement files in their
  gta3.img (the nearest within 30 m of the box), and the models' collision boxes from
  the catalogue; the set is expressed in its own frame (origin in the middle of the box
  side that holds the door, `y` into the garage). Models and collision are copied from
  the user's gta3.img into the build folder with new ids, like the stand-ins; the stock
  object.dat entry of the door (found by name) makes it the moving garage door.
- Rule at a pick: the door side goes on the street front of the picked footprint
  (the build's own footprints and roads, through the restart points' door finder),
  facing the street, centred on the door, else slid along the facade by up to 6 m in
  2 m steps. The set **replaces** the picked footprint; it must keep 0.5 m from every
  other footprint and 1 m from every carriageway, stay in the core, and leave at least
  3 m of open ground the width of the box between the street and the door. Ground
  under the set (plus 1.5 m) is levelled to the ground at the door (raised or lowered;
  nodes next to a carriageway are left alone). The approach and the set are keep-outs
  for trees and street furniture and obstacles for parked cars. The `grge` box is the
  stock box carried along with the set.
- A pick that cannot take it keeps the doorless forecourt box and gets a "needs a look"
  stage note (`garages`). Lock Haven: 4 of 5 picks take the stock building; one has no
  building with a street front at the pick (box, note).
- **In game** (runs `spray3`, `spray4`): the stock Pay 'n' Spray stands on the lot
  facing the street (`spike20/spray_stock_garage_open.png`). A car with two stars was
  driven from the street into the garage under its own power (no teleport); the door
  closed (`spray_door_closed.png`), "New engine and paint job: $100, cops won't
  recognize you" showed with two police cars outside
  (`spray_stock_garage_closed_respray.png`), the stars went to 0, $100 was taken, the
  door opened (`spray_door_open_after.png`) and the car was driven back out to the
  street. Traffic: 7 to 9 vehicles were moving on the road in front 20 s later
  (`spray_traffic_after.png`). Pedestrians were not checked specifically (none were
  near this rural pick). Only the first of the four garages was driven into; the other
  three were placed by the same rule but not looked at.
- Harness note: a fixed-camera shot moves the player under the camera, which took the
  car out of the garage in run `spray3`; `spray4` uses follow-camera pictures only.

**Door markers in normal play.** With the normal follow camera and player control on,
the yellow cone shows over our door markers (`spike20/door_marker_follow_camera.png`).
The facade's own door piece above it sits at first-floor height on that building: the
facade door and the marker do not line up yet.

**Barber and clothes, looked at again (run `quit1`).** Barber: on the chair spot the
haircut menu came up as before, but after the select and quit keys the player stood
up with controls still disabled for 20 s, no haircut bought: stuck as far as the test
can tell. Clothes (Victim): standing on the clothes script's spot (script globals
40032..40040) opens the "Apparel" menu with the shop's items; the injected keys did not
move it, and controls stayed disabled. Both may be the key injection rather than the
game (it worked for Ammu-Nation and the food chains), but neither is proven, so both
stay out of the installed build.

## Open questions for the owner

Answered by the owner on 2026-11-25: 1 and 2 yes (recorded as decided, no change);
6: start with $500 as a per-map setting; 4: unlock every tier by default, with an option
to keep the stock tiers; 5: a stock spray garage stands in at each pick for now (all
three built, see the follow-up above). Question 3 (saves) is still open.

1. **Stock tables in the built script.** Route 1 copies the user's streamed-script and
   model-name tables (names and sizes, read from their own main.scm at build time) into
   the generated main.scm in the map folder and the library's build folder. Is that
   acceptable under rule 1 as "derived at build time, never shared", like the textures?
2. **Interop facts in the repo.** `data/services/stock-doors.txt` and
   `saearth/scm/shops.py` hold stock marker names, script names, model names, global
   variable offsets and the expected header counts of the stock script. Names only, but
   read from the game's script: acceptable?
3. **Saves.** Saving with our main.scm stores our script's state; a rebuilt map (other
   script size, other threads) will not load such a save safely. Should maps get save
   points before builds are stable, and should the tool warn when a map is rebuilt?
4. **Weapon tiers.** Without a story the Ammu-Nation offers its first tier. Unlock all
   tiers (`--shop-globals`), unlock by some other rule (time played, map progress), or
   keep stock?
5. **Spray buildings.** Use a stock Pay 'n' Spray shell as a stand-in where a pick is,
   or generate an open bay in the building?
6. **Money.** A new game starts with $0, so nothing can be bought until the player
   finds money. Give a starting amount?
