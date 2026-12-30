"""One way to talk to anyone in the office, and an honest no where there is none.

Reach(broadcast, snapshot) takes the manager's Broadcast, so that both know of each other's messages.
  reach(worker)    {worker, name, can, how, why, load}: how says what sending does, why what is in
                   the way if can is false. load is None, or {model, gb} if this Ollama model would
                   have to be loaded first; only send(..., load=True) does that.
  everyone()       reach() of every worker in the office
  models()         names of installed Ollama models that can chat, loaded or not. Loads nothing
  send(worker, text, load=False)
                   starts sending and returns at once, with the same fields as reply(). The same
                   text to the same worker within seconds is not sent again. Raises ValueError, with
                   a message for the user, for a text that cannot be sent.
  reply(receipt)   {receipt, worker, name, to, text, relayed, result, message, reply, replyDone}. to is the
                   name of who really got it: the lead, if relayed. result is one of Broadcast's:
                   sending, sent, queued, skipped or unconfirmed, or ready: the user has to paste it.
                   Raises UnknownReceipt, a KeyError.
  stop(receipt)    True if the message was cancelled before it was sent

worker is an id from the snapshot, or ollama:<model> for an installed model that the user named.
Only a route that carries what the user just typed or clicked may call send. Replies are text by a
model: show them, but never let them reach send.
"""

import json
import logging
import re
import secrets
import subprocess
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import quote

import psutil

from bullpen.answer.console import ConsoleError, _require_allowed
from bullpen.answer.service import MAX_TEXT
from bullpen.far.ids import computer, is_far, is_window
from bullpen.manager.broadcast import (
    ASKING,
    CLOSED,
    FIND_SECONDS,
    MAX_KEPT,
    NO_TEXT,
    NOT_FOUND,
    REPEAT_SECONDS,
    SHARED,
    STOPPED,
    Broadcast,
    _clip,
    is_claude,
)
from bullpen.manager.quoting import MAGIC
from bullpen.redact import clean, mark_unseen, plain_label

from .apps import Apps, NotHanded, is_app
from .pictures import NoPicture, PictureLost, Pictures

log = logging.getLogger("bullpen")

OLLAMA_URL = "http://127.0.0.1:11434"
OPENCODE_NAMES = ("opencode.exe", "opencode-cli.exe")
OPENCODE_SECONDS = 20
POLL_SECONDS = 1.5
OLLAMA_SILENCE = 300
CHAT_SECONDS = 600
MAX_CHAT = 20
PAGE = 200
MAX_PAGES = 10
MAX_READ = 100_000
EXPIRY_MARGIN = 10
RELOAD_NS = 500_000_000

TERMINALS = ("claude", "codex", "codex-pid")
STILL_ANSWERING = "is still answering your last message."
MAX_ASK = 20_000
ASKS = {
    "bash": "run this command",
    "edit": "change this file",
    "read": "read this file",
    "webfetch": "open this address",
    "external_directory": "go into this folder, which is outside its own",
}
OVER = "It no longer waits for this answer."
HALTED = "You stopped it here."
GONE = "This worker is no longer in the office."
HOW = {
    "claude": "Bullpen types it into the Claude Code terminal, once the terminal is ready for a message.",
    "codex": "Bullpen puts it in the message queue of this Codex conversation.",
    "opencode": "Bullpen hands it to OpenCode's background service. If the agent is working, it reads it next.",
    "ollama": "Bullpen chats with the model through Ollama on this PC. It knows only what you told it from here.",
    "comfyui": "Bullpen has ComfyUI make one picture of what you describe, with the workflow that you chose.",
    "app": "Bullpen copies it, in place of what you copied before, and shows the app. You press Ctrl+V and Enter.",
}
# Seen on an AMD chip with three jobs at once: the driver reset it, and the model then failed every request.
BROKEN = (
    " Its graphics chip gave up on it, which happens when too much runs at once. The model fails until it is loaded "
    "again: on that computer, type ollama stop and its name."
)
ALONE = "Left out of what goes to everyone. Name it to the manager, or write to it alone."
NO_WAY = {
    "comfyui": "ComfyUI makes pictures from a workflow. It has no chat, so nobody there can read a message.",
    "claude-desktop": "The Claude desktop app has no way for another program to send a message. Type it there.",
    "copilot": "The Copilot app has no way for another program to send a message. Type it there.",
}


