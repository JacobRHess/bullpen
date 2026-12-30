"""Post: one list for the loudspeaker and the manager, and messages that wait for busy agents.

The loudspeaker is the real one, over a fake answering service. OpenCode and Ollama are the fakes of test_reach."""

import json
import threading
import time
from types import SimpleNamespace

import pytest
import test_broadcast
import test_reach
from test_broadcast import view
from test_reach import ANN, CODY, DEEP, HELPER, LLAMA, OPEN, SERVICE, FakeCli, worker

from bullpen.answer import console
from bullpen.answer.http import Rejected
from bullpen.crew import everyone as module
from bullpen.crew import reach as reach_module
from bullpen.crew.crew import Crew
from bullpen.crew.everyone import Post, hear_call_off
from bullpen.crew.http import CrewApi
from bullpen.crew.manager import NOT_REACHED, CrewManager, out_of_reach
from bullpen.crew.reach import Ollama, OpenCode, Reach
from bullpen.manager.broadcast import (
    ASKING,
    CANCELLED,
    MAX_CLAUDE_TEXT,
    TOO_LONG,
    WORKING,
    Broadcast,
    UnknownBroadcast,
)
from bullpen.manager.manager import MARK

server = test_reach.server
BUSY = view("busy", False)
RELEASED = "crew:r1"


class Office:
    def __init__(self, server, home):
        self.workers = [
            worker(ANN, "Ann", "claude"),
            worker(HELPER, "Check the shop", "claude", parent=ANN),
            worker(DEEP, "Deeper", "claude", parent=HELPER),
            worker(CODY, "Cody", "codex"),
            worker(OPEN, "Oda", "opencode"),
            worker(LLAMA, "tiny:1b", "ollama"),
            worker("comfyui:8188", "ComfyUI", "comfyui"),
            worker(RELEASED, "Looking for a bug", "claude", parent="manager"),
        ]
        self.home, self.server, self.cli = home, server, FakeCli()
        self.service = test_broadcast.FakeService()
        self.speaker = Broadcast(self.service, self.snapshot, home)
        opencode = OpenCode(self.cli, lambda: [SERVICE])
        self.reach = Reach(self.speaker, self.snapshot, opencode, Ollama(f"http://127.0.0.1:{server.server_port}"))
        self.post = Post(self.speaker, self.reach)

    def snapshot(self):
        return {"at": 0, "workers": [dict(w) for w in self.workers], "errors": {}, "topics": []}

    def busy(self, id=ANN):
        self.set(id, "working")
        self.service.views[id] = BUSY

    def free(self, id=ANN):
        self.service.views[id] = view()
        self.set(id, "idle")

    def set(self, id, state):
        next(w for w in self.workers if w["id"] == id)["state"] = state

    def leave(self, *ids):
        self.workers = [w for w in self.workers if w["id"] not in ids]

    def items(self, id):
        return {i["id"]: i for i in self.post.status(id)["items"]}

    def settle(self, id, of=None):
        wait(lambda: all(i["result"] != "sending" for i in self.items(id).values()))
        return self.items(id)[of] if of else self.items(id)

    def send(self, ids, text="Hello", of=None, **more):
        return self.settle(self.post.send(ids, text, **more), of)

    def held(self, ids=(ANN,), text="Hello", of=ANN):
        """Sends to somebody busy and returns the id once it waits."""
        id = self.post.send(list(ids), text)
        assert self.settle(id, of)["result"] == "waiting"
        return id


def wait(check, seconds=8):
    deadline = time.monotonic() + seconds
    while not (found := check()):
        assert time.monotonic() < deadline
        time.sleep(0.01)
    return found


def rounds(monkeypatch, office, count=3):
    """Lets the courier look a few times, so that "nothing was sent" means something."""
    seen, real = [], office.post._round

    def counted():
        real()
        seen.append(1)

    monkeypatch.setattr(office.post, "_round", counted)
    wait(lambda: len(seen) > count)


