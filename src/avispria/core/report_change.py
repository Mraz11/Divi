# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The report's words for a comparison with an earlier flight (the summary's ``change``, written
by app/change_workflow.py; core/change.py and core/colour_match.py say how)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

Record = Mapping[str, Any]
NOT_DIAGNOSIS = "a colour change, not a diagnosis"


def _m2(value: Any) -> str:
    return f"{value:,.0f} m\u00b2" if isinstance(value, int | float) else "\u2013"


def _change(surface: Record | None) -> Record:
    found = (surface or {}).get("change")
    return found if isinstance(found, Mapping) else {}


def change_numbers(surface: Record | None) -> list[tuple[str, str, str]]:
    """(what, value, note) rows for the report's change table; empty when never compared."""
    found = _change(surface)
    if not found:
        return []
    alignment = found.get("alignment") or {}
    if found.get("note") or not alignment.get("ok"):
        return [("Not compared", str(found.get("note") or alignment.get("note", "")), "")]
    lod = f"changes under {alignment.get('lod_m', 0):.2f} m not counted"
    t = found.get("transitions") or {}
    rows = [
        ("Raised", f"{_m2(found.get('raised_m2'))} ({found.get('raised_m3', 0):,.0f} m\u00b3)",
         f"growth, building, deposits; {lod}"),
        ("Lowered", f"{_m2(found.get('lowered_m2'))} ({found.get('lowered_m3', 0):,.0f} m\u00b3)",
         "felling, erosion, harvest"),
        ("Water to land", _m2(t.get("water_to_land_m2")), "chars, banks built up, ponds filled"),
        ("Land to water", _m2(t.get("land_to_water_m2")), "banks washed away, flooding"),
        ("Trees lost", _m2(t.get("trees_lost_m2")), "tree then, not now, and lower"),
        ("Trees gained", _m2(t.get("trees_gained_m2")), "tree now, not then, and higher"),
    ]  # fmt: skip
    for w in found.get("water_levels") or []:
        verdict = "beyond the noise" if w["beyond_noise"] else "within the noise"
        note = f"{w['kind']}; read off its bank in each flight; {verdict}"
        rows.append((f"Water level, body {w['body']}", f"{w['change_m']:+.2f} m", note))
    colour = found.get("colour") or {}
    if colour.get("note"):
        rows.append(("Colours", "not compared", str(colour["note"])))
    elif colour:
        beyond = f"green share changed by more than {colour.get('lod_points')} points"
        rows += [
            ("Plants greener", _m2(colour.get("greener_m2")), f"{beyond}; {NOT_DIAGNOSIS}"),
            ("Plants paler", _m2(colour.get("paler_m2")), "harvest, drought or disease alike"),
        ]
    return rows


def change_methods(surface: Record | None) -> list[str]:
    """One paragraph for the methods: how the two flights were compared."""
    found = _change(surface)
    alignment = found.get("alignment") or {}
    if not found or not alignment.get("ok"):
        return []
    text = (
        "This flight was compared with an earlier one over the same place. The two surface "
        "models were lined up on ground that did not change (road and roof in both land covers, "
        f"else bare ground): {alignment.get('note', '')}. The spread of the difference left there "
        "(a robust standard deviation) times 1.96 is the 95 % level of detection, "
        f"{alignment.get('lod_m', 0):.2f} m on smooth ground, widened cell by cell where the "
        "surfaces are rough (the spread of heights about a plane fitted in 1.5 m), as M3C2 widens "
        "it by local roughness"
        + (f"; 90 % of the map below {found['lod_p90_m']:.2f} m" if found.get("lod_p90_m") else "")
        + ": smaller height changes are not counted."
    )
    colour = found.get("colour") or {}
    if colour and not colour.get("note"):
        r2 = min((colour.get("match") or {}).get("r2") or [0.0])
        text += (
            " The earlier orthophoto's colours were matched to this flight's on the same ground, "
            f"one line per band (fit r\u00b2 {r2:.2f} or better), and the plants' green chromatic "
            "coordinate compared; changes under "
            f"{colour.get('lod_points')} percentage points are not counted, and what is left is "
            f"{NOT_DIAGNOSIS}."
        )
    return [text]
