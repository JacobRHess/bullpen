"""Starts Claude Code in a terminal of its own inside the user's terminal, so that Bullpen can read and type there too.

It runs on the other computer, as ~/.bullpen/claude-window.py, whenever the user types `claude` in a window. It needs
Linux and Python 3.9, and nothing else. Three processes:

  main    hands every byte on, both ways and unchanged. All else is kept out of it, so that a fault cannot reach the
          user: without the other two it goes on just the same.
  keeper  leads the inner terminal and starts Claude, so that Ctrl+Z works there as it does in a shell.
  side    draws what Claude writes on a screen in memory and answers Bullpen on a socket. It never writes to Claude: it
          asks main to, and main does it only if nothing at all has happened since the side looked.

The socket is ~/.bullpen/windows/<number of the inner terminal>-<pid of main>, in a folder that only the user can
open. Who asks must be the same user, and a program that the SSH server started directly. So an AI agent that runs on
this computer cannot answer its own questions this way.

A request is one line of JSON and gets one line back:
  {"op": "read", "pid", "ticks"}                       -> {"rows", "session"}
  {"op": "send", "pid", "ticks", "key" | "text", "guard"} -> {"sent": true}
guard is {"rows", "fields"}: the last rows of the screen and the fields of Claude's own session file, as they must be at
the moment of typing. Anything else is {"error": code, "may_have_sent": bool}.
"""

import errno
import fcntl
import json
import os
import re
import select
import shutil
import signal
import socket
import struct
import sys
import termios
import time
import tty
import unicodedata

# What `claude` does without a window that somebody could write into.
COMMANDS = (
    "accept-program agents attach auth auto-mode doctor gateway import install logs mcp plugin plugins purge respawn "
    "rm remote-control rc setup-token stop kill ultrareview update upgrade help"
).split()
FLAGS = {"-p", "--print", "-v", "--version", "-h", "--help", "--bg", "--background"}
NOT_A_WINDOW = 3
CHUNK = 65536
MOST_OUT = 256 * 1024
MOST_IN = 1024 * 1024
MOST_SIDE = 16 * 1024 * 1024
TYPING_SECONDS = 1.0
FLUSH_SECONDS = 2.0
END_SECONDS = 10.0
FORWARDED = ("SIGTERM", "SIGINT", "SIGQUIT", "SIGUSR1", "SIGUSR2", "SIGTSTP")
# What a terminal sends by itself: the mouse, the focus, and answers to questions of the program.
NOT_KEYS = re.compile(
    rb"\x1b\[<[\d;]*[Mm]|\x1b\[M...|\x1b\[[IO]|\x1b\[[?>=]?[\d;]*[cnRyt]|\x1b\[\?[\d;]*u|\x1b\[\?[\d;]*\$y"
    rb"|\x1b[P\]_][^\x07\x1b]*(?:\x07|\x1b\\)",
    re.S,
)
BROKEN = "Bullpen could not get in between, so it cannot write into this window. Claude starts as usual."


def folder():
    return os.path.join(os.path.expanduser("~"), ".bullpen", "windows")


def is_window(args):
    """Whether these words after `claude` open a conversation in this terminal."""
    if FLAGS & set(args[: args.index("--")] if "--" in args else args):
        return False
    return not args or args[0] not in COMMANDS


def environment():
    """As the shell gave it. Python itself may have changed the language in its own copy."""
    with open("/proc/self/environ", "rb") as f:
        pairs = [p.partition(b"=") for p in f.read().split(b"\0") if b"=" in p]
    return {name: value for name, _, value in pairs}


