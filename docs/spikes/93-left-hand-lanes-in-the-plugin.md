# Spike 93: left-hand traffic by mirroring the lanes in the plugin (BL-9b prototype)

Owner, 2026-12-03, after the lane census (`docs/research/left-hand-traffic.md`): "Yes.
Build the prototype". Question: can the plugin make the game's own traffic keep left of
ordinary two-way path lines, so a left-hand map needs no doubled paths (spike 82) and
no longer runs out of navi nodes?

## What was built (commit 629eb0d)

- **Engine:** a recipe setting `lane_mirror` (true or false; not an app switch, the app
  does not show it). With `driving_side` left and `lane_mirror` true the paths stage
  skips the split of spike 82 and writes the same two-way paths as a right-hand map,
  and `saearth-map.ini` gets `[traffic] mirror_lanes=1`. Everything else a left-hand
  map does (divided roads, signs, street furniture, kerbside parking, bridge lamps on
  the left) is unchanged. The option is left out of a build's stored options while it
  is off, so maps built before it do not read as out of date.
- **Plugin** (`plugin/src/lanes.cpp`): with `mirror_lanes=1` it points the 26
  car-control reads of the lane width (0x858C50) and the 6 reads of the BMX nudge
  (0x859010) at negated copies, and the one call of `FindPathDirection` (0x42E0C9) at
  a wrapper that swaps the turn codes 2 and 4. All 33 places are checked first
  (instruction form and the stock address in the operand); if any differs nothing is
  changed and the log says which. It checks again at game init, after every other ASI
  has loaded. The test command `lanes <name>` logs the state and the turn choices
  seen.
- **Read before writing it:** every one of the 26 reads only builds a point beside the
  path line (a spawn point, a steering target, the ends of the curve between links) or
  picks the road edge nearer the next link by distance (racing line, heading clip), so
  the negated width gives the mirror image of the stock behavior; none uses the two
  edges as an ordered low and high pair (read in the decompiled code, local only).

## Lock Haven, seen in game (2026-12-03)

- **Build:** Lock Haven from the night-1202 test library copied to
  `local/spikes/bl9b/library` (never the owner's), recipe settings `driving_side` left
  and `lane_mirror` true, built through the engine from a frozen copy of 629eb0d. The
  paths are two-way: 5,384 vehicle nodes, busiest file 381 navi nodes (spike 82's split:
  974 of 1,024).
- **Runs:** installed in my test copy (`local/spikes/smoke/work-copy`), muted
  unattended runs over spike 82's six junctions (15 logs 2 s apart) and three
  residential streets (10 logs), camera 22 m above the street
  (`local/spikes/bl9b/lh.shots.txt`). Two runs of the same build, with only
  `mirror_lanes` changed in the settings file beside the exe: on (`bl9b-lh-on`) and
  off (`bl9b-lh-off`).
- **Log:** with the mirror on, `lanes: mirrored ... (26 lane-width reads -> -5.400,
  6 BMX reads -> -1.458, turn codes 2 and 4 swapped at 0x42E0C9)` at start-up and
  `still mirrored at game init` (SilentPatch and the other ASIs of the test copy
  loaded); game state 9, no fault, in both runs. The turn wrapper answered 1,129 turn
  choices in the run and swapped 433 of them.
- **Measured** (`local/spikes/bl9b/analyse.py`, spike 82's Cork script with Lock
  Haven's frame; each moving car's distance from the nearest road line, negative to
  the left of its travel). Spike 82's runs, from older builds of the map (generator
  21), measured again with the same script for comparison:

| | mirror on | mirror off (same files) | spike 82 split v3 (`lht-v3`) | spike 82 right-hand (`rht-b`) |
|---|---|---|---|---|
| two-way mid-street, left of travel | 365 of 366, median 2.69 m left | 0 of 426, median 2.68 m right | 236 of 236, 2.70 m left | 1 of 177, 2.67 m right |
| near a pass-through node, left | 355 of 361 | 2 of 348 | 330 of 338 | 5 of 367 |
| near a junction, left / within 1 m of the line | 97 / 3 of 101 | 0 / 1 of 82 | 67 / 11 of 80 | 1 / 0 of 83 |
| cars near a junction at the start that moved on in 28 s | 34 of 58 | 23 of 51 | 27 of 54 | 32 of 56 |
| cars that never moved | 3 | 2 | 1 | 2 |
| sightings more than 6 m from a road line | 8 of 931 (0.9%) | 5 of 959 (0.5%) | 2 of 730 (0.3%) | 19 of 736 (2.6%) |

- The mirror moves the traffic across the line and nothing else: the same paths give
  2.68 m right with it off and 2.69 m left with it on. Near junctions the cars keep
  their lane better than with the split (3 of 101 within 1 m of the line, against 11
  of 80), since nothing ramps toward a shared node.
