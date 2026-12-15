# Stock features inventory: what the base game offers, what its scripts key on, what the tool does

Date: 2026-12-15. Read-only research. Nothing was built, started or written into a game folder; no tracked file
was changed. Sources: the user's own install (`SAEARTH_SA_INSTALL`, read only), `main.scm` (3,079,599 bytes,
the PC 1.0 US file), `script.img` (79 streamed scripts), `shopping.dat`, `carmods.dat`, `handling.cfg`,
`peds.ide`, the text IPLs in `data/maps/`, the binary streamed IPLs in `models/gta3.img` and
`models/gta_int.img`, and the repo (`data/services/`, `engine/src/saearth/`, `docs/`). The disassembler used is
the local research one (`local/tools/scm/scmdis.py`, command table `local/tools/sblib/sa.json`); the whole
`main.scm` (main part and all 135 mission blocks) and all 79 streamed scripts disassembled with no unknown
command. Helper scripts are in `local/research/scripts/` (dumps were kept out of the repo and out of this
folder; this report quotes names, numbers and short fragments only).

Marks: **V** = verified, with the file/offset/label; **I** = inferred (reasoning, or read only from the
gta-reversed documentation checkout, not run). Nothing here was run in the game.

Conventions: offsets like `main@60194` are byte offsets in the main part of `main.scm`; offsets like
`CARMOD1@1584` are offsets inside the streamed script; `mission N` is the index in the mission table
(`INITIAL` = 0). "area" is the interior number the game uses (enex target interior).

## 0. Table

| Feature | Stock variants (counted) | What selects the variant | Tool today | What it would take | Mark |
|---|---|---|---|---|---|
| Mod garage | 5 garages by name (4 type-1 + 1 type-5 in the IPL); 3 kinds: normal cars (`CARMOD1`, shopping.dat "Normal Cars"), lowriders (`CARMOD2`), street racers (`CARMOD3`); 78 cars in carmods.dat (66 / 6 / 6) | The streamed script `CARMOD1` (index 66) picks the kind by WHERE the player's car stands (5 hard-coded world points) and by the car's handling-flag bits 25 (lowrider) and 26 (street racer) | Picked (`mod_garage` service, forecourt), never built; no `garage` rule; nothing starts CARMOD1 | **Large**: the script's 5 exterior points (39 floats) are stock-world coordinates and the script cannot be edited in place; needs a build-time patched copy or a plugin patch, plus a trigger design for N garages | V (script, data); I (door/type behaviour in the exe) |
| Gym | 3 gyms (GYM1 Los Santos area 5, GYM2 San Fierro area 6, GYM3 Las Venturas area 7), one street door each | Marker name GYM1/2/3 = interior; fighting style by which gym interior the player is in (main thread `GYM` @75338 launches mission 114/115/116) | GYM1 door only (`door gym GYM1`); no `shop` line, no `GYM` thread, no machine brains: an empty room | **Medium**: lift `GYM` + missions 114-116 (5.6-6.2 KB each, interior-only coordinates) and register 4 object brains; walker lacks `07CB` | V |
| Gym machines | `GYM_BIKE`, `GYM_BENCH1`, `GYM_TREADMILL`, `GYM_MAT1` in the 3 gym interiors (+1 more set at an LA interior) | Object brain by model: scripts 11-14 | not registered | **Small**: 4 `0929` registrations in our start-up | V |
| Barber | 3 shops: BARBERS (area 2), BARBER2 (area 3), BARBER3 (area 12); 7 street doors (1 / 5 / 1) | Marker name = shopping.dat section (haircut list) = worker ped (156, 177, 176) = interior geometry offset in the script | One door line: every barber pick -> BARBERS | **Small**: door lines per variant plus a deterministic variant pick; script, sections, interiors already exist | V |
| Tattoo | 3 shops: TATTOO (area 16), TATTO2 (17), TATTO3 (3); 4 street doors (2 / 1 / 1) | Marker name = shopping.dat section (20 / 15 / 13 tattoos); interior offset in script; one worker model (180) for all | One door line: every tattoo pick -> TATTOO | **Small**, same as barber | V |
| Ammu-Nation | 5 interiors AMMUN1 (area 1), 2 (4), 3 (6), 4 (7), 5 (6); street doors 2 / 4 / 4 / 0 / 1; shooting range in 4 of them | Marker name picks counter/clerk offsets in script `AMMU`; item lists in shopping.dat are identical in all 5 | AMMUN1 only for doors; the `shop` rule already starts AMMU for all 5; tiers via global 2388; no range | **Small** (variants) / **Medium** (range: lift mission 113, 17 KB) | V |
| 24/7 | 6 interiors: X7_11S (area 6), X7_11B (18), X7_11C (16), X7_11D (17), X711S2 (4), X711S3 (10); street doors 8 / 4 / 0 / 0 / 1 / 0 | Marker name only; no shopping.dat section exists for any of them | X7_11S door only; room is empty | Nothing to buy; usable content is candy/Sprunk machines and arcade cabinets (object brains) - **Small** for drinks, **Medium** for arcade | V |
| Street vending (drinks, snacks) | `CJ_EXT_SPRUNK` 28, `CJ_EXT_CANDY` 15 (street, stock count), `VENDMACH` 1, `VENDMACHFD` 1; inside: `CJ_SPRUNK1` 13, `CJ_CANDYVENDOR` 16, `VENDIN3` 1 | Object brain by model: script 8 `VENDING_MACHINE` (7 models) | Kit already places `vendmach` (id 1209), but no brain is registered, so it is a prop | **Small**: one registration covering the 7 models, and use the street models | V |
| Food stands | `ICESCART_PROP` 7, `CHILLIDOGCART` 14, `NOODLECART_PROP` 8 (stock count) | Object brain, script 9 `FOOD_VENDOR`; ped brain `HOTDOG` (script 77) for ped model 168 | Not placed, not registered | **Small** to **Medium** (needs the model, the VENDING anim block, ped model for the vendor) | V (scripts), I (anim block needs) |
| Arcade cabinets | `CJ_COIN_OP`, `_1`, `_2`, `_3`, `SWANK_CONSOLE`, `SNESISH`, `LOW_CONSOLE`: interior only (24/7s, bars, Zero, Ryder...) | Object brain script 7 `ARCADE`; asks main (global 2832 = 1, 2, 3) to launch mission 4 DUAL / 6 GRAV / 5 SHTR | Not in the tool | **Medium**: register brain + lift 3 mission blocks (12-18 KB) + answer the request in our watcher | V |
| Pool | `K_POOLTABLESM` 6 interior + 1 street | Object brain script 21 `POOL_SCRIPT` -> global 2832 = 5 -> mission 8 `POOL2` (62,754 bytes) | Not in the tool | **Medium**: brain + lift one big block | V |
| Basketball | hoops `BSKBALL_LAX` 6, `VGSXREFBBALLNET` 12, `...NET2` 7, `BSKBALLHUB_LAX01` 2 | Object brain script 15 `BASKETB` -> starts main threads `PROJECT`@101932 and `BBCHAL`@103840 by absolute offset | Service `basketball_court` picks courts; no hoops, no brain | **Large**: the script calls main-script threads at fixed offsets; they must exist at those offsets or the script be patched | V (offsets), I (effort) |
| Casino | Slots (`KB_BANDIT_U` 34), roulette (12), blackjack (15), wheel (7), video poker (`NEIL_SLOT` 7, `CJ_SLOT_BANK` 36), in CASINO2/TRICAS/etc. | Object brains 4, 5, 16, 17, 18 (+ ambience/dealer scripts); blackjack/slots/wheel start main thread `CASHWIN`@98095 | Betting shop only (`GENOTB`, lifted `OTB`); no casino | **Large** | V (scripts), I (effort) |
| District variety | 20 population types (popcycle.dat), ped groups (pedgrp.dat), car groups (cargrp.dat) | Zone population type set by script per zone box | 6 of 20 types used; stock files untouched; police car by map level; gang strengths by zone | see section 7 | V |

