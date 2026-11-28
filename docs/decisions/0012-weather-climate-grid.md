# 0012: The default weather comes from a bundled Koeppen-Geiger grid (CC BY 4.0)

Date: 2026-11-26. Status: accepted (owner, 2026-11-27, after the licence review below). The owner
asked for weather variants choosable in the wizard "with some defaults picked by
algorithm based on region"; this records which data that algorithm uses and why.

## Decision

The default weather profile of a place comes from its Koeppen-Geiger climate class,
read from a world grid bundled with the engine:

- Data: Beck et al. (2023), "High-resolution (1 km) Koeppen-Geiger maps for 1901-2099
  based on constrained CMIP6 projections", Scientific Data 10, 724; figshare record
  10.6084/m9.figshare.21789074, version 2, archive `koppen_geiger_tif.zip` (file id
  61012822). We bundle one file of it, unmodified: the observed period 1991-2020 at
  0.1 degree (`1991_2020/koppen_geiger_0p1.tif`, 216,858 bytes, 3600 x 1800 one-byte
  cells, LZW-compressed GeoTIFF) and its `legend.txt`, in `data/weather/` with the
  credit and checksums in `data/weather/README.md`.
- Licence: CC BY 4.0. Checked on 2026-11-26 on the figshare record itself (its
  metadata: "CC BY 4.0", https://creativecommons.org/licenses/by/4.0/) and on the
  authors' page (gloh2o.org/koppen: "Freely use, adapt, and share these maps under CC
  BY 4.0, with attribution to Beck et al. (2023)", for commercial and non-commercial
  use). CC BY data may ship inside an MIT project: the MIT licence covers our code, the
  grid keeps its own licence, and the conditions are attribution, a link to the
  licence and saying whether it was changed (it was not). The app shows the credit
  line under every weather choice; the README carries the full citation.
