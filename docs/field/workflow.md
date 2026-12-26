# The workflow: from an idea to a map, in order

A project is **one set-up (once)** and **seven steps**, one for each engine of Dīvi's pipeline:
Plan, Mission, Photo check, Reconstruct, Analyse, Export, Report. They fall in three phases: before the
flight, the flight, and after the flight. The top bar has Home and the three phases and marks what is
done; each screen lists only the steps of its own phase, says where it is ("After the flight, step 3 of
6") and has Back and Next buttons at the top and at the bottom. Home says the one thing to do next
(Continue) and lists your projects; the set-up has a page of its own, Set up.

```
 ONCE            1 Plan         2 Mission: send   2 Mission: fly   3 Photo check   4 Reconstruct
 sample mission  on the PC      PC + phone        phone, outside   PC              PC (ODM)
 from the phone  (what, where,  (placeholder      (compare, fly)   (copy photos,   (map or 3D
                 drone, set-    missions, then                    check overlap)  model)
                 tings, save)   send)
```

## Once: the sample mission

Dīvi copies the exact file format of your DJI Fly from one mission that DJI Fly made. In DJI Fly make a
Waypoint Flight with two points and save it (do not fly it), plug the phone in (USB debugging on), and press
**Get it from my phone** (on the Set up page, or on Send to DJI Fly). It is remembered between runs, in
`~/Divi/settings.json` (paths only, never coordinates).

## 1. Plan a flight (on the computer)

1. **What do you want to capture?** A flat map, a 3D model of an area, or a 3D model of one object.
2. **Where:** the area (numbers, a map file, or drawn on a map) or the object (a pin).
3. **Your drone** and its sample mission.
4. **Settings** for that kind (resolution, overlaps, tilt, the rings).
5. **Where to save**, then **Plan the flight**.

The results say how many missions the plan has, and what **DJI Fly should show** for each (waypoints, route
length, time).

## 2. Mission: send to DJI Fly (computer and phone)

DJI Fly cannot import missions, so a plan is put into a *placeholder mission* that DJI Fly made. A plan of N
missions needs N placeholders. The screen's checklist says how many DJI Fly has and how many more to make
(Waypoint Flight, any two points, Save). Then press Send. Originals are copied to the computer first.

## 2. Mission: fly (outside)

Open each mission in DJI Fly and compare its map with the plan's **DJI Fly should show** column. If they
differ, do not fly it (see the Fly screen: Global Speed, and `divi phone pull` then `divi inspect`).

## 3. Check my photos / 4. Make maps (on the computer)

After landing, copy the photos from the memory card to one folder (the *Check my photos* screen says
so first), check that they overlap enough, then turn them into a map or a model.

The maps are made by **OpenDroneMap (ODM)**, on this computer. The first time, *Make maps* shows
**Install the engine**: Dīvi downloads ODM's signed setup (about 245 MB, once, checked before it runs)
and installs it for you, without administrator rights. After that Dīvi runs ODM directly: WebODM does
not need to be installed or running. The photos go to `results/images` in the maps folder, ODM writes
the maps next to them, and its log is `results/task_output.txt`. A job that stopped continues where it
stopped (ODM skips the stages it finished).

**Check the camera positions first** (a switch under the presets; `divi process --cameras-first`):
the engine stops after finding where each photo was taken (a fifth to a third of the run), and Dīvi
shows how many photos were placed and which were not, how well the 3D model fits the photos and
how far it lies from the photos' GPS. A flight that did not line up (photos not placed in one
place, the photos split into separate models) is seen before the long part. *Continue: make the
maps* (or `divi resume <maps folder>`) goes on from there; the camera positions are kept.

**One map-making job at a time.** Two jobs at once share the processor (each takes about twice
as long, and a bench then measures nothing true) and add up their memory. A job that finds
another making maps on this computer (a `divi bench` in a terminal, a second Dīvi) says so and
waits until it is done; Cancel stops the waiting. The area to cut the maps by is checked before
a job starts, so hours of map-making do not end with maps that could not be cut.

**Maps made again in the same folder.** ODM skips every step whose result it finds, even when the
step before it was made again with other settings, so a folder could hold new maps from old
parts. Before each run Dīvi notes what it sends (`results/divi_engine.json`) and compares it with
the run before: the same photos and settings of a run that stopped part-way go on where it
stopped; other settings of a later step make that step and those after it again, keeping the
camera positions (`--rerun-from`); other photos, other camera settings or a finished run make
everything again (`--rerun-all`; a finished run keeps no working files to build on).

