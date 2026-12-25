# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The files around the tiles of a BrODi export: the COCO datasets and the README."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from avispria.adapters.safe_write import saving
from avispria.core import labels as L
from avispria.core.version import __version__


def dataset(site: str) -> dict[str, Any]:
    return {
        "info": {
            "description": f"Dīvi training labels for BrODi: {site}",
            "version": str(L.FORMAT),
            "date_created": datetime.now(UTC).isoformat(timespec="seconds"),
            "divi": {"format": L.FORMAT, "made_with": f"Dīvi {__version__}"},
        },
        "licenses": [
            {"id": n, "name": text, "url": ""} for n, text in enumerate(L.LICENCES.values(), 1)
        ],
        "categories": L.categories(),
        "images": [],
        "annotations": [],
    }


def readme(out: Path, site: str, licence: str, tiles: dict[str, int],
            counts: dict[str, dict[str, int]], problems: Sequence[L.Problem]) -> None:  # fmt: skip
    lines = [
        f"Dīvi training labels for BrODi: {site}",
        "",
        f"Licence: {L.LICENCES[licence]}",
        "Tiles: " + ", ".join(f"{n} {s}" for s, n in tiles.items()),
        *(
            f"{name.capitalize()} outlines: "
            + (", ".join(f"{n} {src}" for src, n in sorted(found.items())) or "none")
            for name, found in counts.items()
        ),
        "",
        "Format: COCO JSON (train.json, val.json, test.json) with a 'divi' object on each image",
        "and annotation; heights in height/ (centimetres, 16-bit PNG), areas in semantic/",
        "(BrODi category ids, 0 = nothing said). See Dīvi's docs: field/brodi-labels.",
        *(["", "Checks:"] if problems else []),
        *(f"  {p.level}: {p.text}" for p in problems),
    ]
    with saving(out / "README.txt") as part:
        part.write_text("\n".join(lines) + "\n", encoding="utf-8")