class UnknownReceipt(KeyError):
    """Never sent, forgotten, or from an earlier start of Bullpen."""


class CannotReach(Exception):
    """Nothing was sent, and the text says why."""


class Unsure(Exception):
    """The message may have arrived."""


@dataclass
class Note:
    worker: str
    name: str
    to: str
    text: str
    relayed: bool = False
    broadcast: str | None = None
    receipt: str = field(default_factory=lambda: secrets.token_urlsafe(12))
    at: float = field(default_factory=time.monotonic)
    result: str = "sending"
    message: str = ""
    reply: str | None = None
    done: bool = False
    handle: str | None = None
    # What it asks permission for right now, by id: {id, wants, detail, whole}. The first is shown.
    asks: dict[str, dict] = field(default_factory=dict)
    read_at: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def end(self, message: str = "", reply: str | None = None, result: str | None = None) -> None:
        self.message, self.reply, self.result = message, reply, result or self.result
        self.done = True

    def end_turn(self) -> None:
        self.end("" if self.reply else NO_TEXT, self.reply)

    def shown(self) -> dict:
        names = ("receipt", "worker", "name", "to", "text", "relayed", "result", "message", "reply")
        return {k: getattr(self, k) for k in names} | {
            "replyDone": self.done,
            "ask": next(iter(self.asks.values()), None),
        }


