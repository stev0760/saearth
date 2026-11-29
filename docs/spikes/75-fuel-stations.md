# Spike 75: every mapped fuel station looks like one

Date: 2026-11-29. Maps: Lock Haven (in game), Pittsburgh (dense city, read from its
build log and candidate layer). Every rule here is general; no station or map is named
in code.

The owner, after playing six maps: "Fuel stations don't look like fuel stations and are
often missing gas pumps." Later: "gas stations look nothing like gas stations and i
think it's fixable", "We should put the business name for the station on a tall sign
with invented fuel prices", and "There is prior art for this in the game so maybe we
can borrow that."

## Where this stands (running note)

- Done: baseline in game (section 1), the cause (section 2), the stock survey (section 3),
  the rule in code with the pole sign (section 4, commit cf89d4c, sign fixes in the
  commit of section 5), the private Lock Haven build and the after pictures of every
  station with both sign looks (section 5).
- Open, the owner's to decide: which sign look is the default (section 5).
- Not done: Pittsburgh in game (the owner's order: no tests on Pittsburgh); its numbers
  in section 4 are from its candidate layer and build log only.

## 1. Baseline in game (Lock Haven, the owner's installed build)

What was run: the owner's Lock Haven build as installed in the work copy (built
2026-11-28 12:46 from the code of that morning; none of the fuel, forecourt, business
or shop-name code changed between that build and this spike's start, checked with
`git log` on those files). No new build for the baseline. Two unattended runs: ground
heights at each station (`local/spikes/m75/probe.shots.txt`, `local/shots/m75-probe2`),
then a camera from the road and a high camera per station plus the four forecourt
places (`local/spikes/m75/before.shots.txt`, `local/shots/m75-before`). The stations
are the real `fuel_station` matches of the map's candidate layer, joined when within
50 m (`local/spikes/m75/stations.py`): 8 candidates, 7 stations.

| # | Station (candidate) | Pick? | Seen in game (`fuelN_road`, `fuelN_high`) | Missing |
|---|---|---|---|---|
| 0 | `gers:08be0bc6` | pick | stock garage canopy with 2 pumps on a side pad beside the shop; the shop is a two-storey clapboard house with its own name board; grass between pad and kerb on one side | shopfront, a road sign; reads as a house with a carport |
| 1 | `osm:way/1391250848` + `gers:3f1ba9f5` (one station, two sources) | pick | a 40 m mapped roof on posts with 2 pumps under it, a long two-storey building behind; the forecourt is grass with service lanes | pumps for its size, a paved forecourt under the roof, a sign; from the road it reads as a bus shelter |
| 2 | `gers:731a6aaf` | pick | stock truck-stop canopy with 2 pumps on a paved pad at the road, a flat-roofed building behind with a small name board | shopfront, a sign; the best of the seven |
| 3 | `osm:node/1769087785` | no | a large truck stop: two mapped roofs on posts on grass, a brick building with its name board; no pumps at all | pumps, paving, a sign |
| 4 | `osm:way/637896324` | pick, dropped | a two-storey house with a stair, 43 m from the road, nothing else ("a building stands between the front and the street") | everything |
| 5 | `osm:way/638256273` | pick | stock truck-stop canopy, 2 pumps, small pad ringed by a mapped service lane and grass; a stone building behind with a 24/7 sign | paving between pad and lane, shopfront, a sign |
| 6 | `osm:way/669878660` | no | a 24/7 front (a 24/7 pick shares the building): awning and sign on a clapboard building; no forecourt, canopy or pumps | everything that says fuel |

So: 2 of 7 stations have nothing that says fuel at all (3 and 6 are not picks; 4 is a
dropped pick), every station has 2 pumps at most, no station has a roadside sign, and
the shops read as houses or 24/7s.

## 2. Why: incomplete and broken

Read in the code and the two build logs (not seen in game for Pittsburgh).

