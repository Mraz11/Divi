# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The report's words for the check against points measured on the ground (the summary's
``accuracy``, written by app/accuracy_workflow.py; core/accuracy.py says how)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

Record = Mapping[str, Any]


def accuracy_numbers(surface: Record | None) -> tuple[list[tuple[str, str, str]], list[str]]:
    """(what, value, note) rows and the notes; empty when the maps were never checked."""
    found = (surface or {}).get("accuracy")
    if not isinstance(found, Mapping):
        return [], []
    rows: list[tuple[str, str, str]] = []
    v, h = found.get("vertical"), found.get("horizontal")
    if isinstance(v, Mapping):
        rows += [
            ("Vertical RMSE (RMSEz)", f"{v['rmse_m']:.3f} m", f"at {v['n']} checkpoints"),
            ("Vertical accuracy, 95 %", f"{v['accuracy95_m']:.3f} m", "1.96 x RMSEz (NSSDA)"),
            ("Mean height error", f"{v['mean_m']:+.3f} m", "maps minus points: a bias"),
            ("Spread about it", f"{v['sd_m']:.3f} m", "what the map itself gets wrong"),
        ]
    if isinstance(h, Mapping):
        rows += [
            ("Horizontal RMSE (RMSEr)", f"{h['rmse_r_m']:.3f} m",
             f"east {h['rmse_x_m']:.3f} m, north {h['rmse_y_m']:.3f} m, at {h['n']} points"),
            ("Horizontal accuracy, 95 %", f"{h['accuracy95_m']:.3f} m", "1.7308 x RMSEr (NSSDA)"),
        ]  # fmt: skip
    return rows, [str(n) for n in found.get("notes") or []]
