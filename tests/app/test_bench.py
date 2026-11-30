# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""``divi bench``: the photos it picks, the runs it makes, what it keeps and what it writes."""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from avispria.adapters.odm_local import DOCKER_OPTIONS, OdmInstall
from avispria.app import bench, process_workflow
from avispria.app.cli import app
from avispria.app.process_workflow import ProcessRequest
from avispria.core.bench import Measure
from avispria.core.feasibility import SystemSpec
from photobuild import make_dji_jpeg

FAKE = Path(__file__).resolve().parents[1] / "fakes" / "fake_odm.py"
BIG_PC = SystemSpec("Windows 11", 12, 16.0, 8.0, 15.0, 200.0)


class Reporter:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def step(self, title: str) -> None:
        self.lines.append(f"## {title}")

    def info(self, text: str) -> None:
        self.lines.append(text)

    def warn(self, text: str) -> None:
        self.lines.append(f"! {text}")

    def upload(self, percent: float) -> None:
        pass

    def progress(self, percent: float, status: str) -> None:
        pass


def fake_install(tmp_path: Path) -> OdmInstall:
    root = tmp_path / "ODM-3.6.2"
    (root / "opendm").mkdir(parents=True)
    (root / "opendm" / "config.py").write_text(
        "\n".join(f"parser.add_argument('--{name}', default=None)" for name in DOCKER_OPTIONS),
        encoding="utf-8",
    )
    return OdmInstall("native", "3.6.2", root, (sys.executable, str(FAKE)))


BASE = Measure(True, 6000.0, {}, 80, 80, 0.8, 45.0, 1000, 9.4, 1e5)


