# 0017: The user's own models in place of generated buildings

Date: 2026-12-06. Status: proposed. The four choices below marked "approved" were
approved by the owner on 2026-12-06 ("Go ahead, as suggested"; "Gta3 textures for now");
the details marked "to confirm" were chosen while building the first slice and are his
to confirm. Builds on decision 0007 (custom assets, accepted in principle) and the PLAN
candidate "landmark remodels with a 3D program beside the tool".

## Decision

1. **Format: binary glTF (`.glb`) first** (approved). Read by the engine's own small
   reader (`saearth/catalog/gltfread.py`, no new dependency, MIT core, rule 4). Ready-made
   game files (DFF, TXD, COL) are not taken yet. A `.gltf` text file, Draco or other
   compressed meshes and image textures inside the file are refused in plain words.
2. **Collision from the mesh** (approved): the model's own triangles, through the
   engine's COL writer.
3. **Replace a generated building by its feature id first** (approved). Free placement
   of a model anywhere (a landmark that is a point in the map data, a statue) comes later.
4. **Stock textures by name only, for now** (approved). A material names a stock San
   Andreas texture: the material's `stock_texture` custom property when present (with
   `txd`, the dictionary to look in first), else the material's name; an empty
   `stock_texture` is a plain colour. The colour is the `color` (or `tint`) custom
   property, else the glTF base colour; it multiplies the texture in game. The textures
   are read from the user's own gta3.img at build time into the build's own TXD
   (`saecustom.txd`), never shipped (rule 1).

## How it works (first slice, built 2026-12-06)

- Engine function `set_building_model(map_id, building_id, file)` (MCP tool of the same
  name, CLI `edit building-model`). It reads and checks the file, copies it into the
  map's folder as `assets/<sha256>.glb` and appends one override-log entry on the
  `buildings` layer: `{"model": "assets/<sha256>.glb", "height_m": <model top>}`.
  Without `file` both keys go back to the map data. The height goes with the model so
  the far-away stand-in box matches it.
