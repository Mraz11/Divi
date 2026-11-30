# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""``divi bench``: find the engine settings that make maps faster on this computer without
changing what Dīvi measures.

1. A compact block of photos is picked from the flight: the ones nearest the middle of it
   (80 by default), so they overlap as the whole flight does. They are linked, not copied,
   into ``<out>/photos``.
2. The maps are made with the chosen preset (the reference; with ``base``, changes taken as
   given are part of it), then with one change at a time on top of the reference (core/bench.py:
   which, and why). Each run is a folder of its own, analysed as a real run is (the canopy and
   the trees; the heavier analyses are switched off), and measured.
3. A change is kept when it saves at least a tenth of the reference's time and every measure
   stays within the reference's limits. The changes kept are then run together, held to the same
   limits; if together they are not, the one that saved the most is kept alone.
4. ``<out>/bench.md`` (and ``bench.csv``) is the table and the settings to use.

It runs for hours: leave it overnight. Stopped, it continues where it was: a finished run keeps
``bench_result.json`` and is not made again while it was made with the same preset, options and
photos; a run that was stopped part-way is made again from the start, since the engine would
otherwise skip what it had done and the time would be only that of the rest.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol

from avispria.adapters import safe_write
from avispria.adapters.photos import scan_photos
from avispria.app.analysis_status import CANOPY
from avispria.app.bench_report import Choice, write_report
from avispria.app.figure import layers
from avispria.app.inventory_workflow import TreeInputs
from avispria.app.map_stats import outline_numbers, raster_numbers
from avispria.app.process_engines import RESULTS
from avispria.app.process_work import WORK_FILE
from avispria.app.process_workflow import ProcessBlockedError, ProcessRequest, run_process
from avispria.core.bench import (
    BY_KEY,
    CHANGES,
    Change,
    Limits,
    Measure,
    Verdict,
    judge,
    options_of,
)
from avispria.core.photo import PhotoRecord
from avispria.core.processing import PresetName

RESULT_FILE = "bench_result.json"
PHOTOS_DIR = "photos"
DEFAULT_PHOTOS = 80
OFF = ("roads", "street_shade", "rule_3_30_300", "heat", "biomass", "indices", "symptoms")
TOGETHER = "together"
ENGINE_LOG = "task_output.txt"
# what ODM says when it finds work of an earlier start in the folder and skips it
CONTINUED = ("already done", "not rerunning")


class Reporter(Protocol):
    def step(self, title: str) -> None: ...
    def info(self, text: str) -> None: ...
    def warn(self, text: str) -> None: ...
    def upload(self, percent: float) -> None: ...
    def progress(self, percent: float, status: str) -> None: ...


@dataclass(frozen=True)
class BenchOutcome:
    rows: list[tuple[str, Measure, Verdict | None]]
    kept: dict[str, object]  # the engine options to use
    report: Path


def pick_photos(folder: Path, count: int, recursive: bool = False) -> list[Path]:
    """The ``count`` photos nearest the middle of the flight, in capture order (the middle of
    the capture order when the photos have no position)."""
    records, _ = scan_photos(folder, recursive=recursive)
    if len(records) <= count:
        return [folder / r.name for r in records]
    placed = [r for r in records if r.lat is not None and r.lon is not None]
    if len(placed) < count:
        start = (len(records) - count) // 2
        return [folder / r.name for r in records[start : start + count]]
    lat = statistics.median(r.lat for r in placed if r.lat is not None)
    lon = statistics.median(r.lon for r in placed if r.lon is not None)
    shrink = math.cos(math.radians(lat))

    def far(r: PhotoRecord) -> float:
        assert r.lat is not None and r.lon is not None
        return math.hypot(r.lat - lat, (r.lon - lon) * shrink)

    nearest = {r.name for r in sorted(placed, key=far)[:count]}
    return [folder / r.name for r in records if r.name in nearest]


