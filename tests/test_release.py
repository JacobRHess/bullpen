import json
import threading
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest

from bullpen.manager.manager import Refused
from bullpen.server import RELEASED_AT_ONCE, Office, Server, answering, make_handler


class FakeCrew:
    def __init__(self):
        self.asked, self.refuse = [], None

    def release(self, count):
        if self.refuse:
            raise Refused(self.refuse)
        self.asked.append(count)
        return {"released": ["crew:1"] * count, "asked": count, "say": "Out."}

    def place(self, workers):
        helper = {"id": "crew:1", "kind": "claude", "parent": "manager", "state": "working", "detail": {}}
        return workers + [helper for _ in self.asked]

    def places(self):
        return [], {}

    def attached(self):
        return {}

    def reports(self):
        told = {"name": "Looking", "place": "shop", "project": "shop", "started": 1, "ended": None, "findings": []}
        return [
            told | {"id": "crew:0", "state": "done", "say": "Fine."},
            told | {"id": "crew:1", "state": "working", "say": None},
        ]

    def brain(self, id):
        return {"steps": []} if id == "crew:1" else None


@pytest.fixture
def office(tmp_path, monkeypatch):
    monkeypatch.setattr("bullpen.server.ANSWER_LOG", tmp_path / "log" / "answers.jsonl")
    source = SimpleNamespace(home=tmp_path, transcripts={}, snapshot=lambda: {"workers": []})
    crew = FakeCrew()
    app = Office(source, SimpleNamespace(items=list), crew)
    sending, api = answering(app)
    look = Server(("127.0.0.1", 0), make_handler(app, api))
    for server in (sending, look):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    look_url = f"http://127.0.0.1:{look.server_port}"
    yield SimpleNamespace(crew=crew, url=f"http://{api.host}", token=api._token, look=look_url)
    for server in (sending, look):
        server.shutdown()
        server.server_close()


def post(office, path="/api/release", body=b"{}", **changed):
    headers = {"Origin": office.url, "X-Bullpen": "1", "Content-Type": "application/json"}
    headers |= {"X-Bullpen-Token": office.token} | changed
    asked = urllib.request.Request(office.url + path, body, {k: v for k, v in headers.items() if v is not None})
    try:
        with urllib.request.urlopen(asked) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def state(office):
    return json.load(urllib.request.urlopen(f"{office.url}/api/state"))


def test_the_button_sends_out_more_and_they_show_at_once(office):
    assert state(office)["workers"] == []
    assert post(office)[0] == 200
    assert office.crew.asked == [RELEASED_AT_ONCE]
    seen = state(office)
    assert [w["id"] for w in seen["workers"]] == ["crew:1"]
    assert [r["id"] for r in seen["crew"]] == ["crew:0"]
    assert json.load(urllib.request.urlopen(f"{office.url}/api/brain?id=crew:1")) == {"steps": []}


@pytest.mark.parametrize(
    "changed",
    [
        {"Origin": "https://evil.example"},
        {"Origin": None},
        {"Origin": "null"},
        {"X-Bullpen": None},
        {"X-Bullpen-Token": None},
        {"X-Bullpen-Token": "wrong"},
        {"Host": "evil.example"},
        {"Host": "127.0.0.1"},
    ],
)
def test_no_other_website_can_release_anyone(office, changed):
    assert post(office, **changed)[0] == 403
    assert office.crew.asked == []


@pytest.mark.parametrize("body", [b"[]", b"nonsense", b"{" + b" " * 70_000 + b"}", b'{"task": "x"}'])
def test_the_button_takes_no_orders(office, body):
    assert post(office, body=body)[0] in (400, 409, 413)
    assert office.crew.asked == []


def test_a_refusal_is_shown(office):
    office.crew.refuse = "Chudlings need Claude Code."
    status, said = post(office)
    assert (status, json.loads(said)["message"]) == (409, "Chudlings need Claude Code.")


def test_the_page_to_look_at_releases_nobody(office):
    for token in (None, office.token):
        headers = {"Origin": office.look, "X-Bullpen": "1", "Content-Type": "application/json"}
        headers |= {"X-Bullpen-Token": token} if token else {}
        asked = urllib.request.Request(f"{office.look}/api/release", b"{}", headers)
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(asked)
        assert e.value.code == 404
    assert office.crew.asked == []


def test_only_known_addresses_take_a_post(office):
    assert post(office, path="/api/state")[0] == 404
