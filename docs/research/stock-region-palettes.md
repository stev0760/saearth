# Stock region palettes: what each San Andreas region is built from

Date: 2026-12-01. Status: a read-only survey of the stock catalog (task BL-5, asked for in
`docs/research/biomes-and-locales.md`, "How the base game did it"). It builds on
`docs/research/stock-catalog-survey.md`. Nothing was built, nothing was launched, and no
texture was looked at. Texture and model names only; no game data is copied here.

Words used:
- **measured**: counted from the catalog index;
- **reading**: my interpretation of names and counts, not checked by eye or in game.

## Summary

- The four stock regions differ in measurable ways: building height, how many models use
  wood, brick, concrete or metal textures, roof texture kind, and how steep the road
  pieces are (table in "The regions at a glance").
- **San Fierro** is the tallest and steepest region and the one with painted wood: 56 of
  its building models use the `gz_vic*` Victorian set, 42 the colored `ws_apartment*`
  set, and a reusable house kit (`box_hse_01..15`) is placed 102 times. The rows carry the
  tar-roof texture `ws_rooftarmac1`, the detached houses `shingles1` (reading: flat and
  pitched roofs). It has almost no palms (33 placements, against 1,171 in Los Santos).
- **The conifer country** (my reading: Mount Chiliad and Angel Pine in `countryS`, Flint
  County in `countryW`) has few buildings: barns, log cabins, a sawmill, small shops. Its
  look is its ground (forest floor, mountain rock and dirt, many hand-made blend
  textures) and its conifers (1,250 of the 1,581 conifer placements are in the counties).
- The north-eastern preset already takes 18 of its 39 building looks from the desert
  county file `countn2` and 9 from Red County. Its ground looks are already county
  textures, several of them the conifer country's own. So a Pacific Northwest preset can
  look different mainly through walls, roofs, trees and street shape, not through ground.
- No stock region fits concrete panel blocks, East Asian tiled roofs or South Asian
  towns (see the locale table).

## Method

