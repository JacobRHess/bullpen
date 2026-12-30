"""The AIs on other computers that this user can log in to with SSH: who is there, and how to talk to them.

~/.bullpen/computers.json lists them: [{"name": "EVO", "ssh": "evo"}]. ssh is a host of ~/.ssh/config that needs no
password. One connection per computer stays open. _helper.py runs at its other end, and the port of Ollama there is
reached through it, so nothing goes over the network unencrypted and nothing has to be opened or installed there.

What the other computer says is not trusted: it may be one that is meant to be broken into. It chooses no path on
this PC, names and sizes are bounded, and nothing it says is ever run.

Transcripts of running sessions are copied to ~/.bullpen/far/<computer>, laid out as they are at home, so that they are
read by the same code. They go away with their sessions.
"""

import base64
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Callable
from datetime import datetime
from functools import partial
from pathlib import Path

from bullpen.answer.service import Unavailable
from bullpen.clock import time_of_day
from bullpen.collect import REMOTE, Collector, opencode_step, worker
from bullpen.crew.reach import CannotReach, Note, Ollama
from bullpen.files import opencode_messages
from bullpen.manager.manager import stop
from bullpen.one_desk import conversation

from . import progress
from .desks import MOST_LINE, CannotStart, ClaudeDesk, Desk, OpenCodeChat, OpenCodeDesk, OpenCodeWindow
from .more_desks import MoreDesks
from .windows import FarClaudeTerminal, Windows

log = logging.getLogger("bullpen")

HELPER = Path(__file__).with_name("_helper.py")
LOOK_SECONDS = 1.5
PAUSE_SECONDS = 0.3
SLOW_SECONDS = 8
ASKS_YOU = "Needs your permission"
WANTED_SECONDS = 20
FIRST_RETRY_SECONDS = 2
RETRY_SECONDS = 10
LONGEST_RETRY_SECONDS = 300
MEASURE_SECONDS = 4
MAIL_SECONDS = 5
ANSWER_SECONDS = 25
MOST_COPIED = 1 << 30
MOST_PEOPLE = 60
CROWDED = 90
MAX_NAME = 120
SSH = (
    "-T",
    "-o",
    "BatchMode=yes",
    "-o",
    "ConnectTimeout=5",
    "-o",
    "ServerAliveInterval=5",
    "-o",
    "ServerAliveCountMax=2",
)
SESSION, OPENCODE_SESSION = ClaudeDesk.form, OpenCodeDesk.form
COPIED = re.compile(
    rf"({SESSION.pattern})/(|(?:subagents/(?:workflows/)?(?:[\w-]{{1,80}}/)?(?:agent-[\w-]{{1,80}}|journal)"
    r"|workflows/[\w-]{1,80})(?:\.meta)?\.jsonl?)",
    re.A,
)
MODEL = re.compile(r"[\w.:/-]{1,120}", re.A)
SOURCES = {
    "claude": "Claude Code",
    "ollama": "Ollama",
    "opencode": "OpenCode",
    "comfyui": "ComfyUI",
    "turns": "turns on the graphics chip",
    "machine": "load",
    "system": "processor and memory",
}
OPEN_IT = (
    "This one runs on {name} through Remote Control. Open it in Claude to answer its questions or write to it, here or "
    "in the Claude app on your phone."
)
WATCHED = (
    'This one has no window on {name} that Bullpen could write into. Write to the desk "Claude on {name}" instead.'
)
NOT_YET = (
    "Bullpen cannot write into the Claude windows on {name} yet. The README says how to set that up, under Another "
    'computer. Until then write to the desk "Claude on {name}", or go to that window.'
)
REOPEN = (
    "This window was opened without Bullpen, so nothing can be typed into it from here. Close Claude there, open a new "
    "terminal and run {command}. The conversation goes on, and from then on you can write to it here."
)
DOOR = re.compile(r"\d{1,10}-\d{1,10}", re.A)
NO_WAY = {
    "opencode": 'This OpenCode window on {name} has no conversation yet. Write to "OpenCode on {name}" instead.',
    "comfyui": "Bullpen shows whether ComfyUI on {name} is busy, but cannot give it pictures to make yet.",
}
MODELS = "Bullpen chats with the model on {name}. It knows only what you told it from here."


class CannotLook(CannotStart):
    """The other computer does not answer, and the text says why."""


