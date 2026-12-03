# Spike 89: the Nordic and post-Soviet presets on Kiruna and Murmansk (task BL-8)

Job B of the biome and locale sessions of 2026-12-03 (`docs/PLAN.md`). Goal: Kiruna
(Sweden) and Murmansk (Russia) read as their own towns, each through a locale line in
`data/locales/locales.txt` and a building preset of its own. Test towns from
`docs/test-places.md`. Everything was built in a private library inside this job's
worktree (`local/lib-b/`); the owner's library and game copy were only read. No game was
started: what was seen in game is nothing yet; the shot lists at the end are for the
coordinator.

Words used: **measured** (from a build's own reports or from the cached map data),
**rendered** (offline pictures of a build's own models, `local/b/render_street.py`: the
texture times the prelit colour, no fog, no stock props), **inferred** (my reading).

## Sources for the road markings (read 2026-12-03)

- Most European countries draw every line white, but "this is not the case in Norway
  and Finland": Norway separates the two directions with yellow lines; Finland "uses
  yellow lines for no passing and white when passing is allowed" (English Wikipedia,
  "Road surface marking", section Europe).
- Sweden: centre lines are white ("Mittlinjer är vita i majoriteten av världens länder,
  bland annat i Sverige"); yellow marks bus stops and temporary markings (Swedish
  Wikipedia, "Vägmarkering"; the rules are the vägmärkesförordningen, 2007:90).
- Finland: lane lines, the line between the two directions included, are usually white
  dashed; a solid yellow line beside it forbids crossing (Finnish Wikipedia,
  "Tiemerkintä").
