# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reduced copies (overviews) of the big maps, so that they open quickly.

An orthophoto of a hundred hectares at 5 cm is hundreds of megabytes. Without overviews, every
zoomed-out view, every map in the app and the analysis read all of it to show a few thousand
pixels. OpenDroneMap can make overviews (``--build-overviews``) but by default does not. Dīvi
makes them once, after the maps are made (or the first time an older map is opened):

* beside the map, as ``<name>.tif.ovr``, so the map itself is never rewritten;
* through a second name for the same file (a hard link), then renamed into place: a stop half
  way leaves no broken overviews behind;
* halving the size at each level down to about 512 pixels, averaged (land cover classes: the
  nearest class, never a blend).

Overviews belong to the map they were made from. A map made again under the same name (an
analysis run again, land cover corrected, the maps cut, the engine making a step again) would
otherwise show the old map whenever it is seen zoomed out, and the report and the analyses that
read it at reduced size would use the old one too. So overviews older than their map are
removed (``forget``): when Dīvi saves a map (adapters/safe_write.py), after each engine run, and
before overviews are made or a map is read at reduced size.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from contextlib import suppress
from pathlib import Path

import rasterio
from rasterio.enums import Resampling

MIN_SIDE_PX = 2048  # smaller maps open quickly as they are
SMALLEST_PX = 512  # the coarsest overview is about this size
BIG_MAPS = (
    "odm_orthophoto/odm_orthophoto.tif",
    "odm_dem/dsm.tif",
    "odm_dem/dtm.tif",
)


MAP_FOLDERS = ("odm_orthophoto", "odm_dem", "analysis", "canopy")  # where maps with overviews are


def beside(path: Path) -> Path:
    """Where ``path``'s overviews are kept."""
    return path.with_name(path.name + ".ovr")


def stale(path: Path) -> bool:
    """Overviews beside ``path`` made from an earlier map of that name (or of no map any more)."""
    ovr = beside(path)
    try:
        made = ovr.stat().st_mtime
    except OSError:
        return False
    try:
        return made < path.stat().st_mtime
    except OSError:
        return True  # the map is gone


def forget(path: Path) -> bool:
    """Remove ``path``'s overviews if they belong to an earlier map; True if removed."""
    if not stale(path):
        return False
    with suppress(OSError):
        beside(path).unlink()
        return True
    return False


def forget_stale(results: Path, folders: Iterable[str] = MAP_FOLDERS) -> list[Path]:
    """Remove every overview in a results folder that belongs to an earlier map; the maps."""
    found = [o for d in folders for o in sorted((results / d).rglob("*.ovr"))]
    return [o.with_suffix("") for o in found if forget(o.with_suffix(""))]


def levels(width: int, height: int) -> list[int]:
    """Overview factors 2, 4, 8 ... until the longer side is about SMALLEST_PX."""
    out, factor = [], 2
    while max(width, height) / factor >= SMALLEST_PX:
        out.append(factor)
        factor *= 2
    return out


def needs_overviews(path: Path) -> bool:
    """A map big enough to be slow without overviews, and without them."""
    with rasterio.open(path) as src:
        return max(src.width, src.height) >= MIN_SIDE_PX and not src.overviews(1)


def build(path: Path, *, classes: bool = False) -> bool:
    """Make ``path``'s overviews beside it (``path.ovr``); True if they were made now."""
    forget(path)
    if not path.is_file() or not needs_overviews(path):
        return False
    final = beside(path)
    work = path.with_name(f".{path.stem}.building{path.suffix}")
    for leftover in (work, work.with_name(work.name + ".ovr")):
        with suppress(OSError):
            leftover.unlink()
    try:
        os.link(path, work)  # the same file under a second name
        target = work
    except OSError:  # a drive without hard links (FAT, exFAT): straight beside the map
        target = path
    try:
        with rasterio.open(target) as src:
            factors = levels(src.width, src.height)
            dtype = src.dtypes[0]
        if not factors:
            return False
        settings = {
            "TIFF_USE_OVR": True,  # beside the map, never inside it
            "COMPRESS_OVERVIEW": "DEFLATE",
            "PREDICTOR_OVERVIEW": 3 if dtype.startswith("float") else 2,
            "BIGTIFF_OVERVIEW": "IF_SAFER",
            "GDAL_TIFF_OVR_BLOCKSIZE": 512,
        }
        method = Resampling.nearest if classes else Resampling.average
        with rasterio.Env(**settings), rasterio.open(target, "r+") as dst:
            dst.build_overviews(factors, method)
        if target == work:
            os.replace(work.with_name(work.name + ".ovr"), final)
        os.utime(final)  # made now: newer than the map it was made from
        return True
    except (OSError, rasterio.errors.RasterioError):
        with suppress(OSError):
            work.with_name(work.name + ".ovr").unlink()
        raise
    finally:
        if target == work:
            with suppress(OSError):
                work.unlink()


def prepare(results: Path) -> list[Path]:
    """Overviews for the big maps of a results folder that have none; the maps done now. A map
    that cannot be done is left as it is (it still opens, only slowly)."""
    forget_stale(results)
    done = []
    for rel in BIG_MAPS:
        path = results / rel
        with suppress(OSError, rasterio.errors.RasterioError):
            if build(path):
                done.append(path)
    return done
