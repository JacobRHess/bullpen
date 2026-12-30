"""Another computer, played by a small program on this one that answers what the test wrote down for it."""

import base64
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from bullpen.brain import read_brain
from bullpen.collect import Collector
from bullpen.crew.everyone import Post, everybody
from bullpen.crew.manager import CrewManager
from bullpen.crew.reach import ALONE, Note, Reach, Unsure
from bullpen.crew.talk import Talk
from bullpen.far import computers as module
from bullpen.far.computers import CannotLook, Computer, computers
from bullpen.manager.meeting_manager import MeetingManager
from bullpen.memorizer import CannotMemorize, Memorizer
from bullpen.server import with_far
from bullpen.thoughts import Thoughts

SID, OTHER = "11111111-2222-4333-8444-555555555555", "99999999-2222-4333-8444-555555555555"
SES = "ses_abcd1234"
LINK = """
import re, sys, pathlib
state = pathlib.Path(sys.argv[1])
sys.stdin.read(int(re.search(r"read\\((\\d+)\\)", sys.argv[2])[1]))
for line in sys.stdin:
    with open(state / "asked", "a") as f:
        f.write(line)
    print((state / "answer").read_text(), flush=True)
"""
DESK = """
import json, pathlib, re, sys
state = pathlib.Path(sys.argv[1])
code = re.search(r"stdin\\.read\\((\\d+)\\)", sys.argv[2])
sys.stdin.read(int(code[1])) if code else None
def hear(heard):
    with open(state / "desk", "a") as f:
        f.write(json.dumps([sys.argv[2], heard]) + "\\n")
hear(sys.stdin.readline() if code else sys.stdin.read())
for line in (state / "says").read_text().splitlines(True):
    print(line, end="", flush=True)
    if '"ask"' in line:
        hear(sys.stdin.readline())
sys.stderr.write((state / "moans").read_text() if (state / "moans").exists() else "")
"""


def line(kind, content, stop="end_turn"):
    message = {"role": kind, "content": content, "stop_reason": stop, "model": "claude-x"}
    return (
        json.dumps({"type": kind, "timestamp": "2026-12-25T10:00:00Z", "uuid": content[:5], "message": message}) + "\n"
    )


def file(key, text, at=0, stamp=10**18):
    return [key, at, stamp, base64.b64encode(text.encode()).decode()]


class There:
    def __init__(self, home: Path):
        self.home, self.state = home, home / "there"
        self.state.mkdir()
        self.commands = []
        now = int(time.time() * 1000)
        session = {"pid": 71, "sessionId": SID, "startedAt": now - 5000, "name": "Tidy\nthe lab", "status": "idle"}
        self.answer = {
            "claude": {
                "sessions": [session | {"cwd": "/home/x", "statusUpdatedAt": now, "shell": False}],
                "installed": True,
                "files": [file(f"{SID}/", line("user", "Tidy it") + line("assistant", "Tidied."))],
                "present": [f"{SID}/"],
                "more": False,
            },
            "ollama": [
                {"name": "fast:7b", "size": 2**32, "loaded": True, "busy": True, "memory": 2**32, "room": 4096},
                {"name": "big:70b", "size": 2**36, "loaded": False, "busy": None, "memory": None, "room": None},
            ],
            "opencode": {
                "windows": 1,
                "started": now,
                "sessions": [
                    {"id": SES, "title": "Plan", "directory": "/home/x", "time_created": now, "time_updated": now}
                    | {"busy": True, "model": "fast", "stamp": [1, 2, True], "messages": self.messages()}
                    | {"port": None, "agent": "plan"}
                ],
                "installed": True,
            },
            "comfyui": {"started": now / 1000, "running": 1, "waiting": 2},
            "machine": {"busy": 97, "used": 90 * 2**30, "total": 120 * 2**30},
            "errors": {},
        }
        self.computer = Computer("EVO", "evo", home, self.start)

    @staticmethod
    def messages():
        parts = [{"type": "text", "text": "Here is the plan."}]
        return [
            {"id": "m2", "type": "assistant", "time_created": 2, "data": {"content": parts}},
            {"id": "m1", "type": "user", "time_created": 1, "data": {"text": "Make a plan"}},
        ]

    def start(self, command, port=None):
        self.commands.append(command)
        code = LINK if port else DESK
        pipes = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.PIPE)
        return subprocess.Popen([sys.executable, "-c", code, str(self.state), command], **pipes)

    def look(self):
        (self.state / "answer").write_text(json.dumps(self.answer))
        self.computer._look()
        self.computer._wanted = 0
        return {w["id"].split(":", 2)[2]: w for w in self.computer._workers}

    def says(self, *events):
        (self.state / "says").write_text("".join(json.dumps(e) + "\n" for e in events))

    def told(self):
        return [json.loads(x) for x in (self.state / "desk").read_text().splitlines()]