- Russia: permanent markings are white; permanent yellow only for stops of buses and
  taxis and no-stopping lines, temporary ones yellow (Russian Wikipedia, "Дорожная
  разметка", standard GOST R 51256-2018). English Wikipedia adds that yellow "may be
  used" instead of white between oncoming flows.
- Iceland: no primary source could be read (the regulation and the road administration's
  design rules answered 403 and 404); a driving-theory site describes white centre
  lines. Denmark and the Baltic states are covered only by the general European
  sentence above.

So both locales take `markings=white`. **For the owner:** inside `nordic`, Norway (yellow
centre lines) and Finland (yellow no-passing lines) differ; they are not split off.

## Looks: what the stock set has and what it lacks

Contact sheets and facade mock-ups from the user's own `gta3.img` (local only, they show
stock textures: `local/b/sheet_walls1.png`, `sheet_concrete1.png`, `sheet_pieces1.png`,
`tiles_roofs1.png`, `tiles_walls2.png`, `tiles_panel1.png`, `mock_panel1.png`,
`mock_panel2.png`). The mock-ups use the build's own bay composer
(`saearth.generate.facades.compose_bay`) and paint the bay as the game does (texture
times paint over the wall's mean).

Seen on the sheets (my reading of the pictures):

- **Painted wood.** `wall_siding_white` (`ws_vic_wood1`, pale horizontal boards) takes
  any paint: Falu red, ochre, white, green and blue-grey all read as painted boards.
  `wall_barn` (`darkplanks1`) is upright red-brown planks: untinted it is a Falu red
  board wall. The San Fierro Victorian set (`gz_vic*`) is plain pale siding too, but no
  better than what exists, so it is not added.
- **White window frames on a painted wall cannot be drawn.** A facade's paint is one
  vertex colour over the whole composed bay, window included (`facades.py`), so a red
  wall gets red window frames. Only an untinted wall keeps its windows' own white: the
  Falu red facade therefore uses the planks' own red, not a red paint.
- **Concrete panels.** No stock picture is a Soviet panel with its window. The closest:
  `sl_concretewall1` (`civic01_lan`), pale concrete in panels of slightly different
  shades with a joint band along the top and bottom of the picture. Composed one repeat
  per storey bay with a window it reads as a panel block (`mock_panel1.png`, row 2).
  `concpanel_la` (a white 3 x 3 grid) composes into nine small panels per bay;
  `concretewall22_256` (`wall_concrete`) has irregular horizontal lines; the San Fierro
  `boxybox_sf*` sheets carry stucco, lintels and blinds of a Californian block.
- **Windows.** `win_white` is 0.85 m wide, a house window; a block of flats has wide,
  square windows. `win_wide` draws the same picture at 1.4 x 1.5 m.
- **Roofs.** `roof_metal_grey` (`sw_corrugtile`, corrugated sheets) painted black-grey
  and red reads as the metal roofs of the north (it is corrugated, not standing seam).
  `roof_shingle_dark` (`shingles1`) reads as dark concrete tile. `roof_metal` is a teal
  ribbed metal. `roof_clay` is a Mediterranean barrel tile, so the Nordic preset uses it
  rarely.
- **Brick.** `wall_brick_white` (`sw_brick04`) is white brick: as it is, the silicate
  brick of Soviet blocks; painted pale yellow, the yellow brick of Swedish blocks.

New looks (`data/textures/stock-looks.txt`, block "northern towns"): `wall_panel`,
`win_wide`, `roof_metal_dark`, `roof_metal_red`. Seam test of `wall_panel`
(`local/b/tileable.py`, as spike 83): drift 1.8/5.4, seams 9.1/10.5 against 3.0 inside;
the seams are panel edges (a joint band at top and bottom, a change of shade at the
sides), and they fall on the storey and bay lines of a composed bay.

Gaps of the stock set (not proposed as new art): log walls, standing-seam roofs,
balconies and loggias, entrance canopies of stairwells, onion domes, the yellow ground of
Nordic warning signs.

## The map data of the two towns (measured from the cached OpenStreetMap buildings)

`local/b/osmtags.py` over each map's Overpass building answer (core box):

| | Kiruna | Murmansk |
|---|---|---|
| OSM buildings | 6,059 | 3,957 |
| with `building:levels` | 68 (1 %) | 1,572 (40 %) |
| `building=apartments` | 92 (levels on 23) | 253 (levels on 245: 9 floors 133, 5 floors 53, 10 floors 13) |
| `building=yes` with 9 / 5 floors | 0 / 0 | 250 / 357 |
| `building=garages` | 70 | 202 |
| `building=house`, `detached` | 171, 39 | 4, 0 |
| roof, material or colour tags | 30 gabled roofs | under 1 % |

So Kiruna's heights come from the class rules (as before, 99 %), and Murmansk's blocks
mostly carry their own floor counts. Murmansk's untyped footprints (`building=yes`) by
area and mapped floors:

| area m2 | none | 1-2 floors | 3+ floors |
|---|---|---|---|
| under 60 | 212 | 19 | 0 |
| 60-150 | 479 | 25 | 1 |
| 150-250 | 231 | 22 | 44 |
| 250-400 | 307 | 118 | 73 |
| 400-800 | 414 | 125 | 374 |
| 800-1500 | 239 | 22 | 275 |
| over 1500 | 199 | 8 | 73 |

With the area rows of the other presets (`400:house`), 118 untyped footprints of 150 to
400 m2 with three or more mapped floors would be drawn as tall wooden houses (point
blocks and small blocks). The post-Soviet preset therefore types footprints in
residential land use as house only up to 150 m2, and 150 to 400 m2 as `residential`
(brick and panel walls, floors from the map, else two or three by area).

## What the presets say

**`data/presets/nordic-town.txt`** (locale `nordic`: SE, NO, FI, DK, IS, EE, LV, LT):

- Walls: Falu red upright planks in their own colour with white six-pane windows; painted
  horizontal boards (ochre twice, pale yellow, white, cream, pale grey, pale green,
  blue-grey, a lighter red); pale plaster; yellow and pale brick; red brick sheets;
  concrete with wide windows; metal industry; red and grey farm buildings; churches of
  red wood, white plaster or grey stone.
- Roofs: black-grey and red sheet metal, dark concrete tile, some teal metal and red
  tile, at 30 degrees (25 on blocks of flats, schools and garages, 45 on churches), also
  on attached rows (`attached=yes`, as spike 84), on blocks of flats up to 16 m deep and
  1,600 m2, on garages and sheds; flat on retail, industry, hospitals and large or
  irregular footprints.
- Typing rows, outbuildings, neighbours and main streets as the European preset.
  Building names in the seven languages and English (kyrka, kirke, kirkko, skola, koulu,
  sjukhus, sairaala, rådhus, bibliotek ...; "barn" is left out: it means child in
  Swedish, Norwegian and Danish).
- Stand-ins: fuel canopies only (the stock churches and barns are North American or
  Mediterranean). Bridges, streets, woods, businesses, name signs and the kit as the
  European preset; road signs the neutral default.

**`data/presets/post-soviet-town.txt`** (locale `post-soviet`: RU, UA, BY, GE, AM, AZ,
KZ, KG, TJ, TM, UZ, in every biome):

- Walls: concrete panels (`wall_panel`) with wide white windows in grey, white and pastel
  paint; plain concrete; white silicate brick and red brick; plastered blocks of the
  1930s to 1950s in pale yellow, ochre, pink and cream with tall doors and shops; lower
  wooden houses in faded paint or grey boards; garage rows of concrete or brick with a
  door in every bay; concrete, metal and brick industry; white or brick churches.
- Roofs: flat on blocks of flats, schools, shops, civic buildings, industry and garages;
  pitched grey, teal and red metal on houses, small sheds and churches (35 degrees, a
  spire: no onion dome exists).
- Typing: houses only up to 150 m2 in residential land use, `residential` from 150 to
  400 m2, blocks of flats above (see the data table above); no area row and no
  outbuilding rule makes a garage; rows for the rest of the untyped footprints (added
  after the first Murmansk build, below).
- Names: Latin script only (English, Uzbek in Latin letters). The name matcher keeps only
  the letters a to z, so Cyrillic, Georgian and Armenian phrases cannot be written; an
  untyped footprint with a Cyrillic name is typed by land use, neighbours and the rest
  rows (below).

## Kiruna (measured from the build's own log; rendered)

Kiruna's cached data in the source library predated the country source, so the private
copy downloaded it again (`engine maps fetch kiruna --only country`; the recipe was then
pinned to its old data source, `map_data: overpass`). Then a full build
(`engine build kiruna --full`, library `local/lib-b`, 1,072 s). Its log:

- `biome: boreal (climate class Dfc); preset ne-us-small-town (only without a locale)`
- `country: SE, region SE-BD (Kiruna kommun) (Overture division areas)`
- `locale: nordic`
- `building preset: nordic-town (the nordic locale's preset)`
- `driving side: right (the default)`; `sea: not downloaded for this map` (inland; not
  fetched again)
- `road textures composed (white markings)` (was the US yellow centre lines)

Buildings, against the owner's last build of Kiruna (generator 21, north-eastern US
preset; read from its log; the generator moved from 21 to 25 between the two builds, so
not every difference is the preset's):

| | before (ne-us-small-town) | after (nordic-town) |
|---|---|---|
| buildings | 6,456 | 6,456 |
| flat tar / flat light roofs | 4,040 / 469 | 1,680 / 390 |
| pitched roofs | 1,947 (shingles, slate, metal) | 4,386: metal dark 1,684, dark concrete tile 1,130, metal red 826, teal metal 337, clay 259, metal grey 150 |
| walls | siding 3,110, tan siding 704, white siding 1,069, brick house 729, barnwood 245 ... | painted boards 2,752, Falu red planks 1,966, plaster 736, red farm 274, metal 292, concrete 145, yellow brick 63, red brick 35 ... |
| porches / chimneys | 431 / 482 | 0 / 974 |
| classes after typing | house 3,625, garage 1,737, apartments 162 ... | house 3,621, garage 1,737, apartments 167 ... (typing rows unchanged) |

Renders (local only, `local/b/renders/`): `kir_before_*.png` from the owner's build,
`kir_after_*.png` from this one, same cameras.

- `houses`, `houses_low` (the company-town houses south-west of the centre, about
  (-1650, -1000)): before, grey and tan siding and brick boxes, many with flat roofs;
  after, Falu red plank houses with white windows beside ochre, pale yellow, grey, green
  and blue-grey board houses, black-grey, red and teal metal roofs and dark tile, the
  houses in view all pitched, rows too. Reads as a Swedish company town (my reading).
- `flats` (about (-2750, 760)): the low blocks of flats now have low pitched roofs, the
  tall ones stay flat; plaster and yellow brick.
- `downtown` (the new centre): large flat-roofed blocks of plaster, brick and concrete;
  a round building (my reading: the new town hall) is a flat-roofed drum.
- `church` (Kiruna kyrka, mapped at (-742, -5)): drawn as a tall white-plastered box with
  a flat roof and a spire. Its outline is too irregular for a pitched roof (the fill
  rule), and the church class's 12 m walls draw three rows of windows; the real church
  is a steep-roofed timber church. A known limit of large churches (as spike 86).

## Murmansk, first build (measured from the build's own log and stored world; rendered)

Murmansk was in no library. It was created in the private library at the centre of
`docs/test-places.md` (68.965, 33.069) with the other test maps' sizes (core 6 km, ring
25 km, no settings; `local/b/murmansk-recipe.json`), and its data downloaded (`engine
maps fetch murmansk`; the data source was pinned to Overture). Overpass was busy at the
first try (building details, shops and services, railways answered with something that
was not JSON); a second fetch of those three sources completed. A new map then needs
the service and pickup scans (`engine services scan`, `engine pickups scan`) before
`engine check` says ready. Full build: 1,152 s. Its log:

