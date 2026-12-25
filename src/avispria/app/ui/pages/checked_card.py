# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A tool of the Analyse hub: the blocks a person checks in full (the BrODi reference areas),
given once and kept with the maps. They are drawn on every editor map while checking, and the
export of training data and the score use them."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from nicegui import ui

from avispria.adapters.area_file import AreaFileError
from avispria.app.checked_areas import checked_file, forget_checked, keep_checked
from avispria.app.labels_sources import results_of
from avispria.app.ui.jobs import run_job
from avispria.app.ui.pages.after import Done, _after, _problem
from avispria.app.ui.widgets import PathField


def keep(folder: Path, text: str) -> int:
    source = Path(text.strip().strip('"')) if text.strip() else None
    if source is None or not source.is_file():
        raise AreaFileError(f"the file {source or ''} is not there".replace("  ", " "))
    return keep_checked(results_of(folder), source)


def _count(path: Path | None) -> int:
    return 0 if path is None else path.read_text(encoding="utf-8").count('"block"')


class CheckedAreas:
    def __init__(self, folder: Callable[[], str], done: Done) -> None:
        self.folder, self.done = folder, done
        kept = checked_file(results_of(Path(folder())))
        n = _count(kept)
        with (
            ui.expansion("Areas you check in full (for BrODi)", icon="fact_check")
            .classes("w-full border")
            .mark("checked-areas"),
            ui.column().classes("w-full gap-2 p-2"),
        ):
            ui.label(
                "The blocks where you correct every tree, building and area (drawn in QGIS, as "
                "the reference-area protocol says). Dīvi draws them on every editor map; the "
                "training data for BrODi and the score of the automatic analysis use them."
            ).classes("text-sm")
            with ui.row().classes("items-center gap-2"):
                ui.label(
                    f"{n} block{'s' if n != 1 else ''} kept with these maps." if n
                    else "No blocks kept yet."
                ).classes("font-medium").mark("checked-state")  # fmt: skip
                if n:
                    ui.button("Forget them", icon="delete", on_click=self.forget).props(
                        "flat dense no-caps"
                    ).mark("checked-forget")
            self.source = PathField(
                "File of the blocks (KML, KMZ, shapefile or GeoJSON)",
                suffixes=(".kml", ".kmz", ".shp", ".geojson", ".json", ".zip"),
                marker="checked-file",
            )
            ui.button("Keep these blocks", icon="save", on_click=self.keep).props("no-caps").mark(
                "checked-keep"
            )
            self.box = ui.column().classes("w-full gap-2")

    async def keep(self) -> None:
        outcome = await run_job(keep, Path(self.folder()), self.source.value or "")
        if not outcome.ok or outcome.value is None:
            _problem(self.box, outcome.error or "No blocks were kept.")
            return
        with self.box:
            n = outcome.value
            ui.notify(f"{n} block{'s' if n != 1 else ''} kept with the maps.", type="positive")
        await _after(self.done)

    async def forget(self) -> None:
        forget_checked(results_of(Path(self.folder())))
        await _after(self.done)
