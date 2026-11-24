# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Running OpenDroneMap (ODM) directly on this computer: no WebODM, no server, no token.

ODM is the engine WebODM runs underneath. Installed on Windows (``ODM_Setup_<v>.exe``, which
Dīvi can install itself, see ``odm_install.py``) it is run as ``run.bat --project-path <root>
<name> --option value ...``: it reads the photos from ``<root>/<name>/images`` and writes the
maps next to them (``odm_orthophoto``, ``odm_dem``, ``odm_georeferencing``, ``odm_report``), the
same folders WebODM's results archive holds. On Linux the official Docker image runs the same
way. Run again in the same folder, ODM skips the steps that are finished, so a failed or stopped
run continues where it stopped.

Progress comes from ODM's own log ("Running opensfm stage" ...); every line is passed on.
"""

from __future__ import annotations

import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

import psutil

from avispria.adapters.engine import TaskOutcome, explain_failure

DOCKER_IMAGE = "opendronemap/odm"
OPTION = re.compile(r"add_argument\(\s*'--([a-z0-9][a-z0-9-]*)'")
STAGE = re.compile(r"Running (\w+) stage")
# where each step starts, in percent of the whole run, and what it does in words
STAGES: dict[str, tuple[float, str]] = {
    "dataset": (0, "reading the photos"),
    "split": (4, "reading the photos"),
    "merge": (4, "reading the photos"),
    "opensfm": (5, "matching the photos and finding the camera positions"),
    "openmvs": (25, "building the dense point cloud"),
    "odm_filterpoints": (50, "cleaning the point cloud"),
    "odm_meshing": (52, "building the surface"),
    "mvs_texturing": (60, "colouring the surface with the photos"),
    "odm_georeferencing": (70, "placing the model on the map"),
    "odm_dem": (80, "making the surface and ground models"),
    "odm_orthophoto": (90, "making the orthophoto"),
    "odm_report": (98, "writing the engine's report"),
    "odm_postprocess": (99, "finishing"),
}
# what a finished run leaves that Dīvi does not use: removed so a project does not keep
# tens of gigabytes (WebODM's results archive does not hold them either)
WORK_FOLDERS = (
    "images",
    "opensfm",
    "odm_meshing",
    "odm_filterpoints",
    "odm_texturing_25d",
    "submodels",
)
TAIL = 60


class OdmError(RuntimeError):
    """ODM could not be started; the message says why."""


@dataclass(frozen=True)
class OdmInstall:
    """One ODM Dīvi can run."""

    kind: str  # "native" (an installed ODM) or "docker"
    version: str
    root: Path | None = None  # the installation folder (native)
    prefix: tuple[str, ...] = ()  # the command before ODM's own arguments

    @property
    def label(self) -> str:
        where = f" in {self.root}" if self.root is not None else " (Docker image)"
        return f"ODM {self.version}{where}"


def native(root: Path) -> OdmInstall | None:
    """The ODM installed in ``root`` (the folder with run.bat and run.py), if it is one."""
    runner = root / ("run.bat" if os.name == "nt" else "run.sh")
    if not (root / "run.py").is_file() or not (root / "VERSION").is_file():
        return None
    version = (root / "VERSION").read_text(encoding="utf-8").split()[0]
    if runner.is_file():
        prefix: tuple[str, ...] = (
            ("cmd.exe", "/d", "/c", str(runner)) if os.name == "nt" else (str(runner),)
        )
    else:  # a development copy: its own Python runs run.py
        prefix = (sys.executable, str(root / "run.py"))
    return OdmInstall("native", version, root, prefix)


def places(home: Path) -> list[Path]:
    """Where an installed ODM is looked for, in order: Dīvi's own, then the usual places."""
    found = sorted((home / "engine").glob("ODM-*"), reverse=True)
    if env := os.environ.get("DIVI_ODM"):
        found.insert(0, Path(env))
    found += [Path("C:/ODM"), Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "ODM"]
    return found


