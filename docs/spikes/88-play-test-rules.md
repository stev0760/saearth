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

Not done in game: recruiting a gang member with that respect (the game's own rule,
`CStats::FindMaxNumberOfGroupMembers`, gives two followers from 10), and the generated
takeover itself, which awards through the same lines of script. The other respect
rewards wait for the economy and difficulty tuning, as the owner said. The "Respect -
Lost" box at the start of a new game with gangs on is still not explained.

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

Not seen in game yet: a Cork build with these rules was running when this was
written. A new game on Lock Haven with the pad rule alone started with no fault.
