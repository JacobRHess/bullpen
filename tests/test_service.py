import json
import os
import sqlite3
import threading
import time
from pathlib import Path

import psutil
import pytest

from bullpen.answer import codex_link, service
from bullpen.answer.console import ConsoleError
from bullpen.answer.service import AnswerService
from bullpen.manager.broadcast import Broadcast

SCREENS = Path(__file__).with_name("fixtures")
SID = "11111111-2222-3333-4444-555555555555"
PID = os.getpid()
CREATED = psutil.Process(PID).create_time()
CLAUDE = f"claude:{SID}:{PID}"
THREAD = "0199aaaa-0000-7000-8000-000000000000"
CODEX = f"codex:{THREAD}"
SECRET = "swordfish"


def screen(name):
    return (SCREENS / f"{name}.txt").read_text("utf-8").splitlines()


def composer(text):
    rows = screen("claude/draft")
    at = max(i for i, row in enumerate(rows) if row.startswith("❯"))
    rows[at] = f"❯ {text}".rstrip()
    if not text:
        rows[at + 2] += " · ? for shortcuts"
    return rows


class FakeConsole:
    """Shows `lines` and calls `on_input` for whatever is sent."""

    def __init__(self, lines):
        self.lines, self.sent, self.on_input = lines, [], lambda what: None
        self.fail_read, self.before_send = None, lambda: None

    def read_screen(self, pid, created, idle=False):
        assert (pid, created) == (PID, CREATED)
        assert idle
        if self.fail_read:
            raise ConsoleError(self.fail_read, SECRET)
        return self.lines

    def send_key(self, pid, created, name, guard):
        self.send_text(pid, created, f"<{name}>", guard)

    def send_text(self, pid, created, text, guard):
        assert (pid, created) == (PID, CREATED)
        self.before_send()
        rows = [row.rstrip() for row in self.lines]
        while not rows[-1]:
            rows.pop()
        if guard["rows"] != rows[-len(guard["rows"]) :]:
            raise ConsoleError("changed", SECRET)
        if guard["file"]:
            found = json.loads(Path(guard["file"]["path"]).read_text())
            if any(found[name] != value for name, value in guard["file"]["fields"].items()):
                raise ConsoleError("changed", SECRET)
        self.sent.append(text)
        self.on_input(text)


class World:
    def __init__(self, home):
        self.home, self.con = home, FakeConsole(screen("claude/perm-bash"))
        self.workers = [{"id": CLAUDE, "detail": {"pid": PID}}]
        self.log = home / "answers.log"
        (home / ".claude/sessions").mkdir(parents=True)
        (home / ".claude/projects/x").mkdir(parents=True)
        self.waiting()
        self.service = AnswerService(lambda: {"workers": self.workers}, self.log, home, self.con)

    def session(self, status, waiting_for=None, at=1, **extra):
        ticks = int((CREATED + service.FILETIME_EPOCH) * 1e7)
        data = {"sessionId": SID, "pid": PID, "procStart": str(ticks), "startedAt": 0}
        data |= {"status": status, "waitingFor": waiting_for, "statusUpdatedAt": at} | extra
        (self.home / f".claude/sessions/{PID}.json").write_text(json.dumps(data))

    def waiting(self, call="call-1", at=1):
        self.session("waiting", "permission prompt", at)
        use = {
            "type": "tool_use",
            "id": call,
            "name": "Bash",
            "input": {"command": "echo hi > one.txt"},
        }
        entry = {"type": "assistant", "message": {"content": [use]}}
        (self.home / f".claude/projects/x/{SID}.jsonl").write_text(json.dumps(entry) + "\n")

    def idle(self, text="", at=2):
        self.session("idle", at=at)
        self.con.lines = composer(text)

    def ask(self, worker=CLAUDE):
        shown = self.service.view(worker)
        assert shown["result"] == "ok", shown
        return shown["prompt"]

    def logged(self):
        return [json.loads(line) for line in self.log.read_text("utf-8").splitlines()]


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(service, "CONFIRM_SECONDS", 0.05)
    monkeypatch.setattr(service, "TYPED_SECONDS", 0.05)
    monkeypatch.setattr(service, "POLL_SECONDS", 0.005)


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_view_shows_the_prompt(world):
    prompt = world.ask()
    assert prompt["kind"] == "permission"
    assert "echo hi > one.txt" in prompt["body"]
    assert [o["id"] for o in prompt["options"]] == ["1", "2", "3", "4"]
    assert not prompt["takes_text"]
    assert world.con.sent == []
    assert not world.log.exists()