- `biome: boreal (climate class Dfc)`: Murmansk takes the boreal biome, as expected
- `country: RU, region RU-MUR (Мурманск) (Overture division areas)`
- `locale: post-soviet`
- `building preset: post-soviet-town (the post-soviet locale's preset)`
- `sea: 4 ocean pieces, 96 rings`; `datum 0: the sea is in view` (the Kola Bay)
- `road textures composed (white markings)`
- buildings: 3,856 (321 dropped); heights from mapped levels 40 %, the class rule 56 %,
  a mapped height 4 %
- typing of untyped footprints: residential land use 1,467, industrial 251, commercial
  93, neighbours 100, outbuildings 52 (all sheds), and 981 by size alone; classes after
  typing: apartments 1,165, commercial 679, house 625, residential 390, industrial 362,
  garage 251, shed 129
- walls: panel 831, silicate brick 522, stalinka with shops 449, wood 369, plain concrete
  flats 356, stalinka 234, garage rows 238 and 107 (brick), wooden grey 200, red brick
  134; roofs: flat tar 2,041, flat light 1,089, grey metal 429, teal metal 154, dark 79,
  red 64; parapets 2,970
- name signs: 401 boards, 294 in Cyrillic and 105 in Latin (the bundled font draws them)
- zones: 8 districts (7 mapped, 1 invented), "whole map 'Unnamed'": "no town name in the
  data ... no town node: no Downtown"; 132 features dropped. Why (read in the code, not
  measured feature by feature): zone names must be Latin, and the zone code already
  falls back from `name` to `name:en`, `short_name` and `alt_name`
  (`generate/zones.py`, `_tag_names`, `sanitize_name`). But a map whose place names come
  from the Overture files gets each place point with `name` only: the conversion keeps
  Overture's `names.primary` and drops its other names, `name:en` among them
  (`fetch/overture_osm.py`, `add_divisions` and `_name`). Murmansk's primary names are
  Cyrillic, so every place without a Latin primary name is dropped, the city node
  included. Kiruna (Overpass data, Latin names) is not affected. Not this task's to
  fix (engine fetch code, every non-Latin map on Overture data); reported.

