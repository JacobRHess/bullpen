"""Which agent a mail server belongs to, and who else is there.

A model never says who it is. The server finds out:
  Claude Code  the nearest AI program above this process is claude, and it keeps ~/.claude/sessions/<pid>.json with the
               session it has open right now. Its start time has to fit, since numbers of processes are used again.
  Codex        starts one server for a conversation or for several, and says with each call which one calls. That
               counts only if Codex itself is the parent, not a shell that somebody typed into.
  OpenCode     one server for all conversations of a window, and nothing in a call says which. Its database does: the
               one conversation where this tool runs right now with these very words.
Where that finds nothing or two, the sender is not sure, and every message says so.
"""

import json
import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from ..redact import clean, plain_label, redact
from .store import ADDRESS, KINDS, Damaged, Mailbox, _files, _patiently

LEVELS = 12
SHELLS = {"bash", "sh", "zsh", "dash", "fish", "cmd", "powershell", "pwsh"}
FILETIME_SECOND = 10_000_000
LOOK_SECONDS = 3
CALL_MS = 15_000
MOST_THREADS = 20
MOST_FOLDER = 160
MOST_TASK = 160
STATES = {"busy": "busy", "working": "busy", "shell": "idle", "idle": "idle", "waiting": "waits for the user"}


# Processes ---------------------------------------------------------------------------------------------

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    class _Entry(ctypes.Structure):
        _fields_ = [
            ("size", wintypes.DWORD),
            ("usage", wintypes.DWORD),
            ("pid", wintypes.DWORD),
            ("heap", ctypes.c_size_t),
            ("module", wintypes.DWORD),
            ("threads", wintypes.DWORD),
            ("parent", wintypes.DWORD),
            ("priority", ctypes.c_long),
            ("flags", wintypes.DWORD),
            ("name", wintypes.WCHAR * 260),
        ]

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateToolhelp32Snapshot.restype = _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    _k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _k32.Process32FirstW.argtypes = _k32.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_Entry))
    _k32.GetProcessTimes.argtypes = (wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)] * 4)
    _k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    _k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    ALIVE, SNAP_PROCESSES, QUERY_LIMITED = 259, 2, 0x1000

    def processes() -> dict[int, tuple[int, str]]:
        """pid: its parent and its name."""
        snap = _k32.CreateToolhelp32Snapshot(SNAP_PROCESSES, 0)
        if snap == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        found, entry = {}, _Entry(size=ctypes.sizeof(_Entry))
        try:
            more = _k32.Process32FirstW(snap, ctypes.byref(entry))
            while more:
                found[entry.pid] = entry.parent, entry.name.lower().removesuffix(".exe")
                more = _k32.Process32NextW(snap, ctypes.byref(entry))
        finally:
            _k32.CloseHandle(snap)
        return found

    def stamp(pid: int) -> int | None:
        """When it started, in the unit of this system, or None if it does not run."""
        handle = _k32.OpenProcess(QUERY_LIMITED, False, pid)
        if not handle:
            return None
        try:
            times, code = [wintypes.FILETIME() for _ in range(4)], wintypes.DWORD()
            if not _k32.GetProcessTimes(handle, *map(ctypes.byref, times)):
                raise ctypes.WinError(ctypes.get_last_error())
            _k32.GetExitCodeProcess(handle, ctypes.byref(code))
            began = times[0].dwHighDateTime << 32 | times[0].dwLowDateTime
            return began if code.value == ALIVE else None
        finally:
            _k32.CloseHandle(handle)
else:

    def processes() -> dict[int, tuple[int, str]]:
        """pid: its parent and its name. Claude Code calls its process after its version, so there the path counts."""
        found = {}
        for pid in filter(str.isdecimal, os.listdir("/proc")):
            try:
                stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            try:
                path = os.readlink(f"/proc/{pid}/exe")
            except OSError:
                path = ""
            name = "claude" if "/claude/versions/" in path else stat[stat.index("(") + 1 : stat.rindex(")")]
            found[int(pid)] = int(stat.rpartition(")")[2].split()[1]), name
        return found

    def stamp(pid: int) -> int | None:
        """When it started, in the unit of this system, or None if it does not run."""
        try:
            fields = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace").rpartition(")")[2].split()
        except OSError:
            return None
        return None if fields[0] in "ZX" else int(fields[19])


def same_start(a: int | None, b: int | None) -> bool:
    if a is None or b is None:
        return False
    return abs(a - b) < 5 * FILETIME_SECOND if os.name == "nt" else a == b