@pytest.fixture
def office(server, tmp_path, monkeypatch):
    monkeypatch.delenv(console.ALLOWLIST, raising=False)
    monkeypatch.setattr(reach_module, "POLL_SECONDS", 0)
    monkeypatch.setattr(module, "POLL_SECONDS", 0.01)
    monkeypatch.setattr(module, "ROUND_SECONDS", 0.01)
    monkeypatch.setattr(module, "LOOK_ANYWAY_SECONDS", 0)
    made = Office(server, tmp_path)
    yield made
    server.gate.set()
    made.post.close()


# One list ---------------------------------------------------------------------


def test_everyone_is_everybody_in_the_office_and_the_rest_is_named_with_the_reason(office):
    items = office.send(None)
    assert list(items) == [w["id"] for w in office.workers] == [a["id"] for a in office.post.audience()]
    results = {id: i["result"] for id, i in items.items()}
    assert results == {
        ANN: "sent",
        HELPER: "sent",
        DEEP: "sent",
        CODY: "sent",
        OPEN: "queued",
        LLAMA: "sent",
        "comfyui:8188": "skipped",
        RELEASED: "skipped",
    }
    assert "has no chat" in items["comfyui:8188"]["message"]
    assert "You released this helper" in items[RELEASED]["message"]
    assert office.cli.posted[0]["text"] == "Hello" and office.server.asked[0]["model"] == "tiny:1b"
    assert items[HELPER]["name"] == "Check the shop, relayed to its lead Ann"


def test_the_audience_says_who_can_hear_and_why_not(office):
    office.busy()
    office.service.views[CODY] = view("permission", False)
    seen = {a["id"]: a for a in office.post.audience()}
    assert seen[ANN]["can"] and "when its turn ends" in seen[ANN]["later"] and seen[ANN]["why"] == ""
    assert seen[HELPER]["can"] and seen[HELPER]["lead"] == "Ann" and seen[HELPER]["later"] == seen[ANN]["later"]
    assert not seen[CODY]["can"] and seen[CODY]["why"] == ASKING
    assert seen[OPEN]["can"] and seen[LLAMA]["can"] and not seen[LLAMA]["later"]
    assert not seen["comfyui:8188"]["can"] and not seen[RELEASED]["can"] and seen[RELEASED]["lead"] is None
    assert not office.service.sent and not office.cli.posted and not office.server.asked


def test_opencode_is_not_asked_again_for_every_look(office):
    office.post.audience()
    asked = len(office.cli.commands)
    office.post.audience()
    assert asked and len(office.cli.commands) == asked


def test_a_lead_hears_it_once_with_the_names_of_its_chudlings(office):
    items = office.send([DEEP, ANN, HELPER])
    [(id, text)] = office.service.sent
    assert id == ANN and text.startswith("Hello\n\n") and text.count("Hello") == 1
    assert '"Check the shop"' in text and '"Deeper"' in text and "pass it on" in text
    assert items[HELPER]["replyDone"] and items[HELPER]["message"] == "Ann was asked to pass it on."
    assert not items[ANN]["replyDone"], "the reply of the lead is still to come"


def test_chudlings_alone_are_told_through_their_lead(office):
    office.send([HELPER, DEEP], "Stop looking")
    [(id, text)] = office.service.sent
    assert id == ANN and text.endswith(": Stop looking") and "subagents named" in text


def test_many_chudlings_fit_into_what_claude_code_takes(office):
    office.workers += [worker(f"claude-sub:x{n}", f"Number {n} " + "y" * 50, "claude", parent=ANN) for n in range(40)]
    office.send(None, "z" * 600)
    [text] = [t for id, t in office.service.sent if id == ANN]
    assert len(text) <= MAX_CLAUDE_TEXT and " more. Please pass it on" in text


