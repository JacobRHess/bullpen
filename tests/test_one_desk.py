"""One conversation in several windows of Claude Code is one worker."""

import json
from types import SimpleNamespace

import pytest
from test_broadcast import Office
from test_bullpen import proc, session, subagent, tool_result, write_lines
from test_ending import Found, close

from bullpen.answer import service
from bullpen.answer.service import ClaudeTerminal, Unavailable
from bullpen.collect import Collector
from bullpen.crew.shelf import Shelf
from bullpen.ending import StillOpen
from bullpen.one_desk import asking, conversation, door
from bullpen.server import with_present_ids

HOUR = 3600


class Staff:
    def __init__(self, home):
        self.home, self.collector, self.open = home, Collector(home), {}
        write_lines(home / ".claude/projects/p/s1.jsonl", [tool_result("x")])

    def window(self, pid, status="idle", ago=100, **more):
        created = 1_700_000_000 - ago
        self.open[pid] = proc(pid, "claude.exe", created)
        session(self.home, pid, created, sessionId="s1", status=status, **more)

    def shut(self, pid):
        del self.open[pid]

    def look(self):
        return [w for w in self.collector.claude(self.open) if not w["id"].startswith("claude-sub")]


@pytest.fixture
def staff(tmp_path):
    return Staff(tmp_path)


def test_two_windows_are_one_worker_with_the_state_of_the_busiest(staff):
    staff.window(1, "idle", ago=2 * HOUR, promptedAt=50)
    staff.window(2, "busy", ago=HOUR, promptedAt=90)
    [w] = staff.look()
    assert (w["id"], w["state"], [x["pid"] for x in w["windows"]]) == ("claude:s1:1", "working", [1, 2])
    assert w["detail"]["pid"] == 2, "messages go to the window used last"
    assert w["detail"]["windows"].startswith("2: opened ") and w["detail"]["windows"].count("opened") == 2
    staff.window(1, "waiting", ago=2 * HOUR, promptedAt=50, waitingFor="permission prompt")
    [w] = staff.look()
    assert (w["state"], w["activity"]) == ("waiting", "Permission prompt")
    assert (asking(w), door(w)["pid"], door(w)["state"]) == (1, 2, "working"), "it is answered where it is asked"


def test_the_worker_stays_when_one_window_closes_and_another_opens(staff):
    staff.window(1, ago=2 * HOUR)
    assert "windows" not in staff.look()[0]
    staff.window(2, ago=HOUR)
    staff.look()
    staff.shut(1)
    [w] = staff.look()
    assert (w["id"], w["detail"]["pid"], "windows" in w) == ("claude:s1:1", 2, False)
    assert staff.collector.transcripts["claude:s1:1"].name == "s1.jsonl"
    staff.window(3, ago=60)
    [w] = staff.look()
    assert (w["id"], [x["pid"] for x in w["windows"]]) == ("claude:s1:1", [2, 3])


def test_the_user_can_pick_a_window_until_it_closes(staff):
    staff.window(1, promptedAt=50)
    staff.window(2, promptedAt=90)
    staff.look()
    staff.collector.desks.pick("claude:s1:1", 1)
    [w] = staff.look()
    assert w["detail"]["pid"] == 1 and [x["picked"] for x in w["windows"]] == [True, False]
    staff.shut(1)
    staff.window(3, promptedAt=95)
    assert staff.look()[0]["detail"]["pid"] == 3


def test_a_fork_is_a_worker_of_its_own(staff):
    staff.window(1)
    staff.window(2)
    created = 1_700_000_000
    staff.open[3] = proc(3, "claude.exe", created)
    session(staff.home, 3, created, sessionId="s2", status="idle")
    assert [w["id"] for w in staff.look()] == ["claude:s1:1", "claude:s2:3"]


def test_its_subagents_stand_under_the_one_worker(staff):
    subagent(staff.home, "one")
    staff.window(1, ago=2 * HOUR)
    staff.window(2, ago=HOUR)
    found = staff.collector.claude(staff.open)
    assert [(w["id"], w["parent"]) for w in found if "parent" in w] == [("claude-sub:one", "claude:s1:1")]


def test_a_terminal_is_found_by_its_window_and_not_by_the_id(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "_created", lambda pid: 0)
    monkeypatch.setattr(ClaudeTerminal, "_session", lambda self: None)
    windows = [{"pid": 2, "state": "waiting"}, {"pid": 3, "state": "idle"}]
    one = {"id": "claude:s1:1", "detail": {"pid": 3}, "windows": windows}
    assert ClaudeTerminal(one, tmp_path, None).pid == 2, "a question is answered in the window that shows it"
    assert ClaudeTerminal(one, tmp_path, None, 3).pid == 3
    with pytest.raises(Unavailable, match="window has closed"):
        ClaudeTerminal(one, tmp_path, None, 1)


def test_a_message_goes_to_one_window_and_only_once(tmp_path):
    office = Office(tmp_path)
    ann = office.workers[0]
    ann |= {"detail": {"pid": 99}, "windows": [{"pid": 11, "state": "idle"}, {"pid": 99, "state": "idle"}]}
    went = []
    view, reply = office.service.view, office.service.reply
    office.service.view = lambda id, window=None: view(id)
    office.service.reply = lambda id, seen, text, window=None: went.append((id, window)) or reply(id, seen, text=text)
    office.service._find = lambda id, window=None: SimpleNamespace(_read=lambda: office.service.screen)
    office.send([ann["id"]])
    assert went == [(ann["id"], 99)]


def test_a_conversation_with_another_window_is_never_closed(tmp_path):
    folder = tmp_path / ".claude/sessions"
    folder.mkdir(parents=True)
    (folder / "8.json").write_text(json.dumps({"pid": 8, "sessionId": "s1", "startedAt": 1000_000, "status": "idle"}))
    found = Found()
    with pytest.raises(StillOpen, match="open in 2 windows"):
        close(tmp_path, found)
    assert not found.ended


def test_what_was_found_for_it_is_still_for_it_after_it_was_opened_again(tmp_path):
    finding = {"title": "A", "file": "a.py", "line": 1, "detail": "b", "exists": True}
    report = {"id": "crew:1", "name": "n", "project": "p", "place": "p", "folder": "", "task": None, "state": "done"}
    report |= {"started": 5, "ended": 6, "say": "x", "error": None, "helped": "claude:s1:1", "helped_name": "Ann"}
    shelf = Shelf(tmp_path)
    shelf.put(report | {"findings": [finding, finding | {"title": "B"}]})
    [seen] = with_present_ids(shelf.list(), [{"id": "claude:s1:7"}, {"id": "claude:s2:1"}])
    assert seen["helped"] == "claude:s1:7"
    assert [f["title"] for f in shelf.hand_over("claude:s1:7", [["crew:1", 0]])] == ["A"]
    assert shelf.put_aside("claude:s1:7", [["crew:1", 1]]) == 1
    assert Shelf(tmp_path).list()[0]["findings"][1]["aside"]


@pytest.mark.parametrize(
    "id, stays",
    [
        ("claude:s1:7", "claude:s1"),
        ("far:evo:claude:s1:7", "far:evo:claude:s1"),
        ("comfyui:8188", "comfyui:8188"),
        ("claude-sub:12", "claude-sub:12"),
        ("codex:t1", "codex:t1"),
    ],
)
def test_only_the_number_of_a_window_is_no_part_of_the_conversation(id, stays):
    assert conversation(id) == stays
