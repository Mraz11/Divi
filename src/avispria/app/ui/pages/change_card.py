# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A tool on the Analyse screen: compare these maps with an earlier flight's
(app/change_workflow.py). The result is the map layer "Height change" and a few lines."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nicegui import ui

from avispria.app.change_workflow import describe_change, save_change
from avispria.app.labels_sources import results_of
from avispria.app.ui.after_job import AfterError, maps_folder
from avispria.app.ui.jobs import run_job
from avispria.app.ui.widgets import PathField

WHY = (
    "Give the maps folder of an earlier flight over the same place, made into maps and "
    "analysed. The two flights are lined up on roads and roofs (bare ground where there are "
    "few), and only changes larger than the noise left there count: trees grown or felled, a "
    "bank washed away, a char built up, new buildings. Fly both with the same plan, and at "
    "the same season for crops and water."
)


def compare(folder_text: str, earlier_text: str) -> dict[str, Any]:
    folder = maps_folder(folder_text)
    return save_change(results_of(folder), Path(earlier_text.strip().strip('"')))


def last_change(folder_text: str) -> dict[str, Any] | None:
    try:
        results = results_of(maps_folder(folder_text))
        summary = json.loads((results / "analysis" / "surface_summary.json").read_text("utf-8"))
    except (AfterError, OSError, ValueError):
        return None
    found = summary.get("change")
    return found if isinstance(found, dict) else None


class ChangeCard:
    def __init__(self, folder: Callable[[], str], done: Callable[[], Any]) -> None:
        self.folder, self.done = folder, done
        before = last_change(folder())
        with (
            ui.expansion("Compare with an earlier flight", icon="history")
            .classes("w-full border")
            .mark("change"),
            ui.column().classes("w-full gap-2 p-2"),
        ):
            ui.label(WHY).classes("text-sm")
            if before is not None:
                with ui.column().classes("gap-0").mark("change-result"):
                    ui.label(f"Compared with {before.get('earlier', 'an earlier flight')}:")
                    for line in describe_change(before):
                        ui.label(line).classes("text-sm")
            self.earlier = PathField("Maps folder of the earlier flight", marker="change-earlier")
            ui.button("Compare", icon="history", on_click=self.run).props("no-caps").mark(
                "change-run"
            )

    async def run(self) -> None:
        outcome = await run_job(compare, self.folder(), self.earlier.value or "")
        if not outcome.ok:
            ui.notify(outcome.error or "Not compared.", type="negative", multi_line=True)
            return
        found = outcome.value or {}
        ui.notify(found["alignment"]["note"], type="positive", multi_line=True)
        self.done()
