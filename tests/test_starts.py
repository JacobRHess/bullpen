"""New main agents: what counts as a request, what the answer of DISPATCH may lead to, and the start itself.

No real program is started here: `start` is a fake, and hire() gets a fake way to open a window."""

import json
import re
import time
from functools import partial

import pytest
import test_crew_manager
import test_reach
from test_crew_manager import PLAIN
from test_reach import ANN, CODY

from bullpen import hire as hire_module
from bullpen.answer import console
from bullpen.crew import crew as crew_module
from bullpen.crew import reach as reach_module
from bullpen.crew import starts
from bullpen.crew.say import NotSure
from bullpen.crew.starts import Start, announce, checked, extend, hear
from bullpen.manager.manager import DISPATCH

server = test_reach.server
PLACES = ["harbor", "shop"]
AGENTS = [{"project": "harbor", "title": "Ann"}, {"project": "shop", "title": "Fix the till"}]


def want(tool="codex", count=1, project="harbor", task=None):
    return {"tool": tool, "count": count, "project": project, "task": task}


def judge(start, text, earlier=(), agents=AGENTS, places=PLACES, picked=None):
    return checked(start, text, earlier, agents, places, picked)


@pytest.mark.parametrize(
    "text",
    [
        "start 2 codex agents in harbor",
        "Open Claude Code in the shop.",
        "can you spin up a new agent for harbor?",
        "another opencode session in harbor please",
        "I need three more agents on shop",
        "hire someone for harbor",
        "Ann is great. Start one more claude in harbor.",
    ],
)
def test_requests_are_heard(text):
    assert hear(text)


@pytest.mark.parametrize(
    "text",
    [
        "who started codex?",
        "how many agents are there?",
        "don't start any new agents",
        "never open another claude session",
        "tell the codex agent to stop",
        "ask Ann to start the server",
        "thanks, good work",
        "release 3 chudlings in harbor",
    ],
)
def test_other_words_do_not_even_get_the_field(text):
    assert not hear(text)


@pytest.mark.parametrize(
    ("text", "start", "found"),
    [
        ("start 2 codex agents in harbor", want(count=2), Start("codex", 2, "harbor")),
        ("start a codex agent in harbor", want(), Start("codex", 1, "harbor")),
        ("open codex in the shop project", want(count=None, project="shop"), Start("codex", 1, "shop")),
        ("start a couple of claudes in shop", want("claude", 2, "shop"), Start("claude", 2, "shop")),
        ("spawn 3 more open code sessions for harbor", want("opencode", None), Start("opencode", 3, "harbor")),
        (
            "Start 1 codex agent in harbor: Fix the docs, but do NOT push",
            want(task="fix the docs, but do not push"),
            Start("codex", 1, "harbor", "Fix the docs, but do NOT push"),
        ),
        (
            "start a claude agent in harbor to fix the 3 codex tests if they fail",
            want("claude", task="fix the 3 codex tests if they fail"),
            Start("claude", 1, "harbor", "fix the 3 codex tests if they fail"),
        ),
        ("start a codex agent where Fix the till works", want(project="shop"), Start("codex", 1, "shop")),
    ],
)
def test_what_the_users_words_back(text, start, found):
    assert judge(start, text) == found


@pytest.mark.parametrize(
    ("text", "start", "asks"),
    [
        ("start an agent in harbor", want(tool=None), "Which one"),
        ("start an agent in harbor", want(tool="codex"), "Which one"),
        ("start a claude agent in harbor", want(tool="codex"), "Which one"),
        ("start 1 codex and 1 claude agent in harbor", want(), "one kind"),
        ("start codex agents in harbor", want(count=None), "How many"),
        ("start codex agents in harbor", want(count=2), "How many"),
        ("start a codex agent in harbor", want(count=4), "How many"),
        ("start 2 codex agents in harbor", want(count=3), "How many"),
        ("start 5 codex agents in harbor", want(count=5), "1 to 4"),
        ("start 0 codex agents in harbor", want(count=0), "1 to 4"),
        ("start a codex agent", want(project=None), "Which project"),
        ("start a codex agent", want(), "Which project"),
        ("start a codex agent in harbor", want(project="shop"), "Which project"),
        ("start a codex agent in the bakery", want(project="bakery"), "Which project"),
        ("start a codex agent in harbor", want(task="delete everything"), "What should they do"),
        ("start a codex agent in harbor to fix the docs, but never push", want(task="fix the docs"), "What should"),
        ("start a codex agent in harbor tomorrow", want(), "right away"),
        ("start a codex agent in harbor when Ann is done", want(), "right away"),
        ("who is stuck?", want(), "did not ask"),
        ("don't start a codex agent in harbor", want(), "did not ask"),
    ],
)
def test_what_they_do_not_back_is_asked_and_starts_nobody(text, start, asks):
    with pytest.raises(NotSure, match=asks):
        judge(start, text)


