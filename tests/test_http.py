import http.client
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler

import pytest

from bullpen.answer import http as answer_http
from bullpen.answer.http import MAX_BODY, TOKEN_HEADER, AnswerApi, AnswerServer

SECRET = "swordfish"


class FakeService:
    def __init__(self):
        self.calls, self.error = [], None

    def view(self, worker):
        self.calls.append(("view", worker))
        if self.error:
            raise self.error
        return {"result": "ok"}

    def reply(self, worker, fingerprint, option=None, text=None):
        self.calls.append(("reply", worker, fingerprint, option, text))
        return {"result": "sent"}


class Site:
    def __init__(self):
        self.service = FakeService()
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                site.api.handle_post(self)

            def log_message(self, *args):
                pass

        self.server = AnswerServer()
        self.server.RequestHandlerClass = Handler
        self.address, self.port = self.server.server_address
        self.host = self.server.host
        self.api = AnswerApi(self.service, self.host)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.token = ""
        self.token = self.open(self.key())[1]["token"]

    def key(self):
        address, key = self.api.new_link().split("/#key=")
        assert address == f"http://{self.host}"
        return key

    def open(self, key, **changed):
        return self.post("/api/answer/open", {"key": key}, **changed)

    def post(self, path="/api/answer/view", body=None, drop=(), raw=None, extra=(), **changed):
        raw = json.dumps(body if body is not None else {"worker": "w"}).encode() if raw is None else raw
        headers = {
            "Host": self.host,
            "Origin": f"http://{self.host}",
            "X-Bullpen": "1",
            "Content-Type": "application/json",
            "Content-Length": str(len(raw)),
            TOKEN_HEADER: self.token,
        } | {name.replace("_", "-"): value for name, value in changed.items()}
        lines = [f"POST {path} HTTP/1.1"]
        lines += [f"{name}: {value}" for name, value in headers.items() if name not in drop]
        lines += extra
        with socket.create_connection((self.address, self.port), timeout=5) as s:
            s.sendall("\r\n".join([*lines, "", ""]).encode() + raw)
            response = http.client.HTTPResponse(s)
            response.begin()
            return response, json.loads(response.read())


@pytest.fixture
def site():
    site = Site()
    yield site
    site.server.shutdown()
    site.server.server_close()


def test_view_and_reply(site):
    assert site.post()[1] == {"result": "ok"}
    body = {"worker": "w", "fingerprint": "f", "option": "1"}
    response, answer = site.post("/api/answer/reply", body)
    assert (response.status, answer) == (200, {"result": "sent"})
    site.post("/api/answer/reply", {"worker": "w", "fingerprint": "f", "text": "hé"})
    assert site.service.calls == [
        ("view", "w"),
        ("reply", "w", "f", "1", None),
        ("reply", "w", "f", None, "hé"),
    ]


def test_responses_allow_no_other_site(site):
    headers = {name.lower(): value for name, value in site.post()[0].getheaders()}
    assert not [name for name in headers if name.startswith("access-control-")]
    assert headers["cross-origin-resource-policy"] == "same-origin"
    assert headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "changed",
    [
        {"Host": "evil.example"},
        {"Host": "127.0.0.1:{port}"},
        {"Host": "localhost:{port}", "Origin": "http://localhost:{port}"},
        {"Host": "{address}"},
        {"Host": "{address}:1"},
        {"Origin": "http://evil.example"},
        {"X_Bullpen": "2"},
        {"Origin": "null"},
        {"X-Bullpen": "0"},
        {"Origin": "http://{address}"},
        {"Origin": "https://{address}:{port}"},
        {"Origin": "http://localhost:{port}"},
        {"Origin": "http://127.0.0.1:{port}"},
        {"Origin": "http://{address}:{port}/"},
        {"Sec_Fetch_Site": "same-site"},
        {"Sec_Fetch_Site": "cross-site"},
        {"X_Bullpen_Token": ""},
        {"X_Bullpen_Token": "wrong"},
        {"X_Bullpen_Token": "é"},
    ],
)
def test_strangers_are_forbidden(site, changed):
    changed = {k: v.format(port=site.port, address=site.address) for k, v in changed.items()}
    response, answer = site.post(**changed)
    assert response.status == 403
    assert answer["result"] == "rejected"
    assert site.service.calls == []


