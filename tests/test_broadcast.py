import json
import threading
import time
from datetime import UTC, datetime

import pytest

from bullpen.answer.console import ConsoleError
from bullpen.manager import broadcast as module
from bullpen.manager.broadcast import Broadcast, UnknownBroadcast

ANN, BOB, SUB = "claude:s-ann:11", "claude:s-bob:12", "claude-sub:s1"
COD, NEW = "codex:t-1", "codex-pid:77"
HELLO = "How is it going?"


def worker(id, name, kind="claude", state="idle", **more):
    return {"id": id, "name": name, "kind": kind, "state": state, "detail": {}} | more


def view(kind="composer", takes_text=True, title="", result="ok", message=""):
    prompt = {"kind": kind, "title": title, "takes_text": takes_text, "fingerprint": f"f-{kind}"}
    return {"result": result, "message": message, "prompt": prompt if result == "ok" else None}


def screen(columns=120, rows=40):
    return ["", "─" * columns] + [""] * (rows - 2)


class FakeService:
    def __init__(self):
        self.views, self.replies, self.sent = {}, {}, []
        self.on_send = lambda id, text: None
        self.guard, self.active, self.most = threading.Lock(), 0, 0
        self.screen = screen()

    def _find(self, id):
        service = self

        class Terminal:
            def _read(self):
                if isinstance(service.screen, Exception):
                    raise service.screen
                return service.screen

        return Terminal()

    def view(self, id):
        found = self.views.get(id, view())
        if isinstance(found, Exception):
            raise found
        return found

    def reply(self, id, fingerprint, option=None, text=None):
        assert option is None
        assert fingerprint == self.view(id)["prompt"]["fingerprint"]
        with self.guard:
            self.sent.append((id, text))
            self.active += 1
            self.most = max(self.most, self.active)
        try:
            self.on_send(id, text)
        finally:
            with self.guard:
                self.active -= 1
        result, message = self.replies.get(id, ("sent", "Sent."))
        return {"result": result, "message": message}


class Office:
    def __init__(self, home):
        self.workers = [
            worker(ANN, "Ann"),
            worker(BOB, "Bob"),
            worker(SUB, "Helper", parent=ANN),
            worker(COD, "Cody", "codex"),
            worker("ollama", "Llama", "ollama"),
        ]
        self.claude = home / ".claude/projects/x"
        self.codex = home / ".codex/sessions/2026/12"
        self.claude.mkdir(parents=True)
        self.codex.mkdir(parents=True)
        self.files = {
            ANN: self.claude / "s-ann.jsonl",
            BOB: self.claude / "s-bob.jsonl",
            COD: self.codex / "rollout-t-1.jsonl",
        }
        self.service = FakeService()
        self.speaker = Broadcast(self.service, lambda: {"workers": self.workers}, home)
        self.count = 0

    def write(self, id, *entries):
        with open(self.files[id], "a", encoding="utf-8", newline="\n") as f:
            f.writelines(json.dumps(entry) + "\n" for entry in entries)

    def user(self, text, origin="human", **more):
        self.count += 1
        entry = {"type": "user", "uuid": f"u{self.count}", "message": {"content": text}} | more
        return entry | ({"origin": {"kind": origin}} if origin else {})

    def send(self, ids, text=HELLO):
        broadcast = self.speaker.send(ids, text)
        self.settle(broadcast)
        return broadcast

    def settle(self, broadcast):
        deadline = time.monotonic() + 5
        while any(i["result"] == "sending" for i in self.speaker.status(broadcast)["items"]):
            assert time.monotonic() < deadline
            time.sleep(0.005)

    def item(self, broadcast):
        [item] = self.speaker.status(broadcast)["items"]
        return item


@pytest.fixture
def office(tmp_path):
    return Office(tmp_path)


def said(text, stop="end_turn", **more):
    content = [{"type": "text", "text": text}]
    return {"type": "assistant", "message": {"content": content, "stop_reason": stop}} | more


def codex(kind, turn, **more):
    return {"type": "event_msg", "payload": {"type": kind, "turn_id": turn} | more}


