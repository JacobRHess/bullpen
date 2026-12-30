"""Reading other tools' files: never in their way, and one bad file hides nobody."""

import json
import msvcrt
import os
import sqlite3
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest
from test_bullpen import NOW, iso, proc, session, subagent, tool_result, tool_use, write_lines

from bullpen import collect, server
from bullpen.brain import claude_assignment, claude_steps, codex_steps, opencode_steps, read_brain
from bullpen.collect import Collector, Memory, has_shell, is_locked, workflow_finished
from bullpen.files import open_shared, query, read_json
from bullpen.server import CSP, Office, Server, make_handler
from bullpen.transcripts import claude_tail, first_timestamp

PROJECT = ".claude/projects/p"


def said(text="Done", stop=None, at=None, **extra):
    message = {"model": "m1", "stop_reason": stop, "content": [{"type": "text", "text": text}]}
    return {"type": "assistant", "timestamp": at, "message": message} | extra


def asked(text, at=None, **extra):
    return {"type": "user", "timestamp": at, "message": {"content": text}} | extra


TURN_OVER = [asked("Go"), said(stop="end_turn"), {"type": "system", "subtype": "turn_duration"}]


def ms(t):
    return int(t * 1000)


def claude(home, *pids, collector=None):
    workers = (collector or Collector(home)).claude({n: proc(n, "claude.exe") for n in pids or (1,)})
    return {w["id"].split(":")[1]: w for w in workers}


# Files ----------------------------------------------------------------------


def test_owner_can_write_and_delete_a_file_while_it_is_read(tmp_path):
    path = tmp_path / "a.json"
    path.write_text('{"n": 1}')
    with open_shared(path) as f:
        path.write_text('{"n": 2}')
        os.unlink(path)
        assert json.loads(f.read()) == {"n": 2}
        path.write_text('{"n": 3}')
    with pytest.raises(FileNotFoundError):
        open_shared(tmp_path / "none.json")


def test_nothing_reads_with_plain_open():
    for name in ("collect", "transcripts", "brain"):
        source = (server.STATIC.parent / f"{name}.py").read_text(encoding="utf-8")
        assert " open(" not in source and "read_text(" not in source and "read_bytes(" not in source


def test_query_creates_no_files(tmp_path):
    path = tmp_path / "x.db"
    db = sqlite3.connect(path)
    db.execute("pragma journal_mode = wal")
    db.execute("create table t (n)")
    db.execute("insert into t values (7)")
    db.commit()
    assert query(path, "select n from t")[0]["n"] == 7, "sees what is only in the log so far"
    db.close()
    before = sorted(p.name for p in tmp_path.iterdir())
    assert before == ["x.db"]
    assert query(path, "select n from t")[0]["n"] == 7
    assert sorted(p.name for p in tmp_path.iterdir()) == before


def test_query_says_so_when_it_cannot_read_the_newest_changes(tmp_path):
    (tmp_path / "x.db").write_bytes(b"")
    (tmp_path / "x.db-wal").write_bytes(b"changes")
    with pytest.raises(FileNotFoundError, match="x.db-shm"):
        query(tmp_path / "x.db", "select 1")


def test_lock_of_a_loaded_thread_is_seen(tmp_path):
    path = tmp_path / "1.lock"
    path.write_bytes(b"x")
    assert not is_locked(path)
    with open(path, "r+b") as f:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        assert is_locked(path)
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    assert not is_locked(path)
    assert not is_locked(tmp_path / "none.lock")


# One bad file ---------------------------------------------------------------


def test_line_cut_inside_a_character_is_just_unfinished(tmp_path):
    f = write_lines(tmp_path / "a.jsonl", [tool_use("a", "Bash", description="Build")])
    with open(f, "ab") as h:
        h.write('{"text": "é'.encode()[:-1])
    assert claude_tail(f)["activity"] == "Build"
    journal = write_lines(tmp_path / "j.jsonl", [{"type": "result", "agentId": "a"}])
    with open(journal, "ab") as h:
        h.write('{"text": "é'.encode()[:-1])
    assert workflow_finished(journal) == {"a"}


def snapshot(home, monkeypatch, collector=None):
    c = collector or Collector(home)
    monkeypatch.setattr(c.processes, "scan", lambda pids: {n: proc(n, "claude.exe") for n in (1, 2)})
    monkeypatch.setattr(c, "gpu", lambda: None)
    return c.snapshot()