The stored world (`build/stages/world/state.pickle`, read by `local/b/buildstats.py`)
says what "by size" did: of the 981, 427 became commercial, 413 house, 70 industrial,
52 garage and 19 shed. 52 of the 251 garages were therefore not drawn by the map but by
the engine's fallback by size (`buildings.UNKNOWN_BY_AREA`: 30 to 60 m2 is a garage),
and 9 "houses" had three to nine mapped floors (a nine-floor wooden house at
(-198, -1062)). The preset's own rows could not reach them: the fallback is the
engine's.

**The change (opt-in, engine):** a preset may now give rows for the rest,
`landuse rest <max_area>:<class> ...` (`building_preset.REST_KIND`). An untyped footprint
that no rule typed (outside land use with no neighbour vote, or in an area kind with no
row) takes that line's class by area, reason `rest`; a preset without the line leaves
them to the size fallback exactly as before (`test_rest_rows_are_opt_in`; no shipped
preset but `post-soviet-town` has the line, `test_post_soviet_typing_makes_no_garage`).
`post-soviet-town` says `landuse rest 60:shed 150:house 400:residential 1500:commercial
inf:industrial`: the engine's rows with a shed for a garage and `residential` for a house
over 150 m2.

Renders of the first build (`local/b/renders/mur_*.png`):

- `mur_blocks9` (nine-floor blocks about (1450, 1550)): grey panel, pink, pale yellow and
  blue painted blocks, red and white brick, a grid of square windows, flat roofs. Reads
  as a Soviet microdistrict (my reading).
- `mur_blocks5` (five-floor blocks about (700, -200)): long low blocks of panel, silicate
  brick and plaster, a school or shop among them.
- `mur_garages` (the garage cooperatives about (620, -2000)): long rows of concrete and
  red-brick boxes, a door in every bay on the side that faces a street; rows that face
  only gravel tracks show their blank backs.
- `mur_small` (about (1720, -1720)): lower wooden houses with grey, teal and red metal
  roofs among blocks.
- `mur_church` (the Church of the Saviour on the Waters and the cathedral, about (990,
  2480)): drawn as red-brick blocks with flat roofs and teal spires; as on Kiruna, a
  large church's outline is too irregular for a pitched roof, and no dome exists.
- `mur_size_fallback` (about (-230, -1040)): the nine-floor footprints typed by size:
  tall plastered blocks with a shopfront at the ground floor (commercial) and the tall
  "houses".
- `mur_overview`: the whole city of blocks on its hill.
- `mur_ground_west` (second build; from over the Kola Bay, about (-1500, 300), looking at
  its west shore): grey rock in bands on the steep shore (my reading: `boreal_rock`),
  muted grass above it, conifer woods on top, and in front the pale carved sea bed,
  which the game's water covers (the renderer draws no water). Kiruna had almost no steep rock (spike 83); here it shows.
- The build log's ground looks: `boreal_bog`, `boreal_grass`, `boreal_gravel`,
  `boreal_peat`, `boreal_rock` among the 13 ground looks.

## Murmansk, second build (with the rest rows)

Same library and data, `engine build murmansk --full`, 1,041 s. Log lines as the first
build (boreal, RU / RU-MUR, `post-soviet`, `post-soviet-town`). What changed:

- typing: `rest` 981 (was `size` 981): commercial 345, residential 268, house 227, shed
  71, industrial 70;
- classes after typing: garage 199 (was 251; all 199 now mapped `building=garage` or
  `garages`), house 439 (was 625), residential 658 (was 390), shed 181 (was 129),
  commercial 597 (was 679);
