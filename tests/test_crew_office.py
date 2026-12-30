"""The chudlings through the whole server: released from the panel and from the chat, with invented helpers."""

import json
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from types import SimpleNamespace

import pytest
from test_board import write
from test_crew import Fake, result
from test_sending import post

from bullpen import server
from bullpen.board import Board, projects_in
from bullpen.server import Office


def test_the_blackboard_passes_on_the_folders_in_which_agents_really_work(tmp_path):
    base = tmp_path / ".claude/projects/p"
    write(base / "a.jsonl", ["ls /d/dev/projects/shop-wt-login/src", "ls /d/dev/projects/Shop-wt-login/x"])
    write(base / "b.jsonl", ["ls /d/dev/projects/shop/src", "ls /d/dev/projects/shop/y", "ls /d/dev/tools/pier/x"])
    write(base / "c.jsonl", ["ls /d/dev/projects/shop-wt-login/src"])
    workers = [{"id": f"claude:{n}:1", "name": n, "state": "idle"} for n in "abc"]
    files = {f"claude:{n}:1": base / f"{n}.jsonl" for n in "abc"}
    [shop], _ = Board(lambda *_: True).topics(workers, files)
    assert shop["folders"] == {"D:/dev/projects/shop-wt-login": 2, "D:/dev/projects/shop": 1}
    workers[1]["state"] = "working"
    [shop], _ = Board(lambda *_: True).topics(workers, files)
    assert shop["folders"] == {"D:/dev/projects/shop": 1}, "where somebody works now counts first"
    json.dumps(shop)


def test_a_folder_that_does_not_exist_is_not_passed_on(tmp_path):
    folders = Counter()
    f = write(tmp_path / "a.jsonl", ["ls /d/dev/projects/shop-wt-gone/x", "ls /d/dev/projects/shop/x"])
    projects_in(f, lambda d, k, name: name == "shop", folders)
    assert folders == {"D:/dev/projects/shop": 1}


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The whole server with an invented agent, no terminal and fake helpers."""
    home, shop = tmp_path / "home", tmp_path / "dev/projects/shop"
    shop.mkdir(parents=True)
    talk = write(home / ".claude/projects/p/a.jsonl", ["ls /d/dev/projects/shop/src"])
    ann = {"id": "claude:a:1", "kind": "claude", "name": "Ann", "state": "idle", "since": None, "activity": None}
    collector = SimpleNamespace(home=home, transcripts={ann["id"]: talk})
    collector.snapshot = lambda: {"workers": [ann | {"detail": {}}], "errors": {}}
    monkeypatch.setattr(server, "ANSWER_LOG", tmp_path / "log" / "answers.jsonl")
    monkeypatch.setattr(server, "REFRESH_SECONDS", 0)
    monkeypatch.setattr("bullpen.crew.crew.find_claude", lambda home: tmp_path / "claude.exe")
    opened, started = [], []
    monkeypatch.setattr(server.webbrowser, "open", lambda link: opened.append(link) or True)
    office = Office(collector, usage=SimpleNamespace(items=list))
    office.board.exists = lambda *_: True
    sending, api = server.answering(office)
    threading.Thread(target=sending.serve_forever, daemon=True).start()
    office.crew.rounds = 1  # how they go on after a report is tested in test_crew.py
    office.crew.run = lambda *args: started.append(Fake(*args)) or started[-1]
    office.crew.real = lambda path: shop
    server.open_page(api)
    address, key = opened[0].split("/#key=")
    token = post(address, "/api/answer/open", {"key": key})["token"]
    yield SimpleNamespace(address=address, token=token, office=office, started=started, api=api)
    office.crew.close()
    sending.shutdown()
    sending.server_close()


def get(site, path):
    return json.load(urllib.request.urlopen(f"{site.address}{path}"))


def test_release_appear_report_and_leave(site):
    site.office.crew.rounds = 1  # with more, a helper that has reported stays and looks for something else
    said = post(site.address, "/api/crew/release", {"count": 2, "project": "shop", "task": None}, site.token)
    first = said["released"][0]
    state = get(site, "/api/state")
    assert [w["id"] for w in state["workers"]] == ["claude:a:1", *said["released"]]
    assert state["topics"][0]["active"] == 0, "helpers do not make their own project look busy"
    assert get(site, f"/api/brain?id={first}")["left"] is False
    site.started[0].say(result())
    deadline = time.monotonic() + 5
    while first in {w["id"] for w in get(site, "/api/state")["workers"]}:
        assert time.monotonic() < deadline
    assert get(site, f"/api/brain?id={first}")["left"] is True
    status = post(site.address, "/api/crew/status", {}, site.token)
    assert {h["state"] for h in status["helpers"]} == {"done", "working"}
    assert post(site.address, "/api/crew/recall", {"id": None}, site.token)["say"] == "1 chudling called back."


def test_typed_in_the_chat(site):
    post(site.address, "/api/manager/say", {"text": "release 2 more chudlings in shop"}, site.token)
    deadline = time.monotonic() + 5
    while (status := post(site.address, "/api/manager/status", {}, site.token))["busy"]:
        assert time.monotonic() < deadline
    assert len(status["turns"][-1]["released"]) == 2 and len(site.started) == 2


@pytest.mark.parametrize("route", ["release", "recall", "status"])
def test_without_the_token_nothing_is_released(site, route):
    body = {"release": {"count": 1, "project": None, "task": None}, "recall": {"id": None}, "status": {}}[route]
    for token in (None, "wrong"):
        with pytest.raises(urllib.error.HTTPError) as e:
            post(site.address, f"/api/crew/{route}", body, token)
        assert e.value.code == 403
    assert site.started == []


def test_the_page_to_look_at_has_no_crew_routes(site):
    look = server.Server(("127.0.0.1", 0), server.make_handler(site.office, site.api))
    threading.Thread(target=look.serve_forever, daemon=True).start()
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            post(f"http://127.0.0.1:{look.server_port}", "/api/crew/release", {"count": 1})
        assert e.value.code == 404 and site.started == []
    finally:
        look.shutdown()
        look.server_close()


def test_an_unknown_helper_has_no_brain(site):
    with pytest.raises(urllib.error.HTTPError) as e:
        get(site, "/api/brain?id=crew:none")
    assert e.value.code == 404
