# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a maps folder holds after the analysis: one card per analysis and the list of what to
check first, read from the summaries the analysis wrote (never by running anything).

An analysis is out of date when a map it was made from changed after it (the maps were cut, or
made again): its numbers are then about the old maps.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from avispria.app.paths import provenance_file
from avispria.core.analysis_catalogue import CATALOGUE, Analysis, concerns, headline, status
from avispria.core.safety import Issue

SURFACE = "analysis/surface_summary.json"
CANOPY = "canopy/canopy_summary.json"
INVENTORY = "analysis/inventory_summary.json"
INPUTS = ("odm_dem/dsm.tif", "odm_dem/dtm.tif", "odm_orthophoto/odm_orthophoto.tif")
LEVELS = {"error": 0, "warning": 1}


@dataclass(frozen=True)
class Card:
    analysis: Analysis
    state: str  # a key of core.analysis_catalogue.STATES
    number: str
    label: str
    issues: tuple[Issue, ...] = ()


@dataclass(frozen=True)
class Overview:
    folder: Path
    profile: str
    area_ha: float | None
    gsd_cm: float | None  # the measured ground resolution of the maps
    flown: str  # date and time of the photos, or ""
    sun_deg: float | None
    cards: tuple[Card, ...]
    check_first: tuple[tuple[Issue, str], ...] = ()  # the issue and the analysis it concerns
    made: bool = False  # the analysis has run at least once
    switched_off: frozenset[str] = field(default_factory=frozenset)


def _json(path: Path) -> Mapping[str, Any]:
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, Mapping) else {}


def _issues(found: Any) -> list[Issue]:
    out = []
    for item in found if isinstance(found, list) else []:
        if isinstance(item, Mapping) and item.get("code"):
            level: Literal["error", "warning"] = (
                "error" if item.get("level") == "error" else "warning"
            )
            out.append(Issue(level, str(item["code"]), str(item.get("message", ""))))
    return out


def _out_of_date(results: Path, made_at: float | None) -> bool:
    if made_at is None:
        return False
    for rel in INPUTS:
        path = results / rel
        try:
            if path.stat().st_mtime > made_at + 1.0:
                return True
        except OSError:
            continue
    return False


def overview(folder: Path) -> Overview:
    """The state of every analysis for the maps in ``folder`` (the one with ``results``)."""
    results = folder / "results"
    surface = _json(results / SURFACE)
    canopy = _json(results / CANOPY)
    inventory = _json(results / INVENTORY)
    provenance = _json(provenance_file(folder))
    try:
        made_at: float | None = (results / SURFACE).stat().st_mtime
    except OSError:
        made_at = None
    stale = _out_of_date(results, made_at)
    off = frozenset(str(k) for k in surface.get("switched_off") or [])
    issues = _issues(surface.get("issues")) + _issues(canopy.get("issues"))
    issues += _issues((provenance.get("capture_qa") or {}).get("issues"))
    doming = (inventory.get("quality") or {}).get("doming") or {}
    if doming.get("domed"):
        issues.append(Issue("warning", "DOMING", str(doming.get("note", "the map is domed"))))
    codes = frozenset(i.code for i in issues)
    cards = []
    for analysis in CATALOGUE:
        number, label = headline(analysis.key, surface, canopy, inventory)
        made = bool(number) or (analysis.switch is None and bool(surface))
        mine = tuple(i for i in issues if concerns(analysis, i.code))
        cards.append(Card(analysis, status(analysis, made, off, stale, codes), number, label, mine))
    first: list[tuple[Issue, str]] = []
    for issue in sorted(issues, key=lambda i: LEVELS.get(i.level, 1)):
        owner = next((c.analysis.key for c in cards if issue in c.issues), "")
        if owner and all(issue.code != seen.code for seen, _ in first):
            first.append((issue, owner))
    metrics = surface.get("metrics") or {}
    area = metrics.get("area_m2")
    sun = provenance.get("sun") or {}
    flown = str(sun.get("local_date") or "")
    return Overview(
        folder=folder,
        profile=str(surface.get("profile") or provenance.get("analysis_profile") or ""),
        area_ha=float(area) / 10_000 if isinstance(area, int | float) else None,
        gsd_cm=_number((provenance.get("reconstruction") or {}).get("gsd_cm_measured")),
        flown=flown,
        sun_deg=_number(sun.get("elevation_deg")),
        cards=tuple(cards),
        check_first=tuple(first),
        made=bool(surface),
        switched_off=off,
    )


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) else None
