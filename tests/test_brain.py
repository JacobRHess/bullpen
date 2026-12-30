import json
import sqlite3

import pytest

from bullpen import brain as brain_module
from bullpen.brain import MAX_STEPS, MAX_TEXT, claude_steps, clip, codex_steps, opencode_steps, read_brain, tool_input
from bullpen.files import opencode_messages


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def say(*blocks, **usage):
    return {"type": "assistant", "timestamp": "t", "message": {"content": list(blocks), "usage": usage}}


def hear(content, **extra):
    return {"type": "user", "timestamp": "t", "message": {"content": content}} | extra


BASH = {"type": "tool_use", "id": "1", "name": "Bash", "input": {"command": "ls", "description": "List"}}


def test_claude_story_in_order(tmp_path):
    rows = [
        hear("Do it<system-reminder>hidden</system-reminder>"),
        hear("internal", isMeta=True),
        say({"type": "thinking", "thinking": ""}, output_tokens_details={"thinking_tokens": 7}),
        say(BASH),
        hear([{"type": "tool_result", "tool_use_id": "1", "content": "a.txt", "is_error": True}]),
        say({"type": "text", "text": "Done"}, input_tokens=1, cache_read_input_tokens=2),
    ]
    brain = claude_steps(write(tmp_path / "a.jsonl", rows))
    assert [s["kind"] for s in brain["steps"]] == ["told", "thought", "did", "said"]
    asked, thought, did, _ = brain["steps"]
    assert asked["text"] == "Do it"
    assert (thought["text"], thought["tokens"]) == ("", 7)
    assert (did["title"], did["result"], did["failed"], did["running"]) == ("List", "a.txt", True, False)
    assert brain["context"] == 3


def test_unfinished_and_empty_results_differ(tmp_path):
    running = claude_steps(write(tmp_path / "a.jsonl", [say(BASH)]))["steps"][0]
    rows = [say(BASH), hear([{"type": "tool_result", "tool_use_id": "1", "content": ""}])]
    empty = claude_steps(write(tmp_path / "b.jsonl", rows))["steps"][0]
    assert (running["running"], empty["running"], empty["result"]) == (True, False, "")


def test_codex_encrypted_thought_has_no_invented_text(tmp_path):
    rows = [
        {"type": "response_item", "payload": {"type": "reasoning", "summary": [], "encrypted_content": "xyz"}},
        {
            "type": "response_item",
            "payload": {"type": "function_call", "name": "exec", "arguments": "{}", "call_id": "1"},
        },
    ]
    thought, did = codex_steps(write(tmp_path / "a.jsonl", rows))["steps"]
    assert thought["text"] == "" and did["running"]


def test_cut_text_says_so():
    assert clip("x" * (MAX_TEXT + 5)).endswith("[5 more characters not shown]")


