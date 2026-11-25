# Parked vehicles: car generators in stock San Andreas

Date: 2026-11-24. Nothing here has been tested in game yet. Sources:

- the stock data in the user's 1.0 US install, read only by scratch scripts outside the
  repo (no game data copied anywhere);
- the gtamods wiki page "CARS (IPL Section)";
- the reverse-engineered game code in gta-reversed (github.com/gta-reversed/gta-reversed):
  `FileLoader.cpp`, `CarGenerator.cpp/.h`, `TheCarGenerators.cpp/.h`, `Game.cpp`,
  `World.cpp`, `Pools.cpp`, `app/platform/win/WinMain.cpp`. These were read for facts
  only. No code was taken from them.

Code: `engine/src/saearth/writers/ipl.py` (the `cars` section),
`engine/src/saearth/fetch/parking.py`, `engine/src/saearth/generate/parking.py`,
`engine/src/saearth/generate/vehicles.py`.

## How the game makes parked cars without a script

A car generator is a fixed spot where the game keeps putting a parked vehicle. Stock
generators come from two places:

- **Script**: opcode `014B` creates a generator and `014C` switches it on. A scan of
  stock `main.scm` for `014B` calls with literal arguments found 191 (calls with
  variable arguments are not counted). 188 of the 191 are fixed models, with delays
  0/10000.
- **Placement files**, the `cars` section. Stock text IPLs have this section but
  every one is empty (0 lines over all of `data/maps`). The 124 binary stream IPLs in
  `gta3.img` hold 1043 generators.

### Line format (text IPL)

    cars
    x, y, z, angle, model, colour1, colour2, flags, alarm, door_lock, min_delay, max_delay
    end

The fields are read with `sscanf("%f %f %f %f %d %d %d %d %d %d %d %d")` after the
loader turns commas into spaces. A line with fewer than 12 fields is ignored. The
binary form is the same 12 values in a 48-byte record (`CFileCarGenerator`).

| Field | Meaning (1.0 exe) |
|---|---|
| x, y, z | Position. For ordinary vehicles the game casts a ray down from z + 1 m to the first collision and stands the car on it. If z is at or below -100, the ray starts at 1000 m instead. Boats, plus the Leviathan, Sea Sparrow and Skimmer, use z as given (stock boats sit at water level to +1 m). |
| angle | Radians about +Z. Angle 0 points the nose along +Y. Stored as a signed byte of 1/256 turn, so it has 1.4 degree resolution. Stock values lie in (-pi, pi]. |
| model | Vehicle id. The generator is refused unless the id is -1 or at least 400 (`CreateCarGenerator` returns -1). -1 means a random car, see below. |
| colour1, colour2 | carcols.dat colour, or -1 for random. Stored in a signed byte. |
| flags | Bit 0, force spawn (`bHighPriority`): spawn even when the player is close. Bit 1, ignore the parked-car population limit. The wiki's "ForceSpawn" is the whole flags word. |
| alarm, door_lock | Percent chance per spawn. |
| min_delay, max_delay | Read and stored, then never used: the next try is always "now + 4 ms". Stock IPLs write -1 -1. |

### What a generator does each frame

These rules come from the reversed code (`CCarGenerator::Process`, `DoInternalProcessing`,
`CheckIfWithinRangeOfAnyPlayers` and `CheckForBlockage`).

- **Limit.** 500 generators in all (`NUM_CAR_GENERATORS`). Script and IPL generators
  share the array. The game processes a quarter of them each frame.