- **Incomplete: only picks.** The fuel work (`bizfronts.plan_business`, `plan_fuel`,
  `forecourtglue.sites`) acts on the service picks only. `fuel_station` is picked at most
  8 per map, 600 m apart (`data/services/stock-services.txt`), so the other mapped
  stations get nothing: Lock Haven 5 picks of 7 stations; Pittsburgh 8 picks of 31
  candidates. A non-pick station is also refused a front ("fuel front needs a pick",
  `shopnames.FRONT_ONLY_KINDS`).
- **Broken: a stock canopy counted as a whole station.** The stand-in stage replaces a
  mapped building tagged `amenity=fuel` with a stock canopy model (`standin canopy`
  lines of the presets). `plan_fuel` then skipped every pick within 40 m of such a
  stand-in ("a stock canopy stands there already"), so those canopies stand with no
  pumps. On Pittsburgh all 4 of those drops are picks whose own canopy became a stand-in
  (`osm:way/543159673`, `535064100`, `255589212` and `node/864633398`, about 20 m from the
  stand-in of `osm:way/537224187`); the six stock canopies of that map have no pump.
- **The shop never reads as one.** The `fuel` front kind is not a shopfront kind
  (`business.SHOPFRONT_KINDS`), so a station whose building's wall set has no shop
  piece keeps house walls (station 0).
- Two pumps per station everywhere (`pump_count=2`), and no roadside sign rule at all.

## 3. What the stock game has (survey of the user's install, read only)

`local/spikes/m75/survey.py` and `survey2.py` read every placement (text IPLs and the
binary ones in `gta3.img`) and list what stands within 45 m of each stock pump.
Findings (model names only):

- Pumps: `petrolpumpnew` (40 placed), `vegspetrolpump` (30), `washgaspump`, `petrolpump`.
- Country stations are kits of separate pieces, a canopy with its pumps and a pay
  kiosk or shop beside:
  - `cw_tscanopy` (8.4 x 19.3 m): 4 `petrolpumpnew` in one row along its long axis,
    2.8 and 8.3 m either side of its centre, turned across the row; kiosk `cw_fuelpay`
    27 m off.
  - `cw_tscanopy01` (8.4 x 11.3 m): 2 pumps 2.8 m either side; shop `cuntw_ngassta` 14 m off.
  - `desn_tscanopy` / `desn_fuelpay`, `desn2_tscanopy` (10.5 x 40.6 m, 7 pumps 6 m
    apart) / `desn2_tsfuelpay`: the desert versions of the same kit.
  - `cw2_garagecanopy` (16.3 x 11.6 m): 4 `washgaspump` at its corners, 7.4 m from the
    centre; garage `cw2_garage` 16.5 m off. `des_garwcanopy` / `des_garagew` the same
    with `petrolpumpnew`.
  - Town station `sw_gas01` with 4 pumps in two pairs in front of it, no canopy model.
- Vegas stations are whole models (`vgnprtlstation*`, `vgsEprtlstation*`) with
  `vegspetrolpump`, and they have **roadside pole signs**: `vgegassgn01_lvs`,
  `vgegassgn03_lvs` (about 8 x 3 m, 14 m tall) 30 m from the pumps by the road, and
  `vgngassign96`, `vgngassign102` 15 m off. Their texture dictionaries (`vgegassign`,
  `vgngassign`) hold the stock fictional brand face (`ws_xenon_1`, `ws_xenon_2`) and a
  price panel (`ws_xenon_3`: "Regular", "Plus", "Premium" with three digits and a
  9/10 figure, "Self serve", "Cash or credit"). That is the prior art for the sign the
  owner asked for.

## 4. The rule (engine, commit cf89d4c)

One rule with fallbacks, all from data; nothing names a map or a station.

