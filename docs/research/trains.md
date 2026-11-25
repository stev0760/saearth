# Trains: track files, ambient trains, level crossings

Date: 2026-11-25. Nothing here was run in game. The game was in use by another session
and this work does not launch it. Every statement carries its evidence level:

- **[stock]** measured on the owner's PC 1.0 US install, read only. No game bytes are in
  the repo; scripts that read it live in the scratchpad or skip without
  `SAEARTH_SA_INSTALL`.
- **[exe]** read in the disassembly of the owner's `gta_sa.exe` (1.0 US, 14383616 bytes)
  with capstone, at the address given. This is the strongest evidence short of a game run.
- **[gta-reversed]** read in https://github.com/gta-reversed/gta-reversed (master,
  fetched 2026-11-25). It is incomplete. Several train functions are not reversed there
  (`ReadAndInterpretTrackFile`, `DoTrainGenerationAndRemoval`, `CreateMissionTrain`,
  `FindMaximumSpeedToStopAtStations`); the reversed body of `InitTrains` sits behind a
  `return plugin::Call`.
- **[ReSA]** read in Ghidra-derived notes in https://github.com/pedrokilo/ReSA
  (`reversing/VehicleAudio355Evidence/Train_*.txt`). This is third-party
  reverse-engineered pseudocode. Where this document relies on it, the key constants
  were checked against the exe and are marked [exe].
- **[docs]** the gtamods wiki (`tracks.dat`), the Sanny Builder opcode library
  (`sa.json` v1.68), and the ModLoader 0.3.10 plugin docs in `local/tools/modloader`.
- **[inference]** reasoning from the above. **[untested]** marks what only the game can
  settle.

Code: `engine/src/saearth/writers/tracks.py` (reader and writer),
`engine/src/saearth/generate/rail.py` (stage), `tools/spikes/railplan.py` (Lock Haven
report). Tests: `engine/tests/test_writers_tracks.py`, `engine/tests/test_rail.py`.

## In-game results (added after spike 17)

The tests of section 10 were run later the same night; `docs/spikes/17-railway.md`
has what was run and seen. Where the game settled a point marked [untested] or
[inference] below, or disagreed, it is listed here (marked **[game]**); the sections
below are otherwise left as written.

- **Stock tracks load when a map ships none.** With no track files in the map
  folder the stock four load: a stock tram and a Brown Streak ran inside the 6 km box,
  under our terrain. Every map ships all four. [game]
- **`<map>/data/paths/tracks*.dat` is where ModLoader takes them from.** [game]
- **No script is needed for random trains**: they ran with every script thread parked
  by the test harness. [game]
- **Speed units**: `m_fTrainSpeed` x 50 = m/s; the cruise byte is m/s (measured from
  positions). [game]