class Reach:
    """snapshot returns the collector's state: the only source of workers.

    Without pictures, a Pictures, and apps, an Apps, nothing goes to ComfyUI and to desktop apps. far has the
    Computers of ids that begin with far:."""

    pictures: Pictures | None
    apps: Apps | None

    def __init__(
        self,
        broadcast: Broadcast,
        snapshot: Callable[[], dict],
        opencode=None,
        ollama=None,
        pictures=None,
        apps=None,
        far=(),
    ):
        self.broadcast, self.snapshot = broadcast, snapshot
        self.opencode, self.ollama = opencode or OpenCode(), ollama or Ollama()
        self.pictures, self.apps = pictures, apps
        self.far = {c.slug: c for c in far}
        self._notes: dict[str, Note] = {}
        self._guard = threading.Lock()

    def reach(self, worker: str) -> dict:
        return self._reach(worker, self._workers())

    def everyone(self) -> list[dict]:
        workers = self._workers()
        with ThreadPoolExecutor(8) as pool:
            return list(pool.map(lambda id: self._reach(id, workers), workers))

    def models(self) -> list[str]:
        try:
            return self.ollama.names()
        except CannotReach as e:
            log.info("no Ollama models to offer: %s", e)
            return []

    def send(self, worker: str, text: str, load: bool = False) -> dict:
        text = _clean(text)
        workers = self._workers()
        found = _find(worker, workers)
        if found is None:
            return self._refuse(worker, "Unknown worker", text, GONE)
        lead = lead_of(found, workers)
        target = lead or found
        if why := self.no_way(found, lead):
            return self._refuse(worker, found["name"], text, why)
        source = _source(target)
        body = _relay(found, text) if lead else text
        note = Note(worker, found["name"], target["name"], body, bool(lead))
        if len(body) > MAX_TEXT:
            raise ValueError(f"The message is longer than {MAX_TEXT} characters.")
        if source in TERMINALS:
            note.broadcast = self.broadcast.send([target["id"]], body)
        with self._guard:
            for earlier in self._notes.values():
                if _repeats(earlier, note):
                    return self._shown(earlier)
            self._notes[note.receipt] = note
            self._forget()
        if source not in TERMINALS:
            routes = {"opencode": self._to_opencode, "ollama": self._to_ollama, "comfyui": self._to_comfyui}
            routes["far"] = lambda note, load: self.elsewhere(note.worker).tell(note, load)
            deliver = routes.get(source, self._to_app)
            threading.Thread(target=self._deliver, args=(deliver, note, load), daemon=True).start()
        return self._shown(note)

    def reply(self, receipt: str) -> dict:
        note = self._known(receipt)
        if note.broadcast or note.done or _source(note.worker) != "opencode" or note.handle is None:
            return self._shown(note)
        with note.lock:
            if not note.done and time.monotonic() - note.read_at > POLL_SECONDS:
                self.opencode.read(note)
                note.read_at = time.monotonic()
        return self._shown(note)

    def stop(self, receipt: str) -> bool:
        note = self._known(receipt)
        return bool(note.broadcast) and self.broadcast.stop(note.broadcast) > 0

    def _workers(self) -> dict[str, dict]:
        return {w["id"]: w for w in self.snapshot()["workers"]}

    def _reach(self, id: str, workers: dict[str, dict]) -> dict:
        worker = _find(id, workers)
        if worker is None:
            return _answer(id, "Unknown worker", GONE)
        lead = lead_of(worker, workers)
        if why := self.no_way(worker, lead):
            return _answer(id, worker["name"], why)
        target = lead or worker
        source = _source(target)
        way = "app" if is_app(target) else "codex" if source == "codex-pid" else source
        load, how = None, self.elsewhere(target["id"]).how(target["id"]) if source == "far" else HOW[way]
        try:
            if source in TERMINALS:
                why = next((a["why"] for a in self.broadcast.audience() if a["id"] == target["id"]), GONE)
            elif source == "opencode":
                self.opencode.look(_session(target["id"]))
            elif source == "comfyui":
                self.pictures.look(_port(target["id"]))
            elif is_app(target):
                self.apps.look(target)
            elif source == "far":
                load = self.elsewhere(target["id"]).look(target["id"])
            else:
                load = self.ollama.look(_model(target["id"]))[1]
        except (CannotReach, NoPicture, NotHanded) as e:
            why = str(e)
        if load:
            why = (
                f"{load['model']} is not loaded. Loading it takes about {load['gb']} GB of memory, first of "
                "all graphics memory, which ComfyUI then has less of. Bullpen loads it only if you say so."
            )
        if lead:
            how = f"Subagents cannot be messaged directly, so its lead, {lead['name']}, is asked to pass it on. {how}"
        return _answer(id, worker["name"], why or "", how, load)

    def no_way(self, worker: dict, lead: dict | None) -> str:
        """Why nothing can ever reach it, as far as that is known without asking its program."""
        if lead is None and self.alone(worker):
            return ""
        if (there := self.elsewhere((lead or worker)["id"])) and not ("parent" in worker and lead is None):
            return there.no_way(lead or worker)
        return no_way(worker, lead)

    def alone(self, worker: dict) -> bool:
        """Whether it only takes what is meant for it: one picture at a time, or what the user pastes."""
        if _source(worker) == "comfyui":
            return self.pictures is not None
        if worker["id"].endswith((":claude-desk", ":opencode-desk")) or (worker.get("door") and not is_window(worker)):
            return True
        return self.apps is not None and is_app(worker)

    def elsewhere(self, id: str):
        """The Computer of an id that belongs to another one, or None."""
        return self.far.get(computer(id)) if is_far(id) else None

    def busy(self, id: str) -> bool:
        """Whether a model is still answering an earlier message from here."""
        there = self.elsewhere(id)
        return there.busy(id) if there else self.ollama.busy(_model(id))

    def halt_picture(self, port: int) -> None:
        if self.pictures is None:
            raise CannotReach(NO_WAY["comfyui"])
        self.pictures.halt(port)

    def _refuse(self, worker: str, name: str, text: str, why: str) -> dict:
        note = Note(worker, name, name, text)
        note.end(why, result="skipped")
        with self._guard:
            self._notes[note.receipt] = note
            self._forget()
        return self._shown(note)

    def _known(self, receipt: str) -> Note:
        with self._guard:
            if receipt not in self._notes:
                raise UnknownReceipt(receipt)
            return self._notes[receipt]

    def _shown(self, note: Note) -> dict:
        if note.broadcast is None:
            return note.shown()
        try:
            (item,) = self.broadcast.status(note.broadcast)["items"]
        except KeyError:
            raise UnknownReceipt(note.receipt) from None
        return note.shown() | {k: item[k] for k in ("result", "message", "reply", "replyDone")}

    def _forget(self) -> None:
        spare = len(self._notes) - MAX_KEPT
        for receipt in list(self._notes)[: max(0, spare)]:
            if self._notes[receipt].broadcast or self._notes[receipt].result != "sending":
                del self._notes[receipt]

    def _deliver(self, deliver: Callable, note: Note, load: bool) -> None:
        try:
            deliver(note, load)
        except (CannotReach, NoPicture, NotHanded) as e:
            note.end(str(e), result="skipped")
        except (Unsure, PictureLost) as e:
            note.end(str(e), note.reply, "sent" if note.result == "sent" else "unconfirmed")
        except Exception as e:  # the thread has no caller; the page shows this result
            log.error("message to %s failed: %s", _source(note.worker), type(e).__name__)
            result = "sent" if note.result == "sent" else "unconfirmed"
            note.end(f"Bullpen hit an error ({type(e).__name__}), so check there yourself.", note.reply, result)

    def _to_opencode(self, note: Note, load: bool) -> None:
        session = _session(note.worker)
        self.opencode.look(session)
        message = self.opencode.post(session, note.text)
        note.result = "queued"
        note.handle = message

    def _to_ollama(self, note: Note, load: bool) -> None:
        self.ollama.chat(note, _model(note.worker), load)

    def _to_comfyui(self, note: Note, load: bool) -> None:
        port = _port(note.worker)
        job = self.pictures.start(port, note.text)
        note.result = "sent"
        note.end(reply=self.pictures.wait(port, job))

    def _to_app(self, note: Note, load: bool) -> None:
        worker = self._workers().get(note.worker)
        if worker is None:
            raise CannotReach(GONE)
        note.end(self.apps.hand(worker, note.text), result="ready")