def find_agent(pid: int, procs: dict[int, tuple[int, str]]) -> tuple[str, int, bool] | None:
    """The nearest AI program above this process: its kind, its pid, and whether no shell stands between."""
    direct, began = True, stamp(pid)
    for _ in range(LEVELS):
        parent = procs.get(pid, (0, ""))[0]
        at = stamp(parent) if parent in procs else None
        if at is None or (began is not None and at > began):
            return None  # the parent is gone, and its number may belong to somebody else by now
        name = procs[parent][1]
        kind = next((k for k in ("claude", "codex", "opencode") if name == k or name.startswith(f"{k}-")), None)
        if kind:
            return kind, parent, direct
        direct = direct and name not in SHELLS
        pid, began = parent, at
    return None


# Projects ----------------------------------------------------------------------------------------------


def project_of(folder: str | None, home: Path) -> str | None:
    """The name of the repository that a folder belongs to, also from a second working copy, or of the folder itself."""
    if not folder:
        return None
    here = Path(folder)
    for at in (here, *here.parents):
        if at == home:
            break
        mark = at / ".git"
        if mark.is_dir():
            return plain_label(at.name)
        if mark.is_file():
            found = re.search(r"gitdir: (.*?)[\\/]\.git[\\/]worktrees[\\/]", mark.read_text(encoding="utf-8"))
            return plain_label(re.split(r"[\\/]", found[1])[-1] if found else at.name)
    return None if here == home else plain_label(here.name)


# Who this is -------------------------------------------------------------------------------------------


class Agent:
    """The one that started this server."""

    def __init__(self, box: Mailbox, home: Path):
        self.box, self.home = box, home
        self.folder = os.getcwd()
        found = find_agent(os.getpid(), processes())
        self.kind, self.pid, self.direct = found or ("unknown", 0, False)
        self.known: list[str] = []
        self.entry = box.root / "here" / f"{os.getpid()}.json"

    def sign_in(self) -> None:
        """So that others can see that mail is read here."""
        entry = {"pid": os.getpid(), "stamp": stamp(os.getpid()), "kind": self.kind, "agent": self.pid}
        entry |= {"agent_stamp": stamp(self.pid) if self.pid else None, "folder": self.folder, "known": self.known}
        with self.box.lock():
            self.box._write(self.entry, entry)

    def sign_out(self) -> None:
        self.entry.unlink(missing_ok=True)

    def who(self, tool: str, args: dict, meta: dict) -> dict:
        """The sender of a message, as sure as it can be."""
        name, session, folder = None, None, self.folder
        if self.kind == "claude" and (found := claude_session(self.home, self.pid)):
            session, name, folder = found["sessionId"], found.get("name"), found.get("cwd") or folder
        elif self.kind == "codex" and self.direct:
            session = codex_thread(meta)
        elif self.kind == "opencode":
            session = opencode_session(self.home, tool, args)
        address = f"{self.kind}:{session}@{self.box.computer}" if session else None
        if address and not ADDRESS.fullmatch(address):
            address = None
        if address and self.kind != "claude" and address not in self.known:
            self.known = [*self.known, address][-MOST_THREADS:]
            self.sign_in()
        project = project_of(folder, self.home)
        seen = {p["address"]: p["name"] for p in (self.box.roster(ROSTER_MS) or {"agents": []})["agents"]}
        name = plain_label(redact(name or seen.get(address) or f"{KINDS[self.kind]} in {project or 'the home folder'}"))
        who = {"address": address, "kind": self.kind, "name": name, "computer": self.box.computer}
        return who | {"project": project, "sure": address is not None}


ROSTER_MS = 90_000


def claude_session(home: Path, pid: int) -> dict | None:
    folder = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude")
    path = folder / "sessions" / f"{pid}.json"
    for left in range(5, -1, -1):
        try:
            found = json.loads(_patiently(path.read_bytes))
            break
        except FileNotFoundError:
            return None
        except ValueError:  # it is being rewritten right now
            if not left:
                return None
            time.sleep(0.05)
    began = stamp(pid)
    given = found.get("procStart")
    return found if found.get("pid") == pid and given and same_start(int(given), began) else None


def codex_thread(meta: dict) -> str | None:
    turn = meta.get("x-codex-turn-metadata")
    if isinstance(turn, str):
        try:
            turn = json.loads(turn)
        except ValueError:
            turn = None
    said = {v for v in (meta.get("threadId"), turn.get("thread_id") if isinstance(turn, dict) else None) if v}
    [thread] = said if len(said) == 1 else [None]
    return thread if isinstance(thread, str) else None


def opencode_session(home: Path, tool: str, args: dict) -> str | None:
    """OpenCode writes down a call as it begins, which can be a moment after it reaches this server."""
    db = home / ".local/share/opencode/opencode.db"
    end = time.monotonic() + LOOK_SECONDS
    while db.exists():
        found = _running(db, tool, args)
        if len(found) == 1:
            return found.pop()
        if found or time.monotonic() > end:
            return None
        time.sleep(0.1)
    return None


