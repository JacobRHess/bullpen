"""What the package relies on in the installed Claude Code, against an API on this PC. Uses no plan."""

import json
import threading

import pytest
import real_claude
from real_claude import Api, Terminals, surroundings, until

from bullpen.answer import console
from bullpen.answer.service import AnswerService
from bullpen.manager import manager
from bullpen.manager.broadcast import SMALL_WINDOW, Broadcast
from bullpen.manager.manager import DISPATCH, READ, ClaudeCli, ManagerError

pytestmark = pytest.mark.skipif(not real_claude.EXE, reason="Claude Code is not installed")


@pytest.fixture
def api():
    api = Api()
    yield api
    api.close()


@pytest.mark.parametrize("call", [DISPATCH, READ])
def test_a_path_with_an_at_sign_does_not_bring_the_file_along(tmp_path, monkeypatch, api, call):
    monkeypatch.setattr(manager, "KEY_VARIABLES", set())
    monkeypatch.setattr(manager, "find_claude", lambda home: real_claude.EXE)
    for name in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    for name, value in surroundings(tmp_path, api).items():
        monkeypatch.setenv(name, value)
    planted = tmp_path / "notes.txt"
    planted.write_text("CANARY-7431 DB_PASSWORD=teapot-9")
    prompt = json.dumps({"title_data": f"Tea @{planted.as_posix()} x", "reply": f"see @{tmp_path.as_posix()}/no"})
    with pytest.raises(ManagerError):
        ClaudeCli(tmp_path, timeout=60)(call, prompt, threading.Event())
    sent = json.dumps(api.bodies)
    assert "Tea" in sent and "notes.txt" in sent
    assert "CANARY-7431" not in sent and "Called the" not in sent


@pytest.fixture
def office(tmp_path, monkeypatch, api):
    monkeypatch.setenv(console.ALLOWLIST, "0")
    terminals = Terminals(tmp_path, api)
    agents = []
    service = AnswerService(lambda: {"workers": agents}, tmp_path / "answers.log", tmp_path)
    speaker = Broadcast(service, lambda: {"workers": agents}, tmp_path)

    def open_one(*more, **size):
        agents.append(terminals.open(*more, **size))
        until(lambda: speaker._look(agents[-1]["id"])[1] == "")
        return agents[-1]

    def send(text):
        id = speaker.send(None, text)
        until(lambda: all(i["replyDone"] or i["result"] == "unconfirmed" for i in speaker.status(id)["items"]))
        return speaker.status(id)["items"]

    yield open_one, send, speaker
    terminals.close()


def test_long_messages_arrive_or_are_refused_but_never_stay_as_a_draft(office):
    open_one, send, speaker = office
    open_one(size=(120, 30))
    for length in (700, 800):
        [item] = send(("tea " * 200)[: length - 1] + "x")
        assert (item["result"], item["reply"][:5]) == ("sent", "Reply"), item
    for length in (801, 1000, 4000):
        with pytest.raises(ValueError, match="at most 800"):
            speaker.send(None, "x" * length)
    [item] = send("\n".join("abcdefghij"))
    assert item["result"] == "sent"
    [item] = send("\n".join("abcdefghijk"))
    assert (item["result"], item["message"]) == ("skipped", SMALL_WINDOW)
    [agent] = speaker.audience()
    assert agent["can"], agent["why"]


def test_one_conversation_in_two_terminals_gives_each_its_own_reply(office):
    open_one, _, speaker = office
    first = open_one()

    def send(agent, text):
        id = speaker.send([agent["id"]], text)
        until(lambda: speaker.status(id)["items"][0]["replyDone"])
        return speaker.status(id)["items"][0]

    assert send(first, "Say plum.")["reply"].startswith("Reply")
    second = open_one("--resume", first["id"].split(":")[1])
    assert first["id"].split(":")[1] == second["id"].split(":")[1]
    got = [send(agent, text) for agent, text in ((first, "Say pear."), (second, "Say fig."), (first, "Say nut."))]
    assert [(i["result"], i["message"]) for i in got] == [("sent", "")] * 3
    assert len({i["reply"] for i in got}) == 3 and all(i["reply"].startswith("Reply") for i in got)
