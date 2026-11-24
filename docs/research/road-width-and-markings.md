# Open issue: lane spacing, road widths and road markings

Date: 2026-11-24. Status: noted, not fixed. Raised by the owner from the traffic-light
pictures (`docs/spikes/08-traffic-lights.md`).

## What was seen

Traffic on narrow streets drives with its outer wheels off the road. The cars look
spaced too far apart across the carriageway.

## Likely cause (not yet measured)

The game places lanes at a fixed spacing either side of the path centre line. The
spacing is believed to be about 5 m per lane and is not stored in the path files; the
only width field in a path file is the central reservation, which can only push lanes
further apart. Our roads are drawn at their real mapped or class-default width, about
6 m for a two-way residential street, which is narrower than two game lanes.

To confirm: measure the offset of stock traffic from stock path nodes, or find the
constant in the executable (needs Ghidra).

## Options

1. Minimum drawn width for vehicle roads, sized to fit the game's lanes (roughly 8 m
   for one lane each way). Simple, loses realism on back streets, and makes dense old
   street grids eat into the building plots beside them.
2. Change the lane spacing in memory from the runtime plugin. Keeps true widths.
   Needs the constant and every place it is used to be found first. Allowed under
   decision 0006 (the exe is not modified on disk or shipped).
3. Both: a per-map lane spacing set by the plugin, with the road width rule derived
   from it.

## Why this gets harder outside North America

- The owner's Brick Island Stories project had the same problem in a stronger form:
  narrower vehicles and narrower streets, which needed source changes to the engine
  there. We use stock vehicles, so we are less constrained, but the mismatch is the
  same kind.
- European and older street layouts are narrower than US ones: single-track lanes
  with passing places, one-lane two-way streets, streets with parked cars taking a
  lane. A fixed minimum width will distort those places badly. Option 2 or 3 is
  probably required before such a place can look right.
- Left-hand traffic has not been tested at all (path direction, signal placement,
  which kerb furniture stands on).
- Stock vehicles are US-sized; nothing here changes that.

## Road markings

Not started. Roads are flat vertex colour with no texture, so there is nowhere to put
markings yet. When road textures are done:

- read how BeamNG.Earth draws markings (centre lines, edge lines, stop lines,
  crossings) in `local/reference/` and add it to `beamng-earth-notes.md`;
- markings depend on region (yellow centre lines in the US, white in most of Europe)
  and on lane counts, so they belong with the regional presets;
- stop lines should sit where signalled traffic actually stops, which is currently
  about 15 m back from the junction centre (see spike 8).
