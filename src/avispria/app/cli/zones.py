# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""``divi zones``: give a town's zones, drawn by hand, and see what each holds
(app/zones_workflow.py)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from avispria.adapters import safe_write
from avispria.app.cli._base import app
from avispria.app.labels_sources import results_of
from avispria.app.zones_workflow import (
    ANALYSIS_DIR,
    TABLE,
    ZonesError,
    forget_drawn,
    keep_drawn,
    run_zones,
)


@app.command("zones")
def zones(
    maps: Annotated[
        Path, typer.Argument(exists=True, file_okay=False, help="Maps folder (or its results)")
    ],
    drawn: Annotated[
        Path | None,
        typer.Option(
            exists=True,
            dir_okay=False,
            help="Zones drawn by hand (KML, KMZ, GeoJSON, shapefile): kept and used from now on",
        ),
    ] = None,
    forget: Annotated[bool, typer.Option("--forget", help="Forget the zones given before")] = False,
) -> None:
    """A town zone by zone (wards, campus blocks): tree canopy, green, sealed surface,
    buildings and their height, and the 30 % canopy rule, for each zone and the whole map."""
    results = results_of(maps)
    try:
        if drawn is not None:
            n = keep_drawn(results, drawn, replace=True)
            typer.echo(f"{n} zone{'' if n == 1 else 's'} drawn by hand kept with the corrections")
        elif forget:
            forget_drawn(results)
        found = run_zones(results)
    except ZonesError as exc:
        typer.secho(str(exc), fg=typer.colors.RED)
        raise typer.Exit(1) from exc
    summary_path = results / ANALYSIS_DIR / "surface_summary.json"
    if summary_path.is_file():
        summary = json.loads(summary_path.read_text("utf-8"))
        summary["zones"] = found
        safe_write.write_text(summary_path, json.dumps(summary, indent=2))
    town = found.get("town") or {}
    typer.echo(f"The whole map: tree canopy {town.get('canopy_pct', 0):g}%, sealed "
               f"{town.get('sealed_pct', 0):g}%, green {town.get('green_pct', 0):g}%")  # fmt: skip
    if found.get("note"):
        typer.echo(found["note"])
        return
    typer.secho(
        f"{found['zones']} zones, {found['zones_ha']:g} ha; {found['meeting_30']} with 30 % "
        "tree canopy or more",
        bold=True,
    )
    typer.echo(f"Table: {results / ANALYSIS_DIR / TABLE}")
