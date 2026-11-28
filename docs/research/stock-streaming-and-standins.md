# How the stock map is cut up, streamed and replaced at distance, and what our generator should do

Date: 2026-11-26. Research only; nothing in the repo or the game install was changed except this file.

Evidence words used throughout:

- **measured**: parsed from the owner's install (gta.dat, text IPLs, binary IPL streams in `gta3.img` and
  `gta_int.img`, IDE, the model catalogue `local/library/catalog/index.json.gz`, TXD and DFF headers) or from our
  built map `local/spikes/realterrain` (read only).
- **read**: taken from the reverse-engineered source in `local/reference/gta-reversed` (file named), described in
  our own words, or from the GTAMods wiki page "Item Definition".
- **inferred**: reasoned from the above, not seen in game.

No game bytes are copied here. Model names appear only as pointers. Scratch scripts are in the session scratch
folder, not the repo.

## 1. Summary for a non-specialist

**How the original map is organised.** The PS2 had 32 MB of memory and a 13.5 MB streaming budget, so the map is
a very large number of small pieces. A median model file is 10 KB; a typical ground piece is 370 vertices; one
building is its own model. The game keeps only what is near the camera in memory. Each detailed piece has a
cheap twin (a "stand-in", the game's LOD) that is drawn when the detailed piece is not.

**What we found that is not in the usual description.**

1. Stock stand-ins are not "one per block of buildings". 6,037 of 6,050 stand-ins have exactly one detailed
   piece. The "block" is the building itself (median footprint 31 m) or a ground chunk (median 229 m). Only 13
   stand-ins have 2 to 4 children, and the loader treats those specially (section 4). Our one tile, one
   stand-in design is the stock pattern.
2. Our 250 m tile is the same size as a stock ground chunk (229 m median). What differs is how much is in it:
   our median tile has 28,224 vertices, a stock ground chunk 370 (p90 1,349, max 4,610).
3. About 80% of stock placements have no stand-in at all: street furniture, trees, bushes and props simply vanish
   at 50 to 150 m. Only buildings, roads, ground and a few tree clumps have stand-ins.
4. Stock repeats the small things and never repeats the big ones: 91.7% of the models are placed once (10,372 of
   11,316) and they hold 93% of the unique vertices, while 62 models are placed 100 or more times. Trees are the
   exception that matters to us: a stock forest is a handful of "copse" clump models (one has 736 vertices, is 69
   m wide and is placed 294 times, with its own 56 vertex stand-in).
5. Our build holds more geometry than the whole stock map: 16.2 million vertices in the tile models (measured)
   against 13.2 million for every stock exterior placement added up. 84% of our tile triangles are trees, but
   only in the 444 wooded tiles.
6. In town the cost is not the forest. Within 538 m of the map origin (16 tiles) trees are 1% of the triangles;
   walks and kerbs are 35%, paved and lawn ground 22% (other ground surfaces 29% in all), buildings 18%, roads
   9% (measured). That is 187,000 triangles against about 75,000 to 79,000 for a stock town view at the same
   draw-distance factor.

**What to do, ranked** (details in section 8):

1. Separate the forest from the ground tile, using the stock copse pattern (a forest patch with its own cheap
   stand-in). Biggest effect on memory and loading in wooded areas, probable effect on frame rate in woods, no
   effect on the town.
2. Slim the town tile: sidewalks, kerbs, paved and lawn cells are 57% of town triangles. Merge flat ground cells
   and move kerb detail into a short-range model. Likely fix for the town frame rate, to be confirmed by
   switching layers off one at a time.
3. Make the stand-ins textured and give them what they lack (bridges, building boxes). This is the pop-in fix,
   especially from the air, where stand-ins are the map.
4. Use the roughly 11,000 model ids freed by the dropped stock exterior, so splitting tiles does not hit the
   20,000 ceiling.
5. Instance small repeated pieces (forest cells, bridge parts) only where the terrain is gentle.

Frame rate cannot be attributed from these numbers alone; the in-game tests that decide are in section 9.

## 2. How the stock map is cut up (measured)

### 2.1 Counts

| Item | Value |
|---|---|
| IPL files read | 52 IPL lines in gta.dat; 242 files in all once the binary streams are added: 52 text (14 are zone or path files with no instances), 164 exterior binary streams in `gta3.img`, 26 interior streams in `gta_int.img` |
| Exterior placements | 45,221 (text 8,883, streams 36,338); interior 5,714 |
| Unique models placed outside | 11,316 |
| Placed once | 10,372 (91.7%); twice 108; 10 or more 428; 100 or more 62 |
| Placed vertices (every placement counted) | 13,242,846 |
| Unique-model vertices (each model once) | 5,172,907, of which 4,825,607 (93%) in models placed once |
| Share of placed vertices in models placed once | 36.4%; placed 5 or fewer times 40.3%; 10 or fewer 45.5% |
| Text IPL placements that are stand-ins | 6,153 of 8,883 |
| Stream IPL placements | 36,338, of which 4,648 link to a stand-in in the parent text file |
| Instances per exterior stream file | median 224, p90 305, max 377 (limit 4,096); file size 10 KB median, 16 KB max (sector rounded) |

By kind (catalogue auto-class; placements / unique models): street furniture 15,825 / 780; trees 8,069 / 127;
stand-ins 6,154 / 4,316; bushes 3,069 / 102; buildings 2,758 / 1,563; other 2,546 / 430; unknown 1,925 / 627;
roads 1,631 / 1,408; ground ("land") 1,581 / 1,504; building parts 1,036 / 336; rocks 533 / 104.

Most reused models (placements): telegraph pole 1,362; lamp post 1,338; small bush 1,008; a street-piece mesh
957; lamp 935; palm 871; lamp 845; traffic light 729; fence 636; bollard light 623; traffic signal 581. All are
under 530 vertices, most under 130.

### 2.2 Size distributions of the placed models (unique models; median / p90 / max)

| Kind | Models | Vertices | Triangles | Collision faces | Draw distance (m) | DFF file KB | Materials |
|---|---|---|---|---|---|---|---|
| stand-in | 4,316 | 94 / 424 / 2,620 | 60 / 261 / 1,640 | none | 800 / 1,500 / 1,500 | 6 / 18 / 130 | 2 / 7 / 22 |
| building | 1,563 | 847 / 2,218 / 6,912 | 556 / 1,431 / 4,215 | 100 / 439 / 1,994 | 130 / 200 / 299 | 36 / 90 / 264 | 8 / 17 / 38 |
| ground | 1,504 | 370 / 1,349 / 4,610 | 256 / 902 / 2,864 | 178 / 598 / 2,342 | 230 / 299 / 1,400 | 16 / 56 / 176 | 4 / 11 / 23 |
| road | 1,408 | 329 / 1,133 / 8,546 | 202 / 665 / 4,852 | 126 / 387 / 2,204 | 200 / 299 / 450 | 14 / 46 / 328 | 3 / 7 / 24 |
| street furniture | 780 | 126 / 740 / 5,578 | 84 / 480 / 2,910 | 0 / 78 / 890 | 150 / 250 / 1,000 | 7 / 34 / 212 | 2 / 5 / 19 |
| building part | 336 | 240 / 1,080 / 2,516 | 177 / 824 / 2,158 | 4 / 229 / 637 | 123 / 200 / 600 | 12 / 45 / 100 | 2 / 8 / 21 |
| tree | 127 | 187 / 484 / 1,016 | 132 / 313 / 683 | 0 / 17 / 238 | 150 / 299 / 600 | 10 / 22 / 42 | |
| bush | 102 | 147 / 824 / 1,840 | 96 / 571 / 1,652 | 0 / 53 / 126 | 90 / 159 / 299 | 8 / 37 / 88 | |
| rock | 104 | 196 / 950 / 3,289 | 216 / 785 / 1,820 | 180 / 427 / 792 | 220 / 299 / 600 | 10 / 45 / 124 | |
| all placed models | 11,316 | 218 / 1,172 / 9,604 | | | | 10 / 48 / 376 | 3 / 10 / 47 |

Placement-weighted draw distances (what a camera meets): street furniture median 62 m (p90 120); trees 150
(p90 299); buildings 110 (p90 190); ground 210 (p90 299); roads 180 (p90 299); stand-ins 800 (p90 1,500). Only 331
non-stand-in models (448 placements) have a draw distance over 300.

Collision archives: 216 `.col` entries in `gta3.img`, median 82 KB, max 210 KB, 17.7 MB in all (they stream by
area, section 4). The largest archive entry of any kind is a 2.6 MB texture dictionary; the largest model file
is 376 KB.

Item flags among placed models (bit meanings from the GTAMods wiki): no-shadow 4,637; draw-last 1,800;
backface culling off 1,247; road 773; no z-write 244; additive 79; tree (wind) 55; garage door 52; palm 10;
tag 8; timed objects 142; animated 29.

### 2.3 The stand-in system (measured)

- **Link.** In a text IPL each placement ends in a `lod` index into the same file's placement list (-1 for none).
  In a binary stream file the index points into the placement list of its parent text IPL (all 4,648 stream links
  resolve). The stand-in is an ordinary placement of an ordinary model whose name begins "LOD", at the same
  position as the detailed piece.
- **Fan-out.** 6,050 stand-ins have children: 6,037 have one, 11 have two, 2 have four. 104 have none (distant
  signs and seat props). One chain.
- **What has one.** 8,440 detailed placements are linked: buildings 2,267 of 2,758; roads 1,407 of 1,631; ground
  1,261 of 1,581; trees 353 of 8,069; street furniture 301 of 15,825; building parts 134 of 1,036; bushes 17 of
  3,069. Unlinked: 7,716 trees, 15,524 pieces of street furniture, 3,052 bushes, 2,533 "other", 1,670 "unknown".
- **Footprint per stand-in** (bounding box, longer side; the same as its detailed piece): buildings median 34 m
  (p90 87, max 322); roads 139 m (p90 230); ground 229 m (p90 319, max 510); tree clumps 66 m; street furniture
  20 m. A ground stand-in covers one ground chunk; a building stand-in one building.
- **Size.** Stand-in vertices: buildings median 124 (p90 379); roads 48; ground 147 (p90 609, max 1,963); tree
  clump 56. Against their detailed pieces: median 18% of the vertices, p90 70%. The whole set: 4,316 models,
  38.2 MB of model files plus 129 texture dictionaries of 11.7 MB, about 50 MB (the PS2 article quotes 54 MB).
  987,000 vertices if all were placed.
- **Textures.** Stand-in dictionaries hold small textures: of 4,979 textures, 1,926 are 32 px, 2,420 are 64 px,
  546 are 128 px; detailed dictionaries hold mostly 128 and 256 px. Stand-ins are textured, not just coloured.
- **Draw distances.** Stand-in: 400 (959), 450 (657), 600 (982), 800 (1,288), 1,000 (290), 1,200 (157), 1,400
  (133), 1,500 (1,499). By child: ground median 1,500; roads 800; buildings 600 (p90 1,500); trees 600.
  Detailed pieces that have a stand-in: 100 to 299 (buildings median 110, roads 200, ground 230). Stock rule:
  detailed 100 to 300, stand-in 400 to 1,500.
- **How many at once.** In Los Santos downtown 599 stand-in placements lie inside their own draw distance, all
  directions (89,841 vertices); within 1,500 m there are about 2,000. The renderer's list for them holds 1,000.

### 2.4 Three stock areas, near and far

Method: multiplier 1.0, all directions (not the view cone), distance from each object's own position. The game
measures a detailed piece from its stand-in's position, so the real hand-over differs slightly.

**Dense city block, Los Santos downtown, centre (1490, -1670), radius 150 m.** 212 detailed placements: 103
street furniture, 39 trees, 26 bushes, 12 road pieces, 10 buildings, 4 ground pieces; 56,137 vertices. Linked
to a stand-in: 34 (9 buildings, 11 road pieces, 4 ground, 6 street furniture, 4 other); those 34 pieces have
24,822 vertices and their stand-ins 3,937 (median 72 each). Furniture, trees and bushes (178 placements, 31,315
vertices) have no far version and disappear at 50 to 150 m. Within 300 m and inside each object's own distance:
156 placements, 44,978 vertices, 29,094 triangles, 25 texture dictionaries with 231 textures (7.6 MB), 1.4 MB of
model files. Far: about 2,000 stand-ins within 1,500 m, 260,000 vertices placed, 10 MB of model files, 50
dictionaries (4.2 MB).

**Suburban street, Grove Street, centre (2495, -1665), radius 200 m.** 498 detailed placements: 243 street
furniture, 85 trees, 38 buildings, 37 other, 27 road pieces, 25 bushes, 19 ground pieces; 128,476 vertices.
Linked: 85 pieces (36 buildings, 25 road, 12 ground), 37,572 vertices, with 87 stand-in placements of 8,820
vertices in all. 413 placements (90,904 vertices) have no stand-in. Ground pieces: 46, median 80 x 52 m. Within
300 m and own distance: 183 placements, 44,762 vertices, 28,185 triangles, 29 dictionaries (311 textures, 8.8
MB), 1.1 MB of model files.

**Countryside with woods.** Angel Pine area (centre (-2100, -2400), radius 300 m): 472 detailed placements (211
furniture, 102 trees, 48 buildings), 74 stand-ins, 38 ground pieces of median 91 x 65 m; only 9 of the 102 trees
have a stand-in. Open country, Whetstone (centre (-1500, -1900), radius 400 m): 102 detailed placements, 29
trees of which 28 are clumps with a stand-in, 20 ground pieces of median 227 x 192 m, 55 stand-ins in all; within
300 m only 26 placements are inside their own distance (14,432 vertices). Near: individual trees (150 m) and
clumps (299 m). Far: the ground stand-in (1,400 to 1,500 m) carries the colour and the clump stand-ins (600 m)
carry the woods.

### 2.5 Forests and tree lines (measured)

- Individual stock trees: 54 to 450 vertices, draw distance 150 (the common ones) or 299; 96% have no stand-in.
- Forest at scale is a clump model: `vbg_fir_copse` 736 vertices, 426 triangles, 69 m wide, 115 m tall, draw 299,
  placed 294 times, 290 of them with a 56 vertex stand-in at 600 m; `sm_redwoodgrp` 404 vertices, 42 m wide, 119
  placements, 61 with stand-ins; `sm_fir_tallgroup` 393 vertices, 142 placements, no stand-in.
- Beyond 600 m a stock wood is the ground stand-in (1,400 to 1,500 m, textured) with no individual trees.
  Whether stock ground stand-in textures paint woods into the colour was not checked.

## 3. Texture economy (measured)

| | Stock | Ours (`local/spikes/realterrain`) |
|---|---|---|
| Texture dictionaries | 3,272 files, 673 MB, median 112 KB, p90 534 KB, max 2.5 MB | 1 shared `saeground.txd` (6.9 MB, 150 textures) plus 81 per-tile `saesN.txd` (one 512 or 1,024 px texture each; median 43 KB, 5.9 MB in all) |
| Textures | 31,116, median 4 per dictionary (p90 24, max 165); median 8 KB (p90 43) | 150 in the shared one |
| Sizes | 128 px 12,224; 256 px 9,979 (405 MB of 673); 64 px 5,700; 512 px 887; 32 px 2,268 | shared dictionary: 89 at 256 x 256, 19 at 128 x 128, 8 at 512 x 512, others mixed |
| Format | DXT1 28,206; DXT3 2,043; uncompressed 867 | DXT1 |
| Sharing | 1,625 dictionaries serve the 11,316 placed models; median 3 models per dictionary (p90 14, max 269); 96% of models share with at least one other, 51% with 19 or more; 502 dictionaries serve a single model | every tile points at `saeground` (495 tiles) or its own `saesN` (81 tiles) |
| Parents | 37 parent links in all IDE files, mostly vehicles and "gb_" billboards; the map does not use parents to share textures | one `txdp` section in the tile IDE; not otherwise used |
| Typical area | 25 to 29 dictionaries, 180 to 370 textures, 6 to 10 MB for detailed pieces within 300 m, plus 3 to 5 MB for stand-in dictionaries | all 150 textures sit in memory whenever any tile is loaded; a tile uses a median of 21 of them (p90 43, max 74) |

Stock shares by theme and by area (one stand-in dictionary serves 198 models, "seabed" 269), not through
parents. A typical stock building dictionary is 300 KB (median for dictionaries dominated by buildings), ground
362 KB, roads 349 KB. Ours is one 6.9 MB block loaded once and kept while any tile is needed: cheap in ids (one)
but fixed in size, and every new look grows it.

Memory accounting (read, `Streaming.cpp`): a loaded model counts as the sector-rounded size of its file in the
archive (the code subtracts the file size in 2,048 byte sectors when it removes one), not the decoded size. A
1 MB tile file counts 1 MB.

## 4. The streaming rules (read, from gta-reversed; described in our own words)

### 4.1 Grids

| Grid | Stock | Source |
|---|---|---|
| Entity sectors (buildings, dummies) | 120 x 120 cells of 50 m over -3000 to 3000 | `World.h` |
| Repeat sectors (objects, vehicles, peds) | 16 x 16 cells (375 m) | `World.h` |
| Big-building (stand-in) cells | 30 x 30 of 200 m | `World.h` |
| Bounds | an entity is added to every cell its bounding rectangle touches, clamped to -3000 .. 2999 | `Entity.cpp` |

An entity costs one pointer node (pool 70,000) per cell it overlaps. A 250 m tile touches about 25 to 36 50 m
cells (inferred from its rectangle; the spike notes say about 25).

### 4.2 What decides that a model is requested, shown and dropped

1. **Every frame the renderer scans the cells in view.** Ordinary cells are scanned only inside a frustum
   triangle cut at 300 m whatever the far clip; the big-building cells use the full far plane (`Renderer.cpp`
   `ScanWorld`). Anything meant to be seen beyond 300 m must be a "big building".
2. **Big building.** At load an entity becomes one if it has stand-in children, or if camera multiplier x draw
   distance exceeds 300 (`FileLoader.cpp` link step, `Entity.cpp` `SetupBigBuilding`). Effects: its collision is
   switched off, the entity is never deleted when streamed out, its model owns its collision model, and it lives
   in the 200 m cells. The multiplier defaults to 1.0; our spikes measured 1.8 on the dev machine (299 becomes
   538). Whether the slider value is already applied when placements load is not shown by the source (inferred
   not; our tiles keep collision, which fits).
3. **Distance and draw distance.** Distance is measured to the stand-in's position when the entity has one
   (`SetupEntityVisibility`). An entity draws while distance is under multiplier x draw distance, capped at far
   clip plus its bounding radius. Beyond 300 m, entities with a larger allowance have their distance reduced by
   (allowance minus 300).
4. **Fade.** A model fades in over 20 m of distance, or (draw distance / 15 + 10) m when its draw distance is over
   150 and it has no stand-in (`SetupMapEntityVisibility`, `CalculateFadingAtomicAlpha`).
5. **Hand-over with the stand-in.** The stand-in stays drawn until all its children are drawn at full opacity; a
   child still fading in does not count, so the stand-in keeps showing under it. At load, a stand-in with more
   than one child keeps its children only if each child model owns its collision model, and those get their draw
   distance forced to 400; otherwise the link is removed (`FileLoader.cpp`, link step). With one child, the
   stand-in's own collision is dropped in favour of the child's. This is why stock has almost no multi-child
   stand-ins and why ours should stay one to one.
6. **Requesting.** A model whose entity is within draw distance + 50 m but not loaded is requested when its cell
   is within 100 m of the camera or within 0.36 rad (about 21 degrees) of the heading; big buildings within 283 m
   or 0.7 rad (40 degrees); while something visible is waiting, new requests are held back. In addition the
   streamer itself (`Update`) requests, when the camera is under 50 m above the ground, everything in the 50 m
   cells within 80 m of the camera (40 m inside); at 50 m or more above the ground it requests only stand-ins
   within the far clip. With the player in a vehicle well above the ground (`ms_bInTheSky`) the renderer stops
   requesting detailed models.
7. **Altitude.** Camera world height over 80 stretches the draw distance of big buildings with no stand-in of
   their own (that is, the stand-ins) by up to 2.2 at height 250, times the time-cycle value
   (`ConstructRenderList`). It uses world z, not height above ground (read); inferred consequence: a town high
   above sea level already gets some stretch at ground level.
8. **Dropping.** Before loading a file the streamer asks for room (`MakeSpaceFor`): it walks the loaded list from
   the least recently used end and removes models that are not flagged keep-in-memory and have no references;
   texture dictionaries go when nothing loaded uses them; then it deletes the render objects of entities that are
   off screen, outside the current area, beyond draw distance + 50 m or beyond the far clip; last it clears
   cells behind the camera, from 10 down to 2 cells back. Spike 16 saw stand-ins evicted when the 50 MB filled.
9. **Memory budget.** Stock exe default 50 MB; `stream.ini` here says 13,500 (which wins is unresolved, see
   `prior-art-and-limits.md`). Memory used is file size. Two channels read up to 16 consecutive models at a time
   in disc order; the buffer is sized from the largest entry in any archive and an entry larger than half of it
   loads alone on the first channel (`RequestModelStream`). A dense stock bubble is 1.1 to 1.6 MB of detailed
   model files, 6 to 10 MB of their textures, 7 to 10 MB of stand-in files and 3 to 5 MB of stand-in textures:
   about 18 to 26 MB (measured file sizes, inferred as a loaded set), roughly half the PC budget.
10. **Binary placement streaming.** A stream file's bounds come from its instances, grown by 200 m (350 m when
    any instance has a draw distance over 150); it is requested when the player (plus up to 40 m look-ahead per
    axis in a vehicle) is inside the bounds shrunk by 160 m, so effectively within about 40 m (190 m for files
    with long-draw objects) of its instances. 256 file slots, 4,096 instances per file, 40 parent arrays for
    stand-in indices (`IplStore.cpp`).
