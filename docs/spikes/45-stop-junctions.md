# Spike 45: stop junctions, and light timing without a light

Date: 2026-11-27. Map: Lock Haven. **Offline only**: no game launch, no install, no
plugin build, no full map build (the owner was playing in the work copy). Words used:
**read** (gta-reversed as documentation, the user's own install read-only), **measured**
(offline scripts on the captured `d41c` layers and the user's files), **inferred** (my
reasoning), **untested** (needs the game).

Later note: this result was offline only. Spike 62 (`docs/spikes/62-six-maps.md`) saw cars
flowing (7, 5 and 7 within 40 m at three samples) at one four-way stop junction on Lock
Haven; it did not check the timing or other junctions.

Owner's play-test: unsignalled four-way junctions have no stop signs, and traffic
breaks down there because the cars follow no pattern. Owner's decision: "use the light
timing without a light, at 4 way stop signs. This hack should work."

## Result in short

| Task | State | Lock Haven (d41c layers, re-planned) |
|---|---|---|
| 1 Stop signs where none are mapped | **done**, untested in game | 59 all-way stops (58 by rule, 1 mapped), 23 more left out by the control cap; minor-road stops on 132 approaches at 110 junctions; control posts 127 -> 331 |
| 2 Light timing without a light | **done**, untested in game | 235 approaches timed, lit navi nodes 60 -> 295; both phases at all 59 junctions; no light lost, no limit near |
| 3 Measure | **done** | below |

## 1. What the stock game does (read, not seen)

**Path data.** Each vehicle link has one navi node (14 bytes; docs/research/path-nodes-format.md).
Its flags hold the light: bits 16-17 the phase (0 none, 1 "north-south" =
`LightForCars1`, 2 "west-east" = `LightForCars2`), bit 14 the direction (set: the light
stops traffic arriving at the owner end, the lower node id). The other navi bits are
width, lane counts and the train-crossing bit 18; bits 15 and 19-31 are unused. The
node flags have traffic level, roadblocks, boats, emergency-only, highway bits and spawn
probability. **There is no give-way or priority field anywhere in the path format.**

**Stock encoding (measured, the user's `gta3.img`, read-only).** 1,689 lit navi nodes
(823 phase 1, 866 phase 2) and 1,606 traffic-light objects (`MTraffic1-4`,
`trafficlight1`, `CJ_TRAFFIC_LIGHT3-5`, `GAY_TRAFFIC_LIGHT` in the text and stream
IPLs). The phase is the light-object orientation rule applied to the link direction
(1,685 of 1,689; `test_stock_light_phase_follows_the_game_orientation_rule`, run again
today against the install: passes). Only 6 stock lit navi nodes have no light object
within 50 m (all in one place in Las Venturas, around (1780..2080, 825..860)), so
Rockstar almost always paired them; whether those 6 are a timing-only spot or a light
baked into a larger model was not checked.

**How a car obeys it** (gta-reversed `CTrafficLights::ShouldCarStopForLight`, read only).
For the car's current and next link (and, for physics cars, its previous link) the
function reads the navi node: if it has a phase and the direction bit matches the
car's route, and the phase's light is not green, the car must stop while it is within
12 m before the navi node along its direction (6 m for the previous link). It returns
"go" only on green: **amber counts as red.** The caller found in gta-reversed is
`CCarCtrl::SlowCarOnRailsDownForTrafficAndLights` (cars on rails: speed set to 0, "reason
to stop"). That list is incomplete: gta-reversed leaves many CCarCtrl functions as
`plugin::Call` stubs; the `STATUS_PHYSICS` branch inside the function shows physics cars
use it too, and spike 8 saw cars wait on red in game.

**No light object is needed.** Nothing in the stop test, the path loader or the timer
looks at an object. The object side is visual only: `CEntity` calls
`CTrafficLights::DisplayActualLight` for light models to draw the colour, and
`IsMITrafficLight` is a model check in `Entity.cpp`. (Read; the in-game proof is check A
below.)

**The cycle** (read, `LightForCars1/2`, `LightForPeds`). One global cycle on game time:
t = (ms / 2) mod 16384, a full cycle of 32.8 s, the same moment for every light on the
map. LA riots and the green-lights cheat make both car phases green.

| Game seconds in the cycle | Phase 1 cars | Phase 2 cars | Pedestrians |
|---|---|---|---|
| 0 - 10 | green | red | red |
| 10 - 12 | amber (stop) | red | red |
| 12 - 22 | red | green | red |
| 22 - 24 | red | amber (stop) | red |
| 24 - 30.8 | red | red | green |
| 30.8 - 32.8 | red | red | amber |

**The three-phase problem.** Cars of each road get 10 s green in 32.8 s. In the
pedestrian phase (24 - 32.8 s) every car approach is red: cars wait 8.8 s even with
nobody crossing. Pedestrians use it only on ped links flagged "crossing at a light"
(flag 3); our compiler gives that flag to a ped link that crosses a lit vehicle link,
so a ped crossing over a timed approach becomes a light crossing too. On Lock Haven the
generated ped graph crosses roads on only 2 link slots at all, and neither is at a timed
junction (measured), so this changes nothing there today.

## 2. What was built

**The decision** (`engine/src/saearth/generate/junctioncontrol.py`, new, pure). One
function, `decide`, used by both the sign planner and the path step:

- Mapped `highway=stop` / `give_way` nodes always win (as before: snapped to the
  junction within 30 m, the approach they stand on, `stop=all` every approach). New: a
  stop mapped on every approach is a mapped all-way stop; any other mapped sign at a
  junction keeps the all-way rule off it.
- `roadsign control all_way=mapped|equal|minor`. `equal`: every unsignalled junction
  with four or more road legs that all have the same class rank (classes from `major`
  and `minor`). `minor`: the same with minor classes only (was: any degree, any minor
  mix; no preset used it). **Three-way junctions are never all-way stops by rule**
  (decided: the through road of a T should flow; a mapped all-way T is kept and timed).
- Minor road onto a larger one: the `fallback` face on a minor-class approach where the
  top road is a `major` class, as before, now only when the top road passes through
  (two or more legs of its rank), so a main road ending at a side street signs nobody.
- Never at signalled junctions, roundabouts (`junction=roundabout|circular`), junctions
  with a motorway or motorway link, dual-carriageway legs (all-way test), boundary nodes
  and the 40 m edge band. Service roads and tracks are not legs and are never signed.
- Caps: a new `control=380` in `roadsign caps`. Rule all-way stops take **whole
  junctions** from what the mapped and minor-road signs leave, higher classes first, then
  by a hash of the node id; the rest stay unsigned and untimed (so the timing always
  has signs, except where a post finds no room).
- Regional: the neutral default keeps `all_way=mapped` (give way on the minor road);
  `ne-us-small-town` says `fallback=stop all_way=equal`.

**Signs** (`generate/roadsigns.py`, `_Planner.control()` only): places the decision's
posts in order mapped, minor-road stops, all-way stops. Post ids and placement as before.
`junctioncontrol` takes `RANK`, `SNAP_M` and `_poly_dist` from `roadsigns`.

**Timing** (`build/pipeline.py`, paths step): when the road-sign rules are loaded with
the `control` kind on and `roadsign control stop_timing=lights` (neutral default, so
every all-way stop gets it), every approach of every all-way stop is passed to the path
graph as a lit approach with no fixed phase. The compiler does what it does at a
signalled junction without a light model: the last link into the junction is cut to
16 m, its navi node gets the direction bit and a phase from `signals.assign_phases`
(roads grouped by axis, crossing roads alternate). No light object is placed.
This reverses, for all-way stops only and on the owner's instruction, the spike 12 rule
that a lit approach always has a lamp (there it was about signalled junctions: an
approach whose light finds no spot is left unlit). Signalled junctions keep that rule.
`stop_timing=none` leaves signs only. Minor-road stops onto a main road are signs only
(no give-way field exists); cars ignore them as they ignore every sign. Road signs off:
no timing (no car stops at a junction without a sign).

**Tests:** `engine/tests/test_junction_control.py` (equal four-way, mapped-only default,
`stop_timing=none`, three-way, service leg, signals, minor onto main, main road ending,
mapped wins, mapped all-way T, no control kind, determinism).

## 3. Numbers (measured, Lock Haven)

Method: the `d41c` layers pickle (`local/spikes/d41/d41c.pkl`) re-planned offline with
`roadsignglue.plan` on a copy of its kit space with the 641 d41c posts taken out, and the
paths recompiled with `terrain.path_graph` + `edgeglue.trim_paths` +
`pathnodes.compile_paths`. Both baselines reproduce the pickle exactly (the old code's
sign plan: same 641 posts at the same places; the old phases: byte-identical path
files), so the differences are the change. Scripts in `local/spikes/s45/` (not
committed): `measure45.py` (signs and paths; `roadsigns_before.py` is the sign code
before this change, `m45.json` the full output), `stocklights.py` (stock lit navi
nodes against stock light objects), `sigcheck.py` (all-way stops near mapped signals:
0 within 60 m), `z.py`, `why.py`:

    SAEARTH_LIBRARY=local/library python tools/dev.py py local/spikes/s45/measure45.py
        local/spikes/d41/d41c.pkl local/spikes/s45/roadsigns_before.py out.json

**Signs**

| | before | after (cap 380) | after, no control cap |
|---|---|---|---|
| All-way stop junctions | 0 | 59 (58 rule + 1 mapped T, Coudersport Pike / Mill Hill Road) | 82 |
| Left out by the control cap | | 23 junctions | |
| Minor-road stop approaches (decision) | about 136 | 132 at 110 junctions | 132 |
| Control posts placed | 127 (11 mapped, 116 rule) | 331 (11 mapped, 320 rule) | 408 |
| Control not placed (no room) | 22 | 46 | 61 |
| All-way junctions with fewer posts than approaches | | 13 (2 with none) | |
| All posts (cap 900) | 641 | 845 | 900 (cap hit) |
| Street names (cap 300) | 300 | 300 | 300 |
| Speed boards | 28 | 28 | **6** (crowded out) |

The uncapped run is why the control cap exists: control claims space and the total
early, and speed boards fell from 28 to 6. Building pool (inferred from d41c: 1,238
instances for 641 posts, 1.93 each): +204 posts is about +394 instances, about 11,400
of 13,000 (d41 logged 11,008), under the 12,000 flag. All 82 equal four-ways would want
about `control=480` and `total=1000` (about +200 more instances); that is the owner's call.

The 58 rule all-way stops kept are residential crossings (one with an unclassified leg);
57 have four legs, one five.

**Paths**

| | before | after |
|---|---|---|
| Timed approaches | 0 | 235 at 59 junctions |
| Lit navi nodes | 60 (28 phase 1, 32 phase 2) | 295 (145, 150) |
| Junctions with both phases | | 59 of 59 (none with one phase) |
| Lights lost (link lit at both ends) | 0 | 0 |
| Vehicle nodes | 5,123 | 5,303 |
| Navi nodes / most in one file (limit 1,024) | 5,348 / 419 | 5,528 / 423 |
| Most nodes in one file | 1,335 | 1,339 |
| Ped link slots flagged as light crossings | 0 | 0 |
| Limit problems | none | none |

## 4. Risks

- **Cars wait at an empty junction** (inferred from the cycle). An approach is not green
  for 22.8 s of every 32.8 s; a car arriving at a random moment waits 7.9 s on average
  and up to 22.8 s, also with no other car in sight. On a street of all-way stops a block
  apart, every light switches at the same moment on the whole map, so a car can meet red
  at each one. This is the price of the hack.
- **Pedestrian phase**: 8.8 s in every cycle all car approaches are red with no reason
  visible; on Lock Haven no ped crossing uses it.
- **Stopping point**: the navi node is the middle of the 16 m stop link, about 8 m
  before the junction node, so cars stop 8 to 20 m before the junction centre. Where the
  last leg is shorter (several legs are 5 to 8 m, cut by crossing nodes) the window
  reaches into the previous link; the car should still stop on its next-link check
  (read), but it may stop further back. Untested.
- **No deadlock from the lights themselves** (they are timed, not sensing), but a queue
  longer than the block can reach the junction behind (short blocks are 50 to 120 m).
- **Signs short**: 13 timed junctions have fewer posts than approaches (2 none); cars
  there stop with no sign on some approaches.
- **Cap**: 23 equal four-ways stay as before (no sign, no pattern).
- **Regional preset**: `building_preset` defaults to `ne-us-small-town`, and no recipe
  sets another (Cork included; Cochem has no recipe here). A European map built without
  `--building-preset` gets US all-way stops and their timing too. Picking its preset is
  the owner's call; the neutral default has `all_way=mapped`.
- **gta-reversed is incomplete**: the physics-car caller is not reversed. Spike 8 is the
  in-game evidence that cars stop for path-data lights; it always had light objects.

## 5. In-game checks wanted (untested)

Needs a new build with the spike 41 flags (`local/spikes/d41/build.sh`) after the
owner's session. Coordinates are game x, y, z (the junction node; z of the path node).
Watch each for 3 minutes from the corner, on foot, at normal time speed:

| | Junction | x, y, z | What to see |
|---|---|---|---|
| A | West Bald Eagle Street / South Fairview Street | -342.6, -545.6, 47.5 | four stop signs, no light; cars on one street go while the other waits, then swap; all wait about 9 s together; no car stuck after 3 min |
| B | North Highland Street / Center Street | -604.7, -324.5, 52.8 | as A |
| C | South Summit Street / Maple Street | -492.6, -735.7, 62.5 | as A |
| D (control) | West Bald Eagle Street / South Highland Street | -421.5, -575.1, 57.6 | left unsigned and untimed by the cap, about 85 m from A on the same street: compare the flow and any jam |

Also: where cars stop (behind the sign or past it), and one car arriving alone at a red
(does it wait the full red). If A to C work, raising the cap to all 82 junctions is a
one-line preset change.
