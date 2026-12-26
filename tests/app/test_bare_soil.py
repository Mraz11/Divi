# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A farm's crop measured from a bare-soil surface flown before planting."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
from typer.testing import CliRunner

from avispria.app.cli import app
from avispria.app.fields_workflow import keep_drawn, run_fields
from avispria.app.reference_surface import (
    BARE_SOIL,
    BareSoilError,
    forget_reference,
    keep_reference,
    reference_file,
)
from avispria.app.surface_workflow import run_analysis
from forestscene import area_file, scene

runner = CliRunner()


def lowered(root: Path, folder: Path, by: float) -> Path:
    """An earlier flight's maps folder: this flight's surface, ``by`` metres lower."""
    with rasterio.open(root / "odm_dem" / "dsm.tif") as src:
        profile, dsm = src.profile, src.read(1)
    out = folder / "results" / "odm_dem" / "dsm.tif"
    out.parent.mkdir(parents=True)
    with rasterio.open(out, "w", **profile) as dst:
        dst.write(np.where(dsm == profile.get("nodata"), dsm, dsm - by), 1)
    return folder


def test_a_bare_soil_surface_is_kept_lined_up_and_used(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "farm")
    keep_drawn(root, area_file(tmp_path, (0, 60), (0, 200), "kml"))
    before = lowered(root, tmp_path / "before", 0.5)
    kept = keep_reference(root, before)  # a maps folder: its surface model is used
    assert kept == root / BARE_SOIL == reference_file(root)
    with rasterio.open(kept) as ref, rasterio.open(root / "analysis/landcover.tif") as cover:
        assert ref.shape == cover.shape and ref.transform == cover.transform

    found = run_fields(root)
    used = found["crop_height_from"]
    assert used["fields"] == {"bare soil": 1}
    reference = used["reference"]
    assert reference["ok"] and reference["shift_m"] == pytest.approx(0.5, abs=0.05)
    with (root / "analysis" / "fields.csv").open(encoding="utf-8") as f:
        (row,) = list(csv.DictReader(f))
    assert row["height_from"] == "bare soil"
    assert float(row["crop_height_m"] or 0) < 0.1  # nothing grew between the two flights

    forget_reference(root)
    assert reference_file(root) is None
    assert run_fields(root)["crop_height_from"] == {"fields": {"ground": 1}, "reference": None}


def test_a_reference_that_is_not_a_surface_is_refused(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    with pytest.raises(BareSoilError, match="run the analyses first"):
        keep_reference(root, tmp_path)
    run_analysis(root, "farm")
    with pytest.raises(BareSoilError, match="no surface model"):
        keep_reference(root, tmp_path / "nowhere")


def test_the_command_line_keeps_the_bare_soil_surface(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "farm")
    keep_drawn(root, area_file(tmp_path, (0, 60), (0, 200), "kml"))
    dsm = lowered(root, tmp_path / "before", 0.3) / "results" / "odm_dem" / "dsm.tif"
    found = runner.invoke(app, ["fields", str(root), "--bare-soil", str(dsm)])
    assert found.exit_code == 0, found.output
    assert "Bare-soil surface kept" in found.output and "lined up" in found.output
    summary = json.loads((root / "analysis" / "surface_summary.json").read_text("utf-8"))
    assert summary["fields"]["crop_height_from"]["fields"] == {"bare soil": 1}
    found = runner.invoke(app, ["fields", str(root), "--forget-bare-soil"])
    assert found.exit_code == 0 and reference_file(root) is None