- **Every mapped station** (`generate/fuel_stations.group_stations`, `build/glue/fuelglue.py`):
  the real matches of the `fuel_station` scan, joined into one station when they share a
  building or stand within 40 m (the existing "fuel pick beside its shop" distance). A
  station holding a pick is that pick and keeps its service as before; any other
  station goes through the business, forecourt and fuel stages as a pick-like record
  (origin `mapped`), never through doors, restarts or radar icons. Lock Haven: 8
  candidates, 7 stations (5 picks, 2 not); Pittsburgh: 31 candidates, 26 stations (8
  picks, 18 not).
- **Canopy, in order:** the mapped roof on posts; else the stock canopy that the
  stand-in stage put in its place (adopted, no longer a reason to drop the station);
  else the stock canopy (`cw2_garagecanopy`, else `cw_tscanopy01`) on the forecourt
  where it fits; else the pumps alone on the pad, which is a named finding.
- **Pumps, the stock arrangement:** under a stock canopy the pumps stand where the
  stock game puts them under that model, read from the stock placements of the
  user's install at build time (`fuelglue.stock_layouts`, `canopy ... stock_pumps=`):
  `cw2_garagecanopy` 4 pumps at its corners, `cw_tscanopy01` 2, `cw_tscanopy` and
  `desn_tscanopy` 4, `desn2_tscanopy` 7, `des_garwcanopy` 4. Heights too: the stock
  truck-stop canopies carry raised islands about 0.3 m high, and the pumps now stand on
  them (before they stood at ground level, in the island). Under a mapped roof the row
  takes as many pumps as the roof's length holds at the stock spacing of 6 m with a car
  lane at each end, 2 to 8.
- **The shop:** the `fuel` front kind is now a shopfront kind, so the station's building
  gets a shopfront even where its own wall set has none. Non-pick stations get their
  front like picks (a building shared with another service's pick keeps that pick's
  front: station 6 stays a 24/7 with the forecourt beside it).
- **The pole sign** (`generate/fuel_signs.py`, `fuelglue.plan_signs`, `write_signs`):
  one stock pole sign (`vgegassgn01_lvs`, the first of `signs=` in the catalogue) per
  station with a forecourt, by the road edge, beside the pad and the driveway, off the
  carriageway, sidewalks, walks and footprints, at least 6 m from another sign. Two
  looks, a build switch `fuel_sign_names` (on by default):
  - on: a copy of the stock model with its own texture dictionary: the stock textures
    with the brand face and the top board painted over with the station's name from the
    map data ("Gas" where it has none) and the price panel's rows drawn again with
    invented prices (a hash of the map and the station: regular 3.04 to 3.34, plus 0.20
    and 0.40, shown as the stock panel does: three figures and a 9 tenth, no currency
    sign; `fuelsign` line). One model id per station, while ids last up to 19,999; then
    the stock sign.
  - off: the stock sign as it is, with its fictional stock brand and prices.

  The stock sign file holds two atomics, the pole (brand face and price panel, facing
  along the model x axis) and a big logo board above it on a child frame (facing along
  model y); the game draws only one atomic of an object, so the first build showed the
  board alone, floating. The writer now makes one atomic (`fuelglue.one_atomic_sign`):
  the stock look merges the board into the pole (as the stock game shows it: the board
  faces along the road, the prices face the street); the named look is the pole alone
  with the name on its brand face, and its collision loses the board's sphere
  (`trim_collision`). The sign is turned so its faces look at the street. A station built
  without a sign is a finding too (`built without a pole sign (why)`).
- **Nothing dropped silently:** every station not built with a canopy and pumps is a
  `fuel` stage note in the findings, with the reason.
- **Keep-outs:** the sign joins the pads, canopies and pumps as a keep-out for props,
  trees and parked cars.

## 5. After, in game (Lock Haven, private build)

