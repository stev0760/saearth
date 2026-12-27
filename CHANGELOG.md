# Changelog

Versions follow semantic versioning. Before 1.0 a minor version may change how maps are
built: a map built by an older version shows as out of date and can be built again.

## Unreleased

## 0.11.0 (2026-12-27)

Generator 42, story generator 11: maps built by 0.10.0 show as out of date, and a map
built again starts a new save folder.

- Car parks are level paved ground. Before, a mapped car park was only painted onto the
  raw hillside, jagged, with its aisles graded through it as small roads with their own
  banks, and parked cars spawned on slopes and tumbled. Now each car park is graded to
  one even surface (at most a 5 % slope) fitted to the ground around it, the fit keeping
  off building outlines so a store's roof in the elevation data does not tilt it. A car
  park on a hill that one surface cannot fit within 3 m of cut or fill is split into two
  to four terraces with banks between them; one too steep even for that is left as it
  is and gets no parked cars. The surface runs level up to the wall of a large building
  (a store) standing within 6 m of the lot; beside smaller buildings the ground moves
  0.3 m at most, so their doors stay on the ground. It meets the ground around it with
  a bank, and a street higher than it with the street's bank or retaining wall. Every
  map with mapped car parks changes (built offline: Lock Haven, 217 of 239 car parks
  graded, 2 of them in terraces, 5 left as they are; Durango, 152 of 165, 1 in
  terraces, 1 left; the rest are smaller than 150 square meters or outside the map).
  Not yet tested in game.
- The aisles and driveways inside a car park are part of its surface: they lie on the
  graded ground with no banks or curbs of their own, and traffic still drives them. A
  driveway or alley that leaves the car park keeps its own grade outside it. Not yet
  tested in game.
- Parked cars in car parks stand only in bays that are level enough: the ground under
  the wheels falls at most 7 % along or across the car, the wheels lie close to one
  plane, no road bank covers the bay and the aisle beside it is within 0.3 m of it. On
  Lock Haven the steepest car now stands on 7 %, where cars stood on up to 37 % before.
  Not yet tested in game.
- Large car parks get white bay lines between their bays (graded lots of at least
  1,000 square meters that are not mapped as gravel or dirt, with at least 6 level
  bays), drawn from the same bays the parked cars use and textured with the game's own
  car park line picture. Smaller lots stay plain paving. Not yet tested in game.

- Fixed: a river whose mapped area has no name could take a short side arm inside it as
  its course and stand at one water level over its whole length. Through a mountain
  valley that cut the river into a trench up to 18 m deep with bare walls (on Durango:
  one level over about 35 m of fall). The river's course is now the longest
  chain of its centerlines, so the water steps down the valley in short flat reaches
  close to the ground beside it. Of the eleven test maps only Durango changes. Seen in
  game on Durango: the water meets its banks and no longer sits in a trench.
- A river that falls through a map in more reaches than the game's water limits can
  draw no longer has dry gaps where reaches in its middle were left out. Its reaches
  are made longer, a half meter more fall each try, until no gap is left (Durango: 15
  reaches of up to 2 m in place of 24 of 1 m, three of which were left out). A reach
  left out at either end of a river still only shortens it, and maps with no such gap
  are unchanged. Seen in game on Durango: the river reads as one river, apart from the
  one short dry row noted below.
- Trees from the land cover within 30 m of a river or canal are kept even where a
  stretch of town has only a few of them. Before, a riverside strip in a part of the
  map with no mapped wood was left out with the small woodlots, so a town river had
  bare banks. Every map with such strips gets a few more trees (Durango about 1,700,
  Lock Haven about 900). Seen in game: trees along the river banks.
- Fixed: where two reaches of a river met at different water levels, a strip of dry
  ground crossed the river, so a river falling through a map read as a chain of ponds
  (Durango: at nearly every step). The water now runs from one level down to the next
  on a short rapid: a sloped water quad, as long as the fall at 1 in 8 (8 to 24 m),
  whose ends meet the two level planes, with the ground under it carved below it. The
  game reads a water quad's corner heights for its water level as well as for drawing.
  Nothing is put afloat on a rapid. The step that smooths the water's edge no longer
  raises the bed of a narrow river into a dry row across it (Durango: the river in 4
  pieces of water in place of 17; one short dry row is left). With the rapids Durango's river fits the game's
  water limits in its short reaches again (24 reaches of about 1 m and 23 rapids, in
  place of 15 reaches of up to 2 m); Lock Haven's Bald Eagle Creek gets 2 rapids. A
  step between two different water bodies (a reservoir behind a dam) is unchanged. Seen
  in game on Durango: water at each of the four steps looked at, a swimmer carried down
  a rapid and a dinghy afloat up and down it. The one short dry row is still there, in
  a very narrow stretch, and reads as a ford of 10 to 20 m.
- Fixed: one bank of a river on steep ground stood as a bare cut 8 to 14 m tall, one
  terrain cell wide (Durango). Land within 25 m of a river's or canal's bed is now
  graded back to a slope of at most 1 in 2 from the water, except under and beside roads
  and buildings and near other water; ground rising further stays as it is (the highest
  bank point beside the water on Durango 16 m before, 9 m now). A terrain cell
  with two corners under water and the others more than 3 m up the bank is drawn as
  bank, or rock where steep, instead of river bed. Seen in game on Durango: banks of
  about 1 in 1.5 to 1 in 2.2, and the cut under a road drawn as rock.
- Fixed: the concrete retaining faces of a road along the top of a rock cut showed as
  pale gray triangles on the rock (Lock Haven, above the river). A retaining face
  standing on rock is drawn with the rock's texture; bridge deck sides stay concrete.
  Seen in game: no pale triangles on the rock cut; a thin concrete strip remains on the
  verge below the road.
- Fixed: gym machines could stay shut for good after CJ reached the daily workout limit.
  In the game the machines compare only the day of the month, so after a limit reached
  on day 20 they refused CJ on days 1 to 20 of every later month, and after a limit
  reached on day 31 they refused him for good. The map's script now opens the machines
  again as soon as the day changes. On the day the limit was reached they still refuse,
  as in the stock game (the script cannot tell months apart, so a limit still stored on
  the same day number of a later month would refuse for that one day). This departs from
  the stock game on purpose: the stock game has the same flaw. Seen in game: a limit the
  machine stored itself was refused on day 1 and released on day 2.
- Fixed: every mission clock showed its objective's whole sentence in capitals across
  the top of the screen. Clocks now show the game's own short "Time". Tested in game on
  the test maps.
- Fixed: mission props floated over the ground (crates and a woodpile by about 0.3 to
  0.4 m, hay stacks more), as the height was raised twice. A prop now sits on the lowest
  ground under it, sunk a little on a slope. Tested in game on the test maps.
- Fixed: a camp fire went out by itself within a minute, so a player who walked in found
  none. It is now lit when the player gets near the camp and lit again whenever it goes
  out. Seen in game: the fire stayed lit for about six minutes.
- Fixed: the story's opening help boxes showed over "MISSION PASSED!" and "MISSION
  FAILED!". They now wait until no mission has run for a few seconds, and a box that is
  up when a mission starts goes away and comes back later. Seen in game: no opening box
  over a briefing, pass or fail screen.
