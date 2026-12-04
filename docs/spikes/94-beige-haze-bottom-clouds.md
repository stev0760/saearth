# Spike 94: the beige haze is the game's bottom clouds

Seen on many maps since 2026-12-01 (PLAN, log of the biome and locale sessions): a beige
haze or flat puffs of fog lying on the ground, over towns, valleys and water. Owner,
2026-12-04: first "stock weather patterns. Either fog or sandstorm I think" ("You need
to fact check me on that"), then "Elevation related? The base game has fog like that on
my Chiliad sometimes" and "It almost looks like clouds intersecting with the ground".
A tester playing Rural Test said it looked like "a lot of Mount Chiliad fog" while
driving round. Answer: it is the game's own **bottom clouds**, flat cloud sheets drawn
at a fixed height above the game's sea level, and our ground often lies at that height.
Seen in game by switching them off and on.

## Not the weather

- Every camera picture of the plugin's shot mode is taken in weather 1 (sunny, Los
  Angeles kind): the picture's prepare step forces it, together with the shot hour
  (`plugin/src/main.cpp`, since 2026-11-24). A shot list's `weather <id>` line holds
  only for `hold` shots (that is how spike 64's sandstorm was taken). So all the haze
  pictures were in weather 1.
- In the game's code (gta-reversed, read as documentation) the low fog puffs
  (`CClouds::MovingFogRender`) come only with weather 9, the sandstorm only with 19 and
  the heat haze with 0, 11, 17 and 18. None with 1.

## Ruled out on the way (code and pictures, not in game)

- **Volumetric clouds** (`CClouds::VolumetricCloudsRender`, drawn in any weather): only
  while the camera is at 220 m or higher (0x863994 = 220.0, switch 0x8D538C on in the
  exe); below that they fade out within about a second and a quarter. The Kiruna and
  Murmansk cameras were at 171 to 202 m and waited 6 s.
- **Water fog** (`RenderWaterFog`, 0x6E7760; set up per water rectangle drawn,
  `SetUpWaterFog` 0x6EA9F0): 26 white layers 12 m tall over water whose waves are not
  zero. Our water uses the stock inland wave values, so it qualifies, but there is no
  water within 350 m of the Kiruna views (the nearest is behind the camera) or within
  1.5 km in front of the Murmansk views, and a boat picture on Astoria's water at noon
  shows no mist.
- **Traffic dust:** the nearest road to the Kiruna views is 165 to 450 m away.

## The bottom clouds (read in the exe copy, local only)

`CClouds::RenderBottomFromHeight` (0x7154B0), called every frame from `RenderScene` at
0x53E121, draws flat cloud sprites (the cloud mask texture, all four corners at one
height) on a 512 m grid round the camera, drifting with the wind, coloured from the
timecycle's bottom-cloud colour. Their height is between **160 and 190 m** above the
game's sea level while the camera is below 200 m; above that the band rises 0.3 m per
metre of camera height (160 + (camera z - 200) x 0.3). On the stock map almost no ground
reaches 160 m except Mount Chiliad, which is where a player sees them touch the ground.

A sheet cuts through the ground where the ground lies at its height: the part over
lower ground covers it in beige, the edge follows the ground's contour, and the far
edge of a sheet is a straight line. That is the "puffs" with straight or contour-shaped
edges in the pictures.

## In game (smoke copy, Kiruna, 2026-12-04)

Run 1 (`local/shots/haze-kiruna/`, shot list `local/spikes/haze/kiruna-bog.shots.txt`):
the old `bog` view (camera 171 m, ground about 161 to 165 m) at 6, 20 and 40 s and once
more later, from 210 m and from straight above at 420 m, and the `grassland` view twice.
The haze is there in every low view and is never the same twice: in `bog_a` beige
strips with straight edges, in `bog_c` a sheet whose edge follows the ground's
contour, in `bog_d` the whole near ground under it. From 420 m the puffs float between
the camera and the ground. (`bog_side` put the camera inside the trees; no use.)

Run 2 (`local/shots/haze-kiruna-switch/`, shot list
`local/spikes/haze/kiruna-switch.shots.txt`) with a test command in the plugin,
`bottomclouds <0|1>`, which skips or puts back the call at 0x53E121 (its five bytes
checked first):

| View | Bottom clouds on | Off |
|---|---|---|
| `bog`, first pair | beige strips over the near ground and the tree line | clear |
| `bog`, second pair (15 s waits) | a sheet in the middle distance | clear |
| `grassland` | a beige layer over the field to the trees | clear |
| straight down from 420 m | beige puffs over the ground | clear, a faint patch at one edge |

So the haze is the bottom clouds. Both runs took every picture with no fault in the
log. The smoke copy is back on Graaff-Reinet with `mirror_lanes=1`.

## How much of each map lies in the band

Ground (the build's height grid, game Z) and vehicle roads between 160 and 190 m,
read from the stored builds; the band rises when the camera is above 200 m, so hilly
maps see the sheets more often than this static measure shows (inferred):

| Map | Game Z of the ground | Ground in the band | Roads in the band |
|---|---|---|---|
| Kiruna | 125 to 376 | 27.3 % | 23.5 % |
| Graaff-Reinet | 123 to 747 | 18.4 % | 31.5 % |
| Cochem | 30 to 375 | 5.0 % | 3.1 % |
| Lock Haven | 27 to 407 | 4.0 % | 0.5 % |
| Nafplio | -8 to 291 | 2.6 % | 0.6 % |
| Astoria | -8 to 189 | 1.3 % | 1.4 % |
| Cork | -7 to 145 | 0 | 0 |

Why inland maps sit in the band: the datum rule (`docs/spikes/81`) puts the lowest
ground of the map and its ring 20 m above the game's sea level when no sea is in view,
so a town in a valley with hills round it lands at about 100 to 300 m.

Also likely the same thing, not checked: the tan "dust cloud" in `sweep` air views of
spike 64 (inferred there to be the player's landing dust), and the puffs over the water
in Astoria's `air_bridge` (camera at 160 m, at the band's height).

## For the owner

It is stock behavior: the game assumes the ground is below the band. What to do is the
owner's call:

1. Leave it (GTA first: Chiliad does it too).
2. Switch the bottom clouds off on generated maps (the test command made a map setting).
   Lost: the cloud layer seen below a plane flying high.
3. Keep them but lift the band above the map's highest ground (the build knows it; the
   plugin would change the two heights in that one function and point its four reads
   of shared constants at its own copies, as `lanes.cpp` does). The clouds would then
   only be seen from above, as over most of the stock map.

The test command does nothing unless a shot list uses it.

## The fix: the band lifted above the map's ground (owner's choice 3, generator 30)

Owner, 2026-12-04: "3 is a good idea. That might help some of the weird feeling on
certain maps". Built in f04306c:

- **Engine** (`saearth.generate.clouds`): the lowest sheet height is 20 m (own choice)
  above the highest ground the sheets can reach: the whole core grid, and the ring grid
  within 420 m (256 m to a sheet's centre on the 512 m grid, plus at most 160 m of half
  size, read from the instructions) past the box plus the edge's 150 m aircraft margin.
  Where that stays under 160 m the stock band is kept and nothing is written. The build
  logs the choice (`bottom clouds: lifted to ...`) and writes `[clouds] bottom_base` into
  `saearth-map.ini`. GENERATOR_VERSION 30.
- **Plugin** (`plugin/src/clouds.cpp`): the band is set in five instructions of
  `RenderBottomFromHeight`, the only places in its 766 that hold the two heights (the
  two immediates at 0x71557D and 0x715585; reads of the shared constants 160.0 at
  0x858970 and 190.0 at 0x858A20 at 0x71559A, 0x7155B9, 0x7155C5). The immediates take
  the base and base + 30, the three reads point at the plugin's own copies; every
  instruction is checked first, and the log says what was done, again at game init. The
  band then rises with the camera from the new base as the stock one does from 160 m.

The bases the builds chose: Kiruna 444 m (the highest ground in reach 423 m, a ring hill
past the north-west corner; inside the box the highest ground is 299 m), Lock Haven
431 m (411 m), a rural map from the owner's library 290 m (269 m). Cork was not built:
its core ground reaches 145 m, so the rule gives it at least 165 m (more if a ring hill
within reach is higher).

**In game, smoke copy:**

| Run | What | Seen |
|---|---|---|
| `haze-kiruna-lift` | Kiruna (generator 29) with `bottom_base=397` set by hand | the bog view clear; the plugin logs the band moved, still in place at game init |
| `haze-kiruna-lift2` | over the inner summit from 470 m, the clouds on, off, on | on: beige sheets between the camera and the ground; off: clear. Lifted, not removed |
| `haze-kiruna-g30` | Kiruna built at generator 30 (base 444) | bog and field clear, twice; from 560 m the sheets below the camera; from the inner summit a clear sky |
| `haze-rural-before`, `haze-rural-after` | the owner's rural map, three road spots in the old band, before (generator 24, stock band) and after (generator 30, base 290) | before: a beige sheet over a field, haze over trees and down two roads; after: all three spots clear |

Every run took all its pictures with no fault in the log. The "before" of the rural map
is an older build (generator 24), so other things differ too; the Kiruna on and off
pairs are what tie the haze to the clouds.

**Lock Haven at generator 30** (frozen copy at f04306c, against the generator-29 build
of 2026-12-03): of 3,219 output files two differ, `saearth-map.ini` (the two lines
`[clouds]`, `bottom_base=431`) and `findings.json` (the generator number); every game
file is byte for byte the same.

Superseded the same day by the rule over the roads (next section); kept as the record
of the first rule. For the owner to judge, then: the 20 m clearance. Where the highest
ground in reach is inside
the box, a player standing on it has the lowest sheets 20 to 50 m overhead. The rural
map is that case: its top (269 m) is inside the box near the north edge, a wooded hill
with a service road 93 m off. Run `haze-rural-top` from the top and from that road
(251 m): clear sky through the trees from the top; from the road, looking up the hill,
one faint soft white patch in the sky, the lowest sheet seen from below, reading as a
light cloud; nothing on the ground or in the trees. Not pictured: tree tops or a tall
building on the highest ground reaching up to the sheets (a 20 m tree on a 269 m top
reaches 289 m, the band starts at 290 m); a larger clearance (40 m, say) would keep
them out at no cost seen so far.

## The rule changed: the stock height over the map's roads (399ac6e)

Owner, the same day, after the results above: "the cloud sheets are SUPPOSED to exist
very high up, such as tall trees or mountains". Asked which way (over everything, or
high but with mountains reaching them), he chose: high, but mountains reach them, as
Chiliad does; towns and ordinary roads clear.