- **Off the road:** with the mirror on, 8 sightings 6.0 to 7.5 m from a line: 3 of one
  police motorbike lying at a kerb at j3 (seen in `j3_end.png`), 3 at j5, one each at
  j1 and j6, all at junctions. Mirror off had 5, two of them at the same j5 corner, as
  had spike 82's runs: cars turning across a wide junction, not a lane fault.
- **Pictures** (`local/shots/bl9b-lh-on`, `bl9b-lh-off`) and the cars logged with
  them at j1: with the mirror on, southbound cars are east of the north-south road's
  line (x -80 and -79, the line near -84) and westbound cars south of the east-west
  line; with it off, the reverse. In the pictures the cars sit on the other side of
  the yellow center line in the two runs.

## Graaff-Reinet, seen in game (2026-12-03)

The map the split route refused that morning (the paths stage stopped: one path file
needed 1,358 navi nodes, the game allows 1,024).

- **Build:** the staged Graaff-Reinet copied to a test library of its own
  (`local/spikes/bl9b/library-gr`), recipe settings `driving_side` left and
  `lane_mirror` true, same frozen copy. It builds: 4,821 vehicle nodes, busiest path
  file 612 navi nodes.
- **Runs:** the look points picked from the build (`local/spikes/bl9b/pick_spots.py`:
  the four junctions of three or more two-way roads nearest the main street, 150 m
  apart, and three two-way streets of 120 m or more; camera 22 m above the nearest
  traffic path node; `gr.shots.txt`). Mirror on (`bl9b-gr-on`) and off
  (`bl9b-gr-off`), the same build. Measured against the build's own road graph (its
  stored world state).
- **Log:** mirrored at start-up and still at game init, game state 9, no fault; the
  turn wrapper answered 706 turn choices and swapped 300.

| | mirror on | mirror off (same files) |
|---|---|---|
| two-way mid-street, left of travel | 291 of 292, median 2.68 m left | 7 of 375, median 2.69 m right |
| near a junction, left / within 1 m | 157 / 3 of 160 | 1 / 8 of 164 |
| cars near a junction at the start that moved on in 28 s | 18 of 23 | 14 of 24 |
| sightings more than 6 m from a road line | 15 of 521 (2.9%) | 19 of 639 (3.0%) |

- The off-road share is the map's, not the mirror's: the same with it off, and in both
  runs mostly at one junction (j2: 8 with the mirror on, 13 off), where a wide,
  unmarked east-west road meets the main street with its two arms offset; turning cars
  cut across it far from any path line (`j2_view.png`, distances from the log). Not looked into
  further; a junction-geometry question for every driving side.
- The fourth junction (j4) saw no cars in either run (the vehicle pool was empty at
  some logs there); not looked into.
- No pass-through nodes are in the measured streets (Overture data joins its segments
  differently), so that row is empty.

## Two-lane one-way roads: Graaff-Reinet and Cork (2026-12-03, later the same day)

The plugin's `cars` log now also gives each car's pool slot and lane number (commit
d994e54), so a car can be followed from log to log and its lane read.

- **Why one-way roads:** the path compiler writes every two-way road as 1 + 1 and
  one-way roads with at most two lanes (PLAN BL-9f), so the only links with two lanes
  in one direction are one-way. On them the game puts lane 0 2.7 m left of the line
  and lane 1 2.7 m right; with the mirror lane 0 goes right and lane 1 left, and the
  turn wrapper moves each lane's turn preference with it. Roads mapped with two lanes
  each way still drive as one lane each way; the 2 + 2 test is BL-9f.