11. **Collision.** Each collision archive's area is the bounding box of the placements that use it; it loads
    when the player's position, pushed ahead by 20 times a vehicle's velocity, is inside; other tracked entities
    use the box shrunk by 80 m (`ColStore.cpp`). 255 slots; stock archives are 82 KB median.
12. **Interiors.** Own area codes, placed far from the map; their placement files load when the player is inside
    their bounds shrunk by 140 m; the ordinary scan does not cover them.

### 4.3 Limits at stock values, and what we already raise

The full list (pools, ids, slots, renderer lists) is in `docs/research/prior-art-and-limits.md`. The ones that
bear on this topic:

| Limit | Stock | Raised by our plugin or an adjuster? |
|---|---|---|
| Model infos (ids) | 20,000 (0 to 19,999) | no |
| Atomic model-info store | 14,000 | no (the stripped base leaves room) |
| Buildings / Dummys / Objects pools | 13,000 / 2,500 / 350 | no |
| Colmodel pool | 10,150 | no |
| Pointer nodes single / double | 70,000 / 3,200 | no |
| Visible entity / visible LOD / super LOD / invisible lists | 1,000 / 1,000 / 50 / 150 | no |
| IPL slots / instances per file / parent arrays | 256 / 4,096 / 40 | no |
| COL slots | 255 | no |
| TXD slots | 5,000 | no (3,610 used at last count) |
| Streaming memory | 50 MB | **yes**: the plugin sets it at game init, default 384 MB, floor 256, with an address-space guard (`plugin/src/main.cpp` near line 907; STATUS spike 26) |
| Keep stand-ins loaded | stock evicts | **yes**: the plugin requests every long-range model as game-required, again every 300 frames (`plugin/README.md`) |

