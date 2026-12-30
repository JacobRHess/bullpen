"""Claude windows on another computer. The go-between itself is tried in a real Linux terminal, tests/linux, if this PC
has WSL with root in it. Then a Bullpen on this PC writes to a pretend Claude there, through all that lies between."""

import json
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import pytest

from bullpen.answer.claude_prompts import parse
from bullpen.answer.console import ConsoleError
from bullpen.answer.service import AnswerService
from bullpen.crew.everyone import Post, everybody
from bullpen.crew.manager import CrewManager
from bullpen.crew.reach import Reach
from bullpen.crew.talk import Talk
from bullpen.far import window_setup
from bullpen.far.computers import Computer
from bullpen.far.windows import Windows
from bullpen.mail.setup import there
from bullpen.manager.broadcast import Broadcast
from bullpen.manager.meeting import Meeting

ROOT = Path(__file__).parent.parent
FAR = ROOT / "src/bullpen/far"
TRY = Path(__file__).parent / "linux" / "try_window.py"
SCREENS = Path(__file__).parent / "fixtures" / "claude"
SID = "11111111-2222-4333-8444-555555555555"
CASES = re.findall(r"@case\ndef (\w+)", TRY.read_text("utf-8"))


def load_go_between():
    """Its screen and its rules need no Linux, only names that Windows does not have."""
    names = ("fcntl", "termios", "tty") if sys.platform == "win32" else ()
    module = ModuleType("go_between")
    with patch.dict(sys.modules, {name: ModuleType(name) for name in names}):
        exec(compile((FAR / "_window.py").read_text("ascii"), "_window.py", "exec"), module.__dict__)
    return module


window = load_go_between()


# The screen in memory --------------------------------------------------------------------------------------------


def drawn(*parts, rows=5, columns=10):
    screen = window.Screen(rows, columns)
    for part in parts:
        screen.feed(part if isinstance(part, bytes) else part.encode())
    return screen


@pytest.mark.parametrize("path", sorted(SCREENS.glob("*.txt")), ids=lambda p: p.stem)
@pytest.mark.parametrize("alone", [True, False])
def test_a_recorded_screen_is_read_like_on_this_pc(path, alone):
    rows = [r.rstrip() for r in path.read_text("utf-8").split("\n")]
    columns = max(map(len, rows))
    screen = window.Screen(len(rows), columns)
    data = b"\x1b[?1049h" + "".join(
        f"\x1b[{i};1H\x1b[38;2;1;2;3m{row}\x1b[0m\x1b[K" for i, row in enumerate(rows, 1)
    ).encode("utf-8")
    for part in [data] if not alone else (data[i : i + 7] for i in range(0, len(data), 7)):
        screen.feed(part)
    assert screen.settled and screen.text() == rows
    assert parse(screen.text()) == parse(rows)


@pytest.mark.parametrize(
    ("written", "rows"),
    [
        ("abcdefghijKL", ["abcdefghij", "KL"]),
        ("abcdefghij\r\nK", ["abcdefghij", "K"]),
        ("\u6f22\u5b57x\x1b[2Gy", [" y\u5b57x"]),
        ("123456789\u6f22", ["123456789", "\u6f22"]),
        ("e\u0301a", ["e\u0301a"]),
        ("a\r\nb\r\nc\r\nd\r\ne\r\nf", ["b", "c", "d", "e", "f"]),
        ("a\r\nb\r\nc\x1b[1;1H\x1b[1L", ["", "a", "b", "c"]),
        ("a\r\nb\r\nc\x1b[1;1H\x1b[1M", ["b", "c"]),
        ("abcdef\x1b[3G\x1b[2P", ["abef"]),
        ("abcdef\x1b[3G\x1b[2@", ["ab  cdef"]),
        ("abcdef\x1b[3G\x1b[2X", ["ab  ef"]),
        ("abc\x1b[2D\x1b[K", ["a"]),
        ("shell\x1b[?1049hclaude\x1b[?1049l!", ["shell!"]),
        ("\x1b(0qqx\x1b(Bq", ["\u2500\u2500\u2502q"]),
        ("a\x1b]0;a title\x07b\x1bP+q544e\x1b\\c", ["abc"]),
        ("ab\x1b[3bc", ["abbbbc"]),
        ("a\r\nb\r\nc\x1b[2;3r\x1b[3;1H\n\nd", ["a", "", "d"]),
        ("\x1b[?7labcdefghijkl", ["abcdefghil"]),
        ("ab\x1b7\x1b[5;5H\x1b8c", ["abc"]),
    ],
)
def test_what_a_terminal_shows(written, rows):
    assert drawn(written).text() == rows + [""] * (5 - len(rows))


