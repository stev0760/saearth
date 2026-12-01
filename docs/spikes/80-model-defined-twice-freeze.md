# 80: the game freezing for good near a fuel station (a model defined twice)

Date: 2026-12-01.

## What was seen

The owner asked for a build of Astoria (the test place in `docs/test-places.md`). I built
it with the dev engine (0.7.9 code, generator 17) and toured it in my test copy of the
game, unattended and muted. The tour stopped after the jump to the place `police_0`
(1538, 343): the game drew no more frames and logged nothing more, with no fault. A
second run, starting with that jump, froze the same way about 20 frames after arriving.

## How it was found

- **Threads.** While the game was frozen, a small script (ctypes: suspend each thread,
  read its context, resume) sampled every thread 40 to 60 times.
  - Two threads were at 100 % of a core: the game's main thread, and one in
    ModLoader's `std.stream.dll`.
  - The main thread stayed between 0x40E170 and 0x40E38D and around 0x4076C0, called
    from 0x40E7D5, 0x53BF10 (`CGame::Process`) and the plugin's frame hook.
- **The loop.** gta-reversed, read as documentation only, names these
  `CStreaming::ProcessLoadingChannel` (0x40E170) and `CStreaming::RetryLoadFile`
  (0x4076C0). `RetryLoadFile` re-reads a streaming channel in a loop until the read
  succeeds.
- **The channel.** Reading the game's two streaming channels (`ms_channel`, 0x8E4A60):
  - Channel 0 was loading streaming index 19843, read status 254 (a read failure),
    with its retry count past 21 million and rising.
  - The model's streaming entry had no position and no size: no file is bound to it.
- **The model.** In the map's `terrain.ide`, id 19843 is `cw2_garagecanopy`, the stock
  fuel-station canopy, and the same file defines it again as id 19795.
  - The fuel stage placed the canopy at (1695, 372), 160 m from `police_0`, as 19843.
  - The stand-in stage placed four more canopies as 19795.

## Cause

Three build stages copy stock models from the user's install and define them in the
map's IDE, each from its own block of ids:
- stand-ins from `FIRST_ID + 2 * tiles + 10`;
- Pay 'n' Spray sets from `+ 40`;
- fuel canopies and pumps from `+ 60`.

When two of them copy the same model, the name is defined twice. The game binds a model's
file to one id per name, so the other id has no file. Streaming that id fails, and the
game retries the read forever.

**Measured** on every build at hand, over every IDE file each map's `gta.dat` and
`default.dat` load:

| Map | Model defined twice |
|---|---|
| Astoria (dev library, 0.7.9 code) | `cw2_garagecanopy` as 19795 and 19843 |
| York (dev library) | `cw2_garagecanopy` as 19798 and 19843 |
| One of the owner's packaged-app maps (0.7.6) | `cw2_garagecanopy` as 19795 and 19843 |
| Lock Haven (dev and packaged 0.7.8), Kiruna, Cochem, Bellefonte, Jinka, Murmansk, Rural Test | none |

On those maps only the canopy's two copies share a name. The only other repeated name,
`clothes01`, is in the stock `default.ide` itself (the clothing slots); it is the game's
own and harmless.

**The F7 freeze of spike 77** (the owner's 33rd fast jump, at a clothes shop) froze the
same way: an "application hang" with no fault address. Whether it had this cause is not
known. That map's current build has no model defined twice, and the build he froze on is
gone.

## Fix (generator 18)

- **One definition per name.** `ids.merge_definitions` runs on the IDE lines the stages
  add, before the section closes. A later line for a name already defined is dropped,
  and that stage's placements take the first line's id. If the two lines differ in
  anything but the id, the build stops with the two definitions (`DefinedTwice`).
- **A check on the finished map.** Right after `gta.dat` is written, next to the
  existing check for placements of undefined models (spike 77), `definitions_twice`
  reads every IDE file the map loads. The build stops if one of the map's own
  definitions gives a name a second id, or an id a second name. Repeats inside the stock
  files alone are left alone.
- The build log says which models were merged ("stock models copied by two stages share
  one definition: cw2_garagecanopy").

## Tested

- `dev.py check`: 2,091 passed, 16 skipped (lint and types clean). New tests
  (`test_model_definitions.py`):
  - Astoria's case merges to one line, and the fuel placement takes the stand-in's id;
  - nothing changes when there is nothing to merge;
  - a model copied with another definition is refused;
  - the finished-map check finds the map's own repeats, ignores stock-only repeats, and
    finds a clash with a loaded stock file by name and by id.
- **Astoria rebuilt** with the fix in the owner's dev library: 713 s, generator 18. The
  log reports the merge. `terrain.ide` defines `cw2_garagecanopy` once (19795), and
  `fuel.ipl` places it as 19795. The build passed the new check.
- **In game, by me** (test copy `local/spikes/smoke/work-copy`, muted, the runner's
  place jumps; pictures in `local/shots/astoria-after/`):
  - the jump to `police_0`, the fuel station at (1695, 372) with a camera on its
    canopy, two more fuel stations, a Burger Shot, the slipway and two Pay 'n' Sprays;
  - all 9 pictures were taken, with no freeze and no fault;
  - the canopy stands with its pumps and pole sign.
- **Before the fix**, the same jump froze the game twice (`local/shots/astoria-tour`,
  `astoria-tour2`, `astoria-hang`). The thread samples and the channel reading are in
  `local/spikes/astoria/`.
- **Not tested:** the owner's affected map and York, rebuilt; that needs their rebuild
  with the fix.