- **Range.** A generator spawns only when the player is within 160 m in 2D (times the
  camera's generation-distance multiplier) and within 50 m vertically.
- **Inner limit.** A generator without force spawn also waits until the player is at
  least 140 m away (160 - 20). It spawns only while the player is not moving away from
  it. So ordinary cars appear in a 140-160 m ring, out of sight, and cars ahead of
  the player are already parked when the player gets there.
- **Force spawn.** A force-spawn generator can appear right next to the player. It
  fades in.
- **After a start or a respawn**, every generator in range spawns at once, however
  close the player is. `CCarCtrl::GenerateRandomCars` sets
  `CTheCarGenerators::GenerateEvenIfPlayerIsCloseCounter = 20` when its start
  countdown runs out. The countdown is set by `CCarCtrl::Init` and `ReInit` (game
  start) and by `CGameLogic` after a death or an arrest. The counter runs out after 20
  frames; a quarter of the generators are processed each frame. A teleport does not
  set it.
- **Boats.** Boats are also considered out to 240 m when they are in view.
- **Spawns are relative to the player, not the camera.** A fixed camera far from the
  player shows no generator cars.
- **Population limit.** Unless flag bit 1 is set, no generator spawns while the world
  holds 5 parked cars by day, or 10 between 21:00 and 07:00
  (`CCarCtrl::NumParkedCars`). A town built only from plain generators would show
  about five cars.
- **Blockage.** No spawn happens while another vehicle or a pedestrian lies within the
  sum of the two bounding radii. Buildings and objects are not checked. The radius is
  the bounding sphere of the model's collision (embedded in each vehicle `.dff`): a
  saloon's is a little under 3 m, a fire engine's about 4 m and a Dodo's over 6 m, so
  two saloons in neighbouring 2.7 m bays block each other. The stage reads the radii
  from the user's install at build time (`vehicles.read_vehicle_sizes`); no measured
  value is kept in the repo. A blocked generator retries once the player has left and
  come back.
- **Random model (-1).**
  - The generator takes a car from the zone's current list of suitable loaded models
    (`CPopulation::m_AppropriateLoadedCars`, driven by popcycle.dat and the zone type).
  - It never picks a boat or anything longer than 8 m.
  - The chosen model is then remembered (as -id) and reused while it stays loaded.
  - Colours are random.
- **Tractors and combines.** By day, a tractor or combine within 20 m of a vehicle path
  node gets a driver and drives off. This is stock behaviour.
- **Hot dog vans** get a vendor.
- **Pool.** Vehicles come from the 110-slot vehicle pool (`CPools`), which traffic also
  uses.
  - When fewer than 8 slots are free, `CCarCtrl::RemoveCarsIfThePoolGetsFull` deletes
    the deletable vehicle closest to the camera, every 8th frame. An overfull pool
    therefore makes cars vanish near the camera rather than crash the game. This is
    read in the code only.
  - How far away a parked car is removed (`CCarCtrl::PossiblyRemoveVehicle`) is not
    reversed in gta-reversed, so it is unknown here. If parked cars outlive the 160 m
    range, the live count along a route can exceed the stage's 30-within-160 m cap.

### Where a generator lives, and savegames

- **Text IPLs.** A text IPL listed in gta.dat is loaded once, by
  `CFileLoader::LoadScene` during `CGame::Initialise`. Its `cars` lines become
  generators with IPL id 0 and are switched on (generate count 0xFFFF, for ever).
- **Binary stream IPLs.** Their generators carry the stream's IPL id. They are created
  when the stream IPL loads and removed (`RemoveCarGenerators`) when it unloads.
- **Savegames.** Generators with IPL id 0 are written into the savegame. Loading a save
  replaces the whole array with the save's copy.
- **Restarts.** `ReInitGameObjectVariables` empties the array on every restart: a
  second "new game" in the same session, or loading a save. Text IPLs are not read
  again.

So, for a map in a text IPL:

- The first new game after starting the exe gets the generators.
- A save made from that game keeps them.
- A second new game in the same session has none.
- An old save keeps the generators of the build it was made with.

There are two sturdier routes. Neither is built yet.

- **The engine's own `main.scm`.** Opcodes `014B` and `014C` run at every new game, as
  stock does.
- **A binary stream IPL.** Its generators come back whenever it streams in.

### Stock placement, decoded (binary stream IPLs, 1043 generators)

- **Random versus fixed.** 742 random (71%). Fixed ones are boats (73), trailers (36),
  BMX (16), quads, bikes, planes (Dodo x7 at the Las Venturas airport, Shamal, Beagle,
  Cropduster), forklifts and baggage tugs.
- **Flags.**
  - Overall: 0 on 967, 1 on 30, 2 on 24, 3 on 22.
  - Random generators: 0 on 726, 2 on 13, 1 on 3.
  - The Dodos use 3.
- **Alarm.** 0 on 924. Otherwise 25 (53), 10, 50, 100.
- **Door lock.** 0 on 918, 10 on 89. Otherwise 25, 50.
- **Colours.** -1 on 1030.
- **Delays.** -1/-1 on 1020, 0/0 on 22.
- **Spacing.**
  - Nearest neighbour (5/25/50/75/95%): 4.2 / 10.1 / 20.9 / 48.7 / 174 m.
  - Of the random generators with a neighbour within 8 m, 151 of 158 stand parallel or
    antiparallel to it, side by side at 3.5-7.5 m, mostly 6-7 m. That spacing fits the
    blockage rule.
- **Clusters.** Random generators linked at 7.5 m form clusters of 1 (598), 2 (44),
  3 (10), 4 (3), 6 and 8. Stock car parks hold a few cars, not full rows.
- **Kerbside offsets.** Measured against the stock car path nodes (`nodes*.dat` navi
  nodes, decoded with the engine's own codec).
  - 623 of the 742 random generators lie within 40 m of a car link. 251 are parallel
    to their link, 299 perpendicular (car parks).
  - 114 parallel ones stand 2-10 m beside a link line: kerbside parking. Their
    distance from the link line peaks at 7-9 m: median 8.3 m on one-way links (each
    half of a divided road, two lanes) and 7.4 m on two-way one-plus-one links.
  - Stock kerbside cars stand about one game lane plus 2.5 to 3 m from the link line.
    The roads we draw today are narrower than the game's lanes
    (`research/road-width-and-markings.md`). That is why the `kerbside` rule is off
    by default.
- **The angle convention, checked offline.** Lanes run as described in
  `research/path-nodes-format.md`. Read with nose = (-sin a, cos a), 103 of the 114
  kerbside cars face the travel direction of their own lane (91 of 100 on one-way
  links, 12 of 14 on two-way). The mirrored reading would give 11. So angle 0 is nose
  along +Y, turning counter-clockwise, which is what `car_angle_from_heading` writes.
  This is a statistical check on stock data, not an in-game test.

## What the stage does with this

- **Ordinary parking** is random (-1) with flags 2 (ignore the population limit),
  alarm 10 and lock 10. Without flag 2 the town would show five cars.
  - Flag 2 removes the game's own cap, so the stage caps itself: at most 30 generators
    within 160 m of any kept generator (`ParkingBudget.within_radius`). That leaves
    most of the 110 vehicle slots for traffic.
  - Ordinary parking has no force spawn, so cars do not pop in beside the player.
- **Special places** use flags 3, as stock does for its Dodos, with alarm 0 and lock 0.
  They cover aircraft, helicopters, boats, emergency vehicles and farm vehicles.
- **Spacing.** Generators are kept apart by the sum of their radii; the random car
  takes our own estimate of 3.0 m (`vehicles.RANDOM_CAR_SIZE`).
  - The table in `generate/vehicles.py` holds names, ids, kinds and weights only.
    Radii and half sizes are read at build time from the user's install: the bounds of
    the collision embedded in each vehicle `.dff` in `models/gta3.img`
    (`read_vehicle_sizes`, read only). A model the install gives no size for takes a
    round per-kind estimate of our own (`DEFAULT_SIZES`), each a little generous. In a
    lot this leaves about one car in three bays. Lots look used, not full, as stock car
    parks do.
- **Heights.**
  - Ground: z = terrain + 0.5 m, so the game's ray finds the ground.
  - Boats: z = water level.
- **Budget.** 450 of the 500 generators. The engine's minimal script creates none, the
  slim base archive drops every stock binary IPL, and stock text IPLs have none.

## Lock Haven: what the map data offers (Overpass snapshot 2026-11-25T00:10Z)

- **Parking.** 242 surface parking areas (from the props fetch), 419,700 m² in all.
  - Median 726 m², largest 24,228 m².
  - 49 are tagged `parking=surface`, 1 `street_side`.
  - 227 parking-aisle service roads; 50 lots have mapped aisles.
  - 1 mapped `parking_space`. No `parking:*` kerb tags anywhere.
- **Driveways.** 103 `service=driveway` roads. 96 are at least 7 m long, and 22 of
  those end within 30 m of a mapped building; building coverage is thin.
- **Airfield.** William T. Piper Memorial Airport (KLHV), mapped as a node only, with
  no aerodrome outline. It sits on the east side of town, x 1800 to 2960 m in local
  metres. None of it lies in the water mask, and the terrain along both runways varies
  by under 1 m.
  - **Runway 09L/27R:** asphalt, 1155 m long, 23 m wide (tagged).
  - **Runway 09R/27L:** grass, 670 m long, 30 m wide (tagged).
  - **Taxiways:** 7, lengths 88 to 737 m, no width tags (10.5 m default used).
  - **Apron:** 1, 14,965 m², 322 x 53 m (minimum rectangle), x 2465..2789,
    y -106..-22.
  - **Hangars:** 8. By minimum rectangle: 95 x 16 m, 60 x 25, 48 x 24 ("Hangar 2"),
    37 x 22, 35 x 35, 32 x 29 ("Hangar 3"), 24 x 19 and 19 x 13 m, from 234 to
    1533 m² each.
  - One service road reaches onto the apron.
- **Hospital heliport.** 1 helipad area, 591 m², on the hospital grounds. Its terrain
  rises about 1.3 m across the pad.
- **Emergency services.**
  - Police: 1, the university police (node).
  - Fire stations: 6 inside the core, plus 1 just outside it.
  - Ambulance station: 1.
  - Hospital: 1, `emergency=yes`.
- **Car businesses.** 5 car dealers, 3 car repair shops.
- **Industrial.** 4 industrial land-use areas, 583,000 m².
- **Water sites.** 1 slipway (a service road to the river). No marinas, no piers.
- **Farms.** No farmyards. The `farm` rule therefore places nothing in Lock Haven.
  Barns in the buildings data are not used as farm sites; that would be a small
  extension.

## Generators for Lock Haven (default rules, budget 450)

The total is 450: the budget is full. Of these, 422 are random cars, 25 have fixed
models, and 3 are Dodos.

| Rule | Count | Vehicles |
|---|---|---|
| `lot` | 371 | random |
| `space` | 1 | random |
| `dealer` | 36 | random, 6 per dealer, 2 per repair shop |
| `driveway` | 14 | random |
| `industrial` | 13 | benson 5, boxville 3, burrito 3, mule 1, pony 1 |
| `fire` | 6 | firetruk |
| `airfield` | 3 | dodo x3, on the KLHV apron in front of the hangars, noses toward the taxiway |
| `police` | 2 | copcarru |
| `ambulance` | 2 | ambulan (ambulance station, hospital) |
| `helipad` | 1 | maverick |
| `boats` | 1 | dinghy beside the slipway |

What the budget and the layout did:

- Lot bays before the budget: 3573 after keep-out and spacing.
- Lot layouts: 186 lots laid out in rows along their long axis, 50 along mapped
  aisles, 1 from a mapped space, 5 too small for a bay.
- The busiest point has 30 generators within 160 m (the cap).
- Kerbside parking, switched on, adds none: no residential street is drawn wide
  enough for traffic lanes plus a 2.2 m parking lane.
- 74 driveways have no house near their end.

The Dodo is not a special case. The `airfield` rule puts aircraft on every apron, and
the first aircraft at each aerodrome is the `light_aircraft` kind's primary vehicle,
the Dodo (id 593). The second and third are picked by weight from Dodo 4, Cropduster
1, Stuntplane 1, and here both came out as Dodos too.

## Integration note (wired in: `realterrain.py --parked`; generators now go in the script by default, see `spikes/12-zones-parked-airfield.md`)

All of the following runs after roads, water, buildings and props have been decided,
on the final graded height grid.

```python
from saearth.fetch.parking import fetch_sites, sites_bbox
from saearth.generate import parking as gpark
from saearth.generate.vehicles import check_vehicle_table, read_vehicle_ids
from saearth.writers.ipl import IplCar, car_angle_from_heading, write_ipl

sites = gpark.build_vehicle_sites(
    fetch_sites(Path(library) / "cache", *sites_bbox(frame, extent)).raw, frame, extent
)
ids = read_vehicle_ids(Path(install) / "data" / "vehicles.ide")   # read only
problems = check_vehicle_table(ids)                                # report; [] on 1.0 US
plan = gpark.decide_parking(
    features,                   # gprops.build_prop_features(...) already made for props
    sites,
    graph=road_graph,           # the cleaned graph (same one props gets)
    buildings=building_set.buildings,
    water=water_bodies,         # gwater.build_water_bodies(...)
    obstacles=[(p.x, p.y, gprops.CLEARANCE_M.get(p.category, 1.0)) for p in props_plan.placements],
    available=ids,
)
z = gpark.generator_heights(plan.generators, ground, water_level)
cars = [
    IplCar(g.x, g.y, float(h), car_angle_from_heading(g.heading), g.model_id, -1, -1,
           g.flags, g.alarm, g.door_lock, -1, -1)
    for g, h in zip(plan.generators, z, strict=True)
]
write_ipl(cars, maps / "parked.ipl")    # and list "IPL DATA\MAPS\...\parked.ipl" in gta.dat
```

- **`ground(x, y)`** is the same terrain function the props use (`terrain_height` on
  the graded grid, clipped to the core).
- **`water_level(x, y)`** is the water level at a point. Use the water carve's
  `WaterCarve.levels_at_nodes` (the level at each height-grid node inside water,
  -inf on land), sampled at the nearest node. Take the highest finite value among
  the four surrounding nodes so a boat near the bank does not read -inf. Only boats
  need it. Lock Haven has one boat.
- **One file.** All 450 lines go in one text IPL. It needs no IDE lines, because
  vehicle ids are defined by the stock vehicles.ide.
- **Report** `plan.after`, `plan.by_model`, `plan.peak_within`, `plan.notes`,
  `plan.rejected` and `problems`, as the props stage does.
- **Restarts.** Generators load only on the first new game after the exe starts (see
  above). The unattended harness should see them, but this was read, not tested.
  - The plugin's autostart (`plugin/src/main.cpp`, `WatchGameState`) clears the
    menu flag at the start-up front end, which takes the exe's first-new-game path.
  - That path runs `CGame::Initialise`, the same load that brings in the map's own
    IPLs.
  - After a restart or a loaded save there are none, or the save's old set.
- **Testing in game.** Put the player, not the camera, near a lot.
  - At the start of a game, and after each respawn, everything within 160 m of the
    player spawns at once (see above).
  - After a teleport, ordinary cars appear only in the 140-160 m ring, while the
    player is not moving away. Force-spawn generators (the special places) appear at
    once.
  - So to photograph a lot, start or respawn near it, or teleport about 150 m away
    and wait a second before turning the camera on it.
  - For the Dodo, the KLHV apron is at about (2500, -60) in local metres.
- **Zones.** Random cars take the stock zone and popcycle at those coordinates until
  the zones stage exists, so the mix may look like whatever stock zone covers the
  map's coordinates.

### Airfield surface: what the road and grading stages should do with `plan.airfield`

`plan.airfield` (also `gpark.airfield_surface(sites)` on its own) is an
`AirfieldSurface`:

- **`strips`:** `AirStrip` records.
  - `kind`: `runway` or `taxiway`.
  - `points`: an (n, 2) centre line in local metres.
  - `width_m`, plus `width_source`: `tag` from the `width` tag (metres or feet), or
    `default` (runway 30 m, taxiway 10.5 m).
  - `surface`: `asphalt`, `grass`, ... or None. Also `ref`, and `length_m`.
- **`areas`:** `AirArea` records.
  - `kind`: `apron`, `helipad`, or `runway`/`taxiway` when mapped as an area.
  - `rings`: even-odd rings in local metres.
  - `surface`.
- **`aerodromes`:** (feature ID, name, rings or None for a node, centre).

How to consume it:

1. **Grading (`_roadgrade`).**
   - Treat every strip as a road edge of its width with no camber and no grade limit.
     Its target height is a straight line between the median terrain heights of its
     two ends (runways) or the terrain smoothed over 100 m (taxiways).
   - Flatten each `AirArea` to one level: the median terrain inside it, or that of the
     strip it touches.
   - Blend the edges over about 15 m, as roads do. At Lock Haven the terrain under
     both runways already varies by under 1 m.
2. **Surface mesh (`_roadmesh`).**
   - Paved strips (surface none, `asphalt`, `concrete`, `paved`) and aprons get a road
     surface without lane markings and without kerbs.
   - `grass` runways (09R/27L) should only be graded, and keep the terrain's grass
     surface type.
3. **Collision.** The same surface type as roads (tarmac) for paved strips, so planes
   roll. Grass for grass strips.
4. **Path nodes.** None. Runways must not carry traffic. Leave them out of the vehicle
   path graph; they are not road edges in the graph today and should stay so.
5. **Overlaps.** Where a road edge crosses a strip or an apron (at KLHV, one service
   road reaches the apron), the airfield level wins inside the strip and the road
   blends to it.
6. **Props.** Keep props off the strips and the apron: add the strips to the
   props carriageway index, or add aprons as keep-out areas.

The parked-vehicle stage already keeps aircraft 3 m clear of every strip edge and
inside the apron.

## Not tested in game

All of it. In particular:

- that a text IPL listed in gta.dat with a `cars` section creates generators under
  ModLoader;
- the angle convention (nose +Y at 0, counter-clockwise);
- the ground ray from z + 0.5 m on our terrain and road meshes;
- that 30 generators within 160 m, with flag 2, leave enough vehicle slots for traffic;
  what happens when the vehicle pool fills (the reversed code removes the vehicle
  nearest the camera; not seen in game);
- random models in whatever stock zone covers our coordinates;
- the Dodo standing on the apron and taking off from runway 09L/27R; the Maverick on
  the hospital pad; the dinghy's z at the river's level;
- tractors driving off by day (no farmyards in Lock Haven, so no tractors either);
- generator behaviour after a restart or a saved game.
