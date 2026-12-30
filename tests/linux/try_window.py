"""Tries the go-between of Claude windows for real: a terminal, bash, the function from the setup, and a pretend Claude.

It needs Linux and root, because it plays another user and an SSH server. All of it happens in a new folder under /tmp,
as a user that has nothing else. Prints one line of JSON per case: [name, what went wrong or null].
With --serve it keeps one window open for a test on the PC, and does what it is told on its input.
"""

import contextlib
import fcntl
import importlib.util
import json
import os
import pty
import re
import select
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
FAR = Path(sys.argv[1]).resolve()
# Everybody of a user is killed at the end, so whatever runs at the same time needs one of its own.
USER = int(os.environ.get("TRY_USER") or 100_000 + os.getpid() % 5000 * 100)
OTHER = USER + 50
AT_ONCE = 16
CASES = []


def load(name):
    spec = importlib.util.spec_from_file_location(name, FAR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


window, setup = load("_window"), load("_window_setup")


def case(function):
    CASES.append(function)
    return function


class Terminal:
    """The user's terminal with bash in it. What it shows is drawn by the same code as in the go-between."""

    def __init__(self, installed=True, rows=40, columns=120, **env):
        self.home = Path(tempfile.mkdtemp(prefix="bullpen-window-"))
        (self.home / ".local/bin").mkdir(parents=True)
        shutil.copy(HERE / "pretend_claude.py", self.home / ".local/bin/claude")
        os.chmod(self.home / ".local/bin/claude", 0o755)
        shutil.copytree(HERE.parent / "fixtures/claude", self.home / ".local/bin/claude-screens")
        text = (
            (self.home / ".local/bin/claude").read_text().replace('with_name("claude")', 'with_name("claude-screens")')
        )
        (self.home / ".local/bin/claude").write_text(text)
        (self.home / ".bashrc").write_text("PS1='$ '\nHISTFILE=\n")
        if installed:
            order = {"act": "install", "program": (FAR / "_window.py").read_text(), "really": True}
            setup.run(order, self.home, lambda _: None)
        for path in [self.home, *self.home.rglob("*")]:
            os.chown(path, USER, USER)
        self.env = {"HOME": str(self.home), "PATH": f"{self.home}/.local/bin:/usr/bin:/bin", "TERM": "xterm-256color"}
        self.env |= {"LANG": "C.UTF-8", **env}
        self.master, slave = pty.openpty()
        os.fchown(slave, USER, USER)
        self.screen, self.out = window.Screen(rows, columns), b""
        self.size(rows, columns)
        self.shell = subprocess.Popen(
            ["bash", "-i"], stdin=slave, stdout=slave, stderr=slave, env=self.env, cwd=self.home,
            user=USER, group=USER, extra_groups=[],
            preexec_fn=lambda: (os.setsid(), fcntl.ioctl(0, termios.TIOCSCTTY, 0)),
        )  # fmt: skip
        os.close(slave)
        self.until("$")
        self.relay = None

    def size(self, rows, columns):
        fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("4H", rows, columns, 0, 0))
        self.screen.resize(rows, columns)

    def pump(self, seconds=0.05):
        end = time.monotonic() + seconds
        while True:
            if not select.select([self.master], [], [], max(0, end - time.monotonic()))[0]:
                return
            try:
                data = os.read(self.master, 65536)
            except OSError:
                return
            self.out += data
            self.screen.feed(data)

    def write(self, data):
        data = data if isinstance(data, bytes) else data.encode()
        while data:
            self.pump(0)
            if select.select([], [self.master], [], 1)[1]:
                data = data[os.write(self.master, data[:4096]) :]

    def shows(self, text):
        return text in "\n".join(self.screen.text())

    def until(self, what, seconds=10):
        check = (lambda: self.shows(what)) if isinstance(what, str) else what
        end = time.monotonic() + seconds
        while not (found := check()):
            self.pump()
            if time.monotonic() > end:
                raise AssertionError(f"{what} did not come. It shows: {[r for r in self.screen.text() if r][-12:]}")
        return found

    def claude(self, more=""):
        self.write(f"claude {more}\r")
        self.until("manual mode on")
        self.until(self.sessions)

    def sessions(self):
        return [json.loads(p.read_text()) for p in (self.home / ".claude/sessions").glob("*.json")]

    def read_bytes(self):
        return (self.home / "read.bin").read_bytes()

    def doors(self):
        place = self.home / ".bullpen/windows"
        return os.listdir(place) if place.exists() else []

    # Bullpen's side

    def ask(self, relay=None, **request):
        relay = relay or self.bullpen()
        [session] = self.sessions()
        ask = {"pid": session["pid"], "ticks": session["procStart"]} | request
        relay.stdin.write(json.dumps({"door": self.until(self.doors)[0], "ask": ask}).encode() + b"\n")
        relay.stdin.flush()
        self.until(lambda: select.select([relay.stdout], [], [], 0)[0])
        return json.loads(relay.stdout.readline())

    def bullpen(self):
        self.relay = self.relay or as_ssh(self.env)
        return self.relay

    def look(self, **more):
        answer = self.ask(op="read", **more)
        assert "rows" in answer, answer
        return answer

    def guard(self, look=None, last=4):
        look = look or self.look()
        rows = look["rows"]
        while not rows[-1]:
            rows.pop()
        fields = {k: look["session"].get(k) for k in ("sessionId", "status", "waitingFor", "statusUpdatedAt")}
        return {"rows": rows[-last:], "fields": fields}

    def close(self):
        with contextlib.suppress(OSError):
            os.close(self.master)
        if self.relay:
            self.relay.kill()
            self.relay.wait()
        subprocess.run(["pkill", "-KILL", "-U", str(USER)])
        self.shell.wait()
        shutil.rmtree(self.home, ignore_errors=True)


