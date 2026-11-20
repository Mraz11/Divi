# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Saving: a half-written file never replaces a good one; a held file is waited for, then named."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from avispria.adapters import safe_write
from avispria.adapters.safe_write import FileBusy, part_of, remove_tree, saving


def test_a_file_is_written_beside_and_swapped_in(tmp_path: Path) -> None:
    target = tmp_path / "out" / "landcover.tif"
    with saving(target) as part:
        assert part == target.parent / "landcover.part.tif"  # the extension stays: GDAL needs it
        part.write_bytes(b"new")
        assert not target.exists()
    assert target.read_bytes() == b"new" and not part.exists()


def test_a_failed_write_leaves_the_old_file_and_no_part(tmp_path: Path) -> None:
    target = tmp_path / "summary.json"
    target.write_text("old", encoding="utf-8")
    with pytest.raises(RuntimeError), saving(target) as part:
        part.write_text("half", encoding="utf-8")
        raise RuntimeError("the analysis failed half way")
    assert target.read_text(encoding="utf-8") == "old"
    assert not part_of(target).exists()


def test_a_file_held_for_a_moment_is_waited_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The antivirus scanning a new file lets go within a second or two."""
    real, refused = os.replace, []

    def held_twice(src: str, dst: str) -> None:
        if len(refused) < 2:
            refused.append(dst)
            raise PermissionError(32, "being used by another process", dst)
        real(src, dst)

    monkeypatch.setattr(safe_write.os, "replace", held_twice)
    target = safe_write.write_text(tmp_path / "trees.csv", "id\n1\n")
    assert target.read_text(encoding="utf-8") == "id\n1\n" and len(refused) == 2


def test_a_file_that_stays_open_is_named_with_what_to_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def held(src: str, dst: str) -> None:
        raise PermissionError(32, "being used by another process", dst)

    monkeypatch.setattr(safe_write.os, "replace", held)
    target = tmp_path / "heat_index.tif"
    target.write_bytes(b"old")
    with pytest.raises(FileBusy) as caught:
        safe_write.write_text(target, "new", wait_s=0.2)
    assert "heat_index.tif is open in another program (QGIS" in str(caught.value)
    assert isinstance(caught.value, PermissionError)
    assert target.read_bytes() == b"old" and not part_of(target).exists()


def test_a_folder_is_removed_once_its_files_are_let_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "export"
    (folder / "bands").mkdir(parents=True)
    (folder / "bands" / "red.tif").write_bytes(b"x")
    real, refused = safe_write.shutil.rmtree, []

    def held_once(path: Path) -> None:
        if not refused:
            refused.append(path)
            raise PermissionError(32, "in use", str(path))
        real(path)

    monkeypatch.setattr(safe_write.shutil, "rmtree", held_once)
    remove_tree(folder)
    assert not folder.exists() and refused
    remove_tree(folder)  # already gone: nothing to do
