# Spike 88: the Cork play-test queue as general rules (night of 2026-12-02)

The owner's play test of Cork on 0.8.0 left a queue (PT-1 to PT-8 in `docs/PLAN.md`).
This is what was done about each in one night, by the coordinator and four agents, and
what was seen in game. The shop-entry crash (PT-3) has its own write-up, spike 87.
Every in-game run was muted, in the smoke copy (`local/spikes/smoke/work-copy`), never
in the owner's game copy.

## PT-2: town traffic too fast

The owner: "it seems like cars spawn driving highway speeds when they should not be, in
some cases."

Cause, read by an agent from gta-reversed and, where that is not reversed, by
disassembling the 1.0 US exe in memory (nothing from the exe was written to disk):

- The game reads a vehicle path node's two highway bits as a speed setting for
  cruising traffic. `CCarCtrl::GenerateOneRandomCar` and `PickNextNodeAccordingStrategy`
  store them in the car's autopilot, and `FindSpeedMultiplierWithSpeedFromNodes`
  (0x424130) turns highway into 2.3 times the car's cruise speed, not-highway into 1.0
  and neither into 0.65. A car created on a highway node starts at the 2.3 times speed:
  that is the "spawn driving highway speeds".
- The stock files set the highway bit on freeways only. No stock town box (Ganton, East
  Los Santos, Garcia, the Strip, six country towns) has a single highway node.
- Our path compiler gave the bit to every motorway and every trunk road. In Ireland the
  national roads are tagged trunk and run through the city centre at 50 km/h: Cork had
  1,492 highway nodes, about 590 of them on built-up trunk streets (MacCurtain Street
  among them).

Rule (`build/terrain.py`, `highway_bit`): motorways and their slip roads keep the bit; a
trunk road keeps it only above 65 km/h, from its mapped limit or the class default; a
trunk slip road with no mapped limit keeps it. Node spacing follows the road class, not
the bit, so no nodes are added. Cork: 1,492 highway nodes to 593, almost all on the N40
South Ring Road; the busiest path file unchanged. Lock Haven has no trunk roads: its 64
path files are byte for byte the same.

Seen in game on Cork (`local/spikes/pt2/pt2-speed.shots.txt`: three spots, each logged
12 times 2 s apart, moving traffic cars within 30 m; before = the stored build's path
files, after = the same build with the 64 path files compiled by the new rule):

| Spot | Before: median / 90th / fastest km/h | After |
|---|---|---|
| MacCurtain Street (trunk, 50 km/h; bit removed) | 49 / 96 / 119 (20 sightings) | 24 / 39 / 49 (50) |
| Belgrave Avenue (residential, the control) | 30 / 36 / 57 (56) | 34 / 56 / 62 (25) |
| South Ring Road (trunk, 100 km/h; bit kept) | 39 / 55 / 76 (107) | 39 / 59 / 84 (66) |

The town trunk street now reads like the residential street; the expressway is as it
was. The samples are small (the same cars are seen several times), so the medians are
a direction, the fastest car the plainest number.

The night's full Cork build (generator 25, built files, not swapped ones) gives the
same in game (`local/shots/cork-speed-after/`): MacCurtain Street 24 / 39 / 57 (30
sightings), the residential control 27 / 40 / 54, the South Ring Road 42 / 58 / 83.

Left as they are, for the owner:

- A car that comes off a highway-bit road keeps its speed for a couple of seconds (the
  game moves the multiplier 0.01 per step). Only the plugin could change that.
- A trunk road through a town with no mapped speed limit reads as the class default (88
  km/h) and keeps the bit; on Cork that is 0.81 km, in open ground.
- Junction nodes take the bit when any road meeting there has it; about 17 such nodes on
  ordinary Cork streets still carry it.
- "We can also reduce the speed of traffic, possibly": a map setting that scales traffic
  speed would be one small hook in the plugin (`FindSpeedMultiplierWithSpeedFromNodes`
  has two callers). Not built; his call.

## PT-8: respect, so that recruiting opens