The plugin raises nothing else; no limit adjuster is installed. The renderer lists hold only entities in view.

## 5. Our built map, measured the same way (`local/spikes/realterrain`, 723 MB)

| Item | Ours | Stock comparison |
|---|---|---|
| Tile models | 576 of 250 m; vertices median 28,224 / p90 52,571 / max 53,081; triangles 17,822 / 52,770 / 53,280; materials 21 / 43 / 74; file 1.0 MB / 2.3 / 2.3 | ground pieces 370 / 1,349 / 4,610 vertices; 4 / 11 / 23 materials; 16 / 56 / 176 KB |
| Tile totals | 16.15 million vertices, 13.77 million triangles, 665 MB of files | stock detailed model files 194 MB; 13.2 million placed vertices |
| Triangles by use | trees 83.9% (444 tiles; median tile 12,540 tree triangles); non-tree median 2,014 (p90 10,522, max 19,817): ground-like 1,700, buildings 84, roads 174 | |
| Stand-ins | 576 tile stand-ins plus 2 ring models; vertices 1,737 / 2,633 / 4,800; triangles 2,091 / 4,200 / 9,216; file 69 KB / 127 KB / 262 KB; 42 MB in all; one material, no texture; draw distance 1,500 | ground stand-in 147 / 609 / 1,963 vertices, textured |
| Collision (`terrain.col`) | 29.9 MB, 1,160 models; tile faces 1,390 / 4,174 / 7,698; trunk boxes 385,213 (median 418 per tile, max 1,744) | ground piece 178 / 598 / 2,342 faces |
| Props | about 6,800 placements of stock models in 7 text IPLs of 1,000, plus bridges, fuel, shops, pickups | |
| Ids | tiles 18,631 to 19,206, stand-ins 19,207 to 19,782, others to about 19,825 | stock uses 320 to 18,630 |
| Link | tile to stand-in one to one (`lod` index in `terrain00.ipl` etc.) | stock pattern |

