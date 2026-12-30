import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest
from test_crew import FOUND, claude, office, result, topic, until  # noqa: F401
from test_release import post

from bullpen.collect import worker
from bullpen.crew import shelf as module
from bullpen.crew.crew import BUDGET_USD, DOER_USD, DOERS, MOST, Crew
from bullpen.crew.join import helped
from bullpen.crew.shelf import CUT_SHORT, SHOWN, Shelf
from bullpen.manager.manager import Refused
from bullpen.server import RELEASED_AT_ONCE, STATIC, Office, answering

BUG = {"title": "Off by one", "file": "till.py", "line": 3, "detail": "It skips a row.", "exists": True}


def report(n=1, **more):
    said = {"id": f"crew:{n}", "name": "Looking for a bug", "project": "shop", "place": "shop", "state": "done"}
    said |= {"started": 1_700_000_000_000 + n * 1000, "ended": 1_700_000_100_000, "say": "Found one.", "error": None}
    return said | {"findings": [BUG], "task": None, "helped": "claude:a:1", "helped_name": "Fix the till"} | more


def files(home: Path) -> list[Path]:
    return sorted((home / "Bullpen Memories/Chudling reports").glob("*.json"))


def test_a_report_survives_a_restart(tmp_path):
    Shelf(tmp_path).put(report())
    assert Shelf(tmp_path).list() == [report() | {"new": True}]
    assert len(files(tmp_path)) == 1 and "Looking for a bug" in files(tmp_path)[0].name


def test_nothing_is_written_before_there_is_something_to_keep(tmp_path):
    shelf = Shelf(tmp_path)
    shelf.put(report(state="working", say=None, findings=[]))
    shelf.put(report(state="recalled", say=None, findings=[]))
    assert shelf.list() == [] and not (tmp_path / "Bullpen Memories").exists()
    shelf.put(report(state="failed", say=None, findings=[], error="It ran out of time."))
    assert [r["error"] for r in shelf.list()] == ["It ran out of time."]


def test_new_until_it_is_opened_and_again_when_it_grows(tmp_path):
    shelf = Shelf(tmp_path)
    shelf.put(report(state="working"))
    shelf.seen(["crew:1", "crew:unknown"])
    assert [r["new"] for r in shelf.list()] == [False] == [r["new"] for r in Shelf(tmp_path / "x").list()] + [False]
    shelf.put(report(state="working"))
    assert not shelf.list()[0]["new"]
    shelf.put(report(state="working", findings=[BUG, BUG]))
    assert shelf.list()[0]["new"]
    shelf.seen(["crew:1"])
    shelf.put(report(findings=[BUG, BUG]))
    assert not shelf.list()[0]["new"], "that it ended is not news"
    assert not Shelf(tmp_path).list()[0]["new"]


def test_a_late_word_never_brings_the_dead_back_or_loses_a_finding(tmp_path):
    shelf = Shelf(tmp_path)
    shelf.put(report(findings=[BUG, BUG]))
    shelf.put(report(state="working", findings=[BUG, BUG]))
    shelf.put(report(findings=[BUG]))
    assert [(r["state"], len(r["findings"])) for r in shelf.list()] == [("done", 2)]


def test_the_lead_stays_known_when_it_has_left(tmp_path):
    shelf = Shelf(tmp_path)
    shelf.put(report(state="working"))
    shelf.put(report(helped=None, helped_name=None))
    assert shelf.list()[0]["helped"] == "claude:a:1"


def test_one_cut_short_by_the_end_of_bullpen_is_not_alive(tmp_path):
    Shelf(tmp_path).put(report(state="working", ended=None))
    path = files(tmp_path)[0]
    gone = json.loads(path.read_text(encoding="utf-8")) | {"office": [psutil.Process().pid, 5.0]}
    path.write_text(json.dumps(gone), encoding="utf-8")
    for _ in range(2):
        [r] = Shelf(tmp_path).list()
        assert r["state"] == "done" and r["ended"] and r["say"] == f"Found one.\n\n{CUT_SHORT}"


