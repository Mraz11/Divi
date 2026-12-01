# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from dataclasses import replace

import pytest

from avispria.core.processing import PRESETS, build_options, plan_resize

ALL = frozenset(
    {
        "dsm",
        "dtm",
        "fast-orthophoto",
        "pc-quality",
        "pc-skip-geometric",
        "feature-quality",
        "auto-boundary",
        "rolling-shutter",
        "skip-3dmodel",
    }
)


def test_standard_preset_for_electronic_shutter() -> None:
    p = build_options("standard", ALL, electronic_shutter=True)
    assert p.options == {
        "dsm": True,
        "dtm": True,  # the ground model: canopy height needs it
        "pc-quality": "medium",
        "pc-skip-geometric": True,  # one pass over the depth maps (divi bench)
        "feature-quality": "high",
        "auto-boundary": True,
        "skip-3dmodel": True,  # the textured 3D model is not used, and takes the most memory
        "rolling-shutter": True,
    }
    assert p.dropped == []
    assert any("rolling-shutter" in n for n in p.notes)


def test_fast_preset_skips_3d_and_mechanical_shutter_has_no_correction() -> None:
    p = build_options("fast", ALL, electronic_shutter=False)
    assert p.options["fast-orthophoto"] is True and "dsm" not in p.options
    assert "rolling-shutter" not in p.options


def test_unsupported_options_are_dropped_not_sent() -> None:
    p = build_options("detailed", frozenset({"dsm", "pc-quality"}), electronic_shutter=True)
    assert set(p.options) == {"dsm", "pc-quality"}
    assert set(p.dropped) == {
        "dtm",
        "feature-quality",
        "auto-boundary",
        "skip-3dmodel",
        "rolling-shutter",
    }


def test_unknown_preset() -> None:
    with pytest.raises(ValueError, match="preset"):
        build_options("ultra-max", ALL, electronic_shutter=False)  # type: ignore[arg-type]


def test_presets_are_described() -> None:
    assert set(PRESETS) == {"fast", "standard", "detailed"}
    assert all(p.description for p in PRESETS.values())


def test_resize_plan() -> None:
    assert plan_resize(8064, 6048, 12.2) == (4032, 3024)  # 48 MP -> 12 MP, same aspect
    assert plan_resize(4032, 3024, 12.2) is None  # already small enough
    assert plan_resize(8064, 6048, None) is None  # full resolution requested
    w, h = plan_resize(5472, 3648, 12.2) or (0, 0)  # 20 MP 3:2
    assert w * h <= 12.2e6 and abs(w / h - 1.5) < 0.01


def test_output_resolution_follows_the_photos_gsd() -> None:
    supported = ALL | {"orthophoto-resolution", "dem-resolution"}
    p = build_options("standard", supported, electronic_shutter=False, gsd_cm=1.89)
    assert p.options["orthophoto-resolution"] == pytest.approx(1.9)  # rounded up to 0.1 cm
    assert p.options["dem-resolution"] == pytest.approx(3.8)  # 2x GSD
    detailed = build_options("detailed", supported, electronic_shutter=False, gsd_cm=1.89)
    assert detailed.options["dem-resolution"] == pytest.approx(3.8)
    assert p.options["pc-skip-geometric"] is True and "pc-skip-geometric" not in detailed.options
    fast = build_options("fast", supported, electronic_shutter=False, gsd_cm=1.89)
    assert fast.options["orthophoto-resolution"] == pytest.approx(1.9)
    assert "dem-resolution" not in fast.options  # no surface model in fast
    assert any("1.9 cm/px" in n for n in p.notes)


def test_without_gsd_the_engine_defaults_stay() -> None:
    supported = ALL | {"orthophoto-resolution", "dem-resolution"}
    p = build_options("standard", supported, electronic_shutter=False, gsd_cm=None)
    assert "orthophoto-resolution" not in p.options and "dem-resolution" not in p.options


def test_effective_gsd_after_resizing() -> None:
    from avispria.core.processing import effective_gsd_cm

    assert effective_gsd_cm(1.0, native_mp=48.8, processing_mp=12.2) == pytest.approx(2.0)
    assert effective_gsd_cm(1.89, native_mp=9.0, processing_mp=9.0) == pytest.approx(1.89)


def test_no_preset_makes_the_textured_3d_model() -> None:
    for name in ("standard", "detailed"):
        assert build_options(name, ALL, electronic_shutter=False).options["skip-3dmodel"] is True


def test_the_depth_maps_go_where_the_engine_can_make_them() -> None:
    from avispria.core.processing import for_graphics

    supported = ALL | {"no-gpu"}
    opts = build_options("standard", supported, electronic_shutter=False)
    assert for_graphics(opts, (), supported) is opts  # cards not known: ODM decides
    intel = for_graphics(opts, ("Intel(R) Iris(R) Xe Graphics",), supported)
    assert intel.options["no-gpu"] is True
    assert "the processor makes the depth maps" in intel.notes[-1]
    amd = for_graphics(opts, ("AMD Radeon(TM) Graphics",), supported)
    assert amd.options["no-gpu"] is True
    card = for_graphics(opts, ("Intel(R) UHD Graphics", "NVIDIA GeForce RTX 3050"), supported)
    assert "no-gpu" not in card.options
    assert card.notes[-1] == "depth maps on the graphics card (NVIDIA GeForce RTX 3050)"
    assert for_graphics(opts, ("Intel(R) UHD Graphics",), ALL) is opts  # an engine without it
    chosen = replace(opts, options={**opts.options, "no-gpu": False})  # divi bench chose
    assert for_graphics(chosen, ("Intel(R) UHD Graphics",), supported) is chosen