def test_option_is_sent_once_and_confirmed(world):
    world.con.on_input = lambda _: world.idle()
    result = world.service.reply(CLAUDE, world.ask()["fingerprint"], option="1")
    assert result["result"] == "sent"
    assert result["prompt"]["kind"] == "composer"
    assert world.con.sent == ["<1>"]


def test_a_prompt_that_stays_is_not_success_and_not_retried(world):
    result = world.service.reply(CLAUDE, world.ask()["fingerprint"], option="1")
    assert result["result"] == "unconfirmed"
    assert world.con.sent == ["<1>"]


def test_an_unknown_screen_after_sending_is_not_success(world):
    world.con.on_input = lambda _: setattr(world.con, "lines", ["something else"])
    result = world.service.reply(CLAUDE, world.ask()["fingerprint"], option="1")
    assert result["result"] == "unconfirmed"


def test_changed_screen_sends_nothing(world):
    fingerprint = world.ask()["fingerprint"]
    world.idle()
    result = world.service.reply(CLAUDE, fingerprint, option="1")
    assert result["result"] == "changed"
    assert result["prompt"]["kind"] == "composer"
    assert world.con.sent == []


def test_an_identical_next_prompt_needs_its_own_answer(world):
    fingerprint = world.ask()["fingerprint"]
    world.waiting(call="call-2", at=2)
    assert world.service.reply(CLAUDE, fingerprint, option="1")["result"] == "changed"


def test_an_identical_next_prompt_counts_as_gone(world):
    world.con.on_input = lambda _: world.waiting(call="call-2", at=2)
    assert world.service.reply(CLAUDE, world.ask()["fingerprint"], option="1")["result"] == "sent"


def test_the_same_call_with_a_new_time_is_not_gone(world):
    world.con.on_input = lambda _: world.waiting(at=2)
    result = world.service.reply(CLAUDE, world.ask()["fingerprint"], option="1")
    assert result["result"] == "unconfirmed"


def rewrapped(name, row, *rows):
    found = [new for old in screen(name) for new in (rows if old == row else [old])]
    assert len(found) == len(screen(name)) + len(rows) - 1
    return found


@pytest.mark.parametrize("at", [1, 2])
def test_a_command_in_a_new_width_is_not_gone(world, at):
    def resize(_):
        world.con.lines = rewrapped("claude/perm-bash", " echo hi > one.txt", " echo hi", " > one.txt")
        world.waiting(at=at)

    world.con.on_input = resize
    result = world.service.reply(CLAUDE, world.ask()["fingerprint"], option="1")
    assert (result["result"], result["prompt"]) == ("unconfirmed", None)


def test_a_prompt_that_changes_right_before_the_key_gets_none(world):
    world.con.before_send = lambda: world.waiting(call="call-2", at=2)
    result = world.service.reply(CLAUDE, world.ask()["fingerprint"], option="1")
    assert result["result"] == "changed"
    assert world.con.sent == []


def test_a_message_that_vanishes_without_a_turn_is_not_success(world):
    world.idle()
    world.con.on_input = lambda what: world.idle("" if what == "<enter>" else what)
    result = world.service.reply(CLAUDE, world.ask()["fingerprint"], text="hello")
    assert result["result"] == "unconfirmed"


