# Spike 110: creeks as ground, channels with a smooth shore (options D and A of spike 108)

Date: 2026-12-14. Test places: Bellefonte (the zigzag creek), Lock Haven and Cochem (the
controls), from `docs/test-places.md`. Engine: this branch on `main` at 8df404a
(generator 37). The generator version is not bumped here; it is bumped when the branch
is merged. Builds in a private library copy, pictures in the night game copy, every run
unattended and muted (`audio muted` in each runtime log).

The owner chose options D and A of spike 108, section 2 (2026-12-14): a stream under a
set width is never game water but a creek bed in the ground (D); a narrow channel at or
over that width is cut as a band at least two grid nodes wide with a flat bottom (A).

## What was run

- **Offline replays first.** The stored terrain state of each map (the earlier water
  library) was loaded and `carve_water` and `cover_water` run again from the road-graded
  heights, as spike 108 did. With the code unchanged the replay gives the stored cover
  exactly at Bellefonte and Cochem. At Lock Haven it does not (276 quads against 273):
  its one slipway's profile is stored already lowered, so the replay plans the ramp a
  second time. Lock Haven was therefore compared replay against replay, and then by the
  full build.
- Debug drawings of the cover (terrain shade, polygons, band nodes, rectangles) over
  the zigzag reach, scratch only.
- **Full builds** of the three maps in the private library, one at a time.
- **In game**: the survey's camera lines (air views of the centre, the water bank views)
  and close views of my own: from the bank at eye height, 25 and 60 m up along the
  line, a bridge over a creek, a stream that became ground, one that got a channel, a
  channel left out for the limits, a road beside a channel. Folders under
  `local/shots/`: `creek-bellefonte-pa-after` (first look), `-after2` (darker look),
  `-final` (the branch as committed), `creek-bellefonte-pa-before` (the same close
  views on the generator 37 build before this change), `creek-lock-haven-pa-after`,
  `creek-cochem-after`.
  - The close views' heights come from the new ground, so on the old build the
    eye-height ones sit inside the old banks and show nothing useful. For before and
    after, compare the survey's air views (`night-bellefonte-pa`).

## The rules (`generate/water.py`)

**Narrow** stays as before: a river or canal reach (region) whose mean width (twice its
area over its outline on the 2 m lattice) is under `CHANNEL_WIDTH_M` (20 m).

**The handover, `CREEK_WIDTH_M = 13.0`.** Within each body the reaches are taken in
downstream order (`estimate_levels` numbers them so). A narrow reach is a *creek* while
neither it nor any reach upstream of it measures 13 m; else it is a *channel*. A stream
so changes at most once, from creek to channel, going downstream: Spring Creek's reaches
measure 11.6, 10.4, 14.1, 10.8, 14.2, 10.8 m in a row, and a per-reach rule would switch
it between ground and water every few hundred metres.

Why 13 m: the least band of water the 12.5 m terrain grid can draw is one terrain cell
between two rows of cut nodes. A stream narrower than a cell is drawn wider than it is.
Half a metre over the cell keeps the decision off the cell size itself: two bodies
measure exactly 12.5 m. On the three maps no stream measures between 12.8 and 13.6 m.
The value is for the owner to tune in game.

**D, creeks (`creek_regions`, `_creek_beds`).**
- A creek's nodes are land: no water level, no bed mask, no lip, no quads. It never
  enters the cover, so it costs no quads, corners or block-list entries.
- Its bed: the terrain cells its water runs through. Their nodes are lowered, except
  the ground of a road that is not a bridge (half width plus shoulder), so the bed runs
  on under bridges. Lowered nodes are only those of *whole* cells (all four corners free;
  `_band`), so there is no single-node notch.
- The bed follows the lowest ground upstream, never rising downstream: along the
  centreline (else the principal axis) in 25 m bins, the running minimum of each bin's
  lowest node, less `CREEK_DEPTH_M` (0.5 m). No node goes more than `CREEK_MAX_DEPTH_M`
  (1.5 m) under its own ground.
- Its look: the new surface class `CREEK_BED` on every cell it runs through, with the
  look `creek_bed`: the river bed's stones (`sw_stones`, from the user's install) tinted
  dark, 44,42,36.
  - Its collision surface is `P_RIVERBEDSTONE` (154): loose ground with no plants.
  - The stock `WATER_RIVERBED` (38) that river beds use is flagged as water in
    `surfinfo.dat`, and `IsWater` makes cars and peds behave as in water (gta-reversed,
    read as documentation).
- A road crossing a creek is not listed in `roads_in_water`, and a slipway never ramps
  into one.

**A, channels, first round (`_channel_nodes`, `_band`; replaced by the smooth shore, see the last part of this spike).**
- Of the terrain cells a channel's water runs through, only whole cells are cut: all
  four corners at `CHANNEL_DEPTH_M` (0.8 m, as before) under the reach level. Every cut
  node is so a corner of a whole flat cell, and the band is at least two nodes across.
