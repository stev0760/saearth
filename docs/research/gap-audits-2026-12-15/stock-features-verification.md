# Verification of `stock-features-inventory.md` (five claims)

Date: 2026-12-15. Read-only. Nothing was built, nothing was installed, the game was never started, and no
tracked file was changed. Nothing here was tested in game: every verdict comes from reading the user's own
`main.scm`, `script.img` and data files, the repo's code, and the exe through the local Ghidra project.

Sources and tools:

- Game files were read from `SAEARTH_SA_INSTALL` (read only).
- Disassembly: my own dumper `local/research/verify/vdump.py`, which uses the research disassembler
  `local/tools/scm/scmdis.py`. Dumps went to the session scratchpad, not the repo. Where it mattered, I
  cross-checked raw bytes by hand: gymbike@5957 is `8d 00 02 18 00 ...`.
- Exe: headless Ghidra on the existing project `local/re/project/gta_sa_10us_v2`, opened `-readOnly`, using
  the repo's `tools/re/ghidra/Decompile.java`.
  - Commands: `local/research/verify/decomp*.cmd`.
  - Output: `garage_decomp*.c` beside them. This is the game's code; read it locally and never commit it.
  - Float constants came from `local/re/exe/gta_sa.exe`.
- gta-reversed (`local/reference/gta-reversed`) was used as documentation only.

Offsets: `main@N` is a byte offset in the main part of `main.scm`; `M<k>@N` is offset N inside mission
block k; `CARMOD1@N` is offset N inside the streamed script.

## 1. Mod garages

| Sub-claim | Verdict | Evidence |
|---|---|---|
| `CARMOD1` (streamed index 66) runs the mod shop | CONFIRMED | streamed table entry 66 `CARMOD1`, 24,477 bytes; it does `LOAD_SHOP CARMOD1/2/3` (`@2233/@2905/@3622`) and `LOAD_PRICES CARMODS` |
| 13 stock-world triples for 5 garages | CONFIRMED, but incomplete | see 1.1 below; 3 exit headings are also hard-coded |
| Kind chosen by stop position + handling bits 25/26, "not by a garage property" | WRONG | the garage type is the first gate; see 1.2 |
| Stock IPL types 1,1,1,5,1 | CONFIRMED as text, but they do not hold in play | the `grge` lines say so (bodLAwN 1, modlast 1, mdsSFSe 1, mds1SFS 5, vEcmod 1). **Mission 0 (`INITIAL`) changes them at start: `M0@20900..20952` `CHANGE_GARAGE_TYPE` BODLAWN 38, MODLAST 36, MDSSFSE 38, MDS1SFS 37, VECMOD 38.** The inventory's statement that "the only CHANGE_GARAGE_TYPE in main is MICHDR" searched only the main part |
| Stock main has an `IS_GARAGE_OPEN` condition on the five names that starts the script | CONFIRMED | see 1.3 below |
| The repo does not write or patch `script.img` | CONFIRMED | no writer, glue or plugin code touches it. `stock.py` reads only the header tables of `main.scm` |

### 1.1 What is hard-coded in CARMOD1

- **Trigger boxes.** The script tests `LOCATE_STOPPED_CHAR_IN_CAR_3D` (0103) at 8 sites:
  - `@1588`, `@1625`, `@1662`: normal cars at (1042.0129, -1019.927, 31.127), (-1935.528, 247.029, 33.561)
    and (2387.075, 1050.511, 9.812). These are repeated at `@1941`, `@2026` and `@2111`.
  - `@2572`: lowrider at (2645.1121, -2045.745, 12.607).
  - `@3260`: street racer at (-2723.845, 217.804, 3.585).
  - The boxes are 4 x 4 x 2 m (lowrider 4 x 4 x 4, racer 4 x 4 x 1).
- **Exit points.** `SET_VAR_FLOAT` into g:41712/16/20 at `@1985`, `@2070`, `@2155`, `@2857` and `@3560`. The
  values are the same points again, used at `@9746..9765` (`REQUEST_COLLISION`, `LOAD_SCENE`,
  `SET_CAR_COORDINATES`).