The owner: recruiting never opens. "Below 10 respect is none. That's why. They should
give 10 respect when you clear the first gang mission or something."

Read from the 1.0 US exe (`CStats::UpdateRespectStat`, 0x55BC50, not reversed in
gta-reversed; disassembled in memory): the game's total respect (stat 64) is

- running respect (stat 68) times 0.4,
- mission respect: awarded (stat 224) times 1,000, divided by the mission respect total
  (stat 228, at least 1), times 0.36,
- girlfriend respect (65), clothes respect (66) and muscle (23) times 0.03 each,
- territory and money, 5 % each at most.

The stock script sets the mission respect total once at a new game (1,339, command
0997) and awards 3 to 60 at 66 mission passes (command 0998). Our script did neither,
and nothing else gives a new player respect.

Built: a mission document's reward may carry `"respect"` (0 to 100), awarded on passing
with the stock command; a new game sets the total to 360, which makes one point of a
mission's respect one point of total respect on every map, whatever the story's
length. The story generator gives 12 points to the first gang mission in chain order
(takeover or defend; a story without one: its first mission that is not an errand);
the number and the gang templates are in `data/story/templates.json`
(`rules.respect`). 12, not 10, to stand clear of rounding at the threshold. On Lock
Haven that is the takeover, seventh in the chain. Story generator version 4.

Seen in game (Lock Haven built in a private library with one hand-made mission that
gives 12 respect and 100 dollars, `local/spikes/night1202/respect-test.json`, shot list
`respect.shots.txt`, log in `local/shots/pt8-respect/`):

| | Total respect (64) | Mission respect (224) | Mission total (228) | Money |
|---|---|---|---|---|
| New game | 0.0025 | 0 | 360 | 500 |
| After passing the mission | 12.003 | 12 | 360 | 600 |

Recruiting seen working by the owner on 0.7.10 (2026-12-03, his own play test with a controller): a three-man gang; with GInput's IV-style controls it takes aim at the member, hold A, then D-pad Up (aim and D-pad Up alone do nothing).

Not done in game by me: recruiting a gang member with that respect (the game's own rule,
`CStats::FindMaxNumberOfGroupMembers`, gives two followers from 10), and the generated
takeover itself, which awards through the same lines of script. The other respect
rewards wait for the economy and difficulty tuning, as the owner said. The "Respect -
Lost" box at the start of a new game with gangs on is still not explained.

A new game on Cork opens with the game's help box "Respect - Lost. You can now only
run a six man gang!" (also on 0.8.0), and Lock Haven's does not. Measured at the start
(`local/shots/cork-respect/`): total respect 0.0025 on both, but the mission respect
total (stat 228) is 0 on Cork and 360 on Lock Haven. The test Cork has no story, and
only the missions' startup set the total. Tried: MAIN set the total on a map without
missions too. On the night's last Cork build the total is 360 at a new game and the box
is still there three seconds in (`local/shots/cork-final-respect/t2.png`; gone six
seconds later, `t8.png`). So the total is not the cause, and the change was taken out
again. Read, not tried: the game raises no stat box while a help box is up
(`CStats::DisplayScriptStatUpdateMessage`), and Lock Haven's new game opens with a help
box of its own, which would be why the box does not show there. What brings it up on a
plain map is still open (the known item of 2026-11-29 in `PLAN.md`).

## Safe house garages

The owner chose the rule that night: no garage when none fits, the starter house
included. And from the pictures of Cork's garages (`local/shots/cork-garages/`, the
0.8.0 build): "what is missing clearly is the driveway. Make the house and garage more
integrated and the forced feeling goes away."

What the Cork pictures showed: the garages that read as forced were mapped ones. The
starter's was a shed in the back yard between two houses, 20 m from the door, grass in
front; another stood alone in a yard 24 m from its house. Neither had a driveway, and
both were in the tool's pale garage colour beside brick houses.

Built:

- The open pad in front of the door is no longer the fallback; it is made only where
  the user chooses it for a house.
