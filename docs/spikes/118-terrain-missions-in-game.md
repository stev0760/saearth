# Spike 118: terrain missions and the night's fixes, in game

Date: 2026-12-27. Two rounds of unattended, muted runs on the smoke work copy, on the
test maps Lock Haven and Durango (`docs/test-places.md`), built from a frozen copy of the
code into a private library. Round one ("night2", 23 runs) ran on the foundation build;
round two ("night3", 29 runs) on the build with all four terrain families and the story
polish (commit 3cd7cc4). The desktop session was disconnected, so every run used the
plugin's silent sound stand-in (spike 117); nothing heard was tested.

**No crash and no FAULT line in any of the 52 runs.**

"Seen" below means a picture or a log line from a run. Everything listed under "Fixed
after" was merged and unit-tested when rounds one and two ended; rounds three and four,
further down, say what was then seen in game.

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

## Round three ("night4", 22 runs, commit a3f90db): the first fixes, seen

No crash, no FAULT line.

| item | verdict | detail |
|---|---|---|
| gym daily cap, day-only release | PASS (seen) | a cap the machine wrote itself was refused on day 1, released on day 2, and the bike engaged again |
| clock label | PASS (seen) | the short "TIME" on dead drops, dirt race, both downhills, boat race and field rally |
| fair clocks | PASS for the dirt race and the field rally (first rally pass seen) | the Durango downhill timed out about 20 s short at a 10.7 m/s average |
| no walkers or traffic on a course | PASS (seen) | both came back after the dirt-race pass |
| trail-only courses | FAIL on the Lock Haven downhill | its start, top and first checkpoints were still paved paths |
| props and hay bales on the ground | PASS (seen) | |
| camp fire stays lit | PASS (seen) | about six minutes |
| opening help boxes | PASS (seen) | none over a briefing, pass or fail screen |
| search-area text | PASS (seen) | |
| mountain river | FAIL (seen) | the water meets its banks, but a dry bar crosses it at every step between levels, and one bank is a bare cut 8 to 14 m tall |
| riverside trees, third gym | PASS (seen) | |

New in round three: a contact's start marker half inside a block against a wall; the
next contact's help box over "MISSION PASSED!"; a low cloud band showing as a flat milky
wall on a hillside (cause inferred, not looked into); a course finish in a back yard.

## Round four ("night5", 14 runs, commit 9a1aeb0): the second fixes, seen

Stopped early: the owner came back to the machine and closed the game. No crash, no
FAULT line.

| item | verdict | detail |
|---|---|---|
| launcher hold after a pass on the marker | PASS (seen) | the outro showed, nothing started for 15 s; off 8 m and back, the next mission started |
| launcher hold after a bust respawn on a marker | PASS (seen) | the death case was not shown |
| ordinary starts | PASS (seen) | each walk-up started within 0.75 s |
| boarding a boat from the water | PASS with the keyboard (seen) | help box on the first swim; nothing from 10 m; at the wheel from 4 m; a gamepad press was not shown |
| lap counter, bag counter | PASS (seen) | TIME, LAP n and TOTAL LAPS on separate lines; BAGS LEFT counts down and goes |
| no walkers in the camp | PASS for camp raid and hunted (seen) | manhunt not shown |
| boat run fight | PASS, partial | rifle handed over; crew visible, turned at about 35 m; CJ survived the landing and 25 s against three Uzis; the harness cannot aim |
| no boat missions on a shallow river | PASS (seen) | none in six stories; 27 missions compiled, none left out |
| marker clear of the for-sale pickup | PASS (seen) | no purchase prompt in the briefing |
| clocks | boat race tight but passable, Lock Haven downhill passed, Durango rally projected to pass | the Durango dirt race is projected to fail by 15 to 20 s at the harness's pace (before the bend allowance) |
| downhill checkpoints | PASS | no loop to cut; the run ends where the drop ends |
| field burn | PASS (best effort) | bursts within 6 m count; fire spreads normally after the mission |
| regression sweep | PASS for gym, shop, Pay 'n' Spray | vending machine not shown |

