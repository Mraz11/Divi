# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which maps go into the report: every map the project has can be chosen, and the choice is
kept in the maps folder (``report_maps.json``) for the next report.

Each chosen map is drawn as a figure (legend, north arrow, scale bar: app/figure.py) with its
numbers under it, worked out from the file at full resolution (app/map_stats.py). Outlines
(buildings, roads, water, bare land, tree crowns) are drawn on the orthophoto.
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from matplotlib.backends.backend_agg import FigureCanvasAgg

from avispria.adapters import safe_write
from avispria.app.figure import OUTLINE_STYLES, draw, layers
from avispria.app.map_stats import outline_numbers, raster_numbers
from avispria.core.figure_spec import FigureError, FigureSpec

CHOICE_FILE = "report_maps.json"
OUTLINE = "outlines:"
REPORT_DPI = 130  # 170 mm wide: about 870 pixels, sharp on screen and on paper
DEFAULT = (
    "orthophoto",
    "chm",
    "landcover",
    f"{OUTLINE}water",
    f"{OUTLINE}bare_land",
    f"{OUTLINE}roads",
    f"{OUTLINE}buildings",
)
GROUPS = ("Pictures", "Heights and ground", "Cover", "Climate", "Colour indices", "Outlines")
_GROUP_OF = {
    "orthophoto": "Pictures",
    "chm": "Heights and ground",
    "dsm": "Heights and ground",
    "dtm": "Heights and ground",
    "ground_sigma": "Heights and ground",
    "landcover": "Cover",
    "confidence": "Cover",
    "heat_index": "Climate",
    "sun_hours": "Climate",
    "sky_view": "Climate",
}
ABOUT = {
    "orthophoto": "The photos stitched into one picture, seen from straight above.",
    "chm": "Height above the ground of everything that stands on it: tree crowns, roofs.",
    "dsm": "Height of the top surface the photos saw (crowns, roofs, open ground).",
    "dtm": "Height of the ground as the processing engine found it (Dīvi corrects it under "
    "closed canopy for the canopy height).",
    "ground_sigma": "How uncertain the ground under each place is (1 standard deviation): it "
    "grows with the distance to where the ground was seen.",
    "landcover": "What covers each place, by rules on height, colour and shadow.",
    "confidence": "How sure the land cover is at each place (0 to 100).",
    "heat_index": "Relative rank of heat exposure by day within this map, not a temperature.",
    "sun_hours": "Share of 09:00 to 16:00 in direct sun on the flight day.",
    "sky_view": "Share of the sky open above each place.",
}


@dataclass(frozen=True)
class MapChoice:
    key: str  # a layer key of app/figure.py, or "outlines:<name>"
    title: str
    group: str


@dataclass
class ReportMap:
    key: str
    title: str
    about: str
    png: bytes
    numbers: dict[str, Any] = field(default_factory=dict)
    unit: str = ""


def available(results: Path | None) -> list[MapChoice]:
    """Every map this project has, in the order of GROUPS."""
    if results is None or not results.is_dir():
        return []
    found = [
        MapChoice(key, info.title, _GROUP_OF.get(key, "Colour indices"))
        for key, info in layers(results).items()
        if key != "landcover_preview"
    ]
    if any(c.key == "orthophoto" for c in found):
        found += [
            MapChoice(f"{OUTLINE}{key}", f"{label} on the orthophoto", "Outlines")
            for key, (rel, _, _, label) in OUTLINE_STYLES.items()
            if (results / rel).is_file()
        ]
    return sorted(found, key=lambda c: GROUPS.index(c.group))


def chosen(maps_folder: Path) -> list[str]:
    """The keys chosen for this project's report (the defaults until a choice is made)."""
    try:
        found = json.loads((maps_folder / CHOICE_FILE).read_text("utf-8"))
        keys = found.get("maps") if isinstance(found, dict) else None
    except (OSError, ValueError):
        keys = None
    if not isinstance(keys, list):
        return list(DEFAULT)
    return [k for k in keys if isinstance(k, str)]


def choose(maps_folder: Path, keys: list[str]) -> None:
    """Keep the choice (in the order given) for the next report."""
    safe_write.write_text(maps_folder / CHOICE_FILE, json.dumps({"maps": keys}, indent=1))


def _png(spec: FigureSpec, results: Path) -> bytes:
    fig = draw(spec, results)
    out = io.BytesIO()
    FigureCanvasAgg(fig).print_png(out)
    return out.getvalue()


def report_maps(results: Path, keys: list[str]) -> tuple[list[ReportMap], list[str]]:
    """The chosen maps drawn with their numbers, and the names of those that could not be."""
    by_key = {c.key: c for c in available(results)}
    found = layers(results)
    made: list[ReportMap] = []
    failed: list[str] = []
    for key in keys:
        choice = by_key.get(key)
        if choice is None:
            continue  # not in this project (any more)
        outline = key.removeprefix(OUTLINE) if key.startswith(OUTLINE) else ""
        layer = "orthophoto" if outline else key
        spec = FigureSpec(
            layer=layer,
            width_mm=170.0,
            dpi=REPORT_DPI,
            legend=True,
            grid=False,
            outlines=(outline,) if outline else (),
        )
        try:
            png = _png(spec, results)
        except (FigureError, OSError, ValueError):
            failed.append(choice.title)
            continue
        if outline:
            numbers = outline_numbers(results, outline)
            about = f"Outlines found by the analysis ({OUTLINE_STYLES[outline][3].lower()})."
            unit = ""
        else:
            numbers = raster_numbers(results, key, found[key])
            about = ABOUT.get(
                key,
                "A colour index: relative within this flight, not comparable "
                "between flights without a reference.",
            )
            unit = found[key].unit
        made.append(ReportMap(key, choice.title, about, png, numbers, unit))
    return made, failed
