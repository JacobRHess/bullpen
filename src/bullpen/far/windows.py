"""Claude windows on another computer that were started through the go-between of _window.py.

Windows is to such a window what answer/console.py is to one on this PC: read_screen, send_key and send_text, with the
same guards and the same errors. Everything goes through one SSH connection of its own, so that typing never waits for
a look at the office. FarClaudeTerminal is what AnswerService uses for one of them. What the other side says is data:
its rows are bounded and shown only as text.
"""

import json
import re
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from bullpen.answer.console import NAMED_KEYS, ConsoleError
from bullpen.answer.service import ClaudeTerminal, NotConfirmed, Unavailable, _wait
from bullpen.manager.broadcast import _is_tool_result, _plain, _same
from bullpen.manager.manager import stop

from .desks import CannotStart

RELAY = Path(__file__).with_name("_windows.py")
CALL_SECONDS = 12.0
IDLE_SECONDS = 120.0
MOST_LINE = 1 << 20
MOST_ROWS = 500
MOST_COLUMNS = 1000
ARRIVES_SECONDS = 12.0
# What the go-between can say, and the word for it here.
CODES = {
    word: word
    for word in (
        "busy changed gone helper_failed no_paste pending refused replaced stopped timeout typing unstable".split()
    )
} | {"not_allowed": "turned_away"}
ODD = re.compile(r"[\x00-\x1f\x7f-\x9f]")


class Windows:
    """start is that of a Computer: it takes a command for the other computer and gives a Popen."""

    def __init__(self, name: str, start: Callable):
        self.name, self.start = name, start
        # {pid of a Claude: (the name of its door, when it was started, as the other computer counts)}
        self.doors: dict[int, tuple[str, str]] = {}
        self._link: subprocess.Popen | None = None
        self._guard = threading.Lock()
        self._used, self._closed = 0.0, False
        self._tidy: threading.Thread | None = None

    def read(self, pid: int) -> tuple[list[str], dict]:
        """The rows on its screen, and what Claude says of its conversation at that moment."""
        answer = self._call(pid, {"op": "read"})
        rows, session = answer.get("rows"), answer.get("session")
        good = isinstance(rows, list) and 0 < len(rows) <= MOST_ROWS and all(isinstance(r, str) for r in rows)
        if not good or max(map(len, rows)) > MOST_COLUMNS * 8 or not isinstance(session, dict):
            raise ConsoleError("helper_failed", "an odd answer")
        return [ODD.sub("\ufffd", r) for r in rows], session

    def read_screen(self, pid: int, created: str, idle: bool = False) -> list[str]:
        return self.read(pid)[0]

    def send_key(self, pid: int, created: str, name: str, guard: dict) -> None:
        if name not in NAMED_KEYS and not (len(name) == 1 and name in "123456789"):
            raise ValueError(f"unknown key {name!r}")
        self._send(pid, {"key": name}, guard)

    def send_text(self, pid: int, created: str, text: str, guard: dict) -> None:
        self._send(pid, {"text": text}, guard)

    def _send(self, pid: int, what: dict, guard: dict) -> None:
        # The other side knows itself which file is that of this Claude. A path is not for this PC to say.
        fields = guard["file"]["fields"]
        if self._call(pid, {"op": "send"} | what | {"guard": {"rows": guard["rows"], "fields": fields}}) != {
            "sent": True
        }:
            raise ConsoleError("helper_failed", "an odd answer", True)

    def _call(self, pid: int, request: dict) -> dict:
        if pid not in self.doors:
            raise ConsoleError("gone", "no go-between")
        door, ticks = self.doors[pid]
        sending = request["op"] == "send"
        line = json.dumps({"door": door, "ask": request | {"pid": pid, "ticks": ticks}}) + "\n"
        with self._guard:
            if self._closed:
                raise ConsoleError("gone", "Bullpen is closing")
            wrote = False
            try:
                link = self._link or self._connect()
                late = threading.Timer(CALL_SECONDS, stop, [link])
                late.start()
                try:
                    wrote = True
                    link.stdin.write(line.encode())
                    link.stdin.flush()
                    heard = link.stdout.readline(MOST_LINE)
                finally:
                    late.cancel()
                answer = json.loads(heard) if heard.endswith(b"\n") else None
            except (OSError, ValueError, CannotStart):
                answer = None
            if not isinstance(answer, dict):
                self._hang_up()
                raise ConsoleError("unreachable", self.name, sending and wrote)
            self._used = time.monotonic()
        if (code := answer.get("error")) is not None:
            known = CODES.get(code, "helper_failed") if isinstance(code, str) else "helper_failed"
            raise ConsoleError(known, "", bool(answer.get("may_have_sent")))
        return answer

    def _connect(self) -> subprocess.Popen:
        code = RELAY.read_text(encoding="ascii")
        begin = f'__name__="__main__";exec(sys.stdin.read({len(code)}))'
        link = self.start(f"exec python3 -I -u -c 'import sys;{begin}'")
        link.stdin.write(code.encode())
        link.stdin.flush()
        self._link = link
        if self._tidy is None:
            self._tidy = threading.Thread(target=self._hang_up_later, name="bullpen-far-windows", daemon=True)
            self._tidy.start()
        return link

    def _hang_up_later(self) -> None:
        while True:
            time.sleep(1)
            with self._guard:
                if self._closed or time.monotonic() - self._used > IDLE_SECONDS or self._link is None:
                    self._hang_up()
                    self._tidy = None
                    return

    def _hang_up(self) -> None:
        link, self._link = self._link, None
        if link:
            stop(link)

    def close(self) -> None:
        self._closed = True
        if self._link:
            stop(self._link)