**What was counted.** The catalog index `local/library/catalog/index.json.gz` (built
2026-11-24 from the developer's PC 1.0 US install). Every model whose IDE file is in one
of the four city folders (la, sf, vegas, country), that has a model file, and that the
catalog's automatic pass calls `building` or `building_part`, `land` or `road`. LODs and
interiors are left out. Trees come from the `generic` folder and are counted apart, with
the stock city their placements fall in (the catalog's rough city rectangles).

**The two numbers.** Each texture name is counted once per model that uses it.
- **models**: how many models use the name. The tables are ranked by this.
- **placements**: the same, weighted by how often each model is placed in the stock map.
  Shown as `models/placements` when they differ. Placements are inflated by the few
  reused "xref" models (the San Fierro box houses show 15 models but 102 placements).
- Neither number is visible area. The catalog lists texture names per model, not per
  triangle, so a huge unique city block counts 1, the same as a shed.

**The split by category.** By name patterns (scripts listed at the end), in three
contexts:
- building models: wall, roof, window, door, detail (metal, rails, signs, fire escapes,
  awnings), lot ground, lot paving, and **unnamed** (names that only name their building,
  such as `sanpedock5` or `boxybox_sf2`);
- land models: ground, track, paved;
- road models: surface, sidewalk, verge, structure, rail.

How reliable the split is:
- Unnamed share of building textures: LA 26 %, LV 16 %, country 18 %, SF 15 %. These
  are mostly facade sheets named after their building.
- A first pass misfiled some names (`newtreeleaves` as a roof by "eave", `sw_walltile`
  as a roof by "tile", `bow_church_grass_gen` as a wall by "church"); the patterns were
  fixed.
- I then checked every name printed below by hand. Two were still misfiled and are left
  out: `des_facmetalsoild` (a metal surface, not a verge) and `b_wtilesreflect` (an
  interior wall tile, not a roof). A few stay ambiguous and are flagged where they
  appear (for example `concretenewb256`, used both as a wall and as lot paving).

**Material shares** (the at-a-glance table) are the share of building models with at
least one texture whose name matches a material word. They are rough: "concrete" also
matches `block` and `blok`, "wood" matches `barn`, `slat`, `log` and `cabin`.

**TXD.** Where a TXD is named, it is the TXD of the models in that region that use the
texture. The catalog records no parent TXDs, so the texture is expected in that TXD.
This was not checked against the archive.

**The country split.** The catalog has no placement positions, so the counties cannot be
told apart by place. They were split by IDE file. Which county each file holds is my
reading from its TXD and model names and its height range:

| IDE file | Building models | Height range of placements | Names in it | My reading |
|---|---|---|---|---|
| `countrye` | 82 | -67 to 112 m | `cunte*`, `ce_ground*`, `sw_farm1`, `sw_logcamp` | Red County |
| `countryS` | 38 | -20 to 475 m | `cs_mountain`, `cs_forest`, `cs_town`, `sawmillcs_t`, `logcabincs_t`, `mp_pinesheriff` | Mount Chiliad, Angel Pine, Whetstone |
| `countryW` | 52 | -27 to 200 m | `cuntwland*`, `cuntwroad`, `farmhouse`, `truth_farm`, `railwaycuntw` | Flint County |
| `countn2` | 102 | -44 to 158 m | `des_n`, `des_s`, `oldwest`, `des_quarry`, `a51` | Bone County desert |
| `countryN` | 45 | -4 to 103 m | `des_clifftown`, `des_pueblo`, `des_nwtown`, `des_wdam` | Tierra Robada, west desert |
| `counxref` | 58 | shared | house and barn kits placed across the counties | all counties |

Which file holds Back o' Beyond is not in the data.

## The regions at a glance

All measured.

| | Los Santos | San Fierro | Las Venturas | Counties |
|---|---|---|---|---|
| Building and part models / placements | 588 / 1,096 | 458 / 684 | 423 / 1,150 | 439 / 771 |
| Median building height (model bounding box) | 13.8 m | 19.9 m | 9.5 m | 8.3 m |
| Buildings over 20 m | 34 % | 49 % | 18 % | 10 % |
| Use where the name tells it (res / com / ind / civ) | 72 / 77 / 34 / 17 | 45 / 73 / 46 / 19 | 101 / 65 / 23 / 43 | 57 / 69 / 71 / 6 |
| Models with a concrete or block texture | 42 % | 35 % | 22 % | 34 % |
| ... brick | 10 % | 3 % | 5 % | 14 % |
| ... wood (boards, slats, barn, logs) | 12 % | 10 % | 5 % | 37 % |
| ... the Victorian set `gz_vic*` | 3 models | 56 models | 0 | 3 models |
| ... stucco or plaster | 5 % | 6 % | 3 % | 6 % |
| ... adobe | 0 | 0 | 0 | 10 % |
| ... metal or corrugated | 13 % | 16 % | 18 % | 46 % |
| ... a flat tar roof | 27 % | 43 % | 5 % | 19 % |
| ... a shingle roof | 7 % | 3 % | 1 % | 13 % |
| ... a tile roof | 2 % | 5 % | 1 % | 3 % |
| Road pieces rising more than 10 % over their length | 22 % | 34 % | 1 % | 17 % |
| Median rise of a road piece | 2.7 % | 6.2 % | 0.6 % | 4.4 % |
| Palm placements (generic trees in the city's rectangle) | 1,171 | 33 | 861 | 61 |

Road rise is the z extent of the road model's bounding box over its length (pieces of
20 m and longer, bridges, tunnels and rail left out). Junctions, curbs and embankments
inflate it, so read it as a rough proxy for hilliness. Las Venturas roofs mostly use
generic names (`roof01l256`, `genroof02_128`) that do not say flat or pitched. The city
rectangles are rough: all placements of the northern San Fierro file (`SFn`, the
presidio districts) and 38 of `LAhills` fall in the "counties" one, so the tree and palm
counts move some city trees to the counties.

## Los Santos

| Category | Top names (models/placements; (L) = already a look) |
|---|---|
| Walls | `block2` 41/64, `concretemanky` 39/46, `bow_abattoir_conc2` 32/39, `concretebigb256128` 25/28, `gymshop1_lae` 25, `concretenewb256` 23/25, `bow_warehousewall` 22, `comptwall10` 21/57 |
| Roofs | `ws_rooftarmac1` 148/165, `shingles3` 20/49, `roof06l256` 11/18, `genroof01_128` 10/20, `comptroof2` 8/74 |
| Windows | `snpdwingrat1` 17, `ws_boxhouse_wins3` 16/46, `gangwin4_lae` 14, `downtwin2` 10, `gangwin1_lae` 9/47 |
| Doors | `compdoor4_lae` 23/49, `comptdoor2` 17/71, `compdoor1_lae` 15/83, `alleydoor8` 14, `flatdoor01_law` 12/14 |
| Ground | `desgreengrass` 32, `sjmhoodlawn41` 24, `desertgravelgrass256` 23, `desertstones256` 21, `grass_128hv` 18, `crackedgroundb` 16 |
| Road | `crossing_law` 149, `dt_road` 68, `cos_hiwaymid_256` 35, `laroad_offroad1` 32, `craproad5_lae` 27 |
| Sidewalk, verge | `snpedtest1` 228, `easykerb` 54, `kbpavement_test` 51, `dockpave_256` 47; verge `sjmhoodlawn41` 125 |

Reading: a concrete and stucco city with flat tar roofs. The houses that are reused most
are the one-story "Compton" and Ganton houses (`comptwall*`, `comptroof*`, `comptdoor*`,
`gangwin*`, `shingles3`, `ws_boxhouse_wins3`, `brickred`), placed 33 to 73 times per TXD,
with shingle roofs and lawns (`sjmhoodlawn*`). Richer areas have their own one-off sets
(`bevmans01_la`, `lasthoose*`, `hillhouse*`). Downtown is towers and civic blocks
(`downtwin*`, `sl_concretewall1`, `sl_laglasswall1`). The docks are metal (`sanpedock*`,
`metpat64`, `bluemetal`). Ground is green and dry grass and gravel; the verges are lawn.

## San Fierro

| Category | Top names |
|---|---|
| Walls | `concretenewb256` 76/168 (wall and lot paving), `gz_vic1a` 43, `ferry_build14` 28, `gz_vic2d` 28, `gz_vic2c` 26, `ws_apartmentmankyb2` 25, `boxybox_sf2` 24, `boxybox_sf5` 22 |
| Roofs | `ws_rooftarmac1` 185/223, `sl_clayroof01` 15 (L), `shingles1` 14/74 (L), `sl_presroofedg01` 14, `rooftop_gz3` 12, `ws_rooftarmac2` 12, `ws_chimneypot` 11/65 |
| Windows | `ws_boxhouse_wins7` 15/102, `sf_windos_13wall` 14, `sf_windos_13b` 13, `sf_windos_11wall` 10, `sf_windos_13a` 10 (L), `sl_preswin06` 9 |
| Doors | `gz_vicdoor1` 46, `gz_vicdoor2` 45, `sl_presdoor02` 15, `ws_doorframe` 14/96, `sl_presdoor01` 13, `ws_painted_doors3` 7/40 |
| Ground | `desgreengrass` 58, `grass_128hv` 38, `ws_sandstone1` 29, `rocktbrn128` 23, `sfn_rocktbrn128` 20, `desertgryard256` 18, `veg_hedge1_256` 18, `ws_woodyhedge` 15 (L) |
| Road | `sf_road5` 231, `sf_junction5` 115, `ws_freeway3` 40, `sf_junction3` 32, `ws_freeway2` 30 (L) |
| Sidewalk, verge | `sf_pave6` 223, `kbpavement_test` 10; verge `desgreengrass` 17, `stonesandkb2_128` 6 |

Reading: painted wood and pale concrete on steep streets. Details in "San Fierro in
depth".

## Las Venturas

| Category | Top names |
|---|---|
| Walls | `heliconcrete` 25/204, `badhousewall01_128` 19/83, `hseconcblend1_256` 14/193, `vgnhseledgw1_64` 14/72, `airportmetalwall256` 12, `badhousewallc01_128` 10/48 |
| Roofs | `roof01l256` 21/31, `roof04l256` 18/20, `ws_rooftarmac1` 18, `roof06l256` 17/31, `genroof02_128` 16/128, `corr_roof1` 11/58 (L) |
| Windows | `marinawindow1_256` 14, `courthsewin_128` 6, `comptwindo4` 5/109, `vegasmotelwind01_128` 5 |
| Doors | `frate_doors64128` 23, `frate_doors64yellow` 23, `frate_doors128red` 22, `alleydoor3` 16, `metaldoor01_256` 10 |
| Ground | `des_dirt1` 72 (L), `greyground256` 38, `bow_church_grass_gen` 30, `des_scrub1_dirt1` 26, `vgs_rockmid1a` 21, `des_scrub1` 19 (L) |
| Road | `vegasroad1_256` 141, `crossing_law` 86, `hiwaymidlle_256` 58, `hiwayoutside_256` 34 |
| Sidewalk | `vegaspavement2_256` 144, `blendpavement2b_256` 44, `vegasdirtypave1_256` 18 |

Reading: the lowest city (median 9.5 m) and the flattest (road rise 0.6 %). Its houses
are reused concrete and stucco bungalows (`vegashse2..8`: `hseconcblend1_256`,
`heliconcrete`, `badhousewall*`, `genroof02_128`) with dry lawns and flower beds
(`grassdry_128hv`, `starflower1..4`, `sm_agave_1`). Warehouses with colored roller doors
(`frate_doors*`) and motels fill the edges. Ground is desert dirt, scrub and gray
gravel.

## The counties

| Category | Top names (all six files) |
|---|---|
| Walls | `des_ghotwood1` 49/73, `des_dustconc` 27/90, `des_greyslats` 24/45 (L), `concretemanky` 24/25, `airportmetalwall256` 23, `des_woodslats2` 19/25, `des_woodslats1` 18/20 (L), `des_brick1` 17/19 |
| Roofs | `ws_rooftarmac1` 61/62, `des_shingles` 33/80, `corr_roof1` 33/67 (L), `sw_corrugtile` 20/85 (L), `sw_flatroof01` 17 (L), `des_oldtinroof` 11/13 (L) |
| Windows | `des_whitewin1` 15/42 (L), `des_ntwnwin2` 13/16 (L), `des_creamshopwin` 13 (L), `des_hooswin2` 11/24, `sw_storewin01` 11 |
| Doors | `des_adobedoor1` 20/68 (L), `des_adobedoor3` 18/20 (L), `alleydoor3` 16, `des_door2` 16, `sw_barndoor1` 13/23 |
| Ground | `des_dirt1` 177 (L), `desgreengrass` 112, `desertstones256` 97, `forestfloor256` 97 (L), `cw2_mountrock` 82, `grasstype4` 70 (L), `rocktq128` 69 |
| Tracks | `des_dirttrack1` 63, `dirttracksgrass256` 52, `des_dirttrackl` 30 |
| Road | `tar_1line256hvblenddrt` 70, `tar_1line256hv` 68, `desertgravelgrassroad` 53, `crossing_law` 32, `tar_freewyleft` 30 |
| Sidewalk | `pavebsand256` 50, `pavea256` 7 (L) |

Reading: low (median 8.3 m) wooden and metal buildings, barns, sheds and small main
streets, on dirt, grass and rock. The roads are two-lane tarmac with one center line
whose edges blend into dirt (`tar_1line256hv*`).

**Red County** (`countrye`, 82 building models). Small brick and white-painted main
streets (`sw_brick03..05`, `sw_brewbrick01`, `vgs_whitewall_128`, `sw_storewin*`,
`sw_door*`, flat tar roofs), metal sheds (`sw_newcorrug`, `sw_shedwall03`), barns and
silos (`sw_barnwood1..4`, `sw_slate01`, `sw_corrugtile`). Ground: `desgreengrass` 90,
`sw_rockgrassb1` 42, `cw2_mountrock` 38, `sw_stonesgrass` 35, `cs_rockdetail2` 33 (L).
Roads: `desertgravelgrassroad` 53, `tar_1line256hv` 51, `roadnew4_256` 21.

**The shared county kits** (`counxref`, 58 building models, 396 placements). Its houses
are the most reused in the counties: `conhoos1..5` (92 placements: `des_dustconc`,
`trail_wall1`, `sanruf`), the trailers (31), `swburbhaus01..04` (31: `tilered`,
`des_shingles`, `darkplanks1`, `ws_vic_wood1`), `sw_woodhaus01a..04` (25: `sw_barnwood1`,
`rooftiles2`, `sw_wallbrick_06`, `sw_lattice`), `sw_bigburb_01..04` (24: `shingles4`,
`wallbeigenew256`, `ws_vic_wood1`) and log barns and huts (26: `sw_barnwood4`,
`sw_corrugtile`).

**The desert files** (`countn2`, `countryN`) are the source of `sw-us-desert-town`:
`des_adobewall*`, `des_adobedoor*`, `des_oldtinroof`, `des_dirt1`, `des_scrub1` and the
`des_ntown` siding set, all already looks.

## San Fierro in depth

Building families, grouped by the TXD of the models (measured; looks are my reading):

- **Victorian row blocks** (`sfvictorian` 19 models, `vict_sfw` 16, `slapart01sfe` 8,
  `blokmodb` 3). Whole city blocks of attached houses, one model each, with their lots
  (median lot 2,350 to 2,600 m2). Walls `gz_vic1a..1e`, `gz_vic2a..2d`, `gz_vic3a..3d`,
  `gz_vic4a..4c`, `gz_vic4e`; doors `gz_vicdoor1`, `gz_vicdoor2` (on 46 and 45 models);
  tar roofs `ws_rooftarmac1` (on 19 of 19, 16 of 16, 6 of 8 and 3 of 3); yards
  `grassgrn256`, `grass`; parking `ws_carparknew2`. Their bounding boxes (32 to 39 m)
  include the hill under the block, so they overstate the houses. Reading: the painted
  wooden row houses the region is known for. Whether each `gz_vic` texture is a whole
  bay with its windows or a plain wall is not known.
- **The box house kit** (`boxhses_sfsx`: `box_hse_01..15_SFXRF`, 15 models, 102
  placements, all residential, median 11.4 m tall on 116 m2). Textures: `concretenewb256`,
  `ws_boxhouse_wins7`, `ws_doorframe`, `ws_painted_doors1..3`, `ws_garagedoor2_white`,
  `ws_garagedoor3_green`, `ws_stucco_white_2`, `ws_blocks_grey_1`, `lacreamwall1`,
  `ws_railing1`; roofs `shingles1` and `ws_chimneypot`. Reading: detached two-story houses
  on narrow lots with pitched shingle roofs and chimneys; the most reused house in the
  city.
- **Presidio houses** (`presidio01_sfn`: `preshoos*` and `chapel_SFN`, 13 models; also
  `stuff2_sfn`, `sfn_apart02sfn`). Walls `sl_preswallbot01`, `sl_whitewood01`; roofs
  `sl_clayroof01` with edge `sl_presroofedg01`; windows `sl_preswin02`, `sl_preswin04`,
  `sl_preswin06`, `sl_preswindbl01..02`; doors `sl_presdoor01`, `sl_presdoor02`. Median
  12.7 m on 171 m2. Reading: white-walled houses with clay tile roofs, more
  Mediterranean than northern.
- **Painted mixed-use blocks** (`haight1_sfs`, `scum_sfse`, `mission_sfse`, `mission3_sfse`,
  `queens2_sfs`, `hashblock*_sfs`; 42 models use `ws_apartment*`). The names carry
  colors: `ws_apartmentred1..2`, `ws_apartmentblue1`, `ws_apartmentmint1..3`,
  `ws_apartmentpink1`, `ws_apartmentwhite1..3`, `ws_apartmentbrown1..2`, and worn variants
  `ws_apartmentmanky{b1,b2,peach1..3,blue1..3,green1,white1}`. Shops below:
  `ws_ed_shop*`, `ws_shopfront1a`, `ws_shopfront1b`, `ws_japwin`; flat roofs. Reading:
  three- and four-story apartments over shops in many paint colors.
- **Boxy apartment blocks** (`boxybld_sfw`, `beachbx_sfw`; 28 models use `boxybox_sf1..6`
  and their b/c variants). Lots of 900 to 2,400 m2, 23 to 40 m tall with the slope.
  Reading: plain stucco apartment boxes of the western districts.
- **Lombard houses** (`lombard`, `blokmodb`; 11 models): `lombard_build*`,
  `lombard_door1`, `sf_garagedr1`.
- **Downtown and Chinatown.** `chinatownsfe` (18 models): `sf_chinashop1..2`,
  `sf_windos_*` (wall and window sheets), `awning1_sfe`, `awning2t_sfe`, `awning3_sfe`;
  two of the sheets are already the north-eastern preset's brick main street
  (`sf_windos_14b`, `sf_windos_13a`). Other downtown sets: `sf_shop1..4`,
  `sfe_nicearch2..6`, `whitedecosfe1`, `whitedecosfe2`, `whitedecosfe4` (`smallertxd`,
  `archybuild10`), `bigbrown1_sfe`, `lanky*_sfe`, `bank_sfe*` (`bigoldbuild_sfe`). Fire
  escapes `fireescape1_sfe` on 29 models. Civic: `ws_cityhall*`, `ws_coppersheet`,
  `church_sfe1..5`. Brick is rare overall (3 % of models).
- **Industry and the waterfront.** `ws_oldwarehouse1`, `ws_oldwarehouse9..10`,
  `ws_whousedoor1` (`genwhse_sfse`); `ws_corrugated1..2`, `ws_rollerdoor_silver`; piers
  `ferry_build*`, `pierhead1_sfe..4`.

**The hill streets.** One road and one sidewalk texture almost everywhere: `sf_road5`
(231 road pieces), `sf_junction5` and `sf_junction3`, `sf_pave6` (223 road pieces), all in
`roadsfe`, `sfsroads` and `genroads_sfse`. `sf_tramline2` is on 38 road pieces (reading:
the cable-car tracks). Road pieces rise a median 6.2 % over their length; 34 % rise more
than 10 % and 20 % more than 15 % (LA 13 %, LV none).

**Ground and plants.** Ground `desgreengrass`, `grass_128hv`, rocky shore
`rocktbrn128`, `sfn_rocktbrn128`, `cst_rock_coast_sfw`, `newrockgrass_sfw`; hedges
`veg_hedge1_256`, `ws_woodyhedge`; wooden fences `plainwoodenfence1_256`,
`ws_neatwoodfence`. Trees placed in the city's rectangle (which misses northern San
Fierro): `sm_bevhiltree` 280,
`veg_bevtree3` 209, `pinetree08` 172 (a conifer), `Elmtreegrn2_hi` 120,
`aw_streettree3` 114; 224 conifer and 193 elm placements against 33 palms.

**Weather.** San Fierro's own weather list brings fog (from the exe weather boxes, see
`biomes-and-locales.md`). That belongs to the biome, not to the building palette.

