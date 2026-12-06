# Spike 99: shopping centres, big stores and strip plazas (generator 33)

Owner, 2026-12-06: "We need a shopping center class building that can be added to the
procedural generation. I especially want the Walmart super center [on the rural test
map] to look more like how it is supposed to, rather than the red brick old warehouse
like building. When this is done, I then want to try using the MCP to fine tune the map
... But procedural first, so I know what the baseline is." Also: "bring it back to an
America focus now (and generic)". This is the procedural baseline; the assistant (MCP)
pass against real pictures comes next.

Everything below was built from a frozen copy of the code (`local/snap/mall1`, the
commit c13295a plus this work) into a private library (`local/spikes/mall99/library`,
copies of Lock Haven and Rural Test with no hand edits) and run muted and unattended in
the test copy (`local/spikes/smoke/work-copy`). The owner's library and game copy were
only read.

## Why the stores looked like old mills

- **Rural Test**: the whole centre (the supercenter, its wing of about fifteen shop
  units and restaurants) is one 21,650 m2 outline with no use on it. The land use
  around it typed it `commercial`, whose wall sets are the brick main-street blocks
  (arched windows, old red brick). A supermarket elsewhere on the map (4,100 m2, its
  only evidence a shop point inside) was typed `industrial` by its size.
- **Lock Haven**: the supercenter and the home-improvement store are mapped `retail`,
  which also takes the main-street wall sets (stone and brick with rows of windows);
  the strip mall of spike 35 is untyped and was typed `industrial` by its size.
- **On both**: the elevation data (Copernicus GLO-30) is a surface model, so a big
  store's own roof is in the ground under it: 6 to 7 m under the Lock Haven
  supercenter, about 3 m under the Rural Test one, smeared a few metres past the walls.
  The build puts a building's floor at the highest ground under its outline, so the
  floor stood metres above the car park and the walls below it were drawn as more
  storeys of windows (the "walk-out storey" rule). That is most of the "warehouse"
  look.
- Every building faced its nearest street; a store behind its car park faced the road
  at its back or side.

## What was built

- **Two classes**, `bigbox` (one big store: one tall sales floor, a 7.5 m wall) and
  `plaza` (a row of shop units: 5.5 m), in `saearth.generate.buildings.CLASS_RULES`,
  and the building values `bigbox` and `plaza` for hand edits (`edit_building`).
