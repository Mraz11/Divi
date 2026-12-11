# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Map, Analyse and Report engines run on their own, on maps that are already made.

Each function takes what the screen holds as plain text and numbers, checks it, runs the engine
through ``engines.runner`` and records in the open project that it finished. Every rule is tested
without a browser.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from rasterio.errors import RasterioIOError

from avispria.adapters.area_file import AreaFileError
from avispria.app.canopy_workflow import CanopyError
from avispria.app.clip_workflow import ClipError, ClipOutcome, clip_results, restore_uncut
from avispria.app.engines import runner
from avispria.app.export_rasters import ExportError
from avispria.app.export_workflow import ExportOptions, ExportOutcome
from avispria.app.inventory_files import InventoryError
from avispria.app.inventory_workflow import TreeInputs
from avispria.app.labels_export import LABELS_DIR, LabelsError, LabelsOutcome, export_labels
from avispria.app.labels_score import ScoreError, ScoreOutcome, score_rules
from avispria.app.paths import provenance_file
from avispria.app.report_workflow import ReportError
from avispria.app.ui import projects
from avispria.app.ui.process_job import ProcessFormError, _check_trees, _clip_file
from avispria.core.analyses import checked as checked_off
from avispria.core.profiles import PROFILES

DSM = "odm_dem/dsm.tif"


class AfterError(ValueError):
    """The engine could not run; the message says what to change."""


def maps_folder(text: str) -> Path:
    """The maps folder (the one with ``results`` in it) from what was typed; raises AfterError."""
    if not text.strip():
        raise AfterError("Choose the folder where your maps were saved.")
    folder = Path(text.strip()).expanduser()
    if folder.name == "results" and not (folder / "results").is_dir():
        folder = folder.parent  # the results folder itself was chosen: one level up
    if not (folder / "results").is_dir():
        raise AfterError(
            f"There are no maps in {folder}. Choose the folder that 'Make maps' saved to "
            "(it has a 'results' folder inside)."
        )
    return folder


def read_provenance(folder: Path) -> Mapping[str, Any]:
    try:
        found = json.loads(provenance_file(folder).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, Mapping) else {}


def run_cut(folder_text: str, file_text: str, buffer_m: float) -> ClipOutcome:
    """Cut the maps in a folder to an area; the uncut maps are kept."""
    folder = maps_folder(folder_text)
    try:
        mask = _clip_file(file_text)
    except ProcessFormError as exc:
        raise AfterError(str(exc)) from None
    if mask is None:
        raise AfterError("Choose the file with the area to cut the maps by.")
    try:
        outcome: ClipOutcome = clip_results(folder / "results", mask, max(0.0, buffer_m))
    except ClipError as exc:
        raise AfterError(f"The maps were not cut: {exc}") from None
    return outcome


def undo_cut(folder_text: str) -> list[Path]:
    """Put the uncut maps back."""
    folder = maps_folder(folder_text)
    restored = restore_uncut(folder / "results")
    if not restored:
        raise AfterError("These maps are not cut: there is nothing to undo.")
    return restored


def run_measure(folder_text: str, profile: str, trees: TreeInputs) -> dict[str, Any]:
    """Measure the maps in a folder again; returns the canopy numbers for the screen."""
    folder = maps_folder(folder_text)
    if profile not in PROFILES:
        raise AfterError("Choose what you mapped from the list.")
    if not (folder / "results" / DSM).is_file():
        raise AfterError(
            "These maps have no surface model, so nothing can be measured. Make the maps again "
            "with the Standard or Detailed quality."
        )
    try:
        checked = _check_trees(trees)
        outcome = runner("analyse")(folder / "results", profile, trees=checked)
    except ProcessFormError as exc:
        raise AfterError(str(exc)) from None
    except (CanopyError, InventoryError, RasterioIOError) as exc:
        raise AfterError(f"The maps could not be measured: {exc}") from None
    projects.stamp("analyse", profile)
    return {"canopy": asdict(outcome.canopy.stats)}


def apply_edits(folder_text: str) -> dict[str, Any]:
    """Run the analyses again with the corrections, keeping every setting of the last run."""
    folder = maps_folder(folder_text)
    results = folder / "results"
    surface = _read_json(results / "analysis" / "surface_summary.json")
    inventory = _read_json(results / "analysis" / "inventory_summary.json")
    used = ((inventory.get("assumptions") or {}).get("inputs")) or {}
    inputs = TreeInputs.from_record(used)
    off = tuple(str(k) for k in surface.get("switched_off") or inputs.off)
    profile = str(surface.get("profile") or "forest")
    (results / "edits" / "landcover_preview.tif").unlink(missing_ok=True)  # it is the real one now
    return run_measure(
        folder_text,
        profile if profile in PROFILES else "forest",
        replace(inputs, off=checked_off(off)),
    )


def _read_json(path: Path) -> Mapping[str, Any]:
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, Mapping) else {}


def save_record(progress: Callable[[str], None] | None = None) -> Path:
    """Write the report of the project in hand into its maps folder."""
    found = projects.current()
    name = found.name if found is not None else ""
    stamps = dict(found.engines) if found is not None else {}
    try:
        path: Path = runner("report")(projects.links(), name, stamps, progress)
    except ReportError as exc:
        raise AfterError(str(exc)) from None
    projects.stamp("report")
    return path


def run_export_job(folder_text: str, options: ExportOptions) -> ExportOutcome:
    """Export the maps in a folder for QGIS; records that the Export engine finished."""
    folder = maps_folder(folder_text)
    try:
        outcome: ExportOutcome = runner("export")(folder, options)
    except ExportError as exc:
        raise AfterError(f"Nothing was exported: {exc}") from None
    projects.stamp("export", f"{len(outcome.files)} files")
    return outcome


def run_labels_job(folder_text: str, licence: str, reference_text: str) -> LabelsOutcome:
    """Training data for BrODi from the maps in a folder (app/labels_export.py)."""
    folder = maps_folder(folder_text)
    reference = Path(reference_text.strip()).expanduser() if reference_text.strip() else None
    if reference is not None and not reference.is_file():
        raise AfterError(f"The file of checked areas is not there: {reference}")
    try:
        return export_labels(
            folder / "results", folder / LABELS_DIR, site=folder.name, licence=licence,
            reference=reference,
        )  # fmt: skip
    except (LabelsError, AreaFileError) as exc:
        raise AfterError(f"No training data was written: {exc}") from None


def _file(text: str, what: str) -> Path | None:
    path = Path(text.strip()).expanduser() if text.strip() else None
    if path is not None and not path.is_file():
        raise AfterError(f"The file of {what} is not there: {path}")
    return path


def run_score_job(folder_text: str, reference_text: str, crowns_text: str) -> ScoreOutcome:
    """Dīvi's automatic analysis scored in the areas checked by hand (app/labels_score.py)."""
    folder = maps_folder(folder_text)
    reference = _file(reference_text, "checked areas")
    if reference is None:
        raise AfterError("Choose the file of the areas you checked in full by hand first.")
    crowns = _file(crowns_text, "crowns drawn by hand")
    try:
        return score_rules(folder / "results", folder / LABELS_DIR, reference=reference,
                           crowns=crowns)  # fmt: skip
    except (ScoreError, AreaFileError) as exc:
        raise AfterError(f"Nothing was scored: {exc}") from None