- where the houses stand (stored world): of the 227 houses typed by the rest rows, 9
  are within 60 m of a block of flats; they sit at the edges (cells about (-500,
  -2000), (-2000, 2500), (2000, -2000)). Of the 196 houses typed in residential land use
  (60 to 150 m2), 111 are within 60 m of a block of flats: small boxes inside the
  microdistricts (my reading: kiosks, substations, stores) drawn as wooden houses with
  pitched metal roofs. Area alone cannot tell them from the wooden houses at the edge;
  not changed.
- no house has three or more mapped floors (was 9); buildings with three or more mapped
  floors are apartments 827, commercial 146, residential 121, industrial 17, and a few
  schools, hospitals and others (`local/b/buildstats.py` over the stored world);
- walls: panel 918, silicate brick 602, stalinka with shops 397, concrete flats 340,
  stalinka 265, wood 251, garage rows 221 and 109, wooden grey 170, red brick 167;
  roofs: flat tar 2,041, flat light 1,123, grey metal 450, teal 139, dark 57, red 46.

Renders of the second build, same cameras (`local/b/renders/mur_*.png`; the first build's
are `mur1_*.png`): blocks, garages, small houses and churches as above;
`mur_rest` (was `mur1_size_fallback`) shows the same nine-floor blocks, now none of them
a wooden house; `mur_downtown` (the place list's "downtown", (161, 357)) shows ochre and
pale plastered blocks along a wide avenue with white dashed lane lines and shopfronts
on the ground floor, and a white silicate-brick tower.

## Maps outside this task

- Locales: `test_no_other_country_changed_its_locale` takes every two-letter code but
  the 19 new ones and checks that the table chooses the same locale, preset and
  markings with and without the two new lines (657 codes); the left-hand list is the
  same.
- Looks: the four new looks are named only by the two new presets; a build reads only
  the looks its preset's buildings use (`build/glue/facades.py`, `needed_stock_looks`;
  `build/glue/texturing.py`, the `wanted` set). The manifest holds no hash of the data
  files (read in `build/manifest.py`).
- The rest rows: only a preset with a `landuse rest` line types by them; no other
  shipped preset has one (test), and without it the typing is unchanged
  (`test_rest_rows_are_opt_in`).
- Two tests used Sweden as the example of a country without a locale; they now use
  "XX".
- **Not run:** no build of Lock Haven or any other map outside the two locales. The
  statements above are from tests and code reading, not from a byte-for-byte build.
- Kiruna was built before the last two preset edits: the line `name barn farm` was
  taken out of `nordic-town` (it means child in Swedish, Norwegian and Danish), and the
  rest rows went into `post-soviet-town` only. Checked against Kiruna's stored world
  (`local/b/namecheck.py`): none of its 62 named buildings is typed differently without
  the line, so the committed preset gives the same Kiruna (inferred; not rebuilt).

## Generated output

