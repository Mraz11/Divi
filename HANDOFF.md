# HANDOFF - 2026-11-08 - patches 0039 and 0040

Read the short hand-off brief first. Patches 0001-0038 are on GitHub; 0039 and 0040 are new.

## Patch 0045: the Dīvi name, logo and colours
- The project is now presented as **Dīvi** (दीवि; "Fly. Analyze. Decide."): header, tab title,
  footer, welcome, CLI help, README, phone page and manifest. The package, the `avispria`
  command, the settings folder, the theme storage key and the repository keep the old name until
  a full rename (a separate decision: it changes the command and the GitHub URL).
- Logo: `branding/logo-source.png` (founder's, transparent, stored at 2048 px);
  `scripts/make_branding.py` rewritten (dark variant lifts the slate drone, 256-colour screen
  copies, home-screen icons). Old jpg source and drone-redraw code removed.
- Colours (`theme.py`) measured from the logo: vegetation `#669762` = primary, agriculture
  `#DBB241` = highlight, urban `#7A96AA` = secondary, drone slate `#47545E`; errors have their
  own brick red (`danger*` fields, new). Light: mist page; dark: a near-black telemetry console
  with glowing text shades and cobalt/green data overlays. All 70 contrast pairs pass.
- **Bug found in a real browser (it predates this patch):** NiceGUI writes its own blue
  `--q-primary` onto `<body>` and loads Quasar's `!important` rules in a CSS layer that beats
  unlayered `!important`, so buttons, badges and links had always been NiceGUI blue, and white
  labels sat on coloured buttons. Fixed: Quasar variables set `!important` on `body`, and the
  whole theme injected inside NiceGUI's `overrides` layer (`layout.themed_css`). Verified with
  Playwright: button `#669762` with `#10181C` label, links `#3D6B3A` (light) / `#8FD18A` (dark).

## Patch 0043: one analysis engine for forest, farm and town (urban mapping)
- `core/profiles.py` (forest, farm, urban thresholds), `core/shade.py` (shadow from DSM + sun,
  array-shift ray walk), `core/landcover.py` (11 classes + confidence; buildings = smooth,
  not-green, raised cells closed/filled, kept whole if they have a core, grown 1 m into the rough
  rim), `core/buildings.py` (height, floors, roof slope = median of face slopes, rooftop green),
  `core/roads.py` (distance-transform width, elongation >= 3, street trees within 8 m, gaps >
  1.5x spacing), `core/surface.py` (the engine and the town numbers incl. 30/300 rules and street
  shade at 14:00 on the flight day).
- `app/surface_workflow.py` + `avispria analyse --profile`: runs canopy (without its own crowns),
  the engine, writes results/analysis/* and the single crowns file (with on_street). `process`
  runs it after processing with the profile chosen on Make maps ("What did you map?") or
  `--profile`; provenance records the profile and the sun's day and UTC offset.
- Synthetic town (tests/cityscene.py), 3 seeds: 98-99% of all cells right, footprints exact,
  gable slope 18.4 deg, rooftop garden 36 m2 within 7%, road width 8.0 m, 5 street trees and the
  missing one found. Real first flight: 0.3 s, canopy 70% (agrees with canopy.py), the building
  outlined, LC001 low confidence (sunset).
- Bugs found and fixed while building it: grey noise read as green (majority vote, not blur: blur
  moved edges), building corners lost to the opening (keep whole pieces with a core), a
  one-cell rim missing from footprints (grow into raised cells), gable read as flat (one plane
  averages the faces), one missing tree = exactly 2x spacing (gap rule 1.5x), numpy types in JSON.

## Patch 0040: the sun, and single tree crowns
- **The first flight was flown at sunset**: photo times 16:56-17:07 local, sun 3.4 to 1.0
  degrees up (shadows 17-57x the tree height). This, not only the camera settings, explains the
  slow shutters, the 23% ground visibility and the poor matching. Good window at 24 N in November:
  sun >= 35 degrees from about 09:10 to 14:10.
- `core/sun.py`: USNO low-precision solar position; `good_window` (sun >= 35 degrees) shown on
  the plan result ("light-window" card, this computer's clock); `photo_light` gives the sun during
  the photos. DJI clocks are local with no zone: the computer's UTC offset is used when within 2 h
  of the longitude's solar zone, else longitude/15 (recorded as `time_basis`). QA021 below 25
  degrees. Provenance gets `sun`; the canopy summary `sun_elevation_deg`.
- **New dependency: scipy** (decided with the founder: scipy only, not scikit-image; +36 MB
  download, ~115 MB installed). Used by `core/crowns.py` only.
- `core/crowns.py`: tree tops in a height-scaled window (1.5-4 m), marker watershed
  (`ndimage.watershed_ift`), per-crown height/area/diameter, CIE L*a*b* colour, share not green,
  structure flag (pixels flat within 1.5 m (sd < 0.15 m) and not green; or a planar crown),
  dieback candidate (>= half the crown's leaf pixels not green). CH003 when the sun is below 25.
  Written as `canopy/crowns.geojson` (WGS84) and `crowns.csv`; "Your forest" shows trees,
  dieback candidates and the sun. On the first flight: 248 crowns, 6 structures (the building),
  1 candidate (a small brown roof inside a tree crown: a false positive), all unreliable (sun 3).
- Prototype findings: dieback by colour works mechanically; its main confounder is buildings
  (now masked) and low sun. Shadow-height checking needs sun 25-55 degrees: not possible on this
  flight; to do after a midday flight.
- tests/photorecords.py: PhotoRecord builder shared by sequence and sun tests (tests/photobuild.py
  is a different, older helper for JPEG files: do not overwrite it).


## Patch 0039: findings of the first real Lito X1 flight, and the fixes
Flight: 73-waypoint mission, flown twice (two passes), 79 JPEGs of 48 MP, processed with Standard.
Results (orthophoto, DSM, textured model) completed: 67/79 photos placed, reprojection 0.82 px.
- **Last waypoint kept shooting**: DJI Fly photo size was 48 MP; the camera then needs ~6.5 s per
  photo (measured 5-7 s) while the plan asked for one every ~1.9 s. Triggers queued; photos fell
  between waypoints (up to 16 m off), ~19 per pass were never taken, and the queue emptied while
  the drone hovered at the last waypoint (5 + 3 photos at speed 0). The mission file is not at
  fault (last waypoint has no action). drones.toml: 48 MP min_interval_s 5.0 -> 6.5 (verified).
- **Blur**: DJI Fly Auto exposure chose 1/20-1/80 s at ISO 100 (plan assumed 1/1000 s): 6-25 cm
  of motion per photo at 4-6 m/s. Fly screen now has a camera-settings card (12 MP, Pro (M),
  1/1000 s, ISO Auto).
- New `core/sequence.py` (photos only, no plan needed): QA017 hovering repeats, QA018 repeated
  pass over the same ground (keeps the sharper pass), QA019 camera slower than 4 s per photo,
  QA020 exposure longer than 1/400 s. Check photos shows them; `process` leaves hover repeats and
  the repeated pass out (ProcessRequest.keep_repeats / "Use every photo" switch) and records
  `photos_left_out` in provenance.
- **"8-minute flight in 2 missions"**: the split came from the 99-waypoint limit (a photo at every
  waypoint uses one per ~11 m), not the battery. New PL004 says so and that the missions can be
  flown back to back on one battery. New Advanced field "Waypoints per mission" (10-200, default
  99); the Lito profile's cap is raised to 200 (users report 200; only 99 is verified).
- **Pages lost their contents** when moving between steps (NiceGUI rebuilds a page on every
  visit). New `ui/drafts.py`: in-memory only (coordinates never go to disk) store of every value
  widget of Plan, Check and Make maps, the drawn shapes and take-off pin, and the last plan result.
  "Start a new plan" clears it.
- Map: satellite background (Esri World Imagery, attributed; default when the background is
  switched on, Streets still offered); "Click to set take-off" button.
- Plan screen: "Show the missions on my phone" lists DJI Fly's missions with map picture, made and
  changed time (date AND time now), and "Use as my sample mission" (shared `pages/slot_list.py`).
- **Canopy** (the scientific goal, open item 3): `core/canopy.py` (progressive morphological
  ground filter, canopy height, cover, gaps, p50/p95, tree tops by local maxima, excess-green
  mask for roofs/vehicles), `app/canopy_workflow.py` (`avispria canopy <results>`, runs
  automatically after processing; writes results/canopy/chm.tif, chm_preview.png,
  canopy_summary.json; summary in provenance), "Your forest" section on Make maps. Standard preset
  now asks for the DTM. Guide: docs/field/canopy.md. On the first flight (about 3.4 ha mapped): cover 70%,
  gaps 25%, median canopy height 14.2 m, p95 24.6 m, 248 tree tops (~74/ha), ground seen in 23%,
  4% tall-not-green (a roof), ground estimated (no DTM was asked for then). NOT validated against
  field-measured trees.
- Processing warns when 48 MP photos are processed at 12 MP (the maps lose ~2x resolution).
- GPS agreement: shown as horizontal (1.9 m on the flight) and vertical (20 m: DJI altitude,
  normal) instead of ODX's 19 m average, which is almost all vertical.
- explain.py split (explain_base.py, explain_more.py) to stay under the soft line limit.

## Next
1. Re-fly the same area: 12 MP, Pro (M) 1/1000 s, one pass. Expect photos at the waypoints, no
   hover burst, sharp photos. Process Standard (now with DTM) and compare the canopy numbers.
2. Measure 5-10 trees in the field (height, crown width) to validate the canopy model.
3. Try 150-200 waypoints in one mission once; if DJI Fly accepts it, raise the default.
4. Still open: DJI Fly showed 1:09 vs planned 1:34 (the flight itself took ~4 min per pass:
   the slow camera likely held the drone back); the 3D preset in Make maps; resume-from-waypoint
   missions for interrupted flights; does DJI Fly offer to continue an interrupted mission?

---

# Earlier sessions
## Session #4, 2026-10-30 (doctor, engine, processing, terrain-aware QA, planner, window interface)
## Done this session
- `doctor`: RAM/swap/CPU/disk + verdict with real alternatives (ODM RAM table);
  finds the native WebODM app by its processes/ports; `--details`.
- `engine`: finds WebODM's NodeODX, reads its token from the running command line
  (memory only), connects via PyODX (BSD-3), lists 80 supported options.
- `process`: photos -> QA -> engine -> feasibility -> presets (only supported options;
  rolling-shutter for electronic shutters) -> 12 MP resize keeping EXIF+XMP -> upload ->
  progress -> all.zip + extracted results -> provenance JSON with SHA-256s.
- CLI split into modules (cli.py had hit the 400-line limit).
- Planner over terrain (core/predict.py, plan_model.py, plan_path.py): predicts the plan's real
  resolution/overlap/coverage from the actual height above the surface at each planned photo
  (same analyse_capture as QA, over the AOI). Terrain following used to lift the drone far above
  the requested height (margin 10 m + dilation + slope limits): 40 m hill target 2.0 cm/px gave
  2.73. Now a calibration loop (<=4 passes, keeps the most consistent) moves the route's
  reference height until the MEDIAN height above surface = target, never below
  min_surface_clearance - margin, and computes spacing for the 10th-percentile height.
  Warnings PL001 (typical GSD off by >15%), PL002 (coarsest tenth >30% worse), PL003.
  `--surface-height` = canopy allowance; `--no-calibrate` keeps the old behaviour.
  QA now reports front/side overlap separately (QA014: side < 50%).
- Look and feel: ONE palette in src/avispria/app/ui/theme.py (LIGHT/DARK dataclasses, tokens_css(),
  contrast_ratio(); tests/ui/test_theme.py measures 61 pairings). Brand colours are used as FILLS; where
  small text is needed a derived shade is used (link green #1B766B, dark text #74C69D, etc.). NiceGUI:
  assets/avispria.css (variables only) + ThemeState (theme_state.py) + header logo/toggle in layout.py;
  charts take a Palette and redraw on toggle (widgets.echart(builder)); the browser announces its theme
  via the `avispria_theme` event, the server never awaits JS replies (they hang under the simulated user).
  Phone page: css/theme.css and js/theme.js are GENERATED from theme.py by scripts/field_page.py.
  Logo: designed by the founder, coloured with an AI tool; branding/ + scripts/make_branding.py
  (cut-out, the navy X REDRAWN AS A DRONE - rings variant A chosen by the founder because the original X
  read as a windmill; test counts 4 rotor openings + camera hole; dark variant, icons). LOGO LICENCE
  UNDECIDED (branding/README.md). NOT verified: how either interface looks in a real browser (previews of the phone
  page were rendered with WeasyPrint, approximate). Test pitfalls: never `from main import ...` in a
  NiceGUI test (it runs ui.run); patch objects, not dotted paths, after page tests; type() appends.
- Phone field page (field-page/, PWA, no build step, no dependencies): checklists, calculators
  (js/calc.js = port of camera.py/speed.py/sorties.py, tested against tests/field_page/golden.json
  produced by the REAL planner), flight log with geolocation + CSV, offline via sw.js. Published by
  .github/workflows/pages.yml (Pages Source must be "GitHub Actions"; actions pinned: configure-pages
  v6.0.0, upload-pages-artifact v5.0.0, deploy-pages v5.0.1). `python scripts/field_page.py` regenerates
  js/generated.js (from drones.toml), golden.json and the sw.js asset list + BUILD id; pytest fails if stale.
  Strict CSP (no inline script/style, no outside hosts) is tested. Node tests: tests/field_page/*.test.mjs
  (pytest runs them if node exists; GitHub runners have it). tests/field_page/dom_check.mjs is a manual
  developer tool (needs a scratch jsdom install; see its header). NOT verified: a real phone/browser.
- Window interface (NiceGUI 3, local only: 127.0.0.1): `divi ui` / Start-Divi.bat.
  app/ui/: explain.py (plain-language text for all 49 issue codes; a test fails if a code
  lacks one), views.py + views_results.py (pure view models), charts.py (ECharts options),
  plan_job.py / process_job.py (forms as plain data + validation + execution, tested without a
  browser), jobs.py (background threads, QueueReporter, friendly errors), widgets.py (folder
  browser, banners, tiles), pages/ (home, check, plan, process). Screens: Start, Check my
  photos, Plan a flight, Make maps (progress, Cancel, results).
  Cancel: engine.wait(should_cancel) + ProcessRequest.cancel (tested with a fake engine whose
  task never ends). Photo size for processing is a real choice (12/8/6/4/3 MP, full).
  Survey rectangle from numbers: core.geometry.rectangle_polygon.
  TESTING: NiceGUI's simulated `user` runs on the AnyIO plugin (no pytest-asyncio needed);
  main file tests/ui/ui_main.py via the nicegui_main_file marker. NiceGUI quirks: simulated
  type() APPENDS (use clear() first: uihelpers.set_text); it cannot click ui.toggle options
  (use ui.radio); background handlers need `eventually(...)`. tests/ui/test_server.py starts
  the REAL server in a child process (env without PYTEST_*/NICEGUI_*, or NiceGUI enters its
  own test mode), requests every screen and checks it listens on 127.0.0.1 only.
  NOT verified: how it looks in a real browser, the Windows-only parts (drive buttons in the
  folder browser, "Open the folder"), no persistent settings, prepare-copy not in the UI.
