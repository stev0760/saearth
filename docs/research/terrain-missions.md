# Terrain missions: the map's own ground in the story

Story generator 7 (2026-12-27). Missions that use what a map's ground offers (woods, a
track network, high ground, water) instead of only its streets and story places. This
note is the guide for adding more: the feature kinds, how a template asks for them,
the mission primitives, and what was not verified in game.

## The feature kinds

`saearth.generate.story_terrain` finds them from the map's cached data (elevation,
mapped woods plus the land cover's tree cover, the road graph with its tracks and
paths, footprints, mapped water, farmland) on a 12.5 m grid, and keeps them in the
map's model folder as `story_terrain.json` (stable ids `<kind>:<x>_<y>`). The story
generator finds them first when a map has none. Front doors: `scan_story_terrain` and
`list_story_terrain` (MCP and RPC), `saearth story terrain-scan <map>` and
`saearth story terrain <map> [--kind K] [--points]` (CLI).

Every number is in `data/story/terrain.json`; a feature is listed only when it meets
all of its kind's numbers. Nothing within 120 m of the core's edge is used. A map's
layer is kept until `FINDER_VERSION` (`story_terrain.py`) changes: after changing the
finder's rules or numbers, bump it (or run `scan_story_terrain` again) so kept layers
are found again. A camp is listed with its street only when the straight walk in from
that street crosses no water, building or ground steeper than the woods' slope limit.

| kind | what a template gets | listed when (main numbers) |
|---|---|---|
| `woods` | area, box, relief; `interior` (up to 24 points deep in the trees, x y z); `edges` (where a street or track meets the trees, road class, walk to the nearest interior point); `camps` (a centre and 6 to 8 hiding places 28 m apart within 160 m, the nearest street edge and the walk in) | 25 ha or more; 10 or more interior points 45 m in from the edge, 120 m from streets, 100 m from buildings, slope 24 deg or less; a road or track within 50 m of the trees; at least one camp |
| `clearing` | centre, height, area, flat radius, the wood it is in, the nearest street/track/path and the walk | 600 to 25,000 m2 of open ground at 10 deg or less, 55 % of the ground within 75 m wooded, 120 m from buildings, 80 m from streets, reached on foot within 450 m; at most 24 |
| `high_ground` | summit, height, prominence, wooded or not, nearest street with the drop to it, nearest track or path | the map's relief 90 m or more; highest within 300 m, 70 m over the lowest within 900 m, slope 22 deg or less, 700 m apart, at most 8 |
| `steep` | the steepest point, area, max slope, top and bottom height | 30 deg or steeper over 2 ha; at most 12 |
| `offroad` | ordered `points` (x y z every 25 m) from where a street meets the tracks, length, climb, descent, max grade, wooded share, whether it ends at a street | tracks, bridleways, paths and unpaved roads; 1.4 km or more (cut at 4.2 km); a quarter or less of its points within 40 m of a building; no grade over 0.45; no water; at most 6 that share little track |
| `water` | body id and kind, area, length and width, `course` (the ordered middle line every 50 m), `shore` (street or track points, each with a `launch` point afloat) | mapped water that stays 8 m from every bank over 4 ha and 600 m of length; a road (not a bridge) within 60 m of navigable water; at most 6 |
| `fields` | centre, area, span, mean slope, the nearest street or track | mapped farmland and meadows of 4 ha or more, mean slope 8 deg or less, a road within 150 m; at most 16 |

What the finder returned on the cached maps (scan of 2026-12-27, story terrain finder 1):

| map | woods | clearing | high_ground | steep | offroad | water | fields | relief m |
|---|---|---|---|---|---|---|---|---|
| Lock Haven | 4 | 23 | 8 | 7 | 2 | 5 | 4 | 376 |
| Bellefonte | 6 | 24 | 8 | 8 | 1 | 0 | 5 | 346 |
| Cochem | 2 | 24 | 8 | 12 | 6 | 2 | 15 | 341 |
| Kiruna | 1 | 24 | 2 | 0 | 3 | 0 | 0 | 251 |
| Astoria | 1 | 2 | 5 | 1 | 1 | 1 | 0 | 191 |
| York | 1 | 9 | 5 | 0 | 1 | 0 | 0 | 202 |
| Nafplio | 1 | 7 | 7 | 6 | 1 | 1 | 3 | 293 |