def computers(home: Path) -> list["Computer"]:
    file = home / ".bullpen" / "computers.json"
    if not file.exists():
        return []
    found = json.loads(file.read_text(encoding="utf-8"))
    names = [(c["name"], c["ssh"]) for c in found]
    for name, ssh in names:
        if not re.fullmatch(r"[A-Za-z0-9][\w -]{0,30}", name, re.A) or not re.fullmatch(r"\w[\w.@-]{0,80}", ssh, re.A):
            raise ValueError(f"{file}: name and ssh must be plain names")
    all = [Computer(name, ssh, home) for name, ssh in names]
    if len({c.slug for c in all}) < len(all):
        raise ValueError(f"{file}: two computers have the same name")
    return all


def share(value) -> float:
    if type(value) not in (int, float) or not 0 <= value <= 100:
        raise ValueError("a share is not between 0 and 100")
    return value


def memory(found: dict) -> dict:
    used, total = found["used"], found["total"]
    if type(used) is not int or type(total) is not int or not 0 <= used <= total or not 0 < total < 1 << 50:
        raise ValueError("an odd amount of memory")
    return {"used": used, "total": total}


def chip_load(found: dict) -> dict:
    return {"busy": int(share(found["busy"]))} | memory(found)


def system_load(found: dict) -> dict:
    return {"cpu": None if found["cpu"] is None else share(found["cpu"])} | memory(found)


class Copies(Collector):
    """Reads the copied sessions. Their processes run elsewhere, so what the other side said of them counts."""

    def __init__(self, home: Path):
        super().__init__(home)
        self.shells: set[int] = set()

    def has_shell(self, pid: int) -> bool:
        return pid in self.shells