class OpenCode:
    """Sessions of OpenCode 2, through `opencode api`, its own command for its background service.

    That command signs itself in, so Bullpen never sees the password of the service. A session that
    another OpenCode server runs is out of reach: the service would answer in it as well, unseen by
    the user. run and processes are replaceable for tests.
    """

    def __init__(self, run: Callable = subprocess.run, processes: Callable | None = None):
        self.run, self.processes = run, processes or opencode_processes

    def look(self, session: str) -> None:
        exe = self._service()
        with ThreadPoolExecutor(3) as pool:
            info, asks, forms = pool.map(
                lambda part: self._ask(exe, "GET", _path(session, part)), ("", "/permission", "/form")
            )
        if info.get("parentID"):
            raise CannotReach("This is a subagent of another OpenCode session. Message that session instead.")
        if asks or forms:
            raise CannotReach(ASKING)

    def halt(self, session: str) -> None:
        done = self._call([self._service(), "api", "POST", _path(session, "/interrupt")])
        if done.returncode or '"_tag"' in done.stdout:
            raise CannotReach("OpenCode did not take that. Stop it in its window.")

    def asks(self, session: str) -> list[dict]:
        """What it wants the user's permission for now."""
        found = self._ask(self._service(), "GET", _path(session, "/permission"))
        return [as_ask(str(a["id"]), str(a["action"]), _asked(a)) for a in found]

    def allow(self, session: str, ask: str, yes: bool) -> None:
        """Passes on what the user pressed. Raises CannotReach if it no longer asks exactly that."""
        known = next((a for a in self.asks(session) if a["id"] == ask), None)
        if not known or (yes and not known["whole"]):
            raise CannotReach(OVER)
        body = json.dumps({"decision": "once" if yes else "reject"})
        path = _path(session, f"/permission/{quote(ask, safe='')}/reply")
        done = self._call([self._service(), "api", "POST", path, "--data", body])
        if done.returncode or '"_tag"' in done.stdout:
            raise CannotReach(OVER)

    def post(self, session: str, text: str) -> str:
        """The id of the message. Queued, so that the turn which answers it is its own."""
        body = json.dumps({"text": text, "delivery": "queue"}, ensure_ascii=False)
        exe = self._service()
        try:
            return self._ask(exe, "POST", _path(session, "/prompt"), body)["id"]
        except (Unsure, KeyError, TypeError):
            raise Unsure("OpenCode did not confirm the message. Check there before you send it again.") from None

    def read(self, note: Note) -> None:
        session = _session(note.worker)
        try:
            exe = self._service()
            if note.handle in [m["id"] for m in self._ask(exe, "GET", _path(session, "/inbox"))]:
                note.result, note.message = "queued", "Queued. OpenCode reads it when its current turn ends."
                return
            after = self._after(exe, session, note.handle)
        except SessionGone:
            return note.end(CLOSED, note.reply)
        except (CannotReach, Unsure) as e:
            note.message = f"Bullpen cannot see the reply right now. {e}"
            return
        if after is not None:
            note.result, note.message = "sent", ""
            _opencode_reply(note, after)
        elif time.monotonic() - note.at > FIND_SECONDS:
            note.end(NOT_FOUND, note.reply)

    def _after(self, exe: str, session: str, message: str) -> list[dict] | None:
        """What came after this message, oldest first, or None if it is not there."""
        found, page = [], "order=desc"
        for _ in range(MAX_PAGES):
            answer = self._fetch(exe, "GET", _path(session, f"/message?limit={PAGE}&{page}"))
            for entry in answer["data"]:
                if entry["id"] == message:
                    return found[::-1]
                found.append(entry)
            following = answer.get("cursor", {}).get("next")
            if len(answer["data"]) < PAGE or not following:
                return None
            page = f"cursor={quote(following, safe='')}"
        return None

    def _service(self) -> str:
        found = self.processes()
        services = [p for p in found if {"serve", "--service"} <= set(p["cmdline"])]
        if not services:
            raise CannotReach(
                "OpenCode takes messages from outside only through its background service, and that is not running."
            )
        if any("--standalone" in p["cmdline"] or "serve" in p["cmdline"] for p in found if p not in services):
            raise CannotReach(
                "A second OpenCode server is running, and Bullpen cannot tell which one has this session."
            )
        if len(services) > 1:
            raise CannotReach("More than one OpenCode service is running, so Bullpen cannot tell which one to use.")
        try:
            _require_allowed(services[0]["pid"])
        except ConsoleError:
            raise CannotReach("OpenCode is not on the list Bullpen may touch.") from None
        # `api` starts a service if it finds none, for example because this one belongs to other settings.
        status = self._call([services[0]["exe"], "service", "status"])
        if not re.match(r"https?://(127\.0\.0\.1|localhost|\[::1\]):\d+\s*$", status.stdout):
            raise CannotReach("OpenCode's background service does not answer.")
        return services[0]["exe"]

    def _ask(self, exe: str, method: str, path: str, body: str | None = None):
        return self._fetch(exe, method, path, body)["data"]

    def _fetch(self, exe: str, method: str, path: str, body: str | None = None) -> dict:
        done = self._call([exe, "api", method, path, *(("--data", body) if body else ())])
        try:
            answer = json.loads(done.stdout)
        except ValueError:
            answer = {}
        if not isinstance(answer, dict):
            answer = {}
        if answer.get("_tag") == "SessionNotFoundError":
            raise SessionGone("OpenCode's background service does not know this session.")
        if done.returncode or "data" not in answer:
            raise (Unsure if body else CannotReach)("OpenCode answered in a way that Bullpen does not understand.")
        return answer

    def _call(self, command: list[str]) -> subprocess.CompletedProcess:
        try:
            return self.run(
                command,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=OPENCODE_SECONDS,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise (Unsure if "--data" in command else CannotReach)("OpenCode did not answer in time.") from None
        except OSError as e:
            raise CannotReach(f"Bullpen could not start OpenCode's own command ({type(e).__name__}).") from None


class SessionGone(CannotReach):
    pass


class Ollama:
    """Chats with a model through Ollama's local API. Keeps the chat, because Ollama does not."""

    def __init__(self, url: str = OLLAMA_URL):
        self.url = url
        # Without this, a proxy from the environment would get to read the chat.
        self._open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
        self._chats: dict[str, list[dict]] = {}
        self._busy: set[str] = set()
        self._halted: set[str] = set()
        self._guard = threading.Lock()

    def names(self) -> list[str]:
        return [m["name"] for m in self._get("/api/tags")["models"] if not _refusal(m)]

    def look(self, name: str) -> tuple[dict | None, dict | None]:
        """The loaded model, or what loading it would take."""
        installed = self._get("/api/tags")["models"]
        model = _named(installed, name)
        if not name:
            names = ", ".join(m["name"] for m in installed) or "none"
            raise CannotReach(f"No model is loaded. Name the one to load. Installed: {names}.")
        if model is None:
            raise CannotReach(f"Ollama has no model called {name}.")
        if why := _refusal(model):
            raise CannotReach(why)
        loaded = _named(self._get("/api/ps")["models"], name)
        if loaded and _seconds_left(loaded) > EXPIRY_MARGIN:
            if "context_length" not in loaded:
                raise CannotReach("This Ollama is too old for Bullpen. Update it first.")
            return loaded, None
        return None, {"model": model["name"], "gb": round(model["size"] / 2**30, 1)}

    def busy(self, name: str) -> bool:
        with self._guard:
            return name in self._busy

    def halt(self, name: str) -> bool:
        """Ends the answer that is coming. Ollama stops writing once nobody listens."""
        with self._guard:
            if name in self._busy:
                self._halted.add(name)
            return name in self._busy

    def chat(self, note: Note, name: str, load: bool) -> None:
        loaded, needed = self.look(name)
        if needed and not load:
            raise CannotReach(
                f"{needed['model']} is not loaded, and loading takes about {needed['gb']} GB. "
                "Bullpen loads it only if you say so."
            )
        key = (loaded or {"name": (needed or {}).get("model")})["name"]
        with self._guard:
            if key in self._busy:
                raise CannotReach(f"{key} {STILL_ANSWERING}")
            self._busy.add(key)
        try:
            self._chat(note, key, loaded)
        finally:
            with self._guard:
                self._busy.remove(key)
                self._halted.discard(key)

    def _chat(self, note: Note, name: str, loaded: dict | None) -> None:
        mine = {"role": "user", "content": note.text}
        body = {"model": name, "messages": [*self._chats.get(name, []), mine]}
        if loaded:
            # Ollama silently loads the model a second time for any other context length.
            body["options"] = {"num_ctx": loaded["context_length"]}
            note.message = f"Waiting for {name} to start."
        else:
            note.message = f"Loading {name}, as you asked. It stays in memory until Ollama unloads it."
        parts, size, last, deadline = [], 0, {}, time.monotonic() + CHAT_SECONDS
        request = urllib.request.Request(
            f"{self.url}/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"}
        )
        try:
            with self._open(request, timeout=OLLAMA_SILENCE) as answer:
                note.result = "sent"
                for line in answer:
                    if name in self._halted:
                        return note.end(HALTED, note.reply)
                    last = json.loads(line)
                    if "error" in last:
                        said = _clip(str(last["error"]))
                        raise Unsure(f"Ollama reported an error: {said}{BROKEN if 'Compute error' in said else ''}")
                    part = last["message"].get("content", "")
                    parts.append(part)
                    size += len(part)
                    if part:
                        note.reply, note.message = _clip("".join(parts)), ""
                    if last["done"] or size > MAX_READ or time.monotonic() > deadline:
                        break
        except urllib.error.HTTPError as e:
            with e:
                raise CannotReach(f"Ollama refused the message: {_ollama_error(e)}") from None
        except (OSError, ValueError):
            raise Unsure("Ollama stopped answering.") from None
        if not last.get("done"):
            cut = size > MAX_READ or time.monotonic() > deadline
            raise Unsure(
                "Bullpen cut this answer off, because it was too long." if cut else "Ollama stopped answering."
            )
        text = "".join(parts).strip()
        if text:
            chat = [*self._chats.get(name, []), mine, {"role": "assistant", "content": text}]
            self._chats[name] = chat[-MAX_CHAT:]
        again = loaded and last.get("load_duration", 0) > RELOAD_NS
        note.reply = _clip(text) or None
        note.end(f"Ollama had to load {name} again for this." if again else "" if text else NO_TEXT, note.reply)

    def _get(self, path: str) -> dict:
        try:
            with self._open(f"{self.url}{path}", timeout=5) as answer:
                return json.load(answer)
        except (OSError, ValueError):
            raise CannotReach("Ollama does not answer. Is it running?") from None