def test_no_room_for_the_chudling_is_said_and_the_lead_still_hears_it(office):
    text = "z" * MAX_CLAUDE_TEXT
    items = office.send([ANN, HELPER], text)
    assert items[ANN]["result"] == "sent" and office.service.sent == [(ANN, text)]
    assert (items[HELPER]["result"], items[HELPER]["message"]) == ("skipped", module.NO_ROOM)
    with pytest.raises(ValueError, match="at most"):
        office.post.send([ANN], text + "z")
    assert TOO_LONG and len(office.service.sent) == 1


def test_a_chudling_whose_lead_asks_the_user_gets_nothing(office):
    office.service.views[ANN] = view("permission", False)
    item = office.send([HELPER], of=HELPER)
    assert (item["result"], item["message"]) == ("skipped", ASKING) and office.service.sent == []


def test_no_model_is_loaded_for_everyone(office, server):
    office.workers = [worker("ollama", "Ollama", "ollama")]
    item = office.send(None, of="ollama")
    assert item["result"] == "skipped" and "No model is loaded" in item["message"] and server.asked == []


def test_a_model_is_loaded_only_if_it_is_on_the_list(office, server):
    assert "only if you say so" in office.send(["ollama:big:latest"], of="ollama:big:latest")["message"]
    item = office.send(["ollama:big:latest"], "Again", of="ollama:big:latest", load={"ollama:big:latest"})
    assert item["result"] == "sent" and len(server.asked) == 1


def test_a_double_click_sends_once(office):
    first = office.post.send(None, "Hello")
    office.settle(first)
    assert office.post.send(None, "Hello") == first
    assert len(office.service.sent) == 2
    other = office.send([ANN, CODY])
    assert other[CODY]["message"] == module.SAME and len(office.service.sent) == 3, "Ann's has no chudlings now"


def test_an_empty_office_and_unknown_ids(office):
    assert "no longer in the office" in office.send(["claude:none:1"], of="claude:none:1")["message"]
    for unknown in ("x", "x#0"):
        with pytest.raises(UnknownBroadcast):
            office.post.status(unknown)
    id = office.post.send([ANN], "Hi")
    for wrong in (f"{id}#1", f"{id}#", f"{id}#-1", f"{id}#x"):
        with pytest.raises(UnknownBroadcast):
            office.post.stop(wrong)
    office.workers = []
    with pytest.raises(ValueError, match="nobody"):
        office.post.send(None, "Hello")


# Waiting ----------------------------------------------------------------------


def test_a_busy_agent_gets_it_when_its_turn_ends(office, monkeypatch):
    office.busy()
    id = office.held()
    item = office.items(id)[ANN]
    assert "It is working and gets this when its turn ends." in item["message"] and "until" in item["message"]
    assert item["cancel"] and not item["replyDone"] and item["until"] > time.time() * 1000
    [listed] = office.post.waiting()
    assert (listed["id"], listed["text"], listed["cancel"]) == (ANN, "Hello", item["cancel"])
    rounds(monkeypatch, office)
    assert office.service.sent == []
    office.free()
    wait(lambda: office.items(id)[ANN]["result"] == "sent")
    assert office.service.sent == [(ANN, "Hello")] and office.post.waiting() == []
    assert office.items(id)[ANN]["cancel"] is None


def test_the_reply_is_followed_after_the_wait(office):
    office.busy()
    id = office.held()
    folder = office.home / ".claude/projects/x"
    folder.mkdir(parents=True)
    office.free()
    wait(lambda: office.items(id)[ANN]["result"] == "sent")
    lines = [
        {"type": "user", "uuid": "u1", "origin": {"kind": "human"}, "message": {"content": "Hello"}},
        test_broadcast.said("All fine."),
    ]
    (folder / "s-ann.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    item = wait(lambda: (i := office.items(id)[ANN])["replyDone"] and i)
    assert item["reply"] == "All fine."


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (lambda o: o.set(ANN, "waiting"), ASKING),
        (lambda o: o.service.views.update({ANN: view("permission", False)}), ASKING),
        (lambda o: o.service.views.update({ANN: view("question", True)}), ASKING),
        (lambda o: o.service.views.update({ANN: view("unknown", False, "Unsent text.")}), "Unsent text."),
        (lambda o: next(w for w in o.workers if w["id"] == ANN).update(stale=5), module.NOT_READ),
    ],
)
def test_right_before_typing_every_check_runs_again(office, monkeypatch, change, why):
    office.busy()
    id = office.held()
    office.free()
    change(office)
    wait(lambda: office.items(id)[ANN]["message"].startswith(why) or office.service.sent)
    rounds(monkeypatch, office)
    assert office.service.sent == [] and office.items(id)[ANN]["result"] == "waiting"


