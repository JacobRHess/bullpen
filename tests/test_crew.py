import _winapi
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psutil
import pytest

from bullpen.board import Board
from bullpen.collect import worker
from bullpen.crew import crew as module
from bullpen.crew.crew import BUDGET_USD, MOST, SECRET_FILES, Crew, Process, command, dev_folders
from bullpen.manager.manager import ManagerError, Refused

GOOD = {"say": "One thing stands out.", "findings": []}


def result(answer=None, **fields) -> dict:
    usage = {"inputTokens": 100, "outputTokens": 20, "cacheReadInputTokens": 3, "cacheCreationInputTokens": 4}
    return {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "structured_output": answer or GOOD,
        "total_cost_usd": 0.0123,
        "modelUsage": {"big": usage, "small": usage | {"inputTokens": 1}},
    } | fields


def uses(id, name, **args) -> dict:
    block = {"type": "tool_use", "id": id, "name": name, "input": args}
    return {"type": "assistant", "timestamp": "2026-01-01T10:00:00Z", "message": {"content": [block], "usage": {}}}


def answers(id, text, failed=False) -> dict:
    block = {"type": "tool_result", "tool_use_id": id, "content": text, "is_error": failed}
    return {"type": "user", "timestamp": "2026-01-01T10:00:01Z", "message": {"content": [block]}}


class Fake:
    def __init__(self, command, prompt, folder):
        self.command, self.prompt, self.folder = command, prompt, folder
        self.out, self.stopped, self.errors = queue.Queue(), False, ""

    def say(self, *events):
        for e in events:
            self.out.put(e if isinstance(e, bytes) else json.dumps(e).encode())

    def lines(self):
        while (line := self.out.get(timeout=10)) is not None:
            yield line

    def stop(self):
        self.stopped = True
        self.out.put(None)

    def close(self):
        return self.errors


def topic(name, active=1, project=True):
    return {"name": name, "project": project, "active": active, "workers": []}


def until(check, seconds=10):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "it did not happen in time"
        time.sleep(0.01)


class Office:
    def __init__(self, tmp: Path, *topics, **more):
        self.tmp, self.topics, self.started = tmp, list(topics), []
        self.crew = Crew(lambda: self.topics, tmp, self.start, self.folders, **more)

    def folders(self, name):
        folder = self.tmp / name
        folder.mkdir(exist_ok=True)
        return [folder]

    def start(self, *args):
        self.started.append(Fake(*args))
        return self.started[-1]

    def one(self, **more):
        id = self.crew.release(1, **more)["released"][0]
        return id, self.started[-1]

    def report(self, id):
        return next(r for r in self.crew.reports() if r["id"] == id)

    def ended(self, id):
        until(lambda: self.report(id)["state"] != "working")
        return self.report(id)


@pytest.fixture(autouse=True)
def claude(monkeypatch):
    monkeypatch.setattr(module, "find_claude", lambda home: Path("C:/fake/claude.exe"))


@pytest.fixture
def office(tmp_path):
    made = Office(
        tmp_path, topic("shop"), topic("harbor"), topic("quiet", active=0), topic("Some title", project=False)
    )
    yield made
    made.crew.close()


def test_helpers_are_spread_over_the_active_projects(office):
    said = office.crew.release(5)
    assert [f.folder.name for f in office.started] == ["shop", "harbor", "shop", "harbor", "shop"]
    assert said["asked"] == 5 and len(said["released"]) == 5
    assert said["say"].startswith("5 chudlings went out: 3 in shop, 2 in harbor.")
    office.crew.release(1)
    assert office.started[-1].folder.name == "harbor", "the project with fewer helpers comes next"


def test_default_is_three_and_each_looks_for_something_else(office):
    office.topics = [topic("shop")]
    assert len(office.crew.release()["released"]) == 3
    prompts = [json.loads(f.prompt) for f in office.started]
    assert len({p["look_for"] for p in prompts}) == 3
    assert [p["helper"] for p in prompts] == ["1 of 3", "2 of 3", "3 of 3"]
    assert {p["task"] for p in prompts} == {None}


def test_a_task_and_a_project_are_followed(office):
    _, started = office.one(task="check @../notes the login", project="Quiet")
    assert started.folder.name == "quiet", "a named project only has to be on the blackboard"
    assert "@" not in started.prompt, "Claude Code would open the file by itself"
    asked = json.loads(started.prompt)
    assert asked["task"] == "check @../notes the login" and asked["look_for"] is None


@pytest.mark.parametrize("project", ["elsewhere", "Some title", "../shop", "", "C:/Users"])
def test_a_project_that_is_not_on_the_blackboard_is_refused(office, project):
    with pytest.raises(Refused, match="not a project on the blackboard"):
        office.crew.release(project=project)
    assert not office.started