- **Total: 13 triples, 39 floats.** No other world-sized float is in the script; I scanned every float
  operand.
- **Missed by the inventory: exit headings.** These are hard-coded per kind, not per garage:
  - `@9797` 0.0, `@9827` 180.0 and `@9857` 90.0;
  - the script picks one by the flags g:41932/41936/41940 that each branch sets (`@2314`, `@2986`, `@3615`);
  - so all three TransFender sites leave at heading 0.
- **Car checks.** `IS_CAR_LOW_RIDER` (096E) and `IS_CAR_STREET_RACER` (096F) on the car: normal needs
  neither (`@1793/@1798`); lowrider `@2703`; racer `@3391`.
- **Garage names.** CARMOD1 names no garage (`IS_GARAGE_*` never appears) and makes no call into main (no
  positive jump target).
- **Interiors.** The car goes to the interior shells with `SET_CAR_COORDINATES` (`@2284/@2956/@3673`) and
  `SET_AREA_VISIBLE 1/2/3`. The `CARMOD1..3` enex markers are in `gen_int3.ipl`. The map keeps every interior
  IPL (spike 20). Cameras use interior values only.

### 1.2 What the exe does with types 36/37/38 (decompiled, read only)

- `CGarage::Update` (0x44AA50) has one case for types 0x24..0x26 (36..38). With the door closed:
  - it calls 0x1565260 on the player's vehicle;
  - that function reads the vehicle's handling flags (handling table 0xC2B9DC + index * 0xE0, field +0xD0)
    and returns true when:
    - type 36 and bit 0x2000000 (bit 25) is set, or
    - type 37 and bit 0x4000000 (bit 26) is set, or
    - type 38 and neither bit is set;
  - if it is true and the car is within 8 m of the box (squared distance < 64.0, constant 0x859A44), the
    door state goes to 3 (opening).
- When open, the door closes once the player is more than 30 m from the centre (squared 900.0, 0x858978) and
  the box is clear.
- `CGarages::IsGarageOpen` (0x447D00) is door state 1 or 4.
- So the chain is: **the exe opens a tuning garage's door only for a car of its kind → `IS_GARAGE_OPEN`
  turns true → main starts CARMOD1 → CARMOD1 decides by stop position and the same car bits.**
- The bits 25/26 (handling.cfg: SAVANNA 2010000, SULTAN 4000002) are therefore V for the garage door. That
  `IS_CAR_LOW_RIDER`/`IS_CAR_STREET_RACER` test the same bits is very likely but was not decompiled.
- `CGarages::AddOne` (0x4471E0) stores the IPL type as given (offset +0x4C, copy at +0x4F), with no filter.
  `InitDoorsAtStart` (0x447600) starts types 1 and 6..0x2D closed and 2..5 open.
  - An IPL `grge` line with type 36..38 should therefore work directly. That is read only, not tested.
  - The stock pattern (IPL type 1 plus `CHANGE_GARAGE_TYPE` at start-up) is the proven one.
- AddOne copies at most **7 characters** of the name (`strncpy(...,7)`). Our `saeg000` names fit.
- The repo already knew types 36/37/38: `docs/research/service-spots.md` lists them, and the gta-reversed
  enum names them `TUNING_LOCO_LOW_CO`, `TUNING_WHEEL_ARCH_ANGELS` and `TUNING_TRANSFENDER`. So the brand
  pairing is V: 36 lowrider, 37 street racer, 38 normal.

### 1.3 How it is started

- `main@60190`: `IF 24` (OR of 5) over `IS_GARAGE_OPEN` BODLAWN / MODLAST / MDSSFSE / MDS1SFS / VECMOD.
- If any is open and no instance of 66 is running (`0926` into g:2852), it does `STREAM_SCRIPT 66` and
  `START_NEW_STREAMED_SCRIPT 66`; otherwise `MARK_STREAMED_SCRIPT_AS_NO_LONGER_NEEDED 66` (`@60312`).
