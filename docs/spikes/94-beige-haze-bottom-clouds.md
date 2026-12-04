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

Not changed: nothing in the build or the shipped plugin's behavior; the test command
does nothing unless a shot list uses it.