def stat_of(pid):
    """(name, parent, group, terminal, group in the foreground, start) of a process, or None."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    rest = text.rpartition(")")[2].split()
    name = text[text.index("(") + 1 : text.rindex(")")]
    return name, int(rest[1]), int(rest[2]), int(rest[4]), int(rest[5]), rest[19]


# The screen ------------------------------------------------------------------------------------------------------

SEQUENCE = re.compile(
    r"(?P<text>[^\x00-\x1f\x7f-\x9f]+)"
    r"|\x1b\[(?P<mark>[<-?]*)(?P<numbers>[\d;:]*)(?P<more>[ -/]*)(?P<end>[@-~])"
    r"|\x1b[\]PX^_](?:[^\x07\x1b]|\x1b(?!\\))*(?:\x07|\x1b\\)"
    r"|\x1b(?P<shift>[ -/]+)(?P<set>[0-~])"
    r"|\x1b(?P<escape>[0-OQ-WYZ\\`-~])"
    r"|(?P<control>[\x00-\x1a\x1c-\x1f\x7f-\x9f])",
    re.S,
)
MOST_PENDING = 1 << 20
MOST_KEPT = 300
LINES = str.maketrans(
    "`afgjklmnopqrstuvwxyz{|}~",
    "\u25c6\u2592\u00b0\u00b1\u2518\u2510\u250c\u2514\u253c\u23ba\u23bb\u2500\u23bc\u23bd\u251c\u2524\u2534\u252c\u2502"
    "\u2264\u2265\u03c0\u2260\u00a3\u00b7",
)


def width(char):
    if char < "\u0300":
        return 1
    if unicodedata.category(char) in ("Mn", "Me", "Cf"):
        return 0
    return 2 if unicodedata.east_asian_width(char) in "WF" else 1


class Row:
    """fresh is None, or how many columns from the left were drawn anew since the window changed its size: until all
    were, nobody knows what the real terminal shows there."""

    __slots__ = ("cells", "fresh")

    def __init__(self, columns):
        self.cells, self.fresh = [" "] * columns, None

    def drawn(self, start, end):
        if self.fresh is not None and start <= self.fresh < end:
            self.fresh = None if end >= len(self.cells) else end


class Screen:
    """What a terminal shows after everything that was written to it. Colours are left out."""

    def __init__(self, rows, columns):
        self.height, self.columns = max(rows, 1), max(columns, 1)
        self.pending, self.decoder = "", None
        self.reset()

    def reset(self):
        self.lines = [Row(self.columns) for _ in range(self.height)]
        self.main, self.kept = None, []
        self.x = self.y = 0
        self.top, self.bottom = 0, self.height - 1
        self.wraps, self.origin, self.last = True, False, " "
        self.saved = {False: (0, 0, "B", False), True: (0, 0, "B", False)}
        self.charset, self.other, self.shifted = "B", "B", False
        self.modes = set()

    @property
    def settled(self):
        """Not in the middle of a drawing."""
        return not self.pending and "2026" not in self.modes

    def text(self):
        return ["\ufffd" if r.fresh is not None and "".join(r.cells).strip() else "".join(r.cells).rstrip()
                for r in self.lines]  # fmt: skip

    def feed(self, data):
        import codecs

        self.decoder = self.decoder or codecs.getincrementaldecoder("utf-8")("replace")
        text, at = self.pending + self.decoder.decode(data), 0
        while at < len(text):
            found = SEQUENCE.match(text, at)
            if not found:
                if text[at] == "\x1b" and len(text) - at < MOST_PENDING and self.unfinished(text, at):
                    break
                at += 1
                continue
            at = found.end()
            if found["text"]:
                self.write(found["text"])
            elif found["end"]:
                self.sequence(found["mark"], found["numbers"], found["more"], found["end"])
            elif found["control"]:
                self.control(found["control"])
            elif found["escape"]:
                self.escape(found["escape"])
            elif found["shift"] in ("(", ")"):
                if found["shift"] == "(":
                    self.charset = found["set"]
                else:
                    self.other = found["set"]
            elif found["shift"] == "#" and found["set"] == "8":
                for row in self.lines:
                    row.cells, row.fresh = ["E"] * self.columns, None
        self.pending = text[at:]

    @staticmethod
    def unfinished(text, at):
        if at + 1 == len(text) or text[at + 1] in "]PX^_":
            return True
        return bool(re.compile(r"\x1b(?:\[[0-?]*[ -/]*|[ -/]+)\Z").match(text, at))

    def resize(self, rows, columns):
        rows, columns = max(rows, 1), max(columns, 1)
        if (rows, columns) == (self.height, self.columns):
            return
        doubt = columns != self.columns or self.main is not None
        for lines, inner in ((self.lines, True), (self.main or [], False)):
            y = self.y if inner else self.saved[False][1]
            while len(lines) > rows:
                if y < rows and len(lines) - 1 > y:
                    lines.pop()
                else:
                    gone, y = lines.pop(0), y - 1
                    if inner and self.main is None:
                        self.keep(gone)
            while lines and len(lines) < rows:
                if inner and self.main is None and self.kept:
                    lines.insert(0, self.kept.pop())
                    y += 1
                else:
                    lines.append(Row(columns))
            for row in lines:
                row.cells = (row.cells + [" "] * columns)[:columns]
                if doubt:
                    row.fresh = 0
            if inner:
                self.y = min(max(y, 0), rows - 1)
        self.height, self.columns = rows, columns
        self.x, self.top, self.bottom = min(self.x, columns - 1), 0, rows - 1

    def keep(self, row):
        self.kept.append(row)
        del self.kept[:-MOST_KEPT]

    def write(self, text):
        if (self.other if self.shifted else self.charset) == "0":
            text = text.translate(LINES)
        self.last = text[-1]
        if text.isascii():
            while text:
                self.wrap()
                part, room = text, self.columns - self.x
                if len(part) > room:
                    part = part[:room]
                self.put(self.x, list(part))
                text = text[len(part) :]
                self.x += len(part)
                if not self.wraps and self.x >= self.columns:
                    if text:
                        self.put(self.columns - 1, [text[-1]])
                    self.x, text = self.columns - 1, ""
            return
        for char in text:
            wide = width(char)
            if wide == 0:
                cells, at = self.lines[self.y].cells, min(self.x, self.columns) - 1
                at -= at > 0 and cells[at] == ""
                if at >= 0 and len(cells[at]) < 8:
                    cells[at] += char
                continue
            self.wrap()
            if wide == 2 and self.x == self.columns - 1:
                if not self.wraps or self.columns < 2:
                    continue
                self.x = self.columns
                self.wrap()
            self.put(self.x, [char, ""][:wide])
            self.x += wide
            if not self.wraps:
                self.x = min(self.x, self.columns - 1)

    def wrap(self):
        if self.x >= self.columns:
            self.x = 0
            self.down()

    def put(self, at, new):
        row, end = self.lines[self.y], at + len(new)
        cells = row.cells
        if at > 0 and cells[at] == "":
            cells[at - 1] = " "
        if end < self.columns and cells[end] == "":
            cells[end] = " "
        cells[at:end] = new
        row.drawn(at, end)

    def blank(self, y, start, end):
        row = self.lines[y]
        start, end = max(start, 0), min(end, self.columns)
        if start < end:
            keep, self.y = self.y, y
            self.put(start, [" "] * (end - start))
            self.y = keep
        if (start, end) == (0, self.columns):
            row.fresh = None

    def scroll(self, top, bottom, count):
        """Up for a positive count."""
        for _ in range(min(abs(count), bottom - top + 1)):
            if count > 0:
                gone = self.lines.pop(top)
                if top == 0 and self.main is None:
                    self.keep(gone)
                self.lines.insert(bottom, Row(self.columns))
            else:
                self.lines.pop(bottom)
                self.lines.insert(top, Row(self.columns))

    def down(self):
        if self.y == self.bottom:
            self.scroll(self.top, self.bottom, 1)
        elif self.y < self.height - 1:
            self.y += 1

    def up(self):
        if self.y == self.top:
            self.scroll(self.top, self.bottom, -1)
        elif self.y > 0:
            self.y -= 1

    def control(self, char):
        if char in "\n\x0b\x0c\x84":
            self.x = min(self.x, self.columns - 1)
            self.down()
        elif char == "\r":
            self.x = 0
        elif char == "\b":
            self.x = max(min(self.x, self.columns - 1) - 1, 0)
        elif char == "\t":
            self.x = min((min(self.x, self.columns - 1) // 8 + 1) * 8, self.columns - 1)
        elif char in "\x0e\x0f":
            self.shifted = char == "\x0e"

    def escape(self, char):
        if char == "7":
            self.saved[self.main is not None] = (self.x, self.y, self.charset, self.origin)
        elif char == "8":
            self.x, self.y, self.charset, self.origin = self.saved[self.main is not None]
            self.x, self.y = min(self.x, self.columns - 1), min(self.y, self.height - 1)
        elif char == "D":
            self.down()
        elif char == "E":
            self.x = 0
            self.down()
        elif char == "M":
            self.up()
        elif char == "c":
            self.reset()

    def sequence(self, mark, numbers, more, end):
        given = [int(n) if n.isdigit() else None for n in re.split("[;:]", numbers[:200])]
        first = given[0]
        count = min(max(first or 1, 1), 1 << 16)
        if mark == "?" and end in "hl" and not more:
            for mode in given:
                self.mode(str(mode), end == "h")
            return
        if mark or (more and more != "!"):
            return
        if more == "!":
            if end == "p":
                self.wraps, self.origin, self.top, self.bottom = True, False, 0, self.height - 1
                self.charset, self.shifted = "B", False
            return
        x, y = min(self.x, self.columns - 1), self.y
        if end in "Hf":
            row = (first or 1) - 1 + (self.top if self.origin else 0)
            self.y = min(row, self.bottom if self.origin else self.height - 1)
            self.x = min((given[1] if len(given) > 1 and given[1] else 1) - 1, self.columns - 1)
        elif end == "A":
            self.x, self.y = x, max(y - count, self.top if y >= self.top else 0)
        elif end in "Be":
            self.x, self.y = x, min(y + count, self.bottom if y <= self.bottom else self.height - 1)
        elif end in "Ca":
            self.x = min(x + count, self.columns - 1)
        elif end == "D":
            self.x = max(x - count, 0)
        elif end == "E":
            self.x, self.y = 0, min(y + count, self.bottom if y <= self.bottom else self.height - 1)
        elif end == "F":
            self.x, self.y = 0, max(y - count, self.top if y >= self.top else 0)
        elif end in "G`":
            self.x = min(count - 1, self.columns - 1)
        elif end == "d":
            self.y = min(count - 1 + (self.top if self.origin else 0), self.height - 1)
        elif end == "I":
            self.x = min((x // 8 + count) * 8, self.columns - 1)
        elif end == "Z":
            self.x = max(((x + 7) // 8 - count) * 8, 0)
        elif end == "J":
            if first in (None, 0):
                # After the last column was written there is nothing right of it, as in the terminals of GNOME.
                self.blank(y, self.x, self.columns)
            elif first == 1:
                self.blank(y, 0, x + 1)
            if first == 3:
                self.kept = []
            rows = {None: range(y + 1, self.height), 0: range(y + 1, self.height), 1: range(y)}
            for n in rows.get(first, range(self.height) if first == 2 else ()):
                self.lines[n] = Row(self.columns)
        elif end == "K":
            self.blank(y, 0 if first in (1, 2) else self.x, x + 1 if first == 1 else self.columns)
        elif end == "X":
            self.blank(y, x, x + count)
        elif end in "@P":
            blanks = [" "] * min(count, self.columns - x)
            cells = self.lines[y].cells
            if cells[x] == "":  # half of a wide character is none
                cells[x - 1 : x + 1] = [" ", " "]
            if end == "@":
                cells[x:] = (blanks + cells[x:])[: self.columns - x]
                if width(cells[-1][:1] or " ") == 2:
                    cells[-1] = " "
            else:
                cells[x:] = cells[x + len(blanks) :] + blanks
                if cells[x] == "":
                    cells[x] = " "
        elif end in "LM":
            if self.top <= y <= self.bottom:
                self.scroll(y, self.bottom, count if end == "M" else -count)
                self.x = 0
        elif end == "S":
            self.scroll(self.top, self.bottom, count)
        elif end == "T" and len(given) == 1:
            self.scroll(self.top, self.bottom, -count)
        elif end == "b":
            self.write(self.last * min(count, self.columns * self.height))
        elif end == "r":
            top, bottom = (first or 1) - 1, (given[1] if len(given) > 1 and given[1] else self.height) - 1
            bottom = min(bottom, self.height - 1)
            if top < bottom:
                self.top, self.bottom = top, bottom
                self.x, self.y = 0, top if self.origin else 0
        elif end == "s" and numbers == "":
            self.escape("7")
        elif end == "u" and numbers == "":
            self.escape("8")

    def mode(self, mode, on):
        (self.modes.add if on else self.modes.discard)(mode)
        if mode == "7":
            self.wraps = on
        elif mode == "6":
            self.origin, self.x, self.y = on, 0, self.top if on else 0
        elif mode == "1048":
            self.escape("7" if on else "8")
        elif mode in ("47", "1047", "1049") and on != (self.main is not None):
            if on:
                if mode == "1049":
                    self.escape("7")
                self.main, self.lines = self.lines, [Row(self.columns) for _ in range(self.height)]
            else:
                self.lines, self.main = self.main, None
                if mode == "1049":
                    self.escape("8")


# The side: what Bullpen talks to ---------------------------------------------------------------------------------

KEYS = {"enter": "\r", "escape": "\x1b", "up": "\x1b[A", "down": "\x1b[B"}
MOST_REQUEST = 256 * 1024
MOST_TEXT = 4000
MOST_ASKING = 8
REQUEST_SECONDS = 5.0
READ_SECONDS = 1.0
QUIET_SECONDS = 0.02
STEADY_SECONDS = 0.15
GUARD_SECONDS = 1.5
TURN_SECONDS = 5.0
ANSWER_SECONDS = 1.0
SESSION = ("sessionId", "status", "waitingFor", "statusUpdatedAt", "promptedAt", "pid", "procStart", "startedAt")


class No(Exception):
    def __init__(self, code, may_have_sent=False):
        super().__init__(code)
        self.answer = {"error": code, "may_have_sent": may_have_sent}


def typed(request, screen):
    """The bytes for one key or one text. A text never holds a control character, so nothing in it can act."""
    if isinstance(key := request.get("key"), str):
        if len(key) == 1 and key in "123456789":
            return key.encode()
        if key not in KEYS:
            raise No("refused")
        found = KEYS[key]
        return (found.replace("[", "O") if "1" in screen.modes and len(found) == 3 else found).encode()
    text = request.get("text")
    if not isinstance(text, str) or not 0 < len(text) <= MOST_TEXT:
        raise No("refused")
    if any(c != "\n" and unicodedata.category(c) in ("Cc", "Cs", "Cf") for c in text):
        raise No("refused")
    if "2004" not in screen.modes:
        raise No("no_paste")
    # Claude Code folds up a paste of several lines and then takes it for somebody else's words, so each line is one,
    # with Ctrl+J in between, which is its key for a new line.
    return b"\n".join(b"\x1b[200~" + line.encode() + b"\x1b[201~" if line else b"" for line in text.split("\n"))


def from_ssh(pid):
    """Whether the SSH server started this process itself, for a login over the network."""
    me = stat_of(pid)
    parent = me and stat_of(me[1])
    if not parent or not parent[0].startswith("sshd"):
        return False
    above = stat_of(parent[1])
    try:
        return bool(above) and above[0].startswith("sshd") and os.stat(f"/proc/{parent[1]}").st_uid == 0
    except OSError:
        return False


class Asking:
    """One connection of Bullpen."""

    def __init__(self, link):
        self.link, self.heard, self.request = link, b"", None
        self.until, self.since, self.sent = time.monotonic() + REQUEST_SECONDS, None, None


class Side:
    def __init__(self, main, server, terminal, rows, columns, allowed=from_ssh):
        self.main, self.server, self.terminal, self.allowed = main, server, terminal, allowed
        self.screen = Screen(rows, columns)
        self.seen, self.drawn, self.keys = 0, 0.0, 0.0
        self.stopped, self.open = False, True
        self.asking, self.number, self.answers = [], 0, {}

    def run(self):
        while self.open:
            links = [a.link for a in self.asking if a.request is None]
            pause = 0.01 if any(a.request for a in self.asking) else 1.0 if self.asking else None
            ready = select.select([self.main, self.server, *links], [], [], pause)[0]
            if self.main in ready:
                self.hear()
            if self.server in ready:
                self.welcome()
            for one in [a for a in self.asking if a.link in ready]:
                self.listen(one)
            self.work()

    def hear(self):
        """What main says: o output, k a key of the user, w a new size, s stopped, c goes on, y and n to a wish."""
        for _ in range(64):
            try:
                said = self.main.recv(CHUNK + 1)
            except BlockingIOError:
                return
            if not said:
                self.open = False
                return
            kind, rest = said[:1], said[1:]
            if kind in b"yn":
                self.answers[int(rest)] = kind == b"y"
                continue
            self.seen += 1
            if kind == b"o":
                self.screen.feed(rest)
                self.drawn = time.monotonic()
            elif kind == b"k":
                self.keys = time.monotonic()
            elif kind == b"w":
                self.screen.resize(*map(int, rest.split()))
                self.drawn = time.monotonic()
            else:
                self.stopped = kind == b"s"

    def welcome(self):
        try:
            link = self.server.accept()[0]
        except OSError:
            return
        link.setblocking(False)
        pid, uid, _ = struct.unpack("3i", link.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        one = Asking(link)
        self.asking.append(one)
        if uid != os.getuid() or not self.allowed(pid):
            self.tell(one, {"error": "not_allowed", "may_have_sent": False})
        elif len(self.asking) > MOST_ASKING:
            self.tell(one, {"error": "busy", "may_have_sent": False})

    def listen(self, one):
        try:
            data = one.link.recv(CHUNK)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        one.heard += data
        if not data or len(one.heard) > MOST_REQUEST:
            return self.drop(one)
        if one.heard.endswith(b"\n"):
            try:
                request = json.loads(one.heard)
                if not isinstance(request, dict) or request.get("op") not in ("read", "send"):
                    raise ValueError
                if type(request.get("pid")) is not int or not isinstance(request.get("ticks"), str):
                    raise ValueError
                guard = request.get("guard")
                if request["op"] == "send" and not (
                    isinstance(guard, dict)
                    and isinstance(guard.get("rows"), list)
                    and guard["rows"]
                    and all(isinstance(r, str) for r in guard["rows"])
                    and isinstance(guard.get("fields"), dict)
                ):
                    raise ValueError
            except (ValueError, RecursionError):
                return self.tell(one, {"error": "refused", "may_have_sent": False})
            one.request, one.until = request, time.monotonic() + TURN_SECONDS

    def drop(self, one):
        self.asking.remove(one)
        one.link.close()

    def tell(self, one, answer):
        try:
            one.link.settimeout(1)
            one.link.sendall(json.dumps(answer).encode() + b"\n")
        except OSError:
            pass
        self.drop(one)

    def work(self):
        """The oldest question has its turn. Whoever comes meanwhile waits for a while."""
        now, first = time.monotonic(), True
        for one in list(self.asking):
            if one.request is None:
                if now > one.until:
                    self.drop(one)
                continue
            if not first:
                if now > one.until:
                    self.tell(one, {"error": "busy", "may_have_sent": False})
                continue
            if one.since is None:
                one.since, one.steady = now, None
                one.until = now + (READ_SECONDS if one.request["op"] == "read" else GUARD_SECONDS)
            try:
                answer = (self.read if one.request["op"] == "read" else self.send)(one, now)
            except No as e:
                answer = e.answer
            except Exception:  # said to Bullpen, and the user's window goes on
                answer = {"error": "helper_failed", "may_have_sent": one.sent is not None}
            if answer:
                self.tell(one, answer)
            first = False

    def session(self, request):
        """What Claude itself says of this conversation, if it is the process that shows here."""
        found = stat_of(request["pid"])
        if not found or found[5] != request["ticks"]:
            raise No("gone")
        if found[3] != self.terminal:
            raise No("replaced")
        if self.stopped or found[2] != found[4]:
            raise No("stopped")
        try:
            with open(os.path.expanduser(f"~/.claude/sessions/{request['pid']}.json"), encoding="utf-8") as f:
                session = json.load(f)
            return {k: session[k] for k in SESSION if k in session}
        except FileNotFoundError:
            raise No("gone") from None
        except ValueError:
            return None  # it is being written

    def waiting_keys(self):
        """Whether the program has not read all of its keys yet."""
        slave = os.open(f"/dev/pts/{os.minor(self.terminal)}", os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            return struct.unpack("i", fcntl.ioctl(slave, termios.FIONREAD, b"\0" * 4))[0] > 0
        finally:
            os.close(slave)

    def read(self, one, now):
        session = self.session(one.request)
        quiet = self.screen.settled and now - self.drawn > QUIET_SECONDS
        if session and quiet and not self.waiting_keys():
            return {"rows": self.screen.text(), "session": session}
        if now > one.until:
            raise No("pending" if quiet and session else "unstable")
        return None

    def send(self, one, now):
        if one.sent is not None:
            if one.sent[0] in self.answers:
                if self.answers.pop(one.sent[0]):
                    return {"sent": True}
                one.sent = None  # something happened in between, so all is looked at again
            elif now > one.sent[1]:
                raise No("timeout", True)
            return None
        guard, waiting = one.request["guard"], self.waiting_keys()
        rows = self.screen.text()
        while rows and not rows[-1]:
            rows.pop()
        session = self.session(one.request)
        agrees = session is not None and all(session.get(k) == v for k, v in guard["fields"].items())
        shows = self.screen.settled and rows[-len(guard["rows"]) :] == guard["rows"]
        typing = now - self.keys < TYPING_SECONDS
        if agrees and shows and not waiting and not typing:
            one.steady = one.steady or now
            if now - one.steady >= STEADY_SECONDS:
                self.number += 1
                wish = b"%d %d %f " % (self.number, self.seen, now + ANSWER_SECONDS / 2)
                self.main.send(b"i" + wish + typed(one.request, self.screen))
                one.sent = (self.number, now + ANSWER_SECONDS)
            return None
        one.steady = None
        if now > one.until:
            raise No("typing" if typing else "pending" if waiting else "changed")
        return None


def sweep(place):
    """Takes away what windows left behind that were killed."""
    for name in os.listdir(place):
        found = re.fullmatch(r"\d+-(\d+)", name)
        if found and not os.path.exists("/proc/" + found[1]):
            os.unlink(os.path.join(place, name))


def listening(terminal, main):
    place = folder()
    os.makedirs(place, mode=0o700, exist_ok=True)
    found = os.lstat(place)
    if found.st_uid != os.getuid() or found.st_mode & 0o170077 != 0o040000:
        raise OSError("the folder for the windows is open to others")
    sweep(place)
    path = os.path.join(place, f"{terminal}-{main}")
    if os.path.lexists(path):
        os.unlink(path)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
    before = os.umask(0o177)
    try:
        server.bind(path)
    finally:
        os.umask(before)
    server.listen(MOST_ASKING)
    server.setblocking(False)
    return server, path


def begin_side(terminal, rows, columns, close):
    """The end of the line to the side, or None if there is none. The window works either way."""
    ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    for end in (ours, theirs):
        end.setblocking(False)
        end.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 20)
    main, pid = os.getpid(), os.fork()
    if pid:
        theirs.close()
        os.waitpid(pid, 0)
        return ours
    path = None
    try:
        # Twice, so that it is nobody's child and leaves nothing behind when it ends.
        if os.fork():
            os._exit(0)
        os.setsid()
        for fd in (*close, ours.fileno()):
            os.close(fd)
        nothing = os.open(os.devnull, os.O_RDWR)
        for fd in range(3):
            os.dup2(nothing, fd)
        for name in ("SIGHUP", "SIGINT", "SIGTERM", "SIGQUIT", "SIGTSTP", "SIGPIPE"):
            signal.signal(getattr(signal, name), signal.SIG_IGN)
        os.chdir("/")
        call_it(b"claude-side")
        server, path = listening(terminal, main)
        Side(theirs, server, terminal, rows, columns).run()
    except BaseException:  # nobody is there to hear of it, and Bullpen says that the window does not answer
        pass
    finally:
        if path:
            try:
                os.unlink(path)
            except OSError:
                pass
        os._exit(0)


# The keeper of the inner terminal --------------------------------------------------------------------------------


def keep(slave, report, program, args, close):
    """Leads the inner terminal. Without a leader that is Claude's parent, the system would not let Claude be
    suspended. Tells main p and the pid, f if it could not be started, s for stopped, and e with how it
    ended."""
    try:
        os.setsid()
        fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
        for fd in close:
            os.close(fd)
        for name in ("SIGHUP", "SIGINT", "SIGQUIT", "SIGTSTP", "SIGTTIN", "SIGTTOU", "SIGTERM"):
            signal.signal(getattr(signal, name), signal.SIG_IGN)
        child = os.fork()
        if not child:
            try:
                os.setpgid(0, 0)
                os.tcsetpgrp(slave, os.getpid())
                for number in range(1, signal.NSIG):
                    try:
                        signal.signal(number, signal.SIG_DFL)
                    except (OSError, ValueError):
                        pass
                for fd in range(3):
                    os.dup2(slave, fd)
                if slave > 2:
                    os.close(slave)
                os.execve(program, args, environment())
            except OSError:
                os.write(report, b"f\n")
            finally:
                os._exit(127)
        call_it(b"claude-keeper")
        os.write(report, b"p%d\n" % child)
        for fd in {0, 1, 2, slave} - {report}:
            os.close(fd)
        while True:
            status = os.waitpid(child, os.WUNTRACED)[1]
            if os.WIFSTOPPED(status):
                os.write(report, b"s\n")
            else:
                os.write(report, b"e%d\n" % status)
                break
    finally:
        os._exit(0)


# Main ------------------------------------------------------------------------------------------------------------


def call_it(name):
    try:
        with open("/proc/self/comm", "wb") as f:
            f.write(name)
    except OSError:
        pass


class Gone(Exception):
    """The user's terminal is no longer there."""


