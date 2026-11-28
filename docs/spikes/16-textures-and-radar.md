# Spike 16: ground and road textures, distant stand-ins, radar and pause map

Date: 2026-11-25 (night, unattended). Result: the map is textured from the user's own
install, roads carry US markings composed at build time, car parks are paved, the HUD
radar and the pause map show our own map, and the cause of the see-through hills was
found (stand-ins thrown out of a full streaming memory) and fixed in the plugin. Seen
in game in unattended runs; what was only inferred is marked as such.

The owner's words that started it: "the roads are just gray lines, and the grass is
all one solid green color ... makes landmarks and areas somewhat hard to distinguish
... Our LOD assets work, but this is what is causing some of the distant flickering
and see-through mountains." Also: car parks drawn as grass, and the radar and pause
map still stock San Andreas.

## What was run

All runs build the Lock Haven map with the full layer set and the new `looks` shot
group (`tools/spikes/looks.py`):

    bash tools/spikes/shoot.sh realterrain <label> --lod-col \
        --lod-tiles "$(cat local/spikes/lod-tiles.txt)" --ring-km 20 --far-clip 22000 \
        --roads --water --buildings --props --surfaces --tree-lods --zones --parked \
        --airfield --shots looks [new options]
    python tools/dev.py py tools/spikes/skyholes.py local/work-copy/saearth-shots

| Label | New options | Plugin | What it is |
|---|---|---|---|
| `tex-before` | none | sweep (game fps counter) | the map as it was |
| `tex1` | `--textures` | sweep, wall-clock fps | first textured build |
| `tex2` | `--textures --radar --lod-stride 2 --skirts 6 --lod-sink 0.5` | same | greener woods, radar, car parks, detailed stand-ins |
| `tex3` | as tex2, `--round-crowns`, wood tint | streaming fix | the build left installed |
| `base2` | none (vertex colour, stock radar) | streaming fix switched off (`saearth-stock-streaming`) | before numbers with the wall-clock meter |
| `best` | the new defaults: textures, radar, round crowns, `--lod-stride 2 --skirts 6 --lod-sink 0.5`; the shot list also starts a second new game before the second sweep and takes the pause map twice (the second with every map area marked explored) and views of the helipad, the apron and the largest commercial area | all of the above, stand-ins asked for again on every new game | left installed in the work copy for the owner |

Pictures are in `local/shots/<label>/`.

The `looks` group: town street and aerial (in front of the town hall), the longest
main road, motorway and residential street (ground and aerial), the largest car park,
the longest runway, the deepest woods, open field, the river bank, an overview, the
HUD radar in town and on the motorway (`hud 1` + `hold`), the pause map (new
`pausemap` command), and three fast camera sweeps (new `sweep` command): west to east
40 m over the highest ground on the line, south to north following the ground 40 m up,
and a low one 8 m over the ground; 24 s each (about 215, 215 and 125 m/s), a
picture every 600 ms of game time, each logged with how many tiles and stand-ins are
loaded and fading in, and the streaming memory.

## 1. Ground textures

### How

- **Textures from the install, names only in the repo.** `data/textures/stock-looks.txt`
  lists for each look (grass_field, grass_lawn, grass_park, scrub, wood_edge, wood,
  rock, bank, river_bed, paved, concrete, road bases) a stock texture name, the stock
  TXD it is read from and its repeat in metres. `saearth.catalog.looks.gather_textures`
  reads them from the user's `models/gta3.img` at build time; `saearth.catalog.txdread`
  (new) parses texture natives and keeps the stored mip data, so the textures are
  copied into the map's TXD byte for byte (no re-compression); the TXD writer accepts
  these stored textures (`EncodedTexture`). One map TXD, `saeground.txd` (2.2 MB, 30
  textures), is written loose beside the tile models; ModLoader loads it like the
  models. The tiles' IDE lines name it instead of the stock `lodlawnland`.
- **Look per cell.** `saearth.generate.groundlook`: every 12.5 m terrain cell gets a
  look from its surface class (`GROUND_LOOK`). Cells under a road (`UNDER_ROAD`, 16 %
  of the core) take the class they would have without the road, so verges are grass.
