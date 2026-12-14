# Spike 108: water drawn wrongly where it is not a broad flat body

Date: 2026-12-14. Test places: Cochem, Bellefonte, Lock Haven (the control), from
`docs/test-places.md`. Engine: this branch on `main` at 8e3fc47 (generator 36; the fix
needs a generator bump when it is merged). Builds in a private library copy, pictures in
the night game copy, every run unattended and muted (`audio muted` in each runtime log).

A night survey of the generator 36 maps saw two water faults:

1. At Cochem, a long stretch of the Moselle in front of the old town is a bare river bed
   with thin streaks of water. Its edges are straight.
2. At Bellefonte, Spring Creek is a chain of flat blue zigzag strips on a grass slope
   between two railway lines, with small detached blue patches nearby.

## 1. Cochem: the dry stretch (fixed)

**Cause.** A ground tile is drawn after the water while it fades in near its draw
distance, so its carved bed paints over the river. The game flags a model as
underwater only when its collision box reaches under world Z 0. Inland water stands
well above Z 0, so our tiles were never flagged.

### What was ruled out

These were checked from the stored build state, with no rebuild:
- **The water cover.** The stored cover draws the whole river. Every mapped water cell
  over the stretch has ground below its level and a rectangle over it (57 quads, 219
  corners).
- **The heights.** The final heights (the world cut) and the drawn tile meshes (the
  DFFs) agree. In the tile in question (x 0..250, y -500..-250), the bed lies 3 to
  4.5 m under the water in both the drawn model and the stand-in.

### What was seen in game