@pytest.fixture
def there(tmp_path):
    (tmp_path / ".bullpen").mkdir()
    there = There(tmp_path)
    yield there
    there.computer.close()


def test_everybody_there_is_seen(there):
    seen = there.look()
    assert there.computer.faults == []
    assert set(seen) == {
        f"claude:{SID}:71",
        "claude-desk",
        "opencode-desk",
        "ollama:fast:7b",
        "ollama:big:70b",
        f"opencode:{SES}",
        "comfyui",
    }
    assert all(w["place"] == "EVO" and w["id"].startswith("far:evo:") for w in seen.values())
    assert seen[f"claude:{SID}:71"]["name"] == "Tidy the lab"
    assert (seen["ollama:fast:7b"]["state"], seen["ollama:big:70b"]["activity"]) == ("working", "Not loaded")
    assert seen["comfyui"]["activity"] == "Making an image, 2 queued"


def test_their_brains_and_thoughts_are_read_from_the_copies(there):
    seen, home = there.look(), there.home
    claude, code, desk = seen[f"claude:{SID}:71"], seen[f"opencode:{SES}"], seen["claude-desk"]
    for found in (there.computer.transcripts, {}):
        assert [s["text"] for s in read_brain(home, claude, found.get(claude["id"]))["steps"]] == ["Tidy it", "Tidied."]
        steps = read_brain(home, code, found.get(code["id"]))["steps"]
        assert [s["text"] for s in steps] == ["Make a plan", "Here is the plan."]
    assert read_brain(home, desk)["steps"] == []
    assert read_brain(home, seen["comfyui"])["steps"] == read_brain(home, seen["ollama:fast:7b"])["steps"] == []
    assert Thoughts(home).add([claude, code], there.computer.transcripts, lambda id: None) is None
    assert claude["thought"]["text"] == "Tidied."


def test_only_what_is_new_is_copied(there):
    there.look()
    more = line("user", "And now?")
    size = (there.computer._path(f"{SID}/")).stat().st_size
    there.answer["claude"]["files"] = [file(f"{SID}/", more, at=size)]
    worker = there.look()[f"claude:{SID}:71"]
    asked = json.loads((there.state / "asked").read_text().splitlines()[1])
    assert asked["have"] == {f"{SID}/": [size, 10**18]} and asked["opencode"] == {SES: [1, 2, True]}
    assert [s["text"] for s in read_brain(there.home, worker)["steps"]][-1] == "And now?"


def test_a_session_that_ended_leaves_no_copy(there):
    there.look()
    path = there.computer._path(f"{SID}/")
    assert path.exists()
    there.answer["claude"] |= {"sessions": [], "files": [], "present": []}
    there.answer["opencode"] = None
    assert f"claude:{SID}:71" not in there.look()
    assert not path.exists()


@pytest.mark.parametrize(
    "key",
    [
        "../../../evil",
        f"{SID}/../../../../evil.jsonl",
        f"{SID}/subagents/../../agent-x.jsonl",
        f"{SID}/subagents\\..\\agent-x.jsonl",
        f"{SID}/subagents/agent-x.jsonl:stream",
        f"{SID}/subagents/agent-x.exe",
        "C:/evil.jsonl",
        "/evil",
        f"{SID}/\n",
    ],
)
def test_it_cannot_choose_where_a_copy_goes(there, key):
    there.answer["claude"]["files"].append(file(key, "evil"))
    there.look()
    assert not [p for p in there.home.rglob("*") if p.is_file() and p.read_bytes() == b"evil"]


