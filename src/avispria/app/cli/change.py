# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""``divi change``: what changed since an earlier flight (app/change_workflow.py)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from avispria.app.change_workflow import ChangeError, describe_change, save_change
from avispria.app.cli._base import app
from avispria.app.labels_sources import results_of


@app.command("change")
def change(
    maps: Annotated[
        Path, typer.Argument(exists=True, file_okay=False, help="Maps folder of this flight")
    ],
    earlier: Annotated[
        Path,
        typer.Argument(exists=True, file_okay=False, help="Maps folder of the earlier flight"),
    ],
) -> None:
    """Compare with an earlier flight over the same place: the two are lined up on roads and
    roofs, and only changes beyond the noise left there are counted."""
    try:
        found = save_change(results_of(maps), earlier)
    except ChangeError as exc:
        typer.echo(f"Not compared: {exc}", err=True)
        raise typer.Exit(1) from None
    for line in describe_change(found):
        typer.echo(line)