- One instance serves whichever garage opened.
- `INTRO` (M2) deactivates all five. They are activated in SWEET6 (M19), TRUTH2 (M47), STEAL1 (M67), DSKOOL
  (M71), and VECMOD also at `main@185092`. This matches the inventory.

### 1.4 What CARMOD1 reads from or shares with main (the inventory listed only part of this)

- **Its own state: g:40328..41948**, including 16 arrays of 12 ints at 40828..41596 (stride 48).
  - **This overlaps our `scm/economy.py` block 41000..41552** (income pickups, job board, `G_WORK_DONE`
    41020, house income from 41040).
  - The economy docstring says the block sits "above every offset the stock streamed scripts we start use".
    That stops being true the moment CARMOD1 runs.
  - `layout.py` cannot catch it, because CARMOD1 has no reservation. **Blocker until one of the two moves.**
- **Gate g:9328 must be 0.** `@1430`: if it is not 0, the script waits. Stock main never touches 9328; only
  missions do (13 uses). Our main does not use it.
- **Shared with the other shop scripts:** menus 9676/9680/9692/9696, arrays at 9704/9752, 10056, 10060,
  10176, 10180, 11016 (score), 11032, 616 (language) and 276..284 (audio position scratch).
- **Uses 8 and 12** (player, player ped).

### 1.5 Practical answer: a mod shop at an arbitrary point

Correction of 2026-12-26: where this section says the tool's walker can find the float
positions, that was not so when it was written (the walker stopped on CARMOD1 at command
0A0F, and on every stock streamed script). It is so since `saearth.scm.reader` of that day;
the points by offset are in `docs/research/mod-shop-script.md` (42 float values: 13 points
and 3 headings).

What must differ from stock:

1. **The garage.**
   - Write a `grge` box with type 38/36/37, or type 1 plus a start-up `CHANGE_GARAGE_TYPE`, as the stock
     `INITIAL` does.
   - It needs a stock door model, so the exe has a door to open; the Pay 'n' Spray work handles door models.
   - Name: at most 7 characters.
2. **The start.**
   - Our main needs one condition mirroring `main@60190`, over our garage names, with the same
     instance-count guard.
   - It must keep g:9328 at 0 and must not put state in 40328..41948.
3. **The script.**
   - A patched CARMOD1 is unavoidable for arbitrary points: the 13 triples (39 floats) and, for correct
     facing, the 3 exit headings.
   - Each is a type-06 float operand. Rewriting them in place keeps the size, so the size in the main.scm
     streamed table and every jump offset stay valid.
   - `scm/walk.py` can find the operand positions. The build should refuse when the bytes are not the 1.0
     file it expects.
   - Cameras and interiors need no change.
   - Nothing in main feeds the coordinates. There is no global or argument to set instead.
4. **Capacity.**
   - The script's code has 3 normal sites, 1 lowrider site and 1 racer site, so a patched copy serves at
     most 3 + 1 + 1 garages per map.
   - One exit heading per kind means the 3 normal garages must face the same way, or the copy needs more
     than float patches.
   - Going beyond that means a rewritten script: a table of sites.
5. **Delivery.** Not tested; two candidates:
   - (a) A loose `carmod1.scm` in the map's ModLoader folder. ModLoader's `std.stream` plugin documents
     streamed scripts (`.scm`) as files it can override; see
     `local/tools/modloader/v0.3.10/modloader/.data/plugins/gta3/std.stream.md`.
   - (b) The ASI plugin rewrites the 42 floats in memory after the script loads.
   - Both derive the copy from the user's own file and keep it in the map folder or the work copy only, as
     `main.scm` already does. Whether that is acceptable is the owner's call.
6. **A zero-patch special case.** A map that already covers the stock coordinates could stand its garages
   exactly at the five stock trigger points. That gives fixed places, not picks; I mention it only for
   completeness.

**What carries over from Pay 'n' Spray.** The `garage` rule format (`garage <service> <type> ... stock= models=
door=`) and everything built from it carries over:

