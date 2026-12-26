# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How to use the colour index maps: what each is, what it is for, how to read its colours and
what it cannot tell (core/indices.py GUIDE). They are computed from the photo's colours, not
measured bands, so each says so."""

from __future__ import annotations

from nicegui import ui

from avispria.core.indices import GUIDE, MAIN, Guide

HOW = (
    "Start with Green cover: how much of the ground is plants, in %.",
    "Then Greenness: plants paler than the rest of this flight. Walk to them before you judge.",
    "The other indices are for comparing with published work; their numbers have no unit.",
    "Between two flights compare ranks, not values: light and camera settings change colours.",
)


def _card(name: str, guide: Guide) -> None:
    with ui.expansion(guide.title, icon="info").classes("w-full border").mark(f"guide-{name}"):
        for label, text in (
            ("What it is", guide.what),
            ("Good for", guide.use),
            ("Reading the colours", guide.read),
            ("Unit", guide.unit or "none: a ratio, only comparable within this flight"),
            ("What it cannot tell", guide.limit),
        ):
            with ui.row().classes("gap-2 no-wrap items-baseline"):
                ui.label(f"{label}:").classes("text-sm font-bold shrink-0")
                ui.label(text).classes("text-sm")


def index_guide() -> None:
    with ui.column().classes("w-full gap-2").mark("index-guide"):
        ui.label("How to use these maps").classes("text-lg font-bold")
        ui.label(
            "These maps are worked out from the colours of the photos (red, green, blue), not "
            "measured by a special camera: they show where plants are and how green they look, "
            "never their health."
        ).classes("text-sm")
        for n, line in enumerate(HOW, start=1):
            ui.label(f"{n}. {line}").classes("text-sm")
        for name in MAIN:
            _card(name, GUIDE[name])
        with (
            ui.expansion("More indices (experimental)", icon="info")
            .classes("w-full border")
            .mark("guide-experimental")
        ):
            for name, guide in GUIDE.items():
                if name not in MAIN:
                    _card(name, guide)