def test_a_second_bullpen_leaves_the_helpers_of_the_first_alone(tmp_path):
    Shelf(tmp_path).put(report(state="working"))
    path = files(tmp_path)[0]
    other = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    try:
        theirs = [other.pid, psutil.Process(other.pid).create_time()]
        text = json.dumps(json.loads(path.read_text(encoding="utf-8")) | {"office": theirs})
        path.write_text(text, encoding="utf-8")
        assert Shelf(tmp_path).list() == [] and path.read_text(encoding="utf-8") == text
    finally:
        other.communicate(b"\n")


def test_the_last_fifty_are_shown_and_the_older_stay_on_disk(tmp_path):
    shelf = Shelf(tmp_path)
    for n in range(SHOWN + 5):
        shelf.put(report(n))
    ids = [f"crew:{n}" for n in reversed(range(5, SHOWN + 5))]
    assert [r["id"] for r in shelf.list()] == ids == [r["id"] for r in Shelf(tmp_path).list()]
    assert len(files(tmp_path)) == SHOWN + 5
    shelf.dismiss("crew:54")
    assert [r["id"] for r in shelf.list()] == [*ids[1:], "crew:4"], "an older one takes its place"


def test_dismissed_is_put_away_and_not_deleted(tmp_path):
    shelf = Shelf(tmp_path)
    shelf.put(report())
    name = files(tmp_path)[0].name
    shelf.dismiss("crew:1")
    shelf.put(report())
    assert shelf.list() == [] == Shelf(tmp_path).list()
    assert (tmp_path / "Bullpen Memories/Chudling reports/Dismissed" / name).is_file()
    for id in ("crew:1", "../x", None, ["crew:1"]):
        with pytest.raises(Refused):
            shelf.dismiss(id)
    shelf.put(report(2, state="working"))
    with pytest.raises(Refused, match="still looking"):
        shelf.dismiss("crew:2")


@pytest.mark.parametrize(
    "words",
    ["", "[]", "nonsense", "[" * 5000, "\u00ff"]
    + [json.dumps(report(new=True) | wrong) for wrong in ({"id": "claude:a"}, {"state": "alive"}, {"findings": [1]})]
    + [
        json.dumps(report(new=True) | wrong)
        for wrong in ({"say": 7}, {"started": "x"}, {"new": 1}, {"id": "crew:../a"})
    ]
    + [
        json.dumps(report(new=True) | wrong)
        for wrong in ({"cost_usd": float("nan")}, {"tokens": {"input": float("inf")}}, {"ended": 10**400})
    ]
    + [json.dumps(report(new=True) | {"cost_usd": 7}).replace(": 7", ": 1e999")],
)
def test_a_broken_file_is_named_and_hides_no_other(tmp_path, words):
    Shelf(tmp_path).put(report())
    bad = files(tmp_path)[0].with_name("2030-01-01 000000 bad.json")
    bad.write_text(words, encoding="latin-1")
    shelf = Shelf(tmp_path)
    assert [r["id"] for r in shelf.list()] == ["crew:1"] and "bad.json" in shelf.fault()


def test_a_name_from_a_task_cannot_leave_the_folder(tmp_path):
    shelf = Shelf(tmp_path)
    shelf.put(report(name="..\\..\\evil: con <x>\n" + "a" * 300))
    assert shelf.fault() is None and len(files(tmp_path)) == 1
    assert [p.name for p in tmp_path.iterdir()] == ["Bullpen Memories"]


def test_a_failed_save_is_said_and_tried_again(tmp_path, monkeypatch):
    def full(*args):
        raise OSError("the disk is full")

    shelf = Shelf(tmp_path)
    with monkeypatch.context() as m:
        m.setattr(module.os, "replace", full)
        shelf.put(report())
        assert "disk is full" in shelf.fault() and shelf.list(), "it is still shown"
    assert shelf.fault() is None and len(Shelf(tmp_path).list()) == 1


def on_disk(home: Path) -> list[dict]:
    return [json.loads(f.read_text(encoding="utf-8")) for f in files(home)]


