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
| 29000..29008 | mod garages: CARMOD1 instance count (stock keeps it in 2852), the player's area for the heading fix (`modshops.G_INSTANCES`, 2026-12-26) | no |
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

## Gym machines after a death, an arrest or leaving the room

Read from the user's own `main.scm`, `script.img` and `gta_sa.exe`, and from the
gta-reversed checkout as documentation (2026-12-26). **Nothing here was tested in game.**
`engine/tests/test_gym_guard.py` checks the script facts against the install. Validation
defect G1 (`local/val2/validation-notes.md`, run val2-run5) is the case seen in game.

**Loops that never end after a death [read].** These wait for an animation's time to pass
a mark. They skip the time read while CJ is dead, and they never pass back through the
script's top, where it ends itself when out of range or when its object is gone:

| Script | Loop | Waits for |
|---|---|---|
| GYMBENCH | @2343..@2406 | get-on, `GYM_BP_GETON` time > 0.75 (7296) |
| GYMBENCH | @7056..@7120 | get-off after more than four reps, `GYM_BP_GETOFF` > 0.26 (7300) |
| GYMBENCH | @7683..@7747 | get-off after four reps or fewer, `GYM_BP_GETOFF` > 0.26 (7300) |
| GYMDUMB | @2663..@2729 | pick-up, `GYM_FREE_PICKUP` > 0.7789 (7304) |
| GYMDUMB | @7154..@7221 | put-down, `GYM_FREE_PUTDOWN` > 0.3 (7308) |

- **After a death the animation is gone.** GET_CHAR_ANIM_CURRENT_TIME then returns 0.0
  (gta-reversed `GetCharAnimCurrentTime`), so the time never passes the mark.
- **val2-run5 hit the third loop.** It quit the set with 0 reps, so it was in
  @7683..@7747; the notes named its twin at @7056.
- **GYMBIKE and GYMTREAD have no such loop.** Their other waits end on their own: asset
  loads, the menu loop (which leaves on a death), and "button released".
- **VENDING_MACHINE and FOOD_VENDOR cannot hang.** Each has one WAIT, at the top of its
  loop, behind the object and range checks.

**Even without a hang, the shared state stays set [read].**
- A death in the rep stage or in the weight menu sends the brain back to its top. There it
  ends itself by range, but it leaves 7320 (the shared stage, which every machine's prompt
  waits for) and its counters as they were.
- GYMDUMB clears its counters only when CJ is alive (@7618).
- A death in the weight menu leaves that menu on screen.
- Only GYMTREAD's start clears 7320 (@161). That explains val1's case: 7320 was left at 5.

**What ends a brain [read].**
- Only the script itself does: TERMINATE_THIS_SCRIPT at its top when out of range or when
  its object is gone.
- `~CObject` only takes the object off the brain waiting list. It never ends the object's
  script.
- TERMINATE_ALL_SCRIPTS_WITH_THIS_NAME goes through the same `ShutdownThisScript` as
  TERMINATE_THIS_SCRIPT (gta-reversed `ScriptCommands.cpp`, `BasicCommands.cpp`). Ending a
  brain from outside is therefore the same as the brain ending itself by range, which
  stock relies on at every gym exit.

**What stock does [read, not tested in stock].**
- Stock main.scm (main part and every mission block) never names 7252, 7256, 7316, 7320,
  7324, 7360, the counters or the menus.
- Its only TERMINATE_ALL_SCRIPTS_WITH_THIS_NAME calls are for INT, AUDIOL, APGATE, A_CONT,
  A_ALAP and MOB_VEG.
- So stock has nothing that recovers a stuck or interrupted machine. The stock game
  behaves the same, which is why our script adds its own guard.

**Which check blocks the other rooms' prompts: not found.**
- Every prompt gate was listed:
  - GYMBENCH @698..@822: 7320, CJ alive, its locals 23 and 27, no jetpack, the use point.
  - GYMTREAD @611..@735: 7320, 7324, 7360, its local 27.
  - GYMDUMB @759..@972: 7320, its locals 17 and 21.
  - GYMBIKE @1026..@1127: only its locals 20, 28 and 29, no global.
