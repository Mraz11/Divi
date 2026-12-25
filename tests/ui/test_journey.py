# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from pathlib import Path
from types import SimpleNamespace

import pytest
from nicegui.testing import User

from avispria.app.ui.journey import (
    STEPS,
    nav_items,
    nav_label,
    neighbours,
    phase_steps,
    place,
    ready,
    screens,
    step_for,
)
from avispria.app.ui.state import STATE
from avispria.core.pipeline import ENGINES, TOTAL
from uihelpers import eventually

pytestmark = [pytest.mark.anyio, pytest.mark.nicegui_main_file("tests/ui/ui_main.py")]

ORDER = [
    "/plan",
    "/phone",
    "/fly",
    "/check",
    "/process",
    "/analyse",
    "/export",
    "/figure",
    "/report",
]
PHASE_NAV = ["Before the flight", "Flight", "After the flight"]
PLACES = [
    "Before the flight, step 1 of 2",
    "Before the flight, step 2 of 2",
    "Flight, step 1 of 1",
    *(f"After the flight, step {n} of 6" for n in range(1, 7)),
]


def test_the_journey_is_the_pipeline_in_the_order_a_project_goes() -> None:
    assert [s.path for s in STEPS] == ORDER
    assert [s.number for s in STEPS] == [1, 2, 2, 3, 4, 5, 6, 6, 7]  # Mission, Export: two
    assert TOTAL == 7 == len(ENGINES)
    assert [s.engine for s in STEPS] == [
        "plan",
        "mission",
        "mission",
        "photos",
        "reconstruct",
        "analyse",
        "export",
        "export",
        "report",
    ]
    assert [s.phase for s in STEPS] == ["before"] * 2 + ["flight"] + ["after"] * 6
    assert [place(s) for s in STEPS] == PLACES
    assert nav_items()[0] == ("Home", "/", "")
    assert [label for label, _, _ in nav_items()[1:]] == PHASE_NAV
    assert [path for _, path, _ in nav_items()[1:]] == ["/plan", "/fly", "/check"]
    assert [label for label, _, _ in nav_items(maps_only=True)] == [
        s.title for s in screens(maps_only=True)
    ]
    assert [s.path for s in screens(maps_only=True)] == ORDER[4:]
    assert [s.path for s in phase_steps("after", maps_only=True)] == ORDER[4:]
    assert place(STEPS[4], maps_only=True) == "After the flight, step 1 of 5"
    assert step_for("Fly") is STEPS[2] and step_for("Home") is None and step_for("nonsense") is None
    assert all(s.what.strip().endswith(".") for s in STEPS)
    assert neighbours(STEPS[0]) == (None, STEPS[1]) and neighbours(STEPS[-1]) == (STEPS[-2], None)
    assert neighbours(STEPS[4], maps_only=True) == (None, STEPS[5])


@pytest.mark.parametrize("path", ORDER)
async def test_every_screen_says_which_step_it_is_and_links_back_and_forward(
    user: User, path: str
) -> None:
    at = ORDER.index(path)
    step = STEPS[at]
    await user.open(path)
    await user.should_see(PLACES[at])
    await user.should_see(step.what)
    user.find(marker="journey-bar")
    user.find(marker="step-status")
    if at > 0:
        await user.should_see(f"Back: {nav_label(STEPS[at - 1])}")
        user.find(marker="back-button")
        user.find(marker="back-step-button")
    else:
        with pytest.raises(AssertionError):
            user.find(marker="back-button")
    if at + 1 < len(STEPS):
        word = "Next" if ready(step) else "Skip to"  # nothing is done in this test
        await user.should_see(f"{word}: {nav_label(STEPS[at + 1])}")
        await user.should_see("When you are done here")
        user.find(marker="forward-button")
        user.find(marker="next-step-button")
    else:
        await user.should_see("That is the whole journey")
        await user.should_see("Start a new project")


