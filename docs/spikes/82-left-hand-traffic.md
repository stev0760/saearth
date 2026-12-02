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

Seen in game (Lock Haven, the same streets): 111 cars mid-street, every one on the
left (median 2.7 m); near the pass-through nodes 8 of 401 sightings within 1 m of the
centre line (was 93 of 348). Navi nodes 12,123 in all, busiest file 894.

But the junctions got worse. In 28 s, of the cars near a junction at the first log,
12 of 48 moved on (right-hand: 34 of 56), and at three of the six junctions none did.
At one junction a car stood turning in the middle for the whole 28 s. Lock Haven's
all-way stops are timed like lights, so opposing directions get their green together;
on the right-hand map their straight paths cross the junction 5.4 m apart, here both
pass through the junction's node.

### Third version: an entry and an exit per road at junctions

- At a junction each split road gets its own entry node and exit node,
  `JUNCTION_BACK_M` (4 m) out along it and 2.7 m to the left of the direction they
  carry. Turn links (unlit, no spawning) join every entry to every other road's exit,
  so opposing traffic crosses in its own lane. One-way roads keep the junction's node,
  joined to the entries and exits as their directions need (a car can then turn
  round there when one-way roads both come in and go out; rare).
- At a dead end both directions still meet at the node, so cars turn round.
- Each chain's unused light flag is cleared (a light flag on the end no traffic enters
  made the compiler add a stop node for nothing).
- The navi cost is modest: a junction's ramps already cost two links per road; a
  T junction needs 6 turn links (the same), a crossroads 12 (8 before). Lock Haven:
  13,140 navi nodes, busiest file 974 of the game's 1,024 (right-hand: 381).

Seen in game, two runs each, the six junctions plus three residential streets:

| | right-hand | left-hand v3 |
|---|---|---|
| mid-street cars on the left of their travel | (0 of the 49 measured on Astoria) | 144 of 144, median 2.7 m |
| cars near a junction at the start that moved on within 28 s | 66 of 112 (59%) | 55 of 100 (55%) |
| cars that never moved in 28 s | 4 | 1 |
| sightings more than 6 m from any road's line | 0.3% and 1.8% | 0.2% and 0.9% |

The pictures (`local/shots/lht-v3b`, `rht-b`) show the same knots in both builds at
the busiest downtown junction: cars at angles in the middle, one on a corner. That is
downtown Lock Haven at its all-way stops, not the left-hand links. One taxi stood on a
corner kerb in a left-hand picture; the near-side turn link is short (about 1.8 m).

## Stage 4: Cork, a dense left-hand town

- **The build:** Cork from its golden recipe, ring 0, in a private test library
  (`local/spikes/cork/library`). The first build (2 h 22 min) came out right-hand: the
  switch was in a copy of the recipe, not in the library map's own `recipe.json`. Its
  busiest path file holds 668 navi nodes.
- **The left-hand paths were compiled offline** from that build's stored world
  (`build/stages/world/state.pickle` holds the road graph, the grading and the light
  plan, everything the paths stage reads): the paths stage alone, then
  `left_hand_traffic` and the compiler (`local/spikes/cork/lht_paths.py`, 16 s a
  variant instead of a rebuild). The world is the right-hand build's, so its cleaned
  road graph is the right-hand one; dual carriageways are as mapped either way.
- **Third version as it stood: refused.** 13,212 roads split; the busiest file needs
  1,740 navi nodes, 27 files are over 1,024, and after the compiler's thinning 14 are
  still over (the busiest 1,474), so the build would stop.
- **Where they go** (the busiest file, nodes11.dat): the right-hand graph has 466
  edges there, and 332 of its nodes are plain pass-through nodes, where one mapped
  street piece ends and the next begins (a tag changes). The compiler keeps every graph
  node as a path node, so each piece costs at least a link, and left-hand doubles it:
  912 chains, plus 548 turn links at 82 junctions.

### Joining the pieces (`merge_pass_through`)

Before the split, the two edges at a plain pass-through node become one edge (the node
has no light, parking or raw flags, neither edge has a light into it, and they agree on
lanes, class, traffic, bridge and the other flags; the wider width is kept). On Cork
10,375 nodes are joined through and 273 kept (a bridge begins 99, the lanes change 126,
rings of two edges 45, the class changes 3).

| Cork, busiest path file (navi nodes, limit 1,024) | unthinned | after thinning |
|---|---|---|
| right-hand | 668 | (fits) |
| right-hand, joined | 488 | (fits) |
| left-hand v3 | 1,740 | refused (1,474) |
| left-hand v3, joined (`m`) | 1,355 | 1,010 (8,335 edges thinned) |
| left-hand joined, unlit junctions of up to 3 roads shared (`mT`) | 1,271 | 1,014 (3,481) |
| left-hand joined, every unlit junction shared | 1,226 | 1,018 (2,267) |

Sharing unlit junctions (both directions ramp into the node, as at a dead end, no turn
links) saves less than its turn links (13,779 of them for `m`, 1,577 for `mT`): the
ramps cost links too.

**What thinning costs:** the compiler raises spacing and the Douglas-Peucker tolerance
together, by 1.5 a round. For `m`, 4,266 edges at 1.5, 1,507 at 2.25, 2,516 at 3.38 and
46 above. Measured offline against the unthinned chains: of 259 km thinned, 8.0% runs
more than 1 m from where it would, 1.5% more than 2 m, 0.2% more than 3 m, at worst
4.9 m (on bends; a straight street loses nothing). For `mT`: 3.6% more than 1 m, at
worst 2.3 m. The tolerance is 3D, so a crest keeps its points.

### Seen in game

