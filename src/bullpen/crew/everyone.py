"""One list of everybody, one way to tell them something, and a place where messages wait for busy agents.

The loudspeaker and the manager both send through Post, so "everyone" is the same for both: every worker in
the office. Post(broadcast, reach) has the methods of Broadcast, for workers of any kind:
  audience()       [{id, name, kind, state, can, why, later, lead}] for everybody. later says why the message
                   would wait first, or is empty. lead is the name of the one who passes it on, or None.
  send(ids, text, load=())
                   starts sending and returns the id of this message at once. ids None is everybody of that
                   moment. load holds the ids of models that may be loaded for it. Raises ValueError, with a
                   message for the user.
  status(id)       {text, items: [{id, name, result, message, reply, replyDone, cancel, until}]}
  stop(id)         cancels what is not sent yet, and returns for how many
  part(id, worker) an id for the message to one worker alone. status and stop take it too
  waiting()        [{cancel, id, name, text, message, since, until}], every message that waits, oldest first
  close()          drops what waits and refuses new messages. Call it when Bullpen closes
status, stop and part raise UnknownBroadcast, a KeyError, for an id that is not known (any more).

result is one of Broadcast's, or ready: the user has to paste it, or waiting: the agent is busy, and Bullpen
keeps the message until it is free.
Then message says why, cancel is what stop takes, and until is the time in ms when Bullpen gives up. Just before
such a message goes out everything is looked up and checked again, by the same code as for any other message.
Messages wait in memory only.

A message for a chudling goes to its lead, with a sentence that names the chudling. If the lead gets the same
message itself, both are one text, so that a lead with ten chudlings is not told eleven times.

Only a route that carries what the user just typed or clicked may call send. The one exception is mail/office.py,
which sends a fixed line, and only while the user has switched that on.
"""

import logging
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime

from bullpen.answer.service import CHANGED, CONSOLE_MESSAGES, MAX_TEXT, STILL_SENDING, untypeable
from bullpen.clock import time_of_day
from bullpen.far.ids import inner
from bullpen.manager.broadcast import (
    ASKING,
    CANCELLED,
    GONE_SECONDS,
    MAX_AGENTS,
    MAX_CLAUDE_TEXT,
    MAX_KEPT,
    REPEAT_SECONDS,
    TOO_LONG,
    WORKING,
    Broadcast,
    UnknownBroadcast,
    is_claude,
)
from bullpen.manager.stop_words import steady
from bullpen.one_desk import door

from .pictures import MAKING
from .reach import (
    ALONE,
    GONE,
    STILL_ANSWERING,
    TERMINALS,
    Reach,
    _clean,
    _find,
    _relay,
    _source,
    label,
    lead_of,
)

log = logging.getLogger("bullpen")

WAIT_MINUTES = 30
ROUND_SECONDS = 2.0
# A turn can be over while the agent still counts as working, because something it started runs on.
LOOK_ANYWAY_SECONDS = 10.0
POLL_SECONDS = 0.1
OTHERS_SECONDS = 10.0
CLOSE_SECONDS = 15.0

BUSY = {
    MAKING,
    WORKING,
    STILL_SENDING,
    CHANGED,
    *(CONSOLE_MESSAGES[code] for code in ("unstable", "busy", "changed", "typing")),
}
NOT_READ = "Its tool could not be read just now."
SAME = "It got the same message a moment ago, so it was not sent again."
ALREADY = "The same message is already waiting for it."
EXPIRED = f"It was not free within {WAIT_MINUTES} minutes, so Bullpen gave up."
LEFT = "It left the office or began another conversation before it was free."
LEFT_CHUDLING = "This subagent was finished before its lead could be told."
CLOSING = "Bullpen was closed before this agent was free."
NO_ROOM = "The message is too long to add which subagent it is for. Shorten it."

HELD, SENDING, OUT = "held", "sending", "out"


@dataclass
class Part:
    """What one worker gets of a message."""

    id: str
    name: str
    lead: str | None = None
    result: str = "sending"
    message: str = ""
    reply: str | None = None
    done: bool = False
    cancelled: bool = False
    ask: dict | None = None

    def end(self, result: str, message: str) -> None:
        self.result, self.message, self.done = result, message, True