- **Distance sweep** along the survey's camera line (`water-cochem-dist`):
  - with the tile's centre at 132, 168, 206 and 247 m, the river is full;
  - at 309 m it shows the dry bed and streaks (the survey's picture);
  - at 393 m, where only the stand-in is drawn, it is full again.
  The tiles' draw distance is 299 m, so the fault is the fade band.
- **A camera straight down over the tile** (`top_tile252`) showed the same dry bed in
  the corner of the view that was in the fade band.

### Why, read in gta-reversed (as documentation)

- `RenderScene`, with the camera above water, draws in this order:
  1. the opaque world;
  2. the fading models flagged underwater;
  3. the water;
  4. the other fading models.
- `CFileLoader`'s object instance load sets `m_bUnderwater` when the collision box's
  bottom plus the placement Z is below 0.
- A stand-in with one child inherits the flag, and it shares the child's collision.
- Fading models still write depth, so water behind a fading bank stays hidden.
- Stock coast models reach under the sea at Z 0 and are flagged, which is why the stock
  map does not show this. A map's sea at Z 0 behaves the same way, so on sea maps the
  fault would show only on inland water.

### The experiment

In the installed copy, the collision boxes of the 59 Cochem tiles under drawn water
were extended under Z 0, nothing else changed (`water-cochem-colhack`). The dry stretch
was gone in `air_centre_fromE`, `air_centre_fromN` and `top_tile252`.

### The rule (`build/tilework.py`, `below_water_cover`)

- A model of a tile gets one more collision-bounds point, 1 m under game Z 0, when both
  hold:
  - its drawn box overlaps a drawn water rectangle;
  - its lowest vertex is below that rectangle's level.
- The point sits over the middle of the model's box.
- Every other model keeps its collision entry byte for byte.
- The water rectangles reach the tiles through `TileContext.water_planes` (map x, y,
  game Z).
- Tests are in `test_tilework.py`:
  - a model under water reaches under Z 0;
  - a dry model, a model above the water and a model already under Z 0 get nothing;
  - the same answer every time.

### What changes in the output

This is a change in the tiles stage's input to the collision writer; the writer itself
is unchanged. In each of the three test builds, only `data/maps/saearth/terrain.col`
differs from the build before it. The full-build manifests were compared file by file.

| Map | Models whose bounds changed | Water quads (limit 301) | Corners (limit 1021) | Block list (limit 700) |
|---|---|---|---|---|
| Cochem | 61 of 2644 | 57, unchanged | 219 | 145 entries |
| Bellefonte | 97 of 2590 | 288, unchanged | 1017 | 332 |
| Lock Haven | 150 of 2506 | 273, unchanged | 1010 | 409 entries |

**Build time.** The rule is one min/max per model. Full builds took:

| Map | Before (other load) | After |
|---|---|---|
| Cochem | 247 s | 222 s |
| Bellefonte | 267 s | 255 s |
| Lock Haven | 291 s | 261 s |

Another agent was building on the machine, so these numbers are noise, not a speed-up.

### Seen in game after the full build

Cochem (`water-cochem-after`, the survey's lines and the distance sweep):
- the river is full in `air_centre_fromE`, `air_centre_fromN`, `fromE_f100` and
  `top_tile252`;
- `fromE_f085` and `fromE_f120` are unchanged.

Lock Haven, the control (`water-lock-haven-pa-after` against the survey's
`night-lock-haven-pa`):
- the river looks as before in the air views;
- in `water_bank_far`, a faint lighter patch in the near river before is now even
  water. That patch was the same fault in a milder form.

**Not measured:**
- the frame rate. The flagged tiles' bounding spheres grow downward, so the game culls
  them a little later;
- any change in how a stand-in and its model swap;
- whether the stand-in pictures change. No difference was seen in these pictures.

## 2. Bellefonte: the zigzag creek (not fixed; proposal below)

**Cause.** This is in the data, not the renderer: the same zigzag is drawn with the
fix (`water-bellefonte-pa-after/air_centre_low`).

Spring Creek is a narrow polygon river on a slope:
- its levels are a few long flat reaches, each 450 to 850 m long, each flat at the
  lowest level it spans;
- the narrow-channel rule cuts single grid nodes to 0.8 m under the reach level;
- the 12.5 m terrain triangles between a cut node and its uncut neighbours dip under the
  flat level only in a wedge;
- the cover draws water exactly there, which gives the sawtooth.

Measured in the stored terrain state, for the reach in the survey's view (relation
7136036, reach 12, level 222.23 m):
- its polygon's grid nodes stood 1.7 to 8.1 m above the level before carving;
- 47 of its 132 nodes were never lowered, because a 2 m-wide vehicle way runs about 8 m
  from the creek;
- the road protection is half the width + the shoulder + one cell diagonal, about 20 m
  each side;
- so the creek is a chain of notches cut into a slope, beside a road that keeps its
  ground.

**What the earlier fix did here.** The fade rule removed some loose patches in
`air_centre_fromS` (the collision-box experiment, `water-bf-colhack`). The patches that
remain are real dips of the drawn ground under a reach level.

**How the budget is spent:**
- 49 of Bellefonte's 51 water regions are narrow channels (under 20 m mean width);
- they take 284 of its 288 quads;
- 166 quads are 4 m wide or less;
- 24 of the 25 regions dropped for the budget are narrow;
- 1017 of 1021 corners are used.

For comparison, Lock Haven has 18 narrow regions, which take 27 of its 273 quads.

**The best a sloping stream can look in this game** is a staircase of flat pools. Each
pool is a band of water in a shallow, flat-bottomed channel, and the pools meet at
weirs. Every pool costs its own quads and corners.

**Tried offline, not kept.** A narrow polygon river treated like a buffered centreline
(no cut where the ground stands more than 3 m above the level) was re-run from the
stored state; the offline re-run reproduces the stored cover exactly:
- it removes this reach's zigzag only by drawing no water there at all;
- it leaves zigzags wherever the cut is under 3 m;
- quads 289, corners 1019.
It trades one wrong look for a missing creek.

### Options for the owner (a redesign, not done here)

- **A. Channel cross-section.** Cut narrow channels as a band two grid nodes wide with
  a flat bottom at a fixed depth under the reach, with no single-node notches. This
  gives a continuous 12.5 to 25 m band of water with stepped edges. It needs road
  protection beside creeks to give way, or the creek to move off the road's footprint.
- **B. Shorter reaches on narrow streams.** Use a step of about 1 m instead of 2.5 m,
  so the channel stays shallow under its banks. This costs more quads and corners, and
  Bellefonte is already at its limit, so it only works together with C.
- **C. A budget rule for slivers.** A narrow region whose cover is mostly quads under
  6 m wide is drawn as a creek-bed texture with no water, or dropped earlier. This
  frees quads for the water people see.
- **D. Creeks as ground.** A stream under a set width is never game water: a darker,
  wet-looking bed texture along its line, perhaps with a few pools at mapped weirs.
  This is the cheapest option, and it matches how small stock creeks read from the air.

A and D together are probably the best look for the cost; B alone does not fit the
budget.

## 3. Cork

Not checked. The survey's `water_bank_far` picture, mud banks and a jagged quay edge,
was not looked at, and Cork was not built.

## Left over

- The Bellefonte creek (options above).
- Cork, and the frame-rate check of the fade rule (Lock Haven benchmark).
- At Cochem the riverside promenade (x 200..272 near the old town) lies 6.7 m above the
  water and carries hidden spill under it. It reads as a bank, and was not looked into
  further.
