# Spike 62: the six maps of generator version 8, installed and smoke-tested

Date: 2026-11-28, about 04:00 to 06:30. The maps are Lock Haven, Bellefonte, Rural Test
& the rural test town, Kiruna, Cochem and York. They were rebuilt in the owner's library
(`local/library`) from commit 94dadff (generator 8: land cover and farmland on, side jobs
off), installed through the engine and smoke-tested in game. Lock Haven was then
benchmarked, and Rural Test got a benchmark-style pass on its country roads.

Every launch ran muted through `tools/spikes/run_unattended.py` (or `benchmark.py`), with
no `gta_sa.exe` running before it and without the `report` or `ahead` commands.
SilentPatch 1.1 was loaded; plugin `2661432c`.

Words used:

- **seen**: in a picture or the runtime log;
- **inferred**: my reading, not checked.

## Install

- `saearth install <map> --no-activate` for all six. York is new; the other five
  replaced their older installs.
- Rural Test stayed the active map through the install.
- The stale `build.lock` files in the library belonged to finished processes; no build
  was running.
- Then for each map: `activate`, one muted smoke run (shot lists in
  `local/hold-62/<map>.shots.txt`). At the end Lock Haven was switched on again.

## Pools and faults (logged at game init)

| Map | FAULT | Building | Dummy | Double-link nodes | Pointer nodes | Start (heading) |
|---|---|---|---|---|---|---|
| York | 0 | **11,359** / 13,000 | **3,808** / 4,000 | **4,115** / 8,000 | 73,948 / 140,000 | (-1641.9, 1008.5), 179 |
| Lock Haven | 0 | 9,899 | 2,879 | 3,097 | 79,632 | starter house |
| Rural Test | 0 | 10,523 | 2,534 | 2,710 | 78,299 | (362.7, -147.2), 98 |
| Kiruna | 0 | 10,341 | 2,624 | 2,813 | 81,854 | (1045.4, -163.2), -36 |
| Bellefonte | 0 | 10,077 | 2,158 | 2,350 | 82,233 | (328.9, -82.6), -165 |
| Cochem | 0 | 9,216 | 2,011 | 2,173 | 80,856 | (-108.4, 1219.9), -87 |

- York's building and dummy counts are the build's numbers exactly.
- York's double-link node count, unknown offline, is 4,115: about half the raised pool.
- York's streaming peak in the smoke run was 92 MB of 384.

**Starts (seen):** every map starts outdoors at its starter house, facing the street.
- **Kiruna** now starts on a street in Tuolluvaara (`kiruna/start.png`), not inside a
  hotel.
- Kiruna's radar circle was empty in that first picture and filled in later ones
  (inferred: the radar was still loading).
- Every start also shows the stock help text "Respect - Lost. You can now only run a six
  man gang!" (the stock script at a new game).

**Harness note:** three Lock Haven runs "timed out" at game state 0. The cause was my own
malformed `sweep` lines in its shot list: the runner's time allowance came out negative
and it killed the game at once. Fixed; the next run had 0 FAULT. It was not a game stall.

## Per map (pictures in `local/shots/six-maps/<id>/`, index in each)

### Kiruna

- The three buildings that had been swallowed at (-1140, -204), (1493, -945) and
  (1114, -2672) **stand**:
  - the teleport to each point landed on a flat roof with a parapet (`swallowed1`,
    `swallowed3`);
  - the air view at (1493, -945) shows the block standing on the ground (`sw2_air_01`).

### Cochem

- **(-1063, -2340):** a hill with woods, no pit (`pit`, `pit_air_01`).
- **Rail portal near (-190, -170):**
  - a freight train came along the elevated line towards the portal (`portal_train_*`);
  - whether it is seen turning inside, and the portal wall with its two openings, were
    **not caught**: my camera points missed the opening;
  - the walk towards (-190, -170) ended on the hillside beside a high wall (`portal_walk`);
  - **not settled; needs a hand-placed camera.**
- **Bridge deck at (31, -119), (55, -118), (248, -113):** concrete parapets along the
  sides, no railing across the deck (`bridge1` to `bridge3`).
- **Safe house at (-104, 1210):** the picture shows the lot and the street, not the porch.
  **Not settled.**
- **Lowered road under the rail bridge at (-173, -134):** picture `underpass`.

### Bellefonte

- **Church at (-573, -47):** the teleport landed on its roof. The air view shows it
  standing on the ground (`church`, `church_air_01`).
- **(-1033, 2665):** no raised water sheet. The creek water lies at ground level along
  its bed (`water_air_01`).
- **High Street bridge near (-300, -30):** the picture is from the road and does not
  show the water under it. **Not settled.**

### Rural Test

- **Look:**
  - the air views show the patchwork of fields, tree lines and the new woods
    (`fields_a_01`, `fields_high_01`, `strip_air_01`);
  - the ground points (300, -380) and (415, -57) are **inside woods**, not fields
    (`field_ground_a`);
  - whether the fence texture reads as rails and the rows as a crop was **not judged up
    close**: no ground view of a fenced field was taken.
- **Car into a field fence:** the launch at (300, -400) went into woods and met no fence
  (`fence_hit`). **Not done.**
- **Shopping strip (1000, 2760):** stands with walls and a roof (the teleport landed on
  the roof; the air view shows the long brick building, `strip_air_01`).