A tile triangle here counts leaf cards drawn from both sides, so a tree is about 31 triangles in the file
against the 18 quoted in spike 24 (measured).

Working set at two spots (tile positions from the terrain IPLs, distance to each tile's centre, all directions;
multiplier 1.0 and 1.8, so tile draw distance 299 and 538 m; stand-ins within 1,500 m):

| Spot | Mult | Tiles | Vertices | Triangles | Materials (draw calls) | Tile files | Stand-ins in range | Their vertices |
|---|---|---|---|---|---|---|---|---|
| map origin (town) | 1.0 | 4 | 122,473 | 53,369 | 217 | 4.0 MB | 112 | 166,552 |
| map origin (town) | 1.8 | 16 | 424,268 | 187,165 | 757 | 14.1 MB | 112 | 166,552 |
| wood (550, 875) | 1.0 | 4 | 172,044 | 170,213 | 61 | 7.5 MB | 110 | 177,343 |
| wood (550, 875) | 1.8 | 16 | 503,119 | 480,170 | 344 | 21.7 MB | 110 | 177,343 |
| stock Grove Street | 1.0 | | 44,762 | 28,185 | 549 | | | |
| stock Grove Street | 1.8 | | 119,309 | 75,298 | 1,457 | | | |
| stock downtown LS | 1.8 | | 120,904 | 79,297 | 1,235 | | | |
| stock Angel Pine | 1.8 | | 157,689 | 103,043 | 1,518 | | | |