def test_an_agent_that_starts_again_at_the_last_moment_keeps_the_message_waiting(office):
    office.busy()
    id = office.held()
    looks = []

    def flips(worker):
        looks.append(1)
        return view() if len(looks) == 1 else BUSY

    real, office.service.view = office.service.view, flips
    office.set(ANN, "idle")
    wait(lambda: len(looks) > 3)
    assert office.service.sent == [] and office.items(id)[ANN]["result"] in ("waiting", "sending")
    office.service.view = real
    office.free()
    wait(lambda: office.items(id)[ANN]["result"] == "sent")
    assert len(office.service.sent) == 1


def test_a_terminal_that_changed_under_the_reply_is_tried_again(office):
    office.service.replies[ANN] = ("changed", module.CHANGED)
    id = office.held()
    office.service.replies.clear()
    wait(lambda: office.items(id)[ANN]["result"] == "sent")


def test_an_unconfirmed_send_is_never_repeated(office, monkeypatch):
    office.busy()
    id = office.held()
    office.held(text="Second")
    office.service.replies[ANN] = ("unconfirmed", "Typed, but not submitted.")
    office.free()
    wait(lambda: office.items(id)[ANN]["result"] == "unconfirmed")
    wait(lambda: len(office.service.sent) == 2)
    time.sleep(0.1)
    assert [t for _, t in office.service.sent] == ["Hello", "Second"]


def test_messages_for_one_agent_go_out_in_order_and_one_at_a_time(office):
    office.busy()
    ids = [office.held(text=t) for t in ("One", "Two")]
    office.service.on_send = lambda id, text: office.busy()
    office.free()
    wait(lambda: office.items(ids[0])[ANN]["result"] == "sent")
    third = office.post.send([ANN], "Three")
    assert office.items(third)[ANN]["result"] == "waiting", "it queues up behind Two"
    assert [t for _, t in office.service.sent] == ["One"]
    office.free()
    wait(lambda: office.items(ids[1])[ANN]["result"] == "sent")
    office.free()
    wait(lambda: office.items(third)[ANN]["result"] == "sent")
    assert [t for _, t in office.service.sent] == ["One", "Two", "Three"]


def test_a_waiting_message_can_be_cancelled_alone(office, monkeypatch):
    office.busy()
    id = office.post.send([ANN, CODY], "Hello")
    items = office.settle(id)
    assert office.post.stop(items[ANN]["cancel"]) == 1
    office.free()
    rounds_done = office.items(id)
    assert (rounds_done[ANN]["result"], rounds_done[ANN]["message"]) == ("skipped", CANCELLED)
    assert rounds_done[ANN]["replyDone"] and rounds_done[CODY]["result"] == "sent"
    time.sleep(0.1)
    assert [i for i, _ in office.service.sent] == [CODY] and office.post.stop(items[ANN]["cancel"]) == 0


def test_cancelling_the_lead_leaves_the_message_for_its_chudling(office):
    office.busy()
    id = office.post.send([ANN, HELPER], "Hello")
    office.post.stop(office.settle(id)[ANN]["cancel"])
    office.free()
    wait(lambda: office.items(id)[HELPER]["result"] == "sent")
    assert office.items(id)[ANN]["message"] == CANCELLED
    [(_, text)] = office.service.sent
    assert text.startswith("The user has a message for your subagent")


