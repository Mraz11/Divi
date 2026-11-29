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
"""

from __future__ import annotations

import os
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
    if not path.is_file() or not needs_overviews(path):
        return False
    final = path.with_name(path.name + ".ovr")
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
    done = []
    for rel in BIG_MAPS:
        path = results / rel
        with suppress(OSError, rasterio.errors.RasterioError):
            if build(path):
                done.append(path)
    return done
