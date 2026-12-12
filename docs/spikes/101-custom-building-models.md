# Spike 101: the user's own building models in game (decision 0017)

Date: 2026-12-06. Test place: Lock Haven (docs/test-places.md). Engine: the working
tree on top of f243bc9 (uncommitted), generator 34.

The models and the map-specific measurements of this spike are one map's own work. They
are kept untracked under `local/` (`local/campus/`, `local/spikes/campus/`), not in the
repo. This note keeps the feature and what was tested.

## What was made

A group of 32 institutional buildings on the Lock Haven map, modelled in Blender through
its MCP bridge by the assistant (untracked: a real place, shown with the owner's own
textures). Each building is extruded from the map's own outline (OSM, joined to the
map's Overture ids), in the map's metres, with storeys from public sources and photos
where known (else read off an illustrated site map), walls and roofs from stock textures
by name, a few hundred triangles each. Exported as binary glTF, one file per building,
and put in with the new engine function `set_building_model` (CLI
`edit building-model`) into a private library copy (`local/spikes/campus/library`).

## Run 1: three buildings

A three-storey library with a glass ground floor under brick upper floors, a conference
center with red metal roofs and a white cupola, and a seven-storey hall on a slope. Full
build (exit 0): "custom models: 3 on level pads (80 ground nodes, cut up to 4.83 m, fill
up to 4.70 m)"; "3 written ...; 10 stock textures" (every texture the models name was
found in the owner's gta3.img). Installed in my own smoke copy
(`local/spikes/smoke/work-copy`), run muted with `run_unattended.py --shots`
(`local/spikes/campus/campus1.shots.txt`, pictures in `local/shots/campus1/`).

Seen in game: "game state 9", shots done, no fault in the runtime log. The three models
stand at their buildings on level pads, textures and UVs right (window rows the right
way up, the glass ground floor under the brick upper floors), material colours right
(the red metal roofs and white cupola), the seven-storey hall with a foundation skirt
where the hill falls away. From far off (1,500 m view) the stand-in boxes stand at the
models' heights.

Found: walls missing from outside on two of the models and on one side of the library.
Cause: the Blender helper ran a normal recalculation on loose faces (not a closed shell),
which turned some faces inward; Blender showed them because the materials were
double-sided, the game hides back faces. Fixed both ways: the engine now draws the faces
of a glTF `doubleSided` material both ways (any 3D program's default), and the Blender
helper keeps its faces as built and exports single-sided materials.

## Run 2: all 32 buildings

All 32 buildings that are buildings in the map data (a landmark that is a point in the
map data, not a building, is left out: free placement is for later), 3,150 triangles
together. Full build (exit 0): "custom models: 32 on level pads (914 ground nodes, cut up
to 9.23 m, fill up to 10.53 m)", 32 written. Run muted with
`local/spikes/campus/campus2.shots.txt` (pictures in `local/shots/campus2/`): "game
state 9", shots done, no fault.

Seen in game: every wall drawn from outside (the winding fix holds); the conference
center whole with its tower and cupola; the library's west end with the glass ground
floor under the brick blocks; the seven-storey hall beside the hill; a residence block
with a brick ground floor and siding above; another with walkway slabs; the whole group
from 200 m up with the stand-in boxes at the models' heights.

Found:

- A name board floating in the air by one of the residence blocks. The name boards (and
  shop boards) are hung on the generated building's outline and height; on a building
  drawn by the user's model that is not where its wall is. Rule now: a building drawn by
  the user's own model carries no generated board (as a stock exterior carries its own
  sign). Run 3 checks it.
- The railings of the walkway block are solid 1 m panels in a plain colour; with the
  prelight they read as part of the grey walkway band, not as railings. A modelling
  matter (thin posts and a rail, or a stock railing texture), not an import one.
- The level pads on the steepest sites cut and fill up to about 10 m (four buildings
  stand on a slope). Within the stand-in rules (docs/spikes/54), but the real buildings
  step down the hill; a model with its own lower storeys and a pad at its downhill floor
  would be truer. Left as is for now.

## Run 3