def codex_said(role, text, turn):
    part = "input_text" if role == "user" else "output_text"
    payload = {"type": "message", "role": role, "content": [{"type": part, "text": text}]}
    payload["internal_chat_message_metadata_passthrough"] = {"turn_id": turn}
    return {"type": "response_item", "payload": payload}


# Audience --------------------------------------------------------------------


def test_the_audience_is_the_main_sessions(office):
    agents = office.speaker.audience()
    assert [a["id"] for a in agents] == [ANN, BOB, COD]
    assert agents[0] == {
        "id": ANN,
        "name": "Ann",
        "kind": "claude",
        "state": "idle",
        "can": True,
        "why": "",
    }


@pytest.mark.parametrize(
    "id, seen, why",
    [
        (ANN, view("permission", False), "waiting for your answer"),
        (ANN, view("question", True), "waiting for your answer"),
        (ANN, view("busy", False), "Claude Code is working"),
        (ANN, view("unknown", False, "There may be unsent text"), "There may be unsent text."),
        (ANN, view("unknown", False), module.UNKNOWN_SCREEN),
        (ANN, view(result="unavailable", message="Closed."), "Closed."),
        (ANN, RuntimeError("swordfish"), "RuntimeError"),
        (COD, view("composer", False), "after a stopped turn"),
        (NEW, view("composer", False), "no conversation yet"),
    ],
)
def test_who_cannot_be_reached_and_why(office, id, seen, why, caplog):
    office.workers.append(worker(NEW, "New", "codex"))
    office.service.views[id] = seen
    agent = next(a for a in office.speaker.audience() if a["id"] == id)
    assert not agent["can"]
    assert why in agent["why"]
    assert "swordfish" not in agent["why"] + caplog.text

    item = office.item(office.send([id]))
    assert (item["result"], item["message"]) == ("skipped", agent["why"])
    assert item["replyDone"] and item["reply"] is None
    assert office.service.sent == []


def test_a_busy_codex_can_be_reached(office):
    office.service.views[COD] = view("busy")
    assert next(a for a in office.speaker.audience() if a["id"] == COD)["can"]


# Sending ---------------------------------------------------------------------


def test_everyone_gets_the_message_once_in_the_order_asked(office):
    status = office.speaker.status(office.send([COD, ANN, BOB]))
    assert sorted(office.service.sent) == [(ANN, HELLO), (BOB, HELLO), (COD, HELLO)]
    assert status["text"] == HELLO
    assert [i["name"] for i in status["items"]] == ["Cody", "Ann", "Bob"]
    assert {i["result"] for i in status["items"]} == {"sent"}
    assert not any(i["replyDone"] for i in status["items"])


@pytest.mark.parametrize(
    "id, why", [(SUB, "Ask its lead, Ann"), ("ollama", "can only message"), ("claude:x:1", "no longer")]
)
def test_others_are_never_messaged(office, id, why):
    item = office.item(office.send([id]))
    assert item["result"] == "skipped"
    assert why in item["message"]
    assert office.service.sent == []


def test_the_helper_of_a_helper_is_sent_to_the_main_session(office):
    office.workers.append(worker("claude-sub:deep", "Deeper helper", parent=SUB))
    item = office.item(office.send(["claude-sub:deep"]))
    assert item["result"] == "skipped" and "Ask its lead, Ann, instead." in item["message"]


def test_one_failure_does_not_stop_the_others(office):
    def fail(id, text):
        if id == ANN:
            raise RuntimeError("swordfish")

    office.service.on_send = fail
    office.service.replies[BOB] = ("changed", "Something else now.")
    ann, bob, cody = office.speaker.status(office.send([ANN, BOB, COD]))["items"]
    assert ann["result"] == "unconfirmed"
    assert "RuntimeError" in ann["message"] and "swordfish" not in ann["message"]
    assert (bob["result"], bob["message"]) == ("skipped", "Something else now.")
    assert cody["result"] == "sent"


def test_send_returns_at_once_and_a_double_click_sends_once(office):
    release = threading.Event()
    office.service.on_send = lambda id, text: release.wait(5)
    found = []
    clicks = [threading.Thread(target=lambda: found.append(office.speaker.send([ANN, BOB], HELLO))) for _ in range(8)]
    for click in clicks:
        click.start()
    for click in clicks:
        click.join(2)
    assert len(found) == 8 and len(set(found)) == 1
    assert {i["result"] for i in office.speaker.status(found[0])["items"]} == {"sending"}
    release.set()
    assert office.send([BOB, ANN]) == found[0]
    assert len(office.service.sent) == 2