class FarClaudeTerminal(ClaudeTerminal):
    """home is the folder with the copies from that computer, laid out like a home folder."""

    def __init__(self, worker: dict, home: Path, con: Windows, window: int | None = None):
        self._said: dict = {}
        super().__init__({**worker, "id": worker["id"].split(":", 2)[2]}, home, con, window)

    @property
    def key(self) -> tuple:
        return self.con.name, self.pid, self.created

    def _started(self) -> str:
        if self.pid not in self.con.doors:
            raise Unavailable("This window has closed, or it was started without the go-between.")
        return self.con.doors[self.pid][1]

    def _session(self) -> dict:
        """As of the last look at its screen, so that both belong to the same moment."""
        if not self._said:
            self._read()
        if self._said.get("sessionId") != self.session_id:
            raise Unavailable("This terminal has moved on to another conversation.")
        return self._said

    def _read(self) -> list[str]:
        rows, self._said = self.con.read(self.pid)
        return rows

    def has_stopped(self) -> bool:
        self._read()
        return super().has_stopped()

    def write(self, prompt: dict, text: str) -> str:
        path = self._transcript()
        start = path.stat().st_size if path else 0
        sent = super().write(prompt, text)
        if prompt["kind"] == "composer" and not _wait(lambda: self._arrived(start, text), ARRIVES_SECONDS):
            raise NotConfirmed("The text left the box, but it was not seen in the conversation. Look at its window.")
        return sent

    def _transcript(self) -> Path | None:
        return next((self.home / "projects").glob(f"*/{self.session_id}.jsonl"), None)

    def _arrived(self, start: int, text: str) -> bool:
        if (path := self._transcript()) is None:
            return False
        with open(path, "rb") as f:
            f.seek(start if start <= path.stat().st_size else 0)
            lines = f.read().split(b"\n")[:-1]
        return any(_is_from_user(json.loads(line), text) for line in lines if line.strip())


def _is_from_user(entry: dict, text: str) -> bool:
    if entry.get("isSidechain") or entry.get("isMeta"):
        return False
    attachment = entry.get("attachment") or {}
    if attachment.get("type") == "queued_command":
        return _same(_plain(attachment.get("prompt")), text)
    content = (entry.get("message") or {}).get("content")
    return entry.get("type") == "user" and not _is_tool_result(content) and _same(_plain(content), text)
