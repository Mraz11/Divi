# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What to analyse in a survey: any of the four kinds of place, one or several at once
(core/profiles.py combines them). Chosen after the flight, on the Analyse screen, and
remembered; the flight itself does not depend on it."""

from __future__ import annotations

from nicegui import ui

from avispria.app.ui.state import STATE
from avispria.core.profiles import KINDS

WHAT = "What do you want to analyse?"
LABELS = {
    "forest": ("Forest and trees", "trees and crowns, heights, gaps, biomass"),
    "farm": ("Farm and fields", "crops, fields one by one, weak patches"),
    "urban": ("Town", "canopy, sealed ground, zones, places to plant"),
    "water": ("Rivers and water", "water bodies, floating plants, chars, banks"),
}


def chosen() -> str:
    """The remembered choice as a profile name ("farm+water")."""
    kinds = [k for k in KINDS if k in STATE.analyse_kinds] or ["forest"]
    return "+".join(kinds)


class KindsPicker:
    """Four tick boxes; at least one stays ticked."""

    def __init__(self) -> None:
        self.boxes: dict[str, ui.checkbox] = {}
        with ui.column().classes("gap-1").mark("kinds-picker"):
            ui.label(WHAT).classes("font-bold")
            ui.label(
                "Tick one or several: a survey of a village by a river can be all four. Each "
                "adds its own page on this screen."
            ).classes("text-xs av-muted")
            with ui.row().classes("gap-4 items-start"):
                for key in KINDS:
                    title, hint = LABELS[key]
                    with ui.column().classes("gap-0"):
                        box = ui.checkbox(
                            title, value=key in STATE.analyse_kinds, on_change=self._changed
                        ).mark(f"kind-{key}")
                        ui.label(hint).classes("text-xs av-muted q-ml-xl")
                    self.boxes[key] = box

    def _changed(self) -> None:
        picked = [k for k, box in self.boxes.items() if box.value]
        if not picked:  # keep one: there is always something to analyse
            self.boxes["forest"].set_value(True)
            picked = ["forest"]
            ui.notify("Choose at least one kind of place.", type="warning")
        STATE.analyse_kinds = picked

    def value(self) -> str:
        return chosen()
