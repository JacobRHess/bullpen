import json
import sqlite3
import sys
import time
from types import SimpleNamespace

import psutil
import pytest
from test_memorizer import Writer, claude, finish, person

from bullpen import windows
from bullpen.collect import is_dismissed
from bullpen.ending import StillOpen, close_claude, close_codex, close_opencode
from bullpen.memorizer import Memorizer
from bullpen.windows import shows

WORKER = {"id": "claude:s1:7", "kind": "claude"}


class Found:
    pid = 7

    def __init__(self, name="claude.exe", began=1000.0):
        self._name, self.began, self.ended, self.fault = name, began, False, None

    def name(self):
        return self._name

    def create_time(self):
        return self.began

    def terminate(self):
        if self.fault:
            raise self.fault
        self.ended = True

    def wait(self, timeout):
        pass


def close(home, found, worker=WORKER, unchanged=True, **session):
    folder = home / ".claude/sessions"
    folder.mkdir(parents=True, exist_ok=True)
    known = {"pid": 7, "sessionId": "s1", "startedAt": 1000_000, "status": "idle"} | session
    (folder / "7.json").write_text(json.dumps(known))
    close_claude(home, worker, lambda: unchanged, lambda pid: found)


def test_an_idle_agent_is_closed(tmp_path):
    found = Found()
    close(tmp_path, found)
    assert found.ended


@pytest.mark.parametrize(
    "found, more, why",
    [
        (Found(), {"status": "busy"}, "went on working"),
        (Found(), {"status": "waiting"}, "went on working"),
        (Found(), {"unchanged": False}, "went on working"),
        (Found(), {"sessionId": "other"}, "Another session"),
        (Found(began=2000.0), {}, "Another session"),
        (Found(name="notepad.exe"), {}, "does not close"),
    ],
)
def test_nobody_else_is_ever_closed(tmp_path, found, more, why):
    with pytest.raises(StillOpen, match=why):
        close(tmp_path, found, **more)
    assert not found.ended


def test_one_that_is_gone_already_is_fine_and_a_refusal_is_told(tmp_path):
    def gone(pid):
        raise psutil.NoSuchProcess(pid)

    close(tmp_path, Found())
    close_claude(tmp_path, WORKER, lambda: True, gone)
    stubborn = Found()
    stubborn.fault = psutil.AccessDenied(7)
    with pytest.raises(StillOpen, match="did not let"):
        close(tmp_path, stubborn)


def test_it_is_closed_only_after_everything_is_saved(tmp_path):
    seen = []

    def end(home, worker, unchanged):
        [folder] = (home / "Bullpen Memories/shop").iterdir()
        seen.append((sorted(f.name for f in folder.iterdir()), unchanged()))

    job = finish(Memorizer(tmp_path, Writer(), end), person(), claude(tmp_path), "shop")
    assert seen == [(["details.json", "handoff.md", "original.zip", "transcript.md"], True)]
    assert job["closed"] and "claude --resume s1" in job["note"]


def test_no_handoff_means_no_end(tmp_path):
    def fails(prompt):
        raise OSError("offline")

    job = finish(Memorizer(tmp_path, fails, lambda *a: pytest.fail("closed")), person(), claude(tmp_path), "shop")
    assert job["state"] == "partly" and not job["closed"]


def test_something_said_meanwhile_is_noticed_and_told(tmp_path):
    path = claude(tmp_path)

    def writes_on(prompt):
        with path.open("a") as f:
            f.write("{}\n")
        return Writer()(json.dumps({}))

    def end(home, worker, unchanged):
        if not unchanged():
            raise StillOpen("It went on.")

    job = finish(Memorizer(tmp_path, writes_on, end), person(), path, "shop")
    assert job["state"] == "saved" and not job["closed"] and job["note"].endswith("It is still open. It went on.")


def test_a_real_program_ends(tmp_path):
    import subprocess

    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        real = psutil.Process(p.pid)
        found = SimpleNamespace(
            pid=p.pid, name=lambda: "claude.exe", create_time=real.create_time, terminate=real.terminate, wait=real.wait
        )
        close(tmp_path, found, startedAt=real.create_time() * 1000)
        time.sleep(0.1)
        assert p.poll() is not None
    finally:
        p.kill()


class Window(Found):
    def __init__(self, pid, title, folder="C:\\work\\shop", args=()):
        super().__init__("codex.exe")
        self.pid, self.title, self.folder, self.args = pid, title, folder, list(args)

    def cwd(self):
        return self.folder

    def cmdline(self):
        return ["x.exe", *self.args]