- A mapped garage or outbuilding is a house's garage only where a driveway 3.2 m wide
  runs from its door to its road's edge with no building in it, straight out of the
  door or turned at most 60 degrees towards the road (`house_garages.mapped_driveway`).
  The build draws that driveway and gives the garage its house's wall and roof colours,
  both as a built garage already had.
- Where no driveway fits, a detached house gets a garage built onto or beside it as
  before, else none.

Checked offline on the stored worlds (`local/spikes/night1202/garages_offline.py`; no
slope test in this check): Cork, four garages gain driveways of 3 to 10 m and the
starter's back-yard shed is no longer a garage; Lock Haven, the one outbuilding gains a
22.5 m driveway and the one forced pad is gone; Cochem, two driveways; Kiruna, one
driveway and one garage gone; Astoria, one driveway and one mapped garage replaced by a
built one.

Seen in game on Lock Haven (a build from the frozen code of that hour, the smoke copy;
`local/shots/lh-drives/`): the one mapped garage, an outbuilding behind its house, has
a paved driveway 22.5 m long beside the house from the street to its door, and stands
in the house's cream siding colour with the game's garage door
(`d_e7eeb4_outbuilding_in.png`); the five built garages are as before; a new game
starts with no fault.

Seen in game on Cork (2026-12-03, the full build at generator 25,
`local/shots/cork-garages-after/`): two houses have garages, both mapped ones. One is
a garage against a brick house, in the house's brick and roof, with the game's garage
door, a concrete apron and a paved driveway across the pavement to the street
(`d_1c7247_tagged_in.png`); the other stands 24 m from its house in the house's
blue-grey, with its driveway to the street (`d_2bb4d6_tagged_in.png`). The starter
house has no garage: its only candidate is the back-yard shed, which no driveway
reaches. The four hotels have none.

That build also showed a gap, closed afterwards: the build chose garage footprints for
every safe house pick, also for a hotel, whose suite has no garage. So the outbuilding
beside one hotel was drawn as a garage with a shut door and a driveway
(`shell_hotel_b.png`). Garage footprints are no longer chosen for hotels
(`glue/houses.choose_garages`). One case stays: a pick that turns out to have no
reachable door is not a house, but the garage footprint was chosen before its doors
were drawn; on Cork one such outbuilding is drawn as a shut garage with a driveway.

Also built: the driveways of house garages and service bays are keep-out edges for
trees, bushes and street objects and obstacles for parked vehicles, as the forecourts'
driveways are.

## PT-5, PT-6 and the Jinka bay place: nothing put inside a solid thing

The owner on Cork: a parked car half inside a Pay 'n' Spray, stuck in its wall (reports
180, 181); and he died and came back stuck inside the front steps of the police station
(report 175). Found on Jinka before: the place of a Pay 'n' Spray bay put the player on
its roof.

Causes (an agent, offline, from the stored builds):

- The parking stage only knew the mapped footprints. The drive-in bay built onto the
  side of a business is added to the build's own list before parking runs but was
  never passed to it, so the same business's forecourt dealer car was planned inside
  the bay. The bays built in front of a business exist only later still.
- A restart point was stepped 2.5 m out from the building's outline and kept clear of
  footprints only. Cork's police station has a door stair 5.9 m long that rises 2.2 m,
  and the point landed in it.
- A garage's place was the middle of its door line; the plugin looks down from high
  above and finds the roof or the door header first.

Rules as built (`generate/clearance.py`, `build/glue/clearglue.py`):

- Solids are the drawn footprints, garage shells (safe house garages and both kinds of
  bay), the stock spray sets, stair and handrail parts more than 0.35 m above the
  ground, kit fences and walls at least 0.5 m high, and pier decks.
- Parking sees the garages and bays the build adds. After that, any parked car (hidden
  pickup vehicles included) whose box comes within 0.3 m of a solid is dropped.
- A restart point keeps 1 m: it moves further out along its door's heading, past the
  foot of the stair, as far as the kerb allows; else to the nearest clear ground within
  25 m that is off the carriageway.
