import json
import time
from pathlib import Path

import pytest
from test_crew import Office, result, topic, until

from bullpen.collect import worker
from bullpen.crew import crew as module
from bullpen.crew.beside import Target, Targets, told
from bullpen.crew.crew import MOST, helper_room


@pytest.fixture(autouse=True)
def claude(monkeypatch):
    monkeypatch.setattr(module, "WATCH_SECONDS", 0.05)
    monkeypatch.setattr(module, "APART_SECONDS", 0)
    monkeypatch.setattr(module, "find_claude", lambda home: Path("C:/fake/claude.exe"))


def agent(id, state="working", since=1, **more):
    return worker(id, "claude", id, state, since, "Thinking") | more


def step(kind, text="", failed=False, result=""):
    return {"kind": kind, "text": text, "title": text, "failed": failed, "result": result}


def looking(workers, helps=None, folder=lambda id: None, read=lambda home, w, path: {"steps": [step("said", w["id"])]}):
    known = {w["id"]: (w, None) for w in workers}
    return Targets(Path("C:/home"), lambda: None, lambda: known, lambda: helps or {}, folder, read)


def sent(office, target_ids, **more):
    targets = [
        Target(id, id, more.get("place", "This PC"), True, more.get("folder"), more["look"]) for id in target_ids
    ]
    office.crew.targets = lambda: targets
    return office.crew.release(MOST)


def test_agents_without_a_helper_come_first_then_those_at_work_then_the_latest():
    workers = [
        agent("claude:helped"),
        agent("claude:old", "idle", 1),
        agent("claude:new", "idle", 2),
        agent("claude:busy"),
        agent("far:evo:claude:there", "waiting", 9, place="EVO"),
        agent("crew:a", parent="manager"),
    ]
    found = [t.id for t in looking(workers, {"crew:a": "claude:helped", "crew:gone": "claude:new"})()]
    assert found == ["far:evo:claude:there", "claude:busy", "claude:new", "claude:old", "claude:helped"]


def test_only_main_agents_with_a_conversation_count():
    workers = [agent("claude-sub:x", parent="claude:a"), agent("ollama:1"), agent("claude:s", stale=1)]
    assert looking(workers)() == []


def test_an_agent_on_another_computer_never_gets_a_folder_of_this_one():
    workers = [agent("far:evo:claude:a", place="EVO"), agent("claude:b")]
    found = {t.id: t.folder for t in looking(workers, folder=lambda id: Path("D:/dev/projects/shop"))()}
    assert found == {"far:evo:claude:a": None, "claude:b": Path("D:/dev/projects/shop")}


def test_what_a_helper_is_told_is_redacted_and_says_what_failed():
    key = "sk-ant-api03-" + "a1B2" * 12
    steps = [step("told", f"Use {key}"), step("did", "Running tests", True, f"no {key}"), step("said", "Hm")]
    seen = told(agent("claude:a"), {"steps": steps})
    assert key not in json.dumps(seen)
    assert seen["recent_steps"] == ["Running tests (failed)"] and len(seen["failures"]) == 1
    assert seen["last_said"] == "Hm" and seen["last_request"].startswith("Use ")


def test_an_agent_that_cannot_be_read_gets_nobody():
    def broken(home, w, path):
        raise ValueError("bad")

    [target] = looking([agent("claude:a")], read=broken)()
    assert target.look() is None
    assert told(agent("claude:a"), {"steps": []}) is None


def test_a_release_sends_one_helper_to_each_agent(tmp_path):
    office = Office(tmp_path, topic("shop"))
    folder = office.folders("shop")[0]
    said = sent(office, ["claude:a", "claude:b"], folder=folder, look=lambda: {"state": "working", "last_said": "@x"})
    assert sorted(office.crew.attached().values()) == ["claude:a", "claude:b"] and len(said["released"]) == 2
    assert "one each to claude:a, claude:b" in said["say"] and "Every running agent" in said["say"]
    assert '"beside": {"state": "working"' in office.started[0].prompt and "@" not in office.started[0].prompt
    assert office.started[0].folder == folder


def test_a_helper_for_another_computer_runs_in_an_empty_folder(tmp_path):
    office = Office(tmp_path, topic("shop"))
    said = sent(office, ["far:evo:claude:a"], place="EVO", look=lambda: {"state": "idle"})
    [started] = office.started
    assert started.folder == helper_room(tmp_path) and not list(started.folder.iterdir())
    assert json.loads(started.prompt)["folder"] is None
    assert "far:evo:claude:a on EVO" in said["say"] and "helper-room" not in said["say"]


def test_no_more_than_the_most_go_out(tmp_path):
    office = Office(tmp_path)
    said = sent(office, [f"claude:{n}" for n in range(MOST + 4)], folder=None, look=lambda: {"state": "working"})
    assert len(said["released"]) == MOST and "Every running agent" not in said["say"]


