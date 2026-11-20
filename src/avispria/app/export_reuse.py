# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Exporting again without making every file again.

Each exported file is stamped with what it was made from: its source file's size and time, how
it is made (band, colours, compression) and the version of Dīvi. A file whose stamp has not
changed is kept as it is, so a second export takes seconds and QGIS can keep a file open that
did not change. Files the new export does not make any more are removed.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from avispria.adapters.safe_write import FileBusy, patiently
from avispria.app.export_rasters import COG_OPTIONS, BandSpec, ExportError
from avispria.core.version import __version__


def earlier_stamps(folder: Path, manifest: str) -> dict[str, str]:
    """Each file of the last export and the stamp of what it was made from."""
    try:
        record = json.loads((folder / manifest).read_text(encoding="utf-8"))
        if record.get("tool", {}).get("version") != __version__:
            return {}  # a newer Dīvi may write the files differently: make them again
        return {f["file"]: f["stamp"] for f in record.get("files", []) if f.get("stamp")}
    except (OSError, ValueError, AttributeError, TypeError, KeyError):
        return {}


def stamp_of(source: Path, job: Any) -> str:
    """What decides an exported file: its source (size and time) and how it is made."""
    info = source.stat()
    how = repr(job if isinstance(job, BandSpec) else job[1].name)
    text = f"{info.st_size}:{info.st_mtime_ns}:{how}:{sorted(COG_OPTIONS.items())}"
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def drop_stale(folder: Path, files: Iterable[str]) -> None:
    """Remove what an earlier export made that this one did not (with their QGIS styles)."""
    keep = set(files)
    keep |= {Path(f).with_suffix(".qml").as_posix() for f in keep}
    for path in sorted(folder.rglob("*"), reverse=True):
        rel = path.relative_to(folder).as_posix()
        try:
            if path.is_file() and rel not in keep:
                patiently(path.unlink, path)
            elif path.is_dir() and not any(path.iterdir()):
                path.rmdir()
        except FileBusy as exc:
            raise ExportError(
                f"{exc} Close the export's files in QGIS, then export again."
            ) from None
        except OSError:
            continue