- The build (`saearth/build/glue/customglue.py`, `saearth/generate/custom_models.py`):
  the building is drawn by the model instead of the generator (no generated detail or
  collision; the far stand-in box stays), on the ground the build already has: the
  floor follows the rule below. A model never moves terrain, roads or paths (spike 101,
  run 5: level pads were tried and withdrawn). A model that leaves its outline by over
  1 m or reaches into a carriageway keeps the generated building. The model is shaded
  as the generated buildings are (prelit colours from each face's facing to the sun,
  night colours at the same share as the garage pads), written as one DFF, its collision, `custom.ide` / `custom.col` / `custom.ipl`,
  ids from the free pool after the tiles'. A user model wins over a stock stand-in. A
  model that cannot be used (missing file, unreadable, over 20,000 triangles, its middle
  over 25 m from the building's, reaching over 250 m) leaves the building generated and
  the reason is in the build log; it is also listed among "buildings drawn as a stock
  model" findings when it is used.

## Floor on a slope (owner ruling 2026-12-12: no sinking, the tool does not guess)

The owner rejected models sunk into a slope: tall blank foundations and ground floors
below the street look bad, and the build cannot know how a user's model is meant to meet
the ground. So the build does not guess; the modeller anchors the floor and can see the
ground (section "Seeing the ground"). The rule:

- No ground is moved, ever. Terrain, roads and paths stay as the build made them.
- The model's z = 0 is set on the ground at its first own door mark, read 0.5 m outside
  the door's wall and kept within the lowest and highest ground under the outline.
- Without an own door mark z = 0 is set on the highest ground along the building's
  outline edge (sampled about every metre).
- A door from the street-side fallback or a mapped entrance gives a door walk and steps,
  but does not move the floor.
- Geometry below z = 0 (the model's own lower storeys) is taken as made. Every upright
  wall triangle whose level bottom edge is free (no wall triangle below it shares the
  edge) and lies at or below z = 0 is continued downward in its own material, colours
  and texture scale, to 0.5 m under the lowest ground along that edge, at most 8 m
  (`WALKOUT_MAX_M`). So walls ending at z = 0 and walls of lower storeys ending at, say,
  z = -3 are both continued where the ground is lower; where it is higher nothing is
  added. A wall made of stacked triangles is continued from its bottom edge only.
- The plain foundation skirt starts 8 m below the lowest part of the model
  (floor + lowest z - 8 m), under the continued walls.
- The build log names every model that stands more than 1.5 m into the ground at its
  outline, or whose walls were continued by more than 1.5 m ("not made for this
  ground"): those were not made for this ground.
- The fit limits are unchanged (outline slack 1 m, no reach into a carriageway).

## Doors (owner ruling 2026-12-12: models need door stairs and walks)

A model gets doors like a generated building, so people can walk to it and up to it.

- The modeller marks a door with an empty (a node without a mesh) whose name starts
  with `door`, in any case (`Door.main`, `door_back`). Other empties are ignored. Its
  position is the door's place; the build sets it on the nearest wall of the model at
  floor height, at least 1 m from the wall's ends.
- Only the model's own first door mark sets the floor (see "Floor on a slope").
- Without any mark the generated building's own rule is used for the door: a mapped
  entrance, else the street side of the building. The door is set on the nearest wall of
  the model facing that way; it gives a walk and steps but does not move the floor.
- Each door goes to the existing streetscape stage as a door of the building, with the
  floor as its height, so the door walk and the steps come from that stage as for a
  generated building. Nothing new is drawn by the model path itself.
- A model that brings its own lower storeys still gets its doors, where the floor cuts
  its walls.

## Seeing the ground

Engine function `export_ground_model(map_id, west, south, east, north, file)` (MCP tool
of the same name, CLI `edit ground-model`) writes the ground of a built map inside a box
as a binary glTF for a 3D program: terrain, roads, pavements, walks and stairs, one mesh
per surface kind, in the map's metres (x east, y north from the map centre, as
`get_map_shapes` gives them). It is made from the build's own collision (`terrain*.col`
and its placements), so it is what the game collides with, and its heights are the
game's own (the map's heights less the build's datum). The box is at most 1,000 m a
side; the map must be built; nothing in the map is changed. The modeller loads it beside
the model, puts a door mark where the floor should meet the ground, and sets
`set_building_model` from there.

## Checking a model before the build

Engine function `check_building_model(map_id, building_id, file)` (MCP tool of the same
name) tests a .glb against a built map without a new build. The build writes a side file,
`modelsites.json`, into the map's build folder: every building's outline and middle, and
the carriageways (start, end, half width). The check reads it with the build's collision
(`terrain*.col`), places the model as the build does, runs the build's own fit test
(inside the outline within 1 m, out of every road) and seats it with the build's own
`seat_model`, so the two agree by construction; the build reads its height grid, the
check the built collision triangles. It returns fits and problem, floor and where it
comes from, the ground's low and high along the outline, how far the ground stands over
the floor (`into_ground_m`), how far the build must continue walls (`walls_continued_m`),
the doors with their facing, the triangle count and advice in plain words. Nothing is
changed. The workflow is: build once, export the ground, model, check, set, build.

After a build, `list_building_models(map_id)` lists every building with a model in the
override log and what the last build did with it: drawn (with floor, ground and door
figures), generated building kept (with the problem in plain words), or not built yet for a
model set after that build. It reads `custommodels.json`, which the build writes beside
`modelsites.json` into the map's build folder (one row per model edit), and changes nothing.

A modder never needs the engine's source: everything a model must meet is in the tool
descriptions, `export_ground_model` and `check_building_model` (owner ruling
2026-12-12). A modder's own agent has the released tool and its MCP server only, so
every rule that decides whether a model is kept, how it is seated and how its doors are
read must be answerable from those two tools.

## To confirm (owner)

- **Position and floor contract**: the model is made in the map's metres (x east, y
  north from the map centre, as `get_map_shapes` gives them) with its floor at z = 0;
  the file's x and y say where it stands, the build sets the floor on the existing
  ground as in the section "Floor on a slope" (z = 0 is the floor; a model's own lower
  storeys go below it). Alternative: models made around their own origin and placed
  at the building's middle.
- **Where files live**: `maps/<id>/assets/`, named by content hash so builds stay the
  same for the same file (rule 8). Sharing a map would carry this folder (0007).
- **Tool name** `set_building_model` and the CLI `edit building-model`.
- **Limits**: 20,000 triangles per model (the generated buildings use a few hundred),
  draw distance 299 m as the stand-ins.

## Not yet

- Free placement (a model not tied to a building), models over several buildings.
- The user's own textures (images), ready-made DFF/TXD/COL.
- The app: no view or button for this yet (rule 5 holds: the engine's writers make the
  game files).
- A model's own LOD; the far view uses the generated stand-in box at the model's height.
- Findings: a user model is listed in the group "Buildings drawn as a stock model",
  whose text speaks of stock stand-ins and marks 1,000 m2 and more as important; a
  deliberate replacement wants its own wording.
- `set_building_model` without a file also gives back `height_m`, so a height set
  separately with `edit_building` is cleared with it.
- No board (shop front or name board) is drawn on a building shown by a user model.
- Sharing a map (not built) must carry the map's `assets/` folder with the edits.
