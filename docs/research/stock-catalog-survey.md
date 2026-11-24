# What the stock models cover: a survey of the catalogue

Date: 2026-11-24. Source: the catalogue built by `saearth.catalog` from the developer's
own SA PC 1.0 US install into `local/library/catalog` (git-ignored), with the curated
seed tags in `data/tags/seed.tags` merged. Counts and descriptions only; model names
appear where they help a reader find a family of models, never with game data.

How to reproduce: run the engine function `build_catalog` (or `saearth.catalog.build_index`)
against the install, then load it with `saearth.catalog.Catalog.load`.

## The build

| | |
|---|---|
| Static model definitions (IDE `objs`, `tobj`, `anim`) | 14259, no duplicate ids or names |
| with a model file (DFF) | 14258 (one model in `default.ide` has none) |
| with a collision entry | 10155 (every collision model in both archives matched a definition) |
| placed by the stock map at least once | 12839 |
| LOD links followed | 6103, all resolved |
| Build time (dev machine, warm disk cache) | about 50 s: input hashing 1 s, reading all 14865 DFFs about 1 s, footprints most of the rest |
| Index size | 3.4 MB (gzip of compact JSON), manifest 17 KB; loads in about 0.5 s |
| Rebuild check when nothing changed | about 1 s (hashes all inputs, 1.1 GB) |

The LOD-link check confirmed the binary placement format assumption: in a streamed
placement file (`*_streamN.ipl`) the `lod` field indexes the instance list of its
parent text IPL. Of the 4285 distinct LOD partners found that way, 4284 have `lod` in
their name.

## Models by kind

Automatic pass plus curated seed. "High" is confidence of at least 0.7, "mid" 0.5 to
0.7, "low" under 0.5.

| Kind | Models | High | Mid | Low |
|---|---|---|---|---|
| lod | 4351 | 4341 | 3 | 7 |
| interior | 2038 | 2038 | 0 | 0 |
| building | 1589 | 724 | 145 | 720 |
| land | 1519 | 855 | 305 | 359 |
| road (incl. rail, bridge, tunnel, car park) | 1419 | 1178 | 201 | 40 |
| street_furniture | 863 | 388 | 415 | 60 |
| unknown | 713 | | | 713 |
| other (props, alpha overlays, night lights, containers) | 702 | 98 | 237 | 367 |
| building_part | 413 | 27 | 257 | 129 |
| vehicle (194 of them vehicle tuning parts) | 212 | 194 | 12 | 6 |
| tree | 171 | 120 | 31 | 20 |
| bush | 150 | 88 | 50 | 12 |
| rock | 119 | 49 | 58 | 12 |

By region (the folder of the IDE file):

| Kind | la | sf | vegas | country | generic | interior | leveldes | veh_mods |
|---|---|---|---|---|---|---|---|---|
| lod | 1260 | 953 | 947 | 1018 | 24 | 2 | 147 | 0 |
| building | 484 | 386 | 323 | 377 | 15 | 0 | 4 | 0 |
| building_part | 104 | 73 | 101 | 62 | 14 | 2 | 57 | 0 |
| land | 307 | 227 | 261 | 545 | 16 | 0 | 163 | 0 |
| road | 429 | 373 | 280 | 325 | 8 | 0 | 4 | 0 |
| street_furniture | 68 | 88 | 287 | 221 | 173 | 8 | 18 | 0 |
| tree | 1 | 2 | 16 | 3 | 149 | 0 | 0 | 0 |
| bush | 9 | 17 | 34 | 5 | 84 | 0 | 1 | 0 |
| rock | 26 | 3 | 6 | 66 | 14 | 0 | 4 | 0 |
| other | 171 | 41 | 49 | 71 | 229 | 12 | 129 | 0 |
| interior | 0 | 7 | 0 | 29 | 20 | 1908 | 74 | 0 |
| unknown | 163 | 130 | 119 | 191 | 51 | 24 | 35 | 0 |

The `leveldes` folder holds the seabed (163 land pieces) and mission-only level pieces.

The structure of the stock set matters more than these totals: the city files (la, sf,
vegas, country) are mostly **unique map chunks**, each placed once, that together
make one hand-built city. Only the `*xref` files and the `generic` folder hold models
meant for reuse. Of the 1190 models the pass calls whole buildings, only 165 are
placed more than once in the stock map.

## Buildings

1589 models are buildings: 1190 classified whole, 308 block (several buildings, or a
building with its whole lot, in one model) and 91 part; a further 413 are building
parts (walls, roofs, fire escapes, awnings, alpha detail sheets).

