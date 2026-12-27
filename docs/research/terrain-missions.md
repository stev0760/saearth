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
| `water` | body id and kind, area, length and width, `course` (the ordered middle line every 50 m), `shore` (street or track points, each with a `launch` point afloat) | mapped water that stays 8 m from every bank over 4 ha and 600 m of length; a road (not a bridge, not itself on the water) within 60 m of navigable water; the sea beside a coast map only within 300 m of its coast (finder 2); at most 6 |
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

Finder 2 (water missions, below) adds the sea beside a coast map: the map's cached
Overture ocean (the build's own source, `cached.sea_data`) joins the water bodies as one
body of kind `sea`, as in a build. Open sea is not a course: only the sea within
`sea_band_m` (300 m) of its coast counts, so the middle line runs along the shore, past
landings, not across the bay; the box's edge is no bank (the sea goes on past it). A road
point that lies on the water itself (a causeway, a pier mapped as a road) is no landing.
Scan of 2026-12-27, finder 2: Astoria 2 (the Columbia's estuary along the town's shore,
9.9 km of line, and the river south of town), Nafplio 1 (the bay along the town, 8.2 km;
its small mapped lake falls inside the sea's outline and joins it), Lock Haven and
Cochem as before (5, 2). Astoria's scan went from 21 s to 65 s with the sea. Clearings hit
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
and the jock; `boat_race` the blue collar, the jock and the gambler; `boat_run` the pilot
or boat hand (smuggler) and the cop.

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
- **A boat put afloat** (`get_vehicle` or `destroy` with a stock boat, `storymissions.
  BOATS`): `compile_mission(water=...)` (the build passes `clearglue.MissionWater`,
  made from `water.BuiltWater` over the final ground, the datum and the drawn solids)
  places the boat with `boatwater.boat_spot`: `boatwater.floats` (1 m under the hull and
  its turning circle) and clear of drawn solids (a pier deck over the water); with the
  vehicle's `board_from` (the bank point the player comes from) the spot nearest that
  point on the line out to `at`, else `at` or the nearest floating spot within 40 m; and,
  when a course follows, where a straight run out to the deepest water within 30 m is
  boat-deep (not a pocket behind a bar). It is made at the drawn level plus 0.5 m (stock
  missions make boats at the level or 1 m over it), turned to its heading and anchored
  (ANCHOR_BOAT 1, as the stock missions moor theirs; the game frees it when the player
  takes the wheel, gta-reversed `CBoat::ProcessControl`). Settling never moves it (it is
  `PlacedPoint` kind `boat`). A boat that does not float, or any boat in a build that
  draws no water, leaves the mission out with the reason in the build log; the chain
  passes the mission's wait on as for any mission left out. A dry run (no `water`)
  compiles it at the ground's height and says so. `chase` and `defend` refuse a boat (the
  game's wandering driver keeps to road nodes).
- **`keep_until`** on `get_vehicle` (with `leave_s`): the stay-with-it check runs only up
  to that objective, so a player who steps ashore after the water leg does not fail.
- **Checkpoints on the water** (`course` with `on_water`, needs `in_vehicle`): drawn at
  the course's radius (10 m in the templates) at the water's surface (the drawn level in
  game metres). The build fits them (`boatwater.settle_course`): a checkpoint shallower
  than 2 m moves to the deepest water within 30 m; where the straight run between two
  (or from the boat) crosses water under 1 m, checkpoints are put in at the turns of a
  shortest way round on a 4 m grid within 80 m, then 250 m, of the run (deeper water
  cheaper); two closer than 30 m merge where the water allows; then every 5 m of every
  run must be 1 m deep under one level (a step is a weir or a dam), at most 40
  checkpoints, else the mission is left out. Why it was needed: the finder's middle line
  is a shortest path through the mapped water, so it hugs the inside of bends, and the
  build's bed ramps from 0 at the bank to full depth over 30 to 40 m; on Lock Haven every
  generated course crossed water under 1 m somewhere before the fitting, none after.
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

## The water templates (finder 2, docs of 2026-12-27)

Both in `story_templates/water.py`. Water counts only when 20 m or more of it is clear
of the banks and 1 km or more long (a creek a boat scrapes along gives no mission), and
a landing only when its launch point is within 80 m or 1.25 times the width of the
middle line (farther, it is in a side arm or behind an island and the course doubles
back). The boat by the finder's width (navigable, banks 8 m off): under 60 m the dinghy
(473, small and forgiving between close banks), else the speeder (452); a race on water
150 m wide over a course of 2.5 km or more gets the jetmax (493). Time by
`rules.boat_speed_mps` (own choice, not measured: dinghy 11, speeder 18, jetmax 21 m/s)
over the course's length times the row's time factor plus its margin. Checkpoints about
250 m apart, each straight run kept within 40 % of the half width of the middle line,
long runs split. A second water mission prefers another water, then landings no mission
used.

- **`boat_race`** (offered with `water: 1`): get in the boat at a landing (`get_vehicle`,
  `board_from` the street point; leave it 30 s at row 0 down to 10 s at row 5 and the
  race is lost; wrecked is lost), then a timed course on the water to another landing
  1.2 to 3.6 km along the water, or out to a turn and back to the start when there is
  none. Passes at the last checkpoint, at a landing a road reaches; the player keeps the
  boat. Reward by the distance rule plus 350.
- **`boat_run`**: pick up a package on foot at a landing's street point (`collect`), get
  in the boat moored off it, a course on the water (not timed) to a landing 0.8 to 4 km
  along, walk the package up to that landing's street point (`deliver`, `keep_until` the
  course). Rows 0 and 1: the whole mission has a time limit (the drive to the landing at
  the drive rule, the walks at `rules.walk_speed_mps`, the water at the boat's speed,
  times the row's factor; out of time: "The buyer got tired of waiting."). Rows 2 and
  3: the pickup brings 2 stars and "Lose the cops on the water" comes before the course;
  rows 4 and 5: 3 stars, and a crew of 3 or 4 (the row's weapon) waits 12 m up the bank
  from the far landing (`ambush`). Reward by the distance rule plus 450, plus 150 a man.
  Difficulty keys: `boat_leave_s`, `boat_wanted`, `boat_ambush` in every row.

What it generated (story number 0 of each map, long story; dry runs and, for Lock
Haven, compiled against the val2 build's stored water and ground, terrain stage cut):

- Lock Haven: the race "Choppy Water" (#18 of 27): a speeder off the north bank of the
  West Branch pool, boarded from the street at (28, 899), 8 checkpoints up the pool to
  the landing at (-1390, 1786), 1.7 km, 110 s, $3,900; the run "Cargo Run" (#24):
  package at (1231, -679), a dinghy on Bald Eagle Creek, 10 checkpoints (12 after the
  fitting) to the landing below (2762, -646), 1.5 km, 3 stars and a crew of 4, $6,200.
  Stories 0 to 7: all 16 water missions compile against the built water (boats moved 6
  to 18 m to float; 0 to 5 checkpoints put in).
- Cochem (Moselle): the run (#19) by speeder, 1.3 km, 2 stars; the race (#25) by
  speeder, 2.5 km, 130 s. Astoria: the run (#23) along the estuary shore, speeder,
  1.7 km, 3 stars and a crew of 3; the race (#24) on the river south of town, speeder,
  1.9 km, 110 s. Nafplio (the bay): the race (#15), 1.2 km, 100 s; the run (#21) from
  another landing, 2.4 km, 3 stars and a crew of 3. No build of these three to check
  them against.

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

The water missions, none of it played: whether a boat made 0.5 m over the drawn level
settles and stays anchored; whether CJ can swim out and board it (the build keeps the
swim short, 6 to 18 m past the finder's launch point on Lock Haven, but the walk down
from the street is up to 80 m and the bank may be steep or a levee); whether a
checkpoint at the water's surface draws and triggers right for a boat (stock races use
ground checkpoints; LOCATE_CHAR_IN_CAR_3D with a 6 m height); whether the boat speeds
make fair times; whether the police chase on the water (helicopters, boats) at 2 and 3
stars; whether a crew made on the bank reaches the player; whether bridge piers or low
bridges stand in a course (the check knows depth and level, not what stands over or in
the water besides pier decks); whether the stored terrain cut's ground is the final
ground under the water (the check used it; later stages might change the ground).

## Further ideas (not built), and what each still needs

| idea | terrain | missing primitive |
|---|---|---|
| Hunted in the woods: reach the road while riflemen chase | woods (edges, interior) | pursuers that spawn behind the player and follow (a `hunt` with `notice_m` 0 comes close; needs a spawn-behind rule and a "reach this point" pass while they live) |
| Camp raid: guards, a stash to take or burn, reinforcements up the track | clearing, woods camps, offroad | a stash object to destroy or pick up (props cannot be targets), reinforcements arriving by car along a track (no "drive to" for a mission car) |
| Dead drops in the woods against the clock | woods interior | none: `collect` at interior points with a mission time limit; needs only the template |
| Downhill run from high ground into town | high_ground, roads | none for a bike (`get_vehicle` + `course`); a route from the summit down tracks to a street is a finder addition |
| Base jump from a high point onto a marked spot | high_ground | giving the parachute (a weapon give of the stock parachute) and a landing check on foot within a radius after a fall |
| Boat race against a rival boat; shore gunmen firing at a passing boat | water | a boat driven by the script (TASK_CAR_DRIVE_TO_COORD on a boat, as stock mission 64, or BOAT_GOTO_COORDS, one stock use), and peds that stay put and shoot (TASK_STAY_IN_SAME_PLACE, 517 stock uses): neither built, neither seen in game |
| Sink a rival's boat moored at a landing | water | none new: `destroy` with a boat is put afloat and anchored; needs a template, and in game whether a moored boat burns from gunfire in fair time |
| Getaway swapping the car for a boat | water, roads | none new (`go_to` in a car with `wanted`, `get_vehicle` boat, `lose_wanted`); needs a template |
| Burning a rival's field | fields | fire as a target (start fires across a field, pass when they burn out or a count is met); props' fire cannot be the objective |
| Off-road rally over open ground | fields, high_ground | a course over open ground (the finder lists only track courses; "open ground a dirt bike can cross" was not built) |
