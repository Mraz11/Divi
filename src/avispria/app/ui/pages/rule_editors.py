# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Correcting the 3-30-300 rule and checking the symptom candidates on the map.

* **3-30-300**: every building counts as a home unless marked *Not a home* (a shop, a school);
  *Add a home* where the map has no building; *Green space* (drawn) counts whatever its size;
  *Not green space* (drawn) takes out a private lawn or a fenced field; the distance, the
  smallest green space and the canopy target can be changed. Steps in ``edits/rule.json``.
* **Symptoms**: click a crown and say what you saw on the ground: *Symptoms*, *Healthy* or
  *Unsure*. **Next candidate** goes to the next crown the colour rules flagged that is not
  checked yet. Dīvi then reports how often the rules and the checks agree.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, ClassVar

from nicegui import run, ui

from avispria.app import map_edits as me
from avispria.app.edits import EditError
from avispria.app.ui.pages.ground_editor import mark_at
from avispria.app.ui.pages.map_editor import (
    MapEditor,
    Steps,
    collection,
    dot,
    draw_tools,
    near_point,
    ring_feature,
)
from avispria.app.ui.pages.tree_editor import circle, nearest_tree

RULE_DRAW = draw_tools("polygon", "rectangle")
VERDICT_STYLES = {
    "symptoms": {"color": "#F08A5D", "weight": 3, "fillOpacity": 0.25},
    "healthy": {"color": "#7BE08A", "weight": 3, "fillOpacity": 0.25},
    "unsure": {"color": "#C9C9C9", "weight": 3, "fillOpacity": 0.25},
}


class RuleEditor(MapEditor):
    title = "Correct the 3-30-300 inputs"
    name = me.RULE
    modes: ClassVar[dict[str, tuple[str, str, str]]] = {
        "not-home": ("wrong_location", "Not a home", "Click a building that is not a home."),
        "home": ("add_home", "Add a home", "Click where a home is that the map has no roof for."),
        "green": (
            "park",
            "Green space",
            "Draw a green space (a park, a field open to all) with the polygon or square tool.",
        ),
        "not-green": (
            "hide_source",
            "Not green space",
            "Draw an area that is not green space for people (a private lawn, a fenced field).",
        ),
        "remove": ("delete", "Remove a mark", "Click a mark or an area to take it away."),
    }

    def extra(self) -> None:
        self.fields: dict[str, ui.number] = {}
        with ui.expansion("Settings", icon="tune").classes("w-full").mark("rule-settings"):
            for key, (label, unit, low, high) in me.SETTINGS.items():
                self.fields[key] = (
                    ui.number(f"{label}, {unit}", min=low, max=high)
                    .props("outlined dense")
                    .classes("w-full")
                    .mark(f"rule-{key}")
                )
            ui.button("Keep these settings", icon="save", on_click=self._keep).props(
                "no-caps"
            ).mark("rule-keep")

    async def refreshed(self, steps: Steps) -> None:
        kept = me.settings(steps)
        for key, field in self.fields.items():
            field.set_value(kept.get(key, me.DEFAULTS[key]))

    async def _keep(self) -> None:
        try:
            values = {k: f.value for k, f in self.fields.items()}
            step = me.settings_step(
                {k: v for k, v in values.items() if v is None or float(v) != me.DEFAULTS[k]}
            )
        except EditError as exc:
            ui.notify(str(exc), type="warning")
            return
        await self.save([*self.file().steps, step])
        ui.notify("Settings kept.", type="positive")

    def click(self, lon: float, lat: float, steps: Steps) -> Steps | None:
        if self.mode in ("not-home", "home"):
            return [*steps, me.point(self.mode, lon, lat)]
        if self.mode == "remove":
            found = near_point(steps, lon, lat, {"not-home", "home"})
            if found is None:
                found = mark_at([s if "ring" in s else {} for s in steps], lon, lat)
            if found is None:
                ui.notify("No mark there.", type="info")
                return None
            return steps[:found] + steps[found + 1 :]
        return None

    def drawn(self, shape: list[tuple[float, float]], kind: str, steps: Steps) -> Steps | None:
        mode = self.mode if self.mode in ("green", "not-green") else "green"
        self.set_mode(mode)
        return [*steps, me.area(mode, shape)]

    def layers(self, steps: Steps) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
        def rings(kind: str) -> dict[str, Any]:
            return collection([ring_feature(s["ring"]) for s in steps if s.get("kind") == kind])

        def points(kind: str) -> dict[str, Any]:
            return collection(
                [dot(s["lon"], s["lat"], 2.0) for s in steps if s.get("kind") == kind]
            )

        return {
            "green": (rings("green"), {"color": "#7BE08A", "weight": 2, "fillOpacity": 0.2}),
            "not-green": (
                rings("not-green"),
                {"color": "#F08A5D", "weight": 2, "dashArray": "6 4", "fillOpacity": 0.15},
            ),
            "home": (points("home"), {"color": "#5FD3E6", "weight": 2, "fillOpacity": 0.8}),
            "not-home": (points("not-home"), {"color": "#F08A5D", "weight": 2, "fillOpacity": 0.8}),
        }

    def describe(self, steps: Steps) -> str:
        n = {k: sum(s.get("kind") == k for s in steps) for k in self.modes}
        kept = me.settings(steps)
        text = (
            f"{n['not-home']} not a home, {n['home']} home(s) added, {n['green']} green "
            f"space(s) drawn, {n['not-green']} not green space"
        )
        return text + (f"; {len(kept)} setting(s) changed." if kept else ".")