- The general bank-ramped carve no longer touches narrow reaches.
- **Roads, the stated rule.** The ground of a road that is not a bridge (half width
  plus shoulder) is never cut. Beyond it, the road's protection (one more cell diagonal,
  as before) yields to the channel where the lowest road surface within that reach of
  the node stands at least `ROAD_DRY_M` (0.5 m) over the channel's level. A road that
  runs low beside the water keeps all of its protection. The road keeps its own graded
  profile, and the cover still never draws water over a road less than `ROAD_DRY_M` over
  it.
  - Where corners stay protected, the band takes the free cells around them: the channel
    shifts off the road's strip within the cells the stream runs through.
- **Cover.** For a group of channels the cover draws only the band's cells, and the
  fringe fill never raises a band node.
  - With the fill allowed, a diagonal band of single 12.5 m cells had every piece under
    the minimum rectangle and was filled away whole: the gaps of the old zigzag again.
  - With the wedges where the band's edge slopes up to the bank included, each wedge
    cost a sliver quad: 207 quads 4 m wide or less at Bellefonte, about 90 quads a
    reach.
  - Without the wedges a reach costs 25 to 45 quads.
- **The budget.** A channel the stock limits leave out is drawn as a creek bed instead
  of disappearing: its nodes are restored, then lowered to its creek bed, and its cells
  take the creek look.
- Reach lengths and levels are today's: the flat cut is under every reach's level
  everywhere along it, so no reach needed changing.

Broad rivers and lakes go through the same code as before. A test checks that the
handover leaves a broad river's heights, nodes and rectangles identical.

## Numbers (full builds)

| Map | Quads (301) before / after | Corners (1021) | Block list (700) | Regions dropped | Creek reaches (D) | Channel reaches (A) drawn / as creek beds |
|---|---|---|---|---|---|---|
| Bellefonte | 288 / 294 | 1017 / 1016 | 332 / 330 | 25 / 8 | 33 | 10 / 6 |
| Lock Haven | 273 / 269 | 1010 / 998 | 444 / 438 | 14 / 2 | 16 | 0 / 2 |
| Cochem | 57 / 57 | 219 / 219 | 150 / 150 | 1 / 1 | 0 | 0 / 0 |

"Before" is the stored generator 37 build of the earlier water library.

Bellefonte in detail:
- All 288 quads before were narrow water: Spring Creek 177, five other streams 107,
  and a small reservoir 4.
- After: Spring Creek alone takes 294. Ten of its 16 channel reaches are drawn as
  continuous bands; reaches 4, 7, 14, 15, 16 and 17 are creek beds. Its first two
  reaches (11.8 m) are creeks.
- The five tributaries are creeks.
- Of the dropped regions, 6 are those channels and 1 is a reservoir dropped before too
  (`way/504486305`). The other is the small reservoir `way/862882580` (2444 m2, 4
  quads, up at 311 m). It was drawn before and is now left out: Spring Creek's channels
  outscore it for the corners. It is the one water body the change took away.

Lock Haven: the 16 canal and creek reaches are ground; the two channel reaches
(`way/1393004887#1`, `way/1393004888#2`) do not fit the limits and are creek beds.

## The controls

The water layers of the stored builds before and after, compared body by body:

- **Cochem**:
  - every rectangle is the same and the levels are identical;
  - no water node's height differs;
  - it has no narrow stream at all.
- **Lock Haven**:
  - levels are identical for every region;
  - the West Branch Susquehanna (`relation/17264773`) has the same 78 rectangles, the
    pool (`relation/17264774`) the same 105, and `relation/5424360`, `way/342404856`
    and `way/776264037` are the same.
  - Three broad bodies differ, all for a reason:
    - `way/1393004889` (a 25 to 45 m river) goes from 18 to 40 quads. Its reach 0 was
      dropped for the corner budget before; the corners the creeks freed now draw it.
    - `way/1393004886` (30 m) goes from 5 to 6 quads, and the lake `way/274311303`
      keeps 14 quads but one is 4 m shorter. Both lie next to a creek mouth. The
      creek's ground is now lower than the old water lip there, so where their spill
      would have been hidden under it, it would now show, and the rectangles stop
      short.
  - 113 of 11,255 broad water nodes changed height. They are the nodes of the newly
    drawn reach and of those mouths. (Inferred from the layers; not traced node by
    node.)

## Seen in game

**Bellefonte, the survey view `air_centre_low`.**
- Before (`night-bellefonte-pa/air_centre_low`): a chain of flat zigzag strips and
  loose patches on the slope.
- After (`creek-bellefonte-pa-final/air_centre_low`): one continuous band of water with
  stair-stepped edges, in a cut with stony banks. It reads as a stream.
  - The stairs are strong: the creek runs diagonally across the 12.5 m grid, and every
    step is one cell.
  - The cut is about 25 m wide, wider than the real creek.

**Close views.**
- `creek_chan_bank` (eye height on the bank): a full stream between stony banks, the
  water reaching both sides. It looks like a small river.