- `plan_garages` and its forecourt box;
- `IplGarage` writing (it already takes any type number);
- the stock building/door set read from the install (`_stock_grge`, spike 77);
- the bay, the levelled pad and the door step (spike 79).

What does not carry over: the trigger point inside the box, the CARMOD1 start, the patched script and the
global move. Pay 'n' Spray (type 5) needs no script at all.

**Smallest workable approach.**

1. Add `garage mod_garage 38 stock=VECMOD models=shop07_lvs,cmdgrgdoor_lvs door=cmdgrgdoor_lvs`. The model
   names are the inventory's; I did not recheck them. Lowrider and racer variants come later, as 36/37.
2. Build a box whose stop point is a fixed offset inside the box.
3. Add a start condition in our main over the `saeg###` names.
4. Move the economy block out of 40328..41948.
5. Patch the 3 normal triples (x2 sites each, plus the exit) and the heading in a copy of CARMOD1, written
   into the map folder.
6. Cap: 3 TransFender-type garages per map.

**Main risk:** the delivery path (loose `.scm` through ModLoader, or a plugin patch) is untested, as is a
type-36..38 box written directly in the IPL. If the patched copy is not the one the game loads, nothing
happens and no error is shown. The global overlap is certain, but easy to fix.

## 2. Gyms

| Sub-claim | Verdict | Evidence |
|---|---|---|
| Three gyms, markers GYM1/2/3, interiors 5/6/7 | CONFIRMED | `gen_int3.ipl` lines 13/18/19: area 5, 6, 7 |
| A main thread `GYM` launches missions 114/115/116 | CONFIRMED | `main@75338` `SCRIPT_NAME GYM`, wait 70. With g:1636 = 0, playing, and `CAN_PLAYER_START_MISSION`, it does `LOCATE_CHAR_ON_FOOT_3D` 50 x 50 x 10 at three interior points and `GET_CHAR_AREA_VISIBLE` = 5/6/7, then `LOAD_AND_LAUNCH_MISSION_INTERNAL` 114/115/116. Styles from `GIVE_MELEE_ATTACK_TO_CHAR`: M114 5, M115 6, M116 7 |
| Gym machines are 0929 object brains by model | CONFIRMED | `main@58864..58909`: scripts 11..14 on model-table entries -26..-29 (GYM_BIKE, GYM_BENCH1, GYM_TREADMILL, GYM_MAT1), priority 100, radius 20 |
| The tool's gym is dead "because its door has no `shop` line", and our main lacks the thread and registrations | PARTLY WRONG | see below |

- **Wrong cause.** Stock `INTMAN` has no gym branch: no `GYM` text in main outside the GYM thread and the
  `SWITCH_ENTRY_EXIT GYMn` lines. So a `shop GYM1` line would start nothing.
- **The real gaps are three:**
  - the `GYM` thread (or our own equivalent);
  - lifts of M114..M116, which use `07CB LISTEN_TO_PLAYER_GROUP_COMMANDS`; that opcode is still absent from
    `scm/opcodes.py`;
  - the four 0929 registrations.
- Our main has none of these. `scm/economy.py` is the only emitter of 0929, for model -6 (betting) only.
  `stock-doors.txt` has `door gym GYM1` and no shop line.
- **Hazard the inventory missed:**
  - GYMBIKE writes floats to g:16 and g:24 (`@5957..6022`);
  - GYMTREAD writes g:28 and g:36 (`@5054..5119`);
  - stock main never uses these offsets;
  - our `minimal.py` keeps PLAYER_GROUP at 16, BLIP_HANDLE at 24 and pickups' PICKUP_HANDLE at 28.
  - Today nothing reads those three back, so registering the gym brains would be harmless. They do need
    layout reservations, or any future reader breaks.
  - `layout.py`'s note that 16 is the player group "as every stock script expects" is wrong: stock writes
    the player group to g:44 (`main@56333`).
- **Gym brain gate.** The gym brains read g:9648 (`IF 21`: g:1636 = 0 OR g:9648 = 1). They also keep their
  own state in 7252..7360, 21380..21396 and 34848..35124. None of these collides with our reservations.

