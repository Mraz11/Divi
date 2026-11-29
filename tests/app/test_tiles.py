# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Map tiles drawn from a project's GeoTIFFs."""

from __future__ import annotations

import io
import math
import os
from pathlib import Path

import numpy as np
import pytest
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


def test_a_big_map_gets_overviews_and_opens_once_for_many_tiles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading

    import rasterio
    from rasterio.transform import from_origin

    from avispria.app import tiles

    ortho = tmp_path / "results" / "odm_orthophoto" / "odm_orthophoto.tif"
    ortho.parent.mkdir(parents=True)
    size = 2100
    data = np.zeros((4, size, size), np.uint8)
    data[1], data[3] = 160, 255  # green, and seen everywhere
    with rasterio.open(
        ortho, "w", driver="GTiff", height=size, width=size, count=4, dtype="uint8",
        crs="EPSG:32646", transform=from_origin(500_000.0, 2_660_000.0, 0.05, 0.05),
        tiled=True, compress="deflate",
    ) as dst:  # fmt: skip
        dst.write(data)
    opened: list[str] = []
    real = tiles._source
    monkeypatch.setattr(tiles, "_source", lambda p, i: opened.append(p.name) or real(p, i))
    store = TileStore()
    token = store.register(tmp_path)
    found: list[object] = []
    threads = [
        threading.Thread(target=lambda: found.append(store.source(token, "orthophoto")))
        for _ in range(6)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert opened == ["odm_orthophoto.tif"] and len({id(f) for f in found}) == 1
    assert (ortho.parent / "odm_orthophoto.tif.ovr").is_file()
    source = found[0]
    assert isinstance(source, tiles.Source)
    w, s, e, n = source.bounds_4326
    for z in (19, 21, 23):  # between the in-memory overview and the file's own detail
        tile = store.tile(token, "orthophoto", z, *_tile_of((w + e) / 2, (s + n) / 2, z))
        assert tile is not None and tile != EMPTY
        pixels = _png(tile)
        assert pixels[128, 128, 1] == 160 and pixels[128, 128, 3] == 255
    corner = tiles._corner(source, (0.0, 0.0, 1.0, 1.0), 1.0)  # far away
    assert corner is None