class Computer:
    """start is replaceable for tests: it takes a command for the other computer and gives a Popen."""

    def __init__(self, name: str, ssh: str, home: Path, start: Callable | None = None):
        self.name, self.ssh = name, ssh
        self.slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        self.folder = home / ".bullpen" / "far" / self.slug
        self.start = start or self._ssh
        self.ollama = Ollama()
        self.transcripts: dict[str, Path] = {}
        self.machine: dict | None = None
        # When, the graphics chip, and the processor and memory. One tuple, so that a reader never gets half of two.
        self.measured: tuple[float, dict | None, dict | None] = (0.0, None, None)
        self._measures = False
        # A Postman, if mail between the agents is to be carried there.
        self.mail = None
        self._carried = 0.0
        self.faults: list[str] = []
        self._copies = Copies(self.folder)
        self._have: dict[str, list[int]] = {}
        self._stamps: dict[str, list] = {}
        self._jobs: list | None = None
        self._pictures: dict | None = None
        self._runs: dict[str, progress.Runs] = {}
        self._chats: dict[str, progress.Chat] = {}
        # The OpenCode chats that are at work as of this look: worker, model, and the passage that is being written.
        self._at_work: list[tuple[dict, str, str | None]] = []
        self._workers: list[dict] | None = None
        self._trouble = ""
        # When it last said who is there, and since when a question to it is open.
        self._seen: float | None = None
        self._asking: float | None = None
        self._link: subprocess.Popen | None = None
        self._more = False
        self._wanted, self._thread, self._closed = 0.0, None, threading.Event()
        self._guard = threading.Lock()
        kept = home / ".bullpen"
        self.claude = ClaudeDesk(name, self.start, kept / f"far-{self.slug}.json")
        self.opencode = OpenCodeDesk(name, self.start, kept / f"far-{self.slug}.opencode.json")
        self.more = MoreDesks(name, self.slug, self.start, kept)
        self.desks = {d.id: d for d in (self.claude, self.opencode)} | self.more.desks
        self.windows: dict[str, OpenCodeWindow | OpenCodeChat] = {}
        self.claudes = Windows(name, self.start)
        # Whether `claude` there goes through the go-between, and the processes that have a window without it.
        self._between, self._shut = False, set()

    # Who is there -------------------------------------------------------------------------------------

    def workers(self) -> list[dict]:
        """As of the last look, at once. Looks go on by themselves for as long as somebody asks."""
        self._wanted = time.monotonic()
        self._begin()
        asking = self._asking
        if trouble := self._trouble:
            raise CannotLook(trouble + self._last_seen())
        if asking is not None and time.monotonic() - asking > SLOW_SECONDS:
            raise CannotLook(f"{self.name} is slow to answer.{self._last_seen()}")
        return [w | {"detail": dict(w["detail"])} for w in self._workers or []]

    def _last_seen(self) -> str:
        if self._seen is None:
            return ""
        at = datetime.fromtimestamp(self._seen)
        day = "" if at.date() == datetime.now().date() else f" on {at:%B} {at.day}"
        return f" It was last seen at {time_of_day(at)}{day}, and what is shown of it is from then."

    def measure(self) -> None:
        """From now on its load is read also while nobody asks who is there."""
        self._measures = True
        self._begin()

    def _begin(self) -> None:
        with self._guard:
            if self._thread is None and not self._closed.is_set():
                self._thread = threading.Thread(target=self._watch, name=f"bullpen-far-{self.slug}", daemon=True)
                self._thread.start()

    def close(self) -> None:
        self._closed.set()
        for desk in (*self.desks.values(), *self.windows.values()):
            desk.close()
        self.claudes.close()
        if self._link:
            stop(self._link)

    def _watch(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)
        failed, failures = 0.0, 0
        while not self._closed.is_set():
            pause = PAUSE_SECONDS
            wanted = time.monotonic() - self._wanted < WANTED_SECONDS
            # With nobody at the page there is no hurry, and it may be off all night.
            if wanted:
                rest = min(RETRY_SECONDS, FIRST_RETRY_SECONDS * 2 ** (failures - 1))
            else:
                rest = min(LONGEST_RETRY_SECONDS, RETRY_SECONDS * 2**failures)
            if failures and time.monotonic() - failed < rest:
                pass
            elif wanted or self._mail_is_due() or self._load_is_due():
                self._asking = time.monotonic()
                try:
                    if wanted:
                        pause = 0 if self._look() else pause
                    elif self._load_is_due():
                        self._look_at_load()
                    if self._mail_is_due():
                        self._carry_mail()
                    self._trouble, failures = "", 0
                except Exception as e:  # said on the page, and tried again
                    trouble = str(e) if isinstance(e, CannotLook) else f"{type(e).__name__}: {e}"
                    if trouble != self._trouble and not self._closed.is_set():
                        log.warning("%s could not be looked at: %s: %s", self.name, type(e).__name__, e)
                    self._trouble, self.machine = trouble, None
                    if self.mail:
                        self.mail.lost(self.slug, trouble)
                    self._hang_up()
                    failed, failures = time.monotonic(), min(failures + 1, 10)
                self._asking = None
            self._closed.wait(pause)

    def _look(self) -> bool:
        """True if there is more to copy right away."""
        # It answers as soon as something there changes, and at the latest after the usual time.
        wait = LOOK_SECONDS - PAUSE_SECONDS if self._link and not self._more else 0
        link = self._link or self._connect()
        ask = {"wait": wait} | {"keep": [d.session for d in self._of("claude") if d.used], "have": self._have}
        ask |= {"opencode": self._stamps, "opencode_desk": self.opencode.session, "comfyui": self._jobs}
        ask["opencode_more"] = [d.session for d in self._of("opencode") if d.used and d is not self.opencode]
        answer = self._ask(link, ask)
        self._more = more = self._take_files(answer.get("claude") or {})
        if more and self._workers is None:
            return True  # the first picture has everybody in it
        self._workers = self._everybody(answer)
        self._seen = time.time()
        return more

    def _load_is_due(self) -> bool:
        return self._measures and time.monotonic() - self.measured[0] >= MEASURE_SECONDS

    def carry(self, mail) -> None:
        """From now on mail goes back and forth, also while nobody asks who is there."""
        self.mail = mail
        self._begin()

    def _mail_is_due(self) -> bool:
        return self.mail is not None and time.monotonic() - self._carried >= MAIL_SECONDS

    def _carry_mail(self) -> None:
        self._carried = time.monotonic()
        if (ask := self.mail.ask(self.slug)) is None:
            return
        answer = self._ask(self._link or self._connect(), {"only": "mail", "computer": self.slug, "mail": ask})
        self.mail.heard(self.slug, answer.get("mail"), str((answer.get("errors") or {}).get("mail") or "")[:200])

    def _look_at_load(self) -> None:
        answer = self._ask(self._link or self._connect(), {"only": "load"})
        self._weigh(answer, [])

    def _ask(self, link: subprocess.Popen, ask: dict) -> dict:
        self._write(link, json.dumps(ask) + "\n")
        answer = self._answer(link)
        if not isinstance(answer, dict):
            raise CannotLook("It answered with something else than expected.")
        return answer

    def _weigh(self, answer: dict, faults: list[str]) -> None:
        found = {}
        for source, read in (("machine", chip_load), ("system", system_load)):
            try:
                found[source] = read(answer[source]) if answer.get(source) is not None else None
            except Exception as e:  # odd figures must not hide who is there
                found[source] = None
                faults.append(f"{SOURCES[source]}: {type(e).__name__}: {e}")
        self.machine = found["machine"]
        self.measured = (time.monotonic(), found["machine"], found["system"])

    def _connect(self) -> subprocess.Popen:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        code = HELPER.read_text(encoding="ascii")
        run = f"exec python3 -I -u -c 'import sys;exec(sys.stdin.read({len(code)}))'"
        self._stamps, self._jobs, self._more = {}, None, False
        self._link = link = self.start(run, port)
        self.ollama.url = f"http://127.0.0.1:{port}"
        self._write(link, code)
        return link

    def _ssh(self, command: str, port: int | None = None) -> subprocess.Popen:
        exe = shutil.which("ssh")
        if not exe:
            raise CannotLook("The ssh command was not found on this PC.")
        forward = ("-o", "ExitOnForwardFailure=yes", "-L", f"127.0.0.1:{port}:127.0.0.1:11434") if port else ()
        return subprocess.Popen(
            [exe, *SSH, *forward, self.ssh, command],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def _write(self, link: subprocess.Popen, text: str) -> None:
        try:
            link.stdin.write(text.encode())
            link.stdin.flush()
        except OSError:
            raise CannotLook(self._last_words(link)) from None

    def _answer(self, link: subprocess.Popen):
        late = threading.Timer(ANSWER_SECONDS, stop, [link])
        late.start()
        try:
            line = link.stdout.readline(MOST_LINE)
        finally:
            late.cancel()
        if not line.endswith(b"\n"):
            raise CannotLook(self._last_words(link))
        return json.loads(line)

    def _last_words(self, link: subprocess.Popen) -> str:
        stop(link)
        said = link.stderr.read(4000).decode("utf-8", "replace").strip().splitlines()
        return f"{self.name} does not answer. {said[-1][:200] if said else ''}".strip()

    def _hang_up(self) -> None:
        link, self._link = self._link, None
        if link:
            stop(link)

    # Copies of the transcripts ------------------------------------------------------------------------

    def _path(self, key: str) -> Path | None:
        """The place for a copy. The name comes from the other computer, so only known shapes have one."""
        found = COPIED.fullmatch(key)
        if not found:
            return None
        session, rest = found.groups()
        folder = self.folder / ".claude" / "projects" / "far"
        return folder / session / rest if rest else folder / f"{session}.jsonl"

    def _take_files(self, found: dict) -> bool:
        for key, at, stamp, data in found.get("files") or []:
            path, data = self._path(key), base64.b64decode(data, validate=True)
            if path is None:
                self._have[key] = [at + len(data), stamp]  # or it would be sent again each time
                continue
            if at + len(data) > MOST_COPIED:
                raise CannotLook("One of its transcripts is too large to read.")
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "r+b" if at else "wb") as f:
                f.seek(at)
                f.write(data)
            os.utime(path, ns=(stamp, stamp))
            self._have[key] = [at + len(data), stamp]
        if (present := found.get("present")) is not None:
            for key in self._have.keys() - set(present):
                del self._have[key]
                if path := self._path(key):
                    path.unlink(missing_ok=True)
        return bool(found.get("more"))

    # From what it said to workers ---------------------------------------------------------------------

    def _everybody(self, answer: dict) -> list[dict]:
        found, transcripts = {}, {}
        self._at_work = []
        errors = answer.get("errors") or {}
        self.faults = faults = [f"{SOURCES.get(k, 'something')}: {str(v)[:200]}" for k, v in errors.items()]
        for source, read in (
            ("claude", self._claude),
            ("opencode", self._opencode),
            ("ollama", self._ollama),
            ("comfyui", partial(self._comfyui, answer.get("turns"))),
        ):
            if answer.get(source) is None:
                continue
            try:
                found[source] = read(answer[source], transcripts)
            except Exception as e:  # one program that says something odd must not hide the others
                log.warning("%s on %s: %s: %s", source, self.name, type(e).__name__, e)
                faults.append(f"{SOURCES[source]}: {type(e).__name__}: {e}")
        try:
            self._follow(answer)
        except Exception as e:
            faults.append(f"how far the chats are: {type(e).__name__}: {e}")
        self._weigh(answer, faults)
        self.transcripts = transcripts
        found = [w for source in ("claude", "ollama", "opencode", "comfyui") for w in found.get(source, [])]
        # First in their room, because they are the ones that answer.
        found.sort(key=lambda w: w["id"].rpartition(":")[2] not in self.desks)
        return found[:MOST_PEOPLE]

    def _of(self, kind: str) -> list[Desk]:
        return [d for d in self.desks.values() if d.kind == kind]

    def open_desk(self, kind: str, folder: str) -> str:
        """Somebody new in a project folder there. Gives the id that messages go to. Raises NoDesk."""
        desk = self.more.open(kind, folder)
        self.desks = {**self.desks, desk.id: desk}
        # Until the next look, or nobody could write to it yet.
        self._workers = [*(self._workers or []), self._at_desk(desk)]
        return self.id(desk.id)

    def put_desk_away(self, id: str) -> str:
        desk = self.more.put_away(id.split(":", 2)[2])
        self.desks = {k: d for k, d in self.desks.items() if d is not desk}
        self._workers = [w for w in self._workers or [] if w["id"] != id]
        return desk.name

    def _at_desk(self, desk: Desk) -> dict:
        """door says that it can be written to, whatever its id looks like."""
        return self._here(desk.worker()) | ({"door": True} if desk.id in self.more.desks else {})

    def id(self, id: str) -> str:
        return f"far:{self.slug}:{id}"

    def _here(self, w: dict) -> dict:
        w = w | {"id": self.id(w["id"]), "name": " ".join(str(w["name"]).split())[:MAX_NAME], "place": self.name}
        if "parent" in w:
            w["parent"] = self.id(w["parent"])
        w["detail"] = {"computer": self.name} | w["detail"]
        return w

    def _claude(self, found: dict, transcripts: dict) -> list[dict]:
        folder = self.folder / ".claude" / "sessions"
        folder.mkdir(parents=True, exist_ok=True)
        procs, mine, doors, shut = {}, {}, {}, set()
        desks = {f"claude:{d.session}": d for d in self._of("claude")}
        for s in found["sessions"]:
            if not SESSION.fullmatch(s["sessionId"]):
                raise ValueError("a session has an odd id")
            pid, at = int(s["pid"]), int(s["startedAt"])
            procs[pid] = {"pid": pid, "name": "claude", "create_time": at / 1000, "cmdline": []}
            if desk := desks.get(f"claude:{s['sessionId']}"):
                mine[f"claude:{s['sessionId']}"] = desk.id
            if type(s.get("promptedAt", 0)) is not int:
                raise ValueError("a session has an odd time")
            if door := s.get("door"):
                place, ticks = door
                if not DOOR.fullmatch(place) or not (ticks.isascii() and ticks.isdecimal()):
                    raise ValueError("a window has an odd name")
                doors[pid] = (place, ticks)
            elif s.get("window"):
                shut.add(pid)
            text = json.dumps(s | {"pid": pid, "startedAt": at})
            file = folder / f"{pid}.json"
            if not file.exists() or file.read_text(encoding="utf-8") != text:
                file.write_text(text, encoding="utf-8")
        for file in folder.glob("*.json"):
            if int(file.stem) not in procs:
                file.unlink()
        self._copies.shells = {int(s["pid"]) for s in found["sessions"] if s["shell"]}
        self._copies._faults = []
        self.claudes.doors, self._shut, self._between = doors, shut, bool(found.get("between"))
        workers = [w for w in self._copies.claude(procs) if conversation(w["id"]) not in mine]
        workers = [
            w | {"door": True} if w["id"].startswith("claude:") and w["detail"].get("pid") in doors else w
            for w in workers
        ]
        for s in found["sessions"]:
            if (remote := s.get("bridgeSessionId")) is None:
                continue
            if not REMOTE.fullmatch(remote):
                raise ValueError("a session has an odd address in Claude")
            id = f"claude:{s['sessionId']}"
            workers = [
                w | {"page": f"https://claude.ai/code/{remote}"} if conversation(w["id"]) == id else w for w in workers
            ]
        self.faults += self._copies._faults
        if found["installed"]:
            workers = [
                w | {"parent": boss} if (boss := mine.get(conversation(w.get("parent", "")))) else w for w in workers
            ]
        out = [self._here(w) for w in workers]
        if found["installed"]:
            out += [self._at_desk(d) for d in desks.values()]
        # Codex there shows only at the desks that the user opened.
        out += [self._at_desk(d) for d in self._of("codex")]
        transcripts |= {self.id(id): path for id, path in self._copies.transcripts.items() if path.exists()}
        for desk in desks.values():
            if (own := self._path(f"{desk.session}/")) and own.exists():
                transcripts[self.id(desk.id)] = own
        return out

    def _ollama(self, found: list, transcripts: dict) -> list[dict]:
        out, found = [], found[:MOST_PEOPLE]
        for gone in self._runs.keys() - {m["name"] for m in found}:
            del self._runs[gone]
            progress.file_for(self.folder, f"ollama:{gone}").unlink(missing_ok=True)
        for m in found:
            if not MODEL.fullmatch(m["name"]):
                raise ValueError("a model has an odd name")
            runs = self._runs.setdefault(m["name"], progress.Runs())
            # One that did not say whether it is at work may well still be.
            if not m["loaded"] or m["busy"] is not None:
                steps = runs.look(m.get("slot"), self._whose(m["name"]))
                if steps is not None:
                    progress.write(self.folder, f"ollama:{m['name']}", steps)
            state, activity = ("idle", "Not loaded")
            if m["loaded"]:
                state, activity = {
                    True: ("working", "Generating"),
                    False: ("open", "Loaded and ready"),
                    None: ("open", "Loaded, activity not visible"),
                }[m["busy"]]
            if m.get("loading"):
                state, activity = "working", "Being loaded"
            memory = f"{int(m['memory']) / 2**30:.1f} GB" if m["loaded"] else None
            size = f"{int(m['size']) / 2**30:.1f} GB"
            detail = {"tool": "Ollama", "gpu_memory": memory, "size": size}
            out.append(self._here(worker(f"ollama:{m['name']}", "ollama", m["name"], state, None, activity, **detail)))
        return out

    def _whose(self, model: str) -> str:
        names = self._with(model)
        return f' for "{names[0]}"' if len(names) == 1 else ""

    def _with(self, model: str) -> list[str]:
        """The chats that this model may be answering now. With several nobody can tell which one it is."""
        plain = model.removesuffix(":latest")
        return [w["name"] for w, of, _ in self._at_work if of.removesuffix(":latest") == plain]

    def _follow(self, answer: dict) -> None:
        """Gives each chat what the model says about how far it is."""
        turns = answer.get("turns") or {}
        held = turns.get("chats_wait") is True and turns.get("pictures_run") is True
        models = {m["name"].removesuffix(":latest"): m for m in answer.get("ollama") or []}
        here = {w["id"] for w, _, _ in self._at_work}
        self._chats = {id: chat for id, chat in self._chats.items() if id in here}
        for w, model, writing in self._at_work:
            m = models.get(model.removesuffix(":latest"))
            runs = self._runs.get(m["name"]) if m and len(self._with(model)) == 1 else None
            chat = self._chats.setdefault(w["id"], progress.Chat())
            loading = bool(m and m.get("loading"))
            stage, steps = chat.look(writing, runs and runs.now, loading, bool(m) and held)
            progress.write(self.folder, w["id"].split(":", 2)[2], steps)
            if stage and w["activity"] == "Thinking":
                w["activity"] = stage

    def _opencode(self, found: dict, transcripts: dict) -> list[dict]:
        folder = self.folder / "opencode"
        folder.mkdir(parents=True, exist_ok=True)
        out, subs, here = [], [], set()
        desks = {d.session: d for d in self._of("opencode") if d.session}
        for s in found["sessions"]:
            if not OPENCODE_SESSION.fullmatch(s["id"]):
                raise ValueError("a session has an odd id")
            path = folder / f"{s['id']}.json"
            if s["messages"] is not None:
                path.write_text(json.dumps(s["messages"]), encoding="utf-8")
                self._stamps[s["id"]] = s["stamp"]
            here.add(s["id"])
            model, doing = str(s["model"] or "")[:MAX_NAME], ("idle", None, None)
            if s["busy"]:
                doing = opencode_step(path, s["id"])
            if own := desks.get(s["id"]):
                transcripts[self.id(own.id)] = path
                if doing[1] == "Thinking":
                    desk = {"id": self.id(own.id), "name": own.name, "activity": None}
                    self._at_work.append((desk, model, self._writing(path)))
                continue
            if (boss := s.get("parent_id")) is not None:
                if not OPENCODE_SESSION.fullmatch(boss):
                    raise ValueError("a session has an odd id")
                boss = desks[boss].id if boss in desks else f"opencode:{boss}"
                subs.append(self._chat(s, *doing, path, {"parent": self.id(boss)}))
                transcripts[subs[-1]["id"]] = path
                continue
            port = s["port"] if type(s["port"]) is int and 0 < s["port"] < 65536 else None
            window, kind = self.windows.get(s["id"]), OpenCodeWindow if port else OpenCodeChat
            if window is None or (type(window) is not kind and not window.busy):
                window = self.windows[s["id"]] = kind(self.name, self.start, s["id"])
            if isinstance(window, OpenCodeWindow):
                window.port = port or window.port
            else:
                window.folder, window.working = str(s["directory"]), bool(s["busy"])
            window.agent = s["agent"] and str(s["agent"])[:MAX_NAME]
            asks = isinstance(window, OpenCodeChat) and window.waiting()
            if asks:
                doing = ("waiting", ASKS_YOU, None)
            elif window.busy and not s["busy"]:
                doing = ("working", "Thinking", None)
            out.append(self._chat(s, *doing, path, {"door": True}))
            transcripts[out[-1]["id"]] = path
        windows = len(out)
        if found["installed"]:
            out += [self._at_desk(d) for d in self._of("opencode")]
        for file in folder.glob("*.json"):
            if file.stem not in here:
                file.unlink()
                self._stamps.pop(file.stem, None)
        for gone in [k for k, w in self.windows.items() if k not in here and not w.busy]:
            del self.windows[gone]
        for n in range(max(0, min(int(found["windows"]), 9) - windows)):
            name, started = "OpenCode, no conversation yet", int(found["started"])
            out.append(self._here(worker(f"opencode:window{n}", "opencode", name, "idle", started=started)))
            out[-1]["transcript"] = False
        seen = {w["id"] for w in out}
        return out + [w for w in subs if w["parent"] in seen or w["parent"] in {x["id"] for x in subs}]

    def _chat(self, s: dict, state: str, activity: str | None, note: str | None, path: Path, more: dict) -> dict:
        model = s["model"] and str(s["model"])[:MAX_NAME]
        since = s.get("asked") if state != "idle" else None
        w = worker(
            f"opencode:{s['id']}",
            "opencode",
            s["title"] or "OpenCode session",
            state,
            int(since or s["time_updated"]),
            activity,
            started=int(s["time_created"]),
            tool="OpenCode",
            model=model,
            folder=s["directory"],
            note=note,
        )
        w = self._here(w) | more
        if activity == "Thinking":
            self._at_work.append((w, model or "", self._writing(path)))
        return w

    @staticmethod
    def _writing(path: Path) -> str | None:
        """The kind of passage that the newest reply has begun. Its words only come once it is whole."""
        [(_, newest)] = opencode_messages(path, "", 1, None) or [(None, {})]
        last = (newest.get("content") or [{}])[-1]
        times = last.get("time") or {}
        return last["type"] if times.get("created") and not times.get("completed") else None

    def _comfyui(self, turns: dict | None, found: dict, transcripts: dict) -> list[dict]:
        busy, waiting, bar = int(found["running"]), int(found["waiting"]), found.get("bar")
        held = bool(turns and turns["pictures_run"] is False)
        making = "Waiting for the graphics chip" if held else f"Making an image{progress.how_far(bar)}"
        activity = (making + (f", {waiting} queued" if waiting else "")) if busy else "Queue empty"
        state, started = "working" if busy else "idle", int(found["started"] * 1000)
        if found.get("jobs"):
            progress.picture_steps(found["jobs"])  # odd ones are refused before they are kept
            self._pictures, self._jobs = found["jobs"], found["stamp"]
        if self._pictures:
            progress.write(self.folder, "comfyui", progress.picture_steps(self._pictures, bar, waiting, held))
        w = worker("comfyui", "comfyui", "ComfyUI", state, None, activity, tool="ComfyUI", started=started)
        return [self._here(w)]

    # Talking ------------------------------------------------------------------------------------------

    def no_way(self, worker: dict) -> str:
        source, _, rest = worker["id"].split(":", 2)[2].partition(":")
        if worker["id"].split(":", 2)[2] in self.desks or source == "ollama":
            return ""
        if source == "opencode" and rest in self.windows:
            return ""
        if source == "claude" and worker.get("door"):
            return ""
        if command := self.command(worker):
            return (REOPEN if self._between else NOT_YET).format(name=self.name, command=command)
        if worker.get("page"):
            return OPEN_IT.format(name=self.name)
        return NO_WAY.get(source, WATCHED).format(name=self.name)

    def command(self, worker: dict) -> str:
        """What to run there so that Bullpen can write to this one, or an empty text if nothing would help."""
        source, _, rest = worker["id"].split(":", 2)[2].partition(":")
        if source != "claude" or worker.get("door") or worker["detail"].get("pid") not in self._shut:
            return ""
        return f"claude --resume {rest.partition(':')[0]}"

    def terminal(self, worker: dict, window: int | None) -> FarClaudeTerminal:
        if not worker.get("door"):
            raise Unavailable(self.no_way(worker))
        return FarClaudeTerminal(worker, self.folder, self.claudes, window)

    def pick(self, id: str, pid: int) -> None:
        self._copies.desks.pick(id.split(":", 2)[2], pid)

    def instead(self, worker: dict) -> dict | None:
        """Who there can be written to in place of one that can only be watched."""
        if worker["kind"] not in ("claude", "opencode") or worker.get("page") or not self.no_way(worker):
            return None
        desk = self.id(f"{worker['kind']}-desk")
        return next((w for w in self.workers() if w["id"] == desk), None)

    def _desk(self, id: str) -> Desk | None:
        rest = id.split(":", 2)[2]
        return self.desks.get(rest) or self.windows.get(rest.removeprefix("opencode:"))

    def hint(self, id: str) -> str:
        """What to know before writing to this one."""
        if ":claude-desk" in id or ":codex-desk" in id or not self.machine or self.machine["busy"] < CROWDED:
            return ""
        return f"The graphics chip of {self.name} is {self.machine['busy']}% busy, so this can be slow or fail."

    def how(self, id: str) -> str:
        desk = self._desk(id)
        return (desk.how if desk else MODELS).format(name=self.name)

    def busy(self, id: str) -> bool:
        """Whether an answer to an earlier message from here is still coming."""
        desk = self._desk(id)
        return desk.busy if desk else self.ollama.busy(id.split(":", 3)[3])

    def halt(self, id: str) -> str:
        if desk := self._desk(id):
            return desk.halt()
        source, _, model = id.split(":", 2)[2].partition(":")
        if source != "ollama" or not self.ollama.halt(model):
            raise CannotReach("It is not answering you now, so there was nothing to stop.")
        return "Its answer ends here."

    def ollama_url(self) -> str:
        """Where this PC reaches Ollama there, and whatever lets it take turns with pictures. Raises CannotReach."""
        self._must_answer()
        return self.ollama.url

    def _must_answer(self) -> None:
        if self._trouble or self._link is None:
            raise CannotReach(self._trouble or f"{self.name} has not answered yet.")

    def look(self, id: str) -> dict | None:
        """What loading the model would take, or None if nothing is in the way. Raises CannotReach."""
        source, _, model = id.split(":", 2)[2].partition(":")
        self._must_answer()
        return self.ollama.look(model)[1] if source == "ollama" else None

    def allow(self, id: str, ask: str, yes: bool) -> None:
        desk = self._desk(id)
        if not isinstance(desk, OpenCodeDesk):
            raise CannotReach("It asks for no permission here.")
        desk.allow(ask, yes)

    def tell(self, note: Note, load: bool) -> None:
        source, _, model = note.worker.split(":", 2)[2].partition(":")
        self.look(note.worker)
        if source == "ollama":
            return self.ollama.chat(note, model, load)
        if not (desk := self._desk(note.worker)):
            raise CannotReach("That window is no longer open.")
        desk.tell(note)
