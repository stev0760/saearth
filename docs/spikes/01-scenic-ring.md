# Spike 1: scenic ring (in progress)

Question: do LOD-only objects far outside the -3000..3000 box render?

Builder: `tools/spikes/ring.py`. Unattended runner: `tools/spikes/run_unattended.py`.
Background research: `research-ring-and-shops.md`.

## Status

The spike folder loads into a new game without crashing. Whether the markers are
visible has not been looked at yet: that needs a person in the game.

## Findings so far (all tested in game on 1.0 US, 2026-11-24)

1. **A mod's `data/gta.dat` replaces the stock one under ModLoader 0.3.10.** It is not
   merged. The first build shipped three lines only, the stock map never loaded and
   the game crashed in the loader (0x4C4576, null model info). A map must ship a
   complete gta.dat. This is what the empty-world recipe needs anyway.
2. **The stock game has almost no free collision entries.** With the stock map
   loaded, four new models (each with a bounds-only COL3 entry) load; eight crash
   during streaming of collision (fault at 0x537D12, write to 0x18, called from
   0x5B515C, the collision file loader: a null collision model). Five load. The
   exact headroom was not measured. It did not matter whether the collision shipped
   as a `COLFILE` line or as a loose `.col` treated as part of gta3.img.
   This limit belongs to the stock map; a generated map that drops the stock
   exterior starts with most of the pool free. Preflight still needs to count
   collision models against the pool size.
3. **Every placed object needs a collision entry.** Without one the game crashed at
   0x534134 (null read) while loading the scene.
4. **Objects wholly outside the box, objects anchored at the box edge with meshes
   reaching 30 km, a 40000 draw distance, bounds-only COL3 entries and a far clip of
   32000 in timecyc.dat do not crash the loader.** Rendering is the open part.
5. The game's depth buffer under this setup is 24-bit (D24S8, from the DXVK log).
6. The game shows a "Device Selection" dialog before its window on this machine and
   idles while it is not the foreground app. Both block unattended runs; the plugin's
   test mode handles them.

## Tooling that came out of this

- The plugin logs every fatal exception (address, registers, a rough call trail) to
  `saearth-runtime.log`. ModLoader also writes its own crash dump to `modloader.log`.
- Test mode: a file named `saearth-autostart` next to the game exe makes the plugin
  accept the device dialog, start a new game with no input, and mute the game's
  audio. A normal launch unmutes it again.

## First pictures (2026-11-24, unattended, camera 400 m above east Los Santos)

Taken with `run_unattended.py --shots tools/spikes/ring_shots.txt`. Pictures are in
`local/shots/` (not committed).

| Far clip (timecyc) | Fog start | City below | Markers |
|---|---|---|---|
| stock | stock | visible through normal haze | none visible (expected: they are beyond the stock far clip) |
| 6000 | 5400 | almost completely washed out to the fog colour | none visible |
| 32000 | 28800 | not captured: the game faulted while drawing (0x553969, null read) | none visible in the five shots taken before the fault |

So far no marker has been seen in any configuration, and raising the far clip through
timecyc.dat makes the ordinary scene worse, not better. It is not yet known whether
the markers fail to render because of the far clip handling, the 40000 draw distance,
the vertex-colour-only models, or the placement. None of the models has been confirmed
to render at all, even close up.

## Still to do

- Confirm the generated models render at all: place one marker a few hundred metres
  from the camera, inside the box, with a normal draw distance.
- Then move it outward step by step, and vary far clip, fog start and draw distance
  one at a time.
- Work out why a larger timecyc far clip fogs the whole scene.