def test_a_drawing_that_is_not_finished_is_known_as_such():
    assert not drawn("\x1b[?2026hhalf").settled
    assert not drawn("text\x1b[3").settled and not drawn("text\x1b]0;tit").settled
    assert drawn("\x1b[?2026hall\x1b[?2026l").settled
    assert drawn("\u6f22".encode()[:2], "\u6f22".encode()[2:]).text()[0] == "\u6f22"


def test_after_a_new_width_only_what_was_drawn_anew_is_believed():
    screen = drawn("one\r\ntwo")
    screen.resize(5, 8)
    assert screen.text()[:2] == ["\ufffd", "\ufffd"]
    screen.feed(b"\x1b[1;1Hnew\x1b[K")
    assert screen.text()[:2] == ["new", "\ufffd"]
    screen.feed(b"\x1b[2J\x1b[1;1Hall")
    assert screen.text() == ["all", "", "", "", ""]


@pytest.mark.parametrize(
    ("words", "is_one"),
    [
        ([], True),
        (["fix the tests"], True),
        (["--resume", SID], True),
        (["-c"], True),
        (["--remote-control"], True),
        (["--", "-p"], True),
        (["-p", "hello"], False),
        (["--model", "opus", "--print"], False),
        (["mcp", "list"], False),
        (["remote-control"], False),
        (["--version"], False),
        (["attach", "abc"], False),
    ],
)
def test_which_words_open_a_window(words, is_one):
    assert window.is_window(words) is is_one


def test_the_mouse_and_answers_of_the_terminal_are_no_keys():
    for data in (b"\x1b[<35;10;10M\x1b[<0;1;1m", b"\x1b[I", b"\x1b[?62;22c", b"\x1b]11;rgb:0/0/0\x1b\\", b"\x1b[5;1R"):
        assert not window.NOT_KEYS.sub(b"", data)
    for data in (b"a", b"\x1b", b"\x1b[A", b"\x1b[<35;10;10Mx", b"\x1b[200~x\x1b[201~", b"\r"):
        assert window.NOT_KEYS.sub(b"", data)


def test_the_setup_sends_what_lies_in_the_repo():
    order = window_setup.order("install", False)
    assert order["program"] == (FAR / "_window.py").read_text("ascii") and order["really"] is False
    for name in ("_window.py", "_windows.py", "_window_setup.py"):
        assert (FAR / name).read_text("utf-8").isascii()


# What comes over the line ----------------------------------------------------------------------------------------

ODD_RELAY = """
import json, re, sys, pathlib
sys.stdin.read(int(re.search(r"read\\((\\d+)\\)", sys.argv[2])[1]))
for line in sys.stdin:
    with open(sys.argv[1] + "/asked", "a") as f:
        f.write(line)
    print(pathlib.Path(sys.argv[1], "says").read_text(), flush=True)
"""


@pytest.fixture
def line(tmp_path):
    def start(command, port=None):
        pipes = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.PIPE)
        return subprocess.Popen([sys.executable, "-c", ODD_RELAY, str(tmp_path), command], **pipes)

    windows = Windows("EVO", start)
    windows.doors = {7: ("34816-5", "99")}
    yield SimpleNamespace(windows=windows, says=lambda what: (tmp_path / "says").write_text(what), folder=tmp_path)
    windows.close()


def test_the_other_side_is_told_which_window_and_which_start(line):
    line.says(json.dumps({"sent": True}))
    line.windows.send_key(7, "99", "enter", {"rows": ["x"], "file": {"path": "C:/x", "fields": {"status": "idle"}}})
    asked = json.loads((line.folder / "asked").read_text())
    guard = {"rows": ["x"], "fields": {"status": "idle"}}
    ask = {"op": "send", "key": "enter", "guard": guard, "pid": 7, "ticks": "99"}
    assert asked == {"door": "34816-5", "ask": ask}


@pytest.mark.parametrize(
    "says",
    [
        "no JSON",
        "[]",
        "{}",
        '{"rows": "x", "session": {}}',
        '{"rows": [1], "session": {}}',
        '{"rows": [], "session": {}}',
        '{"rows": ["x"], "session": null}',
        json.dumps({"rows": ["x"] * 501, "session": {}}),
        json.dumps({"rows": ["x" * 9000], "session": {}}),
        '{"error": "\\u001b[2J made up"}',
        '{"error": ["a"]}',
        '{"error": "changed", "may_have_sent": true}',
    ],
)
def test_odd_answers_are_errors(line, says):
    line.says(says)
    with pytest.raises(ConsoleError) as e:
        line.windows.read(7)
    assert e.value.code in ("helper_failed", "unreachable", "changed")
    assert e.value.may_have_sent is ("may_have_sent" in says)


