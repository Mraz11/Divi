# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A training set's sources checked for commercial use."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from avispria.app.cli import app
from avispria.app.training_sources import SourcesError, check_sources, read_sources
from avispria.core.data_licences import ALLOWED, REFUSED

runner = CliRunner()


def sources_csv(folder: Path, nc: bool = False) -> Path:
    path = folder / "sources.csv"
    rows = ["source,licence,items,credit", "restor/tcd,CC-BY-4.0,4000,"]
    if nc:
        rows.append("restor/tcd-nc,CC BY-NC 4.0,400,")
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


def export(folder: Path, licences: list[str]) -> Path:
    out = folder / "site_a" / "brodi_labels"
    out.mkdir(parents=True)
    images = [{"id": i, "divi": {"licence": lic}} for i, lic in enumerate(licences)]
    (out / "train.json").write_text(json.dumps({"images": images}), encoding="utf-8")
    return folder


def test_a_list_and_divi_exports_are_judged_together(tmp_path: Path) -> None:
    verdicts = check_sources([sources_csv(tmp_path), export(tmp_path / "ex", ["brodi"] * 3)])
    assert {v.source.name: v.verdict for v in verdicts} == {
        "restor/tcd": ALLOWED, "site_a (Dīvi tiles)": ALLOWED}  # fmt: skip
    mine = read_sources(export(tmp_path / "ex2", ["brodi", "private", "private"]))
    assert {(s.licence, s.items) for s in mine} == {("brodi", 1), ("private", 2)}


def test_credits_are_written_for_attribution_licences(tmp_path: Path) -> None:
    credits = tmp_path / "ATTRIBUTION.md"
    check_sources([sources_csv(tmp_path)], credits)
    assert "OAM-TCD" in credits.read_text("utf-8")


def test_a_folder_without_exports_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SourcesError, match="no Dīvi label exports"):
        read_sources(tmp_path)


def test_the_command_refuses_a_non_commercial_source(tmp_path: Path) -> None:
    found = runner.invoke(app, ["labels", "sources", str(sources_csv(tmp_path, nc=True))])
    assert found.exit_code == 1 and "restor/tcd-nc" in found.output and REFUSED in found.output
    found = runner.invoke(app, ["labels", "sources", str(sources_csv(tmp_path))])
    assert found.exit_code == 0 and "may teach BrODi" in found.output
