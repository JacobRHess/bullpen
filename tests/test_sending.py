"""The page that can send: only the link that Bullpen opens leads to it, and the fixed address never gets that far."""

import json
import re
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_bullpen import proc, session

from bullpen import server
from bullpen.answer import who
from bullpen.collect import Collector
from bullpen.manager.manager import room
from bullpen.server import STATIC, Office, Server, make_handler

POSTS = ["/api/answer/open", "/api/answer/reply", "/api/loudspeaker/send", "/api/manager/say", "/api/crew/release"]


def post(address, route, body, token=None, **changed):
    headers = {"Origin": address, "Content-Type": "application/json", "X-Bullpen": "1"}
    headers |= ({"X-Bullpen-Token": token} if token else {}) | changed
    headers = {k: v for k, v in headers.items() if v is not None}
    request = urllib.request.Request(f"{address}{route}", json.dumps(body).encode(), headers)
    with urllib.request.urlopen(request) as answer:
        return json.load(answer)


def refused(address, route, body, token=None, **changed):
    with pytest.raises(urllib.error.HTTPError) as e:
        post(address, route, body, token, **changed)
    return e.value.code


@pytest.fixture
def site(tmp_path, monkeypatch):
    source = SimpleNamespace(home=tmp_path, transcripts={}, snapshot=lambda: {"at": 0, "workers": [], "errors": {}})
    monkeypatch.setattr(server, "ANSWER_LOG", tmp_path / "log" / "answers.jsonl")
    opened = []
    monkeypatch.setattr(server.webbrowser, "open", lambda link: opened.append(link) or True)
    office = Office(source, usage=SimpleNamespace(items=list))
    sending, api = server.answering(office)
    look = Server(("127.0.0.1", 0), make_handler(office, api))
    for s in (sending, look):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    yield SimpleNamespace(look=f"http://127.0.0.1:{look.server_port}", opened=opened, api=api, office=office)
    for s in (sending, look):
        s.shutdown()
        s.server_close()
    office.crew.close()


def test_every_script_is_served_on_both_pages(site):
    for address in (site.look, f"http://{site.api.host}"):
        for script in STATIC.glob("*.js"):
            assert urllib.request.urlopen(f"{address}/{script.name}").read() == script.read_bytes()


@pytest.mark.parametrize("route", POSTS)
def test_the_page_to_look_at_cannot_send(site, route):
    assert refused(site.look, route, {}) == 404
    assert refused(site.look, route, {}, site.api._token) == 404
    assert b"token" not in urllib.request.urlopen(site.look).read().lower()


def test_starting_bullpen_twice_opens_the_link_and_tells_nobody_what_it_is(site):
    assert post(site.look, "/api/open", {}) == {"opened": True}
    [link] = site.opened
    assert link.startswith(f"http://{site.api.host}/#key=")
    assert refused(site.look, "/api/open", {"to": "https://evil.example"}) == 409
    assert refused(f"http://{site.api.host}", "/api/open", {}) == 403
    assert len(site.opened) == 1


def test_the_link_can_open_a_known_panel_and_nothing_else(site):
    assert post(site.look, "/api/open", {"show": "new project"}) == {"opened": True}
    assert site.opened[0].endswith("&show=new%20project")
    for show in ("release", "manager&key=x", ["manager"], None, 1):
        assert refused(site.look, "/api/open", {"show": show}) == 409
    assert len(site.opened) == 1


@pytest.mark.parametrize("changed", [{"Origin": "https://evil.example"}, {"X-Bullpen": None}, {"Host": "evil.example"}])
def test_no_website_can_make_bullpen_open_the_link(site, changed):
    assert refused(site.look, "/api/open", {}, **changed) == 403
    assert site.opened == []


def test_no_browser_is_said_aloud(site, monkeypatch):
    monkeypatch.setattr(server.webbrowser, "open", lambda link: False)
    assert refused(site.look, "/api/open", {}) == 409


