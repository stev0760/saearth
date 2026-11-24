# Buildings, first tier: extruded footprints

Done unattended on 2026-11-24 in the Lock Haven build
(`tools/spikes/realterrain.py --roads --water --buildings`). Run label `lh-buildings`.

## Result

1287 buildings from OpenStreetMap footprints stand on the terrain in game: downtown
blocks, rows of houses with pitched roofs, the university campus. No crash; the
largest merged tile is far inside the model and collision limits.

- Buildings are merged into each terrain tile's model, collision and long-range
  stand-in, so they add no objects and no definitions, and the town stays visible at
  distance.
- Heights: the map data has no height tags for Lock Haven, so 99 % come from rules by
  building type and footprint area.
- Roofs: 442 gabled and 122 hipped (detached, near-rectangular houses), the rest flat.
- Each building's floor is the highest ground under it, with walls carried below the
  lowest, so nothing floats on a slope.
- 43 buildings overlap a carriageway (42 of them driveways); flagged, not removed.

| Largest tile after merging | Vertices | Faces | Limit |
|---|---|---|---|
| Model | 7202 | 4610 | 65535 |
| Collision | 6020 | 4515 | 65535 |
| Stand-in | 1634 | 837 | 65535 |

The largest collision entry is about 72 KB and loaded without trouble.

## What looks wrong

- Coverage is thin: OpenStreetMap has 1287 buildings for the box, well short of what
  is really there. Overture's footprints should fill the gaps.
- Nearly uniform heights, flat vertex colours, no facade textures (UVs are generated
  but the spike drops them when merging).
- The campus picture was taken inside low cloud; the shot height needs lowering.
- Thin bright slivers still show at some tile seams.
- A traffic queue formed in front of the player at the main-street probe point:
  cars stop for a pedestrian standing in the road, as expected, but worth watching
  for real jams.