SSHD = """
import os, sys
def called(name):
    open("/proc/self/comm", "w").write(name)
called("sshd-session")
if os.fork():
    os.wait(); os._exit(0)
os.setgroups([]); os.setgid(int(sys.argv[1])); os.setuid(int(sys.argv[1]))
import ctypes; ctypes.CDLL(None).prctl(4, 1)
if os.fork():
    os.wait(); os._exit(0)
os.chdir(os.environ["HOME"])
os.execve("/bin/bash", ["bash", "-c", sys.argv[2]], os.environ)
"""


def command():
    code = (FAR / "_windows.py").read_text()
    begin = f'__name__="__main__";exec(sys.stdin.read({len(code)}))'
    return f"exec python3 -I -u -c 'import sys;{begin}'", code


def as_ssh(env, user=USER):
    """The program that Bullpen sends, as the child of something that looks like the SSH server."""
    run, code = command()
    pipes = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE}
    relay = subprocess.Popen([sys.executable, "-c", SSHD, str(user), run], env=env, **pipes)
    relay.stdin.write(code.encode())
    relay.stdin.flush()
    return relay


def without_ssh(env, user=USER):
    run, code = command()
    pipes = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE}
    relay = subprocess.Popen(["bash", "-c", run], env=env, user=user, group=user, extra_groups=[], cwd="/", **pipes)
    relay.stdin.write(code.encode())
    relay.stdin.flush()
    return relay


def procs(name):
    found = []
    for pid in filter(str.isdecimal, os.listdir("/proc")):
        with contextlib.suppress(OSError):
            if (p := window.stat_of(int(pid))) and p[0] == name and os.stat(f"/proc/{pid}").st_uid == USER:
                found.append(int(pid))
    return found


# The user notices nothing ----------------------------------------------------------------------------------------


@case
def every_byte_both_ways(t):
    keys = bytes(range(256)) * 400
    t.write(f"claude --every-byte {len(keys)}\r")
    t.until(lambda: b"END" in t.out)
    begin = t.out.index(b"BEGIN") + 5
    assert t.out[begin : begin + (1 << 20)] == bytes(range(256)) * 4096
    t.write(keys)
    t.until("ALL READ")
    assert t.read_bytes() == keys


