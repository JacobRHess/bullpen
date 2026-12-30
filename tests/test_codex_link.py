import json
import msvcrt
import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import psutil
import pytest
from test_codex_prompts import screen

from bullpen.answer import codex_link
from bullpen.answer.codex_link import QueueError, Terminal
from bullpen.answer.console import ConsoleError

A, B = "01a00000-0000-7000-8000-00000000000a", "01a00000-0000-7000-8000-00000000000b"
FOLDER = "C:\\work"
ONE, TWO = Terminal(101, 1.0), Terminal(102, 2.0)
COMMAND = (
    'const r = await tools.exec_command({\n  cmd: "Set-Content -LiteralPath .\\\\a.txt -Value '
    "'hi'\",\n  justification: \"May I create a.txt containing hi in the current folder using this "
    'single shell command?"\n});'
)
EDIT = 'const patch = "*** Begin Patch\\n*** Add File: b.txt\\n+hi\\n*** End Patch";'
QUESTION = (
    'request_user_input({questions:[{question:"Which color?", options:['
    '{label:"Red", description:"Choose red."},{label:"Blue", description:"Choose blue."}]}]})'
)


def event(kind):
    return {"type": "event_msg", "payload": {"type": kind}}


def call(source):
    return {
        "type": "response_item",
        "payload": {"type": "custom_tool_call", "name": "exec", "input": source},
    }


class Codex:
    def __init__(self, home: Path):
        self.home, self.files, self.screens, self.reads = home, [], {}, []
        (home / "thread-writer-locks").mkdir()
        self.run("state_5", "create table threads (id, name, title, cwd, rollout_path, thread_source)")
        self.run("state_5", "create table thread_spawn_edges (parent_thread_id, child_thread_id)")
        self.run("queue_1", "create table queued_items (id)")

    def run(self, name, sql, values=()):
        with closing(sqlite3.connect(self.home / f"{name}.sqlite")) as db, db:
            db.execute(sql, values)

    def thread(self, id, name, *entries, folder=FOLDER, source="user", loaded=True):
        rollout = self.home / f"{id}.jsonl"
        rollout.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")
        values = (id, name, "a title", "\\\\?\\" + folder, str(rollout), source)
        self.run("state_5", "insert into threads values (?,?,?,?,?,?)", values)
        lock = (self.home / "thread-writer-locks" / f"{id}.lock").open("wb")  # noqa: SIM115
        self.files.append(lock)
        if loaded:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)

    def read(self, pid, created):
        self.reads.append(pid)
        shown = self.screens[pid]
        if isinstance(shown, Exception):
            raise shown
        return screen(shown)

    def find(self, id):
        return codex_link.find_terminal(id, self.home, self.read)


@pytest.fixture
def codex(tmp_path, monkeypatch):
    codex = Codex(tmp_path)
    folders = {ONE: "c:\\work", TWO: "c:\\work"}
    monkeypatch.setattr(
        codex_link,
        "_terminals",
        lambda folder=None: [t for t in folders if t.pid in codex.screens and folder in (None, folders[t])],
    )
    yield codex
    for file in codex.files:
        file.close()


def test_idle_terminal_is_found_by_the_conversation_name(codex):
    codex.thread(A, "Create hello.txt with hi", event("task_complete"))
    codex.screens = {101: "idle", 102: "idle_new"}
    assert codex.find(A) == ONE


@pytest.mark.parametrize("shown", ["idle_beside_agents_180", "idle_scrolled_180"])
def test_a_terminal_is_found_with_the_list_of_agents_open_or_scrolled_up(codex, shown):
    codex.thread(A, "Request approval for shell command", event("task_complete"))
    codex.thread(B, "Main [default]", event("task_complete"))
    codex.screens = {101: shown}
    assert codex.find(A) == ONE
    assert codex.find(B) is None


def test_whether_any_window_could_show_it(codex):
    codex.thread(A, "Request approval", event("task_started"))
    assert not codex_link.has_window(A, codex.home)
    codex.screens = {101: "idle_new"}
    assert codex_link.has_window(A, codex.home)


def test_busy_terminal_is_found(codex):
    codex.thread(A, "Write pixel office story", event("task_started"))
    codex.screens = {101: "busy_named_step_180"}
    assert codex.find(A) == ONE


def test_a_terminal_that_moved_to_a_new_conversation_is_not_found(codex):
    codex.thread(A, "Create hello.txt with hi", event("task_complete"))
    codex.screens = {101: "idle_new"}
    assert codex.find(A) is None


def test_part_of_a_name_is_not_enough(codex):
    codex.thread(A, "with hi", event("task_complete"))
    codex.screens = {101: "idle"}
    assert codex.find(A) is None