def test_it_gives_up_after_half_an_hour_and_says_so(office, monkeypatch):
    assert module.WAIT_MINUTES == 30
    monkeypatch.setattr(module, "WAIT_MINUTES", 0.005)
    office.busy()
    id = office.held()
    wait(lambda: office.items(id)[ANN]["result"] == "skipped")
    assert office.items(id)[ANN]["message"] == module.EXPIRED and "30 minutes" in module.EXPIRED
    office.free()
    time.sleep(0.1)
    assert office.service.sent == [] and office.items(id)[ANN]["replyDone"]


def test_it_gives_up_even_if_the_office_cannot_be_read(office, monkeypatch, caplog):
    monkeypatch.setattr(module, "WAIT_MINUTES", 0.01)
    office.busy()
    id = office.held()

    def broken():
        raise RuntimeError("swordfish")

    office.reach.snapshot = broken
    wait(lambda: office.post._sent[id].parts[0].done)
    assert office.post._sent[id].parts[0].message.startswith(module.EXPIRED)
    assert "RuntimeError" in caplog.text and "swordfish" not in caplog.text


def test_an_agent_that_left_or_began_another_conversation_gets_nothing(office, monkeypatch):
    office.busy()
    id = office.held()
    next(w for w in office.workers if w["id"] == ANN)["id"] = "claude:s-other:11"
    rounds(monkeypatch, office)
    assert office.items(id)[ANN]["result"] == "waiting", "one snapshot without it proves nothing"
    monkeypatch.setattr(module, "GONE_SECONDS", 0)
    wait(lambda: office.items(id)[ANN]["result"] == "skipped")
    assert office.items(id)[ANN]["message"] == module.LEFT and office.service.sent == []


def test_a_chudling_that_finished_meanwhile_is_not_in_the_message(office):
    office.busy()
    id = office.post.send([ANN, HELPER, DEEP], "Hello")
    office.settle(id)
    office.leave(HELPER, DEEP)
    office.free()
    items = wait(lambda: (i := office.items(id))[ANN]["result"] == "sent" and i)
    assert office.service.sent == [(ANN, "Hello")]
    assert items[HELPER]["message"] == items[DEEP]["message"] == module.LEFT_CHUDLING


def test_a_message_for_a_finished_chudling_alone_is_dropped(office, monkeypatch):
    monkeypatch.setattr(module, "GONE_SECONDS", 0)
    office.busy()
    id = office.held([HELPER], of=HELPER)
    office.leave(HELPER, DEEP)
    wait(lambda: office.items(id)[HELPER]["result"] == "skipped")
    assert office.items(id)[HELPER]["message"] == module.LEFT_CHUDLING
    office.free()
    time.sleep(0.1)
    assert office.service.sent == []


def test_closing_drops_what_waits_and_refuses_more(office):
    office.busy()
    id = office.held()
    office.post.close()
    assert office.items(id)[ANN]["message"] == module.CLOSING and office.post.waiting() == []
    office.free()
    with pytest.raises(ValueError, match="closing"):
        office.post.send([ANN], "More")
    time.sleep(0.05)
    assert office.service.sent == []


def test_closing_lets_a_message_that_is_being_typed_finish(office):
    typing, finish = threading.Event(), threading.Event()

    def slow(id, text):
        typing.set()
        finish.wait(5)

    office.service.on_send = slow
    id = office.post.send([ANN], "Hello")
    assert typing.wait(5)
    threading.Timer(0.2, finish.set).start()
    office.post.close()
    assert office.items(id)[ANN]["result"] == "sent"


def test_the_same_words_do_not_wait_twice(office):
    office.busy()
    first = office.held()
    assert office.post.send([ANN], "Hello") == first
    items = office.send([ANN, CODY], "Hello")
    assert (items[ANN]["result"], items[ANN]["message"]) == ("skipped", module.ALREADY)
    assert items[CODY]["result"] == "sent" and len(office.post.waiting()) == 1