What was run: one private Lock Haven build (`local/spikes/m75/lib`, output
`8aae60b5...`) from the committed code of that hour plus this spike's files only (a
clean git worktree; the shared tree held another agent's half-done kit change that
stopped the first attempt). Installed in the work copy, then two unattended runs with
the baseline cameras plus two cameras per pole sign (`local/spikes/m75/after3.shots.txt`):
`local/shots/m75-after3` (named signs), then the same build with the four sign models
swapped for the stock look (`local/spikes/m75/stock_swap.py`: the merged stock model
and a copy of the stock textures under each sign's own name, the trimmed collision
kept), `local/shots/m75-after3-stock`. So both looks were seen in game, but a build with
`fuel_sign_names` off was not made; that path points its one model at the stock texture
dictionary `vgegassign`, which the slim base archive does hold (checked in the work
copy's `saearth-base/gta3.img`). Afterwards the owner's build (`dee81d94...`) was installed
and activated again.

| # | Station | Before (section 1) | After, seen in game | Findings |
|---|---|---|---|---|
| 0 | `gers:08be0bc6` | garage canopy, 2 pumps, house | garage canopy with 4 pumps at its corners, named pole sign by the road beside the pad | none |
| 1 | `osm:way/1391250848` + `gers:3f1ba9f5` | mapped roof, 2 pumps, grass | 6 pumps in a row under the mapped roof, named pole sign on the lot beside the end of the row, about 60 m back from the main road (it faces the forecourt's own front, a mapped service lane): from the main road it is seen small and from the side | none (a weak spot of the rule: the forecourt's front is not always the main road) |
| 2 | `gers:731a6aaf` | truck-stop canopy, 2 pumps | the same canopy, 2 pumps on its island; no sign | built without a pole sign (no free spot by the road: pad and driveway take the frontage) |
| 3 | `osm:node/1769087785` | two mapped roofs, no pumps | 5 pumps under the larger roof (the other roof stays empty); no sign | built without a pole sign (no forecourt) |
| 4 | `osm:way/637896324` | nothing | nothing (unchanged) | not built (no paved forecourt to stand on) |
| 5 | `osm:way/638256273` | truck-stop canopy, 2 pumps | the same, plus a named pole sign by the road | none |
| 6 | `osm:way/669878660` | 24/7 front only | garage canopy with 4 pumps and a named pole sign beside the 24/7 front | none |

So 6 of 7 stations now have a canopy and pumps (before: 4 with pumps), 4 have a pole
sign, and the 3 that fall short are named findings. Pumps: 23 (before 8).

Seen in game: the named sign reads at road distance: the station's name from the map
data in red on white at the top, "Self serve / Cash or credit", then Regular, Plus and
Premium with three-figure prices and a small tenth. The stock look shows the stock
fictional brand with the big X logo board on top, which faces along the road (as in the
stock game), so from across the street it is seen edge-on. No floating board; none of
the four signs stands in a carriageway, sidewalk, pad or driveway (all eight sign
pictures of the named run looked at). The pumps stand on the islands
of the stock truck-stop canopies.

Comparison pictures for the owner (the same station, the same camera):
`local/shots/m75-after3/fuel5_road.png` (named) and
`local/shots/m75-after3-stock/fuel5_road.png` (stock); close up:
`sign_sae_fsign1_a.png` in both folders.

What the rule adds on Lock Haven (IPL placements of the owner's build against this one):
canopies 3 to 4, pumps 8 to 23 (15 `petrolpumpnew`, 8 `washgaspump`), pole signs 0 to
4: 20 more placements in all. Model ids: 4 more (one per named sign; the stock look
needs 1 in all). Texture dictionaries: 4 more, about 134 KB each (with the stock look:
none, it uses the stock one).

Still short (findings, not fixed here): station 3's second mapped roof stands empty;
station 4 gets nothing because a building stands between its front and the street;
station 2 has no room for a sign; station 1's sign faces a service lane, not the main
road. The shops of stations 0 and 3 still read as houses
with a shop window.

The owner decides: the default sign look. Both were seen in game (the stock look by a
file swap, see above); the build switch is `fuel_sign_names` (on, the default: the
station's name and invented prices; off: the stock sign).
