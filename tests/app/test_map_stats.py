# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The numbers under each map, from the files at full resolution, kept until a file changes."""

import json
import os
from pathlib import Path

import numpy as np
import pytest
import rasterio

from avispria.app import map_stats
from avispria.app.figure import layers
from avispria.app.inventory_workflow import TreeInputs
from avispria.app.surface_workflow import run_analysis
from forestscene import scene


@pytest.fixture
def results(tmp_path: Path) -> Path:
    found, _ = scene(tmp_path)
    run_analysis(found, "forest", trees=TreeInputs(off=("heat",)))
    return found


def test_every_kind_of_map_has_its_numbers(results: Path) -> None:
    found = layers(results)
    chm = map_stats.raster_numbers(results, "chm", found["chm"])
    with rasterio.open(results / "canopy" / "chm.tif") as src:
        values = src.read(1)
    assert chm["kind"] == "continuous" and chm["unit"] == "m"
    assert chm["cells"] == int(np.isfinite(values).sum())
    assert chm["max"] == pytest.approx(float(np.nanmax(values)))
    assert chm["percentiles"]["50"] == pytest.approx(float(np.nanmedian(values)))
    assert sum(m2 for _, m2 in chm["bands"]) == pytest.approx(chm["area_m2"])
    cover = map_stats.raster_numbers(results, "landcover", found["landcover"])
    assert cover["kind"] == "classes" and "tree canopy" in dict(cover["classes"])
    assert sum(m2 for _, m2 in cover["classes"]) == pytest.approx(cover["area_m2"])
    ortho = map_stats.raster_numbers(results, "orthophoto", found["orthophoto"])
    assert ortho["kind"] == "rgb" and ortho["area_m2"] == pytest.approx(100 * 100)
    crowns = map_stats.outline_numbers(results, "crowns")
    assert crowns["count"] == 9 and 9 * 80 < crowns["area_m2"] < 9 * 130  # crowns 6 m across
    assert crowns["height_m"]["max"] == pytest.approx(28.0, abs=0.5)
    assert map_stats.outline_numbers(results, "nothing") == {}
    assert map_stats.outline_numbers(results, "water")["count"] == 0  # none in this forest


def test_a_big_map_is_read_block_by_block_with_the_same_numbers(
    results: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    info = layers(results)["dsm"]
    whole = map_stats.raster_numbers(results, "dsm", info)
    (results / map_stats.STATS_FILE).unlink()
    monkeypatch.setattr(map_stats, "WHOLE_CELLS", 0)
    blocks = map_stats.raster_numbers(results, "dsm", info)
    assert blocks["cells"] == whole["cells"] and blocks["exact_to"] > 0
    assert blocks["mean"] == pytest.approx(whole["mean"]) and blocks["sd"] == pytest.approx(
        whole["sd"]
    )
    for p, value in whole["percentiles"].items():
        assert abs(blocks["percentiles"][p] - value) <= blocks["exact_to"]


def test_numbers_are_kept_until_the_file_changes(
    results: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    info = layers(results)["chm"]
    first = map_stats.raster_numbers(results, "chm", info)
    calls: list[str] = []
    real = map_stats._continuous
    monkeypatch.setattr(map_stats, "_continuous", lambda *a: calls.append("read") or real(*a))
    assert map_stats.raster_numbers(results, "chm", info) == json.loads(json.dumps(first))
    assert calls == []
    chm = results / "canopy" / "chm.tif"
    os.utime(chm, ns=(chm.stat().st_atime_ns, chm.stat().st_mtime_ns + 1_000_000_000))
    map_stats.raster_numbers(results, "chm", info)
    assert calls == ["read"]
    (results / map_stats.STATS_FILE).write_text("[1]", "utf-8")  # a broken store: started anew
    map_stats.raster_numbers(results, "chm", info)
    assert calls == ["read", "read"]
    chm.write_bytes(b"not a map")
    assert map_stats.raster_numbers(results, "chm", info) == {}
