import json

import pytest

from bullpen.brain import MAX_TEXT, action
from bullpen.moods import Moods, latest, mood


def ran(command, result, failed=False, tool="Bash"):
    return action("1", None, tool, "x", {"command": command}, result, failed)


@pytest.mark.parametrize(
    "command, result",
    [
        ("uv run pytest -q", "366 passed in 56s"),
        ("cd app && npm test", "Tests: 12 passed, 12 total"),
        ('node --test "tests/*.mjs"', "# tests 4\n# pass 4\n# fail 0"),
        ("node --test", "\u2139 pass 4\n\u2139 fail 0"),
        ("cargo test", "test result: ok. 3 passed; 0 failed"),
        ("go test ./...", "ok  \texample/shop\t0.01s"),
        ("pytest --color=yes", "\x1b[32m\x1b[1m5 passed\x1b[0m\x1b[32m in 0.1s\x1b[0m"),
        ("FOO=1 timeout 60 uv run --with x python -X utf8 -m pytest -k 'a; b' 2>&1 | tail -3", "5 passed"),
        ('cd "C:/my shop" && "C:/my shop/.venv/Scripts/python.exe" -m pytest', "5 passed"),
        ("$env:CI='1'; & 'C:/x/pytest.exe' -q", "5 passed"),
        ("npm --prefix app run test:unit", "Tests: 5 passed, 5 total"),
        ("npx vitest run", "5 passed"),
        ("./gradlew clean test", "BUILD SUCCESSFUL"),
        ("cat > a.py <<'EOF'\nit's here\nEOF\npytest", "5 passed"),
    ],
)
def test_passing_tests(command, result):
    assert mood(ran(command, result)) == "pass"


@pytest.mark.parametrize(
    "command, result",
    [
        ("pytest | tail -1", "2 failed, 40 passed in 3s"),
        ("npm test", "Tests: 1 failed, 11 passed"),
        ("node --test", "# pass 4\n# fail 1"),
        ("python -m unittest", "Ran 3 tests\nFAILED (failures=1)"),
        ("go test ./...", "FAIL\texample/shop"),
        ("npx vitest run", "Tests  \x1b[1m\x1b[31m1 failed\x1b[39m\x1b[22m | 4 passed (5)"),
        ("pytest --color=yes | tail -1", "\x1b[31m\x1b[1m1 failed\x1b[0m, \x1b[32m4 passed\x1b[0m"),
    ],
)
def test_a_green_exit_does_not_hide_failing_tests(command, result):
    assert mood(ran(command, result)) == "fail"


@pytest.mark.parametrize(
    "step",
    [
        ran("ls", "3 passed"),
        ran("pytest", ""),
        ran("pytest", "no tests ran in 0.01s"),
        ran("cat test_a.py", "assert 1"),
        ran("pytest", "3 passed\n" + "x" * MAX_TEXT),
        ran("pytest", "3 passed", tool="Read"),
        ran("pytest", None),
        ran("git commit -m 'Fix pytest run'", "[main 1a2b3c] Tests: 12 passed"),
        ran("git commit -m \"$(cat <<'EOF'\npytest now runs\npytest -q\nEOF\n)\"", "[main 1a2b3c] 12 passed"),
        ran("git log --oneline | grep pytest", "a1b2 pytest: 423 passed"),
        ran("cat notes-pytest.md; grep -n pytest README.md", "README.md:3: 423 passed last week"),
        ran("pip install pytest", "ok  installed"),
        ran("uv add pytest && uv run ruff check", "5 passed"),
        ran("python tools/report.py pytest", "5 passed"),
        ran("echo 'a && pytest'", "5 passed"),
        ran("npm install jest", "5 passed"),
    ],
)
def test_nothing_is_made_up(step):
    assert mood(step) is None


@pytest.mark.parametrize(
    "args, felt",
    [
        ({"cmd": "pytest -q", "workdir": "C:/shop"}, "pass"),
        ({"command": ["bash", "-lc", "cd shop && pytest"]}, "pass"),
        ('const r = await tools.exec_command({cmd: "cd shop\\npytest -q"});', "pass"),
        ({"cmd": "git log --grep pytest"}, None),
        ('text("pytest")', None),
    ],
)
def test_codex_runs_its_commands_from_inside_something_else(args, felt):
    assert mood(action("1", None, "exec_command", "x", args, "5 passed")) == felt


def test_any_failed_step_counts():
    assert mood(ran("ls nowhere", "No such file", True)) == "fail"


def test_only_the_newest_finished_step_counts():
    old, good, running = ran("ls x", "no", True), ran("ls", "a"), ran("pytest", None)
    assert latest([running, old]) == {"id": "1", "mood": "fail"}
    assert latest([running, good, old]) is None
    assert latest([]) is None


def test_moods_are_read_from_subagents_only_and_again_when_they_change(tmp_path):
    path = tmp_path / "agent-a.jsonl"

    def write(result):
        call = {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "pytest -q"}}
        back = {"type": "tool_result", "tool_use_id": "t1", "content": result}
        rows = [{"type": "assistant", "message": {"content": [call]}}, {"type": "user", "message": {"content": [back]}}]
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    def seen():
        sub, lead = {"id": "claude-sub:a", "parent": "claude:l:1"}, {"id": "claude:l:1"}
        moods.mark([sub, lead], {"claude-sub:a": path, "claude:l:1": path})
        assert "step" not in lead
        return sub.get("step")

    moods = Moods()
    write("3 passed")
    assert seen() == seen() == {"id": "t1", "mood": "pass"}
    write("1 failed, 3 passed")
    assert seen() == {"id": "t1", "mood": "fail"}
    path.write_text("nonsense\nmore nonsense\n")
    assert seen() is None
    path.unlink()
    assert seen() is None