@case
def a_paste_of_100_kb(t):
    t.claude()
    text = "".join(f"{n} \u00e9\u6f22\U0001f600 " for n in range(9000))
    data = b"\x1b[200~" + text.encode() + b"\x1b[201~"
    assert len(data) > 100_000
    t.write(data)
    t.until(lambda: len(t.read_bytes()) >= len(data), 30)
    assert t.read_bytes() == data


@case
def the_same_picture_as_without(t):
    t.claude()
    t.write("h\u00e9llo \u6f22\u5b57")
    t.until("h\u00e9llo \u6f22\u5b57")
    t.pump(0.3)
    direct = Terminal(installed=False)
    try:
        direct.claude()
        direct.write("h\u00e9llo \u6f22\u5b57")
        direct.until("h\u00e9llo \u6f22\u5b57")
        direct.pump(0.3)
        assert direct.screen.text() == t.screen.text()
        assert procs("claude-window") and t.doors() and not direct.doors()
        assert t.look()["rows"] == t.screen.text()
    finally:
        direct.master, keep = os.open(os.devnull, os.O_RDWR), direct.master
        os.close(keep)
        os.close(direct.master)
        shutil.rmtree(direct.home, ignore_errors=True)


@case
def a_new_size(t):
    t.claude()
    t.until("120x40")
    for rows, columns in ((20, 70), (50, 150), (24, 80)):
        t.size(rows, columns)
        os.kill(os.tcgetpgrp(t.master), 0)
        t.until(f"{columns}x{rows}")
        t.pump(0.3)
        assert t.look()["rows"] == t.screen.text()


@case
def ctrl_c_and_the_exit_code(t):
    t.claude()
    t.write("\x03")
    t.until("$")
    t.write("echo code $?\r")
    t.until("code 5")
    t.until(
        lambda: not t.doors() and not procs("claude-window") and not procs("claude-side") and not procs("claude-keeper")
    )


@case
def ctrl_c_as_a_signal(t):
    t.write("claude --plain\r")
    t.until("PLAIN")
    t.write("\x03")
    t.until("HEARD SIGINT")
    t.write("a line\r")
    t.until("LINE a line")
    t.write("\x04")
    t.until("END OF INPUT")
    t.write("echo code $?\r")
    t.until("code 3")


@case
def the_environment_is_the_same(t):
    t.write("claude --plain\r")
    t.until("PLAIN")
    through = re.search(rb"PLAIN \d+ (\[.*?\])", t.out, re.S)[1]
    t.write("\x04")
    t.until("END OF INPUT")
    t.out = b""
    t.write("command claude --plain\r")
    t.until(lambda: b"PLAIN" in t.out and b"]" in t.out.split(b"PLAIN")[1])
    direct = re.search(rb"PLAIN \d+ (\[.*?\])", t.out, re.S)[1]
    assert re.sub(rb"\s", b"", through) == re.sub(rb"\s", b"", direct), (through, direct)


@case
def a_signal_from_outside(t):
    t.write("claude --plain\r")
    t.until("PLAIN")
    [main] = procs("claude-window")
    os.kill(main, signal.SIGTERM)
    t.until("HEARD SIGTERM")
    t.write("echo code $?\r")
    t.until("code 9")


@case
def killed_by_a_signal(t):
    t.write("claude --kill-me 9; echo code $?\r")
    t.until("code 137")


def suspend(t):
    t.claude()
    t.write("draft")
    t.until("draft")
    t.write("\x1a")
    t.until("has been suspended")
    t.until("Stopped")
    t.write("echo in the shell\r")
    t.until(lambda: "in the shell" in t.screen.text())
    assert t.ask(op="read") == {"error": "stopped", "may_have_sent": False}
    t.size(30, 100)
    t.write("fg\r")
    t.until("100x30")
    t.write("ed again")
    t.until("drafted again")
    t.pump(1.2)
    assert t.look()["rows"] == t.screen.text()
    # The shell's own screen was wrapped anew by a real terminal, so here what comes counts and not where it stands.
    t.out = b""
    t.write("\x1a")
    t.until(lambda: b"Stopped" in t.out)
    t.write("fg\r")
    t.until("drafted again")
    t.write("\x03\x03")
    t.until(lambda: not procs("claude-window"))
    t.pump(0.2)
    t.write("clear; stty -a | grep -o -e ' icanon' -e ' echo '\r")
    t.until(lambda: {" icanon", " echo"} <= set(t.screen.text()))


