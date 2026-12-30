import gzip
import http.client
import json
import socket
import threading

import pytest
from talk_site import SHOP, Site

from bullpen import server
from bullpen.answer import who
from bullpen.phone import phones as module
from bullpen.phone.phones import NoPhone, Phones

PHONE, OTHER = "100.64.0.10", "100.64.0.11"
HOST = "pc.tail.ts.net:8771"


def set_up(home, **more):
    (home / ".bullpen").mkdir(exist_ok=True)
    (home / ".bullpen/phone.json").write_text(json.dumps({"port": 0, "hosts": ["pc:8771", HOST]} | more))


class Door:
    def __init__(self, site):
        self.site, self.api = site, site.api
        self.server = server.phone_server(site.office, site.api)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def ask(self, path, body=None, cookie=None, token=None, to=None, **headers):
        host = headers.pop("Host", HOST)
        send = {"X-Forwarded-For": PHONE, "Host": host}
        if body is not None:
            send |= {"Origin": f"http://{host}", "X-Bullpen": "1", "Content-Type": "application/json"}
        send |= {"Cookie": f"bullpen-phone={cookie}"} if cookie else {}
        send |= {"X-Bullpen-Token": token} if token else {}
        send |= {k.replace("_", "-"): v for k, v in headers.items()}
        line = http.client.HTTPConnection(*(to or self.server.server_address), timeout=10)
        data = None if body is None else json.dumps(body)
        line.request("GET" if body is None else "POST", path, data, {k: v for k, v in send.items() if v is not None})
        answer = line.getresponse()
        self.headers, text = answer.headers, answer.read()
        line.close()
        return answer.status, text

    def pair(self, **headers):
        code = self.api.phones.code()["code"]
        assert self.ask("/api/phone/pair", {"code": code}, **headers)[0] == 200
        return self.headers["Set-Cookie"].partition(";")[0].partition("=")[2]


@pytest.fixture
def door(tmp_path, monkeypatch):
    set_up(tmp_path)
    monkeypatch.setattr(who, "_program", lambda request: "tailscaled")
    site = Site(tmp_path, monkeypatch.setattr)
    door = Door(site)
    yield door
    door.server.shutdown()
    door.server.server_close()
    site.close()


def test_a_paired_phone_sees_the_office_and_can_act(door):
    cookie = door.pair()
    status, page = door.ask("/", cookie=cookie)
    assert status == 200 and b'data-phone="yes"' in page and b"office.js" in page
    assert SHOP in door.ask("/api/state", cookie=cookie)[1].decode()
    assert door.ask("/office.js", cookie=cookie)[0] == 200
    token = json.loads(door.ask("/api/answer/open", {}, cookie)[1])["token"]
    assert door.ask("/api/loudspeaker/audience", {}, cookie, token)[0] == 200
    assert door.ask("/api/loudspeaker/audience", {}, cookie)[0] == 403
    assert door.ask("/api/loudspeaker/audience", {}, cookie, door.api._token)[0] == 403


def test_the_cookie_is_kept_from_scripts_and_the_secret_from_the_file(door, tmp_path):
    cookie = door.pair()
    assert "HttpOnly; SameSite=Strict; Path=/" in door.headers["Set-Cookie"]
    assert cookie not in (tmp_path / ".bullpen/phone.json").read_text()
    assert Phones(tmp_path).knows(cookie, PHONE)


@pytest.mark.parametrize(
    "path", ["/api/state", "/api/brain?id=x", "/office.js", "/index.html", "/../phones.py", "/api/open"]
)
def test_who_is_not_paired_sees_only_the_page_for_the_code(door, path):
    door.pair()
    for cookie in (None, "wrong"):
        status, text = door.ask(path, cookie=cookie)
        assert status == 403 and SHOP not in text.decode()
        page = door.ask("/", cookie=cookie)[1]
        assert b"Code from your PC" in page and b"office.js" not in page


def test_a_stolen_cookie_does_not_work_from_another_device(door):
    cookie = door.pair()
    token = json.loads(door.ask("/api/answer/open", {}, cookie)[1])["token"]
    assert door.ask("/api/state", cookie=cookie, X_Forwarded_For=OTHER)[0] == 403
    assert door.ask("/api/loudspeaker/audience", {}, cookie, token, X_Forwarded_For=OTHER)[0] == 403


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "evil.example:8771"},
        {"Host": "127.0.0.1:8772"},
        {"X_Forwarded_For": None},
        {"X_Forwarded_For": "8.8.8.8"},
        {"X_Forwarded_For": "127.0.0.1"},
        {"X_Forwarded_For": f"{PHONE}, {OTHER}"},
        {"Origin": "http://evil.example"},
        {"Origin": None},
        {"X_Bullpen": None},
        {"Sec_Fetch_Site": "cross-site"},
        {"Sec_Fetch_Site": "same-site"},
    ],
)
def test_no_other_way_in(door, headers):
    cookie = door.pair()
    token = json.loads(door.ask("/api/answer/open", {}, cookie)[1])["token"]
    assert door.ask("/api/loudspeaker/audience", {}, cookie, token, **headers)[0] == 403
    assert door.ask("/api/answer/open", {}, cookie, **headers)[0] == 403
    code = door.api.phones.code()["code"]
    assert door.ask("/api/phone/pair", {"code": code}, **headers)[0] == 403