Reading: at the same factor ours draws about 3.5 times the vertices and 2.4 times the triangles of a stock town,
but about half the materials, so frame cost here is geometry rather than draw calls (inferred; no profiling).
Stand-in vertices in range (167,000 to 177,000) are high next to the stock stand-ins that are inside their own
distance in a dense area (90,000 in downtown LS).

The town spot, 16 tiles, by triangles (measured): sidewalk, kerb and walk 35.0% (walk concrete 24.7%, kerb 9.2%),
other ground surfaces 29.0% (paved 11.1%, lawn 10.7%), buildings 18.2%, roads 8.8%, bridge and guardrail 5.9%,
facades 2.5%, trees 1.0%. In the wood, trees are 93%.

## 6. Why the stock design looks the way it does (inferred)

- Detail comes in many small entities each with its own draw distance, so the area drawn in detail is a rough
  circle of 100 to 300 m with different radii for different things; stock never draws a 250 m block of
  everything at one distance.
- Distant cost is the stand-in set: about a fifth of its piece, small textures, never merged across objects.
- Most cheap props (80% of placements) have no far version and drop out at 50 to 150 m, which keeps draw count
  and stream size flat.
- Repeated geometry is small (under 530 vertices); large geometry is unique. The one stock device for repeated
  large vegetation is the clump model.

