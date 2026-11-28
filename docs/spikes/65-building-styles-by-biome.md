# Spike 65: building styles follow the biome, the desert-town preset, and the spike 64 fixes

Date: 2026-11-28. **Offline only.** No game was launched; nothing in `local/work-copy`
was touched; the owner's library (`local/library`) was only read. Builds were made in
private libraries under `local/spikes/b65/` and `local/spikes/b63/library`. Renders and
logs are in `local/spikes/b65/`. Nothing here has been seen in game.

Words used:
- **measured**: counted from build files, logs or offline scripts;
- **rendered**: offline pictures of the map's own models;
- **inferred**: my reading, not checked in game.

The renders come from a software rasteriser (`local/spikes/b65/render_street.py`):
texture times prelit vertex colour, the game's day draw without fog, lights or shadows.
Stock props (lamps, signs, stock trees) are not drawn.

## 1. The preset follows the biome

- **Option.** `BuildOptions.building_preset` is now **unset by default** (`""`). The order
  that decides the preset (`farmglue.preset_for`):
  1. the recipe's `"building_preset"` setting or the build option, when set;
  2. else the biome's preset (`biome <name> ... preset=` in `data/biomes/biomes.txt`),
     when that file exists;
  3. else `ne-us-small-town`.
- **Resolution in the build.** It happens once, right after the biome is chosen. The
  pipeline then carries the resolved name, so every stage reads the same preset.
- **Log.** `building preset: sw-us-desert-town (the arid biome's preset)`.
- **Manifest.** A `building_preset` entry `{"name", "chosen_by"}`. The manifest's
  `options` keep the unset value, so "the build switches have changed" still compares
  like with like.
- **Polish.** The building looks of the polish tools (`api/polish.py`) read the recipe's
  choice, else the preset of the last build.
- **Spike script.** `tools/spikes/realterrain.py --building-preset` now defaults to
  unset as well.
- **Temperate maps are byte-identical** (measured with `tools/spikes/outhash.py`):
  - Rural Test was built twice from the same private library copy: once from a git
    worktree of HEAD (`e671484`), once from the working tree with this change.
  - All 3,223 files under `out` (448 MB) compare **SAME**. The manifest differs only by
    its new `building_preset` entry; the build log gains one line.
  - This run proves the mechanism and the storey cap of section 2, which does nothing
    without a cap.
  - Later in this spike, the field fence change (section 5) and the desert tags in
    `data/tags/seed.tags` came in. The fence change alters fenced maps on purpose. The
    tags add an `arid` set that temperate maps do not select; temperate prop choices are
    unchanged (measured with `choose_models` against a rebuilt catalogue).

## 2. `sw-us-desert-town`

`data/presets/sw-us-desert-town.txt` is a table of names in the format of
`ne-us-small-town.txt`. The arid biome names it.
- **Names.** Every look is a name in `data/textures/stock-looks.txt`, and every texture
  was found in the user's `gta3.img` by the loader the build uses (34 looks, 0 missing).
  Every stand-in model is in the user's catalogue.
- **Kept from the north-eastern preset, unchanged:** the bridge, streetscape, business,
  name-sign and road-sign sections, so road signs stay US.
- **Forest.** The forest section is the north-eastern one with a broadleaved default:
  the bosque.

New looks (`stock-looks.txt`):
- **Glass rectangles** were measured on contact sheets with a 10 % grid
  (`local/spikes/b65/sheet_win.png`, `sheet_wall.png`). The lit-pane rule reads them.

| Look | Stock texture | Use |
|---|---|---|
| `wall_adobe`, `wall_adobe_rough` | `des_adobewall2`, `des_adobewall3` (Bone County) | adobe plaster; the preset's tints give the earth tones |
| `wall_stucco_tan` | `tanstucco1_LA` | smooth stucco |
| `wall_ranch_stone` | `des_ranchwall1` | stone ranch houses |
| `wall_slats`, `wall_greyslats` | `des_woodslats1`, `des_greyslats` | old-west board fronts, board houses |
| `sheet_stucco` | `spanishwin1_LAe` | a stucco storey with two shuttered windows (`glass=` both) |
| `win_adobe`, `win_adobe_grid` | `des_adobewin3`, `des_adobewin1` | deep-set casement and grid windows (`glass=`) |
| `door_adobe`, `door_plank` | `des_adobedoor1`, `des_adobedoor3` | plain doors |
| `roof_clay`, `roof_tin`, `roof_corr` | `sl_clayroof01`, `des_oldtinroof`, `corr_roof1` | clay tile, rusty tin, corrugated |
| `roof_flat_adobe` | `sw_flatroof01` tinted earth | flat roofs behind parapets |

