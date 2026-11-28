# Spike 28: what the town's frame time is, collision face groups, a small building atlas, crowns and stand-ins

Date: 2026-11-26 (evening). Map: Lock Haven (the full test build), Cochem and Kiruna as
second places. Game: stock 1.0 US exe, our ASI plugin, ModLoader, DXVK 1.10.3 (the dev
machine's `d3d9.dll`), RTX 4080 SUPER. Every in-game result was seen in unattended,
muted runs through `tools/spikes/run_unattended.py`; pictures and logs are in
`local/shots/<label>/`, before/after pairs in `local/shots/compare-28/`, build logs,
scripts and measurements in `local/spikes/p28/`. The owner's install, and so the work copy, runs through DXVK (an old copy of the
Direct3D 9 to Vulkan layer in the game folder): every frame-rate, draw-call and profile
number here is under DXVK; on plain Direct3D 9 the balance between draw calls and game
work may differ. Marked **measured** (logs, build
output, `meshstats.py`, the plugin's counters and profiler), **seen** (in a picture),
**read** (gta-reversed, the exe's bytes) or **inferred** (my reasoning).

The job (from spike 27): cut the town's draw calls by rule, because spike 27 had
inferred that the town sweep (76 to 83 fps) was limited by draw calls. The first
measurements of this job contradict that inference; the town's frame time was collision
tests. What was changed follows from what was measured.

## Summary

- **Measured, new:** the plugin now counts the Direct3D 9 draw calls of every frame. The
  town sweep draws 800 to 950 times a frame at 79 to 86 fps; the low sweep over the woods
  draws 1,320 times a frame at 115 to 118 fps, the forest road 1,300 at 130. More draw
  calls, faster frames: draw calls were not what held the town back.
- **Measured, new:** a sampling profiler in the plugin (main thread, about 530 samples a
  second). In the town sweep 25 to 27 % of the main thread's samples were inside two
  triangle tests of the game's collision code (`CCollision::TestSphereTriangle` 17 to
  19 %, `CCollision::ProcessLineTriangle` 8.5 %); over the woods 2 %. Our tile models
  carry thousands of collision faces each and no face groups, so every ped and car
  tested every face of the tile it stood on, every frame.
- **Changed:** every collision model with more than 80 faces now carries face groups
  (boxes over at most 50 neighbouring faces), as every stock model of that size does.
  `TestSphereTriangle` fell from 17 to 19 % to 0.6 % of the town sweep's samples.
- **Changed (the brief's draw calls):** a small building atlas (ground-floor bays and
  business fronts on two shared pages) cuts the town working set's materials from 704 to
  548 at the draw-distance factor 1.8 (distinct textures 114 to 68) for 1.3 % more
  triangles. A full atlas of every building texture was measured and refused: it would
  multiply the buildings' triangles about five times.
- **Changed:** far crowns: no plaid texture, irregular tree-top shapes, the trees' own
  colour (derived from their leaf textures and prelit colours) and the trees' own
  lighting. Stand-in building masses carry a bay-and-window texture on the material they
  already had; bridge stand-ins carry their piers, parapets and girders.
- **Changed:** a map whose models need the runtime plugin's raised pools says so in its
  manifest (`requires`), `check_build` says it in words, and `install_map` refuses an
  outdated or missing plugin for such a map, with why and what to do.

## The new measuring tools

- **Draw counts** (`plugin/src/main.cpp`, test mode only): the plugin replaces Present,
  SetTexture and the four draw methods in the device's method table (the device pointer
  RenderWare keeps at 0xC97C28) with counters; Present closes a frame. Each sweep picture
  logs the last whole frame's `draws`, `triangles` and texture changes, each sweep's end
  line their means and the most draws in one frame, each camera shot's `state` line the
  same. Under DXVK the calls are counted on the game's main thread before DXVK's own
  worker thread executes them.
- **Profiler** (shot-list command `profile 1`): during each following sweep a thread
  suspends the main thread about every 1.9 ms (a 1 ms sleep), reads its instruction
  pointer and 4 KB of its stack, and lets it go on; nothing is allocated while it is
  stopped. Logged at the sweep's end: samples by module, the exe's hottest 16-byte
  buckets, the exe return addresses on the stack (a stack scan: return addresses right
  after a call instruction; stale values can appear, so these are approximate), and the
  innermost exe caller when the thread is outside the exe. Resolved offline with
  gta-reversed's address list (8,955 function starts, used as documentation only) and
  the call targets read from the user's own exe: `local/spikes/p28/symbols.py`,
  `callees.py`. The profiler costs frame rate; profiled runs are not counted as
  frame-rate runs.