- **Node z is the wheel bottom** (the carriage's collision box bottom, within 0.1 m on
  flat ground; the tram's box reaches 1 m lower). The build puts nodes 0.1 m over the
  ballast top, 2 cm over the drawn rails (section 6, "Train z"). [game]
- **Open end**: the train runs the straight chord from the last node to node 0, at
  the height interpolated between them, and carries on; no crash, also with the player
  driving. [game]
- **Stations**: closely spaced flags (144 m) keep a train under 9 m/s; it stops about
  20 s at each. [game]
- **Removal** happened 220 to 315 m from the camera (the pass runs about once a
  second); a train standing at a station near the camera is never removed. [game]
- **Derail**: a player-driven freight held at 60 m/s left the rails entering an
  R = 30 m curve (about 9.5 degrees per node); at 30 m/s it did not. [game]
- **Train types and speed can be set at run time**: the plugin's per-map
  `freight_only` and `boxcars` rewrite the set table (section 11), and the box car
  `freibox` runs in a random set; `max_speed_mps` caps random trains. [game]
- **Headroom over a railway** is now 5.6 m (`gradesep.RAIL_HEADROOM_M`): the stock
  freight engine and box car are about 4.8 m from wheel bottom to roof (DFF geometry).
- **Level crossings**: the fixed 20 m / 17 m approach layout of section 10 is
  replaced by nodes derived from the light boxes (`railbed.approach_cuts`). In
  OpenStreetMap the road and the railway share the crossing node, so the road is two
  edges that both end at the tracks. In game the stock barrier pairs placed after
  section 4's pattern lowered for every train (from about 120 m), the game's own
  `ShouldCarStopForBridge` held cars 7 to 34 m back, and they drove on after the
  train; no car stood on the tracks while a train passed (all nine crossings on
  the Lock Haven route watched once each).
  [game]
- **Random train generation can stall on a busy map**: the generator asks for a set's
  models once and waits; on the full Lock Haven map they never all arrived (thrown out
  again by the streamer) and no train came for 20 minutes. The plugin now asks again
  as GAME_REQUIRED after 3 s. [game]
- **Player-driven trains at a there-and-back turn** reverse on the spot at the turn
  node and come back along the same nodes; no derail, no crash. [game]

## Summary

1. A track file is text: a node count, then `x y z flag` per node. The game keeps each
   coordinate to 1/8 m in an int16, so nodes must lie within +-4096 m. It measures
   distance along the track in 2-D and stores it as `uint16(3 * metres)`, so a track can
   be at most 21845 m long. Every track is a loop: after the last node a train runs
   straight back to node 0. [exe, ReSA, stock]
2. Random trains are generated by the engine. No script is needed: `InitTrains` clears
   the "disable random trains" byte [exe] and the stock `main.scm` has no
   `SWITCH_RANDOM_TRAINS` in its main part [stock]. Trains spawn only on `tracks.dat`.
   Trams on `tracks3.dat` spawn only while the camera is in the San Francisco weather
   box. `tracks2.dat` and `tracks4.dat` are for mission trains. Only one random train
   exists at a time. It spawns 170 to 220 m along the track from a node within 70 m of
   the camera, and it is deleted when all of its carriages are more than 220 m from the
   camera. [exe]
3. The train type is not chosen per track. Random trains cycle through eight fixed sets:
   three are freight (engine plus 2 to 4 flat cars) and five are Brown Streak
   passenger sets. [exe]
4. **Recommendation for the open line: there-and-back.** The line goes out along the
   mapped track and comes back along the same nodes. Each end runs about 900 m past the
   map edge, so the turn happens where every train has already been deleted. The six
   station slots the game requires go at the turns. This needs no invented geometry
   inside the map. The engine stage implements it.
5. Road traffic stops for trains only through the stock `traincross1` object. While a
   train's front carriage is within 120 m, it marks the car path links in a 24 x 24 m
   box around itself. A car stops when its **next** link is marked and its **current**
   link is not [exe]. gta-reversed reads that last condition differently. The arm model,
   `traincross2`, lowers and raises by itself. The light coronas flash. [gta-reversed]
   Nothing in the path files or the track files links a crossing to a track.
6. Stations are the flag in `tracks.dat`: exactly six slots. Every train stops at them,
   freight included. It slows down over the last 500 m and waits 10 s (freight) or 20 s
   (Brown Streak). [ReSA, partly exe]

**This changes the plan for crossings.** The path compiler must **not** set the
"train crossing" bit (navi bit 18). The game sets and clears it at run time through
`traincross1`; a bit written into the file would stop cars at that spot forever
[inference from exe 0x49D420]. What the path compiler does need is approach nodes
placed around each crossing (section 10). gta-reversed's version of the car-stop test
does not match the exe.

## 1. The track files

### Format [stock, exe, ReSA]

    926
    2555.46 2292.25 2.27664 0
    2559.08 2278.01 1.98807 0
    ...

- The first line is the node count. An optional earlier line `processed` is skipped
  (ReSA `ReadAndInterpretTrackFile`). No stock file has it.
- Each node line is `x y z flag`, read with `sscanf("%f %f %f %d")`. Lines end at `\n`.
  The stock files use CRLF, and `\r` is harmless to `sscanf`. The last node line must
  end with `\n`, because the reader scans for it [ReSA]. All four stock files end with
  CRLF [stock].
- Units are metres in world coordinates. The game stores `int16(int64(v * 8))`, which
  truncates toward zero (ReSA, and the 0.125 multipliers in the exe at 0x6F7BA8 and
  elsewhere). So the usable range is -4096 to 4095.875 m, at 1/8 m resolution.
- Stock numbers are printed like C's `%g`, with six significant digits. 26 hand-edited
  values such as `1799.0` break that pattern [stock]. Our reader keeps each line's text,
  so the four stock files round-trip byte for byte
  (`test_stock_files_round_trip_byte_for_byte`).
- File size: the reader allocates a 0xB530 = 46384-byte buffer [exe 0x6F55FA]. The
  largest stock file is 25474 bytes.
- The flag: a non-zero value marks a station. It is read only for track 0, because the
  `skipStations` argument is the track index: the exe passes 0 for `tracks.dat` at
  0x6F745B. Each flagged node overwrites the next entry of `aStationCoors[6]`
  (0x8D48F8) [ReSA, exe]. There is no bound check, so more than six flags would
  overwrite whatever follows the array [inference from ReSA]. The wiki says
  "1 - left side exit, 2 - right side exit" [docs]. Stock uses only 1 [stock], and the
  side is untested.

### Which file is which [exe, stock]

`InitTrains` (0x6F7440) reads them in this order, as track ids 0 to 3: `tracks.dat`,
`tracks3.dat`, `tracks2.dat`, `tracks4.dat`.

| Id | File | Nodes | Bytes | Closing step | 2-D loop | What it is |
|---|---|---|---|---|---|---|
| 0 | tracks.dat | 926 | 25474 | 15.5 m (closed) | 18107 m | the main loop LS-SF-LV: random trains; 6 station flags |
| 1 | tracks3.dat | 300 | 8328 | 20.0 m (closed) | 5128 m | SF tram loop: random trams |
| 2 | tracks2.dat | 67 | 1892 | 395 m (open) | 1045 m | short SF piece near Cranberry Station, 10 to 350 m from the main line: mission only |
| 3 | tracks4.dat | 656 | 18347 | 4751 m (open) | 13595 m | runs 3.8 to 5.1 m beside tracks.dat, from LV to LS via SF: the second rail line of the double track, mission only |

So stock already ships two open lines, but only mission scripts use them. Missions
presumably never let a train reach the far end [inference].

### Stock statistics [stock]

Spacing is the 2-D distance between consecutive nodes, closing segment excluded.

| | tracks.dat | tracks3.dat (tram) | tracks2.dat | tracks4.dat |
|---|---|---|---|---|
| spacing median (m) | 14.85 | 12.88 | 8.51 | 12.53 |
| spacing 5% / 95% / max | 3.8 / 45.3 / 256.1 | 2.0 / 51.5 / 183.6 | 2.1 / 19.5 / 39.6 | 5.0 / 25.7 / 48.4 |
| grade per segment median / 95% / max | 1.4% / 14.1% / 25.0% | 0 / 29% / 43.9% | 0 / 16.5% / 19% | 2.0% / 14.9% / 24.7% |
| grade over at least 50 m, max | 24.6% | 41.8% | 15.8% | 24.5% |
| turn per node median / 95% / max | 1.65 / 7.4 / 15.2 deg | 0.67 / 24.1 / 42.5 deg | 1.3 / 17.7 / 129 deg | 0.83 / 7.2 / 112 deg |
| nodes turning > 5.13 deg (derail rule, section 6) | 144 / 926 | 165 / 300 | 16 / 67 | 77 / 656 |
| radius through nodes i-2, i, i+2: min / 5% / median | 17.9 / 81 / 573 m | 7 / 10 / 217 m | 18 / 22 / 281 m | 43 / 102 / 1029 m |
| z range (m) | -5.5 to 95.6 | 6.0 to 82.8 | 2.8 to 24.7 | -5.5 to 95.6 |
| coordinates not on the 1/8 m grid | 2693 / 2778 | 886 / 900 | 200 / 201 | 1926 / 1968 |

The stock main line is steep (95th percentile 14%) and has sharp corners. Random trains
do not care, because they move on rails and not under physics (section 6).

### How the game measures distance [ReSA; the reversed `ProcessControl` agrees; 1/3 at 0x859040 exe]

After reading, each node gets `m_nDistanceFromStart = uint16(int64(3 * d))`. Here `d`
is the running sum of 2-D (x, y only) distances between consecutive nodes. The total
includes the step from the last node back to node 0. The game keeps the total as a
float (`arrTotalTrackLength`). Rail distance is node distance / 3. Consequences:

- Height never adds length. A train runs at the same "speed" up a slope as on the flat.
- The loop, closing step included, must stay under 65535 / 3 = 21845 m. Past that the
  u16 wraps [inference].
- Two consecutive nodes with the same stored distance make the interpolation in
  `ProcessControl` divide by zero (`fTrackNodeDifference`) [gta-reversed]. That happens
  with no plan step, or a plan step under 1/3 m. Our writer refuses plan steps under
  0.5 m.

### Loops [gta-reversed `ProcessControl`, ReSA]

The rail distance wraps modulo the total length. The node after the last one is node 0
(`nextNodeIndex = 0`). Position is a straight interpolation between the current and the
next node. **So a track is always a closed loop.** On an open file, a train that reaches
the last node runs along the straight chord back to node 0, through whatever stands in
between [inference from code; untested]. There is no stop and no "end of track" state.

### What ModLoader does [docs]

ModLoader 0.3.10 `std.data` overrides `tracks.dat`, `tracks2.dat`, `tracks3.dat` and
`tracks4.dat` by file name. They are never merged. So a map must ship all four. With
only `tracks.dat`, the stock tram loop (x -2370 to -1528, y -70 to 1381) would lie
inside our +-3000 m map. Trams would then appear on it, on invisible rails, while the
camera is in the SF weather box (section 2). An empty file is not safe either: the tram
generator computes `rand % NumTrackNodes[1]`, which divides by zero [exe 0x6F7FFF]. So
the engine writes a 20 m square placeholder loop at about (4000, 4000) into every
unused file (`tracks.placeholder_loop`). The track files are read once per game process
(`if (!pTrackNodes[i])`). A changed file needs a game restart, not just a new game [ReSA].

## 2. How random trains are created

### Generation and removal: `CTrain::DoTrainGenerationAndRemoval` (0x6F7900)

Read in ReSA. Constants checked in the exe are marked.

- **Rate.** Every 3000 ms the game checks whether the player is within 60 m (2-D) of
  any `aStationCoors` entry (60 at 0x858B34). If so, the pass runs every 1 ms with a
  70 to 100 m search radius. Otherwise it runs every 950 ms with 70 m
  (0x3B6, 0x428C0000 / 0x42C80000) [exe].
- **Removal.** Each pass, every random train (not a mission train) whose carriages are
  *all* more than 220 m from the camera (2-D) is deleted, unless the player is in it.
  The 220 is at 0x863994 [exe].
- **One at a time.** If any random train exists, nothing new is generated [exe
  0x6F7D6D].
- **Picking a place.** A random node of track 0 is drawn. If it is within the radius
  of the camera, the game walks along the track in a random direction until the node
  is at least 170 m away (0x858F98) [exe]. If the walk overshoots 220 m it steps back
  one node. The train is created once its models are loaded, and only if that node is
  more than 60 m from the camera [exe]. A node in a tunnel cull zone is skipped while
  the player is more than 6 m above it and outside one. So a train appears only while
  the camera is within about 70 m of a track 0 node. It is born 170 to 220 m away along
  the track.
- **Trams.** Track 1 is tried only when the track 0 draw missed and
  `CWeather::WeatherRegion == 2` [exe 0x6F7FDA]. In gta-reversed the region is SF when
  x < -1430 and -580 < y < 1430. The tram set is 8 or 9 at random.
- **Type.** `config = (last + 1) % 8`: the eight sets come in strict rotation [exe
  0x6F7F81]. The sets are at 0x8D44F8, 16 entries of 16 model ids [exe]:

| Set | Models | Length (collision box) | What |
|---|---|---|---|
| 0 | 537 freight + 4 x 569 freiflat | 92.0 m | freight |
| 1, 2, 4, 7 | 538 streak + 2 x 570 streakc | 57.9 m | Brown Streak |
| 3 | freight + 3 freiflat | 73.6 m | freight |
| 5 | streak + 3 streakc | 78.8 m | Brown Streak |
| 6 | freight + 2 freiflat | 55.2 m | freight |
| 8 / 9 | 2 x tram / 1 tram | 17.9 / 9.0 m | tram (random, track 1) |
| 10 to 15 | freight + 1 / streak + 2 / freight + 3 + freight / freight + 5 / tram / streak | | mission sets (stock missions use 9 to 15) |

  `freibox` (590) is in no set. Carriage lengths come from the collision boxes in the
  stock DFFs: freight, freiflat and freibox 18.4 m, streak 16.2 m, streakc 20.9 m,
  tram 9.0 m [stock].
- **Speed.** Track 0 trains get a cruise speed of `rand % 30 + 15` (15 to 44) [exe
  0x6F7C47]. It is halved if the start node is within 300 m of (2222, -1750) [exe
  0x6F7C93..0x6F7CB3]. That point is near Unity Station in stock, but it is a fixed
  world point. **On our map, (2222, -1750) lies inside the +-3000 box**, so trains
  spawned near it run at half speed. It does not matter for Lock Haven, where the line
  is at y near -600 there. Trams get `rand % 7 + 7` [exe]. `SetTrainSpeed` stores
  `speed / 50` per frame step [gta-reversed], which reads as metres per second
  [inference]. 44 m/s would be 158 km/h; this is untested.
- **Station stops apply to random freight too.** The constructor sets
  `bStopsAtStations` for every train. Only mission trains clear it [gta-reversed,
  ReSA `CreateMissionTrain`].

### Script

- Stock `main.scm` [stock, scanned for the opcodes with plausible argument tags]: the
  main part (offset < 194146) contains no `06D7 SWITCH_RANDOM_TRAINS`. Missions 3, 26,
  28, 30, 38, 50, 53, 54, 61, 65, 69, 70, 83, 104, 113, 119, 122 and 127 switch random
  trains off (0) and back on (1) around train missions. `06D8 CREATE_MISSION_TRAIN`
  appears 22 times, with types 9 to 15. `06DC` and `06DD` set the speed and cruise
  speed. `09CF SET_TRAIN_FORCED_TO_SLOW_DOWN` appears only in mission 30.
- Opcodes [docs]: `06D7 SWITCH_RANDOM_TRAINS(bool)`, `06D8 CREATE_MISSION_TRAIN(type,
  x, y, z, direction) -> train` (the nearest node over all four tracks;
  `FindClosestTrackNode`), `06D9 DELETE_MISSION_TRAINS`, `06DB DELETE_ALL_TRAINS`,
  `06DC SET_TRAIN_SPEED`, `06DD SET_TRAIN_CRUISE_SPEED`, `07BD DELETE_MISSION_TRAIN`,
  `07C7 SET_MISSION_TRAIN_COORDINATES`, `0981 HAS_TRAIN_DERAILED`.
- **Our story-free script (`scm/minimal.py`) needs nothing** for random trains
  [inference from exe + stock]. A forced slowdown toward the locked-city crossing
  points only affects trains flagged by `09CF` (`CalcDistanceToForbiddenTrainCrossing`
  [gta-reversed]), so the stat 181 rule does not touch trains. Untested: whether
  anything else in the engine switches random trains off. The first in-game test
  shows this.

## 3. The open-line problem

Lock Haven's main line enters at the east edge and leaves at the north edge. The game
has no open tracks for random trains.

| Option | What it needs | Verdict |
|---|---|---|
| **There-and-back**: nodes out along the line, then back along the same nodes; each end carried on past the map edge | Line geometry past the edge (mapped, or straight on); nodes inside +-4096; loop = 2 x one way <= 21845 m, so the one-way run must be at most about 10.9 km | **Recommended.** No invented geometry in view. Trains appear in both directions naturally. Turns sit where every train is already deleted (all carriages > 220 m from a camera at most at the edge; longest random train 92 m). Doubles the node count (Lock Haven: 1260 nodes, 32870 bytes of 46384). Main risk: at the turn a carriage's front and back points fold onto each other and its forward vector is the normal of a near-zero chord. Random trains are deleted before they get there, **except a train the player is in** (removal skips it), so a player who drives or rides a train out to a run-out end reaches the fold. Whether that makes a bad matrix (NaN) or a crash is untested (test 3). Seen otherwise only from a plane out there. |
| Hidden return loop outside the playable area | A path in the 3000 to 4096 band from the exit back to the entry | Rejected as default. Around a 6 km map the band is too narrow for a pleasant curve, and the loop may exceed 21845 m. The return leg would be visible from the map edge as a train running over the scenic ring. |
| Return loop underground or under the map | Nothing visible | No gain. Deletion is by 2-D distance, so a leg under the town keeps trains alive and audible under the player. |
| Script-created trains at one edge, deleted at the other | A script loop: `06D8` at the entry, poll the position, `07BD` past the exit; random trains off | Possible. It is more script, mission trains do not stop at stations, and a train still wraps if the script misses it. Keep in reserve for timetables. |
| Two tracks, one per direction | Random trains use only track 0 | Does not work for random trains. tracks2/4 serve mission trains only. |

**Recommendation: there-and-back on `tracks.dat`, with run-outs as long as the
coordinate limit allows (default 900 m, at least 350 m).** The six station flags go at
the turns, three per end. Real stops, when a map has them, take a flag on each leg.

The end of an open track (if we did nothing): from the code, the train continues on the
straight chord from the last node to node 0 [inference; untested]. **Test that settles
it** (test 2 in section 10): an L-shaped open track 600 m + 600 m on flat ground,
written once without closing it. Stand at the corner diagonal. If the code reading is
right, a train that passes the far end turns and runs diagonally across the field to
the start (through the ground and objects), then repeats.

## 4. Level crossings

### Mechanism

- `traincross1` (id 1373) and `traincross2` (id 1374) are in
  `data/maps/generic/dynamic2.ide`, txd `traincross`, draw distance 100. Both are in
  `object.dat`, so IPL placements become dynamic objects [stock].
- `CObject::ProcessTrainCrossingBehaviour` (0x5A0B50) [gta-reversed] runs on alternating
  16-frame windows. It finds the nearest *front* carriage
  (`FindNearestTrain(pos, true)`; ReSA 0x6F7090 tests bit 3 of byte 0x5B8). If that is
  within 120 m (2-D), the crossing is enabled.
  - `traincross2` turns its arm between 0 (down: forward horizontal along the model's
    +y) and 0.43 pi (up) at timestep / 200 rad per frame. The IPL loader starts it up.
    **It animates by itself.**
  - `traincross1`, when its state changes, calls
    `ThePaths.SetLinksBridgeLights(x +- 12, y +- 12, on)`. That sets bit 18 of every
    loaded car navi node inside that axis-aligned 24 x 24 m box. This is the bit called
    "train crossing" in `path-nodes-format.md` section 4, 0 in every stock file,
    because the game sets it at run time [gta-reversed `PathFind.cpp`, `PathFind.h`
    `m_bridgeLights`].
  - Its 2dfx coronas with flash type 8 (`FLASH_TRAINCROSSING`) blink while it is
    enabled [gta-reversed `Entity.cpp`].
- Cars: `CTrafficLights::ShouldCarStopForBridge` (0x49D420), disassembled [exe]:
  heli and plane types never stop. Both links must be valid and their areas loaded.
  The function returns true when bit 18 (byte +0x0C bit 2 of the navi record) is set on
  the car's **next** link (autopilot +0x16) and **clear on its current** link
  (+0x14). The offsets are confirmed by plugin-sdk `VALIDATE_OFFSET`. True sets the
  car's maximum speed to 0 (`SlowCarOnRailsDownForTrafficAndLights` [gta-reversed]).
  **Correction (gta-reversed):** its reimplementation requires the bit on both links and
  inverts the area check. The exe wins.
- So a car stops as soon as it is on the link *before* the marked zone. It brakes and
  stands near the start of that link [inference; untested]. A static bit 18 in our path
  files would stop cars at that spot forever [inference]. The compiler must not write
  it, and its strict checker already refuses it.
- Nothing links the crossing to a track file. A barrier lowers for any train within
  120 m, on any track, including a train running on a parallel line 100 m away
  [inference from code].

### Stock placements [stock]

56 placements: 28 `traincross1` and 28 `traincross2`, in binary stream IPLs (LS
`las2_stream0/1`, SF `sfse_stream4/5`, LV `vegasw_stream0/1/3`, `vegasn_stream0`,
`vegase_stream5/6`, country `countn2_stream8`). Correlated with the 64 stock path files
and the track files, as spike 8 did for traffic lights:

- Car path links crossing a track in plan within 3 m of height: 99 links (19 on
  tracks.dat, 80 on the tram track), in 66 sites (30 m clusters). Tram crossings never
  have barriers. 12 of the 19 tracks.dat sites have them; the other 7 (LS around
  x 2200 to 2290) do not. Some placements serve tracks4.dat (the other track of the
  double line). Four LS dock pairs stand 170 to 360 m from any track file, where the
  docks have rails but no trains.
- Every crossing has **two pairs on diagonally opposite corners**. Each pair is a
  `traincross1` with its `traincross2` 1.6 to 2.25 m behind it and 0.4 to 0.66 m to
  its right, with the same heading. The model's +y runs **along the track, toward the
  road**: its heading is 90 degrees from the track's direction in every case.
- Distances from the crossing point: median 5.4 m along the track (2.5 to 7.6), which
  is about half a stock road plus 1.4 m, and 4.8 m across from the track centre (2.9 to
  12.5). The crossing point lies 26 to 74 degrees clockwise from the model's +y
  (heading by `writers.ipl.heading_from_quaternion`).
- Height: `traincross1` sits a median 2.58 m above the mean z of the car path link
  through the crossing, and `traincross2` 1.41 m above it.
- Car path links through stock crossings are short: median 9.5 m (3.1 to 45.6). Each
  `traincross1` box holds 0 to 6 car navi nodes. Some stock crossings have only 0 or 1
  navi node inside, so by the exe rule cars there may never stop [inference; untested].

### What the engine produces

`plan_rail` lists every level crossing inside the box (`LevelCrossing`): road edges,
rail edges and ways, position, angle, `s_road`, whether it is on the train route, the
rail z there, the number of tracks side by side, and road names as data. Vehicle
crossings get four `BarrierPlacement`s after the stock pattern above, each
`traincross1` with its 24 m light box. The props stage places them. The path compiler
needs the approach geometry in section 10.

## 5. Stations and stops

- Station positions come only from the six flagged nodes of `tracks.dat` [ReSA, exe].
  `InitTrains` turns each into a distance along the track
  (`FindClosestTrackNode` over all four tracks, but indexing track 0's nodes; a stock
  quirk). The slots left empty keep the stock coordinates (1741, -1954), (1297, -1898),
  (-1945, 128), (1434, 2632), (2783, 1758), (2865, 1281) [exe 0x8D48F8]. Four of these
  lie inside our +-3000 box. A track with fewer than six flags would get phantom stops
  at whichever of our nodes is nearest to them [inference]. **So the engine always
  flags exactly six nodes.**
- Stopping (`FindMaximumSpeedToStopAtStations` [ReSA]): within 500 m before a station
  (+-40 m offset by direction) the train's speed is limited to
  `(1 - (500 - d) * 0.002) * 50`. Within 5 m it stops. It waits 10 s (Brown Streak
  20 s), the doors close, and it leaves at 18 s (28 s) and 22 s (32 s)
  [gta-reversed `ProcessControl`]. Brown Streak coaches exchange passengers.
  `FindNextStationPositionInDirection` assumes the six distances ascend [ReSA], so the
  flags must be in track order. Flags in file order satisfy that.
- The player within 60 m of a station makes generation run every 1 ms (section 2).
- **Candidate stations are not produced yet.** OpenStreetMap
  `railway=station|halt|stop|platform` are mostly nodes, and the lines fetch
  (`fetch/lines.py`) asks only for ways. A station fetch must be its own function with
  its own cache folder: changing `overpass_lines_query` would change the cache key, and
  the offline build would lose its railways. `plan_rail` already takes
  `stations=[StationPoint(...)]`, snaps a station or halt within 60 m of the route
  inside the box to a node, and flags it on both legs (at most three real stops on a
  there-and-back route). Lock Haven has no passenger service.

## 6. What can derail or break

- **Random trains never derail.** `ProcessControl` places carriages kinematically
  between nodes and clamps their speeds [gta-reversed]. Gradient and curve radius are
  only a matter of looks for them [inference].
- **Player-driven trains** leave the rails when all of these hold: speed > 1.0 (50 m/s
  by the reading above), the turn between the last two node steps has a dot product
  under 0.996 (about 5.13 degrees, 3-D), and no carriage is in a tunnel (a vertical
  line up 100 m hits something) [gta-reversed]. Stock tracks.dat has 144 nodes past
  that turn. The engine keeps every step under `turn_target_deg` = 4.5 degrees. Lock
  Haven: max 4.58 degrees, 0 nodes at risk.
- **Slopes.** There is no physical limit. The carriage's forward vector is the 3-D
  chord between its front and back points, so a steep track tilts the train
  [gta-reversed]. Stock reaches 25% (14% at the 95th percentile). We clamp to 4%,
  which is realistic and far inside stock.
- **Curves.** Each carriage is a straight chord, so it cuts the inside of a curve by
  about L^2 / (8 R). A 20.9 m coach on R = 80 m sits 0.68 m inside [inference]. We
  smooth below 80 m (stock 5th percentile 81 m) and report what stays tighter.
- **Map edge.** A train needs no collision under it. Nodes need only fit in int16 / 8
  (+-4096). Past +-3000 the run-outs are outside the world sectors. The reversed
  `MarkSurroundingEntitiesForCollisionWithTrain` clamps its sector range [gta-reversed],
  but whether a vehicle beyond +-3000 behaves is **untested**. Trains there are deleted
  anyway once the camera is 220 m away. Track nodes do **not** need to stay in the
  +-3000 box. Random trains spawn only within 70 + 220 m of the camera.
- **Bridges and tunnels.** These are geometry only: node z on the deck, or through the
  tunnel. A tunnel only changes the derail rule and the spawn rule
  (`CCullZones` tunnel attributes; our map has no cull zones).
- **Train z.** The carriage's centre z is the interpolated node z plus the handling
  suspension lower limit minus the collision box's min z [gta-reversed]. So node z is
  the height the wheels run on. The engine puts nodes at ballast top + 0.2 m, with the
  ballast top at ground + 0.3 m. **Untested:** whether wheels then sit on the drawn
  rails.
- **Lighting.** Carriages take brightness from per-node lighting values
  (`GetLightingFromCollision`). Where these come from was not traced, so a train may
  look too dark or too bright [untested].

## 7. Track geometry assets [stock, catalogue]

- Stock track models are all exterior map pieces, and the slim base archive drops
  them (`baseimg.py` drops DFFs of exterior-only models): `coe_traintrax_*` (country,
  txd `ce_traintrack1/2`), `cuntwrail01..12` (`railwaycuntw`), `traintrax0*_SFS`
  (`traingen_sfse`), `laerailtrack1..4` (`railtracklae`), `track01/02_SFN`, plus LODs.
  They are one-off pieces shaped to the stock lines, so they are no use to us anyway.
- **Their TXDs stay in the slim archive.** It keeps every .txd. Texture names:
  `ws_traintrax1` (256, rails on sleepers; in ce_traintrack1/2, railwaycuntw,
  traingen_sfse, railtracklae), `ws_traingravel` (256, ballast), `sw_traingravelB1`
  (128), `RAIL_stones256` (128), `grasstype10_rail` (128), `ws_traingravelblend` (256),
  `trainground2` (256), `des_rails1` (256).
- Kept and usable: `traincross1`/`traincross2` (generic, txd `traincross`: `rednwhite`,
  `railxing`, `trainwarninglight`, `Alumox64`) and `tramstop_SF`. The train vehicles
  `freight`, `freiflat`, `freibox`, `streak`, `streakc` and `tram` are vehicles in
  gta3.img and also kept.
- **Recommendation: generate the track bed mesh** from `BedLine`s (centre line at
  ballast top, width 4.6 m on running lines and 4.0 m on sidings and yards). Texture it
  with `ws_traingravel` on the shoulders and `ws_traintrax1` on a 2.6 m strip along the
  centre. Copy the textures at build time from the user's install into the map's own
  TXD, the way the texture work does (rule 1: built locally, never committed). Whether
  `ws_traintrax1`'s rails line up with the 1.435 m gauge at some UV scale is untested.

## 8. Engine pieces

### `saearth.writers.tracks`

    TrackNode(x, y, z, flag=0, text=None)          # text: the line as read
    TrackFile(nodes, processed=False, newline="\r\n", count_text=None)
    node(x, y, z, flag=0) -> TrackNode             # quantised as the game does
    read_tracks(data: bytes | str) -> TrackFile
    track_text(track) -> str
    check_track(track, *, track_id=0, stock_ok=False) -> list[str]
    write_tracks(path, track, *, track_id=0)       # raises TrackError(problems)
    loop_length(nodes) -> float                    # 2-D, closing step included
    placeholder_loop(corner=(4000, 4000), z=0) -> TrackFile
    FILE_NAMES = ("tracks.dat", "tracks3.dat", "tracks2.dat", "tracks4.dat")  # ids 0..3
    MOD_DIR = Path("data/paths")

`check_track` covers: at least 3 nodes, size <= 46384 bytes, coordinates in
-4096..4095.875, loop < 21845 m, strictly increasing stored distance, plan steps
>= 0.5 m, and at most 6 flags on track 0.

### `saearth.generate.rail`

    rail_ways_from_raw(ways, nodes, frame) -> tuple[RailWay, ...]
    rail_edits(ways, edits: Iterable[Edit]) -> (dict[way id, props], orphans)
                                   # the override log's "railways" layer
    classify(way) -> RailClass  # main, branch, line, siding, yard, spur, crossover, tram, inactive
    build_rail_graph(ways, edits=None) -> RailGraph
    build_lines(graph, options) -> tuple[Line, ...]
    detect_breaks(graph, options) -> list[Finding]
    plan_rail(ways, ground, *, roads=None, stations=(), deck_heights=None,
              edits=None, options=RailOptions()) -> RailPlan

`RailPlan` holds:

- `graph`
- `lines` (sorted by length in the core)
- `route: TrainRoute`: mode, track nodes, dense centre line at rail top, lengths,
  entry and exit points, run-outs, stations
- `track_files` for all four names
- `crossings: LevelCrossing[]`, each with its `BarrierPlacement`s
- `separated` (road, rail, which is above)
- `beds: BedLine[]`: centre line at ballast top, width, class, on route
- `findings` (the analysis pattern: stable IDs, fixes as override-log edits on layer
  `railways`). Kinds:
  - `rail_line_without_trains`: info; fix "run the trains on this line".
  - `rail_turn_in_view`: medium; a run-out shorter than 350 m; fix "take this line off
    the route".
  - `rail_line_gap`: medium; a running line ends within 10 m of another without a
    junction, so it cannot be made continuous.
  - `rail_line_dead_end`: low.
  - `rail_tight_curve`: low; under 80 m after smoothing.
  - `rail_derail_risk`: low; turns over 5.1 degrees outside tunnels.
  - `rail_grade_clamped`: info.
  - `rail_track_file_invalid`: high.
- `stats`

How the stage works:

1. **Classes.** Ways are classed from `railway`, `service` and `usage`. Abandoned and
   disused ways are dropped.
2. **Graph.** Ways are split at shared OSM nodes.
3. **Lines.** Continuous lines are joined through junctions. At each vertex, the edges
   that turn least (within 35 degrees, with a class-change penalty) are paired.
4. **Route.** The route is the line with the most length inside the box.
   `edits[way] = {"role": "none" | "main"}` overrides it. The other lines get a
   `rail_line_without_trains` finding.
5. **Geometry.** Densify at 2 m. Trim or extend each end to `run_out_m` past the box
   edge along the mapped line, or straight on past the data, capped at +-4090.
6. **Smoothing.** Taubin passes round the mapped polygon's corners. Plain Laplacian
   passes where the radius at +-10 m is under 80 m. No point moves more than 4 m.
7. **Heights.** Ground heights are sampled. Bridges and tunnels run straight between
   the ground at their ends, or `deck_heights[way]`. A 60 m moving average follows,
   then a two-way grade clamp at 4% (20 m window).
8. **Nodes.** Nodes are placed at most 15 m apart. The spacing also follows
   `4.5 deg * local radius`, and no step turns more than 4.5 degrees from the one
   before. If the file would exceed the buffer, the spacing grows.
9. **Track.** The nodes are written there-and-back, or as a loop for a closed line.
   Exactly six flags.
10. **Crossings.** Crossings come from `crossings.find_crossings`. A road or rail on a
    bridge, in a tunnel or on another layer counts as separated. Hits within 3 m, or on
    one road edge within 15 m, form one site.
11. **Beds.** One bed for the route at its smoothed geometry, and one per other edge on
    the mapped line with ground z.

Everything runs in ID order with full tie-breaks. A test compiles with the input
reversed and compares the bytes.

Not done: station fetch, the run-outs' crossings with roads outside the box (none
matter), and multiple routes (the game has one).

