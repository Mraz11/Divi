# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Map tiles drawn from a project's GeoTIFFs."""

from __future__ import annotations

import io
import math
import os
from pathlib import Path

import numpy as np
from PIL import Image

from avispria.app.inventory_workflow import TreeInputs
from avispria.app.surface_workflow import run_analysis
from avispria.app.tiles import EMPTY, TileStore, lut, tile_bounds
from forestscene import scene


def _tile_of(lon: float, lat: float, z: int) -> tuple[int, int]:
    n = 2**z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def _png(data: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGBA"))


def test_tiles_are_drawn_from_the_files_and_only_for_known_folders(tmp_path: Path) -> None:
    results, _ = scene(tmp_path)
    run_analysis(results, "forest", trees=TreeInputs(off=("heat",)))
    store = TileStore(max_tiles=50)
    token = store.register(results.parent)
    assert store.register(results.parent) == token  # the same folder, the same token
    source = store.source(token, "landcover")
    assert source is not None
    w, s, e, n = source.bounds_4326
    middle = ((w + e) / 2, (s + n) / 2)
    for z in (16, 21):  # zoomed out (from the overview) and in (from the file)
        x, y = _tile_of(*middle, z)
        tile = store.tile(token, "landcover", z, x, y)
        assert tile is not None and tile != EMPTY
        pixels = _png(tile)
        assert pixels.shape == (256, 256, 4) and pixels[..., 3].max() == 255
    ortho = store.tile(token, "orthophoto", 18, *_tile_of(*middle, 18))
    assert ortho is not None and _png(ortho)[..., :3].max() > 0
    chm = store.source(token, "chm")
    assert chm is not None and chm.high > chm.low
    assert store.tile(token, "chm", 18, *_tile_of(*middle, 18)) != EMPTY
    assert store.tile(token, "landcover", 18, 0, 0) == EMPTY  # far away: nothing to draw
    assert store.tile("unknown", "landcover", 18, 0, 0) is None
    assert store.tile(token, "no such layer", 18, 0, 0) is None
    assert store.tile(token, "landcover", 30, 0, 0) is None  # not a tile


def test_a_changed_file_is_read_again(tmp_path: Path) -> None:
    results, _ = scene(tmp_path)
    store = TileStore()
    token = store.register(results.parent)
    first = store.source(token, "dsm")
    path = results / "odm_dem" / "dsm.tif"
    later = path.stat().st_mtime_ns + 10**9
    os.utime(path, ns=(later, later))
    second = store.source(token, "dsm")
    assert first is not None and second is not None and second is not first
    assert len([k for k in store.sources if k[1] == "dsm"]) == 1


def test_tile_geometry_and_colour_ramps() -> None:
    west, south, east, north = tile_bounds(0, 0, 0)
    assert west == -east and south == -north and math.isclose(east, 20037508.34, rel_tol=1e-6)
    ramp = lut("greens")
    assert ramp.shape == (256, 3) and tuple(ramp[0]) == (247, 252, 245)
    assert tuple(lut("no such ramp")[255]) == (255, 255, 255)  # falls back to grey
