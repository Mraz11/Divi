# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The map layers Dīvi draws (app/figure.py, the map tiles, the exports): where each file is,
its colours, unit, and what its two ends mean in words."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from avispria.core.indices import GUIDE, MAIN


@dataclass(frozen=True)
class LayerInfo:
    title: str
    source: str  # relative to the results folder
    kind: str  # rgb, continuous or classes
    ramp: str = "grey"
    unit: str = ""
    stretch: tuple[float, float] = (2.0, 98.0)
    low_text: str = ""  # what the low end of the colours means, in words
    high_text: str = ""
    centred: bool = False  # the colours centred on zero (a change: up and down alike)

    def limits(self, low: float, high: float) -> tuple[float, float]:
        """The colour range from the stretched values: centred on zero when asked."""
        if self.centred:
            reach = max(abs(low), abs(high), 1e-6)
            return -reach, reach
        return low, max(high, low + 1e-6)


LAYERS: dict[str, LayerInfo] = {
    "orthophoto": LayerInfo("Orthophoto", "odm_orthophoto/odm_orthophoto.tif", "rgb"),
    "chm": LayerInfo("Canopy height", "canopy/chm.tif", "continuous", "greens", "m", (0.0, 99.0)),
    "dsm": LayerInfo("Surface height (DSM)", "odm_dem/dsm.tif", "continuous", "terrain", "m"),
    "dtm": LayerInfo("Ground height (DTM)", "odm_dem/dtm.tif", "continuous", "terrain", "m"),
    "ground_sigma": LayerInfo(
        "Ground uncertainty (1 sd)", "analysis/ground_sigma.tif", "continuous", "magma", "m"
    ),
    "height_change": LayerInfo(
        "Height change since the earlier flight",
        "analysis/change/height_change.tif",
        "continuous",
        "diverging",
        "m",
        (2.0, 98.0),
        "lower now (felled, eroded, harvested)",
        "higher now (grown, built, deposited)",
        centred=True,
    ),
    "change_lod": LayerInfo(
        "Smallest height change that counts, by place",
        "analysis/change/lod.tif",
        "continuous",
        "magma",
        "m",
        (2.0, 98.0),
        "smooth ground: small changes count",
        "rough ground (crowns, steep banks): only large changes count",
    ),
    "greenness_change": LayerInfo(
        "Greenness change of the plants since the earlier flight",
        "analysis/change/greenness_change.tif",
        "continuous",
        "diverging",
        "points",
        (2.0, 98.0),
        "paler now (harvest, drought, disease alike)",
        "greener now (growth, weeds, wetter soil alike)",
        centred=True,
    ),
    "ground_distance": LayerInfo(
        "Where heights can be trusted (distance to seen ground)",
        "analysis/ground_distance.tif",
        "continuous",
        "magma",
        "m",
        (0.0, 99.0),
        "ground seen here: heights reliable",
        "far from seen ground (over 50 m): heights guessed",
    ),
    "landcover": LayerInfo("Land cover", "analysis/landcover.tif", "classes"),
    "heat_index": LayerInfo(
        "Sun and brightness rank (not temperature)",
        "analysis/heat/heat_index.tif",
        "continuous",
        "magma",
        "",
        (0.0, 100.0),
    ),
    "sun_hours": LayerInfo(
        "Share of 09-16 h in sun",
        "analysis/heat/sun_hours.tif",
        "continuous",
        "viridis",
        "",
        (0.0, 100.0),
    ),
    "sky_view": LayerInfo(
        "Sky view factor", "analysis/heat/sky_view.tif", "continuous", "grey", "", (0.0, 100.0)
    ),
    "confidence": LayerInfo(
        "Land cover confidence", "analysis/confidence.tif", "continuous", "grey", "%"
    ),
    "landcover_preview": LayerInfo(
        "Land cover, preview (not applied yet)", "edits/landcover_preview.tif", "classes"
    ),
}


def layers(results: Path) -> dict[str, LayerInfo]:
    """The layers this project has, including one per colour index band."""
    found = {k: v for k, v in LAYERS.items() if (results / v.source).is_file()}
    indices = results / "analysis" / "indices"
    present = {p.stem for p in indices.glob("*.tif")} if indices.is_dir() else set()
    rest = sorted(present - set(GUIDE) - {"vegetation_mask"})
    order = [*MAIN, *[k for k in GUIDE if k not in MAIN], *rest]  # the useful ones first
    for name in (n for n in order if n in present):
        found[f"index:{name}"] = index_layer(name)
    return found


def index_layer(name: str) -> LayerInfo:
    """A colour index band as a person reads it: its plain name, unit and what the colours
    mean (core/indices.py GUIDE)."""
    source = f"analysis/indices/{name}.tif"
    guide = GUIDE.get(name)
    if name == "green_cover":
        return LayerInfo("Green cover (% of the ground within 5 m)", source, "continuous",
                         "greens", "%", (0.0, 100.0), "no plants", "all plants")  # fmt: skip
    if name == "greenness":
        return LayerInfo("Greenness of the plants (rank in this flight)", source,
                         "continuous", "diverging", "", (0.0, 100.0),
                         "palest plants", "greenest plants")  # fmt: skip
    title = guide.title if guide is not None else name
    note = " (experimental)" if guide is not None and guide.experimental else ""
    return LayerInfo(f"{title.replace(' (experimental)', '')}{note}, relative to this flight",
                     source, "continuous", "diverging", "", (2.0, 98.0),
                     "less green than most", "greener than most")  # fmt: skip