- **`weather <id>`**: forces the weather, so colour comparisons across runs share their
  light (14, sunny countryside, for the crown measurements).
- **`limiter <n>`** (diagnostic only, see "What else stands in the way").
- **`meshstats.py`** now reports materials and distinct textures of a working set by
  kind (`materials_by_kind`, `distinct_textures`).

## What was run

| Label | Build | Shots | What it is |
|---|---|---|---|
| `p28-before1`, `p28-before2` | the installed spike 27 build (`p27-final`, engine path, committed code) | `full.shots.txt` (spike 27's final list), the second with dusk views added (`full2`) | before, two clean runs |
| `p28-prof1`, `p28-prof2` | the same | `profile`: town, low, town, profiled | where the town's time goes |
| `p28-lim` | the same | `limiter` | diagnostic of the timer loop (the command missed by one byte that run; nothing changed) |
| `p28-a1` (spike path) | face groups, building atlas, crowns, stand-in masses and bridges | `p28-a1prof` (profiled sweeps), `p28-a1look` (a look run) | the after candidate |
| `p28-crowns-before`, `p28-crowns-a1` | before and a1 | `crowns`: forced weather, noon and dusk, forest road, woods, helicopter sweep | crown colour |
| `p28-match-before`, `p28-match-a1` | before and a1 | `match`: one view of the forest from 420 and 480 m, noon and dusk | crown colour, second method |
| Kiruna | engine path, a1 code | none | still builds: 461 s (with another build running) |

AFTER_RUNS

## Before: what the town's frame time was

**Frame rates and draws, before (measured, two runs, two rounds each).**

| Sweep | fps (before1 / before2) | Draws per frame (mean, most) | Texture changes |
|---|---|---|---|
| Town | 85.2, 81.1 / 85.7, 79.3 | 807 to 950 (most 1,439) | 603 to 725 |
| West to east | 126.3, 126.2 / 127.2, 125.2 | 593 to 602 (most 2,061) | 501 to 507 |
| South to north | 117.2, 113.6 / 116.3, 114.2 | 969 to 981 (most 2,462) | 401 to 413 |
| Low (woods) | 116.6, 117.2 / 117.6, 114.9 | 1,313 to 1,323 (most 2,598) | 348 to 355 |
| Forest road | 129.4 / 129.7 | 1,300 | 278 |
| Air, on foot 150 / 350 m | 129.6, 140.5 / 123.0, 142.8 | 588 / 346 | |
| Air, helicopter 150 / 350 m | 125.8, 120.5 / 119.0, 120.3 | 611 / 348 | |

Streaming peak 294 MB of 384, lowest free address space 612 to 614 MB, pools at init
colmodel 4,543, building 7,914, pointer nodes 71,919 of 140,000, at most 504 stand-ins
and 54 entities in the render lists (both runs).

The town draws fewer times a frame than the woods and runs 30 fps slower. Texture
changes are higher in the town (600 to 725 against 350), but the forest road and the
west-to-east sweep have fewer and run fast; nothing in the counts lines up with the town's
frame rate (measured; inferred: draw calls and texture changes are not what costs).

**Materials before (measured, `meshstats`, town spot, factor 1.8).** 704 materials, 114
distinct textures. Buildings and facades: 490 of the 704 (building looks 283, composed
facade bays 207); roads 97; ground 91. A downtown tile model (`sae_t276`) has 67 materials,
51 of them buildings: 21 composed ground-floor bays (door, shop, shop door and garage bays
of each facade at each half-metre band height: `brick_white_door_30`, `_35` ...), 4 composed
upper storeys, 7 roofs, 5 storey sheets, 11 plain walls, 4 business-front textures. Stock
buildings use a few textures from one shared dictionary; ours draw each look of a tile
once per tile model, so a tile's material count is the number of looks its buildings use.

**Profile before (measured, `p28-prof1` and `p28-prof2`, town sweep, 13,200 samples
each).**

| | Town | Low |
|---|---|---|
| Samples in the exe / in ntdll | 48 to 51 % / 44 to 47 % | 22 % / 70 % |
| `CCollision::TestSphereTriangle` (exclusive) | 16.8, 18.6 % | 0.4 % |
| `CCollision::ProcessLineTriangle` (exclusive) | 8.5, 8.4 % | 1.8 % |
| Ped, bike and car collision (`ProcessEntityCollision` -> `ProcessColModels`, inclusive) | about 37 % | |
| Vertical line tests (`CWorld::ProcessVerticalLine`, inclusive) | 15.6 %, of which the sweep's own ground queries (`FindGroundZForCoord`) 7.2 % | |
| Timer polling at the top of `Idle` (`CTimer::GetCurrentTimeInCycles`, QueryPerformanceCounter) | 38 % | 66 % |
| d3d9.dll (DXVK) | 2 % | 4 % |

Read (gta-reversed, `CCollision::ProcessColModels`): a model's faces are tested against a
ped's or car's bounding sphere one by one unless the model has face groups; with groups,
only the faces of groups whose box the sphere touches. Line tests
(`ProcessVerticalLine`, `ProcessLineOfSight`) test every face either way. The spike 27
audit (`rwfury-audit.md`) had found that every stock model with more than 80 faces has
face groups and that our writer wrote none; our town tile models carry up to 6,200
collision faces each.

## Change 1: face groups (`saearth.writers.col`)

`build_col_model` gives every model with more than 80 faces face groups: the faces are
ordered by a median split of their centres along the longest side, recursively, until a
group holds at most 50 (stock groups: at most 50, median about 31, sampled from 15 stock
models with over 900 faces); each group's box is its faces' bounds plus 5 cm. The faces
are the same, in another order; the file layout is rwfury's, which round-trips the stock
files. Deterministic (ties by face index). Tests: groups cover every face once, boxes hold
their faces, the file round trip keeps them, small models get none, same output twice;
the stock-collision test now compares the faces as a set.

Effect (measured, `p28-a1prof`, profiled): `TestSphereTriangle` 0.6 % of the town
sweep's samples (17 to 19 % before), ped, bike and car collision about 7 % inclusive
(about 37 %). The town sweep ran at 102.4 fps with the profiler on (77 to 82 fps in the
profiled before runs). What is left of the collision cost is the line tests, 13.9 %
exclusive, of which the sweep's own ground queries are 11.1 % inclusive (the sweep asks
for the ground five times a frame, `plugin/README.md`); the game's own vertical line tests
(`CPedGeometryAnalyser::IsInAir` and others) are about 1 to 3 %. Splitting busy tiles'
collision into smaller models would only pay for the harness, so it was not done.