- Races in a vehicle off the road (the dirt race, the downhill, the boat race, the field
  rally) and the boat run's time on the water: walkers and traffic stop appearing while
  the race runs and come back after it, however it ends. Seen in game on the dirt race:
  none during it, and both back after the pass.
- Fixed: a mission that ended on its contact's own marker started his next mission at
  once, over "MISSION PASSED!", so the last line was lost and the wanted stars carried
  over. A bust or death respawn on a contact's marker restarted the mission the same
  way. After any mission ends and after a respawn, a start marker now waits until the
  player has stepped off it and the pass or fail screen has gone, and a marker only
  starts a mission when the player could start one (as stock contact points do). Seen
  in game: after a pass on the marker nothing started for 15 s until the player stepped
  off and back, a bust respawn on a marker did not restart the mission, and ordinary
  walk-ups started within 0.75 s. A death respawn was not shown.
- Boat missions: a player swimming beside the mission boat is told once how to get
  aboard, and pressing the enter vehicle key there puts him at the wheel. Before, Enter
  did nothing from the water and only the game's climb-out (Jump facing the hull)
  worked, which nothing told the player. The same works when he falls off the boat
  during the race or the run. Seen in game with the keyboard: the help box on the first
  swim, and at the wheel from 4 m (nothing from 10 m). Not yet tested with a gamepad or
  after a fall from the boat. The help text says "the enter vehicle key" instead of
  naming the key.
- Lap races show the number of laps under the lap counter ("TOTAL LAPS"), on its own
  line apart from the clock. Tested in game on the test maps.
- Crew missions in the woods (the camp raid, the hunted and the manhunt): no walkers
  appear from the moment the player is sent into the woods until he heads back to the
  contact or the mission ends, however it ends. Traffic stays. Seen in game on all
  three.
- Dead drops show how many bags are left on screen. Tested in game on the test maps.
- Fixed: the field burn left fires unable to spread for the rest of the session. The
  game's own limit is put back when the mission ends, however it ends. Seen in game:
  fire spreads normally after the mission.
- A path with no surface tag that runs alone in the woods or the hills (no other mapped
  walkways round it) is drawn as a dirt track, not a concrete walk. The walks of a park,
  a campus or a town stay paved. Paths tagged earth, grass, mud or sand are drawn as dirt
  too (they were drawn as concrete). A downhill or a dirt race keeps to the ways drawn
  this way, by the same rule, so no stretch of a course counted as trail is drawn paved
  (Lock Haven's way down: 77 % of its trail part was drawn paved, now none; only the
  short stretches where it leaves the trail for a street or a paved link are paved).
  Seen in game: the downhill drawn as a brown track from the top to the streets, lone woods paths
  as dirt, and a campus path through woods still paved.
- A start marker and each point the player walks onto keep 1.5 m from every drawn solid
  thing, have nothing within 1.5 m rising more than 1 m over where the player stands (a
  wall, a ledge, a terrace), and can be walked to in a straight line of 4 m from at least
  two sides. Where that is not so, the point moves to the nearest place within 10 m
  where it is. Before, a contact's marker could stand half inside a tall block against a
  wall, open on one side only. Seen in game: a contact's marker moved 2 m onto open
  ground, reached from two sides.
- The help box that introduces a new contact no longer shows over "MISSION PASSED!" at
  the end of the last contact's last mission. It waits, as the opening's boxes do, until
  no mission has run for a few seconds and no other help box is up. Known problem, seen
  in game: no box came over the pass, but the new-contact box was never seen to appear
  (18 to 42 s after the pass); it queues behind the opening's boxes.
- A hay stack in the field burn burns at its foot and on its top, with the game's own
  smoke over it, so it can be seen burning from the road by day (before, two small fires
  under the bales showed nothing from 55 m). Its fires are lit again when they go out,
  as a camp fire is, until the mission ends; then the smoke and the fires go, however
  it ends. Seen in game: the smoke clear from 55 m, the stack still burning at 60 s,
  nothing left after a pass or a fail, and the frame rate unchanged at the frame
  limiter's cap with two stacks alight.
- Crew missions in the woods: the walkers already near the camp are taken away once,
  just before the crew is put there. Before, walkers stopped coming but the ones already
  there still crossed the camp. Seen in game on the camp raid, the hunted and the
  manhunt.
- Towns in Colorado, Utah, Idaho, Montana and Wyoming get a Mountain West look of their
  own: wood-frame houses under steep metal and shingle roofs, brick and false-front main
  streets, board and log barns, and woods that change with height, from piñon, juniper
  and oak brush through ponderosa pine to fir, spruce and aspen. The height bands fall
  further north, so a Montana town gets them lower than a Colorado one. Seen in game on
  the Mountain West test map: the downtown, the houses and the ridges. The barns, the
  roofs and the woods by height are not yet tested in game.

Story generator 8: a story made again changes on every map, also on a map without
woods, water or fields (the briefings and the finale below). The missions that use the
map's own ground are new in this version and have been played in game on the test maps;
each item below says what was seen.

- Story generator 11 and story terrain 8 (make the story again to get these; the
  terrain is found again by itself). Tested in game on the test maps.
  - Course clocks give time for sharp bends: each bend beyond two a kilometre adds 1.5 s
    on every row (a good rider slows for them too). The Durango downhill, with 26 bends
    in its timed 3.3 km, gets 30 s more on every row; a rider averaging 10.7 m/s passes
    every row. Lock Haven's downhill (5 bends) is unchanged. Seen in game: a 3,333 m
    downhill passed with 31.5 s to spare. Known problem: the dirt race clock on a long
    course with few sharp bends still fails; a 4,025 m course with 10 bends failed by
    about 17 s at a steady 11 m/s, and a shorter one passed by only 2 s.
  - A dirt race or a downhill whose finish would leave a rider running on into a house or
    a yard ends earlier along the course, where the finish is 8 m from every building and
    the 20 m straight on from it is clear (Lock Haven's dirt race: about 50 m back along
    the track, before the street and the house across it). Seen in game: a course
    finish on open ground.
  - Camps and clearings for the crew missions keep 30 m from mapped paths and tracks,
    which walkers use (on Durango two of three clearings had a path through them). Seen
    in game on the camp raid, the hunted and the manhunt.
