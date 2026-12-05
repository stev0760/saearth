# Left-hand traffic: prior art and the exe's lane code

Research for BL-9b (`docs/PLAN.md`), 2026-12-03. **Sections 1 to 5 are reading only:
nothing was patched or run in game for them.** Everything there about what the exe does
comes from reading a decompiled copy of the 1.0 US exe in Ghidra. The prototype built
from it the same day, and what it did in game, is in
`docs/spikes/93-left-hand-lanes-in-the-plugin.md`. Tags as in `prior-art-and-limits.md`: [P] the author's own page or code, [S] a
forum post or article about it, [R] read in gta-reversed or plugin-sdk, [M] read in the
exe by us.

## 1. Short answer

- **Nobody has done this before** for SA, III or VC: no mod, ASI, CLEO script or exe
  patch makes the AI traffic keep left. Forum answers since 2007 call it "hardcoded"
  and "impossible without modifying the exe". IV and V have no such mod either.
- **The exe's lane code is small and uniform.** A car's place across the road is
  worked out in one way everywhere: (lane offset of the link + lane number) x 5.4 m,
  measured to the right of the direction of travel. All 26 uses of the 5.4 m lane width
  in car control read one shared constant, in 8 functions. Flipping those reads to
  -5.4 would mirror every lane across the path line, which is what left-hand traffic
  needs. Two more small side rules were found (turn choice by lane, a bicycle nudge)
  and one to look at in game (pulling over for sirens).
- By BL-9b's own rule ("few, similar places: the plugin replaces the path-file route")
  this is the good case. The next step is a prototype on Lock Haven, measured in game.

## 2. Prior art

Searched in English, Japanese, Russian, Brazilian Portuguese, Indonesian/Malay and
Spanish, on the main SA modding sites, and in GitHub code (2026-12-03).

