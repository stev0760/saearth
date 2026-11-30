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

## Left for later

- The stock spray door (`CE_spraydoor1`, 4.5 m wide, 3.8 m high) with a front wall
  round it, instead of the plain garage door.
- A garage wider than the door (an outbuilding the tool turns into a garage) gets a
  door narrower than its opening.
- The stock garage building beside a business too big to replace, instead of a bay.
  Started and taken out: the placement rule checks only buildings and car roads, and a
  10 x 16 m shed 60 m along a street front can land on a square, a path or a yard.