@pytest.mark.parametrize("index", range(8))
async def test_next_goes_to_the_next_screen_and_back_returns(user: User, index: int) -> None:
    await user.open(ORDER[index])
    user.find(marker="next-step-button").click()
    await user.should_see(f"Back: {nav_label(STEPS[index])}", retries=100)  # only there
    user.find(marker="back-button").click()
    await user.should_see(f": {nav_label(STEPS[index + 1])}", retries=100)
    await user.should_not_see(f"Back: {nav_label(STEPS[index])}")


async def test_the_last_step_offers_a_new_project(user: User, tmp_path: Path) -> None:
    mission = tmp_path / "divi_01.kmz"
    mission.write_bytes(b"kmz")
    STATE.last_plan_files = [str(mission)]
    STATE.maps_folder = str(tmp_path)
    await user.open("/report")
    user.find(marker="next-step-button").click()
    await user.should_see("Start a new project?", retries=100)
    user.find(marker="new-project-confirm").click()
    await eventually(lambda: STATE.last_plan_files == [] and STATE.maps_folder == "")
    assert mission.is_file()  # nothing is deleted


async def test_the_top_bar_has_every_engine_marks_the_current_one_and_what_is_done(
    user: User, tmp_path: Path
) -> None:
    from nicegui import ui

    mission = tmp_path / "a.kmz"
    mission.write_bytes(b"x")
    STATE.last_plan_files = [str(mission)]
    await user.open("/phone")
    bar = [e for e in user.find(kind=ui.link).elements if "av-nav" in e.classes]
    assert {e.text for e in bar} == {"Home", *PHASE_NAV}  # their order: the data test above
    assert [e.text for e in bar if "av-nav-active" in e.classes] == ["Before the flight"]
    assert [e.text for e in bar if "av-nav-partial" in e.classes] == ["Before the flight"]
    steps = {e.text: e for e in user.find(kind=ui.link).elements if "av-phase-step" in e.classes}
    assert set(steps) == {"1. Plan a flight", "2. Send to DJI Fly"}  # this phase's steps only
    assert "av-phase-step-done" in steps["1. Plan a flight"].classes
    assert "av-phase-step-here" in steps["2. Send to DJI Fly"].classes
    await user.open("/analyse")
    bar = [e for e in user.find(kind=ui.link).elements if "av-nav" in e.classes]
    assert [e.text for e in bar if "av-nav-active" in e.classes] == ["After the flight"]
    await user.open("/fly")
    with pytest.raises(AssertionError):
        user.find(marker="phase-steps")  # the flight is one screen: no list of one
    await user.open("/")
    bar = [e for e in user.find(kind=ui.link).elements if "av-nav" in e.classes]
    assert [e.text for e in bar if "av-nav-active" in e.classes] == ["Home"]


async def test_home_is_where_you_go_from_three_phases_and_a_place_to_start(
    user: User,
) -> None:
    await user.open("/")
    await user.should_see("Welcome to")
    await user.should_see("A project goes in three phases (7 steps)")
    for key, title in (("before", "Before the flight"), ("flight", "Flight"),
                       ("after", "After the flight")):  # fmt: skip
        user.find(marker=f"phase-{key}")
        user.find(marker=f"open-phase-{key}")
        await user.should_see(title)
    for step in STEPS:
        user.find(marker=f"open-{step.path.strip('/')}")
        await user.should_see(step.title)
    user.find(marker="new-project")
    user.find(marker="open-project")
    user.find(marker="setup-card")
    with pytest.raises(AssertionError):
        user.find(marker="check-again")  # the computer check lives on Set up now
    user.find(marker="open-phase-after").click()
    await user.should_see("After the flight, step 1 of 6", retries=100)


