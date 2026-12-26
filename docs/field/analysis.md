# What Dīvi measures: one engine for forest, farm, town and water

After "Make maps", Dīvi analyses the results for what you chose: **What do you want to
analyse?** on Check my photos (the first screen after the flight), or under *Run the analyses
again* on Analyse. Tick any of Forest and trees, Farm and fields, Town, Rivers and water: one
survey can be analysed for all four at once. On the command line: `divi analyse <results>
--profile farm+water` (any of forest, farm, urban, water, joined by +). The flight does not
depend on it; the flight type on the Plan screen (flat map, 3D model) does change the flight.

With several kinds, each adds its analyses and its page; the limits keep the finest detail any
of them needs (the lowest heights, the widest ground window), and grey ground is bare soil only
for a farm without a town.

## How it works

Every profile uses the same five layers, computed on a 0.5 m grid:

| Layer | From | Tells apart |
|---|---|---|
| Height above ground | surface model minus ground model | ground, low objects, raised (trees, roofs) |
| Roughness (height spread about a plane within 1.5 m) | surface model | roofs, even pitched ones, and paving (smooth) from leaves (rough) |
| Greenness (excess green) | orthophoto | plants from everything else |
| Colour (CIE L\*a\*b\*) | orthophoto | grey paving, brown soil and pale sand, roofs from leaves in shade |
| Colour texture (chromaticity spread within 2.5 m) | orthophoto | water (uniform) from grass, soil and crowns |
| Shadow, predicted | 3D model and the sun at photo time | dark because of shade, not because of what it is |

The shadow layer is computed, not guessed: the sun's position at the time of the photos is known,
so every cell that something taller blocks from the sun is marked before colours are judged.

## Land cover classes (`analysis/landcover.tif`)

| Code | Class | Rule |
|---|---|---|
| 1 | paved (roads, yards) | ground level, grey; on a farm only within 10 m of a building (yards, lanes) |
| 2 | bare soil | ground level, warm brown, or pale and a little warm (sand); on a farm also grey ground away from buildings (ploughed, harvested and fallow fields, often grey alluvial soil) |
| 3 | grass, crops, low plants | ground level, green |
| 4 | water | uniform colour (olive, brown or blue), not grey, not light warm soil, at least 100 m2, not standing above the ground around it; at any height (the 3D model over water is guesswork). Also: ground level, dark, smooth, bluish, not in shadow |
| 5 | low objects (cars, walls) | 0.5-2.5 m, not green |
| 6 | shrubs | 0.5-2.5 m, green |
| 7 | tree canopy | raised, green |
| 8 | buildings (roofs) | raised, smooth, not green, closed into blocks of at least 12 m2; not long and narrow (a road on an embankment or bridge, a wall), not crossing water between paving (a bridge), not dark olive or nearly black (leaves in shade) |
| 9 | rooftop vegetation | green on a roof, away from its rim |
| 10 | other tall (dead crowns, masts) | raised, not green, not a building |
| 11 | ground (colour unknown) | without an orthophoto |

Limits (0.5 and 2.5 m in town) differ per profile: see `src/avispria/core/profiles.py`.

**On a farm** Dīvi makes no town measures: no roads or street trees (field ridges look like
tracks), no street shade and no 3-30-300 checks; they are not on the Analyse screen at all.
Instead a farm gets **Fields and crops** (first on the Analyse screen): the whole farm's shares
of green crop, crop in flower, bare or ploughed soil, water and trees, and the crop height (its
median and its top, the 90th percentile), with no field drawn; and each field once you draw
them. Crops are one class in the land cover: Dīvi does not tell one crop from another from
colour alone.

## Fields one by one (farm)

Draw the fields on the map of the **Fields and crops** page (polygon or square tool; **Remove**
and a click takes one away; undo and redo as for any correction), or add the fields of a file
there (QGIS, Google Earth, traced from a mouza map; KML, KMZ, GeoJSON or shapefile), then
**Apply**. On the command line: `divi fields <maps> --drawn fields.kml` (puts the file's fields
in place of those drawn) and `--forget`. Dīvi keeps them with the corrections
(`results/edits/fields.json`) and, every time the analysis runs, writes what each field holds:
`analysis/fields.geojson` (shown on the Fields map) and `analysis/fields.csv`, one row a field.

