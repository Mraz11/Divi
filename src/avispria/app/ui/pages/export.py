# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Step 7: the maps and measurements as files for QGIS and other programs."""

from __future__ import annotations

from pathlib import Path

from nicegui import ui

from avispria.adapters.area_file import SUFFIXES as AREA_SUFFIXES
from avispria.app.export_workflow import EXPORT_DIR, ExportOptions
from avispria.app.labels_export import LABELS_DIR
from avispria.app.labels_score import summary
from avispria.app.ui.after_job import run_export_job, run_labels_job, run_score_job
from avispria.app.ui.files import open_in_file_manager
from avispria.app.ui.jobs import run_job
from avispria.app.ui.layout import frame
from avispria.app.ui.state import STATE
from avispria.app.ui.widgets import PathField
from avispria.core import labels as L

FOLDER_HINT = "The folder that 'Make maps' saved to. It has a 'results' folder inside."
PARTS = (
    ("bands", "Red, green and blue as separate files", "One band per GeoTIFF, 0-255."),
    ("colour", "The full-colour orthophoto", "Red, green, blue and alpha in one GeoTIFF."),
    (
        "surfaces",
        "Surface, ground and canopy height models",
        "Heights in metres, and the uncertainty of the ground under each cell.",
    ),
    (
        "analysis",
        "Land cover and colour index bands",
        "Whatever was measured: land cover with its colour table, its confidence, one GeoTIFF per "
        "index.",
    ),
    (
        "vectors",
        "Editable layers (GeoPackage)",
        "Tree tops with heights and biomass, crowns, buildings and roads, in one file.",
    ),
)
ABOUT = (
    "Every file opens in QGIS (drag it in) already styled, and in any GIS or image program: "
    "Cloud-Optimised GeoTIFFs in the map's own coordinate system, a GeoPackage you can edit and "
    "save in place, a README and a manifest saying what each file is and its unit. The export "
    f"goes to the '{EXPORT_DIR}' folder inside the maps folder and is rebuilt each time."
)


LABELS_ABOUT = (
    "Cuts these maps into 10 cm tiles with their trees, buildings and areas, as COCO JSON, for "
    "training and testing BrODi, Dīvi's own model: Dīvi's results with every correction you made "
    f"in its editors. Written to the '{LABELS_DIR}' folder inside the maps folder; nothing leaves "
    "this computer."
)

SCORE_ABOUT = (
    "Scores Dīvi's automatic analysis in the areas you checked: what you corrected there is what "
    "it got wrong. The baseline BrODi must beat, and the accuracy of these maps for a report."
)


async def export_page() -> None:
    with frame("Export"):
        ui.label(ABOUT).classes("text-base")
        folder = PathField(
            "Maps folder",
            value=STATE.maps_folder,
            marker="export-folder",
            hint=FOLDER_HINT,
            remembered=True,
        )
        switches: dict[str, ui.switch] = {}
        with ui.card().classes("w-full gap-2").mark("export-parts"):
            ui.label("What to export").classes("font-bold")
            for key, title, what in PARTS:
                with ui.row().classes("w-full items-start gap-2 no-wrap"):
                    switches[key] = ui.switch(value=True).mark(f"export-{key}")
                    with ui.column().classes("gap-0"):
                        ui.label(title).classes("font-medium")
                        ui.label(what).classes("text-sm av-muted")
            with ui.row().classes("w-full items-start gap-2 no-wrap"):
                ui.switch(value=False).props("disable").mark("export-xylo")
                with ui.column().classes("gap-0"):
                    ui.label("Prepare for Xylo Forest").classes("font-medium")
                    ui.label(
                        "Coming: the files Xylo Forest needs will be added when its format is "
                        "settled. Until then, the files above open in it like in any GIS."
                    ).classes("text-sm av-muted")
        button = ui.button("Export", icon="output").props("no-caps size=lg").mark("export-button")
        box = ui.column().classes("w-full gap-2").mark("export-result")
        labels_card(folder)

    async def export() -> None:
        options = ExportOptions(**{key: bool(s.value) for key, s in switches.items()})
        box.clear()
        with box, ui.row().classes("items-center gap-2"):
            ui.spinner(size="md")
            ui.label("Exporting... a large orthophoto takes a few minutes.")
        button.disable()
        outcome = await run_job(run_export_job, folder.value, options)
        button.enable()
        box.clear()
        with box:
            if not outcome.ok or outcome.value is None:
                ui.label(outcome.error or "Nothing was exported.").classes(
                    "av-problem-text font-medium"
                ).mark("export-problem")
                return
            done = outcome.value
            ui.label(f"{len(done.files)} files in {done.folder}").classes("font-medium break-all")
            if done.reused:
                ui.label(
                    f"{done.reused} of them had not changed since the last export and were kept "
                    "as they were."
                ).classes("text-sm av-muted").mark("export-reused")
            for item in done.files:
                ui.label(f"{item['file']}: {item['what']}").classes("text-sm")
            for text in done.skipped:
                ui.label(f"Not exported: {text}").classes("text-sm av-muted")
            ui.button(
                "Open the folder",
                icon="folder_open",
                color="secondary",
                on_click=lambda: open_in_file_manager(Path(done.folder)),
            ).props("no-caps").mark("export-open")

    button.on_click(export)