## 1. Mod garages

### 1.1 Which script, how it is started (V)

- The mod shop is the streamed script **`CARMOD1`** (script.img, 24,477 bytes in the main.scm table, streamed
  script index **66**; script name inside is `CARMOD`).
- It is started by the main-script thread `MAIN` at `main@60190..60312`: if `IS_GARAGE_OPEN` is true for any of
  the five garage names **`BODLAWN`, `MODLAST`, `MDSSFSE`, `MDS1SFS`, `VECMOD`**, and no instance runs, it does
  `STREAM_SCRIPT 66` and `START_NEW_STREAMED_SCRIPT 66`; otherwise `MARK_STREAMED_SCRIPT_AS_NO_LONGER_NEEDED 66`.
  So the glue in main is one short condition; nothing else in main touches the mod shops.
- Garage state: mission `INTRO` (index 2, `main` mission table) runs `DEACTIVATE_GARAGE` on all five; they are
  unlocked later with `ACTIVATE_GARAGE`: `MODLAST` in mission 19 (SWEET6), `MDSSFSE` in mission 47 (TRUTH2),
  `MDS1SFS` in mission 67 (STEAL1), all five in mission 71 (DSKOOL), `VECMOD` also at `main@185092`. A custom
  main would call `ACTIVATE_GARAGE` itself (or skip the main condition and start CARMOD1 from its own thread).

### 1.2 The stock garages (V, text IPL `grge` lines)

Format `x1 y1 z1  frontX frontY  x2 y2 z2  flags type name`. All five lie in the city IPLs; type is the
second number.

| grge name | Place (x, y) | IPL | flags / type |
|---|---|---|---|
| bodLAwN | 1038..1068, -1026..-995 | LA/LaWn.ipl | 1 / **1** |
| modlast | 2641..2649, -2050..-2040 | LA/LAs2.ipl | 1 / **1** |
| mdsSFSe | -1941..-1931, 240..252 | SF/SFSe.ipl | 1 / **1** |
| mds1SFS | -2729..-2716, 212..223 | SF/SFs.ipl | 1 / **5** |
| vEcmod | 2382..2391, 1044..1060 | vegas/vegasE.ipl | 1 / **1** |

