# The stock mod-shop script (CARMOD1), read through the tool's own reader

Date: 2026-12-26. The reading below was done read only. The same day the owner answered
plan question 3 ("yes do the mod garage patch"), and the patch was built: see "What was
built". The first delivery (a loose `carmod1.scm`) was then tested in game and failed;
see "What the in-game test showed". The copy is now carried inside our main.scm: built
and unit-tested, **not yet tested in game**.

This note is the reading side of the mod garages (gap register TD-1 to TD-3, plan steps
3 and 4), and the record of what the build now does with it.

## Sources, and what each claim rests on

- **Read from the user's files** (`SAEARTH_SA_INSTALL`, read only), through the engine:
  `saearth.scm.reader.read_installed_streamed(install, "CARMOD1")` for the script,
  `reader.read_main` for the stock `main.scm`. The walker now knows every command of the
  stock scripts (see below), so every offset here is the offset of a whole instruction or
  of a value the walk found, not a byte-pattern match. Marked **[files]**.
- **Read from the text IPLs** of the install (`data/maps/LA/LaWn.ipl`, `LA/LAs2.ipl`,
  `SF/SFSe.ipl`, `SF/SFs.ipl`, `vegas/vegasE.ipl`): the five stock `grge` lines.
  **[files]**.
- **From earlier notes**, not re-read here: the exe's garage code
  (`gap-audits-2026-12-15/stock-features-verification.md` section 1.2, decompiled read
  only with Ghidra), ModLoader's streamed-script override (same note, section 1.5).
  Marked **[notes]**.
- **Inferred** from command names and the order of the code. Marked **[inferred]**.
- Command names and parameter names are those of the Sanny Builder command library for
  San Andreas (`sa.json` 1.68, local research copy); the counts the walker uses were taken
  from it and checked on the user's files (`engine/tests/test_stock_walk.py`).

The repo keeps offsets, command numbers and the stock coordinates (interop facts; the
coordinates are already in the verification note). No script bytes, no script text.

## The script as the reader sees it [files]

- Streamed-script table entry **66**, **24,477 bytes**, **2,922 instructions**; walks to
  its exact end, every jump lands on one of its own instructions.
- **No jump into the main part** (`main_jumps` is empty). A copy is self-contained: it
  does not depend on where our main.scm puts its code. (Eight other stock scripts do
  jump into the stock main part; see the last section.)
- 588 float literals, 55 runs of three floats in one instruction. Only 12 floats have a
  magnitude of 1,500 or more, all among the points below; every other float of 1,000 or
  more is an interior height near z 1,000.

## The 13 stock-world points and the 3 exit headings [files]

Offsets are byte offsets in the script. "Values at" gives the offsets of the three 4-byte
float values (x, y, z) a patch would rewrite. 0103 is LOCATE_STOPPED_CHAR_IN_CAR_3D
(char, x, y, z, x radius, y radius, z radius, draw sphere); 0005 is SET_VAR_FLOAT; 0175
is SET_CAR_HEADING.

### Trigger checks (8 points)

| Instruction | Values at | Point | Kind | Radii | Sphere | Use |
|---|---|---|---|---|---|---|
| 0103 @1588 | 1594, 1599, 1604 | (1042.0129, -1019.927, 31.127) | normal | 4, 4, 2 | 1 | idle: is the car stopped at any normal site (OR of the three) |
| 0103 @1625 | 1631, 1636, 1641 | (-1935.528, 247.029, 33.561) | normal | 4, 4, 2 | 1 | same OR |
| 0103 @1662 | 1668, 1673, 1678 | (2387.075, 1050.511, 9.812) | normal | 4, 4, 2 | 1 | same OR |
| 0103 @1941 | 1947, 1952, 1957 | as @1588 | normal | 4, 4, 2 | 0 | after the fade: which normal site, to pick its exit |
| 0103 @2026 | 2032, 2037, 2042 | as @1625 | normal | 4, 4, 2 | 0 | same |
| 0103 @2111 | 2117, 2122, 2127 | as @1662 | normal | 4, 4, 2 | 0 | same |
| 0103 @2572 | 2578, 2583, 2588 | (2645.1121, -2045.745, 12.607) | lowrider | 4, 4, 4 | 1 | the one lowrider site |
| 0103 @3260 | 3266, 3271, 3276 | (-2723.845, 217.804, 3.585) | street racer | 4, 4, 1 | 1 | the one street-racer site |

