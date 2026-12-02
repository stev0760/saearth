# Spike 84: the European town preset on Cochem (task BL-7)

The first European locale (`docs/research/biomes-and-locales.md`, step 2, after BL-1 and
BL-2). Test town Cochem on the Moselle (`docs/test-places.md`; country DE, region DE-RP
from Overture's division areas, locale `central-europe`). Built in the dev library with
the shipped code; logs and shots in `local/spikes/bl7/` and `local/shots/cochem-eu*/`
(local only: they show stock textures).

## What the preset says (`data/presets/eu-central-town.txt`)

A first version from the looks the tool already has; no new texture yet.

- **Walls:** plaster (`wall_stucco`) in pale tints (white, cream, ochre, pale pink, light
  grey, pale yellow, sand) for most houses; quarry stone and the stone sheet for older
  town houses and civic buildings; a little old brick; metal and concrete for industry;
  plastered or stone farm buildings with a wide door.
- **Roofs:** steep (45 degrees, churches 50), slate and clay tile (some dark shingle),
  also on buildings that share a wall (below); flat roofs where a footprint is too large
  or irregular.
- **Fronts:** no porches; shops on the ground floor of main-street buildings.
- **Names:** German, French, Dutch and English building names to type buildings
  (Kirche, Schule, Rathaus, Feuerwehr, mairie, kerk ...).
- **Stand-ins:** the stone chapel and fuel canopies; not the North American barns and
  clapboard church.
- **Road signs:** none of its own: the neutral default (`data/presets/road-signs.txt`)
  is already the European practice (give way as the fallback, round km/h speed signs,
  blue one-way and dead-end boards, street names on the wall).
- **Locale:** `central-europe` (DE, FR, BE, NL, LU, AT, CH, LI, MC, PL, CZ, SK, HU, SI) in
  `data/locales/locales.txt`.

## First build: two thirds of the roofs flat

In game (`local/shots/cochem-eu1/`) the plastered walls, white windows and a German shop
name ("Weinhaus Schneider") read well, but 3,450 of 5,156 roofs were flat tar. Two
causes:

- 3,376 buildings kept a flat roof only because they share a wall with a neighbour:
  the builder never gave an attached building a pitched roof (right for a US main
  street of flat-roofed blocks, wrong for a European old town, where 73 % of Cochem's
  buildings are attached and nearly all have steep roofs).
- The preset's `pitch=45` did nothing: a class's own pitch applies only with
  `pitched=yes`.

**The change:** a class line may say `attached=yes` (`generate/building_preset.py`,
`RoofRule.attached` in `generate/buildings.py`); the default keeps attached rows flat,
so the US presets are unchanged. The European preset says it, with `pitched=yes`, for
houses, rows, shops, civic buildings, churches and farms.

## Second build

Roofs: slate 1,349, clay 1,076, shingle 303, metal 353, flat 2,075 (was 3,786); 848
chimneys (`local/shots/cochem-eu2/`). From above, the old town and the suburbs read as a
European river town of steep slate and red-tile roofs; from the street, gables and
hips close the view. What stays flat: garages and sheds built against a house (1,300,
read as lean-tos) and L-shaped footprints (about 500; a pitched roof needs a footprint
that fills at least 0.8 of its rectangle).

## Not done yet (said plainly)

- Seen in game only in camera shots, not driven or walked.
- No half-timber: there is no stock texture for it. Window shutters, dormers and
  roof windows are not drawn.
- The kit (poles, bins, yard clutter) is still the north-eastern US one.
- The vineyards on the Moselle slopes are woods and grass: no vineyard look exists.
- Narrow streets (BL-13) and the castle are not handled.
- Whether "reads as a Moselle town" is the owner's judgement.