HALF = "Fix the till \ud83d"


def test_half_an_emoji_is_saved_like_any_other_text(tmp_path):
    shelf = Shelf(tmp_path)
    shelf.put(report(say=HALF, helped_name=HALF, folder=HALF))
    assert shelf.fault() is None
    again = Shelf(tmp_path)
    again.seen(["crew:1"])
    assert again.fault() is None and [(r["say"], r["new"]) for r in Shelf(tmp_path).list()] == [(HALF, False)]


def test_what_was_read_stays_read_when_newer_ones_push_it_out(tmp_path):
    shelf, crew = Shelf(tmp_path), [report(n) for n in range(SHOWN + 10)]
    for r in crew:
        shelf.put(r)
    shelf.seen([r["id"] for r in shelf.list()])
    crew += [report(n) for n in range(SHOWN + 10, SHOWN + 15)]
    for r in crew:
        shelf.put(r)
    before = {f: f.stat().st_mtime_ns for f in files(tmp_path)}
    assert {r["id"] for r in on_disk(tmp_path) if r["new"]} == {f"crew:{n}" for n in (*range(10), *range(60, 65))}
    time.sleep(0.05)
    for r in crew:
        shelf.put(r)
    assert before == {f: f.stat().st_mtime_ns for f in files(tmp_path)}, "a look writes nothing"
    for n in range(60, 65):
        shelf.dismiss(f"crew:{n}")
    assert len(shelf.list()) == SHOWN and not any(r["new"] for r in shelf.list())


def test_a_file_in_the_way_of_the_folder_is_said_until_it_is_gone(tmp_path):
    (tmp_path / "Bullpen Memories").mkdir()
    inway = tmp_path / "Bullpen Memories/Chudling reports"
    inway.write_text("x")
    shelf = Shelf(tmp_path)
    assert "Chudling reports" in shelf.fault()
    shelf.put(report())
    assert shelf.fault() and shelf.list()
    inway.unlink()
    shelf.fault()
    assert shelf.fault() is None and len(files(tmp_path)) == 1


def test_a_broken_file_is_forgotten_once_it_is_gone_or_mended(tmp_path):
    Shelf(tmp_path).put(report())
    [good] = files(tmp_path)
    words = good.read_text(encoding="utf-8")
    good.write_text("{")
    shelf = Shelf(tmp_path)
    assert good.name in shelf.fault() and good.name in shelf.fault() and shelf.list() == []
    good.write_text(words, encoding="utf-8")
    assert shelf.fault() is None and [r["id"] for r in shelf.list()] == ["crew:1"]
    good.write_text("{")
    shelf = Shelf(tmp_path)
    good.unlink()
    assert shelf.fault() is None


def test_what_another_bullpen_or_the_user_took_away_does_not_come_back(tmp_path):
    ours = Shelf(tmp_path)
    ours.put(report())
    ours.put(report(2))
    theirs = Shelf(tmp_path)
    ours.dismiss("crew:1")
    files(tmp_path)[0].unlink()
    theirs.seen(["crew:1", "crew:2"])
    assert theirs.list() == [] == files(tmp_path) == Shelf(tmp_path).list()
    ours.seen(["crew:2"])
    ours.put(report(2))
    assert ours.list() == [] == files(tmp_path)


def test_more_findings_are_saved_even_when_the_file_was_deleted(tmp_path):
    shelf = Shelf(tmp_path)
    shelf.put(report(state="working"))
    files(tmp_path)[0].unlink()
    shelf.put(report(state="working", helped=None))
    shelf.seen(["crew:1"])
    assert files(tmp_path) == []
    shelf.put(report(findings=[BUG, BUG]))
    assert [len(r["findings"]) for r in on_disk(tmp_path)] == [2]


def test_secrets_in_a_title_or_a_task_are_not_saved(tmp_path):
    shelf = Shelf(tmp_path)
    secret = "Deploy with password=hunter2secret"
    shelf.put(report(helped_name=secret, task=secret))
    assert "hunter2" not in files(tmp_path)[0].read_text(encoding="utf-8")
    assert "hunter2" not in str(shelf.list()) and shelf.list()[0]["helped_name"].startswith("Deploy with")


