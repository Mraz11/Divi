# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Paths as people paste them."""

from __future__ import annotations

import os

import pytest

from avispria.core.typed_path import clean_path


@pytest.mark.parametrize(
    ("pasted", "path"),
    [
        ('"I:\\divi_urban"', "I:\\divi_urban"),  # Explorer's "Copy as path"
        ("  'D:\\maps folder'  \n", "D:\\maps folder"),
        ("\u202aC:\\Users\\me\\photos", "C:\\Users\\me\\photos"),  # from the Properties dialog
        ("\u201cC:\\photos\u201d", "C:\\photos"),  # curly quotes from a chat or a document
        ('"C:\\photos', "C:\\photos"),  # one quote left behind
        ("file:///C:/My%20Maps/run%201", "C:/My Maps/run 1"),
        ("file:///home/me/maps", "/home/me/maps"),
        ("file://localhost/C:/maps", "C:/maps"),
        ("file://server/share/maps", "//server/share/maps"),
        ("I:\\divi_urban", "I:\\divi_urban"),  # already clean: unchanged
        ("", ""),
    ],
)
def test_pasted_paths_are_made_usable(pasted: str, path: str) -> None:
    assert clean_path(pasted) == path


def test_the_home_folder_is_expanded() -> None:
    assert clean_path("~/maps") == os.path.expanduser("~/maps")
