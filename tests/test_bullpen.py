import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime

import psutil
import pytest

from bullpen import collect
from bullpen.collect import FILETIME_EPOCH, Collector, Running, workflow_finished
from bullpen.server import STATIC, Office, Server, make_handler, static_files
from bullpen.transcripts import CHUNK, claude_tail, codex_tail, first_timestamp, lines_backwards

NOW = time.time()


def write_lines(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def tool_use(id, name, **args):
    block = {"type": "tool_use", "id": id, "name": name, "input": args}
    return {"type": "assistant", "message": {"model": "m1", "content": [block]}}


def tool_result(id):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": id}]}}


def proc(pid, name, created=NOW - 100, cmdline=()):
    return {"pid": pid, "name": name, "create_time": created, "cmdline": list(cmdline)}


def session(home, pid, created=NOW - 100, **extra):
    data = {
        "pid": pid,
        "sessionId": f"s{pid}",
        "startedAt": int(created * 1000),
        "procStart": str(int((created + FILETIME_EPOCH) * 1e7)),
        "status": "busy",
        "name": "Job",
        "statusUpdatedAt": 5,
    } | extra
    write_lines(home / ".claude/sessions" / f"{pid}.json", [data])


def test_lines_backwards_crosses_chunks_and_tolerates_partial_append(tmp_path):
    rows = [{"n": i, "pad": "é" * 5000} for i in range(100)]
    f = write_lines(tmp_path / "a.jsonl", rows)
    assert f.stat().st_size > 3 * CHUNK
    with open(f, "ab") as h:
        h.write(b'{"n": 100, "pa')
    assert [r["n"] for r in lines_backwards(f)] == list(range(99, -1, -1))


def test_lines_backwards_reports_corruption_in_the_middle(tmp_path):
    f = tmp_path / "a.jsonl"
    f.write_text('{"n":1}\nnot json\n{"n":2}\n')
    with pytest.raises(json.JSONDecodeError):
        list(lines_backwards(f))


def test_claude_tail_shows_only_unanswered_tools(tmp_path):
    rows = [tool_use("a", "Bash", description="Run tests"), tool_result("a")]
    assert claude_tail(write_lines(tmp_path / "a.jsonl", rows))["activity"] is None
    rows += [tool_use("b", "Edit", file_path="C:\\x\\app.py")]
    assert claude_tail(write_lines(tmp_path / "b.jsonl", rows))["activity"] == "Editing app.py"


def test_claude_tail_counts_what_the_newest_message_held_in_mind(tmp_path):
    def spoke(**usage):
        return {
            "type": "assistant",
            "message": {"model": "m", "content": [{"type": "text", "text": "x"}], "usage": usage},
        }

    older, newest = spoke(input_tokens=9), spoke(input_tokens=2, cache_read_input_tokens=300, output_tokens=50)
    newest["message"]["usage"]["cache_creation_input_tokens"] = None
    assert claude_tail(write_lines(tmp_path / "a.jsonl", [older, newest]))["context"] == 302
    assert (
        claude_tail(write_lines(tmp_path / "b.jsonl", [{"type": "user", "message": {"content": "hi"}}]))["context"]
        is None
    )


def test_claude_tail_finds_the_slow_one_of_parallel_tools(tmp_path):
    rows = [tool_use("a", "Bash", description="Slow"), tool_use("b", "Read", file_path="f"), tool_result("b")]
    assert claude_tail(write_lines(tmp_path / "a.jsonl", rows))["activity"] == "Slow"


def test_dead_and_recycled_pids_are_not_shown(tmp_path):
    session(tmp_path, 1)
    session(tmp_path, 2, created=NOW - 9999)
    session(tmp_path, 3)
    procs = {1: proc(1, "claude.exe"), 2: proc(2, "notepad.exe")}
    workers = Collector(tmp_path).claude(procs)
    assert [w["detail"]["pid"] for w in workers] == [1]


@pytest.mark.parametrize(
    "status,state",
    [
        ("busy", "working"),
        ("waiting", "waiting"),
        ("idle", "idle"),
        ("shell", "idle"),
        ("invented", "open"),
        (None, "open"),
    ],
)
def test_claude_status(tmp_path, status, state):
    session(tmp_path, 1, status=status, waitingFor="permission prompt")
    w = Collector(tmp_path).claude({1: proc(1, "claude.exe")})[0]
    assert w["state"] == state
    if state == "waiting":
        assert w["activity"] == "Permission prompt"


@pytest.mark.parametrize("alive,activity", [(True, "Background command still running"), (False, None)])
def test_claude_background_command_needs_a_live_shell(tmp_path, monkeypatch, alive, activity):
    monkeypatch.setattr(collect, "has_shell", lambda pid: alive)
    session(tmp_path, 1, status="shell")
    w = Collector(tmp_path).claude({1: proc(1, "claude.exe")})[0]
    assert (w["state"], w["activity"]) == ("idle", activity)


def test_claude_session_moved_to_the_background_says_so_until_it_is_used_again(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "has_shell", lambda pid: True)
    session(tmp_path, 1, status="shell")
    transcript = tmp_path / ".claude/projects/p/s1.jsonl"
    rows = [tool_result("x"), {"type": "continued-in", "continuedInSessionId": "s2"}]
    write_lines(transcript, rows)
    c = Collector(tmp_path)
    assert c.claude({1: proc(1, "claude.exe")})[0]["activity"] == "Continued in a background session"
    write_lines(transcript, rows + [tool_result("y")])
    assert c.claude({1: proc(1, "claude.exe")})[0]["activity"] == "Background command still running"


def subagent(home, name, silent=0, rows=None, run=".", **meta):
    folder = home / ".claude/projects/p/s1/subagents" / run
    first = {"type": "user", "timestamp": iso(NOW - 50), "message": {"content": "go"}}
    f = write_lines(folder / f"agent-{name}.jsonl", [first, *(rows or [])])
    write_lines(folder / f"agent-{name}.meta.json", [{"description": name} | meta])
    os.utime(f, (NOW - silent, NOW - silent))


def subagents(home, created=NOW - 100):
    session(home, 1, created=created)
    write_lines(home / ".claude/projects/p/s1.jsonl", [tool_result("x")])
    workers = Collector(home).claude({1: proc(1, "claude.exe", created)})
    return {w["name"]: w for w in workers if w.get("parent")}


def test_nested_subagents_get_a_lead_who_is_here(tmp_path):
    subagent(tmp_path, "top")
    subagent(tmp_path, "nested", parentAgentId="top")
    subagent(tmp_path, "left", parentAgentId="top", finished=True)
    subagent(tmp_path, "orphan", parentAgentId="left")
    subagent(tmp_path, "lost", parentAgentId="unknown")
    found = subagents(tmp_path)
    assert {n: w["parent"] for n, w in found.items()} == {
        "top": "claude:s1:1",
        "nested": "claude-sub:top",
        "left": "claude-sub:top",
        "orphan": "claude-sub:left",
        "lost": "claude:s1:1",
    }
    assert found["nested"]["detail"]["reports_to"] == "top"
    assert (found["left"]["state"], found["left"]["activity"]) == ("working", "Waiting for its subagents")
    assert (
        found["top"]["since"]
        == found["top"]["detail"]["started"]
        == int(datetime.fromisoformat(iso(NOW - 50)).timestamp() * 1000)
    )


def test_a_finished_boss_leaves_together_with_its_last_subagent(tmp_path):
    subagent(tmp_path, "boss", finished=True)
    subagent(tmp_path, "middle", parentAgentId="boss", finished=True)
    subagent(tmp_path, "last", parentAgentId="middle")
    assert {n: w["parent"] for n, w in subagents(tmp_path).items()} == {
        "boss": "claude:s1:1",
        "middle": "claude-sub:boss",
        "last": "claude-sub:middle",
    }
    subagent(tmp_path, "last", parentAgentId="middle", finished=True)
    assert subagents(tmp_path) == {}


def test_silent_subagent_stays_only_during_a_tool_call(tmp_path):
    subagent(tmp_path, "slow tool", silent=3600, rows=[tool_use("a", "Bash", description="Build")])
    subagent(tmp_path, "killed", silent=3600, rows=[tool_use("a", "Bash"), tool_result("a")])
    subagent(tmp_path, "long gone", silent=7 * 3600, rows=[tool_use("a", "Bash")])
    here = subagents(tmp_path, created=NOW - 9 * 3600)
    assert list(here) == ["slow tool"]
    assert (here["slow tool"]["state"], here["slow tool"]["activity"]) == ("idle", "No sign of life for 1 h")


def test_conversation_open_in_two_terminals_has_its_subagents_once(tmp_path):
    subagent(tmp_path, "one")
    write_lines(tmp_path / ".claude/projects/p/s1.jsonl", [tool_result("x")])
    session(tmp_path, 1)
    session(tmp_path, 2, sessionId="s1")
    ids = [w["id"] for w in Collector(tmp_path).claude({n: proc(n, "claude.exe") for n in (1, 2)})]
    assert sorted(ids) == ["claude-sub:one", "claude:s1:1"]


def test_new_transcript_with_half_a_line_is_not_an_error(tmp_path):
    f = tmp_path / "a.jsonl"
    f.write_text('{"type": "us')
    assert claude_tail(f)["activity"] is None
    assert first_timestamp(f) is None


def test_finished_subagents_leave(tmp_path):
    session(tmp_path, 1)
    base = tmp_path / ".claude/projects/p"
    write_lines(base / "s1.jsonl", [tool_result("x")])
    subs = base / "s1/subagents"
    for name, finished in (("run", False), ("done", True)):
        write_lines(subs / f"agent-{name}.jsonl", [tool_use("t", "Grep")])
        write_lines(subs / f"agent-{name}.meta.json", [{"description": name, "finished": finished}])
    write_lines(subs / "workflows/w/agent-wf.jsonl", [tool_use("t", "Grep")])
    write_lines(
        subs / "workflows/w/journal.jsonl", [{"type": "started", "agentId": "wf"}, {"type": "result", "agentId": "wf"}]
    )
    workers = Collector(tmp_path).claude({1: proc(1, "claude.exe")})
    assert [w["name"] for w in workers if w.get("parent")] == ["run"]


def test_workflow_agent_that_restarts_is_running_again(tmp_path):
    entries = [{"type": t, "agentId": "a"} for t in ("started", "result", "started")]
    assert workflow_finished(write_lines(tmp_path / "j.jsonl", entries)) == set()


def test_agents_of_a_stopped_workflow_leave_unless_it_is_resumed(tmp_path):
    subagent(tmp_path, "cut", run="workflows/wf_1")
    subagent(tmp_path, "busy", run="workflows/wf_2")
    folder = tmp_path / ".claude/projects/p/s1"
    journal = write_lines(folder / "subagents/workflows/wf_1/journal.jsonl", [{"type": "started", "agentId": "cut"}])
    write_lines(folder / "subagents/workflows/wf_2/journal.jsonl", [{"type": "started", "agentId": "busy"}])
    os.utime(journal, (NOW - 50, NOW - 50))
    assert set(subagents(tmp_path)) == {"cut", "busy"}
    write_lines(folder / "workflows/wf_1.json", [{"status": "killed"}])
    assert set(subagents(tmp_path)) == {"busy"}
    os.utime(journal, (time.time() + 5, time.time() + 5))
    assert set(subagents(tmp_path)) == {"cut", "busy"}


def codex_call(id, name, at="2026-12-24T06:00:01.000Z"):
    payload = {"type": "function_call", "name": name, "call_id": id}
    return {"type": "response_item", "timestamp": at, "payload": payload}


def codex_output(id):
    return {"type": "response_item", "timestamp": "x", "payload": {"type": "function_call_output", "call_id": id}}


def codex_event(kind, at="2026-12-24T06:00:00.000Z"):
    return {"type": "event_msg", "timestamp": at, "payload": {"type": kind}}


def test_codex_turn_state(tmp_path):
    call = codex_call("c1", "exec")
    f = write_lines(tmp_path / "a.jsonl", [codex_event("task_complete"), codex_event("task_started"), call])
    assert codex_tail(f)["busy"] and codex_tail(f)["tool"] == "exec"
    f = write_lines(tmp_path / "b.jsonl", [codex_event("task_started"), call, codex_event("turn_aborted")])
    assert not codex_tail(f)["busy"]


def iso(t):
    return datetime.fromtimestamp(t, UTC).isoformat()


@pytest.fixture
def codex(tmp_path, monkeypatch):
    """Runs the Codex source on threads given as id=(rollout rows, parent id, approval mode)."""
    monkeypatch.setattr(collect, "is_locked", lambda p: True)
    base = tmp_path / ".codex"

    def run(terminals=1, **threads):
        write_lines(base / "x", [])
        db = sqlite3.connect(base / "state_5.sqlite")
        db.execute(
            "create table threads (id, rollout_path, thread_source, title, agent_nickname, "
            "updated_at, created_at, model, cwd, approval_mode)"
        )
        db.execute("create table thread_spawn_edges (parent_thread_id, child_thread_id)")
        for id, (rows, parent, approval) in threads.items():
            id = id.removeprefix("t")
            write_lines(base / f"thread-writer-locks/{id}.lock", [])
            rollout = str(write_lines(tmp_path / f"{id}.jsonl", rows))
            db.execute(
                "insert into threads values (?, ?, 'user', 'T', null, 1, 1, 'm', 'c', ?)", (id, rollout, approval)
            )
            if parent:
                db.execute("insert into thread_spawn_edges values (?, ?)", (parent, id))
        db.commit()
        db.close()
        return Collector(tmp_path).codex({n: proc(n, "codex.exe") for n in range(terminals)})

    return run


OPEN_TURN = [codex_event("task_started", iso(NOW))]


def test_more_busy_codex_threads_than_terminals_make_nobody_up(codex):
    workers = codex(terminals=3, **{f"t0{n}": (OPEN_TURN, None, "never") for n in range(1, 5)})
    assert sorted(w["id"] for w in workers) == [f"codex:0{n}" for n in range(1, 5)]


def test_codex_turn_left_open_by_a_crash_is_not_working(codex):
    workers = codex(t01=([codex_event("task_started", "2020-01-01T00:00:00Z")], None, "never"))
    assert [w["state"] for w in workers] == ["idle"]


def test_codex_answered_tool_is_not_shown(tmp_path):
    rows = [codex_event("task_started"), codex_call("c1", "exec"), codex_output("c1")]
    assert codex_tail(write_lines(tmp_path / "a.jsonl", rows))["tool"] is None


def test_codex_waits_only_while_its_question_is_unanswered(codex):
    asked = OPEN_TURN + [codex_call("c1", "request_user_input", iso(NOW + 5))]
    done = asked + [codex_output("c1")]
    later = OPEN_TURN + [codex_call("c1", "request_user_input_async")]
    a, b, c = codex(t01=(asked, None, "never"), t02=(done, None, "never"), t03=(later, None, "never"))
    assert (a["state"], a["activity"], a["since"]) == ("waiting", "Asking you a question", int((NOW + 5) * 1000))
    assert b["state"] == c["state"] == "working"


def test_codex_possible_approval_is_a_note_not_a_state(codex):
    rows = OPEN_TURN + [codex_call("c1", "exec")]
    a, b, c = codex(t01=(rows, None, "on-request"), t02=(rows, None, "never"), t03=(OPEN_TURN, None, "on-request"))
    assert (a["state"], a["activity"]) == ("working", "Running a script")
    assert "approval" in a["detail"]["note"]
    assert "note" not in b["detail"] and "note" not in c["detail"]


def test_codex_nested_subagents_get_a_lead_who_is_here(codex):
    idle = [codex_event("task_complete", iso(NOW))]
    workers = codex(
        t01=(idle, None, "never"),
        t02=(idle, None, "never"),
        t03=(OPEN_TURN, "01", "never"),
        t04=(OPEN_TURN, "03", "never"),
        t05=(idle, "01", "never"),
        t06=(OPEN_TURN, "05", "never"),
        t07=(OPEN_TURN, "closed", "never"),
    )
    assert {w["id"]: w.get("parent") for w in workers} == {
        "codex:01": None,
        "codex:03": "codex:01",
        "codex:04": "codex:03",
        "codex:06": "codex:01",
        "codex:07": None,
    }


@pytest.fixture
def opencode(tmp_path):
    """Runs the OpenCode source on sessions given as id=(busy, idle, parent, inline parts, separate parts)."""

    def run(windows=1, **sessions):
        path = tmp_path / ".local/share/opencode/opencode.db"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        db = sqlite3.connect(path)
        db.execute(
            "create table session_v2 (id, parent_id, title, directory, model, time_busy, time_idle, time_created)"
        )
        db.execute("create table session_message (id, session_id, type, seq, data)")
        db.execute("create table session_part (message_id, ordinal, data)")
        for id, (busy, idle, parent, inline, separate) in sessions.items():
            db.execute(
                "insert into session_v2 values (?, ?, 'T', 'c', null, ?, ?, 7)",
                (id, parent, int(busy * 1000), idle and int(idle * 1000)),
            )
            old = [{"type": "tool", "name": "stale", "state": {"status": "running"}}]
            for seq, content in enumerate((old, inline)):
                db.execute(
                    "insert into session_message values (?, ?, 'assistant', ?, ?)",
                    (f"{id}{seq}", id, seq, json.dumps({"content": content})),
                )
            for n, part in enumerate(separate):
                db.execute("insert into session_part values (?, ?, ?)", (f"{id}1", n, json.dumps(part)))
        db.commit()
        db.close()
        return Collector(tmp_path).opencode({n + 1: proc(n + 1, "opencode-cli.exe") for n in range(windows)})

    return run


def part(name, status):
    return {"type": "tool", "name": name, "state": {"status": status}}


def test_opencode_shows_the_running_tool_wherever_it_is_stored(opencode):
    a, b, c = opencode(
        a=(NOW, None, None, [part("read", "completed"), part("shell", "running")], []),
        b=(NOW, None, None, [], [{"type": "text", "text": "x"}, part("edit", "running")]),
        c=(NOW, None, None, [part("read", "completed")], []),
    )
    assert [w["activity"] for w in (a, b, c)] == ["Running a command", "Editing", "Thinking"]
    assert "permission" in a["detail"]["note"] and "note" not in c["detail"]
    assert {w["state"] for w in (a, b, c)} == {"working"}


def test_opencode_question_waits_for_you(opencode):
    a, b = opencode(
        a=(NOW, None, None, [part("question", "running")], []),
        b=(NOW, None, None, [part("question", "completed")], []),
    )
    assert (a["state"], a["activity"]) == ("waiting", "Asking you a question")
    assert b["state"] == "working"


def test_opencode_subagents_have_a_lead_only_if_it_is_here(opencode):
    workers = opencode(
        a=(NOW, None, None, [], []),
        b=(NOW, None, "a", [], []),
        c=(NOW - 50, NOW, "a", [], []),
        d=(NOW, None, "c", [], []),
        e=(NOW, None, "gone", [], []),
    )
    parents = {w["id"][-1]: w.get("parent") for w in workers}
    assert parents == {"a": None, "b": "opencode:a", "d": "opencode:a", "e": None}


def test_opencode_at_rest_shows_the_last_session_you_started(opencode):
    crashed = (NOW - 500, None, "a", [part("shell", "running")], [])
    (w,) = opencode(a=(NOW - 90, NOW - 80, None, [], []), b=(NOW - 70, NOW - 60, "a", [], []), c=crashed)
    assert (w["id"], w["state"], w["activity"], w["since"]) == ("opencode:a", "idle", None, int((NOW - 80) * 1000))


RESTING = {"a": (NOW - 90, NOW - 80, None, [], []), "b": (NOW - 70, NOW - 60, None, [], [])}


def test_opencode_shows_one_session_for_each_open_window(opencode):
    def shown(windows, **sessions):
        return [(w["id"], w["state"]) for w in opencode(windows=windows, **sessions)]

    assert shown(1, **RESTING) == [("opencode:b", "idle")]
    assert shown(2, **RESTING) == [("opencode:b", "idle"), ("opencode:a", "idle")]
    busy = RESTING | {"a": (NOW - 50, None, None, [], [])}
    assert shown(2, **busy) == [("opencode:a", "working"), ("opencode:b", "idle")]
    assert shown(1, **busy) == [("opencode:a", "working")]


def test_opencode_launcher_and_the_program_it_starts_are_one_window(opencode, monkeypatch):
    monkeypatch.setattr(collect, "parent_pid", {2: 1, 1: 99}.get)
    assert [w["id"] for w in opencode(windows=2, **RESTING)] == ["opencode:b"]


def test_opencode_session_left_open_by_a_crash_has_no_known_end(opencode):
    (w,) = opencode(a=(NOW - 500, None, None, [], []))
    assert (w["state"], w["since"]) == ("idle", None)


RUNNER = ["C:\\x\\Ollama\\lib\\llama-server.exe", "--port", "9"]


@pytest.mark.parametrize(
    "slots,state,activity",
    [
        ([{"is_processing": True}], "working", "Generating"),
        ([{"is_processing": False}], "open", "Loaded and ready"),
        (urllib.error.URLError("off"), "open", "Loaded, activity not visible"),
    ],
)
def test_ollama_works_only_if_its_runner_says_so(tmp_path, monkeypatch, slots, state, activity):
    def fetch(url):
        if url.endswith("/api/ps"):
            return {"models": [{"name": "m:1", "size_vram": 2**30}]}
        assert url == "http://127.0.0.1:9/slots"
        if isinstance(slots, Exception):
            raise slots
        return slots

    monkeypatch.setattr(collect, "fetch_json", fetch)
    procs = {1: proc(1, "ollama.exe"), 2: proc(2, "llama-server.exe", cmdline=RUNNER)}
    (w,) = Collector(tmp_path).ollama(procs)
    assert (w["state"], w["activity"]) == (state, activity)


def test_ollama_does_not_guess_which_of_two_models_is_busy(tmp_path, monkeypatch):
    models = [{"name": n, "size_vram": 0} for n in ("a", "b")]
    monkeypatch.setattr(collect, "fetch_json", lambda url: {"models": models})
    procs = {1: proc(1, "ollama.exe")} | {n: proc(n, "llama-server.exe", cmdline=RUNNER) for n in (2, 3)}
    assert {w["state"] for w in Collector(tmp_path).ollama(procs)} == {"open"}


@pytest.mark.parametrize(
    "name,kind", [("chatgpt.exe", "chatgpt"), ("cursor.exe", "cursor"), ("lm studio.exe", "lmstudio")]
)
def test_app_kinds(tmp_path, name, kind):
    (w,) = Collector(tmp_path).apps({1: proc(1, name), 2: proc(2, name)})
    assert (w["kind"], w["state"], w["activity"]) == (kind, "open", None)


def test_command_line_tools_are_found_once_and_lookalikes_ignored(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "parent_pid", {2: 1}.get)
    gemini = "C:\\npm\\node_modules\\@google\\gemini-cli\\dist\\index.js"
    procs = {
        1: proc(1, "node.exe", cmdline=["node", gemini]),
        2: proc(2, "node.exe", cmdline=["node", "--max-old-space-size=9", gemini]),
        3: proc(3, "python.exe", cmdline=["python", "-m", "aider"]),
        4: proc(4, "python.exe", cmdline=["python", "C:\\work\\aider-notes\\run.py"]),
        5: proc(5, "node.exe", cmdline=["node", "serve.js", "gemini-cli"]),
        6: proc(6, "python.exe"),
    }
    assert [(w["id"], w["kind"]) for w in Collector(tmp_path).apps(procs)] == [
        ("cli:1", "gemini"),
        ("cli:3", "generic"),
    ]


def test_scan_finds_only_ai_tools_and_requested_pids(monkeypatch):
    class Process:
        def __init__(self, pid):
            assert pid in (2, 4), "only these are asked for their command line"
            if pid == 4:
                raise psutil.NoSuchProcess(4)
            self.pid = pid

        def cmdline(self):
            raise psutil.AccessDenied(self.pid)

    names = {1: "svchost.exe", 2: "codex.exe", 3: "renamed", 4: "claude.exe"}
    monkeypatch.setattr(collect, "all_processes", lambda: {pid: Running(n, 5.0, 0) for pid, n in names.items()})
    monkeypatch.setattr(collect, "listing", collect.Listing())
    monkeypatch.setattr(psutil, "Process", Process)
    assert collect.Processes().scan([3, 99]) == {
        2: {"pid": 2, "name": "codex.exe", "create_time": 5.0, "cmdline": []},
        3: {"pid": 3, "name": "renamed", "create_time": 5.0, "cmdline": []},
    }


def test_the_list_of_processes_says_the_same_as_psutil():
    child = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    try:
        running = collect.all_processes()
        for pid in (os.getpid(), child.pid):
            p = psutil.Process(pid)
            assert running[pid] == (p.name().lower(), p.create_time(), p.ppid())
    finally:
        child.communicate(b"\n")


def test_broken_source_is_reported_not_hidden(tmp_path, monkeypatch):
    c = Collector(tmp_path)
    monkeypatch.setattr(c.processes, "scan", lambda pids: {1: proc(1, "opencode.exe")})
    monkeypatch.setattr(c, "gpu", lambda: None)
    assert "OpenCode" in c.snapshot()["errors"]


@pytest.fixture
def url(tmp_path):
    class Fake:
        def snapshot(self):
            return {"workers": [{"id": "app:cursor.exe"}, {"id": "claude:none:1"}]}

    Fake.home, Fake.transcripts = tmp_path, {}
    server = Server(("127.0.0.1", 0), make_handler(Office(Fake())))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def test_a_connection_that_says_nothing_is_closed(tmp_path, monkeypatch):
    monkeypatch.setattr("bullpen.server.SILENT_SECONDS", 0.2)
    quiet = Server(("127.0.0.1", 0), make_handler(Office(Collector(tmp_path))))
    threading.Thread(target=quiet.serve_forever, args=(0.01,), daemon=True).start()
    try:
        with socket.create_connection(quiet.server_address, timeout=10) as s:
            assert s.recv(1) == b""
    finally:
        quiet.shutdown()
        quiet.server_close()


def test_server_serves_state(url):
    assert len(json.load(urllib.request.urlopen(f"{url}/api/state"))["workers"]) == 2


def test_server_serves_the_brain_of_someone_present(url, tmp_path):
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(f"{url}/api/brain?id=claude%3Anone%3A1")
    assert e.value.code == 500 and "no transcript" in e.value.read().decode()
    write_lines(tmp_path / ".claude/projects/p/none.jsonl", [{"type": "user", "message": {"content": "Hello"}}])
    brain = json.load(urllib.request.urlopen(f"{url}/api/brain?id=claude%3Anone%3A1"))
    assert [s["text"] for s in brain["steps"]] == ["Hello"]
    assert json.load(urllib.request.urlopen(f"{url}/api/brain?id=app:cursor.exe")) == {"steps": None}


def test_server_serves_every_script(url):
    scripts = [f.name for f in STATIC.glob("*.js")]
    assert "palette.js" in scripts
    for name in scripts:
        with urllib.request.urlopen(f"{url}/{name}?v=1") as r:
            assert r.headers["Content-Type"].startswith("text/javascript")
            assert r.read() == (STATIC / name).read_bytes()
    assert urllib.request.urlopen(url).headers["Content-Type"].startswith("text/html")


def test_static_files_are_fixed_at_start_and_limited_to_known_types(tmp_path):
    for name in ("index.html", "a.js", "secret.env", "notes.txt"):
        (tmp_path / name).write_text("x")
    (tmp_path / "folder.js").mkdir()
    (tmp_path / "folder.js/inner.js").write_text("x")
    files = static_files(tmp_path)
    (tmp_path / "late.js").write_text("x")
    assert set(files) == {"/", "/index.html", "/a.js"}


@pytest.mark.parametrize(
    "path,host,code",
    [
        ("/api/state", "evil.example", 403),
        ("/index.html", "evil.example", 403),
        ("/api/brain?id=claude:none:1", "evil.example", 403),
        ("/api/brain", None, 404),
        ("/api/brain?id=claude:s2:2", None, 404),
        ("/api/brain?id=claude:../../secret:1", None, 404),
        ("/../collect.py", None, 404),
        ("/%2e%2e/server.py", None, 404),
        ("/..%5cserver.py", None, 404),
        ("/..\\server.py", None, 404),
        ("/./index.html", None, 404),
        ("//server.py", None, 404),
        ("/C:/Windows/win.ini", None, 404),
        ("/index.html::$DATA", None, 404),
        ("/INDEX.HTML", None, 404),
        ("/VT323-OFL.txt", None, 404),
    ],
)
def test_server_refuses(url, path, host, code):
    request = urllib.request.Request(url + path, headers={"Host": host} if host else {})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(request)
    assert e.value.code == code