- `creek_bed_60up`, `creek_bed_low` (a tributary that became ground): a dark strip in
  the grass beside the railway, no water. The first look (tint 74,70,60, folder
  `-after`) read as a pale gravel path: the creek is one cell wide, and the ground
  blends each node's colour with its neighbours, so the tint is halved. The second look
  (44,42,36) reads as a dark wet strip.
- `creek_bridge_60up` (the tertiary bridge over a creek at -1282,38): the dark bed runs
  under the deck and on along the railway. The bridge stands as before.
- Lock Haven `creek_bed_60up`: a dark muddy strip through the woods, with trees kept
  off it. `creek_chan_60up` (a channel left out for the limits): a wide dark gully.
- `creek_rural_low` (Bellefonte, a creek beside a road):
  - In `-after2` the creek read as a row of stony patches. Its look then covered only
    the whole cells, and the road's ground took corners from the cells beside it.
  - With the look on every cell the creek runs through (`-final`) it is one dark stony
    strip along the road, about a cell wide.
- `creek_road_beside` (`-final`, Spring Creek beside a road and under a road bridge):
  - the band of water is continuous past the bridge;
  - the road stands above it on its own ground;
  - a few peds stand in the water, which is 0.8 m deep there.
- Lock Haven `water_bank_far`: the river as before. Cochem `creek-cochem-after`: the
  Moselle as before.

## Only read or inferred, not seen

- Whether peds and cars treat the creek bed as ground in play: no one walked or drove
  it. The surface is not flagged water in `surfinfo.dat`, and the paths stage does not
  read water.
- The radar and pause map: creek cells have their own muted blue-grey colour; not
  looked at.
- Water exits (traps) and flood banks were not looked at; both read the drawn water,
  which no longer includes creeks.
- Frame rate: not measured.
- The pickup and point-of-interest scanners still read creek outlines as water (they
  read the map data, not the build): no underwater pickup is placed in a creek. Their
  creeks are too shallow for the underwater rule, which is inferred from the code, not
  checked.

## Build time

| Map | Before (stored, other load) | After |
|---|---|---|
| Bellefonte | 252 s | 193 s |
| Lock Haven | 258 s | 189 s |
| Cochem | 216 s | 191 s |

The offline replay of carve and cover took about the same time before and after: 4.7
against 4.1 s at Bellefonte, 8.3 against 8.0 s at Lock Haven. Other builds ran on the
machine, so the full-build times are noise, not a speed-up.

## What still looks wrong or is left

- **A long diagonal channel does not fit the stock limits.**
  - A band costs about one quad per 12.5 m step. Spring Creek needs about 500 quads for
    all of its channel reaches, against 301.
  - The rule keeps the most valuable reaches as water and draws the rest as creek beds,
    so the creek alternates between water and dark bed along its length.
  - A larger handover width would make all of it a creek bed: one look, no water at
    all. A water-limit plugin would let it all be water. Both are the owner's call.
- **The channel's stair edges**: at 45 degrees each step is a full terrain cell. A finer
  grid along streams would be the fix.
- **Small water lost to Spring Creek**: the reservoir `way/862882580` is now left out
  for the corner budget.
- **The edge of a channel's water**: rectangles stop at the band's cells. Where the
  band's bottom slopes up to the bank, a strip of ground up to a few metres wide lies
  under the water's level with no water over it. In the pictures it reads as a wet
  bank, not as a gap. Not looked at closely at grazing angles.
- **The creek look on a diagonal** is a staircase of cells, softened by the colour ramp.
  A draped strip along the centreline, like the railway bed, would follow the line
  exactly.
- **A channel cut through high ground**: on a slope a reach's cut can be several metres
  deep at its upstream end, because the level is the reach's lowest. It reads as a
  trench with stony walls.

## Follow-up: the smooth shore (option A done again)

