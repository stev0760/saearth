# Spike 96: the Mediterranean Europe locale on Nafplio (BL-15)

Owner, 2026-12-04, on the list of open biome and locale rows: "Agreed with the first
pick!" (the pick offered: Mediterranean Europe first, on Nafplio, then Southern Africa).
Question: can the looks the tool already has make a town in Spain, Portugal, Italy,
Greece, Malta or Cyprus read as the south of Europe, in place of the north-eastern US
houses those maps got?

## What was built

- **Preset `med-europe-town`** (`data/presets/`), made from the central European preset:
  plaster in white and warm colours (cream, ochre, sand, terracotta pink), the stock
  game's shuttered Spanish window sheet, whitewashed walls with multi-pane windows,
  warm stone for older houses and civic buildings, plastered apartment blocks with wide
  windows; clay tile on every pitched roof at 25 degrees with almost no overhang, also
  on old-town rows; pale flat roofs behind a parapet on apartment blocks, shops and
  public buildings; few chimneys, no porches; stone or whitewashed churches with a
  clay spire; pine and evergreen-oak woods, open, with a shrubby understory. Name
  rules in Spanish, Portuguese and Italian. No stock barn, clapboard church or grey
  chapel stands in for a building.
- **One new look name:** `roof_flat_pale`, the stock flat roof tinted pale
  (`data/textures/stock-looks.txt`).
- **Locale line `mediterranean-europe`:** ES, PT, IT, GR, MT, CY, white road markings,
  the same preset in every biome (`data/locales/locales.txt`). The countries the gap
  check proposed for this row (Andorra, San Marino, the Vatican, Gibraltar, Croatia,
  Montenegro, Albania) are not in the line: they are the owner's to agree.

## Nafplio, seen in game (2026-12-04)

The map staged on 2026-12-03 (`local/spikes/stage1203/library`, Overture data, 6 km box),
built in full from a frozen copy of f4066df (generator 31) with the files above, then
installed in the test copy and run muted and unattended. Game state 9, no fault.

- **Build:** biome mediterranean (Csa, 29.5 % wooded), locale `mediterranean-europe`
  from the country GR, preset `med-europe-town` ("the mediterranean-europe locale's
  preset"), white markings. 3,640 buildings, 1,048 dropped, as with the default look
  (the old town's narrow streets, the known issue).
- **Pictures** (`local/shots/med-nafplio-3/`; the first pass, with the preset named in
  the recipe, in `med-nafplio-1` and `-2`; the same places with the default look in
  `local/shots/stage-nafplio/`):
  - `old_town.png` against the default one: the red-brick north-eastern blocks are
    white and pale plaster houses and a terracotta-pink shop row with clay roofs; the
    road line is white where it was yellow.
  - `old_e.png`, `down_n.png` (from 60 m up): clay roofs over cream, ochre and white
    walls down to the harbor, pale flat roofs between them, a church with a clay
    spire. It reads as a town on the Mediterranean.
  - `east_q.png`, `spawn.png`: the newer quarter is plastered apartment blocks of three
    to five floors with pale flat roofs and small clay-roofed houses and garages.
- **Changed between the two passes:** brown shingles came out of the roof mix (dark
  roofs among the clay), flat roofs went from grey to pale, and the apartment blocks
  from grey concrete panel to plaster.

## What it does not do yet

- **No balconies, awnings over windows, pergolas or domes:** no rule or stock texture.
  A Greek church gets a spire, not a dome; an apartment block is a plain plastered box.
- **The Cycladic white town** (flat-roofed white cubes with blue trim) is not told
  apart from the mainland look; every roof that can be pitched is clay.
- **Greek building names are not read:** the name rule keeps Latin letters and digits
  only (`building_preset.parse_building_preset`), so a church named only in Greek is
  typed by its tags or not at all.
- **Wooden utility poles and the stock street furniture** are the game's American ones
  (the kit is the same everywhere); the lawn-green ground round buildings is the
  biome's, not the preset's.
- **Seen on one town.** Spain, Portugal, Italy, Malta and Cyprus take the same preset
  unseen; Malta and Cyprus drive on the left. The arid interior of Spain and the green
  north of Italy take it too.

## Dry ground in town (the owner's second look)

The owner, 2026-12-04, after the pictures: "It does kind of seem like a lot of grass and
lawn though. But I could be wrong". He was right, and by a rule, not a taste: the
ground round buildings in built-up land (the surface class `URBAN_GRASS`) is a green
lawn in every biome that does not set it, and the mediterranean biome, made for
California's watered lawns, sets only the open ground.

- **Built:** a regional building preset can set ground looks with the biome's own
  line, `ground <open|lawn|rock|scrub> look=<look> surface=<SA surface>`
  (`biome.preset_ground`, `Biome.with_ground`); they win over the biome's. The build
  log says so ("ground from the building preset med-europe-town: lawn desert_grass").
  `med-europe-town` sets the lawn to the biome's dry grass; `us-california-town` sets
  nothing, so California keeps its lawns. Parks and mapped grass stay green.
- **Seen** (`local/shots/med-nafplio-4/`, the same views, a full rebuild from the
  frozen copy with the change; game state 9, no fault): the ground between the houses
  is dry gold where it was lawn green, from the air and at street level
  (`old_e.png`, `east_q.png`, `old_town.png` against `med-nafplio-3`).
- The remark in the list above, that the lawn-green ground is the biome's and not the
  preset's, is out of date from here on.

## The countries added on 2026-12-05

The owner had the tracker's proposed placements finished ("Finish the country
placements in the tracker"), so the locale line now also names Andorra, San Marino,
the Vatican, Gibraltar, Croatia, Montenegro and Albania (thirteen countries; the new
ones unseen).

## The owner's word

2026-12-04, shown four of the pictures (the old town from the air, one street before
and after, the newer quarter): "Wow! Very good appearance. Instantly recognizable".