## 9. Lock Haven

From cached data (`python tools/dev.py py tools/spikes/railplan.py --out local/spikes/rail`).
Heights are the Copernicus elevation model sampled out to +-4100 m, not the graded
ground. The road graph went through clean-up, widening, the bridge rule and grade
separation, as in `realterrain.py`.

- **Ways and edges.** 50 railway ways: 4 main, 5 branch, 2 untagged line, 5 siding,
  11 yard, 16 spur, 1 crossover, 6 abandoned. 44 ways are active, split into 85 edges.
- **Total track.** 43965 m mapped (main 11780, branch 15824, yard 6518, spur 7084,
  siding 2567, line 136, crossover 56). Inside the core: 29015 m (main 8773, branch
  4434, yard 6518, spur 6532, siding 2567).
- **Continuous lines.** Four touch the core:
  - The **Buffalo Line** (Norfolk Southern, `usage=main`): 9309 m mapped, **6993 m in
    the core**. This is the route.
  - The **Nittany Main** branch to the south-west (`usage=branch`): 15914 m, 4525 m in
    the core.
  - The second main track of the double-track section east of Hanna Street: 2471 m,
    1779 m in the core.
  - A 45 m untagged piece.
- **Where the main line crosses the edge.** It **enters at the east edge at
  (3000, -615)** and **leaves at the north edge at (-2071, 2999)**, through town
  along the river side north of downtown.
