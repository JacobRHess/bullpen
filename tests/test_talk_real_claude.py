"""The chat with the installed Claude Code, which talks to a stand-in API with an empty home folder."""

import os

import pytest
from real_claude import EXE, Api, Terminals, until

from bullpen.answer import console
from bullpen.answer.service import AnswerService
from bullpen.crew.everyone import Post
from bullpen.crew.reach import Reach
from bullpen.crew.talk import Talk
from bullpen.manager.broadcast import Broadcast

pytestmark = pytest.mark.skipif(not EXE, reason="Claude Code is not installed")


def test_only_the_one_that_is_open_gets_the_words_and_its_answer_comes_back(tmp_path, monkeypatch):
    monkeypatch.setenv(console.ALLOWLIST, str(os.getpid()))
    api = Api()
    terminals = Terminals(tmp_path, api)
    try:
        ann, bob = terminals.open(), terminals.open()

        def snapshot():
            return {"workers": [dict(ann), dict(bob)]}

        broadcast = Broadcast(AnswerService(snapshot, tmp_path / "answers.log", tmp_path), snapshot, tmp_path)
        reach = Reach(broadcast, snapshot)
        post = Post(broadcast, reach)
        talk = Talk(post, reach, crew=None, shelf=None)
        until(lambda: not broadcast.look(ann["id"]) and not broadcast.look(bob["id"]))
        assert talk.look(bob["id"])["way"] == "chat"
        talk.say(bob["id"], "How many chairs are there?", False)
        until(lambda: talk.chat(bob["id"])["messages"][-1]["replyDone"])
        [message] = talk.chat(bob["id"])["messages"]
        assert (message["result"], message["reply"][:5]) == ("sent", "Reply")
        assert "chairs" in terminals.screen(bob) and "chairs" not in terminals.screen(ann)
        post.close()
    finally:
        terminals.close()
        api.close()
