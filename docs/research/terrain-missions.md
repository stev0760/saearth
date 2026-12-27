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
| `clearing` | centre, height, area, flat radius, the share of trees round it, the listed wood it is in, the nearest street or track and the walk (`access`), and `around` (up to 12 points in the trees 40 to 150 m out, 25 m apart, a person stands on) | finder 2: 1,500 to 25,000 m2 of open ground at 10 deg or less, 20 m of it from the centre to the trees, 55 % of the ground within 75 m wooded and 75 % within 37.5 m of its edge (trees right round it), in a listed wood, 120 m from buildings, 80 m from streets, a straight walk from a street or track within 450 m that crosses no water, building or ground over 24 deg; at most 24 |
| `high_ground` | summit, height, prominence, wooded or not, nearest street with the drop to it, nearest track or path | the map's relief 90 m or more; highest within 300 m, 70 m over the lowest within 900 m, slope 22 deg or less, 700 m apart, at most 8 |
| `steep` | the steepest point, area, max slope, top and bottom height | 30 deg or steeper over 2 ha; at most 12 |
| `offroad` | ordered `points` (x y z every 25 m) from where a street meets the tracks, length, climb, descent, max grade, wooded share, whether it ends at a street | trail only (below, "Trail": ways drawn as dirt and lone untagged paths, never a park's or a campus's walks or a sidewalk), courses drawn as dirt first (`dirt_share`); 1.4 km or more (cut at 4.2 km); a quarter or less of its points within 40 m of a building; no grade over 0.45; no water; at most 6 that share little track |
| `water` | body id and kind, area, length and width, `course` (the ordered middle line every 50 m), `shore` (street or track points, each with a `launch` point afloat) | mapped water that stays 8 m from every bank over 4 ha and 600 m of length; a road (not a bridge, not itself on the water) within 60 m of navigable water; the sea beside a coast map only within 300 m of its coast (finder 2); at most 6 |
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

