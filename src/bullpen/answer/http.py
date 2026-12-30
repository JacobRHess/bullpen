"""The three POST endpoints of the answer panel, for a BaseHTTPRequestHandler.

Typing into a terminal is as powerful as sitting at it, so every request must come from the page
that Bullpen itself opened: loopback client, exact Host, exact Origin, the X-Bullpen header and the token of this
start.

The token is never in a page or a file. Bullpen opens the browser at new_link(), whose key works
once, for a short time and only in a browser (who.py), and the page trades the key for the token. Serve this API with
AnswerServer, not on Bullpen's fixed address: a program that used that address before can have left
a service worker there, which would see the key.
"""

import hmac
import json
import logging
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer
from urllib.parse import quote

from . import who
from .service import AnswerService

log = logging.getLogger("bullpen")

TOKEN_HEADER = "X-Bullpen-Token"
KEY_SECONDS = 60
MAX_BODY = 64 * 1024
MAX_NAME = 300
BODY_SECONDS = 5
RESPONSE_HEADERS = {
    "Content-Type": "application/json",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Cross-Origin-Resource-Policy": "same-origin",
}
REOPEN = "Press Enter in the Bullpen window to open a new page."
PAGE_HEADERS = {"X-Frame-Options": "DENY", "Cross-Origin-Opener-Policy": "same-origin"}
VIEW_FIELDS = {"worker"}
OPEN_FIELDS = {"key"}
REPLY_FIELDS = {"worker", "fingerprint", "option", "text"}