Surprise: four of the five are type 1 (`ONLY_TARGET_VEH` in the gta-reversed enum); the fifth (`mds1SFS`) is
**type 5, the Pay 'n' Spray type**, and the script never calls `CHANGE_GARAGE_TYPE` for any of them (the only
`CHANGE_GARAGE_TYPE` in main is `MICHDR`). gta-reversed has tuning types 36/37/38 (`TUNING_*`) in its enum but no
stock IPL line uses them (V: no grge line of type 36-38 in any text IPL). Where the exe turns a type-1 garage
into a mod shop door, or what a type-5 mod shop does with its door, is inside `CGarage::Update` (0x44AA50) and
`CGarages::AddOne` (0x4471E0): gta-reversed does **not** implement either (they call the exe), so
**I**: the door behaviour of type 1 and the type-5 case at WAA are not decoded; a game test or the Ghidra
project (`local/re`) is needed. What the reference does show: `CFileLoader::LoadGarage` passes the IPL type
straight to `AddOne` (the name is only a handle), and `ChangeGarageType` treats type < 2 as door closed.

### 1.3 The three kinds and how the script decides (V)

- shopping.dat sections: `carmod1` "Normal Cars", `carmod2` "Lowriders", `carmod3` "Street Racers"; the prices
  come from the `CarMods` section ("CARMODS"). The script does `LOAD_SHOP CARMOD1|2|3` and
  `LOAD_PRICES CARMODS` (`CARMOD1@2233`, `@2905`, `@3622`).
- The kind is decided by the **position of the car** (`LOCATE_STOPPED_CHAR_IN_CAR_3D`, 4 x 4 x 1-4 m boxes) and
  the car:
  - normal (CARMOD1): car stopped at (1042.0129, -1019.927, 31.127), (-1935.528, 247.029, 33.561) or
    (2387.075, 1050.511, 9.812), and **not** lowrider and **not** street racer (`CARMOD1@1789`);
  - lowrider (CARMOD2): stopped at (2645.1121, -2045.745, 12.607) and `IS_CAR_LOW_RIDER` (`@2699`);
  - street racer (CARMOD3): stopped at (-2723.845, 217.804, 3.585) and `IS_CAR_STREET_RACER` (`@3391`).
  Both also need the car not to be flying, a boat, big, or an emergency vehicle, and at least one available mod
  (`GET_AVAILABLE_VEHICLE_MOD` over 16 slots, `CARMOD1@23687`).
- Which cars are lowriders or street racers: `handling.cfg` flag word bits 25 and 26 (bit positions from the
  `tHandlingData` layout in gta-reversed, read as documentation). V on the data: Slamvan 2010000, Blade 12010000,
  Savanna 2010000, Tornado 2010000, Broadway 2012100 have bit 25; Sultan 4000002, Elegy 4000001, Flash 4000001,
  Jester 4000000, Stratum 4000000, Uranus 4000001 have bit 26; Infernus, Premier, Admiral have neither.
  **I** that `IS_CAR_LOW_RIDER`/`STREET_RACER` return exactly those two bits (their implementations are in the exe).
- Which cars may be modded and with what: `carmods.dat`, 78 car lines before the `wheel` section: 66 normal cars
  (admiral ... zr350), 6 street racers (elegy flash jester stratum sultan uranus), 6 lowriders (blade broadway
  remingtn savanna slamvan tornado), keyed by model name. A car with no line has no mods, so the garage refuses it
  (`MODNO`/`MODNO2` text).
- The **brand** names (TransFender, Loco Low Co, Wheel Arch Angels) are not in any file I opened as such; the
  mapping to the three kinds is **I** from the section comments and the cars (lowriders / street racers).

### 1.4 Interiors, cameras, coordinates (V)

- Interiors: enex markers `CARMOD1`, `CARMOD2`, `CARMOD3` in `maps/interior/gen_int3.ipl` (interior-side only,
  targets: areas 1, 2, 3, flags 43). Shells at about (617.5, -2.0, 1000), (616.8, -74.8, 997), (615.3, -124.2,
  997). The script moves the player's car into them with `SET_CAR_COORDINATES` after a fade
  (`CARMOD1@2284`, `@2956`, `@3673`), sets `SET_AREA_VISIBLE 1|2|3`, and takes the car out the same way.
  There is no exterior enex for them; the existing recipe already keeps gen_int3 (V from spike 20: all interior
  IPLs are kept).
- All camera positions are set from interior-only values (402 `SET_VAR_FLOAT` globals, all interior numbers).
- **Exterior coordinates hard-coded in the script**: the five trigger points above, each as a
  `LOCATE_STOPPED_CHAR_IN_CAR_3D` test (8 test sites) and five exit points (the player's car is put back at the
  same stock trigger point, `CARMOD1@1985..3580` set the exit globals g:41712/16/20, used at `@9746`). That is
  8 + 5 = 13 triples = **39 floats** to change per patched copy. Cameras and interiors need no change.
- The script keeps its state in globals 40328..41944 (inside the 43,800 bytes; `scm/layout.py` `check` already
  refuses overlaps) and uses a few shared scratch globals (for example 9680, 9696, 10060, 10176, 10180); the
  full list of shared ones was not extracted.

### 1.5 Building, door and sign models (V for names, I for roles)

Binary-IPL placements within 12-30 m of each garage box (read from `gta3.img`, names from the IDE files):

