# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Report engine: the words, the pictures and the one file, from what the engines left."""

import json
from pathlib import Path

import pytest

from avispria.app.engines import Links
from avispria.app.inventory_workflow import TreeInputs
from avispria.app.report_data import gather
from avispria.app.report_html import render
from avispria.app.report_maps import CHOICE_FILE, DEFAULT, available, choose, chosen
from avispria.app.report_workflow import write_record
from avispria.app.surface_workflow import run_analysis
from avispria.core.report_text import (
    LIMITS,
    findings,
    key_numbers,
    methods,
    num,
    ranged,
    references,
)
from forestscene import field_csv, scene

PROVENANCE = {
    "preset": "standard",
    "engine": {"engine": "odm", "engine_version": "3.5.4"},
    "reconstruction": {
        "photos_total": 212,
        "photos_placed": 210,
        "reprojection_px": 0.81,
        "gsd_cm_measured": 2.1,
    },
    "capture_qa": {
        "stats": {"photos_total": 212, "gsd_cm_median": 2.05, "altitude_m_median": 74.0},
        "issues": [{"code": "QA005", "message": "a 9 s gap between photos"}],
    },
    "task": {"processing_s": 5400},
    "options_sent": {"dsm": True, "dtm": True},
    "inputs": [{"file": "DJI_0001.JPG"}],
    "outputs": [{"file": "results/odm_dem/dsm.tif"}],
}


def test_numbers_and_ranges_read_well() -> None:
    assert num(1234.567) == "1,234.6" and num(3, 0) == "3" and num(None) == "—"
    assert num(True) == "—"  # a flag is not a number
    spread = {"median": 7606.0, "low": 4117.6, "high": 14976.3}
    assert ranged(spread, "t", 2, 0.001) == "7.61 t (95% range 4.12\u201314.98 t)"
    assert ranged({"median": 5.0}, "m") == "5.0 m" and ranged(None) == "—"
    assert ranged({"median": "x"}) == "—"


def test_only_what_was_done_is_described() -> None:
    assert methods(None, None, None, None) == [] and key_numbers(None, None, None) == []
    assert references(None, None) == [] and findings(None, None, None) == []
    parts = dict(methods(PROVENANCE, None, None, None))
    text = parts["Photos and reconstruction"][0]
    assert text.startswith("212 photos (median ground detail 2.05 cm, median height 74.0 m)")
    assert "odm 3.5.4, preset 'standard'" in text and "210 photos were placed" in text
    assert references(PROVENANCE, None)[0].startswith("OpenDroneMap")
    bare = dict(methods({"preset": "fast"}, None, None, None))["Photos and reconstruction"][0]
    assert bare == "The photos were processed with the map engine, preset 'fast'."
    assert dict(
        methods(None, None, {"method": "land cover by rules", "crown_detector": "x"}, None)
    )["Land cover"] == ["Land cover by rules. Crown detector: x."]
    assert len(LIMITS) == 4


@pytest.fixture
def measured(tmp_path: Path) -> Path:
    results, _ = scene(tmp_path)
    run_analysis(results, "forest", trees=TreeInputs(field_heights=field_csv(tmp_path)))
    (results.parent / "divi_provenance.json").write_text(json.dumps(PROVENANCE), "utf-8")
    return results.parent


def test_a_measured_project_gets_its_numbers_methods_and_references(measured: Path) -> None:
    data = gather(Links(maps_folder=str(measured)), "Sal")
    assert data.missing == [] and data.maps[0].key == "orthophoto"
    assert data.states[-1].detail == "This report"
    keys = [m.key for m in data.maps]
    assert keys[:3] == ["orthophoto", "chm", "landcover"]  # the default choice, as there is
    assert all(m.numbers for m in data.maps)
    mimes = {m.key: m.mime for m in data.maps}
    assert mimes["landcover"] == "image/png" and mimes["orthophoto"] == "image/jpeg"
    assert all(
        m.image[:2] == (b"\x89P" if m.mime == "image/png" else b"\xff\xd8") for m in data.maps
    )
    rows = {
        what: value for what, value, _ in key_numbers(data.canopy, data.surface, data.inventory)
    }
    assert (
        rows["Area measured"].endswith(" ha")
        and "95% range" in rows["Above-ground biomass (indicative)"]
    )
    assert rows["Quality grade of the height model"] in {"good", "fair", "poor"}
    assert "tree canopy" in rows["Land cover"]
    parts = dict(methods(data.provenance, data.canopy, data.surface, data.inventory))
    assert set(parts) == {
        "Photos and reconstruction",
        "Canopy height model",
        "Land cover",
        "Trees, biomass and carbon",
    }
    assert not parts["Canopy height model"][0].count("Ground: ground:")
    assert "Calibrated on" in parts["Trees, biomass and carbon"][0]
    assert (
        "of the canopy stands within 10 m of seen ground" in parts["Trees, biomass and carbon"][0]
    )
    assert "97.5th percentiles" in parts["Trees, biomass and carbon"][1]
    assert any("Jucker" in r for r in references(data.provenance, data.inventory))
    assert findings(data.canopy, data.surface, data.inventory)  # the doming note at least
    html = render(data)
    for expected in (
        "Canopy cover",
        "Biomass per hectare",
        "QA005: a 9 s gap",
        "212 photos",
        "Processing time: 5,400 s",
        "dsm, dtm",
        "Chave",
        "95th percentile",  # under the canopy height map
        "Area by height",
        "tree canopy",  # a land cover class with its area
        "@media (max-width:640px)",  # fits a phone
        'data-label="Value"',
    ):
        assert expected in html, expected