- **Ammu-Nation (233, 1332):** stands; the teleport landed on its roof. The pad and skirt
  were not looked at from the ground.
- **Old rail line near (-530, 590):** **rusty track** beside the ballast (`old_rail`).
- **Water at (-575, 562) and (-613, 614):** nothing floating; grass and woods
  (`water1`, `water2`).

### York

- **Tour:**
  - downtown blocks and rowhouses from the street and the air (`downtown`,
    `downtown_air_01`);
  - the grid (`grid_air_01`);
  - the creek valley (`creek_air_01`);
  - the whole city from 400 m (`city_high_01`).
- **The 423 m building at about (913, 2845):** a car launched west along y 2845 ran 9.5 s
  on rising ground. Whether it ran along the wall is **not settled**. The air view is
  `longwall_air_01`.
- **Frame rate in the air views:** 324 fps over the city.

### Lock Haven

- **Fields and fences at the edges:** air views of the south and east edges
  (`edge_fields_s_01`, `edge_fields_e_01`).
- **Gun shops (2) and a safe-house garage pad:** pictures `gun_shop_0`, `gun_shop_1`,
  `garage_pad`.
- **Four-way stop junction A (-342.6, -545.6):** 7, 5 and 7 cars within 40 m at three
  samples 30 s apart, most of them moving: **flows**.
- **Knock-over signs:** a car launched at 14 m/s from 8 m. Then the car, with the player
  in it, was moved 400 m away for 30 s; the player came back on foot without it.

| Post | Before | After the hit | After 400 m away and back |
|---|---|---|---|
| street-name post (225.4, -160.1) | (225.4, -160.1, 38.4) | (227.2, -161.1): knocked | **(225.4, -160.1, 38.4): standing again** |
| stop sign (267.3, -69.2) | (267.3, -69.2, 39.8) | (266.9, -69.7): moved | **(267.3, -69.2, 39.8): back** |
| dead end (771.0, -612.3) | (771.0, -612.3, 37.6) | (770.7, -613.4) | **(771.1, -613.1, 37.5): not back**, 0.8 m off |

So the name post and the stop sign come back once the area streams out. The dead-end
sign did not, in this run.

## Benchmarks

**Lock Haven, generator 8:** 3 runs, the machine quiet (other load at most 0.0 %), no
fault. Average fps, 1% low in brackets:

| Route | Lock Haven gen 8 now | Lock Haven tonight (spike 53, older build) |
|---|---|---|
| downtown | 305.2 (131.5) | 277.2 (110.0) |
| residential | 335.9 (140.0) | 301.5 (116.5) |
| country_town | 422.5 (154.3) | 377.3 (134.3) |
| forest_road | 420.6 (156.7) | 419.7 (138.6) |
| motorway | 343.4 (132.1) | 371.9 (126.8) |
| densest | 290.8 (120.3) | 299.9 (105.3) |

- Worst frame 14 to 26 ms; no frame over 33 ms.
- The new build is as fast or faster on four routes and 3 to 8 % slower on the motorway
  and densest routes, with better 1% lows everywhere.
- **Inferred:** the spike 53 runs were on a busier machine; this one ran with no other
  load.
- Results: `local/bench/s62-lh-gen8/results.md`.

**Rural Test, country roads:** one benchmark-style pass, 22 m/s, camera 5 m up. The
routes were traced from the map's own road nodes with `benchmark.py via`; shot list
`local/hold-62/nf-country.shots.txt`.

| Route | fps | p99 ms | worst ms | streaming mean / most | triangles |
|---|---|---|---|---|---|
| west farms (-2061, -1503) to (-1020, -1070) | 299 | 5.9 | 18.5 | 80 / 86 MB | 509,000 |
| east farms (587, -2279) to (1220, -1070) | 555 | 2.8 | 19.0 | 95 / 101 MB | 453,000 |
| north woods (-885, 769) to (267, 1221) | 509 | 3.4 | 19.6 | 111 / 117 MB | 357,000 |

- One run each, no frame over 20 ms.
- The land-cover trees and farmland leave the country routes between 300 and 555 fps:
  **no frame-rate problem**.

## Work copy at the end

- No `gta_sa.exe` running.
- **Lock Haven active**; the other five installed and switched off; no spike folder.
- Plugin `2661432c`.
- No harness files: the `saearth-shots` folders were moved to
  `local/hold-62/harness-shots-leftover-*`.
- The marker the plugin wrote in Lock Haven's new save folder (`older-builds-told.txt`)
  was moved to `local/hold-62/test-saves/`, so the owner still gets the "older builds"
  help box once.
- Unchanged:
  - `saearth-reports.txt` (140 lines) and `saearth-reports/`;
  - every save under `saearth-saves/` (md5 listing as before);
  - `saearth-user/gta_sa.set`, put back with its time;
  - Documents (listing identical).

## Not settled (for a hand at the keyboard or a next run)

- Cochem's portal (the two openings, walking in, what is inside).
- Cochem's safe-house porch post.
- Bellefonte's creek under High Street.
- Rural Test's fence and crop look up close, and a car into a field fence.
- York's long wall from the side.
- The Lock Haven dead-end sign that stayed down.

## Files

- This note.
- Shot lists in `local/hold-62/`.
- Pictures in `local/shots/six-*` and `local/shots/six-maps/`.
- No code changed.
