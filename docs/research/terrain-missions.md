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
| `crop` | the field's id, centre, area, long-axis heading; `stacks` (6 to 8 spots in walking order from the street); `access` (the street point and the walk in); `men` (2 to 4 road or track points the owner's men come from) | a crop field of the build's own farm layout (below) of 4 ha or more; spots 35 m apart within 240 m of the first, each 25 m in from every field edge, mapped barrier, power line, railway and ditch, 45 m from buildings, 15 m from roads, paths, water, trees, posts, woods and mapped areas that hold things, slope 8 deg or less; a street within 200 m with a clear walk in; men's points 110 to 300 m from the stacks, 80 m from the street point, with a clear run in; at most 12 |
| `field_course` | the field's id and use, the biome, `loop` (5 to 10 corners, x y z, the start first), its length, max grade, the heading at the start, `access` | a loop inside one crop, pasture or meadow field of the build's farm layout of 6 ha or more: every leg 18 m from every field edge, hedge, mapped barrier, power line, railway and ditch, 30 m from buildings, 10 m from roads, paths, water, trees, posts and woods, slope 10 deg or less, no turn sharper than 130 deg, legs of 40 m or more, 600 m or more round, grade 0.18 or less; a street within 220 m with a clear walk to the start; at most 8 |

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

`crop` and `field_course` (story terrain finder 2, `saearth.generate.story_fields`) come
from the fields the build itself lays out (`farmglue.plan_layout`: mapped farmland,
orchards and meadows and, by the biome, land-cover cropland and pasture), not from the
`fields` kind's mapped areas only, read the way the build reads them, with the build's
hedges (`farmglue.edges`), the kit's mapped barriers, power lines and posts, the props'
points and tree rows, railways and ditches, and mapped streams. A map whose build has no
farmland (switched off, or a biome without field rules) has none. Every field outline
counts as a fence, built or not, so a course never leaves its field; the walk in from
the street may climb a rail fence but never crosses a hedge, a mapped barrier, a ditch,
water or a building. Scan of 2026-12-27 (finder 2): Lock Haven 6 crop, 7 field_course;
Cochem 12, 8; Bellefonte 12, 8; Nafplio 7, 1; Durango 0, 4 (its fields are land-cover
pasture on the hills, no crop). On the two built maps (val2 Lock Haven and Durango)
every stack spot and every course leg was checked against what the build actually
placed (`kit.json`, `props.json`, the field fence pieces): nearest object 36 m from a
stack and 17 m from a leg.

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
and the jock.; `field_burn` the farmer, the fixer (suit) and the cop;
`field_rally` the farmer, the mechanic or foreman, the bookie and the jock.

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
- **`burn`** `{"targets_at": 1..8, "heading", "catch_m", "weapon": molotov |
  flamethrower, "ammo", "guards": {"model", "weapon", "accuracy"}, "guards_at": 0..8,
  "reinforce_at": 0..8, "wanted", "arrive_text", "out_text", "count_text"}`: a stack of
  five stock hay bales (`DYN_H_BALE2`, generic `dynamic2.ide`, kept by the slim base,
  the kit's farm bale) at each target (CREATE_OBJECT, SET_OBJECT_HEADING,
  FREEZE_OBJECT_POSITION) with a coordinate blip; SET_MAX_FIRE_GENERATIONS 1; the weapon
  given (GIVE_WEAPON_TO_CHAR, molotov type 18 model 344, flamethrower 37 / 361). A stack
  catches when a fire that is not the script's burns within `catch_m` of it
  (GET_NUMBER_OF_FIRES_IN_RANGE: 2D, non-script fires only, gta-reversed
  `CFireManager::GetNumFiresInRange`): its blip goes and two script fires (sizes 3 and
  2, no spreading) burn on it until the end; an on-screen counter (DISPLAY_NTH_ONSCREEN_
  COUNTER_WITH_STRING) counts them. The guards (one at each point, armed, aim set,
  TASK_KILL_CHAR_ON_FOOT, a red blip that goes when they die) come when the first stack
  catches, the reinforcements when half have. Neither fire weapon loaded
  (GET_AMMO_IN_CHAR_WEAPON) for 5 s while a stack stands fails with `out_text`. Passes
  when every stack burns, then `wanted` stars. Clean-up on every way out: bales deleted,
  script fires removed, then EXTINGUISH_FIRE_AT_POINT at the stacks' middle over their
  reach plus 40 m (every fire there, the player's too: gta-reversed
  `CFireManager::ExtinguishPoint`), the guards' blips off and the guards released.
  Why stacks and fires counted near them, not burnable plants: the stock weed-field
  mission (TRUTH2, read from the user's `main.scm`) burns `GRASSPLANT` map objects and
  tests them with IS_CLOSEST_OBJECT_OF_TYPE_SMASHED_OR_DAMAGED; fire damages only that
  model and `grasshouse` (gta-reversed `CObject::ObjectFireDamage`), and both are
  defined only in `country/counxref.ide`, which the slim base drops, so a built map does
  not have them. Counting the player's fires by a spot is what the stock house-burning
  mission (CRASH1) does. Cannot: burn anything else, make a stack look burnt after (the
  bales stay whole under the flames), or tell a Molotov's fire from a car's.
- **`course` laps** (`"laps": 1..5`): the points are one lap of a loop that ends where
  it starts; driven that many times with a lap counter on screen, the finish flag on the
  last point of the last lap; at most 60 checkpoints with the laps.
- **Fail lines**: a vehicle left or wrecked, `time_out_text` and a burn's `out_text`
  print their own line before the stock "MISSION FAILED!".
- **Settling**: every new point (the vehicle, checkpoints, the men's spots, props) is in
  `placed_points` and `reach_points`, so the build's `MissionPoints.settle` keeps it
  clear of drawn solids and, new, of the colliding tree trunks of the forest stands
  (1.2 m from a trunk centre, 0.6 m for each point of a vehicle's box;
  `clearglue.Trunks`). The area centre is not settled (no one stands there).

## The templates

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

- **`field_burn`** (crop): drive to the street by the crop field ("Drive out to the hay
  field"); the Molotovs are handed over there and the stacks marked ("Burn every marked
  hay stack"); the first stack that catches brings the farm's men from the roads round
  the field ("The farmer's men saw the smoke"), half burning brings the rest; the last
  stack sets the stars ("Somebody called the sheriff. Lose the heat"); lose them.
  By the row: 3 to 6 stacks, 6 down to 3 spare Molotovs, 2 to 7 men in one wave (rows 0
  and 1) or two, pistol, shotgun, then the country rifle, aim 20 to 45, 1 to 3 stars.
  The men are stock country men (CWMYFR, CWMYHB1, CWMYHB2). Fails: wasted, busted, out
  of Molotovs with hay standing. Reward by the distance rule (the drive, the walk in and
  across the stacks) with an extra 450.
- **`field_rally`** (field_course): get in the vehicle waiting at the loop's start
  inside the field (the walk in from the street is clear of hedges, barriers, ditches,
  water and buildings), then laps round the loop, timed from the start. A Sandking (the
  stock off-road racing pickup: heavy and grippy on crop rows and grass) on every
  biome's fields, a BF Injection (the stock sand buggy) where the biome is arid; a quad
  or a tractor would not be a race. Laps: enough to make at least `rally_min_m` of the
  row (1,200 m at row 0 to 2,200 m at row 5), 2 to 4. The clock is the race rule at a
  field speed that falls with the loop's corners (8 m/s plus the mean leg over 18, 11 to
  16 m/s) times the row's factor plus its margin. Off the vehicle longer than 25 s (row
  0) down to 10 s fails, as does a wreck or the clock. The player keeps the vehicle.

## What was not verified without the game

Nothing here was run in game. Read and tested in code only: the compiled blocks walk
cleanly and their jumps land; opcode counts match the table and the stock script. Not
known until played: whether the stock checkpoint arrow and finish flag look right off
the road and at a height from the map's ground; whether peds made 120 m outside an area
in the woods stand on the ground (collision requested at the area's centre only);
whether TASK_STAND_STILL keeps them standing until the alert and how the alert reads;
whether a prop's lift puts it on the ground; whether a scaled blip reads as a search
area; whether the dirt time limits are fair; whether a script fire of size 1 under
trees spreads to nothing; whether a stack of frozen bales stands on the ground and reads as hay; whether a
Molotov that hits the bales starts a fire GET_NUMBER_OF_FIRES_IN_RANGE counts (a fire on
the bale's top is 1.6 m up; the count is 2D, so it should); whether size 3 and 2 script
fires read as a burning stack; whether the farm's men, made 110 to 300 m away on a road,
find their way across the field (fences they climb; hedges, ditches and water are kept
off their straight run in, nothing else is); whether one fire generation keeps the
player's fires from running across a field; how the field-course clock and the Sandking
on crop rows and pasture agree; whether a Sandking on a field's cell-tested lane (an
outline 18 m away by a 5 m raster, 14 m or more on the ground) ever meets something the
finder did not know of (stand trees in the forest stage's tile models are kept off by the
woods mask only; a field deleted by hand or farmland switched off after the scan leaves
the kept layer stale until the scan runs again). Whether pkgutil finds the template modules in the frozen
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
| Off-road run across unfenced open ground (desert, steppe) | land cover | open ground outside fields (biomes without field rules) a car can cross: the procedural objects the ground grows there (cacti, Joshua trees, boulders on rock) would have to be checked for collision first; only loops inside fields are built |
| Harvest against the clock in a combine, rustling a farm vehicle | crop, field_course | the combine and tractor are stock; a serpentine of passes inside a crop field is a finder addition; a pursuer car (the farmer's pickup) is not a primitive |