- **Mesh split by look, vertex colour kept as tint and shading.** Each tile's ground is
  one geometry with one material per look; vertices are duplicated where looks meet.
  A vertex is coloured `128 * node colour / texture mean * hillshade`, where the node
  colour is the mean of the (up to four) cells around the node. Inside an area the
  texture shows at its own colour, across a boundary the colour ramps over one cell
  while the texture detail switches: no splatting needed, nothing alpha-blended. The
  collision mesh is unchanged (same triangle order, same surface ids).
- **Tint.** A look may set `tint=r,g,b`, the colour it should read as; the vertex
  colours then shift the stock texture towards it. Used for the forest floor
  (`forestfloor256`, brown in the stock game) to read as Pennsylvania woods.
- **UVs in world metres** per look, the repeat snapped so a whole number fits a 250 m
  tile: repeats line up across tile seams and UVs stay small.
- **Brightness.** The game doubles prelit colours on our materials (spike 03); with a
  texture the same holds: vertex colour 128 shows the texture at its stored brightness
  (seen: roads and grass at the stock textures' own tones in `tex1`).
- **Paved.** Car parks are draped polygons (`saearth.generate.paved`, new): each lot is
  triangulated, clipped at the terrain triangles like the roads and laid 3 cm above
  the ground (under the roads' 5 cm), so lots have their mapped edges instead of 12.5
  m steps (241 lots, 36531 triangles). Drawn only; the ground under them already has
  the PAVEMENT surface. In commercial and industrial land the cells around buildings
  are paved too (`ground_layers(..., yards=True)`, a new surface rule, so no grass is
  scattered there). The airfield's runway, taxiways and aprons get `ws_airpt_concrete`.
- **Choices, by eye and by numbers.** Contact sheets of candidate textures (decoded
  from the install, kept in the scratch folder only), the repeat sizes the stock
  countryside models use (median metres per UV unit, measured from the stock models:
  grass 6.8 m, forest floor 7.8 m, rock 21.7 m) and two checks per texture: low-frequency
  variation (a texture with big blotches shows its repeat from the air) and the seam
  between opposite edges. `forestfloorgrass` was tried for woods and dropped: its left
  and right edges differ by 16 grey levels and it drew as stripes across every wooded
  hill (`tex2`, `motorway_air`). `grassdeep256` was dropped for blotches.

Stock textures used, by name (all read from the user's `gta3.img`):

| Look | Texture (TXD) | Repeat |
|---|---|---|
| grass_field | grasstype4 (des_se3) | 8.33 m |
| grass_lawn | grasstype10 (cs_town) | 6.25 m |
| grass_park | sw_copgrass01 (cunte_cop) | 6.25 m |
| scrub, wood_edge | grassgrnbrn256 (ce_ground04) | 8.33 / 10.4 m |
| wood | forestfloor256 (cs_forest), tinted 78,92,52 | 8.33 m |
| rock | cs_rockdetail2 (ce_ground01) | 20.8 m |
| bank | grasstype3 (cuntwland) | 8.33 m |
| river_bed | sw_stones (ce_ground01) | 8.33 m |
| paved (car parks, yards) | ws_carpark2 (cs_town) | 10.4 m |
| concrete (airfield) | ws_airpt_concrete (airportgnd_sfse) | 15.6 m |
| road sides, deck sides | concretenewb256128 (gazsfn1) | |

### Seen in game

- Grass, woods, rock and river banks read as different ground from the street and
  from the air (`tex3/field_ground`, `woods_air`, `motorway_air`, `town_ground`).
  Boundaries between looks are soft in colour; the 12.5 m cell steps show where rock
  meets grass on steep slopes.
- Car parks are dark asphalt with clean edges and the parked cars stand on them
  (`tex3/carpark_air`, `carpark_side`).
- Town lawns are a fresher green than fields.
- The helipad and the apron are concrete with the helicopter and the Dodo standing on
  them (`best/helipad_air`, `apron_air`). At the largest commercial area the car park
  is paved; beside some of its buildings grass remains, where the land is not mapped
  as commercial or the cell's centre falls outside the one-cell ring
  (`best/commercial_air`). The yards rule was not checked anywhere else.
- No crash, no missing texture (no white or black surfaces) in any of the runs.
- Texture repetition is visible from the air on fields as a faint regular pattern; not
  seen from the ground.

## 2. Road textures

### How

Stock road textures are made for the stock roads: most carry one lane with a line on
one texture edge at a fixed place (`sf_road5`: yellow at one edge, white near the
other; `Tar_1line256HV`: yellow on the edge). Our roads come in any width and lane
count. So the build composes its own road textures at build time
(`saearth.generate.roadlook`, new) from a plain stock tarmac and paints the markings
on, in memory, into the map TXD only:

- The road mesh already runs u from 0 (left edge) to 1 (right edge) and v along the
  road in road widths, so a texture composed for one road width by one road width
  puts each line where it belongs for any width; the grain is tiled a whole number of
  times so it wraps along the road.
- `road_look(edge)`: class group and lane layout, for example `main_b1f1` (one lane
  each way), `motorway_b0f2` (one-way, two lanes). 16 looks in Lock Haven, each
  composed for the median width of its roads.
- `MARKINGS` is the one regional table (US now): double yellow centre line, white edge
  lines, yellow left edge on one-way carriageways, dashed white lane lines (30 % of a
  repeat). Residential, service and track roads are unmarked. Right-hand traffic is
  assumed in the lane order; left-hand regions need their own entry.
- Junction fills get the same tarmac without markings (`<group>_plain`); no junction
  or stop-line markings.
- Tracks: `sw_farmroad01` (two wheel ruts and a grass strip), turned so the ruts run
  along the road; gravel `ws_patchygravel`.
- Retaining faces under roads and bridge deck sides: `concretenewb256128`.
- The road mesh carries a look per triangle (`RoadTileMesh.looks`, `RoadMeshes.
  look_names`); the vertex colours, which the collision stage reads to tell paved from
  unpaved, are unchanged.

| Group | Base tarmac (TXD) |
|---|---|
| motorway, trunk | ws_asphalt2 (crackdrive_sfse) |
| primary, secondary, tertiary | tarmacplain_bank (lomall) |
| residential, unclassified | ap_tarmac (gnhotel1) |
| service | ws_carparknew2 (sw_block04) |

### Seen in game

- Main roads with a double yellow centre line and white edges, the motorway with a
  yellow left edge, dashed lane line and white right edge (`tex3/mainroad_ground`,
  `motorway_ground`, `motorway_air`). Residential streets are older cracked tarmac
  without lines (`residential_ground`). Lines follow curves.
- Bridge decks carry the same markings; deck sides are concrete (not looked at
  closely).
- `ws_asphalt` (first choice for main roads) was too light and `ws_carparknew1` (first
  choice for service roads) has parking bay lines; both replaced after `tex1`.

## 3. Distant stand-ins and the hand-over

### What causes the see-through hills

The plugin now logs, at every sweep picture, how many of the map's tiles and
stand-ins are loaded and how many are fading in (model alpha below 255), and the
streaming memory.

- `tex-before` (as the owner had it): the streaming memory is the stock 50 MB. In a
  six-minute run it reached 37 MB; all 575 stand-ins stayed loaded.
- `tex2` (textured, detailed stand-ins): memory full at 50.0/50.0 MB within the first
  sweep. The streamer then threw stand-ins out: **575 loaded fell to 467 (17 of them
  fading in) at the same time.** A stand-in that is needed again is streamed back and
  fades in from transparent (the game fades every newly loaded model in): that is a
  hill drawn see-through for a moment.
- The owner's sessions ran with the untextured map, which fills memory more slowly,
  but a play session is much longer than a test run and also loads cars and peds; the
  same eviction is the inferred cause there. Not seen directly in the owner's build.

Read from the reverse-engineered renderer (gta-reversed `CRenderer`, read only, for
understanding): a tile whose model is fading in does not count as "rendered" for its
stand-in, so the stand-in keeps drawing under it; that path does not explain
see-through hills. A stand-in that is itself fading in has nothing under it.

**Fix (plugin, always on):** at game init the streaming memory is raised from 50 to
256 MB (as limit adjusters do), and a few frames later every long-range model (draw
distance above 300, file present in an archive) is requested as GAME_REQUIRED, so the
streamer loads it once and never removes it. This is on in every launch; a file
`saearth-stock-streaming` next to the exe switches it off. In `tex3`: 603 long-range models
requested and kept, **575 stand-ins loaded throughout, 1 fading** (the one that is
always reported), memory 73.6/256 MB at the end. A file `saearth-stock-streaming`
next to the exe switches this off for comparisons.

A second new game (the `newgame` test command, as the menu starts one) does not go
through game init and clears the flags: in one `best` run after it, 270 of the 603
models had lost GAME_REQUIRED and only 483 to 570 stand-ins were loaded. The plugin
now checks every 300 frames and asks again for any long-range model without the flag;
in the final `best` run it re-requested those 270 right after the second new game and
all 575 stand-ins stayed loaded through the next two sweeps.

A first version loaded the models at game init with `LoadAllRequestedModels`; the
game hung. A second requested one stock long-range model whose file the slim base
leaves out, and the first scene load waited for it forever. Models (and their TXDs)
without a file are now skipped.

### Cracks and flicker

Made default after the runs below (`--lod-stride 10 --skirts 0 --lod-sink 0` gives the
earlier stand-ins). The three were only measured together; how much each one
contributes was not isolated.

- **Stand-ins at 25 m instead of 125 m** (`--lod-stride 2`): the stand-in follows the
  ground much more closely (rivers and valleys are carved in the stand-in too, so the
  slab over the river from spike 09 goes), largest stand-in 2681 vertices.
- **Skirts** (`--skirts 6`): 6 m strips under every tile and stand-in edge, facing
  out, so a gap between a tile and a neighbouring stand-in shows ground, not sky.
- **Stand-ins sunk 0.5 m** (`--lod-sink 0.5`): where tile and stand-in both draw (the
  fade band at the tile's draw distance, 299 m times the menu's draw-distance factor,
  1.8 on this machine: 538 m), the tile wins the depth test instead of the two fighting.
  Inferred from the renderer's rules; flicker is a movement effect that single
  pictures do not show.
- **Sky showing through the ground in the sweep pictures** (`skyholes.py`: sky-coloured
  pixels in the lower 55 % of each picture, where there should only be ground), same
  three sweeps, same camera paths:

  | Sweep | `base2` (stand-ins at 125 m, no skirts) | `tex3` (25 m, skirts, sunk 0.5 m) |
  |---|---|---|
  | south-north, 40 m over the ground | 20 of 43 pictures with holes, worst 0.81 % | 0 of 43 |
  | low, 8 m over the ground | 8 of 42, worst 1.67 % | 1 of 43, worst 0.05 % |
  | west-east, fixed height | 9 of 43, worst 13.5 % (the start frame, past the map edge) | 1 of 43 (the same start frame) |

  The holes are bright wedges of sky between a nearby tile and the coarse stand-in
  next to it, along the top of the stand-in's edge (`local/shots/compare-16/
  sky_cracks_*.jpg`). With the detailed stand-ins and the skirts they are gone in these
  runs. `tex2` (same stand-in options, before the streaming fix) measured the same as
  `tex3`. The thin cyan lines that remain in some views are the river reflecting the
  sky.
- **Stand-in colours** are the box-filtered texture colours (with tint) of the cells
  they cover times the same hillshade, so the far hills have the textured ground's
  colours; the ring's field and rock colours come from the same textures.
- **Round crowns** (`--round-crowns`, default): broadleaf blobs of two pentagonal rings
  (12 vertices, 20 triangles) instead of pointed double pyramids (`tex3/woods_air`).

## 4. Radar and pause map

- `saearth.generate.radar` (new) draws a north-up picture of the core from the layers
  (ground classes as drawn, water, car parks and airfield paving, roads by class with
  a casing, buildings) in a plain map style and cuts it into the game's 144 tiles
  (`radar00` .. `radar143`, row-major from the north-west, 128 px each, 500 m per tile;
  the order confirmed by assembling the user's stock tiles into a mosaic). Preview:
  `radar-preview.png` in the map folder (`saearth.writers.png`, new).
- Route: each tile is written as a loose `radarNN.txd` in the map folder. ModLoader
  takes a loose file in a mod folder in place of the archive entry of the same name,
  the same route the tile models and `saeground.txd` already use; the slim base
  archive keeps the stock radar tiles untouched. No change to the user's install.
- Seen in game (`tex3/radar_downtown`, `radar_highway`): the HUD radar shows our town
  streets and the motorway. The pause map (`tex3/pause_map`, the new `pausemap`
  command opens the menu on the map page and takes a picture) shows our tiles: the
  river, the woods, the motorway in orange (`tex3/pause_map`). Large parts of the map
  are drawn dimmed, as if under water, with 90 and with 400 menu frames; the motorway
  line continues faintly into the dimmed part, so the tiles are there and something is
  drawn over them. Not explained. A test that marks every map area explored first
  (`pausemap <name> reveal`, writing the game's 10 x 10 explored-territory flags) was
  built but did not run: in the last two runs the menu did not open at all within
  20 s, although it opened in the two runs before (cause not found; the game may need
  its window in front, and another program was active on the desktop at the time).

## Numbers

| | before (`base2`) | after (`tex3`; final `best` run: 133.8, 119.2, 119.6 fps) |
|---|---|---|
| fps, sweep west-east | 130.4 | 133.5 |
| fps, sweep south-north | 117.0 | 119.1 |
| fps, sweep low | 119.5 | 119.9 |
| texture dictionary store | 3609 / 5000 | 3610 / 5000 (one map TXD) |
| streaming memory at the end of the run | 48.4 / 50 MB (stand-ins still all loaded) | 73.6 / 256 MB |
| stand-ins loaded during the sweeps | 575 | 575 (`tex2`, textured with stock streaming: down to 467) |
| building / dummy / colmodel pools at start | 6863 / 1622 / 3780 | unchanged |
| largest tile model | 5452 vertices, 5600 faces | 6783 vertices, 6640 faces |
| largest stand-in | 2151 vertices | 2681 vertices, 4280 faces |
| map TXD | none (stock `lodlawnland`) | 2.2 MB, 30 textures |

Frame rate is counted over wall-clock time during each 25 s sweep, picture saving
included (`sweep ... done` lines); the game's own fps counter jumps between 60 and
infinity on a fixed camera and is not used.

## What still looks wrong

- No procedural trees in woods (spike 09), so wooded hills near the camera are open
  forest floor with scattered trees; from a distance the crowns make them read as
  woods.
- 12.5 m steps where looks meet on steep ground (rock against grass).
- Faint texture repetition on fields from the air.
- Buildings are still untextured boxes (next item on the list).
- Pause map: much of it is dimmed (above); the map opens zoomed in on the player; the
  unattended `pausemap` command does not always get the menu open.
- The beige "mist" in aerial pictures is the stock game's weather effects at that
  height; it was there before.
- Flicker at the hand-over distance is only inferred to be fixed.

## Follow-up 2026-11-25: the dimmed pause map is explained

Run: `run_unattended.py` with `pausemap pause_map` and `pausemap pause_map_revealed
reveal` on the installed build (pictures in `local/shots/pausemap1/`). Both menus
opened; the runner now keeps the game window in front, which is the likely reason the
earlier runs failed to open it.

Seen in game: without `reveal`, only the map area the player has been in is drawn
clear and the rest is dimmed blue. With `reveal` (every one of the game's 10 x 10
explored-territory flags set first) the whole map is drawn clear: streets by class,
buildings, the river, the railway, with the zone name. So the dimming is the stock
game's own fog over areas not yet visited, in cells of 600 m, not a fault in our
tiles. It lifts as the player explores.

Decided by the owner (2026-11-25): a generated map starts fogged, as the stock game
does. Revealing it can be an option later (the script or the plugin can set the flags
at new game).
Still open: the map opens zoomed in on the player; the player arrow was not visible
in these two pictures (it was in `tex3/pause_map`), not looked into.
