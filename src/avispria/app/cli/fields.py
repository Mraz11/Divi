# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""``divi fields``: give a farm's fields, drawn by hand, and see what each holds
(app/fields_workflow.py)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from avispria.adapters import safe_write
from avispria.app.cli._base import app
from avispria.app.fields_workflow import (
    ANALYSIS_DIR,
    TABLE,
    FieldsError,
    forget_drawn,
    keep_drawn,
    run_fields,
)
from avispria.app.labels_sources import results_of


@app.command("fields")
def fields(
    maps: Annotated[
        Path, typer.Argument(exists=True, file_okay=False, help="Maps folder (or its results)")
    ],
    drawn: Annotated[
        Path | None,
        typer.Option(
            exists=True,
            dir_okay=False,
            help="Fields drawn by hand (KML, KMZ, GeoJSON, shapefile): kept and used from now on",
        ),
    ] = None,
    forget: Annotated[
        bool, typer.Option("--forget", help="Forget the fields given before")
    ] = False,
) -> None:
    """What each field of a farm holds: green crop, crop in flower, bare or ploughed, flooded,
    and the crop height. Draw the fields once (QGIS, Google Earth, a mouza map) and give them
    with --drawn. Crops are not told apart: colour alone cannot."""
    results = results_of(maps)
    try:
        if drawn is not None:
            n = keep_drawn(results, drawn, replace=True)
            typer.echo(f"{n} field{'' if n == 1 else 's'} drawn by hand kept with the corrections")
        elif forget:
            forget_drawn(results)
        found = run_fields(results)
    except FieldsError as exc:
        typer.secho(str(exc), fg=typer.colors.RED)
        raise typer.Exit(1) from exc
    summary_path = results / ANALYSIS_DIR / "surface_summary.json"
    if summary_path.is_file():
        summary = json.loads(summary_path.read_text("utf-8"))
        summary["fields"] = found
        safe_write.write_text(summary_path, json.dumps(summary, indent=2))
    if found.get("note"):
        typer.echo(found["note"])
        return
    typer.secho(f"{found['fields']} fields, {found['fields_ha']:g} ha", bold=True)
    for state, count in sorted(found["states"].items(), key=lambda kv: -kv[1]):
        typer.echo(f"  {state}: {count}")
    typer.echo(f"Table: {results / ANALYSIS_DIR / TABLE}")
