"""Meetings through the whole server, and through real consoles with stand-ins for Claude Code."""

import json
import threading
import time
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest
import real_claude
from real_claude import Api, Terminals, until
from test_broadcast import screen
from test_loudspeaker_console import sessions  # noqa: F401
from test_sending import post, refused

from bullpen import server
from bullpen.answer import console
from bullpen.answer.service import AnswerService
from bullpen.crew.manager import Post
from bullpen.crew.reach import Reach
from bullpen.manager import meeting as meeting_module
from bullpen.manager import meeting_manager
from bullpen.manager.broadcast import Broadcast
from bullpen.manager.meeting import Meeting
from bullpen.server import Office

ANN, BOB, EVE = "claude:a:1", "claude:b:2", "claude:e:3"
SUMMARY = {"agree": ["Tea."], "disagree": [], "decide": ["Which tea?"]}
ROUTES = {
    "plan": {"ids": [ANN, BOB], "rounds": 1},
    "start": {"ids": [ANN, BOB], "seen": [ANN, BOB], "topic": "Tea", "rounds": 1},
    "status": {},
    "stop": {},
    "again": {},
}


class FakePost:
    """Every agent answers at once."""

    def __init__(self):
        self.sent = []
        self.looking = lambda: None
        self.broadcast = SimpleNamespace(_look=self.look, _screen=lambda id: (screen(), ""), audience=list)

    def look(self, id):
        self.looking()
        return None, ""

    def send(self, ids, text, load=False):
        self.sent.append((ids[0], text))
        return f"r{len(self.sent)}"

    def status(self, receipt):
        id, text = self.sent[int(receipt[1:]) - 1]
        item = {"id": id, "name": id, "result": "sent", "message": "", "reply": f"{id} agrees", "replyDone": True}
        return {"text": text, "items": [item]}

    def stop(self, receipt):
        return 0

    def waiting(self):
        return []

    def is_terminal(self, id):
        return True


@pytest.fixture
def site(tmp_path, monkeypatch):
    people = [(ANN, "Ann", "idle"), (BOB, "Bob", "idle"), (EVE, "Eve", "waiting")]
    workers = [
        {"id": id, "kind": "claude", "name": name, "state": state, "since": None, "activity": None, "detail": {}}
        for id, name, state in people
    ]

    def look():
        return {"at": int(time.time() * 1000), "workers": workers, "errors": {}}

    collector = SimpleNamespace(home=tmp_path, transcripts={}, snapshot=look)
    monkeypatch.setattr(server, "ANSWER_LOG", tmp_path / "log" / "answers.jsonl")
    monkeypatch.setattr(server, "REFRESH_SECONDS", 0)
    monkeypatch.setattr(meeting_module, "POLL_SECONDS", 0.01)
    monkeypatch.setattr(meeting_manager, "LEAD_SECONDS", 0.3)
    opened, sent, asked = [], FakePost(), []
    monkeypatch.setattr(server.webbrowser, "open", lambda link: opened.append(link) or True)
    monkeypatch.setattr(server, "Post", lambda *_: sent)

    def model(call, prompt, cancelled):
        asked.append((call, json.loads(prompt)))
        if call.name == "meeting":
            return SUMMARY
        if call.name == "read":
            return {"say": "They like tea."}
        return {"say": "", "messages": [], "choices": [], "needs_reading": True}

    monkeypatch.setattr(server, "ClaudeCli", lambda home: model)
    monkeypatch.setattr("bullpen.manager.manager.ClaudeCli", lambda home: model)
    office = Office(collector, usage=SimpleNamespace(items=list))
    sending, api = server.answering(office)
    threading.Thread(target=sending.serve_forever, daemon=True).start()
    server.open_page(api)
    address, key = opened[0].split("/#key=")
    token = post(address, "/api/answer/open", {"key": key})["token"]
    yield SimpleNamespace(address=address, token=token, office=office, sent=sent.sent, asked=asked, api=api, post=sent)
    office.crew.close()
    sending.shutdown()
    sending.server_close()


def ask(site, route, **body):
    return post(site.address, f"/api/meeting/{route}", body, site.token)


def state(site):
    return json.load(urllib.request.urlopen(f"{site.address}/api/state"))


def over(site):
    return until(lambda: (m := ask(site, "status")["meeting"])["stage"] in ("done", "failed", "stopped") and m, 5)


def test_from_the_plan_to_the_summary(site):
    assert state(site)["meeting"] is None and ask(site, "status")["meeting"] is None
    plan = ask(site, "plan", ids=[ANN, BOB, EVE], rounds=1)
    assert plan["can"] and [p["name"] for p in plan["here"]] == ["Ann", "Bob"] and "Eve does not" in plan["line"]
    assert site.sent == []
    started = ask(site, "start", ids=[ANN, BOB, EVE], seen=[ANN, BOB], topic="Tea", rounds=1)["meeting"]
    held = over(site)
    assert held["id"] == started["id"] and held["summary"] == SUMMARY and len(site.sent) == 4
    assert state(site)["meeting"] == held


