# Spike 44: road signs that knock over, and their look

Date: 2026-11-27. **Offline only**: the owner was playing in the work copy, so nothing
here was seen in game and no map was built (the plugin was rebuilt in the afternoon
follow-up, section 7, but not installed). Every claim is
marked **read** (gta-reversed as documentation, or the owner's own game files read-only),
**measured** (offline scripts on the owner's files or on the build `d41c`), or
**inferred**. The in-game checks wanted are at the end.

Later note: this result was offline only. Spike 62 (`docs/spikes/62-six-maps.md`) was the
first look in game: the stop sign and the name post came back after the area streamed out,
and one dead-end sign stayed down.

The owner's play-test (2026-11-27): our generated sign posts stop a car dead while a stock
lamp post smashes down; "it doesn't make sense that you can smash down a light post but
not a street sign. Plus it's annoying." Utility poles must stay solid like trees. Second
request (same day): the posts and plate backs are flat full-bright white, "jarring".

## Result in short

- Free-standing sign posts (stop, give way, street names, speed limits, one way, no
  entry, dead end, pedestrian crossing, railway) get an `object.dat` row with the stock
  sign pole's values, collision a moving object needs, origin at the post foot. Street
  name posts carry their blades in the same model, so the blades go down with the post.
- Kept fixed: wall plates, the two-legged direction/exit boards (as the stock overhead
  boards), and utility poles (no row, unchanged). The stock warning diamonds already have
  their own stock row.
- The map's `data/object.dat` is the user's own file plus our rows, written at build
  time (the `procobj.dat` way); the sign IDE line now comes before the first `IPL` line of
  `gta.dat`, where the game reads `object.dat`.
- The Dummys pool was the limit (stock 2,500). First pass: 541 of 635 posts knocked
  over. Follow-up (section 7): the plugin now raises the pool to 4,000 and every
  free-standing post knocks over (839 of 845 posts with spike 45's stops; the 6 others
  are the 3 exit boards and the 3 stock warnings, which have their own stock row).
- Look: posts and plate backs take the stock sign-pole metal (`Alumox64b` from the
  user's `signs.txd`), faces are toned to the stock sign faces' level, and every sign
  model now has a night set, so signs are dark at night instead of glowing.
- Build switch `knock_over_signs` (default on, `--no-knock-over-signs`).

## 1. What the stock game does

### The object.dat rows (read from the owner's `data/object.dat`, values only)

Columns: mass, turn mass, air resistance, elasticity, percent submerged, uproot limit,
collision damage multiplier, damage effect, special collision response, camera avoid,
causes explosion, fx type, fx offset, fx name; breakable columns only where the damage
effect is 200 or more.

| Model | Mass | Turn | Air | Elast. | Subm. | Uproot | CDMult | Effect | Response | Cam | Expl | Fx | Breakable |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `noparkingsign1`, `phonesign`, `CE_hairpinL/R` | 30 | 50 | 0.99 | 0.05 | 50 | 100 | 1.0 | 0 | 1 (lamp post) | 1 | 0 | 0, none | none |
| `bussign1`, `parkingmeterg` | 30 | 50 | 0.99 | 0.05 | 50 | 100 | 1.0 | 200 | 1 | 1 | 0 | 0, none | 115, 0, 0, 0.1, 0.07, 1, 0 |
| `privatesign1-4` | 200 | 100 | 0.99 | 0.05 | 50 | 1000 | 2.0 | 200 | 1 | 1 | 0 | 0, none | 115 (151), 0, 0, 0.1, 0.07, 1, 0 |
| `ws_roadwarning_01-05` | 150 | 50 | 0.99 | 0.03 | 50 | 10 | 1.0 | 0 | 1 | 0 | 0 | 0, none | none |
| `lamppost1`, `mlamppost`, `Streetlamp1/2` | 600 | 4000 | 0.99 | 0.05 | 50 | 240 | 1.0 | 200 | 1 | 0 | 0 | 0, none | 100, 0, 0, 0.1, 0.07, 0, 1 |
| `lamppost2` | 1250 | 12500 | (as above) | | | 240 | | 200 | 1 | 0 | | | |
| `DYN_STREET_SIGN_1/2` | 50000 | 50000 | 0.99 | 0.05 | 50 | 9999 | 1.0 | 200 | 4 (fence part) | 1 | 0 | 0, none | 5000, ... |

No row: `telgrphpole*` (utility poles), `gen_roadsign1/2` and `roadsign` (the overhead
boards). The file ends with a `*` line; the stock file has 994 readable rows.

### How a placed object becomes dynamic (read, gta-reversed)

- `CFileLoader::LoadLevel` reads `object.dat` once, at the **first `IPL` line** of
  `gta.dat` (`CObjectData::Initialise("DATA\\OBJECT.DAT")`, after
  `MatchAllModelStrings`). A row whose model no IDE loaded so far defines is skipped.
- `CObjectData::Initialise`: lines are cleaned by `LoadLine` (commas and control
  characters become spaces), `;` lines are comments, the first `*` line ends the file.
  Identical rows share one of **160** object-info slots (`NUM_OBJECT_INFOS`).
- `CFileLoader::LoadObjectInstance`: an IPL instance of a model with a row is created as
  a `CDummyObject` (**Dummys pool, 2,500**, `CPools::Initialise`), otherwise as a
  `CBuilding`. This is the only switch: no IDE flag is involved.
- `CPopulation::ManageDummy` / `ConvertToRealObject`: every visible dummy within **80 m**
  of the player (`FindDummyDistForModel`) becomes a `CObject` (**Objects pool, 350**),
  unless a vehicle overlaps it. `CObject::Init` sets it static (`SetIsStatic(true)`) with
  the row's mass and turn mass.
- `CPhysical::ApplyCollision...` (vehicle against object): the damage intensity is the
  closing speed times the vehicle's mass. At or below the uproot limit, or with an
  uproot limit of 9,999 or more, or a mass of 99,998 or more (`bDisableCollisionForce`),
  the object acts as a fixed wall; above it, `SetIsStatic(false)` frees it and the car
  carries on. With uproot 100 a 1,400 kg car frees the post above roughly 13 km/h
  (inferred from the formula; game speed units per frame).
- Special response 1 (lamp post): `CObject` limits the post's movement steps from the
  speeds of the bottom and the top of its collision box, so a tall thin object topples
  rather than tunnelling.
- Centre of mass: the model origin, unless the model sways in wind (IDE tree flags):
  `CObject::Init` then lowers it to 20 % of the height. Stock sign poles have origin at
  mid-height (`noparkingsign1`) or at the post foot (`CE_hairpinL`); ours is at the foot.
- Restoring: the dummy is never moved; while its object exists it is only hidden.
  `CPopulation::ConvertToDummyObject` deletes the object and shows the dummy again
  (`UpdateFromObject` gives it the object's RenderWare model and resets the frame to the
  dummy's own placement), so the post stands where the IPL put it.
  `ManageObject` (0x615DC0) is not reversed in the checkout: that it removes an object
  once the player is beyond about 80 m and it is off screen is **inferred** from the stock
  behaviour of lamp posts, not read.

### What the collision needs (read and measured)

- `CCollision::ProcessColModels` tests the moving model's **spheres and lines** against
  the other model's boxes and faces, and the other model's spheres against its boxes
  and faces; **boxes are never tested against faces**. A model with boxes only stops a
  car (the car's spheres hit its boxes: why the car stopped dead) but, once freed, would
  fall through the terrain.
- Stock sign poles (measured from the owner's `dynamic.col`, read-only): `noparkingsign1`
  a post box and a plate box plus one sphere of 0.22 m about 0.36 m above the foot;
  `ws_roadwarning_01` a post box plus spheres of 0.23, 0.23 (low) and 0.46 (at the
  plate); `lamppost1` a box and four spheres. Surface `LAMP_POST` (id 53 in
  `surfinfo.dat` order) on all of them.

### How they are lit (read, measured)

- Stock sign models: prelit day colours of 66-80 on the pole metal and 98-108 on the
  faces (`noparkingsign1`: `Alumox64b` 75, `banding9_64HV` 66, `NoParking2_128` 98,
  `roadsign01_128` 102; `bussign1` `bus_stop64` 108), night colours 24-33 (a ratio of
  0.31 to 0.36), material ambient and diffuse 1.0, no normals, no pipeline plugin.
- `CObject(CDummyObject*)` takes over the dummy's atomic; `m_bLightObject` is set only if
  the atomic has no building pipeline (`IsCBPCPipelineAttached`, not reversed). The
  day/night blend (`CCustomBuildingDNPipeline::PreRenderUpdate`) runs in
  `CEntity::PreRender` for any entity. So whatever path a sign takes, it is decided when
  the dummy becomes an object 80 m out, the same moment and the same way as the stock
  sign poles, **not** when it is knocked over: a fallen sign looks as it did standing
  (inferred from the read code; to be seen in game).

### Why our signs looked flat (read in our code)

`roadsignglue.write` wrote every sign model with: an untextured post of prelit 150 grey,
plates of prelit 255 (full white) whose backs were an untextured 120 grey, material
ambient 0.6 and diffuse 0.4, and **no night set**: the spike 31 night pass is applied per
writer call and the sign writer never passed one, so the day colours stayed at night.
Untextured prelit faces with no normals render as one flat colour.

## 2. What was built

Code (no stock data in the repo; values above are numbers, not file copies):

- `saearth/writers/objectdat.py` (new): an `object.dat` row type, `format_row`,
  `parse_row`/`read_rows` (reads lines the way the game does: commas as spaces, stops at
  the `*` line), `extend` (the user's file with our rows inserted before its end marker,
  sorted by name; a name the stock file already has is refused), `slots_used`.
  Breakable and fx rows are refused (our DFFs carry no breakable plugin).
- `saearth/writers/col.py`: collision spheres (centre, radius, surface).
- `saearth/writers/gtadat.py`: `before_first_ipl` puts an IDE line before the first
  `IPL` line.
- `saearth/build/glue/roadsignglue.py`:
  - `knock_over_row`: mass 30, turn mass 50, air 0.99, elasticity 0.05, submerged 50,
    uproot 100, damage multiplier 1.0, effect 0, response 1 (lamp post), camera avoid 1,
    no explosion, no fx: the `noparkingsign1` row, so every one of our rows shares that
    row's object-info slot (measured: stock rows take at most 159 of the 160 slots;
    with our 309 rows still 159).
  - collision of a knock-over post (`_post_col`): a box round the post, a box round the
    plate, spheres of 0.2 m at 0.37 and 0.8 m and one in the plate (or at the top of a
    name post), all `LAMP_POST`, every sphere clear of the ground at rest.
  - street name posts: one model per post (`saersp<k>`) with its blades turned to their
    streets; wall plates stay separate blade models (`saersn<k>`), fixed.
  - shared faces: `saers_<face>` (knocks over, IDE flags 128 as `noparkingsign1`) and,
    only where some posts of that face must stay fixed, `saerss_<face>` (no row).
  - `dummy_room`: the Dummys slots left = 2,500 - 53 (the stock files and the game, 1,912
    logged at init on `c36f` minus its 1,859 map dummies, spike 41) - 50 margin - the
    map's other dummies (its IPL instances whose model has a row in the user's file).
    `choose_dynamic` takes posts in the order control, name, speed, one way/no entry,
    dead end, crossing, rail, then by id; the stock warnings count against the room.
  - look: posts and plate backs use look `rsign_pole` (`Alumox64b`, `signs`, added to
    `data/textures/stock-looks.txt`, names only) at day colour 75; faces and blades day
    colour 104; material ambient and diffuse 1.0; a night set on every sign model at the
    street-furniture factor of `nightlook` (28/74; faces 39, posts 28 at night).
- `saearth/build/pipeline.py`: computes the room, writes `data/object.dat` (user's file
  plus our rows) when there are rows, moves the sign IDE before the first `IPL` line,
  logs the counts. `saearth/build/options.py`: `knock_over_signs`.
- Tests: `test_writers_objectdat.py` (row round trip, the game's reading of commas and the
  end marker, insertion before the marker, slot sharing, refusals),
  `test_writers_col.py` (spheres round trip), `test_text_gtadat_water.py` (IDE before the
  first IPL), `test_knock_over_signs.py` (choice and cap, the row values, origin,
  collision surfaces and spheres, no full-white prelit, night ratio, blades in the name
  post, DFF round trip with the night set, dummy counting, utility poles have no row in
  the user's file).

Determinism: the choice is ordered by kind and post id, rows are sorted by name, the
dummy count reads the IPL files in sorted order; no clock or random input.

## 3. Counts (measured offline)

Smoke run of the new writers on the 641 posts of build `d41c` (its `roadsigns.json`,
flat ground, into a scratch folder; not a map build):

| | |
|---|---|
| Posts | 641 (635 free-standing candidates, 3 stock warnings, 3 exit boards) |
| The map's other dummies (`d41c` IPLs, rows read correctly) | 1,853 (+3 sign warnings = 1,856) |
| Room for signs | 544 (2,500 - 53 - 50 - 1,853) |
| Knock over | 541 (control 127, names 300, speed 28, one way and no entry 86) |
| Fixed for want of room | 94 (5 one-way/no-entry, 43 dead end, 36 crossing, 10 rail) |
| Dummys estimate at game start | 2,450 of 2,500 |
| object.dat | 994 stock rows + 309 ours; object-info slots at most 159 of 160, unchanged |
| Sign models / ids | 316 (was 228: one model per name post) |
| Objects within 80 m of any point (the 350 pool) | peak 24 stock-dynamic, 36 with all 635 posts |
| Collision models | +88 (pool 4,825 of 10,150 in spike 41) |

With spike 45's stop-junction work (uncommitted in the tree at the time of writing; about
200 more control posts, 845 posts in all on Lock Haven) the room does not change (the
other dummies are the same), so **inferred**: 839 candidates, still 541 knock over (327
control, 214 names), about 298 stay fixed (86 name posts and every speed, one-way,
no-entry, dead-end, crossing and rail post). Not measured: no build was run today. The
build log line `knock-over signs: ...` gives the real figure.

Dummys during play (**measured** in the runtime logs of the `c36` runs and the three
`bench-c36` benchmark runs): 1,912 at init and 1,912 in every later status line while
driving the routes; the pool does not grow in play, so the init count is the peak.

The ordering at the end of the build was checked: every other IPL (props, kit, edge,
bridges, rail, fuel, sprays, shops, houses, pickups, parked, terrain) is written before
the room is counted, and the build log recounts every IPL after the signs are written.

Utility poles: the kit's `telgrphpole02` has no row in the user's file (a test checks
it); nothing in this change touches it, so it stays a building, solid like a tree.

Found on the way (fixed in the follow-up, section 7): `saearth.build.glue.stock.object_dat_names` splits the
stock file on commas only, so rows written without a comma after the name (`mlamppost`,
`Streetlamp1/2`, `bollardlight`, `parkingmeterg`, `privatesign1-4` and others) are missed.
The prop budget therefore counts `d41c`'s props as 1,571 dummies against its 1,500 cap
without noticing. Fixing it would drop some stock lamps from builds: the owner's call.

## 4. Limits and what the plugin would need

(As found in the first pass; section 7 raises the Dummys pool.)

- Dummys pool: **not raised** by the plugin (`RaiseLimits` patches only the pointer node
  pool and the render lists). Read from the owner's `gta_sa.exe` (read-only): the pool
  sizes are pushed in `CPools::Initialise` at 0x551096 (`push 350`, Objects) and
  0x5510CE (`push 2500`, Dummys), operands at 0x551097 and 0x5510CF, next to the pointer
  node pool site the plugin already patches (0x550F46). Adding the Dummys site (for
  example to 4,000) would let every post knock over; until then the engine caps the
  count. Not done today (no plugin rebuild); untested. Even with no margin the stock pool
  is short (Lock Haven `d41c`: 1,909 + 635 = 2,544), so this raise is needed to meet the
  request in full; the engine's `DUMMY_POOL` constant would then follow the plugin.
- Objects pool (350): peak 36 within 80 m, no raise needed.
- object.dat: no line limit; the 160 slots are the limit and our rows add none.

## 5. What was only read or inferred

- Nothing was seen in game. That ModLoader takes `data/object.dat` from the map folder in
  place of the stock file is inferred from `gta.dat` (tested, spike 26) and `procobj.dat`
  (spike 31) being taken that way.
- That a freed post topples at the lamp-post response and rests on its spheres, that it
  comes back when the player leaves, and that it looks the same standing and fallen are
  read or inferred, to be checked.
- Street-name blades are now turned inside the post's model by (blade heading - post
  heading), counter-clockwise; this agrees with the game only if `quaternion_from_heading`
  turns models counter-clockwise in game. Indirect in-game evidence that it does: the
  exit boards' text (world-space effect) sat in front of their boards at a heading of
  302.5 degrees (spike 36, item 2), and speed boards faced traffic (spike 41, item 9).
- Moving the sign IDE line before the first `IPL` line is read from gta-reversed; the
  stock `gta.dat` loads all its IDEs there too.

## 6. In-game checks wanted

Build Lock Haven after this change (`bash tools/spikes/shoot.sh realterrain <label>`),
then by hand or with the plugin's test commands. Coordinates are those of `d41c`
(model names changed; posts are where they were unless the sign plan changed since):
the new build's `roadsigns.json` and `saearth-places.txt` (`sign_name`,
`sign_control_stop`, `sign_speed`, ...) give the current ones.

1. **Log**: `saearth-runtime.log` pools at init: dummy about 2,450 of 2,500, no FAULT;
   the build log line `knock-over signs: ...` and `object.dat: ...`.
2. **Street name post** at (225.4, -160.1, 36.7): first check each blade runs along its
   own street, as in `local/shots/c36-best/14_street_names_one_way.png`. Then drive into
   it at 30-50 km/h. It falls, blades with it, the car keeps going.
3. **Stop sign** at (267.3, -69.2, 38.3): the same.
4. **Speed board** (25 mph) at (136.4, -159.0, 37.0): the same.
5. **Slow touch**: creep into a post at walking pace: it stays (uproot limit), as a stock
   sign pole does.
6. **Return**: drive 150 m away, turn so it is off screen, come back: the post stands
   again where it was.
7. **Utility pole** (`telgrphpole02`) at (227.9, -180.6, 37.1): solid, car stops, pole
   unmoved.
8. **Stock lamp post** (`lamppost1`) at (312.3, -151.4, 40.0): still knocks over (shows
   our `object.dat` was read whole, not dropped).
9. **Dead end** at (771.0, -612.3, 36.1): knocks over too since section 7; an exit
   board stays fixed.
10. **Look, same corner by day (12:00) and at midnight**: at the stop sign above and the
    name post: posts and plate backs grey galvanised metal, faces not glowing white by
    day, dark at night (no glowing sign); a knocked-over sign looks the same as a
    standing one; compare with a stock lamp post beside it.

## 7. Follow-up the same afternoon: the Dummys pool raised, object.dat names read right

### Plugin (`plugin/src/main.cpp`)

- `RaiseLimits` patches one more site, in the same checked way as the others (all sites'
  bytes are verified first; any mismatch raises nothing and logs it): the operand of
  `push 2500` before `new CDummyPool` in `CPools::Initialise`, **0x5510CF**, 2,500 ->
  **4,000** (`kDummyPool`). The limits log line now reads `limits: pointer node pool
  140000 (stock 70000), dummy pool 4000 (stock 2500), ...`; the pool line at game init
  already prints the running size (`dummy used/size`).
- Checked that nothing else assumes 2,500 (**read**): the pool's arrays are allocated
  from the size (`CPool`); every walk over dummies uses `GetSize()` (`CPopulation`
  batches, `CStreaming`, `CWorld`); IPL groups store dummy indices as int16
  (`CIplDef::firstDummy/lastDummy`, 4,000 fits); script saves store the index as int32.
  A scan of the exe's code for the immediate 2,500 (**measured**, read-only) found only
  this push in the pool code; the others are struct offsets, timers and the criminal
  rating thresholds (0x55A547).
- New `[limits]` check: the plugin reads `dummy_pool` and `dummies` from
  `saearth-map.ini` and logs `limits: the map places about N dummies (built for a pool of
  4000); running pool 4000: ok`, or `limits: PROBLEM: ...` when the running pool is
  smaller (the plugin did not raise it, or an older plugin).
- Built with `python tools/dev.py plugin` (no `--install`): `plugin/build/saearth.asi`,
  691,200 bytes, md5 `0872557f8cd6e5f5eaffd2f07e959f3f`. The work copy still has the
  previous one (md5 `38a326f8...`). Not run in game.

### Engine

- `roadsignglue.DUMMY_POOL` = 4,000 (`DUMMY_POOL_STOCK` 2,500), margin 100. A test reads
  the plugin source and checks the engine's numbers and the patched site agree.
- After every placement file is written the build counts the map's dummies (every IPL
  instance whose model has a row, our knock-over posts included, plus the 53 of the
  stock files and the game). Past the stock pool it writes `[limits] dummy_pool=4000,
  dummies=<count>` into `saearth-map.ini` and adds the need to the manifest's
  `requires.runtime_plugin` (`dummies`, `dummy_stock_pool`, `dummy_raised_pool`; reason
  `dummy_pool` when the pointer nodes did not already need the plugin). The build fails
  with a clear error if the count passes 4,000.
- `stock.object_dat_names` now reads the file the way the game does
  (`objectdat.row_names`): 721 names the old comma split missed are found (`mlamppost`,
  `Streetlamp1/2`, `bollardlight`, `blockpallet`, `BlackBag1/2`, the containers,
  `vendmach`, `privatesign1-4`, ...). It feeds the props and kit budgets.
- Prop budget: `PropBudget.dynamic` 1,500 -> 2,400. With the old reading the cap counted
  only some dynamic models and was still reached on Lock Haven (`d41c` log: lamps 1,571
  before the budget, 1,435 after, "1500 with object.dat entries"). With the names read
  right and the cap at 2,400 it no longer binds there: no lamp placed today is lost to it,
  and the lamps it cut come back (up to 136; the per-tile cap may still hold back a
  few in the densest tiles; the next build log's `props after budget` says how many).
  Kit: its cap of 150 dynamic objects is above the 129 it places (pallets, bags,
  containers, vending machines), so the kit's output does not change.

### Counts

| | `d41c` posts (smoke run) | with spike 45 (845 posts, arithmetic) |
|---|---|---|
| Free-standing candidates | 635 | 839 |
| Knock over | **635** | **839** |
| Fixed for want of room | 0 | 0 |
| Room for signs | 1,994 (4,000 - 53 - 100 - 1,853) | about 1,850 (if all 136 cut lamps return) |
| Dummys at game start | 2,544 (measured on `d41c` IPLs + signs) | about 2,880 of 4,000 |
| object.dat | 994 + 312 rows, slots at most 159 of 160 | + about 312, no new slot |

The real map dummy count on `d41c` (rows read right) is 1,856 in its IPLs, 1,909 at
game start; the old reader saw only 1,582 of the 1,856.

### In-game checks added

- Install the new `plugin/build/saearth.asi` before the map built with this change. The
  runtime log must show `dummy pool 4000 (stock 2500)` and the `[limits]` line `... ok`;
  the pool line at game init `dummy about 2,880/4000`.
- With the old plugin the same map must log `limits: PROBLEM` (and would fail loading):
  only to be tried on purpose, not needed.
- Count the lamps in the next build log against `d41c` (1,435): more, never fewer.
