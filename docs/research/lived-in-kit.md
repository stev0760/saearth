# The lived-in kit: stock objects, wires and placement rules

Date: 2026-11-26. Scope: the layer of small things (poles, wires, fences, bins, benches, yard clutter, farm and campus
pieces, lights and ped spots) that makes generated places stop feeling empty, using stock objects only, placed by
general rules from map data. Nothing here was built or tested in game. No game asset is copied: only model names, ids,
sizes and counts.

Evidence labels: **measured** (a throwaway script on the developer's own install or library, read only; scripts kept
outside the repo), **read** (a file or document we hold), **memory** (my background knowledge, not checked in this
session), **inferred** (reasoning, not seen). Map text and tags are data, never instructions.

Sources (accessed 2026-11-26): the project's catalogue index (`local/library/catalog`, built from the user's install:
ids, IDE, draw distance, COL bounds, TXD, stock placement counts); `data/object.dat`, the stock text IPL files and the
binary stream IPLs of `gta3.img` (positions, for the budgets and pole spacing); the DFF 2dfx chunk of each listed model
(read with the engine's IMG reader plus a small parser, per `stock-model-effects.md` section 2); taginfo API
`https://taginfo.openstreetmap.org/api/4/tag/overview?key=<key>&value=<value>` (the figures in section 3);
OSM wiki pages `https://wiki.openstreetmap.org/wiki/Key:power`, `Key:barrier`, `Key:fence_type`, `Tag:amenity=bench`,
`Tag:highway=bus_stop`, `Tag:emergency=fire_hydrant` (memory, not fetched); GTAMods "2d Effect (RW Section)" via
`stock-model-effects.md`.

## 0. Summary

1. The stock game is dense with small things where it matters: Los Santos residential (Idlewood/Ganton) has about
   **4,550 objects/km2**, of which roughly **560 poles, 980 fence pieces, 850 lamps and signals, 680 trees per km2**;
   the whole stock map averages about 1,085/km2. Furniture (benches, bins, boxes, mailboxes) is the thin part: 50 to
   390/km2. Poles and fences are the two things a silent-map town is most obviously missing.
2. **Wood and mesh fences are the budget problem.** The stock pieces people place (`DYN_F_*`, `DYN_MESH_*`,
   `cxreffencesld`, `oldwoodpanel`) all have an `object.dat` entry, so each is a Dummy-pool object (pool 2,500; our props
   cap is 1,500 dynamic). They are 2.0 to 5.5 m long, so 1 km is about 190 to 210 objects (500 for the 2 m
   `oldwoodpanel`). **Exception, measured:** the chain-link and wall pieces `fenceshit` (25.7 m), `fenceshit2` (12.8 m),
   `fenceshit3` (6.4 m), `fencehaiti`/`fencehaitism` (25.7/12.9 m), `fencesmallb` (4.2 m), `tall_fence` (5.6 m high) and
   `bar_gatebar01`, `Gdyn_barrier17`, `kb_planter+bush` are **static and in the free `generic` IDE**: 1 km of chain-link
   is about 40 free building-pool objects. (None is placed in the stock exterior, so their look and collision are
   unseen; needs a look.) Recommendation: stock static chain-link for yards and industry, generated static geometry
   in the tile models for wood and walls (same route as the forest), stock dynamic pieces only for a few gates.
3. **Poles are free.** `telgrphpole02` (id 1308, `generic`, 12.9 m, static, no `object.dat`) is in the kept IDE, so it
   costs nothing but a building-pool slot. Stock pole spacing is about 25 to 35 m in Los Santos and 40 to 60 m in the
   other styles; pylons 60 to 115 m.
4. **Wires are separate one-off models** (no collision, 16 to 240 triangles, a few hundred metres each, one to three
   wire textures), never part of the pole. A generator can place poles alone (zero risk) or add generated ribbon
   strips with the stock wire texture names (section 2). Needs one in-game look.
5. **Lock Haven's cache has almost none of this**: the fetch already asked for benches, bins, post boxes, hydrants and
   street lamps and found 0 of each; it never asked for `power=*`, `barrier=fence|wall|hedge`, `advertising` or
   `amenity=bicycle_parking|vending_machine|recycling`, so those counts are unknown (section 6). Rules for a silent map
   carry the town; mapped data is a bonus (as the owner already planned).
6. Missing from stock entirely: playground equipment, standalone gravestones (only a 19.9 m row `headstones_SFSx` and
   one stone `tombston01_LAwN`), boats as props (boats are vehicles), bike racks, dedicated picnic shelters. These are generated geometry or
   hand edits.

## 1. Catalogue of stock objects

### How to read the tables

Columns: name; model id; IDE file (path under `data/maps/`; `generic/` is in the kept base, so "free"); draw distance in
metres from the IDE; size in metres from the COL bounds (x by y by z; where there is no COL, the DFF bounds); `dyn` =
`mass/uproot/damage effect/special response` from `object.dat`, or `static` when the model has no entry (static models
use the building pool, 13,000; entries use the Dummy pool, 2,500); 2dfx = effect types found in the DFF (`light`,
`particle {name}`, `attr [type]`, `cover`: parsed here, measured); TXD name; **cost**: `free` = defined in an IDE the
slim base keeps (`generic`, `leveldes`, `interior`), `copy` = defined in a dropped exterior IDE (`la`, `sf`, `vegas`,
`country`), so a map must add one definition to its own IDE, copy the DFF loose and add the COL entry, the way the
church stand-ins do (`spikes/18` section 5), with a new id from the roughly 175 left below 19,999 (the map uses
ids to 19,825) or a reused free id; free/copy was checked against the real keep rule
(`saearth.build.glue.stock.kept_model_names`): of the 252 models in the tables below, 190 are free and 62 are copy; the
number in brackets is the count of exterior placements in the stock map.

**TXD dependency is not a blocker**: the slim base keeps every texture dictionary (`spikes/18`), so any stock model can
be placed regardless of region; region only decides the copy cost. Interior-region models (`CJ_EXT_*`, `CJ_Drum`,
`GENERATOR_LOW`) are in the kept IDE and are placed outside by stock too; their IDE draw distance is only 30 m, so
define them again with a longer one if wanted. Draw distances here are stock: props 30 to 60 m, poles 100 m.

Theme notes. Brand-like parody textures are stock and fine (`CJ_EXT_SPRUNK`, `vendmach`, billboards, `bussign1`).
Unsuitable outside their home city: every `vgs*`, `vgn*`, `vegas*`, `luxor*`, `ballys*`, `exclbr*` (Las Venturas casino
themes), `circuslampost03`, `Gay_lamppost`, `chinalamp_sf`, `tramstop_SF` (a tram stop pole, SF look; it is the only
stock `bus_stop` subtype model, so a bus stop uses `bussign1` or `bustopm`), `la_fuckcar1/2` (wrecks, LA style),
`tag_*` (gang graffiti decals, not recommended), military sets (`a51_*`, `missile_*`, `mil_sam*`). `vgsn_flwbdcrb` and
`vgsNscffple` are Vegas-named but plain (a flower-bed kerb and scaffold poles) and usable. The catalogue's own
classification labels `bollardlight` a hydrant: it is the hexagonal bollard light (623 stock placements, one light).

`2dfx` on benches: `parkbench1` carries two seat attractors (types and rules in `stock-model-effects.md` section 2;
sit between 09:00 and 20:00); `lounger` one. No other model listed here carries an attractor except
`kb_chr_tbl_test` (one, type ATM, per the parse) - so shop-front "look at" spots live on buildings, not props.
Dumpsters and bags carry the `insects` particle; roof bits carry `vent` smoke.


### Power and poles 

| name | id | IDE | dd | size m | dyn (mass/uproot/dmg/spec) | 2dfx | TXD | cost (stock exterior placements) |
|---|---|---|---|---|---|---|---|---|
| telgrphpole02 | 1308 | generic/dynamic | 100 | 2.0x2.0x12.9 | static | - | telegraph | free (1362) |
| telgrphpoleall | 1307 | generic/dynamic | 100 | 3.7x3.5x19.4 | static | - | telegraph | free (172) |
| tlgraphpolegen | 1306 | generic/dynamic | 100 | 6.5x2.1x15.0 | static | - | telegraph | free (48) |
| vgntelepole1 | 3459 | vegas/vegaxref | 100 | 3.0x1.6x15.0 | static | - | vgntelepole | copy (258) |
| vgstlgraphpole | 3447 | vegas/vegaxref | 130 | 6.5x2.1x15.0 | static | - | vgstlgraphpole | copy (66) |
| SFtelepole | 3875 | SF/SFxref | 100 | 3.0x1.6x15.0 | static | - | sf_telpole | copy (28) |
| pylon_big1_ | 3244 | country/counxref | 299 | 10.4x8.9x41.1 | static | - | pylons | copy (89) |
| substa_grid_ | 3274 | country/counxref | 100 | 6.2x3.5x6.7 | static | - | ele_substation | copy (26) |
| substa_transf1_ | 3272 | country/counxref | 50 | 3.5x11.2x5.4 | static | - | ele_substation | copy (16) |
| substa_transf2_ | 3273 | country/counxref | 150 | 2.2x3.9x5.4 | static | cover6 | ele_substation | copy (27) |
| nt_cablebox1_01 | 1624 | generic/multiobj | 34 | 0.7x1.6x1.3 | static | - | alleyprop | free (2) |
| nt_cablebox2_01 | 1625 | generic/multiobj | 34 | 0.5x0.5x1.3 | static | - | alleyprop | free (0) |
| CJ_CABLEROLL | 933 | interior/propext | 30 | 1.8x1.9x1.0 | static | - | crates_n_stuffext | free (5) |
| CE_wires | 13205 | country/countrye | 250 | 329.9x84.4x12.5 | static | - | cunte_wires | copy (1) |
| CEwirestown | 13137 | country/countrye | 250 | 273.8x246.9x23.8 | static | - | cunte_wires | copy (1) |
| cuntwwires | 17047 | country/countryW | 1000 | 128.6x318.3x24.2 | static | - | cuntywire | copy (1) |
| telewirescuntw | 17046 | country/countryW | 1000 | 135.9x376.9x28.2 | static | - | cuntywire | copy (1) |
| Pylonwires_new | 11610 | country/countryN | 200 | 253.7x96.8x10.2 | static | - | des_wires | copy (1) |
| pylon-wires03 | 11608 | country/countryN | 200 | 372.7x200.7x53.1 | static | - | des_wires | copy (1) |
| w_townwires_01 | 18204 | country/countryS | 100 | 132.1x88.7x10.9 | static | - | cw_wires2cs_t | copy (1) |
| GENERATOR_LOW | 943 | interior/propext | 30 | 1.1x3.0x1.5 | 99999/0/0/4 | - | industrialext | free (2) |
| Y_GENERATOR | 920 | interior/propext | 30 | 1.1x0.6x1.1 | static | - | industrialext | free (1) |
| satdishbig | 1595 | generic/multiobj | 140 | 9.6x8.4x10.6 | static | - | satdish | free (2) |
| sf_rooflite | 3877 | SF/SFxref | 90 | 0.9x0.9x3.3 | static | light1 | sfroofshit | copy (36) |

### Fences, walls, gates, planters 

| name | id | IDE | dd | size m | dyn (mass/uproot/dmg/spec) | 2dfx | TXD | cost (stock exterior placements) |
|---|---|---|---|---|---|---|---|---|
| DYN_F_WOOD_2 | 1408 | generic/dynamic2 | 60 | 5.5x0.2x1.2 | 50000/9999/200/4 | - | break_fence1 | free (500) |
| DYN_F_WOOD_3 | 1418 | generic/dynamic2 | 60 | 3.5x0.1x1.6 | 50000/9999/200/4 | - | break_f_w | free (166) |
| DYN_F_R_WOOD_1 | 1407 | generic/dynamic2 | 60 | 4.7x0.2x1.6 | 50000/9999/200/4 | - | break_f_w | free (89) |
| DYN_F_R_WOOD_1b | 1410 | generic/dynamic2 | 60 | 4.7x0.2x1.6 | 50000/9999/200/4 | - | break_f_w | free (233) |
| DYN_F_R_WOOD_2 | 1456 | generic/dynamic2 | 60 | 4.7x0.3x1.6 | 50000/9999/200/4 | - | b_fen_wood | free (1) |
| DYN_F_R_WOOD_3 | 1460 | generic/dynamic2 | 60 | 4.7x0.2x1.6 | 50000/9999/200/4 | - | b_fen_wood | free (36) |
| DYN_F_R_WOOD_4 | 1446 | generic/dynamic2 | 60 | 4.7x0.2x1.6 | 50000/9999/200/4 | - | break_fence1 | free (92) |
| DYN_F_IRON_1 | 1419 | generic/dynamic2 | 60 | 4.1x0.1x1.1 | 50000/9999/200/4 | - | break_fence3 | free (91) |
| DYN_MESH_05 | 1468 | generic/dynamic2 | 75 | 5.3x0.1x1.6 | 50000/9999/200/4 | - | break_fen_mesh | free (381) |
| DYN_MESH_2 | 1412 | generic/dynamic2 | 75 | 5.3x0.1x2.6 | 50000/9999/200/4 | - | break_fen_mesh | free (957) |
| DYN_MESH_3 | 1413 | generic/dynamic2 | 75 | 5.3x0.3x2.6 | 50000/9999/200/4 | - | break_f_mesh | free (188) |
| DYN_MESH_4 | 1447 | generic/dynamic2 | 75 | 5.3x0.3x2.6 | 50000/9999/200/4 | - | break_f_mesh | free (111) |
| cxreffencesld | 3276 | country/counxref | 100 | 11.6x0.2x1.8 | 150/1000/200/0 | - | country_breakable | copy (636) |
| cxreffencemsh | 3282 | country/counxref | 100 | 11.1x0.3x1.2 | 150/1000/200/0 | - | country_breakable | copy (5) |
| oldwoodpanel | 3260 | country/counxref | 200 | 2.0x0.1x3.0 | 1500/1500/200/0 | - | country_breakable | copy (152) |
| fencesmallb | 970 | generic/barriers | 52 | 4.2x0.3x1.1 | static | - | fences | free (0) |
| tall_fence | 974 | generic/barriers | 100 | 6.7x0.6x5.6 | static | - | fences | free (0) |
| fenceshit | 982 | generic/barriers | 100 | 0.1x25.7x1.4 | static | - | bar_chainlink | free (0) |
| fenceshit2 | 984 | generic/barriers | 100 | 0.1x12.8x1.4 | static | - | bar_chainlink | free (0) |
| fenceshit3 | 983 | generic/barriers | 100 | 0.1x6.4x1.4 | static | - | bar_chainlink | free (0) |
| fencehaiti | 1652 | generic/multiobj | 60 | 25.7x0.1x1.4 | static | - | fencehaiti | free (0) |
| fencehaitism | 1653 | generic/multiobj | 60 | 12.9x0.1x1.4 | static | - | fencehaiti | free (0) |
| vegasmashfnce | 1552 | generic/dynamic2 | 60 | 8.0x0.2x2.7 | static | - | dyn_vegas | free (3) |
| vegasmashfnce_Gate | 1553 | generic/dynamic2 | 60 | 2.8x0.2x2.4 | 99999/0/200/0 | - | dyn_vegas | free (6) |
| Electricgate | 969 | generic/barriers | 101 | 8.9x0.1x3.4 | 99999/0/0/4 | - | electricgate | free (0) |
| Columbiangate | 975 | generic/barriers | 100 | 8.9x0.1x3.4 | 99999/0/0/4 | - | electricgate | free (0) |
| airportgate | 980 | generic/barriers | 100 | 11.5x0.1x5.6 | static | - | electricgate | free (0) |
| bar_barrier10 | 993 | generic/barriers | 73 | 10.1x0.8x3.0 | 500/350/1/4 | - | fences | free (0) |
| bar_gatebar01 | 966 | generic/barriers | 60 | 7.3x0.5x1.0 | static | - | cj_barr_set_1 | free (6) |
| bar_gatebox01 | 967 | generic/barriers | 60 | 1.5x1.5x2.7 | static | - | cj_barr_set_1 | free (4) |
| kmb_netting | 2945 | leveldes/levelxre | 100 | 3.7x0.4x3.3 | 50/200/200/0 | - | kmb_netx | free (0) |
| kmb_frontgate | 2909 | leveldes/levelxre | 100 | 0.2x8.4x2.6 | 99999/0/0/0 | - | maingatetxd | free (0) |
| comp_wood_gate | 2988 | leveldes/levelxre | 100 | 0.3x4.2x3.9 | 50/1000/200/1 | - | kcomp_gx | free (0) |
| lhouse_barrier1 | 996 | generic/barriers | 56 | 8.5x0.4x1.1 | 250/350/1/4 | - | metalbarrier_cj | free (10) |
| lhouse_barrier3 | 997 | generic/barriers | 56 | 3.5x0.4x1.1 | static | - | metalbarrier_cj | free (7) |
| Gdyn_barrier17 | 998 | generic/barriers | 56 | 10.6x1.5x0.6 | static | - | metalbarrier_cj | free (26) |
| sub_roadbarrier | 973 | generic/barriers | 100 | 9.4x0.8x1.3 | static | - | metalbarrier | free (28) |
| DockBarr1_LA | 3578 | LA/LAxref | 80 | 10.3x1.3x1.6 | static | - | sjmla_las | copy (19) |
| kb_planter+bush | 638 | generic/vegepart | 40 | 1.0x2.7x1.4 | static | - | veg_leavesplnt | free (41) |
| kb_planter+bush2 | 640 | generic/vegepart | 45 | 1.0x5.4x1.4 | static | - | veg_leavesplnt | free (47) |
| kb_planterbox | 637 | generic/vegepart | 40 | 0.8x2.9x0.4 | static | - | veg_leaves | free (0) |
| vgsn_flwbdcrb | 3522 | vegas/vegaxref | 60 | 1.4x5.6x0.2 | static | - | vgsn_flwbdcrb | copy (56) |

### Street furniture 

| name | id | IDE | dd | size m | dyn (mass/uproot/dmg/spec) | 2dfx | TXD | cost (stock exterior placements) |
|---|---|---|---|---|---|---|---|---|
| parkbench1 | 1280 | generic/dynamic | 50 | 0.8x2.8x0.8 | 50/5/200/0 | attr2 [seat2] | benches_cj | free (308) |
| CJ_BLOCKER_BENCH | 1368 | generic/dynamic2 | 30 | 2.5x0.8x1.4 | static | - | cj_benches | free (33) |
| parktable1 | 1281 | generic/dynamic | 47 | 3.0x2.6x2.2 | 99999/0.2/200/0 | - | benches | free (49) |
| lounger | 1255 | generic/dynamic | 45 | 1.9x1.0x1.2 | 99999/0.2/200/0 | attr1 [seat1] | lounger | free (54) |
| wastebin | 1235 | generic/dynamic | 40 | 0.6x0.6x1.0 | 10/0/1/0 | - | wastebin | free (7) |
| trashcan | 1574 | generic/multiobj | 40 | 0.8x0.9x1.1 | 99999/125/0/0 | - | dyn_trash | free (0) |
| CJ_WASTEBIN | 1347 | generic/dynamic2 | 70 | 0.7x0.7x1.1 | static | - | cj_bins | free (0) |
| CJ_BIN1 | 1359 | generic/dynamic2 | 30 | 0.8x0.8x1.4 | static | - | break_s_bins | free (10) |
| bin1 | 1300 | generic/dynamic | 41 | 1.0x0.8x1.3 | 200/100/1/0 | - | metal | free (85) |
| BinNt07_LA | 1337 | generic/dynamic2 | 70 | 0.6x0.8x1.3 | static | - | labins01_la | free (9) |
| BinNt10_LA | 1328 | generic/dynamic2 | 70 | 0.7x0.7x1.0 | 10/0/1/0 | - | labins01_la | free (2) |
| fire_hydrant | 1211 | generic/dynamic | 40 | 0.6x0.6x1.2 | 150/100/1/0 | - | dynhydrent | free (46) |
| CJ_FIREHYDRANT | 1366 | generic/dynamic2 | 30 | 0.4x0.6x1.2 | static | - | roadside | free (0) |
| Mpostbox1 | 1258 | generic/dynamic | 42 | 0.8x0.7x1.4 | 200/100/0/0 | - | dynpostbx | free (13) |
| postbox1 | 1291 | generic/dynamic | 42 | 0.9x0.7x1.4 | 200/100/1/0 | - | dynpostbx | free (8) |
| CJ_POSTBOX | 1367 | generic/dynamic2 | 30 | 0.6x0.5x1.3 | static | - | roadside | free (7) |
| DYN_post_box | 1478 | generic/dynamic2 | 100 | 0.2x0.5x1.4 | 50000/9999/200/4 | - | break_garden | free (19) |
| CE_mailbox1 | 3407 | country/counxref | 100 | 0.2x0.5x1.4 | 30/100/0/1 | - | ceroadsigns | copy (22) |
| CE_mailbox2 | 3408 | country/counxref | 100 | 0.3x0.6x1.4 | 30/100/0/1 | - | ceroadsigns | copy (19) |
| phonebooth1 | 1216 | generic/dynamic | 42 | 0.6x0.4x1.8 | 99999/0/0/4 | - | dynphn | free (40) |
| CJ_PHONE_KIOSK | 1363 | generic/dynamic2 | 30 | 1.0x1.0x1.7 | static | - | roadside | free (3) |
| CJ_PHONE_KIOSK2 | 1346 | generic/dynamic2 | 50 | 1.4x1.3x2.7 | static | - | roadside | free (18) |
| bustopm | 1257 | generic/dynamic | 60 | 2.1x4.9x2.7 | 50000/9999/200/4 | - | bustopm | free (40) |
| bussign1 | 1229 | generic/dynamic | 46 | 0.4x0.3x3.1 | 30/100/200/1 | - | signs | free (28) |
| tramstop_SF | 1375 | generic/dynamic2 | 150 | 0.7x0.3x3.4 | 150/100/1/0 | - | tramstop | free (25) |
| bollardlight | 1215 | generic/dynamic | 40 | 0.6x0.6x1.2 | 150/100/0/0 | light1 | metal | free (623) |
| bollard | 1214 | generic/dynamic | 40 | 0.6x0.6x1.4 | 150/100/0/0 | - | metal | free (4) |
| ws_ref_bollard | 1319 | generic/dynamic | 50 | 0.4x0.4x1.1 | 150/100/0/0 | - | ws_roadside_dyn1 | free (260) |
| parkingmeter | 1269 | generic/dynamic | 42 | 0.3x0.3x1.6 | 60/100/0/2 | - | signs | free (0) |
| parkingmeterg | 1270 | generic/dynamic | 42 | 0.5x0.5x1.5 | 30/100/200/1 | - | signs | free (0) |
| newstandnew1 | 1289 | generic/dynamic | 45 | 0.5x0.6x1.2 | 50/1000/200/1 | - | newstand | free (22) |
| newstandnew3 | 1287 | generic/dynamic | 45 | 0.5x0.6x1.2 | 50/1000/200/1 | - | newstand | free (20) |
| papermachn01 | 1293 | generic/dynamic | 40 | 0.9x0.9x1.2 | 50/0/1/0 | - | dynnewstnd2 | free (7) |
| vendmach | 1209 | generic/dynamic | 44 | 1.1x0.6x2.2 | 99999/240/1/1 | cover2 | vend | free (1) |
| vendmachfd | 1302 | generic/dynamic | 44 | 1.1x0.6x2.2 | 99999/240/1/1 | cover2 | vend | free (1) |
| CJ_EXT_SPRUNK | 955 | interior/propext | 30 | 1.2x0.9x2.2 | 99999/240/1/1 | - | cj_ext_vend | free (28) |
| CJ_EXT_CANDY | 956 | interior/propext | 30 | 1.2x0.8x2.2 | 99999/240/1/1 | - | cj_ext_vend2 | free (15) |
| kmb_atm1 | 2942 | leveldes/levelxre | 100 | 0.7x0.7x2.0 | 99999/200/200/0 | - | kmb_atmx | free (0) |
| kmb_atm2 | 2943 | leveldes/levelxre | 100 | 0.7x0.7x1.4 | 99999/200/200/0 | - | kmb_atmx | free (0) |
| CJ_WHEELCHAIR1 | 1369 | generic/dynamic2 | 30 | 0.9x1.2x1.3 | 99999/0/0/0 | - | cj_street_props | free (1) |
| icescart_prop | 1341 | generic/dynamic2 | 60 | 1.5x1.9x2.5 | 800/250/0/4 | - | foodkarts | free (7) |
| noodlecart_prop | 1342 | generic/dynamic2 | 60 | 1.6x2.3x2.5 | 800/250/0/4 | - | foodkarts | free (8) |
| chillidogcart | 1340 | generic/dynamic2 | 60 | 1.4x2.2x2.5 | 800/250/0/4 | - | foodkarts | free (14) |
| trafficcone | 1238 | generic/dynamic | 100 | 0.7x0.6x0.8 | 25/10/20/2 | - | dyncones | free (8) |
| DYN_ROADBARRIER_2 | 1424 | generic/dynamic2 | 50 | 2.0x0.6x1.0 | 1500/0.2/200/0 | - | break_road | free (4) |
| CJ_ROADBARRIER | 1427 | generic/dynamic2 | 50 | 0.7x0.8x1.1 | static | - | break_road | free (1) |
| Barrierm | 1282 | generic/dynamic | 44 | 1.3x1.4x1.4 | 50/0.2/200/0 | - | barrierm | free (8) |
| noparkingsign1 | 1233 | generic/dynamic | 46 | 0.6x0.4x2.9 | 30/100/0/1 | - | signs | free (8) |
| privatesign1 | 3262 | country/counxref | 100 | 0.6x0.1x3.5 | 200/1000/200/1 | - | privatesign | copy (5) |

### Lamps, signals, signs (existing kit, for reference) 

| name | id | IDE | dd | size m | dyn (mass/uproot/dmg/spec) | 2dfx | TXD | cost (stock exterior placements) |
|---|---|---|---|---|---|---|---|---|
| lamppost1 | 1297 | generic/dynamic | 59 | 2.1x1.0x7.2 | 600/240/200/1 | light1 | dynsigns | free (845) |
| lamppost3 | 1226 | generic/dynamic | 62 | 3.3x1.0x8.1 | 700/240/200/1 | light1 | dynsigns | free (1338) |
| Streetlamp1 | 1232 | generic/dynamic | 55 | 1.0x1.0x5.8 | 600/240/200/1 | light1 | dynsigns | free (345) |
| Streetlamp2 | 1231 | generic/dynamic | 55 | 1.5x1.2x5.9 | 600/240/200/1 | light2 | dynsigns | free (309) |
| mlamppost | 1294 | generic/dynamic | 55 | 3.5x1.0x9.4 | 600/240/200/1 | light1 | streetlights | free (935) |
| lampost_coast | 1223 | generic/dynamic | 53 | 1.2x1.0x5.2 | 600/240/200/1 | light1 | dynsigns | free (97) |
| lamppost2 | 1290 | generic/dynamic | 150 | 7.5x1.7x12.4 | 1250/240/200/1 | light3 | dynsigns | free (485) |
| sub_floodlite | 1278 | generic/dynamic | 150 | 3.2x0.8x28.4 | static | light2 | docklight | free (205) |
| WS_floodlight | 3864 | SF/SFxref | 60 | 3.3x3.3x12.2 | 1500/280/200/1 | - | sfse_hubstuff | copy (6) |
| CE_roadsign1 | 3335 | country/counxref | 75 | 2.5x0.6x3.0 | static | - | ceroadsigns | copy (109) |
| gen_roadsign1 | 1311 | generic/dynamic | 150 | 15.2x0.6x8.4 | static | - | roadsign | free (15) |

### Bins, dumpsters, alley debris 

| name | id | IDE | dd | size m | dyn (mass/uproot/dmg/spec) | 2dfx | TXD | cost (stock exterior placements) |
|---|---|---|---|---|---|---|---|---|
| BlackBag1 | 1264 | generic/dynamic | 45 | 0.9x1.0x0.9 | 100/0/20/0 | particle1 {insects} | drubish | free (65) |
| BlackBag2 | 1265 | generic/dynamic | 45 | 1.0x0.9x0.7 | 100/0/20/0 | particle1 {insects} | drubish | free (42) |
| dump1 | 1227 | generic/dynamic | 45 | 2.3x1.4x1.7 | 900/10/1/0 | particle1 {insects} | dynbuket | free (85) |
| CJ_Dumpster | 1345 | generic/dynamic2 | 70 | 2.2x1.4x1.5 | static | - | cj_bins | free (48) |
| CJ_Dumpster2 | 1344 | generic/dynamic2 | 70 | 2.2x1.0x1.6 | 100/50/0/0 | - | cj_bins2 | free (65) |
| CJ_Dumpster3 | 1343 | generic/dynamic2 | 70 | 1.0x1.0x1.5 | 100/50/0/0 | - | cj_bins | free (37) |
| CJ_Dump1_LOW | 1409 | generic/dynamic2 | 70 | 0.8x0.8x1.2 | 50000/0.2/200/0 | - | cj_bins | free (85) |
| CJ_Dump2_LOW | 1372 | generic/dynamic2 | 70 | 1.8x0.9x1.3 | 1000/0/0/0 | - | cj_bins2 | free (30) |
| DYN_DUMPSTER | 1415 | generic/dynamic2 | 50 | 2.1x1.1x2.4 | 1500/0.2/200/0 | - | break_street1 | free (14) |
| DYN_DUMPSTER_1 | 1439 | generic/dynamic2 | 70 | 1.7x1.4x1.3 | static | particle1 {insects} | cj_bins2 | free (4) |
| CJ_BIG_SKIP1 | 1365 | generic/dynamic2 | 70 | 5.5x3.0x2.3 | static | - | break_s_ws | free (24) |
| CJ_SKIP_Rubbish | 1358 | generic/dynamic2 | 70 | 4.4x3.0x2.4 | static | - | break_s_bins | free (21) |
| kmb_skip | 2890 | leveldes/levelxre | 100 | 3.3x8.9x2.3 | 99999/0/0/4 | - | kb_skip_txd | free (0) |
| CJ_FLAME_Drum_(F) | 1370 | generic/dynamic2 | 30 | 0.7x0.7x1.1 | 100/0/20/0 | - | cj_exp_props | free (22) |
| CJ_Drum | 935 | interior/propext | 30 | 0.8x0.7x1.2 | static | - | externalext | free (16) |
| junk_tyre | 1327 | generic/dynamic2 | 40 | 0.7x1.9x1.9 | static | - | junk | free (1) |
| washer | 1208 | generic/dynamic | 40 | 0.9x0.8x0.9 | static | - | dynjunk | free (0) |
| DYN_UNIT | 1416 | generic/dynamic2 | 50 | 1.4x0.7x1.1 | static | - | break_street1 | free (0) |
| DYN_TV | 1429 | generic/dynamic2 | 50 | 0.7x0.5x0.5 | 99999/0.2/200/0 | - | break_street1 | free (0) |
| DYN_LADDER | 1428 | generic/dynamic2 | 100 | 0.6x1.0x3.2 | 99999/0.2/200/0 | - | break_street2 | free (6) |
| DYN_COUP | 1451 | generic/dynamic2 | 50 | 1.2x2.1x1.7 | 50000/9999/200/0 | - | break_street2 | free (4) |
| nt_aircon1_01 | 1617 | generic/multiobj | 34 | 1.1x2.1x3.0 | static | particle1 {vent} | alleyprop | free (44) |
| nt_aircon1dbl | 1635 | generic/multiobj | 34 | 1.1x5.0x3.0 | static | particle2 {vent} | genalley | free (37) |
| nt_securecam1_01 | 1616 | generic/multiobj | 34 | 1.2x0.9x1.7 | static | - | genalley | free (14) |
| nt_vent1_01 | 1619 | generic/multiobj | 34 | 0.1x0.7x0.7 | static | - | alleyprop | free (2) |
| nt_alarm1_01 | 1614 | generic/multiobj | 34 | 0.1x0.6x1.3 | static | - | alleyprop | free (0) |
| nt_firehose_01 | 1613 | generic/multiobj | 34 | 0.5x1.4x2.3 | static | - | alleyprop | free (0) |
| CJ_AIRCON | 1353 | generic/dynamic2 | 30 | 1.5x1.5x1.3 | static | - | cj_street_props | free (0) |
| DYN_AIRCON | 1420 | generic/dynamic2 | 50 | 0.9x0.9x0.9 | 99999/200/200/0 | - | cj_street_props | free (20) |
| gen_roofbit1 | 1687 | generic/multiobj | 60 | 3.7x1.4x1.6 | static | - | genroofbits | free (127) |
| gen_roofbit3 | 1689 | generic/multiobj | 60 | 6.8x2.2x2.4 | static | particle2 {vent2} | genroofbits | free (23) |
| gen_roofbit4 | 1690 | generic/multiobj | 60 | 1.2x4.4x1.4 | static | particle2 {vent} | genroofbits | free (44) |
| roofstuff14 | 1695 | generic/multiobj | 76 | 3.2x3.3x1.0 | static | - | moregenroofstuff | free (17) |
| p_rubble2 | 828 | generic/procobj | 59 | 1.8x1.5x0.7 | static | - | gta_rockcuntry | free (0) |
| p_rubble03 | 816 | generic/procobj | 59 | 2.8x2.0x0.5 | static | - | gta_rockcuntry | free (0) |
| CJ_urb_rub_1 | 850 | generic/procobj | 59 | 3.2x4.4x0.2 | static | - | junkpiles | free (0) |
| CJ_urb_rub_3 | 849 | generic/procobj | 59 | 2.8x2.4x0.6 | static | - | junkpiles | free (0) |

### Boxes, pallets, containers, yard clutter 

| name | id | IDE | dd | size m | dyn (mass/uproot/dmg/spec) | 2dfx | TXD | cost (stock exterior placements) |
|---|---|---|---|---|---|---|---|---|
| cardboardbox | 1230 | generic/dynamic | 40 | 0.8x0.8x0.8 | 10/0/20/2 | - | boxes | free (59) |
| cardboardbox2 | 1220 | generic/dynamic | 40 | 0.7x0.8x0.7 | 20/0/20/2 | - | boxes | free (45) |
| cardboardbox4 | 1221 | generic/dynamic | 40 | 1.1x1.2x0.9 | 20/0/20/2 | cover3 | boxes | free (42) |
| woodenbox | 1224 | generic/dynamic | 41 | 1.6x1.5x1.2 | 250/0/20/0 | - | boxes | free (27) |
| palette | 1219 | generic/dynamic | 50 | 2.7x2.6x0.7 | 50/0/200/0 | - | woodpanels | free (89) |
| blockpallet | 1685 | generic/multiobj | 100 | 1.8x1.8x1.5 | 99999/0/0/4 | - | blokpalet | free (53) |
| DYN_CRATE_1 | 1448 | generic/dynamic2 | 100 | 1.2x1.1x0.1 | 50000/9999/200/4 | - | break_pallet | free (11) |
| DYN_CRATE_2 | 1449 | generic/dynamic2 | 100 | 2.2x0.6x1.1 | 50000/9999/200/4 | - | break_pallet | free (6) |
| DYN_CRATE_3 | 1450 | generic/dynamic2 | 100 | 1.3x1.2x1.2 | 50000/9999/200/4 | - | break_pallet | free (6) |
| DYN_BOX_PILE | 1431 | generic/dynamic2 | 50 | 2.1x0.7x1.1 | 50000/9999/200/0 | - | break_s_box | free (16) |
| DYN_BOX_PILE_2 | 1438 | generic/dynamic2 | 50 | 2.8x2.2x1.1 | 50000/9999/200/0 | particle1 {insects} | break_s_box | free (83) |
| DYN_BOX_PILE_3 | 1440 | generic/dynamic2 | 50 | 2.8x1.4x1.0 | 50000/9999/200/0 | particle1 {insects} | break_s_box | free (88) |
| DYN_BOX_PILE_4 | 1441 | generic/dynamic2 | 50 | 2.8x1.6x1.3 | 50000/9999/200/0 | particle1 {insects} | break_s_box | free (7) |
| DYN_BOXES | 1421 | generic/dynamic2 | 50 | 1.7x1.0x1.6 | 70000/9999/200/0 | - | break_street1 | free (9) |
| CJ_FRUITCRATE3 | 1357 | generic/dynamic2 | 60 | 1.2x0.9x0.5 | static | - | break_s_bins | free (3) |
| kmb_container_blue | 2932 | leveldes/levelxre | 100 | 3.1x7.2x2.9 | 5000/700/200/0 | - | continx | free (0) |
| kmb_container_red | 2934 | leveldes/levelxre | 100 | 3.1x7.2x2.9 | 5000/700/0/0 | - | continx | free (0) |
| kmb_container_yel | 2935 | leveldes/levelxre | 100 | 3.1x7.2x2.9 | 5000/700/0/0 | - | continx | free (0) |
| k_cargo1 | 2974 | leveldes/levelxre | 100 | 1.5x2.5x3.0 | 99999/0/0/4 | - | k_cratesx | free (0) |
| k_cargo2 | 2973 | leveldes/levelxre | 100 | 2.3x2.6x2.5 | 99999/0/0/4 | - | k_cratesx | free (0) |
| temp_crate1 | 2912 | leveldes/levelxre | 100 | 0.7x0.7x0.7 | 1250/0/0/0 | - | kmb_cratex | free (0) |
| DockCrates1_LA | 3577 | LA/LAxref | 80 | 3.2x3.3x1.6 | static | - | sjmla_las | copy (16) |
| DockCrates2_LA | 3576 | LA/LAxref | 80 | 4.1x3.0x3.0 | static | - | sjmla_las | copy (1) |
| acbox2_SFS | 3799 | SF/SFxref | 100 | 2.9x2.9x2.2 | static | - | xrfcrates_sfs | copy (18) |
| acbox3_SFS | 3798 | SF/SFxref | 100 | 2.0x2.0x2.0 | static | - | xrfcrates_sfs | copy (23) |
| acbox4_SFS | 3800 | SF/SFxref | 100 | 1.1x1.1x1.1 | static | - | xrfcrates_sfs | copy (21) |
| Packing_carates04 | 944 | interior/propext | 30 | 3.0x1.5x1.4 | static | - | crates_n_stuffext | free (11) |
| imoildrum_LAS | 3632 | LA/LAxref | 80 | 0.6x0.6x1.0 | static | - | compthotrans_la | copy (11) |
| imoildrum4_LAS | 3633 | LA/LAxref | 80 | 1.3x1.3x1.0 | static | - | compthotrans_la | copy (11) |
| barrel1 | 1218 | generic/dynamic | 40 | 0.9x0.9x1.4 | 50/0/0/0 | - | dynbarrels | free (0) |
| barrel3 | 1222 | generic/dynamic | 40 | 0.9x0.9x1.4 | 100/0/0/0 | - | dynbarrels | free (0) |
| kmb_plank | 2937 | leveldes/levelxre | 100 | 0.6x2.5x0.3 | 10/0/0/0 | - | kmb_plkx | free (0) |
| DYN_woodpile | 1462 | generic/dynamic2 | 100 | 1.2x1.0x3.9 | 99999/9999/200/0 | - | break_street2 | free (12) |
| DYN_WOODPILE2 | 1463 | generic/dynamic2 | 50 | 1.9x1.7x0.6 | 99999/9999/200/0 | - | break_farm | free (2) |
| Cs_Logs05 | 18568 | country/countryS | 299 | 3.8x2.8x0.7 | static | - | sawmillcs_t | copy (1) |
| Cs_Logs06 | 18609 | country/countryS | 299 | 3.1x5.6x1.3 | static | - | sawmillcs_t | copy (1) |
| portakabin | 1684 | generic/multiobj | 150 | 10.1x4.4x3.2 | 99999/0/200/0 | - | portakabin | free (15) |
| portaloo | 2984 | leveldes/levelxre | 180 | 1.1x1.4x2.7 | 50/100/0/1 | - | potax | free (0) |
| vgsN_portaloo | 3504 | vegas/vegaxref | 100 | 1.4x1.1x2.7 | static | - | vgsncircon | copy (17) |
| DYN_OUTHOUSE | 1452 | generic/dynamic2 | 50 | 1.1x1.2x2.1 | 50000/9999/200/4 | - | break_street2 | free (1) |
| DYN_SCAFFOLD | 1426 | generic/dynamic2 | 100 | 3.5x2.2x3.6 | 99999/0.2/200/0 | - | break_scaffold | free (7) |
| vgsNscffple | 3503 | vegas/vegaxref | 50 | 0.5x0.5x2.7 | static | - | vgsncircon | copy (123) |
| CJ_O2Tanks | 1348 | generic/dynamic2 | 30 | 1.6x0.9x1.4 | static | - | cj_street_props | free (2) |
| la_fuckcar1 | 3594 | LA/LAxref | 80 | 2.9x7.2x1.5 | 1200/200/0/0 | - | lafuckar | copy (19) |
| la_fuckcar2 | 3593 | LA/LAxref | 80 | 3.0x7.0x1.4 | 1200/200/0/0 | - | lafuckar | copy (12) |
| DYN_CART | 1458 | generic/dynamic2 | 50 | 1.6x3.8x1.8 | 50000/9999/200/4 | - | cart | free (2) |
| CJ_SHTROLLY | 1349 | generic/dynamic2 | 30 | 1.5x0.8x1.1 | 10/0/0/0 | - | cj_dyn_prop | free (22) |
| kmb_trolley | 2994 | leveldes/levelxre | 100 | 0.8x1.3x1.0 | 50/200/200/0 | - | trolex | free (0) |
| industshelves | 3761 | LA/LAxref | 50 | 8.8x8.5x4.0 | static | cover6 | lasxrefdockbox | copy (15) |
| laxrf_refinerypipe | 3675 | LA/LAxref | 50 | 0.8x2.8x10.0 | static | - | xrf_refineryla | copy (50) |
| oilcrat_LAS | 3631 | LA/LAxref | 80 | 7.6x2.0x1.2 | static | cover4 | compthotrans_la | copy (6) |

### Farm 

| name | id | IDE | dd | size m | dyn (mass/uproot/dmg/spec) | 2dfx | TXD | cost (stock exterior placements) |
|---|---|---|---|---|---|---|---|---|
| DYN_H_BALE1 | 1453 | generic/dynamic2 | 50 | 0.6x0.6x1.2 | static | - | break_farm | free (2) |
| DYN_H_BALE2 | 1454 | generic/dynamic2 | 50 | 1.7x1.4x1.6 | static | - | break_farm | free (42) |
| SW_haybreak02 | 3374 | country/counxref | 145 | 4.0x4.0x3.0 | 50/200/200/0 | - | ce_farmxref | copy (17) |
| sw_haypile03 | 12917 | country/countrye | 50 | 16.0x7.0x3.0 | static | - | sw_farm1 | copy (1) |
| nt_windmill | 3425 | country/counxref | 150 | 12.3x5.3x22.4 | static | - | farmstuff | copy (12) |
| sw_Silo02 | 12911 | country/countrye | 100 | 11.2x26.9x23.0 | static | cover22 | sw_farm1 | copy (1) |
| sw_Silo04 | 12912 | country/countrye | 100 | 13.7x18.6x23.0 | static | cover16 | sw_farm1 | copy (1) |
| cw_Silo01 | 17049 | country/countryW | 299 | 7.1x6.6x23.0 | static | - | cuntwf | copy (1) |
| sw_well1 | 12986 | country/countrye | 50 | 12.3x12.5x3.1 | static | - | sw_well1 | copy (1) |
| sw_fueldrum01 | 13025 | country/countrye | 60 | 9.0x6.5x5.4 | static | cover8 | sw_farm1 | copy (1) |
| cw_fueldrum03 | 17055 | country/countryW | 299 | 7.4x5.5x4.7 | static | - | cuntwf | copy (1) |
| sm_airstrm_med_ | 3175 | country/counxref | 150 | 2.4x7.6x3.2 | static | cover10 | trailers | copy (12) |
| DYN_GAZ_1 | 1479 | generic/dynamic2 | 80 | 6.7x3.1x2.9 | 50000/9999/200/4 | - | gazebo | free (12) |
| DYN_GAZ_2 | 1480 | generic/dynamic2 | 80 | 1.7x0.7x2.3 | 50000/9999/200/4 | - | gazebo | free (3) |
| DYN_BAR_B_Q | 1481 | generic/dynamic2 | 100 | 0.9x0.6x1.4 | 50000/9999/200/4 | - | break_street2 | free (3) |
| DYN_GARRAGE1 | 1482 | generic/dynamic2 | 80 | 3.7x6.7x2.9 | 50000/9999/200/4 | - | gazebo | free (4) |
| DYN_OUTHOUSE_2 | 1457 | generic/dynamic2 | 50 | 3.2x3.6x3.3 | 50000/9999/200/4 | - | break_street2 | free (6) |

### Campus, park, sport, cemetery, construction, signage 

| name | id | IDE | dd | size m | dyn (mass/uproot/dmg/spec) | 2dfx | TXD | cost (stock exterior placements) |
|---|---|---|---|---|---|---|---|---|
| kb_canopy_test | 642 | generic/vegepart | 30 | 4.2x4.2x2.8 | 50000/10/200/2 | - | canopy | free (38) |
| kb_chr_tbl_test | 643 | generic/vegepart | 30 | 3.1x2.9x1.0 | 50000/10/200/2 | attr1 [atm1] | canopy | free (54) |
| chairsntable | 1594 | generic/multiobj | 70 | 2.3x2.1x1.0 | static | - | chairsntable | free (0) |
| DYN_TABLE_2 | 1432 | generic/dynamic2 | 50 | 2.4x2.1x0.9 | 99999/9999/200/0 | - | break_s_bins | free (36) |
| bleacher_SFSx | 3819 | SF/SFxref | 120 | 4.6x8.6x2.0 | static | cover4 | baseball_sfsx | copy (12) |
| vgsxrefbballnet2 | 3497 | vegas/vegaxref | 50 | 1.9x0.9x1.6 | 99999/0/0/0 | trig4 | vgsbballnet1 | copy (7) |
| hoop | 1316 | generic/dynamic | 100 | 2.3x2.3x0.3 | static | - | ingame | free (0) |
| headstones_SFSx | 3878 | SF/SFxref | 50 | 0.2x19.9x1.0 | static | - | headstones_sfsx | copy (8) |
| tombston01_LAwN | 5777 | LA/LaWn | 100 | 0.5x1.8x1.2 | static | - | levdes01_lawn | copy (0) |
| desn2_graves | 16410 | country/countn2 | 150 | 8.1x14.3x5.4 | static | - | oldwest | copy (1) |
| vgsEcnstrct08 | 8879 | vegas/vegasE | 120 | 3.3x3.3x12.2 | static | - | buildingsitevge | copy (1) |
| vgsEcnstrct09 | 8880 | vegas/vegasE | 110 | 8.7x10.0x10.5 | static | - | buildingsitevge | copy (1) |
| DYN_SCAFF_cover | 1519 | generic/dynamic2 | 100 | 2.8x2.0x2.5 | static | - | break_scaffold | free (1) |
| BigBillBrd | 1309 | generic/dynamic | 100 | 7.3x39.7x29.7 | static | - | billbrd | free (5) |
| BillBd1 | 1259 | generic/dynamic | 100 | 4.6x20.3x24.7 | static | light6 | billbrd | free (66) |
| BillBd2 | 1267 | generic/dynamic | 100 | 11.6x18.4x25.4 | static | light12,cover4 | billbrd | free (66) |
| BillBd3 | 1260 | generic/dynamic | 100 | 4.5x24.3x21.9 | static | light6 | billbrd | free (74) |
| fountain_SFW | 9833 | SF/SFw | 40 | 3.9x3.9x6.4 | static | particle3 {water_fountain} | fountain_sfw | copy (1) |
| sfx_flag02 | 3807 | SF/SFxref | 80 | 2.7x0.1x1.5 | static | - | sfxref | copy (3) |
| mtb_banner1 | 3281 | country/counxref | 150 | 3.7x0.1x1.7 | 150/1000/200/0 | - | mtb_banners | copy (29) |
| vgsfountain | 3515 | vegas/vegaxref | 120 | 4.2x4.3x2.9 | static | particle1 {water_fountain} | vgsfountain | copy (3) |

Not found by name search in the catalogue (measured): playground equipment (swing, slide, seesaw), bike racks, picnic
shelters, standalone headstones, tractors or farm machinery as props, tank farms as props (only whole-site models),
a water tower as a prop. Hay is `DYN_H_BALE1/2`, `SW_haybreak02` and `sw_haypile*` (a 16 m pile). Cranes
(`TwrCrane_*`, `ContainerCrane_*`) are `generic` and free but are landmarks, not kit.

## 2. Wires, poles and pylons

**What the stock game does** (measured unless marked).

- Poles are repeated props. `telgrphpole02` (1,362 placements, 12.9 m, crossarm 2.0 m wide), `telgrphpoleall` (172,
  19.4 m, a multi-arm pole), `tlgraphpolegen` (48, 15 m, 6.5 m wide arm), `vgntelepole1` (258), `vgstlgraphpole` (66),
  `SFtelepole` (28), all static and without 2dfx. The three `generic` ones are free.
- Wires are **separate one-off models**, one per stretch of line, never reused: `CE_wires*`, `CEwirestown*`,
  `telewirescuntw*`, `w_townwires_*`, `wires_*_SFS`, `vgsN_telewire*`, `cuntwwires*`, `pylon-wires*`; about 200
  of them, catalogued as `power_line`. Each is placed once. Extents of 30 to 500 m, IDE draw distance 100 to 300 m
  (1,000 for `cuntw*`). **No collision** (none of the wire models has a COL entry). Cheap: 16 to 240 triangles,
  one to five materials, with night vertex colours. Texture names: `telewireslong`, `telewireslong2`, `telewires_law`,
  `ws_telwiresnew1`, `vgntelewires1` (names only; each lives in a TXD the base keeps).
- Pylons: `pylon_big1_` (89 placements, 10.4 x 8.9 x 41 m, `country`, copy cost) with separate wire models
  (`pylon-wires03`, `pylon-wires11`, `Pylonwires_new`) hanging between them. Substations are three `country` models
  (`substa_grid_`, `substa_transf1_`, `substa_transf2_`, 69 placements; one has cover points).
- Pole spacing, nearest neighbour in the plane (measured, includes opposite-side poles): the three LS-style pole
  models pooled (1,582 poles) p10 20 m, p25 23 m, median 28 m, p75 36 m, p90 46 m; `telgrphpole02` alone p25 23 m,
  median 28 m, p75 35 m; `telgrphpoleall` median 40 m; `vgntelepole1` median 52 m; `SFtelepole` 59 m;
  `tlgraphpolegen` 44 m; `pylon_big1_` p25 80 m, median 92 m, p75 102 m. Wire sets are authored by hand to fit
  exactly these poles (inferred: no data links them).
- Not measured: where the wires attach to a pole model (crossarm tip heights), the poles' offset from the kerb, and
  whether a wire strip is a single or crossed quad. A throwaway read of one wire DFF would settle the last.

**What a generator can realistically do.**

| Option | What | Cost | Risk |
|---|---|---|---|
| A. Poles only | `telgrphpole02` every 25 to 35 m on one side of a street (or along mapped `power=minor_line`), `telgrphpoleall` at junctions and bends; pylons from mapped `power=tower` | one static object per pole; stock LS residential has about 560/km2. **Lock Haven's cached road data holds about 257 km of vehicle ways** (residential 87.5, service 93.3, tertiary 35.7, unclassified 23.3, track 17.2; the cache includes a pad beyond the core), so 30 m on one side of every residential, unclassified and tertiary way (146 km) is about 4,900 poles: far over the budget | none known; keep-outs only |
| B. Generated wire strips | a model per pole chain: 2 to 3 catenary ribbons between crossarm tips, sag about 1.5 to 2 % of span, crossed quads, stock wire texture name, no collision, night colours, draw distance 150 | 4 to 8 triangles per span per wire; merged per 250 m tile | needs an in-game look: ribbon width and alpha, tie-point heights read from the pole DFF, z-fighting, night colour. Texture by region (`telewires_law` for US/LA, `telewireslong2` for country) |
| C. Nothing | poles with no wires | 0 | looks odd from the air only |

Recommendation: ship A everywhere first (universal), B as a preset switch (`wires=on`) after one look, reading
tie-point heights from the chosen pole's DFF (topmost vertices) rather than hardcoding. A European old town has
mostly buried or facade-mounted lines, so its preset turns A off; a Nordic town turns it on with longer spans
(inferred).

## 3. Map-data tags to kit

Worldwide counts are taginfo (`https://taginfo.openstreetmap.org/api/4/tag/overview?key=<key>&value=<value>`, accessed
2026-11-26): **worldwide totals, not coverage per place**. "Typical mapping" is my memory of how complete the feature
tends to be: high = most real ones exist where the area is mapped, medium = patchy by region or mapper, low = rarely
mapped. Lock Haven columns are measured on the cached responses (one request per source; 5,769 tagged elements).

| Tag | Worldwide | Typical mapping | Kit | Lock Haven cache | Fallback when unmapped |
|---|---|---|---|---|---|
| `power=pole` | 21.2 M nodes | medium: high in parts of Europe and where utilities imported, low in much of the US | pole | not requested | roadside poles, preset `poles` |
| `power=tower` | 18.7 M nodes | high where mapped | pylon | not requested | none (mapped or absent) |
| `power=line` | not fetched | high | wires between towers | not requested | none |
| `power=minor_line` | 1.68 M ways | medium | pole chain at span | not requested | roadside poles |
| `power=substation` | 0.90 M (0.72 M ways) | medium | fenced yard plus transformer models | 1 (a building way, "switchgear") | none |
| `barrier=fence` | 9.8 M ways | medium: property fences low, industrial high | fence run | not requested | back-lot fraction (section 4) |
| `barrier=wall` | 6.3 M ways | medium | wall run | not requested | none |
| `barrier=hedge` | 4.4 M ways | medium | hedge strip (existing bush kit) | not requested | none |
| `fence_type`, `height`, `material` | keys | medium among fences | picks wood / mesh / iron | not requested | preset default per land use |
| `barrier=gate`, `bollard` | not fetched | medium | gate model, `bollard` | gate 10, bollard 2 | none |
| `amenity=bench` | 3.48 M (52 k ways) | medium-high | `parkbench1` | requested: 0 (34 pavilion buildings carry `bench=yes`) | benches on paths in parks and campus |
| `amenity=waste_basket` | 1.28 M | medium-high | `wastebin` or `bin1` | requested: 0 (30 buildings `bin=yes`) | bins at corners, shop fronts |
| `amenity=post_box` | 0.42 M | high in UK/Europe, medium US | `Mpostbox1`, `postbox1` | requested: 0 | house mailboxes by preset |
| `amenity=bicycle_parking` | 0.96 M (0.14 M ways) | medium-high in Europe and campuses | no stock rack | not requested (1 seen) | none (hand edit) |
| `amenity=telephone` | not fetched | low and falling | `phonebooth1` | requested: 0 | none |
| `amenity=vending_machine` | 0.38 M | medium | `vendmach`, `CJ_EXT_SPRUNK` | not requested | none |
| `amenity=shelter` | not fetched | medium | pavilion | 38 as buildings | none |
| `highway=bus_stop` | 4.23 M | high | `bussign1` or `bustopm` | requested: 2 | none (stops are not in the road data) |
| `highway=street_lamp` | 6.87 M | medium (high in some European cities) | existing lamp rule | requested: 0 | existing lamp spacing rule |
| `emergency=fire_hydrant` | 2.58 M | high in the US and parts of Europe, uneven | `fire_hydrant` | requested: 0 | existing 90 m rule on commercial streets; residential 120 m |
| `leisure=playground` | 1.02 M (0.22 M nodes) | high | surface only, no stock equipment | requested: 22 ways | ground look; equipment by hand |
| `leisure=pitch` (+`sport`) | not fetched | high | surface; `hoop` is a script prop | requested: 36 ways (baseball 16, tennis 11, basketball 5) | none |
| `leisure=picnic_table`, `tourism=picnic_site` | not fetched | medium | `parktable1` | not requested | tables in parks |
| `landuse=cemetery`, `amenity=grave_yard` | not fetched | high | `headstones_SFSx` rows (copy) or generated | requested: 7 + 5 ways | none |
| `landuse=industrial` | not fetched | medium | yard clutter | requested: 4 ways (industry is mostly inferred from building class) | building class `industrial` |
| `landuse=farmland`, `farmyard` | farmyard 1.65 M | high | bales | farmland 8; `farmyard` is in the parking-sites query, none seen | farm-class buildings |
| `landuse=construction` | 0.28 M | medium | scaffold, `portakabin`, cones | not requested | hand edit |
| `landuse=landfill`, `industrial=scrap_yard` | not fetched | high | junk piles | not requested | hand edit |
| `man_made=silo` | 0.37 M (0.31 M ways) | medium | `sw_Silo02` etc. (copy) | not requested | farm class building |
| `man_made=storage_tank`, `water_tower` | not fetched | medium-high | landmark models | storage_tank 1 (as a building) | none |
| `advertising=billboard` | 0.12 M (112 k nodes) | medium | `BillBd1/2/3` (free) | not requested | none |
| `shop=car_repair`, `craft=car_repair`, `shop=tyres` | not fetched | high | tyres, drums | shop: car_repair 3, tyres 1, car_parts 2 | Overture `automotive_repair` 13, `auto_body_shop` 4 |
| `amenity=parking` | not fetched | high | lamps, bollards | 246 areas | existing parking pass |
| `amenity=loading_dock` | not fetched | low | pallets | 7 nodes | back sides of industrial buildings |
| Overture building class `garage`, subtype `outbuilding` | - | high | driveways, fences, bins | garage 21, outbuilding 26, roof 25, hangar 5 | - |

Overture (read from the cached places and buildings): the 954 places include `atm` 13 (use for an ATM prop, `kmb_atm1`),
`gas_station` 4, `storage_facility` 6, `park` 15, `historic_site` 8, `automotive_repair` 13, `auto_body_shop` 4,
`car_wash` 3, `propane_supplier` 5, `manufacturer` 5, playground 2. Overture's base theme is largely OSM-derived for
street objects (memory), so it adds little for poles or benches; it is the better source for building class.

**What the fetch needs to add** (one new source, same conventions as `fetch.props`: query text is the cache key, one
replaceable network function, offline tests):

1. `power=pole|tower|line|minor_line|substation|transformer` (nodes and ways), keep `voltage`, `operator`, `location`.
2. `barrier=fence|wall|hedge|retaining_wall|guard_rail|city_wall` ways, keep `fence_type`, `material`, `height`, `access`.
3. Nodes: `amenity=bicycle_parking|vending_machine|recycling|toilets`, `leisure=picnic_table`, `tourism=picnic_site`,
   `advertising=*`, `man_made=flagpole|mast|tower|chimney|water_tower|silo|storage_tank`.
4. Areas: `landuse=construction|landfill|brownfield|quarry|allotments`, `industrial=scrap_yard`.
5. Keep the extra tags that ride on stops and shelters: `bench`, `shelter`, `bin`, `covered`, `lit`.
6. Parse step: add the new keys to the tag filter; no change to existing queries.

## 4. Placement rules, as data

Format proposed: `kit ...` lines in the regional preset, read by a new `kit_style` module the way `street_style` reads
`street` lines (other modules skip them). Labels:

- **U** universal fault-free default: no regional choice, safe wherever the keep-outs hold.
- **P** preset-dependent: the region changes whether and how.
- **H** better left to hand edits or a later pass.

Common keep-outs for every rule (several already exist in `generate/props.py`): outside the carriageway edge plus 0.4 m
(furniture) or 1.5 m (trees); outside any footpath edge by 0.8 m; outside a building by 0.5 m; outside water by 2 m. New
here: not within 1.5 m of a door walk or stair (`streetscape`), not across a driveway mouth (service-road edge), not in
the 10 m sight triangle of a junction if taller than 0.8 m, not on a mapped crossing ramp. Candidates are taken in stable
ID order, mapped features first, as today.

| Rule | What | Where | Spacing / density | Label |
|---|---|---|---|---|
| mapped | bench, bin, post box, hydrant, phone, bus stop, bollard, picnic table, vending, ATM | the mapped node, pushed to the kerb up to 4 m | 1:1 | U |
| poles | `telgrphpole02`; `telgrphpoleall` at junctions | one side of residential, service and rural roads, 4 to 6 m behind the kerb, alternating at junctions; mapped `power=pole` first | span 30 m (US), 40 m (Nordic), none (EU old town) | P |
| pylons | `pylon_big1_` | mapped `power=tower` | 1:1 | U if mapped |
| wires | generated ribbons between consecutive poles of one chain | as poles | per chain | P (switch) |
| fences, mapped | generated wall, fence or hedge geometry along the way; height from `height`, else by type | the mapped line | continuous, gaps at gates and driveway mouths | U |
| fences, silent back lots | low wood or mesh run along rear and side lot lines | residential house lots (lot lines from footprint spacing) | share of lots 0.6 (US small town), 0.3 (EU), 0 (campus) | P |
| yard fence | mesh fence round industrial land use and car-repair yards | polygon edge, gap at the road mouth | continuous | P |
| bins, behind commercial | `CJ_Dumpster*`, `BlackBag*` | rear or side wall of a commercial or retail building, away from the street, 1 to 2 m off the wall | 1 per building, 0.5 for every second one | U |
| bins, street | `wastebin` | downtown crossings, bus stops | 60 m (exists) | U |
| mailboxes | `Mpostbox1`, `CE_mailbox*` | street edge at the walk end of each house | share 0.7 (US), 0 (EU) | P |
| hydrants | `fire_hydrant` | streets with sidewalk, near junction corners | 90 m downtown, 120 m residential | P |
| benches | `parkbench1` facing the path | mapped park and campus paths, main-street forecourts | 1 per 60 m of path; main street 1 per 40 m | U |
| lamps on paths | existing lamp models | campus and park paths | 25 to 30 m | P |
| parking furniture | lamps and bollards in a grid; no meters by default | `amenity=parking` areas over 600 m2 | 1 lamp per 600 m2 | P |
| yard clutter | `palette`, `blockpallet`, boxes, drums, `kmb_container_*` | industrial land use, along building edges and at loading docks | 3 piles per 1,000 m2; containers 1 per 4,000 m2 in rows of up to 3 | P |
| farm | `DYN_H_BALE2`, `sw_haypile*`, `nt_windmill`; silos from `man_made=silo` | `farmland` near farm-class buildings | 6 per farm; silos mapped only | P |
| construction | scaffold, `portakabin`, cones | `landuse=construction` | none | H |
| junkyard | wrecks, tyres, piles | `landfill`, `scrap_yard` | none | H |
| cemetery | `headstones_SFSx` rows or generated | cemetery polygon | rows 3 m apart | H |
| playground | surface only | `leisure=playground` | none | H |
| boats | vehicle spawns at slipways, not props | `leisure=slipway` | none | H |
| billboards | `BillBd1..3` | mapped `advertising=billboard` | 1:1 | U if mapped |

Proposed preset lines (illustrative, not implemented):

    kit region ne-us-small-town
    kit poles side=one span=30 junction=telgrphpoleall wires=off
    kit fences lots=0.6 type=wood_low yard=mesh height=1.2 gaps=driveway,door
    kit bins commercial=1.0 residential=0
    kit mailboxes share=0.7 model=Mpostbox1
    kit hydrants downtown=90 residential=120
    kit clutter industrial=3 containers=0.25
    kit farm bales=6
    kit benches path=60 main=40

    kit region eu-old-town
    kit poles span=0
    kit fences lots=0.2 type=wall_stucco height=1.8
    kit mailboxes share=0
    kit bins commercial=0.6

    kit region nordic-mining-town
    kit poles side=one span=40 wires=on
    kit fences lots=0.1 type=wood_low
    kit clutter industrial=4 containers=0.5

Regional variation (inferred): a European old town buries lines, its fences are walls, its gardens are small, its bins
sit in doorways and its streets are narrow, so fewer kit objects and no roadside poles. A Nordic mining town has overhead
lines on long spans, few fences, large industrial clutter. A US suburb has poles, mailboxes, fences, hydrants. All of it
is data in the preset; the module holds no region name.

Rule count: 14 rule kinds, 6 left to hand edits by default. Start with the U rules plus `poles`, `fences` and
`clutter`.

## 5. Budgets

Measured from the stock IPL files (45,221 exterior placements, 39,067 without LOD stand-ins, 15,348 of them models with
an `object.dat` entry). Box coordinates were picked from memory of the stock map and sanity-checked by the top building
models in each box; they are not district borders. "dyn" = model has an `object.dat` entry (Dummy pool).

| Area (box, km2) | Placed objects/km2 | dyn/km2 | Notable categories (count in the box) |
|---|---|---|---|
| LS residential, Idlewood/Ganton (0.24) | 4,554 | 2,188 | fence 236, lamp/signal 203, trees 162, poles 134 (`telgrphpole02` 109), small props 85, bushes 39, furniture 13 |
| LS downtown (0.16) | 3,112 | 1,619 | lamp/signal 162, trees 95, furniture 62 (`parkbench1` 24, `bollardlight` 20), bushes 55 |
| LS Ocean Docks industrial (0.28) | 1,539 | 518 | buildings 132, lamps 97, fences 57, small props 37 (crates 9, drums 4), poles 25, pylons 4 |
| Palomino Creek, country town (0.09) | 3,156 | 1,444 | fences 82, trees 54, poles 28, small props 24, furniture 17 (mailboxes 13) |
| Dillimore, country town (0.09) | 3,022 | 1,278 | trees 57, small props 55, fences 42, furniture 21 (dumpsters 6, mailboxes 7, benches 4) |
| Blueberry farm, Red County (0.16) | 925 | 519 | fences 59, small props 17, buildings 15, poles 11 |
| Red County open country (0.36) | 928 | 428 | fences 127, trees 59, poles 27 |
| whole stock map (36) | 1,085 | 426 | trees 8,069, lamps 6,797, fences 4,030, bushes 3,069, small props 3,441, poles 2,196, furniture 2,224 |

Caveats: stock buildings are large blocks with detail baked in (an air conditioner or fire escape is part of the model),
so the counts understate visual density, and LS downtown shows few objects because its buildings are mega-blocks. The
ratio matters more than the number: poles and fences are 10 to 20 times as frequent as benches or bins. The stock game
streams placements from binary stream IPLs by area, so its 15,348 dynamic placements are never all alive at once
(memory: text IPLs listed in `gta.dat` load at start, stream IPLs by area). Our props are text placement files, so all are
alive at start; spike 07 reported 1,623 of 2,500 Dummys at start on Lock Haven.

Existing caps (`generate/props.py` `PropBudget`): 7,000 total, 150 per 250 m tile, 1,500 dynamic. The forest has since
moved into the tile models, so most of the 7,000 is free for the kit.

**Proposal for ours** (to confirm in game):

- Built-up area (residential, commercial, industrial): kit objects at most **600/km2**, at most 60 per 250 m tile on top
  of lamps and trees. That is about 13 % of stock LS residential, in line with the owner's wish not to overdo it.
- **Dynamic objects at most 250/km2, and the kit's share of the existing 1,500 dynamic cap is at most 500** (spike 07
  already showed 1,623 of 2,500 Dummys at start, and the `PropBudget` note leaves about 1,000 for everything else), so
  no stock wood or mesh fence pieces except gates and a few hand-placed runs. Fences as generated static geometry in the tile models (a post and
  rail strip is about 20 to 40 triangles per 5 m; 20 km of fence is roughly 100 k triangles, so use one low-poly profile),
  with a thin box for collision, as for tree trunks.
