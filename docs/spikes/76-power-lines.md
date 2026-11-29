# Spike 76: power lines

Running note (where this job is; updated as it goes):
- 2026-11-29: survey of the stock pieces done (below). Private library under
  `local/spikes/m76/lib` (cache and catalog are junctions to the dev library: never
  delete them recursively).
- 2026-11-29, later: code done and unit-tested (street wires, mapped lines with stock
  pylons, substations, the build switch). Lock Haven built in the private library as
  map `lock-haven-m76` (a copy of the owner's recipe) and seen in game (below). The
  game copy is back as it was: the owner's `lock-haven-pa` active, the test map and the
  plugin's picture folder removed. Switch on by default. Substations built but not
  looked at in game.

## What the owner asked for

"What about power lines? This is still missing"; "I noticed our map does map large
transmission towers as well, which the stock game has"; "Along with substations etc."

In order: (1) wires between the utility poles the kit already places along streets,
(2) the mapped high-voltage lines with the stock game's transmission towers and
conductors, (3) mapped substations, (4) inside the budgets, (5) a build switch.

## The stock pieces (read from the user's install, not tested in game)

All from the catalogue of the user's own `gta3.img` and the model files read with
`rwfury`; nothing is copied into the repo (rule 1).

- **Street pole** `telgrphpole02` (1308, `generic/dynamic.ide`, kept by the slim base,
  1362 stock placements, static: no object.dat row). It has two crossarms at right
  angles. The upper arm runs along the model's y at z 11.80 to 11.93 (x -0.21 to
  -0.14) and carries four insulators at y -0.75, -0.27, 0.33 and 0.83, tops at z 12.15:
  that is the arm for wires running along the model's x, which is how the kit already
  stands the pole along a street (`facing=along_x`). The lower arm runs along x at z
  11.37 to 11.50 with four insulators along x.
- **Street wires** in the stock map are whole-block models (`vgntelwires04`,
  `vegastwires01`, `lawnwires01`, `cables_sfw` and others): each wire set is an
  **upright** ribbon, about 1.27 m tall, u running down across it (0 at the top), v along
  the span, both faces drawn. Texture `telewires_law` (32 x 32, 1-bit alpha) holds three
  wires as stripes at u 0.14, 0.52 and 0.77. **Their collision entries are bounds only
  (no boxes, no faces): stock wires do not collide.** So ours are drawn only.
- **Transmission tower** `pylon_big1_` (3244, `country/counxref.ide`, 89 stock
  placements in Red County, draw distance 299, stock stand-in `pylon_lodbig1_` drawn to
  600 m). 10.4 x 8.9 m footprint, 40.5 m tall. Solid: 4 girder boxes and 52 mesh faces
  in its collision. Its two arms run along the model's x (at z 30.9 to 32.0 and 36.0
  to 37.1), each with four insulators hanging at x -5.0, -2.58, 2.6 and 5.02, bottoms
  at z 29.6 and 34.7: the conductors run along the model's y. Its IDE file is one the
  slim base drops, and no stock wire model belongs to it: the stock towers stand in Red
  County without conductors.
- **Substation pieces** `substa_transf1_`, `substa_transf2_`, `substa_grid_` (3272 to
  3274, also `counxref.ide`, dropped by the slim base): a transformer, a smaller one and
  a gantry, solid. `elecstionv_LAS` (3638) is a whole stock substation yard (15 x 22 m)
  from Los Angeles.
- Fence for a compound: the kit's chain-link pieces already serve.

## What was built (general rules, data-driven)

Code: `engine/src/saearth/generate/power.py` (supports and wires),
`generate/kit.py` (rule `power`), `build/glue/kitglue.py` (the copy of the pylon, the
wire glue, the placement file), `data/kit/stock-kit.txt` (`kit model pylon`, `kit
power`, `kit wires`, `kit budget pylons`), `data/textures/stock-looks.txt`
(`power_wire`). Tests: `engine/tests/test_power_lines.py`.

1. **Supports of the mapped lines** (kit rule `power`, tier 0, before every other kit
   object). Each mapped `power=line` and `power=minor_line` way is followed through the
   core. Its mapped `power=tower` nodes become the stock pylon (`kit/power/<node>`), its
   mapped `power=pole` nodes stay the kit's mapped poles, a `power=portal` ends the line
   with no model. Where two mapped supports (or a support and the core edge) are more
   than 450 m apart (70 m on a minor line), supports are filled: one at every bend of
   more than 15 degrees, then evenly every 300 m (45 m): a pylon on a line, a pole on a
   minor line, or the line's own most common mapped kind. A pylon that would stand on a
   carriageway, a walk, a stair, in a building, in water or in a junction's sight disc
   moves along its line in 2 m steps up to 30 m each way; failing that it is left out
   and counted under `not placed` in the kit note. Pylons stand on their lowest leg
   (the others go into a slope), have a cap of their own (400) and never count against
   the per-tile and per-km2 kit caps. The pylon is copied from the user's own
   `gta3.img` into the build folder as the field fence is (`fieldfence.ide` and `.col`,
   stock id, stock flags, stock 299 m draw distance); no stand-in yet, so it pops in at
   299 m.
