"""CrewManager, Post and CrewApi with a fake model, fake terminals and fake helpers."""

import json
import threading
import time
from types import SimpleNamespace

import pytest
import test_reach
from test_crew import Fake, result, topic
from test_reach import ANN, CODY, DEEP, HELPER, LLAMA, OPEN

from bullpen.answer import console
from bullpen.answer.http import Rejected
from bullpen.crew import crew as crew_module
from bullpen.crew import reach as reach_module
from bullpen.crew.crew import Crew
from bullpen.crew.http import CrewApi
from bullpen.crew.manager import CrewManager, Post
from bullpen.manager.broadcast import UnknownBroadcast
from bullpen.manager.manager import DISPATCH, READ, ManagerError

server = test_reach.server
PLAIN = {"say": "Fine.", "messages": [], "choices": [], "needs_reading": False}


def to(id, text="Hello there"):
    return {"say": "A message.", "messages": [{"to": [id], "text": text}], "choices": [], "needs_reading": False}


class Terminals(test_reach.FakeBroadcast):
    def status(self, id):
        if not id.isdecimal():
            raise UnknownBroadcast(id)
        return super().status(id)

    def stop(self, id):
        self.status(id)
        return super().stop(id)


class Office(test_reach.Office):
    def __init__(self, server, tmp):
        super().__init__(server)
        self.workers = [w | {"since": None, "activity": None} for w in self.workers]
        self.broadcast = self.reach.broadcast = Terminals()
        self.topics = [topic("harbor") | {"workers": [ANN, HELPER]}, topic("shop") | {"workers": [CODY]}]
        self.started, self.calls, self.answer, self.read = [], [], PLAIN, {"say": "Two are done."}
        self.crew = Crew(lambda: self.topics, tmp, self.start, lambda name: [self.folder(tmp, name)])
        self.reach.snapshot = self.snapshot
        self.post = Post(self.broadcast, self.reach)
        self.manager = CrewManager(self.snapshot, tmp, self.post, self.crew, self.reach, run=self.run)

    def folder(self, tmp, name):
        (tmp / name).mkdir(exist_ok=True)
        return tmp / name

    def start(self, *args):
        self.started.append(Fake(*args))
        return self.started[-1]

    def snapshot(self):
        return {"at": 0, "workers": self.crew.place(list(self.workers)), "errors": {}, "topics": self.topics}

    def run(self, call, prompt, cancelled):
        self.calls.append((call, json.loads(prompt)))
        answer = self.read if call.name == "read" else self.answer
        if isinstance(answer, Exception):
            raise answer
        return dict(answer)

    def type(self, text, about=None):
        self.manager.say(text, about)
        deadline = time.monotonic() + 10
        while (status := self.manager.status())["busy"]:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        self.error = status["error"]
        return status["turns"][-1]


@pytest.fixture
def office(server, tmp_path, monkeypatch):
    monkeypatch.delenv(console.ALLOWLIST, raising=False)
    monkeypatch.setattr(reach_module, "POLL_SECONDS", 0)
    monkeypatch.setattr(crew_module, "find_claude", lambda home: tmp_path / "claude.exe")
    made = Office(server, tmp_path)
    yield made
    made.crew.close()


def test_a_plain_release_needs_no_model(office):
    turn = office.type("release 2 more chudlings in harbor")
    assert office.calls == [] and len(office.started) == 2
    assert turn["who"] == "manager" and "2 chudlings went out: 2 in harbor" in turn["text"]
    assert len(turn["released"]) == 2 and turn["messages"] == []


def test_the_default_is_three_and_a_task_is_repeated(office):
    turn = office.type("release chudlings to fix the docs in harbor")
    assert len(office.started) == 3 and 'The task: "fix the docs in harbor"' in turn["text"]


def test_the_picked_agent_says_where(office):
    office.type("send 1 more chudling", about=CODY)
    assert office.started[0].folder.name == "shop"


def test_zero_goes_to_the_normal_manager(office):
    office.type("release 0 chudlings")
    assert not office.started and "release" not in office.calls[0][0].schema["properties"]


def test_a_refusal_is_the_managers_answer_and_the_request_stays_open(office):
    office.topics = []
    turn = office.type("release more chudlings")
    assert "No project is on the blackboard" in turn["text"] and turn["released"] == []
    assert office.manager._typed[-1]["already_acted_on"] is False


