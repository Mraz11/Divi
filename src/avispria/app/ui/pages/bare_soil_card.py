# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""On a farm's Fields page: the bare-soil surface crop heights are measured from
(app/reference_surface.py, core/crop_height.py)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nicegui import ui

from avispria.app.fields_workflow import save_fields
from avispria.app.labels_sources import results_of
from avispria.app.reference_surface import forget_reference, keep_reference, reference_file
from avispria.app.ui.jobs import run_job
from avispria.app.ui.widgets import PathField

WHY = (
    "A closed crop hides its soil, so the ground model lies on the crop's top and the crop "
    "looks too short. Fly the same farm once before planting or after harvest, make its maps, "
    "and give its surface model (odm_dem/dsm.tif) or its maps folder here: crop heights are "
    "then measured from that bare soil. The two flights are lined up in height on roads and "
    "roofs outside your fields. Flooded paddies are measured above their water without it."
)


def keep(folder: Path, text: str) -> dict[str, Any]:
    results = results_of(folder)
    keep_reference(results, Path(text.strip().strip('"')))
    return save_fields(results)


class BareSoilCard:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        kept = reference_file(results_of(folder)) is not None
        with (
            ui.expansion("Bare soil for the crop height", icon="layers")
            .classes("w-full border")
            .mark("bare-soil"),
            ui.column().classes("w-full gap-2 p-2"),
        ):
            ui.label(WHY).classes("text-sm")
            with ui.row().classes("items-center gap-2"):
                ui.label(
                    "A bare-soil surface is kept with these maps." if kept
                    else "No bare-soil surface yet: heights are above the ground model."
                ).classes("font-medium").mark("bare-soil-state")  # fmt: skip
                if kept:
                    ui.button("Forget it", icon="delete", on_click=self.forget).props(
                        "flat dense no-caps"
                    ).mark("bare-soil-forget")
            self.source = PathField(
                "Surface model (dsm.tif) or maps folder of the bare-soil flight",
                directory=False,
                suffixes=(".tif", ".tiff"),
                marker="bare-soil-file",
            )
            ui.button("Use this bare soil", icon="save", on_click=self.keep).props("no-caps").mark(
                "bare-soil-keep"
            )

    async def keep(self) -> None:
        outcome = await run_job(keep, self.folder, self.source.value or "")
        if not outcome.ok:
            ui.notify(outcome.error or "Not kept.", type="negative", multi_line=True)
            return
        reference = (outcome.value or {}).get("crop_height_from", {}).get("reference") or {}
        ui.notify(
            f"Bare-soil surface kept: {reference.get('note', 'used from now on')}.",
            type="positive",
            multi_line=True,
        )
        ui.timer(1.5, ui.navigate.reload, once=True)

    def forget(self) -> None:
        results = results_of(self.folder)
        forget_reference(results)
        save_fields(results)
        ui.navigate.reload()
