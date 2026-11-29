# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the report is made of: the records the engines left in the maps folder, and the maps
chosen for it (app/report_maps.py), each drawn with its numbers.

Every file is optional: a project that was only planned still gets a report, with what there is.
A file that cannot be read is named in ``missing`` instead of stopping the report.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from avispria.app.engines import EngineState, Links, inspect
from avispria.app.paths import provenance_file
from avispria.app.report_maps import DEFAULT, ReportMap, chosen, report_maps

CANOPY = "canopy/canopy_summary.json"
SURFACE = "analysis/surface_summary.json"
INVENTORY = "analysis/inventory_summary.json"


@dataclass
class ReportData:
    name: str
    states: tuple[EngineState, ...]
    stamps: dict[str, dict[str, str]]
    links: Links
    provenance: dict[str, Any] | None = None
    canopy: dict[str, Any] | None = None
    surface: dict[str, Any] | None = None
    inventory: dict[str, Any] | None = None
    maps: list[ReportMap] = field(default_factory=list)  # the maps chosen, drawn, with numbers
    missing: list[str] = field(default_factory=list)  # files there but unreadable


def read_json(path: Path, missing: list[str]) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        missing.append(path.name)
        return None
    if not isinstance(found, Mapping):
        missing.append(path.name)
        return None
    return dict(found)


def gather(
    links: Links,
    name: str = "",
    stamps: dict[str, dict[str, str]] | None = None,
    progress: Callable[[str], None] | None = None,
) -> ReportData:
    states = tuple(
        replace(s, status="done", detail="This report") if s.spec.key == "report" else s
        for s in inspect(links)
    )
    data = ReportData(name, states, dict(stamps or {}), links)
    results = links.results
    if results is None:
        return data
    data.provenance = read_json(provenance_file(Path(links.maps_folder)), data.missing)
    data.canopy = read_json(results / CANOPY, data.missing)
    data.surface = read_json(results / SURFACE, data.missing)
    data.inventory = read_json(results / INVENTORY, data.missing)
    keys = chosen(Path(links.maps_folder)) if links.maps_folder else list(DEFAULT)
    data.maps, failed = report_maps(results, keys, progress)
    data.missing += failed
    return data