CHAT = {
    "id": "codex:01",
    "kind": "codex",
    "name": "Fix the login page",
    "since": 5,
    "detail": {"folder": "C:/work/shop"},
}


def codex_home(home, *names):
    locks = home / ".codex/thread-writer-locks"
    locks.mkdir(parents=True)
    db = sqlite3.connect(home / ".codex/state_5.sqlite")
    db.execute("create table threads (id, title, name)")
    for n, name in enumerate(names, 1):
        (locks / f"0{n}.lock").touch()
        db.execute("insert into threads values (?, 'x', ?)", (f"0{n}", name))
    db.commit()
    db.close()


def close_chat(home, windows, closer=close_codex, worker=CHAT, unchanged=True):
    return closer(home, worker, lambda: unchanged, windows, lambda pid: next(w.title for w in windows if w.pid == pid))


def test_the_codex_window_with_its_name_is_closed(tmp_path):
    codex_home(tmp_path, "Fix the login page", "Other work")
    windows = [Window(1, "shop | Other work"), Window(2, "* shop | Fix the login page")]
    close_chat(tmp_path, windows)
    assert [w.ended for w in windows] == [False, True]


@pytest.mark.parametrize(
    "names, windows, unchanged",
    [
        (["Fix the login page"], [Window(1, "shop | Other work")], True),
        (["Fix the login page"], [Window(1, "Fix the login page"), Window(2, "Fix the login page")], True),
        (["Fix the login page"], [Window(1, "Fix the login page", "C:\\work\\bar")], True),
        (["Fix the login page", "Fix the login page"], [Window(1, "Fix the login page")], True),
        (["Fix the login page"], [Window(1, "Fix the login page")], False),
        (["Fix the login page"], [], True),
    ],
)
def test_a_codex_window_that_is_not_certain_stays(tmp_path, names, windows, unchanged):
    codex_home(tmp_path, *names)
    with pytest.raises(StillOpen):
        close_chat(tmp_path, windows, unchanged=unchanged)
    assert not any(w.ended for w in windows)


def opencode_home(home, busy=1, idle=5, others=()):
    """others are (title, busy, idle), all in the same folder."""
    folder = home / ".local/share/opencode"
    folder.mkdir(parents=True)
    db = sqlite3.connect(folder / "opencode.db")
    db.execute("create table session_v2 (id, title, directory, time_busy, time_idle)")
    for n, row in enumerate([("Fix the login page", busy, idle), *others], 1):
        db.execute("insert into session_v2 values (?, ?, 'C:/work/shop', ?, ?)", (f"0{n}", *row))
    db.commit()
    db.close()


def test_opencode_in_a_terminal_is_closed_and_the_app_is_not(tmp_path):
    opencode_home(tmp_path)
    worker = CHAT | {"id": "opencode:01", "kind": "opencode"}
    app, terminal = Window(1, "", args=["--service"]), Window(2, "OC | Fix the login page")
    assert close_chat(tmp_path, [app, terminal], close_opencode, worker) is None
    assert (app.ended, terminal.ended) == (False, True)
    assert "app keeps all its chats" in close_chat(tmp_path, [app], close_opencode, worker)
    assert not app.ended


@pytest.mark.parametrize("busy, idle", [(9, 5), (1, 7), (1, 0)])
def test_opencode_that_went_on_stays(tmp_path, busy, idle):
    opencode_home(tmp_path, busy, idle)
    terminal = Window(2, "OC | Fix the login page")
    with pytest.raises(StillOpen, match="went on"):
        close_chat(tmp_path, [terminal], close_opencode, CHAT | {"id": "opencode:01", "kind": "opencode"})
    assert not terminal.ended


def test_whoever_was_closed_is_gone_until_the_chat_goes_on():
    gone = {"codex:01": 5}
    assert is_dismissed(CHAT | {"state": "idle"}, gone)
    assert not is_dismissed(CHAT | {"state": "working"}, gone)
    assert not is_dismissed(CHAT | {"state": "idle", "since": 6}, gone)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows consoles")
def test_the_title_of_a_real_window_is_read():
    import subprocess

    from bullpen.windows import title_of

    says = "import ctypes, time; ctypes.windll.kernel32.SetConsoleTitleW('Bullpen tea \\u00e9'); time.sleep(30)"
    quiet = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
    p = subprocess.Popen([sys.executable, "-c", says], creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=quiet)
    try:
        until = time.monotonic() + 10
        # A venv's python.exe starts the real one, in the same console.
        while title_of(p.pid) != "Bullpen tea \u00e9":
            assert time.monotonic() < until
            time.sleep(0.1)
    finally:
        for child in psutil.Process(p.pid).children(recursive=True):
            child.kill()
        p.kill()