The radii (the second three floats of each 0103) and the sphere flag need no change for a
box of the stock size.

### Exit points (5 points, each three SET_VAR_FLOAT into 41712, 41716, 41720)

| Instructions | Values at | Same point as | Use |
|---|---|---|---|
| 0005 @1985, @1995, @2005 | 1991, 2001, 2011 | @1941 | exit of normal site 1 |
| 0005 @2070, @2080, @2090 | 2076, 2086, 2096 | @2026 | exit of normal site 2 |
| 0005 @2155, @2165, @2175 | 2161, 2171, 2181 | @2111 | exit of normal site 3 |
| 0005 @2857, @2867, @2877 | 2863, 2873, 2883 | @2572 | exit of the lowrider site |
| 0005 @3560, @3570, @3580 | 3566, 3576, 3586 | @3260 | exit of the racer site |

The exit is the trigger point itself. On leaving, the script reads the three globals:
REQUEST_COLLISION, LOAD_SCENE and SET_CAR_COORDINATES at @9746, @9754, @9765, and a
LOCATE_CHAR_IN_CAR_3D at @9984 that waits until the car has left a 4 m box around the
exit before the shop resets. Those need no change. The 0005 @1242/@1252/@1262 that zero
the three globals at start need none either.

### Exit headings (3 values)

| Instruction | Value at | Heading | Chosen when |
|---|---|---|---|
| 0175 @9797 | 9803 | 0.0 | flag 41932 is 1 (set @2314 by the normal branch) |
| 0175 @9827 | 9833 | 180.0 | flag 41936 is 1 (set @2986 by the lowrider branch) |
| 0175 @9857 | 9863 | 90.0 | flag 41940 is 1 (set @3615 by the racer branch) |

So the heading is per kind, not per site: all normal sites leave facing the same way.

### Floats that are not world points

- The three entry placements inside the interiors (REQUEST_COLLISION, LOAD_SCENE and
  SET_CAR_COORDINATES at @2255/@2267/@2284, @2927/@2939/@2956, @3644/@3656/@3673) and
  their headings (90.0 at @2304, @2976, @3693) are interior coordinates (z near 1,000),
  inside the CARMOD1..3 interiors the map keeps. No change.
- The camera and part-viewing values (for example the 0005 run into 40352..40711 from
  @3988) are interior values. No change.

This agrees with section 1.1 of the verification note (13 triples, 39 floats, and the 3
headings: 42 floats in all), now located by the engine's own reader.

## Globals [files]

