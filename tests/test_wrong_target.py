"""An answer must never reach a prompt the user did not see. Real consoles, with a stand-in."""

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil
import pytest

from bullpen.answer import console
from bullpen.answer.service import AnswerService

TARGET = Path(__file__).with_name("queue_target.py")
SID = "11111111-2222-3333-4444-555555555555"


class Session:
    def __init__(self, home, mode):
        self.home, self.log = home, home / "log"
        (home / ".claude/sessions").mkdir(parents=True)
        (home / ".claude/projects").mkdir()
        hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
        command = [sys._base_executable, str(TARGET), str(home), SID, str(self.log), mode]
        self.process = subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=hidden)
        self.pid = self.process.pid
        self.id = self.pid, psutil.Process(self.pid).create_time()
        self.worker = f"claude:{SID}:{self.pid}"

    def service(self, con=console):
        workers = [{"id": self.worker, "detail": {"pid": self.pid}}]
        return AnswerService(lambda: {"workers": workers}, self.home / "answers", self.home, con)

    def view(self, service):
        deadline = time.monotonic() + 15
        while True:
            shown = service.view(self.worker)
            if shown["prompt"] and shown["prompt"]["kind"] != "unknown":
                return shown["prompt"]
            assert self.process.poll() is None and time.monotonic() < deadline, shown
            time.sleep(0.1)

    def taken(self):
        entries = map(json.loads, self.log.read_text("utf-8").splitlines())
        return [(what, prompt) for what, prompt in entries if what != "asks"]


@pytest.fixture
def start(tmp_path, monkeypatch):
    sessions = []

    def launch(mode):
        home = tmp_path / str(len(sessions))
        home.mkdir()
        session = Session(home, mode)
        sessions.append(session)
        monkeypatch.setenv(console.ALLOWLIST, str(session.pid))
        return session

    yield launch
    for session in sessions:
        session.process.kill()
        session.process.wait()


class Interrupted:
    """The real console, but the user presses a key there just before Bullpen's own key."""

    read_screen = staticmethod(console.read_screen)
    send_text = staticmethod(console.send_text)

    def __init__(self, key):
        self.key = key

    def send_key(self, pid, created, name, guard):
        if self.key:
            key, self.key = self.key, None
            console.send_key(pid, created, key)
        console.send_key(pid, created, name, guard)


def test_the_user_answers_first(start):
    session = start("commands")
    service = session.service(Interrupted("2"))
    fingerprint = session.view(service)["fingerprint"]
    result = service.reply(session.worker, fingerprint, option="1")
    assert result["result"] == "changed"
    assert "echo second" in result["prompt"]["body"]
    assert session.taken() == [("2", "echo first")]


def test_an_identical_prompt_comes_next(start):
    session = start("commands")
    service = session.service()
    service.reply(session.worker, session.view(service)["fingerprint"], option="1")
    service.con = Interrupted("2")
    result = service.reply(session.worker, session.view(service)["fingerprint"], option="1")
    assert result["result"] == "changed"
    assert session.taken() == [("1", "echo first"), ("2", "echo second")]


@pytest.mark.parametrize("delay", [0, 0.05, 0.15])
def test_two_bullpens_answer_the_same_prompt(start, delay):
    session = start("commands")
    services = [session.service(), session.service()]
    fingerprints = [session.view(service)["fingerprint"] for service in services]
    results = [None, None]

    def answer(i):
        time.sleep(i * delay)
        results[i] = services[i].reply(session.worker, fingerprints[i], option="1")["result"]

    threads = [threading.Thread(target=answer, args=(i,)) for i in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["changed", "sent"]
    assert session.taken() == [("1", "echo first")]


def test_words_for_one_question_never_reach_the_next(start):
    session = start("questions")
    service = session.service(Interrupted("1"))
    prompt = session.view(service)
    assert "Which color?" in prompt["body"]
    result = service.reply(session.worker, prompt["fingerprint"], text="Red, the warm one")
    assert result["result"] == "changed"
    assert session.taken() == [("1", "Which color?")]


def test_the_question_changes_while_the_field_opens(start):
    """Bullpen's digit opened the field, and then the user finished that question."""

    class Finished(Interrupted):
        def send_text(self, pid, created, text, guard):
            console.send_text(pid, created, "mine")
            console.send_key(pid, created, "enter")
            time.sleep(0.3)
            console.send_key(pid, created, "4")
            console.send_text(pid, created, text, guard)

    session = start("questions")
    service = session.service(Finished(None))
    prompt = session.view(service)
    result = service.reply(session.worker, prompt["fingerprint"], text="Red")
    assert result["result"] == "unconfirmed"
    assert session.taken() == [("mine", "Which color?")]


def test_words_reach_their_own_question(start):
    session = start("questions")
    service = session.service()
    prompt = session.view(service)
    result = service.reply(session.worker, prompt["fingerprint"], text="Red, the warm one")
    assert result["result"] == "sent", result
    assert session.taken() == [("Red, the warm one", "Which color?")]


def test_a_program_that_does_not_read_gets_one_key(start):
    session = start("commands")
    service = session.service()
    fingerprint = session.view(service)["fingerprint"]
    program = psutil.Process(session.pid)
    program.suspend()
    try:
        first = service.reply(session.worker, fingerprint, option="1")
        assert (first["result"], first["prompt"]) == ("unconfirmed", None)
        for option in ("1", "2"):
            again = service.reply(session.worker, fingerprint, option=option)
            assert (again["result"], again["prompt"]) == ("unavailable", None)
        assert service.view(session.worker)["prompt"] is None
    finally:
        program.resume()
    assert "echo second" in session.view(service)["body"]
    assert session.taken() == [("1", "echo first")]
