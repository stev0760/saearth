# Stock road signs: what the stock game really contains

Date: 2026-11-27. Scope: every road-sign picture and every model carrying one in a stock SA 1.0 US install
(gta3.img, gta_int.img, loose TXDs), found by looking at the pictures, not at names.

Evidence labels: **seen** = looked at the decoded picture; **measured** = parsed by a throwaway script
(read-only on the install, nothing copied into the repo). Nothing here was tested in game. No game bytes are in
this note, only names, ids and coordinates.

## 1. Plain answer

- **Stop sign object: there is none.** No stock model is a STOP sign on a post. The STOP octagon exists only as
  (a) texture `Stop2_64` (64 x 64, one octagon, 0.8 m on the model) on three models where it is a small
  decoration: `bar_gatebox01` (967, a barrier-gate booth, 4 placements) and the two police station buildings
  `PoliceSt01_LAn` (3975) and `vgnpolicebuild1` (7184); and (b) a region of the atlas `warnsigns1` used by the
  roadblock models (ids 4504-4527 except 4512/4525/4527, 1662, 16436-16439), where several STOP faces sit among
  barrier geometry. Certainty: high.
- **Speed-limit sign object: there is none, and no speed-limit picture is mapped onto any model.**
  Only one picture in the whole install shows a speed number: a "SCHOOL ZONE 15 M.P.H." plate in the lower-right
  quarter of the 128 x 128 atlas `Tafficlights` / `CJ_Trafficlights` (the traffic-light pole sheet). It is
  **not** mapped onto the traffic-light models (measured from UVs: `MTraffic1-4`, `vgsstriptlights1`,
  `CJ_TRAFFIC_LIGHT3-5`, `GAY_TRAFFIC_LIGHT` use only the lamp and pole parts). The only models touching that
  quarter are `dyn_f_iron_1` (1419, maps the whole sheet on a flat 3.3 x 1.1 m panel, 0 placements) and
  `cj_wheelchair1` (tiny UV islands, texel noise). So the picture is effectively unused. The only speed-related
  words in the game are 2dfx text "NO_SPEEDING / PATROL_CARS / OPERATING" on three Los Santos freeway road models
  (section 5). Certainty: high for textures and UVs; the caveat is anything chosen by script at run time.
- No YIELD / GIVE WAY, ONE WAY, DO NOT ENTER, NO TURN, route shield, school-crossing or pedestrian-crossing picture
  exists in any texture (seen: all 12,876 world textures), and none of those words occurs in any 2dfx sign text.
- What does exist as standalone sign-on-post objects: railroad crossing, hairpin-turn warning, four road-warning
  diamonds, no-parking, private-property/trespass, bus stop, tram stop, phone, and blank highway boards that take
  game-drawn destination text. A pedestrian signal head exists inside the traffic-light poles. Table in section 3.
- The owner's memory of signs on the highways toward San Fierro is probably the green destination boards (text
  drawn by the game), the `CE_hairpinL/R` and `ws_roadwarning` warning diamonds, the `privatesign` plates and the
  roadblock STOP signs. Nothing there is a speed limit. See section 6.

## 2. What was searched and how completely

| Step | Count | How |
|---|---|---|
| TXD files read | 3,342 (gta3.img 2,759, gta_int.img 517, 66 loose). Three loose files (`misc.txd`, `generic/wheels.txd`, `txd/outro.txd`) are platform 8 (D3D8): the project reader cannot decode them, so they are **not viewed** (judged irrelevant, not verified) | `saearth.catalog.txdread` |
| Texture instances | 31,890; **14,224 unique** by name + size + pixel hash | 96 px thumbnails |
| Looked at by eye, 72 px tiles, 198 per sheet, 61 sheets | **12,037**: all non-vehicle, non-ped, non-weapon, non-screen textures with luminance standard deviation >= 8 | contact sheets with tile index |
| Looked at by eye, 48 px tiles | 839 near-flat textures (sd < 8): plain colours only | 3 sheets |
| Looked at by eye, 96 px tiles (second pass) | 677 textures whose name or TXD name hints at signs (sign, stop, park, warn, danger, crossing, exit, barrier ...) | 7 sheets |
| Looked at at 1:1 / 256 px | about 40 candidate sign textures | to read the print |
| **Not looked at** (excluded by source) | 530 vehicle, 271 ped skin, 85 weapon, 462 loading-screen / front-end pictures = 1,348 unique textures. Vehicles by `vehicles.ide`, peds by `peds.ide`, weapons by `default.ide`, screens by name (`LD_*`, `loadsc*`, `intro*`, `splash*`, `fronten*`, `models/txd/*`) | not map objects |
| DFF files scanned | 14,887 (gta3.img 12,964, gta_int.img 1,901, 22 loose), 0 parse failures; materials, per-material bounds and UVs | `dffread` plus a UV reader |
| IDE | all 59 IDE files, `txdp` parent chains followed so a material resolves to the picture the game uses (texture names repeat across TXDs) | |
| Placements | 53 text IPLs (9,315 instances) + 190 binary IPLs (41,667) = 50,982. The binary "interior" field is an area code in the low 8 bits plus stream flags above (256, 512, 4096), so only the low byte was used | `saearth.catalog.placements` parsers |
| 2dfx road-sign entries | 489 on 207 models, all decoded (appendix A). The project decoder rejects a model that also carries type 3 or 9 effects, so an own lenient decoder was used | |
| Scripts | `main.scm` + 79 `script.img` scripts scanned for CREATE_OBJECT (0107, 029B) with a literal model: 300 distinct ids, none a sign model (only `vgnhsegate02`). Variable operands not covered | byte pattern scan |

Orientation check: DFF UVs are used as stored (with the integer wrap offset removed); for `warnsigns1` the STOP faces
fall exactly on the octagon in the lower right of the picture, so the mapping is right.

## 3. Every road-sign picture and the models carrying it

"Embedded" = a small part of a larger model. "Standalone" = the whole model is the sign (placeable anywhere).
Coordinates are stock world x, y, z of placements (exterior). Facing is model-local; the IPL quaternion is stored
inverted, world facing not verified in game. `dd` draw distance, `fl` IDE flags, objdat = has an `object.dat` row.

### 3.1 STOP

| Picture | Model (id, IDE, dd/fl) | Kind | Size / origin / facing | Placements to visit |
|---|---|---|---|---|
| `Stop2_64` (octagon) | `bar_gatebox01` (967, barriers.ide, 60/4, no objdat) | embedded: booth of a barrier gate (1.6 x 1.5 x 2.7 m) | octagon 0.8 m, 0.5-1.3 m above booth base, on the local +X face; origin at booth base | 4: (-2439,495,29), (-1675,6,3), (-1701,689,24), (-1573,658,6) (San Fierro) |
| same | `PoliceSt01_LAn` (3975, LAn.ide, 150/0) | embedded: police station building | 0.8 m octagon on a wall at local (-35,44,0) | 1: (1579,-1676,13) Los Santos police station |
| same | `vgnpolicebuild1` (7184, VegasN.ide, 150/128) | embedded: police building | 0.7 x 0.8 m on a wall at local (-42,13.5,-1.5) | 1: (2251,2491,12) Las Venturas police |
| `warnsigns1` STOP region (about 44 x 47 px of a 128 px atlas, lower right) | roadblock set, `seabed.ide`, dd 145, fl 128, no objdat: 4504 `cuntw_roadblockld`, 4505-4509 `cuntw_roadblock01ld`-`05ld`, 4510/4511 `sfw_roadblock1ld`/`2ld`, 4513 `sfn_roadblockld`, 4514-4517 `cn2_roadblock01ld`-`04ld`, 4518 `CE_Makospan1ld`, 4519 `CE_Fredbarld`, 4520 `CE_Fredbar01ld`, 4521 `CE_Flintwat01ld`, 4522 `CE_Flintintld`, 4523 `sfse_roadblock1`, 4524 `sfse_roadblock3`, 4526 `sfse_roadblock5`; plus 1662 `nt_roadblockCI` (multiobj.ide, objdat, 0 placements), 16436-16439 `cn2_roadblock01`-`04` (countn2.ide, 0 placements) | embedded: barricade models 10-60 m long with 1 to 6 STOP faces (1.3 m) mixed with striped barriers and "NO CARS BEYOND THIS POINT" boards | faces at the height of the barrier arms | 1 each: 4504 (56,-1531,7); 4505 (14,-1347,12); 4506 (-18,-1336,13); 4507 (54,-1019,23); 4508 (-954,-271,38); 4509 (-982,-410,38); 4510 (-2676,1541,65); 4511 (-2687,2058,60); 4513 (-2749,2337,73); 4514 (440,587,20); 4515 (605,353,20); 4516 (-141,469,13); 4517 (-194,270,13); 4518 (1694,395,31); 4519 (2767,324,9); 4520 (2767,604,9); 4521 (-85,-909,18); 4522 (93,-1283,16); 4523 (-1593,623,43); 4524 (-1142,1098,39); 4526 (-1874,161,39) |

### 3.2 Warning and prohibition signs