def test_unreadable_files_are_named_not_fatal(measured: Path) -> None:
    results = measured / "results"
    (results / "canopy" / "canopy_summary.json").write_text("{broken", "utf-8")
    (results / "analysis" / "surface_summary.json").write_text("[1, 2]", "utf-8")
    (results / "analysis" / "landcover.tif").write_bytes(b"not a map")
    data = gather(Links(maps_folder=str(measured)))
    assert data.missing == ["canopy_summary.json", "surface_summary.json", "Land cover"]
    html = write_record(Links(maps_folder=str(measured))).read_text("utf-8")
    assert "canopy_summary.json could not be read" in html and "Unnamed project" in html


def test_the_maps_chosen_go_in_with_their_numbers(measured: Path) -> None:
    results = measured / "results"
    keys = [c.key for c in available(results)]
    assert {"dsm", "ground_sigma", "outlines:crowns"} <= set(keys)
    assert keys.index("orthophoto") < keys.index("chm") < keys.index("outlines:crowns")
    choose(measured, ["dsm", "outlines:crowns", "landcover_preview", "no such map"])
    assert chosen(measured) == ["dsm", "outlines:crowns", "landcover_preview", "no such map"]
    heard: list[str] = []
    data = gather(Links(maps_folder=str(measured)), progress=heard.append)
    assert [m.key for m in data.maps] == ["dsm", "outlines:crowns"]  # the others are not maps
    assert heard == [
        "map 1 of 2: Surface height (DSM)",
        "map 2 of 2: Tree crowns on the orthophoto",
    ]
    html = render(data)
    assert "Surface height (DSM)" in html and "Tree crowns on the orthophoto" in html
    assert "How many" in html and "Every cell counted; percentiles exact." in html
    choose(measured, [])
    assert gather(Links(maps_folder=str(measured))).maps == []
    (measured / CHOICE_FILE).write_text("{broken", "utf-8")
    assert chosen(measured) == list(DEFAULT)
    assert available(None) == [] and available(measured / "nothing") == []


def test_a_project_without_maps_has_no_files_to_read() -> None:
    data = gather(Links(plan_files=("a.kmz",)))
    assert data.provenance is None and data.maps == [] and "Unnamed project" in render(data)


def test_the_methods_say_how_much_canopy_rests_on_seen_ground() -> None:
    trust = {"seen_pct": 70.0, "spanned_pct": 20.0, "guessed_pct": 10.0}
    inventory = {"ground_choice": {"kind": "engine"}, "height_trust": trust}
    text = dict(methods(None, None, None, inventory))["Trees, biomass and carbon"][0]
    assert "70 % of the canopy stands within 10 m of seen ground" in text
    assert "10 % farther" in text
    lidar = {"ground_choice": {"kind": "lidar"}, "height_trust": trust}
    text = dict(methods(None, None, None, lidar))["Trees, biomass and carbon"][0]
    assert "do not rest on the ground seen" in text


def test_a_comparison_with_an_earlier_flight_goes_in_the_report(measured: Path) -> None:
    from report_change_data import COMPARED

    data = gather(Links(maps_folder=str(measured)), "Sal")
    data.surface = {**(data.surface or {}), "change": COMPARED}
    html = render(data)
    assert "Change since the earlier flight" in html and "Water to land" in html
    assert "not a diagnosis" in html and "1.96" in html  # the table and the method
    assert 'the flight in "maps"' in html and "D:/flights" not in html  # no local paths
    assert "Change since the earlier flight" not in render(
        gather(Links(maps_folder=str(measured)), "Sal")
    )


def test_the_change_maps_are_in_the_report_when_made() -> None:
    from avispria.app.report_maps import DEFAULT

    assert {"height_change", "greenness_change"} <= set(DEFAULT)


def test_the_check_against_checkpoints_goes_in_the_report(measured: Path) -> None:
    data = gather(Links(maps_folder=str(measured)), "Sal")
    vertical = {"n": 3, "rmse_m": 0.1, "accuracy95_m": 0.196, "mean_m": 0.0, "sd_m": 0.1}
    notes = ["3 checkpoints: fewer than 20, so these figures are rough."]
    checked = {"vertical": vertical, "horizontal": None, "notes": notes}
    data.surface = {**(data.surface or {}), "accuracy": checked}
    html = render(data)
    assert "Accuracy against points measured on the ground" in html and "RMSEz" in html
    assert "fewer than 20" in html
