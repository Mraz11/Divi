# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A map of a project's results: the orthophoto underneath, one result layer over it with its
legend and opacity, and outlines (tree crowns, buildings, roads, water, bare land) on top.

Everything is drawn from the project's own files on this computer (``app/tiles.py``); there is no
internet map background, so nothing leaves the computer.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import quote

import numpy as np
from nicegui import run, ui

from avispria.app.checked_areas import CHECKED
from avispria.app.figure import LayerInfo, layers
from avispria.app.tiles import STORE
from avispria.core.landcover import CLASSES
from avispria.core.qml import RAMPS

VECTORS: dict[str, tuple[str, str, dict[str, Any]]] = {
    "crowns": (
        "Tree crowns",
        "canopy/crowns.geojson",
        {"color": "#F2D96B", "weight": 1.2, "fill": False},
    ),
    "buildings": (
        "Buildings",
        "analysis/buildings.geojson",
        {"color": "#F08A5D", "weight": 1.2, "fillOpacity": 0.08},
    ),
    "roads": (
        "Roads",
        "analysis/roads.geojson",
        {"color": "#9FB4C7", "weight": 1, "fillOpacity": 0.15},
    ),
    "water": (
        "Water",
        "analysis/water.geojson",
        {"color": "#4FA3E0", "weight": 1.2, "fillOpacity": 0.25},
    ),
    "fields": (
        "Fields",
        "analysis/fields.geojson",
        {"color": "#F5F0E1", "weight": 1.4, "fill": False},
    ),
    "zones": (
        "Zones",
        "analysis/zones.geojson",
        {"color": "#8FD3FF", "weight": 1.6, "fill": False},
    ),
    "water_bodies": (
        "Water bodies",
        "analysis/water_bodies.geojson",
        {"color": "#4FC3F7", "weight": 2, "fill": False},
    ),
    "river_widths": (
        "River widths",
        "analysis/river_widths.geojson",
        {"color": "#FFFFFF", "weight": 1.5, "dashArray": "2 3"},
    ),
    "places_to_plant": (
        "Places to plant",
        "analysis/places_to_plant.geojson",
        {"color": "#B6F27A", "weight": 1.5, "fillColor": "#B6F27A", "fillOpacity": 0.6},
    ),
    "weak_patches": (
        "Weak patches",
        "analysis/weak_patches.geojson",
        {"color": "#FF8A3D", "weight": 2, "dashArray": "4 3", "fillOpacity": 0.15},
    ),
    "checked": (
        "Checked areas",
        CHECKED,
        {"color": "#FFFFFF", "weight": 2.5, "dashArray": "8 6", "fill": False},
    ),
    "bare_land": (
        "Bare land",
        "analysis/bare_land.geojson",
        {"color": "#D9A066", "weight": 1, "fillOpacity": 0.15},
    ),
}
MAX_ZOOM = 24


def _gradient(ramp: str) -> str:
    stops = ", ".join(f"{c} {t * 100:.0f}%" for t, c in RAMPS.get(ramp, RAMPS["grey"]))
    return f"linear-gradient(to right, {stops})"


def _wanted(available: dict[str, LayerInfo], wanted: Sequence[str]) -> list[str]:
    out = []
    for key in wanted:
        if key.endswith("*"):
            out += [k for k in available if k.startswith(key[:-1])]
        elif key in available:
            out.append(key)
    return out


