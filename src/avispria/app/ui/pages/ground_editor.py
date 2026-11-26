# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Correcting the ground on the map, before the canopy heights are measured from it.

* **Ground here**: click a place where the surface is the ground (a courtyard, a path, a lawn
  the ground model missed). The ground meets the surface there, fading out over 25 m.
* **Not ground**: draw an area (the polygon or square tool on the map) over something the ground
  model took for ground (a flat roof, a hedge, a parked truck). The ground inside is made again
  from the ground around it.
* **Remove a mark**: click a mark to take it away.

The marks are saved at once (``results/edits/ground.json``); every height follows when the
analyses run again (**Apply the corrections**).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nicegui import run, ui

from avispria.app import edits
from avispria.app.edits import EditError, EditFile
from avispria.app.ui.pages.tree_editor import M_PER_DEG, circle
from avispria.app.ui.result_map import ResultMap

DRAW = {
    "draw": {
        "polygon": True,
        "rectangle": True,
        "polyline": False,
        "circle": False,
        "marker": False,
        "circlemarker": False,
    },
    "edit": False,
}
MODES = {
    "ground": ("pin_drop", "Ground here", "Click a place where the surface is the ground."),
    "not": (
        "hide_source",
        "Not ground",
        "Draw an area with the polygon or square tool on the map (top left) over what is not "
        "ground: a flat roof, a hedge, a parked truck.",
    ),
    "remove": ("wrong_location", "Remove a mark", "Click a mark to take it away."),
}
STYLES = {
    "ground": {"color": "#7BE08A", "weight": 2, "fillOpacity": 0.6},
    "not": {"color": "#F08A5D", "weight": 2, "dashArray": "6 4", "fillOpacity": 0.2},
}


def _inside(lon: float, lat: float, ring: list[list[float]]) -> bool:
    """Whether a point lies inside a ring (ray casting; fine for small areas)."""
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
        if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def mark_at(steps: list[dict[str, Any]], lon: float, lat: float) -> int | None:
    """The index of the mark a click at (lon, lat) means: a point within 3 m, or an area
    (the last one drawn, where areas overlap)."""
    k = math.cos(math.radians(lat)) * M_PER_DEG
    for i in reversed(range(len(steps))):
        s = steps[i]
        if s.get("kind") == "ground":
            if math.hypot((s["lon"] - lon) * k, (s["lat"] - lat) * M_PER_DEG) <= 3.0:
                return i
        elif "ring" in s and _inside(lon, lat, s["ring"]):
            return i
    return None


def layers(steps: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    points, areas = [], []
    for s in steps:
        if s.get("kind") == "ground":
            ring = circle(s["lon"], s["lat"], 1.2, sides=12)
            points.append(
                {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]}}
            )
        elif s.get("kind") == "not-ground":
            ring = [*s["ring"], s["ring"][0]]
            areas.append(
                {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]}}
            )
    return {
        "ground": {"type": "FeatureCollection", "features": points},
        "not": {"type": "FeatureCollection", "features": areas},
    }


