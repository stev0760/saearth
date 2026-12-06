# Spike 100: a Mediterranean mountain village (Georgitsi, Greece)

Owner, 2026-12-06: "Try to make Georgitsi, Greece", then, on the first pictures: "We
had not done the Mediterranean mountain class yet" and "Yes, you can name georgitsi in
the repo". A hill village of the Peloponnese on the slopes of the Taygetos, with more
villages round it in the 6 km box. Added to `docs/test-places.md` as the Mediterranean
Europe row's mountain village beside Nafplio (the coast and old town).

## The map

Made the way a user makes one: the place search, `create_map` (37.1909, 22.2755, 6 km,
ring 20 km), the data fetch and both scans through the assistant connection (the
`sandbox-earth` MCP server, then still the 0.8.4 release), into the owner's own
library. Every source arrived. What the data holds:

- Ground from about 450 m (the town in the south-east corner) to over 1,100 m (the
  wooded slopes in the west); the village at about 900 m. The raw elevation round the
  village slopes 18 degrees at the median and 38 at the 90th percentile.
- 891 building outlines, 845 of them machine-traced (Microsoft) with no tags; 46 from
  OpenStreetMap. Every height comes from the class rules: 1 or 2 storeys.
- Water: creeks only, none big enough to keep.
- Place names: the villages are mapped as points with a Greek `name` only.
- Locale Mediterranean Europe (from the country, GR); biome temperate (climate Csb,
  but the open land is mostly trees, the rule of spike 91).
- Shops and services: no police and no hospital; a fuel station, a barber, two
  tavernas and a cafe among the picks.

## Run 1: the first build (generator 33)

**The build stopped at Water** with the 0.8.5 release: `IndexError: index 0 is out of
bounds` in `carve_water`. With no water region at all, the level lookup indexed an
empty array. Fixed (a map without water keeps its road grade), with a unit test
(`test_a_map_without_water_is_left_as_graded`). Built again from the dev tree into the
same library entry: 800 MB, 2,811 files, about 10 minutes; 894 findings (one high: the
Pay 'n' Spray's door stands 0.25 m off the ground; 171 rough road stretches, 112
junction steps, 29 grade breaks on the mountain roads).

**In game** (smoke copy, muted, `local/shots/geo1/`, 12 camera shots): loaded and
took every picture, no fault in the log. Seen:

- The Mediterranean look holds: clay tile roofs, plaster in warm colours, shutters.
- **Houses read as 6 to 10 storey blocks** on the slope (`spawn_street2`, `pizza`).
  The data says 1 or 2 storeys. The floor stands on the highest ground under the
  outline and the walk-out rule (`WALKOUT_M`, 1.8 m, run fac2) draws the whole fall
  below it as more storeys of the facade. 190 buildings have more than 6 m of ground
  fall under their outline, 68 more than 10 m, the worst about 20 m.
- **The whole map is named after one village** ("Kastoreio", the one place with a
  Latin name) and Georgitsi has no zone: seven village points, Georgitsi's among them,
  were dropped as "no usable name" because zone names must be Latin letters (the game's
  font) and nothing romanizes Greek.
- **Haze from the air**: the bottom clouds (spike 94) start at 834 m on this map (142.8
  m over the median road height, 691 m), in the middle of its relief; air views over
  the village and the slopes are washed out. Street level in the village is clear.
- The "Respect - Lost" box is the known item.