- **Look points:** junctions where a one-way road of two lanes, 40 m or longer, ends
  with an exit more than 66 degrees to each side (the game's straight test is
  cos > 0.4), 120 m apart, picked from each build
  (`local/spikes/bl9b/pick_lane_spots.py`); 20 logs 2 s apart, camera 22 m above.
  Graaff-Reinet: four (`gr-lanes.shots.txt`). Cork: six of the eight in the whole map
  (`cork.shots.txt`, after spike 82's four streets and four junctions).
- **Cork build:** copied to a test library of its own (`local/spikes/bl9b/library-cork`),
  recipe settings `driving_side` left and `lane_mirror` true, built through the engine
  from the frozen copy of 629eb0d: 21,811 vehicle nodes, busiest path file 673 navi
  nodes (spike 82's split needed 1,355 there and fitted only after thinning).
- **Runs:** mirror on and off on the same files, as before (`bl9b-gr-lanes-on`/`-off`,
  `bl9b-cork-on`/`-off`). Game state 9 and no fault in each; with the mirror on,
  `still mirrored at game init`, and the wrapper answered 6,787 turn choices (3,498
  swapped) on Graaff-Reinet and 18,966 (9,994 swapped) on Cork.

### Which side each lane is on

Moving cars within 7 m of a one-way two-lane road, travelling its way (offset from the
line, negative left of travel; `lane_sides.py`):

| | lane 0, mirror on | lane 1, mirror on | lane 0, mirror off | lane 1, mirror off |
|---|---|---|---|---|
| Graaff-Reinet | +2.46 m, 64 of 89 right | -2.60 m, 61 of 64 left | -2.66 m, 139 of 145 left | +2.74 m, 61 of 68 right |
| Graaff-Reinet, repeat (below) | +2.70 m, 81 of 96 right | -2.54 m, 37 of 37 left | -2.56 m, 85 of 91 left | +2.85 m, 44 of 46 right |
| Cork | +2.52 m, 54 of 73 right | -2.64 m, 54 of 58 left | -2.48 m, 57 of 65 left | +2.51 m, 46 of 52 right |

- The mirror swaps the two lanes, as built.
- Lane 0 is off its side more often with the mirror on: 44 of 233 sightings (19%) left
  of the line or within 1 m of it, against 20 of 299 (7%) with it off; lane 1 does not
  show it. They are spread along the roads, not bunched where cars come onto them
  (`lane0_strays.py`). Followed by slot (`lane0_follow.py`, 35 cars): their offsets are
  scattered from -5.1 to +1.0 m, not bunched at -2.7 m where a lane-0 car placed
  without the mirror would sit; many are slow cars by a junction, and several are on
  the right of the next road by the next log. So no lead to a read the mirror missed.
  Not explained.

### Cork, the rest

Spike 82's four streets and four junctions, measured as there:

| | mirror on | mirror off (same files) | spike 82 split `m` (2 runs) | spike 82 right-hand (2 runs) |
|---|---|---|---|---|
| two-way mid-street, left of travel | 380 of 381, median 2.59 m left | 0 of 362, 2.72 m right | 717 of 725 | 1 of 664 |
| near a pass-through node, left | 87 of 88 | 1 of 279 | 222 of 228 | 0 of 224 |
| near a junction, left / within 1 m of the line | 97 / 7 of 106 | 0 / 5 of 323 | 246 / 15 of 265 | 2 / 13 of 307 |
| cars near a junction at the start that moved on in about 22 s | 11 of 19 | 15 of 22 | 25 of 39 | 21 of 56 |
| cars that never moved | 1 | 2 | 1 | 7 |
| sightings more than 6 m from a road line | 1 of 724 (0.1%) | 8 of 804 (1.0%) | 0.7%, 1.1% | 0.0%, 0.4% |

- On roads mapped with two or more lanes each way (all look points): 78 of 78
  sightings left of travel with the mirror on (median 2.48 m), 0 of 76 with it off.
  They drive as one lane each way.
- At the six lane junctions, cars near the junction at the start that moved on: 25 of
  33 with the mirror on, 25 of 35 off; none stood still all through.
- **Off the road**, judged by each road's own drawn width (`offsurface.py`: more than
  2 m beyond the edge of every road): 8 of 1,562 sightings with the mirror on (0.5%),
  46 of 1,596 off (2.9%); 7 and 20 of them at t6, 50 to 85 m from the map's south
  edge, where the build cuts the paths 70 m inside it. The same measure on the other
  runs: Lock Haven 0.5% on and off; Graaff-Reinet 3.1% on, 2.0% off; its lane
  junctions 2.5% and 2.4%; the repeat below 0.7% and 2.2%.
- Cars standing still within 25 m of a look point: 750 of 1,251 sightings on, 797 of
  1,317 off.
- Pictures looked at: `t4_view`, `t4_end` and `t6_end` with the mirror on, `t4_end`
  off. `t4_end` with the mirror on shows cars bunched in the junction at angles, with
  smoke; off, an ordinary queue. The logs at t4 do not single it out (8 of 14 moved on
  with the mirror on, 6 of 11 off), so it is one picture.

### A jam at one Graaff-Reinet junction (seen, not explained)

At Graaff-Reinet's t1 (391, 228) one carriageway of a divided trunk road (one-way,
two lanes, westbound) passes a node where a two-way trunk road (1 + 1) joins from the
south-south-east. On a left-hand map both of its turns are left turns: westbound cars
onto the two-way road, and cars coming north on it onto the carriageway.

- First run (`bl9b-gr-lanes-on`): of the 9 cars near the junction at the start, 6
  moved on and 1 never moved; with the mirror off 8 of 8 moved on. `t1_end` with the
  mirror on shows cars over the sand of the inside (south-east) corner, with smoke;
  off, the junction is clear.