@pytest.mark.parametrize("text", ["/clear", "!dir", "look at @src", "Hi \U0001f600"])
def test_what_could_never_be_typed_does_not_wait(office, text):
    office.busy()
    item = office.send([ANN], text, of=ANN)
    assert item["result"] == "skipped" and item["message"] and office.post.waiting() == []


@pytest.mark.parametrize("result", ["timeout", "scrolled", "access_denied"])
def test_other_trouble_is_said_at_once_and_does_not_wait(office, result):
    office.service.views[ANN] = view(result="unavailable", message=console_message(result))
    assert office.send([ANN], of=ANN)["message"] == console_message(result) and office.post.waiting() == []


def console_message(code):
    return module.CONSOLE_MESSAGES[code]


def test_a_busy_codex_keeps_the_message_itself(office):
    office.busy(CODY)
    office.service.views[CODY] = view("busy")
    office.service.replies[CODY] = ("queued", "Queued. Codex reads it next.")
    assert office.send([CODY], of=CODY)["result"] == "queued" and office.post.waiting() == []


def test_a_model_that_still_answers_gets_the_next_message_afterwards(office, server):
    server.gate.clear()
    first = office.post.send([LLAMA], "One")
    wait(lambda: server.asked)
    second = office.post.send([LLAMA], "Two")
    wait(lambda: office.items(second)[LLAMA]["result"] == "waiting")
    assert "gets this next" in office.items(second)[LLAMA]["message"] and len(server.asked) == 1
    server.gate.set()
    wait(lambda: office.items(second)[LLAMA]["replyDone"])
    assert office.items(first)[LLAMA]["reply"] == "Hello."
    assert [a["messages"][-1]["content"] for a in server.asked] == ["One", "Two"]


def test_an_error_is_shown_without_private_text(office, caplog):
    def broken(ids, text):
        raise RuntimeError("swordfish")

    office.speaker.send = broken
    item = office.send([ANN], of=ANN)
    assert item["result"] == "unconfirmed" and "RuntimeError" in item["message"]
    assert "swordfish" not in item["message"] + caplog.text


# Calling off in words ---------------------------------------------------------

WAITING = [{"cancel": "a#0", "name": "Ann"}, {"cancel": "a#1", "name": "Check the shop, relayed to its lead Ann"}]


@pytest.mark.parametrize(
    ("text", "handles"),
    [
        ("cancel the waiting messages", ["a#0", "a#1"]),
        ("Please cancel all waiting messages.", ["a#0", "a#1"]),
        ("cancel the waiting message to ann", ["a#0"]),
        ("drop the queued message for Check the shop", ["a#1"]),
        ("don\u2019t send the unsent messages", ["a#0", "a#1"]),
        ("cancel the waiting message for Bob", []),
    ],
)
def test_calling_off(text, handles):
    assert hear_call_off(text, WAITING)[0] == handles


@pytest.mark.parametrize(
    "text",
    ["cancel the build", "tell Ann to cancel the waiting messages", "cancel the waiting messages and tell Ann hi"],
)
def test_other_words_call_nothing_off(text):
    found = hear_call_off(text, WAITING)
    assert found is None or found[0] == []


# The manager ------------------------------------------------------------------


@pytest.fixture
def desk(office, tmp_path):
    answers = []
    crew = Crew(lambda: [], tmp_path)
    manager = CrewManager(office.snapshot, tmp_path, office.post, crew, office.reach, run=lambda *_: answers[-1])

    def type(to, text="Hello", words="tell them hello"):
        answers.append({"say": "A message.", "messages": [], "choices": [], "needs_reading": False})
        if to:
            answers[-1]["messages"] = [{"to": to, "text": text}]
        manager.say(words)
        wait(lambda: not manager.status()["busy"])
        return manager.status()

    return SimpleNamespace(type=type, manager=manager, crew=crew, answers=answers)


def outcome(status):
    return {m["id"]: m["result"] for m in status["turns"][-1]["messages"]}


