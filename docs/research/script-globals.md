# Global variables: ours and the stock scripts'

Date: 2026-12-26. Read only. Nothing was built or installed, and the game was not started.
Nothing here was tested in game.

The table in code is `engine/src/saearth/scm/layout.py`:

- `BASE_RESERVATIONS` and each module's `reservations()` hold our blocks.
- `STOCK_SCRIPTS` holds every global offset of each stock streamed script we start or plan to
  start.

`engine/tests/test_script_globals.py` fails when one of our blocks lands on another block or on a
stock script's globals. It also walks a compiled script and fails if any global operand falls
outside our blocks, or if the script touches the mod-shop gate 9328 or CARMOD1's 40328..41948.
Offsets are byte offsets into the 43,800-byte global space that a save keeps whole.

## How the stock side was read

- **Files.** The user's own `data/script/main.scm` (for the streamed-script table) and
  `data/script/script.img`, read from `SAEARTH_SA_INSTALL`.
- **Walk.** The streamed-script table has 79 entries. The last, `AAA`, is 8 bytes and holds no
  code. Every instruction of the other 78 was walked, and every global operand
  was collected: plain, 8-byte and 16-byte text globals, global array spans, and global array
  indexes.
- **Command lengths.** These came from the local research disassembler (`local/tools/scm`,
  untracked), because `saearth.scm.walk` did not then know every stock command. All 78
  walked to their table size. Since then the walker knows every stock command
  (`saearth.scm.opcodes`), and `engine/tests/test_stock_walk.py` recomputes the table from
  the user's files through `saearth.scm.reader`: it matched for all 33 scripts.
- **Agreement with the earlier read.** The results match
  `gap-audits-2026-12-15/stock-features-verification.md` sections 1.4 and 2: CARMOD1's
  40328..41948 and its gate 9328, and the gym brains' 16, 24, 28 and 36.
- **What the repo keeps.** Offsets only (interop facts). No script bytes are kept.

## Our blocks

| Range | Owner | Shared with stock on purpose |
|---|---|---|
| 8..16 | player, player's ped | yes (every stock script) |
| 16..20, 24..32, 36..40 | left free: the stock gym brains write them | yes (GYMBIKE, GYMTREAD) |
| 20..24, 32..36, 40..44 | handles: car generator, blip, pickup | no |
| 44..48 | player group (`minimal.PLAYER_GROUP`), where stock keeps it | yes |
| 616 | the game's current language, written by our main thread as stock main does (`shops.G_LANGUAGE`, 2026-12-26) | yes (shop scripts, CARMOD1, gym machines) |
| 1560, 2832 | betting: busy flags, request | yes (OTB_SCRIPT, ARCADE, POOL_SCRIPT) |
| 1636..1640 | mission flag | yes |
| 2388, 5032 | stock settings the shop table sets | yes (AMMU tier, CLOTHES) |
| 2688, 2696, 21140, 40180 | the fast-food meal count, cleared by the shop watcher as stock main does (`shops.FOOD_RESET_GLOBALS`, 2026-12-26) | yes (JUNKFUD) |
| 2824..2832 | loaded shop text | yes (shop scripts) |
| 4996..5048 | shop watcher state, mostly stock offsets | yes (shop and ambience scripts) |
| 9648, 21380..21400 | gym state: "a gym mission runs", the last workout's date and the day's total (`layout.GYM_SHARED`) | yes (gym brains and the lifted gym missions) |
| 24000..27204 | missions: state block, job slots, own missions (`missions.LAYOUT_VERSION` 4) | no |
| **28000..28552** | **economy: income pickups, the job board** (`economy.G_BLOCK`) | no |
| 29000..29008 | mod garages: 1 while the carried CARMOD1 copy runs (set by our thread, cleared by the copy before it ends; stock keeps a streamed count in 2852), the player's area for the heading fix (`modshops.G_INSTANCES`, 2026-12-26) | no |
| 42000..43184 | safe houses, save points, save gate | no |