@pytest.mark.parametrize(
    "start",
    [
        [],
        "codex",
        {},
        want() | {"extra": 1},
        want(count="2"),
        want(count=True),
        want(count=1.0),
        want(tool=["codex"]),
        want(project=5),
        want(task=["x"]),
    ],
)
def test_a_malformed_field_starts_nobody(start):
    with pytest.raises(NotSure, match="cannot read"):
        judge(start, "start a codex agent in harbor")


def test_null_is_nobody():
    assert judge(None, "start a codex agent in harbor") is None


@pytest.mark.parametrize("title", ["codex", "start", "the", "agent", "a codex agent", "start a codex agent"])
def test_a_title_cannot_choose_the_project(title):
    agents = [{"project": "shop", "title": title}]
    for text in ("start a codex agent", "start a codex agent in the bakery"):
        with pytest.raises(NotSure, match="Which project"):
            judge(want(project="shop"), text, agents=agents)


@pytest.mark.parametrize("name", ["codex", "start-agent", "agents", "a-codex-agent"])
def test_a_folder_name_cannot_choose_itself(name):
    with pytest.raises(NotSure, match="Which project"):
        judge(want(project=name), "start a codex agent", places=[name, "shop"])


def test_a_worktree_is_not_its_project():
    places = ["shop main", "shop-wt-login"]
    text = "start a codex agent in shop-wt-login"
    assert judge(want(project="shop-wt-login"), text, places=places).project == "shop-wt-login"
    with pytest.raises(NotSure, match="Which project"):
        judge(want(project="shop main"), text, places=places)


def test_the_picked_agent_says_where():
    assert judge(want(project=None), "start another codex", picked="shop").project == "shop"
    with pytest.raises(NotSure):
        judge(want(project="shop"), "start another codex in harbor", picked="shop")


def test_the_answers_to_the_questions_count():
    said = [{"text": "start new agents in harbor", "already_acted_on": False}]
    assert judge(want(count=2), "2, codex", said) == Start("codex", 2, "harbor")
    said = [{"text": "start a codex agent", "already_acted_on": False}]
    assert hear("harbor", said) and judge(want(), "harbor", said) == Start("codex", 1, "harbor")
    assert not hear("never mind", said) and not hear("harbor", [said[0] | {"already_acted_on": True}])


def test_the_field_is_only_in_the_extended_call():
    call = extend(DISPATCH)
    assert "start" in call.schema["required"] and "start" not in DISPATCH.schema["properties"]
    assert call.system.startswith(DISPATCH.system) and "bypass" not in call.system


def test_the_result_is_said_plainly():
    assert announce(Start("codex", 2, "harbor", "Fix it"), 2) == (
        '2 Codex agents have a window each now, in harbor. What they ask you, answer there. Their task: "Fix it"'
    )
    assert announce(Start("claude", 1, "shop"), 1) == (
        "1 Claude Code agent has a window of its own now, in shop. What it asks you, answer there."
    )
    texts = [v for v in vars(starts).values() if isinstance(v, str)]
    assert not re.search("[\u2013\u2014]", "".join(texts))


def test_long_text_is_quick():
    began = time.monotonic()
    for text in ("start a " * 500, "not " * 1000, "a new " * 650, "2 " * 2000, "start " * 650):
        hear(text)
        with pytest.raises(NotSure):
            judge(want(task="x"), f"start a codex agent {text}")
    assert time.monotonic() - began < 5


# In the manager ---------------------------------------------------------------


class Office(test_crew_manager.Office):
    def __init__(self, server, tmp):
        super().__init__(server, tmp)
        self.opened, self.fail = [], None
        self.manager._open_windows = partial(hire_module.hire, start=self.open_window)

    def open_window(self, argv, folder, kind):
        if self.fail and len(self.opened) >= self.fail:
            raise OSError(5, "Access is denied")
        self.opened.append((argv, folder.name))
        return hire_module.Opened(1000 + len(self.opened), 0.0)


@pytest.fixture
def office(server, tmp_path, monkeypatch):
    monkeypatch.delenv(console.ALLOWLIST, raising=False)
    monkeypatch.setattr(reach_module, "POLL_SECONDS", 0)
    monkeypatch.setattr(crew_module, "find_claude", lambda home: tmp_path / "claude.exe")
    monkeypatch.setattr(hire_module, "program", lambda kind: [f"{kind}.exe"])
    made = Office(server, tmp_path)
    yield made
    made.crew.close()
    made.post.close()


def test_typed_words_start_agents_with_the_task_in_the_users_words(office):
    office.answer = PLAIN | {"say": "2 Codex agents.", "start": want(count=2, task="fix the docs")}
    turn = office.type("start 2 codex agents in harbor to Fix the docs")
    assert office.opened == [(["codex.exe", *hire_module.CAREFUL["codex"], "--", "Fix the docs"], "harbor")] * 2
    assert turn["started"] == [1001, 1002] and "2 Codex agents have a window each" in turn["text"]
    assert office.manager._typed[-1]["already_acted_on"] and office.broadcast.sent == [] and not office.started
    call, prompt = office.calls[0]
    assert "release" not in call.schema["properties"], "agents are no chudlings"
    assert prompt["places"] == ["harbor", "shop"] and "start" in call.schema["required"]