- **Route.** There-and-back, 8793 m one way including two run-outs of 900 m (east to
  (3898, -568), north-west to (-2426, 3807)). Loop 17585 m (limit 21845). 631 nodes
  one way, **1260 in the file**, 32870 bytes (limit 46384). Spacing median 14.0 m
  (8.0 to 14.0). Max turn per node 4.58 degrees, 0 nodes at risk of derailing. Six
  station flags: nodes 0, 1 and 1259 at the east end, 629 to 631 at the north-west
  end.
- **Curves.** The tightest radius on the mapped line (+-10 m chords) is 110.6 m before
  smoothing and 120.2 m after. That is above the 80 m limit, so nothing was forced.
  The largest move from the mapped line is 0.05 m.
- **Gradient.** The steepest stretch on the elevation model is 25.4% over 20 m, at
  (-1526, 1662) on the river side west of town, where the model does not follow the
  embankment. After clamping it is 4.0%; 1550 m of the 8793 m changed by more than
  5 cm. In the core, the ballast top lies -4.41 to +3.17 m off the elevation model
  (+0.3 m bed), and more than 1 m off over 758 m. The grading must carry those cuts
  and fills.
- **Level crossings: 30** in the core (19 vehicle, 11 footway). **9 vehicle crossings
  are on the route**. Road names (data):

  | Road | Class |
  |---|---|
  | West Water Street | primary |
  | Bellefonte Avenue | primary |
  | North Liberty Street | tertiary |
  | North Hanna Street / South Hanna Street | tertiary; 2 tracks |
  | North 4th Street | residential |
  | West Bald Eagle Street | residential |
  | North Vesper Street / Vesper Street | residential |
  | North Grove Street | residential |
  | South Henderson Street | residential |

  The 10 vehicle crossings off the route are on the branch and spurs: East Walnut
  Street, Draketown Road North (twice), West Brown Street, Fleming Avenue, four
  service roads and a track.