Read and written are per instruction: a global is written when it is the target of an
assignment or an output of the command, read otherwise ([inferred] from the command
library's input and output lists; the counts are from the files).

- **Own state, 40328..41948** (no other stock streamed script names it): 40328 is the
  shop state (0 idle, 1 or more while a car is in the shop), 40332 the step within it,
  40336..40348 scratch, 40352..40711 interior placement and view values [inferred],
  40712..40720 three floats zeroed on each entry, 40828..41644 seventeen arrays of 12 values (parts, names, prices, the car's
  current parts), 41664 a "message shown" flag, 41696..41748 the script's own menus and
  their exists flags, 41712..41720 the exit point, 41724 the car, 41728 and 41736 text
  labels, 41788 and 41792 car state (lowrider flag, door lock status), 41796..41923 the
  available-part lists, 41924 a result flag of the checks subroutine, 41928 the car
  model, 41932/41936/41940 the kind flags, 41944 scratch. Most of them are set at the
  script's start (@0 to @1384). The roles are [inferred] from the commands that use each
  global; the offsets are [files].
- **Gate 9328: only read.** @1430: IF 9328 is 0, go on; else jump to @13929, which loops
  back to WAIT 0 at @1406. So while 9328 is not 0 the script waits, and does nothing
  else. Nothing in the stock main part writes 9328; `INITIAL` (mission 0) sets it to 0
  at block offset 9396; CRASH1 (22), GUNS1 (24), CPRACE (35), HEIST1 (96), HEIST9 (101)
  and BURGJB (125) set it to 1 while they run and back to 0 (13 writes in all). No other
  stock streamed script names 9328. Our script must leave it 0.
- **Read only:** 8 (the player), 12 (the player's ped), 276..284 (an audio position),
  9328 (the gate), the menu text arrays from 9800.
- **Shared with the other shop scripts (AMMU, TATTOO, BARBER, CLOTHES and others, one
  at a time), written by CARMOD1:** 616 (language, GET_CURRENT_LANGUAGE), 2824..2832
  (GET_LOADED_SHOP), 9676/9680 and 9692/9696 (the shared menus and their exists flags),
  9704..9752 and 9752..9800 (price and item arrays), 9800..9896 (item names), 9992..10040,
  10056 and 10060 (item count, current item), 10176 and 10180 (shop flags), 11016 (the
  score, STORE_SCORE), 11032 (the nitro help: 1 means show it, set to 2 after).
- **Read by stock missions:** SWEET6 (mission 19) reads 40328 and 40332 to follow the
  player through the shop in the tutorial. Nothing else in the stock main.scm names
  40328..41948.
- The whole list, as merged ranges, is `layout.STOCK_SCRIPTS` entry 66; the test
  `test_the_stock_script_table_matches_the_users_files` recomputes it from the files.

## How the stock main starts it [files]

In the stock main part, at main@60190:

1. IF 24 (an OR of five) over IS_GARAGE_OPEN (03B0) BODLAWN, MODLAST, MDSSFSE, MDS1SFS,
   VECMOD; if none is open, jump to main@60312: MARK_STREAMED_SCRIPT_AS_NO_LONGER_NEEDED
   66.
2. If one is open: GET_NUMBER_OF_INSTANCES_OF_STREAMED_SCRIPT 66 into 2852; if it is 0,
   STREAM_SCRIPT 66, and once HAS_STREAMED_SCRIPT_LOADED 66, START_NEW_STREAMED_SCRIPT 66
   with no arguments.

One instance serves whichever garage opened; the script then finds the site by where the
car stopped. The garages themselves: `INITIAL` (mission 0, block offsets 20900..20952)
changes their types with CHANGE_GARAGE_TYPE (02FA): BODLAWN 38, MODLAST 36, MDSSFSE 38,
MDS1SFS 37, VECMOD 38. `INTRO` (mission 2) deactivates all five; SWEET6 (19), TRUTH2
(47), STEAL1 (67) and DSKOOL (71) activate them, and the main part activates VECMOD at
main@129116.

The stock main checks this on every pass of its WAIT 0 loop (main@60051). Nothing in
the stock main.scm ends CARMOD1 (no TERMINATE_ALL_SCRIPTS_WITH_THIS_NAME 'CARMOD');
MARK_STREAMED_SCRIPT_AS_NO_LONGER_NEEDED when every door is shut only lets the stream
go, it does not end a running copy [inferred from the command; the rest files].

## When it ends [files, corrected 2026-12-26]

Corrected after the in-game test of the carried copy: an earlier line here said the
script ends "at the end of a visit" from the cleanup calls alone, and the report's
`how_to_tell` said 29000 is 0 after a visit. The walk shows exactly this
(`test_when_the_users_script_ends` pins it on the user's file):

- Two TERMINATE_THIS_SCRIPT: @14255 and @24475. @24475 follows the RETURN at @24473
  and nothing jumps to it: never reached.
- @14255 ends the cleanup subroutine (@13950: delete the menus, clear the help, reset
  the shop state 40328/40332 and the kind flags, SET_PLAYER_IS_IN_STADIUM 0,
  SHOW_UPDATE_STATS 1, SET_MINIGAME_IN_PROGRESS 0, the nitro help once). Both branches
  of its last IF lead to the terminate; its RETURN at @14257 is never reached. So every
  GOSUB to it ends the script; the GOTO after each call is dead.
- It is called from exactly four places:
  - @13936, reached only by the jump at @1419: IS_PLAYER_PLAYING is false (the player
    is dead or arrested). Tested at the head of the loop every frame.
  - @10071: the visit is over (step 40332 is 4: back at the exit, the fade done,
    control back) and NOT LOCATE_CHAR_IN_CAR_3D at @9984: the player's car has left
    the 4 m box around the exit 41712..41720. Reached only while the player is in a car
    (@1546). 40328 goes to 0 at @10036 just before.
  - @10232 and @10881: IS_CAR_DEAD while the car's parts are on show (40328 4 or 5).
- @1391 SET_DEATHARREST_STATE 0: the engine itself never ends it on a death or an
  arrest; the script's own IS_PLAYER_PLAYING test does.
- The idle loop (@1406: not playing? gate 9328? in a car? the stop checks with their
  markers, SWITCH_ENTRY_EXIT 'CARMOD1'..'CARMOD3' off) has no terminate, no distance
  test, no timer and no door test (the script names no IS_GARAGE_OPEN).

So a copy, stock or ours, ends when a visit is over and the car has driven out of the
4 m box, when the car is destroyed in the shop, or when the player dies or is arrested.
It does **not** end on driving away, on leaving the car or when the door closes: a copy
started by an opening door that is never visited idles until the player dies or is
arrested. When a visit ends the car is 4 m from the stop point, well within the 30 m
at which the exe closes the door, so the stock main sees the door open and no instance
and starts a new copy at once; our `SAEMODS` does the same with 29000 [inferred from
the door rule, which is from notes].

What the in-game test saw (val3, 2026-12-26) fits this: after a visit 29000 still read
1 and `carmod` was listed, also 225 m away; a death ended it. The second visit ran in a
fresh copy, not the same one: once 40328 has reached 3, the only writes of 0 to it are
@10036 and @14193, both followed by the terminate, and the second visit started from
40328 0. A sampled 29000 cannot show the one frame it is 0 [inferred from the script].

## The garage types and what the exe needs [notes, files for the IPL]

- Types 36, 37, 38 are the tuning garages (gta-reversed names: TUNING_LOCO_LOW_CO,
  TUNING_WHEEL_ARCH_ANGELS, TUNING_TRANSFENDER): 36 lowrider, 37 street racer, 38
  ordinary car. [notes]
- With the door closed, the exe opens a tuning garage only for a car of its kind (the
  vehicle's handling flags: bit 25 lowrider, bit 26 street racer, neither for 38) within
  8 m of the box; it closes the door again when the player is 30 m away and the box is
  clear. IS_GARAGE_OPEN is true for door states 1 and 4. So the exe filters the car, and
  CARMOD1 checks the kind again (IS_CAR_LOW_RIDER, IS_CAR_STREET_RACER at @1793/@1798,
  @2703, @3391). [notes: decompiled, read only]
- The garage must be active: stock INTRO deactivates all five and missions activate
  them [files]. A deactivated garage keeps its door shut [inferred].
- A garage name is at most 7 characters (the exe copies 7). [notes]
- **The stock boxes and the trigger points [files].** Each stock trigger point lies
  inside its garage's `grge` box, near the floor (z within a few tenths of a meter of the
  box's base):

  | Garage | IPL type | Box (x, y) | Trigger point |
  |---|---|---|---|
  | bodLAwN | 1 | 1038.24..1068.35, -1025.67..-995.04 | (1042.01, -1019.93) |
  | modlast | 1 | 2640.78..2648.96, -2049.99..-2039.55 | (2645.11, -2045.75) |
  | mdsSFSe | 1 | -1941.04..-1930.66, 239.54..251.71 | (-1935.53, 247.03) |
  | mds1SFS | 5 | -2728.53..-2716.36, 212.30..222.67 | (-2723.85, 217.80) |
  | vEcmod | 1 | 2382.28..2391.14, 1044.00..1059.73 | (2387.08, 1050.51) |

  The IPL types are 1 (and 5 for mds1SFS); `INITIAL` turns them into 36..38 at the start
  of a game. Whether a box written with type 36..38 straight into the IPL works is
  untested (the verification note read `CGarages::AddOne` as storing any type).

## What was built (2026-12-26, not tested in game)

The owner's words: "yes do the mod garage patch. I think mod garage and pay n spray can
more or less take the same businesses. remember there are multiple types of mod
garages though." Code: `saearth.scm.modshops` (the copy and our thread),
`saearth.build.glue.modshops` (the build step and its report),
`saearth.generate.shop_doors` (the kinds), `data/services/stock-doors.txt` (the garage
lines and the default order). Tests: `engine/tests/test_scm_modshops.py`,
`engine/tests/test_mod_garages.py`.

1. **Kinds.** `mod_garage` has three garage lines, one per stock kind:
   `mod_garage/transfender` (type 38), `mod_garage/loco_low` (36),
   `mod_garage/wheel_arch` (37), each with radar icon 27 (the stock mod-garage icon of
   all three) and `ipl=1`. The service may take 5 picks. By default the picks take, in
   pick order, TransFender, Loco Low Co, Wheel Arch Angels, then two more TransFenders
   (the `order` line; a default taken while the owner was away, his to rule on). A kind
   chosen by hand (`choose_service_spot` / `add_service_spot` with `variant`) takes its
   slot first. A pick beyond the script's sites (a 4th TransFender, a 2nd Loco Low Co,
   a 6th pick) is left out of the build and named by `check_build` (item
   `mod_garages`), never dropped without a word (`shop_doors.assign_garage_kinds`).
2. **Businesses.** The mod garage takes the Pay 'n' Spray's businesses too (body
   shops, repair garages, car washes, tyre shops, fuel stations, industrial units),
   below the tuning and parts places, which stay its best matches
   (`data/services/stock-services.txt`). Pay 'n' Spray is listed earlier and picks
   first; two drive-in garage services never share a building, also where the later
   one would otherwise share rather than have none (`poi_selection.select_spots`).
3. **The building.** All three kinds stand in with the stock San Fierro TransFender
   set (`mdsSFSe`: shell `modshop2_SFSe`, inner shell `modshopint2_SFSe`, door
   `modshopdoor_SFSe`, about 16 x 17 m), placed by the Pay 'n' Spray's code
   (`spray_garages.place_garage_sets`, one pass for every set, so no two overlap). It
   is the only stock mod garage that stands alone: Loco Low Co's door (`modlas2`) is set
   in a ground model with no shell of its own within 40 m, and Wheel Arch Angels' door
   (`modshopdoor1_SFS`) and inner shell (`modshopint1_SFS`) sit in an 84 x 112 m block
   of shops (`subshops3_SFS`). So Loco Low Co draws its own door, and Wheel Arch Angels
   its own door and inner shell, in the TransFender's places (`swap=`; all three doors
   have object.dat rows like `CE_spraydoor1`). Wheel Arch Angels' door and inner shell
   have the TransFender's collision boxes within a few centimetres; Loco Low Co's door
   (`modlas2`) is as wide (7.0 m) but 3.1 m high against 3.96 m, so standing at the
   TransFender door's middle it leaves a gap of about 0.4 m under and over it when
   closed (found, not fixed: a cosmetic gap; lowering it would move the gap to the
   top). Where the set does not fit, the pick
   gets a bay or a forecourt box, as a Pay 'n' Spray does. Own choice, the owner's to
   rule on.
4. **Stop point and heading.** In a stock set the car stops where the stock script
   stops it in the stock box: the build reads the five stock stop points from the
   user's CARMOD1 and keeps the one inside the set's stock box (for `mdsSFSe` the second
   ordinary site, 7.5 m in from the door, 0.13 m over the floor) in the set's frame. A
   bay or a box stops the car in its middle, 0.15 m over the ground. The exit heading
   faces into the garage, away from its door, as at all five stock garages (each stock
   exit heading points from the door side to the back of its box).
5. **The patched copy** (`modshops.patch`). The build reads CARMOD1 through the reader
   (sized and numbered by the user's main.scm) and refuses it, leaving the mod garages
   out with a plain note while the rest of the build goes on, unless it has exactly the
   measured shape (`STOCK_SHAPE`): 24,477 bytes, SHA-256 prefix `b2562d2e8ea363f8`, no
   jump into the main part, the 8 stop checks of the player's car at the listed
   positions and no others, the 5 exit runs and the start's zeroing run and no other
   value into 41712..41720, the 3 exit headings. It rewrites only the float values at
   the walked positions; the size stays. A site the map does not use is moved to
   (0, 0, -1000), 1 km under the map. The kind's heading is that of its first site.
6. **The one-heading-per-kind limit.** Chosen answer: every picked garage stays in use;
   the first TransFender gives the ordinary kind's heading, and our own thread turns the
   car of a later TransFender whose heading differs by more than 1 degree. CARMOD1 puts
   the car at the exit and sets the kind's heading in one go (no WAIT between
   SET_CAR_COORDINATES @9765 and SET_CAR_HEADING @9797, then DO_FADE 1000 1 @9883), and
   player control comes back only when the fade is done (@9928). Our thread
   (`SAEMODS`) arms when the player's area is not 0, and on the first frame the area is
   0 again, if the player's car stands within 2 m of such a site's exit, sets that
   site's heading and puts the camera behind the player; either way it disarms. It
   reads no CARMOD1 global. Why not the alternative (giving later TransFender picks only
   to sites facing within a tolerance): that would drop picked garages on most real maps.
   Without the fix the car would still stand inside the box, only turned.
7. **Our main.scm** (`ModShopScript`): at a new game CHANGE_GARAGE_TYPE where the IPL
   carries another type (the lines carry 1, as the stock map's do) and ACTIVATE_GARAGE
   for each; the thread `SAEMODS` checks IS_GARAGE_OPEN over our garage names (the
   stock condition of main@60190) and, when global 29000 is 0, sets it to 1 and starts
   the carried copy with START_NEW_SCRIPT (item 8). 9328 is never written; nothing of
   ours outside the copy names 9328 or 40328..41948, and the copy only reads 9328 (an IF
   test), tested by walking the written script. Garage names are the build's (`saes###`
   stock sets, `saeb###` bays, `saeg###` boxes), 7 characters; the garage writer refuses
   two garages of one name.
8. **Delivery: carried in main.scm** (`modshops.carry`, `minimal.CarriedCode`; replaces
   the loose file, which the in-game test showed is never used). The patched copy is
   laid out after our own threads in the main part and run as an ordinary thread:
   - *Jumps.* A streamed script's jumps are negative (minus the offset from its start);
     the game adds the base it set when it started the streamed script
     (gta-reversed `StreamedScripts.cpp` line 91, `SetBaseIp`). START_NEW_SCRIPT sets
     no base: `CTheScripts::StartNewScript` (`TheScripts.cpp` line 1034) calls `Init`,
     which sets `m_BaseIP = nullptr` (`RunningScript.cpp` line 157), and
     `CRunningScript::UpdatePC` (`RunningScript.cpp` line 875) turns a negative target
     into `m_BaseIP + |target|`. So the copy could not keep its own targets; every one
     of its 490 jumps (all int32, all its own) is rewritten to the absolute offset where
     its instruction lands (gta-reversed read as documentation only).
     [read]
   - *Its ends.* CARMOD1 ends itself with TERMINATE_THIS_SCRIPT at @14255 (through the
     cleanup subroutine) and @24475 (its last instruction). No stock command tells
     whether a main-part thread runs, and GET_NUMBER_OF_INSTANCES_OF_STREAMED_SCRIPT
     counts only streamed copies, so a SET_VAR_INT 29000 0 (7 bytes) goes in front of
     each terminate, and a jump to the terminate lands on it. The copy is 24,491 bytes.
     All 42 patched values lie before @14255, so their measured offsets hold; the build
     moves every walked position through the inserts anyway (`Carried.moved`).
   - *Nothing else differs.* The copy has no START_NEW_SCRIPT, no switch, no
     SKIP_CUTSCENE, no jump into the main part and no command naming a streamed script
     (STREAM_SCRIPT, HAS_STREAMED_SCRIPT_LOADED, MARK_..._NO_LONGER_NEEDED,
     START_NEW_STREAMED_SCRIPT, GET_NUMBER_OF_INSTANCES_...; `carry` refuses a script
     with any of these). It uses one local, 32 (timer A), which every non-mission thread
     has. Its own SCRIPT_NAME (`CARMOD`) stays. Its globals are absolute either way.
   - *Saving.* A streamed script is never saved (`CTheScripts::Save`, `TheScripts.cpp`
     line 1354, skips external scripts); a main-part thread is, with its locals, and so
     is 29000. A copy idling when the game is saved runs again after a load with the
     flag still 1: consistent. 29000 is written only by `SAEMODS` (1, right before
     START_NEW_SCRIPT) and by the copy's clears (0, right before its terminates), with
     no WAIT between, so at every frame boundary, and so in every save, it is 1 exactly
     when a copy runs: no load can leave a flag of 1 with no copy (a garage that never
     starts the shop) or a copy with a flag of 0 (a second copy). The written main.scm
     is tested for this (`check_carried`). One saveable state is not idle: the player
     leaves the car at the exit after a visit and walks to a save point (40328 3, 40332
     4); after a load the copy goes on from there and ends the next time the player is
     in a car outside the 4 m box. The car handle 41724 is stored afresh every frame the
     player is in a car before it is used. [read, not tested in game]
   - *Idle cost.* On foot about eight commands a frame; in a car the five stop checks
     and a few tests more (each check draws its marker at its point, the unused sites
     1 km under the map), and SWITCH_ENTRY_EXIT 'CARMOD1'..'CARMOD3' off each frame, as
     the stock copy does. It holds no model, blip, menu, text or player control while
     idle (menus and control only from a stop at a site). [read]
   - *A death or an arrest in the shop* runs the cleanup and ends the copy. The cleanup
     does not give back player control, the radar, the camera or the car density
     multiplier (0 from @9116, back to 1 only at @10022); the stock copy is the same,
     and the respawn is expected to restore them [inferred, not tested].
   - *Size* [computed, no map built]. The main part holds at most 200,000 bytes
     (globals, tables and code). The mod-shop part of our main.scm (three garages, one
     heading fix) was 397 bytes with the loose file and is 24,868 now: 24,471 more.
     Lock Haven's val2 build (with mod garages) had a main part of 114,520 bytes, so
     138,991 now, 61,009 to spare. The largest main part in the dev library (122,713,
     built before mod garages) would reach about 147,600: about 52,400 to spare.
   - The stock CARMOD1 is never started: nothing in our main.scm streams or starts any
     streamed script by number for the mod shops, so the trap of val2 (a car stopped on
     a stock point that lies on the map pulled into the stock shop) is gone.
   A build removes a `data/script/carmod1.scm` an earlier build left.
9. **The report.** `modshops.json` in the build folder (kept in the library's build
   folder too; format 2: `delivery` and `how_to_tell` describe the carried copy,
   `carried_size` its size) and one build-log line per site: kind, site number, garage name, pick,
   building id, how it was made (stock building, bay, box), stop point, heading, the
   heading the copy holds, whether our thread sets it, the unused sites. A garage made
   as a forecourt box (`saeg###`) is built as a bay with a shed door, like a bay onto
   the business (`saeb###`).
10. **Trigger height (answered, not changed).** LOCATE_STOPPED_CHAR_IN_CAR_3D tests
    the vehicle's position (gta-reversed `CharacterCommands.cpp`: `LocateChar3D` line
    614 tests `GetCharCoordinates`, line 429, which is the vehicle's position for a ped
    in a car) inside a box of the radii around the trigger point: z radius 2 m for the
    ordinary sites, 4 for the lowrider, 1 for the racer. [read] The stock stop points
    sit over the base of their `grge` boxes [files]: bodLAwN +0.02, modlast (lowrider)
    +0.06, mdsSFSe +0.13, mds1SFS (racer) +0.13, vEcmod -0.02 m. So the stock racer
    site leaves a street racer the same margin the Sultan had on ours (0.92 m against
    1.0); our stock sets keep the stock stop point (+0.13), bays and boxes put it 0.15 m
    over the ground. That the box base is the floor is [inferred]. A rule from the
    radius (raise each check by half its z radius) would centre the window on the car,
    but the check also draws its marker at that z (`LocateChar3D` highlights the box,
    whose middle z is the point's; the marker is a 3D cylinder,
    `Shadows.cpp` `RenderIndicatorShadow`) [read]: the marker would float 0.5 m
    (racer), 1 m (ordinary) or 2 m (lowrider) above the floor, unlike the stock shops. Not done: on a level floor
    every stock car of the kind fits, as in the stock game. The risk is a sloped bay or
    box with a racer stopped away from its middle; if the next test shows a miss, the
    choice is the owner's (raise only the racer check, or level the bay).