def test_control_characters_never_reach_the_page(line):
    line.says(json.dumps({"rows": ["a\x1b[2Jb\x9b"], "session": {}}))
    assert line.windows.read(7) == (["a\ufffd[2Jb\ufffd"], {})


def test_a_key_that_may_have_gone_is_said_to_be_so(line):
    line.says("no JSON")
    guard = {"rows": ["x"], "file": {"path": "", "fields": {}}}
    with pytest.raises(ConsoleError) as e:
        line.windows.send_text(7, "99", "text", guard)
    assert e.value.may_have_sent
    with pytest.raises(ConsoleError) as e:
        line.windows.send_text(8, "99", "text", guard)
    assert e.value.code == "gone" and not e.value.may_have_sent
    with pytest.raises(ValueError, match="unknown key"):
        line.windows.send_key(7, "99", "ctrl+c", guard)


# In a real terminal ----------------------------------------------------------------------------------------------


def linux(*args):
    return ["wsl.exe", "-e", "python3", *[in_linux(a) if isinstance(a, Path) else a for a in args]]


def in_linux(path: Path) -> str:
    drive, rest = path.resolve().as_posix().split(":", 1)
    return f"/mnt/{drive.lower()}{rest}"


def has_linux() -> bool:
    if sys.platform != "win32" or not shutil.which("wsl.exe"):
        return False
    code = "import os,sys; assert os.getuid()==0 and sys.version_info>=(3,9)"
    try:
        return subprocess.run(["wsl.exe", "-e", "python3", "-c", code], capture_output=True, timeout=60).returncode == 0
    except subprocess.TimeoutExpired:
        return False


@pytest.fixture(scope="module")
def in_a_terminal():
    if not has_linux():
        pytest.skip("this needs WSL with Python, as root")
    done = subprocess.run(linux(TRY, FAR), capture_output=True, timeout=400)
    return dict(json.loads(line) for line in done.stdout.decode().splitlines())


@pytest.mark.parametrize("name", CASES)
def test_in_a_real_terminal(in_a_terminal, name):
    assert in_a_terminal[name] is None, in_a_terminal[name]


class Linux:
    """A window there that stays open, and a Bullpen here that reaches it as if over SSH."""

    def __init__(self, home):
        self.there = subprocess.Popen(linux(TRY, FAR, "--serve"), stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.at = json.loads(self.there.stdout.readline())
        self.computer = Computer("EVO", "evo", home, self.start)
        self.service = AnswerService(self.snapshot, home / "answers.jsonl", home)
        self.service.far = {"evo": self.computer}
        self.broadcast = Broadcast(self.service, self.snapshot, home)
        self.reach = Reach(self.broadcast, self.snapshot, far=[self.computer])
        self.post = Post(self.broadcast, self.reach)
        self.talk = Talk(self.post, self.reach, SimpleNamespace(reports=list), None)
        self.id = f"far:evo:claude:{SID}:{self.at['pid']}"

    def start(self, command, port=None):
        pipes = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.PIPE)
        return subprocess.Popen(linux(TRY, FAR, "--ssh", self.at["home"], command), **pipes)

    def snapshot(self):
        return {"workers": self.computer.workers()}

    def do(self, what, rest=None):
        self.there.stdin.write(f"{what} {json.dumps(rest)}\n".encode())
        self.there.stdin.flush()
        return json.loads(self.there.stdout.readline())

    def worker(self):
        return next((w for w in self.snapshot()["workers"] if w["id"] == self.id), None)

    def state(self, state):
        return until(lambda: (w := self.worker()) and w["state"] == state and w)

    def ready(self):
        """Its box is empty and it takes a message."""
        return until(lambda: (p := self.service.view(self.id)["prompt"]) and p["kind"] == "composer" and p)

    def close(self):
        self.post.close()
        self.computer.close()
        self.there.stdin.close()
        self.there.wait(30)


def until(check, seconds=25):
    end = time.monotonic() + seconds
    while not (found := check()):
        assert time.monotonic() < end, "it did not come"
        time.sleep(0.1)
    return found


@pytest.fixture(scope="module")
def evo(tmp_path_factory):
    if not has_linux():
        pytest.skip("this needs WSL with Python, as root")
    evo = Linux(tmp_path_factory.mktemp("home"))
    until(evo.worker, 40)
    yield evo
    evo.close()


@pytest.fixture
def idle(evo):
    evo.state("idle")
    evo.ready()
    return evo


def test_the_chat_writes_into_the_window_and_shows_the_answer(idle):
    seen = idle.talk.look(idle.id)
    assert (seen["way"], seen["why"], seen["copy"], seen["most"]) == ("chat", "", "", 800)
    text = "Please look at h\u00e9llo\nand then at the second line"
    idle.talk.say(idle.id, text, False)
    [message] = until(lambda: (m := idle.talk.chat(idle.id)["messages"]) and m[-1]["replyDone"] and m[-1:])
    assert (message["result"], message["reply"]) == ("sent", f"Heard {len(text)} characters.")