| Picture | Model (id) | Size / origin / facing | objdat | Placements |
|---|---|---|---|---|
| Hairpin turn `sw_hairpinL/R` | `CE_hairpinL` 3380, `CE_hairpinR` 3379 (counxref.ide, 100/0) | 1.1 x 0.1 x 2.9 m post and plate, origin at post base, faces -Y | yes | 7 + 7: L (-685,-53,69), (-840,15,32), (649,-688,13); R (1959,347,21), (-847,-38,41), (-717,-2,59); hills (573,-895,66) |
| Warning diamonds sheet `ws_roadwarnings` (4 diamonds: junction left, T junction, winding road, crossroad) | `ws_roadwarning_01` 1321 and `_05` 1320 (upper-left diamond), `_02` 1322 (lower left), `_03` 1323 (upper right), `_04` 1324 (lower right) (dynamic.ide, 50/0) | 0.1 x 0.8 x 3.0 m, origin at post middle (place at ground + 1.5), faces +X | yes | 1321: (-2390,-631,131), (-2267,-767,81); 1322: 21, e.g. (-2529,-497,85); 1323: (-2457,-628,133); 1324: (-2725,-518,9); 1320: (-2450,-580,131), (-2188,-775,62) |
| Steep grade `steepsign_SF`, `steepsign2_SF` | `vicstuff_sfe66` 10048 (embedded in a street-furniture group) | plates 0.8 x 0.3 and 1.2 x 1.2 m at 8-9 m group height | no | 1: (-2046,770,64) |
| Railroad crossing X `railxing` | `traincross1` 1373 (dynamic2.ide, with crossing lights) | model 0.5 x 5 x 5.2 m, X plate 0.8 m, faces -X | yes | 28 (20 exterior): (733,1846,7), (747,1853,7), (-1989,-585,28) |
| Railroad roundel `railxing3` | `des_trXingsign02` 16023 (countn2.ide), `trainsign01_lvs` 8548 (vegasE.ide) | 0.5 m disc on a post, model 2.4 m tall, origin mid-height | no | 16023: (724,1843,6); 8548: (2750,908,11) |
| No parking `noparking2_128` + `roadsign01_128` (NO PARKING ANYTIME) | `noparkingsign1` 1233 (dynamic.ide, 46/128) | 0.6 x 0.1 x 2.9 m post, origin mid-height, faces -Y | yes | 8: (-2595,574,15), (-2556,558,15), (315,-1410,15) |
| NO PARKING plate `NoParking_64` | `bar_barriergate1` 991 (fence gate) | embedded | no | 0 |
| Private property / trespass `sign_tresspass1/2` | `privatesign1-4` 3262-3265 (counxref.ide, 100/0) | 0.5-1.3 x 0.1 x 2.6-3.5 m, origin at post base, faces -Y | yes | 5, 5, 3, 4: (-894,-1775,83), (922,-844,93), (-923,-1714,77) |
| "Trespassers ... violators will be shot" `trespasign1_256` | `gate_autoR/L` 985/986, `plasticsgate1` 7657 | embedded in gates (1.5 x 1.0 m) | 985/986 yes | 985 (2497,2777,12), 986 (2497,2769,12), 7657 (1047,2064,12) |
| Pedestrian signal `CJ_sign6` | `CJ_TRAFFIC_LIGHT4` 1350, `_5` 1351, `GAY_TRAFFIC_LIGHT` 3855 | embedded head 0.3 x 0.3 m at z 1.6 on the poles | yes | 726 + 62 + 23: (-2204,-2492,29), (343,-136,1), (-2572,153,3) |
| Bus stop + schedule | `bussign1` 1229 | standalone 0.3 x 3.1 m | yes | 28 (17 exterior), e.g. (-2601,989,79) |
| Tram stop | `tramstop_SF` 1375 | 0.6 x 3.3 m | yes | 25: (-1868,598,36) |
| Phone sign | `phonesign` 1234 | standalone | yes | 1: (-2419,718,36) |
| Danger / "NO ACCESS ACROSS BRIDGE" (`warnsigns2`) | roadblock models above plus 4512 (-2676,1235,61), 4525 (-1811,392,18), 4527 (-1010,944,35) | 1.3 x 3.5 m board | no | as 3.1 |
| Detour arrow `CJ_DETOUR` | `DYN_ROADBARRIER_3` 1425, `_4` 1423 | 0.9 x 0.4 x 0.7 m barricade | yes | **0 placements** |
| Hazard chevrons, KEEP OUT, tunnel closed | `barrierturn` 968 (4 placements), `helix_barrier` 981, `Electricgate` 969, `subwaygate` 971, `airportgate` 980, `tunnelentrance` 972, `roadworkbarrier1` 1228 | embedded | mixed | 0 except 968 |
| Airport / car park / runway | `ap_runwaysigns*` on 10768, 10816, 10817, 10819, 5032, 5044; `ws_aircarparksign1`, `exit_noexit128`, `drivecare_64` on 10778-10786, 8041, 8042 | embedded, airfields only | | airports |
| Interior notices | gta_int ids 14574, 14597, 14599, 14636, 14851, 14886, 14887 | interiors | | not road signs |

### 3.3 Blank boards that take game-drawn text

| Model (id) | Size | Notes | Placements |
|---|---|---|---|
| `gen_roadsign1` 1311, `gen_roadsign2` 1312 (dynamic.ide, 150/32896) | gantry 15.2 / 26.3 x 0.6 x 8.4 m, blank dark-blue board `roadsignbackground128` | text is 2dfx on a nearby road model | 15, 11: (2529,-1778,17), (-1905,594,38) |
| `vgs_roadsign1` 3513, `vgs_roadsign02` 3514, `vgs_roadsign03` 7246 | 20 x 0.5 x 8.4 m | same | 15 + 1 + 1 (Las Venturas) |
| `cxrf_desertsig` 3337, `cxrf_frway1sig` 3336 | 0.4 x 2.5 x 4.7 / 1.5 x 8.7 x 7.3 m | blank teal board `roadsback01_LA` (seen) | 65, 32: (-304,812), (-386,548) |
| `lamotsig1_LA` 3754, `lamotsig2_LA` 3757, `vegasmotsignCJ` 1540, `sf_frwaysig` 3818, `sf_frwaysig_half` 3856 | large gantries | `sf_frwaysig_half` carries 2dfx text | 17, 15, 16, 6, 2 |
| `CE_roadsign1` 3335 | 2.5 x 0.6 x 3.0 m | blank green board, no text of its own | 109: (-830,1406,13) |
| `vegstreetsign1/2` 3467/3468, `Sunset04_LAw2` 6354 | 0.9 x 0.4 x 1.4 m | street name boards | 0 / 0 / 1 |

## 4. Standalone versus embedded

Standalone, placeable anywhere (measured): `CE_hairpinL/R`, `ws_roadwarning_01-05`, `noparkingsign1`, `privatesign1-4`,
`bussign1`, `tramstop_SF`, `phonesign`, `trainsign01_lvs`, `des_trXingsign02`, `CE_roadsign1`, `gen_roadsign1/2`
(need text). `traincross1` is a crossing set with lights. Embedded only: STOP, pedestrian signals.
Not present in any form: STOP on a post, YIELD, ONE WAY, DO NOT ENTER, speed limit.

## 5. 2dfx road-sign text (all 489, appendix A)

- 207 models carry them; positions are in world space; the board is a separate model placed by the stock map.
- Texts are destinations, "Welcome to <town> Est. Pop. <n>", "FREEWAY ENTRANCE" and similar. Searched for STOP,
  YIELD, ONE WAY, SPEED, LIMIT, MPH, SCHOOL, SLOW, TURN, ENTRY, DETOUR, CLOSED: only
  - `NO_SPEEDING | PATROL_CARS | OPERATING` on `gsfreeway4_lan` (1597,-1556,35), `gsfreeway5_lan` (1570,-1519,42),
    `gsfreeway7_lan` (1602,-1742,35);
  - `RESTRICTED_AREA | No_Unauthorized | Access_Allowed` on `cen_bit_20`;
  - `SAN_FIERRO | Scenic_Route | LEAFY_HOLLOW` on `cuntwland54b`; `FREEWAY | ENTRANCE` on `cunte_roads17`, `cunte_roads25`,
    `s_bit_15`, `s_bit_16`, `se_bit_16`, `se_bit_17`, `road06_sfe`.
- Digits appear only as Est. Pop. counts and "Bone County 2".
- Road sections: the 207 carriers use 268 texture names, all road, kerb, ground and wall surfaces plus blank sign
  backs (seen). None has a sign picture with a number, so no road section has a speed-limit board modelled in.

## 6. The owner's lead: highways toward San Fierro

Searched: exterior placements in the country (`countryw`, `countrys`, `countn2`, `countrye`, `countryn`), San Fierro
(`sfs`, `sfse`, `sfw`, `sfn`, `sfe`) and LA files for model names containing sign/post/marker/reflect/warn/speed/limit/
stop/hairpin/bollard/barrier/mailbox/cone/`sw_`/`cxrf_` (583 names). Sign-like objects found on those roads, each
picture seen:

- `CE_hairpinL/R` (7 + 7; Flint County, Red County, Las Colinas hills);
- `ws_roadwarning_01-05` (27 diamonds, mostly west of San Fierro: x -2529..-2188, y -497..-775, plus (-2725,-518));
- `privatesign1-4` (Flint County, (-894,-1775,83));
- `CE_roadsign1` (109 blank green boards), `cxrf_desertsig` (65), `cxrf_frway1sig` (32), `cxrf_Aldea` (7, an arrow board
  "ALDEA MALVADA, THE LOST PUEBLO", seen); the readable destination and "Welcome to Palomino Creek / Blueberry /
  Dillimore / Montgomery Est. Pop." texts are 2dfx on `cunte_roads*`; "Flint_Intersecti / Flint_Range" is 2dfx too;
- reflector posts (`ws_ref_bollard`, 260), lamp posts, mailboxes, traffic cones: not signs.

Nothing on those roads carries a number. The likely sources of the memory are the warning diamonds, the hairpin signs,
the large green boards and the school-zone "15 M.P.H." plate that sits in the traffic-light pole picture (present in
the texture, drawn by no model). Anything else would be a mod or another GTA title; within this install a speed-limit
sign is excluded to the certainty in section 8.

## 7. Recommendation for the generator

1. **Place directly**: `CE_hairpinL/R` (3380/3379) for sharp bends; `ws_roadwarning_01-05` for junction, winding and
   crossroad warnings (origin at mid-post); `traincross1` 1373 (lights) and `trainsign01_lvs` 8548 or
   `des_trXingsign02` 16023 for rail crossings; `noparkingsign1` 1233; `privatesign1-4`; `bussign1` 1229 and
   `tramstop_SF` 1375; `gen_roadsign1/2` 1311/1312 as freeway gantries with a 2dfx text carrier we write
   (`docs/research/stock-model-effects.md`); `CE_roadsign1` 3335 as a plain green post board.
2. **Generated plate is the only option** for STOP, YIELD / GIVE WAY, ONE WAY, DO NOT ENTER, NO U-TURN, speed limits,
   route shields, pedestrian and school crossings. For STOP the stock picture can be reused: texture `Stop2_64`
   (64 x 64, in `cj_barr_set_1.txd`) copied byte for byte from the user's install into the map's TXD, on a 0.8 m
   octagon plate on a generated post; never committed. For speed limits there is no usable stock picture (the
   15 M.P.H. region is lower right, u 0.5-1.0, v 0.5-1.0, of the 128 x 128 `Tafficlights` atlas, school zone only);
   use our own bundled fonts (the existing name-board route) or 2dfx text for ASCII boards.
3. Do not rely on the roadblock models: large island barricades, fixed layouts.