@pytest.mark.parametrize(
    "shown, source",
    [("command_short", COMMAND), ("edit", EDIT), ("question_1_of_2", QUESTION)],
)
def test_an_open_request_is_matched_to_the_tool_call(codex, shown, source):
    codex.thread(A, "Something", event("task_started"), call(source))
    codex.screens = {101: shown, 102: "idle"}
    assert codex.find(A) == ONE


def test_a_request_of_a_finished_turn_does_not_count(codex):
    codex.thread(A, "Something", event("task_started"), call(COMMAND), event("task_complete"))
    codex.screens = {101: "command_short"}
    assert codex.find(A) is None


def test_another_command_does_not_match(codex):
    other = COMMAND.replace("a.txt", "c.txt")
    codex.thread(A, "Something", event("task_started"), call(other))
    codex.screens = {101: "command_short"}
    assert codex.find(A) is None


def test_the_same_request_in_two_terminals_is_not_certain(codex):
    codex.thread(A, "One", event("task_started"), call(EDIT))
    codex.screens = {101: "edit", 102: "edit"}
    assert codex.find(A) is None


def test_two_conversations_that_fit_one_terminal_are_not_certain(codex):
    codex.thread(A, "Create hello.txt with hi", event("task_complete"))
    codex.thread(B, "Create hello.txt with hi", event("task_complete"))
    codex.screens = {101: "idle"}
    assert codex.find(A) is None


def test_the_same_request_in_another_folder_is_not_certain(codex):
    codex.thread(A, "One", event("task_started"), call(COMMAND))
    codex.thread(B, "Two", event("task_started"), call(COMMAND), folder="C:\\elsewhere")
    codex.screens = {101: "draft", 102: "command_short"}
    assert codex.find(A) is None
    codex.screens = {102: "command_short"}
    assert codex.find(A) is None


def test_a_request_beside_an_unreadable_terminal_is_not_certain(codex):
    codex.thread(A, "One", event("task_started"), call(COMMAND))
    codex.screens = {101: "draft", 102: "command_short"}
    assert codex.find(A) is None
    codex.screens = {101: "idle", 102: "command_short"}
    assert codex.find(A) == TWO


def test_a_change_that_is_cut_off_still_finds_its_terminal(codex):
    codex.thread(A, "One", event("task_started"), call(EDIT.replace("Add File: b", "Update File: n")))
    codex.screens = {101: "edit_long_line", 102: "idle"}
    assert codex.find(A) == ONE


def test_an_unloaded_conversation_or_a_subagent_reads_no_screen(codex):
    codex.thread(A, "Create hello.txt with hi", event("task_complete"), loaded=False)
    codex.thread(B, "Create hello.txt with hi", event("task_complete"), source="guardian_review")
    codex.screens = {101: "idle"}
    assert codex.find(A) is None and codex.find(B) is None
    assert codex.reads == []


def test_only_terminals_in_the_same_folder_are_read(codex):
    codex.thread(A, "Create hello.txt with hi", event("task_complete"), folder="C:\\elsewhere")
    codex.screens = {101: "idle"}
    assert codex.find(A) is None
    assert codex.reads == []


def test_an_unrecognised_screen_is_not_certain(codex):
    codex.thread(A, "Create hello.txt with hi", event("task_complete"))
    codex.screens = {101: "draft"}
    assert codex.find(A) is None


def test_a_closed_terminal_is_skipped_but_an_unreadable_one_is_an_error(codex):
    codex.thread(A, "Create hello.txt with hi", event("task_complete"))
    codex.screens = {101: "idle", 102: ConsoleError("gone", "closed")}
    assert codex.find(A) == ONE
    codex.screens[102] = ConsoleError("timeout", "no answer")
    with pytest.raises(ConsoleError):
        codex.find(A)


def test_a_conversation_that_another_terminal_runs_is_not_linked(codex, monkeypatch):
    codex.thread(A, "Create hello.txt with hi", event("task_complete"))
    codex.screens = {101: "idle", 102: "idle_new"}
    monkeypatch.setattr(codex_link, "_holders", lambda path: {102})
    assert codex.find(A) is None


@pytest.mark.parametrize("kind, expected", [("task_started", True), ("task_complete", True), ("turn_aborted", False)])
def test_can_queue(codex, kind, expected):
    codex.thread(A, "Something", event("task_started"), event(kind))
    assert codex_link.can_queue(A, codex.home) is expected


def test_can_queue_needs_a_loaded_conversation(codex):
    assert codex_link.can_queue(A, codex.home) is False