- A bay's or garage's place is its apron, 3 m out from the middle of the door, facing
  it. Every other place with height `ground` that is inside or within 0.5 m of a solid
  moves to the nearest clear point. Pinned places are the user's and stay.
- Every build writes `clearance.json`, a log line, and a finding for anything left.
  `tools/spikes/clearance_audit.py` runs the same check on a stored world.

Clashes found by the audit, of the spots checked:

| Map | Parked cars | Restart points | Places |
|---|---|---|---|
| Cork at 0.8.0 | 14 of 456 | 2 of 6 | 23 of 158 |
| Cork with the rules | 0 of 442 | 0 of 6 | 0 of 158 |
| Lock Haven at 0.8.0 | 3 of 459 | 0 of 4 | 19 of 156 |
| Lock Haven with the rules | 0 of 456 | 0 of 4 | 0 of 156 |
| Jinka at generator 24 | 0 of 17 | 0 of 2 | 18 of 77 |
| Jinka with the rules | 0 of 17 | 0 of 2 | 0 of 77 |

The audit sees all three reported cases before the rules. Lock Haven's files differ
from 0.8.0 only in the script (three lot cars dropped, each within 0.3 m of a
building), the places file (19 places moved, 11 of them to a garage apron), the build
fingerprint and the new report.

The owner's to judge: the three clearances (0.3 m, 1 m, 0.5 m); a clashing car is
dropped, not moved; ten of Cork's fourteen dropped cars were near a wall, not in it;
one of them is a hidden pickup vehicle inside a building, which the pickup count still
includes.

About "inside a stair": the audit also put Jinka's new-game start, at the starter
house's door, inside that door's stair. Tried in game on the Jinka build in the smoke
copy (`local/shots/jinka-start2/`): the player stands on the stair and walks off it in
every direction. So a low door stair holds the player up; it was the long, high police
stair that swallowed him. The start is left where it is.

Seen in game on Cork (2026-12-03, the full build at generator 25,
`local/shots/cork-pt56-after/`, the same test list as on 0.8.0):

- PT-5: no parked vehicle within 25 m of the Shandon spray bay (on 0.8.0 one stood at
  (120.0, 591.0), inside the bay).
