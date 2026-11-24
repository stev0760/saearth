# Spike 1: scenic ring (in progress)

Question: do LOD-only objects far outside the -3000..3000 box render?

Builder: `tools/spikes/ring.py`. Unattended runner: `tools/spikes/run_unattended.py`.
Background research: `research-ring-and-shops.md`.

## Status (superseded by "Result" below)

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

## Result (2026-11-24, unattended runs, camera 400 m above east Los Santos)

**Yes: scenery far outside the box renders on the stock 1.0 US exe with no limit
adjuster, as long as the object's bounding rectangle touches the -3000..3000 box.**
Markers at 5, 10 and 20 km were seen in the pictures. The 30 km one was not seen,
most likely because it is almost fully fogged at a 32000 far clip; not yet confirmed.

Pictures are in `local/shots/<label>/` (not committed). Each row is one run of
`tools/spikes/shoot.sh <label> <options>`.

| Label | What was placed | Draw dist. | Far clip | Seen |
|---|---|---|---|---|
| near-dd299 | T at 0.4, 1, 2 km | 299 | stock | nothing (draw distance shorter than the camera distance) |
| near-dd1500 | T at 0.3, 0.6, 1 km | 1500 | stock | 0.3 and 0.6 km. First proof the generated DFFs render |
| far3000-stockfog | T at 0.6, 1.5, 2.5 km | 5000 | 3000 | 1.5 and 2.5 km not drawn (wholly outside the box) |
| ctl-true-dd5000-far3000 | T at 0.3, 0.6 km | 5000 | 3000 | both |
| ctl-edge-dd1500 | E at 0.3, 0.6 km | 1500 | stock | both |
| edge-extent-1.5 | E at 0.3, 0.6, 1, 1.5 km | 5000 | 3000 | all four, including the two outside the box |
| far3000-edge | E at 0.6, 1.5, 2.5 km | 5000 | 3000 | nothing: every part of the mesh was outside the box |
| edge-2.5-far6000 | same | 8000 | 6000 | nothing, so it was not the far clip |
| edge-30km-far32000 | E at 5, 10, 20, 30 km, bounds stretched to the object position | 40000 | 32000 | 5, 10 and 20 km; then a fault on the city view |

T = one object per marker at its true position. E = one object anchored at
(2900, -1700), just inside the box, whose mesh holds all the markers.

### What decides whether an object is drawn

- The bounding rectangle (from the collision bounds we write) must overlap the box.
  An object placed inside the box whose mesh and bounds are wholly outside is not
  drawn; an object whose bounds merely straddle the edge is drawn in full, however
  far its mesh reaches. This matches the reading of the reverse-engineered source in
  the research notes (bounds are clamped into the edge sectors; no overlap, no sector).
- The collision bounds do not have to match the mesh. Stretching them to include the
  object's own position was enough.
- A wholly outside object (variant T beyond the edge) is never drawn.
- Draw distance must exceed the distance to the camera, as usual. 40000 works.
- The far clip comes from timecyc.dat and 32000 is accepted.

### Consequences for the design

- Ring tiles need no limit adjuster and no world-size patch for rendering. Each ring
  tile is placed at a point just inside the box edge with its mesh offset outward and
  its bounds covering that point.
- The far clip is global, so a long far clip also applies to the core map. On the stock
  map at 6000 the far city shows holes where the stock low-detail models stop, and at
  32000 the game faulted when the camera faced the city (0x553969, null read while
  drawing; probably one of the visible-object lists overflowing). A generated map has
  far fewer objects, but preflight should treat far clip times object density as a
  budget, and the fault needs reproducing on an empty world.
- Fog decides how visible the ring is. With the stock fog start (about 100) and a
  32000 far clip, 10 km is clearly visible, 20 km faint, 30 km not seen.
- The sea outside the box is not drawn to the horizon; it ends in a visible slab edge.
  Spike 2 (hidden ocean) should look at this.

### Fog and the practical reach (far clip 32000, markers at 5 to 30 km)

| Label | timecyc fog start | Seen |
|---|---|---|
| edge-30km-far32000 | stock (about 100) | 5, 10, 20 km clear; 30 km not seen |
| edge-30km-fog1 | 1 | same as stock |
| edge-30km-fog16000 | 16000 | everything much fainter: 10 km is a bare outline, nearby docks hazed |

- The fog start column does not push fog away when raised; larger values gave more
  haze. Keep it at stock-like small values.
- The far clip is a 16-bit value, so 32767 is the ceiling. A marker centred at 30 km
  was never seen. Treat about 20 km as the practical visible reach of ring geometry;
  beyond that the panorama has to carry the view. This affects the `ring_km` values
  in the golden recipes (25 and 30).
- Haze toward the far clip is not a defect for scenery: distant ridges fading into
  the sky colour is what the real thing looks like.

### Not looked at yet

- Depth precision (z-fighting) at range, flicker and popping while moving, frame time.
- Vertex colours come out washed towards white; the red, yellow and green of the
  markers are barely distinguishable. Probably lighting on top of prelit colours.

## Still to do

- Fix the washed-out vertex colours.
- Repeat on an empty world once the minimal gta.dat exists, including the far clip
  32000 fault.
- A person in the game to judge popping and flicker while moving.