The economy block was at 41000..41552 until this change (gap register TD-3), on top of CARMOD1.
Every economy offset is now `G_BLOCK` plus a fixed step, so the move is one number. The order
within the block is unchanged.

## Stock scripts we start or plan to start

Low shared values come first. Then each script's own state:

| Script (table number) | Status | Own state |
|---|---|---|
| OTB_SCRIPT (6), ARCADE (7) | runs / planned | none beyond 1560, 1636, 2832, scratch 292..304 |
| SLOT_MACHINE (4), ROULETTE (5) | planned (casino) | 13584..15716, 33592..34848 |
| VENDING_MACHINE (8), FOOD_VENDOR (9), HOTDOG (77) | planned | 1664, 13580..13628, scratch 64, 288..304 |
| GYMBIKE, GYMBENCH, GYMTREAD, GYMDUMB (11..14) | planned | **16, 24, 28, 36** (bike, treadmill), 1628, 7252..7364, 9648, 21380..21400, 34848..35128 |
| BASKETB (15) | planned | 7612..7716, 35128..35304 |
| VIDPOK, BLACKJ, WHEELO (16..18) | planned (casino) | 35304..37804, 37880..37884 |
| POOL_SCRIPT (21) | planned | 37828..37884 |
| FOODBRAINS, OTB_AMBIENCE, SHOPKEEPER, CUSTOMER_PANIC, OTB_STAFF, OTBWTCH, OTBSLP, OTBTILL | runs | 2708, 4996..5040, 11524 |
| BAR_STAFF (38), BOUNCER (39) | in the shop table's expect line | 37880..37896, 38152..38156 |
| AMMU, TATTOO, BARBER, WARDROBE, CLOTHES, JUNKFUD (60..65) | runs | 9660..11032 (shared menus), 38160..40328 |
| CARMOD1 (66) | planned (mod garages) | **gate 9328**, 9676..10184 and 11016..11036 (shared menus), **40328..41948** |

The other stock scripts are not started and not planned. Their state:

- the cranes: 41948..42064;
- IMPOUND: 42064..42984;
- VALET: 42984..43792;
- parachute, BCESAR, dance, strip club, girlfriends, planes and trains: elsewhere above 33072 or
  below 21412.

**No stock streamed script uses 21412..33072.** Our mission and economy blocks sit there.

## The lifted gym missions (gap register TD-4)

Stock missions 114 to 116 (`GYMLS`, `GYMSF`, `GYMLV`), lifted by `saearth.scm.gyms`, and the
stock `GYM` thread (main@75338, 495 bytes) they are started by. Read from the user's own
`main.scm` by walking every instruction (2026-12-26; not tested in game):

- **Kept at stock offsets:** 8, 12, 1636, and 9648, 21380..21396, which the gym brains share.
- **Moved into the mission block** (slot of registry number 6, which all three share):
  172 (area scratch), 32608 (cleared by `GYMLS` only), 32612, 32616, 32632 (progress given, one
  each), 32620, 32624, 32628 (which style was learned last, read by all three). Our copy of the
  thread reads the player's area into the word after them (the stock thread uses 2880).
- **Shared scratch:** 292..300 (`GYMLV` only), mapped as for the side jobs.
- 32608..32632 is used by nothing else in the stock script (32636 belongs to mission 117, the
  trucking job). It does not touch the missions, economy or houses blocks.

## The fast-food meal count

Read from the user's own `main.scm` and `script.img` (2026-12-26; not tested in game).
`engine/tests/test_food_reset.py` checks these facts against the install.