- **Grade-separated crossings: 10.**
- **Bridges** (rail ways tagged `bridge`): 3, none on the route. They are
  `142057223` and `274203133` on the branch, and `1317610200` (covered) on a spur. No
  rail tunnels.
- **Yards and sidings.** 11 yard ways (6518 m, the Norfolk Southern yard east of Hanna
  Street), 5 sidings (2567 m) and 16 spurs (7084 m), all drawn as beds without trains.
  83 beds in all.
- **Findings: 5.**
  - `rail_grade_clamped` (info).
  - Two `rail_line_without_trains` (info): the branch and the second main track. Their
    fixes are "run the trains on this line instead" (`railways` layer,
    `role: main`).
  - Two `rail_line_dead_end` (low): an isolated, untagged 45 m piece at (1568, -1317).
  - No gaps. The Buffalo Line is continuous through the map (3 ways, 2 junctions).

## 10. Integration note (for the build script) and in-game tests

### What the build script calls

After the road graph is final (after `plan_grade_separations`) and the roads are
graded:

    from saearth.generate import rail
    from saearth.writers.tracks import FILE_NAMES, MOD_DIR, write_tracks

    ways = rail.rail_ways_from_raw(
        ((w.feature_id, w.node_refs, w.tag_map()) for w in raw_lines.ways),
        raw_lines.nodes, frame)
    edits, rail_orphans = rail.rail_edits(ways, map_edits)   # layer "railways"
    plan = rail.plan_rail(
        ways, ground,                  # ground(x, y) in GAME z (datum subtracted):
                                       # graded grid in the core, elevation model
                                       # outside (run-outs reach +-4090 m)
        roads=road_graph,
        edits=edits,
        options=rail.RailOptions(play_half_m=coords.CORE_HALF_M))
    for name, tf in plan.track_files.items():
        write_tracks(mod / MOD_DIR / name, tf, track_id=FILE_NAMES.index(name))
    findings += plan.findings

