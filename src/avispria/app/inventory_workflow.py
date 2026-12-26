# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tree inventory: checked heights, crowns, biomass and carbon with ranges, visible
symptoms, and colour indices. Runs after the analysis engine, on its crowns.

Writes into ``results/analysis/``:
* ``trees.csv``: every tree: position, height (as modelled, and corrected with field trees),
  crown size, biomass and CO2 with their 95 % ranges, colour scores and symptom flags
* ``inventory_summary.json``: the quality grade and its findings, the ground model used, the
  doming check, the height correction, the stand's totals with ranges, every assumption
* ``ground_sigma.tif``: the ground's uncertainty at each place (m)
* ``indices/``: colour indices (relative within this flight), the vegetation mask

Inputs that make it better (all optional, ``TreeInputs``): an outside ground model, an
independent ground model to check doming, field-measured tree heights (CSV), the wood density of
the forest type, the carbon fraction, conifers.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.transform import Affine

from avispria.adapters import safe_write
from avispria.app.ground_choice import onto
from avispria.app.inventory_files import (
    InventoryError,
    read_field_heights,
    write_classes,
    write_raster,
    write_trees,
)
from avispria.app.tree_list import corrected, verdicts, write_layer
from avispria.core.analyses import checked, on
from avispria.core.biomass import BiomassInputs, StandBiomass, stand_biomass
from avispria.core.chm_quality import ChmQuality, check_chm
from avispria.core.crowns import LOW_SUN_DEG, CrownReport
from avispria.core.doming import DomeCheck, check_doming, not_checked
from avispria.core.ground_sources import (
    BASE_SIGMA_M,
    GROWTH_M_PER_M,
    OUTSIDE_KINDS,
    TRUST_TEXT,
    GroundChoice,
    align,
    distance_to_seen,
    ground_sigma,
    height_trust,
    trust_shares,
)
from avispria.core.height_calibration import NONE, HeightCalibration, calibrate
from avispria.core.indices import (
    CAVEAT,
    COVER_WINDOW_M,
    INDICES,
    flight_summary,
    green_cover,
    greenness_rank,
    rank_change,
    vegetation_mask,
)
from avispria.core.symptoms import SymptomReport, agreement, crown_symptoms
from avispria.core.tree_edits import Tree

APEX_SD_M = 0.7  # crown tops smoothed away: -0.5 to -0.8 m (Young et al. 2021), as uncertainty
MEASURED_SD_M = 0.5  # a height measured in the field (clinometer or laser): its own error

TREE_M = 2.0  # canopy: taller than this (as the canopy summary counts trees)


@dataclass(frozen=True)
class TreeInputs:
    ground_file: Path | None = None
    ground_kind: str = "lidar"  # lidar, leaf-off, survey or global
    reference_file: Path | None = None  # an independent ground model for the doming check
    field_heights: Path | None = None  # CSV: lat, lon (or x, y), height_m; id optional
    deepforest: bool = False  # correct the crowns with DeepForest's tree boxes (optional extra)
    biomass: BiomassInputs = field(default_factory=BiomassInputs)
    off: tuple[str, ...] = ()  # analyses switched off (core/analyses.py)

    def record(self) -> dict[str, Any]:
        out = asdict(self)
        for k in ("ground_file", "reference_file", "field_heights"):
            out[k] = None if out[k] is None else str(out[k])
        return out

    @classmethod
    def from_record(cls, raw: dict[str, Any] | None) -> TreeInputs:
        if not raw:
            return cls()
        paths = {
            k: (Path(raw[k]) if raw.get(k) else None)
            for k in ("ground_file", "reference_file", "field_heights")
        }
        return cls(
            ground_kind=str(raw.get("ground_kind", "lidar")),
            deepforest=bool(raw.get("deepforest", False)),
            biomass=BiomassInputs(**(raw.get("biomass") or {})),
            off=checked(raw.get("off") or ()),
            **paths,
        )


@dataclass(frozen=True)
class InventoryOutcome:
    quality: ChmQuality
    calibration: HeightCalibration
    biomass: StandBiomass | None  # None: switched off
    symptoms: SymptomReport | None
    trees_path: Path
    summary_path: Path
    area_ha: float


