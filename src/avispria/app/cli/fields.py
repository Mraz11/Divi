# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""``divi fields``: give a farm's fields, drawn by hand, and see what each holds
(app/fields_workflow.py)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from avispria.app.cli._base import app
from avispria.app.fields_workflow import (
    ANALYSIS_DIR,
    TABLE,
    FieldsError,
    forget_drawn,
    keep_drawn,
    save_fields,
)
from avispria.app.labels_sources import results_of
from avispria.app.reference_surface import BareSoilError, forget_reference, keep_reference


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
    bare_soil: Annotated[
        Path | None,
        typer.Option(
            exists=True,
            help="Surface model (dsm.tif) or maps folder of a flight before planting or after "
            "harvest: crop heights are measured from it",
        ),
    ] = None,
    forget_bare_soil: Annotated[
        bool, typer.Option("--forget-bare-soil", help="Forget the bare-soil surface")
    ] = False,
) -> None:
    """What each field of a farm holds: green crop, crop in flower, bare or ploughed, flooded,
    and the crop height. Draw the fields once (QGIS, Google Earth, a mouza map) and give them
    with --drawn. Crops are not told apart: colour alone cannot. A closed crop hides its soil:
    give a bare-soil surface (--bare-soil) for its true height."""
    results = results_of(maps)
    try:
        if bare_soil is not None:
            keep_reference(results, bare_soil)
            typer.echo("Bare-soil surface kept with the maps")
        elif forget_bare_soil:
            forget_reference(results)
        if drawn is not None:
            n = keep_drawn(results, drawn, replace=True)
            typer.echo(f"{n} field{'' if n == 1 else 's'} drawn by hand kept with the corrections")
        elif forget:
            forget_drawn(results)
        found = save_fields(results)
    except (FieldsError, BareSoilError) as exc:
        typer.secho(str(exc), fg=typer.colors.RED)
        raise typer.Exit(1) from exc
    reference = (found.get("crop_height_from") or {}).get("reference")
    if reference:
        lod = reference.get("lod_m")
        typer.echo(
            f"Bare soil: {reference['note']}"
            + ("" if lod is None else f"; heights under {lod:.2f} m are within the noise")
        )
    if found.get("note"):
        typer.echo(found["note"])
        return
    typer.secho(f"{found['fields']} fields, {found['fields_ha']:g} ha", bold=True)
    for state, count in sorted(found["states"].items(), key=lambda kv: -kv[1]):
        typer.echo(f"  {state}: {count}")
    typer.echo(f"Table: {results / ANALYSIS_DIR / TABLE}")