def test_what_a_subagent_leaves_has_a_place(there):
    for rest in (
        "agent-a1.jsonl",
        "agent-a1.meta.json",
        "workflows/wf_1/agent-a.jsonl",
        "workflows/wf_1/journal.jsonl",
    ):
        assert there.computer._path(f"{SID}/subagents/{rest}").is_relative_to(there.computer.folder)
    assert there.computer._path(f"{SID}/workflows/wf_1.json")


@pytest.mark.parametrize(
    "spoil",
    [
        lambda a: a["claude"]["sessions"][0].update(sessionId="../../x"),
        lambda a: a["claude"]["sessions"][0].update(pid="7/../8"),
        lambda a: a["opencode"]["sessions"][0].update(id="ses_../../../evil"),
        lambda a: a["ollama"][0].update(name="x; rm -rf /"),
    ],
)
def test_an_odd_answer_is_a_fault_and_hides_no_other_program(there, spoil):
    spoil(there.answer)
    seen = there.look()
    assert len(there.computer.faults) == 1
    assert "comfyui" in seen


def test_a_flood_of_people_is_cut(there):
    model = there.answer["ollama"][0]
    there.answer["ollama"] = [model | {"name": f"m{n}"} for n in range(5000)]
    assert len(there.look()) <= module.MOST_PEOPLE
    there.answer["ollama"] = [model]
    there.look()
    assert list(there.computer._runs) == [model["name"]]
    assert len(list((there.home / ".bullpen/far/evo/progress").glob("*.json"))) <= 2


def test_a_computer_that_is_off_hides_nobody_here(tmp_path):
    def start(command, port=None):
        code = "import sys; sys.exit('ssh: connect to host evo port 22: Connection timed out')"
        return subprocess.Popen(
            [sys.executable, "-c", code], **dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.PIPE)
        )

    collector = Collector(tmp_path)
    collector.processes = SimpleNamespace(scan=lambda pids=(): {})
    collector.gpu = lambda: None
    collector.computers = [far := Computer("EVO", "evo", tmp_path, start)]
    try:
        until(lambda: collector.snapshot()["errors"].get("EVO"))
        seen = collector.snapshot()
        assert "EVO does not answer. ssh: connect to host evo port 22: Connection timed out" in seen["errors"]["EVO"]
        assert seen["unread"] == ["EVO"] and seen["workers"] == []
    finally:
        far.close()


def until(ask, seconds=20):
    end = time.monotonic() + seconds
    while not (got := ask()):
        assert time.monotonic() < end, "it took too long"
        time.sleep(0.05)
    return got


def office_of(there):
    collector = Collector(there.home)
    collector.processes = SimpleNamespace(scan=lambda pids=(): {})
    collector.gpu = lambda: None
    collector.computers = [there.computer]
    return collector


def test_one_that_is_cut_off_stays_as_it_was_and_comes_back(there, monkeypatch):
    monkeypatch.setattr(module, "FIRST_RETRY_SECONDS", 0.1)
    (there.state / "answer").write_text(json.dumps(there.answer))
    collector, begin = office_of(there), there.start
    until(lambda: collector.snapshot()["workers"])

    def off(command, port=None):
        raise CannotLook("EVO does not answer.")

    there.computer.start = off
    module.stop(there.computer._link)
    until(lambda: collector.snapshot()["unread"])
    seen = collector.snapshot()
    assert len(seen["workers"]) == 7 and all("stale" in w for w in seen["workers"])
    assert re.search(r"EVO does not answer\. It was last seen at \d.*, and what is shown", seen["errors"]["EVO"])
    assert seen["far"] == []
    claude = next(w for w in seen["workers"] if w["id"].startswith("far:evo:claude:"))
    assert [s["text"] for s in read_brain(there.home, claude)["steps"]] == ["Tidy it", "Tidied."]

    asked = len((there.state / "asked").read_text().splitlines())
    there.computer.start = begin
    back = until(lambda: not (s := collector.snapshot())["errors"] and s)
    assert not any("stale" in w for w in back["workers"])
    again = json.loads((there.state / "asked").read_text().splitlines()[asked])
    assert again["have"] and again["wait"] == 0 and again["opencode"] == {}


