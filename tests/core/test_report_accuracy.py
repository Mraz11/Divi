# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from avispria.core.report_accuracy import accuracy_numbers

CHECKED = {
    "vertical": {"n": 22, "rmse_m": 0.081, "accuracy95_m": 0.159, "mean_m": 0.03, "sd_m": 0.076},
    "horizontal": {"n": 22, "rmse_x_m": 0.03, "rmse_y_m": 0.04, "rmse_r_m": 0.05,
                   "accuracy95_m": 0.087},
    "notes": ["1 point outside the maps, left out."],
}  # fmt: skip


def test_the_accuracy_rows_and_notes() -> None:
    rows, notes = accuracy_numbers({"accuracy": CHECKED})
    found = {what: value for what, value, _ in rows}
    assert found["Vertical RMSE (RMSEz)"] == "0.081 m" and found["Mean height error"] == "+0.030 m"
    assert found["Horizontal accuracy, 95 %"] == "0.087 m" and notes == CHECKED["notes"]
    assert accuracy_numbers({}) == ([], [])