| Column | Meaning |
|---|---|
| `area_m2` | the field as drawn |
| `state` | green crop, crop in flower, bare or ploughed, flooded, or mixed (by colour alone: 60 % of the field, or 30 % in flower) |
| `green_pct`, `flowering_pct`, `bare_pct`, `water_pct` | shares of the field; in flower = yellow (mustard and the like) |
| `trees_pct` | tree canopy, roofs and other tall things inside the field |
| `crop_height_m` | median height above ground of its plants; rough below 0.3 m (the height model's noise) |
| `crop_top_m` | the top of the crop: the 90th percentile of its plants' height |
| `height_from` | what the crop height was measured from: `bare soil`, `water` or `ground` (below) |
| `over_water` | the field is 30 % or more under water (a paddy): its crop heights are above the water, not the soil |
| `weak_pct` | share of the field in weak patches |

**What the crop height is measured from.** A closed crop hides its soil, so the ground model lies
on the crop's top and the crop looks too short, often near zero. Best floor first:

1. **Bare soil**: the surface model of a flight over the same farm before planting or after
   harvest (Fields page, "Bare soil for the crop height", or `divi fields MAPS --bare-soil
   dsm.tif`). It is copied onto this flight's grid (`reference/bare_soil.tif`) and lined up in
   height on roads and roofs outside the fields (bare ground outside them if there are too few):
   the median difference there is the shift, and 1.96 times its robust spread the level of
   detection. Crop heights below it cannot be told from noise. Fly both flights with the same
   plan and, if you can, the same ground points.
2. **Water**: a field with open water (at least 20 cells and 5 % of it) is measured above its
   water's surface: a flooded paddy's crop above the water, not the mud below.
3. **Ground**: the ground model, as before; fine for a young crop with soil showing.

**Weak patches** (`analysis/weak_patches.geojson`, dashed orange on the Fields map): places in a
field clearly *thinner* (plant cover 30 points below the field's own) or *lower* (crop under
half the field's own height, where that is at least 0.3 m) than the rest of that same field,
read in blocks of 5 m; at least two blocks together (50 m2). Each has its field, size and why.
They say where to walk, not what is wrong: waterlogging, a poor sowing, pests, a different
crop or a late planting all look alike from above. Bare and flooded fields have none.

Dīvi does not find the fields itself. Outlining them from the orthophoto was tried (the ridges
between plots as thin straight lines): it worked on clean ploughed plots, but over a whole 35 ha
survey only 12 of 527 outlines followed their ridges. Field boundaries, and which crop a field
holds, are tasks for a trained model (BrODi), from fields you draw and label.
`analysis/confidence.tif` (0-100) shows how sure each cell is: lower in shadow, in low sun, where
the ground was estimated, close to a height limit, and for green lying flat on a roof.

## A town, whole and zone by zone (town)

A town gets **Town and zones** (first on the Analyse screen): the whole map's tree canopy, all
green (grass, shrubs, trees, green roofs), sealed surface (paving and roofs; green roofs count as
green, not sealed) and buildings (share under roofs, median height), and whether the tree canopy
reaches the 30 % of the 3-30-300 rule. Draw zones (wards, campus blocks, a neighbourhood's
streets) on its map, or add a file of them, then **Apply**: each zone gets the same numbers,
`analysis/zones.csv` (one row a zone: `canopy_pct`, `green_pct`, `sealed_pct`, `buildings_pct`,
`water_pct`, `bare_pct`, `building_height_m`, `tree_height_m`, `meets_30`) and
`analysis/zones.geojson`. On the command line: `divi zones <maps> --drawn zones.kml`, `--forget`.

**Places to plant** (light green on the Town map; `analysis/places_to_plant.csv`, one row a place
with longitude and latitude, best first): open ground (bare soil, grass, or paving, which needs
a pit) off the road and 5 m in from the map's edge, at least 3 m from a wall and 5 m from tree canopy, with open ground all
round the trunk, the places at least 8 m apart (at most 2000). Ranked: hot surfaces first (the
heat rank, when made), then by a road (within 10 m: street trees), then near a building (within
15 m); paving counts a little against. Each zone counts its places (`places_to_plant`).

When the flight day is known (from the photos), places are ranked by **the shade a tree there
would give** instead of "by a road" and "near a building": for each hour from 12:00 to 15:00, the
street and wall (ground within 3 m of a building) still in the sun, as the surface model shades
it now, under the shadow of a grown tree (crown 3 m in radius, centred 6 m up), which falls away
from the sun. Summed in square metre hours (`shade_m2h`): a place with 60 would shade 60 m² of
sunny street or wall for an hour. A tree whose shadow would fall on a street already shaded by
buildings or trees gets nothing for it. A young tree shades less and nearer.

A list to walk with, not a design: pipes, cables, overhead lines, sight lines at junctions and
ownership are not on the maps.

## Rivers, canals and ponds (water)

A river or pond survey gets **Rivers and water bodies** (first on the Analyse screen; no street
shade or 3-30-300). Each water body of at least 50 m2 of open water is found by itself, with
what it holds: low green inside it (floating plants such as water hyacinth, or grass on a low
char: colour and height cannot tell them apart), bare chars and sandbars, and islands. A *river
or canal* crosses the map's edge on two sides or is at least five times longer than wide; the
rest are *ponds or lakes*. `analysis/water_bodies.csv`, one row a body:

| Column | Meaning |
|---|---|
| `water_m2`, `floating_m2`, `floating_pct` | open water; floating plants, and their share of the water surface |
| `char_m2`, `island_m2` | bare chars and sandbars; other land inside (trees, houses) |
| `shoreline_m` | the banks (the map's edge is not a shore) |
| `width_m` | rivers and canals: the mean equivalent width, area over half the shoreline (chars and side channels bias it) |
| `width_median_m`, `width_p10_m`, `width_p90_m`, `stations` | rivers and canals: measured across, bank to bank, at stations every 20 m along the middle of the river; the median, the narrows (10th percentile) and the wide reaches (90th) |
| `trees_10_pct`, `green_30_pct`, `built_30_pct` | tree canopy within 10 m of the shore; all green, and buildings and paving, within 30 m |

**Widths across the river** (`analysis/river_widths.geojson`, dashed white lines on the map, in
longitude and latitude): the middle line of each river is the ridge of the distance to its banks;
every 20 m along it a line is drawn at right angles to the middle line there and walked to both
banks. Chars and islands count as river (bank to bank). A line that runs off the map or into no
data is dropped, so a river cut by the map's edge has no width at the edge.

**Grey water.** Turbid water is found by how uniform its colour is; grey water (silt-laden, or
an overcast sky reflected) looks like asphalt. It is told apart by the 3D model's failure over
it: water gives the matching nothing to hold, so the engine stretches a smooth (under 5 mm
within 1.5 m), level (within 0.3 m) sheet across from the banks, where asphalt is matched like
any surface and keeps its small roughness. Set on test data; not yet on a real grey river.
Glare and grey water over a matched surface can still be missed: correct them with the land
cover brush, then apply.

**Water level** (`level_m`, `level_spread_m` in `water_bodies.csv`; the summary's
`levels_date` is the flight day): the water itself cannot be measured (the moving, mirror-like
surface gives the matching nothing to hold), but the open bank beside it can, and where it meets
the water it is at the water's level. So the level is the median height of the bare soil, grass
or paving within 0.6 m of the water; trees, buildings and reeds over the edge are left out (no
open bank: no level). On steep banks it reads a little high. It is in the drone's height
reference, off by a metre or more between flights: a stamp for this flight, not a gauge. Compare
two flights with **Compare with an earlier flight**, which lines them up first: each body's level
is read off its own bank in each flight and the change counts only beyond the level of detection
(the report lists it).

Not measured: depth (photogrammetry does not see through water).

## Change since an earlier flight

Analyse screen, Tools, **Compare with an earlier flight** (or `divi change MAPS EARLIER`): both
flights must be made into maps and analysed. Two flights never line up exactly (consumer GNSS:
a metre or more across, as much in height), so subtracting them as they are shows the error,
not the change. Dīvi:

1. lines them up on what did not change: road and roof in both land covers (bare ground and grass
   in both when there are too few, 500 cells at least). The earlier surface is moved by whole
   cells, up to 3 m each way, to where the difference there is least spread, then by the median
   height difference;
2. takes the spread left there (NMAD, a robust standard deviation) times 1.96 as the level of
   detection on smooth ground, and widens it cell by cell where either surface is rougher than
   that ground (the spread of heights about a plane fitted in 1.5 m: leaf and gap in a crown, the
   edge of a steep bank), as M3C2 widens it by the local roughness of the point clouds. Smaller
   differences are not counted (95 %). The map `analysis/change/lod.tif` (layer "Smallest height
   change that counts, by place") shows it;
3. writes `analysis/change/height_change.tif` (now minus then, m, blank within the noise; the map
   layer "Height change since the earlier flight", coloured alike up and down) and `change.tif`
   (1 higher, 2 lower), with the areas and volumes raised and lowered, and what turned into what:
   water to land, land to water, trees lost (and lower), trees gained.

**Colours.** The same field looks different on two days (the sun's height, haze, the camera's
exposure and white balance), so a colour index on each flight as it is changes with the light as
much as with the plants. The earlier orthophoto is moved as the heights were, then its colours are
matched to this flight's on the same unchanging ground: a straight line per band, earlier to now,
fitted again without the worst-fitting tenth (relative radiometric normalisation on
pseudo-invariant features; the gains, offsets and fit in the summary's `change.colour.match`).
Then the plants' green chromatic coordinate (green over the sum of the bands, in percentage
points) is compared; its spread on the unchanging ground times 1.96 is the level of detection.
`analysis/change/greenness_change.tif` (the layer "Greenness change of the plants") and the area
greener and paler. A colour change, not a diagnosis: greener may be growth, weeds or a wetter soil
between the rows; paler, harvest, drought or disease alike.

So a 15 cm change on a road counts where the same change in a crown does not: leaves move
between flights. Fly both
flights with the same plan, and in the same season for crops and water levels; near the same
time of day helps the colours (the shadows fall the same way).

The report gets a section **Change since the earlier flight** (after Results) with these numbers,
a paragraph in Methods with both levels of detection, and the two change maps when they were
made. It names the earlier flight by its folder's name only, never its path on your computer.

## Objects and numbers

- **Buildings** (`buildings.geojson`): footprint, height (median over the roof), floors (height /
  3 m), roof slope (median of the roof faces: works for gables), flat or pitched, rooftop
  vegetation, and how much of it lies flat (lawn, but possibly paint or shade cloth).
- **Buildings** are drawn as roofs are: the smallest enclosing rectangle when the roof fills at
  least 75% of it, otherwise the outline with the 0.5 m steps smoothed away.
- **Roads** (`roads.geojson`, every profile: forests have roads and tracks too): paved pieces at
  least 3 times longer than wide, 2-40 m wide; width from the distance to the edge, length = area
  / width. Wide paved areas are yards and car parks. A road raised on an embankment or a bridge
  is paved, not a building.
- **Water** (`water.geojson`): one outline per pond, tank, canal or stream (at least 25 m2), with
  its area, width, length and kind (a canal, stream or river when at least 5 times longer than
  wide).
- **Bare land** (`bare_land.geojson`): bare soil and sand (at least 25 m2), with its area.
- **Street trees**: crowns within 8 m of a road (`on_street` in `canopy/crowns.csv`), their spacing
  along the road and the planting gaps (a spacing over 1.5 times the usual one).
- **Green numbers**: tree canopy, all green, sealed surfaces, rooftop green; the "30" of the
  3-30-300 rule (30% canopy) and the "300" (buildings within 300 m of a green space of at least
  0.5 ha, inside the map); street shade from trees at 14:00 on the flight day.

## Checking it

Before using the numbers in a study, check a sample:

- 50-100 random points against the orthophoto, giving an error matrix per class;
- building heights against counted floors;
- street trees counted along two or three streets.

The synthetic test town in `tests/cityscene.py` gets 98-99% of cells right. A real town is
harder: shadows, glass, tin roofs and trees over roads all lower the accuracy.

**Positions and heights against checkpoints** (Analyse screen, Tools, "Check against points
measured on the ground", or `divi accuracy MAPS checkpoints.csv`). Measure 20 or more points with
an RTK GNSS or a total station, on open, hard, flat ground, spread over the map and not used to
make it. The CSV: `name, latitude, longitude, height`, and `map_lat, map_lon` where you read the
point's target off the orthophoto (in QGIS) to check positions too. Dīvi reports, as the ASPRS
Positional Accuracy Standards (2023) and the NSSDA ask:

- vertically: RMSEz, the 95 % accuracy (1.96 x RMSEz), the mean error and the spread about it.
  A mean error well away from zero is most often a different height reference (ellipsoid
  against geoid, or heights above takeoff) rather than a poor map: Dīvi says so;
- horizontally: RMSE east, north and radial, and the 95 % accuracy (1.7308 x RMSEr, which assumes
  the errors east and north are alike).

Each point's errors are in `analysis/accuracy/checkpoints.csv`; the report gets a section
"Accuracy against points measured on the ground". With fewer than 20 points the figures are
rough, and Dīvi says so.

## Known limits

- Glass, shiny metal roofs and water break the 3D model: heights there are unreliable. Water
  covered by floating weed looks like grass, and a very uniform field can look like water: paint
  them on the Land cover page.
- A road ramp climbing to a bridge, or a heap of grey material, can come out as a building: remove
  it on the Buildings page.
- Moving cars leave ghosts.
- Trees over a road hide it; the road may then be split in two.
- Power lines are invisible.
- A green-painted roof and a lawn on a roof look alike from above.
- In low sun almost everything is in shadow and orange: fly between mid-morning and early
  afternoon (the Plan screen shows the window).