def test_findings_stay_with_the_lead_that_got_them(tmp_path):
    shelf = Shelf(tmp_path)
    shelf.put(report(state="working"))
    other = {"helped": "claude:b:1", "helped_name": "Rework the menu"}
    shelf.put(report(state="working", **other))
    assert shelf.list()[0] == report(state="working") | {"new": True}
    shelf.put(report(findings=[BUG, BUG], **other))
    for r in (*shelf.list(), *Shelf(tmp_path).list()):
        assert r["helped"] == "claude:a:1" and r["findings"] == [BUG, BUG | {"helped": "claude:b:1"}]


def lead(id, state="working"):
    return worker(id, "claude", id, state)


def helper(n):
    return worker(f"crew:{n}", "claude", "Looking", "working") | {"parent": "manager"}


def join(leads, n, before=None, projects=None):
    helpers = [helper(i) for i in range(n)]
    wanted = {h["id"]: "shop" for h in helpers}
    return helped([*leads, *helpers], wanted, projects or {w["id"]: "shop" for w in leads}, before or {})


def test_helpers_go_to_different_leads():
    leads = [lead(f"claude:{n}") for n in "abcd"]
    first = join(leads, 4)
    assert sorted(first.values()) == [w["id"] for w in leads]
    both = join(leads, 8, first)
    assert first.items() <= both.items() and sorted(both.values()) == sorted([w["id"] for w in leads] * 2)


def test_the_busy_come_first_but_do_not_take_all():
    got = list(join([lead("claude:i", "idle"), lead("claude:w"), lead("claude:j", "idle")], 8).values())
    assert got[:2] == ["claude:w"] * 2
    assert {id: got.count(id) for id in got} == {"claude:w": 4, "claude:i": 2, "claude:j": 2}


def test_a_helper_joins_the_lead_whose_subagent_is_on_the_project():
    sub = worker("claude-sub:x", "claude", "x", "working") | {"parent": "claude:a"}
    assert set(join([lead("claude:a"), sub], 2, projects={"claude-sub:x": "shop"}).values()) == {"claude:a"}


def test_one_whose_lead_left_joins_another_and_none_is_made_up():
    assert join([lead("claude:b")], 1, {"crew:0": "claude:a"}) == {"crew:0": "claude:b"}
    assert join([lead("claude:b")], 1, projects={"claude:b": "other"}) == {}
    ring = [worker(i, "claude", i, "working") | {"parent": p} for i, p in (("s:1", "s:2"), ("s:2", "s:1"))]
    assert join(ring, 1, projects={"s:1": "shop"}) == {}


# The whole way: press, helpers, reports, restart ---------------------------------


@pytest.fixture
def live(tmp_path, office, monkeypatch):  # noqa: F811
    leads = [lead(f"claude:{n}:1") for n in "abcd"]
    source = SimpleNamespace(home=tmp_path, transcripts={}, snapshot=lambda: {"workers": [dict(w) for w in leads]})
    crew = Crew(lambda: [topic("shop"), topic("harbor")], tmp_path, office.start, office.folders, rounds=3)
    home = Office(source, SimpleNamespace(items=list), crew)
    crew.keep = home.keep
    board = [topic("shop") | {"workers": ["claude:a:1", "claude:b:1"]}]
    board += [topic("harbor") | {"workers": ["claude:c:1", "claude:d:1"]}]
    home.board = SimpleNamespace(topics=lambda workers, transcripts, known=None: (board, None))
    monkeypatch.setattr("bullpen.server.ANSWER_LOG", tmp_path / "log" / "answers.jsonl")
    server, api = answering(home)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://{api.host}"

    def look():
        home.taken = 0.0
        return json.load(urllib.request.urlopen(f"{url}/api/state"))

    yield SimpleNamespace(
        url=url, token=api._token, look=look, crew=crew, started=office.started, home=tmp_path, office=home
    )
    crew.close()
    server.shutdown()
    server.server_close()