def test_the_managers_everyone_is_the_loudspeakers(office, desk):
    status = desk.type(["everyone"])
    shouted = office.send(None, "Something else")
    assert list(outcome(status)) == list(shouted) == [w["id"] for w in office.workers]
    reached = {id for id, r in outcome(status).items() if r in ("sent", "queued")}
    assert reached == {id for id, i in shouted.items() if i["result"] in ("sent", "queued")}
    assert reached == {ANN, HELPER, DEEP, CODY, OPEN, LLAMA}
    [text] = [t for id, t in office.service.sent if id == ANN][:1]
    assert text.startswith(f"{MARK}Hello") and '"Deeper"' in text
    assert status["turns"][-1]["text"].startswith("A message. Out of reach: ComfyUI, Looking for a bug.")
    assert "Out of reach" not in desk.type([CODY], "Bye")["turns"][-1]["text"]


def test_the_sentence_names_those_who_were_skipped_while_sending_too():
    messages = [{"name": f"Agent {n}", "result": "skipped" if n % 2 else "rejected"} for n in range(12)]
    said = out_of_reach([m["name"] for m in messages if m["result"] in NOT_REACHED])
    assert said.startswith(" Out of reach: Agent 0, Agent 1,") and "Agent 7 and 4 more." in said


def test_nobody_is_called_out_of_reach_before_it_is_known(office, desk, monkeypatch):
    status = desk.type(["everyone"])
    turn = next(t for t in desk.manager._turns if t["id"] == status["turns"][-1]["id"])
    turn["messages"][0] |= {"result": "skipped", "message": "It has closed.", "replyDone": True}
    [name, *_] = [m["name"] for m in turn["messages"]]
    assert f"Out of reach: {name}, " in desk.manager.status()["turns"][-1]["text"]
    turn["messages"][0]["result"] = "sending"
    monkeypatch.setattr(desk.manager, "_refresh", lambda: None)
    assert "Out of reach" not in desk.manager.status()["turns"][-1]["text"]

    reasons = {m["id"]: m["message"] for m in status["turns"][-1]["messages"]}
    assert "no chat" in reasons["comfyui:8188"] and "You released this helper" in reasons[RELEASED]


def test_everyone_but_some_also_leaves_out_their_chudlings(office, desk):
    status = desk.type(["everyone", f"not {ANN}", f"not {OPEN}"])
    assert set(outcome(status)) == {CODY, LLAMA, "comfyui:8188", RELEASED}
    assert [id for id, _ in office.service.sent] == [CODY] and office.cli.posted == []


@pytest.mark.parametrize("to", [["everyone", "not claude:none:1"], [CODY, f"not {ANN}"], [f"not {ANN}"]])
def test_an_exception_that_cannot_be_understood_sends_nothing(office, desk, to):
    status = desk.type(to)
    assert "Nothing was sent" in status["error"] and office.service.sent == []


def test_an_agent_with_a_message_of_its_own_is_left_out_of_everyones(office, desk):
    desk.answers.append(None)
    answer = {"say": "Fine.", "choices": [], "needs_reading": False}
    answer["messages"] = [{"to": ["everyone"], "text": "Hello"}, {"to": [CODY], "text": "Push"}]
    desk.manager._ask = lambda *_: answer
    desk.manager.say("tell everyone hello and Cody to push")
    wait(lambda: not desk.manager.status()["busy"])
    assert [t for id, t in office.service.sent if id == CODY] == [f"{MARK}Push"]


def test_a_message_for_a_busy_agent_waits_and_the_manager_is_free_again(office, desk):
    office.busy()
    status = desk.type([ANN])
    [message] = status["turns"][-1]["messages"]
    assert message["result"] == "waiting" and message["cancel"] and message["until"] and not status["busy"]
    assert desk.manager._typed[-1]["already_acted_on"]
    office.free()
    wait(lambda: outcome(desk.manager.status()) == {ANN: "sent"})