`raw_lines` is the `fetch_lines` result `needslook.beneath_lines` already loads.
`rail_orphans` go to the findings like the road edit orphans
(`analysis.detect_edit_orphans`). The `ground` function must return game z, the same
heights the terrain tiles use. In the Lock Haven builds the datum is 134.0 m.
`railplan.py` reports raw elevation (rails near 170 m).

### Files in the mod folder

`<map>/data/paths/tracks.dat`, `tracks2.dat`, `tracks3.dat`, `tracks4.dat`: always all
four. ModLoader overrides them by name [docs]. Whether it finds them under `data/paths`
or anywhere in the folder is part of test 1. Nothing goes into gta.dat. The
`traincross` placements go into the map's IPL with the stock ids 1373 and 1374, which
stay defined (generic `dynamic2.ide`). The game must be restarted to pick up changed
track files.

### Stages that consume the plan

- **Grading:** grade the terrain to `plan.beds` (ballast-top centre lines and widths)
  like roads. Pin the road profile to `crossing.rail_z - 0.2` (the ballast top; the
  road surface meets the rail top) at level crossings on the route. Then roads and
  rails meet flush.
- **Meshes:** the track bed strips from `plan.beds`, textures as in section 7.
- **Path compiler:** for each vehicle `LevelCrossing` on the route, split the road edge
  at `s_road`. On each approach, end the link before the marked zone just outside the
  `traincross1` box, then a link whose navi lies inside it. Do **not** set navi bit
  18. Suggested layout per approach, from the crossing point: nodes at 20 m and 17 m,
  then the crossing. The 17 to 0 m link's navi (8.5 m) is in the box, the 20 to 17 m
  link's navi (18.5 m) is not, so cars stop near 20 m. Check that no other road's navi
  node falls in a `light_box`, because cars there would stop for trains too.