def test_only_the_opened_link_reaches_the_manager_and_the_loudspeaker(site):
    server.open_page(site.api)
    address, key = site.opened[0].split("/#key=")
    with urllib.request.urlopen(address) as page:
        assert key.encode() not in page.read()
        assert page.headers["X-Frame-Options"] == "DENY"
        assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
        assert "unsafe" not in page.headers["Content-Security-Policy"]
    for route in POSTS[1:]:
        assert refused(address, route, {}) == 403
        assert refused(address, route, {}, "wrong") == 403
    token = post(address, "/api/answer/open", {"key": key})["token"]
    assert refused(address, "/api/answer/open", {"key": key}) == 403
    status = {
        "result": "ok",
        "busy": False,
        "error": None,
        "unanswered": False,
        "planning": False,
        "replies": 0,
        "turns": [],
    }
    assert post(address, "/api/manager/status", {}, token) == status
    assert post(address, "/api/loudspeaker/audience", {}, token) == {"result": "ok", "agents": []}
    for changed in ({"Origin": "https://evil.example"}, {"Origin": None}, {"X-Bullpen": None}, {"Host": "localhost"}):
        assert refused(address, "/api/manager/status", {}, token, **changed) == 403
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(urllib.request.Request(address, headers={"Host": "localhost"}))
    assert e.value.code == 403


def test_the_button_needs_the_token_and_the_same_checks(site, monkeypatch):
    out = []
    monkeypatch.setattr(site.office.crew, "release", lambda count: out.append(count) or {"released": [], "say": "Out."})
    address = f"http://{site.api.host}"
    token = site.api._token
    assert post(address, "/api/release", {}, token)["say"] == "Out."
    for changed in ({"Origin": site.look}, {"Origin": None}, {"X-Bullpen": None}, {"Host": "127.0.0.1"}):
        assert refused(address, "/api/release", {}, token, **changed) == 403
    assert refused(address, "/api/release", {}) == refused(address, "/api/release", {}, "wrong") == 403
    assert out == [server.RELEASED_AT_ONCE]


def test_the_button_and_the_manager_know_the_same_helpers(site):
    assert site.api.crew is site.office.crew is site.api.manager.crew


def test_the_reports_need_the_token_and_look_at_the_same_office(site):
    address, token = f"http://{site.api.host}", site.api._token
    for route in ("report", "report/write", "report/seen", "report/stop"):
        assert refused(site.look, f"/api/manager/{route}", {}) == 404
        assert refused(address, f"/api/manager/{route}", {}) == 403
    facts = post(address, "/api/manager/report", {}, token)
    assert facts["agents"] == [] and facts["usage"] == [] and facts["summary"]["busy"] is False
    assert post(address, "/api/manager/report/seen", {"upto": facts["away"]["upto"]}, token)["result"] == "ok"
    assert site.api.manager.reports is site.office.reports


def test_news_that_cannot_be_kept_is_said_and_the_office_still_opens(site, monkeypatch):
    monkeypatch.setattr(site.office.reports, "note", lambda snapshot: 1 / 0)
    assert "ZeroDivisionError" in json.loads(site.office.state())["errors"]["the news"]


def test_the_browser_gets_no_error_for_the_icon_it_always_asks_for(site):
    for address in (site.look, f"http://{site.api.host}"):
        with urllib.request.urlopen(f"{address}/favicon.ico") as answer:
            assert (answer.status, answer.read()) == (204, b"")


def test_a_picture_that_comfyui_does_not_send_is_a_502(site, monkeypatch):
    def broken(*_):
        raise ConnectionRefusedError

    monkeypatch.setattr(server, "comfy_picture", broken)
    site.office.state()
    site.office.workers = {"comfyui:8188": ({}, None)}
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(f"{site.look}/api/picture?id=comfyui:8188&job=a&n=0")
    assert e.value.code == 502 and b"did not send" in e.value.read()


def test_a_broken_blackboard_does_not_break_the_manager(site, monkeypatch):
    monkeypatch.setattr(site.office.board, "topics", lambda *_: 1 / 0)
    assert "the blackboard" in json.loads(site.office.state())["errors"]
    assert site.office.look()["topics"] == []


def test_the_managers_own_call_is_not_in_the_office(tmp_path):
    session(tmp_path, 1, cwd=str(room(tmp_path)))
    session(tmp_path, 2, cwd=str(room(tmp_path) / "deeper"))
    procs = {n: proc(n, "claude.exe") for n in (1, 2)}
    assert [w["detail"]["pid"] for w in Collector(tmp_path).claude(procs)] == [2]


def test_bullpen_cmd_asks_the_running_bullpen_with_the_headers_it_checks():
    text = (Path(server.__file__).parents[2] / "bullpen.cmd").read_text(encoding="utf-8")
    [ask] = [line for line in text.splitlines() if "api/open" in line]
    assert set(re.findall(r'-H "(\S+): ', ask)) == {"Origin", "X-Bullpen", "Content-Type"}
    assert "Origin: http://127.0.0.1:%PORT%" in ask and 'set "URL=http://127.0.0.1:%PORT%/"' in text


