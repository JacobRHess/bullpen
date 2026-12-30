"""A message that waits for the installed Claude Code, which talks to a stand-in API with an empty home folder."""

import os
import threading
import time

import pytest
from real_claude import EXE, Api, Terminals

from bullpen.answer import console
from bullpen.answer.service import AnswerService
from bullpen.crew import everyone
from bullpen.crew.everyone import Post
from bullpen.crew.reach import Reach
from bullpen.manager.broadcast import Broadcast

pytestmark = pytest.mark.skipif(not EXE, reason="Claude Code is not installed")


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv(console.ALLOWLIST, str(os.getpid()))
    api = Api()
    terminals = Terminals(tmp_path, api)
    try:
        yield tmp_path, api, terminals
    finally:
        terminals.close()
        api.close()


def test_a_real_terminal_gets_the_message_when_its_turn_ends(desk, monkeypatch):
    home, api, terminals = desk
    monkeypatch.setattr(everyone, "LOOK_ANYWAY_SECONDS", 0)
    agent = terminals.open()
    helper = {"id": "claude-sub:h1", "name": "Check the till", "kind": "claude", "state": "working", "detail": {}}
    workers = [agent, helper | {"parent": agent["id"]}]

    def snapshot():
        return {"workers": [dict(w) for w in workers]}

    broadcast = Broadcast(AnswerService(snapshot, home / "answers.log", home), snapshot, home)
    post = Post(broadcast, Reach(broadcast, snapshot))

    def item(id, of=agent["id"]):
        return next(i for i in post.status(id)["items"] if i["id"] == of)

    def until(check, seconds=40):
        deadline = time.monotonic() + seconds
        while not check():
            assert time.monotonic() < deadline, terminals.screen(agent)
            time.sleep(0.1)

    gate, real = threading.Event(), api.bodies
    until(lambda: not broadcast.look(agent["id"]))

    class Slow(list):
        def append(self, body):
            super().append(body)
            gate.wait(60)

    api.bodies = Slow(real)
    first = post.send([agent["id"]], "Count the chairs")
    until(lambda: item(first)["result"] == "sent")
    waits = post.send(None, "Then count the tables")
    until(lambda: item(waits)["result"] == "waiting")
    dropped = post.send([agent["id"]], "Never mind the lamps")
    assert post.stop(item(dropped)["cancel"]) == 1
    time.sleep(3 * everyone.ROUND_SECONDS)
    assert item(waits)["result"] == "waiting" and "tables" not in terminals.screen(agent)
    gate.set()
    until(lambda: item(waits)["replyDone"])
    assert (item(waits)["result"], item(waits)["reply"][:5]) == ("sent", "Reply")
    assert item(waits, "claude-sub:h1")["message"] == f"{agent['name']} was asked to pass it on."
    asked = str(api.bodies)
    assert "tables" in asked and "Check the till" in asked and "lamps" not in asked
    post.close()
