# Spike 64: raised pools, smashable field fences and the first desert map, in game

Date: 2026-11-28, morning. Follows spike 63 (commit b672240).

Every launch ran muted through `tools/spikes/run_unattended.py`, with no `gta_sa.exe`
running before it and without the `report` or `ahead` commands. SilentPatch 1.1 was loaded.

Words used:

- **seen**: in a picture or the runtime log;
- **measured**: logged numbers;
- **inferred**: my reading, not checked.

## 1. Dummy pool 5,000, double-link nodes 10,000

**Changes:**

- `plugin/src/main.cpp`: `kDummyPool = 5000` (was 4000) and `kPtrDoublePool = 10000`
  (was 8000). They are written at the same verified sites as before (`push 2500` at
  0x5510CE, `push 3200` at 0x550F81).
- `roadsignglue.DUMMY_POOL = 5000` and `poolguard.DUMMY_BUDGET = 4850`, with the
  poolguard docstring.
- `plugin/README.md`: both pools added to the raised limits.
- `python tools/dev.py check` passes: 1,914 passed, 14 skipped. That includes the test
  that reads `kDummyPool` from `main.cpp`.
- Plugin md5 `0d1e5f7f`.

**In game (seen):** the installed Lock Haven, built for 4,000, ran with 0 FAULT. The log
says:

- `double-link nodes 10000 (stock 3200), dummy pool 5000 (stock 2500)`;
- `the map places about 2879 dummies (built for a pool of 4000); running pool 5000: ok`;
- pools at game init: `dummy 2879/5000`, `ptrdouble 3097/10000`.

**Cost:** the largest free address-space block at game init fell from 706 to 657 MB
(measured, the same map).

## 2. Smashable field fences (Rural Test, `local/spikes/b63/...`)

The build was installed as spike folder `saearth-spike-b63nf`. The six installed maps were
left alone; Lock Haven was switched on again afterwards.

The build was made for the 4,000 pool. At game init: dummy 3,850 of 5,000, double-link
nodes 4,242, objects 0. 0 FAULT in all five runs.

### Look at the gate (2319, 1682) (seen, `fences-first/gate.png`, `gate_air_01.png`)

- The pieces stand **upright, stepped down the slope**, along both sides of the service
  way. The gate gap is left open where the way passes.
- They read as a **dark board fence** (close vertical slats on rails), not as an open
  ranch fence of two or three rails. That is the look of the stock `DYN_F_R_WOOD_1`/`_1b`
  models.
- In the air view one piece stands across the line, at the end of a run.

### Driving into the fence (measured, `near` before and after)

| Hit | Seen |
|---|---|
| Launched at 14 m/s from 14 m away, square on (the gate run at x 2310) | The car reached the fence at about 8 m/s and **stopped dead against it**; the fence held (`gate_hit.png`) |
| Launched at **25 m/s** from 8 m (x -150 run) | **The piece broke** (it went invisible and stopped colliding); the car went through and on 8 m to a house porch (`fast_hit.png`) |
| 12 launches at 25 m/s along the dense runs | **10 of 12 pieces broke**; objects pool 57 during the smashing; 250 fps in the picture frame; 0 FAULT |
| `drive` along the fence line at 14 m/s (the harness holds the speed) | No piece broke: the forced speed passes the car through. A harness limit, not a game result |

**So** the pieces are smashable, but only by a fast car. Below about 10 m/s they stop the
car the way a wall does. These are the stock object.dat rows for these models (break by
collision; mass 50,000). This may be stricter than the owner expects of a "smashable
ranch fence" (inferred).

### Densest spot (-150, 2038) (measured)

- 31 to 35 fence objects within 40 to 45 m.
- Objects pool 52 to 68 while driving there, 57 after smashing 10: far below 350.
- 250 to 333 fps in the picture frames; 0 FAULT.

### Leave and return (measured)

- **Not back.** The 10 broken pieces were still broken after 40 s at 400 m.
- Two more broken pieces were still broken after 45 s at 2.1 km (`s64-f5`).
- A broken piece stays invisible and without collision at its place.
- At 400 m the cars I left were also still there, so that area had not streamed out.
  The 2.1 km try should have streamed it out, but the pieces did not come back.
- Lock Haven's knock-over sign posts did come back at 400 m (spike 62).
- **Inferred:** the stock breakable objects keep their broken state longer, or need the
  sector to be dropped entirely. Not settled.