The board rule in (`board_roofed` in the pipeline: shop and name boards are planned on
the buildings not drawn by a user model). Build exit 0; no board in `signs.json` names
the institution any more; run muted with the same shots (`local/shots/campus3/`): "game
state 9", shots done, no fault, and the sky over the residence block is clear.

## Run 4: the steep sites

No rebuild; the run 3 build with `local/spikes/campus/campus4.shots.txt` (the four
buildings on the steepest sites, each from its downhill side; pictures in
`local/shots/campus4/`): "game state 9", shots done, no fault. Each stands on its pad
with a concrete foundation skirt of about 2 to 5 m on the downhill side; paths and the
stairs up to one of them meet the pads; nothing floats or is buried. It reads as a
building on a plinth, not as the real ones that step down the hill (see run 2).

## What was only checked on files, and what is open

- Checked in game: placement, floors and pads, textures and colors, faces from
  outside, far stand-in boxes, no boards on model buildings, no crash on load.
- Not checked in game: walking into the models (collision is the model's own triangles,
  written and loaded, not walked), night colors, a map with a model file missing or
  broken (unit-tested in `engine/tests/test_custom_models.py`: the building keeps its
  generated look and the reason is returned for the build log).
- Open, the owner's to confirm (decision 0017): the position and floor contract, the
  `assets/` folder, the tool name, the limits. Then: free placement (a landmark that is
  a point in the map data, not a building), the user's own textures, a model that steps
  down a slope.

## Run 5: level pads withdrawn (owner ruling, 2026-12-12)