| Region | whole | block | part | residential | commercial | industrial | civic | use unknown |
|---|---|---|---|---|---|---|---|---|
| la | 343 | 114 | 27 | 71 | 65 | 29 | 15 | 304 |
| sf | 276 | 93 | 17 | 41 | 65 | 37 | 19 | 224 |
| vegas | 230 | 66 | 27 | 76 | 62 | 22 | 36 | 127 |
| country | 323 | 35 | 19 | 49 | 60 | 67 | 6 | 195 |
| generic | 15 | 0 | 0 | 2 | 0 | 0 | 0 | 13 |

Use is only told from name words (weight 0.6) and texture names (0.25); 54 % of the
buildings have no use at all. Whole buildings by use and size class (structure
footprint area: small under 150 m^2, medium under 600, large under 2500, huge above),
with how many of them the stock map reuses:

| Use | Whole | small | medium | large | huge | placed more than once |
|---|---|---|---|---|---|---|
| residential | 204 | 37 | 110 | 49 | 8 | 78 |
| commercial | 169 | 14 | 64 | 82 | 9 | 3 |
| industrial | 119 | 42 | 37 | 37 | 3 | 19 |
| civic | 46 | 3 | 10 | 30 | 3 | 0 |
| unknown | 652 | 153 | 158 | 312 | 28 | 65 |

Structure footprint of whole buildings (m^2): under 50: 83, 50-100: 82, 100-200: 149,
200-400: 193, 400-800: 225, 800-1600: 250, 1600-3200: 208. Heights: under 4 m: 54,
4-8 m: 350, 8-12 m: 282, 12-20 m: 238, 20-40 m: 172, over 40 m: 94. The median whole
building has a 531 m^2 footprint, a 36 m long side and is 10.5 m tall: larger than a
house, because so many "whole" models are a city lot with a shop or a small block on
it.

House-sized whole buildings (structure 50 to 250 m^2, under 12 m tall): 224, of which
112 country, 52 la, 37 sf, 18 vegas; 66 tagged residential; 67 reused in the stock map.
Plausibly two-storey houses (residential, 7 to 14 m tall, 60 to 300 m^2): 38.

How sure the whole-building call is: whole-building confidence is mid (0.45 to 0.55)
for 1011 of the 1190, low for 169 and high only for the curated ones. That is
deliberate: the shape rules cannot see whether a solid model is one house, a row of
shops or a block corner. Example: `des_nwtshop2` passes as whole but is a row of
three shops.

## Vegetation

| Kind | Models | Subtypes | Models the stock map places | Placements |
|---|---|---|---|---|
| tree | 171 | conifer 38, deciduous 22, palm 18, dead 20, desert (Joshua) 7, species unknown 66 | 127 | 8069 |
| bush | 150 | shrub 52, grass 26, hedge 24, planter 16, flowers 11, cactus 9, ivy 3, other 9 | 102 | 3070 |
| rock | 119 | rock groups 50, single rocks and cliff faces 69 | 103 | 532 |

Placements by tree subtype: palm 2126, conifer 1581, deciduous 1424, species unknown
2762 (mostly the broad-leaved `veg_tree*`, `sm_veg_tree*`, `tree_hipoly*` and
`*bevtree*` families, which look deciduous from the renders checked but are not
tagged until checked one by one). 149 of the 171 trees are in the generic vegetation
files, so the tree set is shared by every region. Trees are built from crossed alpha
cards: from above they cover little (palm fronds are near-vertical cards), so their
footprint fill is low by nature and their size class comes from the crown rectangle
instead.

## Street furniture

863 models: fence 284, power lines and wires 206, sign 96, barrier 73, billboard 71,
bin 36, lamp 24, pole 18, traffic light 15, newsstand 7, phone 7, mailbox 6, vending
5, cash machine 4, bollard 3, hydrant 2, parking meter 2, bench 2, bus stop 1, wall 1.
Lamps, traffic lights, hydrants, mailboxes, benches and newsstands are few models but
heavily reused (for example the cobra-head street light is placed 845 times, the
double-globe lamp 309, the mast-arm traffic light 136). Many fence, wire and billboard
models are unique city pieces drawn along one stock street, not reusable kits.

## What the automatic pass could not classify

