# Spike 39: real land cover for the scenic ring, far-forest faults, the edge thicket

Date: 2026-11-27. Map: Lock Haven. **Offline only.** Nothing here was seen in game:
another agent had the game, and this job did not launch it. Words used:

- **measured**: build output, or offline scripts on the built files;
- **read**: code, or the earlier in-game pictures of spikes 31 and 36;
- **inferred**: my reasoning, not checked.

The in-game views to check are listed at the end.

The job:

1. The owner's decision 5 of 2026-11-27: real land-cover data for the ring instead of
   inferring it.
2. Four far-forest faults that spike 31 saw in game:
   - a colour step where the near trees stop;
   - flat pale triangles inside woods;
   - belt crowns that look blocky and dark close up;
   - a repeating speckle on far hills.
3. Decision 7: a dense thicket where woods meet the map edge, so the edge fence is hidden.

## Builds (measured)

| Build | What | Time |
|---|---|---|
| `c36f` (spike 36) | the baseline, same flags | 1,260 s |
| `local/spikes/r39a` | this job, the spike 36 command (`local/spikes/r39/build.sh`, a copy of `c36/build.sh` with its logs under `local/spikes/r39/`) | 1,477 s (other agents' builds were running at the same time) |
| `local/spikes/r39b` | the same command again, for determinism (see the end) | 1,196 s |

The library and the work copy were not touched. The only addition is the land-cover
download in the library's cache (`local/library/cache/osm/overpass-landcover/`).

## 1. Land cover for the ring

**Source and fetch** (`saearth.fetch.landcover`, data source `ring_land_cover`; licence
reasoning in `docs/decisions/0013-ring-land-cover.md`, status proposed).

- The source is OpenStreetMap `landuse` and `natural` areas plus `waterway=riverbank`,
  through Overpass. It is one request for the ring's square, the same box as the ring
  elevation's.
- Closed ways under 400 m round are left out (`(if:length()>400)`).
- It follows the fetch conventions:
  - one replaceable `post`, one retry, a replaceable sleep;
  - cached by the SHA-256 of the exact query text, files written atomically;
  - only tags kept (`landuse`, `natural`, `waterway`, `type`, `wetland`, `leaf_type`), so
    names are dropped;
  - an `offline` switch, used by the build (`build.cached.ring_land_cover`).
- It is listed in `mapdata.SOURCES` (ODbL, OSM attribution), so the app's download step
  fetches it.
- It is **not blocking** in `runner.needed_sources`. Without it, the build infers the
  ring as before and says so in the log.

The download for Lock Haven, measured:

| Ring | Response | Nodes / ways / relations | Time |
|---|---|---|---|
| 20 km (harness) | 24.8 MB | 235,747 / 2,366 / 189 | 47 s |
| 25 km (recipe, app) | 34.4 MB | 327,254 / 3,296 / 268 | 123 s |

The first try from Python got two `HTTP 502` answers. It succeeded on a retry a minute
later: Overpass was busy.

**Rule** (`saearth.ring.landcover`):

- Each area takes a cover class from its tags: wood, open, water or built. Scrub, heath
  and wetland count as open; `wetland=swamp` counts as wood.
- Areas are painted onto a 62.5 m grid largest first, so smaller areas win: a field cut
  out of a forest relation, or a wood inside a residential area, both come out right.
- Water is painted last and always wins. Areas are filled even-odd, so the inner rings
  of a relation stay out.
- Each 250 m ring sample takes the share of each class over its own square (tent
  window).
- Cover is the wooded share where the data knows the ground. Where it does not, the
  spike 31 inference (from the core, by slope and relative height) is used, softened by
  one 3 x 3 tent blur. **Unmapped ground is not assumed to be open.**
- Single-sample holes inside woods are closed: a sample under 0.5 whose four neighbours
  average at least 0.75 takes its eight neighbours' mean.

Lock Haven, measured (20 km ring):

- 1,741 areas: 1,256 wood, 321 open, 58 water, 106 built.
- **83 % of the ring's ground is mapped** (86 % of samples mostly mapped).
- Of the mapped ground: wood 91 %, open 7 %, water 1 %, built 1 %.
- Ring wooded: **81 % of samples**, against 53 % inferred before.
- The unmapped 17 % lies mostly in the farmed valleys south of the river. There the
  inference (flat valley floor, low share) still decides.
- A top-down picture of the ring's band:
  - `top_c36f.png`: noise patches with square-step edges, unrelated to the real woods.
  - `top_r39a.png`: follows the mapped woods, with soft edges. The West Branch
    Susquehanna shows east and west of the core as a water tint.
  - Both pictures came from my scratch script, from the written `LODsaeringa.dff`, and
    are not kept in the repo.

Water and built shares also tint the ring's ground: water toward the river's drawn
colour, and built-up ground 60 % of the way toward a roof and street grey. So the river
and the towns outside the core now read in the ring (**inferred**; not seen).

## 2. The far-forest faults

### (a) The colour step: mostly fog, not a material fault (pixels measured on the spike 31 pictures; the fog explanation inferred from them)

I sampled pixels in `n31-look2/ridge_north_hi_day`, `ridge_south_hi_day`,
`corner552_day` and `n31-look/far_n_day`:

| Surface | Distance | Pixel colour |
|---|---|---|
| Near stand trees | close | (48-54, 57-63, 25-27) |
| Belt crowns | close | (52, 63, 33) |
| Ring canopy | about 500 m | (50-57, 84-87, 59-66) |
| Ring canopy | far | (55-59, 113-115, 105-109) |
| Core crowns | about 3 km | (51, 87, 75) |

The horizon (fog) colour is (98, 255, 255).

- Mixing 14 % of the fog colour into the tree colour gives the 500 m canopy in all three
  channels (R +7, G +27, B +35). The far core crowns are blue-shifted by the same amount
  at the same distance.
- So the base colours of trees, crowns and canopy already agree. **The blue cast is
  distance fog.** Correcting it in the canopy's colour would make the near ring wrong.
- What did differ:
  - The canopy's sun shade ran 0.6 to 1.1 by slope, with no normalisation, so a
    shaded hillside was darker than the crowns.
  - The ground faces between woods were drawn in the field colour, or in the old
    slope-forest green.

Changes in `build/glue/farland.py`:

- Canopy shade is now 0.75 + 0.35 x light, scaled so its mean over the wooded samples is
  1: on average the canopy is exactly the crowns' colour.
- A tone jitter of +-12 % per ring sample.
- Ring ground colour by cover, not by slope (`ring_ground`), next item.

### (b) Pale triangles (built, measured)

- A face is canopy when the **mean** of its corners' cover is at least 0.5. For 0/1
  cover this is the old two-of-three rule.
- The cover is now fractional. It comes from the area shares and the softened
  inference, plus the hole fill.
- Ground vertices take their colour by cover: the field colour (rock on steep slopes),
  going toward the canopy as the game draws it. That colour is the crown texture's mean
  times (1.05, 1.10, 0.80), measured above, at the map's half brightness.
- So a ground face beside the woods shades into the canopy instead of standing out as a
  pale flat triangle. Inside mapped woods there are no ground faces at all.
- Canopy triangles of band a: 17,818 of 38,400 before, 19,371 now.

### (c) Belt crowns (built, measured)

Changes:

- Tone spread +-0.10 (was +-0.25).
- Outer clump radius 1.4 times the stand-in crown's (was 1.6).
- Softer shades on belt crowns only: bottom, waist and top 0.75 / 0.92 / 1.1 (was
  0.55 / 0.85 / 1.15); lumpy rings 0.92 / 1.0 (was 0.85 / 1.0).
- `canopy.canopy_mesh` now takes `shades` and `lumpy_shades`. The defaults are
  unchanged, so the core's forest stand-ins are byte-identical in rule.

Belt prelit luminance over all belt vertices (measured on the written files):

| Percentile | 2 % | 10 % | 50 % | 90 % | 98 % |
|---|---|---|---|---|---|
| `c36f` | 53 | 72 | 99 | 127 | 141 |
| `r39a` | 78 | 89 | 104 | 118 | 126 |

So the near-black end is gone from the written colours. These are prelit colours as written; the game's lighting on top of them was not checked. **Not done:** the belt is still
low-poly crowns. Close to the edge (within about 150 m) it is seen nearer than the core's
own stand-ins ever are, which only show beyond the stands' 200 m x factor. The full fix
would be real stand trees in a strip just past the edge, as a forest model per 200 m with
the belt crowns as its stand-in. That would be about 30,000 to 40,000 more trees and
about 120 more placed objects. It is left as a proposal. The thicket (task 3) now
covers most ground-level views of the belt from inside.

### (d) Repeating speckle (built)

- The canopy texture is now 256 px over 160 m (was 64 px over 40 m), the same 0.625 m
  a pixel.
- It has 400 crowns on a jittered grid, of varied size and tone, with a smooth +-8 %
  drift across the tile.
- Combined with the +-12 % vertex tone per 250 m sample, the repeat no longer lines up
  with anything.
- Mean colour is still exactly the crown texture's (48, 54, 34): measured
  (48.0, 54.0, 34.0).
- `saelod.txd` grew from 6,381,876 to 6,422,844 bytes (+40 KB).

## 3. The edge thicket (built, measured)

`saearth.generate.thicket`, called from the forest stage (`build/glue/forest.plan`, new
argument `edge_plan`). It reads the edge plan of `generate/mapedge.py` and does not change
it. Rule, from a new preset line in `data/presets/ne-us-small-town.txt`:

    forest edge spacing=2.5 start=9.5 depth=16 keep=0.9 taper=25 clear=1.2 scale=0.3-0.5 kinds=spruce:3,hazel:3,pine:1

- **Where.** Only on edge-plan segments whose `cover` is `forest`. It does not follow
  the fence look: the edge plan gives open land the same `edge_wood` look, which would
  have been wrong to plant on. Consecutive forest segments make a run.
- **Candidates.** A jittered 2.5 m grid in each side's frame, from 9.5 m inside the edge
  (the fence is at 8 m, its keep-out 1.2 m either side) to 25.5 m.
  - The inner line wanders by a third of the depth, and the keep falls to a third over
    the inner third.
  - The strip tapers over 25 m at the ends of each run.
  - Each point belongs to its nearest side, so corners are planted once.
- **Clear.**
  - The stands' own keep-out test: roads, walks, buildings, water, the fence keep-out
    and the others.
  - 1.2 m from every stand tree.
- **Trees.** Young trees, 0.3 to 0.5 of full size, so the foliage reaches eye height
  (inferred from the kinds' crown shares: a spruce at 0.35 is 5.6 to 9.1 m tall, leaves from about 1.1 to 1.8 m).
  - The same templates and textures as the stands.
  - Every trunk collides.
  - Rank 1, so they add no long-range crowns.
  - Merged into the tile forest models after each tile's stand trees.

Lock Haven, measured:

- 15,038 m of wooded edge, of the 21,012 m with the wooden fence look.
- **16,492 young trees** (stands 382,036 to 398,528, +4.3 %).
- +494,760 vertices and +16,492 trunk collision boxes in the forest models.
- Forest models 444 to 447 (3 more splits over the 64,000-vertex limit).

**The fence stays.** `mapedge.py` belongs to the edge agent. Decision 7 reads as "no fence
in woods", but this job only hides it. For the coordinator: whether the edge agent should
drop the wooden fence on forest segments now that the thicket is there.

## Costs (measured, `c36f` against `r39a`)

| | `c36f` | `r39a` | Change |
|---|---|---|---|
| Ring bands (always drawn), vertices | 26,010 | 24,520 | -1,490 |
| Ridge crowns (always drawn) | 6,150 crowns, 86,100 vertices, 147,600 triangles | 8,190, 114,660, 196,560 | +28,560 vertices, +48,960 triangles (more of the ring is wooded) |
| Belt crowns (draw distance 1,500) | 16,357 crowns, 38 models, 228,998 vertices, 392,568 triangles | 20,941, 40 models, 293,174, 502,584 | +64,176 vertices, +110,016 triangles |
| Always drawn far vertices | 112,110 | 139,180 | +24 % |
| Stand trees / trunk boxes | 382,036 | 398,528 | +16,492 (thicket) |
| Forest models `sae_f*` | 444 models, 11,461,080 vertices, 11,461,080 triangles, 550.9 MB | 447, 11,956,134, 11,955,840, 574.7 MB | +495,054 vertices, +494,760 triangles, +23.8 MB (the thicket) |
| Placed terrain objects (tile records, model ids) | 2,390 | 2,395 | **+5** (2 belt models, 3 forest splits). Building pool impact about +5 of the 2,433 left |
| Collision | | | +16,492 trunk boxes inside existing forest collision models; the ring and belt keep bounds-only collision |
| `saelod.txd` | 6.38 MB | 6.42 MB | +40 KB |
| Map folder | 780 MB | 807 MB | +27 MB (thicket trees, more belt crowns, other agents' changes since `c36f`) |

Gates, all unchanged:

- **Seams** (build log): ring rim at most -2.99 m above the core edge, 0 m open; floor
  clearance 3.00 m, 100 % covered.
- **Edge audit** (written collision): 24,000 of 24,000 probes blocked, 0 m open.

Frame rate was not measured: no game.

- **Inferred:** the ridge and belt increases are about the size of spike 31's whole far
  land again.
- The thicket adds trees only where the forest models are near the edge.
- The always-drawn far land, +27k vertices, is the number to watch.

## Determinism (measured)

`r39b` is the same command as `r39a`, built about an hour later. The first attempt
failed at 635 s on an import in another agent's half-saved sign code; it was rebuilt
when that import worked.

`tools/spikes/outhash.py compare` on the 2,991 files:

- **Every file of this job is byte-identical:**
  - the ring bands, the 40 belt and 2 ridge models;
  - all forest models `sae_f*` with the thicket, and their stand-ins `LODsaf*`;
  - `saelod.txd` with the new canopy texture.
- 251 files differ, all in other agents' lanes:
  - 236 ground tiles `sae_t*` and 3 street models `sae_s*`;
  - `saeground.txd` and `terrain.col`;
  - the road-sign files;
  - the map ini's build hash.
- Other agents edited the tree between the two builds (road signs, ground), so those
  differences are expected.
- The thicket's trunk boxes live in `terrain.col`, which also holds the other agents'
  ground collision. Their collision could therefore not be compared on its own; the
  thicket's geometry (`sae_f*`) is identical.

## Files

New:

- `engine/src/saearth/fetch/landcover.py`
- `engine/src/saearth/ring/landcover.py`
- `engine/src/saearth/generate/thicket.py`
- `engine/tests/test_ring_land_cover.py`
- `engine/tests/test_edge_thicket.py`
- `docs/decisions/0013-ring-land-cover.md`

Changed:

- `build/glue/farland.py`: fractional cover, `ring_ground`, the land-cover loader, shade
  normalisation, tone jitter, the belt's settings, the 160 m UV tile.
- `ring/cover.py`: belt tone and clump parameters, the new speckle texture.
- `generate/canopy.py`: `shades` and `lumpy_shades` arguments, defaults unchanged.
- `generate/forest_style.py`: the `forest edge` line.
- `build/glue/forest.py`: the thicket hook.
- `fetch/mapdata.py`: the source, its `_run` entry and its estimate.
- `build/cached.py`, `build/runner.py`: the non-blocking source.
- `build/options.py`: `ring_land_cover`, `edge_thicket` (tuning, default on).
- `build/pipeline.py`: two additive keyword arguments, `farland.land_cover_args(...)` and
  `edge_plan=` to `forest.plan`.
- `tools/spikes/realterrain.py`: `--no-ring-land-cover`, `--no-edge-thicket`.
- `data/presets/ne-us-small-town.txt`: the `forest edge` line.

`GENERATOR_VERSION` was not bumped: that is the coordinator's call. The output changes
for the same recipe.

## What needs the game

Teleport places are in the game frame of this build, with the same datum as `c36f`: z
from spike 31. Weather sunny, 12:00 unless noted.

| Shot | Where | Look | What to look for |
|---|---|---|---|
| ridge_north_hi | camera -2750 2700 330 | at -2750 4500 230 | (a) colour step at the core edge; (b) no pale flat triangles in the woods beyond; the far canopy where the map has woods |
| ridge_south_hi | camera 1950 -2600 450 | at 1950 -4500 330 | (d) speckle repeat on the flat stretch; farmed valley open and soft-edged |
| corner552 | camera -2400 2600 330 | at -3000 3000 250 | (c) belt crowns close up: no near-black crowns, clumps less blocky |
| r92 | -2151.3 2957.2 66.6 | (-0.18, 0.93), 12:00 and 00:00 | the belt continues the edge woods; no bare band (spike 31's spot, near the west end of a wooded run) |
| thicket_south | on foot at 275 -2930 243.4 | south (heading 180) | the middle of the longest wooded edge run (south side, 1,088 to 5,463 m along, from `forest_runs` on the spike 36 edge plan): the strip 9.5 to 25.5 m inside the edge, the fence at 8 m hidden by leaves at eye height; walk south: trunks or the wall stop the player; nothing standing in the fence |
| thicket_north | on foot at -250 2940 175.3 | north (heading 0) | the same on the north run (2,375 to 4,125 m along) |
| river_east | camera 2700 95 115 | at 3600 95 35 | the river where it leaves the core on the east (a 170 m wide water crossing in `edge-report.json`): the ring's water tint continues it; ring woods beyond |
| far_centre | 0 0 300 | all four ways | the whole ring against the map's woods; no sky strips (the seam gate) |
| r90 | 1475.2 -571.8 43.2 | (0.89, -0.43), 02:07 | the ring dark at night, no glow from the new ground colours |

Also from the log, against `c36f`:

- the building pool, expected about +5;
- the streaming peak;
- the frame rate on the `forest_road` route and an edge sweep.