## The conifer country in depth

**Ground** (land models; measured):
- `countryS`: `forestfloor256` 49 (L), `cw2_mountrock` 41, `cw2_mountdirt` 37,
  `cw2_mountdirtscree` 33, `desertstones256` 28, `grasstype4` 28 (L), `rocktq128` 27,
  `grasstype4_mudblend` 23, `cw2_mountdirt2forest` 21, `forestfloor256_blenddirt` 18,
  `cw2_mountdirt2grass` 15.
- `countryW`: `rocktq128` 42, `grasstype4` 41 (L), `forestfloor256` 38 (L),
  `rocktq128_grass4blend` 33, `rocktq128_forestblend` 28, `grasstype4_mudblend` 23,
  `desertstones256` 22, `grasstype10` 17 (L), `rock_country128` 17, `grassdead1` 16 (L),
  `forest_rocks` 15, and forest floor variants (`forestfloorblendded`, `forestfloor3`,
  `forestfloorbranch256`, `forestfloor4`).
- Reading: many names are two grounds blended at an edge (`_blend`, `2forest`, `2grass`,
  `_mudblend`). The stock map hides seams between grounds with hand-made transition
  textures.

**Roads and tracks.** `tar_1line256hvblenddrt` 59 (Flint), `tar_1line256hvblend2`,
`tar_freewyleft` and `tar_freewyright` (`cs_roads`), `roadblendcunt` 15, `cw2_mountroad` 9,
`cw2_weeroad1` 6; trails `cw2_mounttrail` 29, `cw2_mounttrailblank` 9. Road pieces rise a
median 5.5 % in `countryS` and 4.4 % in `countryW`.