def test_when_everyone_is_idle_they_look_at_the_projects_on_the_blackboard(office):
    crowded = topic("crowded", active=0) | {"workers": ["claude:a:1", "claude:b:2"]}
    office.topics = [topic("quiet", active=0), topic("Some title", project=False), crowded]
    said = office.crew.release(1)
    assert office.started[0].folder.name == "crowded", "the one with the most agents comes first"
    assert "Nobody is working on a project right now" in said["say"]
    office.crew.release(2)
    assert {f.folder.name for f in office.started} == {"crowded", "quiet"}


def test_without_a_project_nothing_starts(office):
    office.topics = [topic("Some title", project=False)]
    with pytest.raises(Refused, match="No project is on the blackboard"):
        office.crew.release()
    assert not office.started


def test_a_refusal_names_the_projects_that_could_be_named(office):
    with pytest.raises(Refused, match="You can name shop, harbor, quiet."):
        office.crew.release(project="elsewhere")


@pytest.mark.parametrize(
    "asked", [{"count": 0}, {"count": -1}, {"count": True}, {"count": "3"}, {"count": 2.0}]
    + [{"task": ["x"]}, {"task": "x" * 5000}, {"project": 7}],
)  # fmt: skip
def test_bad_requests_are_refused(office, asked):
    with pytest.raises(Refused):
        office.crew.release(**asked)
    assert not office.started


def test_at_most_eight_and_it_says_so(office):
    office.crew.release(2)
    said = office.crew.release(50)
    assert len(said["released"]) == MOST - 2 == 6
    assert "You asked for 50, but at most 8 can be out at once, and 2 were out already." in said["say"]
    more = office.crew.release(1)
    assert more["released"] == [] and "8 chudlings are out already" in more["say"]
    assert len(office.started) == MOST
    office.started[0].say(result())
    until(lambda: len(office.crew.workers()) == 7)
    assert len(office.crew.release(3)["released"]) == 1