def test_other_words_other_agents_or_later_is_a_new_message(office, monkeypatch):
    first = office.send([ANN])
    assert office.send([ANN], "Something else") != first
    assert office.send([ANN, BOB]) != first
    monkeypatch.setattr(module, "REPEAT_SECONDS", 0)
    assert office.send([ANN]) != first
    assert len(office.service.sent) == 5


def test_everyone_is_every_main_session_and_no_subagent(office):
    items = office.speaker.status(office.send(None))["items"]
    assert [i["id"] for i in items] == [ANN, BOB, COD]
    assert sorted(id for id, _ in office.service.sent) == [ANN, BOB, COD]


def test_a_second_click_for_everyone_sends_once_though_someone_came_in(office):
    first = office.send(None)
    office.workers.append(worker("claude:s-new:13", "New"))
    assert office.send(None) == first
    assert len(office.service.sent) == 3


def test_everyone_in_an_empty_office(office):
    office.workers = [w for w in office.workers if w["id"] in (SUB, "ollama")]
    with pytest.raises(ValueError, match="no Claude Code or Codex session"):
        office.speaker.send(None, HELLO)


def test_stop_cancels_only_what_is_not_sent_yet(office):
    started, release = threading.Event(), threading.Event()
    codexes = [f"codex:c{i}" for i in range(3)]
    office.workers = [worker(id, id, "codex") for id in codexes]

    def slow(id, text):
        started.set()
        release.wait(5)

    office.service.on_send = slow
    broadcast = office.speaker.send(None, HELLO)
    assert started.wait(5)
    assert office.speaker.stop(broadcast) == 2
    assert [i["result"] for i in office.speaker.status(broadcast)["items"]] == ["sending", "skipped", "skipped"]
    release.set()
    office.settle(broadcast)
    first, *others = office.speaker.status(broadcast)["items"]
    assert first["result"] == "sent"
    assert {(i["result"], i["message"], i["replyDone"]) for i in others} == {("skipped", module.CANCELLED, True)}
    assert office.speaker.stop(broadcast) == 0
    assert office.service.sent == [("codex:c0", HELLO)]


def test_stop_also_works_while_bullpen_looks_at_the_terminal(office):
    looking, release = threading.Event(), threading.Event()

    def look(id):
        looking.set()
        release.wait(5)
        return view()

    office.service.view = look
    broadcast = office.speaker.send([ANN], HELLO)
    assert looking.wait(5)
    assert office.speaker.stop(broadcast) == 1
    release.set()
    for thread in threading.enumerate():
        if thread.name == f"bullpen-{broadcast}":
            thread.join(5)
    assert office.item(broadcast)["message"] == module.CANCELLED
    assert office.service.sent == []


def test_an_unknown_message_cannot_be_stopped(office):
    with pytest.raises(UnknownBroadcast):
        office.speaker.stop("x")


def test_codex_goes_one_by_one_across_messages(office):
    office.service.on_send = lambda id, text: time.sleep(0.02)
    office.workers = [worker(f"codex:c{i}", "C", "codex") for i in range(6)]
    sent = [office.speaker.send([w["id"]], HELLO) for w in office.workers]
    for broadcast in sent:
        office.settle(broadcast)
    assert (len(office.service.sent), office.service.most) == (6, 1)


def test_what_reached_nobody_can_be_tried_again_at_once(office):
    office.service.views[ANN] = view("permission", False)
    first = office.send([ANN])
    office.service.views[ANN] = view()
    assert office.send([ANN]) != first
    assert office.service.sent == [(ANN, HELLO)]


def test_only_a_few_terminals_at_once_and_codex_one_by_one(office, monkeypatch):
    office.service.on_send = lambda id, text: time.sleep(0.02)
    codexes = [f"codex:c{i}" for i in range(4)]
    office.workers = [worker(id, id, "codex") for id in codexes]
    office.send(codexes)
    assert office.service.most == 1
    assert [id for id, _ in office.service.sent] == codexes
    claudes = [f"claude:s{i}:{i}" for i in range(20)]
    office.workers = [worker(id, id) for id in claudes]
    office.send(claudes)
    assert 1 < office.service.most <= module.AT_ONCE


