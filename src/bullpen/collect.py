"""Work out which AI agents are on this PC and what each is doing. Strictly read-only."""

import ctypes
import json
import logging
import math
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import NamedTuple

import psutil

from .files import open_shared, opencode_messages, query, read_json, room
from .one_desk import Desks
from .transcripts import claude_tail, codex_tail, codex_tool, describe_opencode, first_timestamp

log = logging.getLogger("bullpen")

FILETIME_EPOCH = 11644473600
# A subagent that ends always records it, but one killed with its session does not. Real ones have been silent
# for almost an hour inside a single tool call, so an unanswered call earns a much longer wait.
SUBAGENT_STALE_SECONDS = 30 * 60
SUBAGENT_TOOL_STALE_SECONDS = 6 * 3600
GPU_EVERY_SECONDS = 5
GPU_RETRY_SECONDS = 60
# A file caught while it is being rewritten is read again this many times, then its last good version is used.
READ_TRIES = 3
READ_PAUSE_SECONDS = 0.01
STUCK_SECONDS = 5

# Desktop apps that expose no activity we can read: shown as open, never as working.
APPS = {
    "copilotapp.exe": ("copilot", "Copilot"),
    "chatgpt.exe": ("chatgpt", "ChatGPT"),
    "cursor.exe": ("cursor", "Cursor"),
    "windsurf.exe": ("generic", "Windsurf"),
    "lm studio.exe": ("lmstudio", "LM Studio"),
    "goose.exe": ("generic", "Goose"),
    "jan.exe": ("generic", "Jan"),
    "kimi.exe": ("generic", "Kimi Code"),
}
SCRIPTS = (
    (re.compile(r"/@google/gemini-cli/"), "gemini", "Gemini CLI"),
    (re.compile(r"(^|/)aider(\.exe|/__main__\.py)?$"), "generic", "Aider"),
    (re.compile(r"/@github/copilot/"), "copilot", "Copilot CLI"),
)
# The name of a session that runs through Remote Control, on claude.ai.
REMOTE = re.compile(r"session_\w{8,80}", re.A)
OPENCODE = {"opencode-cli.exe", "opencode.exe"}
NEEDS_CMDLINE = {"claude.exe", "codex.exe", "python.exe", "node.exe", "llama-server.exe"}
WATCHED = NEEDS_CMDLINE | OPENCODE | {"ollama.exe"} | set(APPS)
SHELLS = {"bash.exe", "sh.exe", "powershell.exe", "pwsh.exe"}
MCP_START_SECONDS = 60
CODEX_NOTE = "Codex keeps no record of approval requests, so this may be waiting for one"
OPENCODE_NOTE = "OpenCode keeps no record of permission requests, so this may be waiting for one"


def worker(id, kind, name, state, since=None, activity=None, **detail) -> dict:
    """state: working | waiting (needs you) | idle | open (running, activity not visible).

    `context` is how many tokens its model holds in mind, where the tool says so.
    """
    return {
        "id": id,
        "kind": kind,
        "name": name,
        "state": state,
        "since": since,
        "activity": activity,
        "context": None,
        "detail": {k: v for k, v in detail.items() if v is not None},
    }


def to_ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso).timestamp() * 1000)


def ask_local(url: str, timeout: float = 2) -> bytes:
    """Asks a service on this PC, never through a proxy: that would send the question elsewhere."""
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=timeout) as r:
        return r.read()


def fetch_json(url: str):
    return json.loads(ask_local(url))


class Memory:
    """Remembers what was read from each file, and forgets the files that a whole pass did not ask for."""

    def __init__(self):
        self.before, self.now = {}, {}

    def get(self, key):
        if key not in self.now and key in self.before:
            self.now[key] = self.before[key]
        return self.now.get(key)

    def put(self, key, value):
        self.now[key] = value

    def end_pass(self):
        self.before, self.now = self.now, {}


class ProcessEntry(ctypes.Structure):
    """The start of SYSTEM_PROCESS_INFORMATION on 64-bit Windows, which psutil reads its own figures from."""

    _fields_ = [
        ("next", ctypes.c_uint32),
        ("threads", ctypes.c_uint32),
        ("_1", ctypes.c_int64 * 3),
        ("created", ctypes.c_int64),
        ("_2", ctypes.c_int64 * 2),
        ("name_bytes", ctypes.c_uint16),
        ("name_most", ctypes.c_uint16),
        ("name", ctypes.c_void_p),
        ("priority", ctypes.c_int32),
        ("pid", ctypes.c_void_p),
        ("parent", ctypes.c_void_p),
    ]


PROCESS_LIST, TOO_SMALL = 5, 0xC0000004
LISTED_SECONDS = 2
_ask_system = ctypes.WinDLL("ntdll").NtQuerySystemInformation
_ask_system.restype = ctypes.c_uint32
_ask_system.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]


