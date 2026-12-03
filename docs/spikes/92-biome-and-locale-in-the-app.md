# Spike 92: the map's biome and locale in the app (BL-3, and the BL-4 check)

Job A of the biome and locale sessions (owner, 2026-12-03; `docs/PLAN.md`, "Biome and
locale sessions"). Task BL-3 in `docs/research/biomes-and-locales.md`: "The app shows the
map's biome and locale and lets the user change them (recipe settings `biome`,
`locale`)"; done when "changed in the app, the next build uses it". With it, the BL-4
check: the build check's "Driving side" notice seen in the app on Cork.

Everything here ran in an agent worktree with private copies of the test maps' data
(`local/lib-a/`: Lock Haven from `local/spikes/night1202/library`; `local/lib-a-cork/`:
Cork from `local/spikes/night1202/cork-library`, without its build). Nothing was written
to the owner's library or game copy; the game was not started.

## What was built

The rule, in the order the build follows it:

- **Locale.** A new recipe setting `locale`: a name from `data/locales/locales.txt`;
  missing or empty means automatic. The build takes the setting when it names a locale,
  else the locale the map's country and region pick, exactly as before
  (`LocaleTable.for_map`, `generate/locales.py`; the pipeline's locale lines). The build
  log line now says what chose it, and the manifest's `country` entry records it as
  `locale_chosen_by`:
  - `locale: us (from the country US)` (automatic; `from the region US-OR` when a region
    line matched, `the country is not downloaded`, `no locale names the country SE`);
  - `locale: central-europe (the map setting; automatic would be us)`.
- **Biome.** The recipe setting `biome` already existed (`farmglue.choose_biome`, owned by
  job D); nothing in the choice changed. It can now be set and checked like the locale.
- **Checks.** A name the tables do not have (a recipe from another version, or edited by
  hand) is a "Biome and locale" problem in the build check, in plain words, and the build
  is refused before it starts (`build/mapstyle.py`, `setting_problems`). Setting an
  unknown name through the engine is refused the same way.
- **Engine function** `get_map_biome_and_locale` (read only; in the MCP tool list; CLI
  `saearth biome-locale <map>`): for each of biome and locale, the names to choose from
  (read from the data files at call time, so lines added by other jobs show up without a
  code change), the automatic value and why (the biome from the climate class at the
  map's center, through the build's own `choose_biome`; the locale from the cached
  country and region, or "the country is not downloaded"), the map's setting, what the
  next build uses, and the building preset that follows.
- **Setting them** goes through `set_build_switches` (`biome`, `locale`; CLI
  `saearth switches <map> --biome NAME --locale NAME`), as `driving_side` does. A name is
  kept in the recipe; "" removes the setting, so a map set back to automatic has the
  recipe of a map never set.
- **App.** In "Settings for the next build", under "Traffic drives on the", two lists,
  "Biome" and "Locale", each led by the automatic value ("Automatic: temperate, from the
  climate (Dfa)", "Automatic: us, from the country US"), then the names from the tables,
  and a line saying which biome, locale and building style the next build uses.

Not a build option: the locale is read from the recipe like the biome, not added to
`BuildOptions`. A new option field would have changed every built map's stored options
and marked every existing build "The build switches have changed since it was built".

## Tests (measured)

`engine/tests/test_map_style.py`, 14 tests:

- a map with no setting (missing, None, "" or blank) gets exactly the locale
  `choose(country, region)` gives, for seven kinds of place (not downloaded, open sea,
  US, a region line, DE, an unlisted country, IE), on a test table and the real one;
- the automatic reasons in words, the setting's reason, the unknown-name error;
- `set_build_switches`: stores both names, leaves them when not given, "" removes them
  (the recipe's settings equal the ones before), unknown names refused in plain words;
- the build check's "Biome and locale" problem and `build_map`'s refusal;
- `get_map_biome_and_locale`: choices, automatic values, a setting and the preset that
  follows it (british-isles -> british-isles-town), the country not downloaded, a stale
  setting;
- a biome and a locale line added to copies of the data files (through
  `SAEARTH_BIOMES_FILE`, `SAEARTH_LOCALES_FILE`) appear in the choices and can be set;
- the CLI and MCP front doors name the function.

## Log

Times are local (EST), 2026-12-03.

- Setup: `python tools/dev.py setup --app` in the worktree; `local/dev.env` copied from
  the main checkout; private libraries `local/lib-a/` (Lock Haven: `cache/`, `catalog/`,
  `stats/`, `maps/lock-haven-pa/` with its generator-25 build) and `local/lib-a-cork/`
  (Cork: `cache/`, `catalog/`, `stats/`, `maps/cork-ireland/` without `build/`). Two
  libraries, not one: both caches hold a `worldcover/manifest.json`, and merging them
  would have overwritten one.
- `python tools/dev.py check`: passed (2,219 passed, 16 skipped) before the commit.
  `python tools/dev.py app check`: 0 errors, 0 warnings.
- `saearth biome-locale lock-haven-pa` (measured): biome automatic temperate "from the
  climate (Dfa)"; locale automatic us "from the country US" (region US-PA); building
  preset ne-us-small-town "the us locale's preset". Cork: temperate "from the climate
  (Cfb)"; british-isles "from the country IE" (region IE-CO); british-isles-town.

### The app, scripted (measured)

`python tools/dev.py app web` with `SAEARTH_LIBRARY` set to the private library,
`SAEARTH_SETTINGS` and `SAEARTH_WORK_COPY` pointed into the worktree's `local/` (so the
owner's per-user settings were not touched) and `VITE_BASEMAP=none` (no map tiles were
loaded); driven with the Playwright tools. Ports 8765 and 1420 were checked free before
each run, and both processes were stopped after. Screenshots in
`local/shots/bl3-app/` (not committed):

- `01-lockhaven-settings-automatic.png`: "Settings for the next build" on Lock Haven:
  Biome "Automatic: temperate, from the climate (Dfa)", Locale "Automatic: us, from the
  country US", and the line "The next build uses the temperate biome and the us locale:
  buildings in the ne-us-small-town style."
- `02-lockhaven-locale-central-europe.png`: after choosing central-europe in the Locale
  list: "... the central-europe locale: buildings in the eu-central-town style.
  Automatic would be the us locale (from the country US)." The private recipe then held
  `"locale": "central-europe"` (read from `recipe.json`); that recipe is the one built
  below.
- `03-lockhaven-panel-no-driving-notice.png`: Lock Haven's panel: "Built, but out of
  date" (map settings changed), no "Driving side" item (BL-4: no notice for a
  right-hand country).
- `04-cork-left-no-notice.png`: Cork with its recipe's driving side, left: no
  "Driving side" item; Biome "Automatic: temperate, from the climate (Cfb)", Locale
  "Automatic: british-isles, from the country IE".
- `05-cork-right-driving-side-notice.png`: Cork after "Traffic drives on the" was set to
  Right in the app (private copy only; its `recipe.json` then said `"driving_side":
  "right"`): the checklist shows the warning "Driving side: Traffic in this country
  (IE) drives on the left; this map's traffic will drive on the right." BL-4's "the
  notice shows for Cork, not for Lock Haven" is seen in the app.
- `06-cork-biome-boreal-chosen.png`: Biome set to boreal: the list shows "boreal (not
  tested in game yet)" (the table's `tested=no`) and "Automatic would be the temperate
  biome (from the climate (Cfb))". Set back to Automatic, the `biome` key left Cork's
  recipe (read from `recipe.json`).
