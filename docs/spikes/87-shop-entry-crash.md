# Spike 87: the game closing on the way into a shop on a dense map (PT-3)

The owner, playing Cork on 0.8.0 (2026-12-02): the game closed as he walked into a
Burger Shot. His logs (`saearth-runtime.log`, `modloader/modloader.log`, 18:33) show an
access violation reading address 0 at 0x005381A5.

## Cause

Read from the logs, gta-reversed and the 1.0 US exe:

- 0x005381A5 is inside `CFileLoader::LoadObjectInstance` (0x538090), reached from
  `CIplStore::LoadIpl` (0x406080), `CStreaming::ConvertBufferToObject` (0x40C6B0) and the
  entry-exit code (0x440xxx): the game was loading the placement files of the interior.
  The registers (`eax` and `esi` 0) fit a null entity whose first virtual function is
  called: `new CBuilding` gave nothing, because the Buildings pool was full.
- The first lines of the same log say why: `pools at game init: building 12400/13000`.
  The build lets a map's own static placements fill 12,400 of the stock pool of 13,000
  (`poolguard.BUILDING_BUDGET`), and a dense city is thinned to exactly that. So Cork
  starts every game with 600 free slots.
- The stock interiors' static pieces are buildings too, and they do not come one shop
  at a time: every interior placement file whose box holds the door's point loads at
  once (`CIplStore::SetIplsRequired`, read in gta-reversed). Walking into a shop needs
  hundreds to more than a thousand slots (table below).

This is the sister of the barber crash of 2026-11-29 (the Dummys pool, fault at
0x538103 in the same function), which the plugin answered by raising that pool to
8,000. It is not a fault of the Burger Shot, its missing sign, or Cork: any shop on any
map whose own placements come near the budget does it. A town does not: Lock Haven's
build counts 10,105 buildings, so 2,895 slots were free and its shops always worked.

## Reproduced

In the smoke copy (`local/spikes/smoke/work-copy`, Cork at generator 24, the 0.8.0
plugin), muted, a shot list that puts the player at `burger_shot_5` and walks him into
the door (`local/spikes/pt3/repro.shots.txt`): the game closed on the first try with
the same address, the same registers and the same stack as the owner's log
(`local/shots/pt3-repro/saearth-runtime.log`). A second run did the same.

## How many slots an interior takes

Counted from the stock files (`local/spikes/pt3/interior_pools.py`): the 26 interior
placement files in `gta_int.img` hold 4,434 buildings and 664 dummies in all; one file
holds up to 304 buildings.

An attempt to predict the need per door from the files' boxes
(`local/spikes/pt3/interior_load.py`) came out too low: 935 for the Burger Shot, where
the game took 1,601. The game's box of a file is not the box of its placements'
points, and the difference was not chased. The numbers that count are the ones
measured in game, with the pool raised, as the difference between the pool at game
start and inside the interior:

| Interior (Cork's entrance) | Buildings taken | Dummies taken |
|---|---|---|
| Burger Shot (`FDBURG`) | 1,601 | 179 |
| Well Stacked Pizza (`FDPIZA`) | 1,601 | 179 |
| Cluckin' Bell (`FDCHICK`) | 1,455 | 175 |
| Barber (`BARBERS`) | 1,430 | 241 |
| Pro-Laps (`CSSPRT`) | 1,301 | 90 |
| Ammu-Nation (`AMMUN1`) | 799 | 81 |
| 24/7 (`X7_11S`) | 694 | 77 |
| Gym (`GYM1`) | 581 | 116 |
| Starter safe house (`SVSFSM`) | 457 | 57 |

Seven of the nine are more than the 600 slots Cork had; only the gym and the safe house
fit.

## Fix

The runtime plugin raises the Buildings pool from 13,000 to 18,000, the same way it
raises the Dummys pool: the operand of the `push 13000` before `new CBuildingPool` in
`CPools::Initialise` (0x55105F; the only dword 13000 in the exe's code section). The
build's budget stays 12,400, so a map's files do not change. 18,000 leaves 5,600 free
above the budget, more than all 26 interior files together (4,434), so it holds
whatever the game chooses to load together. `IplDef` stores building indices as int16,
so the pool must stay below 32,768.

The plugin also writes a `PROBLEM` line at game start when fewer than 4,500 building
slots are free (an old plugin with a new dense map, or a limit that could not be
raised), so a log sent with a report says it at once.

Not changed: the build's budget. Lowering it instead would thin dense cities harder
for nothing.

## Seen in game

With the new plugin in the smoke copy, muted, on the same Cork build:

- The same walk into `burger_shot_5` ends inside the Burger Shot, at the counter with
  customers (`local/shots/pt3-final-FDBURG/FDBURG_inside.png`, area 10): building pool
  14,001 of 18,000, no fault. This run used the final plugin.
- One entrance of each of the nine kinds of interior Cork's map uses was walked into,
  one game run each (`local/spikes/pt3/tour.sh`, summary in
  `local/spikes/pt3/fixed-summary.txt`; these runs used a first build of the fix with
  a pool of 16,000): no fault in any, and the status line inside each names the
  interior's area. The table above is from these runs.

The owner's own game copy was not touched; it still has the 0.8.0 plugin.

## Not proven

- A Binco, a Zip, a SubUrban, a police station and the other interiors Cork has no
  entrance for were not walked into. The pool has room for all interior files at once,
  so no new case is expected.
- Maps other than Cork. York (11,767 buildings at game start in spike 59) would have
  had 1,233 free, fewer than a Burger Shot takes: its shops were at risk too.
- A new map with the 0.8.0 plugin still closes the game; Setup offers the plugin
  update, and the new `PROBLEM` line names it only with the new plugin.