@pytest.mark.parametrize("route", ROUTES)
def test_strangers_and_pages_without_the_token_start_nothing(site, route):
    path, body = f"/api/meeting/{route}", ROUTES[route]
    assert refused(site.address, path, body) == 403
    assert refused(site.address, path, body, "wrong") == 403
    assert refused(site.address, path, body, site.token, Origin="http://evil.example") == 403
    assert refused(site.address, path, body, site.token, Host="evil.example") == 403
    assert refused(site.address, path, body, site.token, **{"Sec-Fetch-Site": "cross-site"}) == 403
    assert refused(site.address, path, body | {"pid": 3}, site.token) == 400
    assert site.sent == [] and site.asked == []


def test_the_page_to_look_at_has_no_meeting_routes(site):
    look = server.Server(("127.0.0.1", 0), server.make_handler(site.office, site.api))
    threading.Thread(target=look.serve_forever, daemon=True).start()
    try:
        assert refused(f"http://127.0.0.1:{look.server_port}", "/api/meeting/start", ROUTES["start"]) == 404
    finally:
        look.shutdown()
        look.server_close()
    assert site.sent == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"ids": None, "seen": [ANN, BOB], "topic": "Tea"},
        {"ids": [ANN, BOB], "topic": "Tea"},
        {"ids": [ANN, ANN], "seen": [ANN], "topic": "Tea"},
        {"ids": [ANN, 5], "seen": [ANN], "topic": "Tea"},
        {"ids": [ANN, BOB], "seen": [ANN, BOB]},
        {"ids": [ANN, BOB], "seen": [ANN, BOB], "topic": ["Tea"]},
    ],
)
def test_bad_bodies(site, body):
    assert refused(site.address, "/api/meeting/plan", {"ids": [ANN], "topic": 5}, site.token) == 400
    assert refused(site.address, "/api/meeting/start", body, site.token) == 400
    assert site.sent == []


def test_what_cannot_start_is_said(site):
    with pytest.raises(urllib.error.HTTPError) as e:
        ask(site, "start", ids=[ANN, EVE], seen=[ANN, EVE], topic="Tea", rounds=1)
    assert e.value.code == 409 and "Eve does not take part" in json.load(e.value)["message"]
    assert refused(site.address, "/api/meeting/stop", {}, site.token) == 409


def chat(site, text):
    post(site.address, "/api/manager/say", {"text": text}, site.token)

    def ready():
        status = post(site.address, "/api/manager/status", {}, site.token)
        return not status["busy"] and status

    return until(ready, 5)["turns"][-1]


def test_typed_words_start_it_after_the_line(site):
    turn = chat(site, "Let Ann and Bob talk about tea")
    assert "interrupts Ann and Bob" in turn["text"] and 'Type "stop"' in turn["text"]
    assert site.sent == [] and site.asked == [], "the line stands there before anybody hears anything"
    held = over(site)
    assert held["id"] == turn["meeting"] and held["topic"] == "tea" and len(site.sent) == 4
    chat(site, "What came out of it?")
    call, content = site.asked[-1]
    assert call.name == "read" and content["meeting"]["summary"] == SUMMARY and "last meeting" in call.system
    dispatch = next(content for call, content in site.asked if call.name == "dispatch")
    assert "agrees" not in json.dumps(dispatch) and "meeting" not in dispatch


def test_typed_words_can_call_it_off(site):
    for words in ("stop the meeting", "stop", "cancel that", "no, stop", "never mind", "end meeting", "wait"):
        chat(site, "Let Ann and Bob talk about tea")
        assert "called off. Nobody got a message" in chat(site, words)["text"], words
        time.sleep(0.4)
        assert over(site)["stage"] == "stopped"
    assert site.sent == [] and site.asked == [], "neither a message nor a model call"


def test_what_else_was_typed_is_not_swallowed(site):
    chat(site, "Let Ann and Bob talk about tea")
    said = chat(site, "stop the meeting and tell Ann to have a break")["text"]
    assert "called off" in said and "type it again" in said and site.asked == []


def test_stop_in_the_middle_of_a_meeting_needs_no_model(site, monkeypatch):
    done = site.post.status
    monkeypatch.setattr(site.post, "status", lambda r: waiting(done(r)))
    chat(site, "Let Ann and Bob talk about tea")
    until(lambda: len(site.sent) == 2, 5)
    assert "over. Nothing more is sent" in chat(site, "stop it")["text"]
    assert over(site)["stage"] == "stopped" and len(site.sent) == 2 and site.asked == []


