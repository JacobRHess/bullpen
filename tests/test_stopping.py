"""Stopping what an agent does now, without closing anybody."""

import json
import os
import threading
from types import SimpleNamespace

import pytest
from real_claude import EXE, Api, Terminals, until
from talk_site import CHUDLING, DOCS, SHOP, STUCK
from test_talk import ask, refusal, site  # noqa: F401

from bullpen.answer import codex_prompts, console, service
from bullpen.answer.service import AnswerService, NotConfirmed, Unavailable
from bullpen.crew.pictures import NoPicture, Pictures
from bullpen.crew.reach import HALTED, CannotReach, Note, Ollama
from bullpen.far.desks import ClaudeDesk
from bullpen.manager.broadcast import STOPPED, Broadcast


class Slow(list):
    """The stand-in for the API holds its answer back until gate is set."""

    def __init__(self):
        super().__init__()
        self.gate = threading.Event()

    def append(self, body):
        super().append(body)
        self.gate.wait(60)


@pytest.mark.skipif(not EXE, reason="Claude Code is not installed")
def test_a_real_claude_stops_its_turn_and_stays_open(tmp_path, monkeypatch):
    monkeypatch.setenv(console.ALLOWLIST, str(os.getpid()))
    api = Api()
    api.bodies = Slow()
    terminals = Terminals(tmp_path, api)
    try:
        agents = [terminals.open()]
        answers = AnswerService(lambda: {"workers": agents}, tmp_path / "answers.log", tmp_path)
        speaker = Broadcast(answers, lambda: {"workers": agents}, tmp_path)
        id = agents[0]["id"]
        until(lambda: not speaker.look(id))
        with pytest.raises(Unavailable, match="not at work"):
            answers.interrupt(id)
        sent = speaker.send([id], "Count the chairs")
        until(lambda: speaker.status(sent)["items"][0]["result"] == "sent")
        assert answers.interrupt(id) == f"It stopped. {service.PUT_BACK}"
        api.bodies.gate.set()
        speaker.halted(id)
        item = speaker.status(sent)["items"][0]
        assert (item["message"], item["reply"]) == (STOPPED, None)
        assert terminals.started[0].is_running()
    finally:
        api.bodies.gate.set()
        terminals.close()
        api.close()


def terminal(kinds, rows=("❯", "─", "esc to interrupt")):
    seen, pressed = list(kinds), []

    class One(service.Terminal):
        def look(self):
            kind = seen.pop(0) if len(seen) > 1 else seen[0]
            return {"kind": kind, "title": "", "stop_rows": list(rows), "guard": {"rows": [], "ignore": "", "file": 1}}

        def _press(self, key, guard):
            pressed.append((key, guard))

    return One(), pressed


@pytest.mark.parametrize("kind", ["composer", "permission", "question", "unknown"])
def test_esc_is_never_pressed_unless_its_turn_goes_on(kind):
    one, pressed = terminal([kind])
    with pytest.raises(Unavailable):
        one.interrupt()
    assert pressed == []


def test_esc_is_pressed_once_and_only_while_the_screen_still_says_so(monkeypatch):
    one, pressed = terminal(["busy", "busy", "composer"])
    assert one.interrupt() == "It stopped."
    assert pressed == [("escape", {"rows": ["❯", "─", "esc to interrupt"], "ignore": "", "file": 1})]
    monkeypatch.setattr(service, "CONFIRM_SECONDS", 0)
    one, pressed = terminal(["busy"])
    with pytest.raises(NotConfirmed, match="still seems to work"):
        one.interrupt()
    assert len(pressed) == 1


def test_the_rows_that_codex_must_still_show_do_not_count_the_seconds():
    from test_codex_prompts import screen

    seen = codex_prompts.parse(screen("busy"))
    assert seen["stop_rows"][0] == codex_prompts.PLACEHOLDER
    assert not any(codex_prompts.WORKING.fullmatch(r) for r in seen["stop_rows"])


