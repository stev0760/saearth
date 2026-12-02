# Spike 82: left-hand traffic from the path files alone (task BL-9)

Question (BL-9 in `docs/research/biomes-and-locales.md`): can the game's traffic drive on
the left without changing the game's code? The answer decides how the British Isles,
Japan, South Asia, southern Africa and Oceania can be done.

Research first (read, not tried):
- No San Andreas mod for left-hand traffic was found (web search; the remaster's mods
  and the classic mod lists).
- The game's own lane code is not reversed in gta-reversed. What is reversed is the link
  record (`CCarPathLink`): a direction, a count of lanes on its left and on its right,
  and `OneWayLaneOffset()`. The stock files' rule (measured in
  `docs/research/path-nodes-format.md`): the lanes of a two-way link sit right of its
  travel, as right-hand traffic needs.

So the idea tried here needs no new game code: write each two-way road as two one-way
chains, one per direction, each on the left half of the road.

## Stage 1: where the game puts its cars (measured in game)

- **Tool:** the plugin's `cars` test command now logs each vehicle's position
  (`model/created by/distance/heading/height@x,y`, `plugin/README.md`).
- **Map:** Astoria (generator 21, a private test library), installed in my test copy.
  The camera hung over four streets while the command logged the cars within 90 m six
  times, 2.5 s apart.
- **Measured:** each moving car's distance from the nearest road centre line (the line
  the path chain follows), counted positive to the right of the car's own travel.

| street | path link | cars | offset right of travel |
|---|---|---|---|
| US 30 downtown | one way, 2 lanes | 55 | median -2.55 m, from -3.32 to +3.49 |
| a tertiary street | one way, 1 lane | 12 | median -0.10 m, from -1.72 to +0.02 |
| a residential street | two way, 1 + 1 | 49 | median +2.64 m, from +0.98 to +2.97 |
| a secondary road | two way, 1 + 1 | 0 | (no traffic came by) |

So the game drives a one-lane one-way link on its line, spreads a two-lane one-way link
about 2.7 m either side of it, and keeps each direction of a two-way link about 2.7 m
right of the line.

## Stage 2: can the median move the lanes? (no)

On a two-way link the navi node's width byte reads as a median between the two
directions (`docs/research/path-nodes-format.md`). gta-reversed declares it a signed
byte, so a negative median might have put each direction left of its own travel with
no other change. Our notes said stock never uses a value above 127, so the sign could
not be told from the files.

- **Test:** the right-hand build of Lock Haven, with the byte patched in the compiled
  files on all two-way links within 70 m of three residential streets (9, 11 and 15
  navi nodes); the cars logged ten times over each street.

| byte | if unsigned (2.7 m + byte / 16) | if signed | measured |
|---|---|---|---|
| 43 | 5.4 m right | 5.4 m right | 5.2 to 5.6 m right (37 cars) |
| 170 | 13.3 m right | 2.7 m left | 13.1 m right (most of 35) |
| 213 | 16.0 m right | on the line | 15.9 m right (most of 81) |

- **Answer:** the byte is unsigned and moves each direction byte / 16 m further right
  (cars at 13 to 16 m drove off the street). A median cannot move lanes to the left.
  Our writer's metres (the byte is the median in 1/8 m, half on each side) agree.

## Stage 3: two one-way chains on the left (`left_hand_traffic`)

- **Rule** (`pathnodes.left_hand_traffic`, a spike-only build switch, also readable from
  a recipe's settings as `"left_hand_traffic": true`):
  - every two-way road becomes two one-way roads between the same two graph nodes;
  - each one follows the road `HALF_LANE_M` (2.7 m) per lane to the left of its own
    direction, reaching that offset 10 m from each end, and meets the other at the
    nodes (junctions and dead ends);
  - lights and their phases go with the direction they control;
  - one-way roads stay as they are (a dual carriageway is already two one-way roads,
    each on its own side, so its sides are the mapped ones).

### First version: each chain meets the other at both nodes

Every chain reached its lane 10 m from each end and met the other direction at the
node, junction or not. Lock Haven (a private test library, generator 21): 1,399
two-way roads split; the busiest path file 953 navi nodes (the game's ceiling is 1,024;
the right-hand build: 381; all files 13,896 against 5,612).

- **Mid-street, seen in game** (three residential streets, cars more than 12 m from
  either end of their street): 125 sightings, every one left of its travel, median
  2.7 m (right-hand: 2.64 m right). Two-lane one-way streets are unchanged (cars 2.7 m
  either side of the line, as on Astoria).
- **Near nodes:** where two two-way streets simply join end to end (738 such nodes on
  the map), cars squeezed toward the middle: within 12 m of such a node, 93 of 348
  sightings within 1 m of the centre line and 25 on the right (right-hand build: 22 of
  391 within 1 m, median 2.7 m right).
- **Junctions:** six four-way junctions downtown, 15 logs 2 s apart each. Most cars
  within 20 m of a junction were stopped in both builds: left-hand 493 of 688 (72%),
  right-hand 543 of 781 (70%). Downtown Lock Haven queues at its all-way stops either
  way, so this measure cannot tell the two apart.

### Second version: a node of its own for each direction where two streets join

- Where exactly two split streets meet end to end, each direction gets its own node
  2.7 m to its left and passes through it; the lane needs no ramp there.
- At junctions and dead ends both directions still meet at the node (a dead end then
  turns cars round). A junction of its own for each direction would need a turn link
  from every approach to every other (6 to 12 per junction), more than the navi budget
  can take.
- Lanes are clamped to one each way before the split, as the compiler clamps a
  two-way link, so the two builds carry the same lanes.
- Roads split round an obstacle (`roads.split_carriageways`) now keep left too when
  the switch is on.