The first long step, *matching the photos and finding the camera positions*, can take an hour for
400 photos on a laptop. Dīvi shows what it is doing inside it (features found in each photo, photo
pairs matched, photos placed) and, once it can tell, the time left; any other long step shows how
long it has been running. **Cancel** stops ODM and every program it started at once, and so does
closing Dīvi: nothing keeps working unseen. If ODM was left working in a maps folder (by a Dīvi
before this version), Dīvi stops it before it starts there again. Do not end ODM's programs in the
Task Manager: use Cancel, then *Continue a job that stopped* to go on.

The dense point cloud is usually the longest step: on a 4-core laptop, about 3 hours for 400
photos at the *detailed* preset. Its program writes nothing while it works, so Dīvi counts the
depth maps it leaves, one per photo, and shows how many are made and the time left; then it
says when the maps are merged into one cloud (about an hour on that laptop) and when that cloud
is filtered. When a run
ends, *Where the time went* lists each step and how long it took (also kept in
`divi_provenance.json`). *Checking this computer* warns when the laptop runs on battery (it slows
the processor) and when the maps folder is on a hard disk: choose a folder on an SSD. No preset
makes the textured 3D model: Dīvi does not use it, and it costs time.

**Which preset?** For canopy and trees, *standard*: a medium-density point cloud whose depth
maps are refined once. On 80 photos of a forest survey (a 4-core laptop) it took 46 min where
*detailed* took 64, and canopy cover, trees, tree heights and the orthophoto stayed within the
bench's limits (below). *Detailed* makes the point cloud from larger depth maps and refines them
twice: the densest cloud, about 40% slower. The size of the depth maps mattered less than
expected there: at a quarter of the pixels the point cloud took 37 min instead of 41; refining
once instead of twice brought it to 26.
On the whole survey (419 photos, 130 ha) *standard* took 4.3 hours where *detailed* took 6.8,
and the numbers held: 6,828 tree crowns (6,906), median crown height 9.45 m (9.42), canopy 46.0
ha (45.8), the same 60 buildings. Its time: the camera positions 79 min; the point cloud 2.4
hours, nearly all of it the depth maps (2.2 hours; merging them 3 min, filtering 15 min); the
rest 34 min. ODM never makes depth maps smaller than 640 pixels across, which *standard* already
is, so a lower point-cloud quality would not be faster.