Every map whose country is in the two new locale lines changes: its building preset,
its road markings (white, was the US yellow), and on post-Soviet maps the typing of
footprints no rule reached. Kiruna and Murmansk were built here. GENERATOR_VERSION is
not changed in this branch (the coordinator's).

## Not done or not proven (said plainly)

- Nothing here was seen in game. The shot lists below are for the coordinator.
- Murmansk's zones: the whole map is "Unnamed", no Downtown, 8 districts named: the
  Overture conversion keeps only the primary (Cyrillic) place names (above). Shop and
  name boards are drawn in Cyrillic.
- Whether Kiruna and Murmansk "read as their own towns" is the owner's judgement; the
  renders are my reading.
- Norway's yellow centre lines and Finland's yellow no-passing lines are drawn white;
  Iceland's practice is not confirmed from a primary source. Splitting the locale is the
  owner's call.
- Territories not in the locale lines: Åland (AX), the Faroes (FO), Greenland (GL),
  Svalbard (SJ, the tundra test town Longyearbyen) and Moldova (MD) take the default
  locale (the north-eastern US preset) until the owner says which locale they belong
  to. Central Asia takes the post-Soviet preset in the arid biome too (Khiva, an
  alternative test town, is in Uzbekistan).
- No white window frames on painted walls; no log walls; corrugated, not standing-seam,
  metal roofs; no balconies, loggias, stairwell canopies or onion domes; large churches
  with irregular outlines stay flat-roofed boxes with a spire (Kiruna kyrka, Murmansk's
  churches).
- About 110 small footprints (60 to 150 m2) inside Murmansk's microdistricts are drawn
  as wooden houses (above).
- The kit (overhead lines on wooden poles, bins, yard clutter) is still the north-eastern
  US one in both presets; road signs are the neutral default.
- The woods of both maps are the preset's conifers; birch, the commonest broadleaf of
  the taiga, has no kind yet (as spike 83).

## Shot lists for the coordinator (`tools/spikes/run_unattended.py --shots`)

Map coordinates; z values are the eye and target heights read from the build's own
models (`local/b/render_street.py`). The first view waits longer for the ground tiles.

Kiruna (`local/b/kiruna.shots.txt`):

    kir_overview -900.0 -1700.0 519.6 -1500.0 -700.0 203.4 15000
    kir_houses_high -1500.0 -1150.0 275.8 -1650.0 -980.0 213.8 5000
    kir_houses_low -1560.0 -1060.0 222.7 -1660.0 -980.0 218.4 5000
    kir_houses_close -1585.0 -1045.0 217.6 -1650.0 -990.0 217.8 5000
    kir_flats -2600.0 600.0 336.9 -2750.0 760.0 282.6 6000
    kir_downtown -20.0 -140.0 221.3 -140.0 -10.0 176.8 6000
    kir_church -660.0 -90.0 229.7 -742.0 -5.0 199.2 5000

Murmansk (`local/b/murmansk.shots.txt`):

    mur_overview 2600.0 -800.0 446.2 900.0 900.0 29.1 15000
    mur_blocks9 1650.0 1250.0 201.9 1450.0 1550.0 114.1 6000
    mur_blocks5 950.0 -450.0 129.0 700.0 -200.0 58.8 6000
    mur_downtown 230.0 250.0 46.6 120.0 420.0 29.5 6000
    mur_garages 700.0 -2200.0 161.1 620.0 -2000.0 111.6 6000
    mur_small 1900.0 -1900.0 184.8 1720.0 -1720.0 96.9 6000
    mur_church 1100.0 2380.0 143.5 990.0 2480.0 105.0 6000
    mur_rest -60.0 -1180.0 108.2 -230.0 -1040.0 48.6 6000
    mur_ground_west -1500.0 300.0 66.0 -2400.0 600.0 114.1 8000

## Follow-up: place names on maps read from Overture (branch `bl8-names`)

Murmansk's zones came out "Unnamed". Read in the code and measured on Murmansk's cache.

**Who reads the other name keys** (read in the code):

| Reader | Keys, in order | Fed by | What other names change |
|---|---|---|---|
| `generate/zones.py`, `_tag_names` and `fit_name` | `name`, `name:en`, `short_name`, `alt_name`: the first that has Latin letters once accents are folded and that fits | the places stage (`fetch/places.py`, which keeps only `PLACE_TAG_KEYS`: `name`, `short_name`, `alt_name`, `official_name`, `name:en` ...; other `name:<lang>` are dropped there) | a place whose `name` has no Latin letters is named by `name:en` instead of being dropped; it can also become the whole map's name and the Downtown |
| `generate/signtext.py`, `sign_name` | `name` when a bundled font draws it, then `name:en`, `int_name`, a Latin `name:<lang>`, a built-in romanization (Hangul, kana, Georgian) | name boards (`generate/signs.py`: shops and services from Overpass and Overture places, not from the converter), street-name posts (`generate/roadsigns.py` with `build/glue/roadsignglue.py`: way tags `name:*`, `int_name` of the roads answer), shop and garage-bay boards (`build/glue/shopnames.py`, `generate/garagepads.py`), sign edits | nothing for a name a bundled font draws (Cyrillic is bundled); a name in a script with no font (Ethiopic, Khmer ...) gets its English or Latin name |
| `build/glue/roadsignglue.py`, `extra_tags` | keeps `name:*` and `int_name` of road ways | the roads answer | roads on an Overture map already take OpenStreetMap's own tags from the details request, so nothing |

(`build/glue/shopnames.py` and `generate/kit.py` also build keys that start with "name:";
those are their own lookup keys, not tags.)

**Where the names were lost:**

- At download, `fetch/overture.py` (`_read`) keeps only `names.primary` of every row it
  caches. Murmansk's cached rows: 0 of the named rows of any type carry `names.common`
  (measured). So Overture's other names are not in any cache; carrying them needs a
  change of the cached rows and a new download (below).
- The details request (Overpass, one per map, cached) does bring OpenStreetMap's own
  tags of the place nodes, the administrative boundaries and named campuses. Its
  overlay (`fetch/overture_osm.py`, `overlay_tags`) gives ways and relations those
  tags, but a node the store already has keeps its Overture tags (`add_node` keeps the
  first tags it gets). Murmansk's city node (osm node 269342417, `place=city`) is in its
  cached details with `name:en=Murmansk`, and the converted answer had `name` only.
  The three okrug boundaries (relations) got their English names; that is why three
  districts were named before.

**The change (names only, no new download):** `overlay_tags` now gives a node the
store already has OpenStreetMap's other names that it lacks (`name:<lang>`, `int_name`,
`alt_name`, `short_name`, `official_name`; `overture_osm.other_names`), only when the
node's own name has a letter outside the Latin script. Nothing else of the node changes.
A node named in Latin keeps exactly its tags (`test_a_place_named_in_latin_keeps_exactly
_its_tags`; `test_a_place_named_in_another_script_takes_osm_other_names`).