**Betting watcher as the pattern for arcade and pool.**

- `scm/economy.py` `emit_thread`, every frame:
  - if g:2832 = 4 and the mission flag is 0, it sets the flag, stores the language, and launches our lifted
    OTB block;
  - then it resets g:2832 to -1.
- Stock does the same with a `SWITCH_START` on g:2832 at `main@61169` (values 0..7 → M3..M10: NONE, DUAL,
  SHTR, GRAV, OTB, POOL2, LOWR, ZERO5, each after setting g:1636 = 1).
- Extending ours is a table of value → lifted block. CONFIRMED as a reuse path.
- **Correction:** ARCADE sends four values, not three:
  - -8 → 1;
  - -7 and -11 → **0** (M3 `NONE`, a fourth arcade game, 12,487 bytes);
  - -9 and -12 → 3;
  - -10 and -13 → 2.
- POOL_SCRIPT sends 5 (`@1518`).

## 3. Barbers and tattoo parlors

| Sub-claim | Verdict | Evidence |
|---|---|---|
| The list, the worker and the offsets are picked by marker name alone | CONFIRMED (precisely: by the **loaded shop section name**, which is the marker name) | see below |
| Data-only change | PARTLY WRONG | the door lines are data, but the variant pick is code; see below |

- **What BARBER compares.** It compares the 8-byte text global g:2824, which it fills itself with
  `GET_LOADED_SHOP` (07B0), using `05AD` against `BARBERS`/`BARBER2`/`BARBER3`:
  - worker model into g:9660: 156 / 177 / 176 (`@550/@583/@616`);
  - interior offsets (0, 0, 0) / (6.987, -61.401, 0) / (0.371, -31.421, 0) (`@794..978`);
  - the item count comes from the loaded section (`GET_NUMBER_OF_ITEMS_IN_SHOP`).
- **What TATTOO compares.** g:2824 against `TATTO2`, `TATTOO` and `TATTO3`, in that order.
  - **The base room is TATTO2** (offset 0); TATTOO is y -18.266 and TATTO3 is y -35.32 (`@680..910`).
    The inventory's ordering implies the reverse.
  - It uses one worker model.
- **Nothing else.** No `CITY`, `ZONE` or stat test appears in either script. The area is read only as
  "not 0" (BARBER `@2199`).
- **INTMAN.** Stock INTMAN (`main@157091`, `@157209`) only streams and starts 62/61 for any of the three
  names. It sets no global per name.
- **shopping.dat sections exist:** barbers 12 items, barber2 12, barber3 11, tattoo 20, tatto2 15,
  tatto3 13.
- **Why the variant pick is code.** A pick's `variant` comes only from a matching rule's `variant=`
  (`generate/poi_rules.py`). A deterministic spread by feature ID or city has no rule syntax, so it is a
  small engine change. It is not data-only unless the variants are tied to OSM tags.
- **Ordering trap.** `DoorTable.door_for` returns the first line whose variant is None or equal. The
  existing variant-less `door barber BARBERS` would swallow variant lines placed after it, so it must come
  last.

## 4. Object brains (vending machines and food carts)

| Sub-claim | Verdict | Evidence |
|---|---|---|
| Stock registrations | CONFIRMED | `main@58677..58767`: `0929 8, -14..-20, 100, 6.0, -1`. Entries 14..20: VENDMACHFD, VENDMACH, VENDIN3, CJ_SPRUNK1, CJ_CANDYVENDOR, CJ_EXT_CANDY, CJ_EXT_SPRUNK. `main@58782..58812`: `0929 9, -21..-23, 100, 70.0, -1` (ICESCART_PROP, CHILLIDOGCART, NOODLECART_PROP). `main@58827` sets g:2836 = 0 right after; neither script reads 2836 |
| They make no call back into main | CONFIRMED | no positive jump, `GOSUB` or `START_NEW_SCRIPT` target in VENDING_MACHINE, FOOD_VENDOR or HOTDOG (also true for ROULETTE and VIDPOK). SLOT_MACHINE, BLACKJ and WHEELO start `main@98095`; BASKETB starts `@103840` and `@101932` |
| One 0929 each is all they need | CONFIRMED for script coupling, with caveats | see below |
| Our generated main has none today | CONFIRMED | betting only, `economy.py:260..268` |

