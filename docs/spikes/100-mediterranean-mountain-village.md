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

## The first fixes (generator 34, daf90a8)

- **Water:** a map with no water region builds (above).
- **Walk-out basement capped** at one storey of the facade (`WALKOUT_STOREYS`); below it
  the wall is the foundation (`x/foundation`), in the detailed model and in the
  stand-in box. The Mediterranean look's foundation is stone (`wall_stone`), the
  retaining wall under a hill house. Counted on the stored builds before the change
  (buildings whose wall below the floor is more than a storey, and whose foundation
  then shows): Lock Haven 1,538 and 823 of 5,508 (183 with more than a storey of
  foundation showing), Nafplio 806 and 483 of 3,614, Cochem 1,670 and 1,021 of 5,061,
  Georgitsi 476 and 359 of 890.
- **Greek names romanized** for zones: `romanize()` gains Greek in ELOT 743 (the Latin
  names on Greek road signs); zone names fall back to `int_name`, a Latin
  `name:<lang>`, then the romanization, only when no Latin name fits. Checked on the
  cached data of Georgitsi and Nafplio: of 380 Greek names that also carry an English
  one, 223 match exactly; nearly all the others are translations ("Saint George") or
  loose volunteer spellings (Kiparissias for Κυπαρισσίας, where ELOT 743 gives
  Kyparissias). The map is now "Georgitsi" with 6 mapped districts (was 1).
- **Bottom clouds over mountain roads:** the band also starts no lower than the height
  only 2.2 % of the road length reaches (the stock map's own share at or above its
  band). On the stored builds every other map keeps its band (Astoria 165, Cochem 394,
  Graaff-Reinet 305, Kiruna 351, Lock Haven 190, Nafplio stock, the owner's rural map
  357, Jinka 1,097, Kuressaare 173, Murmansk 230); Georgitsi's moves from 834 to
  1,279 m (33.9 % of its road length had been in the band, now 2.2 %).

In game (`local/shots/geo2-before`, `geo2-after`, 17 shots each, the same camera list
`local/spikes/smoke/geo2.shots.txt`; no fault): the stone foundation shows under the
hill houses and the zone reads "Downtown Georgitsi". But 115 houses whose door had
been moved down the slope (`move_rise`) still read as towers: the walk-out was extended
down to the moved door. The cap now holds for them too; the door stands in the stone
base, as a village house's cellar door does.

Lock Haven before the change (`local/shots/lh-hill-before`, six hillside houses with 4
to 9 m of falling ground, `local/spikes/smoke/lh-hill.shots.txt`): the same tower look,
a two-storey house reading as six storeys.

## Research: the region's look (2026-12-06, owner: "Do some research on the region to build general rules for architecture and landscape")

Sources are mostly travel and reference pages; the rules below take only what several
of them agree on.

**Villages.** The mountain villages of Arcadia and Laconia are of stone with reddish
clay-tile roofs (Stemnitsa, Dimitsana, Karytaina; Dimitsana and the Parnon villages
also slate; Kastanitsa lime-washed); Lagadia's 19th-century masons built two- to
four-storey stone houses across the Peloponnese. The typical village house has its
living rooms upstairs and the ground floor for storage and animals (the katoi); in Mani
the one- or two-storey stone longhouse and the tower house. Villages stand
amphitheatrically on the slope round a square with a great plane tree, a church with
a bell tower, a fountain and a kafeneio; lanes are cobbled. Newer houses are
concrete-framed and plastered, often with the frame left open for another storey. The
whitewashed house is the islands' look, not the mountains'.

**Georgitsi.** At 870 to 1,200 m on the north-east slopes of the Taygetos, 28 km from
Sparta, "the balcony of Taygetos", "amphitheatrically built"; squares with plane trees
(St Athanasius, the upper square), churches at several levels (the Assumption at
1,110 m), the old school a large stone building, a chestnut forest, gorges with old
mills, plane trees along the streams. Kastori below it is a spring-fed village under
old plane trees; Pellana, on the edge of the Evrotas plain, is at 355 m.

**Vegetation belts of the Taygetos.** Mediterranean scrub low down (kermes oak, wild
olive, heather, pistacia); olive groves in the lower valleys (the common Koroneiki
olive gives way above about 400 m; the hardy Tsounati reaches about 1,000 m); chestnut,
walnut and deciduous oak round 700 m; Greek fir (Abies cephalonica) and black pine on
the montane slopes from about 1,000 m; subalpine meadows from 1,600 to 1,700 m and bare
rock above about 2,000 m; plane trees along the ravines at any height.