def _indices(rgb: np.ndarray, out: Path, grid: Affine, crs: object) -> dict[str, Any]:
    """Every colour index and the vegetation mask; no data beyond the photos (black there)."""
    folder = out / "indices"
    seen = np.nansum(rgb, axis=-1) > 0
    summary: dict[str, Any] = {"caveat": CAVEAT, "indices": {}}
    for name, (fn, text) in INDICES.items():
        values = np.where(seen, fn(rgb), np.nan)
        write_raster(folder / f"{name}.tif", values, grid, crs)
        summary["indices"][name] = {"what": text, "this_flight": flight_summary(values)}
    mask, rule = vegetation_mask(rgb)
    write_raster(folder / "vegetation_mask.tif", np.where(seen, mask, np.nan), grid, crs)
    share = float(mask[seen].mean()) * 100 if seen.any() else 0.0
    summary["vegetation_mask"] = {"rule": rule, "share_pct": round(share, 1)}
    cover = np.where(seen, green_cover(mask & seen, abs(grid.a)), np.nan)
    write_raster(folder / "green_cover.tif", cover, grid, crs)
    write_raster(folder / "greenness.tif", greenness_rank(rgb, mask & seen), grid, crs)
    summary["green_cover"] = {"unit": "%", "mean_pct": round(share, 1),
                              "window_m": COVER_WINDOW_M}  # fmt: skip
    return summary


def _doming(
    inputs: TreeInputs, dsm: np.ndarray, seen: np.ndarray, grid: Affine, crs: object
) -> DomeCheck:
    """This flight's surface where it saw the ground, against an independent ground model."""
    if inputs.reference_file is None:
        return not_checked()
    if inputs.ground_file is not None and inputs.reference_file == inputs.ground_file:
        raise InventoryError("the doming check needs a model other than the ground model used")
    ref = onto(inputs.reference_file, dsm.shape, grid, crs)
    ref, _, _ = align(ref, dsm, seen)
    return check_doming(dsm, ref, seen, abs(grid.a))