class GroundEditor:
    def __init__(
        self, folder: Path, rmap: ResultMap, applied: Callable[[], Any], waiting: bool = False
    ) -> None:
        self.results, self.rmap, self.applied = folder / "results", rmap, applied
        self.waiting = waiting  # saved marks are not in the heights yet
        self.mode = "ground"
        rmap.map.on("map-click", self._clicked)
        rmap.map.on("draw:created", self._drawn)
        with ui.column().classes("w-full gap-2 av-editor").mark("ground-editor"):
            ui.label("Correct the ground").classes("av-group-title")
            with ui.row().classes("gap-1 items-center"):
                self.buttons = {
                    key: ui.button(label, icon=icon, on_click=lambda k=key: self.set_mode(k))
                    .props("no-caps dense")
                    .mark(f"ground-mode-{key}")
                    for key, (icon, label, _) in MODES.items()
                }
            self.hint = ui.label().classes("text-sm av-muted").mark("ground-hint")
            with ui.row().classes("gap-1 items-center"):
                self.undo = ui.button("Undo", icon="undo", on_click=lambda: self._do("undo"))
                self.undo.props("no-caps flat dense").mark("ground-undo")
                self.redo = ui.button("Redo", icon="redo", on_click=lambda: self._do("redo"))
                self.redo.props("no-caps flat dense").mark("ground-redo")
                self.reset = ui.button(
                    "Reset to automatic", icon="restart_alt", on_click=lambda: self._do("reset")
                )
                self.reset.props("no-caps flat dense").mark("ground-reset")
            self.status = ui.column().classes("w-full gap-1").mark("ground-status")
        self.set_mode("ground")
        ui.timer(0.05, self.refresh, once=True)

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        for key, button in self.buttons.items():
            button.props(remove="outline unelevated color")
            button.props("unelevated color=primary" if key == mode else "outline color=grey-8")
        self.hint.set_text(MODES[mode][2])

    def _file(self) -> EditFile:
        return EditFile(self.results, edits.GROUND)

    async def refresh(self) -> None:
        try:
            file = await run.io_bound(self._file)
        except EditError as exc:
            ui.notify(str(exc), type="negative")
            return
        for name, data in layers(file.steps).items():
            self.rmap.shapes(f"ground-{name}", data, STYLES[name])
        self.undo.set_enabled(file.can_undo)
        self.redo.set_enabled(file.can_redo)
        self.reset.set_enabled(bool(file.steps))
        points = sum(1 for s in file.steps if s.get("kind") == "ground")
        areas = len(file.steps) - points
        self.status.clear()
        with self.status:
            if not file.steps:
                ui.label("No marks: the ground is as the analysis found it.").classes("text-sm")
                return
            ui.label(f"{points} ground point(s), {areas} not-ground area(s).").classes(
                "text-sm"
            ).mark("ground-counts")
            if not self.waiting:
                ui.label("The heights and every analysis include these marks.").classes(
                    "text-xs av-muted"
                )
                return
            ui.button("Apply the corrections", icon="play_arrow", on_click=self.applied).props(
                "no-caps"
            ).mark("ground-apply")
            ui.label(
                "Saved, but not in the numbers yet: every height (and so every analysis) "
                "follows when the analyses run again."
            ).classes("text-xs av-muted")

    async def _save(self, steps: list[dict[str, Any]]) -> None:
        try:
            await run.io_bound(self._file().change, steps)
        except (OSError, EditError) as exc:
            ui.notify(f"Not saved: {exc}", type="negative", multi_line=True)
            return
        self.waiting = True
        await self.refresh()

    async def _clicked(self, e: Any) -> None:
        where = e.args.get("latlng") or {}
        lat, lon = float(where.get("lat", 0)), float(where.get("lng", 0))
        steps = self._file().steps
        if self.mode == "ground":
            await self._save([*steps, edits.ground_point(lon, lat)])
        elif self.mode == "remove":
            found = mark_at(steps, lon, lat)
            if found is None:
                ui.notify("No mark there.", type="info")
                return
            await self._save(steps[:found] + steps[found + 1 :])

    async def _drawn(self, e: Any) -> None:
        corners = (e.args.get("layer") or {}).get("_latlngs") or []
        while corners and isinstance(corners[0], list):  # polygons nest their rings
            corners = corners[0]
        try:
            area = edits.not_ground([(float(c["lng"]), float(c["lat"])) for c in corners])
        except (EditError, KeyError, TypeError, ValueError):
            ui.notify("That area could not be read: draw it again.", type="warning")
            return
        self.set_mode("not")
        await self._save([*self._file().steps, area])

    async def _do(self, action: str) -> None:
        file = self._file()
        await run.io_bound(getattr(file, action))
        self.waiting = True
        await self.refresh()