### What the in-game test showed (val2, 2026-12-26) [seen in game]

Recorded in the validation notes of that run (untracked, `local/val2`). With the loose
`carmod1.scm` build of Lock Haven:

- The doors opened for cars of the right kind; the garage types and activation work.
  Our `SAEMODS` thread started the script: global 29000 went to 1 and a `carmod` thread
  appeared.
- ModLoader logged the loose file as handled by `gta3.std.scm` (its main-script
  handler), in `data/script` and again in a `script.img` folder; the game ran the
  stock CARMOD1 from `script.img`. With a car held still on the stock Idlewood
  TransFender point (which lies on the map's ground there), 40328 went to 3, the stock
  exit point was stored in 41712..41720 and the stock shop menu showed. At our three
  triggers, car at rest inside the box, 40328 stayed 0.
- So the loose-file route is dead, and the stock copy, once started, could pull a car
  into the stock shop at any stock point lying on a map.
- The Wheel Arch Angels test car (a Sultan) stood 0.92 m above the trigger point; the
  racer check allows 1.0 m (item 10).

### The next test in game: what it must show

1. A car of the garage's kind opens the door (as before).
2. Global 29000 reads 1 and a thread named `carmod` runs (it keeps the stock name).
3. With the player in a car near the garage, the shop's marker stands at our trigger
   point (the idle checks draw it each frame; in the exe it is a 3D cylinder marker,
   `CShadows::RenderIndicatorShadow`). Stopping on it starts the shop: 40328 goes to 1
   or more, the screen fades into the interior. That shows the carried copy ran.
4. Leave the shop: the car stands at the stop point facing into the garage; at a
   second or third TransFender (`heading_set_by_our_thread` true) it faces that
   garage's own way. Driving out of the 4 m box ends the copy (40328 3 to 0); with the
   door still open `SAEMODS` starts a fresh one at once, so 29000 reads 1 again (see
   "When it ends"). Seen in val3: 29000 stayed 1, and a death ended the copy.
5. On Lock Haven, a car stopped on the stock Idlewood point (1042.0, -1019.9) starts
   nothing: the stock script is not running.
6. Saving with the copy idle and loading: the shop still works (item 8, saving). Also
   after a visit with the car left at the exit and the player on foot at a save point:
   after the load, getting into a car away from the garage ends that copy (40328 3 to
   0, 29000 1 to 0), and the next opening starts the shop again.
7. After a visit, watching 40328 while driving out: it drops from 3 to 0 as the car
   leaves the 4 m box (the copy ending), while 29000 reads 1 again (the fresh copy).

## Still unknown

- Whether the carried copy runs as the stock one does (the next test above). The
  runtime plugin patching the 42 floats in memory stays the fallback, not built.
- Whether anything else in the copy depends on running as a streamed script. Nothing
  found in its commands (read above); only the game can show it.
- Whether a `grge` line with type 36..38 works without CHANGE_GARAGE_TYPE. Not tested;
  the build writes type 1 and changes it, as the stock game does (`ipl=` in the garage
  lines flips it for a test).
- Where the stop point must sit in a bay or a forecourt box (smaller than the stock
  boxes): the five stock boxes are all the evidence. A stock set uses the stock one.
- Whether the player's area reads 1 to 3 inside the mod shop (the heading fix arms on
  it); the stock script sets it with SET_AREA_VISIBLE and SET_CHAR_AREA_VISIBLE, so
  likely, not tested.
- Whether the swapped Loco Low Co and Wheel Arch Angels doors open as the TransFender
  door does in its place. Likely (same size, same object.dat row), not tested.
- Whether IS_CAR_LOW_RIDER and IS_CAR_STREET_RACER test the same handling bits as the
  door. Likely, not decompiled.

## Found on the way: stock scripts that jump into the stock main part [files]

Eight stock streamed scripts call a subroutine or start a thread in the stock main part
by a positive jump target: BCESAR2 and BCESAR3, SLOT_MACHINE, BASKETB, BLACKJ, WHEELO,
LOWR_CONT and DANCE (main offsets 98095, 99487, 101932, 103840, 117409, 118148, 118250).
Under our own main.scm those offsets hold our code, so starting any of them would run
whatever lies there. None of the scripts our maps start today does this (the test checks
every script marked `runs` and every brain we register), and CARMOD1 does not; the casino and basketball scripts on
the plan do.