**When the conversion happens:** at download time. The converted answer is stored under
the stage's own cache key (`osm/overpass-places`, labelled `overture:<release>`), and a
build reads only that. Making it again needs no network (the Overture rows and the
details are cached), but the tool does not redo a converted answer by itself: for
Murmansk the entry was dropped by hand (`local/b/dropplaces.py`) and made again with
`engine maps fetch murmansk --only districts`, which read only the cache (the Overture
and details manifests kept their times; only the places manifest changed). An existing
map gets the names only when its place-names answer is made again.

**Maps with Latin names** (replayed offline from their own caches with the rule off and
on, `local/b/convcheck.py`, read only):

| Map | Data | Result |
|---|---|---|
| Cochem, Lock Haven | Overpass | the converter is not used |
| Cork (`local/spikes/night1202/cork-library`) | Overture, with details | all six converted answers byte for byte the same with and without the rule, and the same as the cache; 0 of 647 named nodes in its details are outside the Latin script |
| Astoria (`local/library`) | Overture, converted without details (that request had failed) | the overlay never runs; replay the same as the cache, rule on and off |
| Lunenburg (`local/spikes/lunenburg`, `rel0710`) | Overture, downloaded before the division areas were read | cannot be replayed with today's code (no division-area rows cached); 0 of its 12 named detail nodes are outside the Latin script, so the rule has nothing to act on (inferred) |
| Murmansk (`local/lib-b`) | Overture, with details | kit, lines, props, roads and water the same; places differ in 2 nodes: the city node gains `int_name` and 75 `name:<lang>` keys, `name:en` Murmansk among them; Skalny gains `alt_name` (Cyrillic, so no effect) |

**Not done (needs more than names; for the coordinator):** Overture's own other names
(`names.common`, `names.rules`) for the rows the details do not cover: water, land use,
land and divisions with no OpenStreetMap node in the details. Carrying them needs
`fetch/overture.py` to keep them in the cached rows, which changes the cached data under
the same request key, or needs a new key and so a new download of every Overture type
for each map. The OpenStreetMap suburbs of Murmansk have no English name at all
(measured in its details: 1 of 12 place nodes has `name:en`, the city), so even then
they would stay unnamed unless zones learn to romanize Cyrillic, which they do not
(`signtext.romanize` has no Cyrillic, and zones do not call it).

