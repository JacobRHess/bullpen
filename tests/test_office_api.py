import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from bullpen.answer.http import TOKEN_HEADER
from bullpen.manager.broadcast import UnknownBroadcast
from bullpen.manager.http import OfficeApi
from bullpen.manager.manager import Refused

ROUTES = {
    "/api/loudspeaker/audience": {},
    "/api/loudspeaker/send": {"ids": ["a", "b"], "text": "Hi"},
    "/api/loudspeaker/status": {"id": "x"},
    "/api/manager/say": {"text": "Hi", "about": "a"},
    "/api/manager/summary": {},
    "/api/manager/again": {},
    "/api/manager/status": {},
    "/api/manager/stop": {},
    "/api/manager/reset": {},
}


class Fake:
    """Stands in for the answer service, the loudspeaker and the manager, and notes every call."""

    def __init__(self):
        self.calls, self.error, self.hold = [], None, None

    def __getattr__(self, name):
        def call(*args):
            self.calls.append((name, *args))
            if self.hold and name == "say":
                self.hold.wait(5)
            if self.error:
                raise self.error
            return {"heard": name}

        return call


class Site:
    def __init__(self):
        self.answer, self.speaker, self.manager = Fake(), Fake(), Fake()
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                site.api.handle_post(self)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.api = OfficeApi(self.answer, self.host, self.speaker, self.manager)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def post(self, path, body, **changed):
        headers = {
            "Host": self.host,
            "Origin": f"http://{self.host}",
            "X-Bullpen": "1",
            "Content-Type": "application/json",
            TOKEN_HEADER: self.api._token,
        } | {name.replace("_", "-"): value for name, value in changed.items()}
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        connection.request("POST", path, json.dumps(body), headers)
        response = connection.getresponse()
        return response.status, json.loads(response.read())

    @property
    def calls(self):
        return self.answer.calls + self.speaker.calls + self.manager.calls


@pytest.fixture
def site():
    site = Site()
    yield site
    site.server.shutdown()
    site.server.server_close()


@pytest.mark.parametrize(
    "path, answer, call",
    [
        ("/api/loudspeaker/audience", {"agents": {"heard": "audience"}}, ("audience",)),
        ("/api/loudspeaker/status", {"id": "x", "heard": "status"}, ("status", "x")),
        ("/api/manager/say", {"heard": "say"}, ("say", "Hi", "a")),
        ("/api/manager/summary", {"heard": "summary"}, ("summary",)),
        ("/api/manager/again", {"heard": "again"}, ("again",)),
        ("/api/manager/status", {"heard": "status"}, ("status",)),
        ("/api/manager/stop", {"heard": "stop"}, ("stop",)),
        ("/api/manager/reset", {"heard": "reset"}, ("reset",)),
    ],
)
def test_each_route(site, path, answer, call):
    assert site.post(path, ROUTES[path]) == (200, {"result": "ok"} | answer)
    assert site.calls == [call]


def test_the_manager_hears_of_a_loudspeaker_message(site):
    status, answer = site.post("/api/loudspeaker/send", ROUTES["/api/loudspeaker/send"])
    assert (status, answer) == (200, {"result": "ok", "id": {"heard": "send"}})
    assert site.speaker.calls == [("send", ["a", "b"], "Hi")]
    assert site.manager.calls == [("include", {"heard": "send"})]


@pytest.mark.parametrize("body", [{"text": "Hi"}, {"text": "Hi", "about": None}])
def test_the_chat_need_not_be_about_anyone(site, body):
    assert site.post("/api/manager/say", body)[0] == 200
    assert site.manager.calls == [("say", "Hi", None)]


def test_null_is_everyone(site):
    assert site.post("/api/loudspeaker/send", {"ids": None, "text": "Hi"})[0] == 200
    assert site.speaker.calls == [("send", None, "Hi")]


@pytest.mark.parametrize("path", ["/api/manager/send", "/api/manager/drop", "/api/manager/include"])
def test_the_manager_has_no_other_routes(site, path):
    assert site.post(path, {})[0] == 404
    assert site.calls == []


def test_the_answer_panel_still_works(site):
    assert site.post("/api/answer/view", {"worker": "w"}) == (200, {"heard": "view"})