class Window:
    def __init__(self, outer, before, master, report, side):
        self.outer, self.before, self.master, self.report, self.side = outer, before, master, report, side
        self.out, self.into, self.waiting = b"", b"", []
        self.child, self.status, self.told = None, None, b""
        self.said, self.behind, self.typed = 0, 0, 0.0
        self.size, self.mine, self.failed = None, None, False

    # The user's terminal

    def raw(self):
        while True:
            try:
                tty.setraw(self.outer, termios.TCSANOW)
                self.mine = termios.tcgetattr(self.outer)
                return
            except termios.error as e:
                if e.args[0] != errno.EINTR:
                    raise

    def restore(self):
        try:
            termios.tcsetattr(self.outer, termios.TCSANOW, self.before)
        except (termios.error, OSError):
            pass  # it is gone

    def measure(self):
        size = fcntl.ioctl(self.outer, termios.TIOCGWINSZ, b"\0" * 8)
        if size != self.size:
            self.size = size
            fcntl.ioctl(self.master, termios.TIOCSWINSZ, size)
            self.tell(b"w%d %d" % struct.unpack("4H", size)[:2])

    # The side

    def tell(self, what, counts=True):
        if self.side is None:
            return
        self.said += counts
        self.waiting.append(what)
        self.behind += len(what)
        self.pass_on()

    def pass_on(self):
        try:
            while self.waiting:
                self.side.send(self.waiting[0])
                self.behind -= len(self.waiting.pop(0))
        except BlockingIOError:
            if self.behind > MOST_SIDE:
                self.part()
        except OSError:
            self.part()

    def part(self):
        if self.side is not None:
            self.side.close()
        self.side, self.waiting, self.behind = None, [], 0

    def wish(self):
        """The side wants something typed. Only if nothing at all has happened since it looked."""
        try:
            said = self.side.recv(MOST_IN)
        except BlockingIOError:
            return
        except OSError:
            said = b""
        if not said:
            return self.part()
        number, seen, until, text = said[1:].split(b" ", 3)
        now = time.monotonic()
        quiet = int(seen) == self.said and not self.into and now - self.typed > TYPING_SECONDS and now < float(until)
        if quiet and not select.select([self.master], [], [], 0)[0]:
            self.into += text
            self.write_in()
            self.tell(b"y" + number, False)
        else:
            self.tell(b"n" + number, False)

    # Handing on

    def read_out(self):
        """What Claude wrote. False if there is nothing (more)."""
        try:
            data = os.read(self.master, CHUNK)
        except BlockingIOError:
            return False
        except OSError:  # nobody has the inner terminal open any more
            return False
        self.out += data
        if data:
            self.tell(b"o" + data)
        return bool(data)

    def write_out(self):
        try:
            self.out = self.out[os.write(self.outer, self.out[:CHUNK]) :]
        except BlockingIOError:
            pass
        except OSError:
            raise Gone from None

    def flush(self):
        """All that Claude wrote so far, before the terminal belongs to the shell again."""
        until = time.monotonic() + FLUSH_SECONDS
        while self.read_out() or self.out:
            if self.out and select.select([], [self.outer], [], 0.1)[1]:
                self.write_out()
            if time.monotonic() > until and not self.out:
                return
            if time.monotonic() > until + FLUSH_SECONDS:
                return

    def read_in(self):
        try:
            data = os.read(self.outer, CHUNK)
        except BlockingIOError:
            return
        except OSError:
            raise Gone from None
        if not data:
            raise Gone
        self.into += data
        self.write_in()
        if self.side is not None and NOT_KEYS.sub(b"", data):
            self.typed = time.monotonic()
            self.tell(b"k")

    def write_in(self):
        try:
            self.into = self.into[os.write(self.master, self.into[:CHUNK]) :]
        except BlockingIOError:
            pass
        except OSError:
            self.into = b""

    def hear(self):
        self.told += os.read(self.report, 4096) or b"e256\n"
        while b"\n" in self.told and self.status is None:
            line, _, self.told = self.told.partition(b"\n")
            if line[:1] == b"p":
                self.child = int(line[1:])
            elif line[:1] == b"f":
                self.failed = True
            elif line[:1] == b"s":
                self.suspend()
            elif line[:1] == b"e":
                self.status = int(line[1:])

    def suspend(self):
        self.flush()
        self.tell(b"s")
        self.restore()
        os.kill(os.getpid(), signal.SIGSTOP)
        self.go_on()
        try:
            os.killpg(self.child, signal.SIGCONT)
        except OSError:
            pass
        self.tell(b"c")

    def go_on(self):
        try:
            found = termios.tcgetattr(self.outer)
            if found != self.mine:
                self.before = found
                self.raw()
            self.measure()
        except (termios.error, OSError):
            raise Gone from None

    def signalled(self, numbers):
        for number in numbers:
            if number == signal.SIGHUP:
                raise Gone
            if number == signal.SIGWINCH:
                self.measure()
            elif number == signal.SIGCONT:
                self.go_on()
            elif self.child:
                try:
                    os.kill(self.child, number)
                except OSError:
                    pass

    def run(self, wake):
        while self.status is None:
            into = select.POLLIN if len(self.into) < MOST_IN else 0
            outward = select.POLLOUT if self.out else 0
            poll = select.poll()
            poll.register(self.outer, into | outward)
            read = select.POLLIN if len(self.out) < MOST_OUT else 0
            poll.register(self.master, read | (select.POLLOUT if self.into else 0))
            poll.register(self.report, select.POLLIN)
            poll.register(wake, select.POLLIN)
            if self.side is not None:
                poll.register(self.side, select.POLLIN | (select.POLLOUT if self.waiting else 0))
            ready = dict(poll.poll())
            if wake in ready:
                self.signalled(os.read(wake, 512))
            seen = ready.get(self.outer, 0)
            if seen & (select.POLLHUP | select.POLLERR) and not seen & select.POLLIN:
                raise Gone
            if seen & select.POLLIN:
                self.read_in()
            if self.into:
                self.write_in()
            if ready.get(self.master, 0) & select.POLLIN:
                self.read_out()
            if self.out:
                self.write_out()
            if self.report in ready:
                self.hear()
            if self.side is not None and self.waiting:
                self.pass_on()
            if self.side is not None and ready.get(self.side.fileno(), 0) & (select.POLLIN | select.POLLHUP):
                self.wish()

    def close(self):
        """The terminal is gone. Claude hears of it as it would have without us, and gets time to save."""
        self.part()
        os.close(self.master)
        until = time.monotonic() + END_SECONDS
        while self.status is None and select.select([self.report], [], [], max(0, until - time.monotonic()))[0]:
            self.told += os.read(self.report, 4096) or b"e256\n"
            for line in self.told.split(b"\n"):
                if line[:1] == b"e" and line[1:].isdigit():
                    self.status = int(line[1:])


