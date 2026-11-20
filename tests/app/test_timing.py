# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The timing log: off by default, a line per timed step when on, a table to read."""

from __future__ import annotations

from pathlib import Path

import pytest

from avispria.app import timing


def test_nothing_is_written_unless_asked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DIVI_TIMING", raising=False)
    monkeypatch.setattr(timing, "log_file", lambda: tmp_path / "timing.log")
    with timing.timed("page Start"):
        pass
    assert not (tmp_path / "timing.log").exists()


def test_timed_steps_are_logged_and_summarised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DIVI_TIMING", "1")
    log = tmp_path / "timing.log"
    monkeypatch.setattr(timing, "log_file", lambda: log)

    @timing.timed_call("analysis: heat")
    def heat() -> int:
        return 3

    assert heat() == 3 and heat() == 3
    with timing.timed("page Analyse", "first"):
        pass
    timing.record("job export", 1500.0)
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4 and lines[2].split("\t")[1:] == [
        "page Analyse",
        lines[2].split("\t")[2],
        "first",
    ]
    table = timing.describe(log)
    assert table[1].startswith("job export") and "1500" in table[1]  # slowest first
    assert any(row.startswith("analysis: heat") and " 2 " in row for row in table)


def test_a_missing_log_says_how_to_make_one(tmp_path: Path) -> None:
    assert "DIVI_TIMING=1" in timing.describe(tmp_path / "none.log")[0]
