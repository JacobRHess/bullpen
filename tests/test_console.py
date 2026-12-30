import ctypes
import json
import msvcrt
import os
import shutil
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

import psutil
import pytest

from bullpen.answer import console

TARGET = Path(__file__).with_name("console_target.py")
NODE = shutil.which("node")
NODE_RAW = """
const fs = require("fs");
process.stdin.setRawMode(true);
process.stdin.setEncoding("utf8");
process.stdin.on("data", d => fs.appendFileSync(process.argv[1], JSON.stringify(d) + "\\n"));
console.log("READY");
setTimeout(() => {}, 60000);
"""


def wait_for(check, seconds=10):
    deadline = time.monotonic() + seconds
    while not (result := check()):
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)
    return result


class Target:
    def __init__(self, process, log):
        self.process, self.pid, self.log = process, process.pid, log
        self.created = psutil.Process(self.pid).create_time()

    @property
    def id(self):
        return self.pid, self.created

    def received(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text("utf-8").splitlines()]

    def typed(self):
        return "".join(self.received())

    def ready(self):
        wait_for(self._shows_ready)
        return self

    def _shows_ready(self):
        try:
            return any("READY" in row for row in console.read_screen(*self.id))
        except console.ConsoleError as e:
            # Windows connects a new process to its console a moment after the process exists.
            if e.code != "no_console":
                raise
            return False


@pytest.fixture(autouse=True)
def only_own_pids(monkeypatch):
    monkeypatch.setenv(console.ALLOWLIST, "")


@pytest.fixture
def launch(tmp_path, monkeypatch):
    started = []

    def start(mode, *size, command=None, flags=subprocess.CREATE_NEW_CONSOLE):
        log = tmp_path / f"{len(started)}.log"
        command = command or [sys.executable, str(TARGET), mode]
        hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
        process = subprocess.Popen([*command, str(log), *map(str, size)], creationflags=flags, startupinfo=hidden)
        started.append(process)
        monkeypatch.setenv(console.ALLOWLIST, ",".join(str(p.pid) for p in started))
        return Target(process, log)

    yield start
    for process in started:
        stop(process)


def stop(process):
    if process.poll() is None:
        for child in psutil.Process(process.pid).children(recursive=True):
            child.kill()
        process.kill()
    process.wait(5)


class PseudoConsole:
    """What Windows Terminal gives the programs in its tabs, without a window."""

    def __init__(self, command, width, height):
        self.k32 = k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.ClosePseudoConsole.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.UpdateProcThreadAttribute.argtypes = [
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.c_size_t,
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        in_read, self.in_write = os.pipe()
        out_read, out_write = os.pipe()
        self.console = wintypes.HANDLE()
        size = wintypes.DWORD(width | height << 16)
        pipes = [wintypes.HANDLE(msvcrt.get_osfhandle(fd)) for fd in (in_read, out_write)]
        assert k32.CreatePseudoConsole(size, *pipes, 0, ctypes.byref(self.console)) == 0
        os.close(in_read)
        os.close(out_write)
        self.drain = threading.Thread(target=self._drain, args=(out_read,), daemon=True)
        self.drain.start()

        length = ctypes.c_size_t()
        k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(length))
        attributes = ctypes.create_string_buffer(length.value)
        assert k32.InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(length))
        assert k32.UpdateProcThreadAttribute(
            attributes, 0, 0x20016, self.console, ctypes.sizeof(wintypes.HANDLE), None, None
        )
        startup = (ctypes.c_uint64 * 14)()
        startup[0] = ctypes.sizeof(startup)
        # STARTF_USESTDHANDLES with empty handles: do not inherit the pipes of the test runner.
        ctypes.c_uint32.from_buffer(startup, 60).value = 0x100
        startup[13] = ctypes.addressof(attributes)
        created = (wintypes.HANDLE * 3)()
        assert k32.CreateProcessW(
            None,
            ctypes.create_unicode_buffer(subprocess.list2cmdline(command)),
            None,
            None,
            False,
            0x80000,
            None,
            None,
            startup,
            created,
        ), ctypes.get_last_error()
        self.handle = created[0]
        self.pid = ctypes.cast(created, ctypes.POINTER(wintypes.DWORD))[4]

    @staticmethod
    def _drain(fd):
        with open(fd, "rb", buffering=0) as pipe:
            while pipe.read(4096):
                pass

    def close(self):
        for child in psutil.Process(self.pid).children(recursive=True):
            child.kill()
        self.k32.TerminateProcess(self.handle, 1)
        self.k32.WaitForSingleObject(self.handle, 5000)
        self.k32.ClosePseudoConsole(self.console)
        os.close(self.in_write)
        self.drain.join(5)
        self.k32.CloseHandle(self.handle)