class SymptomEditor(MapEditor):
    title = "Check the candidates"
    name = me.SYMPTOMS
    modes: ClassVar[dict[str, tuple[str, str, str]]] = {
        "symptoms": (
            "error_outline",
            "Symptoms",
            "Click a crown that showed symptoms on the ground.",
        ),
        "healthy": ("check_circle", "Healthy", "Click a crown that was healthy on the ground."),
        "unsure": ("help_outline", "Unsure", "Click a crown you could not judge."),
    }
    after = (
        "Saved, but not in the numbers yet: the agreement between the rules and your checks is "
        "worked out when the analyses run again."
    )

    def extra(self) -> None:
        self.trees: list[dict[str, Any]] = []
        with ui.row().classes("items-center gap-2"):
            ui.button("Next candidate", icon="skip_next", on_click=self._next).props(
                "no-caps outline"
            ).mark("next-candidate")
            self.left = ui.label().classes("text-sm").mark("candidates-left")

    async def refreshed(self, steps: Steps) -> None:
        self.trees = await run.io_bound(_candidates, self.results / "analysis" / "trees.csv")
        flagged = [t for t in self.trees if t["candidate"]]
        self.rmap.shapes(
            f"{self.name}-candidates",
            collection(
                [
                    {
                        "type": "Feature",
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [circle(t["lon"], t["lat"], t["diameter_m"] / 2)],
                        },
                    }
                    for t in flagged
                ]
            ),
            {"color": "#FF4D4D", "weight": 2, "dashArray": "4 3", "fill": False},
        )
        left = [t for t in flagged if self._checked(t, steps) is None]
        self.left.set_text(f"{len(left)} of {len(flagged)} candidates not checked yet.")

    def _checked(self, tree: dict[str, Any], steps: Steps) -> int | None:
        return near_point(
            steps, tree["lon"], tree["lat"], set(self.modes), max(2.0, tree["diameter_m"] / 2)
        )

    def _next(self) -> None:
        steps = self.file().steps
        for t in self.trees:
            if t["candidate"] and self._checked(t, steps) is None:
                self.rmap.fly_to(t["lat"], t["lon"])
                return
        ui.notify("Every candidate is checked.", type="positive")

    def click(self, lon: float, lat: float, steps: Steps) -> Steps | None:
        tree = nearest_tree(self.trees, lon, lat)
        if tree is None:
            ui.notify("No tree there.", type="info")
            return None
        return [*steps, me.verdict(tree["lon"], tree["lat"], self.mode)]

    def layers(self, steps: Steps) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
        return {
            kind: (
                collection(
                    [dot(s["lon"], s["lat"], 1.2) for s in steps if s.get("verdict") == kind]
                ),
                style,
            )
            for kind, style in VERDICT_STYLES.items()
        }

    def describe(self, steps: Steps) -> str:
        n = {k: sum(s.get("verdict") == k for s in steps) for k in me.VERDICTS}
        return (
            f"Checked: {n['symptoms']} with symptoms, {n['healthy']} healthy, {n['unsure']} unsure."
        )


def _candidates(path: Path) -> list[dict[str, Any]]:
    """The trees of ``trees.csv`` with their place, crown and whether the rules flagged them."""
    try:
        with path.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    except OSError:
        return []
    out = []
    for row in rows:
        try:
            out.append(
                {
                    "id": int(row["id"]),
                    "lon": float(row["lon"]),
                    "lat": float(row["lat"]),
                    "diameter_m": float(row.get("crown_diameter_m") or 4.0),
                    "candidate": row.get("symptom_candidate") == "True",
                }
            )
        except (KeyError, ValueError):
            continue
    return out
