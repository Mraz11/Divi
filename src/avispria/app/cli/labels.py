# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""``divi labels``: training data for BrODi from a project's maps (app/labels_export.py), and
the scores of Dīvi's automatic analysis in the areas checked by hand (app/labels_score.py)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from avispria.adapters.area_file import AreaFileError
from avispria.app.checked_areas import CHECKED, checked_file, forget_checked, keep_checked
from avispria.app.cli._base import app
from avispria.app.labels_export import LABELS_DIR, LabelsError, export_labels
from avispria.app.labels_score import SCORES_JSON, ScoreError, score_rules
from avispria.app.labels_sources import results_of
from avispria.app.training_sources import SourcesError, check_sources
from avispria.core import labels as L
from avispria.core.data_licences import ALLOWED, CHECK, REFUSED
from avispria.core.scores import as_markdown

labels = typer.Typer(
    help="Training data for BrODi, Dīvi's own model: tiles and labels as COCO JSON.",
    no_args_is_help=True,
)
app.add_typer(labels, name="labels")


def _fail(message: str) -> typer.Exit:
    typer.secho(message, fg=typer.colors.RED)
    return typer.Exit(1)


def _print(problems: list[L.Problem]) -> None:
    for p in problems:
        colour = typer.colors.RED if p.level == "error" else typer.colors.YELLOW
        typer.secho(f"  {p.level}: {p.text}", fg=colour)


@labels.command("export")
def export(
    maps: Annotated[
        Path, typer.Argument(exists=True, file_okay=False, help="Maps folder (or its results)")
    ],
    out: Annotated[
        Path | None, typer.Option(help=f"Folder for the labels (default: <maps>/{LABELS_DIR})")
    ] = None,
    site: Annotated[str | None, typer.Option(help="Site name in the tile names")] = None,
    licence: Annotated[
        str, typer.Option(help=f"Who may use the tiles: {', '.join(L.LICENCES)}")
    ] = "private",
    reference: Annotated[
        Path | None,
        typer.Option(
            exists=True,
            dir_okay=False,
            help="The areas you checked in full by hand (KML, KMZ, shapefile, GeoJSON): "
            "the test set, never trained on; default: the ones kept with the maps",
        ),
    ] = None,
) -> None:
    """Cut the maps into 10 cm tiles with their trees, buildings and areas as COCO JSON."""
    results = results_of(maps)
    folder = results.parent
    target = out or folder / LABELS_DIR
    try:
        done = export_labels(
            results,
            target,
            site=site or folder.name,
            licence=licence,
            reference=reference,
            progress=lambda text: typer.echo(f"  {text}"),
        )
    except (LabelsError, AreaFileError) as exc:
        raise _fail(str(exc)) from exc
    typer.secho(f"Training data in {done.out}", bold=True)
    typer.echo("  tiles: " + ", ".join(f"{n} {s}" for s, n in done.tiles.items()))
    for name, found in done.things.items():
        said = ", ".join(f"{n} {src}" for src, n in sorted(found.items())) or "none"
        typer.echo(f"  {name} outlines: {said}")
    _print(done.problems)


@labels.command("areas")
def areas(
    maps: Annotated[
        Path, typer.Argument(exists=True, file_okay=False, help="Maps folder (or its results)")
    ],
    blocks: Annotated[
        Path | None,
        typer.Argument(
            exists=True, dir_okay=False, help="The blocks you check in full (KML, KMZ, ...)"
        ),
    ] = None,
    forget: Annotated[bool, typer.Option("--forget", help="Forget the kept blocks")] = False,
) -> None:
    """Keep the blocks you check in full with the maps: shown on the editor maps, and used by
    the export of training data and by the score."""
    results = results_of(maps)
    if forget:
        forget_checked(results)
        typer.echo("The checked areas are forgotten.")
        return
    if blocks is None:
        kept = checked_file(results)
        raise _fail(f"checked areas kept: {kept}" if kept else "no checked areas kept: give a file")
    try:
        count = keep_checked(results, blocks)
    except AreaFileError as exc:
        raise _fail(str(exc)) from exc
    typer.echo(f"{count} checked areas kept with the maps ({results / CHECKED}).")


