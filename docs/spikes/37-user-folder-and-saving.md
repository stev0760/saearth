# Spike 37: the user-files folder and saving

Follows spike 36 check 10 ("the user-files redirect does not hold") and check 9 (clothes
shop and barber not proven). Build used: `c36s` (spike 36's saving build, fingerprint
`a708b9cfd90e9098`, not rebuilt). Plugin changed; no engine code changed.

## 1. Who rewrote the user-folder buffer

**Read from the work copy's 1.0 US exe** (`gta_sa.exe`, md5 `170b3a91...`, a small
capstone script in the scratchpad; nothing executed):

- `InitUserDirectories` at 0x744FB0 starts `sub esp,0Ch; lea eax,[esp]; push eax;
  jmp 0x406807`. The jump goes to a protector stub that pushes a computed constant and
  jumps straight back to 0x744FBD. There is no test of the buffer anywhere.
- From 0x744FBD the function, on **every** call:
  1. `RegOpenKeyExA(HKEY_CURRENT_USER, "Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders")`;
  2. `RegQueryValueExA(..., "Personal", ..., 0xC92368, size 0x100)`: the Documents path
     straight into the user-folder buffer;
  3. appends `\GTA San Andreas User Files`, creates the folder (`CreateFileA` /
     `CreateDirectoryA`), copies the path into 0xC92268 and 0xC92168 and appends
     `\Gallery` and `\User Tracks`, creates those;
  4. returns 0xC92368. If the registry key cannot be read it writes `data` instead.
- gta-reversed's version starts with `if (gta_user_dir_path[0] != '\0') return ...`;
  the shipped 1.0 function does not. That early exit is not in the exe.
- Direct callers (an `E8` scan of every section): 0x538860 (`CFileMgr::SetDirMyDocuments`,
  called before every settings read and write), 0x619075 (`C_PcSave::SaveSlot`: on
  every save) and 0x747470 (`psInitialize`, followed by `C_PcSave::SetSaveDirectory`).
  No other code in the exe refers to the strings `Personal` or `\GTA San Andreas User
  Files` or to 0x744FB0 as data.
- No other module refers to 0x744FB0, 0xC92368, 0xC92268 or 0xC92168 as a literal
  (`modloader.asi`, its eleven `std.*.dll` plugins, `GInputSA.asi`, `wshps.asi`,
  `d3d9.dll`, the audio dlls). The run logs below also list every caller at run time.

**So:** the plugin filled the buffer at load, and the very next call of the game's own
function (psInitialize, then every `SetDirMyDocuments`) put the Documents path back.
Nobody else wrote it. The spike 32 observation that `gta_sa.set` in Documents changed
at the moment of saving fits: `SaveSlot` calls the function, which resets the buffer,
and the settings write that follows goes to Documents.

## 2. The fix (plugin, `plugin/src/mapgame.cpp`)

- With a map active the plugin replaces `InitUserDirectories`: after checking the nine
  stock entry bytes (`83 EC 0C 8D 44 24 00 50 E9`) it writes a 5-byte jump at 0x744FB0
  to its own function, which has the same contract (cdecl, no arguments, returns
  0xC92368), creates `saearth-user`, its `Gallery` and `User Tracks`, fills the three
  buffers with them and returns the first, on every call. The game's function is never
  run again, so the registry and Documents are never looked at.
- If the bytes are not the stock ones or the page cannot be written: nothing is
  patched, the buffers are not touched, the plugin logs that saving stays off, and the
  save gate stays shut (fail closed).
- The gate check (`UserFolderHolds`, every frame) now needs both: the buffer holds our
  folder **and** our jump is still at 0x744FB0. A shut gate logs which of the two
  failed.
- The replacement records who calls it (return address, module, count; first eight
  distinct callers). The log at game init says how often and from where.