Collision checks in game after the change: AFTER_COLLISION

## Change 2: the building atlas (`saearth.generate.atlas`, `saearth.build.glue.atlasglue`)

Measured first, offline, on the before build's tile models (`local/spikes/p28/growth.py`):

| Atlas of | Pages (2048 px) | Triangles, all ground models | Vertices | Materials (sum over models) |
|---|---|---|---|---|
| nothing (before) | | 1,332,105 | 1,518,209 | 9,481 |
| every building texture, cut at every repeat | 3 | 6,955,228 | 8,612,655 | 4,642 |
| ground-floor bays and business fronts only | 2 | 1,337,084 (+0.4 %) | 1,528,945 | 8,477 |

A page cannot repeat part of itself, so a tiled look must be cut wherever it repeats:
walls of n bays at every bay and storey, roofs and plain walls every 1.5 to 6 m. Done for
every building look, the buildings' triangles grow about five times (328k to over 6 M
map-wide: a warehouse roof of 2 m repeats becomes thousands of pieces) and the largest
tile models pass 170k vertices. Refused. The ground-floor bays (door, shopfront, shop
door, garage and dock bays at their band heights; 61 of the facade textures) and the
business fronts are drawn in runs of a few bays one storey tall, so cutting them costs
nothing; they are also most of the variety per tile.

The rule: those looks are packed onto pages (2048 px, most used first, shelf packing by
height then name, cells on 32-pixel corners with a 16-pixel border of the look's own
wrapped pixels, so box-filtered mip levels keep cells apart down to level 4); each face
using one is cut at its repeat lines (U and V), its pieces mapped into the cell; positions,
UVs and vertex colours are interpolated along the cuts, so storey bands and vertex
colours stay as they were (night colours and lit windows can use them). Faces of other
looks are untouched. A build check refuses a model that still names an atlased look.
Tests: packing deterministic and non-overlapping, page pixels wrap into the border, cuts
keep area, winding and cell bounds, materials bounded.

Lock Haven: 70 looks on 2 pages (85 % and 57 % filled); `saeground.txd` 6.92 to 9.37 MB.

| Town working set (`meshstats`) | Before | After (`p28-a1`) |
|---|---|---|
| Materials, factor 1.8, map origin | 704 | 548 |
| Materials, factor 1.8, (190, -169) | 655 | 497 |
| Materials, factor 1.0, map origin | 199 | 150 |
| Distinct textures, factor 1.8 | 114 | 68 |
| Composed facade materials, factor 1.8 | 207 | 43 |
| Triangles, factor 1.8 | 116,591 | 118,109 |

Draw calls in game: AFTER_DRAWS

## Change 3: far crowns (`saearth.generate.canopy`, `saearth.generate.stands`, `saearth.build.glue.lodtex`)