class Running(NamedTuple):
    name: str
    created: float
    parent: int


def all_processes() -> dict[int, Running]:
    """Everything that runs by its pid, with the name in small letters, in one question.

    psutil opens every process for that, which was most of what a look at a quiet office cost."""
    size = ctypes.c_uint32(1 << 21)
    while True:
        room = ctypes.create_string_buffer(size.value)
        code = _ask_system(PROCESS_LIST, room, len(room), ctypes.byref(size))
        if code != TOO_SMALL:
            break
        size.value += 1 << 18  # more may start before the next try
    if code:
        raise OSError(f"Windows did not list its processes (status {code:#x})")
    found, at = {}, 0
    while True:
        p = ProcessEntry.from_buffer(room, at)
        name = ctypes.wstring_at(p.name, p.name_bytes // 2).lower() if p.name else ""
        found[p.pid or 0] = Running(name, (p.created - FILETIME_EPOCH * 10**7) / 1e7, p.parent or 0)
        if not p.next:
            return found
        at += p.next


class Listing:
    """The processes as of the last look, so that questions about single ones need no list of their own."""

    def __init__(self):
        self.at, self.all = -math.inf, {}

    def renew(self) -> dict[int, Running]:
        self.all, self.at = all_processes(), time.monotonic()
        return self.all

    def recent(self) -> dict[int, Running]:
        return self.all if time.monotonic() - self.at < LISTED_SECONDS else self.renew()


listing = Listing()


class Processes:
    def __init__(self):
        self._cmdlines: dict[tuple, list[str]] = {}

    def scan(self, pids: Iterable[int] = ()) -> dict[int, dict]:
        """AI tool processes, plus the given pids."""
        found, live, wanted = {}, {}, set(pids)
        for pid, (name, created, _) in listing.renew().items():
            if name not in WATCHED and pid not in wanted:
                continue
            info = {"pid": pid, "name": name, "create_time": created, "cmdline": []}
            if name in NEEDS_CMDLINE:
                key = (pid, created)
                if key not in self._cmdlines:
                    try:
                        self._cmdlines[key] = command_line(psutil.Process(pid), name)
                    except psutil.NoSuchProcess:
                        continue
                live[key] = info["cmdline"] = self._cmdlines[key]
            found[pid] = info
        self._cmdlines = live
        return found


class Collector:
    def __init__(self, home: Path | None = None):
        self.home = home or Path.home()
        self.processes = Processes()
        # Programs that Bullpen itself started for a council. They are nobody in the office.
        self.hidden: Callable[[], set[int]] = set
        self.transcripts: dict[str, Path] = {}
        self.dismissed: dict[str, int | None] = {}
        self.computers: list = []
        self.desks = Desks()
        self._claude_files, self._codex_files = Memory(), Memory()
        self._faults: list[str] = []
        self._gpu: tuple[float, dict | None, Exception | None] = (0, None, None)
        self._gpu_failed_once = False
        self._gpu_guard = threading.Lock()
        self._last_seen: dict[str, tuple[int, list[dict]]] = {}

    def snapshot(self) -> dict:
        hidden = self.hidden()
        procs = self.processes.scan(int(f.stem) for f in self._session_files())
        for pid in hidden | self.hidden():  # one may have started or ended during the scan
            procs.pop(pid, None)
        workers, errors, unread = [], {}, []
        with ThreadPoolExecutor() as pool:
            # These wait for an answer. Side by side, all of them hanging takes no longer than the slowest.
            asked = {
                f: pool.submit(f, *args) for f, *args in ((self.ollama, procs), (self.comfyui, procs), (self.gpu,))
            }
            for name, source in (
                ("Claude Code", lambda: self.claude(procs)),
                ("Codex", lambda: self.codex(procs)),
                ("OpenCode", lambda: self.opencode(procs)),
                ("Ollama", asked[self.ollama].result),
                ("ComfyUI", asked[self.comfyui].result),
                ("Apps", lambda: self.apps(procs)),
                *((c.name, partial(self.far, c)) for c in self.computers),
            ):
                self._faults = []
                try:
                    found = source()
                    self._last_seen[name] = int(time.time() * 1000), found
                    workers += found
                    if self._faults:
                        rest = f" (and {len(self._faults) - 1} more)" if len(self._faults) > 1 else ""
                        errors[name] = self._faults[0] + rest
                except Exception as e:  # one broken source must not hide the rest; the page shows the error
                    log.exception("%s source failed", name)
                    errors[name] = f"{type(e).__name__}: {e}"
                    unread.append(name)
                    # Not being able to look does not mean that they left.
                    at, found = self._last_seen.get(name, (0, []))
                    workers += [w | {"stale": at} for w in found]
            try:
                gpu, silent = asked[self.gpu].result(), False
            except (OSError, ValueError, subprocess.SubprocessError):  # logged where it happens
                gpu, silent = None, True
        here = {w["id"] for w in workers}
        self.transcripts = {id: path for id, path in self.transcripts.items() if id in here}
        return {
            "at": int(time.time() * 1000),
            "workers": workers,
            "errors": errors,
            "unread": unread,
            "gpu": gpu,
            "gpu_silent": silent,
            "far": [{"name": c.name} | c.machine for c in self.computers if c.machine],
        }

    def far(self, computer) -> list[dict]:
        found = computer.workers()
        self.transcripts |= computer.transcripts
        self._faults += computer.faults
        return found

    def _tail(self, reader: Callable[[Path], dict], path: Path, memory: Memory) -> dict | None:
        """None if the file cannot be read. That is reported, and hides nobody."""
        try:
            st = path.stat()
            stamp = (st.st_size, st.st_mtime_ns)
            cached = memory.get(("tail", path))
            if not cached or cached[0] != stamp:
                cached = (stamp, reader(path))
                memory.put(("tail", path), cached)
            return cached[1]
        except Exception as e:  # whatever is wrong with one file, the others still count
            self._fault(path, e)
            return None

    def _fault(self, path: Path, error: Exception) -> None:
        log.warning("Could not read %s: %s: %s", path, type(error).__name__, error)
        self._faults.append(f"{path.name}: {type(error).__name__}: {error}")

    def _steady_json(self, path: Path) -> dict | None:
        """A small file its owner keeps rewriting. None if it is gone or has never been readable.

        It is opened only when it has changed, because its owner cannot replace it while it is open.
        """
        memory = self._claude_files
        good, seen, failing_since = memory.get(("json", path)) or (None, None, None)
        for attempt in range(READ_TRIES):
            try:
                st = path.stat()
                stamp = (st.st_size, st.st_mtime_ns)
                if stamp == seen:
                    return good
                value = read_json(path)
            except FileNotFoundError:
                return None
            except (PermissionError, ValueError) as e:
                error = e
                if attempt < READ_TRIES - 1:
                    time.sleep(READ_PAUSE_SECONDS)
            else:
                memory.put(("json", path), (value, stamp, None))
                return value
        failing_since = failing_since or time.monotonic()
        memory.put(("json", path), (good, None, failing_since))
        if time.monotonic() - failing_since > STUCK_SECONDS:
            self._fault(path, error)
        return good

    def _meta(self, transcript: Path) -> dict | None:
        path = transcript.with_suffix(".meta.json")
        meta = self._steady_json(path) if path.exists() else {}
        if meta is not None and not isinstance(meta, dict):
            self._fault(path, TypeError(f"expected an object, found a {type(meta).__name__}"))
            return {}
        return meta

    # Claude Code -------------------------------------------------------------

    def _session_files(self) -> list[Path]:
        return sorted(f for f in (self.home / ".claude/sessions").glob("*.json") if f.stem.isdecimal())

    def claude(self, procs) -> list[dict]:
        out, subagents, moved = [], {}, {}
        for f in self._session_files():
            try:
                lead, team, continued_in = self.claude_session(f, procs)
            except Exception as e:  # one odd session file must not hide the other sessions
                self._fault(f, e)
                continue
            if not lead:
                continue
            out.append(lead)
            if continued_in:
                moved[lead["id"]] = continued_in
            for sub in team:
                subagents.setdefault(sub["id"], sub)  # one conversation can be open in two terminals
        # The terminal of a conversation that went on in the background is not a second agent.
        out, belongs = self.desks.join(out)
        moved = {belongs[id]["id"]: to for id, to in moved.items() if belongs[id]["state"] == "idle"}
        self.transcripts |= {w["id"]: self.transcripts[id] for id, w in belongs.items() if id in self.transcripts}
        for sub in subagents.values():
            if lead := belongs.get(sub["parent"]):
                sub["parent"], sub["detail"]["reports_to"] = lead["id"], lead["name"]
        by_session = {w["id"].split(":")[1]: w for w in out}
        gone = {}
        for old in moved:
            heir, seen = old, set()
            while heir in moved and heir not in seen:
                seen.add(heir)
                heir = by_session[moved[heir]]["id"] if moved[heir] in by_session else None
            if heir and heir not in seen:
                gone[old] = next(w for w in out if w["id"] == heir)
        out = [w for w in out if w["id"] not in gone]
        for sub in subagents.values():
            if heir := gone.get(sub["parent"]):
                sub["parent"], sub["detail"]["reports_to"] = heir["id"], heir["name"]
        out += subagents.values()
        desktop = [
            p
            for p in procs.values()
            if p["name"] == "claude.exe"
            and p["cmdline"]
            and "windowsapps" in p["cmdline"][0].lower()
            and not any(a.startswith("--type=") for a in p["cmdline"])
        ]
        for p in desktop:
            out.append(
                worker(
                    f"claude-desktop:{p['pid']}",
                    "claude-desktop",
                    "Claude desktop app",
                    "open",
                    pid=p["pid"],
                    started=int(p["create_time"] * 1000),
                )
            )
        self._claude_files.end_pass()
        return out

    def claude_session(self, f: Path, procs) -> tuple[dict | None, list[dict], str | None]:
        """The session, its subagents, and the session it went on in if it was moved. No session if it has ended."""
        nobody = None, [], None
        s = self._steady_json(f)
        if not s:
            return nobody
        if s.get("cwd") and Path(s["cwd"]) == room(self.home):
            return nobody  # the manager's own call to Claude, not someone in the office
        proc = procs.get(s["pid"])
        started = int(s["procStart"]) / 1e7 - FILETIME_EPOCH if s.get("procStart") else s["startedAt"] / 1000
        if not proc or abs(proc["create_time"] - started) > 5:
            return nobody
        sid = s["sessionId"]
        transcript = next((self.home / ".claude/projects").glob(f"*/{sid}.jsonl"), None)
        tail = (self._tail(claude_tail, transcript, self._claude_files) if transcript else None) or {}
        state, activity = self.claude_state(s, tail)
        since = s.get("statusUpdatedAt")
        if state == "idle":
            # A slash command also updates the status. Only the end of a turn counts as finishing something.
            since = min(since, to_ms(tail["at"])) if since and tail.get("at") else None
        lead = worker(
            f"claude:{sid}:{s['pid']}",
            "claude",
            s.get("name") or "Claude Code",
            state,
            since,
            activity,
            tool="Claude Code" + (" (background)" if s.get("kind") == "bg" else ""),
            model=tail.get("model"),
            folder=s.get("cwd"),
            pid=s["pid"],
            started=s["startedAt"],
        )
        lead["context"] = tail.get("context")
        if isinstance(remote := s.get("bridgeSessionId"), str) and REMOTE.fullmatch(remote):
            lead["page"] = f"https://claude.ai/code/{remote}"
        used = s.get("promptedAt") or s.get("statusUpdatedAt")
        lead["window"] = {
            "pid": s["pid"],
            "state": state,
            "activity": activity,
            "started": s["startedAt"],
            "used": used,
        }
        team = []
        if not transcript:
            lead["transcript"] = False  # nothing has been said yet
        else:
            self.transcripts[lead["id"]] = transcript
            team = self.claude_subagents(transcript.with_suffix("") / "subagents", started, lead)
            if state == "working" and tail.get("turn_over"):
                after_turn(lead, bool(team), self.has_shell(s["pid"]))
        return lead, team, tail.get("continued_in") if state == "idle" else None

    def has_shell(self, pid: int) -> bool:
        return has_shell(pid)

    def claude_state(self, s: dict, tail: dict) -> tuple[str, str | None]:
        status = s.get("status")
        if status == "busy":
            return "working", working_on(tail)
        if status == "waiting":
            return "waiting", (s.get("waitingFor") or "waiting for you").capitalize()
        if status == "idle":
            return "idle", None
        if status == "shell":
            # The turn is over and a command was left running. The file keeps saying "shell" for good once a
            # session is moved to the background, so the shell itself has to be there too.
            if tail.get("continued_in"):
                return "idle", "Continued in a background session"
            return "idle", "Background command still running" if self.has_shell(s["pid"]) else None
        return "open", f"Unknown status: {status}" if status else None

    def _started(self, path: Path) -> int | None:
        known = self._claude_files.get(("start", path))
        if known:
            return known
        try:
            at = first_timestamp(path)
            certain = at is not None
            at = at or first_timestamp(path, skip_user=False)
        except (OSError, ValueError) as e:
            self._fault(path, e)
            return None
        if at and certain:
            self._claude_files.put(("start", path), to_ms(at))
        return to_ms(at) if at else None

    def claude_subagents(self, folder: Path, started: float, lead: dict) -> list[dict]:
        out, metas, finished = [], {}, {}
        if not folder.is_dir():
            return out
        ended: dict[Path, set[str]] = {}
        stopped: dict[Path, bool] = {}
        for f in folder.rglob("agent-*.jsonl"):
            try:
                touched = f.stat().st_mtime
            except FileNotFoundError:
                continue
            silent = time.time() - touched
            if touched < started or silent > SUBAGENT_TOOL_STALE_SECONDS:
                continue
            meta = self._meta(f) or {}
            agent = f.stem.removeprefix("agent-")
            if f.parent not in ended:
                journal = f.parent / "journal.jsonl"
                try:
                    ended[f.parent] = workflow_finished(journal)
                except (OSError, ValueError) as e:
                    self._fault(journal, e)
                    ended[f.parent] = set()
                stopped[f.parent] = workflow_over(folder.parent / "workflows" / f"{f.parent.name}.json", f.parent)
            if stopped[f.parent] or agent in ended[f.parent]:
                continue
            if meta.get("finished"):
                finished[agent] = f, meta, touched
                continue
            tail = self._tail(claude_tail, f, self._claude_files) or {}
            if silent > SUBAGENT_STALE_SECONDS and not tail.get("activity"):
                continue
            start = self._started(f)
            quiet = silent > SUBAGENT_STALE_SECONDS
            metas[agent] = f, meta, tail
            self.transcripts[f"claude-sub:{agent}"] = f
            out.append(
                worker(
                    f"claude-sub:{agent}",
                    "claude",
                    meta.get("description") or "Subagent",
                    "idle" if quiet else "working",
                    int(touched * 1000) if quiet else start,
                    f"No sign of life for {duration(silent)}" if quiet else working_on(tail),
                    tool=f"Subagent ({meta.get('agentType') or 'unknown type'})",
                    model=tail.get("model"),
                    started=start,
                    last_active=int(touched * 1000),
                )
            )
        # One whose own part is finished stays until everything it started is finished too.
        for w in out:
            boss = metas[w["id"].removeprefix("claude-sub:")][1].get("parentAgentId")
            if boss not in finished:
                continue
            f, meta, touched = finished.pop(boss)
            tail = self._tail(claude_tail, f, self._claude_files) or {}
            metas[boss] = f, meta, tail | {"turn_over": True}
            self.transcripts[f"claude-sub:{boss}"] = f
            start = self._started(f)
            out.append(
                worker(
                    f"claude-sub:{boss}",
                    "claude",
                    meta.get("description") or "Subagent",
                    "working",
                    int(touched * 1000),
                    "Waiting for its subagents",
                    tool=f"Subagent ({meta.get('agentType') or 'unknown type'})",
                    model=tail.get("model"),
                    started=start,
                    last_active=int(touched * 1000),
                )
            )
        present = {w["id"]: w for w in out}
        for w in out:
            file, meta, _ = metas[w["id"].removeprefix("claude-sub:")]
            boss, seen = meta.get("parentAgentId"), set()
            while boss and f"claude-sub:{boss}" not in present and boss not in seen:
                seen.add(boss)
                boss = (self._meta(file.with_name(f"agent-{boss}.jsonl")) or {}).get("parentAgentId")
            w["parent"] = present.get(f"claude-sub:{boss}", lead)["id"]
        for w in out:
            if reports_to_itself(w, present):
                file = metas[w["id"].removeprefix("claude-sub:")][0]
                self._fault(file.with_suffix(".meta.json"), ValueError("its parentAgentId leads back to itself"))
                w["parent"] = lead["id"]
            w["detail"]["reports_to"] = present.get(w["parent"], lead)["name"]
            w["context"] = metas[w["id"].removeprefix("claude-sub:")][2].get("context")
        leading = {w["parent"] for w in out}
        for w in out:
            if w["state"] == "working" and metas[w["id"].removeprefix("claude-sub:")][2].get("turn_over"):
                after_turn(w, w["id"] in leading)
        return out

    # Codex -------------------------------------------------------------------

    def codex(self, procs) -> list[dict]:
        base = self.home / ".codex"
        running = [p for p in procs.values() if p["name"] == "codex.exe"]
        if not running:
            return []
        terminals = [p for p in running if "app-server" not in p["cmdline"]]
        held = [f.stem for f in (base / "thread-writer-locks").glob("[0-9]*.lock") if is_locked(f)]
        dbs = sorted(base.glob("state_*.sqlite"), key=lambda p: int(p.stem.split("_")[1]))
        if held and not dbs:
            raise FileNotFoundError(f"no state_*.sqlite in {base}")
        rows = (
            query(
                dbs[-1],
                "select t.*, e.parent_thread_id parent from threads t "
                "left join thread_spawn_edges e on e.child_thread_id = t.id "
                f"where t.id in ({','.join('?' * len(held))})",
                held,
            )
            if held
            else []
        )
        oldest = min(p["create_time"] for p in running)
        mains, subs, bosses = [], [], {}
        for r in rows:
            if r["thread_source"] == "guardian_review":
                continue
            path = Path(r["rollout_path"])
            tail = self._tail(codex_tail, path, self._codex_files)
            if tail is None:
                w = worker(f"codex:{r['id']}", "codex", codex_name(r), "open", None, "Its session file can't be read")
                (mains if not r["parent"] else subs).append(w)
                if r["parent"]:
                    bosses[w["id"]] = f"codex:{r['parent']}"
                continue
            self.transcripts[f"codex:{r['id']}"] = path
            at = datetime.fromisoformat(tail["at"]).timestamp() if tail["at"] else None
            busy = bool(tail["busy"] and at > oldest)
            state = "idle" if not busy else "waiting" if tail["asking"] else "working"
            # A turn that a crash left open has no known end.
            since = (
                to_ms(tail["asking"])
                if state == "waiting"
                else int(at * 1000)
                if busy or not tail["busy"] and at
                else None
            )
            using = codex_tool(tail["tool"]) if tail["tool"] else "Thinking"
            may_ask = state == "working" and tail["tool"] and r["approval_mode"] != "never"
            w = worker(
                f"codex:{r['id']}",
                "codex",
                codex_name(r),
                state,
                since,
                {"idle": None, "waiting": "Asking you a question", "working": using}[state],
                tool="Codex",
                model=r["model"],
                folder=r["cwd"],
                started=r["created_at"] * 1000,
                note=CODEX_NOTE if may_ask else None,
            )
            if r["parent"]:
                bosses[w["id"]] = f"codex:{r['parent']}"
                if busy:
                    subs.append(w)
            else:
                mains.append(w)
        # The Codex daemon can keep a thread loaded after its terminal closes, so idle threads are capped
        # at the number of open terminals. Busy ones and leads of busy subagents always show.
        leading = {top_boss(w["id"], bosses) for w in subs}
        active = [w for w in mains if w["state"] != "idle" or w["id"] in leading]
        resting = sorted(
            (w for w in mains if w not in active and not is_dismissed(w, self.dismissed)),
            key=lambda w: -(w["since"] or 0),
        )
        mains = active + resting[: max(0, len(terminals) - len(active))]
        for p in sorted(terminals, key=lambda p: -p["create_time"])[: max(0, len(terminals) - len(mains))]:
            mains.append(
                worker(
                    f"codex-pid:{p['pid']}",
                    "codex",
                    "Codex, no conversation yet",
                    "idle",
                    None,
                    tool="Codex",
                    pid=p["pid"],
                    started=int(p["create_time"] * 1000),
                )
            )
        self._codex_files.end_pass()
        return mains + place_under(subs, bosses, {w["id"] for w in mains + subs})

    # OpenCode ----------------------------------------------------------------

    def opencode(self, procs) -> list[dict]:
        running = [p for p in procs.values() if p["name"] in OPENCODE]
        if not running:
            return []
        started = int(min(p["create_time"] for p in running) * 1000)
        db = self.home / ".local/share/opencode/opencode.db"
        rows = query(
            db,
            "select id, parent_id, title, directory, model, time_busy busy, coalesce(time_idle, 0) idle, "
            "time_created created from session_v2 "
            "where time_busy is not null order by max(time_busy, coalesce(time_idle, 0)) desc",
        )
        busy = [r for r in rows if r["busy"] > r["idle"] and r["busy"] >= started]
        # Nothing says which session a window shows, so every window that is not busy gets the next newest one.
        pids = {p["pid"] for p in running}
        windows = sum(len(pids) == 1 or parent_pid(pid) not in pids for pid in pids)  # a launcher starts a child
        resting = [r for r in rows if not r["parent_id"] and r not in busy]
        spare = max(0, windows - sum(not r["parent_id"] for r in busy))
        if not busy and not resting:
            return [worker("opencode", "opencode", "OpenCode", "idle", None, tool="OpenCode", started=started)]
        out = []
        for r in busy + resting[:spare]:
            working = r in busy
            state, activity, note = opencode_step(db, r["id"]) if working else ("idle", None, None)
            # A session that a crash left open has no known end.
            ended = r["idle"] if r["idle"] >= r["busy"] else None
            out.append(
                worker(
                    f"opencode:{r['id']}",
                    "opencode",
                    r["title"] or "OpenCode session",
                    state,
                    r["busy"] if working else ended,
                    activity,
                    tool="OpenCode",
                    model=json.loads(r["model"]).get("id") if r["model"] else None,
                    folder=r["directory"],
                    started=r["created"],
                    note=note,
                )
            )
        bosses = {f"opencode:{r['id']}": f"opencode:{r['parent_id']}" for r in rows if r["parent_id"]}
        return place_under(out, bosses, {w["id"] for w in out})

    # Local model servers -----------------------------------------------------

    def ollama(self, procs) -> list[dict]:
        if not any(p["name"] == "ollama.exe" for p in procs.values()):
            return []
        models = fetch_json("http://127.0.0.1:11434/api/ps")["models"]
        if not models:
            return [worker("ollama", "ollama", "Ollama", "idle", activity="No model loaded", tool="Ollama")]
        runners = [
            p["cmdline"]
            for p in procs.values()
            if p["name"] == "llama-server.exe" and p["cmdline"] and "ollama" in p["cmdline"][0].lower()
        ]
        out = []
        for m in models:
            # With several models loaded, nothing in this list says which runner belongs to which model.
            busy = runner_busy(runners[0]) if len(models) == len(runners) == 1 else None
            state, activity = {
                True: ("working", "Generating"),
                False: ("open", "Loaded and ready"),
                None: ("open", "Loaded, activity not visible"),
            }[busy]
            memory = f"{m['size_vram'] / 2**30:.1f} GB"
            out.append(
                worker(
                    f"ollama:{m['name']}", "ollama", m["name"], state, None, activity, tool="Ollama", gpu_memory=memory
                )
            )
        return out

    def comfyui(self, procs) -> list[dict]:
        out, ports = [], set()
        for p in procs.values():
            cmd = p["cmdline"]
            if p["name"] != "python.exe" or not any(re.search(r"comfyui[^\\/]*[\\/]main\.py$", a, re.I) for a in cmd):
                continue
            given = re.search(r"--port[=\0](\d+)", "\0".join(cmd))
            port = int(given[1]) if given else 8188
            if port in ports:
                continue  # a venv's python.exe starts the real one with the same command line
            ports.add(port)
            q = fetch_json(f"http://127.0.0.1:{port}/queue")
            busy, pending = len(q["queue_running"]), len(q["queue_pending"])
            out.append(
                worker(
                    f"comfyui:{port}",
                    "comfyui",
                    "ComfyUI",
                    "working" if busy else "idle",
                    activity=("Making an image" + (f", {pending} queued" if pending else ""))
                    if busy
                    else "Queue empty",
                    tool="ComfyUI",
                    pid=p["pid"],
                    started=int(p["create_time"] * 1000),
                )
            )
        return out

    def apps(self, procs) -> list[dict]:
        out = []
        for name, (kind, label) in APPS.items():
            running = [p for p in procs.values() if p["name"] == name]
            if running:
                first = min(running, key=lambda p: p["create_time"])
                started = int(first["create_time"] * 1000)
                out.append(worker(f"app:{name}", kind, label, "open", pid=first["pid"], started=started))
        scripts = [(p, script_of(p["cmdline"])) for p in procs.values() if p["name"] in ("node.exe", "python.exe")]
        for pattern, kind, label in SCRIPTS:
            found = {p["pid"]: p for p, script in scripts if pattern.search(script)}
            for pid, p in found.items():
                if len(found) > 1 and parent_pid(pid) in found:
                    continue  # these tools start a copy of themselves
                started = int(p["create_time"] * 1000)
                out.append(worker(f"cli:{pid}", kind, label, "open", pid=pid, started=started))
        return out

    def gpu(self) -> dict | None:
        with self._gpu_guard:
            return self._last_gpu()

    def gpu_reading(self) -> dict | None:
        """None also while the last figures only stand in for an answer that did not come."""
        with self._gpu_guard:
            value = self._last_gpu()
            return None if self._gpu_failed_once else value

    def _last_gpu(self) -> dict | None:
        checked, value, error = self._gpu
        if checked and time.monotonic() - checked < (GPU_RETRY_SECONDS if error else GPU_EVERY_SECONDS):
            if error:
                raise error.with_traceback(None)
            return value
        try:
            value, error, self._gpu_failed_once = self.read_gpu(), None, False
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            log.warning("The graphics card did not answer: %s: %s", type(e).__name__, e)
            if value is None or self._gpu_failed_once:
                value, error = None, e
            else:
                self._gpu_failed_once = True  # one slow answer is common, so the last figures stay
        self._gpu = (time.monotonic(), value, error)
        if error:
            raise error
        return value

    def read_gpu(self) -> dict | None:
        try:
            line = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                check=True,
                timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout.splitlines()[0]
        except FileNotFoundError:
            return None  # no NVIDIA card on this machine
        except IndexError:
            raise ValueError("nvidia-smi listed no graphics card") from None
        name, util, used, total = (x.strip() for x in line.split(","))
        return {"name": name, "util": int(util), "used": int(used), "total": int(total)}


def working_on(tail: dict) -> str | None:
    """None if there is no transcript to say."""
    return (tail["activity"] or "Thinking") if tail else None


def after_turn(w: dict, leading: bool, shell: bool = False) -> None:
    """For someone whose turn is over but who is not done: something they started is still running."""
    w["still"] = True
    if leading:
        w["activity"] = "Waiting for its subagents"
    elif shell:
        w["activity"] = "Waiting for a background command"
    else:
        w["activity"] = "Turn over, not closed yet"


def codex_name(row) -> str:
    """Older databases have no name column, only the title, which is the whole first message."""
    name = row["name"] if "name" in row.keys() else None
    return name or row["title"] or row["agent_nickname"] or "Codex"


def command_line(p: psutil.Process, name: str) -> list[str]:
    """ComfyUI is often started from inside its folder, so a bare main.py gets the folder in front."""
    try:
        found = p.cmdline()
        if script_of(found).removeprefix("./") != "main.py":
            return found
        return [str(Path(p.cwd(), a)) if a.replace("\\", "/").removeprefix("./") == "main.py" else a for a in found]
    except psutil.AccessDenied:
        log.warning("No access to the command line of %s (pid %s)", name, p.pid)
        return []


def script_of(cmdline: list[str]) -> str:
    return next((a for a in cmdline[1:] if not a.startswith("-")), "").replace("\\", "/")


def parent_pid(pid: int) -> int | None:
    p = listing.recent().get(pid)
    return p.parent if p else None


def has_shell(pid: int) -> bool:
    """Whether this process has a shell child, other than the MCP servers it opens as it starts."""
    running = listing.recent()
    if pid not in running:
        return False
    began = running[pid].created
    return any(c.parent == pid and c.name in SHELLS and c.created - began > MCP_START_SECONDS for c in running.values())


def top_boss(id: str, bosses: dict[str, str]) -> str:
    seen = set()
    while id in bosses and id not in seen:
        seen.add(id)
        id = bosses[id]
    return id


def duration(seconds: float) -> str:
    minutes = int(seconds // 60)
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h"


def reports_to_itself(w: dict, present: dict[str, dict]) -> bool:
    boss, seen = w["parent"], set()
    while boss in present and boss != w["id"] and boss not in seen:
        seen.add(boss)
        boss = present[boss]["parent"]
    return boss == w["id"]


def place_under(workers: list[dict], bosses: dict[str, str], present: set[str]) -> list[dict]:
    """Give each worker the nearest boss who is here. One with none stands alone."""
    out = []
    for w in workers:
        boss, seen = bosses.get(w["id"]), {w["id"]}
        while boss and boss not in present and boss not in seen:
            seen.add(boss)
            boss = bosses.get(boss)
        out.append(w | {"parent": boss} if boss and boss not in seen else w)
    return out


def opencode_step(db: Path, session: str) -> tuple[str, str, str | None]:
    """State, activity and note for a busy session, from the newest reply's parts."""
    newest = opencode_messages(db, session, 1, "assistant")
    parts = newest[0][1].get("content") or [] if newest else []
    running = [p for p in parts if p["type"] == "tool" and p["state"]["status"] == "running"]
    if any(p["name"] == "question" for p in running):
        return "waiting", "Asking you a question", None
    if running:
        _, title, _ = describe_opencode(running[-1]["name"], running[-1]["state"].get("input") or {})
        return "working", title, OPENCODE_NOTE
    return "working", "Thinking", None


def runner_busy(cmdline: list[str]) -> bool | None:
    """Whether Ollama's model process is answering a request; None if it does not say."""
    if "--port" not in cmdline:
        return None
    try:
        slots = fetch_json(f"http://127.0.0.1:{int(cmdline[cmdline.index('--port') + 1])}/slots")
        return any(s["is_processing"] for s in slots)
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        log.warning("Ollama's model process did not report its activity: %s", e)
        return None


def workflow_finished(journal: Path) -> set[str]:
    if not journal.exists():
        return set()
    done = set()
    with open_shared(journal) as f:
        lines = f.read().split(b"\n")  # not splitlines: a result may hold other characters that count as line ends
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            if n == len(lines):
                break  # still being written
            raise
        if entry.get("agentId"):
            (done.discard if entry["type"] == "started" else done.add)(entry["agentId"])
    return done


def workflow_over(record: Path, folder: Path) -> bool:
    """A run's record is written when it completes, fails or is stopped. Its agents get no finish marker if stopped.

    A resumed run keeps its record and writes to the journal again, so an older record does not count.
    """
    journal = folder / "journal.jsonl"
    return record.exists() and journal.exists() and record.stat().st_mtime >= journal.stat().st_mtime


def is_dismissed(w: dict, dismissed: dict[str, int | None]) -> bool:
    return w["id"] in dismissed and w["state"] == "idle" and w["since"] == dismissed[w["id"]]


def is_locked(path: Path) -> bool:
    """Codex holds a byte-range lock on each loaded thread; Windows refuses reads of a locked range."""
    try:
        with open_shared(path) as f:
            f.read(1)
    except PermissionError:
        return True
    except FileNotFoundError:
        return False
    return False
