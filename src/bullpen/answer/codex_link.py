"""Find the open terminal that shows a Codex conversation, and queue messages to it (Windows only).

A terminal normally only displays a conversation that the shared Codex server runs, and Codex
records nowhere which terminal shows which one. Start times are not proof: /new and /resume switch a
terminal to another conversation while the server keeps the old one loaded. So the proof is the
screen itself: the conversation's name in the status line, or the request in the open prompt.
"""

import ctypes
import json
import os
import re
import sqlite3
import subprocess
from collections.abc import Callable, Iterator
from contextlib import closing
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

import psutil

from . import codex_prompts
from .console import ConsoleError, read_screen

CODEX_HOME = Path.home() / ".codex"
QUEUE_SECONDS = 30
MIN_PROOF = 12
QUEUED = re.compile(r"Queued message (\S+) for thread (\S+)\.")
PATCHED_FILE = re.compile(r"\*\*\* (?:Add|Update|Delete) File: (.+)")
FIELD = re.compile(r"^(Reason|Destination): (.*?)(?=\n\n|\n[A-Z][a-z]+: |\Z)", re.MULTILINE | re.DOTALL)
MAIN_AGENT = re.compile(r"·Main\[[^\[\]·]*\]$")
ERROR_MORE_DATA = 234


@dataclass(frozen=True)
class Terminal:
    pid: int
    created: float


@dataclass(frozen=True)
class Thread:
    id: str
    name: str
    folder: str
    rollout: Path


class QueueError(Exception):
    """may_have_queued is set when the message may be in the queue all the same."""

    def __init__(self, detail: str, may_have_queued: bool):
        super().__init__(detail)
        self.may_have_queued = may_have_queued


def find_terminal(
    thread_id: str,
    home: Path = CODEX_HOME,
    read: Callable[[int, float], list[str]] = read_screen,
) -> Terminal | None:
    """The one open terminal that shows this conversation, or None if that is not certain.

    Reads the screen of each Codex terminal in the conversation's folder. The screen must fit no
    other loaded conversation, wherever that one runs.
    """
    threads = _loaded_threads(home)
    wanted = threads.get(thread_id)
    if wanted is None:
        return None
    shown, unknown = [], False
    for terminal in _terminals(wanted.folder):
        try:
            lines = read(terminal.pid, terminal.created)
        except ConsoleError as e:
            if e.code in ("gone", "no_console"):
                continue
            raise
        prompt = codex_prompts.parse(lines)
        unknown = unknown or (prompt["kind"] == "unknown" and not prompt["request"])
        matches = [t.id for t in threads.values() if shows(t, lines)]
        if thread_id in matches:
            shown.append((terminal, matches, prompt["kind"]))
    if len(shown) != 1 or shown[0][1] != [thread_id]:
        return None
    terminal, _, kind = shown[0]
    # A request does not name its conversation, so an unreadable terminal may be the real one.
    if unknown and kind not in ("composer", "busy"):
        return None
    holders = _holders(_lock(home, thread_id))
    others = {t.pid for t in _terminals()} - {terminal.pid}
    return None if holders & others else terminal


def has_window(thread_id: str, home: Path = CODEX_HOME) -> bool:
    """Whether any Codex terminal is open in the conversation's folder, so that one of them could show it."""
    thread = _loaded_threads(home).get(thread_id)
    return thread is not None and bool(_terminals(thread.folder))


def shows(thread: Thread, lines: list[str]) -> bool:
    prompt = codex_prompts.parse(lines)
    if prompt["kind"] in ("composer", "busy"):
        status = codex_prompts.status_line(lines)
        # With the list of agents open, the name of the shown agent follows. Only the main one takes the messages.
        status = MAIN_AGENT.sub("", status or "")
        return bool(thread.name) and status.endswith("·" + "".join(thread.name.split()))
    if prompt["kind"] in ("permission", "question") or prompt["request"]:
        return _asks(_open_turn(thread.rollout)[1], prompt)
    return False


def can_queue(thread_id: str, home: Path = CODEX_HOME) -> bool:
    """False after an interrupted turn: Codex then holds queued messages back without saying so."""
    thread = _loaded_threads(home).get(thread_id)
    return thread is not None and _open_turn(thread.rollout)[0] in ("task_started", "task_complete")