def test_one_that_hangs_is_called_slow_before_it_is_given_up(there, monkeypatch):
    (there.state / "answer").write_text(json.dumps(there.answer))
    monkeypatch.setattr(module, "SLOW_SECONDS", 0.5)
    collector = office_of(there)
    until(lambda: collector.snapshot()["workers"])
    let_go = threading.Event()
    answer = there.computer._answer
    there.computer._answer = lambda link: (let_go.wait(20), answer(link))[1]
    slow = until(lambda: (s := collector.snapshot())["errors"] and s)
    assert "EVO is slow to answer. It was last seen at" in slow["errors"]["EVO"]
    assert len(slow["workers"]) == 7 and all("stale" in w for w in slow["workers"])
    let_go.set()
    until(lambda: not collector.snapshot()["errors"])
    assert len(there.commands) == 1


def test_the_office_has_them_beside_its_own(there):
    (there.state / "answer").write_text(json.dumps(there.answer))
    collector = office_of(there)
    until(lambda: collector.snapshot()["workers"])
    seen = collector.snapshot()
    assert len(seen["workers"]) == 7 and seen["errors"] == {}
    assert f"far:evo:claude:{SID}:71" in collector.transcripts
    assert seen["far"] == [{"name": "EVO"} | there.answer["machine"]]
    [item] = with_far(None, seen["far"])
    assert item["percent"] == 75 and item["note"].startswith("90 of 120 GB")


# Talking ----------------------------------------------------------------------------------------------


def note(text="Hello", to="claude-desk"):
    return Note(f"far:evo:{to}", "x", "x", text)


INIT = {"type": "system", "subtype": "init"}
ANSWER = {"type": "result", "result": "Hello yourself."}


def test_claude_there_is_told_and_keeps_the_conversation(there):
    there.look()
    there.says(INIT, {"type": "assistant", "message": {"content": [{"type": "text", "text": "Hello"}]}}, ANSWER)
    first, second = note('Say "hi"; rm -rf ~ $(whoami)'), note("Again")
    there.computer.tell(first, False)
    there.computer.tell(second, False)
    assert (first.result, first.reply, first.done) == ("sent", "Hello yourself.", True)
    [[began, heard], [went_on, _]] = there.told()
    assert heard == 'Say "hi"; rm -rf ~ $(whoami)' and "rm -rf" not in began
    session = re.search(r"--session-id (\S+)$", began)[1]
    assert went_on.endswith(f"--resume {session}")
    assert "--permission-mode default" in began and "dangerously" not in began
    assert Computer("EVO", "evo", there.home).claude.session == session


def test_a_conversation_that_is_gone_begins_anew(there):
    desk = there.computer.claude
    desk.kept.write_text(json.dumps({"session": OTHER}))
    desk.session, desk.used = desk._remembered()
    there.look()
    there.says()
    (there.state / "moans").write_text(f"No conversation found with session ID: {OTHER}")
    with pytest.raises(module.CannotReach, match="Send it again"):
        there.computer.tell(note(), False)
    assert desk.session != OTHER and not desk.used


@pytest.mark.parametrize("events, error", [((), module.CannotReach), ((INIT,), Unsure)])
def test_no_answer_is_said(there, events, error):
    there.look()
    there.says(*events)
    with pytest.raises(error, match="ended without an answer"):
        there.computer.tell(note(), False)
    assert not there.computer.busy("far:evo:claude-desk")


BEGUN = {"session": "ses_new12345"}, {"took": True}
ASK = {"ask": {"id": "per_1", "what": "bash", "detail": "ls -l"}}