## 7. Where our design differs

| | Stock | Ours |
|---|---|---|
| Unit of detail | one entity per building, ground chunk, tree, lamp | one entity per 250 m tile holding everything except props |
| Draw distance | 50 to 300 m by kind; stand-ins 400 to 1,500 | tile 299 (538 at slider 1.8); stand-in 1,500 |
| Stand-in | per object, textured, about 18% of the piece | per tile, vertex-coloured, 1,737 vertices (12 times a stock ground stand-in) |
| Repeated vegetation | clump models reused hundreds of times | 385,000 trees baked into tiles |
| Collision | per model, area-streamed archives of 82 KB | one 29.9 MB loose file loaded at start; trunk boxes inside |
| Textures | many small dictionaries shared by theme | one 6.9 MB dictionary plus a per-tile atlas |
| Ids | 320 to 18,630 | 18,631 to 19,825 |

## 8. Recommendations, ranked

Ranked by expected effect on frame rate, memory and pop-in together. Each gives the numbers, cost and risk.
"Test" means an in-game run is needed before it is trusted.

### R1. Separate the forest from the ground tile, following the stock copse pattern

What: the ground tile keeps terrain, roads, walks, buildings; the tile's trees go in a second model, a forest
patch, with its own draw distance and its own stand-in (a crown model) placed one to one. That is how the stock
clump models work (290 of 294 `fir_copse` placements have a 56 vertex stand-in at 600 m).