- Make maps engine discovery: system_probe.find_engine() = the Windows app's nodeodx PROCESS, else NodeODX at
  its standard address http://localhost:3000 without a token (Docker; `docker run -p 3000:3000
  opendronemap/nodeodm`); the screen has optional Engine address/token (Advanced). ONLY the Windows app
  route has been tested with real WebODM; macOS/Linux/Docker is untested (and Apple Silicon needs an ARM
  image). Launchers: Start-Divi.bat (Windows), start-divi.sh + Start-Divi.command (Linux/macOS;
  keep the executable bit and LF endings; tested). README rewritten with install steps per OS;
  tests/test_docs.py keeps it in step with the CLI.
- Forest dataset (docs/datasets.md): ODM's helenenschacht (Autel EVO II Pro RTK, 176 photos, 2.4 GB, RAW
  PHOTOS ONLY, no DSM/DTM). The sandbox (7 GB disk, 3 GB RAM, 1 thread) cannot run photogrammetry, so only
  the 46 MB of photo HEADERS (range requests) + 6 full photos were fetched. It exposed that QA needed a
  relative altitude (DJI-only): now a photo has a height if it records one above takeoff OR one was
  worked out (elevation model, or `qa --ground-elev M` / the Check screen field); QA015 (no height above
  ground) and QA016 (camera angle not recorded, assumed nadir) added. Finding for later: `process` does not
  upload ODM's gcp_list.txt (GCP support missing); camera-from-photo labels 19.96 MP as "19mp".
- PHONE BRIDGE (built, docs/field/phone-bridge.md): `avispria phone status|slots|pull|send|pair|connect` and the
  Phone screen. RESEARCH behind it: DJI Fly has NO import/export of waypoint files; a mission folder DJI Fly did not
  create is NOT listed even with image/ShotSnap.json and map_preview/<ID>/ added (founder tested, 2026-10-30), so
  the only route is to OVERWRITE a placeholder ("slot") mission's <ID>/<ID>.kmz in
  Android/data/dji.go.v5/files/waypoint/ (the founder's method). Since Android 13 no phone app can touch that
  folder, so the PC does it over adb (USB or Wireless debugging): no Dīvi phone app. Safety design in
  app/phone_workflow.py: lint first, back up the original to ~/Divi/phone-backups, push to <ID>.kmz.avispria-new,
  verify sha256 on the phone, mv into place, verify again, restore on failure; ids/paths/serials validated because
  adb shell hands arguments to the phone's shell. adb is NOT bundled (user downloads platform-tools; found on PATH,
  ~/Divi/platform-tools, ANDROID_HOME, or chosen on the screen). A real DJI Fly mission folder holds the .kmz +
  image/ShotSnap.json ({"POI_POINT":{},"WAY_POINT":{}}) + map_preview/<ID>/<ID>.jpg (480x360 Google map picture:
  never redistribute) and a capability/ folder (same as our fixture). VERIFIED on the founder's Redmi over USB:
  adb devices, ls of the waypoint folder, push + rm of a file there. NOT verified on a real phone: the full send,
  Wi-Fi pairing, DJI Fly opening a sent mission. Tested only against tests/fakes/fake_adb.py.
  First real-phone run (founder, 2026-10-30): adb found in the Android SDK folder by itself, Redmi connected over USB,
  2 missions listed; one (F6C1AB6D) read as 0 waypoints (probably a point-of-interest mission): a mission Dīvi
  cannot read is never offered as a slot. BUG found by the founder: the 'Sent / Next, on the phone' message
  vanished after a split second because the refresh after a send rebuilt the card holding it; tests passed because
  they read the message before the refresh finished. RULE: the outcome of an action lives OUTSIDE widgets that a
  refresh rebuilds, and a test must wait for the refresh and then check the message is still there.
  CI FINDING (founder's screenshot, 2026-10-30): ubuntu-latest failed tests/field_page (golden survey[2] total_minutes
  6.9086 vs 6.8819) while Windows/macOS passed. Cause: grid.auto_heading decided a SQUARE's strip direction with
  `height > width` (and by which hull edge came first), i.e. by floating-point noise: ~1/3 of square and
  near-square surveys changed by 0.1-1.6 s between machines (a 1e-12 relative nudge was enough to flip them).
  Also ceil(height/spacing) on whole-number ratios. Fixed with tolerances + a fixed rule for squares (heading in
  [0,90)). RULE: any comparison/ceil/round on a derived float needs a tolerance; tests/core/test_planner_determinism.py
  nudges inputs by 1e-12 and demands an identical plan. A 150-case hunt (squares, near-squares, rotations) found 49
  unstable cases before the fix and 0 after.
  REAL DJI FLY SAMPLES (founder, 2026-11-02): a POI mission and a mission with per-waypoint camera angles
  (tests/fixtures/dji_fly_poi/, shifted to Greenwich) settled the encoding of Take Photo at a waypoint, POI
  headings and gimbal tilts: see docs/field/dji-fly-mission-format.md. BUG FIXED: the writer put waypoint i's tilt
  on leg [i, i+1] (one waypoint late); DJI Fly stores waypoint k's tilt on leg [k-1, k]. The reader now derives
  `gimbal_pitch_deg` from the actions (arrival_tilts) and reports heading_mode/poi; Waypoint has `poi`; camera limits
  are the Lito's -90..+40. NEXT (decided with the founder): drawable map with shape roles (map inside / leave out /
  band around / corridor line / keep clear), then 3D patterns (oblique crosshatch first, then orbit/dome and wall
  scans), each needing a 3D processing preset. Map tiles: OSM tile policy forbids offline downloading and heavy
  use, requires attribution; default OSM street, bring-your-own tile URL, no satellite default.
  Third real sample (custom heading, hover 3 s, zoom 2x, own speed, tilt +20, first-waypoint camera set-up):
  heading Custom = smoothTransition + angle; hover = `hover` action; zoom = `zoom` action (group 4, seen only at
  waypoint 1); DJI Fly groups actions by KIND (group 1 = arrival actions incl. several in one group, 2 = evenly
  turning tilt, 4 = zoom). The writer now writes that structure, supports Waypoint.heading_deg and hover_s, and its
  default takePhoto has useGlobalPayloadLensIndex (it was missing). Zoom is read but not written.
  MAP SEARCH + LOCATION (2026-11-02, patch 0033; founder confirmed the map itself works in his browser: map,
  toolbar, OSM credit): adapters/geocode.py (Nominatim-compatible; at most 1 request/s for the whole application
  via a lock and 1.1 s pace, answers cached 1 h, User-Agent 'Dīvi/<ver> (+repo)', search only on a button
  press (policy forbids search-as-you-type), OSM credit shown unless another service is configured, error text for
  403/429/offline/bad JSON); the service address is a setting because the public service's policy counts ALL users of
  an application together. 'My location' = navigator.geolocation through ui.run_javascript (secure context needed:
  http://127.0.0.1 or localhost); AreaMap._browser_location is the only JS call so tests replace it (awaiting JS under
  the simulated user hangs). UNVERIFIED: live Nominatim answers (the sandbox cannot reach it), real browser location.
  EDITING + UNDO (same patch; founder asked: 'no option to edit after drawing; the edit icon in the toolbar does not
  work'): Leaflet.draw's own edit tool cannot work because hide_drawn_items=True keeps its feature group empty (and
  NiceGUI strips an `edit: False` option), so it is hidden with CSS (EDIT_CSS, :has() selector). NiceGUI forwards only
  MAP-level events (map-click with latlng, draw:*), NOT marker drag/dragend, so editing is by CLICKING: Edit button in a
  shape's row -> numbered circleMarker discs on its corners -> pick a corner -> click the map to move it (documented
  pattern: m.on('map-click', ...) with e.args['latlng']). Add corner = midpoint of the longest side; remove picked
  corner (area >= 3, line >= 2); circle = centre by click + typed radius; a rectangle becomes a polygon when a corner
  moves; a move that makes the outline cross itself is refused (core/shapes.move_corner validates). Undo (history of 50,
  consecutive changes to one field = one step, restores shapes AND the takeoff pin/box). Pure operations are in
  core/shapes.py (move_corner, insert_corner, delete_corner, with_radius). The Start page promise is now exact: nothing
  is sent unless the map background or place search is used.
  FILE LAYOUT (the gate has a HARD 400-line limit per file; plan_map.py hit 591 and was split): pages/plan_map.py
  (AreaMap: build, shapes list, result; 399 lines: NO headroom, split further before adding to it), plan_map_edit.py
  (EditingMixin: undo + corner editing), plan_map_places.py (PlacesMixin: search, coordinates, location),
  plan_map_text.py (labels, colours, help texts). Tests patch plan_map_places.search_places and read LOCATION_JS there.
  UNVERIFIED in a real browser: the numbered tooltips (bindTooltip on circleMarker), the corner discs, clicks while a
  draw tool is active (draw:drawstart ends editing), live Nominatim answers, real browser location.
  FOUNDER'S FIRST REAL USE (2026-11-02): planned a map on the PC, sent it, it opened in DJI Fly (no flight yet).
  Three complaints: (1) waypoints only at line ends, wanted one at every photo point; (2) no separate 3D vs flat
  scanning with their own settings; (3) steps not in order / no direction. DONE: (1) PhotoMode.WAYPOINT was already
  implemented; the UI/CLI defaulted to interval. Now the default everywhere; AVI001 only for aircraft whose profile lacks
  photo_action_verified (Lito X1 has it); waypoint mode = more missions (200x300 m @2 cm: 3 x 84 waypoints, not 1 x 18):
  results say how many slots are needed. (2) ENGINE: core/camera.oblique_view (verified against independent ray casting in
  tests/raycast.py), planner tilt (spacing from the tilted footprint, overrun = near_ahead + 2 photo spacings, shutter limit
  from the finest along-track GSD, resolution asked = at the picture centre), PlanOptions/CLI --tilt, results tiles;
  core/scan_types.py (flat / area_3d / object_3d with recommended settings); app/ui/scan_job.py (object scan from the
  form). A coverage simulation (every photo footprint cast onto flat ground) shows every point seen by >= 9 photos in a
  30-degree crosshatch plan. TODO: (2) the SCREEN (scan-type chooser on Plan a flight, per-type fields, object card with a
  THEN BUILT (patches 0036, 0037): (3) the guided order: ui/journey.py defines STEPS once (1 Plan a flight, 2 Send to DJI
  Fly [was 'Phone'], 3 Fly [new screen], 4 Check my photos, 5 Make maps); the top bar, the Start page, a 'Step n of 5' bar
  and a Next-step card on every step screen use it. (2) the SCREEN: Plan a flight starts with 'What do you want to capture?'
  (flat / area_3d / object_3d; pages/plan_type.py), applies each kind's recommended settings, shows only that kind's
  cards (visibility bound to the radio); area_3d adds the tilt field; object_3d has its own where/rings cards
  (pages/plan_object.py), a PinMap (pages/plan_pin_map.py: ONE pin, same finder as the area map, shared via
  PlacesMixin._build_finder) and its own results (pages/scan_results.py; the missions table, notes and buttons are
  shared via plan_results.missions_section). The ground controls moved INTO the settings card (5 numbered cards).
  Missing explanations for the object scan's codes (SC001..SC006) were added and tests/ui/test_explain.py now looks for
  the SC prefix. NOT VERIFIED IN A REAL BROWSER: the whole new Plan layout (chooser, per-kind cards, pin map), the Fly
  screen. NOT FLOWN: tilted 3D missions, waypoint-per-photo missions, rings. Next ideas: a 3D preset in Make maps; a
  route chart for object plans; plan_map.py is 346 lines (hard limit 400).
  SECOND ROUND OF FEEDBACK (2026-11-03, patch 0038): founder sent a Plan screenshot ('go to step 2, come back, go again')
  and a DJI Fly screenshot (44 waypoints, 567 m, 1:09, black fan-shaped bands). ANALYSIS: the mission is a CIRCLE ~100 m
  across (R 49.7 m, 2 cm/px, a photo at every waypoint): reproduced exactly (44 waypoints, 566 m, leg lengths 10/12/11/25/41 =
  the 'D' labels), so the file is right; the short first/last rows and diagonal links are what a circle gives. OPEN: DJI Fly
  shows 1:09 = 8.2 m/s but the file says 6.0 m/s everywhere (autoFlightSpeed, globalTransitionalSpeed, waypointSpeed) and
  the planned time is 1:34; unexplained, asked the founder for DJI Fly's Global Speed. The black bands are probably DJI
  Fly's 3D altitude display (UNVERIFIED). WORKFLOW FIXES: state persists in ~/Divi/settings.json (paths only; STATE.load()
  at start-up; tests set AVISPRIA_SETTINGS); the sample mission is fetched on the Plan screen and Start page
  (pages/sample_panel.py, phone_job.fetch_sample: the mission with fewest waypoints); Send screen has a readiness
  checklist (ui/readiness.py: how many placeholder missions are missing); ui/progress.py = what is done and the next action,
  shown on Start and as chips on every step; a new plan clears last_sent_files; missions table has 'DJI Fly should show'
  (core/route.py: leg length, time per waypoint speed, clock); `avispria inspect` prints the three speeds, route, time and a
  NOTE when speeds disagree. docs/field/workflow.md is the pipeline in one page.
  OBJECT SCAN (built 2026-11-02, patch 0032; no flight yet): `avispria scan` (core/scan.py, app/scan_workflow.py,
  docs/field/object-scan.md). Object = upright cylinder; rings at radius+standoff; ring HEIGHTS follow from the heights on
  the surface each ring must be centred on (even, overlapping, base..top) and the tilt schedule (+10 up at the bottom,
  -20 down at the top): camera height = centre - tan(pitch)*standoff (aiming all rings at one point squeezes coverage by
  r/R); photos per ring = max(360/max_step 10 deg, footprint rule); top cap = nadir lattice 8 m above; spiral route (same
  direction, same start bearing: two consecutive waypoints in the same place are refused by lint WPML011); every waypoint
  faces the POI, stops, hovers, takes a photo, explicit tilt; whole rings per mission (99 waypoints, battery).
  Geometry is in UTM metres (grid north differs from true north by ~2 deg here; haversine is ~0.3% short of true metres).
  STILL TO BUILD: a Scan screen (map pin + fields) and a 3D processing preset (mesh/point cloud, not orthophoto/DSM),
  dome pattern, wall scans (custom heading + vertical columns), oblique crosshatch, route over the map.
  MAP (built 2026-11-02, patch 0031; NOT yet seen in a real browser): Plan a flight has a third way to choose the area,
  'Draw it on a map' (ui.leaflet with the Leaflet.draw toolbar, hide_drawn_items=True). The SERVER owns the shapes
  (pages/plan_map.py AreaMap): every drawn layer is parsed (map_events.parse_layer, tolerant of the payload formats)
  into core/shapes.py DrawnShape with a ROLE: inside (map it), leave_out (a hole), band (a ring of N m OUTSIDE the
  shape = 'map the outside of the polygon'), corridor (a line made a strip N m wide); build_area() combines them in a
  local UTM frame (union of mapped minus union of left-out, simplified 0.25 m, pieces under 100 m2 dropped) into
  polygons the planner already accepts (ONE polygon at a time, holes allowed; separate pieces are planned one by one
  via a chooser). Editing is in the list under the map, not Leaflet's own edit tools (the edit toolbar is empty
  because drawn items are hidden). The widget's default OSM layer is REMOVED at creation; the background is an opt-in
  switch (OSM tile policy: attribution, no offline use) or the person's own tile URL. 'Leave out' only means not
  planned for coverage: the planner still overruns strip ends into the hole and may fly across it (6 waypoints
  inside a 50 m hole in the test); a real 'keep clear' needs routing and is NOT built. Takeoff = the pin (also written
  into the takeoff box, and cleared with it). Tests hand the map what the toolbar would send (AreaMap.add_drawn); the
  browser-side drawing, tile loading and the exact draw:created payload are UNVERIFIED (founder to test with
  screenshots). STILL TO BUILD: route over the map after planning; vertex editing; 'keep clear'; GCP upload;
  canopy height model; 3D patterns (oblique crosshatch, orbit/dome, wall).
- Engine detection: doctor/Start screen now tell apart not running / WebODM programs running but not
  answering (starting, or started as administrator so Windows hides their ports) / running; Check again
  button on Start. The founder's Windows PC reported 'No WebODM-related programs are listening'.
- Terrain-aware capture QA: `core/ground.py` (height above the surface per photo; modes
  `takeoff` = DEM differences only, for any external DEM; `absolute` = photo altitude minus
  DEM, only when the DEM shares the photos' height reference, e.g. the engine's own DSM, with a
  plausibility check -> QA011). `qa --dem [--takeoff]`; `process` re-checks its resolution
  estimate against the engine's DSM. DEM reader can decimate (5 cm DSMs).
## Current state (command proof)
- (at session #4) 184 tests passed; founder's Windows run of `engine` connected to
  ODX 3.8.4 (API 2.4.0), 12 cores, 16 GB, 80 options.
- `process` verified on the founder's PC with ODM's public Brighton Beach set (18 photos,
  Phantom 3): fast 2 min, standard 8 min; 18/18 photos placed, reprojection 0.83 px,
  GPS agreement 0.66 m, 1.41 M points. Output now at the photos' GSD (1.9 cm/px), not 5.
- Brighton Beach: ODX measured GSD 1.59 cm/px; flat-ground estimate 1.89; terrain-aware 1.68
  (ground ~4-8 m above takeoff, camera ~35.6 m above surface). The remaining ~6% is the
  camera-size convention for the 16:9-cropped FC300S (ODX: f35/36 of image width; ours:
  diagonal-based). Lito X1 (full 4:3) uses our 9.692 mm width; ODX's convention would give
  10.08 mm (4% apart): UNVERIFIED until a Lito X1 set is processed. `process` records
  gsd_ratio (measured/estimate) in provenance for this.
## Open problems / suspicions
- Founder grounded ~1 month; test `process` with a public sample dataset.
- Non-DJI photos: EXIF GPS fallback not implemented (QA warns, processing works).
- PyODX uses deprecated datetime.utcfromtimestamp (narrowly ignored; report upstream).
## Next single task (ready-to-paste)
Founder to choose: (a) polish the window interface after real use (look, wording, prepare-copy
for the phone, remembered folders); (b) canopy height/change, which needs a terrain model (leaf-off flight,
external LiDAR DTM or open ground) and a public forest dataset to develop against (ODM lists
helenenschacht, 176 photos, 2.5 GB). Whenever Lito X1 data is processed: calibrate the camera
size (gsd_ratio in provenance) and measure the route-curve dip with the probe flight.
## Decisions made
- Process through NodeODX directly (not WebODM's API): no login, no WebODM settings
  touched; results importable into WebODM via its Import button.
- Default processing resolution 12.2 MP (JPEG only; DNG sent at full size).
- Terrain in QA uses the nadir surface point per photo (first order on steep slopes).
- Calibration targets the typical (median) height; spacing the 10th percentile. The 10 m curve
  margin is still unverified: when the probe flight measures the real dip, lowering it makes
  plans fly lower/tighter automatically.
## Do-not-touch notes
- tests/fixtures/* stay byte-exact; never print or persist engine tokens.

## Patch 0047: technical look (2026-11-09)
Dense console style everywhere: JetBrains Mono for all text (bundled, OFL, offline), 1px borders on
every block, square corners, no shadows/gradients/blur, instant inverted hovers, uppercase tracked
labels, tabular numbers. Desktop: `assets/avispria.css` (inside NiceGUI's overrides layer),
`install_look()` in layout.py sets flat/square/dense Quasar defaults, `icons.py` maps Material icon
names to Lucide outlines (stroke 1.5) via Quasar's iconMapFn; shapes in `assets/icons.css` are made
by `scripts/make_icons.py` (needs lucide-static 1.60.0 unpacked). A new icon name must be added to
ICONS (tests/ui/test_icons.py fails otherwise). Field page: same look, but tap targets stay >= 40px.

## Patch 0048: map editing by dragging, full screen, a real type scale (2026-11-09)
Drawing map: 520px to 72vh tall; Full screen button (Esc leaves) in a bar on the map with Undo,
Done and a hint. Outlines are edited by dragging Leaflet.draw's own handles (plan_map_layers.MAP_JS
turns them on; each finished drag comes back as `divi_shape_edit` and core.shapes.reshape keeps or
refuses it). Clicking an outline picks the shape. Layers are redrawn only when their shape changes.
The click-a-numbered-corner editor and move/insert/delete_corner are gone. Leaflet keeps its zoom
animation (the no-transition rule skips leaflet classes). Type scale 12/13.5/15/18/22/26 px.

## Patch 0049: readable forms, map files, speed limits, continuing a stopped job (2026-11-13)
- Type 16px body (13.5/15/16/19/23/27 scale); field labels full size at the top of 54px boxes
  (Quasar's 75% scaling and the extra container padding are switched off); `plan_form_parts.fit`
  sizes a field from its label and longest value (mono letters are 0.6 em), selects via
  `select_fit`; cards 14x16px padding, 16px between cards. Phone widths: fields full width.
- Speed: the wind reserve is now top speed minus wind (was half the top speed minus wind, which
  capped a 12 m/s Lito X1 at 6 m/s). New advanced fields: fastest flying speed (`cap_ms`, binding
  "your speed limit") and the camera's shortest time between photos (overrides the profile's
  `min_interval_s`, which for the Lito X1 12 MP is still an assumed 2.0 s). The field page mirrors
  the wind rule; golden.json regenerated (one survey case now has several missions).
- Waypoints per mission are no longer capped by the profile's `waypoint_limit`; above it the plan
  warns (AVI004). Battery up to 120 min.
- Map files: `adapters/area_file.py` reads KML, KMZ, .shp (finds .shx/.dbf/.prj/.cpg beside it,
  reprojects with the .prj; no .prj only if the numbers are lon/lat), a .zip with a shapefile, and
  GeoJSON (Polygon/MultiPolygon/features). Optional buffer in metres (UTM, mitred corners). Several
  separate areas: refused in file mode, or "Show it on the map" puts them on the drawing map
  (holes become leave-out shapes; outlines thinned to <=300 corners).
- Maps: right-drag pans every drawing map; while a drawing tool is on, left-drag no longer pans
  (mouse only), so a slightly moving click still places a point. The object (pin) map got the
  same box, height and Full screen (`plan_map_full.FullScreenMixin`).
- Processing can be continued: `app/process_work.py` keeps `divi_work.json` in the results folder
  (folder, settings, engine task id, step: started/uploaded/processed/downloaded/extracted/done),
  written after each long step. `divi resume <results>` and "Continue a job that stopped" on the
  Make maps screen run the same `run_process` with `resume=True`: prepared photos are reused,
  a task the engine still has is followed (restarted if stopped or failed), downloads are not
  repeated. `divi maps` (and Start-Divi-Maps.*) opens only the after-flight part.

## Patch 0053: only the native waypoint drones (2026-11-13)
The list is now exactly the drones with native waypoint flight (founder's list, from DJI's
support page and waypointmap.com): Mavic 4 Pro, Mavic 3 Pro/Cine, Mavic 3/Cine, Mavic 3 Classic,
Air 3S, Air 3, Mini 5 Pro, Mini 4 Pro, Inspire 3, Lito X1. mission_app is "dji-fly" or
"waypoint-pro" (Inspire 3: Waypoint Pro on the DJI RC Plus; Dīvi cannot write those yet, AVI005).
Inspire 3 assumes the X9-8K Air with the DL 24 mm lens (leaf shutter).

## Patch 0051: the DJI camera drones (2026-11-13)
20 profiles in drones.toml (no FPV, Neo, thermal or multispectral). New profile keys
`mission_app` ("dji-fly", "dji-pilot-2", "none") and `mechanical_shutter`. Only "dji-fly" drones get
missions (AVI005 otherwise; the form says so and the list puts them last, marked "photos and maps
only"). New profiles are `verified = false`; where DJI does not publish the focal length the
geometry is 35 mm-equivalent (same GSD and footprint). DJI Fly waypoint drones per DroneDJ
(Jan 2026): Mavic 4 Pro, Mavic 3 series, Air 3S, Air 3, Mini 5 Pro, Mini 4 Pro (+ Lito X1).

## Patch 0052: the tree inventory (2026-11-13)
See docs/field/tree-inventory.md. core: ground_sources (6 ranked kinds, closed-canopy rule,
datum alignment by median at seen-ground cells, ground sigma growing with distance to seen ground),
doming (quadratic fit of flight-minus-reference at seen ground; dome = middle minus corners),
height_calibration (line >= 5 trees, offset 2-4, LOO error), biomass (Jucker Eq. 7 checked against
the paper; Chave Eq. 4 with Jucker Eq. 6 D; chunked Monte Carlo, shared vs per-tree errors),
indices (relative only; rank_change for flights), symptoms (robust z of crown GCC + dieback),
chm_quality (grade). app: ground_choice (used by run_canopy), inventory_workflow (run after the
analysis engine; trees.csv, inventory_summary.json, ground_sigma.tif, indices/), `divi analyse`
options, `divi compare-flights`, TreeInputs carried through process and resume, Make maps inputs,
results tiles. Assumed sigmas are written into every summary.

## Patch 0054: cut by mask, DeepForest, goal helper, map icons (2026-11-13)
- Inspire 3 removed (the waypoint-pro mission_app stays, tested with a custom profile).
- app/clip_workflow.py: extract by mask right after stitching (process --clip, divi clip,
  Make maps "Cut the maps to your area"); ortho, DSM, DTM cut; originals kept as *.full.tif and
  every recut starts from them; --undo restores; unreadable products are skipped with a note;
  survives resume (clip_file/clip_buffer_m in the work record).
- DeepForest: optional extra `trees` (pyproject + uv.lock; default sync unchanged).
  adapters/tree_detector.py (resample to 10 cm, load_model or use_release, predict_tile with
  path/raster_path), app/crown_boxes.py, core/crowns.refine_tops (add a top in an empty box,
  merge tops in a box's middle half). Recorded as surface_summary "crown_detector".
- core/goals.py + `divi advise` + Settings card "What will you measure?": GSD rules per goal,
  overlap, height from the camera, capped at 120 m, unreachable below 15 m clearance (lesions).
- Leaflet.draw buttons drawn as Lucide outlines (icons.LEAFLET_ICONS -> icons.css), action
  buttons styled; readable in dark mode.

## Patch 0055: "General mapping" goal (2026-11-13)
First and default goal: 2 cm, 85/75 % overlap, keeps crowns, heights, cover, crown symptoms and
buildings open; what to measure is chosen at processing time.

## Patch 0056: sending keeps the planned waypoint count (2026-11-13)
send_mission and prepare_copy re-linted with the default LintLimits (99 waypoints), refusing a
mission planned with more waypoints per mission. They now use NO_WAYPOINT_CAP (the cap was
enforced at planning time, with the AVI004 warning above the drone's known limit).

## Patch 0057: DJI Fly's 200-waypoint limit (2026-11-13)
DJI Fly warned on a 508-waypoint mission (founder, 2026-11-13), so every DJI Fly profile has
waypoint_limit = 200 and the planners cap to it (workflow.capped: AVI004 says the plan was split).
Default waypoints per mission 200; the field's max is 200.

## Patch 0058: one pipeline of seven engines, projects, Back/Next, dual licence (2026-11-14)

**Decisions (founder, 2026-11-14).** Licence: AGPL-3.0-or-later plus a separate commercial licence
(`COMMERCIAL.md`): free of charge for organisations in Bangladesh and in World Bank low-income
countries, paid or by collaboration for others. Citation requested (`CITATION.cff`, `divi cite`, the
Report screen, the project record). There is no licence check in the program: local Python cannot
enforce one. `CITATION.cff` still needs the author's name before the first tagged release.
Architecture: one pipeline, seven engines, one project folder with a record. Order of work:
architecture and navigation (this patch), then the Report engine proper, then the look.

**The pipeline** is defined once in `core/pipeline.py`: Plan, Mission, Photo check, Reconstruct, Map
(optional), Analyse, Report, each with what it needs and makes. `app/engines.py` holds the two things
every engine shares: `runner(key)`, the one function that does its work (the existing workflows,
unchanged), and `inspect(Links)`, its state read from disk (done / started, not finished / ready /
needs an earlier step). Nothing about state is stored: a maps folder copied from another computer
shows the right state. Not done yet: the engines do not share one request/result type; each runner
keeps its own arguments. Unify those only when the Report engine needs it.

**Projects** (`app/project.py`, `ui/projects.py`): a folder with `divi_project.json`: name, dates,
version, the four links (plan files, sent files, photo folder, maps folder) and, per engine, when it
last finished and with which version. Never coordinates. Paths inside the folder are stored relative
to it. `STATE` writes its four links through to the open project (`state.py: LINKS, to_project`);
with no project open everything works as before (an unnamed project kept in the settings). Opening
a project swaps the links; `projects._set_links` does it with the project closed so one project's
links are never written into another. New projects go to `~/Divi/projects/<name>`.

**Navigation** (`ui/journey.py`): eight screens for seven engines (Mission has two: send, fly).
Top bar: Start plus the seven engines, the current one filled, a line under the finished ones.
Every screen: "Step n of 7", the engine's state, Back and Next at the top (`back-button`,
`forward-button`) and bottom (`back-step-button`, `next-step-button`). Dīvi Maps walks only the four
after-flight screens. The Start page lists the eight screens and the projects
(`pages/project_panel.py`).

**New screens**: `/map` Cut the maps and `/analyse` Measure (`pages/after.py`, rules in
`ui/after_job.py`) run those engines alone on maps already made; "Make maps" still cuts and measures
by itself. `/report` (`pages/report.py`) shows the engine table and saves the project record
(`app/report_workflow.py` -> `divi_record.md` in the maps folder). The record is deliberately plain:
states, file locations, limits, citation. The printable report with methods and numbers is the next
stage and should replace `record_lines`, keeping `RECORD_FILE` as what marks the engine done.

**Commands**: `divi pipeline`, `divi status <folder>`, `divi record <folder>`, `divi cite`.

**Changed behaviour to know**: a processing job that stopped is now linked to the project too (the
Reconstruct engine shows "Started, not finished"); the next action after maps is Measure, then
Report, then finished. The study plan for the validation paper is a separate document (not in the
repository).

## Patch 0059: the Report engine makes one HTML report (2026-11-14)

The Report engine now writes `divi_report.html` in the maps folder (replacing 0058's
`divi_record.md`): key numbers with 95% ranges, pictures of the orthophoto, canopy height model and
land cover (with a legend), methods written from the records, every quality warning, provenance
(engine table, map engine and options, checksums in `divi_provenance.json`), where the files are,
limits, citation and references. One file: font and pictures embedded, nothing fetched; "Print, or
save as PDF" in the browser makes an A4 PDF. Words in `core/report_text.py` (pure, tested), files
and pictures in `app/report_data.py` (an unreadable file is named in the report, never fatal),
HTML in `app/report_html.py`. The command is `divi report <folder>` (was `record`).

**Direction (founder, 2026-11-14):** keep Dīvi lean. After the flight it should produce files made
to be analysed elsewhere (QGIS, other platforms, the founder's Xylo Forest app), with bands as
separate files where possible, editable GIS exports and high-resolution publication-ready map
images. Keep only analyses that fill a genuine gap, plus conversions (for example a thermal band
estimated from RGB). Review the Analyse engine against this before adding to it.

## Patch 0060: a switch for every analysis (2026-11-14)

`core/analyses.py` lists the analyses that can be switched off (land cover, buildings, roads,
street shade, 3-30-300 checks, biomass, colour indices, symptom flags); the canopy height model
with its quality checks and the tree tops/crowns always run. The switches travel in
`TreeInputs.off` (so they reach the work record and `divi resume`), are remembered in the
settings (`STATE.analyses_off`), appear as "What to measure" on Make maps and Measure, and as
`divi analyse --off <name>`. Switched off means not computed where it can be skipped, not saved,
and left out of the summaries, the results screen and the report. Buildings are still classified
(so they never count as trees); the switch only skips describing and saving them.

## Patch 0061: the Export engine, files for QGIS (2026-11-14)

New engine 7 Export (Report is now 8): `app/export_workflow.py`, screen `/export`, command
`divi export <maps folder>`. Output in `<maps>/export`, rebuilt each time: `bands/` (red, green,
blue as single-band files with the alpha as mask, plus the full-colour orthophoto), `surfaces/`
(dsm, dtm, chm, ground_sigma), `analysis/` (landcover with its colour table, confidence,
`indices/*.tif`), `divi_layers.gpkg` (tree_tops, crowns, buildings, roads in the map CRS), README,
`export_manifest.json` (its presence marks the engine done). Rasters are Cloud-Optimised GeoTIFFs
written by streaming a one-band VRT through GDAL's COG driver (`app/export_rasters.py`), with band
description and unit, and a `.qml` beside each (QGIS loads it as the default style; ranges from
percentiles of a small sample). The GeoPackage is written with stdlib sqlite3
(`adapters/gpkg.py`, checked against GDAL/pyogrio during development) and carries QGIS styles in
`layer_styles`. The QML files have not been opened in a real QGIS yet: check that once.
Xylo Forest: a disabled option on the screen until the founder sends its format.

## Patch 0062: map images for publication (2026-11-14)

Second screen of the Export engine, `/figure` ("Map images"). `core/figure_spec.py` describes an
image (layer, width/height in mm, dpi, format, title, caption, legend, north arrow, scale bar,
grid, crown outlines, colour ramp and range, text size) and checks it (20-600 mm, 72-1200 dpi, at
most 250 million pixels). `app/figure.py` draws with matplotlib on its own canvas (no pyplot),
reading the raster only at the needed resolution; the preview is the same layout at 90 dpi. The
automatic height fits the map's shape plus the legend, labels, title and caption. Images go to
`export/figures/<title>.<fmt>`, never overwriting (`-2`, `-3`). New dependency: matplotlib
(PSF-based licence, permissive). The north arrow assumes grid north is up (true in UTM within a
degree or so); a map in another projection far from its central meridian would need a rotated
arrow.

## Patch 0063: relative heat exposure from RGB and the surface model (2026-11-14)

The founder asked for "a thermal band from RGB" after Diykh et al. 2026 (Expert Systems with
Applications 318: 132061). That paper translates RGB to thermal images with a trained network on
potato fields in Canada (one drone, one crop, image-similarity metrics, no error in °C, no code or
weights released), so it cannot be used or reproduced here. Agreed instead (2026-11-14): a
physically based, relative index that never claims °C. `core/heat.py`: sun hours (shadows cast by
the DSM at 09:00-16:00 local on the flight day, on a 0.5 m grid), assumed broadband albedo (0.18
for green vegetation; 0.05-0.45 from relative brightness otherwise, because green leaves look dark
in RGB but reflect strongly in near-infrared; the first version used brightness for everything and
ranked canopy hottest, which is wrong), vegetation cooling factor 0.6, product ranked 0-1 within
the flight; sky view factor (Dozier & Frew 1990, cos² of the horizon angle, 16 directions, 40 m,
1 m grid) as a separate band for night cooling. Written by `app/heat_workflow.py` to
`analysis/heat/*.tif`; switch "heat"; exported, drawable in Map images, described in the report
with the warning to validate against a thermal camera. The weights (0.18, 0.05-0.45, 0.6) are
assumptions to test in the study: fly a thermal drone with the RGB one and compare. Real thermal
import (DJI radiometric JPEG to °C) is not built yet; it waits for access to a thermal drone.

## Patch 0064: the look (2026-11-14)

Agreed direction: keep the dense technical style but make it distinctive and pleasant. Concept: a
survey instrument whose one bold element is the top bar, the pipeline drawn as a flight line
(transect) with a waypoint per step: diamond for Start (take-off), filled green when done,
half-filled when started, a gold ring for the screen in hand, and the line green up to the last
finished step (`layout.transect`, `last_reached`, CSS `.av-nav*`). Everything else is quiet:
Archivo (OFL, variable width and weight, bundled in `assets/fonts`) for all text, wider and
heavier for headings; JetBrains Mono only for data (tiles, table cells, paths, number fields);
sentence case everywhere (the uppercase tracked labels and buttons are gone); 8px corners on
panels, 6px on controls, no shadows; screen titles unboxed at 32px; hovers fill faintly instead of
inverting. Neutrals retuned (light page #EDF1EE pale lichen, text #17221E; dark page #0E1714 forest
night); the logo's green, gold and blue-grey are unchanged and the contrast tests still pass. The
HTML report uses the same type and flight line. The phone field page only took the new neutrals
(regenerated); its own type was not changed.

## Patch 0065: security hardening (2026-11-14)

"Should not be hackable": a licence check in local Python cannot be enforced, so none was added
(SECURITY.md says so); the real attack surfaces were closed instead. (1) `app/ui/guard.py`, called
in `run_app`: Starlette TrustedHostMiddleware (only 127.0.0.1/localhost, against DNS rebinding)
and socket.io allowed origins limited to Dīvi's own address (NiceGUI ships `*`); the real-server
test checks both. (2) `adapters/safe_files.py`: XML without DOCTYPE/entities/network/huge trees,
ZIP reading with limits on entries, size, total and expansion ratio (zip bombs), refusing
climbing names, and a 400 MB cap on area files; used for KML/KMZ/shapefile ZIP areas, the phone's
mission times and the sample's photo settings (KMZ missions already had their own checks). (3)
README: NodeODM published on 127.0.0.1 only (`-p 127.0.0.1:3000:3000`; it has no login), and the
Make maps screen warns that a remote engine receives the photos. (4) `opentelemetry-api` 1.45.1
(GHSA-mf5v-w3w3-f6cg, via fastapi) upgraded to 1.45.2; `.github/workflows/security.yml` runs
pip-audit on the locked dependencies (all extras) on lock changes and weekly; Dependabot for uv
and GitHub Actions. The phone already used paired, encrypted wireless debugging only.

## Patch 0066: Windows fix for the GeoPackage writer (2026-11-14)

On Windows the gate failed in `test_the_geopackage_holds_typed_columns_and_refuses_bad_names`
(WinError 32): `with sqlite3.connect(...)` commits but does not close the file, and Windows cannot
delete an open file. `write_gpkg` now closes the connection on every path (tested by counting
closes); the tests close theirs with `contextlib.closing`. Also: re-exporting while an earlier
export's files are open in QGIS (locked on Windows) gives a clear message instead of a crash.
Lesson: anything that deletes or replaces files must be checked for open handles; Linux CI does not
catch it, the Windows CI runner does.

## Patch 0067: the repository is Mraz11/Divi (2026-11-14)

The GitHub repository was renamed to `Mraz11/Divi`, and is being republished there with a single
"first public release" commit (the full development history is kept privately by the founder).
Every link now points to `github.com/Mraz11/Divi` and the phone page to `mraz11.github.io/Divi/`
(CITATION.cff, COMMERCIAL.md, README, citation.py, the geocoder's user agent, the field page and the
Fly screen). The README's install steps said `cd Dīvi` after cloning; the folder a clone makes is
`Divi`, so they now say that.

## Patch 0068: NiceGUI 4.0, and the rasterio/NumPy limits restored (2026-11-14)

The founder merged Dependabot's updates on GitHub, including NiceGUI 4.0.0 and rasterio 1.5.2 with
NumPy 2.5.4. NiceGUI 4.0 is kept: (1) it no longer brings httpx, which the real-server test uses,
so httpx and psutil are now explicit dev dependencies; (2) messages shown from map event handlers
need the page they belong to, so `ui/notes.notify_at(anchor, text)` shows them from the map
element (8 call sites in plan_map*.py and plan_pin_map.py). Checked in a real browser: drawing an
area, right-drag panning, the pin, full screen and Escape all work. Its DOM ids are now `ng-<n>`
(was `c<n>`); Dīvi's own JS uses `getElement(<number>)`, which still works. rasterio 1.5 is
reverted to 1.4.4 and NumPy to 2.4.6: rasterio 1.5.2 ships macOS wheels for macOS 15+ only, which
would stop older Macs installing Dīvi. `.github/dependabot.yml` now ignores rasterio >=1.5 and
NumPy >=2.5; lift both caps together when rasterio has wheels for older macOS (or the project
decides macOS 15+ is acceptable).

## Patch 0069: a calmer, professional look (2026-11-15)

The founder said the interface "looks vibe coded": round boxes and buttons, round fonts. The look
now follows desktop mapping software (QGIS, Metashape) rather than a landing page:
- Type: IBM Plex Sans for text (variable weight) and IBM Plex Mono for data, replacing Archivo
  (wide display headings) and JetBrains Mono. Files and `OFL-IBM-Plex.txt` in
  `ui/assets/fonts/`; the report embeds the same fonts. Scale 13/14/15/17/20/24 px, body 15 px,
  semibold headings, no font-stretch. `plan_form_parts.LABEL_PX/VALUE_PX` re-measured for Plex.
- Shape: 3px corners on panels and controls, 2px on chips and badges (no pills); buttons 34 px,
  weight 500; dense fields 48 px with the label on top.
- Colour: the page greys are near neutral (light `#EEF0EF`, dark `#121716`/`#1A201F`), so the logo
  colours and the maps carry the colour. The phone page's theme.css follows (generated).
- Header: 48 px; the pipeline is a row of step tabs, each with a state mark (ring, half ring,
  green tick) and the current one underlined. The old flight-line classes stay (`av-nav-reached`,
  `av-nav-tip`) but draw nothing.
- Page head: "Step 4 of 8 / Reconstruct" with its status, the screen title, what you do here,
  and Back/Next on the right, on the page with a rule under it (`journey_bar(step, maps_only,
  title)`; the frame no longer prints the title separately on step screens). The foot mirrors it
  (`next_step_card`). On a phone Back and Next stack full width; button labels never wrap inside.
- Start: a compact heading instead of the welcome card, and the steps as one list panel with
  rows (the one to do next marked at the left) instead of nine cards.
Checked in a browser, light and dark, 1366 px and 390 px.

## Patch 0070: the engine check finds WebODM's engine as the processing does (2026-11-15)

On the founder's computer the Reconstruct screen said "WebODM's programs are running, but none is
answering" while the engine was running and the processing itself had found it. The check looked
for the engine only through the network ports Windows reports for each WebODM program; the
processing reads the engine's port and token from its own command line (`find_local_node`).
`probe_engines` now does that first too (with 4 s for a busy engine, and never showing the address
with its token), so both agree. The engine row now also says how many jobs are queued. The advice
no longer says WebODM's dashboard opens "in your browser": the Windows app has its own window
(the browser is only for the Docker version). Opening the engine's own port in a browser shows
"Invalid authentication token": that page is the engine's, it needs WebODM's token; ignore it.
Two doctor tests failed on a computer where WebODM was really running: `_fake_doctor` now also
replaces `running_engine_programs`, and `no_discovery` replaces `find_local_node`.
A helper for the founder (not in the repository): `engine_tasks.py` lists the engine's jobs and
cancels one; worth making a proper "jobs in the engine" panel on the Reconstruct screen later.

## Patch 0071: a job survives a sleeping browser tab; no 3D model in "standard" (2026-11-16)

The founder's first real job (45 photos, 12 MP, 16 GB computer with about 5 GB free) failed
after 27 minutes in texturing (mvstex, "Child returned 3221226505", ODX: out of memory). Meanwhile
he had minimised the browser; the page came back empty, so he pressed Start again and a second
copy of the job was queued behind the first.
- `ui/live_job.py`: the running map-making job is kept apart from the page (its own task, all
  its progress events kept). A page opened while it runs shows the progress so far and follows
  it; Cancel works from any page; Start refuses while it runs. One job at a time.
- `process_work.busy_task` + `engine.active_task`: a new start is refused when the results
  folder's work record names a task the engine still has waiting or running (a reload or a Dīvi
  restart during a job); the message points to "Continue a job that stopped".
- Preset "standard" sends `skip-3dmodel`: Dīvi never uses the textured 3D model, and texturing
  it is the most memory-hungry step (where the job died). "detailed" still makes it.
Open: the memory estimate (4.3 GB for this job) was too low for texturing on Windows; revisit
`core/feasibility` with the real run's numbers.

## Patch 0072: continuing a job uses this run's settings; memory failures in words (2026-11-16)

The founder continued the failed job after 0071. It failed again, in texturing, after 3.5 min,
saying only "Processing failed (4294967295)". Two causes:
- `engine.reattach` restarted a stopped or failed task without options, so the engine repeated
  the settings the task started with (here: still making the textured 3D model, although the
  provenance recorded `skip-3dmodel` as sent). `reattach(node, uuid, options)` now passes this
  run's options to `/task/restart`; `follow_task` gets them from `run_process`. The fake engine
  records restart options; a test continues a failed "fast" job as "standard".
- `engine.explain_failure`: when the engine's log says "ran out of memory", the error names the
  step (texturing, dense point cloud, ...) and what to do (close programs, bigger page file,
  smaller photo size), instead of the bare Windows exit code.

## Patch 0073: the record of a run lists files, never folders (2026-11-16)

The founder's first complete run (maps and the whole analysis made) ended with "Dīvi is not
allowed to read or write: ...\results\analysis\heat". The provenance step listed everything
directly in `canopy/` and `analysis/`, including the `heat` and `indices` sub-folders, and tried
to checksum them; Windows refuses to open a folder ("access denied", PermissionError), Linux says
IsADirectoryError, and the tests never had those sub-folders in a full run.
`process_workflow.analysis_files` lists the files of both folders and their sub-folders.
Continuing the job writes the provenance; the maps and analysis are already there.

## Patch 0074: pasted paths, safe saving, timing log (2026-11-20)

First patch of the after-flight plan (`claude/post-processing-plan.md` in the Claude project;
MD said yes to all recommendations: Cut and Measure become tools in an Analyse hub, Trees and
Ground editing first, OpenStreetMap and GLO-30 only on request, edits carry over by location).
- `core/typed_path.clean_path`: quotes (straight and curly), invisible marks (Properties
  dialog), `file:///` links, `~`. `PathField` shows the cleaned path at once and returns it.
- `adapters/safe_write`: `saving(path)` (write `name.part.ext`, then swap in), `write_text`,
  `write_bytes`, `swap_in`, `remove_tree`, all retrying for 6 s while Windows says the file is
  in use, then `FileBusy` (a PermissionError) naming QGIS, picture viewers, Explorer's preview
  and the antivirus. Every result writer uses it (rasters, GeoJSON, CSV, JSON, PNG, figures,
  COGs, QML, GeoPackage, report, project and work records, plan files). Settings wait 0.5 s.
- `app/timing`: `DIVI_TIMING=1` logs page builds, background jobs and the analysis steps to
  `~/Divi/timing.log`; `divi timing` prints the table, slowest first. Docs: workflow.md.
Next: 0075, the analysis split into cached stages.

## Patch 0075: measured speed-ups (2026-11-20)

Measured first, on a 4 ha synthetic map at real resolution (DSM 10 cm, orthophoto 2.5 cm,
8000 x 8000 px; `mkbench.py` in the session scratchpad, not in the repo):
- Analysis 4.0 s, of which 2.8 s was warping every orthophoto pixel onto the 50 cm grid, twice
  (canopy step and analysis). `ground_choice.onto_bands` reads all bands in one pass at about
  the grid's cell size (GDAL averages while reading) and warps that; `canopy_workflow._colour`
  keeps the last result for the same grid. Now 1.5 s.
- Export 8.4 s, rebuilt from scratch every time. `export_reuse`: each file is stamped with its
  source's size and time, how it is made and the Dīvi version; unchanged files are kept, files
  no longer exported are removed one by one (a locked one gives FileBusy -> "Close the export's
  files in QGIS"). COGs compress on all cores. First export 6.5 s, the next one ~0 s. The
  export screen says how many files were kept.
- Screens: the server builds every page in under 30 ms (timing log); the rest of the 0.2-0.45 s
  is the browser loading the page. Not worth an SPA rewrite until Windows numbers say so.
The cached analysis stages of the plan move into the editing patches, where they pay off.

## Patch 0076: the Analyse hub (2026-11-20)

Plan step 3. Cut and Measure are no longer steps of their own: the pipeline has seven engines
(Plan, Mission, Photo check, Reconstruct, Analyse, Export, Report) and step 5, Analyse, is a hub.
Old project records with a "map" stamp still load (unknown engines are ignored); `/map` goes to
`/analyse`.
- `core/analysis_catalogue`: the analyses in groups (Foundations, Cover, Climate, Carbon, Plant
  health), each with its question, switch, layers, outlines, issue codes; `headline` and
  `status` (off / not made / out of date / check / ready).
- `app/analysis_status.overview(folder)`: cards and "Check first" from the summaries and the
  provenance (capture QA, doming); out of date when a DSM/DTM/orthophoto is newer than the
  analysis (a cut, or maps made again).
- `app/tiles` + `ui/tile_route`: XYZ tiles drawn from the project's GeoTIFFs (an overview of
  about 2048 px for zoomed-out views, the file itself only when zoomed in; land-cover colours,
  the QGIS ramps for the rest, 2-98 percentile), cached in memory; a folder is reachable only
  through a random token, only its known layers. `ui/result_map.ResultMap`: Leaflet with no
  internet background, layer choice, opacity, crowns/buildings/roads, legend.
- `pages/analyse_hub` (/analyse): summary line, map beside Check first and the cards, tools
  (`pages/after.StudyArea`, `RunAgain`), and Export / Map images / Report. `pages/analysis_page`
  (/analyse/<key>): the same layout for every analysis: map, numbers, issues, the switch, files.
Measured on a 4 ha test map: the hub opens with tiles in about a second.
Next: 0077, editing Trees and Ground (with cached stages so a correction reruns only what it
affects); then land cover.

## Patch 0077: Dīvi runs OpenDroneMap itself; WebODM is not needed (2026-11-24)

The user asked to drop the WebODM install step. ODM (the engine inside WebODM, AGPL like Dīvi)
has a signed Windows setup that installs per user, so Dīvi installs and runs it directly.
- `adapters/odm_install`: one pinned version (3.6.2: URL, SHA-256, size), never "latest";
  download with progress, checksum check, reuse of a complete earlier download; quiet per-user
  install (`/VERYSILENT /CURRENTUSER /DIR=`) into `~/Divi/engine/ODM-3.6.2`; Linux `docker pull
  opendronemap/odm:3.6.2`; uninstall only inside Dīvi's folder.
- `adapters/odm_local`: finds ODM (Dīvi's folder, `DIVI_ODM`, `C:\ODM`, the usual per-user
  place, then the Docker image); its options from `opendm/config.py`; runs `run.bat
  --project-path <maps folder> results`, reading "Running <stage> stage" for the progress bar
  (a reader thread, so Cancel works during quiet stages), stops the whole process tree, explains
  memory failures; photos hard-linked (else copied) into `results/images`; work folders removed
  after success. ODM skips finished stages on a rerun, so Continue works the same way.
- `app/process_engines`: `auto` (Dīvi's engine, else WebODM), `odm`, `webodm`; an address given
  by hand always means WebODM; a job WebODM still holds is followed there. `app/engine_setup`:
  the install, shared by `divi install-engine [--setup FILE] [--remove]` and the **Install the
  engine** button (a task of its own, so a reloaded page shows its progress).
- Make maps: engine panel at the top, Advanced, Engine choice; Start, doctor and `divi engine`
  name the local engine first. Tests run a fake ODM (`tests/fakes/fake_odm.py`); a conftest
  fixture hides any real ODM on the test computer.
Not tested here: the real Windows setup (needs Windows); ODM's own run on real photos.
Next: 0078, editing Trees and Ground; then land cover.

## Patch 0078: trees and ground corrected by hand (2026-11-26)

Plan step 4 (post-processing plan, 2026-11-20). The automatic results stay as they are; hand
corrections are a list of steps in `results/edits/` replayed each time the analysis runs.
- `core/tree_edits`: `Step` (add, remove, move, set, field) found by place (nearest top within
  2 m or its crown), never by id; `apply_steps` counts what it did and the steps that found no
  tree; `measure_at` reads height and crown (8 rays to half height) for added or moved trees.
- `core/ground_edits.apply_marks`: "ground here" points (the ground meets the surface, fading over
  25 m), "not ground" areas (rebuilt from the ground around, smoothed); never above the surface.
- `core/biomass.stand_biomass`: a measured DBH makes that tree's main value Chave 2014 with the
  real stem (`route` = chave-dbh); a measured height carries no shared bias.
- `app/edits`: `EditFile` (steps, history, future: undo, redo, reset as a change), lon/lat
  storage, field tables (CSV) as `field` steps, ground marks onto the grid, `checked.json`.
- `canopy_workflow` applies the ground marks after the ground is chosen (summary
  `ground_edits`); `inventory_workflow` takes its trees from `app/tree_list.corrected` (summary
  `trees.count/edits`; `trees.csv` gains source, dbh_cm, species, notes, agb_route) and writes
  `analysis/trees.geojson`. `tree_list.preview` replays the edits on `canopy/crowns.csv` +
  `chm.tif` for the editor, without running the analysis.
- Card states `waiting` (edits saved after the analysis) and `edited`; **I checked this** turns a
  "needs a check" card ready. `after_job.apply_edits` reruns with the last run's settings.
- UI: `pages/tree_editor` (Select, Add, Move, Remove, values form, field table, tree table) and
  `pages/ground_editor` (Ground here, Not ground via Leaflet.draw, Remove a mark) beside the map
  on the analysis pages; `ResultMap.shapes` draws editor layers.
Measured on the 4 ha test map: an edit draws at once; Apply (the analysis again) 1.6 s.
Not done yet: drawing, splitting or merging crown outlines; copying edits to a new flight's maps.
Next: 0079, land cover editing (painting classes, thresholds with a preview).

## Patch 0079: land cover painted by hand, class limits with a preview (2026-11-26)

Plan step 5. Same pattern as 0078: steps in `results/edits/landcover.json`, undo/redo/reset.
- `core/landcover.paint`: painted cells get the class and confidence 100; "buildings" makes (or
  joins) a building, other classes take cells out of buildings; ids renumbered. Applied in
  `analyse_surface(painted=...)` right after `classify`, so crowns, buildings, roads, shade and
  heat all follow.
- `app/landcover_edits`: `paint` and `thresholds` steps; `LIMITS` (low_m, raised_m,
  green_threshold, flat_spread_m, building_min_m2) with ranges; the last thresholds step counts.
  `run_analysis` uses them; the summary records `landcover_edits` and the `limits` used.
- `app/landcover_preview`: the analysis's inputs (chm, colours, shadows) read once per maps
  version, then `classify` + `paint` only (0.06 s on 4 ha) into `edits/landcover_preview.tif`, a
  map layer; deleted when the corrections are applied. Matches the analysis exactly (tested).
- Card states: land cover edits make everything after the cover "waiting"/"edited".
- UI: `pages/landcover_editor` (Paint with + Leaflet.draw, Remove an area, Class limits sliders
  with throttled preview and a table of changed shares, Find what to check). Tiles: "no data" is
  now see-through (was black around the map).
Next: 0080, buildings, roads, 3-30-300 and symptoms editing.

## Patch 0080: buildings, roads, 3-30-300 and symptom checks corrected by hand (2026-11-27)

Plan step 6. Same pattern: steps in `results/edits/{buildings,roads,rule,symptoms}.json`.
- `core/surface_edits`: `BuildingStep` (draw, remove -> "tall, not a tree", height, green,
  not-green; by place, renumbered), `RoadStep` (draw = its own piece, always a road, width as
  drawn; remove = a yard), `RuleInputs` (reach, smallest green space, canopy target, not-homes,
  added homes, drawn green spaces any size, not-green areas). `analyse_surface(edits=...)`;
  `describe_buildings(heights=...)` (`height_set`); `find_roads(steps=...)`; `_near_green` now
  counts homes. Metrics gain `building_edits`, `canopy_target_pct`, `green_space_reach_m`,
  `green_space_min_m2`; the summary `hand_edits` (step counts).
- `core/symptoms.agreement`: checked crowns vs the rules (agreement, confirmed, missed);
  `tree_list.verdicts` matches checks to trees by place; `trees.csv` gains `symptom_check`;
  inventory summary `symptoms.checked_by_hand`.
- `app/map_edits`: the step builders with ranges, `Grid` (points, rings, roads as a line widened by
  distance), `load` -> `SurfaceEdits`. Card states for each file (`AFFECTS`).
- UI: `pages/map_editor.MapEditor` (shared frame: tools, hint, undo/redo/reset, status + Apply,
  clicks and Leaflet.draw shapes), `surface_editors` (Buildings, Roads), `rule_editors`
  (3-30-300 with Settings, Symptoms with Next candidate); tiles show the rule's settings and the
  agreement.
Next: 0081, export, map images and the report use and name the corrections; provenance records
them; edits carried over to a new flight of the same site.

## Patch 0081: the corrections in every output, and carried to the next flight (2026-11-27)

Plan step 7 (and decision 4: edits carry over by location).
- `app/corrections`: `describe(canopy, surface, inventory)` (one line per kind, from what the
  analysis recorded, including steps that found nothing), `files` (steps + SHA-256 per edit
  file), `write` (end of every `run_analysis`: `results/analysis/corrections.json` and the
  provenance's `corrections`; removed when there are none), `layer` (every step as GeoJSON),
  `copy` (appends another folder's steps, one undoable change per file).
- Report: "Corrected by hand" section after the results. Map images: caption gets "Includes
  corrections made by hand (see the report)." for any layer but the orthophoto. Export:
  `export_corrections` (corrections_points/lines/areas in the .gpkg, README lines).
- Hub tool "Corrections from an earlier flight" (`pages/carry_over`); CLI `copy-corrections`;
  `divi analyse` prints the corrections. Steps far off the map (non-finite coordinates in the
  map's CRS) find nothing instead of failing.
Next: plan step 8, the speed pass on MD's computer (targets in post-processing-plan.md §6).

## Patch 0082: map-making that can be followed and stopped (2026-11-29)

Found on MD's laptop (419 photos, preset detailed): the bar sat at 5% for 30 min (ODM's opensfm
stage spans 5-25% and nothing inside it was shown; the log shows 23 min of DSP-SIFT features,
then 4420 pairs at about 4.6 pairs/s); Cancel then hashed all 4.6 GB of photos for the provenance
before the page came back; a closed Dīvi left ODM working (CREATE_NO_WINDOW: its own console).
- `adapters/odm_progress`: `LogProgress(photos)` reads ODM stage lines and, inside opensfm,
  OpenSfM's own (`running ".../opensfm" <command>`, "Extracting/Skip recomputing ... features
  for image", "Matching N image pairs" then one DEBUG line per pair, "Starting reconstruction
  with", "Adding ... to the reconstruction"; strings checked in OpenDroneMap/OpenSfM at the commit
  ODM 3.6.2 builds, c5328439). Counted sub-steps get "n of N" and, after 20 s and 2%, the time
  left from the rate so far; uncounted steps say "(12 min so far)". Shown at most every 2 s.
- `adapters/proc_tree`: `start` (Popen + on Windows a job object with KILL_ON_JOB_CLOSE, so the
  whole tree ends with Dīvi, even if killed), `stop` (job terminated; then the family is
  suspended top-down and killed, three passes), `finished`, `stop_all` (atexit and NiceGUI
  shutdown), `leftovers(folder, engine)`/`stop_leftovers` (command line names the maps folder AND
  the program or command line is the engine's; never Dīvi or its parents). The old
  `odm_local.running` never matched a real ODM (its command line has "--project-path X results").
- `run_local` stops leftovers in the maps folder and says how many; an exit code of 4294967295/-1
  without an [ERROR] line is explained as "ended from outside (Task Manager)"; work kept.
- A stopped or failed run writes the provenance without photo checksums (sha256 null); a finished
  run shows the step "Record" while it hashes.
- `scripts/check.py`: pytest gets `--basetemp=<temp>/divi-pytest` (Windows refused
  `pytest-current` after the tests had passed).

## Patch 0085: the CPU speed plan, step 1: measure, and the safe saving (2026-11-29)

Plan: Claude Doc "Dīvi on the CPU: plan for faster map-making" (project doc
claude/cpu-speed-plan.md). Measured on MD's 419-photo forest survey (
detailed, i5-1135G7 4 cores/8 threads at ~2.6 GHz all-core, 32 GB): features 23 min, matching
15, cameras 27, rolling-shutter second pass 28, depth maps about 3 h (8 at a time, 3.7 min each).
- `odm_progress`: `depth_map_counts(project)` counts `opensfm/undistorted/openmvs/depthmaps/
  depth*.dmap` against `undistorted/images`; `LogProgress.depth_maps(done, total)` (25-46%,
  then "merging the depth maps" at 46%, then "filtering the dense point cloud" at 48% once
  `openmvs/scene_dense.mvs` exists; the rate counts only maps made in this run, `Part.base`;
  measured: merging 67 min, scene_dense.ply 1.8 GB);
  `timeline()` = (stage words, seconds); `engine_times()` formats them (>= 30 s, longest marked).
- `odm_local.run`: polls the depth maps every `SHOW_EVERY_S` during openmvs; the task log is
  line-buffered (it was block-buffered: the file lagged behind the screen);
  `TaskOutcome.timeline` (new, default ()) filled for completed, cancelled and failed runs.
- Provenance `engine_steps`; Make maps result "Where the time went" (`show_times`); the CLI
  prints it too.
- `SystemSpec.on_battery` (psutil) and `maps_drive` ("hdd"/"ssd": Windows via
  `Get-Partition`/`Get-PhysicalDisk` MediaType in PowerShell, cached per letter; Linux via
  /sys/dev/block/M:m/queue/rotational); notes in `assess` and rows in "Your computer".
- detailed preset: `skip-3dmodel` (Dīvi never used the textured 3D model).
Next: 0086 `divi bench`, 0087 presets from its results + cameras-first + rerun-from, 0088
faster analyses.

## Patch 0086: the ground under a closed forest; water, bare land and road outlines; quick maps (2026-11-29)

On MD's 419-photo forest survey (130 ha: closed stands up to ~400 m across, plots, a canal) the
engine's SMRF ground lay on the canopy in the stands: canopy height ~0, cover 8%, the forest
classed as grass, 1,042 trees; `seen_ground` (DSM within 0.5 m of that same ground) said 80%.
Checked offline on its DSM/DTM and colour indices (never committed): cover 41%, canopy p50 7.1 m,
p95 10.9 m, ~6,700 crowns, ground seen 34%, 32 water bodies (canal and ponds), 58 roofs.
- `core/forest_ground.py`: canopy from texture alone (`roughness` > 0.25 m in 2.5 m, share > 0.4
  in 5 m, holes < 100 m2 filled); open ground = progressive morphological filter on the 2 m block
  minimum (coarser for big maps, <= 250k cells), outside canopy, water and enclosed openings
  < 2500 m2; `span` = Laplace membrane (scipy sparse, 4-neighbour) from it; gaps = low cells
  within +1/-2 m of the span and >= 3 m below the canopy around them, then spanned again;
  `merge_engine` keeps the engine's ground unless it is > ~1 m above the span (blended over
  0.5-1.5 m). `GroundChoice` gains `spanned_pct`, `engine_on_canopy_pct`, `canopy_pct`.
  `choose_ground` returns (ground, choice, seen, canopy); seen is no longer circular.
- `run_canopy`: colour first; cells outside the orthophoto's alpha are no data (ODM's streaks);
  water (`open_water`) has CHM 0; `summarize(..., seen=)`; issues CH005 (engine ground on the
  canopy, replaced) and CH006 (>= 25% of the canopy > 50 m from seen ground).
- `core/cover_parts.py` (new): `open_water` (chromaticity spread x100 < 0.25 in 2.5 m, not grey,
  not warm and L* > 40, L* < 75, >= 100 m2, not > 1 m above the ring 2-6 m around, rim of the same
  colour grown back 1.5 m, holes < 100 m2 filled), `plane_spread` (pitched roofs are smooth),
  `pieces`, `elongated` (>= 6x and >= 40 m: no building; >= 3 m wide: paved),
  `bridges_and_crowns` (crosses water between paving on two sides far apart: bridge; < 100 m2
  ringed >= 80% by crowns, or dark olive / nearly black: leaves). `classify(..., water=)`; sand
  (a* > 2, b* > 6, L* > 60) is bare soil.
- Outlines: `analysis/water.geojson` (kind pond/canal), `analysis/bare_land.geojson`, roads in
  every profile (forest `roads=True`); maps (`VECTORS`), the Land cover page, GeoPackage export
  (`OUTLINES` table); metrics `water_bodies`, `water_m2`, `bare_patches`, `bare_m2` (land cover
  switch). Roofs drawn as their minimum rotated rectangle when they fill >= 75% of it.
- `adapters/overviews.py`: external `.ovr` via a hard link + `TIFF_USE_OVR` (the map is not
  rewritten; exFAT: straight beside it), levels 2.. until ~512 px; made after map-making (step
  "Overviews"), at the start of every analysis, and by the tile store the first time a map opens.
  `tiles`: a map is opened by one request at a time (the browser's dozen parallel tile requests
  each read the whole 695 MB orthophoto before); zoomed-in tiles read just the corner at about
  twice the tile's detail (`_corner`), so GDAL uses the overviews.
Known: a road ramp up to a bridge and grey heaps can still come out as buildings; water under
floating weed looks like grass (both correctable by hand).

## Patch 0087: the report: choose the maps, each with its exact numbers; fits a phone (2026-11-29)

The report had three fixed pictures (orthophoto, CHM preview PNG, land cover preview PNG).
- `app/report_maps.py`: `available(results)` (every `figure.layers` key but the land cover
  preview, plus `outlines:<key>` for each outline file, on the orthophoto; grouped by `GROUPS`),
  `chosen`/`choose` (`<maps folder>/report_maps.json`, `DEFAULT` until chosen), `report_maps`
  (each drawn by `figure.draw`, 170 mm at 130 dpi, legend, north arrow, scale bar, no grid).
- `figure.py`: `FigureSpec.outlines` and `OUTLINE_STYLES` (crowns, buildings, roads, water,
  bare land) with a legend; `crowns=True` still works.
- `core/map_stats.py`: `spread` (exact), `Streamed` (two passes block by block: Chan et al.
  merge for mean/sd, 20,000-bin histogram for percentiles interpolated like numpy, within one
  bin), `class_areas`, `height_bands`. `app/map_stats.py`: `raster_numbers` (whole below 20 M
  cells, else block by block; rgb: size, cell, area with alpha), `outline_numbers` (areas in the
  map CRS, height/width/length/diameter/floors, kinds); cached in `analysis/map_stats.json` by
  file size + mtime. `core/report_tables.py` turns them into rows (cm for m, m² and ha).
- `report_html`: one map per row with its tables; every `td` has `data-label`; under 640 px the
  tables stack (two-column tables stay one line per row), paddings shrink, the print button is
  full width. Checked at iPhone 13 width: no sideways scrolling.
- `report_data`: `pictures`, `PICTURES`, `ortho_picture` removed; `ReportData.maps`.
- `surface_workflow._polygons`: one feature per id (its pieces as a MultiPolygon); roofs drop
  slivers under 1 m² cut off from the roof (the stand-in had 59 outlines for 58 buildings).
- Report page: "Maps in the report" checkboxes by group, All maps / None.

## Patch 0088: the report says what it is doing; a quarter of the size (2026-11-29)

MD ticked all 27 maps and pressed Make the report: it worked (26 MB, written after about two
minutes: the first full reads of the surface and ground models), but the page showed nothing
meanwhile, so it looked broken.
- Report page: the button is disabled and a notification says "Making the report: map 5 of
  27: Ground height (DTM)" (`progress` callback: `save_record` -> `write_record` -> `gather` ->
  `report_maps`, polled by a 0.5 s timer). The page text says the first report with the
  surface or ground model takes a minute or two.
- `report_maps`: figures as JPEG (quality 88, 4:4:4) except land cover (PNG):
  `ReportMap.image`/`mime` (was `png`); about 7 MB for 24 maps instead of 26 MB for 27.
- Colour indices and the vegetation mask: no data beyond the photos (the black rim counted as
  data in tgi and the mask; the mask's share is now of the photographed area). The mask is
  titled "Green vegetation (1) from the colours, the rest (0)", greens, 0-1.

## Patch 0089: `divi bench`, which engine settings are faster here (2026-11-30)

MD's 419-photo forest survey took ~6.5 h with `detailed` (depth maps 4.4 h, camera placement
1.4 h of which rolling-shutter 27 min). Step 1 of the CPU plan: measure before changing presets.
- `core/bench.py`: `CHANGES` (cloud-medium, skip-geometric, no-rolling-shutter, sift,
  neighbours-10, features-8000), `MORE` (triangulation, gapfill-1, only with `--try`), `Limits`,
  `Measure`, `judge(base, run, before)` (held to the baseline, time against the run before:
  kept changes accumulate, so the last kept run is all of them together), `table`.
- `app/bench.py`: `pick_photos` (nearest the median position, capture order kept; middle of the
  capture order without positions), `place` (hard links, else copies), `measure` (provenance:
  engine time, steps, placed photos, reprojection; canopy summary: cover, trees; crown
  outlines: median height; orthophoto area by its alpha), `run_once` (resumable through
  `bench_result.json`), `run_bench` -> `bench.md`, `bench.csv`. Heavy analyses switched off.
- `ProcessRequest.tuning` + `core.processing.tuned`: engine options laid over the preset for
  one run (unsupported ones listed as dropped, the change noted); saved with the job settings.
- CLI `divi bench FOLDER --out OUT [--photos 80] [--preset detailed] [--try a,b] [-r]
  [--profile forest]`. `ConsoleReporter` (was `_ConsoleReporter`) is shared.
Next (0090): presets from MD's bench table; cameras first (`end-with opensfm`) with a check
before the long part; `rerun-from` when only later steps change.

## Patch 0090: the bench table without blank lines on Windows (2026-11-30)

`app/bench._csv` wrote `\r\n` line ends and the text write turned them into `\r\r\n` on
Windows: a blank line after every row, and the bench test failed there. Now
`lineterminator="\n"`, as `capture_workflow` and `wpml/sheet` already do.
Next (0091): presets from the bench table; cameras first; `rerun-from`.

## Patch 0091: the bench judged fairly; standard is the measured winner (2026-11-30)

MD's first bench (80 photos, `detailed`, the 4-core laptop): the run with
`pc-quality medium` was stopped part-way and started again, so ODM skipped the camera step and
part of the depth maps and the bench recorded 24 min (really about 59). Every later change was
timed against those 24 min and read as slower ("saves only -90%"). ODM's own stage times
(`results/benchmark.txt`) per run, all with `pc-quality medium` except the first:

| Run | Cameras | Point cloud | Total |
|---|---|---|---|
| detailed (high) | 11.8 min | 41.3 min | 64 min |
| medium + skip-geometric | 10.3 | 26.4 | 46 |
| medium + no rolling shutter | 7.2 | 36.9 | 53 |
| medium + sift | 6.0 | 28.7 | 44 (orthophoto -1.4%: out) |
| medium + 10 neighbours | 9.6 | 37.2 | 57 |
| medium + 8,000 features | 8.7 | 36.7 | 55 |

The point cloud barely depends on the depth-map size here (41 -> 37 min at a quarter of the
pixels); one refinement instead of two saves 29% of it. The medium + skip-geometric run is itself
the combined test: all six measures within the limits of detailed.
- `standard` = `pc-quality medium` + `pc-skip-geometric`, surface model at 2x GSD (was 4x): exactly
  that run. `detailed` unchanged (texts: about 40% slower, the same canopy numbers).
- Bench (`app/bench.py`; writing in `app/bench_report.py`): each change on its own on top of
  the reference, timed against the reference (one bad run misjudges only itself), then the kept
  ones together (`together/`; if out of limits, the biggest saver alone). `--base` takes
  changes as given (reference folder `baseline+<keys>`). A run starts from an emptied folder.
  A result is reused only with the same preset, options and photo folder (`divi_work.json`) and
  when its engine log shows no continued work (`continued`: "already done", "not rerunning").
  "took 90% longer" instead of "saves only -90%". Columns for the camera and point cloud
  steps; a second table inside the point cloud.
- `LogProgress.cloud_parts` -> `TaskOutcome.parts` -> provenance `engine_parts`: depth maps,
  merging, filtering. Needed to see what the 37 min of point cloud are.
- `MORE` gains `no-gpu` (only with `--try`): ODM logged "CUDA drivers detected" (on Windows it
  only looks for `nvcuda.dll`) and ran OpenMVS with `--cuda-device -1`; whether a card did the
  depth maps is not known (the earlier probe saw Intel Iris Xe). `--no-gpu` makes it `-2`, the
  processor, from the start.
Next (0092): cameras first (`end-with opensfm`) with a check before the long part; `rerun-from`
when only later steps change; then what the point cloud's parts show.

## Patch 0092: the camera positions first; maps made again are made anew (2026-11-30)

- Cameras first (local ODM only): `ProcessRequest.cameras_first` (not in `SETTINGS`, so a
  continued job goes on to the maps), the switch `cameras-first-switch` under the presets,
  `divi process --cameras-first`. `app/process_local.make_here` (the local branch moved out of
  `process_workflow`, which was at 400 lines) adds `end-with opensfm`; `run_local` does not tidy
  after an early stop; the job step `cameras` (between `uploaded` and `processed`); the outcome
  has `status == "CAMERAS"`, `completed == False` and `ProcessOutcome.cameras` (`CameraCheck`:
  `summarize_reconstruction` of `opensfm/stats/stats.json`, the photos missing from the shots of
  `opensfm/reconstruction.json`). Provenance: `reconstruction` from the cameras, `cameras:
  {not_placed}`. The screen shows the verdict "Camera positions found: check them", the photos
  not placed and *Continue: make the maps* (`continue-maps`, a resume of the folder).
- Remaking maps in a folder (`core/rerun.py`): ODM skips any step whose output exists, also after
  an earlier step was redone, so a second run with other settings mixed new and old maps
  silently. `results/divi_engine.json` (options sent, photo names) is written before each run;
  `rerun()` gives nothing (same photos and settings of a stopped run), `rerun-from <stage>` (the
  first step a changed setting reaches, `STAGE_OF`; unknown settings count as the first step) or
  `rerun-all` (other photos, camera settings, a finished and tidied run, or an unrecorded run
  that is not a resume). The fake ODM understands `--end-with`, `--rerun-from`, `--rerun-all`
  and writes OpenSfM's stats and reconstruction (`FAKE_ODM_UNPLACED` leaves photos out).
Next: the point cloud's parts from a real run (`engine_parts`) decide the next speed step.

## Patch 0093: a run stopped before its first stage (2026-11-30)

`LogProgress.timeline()` zipped the stages with their ends, one more than the stages when there
was none: a run cancelled before ODM printed its first "Running ... stage" line (a slow start on
Windows) raised `ValueError: zip() argument 2 is longer than argument 1` instead of saying it
was stopped (`test_a_run_can_be_stopped` failed on MD's laptop). An empty timeline now.

## Patch 0094: one map-making job at a time; the cut area checked first (2026-12-01)

MD ran the bench re-run in a terminal (22:50) and the full survey in Dīvi (23:36) at once: both
at half speed, the bench's numbers worthless. And the survey's "Area to cut by" was
`divi_project.json` (no area: the maps would have come out uncut after hours, with a warning).
- `adapters/engine_lock.py`: `one_at_a_time(lock, folder, waiting, should_cancel)` around the
  local engine (`process_engines.run_local` -> `_run_local`); the lock is
  `engine_lock_file()` = `~/Divi/engine.lock` (pid, the program's start time, folder, since),
  taken with `O_EXCL`; a holder whose program is gone or whose start time differs (a reused
  number) is taken over. Waiting is said once (`info` + progress "waiting for the other
  map-making job to finish"); Cancel while waiting gives CANCELED. Tests get their own lock
  (autouse fixture in tests/conftest.py).
- `clip_workflow.area_problem`: the project record by name, or `area_from_file` failing; used by
  `build_request` (UI) and `divi process --clip`.
- Bench: a stored run that did not finish is made again ("it did not finish the last time").

## Patch 0095: old overviews no longer show; the graphics cards are named (2026-12-01)

MD's full survey on `standard` with cameras first (`engine_parts` for the first time), against
the `detailed` run of 2026-11-29 (old `map_stats.json`):

| | detailed | standard |
|---|---|---|
| Camera positions | 85 min | 79 min |
| Point cloud | 4.38 h | 2.45 h: depth maps 2.16 h, merging 2.5 min, filtering 15 min |
| The rest | 1.0 h (with the 3D model) | 34 min |
| Total | 6.8 h | 4.3 h |
| Crowns, median height, largest | 6,906, 9.42 m, 3,865 m2 | 6,828, 9.45 m, 2,819 m2 |
| Canopy, buildings, water bodies | 45.8 ha, 60, 13 | 46.0 ha, 60, 15 |

Camera check: 419 of 419 placed, one model, 1.10 px, 2.2 m from the GPS. The DensifyPointCloud
command has `--min-resolution 640`: medium's 504 px is already raised to 640, so `pc-quality
low` cannot save anything; the depth maps are the lever left (graphics card or fewer photos).
- Stale overviews: `results/analysis/landcover.tif.ovr` from 2026-11-29 sat beside the
  landcover.tif made today, and GDAL takes `<map>.ovr` for any map of that name: every
  zoomed-out view, report figure and reduced-size read showed the old map. Now
  `safe_write.swap_in` drops `<map>.ovr` when it replaces a .tif; `overviews.forget/
  forget_stale` remove overviews older than their map (or of a map that is gone), in `build`,
  `prepare`, `figure._read` and after every local engine run (ODM rewrites maps on
  `rerun-from`); `build` stamps the new `.ovr` with `os.utime`.
- `SystemSpec.graphics` (`adapters/graphics.cards`: `Win32_VideoController` names on Windows,
  `nvidia-smi` anywhere; cached), in the provenance, `divi doctor` and the computer rows.
- UI editor tests: `APPLY` 300 s (Apply re-runs every analysis; MD's check ran during a survey).

## Patch 0096: the depth maps where the engine can make them (2026-12-01)

MD's laptop has no NVIDIA card (Intel Iris Xe); other users will have every kind. ODM makes depth
maps on a card only through CUDA, and asks for one whenever `nvcuda.dll` exists.
- `core/processing.for_graphics(opts, cards, supported)`, for the local engine only (a WebODM
  elsewhere has its own cards): cards known and none NVIDIA -> `no-gpu` and a note; an NVIDIA
  card -> a note naming it; cards unknown, or `no-gpu` already chosen (`divi bench --try
  no-gpu`) -> unchanged.
- `core/rerun.CONTROL` gains `no-gpu`, `max-concurrency`: they change how, not what, so a job
  continued after this patch (its record has no `no-gpu`) is not made again.
- `process_local`: "Falling back to CPU" in the engine log (OpenMVS failed on the card) -> a
  warning to update the NVIDIA driver. The fake ODM prints it with `FAKE_ODM_GPU_FAILS`.
- `process_workflow.py` is at 399 lines: the next addition there needs a split first.

## Patch 0097: training data for BrODi (phase 1 of its plan) (2026-12-03)

MD decided (2026-12-03): BrODi is paid, split by size: Nano and Tiny free (the advertisement,
field use), Small, Medium, Large paid (office use). Plan: project doc `claude/brodi-plan.md`.
Phase 1 is Dīvi work only: labels from Dīvi's results and corrections, and the test set.
- `core/labels.py` (pure): BrODi's categories (ids fixed: 1 tree, 2 building; 3-11 areas),
  `FROM_LANDCOVER` (Dīvi's codes; low objects, ground of unknown colour and no data say
  nothing; cropland never from rules), `split_of` (test = checked; val = one 4x4 block in ten),
  `LICENCES` (private, brodi, cc-by-4.0; `SHAREABLE` excludes private), `check()` (categories,
  split marks, a tile in two splits, licence, divi fields, labelled classes, annotations: image,
  thing category, labelled for it, source, outline and top within the tile; warnings: no test
  tiles, private tiles).
- `app/labels_sources.py`: trees (tops from `analysis/trees.geojson` with `source`; crowns from
  `canopy/crowns.geojson` simplified by 25 cm, the crown containing an auto or edited top; an
  added tree gets a circle of its crown size, `outline: estimated`; no inventory: the crowns
  with their own tops), buildings (`analysis/buildings.geojson`, `rule`), `results_of`.
- `app/labels_export.py`: tiles of 512 px at 10 cm from the orthophoto's top-left (maps kept
  open; stale overviews forgotten first), skipped below half a picture (alpha, or the
  orthophoto's bounds for 3-band ones); JPEG q95 4:4:4, 16-bit height PNG (cm, 65535 none) from
  `canopy/chm.tif` (50 cm), 8-bit semantic PNG (roads from `roads.geojson` over paved or bare
  ground); things clipped to the tile (`cut`), tree top as keypoint (visibility 0 off the tile);
  reference areas -> test, all `hand`, `checked` = every rule class; painted land cover ->
  `semantic_hand_pct`. Replaces an earlier export in the folder, refuses a folder with other
  files. About 0.6 min for 130 ha on a 9 ha random stand-in here.
- `divi labels export <maps> [--out] [--site] [--licence] [--reference]`, `divi labels check`.
  Export page: card `labels-card` (licence select, reference file, `labels-button`); job
  `after_job.run_labels_job` writes to `<maps>/brodi_labels`. Docs: `docs/field/brodi-labels.md`.
Next in phase 1: scoring Dīvi's rules against the test tiles (crown precision/recall at IoU 0.5,
tree-top F1 within 1.5 m, IoU per area class) as the baseline BrODi must beat.

## Patch 0098: filelock 4.3.3 for the weekly security check (2026-12-08)

The weekly Security run (Monday, `schedule`; nobody ran anything) failed on 2026-12-07: 30
advisories published for filelock 4.2.4, all fixed in 4.3.0 or earlier. Dīvi does not use
filelock; it comes with the `trees` extra (deepforest: torch, huggingface-hub) and with the dev
tools (pre-commit: virtualenv). `uv lock --upgrade-package filelock` (4.3.3); nothing else moves.
pip-audit on the new lock, as the workflow runs it: no known vulnerabilities. The run on GitHub
passes once main has this lock (a push that changes `uv.lock` runs it again).

## Patch 0099: the automatic analysis scored where a person checked it (2026-12-11)

Phase 1 of the BrODi plan, part 2: the baseline BrODi must beat, and an accuracy assessment of
the maps. `divi labels score MAPS --reference checked.kml [--crowns drawn.shp]` and **Score the
automatic analysis** on the BrODi card write `scores.json` and `scores.md` beside the labels.
Scored at map level inside the reference areas (not per tile: no edge effects at tile borders):

- `core/scores.py` (pure): tops paired closest first within 1.5 m (scipy KD-trees), crowns at
  IoU 0.5 (shapely STRtree), areas by a confusion matrix (IoU, user's and producer's accuracy,
  overall, mean IoU); only what lies inside counts (a top inside paired to a tree just outside
  is neither right nor wrong).
- `app/labels_score.py`: tops of `canopy/crowns.csv` (automatic, never corrected) against
  `analysis/trees.geojson` (corrected); heights against those measured in the field; crowns only
  against crowns drawn by hand (Dīvi has no crown-outline editor); land cover before against
  after the corrections. Refuses a part whose corrections were changed after the last analysis
  (SHA-256 of the edit files against `analysis/corrections.json`); warns where nothing was
  corrected inside the checked areas (a perfect score by construction).
- The analysis now keeps `analysis/landcover_automatic.tif` (the classes before painting and
  building corrections; `SurfaceResult.automatic`), removed when nothing was corrected. Maps
  painted before this patch need one more analysis run before their areas can be scored.
- Fixed from 0097: the labels read `height_corrected_m`/`crown_diameter_m` from `trees.geojson`,
  which has `height_m`/`diameter_m`: trees carried no values and added trees got the 3 m circle.
- `process_local.Reporter` declares `warn` (0096 called it; only mypy on app/ saw it).
Next: MD corrects about 20 ha in the editors, then scores them; the scores go into the plan.

## Patch 0100: a farm is mapped as a farm (2026-12-24)

MD's 35 ha of fields (mustard, green crops, ploughed plots; farm profile) came out 39.3 % paved:
grey alluvial soil, neither green nor warm brown, fell to the "grey = paved" rule, and the town
measures then found 33 km of "roads" along the field ridges.
- `Profile.grey_is_soil` (farm): grey ground farther than `landcover.YARD_M` (10 m) from a
  building is bare soil; a road raised on an embankment stays paved. Replayed on MD's land
  cover: paved 39.3 % -> 0.5 % (1654 m2, all by buildings), bare soil 1.5 % -> 40.4 %.
- `Profile.not_here` (farm: roads, street shade, 3-30-300): added to the switched-off analyses in
  `run_analysis`, so they are skipped, trimmed and listed as switched off; farm `roads=False`.
- The ground warning CH005 says "tree cover", not "forest".
Next (0101): fields one by one: outline each plot; its area, % green crop, % yellow-flowering,
% bare or ploughed, crop height.

## Patch 0101: a farm's fields one by one, drawn by hand (2026-12-25)

- `core/fields.py` (pure): per field on the 0.5 m grid, shares of green crop (grass and
  shrub classes: on a farm crops over 0.3 m are "shrubs"), in flower (yellow: Lab hue 70-105,
  chroma > 40), bare, water, tall things; median plant height; a state by colour.
- `app/fields_workflow.py`: fields drawn by hand, given once with `divi fields MAPS --drawn
  FILE` (kept in `edits/fields.geojson`; `--forget` drops them), described every time
  `run_analysis` runs with `Profile.fields` (farm). Without them the summary says how to give
  them. Rasters read through GDAL's warper (average): a boundless windowed read samples instead.
- Automatic outlines were built and dropped: ridges as straight lines (median difference in
  Lab, averaged along 6 m in 12 directions, strongest minus mean over its 11 m median), seeded
  watershed, joins. 50 of 71 outlines clear on a 250 m sample of MD's 35 ha farm survey, but
  12 of 527 on the whole survey (busy seedling plots, faint grass ridges). A detector comparing
  a line with both sides broke at every ridge junction. Field boundaries: a BrODi task.
- `app/map_files.py`: `write_raster`, `squared`, `write_outlines`, moved out of
  `surface_workflow.py` (kept there under their old names).
- UI: "Fields" outline on the land cover map; "Fields" and "Field states" tiles; `fields.csv`
  in the files list.

## Patch 0102: Home, Set up, and three phases (2026-12-25)

- Walked through as a new user: no landing page, phases mixed, set-up repeated on screens.
- `journey.py`: each step has a phase (before / flight / after). The top bar is Home plus
  Before the flight, Flight, After the flight (Dīvi Maps: its five screens). A screen shows
  the steps of its own phase only (`phase-steps`) and its place, "After the flight, step 3 of
  6", in place of "Step 5 of 7". Back/Next and the Continue button carry no numbers.
- `pages/home.py`: Home, the landing page: Continue (the next action; set-up first for a new
  user), Projects, the three phases with their steps (done ticked, the next one marked), a
  set-up card, the privacy line. The computer check, sample panel and safety note moved off it.
- `pages/setup.py` (`/setup`, in both programs): the sample mission from the phone, then a
  button on to planning; the computer check with the engine row; the "Before you fly" caution.
- `progress.next_action`: step 0 goes to `/setup` ("Set up"); labels without step numbers.
- Tagline "Fly. Analyse. Decide." (British spelling, as the rest of Dīvi).
- The fixed footer was checked in a real viewport: the page leaves room for it; the strip seen
  mid-page was an artefact of full-page screenshots.
Next (0103): the project remembers its folders, asked once. (0104): misplaced content (cut
area and what to measure on Make maps, "After landing" on Fly), old names in screen text
("step 1 (Plan a flight)"), Next only when the step is ready, the plan map default.

## Patch 0103: a folder given once is not asked for again (2026-12-25)

- `PathField(remembered=True)`: with a value, the box folds into one line (the folder and a
  Change button, markers `<m>-known`, `<m>-change`); Change opens the box and its hint again.
- Used for the project's photo folder (Check my photos, Make maps) and maps folder (Make maps:
  continue a job, Analyse, Export, Map images). New outputs and optional files keep the box.
- Tests: `tests/ui/test_known_folder.py`; `uihelpers.set_text` presses Change first, as a
  person would.
Next (0104): misplaced content, old names in screen text, Next only when ready, plan map default.

## Patch 0104: each thing on the screen where it is done (2026-12-25)

- Make maps: "What did you map?" is out of Advanced, beside the quality presets; the cut,
  measure switches and tree inputs are gone from it (Analyse, Run the analyses again, has them).
  The job still measures with the remembered switches and DeepForest when installed.
- "After landing: copy to ONE folder" moved from Fly to the top of Check my photos.
- Forward buttons: "Next: X" (solid at the foot) once the screen's work is done, else a quiet
  "Skip to: X" with a tooltip; it turns to Next by itself when the work is done there.
  `journey.ready()`; Fly, Export and Map images never block.
- Old names: `divi` commands on Fly, "Make one on Plan a flight", new maps folders end in
  `_maps` (were `_avispria`; old folders still open: nothing looks for the suffix).
- Plan: the coordinate example is neutral (51.4769, -0.0005) and points to drawing on a map.

## Patch 0105: an honest baseline: tops as found, test tiles wholly checked (2026-12-25)

- Tree tops: a building corrected by hand (painted or drawn) takes the tops under it out of
  `canopy/crowns.csv`. The analysis now keeps the tops the rules found before that,
  `canopy/crowns_automatic.csv` (only when buildings were corrected), and the score uses it:
  a top on a roof counts against the rules instead of vanishing. Trees are not scored while
  building or land cover corrections wait to be applied.
- Test tiles: laid over each checked block (`core.labels.block_tiles`: as many whole tiles as
  fit, overlap at most a quarter tile, 3 x 3 on a 150 m block), `divi.block` in place of
  row/col. Grid tiles touching a block (over 1 m2) are left out. A block narrower than a tile
  gives a warning. `labels_files.py` holds the COCO dataset and README writers.
Next (0106): the checked blocks on the editor maps.

## Patch 0106: the checked blocks on the editor maps (2026-12-25)

- `app/checked_areas.py`: `keep_checked` copies a blocks file (KML, KMZ, shapefile, GeoJSON)
  to `results/edits/checked_areas.geojson`, one feature per polygon (`block`: 1..n, touching
  blocks stay apart); `checked_file`, `forget_checked`.
- Shown: `VECTORS["checked"]` (dashed white, not clickable: outlines never take an editor's
  click now) on the Analyse map and on every analysis page, tree pages included.
- Given: Analyse tool card "Areas you check in full (for BrODi)" (`checked_card.py`) and
  `divi labels areas MAPS [FILE] [--forget]`.
- Used: export and score take the kept blocks when no file is given (`labels score` no longer
  needs `--reference`). Export numbers test tiles by the file's blocks.

## Patch 0107: the planned area, kept and used to cut (2026-12-25)

- Every plan from the screen keeps its area as `survey_area.kml` (new, `write_area_kml`) beside
  `survey_area.geojson` and the missions. The mission .kmz holds only waypoints; choosing one as
  an area now says to use survey_area.kml from the same folder.
- Cut card (Analyse, Study area; Make maps no longer has it): "Use the area of my flight plan"
  (`clip-planned`) when the last plan's folder holds the area (`process_trees.planned_area`).
Next (0108): the farm profile made real (summary, per-field states, weak patches).

## Patch 0108: a farm gets its own page: Fields and crops (2026-12-25)

- Catalogue: `Analysis.profiles` (None: every profile); "fields" (group "Farm", first) is made
  for farms only. The overview leaves out cards a profile does not make (`profiles`) and the
  profile's `not_here` (a farm's roads, street shade, 3-30-300 are gone, not "off").
- `core.fields.whole_farm`: the whole map read as one field; `Field.crop_top_m` (p90).
  `run_fields` always returns `farm`, fields drawn or not; the card reads "N% crops" until
  fields are drawn, then "N fields".
- Fields are corrections now: `edits/fields.json`, a `draw` step each (`fields_workflow.drawn`,
  `keep_drawn(..., replace=)`; the CLI replaces, the screen adds). `edits/fields.geojson` from
  0101 is no longer read.
- `pages/field_editor.py`: draw (polygon, square), remove (click inside, `field_at`), add a file;
  the page shows farm tiles (`analysis_section.farm_tiles`) and field tiles.
Next (0109): weak patches inside each field; then the town profile.

## Patch 0109: weak patches inside each field (2026-12-26)

- `core.fields.weak_patches`: per field, blocks of 5 m (aligned to the field's box), mostly in
  the field; THIN if plant share < field median - 0.30, LOW if median plant height < half the
  field's (field's >= 0.3 m); groups under 2 blocks dropped; bare/flooded fields (plants < 30 %)
  none. Returns the cell mask (bits) and each field's share.
- `run_fields` writes `analysis/weak_patches.geojson` (field, area_m2, why), `weak_pct` per
  field (CSV, GeoJSON), summary `weak_patches`, `weak_ha`. Map layer "Weak patches", tile.
Next: the town profile (summary, zones, places to plant).

## Patch 0110: a town gets its own page: Town and zones (2026-12-26)

- `app/drawn_areas.py`: drawn areas of any kind (edit file of `draw` steps, `keep_drawn`,
  `labels_of`, `read_maps`); fields_workflow uses it.
- `core/zones.py`: `zone_stats`, `whole_town` (canopy, green, sealed = paved + buildings, green
  roofs green; buildings, water, bare; median building and tree height; `meets_30`).
- `app/zones_workflow.py` (`edits/zones.json`, `analysis/zones.geojson|csv`, summary `zones`
  with `town`), `Profile.zones` (urban), `divi zones MAPS --drawn | --forget`.
- Catalogue "zones" (group "Town", urban only). `pages/drawn_editors.py` (was field_editor.py):
  `DrawnAreaEditor`, `FieldEditor`, `ZoneEditor`. `analysis_section.town_tiles`.
Next (0111): places to plant in a town.

## Patch 0111: places to plant in a town (2026-12-26)

- `core/planting.py`: open ground (soil, grass, ground, paving) off the roads, >= 3 m from a
  building, >= 5 m from tree canopy and the map edge, 1 m of open ground round it; best cell
  per half-spacing block, then greedy at >= 8 m, at most 2000; score = heat rank (0.5 without) + 0.5 by a road
  (<= 10 m) + 0.3 near a building (<= 15 m) - 0.2 on paving.
- `app/planting_workflow.py`: reads landcover, roads.geojson, heat/heat_index.tif; writes
  `places_to_plant.csv` (lon, lat, why) and `.geojson` (4 m crowns); `places_in` counts per zone.
- Towns: heat now runs before places and zones; zones.csv gets `places_to_plant`. Map layer and
  tile on Town and zones. Other profiles remove the files.

## Patch 0112: a fourth profile, River, canal or pond (2026-12-26)

- `Profile` "water" (low 0.3 m; roads and buildings; no street shade, no 3-30-300),
  `Profile.water`. `core/waterbodies.py`: open-water components >= 50 m2, holes filled; inside:
  floating (green, < 0.5 m), chars (soil, ground), islands; kind by touching two map sides or
  length >= 5 x width; width = filled area / (shoreline / 2), shoreline not counting the map
  edge; banks: trees within 10 m, green and built within 30 m.
- `app/water_workflow.py`: `water_bodies.geojson|csv`, summary `water_bodies` (totals, banks
  weighted by shoreline). Catalogue "water" (group "Water", water profile only), tiles, layer.
Decided by MD (2026-12-26): water profile for rivers and ponds both; comparing two surveys
after the basics; a corridor flight plan (MD sets its width).
Next (0113): water flight planning: more overlap, glint warning, corridor along a drawn line.

## Patch 0113: what to analyse, chosen after the flight, any kinds at once (2026-12-26)

- MD: the goal does not belong before the flight; one survey may be analysed for all four.
  The Plan screen's flight type (flat map, 3D, object) stays: it sets overlap, crosshatch, tilt.
- `core.profiles`: `KINDS`, `kinds_of`, `combine` (any of the four; limits: min heights, max
  ground window; analyses any kind wants; grey is soil for a farm without a town), `profile`
  parses "farm+water" or "water,farm", `known`. `Profile.name` is a str.
- `pages/kinds_picker.py`: `KindsPicker` (four tick boxes, at least one), `chosen()`; state
  `analyse_kinds` (remembered). On Check my photos and in Run again; Make maps shows it.
- Overview: a card shows when any chosen kind is among `Analysis.profiles`. CLI `--profile`
  takes "+"-joined kinds.
Next: colour indices made meaningful (units, classes, explanations), then the research roadmap.

## Patch 0114: colour index maps that mean something (2026-12-26)

- MD: index maps are calculations, not true bands; a new user needs their purpose, use and a
  meaning beyond a colour gradient.
- `core.indices`: `green_cover` (% plants within 5 m, from the vegetation mask),
  `greenness_rank` (GCC rank among this flight's plants, 0-100; NaN off plants), `Guide` and
  `GUIDE` for every index (what, use, read, limit, unit, experimental), `MAIN` order.
- `inventory_workflow._indices` writes `green_cover.tif`, `greenness.tif`; summary
  `green_cover`. `figure.index_layer`: plain titles, units, `low_text`/`high_text` on the legend;
  the main ones first, experimental marked; the bare vegetation mask is no longer a map layer.
- `pages/index_guide.py`: "How to use these maps" and a card per index on its page.

## Patch 0115: honest wording from the research (2026-12-26)

- "Heat exposure" is "Sun and brightness (not temperature)" on screen, layer, switch, report.
- Biomass: "indicative, from height and crown; not a carbon inventory without field plots".
- 3-30-300: "30% canopy (measured)", "300 m to green space (estimated)"; the 3 not measured.
- Ground seen under 50 %: heights may be underestimated by metres (give an outside ground).
- Tree tops: upper-canopy trees only. Open water: grey, muddy water and glare can be missed.
- River width tile is "Mean equivalent width" (chars bias it). `Field.over_water` (water
  >= 30 %): crop heights there are above the water.
Next: tilted passes in the planner and a ground-support confidence layer.

## Patch 0116: tilted pass and where heights can be trusted (2026-12-26)

- Flat maps: switch "Add a tilted pass across the lines" (`--tilted-pass`). A second plan at
  right angles, camera 25 degrees (`TILTED_PASS_DEG`), overlap 70/50; missions `<name>_tilted_NN`.
  About a third more photos. `plan_report.json` has `tilted_pass`; result tile "Tilted pass".
- `core.ground_sources.height_trust/trust_shares`: 1 ground seen within 10 m, 2 within 10-50 m,
  3 farther; all 1 for a ground from a file. Writes `analysis/ground_distance.tif` (map layer
  "Where heights can be trusted") and `analysis/height_trust.tif` (coloured classes, for GIS).
- Inventory summary `height_trust` (shares of canopy >= 2 m); report methods say them.
- To verify in the field: one flight with and one without the tilted pass, compare doming.

## Patch 0117: crop height from the right floor (2026-12-26)

- `core/crop_height.py`: `align` lines a bare-soil surface up on roads/roofs outside the fields
  (median shift, LoD95 = 1.96 x robust sd; 200 cells needed); `crop_heights` per field: bare
  soil, else water of a flooded field (20 cells, 5 %), else the ground model (CHM).
- `app/reference_surface.py`: keeps a dsm.tif or maps folder on the analysis grid as
  `reference/bare_soil.tif`. `Maps.dsm` added. `fields_workflow.save_fields`.
- Fields: `height_from` column; summary `crop_height_from` {fields, reference}; tile "Crop height
  from"; card "Bare soil for the crop height"; CLI `--bare-soil` / `--forget-bare-soil`.
- To verify in the field: a bare-soil flight and a crop flight over the same farm.

## Patch 0118: grey water and river widths across (2026-12-26)

- `cover_parts.open_water`: grey uniform pieces are water where the DSM is an interpolated
  sheet (`_unmatched`: plane spread < 5 mm, level within 0.3 m). Only with a DSM. Untested on
  a real grey river.
- `core/waterbodies.py`: `Transect`s every `STATION_M` (20 m) along the ridge of the distance to
  the banks, at right angles, walked bank to bank; dropped off the map or into no data.
  WaterBody gets width_median_m, width_p10_m, width_p90_m, stations.
- `analysis/river_widths.geojson` (lon/lat lines), summary narrowest_river_m and stations, tile
  "Narrows", map layer "River widths". Not yet in the QGIS export (lines not supported there).

## Patch 0119: water flight planning (2026-12-26)

- `core/corridor.py`: a lone drawn corridor line is flown section by section (simplified at a
  quarter of the width, blocks extended past bends). `AreaPiece.centre_line`, PlanRequest
  `corridor_line`/`corridor_width_m`, PlanForm `corridor_line` (JSON) from `AreaMap.corridor()`.
- "Over water" switch: overlap at least 85/75 (`WATER_FRONT/SIDE`), `core.sun.describe_glint`
  card on the result (sun above 90 - half diagonal view - 10 degrees). Report keys `corridor`,
  `over_water`. `CameraProfile.half_diagonal_view_deg`.
- To verify in the field: a corridor mission along a canal; glint hours against the photos.

## Patch 0120: change since an earlier flight (2026-12-26)

- `core/change.py`: `stable_ground` (road/roof in both, else low ground), `align` (whole-cell
  shift search up to 3 m by least NMAD, then median dz; LoD95 = 1.96 NMAD), `height_change`,
  `transitions` (water/land, trees lost/gained).
- `app/change_workflow.py` -> `analysis/change/height_change.tif`, `change.tif`, summary
  `change`; CLI `divi change MAPS EARLIER`; Analyse tool "Compare with an earlier flight";
  layer `height_change` (`LayerInfo.centred`: colours centred on zero).
- Not yet: M3C2 on point clouds, per-cell LoD, the change in the report.

## Patch 0121: colours of two flights made comparable (2026-12-26)

- `core/colour_match.py`: `fit_bands` (per-band line earlier -> now on stable ground, refitted
  without the worst 10 %), `matched`, `green_change` (GCC points, LoD95 = 1.96 NMAD on stable).
- `change_workflow._colour`: earlier orthophoto moved like the heights, matched, compared on
  plants (grass, shrub, tree then or now) -> `analysis/change/greenness_change.tif`, summary
  `change.colour`; layer `greenness_change` (centred).

## Patch 0122: the change in the report (2026-12-26)

- `core/report_change.py`: `change_numbers` (table rows) and `change_methods` (one paragraph);
  `report_html._change` section after Results; methods gain "Change since an earlier flight".
- Report maps DEFAULT add `height_change`, `greenness_change` (only drawn when present).
- The earlier flight is named by its folder name only (no local paths in a shared report).

## Patch 0123: accuracy against checkpoints (2026-12-26)

- `core/accuracy.py`: RMSEz, mean, sd, 1.96 RMSEz; RMSEx/y/r, 1.7308 RMSEr; notes (bias over
  0.1 m, fewer than 20 points, points off the map). `core/report_accuracy.py` for the report.
- `app/accuracy_workflow.py`: CSV (usual column names), DSM sampled at each point, map position
  from map_lat/map_lon -> `analysis/accuracy/checkpoints.csv`, summary `accuracy`.
- CLI `divi accuracy MAPS POINTS`; Analyse tool "Check against points measured on the ground".

## Patch 0124: places to plant by afternoon shade (2026-12-26)

- `core/shade_value.py`: m2 h of sunny street and wall (sunlit per `shade.shadow_mask`) under a
  grown crown's shadow (r 3 m, centre 6 m up, offset away from the sun), hours 12-15, 1 m grid.
- `planting.places_to_plant(shade=)`: shade rank replaces road/building as the main term;
  `Spot.shade_m2h`. `run_planting(results, record)` from the flight day (`day_suns`); CSV column
  `shade_m2h`; summary `shade_used`, `shade_hours`; tile says what places are ranked by.

## Patch 0125: water level off the bank's foot (2026-12-26)

- `core/water_level.py`: `water_level` (median DSM of open bank within 0.6 m of the water, 20
  cells needed), `level_change` (each flight's own bank; the earlier surface lined up first).
- Water: CSV `level_m`, `level_spread_m`; summary `levels`, `levels_date`; tile "Water level".
- Change: summary `water_levels` per body (now, then, change, beyond_noise); report rows.

## Patch 0126: the newer outputs in the QGIS export (2026-12-26)

- `app/export_extra.py` (GeoJSON helpers moved here from export_workflow): layers fields,
  weak_patches, zones, places_to_plant, water_bodies, checked_areas (polygons), river_widths
  (LINESTRING), checkpoints (POINT); rasters height_trust.tif and change.tif copied whole,
  height_change/greenness_change as bands. Only what exists is exported (no "not exported" line).

## Patch 0127: a level of detection for each place (2026-12-26)

- `core.change.local_lod`: 1.96 sqrt(NMAD^2 + r_now^2 + r_then^2 - median on stable ground),
  r = plane_spread (1.5 m); `height_change(..., stable)` uses it; `Change.lod`.
- Workflow writes `analysis/change/lod.tif`, summary `lod_median_m`, `lod_p90_m`; layer
  `change_lod`; exported; methods and screen lines say smooth vs rough.

## Patch 0128: a training set's sources checked for commercial use (2026-12-27)

- `core/data_licences.py`: canonical licence names; verdicts allowed / check / refused; KNOWN
  datasets (OAM-TCD split restor/tcd, tcd-nc, tcd-sa; NeonTreeEvaluation; FLAIR; OSM; ImageNet,
  DOTA, LoveDA refused); `attribution` credits.
- `app/training_sources.py` + `divi labels sources PATHS [--credits FILE]` (CSV and/or folders of
  Dīvi exports, counted by tile licence); fails while a refused source is listed.