def test_opencode_there_is_told_and_keeps_the_conversation(there):
    there.look()
    there.says(*BEGUN, {"text": "Let me look."}, {"text": "Done."}, {"end": "", "last": "Done."})
    first, second = note("/x; rm -rf ~ $(whoami)", "opencode-desk"), note("Again", "opencode-desk")
    there.computer.tell(first, False)
    there.computer.tell(second, False)
    assert (first.result, first.reply, first.done) == ("sent", "Let me look.\n\nDone.", True)
    [[began, heard], [_, went_on]] = there.told()
    assert json.loads(heard)["text"] == "/x; rm -rf ~ $(whoami)" and "rm -rf" not in began
    assert (json.loads(heard)["session"], json.loads(went_on)["session"]) == (None, "ses_new12345")
    session = there.answer["opencode"]["sessions"][0] | {"id": "ses_new12345", "busy": False}
    there.answer["opencode"]["sessions"].append(session)
    seen = there.look()
    assert "opencode:ses_new12345" not in seen and f"opencode:{SES}" in seen
    desk = seen["opencode-desk"]
    path = there.computer.transcripts[desk["id"]]
    assert [s["text"] for s in read_brain(there.home, desk, path)["steps"]] == ["Make a plan", "Here is the plan."]
    Thoughts(there.home).add([desk], there.computer.transcripts, lambda id: None)
    assert desk["thought"]["text"] == "Here is the plan."


def test_what_opencode_there_reports_is_said(there):
    there.look()
    there.says(*BEGUN, {"end": "No memory", "last": ""})
    told = note(to="opencode-desk")
    there.computer.tell(told, False)
    assert "OpenCode reported an error: No memory" in told.message
    there.says(*BEGUN)
    with pytest.raises(Unsure, match="without an answer"):
        there.computer.tell(note(to="opencode-desk"), False)


def asked(there, *more, to="opencode-desk"):
    """Tells the one there, which then asks for permission."""
    there.answer["opencode"]["sessions"][0]["busy"] = False
    there.look()
    there.says(*BEGUN, *more)
    told = note(to=to)
    thread = threading.Thread(target=there.computer.tell, args=(told, False))
    thread.start()
    until(lambda: told.asks)
    return told, thread


@pytest.mark.parametrize("to", ["opencode-desk", f"opencode:{SES}"])
@pytest.mark.parametrize("yes", [True, False])
def test_the_user_is_asked_for_permission_and_the_answer_goes_there(there, to, yes):
    told, thread = asked(there, ASK, {"end": "", "last": "Done."}, to=to)
    ask = told.shown()["ask"]
    assert (ask["wants"], ask["detail"], ask["whole"]) == ("It wants to run this command", "ls -l", True)
    seen = there.look()[to]
    assert (seen["state"], seen["activity"]) == ("waiting", "Needs your permission")
    with pytest.raises(module.CannotReach, match="no longer waits"):
        there.computer.allow(told.worker, "per_other", True)
    there.computer.allow(told.worker, "per_1", yes)
    thread.join(10)
    assert json.loads(there.told()[1][1]) == {"allow": "per_1", "yes": yes}
    assert (told.reply, told.done, told.shown()["ask"]) == ("Done.", True, None)
    with pytest.raises(module.CannotReach, match="no longer waits"):
        there.computer.allow(told.worker, "per_1", True)


@pytest.mark.parametrize(
    ("detail", "shown"),
    [
        ("x" * 20_001, "x" * 20_000),
        ("ls" + " " * 19_999, "ls" + " " * 19_998),
        ("echo a\u200b\u2066b", "echo a\ufffd\ufffdb"),
        ("echo ok\rrm", "echo ok\ufffdrm"),
        (" ", " "),
    ],
)
def test_what_cannot_be_shown_whole_can_only_be_refused(there, detail, shown):
    long = {"ask": ASK["ask"] | {"detail": detail}}
    told, thread = asked(there, long, {"end": "", "last": "Done."})
    ask = told.shown()["ask"]
    assert (ask["detail"], ask["whole"]) == (shown, False)
    with pytest.raises(module.CannotReach):
        there.computer.allow(told.worker, "per_1", True)
    there.computer.allow(told.worker, "per_1", False)
    thread.join(10)
    assert told.done and len(there.told()) == 2


