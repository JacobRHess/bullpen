"""The door for a paired phone.

`tailscale serve` passes on what comes from the user's own network, with the address of the sender in
X-Forwarded-For. A phone gets in with a cookie that it was given for the code shown on this PC, and only from where
it was paired. Everybody else sees the page that asks for the code, and nothing of the office.
"""

import gzip
import hashlib
import ipaddress
import logging
from functools import partial
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from socketserver import TCPServer

from ..answer import who
from ..answer.http import (
    AnswerApi,
    AnswerServer,
    Rejected,
    _check_fields,
    _name,
    _only,
    _read_json,
    _respond,
    drop_body,
)
from .phones import NoPhone, Phones

log = logging.getLogger("bullpen")
HERE = Path(__file__).parent
COOKIE = "bullpen-phone"
YEAR = 365 * 24 * 3600
WORTH_PACKING = 1400
TAILNET = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))
OPEN = {
    "/": ("pair.html", "text/html; charset=utf-8"),
    "/pair.js": ("pair.js", "text/javascript; charset=utf-8"),
    "/pair.css": ("pair.css", "text/css; charset=utf-8"),
    "/icon.png": ("icon.png", "image/png"),
}
HEAD = '<html lang="en">\n<head>\n'
PHONE_HEAD = """<html lang="en" data-phone="yes">
<head>
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black">
<link rel="apple-touch-icon" href="./icon.png">
"""


def sender(request) -> str | None:
    """The address of the device in the Tailscale network that asks."""
    try:
        address = ipaddress.ip_address(_only(request, "X-Forwarded-For") or "")
    except (ValueError, Rejected):
        return None
    return str(address) if any(address in net for net in TAILNET) else None


def secret_of(request) -> str:
    try:
        found = SimpleCookie(_only(request, "Cookie") or "").get(COOKIE)
    except (CookieError, Rejected):
        return ""
    return found.value if found else ""


class PhoneApi(AnswerApi):
    """The routes of the page on this PC, without those that let further phones in."""

    def __init__(self, api: AnswerApi, phones: Phones):
        super().__init__(api.service, phones.hosts[0])
        self.phones = phones
        self.routes = {k: v for k, v in api.routes.items() if not k.startswith("/api/phone/")}

    def comes_through(self, request) -> bool:
        hosts = request.headers.get_all("Host", [])
        return (
            request.client_address[0] == "127.0.0.1"
            and len(hosts) == 1
            and hosts[0].lower() in self.phones.hosts
            and sender(request) is not None
        )

    def is_local(self, request) -> bool:
        return self.comes_through(request) and self.phones.knows(secret_of(request), sender(request))

    def _page_token(self, request) -> str:
        # The same after a restart of Bullpen, so that the page on the phone just goes on.
        return hashlib.sha256(f"page {secret_of(request)}".encode()).hexdigest()

    def _token_for(self, request) -> str:
        return self._page_token(request)

    def _enter(self, request) -> dict:
        _check_fields(_read_json(request), set())
        return {"result": "ok", "token": self._page_token(request)}

    def pair(self, request) -> None:
        request.close_connection = True
        cookie = None
        try:
            if not self.comes_through(request) or not self._from_own_page(request):
                raise Rejected(403, "Forbidden")
            body = _read_json(request)
            _check_fields(body, {"code"})
            if not who.is_program(request, "tailscaled"):
                log.warning("a program that is not Tailscale tried to pair a phone")
                raise Rejected(403, "Forbidden")
            secret = self.phones.pair(_name(body, "code"), sender(request))
            log.info("A phone was paired")
            cookie = f"{COOKIE}={secret}; HttpOnly; SameSite=Strict; Path=/; Max-Age={YEAR}"
            status, answer = 200, {"result": "ok"}
        except NoPhone as e:
            log.warning("a phone was not paired: %s", e)
            status, answer = 403, {"result": "rejected", "message": str(e)}
        except Rejected as e:
            drop_body(request)
            status, answer = e.status, {"result": "rejected", "message": e.message}
        _respond(request, status, answer, {"Set-Cookie": cookie} if cookie else {})


class PhoneServer(AnswerServer):
    def __init__(self, port: int):
        TCPServer.__init__(self, ("127.0.0.1", port), None)


def phone_routes(phones: Phones | None) -> dict:
    def ask(does, body: dict) -> dict:
        _check_fields(body, set())
        return {"on": True, **does()} if phones else {"on": False}

    acts = {"about": phones.about, "code": phones.code, "forget": phones.forget} if phones else {"about": dict}
    return {f"/api/phone/{name}": partial(ask, does) for name, does in acts.items()}


def phone_page(index: bytes) -> bytes:
    text = index.decode("utf-8").replace("\r\n", "\n")
    if text.count(HEAD) != 1:
        raise ValueError("index.html no longer begins as the page for a phone expects")
    return text.replace(HEAD, PHONE_HEAD).encode()


def phone_handler(office_handler, api: PhoneApi, index: Path):
    """office_handler serves the office to whoever is_local() of the api lets in."""

    class Handler(office_handler):
        def do_GET(self):
            path = self.path.partition("?")[0]
            if api.is_local(self):
                if path == "/":
                    return self.reply(200, OPEN["/"][1], phone_page(index.read_bytes()))
                if path == "/icon.png":
                    return self.reply(200, "image/png", (HERE / "icon.png").read_bytes())
                return super().do_GET()
            if not api.comes_through(self):
                return self.reply(403, "text/plain", b"Forbidden")
            if path == "/VT323.ttf":
                return self.reply(200, "font/ttf", index.with_name("VT323.ttf").read_bytes())
            if path not in OPEN:
                return self.reply(403, "text/plain", b"This phone is not paired")
            name, kind = OPEN[path]
            return self.reply(200, kind, (HERE / name).read_bytes())

        def reply(self, code, kind, body, more=()):
            """The state of the office goes out every two seconds, often over the plan of the phone."""
            takes = "gzip" in self.headers.get("Accept-Encoding", "")
            if takes and len(body) > WORTH_PACKING and kind.startswith(("text/", "application/json")):
                body, more = gzip.compress(body, 1), {**dict(more), "Content-Encoding": "gzip"}
            return super().reply(code, kind, body, more)

        def do_POST(self):
            if self.path == "/api/phone/pair":
                return api.pair(self)
            return super().do_POST()

    return Handler