The rules:
- **Houses.** One storey (`storeys=1`, a new class key). Mostly flat roofs behind a
  0.5 m parapet. Houses under 110 m2 or with a short side up to 7.5 m get a 12-degree
  tin, corrugated or clay-tile roof. Facades: adobe 6, stucco 3, rough adobe 2, stone
  ranch 1, board 1.
- **Main street.** At most two storeys. Old-west board fronts, adobe, stucco and a
  little brown brick, with a 1.6 m parapet (the false front) and porches on a third.
- **Others.** Flat stucco schools, civic adobe, corrugated industry, board and tin
  barns, mission-style churches (rough adobe, clay or tin roof, belfry).
- **Stand-ins** (stock Bone County models where a footprint fits): the adobe church
  `des_adobech`, small adobe houses `des_adobe03` and `adobe_hoose2`, desert barns, desert
  fuel canopies.
- **Kit.**
  - Low adobe yard walls round a third of the houses (`kit lots share=0.35 look=wall
    height=1.1`, `kit fences wall=wall_adobe`). Never hedges, which the kit does not plant
    by rule; the biome gives dirt yards, not lawns.
  - Longer pole spans, fewer bags, 2 bales at barns.
- **Not added.** Water tanks (`cxrf_watertwr`), propane tanks and swamp coolers. The
  catalogue has `DYN_AIRCON`, `nt_aircon1_01` (wall units) and `cxrf_watertwr`, but no
  kit rule places roof or yard objects of these kinds. A new rule would be needed; not
  done.
- **Not added either:** trailers as stand-ins for mobile homes. `trailer_large1_01` and
  others exist, but a footprint fit alone would turn ordinary small houses into
  trailers. OSM's `building=static_caravan` is mapped to the house class and does not
  reach the stand-in rule's tag test. A small tag hook is the next step.

**Storey cap** (`storeys=` in a preset class; `decide_heights(max_storeys=...)`):
- It caps the class rule's storeys, and a machine-learning height estimate is capped to
  the same.
- Mapped `height` and `building:levels` always win.
- A first Socorro build without the estimate cap showed two-storey "houses" from the
  Overture estimates (rendered). The cap now holds for them too.

## 3. Socorro with the desert preset (measured and rendered)

Build: `local/spikes/b63/library/maps/socorro-new-mexico/build` (log
`local/spikes/b65/soc_final.build-log.jsonl`). The "before" is spike 63's build (log
`local/spikes/b65/soc_old/build-log.jsonl`).