| Garage | Models standing at it |
|---|---|
| bodLAwN (LA) | `garage01_LAwN` (building), `garagDoor1_LAwN` (door); a `lawnspraydoor1` also stands 20 m away (a separate spray door) |
| modlast (LA) | `modlas2` (one model, no separate door found within 30 m) |
| mdsSFSe (SF) | `modshop2_SFSe`, `modshopdoor_SFSe`, `modshopint2_SFSe` |
| mds1SFS (SF) | `modshopdoor1_SFS`, `modshopint1_SFS` (shop building is part of a larger SFS model) |
| vEcmod (LV) | `shop07_lvs` (building), `cmdgrgdoor_lvs` (door) |

No separate sign object was found near any of them (**I**: the signs are painted into the building textures).
So unlike Pay 'n' Spray (`CEspray` set: `sw_SHED02`, `ce_spray`, `CE_spraydoor1`), the mod garages are not a
neat set of 3 models; two of them (`modlas2`, the SFS WAA) are single big models with the door built in or not
found. The name-to-kind pairing (bodLAwN / mdsSFSe / vEcmod = normal; modlast = lowrider; mds1SFS = street
racer) follows from the trigger coordinates matching each garage box (V: the five trigger points lie 2-8 m
in front of the five boxes).

### 1.6 What would block carrying it into a generated map

1. The five exterior trigger/exit points are hard-coded stock-world coordinates inside a streamed script that
   we must not edit in `script.img`. On a generated map they land in water or empty ground. **Blocker.**
2. One script serves only 5 points (3 for normal cars, 1 lowrider, 1 street racer): the number of garages and
   the kind per garage are fixed by the script, not by our picks. Generated garages beyond that need either
   (a) a build-time patched copy of the script (the repo can already write IMG archives, `writers/img*.py`, and
   already lifts mission blocks by fingerprint, `scm/lift.py`; nothing writes `script.img` today, V), written
   only into the built map, with the 39 floats re-aimed and the 8 test sites turned into a table; or (b) a
   plugin patch; or (c) a main-script thread that moves the player's car to the stock trigger point when it
   stops at a generated garage (and back afterwards). All three are **I**; none was tried.
3. The garage door/type behaviour (section 1.2) is exe-internal and not decoded; the Pay 'n' Spray work covers
   type 5 only.
4. Names: if the stock main condition (`IS_GARAGE_OPEN` of five names) were used, a map could have at most 5
   mod garages, each one of the five names. Our own main thread can replace that condition, so this is avoidable.
5. Cars: no blocker. carmods.dat and the handling flags are the user's own files and are untouched.

### 1.7 What the Pay 'n' Spray work already covers (V)

`data/services/stock-doors.txt` has `garage pay_n_spray 5 sprite=63 stock=CEspray models=sw_SHED02,ce_spray,
CE_spraydoor1 door=CE_spraydoor1`; spike 77 (door model heading/offset, bay with front wall and the stock
`laspryshpsig1` sign) and spike 79 (floor level at the door) cover: the garage box with a door in it, the stock
building set read from the user's install, a bay when the lot cannot take it, the sign, the door step. That is
all type-5 behaviour that the exe runs by itself; the trigger/camera/script half of a mod garage has no
counterpart. `mod_garage` already has pick rules and a forecourt (`data/services/stock-fronts.txt:75`), but no
`garage` line, so nothing is built (V).

## 2. Gyms

- **Count (V)**: three gyms. Interior-side enex in `gen_int3.ipl`: `GYM1` area 5, `GYM2` area 6, `GYM3` area 7.
  Street doors: `GYM1` at (2229.6, -1721.6, LAe2), `GYM2` at (-2270.5, -156.0, SFs), `GYM3` at (1968.7, 2295.3,
  vegasW): one each. All three interiors are in `gen_int3_stream0.ipl` (interior y about 0 / -50 / -65).
- **What each teaches (V for the numbers, V for the names)**: mission blocks 114 `GYMLS` (6,247 bytes), 115
  `GYMSF` (5,703), 116 `GYMLV` (5,577). Each gives the player a melee style with
  `GIVE_MELEE_ATTACK_TO_CHAR player style 6`: 5, 6, 7 respectively. gta-reversed `eFightingStyle`:
  4 standard, 5 boxing, 6 kung fu, 7 knee-head. So: GYM1 boxing, GYM2 kung fu, GYM3 knee-head (kick boxing).
  Trainers and sparring peds are created by the mission at fixed interior coordinates (models 80/81, 19, 49, 96,
  97, 203, 204 in the three blocks).
- **What the script keys on (V)**: the main thread `GYM` (`main@75338`, wait 70 ms): when the mission flag
  (g:1636) is 0, the player is playing and `CAN_PLAYER_START_MISSION`, and the player is within 50 m (on foot)
  of one of three interior points, (767.15, 4.83, 999.72), (768.48, -37.17, 999.69), (766.60, -65.29, 999.66)
  **and** `GET_CHAR_AREA_VISIBLE` equals 5, 6 or 7 respectively, it does `LOAD_AND_LAUNCH_MISSION_INTERNAL`
  114 / 115 / 116. It also switches the three door markers on and off with `SWITCH_ENTRY_EXIT GYMn` using
  g:5392 (set to 1 at `main@180882`, in the phone thread, which also prints `GYMHELP`) and g:9664. A generated
  map needs none of the story flag: always-on markers work (spike 20 walked in through ours).
  Everything is interior-only, so it is independent of where our door stands; only the interior number and
  marker name matter.
