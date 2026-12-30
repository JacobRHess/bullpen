import json
import os
import re
import sqlite3
import time
from pathlib import Path

import pytest

from bullpen.brain import MAX_TEXT, action, claude_steps
from bullpen.thoughts import FRESH_STEPS, MAX_WORDS, Thoughts, doing, glance, sort_of, sorted_steps, unmarked, words_of

AT = "2026-01-05T09:00:00Z"


def write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def say(*blocks, **message):
    return {"type": "assistant", "timestamp": AT, "message": {"content": list(blocks)} | message}


def text(value):
    return {"type": "text", "text": value}


def thinking(value):
    return {"type": "thinking", "thinking": value}


def call(id, name, **args):
    return {"type": "tool_use", "id": id, "name": name, "input": args}


def back(id, content="ok", failed=False):
    result = {"type": "tool_result", "tool_use_id": id, "content": content, "is_error": failed}
    return {"type": "user", "timestamp": AT, "message": {"content": [result]}}


def told(value):
    return {"type": "user", "timestamp": AT, "message": {"content": value}}


def worker(state="working", activity="Thinking", **more):
    return {"id": "claude:a:1", "name": "Shop", "state": state, "activity": activity} | more


def nobody(id):
    raise AssertionError("only helpers are asked for in the crew")


@pytest.fixture
def think(tmp_path):
    def run(rows, **more):
        w = worker(**more)
        fault = Thoughts(tmp_path).add([w], {w["id"]: write(tmp_path / "a.jsonl", rows)}, nobody)
        assert fault is None
        return w.get("thought")

    return run


def test_the_latest_thought_wins_and_the_picture_is_the_current_step(think):
    rows = [
        told("Fix it"),
        say(text("I will look around first.")),
        say(thinking("The total is worked out twice.")),
        say(call("1", "Read", file_path="C:\\shop\\total.js")),
    ]
    got = think(rows, activity="Reading total.js")
    assert (got["by"], got["text"]) == ("thought", "The total is worked out twice.")
    assert (got["kind"], got["now"], got["at"]) == ("read", "Reading total.js", AT)


def test_a_private_thought_is_never_filled_in(think):
    assert think([told("Fix it"), say(thinking(""))]) == {
        "kind": "think",
        "by": "does",
        "text": "Thinking",
        "now": None,
        "at": None,
    }


def test_words_about_an_earlier_request_do_not_count(think):
    rows = [say(text("All done with the old thing.")), told("Now the other one")]
    assert think(rows)["text"] == "Thinking"
    assert think(rows, state="idle", activity=None) is None


def test_after_many_steps_the_current_step_is_shown_instead(think):
    rows = [told("Go"), say(text("I will read a few files."))]
    for i in range(FRESH_STEPS):
        assert think(rows)["by"] == "said"
        rows += [say(call(str(i), "Read", file_path=f"f{i}.py")), back(str(i))]
    got = think(rows)
    assert (got["by"], got["text"]) == ("does", f"Reading f{FRESH_STEPS - 1}.py")


def test_failures_and_finds_show(think):
    rows = [told("Go"), say(call("1", "Bash", command="pytest", description="Run the tests"))]
    assert think(rows, activity="Run the tests")["kind"] == "test"
    got = think(rows + [back("1", "1 failed", failed=True)])
    assert (got["kind"], got["text"]) == ("failed", "Run the tests, failed")
    looked = [told("Go"), say(call("1", "Grep", pattern="roundPrice"))]
    assert think(looked)["text"] == "Searching files: roundPrice"
    assert think(looked + [back("1", "a.js:14")])["kind"] == "found"
    assert think(looked + [back("1", "No files found")])["kind"] == "search"


def test_waiting_for_the_user_comes_before_its_words(think):
    rows = [
        told("Go"),
        say(text("I need to delete these.")),
        say(call("1", "Bash", command="rm x", description="Tidy")),
    ]
    got = think(rows, state="waiting", activity="Permission prompt")
    assert (got["kind"], got["text"], got["now"]) == ("ask", "Permission prompt", "Tidy")


def test_one_whose_turn_is_over_waits(think):
    rows = [told("Go"), say(text("They are out."), stop_reason="end_turn")]
    got = think(rows, activity="Waiting for its subagents", still=True)
    assert (got["kind"], got["text"], got["now"]) == ("wait", "They are out.", "Waiting for its subagents")


def test_an_idle_one_keeps_its_last_words_only(think):
    rows = [told("Go"), say(call("1", "Read", file_path="a")), back("1"), say(text("That is finished."))]
    got = think(rows, state="idle", activity=None)
    assert (got["kind"], got["by"], got["text"], got["now"]) == ("say", "said", "That is finished.", None)


