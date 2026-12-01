# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the engine makes again when maps are made again in a folder it worked in before."""

from avispria.core.rerun import STAGE_OF, STAGES, EarlierRun, first_changed, rerun

OPTIONS = {"dsm": True, "dtm": True, "pc-quality": "medium", "dem-resolution": 11.6}
PHOTOS = ["DJI_0001.JPG", "DJI_0002.JPG"]


def test_the_first_step_a_change_reaches() -> None:
    assert first_changed(OPTIONS, dict(OPTIONS)) is None
    assert first_changed(OPTIONS, OPTIONS | {"end-with": "opensfm"}) is None  # how, not what
    assert first_changed(OPTIONS, OPTIONS | {"no-gpu": True}) is None  # the same maps
    assert first_changed(OPTIONS, OPTIONS | {"dem-resolution": 5.8}) == "odm_dem"
    both = OPTIONS | {"dem-resolution": 5.8, "pc-quality": "high"}
    assert first_changed(OPTIONS, both) == "openmvs"
    assert first_changed(OPTIONS, OPTIONS | {"feature-type": "sift"}) == "dataset"  # unknown
    assert first_changed(OPTIONS, {k: v for k, v in OPTIONS.items() if k != "dtm"}) == (
        "odm_georeferencing"
    )
    assert set(STAGE_OF.values()) <= set(STAGES)


def test_what_is_made_again() -> None:
    assert rerun(None, OPTIONS, PHOTOS, resume=False) == ({}, "")
    stopped = EarlierRun(OPTIONS, PHOTOS, finished=False)
    assert rerun(stopped, OPTIONS, list(reversed(PHOTOS)), resume=False) == ({}, "")
    flags, why = rerun(stopped, OPTIONS | {"dem-gapfill-steps": 1}, PHOTOS, resume=True)
    assert flags == {"rerun-from": "odm_dem"} and "camera positions found before are kept" in why
    assert rerun(stopped, OPTIONS | {"min-num-features": 8000}, PHOTOS, resume=False)[0] == {
        "rerun-all": True
    }
    flags, why = rerun(stopped, OPTIONS, ["DJI_0003.JPG"], resume=False)
    assert flags == {"rerun-all": True} and "other photos" in why
    finished = EarlierRun(OPTIONS, PHOTOS, finished=True)
    assert rerun(finished, OPTIONS, PHOTOS, resume=False)[0] == {"rerun-all": True}
    unknown = EarlierRun(None, None, finished=False)
    assert rerun(unknown, OPTIONS, PHOTOS, resume=True) == ({}, "")  # continued as it was
    flags, why = rerun(unknown, OPTIONS, PHOTOS, resume=False)
    assert flags == {"rerun-all": True} and "did not record" in why