def test_a_repeated_request_sends_nothing(world):
    fingerprint = world.ask()["fingerprint"]
    assert world.service.reply(CLAUDE, fingerprint, option="1")["result"] == "unconfirmed"
    again = world.service.reply(CLAUDE, fingerprint, option="1")
    assert (again["result"], again["prompt"]) == ("unavailable", None)
    assert "already sent" in world.service.view(CLAUDE)["message"]
    assert world.con.sent == ["<1>"]
    world.waiting(call="call-2", at=2)
    assert world.service.reply(CLAUDE, fingerprint, option="1")["result"] == "changed"
    assert world.service.reply(CLAUDE, world.ask()["fingerprint"], option="1")
    assert world.con.sent == ["<1>", "<1>"]


def test_a_fingerprint_dies_with_the_server(world):
    fingerprint = world.ask()["fingerprint"]
    again = AnswerService(lambda: {"workers": world.workers}, world.log, world.home, world.con)
    assert again.reply(CLAUDE, fingerprint, option="1")["result"] == "changed"


@pytest.mark.parametrize("option", ["9", "", "0", "<enter>", "next"])
def test_unknown_options_are_refused(world, option):
    result = world.service.reply(CLAUDE, world.ask()["fingerprint"], option=option)
    assert result["result"] == "refused"
    assert world.con.sent == []


def test_a_screen_without_evidence_cannot_be_answered(world):
    world.session("idle")
    prompt = world.ask()
    assert prompt["kind"] == "unknown"
    assert prompt["options"] == []
    result = world.service.reply(CLAUDE, prompt["fingerprint"], option="1")
    assert result["result"] == "refused"
    assert world.con.sent == []


def test_unrecognised_screen_cannot_be_answered(world):
    world.con.lines = ["Do you want to proceed?", "1. Yes", "2. No"]
    prompt = world.ask()
    assert prompt["kind"] == "unknown"
    assert world.service.reply(CLAUDE, prompt["fingerprint"], text="1")["result"] == "refused"
    assert world.con.sent == []


@pytest.mark.parametrize("worker", ["claude:nope:1", f"claude:{SID}:{PID + 1}", str(PID), "", "ollama:x"])
def test_only_workers_of_the_collector_are_answered(world, worker):
    world.workers.append({"id": "ollama:x", "detail": {"pid": PID}})
    assert world.service.view(worker)["result"] == "unavailable"
    assert world.service.reply(worker, "x", option="1")["result"] == "unavailable"
    assert world.con.sent == []


@pytest.mark.parametrize("change", [{"sessionId": "other"}, {"procStart": "1"}])
def test_a_process_that_is_not_the_session_is_refused(world, change):
    world.session("waiting", "permission prompt", **change)
    assert world.service.view(CLAUDE)["result"] == "unavailable"


def test_read_errors_are_reported_without_their_detail(world):
    world.con.fail_read = "scrolled"
    result = world.service.view(CLAUDE)
    assert result["result"] == "unavailable"
    assert "scrolled up" in result["message"]
    assert SECRET not in json.dumps(result)


@pytest.mark.parametrize("may_have_sent, expected", [(True, "unconfirmed"), (False, "unavailable")])
def test_send_errors(world, may_have_sent, expected):
    def fail(_):
        raise ConsoleError("timeout", SECRET, may_have_sent)

    world.con.on_input = fail
    result = world.service.reply(CLAUDE, world.ask()["fingerprint"], option="1")
    assert result["result"] == expected
    assert world.con.sent == ["<1>"]
    assert SECRET not in json.dumps(result)


def test_message_is_typed_checked_and_submitted(world):
    world.idle()

    def typed(what):
        world.idle("" if what == "<enter>" else what, at=3 if what == "<enter>" else 2)

    world.con.on_input = typed
    prompt = world.ask()
    assert prompt["takes_text"]
    result = world.service.reply(CLAUDE, prompt["fingerprint"], text=f" naïve {SECRET}\n")
    assert result["result"] == "sent"
    assert world.con.sent == [f"naïve {SECRET}", "<enter>"]