def test_a_press_sends_out_all_and_another_no_more(live):
    for _ in range(2):
        assert post(live)[0] == 200
    helps = [w["helps"] for w in live.look()["workers"] if w["id"].startswith("crew:")]
    assert len(helps) == MOST == RELEASED_AT_ONCE
    assert {id: helps.count(id) for id in helps} == {f"claude:{n}:1": 2 for n in "abcd"}


def test_nobody_is_alive_and_over_at_once(live):
    post(live)
    live.look()
    live.started[0].errors = "gone"
    started = live.crew.workers

    def ends_meanwhile():
        seen = started()
        if len(seen) == RELEASED_AT_ONCE:
            live.started[0].out.put(None)
            until(lambda: len(started()) == RELEASED_AT_ONCE - 1)
        return seen

    live.crew.workers = ends_meanwhile
    seen = live.look()
    alive = {w["id"] for w in seen["workers"] if w["id"].startswith("crew:")}
    assert len(alive) == RELEASED_AT_ONCE - 1
    assert [r["state"] for r in seen["crew"]] == ["failed"] and not alive & {r["id"] for r in seen["crew"]}


def test_one_that_ends_while_its_report_is_read_is_not_alive_either(live):
    post(live)
    live.look()
    live.started[0].errors = "gone"
    told = live.crew.reports
    held = []

    def ends_afterwards():
        reports = told()
        if not held and all(r["state"] == "working" for r in reports) and sys._getframe(1).f_code.co_name == "state":
            held.append(1)
            live.started[0].out.put(None)
            until(lambda: live.office.shelf.list())
        return reports

    live.crew.reports = ends_afterwards
    seen = live.look()
    assert held and [r["state"] for r in seen["crew"]] == ["failed"]
    assert not {w["id"] for w in seen["workers"]} & {r["id"] for r in seen["crew"]}


def test_a_report_that_cannot_be_kept_is_said_and_the_page_stays_open(live, monkeypatch):
    post(live)
    live.look()

    def broken(report):
        raise RuntimeError("no room")

    monkeypatch.setattr(live.office.shelf, "put", broken)
    seen = live.look()
    assert "no room" in seen["errors"]["all chudling reports"] and len(seen["workers"]) == 4 + RELEASED_AT_ONCE


def test_findings_reach_the_list_with_their_lead_and_are_there_after_a_restart(live):
    post(live)
    lead_of = {w["id"]: w["helps"] for w in live.look()["workers"] if "helps" in w}
    live.started[0].say(result(FOUND))
    until(lambda: live.look()["crew"])
    [seen] = live.look()["crew"]
    assert (seen["state"], seen["new"], seen["helped"]) == ("working", True, lead_of[seen["id"]])
    assert post(live, "/api/reports/dismiss", json.dumps({"id": seen["id"]}).encode())[0] == 409
    assert post(live, "/api/reports/seen", json.dumps({"ids": [seen["id"]]}).encode())[0] == 200
    live.crew.close()
    [kept] = Shelf(live.home).list()
    assert (kept["id"], kept["state"], kept["new"]) == (seen["id"], "recalled", False)
    assert kept["findings"][0]["title"] == "Off by one"
    assert post(live, "/api/reports/dismiss", json.dumps({"id": seen["id"]}).encode())[0] == 200
    assert live.look()["crew"] == []


@pytest.mark.parametrize("path", ["/api/reports/seen", "/api/reports/dismiss"])
def test_only_the_page_changes_the_list(live, path):
    live.office.shelf.put(report())
    body = json.dumps({"id": "crew:1", "ids": ["crew:1"]}).encode()
    for changed in ({"Origin": "https://evil.example"}, {"X-Bullpen": None}, {"Host": "evil.example"}):
        assert post(live, path, body, **changed)[0] == 403
    assert live.look()["crew"][0]["new"]
    assert post(live, path, b"{}")[0] == 409