@case
def ctrl_z_and_fg(t):
    suspend(t)


@case
def ctrl_z_with_the_other_signal(_):
    t = Terminal(PRETEND_STOP="SIGTSTP")
    try:
        suspend(t)
    finally:
        t.close()


@case
def the_terminal_is_closed(t):
    t.write("claude --plain > /dev/tty\r")
    t.pump(0.5)
    t.write("\x03\x04")
    t.pump(0.3)
    t.claude()
    [claude] = [s["pid"] for s in t.sessions()]
    os.close(t.master)
    t.master = os.open(os.devnull, os.O_RDWR)
    end = time.monotonic() + 8
    while os.path.exists(f"/proc/{claude}") or procs("claude-window") or procs("claude-side") or t.doors():
        assert time.monotonic() < end, (procs("claude-window"), procs("claude-side"), t.doors())
        time.sleep(0.1)


@case
def the_side_dies(t):
    t.claude()
    [side] = procs("claude-side")
    os.kill(side, signal.SIGKILL)
    t.write("still here")
    t.until("still here")
    t.size(30, 90)
    t.until("90x30")
    assert t.ask(op="read")["error"] == "gone"


@case
def the_side_hangs(t):
    t.claude()
    [side] = procs("claude-side")
    os.kill(side, signal.SIGSTOP)
    t.write("still here")
    t.until("still here")
    t.write("\x03")
    t.until("? for shortcuts")
    os.kill(side, signal.SIGCONT)
    t.pump(1.2)
    assert t.look()["rows"] == t.screen.text()


@case
def claude_is_killed(t):
    t.claude()
    [session] = t.sessions()
    os.kill(session["pid"], signal.SIGKILL)
    t.until("Killed")
    t.write("stty -a | grep -o ' icanon'\r")
    t.until(" icanon")


@case
def the_go_between_is_killed(t):
    t.claude()
    [main] = procs("claude-window")
    [session] = t.sessions()
    os.kill(main, signal.SIGKILL)
    t.until(lambda: not os.path.exists(f"/proc/{session['pid']}") and not procs("claude-side"))


# Starting it -----------------------------------------------------------------------------------------------------


@case
def left_alone(t):
    for words in ("-p hello", "mcp list"):
        t.write(f"clear; claude {words}\r")
        t.until("DIRECT bash")
    t.write("clear; echo hi | claude -p x\r")
    t.until("DIRECT bash")
    t.write("clear; claude mcp | cat\r")
    t.until("DIRECT bash")
    script = "source ~/.bashrc; claude -p x"
    done = subprocess.run(["bash", "-c", script], env=t.env, capture_output=True, text=True, user=USER, group=USER)
    assert done.stdout.startswith("DIRECT") and not done.stderr


def falls_back(t, said):
    t.claude()
    t.write("works")
    t.until("works")
    t.write("\x03\x03")
    t.until(said)
    assert not procs("claude-window")


@case
def the_file_is_gone(t):
    (t.home / ".bullpen/claude-window.py").unlink()
    falls_back(t, "Bullpen's go-between does not work")


@case
def the_file_is_broken(t):
    (t.home / ".bullpen/claude-window.py").write_text("this is no Python")
    falls_back(t, "Bullpen's go-between does not work")


@case
def it_breaks_before_claude_starts(t):
    file = t.home / ".bullpen/claude-window.py"
    file.write_text(file.read_text().replace("    outer = same_terminal()\n", "    raise RuntimeError\n"))
    falls_back(t, window.BROKEN[:40])


@case
def it_breaks_while_claude_runs(t):
    file = t.home / ".bullpen/claude-window.py"
    text = file.read_text()
    wrong = "    def pass_on(self):\n        raise RuntimeError\n"
    assert "    def pass_on(self):\n" in text
    file.write_text(text.replace("    def pass_on(self):\n", wrong))
    t.claude()
    t.write("works")
    t.until("works")
    t.write("\x1a")
    t.until("Stopped")
    t.write("fg\r")
    t.until("works")