- **Machines (V)**: the main start-up code registers object brains (`ALLOCATE_STREAMED_SCRIPT_TO_OBJECT`) for
  `GYM_BIKE` -> script 11 `GYMBIKE`, `GYM_BENCH1` -> 12 `GYMBENCH`, `GYM_TREADMILL` -> 13 `GYMTREAD`, `GYM_MAT1`
  -> 14 `GYMDUMB`, radius 20 m (`main@58864..58909`). The gym interiors hold about 1-3 of each per gym (counted
  by nearest marker; **I** for the per-gym split, V for the totals: bike 4 + 1 street stray, bench 5, treadmill
  4, mat 4 in `gta_int.img`). None of the four gym scripts jumps into the main script (no positive jump target,
  V by scan).
- **Why the tool's gym is empty (V)**: `stock-doors.txt` has `door gym GYM1 sprite=54` and **no `shop` line for
  GYM1**, so the interior watcher streams and starts nothing on entry; our main has no `GYM` thread (so no fight
  style missions), and registers no brain for the four machines (`economy.py` registers only the betting
  machine, model-table entry 6). The room itself is the stock interior. The tool also only ever uses GYM1; GYM2
  and GYM3 (San Fierro and Las Venturas interiors, other trainers and styles) are never used.
- **Effort**: the machines are a small start-up addition. The styles need two lifts (thread `GYM`, three blocks):
  spike 58 notes the walker lacks command `07CB` (`LISTEN_TO_PLAYER_GROUP_COMMANDS`); it is still absent from
  `scm/opcodes.py` (V by grep) and it appears in missions 114 (twice).

## 3. Barbers and tattoo parlors

- **Barber (V)**: `shopping.dat` sections `barbers` (12 items: face, tash, goatee, beard, afro variants,
  flattop, jhericurl, cornrows, highfade), `barber2` (12: hair colours, afroblond, cornrowsb, highafro, wedge,
  tramline, groovecut, mohawks), `barber3` (11: red/blue/green, bald variants, slope, mohawkbeard, elvishair).
  Interiors: `BARBERS` area 2 at (411.6, -23.3, 1000.8), `BARBER2` area 3 at (418.7, -84.1, 1001.0), `BARBER3`
  area 12 at (412.0, -54.5, 1001.0) in `gen_int5.ipl`. Street doors: BARBERS 1 (LAe), BARBER2 5 (country E, N,
  LAw, SFs, vegasW), BARBER3 1 (LAs2).
  The script `BARBER` (index 62) compares the **loaded shop name** (g:2824, which the exe fills from the door
  marker used, `GET_LOADED_SHOP`) with `BARBERS`/`BARBER2`/`BARBER3` and from it sets: the barber ped model
  (`BARBERS` -> 156 `BMOBAR`, `BARBER2` -> 177 `WMYBAR`, `BARBER3` -> 176 `BMYBAR`; `BARB@550..616`), and an
  offset added to base interior coordinates around (414.3, -19.9, 1000.8): (0, 0, 0), (6.987, -61.401, 0),
  (0.371, -31.421, 0) (`BARB@794..978`). The shop list comes from the section named like the marker (the exe,
  `GET_NUMBER_OF_ITEMS_IN_SHOP`).
- **Tattoo (V)**: sections `tattoo` (20 designs), `tatto2` (15), `tatto3` (13). Interiors `TATTOO` area 16
  (-204.4, -27.2, 1001.3), `TATTO2` area 17 (-204.4, -9.2, 1001.3), `TATTO3` area 3 (-204.4, -44.4, 1001.3) in
  `gen_int1.ipl` (offsets of 0, -18.266, -35.32 in y in `TATTOO@775..880`). Doors: TATTOO 2 (LAe, LAs2), TATTO2 1
  (SFs), TATTO3 1 (vegasW). One worker model (180 `BMYTATT`) in all three; the script branches on `TATTO2`,
  `TATTOO`, `TATTO3`.
- **What selects what**: the door marker name -> loaded shop section (item list) -> script branch (offsets) and
  the interior (marker pairs by name). The stock city or zone plays no part (V: no zone test in either script).
- **Would linking picks to BARBER2/BARBER3/TATTO2/TATTO3 alone give different offerings? Yes (V).** The
  `shop BARBERS,BARBER2,BARBER3 stream=BARBER start=BARBER` and `shop TATTOO,TATTO2,TATTO3 ...` lines already
  exist, so entering through those markers would give a different hairstyle list, worker and interior with no
  script work. What is missing is only (a) `door barber/<variant>` / `door tattoo/<variant>` lines (the door
  table supports `service/variant`, `shop_doors.py` line 161) and (b) something that assigns the variant:
  today no `barber`/`tattoo` rule in `stock-services.txt` sets `variant=`, and the clothes chain variants come
  from brand matching. A deterministic rotation (rule 8) over the stable feature id is the natural choice.
  Caveat (**I**): BARBER2 is the stock default for most street doors (5 of 7), and TATTO2/TATTO3 each have one
  street door in stock, so the variants are all genuine street-door shops.

