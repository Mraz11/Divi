# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A farm is analysed without the town measures."""

from __future__ import annotations

import json
from pathlib import Path

from avispria.app.surface_workflow import run_analysis
from forestscene import scene


def test_a_farm_has_no_roads_street_shade_or_3_30_300(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "farm")
    summary = json.loads((root / "analysis" / "surface_summary.json").read_text("utf-8"))
    assert summary["switched_off"] == ["roads", "street_shade", "rule_3_30_300"]
    metrics = summary["metrics"]
    for gone in ("roads", "road_length_m", "street_shade_pct", "canopy_30_rule_met"):
        assert gone not in metrics
    assert metrics["trees"] > 0 and "tree_canopy_pct" in metrics
