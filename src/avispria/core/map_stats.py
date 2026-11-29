# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Exact numbers for a map: how its values are spread, the area of each class or height band.

Every value counts: nothing is sampled or read at reduced size. A map that fits in memory is
summarised directly. A bigger one (a surface model of a hundred hectares at 10 cm has over a
hundred million cells) is read block by block, twice: the first pass finds the count, mean,
standard deviation, minimum and maximum exactly; the second sorts every value into 20,000 equal
bins between the minimum and the maximum, so each percentile is exact to within one bin, a
twenty-thousandth of the range (a millimetre for a range of 20 m). The bin width is stated.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

FloatArray = NDArray[np.float64]

PERCENTILES = (5, 25, 50, 75, 95)
BINS = 20_000
HEIGHT_BANDS_M = (2.0, 5.0, 10.0, 15.0, 20.0, 30.0)  # canopy height bands, from 2 m (tree)


@dataclass(frozen=True)
class Spread:
    """How the values of a map are spread (NaN and no-data cells left out)."""

    cells: int
    minimum: float
    maximum: float
    mean: float
    sd: float
    percentiles: dict[int, float]
    exact_to: float = 0.0  # 0: exact; else percentiles within this (one histogram bin)

    def record(self) -> dict[str, object]:
        return {
            "cells": self.cells,
            "min": self.minimum,
            "max": self.maximum,
            "mean": self.mean,
            "sd": self.sd,
            "percentiles": {str(k): v for k, v in self.percentiles.items()},
            "exact_to": self.exact_to,
        }


def spread(values: FloatArray) -> Spread | None:
    """The spread of every finite value (None when there is none)."""
    found = np.asarray(values, dtype=float).ravel()
    found = found[np.isfinite(found)]
    if found.size == 0:
        return None
    marks = np.percentile(found, PERCENTILES)
    return Spread(
        int(found.size),
        float(found.min()),
        float(found.max()),
        float(found.mean()),
        float(found.std()),
        {p: float(v) for p, v in zip(PERCENTILES, marks, strict=True)},
    )


@dataclass
class Streamed:
    """The spread of values that come block by block, in two passes over the same blocks:
    ``add`` every block, then ``second`` and ``add_again`` every block, then ``result``. Mean
    and standard deviation are merged block by block (Chan et al. 1979): exact, and stable for
    heights far from zero."""

    cells: int = 0
    mean: float = 0.0
    squares: float = 0.0  # sum of squared differences from the mean
    minimum: float = np.inf
    maximum: float = -np.inf
    counts: NDArray[np.int64] = field(default_factory=lambda: np.zeros(0, dtype=np.int64))

    def add(self, block: FloatArray) -> None:
        found = _finite(block)
        if found.size == 0:
            return
        n, mean = int(found.size), float(found.mean())
        squares = float(np.square(found - mean).sum())
        total = self.cells + n
        delta = mean - self.mean
        self.mean += delta * n / total
        self.squares += squares + delta * delta * self.cells * n / total
        self.cells = total
        self.minimum = min(self.minimum, float(found.min()))
        self.maximum = max(self.maximum, float(found.max()))

    def second(self) -> None:
        self.counts = np.zeros(BINS, dtype=np.int64)

    def add_again(self, block: FloatArray) -> None:
        found = _finite(block)
        if found.size == 0 or self.cells == 0:
            return
        width = max(self.maximum - self.minimum, 1e-12)
        index = np.clip(((found - self.minimum) / width * BINS).astype(np.int64), 0, BINS - 1)
        self.counts += np.bincount(index, minlength=BINS)

    def result(self) -> Spread | None:
        if self.cells == 0:
            return None
        width = (self.maximum - self.minimum) / BINS
        cumulative = np.cumsum(self.counts)
        marks = {}

        def value(rank: int) -> float:  # the rank-th smallest value, to within one bin
            k = min(int(np.searchsorted(cumulative, rank, side="right")), BINS - 1)
            return float(min(self.maximum, self.minimum + (k + 0.5) * width))

        for p in PERCENTILES:  # between the two nearest values, as numpy's percentile does
            rank = p / 100 * (self.cells - 1)
            low = int(np.floor(rank))
            high = min(low + 1, self.cells - 1)
            marks[p] = value(low) + (rank - low) * (value(high) - value(low))
        return Spread(
            self.cells,
            self.minimum,
            self.maximum,
            self.mean,
            float(np.sqrt(self.squares / self.cells)),
            marks,
            float(width),
        )


def _finite(block: FloatArray) -> FloatArray:
    """The finite values of a block (masked cells, NaN and infinities left out), flat."""
    if np.ma.isMaskedArray(block):
        block = np.ma.filled(np.ma.asarray(block, dtype=float), np.nan)
    found = np.asarray(block, dtype=float).ravel()
    return np.asarray(found[np.isfinite(found)], dtype=float)


def class_areas(counts: Sequence[int] | NDArray[np.int64], cell_m2: float) -> dict[int, float]:
    """Area in m2 of every class code that occurs (code 0, no data, left out)."""
    return {int(code): float(n) * cell_m2 for code, n in enumerate(counts) if code != 0 and n > 0}


def height_bands(values: FloatArray, cell_m2: float) -> list[tuple[str, float]]:
    """(band, area m2) of canopy height: below 2 m, 2-5 m, 5-10 m ... and above the last."""
    found = _finite(values)
    edges = (-np.inf, *HEIGHT_BANDS_M, np.inf)
    counts, _ = np.histogram(found, bins=np.asarray(edges, dtype=float))
    names = [f"below {HEIGHT_BANDS_M[0]:g} m"]
    names += [f"{a:g}-{b:g} m" for a, b in itertools.pairwise(HEIGHT_BANDS_M)]
    names.append(f"{HEIGHT_BANDS_M[-1]:g} m and above")
    return [(name, float(n) * cell_m2) for name, n in zip(names, counts, strict=True)]
