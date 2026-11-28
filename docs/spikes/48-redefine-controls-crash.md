# Spike 48: the crash in Redefine Controls

Date: 2026-11-27, afternoon. Owner's report: the game crashes when he opens Redefine
Controls in the options menu. That was on d41c with plugin md5 `38a326f8`; his logs were
overwritten.

Every launch ran muted through `tools/spikes/run_unattended.py`, with no `gta_sa.exe`
running before it, and without the `report` or `ahead` commands.

Words used:

- **seen**: in a picture or the runtime log;
- **measured**: bytes read from the exe file or dumped from the game's memory;
- **inferred**: my reading, not checked.

## Result in short

- **Cause: the owner's widescreen mod `wshps.asi`.** This is the 2014 build, md5
  `4d24429c...`, dated 2014-01-12. It sits beside the exe in the work copy and in his
  own install.
- At load time it rewrites the exe's controller-setup screen,
  `CMenuManager::DrawControllerSetupScreen` at 0x57F300. On this exe the rewrite leaves
  the screen's loop bound wrong. The game faults on entering Foot Controls or Vehicle
  Controls under Redefine Controls.
- The crash is **not** caused by our plugin, our map or the user-folder redirect of
  spike 37. It happens:
  - with our map active;
  - with the plugin idle (no map settings, so no redirect);
  - with the raised limits off;
  - with our map content removed;
  - with or without GInputSA.

  It never happens with `wshps.asi` moved aside.
- No fix was made. Undoing another author's patch inside the owner's own mod is his
  decision (the options are at the end).

## How it was driven

New test-mode menu driver in the plugin. It is test only: it works only when the
autostart marker file is present.

- A file `saearth-menukeys` beside the exe holds blank-separated steps. A step is a key
  name (`up`, `down`, `left`, `right`, `enter`, `esc`, `space`, `back`, `tab` or one
  character), `pic:<label>`, `wait:<frames>` or `close`.
- With that file present the plugin does not start a game. It works the start-up menu
  by writing the keys into the game's keyboard state (`CPad::TempKeyState`), the way
  spike 37's start-up menu load did.
- It logs the page and entry after every key and on every page change.
- The same steps also run in the pause menu, through the shot command
  `menu <name> <steps...>`. That command was built, but the pause path was not run:
  the fault is in the same screen code either way.
- The path driven: start-up menu, then Options (page 33), Controller Setup (36),
  Redefine Controls (37), Foot Controls (38). On 38: Enter on the first action, the key
  `K`, then Esc back out.
- With GInputSA present, page 36 has no Configuration line (GInputSA hides it). Without
  GInputSA the stock line is entry 0. The step lists account for both.

## The runs

Pictures and logs are in `local/shots/s48-run*` and `local/hold-48/run*.txt`. Test
plugins (committed sources plus the driver) are in `local/hold-48/`.

| Run | Set-up | Result |
|---|---|---|
| 1 | d41c active, everything as installed | went to Mouse Settings by mistake (entry 1); no crash |
| 2 | d41c active, everything as installed | **FAULT** on entering Foot Controls |
| 3, 3b | GInputSA moved aside (3b with the Configuration line) | 3: stayed on page 36; 3b: **FAULT**, same address |
| 4 | `saearth-map.ini` moved aside: plugin idle, no user-folder redirect, map content loaded | **FAULT**, same address |
| 5 | map active, raised limits off (a temporary test switch, removed again) | **FAULT**, same address |
| 6 | `wshps.asi` moved aside | **no fault**: page 38 opened; Enter on Fire and `K` changed the binding; Esc back to the main menu; the settings went to `saearth-user\gta_sa.set` |
| 7 | the map's ModLoader folder moved out (base only), map settings in place | **FAULT**, same address |
| dumps | map active, with and without `wshps.asi` | the exe's code 0x570000 to 0x590000 dumped from memory at the first menu frame (a temporary test switch, removed again) |