def waiting(status):
    [item] = status["items"]
    return status | {"items": [item | {"reply": None, "replyDone": False}]}


@pytest.mark.parametrize("button", ["stop", "reset"])
def test_a_press_while_the_terminals_are_read_calls_it_off(site, button):
    reading, go_on = threading.Event(), threading.Event()
    site.post.looking = lambda: reading.set() or go_on.wait(5)
    manager = site.api.manager
    manager.say("Let Ann and Bob talk about tea")
    assert reading.wait(5)
    getattr(manager, button)()
    go_on.set()
    status = until(lambda: not (s := manager.status())["busy"] and s, 5)
    time.sleep(0.5)
    assert site.sent == [] and site.asked == [] and site.office.meeting.status() is None
    assert button == "reset" and status["turns"] == [] or "did not start" in status["error"]


def test_a_press_just_after_it_was_called_calls_it_off_too(site, monkeypatch):
    manager = site.api.manager
    tell = manager._tell
    monkeypatch.setattr(manager, "_tell", lambda *args, **more: tell(*args, **more) or manager.stop())
    manager.say("Let Ann and Bob talk about tea")
    until(lambda: not manager.status()["busy"], 5)
    assert until(lambda: over(site), 5)["stage"] == "stopped"
    time.sleep(0.4)
    assert site.sent == [] and site.asked == []


def test_words_that_are_not_clear_start_nothing(site):
    assert "Nobody here fits" in chat(site, "Let Ann and Zed talk about tea")["text"]
    assert "Eve does not take part" in chat(site, "Let Ann and Eve talk about tea")["text"]
    assert state(site)["meeting"] is None and site.sent == [] and site.asked == []


# Real consoles -------------------------------------------------------------------------------------------------


def hold(home, workers, ids, **more):
    snapshot = lambda: {"workers": workers}  # noqa: E731
    broadcast = Broadcast(AnswerService(snapshot, home / "answers.log", home), snapshot, home)
    asked = []
    run = lambda call, prompt, cancelled: asked.append(json.loads(prompt)) or SUMMARY  # noqa: E731
    meeting = Meeting(snapshot, Post(broadcast, Reach(None, snapshot)), None, run)
    meeting.start(ids, "What should the tea shop sell first?", **more)
    return until(lambda: (m := meeting.status())["stage"] not in meeting_module.ACTIVE and m, 90), asked


def test_two_consoles_meet_and_the_third_is_left_alone(sessions):  # noqa: F811
    home, pids = sessions
    workers = [
        {"id": f"claude:{sid}:{pid}", "name": sid, "kind": "claude", "state": "idle", "detail": {"pid": pid}}
        for sid, pid in pids.items()
    ]
    held, [content] = hold(home, workers, [w["id"] for w in workers])
    assert held["stage"] == "done", held
    assert [[s["text"] for s in p["said"]] for p in held["people"]] == [
        [f"Reply from {n}"] * 2 for n in ("s-ann", "s-bob")
    ], json.dumps(held)
    assert [p["name"] for p in held["left"]] == ["s-eve"] and not (home / "touched").exists()
    assert content["agents"][0]["said"][1]["part"] == "reaction 1"
    lines = (home / ".claude/projects/x/s-ann.jsonl").read_text("utf-8").splitlines()
    second = json.loads(lines[2])["message"]["content"]
    assert 'Agent "s-bob" wrote: "Reply from s-bob"' in second


@pytest.mark.skipif(not real_claude.EXE, reason="Claude Code is not installed")
def test_the_installed_claude_code_takes_every_message(tmp_path, monkeypatch):
    """Against an API on this PC, so it uses no plan."""
    monkeypatch.setenv(console.ALLOWLIST, "0")
    api, long = Api(), "teapot " * 200
    terminals = Terminals(tmp_path, api)
    monkeypatch.setattr(real_claude, "reply", lambda text, reply=real_claude.reply: reply(f"{text} {long}"))
    try:
        agents = [terminals.open(size=(120, 30)) for _ in range(2)]
        service = AnswerService(lambda: {"workers": agents}, tmp_path / "answers.log", tmp_path)
        speaker = Broadcast(service, lambda: {"workers": agents}, tmp_path)
        until(lambda: all(speaker._look(a["id"])[1] == "" for a in agents))
        held, _ = hold(tmp_path, agents, [a["id"] for a in agents], rounds=2)
    finally:
        terminals.close()
        api.close()
    assert held["stage"] == "done", held
    assert all(len(p["said"]) == 3 for p in held["people"]), held
    assert "[cut]" in json.dumps(api.bodies[-1])
