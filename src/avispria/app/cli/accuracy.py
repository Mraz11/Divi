# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""``divi accuracy``: the maps against checkpoints measured on the ground
(app/accuracy_workflow.py)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from avispria.app.accuracy_workflow import AccuracyError, describe_accuracy, save_accuracy
from avispria.app.cli._base import app
from avispria.app.labels_sources import results_of


@app.command("accuracy")
def accuracy(
    maps: Annotated[Path, typer.Argument(exists=True, file_okay=False, help="Maps folder")],
    points: Annotated[
        Path,
        typer.Argument(
            exists=True,
            dir_okay=False,
            help="CSV of checkpoints: name, latitude, longitude, height (map_lat, map_lon "
            "where the target was read off the orthophoto)",
        ),
    ],
) -> None:
    """How far the maps are from points measured on the ground (RMSE, as ASPRS and NSSDA ask)."""
    try:
        found = save_accuracy(results_of(maps), points)
    except AccuracyError as exc:
        typer.echo(f"Not checked: {exc}", err=True)
        raise typer.Exit(1) from None
    for line in describe_accuracy(found):
        typer.echo(line)
