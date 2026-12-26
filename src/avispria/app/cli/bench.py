# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The `bench` command: which engine settings make maps faster here (app/bench.py)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from avispria.app.bench import DEFAULT_PHOTOS, run_bench
from avispria.app.cli._base import app
from avispria.app.cli.process import ConsoleReporter
from avispria.core.bench import BY_KEY, CHANGES
from avispria.core.processing import PRESETS
from avispria.core.profiles import PROFILES


def _keys(text: str | None) -> list[str] | None:
    return [k.strip() for k in text.split(",") if k.strip()] if text else None


@app.command()
def bench(
    folder: Annotated[Path, typer.Argument(exists=True, file_okay=False, help="Photo folder")],
    out: Annotated[Path, typer.Option(help="Folder for the bench (one sub-folder per run)")],
    photos: Annotated[
        int, typer.Option(help="How many photos, from the middle of the flight")
    ] = DEFAULT_PHOTOS,
    preset: Annotated[
        str, typer.Option(help=f"The baseline, one of: {', '.join(PRESETS)}")
    ] = "detailed",
    try_: Annotated[
        str | None,
        typer.Option(
            "--try",
            help="Changes to try, comma-separated, in order (default: "
            f"{','.join(c.key for c in CHANGES)}; also: {','.join(BY_KEY)})",
        ),
    ] = None,
    base: Annotated[
        str | None,
        typer.Option(
            help="Changes taken as given, comma-separated: part of the reference, so the other "
            "changes are tried on top of them (e.g. cloud-medium)",
        ),
    ] = None,
    recursive: Annotated[bool, typer.Option("--recursive", "-r")] = False,
    profile: Annotated[
        str,
        typer.Option(
            help=f"What to analyse: any of {', '.join(PROFILES)}, joined by + (e.g. farm+water)"
        ),
    ] = "forest",
) -> None:
    """Make the maps of one block of photos again and again, one engine change at a time on top
    of the preset, and keep the changes that save time without changing what Dīvi measures; the
    kept ones are then tried together. Runs for hours; if it is stopped, the same command
    continues where it was."""
    if preset not in PRESETS:
        raise typer.BadParameter(f"unknown preset {preset!r}; choose {', '.join(PRESETS)}")
    tries = _keys(try_)
    try:
        outcome = run_bench(
            folder,
            out,
            ConsoleReporter(),
            photos=photos,
            preset=preset,  # type: ignore[arg-type]
            tries=tries,
            base=_keys(base),
            recursive=recursive,
            profile=profile,
        )
    except ValueError as exc:
        typer.secho(f"Bench stopped: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from None
    typer.echo("\n" + outcome.report.read_text(encoding="utf-8"))
    typer.echo(f"Written: {outcome.report}")