def test_a_permission_answered_there_is_not_asked_here_any_more(there):
    there.look()
    there.says(*BEGUN, {"answered": "per_1"}, {"end": "", "last": "Done."})
    told = note(to="opencode-desk")
    told.asks = {"per_1": {"id": "per_1"}}
    there.computer.tell(told, False)
    assert told.shown()["ask"] is None


def test_only_opencode_there_asks_for_permission_here(there):
    there.look()
    for id in ("claude-desk", "ollama:fast:7b", "opencode:ses_other123"):
        with pytest.raises(module.CannotReach):
            there.computer.allow(f"far:evo:{id}", "per_1", True)


def test_a_window_of_opencode_with_a_port_is_written_into(there):
    window = f"opencode:{SES}"
    there.answer["opencode"]["sessions"][0]["port"] = 4096
    worker = there.look()[window]
    assert worker["door"] and there.computer.no_way(worker) == "" and there.computer.instead(worker) is None
    there.says(
        {
            "info": {"role": "assistant"},
            "parts": [{"type": "reasoning", "text": "Hm"}, {"type": "text", "text": "Yes."}],
        }
    )
    told = note("'; rm -rf ~ $(whoami)", window)
    there.computer.tell(told, False)
    assert (told.result, told.reply, told.done) == ("sent", "Yes.", True)
    [[command, heard]] = there.told()
    assert command.endswith(f" http://127.0.0.1:4096/session/{SES}/message") and "rm -rf" not in command
    assert json.loads(heard) == {"agent": "plan", "parts": [{"type": "text", "text": "'; rm -rf ~ $(whoami)"}]}


def test_a_session_under_remote_control_is_opened_in_claude(there):
    session, id = there.answer["claude"]["sessions"][0], f"claude:{SID}:71"
    assert "page" not in there.look()[id]
    session["bridgeSessionId"] = "session_01abcdefgh"
    worker = there.look()[id]
    assert worker["page"] == "https://claude.ai/code/session_01abcdefgh"
    assert "Open it in Claude" in there.computer.no_way(worker) and there.computer.instead(worker) is None
    session["bridgeSessionId"] = "session_01abcdefgh/../../evil"
    there.look()
    assert any("odd address" in f for f in there.computer.faults)


@pytest.mark.parametrize("port", ["4096; reboot", 0, 70000, True])
def test_an_odd_port_is_never_used(there, port):
    there.answer["opencode"]["sessions"][0] |= {"port": port, "busy": False}
    there.look()
    there.says(*BEGUN)
    with pytest.raises(Unsure):
        there.computer.tell(note(to=f"opencode:{SES}"), False)
    assert "curl" not in there.told()[0][0]


def test_a_conversation_without_a_port_is_gone_on_with(there):
    window, session = f"opencode:{SES}", there.answer["opencode"]["sessions"][0]
    session |= {"busy": False, "directory": "/home/x/it's $(here)", "agent": "plan; reboot"}
    worker = there.look()[window]
    assert worker["door"] and there.computer.no_way(worker) == "" and there.computer.instead(worker) is None
    there.says(*BEGUN, {"end": "", "last": "Yes."})
    told = note("'; rm -rf ~ $(whoami)", window)
    there.computer.tell(told, False)
    assert (told.result, told.reply, told.done) == ("sent", "Yes.", True)
    [[command, heard]] = there.told()
    assert not any(odd in command for odd in ("rm -rf", "$(here)", "reboot"))
    order = json.loads(heard)
    assert (order["session"], order["folder"], order["agent"]) == (SES, "/home/x/it's $(here)", "plan; reboot")
    assert order["text"] == "'; rm -rf ~ $(whoami)"


def test_one_that_works_in_its_window_is_not_disturbed(there):
    there.look()
    with pytest.raises(module.CannotReach, match="still"):
        there.computer.tell(note(to=f"opencode:{SES}"), False)
    assert not (there.state / "desk").exists()


