"""The POST endpoints of the local AIs and the table talk. They go into the routes of an OfficeApi, which checks the
sender and the token of every request before it gets here.

  /api/locals/view   {}                 -> {computers: [{name, trouble, models}], chats, projects, lengths, broken}
  /api/locals/look   {model}            -> {role, about, before, chats}, see Chip.before. Loads nothing
  /api/locals/role   {model, name, character, good_at}
  /api/locals/new    {model}
  /api/locals/chat   {chat, have}       -> a conversation, see Chats.open
  /api/locals/say    {chat, text, think, length, files, project, load, have}
  /api/locals/stop, /api/locals/forget  {chat}
  /api/table/people  {}                 -> who can sit there, and earlier talks
  /api/table/plan    {ids, rounds, minutes, chair}
  /api/table/start   {ids, topic, rounds, minutes, chair, key}
  /api/table/status  {have}             -> {table}
  /api/table/say {text}, /call {id}, /pause, /go, /skip, /again {}, /end {sum}, /more {minutes, rounds}
  /api/table/read    {id}               -> an earlier talk
"""

from bullpen.answer.http import Rejected, _check_fields, _name
from bullpen.council_members import NoAnswer
from bullpen.manager.http import _ok
from bullpen.manager.manager import Refused

from .chats import LENGTHS, MOST_EACH, Chats
from .chip import Chips, gb
from .roles import Roles, shown
from .table import LENGTHS as MINUTES
from .table import ROUNDS, Table


def _whole(body: dict, field: str, default: int = 0) -> int:
    value = body.get(field, default)
    if type(value) is not int or value < 0:
        raise Rejected(400, f"{field} must be a number")
    return value


def _words(body: dict, field: str) -> str:
    value = body.get(field, "")
    if not isinstance(value, str):
        raise Rejected(400, f"{field} must be a text")
    return value


def _yes(body: dict, field: str, default: bool = False) -> bool:
    value = body.get(field, default)
    if type(value) is not bool:
        raise Rejected(400, f"{field} must be true or false")
    return value


def _names(value, field: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) and len(v) <= 300 for v in value):
        raise Rejected(400, f"{field} must be a list of names")
    return value


def _maybe(body: dict, field: str) -> str | None:
    return _name(body, field) if body.get(field) is not None else None


def computers(chips: Chips, roles: Roles) -> list[dict]:
    """Every local model on every computer, loaded or not. One computer that is off does not hide the other."""
    found = []
    for chip in chips.all():
        models, trouble = [], ""
        try:
            loaded = {m["name"] for m in chip.loaded()}
            for m in chip.installed():
                id = chip.prefix + m["name"]
                role = roles.of(id)
                models.append(
                    {"id": id, "model": m["name"], "gb": gb(m["size"]), "loaded": m["name"] in loaded}
                    | {"name": role["name"], "role": shown(role)}
                )
        except NoAnswer as e:
            trouble = str(e)
        found.append({"name": chip.name, "trouble": trouble, "models": models})
    return found


def routes(chips: Chips, roles: Roles, chats: Chats, table: Table) -> dict:
    def view(body: dict) -> dict:
        places = sorted({p.name for p in chats.places()})
        return {"computers": computers(chips, roles), "chats": chats.list(), "projects": places} | {
            "lengths": list(LENGTHS),
            "broken": chats.broken,
            "most": MOST_EACH,
        }

    def look(body: dict) -> dict:
        id = _name(body, "model")
        chip, model = chips.find(id)
        seen = {"role": roles.of(id), "computer": chip.name, "chats": chats.list(id)}
        return seen | {"about": chip.about(model), "before": chip.before(model)}

    def role(body: dict) -> dict:
        id = _name(body, "model")
        chips.find(id)
        written = roles.write(id, {part: _words(body, part) for part in ("name", "character", "good_at")})
        return {"role": written}

    def say(body: dict) -> dict:
        files, load = body.get("files", []), body.get("load")
        good = isinstance(files, list) and all(
            isinstance(f, dict) and f.keys() == {"name", "text"} and all(isinstance(v, str) for v in f.values())
            for f in files
        )
        if not good:
            raise Rejected(400, "files must each have a name and a text")
        if load is not None:
            if not isinstance(load, dict) or load.keys() != {"model", "goes"} or not isinstance(load["model"], str):
                raise Rejected(400, "load must name the model and those that go")
            _names(load["goes"], "goes")
        length, project = _words(body, "length") or "normal", _maybe(body, "project")
        more = {"files": files, "project": project, "load": load, "have": _whole(body, "have")}
        return chats.say(_name(body, "chat"), _words(body, "text"), _yes(body, "think"), length, **more)

    def people(body: dict) -> dict:
        return table.people() | {"rounds": list(ROUNDS), "minutes": list(MINUTES), "past": table.past()}

    def wish(body: dict) -> tuple:
        ids = _names(body.get("ids"), "ids")
        return ids, _whole(body, "rounds"), _whole(body, "minutes"), _maybe(body, "chair")

    def start(body: dict) -> dict:
        ids, rounds, minutes, chair = wish(body)
        return {"table": table.start(ids, _words(body, "topic"), rounds, minutes, chair, _name(body, "key"))}

    def now(act):
        return lambda body: {"table": act(body)}

    paths = {
        "locals/view": (set(), view),
        "locals/look": ({"model"}, look),
        "locals/role": ({"model", "name", "character", "good_at"}, role),
        "locals/new": ({"model"}, lambda b: chats.new(_name(b, "model"))),
        "locals/chat": ({"chat", "have"}, lambda b: chats.open(_name(b, "chat"), _whole(b, "have"))),
        "locals/say": ({"chat", "text", "think", "length", "files", "project", "load", "have"}, say),
        "locals/stop": ({"chat"}, lambda b: chats.stop(_name(b, "chat"))),
        "locals/forget": ({"chat"}, lambda b: chats.forget(_name(b, "chat"))),
        "table/people": (set(), people),
        "table/plan": ({"ids", "rounds", "minutes", "chair"}, lambda b: table.plan(*wish(b))),
        "table/start": ({"ids", "topic", "rounds", "minutes", "chair", "key"}, start),
        "table/status": ({"have"}, now(lambda b: table.status(_whole(b, "have")))),
        "table/say": ({"text"}, now(lambda b: table.say(_words(b, "text")))),
        "table/call": ({"id"}, now(lambda b: table.call(_name(b, "id")))),
        "table/pause": (set(), now(lambda b: table.pause())),
        "table/go": (set(), now(lambda b: table.go())),
        "table/skip": (set(), now(lambda b: table.skip())),
        "table/again": (set(), now(lambda b: table.again())),
        "table/end": ({"sum"}, now(lambda b: table.end(_yes(b, "sum", True)))),
        "table/more": (
            {"minutes", "rounds"},
            now(lambda b: table.more(_whole(b, "minutes"), _whole(b, "rounds"))),
        ),
        "table/read": ({"id"}, lambda b: {"table": table.read(_name(b, "id"))}),
    }

    def guarded(fields: set[str], act):
        def run(body: dict) -> dict:
            _check_fields(body, fields)
            try:
                return _ok(**act(body))
            except (Refused, NoAnswer) as e:
                raise Rejected(409, str(e)) from e

        return run

    return {f"/api/{path}": guarded(fields, act) for path, (fields, act) in paths.items()}