2. **Wires**, one rule with a fallback. Mapped lines: consecutive placed supports of the
   way, up to 450 m apart. Street poles (every pole not on a mapped line): each pole
   links to the nearest placed pole ahead and behind along its wire axis (within 30
   degrees of both poles' axes and 75 m), when that pole picks it back. A span is strung
   only when every point of it is at least 5.5 m above the ground and above any bridge
   deck it crosses (a box truck is about 4 m), it crosses no building footprint, and it
   does not run lower than 15 m through a mapped wood or past two or more trees within
   2.5 m of it. Sag: 1.5 % of the span on streets, 3 % on lines.
3. **The look follows stock.** A street span is one upright ribbon 1.27 m tall carrying
   the whole `telewires_law` texture (three wires stacked, as the stock street wires),
   its top at the pole's upper insulators. A line span is eight ribbons, one per pylon
   insulator, each carrying one of the texture's wires (u 0.0625 to 0.25: a 0.24 m
   ribbon with a 0.08 m wire). Both faces drawn, no collision. A street span is cut
   into 3 straight pieces, a line span into 8.
4. **Where the triangles go.** Street spans join the tile's streetscape model (drawn
   to the street distance, 120 m), line spans the tile's structures in the tile's own
   model (299 m, so the conductors stay with their 40 m towers). No new object per
   span; a tile that had no streetscape model gets one.
5. **The pool guard.** Pylons and every support that carries a wire are written to
   `power00.ipl` ..., which the pool guard never thins (a thinned pole would leave its
   wires hanging in the air). The other poles stay in `kit*.ipl` and are thinned last
   within the kit, as before.
6. **The switch.** `power_lines` (on by default): build option, recipe setting,
   `set_build_switches` and the app's "Power lines" toggle. Off: no pylons, no wires,
   the kit as before. Wires also need textures (as the generated fences).
7. **Hand edits** (rule 7): a deletion with layer `kit` of `kit/power/<id>` removes a
   pylon, of `kit/wires/<support a>~<support b>` a span.

This changes the build output of every existing map (new pylons, wires, a new
placement file, some poles moved from `kit*.ipl` to `power*.ipl`). The generator
version was not raised here (the release work owns the version numbers).

## Not done

- Substations (item 3): built (3 pieces in Lock Haven's mapped compounds, chain-link
  along the outlines) but no picture of one was taken; the rule is the simple one asked
  for and may look sparse in a large yard.
- No stand-in for the pylon (the stock `pylon_lodbig1_` would need a copy and a LOD
  link).

## Counts (Lock Haven)

Before (the owner's build of `lock-haven-pa`): kit 2395 objects, 1500 poles (the pole
cap; 72 more thinned), mapped data: 31 `power=line` ways, 174 `power=tower`, 16
`power=portal`, 1 `power=pole`, 5 `power=substation`. Pools: buildings 9928 (budget
12400), dummies 3249 (budget 4850).

After (`lock-haven-m76`, same recipe, this code; the build log's notes):

- Pylons: 170 placed for 174 mapped towers plus the filled spans (4 left out on a
  building, 3 on a walk, 1 in water, 1 on another object, after trying 30 m each way).
- Wires: 167 line spans and 741 street spans; 1209 supports carry a wire. Not strung:
  249 through a tree mass, 63 crossing a building, 1 too low over the ground.
- Render triangles: 24,864 on the lines, 8,892 on the streets (33,756 in all, no
  collision), in 73 tiles' own models and 190 streetscape models.
- Objects: buildings pool 9928 -> 10104 (+176: 170 pylons, 3 substation pieces, the
  rest most likely the new streetscape tile models; not traced), dummies 3249 -> 3269 (+20:
  8 are the substations' chain-link pieces, 79 -> 87; the rest not traced).
  Placement lines 12866 -> 13064. Nothing thinned. Budget 12400 / 4850.
- Model ids: +3 copied stock models (`pylon_big1_`, `substa_transf1_`, `substa_grid_`)
  in `fieldfence.ide`, and 9 more tile models in `terrain.ide` (2498 -> 2507).
- Placement files: `power00.ipl`, `power01.ipl` (1213 lines: pylons, substation pieces,
  wired poles), never thinned by the pool guard.

Dense city estimate (read from the existing `pittsburgh-pa` build log only; nothing
built or run there): 1500 kit poles (at the cap), 80 mapped poles, 25 towers, 34 lines,
9 minor lines, 10 substations; pools 11397 / 12400 and 4170 / 4850. By Lock Haven's
rates that is about 750 street spans (about 9,000 triangles), a few dozen line spans
(5,000 to 7,000 triangles), about 25 pylons and up to 60 substation pieces: under 100
more static placements, about 11,500 of 12,400. The wired poles there could no longer
be thinned by the pool guard; it thinned nothing there before.

## In game

Run 2026-11-29 through `run_unattended.py` (muted), shot list made from the build's
`power*.ipl` (camera points beside wired poles and beside pylons) plus the places
`kit_wires` and `kit_pylons`; pictures in `local/shots/m76-power/`. No crash; the log
is clean.

- Street wires (`wires_street1_l.png`, `wires_street2_r.png`, `place_kit_wires.png`):
  three wires from the top of each pole, sagging slightly, along the residential
  streets, visible far down the street; one span crosses the street at the far
  junction. In `wires_street2_r.png` a wire passes through the crown of a single street
  tree (one tree is not a mass under the rule).
- High-voltage line (`line_side1.png`, `line_near1.png`, `line_side0.png`): the stock
  pylons in a row up the hill, eight conductors from the insulators to the next tower,
  sagging, read as the real thing from below and from the side. Two mapped lines run
  side by side there (the data has two).
- Not looked at: substations, night, a pylon popping in at 299 m (expected from the
  missing stand-in), collision of the pylon (stock collision, expected solid).