def progress(thread_id: str, home: Path = CODEX_HOME) -> int:
    """How far the conversation's record goes now. Ask before queue_message, for was_read."""
    thread = _loaded_threads(home).get(thread_id)
    if thread is None:
        raise QueueError("the conversation is not loaded any more", False)
    return thread.rollout.stat().st_size


def was_read(thread_id: str, text: str, since: int, home: Path = CODEX_HOME) -> bool:
    """Whether Codex has recorded this exact text as a user message after `since`."""
    thread = _loaded_threads(home).get(thread_id)
    if thread is None:
        return False
    with open(thread.rollout, "rb") as f:
        f.seek(since)
        *lines, _unfinished = f.read().split(b"\n")
    for line in lines:
        payload = json.loads(line).get("payload") or {}
        said = payload.get("type") == "message" and payload.get("role") == "user"
        if said and text in [part.get("text") for part in payload["content"]]:
            return True
    return False


def queue_message(terminal: Terminal, thread_id: str, text: str) -> str:
    """Queue a message with the terminal's own Codex version, once, and return its queue id.

    Codex runs it when the current turn ends. Call only after find_terminal returned this terminal:
    a message to a conversation that no terminal shows runs unseen or stays in the queue.
    """
    if not text.strip():
        raise ValueError("there is no text to queue")
    try:
        process = psutil.Process(terminal.pid)
        if process.create_time() != terminal.created:
            raise QueueError(f"process {terminal.pid} is a different one now", False)
        command = [process.exe(), "queue", f"--thread={thread_id}", f"--message={text}"]
    except psutil.NoSuchProcess:
        raise QueueError(f"process {terminal.pid} has closed", False) from None
    try:
        done = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=QUEUE_SECONDS,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        raise QueueError("codex queue did not finish in time", True) from None
    except OSError as e:
        raise QueueError(f"codex queue could not be started ({type(e).__name__})", False) from e
    if done.returncode != 0:
        raise QueueError(f"codex queue ended with code {done.returncode}", False)
    match = QUEUED.search(done.stdout)
    if match is None or match[2] != thread_id:
        raise QueueError("codex queue gave an answer that is not understood", True)
    return match[1]


def is_queued(message_id: str, home: Path = CODEX_HOME) -> bool:
    """Whether Codex still holds the message. If not, only was_read tells whether it was read."""
    rows = _query(_newest(home, "queue"), "select 1 from queued_items where id = ?", [message_id])
    return bool(rows)


def _loaded_threads(home: Path) -> dict[str, Thread]:
    locks = (home / "thread-writer-locks").glob("[0-9a-f]*.lock")
    held = [path.stem for path in locks if _is_locked(path)]
    if not held:
        return {}
    rows = _query(
        _newest(home, "state"),
        "select id, name, title, cwd, rollout_path from threads where thread_source = 'user' "
        "and id not in (select child_thread_id from thread_spawn_edges) "
        f"and id in ({','.join('?' * len(held))})",
        held,
    )
    return {r["id"]: Thread(r["id"], r["name"] or r["title"], _folder(r["cwd"]), Path(r["rollout_path"])) for r in rows}


def _terminals(folder: str | None = None) -> list[Terminal]:
    found = []
    for process in psutil.process_iter(["name"]):
        if (process.info["name"] or "").lower() != "codex.exe":
            continue
        try:
            if "app-server" in process.cmdline():
                continue
            if folder is None or _folder(process.cwd()) == folder:
                found.append(Terminal(process.pid, process.create_time()))
        except psutil.NoSuchProcess:
            continue
    return found


def _folder(path: str) -> str:
    return os.path.normcase(os.path.normpath(path.removeprefix("\\\\?\\")))


def _asks(calls: list[str], prompt: dict) -> bool:
    calls = [_unescape(call) for call in calls]
    if prompt["kind"] == "question":
        labels = [option["label"] for option in prompt["options"]]
        if labels[-1].startswith("None of the above"):
            labels.pop()
        parts = [prompt["title"], *(part for label in labels for part in label.split(": ", 1))]
        calls = [call for call in calls if "request_user_input" in call]
    else:
        fields = _fields(prompt["request"])
        if "Destination" in fields:
            target = _letters(fields["Destination"])
            files = [_letters(name) for call in calls for name in PATCHED_FILE.findall(call)]
            return any(len(name) >= 4 and target.endswith(name) for name in files)
        if "$" not in fields:
            return False
        parts = [fields["$"], fields.get("Reason", "")]
    parts = [_letters(part) for part in parts]
    if sum(map(len, parts)) < MIN_PROOF:
        return False
    return any(all(part in call for part in parts) for call in map(_letters, calls))