def test_a_message_waits_for_the_end_of_the_turn_and_stop_ends_it(idle):
    idle.talk.say(idle.id, "a long job", False)
    idle.state("working")
    offered = until(lambda: idle.talk.look(idle.id)["stop"])
    assert offered.startswith("Presses Esc")
    idle.talk.say(idle.id, "and this after it", False)
    until(lambda: idle.talk.chat(idle.id)["messages"][-1]["result"] == "waiting")
    assert idle.talk.stop(idle.id)["say"].startswith("It stopped.")
    last = until(lambda: (m := idle.talk.chat(idle.id)["messages"][-1])["replyDone"] and m, 40)
    assert (last["text"], last["reply"]) == ("and this after it", "Heard 17 characters.")


def test_a_permission_prompt_is_answered_from_here(idle):
    idle.do("dialog")
    idle.state("waiting")
    prompt = until(lambda: (p := idle.service.view(idle.id)["prompt"]) and p["kind"] == "permission" and p)
    assert prompt["title"] == "Bash command" and "echo hi > one.txt" in prompt["body"]
    idle.talk.say(idle.id, "not into the dialog", False)
    held = until(lambda: (m := idle.talk.chat(idle.id)["messages"][-1])["result"] == "waiting" and m)
    assert idle.do("look")["answered"] == ""
    assert idle.post.stop(held["cancel"]) == 1
    old = idle.service.reply(idle.id, "0" * 64, option="1")
    assert old["result"] == "changed"
    assert idle.service.reply(idle.id, prompt["fingerprint"], option="4")["result"] == "sent"
    assert idle.do("look")["answered"] == "4"
    assert idle.service.reply(idle.id, prompt["fingerprint"], option="4")["result"] == "changed"


def test_a_half_typed_text_of_the_user_stays(idle):
    idle.do("type", "half")
    before = idle.do("look")["screen"]
    idle.talk.say(idle.id, "over it", False)
    message = until(lambda: (m := idle.talk.chat(idle.id)["messages"][-1])["result"] != "sending" and m)
    assert message["result"] == "skipped" and "unsent text" in message["message"]
    assert idle.do("look")["screen"] == before
    idle.do("type", "\x7f" * 4)


def test_everyone_the_manager_and_a_meeting_count_it_in(idle):
    workers = {w["id"]: w for w in idle.snapshot()["workers"]}
    assert idle.id in everybody(workers)
    heard = {a["id"]: a for a in idle.post.audience()}
    assert heard[idle.id]["can"], heard[idle.id]
    manager = CrewManager.__new__(CrewManager)
    manager.snapshot, manager.reach = idle.snapshot, idle.reach
    known = {o["id"]: o for o in manager._others()}
    assert known[idle.id]["can"] and known[idle.id]["computer"] == "EVO"
    meeting = Meeting(idle.snapshot, idle.post, idle.reach, None)
    assert meeting._why_not(idle.id, workers) == ""


def test_two_who_answer_at_once(idle):
    prompt, answers = idle.ready(), []

    def reply(text):
        answers.append(idle.service.reply(idle.id, prompt["fingerprint"], text=text)["result"])

    both = [threading.Thread(target=reply, args=(t,)) for t in ("one", "two")]
    for t in both:
        t.start()
    for t in both:
        t.join()
    assert sorted(answers) in (["busy", "sent"], ["changed", "sent"])


def test_a_window_without_the_go_between_says_how_to_get_there(idle):
    worker = {k: v for k, v in idle.worker().items() if k != "door"}
    pid = worker["detail"]["pid"]
    idle.computer._shut = {pid}
    why = idle.computer.no_way(worker)
    assert f"claude --resume {SID}" in why and idle.computer.command(worker) == f"claude --resume {SID}"
    idle.computer._between = False
    assert "yet" in idle.computer.no_way(worker)
    remote = worker | {"page": "https://claude.ai/code/session_x"}
    idle.computer._shut = set()
    assert "Open it in Claude" in idle.computer.no_way(remote) and idle.computer.command(remote) == ""


def test_the_setup_only_looks_unless_told(idle, capfd):
    script = FAR / "_window_setup.py"
    assert there(idle.computer, window_setup.order("install", False), script) == 0
    assert "Nothing has to change." in capfd.readouterr().out
    assert there(idle.computer, window_setup.order("uninstall", False), script) == 0
    said = capfd.readouterr().out
    assert "Takes the block of Bullpen out of" in said and "This was only a look." in said
    assert idle.worker()["door"]
