# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the Analyse screen shows for a maps folder, read from the analysis summaries."""

from __future__ import annotations

import json
import os
from pathlib import Path

from avispria.app.analysis_status import overview
from avispria.app.inventory_workflow import TreeInputs
from avispria.app.surface_workflow import run_analysis
from forestscene import scene


def _states(folder: Path) -> dict[str, str]:
    return {c.analysis.key: c.state for c in overview(folder).cards}


def test_maps_not_analysed_yet(tmp_path: Path) -> None:
    results, _ = scene(tmp_path)
    found = overview(results.parent)
    assert not found.made and found.area_ha is None and found.check_first == ()
    assert set(_states(results.parent).values()) == {"not made"}


def test_after_the_analysis_every_card_has_its_state_and_number(tmp_path: Path) -> None:
    results, _ = scene(tmp_path)
    run_analysis(results, "forest", trees=TreeInputs(off=("heat",)))
    folder = results.parent
    found = overview(folder)
    assert found.made and found.profile == "forest" and abs(found.area_ha - 1.0) < 0.2
    states = _states(folder)
    assert states["ground"] == "ready" and states["trees"] == "ready"
    assert states["heat"] == "off"  # switched off
    trees = next(c for c in found.cards if c.analysis.key == "trees")
    assert trees.number == "9"  # the nine trees of the scene
    # the maps change after the analysis (cut, or made again): every result is out of date
    dsm = results / "odm_dem" / "dsm.tif"
    later = (results / "analysis" / "surface_summary.json").stat().st_mtime_ns + 5 * 10**9
    os.utime(dsm, ns=(later, later))
    assert _states(folder)["ground"] == "out of date"


def test_issues_go_to_the_analysis_they_concern_and_to_the_top(tmp_path: Path) -> None:
    results, _ = scene(tmp_path)
    run_analysis(results, "forest", trees=TreeInputs())
    summary = results / "analysis" / "surface_summary.json"
    record = json.loads(summary.read_text(encoding="utf-8"))
    record["issues"] = [{"level": "warning", "code": "LC001", "message": "uncertain"}]
    summary.write_text(json.dumps(record), encoding="utf-8")
    (results.parent / "divi_provenance.json").write_text(
        json.dumps(
            {
                "sun": {"elevation_deg": 18.0, "local_date": "2026-11-15"},
                "capture_qa": {"issues": [{"level": "warning", "code": "QA021", "message": "low"}]},
            }
        ),
        encoding="utf-8",
    )
    found = overview(results.parent)
    assert [(i.code, key) for i, key in found.check_first] == [
        ("LC001", "landcover"),
        ("QA021", "indices"),
    ]
    assert _states(results.parent)["landcover"] == "check"
    assert _states(results.parent)["symptoms"] == "check"
    assert found.sun_deg == 18.0 and found.flown == "2026-11-15"


def test_a_farm_shows_its_fields_and_not_the_town_measures(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "farm")
    keys = {c.analysis.key: c for c in overview(root.parent).cards}
    assert {"roads", "street_shade", "rule_3_30_300"}.isdisjoint(keys)  # not even "off"
    card = keys["fields"]
    assert card.state == "ready" and card.number.endswith("% crops")
    assert "draw your fields" in card.label
    assert keys["fields"].analysis.group == "Farm"
    forest = tmp_path / "forest"
    forest.mkdir()
    other, _ = scene(forest)
    run_analysis(other, "forest")
    assert "fields" not in {c.analysis.key for c in overview(other.parent).cards}
