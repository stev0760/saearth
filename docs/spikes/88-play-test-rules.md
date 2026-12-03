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