- **Props:** place `crossing.barriers` for vehicle crossings on the route. Use the
  heading as given and z = road surface + `z_above_road_m`. Barriers on lines without
  trains would never move: leave them out or ask the owner.
- **Script:** nothing (section 2).

### In-game tests, smallest first

Each one runs with the unattended, muted harness. A plugin hook that logs trains would
make every test readable from the log without pictures: per frame window, every
`CTrain` with model, front flag, track id, node index, rail distance, speed and
position. That plugin work is outside this task.

Files for tests 1 and 2 are generated by
`python tools/dev.py py tools/spikes/railplan.py --test-files local/spikes/rail/tests --datum 134`.
This writes `loop/` and `open/`, each with all four track files, to copy into the
map's `data/paths`. Nodes follow the elevation model + 0.5 m minus the datum. The
script picks the flattest spot for each shape on a 100 m grid.

1. **Straight closed loop, flat ground** (`tests/loop`). A stadium loop with two 800 m
   straights 60 m apart, joined by semicircles of R = 30 m (the tight ends are fine for
   random trains), 170 nodes. The south straight runs from (2000, -230) to
   (2800, -230), the north one at y = -170, z 34.5. That is the airfield, where the
   ground varies by 0.88 m. Six flags on the south straight. The three other files are
   placeholders. Teleport onto the straight and wait 3 minutes. Expect a random
   train to appear 170 to 220 m away within a minute or so (each 950 ms tick draws one
   of the loop's nodes at random and succeeds if it is within 70 m of the camera:
   about 10 of 130 here). Then watch:
   - its type, which rotates through the eight sets;
   - wheel height against the ground;
   - its speed;
   - a stop at the flags (10 or 20 s);
   - deletion when the camera moves 220 m away;
   - no crash.

   This also settles where ModLoader looks for the files, whether anything switches
   random trains off in our story-free game, and the speed units.