Level pads under user models (`standin_pad.level_pads` via `customglue.pads`) moved
terrain nodes after the roads were graded, so roads and paths beside a model no longer
met the ground; the findings did not show it. Ruling: the generated ground, roads and
paths are the authority; a model never changes them. `customglue.ground` replaces
`pads`: no node is moved; the floor is the highest terrain height under the building's
outline (the generated building's rule); the foundation skirt covers any gap; a model
that leaves its outline by over 1 m, or reaches 0.1 m into a carriageway, keeps the
generated building (reason in the build log). Map-specific measurements:
`local/spikes/campus/`.

## Run 6: the fit rules in game (2026-12-12)

The five models the fit rules refused in run 5 (three reaching 0.6 to 0.8 m into a
carriageway, two standing 1.8 m and 4.4 m outside their outlines) were trimmed in Blender
and applied again as new edits. Full build (exit 0): "custom models: 32 on the existing
ground, no ground moved (... largest drop below the floor 15.95 m, skirted)", 32 written.

Checked on the files: the ground collision (`terrain.col`) of this build against a build
of the same map with an empty edit log on the same engine. Outside the outlines of the 32
buildings the only triangles that differ are 65 stair ramps (surface 161) in the no-edit
build, all starting at a wall of a replaced building: the door stairs a generated building
gets and a model does not. No other ground, road or path triangle differs.

Installed in the smoke copy and run muted (`local/spikes/campus/campus5.shots.txt`,
pictures in `local/shots/campus5/`): "game state 9", shots done, no fault. Seen in game:
all 32 models stand; roads, pavements and paths run past them on the generated ground;
the trimmed models are whole.

Found: on a slope the floor at the highest ground leaves a tall blank foundation wall on
the downhill side (about 12 m under a three-storey model on the steepest site). No ground
is moved, but it does not read as a building. Open, the owner's to decide: how a model
meets a slope (its own lower storeys below the floor, a floor height the edit can set, or
another rule). Also open: a model has no door stairs or door walk, and a fit check before
the build (the refusal is only known from the build log).

## Run 7: slopes and doors (2026-12-12)

Owner rulings after run 6: the tall blank foundations look bad, and models need door
stairs and walks. Rules now (decision 0017): a model with nothing below its floor stands
at most 3 m into the hill (floor at the ground at its door), its own walls are continued
down to the ground (at most 8 m, plain skirt only below), and its doors (door marks in
the file, else the generated building's door rule) go to the door walks and steps.

Build A, slope rule without doors (exit 0): "32 stand into a slope, at most 3.00 m; own
walls continued below the floor on 32, at most 8.00 m; plain foundation below that at most
4.95 m". Run muted in the smoke copy (`local/spikes/campus/campus6.shots.txt`, pictures
in `local/shots/campus6/`): "game state 9", shots done, no fault. Seen in game: on the
steepest site the 12 m blank wall is the model's own brick and window rows with 2 to 3 m
of concrete at the bottom; from uphill the model stands in the hillside, its lowest
window row partly under the grass.

Build B, with doors (exit 0): the same figures and "30 doors for walks and steps".
Checked on the files against the no-edit build: outside the 32 outlines only stair ramps
differ (the generated buildings' door stairs on one side, the models' on the other).
Run muted (`campus7.shots.txt`, `local/shots/campus7/`): "game state 9", shots done, no
fault. Seen in game: walks run from model walls to the pavement; a model whose floor
stays high over the street gets the switchback stair of a high door.

Found: none of the test models carries a door mark, so every door came from the street
side rule and stands at a wall with window rows and no drawn door; a high stair then
ends at a blank piece of wall. The models need door marks and a drawn door there (a
modelling matter). Where the door is on the low side, the uphill ground-floor windows
are partly buried (up to 3 m). Not walked in game: the stairs' collision.

Build C, the models with door marks and drawn doors (40 marks on the 32 models, exit 0):
"40 doors for walks and steps". Found on the way: a model exported two-sided gave doors
facing into the building (the reversed copies of its faces were taken as walls); fixed
in `custom_models._floor_edges` (the face as made first says which way a wall faces),
with a test. Run muted (`campus8.shots.txt`, `local/shots/campus8/`): "game state 9",
shots done, no fault. Seen in game: drawn doors with a walk to the pavement, handrails
and, at a high door, the switchback stair ending at the door; every wall drawn with the
models exported one-sided. Against the no-edit build, outside the outlines: stair ramps,
and 4 other ground triangles on each side up to 18 m out, not looked into (the walks'
ends are the likely cause). Still to judge by the owner: a model whose door is on its
low side stands up to 3 m into the hill, which hides most of a ground floor on the
uphill side.

## Run 8: models made for the built ground (2026-12-12)

Owner rulings after run 7: no sunk ground floors; the fault was upstream (the models had
been made on a ground invented in the 3D program, not the built one); and a modder must
never need the engine's source. Changes (decision 0017): the build no longer sinks a
model or guesses its floor (the floor is the ground at the model's first door mark, else
the highest ground along the outline); walls are continued from any free bottom edge,
lower storeys included; and three tool functions carry what a modeller needs:
`export_ground_model`, `check_building_model`, `list_building_models`.

The 32 test models were made again in Blender on the ground from `export_ground_model`
(from the no-edit build), each with its main door where built ground reaches a wall on
the high side and its lower storeys modelled down the slope, and corrected where the
reference pictures disagreed with them. Full build (exit 0): "custom models: 32 on the
existing ground, no ground moved (own walls continued down on 22, at most 1.70 m; plain
foundation below that at most 0.00 m; 37 doors for walks and steps)", and one model
named as not made for this ground (1.5 m into the ground): the one building that lay
outside the exported ground box, so it had been modelled blind.

The new tools on this build: `list_building_models` returns 32 drawn with their figures;
`check_building_model` gives the same figures as the build for the two models tried
(0.0 / 0.0 m, and 1.54 / 0.59 m with the advice to move the door mark), and for an old
model without door marks reports 7.5 m of wall to continue. Found: the build's ground
file also holds the generated buildings' collision (surface 0); the export now writes
it apart as `buildings_generated` and the check leaves it out of the ground.

Run muted in the smoke copy (`campus9.shots.txt`, `local/shots/campus9/`): "game state
9", shots done, no fault. Seen in game: on the steepest site the model's own storeys run
down the slope with no foundation wall, and from uphill its door stands at the ground
with the whole ground floor showing; a library front with its canopy and door at grade
on the built walk. Against the no-edit build, outside the outlines: stair ramps and 8
other ground triangles on each side up to 12 m out, still not looked into. Not walked in
game: doors, stairs, collision. Heights in the build log are the map's, those of the
check the game's (less the datum): to be made one.
