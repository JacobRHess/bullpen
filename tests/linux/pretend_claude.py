#!/usr/bin/python3
"""Draws like Claude Code on Linux, keeps the same files, and writes down every byte that it reads. Needs Linux."""

import json
import os
import re
import select
import signal
import sys
import termios
import time
import tty
from pathlib import Path

HOME = Path.home()
SCREENS = Path(__file__).with_name("claude")
SID = "11111111-2222-4333-8444-555555555555"
RULE = "\u2500"


def dialog():
    rows = (SCREENS / "perm-bash.txt").read_text("utf-8").splitlines()
    top = max(i for i, r in enumerate(rows) if r.startswith(RULE * 20))
    return rows[top:]


class Pretend:
    def __init__(self):
        self.text, self.asks, self.busy, self.at, self.shown = "", False, 0.0, 0, []
        self.pending, self.answer = b"", None
        self.log = open(HOME / "read.bin", "ab", buffering=0)  # noqa: SIM115
        self.sessions = HOME / ".claude/sessions"
        self.sessions.mkdir(parents=True, exist_ok=True)
        self.transcript = HOME / f".claude/projects/x/{SID}.jsonl"
        self.transcript.parent.mkdir(parents=True, exist_ok=True)
        self.told = 0
        ticks = Path("/proc/self/stat").read_text().rpartition(")")[2].split()[19]
        self.file = {"pid": os.getpid(), "sessionId": SID, "procStart": ticks, "startedAt": int(time.time() * 1000)}
        self.file |= {"cwd": os.getcwd(), "name": "Pretend", "kind": "interactive"}
        self.report("idle")

    def report(self, status, waiting=None):
        self.told += 1
        self.file |= {"status": status, "waitingFor": waiting, "statusUpdatedAt": int(time.time() * 1000) + self.told}
        path = self.sessions / f"{os.getpid()}.json"
        path.with_suffix(".part").write_text(json.dumps(self.file))
        path.with_suffix(".part").replace(path)

    def write_down(self, kind, content, stop=None):
        self.at += 1
        message = {"role": kind, "content": content} | ({"stop_reason": stop, "model": "pretend"} if stop else {})
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + ".000Z"
        entry = {"type": kind, "uuid": f"u{os.getpid()}-{self.at}", "timestamp": stamp, "message": message}
        with open(self.transcript, "a") as f:
            f.write(json.dumps(entry) + "\n")

    def begin(self):
        self.before = termios.tcgetattr(0)
        tty.setraw(0)
        self.put("\x1b[?1049h\x1b[?2004h\x1b[?1003h\x1b[?1006h\x1b[?25l\x1b[2J")
        self.shown = []

    def end(self):
        self.put("\x1b[?1006l\x1b[?1003l\x1b[?2004l\x1b[?1049l\x1b[?25h")
        termios.tcsetattr(0, termios.TCSANOW, self.before)

    def put(self, text):
        data = text.encode()
        while data:
            data = data[os.write(1, data) :]

    def draw(self):
        columns, height = os.get_terminal_size()
        if self.asks:
            low = dialog()
        else:
            room, lines = columns - 3, []
            for part in (self.text or "").split("\n"):
                lines += [part[i : i + room] for i in range(0, len(part), room)] or [""]
            hint = " \u00b7 esc to interrupt" if self.busy else "" if self.text else " \u00b7 ? for shortcuts"
            low = [RULE * columns, f"\u276f {lines[0]}", *(f"  {x}" for x in lines[1:])]
            low += [RULE * columns, f"  \u23f8 manual mode on{hint}"]
            if self.busy:
                low = [f"\u273b Thinking\u2026 ({int(time.time() * 10) % 100}s)", "", *low]
        rows = [""] * max(0, height - len(low)) + low[-height:]
        rows[0] = rows[0] or f"{columns}x{height}"
        size = (columns, height)
        if self.shown[:1] != [size]:
            self.put("\x1b[2J")
            self.shown = [size, *[""] * height]
        out = []
        for i, row in enumerate(rows):
            if self.shown[i + 1] != row:
                out.append(f"\x1b[{i + 1};1H\x1b[2m{row}\x1b[0m\x1b[K")
        self.shown[1:] = rows
        if out:
            self.put("\x1b[?2026h" + "".join(out) + "\x1b[?2026l")

    def suspend(self):
        self.end()
        self.put("Pretend has been suspended.\r\n")
        os.kill(os.getpid(), getattr(signal, os.environ.get("PRETEND_STOP", "SIGSTOP")))
        self.begin()

    def key(self, key, pasted=False):
        if self.asks:
            if not pasted and key in "1234":
                (HOME / "answered").open("a").write(key)
                self.asks = False
                self.report("idle")
            return
        if pasted or key == "\n" or key.isprintable():
            self.text += key.replace("\r", "\n")
        elif key == "\x7f":
            self.text = self.text[:-1]
        elif key == "\x03":
            if not self.text:
                raise SystemExit(5)
            self.text = ""
        elif key == "\x1a":
            self.suspend()
        elif key == "\x1b" and self.busy:
            self.busy = 0.0
            self.write_down("user", "[Request interrupted by user]")
            self.report("idle")
        elif key == "\r" and self.text:
            text, self.text = self.text, ""
            if found := re.fullmatch(r"exit (\d+)", text):
                raise SystemExit(int(found[1]))
            self.write_down("user", text)
            self.report("busy")
            self.answer, self.busy = f"Heard {len(text)} characters.", time.time() + (60 if "long" in text else 0.6)

    def hear(self, data):
        self.log.write(data)
        data = self.pending + data
        self.pending = b""
        while data:
            if found := re.match(rb"\x1b\[200~(.*?)\x1b\[201~", data, re.S):
                self.key(found[1].decode(), True)
            elif data.startswith(b"\x1b[200~"):
                self.pending = data
                return
            elif found := re.match(rb"\x1b\[[<?]?[\d;]*[A-Za-z]|\x1b\[[IO]", data):
                pass
            else:
                try:
                    text = data.decode()
                except UnicodeDecodeError:
                    self.pending = data
                    return
                found = re.match(re.escape(text[0]).encode(), data)
                self.key(text[0])
            data = data[found.end() :]

    def run(self):
        signal.signal(signal.SIGWINCH, lambda *_: None)
        woken = os.pipe()
        os.set_blocking(woken[1], False)
        signal.set_wakeup_fd(woken[1])
        self.begin()
        code = 0
        try:
            while True:
                self.draw()
                ready = select.select([0, woken[0]], [], [], 0.05)[0]
                if woken[0] in ready:
                    os.read(woken[0], 100)
                if 0 in ready:
                    if not (data := os.read(0, 65536)):
                        break
                    self.hear(data)
                if self.busy and time.time() > self.busy:
                    self.busy = 0.0
                    self.write_down("assistant", [{"type": "text", "text": self.answer}], "end_turn")
                    self.report("idle")
                if (HOME / "open-dialog").exists():
                    (HOME / "open-dialog").unlink()
                    self.asks = True
                    self.report("waiting", "permission prompt")
        except SystemExit as e:
            code = e.code
        self.end()
        (self.sessions / f"{os.getpid()}.json").unlink()
        sys.exit(code)