### Five close-up spots (seen, `fences-first/`)

| Spot | Seen |
|---|---|
| Crop rows (-315, -810) | rows of low green plants on dry soil with tall dry grass clutter: **reads as a crop field** |
| Ploughed field (1793, -2736) | bare brown dirt: reads as ploughed/fallow; no furrows at ground level |
| Pasture (2710, -2865) | an even green grass field; **smooth rather than rough** |
| Hedge line (2165, -21) | a single row of trees along a crop field's edge, the rows curving with the field (`hedge_air_01`) |
| Farmyard (1397, -2058) | a dark wooden barn with double doors; from the air **red barns with green roofs and round bales** at their walls (`farmyard_air_01`): reads as a farmyard |

## 3. The first desert map: Socorro, New Mexico (`local/spikes/b63/...`)

Installed as spike folder `saearth-spike-socorro`, new game. One run of about 8 minutes,
**0 FAULT**.

**Pools at game init:**

- building 9,065;
- dummy 2,609 of 5,000;
- double-link nodes 2,757;
- pointer nodes 60,256;
- largest free block 736 MB.

**Pictures:** `local/shots/desert-first/`, all `local/shots/s64-desert/`.

| Check | Seen |
|---|---|
| Downtown (-1359, -47) | brick and stone blocks on a paved square. From above, the blocks between houses are **bare tan dirt, no lawns or grass clutter**. The street trees are the north-east preset's round green crowns, the one thing that looks un-desert (`downtown_air_01`) |
| Bosque (633, 266) | a thick belt of broadleaf trees along the river, bare sand dunes right beside it (`bosque_air_01`). The river water was not in frame |
| Irrigated fields (125, 1625), (125, -1492) | **crop rows** and a green pasture strip in tan land, a field road, a tree line along the canal (`fields_n_air_01`) |
| Scrub hills (2273, 266) | tan ground with sparse dry grass tufts; no junipers or bushes in view at the point (`scrub`). Density is low, as intended (inferred) |
| Sand and cacti (-1125, 875) | **saguaro-like cacti and dry bushes** standing in a row along the field edge, sand ground (`sand_cacti`) |
| Joshua tile (-1625, 2875) | dry grass and two leafy trees by a brick building; edge barriers in view; no Joshua trees at that point |
| The ring from the air | west: **desert-coloured far land and mountains**, with green only on the irrigated patches and the town (`ring_west_01`). From the east hill the sweep was lost in the harness's dust cloud (below) |
| Dusk (clock 19) | still full daylight at 19:00 (the season's sun); the town reads warm and dusty (`dusk_town_01`). A later hour would be needed for dusk |
| Sandstorm (weather 19, forced) | a **yellow-brown haze**, the far buildings faded (`sandstorm`). The cycle's own sandstorm hours were not waited for |
| Frame rate | a benchmark-style line across town and valley (4.3 km, 22 m/s): **510 fps**, p99 4.95 ms, worst 23 ms, streaming at most 105 MB. Air views over town 150 to 330 fps |

## Harness notes

- **The dust cloud.** In many `sweep` air views on every map a large tan cloud appears
  ahead of the camera (Cochem, Rural Test, York, Socorro). It comes with the sweep: the
  player is carried below the camera. Inferred: the player's falling or landing dust. It is
  not a map effect.
- **`drive`** forces the speed and does not test collisions; use `push` with a negative
  speed (a launch) for crash tests.

## Work copy at the end

- No `gta_sa.exe` running.
- **Lock Haven active**; the six maps installed as before; no spike folder.
- **Plugin `0d1e5f7f`** in the work copy and in `plugin/build`.
- No harness files: the `saearth-shots` folder was moved to `local/hold-64/`.
- The marker files these runs wrote in save folders were moved to
  `local/hold-64/test-saves/`.
- Unchanged:
  - `saearth-reports.txt` (140 lines) and its folder;
  - every save (md5 listing);
  - `saearth-user/gta_sa.set` (put back with its time);
  - Documents (listing identical).

## Files

- Changed:
  - `plugin/src/main.cpp`;
  - `plugin/README.md`;
  - `engine/src/saearth/build/glue/roadsignglue.py`;
  - `engine/src/saearth/build/poolguard.py`;
  - this note.
- Shot lists and logs: `local/hold-64/`.
- Pictures: `local/shots/s64-*`, `local/shots/fences-first/`, `local/shots/desert-first/`.
