# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which engine settings are kept: faster, and the maps the same within the limits."""

from dataclasses import replace

import pytest

from avispria.adapters import odm_progress
from avispria.core.bench import (
    BY_KEY,
    CAMERAS,
    CHANGES,
    CLOUD,
    CLOUD_PARTS,
    Limits,
    Measure,
    as_arguments,
    cloud_table,
    judge,
    options_of,
    table,
)
from avispria.core.processing import build_options, tuned

BASE = Measure(True, 6000.0, {"openmvs": 4000.0}, 100, 99, 0.80, 45.0, 1000, 9.4, 1.0e5)


def test_a_faster_run_with_the_same_maps_is_kept() -> None:
    run = replace(BASE, seconds=3000.0, canopy_cover_pct=45.6, trees=1020, tree_height_m=9.2)
    verdict = judge(BASE, run)
    assert verdict.kept and verdict.saved_pct == 50.0 and verdict.problems == []


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"photos_placed": 97}, "photos placed 97.0% (was 99.0%)"),
        ({"reprojection_px": 0.90}, "reprojection error 0.90 px (was 0.80 px)"),
        ({"canopy_cover_pct": 43.5}, "canopy cover 43.5% (was 45.0%)"),
        ({"trees": 950}, "950 trees (was 1000)"),
        ({"tree_height_m": 8.9}, "median tree height 8.90 m (was 9.40 m)"),
        ({"ortho_m2": 0.97e5}, "orthophoto 9.70 ha (was 10.00 ha)"),
        ({"trees": None}, "trees not measured"),
        ({"seconds": 5700.0}, "saves only 5% of the time"),
        ({"seconds": 11400.0}, "took 90% longer"),
    ],
)
def test_a_change_outside_the_limits_is_not_kept(change: dict, problem: str) -> None:
    run = replace(BASE, seconds=3000.0) if "seconds" not in change else BASE
    verdict = judge(BASE, replace(run, **change))
    assert not verdict.kept and verdict.problems == [problem]


def test_held_to_and_timed_against_the_reference() -> None:
    drifted = replace(BASE, seconds=2000.0, canopy_cover_pct=46.5)
    verdict = judge(BASE, drifted)
    assert verdict.saved_pct == pytest.approx(66.7) and not verdict.kept
    assert verdict.problems == ["canopy cover 46.5% (was 45.0%)"]
    stopped = judge(BASE, Measure(False, 10.0, error="out of memory"))
    assert stopped.problems == ["did not finish: out of memory"]
    assert judge(BASE, Measure(False, 0.0)).problems == ["did not finish"]
    bare = Measure(True, 100.0)  # the reference measured nothing: only time counts
    assert judge(bare, Measure(True, 50.0), Limits(saving_rel=0.4)).kept
    assert judge(Measure(True, 0.0), Measure(True, 50.0)).problems == ["saves only 0% of the time"]


def test_the_table_has_every_run() -> None:
    run = replace(BASE, seconds=3000.0, steps={CAMERAS: 600.0, CLOUD: 1800.0})
    text = table(
        [
            ("reference (detailed)", BASE, None),
            ("+ point cloud", run, judge(BASE, run)),
            ("+ sift", replace(run, trees=500), judge(BASE, replace(run, trees=500))),
            ("+ broken", Measure(False, 1.0), judge(BASE, Measure(False, 1.0))),
        ]
    )
    assert "| reference (detailed) | 100 min |  | — | — | 99.0% | 0.80 px | 45.0% | 1,000 |" in text
    assert "| + point cloud | 50 min | 50% | 10 min | 30 min |" in text and "| yes |" in text
    assert "no: 500 trees (was 1000)" in text and "no: did not finish" in text
    assert Measure.from_record(BASE.record() | {"unknown": 1}) == BASE
    assert Measure(True, 1.0, photos_total=0).placed_pct is None


def test_the_point_cloud_step_is_shown_inside() -> None:
    assert cloud_table([("reference", BASE, None)]) == ""
    parts = {key: 60.0 * (n + 1) for n, (key, _) in enumerate(CLOUD_PARTS)}
    text = cloud_table([("reference", BASE, None), ("+ x", replace(BASE, steps=parts), None)])
    assert "| Run | Depth maps | Merging | Filtering |" in text
    assert "| + x | 1 min | 2 min | 3 min |" in text and "| reference |" not in text
    # the words the engine's progress uses
    assert tuple(key for key, _ in CLOUD_PARTS) == odm_progress.CLOUD_PARTS
    assert odm_progress.STAGES["opensfm"][1] == CAMERAS
    assert odm_progress.STAGES["openmvs"][1] == CLOUD


def test_options_as_on_the_command_line() -> None:
    both = options_of([BY_KEY["cloud-medium"], BY_KEY["skip-geometric"]])
    assert both == {"pc-quality": "medium", "pc-skip-geometric": True}
    assert as_arguments(both) == "--pc-quality medium --pc-skip-geometric"
    assert as_arguments({"rolling-shutter": False}) == "(no --rolling-shutter)"


def test_every_change_is_an_engine_option() -> None:
    assert [c.key for c in CHANGES][:3] == ["cloud-medium", "skip-geometric", "no-rolling-shutter"]
    assert BY_KEY["triangulation"].options == {"sfm-algorithm": "triangulation"}
    assert "no-gpu" not in {c.key for c in CHANGES} and BY_KEY["no-gpu"].options == {"no-gpu": True}
    supported = frozenset({"dsm", "dtm", "pc-quality", "rolling-shutter", "skip-3dmodel"})
    opts = build_options("detailed", supported, electronic_shutter=True)
    assert opts.options["rolling-shutter"] is True
    changed = tuned(opts, {"rolling-shutter": False, "pc-quality": "medium", "nope": 1}, supported)
    assert changed.options["rolling-shutter"] is False and changed.options["pc-quality"] == "medium"
    assert changed.dropped == [*opts.dropped, "nope"]
    assert changed.notes[-1] == "changed: rolling-shutter off, pc-quality medium, nope 1"
    assert tuned(opts, {}, supported) is opts