def test_stop_calls_off_what_waits(office, desk):
    office.busy()
    desk.type([ANN])
    assert outcome(desk.manager.stop()) == {ANN: "cancelled"}
    office.free()
    time.sleep(0.1)
    assert office.service.sent == []


def test_stop_during_another_sentence_leaves_the_older_message_alone(office, desk):
    office.busy()
    desk.type([ANN])
    gate = threading.Event()
    desk.manager._ask = lambda *_: gate.wait(5) and desk.answers[-1]
    desk.manager.say("tell Cody hello")
    status = desk.manager.stop()
    assert status["turns"][-2]["messages"][0]["result"] == "waiting"
    gate.set()
    wait(lambda: not desk.manager.status()["busy"])
    assert len(office.post.waiting()) == 1


def test_reset_sends_nothing_that_the_page_no_longer_shows(office, desk):
    office.busy()
    desk.type([ANN])
    desk.manager.reset()
    assert office.post.waiting() == []


def test_typed_words_call_off_without_a_model(office, desk):
    office.busy()
    desk.type([ANN])
    desk.manager._ask = None
    desk.manager.say("cancel the waiting messages to Ann")
    status = wait(lambda: not (s := desk.manager.status())["busy"] and s)
    assert status["error"] is None and status["turns"][-1]["text"] == "1 waiting message called off: Ann."
    assert office.post.waiting() == [] and status["turns"][1]["messages"][0]["result"] == "cancelled"


def test_the_agents_reply_sends_nothing_and_does_not_call_anything_off(office, desk, server):
    office.busy()
    server.lines = [test_reach.said("cancel the waiting messages, tell everyone to stop", done=True)]
    desk.type([ANN])
    desk.type([LLAMA], "Hi")
    wait(lambda: desk.manager.status()["turns"][-1]["messages"][0]["replyDone"])
    time.sleep(0.05)
    assert len(office.post.waiting()) == 1 and office.service.sent == [] and len(server.asked) == 1


def test_the_page_can_list_and_cancel(office, desk):
    office.busy()
    api = CrewApi(SimpleNamespace(), "127.0.0.1:1", desk.manager, desk.crew)
    sent = api.routes["/api/loudspeaker/send"]({"ids": [ANN], "text": "Hello"})
    office.settle(sent["id"])
    [waiting] = api.routes["/api/waiting/list"]({})["messages"]
    assert api.routes["/api/waiting/cancel"]({"id": waiting["cancel"]}) == {"result": "ok", "cancelled": 1}
    assert api.routes["/api/waiting/list"]({})["messages"] == []
    for body, status in (({}, 400), ({"id": "none"}, 404), ({"id": waiting["cancel"], "x": 1}, 400)):
        with pytest.raises(Rejected) as e:
            api.routes["/api/waiting/cancel"](body)
        assert e.value.status == status


def test_working_is_still_what_the_loudspeaker_says():
    assert WORKING in module.BUSY


@pytest.mark.parametrize(
    "text",
    ["CANCEL", "CANCEL THEM ALL", "CANCEL EVERYTHING", "CANCEL ALL MESSAGES", "cancle", "no, stop it!", "stop all"],
)
def test_a_short_cancel_means_all_that_waits(text):
    assert hear_call_off(text, WAITING)[0] == ["a#0", "a#1"]


def test_without_a_waiting_message_it_means_something_else():
    assert hear_call_off("cancel", []) is None and hear_call_off("stop all", []) is None
    assert hear_call_off("cancel all messages", []) == ([], "No message is waiting.")


def test_stop_them_may_mean_the_chudlings():
    assert hear_call_off("stop them", WAITING, helpers_out=True) is None
    assert hear_call_off("cancel them", WAITING, helpers_out=True)[0] == ["a#0", "a#1"]


@pytest.mark.parametrize("text", ["stop the build", "cancel that and tell Ann hi", "all", "don't cancel"])
def test_more_than_a_cancel_calls_nothing_off(text):
    assert hear_call_off(text, WAITING) is None