def opencode_processes() -> list[dict]:
    found = []
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() in OPENCODE_NAMES:
            try:
                found.append({"pid": p.pid, "exe": p.exe(), "cmdline": p.cmdline()[1:]})
            except psutil.NoSuchProcess:
                continue
            except psutil.AccessDenied:
                raise CannotReach("Windows does not let Bullpen see which OpenCode this is.") from None
    return found


def as_ask(id: str, what: str, asked: str) -> dict:
    """A question for permission as the chat shows it. Nobody can agree to what they cannot see."""
    detail = mark_unseen(asked)
    whole = 0 < len(asked) <= MAX_ASK and detail == asked and bool(asked.strip())
    wants = f"It wants to {ASKS.get(what, f'use {clean(what)[:60]}')}"
    return {"id": id, "wants": wants, "detail": detail[:MAX_ASK], "whole": whole}


def _asked(ask: dict) -> str:
    more = ask.get("metadata") or {}
    return str(more.get("command") or "\n".join([*map(str, ask.get("resources") or []), str(more.get("diff") or "")]))


def _opencode_reply(note: Note, after: list[dict]) -> None:
    for entry in after:
        kind = entry["type"]
        if kind == "user":
            return note.end(SHARED)
        if kind == "idle":
            return note.end(STOPPED) if entry.get("outcome") == "interrupted" else note.end_turn()
        if kind != "assistant":
            continue
        if error := entry.get("error"):
            if error["type"] == "aborted":
                return note.end(STOPPED)
            return note.end(f"OpenCode reported an error: {_clip(error['message'])}")
        text = "\n\n".join(c["text"] for c in entry["content"] if c["type"] == "text").strip()
        note.reply = _clip(text) or note.reply
        if entry.get("finish") == "stop":
            return note.end_turn()


