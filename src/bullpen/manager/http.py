"""The POST endpoints of the loudspeaker and the manager, next to those of the answer panel.

OfficeApi is an AnswerApi with more routes, so the page has one token and one set of checks.
Every answer has a result: ok, or rejected or error with a message for the user.

  POST /api/loudspeaker/audience  {}                  -> {agents: [{id, name, kind, state, can, why}]}
  POST /api/loudspeaker/send      {ids, text}         -> {id}; ids null is everyone
  POST /api/loudspeaker/status    {id}                -> {id, text, items}
  POST /api/manager/say           {text, about}       -> what Manager.say returns; about, the id of an
                                                         agent, may be null or left out
  POST /api/manager/summary, /again, /status, /stop, /reset  {}  -> what that method of Manager returns
"""

from collections.abc import Callable
from functools import partial

from bullpen.answer.http import AnswerApi, Rejected, _check_fields, _name
from bullpen.answer.service import MAX_TEXT, AnswerService

from .broadcast import MAX_AGENTS, Broadcast, UnknownBroadcast
from .manager import Manager, Refused


class OfficeApi(AnswerApi):
    def __init__(self, service: AnswerService, host: str, broadcast: Broadcast, manager: Manager):
        super().__init__(service, host)
        self.broadcast, self.manager = broadcast, manager
        self.routes |= {
            "/api/loudspeaker/audience": self._audience,
            "/api/loudspeaker/send": self._send,
            "/api/loudspeaker/status": self._status,
            "/api/manager/say": self._say,
        } | {
            f"/api/manager/{act}": partial(self._manage, act) for act in ("summary", "again", "status", "stop", "reset")
        }

    def _audience(self, body: dict) -> dict:
        _check_fields(body, set())
        return _ok(agents=self.broadcast.audience())

    def _send(self, body: dict) -> dict:
        _check_fields(body, {"ids", "text"})
        ids, text = _ids(body), _text(body)
        try:
            broadcast = self.broadcast.send(ids, text)
        except ValueError as e:
            raise Rejected(400, str(e)) from e
        self.manager.include(broadcast)
        return _ok(id=broadcast)

    def _status(self, body: dict) -> dict:
        _check_fields(body, {"id"})
        id = _name(body, "id")
        try:
            return _ok(id=id, **self.broadcast.status(id))
        except UnknownBroadcast:
            raise Rejected(404, "Bullpen no longer has this message.") from None

    def _say(self, body: dict) -> dict:
        _check_fields(body, {"text", "about"})
        about = _name(body, "about") if body.get("about") is not None else None
        return _ok(**_unless_refused(self.manager.say, _text(body), about))

    def _manage(self, act: str, body: dict) -> dict:
        _check_fields(body, set())
        return _ok(**_unless_refused(getattr(self.manager, act)))


def _ok(**answer) -> dict:
    return {"result": "ok"} | answer


def _unless_refused(act: Callable[..., dict], *args) -> dict:
    try:
        return act(*args)
    except Refused as e:
        raise Rejected(409, str(e)) from e


def _text(body: dict) -> str:
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise Rejected(400, "Type a message first.")
    if len(text) > MAX_TEXT:
        raise Rejected(400, f"The message is longer than {MAX_TEXT} characters.")
    return text


def _ids(body: dict) -> list[str] | None:
    if "ids" not in body:
        raise Rejected(400, "Say who should hear this.")
    ids = body["ids"]
    if ids is None:
        return None
    if not isinstance(ids, list) or not 0 < len(ids) <= MAX_AGENTS:
        raise Rejected(400, f"Pick between 1 and {MAX_AGENTS} agents.")
    if len({_name({"id": id}, "id") for id in ids}) != len(ids):
        raise Rejected(400, "An agent is in the list twice.")
    return ids
