# The stock mod-shop script (CARMOD1), read through the tool's own reader

Date: 2026-12-26. Read only. Nothing was built or installed, no patched script was
written, and the game was not started. Nothing here was tested in game.

This note is the reading side of the mod garages (gap register TD-1 to TD-3, plan steps
3 and 4). Whether the tool may write a patched copy of this script is plan question 3,
the owner's to decide; the last section is a plan for when he answers, not work done.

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

The script ends itself (TERMINATE_THIS_SCRIPT @14255, reached through the cleanup
subroutine at @13950) when the player is not playing (@1419) and at the end of a visit;
the stock main starts it again the next time a garage opens. [files for the jumps;
"end of a visit" inferred from the cleanup calls at @10071, @10232, @10881]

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

## What a patched copy would change (plan for when question 3 is answered)

Not built. If the owner says yes:

1. **Inputs.** The user's own `script.img` entry CARMOD1, sized by the stock table (entry
   66). The build refuses unless `reader.read_streamed` finds exactly the shape above: 8
   LOCATE_STOPPED_CHAR_IN_CAR_3D, 5 exit runs into 41712..41720, the 3 headings, no jump
   into the main part, size 24,477. A different script means a different file, not a
   different patch.
2. **Patch in place.** Rewrite only float values at the offsets above: per normal site k
   (at most 3), the trigger triple twice (idle and pick) and the exit run; the lowrider
   site and the racer site once each plus their exit runs; the 3 headings from the boxes'
   facing. Same size, so every jump and the streamed table's size stay valid. A site the
   map does not use gets a point no car can reach (for example far below the ground);
   which one is a design choice to make then.
3. **Limits** follow from the code, not from the patch: 3 normal sites, 1 lowrider, 1
   racer per map, and one exit heading per kind, so the normal garages of one map must
   face the same way. More needs a rewritten script, not a patch.
4. **Our main.scm** gets the start condition of main@60190 over our garage names, with
   the instance guard (its own scratch global, not 2852 unless reserved), the garage
   type set at start (CHANGE_GARAGE_TYPE, or 36..38 in the IPL if that is proven), the
   garages activated, 9328 left 0, nothing in 40328..41948 (already held back in
   `layout.HELD_BACK`).
5. **Delivery**, untested either way: a loose `carmod1.scm` in the map's ModLoader
   folder (ModLoader's streamed-script override), or the runtime plugin rewriting the 42
   floats in memory after the script loads. Both keep the copy out of the repo and the
   user's install (rules 1 and 2). The first in-game test must show which copy the game
   ran (for example a site moved to a point only the patched copy knows).
6. **The garage.** A `grge` box with a stock door model, the trigger point inside it as
   in the stock boxes (about 4 to 6 m in from the box's sides, near the floor), a name of at most 7
   characters; the Pay 'n' Spray work (`garage` rules, `IplGarage`) carries over.

## Still unknown

- Which copy the game loads: a loose `.scm` through ModLoader, or a plugin patch. Not
  tested.
- Whether a `grge` line with type 36..38 works without CHANGE_GARAGE_TYPE. Not tested.
- Where the trigger point must sit in a box of another size or facing: the five stock
  boxes are all the evidence.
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