- Found and fixed on the way: the two lists first sat beside their labels and ran past
  the panel's right edge (the automatic text is long); they now sit under their labels
  at the panel's width.

### Lock Haven built with the locale chosen in the app (measured)

From a frozen worktree at f902e4e (`local/frozen-a`, its own `.venv`), with
`SAEARTH_LIBRARY` set to the private library and the recipe as the app left it
(`"locale": "central-europe"`; nothing else changed): `python tools/dev.py engine build
lock-haven-pa --full`, 09:43:49 to 10:04:52 (21 min). Free memory before it: 17.4 GB.
The build log (`build/build-log.jsonl`):

    biome: temperate (climate class Dfa); preset ne-us-small-town (only without a locale); farmland rules
    country: US, region US-PA (Lock Haven) (Overture division areas)
    locale: central-europe (the map setting; automatic would be us)
    building preset: eu-central-town (the central-europe locale's preset)
    driving side: right (the default)

and later `16 road textures composed (white markings)`, the central-europe locale's
marking style. The manifest's `building_preset` is eu-central-town "the central-europe
locale's preset", and its `country` entry has `"locale": "central-europe"` and
`"locale_chosen_by": "the map setting; automatic would be us"`. Output: 3,215 files,
905,476,184 bytes, output hash 7093382ec3a5. Against the generator-25 build it was
copied with (`local/spikes/night1202/library`, locale us): 1,302 files the same, 1,908
differ (1,844 of them models), 9 only in the old build (the American barn and
weatherboard church stand-ins among them), 5 only in the new (`chapel_SFN` among them).
So the setting made in the app is used by the next build: BL-3's "done when".

The build is kept beside the library (`local/lh-central-europe-build/`, not committed),
should anyone want to look at Lock Haven in the European style; nothing asks for that.

### The same map set back to automatic (measured)

`python tools/dev.py engine switches lock-haven-pa --locale ""` (the CLI, through
`set_build_switches`): the `locale` key left the recipe, and `recipe.json` was then byte
for byte the file it was copied from. The central-europe build was moved aside and the
map built again from the same frozen worktree, `--full`, 10:05:29 to 10:25:25 (20 min).
Free memory before it: 9.7 GB.

    biome: temperate (climate class Dfa); preset ne-us-small-town (only without a locale); farmland rules
    country: US, region US-PA (Lock Haven) (Overture division areas)
    locale: us (from the country US)
    building preset: ne-us-small-town (the us locale's preset)
    driving side: right (the default)

Output: 3,219 files, every one the same as the generator-25 build it was copied with
(the two manifests' file hashes compared; output hash 0cd6854f3b02 in both). Only the
log line's words and the manifest's new `locale_chosen_by` ("from the country US")
differ, both outside `build/out`. So a map without the setting builds exactly as before,
measured on Lock Haven, besides the tests above.

## What is not done or not proven

- Nothing here was seen in game, and nothing needs to be: the change is in the app, the
  recipe and the build's choice of locale. The European-style Lock Haven was not looked
  at in game.
- Cork was not built; only its build check was seen in the app.
- The automatic biome shown in the app is the build's own choice (`choose_biome` on the
  recipe without its biome setting). If job D changes how the biome is chosen (wet and
  dry Csb by land cover), `mapstyle.automatic_biome` must call the new rule the same
  way; its "why" words come from the climate class alone.
