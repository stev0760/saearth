# Spike 118: terrain missions and the night's fixes, in game

Date: 2026-12-27. Two rounds of unattended, muted runs on the smoke work copy, on the
test maps Lock Haven and Durango (`docs/test-places.md`), built from a frozen copy of the
code into a private library. Round one ("night2", 23 runs) ran on the foundation build;
round two ("night3", 29 runs) on the build with all four terrain families and the story
polish (commit 3cd7cc4). The desktop session was disconnected, so every run used the
plugin's silent sound stand-in (spike 117); nothing heard was tested.

**No crash and no FAULT line in any of the 52 runs.**

"Seen" below means a picture or a log line from a run. Everything listed under "Fixed
after" is merged and unit-tested but **not yet seen in game**; a third round is checking
it.

## Round one: gyms, the first two terrain missions, the Mountain West map

| item | verdict | detail |
|---|---|---|
| third gym | PASS (seen) | three rooms on the map, an instructor in each, the kick-boxing prompt in the third |
| manhunt | PASS as a mission | defects below |
| dirt race | PASS as a mission | defects below |
| gym daily cap release (first fix) | FAIL (seen) | the stock machines store the cap with month -1, so a rule comparing months never released it |
| Mountain West: downtown, houses, ridges | PASS (seen) | |
| Mountain West: river | FAIL (seen) | the river sat in a trench below its banks |

Defects seen in round one:

- D1: the mission clock's label was the whole objective sentence.
- D2: the dirt race clock asked for more than a good run can do.
- D3: the dirt race ran along a paved campus footpath with walkers on it; hitting one
  gave wanted stars.
- D4: the camp fire burned out after 42 to 58 s.
- D6: camp props floated 0.3 to 0.4 m above the ground.
- The search-area blip did not read as an area.
- The opening help boxes showed over mission screens.

## Round two: every terrain template

| template | verdict | detail |
|---|---|---|
| boat race | PASS | boat floats and stays anchored; checkpoints at the water's surface; time-out and leave fails seen; pass pays and the boat stays |
| boat run | PASS | package gives stars; stepping ashore is allowed; crew at the landing; pass pays |
| field burn | PASS | a Molotov bursting at a stack counts; men come across the field, reinforcements at half; cleanup complete on pass, fail, death and bust |
| hunted | PASS | pistol handed over; hunters spawn off screen and walk in through the trees; cleanup clean |
| camp raid | PASS | rifle handed over; crew round the fire with lookouts; stash and bag read well; flank men come back |
| dead drops | PASS | bags appear one at a time; time-out cleans up |
| downhill, Lock Haven | FAIL as playable | the machinery works (ride up, clock at the top, checkpoints, pass), but see H2 to H4 |
| downhill, Durango | PARTLY SHOWN | ride up and top seen; the run down was not ridden (the harness's forced turn threw the rider) |
| field rally | PASS as a mission | laps, checkpoints and time-out seen; the pass was not reached |

Defects seen in round two:

- B1 (medium-high): Enter does nothing while swimming beside the mission boat. The only
  way aboard from the water is the stock climb (Jump facing the hull), and nothing says
  so.
- B2 (medium): the boat run gives the player no weapon; four shotguns at the landing
  killed him in about a second.
- B3 (low): on the water only a helicopter came, and the wanted level fell by itself.
- B4 (low): the speedboat does 29 to 33 m/s against an 18 m/s rule, so the race clock
  is slack.
- F1: hay stacks floated 0.8 m. Cause found (also the cause of D6): the game's
  CREATE_OBJECT already lifts an object by its base (read in gta-reversed,
  `ObjectCommands.cpp`), and the generated script added the same lift again. The
  measured floats equal the table's lifts.
- F2 (low-medium): a burning stack reads weakly by day.
- F3 (low): the catch radius around a stack is tight for long throws.
- F4 (medium): a contact's start marker sat on a house-for-sale pickup, so the purchase
  prompt showed through the briefing.
- W2 and C1 (medium-high, one cause): the launcher starts a contact's mission whenever
  the player stands on the marker. A bust respawn on the marker restarts the mission at
  once; a delivery point on the giving contact's marker starts his next mission over the
  pass screen.
- C2 (medium): walkers stroll through the mission camp.
- H2 (medium): the downhill clock needed 13.8 m/s against the template's own 12 m/s.
- H3 (medium): walkers on a paved footpath threw the rider twice (D3 again).
- H4 (low-medium): two checkpoints 30 m apart in a straight line and 200 m apart along
  the trail invite cutting the loop; the last 1.6 km was almost flat.
- R1 (medium): the long clock label ran into the lap counter; the counter shows no lap
  total.
- R2 (medium): the rally clock needed 17.8 m/s against a 16 m/s cap.
- W1 (medium): on a map with a shallow river the story generator made boat missions
  that the build then left out, silently.
- Nits: a contact says "come by when you want more" on his last mission; dead drops
  shows no bag counter.

Not shown in either round: any wreck fail (the harness cannot damage a vehicle), the
field-burn bust with the men out, the field rally pass, the Durango run down, a climb
under real steering, and anything heard.

## Fixed after (merged, unit-tested, not yet seen in game)

- Gym cap: the guard ignores the month; any day other than the stored one releases it.
- D1, R1 (label): every mission clock uses the short stock label "Time".
- D2: one fairness rule for course clocks (a first-time pace and a good-run pace per
  vehicle and ground; no difficulty row asks for more than the good run).
- D3, H3: paved footpaths, sidewalks and campus or park paths are not trail; walkers and
  traffic are off during a vehicle course and restored after it.
- D6, F1: the double lift is gone for props and bales.
- D4: the camp fire is lit when the player is near and relit if it goes out. Why it
  burns out is not known; this is a workaround.
- The search-area objective says to search the woods around the marker.
- The opening help boxes wait until no mission is running or showing its result.
- River: a river's reaches are fitted to the ground so it no longer sits in a trench;
  trees keep 30 m from a river.

Still open from round two when this note was written, with fixes in work: B1, B2, B4,
C1/W2, C2, F2 to F4, H2 (to be confirmed under the new clock rule), H4, R1 (lap total),
R2, W1 and the two nits.

## Harness notes for the next tester

- `key <letter>` writes codes the game ignores: `pad 16` accelerates, `pad 14` jumps.
- `walk` stops once the player is swimming.
- `drive` forces speed and turning: it throws bike riders on U-turns, cannot test a
  climb, and needs at least two points a line.
- Camera lines in a shot list take plain numbers only.
- To start mission k in a test run: set the passed flags of the earlier missions and
  stand on the contact's marker.