The sea is not `water` (it comes from another source and is not in the water bodies):
Astoria's estuary and Nafplio's bay count only their mapped inland water. Clearings hit
their cap of 24 on most maps: the rule is loose and should be tightened before a
template leans on it.

## How a template asks for terrain, and the variety rule

A template's entry in `data/story/templates.json` names what it needs:
`"terrain": {"woods": 1}` (kind: how many features). The generator offers it only on
a map whose layer has that many (`story.offered`); on a map without them it is not
tried at all, so the stories of maps without terrain are byte for byte what generator 6
made (`tests/test_story_snapshot.py`; the compiled blocks of the old templates were
checked identical too).

Terrain templates are not ranked with the others. The variety rule (`variety` in
`data/story/terrain.json`) makes a story once without them, then gives 20 % of the
story's planned missions (at least 1, at most 4, each template at most twice) to them:
never in the first quarter of the story, never the finale, a gang mission, or a slot
whose contact has a gang mission after it (that one would be pushed out); repeats of a
template first, then a contact whose persona `prefers` the terrain template, one a
contact where it can be. The story is made again with those slots forced; a slot that
still pushes a gang mission or the finale out is given up. Recruiting, the required
route and the finale are worked out after, as before (`test_story_terrain.py` checks
them).

Personas that prefer them: `manhunt` the cop, the farmer (country) and the trainer or
scout (jock); `dirt_race` the mechanic or foreman (blue collar), the bookie (gambler)
and the jock.

## Adding a template

Four places, none shared with another template's lines:

1. `data/story/templates.json`: one entry in `templates` (`id`, `template`, `terrain`,
   `needs` in words, `titles`, `lines`). Difficulty numbers it needs go into every row
   of `difficulty.rows` (a key missing from row 0 fails).
2. `data/story/personas.json`: its briefings under `mission.<id>` of the `default`
   persona, and of the personas that should give it (add the id to their `prefers`).
3. A builder in a module of `engine/src/saearth/generate/story_templates/` (a new module
   for a new family; every module there is imported in name order):

```python
from saearth.generate.story_templates import kit, register

@register("boat_run")
def boat_run(ctx, t, home, blanks, key, step):
    waters = [w for w in ctx.terrain("water") if w["id"] not in ctx.used_terrain]
    if not waters:
        return "no navigable water with a road to it"   # skipped for this contact
    w = kit.pick(waters, key, "water")
    ctx.used_terrain.add(w["id"])
    fills = {**blanks}
    return {
        "reward": {"money": kit.money(w["length_m"], step, 300)},
        "objectives": [...],            # the mission document's objectives
        "_blanks": fills,
    }
```

4. `saearth.scm.storymissions`: the id in `TEMPLATES` and its radar icon in `ICONS`.

Write the lines by `docs/story-writing.md`. Run `python tools/dev.py test
tests/test_story_structure.py tests/test_story_terrain.py`.

## The primitives

Added to the mission document and the compiler (`saearth.scm.storymissions`), each with
validation and plain-word problems. Opcode parameter counts are the tool's table
(`scm/opcodes.py`); every one was also found in the stock `main.scm` with that count
(survey of 2026-12-27: CREATE_CHECKPOINT 98 uses, 9 parameters, types 0 normal and 1
finish, radius 6.0 the most common; START_SCRIPT_FIRE 266 uses, propagation 0 and size
1 to 3 the most common; CHANGE_BLIP_SCALE 266; SET_CHAR_ACCURACY 677; TASK_STAND_STILL
107; HAS_CHAR_BEEN_DAMAGED_BY_CHAR 197; IS_CHAR_IN_CAR 856; CREATE_OBJECT 526;
REQUEST_COLLISION 73).

- **`get_vehicle`** `{"vehicle": {"model", "at", "heading"}, "leave_s", "warn_text",
  "left_text", "wrecked_text"}`: a coordinate blip until the player is 150 m away, then
  REQUEST_COLLISION, the model loaded, CREATE_CAR, a friend-coloured blip; passes when
  IS_CHAR_IN_CAR. With `leave_s` the vehicle is kept for the rest of the mission: off
  it, the warning prints and a clock starts (GET_GAME_TIMER); back on resets it; past
  `leave_s`, or wrecked (IS_CAR_DEAD) at any time, the mission fails with its own line.
  Cannot: put a boat afloat (the point is settled as a car on land; a boat template
  must check its launch point against the built water with `boatwater.floats` first),
  pick another vehicle of a class, or end the "keep" before the mission ends.