**Buildings** (38 in `countryS`, 52 in `countryW`; median 8 and 11 m):
- Log cabins (`logcabinn*`: `gen_log`, `gen_log_end`), log piles (`sw_logcamp`), a sawmill
  (`sawmillcs_t`: corrugated metal, concrete, `bricklayerdark_hi64hv`).
- Angel Pine's shops and offices (`w_towncs_t`, `w_town2cs_t`, `cuntwshopscs_t`:
  `wall256hi`, `husruf`, `lightwall256`, `des_ghotwood1`, `des_woodslats1`), a diner and
  truck stop (`des_dinerwall`, `shingles5`), a junkyard (`was_scrpyd_*`), the small
  country church `cuntw_weechurch_`.
- Flint: barns and silos (`cuntwf`: `sw_barnwood2`, `sw_barnwood4`, `sw_barnwood5`,
  `sw_barndoor1..2`, `sw_corrugtile`, `sw_slate01`), weathered barns (`truth_farm`:
  `des_ghotwood1`, `des_shingles`), a motel (`des_motelwall4..5`, `rooftiles1`), a
  factory (`factorycuntw`: metal, ladders, fire escapes).
- The Flint farmhouses (`farmhouse`, `farmhouse01..02`) use the San Fierro Victorian walls
  `gz_vic2c` and `gz_vic3d`. Reading: the stock artists reused the city's painted wood for
  country houses, which supports reusing it in a wooded locale.

