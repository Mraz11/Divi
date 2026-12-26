# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Areas drawn on the map like any correction: a farm's fields, a town's zones. Draw one with the
polygon or square tool, click one to take it away, or add those of a file (QGIS, Google Earth,
a mouza map). Steps in ``results/edits/<fields|zones>.json`` (app/drawn_areas.py)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

from nicegui import run, ui
from shapely.geometry import Point, Polygon

from avispria.adapters.area_file import SUFFIXES as AREA_SUFFIXES
from avispria.app import fields_workflow, zones_workflow
from avispria.app import map_edits as me
from avispria.app.ui.pages.map_editor import MapEditor, Steps, collection, draw_tools, ring_feature
from avispria.app.ui.widgets import PathField

AREA_DRAW = draw_tools("polygon", "rectangle")


def field_at(steps: Steps, lon: float, lat: float) -> int | None:
    """The index of the last drawn area holding (lon, lat)."""
    for i in reversed(range(len(steps))):
        ring = steps[i].get("ring")
        if steps[i].get("kind") == "draw" and ring and Polygon(ring).covers(Point(lon, lat)):
            return i
    return None


class DrawnAreaEditor(MapEditor):
    """The editor of one kind of drawn area; subclasses name it."""

    word = "area"  # one of them, in the messages
    marker = "areas"
    keep: ClassVar[Any] = None  # (results, source) -> how many were added
    error: ClassVar[type[Exception]] = ValueError
    colour = "#F2D16B"
    modes: ClassVar[dict[str, tuple[str, str, str]]] = {}

    def extra(self) -> None:
        with ui.row().classes("w-full items-end gap-2 no-wrap"):
            self.source = PathField(
                f"Or add the {self.word}s of a file (KML, KMZ, shapefile, GeoJSON)",
                directory=False,
                suffixes=AREA_SUFFIXES,
                marker=f"{self.marker}-file",
            )
            ui.button("Add", icon="upload_file", on_click=self._add).props("no-caps").mark(
                f"{self.marker}-add"
            )

    async def _add(self) -> None:
        text = (self.source.value or "").strip().strip('"')
        if not text or not Path(text).is_file():
            ui.notify(f"The file {text} is not there.", type="warning")
            return
        try:
            n = await run.io_bound(type(self).keep, self.results, Path(text))
        except self.error as exc:
            ui.notify(f"No {self.word}s added: {exc}", type="warning", multi_line=True)
            return
        ui.notify(f"{n} {self.word}{'s' if n != 1 else ''} added.", type="positive")
        self.waiting = True
        await self.refresh()

    def click(self, lon: float, lat: float, steps: Steps) -> Steps | None:
        if self.mode != "remove":
            return None
        found = field_at(steps, lon, lat)
        return None if found is None else steps[:found] + steps[found + 1 :]

    def drawn(self, shape: list[tuple[float, float]], kind: str, steps: Steps) -> Steps | None:
        self.set_mode("draw")
        return [*steps, me.area("draw", shape)]

    def layers(self, steps: Steps) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
        rings = [ring_feature(s["ring"]) for s in steps if s.get("kind") == "draw"]
        style = {"color": self.colour, "weight": 2, "fillOpacity": 0.08}
        return {"drawn": (collection(rings), style)}

    def describe(self, steps: Steps) -> str:
        n = sum(s.get("kind") == "draw" for s in steps)
        return f"{self.word.capitalize()}s: {n} drawn."


def _modes(word: str, where: str) -> dict[str, tuple[str, str, str]]:
    return {
        "draw": (
            "add_location",
            "Draw",
            f"Draw a {word} {where} with the polygon or square tool on the map (top left).",
        ),
        "remove": ("wrong_location", "Remove", f"Click a {word} to take it away."),
    }


class FieldEditor(DrawnAreaEditor):
    title = "Your fields"
    name = fields_workflow.FIELDS
    after = "Saved: apply to see what each field holds."
    word, marker = "field", "fields"
    keep = staticmethod(fields_workflow.keep_drawn)
    error = fields_workflow.FieldsError
    modes = _modes("field", "along its ridges")


class ZoneEditor(DrawnAreaEditor):
    title = "Your zones"
    name = zones_workflow.ZONES
    after = "Saved: apply to see what each zone holds."
    word, marker = "zone", "zones"
    keep = staticmethod(zones_workflow.keep_drawn)
    error = zones_workflow.ZonesError
    colour = "#8FD3FF"
    modes = _modes("zone", "(a ward, a block, a street)")
