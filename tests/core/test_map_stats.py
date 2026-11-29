# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Exact numbers for a map, and the tables the report shows them in."""

import numpy as np
import pytest

from avispria.core import report_tables as tables
from avispria.core.map_stats import (
    BINS,
    Streamed,
    class_areas,
    height_bands,
    spread,
)


def test_the_spread_counts_every_finite_value() -> None:
    values = np.array([[1.0, 2.0, np.nan], [3.0, 4.0, np.inf]])
    found = spread(values)
    assert found is not None and found.cells == 4 and found.exact_to == 0.0
    assert (found.minimum, found.maximum, found.mean) == (1.0, 4.0, 2.5)
    assert found.percentiles[50] == 2.5 and found.sd == pytest.approx(np.std([1, 2, 3, 4]))
    assert spread(np.full(3, np.nan)) is None
    assert found.record()["percentiles"]["95"] == pytest.approx(3.85)


def test_block_by_block_agrees_with_all_at_once() -> None:
    rng = np.random.default_rng(1)
    heights = 8000.0 + rng.normal(0, 3, (60, 500))  # far from zero: the mean must not drift
    heights[5, 5] = np.nan
    whole = spread(heights)
    streamed = Streamed()
    blocks = np.array_split(heights, 7, axis=0)
    for block in blocks:
        streamed.add(np.ma.masked_invalid(block))
    streamed.second()
    for block in blocks:
        streamed.add_again(np.ma.masked_invalid(block))
    found = streamed.result()
    assert whole is not None and found is not None
    assert found.cells == whole.cells and found.minimum == whole.minimum
    assert found.mean == pytest.approx(whole.mean, abs=1e-9)
    assert found.sd == pytest.approx(whole.sd, rel=1e-9)
    width = (whole.maximum - whole.minimum) / BINS
    assert found.exact_to == pytest.approx(width)
    for p, value in whole.percentiles.items():
        assert abs(found.percentiles[p] - value) <= width
    empty = Streamed()
    empty.add(np.full(4, np.nan))
    empty.second()
    empty.add_again(np.full(4, np.nan))
    assert empty.result() is None


def test_class_areas_and_height_bands() -> None:
    assert class_areas([5, 0, 2, 4], 0.25) == {2: 0.5, 3: 1.0}  # code 0 is no data
    bands = height_bands(np.array([0.5, 1.9, 2.0, 4.0, 12.0, 35.0, np.nan]), 0.25)
    assert bands[0] == ("below 2 m", 0.5) and bands[1] == ("2-5 m", 0.5)
    assert bands[3] == ("10-15 m", 0.25) and bands[-1] == ("30 m and above", 0.25)
    assert sum(m2 for _, m2 in bands) == 1.5


def test_the_tables_keep_the_precision_of_the_measurement() -> None:
    numbers = {
        "area_m2": 12_345.678,
        "cells": 49_383,
        "min": 0.0,
        "max": 19.1868,
        "mean": 2.97663,
        "sd": 3.6931,
        "percentiles": {"5": 0.0, "25": 0.01, "50": 0.514, "75": 6.2, "95": 9.931},
        "exact_to": 0.0,
        "bands": [["below 2 m", 7_500.0], ["2-5 m", 2_500.0]],
    }
    rows, note = tables.continuous(numbers, "m")
    found = dict(map(tuple, rows))
    assert found["Area with data"] == "12,346 m² (1.23 ha)" and found["Median"] == "0.51 m"
    assert found["95th percentile"] == "9.93 m" and found["Maximum"] == "19.19 m"
    assert found["Standard deviation"] == "3.69 m" and note.endswith("percentiles exact.")
    assert tables.bands(numbers)[0] == ["below 2 m", "7,500 m² (0.75 ha)", "75.0 %"]
    rows, note = tables.continuous(numbers | {"exact_to": 0.0016}, "m")
    assert "within 0.0016 m" in note
    index, _ = tables.continuous(numbers | {"min": -0.05, "max": 0.06, "mean": 0.01234}, "")
    assert dict(map(tuple, index))["Mean"] == "0.012"  # a range of 0.11: three decimals
    assert tables.continuous({}, "m") == ([], "")
    classes = tables.classes({"classes": [["water", 100.0], ["tree canopy", 300.0]]})
    assert classes[0] == ["tree canopy", "300 m² (0.03 ha)", "75.0 %"]
    assert classes[-1][0] == "All classes" and tables.classes({}) == []
    picture = dict(
        map(tuple, tables.picture({"width_px": 2000, "height_px": 1000, "cell_m": 0.058,
                                   "area_m2": 1e6}))
    )  # fmt: skip
    assert picture == {
        "Size": "2,000 x 1,000 px",
        "Ground detail (cell)": "5.8 cm",
        "Area with a picture": "1,000,000 m² (100.00 ha)",
    }
    outlines = dict(
        map(
            tuple,
            tables.outlines(
                {
                    "count": 3,
                    "area_m2": 60.0,
                    "area_median_m2": 20.0,
                    "height_m": {"median": 2.67, "max": 9.9},
                    "length_m": {"sum": 1578.9},
                    "kinds": [["pond, lake or tank", 2, 40.0]],
                }
            ),
        )
    )
    assert outlines["How many"] == "3" and outlines["Median size"] == "20.0 m²"
    assert outlines["Height, median (largest)"] == "2.67 m (9.90 m)"
    assert outlines["Total length"] == "1,578.9 m"
    assert outlines["Pond, lake or tank"] == "2: 40 m² (0.00 ha)"
    assert tables.outlines({}) == []