- Rule (`saearth.model.weather.suggest_profile`, table in `data/weather/profiles.txt`):
  the class of the place's cell picks a profile (`climate Cfb temperate
  coast=maritime`); oceanic classes take the maritime profile when the open sea is
  within 30 km (the grid's sea cells; lakes are land in the grid). A place on a sea
  cell uses the nearest land cell within 50 km. Only where the grid has no land that
  near (open sea, very small islands) a rough estimate by latitude applies (tropical to
  23.5 degrees, mediterranean to 40, maritime to 60, northern beyond; northern at or
  above 2500 m when the elevation is given). Deterministic and offline; the grid is
  read once per process with rasterio, already a dependency.
- The wizard always writes the chosen profile and its shares into the recipe
  (`settings.weather`), so a later change of the rule or the grid never changes a map
  the user already made. A recipe without the setting gets the rule's pick for its
  centre, without elevation (so the app and the build agree).

## Alternatives considered

- **A coarser grid of the same data** (0.5 degree, 21.5 KB): smaller, but a 55 km cell
  puts many coastal towns in a sea cell, and the coast test becomes meaningless. The
  0.1 degree file is still small (217 KB).
- **The 1 km grid** (12.5 MB per period): more detail than a weather mix needs.
- **Beck et al. (2018), version 1** (figshare 6396959, also CC BY 4.0): older
  observation period (1980-2016); superseded by the 2023 maps.
- **Kottek et al. (2006) / Rubel and Kottek (2010)** (University of Veterinary Medicine
  Vienna): widely used 0.5 degree grids of older periods. Their licence terms were not
  checked for this decision, since a clearly CC BY dataset of a newer period exists.
- **No data, an estimate from latitude, elevation and distance to the coast only**: no
  licence question and no file, but it cannot tell a desert from a rain forest at the
  same latitude (Riyadh and Hanoi; Lima and Salvador) or a Mediterranean coast from an
  oceanic one. It remains only as the fallback where the grid has no land.

## Open for the owner

- The authors' page states CC BY 4.0 in its text, but its licence link points to the
  CC BY-NC 4.0 deed. The figshare record (where the file comes from) says CC BY 4.0
  with the by/4.0 link, and so does the page text; we follow that. If the owner wants
  certainty before a release, ask the authors to fix the link.
- The shares of each profile are an estimate per climate family, chosen to keep plenty
  of sunny days (GTA first); they are not measured cloud or rain days. Tuning them is a
  data change in `profiles.txt`.

## Licence review, 2026-11-27

Not legal advice. Sources were read on 2026-11-27 through a fetch tool that summarises
pages, so quotes below are as that tool reported them. Where a primary page could not be
fetched (the Nature article page redirects to a login handshake; the figshare HTML page
returns 403) the figshare API and the PubMed Central copy were used instead.

### What the primary sources say

- Figshare record, via its API (https://api.figshare.com/v2/articles/21789074): licence
  field "CC BY 4.0" with URL https://creativecommons.org/licenses/by/4.0/ . Version 2 was
  published 2026-01-14 (the version we downloaded) with the note "This dataset has been
  updated in January 2026 to correct a small calculation error." Version 1 (published
  2024-03-15, https://api.figshare.com/v2/articles/21789074/versions/1) also shows
  "CC BY 4.0". The description says "Please cite Beck et al. (2023) when using the maps in
  any publication". It has no licence note and no non-commercial wording. Not checked: a
  licence or README file inside `koppen_geiger_tif.zip` (130 MB, not re-downloaded; the
  repo README records none).
- Scientific Data paper (https://doi.org/10.1038/s41597-023-02549-6; PubMed Central copy
  https://pmc.ncbi.nlm.nih.gov/articles/PMC10593765/): "This article is licensed under a
  Creative Commons Attribution 4.0 International License." The data are said to be
  downloadable "from figshare" and from www.gloh2o.org/koppen; the code (not the data)
  "is licensed under the GNU General Public License v3.0". No non-commercial wording. The
  Nature page itself could not be fetched, so its "Data availability" text was read only in
  the PMC copy, and the paper states no separate dataset licence.
- Authors' page (https://www.gloh2o.org/koppen/, 2026-11-27): "Freely use, adapt, and
  share these maps under CC BY 4.0, with attribution to Beck et al. (2023)." and "The data
  and code are provided under the Creative Commons Attribution 4.0 International (CC BY
  4.0) license ... allowing you to freely use, adapt, and share the maps for both
  commercial and non-commercial purposes." The link labelled "CC BY 4.0" points to
  https://creativecommons.org/licenses/by-nc/4.0/ (the NonCommercial deed). So the text
  says CC BY 4.0 and commercial use allowed, twice; only the hyperlink target is wrong.
  Unchanged since 2026-11-26.
- Statement by the authors resolving the link: none found (web search; the GitHub
  repository https://github.com/hylken/Koppen-Geiger_maps shows only the GPL-3.0 code
  licence and no data licence).

### Which licence governs

CC BY 4.0 governs the files as downloaded from figshare: the record's licence field says
so for both versions, the paper is CC BY 4.0, and the authors' own text says CC BY 4.0
with commercial use allowed. That the by-nc link is a typo is an inference, since no
author statement says so. Certainty that our copy is CC BY 4.0: high. Certainty about
the authors' intent behind the link: moderate.

### Could a later, stricter statement bind copies already obtained

General principle, from the Creative Commons FAQ (https://creativecommons.org/faq/):
"CC licenses are not revocable." "Once something has been published under a CC license,
licensees may continue using it." A licensor "may stop distributing under the CC license
at any time", but "this will not affect the rights associated with any copies of your
work already in circulation", and "anyone who has access to a copy of the material may
continue to redistribute it under the CC license terms." The legal code
(https://creativecommons.org/licenses/by/4.0/legalcode.en) grants a "worldwide,
royalty-free, non-sublicensable, non-exclusive, irrevocable license" (section 2(a)(1)) and
says a licensor "may also offer the Licensed Material under separate terms or conditions"
without ending the public licence (6(c)). So a copy obtained under CC BY 4.0 stays under
it even if the authors' site later says NC; the authors could only change what they offer
from now on (for example a newer figshare version, which a refresh would have to
re-check). Exception: a licensee who breaches the conditions loses rights, so the
attribution below matters.

### What CC BY 4.0 requires of us, and whether the repo meets it

Section 3(a)(1): keep, if supplied by the licensor, creator identification, a copyright
notice, a notice referring to the licence, a notice referring to the disclaimer of
warranties and a link to the material where reasonably practicable; say if the material
was modified; say it is under CC BY 4.0 and give the licence URI. Section 3(a)(2) allows
doing so "in any reasonable manner based on the medium, means, and context".

- Authors, title, journal, DOI of paper and data: present (README, app credit line).
- Licence name and URI: present.
- Changes: the bundled file is the 0.1 degree file the authors published, extracted from
  the zip, and the README says "unmodified". The downsampling was theirs, so only a
  statement that nothing was altered is owed. If we ever make a derived file (resampled,
  clipped, reclassified), the README must say what was changed.
- Copyright notice and warranty-disclaimer notice: the record supplies neither, so none
  is required.
- Optional wording gaps: link the figshare record itself
  (https://figshare.com/articles/dataset/21789074) besides the DOI, add one sentence
  "provided as is by the authors, without warranty", and make sure release bundles carry
  the README text (or a third-party notices file) so the credit travels with the file.
  Not verified, since no release bundle exists yet.
- MIT covers our code only; anyone redistributing the grid inherits the CC BY conditions.

### Risk if left ambiguous

Low legal risk for our own use: the licence we received is clear and irrevocable. The
realistic risks are a downstream commercial user or a licence audit seeing the by-nc link
and hesitating, and a later figshare version changing terms. Mitigation: version and
checksum are pinned in `data/weather/README.md`, this note records the evidence, and a
short email asking the authors to fix the link would also give a citable statement.

### Fallbacks, verified the same way

1. Kottek et al. (2006) / Rubel and Kottek (2010), World Bank copy
   (https://datacatalog.worldbank.org/search/dataset/0042325/world-maps-of-the-k-ppen-geiger-climate-classification):
   "This dataset is licensed under Creative Commons Attribution 4.0." Observed 1976-2000
   and projected 2076-2100. Same obligations as now; commercial redistribution allowed.
   Weaker: second-hand licence statement (the authors' own site,
   https://koeppen-geiger.vu-wien.ac.at/present.htm, states no licence), older period,
   coarse grid. Small file; effort low (new reader and legend check).
2. CHELSA V2.1 climatologies (https://www.chelsa-climate.org/datasets/chelsa_climatologies):
   "Creative Commons Zero - No Rights Reserved (CC0 1.0)" (also on EnviDat). No
   conditions; redistribution in MIT software and commercial use allowed. It is climate
   data (monthly temperature, precipitation and others), not classes, so the project
   would compute Koeppen classes itself and ship a 0.1 degree result (a few hundred KB).
   The source rasters are many gigabytes, used once at build time. Effort medium (build
   script, a classifier that is a defined rule set, validation against the Beck grid).
   Not checked: terms on the download host (envicloud).
3. ERA5-derived normals under the Copernicus licence
   (https://cds.climate.copernicus.eu/licences/licence-to-use-copernicus-products):
   "This Licence is free of charge, worldwide, non-exclusive, royalty free and
   perpetual." "Access to Copernicus Products is given for any purpose in so far as it is
   lawful." Permits "reproduction; distribution; communication to the public". Credit:
   "Contains modified Copernicus Climate Change Service information [Year]". Permissive,
   commercial use fine, but a bespoke licence rather than a standard one, needs an account
   to download, and needs the same classifier as option 2; effort medium to high. Not
   preferred over CHELSA.
4. Not usable: WorldClim (https://www.worldclim.org/about.html: "Redistribution or
   commercial use is not allowed without prior permission."); Peel et al. 2007 supplement
   (article page: "licensed under the Creative Commons Attribution-NonCommercial-ShareAlike
   2.5 License"; no separate supplement licence); NOAA US normals (United States only,
   and no copyright or public-domain statement was found in the pages fetched).
5. The latitude heuristic already in the engine: no licence, no file, no effort, but it
   cannot tell desert from rain forest at one latitude or a Mediterranean from an oceanic
   coast (see Alternatives).

### Recommendation

Keep the Beck et al. (2023) file, version 2, with the attribution already in the README
plus the small wording additions above. Basis: the figshare record (both versions), the
paper and the authors' own text all say CC BY 4.0 with commercial use allowed, and that
licence cannot be withdrawn for copies already obtained. Certainty: high on the licence
of our copy, moderate that the by-nc link is a typo. Ask the authors to fix the link. If
they answer that the maps are NC, or the owner wants zero residual doubt, the named
fallback is CHELSA V2.1 (CC0) with classes computed by the project, with the heuristic as
last resort. The owner accepted the decision on 2026-11-27.