class Rejected(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


# The page asks for dozens of files at once. With the usual 5, a busy PC refuses some, and one missing file stops it.
WAITING = 128


class AnswerServer(ThreadingHTTPServer):
    """Listens on a random loopback address and port, so that the page's origin is new every time.

    Set RequestHandlerClass before serve_forever: the handler needs an AnswerApi with this host.
    """

    daemon_threads = True
    request_queue_size = WAITING
    allow_reuse_address = False

    def __init__(self):
        address = "127." + ".".join(str(secrets.randbelow(254) + 1) for _ in range(3))
        super().__init__((address, 0), BaseHTTPRequestHandler)
        self.host = "{}:{}".format(*self.server_address)

    def server_bind(self):
        # HTTPServer would look up a name for the address, which takes seconds.
        TCPServer.server_bind(self)


class AnswerApi:
    """host is the address and port of its AnswerServer.

    Send the page with PAGE_HEADERS, so that no other site can frame it and steer clicks.
    """

    def __init__(self, service: AnswerService, host: str):
        self.service, self.host = service, host
        self._token = secrets.token_urlsafe(32)
        self._keys: dict[str, float] = {}
        self._guard = threading.Lock()
        self.routes = {"/api/answer/view": self._view, "/api/answer/reply": self._reply}

    def new_link(self, show: str = "") -> str:
        """Open this in the user's browser at once. Never log it or write it to a file. show: the panel to open with."""
        key = secrets.token_urlsafe(32)
        with self._guard:
            self._keys = {key: time.monotonic() + KEY_SECONDS}
        return f"http://{self.host}/#key={key}" + (f"&show={quote(show)}" if show else "")

    def handle_post(self, request: BaseHTTPRequestHandler) -> None:
        """Call from do_POST for every path. It always sends exactly one response."""
        request.close_connection = True
        try:
            self._check_sender(request)
            if request.path == "/api/answer/open":
                status, answer = 200, self._enter(request)
            else:
                self._check_token(request)
                route = self.routes.get(request.path)
                if route is None:
                    raise Rejected(404, "Not found")
                status, answer = 200, route(_read_json(request))
        except Rejected as e:
            drop_body(request)
            status, answer = e.status, {"result": "rejected", "message": e.message}
        except Exception as e:
            # Only the type and place: the message of an error can quote terminal text.
            tb = e.__traceback__
            while tb.tb_next:
                tb = tb.tb_next
            place = f"{tb.tb_frame.f_code.co_name}:{tb.tb_lineno}"
            log.error("answer request failed: %s in %s", type(e).__name__, place)
            message = f"Bullpen hit an error ({type(e).__name__}). Check the terminal itself."
            status, answer = 500, {"result": "error", "message": message}
        _respond(request, status, answer)

    def is_local(self, request) -> bool:
        """Also check this before serving the page or the office state from this address."""
        hosts = request.headers.get_all("Host", [])
        return request.client_address[0].startswith("127.") and hosts == [self.host]

    def _check_sender(self, request) -> None:
        if not self.is_local(request):
            raise Rejected(403, "Forbidden")
        if not self._from_own_page(request):
            raise Rejected(403, "Forbidden")

    @staticmethod
    def _from_own_page(request) -> bool:
        """For a request whose Host was found to be ours."""
        return (
            _only(request, "Origin") == f"http://{_only(request, 'Host')}"
            and _only(request, "X-Bullpen") == "1"
            and _only(request, "Sec-Fetch-Site") in (None, "same-origin")
        )

    def _token_for(self, request) -> str:
        return self._token

    def _check_token(self, request) -> None:
        token = _only(request, TOKEN_HEADER) or ""
        if not hmac.compare_digest(token.encode("utf-8", "replace"), self._token_for(request).encode()):
            raise Rejected(403, "This page is from an earlier start. " + REOPEN)

    def _enter(self, request) -> dict:
        body = _read_json(request)
        # Before the key is looked at, so that the wrong program does not use it up for the browser.
        if not who.is_browser(request):
            log.warning("a program that is no browser tried to get into the page that can act")
            raise Rejected(403, "Only a browser can open this link. " + REOPEN)
        return self._open(body)

    def _open(self, body: dict) -> dict:
        _check_fields(body, OPEN_FIELDS)
        with self._guard:
            until = self._keys.pop(_name(body, "key"), None)
        if until is None or time.monotonic() > until:
            log.warning("a page tried to get into the answer panel with a used or wrong key")
            raise Rejected(403, "This link was already used or is too old. " + REOPEN)
        return {"result": "ok", "token": self._token}

    def _view(self, body: dict) -> dict:
        _check_fields(body, VIEW_FIELDS)
        return self.service.view(_name(body, "worker"))

    def _reply(self, body: dict) -> dict:
        _check_fields(body, REPLY_FIELDS)
        option, text = body.get("option"), body.get("text")
        if (option is None) == (text is None):
            raise Rejected(400, "Send either an option or a text")
        if option is not None:
            option = _name(body, "option")
        elif not isinstance(text, str):
            raise Rejected(400, "text must be a string")
        return self.service.reply(_name(body, "worker"), _name(body, "fingerprint"), option=option, text=text)


def _only(request, name: str) -> str | None:
    values = request.headers.get_all(name, [])
    if len(values) > 1:
        raise Rejected(400, f"Repeated {name} header")
    return values[0] if values else None


def drop_body(request) -> None:
    """Call before turning a request away. With its body unread, Windows may cut the line before the answer is read."""
    length = request.headers.get("Content-Length", "")
    if getattr(request, "body_was_read", False) or not (length.isascii() and length.isdigit() and len(length) < 10):
        return
    if int(length) > MAX_BODY:
        return
    request.connection.settimeout(BODY_SECONDS)
    try:
        request.rfile.read(int(length))
    except OSError as e:
        log.warning("the body of a request that was turned away did not arrive: %s", type(e).__name__)


def _read_json(request) -> dict:
    kind = (_only(request, "Content-Type") or "").replace(" ", "").lower()
    if kind not in ("application/json", "application/json;charset=utf-8"):
        raise Rejected(415, "The body must be application/json")
    if _only(request, "Transfer-Encoding") is not None:
        raise Rejected(411, "A Content-Length is required")
    length = _only(request, "Content-Length") or ""
    if not (length.isascii() and length.isdigit() and len(length) < 10):
        raise Rejected(411, "A Content-Length is required")
    if int(length) > MAX_BODY:
        raise Rejected(413, "The body is too large")
    request.connection.settimeout(BODY_SECONDS)
    request.body_was_read = True
    try:
        raw = request.rfile.read(int(length))
    except TimeoutError:
        raise Rejected(408, "The body did not arrive in time") from None
    if len(raw) != int(length):
        raise Rejected(400, "The body is incomplete")
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_repeats)
    except (ValueError, RecursionError):
        raise Rejected(400, "The body is not valid JSON") from None
    if not isinstance(body, dict):
        raise Rejected(400, "The body must be a JSON object")
    return body


def _no_repeats(pairs: list) -> dict:
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("repeated key")
    return found


def _check_fields(body: dict, allowed: set[str]) -> None:
    if body.keys() - allowed:
        raise Rejected(400, "Unknown field")


def _name(body: dict, field: str) -> str:
    value = body.get(field)
    if not isinstance(value, str) or not 0 < len(value) <= MAX_NAME:
        raise Rejected(400, f"{field} must be a short string")
    return value


def _respond(request, status: int, answer: dict, more: dict | None = None) -> None:
    body = json.dumps(answer).encode()
    request.send_response(status)
    for name, value in (RESPONSE_HEADERS | (more or {})).items():
        request.send_header(name, value)
    request.send_header("Content-Length", str(len(body)))
    request.send_header("Connection", "close")
    request.end_headers()
    request.wfile.write(body)
