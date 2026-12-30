import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from bullpen.crew import apps as module
from bullpen.crew.apps import Apps, NotHanded
from bullpen.crew.reach import ALONE, GONE, Reach

CLAUDE = {"id": "claude-desktop:5", "kind": "claude-desktop", "name": "Claude desktop app"}
PILOT = {"id": "app:copilotapp.exe", "kind": "copilot", "name": "Copilot"}
CLI = {"id": "cli:9", "kind": "copilot", "name": "Copilot CLI"}
EXES = {5: "C:/x/claude.exe", 6: "C:/y/copilotapp.exe"}


class Office:
    def __init__(self):
        self.workers = [w | {"state": "open", "detail": {"pid": p}} for w, p in ((CLAUDE, 5), (PILOT, 6), (CLI, 9))]
        self.asked, self.told = [], {"copied": True, "front": True}
        self.apps = Apps(self.run)
        self.reach = Reach(self, lambda: {"workers": self.workers}, apps=self.apps)

    def audience(self):
        return []

    def run(self, command, input, **options):
        assert "shell" not in options and "secret words" not in " ".join(command)
        self.asked.append(json.loads(input))
        return subprocess.CompletedProcess(command, 0, json.dumps(self.told).encode(), b"")

    def send(self, id, text="secret words"):
        receipt, until = self.reach.send(id, text)["receipt"], time.monotonic() + 5
        while not (note := self.reach.reply(receipt))["replyDone"]:
            assert time.monotonic() < until
            time.sleep(0.01)
        return note


@pytest.fixture
def office(monkeypatch):
    monkeypatch.delenv("BULLPEN_ONLY_PIDS", raising=False)

    class Process:
        def __init__(self, pid):
            self.pid = pid

        def exe(self):
            return EXES[self.pid]

    monkeypatch.setattr(module.psutil, "Process", Process)
    return Office()


@pytest.mark.parametrize(("id", "pid"), [(CLAUDE["id"], 5), (PILOT["id"], 6)])
def test_the_user_is_asked_to_paste_and_it_is_never_called_sent(office, id, pid):
    assert office.reach.reach(id)["can"] and "Ctrl+V" in office.reach.reach(id)["how"]
    note = office.send(id)
    assert note["result"] == "ready" and "press Ctrl+V, then Enter" in note["message"] and note["reply"] is None
    assert office.asked == [{"text": "secret words", "exe": EXES[pid], "pid": pid}]


def test_an_app_that_did_not_come_forward_is_said(office):
    office.told["front"] = False
    assert "is not in front" in office.send(CLAUDE["id"])["message"]


def test_a_busy_clipboard_hands_over_nothing(office):
    office.told["copied"] = False
    assert office.send(CLAUDE["id"])["result"] == "skipped"
    office.told["copied"] = True
    assert office.send(PILOT["id"], "other words")["result"] == "ready"


def test_the_next_message_does_not_replace_one_that_was_not_pasted_yet(office):
    office.send(CLAUDE["id"])
    note = office.send(PILOT["id"], "other words")
    assert note["result"] == "skipped" and "Paste that first" in note["message"] and len(office.asked) == 1
    assert office.send(PILOT["id"], "secret words")["result"] == "ready"


def test_a_pid_that_belongs_to_another_program_now_is_left_alone(office, monkeypatch):
    monkeypatch.setitem(EXES, 5, "C:/x/other.exe")
    with pytest.raises(NotHanded, match="has closed"):
        office.apps.look(office.workers[0])
    assert office.send(CLAUDE["id"])["result"] == "skipped" and not office.asked


def test_only_allowed_programs_are_touched(office, monkeypatch):
    monkeypatch.setenv("BULLPEN_ONLY_PIDS", "7")
    assert office.send(CLAUDE["id"])["result"] == "skipped" and not office.asked


def test_the_command_line_tool_of_copilot_is_no_app(office):
    assert not office.reach.reach(CLI["id"])["can"] and office.send(CLI["id"])["result"] == "skipped"
    assert office.send("claude-desktop:1")["message"] == GONE and not office.asked


def test_an_app_takes_nothing_that_goes_to_everyone(office):
    from bullpen.crew.everyone import Post

    post = Post(office, office.reach)
    assert [a["why"] for a in post.audience()][:2] == [ALONE, ALONE]
    items = post.status(post.send(None, "hello"))["items"]
    assert [i["result"] for i in items] == ["skipped"] * 3 and not office.asked


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_the_text_arrives_on_a_clipboard_whole():
    text = 'Größe "x" \U0001f98a\nsecond line'
    target = Path(__file__).with_name("clipboard_target.py")
    done = subprocess.run([sys.executable, str(target)], input=text.encode(), capture_output=True, timeout=30)
    if b"no window station" in done.stderr or b"no desktop" in done.stderr:
        pytest.skip("Windows gives this user no window station of its own")
    assert done.returncode == 0, done.stderr
    assert done.stdout.decode() == text.replace("\n", "\r\n")


def test_only_windows_of_that_program_count():
    code = (
        f"import os, sys; sys.path.insert(0, {str(module.HELPER.parent)!r}); import _app_window as a; "
        "print(a.program_of(os.getpid())); print(a.window_of('C:/no/such.exe')); print(a.store_name_of(0))"
    )
    env = os.environ | {"PYTHONIOENCODING": "utf-8"}
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30, env=env)
    exe, window, name = out.stdout.splitlines()
    assert Path(exe).name.lower().startswith("python") and window == "None" and name == ""
