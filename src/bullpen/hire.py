"""Starts new main agents, each in a window of its own, exactly as if the user had opened it.

Only what the user typed may lead here. Nothing is approved in advance: a new agent asks for permission in its
own window like any other, and stays open when Bullpen closes. That is said on every command line, because the
user's own settings may allow everything.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import psutil

MOST_AT_ONCE = 4
LONGEST_TASK = 8000
NAMES = {"claude": "Claude Code", "codex": "Codex", "opencode": "OpenCode"}
# Left behind by the program that started Bullpen. With them a new agent would think it is that program's child.
INHERITED = re.compile(r"(CLAUDE|CODEX|OPENCODE)|(AI_AGENT|VIRTUAL_ENV|UV|UV_RUN_RECURSION_DEPTH)$", re.I)
SETTINGS = {
    "CLAUDE_CONFIG_DIR",
    "CLAUDE_CODE_GIT_BASH_PATH",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
    "CODEX_HOME",
    "OPENCODE_CONFIG",
    "OPENCODE_CONFIG_DIR",
}


CAREFUL = {
    "claude": ["--permission-mode", "manual"],
    "codex": ["--ask-for-approval", "on-request", "--sandbox", "workspace-write"],
    "opencode": [],
}
# OpenCode has no switch for this and allows everything unless it is told otherwise.
OPENCODE_ASKS = json.dumps({what: "ask" for what in ("edit", "bash", "webfetch", "external_directory")})


@dataclass(frozen=True)
class Opened:
    """created is when Windows started it. With the pid it names one process for good, as pids are used again."""

    pid: int
    created: float


class CannotStart(Exception):
    """The message tells the user why nobody, or not everybody, was started. started are those that run."""

    def __init__(self, message: str, started: tuple[int, ...] = ()):
        super().__init__(message)
        self.started = started


def program(kind: str) -> list[str]:
    """The program itself. The .cmd files of npm run through cmd.exe, which would obey signs in the task."""
    found = shutil.which(kind)
    if not found:
        raise CannotStart(f"{NAMES[kind]} is not installed on this PC.")
    if not found.lower().endswith((".cmd", ".bat")):
        return [found]
    modules = Path(found).parent / "node_modules"
    if kind == "codex":
        script, node = modules / "@openai/codex/bin/codex.js", shutil.which("node.exe")
        if script.is_file() and node:
            return [node, str(script)]
    if kind == "opencode" and (exe := modules / "opencode-ai/bin/opencode.exe").is_file():
        return [str(exe)]
    raise CannotStart(f"Bullpen cannot find the program behind {found}.")


def command(kind: str, task: str | None, name: str | None = None, session: str | None = None) -> list[str]:
    """name and session are for Claude Code only, and show in the office."""
    argv = [*program(kind), *CAREFUL[kind]]
    if kind == "claude":
        argv += [*(["--name", name] if name else []), *(["--session-id", session] if session else [])]
    if task:
        argv += [f"--prompt={task}"] if kind == "opencode" else ["--", task]
    return argv


def environment(own: dict[str, str], kind: str) -> dict[str, str]:
    env = {k: v for k, v in own.items() if k.upper() in SETTINGS or not INHERITED.match(k)}
    here = os.path.normcase(sys.prefix)
    for k in [k for k in env if k.upper() == "PATH"]:
        env[k] = os.pathsep.join(p for p in env[k].split(os.pathsep) if not os.path.normcase(p).startswith(here))
    if kind == "opencode":
        env["OPENCODE_PERMISSION"] = OPENCODE_ASKS
    return env


def open_window(argv: list[str], folder: Path, kind: str) -> Opened:
    flags = subprocess.CREATE_NEW_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP
    started = subprocess.Popen(argv, cwd=folder, env=environment(dict(os.environ), kind), creationflags=flags)
    try:
        # Windows keeps the pid for this process as long as `started` is there.
        return Opened(started.pid, psutil.Process(started.pid).create_time())
    except psutil.NoSuchProcess as e:
        raise OSError(0, "it closed again at once", None) from e


def hire(
    kind: str,
    count: int,
    folder: Path,
    projects: set[Path],
    task: str | None = None,
    start: Callable[[list[str], Path, str], Opened] = open_window,
) -> list[int]:
    """Starts `count` agents of one kind in a project folder and returns their process ids."""
    if kind not in NAMES:
        raise CannotStart(f"Bullpen can start {', '.join(NAMES.values())}, nothing else.")
    if type(count) is not int or not 1 <= count <= MOST_AT_ONCE:
        raise CannotStart(f"Bullpen starts 1 to {MOST_AT_ONCE} agents at a time.")
    if folder not in projects or not folder.is_dir():
        raise CannotStart("Which project should they work in? It has to be one of your project folders.")
    task = (task or "").strip()
    if len(task) > LONGEST_TASK or "\0" in task:
        raise CannotStart("That task is too long to hand over.")
    if task.startswith(("!", "/")):
        raise CannotStart("Type the task as a sentence. A new agent would run this one as a command.")
    argv, started = command(kind, task), []
    for _ in range(count):
        try:
            started.append(start(argv, folder, kind).pid)
        except OSError as e:
            said = f"{len(started)} of {count} started, then Windows refused: {e.strerror}"
            raise CannotStart(said, tuple(started)) from e
    return started
