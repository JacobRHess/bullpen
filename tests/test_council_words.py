import pytest

from bullpen.manager.council_words import STOP, STOP_FIRST, NotSure, Question, hear

NAMES = ["Harbor", "Fix the login page", "shop"]


@pytest.mark.parametrize(
    "text, question",
    [
        ("Ask the council whether tabs or spaces are better", "whether tabs or spaces are better"),
        ("ask the council: Tabs or spaces?", "Tabs or spaces?"),
        ("Hey, can you ask the council if we should Rewrite it in Rust?", "if we should Rewrite it in Rust?"),
        ("Please ask the council about naming columns", "naming columns"),
        ("ask the council about whether we need a cache", "whether we need a cache"),
        ("Let the council decide which logo is best", "decide which logo is best"),
        ("have the council compare Redis and SQLite for a small shop", "compare Redis and SQLite for a small shop"),
        ("Start a council on how to price the app", "how to price the app"),
        ("convene the council: is a monorepo worth it", "is a monorepo worth it"),
        ("Put this to the council: do we need tests for scripts?", "do we need tests for scripts?"),
        ("take the naming question to the council", "the naming question"),
        ("Council, what is a good name for a cat?", "what is a good name for a cat?"),
        ("ask the council whether we should release tomorrow", "whether we should release tomorrow"),
        ("ask the council when should we ship", "when should we ship"),
        ("ask the council:\nPlan A is small.\nPlan B is big.\nWhich?", "Plan A is small.\nPlan B is big.\nWhich?"),
        ("ask a council of models which is faster", "which is faster"),
    ],
)
def test_a_question_for_the_council(text, question):
    assert hear(text, NAMES) == Question(question)


@pytest.mark.parametrize(
    "text",
    [
        "Tell Harbor to ask the council about it",
        "What did the council say?",
        "Should I ask the council about this?",
        "don't ask the council",
        "I asked the council yesterday and it said no",
        "Tell Harbor to run the tests",
        "let Harbor and Fix the login page talk about the council",
        "stop",
        "no",
        "Is the council done?",
        "read the council.py file and tell me what is in it",
    ],
)
def test_not_about_a_new_council(text):
    assert hear(text, NAMES) is None


@pytest.mark.parametrize(
    "text, why",
    [
        ("ask the council", "What should the council answer"),
        ("hold a council.", "What should the council answer"),
        ("ask the council about this", "Type the whole question"),
        ("put it to the council", "What should the council answer"),
        ("ask the council why they chose the first one", "knows nothing of the last one"),
        ("ask the council tomorrow whether we ship", "right away"),
        ("ask the council when the build is done", "right away"),
        ("ask the council which one is better, no wait", "not clear whether you want"),
        ("ask the council which is better and tell Harbor to use it", "more than one order"),
        ("stop the council", "No council is running"),
    ],
)
def test_what_is_not_clear_is_asked(text, why):
    with pytest.raises(NotSure, match=why):
        hear(text, NAMES)


def test_an_agent_called_council_is_not_mistaken_for_it():
    with pytest.raises(NotSure, match="called council too"):
        hear("ask the council page to run the tests", [*NAMES, "Council page"])


@pytest.mark.parametrize("stage", ["soon", "running"])
def test_words_that_stop_it(stage):
    for text in ("stop", "Stop it!", "cancel that", "never mind", "stop the council", "call the council off", "enough"):
        assert hear(text, NAMES, stage) == STOP, text
    assert hear("stop the council and tell Harbor to go on", NAMES, stage) == STOP_FIRST


def test_a_no_counts_only_before_it_starts():
    assert hear("no", NAMES, "soon") == STOP and hear("no, that is too expensive", NAMES, "soon") == STOP_FIRST
    assert hear("no", NAMES, "running") is None and hear("no problem", NAMES, "soon") is None


@pytest.mark.parametrize(
    "text, question",
    [
        ("ask teh council whether tabs are better", "whether tabs are better"),
        ("ask the concil: tabs or spaces?", "tabs or spaces?"),
        ("COUNCIL TABS OR SPACES", "TABS OR SPACES"),
        ("Council should we ship on Friday?", "should we ship on Friday?"),
        ("ask the councli about tabs", "tabs"),
    ],
)
def test_a_question_typed_in_haste(text, question):
    assert hear(text, []) == Question(question)


@pytest.mark.parametrize(
    "text", ["council is good or bad", "the counsel said tabs or spaces", "council of elders or not"]
)
def test_a_remark_with_or_calls_nobody(text):
    assert hear(text, []) is None
