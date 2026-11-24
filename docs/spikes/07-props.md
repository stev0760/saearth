# Spike 7: trees and street furniture from stock models

Date: 2026-11-24. Result: works in game. First use of the game's own stock models as
separately placed objects.

## What was run

    bash tools/spikes/shoot.sh realterrain props1 --lod-col \
        --lod-tiles "$(cat local/spikes/lod-tiles.txt)" \
        --ring-km 20 --far-clip 22000 --roads --water --buildings --props

Pictures: `local/shots/props1/` (`props_street`, `props_junction`, `props_wood_edge`,
`props_park`, plus the usual set).

## How it works

- `fetch/props.py` reads mapped trees, tree rows, signals, street furniture and land-use
  areas from OpenStreetMap (development source only, cached).
- `generate/props.py` places mapped features first, then fills in by rule: street lamps
  along roads, traffic lights at mapped signals, street trees on residential roads,
  trees in woods and parks. Every rule can be switched off and every placement records
  the rule that made it.
- Keep-out tests stop anything landing on a road, a path, a building or water.
- A budget thins forest interiors first and mapped features last.
- Placements go into their own placement files (`props00.ipl` ...) with stock model
  ids. No definitions are added, so the object store is not touched.
- Woods tint the terrain dark green so forest reads as forest without a tree per metre.
- Models are limited to those the slim base archive keeps (the generic set).

## Seen in game

- No crash; 56 fps at the spawn point.
- Pools at start: building 6862/13000, dummy 1623/2500, colmodel 3780/10150,
  ptrsingle 37950/70000.
- Trees stand on the ground beside roads and in parks, upright, at the right height.
- Lamp posts line the streets with arms over the carriageway. Traffic lights stand at
  junctions and show a lit phase.
- Placement files of 1000 lines with no long-range stand-ins load fine.

## Numbers for Lock Haven

7000 placements after the budget (9553 before): 5315 trees, 1431 lamps, 115 bushes,
62 traffic lights, 39 bins, 35 hydrants, and one each of bus stop, postbox, bollard.
Mapped data supplied 354 trees, 53 tree rows, 27 signal nodes and no street lamps,
benches or hydrants at all, so nearly all furniture comes from rules.

## Problems seen or expected

- Trees disappear beyond about 150 m, so from the air the town looks bare and the
  wooded hills are only a tint. Needs long-range tree stand-ins or denser planting.
- Forest interiors are sparse: about 1000 trees over 15 km2.
- Few tree models (about nine, mostly elms); the largest elm is oversized for a town
  street.
- No stop signs: the game has no such model. 156 positions were computed and dropped.
- Traffic lights are scenery. The path files carry no signal flags, so cars do not
  stop for them. Not tested: whether traffic obeys them once flags are written.
- No kerbs or pavements, so furniture stands on grass at the road edge.
- Not tested: knocking lamps over, the 350-slot object pool under heavy damage,
  left-hand traffic.

## Catalogue gaps found

Reported by the work, not fixed: ground height is wrong for poles (base plate) and
for trees with deep trunks; no record of which models are breakable (they use the
2500-slot dummy pool); no facing information; several wrong automatic classes
(traffic cone as traffic light, dumpsters as bins); "style" is the stock city a model
appears in, not a climate. Furniture roles therefore use curated tags only.

The slim base archive excludes 103 otherwise useful models (65 bushes, 22 trees, 16
furniture). Bringing them in means re-listing exterior definition files, which is the
same pressure that made the slim archive necessary.