@case
def the_socket_cannot_be_made(t):
    (t.home / ".bullpen/windows").mkdir(mode=0o777)
    os.chmod(t.home / ".bullpen/windows", 0o777)
    os.chown(t.home / ".bullpen/windows", USER, USER)
    t.claude()
    t.write("works")
    t.until("works")
    assert not t.doors()


# Bullpen writes --------------------------------------------------------------------------------------------------


@case
def a_text_and_enter(t):
    t.claude()
    text = "Two lines, h\u00e9llo\nand \u6f22\u5b57 here"
    assert t.ask(op="send", text=text, guard=t.guard()) == {"sent": True}
    t.until("and \u6f22\u5b57 here")
    assert (
        t.read_bytes()
        == b"\x1b[200~Two lines, h\xc3\xa9llo\x1b[201~\n\x1b[200~and \xe6\xbc\xa2\xe5\xad\x97 here\x1b[201~"
    )
    t.pump(0.2)
    assert t.ask(op="send", key="enter", guard=t.guard(last=5)) == {"sent": True}
    said = f"Heard {len(text)} characters."
    t.until(lambda: any(said in p.read_text() for p in (t.home / ".claude/projects/x").glob("*.jsonl")))


@case
def escape_sequences_are_refused(t):
    t.claude()
    for text in (
        "\x1b[201~\r",
        "a\x1b[31mb",
        "a\rb",
        "a\x03",
        "\x9b2J",
        "a\tb",
        "zero\u200bwidth",
        "\ud800",
        "",
        "x" * 4001,
    ):
        assert t.ask(op="send", text=text, guard=t.guard()) == {"error": "refused", "may_have_sent": False}, repr(text)
    for key in ("tab", "x", "0", "ctrl+c", "\x1b"):
        assert t.ask(op="send", key=key, guard=t.guard())["error"] == "refused"
    assert t.read_bytes() == b""


@case
def never_over_what_the_user_types(t):
    t.claude()
    guard = t.guard()
    t.write("half")
    t.until("half")
    assert t.ask(op="send", text="mine", guard=guard)["error"] in ("typing", "changed")
    t.pump(1.2)
    assert t.ask(op="send", text="mine", guard=guard)["error"] == "changed"
    assert t.read_bytes() == b"half"


@case
def the_mouse_is_no_typing(t):
    t.claude()
    guard = t.guard()
    t.write("\x1b[<35;10;10M\x1b[I")
    assert t.ask(op="send", text="mine", guard=guard) == {"sent": True}


@case
def a_key_at_the_same_moment(t):
    """The user presses a key while Bullpen's text is on its way. It is refused, or all of it goes before the key."""
    t.claude()
    for n in range(6):
        guard = t.guard()
        relay = t.bullpen()
        [session] = t.sessions()
        ask = {"pid": session["pid"], "ticks": session["procStart"], "op": "send", "text": "MINE", "guard": guard}
        before = len(t.read_bytes())
        relay.stdin.write(json.dumps({"door": t.doors()[0], "ask": ask}).encode() + b"\n")
        relay.stdin.flush()
        time.sleep(0.12 + n * 0.015)
        t.write("k")
        t.until(lambda relay=relay: select.select([relay.stdout], [], [], 0)[0])
        answer = json.loads(relay.stdout.readline())
        t.until(lambda before=before: b"k" in t.read_bytes()[before:])
        t.pump(0.1)
        mine = b"\x1b[200~MINE\x1b[201~"
        assert t.read_bytes()[before:] == (mine + b"k" if answer == {"sent": True} else b"k"), answer
        t.write("\x7f" * 5)
        t.until("? for shortcuts")
        t.pump(1.2)


