# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The address the maps on the Analyse screens fetch their tiles from (this computer only)."""

from __future__ import annotations

from fastapi import Response
from nicegui import app

from avispria.app.tiles import STORE

_INSTALLED: list[bool] = []


def install_tiles() -> None:
    """``/tiles/<folder token>/<layer>/<z>/<x>/<y>.png``; once per program run."""
    if _INSTALLED:
        return
    _INSTALLED.append(True)

    @app.get("/tiles/{token}/{layer}/{z}/{x}/{y}.png", include_in_schema=False)
    def tile(token: str, layer: str, z: int, x: int, y: int) -> Response:  # a worker thread
        png = STORE.tile(token, layer, z, x, y)
        if png is None:
            return Response(status_code=404)
        return Response(
            png, media_type="image/png", headers={"Cache-Control": "private, max-age=600"}
        )
