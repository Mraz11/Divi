# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reduced copies of the big maps, made once beside them, so that they open quickly."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from avispria.adapters import overviews


def _map(path: Path, size: int, *, dtype: str = "uint8", count: int = 4) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (np.arange(size * size).reshape(size, size) % 251).astype(dtype)
    with rasterio.open(
        path, "w", driver="GTiff", height=size, width=size, count=count, dtype=dtype,
        crs="EPSG:32646", transform=from_origin(500_000.0, 2_660_000.0, 0.05, 0.05),
        tiled=True, compress="deflate",
    ) as dst:  # fmt: skip
        for band in range(1, count + 1):
            dst.write(data, band)
    return path


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_overviews_are_made_once_beside_the_map_which_stays_as_it_was(tmp_path: Path) -> None:
    ortho = _map(tmp_path / "results" / "odm_orthophoto" / "odm_orthophoto.tif", 2100)
    before, stamp = _digest(ortho), ortho.stat().st_mtime_ns
    assert overviews.needs_overviews(ortho)
    assert overviews.build(ortho) is True
    assert (ortho.parent / "odm_orthophoto.tif.ovr").is_file()
    assert _digest(ortho) == before and ortho.stat().st_mtime_ns == stamp
    assert sorted(p.name for p in ortho.parent.iterdir()) == [
        "odm_orthophoto.tif",
        "odm_orthophoto.tif.ovr",
    ]  # nothing left behind
    with rasterio.open(ortho) as src:
        assert src.overviews(1) == [2, 4]
        small = src.read(1, out_shape=(525, 525))
        assert small.shape == (525, 525)
    assert overviews.build(ortho) is False  # already there
    assert not overviews.needs_overviews(ortho)


def test_small_maps_and_missing_ones_are_left_alone(tmp_path: Path) -> None:
    small = _map(tmp_path / "small.tif", 600)
    assert not overviews.needs_overviews(small) and overviews.build(small) is False
    assert overviews.build(tmp_path / "none.tif") is False
    assert overviews.levels(4000, 3000) == [2, 4]
    assert overviews.levels(100, 100) == []


def test_every_big_map_of_a_results_folder(tmp_path: Path) -> None:
    results = tmp_path / "results"
    _map(results / "odm_orthophoto" / "odm_orthophoto.tif", 2100)
    _map(results / "odm_dem" / "dsm.tif", 2100, dtype="float32", count=1)
    (results / "odm_dem" / "dtm.tif").write_bytes(b"not a map")  # cannot be read: left alone
    done = overviews.prepare(results)
    assert [p.name for p in done] == ["odm_orthophoto.tif", "dsm.tif"]
    assert overviews.prepare(results) == []


def test_without_hard_links_the_overviews_go_straight_beside_the_map(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_links(*_: object) -> None:
        raise OSError("exFAT has no hard links")

    monkeypatch.setattr(os, "link", no_links)
    ortho = _map(tmp_path / "o.tif", 2100, count=3)
    assert overviews.build(ortho, classes=True)
    assert (tmp_path / "o.tif.ovr").is_file()


def test_a_failure_leaves_no_half_made_overviews(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ortho = _map(tmp_path / "o.tif", 2100)

    def broken(*_: object, **__: object) -> None:
        raise rasterio.errors.RasterioIOError("disk full")

    monkeypatch.setattr(rasterio.io.DatasetWriter, "build_overviews", broken)
    with pytest.raises(rasterio.errors.RasterioIOError):
        overviews.build(ortho)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["o.tif"]


def test_overviews_of_an_earlier_map_are_not_shown(tmp_path: Path) -> None:
    """A map made again under the same name (an analysis run again, the maps cut) loses the
    reduced copies of the old one, which would show it whenever it is seen zoomed out."""
    results = tmp_path / "results"
    cover = _map(results / "analysis" / "landcover.tif", 2400, count=1)
    assert overviews.build(cover, classes=True)
    assert not overviews.stale(cover) and not overviews.forget(cover)
    later = cover.stat().st_mtime + 60
    os.utime(cover, (later, later))  # the analysis wrote the map again
    assert overviews.stale(cover)
    assert overviews.forget_stale(results) == [cover]
    assert not overviews.beside(cover).exists()
    assert overviews.build(cover, classes=True)  # made again, for the new map
    with rasterio.open(cover) as src:
        assert src.overviews(1)
    # left behind by a map that is gone; and one made again behind Dīvi's back
    orphan = results / "odm_dem" / "dtm.tif.ovr"
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"x")
    os.utime(cover, (later + 60, later + 60))
    assert overviews.forget_stale(results) == [results / "odm_dem" / "dtm.tif",
                                               results / "analysis" / "landcover.tif"]  # fmt: skip
    assert not overviews.forget(results / "nothing.tif")


def test_a_map_saved_again_drops_its_old_overviews(tmp_path: Path) -> None:
    from avispria.adapters.safe_write import saving

    chm = _map(tmp_path / "chm.tif", 2400, count=1)
    assert overviews.build(chm)
    with saving(chm) as part:
        part.write_bytes(chm.read_bytes())
    assert not overviews.beside(chm).exists()
    note = tmp_path / "notes.txt"
    overviews.beside(note).write_bytes(b"x")
    with saving(note) as part:
        part.write_text("y", encoding="utf-8")
    assert overviews.beside(note).exists()  # only maps have reduced copies