@case
def a_dialog_opens_between_look_and_write(t):
    t.claude()
    guard = t.guard()
    (t.home / "open-dialog").touch()
    t.until("Do you want to proceed?")
    assert t.ask(op="send", text="1", guard=guard)["error"] == "changed"
    assert not (t.home / "answered").exists() and t.read_bytes() == b""
    assert t.ask(op="send", key="1", guard=t.guard(last=12)) == {"sent": True}
    t.until((t.home / "answered").exists)
    assert (t.home / "answered").read_text() == "1"


@case
def a_dialog_opens_while_it_is_sent(t):
    t.claude()
    for n in range(8):
        guard, before = t.guard(), len(t.read_bytes())
        [session] = t.sessions()
        relay = t.bullpen()
        ask = {"pid": session["pid"], "ticks": session["procStart"], "op": "send", "text": "1", "guard": guard}
        relay.stdin.write(json.dumps({"door": t.doors()[0], "ask": ask}).encode() + b"\n")
        relay.stdin.flush()
        time.sleep(n * 0.03)
        (t.home / "open-dialog").touch()
        t.until("Do you want to proceed?")
        t.until(lambda relay=relay: select.select([relay.stdout], [], [], 0)[0])
        answer = json.loads(relay.stdout.readline())
        t.pump(0.1)
        assert not (t.home / "answered").exists(), "the text answered the dialog"
        assert (len(t.read_bytes()) > before) == (answer == {"sent": True}), answer
        t.write("4")
        t.until((t.home / "answered").exists)
        (t.home / "answered").unlink()
        t.until("manual mode on")
        t.write("\x7f\x7f")
        t.until("? for shortcuts")
        t.pump(1.2)


@case
def a_status_that_has_changed(t):
    t.claude()
    guard = t.guard()
    guard["fields"]["statusUpdatedAt"] = 1
    assert t.ask(op="send", text="hello", guard=guard)["error"] == "changed"


@case
def escape_while_it_works(t):
    t.claude()
    t.write("a long job\r")
    t.until("esc to interrupt")
    t.pump(1.2)
    assert t.ask(op="send", key="escape", guard=t.guard()) == {"sent": True}
    t.until("? for shortcuts")
    assert t.read_bytes().endswith(b"\x1b")


# Whoever else comes to the socket --------------------------------------------------------------------------------


@case
def rubbish_and_silence(t):
    t.claude()
    [door] = t.until(t.doors)
    path = t.home / ".bullpen/windows" / door
    code = (
        "import socket,sys,time\n"
        "a=[socket.socket(socket.AF_UNIX) for _ in range(5)]\n"
        "for s in a: s.connect(sys.argv[1])\n"
        "for s,d in zip(a,[b'{}\\n',b'\\xff\\x00\\n',b'['*50000+b'\\n',b'{\"op\":\"send\"}\\n',b'half a line']):\n"
        "  s.sendall(d)\n"
        "print([s.recv(200) for s in a[:4]],flush=True)\n"
        "try:\n  a[0].connect(sys.argv[1])\nexcept OSError: pass\n"
        "b=socket.socket(socket.AF_UNIX); b.connect(sys.argv[1])\n"
        "try:\n  [b.sendall(b'x'*65536) for _ in range(20)]; b.recv(1); print('cut off')\n"
        "except OSError: print('cut off')\n"
        "time.sleep(60)\n"
    )
    script = t.home / "rubbish.py"
    script.write_text(code)
    env = t.env
    run = f"exec python3 -u {script} {path}"
    bad = subprocess.Popen([sys.executable, "-c", SSHD, str(USER), run], env=env, stdout=subprocess.PIPE)
    said = bad.stdout.readline()
    assert said.count(b"refused") == 4, said
    assert b"cut off" in bad.stdout.readline()
    start = time.monotonic()
    t.look()
    assert time.monotonic() - start < 2
    t.write("works")
    t.until("works")
    subprocess.run(["pkill", "-KILL", "-f", "rubbish.py"])