## 4. Ammu-Nation

- **Five markers (V)**: interior-side enex in `gen_int5.ipl`: AMMUN1 area 1 (286.1, -41.5), AMMUN2 area 4
  (285.8, -85.4), AMMUN3 area 6 (296.9, -112.0), AMMUN4 area 7 (315.8, -143.3), AMMUN5 area 6 (316.5, -169.6).
  Street doors: AMMUN1 2 (LAn2, SFs), AMMUN2 4 (country E x2, vegasE, vegasN), AMMUN3 4 (country N2 x2, countryS,
  LAs2), AMMUN4 **none**, AMMUN5 1 (country N, the "countryside one").
- **What differs**: the script `AMMU` (index 60) selects only the clerk and counter offset by `GET_LOADED_SHOP`
  name: (0, 0, 0), (-0.765, -42.311, -0.013), (-6.264, -71.34, -0.002), (11.642, -102.936, -1.929),
  (16.285, -127.781, -1.929) (`AMMU@784..1264`, all heading 180). The shopping.dat sections `ammun1..5` list the
  same 16 items (pistol ... spas12). Weapon tiers are read from story variables in `AMMU` (global 2388 above 2
  offers every weapon, already set by the tool's `global 2388 3`).
- **Shooting range (V)**: main thread `SHOOT` (`main@75007`) launches mission 113 `SHRANGE` (17,227 bytes) when
  the player is within 20 m on foot of one of 4 points (set at `INITIAL@6159..6259`): (292.33, -35.39, 1000.5),
  (289.48, -79.66, 1001.73), (309.97, -135.39, 1002.83), (306.90, -164.99, ...). By distance these belong to
  AMMUN1, AMMUN2, AMMUN4 and AMMUN5; AMMUN3 has none (**I**, by proximity of the points to the markers).
- **Tool today**: the `shop` line starts AMMU for all five markers (V), but `door ammu_nation AMMUN1` is the only
  door, so only AMMUN1 is ever reached; no range.

## 5. 24/7 and similar

- **Variants (V)**: six interiors in `gen_int1.ipl`: `X7_11S` area 6, `X7_11B` 18, `X7_11C` 16, `X7_11D` 17,
  `X711S2` 4, `X711S3` 10. Stock street doors: X7_11S 8, X7_11B 4, X711S2 1; `X7_11C`, `X7_11D` and `X711S3` have
  **no street door at all**. The tool's `door twenty_four_seven X7_11S` uses the most common.
- **Can anything be bought? (V)** No: `shopping.dat` has no section for any 24/7 marker (sections are uniform,
  the clothes shops, food, ammun1-5, tattoo x3, barbers x3, carmod1-3, FDrest). The only things to use inside
  are machines (object brains): candy machine (`CJ_CANDYVENDOR`) and Sprunk (`CJ_SPRUNK1`) in all four of X7_11S/B/C/D,
  and arcade cabinets (`CJ_COIN_OP*`) in X7_11B/C/D (nearest-marker assignment, **I** for the exact room split).
  KNOWN_ISSUES.md says the same ("drinks machines, arcade cabinets and food stands do nothing or are missing").
- Similar interiors that are plain rooms with machines: bars (`BAR1`, `BAR2`: pool tables, arcade), `MADDOGS`
  (gym set, basketball hub), `SEXSHOP`, `CARTER`, `OGLOCS`, `FDDONUT` (candy + Sprunk).

## 6. Street objects that work by themselves

**The mechanism (V)**: the stock start-up code (`main@58215..59044`) registers every streamed script and then
calls `ALLOCATE_STREAMED_SCRIPT_TO_OBJECT script model priority radius type` (opcode 0929) once per model; a
negative model number is an entry of the main script's model-name table (the same table `saearth.scm.stock`
already carries). When any object of that model comes within the radius, the game starts the script and passes
it the object. Ped brains use `ALLOCATE_STREAMED_SCRIPT_TO_RANDOM_PED` (0928).