| What | Method | Licence | Bearing |
|---|---|---|---|
| thegtaplace forum, 2007 [S] (https://thegtaplace.com/forums/topic/10554-can-you-please-get-me-a) | asked; "does involve editing the vehicle paths"; nothing released | - | none |
| GTAForums "Left hand drive" [S] (https://gtaforums.com/topic/193847-left-hand-drive/, through search snippets) | paths are "A--B 2 lanes", so "impossible to reverse this without modifying the exe file"; "hardcoded" | - | agrees with what we read |
| Real Traffic Fix, Junior_Djjr [P] (https://github.com/JuniorDjjr/real-traffic-fix) | mid-function hooks that set a car's lane index: in `GenerateOneRandomCar` (0x4308C9) big and slow vehicles take lane 1; in `PickNextNodeRandomly` (0x42E98B) no lane changes near a fast player | MIT | the only public code that changes lanes inside these functions; does not change the side. Under a mirrored lane rule its lane 1 is still the kerb-side lane, so it should stay right (inference) |
| Project2DFX `DistantCars` [P] (https://github.com/ThirteenAG/III.VC.SA.IV.Project2DFX) | draws far-away car lights per lane with its own copy of the lane rule (`laneWidth = 5.4f`) | GPL-3.0 (read only, never imported) | a user who installs it would see the distant lights on the right on a left-hand map |
| fastman92 limit adjuster, "fastman92 path format" [P] (https://www.gtagarage.com/mods/show.php?id=26740, format: https://gtamods.com/wiki/Fastman92_Path_Format) | a different path file format with 16-bit navi ids, which lifts the 1,024 navi nodes per area | closed source, all rights reserved | would keep the path-file route alive on dense maps, but needs a tool the user installs and changes the in-memory structures; not pursued |
| Open Limit Adjuster [P] (https://github.com/GTAmodding/III.VC.SA.LimitAdjuster) | pool limits only | MIT | no path limits |
| GTA IV "GTA London", GTA V "Project London" and "Little Britain" [S] | wished for; "you can't flip traffic"; one estimate of 210 hours to redo V's roads | - | no mod made it |
| BeamNG "Swap Traffic Direction" [P] (https://www.beamng.com/resources/swap-traffic-direction-change-driving-direction.39529/) | flips the map's driving side in memory and rebuilds the AI road network; "nothing is saved to the map files" | - | the same idea as the plugin route, in another game; its caveats (painted lines stay, traffic respawns) |
| gta-reversed PR #1540 (open) [P] (https://github.com/gta-reversed/gta-reversed/pull/1540) | corrects `CCarPathLink::OneWayLaneOffset` and the lane field names against the exe | MIT | matches our own reading of the exe (section 4); our local gta-reversed has the older, wrong version |
| re3 / reVC | fully reversed III and VC, lane code included | none; taken down (Take-Two, 2021; again 2025) | not read; stays off limits |

Nothing found for SA total conversions set in left-driving countries (London, Japan,
India, Indonesia, Malaysia, Hong Kong, South Africa, Australia): they change skins and
text, not the traffic side. Code that reads lane fields for other reasons (turn-signal
plugins such as plugin-sdk's `UniversalTurnlights`) is a compatibility check for later.

## 3. Setup (reproducible, all local)

- Ghidra 12.2 (Apache 2.0) and Eclipse Temurin JDK 25 (Ghidra needs Java 25) unpacked
  into `local/re/`, each checked against its published SHA-256. Ghidra's settings,
  cache and temp folders point into `local/re/ghidra-user/` (`support/launch.properties`),
  so nothing is written to the user profile.
- The exe copied from the install to `local/re/exe/gta_sa.exe` (14,383,616 bytes, SHA-256
  a559aa77...cbd26, the same as the install's). The install's own file is never opened
  by Ghidra.
- Names: `tools/re/gta_reversed_names.py` reads gta-reversed's hook list into
  `local/re/names.csv` (9,686 names: 7,357 functions, 2,329 globals).
- Import and analysis, headless:
  `-preScript SetupAnalysis.java -preScript ApplyNames.java names.csv`, then
  `-postScript MergeSplitChunks.java`, then `-postScript LaneCensus.java <out dir>`
  (scripts in `tools/re/ghidra/`). Analysis takes about 4 minutes.
- **A quirk of this exe:** many functions are split into pieces joined by plain jumps
  (a function starts with a jump to a few instructions elsewhere, which jump back).
  Plain auto-analysis turns each piece into its own function, and `GenerateOneRandomCar`
  decompiles as a six-byte stub. So the function-start searches and "Shared Return
  Calls" are switched off, the names go in before analysis, and the pieces are joined
  to their named function afterwards (535 pieces).
- Check that the image is right: on a plain analysis, all seven car-control addresses
  from BL-9b were function starts, and 6,334 of gta-reversed's 7,357 function addresses
  were found as function starts without any help.
- The Ghidra project, the decompiled text and the logs stay in `local/re/` and are never
  committed or shipped. This page holds addresses and plain descriptions only.

## 4. How the exe places a car across the road [M]

- The lane helper `CCarPathLink::OneWayLaneOffset` (0x44DB00) returns where lane 0 sits,
  in lane widths, from the path line:
  - no lanes one way: 0.5 - lanes / 2 (a one-way link: its lanes centred on the line);
  - no lanes the other way: the same, with the other count;
  - lanes both ways: 0.5 + path width / 16 / 5.4 (lane 0 starts half a lane plus the
    median beyond the line).

  This is what PR #1540 says. Our local gta-reversed has the older version (it tests the
  counts the other way round and halves the width term), so it is not to be relied on
  here.
- Every caller then does: offset = (helper + lane number) x 5.4 (the float at 0x858C50),
  and places the point at link position + offset x (dir.y, -dir.x), using the travel
  direction along the link. (dir.y, -dir.x) is the direction of travel turned to the
  right: right-hand traffic. The same formula sets the start and end of the curve a car
  follows from link to link, so turns, lane changes and spawns all follow it.
- Mirroring needs only the sign of that offset. With -5.4 in its place, lane 0 sits just
  left of the line and higher lanes further left: the kerb lane becomes the leftmost,
  as on a left-hand road, and the lane numbers keep their meaning.

## 5. Census [M]

Reads of the lane width (0x858C50, 5.4), 27 in all:

| Function | Address | Reads at | What it is | Left-hand |
|---|---|---|---|---|
| `CAutoPilot::ModifySpeed` | 0x41B980 | 0x41BAE4, 0x41BB0F | length of the curve between the two lane points (time to drive it) | flip |
| `CCarCtrl::ClipTargetOrientationToLink` | 0x422760 | 0x4228C7, 0x4228D9, 0x4228EB, 0x422901 | the two road edges a car's heading is kept between (it also holds an inline copy of the lane helper, 0x422895) | flip |
| `CCarCtrl::PickNextNodeToFollowPath` | 0x427740 | 0x427D38, 0x427DB0 | lane points of the next curve | flip |
| `CCarCtrl::DealWithBend_Racing` | 0x428040 | 0x4284A6, 0x4284D7, 0x42850C, 0x42853F, 0x428634, 0x428666, 0x42869B, 0x4286CD | road edges for the racing line | flip |
| `CCarCtrl::PickNextNodeRandomly` | 0x42DE80 | 0x42EA36, 0x42EAAE | lane points of the next curve | flip |
| `CCarCtrl::GenerateOneRandomCar` | 0x430050 | 0x431135, 0x431165 | where a new car appears in its lane | flip |
| `CCarCtrl::SteerAICarWithPhysicsFollowPath` | 0x434900 | 0x434AC6, 0x434AF4, 0x434ED3, 0x4353BE | the steering target in the lane | flip |
| `CCarCtrl::UpdateCarOnRails` | 0x436540 | 0x43670F, 0x436747 | position of cars moved on rails (away from the player) | flip |
| `CClouds::Render` | 0x713950 | 0x713C33 | clouds | leave |

Other side rules found:

- **Bicycle nudge.** A BMX (vehicle type 10) gets 1.458 m added to its offset (the float
  at 0x859010), toward the kerb on a right-hand road. Read at 0x431175 and 0x431183
  (`GenerateOneRandomCar`), 0x434B00 and 0x434B0A (`SteerAICarWithPhysicsFollowPath`),
  0x436757 and 0x436765 (`UpdateCarOnRails`). Left-hand: flip too.
- **Which lane turns which way.** `PickNextNodeRandomly` prefers, on roads with two or
  more lanes one way, the turn code 4 from lane 0 (next to the centre line) and code 2
  from the kerb lane; straight ahead from the middle lanes or on roads with fewer than
  three lanes. The codes come from `CCarCtrl::FindPathDirection` (0x422090): 1 straight,
  otherwise 4 or 2 by the sign of the cross product of the two road directions (4 reads
  as a left turn). Its only caller is `PickNextNodeRandomly` (0x42E0C9). It is a
  preference: when no preferred turn fits, any turn is taken. Left-hand: swap 2 and 4.
- **Pulling over for a siren.** `CCarAI::MakeWayForCarWithSiren` (0x41D660, decoded in
  gta-reversed [R]) picks a "swerve left, stop" or a "wait" for cars ahead of an
  emergency vehicle. Which way the swerve actually moves a car is not clear from the
  names; to be looked at in game before deciding.
  Read and seen on 2026-12-04 (`docs/spikes/95-lane-mirror-remaining-tests.md`) [M]:
  the action the stock code lets through (20) steers to the right, with the sign of
  the "turn right" action in `CCarCtrl::SteerAICarWithPhysics`; gta-reversed names
  the two actions the other way round. Cars to the right of the siren car's line
  swerve right and stop, cars to its left wait, oncoming cars the other way round. A
  side rule after all: the mirror turns the other action into the wait (the operand
  of one compare, 0x41D9A3). In game: every swerve steers left with the mirror on,
  right with it off.
- **Not side rules:** the lane helper itself (distances only); the two helper calls in
  `CCarCtrl::PickNextNodeToChaseCar` (0x427704, 0x427727), whose results are thrown
  away; lane resets to 0 in `JoinCarWithRoadSystem`, `CreateCarForScript`, the road
  blocks and the remote-control car; road blocks span all lanes from the lane counts
  (gta-reversed [R]); `CPathFind::FindNodeCoorsForScript` (0x4505E0, 0x450780) moves a
  script's road point off the line by half a lane plus the width, on a side fixed by
  the road's orientation, not by the traffic side; `CRadar::Draw3dMarkers` (half lane
  width as a marker size). Our scripts use `GET_CLOSEST_CAR_NODE` only for points.

Searched for and not found: 5.4 as a double, 1/5.4, and 5.4 or its half as an
instruction immediate. Copies of 5.4 and 2.7 in `.data` (0x8D2954, 0x8D2208) have no
references. A check that does not rely on Ghidra's disassembly: a scan of the raw
bytes of every executable section of the exe for the four constant addresses (0x858C50,
0x859010, 0x858EEC, 0x859AA8) and for the bit patterns of 5.4 and 2.7 finds exactly the
instructions listed above (the address is the operand 2 bytes into each) and nothing
else.

## 6. The plugin route this points to

Built as a prototype and seen in game on Lock Haven and Graaff-Reinet on 2026-12-03
(`docs/spikes/93-left-hand-lanes-in-the-plugin.md`): steps 1 to 3 below as written.
Step 4 and the multi-lane turns followed on 2026-12-04 (`docs/spikes/95`): the siren
rule is mirrored too, and the turns by lane were counted and are mirrored.

1. Path files for a left-hand map stay ordinary two-way roads, as on a right-hand map:
   no doubled navi nodes, no 1,024 limit beyond the stock one, no split junctions.
   This assumes the path line sits where it would for right-hand traffic with nothing
   shifted toward one side; a first look found no such shift in our path writer
   (outside the left-hand split itself) for roads with unequal lanes each way. The
   prototype confirms it.
2. At start, if the active map is left-hand, the plugin points the 26 car-control reads
   of 0x858C50 at its own float holding -5.4, and the 6 reads of 0x859010 at -1.458.
   Each read is a 4-byte address inside an instruction; before changing one, the plugin
   checks that those 4 bytes hold the expected address, and skips the whole patch (with
   a line in its log) if any differs. No game bytes are stored in our code, only
   addresses. Right-hand maps run the game's own code untouched.
3. Swap the turn codes 2 and 4 that `FindPathDirection` returns (its only caller is the
   lane-preference code).
4. Look at the siren pull-over in game; patch its choice only if cars move the wrong way.
5. Test on Lock Haven, then Cork and Graaff-Reinet (the map refused today), with the
   measurements from BL-9e: cars on the left mid-street and near junctions, cars off the
   road, turns at junctions on multi-lane roads, sirens, road blocks, a race.

What could still be missed: a place that offsets cars sideways without the shared
constant would show up in game as cars on the right or off the road, which the BL-9e
measurements catch.

The route for every left-hand map since 2026-12-04 (owner: "Yes. We got it working.
And this is cleaner than the old way"): `driving_side` left alone writes `[traffic]
mirror_lanes=1`; the path-file route of spike 82, its density refusal and the recipe
key `lane_mirror` are gone (generator 31).

## 7. Open questions for the owner

- Go ahead with the prototype? Yes (owner, 2026-12-03); built, spike 93.
- re3 stays unread (recommended: it was taken down and settled out of court).
- The fastman92 path format is not pursued (recommended: closed source, a tool users
  must install, and it changes the structures our plugin reads).