def test_the_button_says_how_many_go_out_and_what_they_can_cost():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    button = re.search(r'<button[^>]*id="release".*?</button>', html, re.S)[0]
    assert f'data-each="{RELEASED_AT_ONCE}"' in button and f'data-usd="{BUDGET_USD:g}"' in button
    assert f"{RELEASED_AT_ONCE} more" in button and f'data-doers="{DOERS}" data-doer="{DOER_USD:g}"' in button
    assert f"${RELEASED_AT_ONCE * BUDGET_USD + DOERS * DOER_USD:.2f}<" in button


def test_reports_stay_out_of_the_real_home(tmp_path):
    assert Shelf(tmp_path).folder.is_relative_to(tmp_path) and os.fspath(Path.home()) != os.fspath(tmp_path)


def test_a_finding_is_given_once_and_only_to_its_own_agent(tmp_path):
    shelf = Shelf(tmp_path)
    other = BUG | {"title": "Another", "helped": "claude:b:1"}
    shelf.put(report(findings=[BUG, other], state="working"))
    assert [f["title"] for f in shelf.hand_over("claude:a:1", [["crew:1", 0]])] == ["Off by one"]
    for lead, pick, why in (
        ("claude:a:1", ["crew:1", 0], "already"),
        ("claude:a:1", ["crew:1", 1], "somebody else"),
        ("claude:a:1", ["crew:1", 9], "no longer"),
        ("claude:a:1", ["crew:1", -1], "no longer"),
        ("claude:a:1", ["crew:9", 0], "no longer"),
    ):
        with pytest.raises(Refused, match=why):
            shelf.hand_over(lead, [pick])
    [kept] = Shelf(tmp_path).list()
    assert kept["findings"][0]["given"] and not kept["findings"][1].get("given") and not kept["new"]
    shelf.put(report(findings=[BUG, other, BUG]))
    assert [bool(f.get("given")) for f in shelf.list()[0]["findings"]] == [True, False, False]
    shelf.take_back([["crew:1", 0]])
    assert shelf.hand_over("claude:a:1", [["crew:1", 0]])


def test_one_wrong_pick_gives_nothing(tmp_path):
    shelf = Shelf(tmp_path)
    shelf.put(report())
    with pytest.raises(Refused):
        shelf.hand_over("claude:a:1", [["crew:1", 0], ["crew:1", 5]])
    assert not shelf.list()[0]["findings"][0].get("given")


def test_a_file_that_was_locked_is_read_later_though_nothing_changed(tmp_path, monkeypatch):
    Shelf(tmp_path).put(report())
    real = module.read

    def locked(path):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(module, "read", locked)
    shelf = Shelf(tmp_path)
    assert shelf.list() == [] and "PermissionError" in shelf.fault() and "PermissionError" in shelf.fault()
    monkeypatch.setattr(module, "read", real)
    assert shelf.fault() is None and [r["id"] for r in shelf.list()] == ["crew:1"]


def test_a_dismissal_that_fails_leaves_the_report_where_it_is(tmp_path, monkeypatch):
    shelf = Shelf(tmp_path)
    shelf.put(report())

    def refuse(*_):
        raise PermissionError(13, "in use")

    with monkeypatch.context() as m:
        m.setattr(module.os, "replace", refuse)
        with pytest.raises(Refused, match="could not be moved"):
            shelf.dismiss("crew:1")
    assert len(shelf.list()) == 1 == len(files(tmp_path))
    shelf.dismiss("crew:1")
    assert shelf.list() == [] == files(tmp_path)


@pytest.mark.parametrize("ids", [None, "crew:1", [1], [["crew:1"]]])
def test_only_a_list_of_names_can_be_seen(tmp_path, ids):
    shelf = Shelf(tmp_path)
    shelf.put(report())
    with pytest.raises(Refused):
        shelf.seen(ids)
    assert shelf.list()[0]["new"]


def test_a_file_that_is_far_too_big_is_named_and_not_read(tmp_path, monkeypatch):
    Shelf(tmp_path).put(report())
    monkeypatch.setattr(module, "MOST_BYTES", 10)
    shelf = Shelf(tmp_path)
    assert shelf.list() == [] and "it is too big" in shelf.fault()