## 8. Certainty

- Seen: every texture except the 1,348 vehicle/ped/weapon/screen pictures and the three D3D8 files in section 2.
  At 72 px a small sign inside a big atlas could be missed; mitigated by the 96 px second pass over all name-hinted
  textures and by the all-DFF material scan. Residual risk: a sign inside a neutrally named, visually unremarkable
  atlas. Low.
- Measured: model-to-texture mapping, UV regions, bounds, placements, 2dfx texts, object.dat rows.
- Not tested in game: appearance, facing after placement rotation, objects spawned by variable-operand scripts.

## Appendix A: all stock 2dfx road-sign texts

Columns: carrier model, sign position (world x,y,z), board size in metres, lines joined by `|` (`_` = space; `^ > < # } %` are
font glyphs, mostly arrows). 489 entries.

```
airtun1_las	(1531,-2673,16)	5.0x2.5	Bluffs_^ | Downtown_^ | Mulholland_^ | 
airtun1_las	(1529,-2681,16)	5.0x2.5	Willowfield_^ | Ganton_^ |  | 
airtun1_las	(1529,-2687,16)	5.0x2.5	Ocean_Docks_^ | Pl._D_Seville^ | East_Beach^ | 
airtun1_las	(1531,-2667,16)	5.0x2.5	}_Airport__^ | Commerce^ | Verona_Beach^ | 
airtun3_las	(2059,-2673,20)	5.0x2.5	Bluffs_^ | Downtown_^ | Mulholland^ | 
airtun3_las	(2057,-2681,20)	5.0x2.5	Willowfield_^ | Ganton_^ |  | 
airtun3_las	(2057,-2687,20)	5.0x2.5	Ocean_Docks_^ | Pl._D_Seville_^ | East_Beach_^ | 
airtun3_las	(2059,-2667,20)	5.0x2.5	}_Airport_^ | Commerce_^ | Verona_Beach_^ | 
bchcostair_las	(1342,-2566,20)	5.0x2.5	Bluffs^ | Downtown_^ | Mulholland_^ | Vinewood_^
bchcostair_las	(1335,-2563,20)	5.0x2.5	Willowfield_^ | Ganton_^ |  | 
bchcostair_las	(1329,-2563,20)	5.0x2.5	Ocean_Docks_^ | Pl._D_Seville^ | East_Beach^ | 
bchcostair_las	(1349,-2566,20)	5.0x2.5	Commerce__^ | }_Airport_(T1) | }_Airport(T2)__*
bchcostair_las	(1342,-2357,20)	5.0x2.5	Bluffs_^ | Downtown_^ | Mulholland^ | Vinewood^
bchcostair_las	(1335,-2355,20)	5.0x2.5	Ocean_Docks_^ | Pl._D_Seville^ | East_Beach^ | 
bchcostair_las	(1329,-2355,20)	5.0x2.5	Conference_> | }_Airport_(T2) | Santa_Maria_> | Verona_Beach_>
bchcostair_las	(1349,-2357,20)	5.0x2.5	Commerce__^ | }_Airport_(T1) | Idlewood_^ | Glenpark_^
bchcostrd1_las	(2157,-2569,20)	5.0x2.5	}_Airport__^ | Commerce_^ | Verona_Beach_^ | 
bchcostrd1_las	(2163,-2569,20)	5.0x2.5	Bluffs_^ | Downtown_^ | Mulholland_^ | 
bchcostrd1_las	(2171,-2571,20)	5.0x2.5	Willowfield_^ | Ganton^ |  | 
bchcostrd1_las	(2177,-2571,20)	5.0x2.5	Ocean_Docks> | Pl._D_Seville^ | EAST_BEACH^ | 
bchcostrd4_las	(1261,-2450,16)	5.0x2.5	Bluffs_^ | Temple^ | Market_^ | Mulholland_^
bchcostrd4_las	(1257,-2457,16)	5.0x2.5	}_Airport_(T1) | }_Airport_(T2) | Willowfield_> | 
bchcostrd4_las	(1256,-2463,16)	5.0x2.5	Ocean_Docks> | Pl._D_Seville^ | East_Beach_> | Ganton_>
bchcostrd4_las	(1262,-2444,16)	5.0x2.5	Conference_^ | Marina_^ | Santa_Maria_^ | Verona_Beach_^
bchcostrd4fuk_las	(1070,-2315,20)	5.0x2.5	Bluffs_^ | Temple_^ | Market_^ | Mulholland_^
bchcostrd4fuk_las	(1062,-2317,20)	5.0x2.5	}_Airport_(T1) | }_Airport_(T2) | Willowfield_> | 
bchcostrd4fuk_las	(1057,-2321,20)	5.0x2.5	Ocean_Docks_> | Pl._D_Seville^ | East_Beach_> | Ganton_>
bchcostrd4fuk_las	(1075,-2311,20)	5.0x2.5	Conference_^ | Marina_^ | Santa_Maria^ | Verona_Beach_^
bchcostrd6_las2	(2841,-2010,18)	5.0x2.4	LAS_COLINAS_^ | EAST_BEACH_^ |  | 
bchcostrd6_las2	(2835,-2010,18)	5.0x2.4	GANTON_< |  |  | 
bchcostrd6_las2	(2828,-2007,18)	5.0x2.4	AIRPORT_} | WILLOWFIELD_^ |  | 
bchcostrd6_las2	(2821,-2007,18)	5.0x2.4	COMMERCE_^ | VERONA_BEACH_^ |  | 
bchcostrd6v_las2	(2662,-2172,18)	5.0x2.4	LAS_COLINAS_^ | EAST_BEACH_^
bchcostrd6v_las2	(2662,-2166,18)	5.0x2.4	GANTON_< | WILLOWFIELD_%
bchcostrd6v_las2	(2665,-2159,18)	5.0x2.4	}_^ | WILLOWFIELD_^ |  | 
bchcostrd6v_las2	(2665,-2153,18)	5.0x2.4	COMMERCE_^ | VERONA_BEACH_^ |  | 
casinoblock2	(2512,2127,17)	10.0x2.7	____TOP_HEAVY | ___GIRLS_DAILY
casinoblock2	(2503,2127,17)	7.7x2.7	______!FREE! | __XXX_LAPDANCE
cen_bit_08	(-456,2014,62)	2.4x1.4	Las_Brujas | Ghost_Town_< | 
cen_bit_08	(-434,2039,62)	2.4x1.4	Las_Brujas | Ghost_Town_> | 
cen_bit_08	(-530,1989,62)	2.4x1.4	SHERMAN_DAM | 
cen_bit_20	(-92,2072,20)	2.4x1.4	RESTRICTED_AREA | No_Unauthorized | Access_Allowed
cenwhiltest5	(614,-716,14)	2.2x1.1	Welcome_to | RED_COUNTY
cenwhiltest5	(696,-805,39)	2.2x1.1	Welcome_to | RED_COUNTY
ceroadtemp2	(281,-944,40)	2.2x1.1	^_Rodeo | <_Richman
ceroadtemp2	(372,-768,18)	2.2x1.1	Welcome_to | RED_COUNTY
cs_roads02	(-2901,-1208,11)	2.4x1.3	 | Whetstone_Bridge | 
cs_roads09	(-2402,-2269,18)	2.4x1.4	SAN_FIERRO_> | Foster_Valley
cs_roads09	(-2334,-2236,21)	2.4x1.3	 | Mount_Chiliad_> | 
cs_roads10	(-2259,-2219,35)	2.4x1.4	FLINT_COUNTY_> | Leafy_Hollow
cs_roads10	(-2258,-2197,37)	2.4x1.4	SAN_FIERRO_^ | Angel_Pine_<
cs_roads13	(-1758,-1689,36)	2.4x1.3	 | __Flint_Bridge | 
cs_roads17	(-2424,-2463,39)	2.4x1.4	FLINT_COUNTY_> | Angel_Pine | Leafy_Hollow | SAN_FIERRO_^
cs_roads29	(-1204,-2879,69)	2.4x1.3	 | __Oram_Bridge | 
cunte_flyover2	(1562,-446,40)	3.5x1.3	^_Los_Santos
cunte_roads01	(1387,450,21)	2.2x1.1	<_Blueberry | >_Palomino_Creek
cunte_roads01	(1352,418,21)	2.2x1.1	Welcome_to | MONTGOMERY | Est._Pop._3623
cunte_roads02	(1685,-122,37)	2.2x1.1	Welcome_to | RED_COUNTY
cunte_roads04	(565,-138,37)	2.2x1.1	^_Blueberry | >_Fallow_Bridge | <_Dillimore
cunte_roads05	(1720,-665,49)	3.5x1.3	#_Mulholland | ^_Montgomery
cunte_roads05a	(521,-96,38)	2.2x1.1	<_Montgomery | ^_Dillimore | >_Blueberry
cunte_roads07	(1200,-187,40)	2.2x1.1	<_Blueberry | >_Palomino_Creek | >_Montgomery
cunte_roads07	(1184,-154,42)	2.2x1.1	^_Blueberry | <_Mulholland | <_Dillimore
cunte_roads07	(1146,-186,43)	2.2x1.1	^_Palomino_Creek | >_Mulholland | >_Dillimore
cunte_roads08	(527,172,23)	2.2x1.1	<_Blueberry | >_Fallow_Bridge | >_Mongomery
cunte_roads08	(551,277,18)	2.2x1.1	^_Blueberry | <_Dillimore
cunte_roads08	(609,330,21)	2.2x1.1	<_Montgomery | >_Dillimore | >_Blueberry
cunte_roads10	(1061,471,22)	2.2x1.1	<_Blueberry | >_Palomino_Creek
cunte_roads10	(1198,357,21)	2.2x1.1	Welcome_to | MONTGOMERY | Est._Pop._3623
cunte_roads11	(-153,235,11)	2.2x1.1	>_Bone_County | <_Flint_County
cunte_roads11a	(170,54,3)	2.2x1.1	>_Blueberry | ^_Montgomery | ^_Fallow_Bridge
cunte_roads12	(-213,193,11)	2.2x1.1	^_Bone_County | >_Blueberry | >_Montgomery
cunte_roads12	(-214,230,13)	2.2x1.1	Welcome_to | RED_COUNTY
cunte_roads13	(371,-134,4)	2.2x1.1	Welcome_to | BLUEBERRY | Est._Pop_1309
cunte_roads13	(495,-147,36)	2.2x1.1	<_Fallow_Bridge | ^_Montgomery | >_Dillimore
cunte_roads14	(426,-414,28)	2.2x1.1	<_Fallow_Bridge | ^_Dillimore | >_Richman
cunte_roads14	(212,-360,6)	2.2x1.1	^_Dillimore | ^_Richman
cunte_roads14	(233,-348,8)	2.2x1.1	Welcome_to | BLUEBERRY | Est._Pop_1309
cunte_roads15	(304,80,4)	2.2x1.1	<_Blueberry | ^_Martin_Bridge | ^_B/Berry_Acres
cunte_roads15	(233,58,4)	2.2x1.1	<_Martin_Bridge | <_B/Berry_Acres | >_Fallow_Bridge
cunte_roads15	(460,177,12)	2.2x1.1	>_Dillimore | ^_Fallow_Bridge | ^_Montgomery
cunte_roads16	(533,-169,39)	2.2x1.1	<_Blueberry | ^_Fallow_Bridge | >_Montgomery
cunte_roads16	(476,-349,34)	2.2x1.1	<_Dillimore | >_Blueberry | ^_Richman
cunte_roads17	(2355,203,28)	2.2x1.1	<_Montgomery | ^_Freeway
cunte_roads17	(2350,328,28)	2.2x1.1	FREEWAY | ENTRANCE
cunte_roads17	(2353,272,28)	2.2x1.1	FREEWAY | ENTRANCE
cunte_roads17	(2332,239,27)	2.2x1.1	Welcome_to | PALOMINO_CREEK | Est._Pop._6836
cunte_roads17	(2348,274,32)	3.5x1.3	#_Las_Venturas | >_Los_Santos
cunte_roads18	(1221,-428,7)	2.2x1.1	>_Mulholland | #_Palomino_Creek | <_Montgomery
cunte_roads18	(1252,-516,30)	2.2x1.1	Welcome_to | RED_COUNTY
cunte_roads18	(1266,-448,10)	2.2x1.1	<_Dillimore | >_Palomino_Creek | ^_Montgomery
cunte_roads18	(1248,-360,5)	2.2x1.1	^_Mulholland | <_Palomino_Creek | >_Dillimore
cunte_roads18	(1294,-364,4)	2.2x1.1	>_Montgomery | %_Dillimore | <_Mulholland
cunte_roads23	(1684,296,26)	3.5x1.3	#_Los_Santos
cunte_roads25	(2595,35,28)	2.2x1.1	^_Las_Colinas | ^_Freeway
cunte_roads25	(2658,32,27)	2.2x1.1	FREEWAY | ENTRANCE
cunte_roads25	(2855,48,21)	2.2x1.1	FREEWAY | ENTRANCE
cunte_roads25	(2598,50,28)	2.2x1.1	Welcome_to | PALOMINO_CREEK | Est._Pop._6836
cunte_roads25	(2845,46,25)	3.5x1.3	#_Las_Venturas | ^_Palomino_Creek
cunte_roads25	(2661,39,32)	3.5x1.3	#_Los_Santos
cunte_roads26	(1636,158,40)	3.5x1.3	^_Las_Venturas | #_Palomino_Creek
cunte_roads26	(1654,303,36)	3.5x1.3	^_Los_Santos | #_Palomino_Creek
cunte_roads26	(1675,389,31)	2.2x1.1	Welcome_to | RED_COUNTY
cunte_roads26	(1654,303,36)	3.5x1.3	^_Los_Santos
cunte_roads29	(-53,-866,16)	2.2x1.1	Welcome_to | RED_COUNTY
cunte_roads30	(23,-698,7)	2.2x1.1	^_Blueberry | >_Richman | >_Dillimore
cunte_roads30	(38,-600,6)	2.2x1.1	^_Beacon_Hill | <_Dillimore | <_Richman
cunte_roads31	(70,-657,6)	2.2x1.1	<_Flint_County | >_Blueberry
cunte_roads33	(-256,244,11)	2.2x1.1	<_Bone_County | >_Flint_County | ^_Blueberry | ^_Montgomery
cunte_roads35	(-943,-258,39)	2.2x1.1	^_Martin_Bridge | >_Dillimore | >_Blueberry
cunte_roads35	(-945,-180,47)	2.2x1.1	^_Flint_County | <_Blueberry
cunte_roads35	(-904,-237,39)	2.2x1.1	<_Flint_County | >_Martin_Bridge
cunte_roads35	(-936,-225,41)	2.2x1.1	Welcome_to | RED_COUNTY
cunte_roads38	(873,-570,20)	2.2x1.1	^_Montgomery | ^_Palomino_Creek
cunte_roads38	(869,-555,20)	2.2x1.1	Welcome_to | DILLIMORE | Est._Pop._2130
cunte_roads40	(2902,-619,16)	3.5x1.3	^_Las_Venturas | #_Palomino_Creek
cunte_roads40	(2908,-621,12)	2.2x1.1	Welcome_to | RED_COUNTY
cunte_roads42	(2694,-270,35)	3.5x1.3	^_Los_Santos | #_Las_Colinas
cunte_roads43	(2777,-76,41)	3.5x1.3	^_Las_Venturas | #_Los_Santos
cunte_roads44	(2748,197,30)	3.5x1.3	^_Los_Santos | #_Palomino_Creek
cunte_roads46	(2340,326,38)	3.5x1.3	^_Las_Venturas | #_Palomino_Creek
cunte_roads47	(2316,207,27)	2.2x1.1	>_Palomino_Creek | <_Freeway
cunte_roads47	(2206,313,38)	3.5x1.3	^_Los_Santos | #_Palomino_Creek
cunte_roads49	(1809,282,27)	3.5x1.3	#_Las_Venturas | ^_Los_Santos
cunte_roads50	(1960,48,34)	2.2x1.1	^_Montgomery | <_Dillimore
cunte_roads50	(2170,49,28)	2.2x1.1	^_Montgomery | ^_Dillimore
cunte_roads50	(2141,33,28)	2.2x1.1	Welcome_to | PALOMINO_CREEK | Est._Pop._6836
cunte_roads51	(1864,43,37)	2.2x1.1	>_Dillimore | ^_Palomino_Creek
cunte_roads52	(1570,132,31)	2.2x1.1	>_Montgomery | ^_Blueberry | ^_Dillimore
cunte_roads54	(1324,-49,37)	2.2x1.1	>_Montgomery | ^_Blueberry | ^_Dillimore
cunte_roads54	(1287,-101,38)	2.2x1.1	<_Montgomery | ^_Palomino_Creek
cunte_roads59	(-8,-198,3)	2.2x1.1	Welcome_to | BLUEBERRY | Est._Pop._1309
cunte_roads60	(-260,-152,4)	2.2x1.1	>_Martin_Bridge | <_Dillimore
cunte_roads61	(-310,-43,2)	2.2x1.1	<_Blueberry | ^_Dillimore
cunte_roads62	(1905,1,36)	2.2x1.1	>_Palomino_Creek | <_Montgomery
cunte_roads66	(1505,132,33)	2.2x1.1	<_Palomino_Creek | >_Blueberry | >_Dillimore
cunte_roads66	(1493,75,31)	2.2x1.1	<_Montgomery | ^_Palomino_Creek
cunte_roads66	(1402,190,21)	2.2x1.1	^_Palomino_Creek | ^_Dillimore
cunte_roads66	(1429,196,22)	2.2x1.1	Welcome_to | MONTGOMERY | Est._Pop._3623
cunte_roads68	(-288,-298,5)	2.2x1.1	<_Martin_Bridge | <_Blueberry | >_Dillimmore | >_Flint_County
cunte_roads71	(1415,435,21)	2.2x1.1	<_Montgomery | ^_Blueberry
cunte_roads72	(1337,456,21)	2.2x1.1	>_Montgomery | ^_Palomino_Creek
cunte_roads73	(1032,519,21)	2.2x1.1	<_Montgomery | ^_Blueberry
cunte_roads73	(1014,437,21)	2.2x1.1	>_Montgomery | ^_Palomino_Creek
cunte_roads75	(676,322,21)	2.2x1.1	>_Bone_County | >_Hunter_Quarry | ^_Blueberry
cunte_roads76	(363,-583,41)	2.2x1.1	^_Dillimore | >_Richman | <_Blueberry | <_Montgomery
cunte_roads78	(487,-599,37)	2.2x1.1	<_Richman | >_Blueberry | >_Montgomery
cunte_roads78	(637,-666,19)	2.2x1.1	<_Dillimore | >_Vinewood | >_Richman
cunte_roads78	(670,-675,17)	2.2x1.1	>_Blueberry | ^_Vinewood | ^_Richman
cunte_roads79	(693,-677,17)	2.2x1.1	Welcome_to | DILLIMORE | Est._Pop._2130
cunte_roads79	(655,-703,16)	2.2x1.1	<_Dillimore | >_Vinewood | >_Richman
cunte_roads79	(670,-703,17)	2.2x1.1	>_Richman | ^_Vinewood | ^_Richman
cunte_roads83	(510,-407,29)	2.2x1.1	^_Blueberry | >_Fallow_Bridge | <_Richman
cunte_roads83	(607,-424,20)	2.2x1.1	Welcome_to | DILLIMORE | Est._Pop._2130
cunteroads_58	(-187,-321,3)	2.2x1.1	^_Martin_Bridge | ^_B/Berry_Acres | <_Panopticon
cunteroads_58	(-279,-203,3)	2.2x1.1	^_Martin_Bridge | >_Blueberry
cunteroads_58	(-295,-211,3)	2.2x1.1	>_The_Panopticon | ^_Flint_County | ^_Dillimmore
cuntetownrd1	(1273,-56,35)	2.2x1.1	<_Palomino_Creek | >_Blueberry | >_Dillimore
cuntetownrd1	(1255,133,21)	2.2x1.1	Welcome_to | MONTGOMERY | Est._Pop._3623
cuntsrod01	(-1740,-2594,53)	2.4x1.4	SAN_FIERRO_% | Angel_Pine_#
cuntwland50b	(-80,-1432,20)	5.1x2.2	>_Blueberry | >_Beacon_Hill | >_Leafy_Hollow
cuntwland50b	(-85,-1428,20)	5.1x2.1	^_LOS_SANTOS
cuntwland50b	(-103,-1408,20)	5.2x2.3	^_FLINT_COUNTY | ^_WHETSTONE | ^_SAN_FIERRO
cuntwland54b	(-32,-1527,3)	2.3x1.2	SAN_FIERRO | Scenic_Route | LEAFY_HOLLOW
cuntwland65b	(-321,-2189,30)	2.5x1.4	San_Fierro | Whetstone | Angel_Pine | Mount_Chiliad
cuntwroad08	(-318,-1762,22)	4.2x1.4	SAN_FIERRO | MOUNT_CHILIAD
cuntwroad08	(-342,-1958,31)	4.2x1.4	LOS_SANTOS | 
cuntwroad17	(-369,-2172,51)	4.2x1.4	LOS_SANTOS | Flint_Intersecti | Flint_Range
cuntwroad17	(-292,-2099,46)	4.0x1.3	Back_O_Beyond | Leafy_Hollow
cuntwroad23	(-117,-991,30)	3.9x1.1	BLUEBERRY_> | DILLIMORE_> | Easter_Tunnel_^
cuntwroad23	(-136,-979,32)	4.1x1.2	Blueberry_< | Dillimore_< | Back_O'_Beyond_^ | LOS_SANTOS_^
cuntwroad68	(-134,-1315,8)	4.0x1.3	SAN_FIERRO> | 
cuntwroad71	(-16,-1521,7)	4.0x1.1	LOS_SANTOS | 
des_stmedicentre_	(-327,1056,22)	5.7x2.3	___FORT_CARSON | MEDICAL_CENTER
exclbrsign01_lvs	(2106,1007,33)	12.0x4.0	The_Dark_Duke | vs | Arthur_Swords
exclbrsign01_lvs	(2106,1007,38)	12.0x4.0	_Knightly_at | _Come-A-Lot
exclbrsign01_lvs	(2106,1007,29)	12.0x4.0	Lances | and | Spiky_Balls!
freeway10_lan2	(1420,-936,43)	5.4x1.8	>_Mulholland
freeway10_lan2	(1419,-942,43)	5.4x2.5	^_Vinewood | ^_Rodeo
freeway10_lan2	(1416,-949,43)	5.4x2.5	^_Glen_Park | ^_Las_Colinas | ^_E._Los_Santos
freeway10_lan2	(1415,-955,43)	5.4x2.5	>_Freeway_S | >_El_Corona | >_}_Airport
freeway11_lan2	(1927,-1027,40)	4.0x2.3	^_E._Los_Santos | ^_Jefferson | ^_East_Beach
freeway11_lan2	(1929,-1022,40)	4.0x2.3	>_Freeway_N&S | ^_Mulholland | ^_Vinewood
freeway1_lan2	(1691,-708,55)	5.0x2.3	>_Los_Santos_E&W | >_Downtown_LS | >_Vinewood
freeway1_lan2	(1698,-709,55)	4.8x2.3	^_Freeway_S | ^_El_Corona | ^_}_Airport
freeway1_lan2	(1658,-821,65)	4.8x2.3	<_Los_Santos_E | <_Las_Colinas | <_East_Beach
freeway1_lan2	(1653,-817,65)	5.0x2.3	^_Los_Santos_W | ^_Downtown_LS | ^_Vinewood
freeway2_lan2	(1818,-976,46)	4.8x2.3	^_Freeway_N | ^_Montgomery | ^_LAS_VENTURAS
freeway2_lan2	(1814,-982,46)	4.8x2.3	<_Freeway_S | <_El_Corona | <_}_Airport
freeway3_lan2	(1489,-973,44)	4.8x2.3	<_Freeway_N | <_Montgomery | <_LAS_VENTURAS
freeway3_lan2	(1485,-980,44)	5.0x2.3	^_Freeway_S | ^_El_Corona | ^_}_Airport
freeway4_lan2	(1636,-1239,57)	5.0x2.3	>_Los_Santos_E&W | >_Vinewood | >_Las_Collinas
freeway4_lan2	(1629,-1238,57)	4.8x2.3	^_Montgomery | ^_LAS_VENTURAS | 
freeway5_lan2	(1668,-1149,65)	5.0x2.3	^_Los_Santos_E | ^_Las_Colinas | ^_East_Beach
freeway5_lan2	(1663,-1145,65)	4.8x2.3	<_Los_Santos_W | <_Mulholland | <_Vinewood
gsfreeway2_lan	(1711,-1534,28)	5.0x2.5	^_IDLEWOOD | ^_GLEN_PARK | ^_JEFFERSON | 
gsfreeway2_lan	(1709,-1528,28)	5.0x2.5	^_E._LOS_SANTOS | ^_LOS_FLORES | ^_EAST_BEACH | 
gsfreeway3_lan	(1708,-1492,28)	5.0x2.5	<_OCEAN_DOCKS | <_AIRPORT | <_SANTA_MARIA | 
gsfreeway3_lan	(1710,-1485,28)	5.0x2.5	RED_COUNTY_> | MULHOLLAND_> | DOWNTOWN_> | 
gsfreeway4_lan	(1614,-1655,36)	5.0x2.5	IDLEWOOD_> | GLEN_PARK_> | JEFFERSON_> | 
gsfreeway4_lan	(1607,-1655,36)	5.0x2.5	RED_COUNTY_^ | MULHOLLAND_^ | DOWNTOWN_^ | 
gsfreeway4_lan	(1597,-1556,35)	5.0x2.5	NO_SPEEDING | PATROL_CARS | OPERATING | 
gsfreeway4_lan	(1590,-1556,35)	5.0x2.5	^_OCEAN_DOCKS | ^_PLAYA_DEL_SEVI | ^_SANTA_MARIA | 
gsfreeway5_lan	(1570,-1519,42)	5.0x2.5	NO_SPEEDING | PATROL_CARS | OPERATING | 
gsfreeway5_lan	(1574,-1524,42)	5.0x2.5	<_OCEAN_DOCKS | <_AIRPORT | <_SANTA_MARIA | 
gsfreeway6_lan	(1590,-1368,35)	5.0x2.5	GLEN_PARK_> | IDLEWOOD_> | JEFFERSON_> | 
gsfreeway6_lan	(1597,-1368,35)	5.0x2.5	^_OCEAN_DOCKS | ^_AIRPORT | ^_SANTA_MARIA | 
gsfreeway7_lan	(1602,-1742,35)	5.0x2.5	NO_SPEEDING | PATROL_CARS | OPERATING | 
gsfreeway7_lan	(1595,-1742,35)	5.0x2.5	^_OCEAN_DOCKS | ^_PLAYA_DEL_SEVI | ^_SANTA_MARIA | 
gsfreeway8_lan	(1630,-1805,34)	5.0x2.5	IDLEWOOD_> | GLEN_PARK_> | JEFFERSON_> | 
gsfreeway8_lan	(1623,-1807,34)	5.0x2.5	RED_COUNTY_^ | MULHOLLAND_^ | DOWNTOWN_^ | 
lae2_roads03	(2235,-1736,19)	3.9x2.3	#_Glen_Park | >_Jefferson | ^_City_Hall
lae2_roads17	(2348,-1648,19)	4.0x2.4	>_Grove_street | <_Idlewood
lae2_roads17	(2335,-1648,19)	4.0x2.4	>_Idlewood | <_Grove_Street
lae2_roads27	(2386,-1160,34)	3.9x2.3	<_North_Rock | >_Ganton | ~_Downtown
lae2_roads27	(2387,-1154,34)	3.9x2.3	^_Mullholland | >_Palomino | %_Airport
lae2_roads44	(2499,-1601,23)	3.9x2.3	^_Downtown | ^_Commerce | ^_Market | ^_Pershing_Sq
lae2_roads44	(2499,-1607,23)	3.9x2.3	^_East_Beach | >_Willow_Field | <_Los_Santos | <_Las_Colinas
lae2_roads78	(2711,-1615,19)	3.9x2.3	<_Los_Flores | >_Del_Seville | ^_East_Beach
lae2_roads78	(2711,-1609,19)	3.9x2.3	^_Idlewood | ^_Downtown | #_El_Corona
lae2_roadscoast04	(2839,-1880,17)	3.9x2.3	^_Las_Colinas | <_Ganton | <_Commerce
lae2_roadscoast04	(2834,-1880,17)	3.9x2.3	^_Ocean_Docks | >_Willow_Field | #_Airport
lae2_roadscoast06	(2881,-1076,17)	3.9x2.3	>_Glen_Park | ^_LS_Forum | #_Los_Santos
lae2_roadscoast06	(2887,-1076,17)	3.9x2.3	^_Hankypanky | ^_Palomino | %_Montgomery
laeroad03	(2148,-1093,31)	4.0x2.5	Mulholland__^ | Freeway_North__^ | Temple_^
laeroad03	(2145,-1098,31)	4.0x2.5	E._Los_Santos__^ | East_Beach_^ | Jefferson_>
laeroad03b	(2240,-1142,32)	4.0x2.5	Los_FLores__^ | East_Beach_^
laeroad03b	(2241,-1136,32)	4.0x2.5	Downtown__^ | Freeway_North_#
laeroad10	(1860,-1502,10)	4.5x2.3	%_Airport__^ | Verdant_Bluffs_^
laeroad10	(1861,-1497,10)	4.5x2.3	Downtown_> | Commerce_> | Mulholland_^
laeroad10	(1830,-1518,10)	8.0x2.4	^Idlewood | ^Ganton | ^East_Beach
laeroad10	(1928,-1520,10)	5.4x2.5	Idlewood__> | Ganton | Pershing_Sq
laeroad10	(1928,-1513,10)	5.4x2.5	East_Beach__^ | LS_Forum
laeroad16	(2179,-1146,31)	4.0x2.3	<Vinewood | <Commerce | East_Beach> | Los_Flores>
laeroad16	(2173,-1146,31)	4.0x2.3	Ganton___^ | Idlewood_^ | Glen_Park_>
laeroad23	(1819,-1178,30)	4.0x2.5	Freeway_North__^ | Market__^ | Commerce__<
laeroad23	(1818,-1184,30)	4.0x2.5	Freeway_South_> | Idlewood__> | Las_Colinas_^
laeroad37	(1819,-1647,20)	4.0x2.3	El_Corona__^ | Airport_}__^
laeroad37	(1825,-1648,20)	4.0x2.3	Freeway_East_# | Downtown_^ | Ganton_>
laeroad47	(2117,-1518,14)	5.0x3.0	^_Airport_} | ^_Verdant_Bluffs
laeroad47	(2119,-1513,14)	5.0x3.0	>_Downtown | ^_Mulholland
laeroad47	(2107,-1533,14)	6.0x3.0	^_LS_Forum | ^_East_Beach
laroads_042e_las	(1638,-2064,28)	5.0x2.5	Bluffs_^ | Downtown_^ | Mulholland^ | Vinewood_^
laroads_042e_las	(1634,-2057,28)	5.0x2.5	Ocean_Docks_^ | Pl._D_Seville^ | East_Beach^ | 
laroads_042e_las	(1629,-2053,28)	5.0x2.5	}_Airport_^ | Marina_^ | Santa_Maria^ | Verona_Beach_^
laroads_042e_las	(1642,-2068,28)	5.0x2.5	Commerce__^ | Idlewood_^ | Glen_park_^ | Little_Mexico_^
laroads_042e_las	(1640,-1906,32)	5.0x2.5	Ocean_Docks_^ | Airport_^ | East_Beach^ | 
laroads_042e_las	(1634,-1908,32)	5.0x2.5	}_Airport_^ | Marina^ | Santa_Maria^ | Verona_Beach_^
laroads_042e_las	(1654,-1906,32)	5.0x2.5	Commerce__^ | Idlewood_^ | Glen_park^ | Little_Mexico_^
laroads_042e_las	(1647,-1907,32)	5.0x2.5	Bluffs_^ | Downtown_^ | Mulholland_^ | Vinewood^
laroadsbrk_05_las	(1057,-1981,20)	5.0x2.5	Bluffs_^ | Temple_^ | Market_^ | Mulholland_^
laroadsbrk_05_las	(1050,-1977,20)	5.0x2.5	}_Airport_(T1) | }_Airport_(T2) | Willowfield_> | 
laroadsbrk_05_las	(1044,-1977,20)	5.0x2.5	Ocean_Docks_> | Pl._D_Seville^ | East_Beach_> | Ganton_>
laroadsbrk_05_las	(1063,-1981,20)	5.0x2.5	Conference_^ | Marina_^ | Santa_Maria_^ | Verona_Beach_^
laroadsx_04_las	(1370,-2161,20)	5.0x2.5	Bluffs_^ | Downtown_^ | Mulholland_^ | Vinewood_^
laroadsx_04_las	(1366,-2154,20)	5.0x2.5	Ocean_Docks_^ | Pl._D_Seville^ | East_Beach^ | 
laroadsx_04_las	(1362,-2150,20)	5.0x2.5	}_Airport_(T1) | Marina_^ | Santa_Maria_^ | Verona_Beach_^
laroadsx_04_las	(1375,-2165,20)	5.0x2.5	Commerce__^ | Idlewood_^ | Glen_park_^ | Little_Mexico_^
lawroads_law01	(1048,-1890,19)	4.0x2.5	<_Bluffs | <_El_Corona | %_Airport
lawroads_law01	(1062,-1891,19)	4.0x2.5	^_Market | >_City_Hall | >_Idlewood
lawroads_law05	(800,-1424,19)	4.0x2.5	^_Vinewood | %_Richman | #_Temple
lawroads_law05	(795,-1424,19)	4.0x2.5	^_Santa_Maria | ^_Verona_Beach | <_Market
lawroads_law12	(1343,-1426,19)	4.0x2.5	^_Bluffs | ^_Conference | >_Market
lawroads_law12	(1357,-1426,19)	4.0x2.5	^_Temple | >_Downtown | <_Vinewood
lawroads_law16	(859,-1770,20)	4.0x2.5	^_Rodeo | >_Vinewood | #_Richman
lawroads_law16	(858,-1783,20)	4.0x2.5	^_Conference | <_Marina | %_Market
lawroads_law21	(1312,-1684,19)	4.0x2.5	^_Mulholland | <_Marina | <_Rodeo
lawroads_law21	(1299,-1683,19)	4.0x2.5	%_Airport | >_Santa_Maria | >_Verona_Beach
n_bit_07	(-785,2740,47)	2.4x1.4	>_La_Payasadas | <_El_Quebrados
n_bit_08	(-439,2710,64)	2.4x1.4	Welcome_to | Las_Payasadas | Est._Pop._211
ne_bit_06	(-13,2651,65)	2.4x1.4	Welcome_to | Las_Payasadas | Est._Pop._211
ne_bit_07	(222,2742,60)	2.4x1.4	Jamieson_Gorge | Bridge
ne_bit_08	(416,2710,62)	2.4x1.4	<_Las_Payasadas | >_Octane_Springs
ne_bit_08	(342,2726,61)	2.4x1.4	Jamieson_Gorge | Bridge
ne_bit_11	(873,2540,32)	2.4x1.4	Fort_Carson_^ | Octane_Springs_^ | LAS_VENTURAS_<
ne_bit_11	(894,2625,16)	4.3x1.5	La_Payasadas_# | 
ne_bit_16	(818,2510,31)	2.4x1.4	La_Payasadas_^ | LAS_VENTURAS_>
ne_bit_20	(788,1908,7)	2.4x1.4	LAS_VENTURAS_< | Las_Payasadas_< | Hunter_Quarry_>
ne_bit_20	(824,1936,9)	2.4x1.4	Hunter_Quarry_^ | Octane_Springs_> | Fort_Carson_>
ne_bit_22	(829,1768,6)	2.4x1.4	La_Payasadas_^ | LAS_VENTURAS_< | Fort_Carson_<
ne_bit_22	(791,1816,6)	2.4x1.4	<_LAS_VENTURAS | <_Las_Payasadas | >_Hunter_Quarry
ne_bit_26	(663,1840,7)	2.4x1.4	LAS_VENTURAS_^ | Las_Payasadas_> | Hunter_Quarry_>
ne_bit_26	(652,1891,7)	2.4x1.4	Fort_Carson_^ | Octane_Springs_^ | Las_Payasadas_<
ne_bit_26	(654,1918,7)	2.4x1.4	LAS_VENTURAS_> | Octane_Springs_< | Fort_Carson_<
ne_bit_26	(649,1871,7)	2.4x1.4	LAS_VENTURAS_> | Octane_Springs_< | Fort_Carson_<
nw_bit_07	(-1954,2560,54)	2.4x1.2	 | _Bayside_Tunnel | 
nw_bit_07	(-1828,2640,57)	2.4x1.4	El_Quebrados_^ | Bayside_Tunnel_<
nw_bit_08	(-1614,2662,56)	2.4x1.2	 | __El_Quebrados | 
nw_bit_08	(-1657,2715,63)	2.4x1.4	BONE_COUNTY_^ | El_Quebrados_>
nw_bit_10	(-1339,2652,52)	2.4x1.2	 | __El_Quebrados | 
nw_bit_10	(-1337,2633,54)	2.4x1.4	BONE_COUNTY_< | Las_Barrancas_>
nw_bit_18	(-1780,2064,12)	2.4x1.4	El_Quebrados_> | Bayside_Tunnel_^
nw_bit_18	(-1725,2149,21)	2.4x1.4	SAN_FIERRO_^ | El_Quebrados_# | Las_Barrancas_^
nw_bit_22	(-1678,1835,29)	2.4x1.4	SAN_FIERRO_< | El_Quebrados_^ | Las_Barrancas_<
nw_bit_22	(-1698,1836,28)	2.4x1.4	SAN_FIERRO_^ | El_Quebrados_> | Las_Barrancas_<
nw_bit_23	(-1504,1853,35)	2.4x1.4	Bayside_Tunnel_> | El_Quebrados_^
nw_bit_23	(-1482,1835,35)	2.4x1.4	Las_Barrancas_> | El_Quebrados_< | Bayside_tunnel_<
nw_bit_23	(-1514,1835,33)	2.4x1.4	SAN_FIERRO_> | Las_Barrancas_^ | El_Quebrados_^
nw_bit_24	(-1188,1814,44)	2.4x1.4	Sherman_Dam_< | Las_Barrancas_^
nw_bit_26	(-868,1980,61)	2.4x1.2	 | __Sherman_Dam | 
nw_bit_29	(-1195,1790,45)	2.4x1.4	Sherman_Dam_> | Las_Barrancas_> | El_Quebrados_<
nw_bit_29	(-1132,1811,44)	2.4x1.4	Las_Barrancas_< | El_Quebrados_> | Bayside_Tunnel_^
nwcstrd2_las2	(2330,-2248,20)	5.0x2.4	LAS_COLINAS_^ | EAST_BEACH_^
nwcstrd2_las2	(2326,-2243,20)	5.0x2.4	GANTON_< | WILLOWFIELD_<
nwcstrd2_las2	(2322,-2236,20)	5.0x2.4	}_^ | WILLOWFIELD_> | <_OCEAN_DOCKS | 
nwcstrd2_las2	(2318,-2232,20)	5.0x2.4	EL_CORONA_> | VERONA_BEACH_^ |  | 
nwcstrd2_las2	(2250,-2328,20)	5.0x2.4	LAS_COLINAS_^ | EAST_BEACH_^
nwcstrd2_las2	(2245,-2324,20)	5.0x2.4	GANTON_< | WILLOWFIELD_<
nwcstrd2_las2	(2242,-2317,20)	5.0x2.4	}_^ | WILLOWFIELD_> | COMMERCE_^ | 
nwcstrd2_las2	(2238,-2312,20)	5.0x2.4	EL_CORONA_> | VERONA_BEACH_^ |  | 
obcity1_las	(1527,-2029,37)	5.0x2.5	Ocean_Docks_^ | East_Beach^ | Pl._D_Seville^ | 
obcity1_las	(1520,-2030,37)	5.0x2.5	El_Corona_^ | Willowfield^ | Ganton_^ | 
obcity1_las	(1540,-2029,37)	5.0x2.5	Commerce_^ | Downtown_^ | Glenpark_^ | Little_Mexico_^
obcity1_las	(1534,-2030,37)	5.0x2.5	Market_^ | Temple_^ | Mulholland_^ | Vinewood_^
rdsigns4_lae03	(2737,-1268,66)	4.3x2.5	^_Hankypanky | ^_Palomino | <_Glen_Park
rdsigns4_lae03	(2723,-1268,66)	4.3x2.5	^_LS_Forum | ^_Ocean_Docks | >_Glen_Park
rdsigns4_lae05	(2673,-1086,75)	4.0x2.5	>_LS_Forum | >_Ocean_Docks | <_Palomino
rdsigns4_lae05	(2673,-1072,75)	4.0x2.5	^_Glen_Park | ^_Jefferson | <_Los_Santos
road05_lan2	(1405,-1146,30)	4.0x2.3	^_Vinewood | ^_Rodeo | >_Mulholland
road05_lan2	(1402,-1151,30)	4.0x2.3	^_Glen_Park | ^_Jefferson | >_Commerce
road06_sfe	(-1892,594,41)	3.9x2.5	^ | DOWNTOWN
road06_sfe	(-1906,595,41)	3.9x2.8	^ | FREEWAY
road_lawn12	(1312,-1153,30)	3.5x2.0	Downtown_^ | Temple_< | Market_>
road_lawn12	(1312,-1139,30)	3.5x2.0	Temple_> | Vinewood_^ | Market_<
road_lawn22	(855,-1153,30)	4.8x2.0	Temple_% | Market_> | Downtown_# | Glen_Park_^
road_lawn22	(856,-1139,30)	3.5x2.0	Richman> | Rodeo_% | Marina_<
roadfromlan2	(399,-679,27)	2.2x1.1	>_Dillimore | ^_Blueberry | ^_Montgomery
roadfromlan2	(428,-521,45)	2.2x1.1	^_Richman | <_Dillimore
roads01_law2	(158,-1528,18)	4.5x2.0	Flint_County_> | Whetstone_>
roads01_law2	(162,-1531,18)	4.5x2.0	^_Verona_Beach | <_Santa_Maria | <_Market
roads01_law2	(176,-1540,18)	4.5x2.0	Rodeo_> | Market_>
roads01_law2	(172,-1537,18)	4.5x2.0	Vinewood_^ | Downtown | Los_Santos_^
roads02_law2	(198,-1637,20)	8.5x2.0	Santa_Maria_% | Verona_Beach_% | Verdant_Bluffs_# | Airport_}_#
roads02_law2	(210,-1626,20)	8.5x2.0	Richman_# | Mullholland_# | Vinewood_> | San_Fierro_^
roads28_law2	(598,-1682,22)	3.8x2.0	Vinewood_< | Marina_^ | Verona_>
roads28_law2	(600,-1668,22)	3.8x2.0	Rodeo_^ | Richman_>
roads36_law2	(548,-1252,23)	3.8x2.0	Vinewood_^ | Temple_^ | Downtown | Los_Santos_^
roads36_law2	(542,-1240,23)	3.8x2.0	Richman_> | Santa_Maria_^ | Flint_County_#
roads40_ce	(248,-1015,58)	2.2x1.1	<_Rodeo | >_Dillimore | >_Blueberry
roads40_ce	(156,-1233,44)	2.2x1.1	^_Dillimore | >_Richman
roadssfse15	(-1679,527,45)	4.5x2.3	^ | tierra_robada
roadssfse15	(-1675,523,45)	4.5x2.3	^ | bone_county | LAS_VENTURAS
roadssfse15	(-1682,534,46)	4.5x2.3	^ | DOWNTOWN | AIRPORT
roadssfse15	(-1687,539,46)	4.5x2.3	# | FINANCIAL | DISTRICT
roadssfse25	(-1907,-816,53)	4.5x2.3	 | WHETSTONE_^ | LOS_SANTOS_^
roadssfse25	(-1900,-819,53)	4.5x2.3	 | DOWNTOWN_^ | GARCIA_^
roadssfse25	(-1894,-819,53)	4.5x2.3	 | EASTER_BASIN_> | AIRPORT_>
roadssfse25	(-1913,-816,53)	4.5x2.3	 | FOSTER_VALLEY_^ | 
roadssfse28	(-1900,-627,47)	4.5x2.3	 | DOWNTOWN_^ | GARCIA_^
roadssfse28	(-1907,-624,47)	4.5x2.3	 | WHETSTONE_^ | LOS_SANTOS_^
roadssfse28	(-1913,-624,47)	4.5x2.3	 | FOSTER_VALLEY_^ | 
roadssfse28	(-1894,-627,47)	4.5x2.3	 | CORVIN_STADIUM_# | OCEAN_FLATS_#
roadssfse29	(-2181,-346,42)	4.5x2.3	^ | DOWNTOWN | EASTER_BASIN
roadssfse29	(-2181,-352,42)	4.5x2.3	^ | AIRPORT | FOSTER_VALLEY
roadssfse29	(-2178,-338,42)	4.5x2.3	 | WHETSTONE_^ | LOS_SANTOS_^
roadssfse29	(-2178,-333,42)	4.5x2.3	 | AVISPA_^ | OCEAN_FLATS_^
roadssfse63	(-2068,-337,43)	4.5x2.3	 | WHETSTONE_^ | LOS_SANTOS_^
roadssfse63	(-2069,-330,43)	4.5x2.3	GARCIA_> | DOWNTOWN_> | OCEAN_FLATS_^
roadssfse63	(-2068,-358,43)	4.5x2.3	 | AIRPORT_^ | FOSTER_VALLEY_^
roadssfse63	(-2068,-351,43)	4.5x2.3	 | DOWNTOWN_^ | EASTER_BASIN_^
roadssfse72	(-1905,29,47)	4.5x2.3	# | GARCIA | HASHBURY
roadssfse72	(-1899,29,47)	4.5x2.3	^ | AIRPORT | FOSTER_VALLEY
roadssfse72	(-1891,26,47)	4.5x2.3	^ | CARVER_BRIDGE | BONE_COUNTY
roadssfse72	(-1885,26,47)	4.5x2.3	# | FINANCIAL | DISTRICT
roadssfse81	(-1900,-1115,47)	4.5x2.3	^ | DOWNTOWN | SAN_FIERRO
roadssfse81	(-1894,-1115,47)	4.5x2.3	# | EASTER_BAY | AIRPORT
roadssfse81	(-1907,-1112,47)	4.5x2.3	^ | WHETSTONE | FLINT_COUNTY | LOS_SANTOS
roadssfse81	(-1913,-1112,47)	4.5x2.3	# | FOSTER_VALLEY
s_bit_06_4	(-186,946,18)	2.4x1.4	Welcome_to | Fort_Carson | Est._Pop._369
s_bit_08	(149,1174,18)	2.4x1.4	Welcome_to | Fort_Carson | Est._Pop._369
s_bit_09	(-309,851,13)	2.4x1.4	_FORT_CARSON | _MEDICAL_CENTER
s_bit_10	(-107,811,22)	2.4x1.4	Hunter_Quarry_> | Fort_Carson | 
s_bit_10	(-264,798,17)	2.4x1.4	Tierra_Robada_^ | Fort_Carson | 
s_bit_10	(-304,812,17)	2.4x1.4	Tierra_Robada_> | Hunter_Quarry__< | 
s_bit_12	(204,949,29)	2.4x1.4	Hunter_Quarry_^ | Red_County_> | Octane_Springs_<
s_bit_14	(-385,554,22)	4.3x1.5	LAS_VENTURAS_^ | Red_County_#
s_bit_15	(-118,623,4)	2.4x1.0	>_Fort_Carson | <_RED_COUNTY
s_bit_15	(-167,614,4)	2.4x1.0	_FREEWAY | ENTRANCE
s_bit_15	(-128,488,12)	2.4x1.0	WELCOME__TO | BONE_COUNTY
s_bit_15	(-153,529,9)	2.4x1.0	<_Fort_Carson | >_RED_COUNTY
s_bit_15	(-122,517,10)	2.4x1.0	#_LAS_VENTURAS | 
s_bit_15	(-124,589,4)	2.4x1.0	<_SAN_FIERRO | 
s_bit_15	(-133,552,8)	2.4x1.0	<_LAS_VENTURAS | 
s_bit_15	(-151,631,4)	2.4x1.0	#_SAN_FIERRO | 
s_bit_16	(-98,534,8)	2.4x1.0	_FREEWAY | ENTRANCE
s_bit_17	(85,685,11)	4.3x1.5	Fort_Carson | Red_County_#
s_bit_17	(95,663,11)	4.3x1.5	LAS_VENTURAS_^ | Red_County_#
se_bit_03	(484,1642,16)	2.4x1.4	%_Valle_Ocultado | %_Las_Payasadas | ^_LAS_VENTURAS
se_bit_12	(253,992,30)	2.4x1.4	Fort_Carson_^ | Red_County_< | Octane_Springs_>
se_bit_12	(194,1108,18)	2.4x1.4	Octane_Springs_^ | Fort_Carson_% | Sherman_Dam__%
se_bit_16	(206,998,30)	2.4x1.4	Red_County_^ | Fort_Carson_> | Octane_Springs_<
se_bit_16	(246,948,29)	2.4x1.4	Octane_Springs_^ | Fort_Carson_< | Hunter_Quarry__>
se_bit_16	(260,857,21)	2.4x1.0	_FREEWAY | ENTRANCE
se_bit_16	(246,906,26)	2.4x1.0	#_SAN_FIERRO | 
se_bit_17	(421,766,11)	4.3x1.5	Fort_Carson | Hunter_Quarry_#
se_bit_17	(390,682,13)	2.4x1.0	_FREEWAY | ENTRANCE
se_bit_17	(402,657,17)	2.4x1.0	#_LAS_VENTURAS | 
se_bit_17	(427,621,20)	2.4x1.0	WELCOME__TO | BONE_COUNTY
sw_bit_01	(-1149,1671,26)	2.4x1.4	Bayside_Tunnel_% | Las_Barrancas_# | El_Quebrados_#
sw_bit_02	(-870,1618,29)	2.4x1.2	 | __Las_Barrancas | 
sw_bit_05	(-1061,1201,44)	4.3x1.5	TIERRA_ROBADA_^ | Las_Barrancas_^ | El_Quebrados_^
sw_bit_06	(-830,1406,15)	2.4x1.2	 | __Las_Barrancas | 
sw_bit_08	(-1084,1143,44)	4.3x1.5	BONE_COUNTY_# | Fort_Carson_# | TIERRA_ROBADA_^
sw_bit_09	(-847,1032,30)	4.3x1.5	SAN_FIERRO_# | Garver_Bridge_# | Easter_Bay | Airport_}_#
sw_bit_14	(-1117,1429,31)	4.3x1.5	SAN_FIERRO_# | Garver_Bridge_# | Easter_Bay | Airport_}_#
triadcasign_lvs	(2014,1080,20)	6.0x2.0	" | All_the_Wonders | The_Orient
triadcasign_lvs	(2014,1080,17)	6.0x2.0	and_Poker | "
vegaseroad008	(2066,1503,17)	4.3x2.7	_Old_Venturas | Redsands_East | Roca_Escalante | ____~____~
vegaseroad008	(2071,1503,17)	4.3x2.7	Julius_T_W_East | _Creek_Mall | Linden_Station | ____>____>
vegaseroad023	(2049,1484,17)	4.3x2.7	Julius_T_W_South | Rockshore_West | The_Mako_Span | ____~____~
vegaseroad023	(2044,1484,17)	4.3x2.7	_H_G_Parkway | _Airport_} | _Blackfield | ____>____>
vegaseroad023	(2066,1342,17)	4.3x2.7	Redsands_East | Roca_Escalante | Spiny_Bed | ____~____~
vegaseroad023	(2071,1342,17)	4.3x2.7	Julius_T_W_East | Linden_Station | Creek_Mall | ____>____>
vegaseroad036	(2044,1303,17)	4.3x2.7	H_G_Parkway | _Airport_} | Blackfield | ____>____>
vegaseroad036	(2049,1303,17)	4.3x2.7	Julius_T_W_South | Rockshore_West | Rockshore_East | ____~____~
vegaseroad066	(2800,1463,17)	4.3x2.7	 | Linden_Station_> | Linden_Side_> | 
vegaseroad066	(2795,1463,17)	4.3x2.7	 | _The_Strip_< | Julius_T_W_East | _Creek_Mall_~
vegaseroad067	(2277,761,17)	4.3x2.7	Rockshore_West> | Rockshore_East_~ | Linden_Side_~ | Linden_Station_~
vegaseroad067	(2277,766,17)	4.3x2.7	_The_Strip_< | _Old_Venturas_< | Redsands_East_< | Prickle_Pine_<
vegaseroad068	(2297,926,17)	4.3x2.7	_The_Strip | _Old_Venturas | _Redsands_East | ____>____>
vegaseroad068	(2297,921,17)	4.3x2.7	Rockshore_West< | Rockshore_East< | Julius_T_W_South | ____~____~
vegaseroad071	(2458,855,14)	5.6x2.7	 | _The_Strip | ____>____>
vegaseroad071	(2458,848,14)	5.6x2.7	_Airport_} | _Blackfield | _Intersection | ____~____~
vegaseroad071	(2455,831,14)	5.6x2.7	Rockshore_East> | Lindon_Station_~ | 
vegaseroad071	(2455,838,14)	5.6x2.7	Julius_T_W_East | Julius_T_W_North | _Creek | ____~____~
vegaseroad072	(2730,1212,14)	5.6x2.7	Julius_T_W_East | Julius_T_W_North | _Creek | ____~____~
vegaseroad072	(2723,1212,14)	5.6x2.7	 | _Old_Venturas | _Strip | ____%____%
vegaseroad072	(2706,1215,14)	5.6x2.7	 | _The_Strip | _Airport_} | ____>____>
vegaseroad072	(2712,1215,14)	5.6x2.7	 | _Blackfield | _Intersection | ____~____~
vegasn_motorway1	(2705,2413,14)	5.2x2.3	Spiny_Bed_| | Prickle_Pine_{ | Bone_County_2 | ____~____~
vegasn_motorway1	(2699,2411,14)	5.2x2.3	Yellow_Bell | Golf_Club_{ | Pilson | Intersection_{
vegasn_motorway1	(2688,2409,14)	5.2x2.3	Pilgrim_@ | Linden_Station_@ | Rockshore_East_| | Rockshore_West_{
vegasn_motorway1	(2682,2407,14)	5.2x2.3	Creek_# | Shopping_Mall_# | Old_Vent_Strip_# | Vrock_#
vegasnedge08	(2729,1916,14)	5.2x2.3	Creek_# | Shopping_Mall_# | Old_Vent_Strip_# | Vrock_#
vegasnedge08	(2723,1916,14)	5.2x2.3	Spiny_Bed_| | Prickle_Pine_{ | Bone_County_2 | ____~____~
vegasnedge08	(2712,1918,14)	5.2x2.3	Pilgrim_@ | Linden_Station_@ | Rockshore_East_| | Rockshore_West_{
vegasnedge08	(2706,1918,14)	5.2x2.3	 |  |  | 
vegasnroad17b	(1223,2123,14)	5.6x2.7	__^_THE_STRIP | __^_Redsands | __^_Yellow_Bell
vegasnroad17b	(1212,2126,14)	5.6x2.7	^_SOUTH_^ | VENTURAS
vegasnroad17b	(1206,2126,14)	5.6x2.7	#_AIRPORT_} | #_Blackfield | #_Whitewood
vegasnroad17b	(1229,2123,14)	5.6x2.7	_#_SAN_FIERRO | _#_BONE_COUNTY
vegasnroad19	(1785,1936,14)	5.6x2.7	#_THE_STRIP | #_AIRPORT_}
vegasnroad19	(1792,1936,14)	5.6x2.7	^_Rockshore | ^_Blackfield | ^_Randolph
vegasnroad19	(1809,1934,14)	5.6x2.7	^_VENTURAS_^ | ______NORTH
vegasnroad19	(1803,1934,14)	5.6x2.7	^_Prickle_Pine | ^_Yellow_Bell
vegasnroad21	(1785,2311,14)	5.6x2.7	^_THE_STRIP | ^_}
vegasnroad21	(1792,2311,14)	5.6x2.7	^_Rockshore | ^_Blackfield | ^_Randolph
vegasnroad21	(1803,2308,14)	5.6x2.7	^_Prickle_Pine | ^_Yellow_Bell
vegasnroad21	(1809,2308,14)	5.6x2.7	^_VENTURAS_^ | ______NORTH
vegasnroad22	(1328,2455,14)	5.6x2.7	^_} | ^_Blackfield | ^_Whitewood
vegasnroad22	(1338,2433,14)	5.6x2.7	^_THE_STRIP | ^_Redsands
vegasnroad22	(1335,2439,14)	5.6x2.7	^_Creek | ^_Old_Venturas | ^_Sobell
vegasnroad22	(1331,2450,14)	5.6x2.7	^_SOUTH_^ | VENTURAS
vegasnroad23	(1604,2458,14)	5.6x2.7	^_Creek | ^_Old_Venturas | ^_Sobell
vegasnroad23	(1607,2469,14)	5.6x2.7	^_Pilson_Interse | ^_Whitewood | ^_Blackfield | ___Stadium
vegasnroad23	(1607,2475,14)	5.6x2.7	_____SAN | #_FIERRO_#
vegasnroad23	(1604,2452,14)	5.6x2.7	#_THE_STRIP | #_}
vegasnroad622	(2640,2128,17)	3.8x1.8	<_Creek | <_Shopping_Mall
vegasnroad622	(2635,2128,17)	3.8x1.8	Old_Vent_Strip_> | VRock_>
vegasnroad624	(2800,2101,17)	4.0x2.4	Creek | Shopping_Mall_>
vegasnroad624	(2795,2101,17)	4.0x2.4	<_Old_Vent_Strip | 
vegassroad047	(1229,1255,14)	5.6x2.7	#_AIRPORT | #_Redsands
vegassroad047	(1223,1255,14)	5.6x2.7	^_Venturas_North | ^_Blackfield
vegassroad047	(1212,1257,14)	5.6x2.7	%_THE_STRIP | ^_Venturas_South
vegassroad047	(1205,1257,14)	5.6x2.7	#_BONE_COUNTY | #_Hunter_Quarry
vegaswedge03	(1294,1792,17)	4.3x2.7	<__Blackfield | <__Whitewood
vegaswedge03	(1299,1792,17)	4.3x2.7	_}_AIRPORT_> | ___Redsands_>
vegaswedge04	(1141,1834,17)	4.3x2.7	<_AIRPORT_} | <_Redsands
vegaswedge04	(1136,1834,17)	4.3x2.7	___Whitewood_> | ____Blackfield_>
vegaswedge111	(2147,2091,17)	4.3x2.7	^Roca_Escalante | <Redsands | <_AIRPORT_}
vegaswedge111	(2152,2091,17)	4.3x2.7	Old_Venturas_> | ___Creek_>
vegaswedge16	(1048,2516,18)	5.6x2.7	__^_THE_STRIP | __^_Redsands | __^_Yellow_Bell
vegaswedge16	(1056,2524,18)	5.6x2.7	_^_SAN_^ | _FIERRO
vegaswedge16	(1059,2529,18)	5.6x2.7	_^_BONE_^ | _COUNTY
vegaswedge16	(1044,2511,18)	5.6x2.7	___#_Blackfield | __#_Whitewood
vegaswedge22	(2129,2170,17)	4.3x2.7	_<__Old_Venturas | _^Venturas_South
vegaswedge22	(2124,2170,17)	4.3x2.7	_}_AIRPORT_> | ___Redsands_>
vegaswedge27	(1037,1811,17)	4.3x2.7	^_AIRPORT_} | ^_Redsands
vegaswedge27	(1037,1816,17)	4.3x2.7	<_Stadium | >_Whitewood
vgngamblsign1	(2451,2122,39)	7.7x2.7	___*STARRING* | Miss_Venturas_92
vgngamblsign1	(2451,2120,32)	3.5x4.5	__!_2_FOR_1! | _ON_ALL_DRINKS | __FREE_T-SHIRT | WITH_ALL_DANCES!
vgngamblsign1	(2451,2119,28)	3.5x1.7	_XXX
vgngamblsign1	(2449,2122,39)	7.7x2.7	___*STARRING* | Miss_Venturas_92
vgngamblsign1	(2449,2120,32)	3.5x4.5	__!_2_FOR_1! | _ON_ALL_DRINKS | __FREE_T-SHIRT | WITH_ALL_DANCES!
vgngamblsign1	(2449,2120,28)	3.5x1.7	_XXX
vgseedge05	(2723,1702,14)	5.6x2.7	 | _Old_Venturas | _Strip | ____%____%
vgseedge05	(2730,1702,14)	5.6x2.7	Julius_T_W_East | Julius_T_W_North | _Creek
vgseedge05	(2706,1705,14)	5.6x2.7	 | Julius_T_W_South | _The_Strip | ____~____~
vgseedge05	(2713,1705,14)	5.6x2.7	Linden_Station_% | Rockshore_East_~ | Rockshore_West~
```
