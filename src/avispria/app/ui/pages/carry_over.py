# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A tool of the Analyse hub: copy the corrections made on the maps of an earlier flight of the
same site to these maps. Corrections are kept by place, so each lands where it was made; after
**Run the analyses** (or Apply on a page), each page says how many found nothing to correct (a
tree that was felled, a building that is gone). Undo on a page takes the copy back."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from nicegui import ui

from avispria.app import corrections
from avispria.app.edits import EditError
from avispria.app.ui.jobs import run_job
from avispria.app.ui.pages.after import Done, _after, _problem
from avispria.app.ui.widgets import PathField

NAMES = {
    "trees": "trees",
    "ground": "ground marks",
    "landcover": "land cover",
    "buildings": "buildings",
    "roads": "roads",
    "rule": "3-30-300",
    "symptoms": "symptom checks",
}


def copy_from(source_text: str, target: Path) -> dict[str, int]:
    source = Path(source_text.strip()) if source_text.strip() else None
    if source is None or not source.is_dir():
        raise EditError("choose the maps folder of the earlier flight")
    results = source / "results" if (source / "results").is_dir() else source
    return corrections.copy(results, target / "results")


class CarryOver:
    def __init__(self, folder: Callable[[], str], done: Done) -> None:
        self.folder, self.done = folder, done
        with (
            ui.expansion("Corrections from an earlier flight", icon="history")
            .classes("w-full border")
            .mark("carry-over"),
            ui.column().classes("w-full gap-2 p-2"),
        ):
            ui.label(
                "Flew this site before and corrected those maps? Copy the corrections here: "
                "each goes to the place it was made. Run the analyses afterwards; every page "
                "then says how many corrections found nothing at their place."
            ).classes("text-sm")
            self.source = PathField(
                "Maps folder of the earlier flight", directory=True, marker="carry-from"
            )
            ui.button("Copy the corrections", icon="content_copy", on_click=self.copy).props(
                "no-caps"
            ).mark("carry-button")
            self.box = ui.column().classes("w-full gap-2").mark("carry-result")

    async def copy(self) -> None:
        target = Path(self.folder())
        outcome = await run_job(copy_from, self.source.value or "", target)
        if not outcome.ok or outcome.value is None:
            _problem(self.box, outcome.error or "Nothing was copied.")
            return
        copied = ", ".join(f"{n} {NAMES.get(k, k)}" for k, n in outcome.value.items())
        with self.box:
            ui.notify(
                f"Copied: {copied}. Run the analyses to apply them.",
                type="positive",
                multi_line=True,
            )
        await _after(self.done)