def same_terminal():
    """The user's terminal, opened anew: what is set for this opening does not outlive us."""
    name = os.ttyname(0)
    if not os.path.samestat(os.fstat(0), os.fstat(1)) or os.fstat(0).st_rdev != os.fstat(2).st_rdev:
        raise OSError("input and output are two terminals")
    return os.open(name, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK | os.O_CLOEXEC)


def start(program, args):
    outer = same_terminal()
    before = termios.tcgetattr(outer)
    master, slave = os.openpty()
    termios.tcsetattr(slave, termios.TCSANOW, before)
    size = fcntl.ioctl(outer, termios.TIOCGWINSZ, b"\0" * 8)
    fcntl.ioctl(slave, termios.TIOCSWINSZ, size)
    terminal = os.fstat(slave).st_rdev
    report, theirs = os.pipe()
    wake, woken = os.pipe()
    os.set_blocking(master, False)
    os.set_blocking(woken, False)
    window = Window(outer, before, master, report, None)
    window.size = size
    window.raw()
    try:
        pid = os.fork()
    except OSError:
        window.restore()
        raise
    if not pid:
        keep(slave, theirs, program, args, (outer, master, report, wake, woken))
    # From here on Claude runs, and whatever fails must not end it.
    os.close(theirs)
    os.close(slave)
    signal.set_wakeup_fd(woken, warn_on_full_buffer=False)
    for name in ("SIGHUP", "SIGWINCH", "SIGCONT", *FORWARDED):
        signal.signal(getattr(signal, name), lambda *_: None)
    try:
        window.side = begin_side(terminal, *struct.unpack("4H", size)[:2], (outer, master, report, wake, woken))
    except OSError:
        pass
    call_it(b"claude-window")
    return window, wake


def main(args):
    if args[:1] == ["--check"]:
        return 0 if is_window(args[1:]) and shutil.which("claude") and os.openpty() else NOT_A_WINDOW
    program = shutil.which("claude")
    if not program:
        print("claude: command not found", file=sys.stderr)
        return 127
    args = ["claude", *args]
    try:
        window, wake = start(program, args)
    except Exception:
        print(BROKEN, file=sys.stderr, flush=True)
        os.execve(program, args, environment())
    faults = 0
    while window.status is None:
        try:
            window.run(wake)
        except Gone:
            window.close()
            return 129
        except Exception:  # only the handing on counts now
            window.part()
            faults += 1
            if faults > 100:
                window.close()
                break
    window.flush()
    window.part()
    window.restore()
    if window.failed:
        os.execve(program, args, environment())
    status = window.status if window.status is not None else 256
    if os.WIFSIGNALED(status):
        import resource

        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        number = os.WTERMSIG(status)
        if number not in (signal.SIGKILL, signal.SIGSTOP):
            signal.signal(number, signal.SIG_DFL)
        os.kill(os.getpid(), number)
        return 128 + number
    return os.WEXITSTATUS(status)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