def test_secrets_are_hidden_before_anything_is_cut():
    key = "sk-ant-" + "a1B2" * 10
    for at in range(MAX_WORDS - 60, MAX_WORDS + 5):
        assert "a1B2a1B2" not in words_of("x" * at + " " + key)
    step = action("1", AT, "Bash", "Running a command", {"command": f"curl -H 'Authorization: Bearer {key}' u"}, None)
    assert doing(step).startswith("Running a command: curl") and "a1B2" not in doing(step)


def test_words_are_one_plain_line():
    passage = (
        "## Plan\n\n- **Fix** `total.js`, see [notes](http://x/y)\n\n```js\nsecret()\n```\n| a | b |\n\u202eok\x07"
    )
    assert words_of(passage) == "Plan Fix total.js, see notes ok"
    long = words_of("word " * 500)
    assert len(long) <= MAX_WORDS and long.endswith("word...")
    assert words_of("```\nonly code\n```") == ""


@pytest.mark.parametrize(
    ("words", "sort"),
    [
        ("Found it. The rate is rounded twice.", "found"),
        ("I've found the bug", "found"),
        ("The root cause is the clock", "found"),
        ("Found nothing.", "say"),
        ("I found no bugs", "say"),
        ("I have not found it", "say"),
        ("The file was found by the search", "say"),
        ("I found that the cache is stale.", "found"),
        ("I looked around. Found the bug: a wrong sign.", "found"),
        ("The root cause is still unknown.", "say"),
        ("I do not know what the root cause is yet.", "say"),
        ("If the root cause is the cache, I will clear it.", "say"),
        ("Found zero errors.", "say"),
        ("Found 0 errors.", "say"),
        ("I found that nothing is wrong here.", "say"),
        ("Not done. Found it hard to read.", "say"),
        ("Found a file? Let me look.", "say"),
    ],
)
def test_found_is_only_what_it_says_it_found(words, sort):
    assert sort_of({"kind": "said", "text": words}) == sort


@pytest.mark.parametrize(
    ("tool", "command", "sort"),
    [
        ("Bash", "cd x && uv run pytest -q", "test"),
        ("Bash", "npm test", "test"),
        ("Bash", "npm run test:unit", "test"),
        ("Bash", "echo latest", "run"),
        ("PowerShell", "Get-Content a.txt", "read"),
        ("Bash", "cd a; rg foo", "search"),
        ("Bash", "ls | grep foo", "search"),
        ("Bash", "curl http://127.0.0.1", "web"),
        ("Bash", "git push", "run"),
        ("exec", 'await tools.exec_command({cmd: "rg --files"})', "search"),
        ("exec", "const x = 1", "run"),
        ("Write", "", "edit"),
        ("mcp__thing__do", "", "run"),
        ("Bash", "git commit -m 'run pytest later'", "run"),
        ("Bash", 'git commit -m "say \\"hi\\"; pytest"', "run"),
        ("Bash", "cat > a.py <<'E'\npytest\nE", "edit"),
        ("Bash", "cat <<E > a.py\nx\nE", "edit"),
        ("Bash", "cat > a.py <<'E'\nx\nE\npytest a.py", "test"),
        ("Bash", "sed -i s/a/b/ f", "edit"),
        ("Bash", "echo hi >> notes.txt", "edit"),
        ("Bash", "cat a.txt 2>/dev/null", "read"),
        ("Bash", "cat pytest.ini", "read"),
        ("Bash", "pip install pytest", "run"),
        ("Bash", "# pytest comes later\nls", "run"),
        ("Bash", 'bash -lc "cd x && pytest -q"', "test"),
        ("Bash", "CI=1 .venv/Scripts/python.exe -m pytest tests", "test"),
        ("Bash", "npx vitest run", "test"),
        ("Bash", 'node --test "tests/*.test.mjs"', "test"),
        ("PowerShell", "Set-Content a.txt @'\ncurl x\n'@", "edit"),
        ("exec", 'await tools.apply_patch("*** Begin Patch")', "edit"),
    ],
)
def test_each_step_gets_its_picture(tool, command, sort):
    assert sort_of({"kind": "did", "tool": tool, "text": command}) == sort


def test_a_codex_script_is_named_by_its_command_or_not_at_all():
    step = {"kind": "did", "tool": "exec", "title": "Running a script"}
    assert doing(step | {"text": 'x({"cmd":"git status"})'}) == "Running a script: git status"
    assert doing(step | {"text": "const x = 1"}) == "Running a script"


def test_codex_is_read_too(tmp_path):
    item = {"type": "response_item", "timestamp": AT}
    rows = [
        item
        | {"payload": {"type": "reasoning", "summary": [{"type": "summary_text", "text": "**Checking the clock**"}]}},
        item | {"payload": {"type": "function_call", "name": "exec", "arguments": "{}", "call_id": "1"}},
    ]
    w = worker(activity="Running a script") | {"id": "codex:t"}
    assert Thoughts(tmp_path).add([w], {"codex:t": write(tmp_path / "c.jsonl", rows)}, nobody) is None
    assert (w["thought"]["text"], w["thought"]["kind"]) == ("Checking the clock", "run")


