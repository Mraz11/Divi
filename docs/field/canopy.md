# Canopy height, cover and tree tops

After "Make maps" (Standard or Detailed), Dīvi turns the surface model into canopy numbers.
`avispria canopy <results folder>` does the same for any earlier result.

## What it makes (in `results/canopy/`)

| File | What it is |
|---|---|
| `chm.tif` | Canopy height model: height above the ground in metres, 0.5 m cells, same coordinates as the DSM. Opens in QGIS. |
| `chm_preview.png` | A quick look: brown = open ground and gaps, greens = low to tall canopy. |
| `crowns.geojson` | One outline per tree crown (longitude/latitude), with its height, area, width, colour and flags. Opens in QGIS. |
| `crowns.csv` | The same per crown as a table: id, position, height, area, diameter, share not green, CIE L\*a\*b\* colour, structure, dieback. |
| `canopy_summary.json` | The numbers below, with the settings used. Also copied into `avispria_provenance.json`. |

The numbers: canopy cover (share of the area with trees 2 m and taller), gaps and open ground,
canopy height (median and 95th percentile), tree tops found (local height maxima: a rough crown
count), and how much of the area the ground was seen in.

## How it works, and its limits

- **Canopy height = surface (DSM) minus ground (DTM).** Photos see the ground only where the canopy
  is open; under a closed canopy the ground is spanned from the open ground around it. The summary
  says in what share of the area the ground was seen (warning CH001 below 10%).
- **The ground model** comes from the engine (the Standard preset asks for it), checked against the
  canopy. Inside a wide stand with no gap the engine takes the treetops for the ground, and canopy
  heights there come out near 0 m (the forest then looks like grass). Dīvi finds the canopy from
  its texture alone (leaves are rough within 2.5 m, ground and roofs are smooth), finds where the
  ground was really seen (smooth, low, open ground and deep gaps in the leaves) and spans the
  ground under the canopy as the smoothest surface meeting it. Where the engine's ground lies more
  than about a metre above that, it is replaced (warning CH005 says how much). The share of the
  area where the ground was seen is measured the same way, so a ground lying on the canopy can no
  longer pass for "seen". Without an engine ground, Dīvi's own is used (warning CH002).
- **Far from the open ground** the spanned ground assumes flat or evenly sloping land: right under
  most plantations and lowland forests, wrong under a forested hill. When much of the canopy is
  more than 50 m from seen ground, warning CH006 says so: measure a few trees in the field, or give
  a ground model (LiDAR, survey points, or a bare-earth model such as FABDEM; Copernicus GLO-30
  and SRTM are surface models and include much of the canopy).
- **Beyond the photos** the engine stretches its surface model out in streaks; only the area the
  orthophoto covers is analysed.
- **Water** is at ground level: the 3D model over water is guesswork, so canopy height there is 0.
- **Tall but not green.** Roofs, vehicles and dry or leafless crowns are tall but not green. An
  excess-green index from the orthophoto's colours keeps them out of the canopy figures. This is an
  RGB proxy, not a plant-health or species measure: it cannot tell a green roof from a crown.
- **The rim of the map** (5 m) is left out: few photos see it. Smeared, stretched patches at the edge
  of the orthophoto mean the surface there is unreliable too; check the preview against it.
- **Validate.** Measure a few trees in the field (height, crown width) before using the numbers in a
  study.

## Crowns and dieback candidates

- **Crowns**: tree tops are the highest points of the canopy height model within a window that
  grows with tree height; each crown is then grown down from its top to its edge (a marker
  watershed). Neighbouring crowns of the same height can merge, and big crowns with several
  leaders can split: check a sample against the orthophoto.
- **Dieback candidate**: more than half of the crown is not green. Dead, leafless or yellow-brown
  crowns show up; so do flowering or naturally reddish crowns. These are *candidates* for a ground
  visit, not a diagnosis. RGB sees only visible symptoms, never stress before symptoms.
- **Structures**: roofs, tanks and vehicles are tall and not green too. Surfaces that are flat
  and not green are marked as structures and left out.
- **Sun**: crown colour is only comparable in good light. Below 25 degrees of sun the summary
  warns (CH003). The Plan screen shows the day's good-light window (sun 35 degrees or higher).

## Change over time

Fly the same plan again (same height, same overlap, similar light and season) and compare the two
`chm.tif` files: height growth, new gaps, crown loss.