def test_corrupt_transcript_hides_nobody_and_is_reported(tmp_path, monkeypatch):
    session(tmp_path, 1)
    session(tmp_path, 2)
    subagent(tmp_path, "helper", rows=[tool_use("a", "Grep")])
    (tmp_path / PROJECT / "s1.jsonl").write_bytes(b'{"n": 1}\nnot json\n{"n": 2}\n')
    write_lines(tmp_path / PROJECT / "s2.jsonl", [tool_use("a", "Bash", description="Build")])
    found = snapshot(tmp_path, monkeypatch)
    by_id = {w["id"]: w for w in found["workers"]}
    assert set(by_id) == {"claude:s1:1", "claude:s2:2", "claude-sub:helper"}
    assert (by_id["claude:s1:1"]["state"], by_id["claude:s1:1"]["activity"]) == ("working", None)
    assert by_id["claude:s2:2"]["activity"] == "Build"
    assert "s1.jsonl" in found["errors"]["Claude Code"]


def test_corrupt_subagent_and_journal_hide_nobody(tmp_path, monkeypatch):
    session(tmp_path, 1)
    write_lines(tmp_path / PROJECT / "s1.jsonl", [tool_result("x")])
    subagent(tmp_path, "good", run="workflows/w")
    subagent(tmp_path, "bad", run="workflows/w")
    folder = tmp_path / PROJECT / "s1/subagents/workflows/w"
    (folder / "agent-bad.jsonl").write_bytes(b"{}\nnot json\n{}\n")
    (folder / "journal.jsonl").write_bytes(b"not json\n{}\n")
    found = snapshot(tmp_path, monkeypatch)
    assert {w["id"] for w in found["workers"]} == {"claude:s1:1", "claude-sub:good", "claude-sub:bad"}
    assert "and" in found["errors"]["Claude Code"] and "more" in found["errors"]["Claude Code"]


@pytest.mark.parametrize(
    "odd", [{"pid": 2, "sessionId": "s2"}, [1], {"pid": 2, "sessionId": "s2", "startedAt": 1, "procStart": "soon"}]
)
def test_odd_session_file_hides_no_other_session(tmp_path, monkeypatch, odd):
    session(tmp_path, 1)
    write_lines(tmp_path / ".claude/sessions/2.json", [odd])
    found = snapshot(tmp_path, monkeypatch)
    assert [w["id"] for w in found["workers"]] == ["claude:s1:1"]
    assert "2.json" in found["errors"]["Claude Code"]


def test_odd_meta_file_hides_nobody(tmp_path, monkeypatch):
    session(tmp_path, 1)
    write_lines(tmp_path / PROJECT / "s1.jsonl", [tool_result("x")])
    subagent(tmp_path, "good", description="Good")
    subagent(tmp_path, "odd")
    (tmp_path / PROJECT / "s1/subagents/agent-odd.meta.json").write_text("[1]")
    found = snapshot(tmp_path, monkeypatch)
    assert {w["name"] for w in found["workers"]} == {"Job", "Good", "Subagent"}
    assert "agent-odd.meta.json" in found["errors"]["Claude Code"]


@pytest.mark.parametrize("bosses", [{"a": "a"}, {"a": "b", "b": "a"}, {"a": "b", "b": "c", "c": "a", "d": "a"}])
def test_subagents_that_name_each_other_end_up_under_the_lead(tmp_path, monkeypatch, bosses):
    session(tmp_path, 1)
    write_lines(tmp_path / PROJECT / "s1.jsonl", [tool_result("x")])
    for name, boss in bosses.items():
        subagent(tmp_path, name, parentAgentId=boss)
    found = snapshot(tmp_path, monkeypatch)
    parents = {w["id"]: w.get("parent") for w in found["workers"]}
    assert len(parents) == len(bosses) + 1
    for id in parents:
        climbed = [id]
        while parents[climbed[-1]]:
            climbed.append(parents[climbed[-1]])
            assert len(climbed) <= len(parents), "the bosses form a loop"
        assert climbed[-1] == "claude:s1:1"
    assert "leads back to itself" in found["errors"]["Claude Code"]


def test_source_that_cannot_be_read_keeps_its_people_as_last_seen(tmp_path, monkeypatch):
    session(tmp_path, 1, status="waiting")
    c = Collector(tmp_path)
    before = snapshot(tmp_path, monkeypatch, c)
    assert before["unread"] == [] and "stale" not in before["workers"][0]

    def fail(procs):
        raise OSError("disk gone")

    monkeypatch.setattr(c, "claude", fail)
    for _ in range(2):
        found = snapshot(tmp_path, monkeypatch, c)
        assert found["unread"] == ["Claude Code"] and "disk gone" in found["errors"]["Claude Code"]
        (w,) = found["workers"]
        assert before["at"] - 1000 <= w.pop("stale") <= before["at"] and w == before["workers"][0]
    monkeypatch.undo()
    assert snapshot(tmp_path, monkeypatch, c)["workers"] == before["workers"]