| | Spike 63 (NE preset) | Desert preset |
|---|---|---|
| building preset (log) | ne-us-small-town (fixed) | sw-us-desert-town (the arid biome's) |
| building model triangles / collision triangles | 292,671 / 136,524 | 280,036 / 103,519 |
| building looks / textures | 113 / 93 | 83 / 69 |
| ground TXD | 9.54 MB | 9.27 MB |
| stock stand-ins | 31 (PA barns, a clapboard church, a SF chapel) | 125: 98 `adobe_hoose2`, 4 `des_adobe03`, 9 `sjmoldbarn03`, 7 `cw_barnie`, 5 desert fuel canopies, 1 `CE_logbarn02`, 1 `cluckinbell1_cn2` |
| height sources | rule 99 % | rule 99 %, estimates 0 % (capped) |
| Buildings pool / Dummys | 9,065 / 2,609 | 8,843 / 2,616 (budget 12,400 / 4,850) |
| kit objects | 1,956 | 1,706 (no wood lot fences; adobe yard walls are drawn geometry) |
| street and park trees | elms, `sm_bevhiltree` | `sm_veg_tree4` 2,114 (mostly the bosque fill), `sm_bushytree` 1,465, `sjmpalm` 1,247, `sjmpalmbig` 85 |
| park bushes and cacti | `new_bushsm`, `sm_bush_small_1` | `sm_des_cact_bsh` 23, `sjmcacti1` 21, `sm_des_bush1` 20, `sm_des_agave2` 15 |

Renders: before (spike 63's map) and after, the same cameras:

| View | Before | After |
|---|---|---|
| downtown from 45 m (-1480, -160) towards (-1360, -40) | `soc_old_street.png` | `soc_final_street.png` |
| houses from 18 m (-2080, 600) towards (-1990, 690) | `soc_old_houses.png` | `soc_final_houses.png` |
| top-down, oblique | `local/spikes/b63/soc_v1_top.png`, `soc_v1_oblique.png` | `soc_final_top.png`, `soc_final_oblique.png` |

What the renders show:
- **Before.** A Pennsylvania town in the desert: clapboard in pale blue, green and
  yellow, steep grey shingle roofs, red brick blocks.
- **After.**
  - Low flat-roofed adobe and stucco houses in sand, tan, terracotta and white, with
    parapets and small deep-set windows, standing in dirt yards.
  - Downtown: tan stucco and adobe blocks with a few brown brick and board fronts.
- **Verdict (inferred).** It reads as a New Mexico town from the street and from the
  air. Weak points:
  - some larger houses still show two rows of windows (`residential` and `apartments`
    may have two storeys);
  - the brown brick on main street is the north-eastern sheet;
  - 98 identical `adobe_hoose2` stand-ins may read as repeated in game.

## 4. The next presets, not built

The country of the map centre is not known to the build today; the road-sign style
needs the same key. Proposal:
- **The key.** An ISO country code from the map centre, cached with the recipe like the
  place search's geocode. Offline fallback: a bundled admin-0 boundary table.
- **Selection.**
  - A `region <code> preset=<name>` line in `data/biomes/biomes.txt` (or a sibling
    table) picks the preset by country.
  - The biome's preset stays the fallback, and the climate can refine it (a `region`
    line with `climates=`).
  - Road signs would read the same country key for their style.

| Preset | Selected by | Stock assets it could draw on | What the stock game lacks |
|---|---|---|---|
| `med-stucco-town` (Mediterranean: Spain, Italy, Greece, southern France, coastal California) | climate Cs, plus country | stucco walls `ws_stucco_white_2`, `ws_stucco_yello_1`, `ws_stucco_red_1`, `tanstucco1_LA`, `sun_plasterwall`; clay tile roofs `sl_clayroof01`, `rooftiles1`; Spanish shuttered windows `spanishwin1_LAe`; the San Fierro and Los Santos hillside villas (`plaster256i`, `plasterLAh`) | shuttered European windows with wooden blinds beyond the one sheet; balconies with iron railings as pieces; terracotta pantiles in other colours; stone old-town paving |
| `nordic-timber-town` (Kiruna: Sweden, Norway, Finland) | climate Dfc, Dfb, ET plus a Nordic country | painted board walls `des_greyboards`, `ws_vic_wood1`, `tanboard1` (already looks), `sw_barnwood1`, `des_woodslats1`; tints in falu red, ochre and white; metal roofs `ws_corrugated2`, `sw_corrugtile`, `corr_roof1` | white-framed Nordic windows; standing-seam roofs (the corrugated pictures only stand in); snow (no snow surfaces or textures at all); large timber apartment blocks |
| `central-eu-old-town` (Cochem: Germany, Austria, Czechia, Switzerland) | climate Cfb, Dfb plus a central European country | rendered walls `ws_plasterwall1/2`, `ws_whiteplaster_top/btm`, `yelloplaster1`; steep tile roofs `rooftiles1`, `rooftiles2` (grey slate tone), `hc_roofslates` (already `roof_slate`); stone `sw_wallbrick_06`; shopfronts `shop_cream` | half-timbering (no timber-framed wall pictures); slate-hung gables; tall dormered roofs (the mesh has no dormers); church onion domes; narrow old-town alleys (a road rule, not art) |

The stock game is a 1990s California, Nevada and Bone County set. Desert, stucco and
US timber towns are well covered. Northern and central European towns are not: walls
and roofs can be approximated, but half-timbering, dormers, snow and European window
joinery have no stock pictures at all. Those would need user-provided art (decision
0010's local assets), not presets.

## 5. Field fences after spike 64

Spike 64 found four things (seen in game):
- a car at about 8 m/s stops dead on a piece;
- broken pieces do not come back;
- the pieces read as a dark board fence;
- one piece stands across the line at a run end.
Pasture also read as smooth grass.

### Which piece, and how it behaves

- **Rendered** (`local/spikes/b65/fences.png`, the user's own models).
  - `DYN_F_R_WOOD_1b` and `_1`, used in spike 63, are **close vertical board fences**,
    not rails.
  - The one post-and-rail piece in the stock set is **`cxreffencesld`**: two rails on
    posts, 11.6 m, the Red County ranch fence with 636 stock placements.
  - The other candidates are board, picket, slatted or mesh fences
    (`DYN_F_R_WOOD_3/4`, `DYN_F_WOOD_2/3`, `cxreffence`, `cxreffencemsh`).
- **The stock rows** (read from the user's `object.dat`):
  - `DYN_F_R_WOOD_*`: mass 50,000, uproot 9,999 (never). Collision damage 1.0,
    breakable (200), special response 4 (fence part). A car is stopped by an immovable
    50-tonne object until the hit's damage passes 150. That is the in-game result: 8 m/s
    stops, 25 m/s breaks.
  - `cxreffencesld` (the countryside fence): mass 150, uproot 1,000, damage 0.7,
    breakable (200), response 0. So stock Red County fences are light: a car frees them
    at a modest speed (uproot is a hit of mass times closing speed over 1,000), and then
    they break.
- **Why broken pieces stay gone** (read in gta-reversed `CObject::ObjectDamage`,
  `CDummyObject`, `CPopulation`):
  - A breakable hit passes the object to the break manager.
  - It makes the object invisible and without collision, marks it `bIsBroken`, deletes
    its RenderWare object and turns it static.
  - The object stays in the pool in that state. Its dummy stays hidden until
    `CPopulation::ManageObject` (not reversed, 0x615DC0) turns the object back into its
    dummy.
  - The sign posts have no breakable effect (0, knock-over: response 1). They are only
    pushed over and moved, and they come back when the area is streamed again, as spike
    64 saw.
  - Inferred: the game does not turn a broken breakable object back into a fresh dummy
    on the time scale spike 64 waited (45 s at 2.1 km). The likely trigger is the object
    leaving the population's object range, and that may need the area to be streamed out
    entirely.

### What changed

- **Piece.** Field fences use **`cxreffencesld`**.
  - Its IDE (`country/counxref`) is dropped by the slim base, so the build copies it, as
    it does stand-ins:
    - the DFF loose into `models/`;
    - its collision into `fieldfence.col`;
    - the definition at its stock id 3276 in `fieldfence.ide`.
  - That IDE is read before the first IPL line of `gta.dat`, so its object.dat row
    applies (as the sign posts' IDE).
  - Id 3276 is reserved: the tiles' id pool skips the ids of the map's other IDE files,
    and the road signs' pool already does.
  - Code: `kitglue.write_copies`, `KitModelInfo.copy`, `kitglue.COPY_ROLES`.
- **Row.** The map's object.dat replaces the stock row of the copied model in place
  (`objectdat.extend(..., replace=...)`):

      cxreffencesld, 150.00 300.00 0.99 0.05 50.00 200.00 1.00 0 4 1 0 0 0.0 0.0 0.0 none

  - The stock fence's mass (150).
  - Uproot 200 instead of 1,000. A car at 30 to 40 km/h (8 to 11 m/s) hits far harder
    than that, so the piece is knocked loose (inferred from the rule above).
  - No breakable effect (0): it is knocked over and should come back like the sign
    posts.
  - Response 4 (fence part), as the stock fence pieces.

  The stock Red County behaviour, "as stock", would be the breakable row: it gives way at
  modest speed too, but stays gone. The knock-over row is the choice because the owner
  wants fences that come back.
- **Run ends.** A piece is laid only where the run stays within 0.6 m of its chord
  (`FIELD_PIECE_BOW_M`) and the chord is at least 97 % of the piece length. A piece can
  no longer cut across a field corner at the end of a run.
- **Pasture.** `field_pasture` is now `sw_grass01` (Red County's rough grass with tufts
  and bare patches, `ce_ground07`) at 6.25 m. It was `grassdeep256` at 8.33 m (contact
  sheet `sheet_pasture.png`).

### Rural Test with it (measured, `local/spikes/b65/nf_final.build-log.jsonl`)

- **Pieces:**
  - 949 pieces, 11.0 km, all kept (cap 1,500);
  - 510 candidate pieces were left out on ground steps over 0.6 m (11.6 m pieces on
    slopes; the spike 63 4.67 m pieces lost 259);
  - nothing was thinned by the pool guard.
- **Pools and signs:**
  - Dummys 3,483 of the 4,850 budget (pool 5,000);
  - all 670 sign posts knock over;
  - object-info slots 159 of 160 (the replaced row takes no new slot).
- **Objects pool.** The worst 80 m disc holds 45 movable placements, all fence pieces,
  at (-120, -120).
- **Render.** `nf_fence_gate.png`: open post-and-rail runs along the fields with a gap
  where the service way at (-139, -148) comes in. Some pieces render black: the model's
  own prelit colours at the render's light. In game the time of day lights them.

## 6. Socorro after spike 64

- **Street trees.** The prop stage now takes its region from the biome
  (`props.REGIONS`, `ARID`).
  - The arid tags in `data/tags/seed.tags` give streets `sjmpalm` (a small palm),
    `sm_bushytree` (a small bushy tree, the desert-willow stand-in) and `sm_veg_tree4`.
  - Parks get `sjmpalmbig`, and bushes and cacti from the desert set.
  - Temperate choices are unchanged (measured).
- **Scrub hills, no bushes or junipers.** In game P_SAND's cacti showed and
  P_BUSHYDRY's procedural junipers did not (spike 64). So:
  - mapped scrub is now P_SAND_ARID (Joshua trees and the same desert bushes as P_SAND);
  - land-cover shrubland is P_SAND_ARID 2 and P_SAND 1;
  - P_BUSHYDRY is no longer used.
  - Why the junipers did not appear is not known (inferred: the `Cedar*_PO` procedural
    models). That is an in-game check.
- **Joshua trees at the doc point.** That tile held only 56 P_SAND_ARID faces. With the
  scrub hills on P_SAND_ARID now, Joshua trees should show widely there.
- **Downtown brick:** section 2.

## 7. In-game checks wanted

| # | Map, where (x, y) | Look for |
|---|---|---|
| 1 | Rural Test (-139, -148) | Post-and-rail fence and the gate gap; a car at 30-40 km/h knocks pieces over and carries on; leave about 300 m and come back: pieces back in place |
| 2 | Rural Test (-120, -120) | The densest fence spot (45 pieces in 80 m): frame rate while smashing |
| 3 | Rural Test (2710, -2865) | Pasture now `sw_grass01`: rough enough? |
| 4 | Socorro (-1990, 690) | Adobe and stucco houses, flat roofs, dirt yards, low adobe walls |
| 5 | Socorro (-1360, -40) | Downtown fronts, false fronts with porches, lit panes at night (the measured glass) |
| 6 | Socorro, any street | Palms and small desert trees instead of elms |
| 7 | Socorro (2273, 266) | Scrub hills on P_SAND_ARID: Joshua trees and desert bushes |
| 8 | Socorro, an `adobe_hoose2` stand-in (98 of them) | Seated on the ground; repetition |
| 9 | Socorro | Frame rate against spike 64's 510 fps |

## 8. Files

- **Data:**
  - `data/presets/sw-us-desert-town.txt` (new);
  - `data/biomes/biomes.txt`: arid names the preset; scrub surfaces;
  - `data/textures/stock-looks.txt`: 15 desert-town looks, `field_pasture`;
  - `data/kit/stock-kit.txt`: the fence piece;
  - `data/tags/seed.tags`: the arid props.
- **Engine:**
  - `build/options.py`, `build/pipeline.py`, `build/runner.py`, `build/manifest.py`;
  - `build/glue/farmglue.py` (`preset_for`), `build/glue/facades.py`,
    `build/glue/kitglue.py` (copies, rows), `build/terrain.py` (prop region);
  - `generate/building_preset.py`, `generate/building_style.py` (`storeys`);
  - `generate/buildings.py` (storey cap);
  - `generate/kit.py` (copy flag, straight pieces);
  - `generate/props.py` (`ARID`, `REGIONS`);
  - `writers/objectdat.py` (`replace`);
  - `api/polish.py`;
  - `tools/spikes/realterrain.py`.
- **Tests:**
  - `tests/test_preset_choice.py` (new);
  - `tests/test_writers_objectdat.py` (replace);
  - `tests/test_farmland.py` (pieces).

`python tools/dev.py check` passes: 1,921 passed, 14 skipped; ruff, format and mypy
clean.
