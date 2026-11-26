# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the smaller editors share: tools as buttons, a hint, undo, redo, reset, a status line
with **Apply the corrections**, and the map's clicks and drawn shapes passed to the tool.

A subclass names its edit file and tools, says what a click or a drawn shape does with the
current steps (returning the new list, or None for nothing), and how its steps are drawn.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

from nicegui import run, ui

from avispria.app.edits import EditError, EditFile
from avispria.app.ui.pages.tree_editor import M_PER_DEG, circle
from avispria.app.ui.result_map import ResultMap

Steps = list[dict[str, Any]]
SHAPES = {
    "polygon": True,
    "rectangle": True,
    "polyline": False,
    "circle": False,
    "marker": False,
    "circlemarker": False,
}


def draw_tools(*kinds: str) -> dict[str, Any]:
    """Leaflet.draw options showing only ``kinds`` (polygon, rectangle, polyline)."""
    return {"draw": {k: k in kinds for k in SHAPES}, "edit": False}


def collection(features: list[dict[str, Any]]) -> dict[str, Any]:
    return {"type": "FeatureCollection", "features": features}


def dot(lon: float, lat: float, radius_m: float = 1.5) -> dict[str, Any]:
    ring = circle(lon, lat, radius_m, sides=12)
    return {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]}}


def ring_feature(ring: list[list[float]]) -> dict[str, Any]:
    geometry = {"type": "Polygon", "coordinates": [[*ring, ring[0]]]}
    return {"type": "Feature", "geometry": geometry}


def near_point(
    steps: Steps, lon: float, lat: float, kinds: set[str], reach_m: float = 4.0
) -> int | None:
    """The last point step of ``kinds`` within ``reach_m`` of (lon, lat)."""
    k = math.cos(math.radians(lat)) * M_PER_DEG
    for i in reversed(range(len(steps))):
        s = steps[i]
        if s.get("kind") not in kinds or "lon" not in s:
            continue
        if math.hypot((s["lon"] - lon) * k, (s["lat"] - lat) * M_PER_DEG) <= reach_m:
            return i
    return None


def corners(args: Any) -> list[tuple[float, float]]:
    """The corners (lon, lat) of a shape drawn with Leaflet.draw."""
    found = (args.get("layer") or {}).get("_latlngs") or []
    while found and isinstance(found[0], list):
        found = found[0]
    return [(float(c["lng"]), float(c["lat"])) for c in found]