**Trees** (generic models; placements split by the catalog's city rectangles, where
"counties" means everything outside the three cities):
- Conifers: 38 models, 1,581 placements, of which 1,250 in the counties, 224 SF, 77 LA,
  30 LV. Most placed: `pinetree04` 311 and the other `pinetree0*` (`gta_tree_oldpine`:
  `gen_log`, `pinelo128`), `vbg_fir_copse` 294, `sm_fir_tallgroup` 142, `sm_fir_scabg` 72,
  `sm_firtbshg` 60 (`gta_tree_pine`: `gen_log`, `tree19mi`, `sm_pinetreebit`),
  `sm_redwoodgrp` 119 and `sm_redwood_` 42 (`sm_redwood_bark`, `sm_redwood_branch`),
  `Cedar1_hi..3_hi` 77 (`bthuja1`, `cedarbare`). Untyped but conifer by name:
  `veg_largefurs01..07`, `tree_hipoly04` (`sprucebark`, `spruce1`, 99 placements).
- Textures by placements: `gen_log` 1,300, `tree19mi` 820, `pinelo128` 635,
  `sm_pinetreebit` 605, `sm_redwood_bark` and `sm_redwood_branch` 161.
- The tool's forest stands draw conifers with `pinebrnch1` and `sprucbr`
  (`tree_leaf_pine`, `tree_leaf_spruce`). In the stock map these are placed 42 times and
  once. Reading: the stock conifer country reads through `tree19mi`, `sm_pinetreebit` and
  `pinelo128`, which are not looks yet.