def place(photos: list[Path], dest: Path) -> Path:
    """The photos in ``dest``: linked (no copy, no space) where the drive allows, else copied."""
    dest.mkdir(parents=True, exist_ok=True)
    for path in photos:
        target = dest / path.name
        if target.is_file() and target.stat().st_size == path.stat().st_size:
            continue
        try:
            os.link(path, target)
        except OSError:
            shutil.copy2(path, target)
    return dest


def _json(path: Path) -> dict[str, Any]:
    try:
        found = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def measure(out_dir: Path, completed: bool, seconds: float, error: str = "") -> Measure:
    """What a finished run gave, from the files it left (None where there is no such file)."""
    results = out_dir / RESULTS
    provenance = _json(out_dir / "divi_provenance.json")
    steps = {
        s["step"]: float(s["seconds"])
        for s in [*(provenance.get("engine_steps") or []), *(provenance.get("engine_parts") or [])]
    }
    task = provenance.get("task") or {}
    engine_s = task.get("processing_s") or seconds
    built = provenance.get("reconstruction") or {}
    canopy = _json(results / CANOPY)
    crowns = canopy.get("crowns") or {}
    heights = (outline_numbers(results, "crowns").get("height_m") or {}) if completed else {}
    ortho = layers(results).get("orthophoto") if completed else None
    area = raster_numbers(results, "orthophoto", ortho).get("area_m2") if ortho else None
    return Measure(
        completed,
        float(engine_s),
        steps,
        built.get("photos_total"),
        built.get("photos_placed"),
        built.get("reprojection_px"),
        canopy.get("canopy_cover_pct"),
        crowns.get("trees"),
        heights.get("median"),
        area,
        error,
    )


def continued(out_dir: Path) -> bool:
    """Whether the engine went on from work an earlier start had left in the folder: then the
    time measured is only that of the rest."""
    try:
        text = (out_dir / RESULTS / ENGINE_LOG).read_text("utf-8", errors="replace")
    except OSError:
        return False
    return any(words in text for words in CONTINUED)


def stale(req: ProcessRequest) -> str:
    """Why the run measured in ``req.out_dir`` cannot stand for ``req`` ('' when it can)."""
    record = _json(req.out_dir / WORK_FILE)
    made = record.get("settings") or {}
    if made.get("preset") != req.preset:
        return f"it was made with the preset {made.get('preset')}"
    if (made.get("tuning") or {}) != dict(req.tuning):
        return "it was made with other engine options"
    if Path(str(record.get("folder"))).resolve() != req.folder.resolve():
        return "it was made from other photos"
    if continued(req.out_dir):
        return "it went on from a run that had stopped, so its time is only that of the rest"
    return ""


def _fresh(out_dir: Path) -> None:
    """An empty folder for a run: what an earlier start left would be skipped by the engine."""
    if not out_dir.exists():
        return
    try:
        shutil.rmtree(out_dir)
    except OSError as exc:
        raise ValueError(
            f"{out_dir} could not be emptied for a fresh run ({exc}): close what has it open "
            "(QGIS, Explorer), then start the bench again"
        ) from None


def run_once(req: ProcessRequest, rep: Reporter, find_local: Callable[[], Any] | None) -> Measure:
    """Make the maps of one run and measure them, from an empty folder; a run measured before
    with the same settings is read back."""
    kept = req.out_dir / RESULT_FILE
    if kept.is_file():
        found = Measure.from_record(_json(kept))
        why = stale(req) if found.completed else "it did not finish the last time"
        if not why:
            rep.info(f"measured before: {found.seconds / 60:.0f} min")
            return found
        rep.warn(f"made again: {why}")
    _fresh(req.out_dir)
    started = time.monotonic()
    try:
        outcome = run_process(req, rep, find_local=find_local)
        done, error = outcome.completed, outcome.task.error
    except ProcessBlockedError as exc:
        done, error = False, str(exc)
    found = measure(req.out_dir, done, time.monotonic() - started, error or "")
    req.out_dir.mkdir(parents=True, exist_ok=True)
    safe_write.write_text(kept, json.dumps(found.record(), indent=1))
    return found