- In val2-run5, 7316, 7320, 7324 and 7360 all read 0 in GYM2, yet the bench and the
  treadmill gave no prompt.
- So the blocker is outside these gates (HUD or engine side) and was not pinned. The help
  box state is the likeliest suspect: the stuck bench died with its own permanent help
  text possibly up (GYM1_25, cleared only 9 s into a set).
- The guard clears what the machines' own end-of-use blocks clear, CLEAR_HELP included.
  Whether that brings the prompts back is the one thing the in-game check must confirm.

**Our guard (`saearth.scm.brains.GYM_MACHINES`, thread `SAEMACH` in `scm/minimal.py`).**
It runs only when the map registers a gym machine, and names only the globals of the
machines registered.
- **After a death or an arrest.** IS_PLAYER_PLAYING turns false, then true again. CJ is
  then at a restart point outdoors in area 0. The guard ends every instance of GYMBIKE,
  GYMBENC, GYMTREA and GYMDUMB by its SCRIPT_NAME. The next visit's objects start fresh
  ones.
- **Leaving the room mid-workout.** This is the area going from non-zero to 0 while 7320
  or 7324 is set, for example a teleport. The guard ends nothing here, because a brain
  still near the player must not lose its script.
- **Then, on either trigger:**
  - It clears every machine's counters (bike 34868/34872/34876, bench 34952/7272,
    treadmill 35000/35004/35012, dumbbells 35052/7272).
  - When 7320 or 7324 was set, it also deletes the machines' menus (34848, 34936, 34992,
    35036), clears the help box, and gives back control, collision and the camera.
  - It sets the stage flags back to 0, as the machines' own end-of-use blocks do: 7320,
    7324, 7316, 7252, 7256.
- **Left out on purpose.**
  - REMOVE_ANIMATION and CLEAR_MISSION_AUDIO 4. A stale animation reference only costs
    memory. Removing one could unload a block another script holds (the lessons load
    GYMNASIUM).
- **Found, not fixed: the barbell leak.** The stuck bench's barbell (model 2913, its local
  30) is left behind. It is seen falling at GYM1 in the val2-run5 log, and no handle to it
  is reachable from outside. Stock leaks it the same way.
- **The lessons.** GYMLS, GYMSF and GYMLV start with the HAS_DEATHARREST_BEEN_EXECUTED
  branch. Its clean-up sets 9648 and 1636 back to 0 (GYMSF @5449). A death or an arrest
  during a lesson ends it the stock way [read].

**The workout dates (open question O1).**
- **What the command returns [read, exe].** In the 1.0 US exe, GET_CURRENT_DATE (0835) is
  case 1 of the 2100..2199 switch (jump at 0x470AC7, table 0x472178, case at 0x470B03). It
  writes the zero-extended bytes at 0xB70154 (day of the month) and 0xB70155 (month) to
  its two outputs. gta-reversed `CClock` names those bytes and starts them at day 1,
  month 1.
- **The harness's -1 is unexplained.** The command cannot return -1. Yet the harness read
  21384 = -1 after every workout, and nothing in our main.scm, stock main.scm or any stock
  streamed script writes 21384 except 0835. The reading stays unexplained.
- **New-game values.** Stock INITIAL (mission 1 @274876..274904) sets 21380..21392 to -1
  and 21396 to 0.0. Our start-up now does the same when the map has a gym machine or a
  gym room. Before, they started at 0. That made no difference to the check while the day
  is at least 1.
- **Can the machines lock for good? Yes, in two cases [read, not reached in game]:**
  - **The stock year wrap.** The check is "day > stored day or month > stored month".
    After a capped workout on 31 December, no later date passes, so the machines stay
    locked for good. Stock has the same flaw.
  - **A month that never changes.** If the month really stayed constant, as the harness
    logged, a capped workout on a month's last day would lock them for good too.
  - Not changed: changing the rule is the owner's call. The cap needs more than 200 in
    21396, about 50 stamina points of work in one day.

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