async def test_the_fly_screen_says_what_to_check_before_and_during_the_flight(user: User) -> None:
    STATE.last_plan_files = ["a.kmz", "b.kmz", "c.kmz"]
    await user.open("/fly")
    await user.should_see("Your last plan has 3 missions.")
    for text in (
        "Before you leave",
        "If DJI Fly shows different numbers",
        "Global Speed",
        "divi inspect",
        "At the site",
        "spot-check sheet",
        "mraz11.github.io/Divi",
    ):
        await user.should_see(text)
    for text in ("After landing", "avispria "):  # landing belongs to the next phase; old name
        await user.should_not_see(text)
    STATE.last_plan_files = ["a.kmz"]
    await user.open("/fly")
    await user.should_see("Your last plan has 1 mission.")
    STATE.last_plan_files = []
    await user.open("/fly")
    await user.should_not_see("Your last plan has")


def remember(
    tmp_path: Path, *, sample: bool = False, planned: int = 0, sent: int = 0, checked: bool = False
) -> None:
    """Put the project in a state, the way the screens leave it."""
    if sample:
        (tmp_path / "sample.kmz").write_bytes(b"x")
        STATE.sample_mission = str(tmp_path / "sample.kmz")
    plans = []
    for n in range(planned):
        f = tmp_path / f"survey_0{n + 1}.kmz"
        f.write_bytes(b"x")
        plans.append(str(f))
    STATE.last_plan_files = plans
    STATE.last_sent_files = plans[:sent]
    if checked:
        (tmp_path / "photos").mkdir()
        STATE.photo_folder = str(tmp_path / "photos")


async def test_a_new_user_is_sent_to_set_up_first(user: User) -> None:
    await user.open("/")
    await user.should_see("Before your first project")
    await user.should_see("First, once: get your sample mission from the phone")
    await user.should_see("No sample mission yet.")
    with pytest.raises(AssertionError):
        user.find(marker="sample-from-phone")  # Home is not cluttered with set-up
    user.find(marker="next-action-button").click()
    await user.should_see("Your phone and DJI Fly", retries=100)
    user.find(marker="sample-from-phone")
    user.find(marker="check-again")
    await user.should_see("Before you fly")


async def test_getting_the_sample_on_set_up_moves_on_to_planning(
    user: User, fake_phone: SimpleNamespace
) -> None:
    await user.open("/setup")
    with pytest.raises(AssertionError):
        user.find(marker="setup-done-plan").click()  # hidden until the sample is in
    user.find(marker="sample-from-phone").click()
    await user.should_see("Set up is done", retries=200)
    user.find(marker="setup-done-plan").click()
    await user.should_see("Before the flight, step 1 of 2", retries=100)
    await user.open("/")
    await user.should_see("Plan your flight")
    await user.should_see("The sample mission is in place.")


@pytest.mark.parametrize(
    ("state", "title", "step_done", "step_next"),
    [
        ({"sample": True}, "Plan your flight", [], 1),
        ({"sample": True, "planned": 3}, "Send your 3 missions to DJI Fly", [1], 2),
        ({"sample": True, "planned": 3, "sent": 3}, "Fly, then check your photos", [1, 2], 3),
        (
            {"sample": True, "planned": 3, "sent": 3, "checked": True},
            "Make your map or 3D model",
            [1, 2, 3],
            4,
        ),
    ],
    ids=["planned nothing", "planned", "sent", "checked"],
)
async def test_the_start_page_always_says_the_one_next_thing_and_marks_what_is_done(
    user: User,
    tmp_path: Path,
    state: dict,
    title: str,
    step_done: list,
    step_next: int,  # type: ignore[type-arg]
) -> None:
    remember(tmp_path, **state)
    await user.open("/")
    await user.should_see(title)
    target = {1: "plan", 2: "phone", 3: "fly", 4: "process"}[step_next]
    for step in STEPS:
        name = step.path.strip("/")
        card = next(iter(user.find(marker=f"step-{name}").elements))
        assert ("av-note-info" in card.classes) == (name == target)  # only the next one
    for n, name in enumerate(["plan", "phone", "fly"], start=1):
        row = next(iter(user.find(marker=f"step-{name}").elements))
        assert ("av-phase-row-done" in row.classes) == (n in step_done)