- **What VENDING_MACHINE needs:**
  - `REQUEST_ANIMATION VENDING`;
  - mission audio slot 4;
  - checks `CAN_PLAYER_START_MISSION`, `IS_SCORE_GREATER player 0` and the button;
  - takes $1 (`ADD_SCORE -1`), adds health and increments a stat;
  - creates `CJ_JUICE_CAN` (table -172) or `KB_BEER` (-124) **without requesting the model**; stock main
    never requests -172 either;
  - globals: scratch 288..300, 64, 1664, 13580/13584.
  - Our lifted jobs remap those stock scratch offsets into our mission block (`lift.py` 78..89), so they are
    free in our main.
- **What FOOD_VENDOR needs:**
  - requests and creates ped 168 `BMOCHIL` as the vendor;
  - `VENDING` anims;
  - money test and `ADD_SCORE -1`;
  - stat 245;
  - scratch 288..300, 13584..13624.
- **Models in the slim base.** The machine and cart models are in generic/interior IDEs (`dynamic.ide`,
  `props*.ide`, `propext.ide`). The slim base keeps them, because `setup/baseimg.py` drops only models
  defined by the exterior IDEs.
- **The kit prop** `vendmach` (1209) is table entry 15, so one registration would make it live.
- **Unknown:** whether the can or bottle appears when not already streamed in. I did not decompile
  `CREATE_OBJECT_NO_OFFSET`, and gta-reversed's `CreateObject` does not load the model.

## 5. Ammu-Nation and 24/7

| Sub-claim | Verdict | Evidence |
|---|---|---|
| The five `ammun1..5` lists are identical | CONFIRMED | 17 lines each (a `type` line plus 16 weapons: pistol ... spas12), identical |
| The marker only moves the clerk | CONFIRMED | AMMU `@784..1193` compares g:2824 to AMMUN1..5 and sets only offsets, heading and a copy of the name. The tier is g:2388 > 2 (`@1576`), the same for all |
| 24/7 has no section, so nothing to buy | CONFIRMED | no `x7_11*`/`x711*` section in shopping.dat, and stock main never names those markers (INTMAN included) |

## Other errors in the inventory

1. §1.2: "the script never calls CHANGE_GARAGE_TYPE ... the only one in main is MICHDR" is wrong (M0 INITIAL,
   see 1). "The door behaviour is not decoded" is now decoded (1.2). The brand names are in the gta-reversed
   enum and in `docs/research/service-spots.md`.
2. §1.4: "39 floats to change per patched copy" leaves out the 3 exit headings. "The full list of shared
   globals was not extracted" hides a real collision with `economy.py` (41000..41552).
3. §6 table: BLACKJ and WHEELO have radius **70**, priority 50, not radius 50. SLOT_MACHINE, ROULETTE, VIDPOK,
   BLACKJ and WHEELO register with type 1; the rest use -1.
4. §6 and §0: arcade is four games (value 0 → M3 `NONE`), not three.
5. §3: the tattoo offsets are assigned to the wrong markers (TATTO2 is the base).
6. §2: the cause of the dead gym (a `shop` line) is wrong; see 2. The gym brains also write g:16/24/28/36.
7. `layout.py` (repo, not the inventory): the stock player group is g:44, not 16.

## Could not verify

- That `IS_CAR_LOW_RIDER`/`IS_CAR_STREET_RACER` read exactly bits 25/26 (the opcode handlers were not
  decompiled; the garage-door function does).
- That a `grge` type 36..38 written directly in the IPL behaves like the stock type-1 plus
  `CHANGE_GARAGE_TYPE` (AddOne reads as if it does).
- That ModLoader actually serves a loose `carmod1.scm` in place of the `script.img` entry (documented, not
  tried).
- Whether the vending can or bottle models are resident when the brain creates them.
- Anything in game: nothing was launched.
