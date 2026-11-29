# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Step 7: what every engine did in this project, and one report of it to keep and share."""

from __future__ import annotations

from pathlib import Path

from nicegui import ui

from avispria.app.engines import RECORD_FILE
from avispria.app.report_maps import GROUPS, available, choose, chosen
from avispria.app.ui import projects
from avispria.app.ui.after_job import save_record
from avispria.app.ui.files import open_in_browser, open_in_file_manager
from avispria.app.ui.jobs import run_job
from avispria.app.ui.journey import first_screen
from avispria.app.ui.layout import frame
from avispria.core.citation import REQUEST, citation
from avispria.core.pipeline import diagram
from avispria.core.report_text import LIMITS


def _engine_table() -> None:
    found = projects.current()
    stamps = found.engines if found is not None else {}
    rows = [
        {
            "n": s.spec.number,
            "engine": s.spec.name,
            "state": s.label,
            "detail": s.detail,
            "finished": stamps.get(s.spec.key, {}).get("finished", ""),
            "path": first_screen(s.spec.key).path,
        }
        for s in projects.states()
    ]
    columns = [
        {"name": "n", "label": "#", "field": "n", "align": "left"},
        {"name": "engine", "label": "Engine", "field": "engine", "align": "left"},
        {"name": "state", "label": "State", "field": "state", "align": "left"},
        {"name": "detail", "label": "What is there", "field": "detail", "align": "left"},
        {"name": "finished", "label": "Last finished", "field": "finished", "align": "left"},
    ]
    ui.table(columns=columns, rows=rows, row_key="n").classes("w-full").mark("engine-table")


def _map_chooser() -> None:
    """Every map the project has, to tick for the report; the choice is kept in the maps folder."""
    links = projects.links()
    folder = Path(links.maps_folder) if links.maps_folder else None
    choices = available(links.results) if folder is not None else []
    with ui.card().classes("w-full").mark("report-maps"):
        ui.label("Maps in the report").classes("font-bold")
        if folder is None or not choices:
            ui.label("Make maps first: every map you can put in the report is listed here.")
            return
        ui.label(
            "Each map comes with its legend, a north arrow, a scale bar and its numbers, worked "
            "out from the full-resolution file: areas, percentiles, mean and spread, every land "
            "cover class, every set of outlines. Your choice is kept for the next report."
        ).classes("text-sm av-muted")
        picked = set(chosen(folder))
        boxes: dict[str, ui.checkbox] = {}

        def keep() -> None:
            choose(folder, [c.key for c in choices if boxes[c.key].value])

        for group in GROUPS:
            members = [c for c in choices if c.group == group]
            if not members:
                continue
            ui.label(group).classes("av-group-title")
            with ui.row().classes("gap-x-4 gap-y-0 flex-wrap"):
                for c in members:
                    boxes[c.key] = ui.checkbox(
                        c.title, value=c.key in picked, on_change=lambda _: keep()
                    ).mark(f"report-map-{c.key}")

        def every(value: bool) -> None:
            for box in boxes.values():
                box.value = value
            keep()

        with ui.row().classes("gap-2"):
            ui.button("All maps", on_click=lambda: every(True)).props("no-caps flat dense")
            ui.button("None", on_click=lambda: every(False)).props("no-caps flat dense")


async def report_page() -> None:
    with frame("Report"):
        found = projects.current()
        ui.label(f"Project: {found.name}" if found is not None else "Unnamed project").classes(
            "text-lg font-bold"
        ).mark("report-project")
        ui.label(f"One pipeline: {diagram()}.").classes("text-sm av-muted")
        _engine_table()
        _map_chooser()
        with ui.row().classes("gap-2 items-center"):
            save = ui.button("Make the report", icon="description").props("no-caps size=lg")
            save.mark("save-record")
        box = ui.column().classes("w-full gap-2").mark("record-result")
        ui.label(
            "The report is one file in the maps folder (divi_report.html): the results with their "
            "ranges, the maps you chose with their numbers, the methods, the quality checks, how "
            "the maps were made, the limits and the citation. It opens in any browser, on a "
            "computer or a phone, without the internet; print it from there to make a PDF. Make "
            "it again after any change: it is rewritten each time. The first report with the "
            "surface or ground model takes a minute or two (every cell is counted); later ones "
            "reuse those numbers."
        ).classes("text-sm av-muted")
        with ui.card().classes("w-full"):
            ui.label("Limits to state with your results").classes("font-bold")
            for text in LIMITS:
                ui.label(f"- {text}").classes("text-sm")
        with ui.card().classes("w-full av-note-info").mark("cite-card"):
            ui.label("How to cite").classes("font-bold")
            ui.label(REQUEST).classes("text-sm")
            ui.label(citation()).classes("text-sm font-mono break-all")

    def show(path: Path, made: bool) -> None:
        box.clear()
        with box:
            label = f"Made: {path}" if made else f"Made earlier: {path}"
            ui.label(label).classes("font-medium break-all")
            with ui.row().classes("gap-2"):
                ui.button(
                    "Open the report", icon="open_in_new", on_click=lambda: open_in_browser(path)
                ).props("no-caps").mark("open-report")
                ui.button(
                    "Open the folder",
                    icon="folder_open",
                    color="secondary",
                    on_click=lambda: open_in_file_manager(path.parent),
                ).props("no-caps")

    async def write() -> None:
        save.disable()
        doing = {"text": "starting"}
        note = ui.notification("Making the report...", spinner=True, timeout=None)
        note.mark("report-progress")

        def show_progress() -> None:
            note.message = f"Making the report: {doing['text']}"

        timer = ui.timer(0.5, show_progress)
        try:
            outcome = await run_job(save_record, lambda text: doing.update(text=text))
        finally:
            timer.cancel()
            note.dismiss()
            save.enable()
        if not outcome.ok or outcome.value is None:
            box.clear()
            with box:
                ui.label(outcome.error or "The report was not made.").classes(
                    "av-problem-text font-medium"
                )
            return
        show(outcome.value, True)

    earlier = projects.links().maps_folder
    if earlier and (Path(earlier) / RECORD_FILE).is_file():
        show(Path(earlier) / RECORD_FILE, False)
    save.on_click(write)
