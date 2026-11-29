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

- Done: baseline in game (section 1), the cause (section 2), the stock survey (section 3).
- In work: the rule in code.
- Not started: the private build, the after pictures, the sign.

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