def behind(text="", row="✻ Waiting for 1 background agent to finish"):
    rows = composer(text)
    at = max(i for i, r in enumerate(rows) if r.startswith("❯"))
    return [*rows[: at - 1], row, "", *rows[at - 1 :]]


def test_message_to_one_that_only_waits_for_its_helpers(world):
    world.session("busy")
    world.con.lines = behind()
    prompt = world.ask()
    assert prompt["kind"] == "composer" and prompt["takes_text"]
    world.con.on_input = lambda what: setattr(world.con, "lines", behind("" if what == "<enter>" else what))
    result = world.service.reply(CLAUDE, prompt["fingerprint"], text="hello")
    assert result["result"] == "sent"
    assert world.con.sent == ["hello", "<enter>"]


def test_message_that_stays_in_the_box_beside_helpers_is_not_success(world):
    world.session("busy")
    world.con.lines = behind()
    world.con.on_input = lambda what: setattr(world.con, "lines", behind("hello"))
    result = world.service.reply(CLAUDE, world.ask()["fingerprint"], text="hello")
    assert result["result"] == "unconfirmed"


@pytest.mark.parametrize(
    "name, asks",
    [("perm-bash", "permission prompt"), ("perm-background", "permission prompt"), ("q-single", "input needed")],
)
@pytest.mark.parametrize("status", ["waiting", "busy"])
def test_a_prompt_beside_running_helpers_never_takes_a_message(world, name, asks, status):
    (world.home / f".claude/projects/x/{SID}.jsonl").unlink()
    world.session(status, asks if status == "waiting" else None)
    world.workers[0] |= {"name": "Ann", "kind": "claude", "state": "waiting"}
    world.con.lines = ["✻ Waiting for 1 background agent to finish", "", *screen(f"claude/{name}")]
    loudspeaker = Broadcast(world.service, lambda: {"workers": world.workers}, world.home)
    assert loudspeaker.look(CLAUDE)
    sent, until = loudspeaker.send([CLAUDE], "yes"), time.monotonic() + 5
    while (item := loudspeaker.status(sent)["items"][0])["result"] == "sending" and time.monotonic() < until:
        time.sleep(0.01)
    assert item["result"] == "skipped"
    assert world.con.sent == []


@pytest.mark.parametrize("row", ["", "  Waiting for 1 background agent to finish", "✻ Waiting for you"])
def test_one_between_two_steps_counts_as_working(world, row):
    world.session("busy")
    world.con.lines = behind(row=row)
    prompt = world.ask()
    assert prompt["kind"] == "busy" and not prompt["takes_text"]
    world.session("waiting", "permission prompt")
    assert world.service.view(CLAUDE)["prompt"]["kind"] == "unknown"


def test_message_that_does_not_show_up_right_is_not_submitted(world):
    world.idle()
    world.con.on_input = lambda what: world.idle(what[:-1])
    result = world.service.reply(CLAUDE, world.ask()["fingerprint"], text="hello")
    assert result["result"] == "unconfirmed"
    assert world.con.sent == ["hello"]


def test_message_that_stays_in_the_box_is_not_success(world):
    world.idle()
    world.con.on_input = lambda what: world.idle("hello")
    result = world.service.reply(CLAUDE, world.ask()["fingerprint"], text="hello")
    assert result["result"] == "unconfirmed"
    assert world.con.sent == ["hello", "<enter>"]


@pytest.mark.parametrize(
    "text",
    ["", " \n ", "/exit", " !dir", "#x", "a\x1b[A", "a\rb", "see @src", "\ud800", "x" * 4001, "🙂"],
)
def test_bad_messages_are_refused(world, text):
    world.idle()
    result = world.service.reply(CLAUDE, world.ask()["fingerprint"], text=text)
    assert result["result"] == "refused"
    assert world.con.sent == []