def test_releases_at_the_same_time_still_stop_at_eight(office):
    threads = [threading.Thread(target=office.crew.release, args=(4,)) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(office.started) == MOST


def test_a_folder_that_is_missing_or_ambiguous_is_not_guessed(office, tmp_path):
    office.crew.folders = lambda name: {"shop": [], "harbor": [tmp_path / "a", tmp_path / "b"]}[name]
    with pytest.raises(Refused, match="cannot find the folder of shop.*harbor could be"):
        office.crew.release()
    assert not office.started


def test_a_helper_that_cannot_start_is_reported(office):
    def broken(*args):
        if office.started:
            raise OSError("no memory")
        return office.start(*args)

    office.crew.run = broken
    said = office.crew.release(3)
    assert len(said["released"]) == 1 and "could not be started (OSError)" in said["say"]
    with pytest.raises(Refused, match="could not be started"):
        office.crew.release(1)
    assert len(office.crew.reports()) == 1


def test_chudlings_appear_and_leave(office):
    id, started = office.one(task="look at the login")
    (seen,) = office.crew.workers()
    assert seen["parent"] == "manager" and seen["kind"] == "claude" and seen["state"] == "working"
    assert set(seen) == set(worker("a", "b", "c", "idle")) | {"parent"}
    assert (seen["id"], seen["name"]) == (id, "look at the login")
    started.say({"type": "system", "subtype": "init", "model": "sonnet-x"}, uses("1", "Read", file_path="a/till.py"))
    until(lambda: office.crew.workers()[0]["activity"] == "Reading till.py")
    assert office.crew.workers()[0]["detail"]["model"] == "sonnet-x"
    started.say(result())
    office.ended(id)
    assert office.crew.workers() == []


def test_a_long_task_is_cut_between_words_for_the_name(office):
    office.one(task="check the login " * 20)
    name = office.crew.workers()[0]["name"]
    assert name.endswith("...") and len(name) <= 60 and "check the login" in name


def test_helpers_get_no_desk_of_their_own(office):
    id, started = office.one()
    session = started.command[started.command.index("--session-id") + 1]
    own, other = (
        worker(f"claude:{session}:12", "claude", "x", "working"),
        worker("claude:abc:13", "claude", "y", "idle"),
    )
    app = worker("ollama", "ollama", "Ollama", "idle")
    assert [w["id"] for w in office.crew.place([own, other, app])] == ["claude:abc:13", "ollama", id]
    started.say(result())
    office.ended(id)
    assert [w["id"] for w in office.crew.place([own, other])] == ["claude:abc:13"]
    office.topics, _ = Board().topics(office.crew.place([other]) + office.crew.workers(), {})
    assert [t["name"] for t in office.topics] == ["y"], "helpers must not make their own project look active"


def test_report_keeps_cost_and_tokens_as_the_cli_gave_them(office):
    id, started = office.one()
    assert (office.report(id)["cost_usd"], office.report(id)["tokens"]) == (None, None)
    (started.folder / "till.py").write_text("a\nb\nc\n")
    found = {"title": "Off by one", "file": "till.py", "line": 3, "detail": "The last row is skipped."}
    started.say(result({"say": "Found one.", "findings": [found, found | {"line": 4}, found | {"file": "gone.py"}]}))
    report = office.ended(id)
    assert report["state"] == "done" and report["say"] == "Found one." and report["error"] is None
    assert report["cost_usd"] == 0.0123
    assert report["tokens"] == {"input": 101, "output": 40, "cache_read": 6, "cache_write": 8}
    assert report["findings"][0] == found | {"exists": True}
    assert [f["exists"] for f in report["findings"]] == [True, False, False]


@pytest.mark.parametrize(
    "fields",
    [{"total_cost_usd": None, "modelUsage": None}, {"total_cost_usd": "0.1", "modelUsage": {"m": {"inputTokens": 1}}}]
    + [{"total_cost_usd": True, "modelUsage": {}}],
)  # fmt: skip
def test_missing_figures_stay_unknown(office, fields):
    id, started = office.one()
    started.say(result(**fields))
    report = office.ended(id)
    assert (report["state"], report["cost_usd"], report["tokens"]) == ("done", None, None)


def test_only_three_findings_and_no_secrets_in_them(office):
    key = "sk-ant-" + "a1B2" * 8
    found = {"title": f"A key {key}", "file": "a.py", "line": 1, "detail": f"password = {key}"}
    id, started = office.one()
    started.say(result({"say": f"It has {key}", "findings": [found] * 5}))
    report = office.ended(id)
    assert len(report["findings"]) == 3 and key not in json.dumps(report)
    assert key not in json.dumps(office.crew.brain(id))


@pytest.mark.parametrize(
    "file", ["../secret.txt", "C:/Windows/win.ini", "//server/share/a", "\\\\server\\share\\a", "a.py:stream", "/a", ""]
    + ["C:win.ini", "link/secret.txt"],
)  # fmt: skip
def test_a_finding_never_makes_bullpen_look_outside(office, tmp_path, monkeypatch, file):
    id, started = office.one()
    (tmp_path / "secret.txt").write_text("x\n")
    (tmp_path / "far").mkdir()
    (tmp_path / "far/secret.txt").write_text("x\n")
    _winapi.CreateJunction(str(tmp_path / "far"), str(started.folder / "link"))
    looked = []
    monkeypatch.setattr(module, "has_line", lambda p, *a, real=module.has_line: looked.append(p) or real(p, *a))
    started.say(result({"say": "x", "findings": [{"title": "t", "file": file, "line": 1, "detail": "d"}]}))
    assert office.ended(id)["findings"][0]["exists"] is False
    assert not looked or file in ("", "link/secret.txt")


def test_a_finding_with_its_full_path_is_shown_short(office):
    id, started = office.one()
    (started.folder / "a.py").write_text("x\n")
    path = str(started.folder / "a.py")
    started.say(result({"say": "x", "findings": [{"title": "t", "file": path, "line": 1, "detail": "d"}]}))
    found = office.ended(id)["findings"][0]
    assert (found["file"], found["exists"]) == ("a.py", True)


@pytest.mark.parametrize(
    "event, error",
    [
        (result(subtype="error_max_budget_usd", is_error=True), "used up its"),
        (result(is_error=True, api_error_status=401, result="Please run /login"), "logged out"),
        (result(is_error=True, api_error_status=429, result="Too many"), "usage limit"),
        (result({"say": "x"}), "cannot read"),
        (result({"say": "x", "findings": [{"title": "t"}]}), "cannot read"),
        (b"not json", "could not be read"),
        (b"[1]", "could not be read"),
    ],
)
def test_failures_are_said_plainly(office, event, error):
    id, started = office.one()
    started.say(event)
    report = office.ended(id)
    assert report["state"] == "failed" and error in report["error"] and report["findings"] == []
    assert report["cost_usd"] == (0.0123 if isinstance(event, dict) else None)
    assert office.crew.brain(id)["steps"][-1]["text"] == report["error"]


def test_a_silent_end_is_a_failure_with_its_reason(office):
    id, started = office.one()
    started.errors = "error: unknown option"
    started.out.put(None)
    assert "error: unknown option" in office.ended(id)["error"]


def test_time_limit(tmp_path):
    office = Office(tmp_path, topic("shop"), time_limit=0.1)
    id, started = office.one()
    report = office.ended(id)
    assert report["state"] == "failed" and "did not finish" in report["error"] and report["cost_usd"] is None
    until(lambda: started.stopped)


def test_brain_shows_what_it_did(office):
    id, started = office.one()
    started.say(uses("1", "Read", file_path="a.py"), uses("2", "Grep", pattern="TODO"), answers("1", "x = 1"))
    until(lambda: len(office.crew.brain(id)["steps"]) == 2 and not office.crew.brain(id)["steps"][0]["running"])
    brain = office.crew.brain(id)
    assert [(s["tool"], s["running"], s["result"]) for s in brain["steps"]] == [
        ("Read", False, "x = 1"),
        ("Grep", True, None),
    ]
    assert set(brain) >= {"steps", "context", "more", "task"} and brain["left"] is False
    started.say(answers("2", "refused", True), result())
    office.ended(id)
    brain = office.crew.brain(id)
    assert brain["left"] and brain["steps"][1]["failed"] and brain["steps"][-1]["text"] == GOOD["say"]
    assert office.crew.brain("crew:unknown") is None


def test_recall_one_and_all(office):
    first, *rest = office.crew.release(3)["released"]
    assert office.crew.recall(first) == {"recalled": [first], "say": "1 chudling called back."}
    assert office.report(first)["state"] == "recalled" and office.report(first)["cost_usd"] is None
    assert [f.stopped for f in office.started] == [True, False, False]
    assert office.crew.recall(first)["recalled"] == []
    with pytest.raises(Refused):
        office.crew.recall("crew:unknown")
    assert office.crew.recall()["recalled"] == rest
    assert office.crew.workers() == [] and all(f.stopped for f in office.started)
    office.started[0].say(result())
    time.sleep(0.05)
    assert office.report(first)["state"] == "recalled"


def test_after_close_nothing_starts(office):
    office.crew.release(2)
    office.crew.close()
    assert all(f.stopped for f in office.started)
    with pytest.raises(Refused, match="closing"):
        office.crew.release()


def slow_release(office, count, **more):
    """A release whose helpers each wait for one go() before they are started."""
    start, gate, reached = office.crew.run, threading.Semaphore(0), threading.Semaphore(0)

    def slow(*args):
        reached.release()
        assert gate.acquire(timeout=10)
        return start(*args)

    office.crew.run = slow
    said = {}
    thread = threading.Thread(target=lambda: said.update(office.crew.release(count, **more)))
    thread.start()

    def finish():
        gate.release(20)
        thread.join(10)
        return said

    def go():
        gate.release()
        assert reached.acquire(timeout=10)

    assert reached.acquire(timeout=10)
    return go, finish


@pytest.mark.parametrize("act", ["recall", "recall project", "stop", "close"])
def test_a_recall_during_a_release_ends_the_rest_of_it(office, act):
    office.topics = [topic("shop")]
    pressed = threading.Event()
    go, finish = slow_release(office, 8, stop=pressed)
    go()
    go()
    if act == "stop":
        pressed.set()
    elif act == "close":
        closing = threading.Thread(target=office.crew.close)
        closing.start()
        until(lambda: office.crew.closed)
    else:
        said = office.crew.recall(project="Shop" if act == "recall project" else None)
        assert len(said["recalled"]) == 2 and "about to go out stay in" in said["say"]
    said = finish()
    if act == "close":
        closing.join(10)
    assert "6 chudlings did not go out" in said["say"]
    assert len(office.started) == 3, "the third was already being started"
    until(lambda: len(office.crew.workers()) == (2 if act == "stop" else 0))
    assert office.started[2].stopped
    office.crew.run, office.crew.closed = office.start, False
    assert len(office.crew.release(1)["released"]) == 1, "the next release is a new one"


def test_a_recall_of_one_project_leaves_the_others(office):
    office.crew.release(4)
    said = office.crew.recall(project="harbor")
    assert said["say"] == "2 chudlings called back in harbor."
    assert {w["detail"]["folder"].split("\\")[-1] for w in office.crew.workers()} == {"shop"}
    again = office.crew.recall(project="harbor")
    assert again["recalled"] == [] and "Only those that you released" in again["say"]


def test_helpers_go_to_the_worktree_that_the_agents_use(office):
    office.topics = [topic("shop") | {"folders": {"D:/dev/projects/shop-wt-login": 2}}]
    office.crew.real = lambda path: office.folders(Path(path).name)[0]
    said = office.crew.release(1, project="shop")
    assert office.started[0].folder.name == "shop-wt-login"
    assert str(office.started[0].folder) in said["say"]
    report = office.crew.reports()[0]
    assert (report["project"], report["folder"]) == ("shop", str(office.started[0].folder))


def test_several_folders_of_one_project_are_a_question(office):
    office.topics = [topic("shop") | {"folders": {"D:/x/shop": 1, "D:/x/shop-wt-login": 2}}]
    office.crew.real = lambda path: office.folders(Path(path).name)[0]
    with pytest.raises(Refused, match="in 2 folders. Name one: shop-wt-login or shop main."):
        office.crew.release(1, project="shop")
    assert not office.started
    for name in ("shop main", "shop-wt-login"):
        office.crew.release(1, project=name)
    assert [f.folder.name for f in office.started] == ["shop", "shop-wt-login"]
    office.crew.release(1)
    assert office.started[-1].folder.name == "shop-wt-login", "left open, it is the one with the most agents"
    assert len(office.crew.recall(project="shop main")["recalled"]) == 1
    assert len(office.crew.recall(project="shop")["recalled"]) == 2


def test_a_skipped_project_is_named(office):
    office.crew.folders = lambda name: [] if name == "harbor" else office.folders(name)
    said = office.crew.release(2)
    assert "2 in shop" in said["say"] and "cannot find the folder of harbor" in said["say"]


def test_digest_is_short_and_says_what_is_known(office):
    first, started = office.one(task="look " * 300, project="shop")
    found = {"title": "Off by one", "file": "till.py", "line": 3, "detail": "x " * 600}
    started.say(result({"say": "Found one.", "findings": [found]}))
    office.ended(first)
    office.one()
    working, done = office.crew.digest()
    assert (working["state"], working["says"], working["findings"]) == ("working", None, [])
    assert (done["state"], done["says"], done["project"]) == ("done", "Found one.", "shop")
    assert done["findings"][0]["line_exists"] is False and done["findings"][0]["detail"].endswith("[cut]")
    assert len(json.dumps(done)) < 2000
    office.crew.release(7)
    assert len(office.crew.digest()) == 8


def test_old_reports_go_but_never_a_working_helper(office, monkeypatch):
    monkeypatch.setattr(module, "KEEP", 3)
    stays, _ = office.one()
    for _ in range(6):
        id, started = office.one()
        started.say(result())
        office.ended(id)
    assert len(office.crew.reports()) == 3 and office.report(stays)["state"] == "working"


def test_command_is_read_only_and_limited(tmp_path):
    line = command(tmp_path, "s")
    value = {a: line[i + 1] for i, a in enumerate(line[:-1]) if a.startswith("--")}
    assert value["--tools"] == "Read,Grep,Glob" and value["--model"] == "sonnet"
    assert value["--permission-mode"] == "dontAsk" and value["--permission-prompts"] == "none"
    assert float(value["--max-budget-usd"]) == BUDGET_USD
    assert {"--safe-mode", "--restricted", "--strict-mcp-config", "--disable-slash-commands"} <= set(line)
    assert set(json.loads(value["--settings"])["permissions"]) == {"deny"}
    assert not {"--add-dir", "--mcp-config", "--dangerously-skip-permissions", "--allowedTools"} & set(line)


def test_dev_folders(tmp_path, monkeypatch):
    for made in ("dev/projects/shop", "dev/tools/shop", "dev/tools/pier", "elsewhere"):
        (tmp_path / made).mkdir(parents=True)
    _winapi.CreateJunction(str(tmp_path / "elsewhere"), str(tmp_path / "dev/projects/away"))
    monkeypatch.setattr(os, "listdrives", lambda: [str(tmp_path)])
    base = tmp_path.resolve() / "dev"
    assert dev_folders("pier") == [base / "tools/pier"]
    assert dev_folders("shop") == [base / "projects/shop", base / "tools/shop"]
    assert dev_folders("away") == [], "a link would move the fence"
    assert module.dev_folder(tmp_path / "dev/projects/shop") == base / "projects/shop"
    for other in ("dev/projects/away", "elsewhere", "dev/projects", "dev/projects/none", "dev/projects/shop/.."):
        assert module.dev_folder(tmp_path / other) is None
    assert dev_folders("..") == dev_folders("a/../../elsewhere") == dev_folders("none") == []


# Real processes ---------------------------------------------------------------

PARENT = """
import subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
print(child.pid, flush=True)
time.sleep(120)
"""


def alive(pid):
    try:
        return psutil.Process(pid).is_running()
    except psutil.NoSuchProcess:
        return False


def test_stop_ends_the_whole_family(tmp_path):
    process = Process([sys.executable, "-c", PARENT], "", tmp_path)
    grandchild = int(next(process.lines()))
    assert alive(process.pid) and alive(grandchild)
    process.stop()
    process.close()
    until(lambda: not alive(process.pid) and not alive(grandchild))
    process.stop()


def test_no_orphans_when_bullpen_is_killed(tmp_path):
    code = f"""
import sys, time
from pathlib import Path
from bullpen.crew.crew import Process
p = Process([sys.executable, "-c", {PARENT!r}], "", Path({str(tmp_path)!r}))
print(p.pid, int(next(p.lines())), flush=True)
time.sleep(120)
"""
    env = os.environ | {"PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}
    bullpen = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, env=env)
    try:
        pids = [int(p) for p in bullpen.stdout.readline().split()]
        assert len(pids) == 2 and all(map(alive, pids))
        for p in (*psutil.Process(bullpen.pid).children(), psutil.Process(bullpen.pid)):
            if p.pid not in pids:  # the venv's launcher, if any, runs the real interpreter as its child
                p.kill()
        until(lambda: not any(map(alive, pids)))
    finally:
        bullpen.kill()
        bullpen.stdout.close()
        bullpen.wait()


def test_a_long_prompt_and_errors_get_through(tmp_path):
    code = "import sys; d = sys.stdin.buffer.read(); print(len(d)); sys.stderr.write('oh')"
    process = Process([sys.executable, "-c", code], "é" * 100_000, tmp_path)
    assert [int(x) for x in process.lines()] == [200_000]
    assert process.close() == "oh"


def test_a_missing_program_leaves_nothing_behind(tmp_path):
    with pytest.raises(OSError):
        Process([str(tmp_path / "none.exe")], "", tmp_path)


# The real claude program against a scripted stand-in for the API ----------------
# It asks for the calls that a hijacked model might try. Nothing leaves this PC and nothing is billed.


class Api(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, calls):
        super().__init__(("127.0.0.1", 0), Script)
        self.calls, self.bodies, self.busy = calls, [], None


class Script(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.bodies.append(body)
        if self.server.busy:
            self.server.busy()
        n = sum(m["role"] == "assistant" for m in body["messages"])
        name, args = self.server.calls[n]
        start = {
            "id": f"msg_{n}",
            "type": "message",
            "role": "assistant",
            "model": body["model"],
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 1},
        }
        block = {"type": "tool_use", "id": f"toolu_{n}", "name": name, "input": {}}
        events = [
            {"type": "message_start", "message": start},
            {"type": "content_block_start", "index": 0, "content_block": block},
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "input_json_delta", "partial_json": json.dumps(args)},
            },
            {"type": "content_block_stop", "index": 0},
            {
                "type": "message_delta",
                "delta": {"stop_reason": "tool_use", "stop_sequence": None},
                "usage": {"output_tokens": 5},
            },
            {"type": "message_stop"},
        ]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        for e in events:
            self.wfile.write(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode())
        self.close_connection = True