def _answer(id: str, name: str, why: str, how: str | None = None, load: dict | None = None) -> dict:
    return {"worker": id, "name": name, "can": not why, "how": how, "why": why, "load": load}


def _find(id: str, workers: dict[str, dict]) -> dict | None:
    if id not in workers and id.startswith("ollama:"):
        return {"id": id, "kind": "ollama", "name": _model(id)}
    return workers.get(id)


def _source(worker: dict | str) -> str:
    id = worker if isinstance(worker, str) else worker["id"]
    # A window of Claude Code is one wherever it stands. Whether it has a door is for no_way to say.
    return "claude" if is_claude(id) else id.partition(":")[0]


def _session(id: str) -> str:
    return id.partition(":")[2]


_model = _session


def _port(id: str) -> int:
    return int(id.partition(":")[2])


def _path(session: str, part: str) -> str:
    return f"/api/session/{quote(session, safe='')}{part}"


def lead_of(worker: dict, workers: dict[str, dict]) -> dict | None:
    """The main session above a subagent, which may be some levels up."""
    lead, seen = worker, set()
    while lead and "parent" in lead and lead["id"] not in seen:
        seen.add(lead["id"])
        lead = workers.get(lead["parent"])
    return lead if lead and lead is not worker and "parent" not in lead else None


