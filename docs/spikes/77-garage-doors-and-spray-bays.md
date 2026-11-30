# 77. Garage doors that close the opening, and a spray bay that says what it is

Date: 2026-11-29. Version 0.7.2. Nothing here was run in the game: the owner was
playing on the machine, so the game could not be launched. What is said about the game
is read from an earlier picture, from the stock data and from the reference notes, and
is marked so.

## What the owner saw

Report 165 on his new map (packaged 0.7.1): a Pay 'n' Spray that was "super jank. not
even enclosed with a door, not clear what it is, and says pay n spray nowhere. it works
but barely." It was the bay of spike 74 section 12: where the stock spray garage
building does not fit, three concrete walls and a flat roof round the service's garage
box, with no door.

His word on the fix: "The point was the door, and the games pay n spray sign."

## Why a bay had no door, and what was wrong with the doors that were there

Spike 74 left the door off the bay by choice, not after a test. Looking for the reason,
I opened the picture that spike took of a house garage in game
(`local/shots/m74-lh4/garage_view.png`): the stock door stands in the middle of the
driveway, edge-on to the opening, half in the ground, tilted. So no built garage had a
working door.

Cause, read from the code and the stock data:

- The door spot (`garagepads.shell_mesh`) was right: the middle of the open side.
- The door was written at that spot with the heading "out of the garage" and at floor
  height. A door model is a slab across its own Y axis with its origin at its middle:
  `DYN_GARAGE_DOOR` has a collision box of x -0.14 to -0.005, y -3.14 to 3.17,
  z -1.66 to 1.71 (the catalogue of the user's own files). Heading "out" put the slab
  along the driveway; floor height buried its lower half.
- How the game moves a door (reference notes, 0x44A4D0 and 0x4479F0): it raises it by
  0.48 of its height and tips its top towards the door's own +X, about its own Y. It
  takes the garage's door flags from the garage line; ours use flag 1 (up and over), as
  the stock countryside Pay 'n' Spray does.
- How the stock game stands a door (measured: the stock garage `CEspray` and the
  placement of its door `CE_spraydoor1` from the user's files, in the frame of
  `spray_garages.StockGarageSet`): heading 90 degrees from the direction into the
  garage, so its own +X points into the garage; 0.12 m in front of the garage box; its
  middle 1.90 m above the box floor (its collision box is 3.82 m high).

## What is built now

- `garagepads.shell_mesh`: the door spot is the middle of the open side, 0.1 m inside
  it (`DOOR_IN_M`), on the ground there, with the direction out of the garage.
- `build/glue/garagepads.write`: the door model is turned by `DOOR_TURN_DEG` (-90: its
  own +X into the garage, as the stock door) and lifted by `DOOR_ORIGIN_UP_M` (1.66).
  For every built garage: safe house garages and bays.
- A bay is no longer passed as doorless. Its walls stand 0.6 m out from the 5 m box
  (`BAY_SIDE_M`, was 0.3), so its opening is 6.2 m, the same as a garage built onto a
  house; the stock door is 6.31 m wide and 3.37 m high.
- The sign: a board on the front edge of the bay's roof, centred on the opening, 3.6 m
  wide and half as high, with the game's own Pay 'n' Spray picture (`laspryshpsig1`,
  256 x 128, the sign on the stock spray garages `sw_SHED02` and `laesprayshop`). The
  look table names it (`sign_pay_n_spray` in `data/textures/stock-looks.txt`, names
  only); the build reads the picture from the user's install and writes it only into
  the build folder, like every other stock look. A bay whose sign picture is not found
  stands without a sign.