def test_opencode_is_read_from_its_database(tmp_path):
    path = tmp_path / ".local/share/opencode/opencode.db"
    path.parent.mkdir(parents=True)
    db = sqlite3.connect(path)
    db.execute("create table session_part (message_id, ordinal, data)")
    db.execute("create table session_message (id, session_id, type, seq, time_created, data)")
    tool = {"type": "tool", "id": "1", "name": "edit", "state": {"status": "running", "input": {"path": "D:/a.py"}}}
    content = [{"type": "reasoning", "text": "The names clash."}, tool]
    db.execute(
        "insert into session_message values ('m', 's', 'assistant', 1, 1, ?)", [json.dumps({"content": content})]
    )
    db.commit()
    db.close()
    w = worker(activity="Editing a.py") | {"id": "opencode:s"}
    assert Thoughts(tmp_path).add([w], {}, nobody) is None
    assert (w["thought"]["text"], w["thought"]["kind"], w["thought"]["at"]) == ("The names clash.", "edit", 1)


def test_released_helpers_think_out_loud(tmp_path):
    steps = [{"kind": "said", "at": AT, "text": "I will start with the reader."}]
    w = worker(activity="Reading a.py") | {"id": "crew:x"}
    steps.append(action("1", AT, "Read", "Reading a.py", {"file_path": "a.py"}, None))
    assert Thoughts(tmp_path).add([w], {}, lambda id: {"steps": steps}) is None
    assert (w["thought"]["text"], w["thought"]["kind"]) == ("I will start with the reader.", "read")


def test_one_without_a_transcript_shows_what_its_tool_reports(tmp_path):
    busy = worker(activity="Generating") | {"id": "ollama:m"}
    ready, stale = worker("open", "Loaded and ready") | {"id": "ollama:n"}, worker(stale=5) | {"id": "claude:b:2"}
    assert Thoughts(tmp_path).add([busy, ready, stale], {}, nobody) is None
    assert busy["thought"]["text"] == "Generating"
    assert "thought" not in ready and "thought" not in stale


def test_a_bad_transcript_is_named_and_silences_nobody_else(tmp_path):
    bad = tmp_path / "bad.jsonl"
    bad.write_text("nonsense\n{}\n", encoding="utf-8")
    good = write(tmp_path / "good.jsonl", [say(text("Still here."))])
    a, b = worker() | {"id": "claude:a:1"}, worker() | {"id": "claude:b:2"}
    fault = Thoughts(tmp_path).add([a, b], {a["id"]: bad, b["id"]: good}, nobody)
    assert fault.startswith("Shop: JSONDecodeError")
    assert "thought" not in a and b["thought"]["text"] == "Still here."


def test_a_transcript_is_opened_again_only_after_it_changed(tmp_path, monkeypatch):
    path, reads = write(tmp_path / "a.jsonl", [say(text("One."))]), []
    real = Thoughts.read
    monkeypatch.setattr(Thoughts, "read", staticmethod(lambda *a: reads.append(1) or real(*a)))
    thoughts, w = Thoughts(tmp_path), worker()
    for _ in range(3):
        thoughts.add([w], {w["id"]: path}, nobody)
    assert len(reads) == 1
    write(path, [say(text("One.")), say(text("Two."))])
    thoughts.add([w], {w["id"]: path}, nobody)
    assert len(reads) == 2 and w["thought"]["text"] == "Two."
    thoughts.add([], {}, nobody)
    assert not thoughts.seen


def test_a_huge_transcript_is_not_read_whole(tmp_path):
    path = tmp_path / "big.jsonl"
    line = json.dumps(say(call("1", "Read", file_path="a" * 2000))) + "\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write("this would raise if it were ever reached\n")
        f.write(line * 20_000)
        f.write(json.dumps(say(text("Newest."))) + "\n")
    w, began = worker(), time.perf_counter()
    assert Thoughts(tmp_path).add([w], {w["id"]: path}, nobody) is None
    assert w["thought"]["text"] == "Newest." and time.perf_counter() - began < 1
    os.remove(path)


def test_the_brain_view_gets_a_picture_for_every_step(tmp_path):
    rows = [told("Go"), say(call("1", "Edit", file_path="a", old_string="x", new_string="y")), say(text("Done."))]
    brain = sorted_steps(claude_steps(write(tmp_path / "a.jsonl", rows)))
    assert [s["sort"] for s in brain["steps"]] == ["told", "edit", "say"]
    assert sorted_steps({"steps": None}) == {"steps": None}


