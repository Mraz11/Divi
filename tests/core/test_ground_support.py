# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
import numpy as np
import pytest

from avispria.core.ground_sources import (
    GUESSED,
    NEAR_M,
    SEEN,
    SPANNED,
    TRUST_FAR_M,
    height_trust,
    trust_shares,
)


def test_heights_are_trusted_near_seen_ground_and_doubted_far_from_it() -> None:
    distance = np.array([[0.0, NEAR_M, NEAR_M + 1], [TRUST_FAR_M, TRUST_FAR_M + 1, np.nan]])
    trust = height_trust(distance, "engine")
    assert trust.dtype == np.uint8
    assert trust.tolist() == [[SEEN, SEEN, SPANNED], [SPANNED, GUESSED, 0]]


def test_a_ground_model_from_a_file_does_not_need_the_ground_to_be_seen() -> None:
    distance = np.array([[0.0, 500.0, np.nan]])
    assert height_trust(distance, "lidar").tolist() == [[SEEN, SEEN, 0]]
    assert height_trust(distance, "estimated").tolist() == [[SEEN, GUESSED, 0]]


def test_the_shares_are_counted_over_the_canopy_only() -> None:
    trust = np.array([[SEEN, SEEN, SPANNED, GUESSED, 0]], dtype=np.uint8)
    canopy = np.array([[True, False, True, True, True]])
    shares = trust_shares(trust, canopy)
    assert shares == pytest.approx({"seen_pct": 33.3, "spanned_pct": 33.3, "guessed_pct": 33.3},
                                   abs=0.05)  # fmt: skip
    assert trust_shares(trust, np.zeros_like(canopy)) is None