- Colors: pale walls under a dark roof (`BAY_TINT`).
- The build switch `garage_doors` still switches all doors off (CLI and MCP
  `switches`; the app's panel does not show it).

## What was checked

- Unit tests (`engine/tests/test_garage_pads.py`): the door stands on the ground with
  its own +X into the garage; a bay has a door; the sign stands on the roof's front
  edge, faces the street, reads left to right, is never wider than the opening; the
  build asks the install for the sign's look.
- Against the real files, without the game: the bay of report 165 written through the
  glue into a scratch folder. The door came out at heading 143.9 with its own +X into
  the garage and its own Y along the opening; `saegpad.txd` holds `sae_gs_spray`,
  256 x 128, read from the install.
- `python tools/dev.py check`: 2,063 passed, 14 skipped.

## Not seen in game

- A door on a built garage that opens, closes and lets a respray happen. The mechanism
  is the stock one and the placement now follows the stock door's, but nobody has
  watched it.
- The sign on a bay.
- Whether the game still finds the door's garage when the door stands 0.1 m in front of
  the box. The stock door stands 0.12 m in front of its box, so this should hold; the
  routine that decides (0x44A240) is not in the reference notes.

## Read back from the owner's rebuilt map (0.7.2, not in game)

The owner rebuilt his map with the packaged 0.7.2. Read from the built files
(`garagepads.ipl`, the garage lines of `shops.ipl` and the house file, `saegpad.txd`):

- 16 drive-in garages, 16 doors, 6 signs; the texture file holds the stock sign
  picture (256 x 128).
- Every door has its own +X into its garage. A bay built onto a business and a house
  garage have the door 0.10 m in front of the box; a bay in front of a business has
  it 0.10 m inside the box. The door's origin is 2.0 to 2.6 m above the box floor.
- Two faults that were there before 0.7.2 showed up in the numbers:
  - **Two bays for one pick.** Six picks: two took the stock garage building, four
    did not, and the four had six bays between them. A pick whose stock building
    does not fit got a bay on the side of its business (`garage_bays`) and was
    still handed to `plan_garages`, which put a second box, and so a second bay, in
    front of the business when the forecourt was deep enough. Fixed in 0.7.3
    (`houses.bay_pick_ids`, the `skip` of `plan_shops`): the side bay only.
  - **Three garages with no garage in them.** Twelve safe house picks, nine houses;
    the three picks that made no house (no reachable door) still had the mapped
    garage building beside them turned into a drive-in shell. No garage line goes
    with it, so its door never opens: a shut garage beside an ordinary house. Not
    fixed; the shell should not be made when the house is not.

## Seen in game by the owner (0.7.2), and the rework in 0.7.4

The owner tried his starter house's garage and a spray bay on the rebuilt 0.7.2 map
(reports 166 to 170). This is the first time a door on a built garage was seen in game.

Works: the door stands upright across the opening and opens as he walks up.

Wrong, in his words: "extremely jank looking":

1. "it's the wrong garage door - it's rusty and industrial looking" (`DYN_GARAGE_DOOR`).
2. "it's too wide for the garage" (6.3 m door, 5.6 m garage).
3. "the garage is not completely enclosed - visible gap at the top of the box".
4. "ground is not level at the garage floor" (the floor was the sloping grass).
5. The door did not close on a car parked inside. Read from the built files: his
   garage's walls are 5.6 x 12.2 m, the game's garage box was 5.0 x 6.5 m at the front.
   He parked at the back, so the car stuck out of the box; the game does not close a
   hide-out's door on a car that sticks out.

The spray bay he then found "has the same issue". His pictures of it (reports 171 to
173, the 0.7.2 build) also show what works there, seen in game for the first time:

- the game's Pay 'n' Spray sign stands on the roof over the door, faces the street
  and reads the right way round;
- the door closes on the car and the respray runs ("New engine and paint job: $100"
  on screen with the door coming down), and the door stands shut afterwards.

What 0.7.4 builds (`generate/garagepads.shell_mesh`, `house_garages._fit`):

- **The door fits the garage, not the other way round.** A front wall with an opening
  5 cm smaller than the door on each side and at the top; the door stands behind it.
  The roof's underside is 0.45 m over the door's top (`LINTEL_M`), so the height
  follows the door. A door wider than the open side is left out and the front stays
  open.
- **Which door.** A house garage: `burbdoor2`, the stock countryside safe house garage
  door (4.82 x 2.60 m, a pale sectional door with a row of windows). A service bay:
  its service's own door from `data/services/stock-doors.txt` (`CE_spraydoor1`,
  4.53 x 3.82 m). Sizes are read from the catalogue of the user's own files at build
  time (`glue/garagepads.door_specs`); only a model with the garage-door flag and an
  `object.dat` line is moved by the game.
- **The floor.** A level slab 3 cm over the highest ground under the garage, and an
  apron from its front edge down into the ground (6 m out per metre of fall, 2 to 6 m).
  The door stands on the slab.
- **The roof** is closed at its four edges.
- **The box is the whole inside of the walls**, as the stock game's boxes are, from
  0.5 m under the lowest ground to the stock height over the highest.
