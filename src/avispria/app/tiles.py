# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Map tiles drawn from a project's GeoTIFFs, for the maps on the Analyse screens.

Standard web map tiles (256 px, Web Mercator, z/x/y). Each raster is first read once at about
2048 px on its long side; tiles for a zoomed-out view are cut from that, and only a view
finer than it reads the file itself: just that corner, at about the tile's detail. A big map
gets reduced copies (overviews, adapters/overviews.py) the first time it is opened, so both
reads take a fraction of a second instead of reading hundreds of megabytes. A map is opened by
one request at a time; the others wait for it. Land cover keeps its class
colours; heights, indices and heat use the same colour ramps as the exported QGIS styles,
stretched over the 2nd to 98th percentile. Drawn tiles are kept in memory.

Nothing here is reachable by a path: a folder is registered and gets a random token, and only
its known layers can be drawn.
"""

from __future__ import annotations

import io
import math
import secrets
import threading
from collections import OrderedDict
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.transform import Affine, from_bounds
from rasterio.warp import reproject, transform_bounds
from rasterio.windows import Window, WindowError
from rasterio.windows import from_bounds as window_from_bounds

from avispria.adapters import overviews
from avispria.app.figure import LayerInfo, layers
from avispria.core.landcover import CLASSES, NO_DATA
from avispria.core.qml import RAMPS

SIZE = 256
EARTH = 2 * math.pi * 6378137.0
OVERVIEW_PX = 2048
MERCATOR = CRS.from_epsg(3857)
_LOCK = threading.Lock()


def _empty() -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0)).save(out, format="PNG")
    return out.getvalue()


EMPTY = _empty()


def tile_bounds(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """(west, south, east, north) of a tile, in Web Mercator metres."""
    size = EARTH / 2**z
    west = -EARTH / 2 + x * size
    north = EARTH / 2 - y * size
    return west, north - size, west + size, north


def lut(ramp: str) -> np.ndarray:
    """256 RGB colours along a named ramp."""
    stops = RAMPS.get(ramp, RAMPS["grey"])
    at = np.array([t for t, _ in stops])
    rgb = np.array([[int(c[i : i + 2], 16) for i in (1, 3, 5)] for _, c in stops], dtype=float)
    t = np.linspace(0, 1, 256)
    return np.stack([np.interp(t, at, rgb[:, k]) for k in range(3)], axis=-1).astype(np.uint8)


CLASS_LUT = np.zeros((256, 4), dtype=np.uint8)
for _code, (_name, _rgb) in CLASSES.items():
    CLASS_LUT[_code] = (*_rgb, 0 if _code == NO_DATA else 255)  # no data: see-through


@dataclass
class Source:
    """One raster, ready to be cut into tiles."""

    path: Path
    info: LayerInfo
    crs: CRS
    data: np.ndarray  # bands x rows x cols, the overview; NaN = no data (not for rgb)
    transform: Affine
    full_res_m: float  # the file's own cell size
    low: float = 0.0
    high: float = 1.0
    bounds_4326: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)  # w, s, e, n


def _source(path: Path, info: LayerInfo) -> Source:
    with rasterio.open(path) as src:
        if src.crs is None:
            raise ValueError(f"{path.name} has no coordinate system")
        scale = max(1.0, max(src.width, src.height) / OVERVIEW_PX)
        shape = (max(1, round(src.height / scale)), max(1, round(src.width / scale)))
        transform = src.transform * Affine.scale(src.width / shape[1], src.height / shape[0])
        if info.kind == "rgb":
            bands = [1, 2, 3, 4] if src.count >= 4 else ([1, 2, 3] if src.count >= 3 else [1] * 3)
            data = src.read(bands, out_shape=(len(bands), *shape), resampling=Resampling.average)
            data = data.astype(np.float32)
            if len(bands) == 3:
                data = np.concatenate([data, np.full((1, *shape), 255.0, dtype=np.float32)])
        else:
            method = Resampling.nearest if info.kind == "classes" else Resampling.average
            band = src.read(1, out_shape=shape, resampling=method, masked=True)
            data = band.astype(np.float32).filled(np.nan)[None]
        found = Source(path, info, src.crs, data, transform, abs(src.res[0]))
        found.bounds_4326 = transform_bounds(src.crs, "EPSG:4326", *src.bounds)
    if info.kind == "continuous":
        values = data[0][np.isfinite(data[0])]
        if values.size:
            found.low, found.high = (float(v) for v in np.percentile(values, info.stretch))
            found.high = max(found.high, found.low + 1e-6)
    return found


def _paint(source: Source, values: np.ndarray) -> np.ndarray:
    """RGBA uint8 (rows x cols x 4) from the warped bands."""
    kind = source.info.kind
    if kind == "rgb":
        rgba = np.nan_to_num(np.moveaxis(values, 0, -1), nan=0.0)
        return np.clip(rgba, 0, 255).astype(np.uint8)
    band = values[0]
    if kind == "classes":
        codes = np.nan_to_num(band, nan=0.0).astype(np.uint8)
        return CLASS_LUT[codes]
    t = (band - source.low) / (source.high - source.low)
    index = np.clip(np.nan_to_num(t, nan=0.0) * 255, 0, 255).astype(np.uint8)
    rgba = np.zeros((*band.shape, 4), dtype=np.uint8)
    rgba[..., :3] = lut(source.info.ramp)[index]
    rgba[..., 3] = np.where(np.isfinite(band), 255, 0)
    return rgba


def _corner(
    source: Source, bounds: tuple[float, float, float, float], tile_m: float
) -> tuple[np.ndarray, Affine] | None:
    """The part of the file under a tile (Web Mercator ``bounds``), read at about twice the
    tile's detail: GDAL then reads a reduced copy (overview) where the file has one, not every
    pixel of the corner. None where the tile misses the file."""
    kind = source.info.kind
    with rasterio.open(source.path) as src:
        left, bottom, right, top = transform_bounds(MERCATOR, src.crs, *bounds)
        pad = (right - left) * 0.1
        whole = Window(0, 0, src.width, src.height)
        try:
            window = window_from_bounds(
                left - pad, bottom - pad, right + pad, top + pad, src.transform
            ).intersection(whole)
        except WindowError:
            return None
        window = window.round_offsets().round_lengths()
        if window.width < 1 or window.height < 1:
            return None
        factor = max(1.0, tile_m / source.full_res_m / 2)
        shape = (max(1, round(window.height / factor)), max(1, round(window.width / factor)))
        method = Resampling.nearest if kind == "classes" else Resampling.average
        if kind == "rgb":
            bands = [1, 2, 3, 4] if src.count >= 4 else ([1, 2, 3] if src.count >= 3 else [1] * 3)
        else:
            bands = [1]
        data = src.read(bands, window=window, out_shape=(len(bands), *shape), resampling=method)
        data = data.astype(np.float32)
        if kind != "rgb" and src.nodata is not None:
            data[data == src.nodata] = np.nan
        transform = src.window_transform(window) * Affine.scale(
            window.width / shape[1], window.height / shape[0]
        )
    if kind == "rgb" and len(bands) == 3:
        data = np.concatenate([data, np.full((1, *shape), 255.0, dtype=np.float32)])
    return data, transform


def render(source: Source, z: int, x: int, y: int) -> bytes:
    """One tile as PNG; an empty one outside the raster."""
    west, south, east, north = tile_bounds(z, x, y)
    w4, s4, e4, n4 = source.bounds_4326
    tw, ts, te, tn = transform_bounds(MERCATOR, "EPSG:4326", west, south, east, north)
    if te < w4 or tw > e4 or tn < s4 or ts > n4:
        return EMPTY
    dst = from_bounds(west, south, east, north, SIZE, SIZE)
    bands = source.data.shape[0]
    out = np.full((bands, SIZE, SIZE), np.nan, dtype=np.float32)
    method = Resampling.nearest if source.info.kind == "classes" else Resampling.bilinear
    tile_m = (east - west) / SIZE * math.cos(math.radians((n4 + s4) / 2))
    overview_m = abs(source.transform.a)
    if tile_m >= overview_m * 0.75:  # zoomed out: the overview has enough detail
        reproject(
            source=source.data,
            destination=out,
            src_transform=source.transform,
            src_crs=source.crs,
            src_nodata=np.nan,
            dst_transform=dst,
            dst_crs=MERCATOR,
            dst_nodata=np.nan,
            resampling=method,
        )
    else:  # zoomed in: read just this corner of the file, at about the tile's detail
        corner = _corner(source, (west, south, east, north), tile_m)
        if corner is None:
            return EMPTY
        data, transform = corner
        reproject(
            source=data,
            destination=out,
            src_transform=transform,
            src_crs=source.crs,
            src_nodata=np.nan,
            dst_transform=dst,
            dst_crs=MERCATOR,
            dst_nodata=np.nan,
            resampling=method,
        )
        if source.info.kind == "rgb":
            out[3] = np.where(np.isnan(out[0]), 0.0, out[3])
    buffer = io.BytesIO()
    Image.fromarray(_paint(source, out), "RGBA").save(buffer, format="PNG", compress_level=1)
    return buffer.getvalue()


class TileStore:
    """Registered folders, their opened layers and the tiles already drawn."""

    def __init__(self, max_tiles: int = 1200) -> None:
        self.folders: dict[str, Path] = {}
        self.sources: dict[tuple[str, str, int], Source] = {}
        self.opening: dict[tuple[str, str, int], threading.Lock] = {}  # maps being opened
        self.tiles: OrderedDict[tuple[object, ...], bytes] = OrderedDict()
        self.max_tiles = max_tiles

    def register(self, folder: Path) -> str:
        """A token for the maps in ``folder`` (the one with ``results``): the same one each time."""
        with _LOCK:
            for token, known in self.folders.items():
                if known == folder:
                    return token
            token = secrets.token_urlsafe(12)
            self.folders[token] = folder
            return token

    def source(self, token: str, layer: str) -> Source | None:
        folder = self.folders.get(token)
        if folder is None:
            return None
        found = layers(folder / "results")
        info = found.get(layer)
        if info is None:
            return None
        path = folder / "results" / info.source
        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            return None
        key = (token, layer, stamp)
        with _LOCK:
            if key in self.sources:
                return self.sources[key]
            opening = self.opening.setdefault(key, threading.Lock())
        # a map opens once: the browser asks for a dozen tiles at once, and each would otherwise
        # read the whole file on its own
        with opening:
            with _LOCK:
                if key in self.sources:
                    return self.sources[key]
            with suppress(OSError, rasterio.errors.RasterioError):
                overviews.build(path, classes=info.kind == "classes")  # once per map, ever
            made = _source(path, info)
            with _LOCK:
                for old in [k for k in self.sources if k[:2] == (token, layer)]:
                    del self.sources[old]  # the file changed: forget the old one
                self.sources[key] = made
                self.opening.pop(key, None)
        return made

    def tile(self, token: str, layer: str, z: int, x: int, y: int) -> bytes | None:
        """The PNG, or None for an unknown folder or layer."""
        if not (0 <= z <= 24 and 0 <= x < 2**z and 0 <= y < 2**z):
            return None
        try:
            source = self.source(token, layer)
        except (OSError, ValueError, rasterio.errors.RasterioError):
            return None
        if source is None:
            return None
        key = (token, layer, source.path.stat().st_mtime_ns, z, x, y)
        with _LOCK:
            if key in self.tiles:
                self.tiles.move_to_end(key)
                return self.tiles[key]
        png = render(source, z, x, y)
        with _LOCK:
            self.tiles[key] = png
            while len(self.tiles) > self.max_tiles:
                self.tiles.popitem(last=False)
        return png


STORE = TileStore()