| Table entry -> model | Script (index) | Radius | Stock count (street / interior) | What the script needs |
|---|---|---|---|---|
| 4 `KB_BANDIT_U` | `SLOT_MACHINE` (4) | 6 | 0 / 34 | main thread `CASHWIN`@98095 (absolute) |
| 5 `ROULETTE_TBL` | `ROULETTE` (5) | 50 | 0 / 12 | nothing from main |
| 6 `OTB_MACHINE` | `OTB_SCRIPT` (6) | 4 | 0 / 2 | the tool already does this, with lifted `OTB` (mission 7) |
| 7-13 `CJ_COIN_OP_3`, `_2`, `_1`, `CJ_COIN_OP`, `SWANK_CONSOLE`, `SNESISH`, `LOW_CONSOLE` | `ARCADE` (7) | 4 | 0 / about 24 | request global 2832 = 1 / 3 / 2 -> missions 4 `DUAL`, 6 `GRAV`, 5 `SHTR` |
| 14-20 `VENDMACHFD`, `VENDMACH`, `VENDIN3`, `CJ_SPRUNK1`, `CJ_CANDYVENDOR`, `CJ_EXT_CANDY`, `CJ_EXT_SPRUNK` | `VENDING_MACHINE` (8) | 6 | 30 + 1 / 30 | anim block `VENDING`, the can model (table -172), scratch globals 288-300; no call into main |
| 21-23 `ICESCART_PROP`, `CHILLIDOGCART`, `NOODLECART_PROP` | `FOOD_VENDOR` (9) | 70 | 29 / 0 | anim `VENDING`, a vendor ped |
| 24-25 `GATE_AUTOL/R` | `GATES_SCRIPT` (10) | 80 | 2 | stock gate (Area 51) |
| 26-29 `GYM_*` | scripts 11-14 | 20 | see section 2 | nothing from main |
| 30-33 `BSKBALL_LAX`, `BSKBALLHUB_LAX01`, `VGSXREFBBALLNET`, `...NET2` | `BASKETB` (15) | 70 | 25 / 1 | main threads `PROJECT`@101932, `BBCHAL`@103840 |
| 34 `K_POOLTABLESM` | `POOL_SCRIPT` (21) | 70 | 1 / 6 | request global 2832 = 5 -> mission 8 `POOL2` (62,754 bytes) |
| 35-36 `NEIL_SLOT`, `CJ_SLOT_BANK` | `VIDPOK` (16) | 4 | 0 / 43 | nothing from main |
| 37 `BLCK_JACK` | `BLACKJ` (17) | 50 | 0 / 15 | `CASHWIN`@98095 |
| 38 `WHEEL_O_FORTUNE` | `WHEELO` (18) | 50 | 0 / 7 | `CASHWIN`@98095 |
| ped models 28, 29, 30, 254 | `DEALER` (19) | | | drug dealers (story/ped brain) |
| ped model 168 | `HOTDOG` (77) | | | hot-dog vendor ped; creates a cart (car 588) |

Request global: main@61169 switches on global 2832: values 0..7 launch missions 3..10 (`NONE`, `DUAL`, `SHTR`,
`GRAV`, `OTB`, `POOL2`, `LOWR`, `ZERO5`). The tool's betting watcher already answers value 4 -> `OTB`
(`scm/economy.py`, docs spike 72), so the other values are the same pattern (a table plus a lift per block).

**Absolute main entry points (V)**: streamed scripts that start a main-script thread by address:
`DANCE` -> `BDISPLY`@118250; `BASKETB` -> `BBCHAL`@103840 and `PROJECT`@101932; `BLACKJ`, `SLOT_MACHINE`,
`WHEELO` -> `CASHWIN`@98095; `LOWR_CONT` -> `AUDIOL`@117409. Our generated main has none of these at those
offsets, so those scripts (dancing, basketball, blackjack, slots, wheel, lowrider contest) cannot run unmodified.
Scripts with no such call: vending, arcade (via 2832), food vendor, gym machines, pool (via 2832), roulette,
video poker, `OTB_SCRIPT`.

**In the tool today (V)**: `engine/src/saearth/scm/economy.py` is the only user of `0929`/`0884` and only for
the betting machine. `data/kit/stock-kit.txt:45` places `vendmach` (id 1209) as the kit vending prop for OSM
vending machines, so the prop exists but is inert. No food cart, arcade cabinet, pool table or hoop is placed
and no street brain is registered.

## 7. Variety by district

(V from repo code, `generate/zones.py`, `generate/policezones.py`, `generate/gangs.py`; popcycle/pedgrp/cargrp
counts from `docs/research/stock-world-dressing.md`.) The tool writes a zone plan (`info.zon`/`map.zon` boxes)
and sets each zone's **population type** by script (`SET_ZONE_POPULATION_TYPE`, scm 0767) from the zone kind via
`KIND_POP`: downtown and campus -> SHOPPING, residential -> RESIDENTIAL_AVERAGE, industrial -> INDUSTRY, park ->
PARK, countryside and water -> COUNTRYSIDE, plus golf course -> GOLF_CLUB: **6 of the 20 stock types**. The
other 14 (BUSINESS, DESERT, ENTERTAINMENT, RESIDENTIAL_RICH/POOR, GANGLAND, BEACH, SHOPPING_BUSY/POSH,
OUT_OF_TOWN_FACTORY, AIRPORT, ...) are defined in `POP_TYPES` but not assigned. `popcycle.dat`, `pedgrp.dat`
and `cargrp.dat` are stock and untouched (so pedestrian groups, taxi/gang/police-car groups follow the 20 stock
type rows, with their time-of-day mix). Gang membership of the street mix follows the gang strengths the tool
sets per zone (`generate/gangs.py`, `SET_ZONE_GANG_STRENGTH`, by kind or hand edit) - that is the only way gang
peds and gang cars appear by district. Police car and officer come from the zone **level**: `policezones.py`
writes map zones at level 1 over the main town and one at level 0 over the whole core, giving city police
(models 596-598) in town and the ranger (599) and county sheriff outside. Taxis, ambulances and fire engines
follow the stock level rules only; no taxi-specific data is written. Parked vehicles use popcycle car groups
(`generate/vehicles.py`) among the loaded models. Not used: zone-dependent ped model packs per region
(biome/locale presets exist in the repo for buildings and roads, not for ped groups), per-type density, a
locale-specific police or taxi model.

## 8. Activities list (one line each)