async def test_the_next_button_goes_to_the_screen_it_names(user: User, tmp_path: Path) -> None:
    remember(tmp_path, sample=True, planned=2)
    await user.open("/")
    await user.should_see("Next: Send to DJI Fly")
    await user.should_see("Continue")
    user.find(marker="next-action-button").click()
    await user.should_see("Before the flight, step 2 of 2", retries=100)
    await user.should_see("Before you send")


async def test_every_screen_shows_where_its_engine_stands(user: User, tmp_path: Path) -> None:
    remember(tmp_path, sample=True, planned=2)
    status = lambda: next(iter(user.find(marker="step-status").elements))  # noqa: E731
    await user.open("/plan")
    assert status().text == "Done" and status().props["icon"] == "check_circle"
    await user.should_see("2 missions planned")
    await user.open("/phone")
    assert status().text == "Ready to do"
    await user.should_see("Nothing sent yet")
    await user.open("/analyse")
    assert status().text == "Needs an earlier step"


async def test_maps_only_walks_the_four_screens_after_the_flight(user: User) -> None:
    from avispria.app.ui import layout

    layout.MAPS_ONLY["on"] = True
    try:
        await user.open("/process")
        with pytest.raises(AssertionError):
            user.find(marker="back-button")  # nothing before making maps in Dīvi Maps
        await user.should_see("Skip to: Analyse")  # no maps made yet
        await user.should_not_see("Before the flight")
        await user.should_see("After the flight, step 1 of 5")
        await user.open("/report")
        await user.should_see("That is the whole journey")
        await user.should_not_see("Start a new project")
    finally:
        layout.MAPS_ONLY["on"] = False


def test_the_flight_line_is_green_up_to_the_last_finished_step() -> None:
    from avispria.app.ui.layout import last_reached

    keys = ["", "plan", "mission", "photos"]
    assert last_reached(keys, set()) == 0
    assert last_reached(keys, {"plan", "photos"}) == 3  # a gap is still flown over
    assert last_reached(keys, {"nothing"}) == 0


async def test_the_top_bar_marks_where_you_are_and_how_far_the_project_is(
    user: User, tmp_path: Path
) -> None:
    from nicegui import ui

    mission = tmp_path / "a.kmz"
    mission.write_bytes(b"x")
    STATE.last_plan_files = [str(mission)]
    STATE.last_sent_files = [str(mission)]
    await user.open("/check")
    user.find(marker="transect")
    links = {e.text: e for e in user.find(kind=ui.link).elements if "av-nav" in e.classes}
    assert "av-nav-start" in links["Home"].classes
    assert "av-nav-reached" in links["Home"].classes
    assert "av-nav-tip" in links["Before the flight"].classes  # the line ends where it is done
    assert "av-nav-done" in links["Before the flight"].classes
    assert links["After the flight"].props.get("aria-current") == "page"
    assert not {"av-nav-reached", "av-nav-tip"} & set(links["After the flight"].classes)


async def test_next_is_offered_once_the_step_is_done_else_you_may_skip(
    user: User, tmp_path: Path
) -> None:
    await user.open("/plan")
    await user.should_see("Skip to: Send to DJI Fly")  # nothing planned yet
    await user.should_not_see("Next: Send to DJI Fly")
    assert not ready(STEPS[0])
    assert ready(STEPS[2]) and ready(STEPS[6]) and ready(STEPS[7])  # Fly, Export, Map images
    mission = tmp_path / "a.kmz"
    mission.write_bytes(b"x")
    STATE.last_plan_files = [str(mission)]
    await user.open("/plan")
    await user.should_see("Next: Send to DJI Fly")
    await user.should_not_see("Skip to:")
    button = next(iter(user.find(marker="next-step-button").elements))
    assert "outline" not in button.props and "flat" not in button.props  # the way on, solid