@pytest.mark.parametrize(
    "ids, text", [([], "a"), ([ANN], " \n "), ([ANN], "a" * 4001), ([str(i) for i in range(101)], "a")]
)
def test_unusable_requests(office, ids, text):
    with pytest.raises(ValueError):
        office.speaker.send(ids, text)


def test_old_messages_are_forgotten(office, monkeypatch):
    monkeypatch.setattr(module, "MAX_KEPT", 2)
    first, *_ = [office.send([ANN], f"Message {i}") for i in range(3)]
    with pytest.raises(UnknownBroadcast):
        office.speaker.status(first)


# Long messages ---------------------------------------------------------------


def test_what_claude_code_would_take_for_a_paste_is_refused_before_any_key(office):
    office.send(None, "a" * module.MAX_CLAUDE_TEXT)
    assert len(office.service.sent) == 3
    for ids in (None, [ANN], [COD, ANN]):
        with pytest.raises(ValueError, match="at most 800 characters into Claude Code"):
            office.speaker.send(ids, "a" * (module.MAX_CLAUDE_TEXT + 1))
    assert len(office.service.sent) == 3


def test_codex_still_takes_a_long_message(office):
    assert office.item(office.send([COD], "a" * 4000))["result"] == "sent"
    office.workers = [w for w in office.workers if w["id"] not in (ANN, BOB)]
    office.send(None, "b" * 4000)
    assert [len(text) for _, text in office.service.sent] == [4000, 4000]


@pytest.mark.parametrize(
    "size, fits, too_many",
    [
        ((120, 40), "\n".join("a" * 15), "\n".join("a" * 16)),
        ((80, 24), "\n".join("a" * 7), "\n".join("a" * 8)),
        ((80, 24), "a" * 76 * 7, "a" * (76 * 7 + 1)),
        ((80, 24), "漢" * 38 * 7, "漢" * (38 * 7 + 1)),
        ((120, 12), "a\nb", "a\n\nb"),
    ],
)
def test_a_text_that_would_scroll_in_its_box_is_not_typed(office, size, fits, too_many):
    office.service.screen = screen(*size)
    item = office.item(office.send([ANN], too_many))
    assert (item["result"], item["message"], item["replyDone"]) == ("skipped", module.SMALL_WINDOW, True)
    assert office.service.sent == []
    assert office.item(office.send([ANN], fits))["result"] == "sent"


def test_a_window_whose_size_cannot_be_read_gets_nothing(office):
    office.service.screen = ConsoleError("gone", "")
    item = office.item(office.send([ANN]))
    assert (item["result"], item["message"]) == ("skipped", "This session has closed.")
    assert office.service.sent == []


# One conversation in two terminals -------------------------------------------

TWIN = "claude:s-ann:99"


def test_no_reply_is_claimed_when_two_terminals_share_a_transcript(office):
    office.workers.append(worker(TWIN, "Ann"))
    broadcast = office.send([ANN, TWIN, BOB])
    office.write(ANN, office.user(HELLO), said("I am window 2."), office.user(HELLO), said("I am window 1."))
    office.write(BOB, office.user(HELLO), said("I am Bob."))
    ann, twin, bob = office.speaker.status(broadcast)["items"]
    for item in (ann, twin):
        assert (item["result"], item["reply"], item["replyDone"]) == ("sent", None, True)
        assert item["message"] == module.TWO_WINDOWS
    assert bob["reply"] == "I am Bob."


def test_a_second_terminal_that_opens_or_closes_later_counts_too(office):
    broadcast = office.send([ANN])
    office.workers.append(worker(TWIN, "Ann"))
    office.write(ANN, office.user(HELLO), said("Whose is this?"))
    item = office.item(broadcast)
    assert (item["result"], item["reply"], item["message"]) == ("sent", None, module.TWO_WINDOWS)

    broadcast = office.send([TWIN])
    office.workers.pop()
    office.write(ANN, office.user(HELLO), said("Whose is this?"))
    item = office.item(broadcast)
    assert (item["reply"], item["message"]) == (None, module.TWO_WINDOWS)