**The stock map's own clearance**, read once from the install's path files (all 64
`nodes*.dat`, car nodes only, boats and interiors left out, 28,408 nodes): the median
car node lies at 17.2 m (Los Santos 13.8, San Fierro 31.2, Las Venturas 9.6, the
countryside 27.4), so the stock band starts 142.8 m over where the roads mostly are;
2.2 % of the stock car nodes lie at or above 160 m (Chiliad and a few high roads).

**The rule now** (`saearth.generate.clouds`): the band starts 142.8 m over the map's
length-weighted median road height (vehicle roads, sampled every 10 m on the graded
ground), never below the stock 160 m. The ring, the reach of the sheets and the 20 m
clearance are gone. What the stored builds give:

| Map | Median road | Band | Road length in the band | Highest ground |
|---|---|---|---|---|
| Rural map (owner's library) | 214 m | 357 to 387 m | 0 | 269 m |
| Kiruna | 208 m | 351 to 381 m | 0 | 376 m |
| Graaff-Reinet | 161 m | 305 to 335 m | 0 | 747 m |
| Cochem | 251 m | 394 to 424 m | 0 | 375 m |
| Lock Haven | 47 m | 190 to 220 m | 0.1 % | 407 m |
| Astoria | 22 m | 165 to 195 m | 1.1 % | 189 m |
| Cork | 23 m | 166 to 196 m | 0 | 145 m |
| Nafplio | 11 m | stock 160 to 190 m | 0.6 % | 291 m |

The sheets are drawn only within about 420 m of the camera (each centre within 256 m of
it on a 512 m grid, half size at most 160 m), so a mountain shows them when the player
is on or near it, not from the town below, as on Chiliad.

**In game, smoke copy, builds from the frozen copy at 399ac6e:**

| Run | What | Seen |
|---|---|---|
| `haze-rural-roads` | the rural map, base 357 | the three road spots clear, twice; from 400 m the cloud layer below the camera over the town |
| `haze-gr-clouds` | Graaff-Reinet, base 305 (lane mirror on, still mirrored) | a town street clear (its roads sat in the stock band); from a slope at 304 m a beige patch at eye level; from 380 m flat sheets cutting the mountainside; from a road below, the mountain clear and soft white clouds in the sky |

Both runs took every picture with no fault; the plugin logged the band moved and still
in place at game init. Lock Haven rebuilt at 399ac6e: of 3,219 output files the same two
differ from the generator-29 build (`saearth-map.ini` gains `bottom_base=190`,
`findings.json` the generator number); every game file is byte for byte the same. Kiruna
was not rebuilt at this rule (351 m; its earlier build at 444 m is superseded).