def test_a_task_or_a_project_goes_where_the_user_said(tmp_path):
    office = Office(tmp_path, topic("shop"))
    office.crew.targets = lambda: pytest.fail("nobody asked for the running agents")
    office.crew.release(1, project="shop")
    office.crew.release(1, task="Look at the login")
    assert office.crew.attached() == {}


def test_it_stays_attached_and_looks_again_only_when_its_agent_does_something_new(tmp_path):
    office = Office(tmp_path, rounds=6)
    doing = {"now": {"state": "working", "last_said": "one"}}
    [id] = sent(office, ["claude:a"], look=lambda: doing["now"])["released"]
    office.started[0].say(result())
    until(lambda: office.crew.workers()[0]["activity"] == "Watching claude:a")
    time.sleep(0.3)
    assert len(office.started) == 1 and office.report(id)["state"] == "working"
    doing["now"] = {"state": "idle", "last_said": "two"}
    until(lambda: len(office.started) == 2)
    assert json.loads(office.started[1].prompt)["beside"]["last_said"] == "two"
    office.started[1].say(result())
    doing["now"] = None
    assert office.ended(id)["state"] == "done" and len(office.started) == 2


def watching(office, look, **more):
    [id] = sent(office, ["claude:a"], look=look, **more)["released"]
    office.started[0].say(result())
    until(lambda: any(w.get("watching") for w in office.crew.workers()))
    return id


def test_one_that_watches_outlives_the_limit_of_a_look(tmp_path):
    office = Office(tmp_path, rounds=6, time_limit=1)
    id = watching(office, lambda: {"state": "working"})
    time.sleep(1.5)
    assert office.report(id)["state"] == "working"


def test_its_report_is_there_while_it_watches(tmp_path):
    kept = []
    office = Office(tmp_path, rounds=6, keep=kept.append)
    watching(office, lambda: {"state": "working"})
    until(lambda: kept)
    assert kept[0]["state"] == "working" and kept[0]["say"]


def test_it_leaves_an_agent_that_has_long_been_idle_or_is_gone(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "IDLE_SECONDS", 0.2)
    office = Office(tmp_path, rounds=6)
    assert office.ended(watching(office, lambda: {"state": "idle"}))["state"] == "done"
    busy = Office(tmp_path, rounds=6)
    doing = {"now": {"state": "working"}}
    id = watching(busy, lambda: doing["now"])
    time.sleep(0.6)
    assert busy.report(id)["state"] == "working"
    doing["now"] = None
    assert busy.ended(id)["state"] == "done"


def test_it_does_not_look_anew_at_every_step(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "APART_SECONDS", 1)
    office, n = Office(tmp_path, rounds=6), iter(range(10_000))
    watching(office, lambda: {"state": "working", "last_said": str(next(n))})
    time.sleep(0.5)
    assert len(office.started) == 1
    until(lambda: len(office.started) == 2)


def test_those_that_only_watch_make_room_for_new_ones(tmp_path):
    office = Office(tmp_path, rounds=6)
    first = sent(office, [f"claude:{n}" for n in range(MOST)], look=lambda: {"state": "working"})["released"]
    for started in office.started[:3]:
        started.say(result())
    until(lambda: sum(bool(w.get("watching")) for w in office.crew.workers()) == 3)
    said = office.crew.release(MOST)
    assert len(said["released"]) == 3 and "3 chudlings that had reported and only watched made room" in said["say"]
    assert sum(office.report(id)["state"] == "working" for id in first) == MOST - 3


def test_what_it_saw_without_a_folder_is_about_the_chat(tmp_path):
    assert module.finding({"title": "T", "file": "C:/x", "line": 9, "detail": "D"}, None) == {
        "title": "T",
        "file": module.CHAT,
        "line": 1,
        "detail": "D",
        "exists": False,
    }


def test_chats_of_opencode_are_left_alone():
    workers = [agent("opencode:a"), agent("far:evo:opencode:b", place="EVO"), agent("claude:c")]
    workers = [w | {"kind": "opencode"} if "opencode" in w["id"] else w for w in workers]
    assert [t.id for t in looking(workers)()] == ["claude:c"]


def test_one_that_watches_can_be_called_back_and_its_time_ends(tmp_path, monkeypatch):
    for limit, end in ((3600, "recalled"), (module.ROUND_SECONDS + 1, "done")):
        monkeypatch.setattr(module, "STAY_SECONDS", limit)
        office = Office(tmp_path, rounds=6)
        [id] = sent(office, ["claude:a"], look=lambda: {"state": "idle"})["released"]
        office.started[0].say(result())
        until(lambda office=office: office.crew.workers()[0]["activity"].startswith("Watching"))
        if end == "recalled":
            office.crew.recall(id)
        assert office.ended(id)["state"] == end and len(office.started) == 1