def test_what_the_harness_notes_is_no_thought():
    note = {"kind": "note", "at": AT, "text": "Was interrupted"}
    assert sort_of(note) is None and glance([note]) == {}
    stopped = note | {"text": "Stopped: overloaded"}
    assert glance([stopped])["kind"] == "failed"


@pytest.mark.parametrize(
    ("tool", "args", "result", "kind"),
    [
        ("Bash", {"command": "grep -rn foo src"}, "src/a.py:3:foo", "found"),
        ("Bash", {"command": "cd shop && grep -E 'a|b' x 2>&1 | head -5"}, "a", "found"),
        ("Bash", {"command": "grep -rn foo src"}, "(Bash completed with no output)", "search"),
        ("Bash", {"command": "grep -rn foo src; echo done"}, "done", "search"),
        ("Bash", {"command": "echo looking; grep foo src"}, "looking", "search"),
        ("Bash", {"command": "grep -c foo a.py"}, "a.py:0", "search"),
        ("Grep", {"pattern": "foo"}, "Found 0 total occurrences across 0 files.", "search"),
        ("ToolSearch", {"query": "foo"}, "No matching deferred tools found", "search"),
    ],
)
def test_a_search_only_found_something_if_it_did(think, tool, args, result, kind):
    assert think([told("Go"), say(call("1", tool, **args)), back("1", result)])["kind"] == kind


def test_codex_wrapping_around_a_result_is_no_find():
    step = action("1", AT, "exec", "Running a script", 'x({cmd:"rg foo"})', "Script completed\nOutput:\n")
    assert glance([step])["kind"] == "search"


@pytest.mark.parametrize(
    "secret",
    [
        "postgres://admin:Tr0ub4dorAndThree@db.local/x",
        "AKIAABCDEFGHIJKLMNOP",
        "0123456789abcdef0123456789abcdef",
        "ghp_a1B2c3D4e5F6g7H8i9J0",
    ],
)
def test_a_secret_at_the_place_where_a_long_text_is_cut_stays_hidden(think, secret):
    before, after = "Here is the log:\n```\n", "\n```\nThen I connect with "
    for limit in (2500, MAX_TEXT):
        for seen in range(8, len(secret) + 1, 5):
            text_ = before + "x " * 4000
            text_ = text_[: limit - len(after) - seen] + after + secret + " and look." + " y" * 3000
            got = think([told("Go"), say(text(text_))])["text"]
            assert got.startswith("Here is the log: Then I connect with"), (limit, seen)
            assert not re.search("Tr0|a1B2|0123|AKIA", got), (limit, seen)
            assert "not shown" not in got


def test_a_secret_with_unseen_signs_in_it_is_hidden():
    assert words_of("Use AKIA\u200bABCDEFGHIJKLMNOP now") == "Use [hidden] now"


def test_a_long_command_is_cut_after_its_secret_is_hidden():
    step = {"kind": "did", "tool": "Bash", "title": "a" + " " * (MAX_TEXT - 10) + "AKIAABCDEFGHIJKLMNOP"}
    assert "AKIA" not in doing(step)


def test_signs_that_are_no_formatting_stay():
    for marked, plain in json.loads((Path(__file__).parent / "marks.json").read_text(encoding="utf-8")):
        assert unmarked(marked) == plain
        assert words_of(marked) == plain


@pytest.mark.parametrize(
    ("newest", "shown"),
    [
        ("```sh\nnpm run **all**\n```", "npm run **all**"),
        ("| Shop | Price |\n|---|---|\n| Pear | 3 |", "Shop Price Pear 3"),
    ],
)
def test_a_message_that_is_only_code_or_a_table_is_still_the_latest(think, newest, shown):
    got = think([told("Go"), say(text("Old words.")), say(text(newest))])
    assert (got["by"], got["text"]) == ("said", shown)


def test_odd_text_takes_no_time():
    began = time.perf_counter()
    for odd in (
        "a",
        "password ",
        "--" + "a" * 30 + " ",
        "a+",
        "pass(",
        "[",
        "`",
        "**a",
        "**a ",
        "``a`",
        "|",
        "found ",
        '"',
        "<<E ",
        "\n",
        " ",
        "$(",
        "a=b ",
        "npx ",
        "\nuv run -a ",
    ):
        long = (odd * MAX_TEXT)[:MAX_TEXT]
        words_of(long)
        sort_of({"kind": "said", "text": long})
        sort_of({"kind": "did", "tool": "Bash", "text": long})
        glance([action("1", AT, "Bash", "x", {"command": "grep " + long}, long)])
    assert time.perf_counter() - began < 5


def test_a_search_that_was_called_off_found_nothing(think):
    refused = "The user doesn't want to proceed with this tool use."
    assert think([told("Go"), say(call("1", "Grep", pattern="x")), back("1", refused, True)])["kind"] == "search"