The owner rejected the stepped edge of the first round ("I strongly dislike the way the
sawtooth zig zag creek looks"). The shore of a channel must follow the stream's mapped
line, not the edge of a water rectangle or of a 12.5 m cell. The stock map works this
way: its water rectangles lie wide and run on under the banks, and the shore is where
the ground rises through the water.

### The rule as built (`generate/channelbank.py`)

- **No cut in the grid.** A channel is no longer cut into the 12.5 m terrain grid. Its
  ground is a surface in the plane, `ChannelCut.visible`, measured from the signed
  distance to the mapped outline (a centreline river's: to its line, less half its
  width):
  - **Bed.** Inside the outline, the reach's level less `DEPTH_M` (1 m).
  - **Bank.** One slope, `BANK_SLOPE` 1:2, through the shore, steeper further out
    (`BANK_CURVE`), until it meets the terrain. It never raises the terrain, except for
    a lip `LIP_M` (0.15 m) in the first `LEVEE_M` (3 m) outside.
  - **Why one slope.** The first try had a kink at the edge (a smooth ramp in, a steep
    lip out). It drew the shore as a 2 m zigzag on the finer triangles, seen in game:
    `creek-bellefonte-pa-smooth1/creek_chan_bank`.
  - **Which channel a point belongs to.** Each point belongs to the reach whose water
    lies nearest, up to `ZONE_M` (30 m), found on the 2 m lattice. Creeks are left out,
    so at a creek's mouth the ground is the channel's bank.
  - **Reach steps.** In the last `SILL_M` (4 m) of a reach before a lower reach, inside
    the outline and its lip, the ground stays `SILL_LIFT_M` (0.1 m) over the upper
    level: a weir, and the upper water ends on it.
  - **Roads.** The ground of a road that is not a bridge (half width plus shoulder) is
    never cut. From its edge the bank falls at most 1:1, measured to the road's own
    line. The first try used the 2 m road cells and drew a 2 m staircase where a path
    met the water (`-smooth2/creek_chan_bank`).
- **Cover.**
  - The cover reads that surface wherever a channel shapes the ground, for every level
    group, so broad water at a mouth sees it too.
  - A channel's water is every cell of its own ground under its level.
  - Its rectangles may spill from the shore under the banks: the banks never stand
    under its level. They stay out of the far stand-in's low ground, as before.
  - No fringe is filled for a channel.
- **Drawn ground (`channel_ground`, at the tiles).**
  - Every terrain cell where the cut changes the final ground is drawn as a finer mesh:
    6 by 6 squares per cell (about 2.1 m), on the grid's own diagonal.
  - Every cell beside one is drawn as its plain ground on the same squares. With plain
    two-triangle cells there, the edges they shared with finer cells had hairline cracks
    down to the water (`-smooth4/creek_mouth_low`).
  - The grid's nodes inside that area are lowered `UNDER_M` (0.5 m) under the finer
    ground. The grid stays in the model and its collision, hidden, and its faces there
    take a surface that grows no plants.
  - The finer faces join the tile's model and collision like a road surface:
    - faces whose three corners lie 0.5 m under the water are bed (`river_bed`,
      `WATER_RIVERBED`);
    - cut or lifted faces are bank (`bank`, `GRASS_LONG_LUSH`);
    - the rest are their cell's own ground, in its own look, tint and shading
      (`groundlook.draped_look`).
  - Bed faces start 0.5 m under the water. The first try put them right at the shore,
    and the stones showed above the water as teeth (`-smooth1`).
- **Later stages.** Rail beds and the ground settled under roads are graded after the
  water. Where they lowered the ground under a channel's water outside its outline, the
  drawn ground is kept at the lip (`planes`). The first try showed patches of water on
  the grass at a creek mouth by a railway (`-smooth3/creek_mouth_low`).
- **Kept free.** Trees (stands and crowns) and kit keep off every cell a creek bed or
  a channel's banks change (`WaterCover.bed_cells`, `SurfaceGrid.keep_off`). Kit also
  keeps off the cell beside one, where the look blends. Lock Haven's pylon in a creek
  bed (`creek-lock-haven-pa-after/creek_bed_60up`) was still there with the cells
  alone.
- **Findings.** "Water without a bridge" reads the drawn surface
  (`waterdecks.visible_water`).

**D, the creek beds, is unchanged.** It keeps its cell-wide look, whose tint blends; it
did not get the finer ground, to keep the change small.

**Water triangles in water.dat** do not help. The game keeps six of them in all
(`CWaterLevel::WaterTriangles`, `std::array<CWaterTriangle, 6>`, gta-reversed read as
documentation), and two of each one's corners must share an axis.

### Numbers (full builds, the branch as committed)

| Map | Quads (301) | Corners (1021) | Block list (700) | Regions dropped | Creek reaches (D) | Channel reaches drawn / as creek beds |
|---|---|---|---|---|---|---|
| Bellefonte, before this spike | 288 | 1017 | 332 | 25 | 0 | (zigzag) |
| Bellefonte, first round | 294 | 1016 | 330 | 8 | 33 | 10 / 6 |
| Bellefonte, smooth shore | 280 | 1015 | 347 | 4 | 33 | 14 / 2 |
| Lock Haven, smooth shore | 268 | 994 | 437 | 2 | 16 | 0 / 2 |
| Cochem, smooth shore | 57 | 219 | 150 | 1 | 0 | 0 / 0 |

- **Bellefonte.** The rectangles now lie wide under the banks, so Spring Creek takes 14
  of its 16 channel reaches as water instead of 10. Reaches 7 and 17 are creek beds.
- **Bellefonte, still dropped.** The two small reservoirs: `way/504486305`, dropped
  before this spike too, and `way/862882580` (2444 m2), which was drawn before it.
- **Finer ground at Bellefonte.** 2319 cells changed, 3840 drawn finer in all, 276,480
  triangles, 3096 grid nodes lowered under them.
- **Lock Haven.** Its two channel reaches still do not fit the corners left over by its
  river and pool, so it draws none as water. Both are creek beds, as in the first
  round.

### The controls

Compared body by body against the stored builds before this spike.

- **Cochem.** Identical: every rectangle, every level and every water node's height.
  There is no narrow stream at Cochem.
- **Lock Haven, unchanged.** The levels are identical. The river (`relation/17264773`,
  78 quads), the pool (`relation/17264774`, 105) and `way/342404856`, `way/776264037`
  and `relation/5424360` are identical.
- **Lock Haven, what moves.** It is the same as in the first round, for the same
  reasons:
  - `way/1393004889` goes from 18 to 39 quads: its reach 0, dropped before, is now
    drawn.
  - At the creek mouths, `way/1393004886` goes from 5 to 6 quads, and one rectangle of
    the lake `way/274311303` is 4 m shorter.
  - 111 of 11,255 broad water nodes changed height.

### Seen in game (`local/shots/creek-bellefonte-pa-smooth`, `creek-lock-haven-pa-smooth`)

**The survey view `air_centre_low`.** Spring Creek is one smooth winding stream. Its
shore follows the mapped line, between low grassy banks. No step and no rectangle edge
shows. Compare `night-bellefonte-pa/air_centre_low` (the zigzag) and
`creek-bellefonte-pa-final/air_centre_low` (the first round's stairs).

**Close views at Bellefonte:**
- `creek_chan_bank`, eye height on the bank: a stream between two smooth grass banks;
  both shores are clean lines.
- `creek_road_beside`, `creek_bridge_side`: the road keeps its ground, and the bank
  falls from its edge. The stream runs on under the road bridge.
- `creek_step_low`, `creek_step_bank`: at a reach step the upper water ends on a short
  weir and the lower water begins below it.
- `creek_mouth2_low`: a smooth channel past a railway bridge.
- `creek_chan_reach5`: a smooth winding river through the woods, from 60 m up.
- `creek_mouth_low`, a creek's mouth by a railway: the channel's water has smooth edges
  on the grass, and the creek bed is the dark stones of option D, still drawn by cells.
- `creek_far`, from 1.5 km: the channels are not seen as water. The stand-ins draw the
  plain terrain over them.

**Lock Haven:**
- `water_bank_far` and `air_centre_low`: the river and the pool as before.
- `creek_bed_60up`: the pylon that stood in the creek bed is gone.

### What still looks wrong, and what was not checked

- **Beyond about 300 m** (the tiles' draw distance) a channel does not show as water:
  the stand-in is the plain terrain, which stands over the channel's water. Seen in
  `creek_far`.
  - The far water does not flash or show as a dry bed. The tiles under a channel reach
    below its water and are flagged (spike 108).
  - A drawn line in the stand-in's picture would be the next step.
- **Some mapped outlines are irregular**, with small grass islands and notches in the
  water at a mouth. They are drawn as mapped.
- **Option D is unchanged.** The creek beds keep their cell-wide look, a staircase that
  blends.
- **A tree stands at a channel's edge** in `creek_chan_reach5`: one stock tree that
  leans over the water. Its cell was not among the changed cells when the props stage
  ran. Not looked into further.
- **Not verified in play:**
  - walking or driving on the banks and bed (the finer faces are in the collision, with
    the surfaces above, but nobody stood on them);
  - the frame rate with about 276,000 more ground triangles at Bellefonte;
  - the radar and pause map;
  - Cochem in game (its layers are identical).
- **Build time.** Bellefonte 188 s, Lock Haven 188 s, Cochem 169 s (252, 258 and 216 s
  before this spike). Another agent was building on the machine, so these are noise.
  The finer ground is about 0.3 s of array work per map, read from the replay; the
  tiles stage was not timed apart.

## Second follow-up: far view, dry beds, mouths, bank colour, frame rate (after generator 38)

The owner approved the smooth shore (merged as generator 38). He asked for four
follow-ups: the far view, the creek mouths and dry beds, the bank colour, and the tree
on a bank. The in-game survey of generator 38 then added eight findings:

1. frame rate;
2. black smears from the air;
3. cell-shaped look edges beside the shore;
4. green banks in the Karoo;
5. a gravel rectangle for a channel left out;
6. dry flats at York;
7. deep trenches;
8. beds drawn as water on the radar.

All of it was built on this branch. `GENERATOR_VERSION` is not changed.

### What was run

- Builds in `local/rust/lib-creek` of Bellefonte, Lock Haven, Cochem, York,
  Graaff-Reinet, New Freedom and Cork. The last four were copied from the dev library
  and from `night-lib-cork`, and their cache manifests merged.
- Pictures from the survey's own cameras (`survey38/shots38-<map>.txt`), plus my own
  close views, mouths, joins, a straight-down view and an approach from 1500 to 150 m.
  They are in `local/shots/creek-<map>-followup/`.
- The game ran in my own copy, `local/spikes/creek/work-copy`, only through
  `run_unattended.py`. Every run logged `audio muted`.
- Frame rate: the survey's bench routes (`survey38/bench-bf.txt`: chanA and chanB
  along Spring Creek, 22 m/s, camera 5 m up), two runs per build, all in the same
  session and the same game copy. The generator 37 build (`lib-water`) was benched in
  the same session as the control.

### Frame rate (measured in game, Bellefonte)

Mean average fps over two runs per build.

| build | chanA | chanB | finer collision faces |
|---|---|---|---|
| generator 37 (`lib-water`), same session | 504 | 329 | none |
| generator 38 as merged (this branch before the fix) | 299 | 192 | about 440,000 |
| finer ground drawn, not in the collision (test only) | 523 | 319 | 0 |
| collision on 4.2 m squares | 421 | 272 | 107,000 |
| ... and the grid under it out of the collision | 428 | 275 | 107,000 |
| ... and its small faces grow nothing | 441 | 275 | 107,000 |
| collision on 6.25 m squares (test only) | 429 | 292 | 61,000 |
| collision on the 12.5 m cells (test only) | 499 | 311 | about 16,000 |
| **as built**: flat cells as two triangles, neighbours as two | **457** | **288** | 80,000 |

- **The cause.** It was the collision, not the drawing. Every finer square was also a
  collision face. The game's line tests (the camera, every ped's and wheel's ground
  probe) try every face of a tile's collision; face groups help only sphere tests
  (`writers/col.py`). Drawing the same 427,000 triangles without them as collision ran
  as fast as generator 37.
- **The fix, by rule.**
  - The collision is the drawn ground on 3 squares a cell side (`SUB_COL`, 4.2 m). Its
    vertices are vertices of the drawn ground.
  - A changed cell whose drawn ground lies within `COL_FLAT_M` (0.1 m) of its two
    corner triangles collides as those two triangles.
  - The cells beside it collide as their own two triangles.
  - The grid faces hidden under the finer ground leave the collision.
  - Collision faces under 10 m2 on a grass surface take its no-scatter twin (the plant
    budget's sliver rule). They grow nothing anyway, and they took plant slots. Banks
    therefore grow no grass tufts.
- **What is left.** Along these two routes the build runs 9 % (chanA) and 12 % (chanB)
  under generator 37 in the same session. Before the fix it ran 41 % under. Every run
  stays far above 60 fps; the lowest 1% low was 131 fps. Only the collision on the
  whole 12.5 m cells came back fully. It lies 0.6 m off the drawn bank at the 90th
  percentile and 1.4 m at the 99th (offline, test scene). It stays a test only.
- **How far the collision lies from the drawn ground** (offline, the test scene):
  - median 0, 90th percentile 0.08 m, 99th percentile 0.55 m;
  - up to 3 m on a weir's step, where a reach drops within one square.
- **Not re-checked in play:** wading, a car crossing a channel, a car along a bed.
  The survey checked these at generator 38; the collision has changed since.

### The rules as built

- **Banks take the ground beside them (findings 3 and 4).**
  - A channel's or creek's nodes no longer give their cells the river-bed and bank
    ground classes (`WaterCover.narrow_bed`, `class_bed`). Their cells keep the class
    they would have without the water, so no cell-shaped look edge lies beside the
    smooth shore.
  - Broad rivers keep their bed and bank cells (tested).
  - The finer faces take the look, tint and shading of the cell under them
    (`draped_look`).
  - Only a strip up to `WET_M` (0.4 m) over the water and within `WET_REACH_M` (3 m) of
    the outline is wet stones. It is cut along its own line.
- **Dry beds (findings 2 and 5).**
  - A creek, or a channel left out for the stock limits, is a groove `DRY_DEPTH_M`
    (0.5 m) deep in the finer ground, inside its outline, with no water. Its edge is a
    smooth line.
  - It is drawn with the river bed's plain stones (`river_bed`), not the dark wet look.
  - The cell-wide creek look and its dark vertex tint are gone, so there is no smear
    one cell wider than the bed.
- **Far view.** The stand-ins' picture paints a channel's water in `FAR_WATER_RGB`. It
  paints a dry bed in `FAR_BED_RGB` (104,98,84), the stones' colour, not a dark one.
- **Radar and pause map (finding 8).**
  - Channels are drawn in the water colour.
  - Dry beds are drawn in a stony ground colour (164,154,132), never blue, at least a
    pixel wide.
  - The creek surface's radar colour is the same ground colour.
- **Outline cleaning, by shape only.**
  - Rings under 100 m2 are dropped.
  - Outlines are simplified within 1 m (Douglas-Peucker).
  - Edges with water on both sides or on neither are not shore.
  - A body with no edge left is far from every point. Cork crashed on this before the
    guard was added.
- **Ground beside a channel under its water (finding 6).**
  - It is still held at the lip where a later stage lowered it.
  - Where the cover itself saw it low, it is no longer raised: the lift goes no higher
    than the ground the cover saw (`cover_heights`).
  - York's (-2737, -1887) lies about 20 m outside the mapped outline. The reach level
    there is 4 to 7 m over the ground, and the cover drew water over that low ground.
  - Before, the lift made it a flat at the lip, 0.16 m over the water. Now it is water
    over the low ground (`creek-york-followup/chan_step_low.png`): a pool beyond the
    outline, with stepped edges where the water's rectangles end.
  - Neither is right. The cause is a reach level perched over the ground beside it; see
    finding 7.
- **Props (the leaning tree).**
  - No prop stands on a cell the finer ground changes.
  - No prop stands within `PROP_CLEAR_M` (5 m) of a stream's outline.
  - The spruce in `creek_chan_reach5` was a props-stage forest tree (`forest/0040_0049`)
    on the cell beside a changed one, about 2 m from the water.
- **Deep trenches (finding 7): not changed.**
  - Shorter reaches where a cut runs deep would each need their own water rectangles.
    Bellefonte uses 278 of 301 quads and York 287 (1017 of 1021 corners), so there is
    no room on the maps that show it.
  - A rule would have to trade broad water or other reaches for it. That is the owner's
    call.

### Numbers (full builds)

Generator 38 (the dev library and `night-lib-cork`) against this branch
(`lib-creek`). Quads are out of 301 and corners out of 1021. Finer ground counts
triangles drawn; the collision count is in brackets. Build time is wall-clock seconds,
with other agents building on the machine.

| map | quads | corners | dropped | creeks (D) | channels (A) | left out as beds | finer ground | build s |
|---|---|---|---|---|---|---|---|---|
| Bellefonte, gen 38 | 280 | 1015 | 4 | 33 | 16 | 2 | 276,480 | 215 |
| Bellefonte, branch | 278 | 1013 | 4 | 33 | 16 | 2 | 440,185 (82,542) | 199 |
| Lock Haven, gen 38 | 268 | 994 | 2 | 16 | 2 | 2 | none | 209 |
| Lock Haven, branch | 265 | 986 | 2 | 16 | 2 | 2 | 110,081 (19,872) | 194 |
| Cochem, gen 38 | 57 | 219 | 1 | 0 | 0 | 0 | none | 192 |
| Cochem, branch | 57 | 219 | 1 | 0 | 0 | 0 | none | 169 |
| York, gen 38 | 287 | 1017 | 2 | 0 | 4 | 1 | 123,120 | 394 |
| York, branch | 287 | 1017 | 2 | 0 | 4 | 1 | 122,057 (22,692) | 336 |
| Graaff-Reinet, gen 38 | 171 | 632 | 0 | 0 | 14 | 0 | 261,576 | 123 |
| Graaff-Reinet, branch | 171 | 632 | 0 | 0 | 14 | 0 | 167,738 (30,162) | 99 |
| New Freedom, gen 38 | 50 | 186 | 0 | 12 | 0 | 0 | none | 194 |
| New Freedom, branch | 50 | 186 | 0 | 12 | 0 | 0 | 78,367 (14,012) | 151 |
| Cork, gen 38 | 271 | 1017 | 11 | 16 | 19 | 6 | 151,848 | 954 |
| Cork, branch | 274 | 1021 | 11 | 16 | 19 | 7 | 196,623 (36,460) | 795 |

- **Finer ground.** More of it is drawn now that dry beds use it: Bellefonte 4,370 changed
  cells (2,319 at generator 38), Lock Haven 1,015 (none). The cells beside it are fans
  of about 16 triangles. It is no wider than the bed and banks plus one cell.
- **Outline cleaning** (`WaterCarve.outline_stats`), outline points before and after,
  and edges that are not shore. No ring under 100 m2 was dropped on any map.

  | map | points before | points after | edges not shore |
  |---|---|---|---|
  | Bellefonte | 1158 | 842 | 251 |
  | Lock Haven | 239 | 174 | 14 |
  | York | 799 | 613 | 238 |
  | Cork | 753 | 395 | 9 |

  Graaff-Reinet and New Freedom have centre-line streams only.
- **Props off beds and banks:** Bellefonte 87, York 10, New Freedom 5, Cork 38, Lock
  Haven 0.
- **Build time** is not slower: every map built in about the same time or less than at
  generator 38, within the noise of a shared machine.

### The controls

Water layers compared with `control.py`: rectangles per body, reach levels, and the
heights of broad water nodes.

- **Cochem:** identical. Same rectangles, same levels, 0 of 6,136 broad water nodes
  differ.
- **Lock Haven, against generator 37:**
  - The river (`17264773`, 78 quads) and the pool (`17264774`, 105) are identical.
  - Same as round 2: `1393004889` 18 to 37 quads, `274311303` the same 14 quads in a
    different shape, and 100 of 11,255 broad nodes. The creek beds no longer lower the
    grid near their mouths.
- **Bellefonte:** levels identical; 14 of 62 broad nodes differ, as in round 3.
- **Cork, against generator 38:**
  - Levels identical; 22 of 3,968 broad nodes differ.
  - Broad `80412` went from 24 to 23 quads.
  - Broad `96621378` went from left out to 5 quads, and the narrow channel `31350320`
    is now left out instead.
  - The cleaned outlines change the narrow channels' quads (`379655436` 40 to 30,
    `553277411` 0 to 22), so the stock-limit choice picks a different set.
  - This is the only map where broad water moved.
- **York, Graaff-Reinet, New Freedom:** water quads, corners and dropped pieces are as
  at generator 38.
- **Nothing in this round changes the cover.** The ground classes, the collision, the
  looks, the radar and the props come after the water layers.

### Seen in game

Seen in my own pictures (`local/shots/creek-<map>-followup/`). The survey's pictures
are in `g38-<map>/`, from the same cameras.

- **Dry beds from the air** (New Freedom `air_quad_NW`, Lock Haven `air_quad_SW` and
  `creek_bed_60up`): a thin light stony line where generator 38 drew a black band 20 to
  40 m wide.
- **Bellefonte's railway tributary** (`top_creek3`): the 12 to 15 m dark stepped band
  seen in round 3 is now a stony groove with smooth edges. Changing the dry look turned
  it stony, which confirms it was the dry bed's look. Its edges are wavy, not cell
  steps.
- **Banks:**
  - York `chan0_low`: no sawtooth. The near bank is lawn down to the water; the far bank
    is its own long grass with a thin dark waterline.
  - Bellefonte `chan1_bank`: a green bank with a smooth thin wet strip; no lighter
    rectangle.
- **Graaff-Reinet** (`chan0_60up`, `chan1_low`): the banks are the Karoo's own dry
  ground, not green.
- **Cork** (`chan1_low`, `chan_step_low`):
  - The grey gravel rectangle is gone. The ground there is the plain's own sandy
    ground, flat, with trees and bushes.
  - I could not pick out the bed of the channel that was left out in these views.
- **York's dry flat** (`chan_step_low`): a flat meadow, as at generator 38 but in the
  ground's own look. A build with the lift capped drew a pool with stepped edges there
  instead (and at Cork); I reverted that.
- **Far approach** (Bellefonte `far_1500` to `far_150`): the channel reads as a blue
  line at 800 and 400 m and as water from 250 m. In stills I saw no dry bed or gap at
  the hand-over. A moving approach was not recorded.
- **Mouths and joins:**
  - `join17_low`: a stony dry reach meets the water across a strip of grass a few
    metres wide.
  - `mouth3_low`: small cyan water triangles show through at a dry/wet join, with a
    dark band along it.
  - `creek_mouth_low`: the stony bed reaches the broad river, whose own shore is still
    the old stepped one.
  - Lock Haven `mouth_a_low`: stony dry beds beside the channel. A lighter square of
    grass at the bottom is a mapped park or field cell, not water.
- **The spruce in `creek_chan_reach5`** is still there. It stands 10.8 m from the
  outline on the near bank and is seen in front of the water from that camera. It does
  not stand in it.

### What still looks wrong, and what was not checked

- **Frame rate:** 9 to 12 % under generator 37 on Bellefonte's channel routes (41 %
  before). A coarser collision closes it but lies up to 1.4 m off the drawn bank.