The right-hand Cork build installed in my test copy; for each run only the 64 path files
were swapped (`local/spikes/cork/paths-rh`, `paths-m`, `paths-mT`). Four two-way streets
and four junctions, 12 logs 2 s apart each (`local/spikes/cork/cork.shots.txt`, measured
by `analyse.py`).

A first right-hand run found no vehicles at all (pool 0 of 110 all through): the camera
hung at Z 90, 70 to 88 m above Cork's streets, and the game made no traffic. At about 22
m above each street (as on Lock Haven) it did.

| | right-hand (2 runs) | left-hand `m` (2 runs) | left-hand `mT` (1 run) |
|---|---|---|---|
| mid-street sightings left of their travel | 1 of 664 (median 2.64 / 2.72 m right) | 717 of 725 (median 2.63 / 2.70 m left) | 301 of 304 |
| near a pass-through node, on the left | 0 of 224 | 222 of 228 | 80 of 88 |
| near a junction, on the left / within 1 m of the line | 2 / 13 of 307 | 246 / 15 of 265 | 97 / 19 of 119 |
| cars near a junction at the start that moved on in about 22 s | 21 of 56 | 25 of 39 | 11 of 18 |
| cars that never moved | 7 | 1 | 1 |
| sightings more than 6 m from a road line | 0.0% and 0.4% | 0.7% and 1.1% | 0.8% |

- `m` keeps its lanes up to the junctions; `mT`'s shared unlit junctions squeeze cars
  toward the line near them (19 of 119 within 1 m), as the first version did.
- Left-hand traffic leaves Cork's junctions at least as well as right-hand does in these
  runs (few cars, so the flow numbers are rough).
- **Off the road:** left-hand cars were seen 6.1 to 7.9 m from a road line 14 times,
  at three places, with two different causes, both inferred from the paths, not seen:
  - by the junction c1 and the street s2 (one run each) the chains are among the
    hardest thinned (a major road's chain cut from 31 points to 2 at 3.38; 56 to 4 at
    2.25): most likely thinning cutting a bend;
  - about 50 m from the junction c2 (both runs, slow cars, 6 to 13 km/h) the chains
    are nearly straight (29 points to 2 within 1.5 m), so not thinning: the cars sit
    by a junction where a split highway-class road meets one-way roads, and there the
    third version sends traffic through the junction's own node (entry, node, exit),
    across the middle of the junction.

  Right-hand: 3 sightings, at one place, 8 to 9 m off.
- **Not explained:** at the junction c2 the left-hand runs found almost no cars near it
  at the start (0, 1 and 0, against 3 and 4 right-hand).
- The pictures (`local/shots/cork-rh*`, `cork-m*`, `cork-mT`) show traffic on the
  streets and queues at the junctions.

## Answer (BL-9)

Of the three ideas in the research:
- **Swap the lane directions in the path files:** a two-way link cannot do it. The game
  always keeps each direction right of the line, and the median byte only moves it
  further right (stage 2, measured).
- **A handedness setting in the game:** none found. The lane rule above is fixed, and
  the reversed link record has no flag for it (read only).
- **Change it in the plugin:** not tried. The lane code is not reversed, so it would
  mean finding and patching the lane offset in the exe. The navi id is 10 bits in the
  game's link address, so raising the 1,024 a file would not be a simple limit change
  either (read only).

What works, on the data side alone (seen in game on Lock Haven and on Cork): **join the
plain pass-through nodes, then make every two-way road two one-way chains on the left,
with an entry and an exit per road at junctions** (`left_hand_traffic`, its defaults).
Its costs and limits:
- **Navi nodes:** Cork's busiest file needs 1,355 unthinned and fits only after the
  compiler thins 8,335 edges (busiest 1,010 of 1,024). Inferred, not measured: a denser
  left-hand centre (central London, Tokyo, Mumbai) would need still harder thinning (the
  turn links, about 540 in Cork's busiest file, cannot be thinned) or be refused, so the
  plugin route above is the only known way to give such a place room.
- **Not built end to end:** Cork's left-hand paths were compiled from the right-hand
  build's world. A real left-hand build (the switch in the library map's own recipe,
  the road graph cleaned for the left, then the joining) has not been run on Cork.
- **Thinning cuts bends:** on Cork 8% of the thinned length runs more than 1 m from
  where it would, at worst 4.9 m, and left-hand cars were seen off the road slightly
  more often (0.7 to 1.1% of sightings against 0.0 to 0.4%).
- **The other side of the street is not done:** signals, stop signs, parked cars,
  bridge lamps and road signs still stand on the right, and road markings are
  right-hand. Each of the first already has a driving-side rule (`right_hand`) that
  nothing sets yet.
- **Joining pass-through nodes also helps right-hand maps** (Cork's busiest file 668 to
  488), but it is only on behind the left-hand switch: on for every map it changes
  every map's traffic paths, so it needs its own right-hand test in game and a
  generator step. Before that, check that level crossings and rail approach nodes
  survive it (Cork has none).

Lock Haven's in-game numbers above were measured before the joining; Lock Haven was
not run again with it.

## Afterwards: the driving-side setting (2026-12-02)

The research switch `left_hand_traffic` became the map setting `driving_side`
("right" or "left"; owner's decision 16, PLAN BL-9e). The build takes the side from
it for the carriageway split, these path files, the road-sign posts, street furniture,
kerbside parking and bridge lamps; the road-sign preset no longer names a side. A map
whose left-hand paths do not fit is refused at the paths stage with a plain message.

Read from the code, not yet seen in game: a traffic light keeps the heading that
faces the arriving cars on either side, because its lamps face one way and the game
picks its phase from its heading. On the left kerb its arm would reach away from the
road, so a light there takes the short-arm model (as the right-hand "other kerb"
fallback of spike 12 already does); the right kerb is its second choice. Stop signs
keep their facing the same way.
