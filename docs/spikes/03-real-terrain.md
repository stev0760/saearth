# Real terrain in game: Lock Haven core from elevation data

Done unattended on 2026-11-24. Builder: `tools/spikes/realterrain.py`, on top of the
slim base archive from `tools/spikes/baseimg.py`.

## Result

The 6 x 6 km core of the Lock Haven recipe runs in the game as terrain built from
Copernicus GLO-30 elevation: 576 tiles of 250 m with collision, each with a low-detail
stand-in for distance. The player spawns at the map centre on the valley floor and
stands on it; a probe on the steepest slope also lands on the surface. Real elevation
163.5 to 521.7 m became game Z 20 to 378 (datum 143.5: lowest point minus 20 m).

No limit adjuster and no Sanny Builder were used.

## What had to be true

1. **A slim base archive.** The stock game's store of static-object definitions holds
   14000 and the stock definitions already fill it, so a map cannot keep every stock
   IDE line. Dropping the exterior IDE lines strands about 11000 stock model files
   with no definition, which overflows a fixed directory in the game ("Too many
   objects without modelinfo structures") and breaks player creation. The way out is
   a replacement gta3.img without the exterior models, their collision archives and
   all binary placement files. ModLoader lets an img file in a mod folder replace
   the stock one. Built from the user's own archive in about five seconds: 4890
   entries, 689 MB. With it, the stream and collision shadowing from the empty-world
   notes is no longer needed.
2. **Every placed object needs a collision entry**, including stand-ins. Without one
   the game faults at load (0x534134). Stand-ins get a bounds-only entry.
3. **Stand-ins**: draw distance above 300 makes an object a long-range one. Named
   with the stock `LOD` prefix, draw distance 1500, listed before the tiles in the
   placement file, each tile pointing at its stand-in by index.
4. **Ordinary tiles keep draw distance 299.** A tile with collision faces and a long
   draw distance crashed (0x571BA0).
5. Material ambient and diffuse 0 for vertex-coloured terrain, and colours written
   at half brightness.

## Open problem: one tile cannot have a stand-in

A stand-in on tile 552, the north-west corner (x -3000..-2750, y 2750..3000), crashes
the game within the first frames (0x5A0A23, a wild read from the player's lighting
code), on its own and with nothing else changed. The other three corners and every
other tile are fine: 575 of 576 stand-ins run. Not fixed by keeping its collision
bounds or its model bounding sphere inside the box, by splitting the placement files,
or by renaming. Cause unknown. The current build simply leaves that one out.

How it was found, for the record: 432 stand-ins nearest the centre worked, 512
worked, 576 did not; the 64 farthest alone did not; then one corner at a time.

## Other things seen

- The far clip from timecyc (3000 here) and stock fog give a believable haze over
  the ridges.
- Thin slivers of sea show at some tile seams near the camera.
- Zone names are still the stock ones.
- Colour is slope-based fake land cover with a baked hillshade; no textures yet.

## Next

- Find out what is special about the north-west corner.
- Scenic ring tiles from the same elevation data, anchored at the box edge as the
  ring spike showed.
- Roads and buildings from Overture, then paths.
- Move the base archive, tile building and gta.dat filtering out of tools/spikes and
  into the engine's build stage.

## Scenic ring from the same data (added later the same day)

`realterrain.py --ring-km 20 --far-clip 22000` adds the ring as two long-range objects
placed at the map centre:

| Object | Covers | Sample spacing | Inner edge sunk by |
|---|---|---|---|
| `LODsaeringa` | 3 to 9 km | 250 m | 6 m |
| `LODsaeringb` | 9 to 20 km | 1 km | 20 m |

Each is one vertex-coloured mesh with a bounds-only collision entry and a 40000 draw
distance. Because the band surrounds the box, its bounds overlap it and the game draws
it, as the ring spike predicted. Run `lh-ring20` loaded and ran cleanly; from the
valley floor the ridge south of town fills the horizon.

- The datum now follows the design rule (lowest ring terrain minus 20 m): 134.0 for
  Lock Haven, giving core Z 29.5 to 387.7 and ring Z 20 to 588.
- This is two objects, not the roughly 150 ring tiles the design estimated. Whether
  tiles are needed at all depends on frame time and culling, not measured yet.
- Pictures taken from a fixed camera more than about 600 m up came back as plain sky,
  with or without the ring. Not understood yet; lower viewpoints are fine.
- Cracks between the 25 m core tiles and the 250 m ring are hidden only by sinking the
  ring's inner edge. Proper shared edges or skirts are still to do.