def test_services_that_do_not_answer_are_waited_for_side_by_side(tmp_path, monkeypatch):
    def slow(*args):
        time.sleep(0.4)
        raise TimeoutError("no answer")

    c = Collector(tmp_path)
    monkeypatch.setattr(c.processes, "scan", lambda pids: {})
    for name in ("ollama", "comfyui", "gpu"):
        monkeypatch.setattr(c, name, lambda *args, name=name: slow())
    start = time.perf_counter()
    found = c.snapshot()
    assert time.perf_counter() - start < 0.8
    assert found["unread"] == ["Ollama", "ComfyUI"] and found["gpu_silent"]


def test_session_file_caught_mid_rewrite_keeps_its_owner_in(tmp_path, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(collect.time, "monotonic", lambda: now[0])
    session(tmp_path, 1)
    c, path = Collector(tmp_path), tmp_path / ".claude/sessions/1.json"
    assert set(claude(tmp_path, collector=c)) == {"s1"}
    for broken in (b"", b'{"pid": 1, "na'):
        path.write_bytes(broken)
        assert set(claude(tmp_path, collector=c)) == {"s1"}
        assert not c._faults
    now[0] += 60
    assert set(claude(tmp_path, collector=c)) == {"s1"}
    assert "1.json" in c._faults[0]
    assert not c.claude({}), "its process has ended"
    path.unlink()
    assert not claude(tmp_path, collector=c)


def test_session_file_is_opened_only_when_it_has_changed(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(collect, "read_json", lambda path: opened.append(path) or read_json(path))
    session(tmp_path, 1)
    c = Collector(tmp_path)
    for _ in range(3):
        claude(tmp_path, collector=c)
    assert len(opened) == 1
    session(tmp_path, 1, name="A new name")
    assert claude(tmp_path, collector=c)["s1"]["name"] == "A new name" and len(opened) == 2


def test_session_file_refused_for_a_moment_is_read_again(tmp_path, monkeypatch):
    session(tmp_path, 1)
    tries = []

    def refuse_once(path):
        tries.append(path)
        if len(tries) == 1:
            raise PermissionError
        return read_json(path)

    monkeypatch.setattr(collect, "read_json", refuse_once)
    assert set(claude(tmp_path)) == {"s1"}


def test_subagent_keeps_its_name_while_its_meta_file_is_rewritten(tmp_path):
    session(tmp_path, 1)
    write_lines(tmp_path / PROJECT / "s1.jsonl", [tool_result("x")])
    subagent(tmp_path, "top")
    subagent(tmp_path, "nested", parentAgentId="top")
    c = Collector(tmp_path)
    before = claude(tmp_path, collector=c)
    for name in ("top", "nested"):
        (tmp_path / PROJECT / f"s1/subagents/agent-{name}.meta.json").write_bytes(b"{")
    after = claude(tmp_path, collector=c)
    assert (after["nested"]["name"], after["nested"]["parent"]) == ("nested", "claude-sub:top")
    assert after == before


def test_stray_file_beside_the_sessions_is_ignored(tmp_path, monkeypatch):
    session(tmp_path, 1)
    (tmp_path / ".claude/sessions/1.backup.json").write_bytes((tmp_path / ".claude/sessions/1.json").read_bytes())
    assert [w["id"] for w in snapshot(tmp_path, monkeypatch)["workers"]] == ["claude:s1:1"]


@pytest.mark.parametrize("mark", ["\u2028", "\u2029", "\u0085"])
def test_journal_lines_end_only_at_a_newline(tmp_path, mark):
    rows = [{"type": "started", "agentId": "a"}, {"type": "result", "agentId": "a", "result": f"one{mark}two"}]
    path = tmp_path / "j.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")
    assert workflow_finished(path) == {"a"}


def test_corrupt_journal_is_an_error(tmp_path):
    (tmp_path / "j.jsonl").write_text('not json\n{"type": "result", "agentId": "a"}\n')
    with pytest.raises(json.JSONDecodeError):
        workflow_finished(tmp_path / "j.jsonl")


def test_files_nobody_asks_for_any_more_are_forgotten(tmp_path):
    session(tmp_path, 1)
    write_lines(tmp_path / PROJECT / "s1.jsonl", [tool_result("x")])
    for n in range(20):
        subagent(tmp_path, f"a{n}", rows=[said(at=iso(NOW))])
    c = Collector(tmp_path)
    claude(tmp_path, collector=c)
    held = len(c._claude_files.before)
    for f in (tmp_path / PROJECT / "s1/subagents").iterdir():
        f.unlink()
    claude(tmp_path, collector=c)
    claude(tmp_path, collector=c)
    assert held > 60 and len(c._claude_files.before) + len(c._claude_files.now) <= 3


def test_memory_survives_a_pass_that_failed():
    m = Memory()
    m.put("a", 1)
    m.end_pass()
    assert m.get("a") == 1
    m.put("b", 2)
    assert (m.get("a"), m.get("b")) == (1, 2)
    m.end_pass()
    m.get("b")
    m.end_pass()
    assert (m.get("a"), m.get("b")) == (None, 2)


# What is really going on ----------------------------------------------------


@pytest.mark.parametrize(
    "team,shell,activity",
    [
        (True, True, "Waiting for its subagents"),
        (False, True, "Waiting for a background command"),
        (False, False, "Turn over, not closed yet"),
    ],
)
def test_busy_lead_whose_turn_is_over_is_not_thinking(tmp_path, monkeypatch, team, shell, activity):
    monkeypatch.setattr(collect, "has_shell", lambda pid: shell)
    session(tmp_path, 1)
    if team:
        subagent(tmp_path, "helper", rows=[tool_use("a", "Grep")])
    write_lines(tmp_path / PROJECT / "s1.jsonl", TURN_OVER)
    found = claude(tmp_path)
    assert (found["s1"]["state"], found["s1"]["activity"], found["s1"]["still"]) == ("working", activity, True)
    if team:
        assert "still" not in found["helper"]


@pytest.mark.parametrize(
    "later,over",
    [
        ([], True),
        ([{"type": "system", "subtype": "away_summary"}], True),
        ([asked("<local-command-caveat>x", isMeta=True), asked("<local-command-stdout>y")], True),
        ([asked("One more thing")], False),
        ([asked("<task-notification>news</task-notification>")], False),
        ([asked("More"), tool_use("a", "Grep")], False),
    ],
)
def test_turn_is_over_until_someone_speaks_again(tmp_path, later, over):
    assert claude_tail(write_lines(tmp_path / "a.jsonl", TURN_OVER + later))["turn_over"] is over


def test_subagent_waiting_for_its_own_subagents_is_not_thinking(tmp_path):
    session(tmp_path, 1)
    write_lines(tmp_path / PROJECT / "s1.jsonl", [tool_result("x")])
    subagent(tmp_path, "top", rows=[said(stop="end_turn")])
    subagent(tmp_path, "nested", rows=[tool_use("a", "Grep")], parentAgentId="top")
    found = claude(tmp_path)
    assert (found["top"]["activity"], found["top"]["still"]) == ("Waiting for its subagents", True)


def test_workflow_subagent_starts_when_it_was_launched(tmp_path):
    rows = [asked("The request", iso(NOW - 4000)), asked("The task", iso(NOW - 90))]
    f = write_lines(tmp_path / "a.jsonl", rows)
    assert first_timestamp(f) is None
    f = write_lines(
        tmp_path / "a.jsonl", [*rows, {"type": "attachment", "timestamp": iso(NOW - 90)}, said(at=iso(NOW))]
    )
    assert first_timestamp(f) == iso(NOW - 90)


def test_subagent_says_when_it_was_last_active(tmp_path):
    session(tmp_path, 1)
    write_lines(tmp_path / PROJECT / "s1.jsonl", [tool_result("x")])
    subagent(tmp_path, "helper", silent=20)
    assert abs(claude(tmp_path)["helper"]["detail"]["last_active"] - ms(NOW - 20)) < 5


def test_slash_command_does_not_count_as_finishing_something(tmp_path):
    session(tmp_path, 1, status="idle", statusUpdatedAt=ms(NOW))
    transcript = tmp_path / PROJECT / "s1.jsonl"
    done = said(stop="end_turn", at=iso(NOW - 9000))
    write_lines(transcript, [done, {"type": "system", "subtype": "local_command", "timestamp": iso(NOW)}])
    assert abs(claude(tmp_path)["s1"]["since"] - ms(NOW - 9000)) <= 1
    write_lines(transcript, [done, asked("<command-name>/model</command-name>", iso(NOW))])
    assert abs(claude(tmp_path)["s1"]["since"] - ms(NOW - 9000)) <= 1
    transcript.unlink()
    assert claude(tmp_path)["s1"]["since"] is None, "it has not done anything yet"


def test_codex_without_a_conversation_has_finished_nothing(tmp_path):
    (w,) = Collector(tmp_path).codex({1: proc(1, "codex.exe")})
    assert (w["state"], w["since"]) == ("idle", None)


def codex_home(home, monkeypatch, rows, columns="", values=()):
    monkeypatch.setattr(collect, "is_locked", lambda p: True)
    base = home / ".codex"
    write_lines(base / "thread-writer-locks/01.lock", [])
    rollout = write_lines(home / "01.jsonl", rows)
    db = sqlite3.connect(base / "state_5.sqlite")
    db.execute(
        "create table threads (id, rollout_path, thread_source, title, agent_nickname, "
        f"updated_at, created_at, model, cwd, approval_mode{columns})"
    )
    db.execute("create table thread_spawn_edges (parent_thread_id, child_thread_id)")
    marks = ", ?" * len(values)
    db.execute(
        f"insert into threads values ('01', ?, 'user', 'The first message', null, 1, 1, 'm', 'c', 'never'{marks})",
        (str(rollout), *values),
    )
    db.commit()
    db.close()
    return Collector(home)


@pytest.mark.parametrize("name,shown", [("Short name", "Short name"), (None, "The first message")])
def test_codex_uses_the_name_codex_shows(tmp_path, monkeypatch, name, shown):
    c = codex_home(tmp_path, monkeypatch, [], ", name", (name,))
    assert c.codex({1: proc(1, "codex.exe")})[0]["name"] == shown


def test_codex_unreadable_session_is_shown_and_reported(tmp_path, monkeypatch):
    c = codex_home(tmp_path, monkeypatch, [])
    (tmp_path / "01.jsonl").write_bytes(b"{}\nnot json\n{}\n")
    (w,) = c.codex({1: proc(1, "codex.exe")})
    assert (w["id"], w["state"], w["name"]) == ("codex:01", "open", "The first message")
    assert "01.jsonl" in c._faults[0]


def test_conversation_continued_in_the_background_is_one_agent(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "has_shell", lambda pid: True)
    session(tmp_path, 1, status="shell")
    session(tmp_path, 2, status="busy", kind="bg", name="Same job")
    write_lines(tmp_path / PROJECT / "s1.jsonl", [said(), {"type": "continued-in", "continuedInSessionId": "s2"}])
    write_lines(tmp_path / PROJECT / "s2.jsonl", [tool_result("x")])
    subagent(tmp_path, "helper", rows=[tool_use("a", "Grep")])
    found = claude(tmp_path, 1, 2)
    assert set(found) == {"s2", "helper"}
    assert (found["helper"]["parent"], found["helper"]["detail"]["reports_to"]) == ("claude:s2:2", "Same job")
    assert claude(tmp_path, 1)["s1"]["activity"] == "Continued in a background session"


def test_sessions_that_point_at_each_other_are_both_kept(tmp_path):
    for a, b in ((1, 2), (2, 1)):
        session(tmp_path, a, status="shell")
        write_lines(tmp_path / PROJECT / f"s{a}.jsonl", [{"type": "continued-in", "continuedInSessionId": f"s{b}"}])
    assert set(claude(tmp_path, 1, 2)) == {"s1", "s2"}


def test_kimi_is_shown(tmp_path):
    (w,) = Collector(tmp_path).apps({1: proc(1, "kimi.exe")})
    assert (w["name"], w["state"]) == ("Kimi Code", "open")


@pytest.mark.parametrize("name,after,found", [("bash.exe", 90, True), ("bash.exe", 20, False), ("node.exe", 90, False)])
def test_shell_opened_at_the_start_is_an_mcp_server(monkeypatch, name, after, found):
    running = {1: collect.Running("claude.exe", 1000, 0), 2: collect.Running(name, 1000 + after, 1)}
    monkeypatch.setattr(collect, "listing", collect.Listing())
    monkeypatch.setattr(collect, "all_processes", lambda: running)
    assert has_shell(1) is found
    assert not has_shell(2) and not has_shell(3)


def test_subagent_file_older_than_its_lead_is_from_an_earlier_run(tmp_path):
    session(tmp_path, 1, created=NOW - 100)
    write_lines(tmp_path / PROJECT / "s1.jsonl", [tool_result("x")])
    subagent(tmp_path, "now", silent=50, rows=[tool_use("a", "Grep")])
    subagent(tmp_path, "before", silent=200, rows=[tool_use("a", "Grep")])
    assert set(claude(tmp_path)) == {"s1", "now"}


# Services and the graphics card ---------------------------------------------


def test_gpu_line_is_read(tmp_path, monkeypatch):
    done = SimpleNamespace(stdout="Some Card, 12, 3400, 16376\n")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: done)
    assert Collector(tmp_path).gpu() == {"name": "Some Card", "util": 12, "used": 3400, "total": 16376}


