# Rivers and lakes: real water inside the box

Done unattended on 2026-11-24, in the Lock Haven build
(`tools/spikes/realterrain.py --roads --water`). Run label `lh-water`.

## Result

The Susquehanna, its dam pool, Bald Eagle Creek and the larger ponds appear as real
game water at their measured levels, with carved beds, inside the stock water limits.
In game the river runs through town with a bridge deck across it. The game's stock
water (a lake that had been floating over the north of the map, and pools in mid-air)
is gone, so a mod's data/water.dat does replace the stock file.

| | Lock Haven | Stock limit |
|---|---|---|
| Water bodies | 19 (184 ha) | |
| Water rectangles | 255 | 301 |
| Distinct corners | 886 | 1021 |
| Dry ground under water (1 m check) | 0 m2 | |
| Pool level found / real | 165.0 m / about 165 to 166 m | |
| Bed depth, median / max | 3.0 m / 4.0 m | |

How it works (`saearth.fetch.water`, `saearth.generate.water`):

- Water areas and centrelines come from OpenStreetMap, including islands.
- Levels come from the elevation data, which is flattened over water. Lakes take the
  dominant flat level; rivers step down in flat reaches where the level falls more
  than a metre (the 1.5 m step at the dam came out in the right place).
- Beds are carved after roads are graded: under bridges yes, never under an ordinary
  road.
- Water is axis-aligned rectangles on a 2 m lattice that may spill under the banks
  but never over ground that is lower than the water outside the mapped outline.

## Known shortcomings

- 15 small pieces (63 ha in all, including Fishing Creek and Upper Castanea
  Reservoir) were dropped to stay inside the rectangle budget.
- Two primary roads cross water without a bridge tag in the map data and so sit as
  causeways. A candidate for the "needs a look" list.
- Where the river leaves the box the bed rises to a beach, and the scenic ring beyond
  has no water, only flat ground.
- Shorelines follow a 2 m stair-step; there is no dam model at the weir.
- Whether boats handle properly, and the water's look (colour, waves), have not been
  judged by a person yet.
