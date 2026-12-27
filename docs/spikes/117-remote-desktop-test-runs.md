# Spike 117: unattended test runs on a small remote desktop

Date: 2026-12-27. The test machine is used through a remote desktop session. With a
phone connected to the session the desktop was 1080x528, and from then on every
unattended run (`run_unattended.py`) ended at once: `RESULT: exited with code 0`, the
runtime log stopping at `game state 0`, the DXVK log `gta_sa_d3d9.log` stopping at
`Process set as DPI aware` (no device created). An hour earlier, on a 1920x1080
desktop, the same build ran.

**Status: fixed in the plugin's test mode, tested in game** on the smoke work copy
(Durango, the 1080x528 desktop, the remote desktop client in the background).

## What stopped the game: two things

### 1. No video mode the game accepts

The display offered one mode only. Read with `EnumDisplaySettings` (what DXVK's mode
list is built from): `0 : 1080x528x32`, nothing else.

`psSelectDevice` (0x746190, disassembled from the 1.0 US exe, gta-reversed as
documentation) chooses the mode like this:

- If the menu's mode list (`GetVideoModeList`, 0x745AF0) has an entry at the index
  remembered in `gta_sa.set` (`m_nDisplayVideoMode`, 0xBA6820), that mode is set
  (0x7462A1 to 0x7462BF). The list is as long as the display's mode count and holds
  only modes of at least 640x480 with a 4:3 or wide ratio. The test copy's
  `saearth-user\gta_sa.set` remembers index 46, from the 1920x1080 desktop: past the
  end of a list with a handful of entries.
- Otherwise it searches the modes for 800x600x32 exclusive (the loop at 0x746362;
  800, 600 and 32 are immediates moved into ebp, ebx and esi) and, finding none, calls
  MessageBoxA with "Cannot find 800x600x32 video mode" (0x7463C0) and returns 0, and the
  game quits.

Evidence, one run each, all muted through `run_unattended.py`:

| Run | Plugin change | Result |
|---|---|---|
| `night-desk-0` | none | exited with code 0 after 12 s, log ends at `game state 0` |
| `night-desk-diag` | the search looks for 1080x528 instead of 800x600; the remembered-index test left as it is | still exited with code 0 at once, no new DXVK lines |
| `night-desk-1` | both: the remembered-index test always goes to the search | DXVK created the device; the game reached the front end (state 7) |

What the two runs prove: the game failed in the remembered-index branch, not in the
800x600 search (with the search fixed alone nothing changed; with the branch skipped the
game started). How it failed there is inferred from the code and was not observed: the
read past the list's end found a non-zero word, the game tried to set mode 46, that
failed, and `psSelectDevice` returned 0 without a message box, which fits the run ending
at once instead of waiting on a dialog. With that branch skipped, the stock 800x600
search would have failed next (read from the code: the display has no such mode). So
the 800x600 minimum is real, but it was the second wall; the first was the stale
remembered index.

### 2. The start-up movies never end

`night-desk-1` then waited at game state 4 (the intro movie) until the timeout. A
`stall:` line added to the test mode showed why (`night-desk-3`): frame counter 0, the
game's window found and shown at 1080x528, not minimised, **foreground: none**. With the
remote desktop client in the background no window is in the foreground and the screen
cannot be read at all (`CopyFromScreen` fails with "The handle is invalid" even with the
game closed; the session itself is `Active`, not locked). The DirectShow movie never
plays to its end, and the state only moves on when it ends or a key is pressed.

## The fix (test mode only)

All in `plugin/src/main.cpp`, done only when `saearth-autostart` is next to the exe
(the runner's test mode), each after checking the exe's bytes:

- `FitTestRunToSmallDesktop`: only when the display offers no 800x600x32 mode and the
  desktop's current mode is at least 640x480x32: `je 0x746362` at 0x7462AB becomes
  `jmp 0x746362` (`E9 B2 00 00 00 90`), and the search's immediates at 0x746363 and
  0x746368 become the desktop's own width and height. The game runs full screen in the
  mode the desktop already has, so the display mode does not change. On a desktop with
  an 800x600 mode, nothing is written (the log says "stock mode choice").
- `SkipStartMovies`: the exe's flag at 0xC920CC (gta-reversed's `Windowed`) is set to 1.
  It has exactly three references in the 1.0 US exe: LOGO skips `Logo.mpg` while it is
  set (0x748AF2), PLAYING_LOGO/PLAYING_INTRO leave at once while it is set (0x748B1C),
  and the exe sets it itself when it loses focus during start-up full screen (0x748178).
  So it skips the two movies and nothing else.
- `LogStall`: while not in game, a `stall:` line every 20 s with the game state,
  frame counter, window state, foreground and menu flag.

A player's game (no autostart file) runs none of this.

## Result

`night-desk-4` (`durango-boot.shots.txt`): `RESULT: shots done`; states 0, 3, 5, 7, 8, 9;
`audio muted`; the picture `boot.png` shows CJ on the street in Durango with the HUD,
59 fps in the scripts line. Pictures are half the back buffer, as always: **540x264** at
1080x528. The runner killed the game after `shots done`, as it always does, and put the
settings file back.

The shot list's third line, `over_n 0 -400 ground+120 0 300 ground 1500`, gives no
picture: the same happened in the run on the 1920x1080 desktop (`night-durango0`), so it
is the shot line (camera lines take numbers, not `ground+N`), not this change.

## Later the same night: the session disconnected

At about 01:30 the remote desktop session went from `Active` to `Disc` (the phone left).
The desktop of a disconnected session is 640x480 with the usual list of modes, 800x600
among them, so the mode patch rightly wrote nothing. But the session then has no audio
device: the plugin logged `could not set the audio mute state`, and the game stopped at
game state 0 behind the stock message box "Grand Theft Auto SA cannot find Audio card
installed" (runs `night-desk-5` and `night-desk-6`; the `stall:` line now gives the
window's title and a message box's text, which is how this was read). In the exe,
psInitialize shows that box when `CheckDirectSound` (0x745840) fails and returns FALSE,
and the game quits once it is closed; past that check `CAudioEngine::Initialise` would
fail too and `CGame::InitialiseEssentialsAfterRW` would quit the game (gta-reversed).
So a disconnected session cannot run a test without an audio device (a machine
setting, out of reach here) or a silent stand-in for the game's audio engine (a large
change, not tried). Nothing was changed for it; the next test needs the session
connected, at any size of 640x480 or more.

## Not covered

- A normal desktop was not available to test on tonight. There the mode patch writes
  nothing (an 800x600 mode is offered), but the movie skip applies to every test run,
  so the states go 0, 3, 5, 7 instead of 0 to 7. One run on a 1920x1080 desktop should
  confirm it.
- A desktop under 640x480 (a phone in portrait): the plugin writes nothing there and
  logs that the game will likely not start; untested. A windowed run would be the route
  there; not tried.
- The menu's own mode list (`GetVideoModeList`) leaves out modes whose height/width is
  not 4:3, 5:4, 5:3, 16:10 or 16:9 (gta-reversed, `IsFullScreenRatio`,
  `IsWideScreenRatio`); 1080x528 is 0.49, so on this desktop the list is empty. Opening
  the Display Setup page (a `menukeys` test) would then walk or read an empty list and
  likely hang or crash. No shot list of tonight's uses `menukeys`; not tried.
- The test copy's `gta_sa.set` still remembers mode 46. On a 1920x1080 desktop it is
  valid again and the patch is not applied.
