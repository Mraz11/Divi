# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Two flights over the same place, for the change tests."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import rasterio

from avispria.app.surface_workflow import run_analysis
from avispria.core import landcover as lc
from forestscene import scene


def two_flights(tmp_path: Path) -> tuple[Path, Path]:
    """This flight, and an earlier one: the same maps, but a block 6 m lower then (it grew),
    the whole surface 0.3 m lower (the earlier flight's height error), and its colours duller
    (another day's light)."""
    root, _ = scene(tmp_path / "now")
    run_analysis(root, "forest")
    with rasterio.open(root / "analysis" / "landcover.tif", "r+") as dst:
        classes = dst.read(1)
        classes[:, :40] = lc.PAVED  # a road: ground to line the flights up on
        dst.write(classes, 1)
    earlier = tmp_path / "earlier" / "results"
    shutil.copytree(root, earlier)
    with rasterio.open(earlier / "odm_dem" / "dsm.tif", "r+") as dst:
        dsm = dst.read(1).astype("float32")
        rng = np.random.default_rng(4)
        dsm = dsm - 0.3 + rng.normal(0, 0.02, dsm.shape).astype("float32")
        dsm[100:140, 100:140] -= 6.0
        dst.write(dsm, 1)
    with rasterio.open(earlier / "odm_orthophoto" / "odm_orthophoto.tif", "r+") as dst:
        rgb = dst.read([1, 2, 3]).astype("float32")
        dst.write((rgb * 0.8).astype(dst.dtypes[0]), [1, 2, 3])  # a duller day
    return root, earlier.parent