def docker(version: str) -> OdmInstall | None:
    """ODM's official Docker image, when Docker is installed and has the image."""
    exe = shutil.which("docker")
    if exe is None:
        return None
    image = f"{DOCKER_IMAGE}:{version}"
    try:
        done = subprocess.run(
            [exe, "image", "inspect", image], capture_output=True, timeout=15, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return OdmInstall("docker", version, None, (exe, "run", "--rm", "-i"))


def find_odm(home: Path, docker_version: str | None = None) -> OdmInstall | None:
    """The ODM to use: an installed one first, then the Docker image."""
    for root in places(home):
        try:
            found = native(root)
        except OSError:
            found = None
        if found is not None:
            return found
    return docker(docker_version) if docker_version else None


# ODM 3.6.2's options (from its opendm/config.py), for the Docker image, whose source is not
# on this computer
DOCKER_OPTIONS = frozenset(
    [
        "3d-tiles",
        "align",
        "auto-boundary",
        "auto-boundary-distance",
        "bg-removal",
        "boundary",
        "build-overviews",
        "camera-lens",
        "cameras",
        "cog",
        "crop",
        "dem-decimation",
        "dem-euclidean-map",
        "dem-gapfill-steps",
        "dem-resolution",
        "dsm",
        "dtm",
        "end-with",
        "fast-orthophoto",
        "feature-quality",
        "feature-type",
        "force-gps",
        "gcp",
        "geo",
        "gltf",
        "gps-accuracy",
        "gps-z-offset",
        "ignore-gsd",
        "matcher-neighbors",
        "matcher-order",
        "matcher-type",
        "max-concurrency",
        "merge",
        "mesh-octree-depth",
        "mesh-size",
        "min-num-features",
        "no-gpu",
        "optimize-disk-space",
        "orthophoto-compression",
        "orthophoto-cutline",
        "orthophoto-kmz",
        "orthophoto-no-tiled",
        "orthophoto-png",
        "orthophoto-resolution",
        "pc-classify",
        "pc-copc",
        "pc-csv",
        "pc-ept",
        "pc-filter",
        "pc-las",
        "pc-quality",
        "pc-rectify",
        "pc-sample",
        "pc-skip-geometric",
        "primary-band",
        "radiometric-calibration",
        "rolling-shutter",
        "rolling-shutter-readout",
        "sfm-algorithm",
        "sfm-no-partial",
        "skip-3dmodel",
        "skip-band-alignment",
        "skip-orthophoto",
        "skip-report",
        "sky-removal",
        "sm-cluster",
        "sm-no-align",
        "smrf-scalar",
        "smrf-slope",
        "smrf-threshold",
        "smrf-window",
        "split",
        "split-image-groups",
        "split-overlap",
        "texturing-keep-unseen-faces",
        "texturing-single-material",
        "texturing-skip-global-seam-leveling",
        "tiles",
        "use-3dmesh",
        "use-exif",
        "use-fixed-camera-params",
        "use-hybrid-bundle-adjustment",
        "video-limit",
        "video-resolution",
    ]
)


def supported_options(install: OdmInstall) -> frozenset[str]:
    """The options this ODM takes, read from its own source (no need to start it)."""
    if install.root is None:
        return DOCKER_OPTIONS
    try:
        text = (install.root / "opendm" / "config.py").read_text(encoding="utf-8")
    except OSError:
        return frozenset()
    return frozenset(OPTION.findall(text))


def arguments(options: Mapping[str, object]) -> list[str]:
    """Dīvi's options as ODM command-line arguments (true: a flag; false: left out)."""
    out: list[str] = []
    for name, value in options.items():
        if value is True:
            out.append(f"--{name}")
        elif value is False or value is None:
            continue
        else:
            out += [f"--{name}", str(value)]
    return out


def command(install: OdmInstall, root: Path, name: str, options: Mapping[str, object]) -> list[str]:
    if install.kind == "docker":
        return [
            *install.prefix,
            "-v",
            f"{root.resolve()}:/datasets",
            f"{DOCKER_IMAGE}:{install.version}",
            "--project-path",
            "/datasets",
            name,
            *arguments(options),
        ]
    return [*install.prefix, "--project-path", str(root.resolve()), name, *arguments(options)]


def place_photos(photos: Sequence[Path], images: Path, info: Callable[[str], None]) -> None:
    """Put the photos in ODM's images folder: linked when on the same drive (instant, no
    space), copied otherwise. Photos already there from an earlier run are kept."""
    images.mkdir(parents=True, exist_ok=True)
    linked = copied = 0
    for photo in photos:
        target = images / photo.name
        if target.is_file() and target.stat().st_size == photo.stat().st_size:
            continue
        target.unlink(missing_ok=True)
        try:
            os.link(photo, target)
            linked += 1
        except OSError:  # another drive, or a file system without links
            shutil.copy2(photo, target)
            copied += 1
    if linked or copied:
        info(f"{linked + copied} photos given to the engine ({copied} copied, {linked} linked)")


def running(project: Path) -> bool:
    """Is an ODM already working on ``project`` (a second one would spoil both)?"""
    wanted = str(project.resolve())
    for proc in psutil.process_iter(["cmdline"]):
        try:
            line = " ".join(proc.info["cmdline"] or [])
        except (psutil.Error, TypeError):
            continue
        if "run.py" in line and wanted in line:
            return True
    return False


def _stop(proc: subprocess.Popen[str]) -> None:
    """Stop ODM and every program it started (the matching, the dense cloud, ...)."""
    try:
        parent = psutil.Process(proc.pid)
        children = parent.children(recursive=True)
    except psutil.Error:
        children = []
    for child in children:
        with suppress(psutil.Error):
            child.kill()
    with suppress(OSError):
        proc.kill()


def run(
    install: OdmInstall,
    root: Path,
    name: str,
    options: Mapping[str, object],
    progress: Callable[[float, str], None],
    *,
    should_cancel: Callable[[], bool] | None = None,
    log_file: Path | None = None,
) -> TaskOutcome:
    """Run ODM on ``root/name`` until it finishes, fails or is stopped."""
    cmd = command(install, root, name, options)
    env = dict(os.environ, ODM_NONINTERACTIVE="1", PYTHONUNBUFFERED="1")
    started = time.time()
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            cwd=str(install.root) if install.root is not None else None,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError as exc:
        raise OdmError(f"ODM could not be started ({exc}): {' '.join(cmd[:3])}") from None
    lines: queue.Queue[str | None] = queue.Queue()

    def read() -> None:  # in its own thread, so a long quiet step does not block Cancel
        assert proc.stdout is not None
        for raw in proc.stdout:
            lines.put(raw.rstrip())
        lines.put(None)

    reader = threading.Thread(target=read, daemon=True, name="odm-log")
    reader.start()
    tail: list[str] = []
    cancelled = False
    log = log_file.open("w", encoding="utf-8") if log_file is not None else None
    progress(0.0, "starting")
    try:
        while True:
            try:
                line = lines.get(timeout=0.5)
            except queue.Empty:
                line = ""
            if line is None:
                break
            if line:
                if log is not None:
                    log.write(line + "\n")
                tail = [*tail[-(TAIL - 1) :], line]
                if (found := STAGE.search(line)) and found.group(1) in STAGES:
                    at, words = STAGES[found.group(1)]
                    progress(at, words)
            if should_cancel is not None and should_cancel():
                cancelled = True
                _stop(proc)
                break
        code = proc.wait()
        reader.join(timeout=5)
    finally:
        if log is not None:
            log.close()
        if proc.stdout is not None:
            proc.stdout.close()
    seconds = time.time() - started
    if cancelled:
        return TaskOutcome("", False, "CANCELED", "stopped", seconds, tail)
    if code == 0:
        progress(100.0, "finished")
        return TaskOutcome("", True, "COMPLETED", "", seconds, tail)
    return TaskOutcome(
        "", False, "FAILED", explain_failure(f"ODM stopped (exit code {code})", tail), seconds, tail
    )


def tidy(project: Path) -> None:
    """Remove what a finished run leaves that Dīvi does not use (photos, matches, meshes)."""
    for folder in WORK_FOLDERS:
        shutil.rmtree(project / folder, ignore_errors=True)
