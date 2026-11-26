# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Correcting the trees on the map: add a missed tree, remove a roof or a double, move a top,
and set what was measured in the field (height, crown, stem diameter, species, notes).

Each correction is saved at once (``results/edits/trees.json``) and drawn at once; the numbers
(biomass, CO2) follow when the analyses run again (**Apply the corrections**, a few seconds).
Undo, redo and "Reset to automatic" work on the saved list; the automatic trees are kept.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nicegui import run, ui

from avispria.app import edits
from avispria.app.edits import EditError, EditFile
from avispria.app.tree_list import Preview, preview
from avispria.app.ui.result_map import ResultMap
from avispria.app.ui.widgets import PathField

MODES = {
    "select": ("near_me", "Select", "Click a tree to see and correct its values."),
    "add": (
        "add_location",
        "Add",
        "Click where a missed tree's top is: its height and crown are read from the canopy.",
    ),
    "move": ("open_with", "Move", "Click a tree, then click where its top really is."),
    "remove": (
        "wrong_location",
        "Remove",
        "Click what is not a tree (a roof, a pole, a tree found twice) to take it out.",
    ),
}
STYLES = {  # source -> map style
    "auto": {"color": "#F2D96B", "weight": 1.5, "fillOpacity": 0.05},
    "edited": {"color": "#5FD3E6", "weight": 2, "fillOpacity": 0.15},
    "added": {"color": "#7BE08A", "weight": 2, "fillOpacity": 0.2},
    "selected": {"color": "#FFFFFF", "weight": 3, "fill": False},
}
LEGEND = {"auto": "found automatically", "edited": "corrected", "added": "added by hand"}
COLUMNS = [
    {"name": "id", "label": "Tree", "field": "id", "align": "left", "sortable": True},
    {"name": "source", "label": "Made", "field": "source", "align": "left", "sortable": True},
    {"name": "height_m", "label": "Height m", "field": "height_m", "sortable": True},
    {"name": "diameter_m", "label": "Crown m", "field": "diameter_m", "sortable": True},
    {"name": "dbh_cm", "label": "DBH cm", "field": "dbh_cm", "sortable": True},
    {"name": "species", "label": "Species", "field": "species", "align": "left"},
]
M_PER_DEG = 111_320.0


def circle(lon: float, lat: float, radius_m: float, sides: int = 20) -> list[list[float]]:
    """A closed ring of longitude/latitude around a point (for drawing a crown)."""
    r = max(radius_m, 0.4)
    k = math.cos(math.radians(lat))
    ring = [
        [
            lon + r * math.cos(a) / (M_PER_DEG * k),
            lat + r * math.sin(a) / M_PER_DEG,
        ]
        for a in (2 * math.pi * i / sides for i in range(sides))
    ]
    return [*ring, ring[0]]


def crowns(trees: list[dict[str, Any]]) -> dict[str, Any]:
    features = [
        {
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [circle(t["lon"], t["lat"], t["diameter_m"] / 2)],
            },
            "properties": {"id": t["id"]},
        }
        for t in trees
    ]
    return {"type": "FeatureCollection", "features": features}


def nearest_tree(trees: list[dict[str, Any]], lon: float, lat: float) -> dict[str, Any] | None:
    """The tree a click at (lon, lat) means: within its crown or 2 m of its top."""
    k = math.cos(math.radians(lat)) * M_PER_DEG
    best, best_d = None, float("inf")
    for t in trees:
        d = math.hypot((t["lon"] - lon) * k, (t["lat"] - lat) * M_PER_DEG)
        if d <= max(2.0, t["diameter_m"] / 2) and d < best_d:
            best, best_d = t, d
    return best


def _number(text: object) -> float | str:
    value = str(text or "").strip()
    return float(value) if value else ""