@pytest.mark.parametrize("flags", [[], ["--no-browser"]])
def test_main_opens_the_link_that_can_send_and_never_logs_it(tmp_path, monkeypatch, caplog, flags):
    source = SimpleNamespace(home=tmp_path, transcripts={}, snapshot=lambda: {"workers": [], "errors": {}})
    source.gpu_reading = lambda: None
    opened, closed, dropped = [], [], []
    monkeypatch.setattr(server, "Collector", lambda: source)
    monkeypatch.setattr(server, "ANSWER_LOG", tmp_path / "log" / "answers.jsonl")
    monkeypatch.setattr(server.webbrowser, "open", lambda link: opened.append(link) or True)
    monkeypatch.setattr(server.Crew, "close", lambda crew: closed.append(crew))
    monkeypatch.setattr(server.Post, "close", lambda post: dropped.append(post))
    monkeypatch.setattr(server.Server, "serve_forever", lambda self: (_ for _ in ()).throw(KeyboardInterrupt))
    monkeypatch.setattr("sys.argv", ["bullpen", "--port", "0", *flags])
    caplog.set_level("INFO")
    server.main()
    assert len(opened) == (not flags) and len(closed) == len(dropped) == 1
    assert all(re.fullmatch(r"http://127\.\d+\.\d+\.\d+:\d+/#key=[\w-]{43}", link) for link in opened)
    assert "key=" not in caplog.text


def test_the_reason_for_turning_a_request_away_always_arrives(site):
    large = {"text": "x" * 60_000}
    for _ in range(40):
        assert refused(f"http://{site.api.host}", "/api/manager/say", large, "wrong") == 403
        assert refused(site.look, "/api/manager/say", large) == 404


def test_only_a_browser_gets_the_token_and_the_wrong_program_does_not_use_up_the_key(site, monkeypatch):
    server.open_page(site.api)
    address, key = site.opened[0].split("/#key=")
    monkeypatch.setattr(who, "BROWSERS", {"chrome"})
    monkeypatch.setattr(who, "usual_browser", lambda: "msedge")
    assert refused(address, "/api/answer/open", {"key": key}) == 403
    monkeypatch.setattr(who, "usual_browser", lambda: who._stem(Path(sys.executable).name))
    assert post(address, "/api/answer/open", {"key": key})["token"] == site.api._token


def test_a_connection_that_nobody_can_place_is_no_browser(monkeypatch):
    request = SimpleNamespace(
        client_address=("127.0.0.1", 1), connection=SimpleNamespace(getsockname=lambda: ("127.0.0.1", 2))
    )
    monkeypatch.setattr(who, "usual_browser", lambda: "")
    assert not who.is_browser(request)


@pytest.mark.parametrize("path", ["/api/state", "/api/council", "/api/brain?id=x", "/api/memories"])
def test_no_website_makes_bullpen_look_around(site, monkeypatch, path):
    asked = []
    monkeypatch.setattr(site.office, "state", lambda: asked.append(1) or b"{}")
    monkeypatch.setattr(site.office, "council_view", lambda: asked.append(1) or b"{}")
    for address in (site.look, f"http://{site.api.host}"):
        for where in ("cross-site", "same-site", "odd"):
            with pytest.raises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(urllib.request.Request(f"{address}{path}", headers={"Sec-Fetch-Site": where}))
            assert e.value.code == 403
        assert asked == []
        for where in ("none", "same-origin"):
            request = urllib.request.Request(f"{address}/api/state", headers={"Sec-Fetch-Site": where})
            assert urllib.request.urlopen(request).status == 200
        asked.clear()


def test_a_link_from_another_website_still_opens_the_office(site):
    request = urllib.request.Request(site.look, headers={"Sec-Fetch-Site": "cross-site"})
    assert urllib.request.urlopen(request).status == 200


@pytest.mark.parametrize("route", ["/api/release", "/api/council/start", "/api/memorize", "/api/memorize/keep"])
def test_what_uses_the_plan_or_ends_someone_needs_the_token(site, monkeypatch, route):
    did = []
    monkeypatch.setattr(site.office.crew, "release", lambda *a: did.append(a))
    monkeypatch.setattr(site.office.council, "start", lambda *a: did.append(a))
    assert refused(site.look, route, {}) == 404
    assert refused(f"http://{site.api.host}", route, {}) == 403
    assert did == []
