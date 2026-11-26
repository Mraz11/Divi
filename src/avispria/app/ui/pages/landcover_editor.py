# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Correcting the land cover on the map: paint areas with a class, and move the class limits
with a preview.

* **Paint**: choose a class, then draw an area (the polygon or square tool on the map). Painted
  cells are certain; a later area paints over an earlier one. *Remove an area* takes one away.
* **Class limits**: the heights, the green and smoothness limits and the smallest building that
  the rules use (core/landcover.py). Moving one redraws the map's preview in well under a
  second; **Keep these limits** saves them.
* **Find what to check**: the confidence layer is dark where the rules were unsure.

Every change redraws the preview layer ("Land cover, preview"), which is exactly what **Apply the
corrections** will make. Corrections are saved at once in ``results/edits/landcover.json``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from nicegui import run, ui

from avispria.app.edits import EditError, EditFile
from avispria.app.landcover_edits import (
    LANDCOVER,
    LIMITS,
    limits,
    paint_step,
    thresholds_step,
)
from avispria.app.landcover_preview import Look, inputs, look
from avispria.app.ui.pages.ground_editor import mark_at
from avispria.app.ui.result_map import ResultMap
from avispria.core.landcover import CLASSES, PAINTABLE

PREVIEW_LAYER = "landcover_preview"


def _hex(code: int) -> str:
    r, g, b = CLASSES[code][1]
    return f"#{r:02X}{g:02X}{b:02X}"


