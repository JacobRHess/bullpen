import json
import time

import pytest
from talk_site import DOCS, SHOP, Site
from test_sending import post
from test_talk import ask, until

from bullpen.crew import drafts as module
from bullpen.crew import everyone, talk
from bullpen.crew.drafts import NOT_SENT, UNSURE, Drafts


def test_a_draft_is_there_after_a_new_start_also_in_another_window(tmp_path):
    file = tmp_path / "a/drafts.json"
    Drafts(file).write("claude:s1:7", "Half a sen")
    again = Drafts(file)
    assert again.all() == {"claude:s1": {"text": "Half a sen", "note": ""}}
    again.write("claude:s1:9", "  ")
    assert again.all() == Drafts(file).all() == {}


def test_what_was_on_its_way_when_bullpen_ended_becomes_a_draft_that_says_so(tmp_path):
    file = tmp_path / "drafts.json"
    kept = Drafts(file)
    kept.write("codex:t", "And this")
    kept.going("codex:t", "m1", "Run it", True)
    kept.going("claude:s1:7", "m2", "Go on", False)
    kept.going("claude:s2:7", "m3", "Went", True)
    kept.gone("claude:s2:7", "m3")
    found = Drafts(file).all()
    assert found["codex:t"] == {"text": "Run it\nAnd this", "note": NOT_SENT}
    assert found["claude:s1"] == {"text": "Go on", "note": UNSURE} and "claude:s2" not in found
    assert Drafts(file).all() == found, "a second start changes nothing"


def test_old_ones_go_and_a_broken_file_shuts_nobody_out(tmp_path, monkeypatch):
    file = tmp_path / "drafts.json"
    Drafts(file).write("codex:t", "Old")
    monkeypatch.setattr(module, "KEPT_MS", -1000)
    assert Drafts(file).all() == {}
    file.write_text("{broken")
    assert Drafts(file).all() == {}


@pytest.fixture
def start(tmp_path, monkeypatch):
    monkeypatch.setattr(everyone, "ROUND_SECONDS", 0.02)
    monkeypatch.setattr(everyone, "POLL_SECONDS", 0.01)
    monkeypatch.setattr(everyone, "LOOK_ANYWAY_SECONDS", 0)
    monkeypatch.setattr(talk, "GOING_SECONDS", 0.02)
    made = Site(tmp_path, monkeypatch.setattr)
    made.address, key = made.api.new_link().split("/#key=")
    made.token = post(made.address, "/api/answer/open", {"key": key})["token"]
    yield made
    made.close()


def test_a_message_that_waits_when_bullpen_closes_is_a_draft_at_the_next_start(start, tmp_path):
    ask(start, "talk/draft", worker=SHOP, text="Not yet s")
    ask(start, "talk/say", worker=DOCS, text="Then the tables")
    until(start, DOCS, lambda m: m["result"] == "waiting")
    start.api.broadcast.close()
    start.office.talk.close()
    found = Drafts(tmp_path / "log/drafts.json").all()
    assert found["claude:s-docs"] == {"text": "Then the tables", "note": NOT_SENT}
    assert found["claude:s-shop"]["text"] == "Not yet s" and start.service.sent == []


def test_a_message_that_went_leaves_nothing_behind(start, tmp_path):
    ask(start, "talk/say", worker=SHOP, text="Go on")
    until(start, SHOP, lambda m: m["result"] == "sent")
    deadline = time.monotonic() + 5
    while json.loads((tmp_path / "log/drafts.json").read_text())["going"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert ask(start, "talk/open")["drafts"] == {}


def test_what_the_loudspeaker_sent_stands_in_the_chat_of_everybody_who_got_it(start):
    start.office.talk.post.send([SHOP, DOCS], "Commit now")
    shop = until(start, SHOP, lambda m: m["result"] == "sent")
    docs = until(start, DOCS, lambda m: m["result"] == "waiting")
    assert shop["text"] == docs["text"] == "Commit now" and docs["cancel"]
    assert DOCS in ask(start, "talk/open")["workers"]
    assert len(ask(start, "talk/chat", worker=SHOP)["messages"]) == 1
