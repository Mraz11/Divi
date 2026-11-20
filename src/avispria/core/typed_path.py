# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A path as people paste it, made into a path a program can open.

Windows Explorer's "Copy as path" puts quotation marks around it; a path copied from a file's
Properties (Security tab) starts with an invisible left-to-right mark; a browser or a chat gives
``file:///C:/...`` with ``%20`` for spaces; and a pasted line may end in a newline.
"""

from __future__ import annotations

import os
import re
from urllib.parse import unquote

INVISIBLE = "\u200b\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"
QUOTES = "\"'\u201c\u201d\u2018\u2019"  # straight and curly
DRIVE_URL = re.compile(r"^/[A-Za-z]:")


def clean_path(text: str) -> str:
    """The path in ``text`` without quotes, invisible marks or a ``file://`` prefix."""
    path = "".join(c for c in text if c not in INVISIBLE).strip()
    if len(path) >= 2 and path[0] in QUOTES and path[-1] in QUOTES:
        path = path[1:-1].strip()
    else:
        path = path.strip(QUOTES).strip()
    if path.lower().startswith("file://"):
        rest = unquote(path[7:])
        if rest.lower().startswith("localhost/"):
            rest = rest[9:]
        path = _from_url(rest)
    if path.startswith("~"):
        path = os.path.expanduser(path)
    return path


def _from_url(rest: str) -> str:
    if DRIVE_URL.match(rest):  # file:///C:/folder
        return rest[1:]
    return rest if rest.startswith("/") else "//" + rest  # file:///home/..., file://server/share
