import time

import pytest

from bullpen.manager.manager import DISPATCH
from bullpen.project.hear import Heard, asked_count, extend, hear, means_picked, wants_another, wants_several

ROWS = [
    (
        "new",
        (),
        [
            "I want this project: a page where my chess club can sign up",
            "I want this project a snake game with a scoreboard",
            "I want a project that tracks my plants",
            "build me a budget app",
            "can you build me a budget app?",
            "hey manager, please make me a small website for my band",
            "start a team for tidepool: make the import faster",
            "get a team on tidepool and fix the failing tests",
            "put a team of 3 on tidepool, make the import twice as fast",
            "hire some people to build a snake game",
            "hire 3 workers for a new project called plant-log",
            "I want another project: a recipe box",
            "I would like this project: a snake game",
            "id like a project: a snake game",
            "I want these projects: a snake game and a chess game",
        ],
    ),
    (
        "maybe",
        (),
        [
            "build a budget app",
            "I need a tool to rename my photos and a team",
            "I want this project finished by Friday",
            "I want this project to be finished by Friday",
            "I want this project to load faster",
            "I need this project to stop crashing",
            "I want this project, harbor, to use tabs",
        ],
    ),
    (
        "no",
        (),
        [
            "tell the team to stop using tabs",
            "I want the project page to load faster",
            "everyone, stop and commit your work",
            "who is stuck?",
            "don't start a project",
            "how do I start a project?",
            "start 2 codex agents in tidepool: fix the docs",
            "stop the team",
            "add another worker",
        ],
    ),
    (
        "stop",
        ("harbor",),
        [
            "stop the team",
            "stop the harbor team",
            "Stop the project.",
            "please close harbor",
            "stop the team please",
            "stop the team now, please!",
            "stop all teams",
            "cancel the team",
            "please stop the whole team",
            "stop that team immediately",
            "stop the project and close the windows",
            "close the windows of the team",
        ],
    ),
    (
        "no",
        ("harbor",),
        [
            "stop all other teams",
            "close the window of harbor",
            "stop the team from using tabs",
            "don't stop the team",
            "tell the team to stop using tabs",
            "add a session timeout to the login page",
            "add a worker thread pool to the importer",
            "add an agent header to the requests",
            "add a session to the login page",
            "add an agent to the list",
            "give me an agent count",
            "i need a worker thread that polls the queue",
            "start 2 codex agents in tidepool: fix the docs",
            "start a claude agent in tidepool",
            "send a worker to tidepool",
        ],
    ),
    (
        "status",
        ("harbor",),
        [
            "status of the project",
            "how is the project going?",
            "what's the status of harbor?",
            "how is the harbor team doing",
            "status",
        ],
    ),
    (
        "add",
        ("harbor",),
        [
            "add another worker",
            "add another worker who writes the docs",
            "hire one more codex agent for the tests",
            "add 2 more workers",
            "Add a worker to harbor who writes the docs",
            "add someone who writes the docs",
            "start 2 codex agents: fix the docs",
            "add a claude session for the tests",
            "add a worker to write the docs",
        ],
    ),
    ("join", ("harbor",), ["join the parts", "put the pieces together", "join the parts please"]),
    ("rest", ("harbor",), ["start the rest", "start the others please", "start the rest again"]),
    ("new", ("harbor",), ["I want another project: a recipe box", "build me a budget app"]),
]


@pytest.mark.parametrize("kind, live, text", [(k, live, t) for k, live, texts in ROWS for t in texts])
def test_what_the_words_mean(kind, live, text):
    assert hear(text, live).kind == kind


def test_the_named_team_is_found_in_either_spelling():
    live = ["plant-log", "harbor"]
    assert hear("stop the plant log team", live) == Heard("stop", "plant-log")
    assert hear("stop the team", live) == Heard("stop", None)
    assert hear("add another worker to harbor", live) == Heard("add", "harbor")
    assert hear("stop the shop team", live).kind == "no"


def test_all_teams_are_meant_only_if_the_words_say_so():
    live = ["pier", "harbor"]
    assert hear("stop all teams", live) == Heard("stop", every=True)
    assert hear("status", live) == Heard("status", every=True)
    assert hear("stop the team", live) == Heard("stop")


def test_an_agent_for_another_project_is_none_for_the_live_team():
    projects = ["harbor", "tidepool", "docs"]
    for text in ("hire an agent for tidepool", "start 1 claude agent to fix the import in tidepool"):
        assert hear(text, ["harbor"], (), projects).kind == "no"
        assert hear(text, ["harbor"]).kind == "add"
    assert hear("add another worker for docs", ["harbor"], (), projects).kind == "add"
    assert hear("get an agent for harbor", ["harbor"], (), projects) == Heard("add", "harbor")


def test_several_projects_at_once():
    assert wants_several("I want these projects: a snake game and a chess game")
    assert not wants_several("I want this project: a list of my projects")


def typed(text, acted=False):
    return {"text": text, "already_acted_on": acted}


def test_the_reply_to_a_question_belongs_to_the_wish():
    wish = typed("I want a project that")
    assert hear("a snake game", (), [wish]).kind == "new"
    assert hear("no, forget it", (), [wish]).kind == "no"
    assert hear("a snake game", (), [typed("I want a project that", acted=True)]).kind == "no"
    assert hear("a snake game", (), [wish, typed("hm"), typed("well")]).kind == "no"


def test_the_picked_agent_is_meant_unless_a_team_is():
    assert means_picked("build me a page")
    assert not means_picked("I want this project: a page") and not means_picked("get a team on tidepool")
    assert means_picked("add a worker") and not means_picked("add a worker to harbor", ["harbor"])


@pytest.mark.parametrize(
    "words, count",
    [
        ("put a team of 3 on tidepool", 3),
        ("a 4 person team for harbor", 4),
        ("hire three workers to build a game", 3),
        ("start 2 codex agents for a new project", 2),
        ("hire 5 people to build a game", 5),
        ("build me a game for 4 players", None),
        ("build me a planner for 3 people", None),
        ("build me a rota for 6 workers", None),
        ("hire some people to build a game", None),
        ("a team of 7 for harbor", 7),
        ("Start a team for this new project: a planner for a team of 8 agents", None),
        ("Start a team for this new project: a planner for a team of 8 agents. Hire 3 agents.", 3),
        ("Start another team for harbor: a game. Use a mix of tools. Hire 4 agents.", 4),
    ],
)
def test_only_the_number_of_agents_counts(words, count):
    assert asked_count(words) == count


def test_a_second_team_has_to_be_asked_for():
    for text in (
        "start another team for it",
        "I want another project: a box",
        "also build me a box",
        "build it beside it",
    ):
        assert wants_another(text)
    assert not wants_another("build me a site that also has a shop") and not wants_another("I want this project: a box")


def test_the_model_only_gets_a_yes_or_no():
    call = extend(DISPATCH)
    assert call.schema["properties"]["project"] == {"type": "boolean"} and "project" in call.schema["required"]
    assert "project" not in DISPATCH.schema["properties"]


def test_long_words_do_not_hold_up_the_manager():
    began = time.monotonic()
    for text in (
        "start a " * 500,
        "build me a " * 360,
        "a new " * 650,
        "get a team " * 360,
        "2 " * 2000,
        "i want " * 570,
        "stop the team" + " now" * 900,
        "status" + " " * 3900 + "x",
        "add a worker " * 300,
    ):
        hear(text, ("harbor",))
        asked_count(text)
        wants_another(text)
    assert time.monotonic() - began < 5
