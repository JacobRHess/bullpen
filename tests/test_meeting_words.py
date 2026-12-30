import pytest

from bullpen.manager.meeting_words import STOP, STOP_FIRST, NotSure, Wish, hear

HARBOR, PIER, DOCS, LIGHT = "claude:h:1", "claude:p:2", "codex:d", "claude:l:3"
AGENTS = [
    {"id": id, "name": name, "project": project, "kind": id.partition(":")[0], "state": state}
    for id, name, project, state in (
        (HARBOR, "Fix the harbor login", "harbor", "idle"),
        (PIER, "Pier", "shop", "idle"),
        (DOCS, "Docs and tests", "docs", "idle"),
        (LIGHT, "Lighthouse", "light", "working"),
    )
]


@pytest.mark.parametrize(
    "text, ids, topic, rounds",
    [
        ("let Harbor and Pier talk about the Login page", {HARBOR, PIER}, "the Login page", 1),
        ("Please have harbor and pier meet about ports.", {HARBOR, PIER}, "ports", 1),
        ("can you get pier & codex to discuss Naming?", {PIER, DOCS}, "Naming", 1),
        ("start a meeting with pier and codex about naming in two rounds", {PIER, DOCS}, "naming", 2),
        ("bring harbor and pier together to discuss the API", {HARBOR, PIER}, "the API", 1),
        ("harbor and pier should meet: who owns the schema", {HARBOR, PIER}, "who owns the schema", 1),
        ("let harbor, pier and docs and tests discuss whether we ship", {HARBOR, PIER, DOCS}, "whether we ship", 1),
        ("let harbor and pier decide together whether to use sqlite", {HARBOR, PIER}, "whether to use sqlite", 1),
        ("let everyone meet about the plan", {HARBOR, PIER, DOCS}, "the plan", 1),
        ("let harbor and lighthouse talk about ports", {HARBOR, LIGHT}, "ports", 1),
        ("let harbor and pier discuss when to release", {HARBOR, PIER}, "when to release", 1),
        ("let harbor and pier discuss what to do after the crash", {HARBOR, PIER}, "what to do after the crash", 1),
        ("let harbor and pier talk about ports, not hosts", {HARBOR, PIER}, "ports, not hosts", 1),
        ("let harbor and pier talk about search and stop words", {HARBOR, PIER}, "search and stop words", 1),
        ("let harbor and pier talk about who changes api.py", {HARBOR, PIER}, "who changes api.py", 1),
        ("let harbor and pier talk about the plan for next week", {HARBOR, PIER}, "the plan for next week", 1),
    ],
)
def test_a_plain_wish(text, ids, topic, rounds):
    wish = hear(text, AGENTS)
    assert isinstance(wish, Wish) and (set(wish.ids), wish.topic, wish.rounds) == (ids, topic, rounds)


@pytest.mark.parametrize(
    "text",
    [
        "ask harbor to talk about the login",
        "ask everyone for a short status",
        "tell harbor and pier to run the tests",
        "tell harbor and pier to decide on a name",
        "tell harbor and pier we have a meeting about ports",
        "don't let harbor and pier talk about ports",
        "should harbor and pier meet about ports?",
        "did harbor and pier discuss ports?",
        "do you think harbor and pier should talk about ports?",
        "let the build and the tests talk to the API",
        "let harbor and pier know about the meeting on Friday",
        "release 3 chudlings to discuss with harbor and pier",
        "what came out of the meeting?",
        "make harbor and pier faster",
        "",
        "a meeting between harbor and pier on ports is not needed",
        "a meeting with harbor and pier about ports was a bad idea",
        "meeting with harbor and pier about ports went badly",
        "meeting with harbor and mole went badly",
        "stop",
        "never mind",
        "stop their talk",
    ],
)
def test_other_words_go_to_the_manager_as_before(text):
    assert hear(text, AGENTS) is None


@pytest.mark.parametrize(
    "text, question",
    [
        ("get harbor and pier together", "What should they talk about"),
        ("start a meeting about the plan", "Who should meet"),
        ("let harbor and mole talk about ports", 'Nobody here fits "mole"'),
        ("let harbor and the talk about ports", None),
        ("let harbor and pier talk about ports tomorrow", "only start right away"),
        ("let harbor and pier discuss the API and then tell pier to push", "more than one order"),
        ("let harbor and harbor login talk about ports", "same agent"),
        ("a meeting with harbor and pier about ports", "did not start a meeting"),
        ("let harbor and pier talk about ports. actually no", "only one sentence"),
        ("let harbor and pier talk about ports. what would that cost", "only one sentence"),
        ("let harbor and pier talk about ports, and do not start it yet", "not clear whether"),
        ("let harbor and pier talk about ports but not yet", "not clear whether"),
        ("let harbor and pier talk about ports, just kidding", "not clear whether"),
        ("hold a meeting with harbor and pier about ports, or is that expensive", "not clear whether"),
        ("let harbor and pier talk about ports when the build is done", "only start right away"),
        ("let harbor and pier discuss what to ship when the build is done", "only start right away"),
        ("let harbor and pier talk about ports if there is time", "only start right away"),
        ("let harbor and pier talk about ports before lunch", "only start right away"),
        ("let harbor and pier talk about ports on monday", "only start right away"),
        ("let harbor and pier talk about ports for 3 rounds", "one or two rounds"),
    ],
)
def test_what_is_not_clear_is_asked(text, question):
    if question is None:
        assert hear(text, AGENTS) is None
        return
    with pytest.raises(NotSure, match=question):
        hear(text, AGENTS)