**Graphics cards.** ODM makes the depth maps on a graphics card only through CUDA, so only on an
NVIDIA card; an Intel or AMD card cannot help, and the processor makes them. ODM asks for an
NVIDIA card whenever it finds NVIDIA's driver file, card or not, so Dīvi names the cards (`divi
doctor`, the computer check, every run's `divi_provenance.json`) and decides: no NVIDIA card,
the processor from the start (`--no-gpu`); an NVIDIA card, ODM uses it. If the card gives up
(an old driver, too little memory), ODM goes back to the processor and Dīvi says so: update the
driver. On a computer with an NVIDIA card, `divi bench --try no-gpu` measures what the card
saves.

**Finding faster settings for this computer:** `divi bench <photo folder> --out <bench folder>`
makes the maps of 80 photos from the middle of the flight with the preset (the reference,
*detailed* unless `--preset` says otherwise), then again with one engine change at a time on top
of it (point cloud from quarter-size photos, no second pass over the depth maps, no
rolling-shutter correction, plain SIFT features, 10 neighbours per photo, 8,000 features per
photo; more with `--try`: cameras placed all at once, one gap-filling pass, depth maps on the
processor only). A change is kept when it saves at least a tenth of the reference's
time and the maps stay within limits held to the reference: photos placed -1 point, reprojection
error +10%, canopy cover ±1 point, trees ±3%, median tree height ±0.3 m, orthophoto area -1%. The
changes kept are then run together, held to the same limits (if together they are not, only the
one that saved the most is kept). `--base cloud-medium` takes a change as given: it becomes part
of the reference and the others are tried on top of it. Each run starts from an empty folder; a
finished run is not made again while its preset, options and photos are the same, so the same
command continues after a stop (a run stopped part-way is made again from the start: the engine
would skip what it had done, and the time would be only that of the rest). It runs for hours:
leave it overnight. `bench.md` and `bench.csv` hold the table (with the time of the camera
positions and of the point cloud, and inside the point cloud the depth maps, their merging and
the filtering) and the engine options to use.

After the maps are made, *Making the maps quick to open* adds reduced copies (overviews) of the
orthophoto and the surface and ground models beside them (`odm_orthophoto.tif.ovr` and so on;
the maps themselves are not changed). Without them, every zoomed-out view read the whole
orthophoto, hundreds of megabytes. Maps made before this version get them the first time they
are opened or analysed: that first time takes a minute, then they open in a moment.

If you already use WebODM, it still works: without Dīvi's
engine, *Make maps* uses a running WebODM, and *Advanced, Engine* chooses one explicitly. ODM has no
Mac version: on a Mac use WebODM.

## 5. Analyse / 6. Export / 7. Report (on the computer)

"Make maps" asks what you mapped (forest, farm or town) and runs the analyses once by itself, with
the measures you switched on. Cutting to a study area, switching measures off, a ground model from
elsewhere and trees measured on the ground are given on **Analyse**, under *Run the analyses
again*. **Analyse** then shows everything in one place:

- a **map** of the results: the orthophoto underneath, a result layer over it (land cover, canopy
  height, heat, an index...) with its legend and opacity, and tree crowns, buildings and roads on top.
  It is drawn from your own files: nothing is fetched from the internet.
- **Check first**: the problems found (low sun, uncertain land cover, an estimated ground...), each
  linked to the analysis it concerns. Start there.
- one **card per analysis**, grouped as foundations, cover, climate, carbon and plant health, with its
  state (ready, needs a check, out of date, switched off, not made) and its headline number. **Open**
  shows the analysis on its own page: map, numbers, what to check, its files, and whether it is made
  when the analyses run.
- **Correct by hand** (on the *Trees and crowns*, *Biomass and CO2* and *Ground and canopy height*
  pages), when the automatic result is wrong:
  - **Trees**: *Add* a missed tree (click its top; its height and crown are read from the canopy),
    *Remove* what is not a tree (a roof, a pole, a tree found twice), *Move* a top, or *Select* a tree
    and enter what you measured: height, crown, stem diameter (DBH), species, notes. A table of the
    trees sits under the map; a row click finds the tree. **Import a field table** (CSV with `lat`,
    `lon` and any of `height_m`, `dbh_cm`, `crown_diameter_m`, `species`, `notes`) corrects the tree
    at each row's place, or adds one where none was found.
  - **Ground**: *Ground here* (click where the surface is the ground: a courtyard, a path) lifts or
    lowers the ground there, fading out over 25 m; *Not ground* (draw an area with the polygon or
    square tool) rebuilds the ground under a flat roof, a hedge or a truck from the ground around it.
  - Each correction is saved at once (`results/edits/`) and drawn at once; **Undo**, **Redo** and
    **Reset to automatic** work on that list, and the automatic result is always kept. The numbers
    follow after **Apply the corrections** (the analyses run again, a few seconds; the card says
    "Edits not applied yet" until then, "Edited by hand" after). Corrections are stored by place
    (longitude and latitude), so they still apply when the maps are cut or made again.
  - A measured height is used as it is (not corrected again); a measured DBH gives that tree's
    biomass from Chave et al. 2014 with the real stem instead of one predicted from the crown.
    `trees.csv` says for each tree how it was made (`source`) and which equation was used
    (`agb_route`).
  - **Land cover** (on the *Land cover* page): choose a class in *Paint with* and draw an area (the
    polygon or square tool): everything inside gets that class, and is counted as certain. A later
    area paints over an earlier one; *Remove an area* takes one away. Painting "buildings" makes the
    area a building (joined to one it touches); painting anything else over a building takes it out.
    **Class limits** are the rules' thresholds (where ground level ends, where trees and buildings
    start, how green is green, how smooth is built, the smallest building): moving one redraws the
    map's preview layer within a second and lists the classes whose share changes; **Keep these
    limits** saves them for this site. **Find what to check** shows the confidence layer: dark is
    where the rules were unsure (shade, heights near a limit, flat green roofs). Painted areas and
    limits change the land cover and everything built on it (buildings, roads, street shade, heat,
    3-30-300, trees on what were roofs).
  - **Buildings**: *Draw* a missed building (polygon or square), *Remove* what is not one (a tank,
    a wall), *Height* (click, then enter the measured height: floors follow), *Green roof* /
    *Not green* (a roof garden the colours missed, or green paint).
  - **Roads**: *Draw* a road with the line tool and a width (it always counts as a road, and its
    street trees are found along it), *Remove* a road that is a yard or a car park.
  - **3-30-300**: every building is a home unless marked *Not a home*; *Add a home* where there is
    no roof on the map; *Green space* (drawn) counts whatever its size, *Not green space* takes out
    a private lawn; **Settings** change the distance (300 m), the smallest green space (0.5 ha) and
    the canopy target (30 %).
  - **Visible symptoms**: **Next candidate** goes to the next flagged crown not checked yet; click a
    crown with *Symptoms*, *Healthy* or *Unsure* as found on the ground. After applying, the page
    says how often the colour rules and your checks agree, how many candidates were confirmed and
    how many crowns with symptoms the rules missed (`trees.csv`: `symptom_check`).
  - **I checked this** (on any page with issues) records that you looked; the card stops asking.
  - **Where the corrections show**: the report has a *Corrected by hand* section (what and how
    many); map images of any layer but the orthophoto add "Includes corrections made by hand" to
    the caption; the export's GeoPackage has `corrections_points`, `corrections_lines` and
    `corrections_areas` layers (one feature per correction) and README.txt lists them;
    `results/analysis/corrections.json` and the provenance record (`corrections`) keep the list
    with a SHA-256 of each correction file.
  - **Corrections from an earlier flight** (a tool on the Analyse hub, or
    `divi copy-corrections EARLIER/results THIS/results`): copies the corrections of an earlier
    flight of the same site to these maps, each to the place it was made. Run the analyses
    afterwards; each page says how many corrections found nothing at their place (a felled tree,
    a demolished shed). Undo on a page takes the copy back.
- **Study area** (a tool): cut the maps to your study area so every number is about that area only.
  **Use the area of my flight plan** fills in the area you planned: every plan keeps it beside its
  missions as `survey_area.kml` and `survey_area.geojson` (the mission `.kmz` files hold only
  waypoints, not the area).
  The uncut maps are kept and the cut can be undone. The analyses are then out of date until you
  run them again.
- **Run the analyses again** (a tool): after a cut, or with a better ground model, trees measured on
  the ground or other analyses switched on. The photos are not stitched again.
- **Export** saves everything for QGIS and other programs: one GeoTIFF per band with its
  name, unit and style, and a GeoPackage of editable layers (see `export/README.txt`). What the
  other analyses made goes too, when they made it: fields and weak patches, town zones and places
  to plant, water bodies and the river-width lines, the blocks checked in full, the checkpoints
  with the maps' errors, the height-trust classes, and the height and greenness change maps. Its
  *Training data for BrODi* card cuts the maps into labelled tiles for Dīvi's own model, your
  corrections included, and scores the automatic analysis in the areas you checked by hand
  (see [brodi-labels.md](brodi-labels.md)).
- **Map images** makes figures for papers and posters: choose the layer, the size in millimetres,
  the resolution and the format, add a title, legend, north arrow, scale bar and grid, look at the
  preview, then save (to `export/figures/`).
- **Report** makes one report of the project (`divi_report.html` in the maps folder; print it to PDF
  from the browser): results with ranges, the maps you choose, methods, quality checks, where the
  files are, the limits to state with your results, and how to cite Dīvi. Under *Maps in the
  report*, tick any map the project has: the orthophoto, heights and ground, land cover and its
  confidence, heat, every colour index, and the outlines of buildings, roads, water, bare land and
  tree crowns drawn on the orthophoto (the choice is kept in `report_maps.json`). Each map comes
  with its legend, north arrow and scale bar, and its numbers worked out from the full-resolution
  file: area, cells, minimum, 5th/25th/50th/75th/95th percentiles, mean, standard deviation and
  maximum; canopy height also by height band; every land cover class in m², ha and %; and for
  outlines how many, their total and typical size, heights, widths and lengths. A surface model
  too big to read at once is read block by block: its percentiles are then exact to within a
  20,000th of its range, and the report says so. The numbers are kept in
  `results/analysis/map_stats.json` until a map changes. The report fits a phone screen too.

## Projects

Give a project a name on Home ("New project") and it gets a folder of its own in
`Divi/projects` in your home folder, with a small record (`divi_project.json`) of where its missions,
photos and maps are. A folder given once (the photos on Check my photos, the maps made on Make
maps) is not asked for again: later screens show it on one line, with **Change** to pick
another. Named projects stay in the list on Home: open one to continue it. The
record holds file paths and dates, never coordinates. Paths inside the project folder are stored relative
to it, so the folder can be copied to another computer ("Open a project folder").

Without a name, Dīvi still remembers the steps of the flight in hand, as before.

## Why a step can seem to go backwards

The only trip back is making the placeholder missions: how many are needed is only known once the plan
exists. The Send screen says it before anything is sent.

## When something is slow, or a file cannot be saved

- **A file is open in another program.** Dīvi writes each file beside its final place and then
  swaps it in, waiting a few seconds if Windows says the file is in use (the antivirus checks new
  files for a moment). If it stays in use, Dīvi names the file: close it in QGIS, a picture
  viewer or Explorer's preview pane, then try again. A half-written file never replaces a good
  one.
- **Pasting a path.** Paths copied with Explorer's "Copy as path" (in quotation marks), from a
  file's Properties, or as a `file:///` link are cleaned when pasted into a folder or file box.
- **Measuring what is slow.** Start Dīvi with the timing log on, use it as usual, then print the
  steps, slowest first:

  ```powershell
  $env:DIVI_TIMING = "1"; uv run divi ui
  uv run divi timing
  ```

  The log is `timing.log` in Dīvi's folder (`~/Divi`); it holds step names and times only, and
  is never sent anywhere. Send the `divi timing` table with a report of a slow screen.