- **JUNKFUD** (Burger Shot, Cluckin' Bell, Well Stacked Pizza):
  - On the first meal of a run it takes the game timer into 21140 and sets 2688 to 1
    (JUNKFUD@6256..6275).
  - Each meal adds 1 to 2696 (@6296).
  - At 11 or more the player throws up (@7318, `EAT_VOMIT_P`).
  - From then on every buy fails its `11 > 2696` test (@1591, @6188). The shop shows `FOOD1`
    once per visit, using its own flag 40180.
  - JUNKFUD never clears 2688 or 2696.
- **The stock main loop** clears them (main@60102..60183):
  - It runs every frame while the player is playing.
  - When 2688 is 1 and the game timer minus 21140 is 180,000 ms or more, it sets 2688, 2696,
    40180 and its scratch 21132 to 0.
  - Nothing else in the stock script clears them. No mission block touches 2688 or 2696; the
    new-game start-up sets both to 0 once.
- **Our main.scm** had no such code, so one overeat locked the food shops for good, and the
  save kept the lock.
  - The shop watcher (`minimal._emit_shop_watcher`) now does the same check every frame,
    with two of its own locals in place of stock's main-only scratch 21136 and 21132.
- **Vending machines, food carts, hot dog vans and bar staff** (VENDING_MACHINE,
  FOOD_VENDOR, HOTDOG, BAR_STAFF) never touch these globals and have no meal limit.

## The language, and the rest of the stock main loop

Read from the user's own `main.scm` and `script.img` (2026-12-26; not tested in game).
`engine/tests/test_language_global.py` checks the language facts against the install.

- **The stock main loop** (main@60051..61784, `WAIT 0` at the top) runs its body only while
  the player is playing (main@60055). It writes the current language into 616 every frame
  (main@60089, `GET_CURRENT_LANGUAGE`).
- **The shop scripts and the mod-shop script** (AMMU, TATTOO, BARBER, WARDROBE, CLOTHES,
  JUNKFUD, CARMOD1) read 616 to lay out their menus for the five languages. Each writes it
  itself only after `HAS_LANGUAGE_CHANGED` (a change made while it runs; AMMU@698..757,
  TATTOO@573..632, BARBER@711..746, WARDROBE@649..732, CLOTHES@881..940, JUNKFUD@632..667,
  CARMOD1@1466..1537).
- **The gym machines** (GYMBIKE, GYMBENCH, GYMTREAD, GYMDUMB) read 616 for their menu
  (German 2 and Spanish 4 get a wider one, e.g. GYMBIKE@1697..1722) and never write it.
- **Our main.scm** never wrote 616, so it stayed 0 (English) and the menus of a German,
  French, Italian or Spanish game used the English layout. The main thread now writes it
  in its own loop (every 250 ms, before its first wait) whenever the map runs a script that
  reads it: shops, mod garages, or gym machines (`minimal._reads_language`). The lifted gym
  missions (stock blocks 114..116) do not use 616; the lifted betting block keeps its copy in
  a slot of its own, which the economy thread fills before each launch.

What else the stock main loop does every frame, and where our main stands (offsets in the
user's main.scm):

| Stock main | What | Used by a script we run? | Ours |
|---|---|---|---|
| main@60071 | `GET_AREA_VISIBLE` into 172 | the lifted gym missions use 172 | not needed: each writes it itself just before it reads it (`GET_CHAR_AREA_VISIBLE`), and the lift moves it into their own state |
| main@60076 | stat 181 (cities unlocked) into 100 | no | not needed |
| main@60084 | day of the week into 160 | no (only the date scripts below) | not needed |
| main@60089 | language into 616 | shops, CARMOD1, gym machines | **done (this change)** |
| main@60094 | `GET_CITY_PLAYER_IS_IN` into 7464 | no (only the beach gym check below) | not needed |
| main@60102..60183 | the fast-food meal count reset | JUNKFUD | done (shop watcher) |
| main@60190..60312 | stream and start CARMOD1 while a mod garage is open (instances in 2852) | CARMOD1 | done in `scm.modshops` (own instance count 29000) |
| main@60316..60390 | stream and start `PLAYER_PARACHUTE` (script 0) while the player has a parachute (weapon 46) | **not run** | **missing**: our maps place parachute pickups (`data/pickups/stock-pickups.txt`) but never start the script that opens the parachute; owner's call |
| main@60394..60475 | stream and start `CAMERA` (script 75) while the player has a camera (weapon 43) and no mission runs | **not run** | **missing**: our maps give cameras (`weapon_gift`) and snapshots; what CAMERA does is not read yet; owner's call |
| main@60479..60941 | the two dates scripts BCESAR2 and BCESAR3 (scripts 2, 3) by day and hour; 1668, 1672, 356 | no | not needed (story content; both jump into the stock main part) |
| main@60948..61162 | `LOWR_CONT` (script 22) near the Unity Station lowrider meet (780, 776) | no | not needed (stock place; jumps into the stock main part) |
| main@61169..61464 | the 2832 request: launch mission blocks 3..10 (arcade games, pool, betting) | betting (2832 = 4) | done for betting (economy thread); the other cases are for scripts we do not start |
| main@61471..61503 | while a mission runs: 2832 back to -1 (and 356) | betting | done: the economy thread sets 2832 to -1 after each request |
| main@61510..61620 | `CARPARK1` (script 70) in one Las Venturas box | no | not needed (stock place) |
| main@61624..61777 | in Los Santos near the beach gym (658, -1866): the day's workout total 21396 back to 0.0 once the date moved on (edge flag 628) | gym machines read 21396 | not done: stock does it only at that one outdoor spot; indoor gym machines reset the total themselves once it passes 200 (GYMBIKE@5284..5301), so stock indoor gyms behave as ours. Owner's call whether a map's gyms should start each day fresh |

The lifted side jobs were checked the same way: every global the stock main loop or its
start-up writes was looked for in each lifted block (betting 7, the gyms 114..116, taxi
121, paramedic 122, firefighter 123, vigilante 124). Betting reads 616 (handled: its own
slot, filled by the economy thread before each launch); the gyms set 21396 and write 172
themselves before reading it; paramedic, firefighter and vigilante write 100 themselves
(`GET_INT_STAT` 181) before reading it; taxi uses none. Nothing else is missing for them.

The new-game start-up just before the loop also sets 10196 to 1 (main@59962, "the Binco
shop was visited"): WARDROBE lists Binco's clothes only while it is 1 (WARDROBE@9711),
and CLOTHES sets it on a visit to Binco (CLOTHES@10358). Our start-up does not set it, so
the wardrobe does not offer the Binco clothes the player starts in until he visits a
Binco. Not changed: the shop table's stock settings are off unless asked for
(`--shop-globals`), and this is the owner's call. The other start-up values there
(2708, 2768..2820, 2836, 2848) are read by no script we run.

## Known overlaps (not fixed here)

- **Gym brains.** GYMBIKE writes 16 and 24, and GYMTREAD writes 28 and 36. Our player group,
  blip handle and pickup handle sat there; they moved to 44, 32 and 40 with TD-5 (2026-12-26),
  and `test_the_gym_brains_globals_are_free` holds it.
- **Safe-house block.** 42000..43184 lies on the cranes', IMPOUND's and VALET's state.
  - None of those scripts is started or planned.
  - Lifting valet or impound (TD-19) needs that block moved first. The save gate moves with it,
    and progress transfer finds a map's save by the gate.

## Saves

A save holds the whole global space.

- **Save folders.** A build whose `main.scm` changed gets its own save folder, because the
  fingerprint in `build/glue/houses.py` covers `.scm` files. An old save is never loaded
  against the moved economy block.
- **Progress transfer.** `build/continuity.py` reads cash, the save gate (42000), the mission
  block's mark, version and passed flags, the safe-house owned flags and the zone block. It reads
  nothing from the economy block. The move therefore needs no change to the mission block's
  `LAYOUT_VERSION`.