@dataclass
class Errand:
    """One text for one that can really be told: a main session or a model."""

    target: str
    text: str
    parts: list[Part]
    load: bool = False
    phase: str = SENDING
    inner: str | None = None
    why: str = ""
    began: bool = False
    since: int = 0
    until: int = 0
    deadline: float | None = None
    gone_since: float | None = None
    looked: float = 0.0

    def open(self) -> list[Part]:
        return [p for p in self.parts if not p.done]

    def end(self, result: str, message: str) -> None:
        for part in self.open():
            part.end(result, message)
        self.phase = OUT


@dataclass
class Message:
    text: str
    ids: frozenset[str] | None
    parts: list[Part]
    errands: list[Errand]
    at: float = field(default_factory=time.monotonic)
    when: int = field(default_factory=lambda: int(time.time() * 1000))

    def repeats(self, ids: frozenset[str] | None, text: str) -> bool:
        if (self.ids, self.text) != (ids, text):
            return False
        if any(e.phase != OUT for e in self.errands):
            return True
        return time.monotonic() - self.at < REPEAT_SECONDS and any(p.result != "skipped" for p in self.parts)


def through(note: dict) -> str:
    return f"{note['name']}, relayed to its lead {note['to']}" if note["relayed"] else note["name"]


def everybody(workers: dict[str, dict]) -> list[str]:
    """Who "everyone" is, for the loudspeaker and for the manager."""
    # A model that is not loaded, on a computer that shows all it has, is nobody who could hear it.
    return [id for id, w in workers.items() if not (inner(id) != id and w["kind"] == "ollama" and w["state"] == "idle")]