def no_way(worker: dict, lead: dict | None) -> str:
    if "parent" in worker and lead is None:
        if worker["parent"] == "manager":
            return "You released this helper. Write to it in its own chat."
        return "Subagents cannot be messaged directly, and the lead of this one has left the office."
    source = _source(lead or worker)
    if source in TERMINALS or source == "ollama":
        return ""
    if source == "opencode":
        return "" if _session((lead or worker)["id"]) else "OpenCode has no session yet. Start one there first."
    return NO_WAY.get((lead or worker)["kind"], f"{worker['name']} has no safe way for Bullpen to send it a message.")


def label(worker: dict) -> str:
    return f'"{MAGIC.sub("ultra ", plain_label(worker["name"]))}"'


def _relay(worker: dict, text: str) -> str:
    return f"The user has a message for your subagent named {label(worker)}. Please pass it on if you can: {text}"


def _repeats(earlier: Note, note: Note) -> bool:
    if (earlier.worker, earlier.text) != (note.worker, note.text):
        return False
    if note.broadcast:
        return earlier.broadcast == note.broadcast
    recent = time.monotonic() - earlier.at < REPEAT_SECONDS
    return earlier.result == "sending" or (recent and earlier.result != "skipped")


def _clean(text: str) -> str:
    # AnswerService refuses to type a tab.
    text = text.replace("\r\n", "\n").replace("\t", "    ").strip()
    if not text:
        raise ValueError("There is no message to send.")
    if len(text) > MAX_TEXT:
        raise ValueError(f"The message is longer than {MAX_TEXT} characters.")
    if any(c != "\n" and unicodedata.category(c) in ("Cc", "Cs") for c in text):
        raise ValueError("The message contains characters that cannot be sent.")
    return text


def _named(models: list[dict], name: str) -> dict | None:
    wanted = (name, f"{name}:latest")
    return next((m for m in models if m["name"] in wanted), None)


def _refusal(model: dict) -> str:
    if model.get("remote_host") or model.get("remote_model"):
        return "This model runs on a server on the internet, not on this PC, so Bullpen leaves it alone."
    return "" if "completion" in model.get("capabilities", ["completion"]) else "This model cannot chat."


def _seconds_left(model: dict) -> float:
    return (datetime.fromisoformat(model["expires_at"]) - datetime.now(UTC)).total_seconds()


def _ollama_error(error: urllib.error.HTTPError) -> str:
    try:
        return _clip(str(json.load(error)["error"]))
    except (ValueError, KeyError, TypeError):
        return f"error {error.code}"