def test_no_message_while_claude_works(world):
    world.con.lines = screen("claude/busy")
    world.session("busy")
    prompt = world.ask()
    assert prompt["kind"] == "busy"
    assert not prompt["takes_text"]
    assert world.service.reply(CLAUDE, prompt["fingerprint"], text="1")["result"] == "refused"
    assert world.con.sent == []


def test_one_reply_at_a_time(world):
    fingerprint = world.ask()["fingerprint"]
    inside, release, results = threading.Event(), threading.Event(), []

    def hold(_):
        inside.set()
        assert release.wait(5)
        world.idle()

    world.con.on_input = hold
    first = threading.Thread(target=lambda: results.append(world.service.reply(CLAUDE, fingerprint, option="1")))
    first.start()
    assert inside.wait(5)
    assert world.service.reply(CLAUDE, fingerprint, option="1")["result"] == "busy"
    release.set()
    first.join(5)
    assert results[0]["result"] == "sent"
    assert world.con.sent == ["<1>"]


def test_log_has_time_session_and_label_but_no_message_text(world):
    world.service.reply(CLAUDE, world.ask()["fingerprint"], option="1")
    world.idle()
    world.con.on_input = lambda what: world.idle(at=3) if what == "<enter>" else world.idle(what)
    world.service.reply(CLAUDE, world.ask()["fingerprint"], text=SECRET)
    entries = world.logged()
    assert [(e["option"], e["outcome"]) for e in entries] == [
        ("Yes", "sending"),
        ("Yes", "unconfirmed"),
        ("(message)", "sending"),
        ("(message)", "sent"),
    ]
    assert all(e["session"] == CLAUDE and e["time"] for e in entries)
    assert SECRET not in world.log.read_text("utf-8")


def test_nothing_is_sent_when_the_log_cannot_be_written(world):
    world.log.mkdir()
    with pytest.raises(OSError):
        world.service.reply(CLAUDE, world.ask()["fingerprint"], option="1")
    assert world.con.sent == []


@pytest.fixture
def codex(world, monkeypatch):
    world.workers.append({"id": CODEX, "detail": {}})
    world.con.lines = screen("codex/command")
    world.queue = []
    world.held = world.read = False
    terminal = codex_link.Terminal(PID, CREATED)
    monkeypatch.setattr(codex_link, "find_terminal", lambda *a: terminal)
    monkeypatch.setattr(codex_link, "can_queue", lambda *a: True)
    monkeypatch.setattr(codex_link, "is_queued", lambda *a: world.held)
    monkeypatch.setattr(codex_link, "progress", lambda *a: 7)
    monkeypatch.setattr(codex_link, "was_read", lambda *a: world.read and a[:3] == (THREAD, SECRET, 7))
    monkeypatch.setattr(codex_link, "queue_message", lambda *a: world.queue.append(a) or "message-id")
    return world


def test_codex_option(codex):
    codex.con.on_input = lambda _: setattr(codex.con, "lines", screen("codex/busy"))
    prompt = codex.ask(CODEX)
    assert prompt["kind"] == "permission"
    result = codex.service.reply(CODEX, prompt["fingerprint"], option="1")
    assert result["result"] == "sent"
    assert codex.con.sent == ["<1>"]


def test_a_codex_command_in_a_new_width_is_not_gone(codex):
    codex.con.lines = screen("codex/command_short")
    row = "  $ Set-Content -LiteralPath .\\a.txt -Value 'hi'"
    parts = "  $ Set-Content -LiteralPath .\\a.txt", "  -Value 'hi'"
    codex.con.on_input = lambda _: setattr(codex.con, "lines", rewrapped("codex/command_short", row, *parts))
    result = codex.service.reply(CODEX, codex.ask(CODEX)["fingerprint"], option="1")
    assert result["result"] == "unconfirmed"


