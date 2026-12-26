# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Command-line interface. Thin: parsing, printing and exit codes only.

Each submodule registers its commands on the shared Typer ``app``.
"""

from avispria.app.cli import (  # noqa: F401  (register commands)
    accuracy,
    analyse,
    bench,
    canopy,
    capture,
    change,
    doctor,
    engine,
    fields,
    files,
    gui,
    labels,
    phone,
    plan,
    process,
    project,
    scan,
    zones,
)
from avispria.app.cli._base import app

__all__ = ["app"]