- Story generator 10 and story terrain 7 (make the story again to get these; the
  terrain is found again by itself). Tested in game on the test maps.
  - A boat mission is offered only on water the build will draw deep enough for a boat,
    worked out before the build by the build's own water rules. Before, a map with a
    shallow or steep river (Durango) got a boat run and a boat race that the build then
    left out ("water 0.0 m deep"), so the story was two missions short; that water now
    gives no boat mission and the slot goes to another template. Any mission the build
    would leave out for a reason that can be known before the build is now replaced at
    generation instead of left out after it. Seen in game: no boat mission on a map with a
    shallow river in six stories. Known problem: a haircut errand is still left out of
    some long stories (four of eight on one map compile 26 of 27 missions), because the
    build's entrance rule replaces the barber the generator chose and the generator does
    not apply that rule.
  - The boat run's crew at the far landing now stands up beyond the road, facing the
    water, until CJ comes near one or hurts one, and the contact hands CJ a gun first
    (a rifle late in the story). Fewer and less accurate men on the easier of the two
    rows that have a crew. Before, four shotguns killed an unarmed CJ in about a second.
    Partly shown in game: the rifle handed over, the crew turning at about 35 m, and CJ
    surviving the landing and 25 s against three Uzis; the fight itself was not played
    (the test harness cannot aim).
  - Course clocks use speeds measured in game: the downhill on a dirt bike gets more
    time (its hardest row asked more than a good run), the field rally and the boat
    race get less (a speedboat does about 25 m/s with the turns, not 18). The hardest
    row never asks more than a good run. A short course no longer gets the row's whole
    margin on top (a 1,205 m boat race: 60 s at the hardest row, not 80 s, against a
    good run of about 48 s); clocks round up to 5 s. Timed walks (the dead drops, the
    boat run's walks to and from the water) follow the same rule on foot; the dead
    drops' clock, mostly the drive there, is about as long as before. Seen in game: the
    boat race clock tight but passable, and Lock Haven's downhill passed.
  - Checkpoints of the dirt race and the downhill leave no hairpin or loop to cut: where
    the straight line between two checkpoints is much shorter than the trail, one is put
    in between. The downhill's clock stops where the descent ends instead of after a
    long flat ride. Seen in game on the downhill: no loop to cut, and the run ends where
    the drop ends.
  - A mission no longer ends on a contact's start marker, so the next mission does not
    start over the pass screen; and a contact's start marker and the points the player
    walks onto keep 5 m from every pickup, so a for-sale sign no longer sits on a
    contact's marker. A contact's last mission no longer ends with "come back for more".
    A story repeats a terrain mission only when the map offers no other one, and one
    contact never gives two missions of the same terrain family in a row. A hay stack in
    the field burn catches from a Molotov that bursts up to 6 m from it (4 m before).
    Seen in game: no purchase prompt in a briefing, and Molotovs bursting within 6 m of
    a stack count.
- Story generator 9 (make the story again to get these): race clocks off the road are
  fair by one rule. A first-time player who rides sensibly finishes the easiest ones with
  time to spare, and on the hardest a good run still passes; no race asks a faster
  average than the vehicle can hold on that ground. The speeds per vehicle and ground
  are in `data/story/templates.json`. A dirt race keeps to real tracks and trails drawn
  as dirt, never a park's or a campus's paved walks or a sidewalk; a downhill counts only
  those as off the road and never rides a sidewalk. A camp in the woods sits on the most
  level ground near where it was found. The manhunt's lines say to search round the marker, and
  the dirt race no longer promises a bonus it does not pay. Seen in game: the dirt race
  and the field rally passed on the new clocks, and the manhunt's search line. In this
  version Lock Haven's downhill still started on paved paths; the path rule above fixed
  that.
- Story terrain. The engine finds what a map's own ground offers a mission and keeps it
  with the map: woods with camps and clearings, high ground and the ways down from it,
  steep slopes, off-road courses on the map's tracks, rivers, lakes and the coast a boat
  can use, and fields with room for hay stacks or a lap. `saearth story terrain-scan`,
  `saearth story terrain`, and the assistant's `scan_story_terrain` and
  `list_story_terrain`; the thresholds are in `data/story/terrain.json`.
- Missions in the woods (tested in game on the test maps):
  - Manhunt: a crew hides around a camp in the woods; CJ finds them and takes them out,
    then walks back to the road. Known problem: a one-star wanted level picked up in
    the woods stays after the pass.
  - Hunted: a pickup deep in the woods is a setup, and CJ runs back to the road while
    armed men come out of the trees behind him, with more from the sides on harder
    missions.
  - Camp Raid: a rival crew's camp in a clearing, the men round the fire and lookouts
    facing the way in; CJ takes them out and brings their stash to the contact, and on
    harder missions gets out past more of them coming back through the trees.
  - Dead Drops: bags thrown into the woods, each shown on the radar in turn, against the
    clock.
  - For the three fights the contact hands CJ a gun, unless he already carries one of
    that kind. A clearing needs trees right round it and a walk in from a road, so a
    camp is never put at a field edge.
- Missions off-road and on the high ground (tested in game on the test maps):
  - Dirt Race: a dirt bike or a quad on the map's tracks, timed checkpoints.
  - Downhill: from the high ground into town. Where a car gets near the top, a mountain
    bike waits up there; where none does, a dirt bike waits at the foot of the trail
    and CJ rides it up first. The clock starts at the top; the checkpoints follow the
    map's tracks and paths down, then its streets to a finish in town. Only maps with a
    real drop get it (150 m or more over 1.2 to 4.5 km, mostly off the streets).
- Missions on the water, on maps with a river, lake or coast a boat can use (tested in
  game on the test maps):
  - Boat Race: a boat waits at a landing; timed checkpoints on the water to another
    landing, or out to a turn and back. Known problem: the player was killed at once in
    the race boat at about 22 m/s on open water, at a different spot each time and only
    inside the mission; cause not found.
  - Boat Run: pick up a package at a landing, take it by boat to a landing further
    along and walk it up to the buyer. Early on the buyer will not wait long; later the
    police come for the pickup and a crew waits at the far landing.
  - The boat is a dinghy on narrow water and a speedboat on wide water. The build puts
    it on the water it draws, close to the bank with room to turn, and keeps the
    checkpoints off the shallows; a mission whose boat would not float or whose course
    no boat can run is left out, with the reason in the build log. The sea beside a
    coast map counts as water along its coast.
- Missions on farmland, on maps whose fields have the room (tested in game on the test
  maps):
  - Field Burn: stacks of hay bales in a crop field, set alight with the Molotovs the
    contact hands over while the farm's men come running, then lose the cops. Out of
    Molotovs with hay still standing fails it. The stacks are cleared away when the
    mission ends, passed or failed.
  - Field Rally: timed laps round the inside of a field in a Sandking (a buggy in the
    desert). A lap keeps clear of every field edge, hedge, fence, ditch, power line,
    road, building and tree.
- How many and which: about a fifth of a story's missions use the map's ground (1 in a
  short story, 2 in a medium one, 5 in a long one), never in its first quarter and never
  in place of a gang mission or the finale. Each kind of ground the map has (woods,
  off-road and high ground, water, farmland) gets one mission before any gets a second,
  and "make a different story" picks other ones. In every vehicle mission the run is
  lost if the vehicle is wrecked, or left behind for longer than the mission allows
  (a little longer for a boat or a bike on a steep trail).
- A contact's first mission now opens with the introduction and then the job's own
  lines, so it says what the job is; before, the job's lines were left out. A
  briefing can be up to five lines. No briefing or closing line comes twice in one
  story. Lines that assumed the time of day were rewritten.
- Fixed: on some maps a story ended without its Ballas finale (seen on a 6 km map
  whose Ballas zones reach its edge: the finale's takeover was put just outside the
  playable map and the whole finale was dropped). A story that cannot have its finale
  now says why. Checked by generating stories, not in game.
- Missions can now park a vehicle for the player, run checkpoint courses off the road,
  hide a crew that hunts the player once found, send armed men after him on foot, put
  down camp props and fires that are cleared away after, hand him a weapon, and show
  their own line when they fail. Mission points in the woods keep clear of tree trunks.
  Seen in game in the missions above.
- Template families are named in the engine, so a packaged release finds every mission
  template.

## 0.10.0 (2026-12-26)

Generator 41, story generator 6: maps built by 0.9.1 show as out of date, and a map
built again starts a new save folder.

- New maps offer Story, Free Roam and Custom gameplay settings.
- Generated stories award recruiting respect on the route to the Ballas finale.
  Already captured territory counts. Repeatable work pays separately from story progress.
- The build panel explains save compatibility and offers experimental progress transfer
  for the same map. Older saves without a build index can supply cash only.
- Objective cash in a mission is paid with its reward when the mission is passed; a
  failed try pays nothing. Editing a mission no longer drops its recruiting respect, and
  the build keeps recruiting open on the main route after hand edits.
- The gameplay setup is chosen through the engine (`saearth gameplay show|set`, and the
  assistant connection) and kept with the map.
- Barbers, tattoo parlors, Ammu-Nations and gyms on one map lead into different stock
  rooms. Vending machines, gym machines and food carts work; carts stand in parks and on
  busy shopping streets.
- One business named two ways in the map data gets one name board. The service scan
  finds doors where the last build put them.
- Gyms teach their fighting styles. A map of any size gets three gyms where it has the
  places for them, one for each style (boxing, kung fu, kick boxing).
- Mod garages: TransFender, Loco Low Co and Wheel Arch Angels. A map gets up to five
  (by default one of each, then two more TransFenders; up to 3, 1 and 1), in the same
  kinds of business as a Pay 'n' Spray, never the same building. The build copies your
  own mod-shop script with the map's garages in it into the map's script; choose a
  pick's kind with `variant` (transfender, loco_low, wheel_arch), and `check_build` names
  a pick beyond what the script serves. Each build lists the garages in `modshops.json`.
  Tested in game: the doors open for the right cars and the shop works at each kind.
- Fixed: the mod garages' doors opened but the shop never started at them; a car stopped
  where a stock San Andreas mod shop stands (if the map's ground passes there) was pulled
  into the shop instead. The game ignored the copied mod-shop script left beside the
  map's script and ran the stock one. The copy now runs inside the map's own script, and
  the stock one is never started. Tested in game at all three kinds.
- `modshops.json` now says when the mod-shop script ends, as read from the script: once
  a visit is over and the car has driven out of the garage (a fresh copy starts at once
  while the door is open), or when the player dies or is arrested; not on driving away,
  as in the stock game. It said the script ended after every visit. No change in game.
- Every drive-in garage shows what it is and whose it is, however it is made (the stock
  building, a bay on the side of the business, a bay on its forecourt): the game's own
  sign of its kind over the door (Pay 'n' Spray, TransFender, Wheel Arch Angels, read
  from your install), and the business's name: on the wall over a bay's door, and on
  the walls of a stock building that stands where the map has no building for the
  business (before, such a Pay 'n' Spray showed no name), drawn as the name boards are
  and following hand edits of the business's board. A stock building that already
  shows its sign (the Pay 'n' Spray shed) gets no second one. The
  stock game has no Loco Low Co sign, so those garages show the business's name only.
  The build log lists each garage's sign and board, and says why one was left out (too
  little front or wall). Which sign goes with which kind is a `sign=` on the garage
  lines of `data/services/stock-doors.txt`. Tested in game.
- Fixed: after CJ overate in a Burger Shot, Cluckin' Bell or Well Stacked Pizza and threw
  up, the food shops would never serve him again, even after a save and load. As in the
  stock game, the meal count now clears three minutes of play after the first meal of a
  run. Vending machines and food carts were not affected. Tested in game.
- Fixed: if CJ died or was arrested while getting on or off the weight bench or the
  dumbbells, the gym machine got stuck. Its POWER and REPS counters stayed on screen, and
  no machine in any gym offered "use this machine" again. The stock game has the same
  flaw. After a death or an arrest the map's script now ends the gym machine scripts,
  clears their counters and resets the "machine in use" state, so the next visit starts
  fresh. It does the same when CJ is taken out of a gym room in the middle of a workout.
  It then also gives back the player's control, camera and collision. The workout dates
  start as in the stock game. Tested in game.
- Fixed: two shops could get their door at the same spot (a 24/7 under a fuel station
  roof took the door of the Burger Shot beside it), and only one of them could be
  entered. No two shop doors now stand closer than 3 m, however the door was found: the
  shop later in the services' order gives way to the next-ranked place of its kind, or
  keeps no entrance, and the build log says which door was there first. A door left
  inside a garage's drive-in box, or on another door, is listed in the findings. Checked
  on a copy of a built map and tested in game.
- Fixed: shop, mod garage and gym machine menus always used the English layout, whatever
  the game's language. The map's script now keeps the language where those stock
  scripts look for it, as the stock game does. Tested in game (English only).
- Fixed: a mission pickup could stand under a porch stair or step, out of reach, so the
  mission could not be finished. Every story mission and job board point now stands on
  the step, porch or sidewalk drawn there and moves off stairs, walls and garages, the
  way respawn points do. A point that cannot be moved is named in the build log and the
  findings. Tested in game.
- Fixed: a mission's package lay half in the ground and was hard to see. It now sits
  above the surface like the map's other pickups. Tested in game.
- Fixed: a parachute picked up on a map most likely could not be opened, because the map's
  script never started the stock parachute script as the stock game does. Maps with a
  parachute pickup now start it, with the parachute's settings taken from your own game
  files. Maps with a camera pickup also start the stock camera script: with gang members
  following him, CJ can line them up for a photo or hand one of them the camera. The
  parachute is tested in game; the camera is not.
- A drive-in garage's business name board is no longer hidden by the garage's own door.
  When the door is open it sits level, sticking out over the apron just below the top
  of the opening, so a board on the wall right over the opening showed only as a strip.
  The board now goes where the door never covers it at any point of its travel, as seen
  from the street: above what the door covers, else beside the opening. A Pay 'n'
  Spray or mod-garage bay that has no room for it is built up to 1 m taller (0.65 m with
  the usual bay door; roof, front wall and stock sign go up together; the door and the
  opening stay where they were).
  Boards on stock garage buildings follow the same rule. Tested in game on bays.
- Not yet run in game: see `docs/spikes/113` and `114`.
- Generator 41 changes the build fingerprint. Keep your old builds and their saves.
  See the [review and playtest guide](docs/story-continuity.md).

## 0.9.1 (2026-12-15)

Replaces 0.9.0, which was withdrawn: on Windows a build started from its app never
finished (the first item below). Maps build differently (generator 40): build them
again.

Fixed:

- A build started from the app no longer stops for ever at the buildings stage with no
  load on the computer. In 0.9.0 the worker processes of a build never got past their
  own start when the app had started the engine (Windows). Builds from the command line
  and through an assistant were not affected.
- Sidewalk curbs no longer jut into the roadway where streets meet. A wedge of raised
  sidewalk used to lie in the mouth of the side street or across a lane at about one
  junction in twelve of a town, and at one in five of a dense city, wherever a mapped
  crosswalk split the street a few metres from the corner; cars ran onto it and stuck.
  The road surface at a junction is now worked out along the street as a whole, so a
  crosswalk no longer shortens it, and a sidewalk is never laid on a carriageway: it
  narrows, and ends where there is no room for it, as at the tip between two streets
  that leave at a sharp angle.
- Street-name signs, stop signs, traffic lights, lamps and poles keep off the road as it
  is drawn at a junction, not only off the width of each street: a few stood on the
  junction's asphalt.
- A wide sidewalk and a narrow one that meet round a corner each keep their own width.
  Both used to take the width of the longer one, so a mapped sidewalk could be drawn
  twice, or a street's sidewalk shrink to a curb stone, for a whole block.

## 0.9.0 (2026-12-15, withdrawn)

Withdrawn the day it was published: a build started from the app stopped for ever at
the buildings stage on Windows. Use 0.9.1.

Maps build differently (generator 39): build them again.

Changed:

- Builds are several times faster, with the same result. On the developer's 24-core PC
  a town now builds in 2 to 4 minutes (it took 15 to 20) and a big, dense city in 10 to
  15; a PC with fewer cores is slower. Part of the builder is now compiled code, and
  terrain, buildings and streets are made on several processor cores at once.
- A build after an edit keeps more of the last build. A change to a building's look or
  height, a name board, a shop or garage choice, a prop or a kit item no longer makes
  the whole map again. A change to a road, a junction, a railway or a flood bank, and
  removing a building, still does. The build panel says before the build how much is
  made again.
- Installing a map that is already in the game copy copies only the files that changed.
- The story's writing: briefings, objectives, titles and the opening boxes are
  rewritten in a drier voice closer to the base game, with no slang from after 1992 and
  no lines about the player's clothes or the size of the map. A map keeps its present
  story until "Make the story again".
- An errand (eat, haircut, clothes, tattoo) goes to the nearest shop of its kind however
  far it is from the first contact. It used to be left out when none was within 2.5 km.

Fixed:

- Rivers and lakes above sea level no longer show a dry bed from some distances: the
  ground under them was drawn over the water.
- Street lamps on bridges stand with their foot on the parapet; they used to hang
  half below the deck.
- A map that does not have its country and region downloaded yet (made before they
  were a source) no longer gets the North American look silently: the build downloads
  them first and says so. When that download fails, nothing is built and the message
  says what to do: build again when online, or choose the locale and driving side by
  hand. Not needed when both are set by hand.
- A narrow stream on a slope is no longer a zigzag of flat water strips. Streams under
  13 m wide are a shallow stony bed in the ground with smooth edges, with no water.
  Wider narrow streams are water between smooth banks that follow the mapped shore;
  where the game's water limits leave one out, it is a stony bed too. Banks look like
  the ground beside them, with only a thin wet strip at the waterline. Streams stay in
  view from far off, and the map and radar show beds as ground, not water. Trees,
  props, pylons and other street kit no longer stand in stream beds or on their banks.
  Along channels the frame rate is much better than in the first version (about 10 %
  under a map without them, was 40 %).
- The command line prints its results as UTF-8 whatever the console's encoding, so a
  place name with letters outside the console's code page no longer stops a command.

## 0.8.7 (2026-12-12)

Maps build differently in this version (generator 35): build them again. Maps with an
older generated story show a prompt in the Story panel to regenerate with story
generator 5.

New:

- Overhauled story and mission generator (story generator 5):
  - Rewritten opening help boxes, briefings, objective lines, shop errands, new-contact
    notices, and completion quips in classic San Andreas voice with cheeky fourth-wall
    humor tailored to the map's real place and district names.
  - Role-based contact personas across all 19 story-place roles (crooked cop, preacher,
    bartender, radio DJ, mechanic, farmer, gym trainer, club promoter, gambler, fixer,
    pilot, hospitality worker) plus place-kind comedy hooks for 15 real landmark kinds
    and overhauled GTA-style contact names weighted toward single-letter radar blips.
  - Exploration-first destination targeting (preferring unvisited named landmarks across
    districts and quadrants), landmark-to-landmark street races with non-repeating
    district-aware checkpoints, and new mission templates: sabotage (multi-vehicle
    wrecks), ambush (double-cross shootouts), cross-town shakedown tour, and a
    multi-stage finale capping the final contact's chain.
  - Repeatable job-board work now also draws from sabotage, ambush, and tour templates.
- Custom building models (decision 0017): replace a mapped building with your own
  `.glb` model textured by stock texture names (`export_ground_model`,
  `check_building_model`, `set_building_model`, `list_building_models`).
- Cemeteries: every mapped cemetery is filled with rows of stock gravestones,
  removable per item via `remove_kit_item`.

Fixes:

- Land-cover forest stands now carry trunk collision like mapped woods.
- Moored and hidden boats stand only on built water at least 1 m deep, and mapped
  slipways grade down into the water instead of ending as dry pads.
- Shop doors align to the facade's decided front; shops in a plaza row take distinct
  door bays; name boards on canopied walls mount above the canopy.
- Name boards on stock stand-in buildings hang on the stock model's own outer walls,
  and stock exteriors replace only small single-business buildings (never shopping
  centers or multi-business buildings).

## 0.8.6 (2026-12-06)

Maps build differently in this version (generator 34): build them again.

New:

- Mountain villages in the Mediterranean look. In the hills and mountains (over 400 m,
  on slopes of 10 degrees or more) most houses are built of fieldstone with small
  casement windows, among plastered ones, and the whitewashed island houses are left
  out. Towns on the coast and on the plains keep their plastered look.
- Woods follow a mountain's vegetation belts in the Mediterranean look: pines and
  evergreen oaks low down, deciduous oak and chestnut from about 650 m, fir and black
  pine from about 1,050 m. A wood mapped as needleleaved or broadleaved takes the
  belt's trees of that kind.

Fixes:

- A map whose only water is creeks too small to draw (a mountain village) no longer
  stops the build at Water.
- Houses on steep ground no longer read as towers. Below the floor a house shows at
  most one storey of walk-out basement; under that is its foundation (stone in the
  Mediterranean look, concrete elsewhere), also from afar, and a door moved down the
  slope stands in it. Before, a two-storey house over a steep slope showed as many
  storeys of windows as the ground fell.
- Villages and districts whose names are mapped in Greek letters only get their zone,
  spelled as Greek road signs spell it (ELOT 743: Georgitsi, Nafplio). Before, they
  were left out and the whole map took the name of the one village with an English
  name.
- On mountain maps the game's low cloud layer starts above all but the highest roads,
  as on the stock map, where only Mount Chiliad's roads reach it. Before, on a map
  whose roads climb 1,000 m, a third of the road length ran through it and its sheets
  lay over the valleys as a beige haze.

## 0.8.5 (2026-12-06)

Maps build differently in this version (generator 33): build them again.

New:

- Shopping centers in the US looks. A big store behind its parking lot (a supercenter,
  a home-improvement store, a supermarket) is a modern big box: block walls, automatic
  sliding doors under a raised entrance section with a canopy, its name board on that
  section, and loading doors at the back. Strip plazas are rows of shop units with
  glass storefronts under a covered walk. Both face their parking lot instead of the
  nearest street, and stand at the lot's level instead of on the highest ground under
  them. Before, they were drawn as old brick or stone buildings with rows of windows.
- An assistant can make a building a big store or a plaza with the building values
  `bigbox` and `plaza`.

Fixes:

- A Pay 'n' Spray picked in a shopping center no longer stands in front of the store's
  main door: its garage is built onto an end or back wall, next to the shop it stands
  in for, with a driveway.
- SubUrban and Didier Sachs stores show the game's own signs instead of a plain text
  board with the name.

## 0.8.4 (2026-12-05)

Maps build differently in this version (generator 32): build them again.

New:

- Places with a tropical climate that has a dry season (much of East Africa, India
  and Southeast Asia, northern Australia, the savannas of South America) get a savanna
  look: tall yellow-green grass, red earth, bush and open woods, palms and bushy
  trees in the streets, and red earth instead of lawns between the houses.
- Towns in Ethiopia, Kenya, Tanzania, Uganda, Rwanda and Burundi get an East African
  look: small one-storey houses under silver and rusted iron roofs with earth, painted
  and brick walls, tin kiosks, low painted shop rows, and white road markings.

Fixes:

- A safe house no longer shows two garages side by side. Where a house's own garage
  stood next to another small outbuilding that the tool had guessed to be a garage,
  both were drawn with garage doors and only one could be used. The other one is now
  drawn as a shed.
- A safe house's garage keeps clear of the house's own door and steps. Where a small
  outbuilding stands beside the house, a garage built for the house takes that
  outbuilding's place instead of being added next to it.

## 0.8.3 (2026-12-05)

Maps build differently in this version (generator 31): build them again. Setup offers
to update the runtime plugin: do that too, a map that drives on the left needs it.

New:

- Towns in Spain, Portugal, Italy, Greece, Malta, Cyprus, Croatia, Montenegro, Albania,
  Andorra, San Marino and Gibraltar get a Mediterranean look:
  plastered houses in white, cream, ochre and terracotta pink with shuttered windows
  and low clay-tile roofs, whitewashed walls, warm stone in the old town, plastered
  apartment blocks with pale flat roofs, white road markings, and dry ground between
  the houses instead of green lawns.
- Towns in South Africa, Zimbabwe, Zambia, Mozambique, Botswana, Namibia, Lesotho,
  Eswatini, Malawi and Angola get a southern African look: one-storey houses under red, silver and green corrugated
  iron or tile, many with a veranda, whitewash and face brick, low shop rows, and
  white road markings.

- Mongolia takes the post-Soviet look, and the Falkland Islands and St Helena the
  British one.

Fixes:

- A map set to drive on the left no longer fails to build as "too dense". Traffic on
  the left used to need about twice the game's traffic path points, which even a small
  town could run out of. The runtime plugin now keeps the game's own traffic on the
  left of ordinary roads instead, so a left-hand map builds wherever a right-hand one
  does, and cars no longer cut across the junctions where a divided road meets a
  one-way street.
- On a left-hand map, cars make way for a siren to the left. The game's own rule
  sends them to the right, which there is toward the oncoming cars.
- Traffic no longer arrives at junctions at highway speed. A fast main road (mapped as
  a trunk road above 65 km/h) drove at the game's freeway speed right up to the side
  roads that join it, and cars crashed and blocked the junction. Such a road now
  drops to ordinary speed 150 m before a junction where cars turn or an ordinary road
  joins; between junctions, and on freeways with slip roads, it is as fast as before.

## 0.8.2 (2026-12-04)

Maps build differently in this version (generator 30): build them again. Setup offers
to update the runtime plugin: do that too, it carries the cloud fix below.

New:

- The map's biome and locale show under "Settings for the next build", each with what
  Automatic would pick and why, and you can choose another. The biome sets the ground,
  plants and farmland; the locale sets the building style and road markings.
- Towns in Sweden, Norway, Finland, Denmark, Iceland and the Baltic states get a
  Nordic look: painted wooden houses in Falu red, ochre and white, metal and tile
  roofs, blocks of flats.
- Towns in Russia, Ukraine, Belarus, the Caucasus and Central Asia get a post-Soviet
  look: concrete panel blocks of five to nine floors with flat roofs, and lower wooden
  houses at the edge of town.
- Places with a Mediterranean climate get golden dry grass, chaparral and oak woods,
  unless the land around them is mostly wooded: a wet coast keeps the green look.
- California, Oregon and Washington get West Coast houses: painted Victorian siding
  and cedar shakes on the wet coast, one-storey stucco houses and Spanish revival with
  clay roofs in the dry south. Their desert parts keep the desert town.
- British and Irish terraces run one roof ridge along the street instead of a gable
  for each house.

Fixes:

- Flat sheets of beige cloud no longer lie on fields and streets on many inland maps. The
  game draws a layer of low clouds at a fixed height, which on the original map only
  Mount Chiliad reaches. Each map now puts that layer as high over its own roads as
  the original map does over its roads, so towns stay clear and only mountains reach
  into the clouds.
- A town whose names are in another script, such as Cyrillic, now takes the English
  name OpenStreetMap has for it, so its zones are named instead of "Unnamed". This
  works for an area downloaded for the first time; see Known issues.
- Zone names no longer show leftovers such as "No50" from names written in another
  script.

## 0.8.1 (2026-12-03)

Maps build differently in this version (generator 25): build them again. Setup offers
to update the runtime plugin: do that before you play, it carries the first fix below.

Fixes:

- The game no longer closes when you walk into a shop on a big, dense map. A dense map
  fills one of the game's fixed lists almost to the top, and a shop's interior needs
  more room in it than was left. The runtime plugin now makes that list larger. This
  needs the new plugin; a map does not have to be built again for it.
- Traffic no longer drives at freeway speed on main roads through a town. National
  roads and US routes with a town speed limit were marked as freeways, which makes the
  game's traffic appear at, and hold, more than twice its normal speed.
- A safe house gets a garage only where one fits: a mapped garage or shed a car can be
  driven to, or one built onto or beside a detached house with room for it. Otherwise
  it has none, the starter house too. Before, an open parking pad was put in front of
  the door as a last resort, and a mapped shed in a back yard with no way to it could
  become the garage. You can still ask for the open pad per house in the app.
- A mapped garage now gets a driveway to its road and its house's wall and roof colors,
  so house and garage read as one property.
- The shed beside a hotel is no longer turned into a garage nobody can use (a hotel
  suite has no garage).
- Parked cars, respawn points and the places of the place keys no longer stand inside
  or against buildings, garages, Pay 'n' Spray bays, stairs or walls. A car that would
  is left out; a respawn point moves to clear ground beside its door; a Pay 'n' Spray
  or garage place puts you in front of its door.
- Boats at a pier are moored beside it. Before, a boat could be put under the pier's
  deck, where it stuck through the boards.
- Guardrails, bridge parapets, footbridge railings and bridge abutments no longer stand
  in a road: they stop 1 m short of any carriageway, junction or joining road, except
  where they guard a drop.
- A game shop front (Binco, Burger Shot, 24/7 and the others) now only stands on a shop
  you can walk into. A picked shop with no room for a door gives way to the next-best
  one of its kind, so a narrow old town keeps its shops; a shop that cannot be entered
  shows its own name instead of a game sign. A shop you picked by hand is kept and
  listed in the findings instead.
- On a hillside, where a shop's door is at the street but the building's floor is a
  story or two higher, the shop's awning now hangs over the door, and its sign too
  where the wall over the door has room for it.
- New: clearing a story's first gang mission gives respect, enough to recruit two gang
  members (the game allows none below 10 respect, and no generated mission gave any;
  normal play earns respect too, as in the original game). A story made
  before this version gives none until you make the story again.

## 0.8.0 (2026-12-02)

Maps build differently in this version (generator 24): build them again. Setup offers
to update the runtime plugin: do that before you install a map.

Maps now take their look from the country they are in:

- New: a map knows its country and region. A new map data source, "Country and
  region" (Overture's division areas), gives them; the build log and the map's record
  name them. A map made before this version has no country until its map data is
  downloaded again, and keeps the North American look until then.
- New: regional looks. Maps in central Europe (Germany, France, the Benelux, the Alps,
  Poland, Czechia, Slovakia, Hungary, Slovenia) get a European town style: plastered
  houses in pale colors, steep slate and clay-tile roofs also on attached rows, stone
  churches. Maps in Ireland and the United Kingdom get a British Isles style: painted
  and red-brick terraces with sash windows, pebbledash semis, grey limestone churches,
  painted shopfronts, slate roofs with chimneys. Other places keep the North American
  styles. The building preset you choose for a map still wins.
- New: road markings by region. Central Europe and the British Isles get white lines
  with a dashed center line; the Americas and everywhere else keep yellow center lines.
- New: driving on the left. A map setting in the build settings, "Traffic drives on
  the", puts traffic, road signs, street furniture, parked cars and the lane lines on
  the left. The check before a build says when the map's country drives on the left
  and the map is set to the right. The default stays right.
- New: the boreal biome for subarctic places: short muted grass, grey rock, pine and
  spruce woods, gravel, bogs and peat.

Fixes:

- On a dense map, traffic lights and stop signs are kept first when there are too many
  street objects. Before, mapped trees and lamps could crowd out every traffic light
  of a city.
- A landmark mapped in pieces (OpenStreetMap building parts) is drawn whole unless the
  pieces cover it. Before, a cathedral could come out as a few small houses.
- Building a dense city is faster: on one test city the parking step went from 35
  minutes to about 4.

## 0.7.10 (2026-12-01)

Maps build differently in this version (generator 21): build them again.

- New: the sea. A map with the sea or a tidal estuary in view now has it as water at
  sea level, joined at the map's edge to the game's own ocean, with the scenic ring's
  sea lowered under that ocean. Boats float on it and you can swim in it, also past the
  map's edge on an open-sea side. The sea's outline comes from a new map data source,
  "Sea" (Overture's ocean areas, from OpenStreetMap's coastline); a map made before
  this version needs its map data downloaded again to get it.
- New: piers. A mapped pier over the water is a wooden deck on piles that you can walk
  and drive on, and a building standing on a pier stands on its deck instead of in the
  water.
- The check for ways out of the water now covers the sea, and coastal shores where a
  swimmer would be trapped get a beach as river banks do.
- Fixed: on a coast with many islands and coves the whole sea could be left out to fit
  the game's water limits; the sea's water is now laid out to fit.
- Fixed: a bridge's truss mapped as a building (OpenStreetMap `building=bridge`) stood
  as a solid block as tall as the truss (two 61 m blocks by Astoria's bridge). A
  building mapped as a bridge with a road bridge through it is now left out; the bridge
  is drawn from the road. A skyway between two buildings is kept.
- Fixed: on a map with a lot of water, a band of it could be missing in the game (no
  water drawn and boats sinking to the bed). The game's list of water per 500 m block
  holds 700 entries, counted differently than the build counted them; the build now
  counts as the game does.
- Fixed: the game could freeze for good (no crash, no error) when the player came
  near a fuel station whose stock canopy model was also used as a stand-in elsewhere
  on the map. The map defined the model twice under two ids; the game could load a
  file for only one of them and retried the other forever. Each model is now defined
  once, and the build refuses to write a map that defines a model twice. Maps built
  before this may be affected: build them again (seen on Astoria, York and one other
  test map).

## 0.7.9 (2026-11-30)

- Fixed: a Pay 'n' Spray could stand up to a metre above the ground in front of its
  door on sloping ground, so a car could not drive in (Lock Haven's Flemington). The
  ground under the garage and the first metres in front of its door are now levelled
  to its floor, its forecourt starts at its floor, a garage on ground too steep for
  that gets a drive-in bay instead, and a step that is still left shows in the build's
  findings as "Garages a car cannot drive into". Maps with a Pay 'n' Spray build
  differently: build them again.
- Fixed: an AI assistant connected over MCP saw only "Error executing tool" for every
  error, without the reason or what to do; it now gets the engine's full message.
- Fixed: asking for every marker of a map could send an answer too large for the
  assistant program, which then dropped the connection (17.6 MB for Lock Haven). An
  answer over 4 MB is refused with a way to ask for less, and `list_map_markers` takes
  a box (west, south, east, north) besides its layers.
- The assistant's instructions were cut short by Claude Code (4,096 characters); they
  are shorter now and tell it to ask for markers by layer and box.

## 0.7.8 (2026-11-30)

- Fixed: on some computers every map download failed with "certificate has expired"
  (shown as "could not reach the data service") although the internet connection
  worked. Python, which the engine runs on, trusts only the certificates already
  stored on the computer, and some Windows computers never received the current
  ones of Let's Encrypt, which most of the map data servers use. The engine now also
  carries the standard list of trusted certificates.
- A certificate problem now says so, with what to check (the computer's date and
  time, security software that scans web traffic), instead of "check the internet
  connection".
- Maps build exactly as with 0.7.7; nothing needs to be built again.

## 0.7.7 (2026-11-30)

- The map view's background stays OpenStreetMap's own map, now used the way their
  tile server's policy asks: the app names itself to the server
  (`SAndboxEarth/<version>`), and the "(c) OpenStreetMap contributors" credit is
  always on the map instead of folding into a button. The engine's add-on downloads
  use the same name as its other requests.
- Maps build exactly as with 0.7.6; nothing needs to be built again.

## 0.7.6 (2026-11-29)

- Fixed: a map built with 0.7.5 still crashed the game when a new game was started.
  The garage doors were defined, but their collision was left out of the map. A map
  built with 0.7.4 or 0.7.5 must be built again.
- The garage step of a build stops with an error when it would place a model
  without collision.

## 0.7.5 (2026-11-29)

- Fixed: a map built with 0.7.4 crashed the game when a new game was started. The new
  garage doors were placed without being defined in the map. A map built with 0.7.4
  must be built again.
- A build now stops with an error when a map would place a model it does not define,
  instead of producing a map that crashes the game.
- A spray bay's door is the stock shed door with the spray garage door's picture
  (4.5 m wide, 3 m high).

## 0.7.4 (2026-11-29)

- Garages the tool builds (safe house garages and Pay 'n' Spray bays) are closed in
  properly. A front wall is built round a door that fits: a stock safe house garage
  door on a house garage, the game's spray garage door on a spray bay. The wall goes
  on over the door to the roof, the roof's edge is closed, and the floor is a level
  concrete slab with an apron down to the ground instead of the bare slope.
- A safe house garage's door closes on a car parked anywhere inside. Only the front
  6.5 m of a garage, 5 m wide, counted as the garage; a car parked deeper kept the
  door open for good.
- Maps built before show as out of date; a full build picks this up.

## 0.7.3 (2026-11-29)

- One Pay 'n' Spray per business. A business with a deep forecourt and free ground
  beside it got two spray bays, one in front and one on its side, about 30 m apart,
  each with its own radar icon. It now gets the one on its side only.
- Maps built before show as out of date.

## 0.7.2 (2026-11-29)

- A Pay 'n' Spray that is built as a bay onto or in front of a business (where the
  stock spray garage does not fit) was three bare concrete walls and a roof. It now
  has the stock garage door, the game's own Pay 'n' Spray sign over the door, and its
  own colors. The sign picture is read from your own game files when the map is built.
- Garage doors stand upright across the opening. The door of a garage the tool builds
  (a safe house garage, and now a spray bay) was placed turned a quarter and half
  sunk into the ground, so it stood edge-on in the driveway and closed nothing.
- Maps built before show as out of date; a full build picks both changes up.

## 0.7.1 (2026-11-29)

Patches from the owner's first run of the packaged application.

- Barbers and clothes shops are ordinary shops now: built on every map, with their
  doors, scripts and radar icons. The owner used them by hand in the game and they
  work; the "not proven yet" switch is gone. Stories can use the haircut and clothes
  errands. Maps built before show as out of date.
- Fixed the wording of a skipped errand in the story panel ("has no a barber").
- Maps found in the game copy that are not kept in the library show at the top of the
  Library with a Play button, and say how to carry on working on them.
- Fixed a crash on walking into a shop on a map with many street objects (seen at a
  barber): the game ran out of room for the interior's own props. The runtime plugin
  now keeps 3,000 slots free for interiors. Setup offers "Update it" for the plugin
  in your game copy; maps need building again.
- Fixed: a shop could show its radar icon and a door on the wall with no way in. Its
  entrance marker had been placed inside a building. Such a shop now gets no door and
  no icon, and the build log says why.
- Setup has "Where your maps are kept": choose the folder of maps made before, or an
  empty folder on a drive with more room. The change takes effect at once and moves
  nothing.

## 0.7.0 (2026-11-29)

The first version released as a Windows application: unzip the folder and double-click
`SAndbox Earth.exe`. No installer, nothing to compile. Maps built by earlier versions
show as out of date; build them again. A story made by an earlier version keeps its old
shape until you press "Make the story again".

Getting it and building it:

- The Windows application folder and zip, built by `python tools/dev.py package` and by
  a GitHub workflow for a version tag. `BUILDING.md` takes a developer from an empty
  folder to the application; `docs/release.md` says what is in it.
- New maps download roads, railways, water, land use and place names from Overture
  Maps files. One request to the public map server is left, for details Overture does
  not carry. Maps made before keep their source and their hand edits.
- Builds and downloads keep running when the app's connection drops or its page
  reloads. Closing the app still stops them.
- A change to the story, missions, gangs, money, weather, pins or the starter house
  rebuilds only the script: under a minute on a town that is already built. The build
  panel says before you start whether a build is "scripts" or "full".
- Full builds of dense maps are somewhat faster.

The game:

- Stories in chains per contact, each contact with a map icon; a stated premise; a few
  errands at the map's own shops; difficulty that rises along a chain. "Make a
  different story", and per mission: remove, make again, move, change the title, the
  reward and the time limit.
- Missions that cannot break: nothing a mission needs is placed inside a building; a
  takeover and its gang war share one zone; markers leave dead enemies; mission icons
  by kind; the save is named after the last mission passed.
- Money without cheats: rewards sized by the map's house prices, income from owned
  houses and held districts, a job board with repeatable paid jobs, and a betting shop
  with the stock horse-race betting. Switched per map in a money panel.
- Safe houses: their own layer on the world map; add or remove your own; choose the
  starter and each garage's kind; rooms that fit the place; real closing garages on
  most houses (mapped, outbuilding, or built onto a detached house), the open pad only
  as a last resort; a lower-tier starter.
- Pay n Spray built onto the side of a business where a standalone garage does not fit.
- Fuel stations look like fuel stations: every mapped station gets a canopy, pumps and
  a roadside sign with its name and invented prices, where the lot allows.
- Power lines: wires between the street poles, the stock transmission towers along
  mapped high-voltage lines, and fenced substations. A build switch, on by default.
- Fixed: the stock game crashed when it attacked a held gang zone with no roads near
  the zone's center; the runtime plugin guards that case.

Known rough edges: dense cities are experimental (long builds, broken interchanges);
barbers and clothes shops are behind a switch until proven; the casino is not in yet;
mission difficulty is untuned. `docs/PLAN.md` has the list.

## 0.6.2 (2026-11-29)

From a day of the owner using the app and playing five maps by hand. Maps built by
0.6.1 show as out of date; build them again.

- Fixed: a map with a disused railway and no scrub ground stopped the build at
  "Terrain tiles".
- Fixed: the app offered "Play" for a build that was out of date; it now offers "Build
  again" first.
- Making a story switches it on for the next build, and a build with missions switched
  on and no story makes one. The story panel says whether the missions are in the
  next build.
- The new-map wizard has the story in its build step and returns to the same step
  after the world map.
- The opening's help boxes stay up long enough to read. The game no longer shows "This
  map was rebuilt"; the app says it when a map is installed.
- Mission rewards are four times higher, so a story pays for a first house.
- The starter house can be chosen in the house table and by an assistant.
- An "Assistant (MCP)" screen: how to connect an AI assistant, with the text to paste.
  Assistants can list safe houses, switch their garages and choose the starter.
- A build switch for barbers and clothes shops, off by default: ready, not yet proven
  in the game.
- Fixed: the app and an assistant writing a map's hand edits at the same moment could
  damage the edit log.
- American spelling in the story text and the app's labels.

## 0.6.1 (2026-11-28)

First version prepared for others to try. Run from source; no installer.

- Building styles follow the biome: a south-western desert town style (adobe, stucco,
  flat roofs) beside the north-eastern small-town style.
- A tuned arid biome: desert ground and plants, trees only along water, irrigated
  fields, desert colours on the far land.
- Field fences are the stock ranch fence with its stock behaviour.
- The runtime plugin raises two more of the game's limits for maps with many small
  movable objects.

## 0.6.0 (2026-11-28)

- Road signs and street-name posts can be knocked over; four-way stops take turns.
- Woods and farmland from satellite land cover where the map data has none; fields
  with crop ground, hedges, barns and bales; a biome table chosen from the climate.
- Map data in two requests per map instead of about twelve; an Overture reader.
- Railway tunnels keep their hill and get portals; water never stands above its bank;
  stock models stand on levelled ground; a new game starts outdoors; disused railway
  lines are drawn as old track.
- Side jobs copied from the user's own game script at build time (firefighter,
  vigilante, paramedic, taxi), off by default; story places, contacts and missions as
  editable data.
- Hand-edit functions for an assistant through the MCP server: buildings singly or by
  area, name signs, roads, shops, safe houses, clutter, missions.
- App: one flow from picking a map to playing it, SilentPatch as a Setup step, a
  safe-house list, credits, plain titles for build findings, a time estimate.
- Saving works alongside SilentPatch; long save paths load; a half-parked car in a
  safe-house garage is kept.
- A guard thins optional clutter before a map can exceed the game's limits.

## 0.5.0 (2026-11-27)

- First numbered version: solid roofs and stairs, night lighting, scenic ring and far
  forest, weather from climate data, safe houses with saving, lived-in street
  furniture, map edges, road signs and real business names.