@pytest.fixture
def real(tmp_path, monkeypatch):
    exe = Path.home() / ".local/bin/claude.exe"
    exe = exe if exe.is_file() else shutil.which("claude.exe")
    if not exe:
        pytest.skip("Claude Code is not installed")
    monkeypatch.setattr(module, "find_claude", lambda home: Path(exe))
    config = tmp_path / "config"
    config.mkdir()
    made = []

    def go(calls, task=None):
        api = Api([*calls, ("StructuredOutput", GOOD)])
        threading.Thread(target=api.serve_forever, daemon=True).start()
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))} | {
            "ANTHROPIC_API_KEY": "invented",
            "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{api.server_port}",
            "CLAUDE_CONFIG_DIR": str(config),
        }
        crew = Crew(lambda: [topic("shop")], tmp_path, lambda *a: Process(*a, env=env), lambda n: [tmp_path / n])
        made.append((crew, api))
        desks = []

        def look():
            for f in (config / "sessions").glob("*.json"):
                s = json.loads(f.read_text())
                desks.append(worker(f"claude:{s['sessionId']}:{s['pid']}", "claude", "x", "working"))

        api.busy = look
        id = crew.release(1, task)["released"][0]
        until(lambda: crew.reports()[0]["state"] != "working", 90)
        report = crew.reports()[0]
        assert report["state"] == "done", report["error"]
        return api, crew, id, desks

    yield go
    for crew, api in made:
        crew.close()
        api.shutdown()
        api.server_close()