What was wrong (read): the crown texture was a sum of sine products repeated every 8 m
from above, a plaid at any distance; the crowns were five-sided double pyramids or two
five-sided rings; their colour was a constant sampled from pictures (`CROWN_COLOUR`)
divided by the texture's mean; and their material had the stand-in's lighting (ambient
and diffuse 0: prelit only) while the trees have ambient and diffuse 1.0, so the game's
light changed the trees and not the crowns.

Now:

- **No pattern:** the crown texture is one flat colour (8 x 8); light and shade come from
  the vertex colours and the game's light.
- **Shape:** "lumpy" crowns, two rings of six vertices each a little in or out and up or
  down (a hash of the crown's place and the vertex, up to 22 % of the radius and 6 % of the
  height), the top off centre: 14 vertices and 24 triangles (12 and 20 before).
- **Colour by rule** (`stands.crown_look`): the shared crown texture is the mean of the
  kinds' leaf textures over their opaque pixels, weighted by how many trees of each kind
  stand; each crown's prelit colour is its kind's leaf prelit colour (the outer half of the
  cards' vertex greys times the leaf tint, as `treekit` colours them) times its leaf
  texture's mean over the shared one. Lock Haven: texture (48, 54, 34). Tests on
  synthetic kinds and textures.
- **Light:** the crowns' material takes the trees' ambient and diffuse (1.0); neither has
  normals, so both get prelit plus the game's ambient light.

Measured (forced weather 14, noon and 20:00): CROWN_RESULTS

## Change 4: stand-ins for buildings and bridges

- **Building masses** (`lodtex.stand_in_masses`): walls on a 32-pixel bay texture (white
  wall, one dark window per bay and storey, `sael_bays` in the stand-in dictionary), one
  repeat per 3 m along and up, their vertex colour raised by the texture's mean so the
  average colour is the one they had; roofs and other flat faces on its plain point. The
  masses already were the stand-in's second material (untextured), so this adds no
  draw call; untextured street-tree crowns in the same stand-ins join that material on the
  plain point (one material fewer where they were separate).
- **Bridges** (`texturing.stand_in_structures`): the tile's piers, abutments, parapets
  and girders (the concrete, barrier and steel looks, not the guardrails) in their
  structure colours on the plain point, added to the stand-in after its deck.

Seen (`p28-a1look`): at 600 m the longest lit bridge now reads as a bridge, with its piers
standing in the river and its parapets (`perf_litbridge_600m`); before only a deck line.
The building masses at 600 and 1,500 m look as before: a window is under a pixel there and
the texture's mips average to the wall colour (`perf_bld1_*`, `perf_bld2_*`); the windows
show only closer than about 500 m, where the detailed buildings are drawn anyway.

Stand-in cost (measured, `meshstats`): median vertices 369 to 390, p90 2,688 to 3,136 (the
lumpy crowns), stand-in model files 49.5 to 57.3 MB; `saelod.txd` 6.38 MB, unchanged.

## Change 5: a map that needs the runtime plugin says so

`pipeline.map_requirements`: when a map's models need more pointer nodes than the stock
pool holds (the estimate of spike 27), the build result and the manifest carry
`requires.runtime_plugin` (reason, nodes, stock and raised pool; counts only,
deterministic). `get_build_status` returns it; `check_build` returns `requires` and
`requires_note` (plain words: why, what happens without it) and lists the plugin among the
install blockers unless it is installed and current; `install_map` refuses then, with the
why and "install or update the runtime plugin in Setup". A plugin that is installed but
differs from the app's ("warning" in Setup) blocks such a map, since an older plugin does
not raise the pools; maps within the stock pools install as before. The app's build panel
shows the note. Tests: requirements only over the stock pool, manifest field, an outdated
plugin blocks only a map that needs it. MCP contract test passes.

AFTER_SECTIONS

## What else stands in the way: the timer loop at the top of Idle

Measured: 38 % of the town sweep's main-thread samples before, 52 % after, and 66 % of
the low sweep's are inside QueryPerformanceCounter called from
`CTimer::GetCurrentTimeInCycles`, called from the loop at the top of `Idle` (0x53E920),
which waits until 14 timer units have passed since its last exit (read: the exe's bytes
and, in game, the same bytes in memory: no mod changes it). With fewer collision tests the
main thread now spends half of each town frame in that loop. The arithmetic does not
close: a 14 ms wait would cap the game at 71 fps, and it runs at up to 143 fps; so the
unit is not a millisecond on this machine, or the loop is not reached every frame. Not
settled. It sets a floor under the frame time that our map cannot lower; changing it
changes the game's timing and physics, so it is the owner's call and was not touched (the
`limiter` command exists for a diagnostic run only).