The fault, the same in runs 2 to 7 (**seen**, runtime log and ModLoader's dump):

    FAULT code=C0000005 addr=0057FAAD (gta_sa.exe) read target=42F531A4
    eax=00000000 ebx=00000035 ecx=505F4F4E edx=0057FAAD esi=00BA6748 edi=00000035

## Why (measured)

`DrawControllerSetupScreen` loops over the actions of the page. Its loop bound is
computed inline (gta-reversed `GetMaxAction`): 22 foot actions with mouse and keys, 28
with a joypad, 25 in a vehicle. It is kept on the stack at `[esp+8]`.

In the loop at 0x57FA93 the code reads
`ControllerActionsAvailableOnFoot[i]` (0x865598) and indexes a 44-entry table of action
names on the stack.

The dump with `wshps.asi` differs from the dump without it in 526 places in 0x570000 to
0x590000. Three of those places decide the loop bound:

| Address | Stock (file, and in memory without wshps) | With wshps.asi | Effect |
|---|---|---|---|
| 0x57F87C | `0F B6 86 B7 00 00 00 83 C4 08` (read the foot or vehicle flag, then the count) | `83 C4 08 C6 44 24 0F 00 EB 2B` | jumps over the count code |
| 0x57F8B4 | `08` (`mov eax,[esp+8]`) | `18` (`mov eax,[esp+18h]`) | reads the count from another stack slot |
| 0x57FAE9 | `14` (`cmp ebx,[esp+14h]`) | `24` (`cmp ebx,[esp+24h]`) | compares the loop index with another slot |

Its other changes on this screen are jumps into its own code. Those are the font and
position scaling, and they are not looked into.

On this exe the slot it reads holds 53 (0x35) instead of 22. So:
- the loop runs past the 22 foot actions;
- `ControllerActionsAvailableOnFoot[53]` is text bytes `"NO_P"` (ecx 0x505F4F4E);
- the name lookup reads `[esp + ecx*4 + 38h]`, far off the stack, and faults.

**Inferred:** that version of the mod was written for an exe whose stack frame in this
function differs from this 1.0 US exe's (`sub esp,0D8h`).

## What was not proven

- **Not run:** the owner's normal game without our map, with `wshps.asi`. With no map
  active the game uses his Documents folder, and a run that did not crash would save
  settings there on leaving the menu.
  - **Inferred:** it crashes the same way. Runs 4 and 7 had the plugin idle or no map
    content, and only `wshps.asi` changes the faulting code.
- Not tried in the pause menu, nor with a controller attached. The fault is in the
  drawing of page 38, which both menus use.

## Side effects of the tests, and what was put back

- `wshps.asi`, `GInputSA.asi` and `GInputSA.ini` are back in the work copy. Their md5s
  match the owner's install (`4d24429c`, `d2d20ee0`, `e12d633e`).
- `saearth-map.ini` (md5 `68eac83a`) is back. The map folder is back in `modloader`.
- `Documents\GTA San Andreas User Files` is identical to the listing before
  (`local/hold-48/docs-before.txt`, `docs-after-crash-runs.txt`).
- `saearth-user\gta_sa.set`, the settings the game uses with our map:
  - Run 6 rebound Fire to `K` and saved the file. Against the owner's Documents copy,
    bytes 0x2CC, 0x2CD, 0x2D0 and 0x594 (the binding) differed, and so did 0xB1D (radio
    station, 11 against 6) and 0xB36 (video mode index, 1 against 46).
  - With mode 1 the next run (spike 41 run A2) played at 320 x 240.
  - The file is now the owner's own settings again: a copy of his Documents file (md5
    `4726bc2b`), the file the plugin seeded `saearth-user` from.
  - The file as it stood before these tests (md5 `b1f819f8`, last written in his
    13:53 session) was not kept and could not be rebuilt byte for byte. If he changed a
    setting in that session, it is lost.
  - The file after the tests is kept as `local/hold-48/gta_sa.set.after-tests-01bc67`.

## Options for the owner

1. **A newer version of the widescreen mod**, if one exists for the 1.0 US exe. Nothing
   was downloaded or looked up.
2. **Remove `wshps.asi` from the work copy only.**
   - His own install stays as it is.
   - The work copy would then have no widescreen fix.
   - Redefine Controls works (run 6).
3. **An opt-in repair in our plugin.**
   - Only when exactly the three patched byte sequences above are found, put the stock
     count code back.
   - That means 0x57F87C (10 bytes) and 0x57F8B1 to 0x57F8B4 (`mov eax,[esp+8]`).
   - Whether the 0x57FAE9 compare should stay at `[esp+24h]` (its own stack shift)
     needs a test. So does whether the mod's layout of the screen still draws right.
   - Fail-closed for any other bytes.
   - Not written: the coordinator decided it is the owner's call.

## Files

- `plugin/src/main.cpp`: the test-mode menu driver (`saearth-menukeys`, the `menu` shot
  command, `esc` and `back` keys). This is the only plugin change kept.
- `local/hold-48/`: run logs, code dumps (`dump/`), the test plugins, the settings files.
- `local/shots/s48-run1` to `s48-run7`: pictures.