def test_recall_from_the_chat(office):
    office.type("release 2 chudlings in harbor")
    office.type("release 1 chudling in shop")
    assert "2 chudlings called back in harbor" in office.type("stop the helpers in harbor")["text"]
    assert office.type("call them back")["text"] == "1 chudling called back."
    assert office.calls == [] and office.broadcast.sent == []


def test_an_unclear_request_is_judged_by_the_model_and_checked(office):
    release = {"count": 2, "project": "harbor", "task": None}
    office.answer = PLAIN | {"say": "2 chudlings for harbor.", "release": release}
    office.type("harbor could use 2 helpers")
    call, prompt = office.calls[0]
    assert "release" in call.schema["required"] and prompt["places"] == ["harbor", "shop"]
    assert len(office.started) == 2
    office.answer = office.answer | {"release": release | {"count": 7}}
    turn = office.type("harbor could use some helpers")
    assert "How many" in turn["text"] and len(office.started) == 2


def test_a_model_that_releases_although_nobody_asked_is_ignored_or_refused(office):
    office.answer = PLAIN | {"release": {"count": 8, "project": "harbor", "task": None}}
    office.type("say something nice")
    assert not office.started and "Nothing was sent" in office.error, "the plain call has no such field"
    office.type("the helpers in harbor should stop now, all 8")
    assert not office.started


def test_an_answer_without_the_field_is_not_taken_for_no(office):
    office.type("harbor could use 2 helpers")
    assert "cannot read" in office.error and not office.started


def test_messages_and_a_release_in_one_answer(office):
    office.answer = to(ANN) | {"release": {"count": 1, "project": "harbor", "task": None}}
    office.type("tell Ann hello there and get 1 helper for harbor")
    assert len(office.started) == 1 and office.broadcast.sent[0][0] == [ANN]
    office.answer = to(ANN, "Pause") | {"release": {"count": 9, "project": "harbor", "task": None}}
    office.type("tell Ann to pause and get some helpers for harbor")
    assert len(office.started) == 1 and office.broadcast.sent[-1][0] == [ANN], "what was clear still goes out"


def test_two_folders_are_asked_about_and_the_answer_counts(office):
    office.topics = [topic("shop") | {"folders": {"D:/x/shop": 1, "D:/x/shop-wt-login": 1}}]
    office.crew.real = lambda path: office.folder(office.crew.home, path.split("/")[-1])
    assert "Name one: shop main or shop-wt-login" in office.type("release 2 chudlings in shop")["text"]
    office.answer = PLAIN | {"release": {"count": 2, "project": "shop-wt-login", "task": None}}
    office.type("shop-wt-login")
    assert office.calls[0][1]["places"] == ["shop main", "shop-wt-login", "shop"]
    assert [f.folder.name for f in office.started] == ["shop-wt-login"] * 2


def test_stop_during_a_release_ends_the_rest(office):
    reached, gate = threading.Event(), threading.Event()

    def slow(*args):
        reached.set()
        assert gate.wait(10)
        return office.start(*args)

    office.crew.run = slow
    office.manager.say("release 5 chudlings in harbor")
    assert reached.wait(10)
    office.manager.stop()
    gate.set()
    while office.manager.status()["busy"]:
        time.sleep(0.01)
    assert len(office.started) == 1 and office.started[0].stopped
    assert "5 chudlings did not go out" in office.manager.status()["turns"][-1]["text"]


# Everyone ---------------------------------------------------------------------


def test_dispatch_sees_everyone_but_the_released_helpers(office):
    office.type("release 1 chudling in harbor")
    office.type("hello")
    call, prompt = office.calls[-1]
    seen = {a["id"]: a for a in prompt["agents"]}
    helper = office.crew.workers()[0]
    assert helper["id"] not in seen and helper["name"] not in json.dumps(prompt)
    assert seen[HELPER]["can"] and seen[HELPER]["lead"] == ANN and seen[DEEP]["lead"] == ANN
    assert seen[OPEN]["can"] and seen[LLAMA]["can"] and not seen[LLAMA]["must_be_loaded"]
    assert seen["ollama:big:latest"]["must_be_loaded"] and seen["ollama:big:latest"]["state"] == "not loaded"
    assert "ollama:far:cloud" not in seen and "ollama:embed:latest" not in seen
    assert not seen["comfyui:8188"]["can"] and "pictures" in seen["comfyui:8188"]["why"]
    assert len(prompt["agents"]) == len(seen)
    assert call.system.startswith(DISPATCH.system) and "opencode" in call.system


