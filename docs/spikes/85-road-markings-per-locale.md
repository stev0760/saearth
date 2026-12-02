# Spike 85: road markings per locale, and on the left (tasks BL-19, BL-9a)

Until now every map took the US road markings (`roadlook.MARKINGS["us"]`): a yellow
double centre line on main roads and a yellow left edge on one-way carriageways. Cork
and Cochem showed them too. Logs and shots in `local/spikes/bl7/`, `local/spikes/cork/`
and `local/shots/cochem-markings1/`, `local/shots/cork-showcase1/` (local only: they
show stock textures).

## What changed (`generate/roadlook.py`, `generate/locales.py`)

- A second style, `white`: every line white, a single dashed centre line, white edge
  and lane lines; the same classes marked as in the US style (motorway and main roads).
- A locale line names its style, `markings=us|white` (`data/locales/locales.txt`); `us`
  when not given, so every map outside the European and British Isles locales keeps
  the markings it had. `central-europe` and `british-isles` say `white`.
- On a left-hand map the lines are mirrored across the road: the forward lanes are left
  of the centre line, and the median edge of a one-way carriageway is its right edge.
  The road texture of each lane look is composed once per map, so this needs no new
  look names.
- GENERATOR_VERSION 23.

## Checked

- Lock Haven (US, right-hand), built again with the change: every output file byte for
  byte the same as the 0.7.10 build except `findings.json`, which records the generator
  version (22 -> 23).
- Cochem (central-europe), in game (camera shots, `local/shots/cochem-markings1/`):
  Moselstrasse and the Moselpromenade show a white dashed centre line and white edge
  lines, no yellow; the three-lane stretch of Moselstrasse (two lanes one way, one the
  other) shows the dashed centre and the dashed lane line where they belong; traffic
  on the right.
- Cork before the change (`local/shots/cork-showcase1/`, left-hand build with the US
  preset): the yellow double centre lines, and on one-way streets (North Main Street,
  Barrack Street) the yellow edge on the side that is the median in right-hand traffic,
  which is the wrong side for the left.

## Not done yet (said plainly)

- Cork with the change is not built yet: the mirrored lines on a left-hand map are
  checked by tests only (`test_left_hand_lines_are_mirrored`), not seen in game.
- Irish national roads have yellow edge lines; the British Isles style is plain white
  for now. Other locales (Nordic, Asian, African) keep `us` until their tasks.
- Junction fills still get no markings (no stop lines, no arrows), as before.