def run_inventory(
    results_dir: Path,
    grids: dict[str, np.ndarray],
    choice: GroundChoice,
    crowns: CrownReport,
    rgb: np.ndarray | None,
    grid: Affine,
    crs: object,
    sun_deg: float | None,
    inputs: TreeInputs,
) -> InventoryOutcome:
    out = results_dir / "analysis"
    out.mkdir(parents=True, exist_ok=True)
    cell = abs(grid.a)
    dsm, ground, seen = grids["dsm"], grids["ground"], grids["seen"]
    distance = np.where(np.isfinite(dsm), distance_to_seen(seen, cell), np.nan)
    sigma = ground_sigma(choice.kind, distance)
    write_raster(out / "ground_sigma.tif", sigma, grid, crs)
    canopy = np.where(np.isfinite(dsm) & np.isfinite(ground), np.maximum(dsm - ground, 0), np.nan)
    trust = _ground_support(out, distance, choice.kind, canopy, grid, crs)
    try:
        applied = corrected(results_dir, crowns, canopy, grid, crs)
    except ValueError as exc:
        raise InventoryError(str(exc)) from exc
    trees = applied.trees
    xs = np.array([t.x for t in trees], dtype=float)
    ys = np.array([t.y for t in trees], dtype=float)
    cols_f, rows_f = ~grid * (xs, ys) if trees else (np.array([]), np.array([]))
    rows = np.clip(np.floor(rows_f).astype(int), 0, dsm.shape[0] - 1)
    cols = np.clip(np.floor(cols_f).astype(int), 0, dsm.shape[1] - 1)
    heights = np.array([t.height_m for t in trees], dtype=float)
    measured = np.array([t.height_measured for t in trees], dtype=bool)
    field_trees = (
        read_field_heights(inputs.field_heights, crs) if inputs.field_heights is not None else []
    )
    calibration = (
        calibrate(np.column_stack([xs, ys]) if trees else np.zeros((0, 2)), heights, field_trees)
        if field_trees
        else NONE
    )
    final = np.where(measured, heights, calibration.apply(heights))
    at_tops = sigma[rows, cols] if trees else np.array([])
    doming = _doming(inputs, dsm, seen, grid, crs)
    quality = check_chm(
        dsm,
        ground,
        np.isfinite(dsm),
        choice.seen_pct,
        at_tops,
        doming,
        choice.kind in OUTSIDE_KINDS,
    )
    if calibration.residual_sd_m is not None:
        own = np.full(len(trees), calibration.residual_sd_m)
        shared = calibration.residual_sd_m / np.sqrt(max(1, calibration.matched))
    else:
        own, shared = at_tops, APEX_SD_M
    own = np.where(measured, MEASURED_SD_M, own)
    diameters = np.array([t.diameter_m for t in trees], dtype=float)
    dbh = np.array([np.nan if t.dbh_cm is None else t.dbh_cm for t in trees], dtype=float)
    stand = (
        stand_biomass(
            final,
            diameters,
            own,
            replace(inputs.biomass, shared_height_sd_m=float(shared)),
            dbh,
            measured,
        )
        if on("biomass", inputs.off)
        else None
    )
    symptoms = None
    outlined = [t.crown_id for t in trees if t.crown_id]
    if rgb is not None and outlined and on("symptoms", inputs.off):
        low = sun_deg is not None and sun_deg < LOW_SUN_DEG
        dieback = {c.id for c in crowns.crowns if c.dieback}
        symptoms = crown_symptoms(crowns.labels, rgb, outlined, dieback, cell, low)
    area_ha = float(np.isfinite(dsm).sum()) * cell * cell / 10_000
    try:
        checks = verdicts(results_dir, trees, crs)
    except ValueError as exc:
        raise InventoryError(str(exc)) from exc
    trees_path = write_trees(out, trees, xs, ys, crs, heights, final, stand, symptoms, checks)
    agb = [None] * len(trees) if stand is None else [b.jucker_kg for b in stand.trees]
    write_layer(results_dir, trees, crs, agb)
    record = {
        "trees": {"count": len(trees), "edits": applied.record()},
        "quality": asdict(quality),
        "height_trust": trust,
        "ground_choice": asdict(choice),
        "height_calibration": asdict(calibration),
        "biomass": None if stand is None else _biomass_record(stand, area_ha, inputs),
        "symptoms": None
        if symptoms is None
        else {
            "candidates": symptoms.candidates,
            "candidate_crown_area_pct": symptoms.candidate_area_pct,
            "notes": symptoms.notes,
            "checked_by_hand": _agreement(trees, symptoms, checks),
        },
        "indices": None
        if rgb is None or not on("indices", inputs.off)
        else _indices(rgb, out, grid, crs),
        "assumptions": {
            "ground_sigma_m": BASE_SIGMA_M,
            "ground_sigma_growth_m_per_m": GROWTH_M_PER_M,
            "crown_top_smoothing_sd_m": APEX_SD_M,
            "inputs": inputs.record(),
        },
        "area_ha": round(area_ha, 4),
    }
    summary_path = out / "inventory_summary.json"
    safe_write.write_text(summary_path, json.dumps(record, indent=2, default=_plain))
    return InventoryOutcome(
        quality, calibration, stand, symptoms, trees_path, summary_path, area_ha
    )


def _ground_support(
    out: Path, distance: np.ndarray, kind: str, canopy: np.ndarray, grid: Affine, crs: object
) -> dict[str, object] | None:
    """Where the heights rest on seen ground: the distance (m) and three trust classes."""
    write_raster(out / "ground_distance.tif", np.where(np.isinf(distance), np.nan, distance),
                 grid, crs)  # fmt: skip
    trust = height_trust(distance, kind)
    write_classes(out / "height_trust.tif", trust, grid, crs)
    with np.errstate(invalid="ignore"):
        shares = trust_shares(trust, canopy >= TREE_M)
    if shares is None:
        return None
    return shares | {"classes": {str(k): v for k, v in TRUST_TEXT.items()}}


