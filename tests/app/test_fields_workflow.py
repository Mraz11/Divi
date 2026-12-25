# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A farm's fields, drawn by hand and given once: what each holds, every time it is analysed."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from typer.testing import CliRunner

from avispria.app.cli import app
from avispria.app.edits import EditFile
from avispria.app.fields_workflow import FIELDS, drawn
from avispria.app.surface_workflow import run_analysis
from avispria.app.ui.pages.analysis_section import field_tiles
from forestscene import area_file, scene

runner = CliRunner()


def summary_of(root: Path) -> dict:  # type: ignore[type-arg]
    return json.loads((root / "analysis" / "surface_summary.json").read_text("utf-8"))


def test_fields_drawn_by_hand_are_kept_and_described(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "farm")
    assert "no fields drawn yet" in summary_of(root)["fields"]["note"]
    assert not (root / "analysis" / "fields.csv").exists()
    farm = summary_of(root)["fields"]["farm"]  # the whole farm, fields drawn or not
    assert farm["area_m2"] > 0 and {"green_pct", "bare_pct", "crop_top_m", "state"} <= set(farm)

    strip = area_file(tmp_path, (0, 60), (0, 200), "kml")  # a strip of 30 m x 100 m
    found = runner.invoke(app, ["fields", str(root), "--drawn", str(strip)])
    assert found.exit_code == 0, found.output
    assert "1 field drawn by hand kept" in found.output and "1 fields, 0.3 ha" in found.output
    assert len(drawn(root)) == 1  # kept as a correction: drawn on the map like one
    assert EditFile(root, FIELDS).steps[0]["kind"] == "draw"
    run_analysis(root, "farm")  # used every time from then on
    fields = summary_of(root)["fields"]
    assert fields["fields"] == 1 and fields["fields_ha"] == 0.3
    with (root / "analysis" / "fields.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1 and float(rows[0]["area_m2"]) == 3000.0 and rows[0]["state"]
    assert "crop_top_m" in rows[0]
    (feature,) = json.loads((root / "analysis" / "fields.geojson").read_text("utf-8"))["features"]
    assert feature["properties"]["id"] == 1 and feature["geometry"]["type"] == "Polygon"

    found = runner.invoke(app, ["fields", str(root), "--forget"])
    assert found.exit_code == 0 and drawn(root) == []
    assert "no fields drawn yet" in found.output


def test_fields_drawn_on_the_map_and_one_removed(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "farm")
    ring = [[90.0, 23.0], [90.0001, 23.0], [90.0001, 23.0001]]
    EditFile(root, FIELDS).change([{"kind": "draw", "ring": ring}])
    assert drawn(root) == [ring]


def test_other_profiles_have_no_fields(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "forest")
    assert "fields" not in summary_of(root)


def test_the_fields_on_the_land_cover_page() -> None:
    assert field_tiles({}) == []
    assert (
        field_tiles({"fields": 0, "note": "no fields drawn yet"})[0].hint == "no fields drawn yet"
    )
    states = {"bare or ploughed": 40, "green crop": 31}
    found = field_tiles({"fields": 71, "fields_ha": 4.3, "states": states})
    assert found[0].value == "71" and "4.3 ha" in found[0].hint
    assert found[1].value == "bare or ploughed" and "green crop 31" in found[1].hint