class Post:
    def __init__(self, broadcast: Broadcast, reach: Reach):
        self.broadcast, self.reach = broadcast, reach
        self._sent: dict[str, Message] = {}
        self._held: list[Errand] = []
        self._guard = threading.RLock()
        self._wake = threading.Event()
        self._courier: threading.Thread | None = None
        self._under_way: set[threading.Thread] = set()
        self._closed = False
        self._looking = threading.Lock()
        self._others: dict[str, tuple[float, dict]] = {}

    # Who is there -------------------------------------------------------------------------------------

    def audience(self) -> list[dict]:
        workers = self._workers()
        terminals = {a["id"]: a["why"] for a in self.broadcast.audience()}
        leads = {id: lead_of(w, workers) for id, w in workers.items()}
        targets = {id: (leads[id] or w)["id"] for id, w in workers.items() if not self._shut(w, leads[id])}
        others = self._look_at_others({t for t in targets.values() if _source(t) not in TERMINALS})
        seen = []
        for id, w in workers.items():
            lead, later = leads[id], ""
            if why := self._shut(w, lead):
                pass
            elif _source(targets[id]) in TERMINALS:
                why = terminals.get(targets[id], GONE)
            else:
                why = others[targets[id]]
            if why in BUSY:
                why, later = "", _waits(why)
            named = {k: w[k] for k in ("id", "name", "kind", "state")}
            seen.append(named | {"can": not why, "why": why, "later": later, "lead": lead["name"] if lead else None})
        return seen

    def _shut(self, worker: dict, lead: dict | None) -> str:
        """Why it does not hear what goes to everyone, whatever its program says."""
        return ALONE if lead is None and self.reach.alone(worker) else self.reach.no_way(worker, lead)

    def _look_at_others(self, ids: set[str]) -> dict[str, str]:
        """Asking OpenCode starts its own command several times, so one look has to last a while."""
        with self._looking:
            now = time.monotonic()
            self._others = {id: s for id, s in self._others.items() if id in ids and now - s[0] < OTHERS_SECONDS}
            new = [id for id in ids if id not in self._others]
            with ThreadPoolExecutor(8) as pool:
                found = list(pool.map(self.reach.reach, new))
            self._others |= {id: (time.monotonic(), f["why"]) for id, f in zip(new, found, strict=True)}
            return {id: why for id, (_, why) in self._others.items()}

    # Sending ------------------------------------------------------------------------------------------

    def send(self, ids: list[str] | None, text: str, load=()) -> str:
        """A repeat within seconds, or while the first one still waits, sends nothing and returns the first id."""
        text = _clean(text)
        wanted = None if ids is None else frozenset(ids)
        if wanted is not None and not 0 < len(wanted) <= MAX_AGENTS:
            raise ValueError(f"Pick between 1 and {MAX_AGENTS} agents.")
        workers = self._workers()
        if ids is None and not (ids := everybody(workers)):
            raise ValueError("There is nobody in the office to tell.")
        parts, errands = self._errands(dict.fromkeys(ids), text, workers, load, wanted is None)
        with self._guard:
            if self._closed:
                raise ValueError("Bullpen is closing, so nothing was sent.")
            for id, earlier in self._sent.items():
                if earlier.repeats(wanted, text):
                    return id
            for errand in errands:
                self._leave_out_what_waits_already(errand)
            message = secrets.token_urlsafe(12)
            self._sent[message] = Message(text, wanted, parts, errands)
            self._forget()
            for errand in errands:
                if not errand.open():
                    errand.phase = OUT
                elif any(h.target == errand.target for h in self._held):
                    self._hold(errand, WORKING)  # whoever came first goes first
                else:
                    self._start(errand)
        return message

    def _errands(
        self, ids, text: str, workers: dict[str, dict], load, everyone: bool
    ) -> tuple[list[Part], list[Errand]]:
        parts, errands = [], {}
        for id in ids:
            worker = _find(id, workers)
            lead = lead_of(worker, workers) if worker else None
            part = Part(id, worker["name"] if worker else "Unknown worker", lead["name"] if lead else None)
            parts.append(part)
            target = lead or worker
            shut = self._shut if everyone else self.reach.no_way
            why = shut(worker, lead) if worker else GONE
            if not why and is_claude(target["id"]):
                if len(text) > MAX_CLAUDE_TEXT:
                    raise ValueError(TOO_LONG)
                why = untypeable(text) if not lead else ""
            if why:
                part.end("skipped", why)
                continue
            errand = errands.setdefault(target["id"], Errand(target["id"], text, []))
            errand.parts.append(part)
            errand.load = errand.load or id in load
        return parts, list(errands.values())

    def _leave_out_what_waits_already(self, new: Errand) -> None:
        waiting = {p.id for h in self._held if (h.target, h.text) == (new.target, new.text) for p in h.open()}
        for part in new.open():
            if part.id in waiting:
                part.end("skipped", ALREADY)

    def _start(self, errand: Errand) -> None:
        errand.phase = SENDING
        thread = threading.Thread(target=self._attempt, args=(errand,), name="bullpen-post", daemon=True)
        self._under_way.add(thread)
        thread.start()

    def _attempt(self, errand: Errand) -> None:
        try:
            self._try(errand)
        except ValueError as e:
            errand.end("skipped", str(e))
        except Exception as e:  # the thread has no caller; the page shows this result
            log.error("a message could not be sent: %s", type(e).__name__)
            said = f"Bullpen hit an error ({type(e).__name__})."
            errand.end(*(("unconfirmed", f"{said} Check there yourself.") if errand.began else ("skipped", said)))
        finally:
            with self._guard:
                self._under_way.discard(threading.current_thread())

    def _try(self, errand: Errand) -> None:
        workers = self._workers()
        with self._guard:
            body = self._body(errand, workers)
            if body is None:
                errand.phase = OUT
                return
            errand.began = True
        if _source(errand.target) in TERMINALS:
            inner = self.broadcast.send([errand.target], body)
        else:
            inner = self.reach.send(errand.target, body, errand.load)["receipt"]
        with self._guard:
            if any(e.inner == inner for m in self._sent.values() for e in m.errands):
                return errand.end("skipped", SAME)
            errand.inner = inner
            if all(p.cancelled for p in errand.open()):
                self._stop_inner(errand)
        while (item := self._ask(errand))["result"] == "sending":
            time.sleep(POLL_SECONDS)
        with self._guard:
            if item["result"] == "skipped" and (item["message"] in BUSY or item["message"].endswith(STILL_ANSWERING)):
                errand.inner, errand.began = None, False
                self._hold(errand, item["message"])
            else:
                errand.phase = OUT

    def _body(self, errand: Errand, workers: dict[str, dict]) -> str | None:
        """The text for whoever of this errand is still there and still wants it, or None for nobody."""
        if self._closed:
            errand.end("skipped", CLOSING)
        for part in errand.open():
            if part.cancelled:
                part.end("skipped", CANCELLED)
        if _find(errand.target, workers) is None:
            errand.end("skipped", LEFT)
        for part in errand.open():
            if part.lead and not _belongs(part, errand, workers):
                part.end("skipped", LEFT_CHUDLING)
        chudlings = [workers[p.id] for p in errand.open() if p.lead]
        own = any(not p.lead for p in errand.open())
        if not chudlings:
            return errand.text if own else None
        body = _for_chudlings(chudlings, errand.text, own, MAX_CLAUDE_TEXT if is_claude(errand.target) else MAX_TEXT)
        if body is None or (is_claude(errand.target) and untypeable(body)):
            for part in errand.open():
                if part.lead:
                    part.end("skipped", untypeable(body) if body else NO_ROOM)
            return errand.text if own else None
        return body

    # Waiting for busy agents --------------------------------------------------------------------------

    def _hold(self, errand: Errand, why: str) -> None:
        if self._closed:
            return errand.end("skipped", CLOSING)
        for part in errand.open():
            if part.cancelled:
                part.end("skipped", CANCELLED)
        if not errand.open():
            errand.phase = OUT
            return
        if errand.deadline is None:
            errand.deadline = time.monotonic() + WAIT_MINUTES * 60
            errand.since = int(time.time() * 1000)
            errand.until = errand.since + WAIT_MINUTES * 60_000
        errand.phase, errand.why, errand.looked = HELD, why, time.monotonic()
        if errand not in self._held:
            self._held.append(errand)
        if self._courier is None:
            self._courier = threading.Thread(target=self._deliver_later, name="bullpen-courier", daemon=True)
            self._courier.start()

    def _deliver_later(self) -> None:
        while True:
            self._wake.wait(ROUND_SECONDS)
            with self._guard:
                self._held = [e for e in self._held if e.phase != OUT]
                if not self._held or self._closed:
                    self._courier = None
                    return
            try:
                self._round()
            except Exception as e:  # one bad look must not strand the messages. They still run out of time
                log.error("Bullpen could not look after the waiting messages: %s", type(e).__name__)

    def _round(self) -> None:
        with self._guard:
            for errand in self._held:
                if errand.phase == HELD and time.monotonic() > errand.deadline:
                    last = "" if errand.why in BUSY else f" The last reason: {errand.why}"
                    errand.end("skipped", EXPIRED + last)
            held = [e for e in self._held if e.phase != OUT]
        if not held:
            return
        workers, turn = self._workers(), set()
        for errand in held:
            target = _find(errand.target, workers)
            if errand.phase == HELD and not self._still_there(errand, target, workers):
                continue
            if errand.target in turn:
                continue
            turn.add(errand.target)
            if errand.phase != HELD:
                continue
            why = self._obstacle(errand, target)
            with self._guard:
                if errand.phase != HELD:
                    continue
                if why:
                    errand.why = why
                else:
                    self._start(errand)

    def _still_there(self, errand: Errand, target: dict | None, workers: dict[str, dict]) -> bool:
        parts = errand.open()
        if target and any(not p.lead or _belongs(p, errand, workers) for p in parts):
            errand.gone_since = None
            return True
        # A session file that is just being rewritten drops out of one snapshot.
        errand.gone_since = errand.gone_since or time.monotonic()
        if time.monotonic() - errand.gone_since > GONE_SECONDS:
            with self._guard:
                if errand.phase == HELD:
                    errand.end("skipped", LEFT_CHUDLING if target else LEFT)
        return False

    def _obstacle(self, errand: Errand, target: dict) -> str:
        """Why it cannot go out yet. An empty text only means that it is worth a try: sending checks for itself."""
        if target.get("stale"):
            return NOT_READ
        state = door(target).get("state")
        if state == "waiting":
            return ASKING
        if _source(errand.target) in ("ollama", "far"):
            return f"{target['name']} {STILL_ANSWERING}" if self.reach.busy(errand.target) else ""
        if _source(errand.target) == "comfyui":
            return MAKING if target["state"] == "working" else ""
        if state == "working" and time.monotonic() - errand.looked < LOOK_ANYWAY_SECONDS:
            return errand.why
        errand.looked = time.monotonic()
        return self.broadcast.look(errand.target)

    def waiting(self) -> list[dict]:
        with self._guard:
            return [
                {"cancel": self._handle(id, message, part), "id": part.id, "name": _called(part), "text": message.text}
                | {"message": _waits(errand.why), "since": errand.since, "until": errand.until}
                for id, message in self._sent.items()
                for errand in message.errands
                if errand.phase == HELD
                for part in errand.open()
            ]

    def everything(self) -> list[dict]:
        """[{id, worker, name, lead, to, text, at}], who was sent what lately, whoever sent it. id is one for status."""
        with self._guard:
            targets = {id(p): e.target for m in self._sent.values() for e in m.errands for p in e.parts}
            return [
                {"id": self._handle(name, m, p), "worker": p.id, "name": p.name, "lead": p.lead, "text": m.text}
                | {"to": targets.get(id(p)) if p.lead else None, "at": m.when}
                for name, m in self._sent.items()
                for p in m.parts
            ]

    def close(self) -> None:
        with self._guard:
            self._closed = True
            held = [e for e in self._held if e.phase == HELD]
            for errand in held:
                errand.end("skipped", CLOSING)
            under_way = list(self._under_way)
        self._wake.set()
        if held:
            log.info("%d waiting messages were not sent, because Bullpen closes", len(held))
        # A text that is typed but not submitted would block that terminal.
        deadline = time.monotonic() + CLOSE_SECONDS
        for thread in under_way:
            thread.join(max(0, deadline - time.monotonic()))

    # What came of it ----------------------------------------------------------------------------------

    def part(self, id: str, worker: str) -> str:
        with self._guard:
            message = self._known(id)
            return self._handle(id, message, next(p for p in message.parts if p.id == worker))

    def status(self, id: str) -> dict:
        with self._guard:
            message, parts = self._parts(id)
            followed = [e for e in message.errands if e.inner and any(p in parts for p in e.open())]
        for errand in followed:
            self._follow(errand)
        with self._guard:
            errands = {p.id: e for e in message.errands for p in e.parts}
            name = id.partition("#")[0]
            return {"text": message.text, "items": [self._shown(name, message, p, errands.get(p.id)) for p in parts]}

    def stop(self, id: str) -> int:
        with self._guard:
            message, parts = self._parts(id)
            stopped = 0
            for errand in message.errands:
                mine = [p for p in errand.open() if p in parts]
                if not mine or errand.phase == OUT:
                    continue
                for part in mine:
                    part.cancelled = True
                if errand.phase == HELD or not errand.began:
                    for part in mine:
                        part.end("skipped", CANCELLED)
                    if not errand.open():
                        errand.phase = OUT
                    stopped += len(mine)
                elif all(p.cancelled for p in errand.open()) and self._stop_inner(errand):
                    stopped += len(mine)
            return stopped

    def _stop_inner(self, errand: Errand) -> bool:
        if errand.inner is None:
            return False
        if _source(errand.target) in TERMINALS:
            return self.broadcast.stop(errand.inner) > 0
        return self.reach.stop(errand.inner)

    def _ask(self, errand: Errand) -> dict:
        if _source(errand.target) in TERMINALS:
            [item] = self.broadcast.status(errand.inner)["items"]
            return item
        return self.reach.reply(errand.inner)

    def _follow(self, errand: Errand) -> None:
        inner = errand.inner
        try:
            item = self._ask(errand)
        except KeyError:
            item = {"result": None, "message": "Bullpen no longer follows this message.", "reply": None}
            item["replyDone"] = True
        with self._guard:
            if errand.inner != inner:
                return  # it was busy after all, and the message waits now
            own = any(not p.lead and p.result != "skipped" for p in errand.parts)
            called_off = item["result"] == "skipped" and all(p.cancelled for p in errand.open())
            for part in errand.open():
                if errand.phase != OUT and not called_off:
                    part.message = item["message"] if item["result"] == "sending" else ""
                    continue
                part.result, part.message = item["result"] or part.result, item["message"]
                if part.lead and own and part.result == "sent":
                    part.message, part.done = f"{part.lead} was asked to pass it on.", True
                else:
                    part.reply, part.done = None if part.lead and own else item["reply"], item["replyDone"]
                    part.ask = item.get("ask")

    def _shown(self, id: str, message: Message, part: Part, errand: Errand | None) -> dict:
        held = errand is not None and errand.phase == HELD and not part.done
        return {
            "id": part.id,
            "name": _called(part),
            "result": "waiting" if held else part.result,
            "message": _waits(errand.why, errand.until) if held else part.message,
            "reply": part.reply,
            "replyDone": part.done,
            "ask": part.ask,
            "cancel": self._handle(id, message, part) if held else None,
            "until": errand.until if held else None,
        }

    def _handle(self, id: str, message: Message, part: Part) -> str:
        return f"{id}#{next(n for n, p in enumerate(message.parts) if p is part)}"

    def _known(self, id: str) -> Message:
        if id not in self._sent:
            raise UnknownBroadcast(id)
        return self._sent[id]

    def _parts(self, id: str) -> tuple[Message, list[Part]]:
        name, one, n = id.partition("#")
        message = self._known(name)
        if not one:
            return message, message.parts
        if not (n.isascii() and n.isdecimal() and int(n) < len(message.parts)):
            raise UnknownBroadcast(id)
        return message, [message.parts[int(n)]]

    def _forget(self) -> None:
        spare = len(self._sent) - MAX_KEPT
        for id in list(self._sent)[: max(0, spare)]:
            if all(e.phase == OUT for e in self._sent[id].errands):
                del self._sent[id]

    def _workers(self) -> dict[str, dict]:
        return {w["id"]: w for w in self.reach.snapshot()["workers"]}