def areas_by_class(steps: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    out: dict[int, list[dict[str, Any]]] = {}
    for s in steps:
        if s.get("kind") == "paint":
            ring = [*s["ring"], s["ring"][0]]
            geometry = {"type": "Polygon", "coordinates": [ring]}
            out.setdefault(int(s["class"]), []).append({"type": "Feature", "geometry": geometry})
    return {k: {"type": "FeatureCollection", "features": v} for k, v in out.items()}


def changes(found: Look) -> list[tuple[str, float, float]]:
    """(class, before, preview) for the classes whose share changes by 0.1 points or more."""
    names = sorted(set(found.before) | set(found.shares))
    rows = [(n, found.before.get(n, 0.0), found.shares.get(n, 0.0)) for n in names]
    return [r for r in rows if abs(r[2] - r[1]) >= 0.1]


class LandCoverEditor:
    def __init__(
        self, folder: Path, rmap: ResultMap, applied: Callable[[], Any], waiting: bool = False
    ) -> None:
        self.results, self.rmap, self.applied = folder / "results", rmap, applied
        self.waiting = waiting
        self.removing = False
        self.code = PAINTABLE[0]
        self.drawn: set[int] = set()
        self.pending: ui.timer | None = None
        self.base: dict[str, float] = {}  # the profile's own limits
        rmap.map.on("draw:created", self._drawn)
        rmap.map.on("map-click", self._clicked)
        with ui.column().classes("w-full gap-2 av-editor").mark("cover-editor"):
            ui.label("Correct the land cover").classes("av-group-title")
            ui.label(
                "Choose a class, then draw an area with the polygon or square tool on the map "
                "(top left): everything inside gets that class."
            ).classes("text-sm")
            with ui.row().classes("w-full gap-2 items-center no-wrap"):
                self.paint_class = (
                    ui.select(
                        {c: CLASSES[c][0] for c in PAINTABLE},
                        value=self.code,
                        label="Paint with",
                        on_change=lambda e: self._choose(int(e.value)),
                    )
                    .props("outlined dense options-dense")
                    .classes("grow")
                    .mark("paint-class")
                )
                self.swatch = ui.element("div").classes("av-swatch av-swatch-lg")
                self.remove = (
                    ui.button("Remove an area", icon="wrong_location", on_click=self._toggle_remove)
                    .props("no-caps outline dense")
                    .mark("paint-remove")
                )
            self.hint = ui.label().classes("text-xs av-muted").mark("cover-hint")
            with ui.row().classes("gap-1 items-center"):
                self.undo = ui.button("Undo", icon="undo", on_click=lambda: self._do("undo"))
                self.undo.props("no-caps flat dense").mark("cover-undo")
                self.redo = ui.button("Redo", icon="redo", on_click=lambda: self._do("redo"))
                self.redo.props("no-caps flat dense").mark("cover-redo")
                self.reset = ui.button(
                    "Reset to automatic", icon="restart_alt", on_click=lambda: self._do("reset")
                )
                self.reset.props("no-caps flat dense").mark("cover-reset")
            self.status = ui.column().classes("w-full gap-1").mark("cover-status")
            with ui.expansion("Class limits", icon="tune").classes("w-full").mark("limits-box"):
                ui.label(
                    "The rules decide each class from height, colour and smoothness. Move a "
                    "limit to see the land cover change on the map (the preview layer); keep "
                    "the limits that fit this site."
                ).classes("text-sm")
                self.sliders: dict[str, ui.slider] = {}
                self.values: dict[str, ui.label] = {}
                for key, (label, _, low, high, step) in LIMITS.items():
                    with ui.row().classes("w-full items-center justify-between no-wrap"):
                        ui.label(label).classes("text-sm")
                        self.values[key] = ui.label().classes("text-sm av-mono")
                    self.sliders[key] = (
                        ui.slider(min=low, max=high, step=step, value=low)
                        .props("dense")
                        .on("update:model-value", self._moved, throttle=0.3)
                        .mark(f"limit-{key}")
                    )
                with ui.row().classes("gap-2"):
                    ui.button("Keep these limits", icon="save", on_click=self._keep).props(
                        "no-caps"
                    ).mark("limits-keep")
                    ui.button(
                        "The profile's limits", icon="restart_alt", on_click=self._profile_limits
                    ).props("no-caps flat").mark("limits-profile")
            self.table = ui.column().classes("w-full gap-0").mark("cover-changes")
            ui.button(
                "Find what to check (confidence)",
                icon="visibility",
                on_click=lambda: rmap.refresh_layers("confidence"),
            ).props("no-caps flat dense").mark("show-confidence")
            ui.label(
                "On the confidence layer, dark is where the rules were unsure: shade, heights "
                "near a limit, flat green roofs. Paint those places if they are wrong."
            ).classes("text-xs av-muted")
        self._choose(self.code)
        ui.timer(0.05, self.refresh, once=True)

    # ---- state --------------------------------------------------------------------------------

    def _file(self) -> EditFile:
        return EditFile(self.results, LANDCOVER)

    def _choose(self, code: int) -> None:
        self.code, self.removing = code, False
        self.swatch.style(f"background:{_hex(code)}")
        self.remove.props(remove="unelevated color").props("outline")
        self.hint.set_text(f"Areas you draw now become: {CLASSES[code][0]}.")

    def _toggle_remove(self) -> None:
        self.removing = not self.removing
        self.remove.props(remove="outline unelevated color")
        self.remove.props("unelevated color=primary" if self.removing else "outline")
        self.hint.set_text(
            "Click a painted area to remove it."
            if self.removing
            else f"Areas you draw now become: {CLASSES[self.code][0]}."
        )

    async def refresh(self, preview: bool = True) -> None:
        try:
            file = await run.io_bound(self._file)
            base = (await run.io_bound(inputs, self.results)).prof
        except (EditError, ValueError) as exc:
            ui.notify(str(exc), type="negative", multi_line=True)
            return
        self.base = {k: float(getattr(base, k)) for k in LIMITS}
        steps = file.steps
        shown = areas_by_class(steps)
        for code in self.drawn | set(shown):
            self.rmap.shapes(
                f"paint-{code}",
                shown.get(code),
                {"color": _hex(code), "weight": 2, "dashArray": "5 3", "fillOpacity": 0.15},
            )
        self.drawn = set(shown)
        kept = limits(steps)
        for key, slider in self.sliders.items():
            value = kept.get(key, getattr(base, key))
            slider.set_value(value)
            self._label(key, value)
        self.undo.set_enabled(file.can_undo)
        self.redo.set_enabled(file.can_redo)
        self.reset.set_enabled(bool(steps))
        self._status(steps, kept)
        if preview and steps:
            await self._preview(steps)

    def _label(self, key: str, value: float) -> None:
        unit = LIMITS[key][1]
        self.values[key].set_text(f"{value:g} {unit}".strip())

    def _status(self, steps: list[dict[str, Any]], kept: dict[str, float]) -> None:
        self.status.clear()
        areas = sum(1 for s in steps if s.get("kind") == "paint")
        with self.status:
            if not steps:
                ui.label("No corrections: the land cover is as the rules made it.").classes(
                    "text-sm"
                )
                return
            limits_text = f"; {len(kept)} limit(s) set" if kept else ""
            ui.label(f"{areas} painted area(s){limits_text}.").classes("text-sm").mark(
                "cover-counts"
            )
            if not self.waiting:
                ui.label("The numbers and files include these corrections.").classes(
                    "text-xs av-muted"
                )
                return
            ui.button("Apply the corrections", icon="play_arrow", on_click=self.applied).props(
                "no-caps"
            ).mark("cover-apply")
            ui.label(
                "Saved, but not in the numbers yet: the map shows the preview; the land cover "
                "and everything after it (buildings, roads, shade, heat, 3-30-300) follow when "
                "the analyses run again."
            ).classes("text-xs av-muted")

    # ---- preview ------------------------------------------------------------------------------

    def _current(self) -> dict[str, float]:
        return {k: float(s.value) for k, s in self.sliders.items()}

    def _moved(self) -> None:
        for key, slider in self.sliders.items():
            self._label(key, float(slider.value))
        if self.pending is not None:
            self.pending.cancel()
        self.pending = ui.timer(0.35, self._preview_moved, once=True)

    async def _preview_moved(self) -> None:
        try:
            trial = thresholds_step(self._current())
        except EditError as exc:
            ui.notify(str(exc), type="warning")
            return
        await self._preview([*self._file().steps, trial])

    async def _preview(self, steps: list[dict[str, Any]]) -> None:
        try:
            found = await run.io_bound(look, self.results, steps)
        except (EditError, ValueError, OSError) as exc:
            ui.notify(f"No preview: {exc}", type="warning", multi_line=True)
            return
        self.rmap.refresh_layers(PREVIEW_LAYER)
        self.table.clear()
        with self.table:
            rows = changes(found)
            if not rows:
                ui.label("The preview changes no class by 0.1% or more.").classes("text-xs")
                return
            ui.label("Preview, share of the area (now, then with these corrections)").classes(
                "av-label"
            )
            for name, before, after in rows:
                with ui.row().classes("w-full justify-between no-wrap text-sm"):
                    ui.label(name)
                    ui.label(f"{before:.1f}% → {after:.1f}%").classes("av-mono")

    # ---- saving -------------------------------------------------------------------------------

    async def _save(self, steps: list[dict[str, Any]]) -> None:
        try:
            await run.io_bound(self._file().change, steps)
        except (OSError, EditError) as exc:
            ui.notify(f"Not saved: {exc}", type="negative", multi_line=True)
            return
        self.waiting = True
        await self.refresh()

    async def _drawn(self, e: Any) -> None:
        corners = (e.args.get("layer") or {}).get("_latlngs") or []
        while corners and isinstance(corners[0], list):
            corners = corners[0]
        try:
            ring = [(float(c["lng"]), float(c["lat"])) for c in corners]
            step = paint_step(self.code, ring)
        except (EditError, KeyError, TypeError, ValueError):
            ui.notify("That area could not be read: draw it again.", type="warning")
            return
        await self._save([*self._file().steps, step])

    async def _clicked(self, e: Any) -> None:
        if not self.removing:
            return
        where = e.args.get("latlng") or {}
        steps = self._file().steps
        paints = [s if s.get("kind") == "paint" else {} for s in steps]
        found = mark_at(paints, float(where.get("lng", 0)), float(where.get("lat", 0)))
        if found is None:
            ui.notify("No painted area there.", type="info")
            return
        await self._save(steps[:found] + steps[found + 1 :])

    async def _keep(self) -> None:
        moved = {k: v for k, v in self._current().items() if abs(v - self.base.get(k, v)) > 1e-9}
        try:
            step = thresholds_step(moved)
        except EditError as exc:
            ui.notify(str(exc), type="warning")
            return
        await self._save([*self._file().steps, step])
        ui.notify("Limits kept.", type="positive")

    async def _profile_limits(self) -> None:
        await self._save([*self._file().steps, {"kind": "thresholds", "values": {}}])

    async def _do(self, action: str) -> None:
        file = self._file()
        await run.io_bound(getattr(file, action))
        self.waiting = True
        await self.refresh()
