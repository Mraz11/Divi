# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A comparison with an earlier flight as the analysis summary holds it (fictional)."""

COMPARED = {
    "earlier": "D:/flights/2026-06/maps",
    "alignment": {"ok": True, "lod_m": 0.12, "note": "lined up on 4000 cells: moved 1.1 m"},
    "raised_m2": 820.0,
    "lowered_m2": 140.0,
    "raised_m3": 1650.0,
    "lowered_m3": 95.0,
    "transitions": {
        "water_to_land_m2": 300.0,
        "land_to_water_m2": 40.0,
        "trees_lost_m2": 0.0,
        "trees_gained_m2": 610.0,
    },
    "water_levels": [
        {
            "body": 1,
            "kind": "pond or lake",
            "now_m": 4.7,
            "then_m": 4.2,
            "change_m": 0.5,
            "beyond_noise": True,
        },
    ],
    "colour": {
        "match": {"ok": True, "r2": [0.95, 0.97, 0.93], "note": "colours matched"},
        "lod_points": 1.8,
        "greener_m2": 2400.0,
        "paler_m2": 150.0,
    },
}
