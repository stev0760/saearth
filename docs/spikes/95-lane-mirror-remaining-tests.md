# Spike 95: the lane mirror's remaining tests (BL-9b)

Owner, 2026-12-04, with the tests of `docs/PLAN.md` BL-9b still open: "let's get to work
on the lane fix". The five tests left after spike 93: the jam at Graaff-Reinet's t1
junction, a direct count of turns by lane, why lane 0 strays more with the mirror on, a
car pulling over for a siren, and a street race.

Everything below was run in game by the assistant, muted and unattended, in the test
copy (`local/spikes/smoke/work-copy`) on the Graaff-Reinet build of spike 93 rebuilt at
generator 30 (`local/spikes/bl9b/library-gr`, `driving_side` left, `lane_mirror` true),
unless a line says it was read. "Mirror off" is the same files with `mirror_lanes=0` in
the settings file beside the exe. Game state 9 and no fault in every run. Cork and Lock
Haven were not run again. Shot lists, run texts and scripts: `local/spikes/bl9b/`;
logs and pictures: `local/shots/bl9b-gr2-*`, `bl9b-gr3-*`, `bl9b-gr-racer*`,
`bl9b-gr-rabie`.

## What changed in the plugin

- **Cars make way for a siren to the left** (new, part of the mirror; below).
- **Counts in test mode, reading only** (`saearth_lanes::Watch`): each turn a cruising
  traffic car is given at a junction, by the lanes of its road, its lane, the exits open
  and the exit taken; each swerve for a siren with the side it began on and how far the
  car moved sideways. The command `lanes <name>` prints them.
- **The `cars` log** also gives each car's temporary action, mission, status and
  whether it has a driver.
- **Test commands:** `siren <0|1>`, `traffic <multiplier>`, and `racer`, which sends a
  car with a driver along the roads with the player riding along (`plugin/README.md`).

## 1. The jam at t1: fast trunk traffic at a level junction, not the lanes

At t1 (391, 228) a two-way trunk road joins one carriageway of a divided trunk road
(one-way, two lanes). Spike 93 saw cars standing there with the mirror on, each time on
the first look point of a new game.

- **Not the start of the game.** With t1 visited third and fifth (`gr2.shots.txt`),
  mirror on: cars standing within 25 m in 136 of 157 and 96 of 129 sightings; of the
  cars near the junction at the start of each visit 4 of 10 and 6 of 9 moved on, 3 and 1
  never moved. Mirror off: 70 of 110 and 24 of 66 standing; 8 of 9 and 7 of 7 moved on.
- **What the standing cars were doing** (`gr3.shots.txt`, three visits, the new `cars`
  fields; `tracks.py`): no temporary action, mission cruise, a driver in each: ordinary
  traffic held up by what stood ahead of it. What stood ahead: vehicles with no
  driver lying in the lanes (a motorbike at the mouth of the side road on the first
  visit, a police motorbike on the third; 20 and 24 driverless sightings within 30 m),
  and the action "head-on collision" on 54 sightings over the three visits. Cars came
  along the carriageway at up to 130 km/h.
- **Why so fast** (read from the build): both roads are mapped as trunk roads with a
  limit of 88 km/h, so their path nodes carry the game's highway bit, which the game
  reads as 2.3 times the cruise speed (`build/terrain.highway_bit`, PT-2). The stock
  files set that bit on freeways only, which have no level junctions.