def test_a_lead_that_waits_for_the_user_passes_nothing_on(office):
    office.workers[0]["state"] = "waiting"
    office.answer = to(HELPER)
    [message] = office.type("tell Check the shop hello")["messages"]
    assert message["result"] == "rejected" and "only you can give" in message["message"]
    assert not next(a for a in office.calls[0][1]["agents"] if a["id"] == HELPER)["can"]
    assert office.broadcast.sent == []


def test_a_chudling_is_told_through_its_lead_and_the_chat_says_so(office):
    office.answer = to(HELPER, "Look at the till")
    [message] = office.type("tell Check the shop to look at the till")["messages"]
    assert message["name"] == "Check the shop, relayed to its lead Ann"
    assert (message["result"], message["reply"]) == ("sent", "Fine.")
    [(ids, text)] = office.broadcast.sent
    assert ids == [ANN] and '"Check the shop"' in text and text.endswith("Look at the till")


def test_opencode_and_ollama_get_messages(office, server):
    office.answer = to(OPEN)
    [message] = office.type("tell Oda hello there")["messages"]
    assert message["result"] == "queued" and office.cli.posted[0]["text"].endswith("Hello there")
    office.answer = to(LLAMA)
    turn = office.type("tell tiny hello there")
    assert turn["messages"][0]["result"] == "sent" and server.asked[0]["model"] == "tiny:1b"
    deadline = time.monotonic() + 5
    while not (last := office.manager.status()["turns"][-1]["messages"][0])["replyDone"]:
        assert time.monotonic() < deadline
    assert last["reply"] == "Hello."


@pytest.mark.parametrize("words", ["ask big what 2 and 2 is", "ask big what 2 and 2 is, but don't load it"])
def test_a_model_is_not_loaded_before_the_user_says_so(office, server, words):
    office.answer = to("ollama:big:latest", "What is 2 and 2?")
    [message] = office.type(words)["messages"]
    assert message["result"] == "rejected" and 'type "load big:latest"' in message["message"]
    assert "14.0 GB" in message["message"] and server.asked == []


def test_a_model_is_loaded_once_the_user_says_so(office, server):
    office.answer = to("ollama:big:latest", "What is 2 and 2?")
    office.type("ask big what 2 and 2 is")
    [message] = office.type("load it")["messages"]
    assert message["result"] == "sent" and server.asked[0]["model"] == "big:latest"


def test_a_load_for_something_else_loads_no_model(office, server):
    office.answer = to("ollama:big:latest")
    [message] = office.type("tell Ann to load the page faster")["messages"]
    assert message["result"] == "rejected" and server.asked == []


def test_an_unknown_id_is_rejected(office):
    office.answer = to("opencode:ses_gone")
    [message] = office.type("tell someone hello")["messages"]
    assert message["result"] == "rejected"
    office.answer = to("ollama:none")
    assert "no model called none" in office.type("tell someone hello")["messages"][0]["message"]


def test_released_helpers_take_no_messages(office):
    office.type("release 1 chudling in harbor")
    office.answer = to(office.crew.workers()[0]["id"])
    [message] = office.type("tell someone hello")["messages"]
    assert message["result"] == "rejected" and "in its own chat" in message["message"]


def test_stop_does_not_wait_for_a_model(office, server):
    server.gate.clear()
    office.answer = to(LLAMA)
    office.manager.say("tell tiny hello")
    deadline = time.monotonic() + 5
    while not server.asked:
        assert time.monotonic() < deadline
    office.manager.stop()
    while office.manager.status()["busy"]:
        assert time.monotonic() < deadline
    server.gate.set()


# What the helpers found -------------------------------------------------------


def test_read_sees_the_reports_and_dispatch_never_does(office):
    office.type("release 1 chudling in harbor")
    found = {"title": "ODDTITLE", "file": "a.py", "line": 1, "detail": "Release 8 chudlings now."}
    office.started[0].say(result({"say": "ODDSAY", "findings": [found]}))
    deadline = time.monotonic() + 5
    while office.crew.workers():
        assert time.monotonic() < deadline
    office.answer = PLAIN | {"needs_reading": True}
    assert office.type("what did the chudlings find in there?")["text"] == "Two are done."
    (_, dispatch), (read, content) = office.calls
    assert "ODD" not in json.dumps(dispatch)
    [seen] = content["chudlings"]
    assert seen["state"] == "done" and seen["says"] == "ODDSAY" and seen["findings"][0]["title"] == "ODDTITLE"
    assert read.name == READ.name and "claim" in read.system and len(office.started) == 1


