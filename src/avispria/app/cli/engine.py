# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The `engine` and `install-engine` commands: find, check and install the map-making engine."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from avispria.adapters import odm_local, system_probe
from avispria.adapters.engine import EngineError, connect, describe
from avispria.adapters.odm_install import InstallError
from avispria.app import engine_setup, process_engines
from avispria.app.cli._base import app
from avispria.core.feasibility import gb

KEY_OPTIONS = ("dsm", "dtm", "fast-orthophoto", "pc-quality", "feature-quality", "rolling-shutter")


@app.command()
def engine(
    url: Annotated[
        str | None, typer.Option(help="Engine address (default: find WebODM's engine)")
    ] = None,
    token: Annotated[
        str | None, typer.Option(help="Engine access token (default: read from the engine)")
    ] = None,
) -> None:
    """Find the map-making engine (Dīvi's own ODM, or WebODM's), and show what it supports."""
    if url is None:
        odm = process_engines.find_odm()
        if odm is not None:
            typer.secho(f"Engine found   {odm.label}", fg=typer.colors.GREEN)
            typer.echo("               Dīvi runs it directly: WebODM is not needed.")
            options = odm_local.supported_options(odm)
            typer.echo(f"Options        {len(options)} supported")
            return
        local = system_probe.find_engine()
        if local is None:
            typer.secho("No map-making engine was found on this computer.", fg=typer.colors.RED)
            typer.echo("Install Dīvi's engine (about 245 MB, once):  divi install-engine")
            typer.echo("Or start WebODM (it starts its engine), then run `divi engine` again.")
            raise typer.Exit(1)
        url = local.url
        if token is None:
            token = local.token
        source = "read from the running engine (kept in memory only)"
        typer.echo(
            f"Engine found   nodeodx (pid {local.pid}) at {url}"
            if local.pid
            else f"Engine found   processing node at {url}"
        )
    else:
        source = "given on the command line"
        typer.echo(f"Engine         {url}")
    typer.echo(f"Access token   {source if token else 'none'}")
    try:
        info = describe(connect(url, token))
    except EngineError as exc:
        typer.secho(f"Cannot use the engine: {exc}", fg=typer.colors.RED)
        raise typer.Exit(1) from exc
    typer.secho(
        f"Connected      {info.engine} {info.engine_version} (API {info.api_version})",
        fg=typer.colors.GREEN,
    )
    memory = "" if info.total_memory_gb is None else f", {gb(info.total_memory_gb)} GB memory"
    typer.echo(f"Resources      {info.cpu_cores or '?'} CPU cores{memory}")
    limit = "no limit" if info.max_images is None else f"max {info.max_images} images per task"
    typer.echo(f"Queue          {info.queue} task(s) waiting or running; {limit}")
    available = [o for o in KEY_OPTIONS if o in info.options]
    missing = [o for o in KEY_OPTIONS if o not in info.options]
    typer.echo(f"Options        {len(info.options)} supported, including: {', '.join(available)}")
    if missing:
        typer.secho(
            f"               not offered by this engine: {', '.join(missing)}",
            fg=typer.colors.YELLOW,
        )


@app.command("install-engine")
def install_engine(
    setup: Annotated[
        Path | None,
        typer.Option(
            exists=True,
            dir_okay=False,
            help="ODM's setup file, if you downloaded it already (it is checked first)",
        ),
    ] = None,
    remove: Annotated[
        bool, typer.Option("--remove", help="Remove the engine Dīvi installed")
    ] = False,
) -> None:
    """Install Dīvi's own map-making engine (OpenDroneMap), so WebODM is not needed."""
    if remove:
        try:
            folder = engine_setup.remove()
        except InstallError as exc:
            typer.secho(str(exc), fg=typer.colors.RED)
            raise typer.Exit(1) from exc
        typer.echo(f"Removed {folder}")
        return
    last = [-1]

    def show(percent: float, text: str) -> None:
        step = int(percent // 10)
        if step != last[0]:  # one line per 10 %, not one per megabyte
            last[0] = step
            typer.echo(f"  {percent:3.0f}%  {text}")

    typer.secho("Installing Dīvi's engine (OpenDroneMap)", bold=True)
    try:
        found = engine_setup.install(show, setup=setup)
    except InstallError as exc:
        typer.secho(f"Not installed: {exc}", fg=typer.colors.RED)
        raise typer.Exit(1) from exc
    typer.secho(f"Ready: {found.label}. Make maps now runs it directly.", fg=typer.colors.GREEN)