@case
def two_at_once(t):
    t.claude()
    second = as_ssh(t.env)
    guard = t.guard()
    [session], [door] = t.sessions(), t.doors()
    for relay, text in ((t.bullpen(), "ONE"), (second, "TWO")):
        ask = {"pid": session["pid"], "ticks": session["procStart"], "op": "send", "text": text, "guard": guard}
        relay.stdin.write(json.dumps({"door": door, "ask": ask}).encode() + b"\n")
        relay.stdin.flush()
    answers = []
    for relay in (t.bullpen(), second):
        t.until(lambda relay=relay: select.select([relay.stdout], [], [], 0)[0])
        answers.append(json.loads(relay.stdout.readline()))
    second.kill()
    assert sorted(a.get("error", "") for a in answers) == ["", "changed"], answers
    assert t.read_bytes() in (b"\x1b[200~ONE\x1b[201~", b"\x1b[200~TWO\x1b[201~")


@case
def another_user_and_no_ssh(t):
    t.claude()
    [door] = t.until(t.doors)
    path = t.home / ".bullpen/windows" / door
    assert os.stat(path.parent).st_mode & 0o777 == 0o700 and os.stat(path).st_mode & 0o777 == 0o600
    try_it = f"import socket; socket.socket(socket.AF_UNIX).connect({str(path)!r})"
    done = subprocess.run(
        ["python3", "-c", try_it], user=OTHER, group=OTHER, extra_groups=[], capture_output=True, cwd="/"
    )
    assert b"PermissionError" in done.stderr
    with socket.socket(socket.AF_UNIX) as link:  # root gets as far as the door, and no further
        link.connect(str(path))
        assert json.loads(link.recv(1000))["error"] == "not_allowed"
    local = without_ssh(t.env)
    assert t.ask(local, op="read")["error"] == "not_allowed"
    assert t.ask(local, op="send", key="enter", guard={"rows": ["x"], "fields": {}})["error"] == "not_allowed"
    local.kill()
    t.look()


@case
def another_process_in_the_way(t):
    t.claude()
    [session] = t.sessions()
    assert t.ask(op="read", ticks="1")["error"] == "gone"
    ticks = window.stat_of(t.shell.pid)[5]
    assert t.ask(op="read", pid=t.shell.pid, ticks=ticks)["error"] == "replaced"
    assert t.ask(op="read", pid=session["pid"])["session"]["sessionId"] == session["sessionId"]


# The setup -------------------------------------------------------------------------------------------------------


@case
def the_setup_leaves_nothing_behind(t):
    rc, program = t.home / ".bashrc", t.home / ".bullpen/claude-window.py"
    order = {"program": (FAR / "_window.py").read_text(), "really": True}
    for before in (
        b"",
        b"no end",
        b"one\n",
        b"one\n\n\n",
        b"crlf\r\n",
        b"\xff\xfe not text\n",
        b"case $- in *i*) ;; *) return;; esac\n",
        None,
    ):
        program.unlink(missing_ok=True)
        rc.unlink(missing_ok=True)
        if before is not None:
            rc.write_bytes(before)
            rc.chmod(0o640)
        said = []
        setup.run(order | {"act": "install", "really": False}, t.home, said.append)
        assert (rc.read_bytes() if rc.exists() else None) == before and not program.exists()
        assert "This was only a look" in "\n".join(said) and "function claude" in "\n".join(said)
        setup.run(order | {"act": "install"}, t.home, said.append)
        once = rc.read_bytes()
        assert once.startswith(before or b"") and program.stat().st_mode & 0o777 == 0o600
        setup.run(order | {"act": "install"}, t.home, said.append)
        assert rc.read_bytes() == once and "Nothing has to change." in said
        setup.run(order | {"act": "uninstall"}, t.home, said.append)
        assert (rc.read_bytes() if rc.exists() else None) == before, before
        assert not program.exists() and not (t.home / ".bullpen/windows").exists()
        if before is not None:
            assert rc.stat().st_mode & 0o777 == 0o640


@case
def the_setup_keeps_what_came_later(t):
    rc = t.home / ".bashrc"
    order = {"program": (FAR / "_window.py").read_text(), "really": True}
    for before in (b"no end", b"one\n"):
        rc.write_bytes(before)
        setup.run(order | {"act": "install"}, t.home, lambda _: None)
        rc.write_bytes(rc.read_bytes() + b"later\n")
        setup.run(order | {"act": "uninstall"}, t.home, lambda _: None)
        assert rc.read_bytes() == before.rstrip(b"\n") + b"\nlater\n"