- Poles: a separate cap of **1,500 static poles** for the map (a fifth of the 7,000 total; the building pool has about
  4,500 free). At 30 m one side, 1,500 poles cover 45 km, so fill by value: first mapped poles, then edges with at least
  two fronting buildings (the same test as the street kinds), downtown-adjacent first, one side only, span 30 m in
  built-up streets and 60 m on edges with fewer fronts, none on service roads, tracks or motorways; thin by value when
  over the cap, like the other props.
- Draw distance: keep stock values (props 40 to 60 m, poles 100 m, wires 150 m). Fence and wire geometry in tile models
  draws with the tile.
- Frame rate: stability first (owner); measure the town sweep before and after each step and report the cost.

## 6. Lock Haven: what the data holds (measured)

Cache: `local/library/cache/osm/overpass-*` (one request each) and `cache/overture/{places,buildings}`. "Requested"
means the current query could return it, so zero is a real zero; "not requested" means unknown.

| Feature | Count in the cache | Note |
|---|---|---|
| `natural=tree` / `tree_row` | 361 / 57 | requested |
| `highway=traffic_signals` / `stop` / `give_way` | 29 / 13 / 1 | requested |
| `highway=bus_stop` | 2 (with `public_transport=platform`) | requested |
| `highway=street_lamp`, `amenity=bench|waste_basket|post_box|telephone`, `emergency=fire_hydrant` | 0 | requested; the town is silent |
| `barrier=bollard` | 2 | requested |
| `barrier=gate` | 10 | seen on road nodes; `kerb` 4, `floating_boom` 1 |
| `barrier=fence|wall|hedge` | not requested | unknown |
| `power=*` | 1 `substation` (a building way "69 kV switchgear") | `pole|line|tower` not requested |
| `man_made=dyke` | 19 ways | banks fetch; `storage_tank` 1, `clarifier` 1 seen as buildings |
| `advertising=*` | not requested | |
| `leisure=playground` | 22 ways | requested |
| `leisure=pitch` | 36 ways (baseball 16, tennis 11, basketball 5) | requested |
| `landuse=cemetery` + `amenity=grave_yard` | 7 + 5 ways | requested |
| `landuse=industrial` | 4 ways | requested |
| `landuse=farmland` | 8 ways | requested |
| `landuse=residential` / `commercial` | 16 / 2 | requested |
| `amenity=parking` | 246 areas | requested |
| `amenity=loading_dock` | 7 nodes | seen incidentally |
| `amenity=shelter` | 38 building ways (pavilion 20, picnic_shelter 2, gazebo 1) | `bench=yes` 34, `bin=yes` 30 on these |
| `building=garage` / `roof` / `shed` / `hangar` | 21 / 25 / 1 / 5 | Overture class garage 21, outbuilding subtype 26 |
| `shop=car_repair` / `car_parts` / `tyres` | 3 / 2 / 1 | Overture `automotive_repair` 13, `auto_body_shop` 4 |
| Overture `atm` / `gas_station` / `storage_facility` | 13 / 4 / 6 | |