class MapEditor:
    title = ""
    name = ""  # the edit file
    modes: ClassVar[dict[str, tuple[str, str, str]]] = {}  # key -> icon, label, hint
    after = "Saved, but not in the numbers yet: they follow when the analyses run again."

    def __init__(
        self, folder: Path, rmap: ResultMap, applied: Callable[[], Any], waiting: bool = False
    ) -> None:
        self.folder, self.results, self.rmap = folder, folder / "results", rmap
        self.applied, self.waiting = applied, waiting
        self.mode = next(iter(self.modes))
        self.drawn_layers: set[str] = set()
        rmap.map.on("map-click", self._clicked)
        rmap.map.on("draw:created", self._drawn)
        with ui.column().classes("w-full gap-2 av-editor").mark(f"{self.name}-editor"):
            ui.label(self.title).classes("av-group-title")
            with ui.row().classes("gap-1 items-center"):
                self.buttons = {
                    key: ui.button(label, icon=icon, on_click=lambda k=key: self.set_mode(k))
                    .props("no-caps dense")
                    .mark(f"{self.name}-mode-{key}")
                    for key, (icon, label, _) in self.modes.items()
                }
            self.hint = ui.label().classes("text-sm av-muted").mark(f"{self.name}-hint")
            self.extra()
            with ui.row().classes("gap-1 items-center"):
                self.undo = ui.button("Undo", icon="undo", on_click=lambda: self._do("undo"))
                self.undo.props("no-caps flat dense").mark(f"{self.name}-undo")
                self.redo = ui.button("Redo", icon="redo", on_click=lambda: self._do("redo"))
                self.redo.props("no-caps flat dense").mark(f"{self.name}-redo")
                self.reset = ui.button(
                    "Reset to automatic", icon="restart_alt", on_click=lambda: self._do("reset")
                )
                self.reset.props("no-caps flat dense").mark(f"{self.name}-reset")
            self.status = ui.column().classes("w-full gap-1").mark(f"{self.name}-status")
        self.set_mode(self.mode)
        ui.timer(0.05, self.refresh, once=True)

    # ---- for subclasses -----------------------------------------------------------------------

    def extra(self) -> None:
        """Controls under the hint (settings, a selected item)."""

    def click(self, lon: float, lat: float, steps: Steps) -> Steps | None:
        return None

    def drawn(self, shape: list[tuple[float, float]], kind: str, steps: Steps) -> Steps | None:
        return None

    def layers(self, steps: Steps) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
        """name -> (GeoJSON, style) for the steps."""
        return {}

    def describe(self, steps: Steps) -> str:
        return f"{len(steps)} correction(s)."

    async def refreshed(self, steps: Steps) -> None:
        """After every refresh (a subclass may update its own controls)."""

    # ---- the frame ----------------------------------------------------------------------------

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        for key, button in self.buttons.items():
            button.props(remove="outline unelevated color")
            button.props("unelevated color=primary" if key == mode else "outline color=grey-8")
        self.hint.set_text(self.modes[mode][2])

    def file(self) -> EditFile:
        return EditFile(self.results, self.name)

    async def refresh(self) -> None:
        try:
            file = await run.io_bound(self.file)
        except EditError as exc:
            ui.notify(str(exc), type="negative", multi_line=True)
            return
        steps = file.steps
        shown = self.layers(steps)
        for name in self.drawn_layers | set(shown):
            data, style = shown.get(name, (None, {}))
            self.rmap.shapes(f"{self.name}-{name}", data, style)
        self.drawn_layers = set(shown)
        self.undo.set_enabled(file.can_undo)
        self.redo.set_enabled(file.can_redo)
        self.reset.set_enabled(bool(steps))
        self.status.clear()
        with self.status:
            if not steps:
                ui.label("No corrections: as the analysis found it.").classes("text-sm")
            else:
                ui.label(self.describe(steps)).classes("text-sm").mark(f"{self.name}-counts")
                if self.waiting:
                    ui.button(
                        "Apply the corrections", icon="play_arrow", on_click=self.applied
                    ).props("no-caps").mark(f"{self.name}-apply")
                    ui.label(self.after).classes("text-xs av-muted")
                else:
                    ui.label("The numbers and files include these corrections.").classes(
                        "text-xs av-muted"
                    )
        await self.refreshed(steps)

    async def save(self, steps: Steps) -> None:
        try:
            await run.io_bound(self.file().change, steps)
        except (OSError, EditError) as exc:
            ui.notify(f"Not saved: {exc}", type="negative", multi_line=True)
            return
        self.waiting = True
        await self.refresh()

    async def _clicked(self, e: Any) -> None:
        where = e.args.get("latlng") or {}
        try:
            new = self.click(
                float(where.get("lng", 0)), float(where.get("lat", 0)), self.file().steps
            )
        except EditError as exc:
            ui.notify(str(exc), type="warning", multi_line=True)
            return
        if new is not None:
            await self.save(new)

    async def _drawn(self, e: Any) -> None:
        try:
            shape = corners(e.args)
            new = self.drawn(shape, str(e.args.get("layerType") or ""), self.file().steps)
        except (EditError, KeyError, TypeError, ValueError):
            ui.notify("That shape could not be read: draw it again.", type="warning")
            return
        if new is not None:
            await self.save(new)

    async def _do(self, action: str) -> None:
        await run.io_bound(getattr(self.file(), action))
        self.waiting = True
        await self.refresh()
