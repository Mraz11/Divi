# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Correcting buildings and roads on the map.

* **Buildings**: draw a missed building, remove what is not one, enter a measured height, mark a
  roof green or not green. Steps in ``results/edits/buildings.json``.
* **Roads**: draw a road as a line with a width (it always counts as a road), or remove one
  (it stays paved ground, a yard). Steps in ``results/edits/roads.json``.
"""

from __future__ import annotations

import itertools
import math
from typing import Any, ClassVar

from nicegui import ui

from avispria.app import map_edits as me
from avispria.app.edits import EditError
from avispria.app.ui.pages.map_editor import (
    MapEditor,
    Steps,
    collection,
    dot,
    draw_tools,
    ring_feature,
)
from avispria.app.ui.pages.tree_editor import M_PER_DEG

BUILDING_DRAW = draw_tools("polygon", "rectangle")
ROAD_DRAW = draw_tools("polyline")
POINT_STYLES = {
    "remove": {"color": "#F08A5D", "weight": 2, "fillOpacity": 0.7},
    "height": {"color": "#5FD3E6", "weight": 2, "fillOpacity": 0.7},
    "green": {"color": "#7BE08A", "weight": 2, "fillOpacity": 0.7},
    "not-green": {"color": "#C9C9C9", "weight": 2, "fillOpacity": 0.7},
}


class BuildingEditor(MapEditor):
    title = "Correct the buildings"
    name = me.BUILDINGS
    modes: ClassVar[dict[str, tuple[str, str, str]]] = {
        "draw": (
            "add_location",
            "Draw",
            "Draw a missed building with the polygon or square tool on the map (top left).",
        ),
        "remove": (
            "wrong_location",
            "Remove",
            "Click what is not a building (a tank, a wall, a tree the rules took for a roof).",
        ),
        "height": ("straighten", "Height", "Click a building, then enter its measured height."),
        "green": ("eco", "Green roof", "Click a building whose roof is green (a roof garden)."),
        "not-green": (
            "block",
            "Not green",
            "Click a building whose roof is not green (green paint, shade cloth).",
        ),
    }

    def extra(self) -> None:
        self.picked: tuple[float, float] | None = None
        self.height_box = ui.row().classes("w-full gap-2 items-center no-wrap")
        self.height_box.set_visibility(False)
        with self.height_box:
            self.height_input = (
                ui.number("Height, m", min=1, max=400, step=0.1)
                .props("outlined dense")
                .classes("grow")
                .mark("building-height")
            )
            ui.button("Save the height", icon="save", on_click=self._save_height).props(
                "no-caps"
            ).mark("building-height-save")

    def set_mode(self, mode: str) -> None:
        super().set_mode(mode)
        if hasattr(self, "height_box"):
            self.height_box.set_visibility(mode == "height" and self.picked is not None)

    def click(self, lon: float, lat: float, steps: Steps) -> Steps | None:
        if self.mode == "height":
            self.picked = (lon, lat)
            self.height_box.set_visibility(True)
            self.hint.set_text("Enter the measured height of the building you clicked.")
            return None
        if self.mode in ("remove", "green", "not-green"):
            return [*steps, me.point(self.mode, lon, lat)]
        return None

    async def _save_height(self) -> None:
        if self.picked is None or self.height_input.value in (None, ""):
            ui.notify("Click a building, then enter its height.", type="warning")
            return
        try:
            step = me.height(*self.picked, float(self.height_input.value))
        except EditError as exc:
            ui.notify(str(exc), type="warning")
            return
        self.picked = None
        self.height_box.set_visibility(False)
        await self.save([*self.file().steps, step])

    def drawn(self, shape: list[tuple[float, float]], kind: str, steps: Steps) -> Steps | None:
        self.set_mode("draw")
        return [*steps, me.area("draw", shape)]

    def layers(self, steps: Steps) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
        drawn = [ring_feature(s["ring"]) for s in steps if s.get("kind") == "draw"]
        out = {
            "drawn": (
                collection(drawn),
                {"color": "#F08A5D", "weight": 2, "dashArray": "5 3", "fillOpacity": 0.2},
            )
        }
        for kind, style in POINT_STYLES.items():
            points = [dot(s["lon"], s["lat"]) for s in steps if s.get("kind") == kind]
            out[kind] = (collection(points), style)
        return out

    def describe(self, steps: Steps) -> str:
        names = {
            "draw": "drawn",
            "remove": "removed",
            "height": "height(s) set",
            "green": "green roof(s)",
            "not-green": "roof(s) not green",
        }
        found = [
            f"{sum(s.get('kind') == k for s in steps)} {label}"
            for k, label in names.items()
            if any(s.get("kind") == k for s in steps)
        ]
        return "Buildings: " + ", ".join(found) + "."


class RoadEditor(MapEditor):
    title = "Correct the roads"
    name = me.ROADS
    modes: ClassVar[dict[str, tuple[str, str, str]]] = {
        "draw": (
            "add_location",
            "Draw",
            "Draw a missed road with the line tool on the map (top left): click along its "
            "centre, then click the last point again to finish.",
        ),
        "remove": (
            "wrong_location",
            "Remove",
            "Click a road that is not one (a yard, a car park): it stays paved ground.",
        ),
    }

    def extra(self) -> None:
        self.width = (
            ui.number("Width of roads you draw, m", value=6.0, min=2, max=40, step=0.5)
            .props("outlined dense")
            .classes("w-full")
            .mark("road-width")
        )

    def click(self, lon: float, lat: float, steps: Steps) -> Steps | None:
        if self.mode != "remove":
            return None
        drawn = [s if s.get("kind") == "draw" else {} for s in steps]
        own = _on_drawn_road(drawn, lon, lat)
        if own is not None:  # a road drawn by hand: take the drawing away
            return steps[:own] + steps[own + 1 :]
        return [*steps, me.point("remove", lon, lat)]

    def drawn(self, shape: list[tuple[float, float]], kind: str, steps: Steps) -> Steps | None:
        self.set_mode("draw")
        return [*steps, me.road(shape, float(self.width.value or 6.0))]

    def layers(self, steps: Steps) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
        lines = [
            {"type": "Feature", "geometry": {"type": "LineString", "coordinates": s["line"]}}
            for s in steps
            if s.get("kind") == "draw"
        ]
        removed = [dot(s["lon"], s["lat"], 2.0) for s in steps if s.get("kind") == "remove"]
        return {
            "drawn": (collection(lines), {"color": "#9AA5B1", "weight": 6, "opacity": 0.9}),
            "removed": (collection(removed), POINT_STYLES["remove"]),
        }

    def describe(self, steps: Steps) -> str:
        drawn = sum(s.get("kind") == "draw" for s in steps)
        return f"Roads: {drawn} drawn, {len(steps) - drawn} removed."


def _on_drawn_road(steps: Steps, lon: float, lat: float, reach_m: float = 6.0) -> int | None:
    """The last drawn road passing within ``reach_m`` of (lon, lat): its index."""
    k = math.cos(math.radians(lat)) * M_PER_DEG
    for i in reversed(range(len(steps))):
        line = steps[i].get("line") or []
        xy = [((a - lon) * k, (b - lat) * M_PER_DEG) for a, b in line]
        for (x1, y1), (x2, y2) in itertools.pairwise(xy):
            dx, dy = x2 - x1, y2 - y1
            t = max(0.0, min(1.0, -(x1 * dx + y1 * dy) / (dx * dx + dy * dy or 1.0)))
            if math.hypot(x1 + t * dx, y1 + t * dy) <= reach_m:
                return i
    return None