- PT-6: busted beside the police station, the player comes back at (-92.9, 230.6),
  clear of the stair, and walks 7 m away on the first try (on 0.8.0: back at (-92.3,
  228.7), report 175's spot, and no movement in 8 seconds).

The full build's own count differs from the offline one above, because the stored
world the audit read has no piers: the build dropped 34 vehicles, not 14 (456 car
generators on 0.8.0, 422 now). Twenty-one of them were boats at piers. They were real
clashes: the boat rule took the wet point nearest a pier's line, and that point is
under the deck, which stands about a metre over the water. Dropping them would have
emptied Cork's piers, so the boat rule changed instead: a moored boat keeps its whole
hull 0.5 m clear of every drawn deck (`parking.DECK_CLEAR_M`), which is more than the
last check asks, so boats lie beside their pier and none is dropped. Seen in game on
the night's last build (below).

## PT-1: rails, parapets and wall ends in the road

The owner on Cork: guard rails and barrier ends jutting into the road (reports 176 at
Turner's Cross, 182 near the Opera House).

Causes (an agent, from Cork's stored build):

- At 176 a 4 m bridge stub over the South Link overlapped the ground junction instead
  of sharing its edges. Its deck edge counted as an outer edge, so parapets stood in
  the junction, and its abutment wall stood in the South Link below.
- At 182 a bridge lands in a junction that holds a small one-way loop. Approach
  guardrails never opened at junction mouths, so they traced the junction's outline
  round corners and ran between the loop's two halves.
- Across Cork, 190 such pieces: parapets in an overlapping or joining road or deck,
  approach rails round junction corners and across mouths, footbridge railings in
  roads, rails squeezed between carriageways.

Rule (`generate/railclear.py`, `bridges.py`): every parapet, walkway railing and
guardrail run is cut into parts of at most 1 m, and a part is left out when its body is
in a driven surface at its level, or within 1 m of one, unless a drop lies between;
each remaining end keeps 1 m free beyond it; an abutment that would stand in a road is
left out. Collision follows. A preset key (`bridge guardrail road_clear=<m>`) sets the
clearance; 0 gives the old geometry exactly.

Counted by `tools/spikes/railaudit.py` on stored builds: Cork 190 pieces before, 0
after (the structures stage replayed, not a build); Lock Haven 29 before, 0 after a
full build, with sixteen files changed, all structure tiles, their stand-ins and
`terrain.col`. About 350 m of parapet and 225 m of approach rail go on Cork, 60 m and
30 m on Lock Haven; drop and median rails are unchanged.

The owner's to judge:

- Not every bridge keeps its edges closed: 61 of Cork's 82 spans with a drop beside
  them do (31 of 32 on Lock Haven). The open stretches are slots between twin decks
  narrower than a parapet (about 48 m on Cork) and places where overlapping decks sit
  0.4 to 0.8 m apart in height (30 m). A narrowed parapet in a slot is not built.
- The clearance of 1 m, and that a rail stub under 2 m left by a cut is dropped.
- Footbridge slabs still lie in or just over roads in 33 places on Cork (free
  footbridges are drawn 0.3 m over the ground); their railings are now gone there.

Seen in game on Cork (2026-12-03, a full build at generator 25; the same cameras on
the 0.8.0 build in `local/shots/cork-pt1-before/`, on this one in `cork-pt1-after/` and
`cork-r182-after/`; no fault in either run):

- Report 176, the owner's own camera: the parapet blocks and rail ends that stood in
  the junction are gone and the parapet ends before the side road (before, two cars
  were jammed against them). Below, the abutment wall that stood across the South Link
  is gone and the road is free under the stub. One pier of the stub still stands on the
  South Link's edge line; piers are not part of this rule.
- A parapet that ran diagonally across a carriageway beside The Friary (`w3`) is gone;
  the other four worst cases show no rail or parapet in a road.
- Report 182, the owner's own camera: the picture is the same as before. The long
  guardrail in it is still there. It does not cross the carriageway: it runs along the
  south edge of a concrete pad that lies between the street and the plaza, above a step
  down to the plaza, and the rule keeps a rail at a drop. The four short pieces the
  audit counted here stood north of it, out of his view, and are gone. The stair with
  handrails he stood in is a mapped stair in the plaza, unchanged. The cars in his
  picture are a queue at the traffic light on the street behind the rail.
  The owner, shown both pictures (2026-12-03): the whole junction is mangled (traffic
  lights where there can be no traffic, spaghetti sidewalks, zigzag guardrails), the
  kind of place dense maps are littered with; a known issue, and he does not know
  whether the generator can fix them. Nothing more was changed here.
- `railaudit.py` on the built map: 0 pieces (190 before); 8 pieces over a lower road
  and the 33 footbridge slabs, as listed above.

## PT-4: a game shop front only where the player can walk in

The owner on Cork: a Binco front that cannot be entered (reports 177, 178, Blackpool).
His rule: "we don't want bincos or any other game shops replacing real businesses if
they cannot be entered."

Found (an agent, from the stored Cork build):

- The reported Binco, at (86, 1778), was not a pick at all. It is a charity shop with
  no name in the map data, matched as the Binco kind of clothes shop; a matched shop
  with no door and no name fell back to the stock Binco board.
- Separately, 13 of Cork's 37 door picks had too little room for an entrance and kept
  their game fronts (one a Binco, at (-232, 200)); with the boards on nameless shops,
  14 game boards stood on shops without a door.

Rules as built (`generate/shop_doors.py`, `poi_selection.py`, `build/glue/services.py`,
`bizfronts.py`, `shopnames.py`):

- Entrances are settled in the world stage, before any front is chosen or drawn, with
  the shop doors' own test (door found, no roof on posts, room in front, marker and
  exit outside every building, the interior kept in the map).
- A default pick that fails is replaced at build time by the next-ranked candidate of
  its service that passes, following the selection's own rules (real matches first, the
  same spacing, nothing rejected, no place another pick holds). A pick made by hand is
  never replaced: it is kept without the game front and listed as a finding, as is a
  pick with no candidate left. Stored picks and the override log are not touched; the
  replacement is named in the build log.
- A shop that cannot be entered never shows a game sign: its own name, else the
  service's generic label ("Clothes"), else no board.

| | Door picks | Doors before | Doors after | Game boards on doorless shops |
|---|---|---|---|---|
| Cork (a full build) | 37 | 24 | 37 | 14 to 0 |
| Lock Haven | 35 | 32 | 35 | 1 to 0 |

All 13 of Cork's no-door picks found a replacement; none was by hand. Lock Haven's
three: a barber, and two 24/7 (one now a real fuel station shop, one a variety store).

The owner's to judge: "the same kind" was read as the same service, so a Binco may give
way to any clothes shop; a doorless shop with no name and no generic label loses its
board and awning (four on Cork); a former pick keeps the awning colour of its kind
under its own name; the app's markers still show the stored picks, not the build's
replacements; the betting shop is not covered (its door is made later).

Lock Haven's build also differs in about 270 terrain tiles, which the agent puts down
to the texture atlas being packed again after the fronts changed (sampled tiles differ
only in texture coordinates; inferred, not proven file by file).

Seen in game on Cork (2026-12-03, the full build at generator 25;
`local/shots/cork-shops-after/`, `cork-follow/`, `cork-shop-binco/`, `cork-shop-247/`,
`cork-shop-ammu/`, `cork-start-after/`):

- The reported shop, from the owner's own camera of report 177: the board reads
  "Clothes" where it read "binco"; the awning and the drawn door are as before
  (`binco177.png`).
- The old Binco pick with no door, at (-232, 200): no game board on it.
- The replacement Binco at (-90, -363) has its board at the top of its wall and its
  awning over the door (`binco_roof.png`). The player was walked into it, into the
  replacement 24/7 at (-204, 359), the replacement Ammu-Nation at (186, 1662) and a
  Burger Shot at (332, 11), each from a new game: inside every time, no fault. The
  building pool stood between 13,094 and 14,001 of 18,000 inside them, over the
  stock 13,000 (spike 87).

Seen on that build and changed afterwards: that 24/7 is in a building on a slope whose
floor is 5.5 m above its street door. The board and awning hang from the floor, so the
awning was two storeys above the door and the board on the roof
(`shop247_wide.png`). A business's board and awning now hang over the street door when
it is drawn 1.5 m or more under the floor (`bizfronts.LOW_DOOR_M`); 3% of Cork's
buildings have such a door. Seen in game on the night's last build (below): the awning
moved; the board moves only where the wall over the door has room for it.

## Lock Haven at generator 25: what changed, and the smoke test

A full build of Lock Haven with everything above except the shop-entrance work, from a
frozen copy of the code (commit cf6e578), compared file by file with the 0.8.0 build
(`local/spikes/pt1/rails/lh-before-outhash.json`): of 3,218 files 3,188 are byte for
byte the same, 29 changed, one is gone and two are new, each from a rule of the night:

- the rail rule: 12 structure tiles, their 3 stand-ins and `terrain.col`;
- the garage rules: the safe house files, the garage pad, shell and driveway files (the
  forced pad's model gone, a driveway model new, the outbuilding's shell recoloured);
- the driveway keep-out: one object tile;
- the clearance rules, the respect award and the story made again: the script and its
  text, the places file, the findings, the build fingerprint, and the new
  `clearance.json`.

No path file changed (Lock Haven has no trunk roads).

Seen in game (the smoke copy, `local/shots/lh-g25-smoke/`): a new game starts with no
fault; the Pay 'n' Spray, house garage, police and hospital places put the player on
the ground, the Pay 'n' Spray place in front of the bay door facing it
(`place_pay_n_spray_4.png`); a Burger Shot is walked into (area 10, building pool
11,706 of 18,000).

Built once more after the last rules (boats beside decks, no garage footprint for a
hotel, fronts over a lowered door; 2026-12-03): 3,205 of 3,219 files are the same as
in the build before, and 14 differ, 13 tile models and `terrain.col`, each the same
size as before. They are the boards and awnings of businesses whose street door is
drawn below the floor. Seen in game (`local/shots/lh-lowfronts/`, cameras only, no
fault): a recreation centre's name board and awning now sit directly over its street
door, two storeys under the shop-window floor (`low3_front.png`). The script and the
places file are byte for byte the same, so the walk-in test was not repeated.

On the 0.8.0 Cork build, before the rules, the same test lists show the owner's
reports (`local/shots/cork-pt56-before/`, `cork-pt1-before/`): a parked car at (120.0,
591.0) inside the Shandon spray bay; busted beside the police station, the player
comes back at (-92.3, 228.7), report 175's spot, and the walk task does not move him
for 8 seconds; parapet blocks and rail ends stand in the junction at report 176 with
cars jammed against them, and rails run across the junction at report 182.
## Cork at generator 25: the night's last build

A second full build of Cork, from a frozen copy of the code at commit 7b406a4, with the
three rules the first full build forced (boats beside decks, no garage footprint for a
hotel, fronts over a lowered door) and the respect total tried above. 6,034 seconds.

Compared file by file with the first full build: of 2,826 files 2,749 are byte for byte
the same, 77 changed, two are gone (the door and shell models of the hotel's garage)
and none is new. Changed: 62 tile models and `terrain.col` (boards and awnings moved
down to street doors, the hotel's outbuilding with its own walls again), the garage pad
files, two kit files, one object file and the road sign files, the script, the places
file, the findings, `clearance.json` and the build fingerprint. The changed files were
not traced one by one.

From the build's own reports:

- `clearance.json`: 13 parked vehicles left out of 456 (twelve lot and dealer cars and
  one hidden pickup vehicle), none of them a boat; three restart points and 15 places
  moved; nothing left clashing. The game's log counts 443 car generators.
- All 30 boats are in: the 26 at piers lie with their middle 2 to 7 m from the nearest
  deck; the other four are at boat places with no drawn deck.
- `railaudit.py`: 0 pieces in a carriageway, as on the first full build.

Seen in game (the smoke copy, four unattended runs, no fault;
`local/shots/cork-final-respect/`, `cork-final-start/`, `cork-final-piers/`,
`cork-final-cams/`):

- Boats float beside the decks at the three piers looked at, none through the boards:
  four at (908, 23), four at (2110, 337), five at (1964, 417) (`pier1_low.png`,
  `pier3_above.png`). One listed boat, a Reefer at (912, 18), was not there in this
  run; not followed up.
- The 24/7 at (-204, 359): its awning is over the street door (`shop247_front.png`).
  Its board is still on the roof edge, at the top of a tall building
  (`shop247_wide.png`). Read from the code, not measured on this building: the wall
  between that door and the band over it has less than the 0.6 m a board needs, and a
  board with no room goes to the roof edge, as on any low wall. So the rule moves the
  awning everywhere and the board only where the wall over the door has room (as on
  Lock Haven's recreation centre, below). A board for a street door under a tall wall
  is the owner's to decide (a smaller board over the awning, or a sign that sticks out
  from the wall).
- The outbuilding beside the hotel, at (548, -84), has its own walls and door again,
  no garage door and no driveway (`shell_hotel_a.png`, `shell_hotel_b.png`).
- A house garage with its driveway and its house's colours, and report 176's
  junction, are as on the first full build (`d_1c7247_tagged_in.png`, `r176.png`).
- A new game, then the walk into the Burger Shot at (332, 11): inside, no fault
  (`bs5_inside.png`).
- The "Respect - Lost" box is still there at a new game (above).

One difference between this build and the code as committed after it: the build's
script sets the mission respect total (one instruction in MAIN), and the code no longer
does on a map without missions. Nothing else differs.