New in round four:

- A long story compiled 26 of 27 missions: a barber mission was left out for want of a
  barber door, which the generator should have replaced before the build.
- On crew missions with a far delivery point, walkers stay off the whole town during
  the drive back.
- Something solid on the river killed the player in the race boat at speed; not
  identified.
- The boat help text says "the enter vehicle key" instead of naming the key.

## Merged after round four, not seen in game

- Lone woods paths and unpaved surfaces drawn as dirt, under the one rule the terrain
  finder uses for "trail".
- Standing room for start markers and on-foot points; course finishes on open ground.
- The new-contact help box waits after a mission.
- A burning stack with five fires and stock smoke.
- Camps kept 30 m from mapped paths; ambient walkers cleared once before the crew.
- A bend allowance in the course clock.
- Rivers: a sloped strip of water where two levels meet, banks graded back, bank and
  rock textures on steep banks, rock-textured retaining faces on rock cuts.

Still not shown in any round: a wreck fail, the gamepad press for boarding, manhunt
without walkers, the Durango downhill pass, and anything heard.

## Round five ("night6", 15 runs, commit adcb071): the last merged fixes, seen

No crash, no FAULT line. Both maps rebuilt in full (terrain finder 8, story
generator 11).

| item | verdict | detail |
|---|---|---|
| mountain river: water through every level step | PASS (seen) | no dry bar at the four steps looked at; a swimmer rides the sloped strip; a dinghy stayed afloat up and down it at a forced speed |
| mountain river: banks | PASS (seen) | about 1 in 1.5 to 1 in 2.2; the cut under a road is drawn as rock |
| mountain river: one river to the eye | PASS, one exception | the known dry row in a very narrow stretch reads as a ford, 10 to 20 m |
| wide river: rapids, rock cut, riverside trees, boats afloat | PASS (seen) | no pale triangles; a thin concrete strip remains on the verge below the road |
| downhill drawn as dirt | PASS (seen) | brown track from the top to the streets; passed |
| lone woods paths as dirt, campus paths paved | PASS (seen) | a campus path through woods stays paved, as the rule intends |
| downhill clock with the bend allowance | PASS by 31.5 s (seen) | 3,333 m, 31 bends, 375 s |
| dirt race clock on a long course | FAIL by about 17 s at 11 m/s (seen) | 4,025 m, 10 bends, 360 s; the shorter course on the other map passed by only 2 s |
| contact marker with standing room | PASS (seen) | moved 2 m onto open ground, reached from two sides |
| course finish on open ground | PASS (seen) | |
| new-contact help box after a contact's last mission | NOT SHOWN | a box came 6 to 8 s after the pass and never over it, but always one of the opening boxes; the new-contact text never appeared in 18 to 42 s |
| burning stacks | PASS (seen) | smoke clear from 55 m, still burning at 60 s, nothing left after pass or fail; frame rate unchanged at the limiter's cap with two stacks alight |
| camps away from paths, no civilians | PASS (seen) | camp raid, hunted and manhunt; the manhunt was played to a pass |
| vending machine with the keyboard | PASS (seen) | |
| walkers during the drive back | PASS (seen) | |
| an early mission start to pass | PASS (seen) | |
| haircut errand | FAIL | four of eight long stories on one map compile 26 of 27 missions |

Open after round five:

- The player is killed at once in the race boat at about 22 m/s on open water, at a
  different spot each time, only inside the mission; the same lines outside the mission
  were survived. Cause not found; it needs a drive by hand.
- The haircut errand is left out when the build's entrance rule replaces the barber the
  story generator chose; the generator does not apply that rule.
- The dirt race clock on a long course with few sharp bends.
- The new-contact help box queues behind the opening boxes.
- A one-star wanted level picked up in the woods on the manhunt stays after the pass.
- Text: one early mission calls its item a bag, then a box of parts, then a bag; one
  outro asks for money right after the pay.