- **The rule** (`saearth.generate.retail_parks`, the preset line `retailpark`, in the
  four US presets): a building is a shopping
  centre when it has evidence of a shop (mapped retail; a shop point inside it, an
  OpenStreetMap `shop=*` or an Overture place in the shopping category; or commercial
  land use with a car park beside it), is at least 1,500 m2 (a row of attached shops:
  the row's shops together), and does not stand at the pavement (8 m from the
  carriageway) in a main-street row. Mapped churches, schools, industry and anything
  with three or more mapped storeys are never taken; a hand-set building value wins.
  It is a `bigbox` when it is at least 2,500 m2 and 40 m deep behind a front wall,
  with fewer than three different shops in it (told apart by the first word of the
  brand or name, so a store's own pharmacy or kiosks count once) or at least 80 m deep
  (a store with its wing of shop units mapped as one outline); else a `plaza`.
- **The front faces the car park**: the outline wall with the most car park in front
  of it (sampled out to 40 m, a car park of at least 1,000 m2 within 25 m) becomes the
  front; without one the street front stays.
- **The store's own front**: of the walls facing the car park, the long one with the
  most building behind it (`_facademesh.anchor_edge`), so a shallow wing of shop units
  beside the store is passed over. The main entrance goes there (`store_entrances`):
  the middle, or the first of two entrances at 30 and 70 % of a front 90 m or longer.
  The facade's doors, the game shop's door marker and the door walk use that spot.
- **The look** (stock textures only, names in `data/textures/stock-looks.txt`): big
  stores in grey split-face block (`ws_bigstones`, Las Venturas retail park) or cream
  ground-face block (`LAcityhwal2`) with a pair of automatic sliding doors
  (`vgncorpdoor1_512`), a raised entrance section over each entrance in white metal
  panels (`vgnmetalwall1_256`, a seventh of the front wide, 3 m over a 1.4 m parapet)
  with a canopy over the doors, four loading doors on the back wall, a pale flat roof;
  plaza units in stucco, block or a modern brick veneer (`newall10_seamless`) with
  dark shop windows (`shopwindowlow2_256`) and glazed double doors
  (`vgnmetalwall2_256`) every 12 m under a covered walk on posts, a raised section over
  the door. A big store's front wall with less than 45 m of building behind it is a
  wing of shop units and is drawn as one.
- **Standing on the car park**: a shopping centre's floor is the ground 3 m in front of
  its main door, not the highest ground under its outline; its walls are plain from
  the foundation up and every door, shop window and loading door stands on the ground
  in front of its own bay, so a sloping car park gets a stepped storefront, and the
  canopies and raised sections step with them.
- **Its name**: the store's big board stands on the raised section over its main
  entrance (`signs.SignSite.portal`), not on the wall behind it or on the wing; in a
  store with no name of its own the store itself (a place tagged supermarket,
  department store, home improvement and the like) takes the big board before its
  tenants (`signs._big_store`).
- **A business in it** (a game shop picked there) keeps the store's front and walls
  (`business.front_styles`) instead of turning the whole front into one shopfront.
- Lists that name classes take the new ones: the dumpsters behind commercial
  buildings, the poles' skip of commercial streets, the big name boards, the
  commercial land-use group.
- **A Pay 'n' Spray in a shopping centre** (owner, 2026-12-06, on the first pictures:
  "The pay n spray being placed right in the middle of the door of the shopping center
  ... is hilarious and broken ... likely because of the tire center in that plaza ...
  just having it placed in a usable spot is acceptable"). A garage service whose stock
  building cannot stand in for its building gets a drive-in bay built onto that
  building (spike 74); on a shopping centre the bay now goes against an outside wall,
  end and back walls first, nearest the service's own point (its tenant: here a tyre
  shop), never within 15 m of a store entrance, opening away from the wall with a
  driveway to the nearest drivable way (`retail_parks.bay_sites`,
  `house_garages.built_garage(sites=)`). Before, the bay went to a corner of the
  building's oriented rectangle, which on this stepped outline is the notch at the
  supercenter's entrance.
- **Stock signs** (owner, 2026-12-06: "make sure all the replacement stores get their
  proper In game name and sign when applicable. I thought I saw some generic looking
  SubUrban signs"): the stock-fronts table had no stock sign for the SubUrban and
  Didier Sachs clothes shops, so their fronts carried a board drawn by the tool with
  the brand's name in a plain typeface. They now take the game's own pictures:
  `ws_suburbansign` (the San Fierro store's board) and `diderSachs01` (the airport
  boutique's logo), as Binco, Victim, ProLaps and ZIP already did. Gyms, bars and car
  dealers keep the place's real name (no stock gym sign was found); as before
  (owner, 2026-12-02), a shop the player cannot enter never shows a game brand.

## Where it applies

- **The shopping-centre rule and look**: wherever a map takes one of the four US
  presets: the US (locales `us` and `us-west`), every country without a locale of its
  own (`locale default` takes `ne-us-small-town`, Canada among them), and the biome
  presets a locale does not override (arid `sw-us-desert-town`, mediterranean
  `us-california-town`, boreal and temperate `ne-us-small-town`). The other locales'
  presets have no `retailpark` line and do not change.
- **On every map** (generic by design, under the generator bump): the big board of an
  unnamed large building goes to a big-store place in it (a supermarket, department
  store, home improvement) before its other places; the SubUrban and Didier Sachs
  fronts take the game's signs; a garage whose open side stands right on its way in
  (0 m) counts as reached from it (`house_garages._fit`; a house garage there is rare).

## Offline replay (the stored builds of generator 23 and 24, before any build)

| | Lock Haven | Rural Test |
|---|---|---|
| big stores | 7 (the supercenter, the home-improvement store, two supermarkets, the lumber yard, a tool store in the plaza row, one untyped) | 4 (the centre, the supermarket typed `industrial` before, two untyped) |
| plazas | 6 (the strip mall of spike 35, the plaza row's anchors, the farm store, a dollar store, a car dealer) | 4 |
| facing their car park | 11 | 3 |

The first replay took downtown Lock Haven rows (Main Street shops 4 to 7 m from the
carriageway behind their sidewalk) with a 3 m pavement test; the test is 8 m and
applies to a whole attached row, and none is taken now.

## In game

A build of each map in the private library after each round of fixes (passes 1 to 7;
passes 2 and 6 were stopped when a fix landed), each installed in the test copy and run
muted and unattended with the same cameras (`local/spikes/mall99/lh.shots.txt`,
`rt.shots.txt`: from the car park, at the door, from the air, from the side, at each
store's main entrance); game state 9 and no fault in every run. Pictures in
`local/shots/mall-lh-before`, `mall-rt-before` (the older builds already
in the test copy) and `mall-lh-1`, `-3`, `-5`, `-7` and `mall-rt-1`, `-3`, `-4`, `-5`, `-7`.

- **Before**: the Lock Haven supercenter was a pale stone block with four rows of
  windows; the Rural Test centre one red brick block 350 m long with four rows of
  arched windows (the walk-out storeys under a floor set on the roof bump).
- **Pass 1** (the classes, fronts and looks): both read as big boxes, block walls, a
  sliding door, raised metal-panel entrance sections, the store's name on a board.
  But the floor still stood on the roof bump: on Lock Haven the doors had been moved
  down to the car park (the rule of spike 30) while the canopy and raised section stayed
  up at the floor; on Rural Test the main door stood on a stoop with stairs and the
  wing's shop windows floated 4 m over its car park. The board stood beside the raised
  section. A Pay 'n' Spray bay stood in front of the supercenter's door.
- **Pass 3** (the floor at the ground in front of the main door, every bay on its own
  ground, the board on the section, the store signs): Lock Haven's supercenter and
  home-improvement store have their sliding doors at the car park's level under the
  raised section with the canopy, the name centred on the section; the strip mall of
  spike 35 and the plaza row are rows of shop units under a covered walk, the Binco
  (spike 35's charity shop) with its yellow awning at its door. Rural Test's wing has
  its shop windows at its car park's level, the covered walk stepping with the ground.
  The spray garage was still at the main door: its bay found no place (below).
- **Pass 4** (the bay rules): the Pay 'n' Spray is a bay built onto the back wall of
  the wing with the game's sign, opening onto the car park behind it; the main
  entrance is clear. The big board carried a tenant's name (the outline has no name of
  its own and the board went to whichever place came first) and stood beside the
  raised section (a business's reserved stretch of wall moved it to a slot).
- **Pass 5** (the store's own name first, the section's board always over the main
  door): Lock Haven's supercenter shows its name large and centred on the raised
  section over the sliding doors. On Rural Test the section stayed blank: the
  supercenter's place also matches the 24/7 service, so it is a business site whose
  own board was to show the name, and the name boards left its places out; that board
  was never drawn (the building already had a business front). A big store now keeps
  its places for the name boards (`shopnames.sign_skips`). On Lock Haven the Binco at
  the strip mall's door had its yellow awning but no Binco sign: the plaza's raised
  section over the same door, 0.35 m proud of the wall, hid the board. A business at a
  shopping centre's door now shows its board on the section's face above the roof (a
  plaza) or on the wall beside the section (a big store, whose own name is on it), its
  awning at the door (`bizfronts.front_parts(styles=)`).
- **Pass 7** (the final code, both maps): Lock Haven's supercenter, home-improvement
  store and the downtown supermarket carry their names on their raised sections, the
  supermarket's 24/7 sign on the wall beside its section; the strip mall's Binco shows
  the game's Binco sign on the plaza's raised section over its door with the yellow
  awning at the door, and a pizza shop in the plaza row its board on its unit's
  section. Rural Test's supercenter shows its own name large on the section over the
  sliding doors, the wing's units stand at their car park's level under the stepped
  covered walk, the Pay 'n' Spray is a bay with the game's sign on the wing's back
  wall opening onto the car park there, and the plaza's bar shows its board on the
  section over its door. Game state 9, no fault, both maps.

Why the bay found no place in pass 3, read from a replay of its rules on the stored
build: the built-garage rule asks for a street within 60 m of the building's middle,
which a 350 m centre never has, and the door finder's streets leave out parking aisles,
so no wall of the centre had a "road" in front of it. A shopping centre's bay now skips
the first test and counts the car park as its way in (`houses.lot_access`); its
tenant's own point is taken from the map data (the pick stands at the building's
middle). A garage service in a shopping centre takes its bay or nothing: no forecourt
and no garage box at the store's door.

## What it does not do

- **The surface model's roof bump stays in the ground.** The store now stands on the
  car park and its doors on the ground in front of them, but the ground under and just
  around a big building is still raised (the car park rises towards the walls on
  Lock Haven by up to 2 m within 10 m). Removing building bumps from the elevation
  data (a ground filter, as the BeamNG tool does with `dsmground.py`) would change
  every map's terrain; it is the owner's call.
- **One outline, one height**: a store mapped together with its wing of shop units
  takes the store's 7.5 m wall over the wing too.
- **No garden centre, cart corrals, pickup canopy or brand colours.** The look is
  generic; brand likenesses are the owner's own business on his own map (the MCP pass).
- **The covered walk's roof reads as striped from above** (the metal-panel look on its
  top face); seen from the car park it is the canopy's fascia.
- **The SubUrban and Didier Sachs signs were not seen in game**: neither test map has
  such a pick. The textures were read from the install (contact sheets) and the look
  names resolve; a wrong name would show as "no sign texture" in the build log.
- **What the assistant (MCP) can change on a store today**: its building value
  (`bigbox`, `plaza`, or another class), wall set, roof and shopfront, height and
  storeys, and where a service spot stands. Not yet: splitting an outline (a store and
  its wing mapped as one: adding buildings is not supported), moving a store's
  entrance, or the raised sections, canopies and paint.
- A game shop picked in a big store takes the store's main entrance as its door; in a
  plaza its door is the middle of the front, not its own unit (the assistant's
  `move_service_spot` can move it).