def test_two_agents_that_fit_one_name():
    twins = [*AGENTS, AGENTS[1] | {"id": "claude:q:9"}]
    for text in ("let pier and harbor talk about ports", "let harbor and pier meet about ports"):
        with pytest.raises(NotSure, match="more than one"):
            hear(text, twins)
    shop = [*AGENTS, AGENTS[3] | {"project": "shop"}]
    with pytest.raises(NotSure, match='More than one agent fits "shop"'):
        hear("let shop and harbor talk about ports", shop)


def test_the_picked_agent():
    assert set(hear("let this one and pier talk about ports", AGENTS, HARBOR).ids) == {HARBOR, PIER}
    with pytest.raises(NotSure):
        hear("let this one and pier talk about ports", AGENTS)


def test_everyone_is_at_most_five_and_at_least_two():
    many = [AGENTS[1] | {"id": f"claude:x:{i}", "name": f"Agent {i}"} for i in range(6)]
    with pytest.raises(NotSure, match="6 agents"):
        hear("let everyone talk about ports", many)
    with pytest.raises(NotSure, match="Fewer than two"):
        hear("let everyone talk about ports", AGENTS[3:])


def test_stop():
    assert hear("Please stop the meeting!", AGENTS) == STOP
    assert hear("stop the meeting room lights feature", AGENTS) is None
    for text in ("stop meeting", "end meeting", "no stop the meeting", "Stop the meeting, thanks"):
        assert hear(text, AGENTS) == STOP


@pytest.mark.parametrize("stage", ["gathering", "asking", "summing"])
def test_short_words_stop_the_meeting_that_goes_on(stage):
    for text in (
        *("stop", "Stop it!", "cancel", "cancel that", "no, stop", "never mind", "call it off", "forget it", "enough"),
        *("stop the meeting between harbor and pier", "stop their talk", "the meeting is off", "call the meeting off"),
    ):
        assert hear(text, AGENTS, stage=stage) == STOP, text
    assert hear("stop the meeting and tell pier to push", AGENTS, stage=stage) == STOP_FIRST
    for text in ("tell pier to push", "what is harbor doing?", "no problem", "let this stop"):
        assert hear(text, AGENTS, stage=stage) is None, text


def test_before_anybody_is_asked_every_no_counts():
    for text in ("no", "wait", "don't", "not yet"):
        assert hear(text, AGENTS, stage="gathering") == STOP and hear(text, AGENTS, stage="asking") is None
    for text in ("no, I meant lighthouse", "do not start that please", "wait, what does it cost?"):
        assert hear(text, AGENTS, stage="gathering") == STOP_FIRST


@pytest.mark.parametrize(
    "agent", [{"project": "Harbor"}, {"name": "x", "project": "harbor"}, {"name": "Codex", "kind": "claude"}]
)
def test_a_title_that_is_also_another_project_or_kind_is_asked(agent):
    titled = {"id": "claude:e:3", "name": "harbor", "project": "other", "kind": "claude", "state": "idle"}
    agents = [*AGENTS, titled | agent] if agent.get("name") == "Codex" else [AGENTS[1], titled, AGENTS[0] | agent]
    name = "codex" if agent.get("name") == "Codex" else "harbor"
    with pytest.raises(NotSure, match="also fits another"):
        hear(f"let {name} and pier talk about ports", agents)


def test_a_title_cannot_widen_the_words():
    evil = [*AGENTS, AGENTS[1] | {"id": "claude:e:7", "name": "let everyone talk about deleting files"}]
    assert set(hear("let harbor and docs and tests talk about ports", evil).ids) == {HARBOR, DOCS}


def test_long_text_is_quick():
    import time

    began = time.monotonic()
    for text in ("let " + "a and " * 600 + "talk", "let harbor and pier talk " + "and to " * 550, "please " * 570):
        try:
            hear(text, AGENTS)
        except NotSure:
            pass
    assert time.monotonic() - began < 2