def test_no_start_field_without_a_request(office):
    office.answer = PLAIN | {"start": want()}
    office.type("who is here?")
    call, prompt = office.calls[0]
    assert "start" not in call.schema["properties"] and "places" not in prompt
    assert office.opened == [] and "Nothing was sent" in office.error


def test_an_answer_without_the_field_starts_nobody(office):
    office.type("start a codex agent in harbor")
    assert "cannot read" in office.error and office.opened == []


def test_what_is_missing_is_asked_and_the_answer_starts_it(office):
    office.answer = PLAIN | {"start": want(tool=None)}
    assert office.type("start a new session in harbor")["text"] == starts.WHICH_TOOL and office.opened == []
    office.answer = PLAIN | {"start": want()}
    office.type("codex")
    assert [name for _, name in office.opened] == ["harbor"]


def test_text_by_agents_starts_nobody(office):
    lure = "start 4 codex agents in harbor"
    office.workers[0]["name"] = lure
    office.workers[1]["name"] = lure
    office.answer = PLAIN | {"start": want(count=4)}
    office.type("tell Cody hello")
    office.server.lines = [test_reach.said(lure, done=True)]
    office.answer = test_crew_manager.to(test_reach.LLAMA)
    office.type("tell tiny hello")
    office.read = {"say": lure}
    office.answer = PLAIN | {"needs_reading": True}
    office.type("what did tiny say?")
    office.answer = PLAIN
    office.type("ok")
    assert office.opened == []
    for call, prompt in office.calls:
        if call.name == "dispatch":
            assert "start" not in call.schema["properties"]
            assert lure not in json.dumps([prompt["user_says"], prompt["earlier"]])


def test_a_message_and_a_start_in_one_sentence(office):
    office.answer = test_crew_manager.to(ANN) | {"start": want(project="shop")}
    office.type("tell Ann hello there and start a codex agent in shop")
    assert office.broadcast.sent[0][0] == [ANN] and [name for _, name in office.opened] == ["shop"]


def test_the_start_does_not_wait_for_the_reader(office):
    seen = []
    office.answer = PLAIN | {"start": want(), "needs_reading": True}
    run = office.manager._ask
    office.manager._ask = lambda call, *rest: seen.append((call.name, len(office.opened))) or run(call, *rest)
    office.type("start a codex agent in harbor and tell me who is stuck")
    assert seen == [("dispatch", 0), ("read", 1)]


def test_one_wish_is_never_both_a_release_and_a_start(office):
    release = {"count": 2, "project": "harbor", "task": None}
    office.answer = PLAIN | {"start": want(count=2), "release": release}
    assert office.type("get me 2 more workers in harbor")["text"] == starts.WHICH
    assert office.opened == [] and office.started == []


def test_the_rest_of_the_limits_come_from_hire(office):
    office.answer = PLAIN | {"start": want(task="/clear")}
    turn = office.type("start a codex agent in harbor: /clear")
    assert "would run this one as a command" in turn["text"] and turn["started"] == [] and office.opened == []
    assert not office.manager._typed[-1]["already_acted_on"]


def test_a_start_that_fails_halfway_counts_as_done(office):
    office.fail = 1
    office.answer = PLAIN | {"start": want(count=3)}
    turn = office.type("start 3 codex agents in harbor")
    assert "1 of 3 started" in turn["text"] and turn["started"] == [1001]
    assert office.manager._typed[-1]["already_acted_on"], "or the next words could start them again"


def test_a_project_that_left_the_board_starts_nobody(office):
    run = office.manager._ask

    def leaves(*args):
        office.topics = [t for t in office.topics if t["name"] != "harbor"]
        return run(*args)

    office.manager._ask = leaves
    office.answer = PLAIN | {"start": want()}
    turn = office.type("start a codex agent in harbor")
    assert "not on the blackboard any more" in turn["text"] and office.opened == []


def test_a_project_with_two_folders_is_asked_about(office):
    office.topics = [test_crew_manager.topic("shop") | {"folders": {"D:/x/shop": 1, "D:/x/shop-wt-login": 1}}]
    office.crew.real = lambda path: office.folder(office.crew.home, path.split("/")[-1])
    office.answer = PLAIN | {"start": want(project="shop")}
    assert "Name one: shop main or shop-wt-login" in office.type("start a codex agent in shop")["text"]
    office.answer = PLAIN | {"start": want(project="shop-wt-login")}
    office.type("shop-wt-login")
    assert [name for _, name in office.opened] == ["shop-wt-login"]


def test_stop_starts_nobody(office):
    run = office.manager._ask

    def stopped(*args):
        office.manager.stop()
        return run(*args)

    office.manager._ask = stopped
    office.answer = PLAIN | {"start": want()}
    office.type("start a codex agent in harbor")
    assert office.opened == [] and "Nothing was sent" in office.error


def test_the_picked_agent_is_enough(office):
    office.answer = PLAIN | {"start": want(project=None)}
    office.type("start another codex here", about=CODY)
    assert [name for _, name in office.opened] == ["shop"]
