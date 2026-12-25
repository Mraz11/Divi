# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Drawing a farm's fields on the map, like any correction: draw a field with the polygon or
square tool, click a field to take it away, or add the fields of a file (QGIS, Google Earth, a
mouza map). Steps in ``results/edits/fields.json``; app/fields_workflow.py reads them."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

from nicegui import run, ui
from shapely.geometry import Point, Polygon

from avispria.adapters.area_file import SUFFIXES as AREA_SUFFIXES
from avispria.app import map_edits as me
from avispria.app.fields_workflow import FIELDS, FieldsError, keep_drawn
from avispria.app.ui.pages.map_editor import MapEditor, Steps, collection, draw_tools, ring_feature
from avispria.app.ui.widgets import PathField

FIELD_DRAW = draw_tools("polygon", "rectangle")


def field_at(steps: Steps, lon: float, lat: float) -> int | None:
    """The index of the last drawn field holding (lon, lat)."""
    for i in reversed(range(len(steps))):
        ring = steps[i].get("ring")
        if steps[i].get("kind") == "draw" and ring and Polygon(ring).covers(Point(lon, lat)):
            return i
    return None


class FieldEditor(MapEditor):
    title = "Your fields"
    name = FIELDS
    after = "Saved: apply to see what each field holds."
    modes: ClassVar[dict[str, tuple[str, str, str]]] = {
        "draw": (
            "add_location",
            "Draw",
            "Draw a field along its ridges with the polygon or square tool on the map (top left).",
        ),
        "remove": ("wrong_location", "Remove", "Click a field to take it away."),
    }

    def extra(self) -> None:
        with ui.row().classes("w-full items-end gap-2 no-wrap"):
            self.source = PathField(
                "Or add the fields of a file (KML, KMZ, shapefile, GeoJSON)",
                directory=False,
                suffixes=AREA_SUFFIXES,
                marker="fields-file",
            )
            ui.button("Add", icon="upload_file", on_click=self._add).props("no-caps").mark(
                "fields-add"
            )

    async def _add(self) -> None:
        text = (self.source.value or "").strip().strip('"')
        if not text or not Path(text).is_file():
            ui.notify(f"The file {text} is not there.", type="warning")
            return
        try:
            n = await run.io_bound(keep_drawn, self.results, Path(text))
        except FieldsError as exc:
            ui.notify(f"No fields added: {exc}", type="warning", multi_line=True)
            return
        ui.notify(f"{n} field{'s' if n != 1 else ''} added.", type="positive")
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
        style = {"color": "#F2D16B", "weight": 2, "fillOpacity": 0.08}
        return {"drawn": (collection(rings), style)}

    def describe(self, steps: Steps) -> str:
        return f"Fields: {sum(s.get('kind') == 'draw' for s in steps)} drawn."