def _running(db: Path, tool: str, args: dict) -> set[str]:
    since, found = int(time.time() * 1000) - CALL_MS, set()
    with closing(sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True, timeout=2)) as at:
        tables = {r[0] for r in at.execute("select name from sqlite_master where type = 'table'")}
        rows = []
        for table in ("part", "session_message"):  # an older and a newer OpenCode
            if table in tables:
                rows += at.execute(f"select session_id, data from {table} where time_updated >= ?", (since,)).fetchall()
    for session, data in rows:
        data = json.loads(data)
        for part in [data, *(data.get("content") or [] if isinstance(data.get("content"), list) else [])]:
            state = part.get("state") if isinstance(part, dict) and part.get("type") == "tool" else None
            name = part.get("tool") or part.get("name") if state else None
            if isinstance(state, dict) and state.get("status") == "running" and str(name).endswith(f"_{tool}"):
                if (state.get("input") or {}) == args:
                    found.add(session)
    return found


# Who else is there -------------------------------------------------------------------------------------


def signed_in(box: Mailbox) -> list[dict]:
    """The mail servers that run on this computer. What a killed one left is cleared away."""
    return [e for e in _entries(box) if not e.get("older")]


def outdated(box: Mailbox) -> int:
    """How many open sessions still run mail tools from before the hour was counted. Those can send and read nothing."""
    return sum(bool(e.get("older")) for e in _entries(box))


def _entries(box: Mailbox) -> list[dict]:
    found = []
    for path in _files(box.root / "here"):
        try:
            try:
                entry = box._read(path)
            except Damaged:
                entry = json.loads(_patiently(path.read_bytes)) | {"older": True}
            alive = same_start(entry["stamp"], stamp(entry["pid"]))
        except FileNotFoundError:
            continue
        except (ValueError, KeyError, TypeError, OSError):
            alive = False
        if alive:
            found.append(entry)
        else:
            _patiently(lambda path=path: path.unlink(missing_ok=True))
    return found


def readers(box: Mailbox, home: Path) -> tuple[list[dict], list[dict]]:
    """Who can read mail on this computer, and which servers have not said yet whose they are."""
    sure, open_ = {}, []
    for entry in signed_in(box):
        if entry["kind"] == "claude":
            found = claude_session(home, entry["agent"])
            if found is None:
                continue
            address, name = f"claude:{found['sessionId']}@{box.computer}", found.get("name")
            folder, state = found.get("cwd"), STATES.get(found.get("status"))
            sure[address] = _person(address, name, "claude", box.computer, project_of(folder, home), state, folder)
            continue
        if entry["kind"] == "unknown":
            continue
        project = project_of(entry["folder"], home)
        for address in entry["known"]:
            sure[address] = _person(address, None, entry["kind"], box.computer, project, None, entry["folder"])
        # A window of OpenCode has many conversations, and Codex can go on with another one.
        open_.append({"kind": entry["kind"], "folder": entry["folder"], "project": project})
    return list(sure.values()), open_


def _person(
    address: str,
    name: str | None,
    kind: str,
    computer: str,
    project: str | None,
    state: str | None,
    folder: str | None = None,
) -> dict:
    """task, what the user asked last, and wakes, whether Bullpen can tell it that mail waits, come from Bullpen."""
    name = plain_label(redact(name or f"{KINDS[kind]} in {project or 'the home folder'}"))
    who = {"address": address, "name": name, "kind": kind, "computer": computer, "project": project, "state": state}
    return who | {"folder": short_line(folder, MOST_FOLDER), "task": None, "wakes": None}


def short_line(text: str | None, most: int) -> str | None:
    """Without secrets, on one line."""
    line = " ".join(redact(clean((text or "")[: most * 20])).split())
    return (line if len(line) <= most else f"{line[: most - 3].rstrip()}...") or None


def everybody(box: Mailbox, home: Path) -> tuple[list[dict], dict | None]:
    """Everybody who can read mail or probably can, and what Bullpen said last, or None if it does not run."""
    here, _ = readers(box, home)
    people = {p["address"]: p for p in here}
    roster = box.roster(ROSTER_MS)
    for seen in roster["agents"] if roster else []:
        if mine := people.get(seen["address"]):
            more = {k: seen.get(k) for k in ("task", "wakes")}
            if seen["name"] and mine["kind"] != "claude":
                more |= {"name": seen["name"], "state": seen["state"]}
            people[seen["address"]] = mine | more
        else:
            people[seen["address"]] = seen
    return list(people.values()), roster
