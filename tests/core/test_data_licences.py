# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from avispria.core.data_licences import (
    ALLOWED,
    CHECK,
    KNOWN,
    REFUSED,
    Source,
    attribution,
    canonical,
    judge,
)


def test_licence_names_are_read_however_they_are_written() -> None:
    assert canonical("CC-BY-4.0") == canonical("cc by 4.0") == "cc-by-4.0"
    assert canonical("CC BY-NC 4.0") == "cc-by-nc-4.0" and canonical("ODbL-1.0") == "odbl-1.0"
    assert canonical("Licence Ouverte / Etalab 2.0") == "etalab-2.0"
    assert canonical("something else") is None


def test_only_licences_that_allow_a_paid_model_pass() -> None:
    found = judge(
        [
            Source("restor/tcd", "CC-BY-4.0", 4000, "Restor, ETH Zurich: OAM-TCD"),
            Source("restor/tcd-nc", "CC BY-NC 4.0", 400),
            Source("restor/tcd-sa", "CC BY-SA 4.0", 100),
            Source("my site", "brodi", 120),
            Source("mystery", "see website", 10),
        ]
    )
    verdicts = {v.source.name: v.verdict for v in found}
    assert verdicts == {"restor/tcd": ALLOWED, "restor/tcd-nc": REFUSED,
                        "restor/tcd-sa": CHECK, "my site": ALLOWED, "mystery": CHECK}  # fmt: skip
    assert "non-commercial" in next(v.why for v in found if v.verdict == REFUSED)


def test_the_known_datasets_carry_their_licences_and_the_tcd_split() -> None:
    assert KNOWN["restor/tcd"].licence == "cc-by-4.0"
    assert KNOWN["restor/tcd-nc"].licence == "cc-by-nc-4.0"
    assert "imagenet" in KNOWN and judge([Source("imagenet", "")])[0].verdict == REFUSED


def test_cc_by_sources_are_credited() -> None:
    text = attribution(judge([Source("restor/tcd", "CC-BY-4.0", 4000),
                              Source("my site", "private", 10)]))  # fmt: skip
    assert "OAM-TCD" in text and "CC BY 4.0" in text and "my site" not in text