- A bay's walls stand 0.3 m from its box again (0.6 m was for the wide door).

How the stock game stands its own doors (measured, the user's files; door against the
nearest side of its garage box):

| Door | Garage | Own +X into the garage | In front of the box side | Door size |
|---|---|---|---|---|
| `CE_spraydoor1` | `CEspray`, type 5 | yes | +0.12 m | 4.53 x 3.82 |
| `laespraydoor1` | `sprLAe`, type 5 | yes | +0.18 m | 4.21 x 4.04 |
| `burbdoor2` | `burbdo2`, type 26 | yes | +0.12 m | 4.82 x 2.60 |
| `burbdoor` | `burbdoo`, type 29 | yes | -0.09 m | 6.78 x 2.60 |
| `cjgaragedoor` | `cjsafe`, type 16 | yes | +0.02 m | 6.17 x 3.56 |
| `santagard_LAw2` | `beacsv`, type 17 | yes | +0.10 m | 6.17 x 3.56 |
| `CE_safedoor01` | `CEsafe1`, type 32 | yes | -0.02 m | 4.50 x 3.05 |
| `mul_LAS` | `duf_LAS`, type 1 | yes | -0.04 m | 6.31 x 3.37 |

All eight garages have door flag 1 (up and over), as ours do.

Checked without the game: unit tests (the front wall round the door, no gap over it,
the level floor, the apron, a deep garage as one box); the starter garage's shape and a
bay planned with the real door sizes, written through the real writer and drawn offline
(a plain render, not the game). NOT seen in game yet.

Still open from that session: the game froze (Windows "application hang", no fault
address) on the owner's 33rd fast F7 jump, during the scene load at a clothes shop
900 m from any built garage. Cause not known; to try: a jump straight to that place.

## 0.7.4 crashed the game on launch; 0.7.5

In game, the owner (0.7.4 build of his map): the game crashed when the game started
loading, every time. `saearth-runtime.log`: fault at 0x5B51F7 reading address 0x30,
at game state 8, called from the placement loader.

- 0x5B51F7 is the first loop of `LinkLods` (0x5B51E0, reference notes), which reads
  the LOD index of every instance an IPL's `inst` section just loaded. Reading 0x30
  from a null pointer means one instance was null: `LoadObjectInstance` returns null
  for a model id that no loaded IDE defines.
- A map's `gta.dat` loads the game's generic and interior IDE files and the map's own,
  not the stock exterior ones. 0.7.4 placed `burbdoor2` (13188) and `CE_spraydoor1`
  (13028) by their stock ids, which only a stock exterior IDE defines. `DYN_GARAGE_DOOR`
  had worked because `dynamic2.ide` is a generic file. I did not check where a stock
  model's definition comes from in a map before placing one: my mistake, and the unit
  tests could not see it.

What 0.7.5 does:

