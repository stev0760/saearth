# Spike 10: drivable roads (draped roads, close roads, game-lane widths, canopies)

Date: 2026-11-24. Result: roads now lie on the ground. The share of road-edge samples
standing more than 30 cm above the ground fell from 11.4% to 0.30%, and traffic in
the pictures stays on the tarmac. The floating flat pieces the owner saw were
canopies drawn without posts, not bridge decks; they now stand on posts. Seen in game
in two unattended runs (`local/shots/drape1/`, `local/shots/drape2/`).

## Question

After the first play session the owner reported four things:

- roads stand above the ground behind vertical walls and are hard to drive on and off;
- the worst walls are where two roads at different heights run close together;
- traffic hangs off the edge of narrow streets;
- flat pieces float in the university courtyard and near the Jay Street bridge.

Pass mark: a player can drive anywhere on the road network, and on and off the roads,
without getting stuck, and traffic stays on the tarmac.

## Before

Measured on the Lock Haven build before any change (outer road edges sampled every
2 m or less, edges overlapping other road left out):

- every road edge stood at least 9 cm above the ground (4 cm lift + 5 cm clearance)
  behind a vertical skirt;
- 11.4% of edge samples stood more than 0.3 m proud, 4.7% more than 0.5 m;
- the gap did not close going outward, because the terrain was sunk at the 12.5 m
  grid nodes under a road profile sampled every 2 m;
- the worst places, with cliffs of 2 to 5 m, were where two roads at different
  heights run within about 25 m of each other and grading blended their target
  heights at the grid nodes they share;
- 188k of 293k road triangles were skirts.

## What was built

### 1. Roads draped onto the graded terrain (`saearth.generate._roaddrape`)