def test_a_conversation_that_is_gone_is_said(there):
    there.answer["opencode"]["sessions"][0]["busy"] = False
    there.look()
    there.says({"gone": True})
    with pytest.raises(module.CannotReach, match="no longer there"):
        there.computer.tell(note(to=f"opencode:{SES}"), False)


def test_a_window_that_does_not_answer_is_said(there):
    there.answer["opencode"]["sessions"][0]["port"] = 4096
    there.look()
    there.says({"name": "NotFoundError", "data": {"message": "Session not found"}})
    told = note(to=f"opencode:{SES}")
    there.computer.tell(told, False)
    assert "Session not found" in told.message
    there.says()
    for moan, error in (("curl: (7) Failed to connect", module.CannotReach), ("curl: (52) Empty reply", Unsure)):
        (there.state / "moans").write_text(moan)
        with pytest.raises(error):
            there.computer.tell(note(to=f"opencode:{SES}"), False)


def test_an_odd_session_of_opencode_is_never_kept(there):
    there.look()
    there.says({"session": "ses_x; rm -rf ~"})
    with pytest.raises(ValueError, match="odd id"):
        there.computer.tell(note(to="opencode-desk"), False)
    assert there.computer.opencode.session is None and not there.computer.opencode.kept.exists()


def test_commands_do_not_go_through(there):
    there.look()
    for text in ("/clear", "!ls"):
        with pytest.raises(module.CannotReach, match="Commands"):
            there.computer.tell(note(text), False)
    assert not (there.state / "desk").exists()


class Office:
    def __init__(self, there):
        self.workers = list(there.look().values())
        self.broadcast = SimpleNamespace(audience=list, look=lambda id: pytest.fail("no terminal of this PC is one"))
        self.asked = []
        there.computer.ollama = SimpleNamespace(
            look=lambda name: (None, {"model": name, "gb": 64.0} if name.startswith("big") else None),
            busy=lambda name: False,
            chat=lambda note, name, load: (self.asked.append((name, note.text)), note.end(reply="Hi", result="sent")),
        )
        self.reach = Reach(self.broadcast, lambda: {"workers": self.workers}, far=[there.computer])
        self.post = Post(self.broadcast, self.reach)


def test_who_can_be_reached(there):
    office = Office(there)
    found = {f["worker"].split(":", 2)[2]: f for f in office.reach.everyone()}
    can = {id for id, f in found.items() if f["can"]}
    assert can == {"claude-desk", "opencode-desk", f"opencode:{SES}", "ollama:fast:7b"}
    assert "has no window on EVO that Bullpen could write into" in found[f"claude:{SID}:71"]["why"]
    assert found["ollama:big:70b"]["load"] == {"model": "big:70b", "gb": 64.0}


def test_the_one_that_answers_comes_first_and_the_others_lead_to_it(there):
    office = Office(there)
    assert [w["name"] for w in office.workers[:2]] == ["Claude on EVO", "OpenCode on EVO"]
    talk = Talk(office.post, office.reach, None, None)
    seen, desk = talk.look(f"far:evo:claude:{SID}:71"), "far:evo:claude-desk"
    assert (seen["way"], seen["to"], seen["instead"]) == ("none", desk, "Claude on EVO")
    assert talk.look(desk)["way"] == talk.look(f"far:evo:opencode:{SES}")["way"] == "chat"
    assert talk.look("far:evo:comfyui")["instead"] is None


def test_everyone_there_is_only_who_can_hear_it_for_nothing(there):
    office = Office(there)
    ids = everybody({w["id"]: w for w in office.workers})
    assert "far:evo:ollama:big:70b" not in ids and "far:evo:ollama:fast:7b" in ids
    sent = office.post.send(None, "Hello all")
    items = until(lambda: (s := office.post.status(sent)["items"]) and all(i["replyDone"] for i in s) and s)
    results = {i["id"]: (i["result"], i["message"]) for i in items}
    assert results["far:evo:ollama:fast:7b"][0] == "sent" and office.asked == [("fast:7b", "Hello all")]
    assert results["far:evo:claude-desk"] == ("skipped", ALONE)