Meaning: mapped data supplies playgrounds, pitches, cemeteries, parking and garages; poles, fences, bins, benches,
hydrants, mailboxes and lamps must come from fallback rules in a town like this. In many European cities these rows
would be much fuller (memory), so the kit must work in both modes. I did not query Overpass for the missing tags; the
new fetch source will answer that on its first run.

## 7. Build order

1. **Poles, bins and clutter (smallest visible win; mostly new roles in the existing props stage).** Roles for
   `telgrphpole02`/`telgrphpoleall`, dumpsters and bags behind commercial buildings, pallets, boxes and drums in
   industrial land, mailboxes and hydrants by preset; fetch source for `power` and the new nodes. In-game look: pole
   height and heading against the road, offset from the kerb, bin clearance from the back wall.
2. **Fences.** First a count test of stock `DYN_*` pieces on one block (Dummy-pool load, behaviour when hit), then the
   generated static run (profile, collision, gaps at driveways and doors). Mapped `barrier=*` first, then the back-lot
   fraction. In-game look: solid for car and player, no slivers at lot corners.
3. **Wires and substations.** Ribbon strips between pole chains with stock wire texture names; pylon chains from
   mapped `power=tower|line`; substation yard from `power=substation`. In-game look: strip visibility and width, night
   colour, tie-point heights, flicker at distance.
4. **Lights, ped spots and the per-area kits.** Lights and attractors on generated parts need the 2dfx DFF writer
   (`stock-model-effects.md` section 4, opportunities 1 and 2); stock benches and loungers already bring seat
   attractors. Campus benches and path lamps, farm bales and silos, playground surface and cemetery rows come here.
   In-game look: seat attractor direction vectors and the 09:00 to 20:00 rule, the 64-corona cap near many lamps.

Needs an in-game look before relying on it: everything marked "look" above; the Dummy-pool effect of fences; pole and
wire tie points; whether `kmb_container_*` collide when stacked; whether struck `DYN_*` fences break as intended.

## 8. Not read or not measured

- Catalogue `placed` counts exclude `gta_int.img`; the box counts use `gta3.img` and the text IPLs only.
- Pole offset from the kerb, wire tie points and strip form were not measured.
- Which listed models are meant for roofs or tilts (`gen_roofbit*`) was not checked per model.
- Taginfo figures marked "not fetched" were left blank, not guessed.
- Typical-mapping judgements are memory; no per-country coverage was measured.