class ResultMap:
    """The map, its layer choice, opacity, outline switches and legend."""

    def __init__(
        self,
        folder: Path,
        *,
        layer: str = "",
        offer: Sequence[str] = (),  # layers to offer first (the rest follow)
        outlines: Sequence[str] = (),  # outlines shown at the start
        height_px: int = 520,
        draw: Mapping[str, Any] | None = None,  # Leaflet.draw tools (editing areas)
    ) -> None:
        self.folder = folder
        self.results = folder / "results"
        self.token = STORE.register(folder)
        self.available = layers(self.results)
        first = _wanted(self.available, offer)
        order = first + [k for k in self.available if k not in first and k != "orthophoto"]
        self.layer = layer if layer in self.available else (order[0] if order else "")
        self.overlay: Any = None
        self.outlines: dict[str, Any] = {}
        self.drawn: dict[str, Any] = {}  # layers drawn by an editor, by name
        with ui.column().classes("w-full gap-2").mark("result-map"):
            with ui.row().classes("w-full items-end gap-3 av-map-tools"):
                self.select = (
                    ui.select(
                        {k: self.available[k].title for k in order},
                        value=self.layer or None,
                        label="Layer",
                        on_change=lambda e: self.show(str(e.value or "")),
                    )
                    .props("dense outlined options-dense")
                    .classes("min-w-64")
                    .mark("map-layer")
                )
                with ui.column().classes("gap-0"):
                    ui.label("Opacity").classes("av-label")
                    self.opacity = (
                        ui.slider(min=0, max=100, step=5, value=85, on_change=self._fade)
                        .classes("w-40")
                        .mark("map-opacity")
                    )
                for key, (title, rel, _) in VECTORS.items():
                    if (self.results / rel).is_file():
                        ui.checkbox(
                            title,
                            value=key in outlines,
                            on_change=lambda e, k=key: self.outline(k, bool(e.value)),
                        ).mark(f"outline-{key}")
            self.map = (
                ui.leaflet(
                    center=(0.0, 0.0),
                    zoom=2,
                    options={"maxZoom": MAX_ZOOM},
                    draw_control=dict(draw) if draw else False,
                    hide_drawn_items=True,
                )
                .classes("w-full av-result-map")
                .style(f"height:{height_px}px")
            )
            self.map.layers.clear()  # no internet background: nothing leaves this computer
            self.legend = ui.row().classes("w-full items-center gap-3 flex-wrap av-legend")
        if "orthophoto" in self.available:
            self.map.tile_layer(url_template=self._url("orthophoto"), options=self._options())
        if self.layer and self.layer != "orthophoto":
            self.overlay = self.map.tile_layer(
                url_template=self._url(self.layer), options=self._options(0.85)
            )
        for key in outlines:
            self.outline(key, True)
        self.map.on("init", self._fit)
        ui.timer(0.05, self._draw_legend, once=True)

    def _url(self, layer: str) -> str:
        info = self.available[layer]
        try:
            stamp = (self.results / info.source).stat().st_mtime_ns
        except OSError:
            stamp = 0
        return f"/tiles/{self.token}/{quote(layer, safe='')}/{{z}}/{{x}}/{{y}}.png?v={stamp}"

    @staticmethod
    def _options(opacity: float = 1.0) -> dict[str, Any]:
        return {"maxZoom": MAX_ZOOM, "maxNativeZoom": MAX_ZOOM, "opacity": opacity}

    async def _fit(self) -> None:
        key = self.layer or "orthophoto"
        if key not in self.available:
            return
        source = await run.io_bound(STORE.source, self.token, key)
        if source is not None:
            w, s, e, n = source.bounds_4326
            self.map.run_map_method("fitBounds", [[s, w], [n, e]])

    def show(self, layer: str) -> None:
        """Put ``layer`` over the orthophoto (or show the orthophoto alone)."""
        if self.overlay is not None:
            self.map.remove_layer(self.overlay)
            self.overlay = None
        self.layer = layer
        if layer and layer != "orthophoto" and layer in self.available:
            self.overlay = self.map.tile_layer(
                url_template=self._url(layer),
                options=self._options(self.opacity.value / 100),
            )
        ui.timer(0.01, self._draw_legend, once=True)

    def refresh_layers(self, show: str | None = None) -> None:
        """Look for the project's layers again (one was just written), then show ``show``."""
        self.available = layers(self.results)
        self.select.options = {k: v.title for k, v in self.available.items() if k != "orthophoto"}
        self.select.update()
        if show is not None:
            self.select.set_value(show) if self.select.value != show else self.show(show)

    def _fade(self) -> None:
        if self.overlay is not None:
            self.overlay.run_method("setOpacity", self.opacity.value / 100)

    def outline(self, key: str, shown: bool) -> None:
        old = self.outlines.pop(key, None)
        if old is not None:
            self.map.remove_layer(old)
        if not shown:
            return
        _, rel, style = VECTORS[key]
        try:
            data = json.loads((self.results / rel).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        options = {"style": style, "interactive": False}  # never in the way of an editor's click
        self.outlines[key] = self.map.generic_layer(name="geoJSON", args=[data, options])

    def shapes(self, name: str, data: Mapping[str, Any] | None, style: Mapping[str, Any]) -> None:
        """Draw (or replace, or with None remove) a GeoJSON layer of an editor's shapes."""
        old = self.drawn.pop(name, None)
        if old is not None:
            self.map.remove_layer(old)
        if data is not None and data.get("features"):
            options = {"style": dict(style), "interactive": False}
            self.drawn[name] = self.map.generic_layer(name="geoJSON", args=[dict(data), options])

    def fly_to(self, lat: float, lon: float, zoom: int = 21) -> None:
        self.map.run_map_method("setView", [lat, lon], zoom)

    async def _draw_legend(self) -> None:
        self.legend.clear()
        info = self.available.get(self.layer)
        if info is None:
            return
        with self.legend:
            ui.label(info.title).classes("text-sm font-bold")
            if info.kind == "classes":
                present = await run.io_bound(_classes_present, self.results)
                for code, (name, (r, g, b)) in CLASSES.items():
                    if present and code not in present:
                        continue
                    with ui.row().classes("items-center gap-1 no-wrap"):
                        ui.element("div").classes("av-swatch").style(f"background:rgb({r},{g},{b})")
                        ui.label(name).classes("text-sm")
            elif info.kind == "continuous":
                source = await run.io_bound(STORE.source, self.token, self.layer)
                low, high = (source.low, source.high) if source is not None else (0.0, 1.0)
                unit = f" {info.unit}" if info.unit else ""
                if info.low_text:  # what the colours mean, before their numbers
                    ui.label(info.low_text).classes("text-sm")
                ui.label(f"{low:.3g}{unit}").classes("text-sm av-data")
                ui.element("div").classes("av-ramp").style(f"background:{_gradient(info.ramp)}")
                ui.label(f"{high:.3g}{unit}").classes("text-sm av-data")
                if info.high_text:
                    ui.label(info.high_text).classes("text-sm")


def _classes_present(results: Path) -> set[int]:
    """The land-cover classes found in the map (all of them when it cannot be read)."""
    import rasterio

    try:
        with rasterio.open(results / "analysis" / "landcover.tif") as src:
            return {int(c) for c in np.unique(src.read(1)) if c}
    except (OSError, rasterio.errors.RasterioError):
        return set()