def test_the_manager_knows_which_computer(there):
    office = Office(there)
    manager = CrewManager.__new__(CrewManager)
    manager.snapshot, manager.reach = office.reach.snapshot, office.reach
    others = {o["id"]: o for o in manager._others()}
    assert all(o["computer"] == "EVO" for o in others.values())
    assert others["far:evo:claude-desk"]["can"] and others["far:evo:ollama:big:70b"]["must_be_loaded"]


def test_nothing_that_acts_on_this_pc_takes_them(there):
    seen = there.look()
    snapshot = {"workers": list(seen.values())}
    assert MeetingManager._could_meet(SimpleNamespace(snapshot=lambda: snapshot)) == []
    for worker in seen.values():
        with pytest.raises(CannotMemorize):
            Memorizer(there.home, close=lambda *a: pytest.fail("closed")).start(worker, None, None)


# The list -------------------------------------------------------------------------------------------


def test_the_list_of_computers(tmp_path):
    assert computers(tmp_path) == []
    (tmp_path / ".bullpen").mkdir()
    file = tmp_path / ".bullpen" / "computers.json"
    file.write_text('[{"name": "EVO", "ssh": "evo"}, {"name": "Pi 5", "ssh": "me@pi.local"}]')
    assert [(c.name, c.slug, c.ssh) for c in computers(tmp_path)] == [
        ("EVO", "evo", "evo"),
        ("Pi 5", "pi-5", "me@pi.local"),
    ]
    for bad in (
        '{"name": "x", "ssh": "-oProxyCommand=calc"}',
        '{"name": "..", "ssh": "x"}',
        '{"name": "x", "ssh": "a b"}',
    ):
        file.write_text(f"[{bad}]")
        with pytest.raises(ValueError, match="plain names"):
            computers(tmp_path)


def test_a_hung_answer_is_given_up(there, monkeypatch):
    monkeypatch.setattr(module, "ANSWER_SECONDS", 0.5)
    sleeper = [sys.executable, "-c", "import time; time.sleep(60)"]
    pipes = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.PIPE)
    there.computer.start = lambda command, port=None: subprocess.Popen(sleeper, **pipes)
    with pytest.raises(CannotLook, match="does not answer"):
        there.computer._look()


# How busy it is ---------------------------------------------------------------------------------------


def test_its_load_is_read_while_nobody_asks_who_is_there(there):
    system = {"cpu": 12.5, "used": 60, "total": 120}
    (there.state / "answer").write_text(json.dumps({"machine": there.answer["machine"], "system": system}))
    there.computer.measure()
    until(lambda: there.computer.measured[0])
    assert there.computer.measured[1:] == (there.answer["machine"], system)
    asked = [json.loads(x) for x in (there.state / "asked").read_text().splitlines()]
    assert asked[0] == {"only": "load"} and len(there.commands) == 1


def test_one_that_is_off_is_tried_less_often_until_a_page_opens(there, monkeypatch):
    monkeypatch.setattr(module, "LOOK_SECONDS", 0.02)
    monkeypatch.setattr(module, "RETRY_SECONDS", 0.2)
    tries = []

    def off(command, port=None):
        tries.append(time.monotonic())
        raise CannotLook("It is off.")

    there.computer.start = off
    there.computer.measure()
    time.sleep(2.5)
    alone = len(tries)
    assert 2 <= alone <= 4
    end = time.monotonic() + 2
    while time.monotonic() < end:
        with pytest.raises(CannotLook):
            there.computer.workers()
        time.sleep(0.02)
    assert len(tries) - alone >= 5


def test_an_odd_load_is_named_and_hides_nobody(there):
    there.answer["system"] = {"cpu": 900, "used": 60, "total": 120}
    assert len(there.look()) == 7
    assert there.computer.measured[2] is None and there.computer.machine["busy"] == 97
    assert there.computer.faults == ["processor and memory: ValueError: a share is not between 0 and 100"]