- **Joins:**
  - At a dry reach meeting a channel's water: a grass strip (`join17_low`), cyan
    slivers of water and a dark band (`mouth3_low`).
  - The broad river's shore at a creek mouth is still stepped.
- **Perched reaches** (findings 6 and 7) are not fixed by rule:
  - The ground beside a channel lying under its reach level is a flat at the lip (York),
    as at generator 38.
  - Deep trenches stay. A reach-splitting rule needs quads the maps do not have.
- **York from far off** (`air_quad_SW`): the channel shows as a zigzag of water, as at
  generator 38.
- **Not verified:**
  - play on the new collision (wading, car across a channel, car along a bed);
  - the pause map in game (only `radar-preview.png` was read);
  - a moving far approach (only stills);
  - Graaff-Reinet and New Freedom were shot with the lift cap that was later reverted.
    Their pictures show no stepped pools, and the cap touched only the ground beside a
    channel under its water.
  - Cochem was built, not shot.

## The owner in game (2026-12-15)

The owner played a generator 39 build of Bellefonte in his own play copy, his first
play of generator 39. The assistant was not there and has no pictures or log of it;
these are his words afterwards.

- On the map: "bellefonte is great. this is really coming together".
- On the creeks: "the dry creek beds are OK - not sure a better way to deal with this
  yet". So the dry stony bed stays as the rule for narrow streams for now; it is not a
  final answer.
- Not about creeks: small world-generation faults with streets and paths in tight
  alleys ("not unlike european cities", "not a big deal"). His reports come later;
  nothing is recorded about where.

What he did not report on, so it stays not verified as listed above: wading in a
channel and driving across one or along a bed on the generator 39 collision, the pause
map in game, a moving far approach, and the joins and creek mouths. One map only; the
other maps at generator 39 have been seen only in the assistant's still pictures.