def linked(entry, uuid, before, at=0):
    stamp = datetime.fromtimestamp(at / 1000, UTC).isoformat().replace("+00:00", "Z")
    return entry | {"uuid": uuid, "parentUuid": before, "timestamp": stamp}


def test_two_windows_that_write_the_same_file_are_told_apart(office):
    office.workers.append(worker(TWIN, "Ann"))
    office.service.replies[ANN] = ("unconfirmed", "Enter was pressed, but the text was not seen to be accepted.")
    broadcast = office.send([ANN])
    assert office.item(broadcast)["result"] == "unconfirmed", "no arrival is claimed before it was seen"
    office.write(
        ANN,
        linked(office.user("From the other window"), "b1", "old"),
        linked(office.user(HELLO), "a1", "old"),
        linked(said("The other window answers."), "b2", "b1"),
        linked(said("Let me look.", "tool_use"), "a2", "a1"),
    )
    item = office.item(broadcast)
    assert (item["result"], item["message"], item["reply"], item["replyDone"]) == ("sent", "", "Let me look.", False)
    office.write(ANN, linked(office.user("Next there"), "b3", "b2"), linked(said("Mine is done."), "a3", "a2"))
    item = office.item(broadcast)
    assert (item["reply"], item["replyDone"]) == ("Mine is done.", True)


@pytest.mark.parametrize("apart", [2000, 5])
def test_the_same_words_in_both_windows_are_told_apart_by_when_each_was_prompted(office, apart):
    office.workers.append(worker(TWIN, "Ann"))
    sessions = office.claude.parents[1] / "sessions"
    sessions.mkdir()
    at = {ANN: 1_700_000_000_000 + apart, TWIN: 1_700_000_000_000}
    office.service.on_send = lambda id, text: (sessions / f"{id.split(':')[2]}.json").write_text(
        json.dumps({"promptedAt": at[id]})
    )
    broadcast = office.send([ANN, TWIN])
    office.write(
        ANN,
        linked(office.user(HELLO), "b1", "old", at[TWIN] + 3),
        linked(office.user(HELLO), "a1", "old", at[ANN] + 3),
        linked(said("I am the first."), "a2", "a1"),
        linked(said("I am the twin."), "b2", "b1"),
    )
    found = {i["id"]: (i["result"], i["reply"], i["message"]) for i in office.speaker.status(broadcast)["items"]}
    unclear = ("sent", None, module.TWO_WINDOWS)
    clear = {ANN: ("sent", "I am the first.", ""), TWIN: ("sent", "I am the twin.", "")}
    assert found == (clear if apart > 1000 else {ANN: unclear, TWIN: unclear})


def test_words_that_never_reach_the_conversation_are_not_said_to_have_arrived(office, monkeypatch):
    office.workers.append(worker(TWIN, "Ann"))
    monkeypatch.setattr(module, "FIND_SECONDS", 0)
    office.service.replies[ANN] = ("unconfirmed", "Not seen.")
    broadcast = office.send([ANN])
    office.write(ANN, linked(office.user("Something else"), "b1", "old"), linked(said("Yes."), "b2", "b1"))
    item = office.item(broadcast)
    assert (item["result"], item["message"], item["reply"], item["replyDone"]) == (
        "unconfirmed",
        "Not seen.",
        None,
        True,
    )


# Replies from Claude Code ----------------------------------------------------


def test_a_reply_is_followed_to_its_end(office):
    office.write(ANN, office.user(HELLO), said("An old answer."))
    broadcast = office.send([ANN])
    assert office.item(broadcast)["reply"] is None
    office.write(
        ANN,
        office.user(HELLO),
        {"type": "system", "subtype": "informational"},
        said("Let me look.", "tool_use"),
        office.user([{"type": "tool_result", "content": "x"}], None),
        office.user("a skill", None, isMeta=True),
        said("From a helper.", isSidechain=True),
    )
    item = office.item(broadcast)
    assert (item["reply"], item["replyDone"]) == ("Let me look.", False)
    office.write(
        ANN,
        {"type": "attachment", "attachment": {"type": "queued_command", "commandMode": "task-notification"}},
        {"type": "assistant", "message": {"content": [{"type": "thinking"}], "stop_reason": "end_turn"}},
        said("All good."),
        office.user("Next question"),
        said("Next answer."),
    )
    item = office.item(broadcast)
    assert (item["result"], item["reply"], item["replyDone"]) == ("sent", "All good.", True)
    assert item["message"] == ""