def every_byte():
    """Writes a megabyte of all there is, and reads until it has as much as it was told."""
    before = termios.tcgetattr(0)
    tty.setraw(0)
    data = bytes(range(256)) * 4096
    os.write(1, b"BEGIN")
    while data:
        data = data[os.write(1, data) :]
    os.write(1, b"END")
    left = int(sys.argv[2])
    with open(HOME / "read.bin", "wb") as f:
        while left > 0:
            part = os.read(0, 65536)
            f.write(part)
            left -= len(part)
    termios.tcsetattr(0, termios.TCSANOW, before)
    print("ALL READ")


def plain():
    def hear(number, _):
        print("HEARD", signal.Signals(number).name, flush=True)
        if number != signal.SIGINT:
            sys.exit(9)

    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        signal.signal(getattr(signal, name), hear)
    print("PLAIN", os.getpid(), json.dumps(sorted(os.environ)), flush=True)
    while True:
        try:
            print("LINE", input(), flush=True)
        except EOFError:
            print("END OF INPUT", flush=True)
            sys.exit(3)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--every-byte"]:
        every_byte()
    elif sys.argv[1:2] == ["--plain"]:
        plain()
    elif sys.argv[1:2] == ["--kill-me"]:
        os.kill(os.getpid(), int(sys.argv[2]))
    elif sys.argv[1:2] in (["-p"], ["mcp"]):
        parent = Path(f"/proc/{os.getppid()}/comm").read_text().strip()
        print("DIRECT", parent, sys.argv[1:], flush=True)
    else:
        Pretend().run()