- `build_road_meshes(graph, grade, *, drape=True, hold=DRAPE_HOLD_M,
  ramp_m=ABUTMENT_RAMP_M)`: every road surface triangle (ribbons and junction fills)
  is clipped at the terrain grid lines and the south-west to north-east cell
  diagonals, the same triangulation the terrain mesh uses. Every piece then lies
  inside one terrain triangle. Each vertex is set to
  `max(T, P - hold * r) + lift`, where:
  - `T` is the terrain;
  - `P` is the smoothed road profile;
  - `r` is 0 at a bridge abutment (within the deck end's radius) and rises to 1 over
    25 m.

  Where the graded ground is within `hold` (1.0 m) of the profile the road lies
  exactly `lift` (5 cm) above it. Only outer edges standing more than 10 cm above the
  ground get a skirt, which then acts as a retaining face.
  - The cut points use the same canonical rule as the tile clipper, so neighbouring
    pieces share bit-identical vertices.
  - Tile lines are grid lines, so no piece crosses a tile.
  - `RoadMeshes.centre_z` holds the draped height at every profile sample. Bridge
    edges keep their profile.
- `settle_ground_under_roads(graph, grade, *, lift, rise=DRAPE_RISE_M, ramp_m,
  decks)`: runs on the final grid, after water carving. It sinks the ground only where
  it stands more than `rise` (1.0 m) above a road's profile (0 at abutments) or above
  a deck. It replaces the old blanket sink under every road and uses the exact
  constraint points of `_roadsink`.
- `_roadsink.sink(..., spread="above")`: a new sharing rule. Only the carrying grid
  corners that stand above the road at a constraint point go down, all by the same
  amount. This means a lower road whose edge grazes a cell shared with a road above it
  lowers only that cell's high corner, and the lower road's own bed is never dug.
  `spread="all"` (the earlier rule) stays the default for `grade_terrain(...,
  road_clearance_m=...)`.
- Bridge decks keep their straight profile and are not draped. The approach is eased
  to the deck height over 25 m, and the ground under the deck and the abutment is
  sunk at least to the profile, so the joint has no step (tested).
- Path nodes: the spike's `path_graph(..., centre_z=road_meshes.centre_z)` takes
  vehicle node heights from the draped surface. Pedestrian nodes where a footway meets
  a road take the road's height.
- `--no-drape` in `realterrain.py` restores the earlier surface (sink plus skirts
  everywhere).

Choosing `hold` and `rise`: swept 0.3, 0.6 and 1.0 m (measured by
`local/spikes/road-measure/measure.py`, the same method as the baseline). Smaller
values leave more steps between 15 cm and 1 m, the kind that get cars stuck; larger
ones let the road follow the ground's dips further.

| hold = rise | edge step > 0.3 m | > 1 m | grade breaks > 4% |
|---|---|---|---|
| 0.3 m | 1.61% | 0.60% | 1.48% |
| 0.6 m | 0.63% | 0.30% | 1.79% |
| 1.0 m (chosen) | 0.30% | 0.18% | 1.59% |

(The 0.3 and 0.6 m rows used an earlier version of the sink sharing rule; the 1.0 m
row is the final code.)

Choosing the lift: 5 cm. In game no z-fighting between road and the coplanar ground
showed in views along a flat street at 50, 150 and 250 m, from 25 m and 60 m above,
or in the oblique town view several hundred metres out (drape1 and drape2). Terrain
triangles fully covered by road were therefore not removed. With 8 m roads on
12.5 m cells few would qualify, and removing them would have broken the
face-to-material mapping of the collision mesh.

### 2. Close roads in grading (`_roadgrade`, `SEPARATE_DZ_M = 1.5`)

Rule: each grid node belongs first to the road whose carriageway edge is nearest
(distance minus half width). Another road joins the blend at that node only if its
target is within 1.5 m of the owner's. Two roads at clearly different heights within
a couple of cells no longer meet in an averaged height that suits neither. Each keeps
its bed. The one cell row between them takes the step: the lower road keeps the
nodes it owns, and the upper road's edge is held up with a retaining face.

- `grade(..., separate_dz_m=None)` gives the earlier rule.
- A variant that also always blended roads meeting at a junction within 30 m was
  tried and dropped: it measured no better.

### 3. Widths for the game's lanes (`generate.roads`)

The lane spacing was measured from the 1.0 US executable (read, not tested in game):

- `CCarPathLink::OneWayLaneOffset` (0x44DB00) returns a lane offset in lane units:
  `0.5 - n/2` for a link with lanes one way only, and `0.5 + width/86.4` with lanes
  both ways (the float at 0x858EEC is 0.011574 = 1/86.4, with the width byte in
  1/8 m).
- Its callers (for example at 0x41BAC1: call, add the lane index, `fmul [0x858C50]`)
  multiply by the float at 0x858C50, which is 5.4. The constant has 27 references
  in the car-control code.

So the game spaces lanes 5.4 m apart:

| Lanes as compiled | Lane centres from the path line |
|---|---|
| 1 + 1 two-way, no median | ±2.7 m |
| One-way, 1 lane | 0 (on the line) |
| One-way, 2 lanes | ±2.7 m |
| 2 + 2 two-way, no median | ±2.7 m and ±8.1 m |

The path compiler clamps two-way roads to 1 + 1 by default (no stock two-way link has
more), so the 2 + 2 case never reaches the game and 8.2 m is the minimum that applies.

- `game_lane_reach_m(edge)` and `game_min_width_m(edge)` give the drawn minimum:
  `2 * (outer lane centre + GAME_CAR_HALF_WIDTH_M (1.4 m))`. That is 8.2 m for 1 + 1
  and one-way two-lane roads, and 2.8 m for a one-way single lane.
- `widen_for_game_lanes(graph)` widens routed classes (`GAME_LANE_CLASSES`: motorway
  to living street, not service or track) after `clean_graph`, because junction
  merging measures with mapped widths.
  - `RoadEdge.mapped_width_m` keeps the mapped width, with `true_width_m` as an
    accessor.
  - `width_m` becomes the drawn width that meshes, grading, the prop keep-out, ground
    surfaces, water carving and the buildings-on-road check all read.
  - The rule is on by default in the spike; `--mapped-widths` turns it off.
- Lock Haven: 1513 edges widened. Buildings flagged on a carriageway went from 43 to
  45.
- This is a stopgap for this map. A per-map lane spacing set from the plugin is the
  planned fix (`research/road-width-and-markings.md`).

Traffic offsets from our own path lines were not measured in game. The plugin logs
counts of cars near a point, not positions, and the plugin belongs to another agent.

### 4. Floating flat pieces: canopies, and bridges with nothing under them

The deck list (all 35 bridge edges with heights above the ground) showed no deck
floating. Decks are built only for vehicle edges, so footway bridges never had one.

What floats is the 52 "canopy" buildings: `building=roof`, carports, shelters and
fuel station roofs, including covered walkways in the university courtyard and a
137 m² canopy at (876, 297) by the Jay Street bridge. They were drawn as a 40 cm slab
from 3.6 to 4.0 m with no supports.

- `buildings.canopy_posts(outer)` and the slab form now add 0.3 m square posts to the
  render and collision meshes:
  - posts go inside every corner, and every 8 m or less along the edges;
  - each post runs from the foundation to the slab's underside;
  - constants: `CANOPY_POST_M`, `CANOPY_POST_SPACING_M`, `CANOPY_POST_INSET_M`;
  - `build_building_meshes(..., roads=graph)` leaves out posts that would stand in a
    vehicle carriageway or within `CANOPY_POST_ROAD_M` (0.5 m) of one
    (`off_carriageways`). Lock Haven has 425 posts; 2 stood in a service road under
    a drive-through canopy (way 1418810014) and are now left out. None stood in a
    routed road. This keep-out was added after the last game run; it removes those
    two posts only and was not run in game.
- The bridge rule was tightened as well. `ground_shallow_bridges(graph, heights,
  spacing, origin, *, min_drop_m=1.5, min_length_m=8.0, under=...)` judges bridges
  per chain (bridge edges joined at nodes no other vehicle road reaches) on the
  ungraded ground:
  - a chain keeps its deck when it is at least 8 m long and the ground falls at least
    1.5 m below the line between its ends;
  - it always keeps its deck when a road of the graph, a waterway line or a water
    outline crosses beneath it (an elevation model hardly dips under an overpass);
  - otherwise it is built as road, with `bridge=False` and `mapped_bridge=True`.

  In Lock Haven 7 of 25 chains became road: culverts of 4 to 10 m, a 25 m crossing on
  Mill Hill Road, and two 70 m motorway bridges with less than 1.5 m of relief and no
  mapped road or water under them (probably a railway, which we do not load).

Decks kept, height of the deck top above the final ground (m):

| Bridge (edge) | Class | Length (m) | Start | Middle | End |
|---|---|---|---|---|---|
| Paul Mack Boulevard (`274464894#0`) | primary | 4.7 | 2.32 | 1.87 | 1.58 |
| Bridge Street (`804786964#0`) | residential | 8.1 | 1.21 | 0.62 | 0.01 |
| East Keller Street (`804786965#0`) | residential | 12.9 | 0.73 | 0.82 | 0.32 |
| High Street (`274464895#0`) | primary | 18.5 | 0.03 | 1.58 | 2.39 |
| (unnamed) (`11860242#0`) | service | 25.0 | 0.11 | 0.09 | 0.02 |
| Paul Mack Boulevard (`301337415#0`) | primary | 38.2 | 1.87 | 2.46 | 0.54 |
| (unnamed) (`165215437#0`) | motorway | 39.6 | 0.74 | 1.33 | 0.48 |
| (unnamed) (`1056522294#0`) | primary_link | 41.2 | 0.17 | 2.99 | 2.32 |
| Paul Mack Boulevard (`1056522293#0`) | primary | 41.4 | 0.51 | 3.13 | 2.32 |
| Paul Mack Boulevard (`274464892#0`) | primary | 45.7 | 1.82 | 3.28 | 0.38 |
| (unnamed) (`55690483#0`) | primary_link | 46.3 | 0.28 | 2.06 | 0.42 |
| Paul Mack Boulevard (`55690481#0`) | primary | 46.9 | 0.35 | 2.14 | 0.44 |
| (unnamed) (`165215433#0`) | motorway | 47.5 | 0.65 | 1.68 | 0.62 |
| Paul Mack Boulevard (`340016628#0`) | primary | 48.0 | 0.68 | 4.34 | 1.04 |
| Appalachian Throughway (`108387033#0`) | motorway | 55.0 | 0.98 | 3.65 | 1.57 |
| Appalachian Throughway (`55690478#0`) | motorway | 55.3 | 0.70 | 0.87 | 0.40 |
| Appalachian Throughway (`108387003#0`) | motorway | 55.9 | 0.86 | 2.91 | 0.69 |
| Fairway View Drive (`274256306#0`) | service | 56.5 | 0.09 | 0.21 | 0.17 |
| Appalachian Throughway (`55690476#0`) | motorway | 56.5 | 0.89 | 1.66 | 0.70 |
| Hogan Boulevard (`42959495#0`) | primary | 65.0 | 1.45 | 7.52 | 1.13 |
| (unnamed) (`64719746#0`) | motorway_link | 79.0 | 1.88 | 4.36 | 0.13 |
| (unnamed) (`165215430#0`) | motorway_link | 79.4 | 0.08 | 3.72 | 0.47 |
| Island Road (`11872275#0`) | tertiary | 91.3 | 2.30 | 7.38 | 7.38 |
| Jarrett Avenue (`42958050#0`) | tertiary | 148.4 | 1.23 | 13.26 | 2.16 |
| North Jay Street (`42958041#0`) | secondary | 268.2 | 1.67 | 10.16 | 1.27 |
| (unnamed) (`50305701#0`) | motorway | 301.0 | 1.85 | 16.78 | 0.11 |
| (unnamed) (`50305817#0`) | motorway | 308.3 | 0.54 | 16.96 | 0.68 |
| Woodward Avenue (`11866678#0`) | primary | 372.1 | 1.15 | 19.53 | 0.66 |

Every deck meets a road at both ends. A deck end above the ground is an abutment: the
approach is held up there and has a retaining face.

## Measurements, before and after

The same method was applied to the shipped tile meshes for both builds. The script
and its results are in `local/spikes/road-measure/` (untracked); run it with
`python tools/dev.py py local/spikes/road-measure/measure.py old|new`. The `old`
build reproduces the original measurement exactly (median 0.091 m, 11.4% over
0.3 m, maximum 4.52 m). Samples near water and bridges
are left out of the main table, as before.

Height of the road edge above the ground (m), at the edge and further out:

| Offset out | Median old / new | p90 old / new | > 0.15 m old / new | > 0.3 m old / new | > 0.5 m old / new | > 1 m old / new | Maximum old / new |
|---|---|---|---|---|---|---|---|
| 0 m | 0.091 / 0.050 | 0.327 / 0.050 | 28.9% / 0.36% | 11.4% / 0.30% | 4.7% / 0.25% | 1.04% / 0.18% | 4.52 / 6.24 |
| 1 m | 0.087 / 0.050 | 0.327 / 0.064 | 27.8% / 1.15% | 11.3% / 0.52% | 4.9% / 0.35% | 1.16% / 0.21% | 4.97 / 7.13 |
| 2 m | 0.083 / 0.050 | 0.330 / 0.081 | 27.0% / 2.9% | 11.4% / 1.1% | 5.2% / 0.61% | 1.30% / 0.31% | 5.50 / 7.70 |
| 4 m | 0.079 / 0.051 | 0.356 / 0.127 | 26.6% / 7.8% | 12.4% / 2.9% | 6.2% / 1.6% | 1.73% / 0.64% | 6.83 / 9.38 |

Including samples near water and bridges, the edge figures are: over 0.3 m,
11.6% / 0.44%; over 1 m, 1.13% / 0.23%.

The maximum went up: where two roads are stacked on a hillside, the retaining face is
now as tall as the real height difference, where before the blended bed split it. At
4 m out the comparison is against bare ground, and part of the "new" residue there is
ordinary hillside slope.

The ten worst places from the first measurement, with the largest and the median step
within 30 m of each (within 2 m of the edge):

| Place | Before: max / median | After: max / median | After, blend-all grading: max / median |
|---|---|---|---|
| Renovo Road (primary) | 5.50 / 1.42 | 6.01 / 0.33 | 6.67 / 0.47 |
| Upperhill Drive (service) | 5.33 / 1.10 | 7.70 / 0.07 | 8.27 / 0.21 |
| Sugar Run Road (tertiary) | 4.99 / 0.79 | 4.70 / 0.05 | 4.22 / 0.11 |
| West Hillside Drive (residential) | 4.61 / 1.26 | 3.79 / 0.16 | 4.89 / 0.51 |
| Glenn Road (unclassified) | 4.36 / 1.57 | 3.44 / 0.33 | 3.89 / 0.22 |
| Lin Ridge Drive (residential) | 3.96 / 0.61 | 4.76 / 0.05 | 3.90 / 0.22 |
| Paul Mack Blvd at the interchange (primary) | 3.55 / 0.18 | 3.14 / 0.07 | 3.14 / 0.08 |
| Motorway link at the south edge | 3.25 / 0.44 | 3.26 / 0.06 | 3.26 / 0.06 |
| Service road at (2296, 1087) | 3.24 / 0.61 | 2.00 / 0.18 | 2.12 / 0.37 |
| Lockport Heights (residential) | 2.76 / 0.65 | 2.08 / 0.10 | 1.61 / 0.29 |

The last column runs the new pipeline with the old blend-all grading, which isolates
step 2. The close-roads rule lowers the median near 8 of the 10 places, and lowers
edge steps over 0.3 m overall from 0.38% to 0.30%.

The new worst ten are the same hillsides: Upperhill Drive, Renovo Road, Lin Ridge
Drive, Sugar Run Road, West Hillside Drive, Glenn Road, the service road at
(1853, 992), the motorway link and the Paul Mack interchange (the last two next to
decks). Each is a retaining face 3 to 7.7 m tall where a road sits above another one
12 to 25 m away.

Along-road grade breaks (change of slope between successive 2 m steps along the
centreline):

| | p50 | p90 | p99 | > 2% | > 4% | > 8% | Maximum |
|---|---|---|---|---|---|---|---|
| Smoothed profile (as the road was drawn before) | 0.12% | 0.46% | 1.08% | 0.06% | 0% | 0% | 3.1% |
| Draped surface, all | 0.03% | 1.14% | 5.3% | 4.9% | 1.6% | 0.50% | 62% |
| Draped, where the ground is within 5 cm of the profile (61% of samples) | | | 2.2% | | 0.06% | | |
| Draped, elsewhere | | | 9.1% | | 4.0% | | |

Where the grading reached the profile the draped road is as smooth as the profile:
the 12.5 m facets add about 1% breaks at the cell lines. The breaks come from places
where the ground under the road departs from the profile: blends at junctions and
between nearby roads, settled spots, and retaining faces. The very large ones (35 to
62%) are on the stacked hillsides listed above, where a road edge is held. Across the
whole surface the draped centre is within 0.15 m of the profile at 90% of samples
and within 0.44 m at 99% (never more than the 1 m hold).

Other measures:

- Road surface slope, area-weighted p99: 0.199 before, 0.214 after.
- Terrain more than 50% steep 4 m beyond the edge: 0.05% before, 0.08% after.
- Settling sank 253 grid nodes (before, the blanket sink touched 39900). 38 of them
  went down more than 3 m, all at the stacked hillsides; the deepest was 13.7 m at
  Upperhill Drive.

Triangles:

| | Before | After |
|---|---|---|
| Road top surface | 104,478 | 432,783 |
| Skirts | 188,336 | 2,446 |
| Total road | 292,814 | 435,229 |
| Bridge decks (top, fascia, underside) | 3,826 | 3,628 |
| Largest tile (terrain 800 + road + deck) | 3,686 (tile 251) | 4,761 (tile 276) |

With buildings, the largest model is tile 277 at 5,591 faces (stock limit 65,535).
Building the draped meshes takes about 8 s for the map.

## What was run in game

Two unattended, muted runs, each started only after `tasklist` showed no
`gta_sa.exe` running:

    bash tools/spikes/shoot.sh realterrain <label> --lod-col --lod-tiles "$(cat local/spikes/lod-tiles.txt)" --ring-km 20 --far-clip 22000 --roads --water --buildings --props --surfaces --tree-lods

- `drape1`: an intermediate version (least-squares sink sharing, no deck-end radius
  in the abutment weight; otherwise the final code). 80 shots saved, no fault. The run
  hit the harness's 300 s timeout in the grass and woods shots at the end of the list.
  In this run the probe pictures overwrote the camera views of the same name
  (`worst_*`, `abutment_*`); probes are now named `p_*`.
- `drape2`: the final code. 79 shots saved, no fault, the same timeout in the grass
  and woods shots at the end of the list. All 21 probes landed with the player
  standing, at about 1 m above the surface, including:
  - the ten worst places;
  - both Jay Street bridge abutments;
  - the flat street, hillside and hill road edges.

  Build line: 432,783 surface + 2,446 skirt triangles, 2,108 vertices held, 1,513
  roads widened, 7 bridge chains built as road, 45 buildings on a carriageway.

The runtime log of an earlier run by someone else ended with a fault at 0x534C24,
recorded before these runs as a baseline. Neither of these runs faulted.

## Seen in game

All file names are in `local/shots/drape2/` (and `drape1/` for the same views).

- Flat street (`flat_kerb`, `flat_across`, `flat_at50`, `flat_at150`, `flat_at250`,
  `flat_above`): the road lies flush with the grass, with no wall or lip seen from
  0.7 m above the kerb. No z-fighting between road and ground at 50, 150 or 250 m, or
  from 25 m up. The same holds in `above0` to `above2` (60 m up) and `town_oblique`.
- Hillside street (`hillside_kerb`, `hillside_across`): flush on both sides on the
  steepest cross slope among routed streets.
- The ten worst places (`worst_*`):
  - Lockport Heights is flush. The player probe also stood on the road there.
  - Renovo Road, Glenn Road, Upperhill Drive and Sugar Run Road show the expected
    retaining face: a dark grey wall several metres tall under the upper road's
    downhill edge, along the stretch beside the lower road. It reads as a concrete
    retaining wall, not a gap.
  - At the Paul Mack interchange the view is filled by the deck slabs and their
    fascias; no step shows where they meet the roads.
  - The other three views were taken but not looked at closely.
- Jay Street bridge abutments (`abutment_a`, `abutment_b`): the approach meets the
  deck with no step or gap. The deck's fascia shows at its side, and a short
  retaining face stands beside the approach on the river side.
  `jay_bridge_side`: the deck runs low over the water as before (no railings or
  supports).
- Hill road west of the university (`uni_hill_up`, `uni_hill_kerb`):
  the road climbs flush with the hillside. The kerb line shows small kinks where it
  crosses the 12.5 m terrain cells.
- University courtyard (`courtyard`) and the canopy by the Jay Street bridge
  (`jay_canopy`): the canopies stand on posts; nothing floats.
- Traffic (`signal0_t0` to `t8`, `flat_at50`, `flat_at250`): cars queue in two
  columns on the widened approach and drive in lane with their wheels on the tarmac.
  No car was seen with wheels on the grass. On the busiest signalised junction a
  light pole stands between the two queue columns; that approach looks like a close
  one-way pair whose widened carriageways now overlap (see below).

## Inferred, not seen in game

- The 5.4 m lane spacing comes from reading the executable. No car positions were
  measured.
- That a car can drive off every draped edge: the measurement says 99.7% of edge
  samples are within 30 cm. Probes landed the player on the road at the worst places,
  but no car was driven across an edge.
- Path node heights on the draped surface: compiled and run, traffic drives, but no
  car was watched on a held stretch.

## Still wrong or open

- Stacked roads on hillsides (Upperhill Drive, Renovo Road, Lin Ridge Drive and the
  others in the table) now have a retaining face 3 to 7.7 m tall under the upper road.
  It is drawn in road colour and stands where the terrain cannot hold two beds 12 to
  25 m apart on a 12.5 m grid. Real terrain detail near roads (a finer grid or a cut
  terrain mesh) is the fix. Until then a car that leaves the upper road there drops
  off a wall.
- About 1.6% of 2 m centreline steps have a grade break over 4%, concentrated at
  junction corners and next to the stacked roads. Driving over them was not tested.
- Widening shows where carriageways sit close together: pairs of unconnected routed
  roads whose drawn carriageways overlap went from 195 to 533. That count includes
  crossings over or under bridges, near-junction approaches and close one-way pairs
  such as West Church Street. In the signal series a light pole seems to stand between
  the two queues on such an approach. A rule for split one-way pairs (widen outward,
  or merge) is not done.
- Traffic offsets were not measured against our path lines in game; that needs a
  plugin log of car positions.
- Widening cost six traffic light models: 56 lights stand at the 66 lit approaches
  (62 in spike 08). The 65 lit navi nodes are unchanged. Ten lights were refused
  because they would stand on a footpath (4 before), presumably because the wider
  kerb line moves the light onto the sidewalk way. So on 10 approaches cars stop at a
  light nobody sees. Not fixed.
- The shot list is now about 40 shots longer. With `--roads` the standard run hits
  the harness's 300 s timeout before the spike 09 grass and woods shots at the end of
  the list (both runs here lost them). Options: an opt-in flag for the road shots, or
  a timeout that grows with the shot count; `shoot.sh` was not changed.
- The two grounded 70 m motorway bridges may cross a railway we do not load.
- The road surface is still flat vertex colour. Kerbs, pavements and markings are not
  done.