def test_missing_transcript_is_an_error_and_apps_are_closed(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_brain(tmp_path, {"id": "claude:none:1"})
    assert read_brain(tmp_path, {"id": "app:copilotapp.exe"}) == {"steps": None}


def text(value):
    return {"type": "text", "text": value}


def kinds(steps):
    return [(s["kind"], s["text"]) for s in steps]


def test_messages_sent_while_busy_are_told(tmp_path):
    def queued(prompt, **extra):
        return {"type": "attachment", "attachment": {"type": "queued_command", "prompt": prompt} | extra}

    rows = [
        queued("Also check Fridays"),
        hear("Also check Fridays"),
        queued([text("Like this"), {"type": "image"}]),
        queued("<task-notification>x</task-notification>"),
        hear("From above", isMeta=True, origin={"kind": "coordinator"}),
        queued('<peer-message from="b">From a peer</peer-message>', origin={"kind": "peer"}),
        {"type": "attachment", "attachment": {"type": "other", "prompt": "no"}},
    ]
    steps = claude_steps(write(tmp_path / "a.jsonl", rows))["steps"]
    assert kinds(steps) == [
        ("told", "Also check Fridays"),
        ("told", "Like this\n[picture]"),
        ("note", "Told that a background task had news"),
        ("told", "From above"),
        ("told", "From a peer"),
    ]


def test_saying_the_same_thing_twice_shows_twice(tmp_path):
    rows = [hear("Continue"), say(text("Done")), hear("Continue")]
    assert len(claude_steps(write(tmp_path / "a.jsonl", rows))["steps"]) == 3


def test_harness_text_is_not_the_users_words(tmp_path):
    rows = [
        hear(
            "<command-message>go</command-message>\n<command-name>/go</command-name>\n<command-args>fast</command-args>"
        ),
        hear("<local-command-stdout>hidden</local-command-stdout>"),
        hear("<bash-input>ls</bash-input>"),
        hear("<bash-stdout>hidden</bash-stdout><bash-stderr></bash-stderr>"),
        hear([text("[Request interrupted by user for tool use]")]),
        hear("A long summary", isCompactSummary=True),
        hear("<b>Bold</b> request"),
    ]
    brain = claude_steps(write(tmp_path / "a.jsonl", rows))
    assert kinds(brain["steps"]) == [
        ("note", "You ran /go fast"),
        ("note", "You ran ls"),
        ("note", "Was interrupted"),
        ("note", "Its memory filled up, so it carried on from a summary"),
        ("told", "<b>Bold</b> request"),
    ]
    assert brain["task"] == "<b>Bold</b> request"


def test_api_error_is_not_speech_and_keeps_the_memory_size(tmp_path):
    rows = [say(text("Hi"), input_tokens=10), say(text("Limit reached"), input_tokens=0) | {"isApiErrorMessage": True}]
    brain = claude_steps(write(tmp_path / "a.jsonl", rows))
    assert kinds(brain["steps"]) == [("said", "Hi"), ("note", "Stopped: Limit reached")]
    assert brain["context"] == 10


def test_thinking_tokens_count_once_per_message(tmp_path):
    rows = [say({"type": "thinking", "thinking": ""}, output_tokens_details={"thinking_tokens": 500}) for _ in range(2)]
    for row in rows:
        row["message"]["id"] = "m"
    assert [s["tokens"] for s in claude_steps(write(tmp_path / "a.jsonl", rows))["steps"]] == [None, 500]


def test_long_feed_says_it_is_cut_and_still_finds_the_request(tmp_path):
    blank = say({"type": "thinking", "thinking": ""})
    talk = [say(text(str(i))) for i in range(MAX_STEPS)]
    whole = claude_steps(write(tmp_path / "a.jsonl", [row for t in talk for row in (blank, t)]))
    assert not whole["more"] and whole["task"] is None and len(whole["steps"]) == 2 * MAX_STEPS
    cut = claude_steps(write(tmp_path / "b.jsonl", [hear("Fix it"), say(text("first")), *talk]))
    assert cut["more"] and cut["task"] == "Fix it" and len(cut["steps"]) == MAX_STEPS


def test_line_limit_says_it_is_cut(tmp_path, monkeypatch):
    monkeypatch.setattr(brain_module, "MAX_LINES", 2)
    brain = claude_steps(write(tmp_path / "a.jsonl", [hear("a"), hear("b"), hear("c")]))
    assert brain["more"] and len(brain["steps"]) == 2


def test_long_failure_keeps_its_reason_and_true_line_count(tmp_path):
    output = "row\n" * 5000 + "ValueError: bad date"
    rows = [say(BASH), hear([{"type": "tool_result", "tool_use_id": "1", "content": output, "is_error": True}])]
    step = claude_steps(write(tmp_path / "a.jsonl", rows))["steps"][0]
    assert step["reason"].endswith("ValueError: bad date") and step["result_lines"] == 5001
    assert step["id"] == "1"


@pytest.mark.parametrize(
    "name,args,shown",
    [
        ("Read", {"file_path": "a.py"}, "a.py"),
        ("Read", {"file_path": "a.py", "offset": 40, "limit": 80}, "a.py, lines 40 to 119"),
        ("Read", {"file_path": "a.py", "offset": 40}, "a.py, from line 40"),
        ("Grep", {"pattern": "days", "path": "src"}, "days\nin src"),
        ("Agent", {"prompt": "Look", "description": "x"}, "Look"),
        ("WebFetch", {"url": "http://example.test", "prompt": "x"}, "http://example.test"),
        ("Other", {"a": 1}, "a: 1"),
    ],
)
def test_tool_input_reads_plainly(name, args, shown):
    assert tool_input(name, args) == shown


def test_edit_keeps_before_and_after_apart(tmp_path):
    args = {"file_path": "a.py", "old_string": "4", "new_string": "5", "replace_all": True}
    step = claude_steps(write(tmp_path / "a.jsonl", [say(BASH | {"name": "Edit", "input": args})]))["steps"][0]
    assert (step["text"], step["before"], step["after"], step["every"]) == ("a.py", "4", "5", True)


def item(kind, **payload):
    return {"type": "response_item", "payload": {"type": kind} | payload}


def codex_said(*content, kinds=("user.text",)):
    meta = {"content_item_kinds": list(kinds)} if kinds else None
    return item("message", role="user", content=list(content), internal_chat_message_metadata_passthrough=meta)


def typed(value):
    return {"type": "input_text", "text": value}


def test_codex_told(tmp_path):
    tag, answers = "send_user_message_question_reply", '[{"question":"Which?","answer":"Red"}]'
    reply = f"<{tag}>\n{answers}\n</{tag}>"
    rows = [
        codex_said(typed("<environment_context>"), kinds=("environments.environment_context",)),
        codex_said(typed("<environment_context>"), kinds=None),
        codex_said(typed("<image name=a>"), {"type": "input_image"}, typed("</image>"), typed("Fix this")),
        codex_said(typed("<b>Bold</b>")),
        codex_said(typed(reply)),
        item("agent_message", author="/root", content=[typed("head"), {"type": "encrypted_content"}]),
        item("agent_message", author="/root", content=[typed("Hello")]),
    ]
    assert kinds(codex_steps(write(tmp_path / "a.jsonl", rows))["steps"]) == [
        ("told", "[picture]\nFix this"),
        ("told", "<b>Bold</b>"),
        ("told", "Which?\nRed"),
        ("note", "Got a message from /root, contents private"),
        ("note", "Got a message from /root:\nHello"),
    ]


@pytest.mark.parametrize(
    "output,over,outcome,failed",
    [
        ("Script failed\nboom", True, "failed", True),
        ("aborted by user", True, "failed", True),
        ("Script running with cell 4", True, "moved to the background", False),
        ("It said Script failed", True, None, False),
        ("All good", True, None, False),
        (None, True, "never finished", True),
        (None, False, "still going", False),
    ],
)
def test_codex_outcomes(tmp_path, output, over, outcome, failed):
    rows = [item("custom_tool_call", name="exec", call_id="1", input="run()")]
    if output is not None:
        rows.append(item("custom_tool_call_output", call_id="1", output=[typed(output)]))
    if over:
        rows.append({"type": "event_msg", "payload": {"type": "task_complete"}})
    step = codex_steps(write(tmp_path / "a.jsonl", rows))["steps"][0]
    assert (step["title"], step["outcome"], step["failed"]) == ("Running a script", outcome, failed)


def test_codex_json_arguments_read_as_lines(tmp_path):
    rows = [
        item("function_call", name="wait", call_id=str(i), arguments=a) for i, a in enumerate(('{"cell": 4}', "{bad"))
    ]
    assert [s["text"] for s in codex_steps(write(tmp_path / "a.jsonl", rows))["steps"]] == ["cell: 4", "{bad"]


@pytest.fixture
def opencode_db(tmp_path):
    def make(*messages):
        path = tmp_path / "opencode.db"
        db = sqlite3.connect(path)
        db.execute("create table session_v2 (id, parent_id, time_busy, time_idle)")
        db.execute("create table session_part (message_id, ordinal, data)")
        db.execute("create table session_message (id, session_id, type, seq, time_created, data)")
        for n, (kind, data) in enumerate(messages):
            db.execute("insert into session_message values (?, 's', ?, ?, 1, ?)", (f"m{n}", kind, n, json.dumps(data)))
        db.commit()
        db.close()
        return path

    return make


def test_opencode_failures_are_visible(opencode_db):
    def tool(id, name, input, **state):
        return {"type": "tool", "id": id, "name": name, "state": {"input": input} | state}

    shell = tool(
        "1", "shell", {"command": "x"}, status="completed", metadata={"exit": 1}, content=[text("no such file")]
    )
    fine = tool("2", "read", {"filePath": "D:/a.py"}, status="completed", metadata={"exit": 0}, content=[text("ok")])
    broken = tool("3", "edit", {"path": "D:/a.py", "oldString": "4"}, status="error", error={"message": "no match"})
    path = opencode_db(
        ("user", {"text": "Do it"}),
        ("assistant", {"content": [shell, fine, broken]}),
        ("assistant", {"error": {"type": "provider.quota", "message": "Out of credit"}}),
    )
    brain = opencode_steps(path, "s")
    told, one, two, three, stopped = brain["steps"]
    assert (one["failed"], two["failed"], three["failed"]) == (True, False, True)
    assert (two["title"], two["text"]) == ("Reading a.py", "D:/a.py")
    assert (three["result"], three["before"]) == ("no match", "4")
    assert stopped["text"] == "Stopped: Out of credit" and brain["task"] == told["text"]


def test_opencode_without_a_session_is_empty(opencode_db):
    assert opencode_steps(opencode_db(), None)["steps"] == []


def test_forked_subagent_is_read_from_its_own_session(tmp_path):
    base = tmp_path / ".claude/projects/p"
    for sid in ("one", "two"):
        write(base / sid / "subagents/agent-x.jsonl", [hear(f"Orders for {sid}"), say(text("Ok"))])
    brain = read_brain(tmp_path, {"id": "claude-sub:x", "parent": "claude:two:1"})
    assert brain["task"] == "Orders for two" and "assignment" not in brain


def test_orders_are_kept_when_the_start_is_cut(tmp_path, monkeypatch):
    monkeypatch.setattr(brain_module, "MAX_STEPS", 2)
    rows = [hear("Orders"), *[say(text(str(i))) for i in range(5)], hear("Later")]
    write(tmp_path / ".claude/projects/p/s/subagents/agent-x.jsonl", rows)
    brain = read_brain(tmp_path, {"id": "claude-sub:x", "parent": "claude:s:1"})
    assert brain["more"] and brain["assignment"] == brain["task"] == "Orders"


def test_unfinished_only_line_is_an_empty_brain(tmp_path):
    path = tmp_path / ".claude/projects/p/s/subagents/agent-x.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text('{"type": "us')
    assert read_brain(tmp_path, {"id": "claude-sub:x", "parent": "claude:s:1"})["steps"] == []


def test_agents_with_no_conversation_yet_are_empty_not_closed(tmp_path):
    for worker in ({"id": "claude:none:1", "transcript": False}, {"id": "codex-pid:4"}):
        assert read_brain(tmp_path, worker)["steps"] == []


def test_a_step_knows_when_it_ended(tmp_path, opencode_db):
    rows = [
        say(BASH) | {"timestamp": "began"},
        hear([{"type": "tool_result", "tool_use_id": "1", "content": "ok"}], timestamp="ended"),
        say(BASH | {"id": "2"}),
    ]
    one, two = claude_steps(write(tmp_path / "a.jsonl", rows))["steps"]
    assert (one["at"], one["ended"], two["ended"]) == ("began", "ended", None)
    rows = [
        item("function_call", name="exec", call_id="1", arguments="{}") | {"timestamp": "began"},
        item("function_call_output", call_id="1", output="ok") | {"timestamp": "ended"},
    ]
    step = codex_steps(write(tmp_path / "b.jsonl", rows))["steps"][0]
    assert (step["at"], step["ended"]) == ("began", "ended")
    tool = {"type": "tool", "id": "1", "name": "read", "time": {"created": 5, "ran": 6, "completed": 9}, "state": {}}
    step = opencode_steps(opencode_db(("assistant", {"content": [tool]})), "s")["steps"][0]
    assert (step["at"], step["ended"]) == (5, 9)


def slash(name, args=""):
    return hear(
        f"<command-message>x</command-message>\n<command-name>{name}</command-name>\n<command-args>{args}</command-args>"
    )


@pytest.mark.parametrize(
    "later,task",
    [
        ([slash("/review", "the cart"), say(text("Reviewing"))], "/review the cart"),
        ([slash("/review", "the cart")], "Old request"),
        ([slash("/model"), say(text("Still on it"))], "Old request"),
        ([slash("/custom"), hear("<local-command-stdout>ok</local-command-stdout>"), say(text("Hm"))], "Old request"),
        ([slash("/review"), say(text("Reviewing")), hear("New request")], "New request"),
    ],
)
def test_a_command_that_starts_work_is_the_request(tmp_path, later, task):
    rows = [hear("Old request"), say(text("Done")), *later]
    assert claude_steps(write(tmp_path / "a.jsonl", rows))["task"] == task


def test_the_same_words_sent_again_while_busy_show_twice(tmp_path):
    queued = {"type": "attachment", "attachment": {"type": "queued_command", "prompt": "Continue"}}
    steps = claude_steps(write(tmp_path / "a.jsonl", [hear("Continue"), say(text("Working")), queued]))["steps"]
    assert [s["text"] for s in steps] == ["Continue", "Working", "Continue"]


@pytest.mark.parametrize(
    "name,args",
    [
        ("Read", {"file_path": "a.py", "offset": "40", "limit": "80"}),
        ("Read", {"file_path": 4}),
        ("Bash", {"command": ["ls"], "description": 4}),
        ("Edit", {"file_path": None, "old_string": 4}),
        ("Grep", {"pattern": "x", "path": 4}),
        ("Agent", {"description": [1]}),
        ("Bash", ["ls"]),
    ],
)
def test_odd_tool_input_does_not_break_the_brain(tmp_path, name, args):
    rows = [say(BASH | {"name": name, "input": args})]
    assert claude_steps(write(tmp_path / "a.jsonl", rows))["steps"][0]["text"]


def test_orders_survive_a_write_cut_inside_a_character(tmp_path):
    path = write(tmp_path / ".claude/projects/p/s/subagents/agent-x.jsonl", [hear("Orders")])
    path.write_bytes(path.read_bytes() + '{"type": "é'.encode()[:-1])
    assert read_brain(tmp_path, {"id": "claude-sub:x", "parent": "claude:s:1"})["task"] == "Orders"


@pytest.mark.parametrize(
    "result, outcome",
    [
        ("The user doesn't want to proceed with this tool use. The tool use was rejected", "stopped"),
        ("[Tool call skipped: your task was stopped before this call ran", "stopped"),
        ("[Tool call not completed: your task was stopped.", "stopped"),
        ("[Tool call interrupted: the session ended before this call's result", "stopped"),
        ("<tool_use_error>Cancelled: parallel tool call Bash errored</tool_use_error>", "stopped"),
        ("Exit code 1\nThe build was cancelled", "failed"),
        ("Cancelled: 3 orders", "failed"),
    ],
)
def test_a_call_that_was_called_off_did_not_fail(tmp_path, result, outcome):
    rows = [say(BASH), hear([{"type": "tool_result", "tool_use_id": "1", "content": result, "is_error": True}])]
    [step] = claude_steps(write(tmp_path / "a.jsonl", rows))["steps"]
    assert (step["outcome"], step["failed"], "reason" in step) == (outcome, outcome == "failed", outcome == "failed")


def test_a_result_that_only_quotes_a_refusal_is_an_ordinary_one(tmp_path):
    words = "The user doesn't want to pay twice"
    rows = [say(BASH), hear([{"type": "tool_result", "tool_use_id": "1", "content": words}])]
    [step] = claude_steps(write(tmp_path / "a.jsonl", rows))["steps"]
    assert (step["outcome"], step["failed"]) == (None, False)


def test_a_codex_call_that_never_ran_did_not_fail(tmp_path):
    rows = [
        item("custom_tool_call", name="exec", call_id="1", input="run()"),
        item("custom_tool_call_output", call_id="1", output="aborted before dispatch"),
    ]
    [step] = codex_steps(write(tmp_path / "a.jsonl", rows))["steps"]
    assert (step["outcome"], step["failed"]) == ("stopped", False)


def test_opencode_copies_from_another_computer(tmp_path):
    rows = [{"id": str(n), "type": kind, "data": {"n": n}} for n, kind in enumerate(("user", "assistant", "user"))]
    file = tmp_path / "s.json"
    file.write_text(json.dumps(rows), encoding="utf-8")
    assert [d["n"] for _, d in opencode_messages(file, "s", 1)] == [0]
    assert [d["n"] for _, d in opencode_messages(file, "s", 9, "user")] == [0, 2]
    file.write_text("[{", encoding="utf-8")
    with pytest.raises(ValueError):
        opencode_messages(file, "s", 9)


def test_an_opencode_session_without_messages_is_empty(opencode_db):
    assert opencode_messages(opencode_db(("user", {"text": "Hi"})), "unknown", 9) == []
