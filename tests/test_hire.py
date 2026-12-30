import json
import os
import re
import sys
from types import SimpleNamespace

import psutil
import pytest

from bullpen import hire as h


@pytest.fixture
def tools(tmp_path, monkeypatch):
    script = tmp_path / "node_modules/@openai/codex/bin/codex.js"
    exe = tmp_path / "node_modules/opencode-ai/bin/opencode.exe"
    for f in (script, exe):
        f.parent.mkdir(parents=True)
        f.touch()
    found = {"claude": r"C:\x\claude.exe", "node.exe": r"C:\x\node.exe"}
    found |= {k: str(tmp_path / f"{k}.CMD") for k in ("codex", "opencode")}
    monkeypatch.setattr(h.shutil, "which", found.get)
    return found


def start(folder, kind="claude", count=1, task=None, projects=None):
    ran = []
    projects = {folder} if projects is None else projects
    h.hire(kind, count, folder, projects, task, lambda argv, cwd, _: ran.append((argv, cwd)) or h.Opened(len(ran), 0.0))
    return ran


def test_as_many_as_asked_start_in_the_project_with_the_task(tools, tmp_path):
    task = 'fix "it" & calc.exe %PATH% --yolo'
    assert (
        start(tmp_path, "claude", 2, task)
        == [([tools["claude"], "--permission-mode", "manual", "--", task], tmp_path)] * 2
    )
    [(codex, _)] = start(tmp_path, "codex", task=task)
    assert codex[0] == tools["node.exe"] and codex[-2:] == ["--", task]
    [(opencode, _)] = start(tmp_path, "opencode", task=task)
    assert opencode[0].endswith("opencode.exe") and opencode[1:] == [f"--prompt={task}"]


def test_no_task_only_opens_it(tools, tmp_path):
    assert start(tmp_path)[0][0] == [tools["claude"], "--permission-mode", "manual"]


def test_nothing_goes_through_a_command_script(tools, tmp_path):
    (tmp_path / "node_modules/@openai/codex/bin/codex.js").unlink()
    with pytest.raises(h.CannotStart):
        start(tmp_path, "codex")


@pytest.mark.parametrize("bad", [{"kind": "cmd"}, {"count": 0}, {"count": 5}, {"count": True}, {"projects": set()}])
def test_anything_else_starts_nobody(tools, tmp_path, bad):
    with pytest.raises(h.CannotStart):
        start(tmp_path, **bad)


@pytest.mark.parametrize("task", ["!del x", " /clear", "a\0b", "x" * 9000])
def test_a_task_is_words_not_a_command(tools, tmp_path, task):
    with pytest.raises(h.CannotStart):
        start(tmp_path, task=task)


def test_a_new_agent_does_not_take_itself_for_a_child(monkeypatch):
    path = os.pathsep.join([os.path.join(sys.prefix, "Scripts"), r"C:\Windows"])
    own = {"CLAUDECODE": "1", "claude_code_session_id": "x", "AI_AGENT": "x", "VIRTUAL_ENV": "x", "Path": path}
    kept = {"CLAUDE_CONFIG_DIR": "c", "ANTHROPIC_BASE_URL": "u", "TEMP": "t"}
    assert h.environment(own | kept, "claude") == kept | {"Path": r"C:\Windows"}


def test_a_start_that_fails_halfway_says_how_many_run(tools, tmp_path):
    calls = []

    def once(argv, cwd, kind):
        calls.append(1)
        if len(calls) > 1:
            raise OSError(5, "Access is denied")
        return h.Opened(1, 0.0)

    with pytest.raises(h.CannotStart, match="1 of 3"):
        h.hire("claude", 3, tmp_path, {tmp_path}, None, once)


LOOSE = re.compile(r"bypass|dangerously|--yolo|--auto|approve-for-me|never|danger-full-access|allow", re.I)


@pytest.mark.parametrize("kind", h.NAMES)
def test_every_start_says_that_it_has_to_ask(tools, tmp_path, kind):
    [(argv, _)] = start(tmp_path, kind, task="Fix the docs")
    env = h.environment({"OPENCODE_PERMISSION": '{"*":"allow"}', "TEMP": "t"}, kind)
    assert not any(LOOSE.search(part) for part in [*argv, *env, *env.values()])
    careful = {"claude": "--permission-mode manual", "codex": "--ask-for-approval on-request --sandbox workspace-write"}
    assert careful.get(kind, "") in " ".join(argv)
    if kind == "opencode":
        assert set(json.loads(env["OPENCODE_PERMISSION"]).values()) == {"ask"}


def test_a_team_member_gets_a_name_and_a_session_of_its_own(tools):
    argv = h.command("claude", "Go", "Page", "0-1")
    assert argv[1:] == ["--permission-mode", "manual", "--name", "Page", "--session-id", "0-1", "--", "Go"]
    assert "Page" not in h.command("codex", "Go", "Page", "0-1")


def test_the_provider_the_user_chose_goes_along(monkeypatch):
    own = {"CLAUDE_CODE_USE_BEDROCK": "1", "CLAUDE_CODE_USE_VERTEX": "1", "CLAUDE_CODE_OAUTH_TOKEN": "of the parent"}
    assert h.environment(own, "claude").keys() == {"CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX"}


def windows(monkeypatch, gone_after):
    pids = iter(range(1, 9))
    monkeypatch.setattr(h.subprocess, "Popen", lambda *a, **k: SimpleNamespace(pid=next(pids)))

    def process(pid):
        if pid > gone_after:
            raise psutil.NoSuchProcess(pid)
        return SimpleNamespace(create_time=lambda: 5.0)

    monkeypatch.setattr(h.psutil, "Process", process)


def test_a_window_that_closes_at_once_is_told_with_those_that_run(tools, tmp_path, monkeypatch):
    windows(monkeypatch, gone_after=1)
    with pytest.raises(h.CannotStart, match="1 of 3 started.*it closed again at once") as e:
        h.hire("claude", 3, tmp_path, {tmp_path})
    assert e.value.started == (1,)


def test_a_window_is_known_by_its_pid_and_start(tmp_path, monkeypatch):
    windows(monkeypatch, gone_after=9)
    assert h.open_window(["x"], tmp_path, "claude") == h.Opened(1, 5.0)


def test_a_program_that_is_missing_is_named(tools, tmp_path):
    del tools["claude"]
    with pytest.raises(h.CannotStart, match="Claude Code is not installed"):
        start(tmp_path)
