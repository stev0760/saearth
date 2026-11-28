# Weather profiles and the climate grid

What weather a map has: the named profiles the app offers, and which one a place gets by
default from its climate. Read by `saearth.model.weather` (the engine finds this folder
through `SAEARTH_WEATHER_DIR`, else as `data/weather` of the source checkout). The
recipe setting, its reader and the engine functions are described there; the choice of
the climate grid is `docs/decisions/0012-weather-climate-grid.md`.

## profiles.txt

UTF-8 text. `#` starts a comment outside quotes; values with spaces are quoted.

    profile <id> label="..." [sunny=N] [cloudy=N] [rain=N] [fog=N] [storm=N] [sandstorm=N] [note="..."]
    coast_km <km>
    climate <Koeppen-Geiger class> <profile> [coast=<profile>]
    land_search_km <km>
    highland_m <m>
    fallback <largest |latitude|> <profile>

- `profile`: the shares are relative weights (scaled to sum to 1; a kind left out is 0).
  `storm` is a thunderstorm; `sandstorm` suits dry places only. Profiles are shown in
  file order. The id `custom` is reserved for a mix the user sets by hand.
- `climate`: the profile a place of that class gets; with `coast=`, the profile used
  instead when the open sea is within `coast_km` of the place (the grid's sea cells;
  lakes count as land in the grid). Every class of the legend needs a line.
- When the place's own grid cell is sea (a harbour town, a small island), the nearest
  land cell within `land_search_km` is used. With no land that near, the `fallback`
  lines decide by latitude (first match), and a place at or above `highland_m` metres
  (when its elevation is known) gets `northern`. This estimate is rough: it knows
  nothing of ocean currents, monsoons or rain shadows.

A new region or profile is a new line here, no code. GTA first, not realism: every
profile keeps plenty of sunny days, as the stock game does.

## The climate grid (third-party data, CC BY 4.0)

`koppen-geiger-1991-2020-0p1.tif` and `koppen-geiger-legend.txt` are, unmodified,
`1991_2020/koppen_geiger_0p1.tif` and `legend.txt` from the archive
`koppen_geiger_tif.zip` (figshare file 61012822, SHA-256 of the archive
`bb84453d4541f1a0bc5a804ead83f483c19ce70f16a5197f6d3a7b6a63e65562`) of:

> Beck, H.E., T.R. McVicar, N. Vergopolan, A. Berg, N.J. Lutsko, A. Dufour, Z. Zeng,
> X. Jiang, A.I.J.M. van Dijk, D.G. Miralles. High-resolution (1 km) Koeppen-Geiger maps
> for 1901-2099 based on constrained CMIP6 projections. Scientific Data 10, 724 (2023).
> https://doi.org/10.1038/s41597-023-02549-6 . Data: https://doi.org/10.6084/m9.figshare.21789074
> (version 2).

Licence: Creative Commons Attribution 4.0 International (CC BY 4.0),
https://creativecommons.org/licenses/by/4.0/ , as stated on the figshare record the
files were downloaded from (2026-11-26). The grid is the 1991-2020 period at 0.1 degree
(3600 x 1800 cells, one byte per cell: 1 to 30 the classes of the legend, 0 the sea),
SHA-256 `59b749fe6711e72c720ff903044eb0efb4373524ee434740ed7384a0284c155b`. The engine
reads it as is; the app shows the credit line under the weather choice.
