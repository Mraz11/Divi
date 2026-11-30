# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""``divi bench``: find the engine settings that make maps faster on this computer without
changing what Dīvi measures.

1. A compact block of photos is picked from the flight: the ones nearest the middle of it
   (80 by default), so they overlap as the whole flight does. They are linked, not copied,
   into ``<out>/photos``.
2. The maps are made with the chosen preset (the baseline), then again with one change at a
   time (core/bench.py: which, and why). Each run is a folder of its own, analysed as a real run
   is (the canopy and the trees; the heavier analyses are switched off), and measured.
3. A change is kept when it saves at least a tenth of the time and every measure stays within
   the baseline's limits; kept changes stay in for the runs after them.
4. ``<out>/bench.md`` (and ``bench.csv``) is the table and the settings to use.

It runs for hours: leave it overnight. Stopped, it continues where it was (each finished run
keeps ``bench_result.json``).
"""

from __future__ import annotations

import csv
import io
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
from avispria.app.figure import layers
from avispria.app.inventory_workflow import TreeInputs
from avispria.app.map_stats import outline_numbers, raster_numbers
from avispria.app.process_workflow import ProcessBlockedError, ProcessRequest, run_process
from avispria.core.bench import BY_KEY, CHANGES, Change, Limits, Measure, Verdict, judge, table
from avispria.core.photo import PhotoRecord
from avispria.core.processing import PresetName

RESULT_FILE = "bench_result.json"
PHOTOS_DIR = "photos"
DEFAULT_PHOTOS = 80
OFF = ("roads", "street_shade", "rule_3_30_300", "heat", "biomass", "indices", "symptoms")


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
    results = out_dir / "results"
    provenance = _json(out_dir / "divi_provenance.json")
    steps = {s["step"]: float(s["seconds"]) for s in provenance.get("engine_steps") or []}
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


def run_once(req: ProcessRequest, rep: Reporter, find_local: Callable[[], Any] | None) -> Measure:
    """Make the maps of one run and measure them; a run measured before is read back."""
    kept = req.out_dir / RESULT_FILE
    if kept.is_file():
        found = Measure.from_record(_json(kept))
        rep.info(f"measured before: {found.seconds / 60:.0f} min")
        return found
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


def _csv(rows: list[tuple[str, Measure, Verdict | None]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")  # the file write adds "\r" on Windows
    writer.writerow(
        ["run", "kept", "minutes", "saved_pct", "photos_placed_pct", "reprojection_px",
         "canopy_cover_pct", "trees", "tree_height_m", "orthophoto_ha", "problems"]
    )  # fmt: skip
    for name, m, v in rows:
        writer.writerow(
            [
                name,
                "baseline" if v is None else v.kept,
                round(m.seconds / 60, 1),
                "" if v is None else v.saved_pct,
                "" if m.placed_pct is None else round(m.placed_pct, 2),
                m.reprojection_px,
                m.canopy_cover_pct,
                m.trees,
                m.tree_height_m,
                "" if m.ortho_m2 is None else round(m.ortho_m2 / 1e4, 3),
                "" if v is None else "; ".join(v.problems),
            ]
        )
    return out.getvalue()


def _report(
    out: Path, preset: str, photos: int, rows: list[tuple[str, Measure, Verdict | None]],
    kept: dict[str, object], kept_titles: list[str],
) -> Path:  # fmt: skip
    base, last = rows[0][1], rows[0][1]
    for _, m, v in rows[1:]:
        if v is not None and v.kept:
            last = m
    saved = (base.seconds - last.seconds) / base.seconds * 100 if base.seconds else 0.0
    text = [
        "# Dīvi bench: faster maps on this computer",
        "",
        f"{photos} photos from the middle of the flight; preset `{preset}` as the baseline; "
        "one change at a time, kept when it saves at least 10% and every measure stays within "
        "the baseline's limits (photos placed -1 point, reprojection error +10%, canopy cover "
        "±1 point, trees ±3%, median tree height ±0.3 m, orthophoto area -1%).",
        "",
        table(rows),
    ]
    if kept:
        options = " ".join(f"--{k} {'off' if v is False else v}" for k, v in kept.items())
        text += [
            f"**Kept:** {', '.join(kept_titles)}. Together they took "
            f"{last.seconds / 60:.0f} min instead of {base.seconds / 60:.0f} ({saved:.0f}% less).",
            "",
            f"Engine options: `{options}`",
        ]
    else:
        text.append("**Nothing kept:** no change saved time within the limits.")
    path = out / "bench.md"
    safe_write.write_text(path, "\n".join(text) + "\n")
    safe_write.write_text(out / "bench.csv", _csv(rows))
    return path


def run_bench(
    folder: Path,
    out: Path,
    rep: Reporter,
    *,
    photos: int = DEFAULT_PHOTOS,
    preset: PresetName = "detailed",
    tries: list[str] | None = None,
    recursive: bool = False,
    profile: str = "forest",
    limits: Limits | None = None,
    find_local: Callable[[], Any] | None = None,
    run: Callable[[ProcessRequest, Reporter, Any], Measure] = run_once,
) -> BenchOutcome:
    """The bench (see the module text); ``run`` makes and measures one run."""
    changes = _changes(tries)
    if photos < 20:
        raise ValueError("a bench needs at least 20 photos to say anything")
    rep.step("Photos for the bench")
    picked = pick_photos(folder, photos, recursive)
    rep.info(
        f"{len(picked)} photos nearest the middle of the flight, linked into {out / PHOTOS_DIR}"
    )
    base_req = ProcessRequest(
        folder=place(picked, out / PHOTOS_DIR),
        out_dir=out / "baseline",
        preset=preset,
        profile=profile,
        force=True,
        engine="odm",
        trees=TreeInputs(off=OFF),
    )
    rep.step(f"Baseline: preset {preset}")
    base = run(base_req, rep, find_local)
    rows: list[tuple[str, Measure, Verdict | None]] = [(f"baseline ({preset})", base, None)]
    if not base.completed:
        raise ValueError(f"the baseline did not finish: {base.error or 'see its task log'}")
    kept: dict[str, object] = {}
    titles: list[str] = []
    before = base
    for n, change in enumerate(changes, start=1):
        rep.step(f"Change {n} of {len(changes)}: {change.title}")
        rep.info(change.why)
        options = {**kept, **change.options}
        found = run(replace(base_req, out_dir=out / change.key, tuning=options), rep, find_local)
        verdict = judge(base, found, before, limits)
        rows.append((f"+ {change.title}", found, verdict))
        if verdict.kept:
            kept, before = options, found
            titles.append(change.title)
            rep.info(f"kept: {verdict.saved_pct:.0f}% faster, the maps the same within the limits")
        else:
            rep.warn(f"not kept: {'; '.join(verdict.problems)}")
    path = _report(out, preset, len(picked), rows, kept, titles)
    return BenchOutcome(rows, kept, path)