@labels.command("check")
def check(
    folder: Annotated[Path, typer.Argument(exists=True, file_okay=False, help="Labels folder")],
) -> None:
    """Check a labels folder: categories, licences, splits, outlines within their tiles."""
    found = {}
    for split in L.SPLITS:
        path = folder / f"{split}.json"
        if path.is_file():
            try:
                found[split] = json.loads(path.read_text(encoding="utf-8"))
            except ValueError as exc:
                raise _fail(f"{path.name} could not be read: {exc}") from exc
    if not found:
        raise _fail(f"no train.json, val.json or test.json in {folder}")
    problems = L.check(found)
    errors = [p for p in problems if p.level == "error"]
    typer.secho("Labels: " + ("not usable" if errors else "usable"), bold=True)
    _print(problems)
    if errors:
        raise typer.Exit(1)


@labels.command("score")
def score(
    maps: Annotated[
        Path, typer.Argument(exists=True, file_okay=False, help="Maps folder (or its results)")
    ],
    reference: Annotated[
        Path | None,
        typer.Option(
            exists=True,
            dir_okay=False,
            help="The areas you checked in full by hand (KML, KMZ, shapefile, GeoJSON); "
            "default: the ones kept with the maps (divi labels areas)",
        ),
    ] = None,
    crowns: Annotated[
        Path | None,
        typer.Option(
            exists=True,
            dir_okay=False,
            help="Crowns you drew by hand, every one inside the checked areas (to score outlines)",
        ),
    ] = None,
    out: Annotated[
        Path | None, typer.Option(help=f"Folder for the scores (default: <maps>/{LABELS_DIR})")
    ] = None,
) -> None:
    """Score Dīvi's automatic analysis in the areas you checked by hand: the baseline BrODi
    must beat, and the accuracy of these maps."""
    results = results_of(maps)
    target = out or results.parent / LABELS_DIR
    try:
        done = score_rules(results, target, reference=reference, crowns=crowns)
    except (ScoreError, AreaFileError) as exc:
        raise _fail(str(exc)) from exc
    typer.echo(as_markdown(done.scores))
    _print(done.problems)
    typer.secho(f"Scores in {target / SCORES_JSON}", bold=True)


@labels.command("sources")
def sources(
    paths: Annotated[
        list[Path],
        typer.Argument(
            exists=True,
            help="A CSV of sources (source, licence, items, credit) and/or folders holding "
            "Dīvi label exports",
        ),
    ],
    credits: Annotated[
        Path | None, typer.Option(help="Write the credits the licences ask for (Markdown)")
    ] = None,
) -> None:
    """Check that every source of a training set allows commercial use (BrODi's larger sizes
    are paid): attribution licences pass, share-alike ones need a lawyer, non-commercial and
    private ones are refused. Not legal advice."""
    try:
        verdicts = check_sources(paths, credits)
    except (SourcesError, OSError, ValueError) as exc:
        raise _fail(f"Not checked: {exc}") from exc
    colours = {ALLOWED: typer.colors.GREEN, CHECK: typer.colors.YELLOW, REFUSED: typer.colors.RED}
    for v in verdicts:
        items = f" ({v.source.items} items)" if v.source.items else ""
        typer.secho(f"  {v.verdict:8} {v.source.name}{items}: {v.licence or '?'}; {v.why}",
                    fg=colours[v.verdict])  # fmt: skip
    refused = [v for v in verdicts if v.verdict == REFUSED]
    unsure = [v for v in verdicts if v.verdict == CHECK]
    if refused:
        raise _fail(f"{len(refused)} source(s) may not teach a model that is sold: leave them out")
    typer.secho(
        "All sources may teach BrODi" + (f", {len(unsure)} after a legal check" if unsure else ""),
        bold=True,
    )
    if credits is not None:
        typer.echo(f"Credits written to {credits}")