def flight(tmp_path: Path, n: int = 30) -> Path:
    folder = tmp_path / "flight"
    folder.mkdir()
    for i in range(n):  # 3 rows of 10: the middle of the flight is the middle row
        make_dji_jpeg(
            folder / f"DJI_{i:04d}.JPG",
            size=(400, 300),
            lat=22.2820 + (i // 10) * 0.0003,
            lon=91.7790 + (i % 10) * 0.0002,
        )
    return folder


def test_the_photos_nearest_the_middle_are_picked_and_linked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = flight(tmp_path)
    picked = bench.pick_photos(folder, 8)
    names = [p.name for p in picked]
    assert names == sorted(names) and len(names) == 8
    assert {f"DJI_{i:04d}.JPG" for i in range(13, 17)} <= set(names)  # the middle of the middle row
    assert "DJI_0000.JPG" not in names and "DJI_0029.JPG" not in names  # not the corners
    assert len(bench.pick_photos(folder, 99)) == 30
    placed = bench.place(picked, tmp_path / "bench" / "photos")
    assert sorted(p.name for p in placed.iterdir()) == names
    bench.place(picked, placed)  # again: nothing to do
    records, skipped = bench.scan_photos(folder)
    unplaced = [replace(r, lat=None, lon=None) for r in records]
    monkeypatch.setattr(bench, "scan_photos", lambda f, recursive=False: (unplaced, skipped))
    # no positions: the middle of the capture order
    assert [p.name for p in bench.pick_photos(folder, 4)] == [
        f"DJI_{i:04d}.JPG" for i in range(13, 17)
    ]


def test_changes_are_kept_one_after_another_and_written_up(tmp_path: Path) -> None:
    folder = flight(tmp_path)
    seen: list[tuple[str, dict[str, object]]] = []
    answers = {
        "baseline": BASE,
        "cloud-medium": replace(BASE, seconds=2000.0, canopy_cover_pct=45.4),
        "skip-geometric": replace(BASE, seconds=1900.0),  # saves only 5%
        "sift": replace(BASE, seconds=1500.0, trees=900),  # loses trees
        "neighbours-10": Measure(False, 50.0, error="out of memory"),
        "features-8000": replace(BASE, seconds=1600.0),  # 20% less than the kept run
    }

    def run(req: ProcessRequest, rep: Any, find_local: Any) -> Measure:
        seen.append((req.out_dir.name, dict(req.tuning)))
        return answers[req.out_dir.name]

    out = tmp_path / "bench"
    outcome = bench.run_bench(
        folder,
        out,
        Reporter(),
        photos=20,
        tries=["cloud-medium", "skip-geometric", "sift", "neighbours-10", "features-8000"],
        run=run,
    )
    assert seen[0] == ("baseline", {})
    assert seen[2] == ("skip-geometric", {"pc-quality": "medium", "pc-skip-geometric": True})
    assert outcome.kept == {"pc-quality": "medium", "min-num-features": 8000}
    text = outcome.report.read_text("utf-8")
    assert "20 photos from the middle of the flight; preset `detailed`" in text
    assert "**Kept:** point cloud from quarter-size photos, 8,000 features per photo." in text
    assert "took 27 min instead of 100 (73% less)" in text
    assert "`--pc-quality medium --min-num-features 8000`" in text
    assert "no: did not finish: out of memory" in text
    rows = (out / "bench.csv").read_text("utf-8").splitlines()
    assert rows[0].startswith("run,kept,minutes") and len(rows) == 7  # the baseline and 5 runs
    assert "\r" not in bench._csv(outcome.rows)  # no blank line between rows on Windows


def test_nothing_kept_and_a_baseline_that_fails(tmp_path: Path) -> None:
    folder = flight(tmp_path)

    def slow(req: ProcessRequest, rep: Any, find_local: Any) -> Measure:
        return BASE

    out = bench.run_bench(folder, tmp_path / "b1", Reporter(), photos=20, tries=["sift"], run=slow)
    assert "**Nothing kept:**" in out.report.read_text("utf-8") and out.kept == {}
    with pytest.raises(ValueError, match="the baseline did not finish: no engine"):
        bench.run_bench(
            folder, tmp_path / "b2", Reporter(), photos=20,
            run=lambda *a: Measure(False, 1.0, error="no engine"),
        )  # fmt: skip
    with pytest.raises(ValueError, match="unknown change"):
        bench.run_bench(folder, tmp_path / "b3", Reporter(), tries=["fast"])
    with pytest.raises(ValueError, match="at least 20 photos"):
        bench.run_bench(folder, tmp_path / "b4", Reporter(), photos=5)


def test_real_runs_with_the_engine_on_this_computer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(process_workflow.system_probe, "probe_system", lambda path: BIG_PC)
    odm: OdmInstall = fake_install(tmp_path)
    folder = flight(tmp_path, 20)
    out = tmp_path / "bench"
    outcome = bench.run_bench(
        folder, out, Reporter(), photos=20, tries=["cloud-medium"],
        find_local=lambda: odm,
    )  # fmt: skip
    base = outcome.rows[0][1]
    assert base.completed and base.photos_total and base.reprojection_px is not None
    args = (out / "cloud-medium" / "results" / "fake_odm_runs.txt").read_text("utf-8")
    assert "--pc-quality medium" in args
    assert "--pc-quality high" in (out / "baseline" / "results" / "fake_odm_runs.txt").read_text(
        "utf-8"
    )
    kept = json.loads((out / "baseline" / bench.RESULT_FILE).read_text("utf-8"))
    assert kept["completed"] is True
    again: list[str] = []
    bench.run_once(
        ProcessRequest(folder=out / "photos", out_dir=out / "baseline"),
        type("R", (), {"info": again.append})(),
        None,
    )
    assert again[0].startswith("measured before:")
    stopped = bench.run_once(
        ProcessRequest(folder=out / "photos", out_dir=tmp_path / "none", engine="odm"),
        Reporter(),
        lambda: None,
    )
    assert not stopped.completed and stopped.error


def test_the_command(tmp_path: Path) -> None:
    runner = CliRunner()
    folder = flight(tmp_path, 20)
    done = runner.invoke(app, ["bench", str(folder), "--out", str(tmp_path / "b"), "--try", "x"])
    assert done.exit_code == 1 and "Bench stopped: unknown change(s): x" in done.output
    done = runner.invoke(app, ["bench", str(folder), "--out", str(tmp_path / "b"), "--preset", "x"])
    assert done.exit_code != 0