**Murmansk rebuilt with the change** (from `bl8-names` at `2a4025c`, which is main at
`9ea8b42`, generator 26, plus the change; the place names fetched again from the cache as
above; `engine build murmansk --full`, 1,035 s, library `local/lib-b`). From the build's
own files (`build/out/text/saearth_zones.fxt`, the log's `zones:` line, `findings.json`):

| | build 2 (before) | build 3 (after) |
|---|---|---|
| whole map | Unnamed | Murmansk |
| districts | 8 (7 mapped, 1 invented) on a 150 m grid | 16 (14 mapped, 2 invented) on a 100 m grid |
| Downtown | none ("no town node") | Downtown Murmansk |
| features dropped | 132 | 126 |
| findings "place names left out of the zones" | 28 | 23 |

Names before: Unnamed, GloraX, Leninsky Administrative, Murmansk State Technical, No1,
Oktyabrsky Administrative, Pervomaysky Administrative, Regional hospital, Unnamed
Northwest. After: Murmansk, Downtown Murmansk, GloraX, Leninsky Administrative,
Murmansk, Murmansk Northwest (was "Unnamed Northwest"), Murmansk State Technical,
No 58, No1, No36, No49, No50, No8, Oktyabrsky Administrative, Pervomaysky
Administrative, Regional hospital. The rest of the log is the same as build 2 but for
the build fingerprint, the findings count and the locale line's new wording (from job
A's merge, not this change).

**A fault seen, not fixed (zones, not the converter):** "No1", "No8", "No36", "No49",
"No50" and "No 58" are what is left of Cyrillic school names such as "Средняя школа
№50" once the zone font's sanitizing has folded "№" to "No" and dropped the Cyrillic
(`generate/zones.py`, `sanitize_name`: a name with any Latin letter left counts as
Latin). "No1" was there before; the others show now because the finer 100 m grid has
room for them. A rule that a sanitized name must keep most of its letters (or not be
only a number sign) would drop them; that changes zone names on other maps too, so it is
the owner's call.

## Follow-up: zone names left over from another script (branch `bl8-zone-junk`)

After the place-name fix, Murmansk showed zone names such as "No50", "No 58" and "No1".
They are what `generate/zones.py` `sanitize_name` leaves of names in Cyrillic: it folds
"№" to "No" (a compatibility fold), drops every letter it cannot write in ASCII, and
then accepts any result with a Latin letter left.

**The rule:** a name is judged by its original letters before it is sanitized
(`zones.mostly_latin`). It is usable as a Latin name only when it has letters and at
least half of them are Latin letters (accents allowed; a letter whose compatibility form
is Latin, such as "ª" or a full-width letter, counts as Latin). Digits, spaces,
punctuation and symbols such as "№" are not letters. Otherwise `sanitize_name` gives
None, so `fit_name` takes the next name (`name:en`, `short_name`, `alt_name`) or the
feature is left out. Every user of the zone names goes through it: districts and the
whole-map name, water names, street names (`street_names`). Tests:
`test_a_name_mostly_in_another_script_is_not_a_latin_name`.

**Maps named in Latin** (replayed from their stored builds, read only,
`local/b/zonecheck.py`: every name list the zone stage fits, from the cached place
names with all their name keys, the cached water names, the road graph's street names
and the stored districts' originals, through `fit_name` with the rule off and on):

| Map (library) | Name lists fitted | Changed |
|---|---|---|
| Cork (`local/spikes/night1202/cork-library`) | 973 places, 179 water, 1,446 streets, 138 districts | none |
| Lock Haven (`local/spikes/bl1203/lh-base`) | 110 places, 46 water, 359 streets, 42 districts | none |
| Kiruna (`local/spikes/bl1203/kiruna-lib`) | 85 places, 40 water, 205 streets, 27 districts | none (the Swedish, Finnish and Sami names with accents stay) |

The replay without the rule gives the stored district names for 42 of 42 (Lock Haven),
27 of 27 (Kiruna) and 136 of 138 (Cork; the other two are shown by their `short_name`,
"Cork Con" and "CSN College", which the district replay of the original alone does not
try; the place-name lists that carry it are unchanged).

On Murmansk (`local/lib-b`, the stored world of the build before this change) 87 name
lists change, every one to no name: 79 places and 8 stored districts. They are the
"No…" leftovers of schools, sports schools, garage cooperatives, piers and a trolleybus
depot ("Средняя школа №50", "ГСК №28", "Причал №3" ...), "Корпус M" ("M") and
"GloraX Кольский" ("GloraX": 6 Latin letters against 8 Cyrillic, so it is dropped too).
No street or water name changes.

**Found, not changed (it would change Latin maps):** `sanitize_name` drops Latin letters
that have no ASCII decomposition: ø, æ, ß, ł, đ, ŋ, ŧ, þ, ð. "Tromsø" becomes "Troms",
"Straße" "Strae", "Łódź" "odz", "Æbeltoft" "beltoft". Measured on the stored builds:
Kiruna 1 of 286 names ("Treriksrøysa" in the three-country cairn's long name), Cork 0 of
2,113, Lock Haven 0 of 421 (`local/b/droppedletters.py`). A fold table (ø to o, æ to ae,
ß to ss ...) would fix it but changes those names, so it is the owner's call.

**Murmansk rebuilt with the rule** (`bl8-zone-junk` at `9d173c2`: main at `5a6edb7`,
generator 27, plus the rule; `engine build murmansk --full`, 995 s, library
`local/lib-b`; the place names as fetched again in the previous follow-up). From the
build's own files:

| | build 3 (place-name fix) | build 4 (this rule) |
|---|---|---|
| whole map | Murmansk | Murmansk |
| districts | 16 (14 mapped, 2 invented) | 8 (6 mapped, 2 invented) |
| features dropped (no usable name) | 126 | 137 |
| findings "place names left out of the zones" | 23 | 1 |

Zone names now (`out/text/saearth_zones.fxt`): Murmansk (the whole map), Downtown
Murmansk, Leninsky Administrative, Murmansk, Murmansk Northwest (invented), Murmansk
State Technical, Oktyabrsky Administrative, Pervomaysky Administrative, Regional
hospital. Gone: No 58, No1, No36, No49, No50, No8 and GloraX. The rest of the log is the
same as build 3 but for the build fingerprint and the findings count.

Shot list for the zone names in the HUD (`local/b/murmansk-zones.shots.txt`, made from
the stored zone plan by `local/b/zoneshots.py`: the player stood in the largest land box
of each district, HUD on; zone_06 is Pervomaysky's largest land box, its largest box
being the bay):

    hud 1
    hold zone_00 100.4 550.4 ground 6
    hold zone_01 1050.4 2350.4 ground 6
    hold zone_02 1050.4 650.4 ground 6
    hold zone_03 -2499.6 2650.4 ground 6
    hold zone_04 -199.6 -1299.6 ground 6
    hold zone_05 2800.4 -699.6 ground 6
    hold zone_06 2500.4 -2599.6 ground 6
    hold zone_07 1400.4 -1349.6 ground 6
    hold zone_outside 3040.0 0.4 300 6 freeze
    hud 0

Expected names: zone_00 Downtown Murmansk, zone_01 Leninsky Administrative, zone_02
Murmansk, zone_03 Murmansk Northwest, zone_04 Murmansk State Technical, zone_05
Oktyabrsky Administrative, zone_06 Pervomaysky Administrative, zone_07 Regional
hospital, zone_outside Murmansk (the whole-map name).
