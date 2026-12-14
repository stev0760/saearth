# Spike 111: every test map built at generator 38, and its water looked at in game

Date: 2026-12-14. Engine: `main` at b22859f (generator 38: creeks as ground beds and
smooth-shored channels, spike 110), run from a frozen copy; one map from 550536e (below).
Asked for by the owner after the creek pictures: "merge and bump, and then re run
generation on all test maps".

## What was run

- **Builds**, full, from a frozen copy, two side by side: the eleven maps of the dev
  library and the largest test map in its private library.
- **In game**, muted and unattended, in the throwaway copy `local/spikes/night/work-copy`
  only: each map installed and photographed from the cameras of spike 107 plus creek and
  channel spots chosen by rule (pictures `local/shots/g38-<map>/`, with side-by-side
  sheets against spike 107 in `_sheets/`; notes per map in `local/rust/night/survey38/`).
- **On foot and by car** at Bellefonte and York: the player placed by the plugin's `hold`
  and moved by `walk`; a car made by `vehicle 400` and moved by `drive`, which forces its
  speed and heading every frame.
- **Frame rate** at Bellefonte: the plugin's `bench` with the settings of
  `tools/spikes/benchmark.py` on two routes along the channel water, three runs each on
  generator 38 and on the stored generator 37 build, alternating.

## Builds

All twelve built. Seconds, two or three builds sharing the machine: Graaff-Reinet 126,
Nafplio 175, New Freedom 196, Cochem 199, Kiruna 207, Lock Haven 212, Bellefonte 218,
Astoria 233, Red Lion 277, York 397, Pittsburgh 839, Cork 967 (785 at generator 37 when
run alone; not timed alone at 38).

Kiruna stopped at Buildings the first time: `IndexError` in
`business.generate_buildings`. A building made for a pick on an empty lot joins the
footprints later picks keep clear of, but its box was never added to the table of boxes
that round six of the speed work put in front of that test, so a pick within 120 m of an
earlier made building indexed past the table. No other test map has two such picks that
near, so the same-output gate could not reach it. Fixed in 550536e with a test that fails
on the old code; Kiruna then built from that commit.

## Seen in game

Every map loaded and ran to the end of its shot list with no fault of its own. One run
faulted in `modloader.asi` before a map loaded: two agents launched the game in the same
copy within seconds of each other. The copy has no lock; a look at the task list only
narrows that race.

Better than before:

- Bellefonte's main creek is one smooth winding stream; the zigzag and the loose blue
  patches on fields are gone. Channels at York, Kiruna, Cork and Graaff-Reinet have
  smooth shores.
- No dry bed, no water over a road, no water on low ground beside a stream, no hole and
  no flicker on any map. The five maps without narrow streams look as they did.
- The player stands on beds and banks and walks out of them, wades waist-deep in a
  channel (channels are 1 m deep by rule, so nobody swims in one), and a car crosses a
  channel and drives along a dry bed. Nothing fell through.

Wrong, worst first (each also seen by me in the picture named):

1. **Frame rate.** Along the channels at Bellefonte the average went from 492 to 296 fps
   on one route and from 303 to 204 on the other (about 40 % and 33 %), the 1 % low by
   about a quarter; the lowest 1 % low was 82 fps. Draw calls fell and the counted
   triangles are about equal, so the cause is not known; the finer channel ground and
   the wider water rectangles under the banks are the suspects.
2. **Dry creek beds are black smears from the air**, 20 to 40 m wide for a stream a few
   metres wide (`g38-lock-haven-pa/air_quad_SW.png`). The look is set on whole 12.5 m
   cells, blends one cell further, and its tint is very dark.
3. **A stepped edge of look beside the smooth shore**: the bank look meets the next
   cell's grass along cell edges (`g38-york/chan0_low.png`).
4. **Banks are lush green everywhere**, in the Karoo too
   (`g38-graaff-reinet-south-africa/chan0_60up.png`).
5. **A channel left out for the stock water limits is a rectangle of grey gravel** in
   whole cells with trees standing in it (`g38-cork-ireland/chan1_low.png`).
6. **A dry flat inside a channel** at York, 0.16 m over the reach level, 25 m across
   (`play-york/pt_water.png`).
7. **Deep trenches**: a stream between grass walls several metres high where a reach
   runs down a slope (`g38-york/chan1_bank.png`).
8. **Channels do not show beyond about 300 m**, and on the pause map a dry bed is a
   light blue line that reads as water.

## Not verified

- A car driven by a person, and whether an engine dies in channel water.
- Ped and traffic paths along beds.
- About a fifth of the rule-chosen spot cameras landed in tree crowns, slopes or walls
  and were not taken again.
- The machine's other load during the frame-rate runs was not recorded.

## What follows

Items 1 to 8 went to the creek work on its branch, with the three follow-ups the owner
asked for (far view, creek mouths and beds, bank look). That work changes output again
and merges only on the owner's word.
