# Training data for BrODi

BrODi is Dīvi's own mapping model (trees, buildings, roads, water and the other areas). It learns
from labelled tiles, and the best labels come from Dīvi's users' own sites: Dīvi's results with
every correction made in its editors. **Export → Training data for BrODi** (or `divi labels
export <maps folder>`) writes them; nothing leaves the computer.

## What is written

In `brodi_labels/` inside the maps folder, the orthophoto cut into tiles of 512 x 512 pixels at
10 cm (51.2 m a side; tiles with less than half a picture are left out):

| File | Holds |
|---|---|
| `images/<site>_rRRR_cCCC.jpg` | The colours (JPEG, quality 95) |
| `height/....png` | Height above the ground in centimetres (16-bit; 65535 = not known), from Dīvi's canopy height model, made on a 50 cm grid |
| `semantic/....png` | The areas as BrODi's category ids (8-bit; 0 = nothing said), from the land cover, roads from the road outlines |
| `train.json`, `val.json`, `test.json` | COCO JSON: the tiles, and their trees (crown outline and top) and buildings |
| `README.txt` | The counts, the licence and the checks |

One label format only: COCO JSON, readable by CVAT, Label Studio and pycocotools. A `divi`
object on each tile says where it lies (CRS, transform, pixel size), its height and area files,
the classes it is labelled for, which a person checked, its licence and its split; on each tree
or building, `source` is `hand` (added, moved or given values by hand, or in a checked area) or
`rule` (Dīvi's analyses, good but not checked), with the values Dīvi measured (`height_m`,
`height_measured` when measured in the field, `crown_diameter_m`, `dbh_cm`, `species`).

Categories (their ids never change): 1 tree, 2 building (things); 3 road, 4 paved, 5 water,
6 cropland, 7 grass, 8 shrub, 9 bare soil, 10 green roof, 11 other tall (areas). Dīvi does not
tell crops from grass, so its tiles are not labelled for cropland.

## The blocks you check in full

Give the file of your blocks once, before checking: **Analyse → Areas you check in full (for
BrODi)**, or `divi labels areas <maps folder> blocks.kml`. Dīvi keeps them with the maps
(`results/edits/checked_areas.geojson`, each polygon a block of its own) and draws them as
dashed white outlines on every editor map, so you can see where everything must be corrected.
The training data and the score use them when no other file is given (`--forget` or **Forget
them** drops them).

## Splits and the test set

- **Test:** whole tiles laid over each of the *areas you checked in full by hand* (a KML, KMZ,
  shapefile or GeoJSON of the blocks where you corrected every tree, building and area in
  Dīvi's editors): as many as fit, evenly spread, overlapping by at most a quarter of a tile (a
  150 m block gets 3 x 3, named `<site>_bBB_tTT`). A block narrower than a tile (51.2 m) gives
  none. Tiles of the grid that touch a block are left out of training, so nothing checked is
  trained on and no test tile holds ground nobody checked. They decide whether a model is good
  enough. The BrODi plan aims at about 20 ha of them, over several kinds of site.
- **Validation:** one block of 4 x 4 tiles in ten, kept together, so a tree is not seen in
  training next door.
- **Training:** the rest.

## Licence

Each tile carries its licence: **private** (the default: for your own use, not to share),
**shared with Dīvi for training BrODi** (commercial use allowed: BrODi is a paid model, with its
smallest size free), or **CC BY 4.0**. `divi labels check <folder>` checks a labels folder
(categories, licences, splits, outlines within their tiles) and says which tiles may be shared.

## Scoring Dīvi's own analysis

**Score the automatic analysis** on the same card (or `divi labels score <maps folder>
--reference checked_areas.kml`) compares what Dīvi's rules found with what you corrected, in the
areas you checked in full. It is the baseline BrODi must beat, and an accuracy assessment of the
maps for a report or a paper. It writes `scores.json` and `scores.md` (tables) beside the labels.

| Scored | How |
|---|---|
| Tree tops | A top found is right when a corrected tree's top is within 1.5 m (closest pairs first, each top once): right, wrong, missed; precision, recall, F1. Heights against those measured in the field: mean error and bias |
| Crowns | Only with a file of crowns you drew by hand (`--crowns`; draw **every** crown in the checked areas, in QGIS for example): a crown found is right when it overlaps a drawn one by half of their joint area (IoU 0.5) |
| Areas | Cell by cell, the land cover before your corrections against after them, as BrODi's categories: per class the IoU, the user's and the producer's accuracy; overall accuracy and mean IoU. Roads are not scored (they are outlines) |

A score is only as good as the checking: everything wrong inside the checked areas must be
corrected, and the corrections applied (**Apply the corrections** runs the analysis again). The
land cover before the corrections is kept by the analysis from this version on, so after
painting areas run the analysis once more before scoring. Class limits you set by hand count as
part of the rules. Inside an area nobody corrected anything, the score is perfect by
construction: Dīvi says so.

## Checking a training set's sources

BrODi's larger sizes are paid, so everything it learns from must allow commercial use.
`divi labels sources SOURCES.csv [EXPORTS_FOLDER ...] --credits ATTRIBUTION.md` judges each
source (not legal advice; recheck each source's terms before training):

- **allowed**: attribution licences (CC BY 4.0, Etalab 2.0, CC0) and tiles shared as `brodi`;
- **check**: share-alike licences (CC BY-SA, ODbL: their terms may reach a model trained on
  them) and anything not recognised: a lawyer decides;
- **refused**: non-commercial and research-only licences, and `private` tiles. The command
  fails while any is listed.

The CSV has the columns `source, licence, items, credit`. Known datasets are judged by their
published licence whatever the row says. OAM-TCD is published in three parts by licence:
`restor/tcd` (CC BY 4.0, about nine tenths: allowed), `restor/tcd-nc` (CC BY-NC 4.0: refused)
and `restor/tcd-sa` (CC BY-SA 4.0: check). The models published with OAM-TCD were trained on the
first two together, so their weights are not a starting point either. A folder is searched for
Dīvi label exports, and each export counts its tiles by licence. `--credits` writes the credits
the attribution licences ask for, for the model's documentation.