def write_rank_change(before: Path, after: Path, out: Path) -> Path:
    """The later flight's index ranked within its flight, minus the earlier one's, on the
    earlier flight's grid."""
    with rasterio.open(before) as src:
        first = src.read(1).astype(float)
        grid, crs = src.transform, src.crs
        nodata = src.nodata
    if nodata is not None:
        first[first == nodata] = np.nan
    second = onto(after, first.shape, grid, crs)
    write_raster(out, rank_change(first, second), grid, crs)
    return out


def describe_inventory(inv: InventoryOutcome) -> list[tuple[str, str]]:
    """The inventory in plain words (CLI, job log, results screen)."""
    q, b = inv.quality, inv.biomass
    rows = [("canopy height model", f"{q.grade}" + (f": {q.findings[0]}" if q.findings else ""))]
    rows += [("", f) for f in q.findings[1:]]
    rows.append(("doming", q.doming.note))
    rows.append(("height correction", inv.calibration.note))
    if b is not None and b.trees:
        per_ha = 1000 * inv.area_ha if inv.area_ha > 0 else float("nan")
        rows.append(
            (
                "biomass (above ground)",
                f"{b.agb_kg.median / 1000:.1f} t (95 % range {b.agb_kg.low / 1000:.1f} to "
                f"{b.agb_kg.high / 1000:.1f} t), {b.agb_kg.median / per_ha:.1f} t per ha, "
                f"{len(b.trees)} trees",
            )
        )
        rows.append(
            (
                "CO2 equivalent",
                f"{b.co2e_kg.median / 1000:.1f} t ({b.co2e_kg.low / 1000:.1f} to "
                f"{b.co2e_kg.high / 1000:.1f} t); one tree alone is uncertain about "
                f"{b.band_one_tree:.1f} times either way",
            )
        )
    if inv.symptoms is not None:
        s = inv.symptoms
        rows.append(
            (
                "visible symptoms",
                f"{s.candidates} crown(s) to check on the ground ({s.candidate_area_pct:.0f}% "
                "of the crown area); visible symptoms only, not latent infection",
            )
        )
    return rows


def _plain(value: object) -> object:
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"not JSON: {type(value).__name__}")


def _agreement(
    trees: list[Tree], symptoms: SymptomReport, checks: dict[int, str]
) -> dict[str, Any] | None:
    if not checks:
        return None
    flagged_crowns = {c.crown_id: c.candidate for c in symptoms.crowns}
    flagged = {t.id: flagged_crowns[t.crown_id] for t in trees if t.crown_id in flagged_crowns}
    return agreement(flagged, checks)


def _biomass_record(stand: StandBiomass, area_ha: float, inputs: TreeInputs) -> dict[str, Any]:
    per_ha = 1 / area_ha if area_ha > 0 else float("nan")
    return {
        "trees": len(stand.trees),
        "agb_kg_jucker": asdict(stand.agb_kg),
        "agb_kg_chave": asdict(stand.agb_chave_kg),
        "carbon_kg": asdict(stand.carbon_kg),
        "co2e_kg": asdict(stand.co2e_kg),
        "agb_t_per_ha_jucker": {
            k: round(v / 1000 * per_ha, 2) for k, v in asdict(stand.agb_kg).items()
        },
        "one_tree_band": stand.band_one_tree,
        "draws": stand.draws,
        "method": "Jucker et al. 2017 Eq. 7 (main); Chave et al. 2014 Eq. 4 with D from Jucker "
        "Eq. 6 (second opinion); Monte Carlo of height, crown, wood density, carbon fraction and "
        "equation scatter; ranges are 2.5 to 97.5 %",
        "limits": "an estimate assisted by remote sensing (IPCC Tier 1 defaults), not a carbon "
        "credit; plantation and agroforestry trees were not in Jucker's data; urban, open-grown "
        "trees differ from forest trees; local allometry and field plots are needed for more",
        "wood_density": inputs.biomass.wood_density,
        "carbon_fraction": inputs.biomass.carbon_fraction,
    }