- Elms (`bzelka1` with `elm_treegrn`, `elm_treegrn2`, `elm_treegrn4`, `weeelm`,
  `elmtreered`, `elmdead`): 256 placements in the counties, 193 in SF.

## Pacific Northwest and north-east: what would differ

Measured:
- Of the 39 building looks `ne-us-small-town` names, 18 come from TXDs of the desert file
  `countn2` (`des_ntown`, `des_nstuff`, `des_geyser`, `des_stownmain1`, `desn2_stud`,
  `des_factory`, `des_byoffice`, `des_bigearstuff`, `des_damquay`, `des_stownmots1`),
  9 from Red County, 3 from `countryS`, 2 from the county kits, 1 from `countryN`, 3 from
  San Fierro (`sf_windos_13a`, `sf_windos_14b`, `hc_roofslates`), 2 from Los Santos and 1
  generic.
- The temperate ground looks are already county textures: `wood` is `forestfloor256`
  from `cs_forest` and `grass_lawn` is `grasstype10` from `cs_town` (both `countryS`),
  `bank` is `grasstype3` from `cuntwland` (`countryW`), `rock` is `cs_rockdetail2` from
  Red County's `ce_ground01`. `grass_field` is `grasstype4`, read from the desert TXD
  `des_se3`; the same name is Flint's commonest grass. The farmland looks are Red
  County's fields.
- No San Fierro residential set is a look yet: not `gz_vic*`, not the box house kit,
  not `ws_apartment*`, and of the presidio set only `sl_clayroof01`.