Sources: [greeka: Peloponnese architecture](https://www.greeka.com/peloponnese/architecture/),
[discovergreece: mountainous Arcadia](https://www.discovergreece.com/peloponnese/arcadia),
[visitpeloponnese: Lagadia stonemasons](https://www.visitpeloponnese.com/en/prdct/lagadia-stonemasons),
[travelgo: villages of Parnon](https://www.travelgo.gr/en/destination/501441/exploring-villages-of-parnon),
[academia.edu: Mani settlements](https://www.academia.edu/83870048),
[archdaily: a house in Karyes](https://www.archdaily.com/797912/vacation-house-in-karyes-plaini-and-karahalios-architects),
[ICOMOS: the Zagori cultural landscape](https://landscapes.icomos.org/zagori-greece/),
[Greek Reporter: the plane tree in the square](https://greekreporter.com/2026/09/03/greek-village-plane-tree-square/),
[elxis: how houses are built in Greece](https://elxis.com/index.php/how-are-houses-built-in-greece-a-civil-engineer-explains),
[visitpeloponnese: Taygetus](https://visitpeloponnese.com/en/prdct/taygetus),
[EUNIS: Taygetos pine forests](https://eunis.eea.europa.eu/habitats/4688),
[wikifarmer: the Tsounati olive](https://wikifarmer.com/library/en/article/tsounati-olive-athinolia),
[Wikipedia: Georgitsi](https://en.wikipedia.org/wiki/Georgitsi),
[Wikipedia: Pellana](https://en.wikipedia.org/wiki/Pellana),
[driverstories: Kastori and Georgitsi](https://www.driverstories.gr/en/kastori-and-georgitsi-of-Laconia,-two-of-them/).

## The rules from it (ebd3818)

- **`upland above=<m> slope=<deg>`** (building preset) and a class's `upland=` wall
  sets: a building at least that high over the sea on ground sloping at least that
  much (measured 50 m either side of its centroid on the real heights, so a plateau
  town stays lowland) takes its class's upland mix. Mediterranean Europe: 400 m and 10
  degrees; a **fieldstone** wall set, the stock desert ranch's rubble wall
  (`des_ranchwall1`, tinted grey to warm beige) with the cliff town's two-leaf casement
  (`des_adobewin3`), chosen from a contact sheet of the owner's files; houses
  fieldstone 5, plaster 3, shuttered 2, stone 1 (no whitewash); garages and sheds of
  stone; civic buildings of dressed stone. On the stored builds: 446 of Georgitsi's
  892 buildings, none of Nafplio's 3,640.
- **`forest zone above=<m> kinds=... [blend=<m>]`** (forest style): a wood that does not
  say its leaf type takes the kinds of the highest belt its ground reaches over the sea
  (the line wanders 60 m from tree to tree). Mediterranean Europe: the default mix
  (pines, evergreen oak, scrub) low down; oak, elm (plane) and hazel shapes from 650 m;
  spruce (Greek fir) and pine shapes from 1,050 m.

First build with the rules (`local/shots/geo3-after`): 222 fieldstone houses, the
hill houses of stone over stone retaining walls (`geo_steep1`, `spawn_street2`). The
woods over 1,050 m were still mostly pine: counted on the stored stands, 121k pine to
32k spruce there, because the high forest of this map is mostly mapped with a leaf
type (needleleaved or mixed) and the belts applied only to silent woods. Refined: a
mapped wood takes the belt's kinds of its own type (a needleleaved wood the belt's
conifers, a broadleaved one its broadleaves, a mixed one the belt's kinds when the
belt has both), else keeps its mix.

Not done, for later: the plane tree in the square (no stock tree reads as one), olive
groves as orchards of olive-shaped trees, the katoi ground floor of stone under a
plastered upper floor (one wall set per building today), slate roofs.

## In game with the rules (ec040bc)

Built from a frozen copy into private library copies (`local/spikes/geo100/library`,
`local/spikes/mall99/library`), run muted in the smoke copy; every picture taken, no
fault in the log.

- **Georgitsi** (`local/shots/geo3-final`, 19 shots, `local/spikes/smoke/geo3.shots.txt`;
  before: `geo1`, `geo2-before`, `geo-forest-before`): 222 fieldstone houses among the
  plaster ones on the slopes; hill houses of one walk-out storey over a stone retaining
  wall (`geo_steep1`: the 18 m fall is a stone wall, no longer eight storeys of
  windows); zones read "Downtown Georgitsi". Trees over 1,050 m: 79k pine and 74k fir
  shapes (was 121k and 32k); 307 of the 597 trees within 120 m of the high forest view
  are fir. In the pictures the generated fir and pine still look much alike from 25 m
  up (both are branch cards on a bare trunk), so the belt shows more in the counts
  than in the view. A needleleaved wood in the oak and chestnut belt keeps its pines
  (the belt has no conifers).
- **Lock Haven** (`local/shots/lh-hill-after`, the six views of `lh-hill-before`): the
  hillside houses show one walk-out storey over a plain concrete foundation, the
  lowered doors standing in it; before, the whole fall was windows. On the steepest
  lots the concrete is several metres tall: the "grey wedge" that run fac2 traded for
  the walk-out storeys, now kept to what lies below one storey. For the owner to judge.

**Haze** (`local/shots/geo-haze`, `local/spikes/smoke/geo-haze.shots.txt`, the plugin's
`bottomclouds` test command of spike 94): the two air views with the bottom clouds on
and off are the same picture. So on this build no cloud sheet is in view; the beige
sheet over the northern valley of the first build (band 834 to 864 m, that village at
about 750 m) is gone. The blue haze left in distant air views is the game's distance
fog, not the clouds.

**Still tall:** the block left of the street in `spawn_street2` is a 441 m2 building
that the land-use rule types as apartments (`landuse residential ... inf:apartments`,
four storeys by the class rule), over 17.7 m of falling ground: four storeys and the
walk-out over stone. In a mountain village a building that large is more likely the
old school (the village's large stone building) or a mansion. Not changed here.

**Played by the owner on 0.8.6** (his library, built by the 0.8.6 engine, installed in
his game copy): "pay n spray works". The one high finding of every Georgitsi build, the
Pay 'n' Spray at the fuel station whose floor stands 0.25 m off the ground in front of
its door (`garage_door_step`, limit `DOOR_STEP_MAX_M` = 0.25 m, the step just over it),
is drivable: a false alarm at the limit. The limit is left as it is; one step of 0.25 m
says nothing about higher ones.