def _called(part: Part) -> str:
    return through({"name": part.name, "to": part.lead, "relayed": part.lead is not None})


def _belongs(part: Part, errand: Errand, workers: dict[str, dict]) -> bool:
    lead = lead_of(workers[part.id], workers) if part.id in workers else None
    return lead is not None and lead["id"] == errand.target


def _waits(why: str, until: int | None = None) -> str:
    if why == MAKING:
        why += " Yours starts when they are done."
    elif why in BUSY:
        why = "It is working and gets this when its turn ends."
    elif why.endswith(STILL_ANSWERING):
        why += " It gets this next."
    return f"{why} Bullpen keeps it until {time_of_day(datetime.fromtimestamp(until / 1000))}." if until else why


def _for_chudlings(chudlings: list[dict], text: str, own: bool, limit: int) -> str | None:
    """The text for their lead, with as many names as fit, or None if not even their number does."""
    if len(chudlings) == 1:
        one = f"{text}\n\nThis is also for your subagent named {label(chudlings[0])}. Please pass it on if you can."
        body = one if own else _relay(chudlings[0], text)
        return body if len(body) <= limit else None
    names = [label(w) for w in chudlings]
    for shown in range(len(names), -1, -1):
        rest = len(names) - shown
        listed = [*names[:shown], *([f"{rest} more"] if rest else [])]
        who = f"your subagents named {', '.join(listed[:-1])} and {listed[-1]}" if shown else f"your {rest} subagents"
        if own:
            body = f"{text}\n\nThis is also for {who}. Please pass it on if you can."
        else:
            body = f"The user has a message for {who}. Please pass it on if you can: {text}"
        if len(body) <= limit:
            return body
    return None