- **Repeat**, to tell noise from effect (`gr-repeat.shots.txt`): t1, the street r2 of
  the first Graaff-Reinet runs and the lane junction t3, each visited twice in one
  run, 15 logs with a picture in the middle; mirror on (`bl9b-grr-on`) and off
  (`bl9b-grr-off`). Cars near the look point at the start that moved on (never
  moved):

| | mirror on | mirror off |
|---|---|---|
| t1, first visit | 2 of 8 (2) | 8 of 11 (0) |
| t1, second visit | 7 of 8 (0) | 6 of 9 (0) |
| r2, first / second visit | 8 of 9 / 6 of 7 | 8 of 9 / 2 of 8 (1) |
| t3, first / second visit | 5 of 5 / 3 of 4 | 5 of 5 / 4 of 4 |
| all | 31 of 41 (2) | 33 of 46 (1) |

- r2's drop in the first Graaff-Reinet runs (1 of 8 moved on with the mirror on, 7 of
  8 off) did not come back; the repeat had its slow visit with the mirror off. Noise.
- t1's did come back. On its first visit with the mirror on, 10 to 12 cars within
  30 m of the node stood still (0 to 1 km/h) from the first log through the middle
  one, and two were moving by the last (`a1_mid.png`, `a1_end.png`). By their logged
  headings and places: westbound cars turning left, stopped in the junction and over
  the inside corner, and northbound cars on the two-way road, each on the left of its
  own travel; the first of each about 4 m apart by the node. Second visit: 7 of 8
  moved on, and `a2_mid.png` shows tire marks over the sand of that corner. With the
  mirror off traffic moved on both visits (`a1_mid.png` off: a queue).
- t1 was the first look point after the game started in all four of these runs, on
  and off (`gr-lanes.shots.txt` and `gr-repeat.shots.txt` both open with it), so "first
  visit" is also "the first traffic the game makes in a new game". The cheapest next
  test: the same junction later in the list, or another spot first.
- Not explained. Things it could be, none tested: the start of the game; the player
  held in the air above the node at every look point; the two left turns crossing by
  the node; a lane rule the mirror does not cover. The mirror-off run is not the right-hand case of
  this junction either: the map's divided roads are laid out for the left, so with
  the mirror off the same junction has crossing turns. Cork's six lane junctions show
  no such difference.

### Turns by lane: not measurable from these logs

If the swap is right, the rule on the road is the same with the mirror on and off:
turn left from the left-hand lane and right from the right-hand lane; only the lane
numbers trade places. With the mirror on, lane 0 (now the right-hand lane) should be
the one turning right.

`turns.py` follows each car from a one-way two-lane road through its end junction and
judges the turn by its heading off the road a few logs later. The logs are 2 s apart
and few cars turn: 27 and 23 cars followed on Cork (mirror on, off), 29 and 48 on
Graaff-Reinet. The counts change with how the turn is judged (the first heading off
the road or the last), and the mirror-off runs do not show the stock preference
clearly either (pooled, last heading: left-hand lane 10 left turns and 8 right,
right-hand lane 4 and 9). So these logs cannot tell whether the swap works. A direct
count could: a plugin counter of each turn chosen in `PickNextNodeRandomly` by the
car's lane, or logs every half second at the lane junctions.

## Answer

The plugin route works in game on the three test maps: with one setting the game's own
traffic keeps left of ordinary two-way path lines, as exactly as it keeps right
without it (2.68 to 2.69 m from the line either way), the path files are the
right-hand ones (no doubling, no thinning, no refusal), and Graaff-Reinet, refused by
the path-file route, builds and drives on the left. Cork, the densest test town, builds
with its busiest path file at 673 navi nodes and keeps left on every kind of two-way
road, including those mapped with two lanes each way (driven as one); on two-lane
one-way roads the two lanes swap sides.

Open from the runs: the jam at Graaff-Reinet's t1 (seen on both first visits with the
mirror on, never with it off; each time the first look point of a new game) and lane 0
off its side more often with the mirror on; neither explained.

Not tested yet:
- **Turns by lane:** on one-way two-lane roads the swapped turn codes should send left
  turns from the left-hand lane and right turns from the right-hand lane, as stock
  does on the right. The wrapper is in use (thousands of swaps per run), but the logs
  cannot show the effect (above); it needs a direct count.
- **Sirens:** which way cars pull over for an emergency vehicle
  (`CCarAI::MakeWayForCarWithSiren`); needs a test with a siren behind traffic.
- **Racing lines, road blocks, a long drive:** not exercised (the racing reads are
  mirrored with the rest; road blocks span every lane).
- **Other mods:** Project2DFX draws its distant car lights by its own copy of the
  lane rule, so with it installed they would stay on the right (read, not tried).

What it would take to make this the left-hand route for every map is the owner's
call (PLAN BL-9b): the setting then means "driving_side left" alone, the split route
and its density refusal go, and the plugin becomes required for left-hand traffic
(it already is for every map).
