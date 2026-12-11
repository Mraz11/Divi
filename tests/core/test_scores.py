# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scores of the automatic analysis against what a person checked by hand."""

from __future__ import annotations

import numpy as np
import pytest
from shapely.geometry import box

from avispria.core import scores as S


def test_tops_are_paired_closest_first_and_each_only_once() -> None:
    truth = np.array([[0.0, 0.0], [3.0, 0.0], [10.0, 10.0]])
    found = np.array([[0.5, 0.0], [1.0, 0.0], [3.2, 0.0], [20.0, 20.0]])
    pairs = S.match_points(truth, found, 1.5)
    assert sorted((i, j) for i, j, _ in pairs) == [(0, 0), (1, 2)]
    yes = np.ones(3, dtype=bool)
    count, counted = S.count_points(truth, yes, found, np.ones(4, dtype=bool), 1.5)
    assert (count.tp, count.fp, count.fn) == (2, 2, 1)
    assert count.precision == pytest.approx(0.5)
    assert count.recall == pytest.approx(2 / 3)
    assert count.f1 == pytest.approx(2 * 0.5 * (2 / 3) / (0.5 + 2 / 3))
    assert sorted(counted) == [(0, 0), (1, 2)]
    assert count.record() == {
        "tp": 2,
        "fp": 2,
        "fn": 1,
        "precision": 0.5,
        "recall": 0.667,
        "f1": 0.571,
    }


def test_at_the_edge_of_the_checked_area_only_what_lies_inside_counts() -> None:
    truth = np.array([[0.0, 0.0], [5.0, 0.0], [9.0, 0.0]])
    found = np.array([[0.4, 0.0], [5.4, 0.0], [20.0, 0.0]])
    truth_in = np.array([False, True, False])  # the first and last trees lie just outside
    found_in = np.array([True, False, False])  # the first top inside, the others outside
    count, counted = S.count_points(truth, truth_in, found, found_in, 1.5)
    # a top inside paired with a tree outside is neither right nor wrong; a tree inside found
    # by a top just outside is found; nothing outside is missed or wrong
    assert (count.tp, count.fp, count.fn) == (1, 0, 0)
    assert counted == [(1, 1)]


def test_nothing_to_score_says_nothing() -> None:
    empty = np.zeros((0, 2))
    count, counted = S.count_points(empty, np.zeros(0, bool), empty, np.zeros(0, bool), 1.5)
    assert (count.tp, count.fp, count.fn, counted) == (0, 0, 0, [])
    assert count.precision is None and count.recall is None and count.f1 is None
    only_found = S.Count(0, 3, 0)
    assert only_found.precision == 0.0 and only_found.recall is None and only_found.f1 is None


def test_crowns_are_right_when_they_overlap_by_half() -> None:
    truth = [box(0, 0, 2, 2), box(10, 0, 12, 2), box(20, 0, 22, 2)]
    found = [box(0.5, 0, 2.5, 2), box(11.5, 0, 13.5, 2), box(30, 0, 32, 2)]
    pairs = S.match_outlines(truth, found, 0.5)
    assert [(i, j) for i, j, _ in pairs] == [(0, 0)]
    assert pairs[0][2] == pytest.approx(3 / 5)
    yes = np.ones(3, dtype=bool)
    count, ious = S.count_outlines(truth, yes, found, yes, 0.5)
    assert (count.tp, count.fp, count.fn) == (1, 2, 2)
    assert ious == [pytest.approx(0.6)]


def test_areas_cell_by_cell() -> None:
    truth = np.array([1, 1, 1, 1, 2, 2, 2, 0, 0, 3])  # 0: nothing said, not scored
    found = np.array([1, 1, 1, 2, 2, 2, 0, 1, 2, 3])  # 0: the rule said nothing, wrong
    matrix = S.confusion(truth, found, 3)
    assert matrix.shape == (4, 4)
    assert matrix[1, 1] == 3 and matrix[1, 2] == 1 and matrix[2, 0] == 1 and matrix[0].sum() == 0
    names = {1: "grass", 2: "water", 3: "tree"}
    found_scores = S.area_scores(matrix, names, cell_m2=0.25)
    grass, water = found_scores["classes"]["grass"], found_scores["classes"]["water"]
    assert grass == {
        "iou": 0.75,
        "users": 1.0,
        "producers": 0.75,
        "truth_m2": 1.0,
        "found_m2": 0.8,
    }
    assert water["iou"] == pytest.approx(0.5)  # 2 right of 3 true and 3 found: 2 / 4
    assert water["users"] == pytest.approx(0.667) and water["producers"] == pytest.approx(0.667)
    assert found_scores["classes"]["tree"]["iou"] == 1.0
    assert found_scores["overall"] == pytest.approx(0.75)  # 6 of the 8 cells said
    assert found_scores["mean_iou"] == pytest.approx(round((0.75 + 0.5 + 1.0) / 3, 3))
    assert found_scores["cells"] == 8 and found_scores["checked_m2"] == 2.0
    assert S.area_scores(S.confusion(np.zeros(3, int), np.ones(3, int), 3), names, 1.0) is None


def test_the_scores_as_a_table() -> None:
    record = {
        "reference_ha": 1.25,
        "trees": {
            "tp": 9,
            "fp": 1,
            "fn": 2,
            "precision": 0.9,
            "recall": 0.818,
            "f1": 0.857,
            "match_m": 1.5,
            "heights": {"n": 3, "mae_m": 0.8, "bias_m": -0.5},
        },
        "crowns": None,
        "areas": {
            "overall": 0.9,
            "mean_iou": 0.8,
            "cells": 10,
            "checked_m2": 2.5,
            "classes": {
                "grass": {
                    "iou": 0.8,
                    "users": 0.9,
                    "producers": 0.88,
                    "truth_m2": 2.0,
                    "found_m2": 1.9,
                }
            },
        },
    }
    text = S.as_markdown(record)
    assert "| Tree tops (within 1.5 m) | 9 | 1 | 2 | 0.900 | 0.818 | 0.857 |" in text
    assert "Crowns: not scored" in text
    assert "| grass | 0.800 | 0.900 | 0.880 | 2.0 |" in text
    assert "mean IoU 0.800" in text and "3 trees measured in the field" in text