def test_the_token_of_the_answer_panel_opens_all_routes(site):
    key = site.api.new_link().partition("#key=")[2]
    token = site.post("/api/answer/open", {"key": key}, X_Bullpen_Token="")[1]["token"]
    for path, body in ROUTES.items():
        assert site.post(path, body, X_Bullpen_Token=token)[0] == 200


@pytest.mark.parametrize("path", ROUTES)
@pytest.mark.parametrize(
    "changed",
    [
        {"Host": "evil.example"},
        {"Origin": "http://evil.example"},
        {"X_Bullpen": "2"},
        {"Origin": "null"},
        {"X-Bullpen": "0"},
        {"Sec_Fetch_Site": "cross-site"},
        {"X_Bullpen_Token": "wrong"},
    ],
)
def test_strangers_are_forbidden(site, path, changed):
    assert site.post(path, ROUTES[path], **changed)[0] == 403
    assert site.calls == []


@pytest.mark.parametrize("path", ROUTES)
def test_unknown_fields_and_other_types(site, path):
    assert site.post(path, ROUTES[path] | {"pid": 4})[0] == 400
    assert site.post(path, [ROUTES[path]])[0] == 400
    assert site.post(path, ROUTES[path], Content_Type="text/plain")[0] == 415
    assert site.calls == []


@pytest.mark.parametrize(
    "path, body",
    [
        ("/api/loudspeaker/send", {"text": "Hi"}),
        ("/api/loudspeaker/send", {"ids": [], "text": "Hi"}),
        ("/api/loudspeaker/send", {"ids": "a", "text": "Hi"}),
        ("/api/loudspeaker/send", {"ids": [1], "text": "Hi"}),
        ("/api/loudspeaker/send", {"ids": [["a"]], "text": "Hi"}),
        ("/api/loudspeaker/send", {"ids": [""], "text": "Hi"}),
        ("/api/loudspeaker/send", {"ids": ["a", "a"], "text": "Hi"}),
        ("/api/loudspeaker/send", {"ids": [str(i) for i in range(101)], "text": "Hi"}),
        ("/api/loudspeaker/send", {"ids": ["a"]}),
        ("/api/loudspeaker/send", {"ids": ["a"], "text": 5}),
        ("/api/loudspeaker/send", {"ids": ["a"], "text": " \n"}),
        ("/api/loudspeaker/send", {"ids": ["a"], "text": "a" * 4001}),
        ("/api/loudspeaker/status", {}),
        ("/api/loudspeaker/status", {"id": 5}),
        ("/api/manager/say", {}),
        ("/api/manager/say", {"text": ["Hi"]}),
        ("/api/manager/say", {"text": "Hi", "about": 5}),
        ("/api/manager/say", {"text": "Hi", "about": "a" * 301}),
        ("/api/manager/say", {"text": "a" * 4001}),
    ],
)
def test_bad_bodies(site, path, body):
    status, answer = site.post(path, body)
    assert (status, answer["result"]) == (400, "rejected")
    assert site.calls == []


@pytest.mark.parametrize("path", ["say", "summary", "again"])
def test_the_manager_can_refuse(site, path):
    site.manager.error = Refused("Not now.")
    path = f"/api/manager/{path}"
    assert site.post(path, ROUTES[path]) == (409, {"result": "rejected", "message": "Not now."})


def test_a_forgotten_message(site):
    site.speaker.error = UnknownBroadcast("x")
    status, answer = site.post("/api/loudspeaker/status", {"id": "x"})
    assert (status, answer["message"]) == (404, "Bullpen no longer has this message.")


def test_errors_are_not_quoted(site, caplog):
    site.speaker.error = KeyError("swordfish")
    status, answer = site.post("/api/loudspeaker/status", {"id": "x"})
    assert status == 500
    assert "swordfish" not in json.dumps(answer) + caplog.text


def test_a_slow_call_does_not_block_others(site):
    site.manager.hold = threading.Event()
    slow = threading.Thread(target=site.post, args=("/api/manager/say", {"text": "Hi"}))
    slow.start()
    try:
        assert site.post("/api/loudspeaker/audience", {})[0] == 200
        assert slow.is_alive()
    finally:
        site.manager.hold.set()
        slow.join()
