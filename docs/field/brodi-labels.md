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
`rule` (Dīvi's analyses, good but not checked), with the values Dīvi measured.

Categories (their ids never change): 1 tree, 2 building (things); 3 road, 4 paved, 5 water,
6 cropland, 7 grass, 8 shrub, 9 bare soil, 10 green roof, 11 other tall (areas). Dīvi does not
tell crops from grass, so its tiles are not labelled for cropland.

## Splits and the test set

- **Test:** tiles whose centre lies in the *areas you checked in full by hand*: a KML, KMZ,
  shapefile or GeoJSON of the places where you corrected every tree, building and area in
  Dīvi's editors. They decide whether a model is good enough and are never trained on. The
  BrODi plan aims at about 20 ha of them, over several kinds of site.
- **Validation:** one block of 4 x 4 tiles in ten, kept together, so a tree is not seen in
  training next door.
- **Training:** the rest.

## Licence

Each tile carries its licence: **private** (the default: for your own use, not to share),
**shared with Dīvi for training BrODi** (commercial use allowed: BrODi is a paid model, with its
smallest size free), or **CC BY 4.0**. `divi labels check <folder>` checks a labels folder
(categories, licences, splits, outlines within their tiles) and says which tiles may be shared.