Of the 7759 exterior models that are not LODs (regions la, sf, vegas, country,
generic, leveldes): 3653 high confidence, 1698 mid, 1719 low, 689 unknown (8.9 %).
Below 0.5 or unknown together: 2408 (31 %). The unknowns by region: country 191, la
163, sf 130, vegas 119, generic 51, leveldes 35. Most (654) matched no rule at all:
names such as `ottosmash3`, `xen2_countN`, `vgEpyrmd_nt` carry no usable word, and
their shapes are neither clearly building nor land. 31 are a building-versus-land tie
on shape alone, left unknown on purpose.

Known weak spots of the automatic pass: building use (half unknown), whole versus
block versus part (mid confidence at best), species of broad-leaved trees, and the
`other` kind, which mixes small props with alpha overlay sheets. Interiors are
classified by file and placement and are reliable; LODs by placement links and are
reliable.

## How well does the stock set dress a small north-eastern American town?

Think of a small Pennsylvania river town: two-storey wooden houses with steep pitched
roofs and porches, a brick downtown of two- to four-storey attached blocks, several
churches with tall steeples, a university campus, warehouses and mills by the river,
and deciduous forest on the ridges.

Covered reasonably:

- **Warehouses, sheds, barns and small industrial buildings.** Country has 67
  industrial buildings and many barns (23 by name, pitched roofs, timber textures),
  sheds and small factories; SF and LA add flat-roofed warehouses. Mill-town
  waterfront industry can be dressed with these.
- **Single-storey shops and small-town commercial buildings.** The Red County town
  models (`sw_*`, `des_nwt*` families: general stores, a library, a police station,
  shops with brick textures) are the closest stock match to a small-town main street,
  though they are low and mostly flat-roofed.
- **Street furniture.** US-style mailbox, hydrant, cobra-head street lights, mast-arm
  and pole-mounted traffic lights, newspaper boxes, benches and bins exist and are
  made for reuse.
- **Conifers.** 38 conifer models placed about 1600 times in the stock forests.

Covered thinly:

- **Wooden houses.** Plenty of one-storey houses (the suburban `sw_bigburb*` and
  `swburbhaus*` ranch houses with low pitched roofs, the country shacks and cabins),
  but only 38 plausible two-storey residential models, and most of those are Los
  Angeles hillside or San Francisco houses. The closest in spirit are four San
  Francisco house shapes (`preshoos*`, 14 placed copies): two-storey houses with
  pitched or hipped roofs and chimneys, one with a porch. Porches, gambrel roofs and
  the narrow deep lots of an eastern town are not there as reusable models.
- **Deciduous forest.** Up to about 90 broad-leaved tree models exist (22 tagged
  deciduous plus most of the 66 untyped ones), placed up to about 4000 times, but they
  are LA street and park trees and Red County trees, not a dense forest canopy. A
  forest will need the design's canopy-coloured ground and impostors, with stock trees
  only near roads.
- **Churches, in small numbers.** About 20 models are churches, chapels or church
  grounds (by name or texture archive). Two fit an eastern town well: a small gabled
  country church with a tall spire (`cuntw_weechurch_`) and a stone gothic church with
  a spire and two towers in San Francisco (`church_sfe`); a third country church with
  a steeple sits on a large lot (`sw_church01`). The rest are Las Venturas chapels
  (one modern A-frame), church grounds and headstones. Each is a single, unique model.
- **Brick.** 146 building models use a brick texture (101 whole), spread over country
  (63) and LA (50), but most are single-storey shops or city-specific blocks.

Not covered:

- **A brick downtown of attached multi-storey blocks.** The stock downtowns are LA, SF
  and Las Venturas cores: towers, SF rows and casinos. Their blocks are unique chunks
  with their lots baked in, the wrong scale and style, and mostly classified as block,
  not whole building.
- **A university campus.** The only college is one large modernist Las Venturas
  complex (`vegascollege_lvS`); there are no campus buildings in an eastern style. The
  other "school" names are a flight school, a bike school and a driving school.
- **Snow, autumn colour, northern rock.** The rocks and the vegetation palette are
  those of a dry Californian and desert landscape, not a north-eastern one.

Verdict: the stock set can dress the street furniture, the industrial edge, a
scattering of one-storey houses and the conifer stands of a north-eastern town. It
cannot make that town look north-eastern. Two-storey wooden houses, brick main-street
blocks and the campus will need the design's extrusion path with regional facade and
roof presets; stock models are best used for small outbuildings, garages, barns,
warehouses, sheds and street props, and for footprints where a stock house happens to
fit well (footprint matching finds them, see `saearth.catalog.query`).