class TreeEditor:
    """The tools beside the map; the map and its tree layers belong to ``rmap``."""

    def __init__(
        self, folder: Path, rmap: ResultMap, applied: Callable[[], Any], waiting: bool = False
    ) -> None:
        self.waiting = waiting  # saved corrections are not in the numbers yet
        self.results = folder / "results"
        self.folder, self.rmap, self.applied = folder, rmap, applied
        self.mode = "select"
        self.selected: dict[str, Any] | None = None
        self.moving: dict[str, Any] | None = None
        self.view: Preview | None = None
        rmap.map.on("map-click", self._clicked)
        with ui.column().classes("w-full gap-2 av-editor").mark("tree-editor"):
            ui.label("Correct the trees").classes("av-group-title")
            with ui.row().classes("gap-1 items-center"):
                self.buttons = {
                    key: ui.button(label, icon=icon, on_click=lambda k=key: self.set_mode(k))
                    .props("no-caps dense")
                    .mark(f"tree-mode-{key}")
                    for key, (icon, label, _) in MODES.items()
                }
            self.hint = ui.label().classes("text-sm av-muted").mark("tree-hint")
            with ui.row().classes("gap-1 items-center"):
                self.undo = ui.button("Undo", icon="undo", on_click=self._undo)
                self.undo.props("no-caps flat dense").mark("tree-undo")
                self.redo = ui.button("Redo", icon="redo", on_click=self._redo)
                self.redo.props("no-caps flat dense").mark("tree-redo")
                self.reset = ui.button(
                    "Reset to automatic", icon="restart_alt", on_click=self._reset
                )
                self.reset.props("no-caps flat dense").mark("tree-reset")
            self.status = ui.column().classes("w-full gap-1").mark("tree-status")
            self.form = ui.column().classes("w-full gap-2").mark("tree-form")
            with ui.expansion("Import a field table", icon="upload_file").classes("w-full"):
                ui.label(
                    "A CSV with lat and lon (as a GPS gives them) and any of height_m, dbh_cm, "
                    "crown_diameter_m, species, notes. Each row corrects the tree at its place, "
                    "or adds one where none was found."
                ).classes("text-sm")
                self.table_file = PathField(
                    "Field table (CSV)", directory=False, suffixes=[".csv"], marker="field-table"
                )
                ui.button("Import", icon="upload_file", on_click=self._import).props(
                    "no-caps outline"
                ).mark("field-import")
            with ui.row().classes("gap-3 items-center flex-wrap"):
                for key, text in LEGEND.items():
                    with ui.row().classes("items-center gap-1 no-wrap"):
                        ui.element("div").classes("av-swatch").style(
                            f"border:2px solid {STYLES[key]['color']}"
                        )
                        ui.label(text).classes("text-xs")
        self.set_mode("select")
        ui.timer(0.05, self.refresh, once=True)

    def table(self) -> None:
        """The trees as a table under the map; a row click selects the tree on the map."""
        with ui.column().classes("w-full gap-1").mark("tree-table-box"):
            ui.label("Trees").classes("av-group-title")
            self.grid = (
                ui.table(columns=COLUMNS, rows=[], row_key="id", pagination=10)
                .props("dense flat")
                .classes("w-full")
                .mark("tree-table")
            )
            self.grid.on("rowClick", lambda e: self._pick_row(e.args))

    # ---- state -------------------------------------------------------------------------------

    def set_mode(self, mode: str) -> None:
        self.mode, self.moving = mode, None
        for key, button in self.buttons.items():
            button.props(remove="outline unelevated color")
            button.props("unelevated color=primary" if key == mode else "outline color=grey-8")
        self.hint.set_text(MODES[mode][2])

    async def refresh(self) -> None:
        try:
            self.view = await run.io_bound(preview, self.results)
        except (ValueError, EditError) as exc:
            self.status.clear()
            with self.status:
                ui.label(str(exc)).classes("av-problem-text")
            return
        trees = self.view.trees
        for source in ("auto", "edited", "added"):
            mine = [t for t in trees if t["source"] == source]
            self.rmap.shapes(f"trees-{source}", crowns(mine), STYLES[source])
        if self.selected is not None:
            self.selected = next((t for t in trees if t["id"] == self.selected["id"]), None)
        self._show_selected()
        if hasattr(self, "grid"):
            self.grid.rows = trees
            self.grid.update()
        file = EditFile(self.results, edits.TREES)
        self.undo.set_enabled(file.can_undo)
        self.redo.set_enabled(file.can_redo)
        self.reset.set_enabled(bool(file.steps))
        self._status(file)

    def _status(self, file: EditFile) -> None:
        self.status.clear()
        count = len(self.view.trees) if self.view else 0
        counts = self.view.applied.record() if self.view else {}
        done = [f"{v} {k.replace('_', ' ')}" for k, v in counts.items() if v]
        with self.status:
            text = f"{count} trees" + (
                "; corrections: " + ", ".join(done) if done else ", as found"
            )
            ui.label(text + ".").classes("text-sm").mark("tree-counts")
            if not self.waiting:
                if done:
                    ui.label("The numbers and files include these corrections.").classes(
                        "text-xs av-muted"
                    )
                return
            ui.button("Apply the corrections", icon="play_arrow", on_click=self.applied).props(
                "no-caps"
            ).mark("tree-apply")
            ui.label(
                "Saved, but not in the numbers yet: the biomass, CO2 and the files follow when "
                "the analyses run again with them (a few seconds)."
            ).classes("text-xs av-muted")

    # ---- the map -----------------------------------------------------------------------------

    async def _clicked(self, e: Any) -> None:
        where = e.args.get("latlng") or {}
        lat, lon = float(where.get("lat", 0)), float(where.get("lng", 0))
        trees = self.view.trees if self.view else []
        hit = nearest_tree(trees, lon, lat)
        if self.mode == "add":
            await self._save(edits.tree_step("add", lon, lat))
            added = [t for t in (self.view.trees if self.view else []) if t["source"] == "added"]
            self.selected = nearest_tree(added, lon, lat)
            self._show_selected()
            if self.selected is not None and self.selected["height_m"] < 2:
                ui.notify(
                    "No canopy there: the tree is under 2 m on the map. Type its height (and "
                    "crown) below, or Undo.",
                    type="warning",
                    multi_line=True,
                )
            return
        if self.mode == "move" and self.moving is not None:
            m = self.moving
            await self._save(edits.tree_step("move", m["lon"], m["lat"], to=(lon, lat)))
            self.moving = None
            self.hint.set_text(MODES["move"][2])
            return
        if hit is None:
            ui.notify("No tree there.", type="info")
            return
        if self.mode == "remove":
            await self._save(edits.tree_step("remove", hit["lon"], hit["lat"]))
            if self.selected is not None and self.selected["id"] == hit["id"]:
                self.selected = None
            return
        if self.mode == "move":
            self.moving = hit
            self.hint.set_text(f"Tree {hit['id']}: now click where its top really is.")
        self.selected = hit
        self._show_selected()

    def _pick_row(self, args: Any) -> None:
        row = args[1] if isinstance(args, list) and len(args) > 1 else None
        if isinstance(row, dict):
            self.selected = row
            self._show_selected()
            self.rmap.fly_to(row["lat"], row["lon"])

    def _show_selected(self) -> None:
        t = self.selected
        self.rmap.shapes("trees-selected", crowns([t]) if t else None, STYLES["selected"])
        self.form.clear()
        if t is None:
            return
        with self.form:
            ui.label(f"Tree {t['id']} ({LEGEND.get(t['source'], t['source'])})").classes(
                "font-bold"
            ).mark("tree-selected")
            measured = t.get("height_measured")
            with ui.row().classes("w-full gap-2 no-wrap"):
                height = (
                    ui.number(
                        "Height, m",
                        value=t["height_m"] if measured else None,
                        placeholder=f"model: {t['height_m']}",
                        min=0,
                    )
                    .props("outlined dense")
                    .classes("grow")
                    .mark("tree-height")
                )
                crown = (
                    ui.number(
                        "Crown, m", value=None, placeholder=f"model: {t['diameter_m']}", min=0
                    )
                    .props("outlined dense")
                    .classes("grow")
                    .mark("tree-crown")
                )
                dbh = (
                    ui.number("DBH, cm", value=t.get("dbh_cm"), min=0)
                    .props("outlined dense")
                    .classes("grow")
                    .mark("tree-dbh")
                )
            species = ui.input("Species", value=t.get("species") or "").props("outlined dense")
            species.classes("w-full").mark("tree-species")
            notes = ui.input("Notes", value=t.get("notes") or "").props("outlined dense")
            notes.classes("w-full").mark("tree-notes")

            async def save() -> None:
                values = {
                    "height_m": _number(height.value),
                    "dbh_cm": _number(dbh.value),
                    "species": species.value,
                    "notes": notes.value,
                }
                if crown.value not in (None, ""):
                    values["diameter_m"] = _number(crown.value)
                await self._save(edits.tree_step("set", t["lon"], t["lat"], values=values))

            with ui.row().classes("gap-2"):
                ui.button("Save the values", icon="save", on_click=save).props("no-caps").mark(
                    "tree-save"
                )
                ui.button(
                    "Remove this tree",
                    icon="delete",
                    on_click=lambda: self._save(edits.tree_step("remove", t["lon"], t["lat"])),
                ).props("no-caps flat").mark("tree-remove")

    # ---- saving ------------------------------------------------------------------------------

    async def _save(self, step: dict[str, Any]) -> None:
        try:
            await run.io_bound(EditFile(self.results, edits.TREES).add, step)
        except (OSError, EditError) as exc:
            ui.notify(f"Not saved: {exc}", type="negative", multi_line=True)
            return
        self.waiting = True
        await self.refresh()

    async def _undo(self) -> None:
        await run.io_bound(EditFile(self.results, edits.TREES).undo)
        self.waiting = True
        await self.refresh()

    async def _redo(self) -> None:
        await run.io_bound(EditFile(self.results, edits.TREES).redo)
        self.waiting = True
        await self.refresh()

    async def _reset(self) -> None:
        await run.io_bound(EditFile(self.results, edits.TREES).reset)
        self.selected, self.waiting = None, True
        ui.notify("Back to the automatic trees (Undo brings the corrections back).")
        await self.refresh()

    async def _import(self) -> None:
        path = Path(self.table_file.value) if self.table_file.value else None
        if path is None or not path.is_file():
            ui.notify("Choose the field table (a CSV file) first.", type="warning")
            return
        try:
            steps = await run.io_bound(edits.read_field_table, path)
            file = EditFile(self.results, edits.TREES)
            await run.io_bound(file.change, [*file.steps, *steps])
        except (OSError, EditError) as exc:
            ui.notify(str(exc), type="negative", multi_line=True)
            return
        self.waiting = True
        ui.notify(f"{len(steps)} trees from {path.name} imported.", type="positive")
        await self.refresh()
