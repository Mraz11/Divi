# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A tool on the Analyse screen: check the maps against points measured on the ground
(app/accuracy_workflow.py)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nicegui import ui

from avispria.app.accuracy_workflow import describe_accuracy, save_accuracy
from avispria.app.labels_sources import results_of
from avispria.app.ui.after_job import AfterError, maps_folder
from avispria.app.ui.jobs import run_job
from avispria.app.ui.widgets import PathField

WHY = (
    "Measure 20 or more points on open, hard, flat ground with an RTK GNSS or a total station "
    "(not used to make the maps), and give them as a CSV: name, latitude, longitude, height. "
    "Add map_lat and map_lon where you read each point's target off the orthophoto (in QGIS) "
    "to check positions too. The heights must use the same reference as the maps, or the "
    "difference shows as a bias; Dīvi says so when it sees one."
)


def check(folder_text: str, points_text: str) -> dict[str, Any]:
    folder = maps_folder(folder_text)
    return save_accuracy(results_of(folder), Path(points_text.strip().strip('"')))


def last_check(folder_text: str) -> dict[str, Any] | None:
    try:
        results = results_of(maps_folder(folder_text))
        summary = json.loads((results / "analysis" / "surface_summary.json").read_text("utf-8"))
    except (AfterError, OSError, ValueError):
        return None
    found = summary.get("accuracy")
    return found if isinstance(found, dict) else None


class AccuracyCard:
    def __init__(self, folder: Callable[[], str], done: Callable[[], Any]) -> None:
        self.folder, self.done = folder, done
        before = last_check(folder())
        with (
            ui.expansion("Check against points measured on the ground", icon="info")
            .classes("w-full border")
            .mark("accuracy"),
            ui.column().classes("w-full gap-2 p-2"),
        ):
            ui.label(WHY).classes("text-sm")
            if before is not None:
                with ui.column().classes("gap-0").mark("accuracy-result"):
                    for line in describe_accuracy(before):
                        ui.label(line).classes("text-sm")
            self.points = PathField(
                "Checkpoints (CSV)", directory=False, suffixes=(".csv",), marker="accuracy-file"
            )
            ui.button("Check", icon="info", on_click=self.run).props("no-caps").mark("accuracy-run")

    async def run(self) -> None:
        outcome = await run_job(check, self.folder(), self.points.value or "")
        if not outcome.ok:
            ui.notify(outcome.error or "Not checked.", type="negative", multi_line=True)
            return
        self.done()