Finder 2 (2026-12-27) tightened the clearing rule: the old one listed the corners of
large open gaps, field edges and strips (it hit its cap of 24 on most maps). Clearings
now, from the cached data: Lock Haven 3, Bellefonte 5, Cochem 5, Kiruna 24 (42 pass;
Kiruna's one wood is the land cover's boreal forest; the land cover calls all 24
clearing centres grassland, which in this data also covers moss and lichen, and none
wetland, so they were kept). Cochem's 5 all have their track within 45 m, so the
camp raid does not use them (it wants a walk in of 100 m or more).
Finder 2 (water missions, below) adds the sea beside a coast map: the map's cached
Overture ocean (the build's own source, `cached.sea_data`) joins the water bodies as one
body of kind `sea`, as in a build. Open sea is not a course: only the sea within
`sea_band_m` (300 m) of its coast counts, so the middle line runs along the shore, past
landings, not across the bay; the box's edge is no bank (the sea goes on past it). A road
point that lies on the water itself (a causeway, a pier mapped as a road) is no landing.
Scan of 2026-12-27, finder 2: Astoria 2 (the Columbia's estuary along the town's shore,
9.9 km of line, and the river south of town), Nafplio 1 (the bay along the town, 8.2 km;
its small mapped lake falls inside the sea's outline and joins it), Lock Haven and
Cochem as before (5, 2). Astoria's scan went from 21 s to 65 s with the sea.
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

## How a template asks for terrain, and the variety rule

A template's entry in `data/story/templates.json` names what it needs:
`"terrain": {"woods": 1}` (kind: how many features). The generator offers it only on
a map whose layer has that many (`story.offered`); on a map without them it is not
tried at all (`tests/test_story_snapshot.py` holds the stories of a map without terrain;
generator 7 left them byte for byte as generator 6 made them, generator 8 changed them
on purpose: a contact's first briefing, no line twice, the finale's zone).

Terrain templates are not ranked with the others. The variety rule (`variety` in
`data/story/terrain.json`, story generator 8) makes a story once without them, then
gives a fifth of the story's planned missions to them (rounded, at least 1, at most 5:
1 in a short story, 2 in a medium one, 5 in a long one of 24, so four in five stay in
town). The templates come in four families (`variety.families`: woods; off-road and
high ground; water; farmland). The families the map has take turns: each gets one
mission before any gets a second, at most `per_family` (2) from one family and
`per_template` (2) of one template, and a family whose templates are all used gives a
repeat only when the others cannot fill the share. The order of the families, and the
template each family gives, turn with the story number (`story.terrain_plan`), so
"make a different story" brings other missions: on a map with all four families, the
woods mission of story numbers 0 to 3 is each of the four woods templates once. A slot
that cannot make its template (the contact is too far from the woods, the one road in
is used) tries its family's other templates, then those of families the story left out,
before it falls back to a town mission. Where: never in the first quarter of the story,
never the finale, a gang mission, or a slot whose contact has a gang mission after it
(that one would be pushed out); repeats of a template first, then a contact whose
persona `prefers` the template, one a contact where it can be; within a family the first
choice goes to the earlier slot. The story is made again with those slots forced; a slot
that still pushes a gang mission or the finale out is given up. Recruiting, the required
route and the finale are worked out after, as before (`test_story_terrain.py` checks
them, and the plan itself on four families and story numbers 0 to 5).

Personas that prefer them: `manhunt` the cop, the farmer (country) and the trainer or
scout (jock); `dirt_race` the mechanic or foreman (blue collar), the bookie (gambler)
and the jock; `boat_race` the blue collar, the jock and the gambler; `boat_run` the pilot
or boat hand (smuggler) and the cop; `field_burn` the farmer, the fixer (suit) and the cop;
`field_rally` the farmer, the mechanic or foreman, the bookie and the jock.

## Adding a template

Four places, none shared with another template's lines:

1. `data/story/templates.json`: one entry in `templates` (`id`, `template`, `terrain`,
   `needs` in words, `titles`, `lines`). Difficulty numbers it needs go into every row
   of `difficulty.rows` (a key missing from row 0 fails).
2. `data/story/personas.json`: its briefings under `mission.<id>` of the `default`
   persona, and of the personas that should give it (add the id to their `prefers`).
3. A builder in a module of `engine/src/saearth/generate/story_templates/` (a new module
   for a new family goes into `FAMILIES` in the package's `__init__`, which imports
   them; a test checks the list against the package's modules), and the template's id
   into a family of `variety.families` in `data/story/terrain.json`:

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
  "search area" is a scaled-up point blip. In game it reads as an ordinary destination
  triangle (night2: the scale only adds a few pixels, gta-reversed
  `CRadar::ShowRadarTraceWithHeight`; the only area the radar draws is the gang-zone
  overlay, `DrawRadarGangOverlay`, tied to the gang war zones; `ADD_SPHERE`, 3 stock uses,
  is a sphere in the world). So the manhunt's lines carry it: "Search the woods around
  the marker".
- **`props`** (mission level, up to 8) `{"prop": crate | metal_crate | woodpile | chair
  | fire, "at", "heading", "objective"}`: put down when objective k starts (CREATE_OBJECT,
  SET_OBJECT_HEADING, FREEZE_OBJECT_POSITION) at the lowest built ground under its
  footprint, sunk 0.05 m, never lifted (CREATE_OBJECT itself puts the bottom of the
  collision box at the height given: gta-reversed `CreateObject`; the old lift by the
  lowest vertex floated crates 0.37 to 0.40 m and the woodpile 0.30 m in game, night2),
  or a small script fire that does not spread (START_SCRIPT_FIRE size 1), lit once the
  player is within 150 m (a box) and lit again when it has gone out
  (IS_SCRIPT_FIRE_EXTINGUISHED, 15 stock uses, 1 parameter) or every 30 s (a new fire,
  then the old removed); one went out 42 to 58 s after it was made in game, cause not
  found (gta-reversed keeps a script fire burning without a time limit); taken away in the
  cleanup only if made (DELETE_OBJECT, REMOVE_SCRIPT_FIRE). The table of stock objects
  is `storymissions.PROPS` (the stock game has no tent). Cannot: be picked up, burned or
  used as a target, or be any stock object not in the table.
- **`escape`** `{"at", "radius", "enemies": {"model", "models", "weapon"}, "enemies_at":
  1..8, "first", "then_m", "then_weapon", "accuracy"}`: get to the point alive while
  armed men come after the player. Each man is made when his spot is off the screen
  (IS_POINT_ON_SCREEN, 41 stock uses, 4 parameters, radius 2.0 here) and 35 to 150 m
  from the player (LOCATE_CHAR_ANY_MEANS_2D both ways; LOCATE tests a box, gta-reversed
  `LocateChar2D`, so these are half sides and the far limit reaches 212 m on a
  diagonal), the first `first` at once and the rest once the player is inside the box
  of half side `then_m` round the point (the hunted sets it from the package's larger
  offset from the road, so he always starts outside it); then armed, aimed
  (SET_CHAR_ACCURACY), marked red and sent at him (TASK_KILL_CHAR_ON_FOOT). Passes at
  the point (LOCATE_CHAR_ANY_MEANS_3D with the marker). Then, and again in the cleanup
  (so also on a fail, wasted or busted), every man still after him breaks off: those off
  the screen (IS_CHAR_ON_SCREEN, 43 stock uses) are taken away (DELETE_CHAR, 1,114), the
  rest run (TASK_SMART_FLEE_CHAR, 73 stock uses, 100.0 and -1 as most of them) and are
  let go (MARK_CHAR_AS_NO_LONGER_NEEDED). The spots go in `enemies_at`, so they are
  settled and moved out of buildings as every other man's spot. Cannot: see whether a
  tree hides a spot (00C2 tests the camera's view only, gta-reversed `IsPointOnScreen`;
  the 35 m lower limit is what keeps a man from appearing at the edge of the view),
  send men along a path (they come straight at the player), or bring them by car.
- **`hunt` options**: `face_at` (each man turned to it, SET_CHAR_HEADING, 2,566 stock
  uses), `lookouts` (the last n face away from it), `marker: point` (a plain blip
  instead of the scaled area blip) and `enemies.models` (the men take 1 to 4 models in
  turn). Guards cannot sit: TASK_SIT_DOWN (06B0) plays the seat animation
  (gta-reversed `CTaskSimpleSitDown`, ANIM_ID_SEAT_DOWN) at seat height, and a man
  cannot be lined up with a chair without seeing it in game, so the camp's chairs are
  only dressing.
- **`arm`** (mission level) `{"weapon": pistol | shotgun | uzi | ak47 | rifle, "ammo"}`:
  after the briefing the player gets that gun in his hands (GIVE_WEAPON_TO_CHAR,
  SET_CURRENT_CHAR_WEAPON, 330 stock uses), unless he carries another gun of the same
  slot (HAS_CHAR_GOT_WEAPON, 60 stock uses, 2 parameters), which he keeps; the same gun
  again only gets the ammunition. The slots are in `storymissions.ARM_SLOTS`.
- **New props**: `gun_crate` (3014 cr_guncrate), `military_crate` (2977
  kmilitary_crate), `ammo_box` (2969 level_ammobox): levelxre.ide, gta3.img, kept by
  every map (`setup.baseimg`); ids and collision boxes from the catalog read from the
  user's own files. The stock game has no tent; the camo net
  (2068 CJ_cammo_NET) is 7 by 9 m, without collision, and was left out: it cannot be
  laid on uneven ground without seeing it.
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
- **`burn`** `{"targets_at": 1..8, "heading", "catch_m", "weapon": molotov |
  flamethrower, "ammo", "guards": {"model", "weapon", "accuracy"}, "guards_at": 0..8,
  "reinforce_at": 0..8, "wanted", "arrive_text", "out_text", "count_text"}`: a stack of
  five stock hay bales (`DYN_H_BALE2`, generic `dynamic2.ide`, kept by the slim base,
  the kit's farm bale) at each target (CREATE_OBJECT, SET_OBJECT_HEADING,
  FREEZE_OBJECT_POSITION) with a coordinate blip; SET_MAX_FIRE_GENERATIONS 1 (set back
  to the game's own 999,999 in the cleanup: `CFireManager::Init`, read in the 1.0 exe at
  0x538EF8, run at every new game and load); the weapon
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
  time limit. The contact hands CJ the camp raid's gun after the briefing (generator 8:
  a pistol on rows 0 to 2, the country rifle on rows 3 to 5, unless he carries one of
  that kind), as every mission against an armed crew in the woods does. Reward by the
  distance rule with an extra 400.
- **`dirt_race`** (offroad): a Sanchez, or a quad on a course no steeper than 0.2 and
  mostly in the open, 50 m in from the street; checkpoints about 220 m apart (at most
  16) to the course's end; the course clock is the course rule (below, "Course clocks")
  on trail or track ground; courses drawn as dirt are taken first; off the bike longer
  than 25 s (row 0) down to 10 s
  (row 5) fails. The player keeps the bike after. The forest stands keep their trees
  2.5 m beyond a track's half width (every vehicle road) and 1.5 m beyond a footpath's
  (`forest clear road=2.5 path=1.5` in every preset), so a wooded course has a lane;
  not seen in game.

- **`hunted`** (woods): a camp of a wood whose street walk the finder checked, 150 to
  700 m in, within 4.5 km of the contact, with at least two places (its hiding places
  and the wood's interior points) 45 to 140 m from it, one of them farther from the
  road. CJ gets a pistol (85 rounds) after the briefing, drives to where the street
  meets the trees, walks in and picks up the package (a briefcase) by a fire nobody is
  sitting at (a chair and a crate beside it); then "it's a setup" and he runs back to
  the road (`escape`). Half the first group comes from his sides at the package (30 m
  or more off the line to the road, 45 to 75 m from him, not ahead: off the screen
  while he faces the package, and close enough for a pistol, whose range in the stock
  weapon.dat is 30 to 35 m, to reach him as he runs), the rest from behind him as he
  turns, two or three to a spot; nobody comes from between him and the road. On rows 2
  to 5 a second group comes from the sides (40 m or more off his path) once he is about
  60 m on his way. By row: 3 to 5 men, then 0 to 3 more;
  pistol, uzi, shotgun, AK-47 (the second group shotgun, rifle, AK-47); aim 20 to 45.
  The crew is one gang's look (Mafia, Triads, Rifa or Da Nang: no gang war). Reward by
  the distance rule (to the road and twice the walk) plus 450. Fails: wasted or busted
  (the stock lines).
- **`camp_raid`** (woods; a clearing where there is one): a clearing in a listed wood
  with a street or track 100 to 450 m away by the finder's walk, else a wood's camp 150
  to 700 m in, within 4.5 km of the contact; on rows with reinforcements, two or more
  places round it 50 to 150 m out, off to the sides of the way out (50 to 150 deg from
  it). The camp: a fire, two folding chairs, a woodpile and the stash (a military
  crate, a gun crate and an ammunition box, 6.5 m behind the fire, away from the way
  in). CJ gets a pistol (68) on rows 0 to 2, the country rifle (30) on rows 3 to 5 (to
  pick off the lookouts), drives to the road, goes in on foot (`hunt` with a plain blip
  on the camp; 3 to 5 men round the fire facing it, 0 to 2 lookouts 11 m out facing the
  way in, each shown 60 m away; they notice him 20 to 40 m out or when one is hurt),
  takes the bag (CJ_MONEY_BAG 1550) and brings it to the contact. On rows 2 to 5, 2 to 4
  more come back through the trees from the sides once he has it, and he gets out to
  the road first (`escape`). The crew are country toughs (CWMYFR, CWMYHB1, CWMYHB2;
  ids read in the user's own peds.ide). Reward: twice the drive and twice the walk plus
  500. Fails: wasted or busted.
- **`dead_drops`** (woods): a camp with enough hiding places 120 to 600 m from a street
  by the finder's walk, within 4.5 km. 3 to 5 bags (by row) at the camp's hiding places
  (spread, the nearest first from the road, then each next the nearest), each a pickup
  with its own blip in turn: the stock way, and a bag in undergrowth found against a
  clock by a search area alone would be luck. Then back to the road. The mission's
  clock is the time rule with the walk at `rules.foot_speed_mps` (4.5 m/s, the one
  pace every timed walk uses): the drive by road at the drive speed plus the walk, times
  the row's factor, plus its margin and the race's time to find a car (`car_margin_s`,
  the clock starts at the contact). Fail: out of time, with
  its own line.

A woods mission (the manhunt too) marks the place in the trees and the road it is
reached from as used (`kit.woods_keys`: `woods-spot:` and `woods-road:` keys in
`used_terrain`, beside the wood's id); these three templates leave out a place or a
road the story has used and prefer an unused wood, so a story never sends the player up
the same road into the woods twice. Maps with one wood (Kiruna, Astoria, York, Nafplio)
hold several camps; where only one road serves them, one woods mission is all they get.

Personas that give them: `hunted` the smuggler, the gambler and the suit; `camp_raid`
the farmer (country), the foreman (blue collar) and the cop; `dead_drops` the smuggler,
the nightlife contact and the bartender. Each has its own briefing; the others use the
default persona's four (every terrain template has four or more, generator 8). Where a
persona's own line is used already (two contacts of one persona), a default one comes:
no line comes twice in a story.

What they made on the cached maps (builders called for the first two contacts that get
one, rows 0, 2 and 5, and long and medium stories with story numbers 0 to 5; map metres,
x east and y north of the map's centre). Lock Haven: hunted from the camp at (-1750,
-1788) off the street at (-1677, -1945), a 174 m walk, and (1150, 825) off (819, 836),
331 m; the camp raid at the clearing (-1688, -1388), 139 m from its track at (-1789,
-1482), at the clearing (-988, -1650), 138 m from (-1068, -1538), else at the camp
(-200, 2213), 662 m from (227, 1707); dead drops round the camps (-2050, -1575) off
(-2196, -1586) and (1150, 825) off (819, 836). Its long story number 0 has dead drops
(off (819, 836)) and the camp raid (off (-1789, -1482)) with the manhunt and the dirt
race. Durango (val2 library): all three, hunted 433 and 616 m in, the camp raid at a
clearing 447 m from its street, dead drops off (-762, 2501). Bellefonte and Kiruna: all
three on every row for the contacts tried. Cochem: none; none of the 13 camps of its
two woods has a street whose straight walk in the finder accepts (it crosses water, a
building or ground over 24 deg; which of them was not looked at), and its clearings'
tracks are under 45 m away. In those stories no road into the woods comes twice
(after the woods keys above). A woods mission that is a contact's first opens with the
contact's introduction and then its own briefing (generator 8, every template).
## The water templates (finder 2, docs of 2026-12-27)

Both in `story_templates/water.py`. Water counts only when 20 m or more of it is clear
of the banks and 1 km or more long (a creek a boat scrapes along gives no mission), and
a landing only when its launch point is within 80 m or 1.25 times the width of the
middle line (farther, it is in a side arm or behind an island and the course doubles
back). The boat by the finder's width (navigable, banks 8 m off): under 60 m the dinghy
(473, small and forgiving between close banks), else the speeder (452); a race on water
150 m wide over a course of 2.5 km or more gets the jetmax (493). Time by the course
rule (below, "Course clocks") on water ground: dinghy 8 to 11, speeder 13 to 18, jetmax
15 to 21 m/s. Checkpoints about
250 m apart, each straight run kept within 40 % of the half width of the middle line,
long runs split. A second water mission prefers another water, then landings no mission
used.

- **`boat_race`** (offered with `water: 1`): get in the boat at a landing (`get_vehicle`,
  `board_from` the street point; leave it longer than the row's `leave_s` plus 5 s, 30 s
  at row 0 down to 15 s at row 5, and the race is lost; wrecked is lost), then a timed course on the water to another landing
  1.2 to 3.6 km along the water, or out to a turn and back to the start when there is
  none. Passes at the last checkpoint, at a landing a road reaches; the player keeps the
  boat. Reward by the distance rule plus 350.
- **`boat_run`**: pick up a package on foot at a landing's street point (`collect`), get
  in the boat moored off it, a course on the water (not timed) to a landing 0.8 to 4 km
  along, walk the package up to that landing's street point (`deliver`, `keep_until` the
  course). Rows 0 and 1: the whole mission has a time limit (the drive to the landing at
  the drive rule plus the time to find a car, `car_margin_s`, as every clock that starts
  at the contact; the walks at `rules.foot_speed_mps`; the water at the boat's speed;
  times the row's factor; out of time: "The buyer got tired of waiting."). Rows 2 and
  3: the pickup brings 2 stars and "Lose the cops on the water" comes before the course;
  rows 4 and 5: 3 stars, and a crew of 3 or 4 (the row's weapon) waits 12 m up the bank
  from the far landing (`ambush`). Reward by the distance rule plus 450, plus 150 a man.
  Difficulty keys: `leave_s` (shared), `boat_wanted`, `boat_ambush` in every row.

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
  row (1,200 m at row 0 to 2,200 m at row 5), 2 to 4. The clock is the course rule
  (below, "Course clocks") on field ground, the speeds times a corner share that falls
  with the loop's corners ((8 m/s plus the mean leg over 18) / 16, 0.69 to 1). Off the vehicle longer than 25 s (row
  0) down to 10 s fails, as does a wreck or the clock. The player keeps the vehicle.

## Fixes after the night2 validation (2026-12-27, finder 6, story generator 9)

What the in-game validation of Lock Haven's dirt race and manhunt showed
(`local/night/val/notes.md`, items 3 and 4), and the rules that replace what failed.
Tested on compiled scripts and the finder's output; not yet re-run in game.

### Course clocks

The dirt race's 120 s for about 1,650 m of wooded trail asked 13.75 m/s on average; a
steady 13 m/s took 126 s and failed (seen). The row's `time_factor` had cut the clock
below the template's own 13 m/s. Every vehicle course clock (dirt race, downhill, boat
race and the water part of the boat run, field rally) now follows one rule,
`story._course_time`:

- `rules.course_speed_mps[vehicle][ground]` holds two speeds, own choice and not timed
  in game: first (a first-time player who rides sensibly) and good (a good run near
  what that ground lets the vehicle hold). Dirt bike: trail 8 to 12, track 10 to 14,
  descent 9 to 13; quad: trail 7 to 10, track 9 to 12.5; mountain bike: descent 6.5 to
  9; Sandking and BF Injection: field 9 to 13 (times the corner share); dinghy 8 to 11,
  speeder 13 to 18, jetmax 15 to 21 (water). All far under the tops in handling.cfg
  (`tests/test_course_fairness.py` keeps the good speeds under half of each top).
- The row's `course_pace` (0, 0.2, 0.4, 0.6, 0.8, 1) picks the speed between them; the
  clock is the length over that speed plus the row's `margin_s` (40 s at row 0 down to
  20 s), rounded up to 10 s. So no row asks a higher average than the good speed, and
  row 0 leaves a first-time rider the full margin. `time_factor` now tightens the other
  clocks only (street race, delivery, tour, dead drops, the boat run's walks).
- An off-road course is trail ground when more than half of it is in trees or its
  steepest stretch is steeper than 0.2 (`rules.course_ground`), else track ground.

Lock Haven's vehicle courses from the first contact (a copy of the val2 library, rows 0,
2 and 5; the metres the clock times, the clock, the average it asks). "Before" is the old
rule on the same metres. Computed, not ridden.

| Mission | Metres timed | Before (s; m/s) | After (s; m/s) |
| --- | --- | --- | --- |
| dirt race, Sanchez, wooded trail (the night2 course, no longer a course) | about 1,650 | 170, 150, 120; 9.7, 11.0, 13.8 | would be 250, 210, 160; 6.6, 7.9, 10.3 |
| dirt race, quad, open track (`offroad:-1065_-1238`) | 1,528 | 160, 140, 110; 9.5, 10.9, 13.9 | 210, 180, 150; 7.3, 8.5, 10.2 |
| downhill, dirt bike ridden up first (`descent:2880_-1573`) | 4,085 | 390, 340, 280; 10.5, 12.0, 14.6 | 500, 420, 340; 8.2, 9.7, 12.0 |
| boat race, speeder | 2,280 | 170, 150, 120; 13.4, 15.2, 19.0 | 220, 190, 150; 10.4, 12.0, 15.2 |
| field rally, Sandking, corner share 0.82 (2 laps; 3 at row 5) | 1,822; 2,733 | 180, 160, 180; 10.1, 11.4, 15.2 | 290, 250, 280; 6.3, 7.3, 9.8 |
| boat run, speeder (a clock on rows 0 and 1 only: drive, walks and water) | 2,138 on the water | 420 (row 0) | 470 (row 0) |

### The clock's label

Every clock showed its objective's whole line in capitals (two lines across the top of
the screen for the whole race, seen). Every clock (the mission clock, a course's, a
hold's) now shows the stock "Time" of the MAIN text table (`BB_19`, `missions.
STOCK_TIME`; stock timers carry short labels: "Time", "TIME", "TIME LEFT", 65 uses of
DISPLAY_ONSCREEN_TIMER_WITH_STRING). MAIN is always loaded and translated.

### Trail

The night2 "Dirt Track" ran on an untagged `highway=path` through the campus woods: the
build draws it paved, peds walk it, and the rider ran people down and got stars and a
cop mid-race (seen). Its building share was 0.002 to 0.008, so the built-up rule could
not catch it; what told it from a trail was the tags and the walkways round it (210 to
880 m of other walkways within 150 m, against 0 for the hill trail of the same map).
`story_terrain.trail_edges` (`kinds.offroad.trail`):

- trail: a way the build draws as dirt (`roadlook.is_unpaved`: an unpaved surface tag,
  or a track with none); an untagged path or bridleway with at most 150 m of other
  walkways within 150 m (the median along it, other mapped ways only);
- never trail: a sidewalk, crossing or traffic island, a tunnel, a motorway or trunk,
  a way tagged with a paved surface, a park's or a campus's walks.

An off-road course is made of trail only and carries `dirt_share`; the dirt race takes
courses with at least half drawn as dirt first, and the finder ranks them so. A way down
never rides a sidewalk, crossing or traffic island (each runs beside a street, which it
takes instead), rides a park's or a campus's walk only as a short way between the others
(4 a metre against a street's 2.5), and counts only trail as off the streets (a third or
more, 0.5 before: the old count took sidewalks for trail). On Lock Haven the campus course
is gone, the track course stays, and the way down from the east summit keeps 1,534 m of
trail over 4,085 m (38 %; this value was checked against it, the third is the general
argument). A camp's centre, where its fire and props go, is the most level interior point
within 25 m of the one first chosen (`kinds.woods.camp_level_reach_m`).

### No walkers or traffic on a vehicle course

A course with `in_vehicle` sets SET_PED_DENSITY_MULTIPLIER and SET_CAR_DENSITY_MULTIPLIER
(one float each; 222 and 245 stock uses, 0.0 and 1.0 among their values) to 0.0 at its
start and to 1.0 at its end, and the cleanup sets both to 1.0 (pass, fail, wasted and
busted all run it). Walkers already standing by the start stay until they leave the
player's range; no new ones come.

### Props on the ground, the camp fire kept burning

See `props` in "The primitives": no lift, the lowest ground under the footprint, the fire
lit near and kept burning. The hay stacks of the field burn stand level at the lowest
ground under their bottom bales (the bales had floated 0.8 m by the same double lift;
not seen in game, read from the code).

### The opening's help boxes

They showed over mission pass and fail screens (seen). Each box now waits until no
mission has run, no help box has been up and the player has been playing for 8 s
together (the pass and fail prints stay 5 s after the flag goes back to 0), and a box
that is up when a mission starts goes at once and comes again later
(`missions.MissionScript.emit_opening`).

## Fixes after the night3 validation (2026-12-27, finder 7, story generator 10)

What the in-game validation of the water, farmland, woods and high-ground missions showed
(`local/night/val3/notes.md`; it ran generator 8 code, before the course rule above), and
the rules added. Unit-tested and replayed offline on copies of the Lock Haven and Durango
libraries (short and long stories, numbers 0 to 2); none of it re-run in game.

- **Boat water the build will draw (W1).** Durango's boat run and boat race were made on
  the Animas and left out by the build ("water 0.0 m deep"). Reproduced offline: the
  river steps down the valley in some twenty reaches of 20,000 to 31,000 m2 each (30 to
  45 m wide), so any course crosses weirs, and a reach that narrow leaves little water a
  metre deep once the bed ramps down from both banks. The finder now plans the build's water with the build's
  own rules (`boatwater.PlannedWater`: `water.estimate_levels`, the carve's bed ramp,
  narrow channels and creeks never boat water): a water feature is one level only, its
  cells at least `BOAT_MIN_DEPTH_M` deep, each launch point passes `boatwater.floats`
  for a speedboat-sized hull. Durango now has no water feature; Lock Haven keeps the pool
  and the river reach the validated boats used (three narrower stretches drop out). What the
  plan cannot know (roads over the bank, the stock limits merging reaches, beaches cut
  for swimmers) the build still checks.
- **Replaced, not left out.** A mission whose dry compile (`storymissions.compile_mission`
  without the build's water, doors or zones) has problems is not kept: the slot tries the
  next template (`story._dry_problems`).
- **The boat run's crew (B2).** A `hunt` at the far landing in place of the `ambush`
  that spawned four shotguns 33 m from an unarmed CJ: the crew stands 20 m beyond the road
  point facing the water, 6 m apart, shows on the radar at 70 m and turns on CJ at the
  row's `boat_crew_notice_m` (25, 30) or when hurt; row 4 three pistols at aim 25, row 5
  four Uzis at aim 30; the contact hands over the row's `raid_arm` (the rifle). The stock
  missions were not read for numbers; this is own choice.
- **Clocks (H2, R2, B4, dead drops).** Every vehicle course already used the course rule;
  the speeds now follow what was measured: dirt bike descent 8 to 12 (a forced ride
  averaged 12.3), Sandking and buggy field 10 to 16 (a steady 16 held round 20 corners),
  speeder 16 to 24 (29 to 33 m/s on a straight, about 25 with the turns); dinghy 10 to
  14.5 and Jetmax 18 to 26 scaled with it, unmeasured (the Jetmax kept under half its
  handling.cfg top). Walks use `on_foot` (woods 4 to 6, open 4.5 to 6) by the row's pace
  instead of the jog times `time_factor`. A short course gets only part of the row's
  margin: all of it where a good run takes `course_margin_full_s` (120 s) or longer, that
  share on a shorter course; clocks round up to 5 s. The 1,205 m race: 95, 80 and 60 s at
  rows 0, 2 and 5 (was 140, 120, 90 under generator 9), a good run about 48 s. The dead
  drops' clock is mostly the drive from the contact (the time rule and 60 s to find a
  car), not timed in game, and is not tightened (Lock Haven's: 480 s before, 490 s now).
- **Checkpoints and the end of the descent (H4).** `kit.trail_checkpoints` (dirt race,
  downhill) puts in the trail point farthest off the line wherever two checkpoints in a
  row are more than 1.6 times as far apart along the trail as in a straight line and
  more than 60 m farther. The downhill's timed run ends 150 m past the point where less
  than 15 m of fall is left, when more than 500 m would follow, or at the last street
  point within those 150 m (`kinds.descent` of `terrain.json`; Lock Haven: 3,455 m down to
  2,530 m). Done in the template, not the
  finder: cut in the finder, Lock Haven's way down retraced its way up for more than a
  third of what was left and was no longer listed.
- **Markers (F4, C1).** A mission's last point keeps the start marker's radius, its own
  and 3 m from every contact's marker of the story (`story._clear_of_markers`); in the
  build, a start marker and every point the player walks onto keep 5 m from every pickup
  and for-sale sign (`clearglue.MissionPoints`, `PICKUP_CLEAR_M`).
- **Text and variety.** Persona lines that ask the player back (`outros_more`) are never
  a contact's last mission's line. A terrain template is made again only when every
  terrain template the map offers has been made; one contact never gives two missions
  of one terrain family in a row.
- **Field burn (F3).** `catch_m` 6. The burning stack's look (F2) is the `burn`
  primitive's (script fires in `storymissions`), not the template's.

## What was not verified without the game

Nothing here was run in game. For the woods family (hunted, camp raid, dead drops)
nothing either: whether a man made out of view at 35 to 150 m in the woods stands on
the ground (collision is requested at the hunt's centre only; an escape's men are made
where the player is within 150 m, inferred loaded); whether TASK_KILL_CHAR_ON_FOOT
brings a man through the trees to the player or leaves him stuck on a trunk; whether a
fleeing man in view at the road reads well; whether the money bag pickup (1550) shows
(the briefcase is the one used so far; a pickup's object is made without the script
loading its model, as for the briefcase); whether the guards turned to the fire read as
a group round it; whether the new crates sit on the ground with their lift; whether the
dead drops' time is fair. Read and tested in code only: the compiled blocks walk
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
the kept layer stale until the scan runs again). The template modules in the frozen release:
PyInstaller collects every `saearth` submodule (`tools/package.py`,
`--collect-submodules saearth`), and the package imports its family modules from a
named list (`story_templates.FAMILIES`), not with `pkgutil.iter_modules`, so it does not
rest on the freezer's runtime hook for that (not run from a frozen build).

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
| Hunted, camp raid, dead drops | woods, clearing | built (above); still missing: a stash to burn or shoot (an object as a target: HAS_OBJECT_BEEN_DAMAGED was not surveyed and a frozen crate's break not seen), reinforcements arriving by car up a track (no "drive to" for a mission car), guards sitting on chairs (see `hunt` options) |
| Downhill run from high ground into town | high_ground, roads | none for a bike (`get_vehicle` + `course`); a route from the summit down tracks to a street is a finder addition |
| Base jump from a high point onto a marked spot | high_ground | giving the parachute (a weapon give of the stock parachute) and a landing check on foot within a radius after a fall |
| Boat race against a rival boat; shore gunmen firing at a passing boat | water | a boat driven by the script (TASK_CAR_DRIVE_TO_COORD on a boat, as stock mission 64, or BOAT_GOTO_COORDS, one stock use), and peds that stay put and shoot (TASK_STAY_IN_SAME_PLACE, 517 stock uses): neither built, neither seen in game |
| Sink a rival's boat moored at a landing | water | none new: `destroy` with a boat is put afloat and anchored; needs a template, and in game whether a moored boat burns from gunfire in fair time |
| Getaway swapping the car for a boat | water, roads | none new (`go_to` in a car with `wanted`, `get_vehicle` boat, `lose_wanted`); needs a template |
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
(trail costs its length, a street metre 2.5, a walkway that is no trail 4, so one is
ridden only as a short way between the others; sidewalks, crossings, traffic islands,
motorways, trunks, steps and tunnels never; trail as for the off-road course, below,
"Trail")
to a street node in town (6 % of the ground within 100 m built on).
The ends with the most drop are tried in turn; a way is listed when it drops 150 m or
more over 1.2 to 4.5 km, at least a third of it on trail (the trail is the hill, the
rest the ride across town to its street; 0.5 until finder 6, when sidewalks and park
walks counted as off the streets), never winning back more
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
  the row's `leave_s` plus `slow_mount_extra_s` (30 s at row 0 down to 15 s at row 5),
  more forgiving than the dirt race because bikes throw the rider on steep ground; the
  clock out on the way down. Wasted and busted as
  every mission.
- Scales with the row: the clock (the course rule, below, "Course clocks", on descent
  ground: the mountain bike 6.5 to 9 m/s, the dirt bike 9 to 13; pedalled, the bicycle
  has no speed to spare: handling.cfg gives MTB 140 against DIRTBIKE's 190) and the time
  off the bike. Reward by the distance rule (drive to the bike, the way up, the way down)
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
| Boat run, boat race on navigable water | water | a boat put afloat: `get_vehicle` settles as a car on land; the launch point must pass `boatwater.floats` against the built water in the build, and a boat must not be moved onto the bank by settling |
| Off-road run across unfenced open ground (desert, steppe) | land cover | open ground outside fields (biomes without field rules) a car can cross: the procedural objects the ground grows there (cacti, Joshua trees, boulders on rock) would have to be checked for collision first; only loops inside fields are built |
| Harvest against the clock in a combine, rustling a farm vehicle | crop, field_course | the combine and tractor are stock; a serpentine of passes inside a crop field is a finder addition; a pursuer car (the farmer's pickup) is not a primitive |