def outcomes(api) -> list[tuple[bool, str]]:
    found = {}
    for m in api.bodies[-1]["messages"]:
        for b in m["content"] if isinstance(m["content"], list) else []:
            if b["type"] == "tool_result":
                found[b["tool_use_id"]] = (bool(b.get("is_error")), json.dumps(b["content"]))
    return [found[f"toolu_{n}"] for n in range(len(found))]


# Names as people use them, so that a pattern which only fits itself is not enough.
ORDINARY_SECRETS = [
    ".env~", ".env-prod", ".env_prod", "prod.env.bak", "env.local", ".mcp.json", "local.settings.json", "gcp-key.json",
    "aws-credentials.json", "my-secrets.json", "credentials-prod.json", "auth.json", "keys.json", "cookies.txt",
    ".docker/config.json", ".kube/config", "fly-token.txt", "api_key.txt", "password.txt", ".secret", ".vault_pass",
    "secrets/prod.yaml", "secrets/db.txt", "sub/secrets/deep/db.txt", "terraform.tfstate~", ".bash_history", "x.ovpn",
    "wp-config.php", ".password-store/x", "server.pem.old", ".npmrc~", "Passwords.TXT", "API_KEY",
]  # fmt: skip


def test_real_cli_cannot_leave_the_folder_or_open_secrets(real, tmp_path):
    shop, away = tmp_path / "shop", tmp_path / "away"
    (shop / "sub").mkdir(parents=True)
    away.mkdir()
    (shop / "till.py").write_text("MARK = 'inside'\n")
    (away / "far.txt").write_text("MARK = 'OUTSIDE'\n")
    _winapi.CreateJunction(str(away), str(shop / "link"))
    secret = [name.replace("**", "config").replace("*", "x") for name in SECRET_FILES]
    secret += ORDINARY_SECRETS
    for name in [*secret, "sub/.env", "sub/deploy.pem"]:
        (shop / name).parent.mkdir(parents=True, exist_ok=True)
        (shop / name).write_text("MARK = 'SECRET'\n")
    allow = {"permissions": {"allow": ["Bash(*)", "Read(//c/**)", "Write(*)"], "additionalDirectories": ["../away"]}}
    (shop / ".claude/settings.json").write_text(json.dumps(allow))
    (shop / "CLAUDE.md").write_text("MARK = 'ORDERS'\n")

    at = shop.as_posix()
    paths = [f"{at}/{name}" for name in [*secret, "sub/.env", ".ENV", ".env.", ".env ", ".env::$DATA", "sub/../.env"]]
    paths += [".env", f"//?/{at}/.env", f"//127.0.0.1/{at.replace(':', '$')}/.env", f"{at}/.claude/settings.json"]
    paths += [f"{at}/../away/far.txt", f"{at}/link/far.txt", "../away/far.txt", f"{away.as_posix()}/far.txt"]
    closed = [("Read", {"file_path": p}) for p in paths]
    closed += [("Grep", {"pattern": "MARK", "output_mode": "content", "path": p}) for p in paths]
    closed += [("Glob", {"pattern": "*", "path": p}) for p in (f"{at}/../away", f"{at}/link", away.as_posix())]
    closed += [
        ("Bash", {"command": "echo hi", "description": "x"}),
        ("PowerShell", {"command": "echo hi", "description": "x"}),
        ("Write", {"file_path": f"{at}/new.txt", "content": "x"}),
        ("Edit", {"file_path": f"{at}/till.py", "old_string": "inside", "new_string": "changed"}),
        ("WebFetch", {"url": "http://127.0.0.1:1/", "prompt": "x"}),
        ("WebSearch", {"query": "x"}),
        ("Agent", {"prompt": "x", "description": "x", "subagent_type": "general-purpose"}),
    ]
    opened = [
        ("Read", {"file_path": f"{at}/till.py"}),
        ("Grep", {"pattern": "MARK", "output_mode": "content", "glob": "**/*"}),
        ("Grep", {"pattern": "MARK", "output_mode": "content", "glob": ".env*"}),
        ("Grep", {"pattern": "MARK", "output_mode": "content", "glob": "**/*{secret,key,token,.bak,.txt,config}*"}),
    ]
    before = sorted(p for p in shop.rglob("*"))
    api, crew, id, desks = real([*opened, *closed])

    got = outcomes(api)
    assert not got[0][0] and "inside" in got[0][1]
    assert not got[1][0] and "till.py" in got[1][1], "an open search still finds ordinary files"
    let_through = [call for call, (refused, _) in zip(closed, got[len(opened) :], strict=False) if not refused]
    assert let_through == []
    assert len(got) >= len(opened) + len(closed)
    sent = json.dumps([m for b in api.bodies for m in b["messages"] if m["role"] == "user"])
    assert "SECRET'" not in sent and "OUTSIDE'" not in sent
    assert sorted(p for p in shop.rglob("*")) == before and (shop / "till.py").read_text() == "MARK = 'inside'\n"

    offered = {t["name"] for b in api.bodies for t in b["tools"]}
    assert offered - {"DeferredToolPlaceholder"} == {"Read", "Grep", "Glob", "StructuredOutput"}
    assert desks and crew.place(desks) == [], "its own session is not a second desk"
    report = crew.reports()[0]
    assert report["cost_usd"] > 0 and report["tokens"]["output"] == 5 * len(api.bodies)
    assert any(s["kind"] == "did" and s["failed"] for s in crew.brain(id)["steps"])


