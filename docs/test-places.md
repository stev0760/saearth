# Test places: the one list

Date: 2026-12-01, rows updated to 2026-12-04. Agreed by the owner on 2026-12-01 ("your suggestions are good for
now").

Every map built to test the tool comes from this list, so that testing covers every
kind of place and nothing is picked at random. To test a new kind of place, add a row
here first, with what it tests, and link it from the row of
`docs/research/biomes-and-locales.md` it serves. A town that is replaced stays in the
table, marked "replaced by".

How the towns were chosen:
- one for every locale and climate row of the coverage trackers;
- between them: a coast, a harbor, an island, rivers and bridges, steep streets, high
  altitude, a flat grid, a dense old town and a sparse village;
- towns, not cities, so builds stay short.

Climate classes are measured with `saearth.model.weather.koppen_class` at the center
given. The center is a starting point for the app's place search; a map's own recipe may
shift it. Data coverage is not checked yet: check each town's buildings, mapped heights
and names before its first build.

Rules that still hold:
- Lock Haven comes first for every new feature.
- No tests on Pittsburgh (the owner's rule; its golden recipe stays as it is).
- Left-hand places: the plugin's lane mirror is the route for every left-hand map since
  generator 31 (spikes 93 and 95; seen on Lock Haven, Graaff-Reinet and Cork). The
  path-file route of spike 82, which refused a dense town (Graaff-Reinet), is gone.
- A town that cannot show what its row needs gets a second town beside it, picked by
  its data (mapped buildings counted first), as Makhanda was for Southern Africa.

## Test places in use

| Place | Center | Climate | Row it serves | What it tests | State |
|---|---|---|---|---|---|
| Lock Haven, PA | 41.134, -77.447 | Dfa | US north-east; temperate | the first test of every feature: river valley, hills, small town | played |
| York, PA | 39.961, -76.726 | Dfa | US north-east | a larger town, a denser grid | played |
| Bellefonte, PA | 40.912, -77.777 | Dfa | US north-east | a hilly small town | played |
| Rural Test | (outside the repo) | Dfa | US north-east; farmland | farmland, fields, fences | played |
| Socorro, NM | 34.058, -106.878 | BSk | US south-west; arid | the desert biome and desert town | seen in game (spikes 64, 66) |
| Astoria, OR | 46.188, -123.831 | Csb | US West Coast | a wet Csb coast, hills, a river mouth, a long bridge | built (generator 18) and seen in game, 2026-12-01; found the freeze of spike 80; the first coast (spike 81, built in a private copy); West Coast preset built and seen in game 2026-12-03 (spike 91) |
| Cochem, Germany | 50.148, 7.166 | Cfb | Western and central Europe | a river valley, narrow streets, a built waterfront | played |
| Kiruna, Sweden | 67.850, 20.306 | Dfc | Nordic and Baltic; boreal | a northern mining town | played; Nordic preset built and seen in game 2026-12-03 (spike 89) |
| Murmansk, Russia | 68.965, 33.069 | Dfc | Post-Soviet; boreal | a large port city, Cyrillic names | built (0.7.9); looked at briefly; post-Soviet preset and zone names built and seen in game 2026-12-03 (spike 89) |
| Jinka, Ethiopia | 5.769, 36.569 | Aw | East Africa; tropical savanna | thin data, many small houses | seen in game (2026-12-01) |
| Cork, Ireland | 51.899, -8.476 | Cfb | British Isles | left-hand traffic, narrow streets, quay walls | golden recipe; built and played (left-hand, 0.8.0; the night's rules at generator 25, spike 88); terrace ridges (spike 90) and the lane mirror (spike 93) seen in game |

## New test places (agreed 2026-12-01; most not built yet, see each row)

Alternatives are in the "Or" column; a row uses its first town unless the owner says
otherwise.

| Place | Center | Climate | Row it serves | What it tests | Or |
|---|---|---|---|---|---|
| Beaufort, SC | 32.432, -80.670 | Cfa | US South and Gulf coast; subtropical | tidal marsh and coast, live oaks | |
| Dodge City, KS | 37.753, -100.017 | Cfa | US Midwest and Plains | a flat prairie grid, grain elevators, rail | |
| San Luis Obispo, CA | 35.283, -120.660 | Csb | US West Coast; mediterranean | dry Csb beside wet Csb Astoria: the land-cover split (built and seen in game 2026-12-03, spike 91: the mediterranean biome) | |
| Durango, CO | 37.275, -107.880 | Dfb | US Mountain West | a mountain valley, a river, a narrow-gauge railway | |
| Lunenburg, NS | 44.377, -64.309 | Dfb | Canada | a harbor of painted wooden houses; the open-sea edge (built and seen in game 2026-12-01, spike 81: the sea, piers) | |
| Hilo, HI | 19.707, -155.090 | Af | tropical wet (biome only) | the tropical biome on well-mapped data | |
| Longyearbyen, Svalbard | 78.223, 15.647 | ET | tundra | no trees, permafrost, a very small town | |
| Nafplio, Greece | 37.567, 22.802 | Csa | Mediterranean Europe | Greek script, a coast, an old town (built and seen in game 2026-12-03: mediterranean biome, default buildings; with the Mediterranean Europe look and dry town ground at generator 31, spike 96) | Ronda, Spain (36.742, -5.166): a gorge and its bridge |
| Georgitsi, Greece | 37.191, 22.275 | Csb | Mediterranean Europe; mountain village | a hill village of the Peloponnese on steep ground (about 450 to 1,100 m in the box, the village at 900 m), more villages round it, Greek-only place names, no water big enough to draw, machine-traced footprints without tags (845 of 891) | added 2026-12-06 on the owner's word ("Try to make Georgitsi, Greece"; the Mediterranean mountain village had no test yet); built at generator 33 and seen in game, spike 100 |
| Antigua Guatemala | 14.557, -90.733 | Cwb | Mexico, Central America, Caribbean | a colonial grid under volcanoes | |
| Salento, Colombia | 4.637, -75.570 | Cfb | Andean South America | mountain coffee country | Cusco, Peru (-13.532, -71.968): 3,400 m, the altitude test |
| Ouro Preto, Brazil | -20.385, -43.503 | Cwb | Southern Cone and Brazil | steep colonial streets, Portuguese names | |
| Chefchaouen, Morocco | 35.171, -5.270 | Csa | North Africa | a mountain old town, Arabic and French names | |
| Nizwa, Oman | 22.933, 57.533 | BWh | Arabian Peninsula and the Levant | a desert oasis, a fort, date palms, flat roofs | |
| Mardin, Turkey | 37.313, 40.735 | Csa | Turkey and Iran | a stone town stacked on a hillside | Khiva, Uzbekistan (41.378, 60.364, BWk): Central Asia |
| Saint-Louis, Senegal | 16.030, -16.490 | BWh | West and central Africa | an island town, a long bridge, French names | |
| Graaff-Reinet, South Africa | -32.252, 24.531 | BSk | Southern Africa | a Karoo town; the first left-hand map after Cork (2026-12-03: too dense for left-hand path files, one area 1,358 navi nodes of 1,024; built on the right and seen in game; built on the left with the lane mirror and seen in game, spikes 93 and 95, the left-hand route since generator 31; the clouds at generator 30, spike 94) | Makhanda (Grahamstown), South Africa (-33.310, 26.525, Cfb): the row's building look, added 2026-12-05 on the owner's word ("Pick a new town") because Graaff-Reinet has 440 mapped buildings and hardly a house; Makhanda has about 5,000 in the same box (a settler town with a main street, a cathedral, iron-roofed suburbs, a university and a township; left-hand). Also counted that day: Swellendam 4,872, Montagu 2,574, Stellenbosch 25,109 |
| Darjeeling, India | 27.036, 88.263 | Cwb | South Asia | very steep hills, a railway in the street, Devanagari | Pushkar, India (26.490, 74.551, BSh): a lake town in dry country |
| Takayama, Japan | 36.146, 137.252 | Dfa | Japan | a mountain old town, rural valleys, rice fields | |
| Yangshuo, China | 24.778, 110.496 | Cfa | China | rural karst hills, a river, rice paddies, village houses | |
| Gyeongju, South Korea | 35.856, 129.225 | Cfa | Korea and Taiwan | traditional houses, burial mounds, Hangul | |
| Hoi An, Vietnam | 15.880, 108.335 | Am | Southeast Asia; tropical wet | a river old town; right-hand and Latin script, so nothing blocks it | |
| Broken Hill, Australia | -31.953, 141.453 | BWh | Oceania | an outback mining town | Queenstown, New Zealand (-45.031, 168.663, Cfb): a lake and mountains |