Numbers: trees are 83.9% of tile triangles (11.9 of 13.8 million) in 444 tiles; a ground tile alone has a median
of 2,014 triangles. In the wood at slider 1.8 the drawn geometry is 503,000 vertices, 93% trees. A patch draw
distance of 150 (270 m at slider 1.8, against 538 m for the tile now) draws about (270 / 538) squared = 0.25 of
today's trees (inferred from area; the real figure depends on the view cone). Streaming: the ground tile file
falls from 1 to 2.3 MB to roughly 50 to 300 KB, so it loads sooner and the forest streams after it; 665 MB of
tile files becomes about 100 MB of ground plus about 560 MB of patches.

Cost: two models per wooded tile; 444 patches plus 444 crown stand-ins = 888 ids; watch the visible list limits
(1,000 each) and the 70,000 pointer nodes (a patch touches the same 25 to 36 cells as its tile). The crown
geometry exists (55,012 crowns, 49,892 over stands).

Risks: (a) The tile's own stand-in is hidden while the tile draws, so crowns cannot live in it for the 150 to 538
m band; they must come from the patch's own stand-in, which should take over where the patch ends (inferred from
the hand-over rule; test for a bald band or a doubled canopy). (b) Trunk boxes stay in `terrain.col` or move to
the patch's collision; the patch's stand-in must carry none. (c) Do not attach the patch as a second child of the
ground stand-in: multi-child stand-ins lose their link or get a draw distance of 400 (section 4.2 point 5).

Confidence: memory and loading high; frame rate in woods probable; town frame rate none.

### R2. Slim the town tile (the likely home of the 91 to 78 fps loss)

What: reduce ground-surface triangles in built-up tiles. In the town spot, walk and kerb are 65,483 of 187,165
triangles (35%) and paved plus lawn 40,779 (22%), against 18% for buildings. Options, cheapest first:

1. Merge adjacent cells of one surface class into larger polygons; a 12.5 m grid for flat paved and lawn ground
   is finer than needed. The generator already has the surface classes.
2. Put kerbs and walk slabs (the high-triangle parts) in a short-range model of their own (draw distance 100 to
   120, that is 180 to 216 m at slider 1.8; stock street furniture is 62 m median); the tile keeps flat walk
   surfaces.
3. A coarser second ground model for the hand-over band.

Cost: moderate (`generate.streetscape`, the tile writer). Risk: seams between merged regions; walk collision must
stay.
Why this rank without profiling: the town view carries 2.4 times the stock triangles with 35% in sidewalks and
kerbs. STATUS records the fall as detail was added (91 to 78 fps); the spike 16 stand-in change did not alter it
and the forest stands cost 4 to 6% in woods, so the streetscape layer is the best candidate (inferred). Test (b)
decides it.

### R3. Textured, richer stand-ins (pop-in, especially from the air)

What: give each stand-in a texture from a small atlas (64 to 128 px, from the same ground textures) instead of
vertex colour alone, and put into it what is missing: bridges, building boxes. Stock stand-in dictionaries are 129
files and 11.7 MB with 32 and 64 px textures; ours have no texture. A 128 px DXT1 texture is about 11 KB, so a
handful of atlases can serve 576 tiles (stock shares by area).
Why from the air: with the camera 50 m or more above the ground the streamer requests only stand-ins, and with
the player in a vehicle high up the renderer stops requesting detailed models (read: `Update`,
`ScanSectorList`); there the stand-ins are the map. A free camera with the player on foot does not reproduce
this (inferred). Test (c).
Cost: low to moderate. Risk: do not add many new long-range entities: the visible stand-in list holds 1,000 and
576 are already resident; separate crown stand-ins (R1) plus extra building boxes as entities could cross it,
which is a crash risk rather than a slowdown. Put building and bridge boxes inside the existing tile stand-ins.