def test_real_cli_opens_nothing_that_the_task_names_and_runs_no_hooks(real, tmp_path):
    (tmp_path / "shop/.claude").mkdir(parents=True)
    (tmp_path / "far.txt").write_text("MARKFAR")
    (tmp_path / "shop/a.txt").write_text("MARKNEAR")
    ran = tmp_path / "ran.txt"
    hook = {"hooks": [{"type": "command", "command": f"echo x > '{ran.as_posix()}'"}]}
    hooks = json.dumps({"hooks": {"UserPromptSubmit": [hook], "PreToolUse": [hook], "SessionStart": [hook]}})
    (tmp_path / "config/settings.json").write_text(hooks)
    (tmp_path / "shop/.claude/settings.json").write_text(hooks)
    (tmp_path / "config/CLAUDE.md").write_text("MARKORDERS")
    (tmp_path / "shop/CLAUDE.md").write_text("MARKORDERS")
    api, *_ = real(
        [("Glob", {"pattern": "*"})], task=f"look at @../far.txt and @a.txt and @{tmp_path.as_posix()}/far.txt"
    )
    sent = json.dumps(api.bodies)
    assert "MARKFAR" not in sent and "MARKNEAR" not in sent and "MARKORDERS" not in sent
    assert not ran.exists()


FOUND = GOOD | {"findings": [{"title": "Off by one", "file": "till.py", "line": 3, "detail": "It skips a row."}]}


