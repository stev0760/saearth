# Spike 67: field fence physics, back to the stock ranch fence

Date: 2026-11-28. Map: Rural Test, the spike 63/65 test build
(`local/spikes/b63/library/maps/rural-test/build`), installed by hand as the
spike folder `saearth-spike-b67nf`, its `data/object.dat` and `fieldfence.col` swapped
between runs. All launches muted through `tools/spikes/run_unattended.py`, no `gta_sa.exe`
running before, no `report`/`ahead`. **0 FAULT in all eight runs.** Runs R3 to R6 and R8
used a temporary debug build of the plugin (per-frame car speed, damage intensity and the
state of nearby objects during `push`); it was taken out again and the plugin source and
`plugin/build/saearth.asi` (`0d1e5f7f`) put back byte for byte.

Words: **measured** (logged), **seen** (picture), **inferred** (my reading).

## Decision

The owner: "Fences are supposed to stop a car." Field fences now use the stock Red County
ranch fence `cxreffencesld` with the user's **unmodified stock object.dat row** (mass 150,
uproot 1000, damage multiplier 0.7, breakable 200, response 0) and its **unmodified stock
collision**. The build no longer writes a fence row into the map's `object.dat`
(`kitglue.field_fence_rows` and `FIELD_FENCE_ROW` removed, `pipeline.py` no longer passes
a replacement). The model and collision are still copied from the user's `gta3.img` as in
spike 65 (its IDE is dropped by the slim base) and defined before the first IPL line, so
the stock row applies. Not rebuilt here: the next build of any map with field fences
picks it up (the map's own `object.dat` then has no fence line of ours).

## Stock row on our map (R8, measured; Landstalker, 1,700 kg)

Speeds are the car's measured speed at contact (debug plugin).

| Launch | Contact speed | Piece | Car |
|---|---|---|---|
| head-on 5 m/s | about 4 m/s | unhurt (health 794 of 1000) | stopped dead |
| head-on 10 | 10.1 | **broken** (health 0, no collision) | stopped (2.6 m/s left, then 0) |
| head-on 15 | 15.1 | see note | stopped dead |
| head-on 20 | 20.1 | **broken** | stopped dead |
| head-on 30 | 30.0 | **broken** | stopped dead |
| 30 degrees 5 m/s | 3.4 | unhurt | slides along it |
| 30 degrees 10 | 8.3 | unhurt (health 859) | slides along it, keeps speed |
| 30 degrees 20 | 17.4 | unhurt (health 701) | slides along it, keeps speed |
| 30 degrees 30 | 30.0 | **broken** | goes on about 2 m, then stopped |

Note k15: no damage record was logged for that hit (the car stopped at the face); whether
the piece broke was not caught.

So the stock fence **stops a car at every speed head-on**; from about 10 m/s it also
breaks, but the hit that breaks it still takes the car's speed. Glancing hits slide along.
This matches the owner's "fences stop a car".

Also measured in R8 (stock row):

- **Broken pieces vanish** (gaps in `s67-r8/look_smashed150.png`, seen) and **come back**:
  the only test car was left 500 m away, the player waited there 60 s and came back on
  foot: 40 of 40 pieces within 95 m stood in place, upright, with collision. Some broken
  pieces were already back before the trip, while the player was still within 40 m but
  facing away (inferred: the game turns an off-screen object back into its dummy).
- **On foot**: walking into a piece, the player is stopped at it and the piece stays.
- **Nothing falls by itself**: 40 of 40 pieces static and upright before the trip, 5 of 5
  on the steepest run of the map (0.93 m step, (2656, 2462)) after 20 s there.
- **Frame time** round the test spot while smashing (sampled during the launches): median
  1.9 ms, p99 9.4 ms, worst 51 ms once; objects pool at most 44 of 350. The dozen-piece
  run at the densest spot (-120, -120) was done in R6 with a light row: median 2.1 ms,
  p99 9.5 ms, objects pool 46.

## Why the custom row of spikes 65/66 did not work (for the record)

- Spike 66's 5 and 10 m/s cars never touched the fence: after the forced 250 ms of a
  `push` launch the car brakes at about 23 m/s² with no brake, handbrake or input
  (measured at about 600 fps), and both stopped 0.8 to 3.7 m short.
- When a car did reach a piece with a light row, the piece was freed, but its stock
  collision (five boxes down to the post feet, no spheres) left it acting as a fixed wall
  (measured: car reversing after the hit). Lifting the collision 0.4 m and adding spheres
  made a light row let the car through (R4 to R6). Not used: the owner wants stock.

## Files

- `engine/src/saearth/build/glue/kitglue.py`, `engine/src/saearth/build/pipeline.py`,
  `data/kit/stock-kit.txt`: the stock row is kept, no custom fence row.
- Shot lists and helper scripts: `local/hold-67/`; pictures and logs:
  `local/shots/s67-r1` .. `s67-r8`; variants: `local/spikes/b67/`.
- `python tools/dev.py check`: 1,921 passed, 14 skipped.
