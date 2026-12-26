# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which training data may teach a model that is sold (pure logic; app/training_sources.py
reads the lists).

BrODi's larger sizes are paid, so everything it learns from must allow commercial use. A licence
is ALLOWED (attribution licences, Dīvi's own ``brodi`` tiles), CHECK (share-alike licences, whose
terms may reach a model trained on them, and anything unknown: a lawyer decides) or REFUSED
(non-commercial, research-only, the owner's ``private`` tiles). Attribution licences oblige the
model's documentation to credit their sources (``attribution``).

OAM-TCD is published in three parts by licence (Restor and ETH Zurich): ``restor/tcd`` (CC BY
4.0, about nine tenths), ``restor/tcd-nc`` (CC BY-NC 4.0) and ``restor/tcd-sa`` (CC BY-SA 4.0).
Only the first may be used; the models published with the dataset were trained on the first two
together, so their weights are not a starting point either. Not legal advice: each source's terms
are to be rechecked before training.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

ALLOWED, CHECK, REFUSED = "allowed", "check", "refused"


@dataclass(frozen=True)
class Known:
    title: str
    licence: str  # canonical
    url: str
    credit: str


KNOWN = {
    "restor/tcd": Known("OAM-TCD (CC BY part)", "cc-by-4.0",
                        "https://huggingface.co/datasets/restor/tcd",
                        "Restor, ETH Zurich et al.: OAM-TCD, imagery from OpenAerialMap"),
    "restor/tcd-nc": Known("OAM-TCD (CC BY-NC part)", "cc-by-nc-4.0",
                           "https://huggingface.co/datasets/restor/tcd-nc", ""),
    "restor/tcd-sa": Known("OAM-TCD (CC BY-SA part)", "cc-by-sa-4.0",
                           "https://huggingface.co/datasets/restor/tcd-sa", ""),
    "neontreeevaluation": Known("NeonTreeEvaluation", "cc-by-4.0",
                                "https://zenodo.org/records/5914554",
                                "Weinstein, Marconi and White: Data for the NeonTreeEvaluation "
                                "Benchmark (2022)"),
    "openaerialmap": Known("OpenAerialMap imagery", "cc-by-4.0", "https://openaerialmap.org",
                           "OpenAerialMap contributors"),
    "flair": Known("FLAIR (IGN)", "etalab-2.0", "https://ignf.github.io/FLAIR/", "IGN: FLAIR"),
    "osm": Known("OpenStreetMap", "odbl-1.0", "https://www.openstreetmap.org/copyright",
                 "OpenStreetMap contributors"),
    "imagenet": Known("ImageNet", "research-only", "https://image-net.org", ""),
    "dota": Known("DOTA", "research-only", "https://captain-whu.github.io/DOTA/", ""),
    "loveda": Known("LoveDA", "cc-by-nc-sa-4.0", "https://github.com/Junjue-Wang/LoveDA", ""),
}  # fmt: skip

NAMES = {
    "cc-by-4.0": "CC BY 4.0",
    "cc-by-sa-4.0": "CC BY-SA 4.0",
    "cc-by-nc-4.0": "CC BY-NC 4.0",
    "cc-by-nc-sa-4.0": "CC BY-NC-SA 4.0",
    "cc0-1.0": "CC0 1.0",
    "etalab-2.0": "Etalab Open Licence 2.0",
    "odbl-1.0": "ODbL 1.0",
    "brodi": "shared with Dīvi for training BrODi",
    "private": "private (the owner's own use)",
    "research-only": "research or non-commercial use only",
}
VERDICT = {
    "cc-by-4.0": ALLOWED, "cc0-1.0": ALLOWED, "etalab-2.0": ALLOWED, "brodi": ALLOWED,
    "cc-by-sa-4.0": CHECK, "odbl-1.0": CHECK,
    "cc-by-nc-4.0": REFUSED, "cc-by-nc-sa-4.0": REFUSED, "private": REFUSED,
    "research-only": REFUSED,
}  # fmt: skip
WHY = {
    ALLOWED: "allows commercial use",
    CHECK: "share-alike: its terms may reach a model trained on it; a lawyer decides",
    REFUSED: "non-commercial or private: may not teach a model that is sold",
}


@dataclass(frozen=True)
class Source:
    name: str
    licence: str  # as written
    items: int = 0  # tiles, images or annotations
    credit: str = ""


@dataclass(frozen=True)
class Verdict:
    source: Source
    licence: str | None  # canonical, None when not recognised
    verdict: str
    why: str


def canonical(text: str) -> str | None:
    """The licence's short name, however it is written (None: not recognised)."""
    low = re.sub(r"[\s_/]+", "-", text.strip().lower()).replace("--", "-")
    low = low.replace("attribution", "by").replace("noncommercial", "nc")
    low = low.replace("sharealike", "sa").replace("creative-commons", "cc")
    for name in sorted(NAMES, key=len, reverse=True):
        if low == name or low.startswith(name):
            return name
    if "etalab" in low or "licence-ouverte" in low:
        return "etalab-2.0"
    if low.startswith("odbl"):
        return "odbl-1.0"
    return None


def judge(sources: Sequence[Source]) -> list[Verdict]:
    """Each source's verdict; a known dataset is judged by its published licence."""
    out = []
    for s in sources:
        known = KNOWN.get(s.name.strip().lower())
        licence = known.licence if known is not None else canonical(s.licence)
        if licence is None:
            out.append(Verdict(s, None, CHECK, f"licence not recognised ({s.licence!r})"))
        else:
            out.append(Verdict(s, licence, VERDICT[licence], WHY[VERDICT[licence]]))
    return out


def attribution(verdicts: Sequence[Verdict]) -> str:
    """The credits an attribution licence asks for, one line a source (Markdown)."""
    lines = ["# Training data: sources and credits", ""]
    for v in verdicts:
        if v.verdict != ALLOWED or v.licence in ("brodi", "cc0-1.0"):
            continue
        known = KNOWN.get(v.source.name.strip().lower())
        credit = v.source.credit or (known.credit if known else "") or v.source.name
        title = known.title if known else v.source.name
        url = f" <{known.url}>" if known else ""
        lines.append(f"- {title}: {credit}.{url} Licence: {NAMES[v.licence or '']}.")
    return "\n".join(lines) + "\n"
