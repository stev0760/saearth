# Spike 4: generated traffic and pedestrian paths

Done unattended on 2026-11-24, in the Lock Haven real-terrain build
(`tools/spikes/realterrain.py --roads`).

## Question

Do path files compiled from a real road graph make traffic drive?

## Result

Yes, on the first in-game run. Cars spawn and drive along the generated roads in
lane, and pedestrians walk the generated footways. No crash in a run of about a
minute across several camera positions. Pictures: `local/shots/lh-roads/`
(`street0.png`, `above0.png`).

What was built for Lock Haven's 6 x 6 km core, all from OpenStreetMap data:

| | Count |
|---|---|
| Road graph edges after clean-up | 5486 (3138 vehicle, 2348 pedestrian) |
| Tiles carrying road surface | 420 of 576 |
| Vehicle path nodes | 5188 |
| Pedestrian path nodes | 5277 |
| Most lane (navi) nodes in one path file | 412 of 1024 |

How the pieces fit:

- `fetch.roads` and `model.roadgraph` build the graph; `generate.roads` cleans it,
  grades the height grid along each road and meshes the surfaces per tile.
- The road surface is merged into each terrain tile's model and collision, so roads
  add no objects and no definitions.
- `generate.pathnodes` compiles the graph into nodes0.dat to nodes63.dat. ModLoader
  picks them up from a folder named `gta3.img` in the mod folder.
- Traffic paths cover motorway to residential classes. Driveways, parking aisles and
  tracks are drawn but not routed.
- The height grid is now sampled at 12.5 m so graded road beds fit the surface.

The path compiler was validated before this run by decompiling the 64 stock files to
a graph and recompiling them: every node, link and lane count matched. See
`docs/research/path-nodes-format.md`, which also lists twelve behaviours only the game
can confirm.

## Seen in the pictures, to fix

- Road surface is broken up: stretches are hidden under the terrain between visible
  strips. The road bed and the terrain mesh still disagree by more than the 4 cm lift
  in places. Options: cut the terrain mesh along road edges, or lower the ground
  under roads by a margin and let the road surface carry collision.
- Roads are flat grey vertex colour, with no markings, kerbs or pavements.
- Bridges have no deck yet (35 bridge edges are skipped), so traffic paths cross them
  in mid-air or dip to the ground.

## Not yet checked

- Junction behaviour, one-way streets, and whether cars get stuck anywhere, over a
  longer run and more of the map.
- Traffic lights (none placed), parked cars, and which vehicles and people spawn:
  zone types and population tables are still the stock ones for these coordinates.
- Everything in the format document's list of in-game questions.

## Follow-up the same day: road surface fit and bridge decks

The broken-up road surface is fixed (run `lh-roads2`). `grade_terrain` now takes a
clearance: after grading, the ground is lowered wherever it would rise above a road
triangle, checked exactly at every overlap corner, and road edges get a short skirt
down to the ground. Measured for Lock Haven on 1.57 million sample points: 20.55 % of
road points were below the terrain before, none after; the lowest sits 0.05 m above.
The sinking is small (median 0.03 m, 99th percentile 0.89 m, worst 3.2 m on steep
cross slopes). In game the street grid is continuous.

Bridges now get a plain deck slab on the straight line between their abutments, with
no railings or supports (34 tiles in Lock Haven).

Still visible or expected: a ditch on the uphill side of roads on steep slopes; grey
skirt walls where a road stands well above the ground; roads vanishing at long range
because the low-detail stand-ins do not include them; a few junctions with overlaps or
small holes.
