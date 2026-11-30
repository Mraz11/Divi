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
from avispria.app import bench, bench_report, process_workflow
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


def test_each_change_on_its_own_then_the_kept_ones_together(tmp_path: Path) -> None:
    folder = flight(tmp_path)
    seen: list[tuple[str, dict[str, object]]] = []
    answers = {
        "baseline": BASE,
        "cloud-medium": replace(BASE, seconds=2000.0, canopy_cover_pct=45.4),
        "skip-geometric": replace(BASE, seconds=5700.0),  # saves only 5%
        "sift": replace(BASE, seconds=1500.0, trees=900),  # loses trees
        "neighbours-10": Measure(False, 50.0, error="out of memory"),
        "features-8000": replace(BASE, seconds=4800.0),  # 20% less than the reference
        "together": replace(BASE, seconds=1700.0),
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
    assert seen[2] == ("skip-geometric", {"pc-skip-geometric": True})  # on its own
    assert seen[-1] == ("together", {"pc-quality": "medium", "min-num-features": 8000})
    assert outcome.kept == {"pc-quality": "medium", "min-num-features": 8000}
    text = outcome.report.read_text("utf-8")
    assert "20 photos from the middle of the flight. Reference: preset `detailed`." in text
    assert (
        "**Kept:** point cloud from quarter-size photos, 8,000 features per photo: "
        "28 min instead of 100 (72% less)." in text
    )
    assert "Engine options: `--pc-quality medium --min-num-features 8000`" in text
    assert "no: did not finish: out of memory" in text and "| all kept together |" in text
    rows = (out / "bench.csv").read_text("utf-8").splitlines()
    assert rows[0].startswith("run,kept,minutes") and len(rows) == 8  # reference, 5, together
    assert "\r" not in bench_report.csv_text(outcome.rows)  # no blank line between rows on Windows


def test_given_changes_and_kept_ones_that_do_not_go_together(tmp_path: Path) -> None:
    folder = flight(tmp_path)
    seen: list[tuple[str, dict[str, object]]] = []
    answers = {
        "baseline+cloud-medium": BASE,
        "skip-geometric": replace(BASE, seconds=4000.0),
        "no-rolling-shutter": replace(BASE, seconds=5000.0),
        "together": replace(BASE, seconds=3500.0, canopy_cover_pct=47.0),
    }

    def run(req: ProcessRequest, rep: Any, find_local: Any) -> Measure:
        seen.append((req.out_dir.name, dict(req.tuning)))
        return answers[req.out_dir.name]

    outcome = bench.run_bench(
        folder, tmp_path / "bench", Reporter(), photos=20, base=["cloud-medium"],
        tries=["cloud-medium", "skip-geometric", "no-rolling-shutter"], run=run,
    )  # fmt: skip
    assert seen[0] == ("baseline+cloud-medium", {"pc-quality": "medium"})
    assert seen[1] == ("skip-geometric", {"pc-quality": "medium", "pc-skip-geometric": True})
    assert outcome.kept == {"pc-quality": "medium", "pc-skip-geometric": True}
    text = outcome.report.read_text("utf-8")
    assert "Reference: preset `detailed` with point cloud from quarter-size photos." in text
    assert "only the one that saved the most is kept" in text
    assert "**Kept:** no second pass over the depth maps: 67 min instead of 100 (33% less)." in text
    one = bench.run_bench(
        folder, tmp_path / "b1", Reporter(), photos=20, tries=["skip-geometric"],
        run=lambda req, *a: BASE if req.out_dir.name == "baseline" else answers["skip-geometric"],
    )  # fmt: skip
    assert one.kept == {"pc-skip-geometric": True} and len(one.rows) == 2  # nothing to combine


def test_nothing_kept_and_a_reference_that_fails(tmp_path: Path) -> None:
    folder = flight(tmp_path)

    def slow(req: ProcessRequest, rep: Any, find_local: Any) -> Measure:
        return BASE

    out = bench.run_bench(folder, tmp_path / "b1", Reporter(), photos=20, tries=["sift"], run=slow)
    assert "**Nothing kept:**" in out.report.read_text("utf-8") and out.kept == {}
    with pytest.raises(ValueError, match="the reference did not finish: no engine"):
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
    said = Reporter()
    same = ProcessRequest(
        folder=out / "photos", out_dir=out / "baseline", preset="detailed", engine="odm"
    )
    assert bench.stale(same) == ""
    assert bench.run_once(same, said, None) == base and said.lines[-1].startswith("measured before")
    # made with other options: made again, from an empty folder
    (out / "baseline" / "results" / "left.txt").write_text("x", "utf-8")
    other = replace(same, tuning={"pc-quality": "medium"})
    again = bench.run_once(other, said, lambda: odm)
    assert "! made again: it was made with other engine options" in said.lines
    assert again.completed and not (out / "baseline" / "results" / "left.txt").exists()
    assert bench.stale(other) == "" and "preset" in bench.stale(replace(other, preset="fast"))
    assert bench.stale(replace(other, folder=tmp_path)) == "it was made from other photos"
    log = out / "baseline" / "results" / bench.ENGINE_LOG
    log.write_text("[WARNING] Detect features already done: x exists\n", "utf-8")
    assert bench.continued(out / "baseline") and "went on from a run" in bench.stale(other)
    assert not bench.continued(tmp_path / "nowhere")
    unfinished = ProcessRequest(folder=out / "photos", out_dir=tmp_path / "none", engine="odm")
    stopped = bench.run_once(unfinished, Reporter(), lambda: None)
    assert not stopped.completed and stopped.error
    again_said = Reporter()
    bench.run_once(unfinished, again_said, lambda: None)  # a run that did not finish: again
    assert "! made again: it did not finish the last time" in again_said.lines


def test_a_folder_that_cannot_be_emptied(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "run").mkdir()

    def held(path: Path) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(bench.shutil, "rmtree", held)
    with pytest.raises(ValueError, match="could not be emptied for a fresh run"):
        bench.run_once(ProcessRequest(folder=tmp_path, out_dir=tmp_path / "run"), Reporter(), None)


def test_the_command(tmp_path: Path) -> None:
    runner = CliRunner()
    folder = flight(tmp_path, 20)
    done = runner.invoke(app, ["bench", str(folder), "--out", str(tmp_path / "b"), "--try", "x"])
    assert done.exit_code == 1 and "Bench stopped: unknown change(s): x" in done.output
    done = runner.invoke(app, ["bench", str(folder), "--out", str(tmp_path / "b"), "--preset", "x"])
    assert done.exit_code != 0
    done = runner.invoke(
        app,
        ["bench", str(folder), "--out", str(tmp_path / "b"), "--base", "nope", "--photos", "20"],
    )
    assert done.exit_code == 1 and "unknown change(s): nope" in done.output