def failure(call, *args):
    with pytest.raises(console.ConsoleError) as caught:
        call(*args)
    return caught.value


SAMPLE = "Yes, caf\u00e9 na\u00efve \u6f22\u5b57 \U0001f600 \U0001f468\u200d\U0001f469 \u2714\ufe0f ok"


def test_cooked_input_receives_unicode_exactly(launch):
    target = launch("cooked").ready()
    console.send_text(*target.id, SAMPLE)
    time.sleep(0.3)
    assert target.received() == []
    console.send_key(*target.id, "enter")
    assert wait_for(target.received) == [SAMPLE]


def test_raw_input_receives_unicode_and_keys(launch):
    target = launch("raw").ready()
    console.send_text(*target.id, SAMPLE)
    console.send_key(*target.id, "enter")
    wait_for(lambda: "\r" in target.received())
    utf16 = target.typed().encode("utf-16-le", "surrogatepass")
    assert utf16.decode("utf-16-le") == SAMPLE + "\r"


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_line_breaks_never_arrive_as_enter(launch, newline):
    target = launch("raw").ready()
    console.send_text(*target.id, f"one{newline}two{newline}")
    wait_for(lambda: len(target.received()) >= 8)
    assert target.typed() == "one\ntwo\n"


def test_multi_line_text_does_not_submit_cooked_input(launch):
    target = launch("cooked").ready()
    console.send_text(*target.id, "one\ntwo")
    time.sleep(0.5)
    assert target.received() == []
    console.send_key(*target.id, "enter")
    wait_for(target.received)
    assert len(target.received()) == 1


def test_vt_input_gets_escape_sequences(launch):
    target = launch("vt").ready()
    console.send_text(*target.id, SAMPLE + "\nmore")
    for name in ("up", "down", "shift+tab", "escape", "1", "Y", "enter"):
        console.send_key(*target.id, name)
    wait_for(lambda: target.typed().endswith("\r"))
    utf16 = target.typed().encode("utf-16-le", "surrogatepass")
    assert utf16.decode("utf-16-le") == SAMPLE + "\nmore\x1b[A\x1b[B\x1b[Z\x1b1Y\r"


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_node_raw_mode(launch):
    target = launch("node", command=[NODE, "-e", NODE_RAW]).ready()
    console.send_text(*target.id, SAMPLE + "\nmore")
    for name in ("up", "2", "enter"):
        console.send_key(*target.id, name)
    wait_for(lambda: target.typed().endswith("\r"))
    assert target.typed() == SAMPLE + "\nmore\x1b[A2\r"


def test_key_events_carry_key_codes(launch):
    target = launch("events").ready()
    for name in ("down", "a", "A", "newline", "enter"):
        console.send_key(*target.id, name)
    wait_for(lambda: len(target.received()) == 5)
    assert target.received() == [
        [0x28, 0, 0x100],
        [0x41, ord("a"), 0],
        [0x41, ord("A"), 0x10],
        [0x4A, 0x0A, 0x08],
        [0x0D, 0x0D, 0],
    ]