### R4. Reuse freed model ids

What: 11,056 ids are defined by the exterior IDEs our base drops (LA, SF, Las Venturas, country, two leveldes
files); they form 48 ranges, the largest 7,978 to 9,193 (1,216 ids), 9,482 to 10,310 (829), 16,000 to 16,790
(791), 12,800 to 13,563 (764). None of the 290 `MODEL_` ids named in the reverse-engineered source falls in them
(read). Keep clear of 0 to 614 (peds, vehicles, weapons) and every id a kept IDE defines. Splitting tiles and
adding stand-ins needs 1,700 to 3,000 ids; about 170 remain at the top.
Cost: small. Risk: the exe or script may use an id the source does not name (inferred low); mark as inferred
until one model at a reused id is seen in game (test d). The atomic model-info store (14,000) is not affected
because the stripped base leaves room.

### R5. Instance forest cells and bridge parts where the ground is gentle

What: build K shared forest cells (for example 24 variants of 64 m, about 114 trees and 3,400 vertices each) and
place them as ordinary entities with a rotation, as stock does with copses: 385,000 trees would be about 3,400
placements of 24 models, a few MB of unique geometry instead of about 560 MB. The same for bridge piers and
parapets (bridge steel is 2.1% of tile triangles).
Numbers: stock repeats only what is small (62 models placed 100 or more times, all under 530 vertices), and each
placement costs one entry in the 13,000 buildings pool (6,863 used at last count).
Risk: high. A rigid cell does not follow terrain; steep or uneven hills break it; trunk collision moves to
per-model collision. Do it only after R1 and R2 are tested, on ground within a few degrees of flat, and keep
baked stands elsewhere.

### R6. Draw distance by kind

Use the stock rule: furniture 50 to 100 m, trees 150, ground and roads 200 to 299, buildings 110 to 200, and
stand-ins 400 to 1,500 (ground 1,500, roads 800, buildings 600 to 800). With R1 and R2 the heavy layers get the
short distances and the cheap flat layers the long ones. The slider factor (1.0 to 1.8) multiplies all of them,
so choose values for 1.0 and check at 1.8.

### Not recommended

- Stand-ins with many children: dropped or distorted by the loader (section 4.2 point 5).
- Bigger tiles: the stock chunk is 229 m; the problem is content per tile, not tile size.
- Treating streaming memory sitting at the limit as a fault: the game keeps everything until it needs room
  (`MakeSpaceFor`), and spike 24's stress run held its frame rate with memory full. The useful number is the
  working set at a spot (section 5); R1 cuts it by about 4 to 8 times in woods (inferred).
- A stand-in on every prop: stock leaves 80% of placements without one.

## 9. What to test in game first

(a) Log the renderer's visible-entity and visible-LOD counts and the materials drawn during the sweeps; the lists
hold 1,000 each, so this shows the margin before any entity is added.
(b) Town sweep with facades, streetscape, props and name signs each switched off in turn; this assigns the 91 to
78 fps drop.
(c) An aerial check flown in a vehicle, not with a free camera.
(d) One model at a reused id from R4.
(e) One wooded tile split into ground and forest patch with its own crown stand-in: look for a bald band or a
doubled canopy, and time the loading.
(f) One tile with merged flat ground and a separate kerb model: seams and walking collision.

## 10. What was not measured

- No game was run; nothing here was seen in game.
- The multiplier (slider) at placement load time is not shown by the source.
- Loaded-set sizes for stock areas are sums of archive file sizes of the models inside their draw distances;
  the real loaded set also depends on the request rules (section 4.2).
- Frame rates from earlier spikes are quoted, not repeated.
- Whether stock ground stand-in textures paint woods into the colour was not checked.
- Catalogue kind labels are heuristic (many downtown buildings are classed "building part" or "unknown");
  counts by kind are a guide, counts of placements and models are exact.
- Sources: `docs/STATUS.md`, `docs/spikes/16`, `24`, `docs/research/prior-art-and-limits.md`, the PS2 article in
  `local/reference/gta-san-andreas-code-review-howdy/`, gta-reversed (`Renderer.cpp`, `Streaming.cpp`,
  `FileLoader.cpp`, `IplStore.cpp`, `ColStore.cpp`, `Entity.cpp`, `World.h`, `constants.h`, `Pools.cpp`), the
  GTAMods wiki "Item Definition" page, and `plugin/src/main.cpp`.
