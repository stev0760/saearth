# Spike 110: creeks as ground, channels as flat bands (options D and A of spike 108)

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

**A, channels (`_channel_nodes`, `_band`).**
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