- **The test:** the same build with the mirror on and the highway bit taken off the
  vehicle path nodes within 300 m of t1, in the test copy's installed path files only
  (`highway_bit.py`; the files were put back afterwards and compared equal to the
  build's). Same shot list:

| | mirror on, as built | mirror on, no highway bit near t1 |
|---|---|---|
| standing within 25 m of t1, three visits | 126 of 184, 130 of 164, 117 of 162 | 3 of 103, 39 of 113, 17 of 124 |
| "head-on collision" sightings | 54 | 4 |
| driverless sightings within 30 m | 44 | 3 |
| fastest car | 130 km/h | 60 km/h |
| near at the start, moved on | 20 of 24 | 17 of 18 |

  `bl9b-gr3-on-slow/a2_mid.png`: the junction clear, a truck turning into the side
  road's left-hand lane.
- **Why the mirror showed it:** on the left, the turn from this carriageway into the
  side road and the turn out of it are both tight turns round the inside corner, as
  they are for real traffic there; with the mirror off the same cars swing wide across
  the junction, which leaves more room at speed (and still left 70 of 110 standing on
  one visit). A right-hand map has the same tight turn wherever a side road joins a
  fast trunk road on the right; not run.
- **How common** (`highway_junctions.py`, the builds' path files): junction nodes with
  the highway bit that an ordinary road joins: Graaff-Reinet 27, Cork 38, Lock Haven 9.
- **Not fixed.** It is a rule for every map and both driving sides, and the owner's
  call (PLAN, "Decisions waiting"): for example no highway bit within some distance of
  a junction where a road without it joins.

A right-hand build of Graaff-Reinet (`library-gr-rh`) was made as a control and not
used: the carriageway keeps its mapped one-way direction, so on the right it has the
same wide turns as "mirror off".

## 2. Turns by lane: counted, mirrored

The stock rule (read, spike 93): on a road with two or more lanes one way, lane 0
prefers the turn code 4 and the kerb lane the code 2; the mirror swaps the codes. The
count over the six look points (`lanes_looks`), on roads with two lanes one way, by
what the junction offered besides straight on; code 4 was a left turn on the map in
159 of 159 turns and code 2 a right turn in 172 of 172:

| | mirror on | mirror off |
|---|---|---|
| lane 0, a left turn open | left 16 of 36 (44%) | left 31 of 41 (76%) |
| lane 0, a right turn open | right 30 of 46 (65%) | right 12 of 39 (31%) |
| lane 1, a left turn open | left 16 of 21 (76%) | left 11 of 29 (38%) |
| lane 1, a right turn open | right 16 of 33 (48%) | right 18 of 28 (64%) |
| lane 0, both open | right 11 of 11 | left 5 of 5 |

With the mirror on, lane 0 is the right-hand lane and lane 1 the left-hand one (spike
93). So on the road the rule is the same either way, as it should be: the left-hand
lane takes the left turn about three times in four, the right-hand lane the right turn
about two times in three, and a turn from the other lane happens in both (the rule is
a preference, as read).

## 3. Lane 0 "off its side": a label, and the turn from the left-hand lane

Spike 93: lane-0 sightings on one-way two-lane roads were off lane 0's side in 19% with
the mirror on, 7% off.

- The `cars` log gives the lane of the link the car's autopilot is on, and the game
  hands a car to its next link half a link before the node
  (`CCarCtrl::PickNextNodeRandomly` copies the next lane into the current one there;
  read). A car about to turn into a road with one lane each way is logged "lane 0"
  while it is still in its old lane.
- From the logs of spike 93 and this spike (`lane0_ends.py`, mirror on, three runs):
  38 of 60 lane-0 sightings off their side are in the last 20 m before the end of the
  road (63%), against 76 of 241 of those on their side (32%).
- So they are mostly cars leaving a two-lane one-way road from its left-hand lane to
  turn left, which is the rule of section 2. On this map the roads off those
  carriageways leave to the left, so with the mirror on that lane is lane 1 and its cars
  get relabeled; with the mirror off the left-hand lane is lane 0 already. Not a read
  the mirror missed.

## 4. Sirens: the stock rule sends cars right; the mirror now sends them left

- **Read** (`CCarAI::MakeWayForCarWithSiren`, 0x41D660, and the handling of temporary
  actions in `CCarCtrl::SteerAICarWithPhysics`): of the cars ahead of the player's
  siren, a car to the right of the siren car's line going the same way gets action 20,
  and a car to its left only waits; oncoming cars the other way round. Action 20
  steers -0.25, the sign of the "turn right" action, for 1.25 s, straightens, then
  waits 4 s; action 21 is its mirror image and the stock code never lets it through (a
  compare at 0x41D9A3 turns every 21 into a wait). gta-reversed names the two actions
  the other way round. On a left-hand map the stock rule would swerve cars toward the
  oncoming lane.
- **Built:** with the mirror on, the plugin changes the operand of that compare, so
  every 20 becomes a wait and 21 goes through: cars to the left of the siren car swerve
  left and stop. Checked and applied with the other reads, all or nothing.
- **Seen:** the player in a police car (model 596), siren on, pushed at 13 m/s along
  the center line of three straight two-way streets (290, 603 and 291 m). Swerves that
  ended, all three drives:

| | mirror on | mirror off |
|---|---|---|
| action 20 (steers right) | 0 | 101 |
| action 21 (steers left) | 99 | 0 |
| moved more than 0.5 m to the left / right of its heading | 30 / 3 | 0 / 34 |
| mean sideways move | 0.81 m left | 0.97 m right |

  The rest moved less than 0.5 m: cars already slow, and cars the siren car itself
  held or pushed (the test drives it straight through whatever stops in its way, so
  the same car is counted again each time the action is set anew). The three moves to
  the right with the mirror on are of that kind (not looked at one by one).
- Not seen: a person driving with the siren on.

## 5. A computer-driven car: the plain kind keeps left, the racing kind arrives

Generated races have no computer-driven cars (they are timed checkpoint runs), so the
test is a car with a driver sent between two points 653 m apart, the player riding
along, with the game's traffic switched off (`gr-racer2.shots.txt`): the plain kind
(script 00A7, cruise speed 12) and the racing kind (script 0704, cruise speed 22).

| | mirror on | mirror off |
|---|---|---|
| plain, forward | arrived in 70 s; left of the line in 124 of 125 logs, median 2.7 m | arrived in 71 s; right in 124 of 125, median 2.7 m |
| racing, forward | arrived in 40 s | arrived in 41 s |
| racing, back | arrived in 41 s | arrived in 51 s |
| plain, back | never left its start | never left its start |

- The plain kind (`CCarCtrl::PickNextNodeToFollowPath`, mirrored reads) keeps left as
  exactly as it keeps right without the mirror. The racing kind uses the whole road
  either way and arrives as fast or faster. "Plain, back" stood at its start in both
  runs, so that is the start point, not the mirror (not looked into).
- **A first try with traffic on and higher speeds told little** (`gr-racer.shots.txt`:
  cruise 20 and 30): none of four cars arrived with the mirror on, and one of four was
  still under way and three stood still with it off. One thing it showed: turning
  right into a one-lane one-way street at about 35 km/h, the car swung 4 m past the
  street's line and stopped against a building that stands at the street's edge
  (`bl9b-gr-rabie/rabie_top.png`); with the mirror off the same turn is the tight one
  and the car got through on its second try. Traffic took that turn at 38 km/h on the
  line in the same picture run. On the left a right turn is the wide one.
- Not tested: a race with several computer-driven cars, road blocks, a long drive by a
  person.

## Answer

Four of the five tests find nothing wrong with the mirror: the turn rule is mirrored
(counted), lane 0's "strays" are a label on cars about to turn left from the left-hand
lane, sirens now clear to the left, and a computer-driven car keeps left and arrives.
The fifth, the jam at t1, is real on left-hand maps but is not the lane code: fast
trunk-road traffic at a level junction, which the left-hand tight turn makes worse.
It needs a rule for every map (the owner's call) before or with the mirror becoming
the left-hand route.

## After the owner's two calls: generator 31 (2026-12-04, later)

The owner on the two open calls: the highway speed rule, "Agreed. I suspected some speed
grading issues on certain generated maps separate from the left hand drive work.
Especially in Cork"; the mirror as the left-hand route, "Yes. We got it working. And
this is cleaner than the old way."

**Built** (commits 172f87e, f4066df):

- **Left is the mirror.** `driving_side` left alone keeps the paths two-way and writes
  `[traffic] mirror_lanes=1`. The path-file route of spike 82 (`left_hand_traffic`), its
  too-dense refusal and the recipe key `lane_mirror` are gone; a recipe that still has
  the key builds the same.
- **No highway speed at level junctions** (`pathnodes.CompileOptions.highway_clear_m`,
  150 m in a build): the highway bit comes off the path nodes within 150 m, along the
  road, of a level junction on a road that has it. A level junction is a node where
  three or more roads meet and either one of them has no highway bit or a car can turn
  more than 45 degrees there. That second half is what t1 needed: all three of its
  roads are fast trunk roads. A slip road that leaves or joins at a flatter angle is
  not a level junction, and the reach stops at the next junction, so the road a slip
  road leaves keeps its speed; a fork whose every neighbour was slowed is slowed too.
  Off in a plain compile, so the stock files round-trip as before.

**Rebuilt in full from a frozen copy of f4066df and seen in game** (the plugin of this
spike; game state 9 and no fault in each run):

| | highway rule, from the build log | seen |
|---|---|---|
| Graaff-Reinet (left) | 30 level junctions, the bit off 109 path nodes (148 had it, 39 keep it); busiest path file 612 navi nodes | t1, three visits (`bl9b-gr3-g31`): standing within 25 m 11 of 114, 7 of 107, 15 of 119 (as built before: 126 of 184, 130 of 164, 117 of 162); fastest car 58 km/h; 19 of 19 cars near at the start moved on. The full list (`bl9b-gr2-g31`): 207 of 211 mid-street sightings on the left, 2 of 929 more than 6 m from a road line; every siren swerve steers left |
| Lock Haven (left) | 9 level junctions, the bit off 35 path nodes (432 had it); busiest file 381 | spike 93's list, twice (`bl9b-lh-g31`, `-g31b`): 385 of 385 and 368 of 369 mid-street sightings on the left; cars near a junction at the start that moved on 20 of 56 and 27 of 52 (spike 93: 34 of 58 with the mirror, 23 of 51 without). The first of the two runs took 45 minutes of wall clock for a 7 minute list while three builds ran beside it |

- The turn count on the rebuilt Graaff-Reinet: the left-hand lane (lane 1) took the
  left turn in 20 of 24 choices and the right turn in 6 of 17; the right-hand lane
  (lane 0) the right turn in 22 of 39 and the left in 31 of 56. The preferred lane
  holds as before; the other lane's turns are as common as going straight on, more
  than in the first count (the junction at t1, now flowing, offers only a left turn).
  Not looked into further: the stock rule lets either lane take a turn when its
  preferred exit does not fit.
- **Cork (left), 2026-12-05:** rebuilt in full from the same frozen copy (about two
  hours): 39 level junctions, the bit off 190 path nodes; busiest path file 673 navi
  nodes; `[traffic] mirror_lanes=1` from `driving_side` left alone. Spike 93's list
  (`bl9b-cork-g31`; game state 9, no fault): 316 of 322 mid-street sightings on the
  left, 5 within 1 m of the line and 1 on the right; 30 of 30 on roads mapped with two
  or more lanes each way; 4 of 706 sightings more than 6 m from a road line. Cars near
  a junction at the start that moved on: 12 of 24 (spike 93: 11 of 19). Cars standing
  within 25 m of a look point: 647 of 1,128 sightings (spike 93: 750 of 1,251). The
  fastest car logged 78 km/h (spike 93's run: 109).