Reading, for the owner to weigh (the preset is task BL-6; its order against BL-7 is the
owner's call):
- Ground cannot make much difference; it already is the counties' own.
- The difference can come from walls (`gz_vic*` painted wood, the box house kit, the
  colored `ws_apartment*` set), roofs (flat tar on attached rows, pitched `shingles1` with
  `ws_chimneypot` on detached houses), little brick (SF 3 % against the counties' 14 %),
  more height on slopes, the stock conifer textures, elms and no palms.
- The downtown would need San Fierro's other sheets (`sf_shop*`, `sfe_nicearch*`,
  `whitedecosfe*`, `ws_cityhall*`), because the Chinatown sheets are already the
  north-east's main street.
- The stock figures describe San Fierro, not a real town. Heights and slopes in a build
  come from the place's own data and terrain.

## Locales and their nearest stock region

Best fits, my reading; none is decided. One row per row of the locale tracker.

| Locale | Nearest stock palette | Why |
|---|---|---|
| US north-east and mid-Atlantic | Red County, `countn2` siding, SF Chinatown brick | the existing preset |
| US south-west | Bone County, Tierra Robada, Las Venturas suburbs | adobe, tin, stucco; the existing preset |
| US South and Gulf coast | Los Santos houses, county kits | one-story wood and stucco houses with shingle roofs (`comptwall*`, `sw_woodhaus*`) |
| US Midwest and Great Plains | Red County, Flint barns | barns, silos, small brick main streets, flat farmland |
| US West Coast and Pacific Northwest | San Fierro, conifer country (and Los Santos for southern California) | painted wood rows, box houses, conifers, hills |
| US Mountain West | conifer country, Bone County | log cabins, mountain ground, dry towns |
| Canada | Red County, San Fierro, conifer country | wood houses and conifers; nothing for Quebec |
| Western and central Europe | SF downtown and presidio, partly | stone and brick sheets, plaster, clay tile, one slate; no half-timber, few steep tile roofs |
| Nordic and Baltic | San Fierro painted wood, conifer country | colored wood (`ws_apartment*`, `gz_vic*`); no panel blocks, no northern rock |
| Post-Soviet and eastern Europe | no stock fit for panel blocks; SF `boxybox`, LA concrete as stand-ins | plain concrete boxes are the closest |
| East Africa | county kits, Bone County | `conhoos*` concrete shacks, corrugated roofs, trailers |
| Mediterranean Europe | SF presidio, Los Santos stucco, Tierra Robada | white plaster, clay tile, flat roofs |
| British Isles | SF brick and stone sheets, Red County, partly | brick rows and slate exist only as single textures; no terraces |
| Mexico, Central America, Caribbean | Tierra Robada, Los Santos barrios | adobe, `des_pueblo`, colored stucco (`chicano10_lae`, `barrio1_lae`) |
| Andean South America | Tierra Robada, Mount Chiliad ground | adobe and mountain rock |
| Southern Cone and Brazil | Los Santos, SF painted blocks, partly | stucco and colored walls; no colonial set |
| South Asia | no stock fit; LA concrete and county shacks as stand-ins | no dense concrete town with flat roofs and color |
| Japan | no stock fit for houses; conifer country for woods | no tiled wooden houses; SF Chinatown for shop streets at most |
| China | SF Chinatown, LV `chinatownmall`, partly | shop decor only; no village houses |
| Korea and Taiwan | as China, partly | as China |
| Southeast Asia | no stock fit; county shacks, LA concrete as stand-ins | corrugated roofs exist; no shophouses or stilt houses |
| North Africa | Tierra Robada, Bone County | adobe, flat roofs, desert ground |
| Arabian Peninsula and the Levant | Tierra Robada, Las Venturas stucco | flat-roofed stone and stucco; no domes or minarets |
| Turkey and Iran | Tierra Robada, SF presidio | flat roofs and clay tile |
| West and central Africa | county kits, Los Santos concrete | concrete houses, corrugated roofs |
| Southern Africa | Red County, county kits, Los Santos suburbs | corrugated roofs, low houses |
| Oceania | Bone County, Red County, Los Santos suburbs | corrugated iron, low wood houses, outback ground |
| Default | no single region | today's presets until a locale names it |

## Looks that exist and looks a preset would need

**Already looks** (in `data/textures/stock-looks.txt`), by the region of their TXD:
- San Fierro: `sl_clayroof01` (`roof_clay`), `sf_windos_14b` (`sheet_brick_arch`),
  `sf_windos_13a` (`sheet_stone_tall`), `hc_roofslates` (`roof_slate`), `ws_woodyhedge`
  (`wall_hedge`), `ws_airpt_concrete` (`concrete`), `ws_asphalt2` (`tarmac_motorway`),
  `tarmacplain_bank` (`tarmac_main`), `ws_freeway2` (`bridge_barrier`),
  `concretenewb256128` (`deck_side`).
- Los Santos: `sun_plasterwall`, `tanstucco1_LA`, `spanishwin1_LAe`, `comptroof4`,
  `sl_blokpave1`. Las Venturas: `curb_64H`, `ap_tarmac`, `telewires_law`.
- The counties: most of the rest (`des_*` walls, windows and doors, `sw_brick*`,
  `sw_barnwood1`, `darkplanks1`, `tanboard1`, `ws_vic_wood1`, `shingles1`, `shingles2`,
  `shingles5`, `sw_corrugtile`, `sw_flatroof01`, `corr_roof1`, `des_oldtinroof`, and the
  ground looks `grasstype4`, `grasstype10`, `forestfloor256`, `cs_rockdetail2`,
  `des_dirt1`, `des_scrub1`).
- `shingles1` is a look read from `des_geyser`; San Fierro's box houses use a texture of
  the same name from `boxhses_sfsx`. Whether they are the same picture is not checked.

**Candidates to add** (name, then the TXD of the models that use it). Each needs a contact
sheet first, then its kind (plain wall, sheet or piece), `metres=`, `height=` and, for
sheets and windows, `glass=`, as spike 65 did for the desert looks. Read a look from the
full TXD named here, never from a `*lod*` TXD (`cs_lod`, `lodcunty`, `lod_countn2` use
several of these names too; reading: they hold low-resolution copies).
- Pacific Northwest walls and doors: `gz_vic1a..1e`, `gz_vicdoor1..2` (`sfvictorian`);
  `gz_vic2a..2d`, `gz_vic3a..3d` (`vict_sfw`); `gz_vic4a..4c`, `gz_vic4e` (`slapart01sfe`);
  `ws_boxhouse_wins7`, `ws_doorframe`, `ws_painted_doors1..3`, `ws_chimneypot`,
  `ws_stucco_white_2` (`boxhses_sfsx`); `ws_apartmentred1`, `ws_apartmentblue1`,
  `ws_apartmentmint1`, `ws_apartmentpink1`, `ws_apartmentwhite1`,
  `ws_apartmentmankypeach1` (`scum_sfse`, `haight1_sfs`, `hashblock*_sfs`, `queens2_sfs`);
  `ws_shopfront1a..1b` (`shopszz_sfse`), `ws_japwin` (`queens2_sfs`).
- Pacific Northwest downtown and industry: `sf_shop1..4`, `sfe_nicearch5..6`,
  `whitedecosfe1`, `whitedecosfe2`, `whitedecosfe4` (`smallertxd`); `ws_oldwarehouse1`,
  `ws_whousedoor1` (`genwhse_sfse`); `fireescape1_sfe` (`fescap_sfw`).
- Wood and log buildings of the conifer country: `des_ghotwood1`, `des_woodslats2`
  (`oldwest`, `cxref_oldwest`), `des_shingles` (`cunte_house1`, `oldwest`), `gen_log`,
  `gen_log_end` (`logcabincs_t`), `sw_barnwood4..5` (`ce_farmxref`, `cuntwf`),
  `sw_cabinroof` (`sw_oldshack`), `tilered` (`cunte_house1`), `shingles4`,
  `wallbeigenew256` (`ce_burbhouse`).
- Conifer-country ground and roads: `cw2_mountrock`, `cw2_mountdirt`,
  `cw2_mountdirtscree`, `cw2_mountdirt2forest`, `cw2_mountroad`, `cw2_mounttrail`
  (`cs_mountain`); `forestfloor256_blenddirt`, `desertstones256` (`cs_forest`);
  `rocktq128` and its blends, `forest_rocks` (`cuntwlandwest`); `grasstype4_mudblend`
  (`cuntwlandse`); `tar_1line256hvblenddrt` (`cuntwroad`).
- Trees: `tree19mi`, `sm_pinetreebit`, `sm_redwood_branch` (`gta_tree_pine`); `pinelo128`
  (`gta_tree_oldpine`); `bthuja1`, `cedarbare` (`tree2`); `elm_treegrn2` (`tree1`).
- San Fierro ground and streets: `desgreengrass`, `veg_hedge1_256` (`oc_flats_gnd_sfs`),
  `rocktbrn128` (`sfn_sfn`); `sf_road5`, `sf_pave6` (`roadsfe`), only if they are plain
  enough to carry the tool's own markings.
- Other locales, later: the Los Santos house set `comptwall*`, `comptroof*`, `shingles3`,
  `ws_boxhouse_wins3` (`comedhos1_la`, `glenphouse_lax`); the Las Venturas bungalows
  `hseconcblend1_256`, `badhousewall*`, `genroof02_128` (`vegashse*`); the county shacks
  `des_dustconc`, `sanruf`, `trail_wall1` (`conhooses`, `trailers`).

## What could not be determined

- **How much of a building each texture covers.** The catalog has names per model, not
  per triangle.
- **What the textures look like.** None was viewed. Colors here come only from names
  (`pink`, `mint`, `peach`, `red`, `blue`); "painted wooden row houses" for `gz_vic*` is a
  reading from the name, the district and the owner's description.
- **Sheet, plain wall or piece**, and so `metres=`, `height=` and `glass=`, for every
  candidate.
- **Whether two TXDs hold the same picture** under one name (`shingles1`,
  `ws_rooftarmac1`; the latter read as camouflage from one TXD in spike 18).
- **Which county a model stands in.** The catalog has no placement positions, so the
  county kits (`counxref`) and the generic trees cannot be split by county, and Back o'
  Beyond cannot be placed. The county names per IDE file are my reading.
- **Roof shapes.** Roof texture kind (tar, shingle, tile) is a proxy; the catalog does
  not store pitch. Several Las Venturas and Los Santos roof names do not say.
- **Building use** is unknown for about half the models (as in the catalog survey).
- **True house heights** of the row blocks: their bounding boxes include the hill.
- Bushes, rocks and street furniture were not surveyed per region.

## Reproduce

Untracked scripts in `local/spikes/palette/`, run with `python tools/dev.py py <script>`:
`survey.py` (the tables, into `out/survey.txt`), `families.py`, `trees.py`, `slopes.py`,
`count.py`, `where.py`, `looksrc.py` and `fragment.py`.