def test_a_program_on_this_pc_cannot_pair(door, monkeypatch):
    monkeypatch.setattr(who, "_program", lambda request: "python")
    code = door.api.phones.code()["code"]
    assert door.ask("/api/phone/pair", {"code": code})[0] == 403


def test_codes_work_once_and_not_for_long_and_cannot_be_guessed(door, monkeypatch):
    phones = door.api.phones
    with pytest.raises(NoPhone, match="No code is open"):
        phones.pair("", PHONE)
    code = phones.code()["code"]
    phones.pair(code, PHONE)
    with pytest.raises(NoPhone, match="No code is open"):
        phones.pair(code, OTHER)
    code = phones.code()["code"]
    for _ in range(module.TRIES):
        assert door.ask("/api/phone/pair", {"code": "x"})[0] == 403
    assert door.ask("/api/phone/pair", {"code": code})[0] == 403
    monkeypatch.setattr(module, "CODE_SECONDS", -1)
    code = phones.code()["code"]
    assert door.ask("/api/phone/pair", {"code": code})[0] == 403


def test_a_phone_cannot_let_others_in_and_can_be_forgotten(door):
    cookie = door.pair()
    token = json.loads(door.ask("/api/answer/open", {}, cookie)[1])["token"]
    for act in ("code", "about", "forget"):
        assert door.ask(f"/api/phone/{act}", {}, cookie, token)[0] == 404
    assert door.api.routes["/api/phone/forget"]({}) == {"on": True, "address": "http://pc:8771", "phones": 0}
    assert door.ask("/api/state", cookie=cookie)[0] == 403


def test_the_code_is_only_for_the_page_that_can_act(door):
    look = server.Server(("127.0.0.1", 0), server.make_handler(door.site.office, door.api))
    threading.Thread(target=look.serve_forever, args=(0.01,), daemon=True).start()
    try:
        host = f"127.0.0.1:{look.server_port}"
        assert door.ask("/api/phone/code", {}, to=look.server_address, Host=host)[0] == 404
        sending = door.site.sending.server_address
        assert door.ask("/api/phone/code", {}, to=sending, Host=door.api.host)[0] == 403
    finally:
        look.shutdown()
        look.server_close()


def test_without_the_file_there_is_no_door(tmp_path, monkeypatch):
    site = Site(tmp_path, monkeypatch.setattr)
    try:
        assert server.phone_server(site.office, site.api) is None
        assert site.api.routes["/api/phone/about"]({}) == {"on": False} and "/api/phone/code" not in site.api.routes
    finally:
        site.close()


def test_a_wrong_file_is_said(tmp_path):
    for wrong in ({"hosts": []}, {"hosts": ["pc"]}, {"port": "80"}, {"hosts": ["a b:1"]}):
        set_up(tmp_path, **wrong)
        with pytest.raises(ValueError, match="needs a"):
            Phones(tmp_path)


@pytest.mark.parametrize("text", ["", "\0\0\0", "[1]", "null", '{"port": 1}', '{"port": 99999, "hosts": ["pc:1"]}'])
def test_a_damaged_file_does_not_keep_the_office_shut(tmp_path, monkeypatch, text):
    (tmp_path / ".bullpen").mkdir()
    (tmp_path / ".bullpen/phone.json").write_text(text)
    site = Site(tmp_path, monkeypatch.setattr)
    try:
        assert server.phone_server(site.office, site.api) is None
        assert "until you repair it" in site.office.look()["errors"]["phone.json"]
        assert (tmp_path / ".bullpen/phone.json").read_text() == text
    finally:
        site.close()


def test_phones_that_bullpen_did_not_write_are_refused(tmp_path):
    for wrong in ("x", [1], [{"hash": "a"}]):
        set_up(tmp_path, phones=wrong)
        with pytest.raises(ValueError, match="did not write"):
            Phones(tmp_path)


def test_a_port_that_is_taken_leaves_only_the_phone_out(tmp_path, monkeypatch):
    with socket.create_server(("127.0.0.1", 0)) as taken:
        set_up(tmp_path, port=taken.getsockname()[1])
        site = Site(tmp_path, monkeypatch.setattr)
        try:
            assert server.phone_server(site.office, site.api) is None
            assert "phone.json" in site.office.look()["errors"]
        finally:
            site.close()


def test_the_state_is_packed_for_a_phone_that_can_unpack_it(door):
    cookie = door.pair()
    status, packed = door.ask("/api/state", cookie=cookie, Accept_Encoding="gzip, br")
    assert status == 200 and door.headers["Content-Encoding"] == "gzip"
    assert SHOP in gzip.decompress(packed).decode()
    door.ask("/api/state", cookie=cookie)
    assert door.headers["Content-Encoding"] is None