@pytest.mark.parametrize(
    "held, read, expected",
    [(True, False, "queued"), (False, True, "sent"), (False, False, "unconfirmed")],
)
def test_codex_message_goes_through_its_queue(codex, held, read, expected):
    codex.held, codex.read = held, read
    codex.con.lines = screen("codex/idle")
    result = codex.service.reply(CODEX, codex.ask(CODEX)["fingerprint"], text=SECRET)
    assert result["result"] == expected
    assert codex.con.sent == []
    assert [call[1:] for call in codex.queue] == [(THREAD, SECRET)]
    assert SECRET not in codex.log.read_text("utf-8")


@pytest.mark.parametrize("may, expected", [(True, "unconfirmed"), (False, "unavailable")])
def test_codex_queue_errors(codex, monkeypatch, may, expected):
    def fail(*_):
        raise codex_link.QueueError(SECRET, may)

    monkeypatch.setattr(codex_link, "queue_message", fail)
    codex.con.lines = screen("codex/idle")
    result = codex.service.reply(CODEX, codex.ask(CODEX)["fingerprint"], text="hi")
    assert result["result"] == expected
    assert SECRET not in json.dumps(result)


def test_codex_without_a_certain_terminal_is_unavailable(codex, monkeypatch):
    monkeypatch.setattr(codex_link, "find_terminal", lambda *a: None)
    assert codex.service.view(CODEX)["result"] == "unavailable"


def test_codex_terminal_without_a_conversation(codex):
    worker = f"codex-pid:{PID}"
    codex.workers.append({"id": worker, "detail": {"pid": PID, "started": int(CREATED * 1000)}})
    codex.con.lines = screen("codex/idle")
    assert not codex.ask(worker)["takes_text"]
    codex.workers[-1]["detail"]["started"] -= 5000
    assert codex.service.view(worker)["result"] == "unavailable"


def test_a_log_that_cannot_be_written_does_not_let_a_prompt_be_answered_twice(world, monkeypatch):
    fingerprint = world.ask()["fingerprint"]
    write, seen = world.service._log, []

    def full(worker, label, outcome):
        seen.append(outcome)
        if outcome != "sending":
            raise OSError("no space left")
        write(worker, label, outcome)

    monkeypatch.setattr(world.service, "_log", full)
    with pytest.raises(OSError):
        world.service.reply(CLAUDE, fingerprint, option="1")
    assert seen == ["sending", "unconfirmed"] and len(world.con.sent) == 1
    assert "already sent" in world.service.view(CLAUDE)["message"]


def test_a_secret_in_a_label_is_not_logged(world):
    label = "Yes, and don't ask again for: curl -H 'Authorization: Bearer tulip4boat-tulip4boat' *" + " x" * 200
    world.service._log(CLAUDE, label, "sent")
    [entry] = world.logged()
    assert "tulip4boat" not in world.log.read_text("utf-8") and entry["option"].startswith("Yes, and don't ask")
    assert len(entry["option"]) <= 120


@pytest.mark.parametrize("broken", ["was_read", "is_queued"])
@pytest.mark.parametrize("error", [PermissionError(SECRET), sqlite3.OperationalError(SECRET), ValueError(SECRET)])
def test_a_codex_message_that_cannot_be_checked_is_unconfirmed(codex, monkeypatch, broken, error):
    def fail(*_):
        raise error

    monkeypatch.setattr(codex_link, broken, fail)
    codex.con.lines = screen("codex/idle")
    result = codex.service.reply(CODEX, codex.ask(CODEX)["fingerprint"], text="hi")
    assert result["result"] == "unconfirmed" and "Codex took the message" in result["message"]
    assert [e["outcome"] for e in codex.logged()] == ["sending", "unconfirmed"] and len(codex.queue) == 1
    assert SECRET not in json.dumps(result)