def test_an_unfinished_last_line_is_skipped_but_a_broken_one_is_an_error(codex):
    codex.thread(A, "Something", event("task_complete"))
    rollout = codex.home / f"{A}.jsonl"
    good = rollout.read_bytes()
    rollout.write_bytes(good + b'{"type": "event')
    assert codex_link.can_queue(A, codex.home) is True
    rollout.write_bytes(good + b'{"type": "event\n{"type": "turn_context"}\n')
    with pytest.raises(json.JSONDecodeError):
        codex_link.can_queue(A, codex.home)


@pytest.mark.parametrize("block", [1, 7, 4096])
def test_lines_backwards(tmp_path, block):
    path = tmp_path / "lines"
    path.write_bytes("één\n\ntwee\ndrie".encode())
    lines = list(codex_link._lines_backwards(path, block))
    assert [line.decode() for line in lines] == ["drie", "twee", "één"]


def test_is_queued(codex):
    codex.run("queue_1", "insert into queued_items values ('m1')")
    assert codex_link.is_queued("m1", codex.home) is True
    assert codex_link.is_queued("m2", codex.home) is False


def said(text, role="user"):
    content = [{"type": "input_text", "text": text}]
    return {
        "type": "response_item",
        "payload": {"type": "message", "role": role, "content": content},
    }


def test_a_message_was_read_only_if_it_is_recorded_after_the_send(codex):
    codex.thread(A, "Something", said("hi"), event("task_complete"))
    rollout = codex.home / f"{A}.jsonl"
    since = codex_link.progress(A, codex.home)

    def add(*entries, end="\n"):
        with rollout.open("a", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(e) for e in entries) + end)

    assert not codex_link.was_read(A, "hi", since, codex.home)
    add(event("task_started"), said("hi there"), said("hi", role="assistant"))
    assert not codex_link.was_read(A, "hi", since, codex.home)
    add(said("hi"), end="")
    assert not codex_link.was_read(A, "hi", since, codex.home)
    add(end="\n")
    assert codex_link.was_read(A, "hi", since, codex.home)
    with pytest.raises(QueueError):
        codex_link.progress(B, codex.home)


def test_holders_names_the_process_with_the_file_open(tmp_path):
    path = tmp_path / "held"
    with open(path, "wb"):
        assert os.getpid() in codex_link._holders(path)
    assert codex_link._holders(path) == set()


@pytest.fixture
def me():
    return Terminal(os.getpid(), psutil.Process().create_time())


def answer(monkeypatch, code=0, out=""):
    ran = []

    def run(command, **options):
        ran.append(command)
        return subprocess.CompletedProcess(command, code, out, "")

    monkeypatch.setattr(codex_link.subprocess, "run", run)
    return ran


def test_queue_message_runs_the_terminals_own_program_once(monkeypatch, me):
    ran = answer(monkeypatch, out=f"Queued message m1 for thread {A}.\n")
    assert codex_link.queue_message(me, A, "-hé") == "m1"
    assert ran == [[psutil.Process().exe(), "queue", f"--thread={A}", "--message=-hé"]]


@pytest.mark.parametrize("code, out, may_have", [(1, "", False), (0, "Something new", True)])
def test_queue_message_reports_failure(monkeypatch, me, code, out, may_have):
    ran = answer(monkeypatch, code, out)
    with pytest.raises(QueueError) as error:
        codex_link.queue_message(me, A, "hi")
    assert error.value.may_have_queued is may_have
    assert len(ran) == 1


def test_queue_message_refuses_a_recycled_pid(monkeypatch, me):
    ran = answer(monkeypatch)
    with pytest.raises(QueueError):
        codex_link.queue_message(Terminal(me.pid, me.created - 5), A, "hi")
    assert ran == []


def test_a_terminal_that_closed_before_the_message_did_not_get_it(monkeypatch, me):
    ran = answer(monkeypatch)

    def closed(pid):
        raise psutil.NoSuchProcess(pid)

    monkeypatch.setattr(codex_link.psutil, "Process", closed)
    with pytest.raises(QueueError) as error:
        codex_link.queue_message(me, A, "hi")
    assert not error.value.may_have_queued and ran == []


def test_a_queue_command_that_cannot_start_did_not_send(monkeypatch, me):
    def refuse(*a, **k):
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(codex_link.subprocess, "run", refuse)
    with pytest.raises(QueueError) as error:
        codex_link.queue_message(me, A, "hi")
    assert not error.value.may_have_queued


def test_a_queue_command_that_hangs_may_have_sent(monkeypatch, me):
    def hang(command, **k):
        raise subprocess.TimeoutExpired(command, 30)

    monkeypatch.setattr(codex_link.subprocess, "run", hang)
    with pytest.raises(QueueError) as error:
        codex_link.queue_message(me, A, "hi")
    assert error.value.may_have_queued