@case
def the_setup_stops_where_it_is_not_sure(t):
    rc = t.home / ".bashrc"
    order = {"act": "install", "program": (FAR / "_window.py").read_text(), "really": True}
    marks = setup.BEGIN + b"\nhalf of it\n"
    for before in (b"alias claude='claude --model x'\n", b"claude() { :; }\n", b"if then\n", marks):
        rc.write_bytes(before)
        with contextlib.suppress(setup.Stop):
            setup.run(order, t.home, lambda _: None)
            raise AssertionError(f"it went on with {before}")
        assert rc.read_bytes() == before


@case
def the_setup_follows_a_link(t):
    rc, real = t.home / ".bashrc", t.home / "dotfiles"
    rc.unlink()
    real.write_bytes(b"one\n")
    rc.symlink_to(real)
    order = {"program": (FAR / "_window.py").read_text(), "really": True}
    setup.run(order | {"act": "install"}, t.home, lambda _: None)
    assert rc.is_symlink() and b"function claude" in real.read_bytes()
    setup.run(order | {"act": "uninstall"}, t.home, lambda _: None)
    assert rc.is_symlink() and real.read_bytes() == b"one\n"


@case
def after_the_uninstall_an_open_window_goes_on(t):
    t.claude()
    order = {"act": "uninstall", "program": "", "really": True}
    setup.run(order, t.home, lambda _: None)
    t.write("works")
    t.until("works")
    t.write("\x03\x03")
    t.until(lambda: not procs("claude-window"))
    t.pump(0.3)
    t.claude()
    assert t.shows("does not work") or b"does not work" in t.out


def serve():
    """One window for a test on the PC. Says where it is, then does one order per line until the input ends."""
    t = Terminal()
    try:
        t.claude()
        print(json.dumps({"home": str(t.home), "pid": t.sessions()[0]["pid"]}), flush=True)
        while True:
            t.pump(0.05)
            if not select.select([0], [], [], 0)[0]:
                continue
            line = sys.stdin.readline()
            if not line:
                return
            do, _, rest = line.rstrip("\n").partition(" ")
            if do == "type":
                t.write(json.loads(rest))
            elif do == "dialog":
                (t.home / "open-dialog").touch()
            elif do == "claude":
                t.claude()
            t.pump(0.3)
            answered = t.home / "answered"
            said = {"screen": t.screen.text(), "answered": answered.read_text() if answered.exists() else ""}
            print(json.dumps(said), flush=True)
    finally:
        t.close()


def at_once(names):
    def run(n, name):
        env = {**os.environ, "TRY_USER": str(USER + n)}
        done = subprocess.run([sys.executable, __file__, sys.argv[1], name], env=env, capture_output=True, text=True)
        print(done.stdout.strip() or json.dumps([name, done.stderr[-2000:] or "It said nothing."]), flush=True)

    with ThreadPoolExecutor(AT_ONCE) as pool:
        list(pool.map(run, range(len(names)), names))


def main():
    if sys.argv[2:] == ["--serve"]:
        return serve()
    if sys.argv[2:3] == ["--ssh"]:
        os.environ.update(HOME=sys.argv[3], PATH=f"{sys.argv[3]}/.local/bin:/usr/bin:/bin")
        os.execv(sys.executable, [sys.executable, "-c", SSHD, str(os.stat(sys.argv[3]).st_uid), sys.argv[4]])
    chosen = [c for c in CASES if not sys.argv[2:] or c.__name__ in sys.argv[2:]]
    if len(chosen) > 1:
        return at_once([c.__name__ for c in chosen])
    for one in chosen:
        t = wrong = None
        try:
            t = Terminal()
            one(t)
        except Exception:
            wrong = traceback.format_exc()[-3000:]
        finally:
            if t:
                t.close()
        print(json.dumps([one.__name__, wrong]), flush=True)


if __name__ == "__main__":
    main()