def test_the_chat_offers_it_only_for_one_at_work(site):  # noqa: F811
    offers = {id: ask(site, "talk/look", worker=id)["stop"] for id in (SHOP, DOCS, STUCK, CHUDLING)}
    assert offers[DOCS].startswith("Presses Esc") and not any(offers[id] for id in (SHOP, STUCK, CHUDLING))
    pressed = []
    site.service.interrupt = lambda id, window=None: pressed.append(id) or "It stopped."
    assert ask(site, "talk/stop", worker=DOCS)["say"] == "It stopped." and pressed == [DOCS]
    code, said = refusal(site, "talk/stop", {"worker": CHUDLING}, site.token)
    assert code == 409 and "Stop its lead" in said["message"]
    assert refusal(site, "talk/stop", {"worker": DOCS}, None)[0] == 403


def test_a_model_stops_writing_and_what_it_wrote_stays(monkeypatch):
    model, first, more = Ollama(), threading.Event(), threading.Event()

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            first.closed = True

        def __iter__(self):
            yield json.dumps({"message": {"content": "One, "}, "done": False}).encode()
            first.set()
            more.wait(10)
            yield json.dumps({"message": {"content": "two"}, "done": True}).encode()

    monkeypatch.setattr(model, "look", lambda name: ({"name": name, "context_length": 9}, None))
    monkeypatch.setattr(model, "_open", lambda request, timeout: Answer())
    assert not model.halt("tiny")
    note = Note("ollama:tiny", "tiny", "tiny", "Count")
    thread = threading.Thread(target=model.chat, args=(note, "tiny", False))
    thread.start()
    assert first.wait(10) and model.halt("tiny")
    more.set()
    thread.join(10)
    assert (note.result, note.message, note.reply, first.closed) == ("sent", HALTED, "One,", True)
    assert not model.busy("tiny") and not model._halted


def test_an_answer_on_another_computer_ends_with_the_connection(tmp_path, monkeypatch):
    begun, over = threading.Event(), threading.Event()

    def lines(most):
        if not begun.is_set():
            begun.set()
            return json.dumps({"type": "system", "subtype": "init"}).encode() + b"\n"
        over.wait(10)
        return b""

    pipe = SimpleNamespace(write=lambda b: None, close=lambda: None, flush=lambda: None)
    process = SimpleNamespace(stdin=pipe, stdout=SimpleNamespace(readline=lines), stderr=None)
    monkeypatch.setattr("bullpen.far.desks.stop", lambda p: over.set())
    desk = ClaudeDesk("EVO", lambda command: process, tmp_path / "kept.json")
    with pytest.raises(CannotReach, match="nothing to stop"):
        desk.halt()
    note = Note("far:evo:claude-desk", "Claude on EVO", "Claude on EVO", "Count")
    thread = threading.Thread(target=desk.tell, args=(note,))
    thread.start()
    until(lambda: note.result == "sent")
    assert "ends here" in desk.halt()
    thread.join(10)
    assert (note.result, note.message, note.done, desk.halted) == ("sent", HALTED, True, False)


def test_only_the_picture_that_is_being_made_is_stopped(tmp_path, monkeypatch):
    asked = []
    pictures = Pictures(tmp_path)
    monkeypatch.setattr(pictures, "_get", lambda port, path: {"queue_running": []})
    with pytest.raises(NoPicture, match="no picture"):
        pictures.halt(1)
    monkeypatch.setattr(pictures, "_get", lambda port, path: {"queue_running": [[1, "job-1"]]})
    opener = SimpleNamespace(open=lambda r, timeout: asked.append(r) or SimpleNamespace(close=lambda: None))
    monkeypatch.setattr("urllib.request.build_opener", lambda *a: opener)
    pictures.halt(1)
    assert [(r.full_url, json.loads(r.data)) for r in asked] == [
        ("http://127.0.0.1:1/interrupt", {"prompt_id": "job-1"})
    ]