- **`course`** `{"points": 2..40, "radius", "in_vehicle", "seconds"}`: one stock race
  checkpoint at a time (CREATE_CHECKPOINT type 0 with an arrow at the next point, type
  1 on the last; DELETE_CHECKPOINT when reached and in the cleanup if live) and a blip.
  `seconds` times the course from its own start with the on-screen clock; out of time
  goes to the mission's time-out line (`time_out_text`). Cannot: show the checkpoint
  count, run rivals, or be used with a mission time limit.
- **`hunt`** `{"area": {"at", "radius"}, "targets_at": 1..8, "enemies", "accuracy",
  "reveal_m", "notice_m"}`: one big blip on the area (CHANGE_BLIP_SCALE 3) instead of a
  blip a man; the crew is made once the player is 120 m outside the area, armed,
  standing still (TASK_STAND_STILL), with their aim (SET_CHAR_ACCURACY); a man is
  blipped when the player is `reveal_m` from his spot; when the player is `notice_m`
  from one, or one is hurt (HAS_CHAR_BEEN_DAMAGED_BY_CHAR) or dead, all turn on him
  (TASK_KILL_CHAR_ON_FOOT) and are all blipped. Passes when all are dead. Cannot: chase
  the player from the start with cover (`notice_m` 0 sends them straight at him,
  no flanking), patrol, or come as reinforcements; SA has no radar area, so the
  "search area" is a scaled-up point blip.