def _changes(tries: list[str] | None) -> list[Change]:
    if not tries:
        return list(CHANGES)
    unknown = [k for k in tries if k not in BY_KEY]
    if unknown:
        raise ValueError(f"unknown change(s): {', '.join(unknown)}; known: {', '.join(BY_KEY)}")
    return [BY_KEY[k] for k in tries]


def run_bench(
    folder: Path,
    out: Path,
    rep: Reporter,
    *,
    photos: int = DEFAULT_PHOTOS,
    preset: PresetName = "detailed",
    tries: list[str] | None = None,
    base: list[str] | None = None,
    recursive: bool = False,
    profile: str = "forest",
    limits: Limits | None = None,
    find_local: Callable[[], Any] | None = None,
    run: Callable[[ProcessRequest, Reporter, Any], Measure] = run_once,
) -> BenchOutcome:
    """The bench (see the module text); ``run`` makes and measures one run. ``base``: changes
    taken as given, part of the reference."""
    given = _changes(base) if base else []
    changes = [c for c in _changes(tries) if c not in given]
    if photos < 20:
        raise ValueError("a bench needs at least 20 photos to say anything")
    rep.step("Photos for the bench")
    picked = pick_photos(folder, photos, recursive)
    rep.info(
        f"{len(picked)} photos nearest the middle of the flight, linked into {out / PHOTOS_DIR}"
    )
    ref_req = ProcessRequest(
        folder=place(picked, out / PHOTOS_DIR),
        out_dir=out / "".join(["baseline", *(f"+{c.key}" for c in given)]),
        preset=preset,
        profile=profile,
        force=True,
        engine="odm",
        trees=TreeInputs(off=OFF),
        tuning=options_of(given),
    )
    described = preset + "".join(f" + {c.title}" for c in given)
    label = f"reference ({described})"
    rep.step(f"Reference: preset {described}")
    ref = run(ref_req, rep, find_local)
    rows: list[tuple[str, Measure, Verdict | None]] = [(label, ref, None)]
    if not ref.completed:
        raise ValueError(f"the reference did not finish: {ref.error or 'see its task log'}")

    def tried(name: str, key: str, extra: list[Change]) -> tuple[Measure, Verdict]:
        options = options_of([*given, *extra])
        found = run(replace(ref_req, out_dir=out / key, tuning=options), rep, find_local)
        verdict = judge(ref, found, limits)
        rows.append((name, found, verdict))
        if verdict.kept:
            rep.info(f"kept: {verdict.saved_pct:.0f}% faster, the maps the same within the limits")
        else:
            rep.warn(f"not kept: {'; '.join(verdict.problems)}")
        return found, verdict

    passed: list[tuple[Change, Measure, Verdict]] = []
    for n, change in enumerate(changes, start=1):
        rep.step(f"Change {n} of {len(changes)}: {change.title}")
        rep.info(change.why)
        found, verdict = tried(f"+ {change.title}", change.key, [change])
        if verdict.kept:
            passed.append((change, found, verdict))
    choice, last = Choice(given, [c for c, _, _ in passed]), ref
    if len(passed) == 1:
        last = passed[0][1]
    elif len(passed) > 1:
        rep.step(f"The {len(passed)} kept changes together")
        found, verdict = tried("all kept together", TOGETHER, choice.kept)
        if verdict.kept:
            last = found
        else:
            best = max(passed, key=lambda p: p[2].saved_pct)
            choice = Choice(
                given,
                [best[0]],
                f"Together the changes kept did not stay within the limits "
                f"({'; '.join(verdict.problems)}): only the one that saved the most is kept.",
            )
            last = best[1]
    path = write_report(out, preset, len(picked), rows, choice, last)
    return BenchOutcome(rows, options_of([*choice.given, *choice.kept]), path)