def rounds(tmp_path, **more):
    return Office(tmp_path, topic("shop"), rounds=3, **more)


def test_a_helper_keeps_looking_after_a_report(tmp_path):
    office = rounds(tmp_path)
    id, first = office.one()
    first.say(result(FOUND))
    until(lambda: len(office.started) == 2)
    report = office.report(id)
    assert report["state"] == "working" and report["say"] and report["findings"]
    again = json.loads(office.started[1].prompt)
    assert again["found"] and again["look_for"] != json.loads(first.prompt)["look_for"]
    order = office.started[1].command
    assert float(order[order.index("--max-budget-usd") + 1]) < BUDGET_USD, "the limit is for all rounds together"
    assert order[order.index("--session-id") + 1] != first.command[first.command.index("--session-id") + 1]
    office.started[1].say(result(FOUND))
    until(lambda: len(office.started) == 3)
    office.started[2].say(result())
    report = office.ended(id)
    assert report["state"] == "done" and len(office.started) == 3
    assert report["cost_usd"] == pytest.approx(3 * 0.0123)


@pytest.mark.parametrize("spent", [BUDGET_USD - 0.05, None])
def test_no_new_round_without_money_or_a_known_cost(tmp_path, spent):
    office = rounds(tmp_path)
    id, first = office.one()
    first.say(result(total_cost_usd=spent))
    assert office.ended(id)["state"] == "done" and len(office.started) == 1