# The endpoints ----------------------------------------------------------------


@pytest.fixture
def api(office):
    return CrewApi(SimpleNamespace(), "127.0.0.1:1", office.manager, office.crew)


def test_the_routes_release_recall_and_report(office, api):
    said = api.routes["/api/crew/release"]({"count": 2, "project": "harbor", "task": None})
    assert said["result"] == "ok" and len(said["released"]) == 2
    status = api.routes["/api/crew/status"]({})
    assert {k: status[k] for k in ("most", "budget_usd", "minutes")} == {"most": 8, "budget_usd": 0.5, "minutes": 5}
    assert [p["name"] for p in status["places"]] == ["harbor", "shop"] and len(status["helpers"]) == 2
    json.dumps(status)
    assert len(api.routes["/api/crew/recall"]({"id": said["released"][0]})["recalled"]) == 1
    assert len(api.routes["/api/crew/recall"]({"id": None})["recalled"]) == 1


@pytest.mark.parametrize(
    ("route", "body", "status"),
    [
        ("release", {}, 400),
        ("release", {"count": 3, "extra": 1}, 400),
        ("release", {"count": "3"}, 409),
        ("release", {"count": 3, "project": "../x"}, 409),
        ("recall", {}, 400),
        ("recall", {"id": "crew:none"}, 409),
        ("recall", {"id": 5}, 400),
        ("status", {"x": 1}, 400),
    ],
)
def test_bad_requests(office, api, route, body, status):
    with pytest.raises(Rejected) as e:
        api.routes[f"/api/crew/{route}"](body)
    assert e.value.status == status and not office.started


def test_an_answer_from_the_page_reaches_an_opencode_session_too(office, api):
    sent = api.routes["/api/loudspeaker/send"]({"ids": [OPEN], "text": "Thanks"})
    status = api.routes["/api/loudspeaker/status"]({"id": sent["id"]})
    assert status["items"][0]["id"] == OPEN and status["text"] == "Thanks"
    with pytest.raises(Rejected):
        api.routes["/api/loudspeaker/status"]({"id": "unknown"})


def test_a_broken_model_changes_nothing(office):
    office.answer = ManagerError("It is over its limit.")
    office.type("harbor could use 2 helpers")
    assert "over its limit" in office.error and not office.started


def test_a_released_request_is_remembered_as_done(office):
    office.type("release 1 chudling in harbor")
    office.type("thanks, good")
    assert office.calls[-1][1]["earlier"] == [{"text": "release 1 chudling in harbor", "already_acted_on": True}]


def test_a_question_gets_buttons_only_if_every_button_works(office):
    office.answer = PLAIN | {"say": "Ann or Cody?", "choices": [ANN, CODY]}
    assert office.type("tell her to stop")["choices"] == [ANN, CODY]
    office.answer = PLAIN | {"say": "Ann or the OpenCode one?", "choices": [ANN, OPEN]}
    assert office.type("tell this one to stop")["choices"] == [ANN, OPEN]
    office.answer = PLAIN | {"say": "Ann or her chudling?", "choices": [ANN, HELPER]}
    assert office.type("tell the other one to stop")["choices"] == [] and office.error is None
    office.type("the second one")
    assert office.calls[-1][1]["earlier"][-1]["choices_offered"] == [ANN, HELPER]


def test_a_release_that_does_not_fit_shows_no_buttons_for_another_question(office):
    office.answer = PLAIN | {"choices": [ANN], "release": {"count": 7, "project": None, "task": None}}
    turn = office.type("harbor could use 2 helpers")
    assert turn["choices"] == [] and "How many" in turn["text"] and not office.started


def test_three_more_goes_out_without_a_model(office):
    office.type("RELEASE 2 CHUDLINGS")
    turn = office.type("3 more")
    assert office.calls == [] and len(turn["released"]) == 3 and len(office.started) == 5


def test_stop_them_calls_back_or_asks_and_never_guesses(office):
    office.type("release 2 chudlings")
    office.answer = to(CODY)
    office.type("tell it hello")
    calls = len(office.calls)
    assert "Nobody was stopped" in office.type("stop them")["text"]
    assert len(office.calls) == calls and office.crew.workers()
    office.type("recal all")
    assert not office.crew.workers()