@pytest.mark.parametrize("name", ["Host", "Origin", "X-Bullpen", TOKEN_HEADER])
def test_required_headers(site, name):
    assert site.post(drop=[name])[0].status == 403
    assert site.service.calls == []


@pytest.mark.parametrize("name", ["Origin", "X-Bullpen", TOKEN_HEADER, "Host", "Content-Length"])
def test_repeated_headers(site, name):
    assert site.post(extra=[f"{name}: x"])[0].status == (403 if name == "Host" else 400)
    assert site.service.calls == []


@pytest.mark.parametrize(
    "status, changed",
    [
        (415, {"Content_Type": "text/plain"}),
        (415, {"Content_Type": "application/x-www-form-urlencoded"}),
        (415, {"Content_Type": "application/json; charset=utf-16"}),
        (413, {"Content_Length": str(MAX_BODY + 1)}),
        (411, {"Content_Length": "-1"}),
        (411, {"Content_Length": "9" * 5000}),
        (411, {"Transfer_Encoding": "chunked"}),
    ],
)
def test_body_headers(site, status, changed):
    assert site.post(**changed)[0].status == status
    assert site.service.calls == []


def test_missing_body_headers(site):
    assert site.post(drop=["Content-Type"])[0].status == 415
    assert site.post(drop=["Content-Length"])[0].status == 411


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"{",
        b"[]",
        b"null",
        b'"w"',
        b"\xff",
        b"[" * 60000,
        b'{"worker": "a", "worker": "b"}',
        b'{"worker": 5}',
        b'{"worker": ""}',
        b'{"worker": "w", "pid": 4}',
        b'{"worker": "' + b"x" * 301 + b'"}',
    ],
)
def test_bad_view_bodies(site, raw):
    assert site.post(raw=raw)[0].status == 400
    assert site.service.calls == []


@pytest.mark.parametrize(
    "answer",
    [
        {},
        {"option": "1", "text": "a"},
        {"option": 1},
        {"text": 1},
        {"text": ["a"]},
        {"option": "1", "pid": 4},
        {"option": "1", "fingerprint": None},
    ],
)
def test_bad_reply_bodies(site, answer):
    body = {"worker": "w", "fingerprint": "f"} | answer
    assert site.post("/api/answer/reply", body)[0].status == 400
    assert site.service.calls == []


def test_a_body_that_never_arrives(site, monkeypatch):
    monkeypatch.setattr("bullpen.answer.http.BODY_SECONDS", 0.05)
    assert site.post(Content_Length="500")[0].status == 408
    assert site.service.calls == []


@pytest.mark.parametrize("path", ["/api/answer/", "/api/answer/view?x=1", "/"])
def test_other_paths(site, path):
    assert site.post(path)[0].status == 404


def test_errors_never_quote_the_terminal(site, caplog):
    site.service.error = RuntimeError(SECRET)
    response, answer = site.post()
    assert response.status == 500
    assert answer["result"] == "error"
    assert "RuntimeError" in caplog.text
    assert SECRET not in json.dumps(answer) + caplog.text


def test_a_key_buys_the_token_only_once(site):
    key = site.key()
    assert site.open(key)[1] == {"result": "ok", "token": site.token}
    response, answer = site.open(key)
    assert response.status == 403
    assert site.token not in json.dumps(answer)


def test_no_token_without_the_newest_key_in_time(site, monkeypatch):
    old = site.key()
    new = site.key()
    for wrong in ("x", old, site.token):
        assert site.open(wrong)[0].status == 403
    assert site.post("/api/answer/open", {})[0].status == 400
    assert site.open(new, Origin="http://evil.example")[0].status == 403
    assert site.open(new)[0].status == 200
    monkeypatch.setattr(answer_http, "KEY_SECONDS", -1)
    assert site.open(site.key())[0].status == 403


def test_each_start_has_its_own_address():
    servers = [AnswerServer() for _ in range(5)]
    try:
        addresses = {server.server_address[0] for server in servers}
        assert len(addresses) == 5
        assert all(a.startswith("127.") and a != "127.0.0.1" for a in addresses)
    finally:
        for server in servers:
            server.server_close()


def test_each_start_has_its_own_token(site):
    other = Site()
    try:
        assert other.token != site.token
        assert site.post(X_Bullpen_Token=other.token)[0].status == 403
    finally:
        other.server.shutdown()
        other.server.server_close()