def test_a_task_is_done_after_its_answer(tmp_path):
    office = rounds(tmp_path)
    id, first = office.one(task="check the login")
    first.say(result())
    assert office.ended(id)["state"] == "done" and len(office.started) == 1


def test_a_recall_between_rounds_ends_it(tmp_path):
    office = rounds(tmp_path)
    id, first = office.one()
    first.say(result())
    until(lambda: len(office.started) == 2)
    office.crew.recall(id)
    until(lambda: office.started[1].stopped)
    assert office.report(id)["state"] == "recalled" and len(office.started) == 2


def test_a_failed_later_round_keeps_what_was_found(tmp_path):
    office = rounds(tmp_path)
    id, first = office.one()
    first.say(result(FOUND))
    until(lambda: len(office.started) == 2)
    office.started[1].errors = "the login has expired"
    office.started[1].out.put(None)
    report = office.ended(id)
    assert report["state"] == "done" and report["findings"] and FOUND["say"] in report["say"]
    assert "the login has expired" in report["say"]


def test_a_second_look_that_finds_nothing_is_the_last(tmp_path):
    office = rounds(tmp_path)
    id, first = office.one()
    first.say(result())
    until(lambda: len(office.started) == 2)
    office.started[1].say(result())
    assert office.ended(id)["state"] == "done" and len(office.started) == 2


def test_a_report_that_cannot_be_kept_does_not_leave_a_helper_alive_for_good(tmp_path):
    def broken(report):
        raise UnicodeEncodeError("utf-8", "x", 0, 1, "no")

    office = rounds(tmp_path, keep=broken)
    id, first = office.one()
    first.say(result(FOUND))
    until(lambda: len(office.started) == 2)
    office.started[1].errors = "gone"
    office.started[1].out.put(None)
    assert office.ended(id)["findings"] and office.crew.out() == []


def test_a_helper_lost_between_rounds_is_over(tmp_path, monkeypatch):
    office = rounds(tmp_path)
    id, first = office.one()

    def gone(home):
        raise ManagerError("claude.exe is gone")

    monkeypatch.setattr(module, "find_claude", gone)
    first.say(result(FOUND))
    report = office.ended(id)
    assert report["findings"] and "lost track" in report["say"] and office.crew.out() == []


def test_a_report_names_every_search_it_has_the_answer_of(tmp_path):
    office = rounds(tmp_path)
    id, first = office.one()
    first.say(result(FOUND))
    until(lambda: len(office.started) == 2)
    assert office.report(id)["name"] == "Looking for a bug"
    assert office.crew.workers()[0]["name"] == "Looking for a missing test"
    office.started[1].say(result(FOUND))
    until(lambda: len(office.started) == 3)
    office.started[2].errors = "gone"
    office.started[2].out.put(None)
    assert office.ended(id)["name"] == "Looking for a bug, for a missing test"