def test_long_text_arrives_whole(launch):
    target = launch("vt").ready()
    text = "".join(f"{i:05d}\u00e9 " for i in range(console.MAX_TEXT // 7))
    console.send_text(*target.id, text)
    wait_for(lambda: len(target.typed()) >= len(text))
    assert target.typed() == text


def test_screen_text_wide_characters_and_wrapping(launch):
    rows = launch("text", 100, 20).ready().id
    rows = console.read_screen(*rows)
    assert len(rows) == 20
    assert rows[0] == "caf\u00e9 \u276f \u2500\u2502 \u6f22\u5b57 end"
    assert rows[1:3] == ["W" * 100, "W" * 30 + "|"]
    assert rows[3].endswith(" done")
    assert rows[4:6] == ["  indented", "READY"]


def test_small_window_shows_only_visible_rows(launch):
    target = launch("cooked", 30, 5).ready()
    rows = console.read_screen(*target.id)
    assert len(rows) == 5
    assert rows[:2] == ["READY", "Allow?"]
    console.send_text(*target.id, "x" * 40)
    wait_for(lambda: console.read_screen(*target.id)[2] == "x" * 17)
    assert console.read_screen(*target.id)[1] == "Allow? " + "x" * 23


def test_minimised_window(launch):
    target = launch("minimised").ready()
    assert "Allow?" in console.read_screen(*target.id)
    console.send_text(*target.id, "fine")
    console.send_key(*target.id, "enter")
    assert wait_for(target.received) == ["fine"]


def test_alternate_screen(launch):
    rows = console.read_screen(*launch("alternate").ready().id)
    assert rows[:2] == ["on the alternate screen", "READY"]


def test_pseudo_console_like_windows_terminal(tmp_path, monkeypatch):
    log = tmp_path / "pty.log"
    terminal = PseudoConsole([sys.executable, str(TARGET), "vt", str(log)], 90, 25)
    try:
        monkeypatch.setenv(console.ALLOWLIST, str(terminal.pid))
        target = Target(terminal, log).ready()
        assert len(console.read_screen(*target.id)) == 25
        console.send_text(*target.id, SAMPLE + "\nmore")
        console.send_key(*target.id, "down")
        console.send_key(*target.id, "enter")
        wait_for(lambda: target.typed().endswith("\r"))
        utf16 = target.typed().encode("utf-16-le", "surrogatepass")
        assert utf16.decode("utf-16-le") == SAMPLE + "\nmore\x1b[B\r"
    finally:
        terminal.close()


def test_scrolled_back_window_is_refused(launch):
    target = launch("scrolled", 80, 20)
    wait_for(target.received)
    assert failure(console.read_screen, *target.id).code == "scrolled"


def test_screen_that_never_settles_is_refused(launch):
    target = launch("flicker")
    wait_for(target.received)
    assert failure(console.read_screen, *target.id).code == "unstable"


def test_wrong_start_time_is_refused_before_anything_is_sent(launch):
    target = launch("raw").ready()
    for call, extra in ((console.read_screen, ()), (console.send_text, ("no",))):
        error = failure(call, target.pid, target.created - 1, *extra)
        assert (error.code, error.may_have_sent) == ("replaced", False)
    time.sleep(0.3)
    assert target.received() == []


def test_exited_process(launch):
    target = launch("exit").ready()
    console.send_key(*target.id, "enter")
    target.process.wait(5)
    error = failure(console.send_text, *target.id, "no")
    assert (error.code, error.may_have_sent) == ("gone", False)


def test_process_that_exits_while_a_call_waits(launch, monkeypatch):
    target = launch("raw").ready()
    conhost = own_conhost(target)
    conhost.suspend()
    errors = []
    sender = threading.Thread(target=lambda: errors.append(failure(console.send_text, *target.id, "no")))
    sender.start()
    time.sleep(1)
    target.process.kill()
    conhost.resume()
    sender.join(15)
    assert errors[0].code == "gone"
    assert target.received() == []


def own_conhost(target):
    found = [
        p
        for p in psutil.Process(target.pid).children(recursive=True)
        if p.name().lower() in ("conhost.exe", "openconsole.exe")
    ]
    assert len(found) == 1
    return found[0]


def test_frozen_console_times_out(launch, monkeypatch):
    monkeypatch.setattr(console, "TURN_SECONDS", 0.5)
    monkeypatch.setattr(console, "CALL_SECONDS", 1.5)
    target = launch("raw").ready()
    conhost = own_conhost(target)
    conhost.suspend()
    try:
        started = time.monotonic()
        error = failure(console.send_text, *target.id, "x")
        assert time.monotonic() - started < 4
        assert (error.code, error.may_have_sent) == ("timeout", True)
    finally:
        conhost.resume()


def test_process_without_a_console(launch):
    target = launch(
        "cooked",
        flags=subprocess.DETACHED_PROCESS,
        command=[sys._base_executable, "-c", "import time; time.sleep(30)"],
    )
    assert failure(console.read_screen, *target.id).code == "no_console"


def test_access_denied(launch):
    target = launch("raw").ready()
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    descriptor = ctypes.c_void_p()
    deny_everyone = "D:P(D;;GA;;;WD)"
    assert advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(deny_everyone, 1, ctypes.byref(descriptor), None)
    handle = wintypes.HANDLE(int(target.process._handle))
    assert advapi.SetKernelObjectSecurity(handle, 4, descriptor)
    error = failure(console.send_text, *target.id, "no")
    assert (error.code, error.may_have_sent) == ("access_denied", False)


def test_allowlist_blocks_other_processes(launch, monkeypatch):
    target = launch("raw").ready()
    monkeypatch.setenv(console.ALLOWLIST, "")
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("a helper was started"))
    assert failure(console.read_screen, *target.id).code == "not_allowed"
    assert failure(console.send_key, *target.id, "enter").code == "not_allowed"


def test_parallel_sends_do_not_interleave(launch):
    target = launch("vt").ready()
    texts = [letter * 300 for letter in "abcdef"]
    threads = [threading.Thread(target=console.send_text, args=(*target.id, t)) for t in texts]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    wait_for(lambda: len(target.typed()) >= 1800)
    typed = target.typed()
    assert sorted(typed[i : i + 300] for i in range(0, 1800, 300)) == texts


@pytest.mark.parametrize("text", ["", "a\x1b[A", "\x03", "a\tb", "\x9b", "\ud83d", "x" * 16001])
def test_unsafe_text_is_rejected(text):
    with pytest.raises(ValueError):
        console.send_text(os.getpid(), 0, text)


@pytest.mark.parametrize("name", ["", "ctrl+c", "ab", "\u00e9", "Enter", ";"])
def test_unknown_keys_are_rejected(name):
    with pytest.raises(ValueError):
        console.send_key(os.getpid(), 0, name)


def guard(target, **changed):
    rows = [row for row in console.read_screen(*target.id) if row]
    return {"rows": rows[-2:], "ignore": "", "file": None} | changed


def test_a_guard_that_holds_lets_the_key_through(launch, tmp_path):
    target = launch("cooked").ready()
    witness = tmp_path / "witness.json"
    witness.write_text('{"at": 1, "more": 2}')
    agreed = {"path": str(witness), "fields": {"at": 1}}
    console.send_text(*target.id, "yes", guard(target, file=agreed))
    console.send_key(*target.id, "enter", guard(target, file=agreed))
    assert wait_for(target.received) == ["yes"]


@pytest.mark.parametrize("written", ['{"at": 2}', "{", None])
def test_a_guard_checks_the_file(launch, tmp_path, written):
    target = launch("raw").ready()
    witness = tmp_path / "witness.json"
    if written:
        witness.write_text(written)
    changed = {"path": str(witness), "fields": {"at": 1}}
    error = failure(
        console.send_key,
        *target.id,
        "1",
        {"rows": ["READY"], "ignore": "", "file": changed},
    )
    assert (error.code, error.may_have_sent) == ("changed", False)
    assert target.received() == []


def test_a_guard_checks_the_screen_right_before_the_key(launch):
    target = launch("raw").ready()
    for rows in (["READY?"], ["more", "READY"], ["READY", "more"]):
        error = failure(console.send_text, *target.id, "no", {"rows": rows, "ignore": "", "file": None})
        assert (error.code, error.may_have_sent) == ("changed", False)
    assert target.received() == []
    console.send_key(*target.id, "1", {"rows": ["\u2022EADY"], "ignore": "R\u2022", "file": None})
    assert wait_for(target.received) == ["1"]


def test_keys_that_were_not_read_yet_block_the_next(launch):
    target = launch("text").ready()
    before = guard(target)
    console.send_key(*target.id, "1", before)
    error = failure(console.send_key, *target.id, "1", before)
    assert (error.code, error.may_have_sent) == ("pending", False)
    assert failure(console.read_screen, *target.id, True).code == "pending"
    assert console.read_screen(*target.id)
