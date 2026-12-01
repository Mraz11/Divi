# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The graphics cards, by name."""

from __future__ import annotations

import sys

import pytest

from avispria.adapters import graphics


def test_the_graphics_cards_are_named(monkeypatch: pytest.MonkeyPatch) -> None:
    said = {
        "powershell": "Intel(R) Iris(R) Xe Graphics\r\nNVIDIA GeForce MX450\r\n",
        "nvidia-smi": "NVIDIA GeForce MX450\n",
    }
    run = graphics._run
    monkeypatch.setattr(graphics, "_run", lambda command: said[command[0]])
    monkeypatch.setattr(graphics.platform, "system", lambda: "Windows")
    monkeypatch.setattr(graphics.shutil, "which", lambda name: name)
    graphics.cards.cache_clear()
    try:
        assert graphics.cards() == (
            "Intel(R) Iris(R) Xe Graphics",
            "NVIDIA GeForce MX450",
        )
        monkeypatch.setattr(graphics.platform, "system", lambda: "Linux")
        monkeypatch.setattr(graphics.shutil, "which", lambda name: None)
        graphics.cards.cache_clear()
        assert graphics.cards() == ()
    finally:
        graphics.cards.cache_clear()
    assert run(["no-such-program-anywhere"]) == ""
    assert run([sys.executable, "-c", "raise SystemExit(3)"]) == ""
    assert run([sys.executable, "-c", "print('ok')"]).strip() == "ok"