@pytest.mark.parametrize("text", ["How is it going", "Re: How is it going?", "Hi"])
def test_an_answer_to_other_words_is_not_claimed(office, text):
    broadcast = office.send([ANN])
    office.write(ANN, office.user(text), said("Yes."))
    item = office.item(broadcast)
    assert (item["reply"], item["replyDone"]) == (None, False)


def test_a_peer_or_task_with_the_same_words_is_not_the_message(office):
    broadcast = office.send([ANN])
    office.write(ANN, office.user(HELLO, "task-notification"), said("Not for you."))
    assert office.item(broadcast)["reply"] is None


def test_line_breaks_may_differ(office):
    broadcast = office.send([ANN], "One\r\ntwo   three")
    office.write(ANN, office.user("One\ntwo three"), said("Yes."))
    assert office.item(broadcast)["reply"] == "Yes."


def queued(text):
    attachment = {"type": "queued_command", "commandMode": "prompt", "prompt": text}
    return {"type": "attachment", "uuid": f"q-{text}", "attachment": attachment}


def test_a_turn_shared_with_another_message_has_no_certain_reply(office):
    broadcast = office.send([ANN])
    office.write(ANN, office.user(HELLO), said("Looking.", "tool_use"), queued("And the tests?"))
    office.write(ANN, said("They pass."))
    item = office.item(broadcast)
    assert (item["reply"], item["replyDone"], item["message"]) == (None, True, module.SHARED)


def test_a_message_that_joined_a_running_turn_has_no_certain_reply(office):
    broadcast = office.send([ANN])
    office.write(ANN, queued(HELLO), said("Done with the shop."))
    item = office.item(broadcast)
    assert (item["reply"], item["message"]) == (None, module.SHARED)


@pytest.mark.parametrize(
    "ending, message",
    [
        ({"message": {"content": "[Request interrupted by user]"}}, module.STOPPED),
        ({"type": "system", "subtype": "turn_duration"}, module.NO_TEXT),
        (said("Limit reached", "stop_sequence", isApiErrorMessage=True), "reported an error: Limit"),
    ],
)
def test_turns_without_a_reply(office, ending, message):
    broadcast = office.send([ANN])
    office.write(ANN, office.user(HELLO), {"type": "user", "uuid": "z"} | ending)
    item = office.item(broadcast)
    assert item["reply"] is None and item["replyDone"]
    assert message in item["message"]


def test_equal_messages_each_get_their_own_reply(office, monkeypatch):
    monkeypatch.setattr(module, "REPEAT_SECONDS", 0)
    office.service.replies[COD] = ("queued", "Queued.")
    first, second = office.send([COD]), office.send([COD])
    for turn, answer in (("t1", "First."), ("t2", "Second.")):
        office.write(COD, codex_said("user", HELLO, turn), codex("task_complete", turn, last_agent_message=answer))
    assert office.item(second)["reply"] == "Second."
    assert office.item(first)["reply"] == "First."


def test_an_unconfirmed_message_never_takes_a_later_reply(office, monkeypatch):
    monkeypatch.setattr(module, "REPEAT_SECONDS", 0)
    office.service.replies[ANN] = ("unconfirmed", "Not seen.")
    first = office.send([ANN])
    office.service.replies[ANN] = ("sent", "")
    second = office.send([ANN])
    office.write(ANN, office.user(HELLO), said("Yes."))
    assert office.item(first)["reply"] is None
    assert office.item(second)["reply"] == "Yes."


def test_an_unconfirmed_message_that_turns_up_was_sent(office):
    office.service.replies[ANN] = ("unconfirmed", "Not seen.")
    broadcast = office.send([ANN])
    assert office.item(broadcast)["message"] == "Not seen."
    office.write(ANN, office.user(HELLO))
    item = office.item(broadcast)
    assert (item["result"], item["message"], item["replyDone"]) == ("sent", "", False)