| Activity | Stock script | In the tool today |
|---|---|---|
| Casino games (slots, roulette, blackjack, wheel, video poker) | `SLOT_MACHINE`, `ROULETTE`, `BLACKJ`, `WHEELO`, `VIDPOK`, `DEALER`, `CASINO_AMBIENCE`, `CASHWIN` thread | **no** (betting shop only; KNOWN_ISSUES "the casino is not in yet") |
| Dancing | `DANCE` (35) + `BDISPLY` thread@118250, `DANCER`, `STRIP*` | **no** (nothing registered; needs main threads) |
| Pool | `POOL_SCRIPT` (21) + mission 8 `POOL2` | **no** |
| Basketball | `BASKETB` (15) + threads `PROJECT`, `BBCHAL`; mission-less | **partly**: `basketball_court` service picks courts (`stock-services.txt:37`), no hoops, no brain |
| Taxi | mission 121 `TAXIODD` via trigger `R3` | **yes** (lifted, `--side-jobs taxi`; `scm/lift.py` `JOBS`) |
| Paramedic | mission 122 `AMBULAN` | **yes** (lifted) |
| Firefighter | mission 123 `FIRETRU` | **yes** (lifted) |
| Vigilante | mission 124 `COPCAR` | **yes** (lifted) |
| Pimping | mission 127 `PIMP` | **no** (spike 58: stock zone labels, 205 floats; rewrite) |
| Burglary | mission 125 `BURGJB`, `BURG_BRAINS` (23) | **no** |
| Driving school | missions `DRIV2` 65, `DRIV3` 66, `DRIV6` 55, `DSKOOL` 71 (names only; I that these are the lessons), interior marker `DRIVES` | **partly**: `driving_school` service picks a building; no lesson is carried |
| Boat school | mission 119 `BOAT` | **partly**: `boat_school` service pick (needs water), no course |
| Bike school | mission 120 `BSKOOL` | **no** |
| Flight school | not identified (no mission named for it in the table; not searched further) | **partly** (airport service rule mentions `flight_school`); no lesson |
| Stadium events | missions 128 `BLOOD`, 129 `KICKSTA`, 130 `TRIA`; interiors `8TRACK`, `BDUPS`, `DIRBIKE` | **no** |
| Races | mission 35 `CPRACE` (story), 132 `MTBIKER`, 133 `STUNT`; ours: generated race missions | **partly**: the tool's own generated "race" mission template (`storymissions.py`), not the stock races |
| Import/export | `IMPEXPM` @120468, `IMPEXPC` @135379 (stock docks) | **no** |
| Courier / trucking jobs | 131 `BCOUR`, 117 `TRUCK`, 118 `QUARRY`, 126 `FREIGHT` | **no** (the tool has its own generated delivery missions and a job board, `scm/economy.py`) |

## Open facts the owner may want before sizing

- Where the exe turns a garage type 1 line into a working mod shop door (and what type 5 does at WAA) is not
  decoded; two options: read `CGarage::Update` in the Ghidra project, or one in-game test with a type-1 box.
- Whether `IS_CAR_LOW_RIDER`/`STREET_RACER` are exactly handling bits 25/26 (very likely from the data).
- Whether registering the `VENDING_MACHINE` brain makes the kit's `vendmach` usable as is (the script keys on the
  object's model; `vendmach` is table entry 15). Not tested in game.

## Not checked

- No in-game test of anything (rules of this task). All "works/does not work in game" statements about the tool
  come from the repo's own spikes and KNOWN_ISSUES, or from reading the build code.
- Exe behaviour: `CGarages::AddOne`, `CGarage::Update`, `IS_CAR_LOW_RIDER`, `IS_CAR_STREET_RACER`,
  `GET_AVAILABLE_VEHICLE_MOD`, `SWITCH_ENTRY_EXIT` internals; gta-reversed leaves them to the exe. The Ghidra
  project under `local/re` was not opened.
- Brand names of the three mod shops (no file text says them); the sign/signage models of the mod garages
  (none found as objects); the buildings of `modlast` (one model) and the SFS WAA building.
- The 2D-effect/audio side of shops (`Audiozon`, `2dfx` ped attractors) and the `INTMAN` thread's full table
  (`main@154870`) beyond the shops listed; strip clubs, brothels, the casino ambience scripts, girlfriend and
  date scripts, `GF*`, `PROJECT`, `BDISPLY`, `AUDIOL` internals.
- Exact per-room splits of machines in 24/7s and gyms (assigned by the nearest interior marker, not by a room
  box); exterior counts of object models are by model name over all binary and text IPLs, not de-duplicated for
  LOD copies (the gta3.img counts of machines and hoops may include a few LOD or duplicate placements).
- Which stock pedestrians the `DEALER`/`HOTDOG` ped brains need beyond their model numbers; the animation
  blocks `GYMNASIUM`, `VENDING`, `FOOD`, `INT_SHOP` requirements for scripts other than the shops already used.
- Whether the five brains for the casino interiors depend on the stock casino interior models being kept in
  the map's base archive.
- The `docs/spikes/58` survey and `docs/research/stock-side-jobs.md` were used as a cross-check, not as a
  source: the table in section 8 was checked against `lift.py` and the disassembly where noted; items I
  did not re-derive (pimping, burglary, trucking details, school courses) are as that survey says.
