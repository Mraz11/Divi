# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Saving files so a half-written file never replaces a good one, and a file held by another
program gets a moment to be let go, then a message that says what to do.

Every file is written beside its final place under a ``.part`` name (keeping its extension, since
GDAL, Pillow and matplotlib choose the format from it) and then swapped in. Windows refuses to
replace or delete a file another program has open: QGIS showing a layer, a picture viewer,
Explorer's preview pane, or the antivirus scanning a file that was just written. The antivirus
lets go within a second or two, so the swap is tried again for a few seconds; a file that stays
held gives ``FileBusy``, whose message names the usual holders.
"""

from __future__ import annotations

import os
import shutil
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

WAIT_S = 6.0  # how long another program may hold a file before Dīvi gives up


class FileBusy(PermissionError):
    """A file stayed open in another program; the message says what to close."""

    def __init__(self, path: Path) -> None:
        super().__init__(
            13,
            f"{path.name} is open in another program (QGIS, a picture viewer, Explorer's preview "
            "pane or the antivirus), so it could not be saved. Close it there, then try again",
            str(path),
        )

    def __str__(self) -> str:
        return f"{self.strerror}. ({self.filename})"


def part_of(path: Path) -> Path:
    return path.with_name(f"{path.stem}.part{path.suffix}")


def patiently[T](action: Callable[[], T], path: Path, wait_s: float | None = None) -> T:
    """``action()``, tried again while Windows says the file is in use; then ``FileBusy``."""
    deadline, pause = time.monotonic() + (WAIT_S if wait_s is None else wait_s), 0.05
    while True:
        try:
            return action()
        except FileBusy:
            raise
        except PermissionError:
            if time.monotonic() >= deadline:
                raise FileBusy(path) from None
            time.sleep(pause)
            pause = min(pause * 2, 0.5)


def _drop(path: Path) -> None:
    with suppress(OSError):
        path.unlink(missing_ok=True)


MAPS = (".tif", ".tiff")


def swap_in(part: Path, path: Path, wait_s: float | None = None) -> Path:
    """Put the finished ``part`` in place of ``path``; the part is removed if that fails. A map's
    reduced copies (``<map>.ovr``, adapters/overviews.py) were made from the map it replaces:
    they go with it."""
    try:
        patiently(lambda: os.replace(part, path), path, wait_s)
    except BaseException:
        _drop(part)
        raise
    if path.suffix.lower() in MAPS:
        _drop(path.with_name(path.name + ".ovr"))
    return path


@contextmanager
def saving(path: Path, wait_s: float | None = None) -> Iterator[Path]:
    """``with saving(path) as part:`` write ``part`` completely; it then replaces ``path``.

    If writing fails the old file stays as it was and the part is removed.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    part = part_of(path)
    _drop(part)
    try:
        yield part
    except BaseException:
        _drop(part)
        raise
    swap_in(part, path, wait_s)


def write_text(path: Path, text: str, wait_s: float | None = None) -> Path:
    with saving(path, wait_s) as part:
        part.write_text(text, encoding="utf-8")
    return path


def write_bytes(path: Path, data: bytes) -> Path:
    with saving(path) as part:
        part.write_bytes(data)
    return path


def remove_tree(folder: Path) -> None:
    """Delete a folder and everything in it, waiting a moment for files another program holds."""

    def remove() -> None:
        if folder.exists():
            shutil.rmtree(folder)

    patiently(remove, folder)