- **`props`** (mission level, up to 8) `{"prop": crate | metal_crate | woodpile | chair
  | fire, "at", "heading", "objective"}`: put down when objective k starts (CREATE_OBJECT,
  SET_OBJECT_HEADING, FREEZE_OBJECT_POSITION, lifted by the model's lowest point) or a
  small script fire that does not spread (START_SCRIPT_FIRE size 1); taken away in the
  cleanup only if made (DELETE_OBJECT, REMOVE_SCRIPT_FIRE). The table of stock objects
  is `storymissions.PROPS` (the stock game has no tent). Cannot: be picked up, burned or
  used as a target, or be any stock object not in the table.
- **Fail lines**: a vehicle left or wrecked and `time_out_text` print their own line
  before the stock "MISSION FAILED!".
- **Settling**: every new point (the vehicle, checkpoints, the men's spots, props) is in
  `placed_points` and `reach_points`, so the build's `MissionPoints.settle` keeps it
  clear of drawn solids and, new, of the colliding tree trunks of the forest stands
  (1.2 m from a trunk centre, 0.6 m for each point of a vehicle's box;
  `clearglue.Trunks`). The area centre is not settled (no one stands there).

## The two templates

- **`manhunt`** (woods): drive to where a street meets the trees, hunt the crew (3 to 6
  by the difficulty row; pistol, pistol, shotgun, rifle, rifle, AK-47; aim 25 to 50;
  they notice the player 20 to 45 m away) at one of the wood's camps 120 to 700 m in,
  with its fire, woodpile and crates; then walk back out to the same street point. No
  time limit. Reward by the distance rule with an extra 400.
- **`dirt_race`** (offroad): a Sanchez, or a quad on a course no steeper than 0.2 and
  mostly in the open, 50 m in from the street; checkpoints about 220 m apart (at most
  16) to the course's end; the course clock is the race rule at 13 m/s times the
  row's factor plus its margin; off the bike longer than 25 s (row 0) down to 10 s
  (row 5) fails. The player keeps the bike after. The forest stands keep their trees
  2.5 m beyond a track's half width (every vehicle road) and 1.5 m beyond a footpath's
  (`forest clear road=2.5 path=1.5` in every preset), so a wooded course has a lane;
  not seen in game.

## What was not verified without the game

Nothing here was run in game. Read and tested in code only: the compiled blocks walk
cleanly and their jumps land; opcode counts match the table and the stock script. Not
known until played: whether the stock checkpoint arrow and finish flag look right off
the road and at a height from the map's ground; whether peds made 120 m outside an area
in the woods stand on the ground (collision requested at the area's centre only);
whether TASK_STAND_STILL keeps them standing until the alert and how the alert reads;
whether a prop's lift puts it on the ground; whether a scaled blip reads as a search
area; whether the dirt time limits are fair; whether a script fire of size 1 under
trees spreads to nothing; whether pkgutil finds the template modules in the frozen
release (PyInstaller collects every `saearth` submodule; its importer supports
`iter_modules`, inferred).

## Further ideas (not built), and what each still needs

| idea | terrain | missing primitive |
|---|---|---|
| Hunted in the woods: reach the road while riflemen chase | woods (edges, interior) | pursuers that spawn behind the player and follow (a `hunt` with `notice_m` 0 comes close; needs a spawn-behind rule and a "reach this point" pass while they live) |
| Camp raid: guards, a stash to take or burn, reinforcements up the track | clearing, woods camps, offroad | a stash object to destroy or pick up (props cannot be targets), reinforcements arriving by car along a track (no "drive to" for a mission car) |
| Dead drops in the woods against the clock | woods interior | none: `collect` at interior points with a mission time limit; needs only the template |
| Downhill run from high ground into town | high_ground, roads | none for a bike (`get_vehicle` + `course`); a route from the summit down tracks to a street is a finder addition |
| Base jump from a high point onto a marked spot | high_ground | giving the parachute (a weapon give of the stock parachute) and a landing check on foot within a radius after a fall |
| Boat run, boat race on navigable water | water | a boat put afloat: `get_vehicle` settles as a car on land; the launch point must pass `boatwater.floats` against the built water in the build, and a boat must not be moved onto the bank by settling |
| Burning a rival's field | fields | fire as a target (start fires across a field, pass when they burn out or a count is met); props' fire cannot be the objective |
| Off-road rally over open ground | fields, high_ground | a course over open ground (the finder lists only track courses; "open ground a dirt bike can cross" was not built) |

## The high-ground family (2026-12-27, finder 2)

Module `story_templates/highground.py`, finder kind `descent`
(`story_terrain._descent`, numbers under `kinds.descent` of `data/story/terrain.json`).
`FINDER_VERSION` is 2: layers kept by finder 1 have no `descent` and are found again.
Two rows of the ideas table above are answered here: the downhill is built, the base
jump is not (below).

### `descent`: a way down into town

From each `high_ground` summit: the road points (streets, tracks, paths) within 1.5 km
of it and at most 150 m under it, the highest first, 100 m apart; for each, a node of
its own splitting its way, and a shortest-cost search over every way a bike rides
(tracks and paths cost their length, a street metre 2.5; motorways, trunks, steps and
tunnels never) to a street node in town (6 % of the ground within 100 m built on).
The ends with the most drop are tried in turn; a way is listed when it drops 150 m or
more over 1.2 to 4.5 km, at least half of it off the streets, never winning back more
than 15 m above its lowest point so far nor climbing a fifth of the drop in all, no
25 m stretch steeper than 0.5, every point inside the core, and no trail point in water
a cell in from its banks unless on a bridge (a street over water is taken as a bridge
the data did not mark). One way a summit, the most drop first, at most 6 that share
little of their ways.

The top is either reached by car (`access`: a street or a track joined to the streets
within 300 m, no more than 45 m up or down, a straight walk no steeper than 30 deg), or
(`climb`) joined to the ways a car reaches by the shortest way up, at most 2.5 km, no
25 m stretch steeper than 0.5, no water but on a bridge, as upward points. The way
down then costs five times as much on the way up (`retrace_cost`); when no run is
found so, it is searched again without, and a run that goes back down the way up for
more than a third of its points (within 15 m, `max_retrace_share`) is not listed. A road
point's car access is that of its way (a street or a track whose start a car reaches).
The 30 m elevation the build uses is the elevation read here: the grades are those of
the built ground, not of the real slope.

| map | descents | best: drop m, length m, trail m, top reached |
|---|---|---|
| Lock Haven | 1 | 309, 4143, 3167, ridden up 1205 m (+214 m, grade to 0.40); 29 % of it back down the way up |
| Durango | 2 | 306, 3838, 2964, ridden up 2336 m (+188 m, grade to 0.28), 20 % back down; 263, 4046, 3652, ridden up 2152 m (+253 m, grade to 0.41), 2 % back down |
| Cochem | 4 | 243 to 328 over 3.4 to 4.3 km, 61 to 89 % trail, all by car |
| Bellefonte | 0 | its ways down drop 121 m at most |

Lock Haven's two highest summits (522 and 527 m) carry only footpaths; no car gets
within 1.5 km above 357 m, so its one descent is ridden up first. With a 120 m drop
rule five more ways qualified (three on Lock Haven, one each on Durango and
Bellefonte), all at 4 to 5 % mean grade over 2.5 to 3 km and most of them half on
streets: a road ride, not a mountain mission, so the rule is 150.

### `downhill`

Terrain need `{"descent": 1}`; the top (or the foot of the way up) within 5 km of the
contact.

- **By car to the top**: objective 1 `get_vehicle`, a mountain bike (510, `mtbike`)
  25 m down the way from the top; the player drives up himself (the blip leads). 2:
  `course`, checkpoints about 180 m apart (at most 24) down the way to the finish in
  town, timed from its start.
- **Ridden up**: objective 1 `get_vehicle`, a dirt bike (468) 25 m up the way from where
  it leaves the streets. 2: `course` up, about 200 m apart (at most 14), no clock (the
  line says so). 3: the timed `course` down from the top.
- Why: a bicycle is the stock game's own downhill and makes the drop the engine, unlike
  the motor bikes of the dirt race; a pedal bike cannot climb 150 to 300 m at grades to
  0.5 in a fair time, so a top only a path reaches gets the dirt bike for both ways.
- Fails, each with its own line: the bike wrecked (any time), off the bike longer than
  30 s (row 0) down to 15 s (row 5), more forgiving than the dirt race because bikes
  throw the rider on steep ground; the clock out on the way down. Wasted and busted as
  every mission.
- Scales with the row: the clock (length at 8.5 m/s on the mountain bike, 12 on the
  dirt bike, times the row's factor plus its margin, by `kit.time`; the bicycle's
  factor never under 0.9, as pedalled it has no speed to spare: handling.cfg gives MTB
  140 against DIRTBIKE's 190) and the time off the bike. Reward by the distance rule (drive to the bike, the way up, the way down)
  plus 400.
- End: the finish is a street in town; the bike stays with the player (marked no longer
  needed); every checkpoint, blip and the clock go in the cleanup, which pass, fail,
  wasted and busted all run (`tests/test_story_highground.py`).
- Briefings: `default` (four), `smuggler` and `dj` (both prefer it), `blue_collar`,
  `jock`, `gambler` and `country`, so two downhills in one story rarely open alike.
- New format pieces: none. It uses `get_vehicle` and `course` as they were; a mission
  with two courses has two checkpoint handles, each deleted in the cleanup when live.

Not known until played: whether the stock bikes take the steepest stretches (to 0.48
down and 0.41 up on Durango, 0.40 both ways on Lock Haven); whether 8.5 m/s on the mountain bike and 12 on the dirt
bike are fair clocks; whether a checkpoint every 180 m on a switchback trail reads as a
line to follow or invites cutting across the slope; whether the mountain bike blip at a
top reached only by a track reads as "drive up here", and whether a car takes that
track (its grade is not checked: a top on a car's way counts as reached by car).

### The base jump: not built

The stock parachute cannot be opened from this ground. PLAYER_PARACHUTE (read from the
user's script.img with `saearth.scm.reader`, 2026-12-27) starts the freefall only while
the player is in the air, falling faster than 10 m/s and more than 20 m above the
ground (`IS_CHAR_IN_AIR`, `GET_CHAR_VELOCITY` z < -10, `GET_CHAR_HEIGHT_ABOVE_GROUND`
> 20, @434..507); only then does the fire button open the canopy (@2203..2379; 7608 not
1). Reaching 10 m/s takes about 5 m of fall, so the ground must fall away some 25 m
within the few metres a sprinting jump carries, and keep falling: a cliff of 70 deg or
more. The maps' ground is the 30 m elevation model, which has none: the largest drop
within 12.5 m is 17.9 m on Lock Haven, 17.2 on Bellefonte, 26.3 on Durango (one cell)
and 30.4 on Cochem (nine cells). Even a steady 61 deg slope (Cochem's steepest) is
not enough: a sprinting CJ (about 7.5 m/s, assumed) running off it is about 8 m above
the ground when he reaches 10 m/s, about 15 m if he jumps (about 4 m/s up, assumed),
short of the 20 (worked from the numbers, not tried in game). A base jump would need a launch the terrain does not give: a helicopter (a stock
Maverick) climbing over a marked field is the replacement, a different mission, left
to the owner.

For a later parachute mission, what was read: canopy 5 m/s forward against 5 m/s sink
with no stick (1:1), 1.5 m/s sink with the stick back (3.3:1); freefall capped at 30
m/s down, up to 32 m/s forward (tuning 6000..6024 from the user's start-up). Landing
faster than 10 m/s down kills. The build starts the stock script only when the map
has a parachute pickup (`build/glue/carried.py`); a mission that gives the parachute
must add it there, and be left out when the script is.