def test_a_bullpen_that_may_only_touch_some_programs_closes_no_other(tmp_path, monkeypatch):
    found = Found()
    found.pid = 7
    monkeypatch.setenv("BULLPEN_ONLY_PIDS", "17, 70")
    with pytest.raises(StillOpen, match="may only touch"):
        close(tmp_path, found)
    assert not found.ended
    monkeypatch.setenv("BULLPEN_ONLY_PIDS", "17, 7")
    close(tmp_path, found)
    assert found.ended


OPENCODE_CHAT = CHAT | {"id": "opencode:01", "kind": "opencode"}
NOW = 2_000_000  # after Window.began, in ms


@pytest.mark.parametrize(
    "title, others",
    [
        ("OC | Fix the login page bug on phones", [("Fix the login page bug on phones", NOW, 0)]),
        ("OC | Fix the login page bug on phones", []),
        ("OC | Fix the login page", [("Fix the login page", 1, 2)]),
        ("OC | Fix the login page", [("Count teapots", NOW, 0)]),
    ],
)
def test_a_window_that_may_show_or_run_another_opencode_chat_stays(tmp_path, title, others):
    opencode_home(tmp_path, others=others)
    window = Window(2, title)
    with pytest.raises(StillOpen):
        close_chat(tmp_path, [window], close_opencode, OPENCODE_CHAT)
    assert not window.ended


def test_work_in_a_window_of_its_own_or_before_this_one_opened_is_no_reason_to_stay(tmp_path):
    opencode_home(tmp_path, others=[("Count teapots", NOW, 0), ("Left open by a crash", 5, None)])
    mine, other = Window(2, "OC | Fix the login page"), Window(3, "OC | Count teapots")
    close_chat(tmp_path, [mine, other], close_opencode, OPENCODE_CHAT)
    assert (mine.ended, other.ended) == (True, False)


@pytest.mark.parametrize(
    "title, name, fits",
    [
        ("OC | Fix the login page bug on pho...", "Fix the login page bug on phones", True),
        ("OC | Fix the login page bug on pho\u2026", "Fix the login page bug on phones", True),
        ("OC | Fix the...", "Fix the login page", False),
        ("OC | Fix the login page bug on pho", "Fix the login page bug on phones", False),
        ("Fix the login page bug", "Fix the login page", False),
        ("* shop | Fix  THE login page", "Fix the login page", True),
        ("shop | Tea | milk", "Tea | milk", True),
        ("shop | Tea | milk", "te", False),
    ],
)
def test_a_title_has_to_say_the_whole_name_or_that_it_is_cut(title, name, fits):
    assert shows(title, name) is fits


def test_two_names_that_are_cut_alike_close_nothing(tmp_path):
    codex_home(tmp_path, "Fix the login page bug on phones", "Fix the login page bug on tablets")
    window = Window(1, "shop | Fix the login page bug on...")
    with pytest.raises(StillOpen):
        close_chat(tmp_path, [window], worker=CHAT | {"name": "Fix the login page bug on phones"})
    assert not window.ended


@pytest.mark.parametrize(
    "name, title",
    [
        ("shop", "shop"),
        ("shop", "\u280b shop"),
        ("shop", "* shop | New"),
        ("shop", "shop | Fix the lo..."),
        ("shop", "shop | shop"),
        ("work", "work"),
        ("Shop floor plan and teapots", "shop"),
    ],
)
def test_the_folder_in_a_codex_title_is_nobodys_name(tmp_path, name, title):
    codex_home(tmp_path, name)
    window = Window(1, title)
    with pytest.raises(StillOpen, match="which Codex window"):
        close_chat(tmp_path, [window], worker=CHAT | {"name": name})
    assert not window.ended


def test_a_title_is_not_even_read_in_a_window_that_is_not_allowed(monkeypatch):
    ran = []
    monkeypatch.setattr(windows.subprocess, "run", lambda *a, **k: ran.append(a) or SimpleNamespace(stdout=b"Tea"))
    monkeypatch.setenv("BULLPEN_ONLY_PIDS", "17")
    assert (windows.title_of(7), ran) == ("", [])
    assert windows.title_of(17) == "Tea"
    monkeypatch.delenv("BULLPEN_ONLY_PIDS")
    assert windows.title_of(7) == "Tea"