# Calling off what waits, in the user's own words ------------------------------------------------------

CALL_OFF = re.compile(
    r"(?:(?:please|ok|okay|hey|manager|now|can you|could you)[,!]?\s+)*"
    r"(?:cancel|drop|delete|remove|forget|call off|stop|don't send|do not send)\s+"
    r"(?:(?:all|the|my|that|this|those|these|any|every|of)\s+)*(?:waiting|queued|held|unsent|pending)\s+messages?"
    r"(?:\s+(?:to|for)\s+(?P<who>[^\n]+?))?(?:,?\s+please)?[\s.!]*",
    re.I,
)


# While messages wait, a bare "cancel" can only mean those.
ALL_OFF = re.compile(
    r"(?:(?:no|nope|wait|oh|hey|please|sorry|ok|okay|manager|never mind|just|now)[\s,.!;:]+)*"
    r"(?P<verb>stop|cancel|abort|kill|undo|call off)"
    r"(?: (?:it|that|this|them|these|those|all|everything|every|of|the|my|your|"
    r"(?P<messages>messages?)|now|please|right))*"
    r"[\s.!]*"
)


def hear_call_off(text: str, waiting: list[dict], helpers_out: bool = False) -> tuple[list[str], str] | None:
    """The messages that the user's typed words call off, and what to say. None if they ask for something else.

    With helpers_out, a bare "stop them" may mean the chudlings, so it is left to say.py."""
    found = CALL_OFF.fullmatch(text.strip().replace("\u2019", "'"))
    short = None if found else ALL_OFF.fullmatch(steady(text))
    if short and not short["messages"] and (not waiting or (helpers_out and short["verb"] != "cancel")):
        return None
    if not found and not short:
        return None
    who = found["who"] if found else None
    chosen = [w for w in waiting if who is None or _fold(who) in (_fold(w["name"]), _fold(w["name"].split(",")[0]))]
    if not chosen:
        return [], "No message is waiting for that agent." if who and waiting else "No message is waiting."
    names = list(dict.fromkeys(w["name"] for w in chosen))
    what = "1 waiting message" if len(chosen) == 1 else f"{len(chosen)} waiting messages"
    return [w["cancel"] for w in chosen], f"{what} called off: {', '.join(names)}."


def _fold(name: str) -> str:
    return " ".join(name.casefold().split())
