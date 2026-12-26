# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""File-level workflows used by the CLI (and later the UI)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from avispria.adapters import safe_write
from avispria.adapters.dem_file import load_dem_window
from avispria.adapters.profiles import APP_TEXT, DroneProfile
from avispria.core.corridor import lonlat_sections as corridor_sections
from avispria.core.geometry import load_aoi
from avispria.core.mission import PhotoMode
from avispria.core.planner import PlanRequest, PlanResult, TerrainOptions, plan
from avispria.core.safety import Issue, SafetyLimits
from avispria.core.sun import glint_elevation_deg
from avispria.core.version import __version__
from avispria.core.wpml.lint import NO_WAYPOINT_CAP, LintLimits, lint_kmz
from avispria.core.wpml.sheet import plan_hash, spot_check_csv
from avispria.core.wpml.template import DummyTemplate
from avispria.core.wpml.writer import write_kmz

MAX_PLAN_DEM_PX = 4096  # larger models (e.g. a 5 cm surface model) are read at reduced size
GUID = re.compile(r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$")


class PlanBlockedError(RuntimeError):
    """The plan has errors; nothing was written."""

    def __init__(self, issues: list[Issue]) -> None:
        super().__init__("; ".join(f"{i.code}: {i.message}" for i in issues))
        self.issues = issues


TILTED_PASS_DEG = 25.0  # 20-30 degrees from straight down: below 15 the lens can drift
TILTED_FRONT, TILTED_SIDE = 0.7, 0.5  # a lighter pass: it ties the views, it is not a second map
WATER_FRONT, WATER_SIDE = 0.85, 0.75  # water and its banks match poorly: more photos of each


@dataclass(frozen=True)
class PlanOptions:
    takeoff_lat: float
    takeoff_lon: float
    mode: str = "12mp"
    target_gsd_m: float | None = None
    agl_m: float | None = None
    front_overlap: float = 0.8
    side_overlap: float = 0.7
    heading_deg: float | None = None
    crosshatch: bool = False
    tilt_deg: float = 0.0  # camera tilt from straight down: 0 = a flat map, about 30 = a 3D model
    tilted_pass: bool = False  # a flat map: add lines across, camera tilted TILTED_PASS_DEG
    corridor_line: tuple[tuple[float, float], ...] | None = None  # fly along it (core/corridor)
    corridor_width_m: float = 0.0
    over_water: bool = False  # more overlap (WATER_FRONT, WATER_SIDE) and the glint hours
    photo_mode: PhotoMode = PhotoMode.WAYPOINT  # a waypoint at every photo point
    dem_path: Path | None = None
    flat_terrain: bool = False
    takeoff_elevation_m: float | None = None
    shutter_s: float = 1 / 1000
    wind_ms: float = 0.0
    speed_limit_ms: float | None = None  # the fastest the person wants to fly (None: no limit)
    photo_interval_s: float | None = None  # the camera's shortest time between photos (None: the
    # profile's value)
    limits: SafetyLimits = field(default_factory=SafetyLimits)
    terrain: TerrainOptions = field(default_factory=TerrainOptions)
    straight_lines: bool = True
    surface_height_m: float = 0.0
    calibrate_height: bool = True
    name: str = "divi"


@dataclass(frozen=True)
class PlanOutputs:
    result: PlanResult
    kmz_paths: list[Path]
    sheet_paths: list[Path]
    report_path: Path
    warnings: list[Issue]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _extra_warnings(
    template: DummyTemplate, profile: DroneProfile, opts: PlanOptions
) -> list[Issue]:
    out: list[Issue] = []
    if (
        opts.photo_mode is PhotoMode.WAYPOINT
        and not template.has_photo_action
        and not profile.photo_action_verified
    ):
        out.append(
            Issue(
                "warning",
                "AVI001",
                "the sample mission has no Take Photo action and the photo action has not been "
                "checked for this aircraft, so the standard DJI one was written; if the first "
                "test takes no photos, use timed shot instead",
            )
        )
    if template.drone_enum != profile.drone_enum:
        out.append(
            Issue(
                "warning",
                "AVI002",
                f"dummy droneEnumValue {template.drone_enum} differs from profile "
                f"{profile.drone_enum}; the dummy's value is used",
            )
        )
    if not profile.verified:
        out.append(
            Issue(
                "warning",
                "AVI003",
                f"camera profile for {profile.name} is not verified; "
                "confirm it from an original photo",
            )
        )
    return out


def no_missions(profile: DroneProfile) -> None:
    """Refuse to write a mission for a drone that cannot fly DJI Fly waypoint missions."""
    if not profile.flies_dji_fly_missions:
        raise PlanBlockedError(
            [
                Issue(
                    "error",
                    "AVI005",
                    f"the {profile.name} {APP_TEXT[profile.mission_app]}, so no mission can be "
                    "made for it; its photos can still be checked and made into maps",
                )
            ]
        )


def capped(limits: SafetyLimits, profile: DroneProfile) -> tuple[SafetyLimits, list[Issue]]:
    """No more waypoints per mission than DJI Fly takes: a longer plan becomes more missions."""
    if limits.max_waypoints <= profile.waypoint_limit:
        return limits, []
    note = Issue(
        "warning",
        "AVI004",
        f"{limits.max_waypoints} waypoints per mission were asked for; DJI Fly takes at most "
        f"{profile.waypoint_limit}, so the plan was split into missions of up to "
        f"{profile.waypoint_limit}",
    )
    return replace(limits, max_waypoints=profile.waypoint_limit), [note]


def run_plan(
    aoi_path: Path,
    template_path: Path,
    profile: DroneProfile,
    opts: PlanOptions,
    out_dir: Path,
    now_ms: int,
) -> PlanOutputs:
    """Plan, write and lint missions. Writes nothing if any error is found."""
    no_missions(profile)
    if opts.mode not in profile.modes:
        raise ValueError(
            f"{profile.key} has no camera mode {opts.mode!r}; choose {sorted(profile.modes)}"
        )
    aoi = load_aoi(json.loads(aoi_path.read_text("utf-8")))
    template = DummyTemplate.from_kmz(template_path.read_bytes())
    dem = None
    if opts.dem_path is not None:
        lons = [*aoi.exterior.xy[0], opts.takeoff_lon]
        lats = [*aoi.exterior.xy[1], opts.takeoff_lat]
        bounds = (min(lons), min(lats), max(lons), max(lats))
        dem = load_dem_window(opts.dem_path, bounds, max_side_px=MAX_PLAN_DEM_PX)
    limits, capped_note = capped(opts.limits, profile)
    camera = profile.modes[opts.mode]
    if opts.photo_interval_s is not None:
        camera = replace(camera, min_interval_s=opts.photo_interval_s)
    request = PlanRequest(
        aoi=aoi,
        camera=camera,
        drone_max_speed_ms=profile.max_speed_ms,
        takeoff_lon=opts.takeoff_lon,
        takeoff_lat=opts.takeoff_lat,
        target_gsd_m=opts.target_gsd_m,
        agl_m=opts.agl_m,
        front_overlap=opts.front_overlap,
        side_overlap=opts.side_overlap,
        heading_deg=opts.heading_deg,
        crosshatch=opts.crosshatch and not opts.corridor_line,
        gimbal_pitch_deg=-(90.0 - opts.tilt_deg),
        photo_mode=opts.photo_mode,
        dem=dem,
        flat_terrain=opts.flat_terrain,
        takeoff_elevation_m=opts.takeoff_elevation_m,
        terrain=opts.terrain,
        shutter_s=opts.shutter_s,
        wind_ms=opts.wind_ms,
        speed_limit_ms=opts.speed_limit_ms,
        limits=limits,
        surface_height_m=opts.surface_height_m,
        calibrate_height=opts.calibrate_height,
        name=opts.name,
        corridor_line=opts.corridor_line,
        corridor_width_m=opts.corridor_width_m,
    )
    if opts.over_water:
        request = replace(
            request,
            front_overlap=max(request.front_overlap, WATER_FRONT),
            side_overlap=max(request.side_overlap, WATER_SIDE),
        )
    result = plan(request)
    tilted = None
    if opts.tilted_pass and opts.tilt_deg == 0.0 and result.ok:
        tilted = plan(
            replace(
                request,
                heading_deg=(result.summary.heading_deg + 90.0) % 360.0,
                crosshatch=False,
                gimbal_pitch_deg=-(90.0 - TILTED_PASS_DEG),
                front_overlap=TILTED_FRONT,
                side_overlap=TILTED_SIDE,
                name=f"{opts.name}_tilted",
            )
        )
        result = PlanResult(
            (*result.missions, *tilted.missions), result.summary, (*result.issues, *tilted.issues)
        )
    warnings = [i for i in result.issues if i.level == "warning"]
    warnings += _extra_warnings(template, profile, opts)
    warnings += capped_note
    errors = [i for i in result.issues if i.level == "error"]
    if errors:
        raise PlanBlockedError(errors)

    lint_limits = LintLimits(max_waypoints=limits.max_waypoints, max_speed_ms=profile.max_speed_ms)
    blobs: list[tuple[str, bytes]] = []
    for mission in result.missions:
        kmz = write_kmz(template, mission, now_ms=now_ms, straight_lines=opts.straight_lines)
        lint_errors = [i for i in lint_kmz(kmz, lint_limits) if i.level == "error"]
        if lint_errors:
            raise PlanBlockedError(lint_errors)
        blobs.append((mission.name, kmz))

    out_dir.mkdir(parents=True, exist_ok=True)
    kmz_paths, sheet_paths = [], []
    for name, kmz in blobs:
        kmz_path = out_dir / f"{name}.kmz"
        safe_write.write_bytes(kmz_path, kmz)
        sheet_path = out_dir / f"{name}_spotcheck.csv"
        safe_write.write_text(sheet_path, spot_check_csv(kmz))
        kmz_paths.append(kmz_path)
        sheet_paths.append(sheet_path)

    report = {
        "tool": {"name": "divi", "version": __version__},
        "created_ms": now_ms,
        "inputs": {
            "aoi": {"path": aoi_path.name, "sha256": _sha256(aoi_path)},
            "template": {"path": template_path.name, "sha256": _sha256(template_path)},
            "dem": None
            if opts.dem_path is None
            else {"path": opts.dem_path.name, "sha256": _sha256(opts.dem_path)},
            "drone": profile.key,
            "camera_mode": opts.mode,
            "options": {
                k: str(v) for k, v in asdict(opts).items() if k not in ("limits", "terrain")
            },
            "limits": asdict(limits),
            "terrain": asdict(opts.terrain),
        },
        "summary": dict(asdict(result.summary).items()),
        "missions": [
            {
                "name": m.name,
                "file": p.name,
                "plan_hash": plan_hash(p.read_bytes()),
                "waypoints": len(m.waypoints),
                "photos": m.photo_count,
                "photo_interval_s": m.photo_interval_s,
                "estimated_duration_min": round(m.estimated_duration_s / 60, 1),
                "max_height_m": round(max(w.height_m for w in m.waypoints), 1),
            }
            for m, p in zip(result.missions, kmz_paths, strict=True)
        ],
        "warnings": [asdict(i) for i in warnings],
        "corridor": None
        if not opts.corridor_line
        else {
            "width_m": opts.corridor_width_m,
            "sections": len(corridor_sections(opts.corridor_line, opts.corridor_width_m)),
            "why": "flown along the centre line, section by section (core/corridor.py)",
        },
        "over_water": None
        if not opts.over_water
        else {
            "front_overlap": request.front_overlap,
            "side_overlap": request.side_overlap,
            "glint_above_deg": round(glint_elevation_deg(camera.half_diagonal_view_deg), 1),
        },
        "tilted_pass": None
        if tilted is None
        else {
            "tilt_deg": TILTED_PASS_DEG,
            "missions": len(tilted.missions),
            "photos": sum(m.photo_count for m in tilted.missions),
            "why": "convergent views against the doming of heights (James and Robson 2014)",
        },
    }
    report_path = out_dir / "plan_report.json"
    safe_write.write_text(report_path, json.dumps(report, indent=2, default=str))
    return PlanOutputs(result, kmz_paths, sheet_paths, report_path, warnings)


def prepare_copy(kmz_path: Path, slot_guid: str, out_dir: Path) -> Path:
    """Lay out ``<GUID>/<GUID>.kmz`` ready to copy over a DJI Fly dummy mission."""
    if not GUID.match(slot_guid):
        raise ValueError(f"{slot_guid!r} is not a DJI Fly mission id (a GUID)")
    data = kmz_path.read_bytes()
    limits = LintLimits(max_waypoints=NO_WAYPOINT_CAP)  # capped when it was planned
    errors = [i for i in lint_kmz(data, limits) if i.level == "error"]
    if errors:
        raise PlanBlockedError(errors)
    target = out_dir / slot_guid / f"{slot_guid}.kmz"
    target.parent.mkdir(parents=True, exist_ok=True)
    safe_write.write_bytes(target, data)
    return target
