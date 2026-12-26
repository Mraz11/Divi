# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from avispria.core.report_change import change_methods, change_numbers
from report_change_data import COMPARED


def test_the_change_numbers_name_what_rose_fell_and_turned() -> None:
    rows = {what: (value, note) for what, value, note in change_numbers({"change": COMPARED})}
    assert rows["Raised"][0] == "820 m² (1,650 m³)" and "0.12 m" in rows["Raised"][1]
    assert (
        rows["Water level, body 1"][0] == "+0.50 m" and "beyond" in rows["Water level, body 1"][1]
    )
    assert rows["Water to land"][0] == "300 m²" and rows["Trees gained"][0] == "610 m²"
    assert (
        rows["Plants greener"][0] == "2,400 m²" and "not a diagnosis" in rows["Plants greener"][1]
    )


def test_nothing_compared_or_not_lined_up_says_so() -> None:
    assert change_numbers({}) == [] and change_methods({}) == []
    failed = {"change": {"alignment": {"ok": False, "note": "too little unchanging ground"},
                         "note": "too little unchanging ground"}}  # fmt: skip
    (row,) = change_numbers(failed)
    assert row[0] == "Not compared" and "too little" in row[1]


def test_the_method_is_described_with_its_level_of_detection() -> None:
    (text,) = change_methods({"change": COMPARED})
    assert "1.96" in text and "0.12 m" in text and "1.8 percentage points" in text
    assert "rough" in text
