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
  the negated width gives the mirror image of the stock behaviour; none uses the two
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
  the yellow centre line in the two runs.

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

## Answer

The plugin route works in game on both test maps: with one setting the game's own
traffic keeps left of ordinary two-way path lines, as exactly as it keeps right
without it (2.68 to 2.69 m from the line either way), the path files are the
right-hand ones (no doubling, no thinning, no refusal), and Graaff-Reinet, refused by
the path-file route, builds and drives on the left.

Not tested yet:
- **Turns by lane:** on roads with two or more lanes each way the swapped turn codes
  should send right turns from the lane next to the centre line and left turns from
  the kerb lane. The wrapper is in use (433 and 300 swaps in the runs), but neither
  map's measured streets have two lanes each way, so the effect was not seen.
- **Sirens:** which way cars pull over for an emergency vehicle
  (`CCarAI::MakeWayForCarWithSiren`); needs a test with a siren behind traffic.
- **Racing lines, road blocks, a long drive:** not exercised (the racing reads are
  mirrored with the rest; road blocks span every lane).
- **Cork:** not built with the mirror yet.
- **Other mods:** Project2DFX draws its distant car lights by its own copy of the
  lane rule, so with it installed they would stay on the right (read, not tried).

What it would take to make this the left-hand route for every map is the owner's
call (PLAN BL-9b): the setting then means "driving_side left" alone, the split route
and its density refusal go, and the plugin becomes required for left-hand traffic
(it already is for every map).