2. **The open end** (`tests/open`). An open L, 101 nodes: (2300, -800) east to
   (2900, -800), then north to (2900, -200), z about 34.5, ground range 4.7 m. It
   crosses the yard area. Six flags on the first leg. Stand near (2700, -400), inside
   the L. Expect a train that passes (2900, -200) to run the straight chord back to
   (2300, -800).
3. **There-and-back, the Lock Haven route** (`local/spikes/rail/tracks.dat`). Run it
   with the map. Take shots from:
   - the line in town (a train passes in both directions over several runs);
   - each map edge where the line leaves: the train must be gone before it turns;
   - a helicopter beyond the edge, to see the turn and the hidden station stops.

   Also check the half-speed zone is not hit, and how the 4% grade looks against the
   (not yet graded) ground. Last, **drive (or ride) a train out through a run-out
   turn**. Removal spares the player's train, so this is the one way to reach the
   fold. Watch for a broken train matrix or a crash. The crash address goes to
   `saearth-runtime.log`.
4. **Level crossing with barriers.** Bellefonte Avenue at (-3, -222), the primary road
   on the route. Place the two pairs from the plan, with the road split as described.
   Expect:
   - the arms lower and the lights flash when the engine is within 120 m;
   - cars stop at the approach node;
   - cars resume after the train has gone.

   Then the same crossing without barriers: cars should drive into the train's path.
5. **Player-driven derail.** Drive a train flat out through the tightest curve of the
   route. It should stay on; turns stay under 4.6 degrees.
6. Only if needed: script trains (`06D8` at an edge, `07BD` at the other) for
   timetables or a second line.

## 11. Open questions for the owner

These are not decided here:

- Random train types cannot be chosen without a plugin. A plugin could rewrite the set
  table at 0x8D44F8 to make Lock Haven's trains freight only. Five of eight sets are
  Brown Streak passenger trains.
- The second main track, the branch and the yards: drawn, but without trains. Mission
  trains or a plugin could run them.
- Real speeds: random trains run at 15 to 44 units (possibly m/s). Through-town freight
  is much slower. A plugin could clamp it.
- Barriers on spurs that never see a train.