def labels_card(folder: PathField) -> None:
    """Training data for BrODi, Dīvi's own model: tiles and labels from these maps."""
    with ui.card().classes("w-full gap-2").mark("labels-card"):
        ui.label("Training data for BrODi").classes("font-bold")
        ui.label(LABELS_ABOUT).classes("text-sm av-muted")
        licence = (
            ui.select(dict(L.LICENCES), value="private", label="Who may use these tiles")
            .props("outlined dense")
            .classes("w-full")
            .mark("labels-licence")
        )
        reference = PathField(
            "Areas you checked in full by hand (optional)",
            directory=False,
            suffixes=AREA_SUFFIXES,
            marker="labels-reference",
            hint="A KML, KMZ, shapefile or GeoJSON of the areas where you corrected every tree, "
            "building and area in Dīvi's editors: they become the test set, never trained on. "
            "Leave it empty to use the blocks kept with the maps (Analyse, Areas you check in "
            "full).",
        )
        button = (
            ui.button("Write training data", icon="table_rows")
            .props("no-caps")
            .mark("labels-button")
        )
        box = ui.column().classes("w-full gap-1").mark("labels-result")
        ui.label(SCORE_ABOUT).classes("text-sm av-muted")
        crowns = PathField(
            "Crowns you drew by hand (optional)",
            directory=False,
            suffixes=AREA_SUFFIXES,
            marker="labels-crowns",
            hint="To score the crown outlines too: every crown inside the checked areas, drawn "
            "in QGIS for example.",
        )
        scoring = (
            ui.button("Score the automatic analysis", icon="fact_check", color="secondary")
            .props("no-caps")
            .mark("labels-score-button")
        )
        scored = ui.column().classes("w-full gap-1").mark("labels-score-result")

    async def write() -> None:
        box.clear()
        with box, ui.row().classes("items-center gap-2"):
            ui.spinner(size="sm")
            ui.label("Cutting the maps into tiles...")
        button.disable()
        outcome = await run_job(run_labels_job, folder.value, licence.value, reference.value)
        button.enable()
        box.clear()
        with box:
            if not outcome.ok or outcome.value is None:
                ui.label(outcome.error or "No training data was written.").classes(
                    "av-problem-text font-medium"
                ).mark("labels-problem")
                return
            done = outcome.value
            ui.label("Tiles: " + ", ".join(f"{n} {s}" for s, n in done.tiles.items())).classes(
                "font-medium"
            ).mark("labels-tiles")
            for name, found in done.things.items():
                said = ", ".join(f"{n} {src}" for src, n in sorted(found.items())) or "none"
                ui.label(f"{name.capitalize()} outlines: {said}").classes("text-sm")
            for problem in done.problems:
                ui.label(f"{problem.level}: {problem.text}").classes("text-sm av-muted")
            ui.button(
                "Open the folder",
                icon="folder_open",
                color="secondary",
                on_click=lambda: open_in_file_manager(done.out),
            ).props("no-caps").mark("labels-open")

    button.on_click(write)

    async def score() -> None:
        scored.clear()
        with scored, ui.row().classes("items-center gap-2"):
            ui.spinner(size="sm")
            ui.label("Comparing the analysis with your corrections...")
        scoring.disable()
        outcome = await run_job(run_score_job, folder.value, reference.value, crowns.value)
        scoring.enable()
        scored.clear()
        with scored:
            if not outcome.ok or outcome.value is None:
                ui.label(outcome.error or "Nothing was scored.").classes(
                    "av-problem-text font-medium"
                ).mark("labels-score-problem")
                return
            done = outcome.value
            for line in summary(done.scores) or ["Nothing could be scored here."]:
                ui.label(line).classes("font-medium").mark("labels-score-line")
            for problem in done.problems:
                ui.label(f"{problem.level}: {problem.text}").classes("text-sm av-muted")
            ui.label(f"Tables in {done.out / 'scores.md'}").classes("text-sm")

    scoring.on_click(score)
