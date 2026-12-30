"""Asking the council in the manager's chat, through the whole server with invented members."""

import threading
import time
import urllib.error

import pytest
from test_council import CODEX, EVERYONE, LOCAL, OPEN, SONNET, Table
from test_meeting_office import chat, over, post, site, until  # noqa: F401

from bullpen.manager import council_manager
from bullpen.manager.council_manager import line
from bullpen.manager.manager import Refused, Stopped

ASK = "Ask the council whether tea or coffee is better"


@pytest.fixture
def table(site, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(council_manager, "LEAD_SECONDS", 0.3)
    table = Table(tmp_path)
    site.office.council = site.api.manager.council = table.council
    yield table
    table.council.close()


def test_the_line_comes_first_and_then_exactly_those_are_asked(site, table):  # noqa: F811
    said = chat(site, ASK)["text"]
    for part in ("Claude Sonnet, Codex, OpenCode some-free and tiny", "9 model calls", "$1.25", "ChatGPT plan"):
        assert part in said
    assert "provider may keep it" in said and "no files" in said and table.calls == [] and site.asked == []
    done = table.over()
    assert done["state"] == "done" and done["question"] == "whether tea or coffee is better"
    assert [m["id"] for m in done["members"]] == [m.id for m in EVERYONE] and done["project"] is None
    assert site.sent == [], "no agent got a message"


@pytest.mark.parametrize("words", ["stop", "no", "never mind", "stop the council", "no, that is too much"])
def test_it_can_be_called_off_before_anybody_is_asked(site, table, words):  # noqa: F811
    chat(site, ASK)
    assert "called off. Nobody was asked" in chat(site, words)["text"]
    time.sleep(0.4)
    assert table.calls == [] and table.council.now is None and site.asked == []


@pytest.mark.parametrize("button", ["stop", "reset"])
def test_the_buttons_call_it_off_too(site, table, button):  # noqa: F811
    chat(site, ASK)
    getattr(site.api.manager, button)()
    time.sleep(0.4)
    assert table.calls == []


def test_stop_while_it_sits(site, table):  # noqa: F811
    go_on = threading.Event()
    table.play["answers", CODEX.id] = lambda call, talk: go_on.wait(5)
    chat(site, ASK)
    until(lambda: table.calls)
    assert "running already" in chat(site, "ask the council about cake")["text"]
    said = chat(site, "stop")["text"]
    go_on.set()
    assert "The council is stopped" in said and table.over()["state"] == "stopped" and site.asked == []


def test_a_bare_stop_is_for_the_meeting_if_both_go_on(site, table):  # noqa: F811
    go_on = threading.Event()
    table.play["answers", CODEX.id] = lambda call, talk: go_on.wait(5)
    chat(site, ASK)
    until(lambda: table.calls)
    chat(site, "Let Ann and Bob talk about tea")
    assert "meeting is called off" in chat(site, "stop")["text"] and table.council.now.state == "running"
    assert "The council is stopped" in chat(site, "stop the council")["text"]
    go_on.set()
    assert over(site)["stage"] == "stopped"


def test_a_second_one_waits_and_a_failed_start_is_said(site, table, monkeypatch):  # noqa: F811
    chat(site, ASK)
    assert "about to start already" in chat(site, "ask the council about cake")["text"]

    def refuse(*_):
        raise Refused("The last council is still stopping.")

    monkeypatch.setattr(table.council, "start", refuse)
    until(lambda: "did not start. The last council is" in site.api.manager.status()["turns"][-1]["text"])


def test_only_the_reader_learns_what_came_out(site, table):  # noqa: F811
    chat(site, ASK)
    table.over()
    chat(site, "What did the council say?")
    call, content = site.asked[-1]
    assert call.name == "read" and content["council"]["verdict"] == "Paint it blue." and "last council" in call.system
    dispatch = next(content for call, content in site.asked if call.name == "dispatch")
    assert "Paint it blue" not in str(dispatch)


def test_a_model_or_an_agent_cannot_start_one(site, table, monkeypatch):  # noqa: F811
    site.office.collector.snapshot()["workers"][0]["name"] = ASK
    chat(site, "How is Ann?")
    chat(site, "What is new?")
    time.sleep(0.4)
    assert table.calls == [] and table.council.now is None


def test_the_line_names_only_what_applies():
    offer = {"members": [LOCAL, CODEX], "chair": False, "up_to_usd": None, "minutes": 13}
    said = line(offer)
    assert "nobody writes a verdict" in said and "$" not in said and "provider" not in said and "4 model calls" in said
    said = line({"members": [SONNET, OPEN], "chair": True, "up_to_usd": 1.25, "minutes": 13})
    assert "ChatGPT" not in said and "5 model calls and 13 minutes" in said


def test_the_page_can_stop_what_is_about_to_start(site, table):  # noqa: F811
    chat(site, ASK)
    [going] = site.api.manager.status()["going"]
    assert going["what"] == "council" and going["in"] <= 8
    status = post(site.address, "/api/manager/calloff", {"what": "council"}, site.token)
    assert "going" not in status and "Nobody was asked" in status["turns"][-1]["text"]
    time.sleep(0.4)
    assert table.calls == []


def test_the_page_can_stop_one_that_runs_and_knows_which(site, table):  # noqa: F811
    go_on = threading.Event()
    table.play["answers", CODEX.id] = lambda call, talk: go_on.wait(5)
    chat(site, ASK)
    until(lambda: table.calls)
    chat(site, "Let Ann and Bob talk about tea")
    assert [g["what"] for g in site.api.manager.status()["going"]] == ["council", "meeting"]
    post(site.address, "/api/manager/calloff", {"what": "meeting"}, site.token)
    assert [g["what"] for g in site.api.manager.status()["going"]] == ["council"]
    post(site.address, "/api/manager/calloff", {"what": "council"}, site.token)
    go_on.set()
    assert table.over()["state"] == "stopped" and "going" not in site.api.manager.status()


@pytest.mark.parametrize("body", [{}, {"what": "everything"}, {"what": None}, {"what": "council", "x": 1}])
def test_calling_off_needs_a_name(site, body):  # noqa: F811
    with pytest.raises(urllib.error.HTTPError) as e:
        post(site.address, "/api/manager/calloff", body, site.token)
    assert e.value.code == 400


@pytest.mark.parametrize(
    "typed, heard", [("NO WAIT STOP", "stop"), ("stop, tell Bob", "first"), ("also tell Bob", None)]
)
def test_a_stop_typed_while_the_manager_thinks_stops_the_order(site, monkeypatch, typed, heard):  # noqa: F811
    manager, began = site.api.manager, threading.Event()

    def think(call, prompt, cancelled):
        began.set()
        cancelled.wait(1)
        if cancelled.is_set():
            raise Stopped("Stopped.")
        return {"say": "Fine.", "messages": [], "choices": [], "needs_reading": False}

    monkeypatch.setattr(manager, "_ask", think)
    manager.say("Tell Ann to look at the till")
    assert began.wait(5)
    status = post(site.address, "/api/manager/hush", {"text": typed}, site.token)
    assert status["heard"] == heard
    kinds = [t["kind"] for t in status["turns"] if t["who"] == "you"]
    assert kinds == (["typed", "stop"] if heard == "stop" else ["typed"]), "so that only the order can be put back"
    until(lambda: not manager.status()["busy"])
    done = manager.status()
    assert ("Stopped" in (done["error"] or "")) == bool(heard)
    assert post(site.address, "/api/manager/hush", {"text": typed}, site.token)["heard"] is None


def test_cancel_everything_takes_the_waiting_messages_along(site, table, monkeypatch):  # noqa: F811
    stopped = []
    monkeypatch.setattr(site.api.manager.broadcast, "waiting", lambda: [{"cancel": "a#0", "name": "Ann"}])
    monkeypatch.setattr(site.api.manager.broadcast, "stop", stopped.append)
    chat(site, ASK)
    said = chat(site, "CANCEL EVERYTHING")["text"]
    assert "Nobody was asked" in said and "message that waited" in said and stopped == ["a#0"]
