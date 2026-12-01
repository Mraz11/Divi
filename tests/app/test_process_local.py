# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Making maps with OpenDroneMap on this computer, without WebODM (tests/fakes/fake_odm.py)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import psutil
import pytest

from avispria.adapters.odm_local import DOCKER_OPTIONS, OdmInstall, command
from avispria.app import process_engines, process_workflow
from avispria.app.process_engines import NoEngine, choose
from avispria.app.process_work import load_work
from avispria.app.process_workflow import (
    ProcessBlockedError,
    ProcessRequest,
    request_from_work,
    run_process,
)
from avispria.core.feasibility import SystemSpec
from photobuild import make_dji_jpeg

FAKE = Path(__file__).resolve().parents[1] / "fakes" / "fake_odm.py"
BIG_PC = SystemSpec("Windows 11", 12, 16.0, 8.0, 15.0, 200.0)


def photo_folder(tmp_path: Path, n: int = 6) -> Path:
    folder = tmp_path / "flight"
    folder.mkdir()
    for i in range(n):
        make_dji_jpeg(
            folder / f"DJI_{i:04d}.JPG",
            size=(800, 600),
            lat=22.2820 + (i % 3) * 0.0001,
            lon=91.7790 + (i // 3) * 0.0002,
        )
    return folder


class Reporter:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.done: list[tuple[float, str]] = []

    def step(self, title: str) -> None:
        self.lines.append(f"## {title}")

    def info(self, text: str) -> None:
        self.lines.append(text)

    def warn(self, text: str) -> None:
        self.lines.append(f"! {text}")

    def upload(self, percent: float) -> None:
        pass

    def progress(self, percent: float, status: str) -> None:
        self.done.append((percent, status))


def fake_install(tmp_path: Path) -> OdmInstall:
    root = tmp_path / "ODM-3.6.2"
    (root / "opendm").mkdir(parents=True)
    (root / "opendm" / "config.py").write_text(
        "\n".join(f"parser.add_argument('--{name}', default=None)" for name in DOCKER_OPTIONS),
        encoding="utf-8",
    )
    return OdmInstall("native", "3.6.2", root, (sys.executable, str(FAKE)))


def no_webodm() -> object:
    raise AssertionError("WebODM must not be asked: ODM is on this computer")


@pytest.fixture
def local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process_workflow.system_probe, "probe_system", lambda path: BIG_PC)


def _run(req: ProcessRequest, odm: OdmInstall) -> tuple[object, Reporter]:
    rep = Reporter()
    outcome = run_process(req, rep, find_node=no_webodm, find_local=lambda: odm)
    return outcome, rep


def test_maps_are_made_without_webodm(tmp_path: Path, local: None) -> None:
    odm = fake_install(tmp_path)
    out = tmp_path / "maps"
    req = ProcessRequest(folder=photo_folder(tmp_path), out_dir=out, resize_mp=None)
    outcome, rep = _run(req, odm)
    assert outcome.completed and outcome.zip_path is None  # nothing downloaded or unpacked
    results = out / "results"
    assert (results / "odm_orthophoto" / "odm_orthophoto.tif").is_file()
    assert (results / "task_output.txt").read_text(encoding="utf-8").count("Running") == 13
    for gone in ("images", "opensfm"):  # what Dīvi does not use is not kept
        assert not (results / gone).exists()
    args = (results / "fake_odm_runs.txt").read_text(encoding="utf-8")
    assert "--dsm" in args and "--dtm" in args and "--skip-3dmodel" in args
    assert any("using ODM 3.6.2 in" in line and "no WebODM needed" in line for line in rep.lines)
    assert rep.done[-1] == (100.0, "finished")
    assert (25, "building the dense point cloud") in rep.done
    # inside the long first step: what OpenSfM is doing, with its counts
    assert (5, "finding features in the photos: 0 of 6 photos") in rep.done
    assert (12, "matching photo pairs") in rep.done
    assert (19, "finding the camera positions: 0 of 6 photos placed") in rep.done
    assert "## Record" in rep.lines
    record = load_work(out)
    assert record.engine == "odm" and record.step == "done"
    provenance = json.loads(outcome.provenance_path.read_text(encoding="utf-8"))
    assert "ODM (on this computer)" in json.dumps(provenance)