def _fields(body: str) -> dict[str, str]:
    """The labelled parts of a request. The command comes last and may hold anything."""
    before, dollar, command = ("\n" + body).partition("\n$ ")
    found = {"$": command} if dollar else {}
    for part in FIELD.finditer(before):
        found[part[1]] = part[2]
    return found


def _unescape(source: str) -> str:
    def plain(match):
        code = match[1]
        return chr(int(code[1:], 16)) if len(code) == 5 else "\n" if code in "nrt" else code

    return re.sub(r"\\(u[0-9a-fA-F]{4}|.)", plain, source, flags=re.DOTALL)


def _letters(text: str) -> str:
    return "".join(filter(str.isalnum, text))


def _open_turn(rollout: Path) -> tuple[str | None, list[str]]:
    """The newest turn event, and the tool calls of that turn if it is still open."""
    calls = []
    for i, line in enumerate(_lines_backwards(rollout)):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            if i:
                raise
            continue  # Codex may still be writing the newest line
        payload = entry.get("payload") or {}
        kind = payload.get("type")
        if entry["type"] == "response_item" and kind in ("function_call", "custom_tool_call"):
            calls.append(f"{payload['name']} {payload.get('input') or payload.get('arguments')}")
        if entry["type"] == "event_msg" and kind in (
            "task_started",
            "task_complete",
            "turn_aborted",
        ):
            return kind, calls if kind == "task_started" else []
    return None, []


def _lines_backwards(path: Path, block: int = 1 << 16) -> Iterator[bytes]:
    with open(path, "rb") as f:
        at = f.seek(0, os.SEEK_END)
        rest = b""
        while at:
            size = min(block, at)
            at = f.seek(at - size)
            rest, *lines = (f.read(size) + rest).split(b"\n")
            yield from (line for line in reversed(lines) if line.strip())
        if rest.strip():
            yield rest


def _newest(home: Path, name: str) -> Path:
    found = sorted(home.glob(f"{name}_*.sqlite"), key=lambda p: int(p.stem.split("_")[1]))
    if not found:
        raise FileNotFoundError(f"no {name}_*.sqlite in {home}")
    return found[-1]


def _query(path: Path, sql: str, values: list) -> list[sqlite3.Row]:
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        return db.execute(sql, values).fetchall()


def _lock(home: Path, thread_id: str) -> Path:
    return home / "thread-writer-locks" / f"{thread_id}.lock"


def _is_locked(path: Path) -> bool:
    """Codex locks bytes in the file of each loaded conversation; Windows then refuses reads."""
    try:
        with open(path, "rb") as f:
            f.read(1)
    except PermissionError:
        return True
    except FileNotFoundError:
        return False
    return False


class _Process(ctypes.Structure):
    _fields_ = [("pid", wintypes.DWORD), ("started", wintypes.FILETIME)]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [
        ("process", _Process),
        ("app", wintypes.WCHAR * 256),
        ("service", wintypes.WCHAR * 64),
        ("type", ctypes.c_int),
        ("status", wintypes.ULONG),
        ("session", wintypes.DWORD),
        ("restartable", wintypes.BOOL),
    ]


def _holders(path: Path) -> set[int]:
    """The processes that have the file open, from the Windows Restart Manager. It stops nothing."""
    manager = ctypes.WinDLL("rstrtmgr")
    session, key = wintypes.DWORD(), ctypes.create_unicode_buffer(33)
    _check(manager.RmStartSession(ctypes.byref(session), 0, key))
    try:
        files = (wintypes.LPCWSTR * 1)(str(path))
        _check(manager.RmRegisterResources(session, 1, files, 0, None, 0, None))
        room = 8
        while True:
            infos = (_ProcessInfo * room)()
            needed, count = wintypes.UINT(), wintypes.UINT(room)
            reasons = wintypes.DWORD()
            code = manager.RmGetList(
                session,
                ctypes.byref(needed),
                ctypes.byref(count),
                infos,
                ctypes.byref(reasons),
            )
            if code != ERROR_MORE_DATA:
                _check(code)
                return {info.process.pid for info in infos[: count.value]}
            room = needed.value + 4
    finally:
        manager.RmEndSession(session)


def _check(code: int) -> None:
    if code:
        raise ctypes.WinError(code)