def test_failing_gpu_check_is_not_repeated_at_once(tmp_path, monkeypatch):
    now, runs = [1000.0], []

    def hang(*args, **kwargs):
        runs.append(1)
        raise subprocess.TimeoutExpired("nvidia-smi", 5)

    monkeypatch.setattr(collect.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(subprocess, "run", hang)
    c = Collector(tmp_path)
    for _ in range(4):
        with pytest.raises(subprocess.TimeoutExpired):
            c.gpu()
    assert len(runs) == 1
    now[0] += collect.GPU_RETRY_SECONDS + 1
    with pytest.raises(subprocess.TimeoutExpired):
        c.gpu()
    assert len(runs) == 2


def test_one_slow_gpu_answer_keeps_the_last_figures(tmp_path, monkeypatch):
    now = [1000.0]
    c = Collector(tmp_path)
    good = {"name": "Some Card", "util": 1, "used": 2, "total": 3}
    answers = [good, TimeoutError(), TimeoutError(), good]

    def read():
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(collect.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(c, "read_gpu", read)
    monkeypatch.setattr(c.processes, "scan", lambda pids: {})
    seen = []
    for wait in (0, 6, 6, 61):
        now[0] += wait
        state = c.snapshot()
        seen.append((state["gpu"], state["gpu_silent"], state["errors"]))
    assert seen == [(good, False, {}), (good, False, {}), (None, True, {}), (good, False, {})]


COMFY = ["python.exe", "C:\\ComfyUI\\main.py", "--port", "8190"]


@pytest.mark.parametrize(
    "running,pending,state,activity",
    [
        ([1], [1, 2], "working", "Making an image, 2 queued"),
        ([1], [], "working", "Making an image"),
        ([], [], "idle", "Queue empty"),
    ],
)
def test_comfyui_queue(tmp_path, monkeypatch, running, pending, state, activity):
    asked_for = []

    def fetch(url):
        asked_for.append(url)
        return {"queue_running": running, "queue_pending": pending}

    monkeypatch.setattr(collect, "fetch_json", fetch)
    procs = {n: proc(n, "python.exe", cmdline=COMFY) for n in (1, 2)}
    (w,) = Collector(tmp_path).comfyui(procs)
    assert (w["state"], w["activity"], asked_for) == (state, activity, ["http://127.0.0.1:8190/queue"])


@pytest.mark.parametrize("given, port", [(["--port", "8190"], 8190), (["--port=9000"], 9000), ([], 8188)])
def test_comfyui_port_in_either_spelling(tmp_path, monkeypatch, given, port):
    monkeypatch.setattr(collect, "fetch_json", lambda url: {"queue_running": [], "queue_pending": []})
    (w,) = Collector(tmp_path).comfyui({1: proc(1, "python.exe", cmdline=[*COMFY[:2], *given])})
    assert w["id"] == f"comfyui:{port}"


class Quiet(BaseHTTPRequestHandler):
    seen: list[str]

    def do_GET(self):
        self.seen.append(self.path)
        body = b'{"models": []}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_local_services_are_never_asked_through_a_proxy(monkeypatch):
    handler = type("Proxy", (Quiet,), {"seen": []})
    proxy, nobody = HTTPServer(("127.0.0.1", 0), handler), HTTPServer(("127.0.0.1", 0), handler)
    free = nobody.server_port
    nobody.server_close()
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    try:
        for name in ("http_proxy", "HTTP_PROXY"):
            monkeypatch.setenv(name, f"http://127.0.0.1:{proxy.server_port}")
        for name in ("no_proxy", "NO_PROXY"):
            monkeypatch.delenv(name, raising=False)
        with pytest.raises(urllib.error.URLError):
            collect.fetch_json(f"http://127.0.0.1:{free}/api/ps")
        assert handler.seen == []
        assert collect.fetch_json(f"http://127.0.0.1:{proxy.server_port}/api/ps") == {"models": []}
        assert handler.seen == ["/api/ps"]
    finally:
        proxy.shutdown()
        proxy.server_close()


# Brains ---------------------------------------------------------------------

CALL = {"type": "tool_use", "id": "1", "name": "Bash", "input": {"command": "ls", "description": "List"}}
CALLED = {"type": "assistant", "message": {"content": [CALL]}}


def codex_item(**payload):
    return {"type": "response_item", "payload": payload}


def codex_turn(kind):
    return {"type": "event_msg", "payload": {"type": kind}}


CODEX_CALL = codex_item(type="function_call", name="exec", arguments='{"cmd": "ls"}', call_id="1")


def did(steps):
    return next(s for s in steps if s["kind"] == "did")


def test_claude_call_is_only_running_in_an_open_turn(tmp_path):
    f = write_lines(tmp_path / "a.jsonl", [CALLED])
    assert did(claude_steps(f)["steps"])["running"]
    stopped = did(claude_steps(f, active=False)["steps"])
    assert (stopped["running"], stopped["result"]) == (False, None)
    f = write_lines(tmp_path / "b.jsonl", [CALLED, asked("Never mind")])
    assert not did(claude_steps(f)["steps"])["running"]


def test_codex_result_belongs_to_its_call(tmp_path):
    other = codex_item(type="function_call", name="read", arguments="{}", call_id="2")
    rows = [
        codex_turn("task_started"),
        CODEX_CALL,
        other,
        codex_item(type="function_call_output", call_id="1", output="a.txt"),
    ]
    first, second = codex_steps(write_lines(tmp_path / "a.jsonl", rows))["steps"]
    assert (first["title"], first["result"], first["running"]) == ("Running a script", "a.txt", False)
    assert (second["title"], second["result"], second["running"]) == ("Using read", None, True)


@pytest.mark.parametrize("end", ["turn_aborted", "task_complete", "task_started"])
def test_codex_call_of_an_ended_turn_is_not_running(tmp_path, end):
    rows = [codex_turn("task_started"), CODEX_CALL, codex_turn(end)]
    step = did(codex_steps(write_lines(tmp_path / "a.jsonl", rows))["steps"])
    assert (step["running"], step["result"]) == (False, None)


@pytest.fixture
def opencode_db(tmp_path):
    path = tmp_path / ".local/share/opencode/opencode.db"
    path.parent.mkdir(parents=True)
    db = sqlite3.connect(path)
    db.execute("create table session_v2 (id, parent_id, time_busy, time_idle)")
    db.execute("create table session_message (id, session_id, type, seq, time_created, data)")
    db.execute("create table session_part (message_id, ordinal, data)")
    db.execute("insert into session_v2 values ('s', null, 5, null)")
    say = [
        {"type": "reasoning", "text": "Hmm"},
        {"type": "text", "text": "Hello"},
        {"type": "tool", "name": "read", "state": {"status": "completed", "input": {"path": "a"}, "content": "body"}},
    ]
    old = [{"type": "tool", "name": "stale", "state": {"status": "running"}}]
    for seq, (kind, data) in enumerate(
        [("user", {"text": "Go"}), ("assistant", {"content": old}), ("assistant", {"content": say})]
    ):
        db.execute(
            "insert into session_message values (?, 's', ?, ?, ?, ?)", (f"m{seq}", kind, seq, seq, json.dumps(data))
        )
    for n, part in enumerate(
        [
            {"type": "tool", "name": "bash", "state": {"status": "error", "error": "no"}},
            {"type": "tool", "name": "edit", "state": {"status": "running"}},
        ]
    ):
        db.execute("insert into session_part values ('m2', ?, ?)", (n, json.dumps(part)))
    db.commit()
    db.close()
    return path


def test_opencode_story_includes_parts_stored_apart(opencode_db):
    steps = opencode_steps(opencode_db, "s")["steps"]
    assert [s.get("title") or s["text"] for s in steps] == [
        "Go",
        "Using stale",
        "Hmm",
        "Hello",
        "Reading a",
        "Running a command",
        "Editing",
    ]
    tools = {s["title"]: (s["result"], s["failed"], s["running"]) for s in steps if s["kind"] == "did"}
    assert tools == {
        "Using stale": (None, False, False),
        "Reading a": ("body", False, False),
        "Running a command": ("no", True, False),
        "Editing": (None, False, True),
    }
    assert opencode_steps(opencode_db, None)["steps"] == steps
    assert not any(s.get("running") for s in opencode_steps(opencode_db, "s", active=False)["steps"])


def test_office_and_brain_agree_about_opencode(opencode_db, tmp_path):
    state, activity, _ = collect.opencode_step(opencode_db, "s")
    steps = read_brain(tmp_path, {"id": "opencode:s", "state": state})["steps"]
    assert activity == next(s["title"] for s in steps if s.get("running")) == "Editing"


def test_orders_of_a_subagent_that_has_just_started(tmp_path):
    f = write_lines(
        tmp_path / "a.jsonl", [asked("Fix it<system-reminder>x</system-reminder>"), asked("meta", isMeta=True)]
    )
    with open(f, "ab") as h:
        h.write('{"type": "user", "text": "é'.encode()[:-1])
    assert claude_assignment(f) == "Fix it"
    write_lines(f, [asked("Fix it"), asked("Quickly"), said(), asked("Later")])
    assert claude_assignment(f) == "Fix it\n\nQuickly"


def test_brain_of_a_subagent_whose_session_was_copied(tmp_path):
    session(tmp_path, 1)
    write_lines(tmp_path / PROJECT / "s1.jsonl", [tool_result("x")])
    subagent(tmp_path, "helper", rows=[tool_use("a", "Grep")])
    copied = tmp_path / PROJECT / "s2/subagents/agent-helper.jsonl"
    copied.parent.mkdir(parents=True)
    copied.write_bytes((tmp_path / PROJECT / "s1/subagents/agent-helper.jsonl").read_bytes())
    c = Collector(tmp_path)
    helper = claude(tmp_path, collector=c)["helper"]
    brain = read_brain(tmp_path, helper, c.transcripts[helper["id"]])
    assert brain["task"] == "go"
    assert did(brain["steps"])["running"]
    assert "transcript" not in json.dumps(helper)


# Server ---------------------------------------------------------------------


class Watched:
    transcripts: dict = {}

    def __init__(self, home):
        self.home, self.taken, self.slow = home, 0, threading.Event()

    def snapshot(self):
        self.taken += 1
        if self.taken > 1:
            self.slow.wait(20)
        return {"workers": [{"id": "app:cursor.exe"}], "taken": self.taken}


@pytest.fixture
def serve():
    servers = []

    def start(collector):
        s = Server(("127.0.0.1", 0), make_handler(Office(collector)))
        threading.Thread(target=s.serve_forever, daemon=True).start()
        servers.append(s)
        return f"http://127.0.0.1:{s.server_port}"

    yield start
    for s in servers:
        s.shutdown()
        s.server_close()


def test_state_is_shared_for_a_moment_then_taken_again(tmp_path, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(server.time, "monotonic", lambda: now[0])
    collector = Watched(tmp_path)
    collector.slow.set()
    office = Office(collector)
    assert office.state() == office.state() and collector.taken == 1
    now[0] += server.REFRESH_SECONDS + 0.1
    assert json.loads(office.state())["taken"] == 2


def test_brain_does_not_wait_for_a_slow_snapshot(tmp_path, monkeypatch, serve):
    monkeypatch.setattr(server, "REFRESH_SECONDS", -1)
    collector = Watched(tmp_path)
    url = serve(collector)
    urllib.request.urlopen(f"{url}/api/state").read()
    waiting = threading.Thread(target=lambda: urllib.request.urlopen(f"{url}/api/state").read())
    waiting.start()
    while collector.taken < 2:
        time.sleep(0.01)
    try:
        body = urllib.request.urlopen(f"{url}/api/brain?id=app:cursor.exe", timeout=5).read()
        assert json.loads(body) == {"steps": None}
        assert waiting.is_alive()
    finally:
        collector.slow.set()
        waiting.join()


def test_failed_snapshot_is_answered_with_the_reason(tmp_path, serve):
    class Broken(Watched):
        def snapshot(self):
            raise ValueError("odd file name")

    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(f"{serve(Broken(tmp_path))}/api/state")
    assert e.value.code == 500 and e.value.read().decode() == "ValueError: odd file name"


def test_every_answer_carries_the_security_headers(tmp_path, serve):
    url = serve(Watched(tmp_path))
    for path in ("/", "/api/state", "/office.js"):
        headers = urllib.request.urlopen(url + path).headers
        assert headers["Content-Security-Policy"] == CSP and "default-src 'none'" in CSP
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["Cross-Origin-Resource-Policy"] == "same-origin"
        assert headers["Cache-Control"] == "no-store"


def test_second_server_cannot_share_the_port(tmp_path, serve):
    port = int(serve(Watched(tmp_path)).rsplit(":", 1)[1])
    with pytest.raises(OSError):
        Server(("127.0.0.1", port), make_handler(Office(Watched(tmp_path))))


@pytest.mark.parametrize(
    "line, folder, whole",
    [
        (["python.exe", "main.py", "--port", "9000"], "C:\\ComfyUI", "C:\\ComfyUI\\main.py"),
        (["python.exe", "-s", ".\\main.py"], "C:\\ComfyUI-master", "C:\\ComfyUI-master\\main.py"),
    ],
)
def test_comfyui_started_from_its_own_folder_is_seen(tmp_path, monkeypatch, line, folder, whole):
    monkeypatch.setattr(collect, "fetch_json", lambda url: {"queue_running": [], "queue_pending": []})
    found = collect.command_line(SimpleNamespace(cmdline=lambda: line, cwd=lambda: folder), "python.exe")
    assert whole in found
    assert len(Collector(tmp_path).comfyui({1: proc(1, "python.exe", cmdline=found)})) == 1


def test_another_main_py_is_no_comfyui(tmp_path):
    p = SimpleNamespace(cmdline=lambda: ["python.exe", "main.py"], cwd=lambda: "C:\\shop")
    found = collect.command_line(p, "python.exe")
    assert Collector(tmp_path).comfyui({1: proc(1, "python.exe", cmdline=found)}) == []


def test_a_comfyui_that_does_not_answer_is_named_and_hides_nobody(tmp_path, monkeypatch):
    def fetch(url):
        raise ConnectionRefusedError("nobody there")

    c = Collector(tmp_path)
    monkeypatch.setattr(collect, "fetch_json", fetch)
    monkeypatch.setattr(c, "gpu", lambda: None)
    app = proc(2, "codexbar.exe")
    monkeypatch.setattr(c.processes, "scan", lambda pids: {1: proc(1, "python.exe", cmdline=COMFY), 2: app})
    assert "ConnectionRefusedError" in c.snapshot()["errors"]["ComfyUI"]


@pytest.mark.parametrize("out, why", [("", "listed no graphics card"), ("Card, [N/A], 1, 2\n", "invalid literal")])
def test_an_odd_answer_of_the_graphics_card_is_an_error_not_zero(tmp_path, monkeypatch, out, why):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=out))
    with pytest.raises(ValueError, match=why):
        Collector(tmp_path).gpu()


def test_a_pc_without_nvidia_has_no_card_and_no_error(tmp_path, monkeypatch):
    def missing(*a, **k):
        raise FileNotFoundError("nvidia-smi")

    monkeypatch.setattr(subprocess, "run", missing)
    assert Collector(tmp_path).gpu() is None
