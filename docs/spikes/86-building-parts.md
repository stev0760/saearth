# Spike 86: landmarks mapped with building parts (St Fin Barre's Cathedral, Cork)

Found while framing the owner's Cork shots (`local/shots/cork-places-us/`,
`cork-places-fix2/`; local only, they show stock textures): from above, where St Fin
Barre's Cathedral stands there were a few small yellow clapboard "houses" and empty
ground.

## Why

- The cathedral is one outline (1,323 m2, `building=cathedral`, named) and 25
  `building:part` pieces. The 19 pieces under 12 m2 (pinnacles) are dropped as too
  small; the 8 left cover 60 % of the outline.
- The rule was: an outline whose parts cover at least half of it is not drawn, its
  parts are (`PARTS_COVER_SHARE = 0.5`). So the outline went, and the other 40 % of the
  footprint stayed empty.
- Each part was typed on its own: `building:part=yes` has no class, so all 8 were
  `unknown` and the typing rules made small houses of them, with no name and no height
  of their own.

Survey of the cached data (`local/spikes/cork/parts_survey.py`, offline, the build's
own assembly):

| map | outlines with parts | parts >= 0.9 | 0.5 to 0.9 (holes) | < 0.5 (both drawn) |
|---|---|---|---|---|
| Lock Haven | 0 | 0 | 0 | 0 |
| Cochem | 22 | 14 | 0 | 8 |
| Cork | 104 | 70 | 17 | 17 |

Cork's 0.5 to 0.9 group holds St Fin Barre's (0.60), City Hall (0.73), the North Main
Street and Merchant's Quay shopping centres, Glucksman Gallery. Every part on both
maps was typed `unknown` (Cork: 283 unknown, 176 university from the campus rule).

## The change (`model/buildings.py`, `generate/building_style.py`, `generate/standins.py`)

- A part belongs to the smallest outline its centre lies in.
- An outline is drawn by its parts only when they cover at least nine tenths of it
  (`PARTS_COVER_SHARE = 0.9`); otherwise it is drawn whole, and its parts are dropped
  and reported ("a part of <id>, which is drawn whole"), so they no longer stand inside
  it as extra boxes.
- Parts drawn in place of their outline take its class when they have none of their own
  (a part with its own class keeps it).
- A generated steeple goes on a whole building only, and a stock stand-in takes only a
  whole building: a church drawn by its parts gets neither on each piece.
- Side effect: the part-to-outline lookup now tests only the outlines whose box holds
  the part's centre; Cork's building assembly went from about 5 minutes to 42 s.
- GENERATOR_VERSION 24. Lock Haven has no parts, so its buildings cannot change.

Checked offline on Cork: St Fin Barre's is now one `church` building with its name,
drawn whole; its parts are dropped and reported.

Seen in game on the next Cork build (British Isles preset, white markings,
GENERATOR_VERSION 24; camera shot `local/shots/cork-irish2/fin_barre_high.png` against
`cork-irish1/`): where the earlier build showed a few small houses, the cathedral now
stands as one stone church with a steeple at its west end. It reads more like a stone
block of flats with a spire than a cathedral: tall walls with rows of plain windows (the
church look on a large footprint), one spire where the real one has three.

## Not done yet (said plainly)

- A church drawn whole gets a generated steeple at one end, not St Fin Barre's three
  spires; landmark shapes are not modelled. A large church also gets the plain rows of
  windows of the church look rather than a few tall ones (not changed; noted for the
  owner).
- Parts with mapped heights (towers taller than their nave) are drawn only when the
  parts cover the outline; under that, the tower's extra height is lost with the part.
