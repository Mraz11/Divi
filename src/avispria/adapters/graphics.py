# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The computer's graphics cards, by name (for the provenance, ``divi doctor`` and the computer
check)."""

from __future__ import annotations

import functools
import platform
import shutil
import subprocess


def _run(command: list[str]) -> str:
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout if done.returncode == 0 else ""


@functools.lru_cache(maxsize=1)
def cards() -> tuple[str, ...]:
    """The graphics cards' names. ODM's depth maps use only an NVIDIA card (CUDA), and ODM asks
    for one whenever it finds the CUDA driver file, card or not: knowing the cards tells which
    did the work."""
    names: list[str] = []
    if platform.system() == "Windows":
        names += _run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "(Get-CimInstance Win32_VideoController).Name"]
        ).splitlines()  # fmt: skip
    if shutil.which("nvidia-smi"):
        names += _run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"]).splitlines()
    unique: dict[str, None] = {}
    for name in names:
        if name.strip():
            unique.setdefault(name.strip(), None)
    return tuple(unique)