- `glue/garagepads.write` defines each door model it places under an id of the map's
  own, copies its model file from the user's gta3.img and its collision into
  `garagepads.col` (the way the stock spray garage's models are brought in), and writes
  the definitions to `garagedoors.ide`.
- That IDE is listed before the first `IPL` line of `gta.dat` (`before_first_ipl`):
  the game reads `object.dat` there and gives a row only to models defined by then
  (spike 44), and without its row a door is a wall, not a moving object. The doors' rows
  are the stock ones, found by name, and equal `DYN_GARAGE_DOOR`'s, so they take no new
  object-info slot.
- A model name may be defined only once. The stock spray garage the tool places
  defines `CE_spraydoor1` in `terrain.ide`, so a bay takes another stock door with the
  same picture, `CE_safedoor01` (4.50 x 3.05 m). A door whose name the map already
  defines is left out.
- `pipeline.undefined_placements`: after `gta.dat` is written, every placement of the
  map's text IPL files must have its id defined by an IDE of `default.dat` or of this
  `gta.dat`; if not, the build stops with an error naming the models.

Checked on real files, not in game: run on the owner's 0.7.4 build the check reports
exactly `CE_spraydoor1` (13028) and `burbdoor2` (13188) in `garagepads.ipl`; with the
new garage files written into a copy of that build's data it reports nothing, over
every placement file of the map, and `garagedoors.ide` sits one line before the first
`IPL` line.

**To look at in game:** the stock Pay 'n' Spray building the tool places gets its own
door from `terrain.ide`, which is listed after the first `IPL` line. By the rule above
that door has no `object.dat` row and would be a fixed wall. Spike 20 saw it open in
game, on an earlier layout of `gta.dat`. Nobody has driven into one since.

## 0.7.5 crashed on launch too; the first runs in game; 0.7.6

In game, the owner (0.7.5 build): the same kind of crash on launch. `modloader.log`:
unhandled exception at 0x534134 reading address 0, right after "Loading custom scene
... garagepads.ipl"; stack 0x534A15, 0x533032, 0x563257 (`CWorld::Add`), 0x5B534D
(`LinkLods`). A placed entity was added to the world with no collision model.

- Read from the installed map: `garagepads.col` held 20 models and neither door.
- Cause: one line of mine. In `glue/garagepads.write` the doors' collision entries were
  added to the collision list one line before an existing `col.models = []`, which
  emptied it. The unit tests used stand-in door files and never read the collision
  file; my checks on the real files looked at the definitions and the load order, not
  at the collision file; the end-to-end build proved only that the build finished.
- His word, fairly: "you can't just declare things fixed and NOT smoke test it and wait
  for me to manually load it in the app."

From here every garage change is launched in game before it is called fixed. A test
copy of the game folder for that: `local/spikes/smoke/work-copy` (a copy of the work
copy with one map; the owner's own copy, active map and saves are not touched).

**In game, run by me** (muted, `run_unattended.py`, the owner's 0.7.5 build of his map
with the two doors' collision entries added to `garagepads.col` by the fixed writer's
own reader, as a test of the cause, in the test copy only; pictures in
`local/shots/smoke-075p2`):

- The game starts a new game and runs (game state 9, no fault). With the collision
  missing it crashed; with it, it does not.
- The starter house's garage (`garage_front.png`): the front wall round the pale
  sectional door with its row of windows, the door filling the opening, no gap over it,
  the roof closed, the concrete apron running out from the door. As drawn offline.
- A spray bay (`bay_front.png`): the front wall and opening, the door hanging open
  under the wall over the opening, the level floor, the apron, the game's sign on the
  roof.
- Not shown by these runs: the door opening as the player walks up (at 6 m on foot it
  was shut, which the stock game also does until one is close), the door closing on a
  car parked inside, a respray in the bay. The test runner's `carat` set the car on the
  garage's roof both times (it takes the highest ground at the point), so the car tests
  told nothing; `place pay_n_spray_0` likewise landed on the stock shed's roof.

0.7.6: the collision entries stay in the list; `glue/garagepads.bare_placements` checks
the writer's own three files after writing them (every placed model the garage IDE
files define has an entry in the garage collision file) and stops the build if not; a
unit test reads the written collision file. A build-wide form of that check was tried
on the two real builds and dropped: it also named stock plants that a map defines again
and whose collision is in the game's own archive, so it would have stopped every build.

**In game, run by me, a map built by 0.7.6** (the Lock Haven test copy built from
scratch with the 0.7.6 engine, installed in the test copy of the game, muted run;
pictures in `local/shots/smoke-076`):

- The game starts a new game and runs (game state 9, no fault); `modloader.log` shows
  `garagepads.ipl` loaded. The built `garagepads.col` holds both door models.
- Three garages built onto houses (`garage1.png` to `garage3.png`): each closed by the
  pale sectional door, the front wall round it, no gap, the roof closed, the apron and
  the driveway in front.
- The spray bay built onto a business (`bay0.png`): the front wall and opening, its
  door hanging open under the wall over the opening, the level floor and apron, the
  game's sign on the roof.
- A first try of this run did not count: the test copy still had the packaged plugin,
  the dev engine refused to install the map into it ("a different version comes with
  this app"), and the game ran the map that was already active. Fixed by installing
  the dev plugin into the test copy; the test copy now needs it kept in step.
- Still not shown in game by me: a door opening and closing on a car, a respray.

## Left for later

- A mapped garage beside a safe house pick that makes no house is still turned into a
  shell (see above).
- The walls are still the tinted concrete picture, not the house's own siding.
- An open spray door hangs level a little into the wall over the opening (the door
  is 0.4 m thick).
- The stock garage building beside a business too big to replace, instead of a bay.
  Started and taken out: the placement rule checks only buildings and car roads, and a
  10 x 16 m shed 60 m along a street front can land on a square, a path or a yard.