def test_a_message_and_its_reply_can_turn_up_together(office):
    office.service.replies[ANN] = ("unconfirmed", "Not seen.")
    broadcast = office.send([ANN])
    office.write(ANN, office.user(HELLO), said("Yes."))
    item = office.item(broadcast)
    assert (item["result"], item["message"], item["reply"]) == ("sent", "", "Yes.")


def test_giving_up(office, monkeypatch):
    monkeypatch.setattr(module, "FIND_SECONDS", 0)
    office.service.replies = {BOB: ("unconfirmed", "Not seen."), COD: ("queued", "Queued.")}
    broadcast = office.send([ANN, BOB, COD])
    time.sleep(0.02)
    ann, bob, cody = office.speaker.status(broadcast)["items"]
    assert (ann["message"], ann["replyDone"]) == (module.NOT_FOUND, True)
    assert (bob["result"], bob["message"], bob["replyDone"]) == ("unconfirmed", "Not seen.", True)
    assert not cody["replyDone"]


def test_a_closed_session(office, monkeypatch):
    broadcast = office.send([ANN])
    office.write(ANN, office.user(HELLO))
    office.workers = []
    assert not office.item(broadcast)["replyDone"]
    monkeypatch.setattr(module, "GONE_SECONDS", 0)
    time.sleep(0.02)
    assert office.item(broadcast)["message"] == module.CLOSED


def test_a_half_written_line_waits(office):
    broadcast = office.send([ANN])
    line = json.dumps(office.user(HELLO)) + "\n" + json.dumps(said("Größe passt."), ensure_ascii=False)
    raw = line.encode()
    with open(office.files[ANN], "ab") as f:
        for part in (raw[:-15], raw[-15:], b"\n"):
            assert office.item(broadcast)["reply"] is None
            f.write(part)
            f.flush()
    assert office.item(broadcast)["reply"] == "Größe passt."


@pytest.mark.parametrize("line, error", [(b"{nope}", "JSONDecodeError"), (b"[1]", "AttributeError")])
def test_a_broken_transcript_is_named_and_hides_nobody(office, line, error):
    broadcast = office.send([ANN, BOB])
    office.files[ANN].write_bytes(line + b"\n")
    office.write(BOB, office.user(HELLO), said("Yes."))
    ann, bob = office.speaker.status(broadcast)["items"]
    assert error in ann["message"] and ann["replyDone"]
    assert bob["reply"] == "Yes."


def test_a_long_reply_is_cut_and_says_so(office):
    broadcast = office.send([ANN])
    office.write(ANN, office.user(HELLO), said("a" * 7000))
    assert office.item(broadcast)["reply"].endswith("[1,000 more characters in the terminal]")


# Replies from Codex ----------------------------------------------------------


def test_a_codex_reply_belongs_to_the_turn_of_the_message(office):
    office.service.replies[COD] = ("queued", "Queued. Codex reads it next.")
    broadcast = office.send([COD])
    office.write(COD, codex_said("assistant", "Old.", "t1"), codex("task_complete", "t1", last_agent_message="Old."))
    item = office.item(broadcast)
    assert (item["result"], item["reply"]) == ("queued", None)
    office.write(
        COD,
        codex("task_started", "t2"),
        codex_said("user", "<environment_context>", "t2"),
        codex_said("user", HELLO, "t2"),
        codex_said("assistant", "Looking.", "t2"),
    )
    item = office.item(broadcast)
    assert (item["result"], item["reply"], item["replyDone"]) == ("sent", "Looking.", False)
    office.write(COD, codex("task_complete", "t2", last_agent_message="It works."))
    item = office.item(broadcast)
    assert (item["reply"], item["replyDone"]) == ("It works.", True)


@pytest.mark.parametrize(
    "ending, message",
    [
        (codex("turn_aborted", "t2"), module.STOPPED),
        (codex("task_complete", "t2", last_agent_message=None), module.NO_TEXT),
        (codex_said("user", "And this", "t2"), module.SHARED),
    ],
)
def test_codex_turns_without_a_certain_reply(office, ending, message):
    broadcast = office.send([COD])
    office.write(COD, codex_said("user", HELLO, "t2"), ending)
    item = office.item(broadcast)
    assert (item["reply"], item["replyDone"], item["message"]) == (None, True, message)