- Test commands for the harness (`plugin/src/main.cpp`, `plugin/README.md`):
  `loadgame <slot>` (the pause menu's load path: the game's own slot check through the
  save-name buffer, the start-a-game settings, the slot, the load flag) and
  `globals <name> <offset> <count> [stride]` (read-only log of script globals).

## 3. Set-up for the game runs

- Plugin before: `local/hold-37/saearth.asi.before` (md5 `43c3ec3eb8007147f1dd06d6515f916e`).
  Sources before: `local/hold-37/main.cpp.before`, `mapgame.cpp.before`.
- Build: the existing `local/spikes/c36s` (spike 36's saving build: `settings.safe_houses.saving
  = true`, shops plus `clothes_shop,barber`, fingerprint `a708b9cfd90e9098`). **Not rebuilt**;
  installed with `python tools/dev.py workcopy spike c36s --no-launch`, which replaced the
  installed `c36f` for the runs. Afterwards `c36f` was put back the same way; its
  `saearth-map.ini` and `saearth-places.txt` match the md5s taken before
  (`local/hold-37/exe-side-c36f.md5`).
- Before every launch: no `gta_sa.exe` running. Every launch through
  `tools/spikes/run_unattended.py` (muted test mode). No `report` or `ahead` command used.
- Documents (`E:\Users\...\Documents\GTA San Andreas User Files`, read only): names, sizes,
  times and md5 of every file, Gallery included, in `local/hold-37/docs-before.txt`; a copy of
  the owner's `gta_sa.set` as evidence in `local/hold-37/owner-gta_sa.set.copy`. Its time
  before this spike was 2026-11-27 06:01: runs earlier today, with the old plugin, still
  wrote it. That is the leak this spike closes.
- Shot lists `local/spikes/s37/run*.shots.txt`; pictures and logs `local/shots/s37-run*/`.

## 4. In game (tested)

| Run | What | Result |
|---|---|---|
| 1 | new game; buy the garage house `sh991f219644` ($15,000); a Hotring (494, a model no generator uses) driven into its box, walked out, 70 s at 2 km; buy the suite; money set to 123,457; save at the suite's save point | gate open, save made |
| 2 | fresh launch, new game, `loadgame 1` | loaded: position, money, owned flags, door; garage check invalid (the player was still in the suite's interior) |
| 3 | fresh launch, load, garage, shops | the suite exit by `walk` did not trigger; clothes door entered; barber not (landed on the awning, z 40.3) |
| 4 | fresh launch, load, leave the suite by `hold` on its exit marker, garage, shops with `space` | outdoors (area 0); garage empty; both shops entered, menus open, nothing bought (key timing) |
| 5 | new game, barber | **haircut bought** |
| 6, 7, 8, 8b | new game, clothes | 6 and 7 stopped one press short; 8 stalled on its first picture (nothing else in the log, no fault) and was repeated as 8b: **bought** |
| 9 | build `c36f` (installed again, saving off): the garage with a car released as a player's car would be | **not stored** |

Ten launches in all (1 to 8, 8b, 9), every one muted through the harness.

**The redirect (every run).** The log line `user files: ...\work-copy\saearth-user (settings
kept; InitUserDirectories replaced)`, then at game init `the game asked for its user folder 4
times so far` with `callers 0x747475 gta_sa.exe x1, 0x538865 gta_sa.exe x3` (psInitialize and
SetDirMyDocuments; the `saearth.asi x1` entry is the plugin's own first fill). After a load the
count rose to 5 (`0x538865 x4`). No caller from any other module was ever seen. The plugin did
not log callers after the save in run 1 (the per-change log line was added after run 1); that
the save's own call (0x61907A, SaveSlot) got our folder is shown by the files below, not by a
log line.

**The gate.** `saves: gate open (...\saearth-saves\lock-haven-pa\a708b9cfd90e9098\GTASAsf)` in
every run, at the menu, before the game starts (spike 36 F3: `gate shut: the user-files folder
is not ours`).

**Proof items:**

| Item | Result | Evidence |
|---|---|---|
| (a) Documents byte-identical | **pass** | `docs-before.txt` = `docs-after-run1.txt` (right after the save) = `docs-after-run3.txt` = `docs-after.txt` (after all ten launches): same names, sizes, times and md5, `gta_sa.set` `4726bc2b...` included. The folder times did not move either (top folder and `User Tracks` 2026-01-26, `Gallery` 2026-11-26 05:38, as listed before the first launch), so nothing was created and deleted there |
| (b) settings file in `saearth-user` | **pass** | it already existed (seeded earlier from the owner's copy, md5 `4726bc2b...`, time 06:01). Run 1 rewrote it (10:06:04, md5 `b1f819f8...`, 6 s after the save) and later runs rewrote it again (`local/hold-37/user-after*.txt`), while Documents did not change |
| (c) save in `saearth-saves/<map>/<fingerprint>/` | **pass** | `local/work-copy/saearth-saves/lock-haven-pa/a708b9cfd90e9098/GTASAsf1.b`, 202,752 bytes, 10:05:58, md5 `c577b9c8...` (copy `local/hold-37/GTASAsf1.b.run1`); "Save Successful" (`s37-run1/save_done.png`) |
| (d) load: position, money, house | **pass** | run 2: `loadgame slot valid, loading` from a new game (money 500, at 0,0, only the starter owned). After the load: player (2233.2, -1107.9, 1050.9) area 5, where the save was made; money 123,457 (the odd value set before saving); owned flags of the suite and the garage house 1 as before the save (`globals ... 42100=1 42112=1 42136=1`); the garage house's door leads into its room (`door_used="SVLASM"`, area 11). Picture `s37-run2/after_load.png` (with the "This map was rebuilt" box: older builds have saves). Run 4 repeated the load and left the suite through its door to the street (area 0) |
| (d) car in the garage | **fail: not stored** | run 1's car was **not a valid test**: the `vehicle` command makes a script (mission) car (`494/2/...`, created-by 2), which the game never streams out, so it stayed in the pool 1.5 km away whatever the garage did, and a car not in a hide-out is not in a save. Run 9 (build `c36f`, the same house and box) adds `release` (MARK_CAR_AS_NO_LONGER_NEEDED: created-by 1, as any car): bought the house, the released Hotring driven into the box (`494/1/3m`), walked out, 10 s near, 70 s at 2 km: the car left the pool (`far_all`: only 4 parked cars). Back at the box, walked in, 10 s: **no vehicle within 12 m** (`garage_cars_2`), no 494 anywhere. A generator never makes a 494, so a stored car would have shown. **So the doorless garage box does not store cars**; nothing a player leaves there survives leaving the area, nor a save. Why the hide-out never takes the car is **not** found (whether the game registers the box as a hide-out at all was not checked) |
| (e) no faults | **pass** | no `FAULT` in any run's `saearth-runtime.log`; the in-game `loadgame` (CheckSlotDataValid mid-frame) did not fault in three loads |

The gate's fail-closed paths are by code (section 2); they were not tested in game by breaking
the jump.

## 5. Clothes shop and barber (tested)

**Why spike 36 never got through the doors:** its shot list held the player on the
places-file point, which is the enex's **exit** spot (where the game puts a player who leaves),
about 3 m in front of the door marker (`barber_25` 908.27, -128.55 against the door 908.67,
-125.58; `clothes_shop_24` 463.54, -676.56 against 460.70, -677.53; from `shops.ipl`).
Standing there never triggers the door. Two more harness faults turned up on the way:

- `hold ... ground` at the barber door lands on the awning (z 40.3), 3 m above the marker; a
  `walk` from the exit spot to the door works (as spike 36 5a found for houses);
- the shop menus take **space** to view and to buy and **enter** to back out (the menu's own
  help text, `s37-run4/barber_menu.png`); spike 36 pressed enter, which quits. A press made
  while the menu changes screen is lost, so the list needs more presses than steps.

Results:

- **Barber: pass.** Run 5: walked in (area 2, stock `barb` script running), sat on the chair
  spot, space views "Cesar & 'stash", space buys: money 200,000 to 199,950 ($50)
  (`stats barber_k2`, `s37-run5/barber_k2.png`); the moustache is on CJ in the run's later
  pictures.
- **Clothes shop: pass.** Run 8b: in (area 15, stock `cloth` script), changing-room spot,
  space = Torso, down = Green Hoody, space = view, space = buy; on leaving the menu money
  200,000 to 199,955 ($45) and CJ wears the hoody (`s37-run8b/clothes_done.png`). Run 5's
  try picked the first item, the black tank top CJ already owns ("You have already bought
  this!").
- **Also seen:** with the barber left without quitting its menu (run 4, teleported out), its
  menu text stayed drawn over the clothes shop's (`s37-run4/clothes_bought.png`): a harness
  artefact, not a player path.
- After a load, `walk` onto the suite's interior exit marker did not take the player out
  (run 3, and spike 32 run 2 the same); `hold` on the marker did (run 4). Not looked into.

## 6. Verdict on SAVING_DEFAULT

The conditions spike 32 set for switching save points on by default are met in game: the
redirect holds (Documents untouched through a save, three loads and the other launches), the
gate opens only with it, a save lands in the build's folder, and loading it restores the
player, money and houses. **My answer: yes, the proof justifies switching save points on**,
with two gaps the owner may want closed first:

- the load was made through the in-game load path (`loadgame`, the pause menu's own
  sequence); loading from the start-up main menu (the front-end branch of the main loop) and
  through the load menu's slot list were not exercised;
- the rebuilt-map refusal through the load menu was not exercised again (the help box is seen
  after every load).

The garage not keeping a car is a gap in the garage feature, not a saving risk.
`SAVING_DEFAULT` was not changed.

**For the owner to decide (not changed):** with no map active the plugin leaves the game on
its own folder, which is the owner's Documents folder. That is the design since spike 32 and
this spike did not touch it.

## 7. State after the spike

- Active in the work copy: `c36f` again (`modloader/saearth-spike-c36f`, exe-side files as
  before).
- Plugin installed: md5 `1f89cf3a1726200a9266f217294a3b36` (this spike's source, with
  `release`); the one before is kept in `local/hold-37/`.
- `c36f` was put back from `local/spikes/c36f` by the install command; only its exe-side
  files were compared with md5s taken before (no listing of its ModLoader folder was taken
  before the swap).
- `saearth-reports.txt` (94 lines, md5 `71339d0e...`) and `saearth-reports/` (94 files)
  unchanged.
- New in the work copy: the save `saearth-saves/lock-haven-pa/a708b9cfd90e9098/GTASAsf1.b`;
  `saearth-user/gta_sa.set` is now written by the game.

## Files

Changed: `plugin/src/mapgame.cpp` (InitUserDirectories replaced, gate check, callers),
`plugin/src/main.cpp` (`loadgame`, `globals`, `release`, user-folder log lines), `plugin/README.md`, this
note. No engine code changed.

# Part 2: the start-up menu load, a rebuilt map's load menu, the help box, the garage

Same rules as part 1: every launch muted through `run_unattended.py`, no `gta_sa.exe`
running before each, no `report` or `ahead`. Builds: `c36f` (installed, saving off) and
`c36s` (saving on), both already in `local/spikes/`; **no map was built**. Runs 10 to 15b,
eight launches (10, 11, 12 on `c36f`; 13, 14, 14b on `c36s`; 15, 15b on `c36f`).

## 8. Loading from the start-up main menu (tested)

**Harness.** New test file `saearth-menuload` beside the exe (it holds a slot number): with
it autostart does not start a new game; at the main menu the plugin presses keys into the
game's keyboard state as a player would (Enter on Start Game, Down, Enter on Load Game, Down
to the slot, Enter, Down, Enter) and saves pictures `menuload_*` (`MenuLoadStep` in
`main.cpp`). The pages and cursor items are logged after each key.

**Bug found and fixed.** The first try (run 14, `c36s`) showed **every slot "NOT PRESENT"**
although the build's folder held two saves (`s37-run14/menuload_list.png`): a player could
never load from the start-up menu. Cause (read in gta-reversed, measured in the exe): the
menu reads its slot list (`C_PcSave::PopulateSlotInfo`, 0x619140) when it starts up, from the
save-name buffer that `C_PcSave::SetSaveDirectory` (0x619040, its only caller is
psInitialize at 0x747476) had just set to `<user folder>\GTASAsf`, now `saearth-user`; the
plugin's per-frame fix of the buffer came only after. (Before part 1 the same moment used
Documents.) The pause menu reads its list again when opened in game, so in-game saving and
loading were not affected. Fix (`mapgame.cpp`): the plugin writes the build's save name into
the buffer when it loads and replaces `SetSaveDirectory` the same way as
`InitUserDirectories` (entry bytes `8B 44 24 04 68` checked first; the log line says
`SetSaveDirectory replaced`). The per-frame check stays.

**Result (run 14b, `c36s`): pass.** The Load Game page lists the build's two saves ("IN THE
BEGINNING", 10:05:58 and 11:14:44) and none of the owner's six (`s37-run14b/menuload_list.png`).
Enter on slot 2 loaded it at once (the start-up menu asks no "unsaved progress" question):
`game state 8`, `game initialised`, then in game money 98,765 (set just before the run 13
save), player at the suite save spot (2233.2, -1107.9, 1050.9) area 5, owned flags suite and
garage house = 1.

## 9. A rebuilt map's load menu (tested)

`c36f` (fingerprint `60aa88bebf24fcaa`) installed while `a708b9cfd90e9098` (`c36s`) holds two
saves and `2b2f410ce6af277d` one. Run 15b, start-up menu, Load Game: **all eight slots "NOT
PRESENT"** (`s37-run15b/menuload_list.png`); Enter on slot 1 did nothing (page stayed 9, no
question, `menuload_after.png`); no fault; the game stayed in the menu until the harness
closed it (that run's "timeout" is the harness waiting for a game that was never started).
So a save of another build is **never offered**; it cannot be picked. A save copied by hand
into another build's folder was not tried (the game would then load it; spike 32 explains why
that scrambles the script).

## 10. The "This map was rebuilt" help box once per build (tested)

The plugin now writes `older-builds-told.txt` into the build's save folder when it shows the
box and does not show it again while that file is there (the load menu lists only
`GTASAsf*.b`, so the marker is never offered). Seen: run 13 (`c36s`, first launch with it)
logged `saves: told that older builds have saves (once for this build)`; runs 14 and 14b on
the same build did not, and nothing in their pictures shows the box. On `c36f` the marker was
written in run 11 (10:57) and runs 12 and 15b did not show the box.

## 11. The garage (tested)

New read-only harness command `garages <name> <radius>`: the game's garages near the player
(name, type, door state, flags, door position, box), the cars a hide-out holds
(`aCarsInSafeHouse` by `FindSafeHouseIndexForGarageType`) and each car within 20 m with
`IsPointInsideGarage` and `EntityHasASphereWayOutsideGarage(car, 1.0)` (addresses and layout
from gta-reversed, as documentation).

**What the game does with our box** (run 10, `c36f`, house `sh991f219644`, garage `s991f21`,
type 18 = a stock hide-out type, the Rockshore safe house's):

- before the purchase: `door=0 flags=0x4A` (inactive, as the script set it); after: `door=1
  flags=0x08` (active, open): the script's ACTIVATE_GARAGE works;
- the box is right: 5.0 x 6.5 m, 4 m high, a stock hide-out type with its own safe-house
  slot (2);
- the hide-out works **without any door object**: the stock IPL hide-outs have door models,
  but the 1.0 exe moved this door from open to closed (`doorpos 1.00` to `0.00`) as the
  player walked away and opened it again for the player on foot at its edge.

**Why the car was not kept in part 1 and run 10: the harness parked it half in.** Its drive
points ended at the box's side or door line (run 10: the car's centre 0.5 m inside the
doorway, `inside=1`). When the hide-out closes, the game removes every non-mission car whose
**centre** is inside, but **stores** only those with no part sticking out
(`CGarage::StoreAndRemoveCarsForThisHideOut`, read in gta-reversed): run 10's car was
removed and not stored (`stored=0,0,0,0`, gone from the pool). Part 1's run 9 was the same.
No engine change was needed for storage itself; **no garage-writing code was changed**.

**Proof:**

| Step | Run | Seen |
|---|---|---|
| park an ordinary car fully inside | 11, 12 (`c36f`) | `release`d Hotring (created-by 1) driven in: `inside=1 sticks_out=0` |
| walk away | 11, 12 | door closed, `stored=494,0,0,0`, the car removed from the pool |
| 2 km away for over a minute | 11, 12 | `far_all`: no 494 in the pool (70 s at (2000, -300)) |
| come back on foot to the box's edge | 12 | door open again, `stored` cleared, `494/1` at (2878.4, 903.7), 1 m from the box centre: the car is back. In run 11 the player stopped 12 m away and the box stayed shut (it opens only for a player at its edge) |
| save with the car stored | 13 (`c36s`) | car stored (`stored=494,...`), suite bought, money set to 98,765, saved to slot 2: `GTASAsf2.b` 11:14:44 |
| load (start-up menu) and come back | 14b (`c36s`) | after the load, out of the suite to the street, walked to the box's edge: `494/1` at (2878.4, 903.7) `inside=1`, the same spot as before the save |

**Still a risk for players (not fixed, for the owner):** nothing on the ground shows the
box, and a car left with its centre inside but its body sticking out is **deleted** when the
hide-out closes (stock rule; a stock garage's walls and door make it hard to do). A visible
garage (walls and a stock door model) or a marked pad would make it safe; that is a build
change I did not make.

## 12. No map active (read in code, not tested in game)

With no map active `RedirectUserFolder` and `PrepareSaves` return at once ("no map active,
the game's own folder"): no jump is written, the buffers are not touched, the game uses its
own user folder, which is the owner's Documents folder. Left as it is, by decision.

## 13. More in the user-folder log

Run 13's log shows the save's own call reaching our function:
`user files: 5 calls, callers ... 0x61907A gta_sa.exe x1` (SaveSlot) right at the save, and
Documents stayed identical (below). That closes part 1's gap.

## 14. State after part 2

- Documents: still identical to `docs-before.txt` (`local/hold-37/docs-after2.txt`), folder
  times unchanged.
- Active: **`c36f`** (`modloader/saearth-spike-c36f`; `saearth-map.ini` md5 `68301ebd...`,
  `saearth-places.txt` `2937acc8...`, as before part 1). Saving is off in that build (as
  built).
- Plugin installed: md5 `eaf744c8699d8ee961d9a420bce2e34f` (`plugin/build/saearth.asi`, the
  same).
- New in the work copy: `saearth-saves/lock-haven-pa/a708b9cfd90e9098/GTASAsf2.b` (run 13)
  and an `older-builds-told.txt` in `a708b9cfd90e9098` and `60aa88bebf24fcaa`.
- `saearth-reports.txt` (md5 `71339d0e...`) and the 94 report files unchanged.

## Files (part 2)

`plugin/src/mapgame.cpp` (SetSaveDirectory replaced, help box once per build),
`plugin/src/main.cpp` (`saearth-menuload` start-up menu test, `garages`, `release`, the help
box log line), `plugin/README.md`, this note. No engine code changed.
