import pytest

from bullpen.manager import council_words, meeting_words
from bullpen.manager.stop_words import angry_no, means_stop, steady, stops_an_order

ANGRY = [
    "STOPPP", "STOP STOP STOP", "Stop! STOP!! stop.", "sotp", "stpo", "cancle", "cancell", "cacnel", "nvm",
    "kill it", "wtf stop", "STOP IT STOP", "omg cancel that now", "s t o p", "S.T.O.P", "abrot", "NO STOP",
    "I SAID STOP", "stop pls", "Can you stop?", "kil it", "NO WAIT STOP", "end it",
    "that's enough", "please stop asking them",
]  # fmt: skip


@pytest.mark.parametrize("text", ANGRY)
@pytest.mark.parametrize("stage", ["soon", "running"])
def test_an_angry_or_misspelt_stop_stops_the_council(text, stage):
    assert council_words.hear(text, [], stage) == council_words.STOP


@pytest.mark.parametrize("text", ["KILL THE COUNCIL", "stop teh council", "STOOOOP THE CONCIL!!", "cancle the council"])
def test_the_council_by_name(text):
    assert council_words.hear(text, [], "running") == council_words.STOP


@pytest.mark.parametrize("text", ANGRY)
@pytest.mark.parametrize("stage", ["gathering", "asking", "summing"])
def test_and_the_meeting(text, stage):
    assert meeting_words.hear(text, [], None, stage) == meeting_words.STOP


@pytest.mark.parametrize("text", ["NOOOO", "no no no", "NO!", "Nooo!!"])
def test_an_angry_no_counts_even_while_it_runs(text):
    assert council_words.hear(text, [], "running") == meeting_words.hear(text, [], None, "asking") == "stop"
    assert council_words.hear(text, [], "soon") == meeting_words.hear(text, [], None, "gathering") == "stop"


@pytest.mark.parametrize(
    "text",
    [
        "no", "top", "shop", "the shop", "tell Harbor to stop", "don't stop", "is that enough?", "what is going on",
        "stop Harbor from pushing", "the top step", "wait", "what about the meeting?", "spot", "till",
        "kill the server on 3000",
        "cancel my 3 oclock", "How do I stop the server?", "stop the build in Harbor", "nothing", "yes", "thanks",
    ],
)  # fmt: skip
def test_other_words_stop_nothing(text):
    assert not means_stop(text) and not angry_no(text)
    assert council_words.hear(text, [], "running") is None and meeting_words.hear(text, [], None, "asking") is None


def test_steady_words():
    assert steady("STOPPP!!! sotp") == "stop"
    assert steady("Tell Ann the shop closes, please") == "tell ann the shop closes, please"


@pytest.mark.parametrize(
    "text, heard",
    [
        ("NO WAIT STOP", "stop"),
        ("no", "stop"),
        ("wait", "stop"),
        ("cancle", "stop"),
        ("don't send it", "stop"),
        ("stop, tell Ann instead", "first"),
        ("no wait cancel that and ask Pier", "first"),
        ("stop Harbor from pushing", None),
        ("don't forget to push", None),
        ("also tell Pier", None),
        ("thanks", None),
    ],
)
def test_words_that_come_while_the_manager_thinks(text, heard):
    assert stops_an_order(text) == heard
