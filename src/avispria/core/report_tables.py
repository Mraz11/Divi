# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The numbers under each map in the report, as rows of a table (app/map_stats.py makes them).

Values keep the precision the measurement has: heights to the centimetre, areas to the square
metre and to a hundredth of a hectare, shares to a tenth of a percent. Each table says whether
its percentiles are exact or within one histogram bin (big maps, read block by block).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from avispria.core.report_text import num

Rows = list[list[str]]
NAMES = {5: "5th percentile", 25: "25th percentile", 50: "Median", 75: "75th percentile"}
NAMES |= {95: "95th percentile"}


def _value(value: Any, unit: str, digits: int) -> str:
    text = num(value, digits)
    return f"{text} {unit}" if unit and text != "—" else text


def _area(m2: Any) -> str:
    if not isinstance(m2, int | float):
        return "—"
    return f"{num(m2, 0)} m² ({num(m2 / 10_000, 2)} ha)"


def _digits(unit: str, spread: float) -> int:
    """Centimetres for metres; for unitless indices enough decimals for their range."""
    if unit == "m":
        return 2
    if unit == "%":
        return 1
    return 2 if spread >= 1 else 3 if spread >= 0.1 else 4


def continuous(numbers: Mapping[str, Any], unit: str) -> tuple[Rows, str]:
    """(what, value) rows for a height, index or rank map, and a note on precision."""
    low, high = numbers.get("min"), numbers.get("max")
    if not isinstance(low, int | float) or not isinstance(high, int | float):
        return [], ""
    digits = _digits(unit, abs(high - low))
    rows = [["Area with data", _area(numbers.get("area_m2"))]]
    rows.append(["Cells", num(numbers.get("cells"), 0)])
    rows.append(["Minimum", _value(low, unit, digits)])
    marks = numbers.get("percentiles") or {}
    for p in (5, 25, 50, 75, 95):
        rows.append([NAMES[p], _value(marks.get(str(p)), unit, digits)])
        if p == 50:
            rows.append(["Mean", _value(numbers.get("mean"), unit, digits)])
            rows.append(["Standard deviation", _value(numbers.get("sd"), unit, digits)])
    rows.append(["Maximum", _value(high, unit, digits)])
    within = numbers.get("exact_to")
    note = (
        "Every cell counted; percentiles exact."
        if not within
        else f"Every cell counted; percentiles exact to within {_value(within, unit, 4)}."
    )
    return rows, note


def bands(numbers: Mapping[str, Any]) -> Rows:
    """(height band, area, share) rows of a canopy height map."""
    found = numbers.get("bands") or []
    total = sum(m2 for _, m2 in found) or 1.0
    return [[name, _area(m2), f"{num(m2 / total * 100, 1)} %"] for name, m2 in found]


def classes(numbers: Mapping[str, Any]) -> Rows:
    """(class, area, share) rows of a land cover map, largest first, then the total."""
    found = sorted(numbers.get("classes") or [], key=lambda row: -row[1])
    total = sum(m2 for _, m2 in found)
    rows = [[name, _area(m2), f"{num(m2 / (total or 1) * 100, 1)} %"] for name, m2 in found]
    if found:
        rows.append(["All classes", _area(total), "100.0 %"])
    return rows


def picture(numbers: Mapping[str, Any]) -> Rows:
    rows = []
    if isinstance(numbers.get("width_px"), int):
        rows.append(["Size", f"{num(numbers['width_px'], 0)} x {num(numbers['height_px'], 0)} px"])
    if isinstance(numbers.get("cell_m"), int | float):
        rows.append(["Ground detail (cell)", f"{num(numbers['cell_m'] * 100, 1)} cm"])
    if isinstance(numbers.get("area_m2"), int | float):
        rows.append(["Area with a picture", _area(numbers["area_m2"])])
    return rows


def outlines(numbers: Mapping[str, Any]) -> Rows:
    """(what, value) rows of a set of outlines."""
    if not isinstance(numbers.get("count"), int):
        return []
    rows = [["How many", num(numbers["count"], 0)], ["Total area", _area(numbers.get("area_m2"))]]
    for key, name in (
        ("area_min_m2", "Smallest"),
        ("area_median_m2", "Median size"),
        ("area_mean_m2", "Mean size"),
        ("area_max_m2", "Largest"),
    ):
        if isinstance(numbers.get(key), int | float):
            rows.append([name, f"{num(numbers[key], 1)} m²"])
    for key, name, unit in (
        ("height_m", "Height", "m"),
        ("diameter_m", "Crown width", "m"),
        ("width_m", "Width", "m"),
        ("floors", "Floors", ""),
    ):
        found = numbers.get(key)
        if isinstance(found, Mapping):
            rows.append(
                [
                    f"{name}, median (largest)",
                    f"{_value(found.get('median'), unit, 2)} ({_value(found.get('max'), unit, 2)})",
                ]
            )
    length = numbers.get("length_m")
    if isinstance(length, Mapping):
        rows.append(["Total length", _value(length.get("sum"), "m", 1)])
    for kind, count, m2 in numbers.get("kinds") or []:
        rows.append([f"{str(kind)[:1].upper()}{str(kind)[1:]}", f"{num(count, 0)}: {_area(m2)}"])
    return rows