def test_a_failed_run_says_why_and_continues_where_it_stopped(
    tmp_path: Path, local: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    odm = fake_install(tmp_path)
    out = tmp_path / "maps"
    req = ProcessRequest(folder=photo_folder(tmp_path), out_dir=out, resize_mp=None)
    monkeypatch.setenv("FAKE_ODM_MODE", "fail")
    failed, _ = _run(req, odm)
    assert not failed.completed
    assert failed.task.error.startswith("The computer ran out of memory while colouring")
    assert (out / "results" / "images").is_dir()  # kept to continue
    monkeypatch.setenv("FAKE_ODM_MODE", "complete")
    again, _ = _run(request_from_work(out), odm)
    assert again.completed
    log = (out / "results" / "task_output.txt").read_text(encoding="utf-8")
    assert "opensfm stage already done, skipping" in log  # the finished steps were not redone
    assert "Running mvs_texturing stage" in log


def test_a_run_can_be_stopped(tmp_path: Path, local: None, monkeypatch: pytest.MonkeyPatch) -> None:
    odm = fake_install(tmp_path)
    monkeypatch.setenv("FAKE_ODM_MODE", "hang")
    stop = threading.Event()
    req = ProcessRequest(
        folder=photo_folder(tmp_path), out_dir=tmp_path / "maps", resize_mp=None, cancel=stop
    )
    threading.Timer(1.5, stop.set).start()
    outcome, rep = _run(req, odm)
    assert not outcome.completed and outcome.task.status == "CANCELED"
    # what the engine started stopped too
    child = int((tmp_path / "maps" / "results" / "fake_child.pid").read_text(encoding="utf-8"))
    assert _gone(child)
    # a stopped run is not followed by reading every photo again for its checksum
    provenance = json.loads(outcome.provenance_path.read_text(encoding="utf-8"))
    assert {i["sha256"] for i in provenance["inputs"]} == {None}
    assert "## Record" not in rep.lines


def test_a_run_stopped_before_its_first_stage_says_so(
    tmp_path: Path, local: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    odm = fake_install(tmp_path)
    monkeypatch.setenv("FAKE_ODM_MODE", "hang")
    stop = threading.Event()
    stop.set()  # Cancel before the engine has said anything (a slow start on Windows)
    req = ProcessRequest(
        folder=photo_folder(tmp_path), out_dir=tmp_path / "maps", resize_mp=None, cancel=stop
    )
    outcome, _ = _run(req, odm)
    assert not outcome.completed and outcome.task.status == "CANCELED"


def test_a_job_waits_while_another_makes_maps_on_this_computer(
    tmp_path: Path, local: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from avispria.adapters import engine_lock

    odm = fake_install(tmp_path)
    monkeypatch.setattr(engine_lock, "POLL_S", 0.05)
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        (tmp_path / "engine.lock").write_text(
            json.dumps(
                {"pid": other.pid, "started": psutil.Process(other.pid).create_time(),
                 "folder": str(tmp_path / "bench"), "since": time.time()}
            ),
            encoding="utf-8",
        )  # fmt: skip
        stop = threading.Event()
        threading.Timer(1.0, stop.set).start()
        req = ProcessRequest(
            folder=photo_folder(tmp_path), out_dir=tmp_path / "maps", resize_mp=None, cancel=stop
        )
        outcome, rep = _run(req, odm)
    finally:
        other.kill()
        other.wait()
    assert not outcome.completed and outcome.task.status == "CANCELED"
    assert any(line.startswith("another map-making job is running") for line in rep.lines)
    assert (0.0, "waiting for the other map-making job to finish") in rep.done
    assert not (tmp_path / "maps" / "results" / "fake_odm_runs.txt").exists()  # never started


def _gone(pid: int, wait_s: float = 10.0) -> bool:
    end = time.monotonic() + wait_s
    while time.monotonic() < end:
        try:
            if psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
                return True
        except psutil.NoSuchProcess:
            return True
        time.sleep(0.05)
    return False


def test_an_engine_ended_from_outside_says_so(
    tmp_path: Path, local: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    odm = fake_install(tmp_path)
    monkeypatch.setenv("FAKE_ODM_MODE", "killed")
    req = ProcessRequest(folder=photo_folder(tmp_path), out_dir=tmp_path / "maps", resize_mp=None)
    outcome, _ = _run(req, odm)
    assert not outcome.completed
    assert outcome.task.error.startswith("ODM was ended without an error message")
    assert "continue the job" in outcome.task.error


def test_engine_programs_left_in_the_folder_are_stopped_first(
    tmp_path: Path, local: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    odm = fake_install(tmp_path)
    assert odm.root is not None
    out = tmp_path / "maps"
    images = out / "results" / "images"
    images.mkdir(parents=True)
    for name in ("DJI_9998.JPG", "DJI_9999.JPG"):
        (images / name).write_bytes(b"x")
    # an engine left working by a Dīvi that was closed (its command names the engine's folder)
    left = subprocess.Popen(
        [*command(odm, out, "results", {}), str(odm.root)],
        cwd=odm.root,
        env=dict(os.environ, FAKE_ODM_MODE="hang"),
        stdout=subprocess.DEVNULL,
    )
    pid_file = out / "results" / "fake_child.pid"
    end = time.monotonic() + 30
    while not (pid_file.is_file() and pid_file.read_text(encoding="utf-8")):
        assert time.monotonic() < end, "the left engine did not start"
        time.sleep(0.05)
    child = int(pid_file.read_text(encoding="utf-8"))
    req = ProcessRequest(folder=photo_folder(tmp_path), out_dir=out, resize_mp=None)
    outcome, rep = _run(req, odm)
    left.wait(timeout=10)
    assert _gone(child)
    # two programs (four on Windows, where a virtual environment's python.exe starts the real one)
    stopped = [re.search(r"stopped (\d+) engine program\(s\) still working", x) for x in rep.lines]
    assert next(int(m.group(1)) for m in stopped if m) in (2, 4)
    assert outcome.completed


def test_the_engine_is_chosen_as_asked(tmp_path: Path) -> None:
    odm = fake_install(tmp_path)
    said: list[str] = []
    found = choose("auto", None, None, said.append, no_webodm, lambda: odm)
    assert found.local and found.info.engine_version == "3.6.2"
    assert "skip-3dmodel" in found.info.options
    with pytest.raises(NoEngine, match="Install the engine"):
        choose("odm", None, None, said.append, no_webodm, lambda: None)
    with pytest.raises(NoEngine, match="divi install-engine"):
        choose("auto", None, None, said.append, lambda: None, lambda: None)


def test_no_engine_at_all_blocks_with_a_way_out(tmp_path: Path, local: None) -> None:
    req = ProcessRequest(folder=photo_folder(tmp_path), out_dir=tmp_path / "maps")
    with pytest.raises(ProcessBlockedError, match="Install the engine"):
        run_process(req, Reporter(), find_node=lambda: None, find_local=lambda: None)


def test_the_default_finder_is_replaced_in_tests() -> None:
    assert process_engines.find_odm() is None  # see tests/conftest.py


def test_depth_maps_move_the_bar_and_every_stage_is_timed(
    tmp_path: Path, local: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from avispria.adapters import odm_local

    odm = fake_install(tmp_path)
    monkeypatch.setenv("FAKE_ODM_DEPTH_S", "0.15")
    monkeypatch.setattr(odm_local, "SHOW_EVERY_S", 0.05)
    req = ProcessRequest(folder=photo_folder(tmp_path), out_dir=tmp_path / "maps", resize_mp=None)
    outcome, rep = _run(req, odm)
    assert outcome.completed
    said = [text for _, text in rep.done]
    assert any(t.startswith("making depth maps: ") and " of 6 photos" in t for t in said)
    assert "merging the depth maps into the point cloud" in said
    assert "filtering the dense point cloud" in said
    steps = dict(outcome.task.timeline)
    assert steps["building the dense point cloud"] >= 6 * 0.15
    provenance = json.loads(outcome.provenance_path.read_text(encoding="utf-8"))
    recorded = {s["step"] for s in provenance["engine_steps"]}
    assert {"reading the photos", "building the dense point cloud"} <= recorded
    # inside the point cloud step: the depth maps, their merging, the filtering
    parts = [s["step"] for s in provenance["engine_parts"]]
    assert parts[0] == "making depth maps" and parts[-1] == "filtering the dense point cloud"
    assert dict(outcome.task.parts)["making depth maps"] > 0
    # the log on disk is complete as it is written
    log = (tmp_path / "maps" / "results" / "task_output.txt").read_text(encoding="utf-8")
    assert "Running openmvs stage" in log


def test_the_camera_positions_first_then_the_maps(
    tmp_path: Path, local: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    odm = fake_install(tmp_path)
    out = tmp_path / "maps"
    monkeypatch.setenv("FAKE_ODM_UNPLACED", "DJI_0005.JPG")
    req = ProcessRequest(
        folder=photo_folder(tmp_path), out_dir=out, resize_mp=None, cameras_first=True
    )
    outcome, rep = _run(req, odm)
    assert not outcome.completed and outcome.task.status == "CAMERAS"
    check = outcome.cameras
    assert check is not None and check.not_placed == ["DJI_0005.JPG"]
    assert check.summary.photos_total is not None and check.summary.reprojection_px is not None
    assert "## Camera positions" in rep.lines and "## Analysis" not in rep.lines
    results = out / "results"
    assert (results / "opensfm" / "reconstruction.json").is_file()  # kept for what comes next
    assert not (results / "odm_orthophoto").exists()
    assert load_work(out).step == "cameras"
    provenance = json.loads(outcome.provenance_path.read_text(encoding="utf-8"))
    assert provenance["status"] == "CAMERAS"
    assert provenance["cameras"] == {"not_placed": ["DJI_0005.JPG"]}
    assert provenance["reconstruction"]["photos_total"] == check.summary.photos_total
    # continued: the maps, from the camera positions found
    again, rep = _run(request_from_work(out), odm)
    assert again.completed and again.cameras is None and load_work(out).step == "done"
    runs = (results / "fake_odm_runs.txt").read_text(encoding="utf-8").splitlines()
    assert "--end-with opensfm" in runs[0] and "--end-with" not in runs[1]
    assert "rerun" not in runs[1]  # the same settings: the engine goes on where it stopped
    log = (results / "task_output.txt").read_text(encoding="utf-8")
    assert "opensfm stage already done, skipping" in log
    assert (results / "odm_orthophoto" / "odm_orthophoto.tif").is_file()


def test_maps_made_again_in_the_same_folder_are_made_anew(
    tmp_path: Path, local: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    odm = fake_install(tmp_path)
    out = tmp_path / "maps"
    photos = photo_folder(tmp_path)
    monkeypatch.setenv("FAKE_ODM_MODE", "fail")  # stops while colouring the surface
    req = ProcessRequest(folder=photos, out_dir=out, resize_mp=None)
    stopped, _ = _run(req, odm)
    assert not stopped.completed
    monkeypatch.setenv("FAKE_ODM_MODE", "complete")
    # other settings of the surface models: from there on, the camera positions are kept
    changed, rep = _run(replace(req, tuning={"dem-gapfill-steps": 1}), odm)
    assert changed.completed
    runs = (out / "results" / "fake_odm_runs.txt").read_text(encoding="utf-8").splitlines()
    assert "--rerun-from odm_dem" in runs[1]
    assert any("from the surface and ground models on" in line for line in rep.lines)
    # a finished run, made again: everything anew
    _run(req, odm)
    runs = (out / "results" / "fake_odm_runs.txt").read_text(encoding="utf-8").splitlines()
    assert "--rerun-all" in runs[2]
    engine = json.loads((out / "results" / "divi_engine.json").read_text(encoding="utf-8"))
    assert engine["photos"] == [f"DJI_{i:04d}.JPG" for i in range(6)]
    assert "dem-gapfill-steps" not in engine["options"]


def test_the_camera_check_reads_what_there_is(tmp_path: Path) -> None:
    from avispria.app.process_local import camera_check, earlier_run, placed_photos

    project = tmp_path / "results"
    assert earlier_run(project) is None and placed_photos(project) is None
    (project / "opensfm").mkdir(parents=True)
    (project / "opensfm" / "reconstruction.json").write_text(
        json.dumps([{"shots": {"a.jpg": {}}}, {"shots": {"b.jpg": {}}}, "junk"]), encoding="utf-8"
    )
    check = camera_check(project, ["a.jpg", "b.jpg", "c.jpg"], None)  # no statistics: counted
    assert check.not_placed == ["c.jpg"]
    assert (check.summary.photos_placed, check.summary.photos_total) == (2, 3)
    assert any(i.code == "RQ001" for i in check.summary.issues)
    earlier = earlier_run(project)
    assert earlier is not None and earlier.options is None and not earlier.finished


def test_the_command_checks_the_cameras_first(
    tmp_path: Path, local: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typer.testing import CliRunner

    from avispria.app.cli import app

    odm = fake_install(tmp_path)
    monkeypatch.setattr(process_engines, "find_odm", lambda: odm)
    monkeypatch.setenv("FAKE_ODM_UNPLACED", ",".join(f"DJI_{i:04d}.JPG" for i in range(1, 6)))
    out = tmp_path / "maps"
    done = CliRunner().invoke(
        app,
        ["process", str(photo_folder(tmp_path)), "--out", str(out), "--cameras-first",
         "--full-resolution"],
    )  # fmt: skip
    assert done.exit_code == 0, done.output
    assert "The camera positions are found: check them" in done.output
    assert "not placed: DJI_0001.JPG, DJI_0002.JPG" in done.output
    assert f'divi resume "{out}"' in done.output


def test_maps_the_engine_makes_again_lose_their_old_overviews(tmp_path: Path, local: None) -> None:
    odm = fake_install(tmp_path)
    old = tmp_path / "maps" / "results" / "odm_dem" / "dsm.tif.ovr"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"made from an earlier surface model")
    os.utime(old, (1.0e9, 1.0e9))
    outcome, _ = _run(
        ProcessRequest(folder=photo_folder(tmp_path), out_dir=tmp_path / "maps", resize_mp=None),
        odm,
    )
    assert outcome.completed and not old.exists()


def test_the_processor_makes_the_depth_maps_without_an_nvidia_card(
    tmp_path: Path, local: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    odm = fake_install(tmp_path)
    intel = replace(BIG_PC, graphics=("Intel(R) Iris(R) Xe Graphics",))
    monkeypatch.setattr(process_workflow.system_probe, "probe_system", lambda path: intel)
    req = ProcessRequest(folder=photo_folder(tmp_path), out_dir=tmp_path / "maps", resize_mp=None)
    outcome, rep = _run(req, odm)
    assert outcome.completed
    runs = (tmp_path / "maps" / "results" / "fake_odm_runs.txt").read_text(encoding="utf-8")
    assert "--no-gpu" in runs
    assert any("no NVIDIA card (Intel(R) Iris(R) Xe Graphics)" in line for line in rep.lines)
    provenance = json.loads(outcome.provenance_path.read_text(encoding="utf-8"))
    assert provenance["system"]["graphics"] == ["Intel(R) Iris(R) Xe Graphics"]


def test_an_nvidia_card_that_gives_up_is_said(
    tmp_path: Path, local: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    odm = fake_install(tmp_path)
    card = replace(BIG_PC, graphics=("NVIDIA GeForce MX450",))
    monkeypatch.setattr(process_workflow.system_probe, "probe_system", lambda path: card)
    monkeypatch.setenv("FAKE_ODM_GPU_FAILS", "1")
    req = ProcessRequest(folder=photo_folder(tmp_path), out_dir=tmp_path / "maps", resize_mp=None)
    outcome, rep = _run(req, odm)
    assert outcome.completed
    assert "--no-gpu" not in (tmp_path / "maps" / "results" / "fake_odm_runs.txt").read_text(
        encoding="utf-8"
    )
    assert any(
        line.startswith("! the NVIDIA card could not make the depth maps") for line in rep.lines
    )
